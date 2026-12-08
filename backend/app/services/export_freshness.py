"""Bounded, read-only observation of the latest recorded orders timestamp."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import re
import os
import subprocess
import stat
from pathlib import Path

KIGALI = ZoneInfo("Africa/Kigali")

def classify(age):
    if age < 0:
        return "unknown"
    if age <= 6*3600:
        return "green"
    if age < 24*3600:
        return "blue"
    return "red"

def observe_orders(name):
    result = {"status":"unknown","latest_order_at":None,"age_seconds":None,
              "checked_at":datetime.now(timezone.utc).isoformat(),"timezone":"Africa/Kigali",
              "reason":"Latest orders timestamp unavailable"}
    if not re.fullmatch(r"[A-Za-z0-9_]+",name or "") or name.lower() in {"mysql","sys","performance_schema","information_schema","central_monitoring"}:
        return result
    config = Path(os.environ.get("MEDISOFT_EXPORT_MY_CNF","/etc/medisoft-v4/export.cnf"))
    try:
        st=config.stat()
        if config.is_symlink() or not stat.S_ISREG(st.st_mode) or st.st_mode & 0o077:
            return result
        def query(sql):
            return subprocess.check_output(["mysql","--defaults-extra-file="+str(config),"--batch","--skip-column-names","--connect-timeout=3","--execute",sql,name],stderr=subprocess.DEVNULL,timeout=8,text=True).strip()
        schema=query("SELECT DATA_TYPE FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='orders' AND COLUMN_NAME='time'")
        if schema != "timestamp":
            result["reason"]="Confirmed orders.time TIMESTAMP column unavailable; no date-only estimate used"
            return result
        # Explicit UTC session avoids host/session timezone ambiguity. Only aggregate output leaves MySQL.
        value=query("SET SESSION time_zone='+00:00'; SELECT /*+ MAX_EXECUTION_TIME(3000) */ MAX("+chr(96)+"time"+chr(96)+") FROM orders")
        if value in ("","NULL"):
            result["reason"]="No recorded order timestamps"
            return result
        stamp=datetime.fromisoformat(value).replace(tzinfo=timezone.utc)
        now=datetime.now(timezone.utc)
        age=(now-stamp).total_seconds()
        result.update(latest_order_at=stamp.astimezone(KIGALI).isoformat(),checked_at=now.isoformat(),
                      age_seconds=int(age),status=classify(age),reason="Latest recorded orders.time on cloud replica" if age>=0 else "Future order timestamp; check clock or data")
    except (OSError,subprocess.SubprocessError,ValueError,OverflowError):
        result["reason"]="Orders timestamp query failed or exceeded safe timeout"
    return result
