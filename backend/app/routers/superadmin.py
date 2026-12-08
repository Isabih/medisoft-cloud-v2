"""Security administration. All mutations require current superadmin password.
Uses only the central monitoring users, user_roles and audit_logs tables.
"""
import re
import uuid
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from app.core.database import get_db
from app.routers.auth import pwd_context

router=APIRouter(prefix="/superadmin",tags=["security"])
DOWNLOAD_ROLE="download"

def require(request, db, password=None):
    if request.headers.get("x-forwarded-proto")!="https" or request.state.actor_role!="superadmin":
        raise HTTPException(403,"Superadmin HTTPS access required")
    if db.execute(text("SELECT DATABASE()")).scalar()!="central_monitoring":
        raise HTTPException(503,"Monitoring database identity mismatch")
    if password is not None:
        row=db.execute(text("SELECT password_hash,role FROM users WHERE id=:id FOR UPDATE"),{"id":request.state.actor_id}).mappings().first()
        if not row or row["role"]!="superadmin" or not pwd_context.verify(password,row["password_hash"]):
            raise HTTPException(403,"Current superadmin password rejected")

def strong(password,username):
    if not 14<=len(password) or len(password.encode())>72 or username.casefold() in password.casefold() or not all(re.search(p,password) for p in (r"[A-Z]",r"[a-z]",r"[0-9]",r"[^A-Za-z0-9]")):
        raise HTTPException(422,"Use 14 or more characters, upper/lowercase, number and symbol; exclude username; maximum 72 UTF-8 bytes")
    return pwd_context.hash(password)

def temporary_admin_password(password):
    # Creation only: the account remains admin_pending until a strong password is set.
    if len(password)<8 or len(password.encode("utf-8"))>72 or not re.search(r"[A-Z]",password) or not re.search(r"[0-9]",password):
        raise HTTPException(422,"Temporary password requires at least 8 characters, one uppercase letter and one number; maximum 72 UTF-8 bytes")
    return pwd_context.hash(password)

def identity(username,email):
    username=username.strip()
    email=email.strip().lower()
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,100}",username) or not re.fullmatch(r"[^@\s<>;,]+@[^@\s<>;,]+\.[^@\s<>;,]+",email):
        raise HTTPException(422,"Valid username and email required")
    return username,email

def audit(db,request,action,target,reason):
    db.execute(text("""INSERT INTO audit_logs(action,target_type,target_id,actor,outcome,details,created_at)
    VALUES(:action,'user',:target,:actor,'success',:details,:now)"""),
    {"action":action,"target":target,"actor":request.state.actor_id,"details":reason,"now":datetime.utcnow()})

class Approval(BaseModel):
    current_password:str=Field(min_length=1,max_length=72)
    reason:str=Field(min_length=5,max_length=500)

class Create(Approval):
    username:str=Field(min_length=3,max_length=100)
    email:str=Field(max_length=254)
    password:str=Field(min_length=8,max_length=72)

class Edit(Approval):
    username:str=Field(min_length=3,max_length=100)
    email:str=Field(max_length=254)

class Reset(Approval):
    password:str=Field(min_length=14,max_length=72)

class Grant(Approval):
    enabled:bool

def target(db,uid):
    row=db.execute(text("SELECT id,username,role FROM users WHERE id=:id FOR UPDATE"),{"id":uid}).mappings().first()
    if not row or row["role"] not in ("admin","admin_pending","admin_disabled"):
        raise HTTPException(404,"Manageable administrator not found")
    return row

@router.get("/admins")
def admins(request:Request,db=Depends(get_db)):
    require(request,db)
    return [dict(r) for r in db.execute(text("""SELECT u.id,u.username,u.email,u.role,u.created_at,
    EXISTS(SELECT 1 FROM user_roles p WHERE p.user_id=u.id AND p.role='download') AS download_access
    FROM users u WHERE u.role IN ('admin','admin_pending','admin_disabled') ORDER BY u.username""")).mappings()]

@router.post("/admins")
def create(req:Create,request:Request,db=Depends(get_db)):
    require(request,db,req.current_password)
    username,email=identity(req.username,req.email)
    uid=str(uuid.uuid4())
    try:
        db.execute(text("INSERT INTO users(id,username,email,password_hash,role) VALUES(:id,:u,:e,:p,'admin_pending')"),{"id":uid,"u":username,"e":email,"p":temporary_admin_password(req.password)})
        audit(db,request,"security.admin.create",uid,req.reason)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409,"Username or email already exists")
    return {"id":uid,"status":"password_change_required"}

@router.patch("/admins/{uid}")
def edit(uid:str,req:Edit,request:Request,db=Depends(get_db)):
    require(request,db,req.current_password)
    target(db,uid)
    username,email=identity(req.username,req.email)
    try:
        db.execute(text("UPDATE users SET username=:u,email=:e WHERE id=:id"),{"u":username,"e":email,"id":uid})
        audit(db,request,"security.admin.edit",uid,req.reason)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409,"Username or email already exists")
    return {"status":"updated"}

@router.post("/admins/{uid}/reset")
def reset(uid:str,req:Reset,request:Request,db=Depends(get_db)):
    require(request,db,req.current_password)
    row=target(db,uid)
    if row["role"]=="admin_disabled":
        raise HTTPException(409,"Enable administrator before resetting password")
    db.execute(text("UPDATE users SET password_hash=:p,role='admin_pending' WHERE id=:id"),{"p":strong(req.password,row["username"]),"id":uid})
    audit(db,request,"security.admin.password_reset",uid,req.reason)
    db.commit()
    return {"status":"password_change_required"}

@router.post("/admins/{uid}/access")
def access(uid:str,req:Grant,request:Request,db=Depends(get_db)):
    require(request,db,req.current_password)
    row=target(db,uid)
    # Re-enable only into mandatory password change; revoke old tokens by replacing hash on disable.
    if not req.enabled and row["role"]!="admin_disabled":
        import secrets
        db.execute(text("UPDATE users SET role='admin_disabled',password_hash=:p WHERE id=:id"),{"id":uid,"p":pwd_context.hash(secrets.token_urlsafe(32))})
        db.execute(text("DELETE FROM user_roles WHERE user_id=:id AND role='download'"),{"id":uid})
    elif req.enabled and row["role"]=="admin_disabled":
        db.execute(text("UPDATE users SET role='admin_pending' WHERE id=:id"),{"id":uid})
    audit(db,request,"security.admin.access",uid,("Enable; reset password required: " if req.enabled else "Disable: ")+req.reason)
    db.commit()
    return {"status":"updated","reset_required":req.enabled and row["role"]=="admin_disabled"}

@router.post("/admins/{uid}/download")
def download(uid:str,req:Grant,request:Request,db=Depends(get_db)):
    require(request,db,req.current_password)
    row=target(db,uid)
    if req.enabled and row["role"] not in ("admin","admin_pending"):
        raise HTTPException(409,"Administrator disabled")
    db.execute(text("DELETE FROM user_roles WHERE user_id=:id AND role='download'"),{"id":uid})
    if req.enabled:
        db.execute(text("INSERT INTO user_roles(id,user_id,role) VALUES(:p,:id,'download')"),{"p":str(uuid.uuid4()),"id":uid})
    audit(db,request,"security.admin.download",uid,("Grant: " if req.enabled else "Revoke: ")+req.reason)
    db.commit()
    return {"status":"updated"}


class OwnAccount(BaseModel):
    username:str=Field(min_length=3,max_length=100)
    current_password:str=Field(min_length=1,max_length=72)
    new_password:str|None=Field(default=None,min_length=14,max_length=72)

@router.get("/me")
def own_account(request:Request,db=Depends(get_db)):
    require(request,db)
    row=db.execute(text("SELECT username,email,role FROM users WHERE id=:id AND role='superadmin'"),{"id":request.state.actor_id}).mappings().first()
    if not row:
        raise HTTPException(403,"Superadmin account unavailable")
    return dict(row)

@router.patch("/me")
def update_own_account(req:OwnAccount,request:Request,db=Depends(get_db)):
    require(request,db,req.current_password)
    uid=request.state.actor_id
    row=db.execute(text("SELECT username,password_hash FROM users WHERE id=:id AND role='superadmin' FOR UPDATE"),{"id":uid}).mappings().first()
    if not row:
        raise HTTPException(403,"Superadmin account unavailable")
    username=req.username.strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,100}",username):
        raise HTTPException(422,"Username must contain 3–100 letters, numbers, dots, underscores or hyphens")
    changed_username=username!=row["username"]
    if not changed_username and req.new_password is None:
        return {"status":"unchanged","sign_in_again":False}
    if req.new_password is not None:
        if len(req.new_password.encode())>72:
            raise HTTPException(422,"Password exceeds 72 UTF-8 bytes")
        if pwd_context.verify(req.new_password,row["password_hash"]):
            raise HTTPException(422,"Choose a different password")
        password_hash=strong(req.new_password,username)
    else:
        # Rehash the verified current password to invalidate existing JWTs even on rename.
        password_hash=pwd_context.hash(req.current_password)
    try:
        db.execute(text("UPDATE users SET username=:u,password_hash=:p WHERE id=:id AND role='superadmin'"),{"u":username,"p":password_hash,"id":uid})
        audit(db,request,"security.superadmin.self_update",uid,"Username changed: "+str(changed_username)+"; Password changed: "+str(req.new_password is not None))
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409,"Username already exists")
    return {"status":"updated","sign_in_again":True}
