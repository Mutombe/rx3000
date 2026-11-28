"""A payment finds its claim whichever side wrote the dependant code.

WHAT WAS WRONG

`era._match_line` compared the advice's member number to ours with the spaces
taken out and nothing else. A membership number very often carries a dependant
code glued to the end of it - "2015582351-04" is beneficiary 04 on membership
2015582351 - and WHICH SIDE WRITES IT IS NOT AGREED. The funder's advice
quotes the bare membership; our record holds the card as the counter typed it,
suffix and all. Or the reverse.

958 of the 3,950 membership numbers in this book end in a dependant code, so
roughly a quarter of it could never match on the member at all. The payment
then fell through to the weaker rungs - surname and a nearby date - or to
nobody, and the claim went on reading as unpaid while the money sat in the
bank.

`split_membership` has existed in `nexus_member` since the funder lookup was
built, for exactly this reason, and the matcher never called it. CareXpress's
own reconciliation tool states the same rule on its NH263 page: "A member
number's dependent suffix ('-01', '-02', ...) is ignored on both sides."

IT IS A WIDENING, AND A WIDENING IS DANGEROUS

Two dependants on one membership, dispensed on one day, now collapse to the
same stem. That is why this guard checks BOTH halves: that the stem finds the
claim where one claim fits, AND that it refuses to choose where two do. A
rung that guesses between two beneficiaries marks the wrong person's claim
settled, and the money comes off the wrong patient's balance.

WHAT THIS CHECKS

  * the advice quotes the bare number, we hold the suffix     -> matched
  * the advice quotes the suffix, we hold the bare number     -> matched
  * both sides carry the same suffix                          -> matched
  * a slash instead of a hyphen                               -> matched
  * two dependants on one membership on one day               -> REFUSED
  * a genuinely different membership sharing the opening      -> REFUSED
    digits ("2015582351" vs "20155823519")

Run: python qa/a-dependant-code-is-not-part-of-the-membership.py [--plant]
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
from app.services import era                                    # noqa: E402

TODAY = date.today()
DAY = TODAY - timedelta(days=10)

#: The two rungs of `_match_line` that answer on the membership number. Named
#: here rather than matched by prefix, because `amount_and_member` does not
#: start with "member" and a prefix test quietly accepted the surname rung.
MEMBER_RUNGS = ("amount_and_member", "member_and_near_date")


def _world(db):
    aid = MedicalAid(name="CIMAS", scheme_code="CIM")
    db.add(aid)
    db.flush()

    def claim(number, member, surname, amount, when=DAY):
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
                     created_at=datetime.combine(when,
                                                 datetime.min.time())))
        db.flush()

    # We hold the suffix; the advice will quote the bare number.
    claim("30001", "2015582351-04", "Chiwara", 41.00)
    # We hold the bare number; the advice will quote a suffix.
    claim("30002", "16303830", "Mugayi", 52.00)
    # Both sides carry one, written with a slash on theirs.
    claim("30003", "30402330N-01", "Sibanda", 63.00)

    # TWO BENEFICIARIES, ONE MEMBERSHIP, ONE DAY. The case the widening
    # creates, and the one it must refuse rather than guess.
    claim("30004", "4408373254-01", "Ndlovu", 74.00)
    claim("30005", "4408373254-02", "Ndlovu", 74.00)

    # A DIFFERENT MEMBERSHIP that merely begins with the same digits. The SQL
    # narrows with LIKE, so this one reaches Python and has to be thrown out
    # there - a prefix is not a membership. If it is NOT thrown out, two
    # claims fit, the rung declines, and the payment silently goes unmatched:
    # a widening that is too wide fails by finding nothing, which looks
    # exactly like a widening that was never applied.
    claim("30006", "20155823519", "Longer", 85.00)

    db.commit()

    remittance = Remittance(remittance_number="R1", funder_id="CIM",
                            payment_date=TODAY, currency_code="USD")
    db.add(remittance)
    db.flush()

    def line(policy, amount, named=""):
        # No reference and no usable surname, so the ONLY rung that can
        # answer is the member one. A guard that left the surname in would
        # pass on the surname rung and prove nothing about the suffix.
        return {"claim_reference": "", "policy_number": policy,
                "member_name": named, "service_date": DAY,
                "amount_claimed": amount, "amount_paid": amount}

    return {
        "they quote the bare number, we hold the suffix":
            (line("2015582351", 41.00), "30001"),
        "they quote a suffix, we hold the bare number":
            (line("16303830-00", 52.00), "30002"),
        "both sides carry one, theirs with a slash":
            (line("30402330N/01", 63.00), "30003"),
        "two beneficiaries on one membership, one day":
            (line("4408373254", 74.00), None),
        # No amount either side can agree on, so only the member-and-date
        # rung can answer - which is the one with no amount to protect it
        # from the longer number.
        "a longer number sharing the opening digits is not the same number":
            (line("2015582351", 99.00), "30001"),
    }


def main() -> int:
    plant = "--plant" in sys.argv
    path = os.path.join(tempfile.gettempdir(), "dependant-code-guard.db")
    if os.path.exists(path):
        os.remove(path)
    engine = create_engine("sqlite:///" + path)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()

    cases = _world(db)

    original = era.membership_stem
    if plant:
        # THE FAULT PUT BACK: compare the number as written. This is exactly
        # what the matcher did before, so every suffix case below must fail.
        era.membership_stem = lambda number: "".join(
            (number or "").split()).lower()

    faults: list[str] = []
    try:
        for label, (line, wanted) in cases.items():
            claim, rule, _txn = era._match_line(db, line)
            got = claim.claim_number if claim else None

            if wanted is None:
                if got is not None:
                    faults.append(
                        f"{label}: matched claim {got} on rule {rule!r} when "
                        f"more than one membership could fit, or none could. "
                        f"Choosing here marks the wrong beneficiary's claim "
                        f"settled and the money comes off the wrong "
                        f"patient's balance")
                continue

            if got is None:
                faults.append(
                    f"{label}: found no claim at all. The dependant code is "
                    f"not part of the membership, and {len(cases)} cases "
                    f"like this are a quarter of the book - the payment is "
                    f"in the bank and the claim still reads unpaid")
            elif got != wanted:
                faults.append(
                    f"{label}: matched {got} rather than {wanted} "
                    f"(rule {rule!r})")
            elif rule not in MEMBER_RUNGS:
                faults.append(
                    f"{label}: found {got}, but on rule {rule!r} rather than "
                    f"the member rung. Something weaker answered and the "
                    f"membership comparison is still broken")
    finally:
        era.membership_stem = original

    if plant:
        if faults:
            print("ok  planted fault caught: the member number compared as "
                  "written, which is how a quarter of this book stopped "
                  "matching on the member at all")
            return 0
        print("FAIL  comparing the member number as written went unreported")
        return 1

    if not faults:
        print("ok  a dependant code is ignored on both sides, and two "
              "beneficiaries on one membership are still refused rather "
              "than guessed between")
        return 0

    print(f"\nFAIL  {len(faults)} membership-matching fault(s)\n")
    for line in faults:
        print("  " + line)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
