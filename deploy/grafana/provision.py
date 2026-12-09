#!/usr/bin/env python3
"""Provision Grafana OSS using the existing read-only MySQL account."""
import getpass, grp, json, os, pathlib, subprocess, tempfile

def write(path, obj, mode):
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(obj, f, indent=2)
        os.chown(tmp, 0, grp.getgrnam("grafana").gr_gid)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

if os.geteuid() != 0:
    raise SystemExit("Run with sudo")
grp.getgrnam("grafana")
subprocess.run(["systemctl","cat","grafana-server"],check=True,stdout=subprocess.DEVNULL)
password = getpass.getpass("Grafana MySQL password: ")
if not password or password == "REPLACE_WITH_STRONG_UNIQUE_PASSWORD":
    raise SystemExit("Use the rotated database password")
dashboard = json.loads(pathlib.Path(__file__).with_name("medicloud-intelligence.json").read_text())
folder = "/var/lib/grafana/dashboards/medicloud"
write(folder+"/medicloud-intelligence.json",dashboard,0o644)
write("/etc/grafana/provisioning/datasources/medicloud.yaml",{"apiVersion":1,"datasources":[{"name":"Medicloud Intelligence","uid":"medicloud-mysql","type":"mysql","access":"proxy","url":"127.0.0.1:3306","user":"medicloud_grafana","jsonData":{"database":"central_monitoring","timezone":"+00:00","timeInterval":"15s","maxOpenConns":5,"maxIdleConns":2},"secureJsonData":{"password":password.replace("$","$$")},"editable":False}]},0o640)
write("/etc/grafana/provisioning/dashboards/medicloud.yaml",{"apiVersion":1,"providers":[{"name":"Medicloud","folder":"Medicloud","type":"file","disableDeletion":True,"updateIntervalSeconds":30,"options":{"path":folder}}]},0o644)
subprocess.run(["systemctl","restart","grafana-server"],check=True)
subprocess.run(["systemctl","is-active","grafana-server"],check=True)
print("Provisioned 14 panels. Check datasource and dashboard from authenticated Grafana UI.")
