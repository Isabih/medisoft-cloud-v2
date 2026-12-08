"""Private recipient registry and single-use, email-bound export authorization.
Only authenticated administrators may call these routes. No clinic schema changes.
"""
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.core.config import settings
from app.core.database import get_db
from app.services.email_service import send_email

router = APIRouter(prefix="/backups/access", tags=["download-access"])


def require_https(request):
    if request.headers.get("x-forwarded-proto") != "https":
        raise HTTPException(403, "Private HTTPS required")


@contextmanager
def store():
    root = Path(settings.export_dir)
    if root.is_symlink() or not root.is_dir() or root.stat().st_mode & 0o077:
        raise HTTPException(503, "Private export storage unavailable")
    path = root / ".download-access.sqlite3"
    if path.is_symlink():
        raise HTTPException(503, "Private recipient registry unavailable")
    import os
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    os.close(fd)
    if path.stat().st_mode & 0o077:
        raise HTTPException(503, "Recipient registry permissions are unsafe")
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS recipients(
            id TEXT PRIMARY KEY, name TEXT NOT NULL, phone TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL, enabled INTEGER NOT NULL DEFAULT 1,
            verified_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS challenges(
            id TEXT PRIMARY KEY, actor TEXT NOT NULL, email TEXT NOT NULL,
            purpose TEXT NOT NULL, target TEXT NOT NULL, payload TEXT NOT NULL,
            digest TEXT NOT NULL, day TEXT NOT NULL, expires REAL NOT NULL,
            attempts INTEGER NOT NULL DEFAULT 0, state TEXT NOT NULL,
            stage TEXT NOT NULL DEFAULT 'authorization', percent INTEGER NOT NULL DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS challenge_quota ON challenges(email,purpose,day);
        """)
        conn.execute("CREATE TABLE IF NOT EXISTS incident_preferences (recipient_id TEXT PRIMARY KEY REFERENCES recipients(id), enabled INTEGER NOT NULL DEFAULT 0, changed_by TEXT, changed_at REAL)")
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def digest(challenge, code):
    return hmac.new(settings.secret_key.encode(), (challenge + ":" + code).encode(), hashlib.sha256).hexdigest()


class Person(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    phone: str = Field(min_length=8, max_length=30)


class Register(Person):
    email: str = Field(min_length=5, max_length=254)


class Verify(BaseModel):
    challenge_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    otp: str = Field(pattern=r"^\d{6}$")


class RequestDownload(BaseModel):
    recipient_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    center_id: str = Field(pattern=r"^[a-fA-F0-9-]{36}$")
    kind: str = Field(default="export", pattern=r"^(export|hourly|nightly)$")


def person_values(req):
    name, phone = req.name.strip(), req.phone.strip()
    if len(name) < 2 or not re.fullmatch(r"\+?[0-9 ()-]{8,30}", phone) or len(re.sub(r"\D","",phone)) < 8:
        raise HTTPException(422, "Valid name and phone number required")
    return name, phone


def issue(request, db, email, purpose, target, payload):
    require_https(request)
    if len(settings.secret_key) < 32:
        raise HTTPException(503, "Authorization secret unavailable")
    actor = request.state.actor_id
    challenge = secrets.token_hex(16)
    code = f"{secrets.randbelow(1000000):06d}"
    day = datetime.now(ZoneInfo("Africa/Kigali")).date().isoformat()
    expires = time.time()+120
    with store() as conn:
        conn.execute("BEGIN IMMEDIATE")
        count = conn.execute("SELECT COUNT(*) FROM challenges WHERE email=? AND purpose=? AND day=?",(email,purpose,day)).fetchone()[0]
        if count >= 3:
            raise HTTPException(429,"Daily OTP limit reached. Try again tomorrow (Kigali time).")
        # Additional administrator-wide quota limits registration/email abuse.
        actor_count = conn.execute("SELECT COUNT(*) FROM challenges WHERE actor=? AND purpose=? AND day=?",(actor,purpose,day)).fetchone()[0]
        if actor_count >= 60:
            raise HTTPException(429,"Administrator daily email limit reached.")
        conn.execute("UPDATE challenges SET state='superseded' WHERE email=? AND purpose=? AND state IN ('sent','sending')",(email,purpose))
        conn.execute("INSERT INTO challenges(id,actor,email,purpose,target,payload,digest,day,expires,state) VALUES(?,?,?,?,?,?,?,?,?,'sending')",
                     (challenge,actor,email,purpose,target,json.dumps(payload),digest(challenge,code),day,expires))
    subject = "Medisoft email verification" if purpose=="register" else "Medisoft confidential database download authorization"
    result = send_email(db,email,subject,
        "<p>Your one-time verification code is:</p><h1>"+code+"</h1><p>Expires in two minutes. Do not share it. If you did not request this action, ignore this message.</p>")
    with store() as conn:
        changed = conn.execute("UPDATE challenges SET state=? WHERE id=? AND state='sending'",("sent" if result.get("status")=="sent" else "email_failed",challenge)).rowcount
    if not changed:
        raise HTTPException(409,"OTP superseded by a newer request.")
    if result.get("status")!="sent":
        raise HTTPException(503,"Email provider did not accept the OTP. Request counted toward daily limit.")
    return {"challenge_id":challenge,"expires_at":expires,"remaining":2-count}


def consume(request, req, purpose, target=None):
    require_https(request)
    failure = None
    payload = None
    with store() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row=conn.execute("SELECT * FROM challenges WHERE id=? AND actor=? AND purpose=?",(req.challenge_id,request.state.actor_id,purpose)).fetchone()
        if not row or row["state"]!="sent" or row["expires"]<=time.time() or (target is not None and row["target"]!=target):
            failure = "OTP expired, invalid, or already used"
        elif row["attempts"]>=5:
            failure = "Too many incorrect guesses. Request a new OTP if available."
        elif not hmac.compare_digest(row["digest"],digest(req.challenge_id,req.otp)):
            conn.execute("UPDATE challenges SET attempts=attempts+1 WHERE id=?",(req.challenge_id,))
            failure = "Incorrect OTP"
        else:
            payload=json.loads(row["payload"])
            if purpose=="download":
                person=conn.execute("SELECT * FROM recipients WHERE id=? AND enabled=1",(payload["recipient_id"],)).fetchone()
                if not person or person["email"]!=row["email"]:
                    failure="Recipient is no longer authorized"
                else:
                    payload.update(email=person["email"],name=person["name"])
            if not failure:
                conn.execute("UPDATE challenges SET state='used',digest='',stage='authorized',percent=10 WHERE id=?",(req.challenge_id,))
    if failure:
        raise HTTPException(403,failure)
    return payload


def stage(challenge, label, percent):
    with store() as conn:
        conn.execute("UPDATE challenges SET stage=?,percent=? WHERE id=? AND state='used'",(label,percent,challenge))


@router.get("/recipients")
def recipients(request: Request):
    require_https(request)
    with store() as conn:
        return [dict(r) for r in conn.execute("SELECT r.id,r.name,r.phone,r.email,r.enabled,r.verified_at,COALESCE(p.enabled,0) AS incident_email FROM recipients r LEFT JOIN incident_preferences p ON p.recipient_id=r.id ORDER BY r.name")]


@router.post("/register")
def register(req:Register,request:Request,db:Session=Depends(get_db)):
    name,phone=person_values(req)
    email=req.email.strip().lower()
    if not re.fullmatch(r"[^@\s<>;,]+@[^@\s<>;,]+\.[^@\s<>;,]+",email):
        raise HTTPException(422,"Valid email required")
    require_https(request)
    with store() as conn:
        if conn.execute("SELECT 1 FROM recipients WHERE email=?",(email,)).fetchone():
            raise HTTPException(409,"Email already registered")
    return issue(request,db,email,"register",email,{"name":name,"phone":phone,"email":email})


@router.post("/register/verify")
def register_verify(req:Verify,request:Request):
    p=consume(request,req,"register")
    try:
        with store() as conn:
            conn.execute("INSERT INTO recipients(id,name,phone,email,verified_at) VALUES(?,?,?,?,?)",(secrets.token_hex(16),p["name"],p["phone"],p["email"],time.time()))
    except sqlite3.IntegrityError:
        raise HTTPException(409,"Email already registered")
    return {"status":"verified"}


@router.patch("/recipients/{recipient_id}")
def edit(recipient_id:str,req:Person,request:Request):
    require_https(request)
    name,phone=person_values(req)
    with store() as conn:
        if conn.execute("UPDATE recipients SET name=?,phone=? WHERE id=?",(name,phone,recipient_id)).rowcount!=1:
            raise HTTPException(404,"Recipient not found")
    return {"status":"updated"}


@router.post("/recipients/{recipient_id}/revoke")
def revoke(recipient_id:str,request:Request):
    require_https(request)
    with store() as conn:
        if conn.execute("UPDATE recipients SET enabled=0 WHERE id=?",(recipient_id,)).rowcount!=1:
            raise HTTPException(404,"Recipient not found")
    return {"status":"revoked"}


@router.post("/otp")
def download_otp(req:RequestDownload,request:Request,db:Session=Depends(get_db)):
    require_https(request)
    if db.execute(text("SELECT DATABASE()")).scalar()!="central_monitoring":
        raise HTTPException(503,"Monitoring database unavailable")
    if req.kind=="export" and not settings.enable_database_exports:
        raise HTTPException(503,"Database exports disabled")
    if not db.execute(text("SELECT id FROM health_centers WHERE id=:id"),{"id":req.center_id}).scalar():
        raise HTTPException(404,"Facility not registered")
    with store() as conn:
        person=conn.execute("SELECT * FROM recipients WHERE id=? AND enabled=1",(req.recipient_id,)).fetchone()
        if not person:
            raise HTTPException(403,"Recipient not authorized")
    return issue(request,db,person["email"],"download",req.center_id+":"+req.kind,{"recipient_id":req.recipient_id})


@router.get("/progress/{challenge_id}")
def progress(challenge_id:str,request:Request):
    require_https(request)
    with store() as conn:
        row=conn.execute("SELECT stage,percent,state FROM challenges WHERE id=? AND actor=? AND purpose='download'",(challenge_id,request.state.actor_id)).fetchone()
        if not row:
            raise HTTPException(404,"Request not found")
        return dict(row)


def recipient_active(recipient_id):
    with store() as conn:
        return bool(conn.execute("SELECT 1 FROM recipients WHERE id=? AND enabled=1",(recipient_id,)).fetchone())

class IncidentPreference(BaseModel):
    enabled: bool

@router.patch("/recipients/{recipient_id}/incident-email")
def incident_email(recipient_id:str,req:IncidentPreference,request:Request):
    require_https(request)
    with store() as conn:
        if not conn.execute("SELECT 1 FROM recipients WHERE id=?",(recipient_id,)).fetchone():
            raise HTTPException(404,"Recipient not found")
        conn.execute("INSERT INTO incident_preferences(recipient_id,enabled,changed_by,changed_at) VALUES(?,?,?,?) ON CONFLICT(recipient_id) DO UPDATE SET enabled=excluded.enabled,changed_by=excluded.changed_by,changed_at=excluded.changed_at",(recipient_id,int(req.enabled),request.state.actor_id,time.time()))
    return {"incident_email":req.enabled}

def incident_recipients():
    with store() as conn:
        return [dict(r) for r in conn.execute("SELECT r.id,r.name,r.email FROM recipients r JOIN incident_preferences p ON p.recipient_id=r.id WHERE p.enabled=1 AND r.verified_at>0 ORDER BY r.id")]
