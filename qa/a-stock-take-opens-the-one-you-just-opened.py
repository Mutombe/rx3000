# -*- coding: utf-8 -*-
"""The count a branch has open is the one it just opened.

`GET /api/stock-takes/open` read `.first()` - no branch, no ordering. The
create guard is supposed to keep one open count per branch, and three were
open on branch 5 at once: two raised in the same second, which that guard
cannot see. So this answered with the OLDEST, a count from three weeks
earlier over a different part of the shelf.

Somebody opened a stock take, the page reloaded, and drew somebody else's
old count. Reported as "i press start stocktake, seems like nothing is
happening" - and nothing visible was.

Run: python qa/a-stock-take-opens-the-one-you-just-opened.py [--plant]
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ROUTER = ROOT / "backend" / "app" / "routers" / "stocktake_router.py"

sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "a-stock-take-open.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")


def _read(path: Path) -> str:
    return path.open(encoding="utf-8", newline="").read()


def faults() -> list[str]:
    from app import tenancy                                      # noqa: E402
    from app.database import Base, engine, SessionLocal          # noqa: E402
    from app.models import Branch, Pharmacy, StockTake, User     # noqa: E402
    from app.routers.stocktake_router import current             # noqa: E402

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    tenancy.stamp(db)
    tenancy.set_current_pharmacy(1)
    db.add(Pharmacy(id=1, name="Guard Pharmacy")); db.flush()
    db.add(Branch(id=1, pharmacy_id=1, code="ONE", name="Branch one"))
    db.add(Branch(id=2, pharmacy_id=1, code="TWO", name="Branch two"))
    db.add(User(id=1, pharmacy_id=1, branch_id=1, username="guard",
                full_name="Guard", role="pharmacist",
                password_hash="x", active=True))
    db.flush()
    start = datetime(2026, 11, 26, 13, 50)
    #: THREE OPEN AT ONCE ON ONE BRANCH, which is the state production was
    #: actually in. The guard against it cannot see two requests in the same
    #: second, so this must behave sanely when it has been beaten.
    for n, (at, branch, status) in enumerate([
            (start, 1, "open"),
            (start + timedelta(days=19), 1, "open"),
            (start + timedelta(days=19, minutes=76), 1, "open"),
            (start + timedelta(days=20), 2, "open"),
            (start + timedelta(days=21), 1, "closed")], start=1):
        db.add(StockTake(id=n, pharmacy_id=1, branch_id=branch,
                         reference=f"ST{n:06d}", status=status,
                         created_at=at, created_by_id=1))
    db.commit()

    out: list[str] = []
    got = current(branch_id=1, db=db)
    if not got:
        out.append("a branch with three open counts is told it has none")
    elif got.get("reference") != "ST000003":
        out.append(f"the open count is {got.get('reference')!r}, not the "
                   f"newest one. Somebody opens a stock take, the page "
                   f"reloads, and draws a count from three weeks ago - which "
                   f"is indistinguishable from the button doing nothing.")

    other = current(branch_id=2, db=db)
    if not other or other.get("reference") != "ST000004":
        out.append(f"branch two is given {other and other.get('reference')!r} "
                   f"- another shop's count is not this screen's business, "
                   f"and counting against it would post variances onto "
                   f"shelves nobody walked")

    # A CLOSED COUNT IS NOT AN OPEN ONE, however recent.
    db.query(StockTake).filter(StockTake.id.in_([1, 2, 3])).update(
        {"status": "closed"}, synchronize_session=False)
    db.commit()
    nothing = current(branch_id=1, db=db)
    if nothing:
        out.append(f"a branch whose counts are all closed is told one is "
                   f"open: {nothing.get('reference')!r}")

    router = _read(ROUTER)
    # The whole function, not its first thousand characters: the docstring
    # that records why this was wrong is longer than the window the first
    # version of this check used, so it reported a fault in its own reading.
    after = router.split('@router.get("/open")')[1].split('@router.')[0]
    if "StockTake.branch_id == branch_id" not in after:
        out.append("the open-count lookup is not branch-scoped, so one shop "
                   "can be handed another's count")
    db.close()
    return out


PLANTS = [
    (ROUTER, "            .order_by(StockTake.created_at.desc(), StockTake.id.desc())",
     "", "the newest is no longer preferred", "not the newest one"),
    (ROUTER, "            .filter(StockTake.branch_id == branch_id)",
     "", "the lookup stops caring which shop it is",
     "not branch-scoped"),
    (ROUTER, '            .filter(StockTake.status == "open")',
     "", "a closed count is offered as open", "all closed is told one is open"),
]


def plant() -> int:
    bad = 0
    for path, find, hurt_with, label, must_say in PLANTS:
        original = _read(path)
        needle, hurt = find, hurt_with
        if needle not in original and "\r\n" in original:
            needle = needle.replace("\n", "\r\n")
        if needle not in original:
            print(f"  CANNOT PLANT {label}: the source has moved on")
            bad += 1
            continue
        try:
            path.open("w", encoding="utf-8", newline="").write(
                original.replace(needle, hurt, 1))
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            env.pop("DATABASE_URL", None)
            done = subprocess.run([sys.executable, "-E", str(Path(__file__))],
                                  capture_output=True, text=True, env=env)
            said = done.stdout + done.stderr
            if done.returncode == 0:
                print(f"  MISSED  {label}")
                bad += 1
            elif must_say not in said:
                print(f"  CAUGHT BUT SAID THE WRONG THING  {label}")
                bad += 1
            else:
                print(f"  seen    {label}")
        finally:
            path.open("w", encoding="utf-8", newline="").write(original)
    return bad


if __name__ == "__main__":
    if "--plant" in sys.argv:
        print("planting the mistakes this guard exists to catch:")
        missed = plant()
        print(f"\n{len(PLANTS) - missed}/{len(PLANTS)} plants seen")
        raise SystemExit(1 if missed else 0)
    problems = faults()
    for p in problems:
        print(f"FAIL: {p}")
    if not problems:
        print("PASS: a branch is given its own newest open count, and none "
              "where they are all closed.")
    raise SystemExit(1 if problems else 0)
