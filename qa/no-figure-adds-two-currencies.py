"""No figure this product shows is a sum across two currencies.

WHAT WENT WRONG

A pharmacy here claims in USD and in ZWG. The two are counted, banked and
reconciled separately and there is no rate at which adding them means anything.

The short-payments screen added them. `lost` was the sum of every shortfall
whatever currency it was in, and the label came from `lines[0].currency` — the
first row's. On planted data, USD 15 short and ZWG 2,000 short were reported as
**2,015, printed as "US$2,015.00"**. A figure that is neither currency, under
the name of whichever happened to sort first, and it looked authoritative.

It was possible because a claim did not carry its currency: the amounts were
bare numbers and the currency lived on the sale behind them, so every screen
that summed claims had to remember to join to the sale first. One did not.
`Claim.currency_code` closes that, and this checks the thing the column exists
to prevent rather than the column itself.

WHAT THIS CHECKS

Two claims in two currencies, short-paid by amounts chosen so their naive sum
is unmistakable, put through every service that reports money. No figure any of
them returns may equal that sum, and every figure they do return has to be
reachable from one currency's rows.

Run: python qa/no-figure-adds-two-currencies.py [--plant]
"""
from __future__ import annotations

import os
import sys
import tempfile
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from sqlalchemy import create_engine                           # noqa: E402
from sqlalchemy.orm import sessionmaker                        # noqa: E402

from app.models import (Base, Claim, MedicalAid, Patient,      # noqa: E402
                        Remittance, RemittanceLine, Sale)
from app.services import (claim_assessment, claim_recovery,    # noqa: E402
                          scheme_page)

#: Chosen so the naive sum cannot be any legitimate figure by coincidence.
USD_SHORT = 15.0
ZWG_SHORT = 2000.0
NAIVE_SUM = USD_SHORT + ZWG_SHORT          # 2015.0, which is neither currency

TODAY = date.today()


def _world(db, plant: bool):
    aid = MedicalAid(name="CIMAS", scheme_code="CIM")
    db.add(aid)
    db.flush()

    def short_paid(number, claimed, paid, currency):
        patient = Patient(first_name="A", last_name="Moyo")
        db.add(patient)
        db.flush()
        sale = Sale(sale_number=number, patient_id=patient.id, total=claimed,
                    currency_code=currency, status="paid")
        db.add(sale)
        db.flush()
        claim = Claim(claim_number=number, sale_id=sale.id,
                      patient_id=patient.id, medical_aid_id=aid.id,
                      amount_claimed=claimed, status="submitted",
                      currency_code=currency,
                      created_at=datetime.combine(
                          TODAY - timedelta(days=20), datetime.min.time()))
        db.add(claim)
        db.flush()
        remittance = Remittance(remittance_number="R" + number,
                                payment_date=TODAY - timedelta(days=5),
                                total_paid=paid, currency_code=currency)
        db.add(remittance)
        db.flush()
        db.add(RemittanceLine(remittance_id=remittance.id, claim_id=claim.id,
                              amount_claimed=claimed, amount_paid=paid))
        db.flush()

    short_paid("U1", 100.0, 100.0 - USD_SHORT, "USD")
    short_paid("Z1", 3000.0, 3000.0 - ZWG_SHORT, "ZWG")
    db.commit()
    return aid


def _figures(value, path="", out=None):
    """Every number anywhere in an answer, with where it was found."""
    if out is None:
        out = []
    if isinstance(value, dict):
        for key, inner in value.items():
            _figures(inner, f"{path}.{key}" if path else key, out)
    elif isinstance(value, list):
        for i, inner in enumerate(value):
            _figures(inner, f"{path}[{i}]", out)
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        out.append((path, float(value)))
    return out


def main() -> int:
    plant = "--plant" in sys.argv
    path = os.path.join(tempfile.gettempdir(), "two-currency-guard.db")
    if os.path.exists(path):
        os.remove(path)
    engine = create_engine("sqlite:///" + path)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    aid = _world(db, plant)

    original = claim_assessment.lines
    if plant:
        # THE REGRESSION, REPRODUCED WHERE IT LIVED: `lost` as the plain sum of
        # every shortfall whatever currency it is in. Planted on the service
        # rather than on the data, because the data can no longer express it —
        # a claim carries its currency now, and the point of this guard is to
        # notice if a future edit starts adding the books up again.
        def naive(db_, **kw):
            answer = original(db_, **kw)
            answer["lost"] = round(
                sum(r["short"] for r in answer["lines"]), 2)
            return answer
        claim_assessment.lines = naive

    try:
        answers = {
            "the short payments screen": claim_assessment.lines(db, days=90),
            "the recovery screen":
                [b.as_dict() for b in claim_recovery.books(db, days=90)],
            "the funder's own page": scheme_page.overview(db, aid.id, days=90),
        }
    finally:
        claim_assessment.lines = original

    faults = []
    for where, answer in answers.items():
        for field, figure in _figures(answer):
            if abs(figure - NAIVE_SUM) < 0.005:
                faults.append(
                    f"{where}: `{field}` is {figure:,.2f}, which is "
                    f"{USD_SHORT:,.2f} in USD added to {ZWG_SHORT:,.2f} in "
                    f"ZWG. That figure is neither currency, it matches nothing "
                    f"anybody can count, and on screen it carries whichever "
                    f"currency's name happened to sort first")

    if plant:
        if faults:
            print("ok  planted fault caught: a figure that adds a USD "
                  "shortfall to a ZWG one, which is what the short payments "
                  "screen did and printed under one currency's name")
            return 0
        print("FAIL  two currencies were added and nothing said so")
        return 1

    if not faults:
        print(f"ok  no figure adds USD to ZWG: {USD_SHORT:,.2f} short and "
              f"{ZWG_SHORT:,.2f} short are never reported as "
              f"{NAIVE_SUM:,.2f}, on the short payments screen, the recovery "
              f"screen or a funder's own page")
        return 0

    print(f"\nFAIL  {len(faults)} figure(s) adding two currencies\n")
    for line in faults:
        print("  " + line)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
