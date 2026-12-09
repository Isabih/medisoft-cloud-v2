"""Fail-closed development dashboard authentication."""
import re
import hashlib
import hmac
from datetime import datetime, timedelta, timezone
from jose import jwt, JWTError
from sqlalchemy import text
from starlette.responses import JSONResponse
from app.core.config import settings
from app.core.database import SessionLocal

def password_version(password_hash):
    return hmac.new(settings.secret_key.encode(),password_hash.encode(),hashlib.sha256).hexdigest()

def issue_token(user_id, password_hash):
    now = datetime.now(timezone.utc)
    return jwt.encode({"sub": str(user_id), "pv":password_version(password_hash), "iat": now, "exp": now + timedelta(minutes=30), "aud": "medisoft-dashboard"}, settings.secret_key, algorithm="HS256")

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
                row = db.execute(text("SELECT role,password_hash FROM users WHERE id=:id"), {"id": claims["sub"]}).mappings().first()
                role = row["role"] if row else None
                can_download = bool(db.execute(text("SELECT 1 FROM user_roles WHERE user_id=:id AND role='download' LIMIT 1"),{"id":claims["sub"]}).scalar()) if role=="admin" else False
            if role not in ("admin","superadmin","admin_pending") or not hmac.compare_digest(str(claims.get("pv","")),password_version(row["password_hash"])):
                raise ValueError()
        except (JWTError, ValueError):
            return JSONResponse({"detail": "Authentication required"}, status_code=401)
        except Exception:
            return JSONResponse({"detail": "Authentication unavailable"}, status_code=503)
        request.state.actor_id = claims["sub"]
        request.state.actor_role = role
        denied = JSONResponse({"detail":"Permission denied"},status_code=403)
        if role=="admin_pending":
            return await call_next(request) if (request.method,path)==("POST",prefix+"/auth/change-password") else denied
        security = path.startswith(prefix+"/superadmin/") or path==prefix+"/settings" or path.startswith(prefix+"/settings/") or (path.startswith(prefix+"/backups/access/") and not (request.method=="GET" and path==prefix+"/backups/access/recipients") and not path.startswith(prefix+"/backups/access/progress/") and path!=prefix+"/backups/access/otp")
        if role=="superadmin":
            if security or (request.method,path)==("GET",prefix+"/backups/access/recipients") or (request.method,path)==("GET",prefix+"/audit/logs"):
                return await call_next(request)
            return denied
        if security:
            return denied
        if path==prefix+"/backups/export" or path.startswith(prefix+"/backups/export/") or path.startswith(prefix+"/backups/download/") or path.startswith(prefix+"/backups/access/otp") or path.startswith(prefix+"/backups/access/progress/") or path==prefix+"/backups/access/recipients":
            if not can_download:
                return denied
        if (request.method,path)==("POST",prefix+"/auth/change-password"):
            return await call_next(request)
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
            ("GET", prefix + "/reports/intelligent-metrics"),
            ("GET", prefix + "/reports/intelligent-trends"),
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
