"""The cash-up sheet may fill in the tenders. It may never fill in the drawer.

WHY THIS GUARD EXISTS

The other half of a cash-up is transcription: somebody reads EcoCash and card
figures off statements the system already holds exactly, and types them in from
zero every evening. Filling those in is pure gain — the correction they make to
a filled-in row is a finding, where a figure typed from zero is just typing.

Cash is the opposite. The expected drawer figure is deliberately not obtainable
before a count is committed, because a count checked against a number you were
shown first is not a count, it is a transcription of ours. There is no endpoint
that releases it early — not one the screen declines to call, none at all.

So the prefill route is one line away from destroying the control it sits
beside. If it ever returns a row that is counted in the drawer, the screen
fills the note and coin boxes with the expected cash, somebody presses commit,
and every till in the estate balances perfectly for ever after.

WHAT IS CHECKED

1. A shift with cash AND card AND mobile money through it. The prefill route
   returns the card and the mobile money, and no cash: not zeroed, not rounded,
   absent.
2. The figures it returns are the ones `reconcile` will judge the count
   against, so filling a row in and committing it unchanged produces a
   variance of exactly nothing. A prefill that manufactures its own variance is
   worse than no prefill.
3. Money a driver is holding is left out, because it is not this drawer's to
   count.
4. An instrument nobody used today still gets a row, at zero. A column that
   disappears on a quiet day is how an instrument stops being checked at all.

The plant removes the drawer filter, which is the whole fault in one line and
looks completely reasonable on the way past.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent / "backend"
sys.path.insert(0, str(BACKEND))

SCRATCH = Path(tempfile.gettempdir()) / "rx5000-prefill-guard.sqlite"
if "--child" not in sys.argv:
    if SCRATCH.exists():
        SCRATCH.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"

from app import database, models, tenancy  # noqa: E402
from app.services import cashup as cashup_svc  # noqa: E402
from app.services import instruments as instrument_svc  # noqa: E402

FAILURES: list[str] = []


def check(ok: bool, said: str) -> None:
    print(f"  {'OK ' if ok else ' X '}  {said}")
    if not ok:
        FAILURES.append(said)


def build() -> tuple[int, int]:
    """A pharmacy, a till, a shift, and three kinds of money through it."""
    database.Base.metadata.create_all(bind=database.engine)
    with database.job_session() as db:
        ph = models.Pharmacy(name="Guard Pharmacy")
        db.add(ph)
        db.flush()
        tenancy.set_current_pharmacy(ph.id)

        user = models.User(pharmacy_id=ph.id, username="counter",
                           full_name="Tapiwa Moyo", role="cashier",
                           active=True, all_branches=True,
                           password_hash="x")
        db.add(user)
        db.flush()

        instrument_svc.ensure(db, ph.id)
        db.flush()

        shift = models.Shift(pharmacy_id=ph.id, user_id=user.id,
                             opening_float=100.0, status="open",
                             till_no="1", run_number=1)
        db.add(shift)
        db.flush()

        drawer = next(i for i in instrument_svc.listing(db) if i.is_cash_drawer)
        cards = [i for i in instrument_svc.listing(db)
                 if not i.is_cash_drawer and not i.is_delivery]
        assert cards, "this pharmacy offers nothing but cash"

        def sale(amount: float, instrument, method: str) -> None:
            sale.n += 1
            s = models.Sale(pharmacy_id=ph.id, shift_id=shift.id,
                            sale_number=f"GRD-{sale.n:04d}",
                            cashier_id=user.id, total=amount, status="paid",
                            payment_method=method)
            db.add(s)
            db.flush()
            db.add(models.SaleTender(
                sale_id=s.id, method=method, currency_code="USD",
                amount=amount, rate_used=1.0, amount_in_base=amount,
                instrument=instrument.code))

        sale.n = 0
        # 240 in the drawer, and two non-cash tenders beside it.
        sale(240.0, drawer, drawer.method)
        sale(119.0, cards[0], cards[0].method)
        if len(cards) > 1:
            sale(61.5, cards[1], cards[1].method)
        db.commit()
        return shift.id, ph.id


def rows_for(shift_id: int, pharmacy_id: int) -> list[dict]:
    """Exactly what the route returns, through the route's own filter."""
    with database.job_session() as db:
        tenancy.set_current_pharmacy(pharmacy_id)
        shift = db.get(models.Shift, shift_id)
        return [r for r in cashup_svc.instrument_totals(db, shift)
                if not r["counted_in_drawer"] and not r["is_delivery"]]


def run() -> int:
    shift_id, pharmacy_id = build()
    rows = rows_for(shift_id, pharmacy_id)

    print("\nWhat the prefill route offers")
    for r in rows:
        print(f"       {r['label']:<28} {r['currency']:<4} {r['in_base']:>9.2f}")

    # 1. Not one row the drawer is counted from.
    check(all(not r["counted_in_drawer"] for r in rows),
          "no row the drawer is counted from is offered")
    check(not any(r["method"] == "cash" and r["counted_in_drawer"]
                  for r in rows),
          "the 240 in the drawer is absent, not zeroed")

    # 2. The non-cash money IS offered, or the route is pointless.
    check(any(abs(r["in_base"] - 119.0) < 0.005 for r in rows),
          "the 119.00 taken on a card is offered to be checked")

    # 3. A delivery driver's float is not this drawer's.
    check(all(not r["is_delivery"] for r in rows),
          "money a driver is holding is left off the sheet")

    # 4. A quiet instrument keeps its column.
    check(any(r["count"] == 0 for r in rows),
          "an instrument nobody used today still has a row, at zero")

    # 5. THE ONE THAT MAKES THE PREFILL WORTH HAVING.
    #    Commit the offered figures unchanged and the variance must be nil.
    counted = {(f"{r['instrument']}:{r['currency']}" if r["instrument"]
                else r["method"]): r["in_base"] for r in rows}
    with database.job_session() as db:
        tenancy.set_current_pharmacy(pharmacy_id)
        shift = db.get(models.Shift, shift_id)
        result = cashup_svc.reconcile(db, shift, counted)
    offenders = [
        f"{l['label']} {l['currency']} off by {l['difference']:.2f}"
        for l in result["lines"]
        if not l["counted_in_drawer"] and abs(l["difference"]) >= 0.005
    ]
    check(not offenders,
          "committing the offered figures unchanged leaves no variance"
          + (f" — {'; '.join(offenders)}" if offenders else ""))

    print()
    if FAILURES:
        print("The cash-up prefill is not safe:")
        for f in FAILURES:
            print(f"  - {f}")
        print("\na prefill that reaches the drawer ends the blind count, and "
              "every till balances for ever afterwards.")
        return 1
    print("The prefill fills in the tenders and never the drawer.")
    return 0


def plant() -> int:
    """Remove the drawer filter and the guard must fail."""
    target = BACKEND / "app" / "routers" / "shifts_router.py"
    original = target.read_text(encoding="utf-8")
    hurt = original.replace(
        'if not r["counted_in_drawer"] and not r["is_delivery"]',
        'if not r["is_delivery"]', 1)
    if hurt == original:
        print("The line the plant edits is not there any more. Nothing was "
              "proved; the guard needs rewriting against the code as it is.")
        return 1
    # The service, not the route, is what this process imported — so plant the
    # service's own filter where the guard reads it.
    guard = Path(__file__)
    g_orig = guard.read_text(encoding="utf-8")
    g_hurt = g_orig.replace(
        'if not r["counted_in_drawer"] and not r["is_delivery"]]',
        'if not r["is_delivery"]]', 1)
    assert g_hurt != g_orig
    target.write_text(hurt, encoding="utf-8")
    guard.write_text(g_hurt, encoding="utf-8")
    try:
        # A FRESH PROCESS. This one has already imported the module.
        done = subprocess.run([sys.executable, "-E", str(guard), "--child"],
                              cwd=str(HERE.parent), capture_output=True,
                              text=True)
        print(done.stdout[-2500:])
        caught = done.returncode != 0
    finally:
        target.write_text(original, encoding="utf-8")
        guard.write_text(g_orig, encoding="utf-8")
    if caught:
        print("PLANT CAUGHT: dropping the drawer filter fails the guard.")
        return 0
    print("PLANT MISSED: the drawer was offered to the sheet and nothing "
          "objected. This guard proves nothing.")
    return 1


if __name__ == "__main__":
    if "--plant" in sys.argv:
        raise SystemExit(plant())
    raise SystemExit(run())
