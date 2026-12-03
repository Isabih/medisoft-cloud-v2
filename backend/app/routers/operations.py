"""Operations Center — high-level, single-pane-of-glass metrics."""
from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.services.health_score import compute_health_score

router = APIRouter(prefix="/operations", tags=["operations"])




@router.get("/summary")
def operations_summary(db: Session = Depends(get_db)):
    from app.routers.health_centers import list_health_centers
    centers = list_health_centers(db)
    def count_status(status):
        return sum(c["status"] == status for c in centers)
    def count_thread(key, values):
        return sum(c.get(key) in values for c in centers)
    io = count_thread("replica_io", ("Yes",))
    sql = count_thread("replica_sql", ("Yes",))
    io_failed = count_thread("replica_io", ("No", "Connecting"))
    sql_failed = count_thread("replica_sql", ("No",))
    lags = [float(c["seconds_behind"]) for c in centers if c.get("seconds_behind") is not None]
    return {
        "total_centers": len(centers), "online": count_status("online"),
        "partial": count_status("partial"), "offline": count_status("offline"),
        "unknown": count_status("unknown"), "databases_monitored": len(centers),
        "io_running": io, "sql_running": sql, "io_failed": io_failed, "sql_failed": sql_failed,
        "io_unknown": len(centers)-io-io_failed, "sql_unknown": len(centers)-sql-sql_failed,
        "alerts_today": db.execute(text("SELECT COUNT(*) FROM alerts WHERE created_at >= UTC_DATE() - INTERVAL 2 HOUR")).scalar(),
        "critical_open": db.execute(text("SELECT COUNT(*) FROM alerts WHERE resolved_at IS NULL AND severity='critical'")).scalar(),
        "avg_replication_lag_seconds": round(sum(lags)/len(lags), 1) if lags else None,
    }

@router.get("/map")
def operations_map(db: Session = Depends(get_db)):
    from app.routers.health_centers import list_health_centers
    fields = ("id", "name", "province", "district", "latitude", "longitude", "status",
              "internet_status", "mysql_status", "cpu_usage", "ram_usage", "disk_usage", "last_seen")
    return [{**{k:c.get(k) for k in fields}, "health_score": None,
             "io_running":c.get("replica_io"), "sql_running":c.get("replica_sql"),
             "seconds_behind":c.get("seconds_behind"),
             "health_status":{"online":"healthy","partial":"warning","offline":"offline"}.get(c["status"],"unknown")}
            for c in list_health_centers(db)]


@router.get("/channels")
def inspect_channels(db: Session = Depends(get_db)):
    """Inspect every configured channel, including unregistered sources."""
    from datetime import datetime, timezone
    from fastapi import HTTPException
    try:
        rows = db.execute(text("""
            SELECT c.CHANNEL_NAME AS channel_name, c.HOST AS source_host,
                   c.PORT AS source_port, cs.SERVICE_STATE AS io_thread,
                   ap.SERVICE_STATE AS sql_thread,
                   cs.LAST_ERROR_NUMBER AS io_error_number,
                   cs.LAST_ERROR_MESSAGE AS io_error
            FROM performance_schema.replication_connection_configuration c
            LEFT JOIN performance_schema.replication_connection_status cs USING (CHANNEL_NAME)
            LEFT JOIN performance_schema.replication_applier_status ap USING (CHANNEL_NAME)
            ORDER BY c.CHANNEL_NAME
        """)).mappings().all()
        registered = db.execute(text("SELECT id,name,replication_channel,source_host FROM health_centers")).mappings().all()
    except Exception:
        raise HTTPException(503, "Replication inspection unavailable; verify monitoring account permissions")
    registry = {(r["replication_channel"],r["source_host"]):r for r in registered}
    result = []
    for row in rows:
        r = dict(row)
        match = registry.get((r["channel_name"],r["source_host"]))
        io, sql = r["io_thread"], r["sql_thread"]
        if sql == "OFF":
            diagnosis = "SQL applier stopped; inspect applier error before recovery"
        elif io == "CONNECTING":
            diagnosis = "IO reconnecting; verify VPN, source MySQL and IO error"
        elif io == "OFF":
            diagnosis = "IO receiver stopped; inspect connection error"
        elif io == "ON" and sql == "ON":
            diagnosis = "Both threads running; lag and data integrity not established"
        else:
            diagnosis = "Thread state unavailable"
        result.append({**r,"registered":bool(match),"center_id":match["id"] if match else None,
                       "diagnosis":diagnosis,"seconds_behind":None})
    return {"checked_at":datetime.now(timezone.utc).isoformat(),"channels":result}


@router.get("/channel-diagnosis")
def channel_diagnosis(channel: str, db: Session = Depends(get_db)):
    """Read-only diagnostics against the configured source, never a caller-supplied host."""
    import ipaddress
    import socket
    import subprocess
    import time
    from datetime import datetime, timezone
    from fastapi import HTTPException
    if len(channel)>128 or db.execute(text("SELECT DATABASE()")).scalar()!="central_monitoring":
        raise HTTPException(400,"Invalid inspection request")
    rows=inspect_channels(db)["channels"]
    row=next((r for r in rows if r["channel_name"]==channel),None)
    if row is None:
        raise HTTPException(404,"Channel not found")
    checks=[]
    def add(label,state,detail):
        checks.append({"label":label,"state":state,"detail":detail})
    add("Cloud MySQL","online","Performance schema query succeeded")
    local=None
    if row["center_id"]:
        local=db.execute(text("""
            SELECT r.mysql_status,r.internet_status,r.vpn_status,r.source_config_ok,r.connected_replicas,r.created_at, TIMESTAMPDIFF(SECOND,r.created_at,UTC_TIMESTAMP()) AS age_seconds
            FROM source_agent_reports r JOIN health_centers h
              ON r.foss_id=h.foss_id AND r.db_name=h.database_name AND r.channel_name=h.replication_channel
            WHERE h.id=:id AND r.source_peer_ip=h.source_host
              AND r.created_at <= UTC_TIMESTAMP()
            ORDER BY r.id DESC LIMIT 1
        """),{"id":row["center_id"]}).mappings().first()
    fresh = bool(local and 0 <= local["age_seconds"] <= 180)
    add("Local agent","online" if fresh else "offline" if row["center_id"] else "not_registered",f"Last authenticated report {local['age_seconds']} seconds ago" if local else "No authenticated report for this channel")
    for key,label in (("mysql_status","Local MySQL"),("internet_status","Local Internet"),("vpn_status","Local VPN")):
        add(label,local[key] if fresh else "unknown", "Fresh agent report" if fresh else f"Last known: {local[key]} ({local['age_seconds']}s ago)" if local else "No authenticated agent report")
    add("Local source configuration","online" if fresh and local["source_config_ok"] else "unknown","Agent-reported configuration; not a replication login test")
    vpn=tcp=False
    try:
        ip=ipaddress.IPv4Address(row["source_host"])
        port=int(row["source_port"])
        if ip not in ipaddress.IPv4Network("100.64.0.0/10") or port!=3306:
            raise ValueError()
        host=str(ip)
        try:
            p=subprocess.run(["tailscale","ping","--c=1","--timeout=3s",host],capture_output=True,timeout=5,text=True)
            vpn=p.returncode==0
            add("Cloud to source VPN","online" if vpn else "unverified","Tailscale ping succeeded" if vpn else "No successful Tailscale ping")
        except (OSError,subprocess.TimeoutExpired):
            add("Cloud to source VPN","unknown","Probe unavailable or timed out")
        try:
            t=time.monotonic()
            with socket.create_connection((host,port),timeout=3):
                tcp=True
                add("Source MySQL TCP port","online",f"TCP accepted in {(time.monotonic()-t)*1000:.0f} ms; authentication not tested")
        except OSError:
            add("Source MySQL TCP port","unverified","Connection failed or timed out")
    except (ValueError,TypeError):
        add("Network probes","unknown","Only configured Tailscale IPv4 MySQL port 3306 is eligible")
    from app.services.replica_diagnosis import replica_status, analyze
    snapshot=replica_status(db,channel)
    fields=snapshot.get("fields",{})
    code=row.get("io_error_number")
    if row["io_thread"]=="ON":
        reason="Receiver currently running; historical errors may no longer apply."
        solution="Refresh and monitor measured lag; do not restart replication."
    elif code in (1045,1130):
        reason="MySQL reported an authentication or host authorization error."
        solution="Verify replication account host grants, credentials and TLS policy on the source. Do not reset the channel."
    elif code in (1236,1593):
        reason="Replication source reported a binary-log or replication configuration error."
        solution="Review source binary-log availability, GTID and channel configuration with the DBA before any recovery."
    elif tcp:
        reason="Source TCP port is reachable now, but the receiver has not established a replication session. Network reachability alone does not prove authentication or replication protocol success."
        solution="Inspect the exact IO error and source MySQL logs, verify replication credentials, TLS settings and connection limits; allow the existing retry cycle to run."
    elif vpn:
        reason="VPN responds but the source MySQL TCP connection was not established."
        solution="Verify MySQL listener, bind address and source firewall for the configured VPN IP and port."
    else:
        reason="Source connectivity could not be verified; a VPN, routing, firewall or local service issue remains possible."
        solution="Check source Tailscale status and local MySQL service, then repeat the TCP and VPN probes."
    analysis=analyze(row,snapshot,checks)
    return {"channel":channel,"checked_at":datetime.now(timezone.utc).isoformat(),
            "checks":checks,"io_thread":fields.get("Replica_IO_Running") or row["io_thread"],
            "sql_thread":fields.get("Replica_SQL_Running") or row["sql_thread"],
            "io_error":fields.get("Last_IO_Error") or row["io_error"],
            "sql_error":fields.get("Last_SQL_Error"),
            "io_error_number":fields.get("Last_IO_Errno",code),
            "seconds_behind":fields.get("Seconds_Behind_Source"),
            "snapshot":snapshot,"analysis":analysis,"reason":analysis["reason"],
            "solution":" ".join(analysis["actions"])}


@router.get("/channel-ai")
def channel_ai(channel: str, db: Session = Depends(get_db)):
    from app.core.config import settings
    from app.services.local_replica_ai import analyze_with_ai
    if not settings.enable_local_ai:
        return {"status":"disabled"}
    evidence=channel_diagnosis(channel,db)
    db.rollback()
    return {**analyze_with_ai(evidence),"checked_at":evidence["checked_at"]}
