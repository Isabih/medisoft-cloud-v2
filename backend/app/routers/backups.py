from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session
from sqlalchemy import text
from app.core.database import get_db
from app.routers.download_access import Verify, consume, stage, recipient_active
from app.services.email_service import send_email
from app.services.export_freshness import observe_orders

router = APIRouter(prefix="/backups", tags=["backups"])


@router.get("")
def list_backups(
    center_id: str | None = None,
    from_: str | None = None,
    to: str | None = None,
    db: Session = Depends(get_db)
):
    sql = "SELECT * FROM backups WHERE 1=1"
    params = {}

    if center_id:
        sql += " AND center_id = :center_id"
        params["center_id"] = center_id

    sql += " ORDER BY created_at DESC"

    rows = db.execute(text(sql), params).mappings().all()
    return [dict(r) for r in rows]


@router.get("/center/{center_id}")
def backups_by_center(center_id: str, db: Session = Depends(get_db)):
    rows = db.execute(
        text("SELECT * FROM backups WHERE center_id = :center_id ORDER BY created_at DESC"),
        {"center_id": center_id}
    ).mappings().all()

    return [dict(r) for r in rows]

@router.get("/inventory")
def backup_inventory(db: Session = Depends(get_db)):
    """Read-only inventory; file existence is not evidence of a valid restore."""
    import re
    from pathlib import Path
    from datetime import datetime, timezone
    from app.core.config import settings
    def latest(root, directory):
        base = Path(root)
        folder = base / directory
        try:
            if folder.is_symlink() or not folder.resolve().is_relative_to(base.resolve()):
                return {"status": "unavailable"}
            files = []
            for p in folder.iterdir():
                if p.is_symlink() or not p.is_file() or not p.name.endswith(".sql.zst"):
                    continue
                if not re.fullmatch(r"[A-Za-z0-9_.-]+\.sql\.zst", p.name):
                    continue
                st = p.stat()
                if st.st_size > 0:
                    files.append((st.st_mtime, st.st_size, p.name))
            if not files:
                return {"status": "missing"}
            stamp, size, name = max(files)
            return {"status": "found_unverified", "filename": name,
                    "size_mb": round(size/1048576, 2),
                    "timestamp": datetime.fromtimestamp(stamp, timezone.utc).isoformat(),
                    "age_minutes": round((datetime.now(timezone.utc).timestamp()-stamp)/60, 1)}
        except FileNotFoundError:
            return {"status": "missing"}
        except OSError:
            return {"status": "unavailable"}
    centers = db.execute(text("SELECT id,name,database_name FROM health_centers ORDER BY name")).mappings().all()
    result = []
    for c in centers:
        name = c["database_name"]
        if not re.fullmatch(r"[A-Za-z0-9_]+", name or ""):
            continue
        result.append({**dict(c), "hourly":latest(settings.hourly_backup_dir,name+"_data"),
                       "nightly":latest(settings.nightly_backup_dir,name)})
    return {"centers":result,"nightly_enabled":settings.enable_nightly_backups,
            "export_enabled":settings.enable_database_exports,
            "nightly_schedule":settings.nightly_backup_time,"timezone":settings.report_timezone}


@router.get("/export-freshness/{center_id}")
def export_freshness(center_id:str, request:Request, db:Session=Depends(get_db)):
    from fastapi import HTTPException
    if request.headers.get("x-forwarded-proto") != "https":
        raise HTTPException(403,"Private HTTPS required")
    if db.execute(text("SELECT DATABASE()")).scalar()!="central_monitoring":
        raise HTTPException(503,"Monitoring database unavailable")
    name=db.execute(text("SELECT database_name FROM health_centers WHERE id=:id"),{"id":center_id}).scalar()
    if not name:
        raise HTTPException(404,"Facility not registered")
    return observe_orders(name)


@router.post("/export")
def export_database(request: Request, center_id: str, credentials: Verify, db: Session = Depends(get_db)):
    """Generate a private, unique, compressed dump for one registered clinic.
    A separate dedicated MySQL client option file is required. Never use root.
    """
    import os
    import re
    import stat
    import shutil
    import subprocess
    import tempfile
    import uuid
    from pathlib import Path
    from fastapi import HTTPException
    from fastapi.responses import FileResponse
    from starlette.background import BackgroundTask
    from app.core.config import settings
    if not settings.enable_database_exports:
        raise HTTPException(503, "Database exports are disabled")
    if request.headers.get("x-forwarded-proto") != "https":
        raise HTTPException(403, "HTTPS is required for database exports")
    if db.execute(text("SELECT DATABASE()")).scalar() != "central_monitoring":
        raise HTTPException(503, "Monitoring database unavailable")
    center = db.execute(text("SELECT id,name,database_name FROM health_centers WHERE id=:id"),{"id":center_id}).mappings().first()
    if not center:
        raise HTTPException(404,"Health center not found")
    name = center["database_name"]
    if not re.fullmatch(r"[A-Za-z0-9_]+",name or "") or name.lower() in {"mysql","sys","performance_schema","information_schema","central_monitoring"}:
        raise HTTPException(400,"Database not eligible")
    config = Path(os.environ.get("MEDISOFT_EXPORT_MY_CNF","/etc/medisoft-v4/export.cnf"))
    try:
        st = config.stat()
        if not stat.S_ISREG(st.st_mode) or st.st_mode & 0o077 or config.is_symlink():
            raise ValueError()
        if not os.access(config,os.R_OK):
            raise ValueError()
        root = Path(settings.export_dir)
        if root.is_symlink() or not root.is_dir() or root.stat().st_mode & 0o077:
            raise ValueError()
        if shutil.disk_usage(root).free < 2*1024**3:
            raise HTTPException(507,"Insufficient free disk space")
    except (OSError,ValueError):
        raise HTTPException(503,"Private export directory or dedicated credentials not configured")
    import fcntl
    lock = None
    work = None
    recipient = None
    def mark_failure():
        if recipient:
            try:
                stage(credentials.challenge_id,"Export failed",0)
            except Exception:
                pass
    def cleanup():
        if work:
            shutil.rmtree(work,ignore_errors=True)
    def audit(outcome,details):
        db.execute(text("INSERT INTO audit_logs(action,target_type,target_id,target_name,actor,outcome,details,created_at) VALUES ('database_export','health_center',:id,:name,:actor,:outcome,:details,UTC_TIMESTAMP())"),{"id":center_id,"name":name,"actor":request.state.actor_id,"outcome":outcome,"details":details})
        db.commit()
    try:
        lock = open(root / ".export.lock","a")
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            raise HTTPException(409,"Another database export is being prepared")
        recipient = consume(request, credentials, "download", center_id+":export")
        stage(credentials.challenge_id,"Checking source metadata",15)
        orders_observation = observe_orders(name)
        metadata = {}
        # Observe source metadata using the dedicated account. Counts are not snapshot counts.
        try:
            raw = subprocess.check_output(["mysql","--defaults-extra-file="+str(config),"--batch","--skip-column-names","--execute","SELECT VERSION(), DEFAULT_CHARACTER_SET_NAME, DEFAULT_COLLATION_NAME FROM information_schema.SCHEMATA WHERE SCHEMA_NAME=DATABASE(); SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_TYPE=\'BASE TABLE\';",name],stderr=subprocess.DEVNULL,timeout=10,text=True).splitlines()
            version, charset, collation = raw[0].split("\t")
            metadata = {"mysql_version":version,"character_set":charset,"collation":collation,"observed_source_table_count":int(raw[1])}
        except (OSError, subprocess.SubprocessError, ValueError, IndexError):
            metadata = {"metadata_warning":"Source metadata unavailable"}
        stage(credentials.challenge_id,"Extracting and compressing database",25)
        audit("pending","Export requested by verified recipient "+recipient["recipient_id"])
        work = Path(tempfile.mkdtemp(prefix="export-",dir=root))
        dest = work / (name+".sql.zst")
        # Retry only verified transient missing-table errors. Never omit tables.
        import time
        import logging
        logger = logging.getLogger(__name__)
        deadline = time.monotonic() + 600
        for attempt in range(1, 3):
            dest.unlink(missing_ok=True)
            with open(work/"dump.stderr","wb") as err:
                dump = subprocess.Popen(["mysqldump","--defaults-extra-file="+str(config),"--single-transaction","--quick","--routines","--triggers","--events","--hex-blob","--no-tablespaces","--set-gtid-purged=OFF",name],stdout=subprocess.PIPE,stderr=err)
                try:
                    zipped = subprocess.run(["zstd","-q","-T1","-6","-o",str(dest)],stdin=dump.stdout,stderr=err,timeout=max(1,deadline-time.monotonic()))
                    dump.stdout.close()
                    dump_rc = dump.wait(timeout=15)
                finally:
                    if dump.stdout and not dump.stdout.closed:
                        dump.stdout.close()
                    if dump.poll() is None:
                        dump.kill()
                        dump.wait()
            if dump_rc == 0 and zipped.returncode == 0:
                break
            # Do not log raw stderr: it may contain confidential SQL.
            with open(work/"dump.stderr","rb") as err:
                diagnostic = err.read(65536).decode("utf-8",errors="replace")
            missing_table = bool(re.search(r"(?i)(?:doesn't exist|does not exist|error[: ]+1146).*?\(1146\)|\b1146\b",diagnostic))
            logger.warning("Export failed schema=%s attempt=%d dump_rc=%s compression_rc=%s missing_table=%s",name,attempt,dump_rc,zipped.returncode,missing_table)
            if missing_table and attempt == 1 and time.monotonic() < deadline-10:
                time.sleep(2)
                continue
            reason = "MySQL 1146: a table disappeared during export; retry later. No incomplete archive was retained." if missing_table else "Database extraction or compression failed; check backend logs for stage and exit codes."
            audit("failure",reason)
            raise HTTPException(409 if missing_table else 500,reason)
        stage(credentials.challenge_id,"Validating compressed archive",65)
        subprocess.run(["zstd","-q","-t",str(dest)],check=True,timeout=120)
        if dest.stat().st_size == 0:
            raise RuntimeError("Empty archive")
        stage(credentials.challenge_id,"Calculating SHA-256 checksum",80)
        import hashlib, json
        from datetime import datetime, timezone
        sha = hashlib.sha256()
        with dest.open("rb") as archive:
            for chunk in iter(lambda: archive.read(1024*1024), b""):
                sha.update(chunk)
        # Metadata is descriptive, not a claim of snapshot equality or restore success.
        manifest = {"database":name,"size_bytes":dest.stat().st_size,
                    "sha256":sha.hexdigest(),"created_at":datetime.now(timezone.utc).isoformat(),
                    "archive_verified":True,"restore_verified":False,
                    "source":"cloud replica","freshness_verified":False,"pre_export_orders_observation":orders_observation,**metadata}
        audit("success","Compressed dump verified; SHA-256 "+manifest["sha256"])
        os.chmod(dest,0o600)
        (work/"ready.json").write_text(json.dumps({"actor":request.state.actor_id,"filename":dest.name,"recipient_id":recipient["recipient_id"],"manifest":manifest}))
        stage(credentials.challenge_id,"Sending completion notification",95)
        try:
            notification = send_email(db,recipient["email"],"Medisoft database export completed",
                "<p>Your requested database export is ready in the secure Medisoft dashboard.</p><p>Database: "+name+"</p><p>Archive integrity verified. Restoration has not been tested. No patient data or download link is included in this email.</p>")
        except Exception:
            notification = {"status":"failed"}
        stage(credentials.challenge_id,"Archive ready",100)
        return {"export_id":work.name,"filename":dest.name,"size_bytes":dest.stat().st_size,"manifest":manifest,"email_status":notification.get("status")}
    except HTTPException:
        mark_failure()
        cleanup()
        raise
    except Exception as exc:
        import logging
        logging.getLogger(__name__).error("Export generation failed schema=%s error_type=%s",name,type(exc).__name__)
        mark_failure()
        cleanup()
        db.rollback()
        audit("failure","Export generation failed")
        raise HTTPException(500,"Database export failed; verify dedicated account permissions and server tools")
    finally:
        if lock:
            lock.close()


@router.get("/export/{export_id}")
def download_export(export_id: str, request: Request):
    import re, json, time, shutil
    from pathlib import Path
    from fastapi import HTTPException
    from fastapi.responses import FileResponse
    from starlette.background import BackgroundTask
    from app.core.config import settings
    if request.headers.get("x-forwarded-proto") != "https":
        raise HTTPException(403,"HTTPS is required for database downloads")
    if not settings.enable_database_exports or not re.fullmatch(r"export-[a-z0-9_]{8}",export_id):
        raise HTTPException(404,"Export unavailable")
    work = Path(settings.export_dir)/export_id
    try:
        if work.is_symlink():
            raise ValueError()
        meta = json.loads((work/"ready.json").read_text())
        if not meta.get("recipient_id") or not recipient_active(meta["recipient_id"]):
            raise ValueError()
        if meta["actor"] != request.state.actor_id or not re.fullmatch(r"[A-Za-z0-9_]+\.sql\.zst",meta["filename"]):
            raise ValueError()
        dest = work/meta["filename"]
        if dest.is_symlink() or not dest.is_file() or time.time()-dest.stat().st_mtime > settings.export_expiry_minutes*60:
            raise ValueError()
    except (OSError,ValueError,KeyError):
        raise HTTPException(404,"Export unavailable or expired")
    if request.headers.get("range"):
        raise HTTPException(416,"Partial export downloads are disabled")
    # Claim the ready archive atomically so concurrent requests cannot delete it mid-transfer.
    try:
        (work/"ready.json").rename(work/"claimed.json")
    except OSError:
        raise HTTPException(409,"Export is already being downloaded")
    # Delete only this temporary export after the response finishes, never the
    # original database or a retained hourly/nightly backup. Log cleanup failures.
    def remove_export():
        import logging
        logger = logging.getLogger(__name__)
        try:
            shutil.rmtree(work)
            logger.info("Temporary export removed after transfer: %s",export_id)
        except OSError:
            logger.exception("Temporary export cleanup failed: %s",export_id)
    return FileResponse(dest,filename=dest.name,media_type="application/octet-stream",headers={"Cache-Control":"no-store","Accept-Ranges":"none"},background=BackgroundTask(remove_export))

@router.post("/download/{center_id}/{kind}")
def download_backup(center_id: str, kind: str, request: Request, credentials: Verify, db: Session = Depends(get_db)):
    import re
    from pathlib import Path
    from fastapi import HTTPException
    from fastapi.responses import FileResponse
    from app.core.config import settings
    if request.headers.get("x-forwarded-proto") != "https":
        raise HTTPException(403,"HTTPS is required for backup downloads")
    if kind not in ("hourly","nightly") or db.execute(text("SELECT DATABASE()")).scalar() != "central_monitoring":
        raise HTTPException(404,"Backup unavailable")
    name = db.execute(text("SELECT database_name FROM health_centers WHERE id=:id"),{"id":center_id}).scalar()
    if not re.fullmatch(r"[A-Za-z0-9_]+",name or ""):
        raise HTTPException(404,"Backup unavailable")
    folder = Path(settings.hourly_backup_dir)/ (name+"_data") if kind=="hourly" else Path(settings.nightly_backup_dir)/name
    try:
        if folder.is_symlink():
            raise ValueError()
        candidates = [p for p in folder.iterdir() if re.fullmatch(r"[A-Za-z0-9_.-]+\.sql\.zst",p.name) and not p.is_symlink() and p.is_file() and p.stat().st_size>0]
        p = max(candidates,key=lambda p:p.stat().st_mtime)
        with p.open("rb"): pass
    except (OSError,ValueError):
        raise HTTPException(404,"Backup unavailable or unreadable")
    recipient = consume(request, credentials, "download", center_id+":"+kind)
    db.execute(text("INSERT INTO audit_logs(action,target_type,target_id,target_name,actor,outcome,details,created_at) VALUES ('backup_download','health_center',:id,:name,:actor,'success',:details,UTC_TIMESTAMP())"),{"id":center_id,"name":name,"actor":request.state.actor_id,"details":kind+" backup download requested by recipient "+recipient["recipient_id"]})
    db.commit()
    return FileResponse(p,filename=p.name,media_type="application/octet-stream",headers={"Cache-Control":"no-store"})
