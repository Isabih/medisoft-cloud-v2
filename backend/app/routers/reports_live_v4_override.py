"""Bounded historical operational observations, never fabricated sync totals."""
from datetime import datetime, date, timedelta, timezone
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import text
from app.core.database import get_db

router=APIRouter(prefix="/reports",tags=["reports-live-v4"])

@router.get("/operational")
def operational_live_report(from_:date|None=Query(None,alias="from"),to:date|None=None,db:Session=Depends(get_db)):
    today=datetime.now(ZoneInfo("Africa/Kigali")).date()
    end=to or today
    start=from_ or end-timedelta(days=2)
    if end<start or (end-start).days>30 or end>today:
        raise HTTPException(422,"Choose a valid report range of at most 31 days")
    if db.execute(text("SELECT DATABASE()")).scalar()!="central_monitoring":
        raise HTTPException(503,"Monitoring database unavailable")
    lo=datetime.combine(start,datetime.min.time(),tzinfo=ZoneInfo("Africa/Kigali")).astimezone(timezone.utc).replace(tzinfo=None)
    hi=datetime.combine(end+timedelta(days=1),datetime.min.time(),tzinfo=ZoneInfo("Africa/Kigali")).astimezone(timezone.utc).replace(tzinfo=None)
    params={"lo":lo,"hi":hi}
    rows=db.execute(text("""
       SELECT /*+ MAX_EXECUTION_TIME(5000) */ DATE(r.checked_at+INTERVAL 2 HOUR) AS day,
          h.id AS center_id,h.name AS center_name,h.foss_id,
          h.phone_contact_1 AS head_name,h.phone_number_1 AS head_phone,
          MAX(r.checked_at) AS last_seen,COUNT(*) AS samples,
          SUM(CASE WHEN r.io_running IN ('No','OFF','Connecting','CONNECTING') THEN 1 ELSE 0 END) AS io_down_count,
          SUM(CASE WHEN r.sql_running IN ('No','OFF') THEN 1 ELSE 0 END) AS sql_down_count,
          SUM(CASE WHEN r.io_running IN ('No','OFF','Connecting','CONNECTING') AND r.sql_running IN ('No','OFF') THEN 1 ELSE 0 END) AS both_count
       FROM cloud_replica_reports r JOIN health_centers h
         ON r.health_center_id=h.id AND r.foss_id=h.foss_id AND r.db_name=h.database_name AND r.channel_name=h.replication_channel AND r.source_host=h.source_host
       WHERE r.checked_at>=:lo AND r.checked_at<:hi
       GROUP BY day,h.id,h.name,h.foss_id,h.phone_contact_1,h.phone_number_1
       ORDER BY day DESC,h.name
    """),params).mappings().all()
    sms=db.execute(text("""
       SELECT /*+ MAX_EXECUTION_TIME(3000) */ DATE(sent_at+INTERVAL 2 HOUR) AS day,center_id,
       COUNT(*) AS attempts,
       SUM(status='delivered') AS delivered,
       SUM(recipient_role='head' AND status IN ('sent','delivered','success')) AS head_ok,
       SUM(recipient_role='admin' AND status IN ('sent','delivered','success')) AS admin_ok
       FROM sms_logs WHERE sent_at>=:lo AND sent_at<:hi GROUP BY day,center_id
    """),params).mappings().all()
    idx={(str(s["day"]),s["center_id"]):s for s in sms}
    result=[]
    for r in rows:
        s=idx.get((str(r["day"]),r["center_id"]),{})
        result.append({**dict(r),"day":str(r["day"]),"last_seen":r["last_seen"].replace(tzinfo=timezone.utc).isoformat(),
            "io_down":bool(r["io_down_count"]),"sql_down":bool(r["sql_down_count"]),"both_down":bool(r["both_count"]),
            "outdated":False,"sms_sent":int(s.get("attempts") or 0),"sms_delivered":int(s.get("delivered") or 0),
            "sms_to_head":int(s.get("head_ok") or 0),"sms_to_admin":int(s.get("admin_ok") or 0),"head_notified":bool(s.get("head_ok"))})
    return result
