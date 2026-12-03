"""Read-only MySQL replica evidence and deterministic diagnostic reasoning."""
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

FIELDS = (
    "Channel_Name", "Source_Host", "Source_Port", "Replica_IO_State",
    "Replica_IO_Running", "Replica_SQL_Running", "Replica_SQL_Running_State",
    "Seconds_Behind_Source", "Last_IO_Errno", "Last_IO_Error",
    "Last_IO_Error_Timestamp", "Last_SQL_Errno", "Last_SQL_Error",
    "Last_SQL_Error_Timestamp", "Source_Log_File", "Read_Source_Log_Pos",
    "Relay_Source_Log_File", "Exec_Source_Log_Pos", "Relay_Log_Space",
    "Connect_Retry", "Source_Retry_Count", "Auto_Position", "Source_SSL_Allowed",
)
def replica_status(db, channel):
    # Bound SQL literal, never interpolate user-supplied channel names.
    try:
        row=db.execute(text("SHOW REPLICA STATUS FOR CHANNEL :channel"),{"channel":channel}).mappings().first()
        if row is None:
            return {"status":"unavailable","reason":"MySQL returned no row for this channel"}
        if row.get("Channel_Name") != channel:
            return {"status":"unavailable","reason":"Channel identity mismatch"}
        return {"status":"available","fields":{k:row.get(k) for k in FIELDS}}
    except SQLAlchemyError:
        db.rollback()
        return {"status":"unavailable","reason":"SHOW REPLICA STATUS failed; check REPLICATION CLIENT privilege and MySQL compatibility"}

def analyze(row, snapshot, checks):
    f=snapshot.get("fields",{})
    io=f.get("Replica_IO_Running") or row.get("io_thread")
    sql=f.get("Replica_SQL_Running") or row.get("sql_thread")
    ie=f.get("Last_IO_Errno",row.get("io_error_number"))
    se=f.get("Last_SQL_Errno")
    io_on=io in ("Yes","ON")
    sql_on=sql in ("Yes","ON")
    states={c["label"]:c["state"] for c in checks}
    evidence=[]
    def add(label,value):
        evidence.append({"label":label,"value":str(value)})
    add("IO receiver",io)
    add("SQL applier",sql)
    if ie: add("Last IO error number",ie)
    if se: add("Last SQL error number",se)
    for k in ("Local MySQL","Local Internet","Local VPN","Cloud to source VPN","Source MySQL TCP port"):
        add(k,states.get(k,"unknown"))
    gaps=[]
    if snapshot["status"]!="available": gaps.append(snapshot["reason"])
    if states.get("Local MySQL")=="unknown": gaps.append("Fresh authenticated source-agent telemetry unavailable.")
    if not io_on and not sql_on:
        gaps.append("Both threads are affected; inspect both error messages independently.")
    if not sql_on and se in (1032,1062):
        code="sql_data_conflict"; confidence="high"
        reason="SQL applier reports a missing row or duplicate key. This is a replication apply conflict, not a VPN diagnosis."
        actions=["Inspect the exact SQL error and affected transaction with the DBA.","Compare the affected data using a consistent snapshot before choosing a recovery method.","Do not skip transactions or reset replication automatically."]
    elif not sql_on and se:
        code="sql_apply_error"; confidence="high"
        reason="MySQL reports an SQL applier error; the error message is direct evidence of an apply failure."
        actions=["Review the SQL error and affected transaction.","Check schema compatibility and source/replica data consistency.","Have the DBA approve any recovery action."]
    elif not io_on and ie in (1045,1130):
        code="source_auth"; confidence="high"
        reason="MySQL reports replication login or host authorization failure. A reachable TCP port does not rule this out."
        actions=["Verify the configured replication account and source host authorization.","Check source authentication plugin and TLS requirements.","Do not reset the channel or expose credentials."]
    elif not io_on and ie in (1236,1593):
        code="source_binlog"; confidence="high"
        reason="MySQL reports a source binary-log or replication configuration failure."
        actions=["Review the exact IO error, source binary-log retention and replica coordinates.","Confirm GTID compatibility before deciding on recovery.","Do not purge logs or change replication coordinates automatically."]
    elif not io_on and ie in (2026,2061):
        code="source_tls_auth"; confidence="high"
        reason="MySQL reports a TLS or authentication protocol error."
        actions=["Inspect the source TLS and authentication-plugin configuration.","Verify the replication account requirements without disabling encryption."]
    elif io_on and sql_on:
        code="threads_running"; confidence="high"
        reason="Both threads are running at inspection time. Previous errors may be historical; synchronization is not proven by thread state alone."
        actions=["Check measured lag and transaction progress.","Review historical errors only if they recur."]
    elif not sql_on and io_on:
        code="sql_stopped"; confidence="moderate"
        reason="Receiver is running but SQL applier is not. Connectivity is not the primary explanation for the stopped applier."
        actions=["Obtain Last_SQL_Error and worker diagnostics.","Verify whether the applier was intentionally stopped.","Do not restart until the cause is understood."]
    elif states.get("Source MySQL TCP port")=="online":
        code="session_not_established"; confidence="moderate"
        reason="Source TCP port is reachable now, but IO has not established a replication session. This may be a retry in progress or an authentication/protocol issue."
        actions=["Correlate the timestamped IO error with the successful TCP probe.","Inspect source MySQL logs, account permissions and retry interval.","Repeat the diagnosis after the existing retry interval."]
    elif states.get("Cloud to source VPN")=="online":
        code="mysql_port_unreachable"; confidence="moderate"
        reason="VPN responded but the configured MySQL TCP connection did not succeed."
        actions=["Check source MySQL listener and service status.","Verify VPN interface bind address and firewall policy."]
    else:
        code="connectivity_unverified"; confidence="low"
        reason="The available checks cannot distinguish VPN, routing, firewall or source-service failure."
        actions=["Verify local Internet, Tailscale and MySQL service.","Repeat network probes and inspect the timestamped IO error."]
    if not io_on and not sql_on and code.startswith("sql_"):
        actions.append("Investigate the independent IO failure using its recorded error and connectivity checks.")
    return {"engine":"Evidence-based rules","code":code,"confidence":confidence,"reason":reason,"actions":actions,"evidence":evidence,"limitations":gaps}
