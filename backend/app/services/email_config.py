"""Explicit UI email configuration shared by backend and replication watcher."""
import json
import os
import tempfile
from pathlib import Path

CONFIG_PATH = Path("/var/lib/medisoft-replication-email/email-config.json")

def read_override():
    try:
        with CONFIG_PATH.open(encoding="utf-8") as f:
            data=json.load(f)
    except FileNotFoundError:
        return {}
    if not isinstance(data,dict) or not all(isinstance(data.get(k),str) and data[k].strip() for k in ("api_key","from_email","admin_emails")):
        raise RuntimeError("Invalid saved email configuration")
    return {k:data[k] for k in ("api_key","from_email","admin_emails")}

def save_override(cfg):
    # The installed watcher unit creates this private directory for medisoft.
    fd,path=tempfile.mkstemp(prefix=".email-",dir=CONFIG_PATH.parent)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:
            json.dump(cfg,f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(path,CONFIG_PATH)
    finally:
        if os.path.exists(path):
            os.unlink(path)
