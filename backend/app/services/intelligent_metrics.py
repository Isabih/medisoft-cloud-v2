"""Read-only monitoring primitives. Rates are not committed row counts."""
from datetime import datetime, timezone
from sqlalchemy import text

RECEIVERS = """
SELECT r.CHANNEL_NAME AS channel, r.THREAD_ID AS thread_id,
 r.SERVICE_STATE AS state, r.LAST_ERROR_NUMBER AS error_code,
 CAST(s.VARIABLE_VALUE AS DECIMAL(30,0)) AS received
FROM performance_schema.replication_connection_status r
LEFT JOIN performance_schema.status_by_thread s
 ON s.THREAD_ID=r.THREAD_ID AND s.VARIABLE_NAME='Bytes_received'
"""
WORKERS = """
SELECT w.CHANNEL_NAME AS channel, w.WORKER_ID AS worker,
 w.THREAD_ID AS thread_id, w.SERVICE_STATE AS state,
 w.LAST_ERROR_NUMBER AS error_code, s.VARIABLE_NAME AS metric,
 CAST(s.VARIABLE_VALUE AS DECIMAL(30,0)) AS value
FROM performance_schema.replication_applier_status_by_worker w
LEFT JOIN performance_schema.status_by_thread s
 ON s.THREAD_ID=w.THREAD_ID AND s.VARIABLE_NAME IN
 ('Handler_write','Handler_update','Handler_delete')
"""

def sample(db):
    if db.execute(text("SELECT DATABASE()")).scalar() != "central_monitoring":
        raise RuntimeError("Monitoring database identity mismatch")
    server = db.execute(text("SELECT @@server_uuid")).scalar()
    uptime = int(db.execute(text("SELECT VARIABLE_VALUE FROM performance_schema.global_status WHERE VARIABLE_NAME='Uptime'")).scalar())
    receivers = [dict(r) for r in db.execute(text(RECEIVERS)).mappings()]
    workers = [dict(r) for r in db.execute(text(WORKERS)).mappings()]
    return {"server":server,"uptime":uptime,
            "observed_at":datetime.now(timezone.utc),
            "receivers":receivers,"workers":workers}

def counter_delta(previous, current, key):
    if not previous or not current or previous.get("state") != "ON" or current.get("state") != "ON":
        return None
    if previous.get("thread_id") is None or previous["thread_id"] != current.get("thread_id"):
        return None
    if previous.get(key) is None or current.get(key) is None:
        return None
    a,b=int(previous[key]),int(current[key])
    return b-a if b>=a>=0 else None

def rates(previous, current, elapsed):
    """elapsed is measured by the caller using a monotonic clock."""
    valid = bool(previous and elapsed>0 and current["server"]==previous["server"]
                 and current["uptime"]>=previous["uptime"]
                 and abs(current["uptime"]-previous["uptime"]-elapsed)<=3)
    old_rx={r["channel"]:r for r in previous["receivers"]} if valid else {}
    old_w={(r["channel"],r["worker"],r["metric"]):r for r in previous["workers"]} if valid else {}
    output=[]
    for r in current["receivers"]:
        ch=r["channel"]
        delta=counter_delta(old_rx.get(ch),r,"received")
        ws=[w for w in current["workers"] if w["channel"]==ch]
        ds=[counter_delta(old_w.get((ch,w["worker"],w["metric"])),w,"value") for w in ws]
        current_keys={(ch,w["worker"],w["metric"]) for w in ws}
        prior_keys={k for k in old_w if k[0]==ch}
        complete=bool(ws and current_keys==prior_keys and all(d is not None for d in ds)
                      and all(w["metric"] in ("Handler_write","Handler_update","Handler_delete") for w in ws))
        output.append({"channel":ch,"io_state":r["state"],"received_bytes":delta,
                       "bytes_per_second":delta/elapsed if delta is not None else None,
                       "handler_operations":sum(ds) if complete else None,
                       "handler_operations_per_second":sum(ds)/elapsed if complete else None})
    return output
