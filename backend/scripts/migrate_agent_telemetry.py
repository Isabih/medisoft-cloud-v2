"""Explicit, additive migration for agent telemetry. Run before deploying receiver."""
from sqlalchemy import text
from app.core.database import SessionLocal

COLUMNS = {
    "vpn_status": "VARCHAR(32) NULL",
    "disk_total_gb": "DOUBLE NULL",
    "disk_free_gb": "DOUBLE NULL",
    "orders_estimated_rows": "BIGINT NULL",
    "orders_size_mb": "DOUBLE NULL",
    "source_peer_ip": "VARCHAR(45) NULL",
    "reported_latest_data_time": "DATETIME NULL",
    "telemetry_revision": "INT NULL",
}
def run():
    with SessionLocal() as db:
        if db.execute(text("SELECT DATABASE()")).scalar() != "central_monitoring":
            raise RuntimeError("Wrong database")
        existing = set(db.execute(text("SELECT COLUMN_NAME FROM information_schema.COLUMNS WHERE TABLE_SCHEMA='central_monitoring' AND TABLE_NAME='source_agent_reports'")).scalars())
        if "id" not in existing:
            raise RuntimeError("Missing source_agent_reports")
        missing = [f"ADD COLUMN `{k}` {v}" for k,v in COLUMNS.items() if k not in existing]
        if missing:
            db.execute(text("ALTER TABLE central_monitoring.source_agent_reports " + ", ".join(missing)))
            db.commit()
        print("Telemetry migration complete; added", len(missing), "columns")
if __name__ == "__main__":
    run()
