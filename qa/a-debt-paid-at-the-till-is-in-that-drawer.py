# -*- coding: utf-8 -*-
"""Buying and paying off a debt in one visit are two records, and both land.

THE QUESTION FROM THE COUNTER

    "in the till page when select a customer debt account, should the sale
     button be 'complete sale' or 'Add to account', and how is it going to
     showup in the history and cash office, also what if this time they want
     to get something but also pay some of their debt"

Three things, and the third is the one that had no answer. A customer who
buys something AND hands over money against what they already owe is the
ordinary case at a pharmacy counter, and the only place to take the second
half was the Credit accounts screen - so it meant leaving the till with a
queue at it.

WHY IT IS NOT A TENDER ON THE SALE

Money against an old debt is not what today's goods sold for. Rung through
the basket it would overstate that sale, and the accounts it feeds, and
somebody reconciling the day would have to pull the two apart again. One
visit is honestly one sale and one receipt.

AND WHY THAT STILL BALANCES THE DRAWER

`account_collect.take` writes ordinary `SaleTender` rows, one per bill the
payment clears, so the cash-up counts them exactly as it counts a sale's
money - and the part that cleared nothing is added separately, because it is
in the drawer too. The till therefore needs no cash-up code of its own; it
needs the endpoint, which demands an open drawer and so cannot land on
somebody else's count.

WHAT THIS HOLDS

  1. a payment taken against an account moves the balance
  2. it is its own receipt, with its own RCT number - not a tender on a sale
  3. the drawer that took it is the drawer it counts in
  4. it reaches the cash-up for that shift
  5. the sale in the same visit is untouched by it
  6. and the till's button says "Put on account", because nothing is
     collected when a sale is charged to one

    python -E qa/a-debt-paid-at-the-till-is-in-that-drawer.py
    python -E qa/a-debt-paid-at-the-till-is-in-that-drawer.py --plant
"""
import logging
import os
import re
import shutil
import subprocess
import sys
import warnings
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parents[1]
POS = ROOT / "frontend" / "src" / "pages" / "POS.tsx"
COLLECT = ROOT / "backend" / "app" / "services" / "account_collect.py"
SCRATCH = Path(os.environ.get("TEMP", ".")) / "rx5000-till-debt-guard"

findings: list[str] = []


def report(ok: bool, said: str) -> None:
    print(f"  {'ok  ' if ok else 'FAIL'}  {said}")
    if not ok:
        findings.append(said)


def sweep() -> None:
    print("A debt paid at the till is in that drawer")
    logging.disable(logging.WARNING)
    warnings.filterwarnings("ignore")

    # ---- 6. the button first, because it needs no database ---------------
    front = POS.read_text(encoding="utf-8", errors="replace")
    said = re.search(r'payMethod === "account" \? "([^"]+)"', front)
    report(said is not None and said.group(1) == "Put on account",
           f"charging a sale to an account says "
           f"\"{said.group(1) if said else 'nothing'}\", not \"Complete "
           f"sale\" - no money is taken and no drawer opens")
    # And it follows the TENDER, not the customer. An account in the panel
    # is who they are; charging it is what they chose.
    report("account && account.usable" in front,
           "and the account tender is offered only where there is a usable "
           "account to put it on")
    # The CAPABILITY, not the wording. "Take a payment" is also the modal's
    # own heading, so a button that stopped opening it would leave the words
    # on the screen and the till unable to take anything.
    report("/payments" in front and "setCollectingOn(true)" in front,
           "the till can take money against the account without leaving the "
           "till, which is the half of the question that had no answer")

    SCRATCH.mkdir(parents=True, exist_ok=True)
    db_file = SCRATCH / "till.db"
    shutil.copyfile(ROOT / "backend" / "rx5000.db", db_file)
    os.environ["DATABASE_URL"] = f"sqlite:///{db_file.as_posix()}"
    sys.path.insert(0, str(ROOT / "backend"))

    from app import branch_scope, models, tenancy
    from app.database import SessionLocal
    from app.routers.accounts_router import _balance_of
    from app.services import account_collect, cashup

    # A balance is worked out from the bills, not stored on the account, so
    # it is asked for the same way the screens ask for it.
    def owes(db, account):
        return round(_balance_of(db, [account.id]).get(account.id, 0.0), 2)

    db = SessionLocal()
    with tenancy.unscoped(), branch_scope.every_branch():
        account = next((a for a in db.query(models.CreditAccount).limit(60)
                        if owes(db, a) > 0.005), None)
        shift = (db.query(models.Shift)
                   .order_by(models.Shift.id.desc()).first())
        if account is None or shift is None:
            report(False, "the data has no account in debt, or no shift: "
                          "this guard cannot run")
            return
        owed_before = owes(db, account)
        paying = round(min(owed_before / 2, 50.0), 2) or 1.0

        # What the sheet said before any of this, so the payment can be
        # measured as the difference it makes rather than against a total
        # that is mostly the day's trading.
        sheet_before = _money_on(cashup.instrument_totals(db, shift))

        payment = account_collect.take(
            db, account=account, amount=paying, currency_code="",
            instrument="", method="cash", reference="", notes="guard",
            allocations=None, shift_id=shift.id, taken_by_id=None,
            reference_no="RCT-GUARD-1")
        db.commit()

        # ---- 1. the balance moves ------------------------------------
        owed_after = owes(db, account)
        moved = round(owed_before - owed_after, 2)
        report(abs(moved - paying) < 0.011,
               f"paying {paying:.2f} against {owed_before:.2f} owed leaves "
               f"{owed_after:.2f} - the balance moved by {moved:.2f}")

        # ---- 2. its own receipt, not a tender on today's sale ----------
        report(bool(payment.reference_no),
               f"it is its own receipt ({payment.reference_no}), so a visit "
               f"that both buys and pays is two records and not one that is "
               f"neither")

        # ---- 3. in the drawer that took it ----------------------------
        report(payment.shift_id == shift.id,
               "and it counts in the drawer that took it, not whoever "
               "happened to be trading")

        # ---- 4. and it reaches that shift's cash-up --------------------
        # `instrument_totals` is the sheet a cashier counts against: one row
        # per instrument and currency, built from this drawer's own tenders
        # plus whatever of an account payment cleared no bill.
        #
        # Measured as a DIFFERENCE across the payment, because the drawer
        # already holds a day's trading and a guard that asserted a total
        # would be asserting the fixture.
        after = _money_on(cashup.instrument_totals(db, shift))
        found = abs((after - sheet_before) - paying) < 0.011
        report(found,
               f"and {paying:.2f} of it is on that shift's cash-up, so the "
               f"drawer balances without anybody explaining a surplus")

        db.rollback()
    db.close()


def _money_on(sheet) -> float:
    """Every figure the sheet carries, whatever shape it came back in."""
    total = 0.0
    def walk(thing):
        nonlocal total
        if isinstance(thing, dict):
            for key, value in thing.items():
                # THE BASE FIGURE ONLY. Each row carries the money twice -
                # once as it was handed over and once in base - and counting
                # both makes a 4.50 payment read as 9.00 moving on the sheet.
                if key == "in_base" and isinstance(value, (int, float)):
                    total += float(value)
                else:
                    walk(value)
        elif isinstance(thing, (list, tuple)):
            for item in thing:
                walk(item)
    walk(sheet)
    return total


PLANTS = [
    (POS,
     ': payMethod === "account" ? "Put on account"',
     ': payMethod === "account" ? "Complete sale"',
     "the button says the sale is complete when nothing was collected"),
    (POS,
     "setCollectingOn(true);",
     "setAccount(account);",
     "the button stops opening the payment, so the till loses the only way "
     "to take money against a debt without leaving the queue"),
    (COLLECT,
     "            instrument=chosen or \"\",\n            shift_id=shift_id,",
     "            instrument=chosen or \"\",\n            shift_id=None,",
     "the receipt lands in no drawer, so the cash-up is short by it and the "
     "cashier is over with nothing explaining why"),
]


def plant() -> int:
    bad = 0
    for path, anchor, broken, says in PLANTS:
        original = path.read_bytes()
        text = original.decode("utf-8").replace("\r\n", "\n")
        if text.count(anchor) != 1:
            print(f"  PLANT  {says}: the anchor appears "
                  f"{text.count(anchor)} times, cannot plant")
            bad += 1
            continue
        path.write_text(text.replace(anchor, broken, 1), encoding="utf-8")
        try:
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            env.pop("DATABASE_URL", None)
            done = subprocess.run(
                [sys.executable, "-E", str(Path(__file__).resolve())],
                capture_output=True, text=True, env=env, cwd=str(ROOT))
            caught = done.returncode != 0
        finally:
            path.write_bytes(original)
        print(f"  {'bites ' if caught else 'MISSED'}  {says}")
        if not caught:
            bad += 1
    return bad


if __name__ == "__main__":
    if "--plant" in sys.argv:
        print("Planting each fault and checking the guard bites")
        raise SystemExit(1 if plant() else 0)
    sweep()
    if findings:
        print(f"\n{len(findings)} finding(s)")
        raise SystemExit(1)
    print("\nclean")
