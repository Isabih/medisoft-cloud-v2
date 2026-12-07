"""Reviewed settings routes; no runtime schema changes."""
import re
import threading
import time
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy import text
from app.core.database import get_db
from app.core.config import settings
from app.services.email_service import _load_config
from app.services.email_config import read_override, save_override

router=APIRouter(prefix="/settings",tags=["settings"])
GENERAL={"day_close_time","auto_generate_reports","polling_interval","heartbeat_timeout_seconds","backup_check_time"}
SMS={"sms_provider","sms_sender_id","sms_username","sms_password","sms_api_url","admin_phone_numbers"}
RETENTION={"detailed_retention_days","incident_history_retention_days","retention_run_hour_utc","enable_retention_cleanup"}
EMAIL={"admin_emails","resend_api_key","alert_email_from"}
EMAIL_RE=re.compile(r"[^\s@<>;,]+@[^\s@<>;,]+\.[^\s@<>;,]+")
SMS_URL="https://www.intouchsms.co.rw/api/sendsms/.json"
_lock=threading.Lock()
_last={}

def check_db(db):
    if db.execute(text("SELECT DATABASE()")).scalar()!="central_monitoring":
        raise HTTPException(503,"Monitoring database unavailable")

def require_tls(request):
    if request.url.scheme!="https" and request.headers.get("x-forwarded-proto")!="https":
        raise HTTPException(403,"Private HTTPS is required to save settings or send tests")

def row_settings(db):
    check_db(db)
    row=db.execute(text("SELECT * FROM settings WHERE id=1")).mappings().first()
    if not row:
        raise HTTPException(503,"Settings row missing; explicit initialization required")
    return dict(row)

@router.get("")
def get_settings(db:Session=Depends(get_db)):
    row=row_settings(db)
    cfg=_load_config(db)
    data={k:row[k] for k in GENERAL|SMS|RETENTION if k in row and k!="sms_password"}
    data.update(alert_email_from=cfg["from_email"],admin_emails=cfg["admin_emails"],
        resend_api_key_set=bool(cfg["api_key"]),sms_password_set=bool(row.get("sms_password")),
        email_source="dashboard" if read_override() else "environment / legacy fallback",
        background_collectors_enabled=settings.enable_background_collectors,
        supported_fields=sorted((set(row)&(GENERAL|SMS|RETENTION))|EMAIL))
    return data

def validate(key,value):
    if key in {"auto_generate_reports","enable_retention_cleanup"}:
        if type(value) is not bool: raise HTTPException(422,"Invalid boolean setting")
    elif key in {"polling_interval","heartbeat_timeout_seconds","detailed_retention_days","incident_history_retention_days","retention_run_hour_utc"}:
        lo,hi={"polling_interval":(5,3600),"heartbeat_timeout_seconds":(15,86400),"detailed_retention_days":(1,30),"incident_history_retention_days":(90,1095),"retention_run_hour_utc":(0,23)}[key]
        if type(value) is not int or not lo<=value<=hi: raise HTTPException(422,"Invalid numeric setting: "+key)
    elif key in {"day_close_time","backup_check_time"}:
        if not isinstance(value,str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d(?::[0-5]\d)?",value): raise HTTPException(422,"Invalid time")
    elif not isinstance(value,str) or len(value)>4096 or "\r" in value or "\n" in value:
        raise HTTPException(422,"Invalid setting: "+key)

@router.put("")
def update_settings(payload:dict,request:Request,db:Session=Depends(get_db)):
    require_tls(request)
    row=row_settings(db)
    if set(payload)- (GENERAL|SMS|RETENTION|EMAIL): raise HTTPException(422,"Unsupported settings fields")
    for key,value in payload.items(): validate(key,value)
    fields={k:v for k,v in payload.items() if k not in EMAIL and not(k=="sms_password" and not v)}
    if set(fields)-set(row): raise HTTPException(409,"Requested settings columns are unavailable")
    if "sms_api_url" in fields and fields["sms_api_url"]!=SMS_URL: raise HTTPException(422,"Use the approved InTouch HTTPS endpoint: "+SMS_URL)
    if "sms_provider" in fields and fields["sms_provider"].lower() not in ("intouch","intouchsms","intouch rwanda"): raise HTTPException(422,"Only InTouch is supported")
    if set(payload)&EMAIL:
        if fields: raise HTTPException(422,"Save email settings separately")
        cfg=_load_config(db)
        for source,target in (("resend_api_key","api_key"),("alert_email_from","from_email"),("admin_emails","admin_emails")):
            if source in payload and (source!="resend_api_key" or payload[source].strip()): cfg[target]=payload[source].strip()
        addresses=[x.strip() for x in cfg["admin_emails"].replace(";",",").split(",") if x.strip()]
        sender=cfg["from_email"]
        address=sender.rsplit("<",1)[-1].rstrip(">") if "<" in sender and sender.endswith(">") else sender
        if not cfg["api_key"].startswith("re_") or not EMAIL_RE.fullmatch(address) or not addresses or len(addresses)>30 or not all(EMAIL_RE.fullmatch(x) for x in addresses):
            raise HTTPException(422,"Valid Resend key, sender and administrator emails required")
        cfg["admin_emails"]=",".join(dict.fromkeys(addresses))
        try: save_override(cfg)
        except OSError: raise HTTPException(503,"Private email configuration directory unavailable")
    elif fields:
        db.execute(text("UPDATE settings SET "+", ".join(k+"=:"+k for k in fields)+" WHERE id=1"),fields)
        db.commit()
    from app.services.audit_service import log_audit
    log_audit(db,"settings.update",target_type="settings",actor=request.state.actor_id,details="Updated fields: "+", ".join(sorted(payload)))
    return get_settings(db)

class TestRequest(BaseModel):
    to:str

def throttle(kind):
    with _lock:
        now=time.monotonic()
        if now-_last.get(kind,-1000)<30: raise HTTPException(429,"Wait 30 seconds before another test")
        _last[kind]=now

@router.post("/email/test")
def test_email(req:TestRequest,request:Request,db:Session=Depends(get_db)):
    require_tls(request)
    check_db(db)
    if not EMAIL_RE.fullmatch(req.to) or len(req.to)>254: raise HTTPException(422,"Invalid recipient")
    throttle("email")
    from app.services.email_service import send_test_email
    result=send_test_email(db,req.to)
    from app.services.audit_service import log_audit
    log_audit(db,"email.test",target_type="settings",actor=request.state.actor_id,outcome="success" if result.get("status")=="sent" else "failure",details="Resend test request")
    return result

@router.post("/sms/test")
def test_sms(req:TestRequest,request:Request,db:Session=Depends(get_db)):
    require_tls(request)
    row=row_settings(db)
    if not re.fullmatch(r"\+?2507\d{8}",req.to): raise HTTPException(422,"Use a Rwanda mobile number")
    if row.get("sms_api_url") not in (None,"",SMS_URL): raise HTTPException(422,"Save the approved InTouch endpoint before testing")
    throttle("sms")
    from app.services.sms_service import send_test_sms
    return send_test_sms(db,req.to.lstrip("+"))
