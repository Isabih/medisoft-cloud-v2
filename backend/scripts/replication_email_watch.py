"""Independent read-only replication email watcher. No clinic writes or automatic recovery."""
import argparse
import fcntl
import hashlib
import html
import logging
import os
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from sqlalchemy import text
from app.core.database import SessionLocal
from app.services.email_service import _load_config

LOG = logging.getLogger("replication-email")
ROOT = Path(os.environ.get("MEDISOFT_EMAIL_STATE_DIR", "/var/lib/medisoft-replication-email"))
INTERVAL = 30
CONNECTING_LIMIT = 18000

def config():
    with SessionLocal() as db:
        if db.execute(text("SELECT DATABASE()")).scalar() != "central_monitoring":
            raise RuntimeError("Wrong monitoring database")
        cfg = _load_config(db)
    # Explicit environment wins over stale database settings.
    for key, env in (("api_key","RESEND_API_KEY"),("from_email","ALERT_EMAIL_FROM"),("admin_emails","ADMIN_EMAILS")):
        if os.environ.get(env, "").strip():
            cfg[key] = os.environ[env].strip()
    recipients = sorted(set(x.strip() for x in str(cfg.get("admin_emails") or "").replace(";",",").split(",") if x.strip()))
    if not cfg.get("api_key") or not cfg.get("from_email") or not recipients:
        raise RuntimeError("Missing RESEND_API_KEY, ALERT_EMAIL_FROM or ADMIN_EMAILS")
    return cfg, recipients

def send(cfg, recipient, subject, body, key):
    try:
        r = requests.post("https://api.resend.com/emails",
            headers={"Authorization":"Bearer "+cfg["api_key"],"Idempotency-Key":key},
            json={"from":cfg["from_email"],"to":[recipient],"subject":subject,"html":body},timeout=15)
        if 200 <= r.status_code < 300:
            LOG.info("Resend accepted event=%s provider_id=%s",key,r.json().get("id","unknown"))
            return True
        try:
            error_name = str(r.json().get("name","unknown"))[:80]
        except ValueError:
            error_name = "unknown"
        LOG.error("Resend rejected event=%s HTTP=%s error_type=%s",key,r.status_code,error_name)
    except (requests.RequestException, ValueError) as exc:
        LOG.error("Resend request failed event=%s type=%s",key,type(exc).__name__)
    return False

def snapshot():
    with SessionLocal() as db:
        if db.execute(text("SELECT DATABASE()")).scalar() != "central_monitoring":
            raise RuntimeError("Wrong monitoring database")
        # SHOW REPLICA STATUS without FOR CHANNEL returns all configured channels.
        rows = db.execute(text("SHOW REPLICA STATUS")).mappings().all()
        return [{"channel":r["Channel_Name"],"host":r["Source_Host"],"port":r["Source_Port"],
                 "io":r["Replica_IO_Running"],"sql":r["Replica_SQL_Running"],
                 "io_errno":r["Last_IO_Errno"],"sql_errno":r["Last_SQL_Errno"]} for r in rows]

def stamp(t):
    return datetime.fromtimestamp(t,timezone.utc).astimezone(ZoneInfo("Africa/Kigali")).strftime("%Y-%m-%d %H:%M:%S CAT")

def observe(state, rows, now, recipients):
    seen=set()
    for row in rows:
        for thread in ("io","sql"):
            value = row[thread]
            if value not in ("Yes","No","Connecting"):
                continue
            identity = hashlib.sha256(repr((row["channel"],row["host"],row["port"],thread)).encode()).hexdigest()
            seen.add(identity)
            old = state.execute("SELECT * FROM incidents WHERE identity=?", (identity,)).fetchone()
            if old is None or old["value"] != value or (old["last_seen"] < now-300 and value=="Connecting"):
                event = uuid.uuid4().hex
                # Recovery only for recipients whose failure alert was accepted.
                if old and value=="Yes":
                    for delivered in state.execute("SELECT recipient FROM deliveries WHERE event=? AND accepted=1 AND kind='failure'",(old["event"],)).fetchall():
                        enqueue(state,event,delivered[0],"recovery",row,thread,value,old["started"],now)
                if old:
                    state.execute("DELETE FROM deliveries WHERE event=? AND accepted=0 AND kind='failure'",(old["event"],))
                state.execute("INSERT OR REPLACE INTO incidents VALUES (?,?,?,?,?)",(identity,value,event,now,now))
                started=now
            else:
                event=old["event"]
                started=old["started"]
                state.execute("UPDATE incidents SET last_seen=? WHERE identity=?",(now,identity))
            if value=="No" or (thread=="io" and value=="Connecting" and now-started>=CONNECTING_LIMIT):
                for recipient in recipients:
                    enqueue(state,event,recipient,"failure",row,thread,value,started,now)
    for missing in state.execute("SELECT identity,event FROM incidents").fetchall():
        if missing["identity"] not in seen:
            state.execute("DELETE FROM deliveries WHERE event=? AND accepted=0 AND kind='failure'",(missing["event"],))
            state.execute("DELETE FROM incidents WHERE identity=?",(missing["identity"],))
    state.commit()

def enqueue(state,event,recipient,kind,row,thread,value,started,now):
    label=thread.upper()
    channel=row["channel"] or "(default channel)"
    title=f"Medisoft: {label} {'recovered' if kind=='recovery' else value.upper()} — {channel}"
    title=title.replace("\r"," ").replace("\n"," ")[:220]
    body="<h2>"+html.escape(title)+"</h2>"
    for label,v in (("Channel",channel),("Source",str(row["host"])+":"+str(row["port"])),
        ("IO",row["io"]),("SQL",row["sql"]),("IO error number",row["io_errno"]),("SQL error number",row["sql_errno"]),
        ("Observed state since",stamp(started)),("Alert generated",stamp(now))):
        body+="<p><b>"+html.escape(label)+":</b> "+html.escape(str(v))+"</p>"
    body+="<p>Review Operations → Replication channels → Diagnose. No automatic replication changes were made.</p>"
    state.execute("INSERT OR IGNORE INTO deliveries VALUES (?,?,?,?,?,?,0,0)",(event,recipient,kind,title,body,now))

def deliver(state,cfg,now,recipients):
    # Bound work per cycle; persist retries and accepted deliveries.
    for row in state.execute("SELECT * FROM deliveries WHERE accepted=0 AND next_attempt<=? ORDER BY next_attempt LIMIT 3",(now,)).fetchall():
        if row["recipient"] not in recipients:
            state.execute("DELETE FROM deliveries WHERE event=? AND recipient=? AND kind=?",(row["event"],row["recipient"],row["kind"]))
            state.commit()
            continue
        key=hashlib.sha256(repr((row["event"],row["recipient"],row["kind"])).encode()).hexdigest()
        ok=send(cfg,row["recipient"],row["subject"],row["body"],key)
        state.execute("UPDATE deliveries SET accepted=?,attempts=attempts+1,next_attempt=? WHERE event=? AND recipient=? AND kind=?",
            (int(ok),now+min(3600,60*2**min(row["attempts"],6)),row["event"],row["recipient"],row["kind"]))
        state.commit()
        time.sleep(0.6)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--test-email",action="store_true")
    args=parser.parse_args()
    logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s")
    if args.test_email:
        cfg,recipients=config()
        results=[send(cfg,r,"Medisoft V4 — email delivery test","<p>Resend test from the Medisoft replication email service.</p>",uuid.uuid4().hex) for r in recipients]
        raise SystemExit(0 if all(results) else 1)
    os.umask(0o077)
    ROOT.mkdir(mode=0o700,parents=True,exist_ok=True)
    with open(ROOT/"watcher.lock","a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        state=sqlite3.connect(ROOT/"incidents.sqlite3")
        state.row_factory=sqlite3.Row
        state.executescript("""
          CREATE TABLE IF NOT EXISTS incidents(identity TEXT PRIMARY KEY,value TEXT,event TEXT,started REAL,last_seen REAL);
          CREATE TABLE IF NOT EXISTS deliveries(event TEXT,recipient TEXT,kind TEXT,subject TEXT,body TEXT,next_attempt REAL,accepted INTEGER,attempts INTEGER,PRIMARY KEY(event,recipient,kind));
        """)
        while True:
            try:
                rows=snapshot()
                cfg,recipients=config()
                now=time.time()
                observe(state,rows,now,recipients)
                deliver(state,cfg,now,recipients)
                state.execute("DELETE FROM deliveries WHERE accepted=1 AND next_attempt<? AND event NOT IN (SELECT event FROM incidents)",(now-259200,))
                state.commit()
                LOG.info("Checked %d replication channels",len(rows))
            except Exception as exc:
                state.rollback()
                LOG.error("Watcher cycle failed: %s",type(exc).__name__)
            time.sleep(INTERVAL)

if __name__=="__main__":
    main()
