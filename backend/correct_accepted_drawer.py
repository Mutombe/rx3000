"""Re-reconcile a committed cash-up against corrected system figures.

The cash office counted Chinamano run 47 against a system figure that read a
claimed sale at its full bill instead of the shortfall the patient handed over.
See `what_reached_the_drawer`. Nothing anybody counted was wrong; the thing
they were counted against was, which is exactly the case
`recount_against_corrected_system` exists for.

Dry by default. Pass --write to commit.

    python -E correct_accepted_drawer.py 129 "why" [--write]
"""
import io
import json
import os
import sys


def _t():
    for line in io.open(".env", encoding="utf-8", newline="").read().splitlines():
        if line.startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip()
    sys.exit("no SEED_TARGET_URL")


os.environ["DATABASE_URL"] = _t()

from app import branch_scope, tenancy                   # noqa: E402
from app.database import SessionLocal                   # noqa: E402
from app.models import Shift, User                      # noqa: E402
from app.services import cashup                         # noqa: E402

PHARMACY = 5
shift_id = int(sys.argv[1])
why = sys.argv[2]
write = "--write" in sys.argv

token = tenancy.set_current_pharmacy(PHARMACY)
try:
    with branch_scope.every_branch():
        db = SessionLocal()
        tenancy.stamp(db)
        branch_scope.stamp(db)
        shift = db.get(Shift, shift_id)
        if shift is None or shift.pharmacy_id != PHARMACY:
            sys.exit(f"shift {shift_id} is not this pharmacy's")
        actor = (db.query(User).filter(User.username == "carexpress").first()
                 or db.query(User).filter(User.role == "admin").first())
        before = {
            "counted_cash": shift.counted_cash,
            "expected_cash": shift.expected_cash,
            "variance": shift.variance,
            "card_total": shift.card_total,
            "notes": shift.notes,
        }
        kept = json.loads(shift.cashup_json or "{}")
        print(f"shift {shift_id}  till {shift.till_no} run {shift.run_number} "
              f"branch {shift.branch_id}")
        print(f"  cash_source = {kept.get('cash_source')!r}")
        print(f"  before: {before}")
        print(f"  coinage before: {kept.get('coinage')}")

        result = cashup.recount_against_corrected_system(
            db, shift, why=why, actor_id=actor.id if actor else None)
        print(f"\n  after : counted_cash={shift.counted_cash} "
              f"expected_cash={shift.expected_cash} variance={shift.variance} "
              f"card_total={shift.card_total}")
        fresh = json.loads(shift.cashup_json or "{}")
        print(f"  coinage after : {fresh.get('coinage')}")
        for c in fresh.get("corrections") or []:
            print(f"  correction: {c.get('why')}")
            print(f"     was {c.get('was')}")
            print(f"     now {c.get('now')}")
            print(f"     accepted_followed {c.get('accepted_followed')}")
        if write:
            db.commit()
            print("\nWRITTEN")
        else:
            db.rollback()
            print("\nDRY RUN - nothing written. Pass --write to commit.")
        db.close()
finally:
    tenancy.reset_current_pharmacy(token)
