"""Aggregate-only orders observation. Independent samples never prove alignment."""
import hashlib
import json
import re
from datetime import datetime, timezone

def digest(rows):
    return hashlib.sha256(json.dumps(rows,sort_keys=True,default=str,separators=(",",":")).encode()).hexdigest()

def observe(cursor, schema):
    if not re.fullmatch(r"[A-Za-z0-9_]{1,64}",schema or "") or schema.lower() in ("mysql","sys","information_schema","performance_schema","central_monitoring"):
        raise ValueError("Invalid clinic schema")
    cursor.execute("SELECT @@server_uuid AS server_uuid, UTC_TIMESTAMP(6) AS sampled_at")
    identity=cursor.fetchone()
    cursor.execute(f"SELECT /*+ MAX_EXECUTION_TIME(3000) */ COUNT(*) AS n FROM `{schema}`.`orders`")
    count=int(cursor.fetchone()["n"])
    cursor.execute(f"SHOW FULL COLUMNS FROM `{schema}`.`orders`")
    columns=cursor.fetchall()
    cursor.execute(f"SHOW INDEX FROM `{schema}`.`orders`")
    indexes=cursor.fetchall()
    # Cardinality is a statistic, not a schema attribute.
    indexes=[{k:v for k,v in r.items() if k not in ("Cardinality","Table")} for r in indexes]
    indexes.sort(key=lambda r:(str(r.get("Key_name")),int(r.get("Seq_in_index") or 0)))
    return {"count":count,"schema_digest":digest(columns),"index_digest":digest(indexes),
            "server_uuid":str(identity["server_uuid"]),"sampled_at":datetime.now(timezone.utc).isoformat(),
            "snapshot_aligned":False}
