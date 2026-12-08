"""Fail-closed development dashboard authentication."""
import re
from datetime import datetime, timedelta, timezone
from jose import jwt, JWTError
from sqlalchemy import text
from starlette.responses import JSONResponse
from app.core.config import settings
from app.core.database import SessionLocal

def issue_token(user_id):
    now = datetime.now(timezone.utc)
    return jwt.encode({"sub": str(user_id), "iat": now, "exp": now + timedelta(minutes=30), "aud": "medisoft-dashboard"}, settings.secret_key, algorithm="HS256")

def install_guard(app):
    @app.middleware("http")
    async def guard(request, call_next):
        path = request.url.path
        prefix = settings.api_v1_prefix
        if (request.method, path) in {("GET", "/health"), ("GET", prefix + "/health"), ("POST", prefix + "/auth/login")}:
            return await call_next(request)
        if request.method == "POST" and path == "/internal/legacy-heartbeat":
            return await call_next(request)  # Dedicated receiver validates proxy secret and facility identity.
        header = request.headers.get("authorization", "")
        try:
            if not header.startswith("Bearer ") or len(settings.secret_key) < 32:
                raise ValueError()
            claims = jwt.decode(header[7:], settings.secret_key, algorithms=["HS256"], audience="medisoft-dashboard", options={"require_exp": True, "require_sub": True})
            with SessionLocal() as db:
                role = db.execute(text("SELECT role FROM users WHERE id=:id"), {"id": claims["sub"]}).scalar()
            if role != "admin":
                raise ValueError()
        except (JWTError, ValueError):
            return JSONResponse({"detail": "Authentication required"}, status_code=401)
        except Exception:
            return JSONResponse({"detail": "Authentication unavailable"}, status_code=503)
        request.state.actor_id = claims["sub"]
        if request.method == "PATCH" and re.fullmatch(re.escape(prefix) + r"/health-centers/[0-9a-fA-F-]{36}/contacts", path):
            return await call_next(request)
        if request.method == "POST" and path == prefix + "/backups/export":
            return await call_next(request)
        if (request.method, path) in {(m, prefix + p) for m,p in (("GET","/backups/access/recipients"),("POST","/backups/access/register"),("POST","/backups/access/register/verify"),("POST","/backups/access/otp"))}:
            return await call_next(request)
        if request.method == "PATCH" and re.fullmatch(re.escape(prefix)+r"/backups/access/recipients/[a-f0-9]{32}",path):
            return await call_next(request)
        if request.method == "POST" and re.fullmatch(re.escape(prefix)+r"/backups/(?:access/recipients/[a-f0-9]{32}/revoke|download/[0-9a-fA-F-]{36}/(?:hourly|nightly))",path):
            return await call_next(request)
        if request.method == "PATCH" and re.fullmatch(re.escape(prefix)+r"/backups/access/recipients/[a-f0-9]{32}/incident-email",path):
            return await call_next(request)
        registration_routes = {
            ("GET", prefix + "/reports/current-health"),
            ("GET", prefix + "/reports/operational"),
            ("GET", prefix + "/reports/daily"),
            ("GET", prefix + "/reports/incident-history"),
            ("GET", prefix + "/audit/logs"),
            ("GET", prefix + "/settings"),
            ("PUT", prefix + "/settings"),
            ("POST", prefix + "/settings/email/test"),
            ("POST", prefix + "/settings/sms/test"),
            ("GET", prefix + "/retention/status"),
            ("GET", prefix + "/databases/available"),
            ("POST", prefix + "/health-centers/validate-db"),
            ("POST", prefix + "/health-centers"),
        }
        if (request.method, path) in registration_routes:
            return await call_next(request)

        # Explicit read-only dashboard surface; all other operations stay disabled.
        allowed = ("alerts/active", "health-centers", "monitored-databases", "dashboard", "operations", "cloud/status", "backups", "timeline", "drift/reports", "system/health-check")
        if request.method == "GET" and any(path == prefix + "/" + p or path.startswith(prefix + "/" + p + "/") for p in allowed):
            return await call_next(request)
        return JSONResponse({"detail": "Operation disabled in development deployment"}, status_code=403)
