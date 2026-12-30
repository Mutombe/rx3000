"""The cash book adds up, and only counts money that was in a drawer.

ASKED FOR: "we need a cashbook in the accounting module, that tracks all
cash." CareXpress keep one by hand - a date, what it was, a reference, what
went out, what came in, and the balance after it.

THE ONE RULE THAT MAKES IT USEFUL. Only money that was actually in a drawer
or a tin. A card payment and a wallet transfer arrive in the bank and never
touch either, so a "cash balance" that included them could not be counted
against the notes in front of somebody - which is the only thing this
schedule is for.

  1. Cash in from the tills, cash out from the tin, expenses and suppliers
     paid in cash. Swipe and eco are NOT in it.
  2. The running balance is the opening balance plus every row above.
  3. The opening balance is summed from the movements BEFORE the window,
     not carried forward - a stored figure is right until somebody
     backdates an entry, after which nothing on the page says it is wrong.
  4. A float put back into the tin is money coming IN, not a negative
     payment: every row belongs in one of the two columns.
  5. A voided expense is not a payment.

    python -E qa/a-cashbook-balances-against-the-notes.py [--plant]
"""
import datetime as dt
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
SERVICE = ROOT / "backend/app/services/cashbook.py"
fails: list[str] = []


def main() -> int:
    db_path = pathlib.Path(tempfile.mkdtemp()) / "cashbook.db"
    os.environ["DATABASE_URL"] = f"sqlite:///{db_path}"
    os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")
    sys.path.insert(0, str(ROOT / "backend"))

    from app import branch_scope                                   # noqa: E402
    from app.database import Base, SessionLocal, engine             # noqa: E402
    from app.tenancy import set_current_pharmacy                    # noqa: E402
    from app.models import (Branch, Expense, PettyCash, Pharmacy,   # noqa: E402
                            Sale, SaleTender, User)
    from app.services import cashbook                               # noqa: E402

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        shop = Pharmacy(name="Guard Pharmacy")
        db.add(shop)
        db.flush()
        set_current_pharmacy(shop.id)
        with branch_scope.every_branch():
            here = Branch(pharmacy_id=shop.id, name="Here", code="HERE",
                          active=True)
            db.add(here)
            db.flush()
            db.add(User(pharmacy_id=shop.id, username="g", full_name="G",
                        role="cashier", password_hash="x", branch_id=here.id))
            db.flush()

            def took(day, cash, card):
                s = Sale(pharmacy_id=shop.id, branch_id=here.id,
                         sale_number=f"S{db.query(Sale).count()+1}",
                         subtotal=0, vat_amount=0, total=0, status="paid",
                         created_at=dt.datetime(day.year, day.month, day.day, 10))
                db.add(s)
                db.flush()
                for method, amount in (("cash", cash), ("card", card)):
                    if amount:
                        db.add(SaleTender(pharmacy_id=shop.id, sale_id=s.id,
                                          method=method, currency_code="USD",
                                          amount=amount, rate_used=1.0,
                                          amount_in_base=amount))
                db.flush()

            # BEFORE the window: 500 in, 100 out -> opening 400.
            took(dt.date(2026, 11, 20), 500.0, 999.0)
            db.add(PettyCash(pharmacy_id=shop.id, branch_id=here.id,
                             amount=-100.0, currency_code="USD",
                             category="Transport",
                             created_at=dt.datetime(2026, 11, 21, 9)))
            # IN the window.
            took(dt.date(2026, 12, 2), 1000.0, 4000.0)
            db.add(PettyCash(pharmacy_id=shop.id, branch_id=here.id,
                             amount=-90.0, currency_code="USD",
                             description="Kombi fare", category="Transport",
                             created_at=dt.datetime(2026, 12, 2, 11)))
            db.add(PettyCash(pharmacy_id=shop.id, branch_id=here.id,
                             amount=60.0, currency_code="USD",
                             description="Float back", category="Float",
                             created_at=dt.datetime(2026, 12, 3, 17)))
            db.add(Expense(pharmacy_id=shop.id, branch_id=here.id,
                           reference="EXP1", spent_on=dt.date(2026, 12, 3),
                           account_code="6100", description="Salaries",
                           amount=400.0, currency_code="USD",
                           paid_how="cash", status="recorded"))
            db.add(Expense(pharmacy_id=shop.id, branch_id=here.id,
                           reference="EXP2", spent_on=dt.date(2026, 12, 4),
                           account_code="6100", description="Cancelled",
                           amount=777.0, currency_code="USD",
                           paid_how="cash", status="void"))
            db.add(Expense(pharmacy_id=shop.id, branch_id=here.id,
                           reference="EXP3", spent_on=dt.date(2026, 12, 4),
                           account_code="6200", description="By bank",
                           amount=555.0, currency_code="USD",
                           paid_how="bank", status="recorded"))
            db.commit()

        token = branch_scope.set_visible_branches(frozenset({here.id}))
        try:
            book = cashbook.schedule(db, since=dt.date(2026, 12, 1),
                                     until=dt.date(2026, 12, 31))
        finally:
            branch_scope.reset_visible_branches(token)

        # ---- 3. the opening balance --------------------------------
        if abs(book["opening"] - 400.0) > 0.01:
            fails.append(
                f"the opening balance is {book['opening']} and should be "
                f"400.00 - 500 taken in notes before the window less 100 "
                f"out of the tin. 1,499 means the card money is in it")

        # ---- 1 and 5. what is in the window -------------------------
        kinds = [r["kind"] for r in book["rows"]]
        if kinds.count("expense") != 1:
            fails.append(f"{kinds.count('expense')} expense(s) in the book; "
                         f"one is paid in cash, one is void and one went by "
                         f"bank, so exactly one belongs here")
        if abs(book["received"] - 1060.0) > 0.01:
            fails.append(f"received reads {book['received']} and should be "
                         f"1,060.00 - 1,000 in notes and the 60 float put "
                         f"back. 5,000 means the card take is in it")
        if abs(book["disbursed"] - 490.0) > 0.01:
            fails.append(f"disbursed reads {book['disbursed']} and should be "
                         f"490.00 - a 90 fare and 400 of salaries")

        # ---- 4. the float is a receipt ------------------------------
        floats = [r for r in book["rows"] if "Float" in (r["what"] or "")]
        if not floats or floats[0]["received"] != 60.0:
            fails.append("a float put back into the tin is not shown as "
                         "money coming in")

        # ---- 2. the running balance ---------------------------------
        if abs(book["closing"] - 970.0) > 0.01:
            fails.append(f"the closing balance is {book['closing']} and "
                         f"should be 970.00 (400 + 1,060 - 490)")
        running = book["opening"]
        for row in book["rows"][1:]:
            running = round(running + row["received"] - row["disbursed"], 2)
            if abs(running - row["balance"]) > 0.01:
                fails.append(f"the balance on '{row['what']}' reads "
                             f"{row['balance']} and the rows above it come "
                             f"to {running}")
                break
    finally:
        db.close()

    if fails:
        print("the cash book does not balance against the notes:")
        for f in fails:
            print("  -", f)
        return 1
    print("ok the cash book counts notes only, opens on what went before, "
          "and its")
    print("   balance follows every row")
    return 0


def plant() -> int:
    """Count the card take as cash, which is the tempting mistake."""
    was = SERVICE.read_bytes()
    text = was.decode("utf-8")
    broken = text.replace('"received": row["cash_usd"],',
                          '"received": row["cash_usd"] + row["swipe_eco_usd"],', 1)
    if broken == text:
        print("plant could not be set", file=sys.stderr)
        return 1
    try:
        SERVICE.write_bytes(broken.encode("utf-8"))
        res = subprocess.run(
            [sys.executable, "-B", "-E", str(pathlib.Path(__file__).resolve())],
            capture_output=True, text=True, cwd=str(ROOT),
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    finally:
        SERVICE.write_bytes(was)
    out = res.stdout + res.stderr
    if res.returncode == 0:
        print("PLANT NOT CAUGHT: card takings were counted as cash and the "
              "guard passed anyway", file=sys.stderr)
        print(out, file=sys.stderr)
        return 1
    first = next((l for l in out.splitlines() if l.strip().startswith("-")), "")
    print("plant caught:", first.strip(" -") or out.strip().splitlines()[-1])
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else main())
