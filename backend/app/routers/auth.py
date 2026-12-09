from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy import text
from passlib.context import CryptContext
from app.core.database import get_db
from app.core.dashboard_auth import issue_token

router = APIRouter(prefix="/auth", tags=["auth"])
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


class LoginRequest(BaseModel):
    username: str
    password: str


class ForgotPasswordRequest(BaseModel):
    identifier: str


@router.post("/login")
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.execute(
        text("SELECT id, username, password_hash, role FROM users WHERE username = :u"),
        {"u": payload.username},
    ).mappings().first()

    if not user or user['role'] not in ('admin','superadmin','admin_pending'):
        raise HTTPException(status_code=401, detail="Invalid credentials")

    if not pwd_context.verify(payload.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid credentials")

    from app.services.audit_service import log_audit
    log_audit(db,"auth.login",target_type="user",target_id=str(user["id"]),actor=user["username"],details="Successful dashboard login")
    return {
        "access_token": issue_token(user["id"],user["password_hash"]),
        "token_type": "bearer",
        "user": {
            "id": user["id"],
            "username": user["username"],
            "role": user["role"],
        },
    }


@router.post("/forgot-password")
def forgot_password(payload: ForgotPasswordRequest, db: Session = Depends(get_db)):
    user = db.execute(
        text("""
            SELECT id, username
            FROM users
            WHERE username = :identifier OR email = :identifier
        """),
        {"identifier": payload.identifier},
    ).mappings().first()

    # Do not reveal whether user exists
    return {
        "success": True,
        "message": "If the account exists, reset instructions are available."
    }
class ChangePassword(BaseModel):
    current_password: str
    new_password: str

@router.post("/change-password")
def change_password(req:ChangePassword,request:Request,db:Session=Depends(get_db)):
    from app.routers.superadmin import strong,audit,temporary_admin_password
    if request.headers.get("x-forwarded-proto")!="https" or db.execute(text("SELECT DATABASE()")).scalar()!="central_monitoring":
        raise HTTPException(403,"Private HTTPS monitoring access required")
    row=db.execute(text("SELECT username,password_hash,role FROM users WHERE id=:id FOR UPDATE"),{"id":request.state.actor_id}).mappings().first()
    if not row or row["role"] not in ("admin","admin_pending") or not pwd_context.verify(req.current_password,row["password_hash"]):
        raise HTTPException(403,"Current password rejected")
    if len(req.new_password.encode("utf-8"))>72:
        raise HTTPException(422,"Password exceeds 72 UTF-8 bytes")
    if pwd_context.verify(req.new_password,row["password_hash"]):
        raise HTTPException(422,"Choose a different password")
    password_hash = temporary_admin_password(req.new_password) if row["role"]=="admin_pending" else strong(req.new_password,row["username"])
    db.execute(text("UPDATE users SET password_hash=:p,role='admin' WHERE id=:id"),{"p":password_hash,"id":request.state.actor_id})
    audit(db,request,"security.password.change",request.state.actor_id,"Administrator changed own password")
    db.commit()
    return {"status":"changed","sign_in_again":True}
