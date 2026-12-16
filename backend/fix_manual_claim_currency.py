"""Re-record one manual claim whose funder figure was typed in fund money.

    python -E fix_manual_claim_currency.py CLM261200361 22.00 [--write]

THE FAULT. The claim was held in USD while the fund - FIRST MUTUAL HEALTH
ZWG - settles in ZWG. The dispenser typed 770, correctly, off the funder's
screen in ZWG. `record_by_hand` read it as USD, so the patient's share came
out as max(30.00 - 770.00, 0) = 0.00: a shortfall of nothing, a till asking
for nothing, and a blank result page.

This reverses our record of that claim - the funder is not told, because a
manual claim was never sent to one and their record of it is correct - and
records it again with the funder's allowance expressed in the money this
claim is held in.

Nothing is written without --write.
"""
from __future__ import annotations

import io
import os
import sys


def _target() -> str:
    here = os.path.dirname(os.path.abspath(__file__))
    for line in io.open(os.path.join(here, ".env"), encoding="utf-8",
                        newline=""):
        if line.startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("SEED_TARGET_URL is not in backend/.env")


def main() -> int:
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    number = sys.argv[1]
    allowed = float(sys.argv[2])
    write = "--write" in sys.argv

    os.environ["DATABASE_URL"] = _target()
    os.environ.setdefault("DB_CONNECT_TIMEOUT", "45")

    from app.database import SessionLocal
    from app.models import Claim, Patient, Sale
    from app.services import claim_trail, claims_engine, currency
    from app.tenancy import set_current_pharmacy

    set_current_pharmacy(5)
    db = SessionLocal()
    old = db.query(Claim).filter(Claim.claim_number == number).one_or_none()
    if old is None:
        sys.exit(f"No claim here is numbered {number}.")
    if not old.recorded_by_hand:
        sys.exit(f"{number} was not recorded by hand. This script only "
                 f"corrects a manual record, where no funder was ever sent "
                 f"anything and there is nothing to take back off one.")
    if old.status == "reversed":
        sys.exit(f"{number} is already reversed.")

    sale = db.get(Sale, old.sale_id)
    patient = db.get(Patient, old.patient_id)
    code, rate = currency.for_a_claim(db, patient)
    whole = round(float(sale.total or 0.0), 2)

    print(f"claim:        {old.claim_number}  {old.status}  "
          f"recorded_by_hand={old.recorded_by_hand}")
    print(f"sale:         #{sale.id} {sale.sale_number}  {whole:.2f} "
          f"{sale.currency_code}  ({sale.status})")
    print(f"claim money:  {old.currency_code}   "
          f"for_a_claim now says {code} at {rate}")
    print(f"as recorded:  asked {old.amount_claimed}  "
          f"allowed {old.amount_approved}  patient {old.patient_liable}")
    # THE SAME ARITHMETIC `record_by_hand` DOES, not a simpler one. The
    # allowance is in the claim's money and the sale is in the shop's, so it
    # comes back across the rate before it is taken off the bill - otherwise
    # a ZiG allowance against a US dollar sale reads as a vast overpayment
    # and this preview refuses a correction that is right.
    theirs = (allowed if rate == 1.0
              else currency.to_base(allowed, code, rate))
    would = round(min(max(whole - theirs, 0.0), whole), 2)
    print(f"to record:    allowed {allowed:.2f} {code}"
          + (f" (= {theirs:.2f} {currency.base_code()})" if rate != 1.0 else "")
          + f" -> patient pays {would:.2f} {currency.base_code()}")
    if would <= 0:
        sys.exit("\nThat would leave the patient owing nothing, which is the "
                 "fault being fixed. Refusing.")

    lines = [i for i in sale.items]
    if len(lines) != 1:
        print(f"\nNOTE: this sale has {len(lines)} line(s); the allowance is "
              f"being put on the first.")
    product_id = lines[0].product_id

    if not write:
        print("\nNothing written. Pass --write to do it.")
        return 0

    # OUR RECORD ONLY. A manual claim was never sent, so there is no funder
    # to tell and nothing of theirs to take back - their record of 770 ZWG
    # allowed is correct and stays correct.
    old.status = "reversed"
    from datetime import datetime
    old.reversed_at = datetime.utcnow()
    old.reversal_reason = (
        "Re-recorded: the funder's allowance was typed in the fund's money "
        "and read as the shop's, which left the patient owing nothing.")[:200]
    claim_trail.record(
        db, old.id, "corrected_here", source="us",
        currency=old.currency_code, amount=old.amount_approved,
        said=("Withdrawn in this system only. The funder was never sent this "
              "claim and their record of it is unchanged. Re-recorded with "
              "the allowance expressed in the money the claim is held in."))

    fresh = claims_engine.record_by_hand(
        db, sale, patient,
        paid_by_line={str(product_id): allowed},
        paid_currency=code,
        funder_reference="",
        reason=f"Corrects {old.claim_number}: the funder's figure was read "
               f"in the wrong money.",
        by="RX5000 correction")
    db.commit()
    db.refresh(fresh)
    print(f"\nreversed {old.claim_number}")
    print(f"recorded {fresh.claim_number}: asked {fresh.amount_claimed} "
          f"allowed {fresh.amount_approved} patient {fresh.patient_liable} "
          f"({fresh.status})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
