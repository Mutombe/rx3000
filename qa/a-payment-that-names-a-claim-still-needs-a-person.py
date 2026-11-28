"""A funder quoted our own claim number, and it still cannot be knocked off.

WHAT THIS IS ABOUT

`claim_matching` answers "which claim is this payment for". This is the
question underneath it: the payment has ALREADY been identified - the advice
quotes our claim number - and one other fact on the line contradicts the
claim. There are exactly three of those facts and each wants a different
person:

    the scheme       money from a funder nobody expected
    the currency     settled in a currency we did not claim in
    the membership   the right reference against the wrong member

Three things are checked here, and the third is the one with money in it.

ONE: A LINE IS SORTED INTO EXACTLY ONE QUEUE.

The three queues come from one pass on purpose. Run three passes and two of
them will one day disagree about the same row - and then one person clears a
queue while quietly emptying somebody else's. A line that disagrees TWICE is
reported under the stronger concern and under no other, so the three counts
add up to the number of lines.

TWO: THE RATE DIVIDES.

`currency.current_rate` is "units of this currency that buy one unit of the
base". So ZWG at 35 means 35 ZWG to the dollar, and a payment of ZWG 665 is
USD 19. The first draft of this screen multiplied, which turns a nineteen
dollar recovery into twenty-three thousand - a number large enough to settle
the claim, every claim behind it, and read as a credit. It would not have
looked wrong on a screen; it would have looked like a good month.

THREE: A DECISION TAKEN IS NOT ASKED AGAIN.

A line somebody has set aside leaves the queue. A queue that re-offers
yesterday's decision is a queue people stop reading, and then it stops being
cleared at all.

Run: python qa/a-payment-that-names-a-claim-still-needs-a-person.py [--plant]
"""
from __future__ import annotations

import os
import sys
import tempfile
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "backend"))
# A GUARD GETS ITS OWN DATABASE, AND A FILE ONE. Set before the app is
# imported, because `database.py` builds its engine at import time - and
# a file rather than ":memory:", whose SingletonThreadPool rejects the
# pool arguments that module passes.
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(
    tempfile.gettempdir(), "claim-recon-guard-app.db")

from sqlalchemy import create_engine                            # noqa: E402
from sqlalchemy.orm import sessionmaker                         # noqa: E402

from app.models import (Base, Claim, ExchangeRate, MedicalAid,  # noqa: E402
                        Patient, Remittance, RemittanceLine, Sale)
from app.services import claim_recon                            # noqa: E402

TODAY = date.today()
DAY = TODAY - timedelta(days=10)

#: The rate the world below is built on: 35 ZWG to one US dollar. Chosen
#: because it is the right order of magnitude for Zimbabwe and because
#: multiplying by it instead of dividing is unmistakable - 665 becomes 23,275
#: rather than 19.
RATE = 35.0


def _world(db):
    """Two schemes, five claims, and an advice line against each."""
    cimas = MedicalAid(name="CIMAS", scheme_code="CIM")
    alliance = MedicalAid(name="First Mutual", scheme_code="FML")
    db.add_all([cimas, alliance])
    db.flush()

    # A RATE ON RECORD. Without one the currency queue reports "no rate" and
    # the conversion check cannot run - which is correct behaviour and a
    # useless test, so the world has one.
    db.add(ExchangeRate(currency_code="ZWG", units_per_base=RATE,
                        effective_from=datetime.combine(
                            DAY - timedelta(days=30), datetime.min.time())))
    db.flush()

    def claim(number, *, member, amount, code="USD", scheme=cimas):
        patient = Patient(first_name="T", last_name="Moyo",
                          medical_aid_number=member)
        db.add(patient)
        db.flush()
        sale = Sale(sale_number=number, patient_id=patient.id, total=amount,
                    currency_code=code, status="paid")
        db.add(sale)
        db.flush()
        row = Claim(claim_number=number, sale_id=sale.id,
                    patient_id=patient.id, medical_aid_id=scheme.id,
                    amount_claimed=amount, currency_code=code,
                    status="submitted",
                    created_at=datetime.combine(DAY, datetime.min.time()))
        db.add(row)
        db.flush()
        return row

    claim("40001", member="2015582351", amount=100.0)
    claim("40002", member="2015582352", amount=19.0)
    claim("40003", member="2015582353", amount=48.0)
    claim("40004", member="2015582354", amount=77.0)
    claim("40005", member="2015582355", amount=55.0)
    db.commit()

    def advice(number, funder, code):
        row = Remittance(remittance_number=number, funder_id=funder,
                         payment_date=TODAY, currency_code=code,
                         source="upload")
        db.add(row)
        db.flush()
        return row

    ours_usd = advice("R-CIM", "CIM", "USD")
    theirs_usd = advice("R-FML", "FML", "USD")
    ours_zwg = advice("R-CIM-ZWG", "CIM", "ZWG")
    # A DIFFERENT FUNDER *AND* A DIFFERENT CURRENCY on one line, to prove a
    # double disagreement is reported once.
    theirs_zwg = advice("R-FML-ZWG", "FML", "ZWG")

    def line(advice_row, reference, *, policy, paid):
        row = RemittanceLine(remittance_id=advice_row.id, line_number=1,
                             claim_reference=reference, policy_number=policy,
                             member_name="T Moyo", service_date=DAY,
                             amount_claimed=paid, amount_paid=paid,
                             status="unmatched")
        db.add(row)
        db.flush()
        return row

    wanted = {}
    # First Mutual paying a CIMAS claim.
    wanted[line(theirs_usd, "40001", policy="2015582351",
                paid=100.0).id] = claim_recon.SCHEME
    # CIMAS paying their own claim, in ZWG, against a USD claim.
    wanted[line(ours_zwg, "40002", policy="2015582352",
                paid=665.0).id] = claim_recon.CURRENCY
    # Right reference, wrong member - and the dependant code must NOT count
    # as wrong, which is the rule the matcher was taught this week.
    wanted[line(ours_usd, "40003", policy="9999999999",
                paid=48.0).id] = claim_recon.MEMBER
    # DISAGREES TWICE. Reported under the scheme and nowhere else.
    wanted[line(theirs_zwg, "40004", policy="2015582354",
                paid=2695.0).id] = claim_recon.SCHEME
    # AGREES ON EVERYTHING. It belongs to the matcher, not to a person, and
    # must appear in no queue at all - a screen that asks somebody to approve
    # what needed no approval is how a queue grows until nobody reads it.
    agrees = line(ours_usd, "40005", policy="2015582355", paid=55.0).id
    # The suffix case: our record carries a dependant code, the advice does
    # not. Not a mismatch, and must not be offered as one.
    suffix_claim = claim("40006", member="4408373254-01", amount=61.0)
    suffix = line(ours_usd, "40006", policy="4408373254", paid=61.0).id

    db.commit()
    return wanted, agrees, suffix


def run(db, wanted, agrees, suffix) -> list[str]:
    faults: list[str] = []
    found = claim_recon.disagreements(db)

    seen: dict[int, list[str]] = {}
    for concern in claim_recon.CONCERNS:
        for row in found[concern]:
            seen.setdefault(row["line_id"], []).append(concern)

    # ---- one line, one queue ---------------------------------------------
    for line_id, concerns in seen.items():
        if len(concerns) > 1:
            faults.append(
                f"line {line_id} is in {len(concerns)} queues at once "
                f"({', '.join(concerns)}). One person clearing it empties "
                f"another's list behind their back, and the three counts stop "
                f"adding up to the number of lines")

    for line_id, expected in wanted.items():
        got = seen.get(line_id, [])
        if got != [expected]:
            faults.append(
                f"line {line_id} should be waiting on the {expected} and is "
                f"{'in ' + ', '.join(got) if got else 'in no queue at all - '
                   'so the money sits unallocated and nobody is asked'}")

    if agrees in seen:
        faults.append(
            f"line {agrees} agrees with its claim on the scheme, the currency "
            f"and the member, and is being offered to a person anyway "
            f"({seen[agrees]}). That is the matcher's job; a queue full of "
            f"decisions nobody needed to take is a queue nobody reads")

    if suffix in seen:
        faults.append(
            f"line {suffix} differs from the claim only by a dependant code, "
            f"and is being reported as a membership mismatch. The code is "
            f"ignored on both sides - a quarter of this book carries one")

    # ---- the rate divides -------------------------------------------------
    money = {r["line_id"]: r for r in found[claim_recon.CURRENCY]}
    row = next((r for r in money.values() if r["claim_number"] == "40002"),
               None)
    if row is None:
        faults.append(
            "the ZWG payment against the USD claim is not in the currency "
            "queue, so the rate cannot be checked at all")
    else:
        if row.get("rate") != RATE:
            faults.append(
                f"the rate offered for that claim's own date is "
                f"{row.get('rate')!r}, not the {RATE} on record")
        # ZWG 665 at 35 to the dollar is USD 19.
        if row.get("comes_to") != 19.0:
            faults.append(
                f"ZWG 665.00 at {RATE} to the dollar comes to USD 19.00. The "
                f"screen offers {row.get('comes_to')!r}. If that figure is "
                f"23,275 the rate is being MULTIPLIED instead of divided, "
                f"which settles this claim, every claim behind it, and reads "
                f"as a credit - it would not look like an error, it would "
                f"look like a good month")

    return faults


def main() -> int:
    plant = "--plant" in sys.argv
    path = os.path.join(tempfile.gettempdir(), "claim-recon-guard.db")
    if os.path.exists(path):
        os.remove(path)
    engine = create_engine("sqlite:///" + path)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()

    wanted, agrees, suffix = _world(db)

    if plant:
        # THE FAULT PUT BACK: the rate multiplies. This is what the first
        # draft of the screen did.
        original = claim_recon.currency_svc.to_base
        claim_recon.currency_svc.to_base = (
            lambda amount, code, rate: round(amount * rate, 2))

    faults = run(db, wanted, agrees, suffix)

    # ---- a decision taken is not asked again ------------------------------
    if not plant:
        line_id = next(iter(wanted))
        claim_recon.set_aside(db, line_id, "not ours", "A Guard")
        again = claim_recon.disagreements(db)
        still = [c for c in claim_recon.CONCERNS
                 if any(r["line_id"] == line_id for r in again[c])]
        if still:
            faults.append(
                f"line {line_id} was set aside and is back in {still}. A "
                f"queue that re-offers yesterday's decision is a queue "
                f"people stop reading")
        # AND IT IS NOT A WRITE-OFF. The money is still money.
        line = db.get(RemittanceLine, line_id)
        if line.claim_id is not None or (line.amount_paid or 0) <= 0:
            faults.append(
                "setting a line aside changed the money on it. It is not a "
                "write-off: the payment stays in the unallocated pool waiting "
                "for the claim it does belong to")

    db.close()

    if plant:
        if faults:
            print("ok  planted fault caught: " + faults[0].split(". ")[0][:90])
            return 0
        print("FAIL  the rate was multiplied instead of divided and nothing "
              "noticed")
        return 1

    if not faults:
        print("ok  every payment that names a claim is in exactly one queue, "
              "the rate divides, and a decision taken is not asked again")
        return 0

    print(f"\nFAIL  {len(faults)} fault(s)\n")
    for fault in faults:
        print("  " + fault)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
