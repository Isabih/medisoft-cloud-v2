import os
import secrets
import ipaddress
from datetime import datetime, timezone
from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from app.core.database import SessionLocal
from app.models.hybrid_monitoring import SourceAgentReport

router = APIRouter()

class Report(BaseModel):
    foss_id: str = Field(max_length=64)
    db_name: str = Field(max_length=128)
    channel_name: str = Field(max_length=128)
    hostname: str = Field(max_length=255)
    mysql_status: str = Field(max_length=32)
    cpu_usage: float = Field(ge=0, le=100)
    ram_usage: float = Field(ge=0, le=100)
    disk_usage: float = Field(ge=0, le=100)
    database_size_mb: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    agent_version: str = Field(default="legacy", max_length=50)

def normalize(value):
    return value.lstrip("0") or "0" if value.isdecimal() else value

@router.post("/internal/legacy-heartbeat")
def receive(payload: Report, request: Request):
    key = os.environ.get("LEGACY_PROXY_SECRET", "")
    if len(key) < 32 or not secrets.compare_digest(key, request.headers.get("x-legacy-secret", "")):
        raise HTTPException(403, "Forbidden")
    try:
        ip = ipaddress.IPv4Address(request.headers.get("x-legacy-peer", ""))
        if ip not in ipaddress.IPv4Network("100.64.0.0/10"):
            raise ValueError()
    except ValueError:
        raise HTTPException(403, "Forbidden")
    with SessionLocal() as db:
        if db.execute(text("SELECT DATABASE()")).scalar() != "central_monitoring":
            raise HTTPException(503, "Monitoring database unavailable")
        rows = db.execute(text("SELECT id,foss_id,database_name,replication_channel,source_host FROM health_centers WHERE database_name=:db AND replication_channel=:channel AND source_host=:ip"), {"db":payload.db_name,"channel":payload.channel_name,"ip":str(ip)}).mappings().all()
        matches = [r for r in rows if r["database_name"] == payload.db_name and r["replication_channel"] == payload.channel_name and r["source_host"] == str(ip) and normalize(r["foss_id"]) == normalize(payload.foss_id)]
        if len(matches) != 1:
            raise HTTPException(403, "Unregistered facility identity")
        center = matches[0]
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        mysql = payload.mysql_status.lower()
        mysql = mysql if mysql in ("online","offline") else "unknown"
        db.add(SourceAgentReport(foss_id=center["foss_id"],db_name=payload.db_name,channel_name=payload.channel_name,hostname=payload.hostname,mysql_status=mysql,internet_status="unknown",cloud_connection="online",cpu_usage=payload.cpu_usage,ram_usage=payload.ram_usage,disk_usage=payload.disk_usage,database_size_mb=payload.database_size_mb or 0,local_size_mb=payload.database_size_mb or 0,agent_version=payload.agent_version,io_running="Unknown",sql_running="Unknown",created_at=now))
        db.execute(text("UPDATE health_centers SET last_seen=:now,agent_last_report=:now,internet_status='unknown',data_size_mb=COALESCE(:size,data_size_mb),agent_version=:version,mysql_status=:mysql,cloud_connection='online',cpu_usage=:cpu,ram_usage=:ram,disk_usage=:disk WHERE id=:id"), {"now":now,"size":payload.database_size_mb,"version":payload.agent_version,"mysql":mysql,"cpu":payload.cpu_usage,"ram":payload.ram_usage,"disk":payload.disk_usage,"id":center["id"]})
        db.commit()
    return {"ok":True}
