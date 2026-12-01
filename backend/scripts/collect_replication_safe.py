"""Collect registered channel states; writes only central monitoring reports."""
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
        for r in rows:
            db.add(CloudReplicaReport(foss_id=r["foss_id"],db_name=r["database_name"],channel_name=r["replication_channel"],source_host=r["source_host"],health_center_id=r["id"],health_center_name=r["name"],io_running=states.get(r["io_state"],"Unknown"),sql_running=states.get(r["sql_state"],"Unknown"),last_io_error=r["io_error"],checked_at=now,collected_at=now,created_at=now))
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
        if "--once" in sys.argv:
            break
        time.sleep(30)
