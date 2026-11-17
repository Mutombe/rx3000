"""Rounding what the counter asks for moves nothing else at all.

WHY THIS GUARD EXISTS

A scheme settles a shortfall to the cent and there are no coins in
circulation where this runs, so the figure that goes to the till is rounded by
the dispensing pharmacist: 7.37 becomes 7.40 or 7.00. That is a tiny feature
with four ways to be quietly catastrophic, and every one of them produces a
screen that looks completely normal.

  IT COULD MOVE THE CLAIM. If rounding reduced `amount_claimed` or
  `amount_approved`, the pharmacy would be billing a funder less than it is
  owed, a few cents at a time, on every scheme script. Nothing would ever
  fail; the remittance would simply be smaller than the claim ought to have
  been and nobody could say why.

  IT COULD MOVE THE INVOICE. `total`, `subtotal` and `vat_amount` are a tax
  document. A rounding that nudged them would file a VAT return against
  figures that do not match the lines, which is the one error in this product
  that has a statutory consequence.

  IT COULD REACH THE TILL THROUGH ONE DOOR AND NOT THE OTHER. The
  awaiting-payment list, the till's prompt and the settlement all ask
  `till.owed_on` what is owed. A rounding known to one of them and not the
  rest leaves a bag three cents short for ever: the patient paid and walked
  out, and the sale sits on a list as part paid.

  IT COULD UNBALANCE THE LEDGER. The money that came in no longer equals the
  invoice, so unless the difference has its own line the entry does not
  balance - and `ledger.post` refuses an unbalanced entry, so the SALE SILENTLY
  DOES NOT POST. Posting is deliberately non-fatal, so the only symptom is a
  trial balance that drifts and an unposted queue nobody is watching.

And the fence itself: an unbounded "adjust the price" box is a discount with
no ceiling and no second person. `till.rounding_limit` is what makes this a
rounding rather than a giveaway, so the bound is checked here too, from both
sides.

Run it from the repository root:

    python -E qa/a-rounding-never-moves-a-claim.py
    python -E qa/a-rounding-never-moves-a-claim.py --plant
"""

from __future__ import annotations

import io
import os
import pathlib
import subprocess
import sys
from datetime import datetime

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent

# A scratch database, set BEFORE the app is imported, so this can never reach
# a real one - see `a-guard-gets-its-own-database`.
SCRATCH = pathlib.Path(os.environ.get("SCRATCH", ".")) / "rounding-guard.sqlite"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///%s" % SCRATCH.as_posix()

sys.path.insert(0, str(ROOT / "backend"))

from app.database import Base, engine, SessionLocal          # noqa: E402
from app import branch_scope, models, tenancy                # noqa: E402
from app.services import ledger, posting, rounding, till     # noqa: E402

ROUNDING = str(ROOT / "backend" / "app" / "services" / "rounding.py")
TILL = str(ROOT / "backend" / "app" / "services" / "till.py")
POSTING = str(ROOT / "backend" / "app" / "services" / "posting.py")

AT = datetime(2026, 11, 17, 10, 0, 0)


def session():
    """Shaped like the session a request gets, tenant stamp and all."""
    db = SessionLocal()
    tenancy.stamp(db)
    branch_scope.stamp(db)
    return db


def build() -> tuple[int, int]:
    """A scheme sale that left the patient 7.37, which is the whole point.

    Priced so the figure has cents on it: 44.22 inclusive, of which a funder
    took 36.85, leaving 7.37 - a figure no drawer in the country can make.
    """
    Base.metadata.create_all(engine)
    with tenancy.unscoped(), branch_scope.every_branch():
        db = session()
        shop = models.Pharmacy(name="Care Xpress")
        db.add(shop)
        db.commit()

        scheme = models.MedicalAid(name="Generation Health", scheme_code="GEN")
        who = models.Patient(first_name="Tendai", last_name="Moyo",
                             pharmacy_id=shop.id)
        product = models.Product(name="Stopayne", cost_price=10.0,
                                 unit_price=44.22, pharmacy_id=shop.id)
        db.add_all([scheme, who, product])
        db.commit()

        sale = models.Sale(sale_number="INV000001", patient_id=who.id,
                           subtotal=38.45, vat_amount=5.77, total=44.22,
                           status="pending", payment_method="cash",
                           created_at=AT, pharmacy_id=shop.id)
        db.add(sale)
        db.commit()
        db.add(models.SaleItem(
            sale_id=sale.id, product_id=product.id, description="Stopayne",
            quantity=1, unit_price=44.22, unit_cost=10.0, vat_rate=0.15,
            line_total=44.22, pharmacy_id=shop.id))
        db.add(models.Claim(
            claim_number="CLM000001", sale_id=sale.id, patient_id=who.id,
            medical_aid_id=scheme.id, status="approved",
            amount_claimed=36.85, amount_approved=36.85,
            patient_liable=7.37, created_at=AT, pharmacy_id=shop.id))
        db.commit()
        ids = (shop.id, sale.id)
        db.close()
        return ids


def sale_of(db, sale_id: int):
    return db.get(models.Sale, sale_id)


def faults() -> list[str]:
    said: list[str] = []
    _shop, sale_id = build()

    # ---- the arithmetic, in cents ---------------------------------------
    #
    # `7.40 / 0.10` is 73.99999999999999 in binary floating point, so a
    # module that floors that quotient reports a figure already on the step as
    # ten cents off it - and then offers to round it down to 7.30.
    for amount, step in ((7.40, 0.10), (7.00, 0.50), (12.00, 1.00),
                         (0.70, 0.10), (3.50, 0.50)):
        if not rounding.is_round(amount, step):
            said.append(
                "%.2f is reported as not a multiple of %.2f, which it is. A "
                "figure the counter can already take must not raise a dialog, "
                "and must never be offered a rounding of its own step."
                % (amount, step))
    for amount, step in ((7.37, 0.10), (7.43, 0.50), (12.01, 1.00)):
        if rounding.is_round(amount, step):
            said.append(
                "%.2f is reported as a multiple of %.2f. A shortfall with "
                "cents on it would then never be offered a rounding at all, "
                "which is the whole feature." % (amount, step))

    # A STEP IS A STEP, WHICHEVER WAY IT IS TAKEN. Rounding down lands at or
    # below the figure and by less than one step; rounding up at or above it
    # and by less than one step. Both are obvious and both are exactly what a
    # float-divided floor breaks: `int(7.40 / 0.10)` is 73, so "round 7.40
    # down to the nearest ten cents" answers 7.30 - a whole step away from a
    # figure that was already on the step, offered to a dispenser as a
    # rounding of three cents.
    #
    # The amounts matter. `int(7.40 / 0.10)` happens to be 74 on this
    # interpreter and 0.70, 0.30, 1.20 and 2.40 are the ones that come out a
    # step low, so a check that only tried round numbers it liked would pass
    # against the very arithmetic it exists to forbid.
    for amount, step in ((7.40, 0.10), (7.37, 0.10), (0.70, 0.10),
                         (0.30, 0.10), (1.20, 0.10), (2.40, 0.10),
                         (12.00, 1.00), (0.05, 0.10), (19.99, 0.50),
                         (3.50, 0.50)):
        low, high = rounding._down(amount, step), rounding._up(amount, step)
        if low > amount + 0.005 or (amount - low) > step - 0.005:
            said.append(
                "Rounding %.2f down to the nearest %.2f answers %.2f, which is "
                "%.2f away. A step down lands below the figure and by less "
                "than one step." % (amount, step, low, amount - low))
        if high < amount - 0.005 or (high - amount) > step - 0.005:
            said.append(
                "Rounding %.2f up to the nearest %.2f answers %.2f, which is "
                "%.2f away. A step up lands above the figure and by less than "
                "one step." % (amount, step, high, high - amount))

    # Nothing offered is further away than the pharmacy allows, in either
    # direction, and nothing offered is negative.
    for cap in (0.10, 0.50, 1.00):
        for amount in (7.37, 0.03, 19.99, 1.00):
            for row in rounding.choices(amount, cap):
                if abs(row["move"]) > cap + 0.005:
                    said.append(
                        "With a limit of %.2f, %.2f is offered as %.2f - a "
                        "move of %.2f. A dialog that offers a figure the "
                        "settlement will refuse is worse than one that offers "
                        "nothing." % (cap, amount, row["figure"], row["move"]))
                if row["figure"] < 0:
                    said.append(
                        "%.2f is offered a rounding to %.2f, which is less "
                        "than nothing." % (amount, row["figure"]))
    if rounding.choices(7.37, 0.0):
        said.append(
            "A pharmacy that has set the limit to zero is still offered "
            "roundings. Zero means the counter asks for the exact figure.")
    near = rounding.nearest(7.37, 1.00)
    if near != 7.40:
        said.append(
            "The obvious rounding of 7.37 comes out as %r rather than 7.40. "
            "The dialog opens on this figure and Enter sends it, so it is the "
            "one most scripts will actually be settled at." % (near,))

    # ---- what a rounding moves, and what it must not --------------------
    db = session()
    with tenancy.unscoped(), branch_scope.every_branch():
        sale = sale_of(db, sale_id)
        was = {f: getattr(sale, f) for f in ("subtotal", "vat_amount", "total")}
        claim_was = {f: getattr(sale.claim, f) for f in
                     ("amount_claimed", "amount_approved", "patient_liable")}
        exact = till.owed_on(sale)
        if abs(exact - 7.37) > 0.005:
            said.append(
                "The till is asked for %.2f on a sale of 44.22 a funder took "
                "36.85 of. It should be 7.37." % exact)

        rounding.apply(db, sale, 7.40, None, cap=1.00)
        db.commit()
        db.refresh(sale)

        for field, before in was.items():
            if abs(float(getattr(sale, field) or 0.0) - float(before or 0.0)) > 0.0001:
                said.append(
                    "Rounding the counter's figure changed the sale's %s, from "
                    "%.2f to %.2f. That is a tax invoice: its lines, its total "
                    "and its VAT are what they are, and the rounding is a fact "
                    "about what came in." % (field, before,
                                             float(getattr(sale, field) or 0.0)))
        for field, before in claim_was.items():
            now = float(getattr(sale.claim, field) or 0.0)
            if abs(now - float(before or 0.0)) > 0.0001:
                said.append(
                    "Rounding the counter's figure changed the claim's %s, "
                    "from %.2f to %.2f. The funder was asked for what it was "
                    "asked for; a rounding that reaches the claim bills a "
                    "medical aid less than it owes, a few cents at a time, on "
                    "every scheme script in the pharmacy."
                    % (field, before, now))

        if abs(till.owed_on(sale) - 7.40) > 0.005:
            said.append(
                "The counter is asked for %.2f after the figure was rounded to "
                "7.40. `till.owed_on` is the one door the awaiting-payment "
                "list, the prompt and the settlement all read; a rounding it "
                "does not know about leaves a bag part paid for ever."
                % till.owed_on(sale))

        # ---- and the ledger still balances ------------------------------
        sale.status = "paid"
        db.commit()
        result = posting.post_sale(db, sale)
        if not result.get("posted"):
            said.append(
                "A rounded sale does not post: %s. The money that came in no "
                "longer equals the invoice, so unless the difference has its "
                "own line the entry cannot balance - and posting is "
                "deliberately non-fatal, so the only symptom is a trial "
                "balance that drifts." % result.get("reason", "no reason given"))
        else:
            entry = posting.already_posted(db, "sale", sale.id)
            lines = {l.account_code: (round(l.debit or 0.0, 2),
                                      round(l.credit or 0.0, 2))
                     for l in entry.lines}
            if "4910" not in lines:
                said.append(
                    "The three cents asked for are nowhere in the journal. "
                    "They are not revenue and not a discount on a price - the "
                    "invoice did not change - so they have their own account, "
                    "and a pharmacy is entitled to read what a year of them "
                    "came to.")
            elif lines["4910"] != (0.0, 0.03):
                said.append(
                    "Rounding UP three cents posts %r to 4910. More money came "
                    "in than the invoice asked for, which is a credit of 0.03 "
                    "and nothing else." % (lines["4910"],))
            if abs(sum(d for d, _ in lines.values())
                   - sum(c for _, c in lines.values())) > 0.005:
                said.append("The journal for a rounded sale does not balance.")

        # ---- the fence ---------------------------------------------------
        try:
            rounding.apply(db, sale, 19.00, None, cap=1.00)
            said.append(
                "19.00 is accepted against a shortfall of 7.37 with a limit of "
                "1.00. An adjustment with no ceiling is a discount nobody "
                "approved wearing a rounding's name.")
        except rounding.TooFar:
            pass
        try:
            rounding.apply(db, sale, -1.00, None, cap=1.00)
            said.append("The counter is asked for less than nothing.")
        except rounding.TooFar:
            pass
        try:
            rounding.apply(db, sale, 7.40, None, cap=0.0)
            said.append(
                "A pharmacy with the limit at zero still rounds. Zero is how "
                "this is switched off, and a setting that does not bind is "
                "worse than no setting.")
        except rounding.TooFar:
            pass

        # Cleared, which is the undo and has to put the exact figure back.
        db.rollback()
        sale = sale_of(db, sale_id)
        rounding.apply(db, sale, None, None, cap=1.00)
        db.commit()
        db.refresh(sale)
        if abs(till.owed_on(sale) - 7.37) > 0.005:
            said.append(
                "Clearing the rounding leaves the counter asking for %.2f "
                "rather than the exact 7.37." % till.owed_on(sale))
    db.close()

    # ---- the account exists in the chart --------------------------------
    if not any(code == "4910" for code, *_ in ledger.CHART):
        said.append(
            "There is no rounding account in the chart, so every rounded sale "
            "posts into whatever `ensure_chart` happens to create or fails to "
            "post at all.")

    return said


def report(said: list[str]) -> int:
    if not said:
        print("ok  a rounding moves what the counter asks for and nothing else")
        return 0
    for one in said:
        print(" -", one)
    return 1


def plant() -> int:
    """Each fault put back, in a fresh process.

    The modules under test are imported at the top of this file, so rewriting
    one here would test the copy already in memory - see
    `a-plant-needs-a-fresh-process`.
    """
    ok = True

    def planted(path: str, pairs, word: str, what: str) -> bool:
        body = io.open(path, encoding="utf-8", newline="").read()
        nl = "\r\n" if "\r\n" in body else "\n"
        broken = body
        for old, new in pairs:
            old, new = old.replace("\n", nl), new.replace("\n", nl)
            if old not in broken:
                print("%-46s COULD NOT PLANT" % what)
                return False
            broken = broken.replace(old, new, 1)
        io.open(path, "w", encoding="utf-8", newline="").write(broken)
        try:
            run = subprocess.run([sys.executable, "-E", os.path.abspath(__file__)],
                                 capture_output=True, text=True, cwd=str(ROOT))
            caught = word in (run.stdout + run.stderr)
        finally:
            io.open(path, "w", encoding="utf-8", newline="").write(body)
        print("%-46s %s" % (what, "seen" if caught else "MISSED"))
        return caught

    # The rounding, known to the list and not to the till.
    ok = planted(TILL, [(
        "    due = round(float(sale.total or 0.0) - scheme_share(sale)\n"
        "                + float(getattr(sale, \"rounding\", 0.0) or 0.0)\n"
        "                - float(collected or 0.0), 2)",
        "    due = round(float(sale.total or 0.0) - scheme_share(sale)\n"
        "                - float(collected or 0.0), 2)")],
        "part paid for ever", "a rounding the till cannot see") and ok

    # The claim, quietly reduced to make the arithmetic close.
    ok = planted(ROUNDING, [(
        "    sale.rounding = move\n"
        "    sale.rounding_by_id = actor.id if actor is not None else None",
        "    sale.rounding = move\n"
        "    if sale.claim is not None:\n"
        "        sale.claim.patient_liable = round(\n"
        "            float(sale.claim.patient_liable or 0.0) + move, 2)\n"
        "    sale.rounding_by_id = actor.id if actor is not None else None")],
        "bills a medical aid less than it owes",
        "a rounding that reaches the claim") and ok

    # The invoice, nudged instead.
    ok = planted(ROUNDING, [(
        "    sale.rounding = move\n"
        "    sale.rounding_by_id = actor.id if actor is not None else None",
        "    sale.rounding = move\n"
        "    sale.total = round(float(sale.total or 0.0) + move, 2)\n"
        "    sale.rounding_by_id = actor.id if actor is not None else None")],
        "That is a tax invoice", "a rounding that moves the total") and ok

    # The fence taken down.
    ok = planted(ROUNDING, [(
        "    if abs(move) > cap + 0.005:",
        "    if False:")],
        "discount nobody approved",
        "an adjustment with no ceiling") and ok

    # The step, floored in floating point.
    ok = planted(ROUNDING, [(
        "    a, s = _cents(amount), _cents(step)\n"
        "    return round((a // s) * s / 100.0, 2) if s else round(amount, 2)",
        "    return round(int(amount / step) * step, 2)")],
        "A step down lands below the figure", "a step floored in floating point") and ok

    # The cents, posted nowhere.
    ok = planted(POSTING, [(
        "    rounded = round(float(getattr(sale, \"rounding\", 0.0) or 0.0), 2)\n"
        "    if rounded:",
        "    rounded = round(float(getattr(sale, \"rounding\", 0.0) or 0.0), 2)\n"
        "    if False:")],
        "does not post", "a rounded sale with no journal line") and ok

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
