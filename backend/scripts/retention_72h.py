"""Explicit 72-hour retention for central_monitoring historical observations.

Preview by default. No DDL, no clinic schema access, no foreign-key bypass.
Run hourly with --apply only after inspecting preview.
"""
import argparse
import json
from sqlalchemy import text
from app.core.database import SessionLocal

# Fixed identifiers only. Unknown schema variants are reported, never guessed.
PLAN = {
    "mc_intelligent_samples": ("observed_at", ""),
    "hybrid_diagnoses": ("created_at", ""),
    "source_agent_reports": ("created_at", ""),
    "cloud_replica_reports": ("created_at", ""),
    "local_status_reports": ("created_at", ""),
    "source_reports": ("received_at", ""),
    "heartbeat_logs": ("received_at", ""),
    "database_metrics": ("date", ""),
    "replication_status": ("checked_at", ""),
    "database_integrity_table_checks": ("created_at", ""),
    "database_integrity_checks": ("created_at", ""),
    "database_integrity_snapshots": ("checked_at", ""),
    "ai_diagnoses": ("created_at", ""),
    "center_timeline_events": ("created_at", ""),
    "replication_guardian_events": ("created_at", ""),
    "alert_deliveries": ("attempted_at", ""),
    "admin_notifications": ("sent_at", ""),
    "alert_incidents": ("resolved_at", ""),
    "replica_emergency_states": ("resolved_at", " AND is_active = 0"),
    "alerts": ("resolved_at", ""),
    "incident_history": ("ended_at", " AND resolved = 1"),
    "sms_logs": ("sent_at", ""),
    "backups": ("created_at", " AND status IN ('success','failed','completed')"),
    "agent_actions": ("created_at", " AND status IN ('done','failed','expired')"),
    "retention_runs": ("finished_at", ""),
}

def run(apply=False):
    result = {}
    with SessionLocal() as db:
        if db.execute(text("SELECT DATABASE()")).scalar() != "central_monitoring":
            raise RuntimeError("Refusing retention outside central_monitoring")
        db.execute(text("SET SESSION time_zone = '+00:00'"))
        cutoff = db.execute(text("SELECT UTC_TIMESTAMP() - INTERVAL 72 HOUR")).scalar()
        columns = db.execute(text("""
            SELECT TABLE_NAME, COLUMN_NAME FROM information_schema.COLUMNS
            WHERE TABLE_SCHEMA = 'central_monitoring'
        """)).all()
        known = set(columns)
        for table, (column, extra) in PLAN.items():
            if (table, column) not in known:
                result[table] = {"status":"schema_not_matched"}
                continue
            # DATE columns use conservative midnight cutoff to avoid early deletion.
            where = f"`{column}` < :cutoff" + extra
            if table == "database_metrics":
                where = f"`{column}` < DATE(:cutoff)"
            try:
                count = db.execute(text(f"SELECT COUNT(*) FROM `central_monitoring`.`{table}` WHERE {where}"), {"cutoff":cutoff}).scalar()
                deleted = 0
                if apply:
                    # Bound transaction size and per-table work on each sweep.
                    for _ in range(100):
                        n = db.execute(text(f"DELETE FROM `central_monitoring`.`{table}` WHERE {where} LIMIT 1000"), {"cutoff":cutoff}).rowcount
                        db.commit()
                        deleted += n
                        if n < 1000:
                            break
                result[table] = {"eligible":count, "deleted":deleted}
            except Exception as exc:
                db.rollback()
                result[table] = {"status":"failed", "error_type":type(exc).__name__}
        return {"mode":"apply" if apply else "preview","cutoff_utc":str(cutoff),"tables":result}

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    report = run(args.apply)
    print(json.dumps(report, indent=2))
    if any(v.get("status") == "failed" for v in report["tables"].values()):
        raise SystemExit(1)
