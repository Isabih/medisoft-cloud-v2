"""Opt-in historical collector. Only writes monitoring-owned tables."""
import time
from sqlalchemy import text
from app.services.intelligent_metrics import sample, rates
from app.core.database import SessionLocal

_previous = None
_tick = None

def collect_history():
    global _previous, _tick
    with SessionLocal() as db:
        current = sample(db)
        tick = time.monotonic()
        elapsed = tick - _tick if _tick is not None else 0
        previous = _previous if 0 < elapsed <= 45 else None
        rows = rates(previous, current, elapsed)
        config = {r["channel"]:dict(r) for r in db.execute(text("""
          SELECT c.CHANNEL_NAME AS channel, c.HOST AS host,
                 a.SERVICE_STATE AS sql_state,
                 (SELECT COUNT(*) FROM health_centers h
                  WHERE BINARY h.replication_channel=BINARY c.CHANNEL_NAME
                  AND BINARY h.source_host=BINARY c.HOST) AS registry_matches,
                 (SELECT COUNT(*) FROM performance_schema.replication_applier_filters f
                  WHERE BINARY f.CHANNEL_NAME=BINARY c.CHANNEL_NAME) AS filter_count
          FROM performance_schema.replication_connection_configuration c
          LEFT JOIN performance_schema.replication_applier_status a
            ON BINARY a.CHANNEL_NAME=BINARY c.CHANNEL_NAME
        """)).mappings()}
        for row in rows:
            c = config.get(row["channel"], {})
            db.execute(text("""
              INSERT INTO mc_intelligent_samples
              (observed_at,channel,io_state,sql_state,registry_matches,filter_count,
               received_bytes,bytes_per_second,handler_operations,handler_operations_per_second,interval_seconds)
              VALUES (:observed_at,:channel,:io_state,:sql_state,:registry_matches,:filter_count,
               :received_bytes,:bytes_per_second,:handler_operations,:handler_operations_per_second,:interval_seconds)
            """),dict(row, observed_at=current["observed_at"].replace(tzinfo=None),
                sql_state=c.get("sql_state"),registry_matches=c.get("registry_matches"),
                filter_count=c.get("filter_count"),interval_seconds=elapsed if previous else None))
        db.commit()
        _previous, _tick = current, tick
        return len(rows)

def history(db):
    """Trailing hour: interval-end attribution, not exact boundary accounting."""
    if db.execute(text("SELECT DATABASE()")).scalar() != "central_monitoring":
        raise RuntimeError("Wrong database")
    latest = db.execute(text("""
      SELECT s.channel,s.observed_at,s.io_state,s.sql_state,s.registry_matches,s.filter_count,
             s.bytes_per_second,s.handler_operations_per_second
      FROM mc_intelligent_samples s
      JOIN (SELECT channel, MAX(id) AS id FROM mc_intelligent_samples
            WHERE observed_at >= UTC_TIMESTAMP(6)-INTERVAL 1 HOUR GROUP BY channel) l ON l.id=s.id
      ORDER BY s.channel
    """)).mappings().all()
    totals = {r["channel"]:dict(r) for r in db.execute(text("""
      SELECT channel,SUM(received_bytes) AS received_bytes,
             SUM(CASE WHEN received_bytes IS NOT NULL THEN interval_seconds ELSE 0 END) AS covered_seconds
      FROM mc_intelligent_samples WHERE observed_at > UTC_TIMESTAMP(6)-INTERVAL 1 HOUR
      GROUP BY channel
    """)).mappings()}
    now = db.execute(text("SELECT UTC_TIMESTAMP(6)")).scalar()
    out=[]
    for r in latest:
        item=dict(r)
        t=totals.get(r["channel"],{})
        item["observed_at"]=r["observed_at"].isoformat()+"Z"
        item["stale"]=(now-r["observed_at"]).total_seconds()>60
        item["received_mb_hour"]=float(t["received_bytes"])/1000000 if t.get("received_bytes") is not None else None
        item["covered_seconds"]=float(t.get("covered_seconds") or 0)
        if item["stale"]:
            item["bytes_per_second"]=None
            item["handler_operations_per_second"]=None
        out.append(item)
    from app.services.intelligent_guardian import inspect_configuration, classify
    states={r["channel"]:r["state"] for r in inspect_configuration(db)}
    for item in out:
        item["configuration_state"]=states.get(item["channel"],"unknown")
        item["findings"]=classify(item["io_state"],item["sql_state"],item["registry_matches"],item["configuration_state"])
    return {"configuration":states,"channels":out,"hour_basis":"sample end time; partial coverage; includes protocol traffic"}

