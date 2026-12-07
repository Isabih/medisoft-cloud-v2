from fastapi import APIRouter, Depends, HTTPException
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

    if not user:
        raise HTTPException(status_code=401, detail="Invalid credentials")

    if not pwd_context.verify(payload.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid credentials")

    from app.services.audit_service import log_audit
    log_audit(db,"auth.login",target_type="user",target_id=str(user["id"]),actor=user["username"],details="Successful dashboard login")
    return {
        "access_token": issue_token(user["id"]),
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