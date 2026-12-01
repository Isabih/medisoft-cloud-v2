from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import text
from app.core.database import get_db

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
