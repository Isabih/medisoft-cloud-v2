"""Explicit additive migration; never touches replication configuration."""
from sqlalchemy import text
from app.core.database import engine

def main():
    with engine.begin() as db:
        if db.execute(text("SELECT DATABASE()")).scalar() != "central_monitoring":
            raise RuntimeError("Wrong database")
        db.execute(text("""
          CREATE TABLE IF NOT EXISTS mc_intelligent_samples (
           id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
           observed_at DATETIME(6) NOT NULL,
           channel VARCHAR(64) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
           io_state VARCHAR(16), sql_state VARCHAR(16),
           registry_matches INT, filter_count INT,
           received_bytes DECIMAL(30,0), bytes_per_second DOUBLE,
           handler_operations DECIMAL(30,0), handler_operations_per_second DOUBLE,
           interval_seconds DOUBLE,
           INDEX mc_int_time(observed_at), INDEX mc_int_channel(channel,id)
          ) ENGINE=InnoDB
        """))
        db.execute(text("""
          CREATE TABLE IF NOT EXISTS mc_intelligent_baseline (
           channel VARCHAR(64) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin PRIMARY KEY,
           fingerprint CHAR(64) NOT NULL, approved_at DATETIME(6) NOT NULL
          ) ENGINE=InnoDB
        """))
if __name__ == "__main__":
    main()
