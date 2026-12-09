"""Read-only configuration fingerprinting and evidence classification."""
import hashlib
import json
from sqlalchemy import text

def fingerprint(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(",",":"),default=str).encode()).hexdigest()

def configuration(db):
    if db.execute(text("SELECT DATABASE()")).scalar() != "central_monitoring":
        raise RuntimeError("Wrong database")
    channels={}
    for r in db.execute(text("SELECT CHANNEL_NAME, HOST, PORT FROM performance_schema.replication_connection_configuration ORDER BY CHANNEL_NAME")).mappings():
        channels[r["CHANNEL_NAME"]]={"host":r["HOST"],"port":r["PORT"],"filters":[]}
    for r in db.execute(text("SELECT CHANNEL_NAME,FILTER_NAME,FILTER_RULE FROM performance_schema.replication_applier_filters ORDER BY CHANNEL_NAME,FILTER_NAME,FILTER_RULE")).mappings():
        if r["CHANNEL_NAME"] in channels:
            channels[r["CHANNEL_NAME"]]["filters"].append([r["FILTER_NAME"],r["FILTER_RULE"]])
    global_filters=[[r["FILTER_NAME"],r["FILTER_RULE"]] for r in db.execute(text("SELECT FILTER_NAME,FILTER_RULE FROM performance_schema.replication_applier_global_filters ORDER BY FILTER_NAME,FILTER_RULE")).mappings()]
    return {ch:fingerprint({"channel":ch,"config":v,"global_filters":global_filters}) for ch,v in channels.items()}

def drift(current, approved):
    return [{"channel":ch,"state":"missing_channel" if ch not in current else "unapproved" if ch not in approved else "matched" if current[ch]==approved[ch] else "changed"} for ch in sorted(current.keys()|approved.keys())]

def approved_baseline(db):
    return {r["channel"]:r["fingerprint"] for r in db.execute(text("SELECT channel,fingerprint FROM mc_intelligent_baseline")).mappings()}

def inspect_configuration(db):
    return drift(configuration(db),approved_baseline(db))

def classify(io,sql,registry_matches,filter_state):
    findings=[]
    if io in ("OFF","CONNECTING"): findings.append("receiver_interrupted")
    if sql=="OFF": findings.append("applier_stopped")
    if registry_matches==0: findings.append("unregistered_or_host_mismatch")
    if registry_matches is not None and registry_matches>1: findings.append("ambiguous_registry")
    if filter_state=="changed": findings.append("configuration_drift")
    if filter_state=="unapproved": findings.append("configuration_unverified")
    return findings
