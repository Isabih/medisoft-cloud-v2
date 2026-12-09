"""Collect registered channel states; writes only central monitoring reports."""
import os
import time
import logging
from datetime import datetime, timezone
from sqlalchemy import text
from app.core.database import SessionLocal
from app.models.hybrid_monitoring import CloudReplicaReport

def collect():
    with SessionLocal() as db:
        if db.execute(text("SELECT DATABASE()")).scalar() != "central_monitoring":
            raise RuntimeError("Wrong database")
        rows = db.execute(text("""
            SELECT h.id,h.name,h.foss_id,h.database_name,h.replication_channel,h.source_host,
                   c.SERVICE_STATE AS io_state,c.LAST_ERROR_MESSAGE AS io_error,
                   a.SERVICE_STATE AS sql_state
            FROM health_centers h
            JOIN performance_schema.replication_connection_configuration cfg
              ON BINARY cfg.CHANNEL_NAME = BINARY h.replication_channel
              AND BINARY cfg.HOST = BINARY h.source_host
            LEFT JOIN performance_schema.replication_connection_status c ON c.CHANNEL_NAME=cfg.CHANNEL_NAME
            LEFT JOIN performance_schema.replication_applier_status a ON a.CHANNEL_NAME=cfg.CHANNEL_NAME
        """)).mappings().all()
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        states = {"ON":"Yes","OFF":"No","CONNECTING":"Connecting"}
        from app.services.replica_diagnosis import replica_status
        reports = []
        for r in rows:
            snapshot = replica_status(db, r['replication_channel'])
            f = snapshot.get('fields', {})
            if f.get('Source_Host') != r['source_host']:
                f = {}
            io = f.get('Replica_IO_Running') or states.get(r['io_state'],'Unknown')
            sql = f.get('Replica_SQL_Running') or states.get(r['sql_state'],'Unknown')
            now = datetime.now(timezone.utc).replace(tzinfo=None)
            reports.append(CloudReplicaReport(foss_id=r["foss_id"],db_name=r["database_name"],channel_name=r["replication_channel"],source_host=r["source_host"],health_center_id=r["id"],health_center_name=r["name"],io_running=io,sql_running=sql,last_io_error=f.get("Last_IO_Error",r["io_error"]),last_sql_error=f.get("Last_SQL_Error"),seconds_behind=f.get("Seconds_Behind_Source"),checked_at=now,collected_at=now,created_at=now))
        db.add_all(reports)
        db.commit()
        return len(rows)

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    import sys
    while True:
        try:
            logging.info("Collected %s registered channels", collect())
        except Exception:
            logging.exception("Collection failed")
            if "--once" in sys.argv:
                raise
        if os.getenv('MEDICLOUD_INTELLIGENT_METRICS', 'false').lower() == 'true':
            try:
                from app.services.intelligent_history import collect_history
                logging.info('Collected %s intelligent channels', collect_history())
            except Exception:
                logging.exception('Intelligent collection failed')
                if '--once' in sys.argv:
                    raise
        if "--once" in sys.argv:
            break
        time.sleep(15)
