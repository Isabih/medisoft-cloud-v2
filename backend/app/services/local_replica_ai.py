"""Optional loopback-only Ollama analysis. No raw SQL errors or patient data."""
import json
import threading
import urllib.request
from app.core.config import settings

_lock = threading.Lock()
def analyze_with_ai(d):
    if not settings.enable_local_ai:
        return {"status":"disabled"}
    if not _lock.acquire(blocking=False):
        return {"status":"busy"}
    try:
        a=d.get("analysis",{})
        f=d.get("snapshot",{}).get("fields",{})
        # Strictly structured evidence: omit names, addresses, raw errors and SQL.
        evidence={
            "io":d.get("io_thread") if d.get("io_thread") in ("Yes","No","Connecting","ON","OFF","CONNECTING") else "unknown",
            "sql":d.get("sql_thread") if d.get("sql_thread") in ("Yes","No","ON","OFF") else "unknown",
            "io_errno":f.get("Last_IO_Errno") if isinstance(f.get("Last_IO_Errno"),int) else None,
            "sql_errno":f.get("Last_SQL_Errno") if isinstance(f.get("Last_SQL_Errno"),int) else None,
            "lag_seconds":d.get("seconds_behind") if isinstance(d.get("seconds_behind"),int) else None,
            "checks":[{"label":x["label"],"state":x["state"] if x["state"] in ("online","offline","unknown","unverified","not_registered") else "unknown"} for x in d.get("checks",[])],
            "rule_code":a.get("code"),"rule_confidence":a.get("confidence"),
            "retry_seconds":f.get("Connect_Retry") if isinstance(f.get("Connect_Retry"),int) else None,
        }
        payload={"model":"qwen2.5:3b","stream":False,"keep_alive":0,
          "options":{"num_ctx":2048,"num_predict":350,"num_thread":2,"temperature":0.1},
          "messages":[{"role":"system","content":"You assist a MySQL replication administrator. Use only supplied evidence. Explain probable cause, supporting evidence, uncertainty, safe read-only verification and recovery guidance. Never invent observations, reveal secrets, recommend skipping transactions, resetting replication, disabling security or modifying data. No commands that change state. Be concise."},
          {"role":"user","content":json.dumps(evidence)}]}
        req=urllib.request.Request("http://127.0.0.1:11434/api/chat",data=json.dumps(payload).encode(),headers={"Content-Type":"application/json"})
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req,timeout=120) as response:
            data=json.loads(response.read(262144))
        answer=data.get("message",{}).get("content","").strip()
        if not answer: return {"status":"unavailable"}
        return {"status":"ready","model":"qwen2.5:3b","analysis":answer[:12000]}
    except (OSError,ValueError,TypeError,KeyError):
        return {"status":"unavailable"}
    finally:
        _lock.release()
