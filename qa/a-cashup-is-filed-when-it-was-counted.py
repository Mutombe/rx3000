# -*- coding: utf-8 -*-
"""A drawer counted today is at the top of the Cash Office, whenever it opened.

WHY THIS GUARD EXISTS

The shift history was ordered by `Shift.opened_at.desc()`, which is the same
thing as "when it was counted" only for a drawer opened and closed in one
shift. A till holds its drawer until somebody counts it, so that assumption
breaks the moment one is left standing - and they are left standing: at Care
Xpress on 13 December 2026 five were open at once, one of them for 18.9 days.

One at Chinamano stood open from 29 November to 13 December. The cashier
counted it, the count was written correctly - 56.00, variance 0.00, his own
code against it - and it sorted to row 13 of 38, among the November rows. It
was reported from the counter as the shift disappearing, which is exactly what
it looks like: the one place a cash-up committed a minute ago could not be was
the top of the list.

WHY THE FIXTURE OPENS A DRAWER AND LEAVES IT

Because that is the only shape in which the bug exists. Three drawers opened
and closed the same afternoon sort identically either way, so a fixture of
tidy shifts passes on the broken order and proves nothing -
`a-fixture-that-sets-the-end-state-proves-nothing`. The stale drawer IS the
test.

WHAT IT PROVES

  * a drawer opened a fortnight ago and counted today sorts above a drawer
    opened yesterday, because the count is the later event;
  * a drawer still open sorts by when it was opened, which is all that has
    happened to it;
  * and the order does not change between two reads of the same page.

Run: python qa/a-cashup-is-filed-when-it-was-counted.py [--plant]
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "a-cashup-is-filed-when-counted.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")

from app import tenancy                                          # noqa: E402
from app.database import Base, engine, job_session               # noqa: E402
from app.models import Branch, Pharmacy, Shift, User             # noqa: E402
from app.routers.shifts_router import list_shifts                # noqa: E402

NOW = datetime.utcnow()


def a_shop_with_three_drawers():
    """One counted today that opened a fortnight ago, one yesterday, one open."""
    Base.metadata.create_all(bind=engine)
    db = job_session()
    with tenancy.unscoped():
        shop = Pharmacy(name="Care Xpress (guard)")
        db.add(shop)
        db.commit()
    tenancy.set_current_pharmacy(shop.id)

    branch = Branch(pharmacy_id=shop.id, code="CHI", name="Chinamano",
                    is_default=True, active=True)
    db.add(branch)
    db.commit()

    who = User(pharmacy_id=shop.id, username="cashier-guard",
               full_name="A cashier", password_hash="x", role="cashier",
               branch_id=branch.id, active=True)
    db.add(who)
    db.commit()

    def drawer(opened_days: float, closed_days: float | None):
        s = Shift(pharmacy_id=shop.id, user_id=who.id, branch_id=branch.id,
                  opened_at=NOW - timedelta(days=opened_days),
                  closed_at=None if closed_days is None
                            else NOW - timedelta(days=closed_days),
                  status="open" if closed_days is None else "closed")
        db.add(s)
        return s

    # THE ONE THAT WENT MISSING: opened a fortnight ago, counted minutes ago.
    stale = drawer(14.0, 0.01)
    # Opened and counted yesterday, the ordinary shape.
    yesterday = drawer(1.0, 0.9)
    # Still standing, opened this morning.
    standing = drawer(0.3, None)
    db.commit()
    return db, stale, yesterday, standing, who


def faults() -> list[str]:
    bad: list[str] = []
    db, stale, yesterday, standing, who = a_shop_with_three_drawers()

    rows = list_shifts(page=None, per_page=None, limit=0, db=db, _=who)
    order = [s.id for s in rows]

    # 1. THE HEADLINE. A drawer counted minutes ago is the first row.
    if not order or order[0] != stale.id:
        bad.append(
            f"a drawer opened 14 days ago and counted minutes ago is at "
            f"position {order.index(stale.id) + 1 if stale.id in order else '?'} "
            f"of {len(order)}, not the top. Somebody who has just committed a "
            f"cash-up cannot see it, and reports the shift as gone.")

    # 2. It outranks a drawer opened AND counted yesterday.
    if stale.id in order and yesterday.id in order:
        if order.index(stale.id) > order.index(yesterday.id):
            bad.append("a cash-up committed minutes ago sorted below one "
                       "committed yesterday")

    # 3. A drawer still open sorts by when it was opened - all that has
    #    happened to it - so it sits below both counts.
    if standing.id in order and yesterday.id in order:
        if order.index(standing.id) > order.index(yesterday.id):
            bad.append("a drawer opened this morning and still standing "
                       "sorted below one counted yesterday, so the list is "
                       "not ordered by what last happened to each drawer")

    # 4. THE SAME ORDER TWICE. A page whose rows move between two reads is one
    #    nobody can check a figure against.
    again = [s.id for s in list_shifts(page=None, per_page=None, limit=0,
                                       db=db, _=who)]
    if again != order:
        bad.append(f"the same page came back in a different order: "
                   f"{order} then {again}")
    return bad


def report() -> int:
    bad = faults()
    if bad:
        print(f"FAIL  {len(bad)} fault(s):")
        for b in bad:
            print("   -", b)
        return 1
    print("ok  a drawer counted today is the first row whenever it opened, a "
          "standing drawer sorts by its opening, and the order is stable")
    return 0


def plant() -> int:
    """Order by when the drawer opened, which is how it shipped."""
    target = ROOT / "backend" / "app" / "routers" / "shifts_router.py"
    src = target.read_text(encoding="utf-8")
    anchor = ("    rows = db.query(Shift).order_by(\n"
              "        func.coalesce(Shift.closed_at, Shift.opened_at).desc(), "
              "Shift.id.desc())")
    if anchor not in src:
        print("FAIL  could not plant: the shift history no longer orders by "
              "coalesce(closed_at, opened_at), so plant mode tests nothing")
        return 1
    target.write_text(
        src.replace(anchor, "    rows = db.query(Shift).order_by(Shift.opened_at.desc())", 1),
        encoding="utf-8")
    try:
        done = subprocess.run(
            [sys.executable, "-E", str(Path(__file__).resolve())],
            capture_output=True, text=True, cwd=str(ROOT / "backend"),
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        caught = done.returncode != 0
        said = (done.stdout or "") + (done.stderr or "")
    finally:
        target.write_text(src, encoding="utf-8")
    if caught:
        print("ok  planted fault caught: a cash-up committed minutes ago was "
              "filed under the day its drawer was opened")
        for line in said.splitlines():
            if line.strip().startswith("-"):
                print("     ", line.strip()[:150])
        return 0
    print("FAIL  planted fault NOT caught - this guard does not check what it "
          "claims. It said:\n" + said[:800])
    return 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
