"""A payment that settles the sale is not a loan, and is not asked to be one.

WHAT WENT WRONG

A patient owed $375.00. The cashier opened "Take part of it" because the
money was arriving in two pieces — $200 in notes and $175 on EcoCash — and
the dialog itself said, in green, "That settles it in full. Nothing will be
owed." Pressing the button raised a password prompt headed "Let a patient owe
the balance".

Nothing was being owed. The till marks every payment made through that dialog
`part_payment: true`, because that is the screen the cashier is standing on,
and the server read the flag as a declaration that a debt was being created
rather than as permission to create one if the arithmetic came up short. A
pharmacist was being asked to authorise a loan nobody was making, against a
sentence on the same screen saying so.

AND THE OTHER HALF, WHICH COST MONEY

The till worked out what a patient owed from the claim alone and never
subtracted what they had already handed over, while the server always did.
The awaiting-payment list carries part-paid sales on purpose — a shortfall
settled in two goes is an ordinary afternoon — so a patient who paid $200 of
$375 on Tuesday was shown as owing $375 on Thursday, the dialog opened
pre-filled with $375, and the server, working out that only $175 was due,
handed back $200 in change. The first payment walked out of the drawer and no
screen said anything was wrong.

Both are one question asked twice and answered differently, so this checks
that the two answers now come from one subtraction.
"""
from __future__ import annotations

import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# A scratch database, named before the app is imported, because this commits.
_SCRATCH = ROOT / "qa" / "__pycache__" / "settles-guard.db"
_SCRATCH.parent.mkdir(parents=True, exist_ok=True)
_SCRATCH.unlink(missing_ok=True)
os.environ["DATABASE_URL"] = f"sqlite:///{_SCRATCH.as_posix()}"

sys.path.insert(0, str(ROOT / "backend"))

from app import schemas, tenancy                               # noqa: E402
from app.database import Base, engine, job_session             # noqa: E402
from app.models import (Branch, Patient, Pharmacy, Sale,      # noqa: E402
                        SaleTender, User)
from app.routers import pos_router                             # noqa: E402
from app.services import till                                  # noqa: E402

passed = failed = 0


def check(said: str, ok: bool, why: str = "") -> bool:
    global passed, failed
    if ok:
        passed += 1
        print(f"  ok   {said}")
    else:
        failed += 1
        print(f"  X    {said}")
        if why:
            print(f"       {why}")
    return ok


Base.metadata.create_all(bind=engine)
db = job_session()

shop = Pharmacy(name="Guard Pharmacy")
db.add(shop)
db.flush()
branch = Branch(pharmacy_id=shop.id, name="Main", code="GRD-M")
db.add(branch)
db.flush()
cashier = User(pharmacy_id=shop.id, branch_id=branch.id, username="guard_till",
               full_name="L. Dube", role="cashier", password_hash="x")
db.add(cashier)
patient = Patient(pharmacy_id=shop.id,
                  first_name="Sonia", last_name="Dumba")
db.add(patient)
db.flush()
db.commit()
# Standing inside this pharmacy, as every request does. Without it the tenant
# filter has nothing to answer with and a row written here is invisible to the
# very queries under test.
tenancy.set_current_pharmacy(shop.id)


def a_sale(total: float, *, paid: float = 0.0) -> Sale:
    """A sale on the counter, optionally already partly collected.

    No claim on it: what a funder's share is worth is `till.scheme_share`,
    which has its own guards, and the two subtractions this file is about —
    what is still to collect, and whether that leaves a debt — are the same
    arithmetic with or without one.
    """
    sale = Sale(pharmacy_id=shop.id, branch_id=branch.id, patient_id=patient.id,
                sale_number=f"INV{datetime.now(timezone.utc).timestamp():.6f}",
                subtotal=total, vat_amount=0.0, total=total, status="pending",
                payment_method="", created_at=datetime.utcnow())
    db.add(sale)
    db.flush()
    if paid:
        db.add(SaleTender(pharmacy_id=shop.id, sale_id=sale.id,
                          method="cash", currency_code="USD",
                          amount=paid, rate_used=1.0, amount_in_base=paid,
                          is_change=False, reference="earlier"))
    db.commit()
    db.refresh(sale)
    return sale


def pay(**kw) -> schemas.PayRequest:
    return schemas.PayRequest(**kw)


# ======================================================================
print("\nA PAYMENT THAT CLOSES THE SALE IS NOT A DEBT")

whole = a_sale(375.00)
settles = pay(payment_method="split", part_payment=True, tenders=[
    schemas.TenderIn(method="cash", currency_code="USD", amount=200.0),
    schemas.TenderIn(method="mobile_money", currency_code="USD", amount=175.0),
])
check("two tenders that come to exactly what is owed leave no balance",
      not pos_router._would_leave_a_balance(db, whole, settles),
      "$200 and $175 against $375 is a settled sale, and the dialog says so "
      "in green before the button is pressed")

short = pay(payment_method="split", part_payment=True, tenders=[
    schemas.TenderIn(method="cash", currency_code="USD", amount=200.0),
])
check("and taking two hundred of it does",
      pos_router._would_leave_a_balance(db, whole, short),
      "the authorisation exists for exactly this case and must still fire")

over = pay(payment_method="split", part_payment=True, tenders=[
    schemas.TenderIn(method="cash", currency_code="USD", amount=400.0),
])
check("handing over more than is owed is not a debt either",
      not pos_router._would_leave_a_balance(db, whole, over),
      "it is change, and the till works that out on its own")

cash_exact = pay(payment_method="cash", part_payment=True, amount_tendered=375.0)
check("the same question asked as one cash figure answers the same way",
      not pos_router._would_leave_a_balance(db, whole, cash_exact),
      "one intention, two settlement paths: a split and a single amount "
      "cannot disagree about whether a debt is being created")
cash_short = pay(payment_method="cash", part_payment=True, amount_tendered=20.0)
check("and twenty of three hundred and seventy five still needs a pharmacist",
      pos_router._would_leave_a_balance(db, whole, cash_short))

card = pay(payment_method="card", part_payment=True)
check("a card payment with no figure on it settles the lot, by definition",
      not pos_router._would_leave_a_balance(db, whole, card),
      "the single-tender path settles whatever is due, so there is nothing "
      "to go short by and nothing to authorise")

# ---- the endpoint, not only the helper -------------------------------
source = (ROOT / "backend" / "app" / "routers" / "pos_router.py").read_text(
    encoding="utf-8")
check("and the endpoint asks the arithmetic rather than the flag",
      re.search(r'if getattr\(body, "part_payment", False\)\s*'
                r'and _would_leave_a_balance\(db, sale, body\):', source)
      is not None,
      "reading the flag alone is what asked a pharmacist to sign for a loan "
      "nobody was making")


# ======================================================================
print("\nAND WHAT HAS ALREADY BEEN PAID COMES OFF, ON BOTH SIDES OF THE WIRE")

part_paid = a_sale(375.00, paid=200.0)
check("the server asks for the balance and not the invoice",
      abs(till.owed_on(part_paid, 200.0) - 175.0) < 0.005,
      f"owed_on says {till.owed_on(part_paid, 200.0)}")
check("and a hundred and seventy five settles it",
      not pos_router._would_leave_a_balance(
          db, part_paid,
          pay(payment_method="cash", part_payment=True, amount_tendered=175.0)),
      "asking for the whole $375 again is asking the patient to pay twice")

# The till's own copy of the same subtraction.
how_paid = (ROOT / "frontend" / "src" / "howPaid.ts").read_text(encoding="utf-8")
check("the till subtracts it too, from the tenders the server sums",
      "collectedOn(sale)" in how_paid
      and re.search(r"export function collectedOn", how_paid) is not None,
      "`patientOwesOn` answered with the gross on a part-paid sale, so the "
      "Take dialog opened pre-filled with the whole invoice and the server "
      "handed the difference back as change")
check("and it is net of change, which is a tender with the sign reversed",
      re.search(r"collectedOn[\s\S]{0,400}?amount_in_base", how_paid) is not None,
      "summing `amount` rather than `amount_in_base` counts a ZiG tender as "
      "dollars and change as money taken")

pos = (ROOT / "frontend" / "src" / "pages" / "POS.tsx").read_text(encoding="utf-8")
check("the awaiting-payment row says what was already handed over",
      "already paid" in pos,
      "a figure smaller than the invoice, with nothing saying why, is the "
      "same trap one step along")
check("and the scheme's share is worked out on its own rather than as "
      "'the sale less what the patient owes'",
      re.search(r"function schemeShare\(sale: Sale\)", pos) is not None
      and "aidCovers={schemeShare(" in pos,
      "on a part-paid sale that difference is the funder's share PLUS "
      "Tuesday's two hundred dollars, labelled 'on the scheme'")


# ======================================================================
print("\nAND THE ROW IS THE BUTTON")

check("a waiting sale opens the money dialog from anywhere on its row",
      "onClick={(e) => { if (!cameFromAControl(e.target)) openTake(s); }}" in pos,
      "four buttons at the right-hand end, and the rest of the row — most of "
      "the target — did nothing")
check("and the links, the tick and the four buttons still do their own job",
      re.search(r'cameFromAControl[\s\S]{0,900}?closest\("a, button, input, '
                r'select, textarea, label"\)', pos) is not None,
      "`[role=button]` in that list matches the ROW, so every click found "
      "the row itself and stood aside from itself")
check("it is reachable by keyboard as well as by mouse",
      'tabIndex={takeable(s) ? 0 : undefined}' in pos
      and 'e.key !== "Enter"' in pos,
      "a counter screen used all day by somebody with one hand on a scanner")
check("and a row with nothing to take on it is not a button",
      re.search(r"function takeable\(sale: Sale\): boolean \{\s*\n\s*return "
                r"!settlingNow\.has\(sale\.id\) && !outWith\[String\(sale\.id\)\];",
                pos) is not None,
      "a sale being settled, or one a driver is out with, already says so in "
      "words where the buttons would be")

# ======================================================================
print()
db.close()
engine.dispose()                    # Windows will not unlink an open file.
_SCRATCH.unlink(missing_ok=True)

print(f"  {passed} passed, {failed} failed\n")
if failed:
    print("  A password prompt that contradicts the sentence above it teaches "
          "a counter that the software does not mean what it says, and the "
          "habit that fixes is asking somebody else for their password.")
    raise SystemExit(1)
print("  the dialog, the till and the server agree about what is owed, and "
      "a pharmacist is asked to authorise a debt only when one is being made")
