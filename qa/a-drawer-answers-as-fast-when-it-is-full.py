"""Asking whether a drawer is open costs the same at four o'clock as at eight.

    python -E qa/a-drawer-answers-as-fast-when-it-is-full.py
    python -E qa/a-drawer-answers-as-fast-when-it-is-full.py --plant

WHY THIS EXISTS

`GET /api/shifts/current` is the till's first question of the morning and
`require_drawer` asks it again before the till will take money, so it sits on
the path to every payment. It answers with the drawer's totals, and `_totals`
walks `sale.tenders` for every paid sale in the drawer.

That is a lazy relationship, so it sent a SELECT a sale. Measured on 9
December 2026: twenty sales in the drawer, twenty-three round trips, about 2.2
seconds on the hosted database at 95ms a trip - AND IT GREW ALL DAY. By
mid-afternoon the question "is my drawer open" cost more than ringing a sale
up, on a screen a cashier cannot get past.

The fix is one `selectinload`, which is the kind of thing that comes back out
in a refactor and takes nobody's test with it. So this is measured rather than
described, and measured the only way that works: NOT "how many queries" but
"how many MORE queries for twenty-four more sales". A drawer that costs four
statements flat is right however busy the till; one that costs three plus one
a sale is the defect, and on a fixture with two sales in it the two are
indistinguishable.

The figures are checked in both drawers too. A read that is fast and wrong is
worse than the slow one it replaced: this one decides what a cashier is held
to at the end of a shift.

Its own SQLite database. No network.
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import tempfile
from datetime import datetime

ROOT = pathlib.Path(__file__).resolve().parents[1]
# ONE FILE PER PROCESS: the plant runner is a subprocess and this parent holds
# its own engine; a shared name kills the child on PermissionError, and a
# crash exits non-zero, which reads as "caught".
SCRATCH = (pathlib.Path(tempfile.gettempdir())
           / f"rx-drawer-cost-{os.getpid()}.db")
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))
if SCRATCH.exists():
    SCRATCH.unlink()

from sqlalchemy import event                                       # noqa: E402

from app import models, tenancy                                    # noqa: E402
from app.database import Base, engine, job_session                 # noqa: E402
from app.routers import shifts_router                              # noqa: E402

Base.metadata.create_all(engine)

#: A statement is a round trip, and a round trip is the cost. Local
#: milliseconds say nothing: this runs on SQLite at 0.05ms a trip and the
#: pharmacy runs on Neon at about 95.
WATCH = {"on": False}
SENT: list[str] = []


@event.listens_for(engine, "before_cursor_execute")
def _sent(conn, cursor, statement, params, context, many):
    if WATCH["on"]:
        SENT.append(" ".join(statement.split())[:40])


def drawer(db, shop: int, who: int, till: str, sales: int,
           branch: int | None = None) -> tuple[int, float]:
    """A drawer holding `sales` paid sales, each one tendered in two parts.

    Two tenders a sale, because one would let a per-sale query and a per-tender
    query produce the same count.
    """
    shift = models.Shift(user_id=who, till_no=till, draw_no="1",
                         opening_float=100.0, opened_at=datetime.utcnow(),
                         status="open", branch_id=branch,
                         pharmacy_id=shop)
    db.add(shift)
    db.flush()
    cash = 0.0
    for n in range(sales):
        sale = models.Sale(sale_number=f"INV-{till}-{n}", status="paid",
                           total=20.0, subtotal=20.0, vat_amount=0.0,
                           payment_method="cash", cashier_id=who,
                           shift_id=shift.id, branch_id=branch,
                           pharmacy_id=shop)
        db.add(sale)
        db.flush()
        for part in (12.0, 8.0):
            db.add(models.SaleTender(sale_id=sale.id, method="cash",
                                     amount=part, amount_in_base=part,
                                     currency_code="USD", pharmacy_id=shop))
            cash += part
    db.commit()
    return shift.id, round(cash, 2)


def cost_of(db, shift_id: int) -> tuple[int, dict]:
    """The statements `_totals` sends for one drawer, and what it answers."""
    shift = db.get(models.Shift, shift_id)
    # Expire first, or the second drawer is answered out of the identity map
    # and measures nothing at all. That is the trap this whole file is about.
    db.expire_all()
    SENT.clear()
    WATCH["on"] = True
    book = shifts_router._totals(db, shift)
    WATCH["on"] = False
    return len(SENT), book


def checks() -> list[str]:
    wrong: list[str] = []
    # `job_session` and not a bare `SessionLocal`: the tenant stamp is
    # registered per session, and rows written without it carry no pharmacy
    # and are then invisible to the pharmacy they belong to.
    db = job_session()

    shop = models.Pharmacy(name="Rushinga Pharmacies")
    db.add(shop)
    db.commit()
    tenancy.set_current_pharmacy(shop.id)
    who = models.User(username="kdeshe", full_name="K Deshe",
                      password_hash="not-a-password", role="cashier",
                      pharmacy_id=shop.id)
    db.add(who)
    db.commit()

    here = models.Branch(code="CHI", name="Chinamano",
                         pharmacy_id=shop.id, is_default=True)
    db.add(here)
    db.commit()
    quiet, quiet_cash = drawer(db, shop.id, who.id, "T1", 1, here.id)
    busy, busy_cash = drawer(db, shop.id, who.id, "T2", 25, here.id)

    def say(ok: bool, what: str) -> None:
        print(("  OK   " if ok else "   X   ") + what)
        if not ok:
            wrong.append(what)

    one, first = cost_of(db, quiet)
    many, second = cost_of(db, busy)

    say(first["takings_cash"] == quiet_cash
        and first["expected_cash"] == round(100.0 + quiet_cash, 2),
        f"one sale: the drawer reads {first['takings_cash']} taken and "
        f"{first['expected_cash']} expected")
    say(second["takings_cash"] == busy_cash
        and second["expected_cash"] == round(100.0 + busy_cash, 2),
        f"twenty-five sales: {second['takings_cash']} taken and "
        f"{second['expected_cash']} expected")
    say(second["sales_count"] == 25,
        f"and it counted all of them ({second['sales_count']})")
    say(many == one,
        f"a busy drawer costs what a quiet one costs ({one} statements for "
        f"one sale, {many} for twenty-five)")
    # Said as well as the comparison above, so a version that reads BOTH
    # drawers badly cannot pass by being equally bad at each.
    # Four: the drawer re-read, the sales, and two for the tenders - the
    # keyed read and the load itself. Four and not "one a sale" is the
    # whole claim, so the ceiling is stated as well as compared.
    say(many <= 4,
        f"and that is a flat read, not one a sale ({many} statements)")

    db.close()
    return wrong


def report() -> int:
    wrong = checks()
    engine.dispose()
    SCRATCH.unlink(missing_ok=True)
    if wrong:
        print("\nA drawer does not answer as fast when it is full:")
        for line in wrong:
            print("  - " + line)
        print("\nevery payment waits on this, and it is asked again on every "
              "one.")
        return 1
    print("\nok   the drawer's totals cost one read of the sales and one of "
          "the\n     tenders, whether it holds one sale or twenty-five, and "
          "both\n     drawers add up")
    return 0


PLANTS = {
    # THE ONE THAT MATTERS: the tenders lazily loaded again, a SELECT a sale.
    "the tenders loaded one sale at a time": (
        "backend/app/routers/shifts_router.py",
        "            .options(selectinload(Sale.tenders))\n",
        ""),
    # And the opposite failure: fast, and holding the cashier to a figure that
    # leaves money out.
    "the second tender on each sale dropped": (
        "backend/app/routers/shifts_router.py",
        "            for tender in sale.tenders:",
        "            for tender in sale.tenders[:1]:"),
}


def plant() -> int:
    missed = []
    for name, (rel, old, new) in PLANTS.items():
        path = ROOT / rel
        original = path.read_bytes()
        text = original.decode("utf-8").replace("\r\n", "\n")
        if text.count(old) != 1:
            print("  ?? %s: the line to break was not found once (%d)"
                  % (name, text.count(old)))
            missed.append(name)
            continue
        try:
            path.write_text(text.replace(old, new, 1), encoding="utf-8")
            # A fresh process, and no bytecode: this one has already imported
            # the module being rewritten, and a cached .pyc outlives the
            # restore and fails the next honest run.
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            env.pop("DATABASE_URL", None)
            done = subprocess.run([sys.executable, "-E", __file__],
                                  capture_output=True, text=True,
                                  env=env, cwd=str(ROOT))
            if done.returncode == 0:
                print("  MISSED " + name)
                missed.append(name)
            else:
                print("  caught " + name)
        finally:
            path.write_bytes(original)
    print("%d/%d plants caught" % (len(PLANTS) - len(missed), len(PLANTS)))
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
