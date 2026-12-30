"""The day book's arithmetic, which is the figure a cash-up asks for.

WHY THE COUNTER KEPT COMING UP SHORT

"They make purchases and their daily expenses like food and transport and
then what happens is that they get variances in their cashup, because they
would have used some money for expenses that have not been recorded."

`PettyCash` has recorded a payout since it was written, and
`cashup.petty_cash_total` nets it into what the drawer should hold. The
missing piece was that `cash.petty` belonged to the administrator and the
manager, so the person spending the money could not write it down. The money
left the drawer either way; only the record was optional.

WHAT THIS GUARD HOLDS, and the first one is the one that matters:

  1. CASH ON HAND IS CASH LESS EXPENSE, and swipe and eco are NOT in it. A
     card payment and a wallet transfer never reach the drawer, so taking an
     expense off them subtracts real money from money that is not there.
     Getting this wrong overstates the drawer by the whole card take, which
     at this pharmacy is most of a day.
  2. An expense is money OUT. `PettyCash.amount` is signed, and a float put
     back INTO the tin is not an expense.
  3. A void or credited sale is not takings. Both words mean cancelled and
     reading only one drops the other silently.
  4. The book is branch-scoped, so a counter reads its own drawer.
  5. The counter can actually record one - `cash.petty` reaches the till.

    python -E qa/cash-on-hand-is-cash-less-what-was-spent.py [--plant]
"""
import datetime as dt
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
SERVICE = ROOT / "backend/app/services/till_register.py"
fails: list[str] = []


def main() -> int:
    db_path = pathlib.Path(tempfile.mkdtemp()) / "book.db"
    os.environ["DATABASE_URL"] = f"sqlite:///{db_path}"
    sys.path.insert(0, str(ROOT / "backend"))

    from app import branch_scope                                  # noqa: E402
    from app.database import Base, SessionLocal, engine            # noqa: E402
    from app.tenancy import set_current_pharmacy                   # noqa: E402
    from app.models import (Branch, PettyCash, Pharmacy, Sale,     # noqa: E402
                            SaleTender, User)
    from app.services import till_register                         # noqa: E402
    from app.services.permissions import CAPABILITIES              # noqa: E402

    # ---- 5. the counter can record one at all -------------------------
    petty = next((roles for key, _n, roles in CAPABILITIES
                  if key == "cash.petty"), ())
    for role in ("cashier", "pharmacist"):
        if role not in petty:
            fails.append(
                f"a {role} still cannot record money leaving the drawer, so "
                f"it leaves unrecorded and the cash-up asks them to explain "
                f"a shortfall that is a transport fare")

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
            there = Branch(pharmacy_id=shop.id, name="There", code="THERE",
                           active=True)
            db.add_all([here, there])
            db.flush()
            who = User(pharmacy_id=shop.id, username="g", full_name="G",
                       role="cashier", password_hash="x", branch_id=here.id)
            db.add(who)
            db.flush()
            day = dt.date(2026, 12, 15)
            when = dt.datetime(2026, 12, 15, 10, 0)

            def sale(branch, status="paid"):
                s = Sale(pharmacy_id=shop.id, branch_id=branch.id,
                         sale_number=f"S{db.query(Sale).count() + 1}",
                         subtotal=0, vat_amount=0, total=0, status=status,
                         created_at=when)
                db.add(s)
                db.flush()
                return s

            def tender(s, method, code, amount):
                # THE TENANT IS SET BY HAND HERE. A tender written through
                # `currency.record_tender` in a request is stamped by the
                # session; one added straight to a guard's session is not,
                # and the tenancy filter then hides it - which reads as the
                # service finding no takings at all.
                db.add(SaleTender(pharmacy_id=shop.id, sale_id=s.id,
                                  method=method, currency_code=code,
                                  amount=amount, rate_used=1.0,
                                  amount_in_base=amount))

            # HERE: 1,000 cash, 400 on cards, 250 on a wallet, 90 spent.
            a = sale(here)
            tender(a, "cash", "USD", 1000.0)
            tender(a, "card", "USD", 400.0)
            tender(a, "mobile_money", "USD", 250.0)
            # A cancelled sale is not takings.
            v = sale(here, status="void")
            tender(v, "cash", "USD", 5000.0)
            db.add(PettyCash(pharmacy_id=shop.id, branch_id=here.id,
                             amount=-90.0, currency_code="USD",
                             category="Transport", created_at=when))
            # A FLOAT PUT BACK IS NOT AN EXPENSE.
            db.add(PettyCash(pharmacy_id=shop.id, branch_id=here.id,
                             amount=60.0, currency_code="USD",
                             category="Float", created_at=when))
            # A SALE WITH NO TENDER ROWS AT ALL, which is most of them.
            # The single-amount path writes none and carries the figure on
            # the sale. Summing tenders alone reports a fraction of the day:
            # on the development database it is ALL of it - 13,228 sales and
            # not one tender row.
            plain = sale(here)
            plain.amount_tendered = 200.0
            plain.change_due = 20.0
            plain.total = 180.0
            plain.payment_method = "cash"
            # AND A CLAIMED ONE, where the drawer took only the patient's
            # share. Reading the total here is what accused a cashier of
            # being 133.00 short.
            claimed = sale(here)
            claimed.amount_tendered = 21.0
            claimed.change_due = 0.0
            claimed.total = 154.0
            claimed.payment_method = "cash"

            # THERE: its own money, which HERE must not see.
            b = sale(there)
            tender(b, "cash", "USD", 777.0)
            db.commit()

        def rows_for(visible):
            token = branch_scope.set_visible_branches(visible)
            try:
                return till_register.book(db, since=day, until=day)["rows"]
            finally:
                branch_scope.reset_visible_branches(token)

        mine = [r for r in rows_for(frozenset({here.id}))]
        if len(mine) != 1:
            fails.append(f"a counter at Here saw {len(mine)} row(s) for one "
                         f"day at one shop")
            return _report()
        row = mine[0]

        # 1000 tendered + 180 from the plain sale (200 less 20 change)
        # + 21 from the claimed one, whose other 133 the scheme owes.
        if row["cash_usd"] != 1201.0:
            fails.append(
                f"cash read {row['cash_usd']} and should be 1201.00 - that "
                f"is 1000 in tender rows, 180 from a sale that wrote none "
                f"(200 tendered less 20 change) and 21 from a claimed one. "
                f"1000 means sales with no tender rows are being missed; "
                f"1334 means a claimed sale was read at its total rather "
                f"than at what the patient actually handed over")
        if row["swipe_eco_usd"] != 650.0:
            fails.append(f"swipe and eco read {row['swipe_eco_usd']} and "
                         f"should be 650.00 (card 400 + wallet 250)")
        if row["expense_usd"] != 90.0:
            fails.append(f"the day's expense read {row['expense_usd']} and "
                         f"should be 90.00 - a float PUT BACK into the tin is "
                         f"not money spent")
        if row["cash_on_hand"] != 1111.0:
            fails.append(
                f"cash on hand read {row['cash_on_hand']} and should be "
                f"1111.00, which is cash 1201 less the 90 spent. If the "
                f"card and wallet money has been added, none of it was ever "
                f"in the drawer")

        # 4. a counter reads its own drawer.
        if any(r["branch_id"] == there.id for r in mine):
            fails.append("a counter at Here read There's drawer")
        both = rows_for(None)
        if len({r["branch_id"] for r in both}) != 2:
            fails.append("somebody who may read the group did not see both "
                         "shops")
    finally:
        db.close()
    return _report()


def _report() -> int:
    if fails:
        print("the day book does not say what is in the drawer:")
        for f in fails:
            print("  -", f)
        return 1
    print("ok cash on hand is cash less what was spent, swipe and eco are "
          "kept out")
    print("   of it, a float back in is not an expense, and a counter reads "
          "its own shop")
    return 0


def plant() -> int:
    """Add the card money to the drawer, which is the tempting mistake."""
    was = SERVICE.read_bytes()
    text = was.decode("utf-8")
    broken = text.replace(
        '"cash_on_hand": round(cash_usd - expense, 2),',
        '"cash_on_hand": round(cash_usd + cell["swipe"].get("USD", 0.0)'
        ' - expense, 2),', 1)
    if broken == text:
        print("plant could not be set: the cash-on-hand line was not found",
              file=sys.stderr)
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
        print("PLANT NOT CAUGHT: card takings were counted as cash in the "
              "drawer and the guard passed anyway", file=sys.stderr)
        print(out, file=sys.stderr)
        return 1
    first = next((l for l in out.splitlines() if l.strip().startswith("-")), "")
    print("plant caught:", first.strip(" -") or out.strip().splitlines()[-1])
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else main())
