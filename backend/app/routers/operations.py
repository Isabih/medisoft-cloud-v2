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
