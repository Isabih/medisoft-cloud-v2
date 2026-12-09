# Intelligence rollout gates
- Grafana uses same-origin /grafana-ui and separate authenticated Grafana session. Do not enable anonymous access.
- Run backend/scripts/grafana_resources.sql as DBA before installing dashboard v2. Missing local agents produce no resource values. Cloud resources not included.
- Export candidates via python -m scripts.review_facility_registry export review.csv. Fill actual facility metadata and identity evidence from trusted inventory, approve YES only after independent verification. Validate then apply with --reviewer. No auto-enrollment. SQL-stopped channels require manual review and remediation separately; do not change filters.
- Orders probe remains aggregate-only and unaligned. Matched verification needs independently captured source and replica snapshots at a proven common checkpoint. Do not set snapshot_aligned on the basis of timestamp or GTID alone. No live replication pauses.
- Merge into existing isolated release worktree, resolve conflicts, run tests and typecheck, review npm production audit, then deploy with backups and rollback. Keep only one intelligent collector.
