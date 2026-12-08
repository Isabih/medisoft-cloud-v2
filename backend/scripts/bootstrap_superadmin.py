"""Run interactively as medisoft on the private server before V4.2 activation."""
from getpass import getpass
from types import SimpleNamespace
import uuid
from sqlalchemy import text
from app.core.database import SessionLocal
from app.routers.superadmin import identity,strong,audit

def main():
    username,email=identity(input("New superadmin username: "),input("Superadmin email: "))
    password=getpass("Strong password: ")
    if password!=getpass("Repeat password: "):
        raise SystemExit("Passwords do not match")
    with SessionLocal() as db:
        if db.execute(text("SELECT DATABASE()")).scalar()!="central_monitoring":
            raise SystemExit("Unexpected database")
        if db.execute(text("SELECT COUNT(*) FROM users WHERE role='superadmin'")).scalar():
            raise SystemExit("Superadmin already exists; no change")
        if not db.execute(text("SELECT COUNT(*) FROM users WHERE role='admin'")).scalar():
            raise SystemExit("Existing admin missing; no change")
        db.execute(text("SELECT id,user_id,role FROM user_roles LIMIT 0"))
        uid=str(uuid.uuid4())
        db.execute(text("INSERT INTO users(id,username,email,password_hash,role) VALUES(:id,:u,:e,:p,'superadmin')"),{"id":uid,"u":username,"e":email,"p":strong(password,username)})
        audit(db,SimpleNamespace(state=SimpleNamespace(actor_id="local-bootstrap")),"security.superadmin.bootstrap",uid,"Interactive server-side provisioning")
        db.commit()
    print("Superadmin created. Existing administrators unchanged.")

if __name__=="__main__":
    main()
