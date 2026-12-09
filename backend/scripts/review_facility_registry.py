"""Export review candidates, then apply explicitly approved identity mappings only.
Run from backend with its normal database configuration. No replication writes.
"""
import argparse
import csv
import ipaddress
import re
import uuid
from sqlalchemy import text
from app.core.database import SessionLocal

FIELDS=["channel","source_host","source_port","database_name","foss_id","name","province","district","identity_evidence","approved"]
def norm(s):
    return str(int(s)) if s.isdecimal() else s

def candidates(db):
    return [dict(r) for r in db.execute(text("""
    SELECT c.CHANNEL_NAME AS channel,c.HOST AS source_host,c.PORT AS source_port,
      c.CHANNEL_NAME AS database_name
    FROM performance_schema.replication_connection_configuration c
    WHERE NOT EXISTS (SELECT 1 FROM health_centers h WHERE BINARY h.replication_channel=BINARY c.CHANNEL_NAME)
    AND EXISTS (SELECT 1 FROM information_schema.TABLES t WHERE BINARY t.TABLE_SCHEMA=BINARY c.CHANNEL_NAME AND t.TABLE_NAME='orders')
    ORDER BY c.CHANNEL_NAME
    """)).mappings()]

def main():
    p=argparse.ArgumentParser()
    p.add_argument("mode",choices=["export","validate","apply"])
    p.add_argument("file")
    p.add_argument("--reviewer")
    a=p.parse_args()
    with SessionLocal() as db:
        if db.execute(text("SELECT DATABASE()")).scalar()!="central_monitoring":
            raise RuntimeError("Wrong database")
        available={r["channel"]:r for r in candidates(db)}
        if a.mode=="export":
            with open(a.file,"x",newline="") as f:
                w=csv.DictWriter(f,fieldnames=FIELDS);w.writeheader()
                for r in available.values():
                    w.writerow(dict(r,foss_id=r["channel"].rsplit("_",1)[-1],approved="NO"))
            print("Exported",len(available),"candidates; verify against trusted facility inventory.")
            return
        if not a.reviewer or not a.reviewer.strip():
            raise RuntimeError("Reviewer required")
        with open(a.file,newline="") as f:
            approved=[r for r in csv.DictReader(f) if r.get("approved")=="YES"]
        if not approved:
            raise RuntimeError("No approved rows")
        existing=list(db.execute(text("SELECT foss_id,database_name,replication_channel,source_host FROM health_centers FOR UPDATE")).mappings())
        ids={norm(r["foss_id"]) for r in existing}
        schemas={r["database_name"].casefold() for r in existing}
        channels={str(r["replication_channel"]).casefold() for r in existing}
        for r in approved:
            c=available.get(r["channel"])
            if not c or any(str(c[k])!=r[k] for k in ("source_host","source_port","database_name")):
                raise RuntimeError("Mapping changed or already registered: "+r["channel"])
            if ipaddress.ip_address(r["source_host"]) not in ipaddress.ip_network("100.64.0.0/10"):
                raise RuntimeError("Not a Tailscale IPv4 identity")
            if not re.fullmatch(r"[0-9]{1,12}",r["foss_id"]) or not all(r[k].strip() for k in ("name","province","district","identity_evidence")):
                raise RuntimeError("Incomplete reviewed identity: "+r["channel"])
            fid=norm(r["foss_id"]); schema=r["database_name"].casefold(); channel=r["channel"].casefold()
            if fid in ids or schema in schemas or channel in channels:
                raise RuntimeError("Duplicate identity: "+r["channel"])
            ids.add(fid);schemas.add(schema);channels.add(channel)
            if a.mode=="apply":
                cid=str(uuid.uuid4())
                db.execute(text("""INSERT INTO health_centers
                (id,name,province,district,database_name,foss_id,replication_channel,source_host,source_port,expected_sync_interval,status,internet_status,mysql_status,cloud_connection)
                VALUES (:id,:name,:province,:district,:database_name,:foss_id,:channel,:source_host,:source_port,15,'offline','unknown','unknown','failed')"""),dict(r,id=cid))
                db.execute(text("INSERT INTO monitored_databases (id,health_center_id,database_name,replica_status) VALUES (:id,:cid,:db,'unknown')"),{"id":str(uuid.uuid4()),"cid":cid,"db":r["database_name"]})
                db.execute(text("""INSERT INTO audit_logs(action,target_type,target_id,target_name,actor,outcome,details,created_at)
                VALUES ('bulk_register','health_center',:id,:name,:actor,'success',:details,UTC_TIMESTAMP())"""),{"id":cid,"name":r["name"],"actor":a.reviewer,"details":r["identity_evidence"]})
        if a.mode=="apply": db.commit()
        else: db.rollback()
        print(a.mode, len(approved),"reviewed identities")
if __name__=="__main__": main()
