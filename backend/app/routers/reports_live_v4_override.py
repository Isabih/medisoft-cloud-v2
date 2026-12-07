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
       SELECT /*+ MAX_EXECUTION_TIME(5000) */ DATE(COALESCE(r.checked_at,r.collected_at,r.created_at)+INTERVAL 2 HOUR) AS day,
          h.id AS center_id,h.name AS center_name,h.foss_id,
          h.phone_contact_1 AS head_name,h.phone_number_1 AS head_phone,
          MAX(r.checked_at) AS last_seen,COUNT(*) AS samples,
          SUM(CASE WHEN r.io_running IN ('No','OFF','Connecting','CONNECTING') THEN 1 ELSE 0 END) AS io_down_count,
          SUM(CASE WHEN r.sql_running IN ('No','OFF') THEN 1 ELSE 0 END) AS sql_down_count,
          SUM(CASE WHEN r.io_running IN ('No','OFF','Connecting','CONNECTING') AND r.sql_running IN ('No','OFF') THEN 1 ELSE 0 END) AS both_count
       FROM cloud_replica_reports r JOIN health_centers h
         ON BINARY r.foss_id=BINARY h.foss_id
         AND BINARY r.db_name=BINARY h.database_name
         AND BINARY r.channel_name=BINARY h.replication_channel
         AND BINARY r.source_host=BINARY h.source_host
       WHERE r.checked_at>=:lo AND r.checked_at<:hi
       GROUP BY day,h.id,h.name,h.foss_id,h.phone_contact_1,h.phone_number_1
       ORDER BY day DESC,h.name
    """),params).mappings().all()
    try:
        sms=db.execute(text("""
       SELECT /*+ MAX_EXECUTION_TIME(3000) */ DATE(sent_at+INTERVAL 2 HOUR) AS day,center_id,
       COUNT(*) AS attempts,
       SUM(status='delivered') AS delivered,
       SUM(recipient_role='head' AND status IN ('sent','delivered','success')) AS head_ok,
       SUM(recipient_role='admin' AND status IN ('sent','delivered','success')) AS admin_ok
       FROM sms_logs WHERE sent_at>=:lo AND sent_at<:hi GROUP BY day,center_id
    """),params).mappings().all()
    except Exception:
        db.rollback()
        sms=None
    idx={(str(s["day"]),s["center_id"]):s for s in (sms or [])}
    result=[]
    for r in rows:
        s=idx.get((str(r["day"]),r["center_id"]),{})
        result.append({**dict(r),"day":str(r["day"]),"last_seen":r["last_seen"].replace(tzinfo=timezone.utc).isoformat(),
            "io_down":bool(r["io_down_count"]),"sql_down":bool(r["sql_down_count"]),"both_down":bool(r["both_count"]),
            "outdated":False,"sms_sent":int(s.get("attempts") or 0) if sms is not None else None,"sms_delivered":int(s.get("delivered") or 0) if sms is not None else None,
            "sms_to_head":int(s.get("head_ok") or 0) if sms is not None else None,"sms_to_admin":int(s.get("admin_ok") or 0) if sms is not None else None,"head_notified":bool(s.get("head_ok")) if sms is not None else None})
    return result


@router.get("/daily")
def daily_observation_summary(from_:date|None=Query(None,alias="from"),to:date|None=None,db:Session=Depends(get_db)):
    observations=operational_live_report(from_,to,db)
    days={}
    for r in observations:
        day=days.setdefault(r["day"],{"date":r["day"],"full_sync_centers":0,"partial_centers":0,"no_data_centers":0,"total_data_volume_gb":None,"total_rows_synced":None,"center_details":[]})
        # This is a thread observation summary, not verified synchronization.
        status="partial" if r["io_down"] or r["sql_down"] else "full"
        day["partial_centers" if status=="partial" else "full_sync_centers"]+=1
        day["center_details"].append({"center_id":r["center_id"],"center_name":r["center_name"],"sync_status":status,"rows_synced":None,"data_volume_mb":None,"last_sync_time":r["last_seen"]})
    return list(days.values())
