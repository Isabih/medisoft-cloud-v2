"""Export current fingerprints for review; approval requires an explicit file."""
import argparse
import json
import re
from sqlalchemy import text
from app.core.database import SessionLocal
from app.services.intelligent_guardian import configuration

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--approve-file")
    a=p.parse_args()
    with SessionLocal() as db:
        current=configuration(db)
        if not a.approve_file:
            print(json.dumps(current,indent=2,sort_keys=True))
            return
        with open(a.approve_file,encoding="utf-8") as f:
            approved=json.load(f)
        if not isinstance(approved,dict) or not approved or any(ch not in current or not isinstance(v,str) or not re.fullmatch("[0-9a-f]{64}",v) or current[ch]!=v for ch,v in approved.items()):
            raise SystemExit("Approval file does not match current configuration")
        for ch,value in approved.items():
            db.execute(text("""INSERT INTO mc_intelligent_baseline(channel,fingerprint,approved_at)
              VALUES(:ch,:v,UTC_TIMESTAMP(6)) ON DUPLICATE KEY UPDATE fingerprint=:v,approved_at=UTC_TIMESTAMP(6)"""),{"ch":ch,"v":value})
        db.commit()
if __name__=="__main__":
    main()
