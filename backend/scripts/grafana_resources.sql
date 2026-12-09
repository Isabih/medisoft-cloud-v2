-- Run as database administrator, on central_monitoring only.
-- Exposes only monitoring metadata; no contact details, patient data or host credentials.
CREATE OR REPLACE SQL SECURITY DEFINER VIEW central_monitoring.mc_grafana_resources AS
SELECT h.replication_channel AS channel,h.province,h.district,
       r.cpu_usage,r.ram_usage,r.disk_usage,r.created_at AS observed_at
FROM central_monitoring.health_centers h
JOIN central_monitoring.source_agent_reports r
  ON BINARY r.foss_id=BINARY h.foss_id
 AND BINARY r.db_name=BINARY h.database_name
 AND BINARY r.channel_name=BINARY h.replication_channel
 AND BINARY r.source_peer_ip=BINARY h.source_host
WHERE r.telemetry_revision=2
 AND r.created_at>=UTC_TIMESTAMP()-INTERVAL 2 MINUTE
 AND NOT EXISTS (
 SELECT 1 FROM central_monitoring.source_agent_reports n
 WHERE BINARY n.foss_id=BINARY r.foss_id
 AND BINARY n.db_name=BINARY r.db_name
 AND BINARY n.channel_name=BINARY r.channel_name
 AND BINARY n.source_peer_ip=BINARY r.source_peer_ip
 AND n.telemetry_revision=2 AND n.id>r.id
 );
GRANT SELECT ON central_monitoring.mc_grafana_resources TO 'medicloud_grafana'@'127.0.0.1';
