"""Conservative verification of independently supplied, trusted checkpoint evidence.

A matching GTID string alone does not establish that a count was taken at that
checkpoint. Collectors must independently prove snapshot alignment first.
"""
from dataclasses import dataclass

@dataclass(frozen=True)
class Evidence:
    facility: str
    source_uuid: str
    checkpoint: str
    count: int
    schema_digest: str
    index_digest: str
    snapshot_aligned: bool = False

def compare(local, cloud):
    if not local or not cloud or not local.snapshot_aligned or not cloud.snapshot_aligned:
        return {"status":"unverified","reason":"Aligned snapshot evidence unavailable"}
    if not local.checkpoint or not local.source_uuid or not local.facility or (local.facility,local.source_uuid,local.checkpoint)!=(cloud.facility,cloud.source_uuid,cloud.checkpoint):
        return {"status":"unverified","reason":"Checkpoint or source identity differs"}
    if any(type(v) is not int or v<0 for v in (local.count,cloud.count)) or not all((local.schema_digest,cloud.schema_digest,local.index_digest,cloud.index_digest)):
        return {"status":"unverified","reason":"Incomplete evidence"}
    return {"status":"aggregate_match" if local.count==cloud.count and local.schema_digest==cloud.schema_digest and local.index_digest==cloud.index_digest else "aggregate_mismatch",
            "count_difference":local.count-cloud.count,
            "schema_matches":local.schema_digest==cloud.schema_digest,
            "indexes_match":local.index_digest==cloud.index_digest,
            "row_content_verified":False}
