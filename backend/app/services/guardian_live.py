"""Read-only live Guardian inspection; no AI or automatic repair."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import ipaddress
import re
import socket
import subprocess
import threading
import time
from sqlalchemy import text
from app.core.database import SessionLocal

_lock = threading.Lock()
_cache = None
_cached_at = 0
VPN = ipaddress.ip_network("100.64.0.0/10")
ERRORS = {
    1049: ("Unknown database", "Verify whether the missing schema belongs in this channel; compare source and replica before recovery."),
    1146: ("Missing table", "Compare table definitions and source/replica schema."),
    1032: ("Expected row not found", "Investigate the affected transaction and compare consistent snapshots."),
    1062: ("Duplicate key", "Investigate conflicting records before attempting recovery."),
    1045: ("Authentication rejected", "Verify replication credentials and source account authorization."),
    1130: ("Source host not authorized", "Verify source account host grants."),
    2003: ("Source connection failed", "Check source power, Internet, VPN, listener and firewall."),
    2013: ("Connection lost", "Inspect source availability and network interruption."),
    1236: ("Binary log error", "Inspect source binary log retention and replication coordinates."),
    2026: ("TLS error", "Verify TLS configuration without disabling encryption."),
    2061: ("Authentication protocol error", "Verify authentication plugin and secure connection requirements."),
}

def state(value):
    return {"Yes":"ON","No":"OFF","Connecting":"CONNECTING"}.get(value,"UNKNOWN")

def error_info(code, message):
    code = int(code or 0)
    title, action = ERRORS.get(code, ("Unclassified MySQL error" if code else "No error code recorded", "Inspect source and replica logs; do not skip transactions or reset channels."))
    # Raw MySQL errors can include clinical row contents or SQL literals.
    missing = re.search(r"Unknown database '([A-Za-z0-9_$-]{1,64})'", str(message or ""), re.I) if code == 1049 else None
    return {"code":code,"reason":title + (": "+missing.group(1) if missing else ""), "action":action}

def probe(host, port):
    result = {"vpn":"not_checked","tcp":"not_checked","checked_at":None}
    try:
        ip = ipaddress.ip_address(host)
        if ip not in VPN or not 1 <= int(port) <= 65535:
            return result
    except (ValueError,TypeError):
        return result
    try:
        p=subprocess.run(["tailscale","ping","--c=1","--timeout=3s",str(ip)],capture_output=True,text=True,timeout=5)
        result["vpn"]="reachable" if p.returncode == 0 and "pong" in p.stdout.lower() else "no_reply" if "timed out" in (p.stdout+p.stderr).lower() or "no reply" in (p.stdout+p.stderr).lower() else "unavailable"
    except (OSError,subprocess.SubprocessError):
        result["vpn"]="unavailable"
    try:
        with socket.create_connection((str(ip),int(port)),timeout=3):
            result["tcp"]="reachable"
    except socket.timeout:
        result["tcp"]="timeout"
    except ConnectionRefusedError:
        result["tcp"]="refused"
    except OSError:
        result["tcp"]="connection_failed"
    result["checked_at"]=datetime.now(timezone.utc).isoformat()
    return result

def inspect():
    global _cache, _cached_at
    with _lock:
        if _cache is not None and time.monotonic()-_cached_at < 60:
            return _cache
        started=datetime.now(timezone.utc).isoformat()
        with SessionLocal() as db:
            if db.execute(text("SELECT DATABASE()")).scalar()!="central_monitoring":
                raise RuntimeError("Monitoring database identity mismatch")
            rows=[dict(r) for r in db.execute(text("SHOW REPLICA STATUS")).mappings()]
            workers={}
            worker_available=True
            try:
                for r in db.execute(text("SELECT CHANNEL_NAME,WORKER_ID,SERVICE_STATE,LAST_ERROR_NUMBER,LAST_ERROR_MESSAGE,LAST_ERROR_TIMESTAMP FROM performance_schema.replication_applier_status_by_worker WHERE LAST_ERROR_NUMBER<>0")).mappings():
                    workers.setdefault(r["CHANNEL_NAME"],[]).append(r)
            except Exception:
                db.rollback()
                worker_available=False
            centers={}
            try:
                for r in db.execute(text("SELECT id,name,replication_channel,source_host,phone_number_1,phone_contact_1,foss_id FROM health_centers")).mappings():
                    centers[(r["replication_channel"],r["source_host"])]=dict(r)
            except Exception:
                db.rollback()
            telemetry={}
            try:
                for c in centers.values():
                    t=db.execute(text("SELECT internet_status,mysql_status,vpn_status,created_at,sent_at FROM source_agent_reports WHERE foss_id=:f AND channel_name=:ch AND source_peer_ip=:ip AND telemetry_revision=2 ORDER BY id DESC LIMIT 1"),{"f":c["foss_id"],"ch":c["replication_channel"],"ip":c["source_host"]}).mappings().first()
                    if t and t["created_at"] and t["sent_at"] and all(0 <= (datetime.now(timezone.utc).replace(tzinfo=None)-v).total_seconds() <= 300 for v in (t["created_at"],t["sent_at"])):
                        telemetry[c["id"]]=dict(t)
            except Exception:
                db.rollback()
        result=[]
        # Only failed receivers need network probes, maximum eight unique endpoints
        # per inspection. Other channels retain direct MySQL evidence.
        endpoints=list(dict.fromkeys((r.get("Source_Host"),r.get("Source_Port")) for r in rows if state(r.get("Replica_IO_Running"))!="ON"))[:8]
        with ThreadPoolExecutor(max_workers=2) as pool:
            probes=dict(zip(endpoints,pool.map(lambda x:probe(*x),endpoints)))
        for r in rows:
            channel=r.get("Channel_Name") or "(default)"
            io,sql=state(r.get("Replica_IO_Running")),state(r.get("Replica_SQL_Running"))
            lag=r.get("Seconds_Behind_Source")
            checks=probes.get((r.get("Source_Host"),r.get("Source_Port")),{"vpn":"not_checked","tcp":"not_checked","checked_at":None})
            issues=[]
            if io!="ON":
                e=error_info(r.get("Last_IO_Errno"),r.get("Last_IO_Error"))
                e.update(thread="IO",timestamp=str(r.get("Last_IO_Error_Timestamp") or "") or None)
                issues.append(e)
            if sql!="ON":
                ws=workers.get(r.get("Channel_Name"),[])
                e=error_info(r.get("Last_SQL_Errno"),r.get("Last_SQL_Error"))
                e.update(thread="SQL",timestamp=str(r.get("Last_SQL_Error_Timestamp") or "") or None)
                matching=[w for w in ws if w["LAST_ERROR_NUMBER"]==e["code"] and w["SERVICE_STATE"]=="OFF"]
                e["worker_errors"]=[dict(error_info(w["LAST_ERROR_NUMBER"],w["LAST_ERROR_MESSAGE"]),worker=w["WORKER_ID"],timestamp=str(w["LAST_ERROR_TIMESTAMP"])) for w in matching]
                issues.append(e)
            health="unhealthy" if issues else "warning" if lag is None or lag>60 else "threads_running"
            center=centers.get((r.get("Channel_Name"),r.get("Source_Host")), {})
            local=telemetry.get(center.get("id"),{})
            path_down=checks["vpn"]=="no_reply" and checks["tcp"] in ("timeout","refused","connection_failed")
            classification=("local_connectivity_failure" if local.get("internet_status")=="offline" else "suspected_local_outage") if path_down and io!="ON" else "replication_issue" if issues else "threads_running"
            result.append({"channel":channel,"center":center.get("name"),"center_id":center.get("id"),"classification":classification,"io":io,"sql":sql,"lag_seconds":lag,"health":health,"checks":checks,"issues":issues,
                           "local_internet":local.get("internet_status","unverified"),"local_mysql":local.get("mysql_status","unverified"),"local_vpn":local.get("vpn_status","unverified"),"local_power":"unverified"})
        _cache={"observed_at":started,"completed_at":datetime.now(timezone.utc).isoformat(),"worker_diagnostics_available":worker_available,"channels":sorted(result,key=lambda x:(x["health"]=="threads_running",x["channel"])),
                "total":len(result),"both_on":sum(r["io"]==r["sql"]=="ON" for r in result),"unhealthy":sum(r["health"]=="unhealthy" for r in result),"warnings":sum(r["health"]=="warning" for r in result),"probe_limit":8,"lag_warning_seconds":60}
        _cached_at=time.monotonic()
        return _cache
