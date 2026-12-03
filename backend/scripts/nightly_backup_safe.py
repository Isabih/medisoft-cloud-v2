"""Opt-in nightly backup of registered replicas; no replication modifications."""
import os
import re
import stat
import shutil
import subprocess
import tempfile
import fcntl
from pathlib import Path
from datetime import datetime, timezone
from sqlalchemy import text
from app.core.config import settings
from app.core.database import SessionLocal

def run():
    if not settings.enable_nightly_backups:
        raise SystemExit("Nightly backups disabled")
    cfg=Path(os.environ.get("MEDISOFT_EXPORT_MY_CNF","/etc/medisoft-v4/export.cnf"))
    root=Path(settings.nightly_backup_dir)
    if cfg.is_symlink() or not stat.S_ISREG(cfg.stat().st_mode) or cfg.stat().st_mode & 0o077:
        raise RuntimeError("Unsafe credential file")
    if root.is_symlink() or not root.is_dir() or root.stat().st_mode & 0o077:
        raise RuntimeError("Private nightly directory required")
    with SessionLocal() as db:
        if db.execute(text("SELECT DATABASE()")).scalar()!="central_monitoring":
            raise RuntimeError("Wrong monitoring database")
        centers=db.execute(text("SELECT id,name,database_name FROM health_centers")).mappings().all()
    failures=0
    with open(root/".nightly.lock","a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        for c in centers:
            name=c["database_name"]
            if not re.fullmatch(r"[A-Za-z0-9_]+",name or "") or name.lower() in {"mysql","sys","information_schema","performance_schema","central_monitoring"}:
                failures+=1
                continue
            folder=root/name
            folder.mkdir(mode=0o700,exist_ok=True)
            if folder.is_symlink() or folder.stat().st_mode & 0o077:
                failures+=1
                continue
            ok=False
            for attempt in range(2):
                if shutil.disk_usage(root).free < 2*1024**3:
                    break
                try:
                    with tempfile.TemporaryDirectory(prefix=".nightly-",dir=folder) as tmp:
                        dest=Path(tmp)/"backup.sql.zst"
                        with open(Path(tmp)/"stderr","wb") as err:
                            dump=subprocess.Popen(["mysqldump","--defaults-extra-file="+str(cfg),"--single-transaction","--quick","--routines","--triggers","--events","--hex-blob","--no-tablespaces","--set-gtid-purged=OFF",name],stdout=subprocess.PIPE,stderr=err)
                            try:
                                z=subprocess.run(["zstd","-q","-T1","-6","-o",str(dest)],stdin=dump.stdout,stderr=err,timeout=900)
                                dump.stdout.close()
                                if dump.wait(timeout=15) or z.returncode:
                                    raise RuntimeError("Dump failed")
                            finally:
                                if dump.poll() is None:
                                    dump.kill()
                                    dump.wait()
                        subprocess.run(["zstd","-q","-t",str(dest)],check=True,timeout=180)
                        if not dest.stat().st_size:
                            raise RuntimeError("Empty archive")
                        stamp=datetime.now(timezone.utc).strftime("%Y-%m-%d_%H-%M-%S_UTC")
                        os.chmod(dest,0o600)
                        os.replace(dest,folder/(stamp+".sql.zst"))
                        ok=True
                    break
                except Exception:
                    print(name,"attempt",attempt+1,"failed",flush=True)
            print(name,"success" if ok else "failed",flush=True)
            failures+=not ok
    if failures:
        raise SystemExit(1)
if __name__=="__main__":
    run()
