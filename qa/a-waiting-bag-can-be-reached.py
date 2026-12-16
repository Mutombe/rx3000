# -*- coding: utf-8 -*-
"""Every bag awaiting payment can be reached from the till.

WHAT WENT WRONG

`what_is_waiting` answers from the whole list - "194 dispensary sales waiting
to be settled" - and the table under it drew twenty. The other hundred and
seventy-four were not reachable: no scroll, no next page, and a search box
that needs the name of a bag the cashier cannot see. "Show all" fetched two
hundred rows with their tenders to draw twenty of them, and was still a wall
at the two hundred and first, because `list_sales` caps there.

So the screen told a counter the sale existed and gave them no way to open
it. That is the dispensary's report that a sale "sometimes does not appear in
the awaiting payments queue": it had not gone anywhere, it was never on the
page.

WHAT HOLDS IT NOW

`list_sales` takes an offset and the till walks it, saying where in the list
the page sits - "21-40 of 194" - because two arrows into an unknown length
cannot tell a cashier whether the bag is one page back or nine.

AND THE TOTAL IS NEVER PAGED. `waiting` answers for the whole list while the
rows are a page of it. A total that moved with the page would be the figure
that is wrong and claims to be complete, which is the fault `what_is_waiting`
exists to end.

Run: python qa/a-waiting-bag-can-be-reached.py [--plant]
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ROUTER = ROOT / "backend" / "app" / "routers" / "pos_router.py"
TILL = ROOT / "frontend" / "src" / "pages" / "POS.tsx"

sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "a-waiting-bag.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")

#: More than one page, so paging is actually exercised.
BAGS = 47
PAGE = 20


def _read(path: Path) -> str:
    return path.open(encoding="utf-8", newline="").read()


def _behaviour() -> list[str]:
    from app import tenancy                                       # noqa: E402
    from app.database import Base, engine, SessionLocal           # noqa: E402
    from app.models import Branch, Pharmacy, Sale, User           # noqa: E402
    from app.routers.pos_router import list_sales                 # noqa: E402

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    tenancy.stamp(db)
    tenancy.set_current_pharmacy(1)
    db.add(Pharmacy(id=1, name="Guard Pharmacy")); db.flush()
    db.add(Branch(id=1, pharmacy_id=1, code="GRD", name="Guard Branch"))
    db.flush()
    user = User(id=1, pharmacy_id=1, branch_id=1, username="guard",
                full_name="Guard Cashier", role="cashier",
                password_hash="x", active=True)
    db.add(user)
    start = datetime(2026, 12, 1, 8, 0, 0)
    for n in range(BAGS):
        db.add(Sale(sale_number=f"GRDBAG{n:03d}", pharmacy_id=1, branch_id=1,
                    cashier_id=1, subtotal=10.0, vat_amount=0.0, total=10.0,
                    status="pending", payment_method="cash",
                    created_at=start + timedelta(minutes=n)))
    db.commit()

    out: list[str] = []

    def page(n: int):
        return list_sales(status="pending,part_paid", limit=PAGE,
                          offset=n * PAGE, db=db, _=user)

    first, second, third = page(0), page(1), page(2)
    if len(first) != PAGE:
        out.append(f"the first page is {len(first)} bags, not {PAGE}")
    if len(second) != PAGE:
        out.append(f"the second page is {len(second)} bags, not {PAGE} - the "
                   f"offset is not reaching the query, so every page draws "
                   f"the newest twenty and the older bags cannot be opened "
                   f"at all")
    if len(third) != BAGS - 2 * PAGE:
        out.append(f"the last page is {len(third)} bags, not {BAGS - 2 * PAGE}")

    # NO BAG ON TWO PAGES AND NONE MISSED. Paging an unordered query is how a
    # row appears twice and another never appears at all - and the one that
    # never appears is the sale somebody is standing at the counter for.
    seen = [s.sale_number for s in first + second + third]
    if len(set(seen)) != len(seen):
        out.append("a bag appears on more than one page, so the list is "
                   "being paged without a stable order")
    if len(set(seen)) != BAGS:
        out.append(f"paging reaches {len(set(seen))} of {BAGS} bags - the "
                   f"rest cannot be opened from the till at all")

    # AND IT WALKS BACKWARDS THROUGH TIME, which is what Older has to mean.
    if first and second and first[-1].created_at < second[0].created_at:
        out.append("the second page is NEWER than the first, so Older walks "
                   "the wrong way")

    # A PAGE PAST THE END IS EMPTY, NOT AN ERROR. The till steps back off it;
    # a 500 there would be a blank table with no way to tell "nothing here"
    # from "it failed".
    try:
        if page(9):
            out.append("a page past the end of the list returns rows")
    except Exception as exc:
        out.append(f"a page past the end of the list raised "
                   f"{type(exc).__name__}, which the till shows as a fault")
    db.close()
    return out


def faults() -> list[str]:
    out: list[str] = []
    router = _read(ROUTER)
    if "offset: int = 0," not in router:
        out.append("list_sales takes no offset, so the till can only ever ask "
                   "for the newest page and the bags behind it are unreachable")
    if ".offset(max(0, offset))" not in router:
        out.append("the offset never reaches the query, so every page returns "
                   "the same newest rows")
    if "offset=offset, db=db, _=user" not in router:
        out.append("the counter endpoint does not pass the page through, so "
                   "the till asks for a page and is given the first one")

    till = _read(TILL)
    if "`&offset=${pendingPage * PENDING_PAGE}`" not in till:
        out.append("the till never asks for a page, so the pager moves a "
                   "number on screen and fetches the same rows")
    if "const paging = !showAllPending && !pendingQ.trim();" not in till:
        out.append("the till applies its page while searching or showing "
                   "all, so a search skips its first twenty answers - which "
                   "reads as 'that sale is not here'")
    # WHERE YOU ARE, IN WORDS. Two arrows into an unknown length cannot tell a
    # cashier whether the bag they want is one page back or nine.
    # AND IT HAS TO BE ON THE TAB THAT HOLDS THE LIST.
    #
    # It was built onto the Till tab, which carries the summary sentence
    # about what is waiting and no rows at all - so the controls were drawn
    # where there was nothing to page, and the one screen that lists the bags
    # had none. Shipped that way and reported within the hour: "i'm still not
    # seeing pagination here". The strapline reads `tab === "till"` quite
    # correctly and the condition was copied without checking which tab holds
    # the table.
    #
    # `pos-pending` is the pane the table is in, so the pager has to appear
    # after it in the source.
    pane = till.split('className="card pos-pending"')
    if len(pane) < 2:
        out.append("the awaiting-payment pane is not where this guard can "
                   "read it - `pos-pending` has gone")
    elif "till-pager" not in pane[1]:
        out.append("the pager is not on the tab that lists the bags, so it "
                   "is drawn where there is nothing to page and absent from "
                   "the screen somebody is looking at")

    if "of {waiting.count}" not in till:
        out.append("the pager does not say where in the list the page sits, "
                   "so Older and Newer are arrows into an unknown length")
    # AND THE TOTAL IS NEVER THE PAGE'S.
    if "waiting ? waiting.count : pending.length" not in till:
        out.append("the strapline counts the page rather than the whole "
                   "list, which is the figure that is wrong and claims to be "
                   "complete")
    out.extend(_behaviour())
    return out


PLANTS = [
    (ROUTER, ".offset(max(0, offset))", ".offset(0)",
     "the offset stops reaching the query",
     "offset never reaches the query"),
    (ROUTER, "offset=offset, db=db, _=user", "db=db, _=user",
     "the counter stops passing the page through",
     "does not pass the page through"),
    (TILL, "`&offset=${pendingPage * PENDING_PAGE}`", '""',
     "the till stops asking for a page",
     "never asks for a page"),
    (TILL, "const paging = !showAllPending && !pendingQ.trim();",
     "const paging = true;",
     "a search is given a page offset",
     "applies its page while searching"),
    (TILL, "of {waiting.count}", "of many",
     "the pager stops saying where in the list it is",
     "does not say where in the list"),
]


def plant() -> int:
    bad = 0
    for path, find, hurt_with, label, must_say in PLANTS:
        original = _read(path)
        if find not in original:
            print(f"  CANNOT PLANT {label}: the source has moved on")
            bad += 1
            continue
        try:
            path.open("w", encoding="utf-8", newline="").write(
                original.replace(find, hurt_with, 1))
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
        print("PASS: every bag awaiting payment can be reached, each on one "
              "page only, and the total is the list's and not the page's.")
    raise SystemExit(1 if problems else 0)
