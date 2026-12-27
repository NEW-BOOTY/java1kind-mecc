#!/usr/bin/env python3
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
"""Deploy MECC worker + route + DNS.

Deviation from deploy_platform.py, forced by evidence: the Cloudflare
account is at its D1 limit (10 databases; API error 7406 on creating
j1k-mecc, 2026-12-12). Deleting another platform's database was not
authorized. MECC therefore binds an existing JAVA1KIND D1 and uses only
mecc_-prefixed tables, fully isolated from the host platform's tables.
Everything else mirrors deploy_platform.py.
"""
import importlib.util, json, os, sys, urllib.error, urllib.request, uuid
sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
from dynamic_credentials import add_surrogate_to_request, read_json_response
ACCOUNT = "6fc16864377491da6e248d6c19c681ff"
ZONE = "1fc60ec25c4850ad588745094f049d09"
HOST_DB = "j1k-ai-bridge"  # existing D1; MECC tables are mecc_-prefixed
spec = importlib.util.spec_from_file_location("cf_api", "/home/hatch/workspace/custom-connectors/custom.cloudflare/bin/cf_api.py")
cf = importlib.util.module_from_spec(spec); spec.loader.exec_module(cf)
SCHEMA = [
 "CREATE TABLE IF NOT EXISTS mecc_users(id INTEGER PRIMARY KEY AUTOINCREMENT,email TEXT UNIQUE NOT NULL,name TEXT,salt TEXT NOT NULL,pass_hash TEXT NOT NULL,created_at TEXT NOT NULL)",
 "CREATE TABLE IF NOT EXISTS mecc_sessions(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,token_hash TEXT UNIQUE NOT NULL,csrf TEXT NOT NULL,expires_at TEXT NOT NULL,created_at TEXT NOT NULL)",
 "CREATE TABLE IF NOT EXISTS mecc_records(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,title TEXT NOT NULL,input TEXT,result TEXT,created_at TEXT NOT NULL)",
 "CREATE TABLE IF NOT EXISTS mecc_audit_log(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER,action TEXT NOT NULL,detail TEXT,created_at TEXT NOT NULL)",
 "CREATE INDEX IF NOT EXISTS idx_mecc_records_user ON mecc_records(user_id,id)",
 "CREATE INDEX IF NOT EXISTS idx_mecc_audit_user ON mecc_audit_log(user_id,id)",
]
def main():
    proj = os.path.dirname(os.path.abspath(__file__))
    slug, worker, host = "mecc", "j1k-mecc", "mecc.java1kind.xyz"
    dbs = cf.call("GET", f"/accounts/{ACCOUNT}/d1/database?per_page=100")["result"]
    db = next((x for x in dbs if x["name"] == HOST_DB), None)
    if not db:
        print(f"HOST DB {HOST_DB} NOT FOUND; databases: {[d['name'] for d in dbs]}"); sys.exit(1)
    dbid = db["uuid"]
    for sql in SCHEMA:
        cf.call("POST", f"/accounts/{ACCOUNT}/d1/database/{dbid}/query", {"sql": sql})
    code = open(os.path.join(proj, "worker.js"), "rb").read()
    boundary = "----j1k" + uuid.uuid4().hex
    meta = json.dumps({"main_module": "worker.js", "compatibility_date": "2024-11-01",
        "bindings": [{"type": "d1", "name": "DB", "id": dbid},
                     {"type": "plain_text", "name": "PLATFORM", "text": slug}]})
    body = b""
    for name, ctype, data, fname in [("metadata", "application/json", meta.encode(), None),
                                     ("worker.js", "application/javascript+module", code, "worker.js")]:
        body += f"--{boundary}\r\n".encode()
        disp = f'Content-Disposition: form-data; name="{name}"' + (f'; filename="{fname}"' if fname else "")
        body += (disp + f"\r\nContent-Type: {ctype}\r\n\r\n").encode() + data + b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    req = urllib.request.Request(f"https://api.cloudflare.com/client/v4/accounts/{ACCOUNT}/workers/scripts/{worker}",
        data=body, method="PUT", headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    add_surrogate_to_request(req, "custom.cloudflare", allowed_hosts=["api.cloudflare.com"])
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            up = read_json_response(resp)
    except urllib.error.HTTPError as e:
        print("WORKER UPLOAD FAILED", e.code, e.read().decode("utf-8", "replace")[:1000]); sys.exit(1)
    if not up.get("success"):
        print("WORKER UPLOAD FAILED", json.dumps(up)[:1000]); sys.exit(1)
    recs = cf.call("GET", f"/zones/{ZONE}/dns_records?name={host}")["result"]
    dns = recs[0] if recs else cf.call("POST", f"/zones/{ZONE}/dns_records",
        {"type": "AAAA", "name": slug, "content": "100::", "proxied": True, "ttl": 1})["result"]
    routes = cf.call("GET", f"/zones/{ZONE}/workers/routes")["result"]
    pattern = f"{host}/*"
    route = next((r for r in routes if r["pattern"] == pattern), None)
    if route:
        if route.get("script") != worker:
            route = cf.call("PUT", f"/zones/{ZONE}/workers/routes/{route['id']}",
                            {"pattern": pattern, "script": worker})["result"]
    else:
        route = cf.call("POST", f"/zones/{ZONE}/workers/routes",
                        {"pattern": pattern, "script": worker})["result"]
    state = {"slug": slug, "host": host, "url": f"https://{host}/", "worker": worker,
             "d1_name": HOST_DB, "d1_id": dbid, "route_id": route["id"], "pattern": pattern,
             "dns_id": dns["id"], "dns_type": dns["type"],
             "storage_note": "Account at 10-D1 limit (error 7406 creating j1k-mecc); MECC uses isolated mecc_-prefixed tables in the host D1. Migrate to a dedicated j1k-mecc D1 if a slot frees up."}
    json.dump(state, open(os.path.join(proj, "deploy-state.json"), "w"), indent=2)
    print(json.dumps(state, indent=2))
if __name__ == "__main__":
    main()
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
