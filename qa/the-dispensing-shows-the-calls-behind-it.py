"""What the funder was asked is readable where the question gets asked.

Every call to a switch has always been written down with the request and the
answer word for word. The only screen that read them was the switch log on the
Admin tab - so "this one did not go through, what happened?" was asked on a
dispensing and answered on somebody else's screen, if at all. A funder query
arriving months later is answered from the dispensing record, and the call
that produced it has to be beside it.

Worse, the calls that never reached a wire were not written down at all. A
claim or a fingerprint refused by routing - no NH263 fund code on the scheme,
a fund held in another currency, a funder pointed at the simulator, no adapter
- returned silently, so the commonest outcome of either left the counter
saying nobody was asked and the log with nothing in it.

This guard holds four things:

  THE REFUSALS ARE RECORDED. Both the claim send and the fingerprint verify
  write a row the moment routing refuses: not sent, not routed, and no HTTP
  status, because there was no HTTP.

  A CALL IS TIED TO A DISPENSING HONESTLY. A claim call carries the claim
  number, so that link is exact. A fingerprint is asked before any claim
  exists, so it is matched on the membership number and the clock - and is
  reported as having been matched that way, because the next person to read
  the screen will act on what it says.

  THE CLOCK IS A WINDOW, NOT A DAY. A verify from another visit by the same
  member must not be dragged onto this dispensing.

  AND THE SCREENS ASK FOR IT. A reader nothing renders is a reader nobody
  reads.

Run:  python qa/the-dispensing-shows-the-calls-behind-it.py
"""
from __future__ import annotations

import io
import os
import pathlib
import sys
from datetime import datetime, timedelta

SCRATCH = pathlib.Path(os.environ.get("SCRATCH", ".")) / "funder-calls.sqlite"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.database import Base, SessionLocal, engine        # noqa: E402
from app import branch_scope, models, tenancy              # noqa: E402
from app.services import funder_calls                      # noqa: E402

DETAIL = ROOT / "backend" / "app" / "routers" / "detail_router.py"
LIST_API = ROOT / "backend" / "app" / "routers" / "dispensing_router.py"
VERIFY = ROOT / "backend" / "app" / "routers" / "claiming_router.py"
SWITCH = ROOT / "backend" / "app" / "services" / "claim_switch.py"
DETAIL_SCREEN = ROOT / "frontend" / "src" / "pages" / "DispensingDetail.tsx"
LIST_SCREEN = ROOT / "frontend" / "src" / "pages" / "DispensingHistory.tsx"
CALLS_SCREEN = ROOT / "frontend" / "src" / "components" / "FunderCalls.tsx"


def read(path) -> str:
    return io.open(path, encoding="utf-8").read()


def session():
    """A session shaped like the one a request gets, tenant stamp and all."""
    db = SessionLocal()
    tenancy.stamp(db)
    branch_scope.stamp(db)
    return db


Base.metadata.create_all(engine)
failures = []


def check(condition, message):
    print(f"  {'ok  ' if condition else 'FAIL'} {message}")
    if not condition:
        failures.append(message)


# ---------------------------------------------------------------------------
print("\n1. the calls behind one handover\n")

MEMBER = "14305110"
WHEN = datetime(2026, 10, 21, 12, 22, 8)

with tenancy.unscoped(), branch_scope.every_branch():
    db = session()
    shop = models.Pharmacy(name="Care Xpress Pharmacy")
    db.add(shop)
    db.flush()
    scheme = models.MedicalAid(name="First Mutual Health", scheme_code="FMH",
                               currency_code="USD")
    db.add(scheme)
    db.flush()
    patient = models.Patient(first_name="Panashe", last_name="Musanhu",
                             medical_aid_id=scheme.id,
                             medical_aid_number=MEMBER, dependent_code="00")
    db.add(patient)
    db.flush()
    sale = models.Sale(sale_number="CX-004417", total=630.00,
                       status="completed", created_at=WHEN)
    db.add(sale)
    db.flush()
    claim = models.Claim(claim_number="CLM-004417", sale_id=sale.id,
                         patient_id=patient.id, medical_aid_id=scheme.id,
                         amount_claimed=630.00, currency_code="USD",
                         created_at=WHEN)
    db.add(claim)
    db.flush()

    # The four rows a real counter produces, and one that belongs elsewhere.
    rows = [
        # The claim, refused by routing before it reached a wire.
        models.GatewayTransaction(
            transaction_id="TX-NOTSENT", kind="claim", status="NOT_SENT",
            error_code="NOT_ROUTED", http_status=0, created_at=WHEN,
            request_json='{"claim_number": "CLM-004417", "scheme": "First Mutual Health"}',
            response_json='{"said": "First Mutual Health carries no NH263 fund code."}'),
        # The claim again, this time over the wire and answered.
        models.GatewayTransaction(
            transaction_id="TX-SENT", kind="claim", status="PROCESSED",
            http_status=200, created_at=WHEN + timedelta(minutes=2),
            request_json='{"claim_number": "CLM-004417"}',
            response_json='{"message": "AMOUNT CLAIMED EXCEEDS TARIFF AMOUNT"}'),
        # The fingerprint, which carries no claim number at all.
        models.GatewayTransaction(
            transaction_id="TX-PRINT", kind="biometric", status="NOT_SENT",
            error_code="NOT_ROUTED", http_status=0,
            created_at=WHEN - timedelta(minutes=3),
            request_json='{"policy_number": "14305110", "scheme": "First Mutual Health"}',
            response_json='{"said": "This scheme has no NH263 fund code on it."}'),
        # The same member's print from another visit, well outside the window.
        models.GatewayTransaction(
            transaction_id="TX-YESTERDAY", kind="biometric", status="MATCHED",
            http_status=200, created_at=WHEN - timedelta(days=1),
            request_json='{"policy_number": "14305110"}',
            response_json='{"matched": true}'),
        # And somebody else's claim entirely.
        models.GatewayTransaction(
            transaction_id="TX-OTHER", kind="claim", status="PROCESSED",
            http_status=200, created_at=WHEN,
            request_json='{"claim_number": "CLM-009999"}',
            response_json='{"message": "fine"}'),
    ]
    db.add_all(rows)
    db.commit()

    found = funder_calls.for_sale(db, sale, patient)
    ids = [r["transaction_id"] for r in found]

    check("TX-NOTSENT" in ids and "TX-SENT" in ids,
          "both of the claim's own calls are found, sent and never sent")
    check("TX-PRINT" in ids,
          "the fingerprint is found, though it carries no claim number")
    check("TX-YESTERDAY" not in ids,
          "the same member's print from yesterday is left out of this handover")
    check("TX-OTHER" not in ids,
          "somebody else's claim is not dragged onto this one")

    by_id = {r["transaction_id"]: r for r in found}
    check(by_id.get("TX-SENT", {}).get("linked_by") == "claim",
          "a claim call says it was linked by the claim number")
    check(by_id.get("TX-PRINT", {}).get("linked_by") == "member and time",
          "a fingerprint says it was linked by the membership number and the "
          "clock, which is not the same thing")
    check(by_id.get("TX-NOTSENT", {}).get("said")
          == "First Mutual Health carries no NH263 fund code.",
          "the routing sentence survives to the screen")
    check(by_id.get("TX-SENT", {}).get("said")
          == "AMOUNT CLAIMED EXCEEDS TARIFF AMOUNT",
          "a funder's own message is read out of its own shape")
    check(by_id.get("TX-NOTSENT", {}).get("http_status") == 0,
          "a call that never reached a wire has no HTTP status")
    check([r["at"] for r in found] == sorted(
              [r["at"] for r in found], reverse=True),
          "newest first, so the last thing that happened is read first")

    # ---- and the list's counts -------------------------------------------
    print("\n2. the list says whether a switch was reached\n")
    counts = funder_calls.counts_for_claims(db, [claim.id])
    mine = counts.get(claim.id, {})
    check(mine.get("calls") == 2,
          "both of the claim's calls are counted on the list row")
    check(mine.get("worst") == "NOT_SENT",
          "the failure holds the row even though a later call went through")
    check("fund code" in (mine.get("said") or ""),
          "and the row carries the reason, not just the status")
    check(funder_calls.counts_for_claims(db, []) == {},
          "no claims asked about is an empty answer, not an error")
    check(funder_calls.for_sale(db, None) == [],
          "a handover with no sale behind it reads as no calls")
    db.close()

# ---------------------------------------------------------------------------
print("\n3. the refusals are written down at all\n")

verify = read(VERIFY)
switch = read(SWITCH)

check('status="NOT_SENT", error_code="NOT_ROUTED"' in verify,
      "the fingerprint verify records the call routing refused")
check('status="NOT_SENT", error_code="NOT_ROUTED"' in switch,
      "the claim send records the call routing refused")
check('"where": "routing"' in verify,
      "and the verify tells the counter whose side the fault is on")
check('else "funder" if exc.answered else "network"' in verify,
      "a funder refusing our request is told apart from not reaching them")
check("commit=False" in switch.split('error_code="NOT_ROUTED"')[1][:600],
      "the claim's row leaves the commit to the sale being settled around it")

# ---------------------------------------------------------------------------
print("\n4. and something renders it\n")

detail = read(DETAIL)
check("funder_calls.for_sale(" in detail,
      "the dispensing detail endpoint returns the calls")
check("funder_calls" in read(LIST_API)
      and "counts_for_claims" in read(LIST_API),
      "the captures list endpoint returns the counts")

screen = read(DETAIL_SCREEN)
check("FunderCalls" in screen and "funder_calls" in screen,
      "the dispensing detail screen draws them")
check("callWords(" in read(LIST_SCREEN),
      "the captures list screen says whether a switch was reached")

calls_screen = read(CALLS_SCREEN)
check("/api/gateway/transactions/" in calls_screen,
      "and the request and the reply in full are one press away")
check("Never sent" in calls_screen,
      "a call that never happened is named, not left blank")
check("matched by membership" in calls_screen,
      "the screen itself says when a link was made on the clock")

# ---------------------------------------------------------------------------
print()
if failures:
    print(f"{len(failures)} thing(s) a dispensing cannot tell you:")
    for f in failures:
        print(f"  - {f}")
    raise SystemExit(1)
print("what the funder was asked is readable where the question is asked")
print("a call tied to a dispensing says how it was tied")
