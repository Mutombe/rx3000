# -*- coding: utf-8 -*-
"""A settled sale taken on the wrong instrument can be corrected, and only that.

WHAT WAS HAPPENING

INV261100442 at Care Xpress Chinamano, 24 November 2026: PETER KAUNGWA paid
the shortfall on an FBC claim with a CARD, and it was rung up as cash.

    "and the patient paid with a card. she just want to make sure that things
     are interpreted correctly so that she can do cashup"

The cash-up sheet absorbs it on the night - the drawer comes up four dollars
short, the card row is corrected against the terminal slip - and that is a
good record of a DISCREPANCY. It was not a correction of the FACT. The sale
read "Cash (USD)" for ever, the day's takings-by-method was wrong in two
directions at once, and the ledger had the money debited to 1000, the cash
account a bookkeeper reconciles against the bank.

There was no way anywhere in the product to say so.

WHAT THIS GUARD HOLDS

The correction exists, it moves the instrument AND the books, and - the half
that actually matters - it cannot be used to move anything else. A tool that
could change what a sale is worth, wearing a reconciliation's name, would be
impossible to tell apart from a price edit after the fact.

    python -E qa/a-card-sale-rung-up-as-cash-can-be-put-right.py
    python -E qa/a-card-sale-rung-up-as-cash-can-be-put-right.py --plant
"""
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRATCH = pathlib.Path(tempfile.gettempdir()) / "rx-retender.db"
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))

if SCRATCH.exists():
    SCRATCH.unlink()

from app import branch_scope, models, tenancy                   # noqa: E402
from app.database import Base, SessionLocal, engine             # noqa: E402
from app.services import ledger, retender                       # noqa: E402

Base.metadata.create_all(engine)

_NTH = 0


def build(*, tenders):
    """One shop with a chart of accounts, and one settled sale.

    `tenders` is a list of (method, instrument, amount, is_change), so a guard
    about split tenders does not need a second builder.
    """
    global _NTH
    _NTH += 1
    db = SessionLocal()
    # WHAT `get_db` DOES AND A BARE SESSION DOES NOT.
    #
    # `stamp` registers the before-flush listener that puts the current
    # pharmacy on every new row. Without it a session writes perfectly good
    # rows belonging to nobody, which the scoped read then cannot see - the
    # chart of accounts seeded 37 accounts with a null pharmacy and the
    # ledger refused every code in it. Registered per session, so it has to
    # be done on each one this guard opens.
    tenancy.stamp(db)
    branch_scope.stamp(db)
    # The shop itself is the one row that cannot be written with a shop in
    # force, because it is the shop.
    with tenancy.unscoped(), branch_scope.every_branch():
        shop = models.Pharmacy(name=f"Guard Pharmacy {_NTH}")
        db.add(shop)
        db.commit()

    # EVERYTHING ELSE SCOPED, LIKE A REQUEST.
    #
    # `Account` carries TenantMixin - a code is unique within a pharmacy, not
    # across the estate - so a chart seeded inside `unscoped()` is written
    # with no pharmacy on it and is then invisible to the pharmacy that needs
    # it. `ledger.post` refuses an account code it cannot see, which is how
    # this was found.
    tenancy.set_current_pharmacy(shop.id)
    with branch_scope.every_branch():
        ledger.ensure_chart(db)
        sale = models.Sale(
            sale_number=f"INV{_NTH:09d}", pharmacy_id=shop.id,
            status="paid", payment_method=tenders[0][0],
            subtotal=6.96, vat_amount=1.04, total=8.00,
            amount_tendered=sum(t[2] for t in tenders if not t[3]))
        db.add(sale)
        db.flush()
        rows = []
        for method, instrument, amount, is_change in tenders:
            row = models.SaleTender(
                sale_id=sale.id, pharmacy_id=shop.id, method=method,
                instrument=instrument, currency_code="USD", amount=amount,
                rate_used=1.0, amount_in_base=amount, is_change=is_change)
            db.add(row)
            rows.append(row)
        db.commit()
    return db, sale, rows


def refused(db, sale, tender, **kw) -> str:
    """The sentence a refusal gives, or "" when it was allowed."""
    try:
        retender.move_instrument(db, sale=sale, tender=tender, **kw)
        return ""
    except retender.RetenderError as why:
        return str(why)
    except Exception as wrong:                             # noqa: BLE001
        return f"!! {type(wrong).__name__}: {wrong}"


def faults() -> list[str]:
    bad: list[str] = []

    # ---- 1. the correction itself ------------------------------------
    db, sale, rows = build(tenders=[("cash", "cash_usd", 4.00, False)])
    was_total, was_vat = sale.total, sale.vat_amount
    done = retender.move_instrument(
        db, sale=sale, tender=rows[0], method="card", instrument="card_visa",
        why="Taken on the card machine, rung up as cash", actor_id=None)

    if rows[0].method != "card":
        bad.append(f"the payment still says {rows[0].method}, not card")
    if rows[0].instrument != "card_visa":
        bad.append(f"the instrument still says '{rows[0].instrument}'")
    if sale.payment_method != "card":
        bad.append(f"the sale still reads {sale.payment_method}")
    if done["moved"] != 4.00:
        bad.append(f"it says {done['moved']} moved, not 4.00")

    # ---- 2. AND NOTHING ELSE MOVED -----------------------------------
    if (sale.total, sale.vat_amount) != (was_total, was_vat):
        bad.append(f"the invoice changed: total {was_total}->{sale.total}, "
                   f"VAT {was_vat}->{sale.vat_amount}")
    if abs((rows[0].amount or 0) - 4.00) > 0.001:
        bad.append(f"the amount changed to {rows[0].amount}")

    # ---- 3. the books were corrected too -----------------------------
    with tenancy.unscoped(), branch_scope.every_branch():
        entry = (db.query(models.JournalEntry)
                 .filter(models.JournalEntry.source == "retender").first())
        if entry is None:
            bad.append("no correcting journal entry was posted, so the books "
                       "still have the money in cash")
        else:
            lines = (db.query(models.JournalLine)
                     .filter(models.JournalLine.entry_id == entry.id).all())
            debits = {l.account_code: l.debit for l in lines if l.debit}
            credits = {l.account_code: l.credit for l in lines if l.credit}
            if round(debits.get("1010", 0), 2) != 4.00:
                bad.append(f"the card account was not debited 4.00 ({debits})")
            if round(credits.get("1000", 0), 2) != 4.00:
                bad.append(f"cash was not credited 4.00 ({credits})")
            if round(sum(debits.values()) - sum(credits.values()), 2) != 0:
                bad.append("the correcting entry does not balance")

    # ---- 4. a reason is not optional ---------------------------------
    db2, sale2, rows2 = build(tenders=[("cash", "cash_usd", 4.00, False)])
    if not refused(db2, sale2, rows2[0], method="card", why=""):
        bad.append("a correction went through with no reason on it")
    if not refused(db2, sale2, rows2[0], method="card", why="oops"):
        bad.append("a correction went through on a four-letter reason")

    # ---- 5. a claim is not a till tender -----------------------------
    if not refused(db2, sale2, rows2[0], method="medical_aid",
                   why="trying to turn a payment into a claim"):
        bad.append("a payment was moved to medical_aid, which would make a "
                   "claim out of a patient's money without raising one")

    # ---- 6. change is not a way anybody paid -------------------------
    db3, sale3, rows3 = build(tenders=[("cash", "cash_usd", 10.00, False),
                                       ("cash", "cash_usd", -2.00, True)])
    if not refused(db3, sale3, rows3[1], method="card",
                   why="the change row should be refused"):
        bad.append("change given back was moved to another instrument")

    # ---- 7. nothing to correct is said, not done ---------------------
    db4, sale4, rows4 = build(tenders=[("card", "card_visa", 4.00, False)])
    if not refused(db4, sale4, rows4[0], method="card", instrument="card_visa",
                   why="already on the card, nothing to do"):
        bad.append("a correction to the instrument it is already on was "
                   "allowed, and posted a journal entry for nothing")

    # ---- 8. a split sale stays split ---------------------------------
    db5, sale5, rows5 = build(tenders=[("cash", "cash_usd", 3.00, False),
                                       ("mobile_money", "ecocash", 5.00, False)])
    retender.move_instrument(db5, sale=sale5, tender=rows5[0], method="card",
                             instrument="card_visa",
                             why="the cash half was actually a card",
                             actor_id=None)
    if sale5.payment_method != "split":
        bad.append(f"a sale with two different tenders now reads "
                   f"{sale5.payment_method}, not split")

    # ---- 9. the original posting is not rewritten --------------------
    with tenancy.unscoped(), branch_scope.every_branch():
        # FOR THIS SALE. Every build in this file shares one scratch
        # database, so an unfiltered count here counts the other cases'
        # corrections too and fails for a reason that has nothing to do with
        # the product.
        same_day = (db.query(models.JournalEntry)
                    .filter(models.JournalEntry.source == "retender",
                            models.JournalEntry.source_id == sale.id).count())
        if same_day != 1:
            bad.append(f"{same_day} retender entries for one correction, "
                       f"where the original posting should be left alone and "
                       f"exactly one correction added")
    return bad


def report(bad: list[str]) -> int:
    if bad:
        print("FAIL a sale taken on the wrong instrument")
        for line in bad:
            print(f"       {line}")
        return 1
    print("ok   a card sale rung up as cash can be put right, the books move "
          "with it, and nothing else can be moved at all")
    return 0


PLANTS = {
    "a correction with no reason on it": (
        "backend/app/services/retender.py",
        "    if len(why) < WHY_AT_LEAST:",
        "    if False:"),
    "the books left saying cash": (
        "backend/app/services/retender.py",
        "    if from_account != to_account:",
        "    if False:"),
    "the invoice quietly re-totalled": (
        "backend/app/services/retender.py",
        "    tender.method = method",
        "    sale.total = moved\n    tender.method = method"),
    "a patient's money turned into a claim": (
        "backend/app/services/retender.py",
        'MAY_MOVE_TO = ("cash", "card", "mobile_money", "eft", "account")',
        'MAY_MOVE_TO = ("cash", "card", "mobile_money", "eft", "account",\n'
        '               "medical_aid")'),
    "change given back moved like a payment": (
        "backend/app/services/retender.py",
        "    if tender.is_change:",
        "    if False:"),
    "a split sale collapsed to one method": (
        "backend/app/services/retender.py",
        '    return methods.pop() if len(methods) == 1 else "split"',
        "    return method if False else methods.pop()"),
}


def plant() -> int:
    missed = []
    for name, (rel, old, new) in PLANTS.items():
        path = ROOT / rel
        original = path.read_bytes()
        text = original.decode("utf-8").replace("\r\n", "\n")
        if text.count(old) != 1:
            print(f"  ?? {name}: the line to break was not found once "
                  f"({text.count(old)})")
            missed.append(name)
            continue
        path.write_text(text.replace(old, new, 1), encoding="utf-8")
        try:
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            done = subprocess.run([sys.executable, "-E", __file__],
                                  capture_output=True, text=True,
                                  env=env, cwd=str(ROOT))
            if done.returncode == 0:
                print(f"  MISSED {name}")
                missed.append(name)
            else:
                print(f"  caught {name}")
        finally:
            path.write_bytes(original)
    print(f"{len(PLANTS) - len(missed)}/{len(PLANTS)} plants caught")
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
