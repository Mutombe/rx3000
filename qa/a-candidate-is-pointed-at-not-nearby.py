"""A claim is offered as a candidate because something points at it.

WHAT WENT WRONG, AND IT MADE THE SCREEN WORTHLESS

The queue reported 3,481 payments waiting and the sweep reported that it could
match none of them. Both were true. Neither was any use, and the reason was
worse than either figure suggested.

A candidate was kept if ANY fact agreed. Three of the facts agree constantly
and identify nothing:

    date    agrees for every claim dispensed within the window, and a pharmacy
            dispenses hundreds of claims a week
    scheme  agrees for every claim belonging to that funder, which is all of
            the claims on that funder's own advice
    amount  agrees for any claim that happens to cost the same, and two scripts
            for the same medicine cost the same

So almost every line acquired five candidates on the strength of nothing. The
diagnosis said 599 of 600 payments were "more than one claim fits", which reads
as a backlog a person could clear, and a person asked to choose between five
claims that have nothing to do with the payment learns to ignore the screen.

A candidate now needs a fact that points at ONE claim: the membership number,
the patient's name, or the funder's reference carrying the claim's number.

AND THE REFERENCE WAS NEVER READ HERE AT ALL. `era._match_line` has used it
since the fallbacks went in; the review queue did not — so a line the importer
could have matched by itself showed a person no candidate whatsoever.

WHAT THIS CHECKS

That real evidence still finds the claim, with the reference quoted whole and
quoted inside something else, by member number, and by surname; and that
nearness finds nothing. The decoy is the point: same funder, same week, same
amount, and no business being on screen.

Run: python qa/a-candidate-is-pointed-at-not-nearby.py [--plant]
"""
from __future__ import annotations

import os
import sys
import tempfile
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from sqlalchemy import create_engine                            # noqa: E402
from sqlalchemy.orm import sessionmaker                         # noqa: E402

from app.models import (Base, Claim, MedicalAid, Patient,       # noqa: E402
                        Remittance, RemittanceLine, Sale)
from app.services import claim_matching                         # noqa: E402

TODAY = date.today()


def _world(db):
    aid = MedicalAid(name="CIMAS", scheme_code="CIM")
    db.add(aid)
    db.flush()

    def claim(number, member, surname, amount, days_ago):
        patient = Patient(first_name="A", last_name=surname,
                          medical_aid_number=member)
        db.add(patient)
        db.flush()
        sale = Sale(sale_number=number, patient_id=patient.id, total=amount,
                    currency_code="USD", status="paid")
        db.add(sale)
        db.flush()
        db.add(Claim(claim_number=number, sale_id=sale.id,
                     patient_id=patient.id, medical_aid_id=aid.id,
                     amount_claimed=amount, status="submitted",
                     created_at=datetime.combine(
                         TODAY - timedelta(days=days_ago),
                         datetime.min.time())))
        db.flush()

    claim("25459", "16303830", "Mugayi", 75.0, 20)
    claim("38291", "14525267", "Kanyekanye", 15.02, 18)
    # THE DECOY. Same funder, same week, same money, and nothing to do with
    # any of these payments. Under the old rule it was a candidate for all of
    # them, three times over, on date and scheme and amount.
    claim("99999", "00000000", "Decoy", 75.0, 19)
    db.commit()

    remittance = Remittance(remittance_number="R1", funder_id="CIM",
                            payment_date=TODAY - timedelta(days=2),
                            currency_code="USD")
    db.add(remittance)
    db.flush()

    def line(reference, policy, named, amount, days_ago):
        row = RemittanceLine(
            remittance_id=remittance.id, claim_reference=reference,
            policy_number=policy, member_name=named,
            amount_claimed=amount, amount_paid=amount,
            service_date=TODAY - timedelta(days=days_ago))
        db.add(row)
        db.flush()
        return row

    return {
        # label: (line, the claim it must find, or None for "nothing")
        "their reference wraps ours":
            (line("25459-mugayi", "", "", 75.0, 20), "25459"),
        "the reference is ours exactly":
            (line("25459", "", "", 75.0, 20), "25459"),
        "the member number is given":
            (line("", "14525267", "", 15.02, 18), "38291"),
        "the surname is given":
            (line("", "", "MUGAYI S", 75.0, 20), "25459"),
        "nothing identifies anything":
            (line("", "", "", 75.0, 19), None),
        "a reference we never issued":
            (line("SIM-9888481", "", "", 75.0, 19), None),
    }


def main() -> int:
    plant = "--plant" in sys.argv
    path = os.path.join(tempfile.gettempdir(), "candidate-guard.db")
    if os.path.exists(path):
        os.remove(path)
    engine = create_engine("sqlite:///" + path)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()

    cases = _world(db)

    original = claim_matching.IDENTIFYING
    if plant:
        # THE FAULT: treating nearness as identification, which is what made
        # every line look like a decision somebody could take.
        claim_matching.IDENTIFYING = claim_matching.IDENTIFYING | {
            "date", "scheme", "amount"}

    faults: list[str] = []
    try:
        for label, (line, wanted) in cases.items():
            found = claim_matching.candidates_for(db, line)
            numbers = [c.claim.claim_number for c in found]

            if wanted is None:
                if found:
                    faults.append(
                        f"{label}: offered {len(found)} candidate(s) "
                        f"({', '.join(numbers)}) when nothing points at any "
                        f"claim. Agreeing on the date and the funder is "
                        f"evidence that the pharmacy was open, not that this "
                        f"payment settles that claim — and a person asked to "
                        f"choose between claims unrelated to the payment "
                        f"learns to ignore the screen")
                continue

            if wanted not in numbers:
                faults.append(
                    f"{label}: claim {wanted} was not offered at all "
                    f"(got {', '.join(numbers) or 'nothing'}). Real evidence "
                    f"has to find the claim, or the queue is a list of "
                    f"payments nobody can act on")
            elif len(found) > 1:
                faults.append(
                    f"{label}: {len(found)} candidates offered "
                    f"({', '.join(numbers)}) where one fact points at "
                    f"{wanted} alone. The others are near, not pointed at")
    finally:
        claim_matching.IDENTIFYING = original

    if plant:
        if faults:
            print("ok  planted fault caught: nearness treated as "
                  "identification, which is what put five unrelated claims in "
                  "front of every payment")
            return 0
        print("FAIL  a candidate offered on nearness alone went unreported")
        return 1

    if not faults:
        print("ok  a candidate is offered because something points at it: the "
              "reference whole or buried, the member number, the surname — and "
              "nearness in date, funder and amount offers nothing")
        return 0

    print(f"\nFAIL  {len(faults)} matching fault(s)\n")
    for line in faults:
        print("  " + line)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
