"""Run locally with a scoped MySQL account. Emits aggregates only."""
import argparse
import json
import os
import pymysql
from app.services.orders_observation import observe

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--schema",required=True)
    a=p.parse_args()
    with pymysql.connect(host=os.getenv("MYSQL_HOST","127.0.0.1"),port=int(os.getenv("MYSQL_PORT","3306")),
         user=os.environ["MYSQL_USER"],password=os.environ["MYSQL_PASSWORD"],
         cursorclass=pymysql.cursors.DictCursor,connect_timeout=5,read_timeout=10,write_timeout=5,autocommit=True) as db:
        with db.cursor() as cur:
            print(json.dumps(observe(cur,a.schema)))
if __name__=="__main__":
    main()
