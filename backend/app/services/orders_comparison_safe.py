"""Read-only, selected-facility orders comparison. Never reads patient rows."""
import re
import os
import threading
import time

_count_lock = threading.Lock()
_count_cache = {}
from datetime import datetime, timezone, timedelta
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

def exact_cloud_count(db, name):
    # Serialize expensive counts across facilities; cache failures too.
    with _count_lock:
        cached = _count_cache.get(name)
        if cached and time.monotonic() - cached[0] < 600:
            return cached[1]
        try:
            value = int(db.execute(text("SELECT /*+ MAX_EXECUTION_TIME(3000) */ COUNT(*) FROM `" + name + "`.`orders`")).scalar())
            result = (value, datetime.now(timezone.utc).isoformat(), "Exact cloud count; independently sampled")
        except SQLAlchemyError:
            db.rollback()
            result = (None, None, "Exact count timed out or permission unavailable")
        if len(_count_cache) >= 512:
            _count_cache.pop(next(iter(_count_cache)))
        _count_cache[name] = (time.monotonic(), result)
        return result

def compare_orders(db, center):
    name=center["database_name"]
    now=datetime.now(timezone.utc)
    result={"checked_at":now.isoformat(),"cloud_clock":now.isoformat(),
            "local_clock":center.get("sent_at"),"local_orders_estimate":center.get("orders_estimated_rows"),
            "local_orders_mb":center.get("orders_size_mb"),"local_tables":center.get("local_table_count"),
            "local_status":center.get("mysql_status","unknown"),
            "cloud_status":"unknown","cloud_orders_estimate":None,"cloud_orders_exact":None,
            "cloud_orders_today":None,"cloud_orders_mb":None,"columns":[],"indexes":[],
            "count_similarity_percent":None,"estimated_difference":None,"cloud_orders_tables":None,
            "comparison_status":"unverified","metadata_reason":None,"exact_reason":"Exact cloud count is disabled to protect replication performance","today_reason":"Configure confirmed transaction date column and timezone"}
    if not re.fullmatch(r"[A-Za-z0-9_]+",name or "") or name.lower() in {"mysql","sys","information_schema","performance_schema","central_monitoring"}:
        return result
    try:
        result["cloud_clock"]=db.execute(text("SELECT UTC_TIMESTAMP()")).scalar().replace(tzinfo=timezone.utc).isoformat()
        result["cloud_status"]="online"
        rows=db.execute(text("SELECT COLUMN_NAME,DATA_TYPE FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=:s AND TABLE_NAME='orders' ORDER BY ORDINAL_POSITION"),{"s":name}).mappings().all()
        result["columns"]=[dict(r) for r in rows]
        result["indexes"]=[dict(r) for r in db.execute(text("SELECT INDEX_NAME,COLUMN_NAME,SEQ_IN_INDEX,NON_UNIQUE,IS_VISIBLE FROM information_schema.STATISTICS WHERE TABLE_SCHEMA=:s AND TABLE_NAME='orders' ORDER BY INDEX_NAME,SEQ_IN_INDEX"),{"s":name}).mappings().all()]
        meta=db.execute(text("SELECT TABLE_ROWS AS n,(DATA_LENGTH+INDEX_LENGTH)/1048576 AS mb FROM information_schema.TABLES WHERE TABLE_SCHEMA=:s AND TABLE_NAME='orders'"),{"s":name}).mappings().first()
        if not meta:
            result["comparison_status"]="metadata_unavailable"
            result["metadata_reason"]="Cloud orders metadata is not visible to the monitoring account, or the registered orders table does not exist. Verify the exact schema and scoped privileges."
            result["today_reason"]="Daily count unavailable until orders metadata is accessible"
            return result
        result["comparison_status"]="estimated_only"
        result["cloud_orders_tables"]=1
        result["cloud_orders_estimate"]=int(meta["n"]) if meta["n"] is not None else None
        result["cloud_orders_mb"]=float(meta["mb"]) if meta["mb"] is not None else None
        a,b=result["local_orders_estimate"],result["cloud_orders_estimate"]
        if a is not None and b is not None:
            result["estimated_difference"]=a-b
            result["count_similarity_percent"]=round(100*min(a,b)/max(a,b),2) if max(a,b)>0 else 100
        # Exact cloud count only when explicitly requested by server configuration.
        if os.getenv("MEDISOFT_ORDERS_EXACT_COUNT","false").lower()=="true":
            result["cloud_orders_exact"], result["cloud_exact_sampled_at"], result["exact_reason"] = exact_cloud_count(db, name)
        date_col=os.getenv("MEDISOFT_ORDERS_DATE_COLUMN","date")
        basis=os.getenv("MEDISOFT_ORDERS_DATE_BASIS","Africa/Kigali")
        valid={r["COLUMN_NAME"]:r["DATA_TYPE"] for r in rows}
        leading_indexes={r["COLUMN_NAME"] for r in result["indexes"] if r["SEQ_IN_INDEX"]==1 and r["IS_VISIBLE"]=="YES"}
        if date_col not in valid:
            result["today_reason"]="Configured date column is not visible to the monitoring account"
            return result
        if date_col and date_col not in leading_indexes:
            result["today_reason"]="Daily count requires a confirmed leading date index; no expensive table scan performed"
            return result
        if re.fullmatch(r"[A-Za-z0-9_]+",date_col) and valid.get(date_col) in ("date","datetime","timestamp") and basis in ("UTC","Africa/Kigali"):
            from zoneinfo import ZoneInfo
            day=now.astimezone(ZoneInfo("Africa/Kigali")).date()
            result["orders_day"]=day.isoformat()
            start=datetime.combine(day,datetime.min.time(),tzinfo=ZoneInfo("Africa/Kigali"))
            end=start+timedelta(days=1)
            if valid[date_col]=="date":
                lo,hi=day,day+timedelta(days=1)
            else:
                if valid[date_col]=="timestamp":
                    # Convert explicitly using the current SQL session timezone.
                    lo,hi=start.astimezone(timezone.utc).replace(tzinfo=None),end.astimezone(timezone.utc).replace(tzinfo=None)
                    result["cloud_orders_today"]=db.execute(text(f"SELECT /*+ MAX_EXECUTION_TIME(3000) */ COUNT(`{date_col}`) FROM `{name}`.`orders` WHERE `{date_col}` >= FROM_UNIXTIME(:lo) AND `{date_col}` < FROM_UNIXTIME(:hi)"),{"lo":start.timestamp(),"hi":end.timestamp()}).scalar()
                    result["today_reason"]="Cloud replica, Kigali calendar day"
                    return result
                zone=ZoneInfo(basis)
                lo,hi=start.astimezone(zone).replace(tzinfo=None),end.astimezone(zone).replace(tzinfo=None)
            result["cloud_orders_today"]=db.execute(text(f"SELECT /*+ MAX_EXECUTION_TIME(3000) */ COUNT(`{date_col}`) FROM `{name}`.`orders` WHERE `{date_col}` >= :lo AND `{date_col}` < :hi"),{"lo":lo,"hi":hi}).scalar()
            result["today_reason"]="Cloud replica, Kigali calendar day"
    except SQLAlchemyError as exc:
        db.rollback()
        errno=getattr(getattr(exc,"orig",None),"args",())
        code=errno[0] if errno and isinstance(errno[0],int) else None
        result["today_reason"]="Orders query unavailable or timed out"+(f" (MySQL error {code})" if code else "")+"; verify scoped permissions"
        if result["cloud_orders_exact"] is None:
            result["exact_reason"]="Exact count unavailable or not enabled"
        if result["cloud_orders_tables"] is None:
            result["metadata_reason"]="Cloud metadata query failed; verify monitoring account access"
    return result
