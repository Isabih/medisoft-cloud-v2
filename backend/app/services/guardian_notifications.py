"""Opt-in Guardian incident notification loop. No automatic repairs."""
import html
import logging
import os
import threading
import time
import uuid
from sqlalchemy import text
from app.core.database import SessionLocal
from app.routers.download_access import store, incident_recipients
from app.services.guardian_live import inspect
from app.services.email_service import send_email
from app.services.sms_service import send_sms

log=logging.getLogger(__name__)
_started=False

def tables(c):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS guardian_incidents(
      id TEXT PRIMARY KEY, channel TEXT NOT NULL, opened REAL NOT NULL,
      resolved REAL, healthy_streak INTEGER NOT NULL DEFAULT 0,
      classification TEXT NOT NULL, last_seen REAL NOT NULL);
    CREATE UNIQUE INDEX IF NOT EXISTS guardian_active_channel
      ON guardian_incidents(channel) WHERE resolved IS NULL;
    CREATE TABLE IF NOT EXISTS guardian_delivery(
      id TEXT PRIMARY KEY, incident_id TEXT NOT NULL, event TEXT NOT NULL,
      medium TEXT NOT NULL, recipient TEXT NOT NULL, recipient_name TEXT,
      recipient_id TEXT, center TEXT, message TEXT NOT NULL,
      status TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL,
      UNIQUE(incident_id,event,medium,recipient));
    """)

def enqueue(c, incident, event, medium, recipient, name, rid, center, message):
    c.execute("INSERT OR IGNORE INTO guardian_delivery VALUES(?,?,?,?,?,?,?,?,?,'pending',?,?)",
              (uuid.uuid4().hex,incident,event,medium,recipient,name,rid,center,message,time.time(),time.time()))

def observe(report):
    now=time.time()
    recipients=incident_recipients()
    with SessionLocal() as db:
        centers={r["id"]:dict(r) for r in db.execute(text("SELECT id,name,replication_channel,phone_number_1,phone_contact_1 FROM health_centers")).mappings()}
    with store() as c:
        tables(c)
        c.execute("BEGIN IMMEDIATE")
        for r in report["channels"]:
            channel=r["channel"]
            active=c.execute("SELECT * FROM guardian_incidents WHERE channel=? AND resolved IS NULL",(channel,)).fetchone()
            if r["io"]=="UNKNOWN" or r["sql"]=="UNKNOWN":
                continue
            center=centers.get(r.get("center_id"),{})
            name=center.get("name") or channel
            bad=r["io"]!="ON" or r["sql"]!="ON"
            if bad:
                if not active:
                    incident=uuid.uuid4().hex
                    c.execute("INSERT INTO guardian_incidents(id,channel,opened,classification,last_seen) VALUES(?,?,?,?,?)",(incident,channel,now,r["classification"],now))
                else:
                    incident=active["id"]
                    c.execute("UPDATE guardian_incidents SET healthy_streak=0,classification=?,last_seen=? WHERE id=?",(r["classification"],now,incident))
                detail="; ".join(i["thread"]+" "+str(i["code"])+": "+("; ".join(w["reason"] for w in i.get("worker_errors",[])) or i["reason"]) for i in r["issues"])
                message=f"[MEDISOFT] {name}: IO {r['io']}, SQL {r['sql']}. {detail}. Classification: {r['classification']}. VPN: {r['checks']['vpn']}; TCP: {r['checks']['tcp']}. Local internet: {r['local_internet']}. Investigate before recovery."
                # Separate incident alerts from download permission. One per recipient per outage.
                for p in recipients:
                    enqueue(c,incident,"incident","email",p["email"],p["name"],p["id"],name,message)
                if r["classification"] in ("suspected_local_outage","local_connectivity_failure"):
                    phone=center.get("phone_number_1")
                    if phone:
                        sms=f"[MEDISOFT] {name}: synchronization interrupted; VPN and MySQL unreachable. Please check server power and internet and contact IT support."
                        enqueue(c,incident,"local_outage","sms",phone,center.get("phone_contact_1") or "Titulaire",center["id"],name,sms)
            elif active:
                streak=active["healthy_streak"]+1
                c.execute("UPDATE guardian_incidents SET healthy_streak=?,last_seen=?,resolved=? WHERE id=?",(streak,now,now if streak>=2 else None,active["id"]))
                if streak>=2:
                    minutes=int((now-active["opened"])/60)
                    message=f"[MEDISOFT] {name}: IO and SQL observed ON in two inspections. Observed interruption {minutes} minutes. Data integrity and lag require separate verification."
                    for p in recipients:
                        enqueue(c,active["id"],"recovery","email",p["email"],p["name"],p["id"],name,message)
        # Do not send pending outage alerts after recovery.
        c.execute("UPDATE guardian_delivery SET status='cancelled',updated=? WHERE status='pending' AND event<>'recovery' AND incident_id IN (SELECT id FROM guardian_incidents WHERE resolved IS NOT NULL)",(now,))

def deliver():
    # Claim before network I/O. Ambiguous provider outcomes are not retried blindly.
    for _ in range(10):
        with store() as c:
            tables(c)
            c.execute("BEGIN IMMEDIATE")
            row=c.execute("SELECT * FROM guardian_delivery WHERE status='pending' ORDER BY created LIMIT 1").fetchone()
            if not row: return
            row=dict(row)
            c.execute("UPDATE guardian_delivery SET status='sending',updated=? WHERE id=?",(time.time(),row["id"]))
        status="unknown"
        try:
            if row["medium"]=="email":
                allowed=any(p["id"]==row["recipient_id"] and p["email"]==row["recipient"] for p in incident_recipients())
                if not allowed:
                    status="cancelled"
                else:
                    with SessionLocal() as db:
                        res=send_email(db,row["recipient"],"Medisoft Guardian: "+row["event"]+" — "+row["center"],"<p>"+html.escape(row["message"])+"</p>")
                    status="provider_accepted" if res.get("status")=="sent" else "failed"
            else:
                with SessionLocal() as db:
                    current=db.execute(text("SELECT phone_number_1 FROM health_centers WHERE id=:id"),{"id":row["recipient_id"]}).scalar()
                    if current!=row["recipient"]:
                        status="cancelled"
                    else:
                        res=send_sms(db,row["recipient"],row["message"],"titulaire",row["recipient_id"],row["center"])
                        status="provider_accepted" if res.get("success") else "failed"
        except Exception:
            log.warning("Guardian notification outcome uncertain for %s",row["id"])
        with store() as c:
            c.execute("UPDATE guardian_delivery SET status=?,updated=? WHERE id=?",(status,time.time(),row["id"]))

def history():
    with store() as c:
        tables(c)
        return [dict(r) for r in c.execute("SELECT id,event,medium,recipient,recipient_name,center,message,status,created,updated FROM guardian_delivery ORDER BY created DESC LIMIT 500")]

def loop():
    while True:
        try:
            observe(inspect())
            deliver()
        except Exception:
            log.exception("Guardian incident cycle failed")
        time.sleep(120)

def start():
    global _started
    if _started or os.getenv("MEDISOFT_GUARDIAN_NOTIFICATIONS","").lower()!="true":
        return
    _started=True
    threading.Thread(target=loop,name="guardian-notifications",daemon=True).start()
