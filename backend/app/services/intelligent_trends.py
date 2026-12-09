"""Bounded historical series; missing samples are not zero."""
from sqlalchemy import text

def series(db,channel):
    if db.execute(text("SELECT DATABASE()")).scalar()!="central_monitoring":
        raise RuntimeError("Wrong database")
    rows=db.execute(text("""
      SELECT FROM_UNIXTIME(FLOOR(UNIX_TIMESTAMP(observed_at)/300)*300) AS bucket,
             SUM(received_bytes) AS received_bytes,
             SUM(CASE WHEN received_bytes IS NOT NULL THEN interval_seconds ELSE 0 END) AS coverage,
             SUM(handler_operations) AS operations,
             SUM(CASE WHEN handler_operations IS NOT NULL THEN interval_seconds ELSE 0 END) AS op_coverage
      FROM mc_intelligent_samples WHERE BINARY channel=BINARY :channel
        AND observed_at>=UTC_TIMESTAMP()-INTERVAL 24 HOUR
      GROUP BY bucket ORDER BY bucket
    """),{"channel":channel}).mappings()
    return [{"at":r["bucket"].isoformat()+"Z",
             "received_mb":float(r["received_bytes"])/1e6 if r["received_bytes"] is not None else None,
             "coverage_seconds":float(r["coverage"] or 0),
             "handler_ops_per_second":float(r["operations"])/float(r["op_coverage"]) if r["operations"] is not None and r["op_coverage"] else None} for r in rows]

def disk_forecast(samples):
    """Simple linear exhaustion estimate, only with a sustained decline."""
    if len(samples)<3: return None
    ordered=sorted(samples)
    if any(a[0]>=b[0] or a[1]<=b[1] for a,b in zip(ordered,ordered[1:])): return None
    span=ordered[-1][0]-ordered[0][0]
    if span<3600 or ordered[-1][1]<0: return None
    rate=(ordered[0][1]-ordered[-1][1])/span
    return ordered[-1][1]/rate if rate>0 else None
