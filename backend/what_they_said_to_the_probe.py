"""What the funder actually said to the two probe claims, and who said it.

Read only. A refusal is theirs or ours and the trail says which: an
http_status and their transaction number is theirs; NOT_SENT or NOT_ROUTED
is ours.
"""
from __future__ import annotations
import io, os, pathlib, sys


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
for r in db.execute(sa.text("""
    select id, claim_number, status, currency_code, amount_claimed,
           amount_approved, response_message, reversed_at
      from claims where id in (1350, 1351) order by id""")):
    print("=" * 74)
    print(f"claim {r.id}  {r.claim_number}  {r.status}")
    print(f"   {r.currency_code} asked {r.amount_claimed} allowed {r.amount_approved}")
    print(f"   response_message : {r.response_message}")
    print(f"   reversed_at      : {r.reversed_at}")
print()
print("=" * 74)
print("THE TRAIL, WHICH SAYS WHOSE WORDS THESE ARE")
print("=" * 74)
for r in db.execute(sa.text("""
    select claim_id, what, source, said, reference, at
      from claim_events where claim_id in (1350, 1351)
     order by claim_id, id""")):
    print(f"   {r.claim_id} {r.what:<10} {r.source:<7} {r.reference:<18} {str(r.said or '')[:90]}")
print()
print("=" * 74)
print("DID ANY OTHER CLAIM EVER CARRY CLM261200326?")
print("=" * 74)
for r in db.execute(sa.text("""
    select id, pharmacy_id, patient_id, status, created_at
      from claims where claim_number = 'CLM261200326' order by id""")):
    print(f"   claim {r.id} pharmacy {r.pharmacy_id} {r.status} {r.created_at}")
db.close()
