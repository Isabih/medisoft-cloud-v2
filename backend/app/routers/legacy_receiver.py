import os
import json
import math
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
    internet_status: str = Field(default="unknown", max_length=32)
    local_table_count: int | None = Field(default=None, ge=0, le=2147483647)
    local_rows_count: int | None = Field(default=None, ge=0, le=2147483647)
    source_config_ok: bool = False
    connected_replicas: int = Field(default=0, ge=0, le=10000)
    replica_hosts: list[str] = Field(default_factory=list, max_length=100)
    sent_at: datetime | None = None
    vpn_status: str = Field(default="unknown", max_length=32)
    disk_total_gb: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    disk_free_gb: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    local_latest_time: str | None = Field(default=None, max_length=64)
    local_table_summary_json: list[dict] | str | None = None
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
        internet = payload.internet_status.lower()
        internet = internet if internet in ("online", "offline") else "unknown"
        sent = payload.sent_at
        if sent is not None:
            sent = sent.astimezone(timezone.utc).replace(tzinfo=None) if sent.tzinfo else None
        if sent is not None and abs((now - sent).total_seconds()) > 86400:
            sent = None
        size = payload.database_size_mb if payload.database_size_mb and payload.database_size_mb > 0 else None
        hosts = [h for h in payload.replica_hosts if len(h) <= 255]
        report = SourceAgentReport(foss_id=center["foss_id"],db_name=payload.db_name,channel_name=payload.channel_name,hostname=payload.hostname,mysql_status=mysql,internet_status=internet,cloud_connection="online",cpu_usage=payload.cpu_usage,ram_usage=payload.ram_usage,disk_usage=payload.disk_usage,database_size_mb=size or 0,local_size_mb=size or 0,local_table_count=payload.local_table_count or 0,local_rows_count=payload.local_rows_count or 0,source_config_ok=payload.source_config_ok,connected_replicas=payload.connected_replicas,replica_hosts_json=json.dumps(hosts),sent_at=sent,agent_version=payload.agent_version,io_running="Unknown",sql_running="Unknown",created_at=now)
        db.add(report)
        db.flush()
        # Preserve only orders aggregates; discard all other per-table statistics.
        orders_rows = orders_mb = None
        try:
            summary = payload.local_table_summary_json
            if isinstance(summary, str):
                summary = json.loads(summary)
            for entry in summary or []:
                if isinstance(entry, dict) and entry.get("table") == "orders":
                    n, mb = entry.get("rows"), entry.get("size_mb")
                    if isinstance(n, int) and not isinstance(n, bool) and 0 <= n < 2**63:
                        orders_rows = n
                    if isinstance(mb, (int,float)) and not isinstance(mb,bool) and math.isfinite(mb) and mb >= 0:
                        orders_mb = mb
                    break
        except (TypeError, ValueError):
            pass
        latest = None
        try:
            candidate = datetime.fromisoformat(payload.local_latest_time or "")
            # Legacy timestamps without timezone are reported as-is, not UTC.
            if candidate.tzinfo:
                candidate = candidate.astimezone(timezone.utc).replace(tzinfo=None)
            if 2000 <= candidate.year <= now.year and (candidate-now).total_seconds() <= 86400:
                latest = candidate
        except ValueError:
            pass
        vpn = payload.vpn_status.lower()
        total, free = payload.disk_total_gb, payload.disk_free_gb
        if total is not None and free is not None and free > total:
            free = None
        db.execute(text("""
            UPDATE central_monitoring.source_agent_reports
            SET vpn_status=:vpn,disk_total_gb=:total,disk_free_gb=:free,
                orders_estimated_rows=:orders,orders_size_mb=:orders_mb,
                source_peer_ip=:ip,reported_latest_data_time=:latest,telemetry_revision=2
            WHERE id=:id
        """), {"vpn":vpn if vpn in ("online","offline") else "unknown",
               "total":total,"free":free,"orders":orders_rows,"orders_mb":orders_mb,
               "ip":str(ip),"latest":latest,"id":report.id})
        db.execute(text("UPDATE health_centers SET last_seen=:now,agent_last_report=:now,internet_status=:internet,data_size_mb=COALESCE(:size,data_size_mb),agent_version=:version,mysql_status=:mysql,cloud_connection='online',cpu_usage=:cpu,ram_usage=:ram,disk_usage=:disk WHERE id=:id"), {"now":now,"size":size,"internet":internet,"version":payload.agent_version,"mysql":mysql,"cpu":payload.cpu_usage,"ram":payload.ram_usage,"disk":payload.disk_usage,"id":center["id"]})
        db.commit()
    return {"ok":True}
