"""The shape of one stored claim request. Read only, no patient identifiers printed."""
from __future__ import annotations
import io, json, os, pathlib, sys


def _t():
    for l in io.open(pathlib.Path(__file__).resolve().parent / ".env",
                     encoding="utf-8", newline=""):
        if l.startswith("SEED_TARGET_URL="):
            return l.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("no SEED_TARGET_URL")


os.environ["DATABASE_URL"] = _t()
os.environ.setdefault("DB_CONNECT_TIMEOUT", "45")
import sqlalchemy as sa                                          # noqa: E402
from app.database import SessionLocal                            # noqa: E402
from app.tenancy import set_current_pharmacy                     # noqa: E402

set_current_pharmacy(5)
db = SessionLocal()
r = db.execute(sa.text("""
    select transaction_id, funder_id, status, request_json
      from gateway_transactions
     where pharmacy_id = 5 and kind = 'claim'
       and coalesce(request_json,'') <> ''
     order by created_at desc limit 1""")).one()
print(r.funder_id, r.status, len(r.request_json), "bytes")
req = json.loads(r.request_json)
print("type:", type(req).__name__)


def keys(node, path="", depth=0):
    if depth > 6:
        return
    if isinstance(node, dict):
        for k, v in node.items():
            if isinstance(v, (dict, list)):
                print(f"{'  '*depth}{path}{k} ({type(v).__name__}"
                      + (f", {len(v)}" if isinstance(v, list) else "") + ")")
                keys(v, "", depth + 1)
    elif isinstance(node, list) and node:
        keys(node[0], "", depth)


keys(req)
