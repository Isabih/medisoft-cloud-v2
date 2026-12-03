import json
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter
from sqlalchemy import text
from app.core.database import SessionLocal
from app.core.config import settings

router = APIRouter()


@router.get("/cloud/status")
def get_cloud_status():
    try:
        with Path(settings.cloud_status_file).open("r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("Expected object")
        stamp = datetime.fromisoformat(str(data["last_updated"]).replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            raise ValueError("Timestamp must include timezone")
        age = (datetime.now(timezone.utc) - stamp).total_seconds()
        if age < -30 or age > 90:
            return {"monitoring_status": "stale", "last_updated": data["last_updated"],
                    "age_seconds": round(age), "server_status": "unknown"}
        data["server_name"] = data.get("hostname", "Cloud")
        seconds = int(data.get("uptime_seconds", 0))
        data["uptime"] = f"{seconds // 86400}d {(seconds % 86400) // 3600}h {(seconds % 3600) // 60}m"
        for resource in ("ram", "disk"):
            total, free = data.get(f"{resource}_total_gb"), data.get(f"{resource}_free_gb")
            if resource == "disk":
                data["disk_used_gb"] = data.get("disk_used_gb")
            else:
                data[f"{resource}_used_gb"] = round(total - free, 2) if isinstance(total, (int, float)) and isinstance(free, (int, float)) and 0 <= free <= total else None
        data["disk_percent"] = data.get("disk_usage")
        data["load_average"] = ", ".join(f"{v:.2f}" for v in data.get("load_average", []))
        data["api_status"] = "online"
        data["internet_status"] = data.get("internet_status", "unknown")
        try:
            with SessionLocal() as db:
                data["database_status"] = "online" if db.execute(text("SELECT 1")).scalar() == 1 else "unknown"
        except Exception:
            data["database_status"] = "unknown"
        return {**data, "monitoring_status": "fresh", "age_seconds": round(age)}
    except (OSError, ValueError, TypeError, KeyError):
        return {"monitoring_status": "unavailable", "server_status": "unknown"}
