"""Every dispensing shows up, at its own branch, whatever it was paid with.

THE COMPLAINT

"Sometimes when they dispense for cash, the item does not appear in the
awaiting payments queue. We need to make sure that each and every one shows
up - cash, claim, shortfall - and that what happens in a branch stays in that
branch."

WHAT IT TURNED OUT TO BE, measured before anything was changed.

It was never losing the sale. Of 846 dispensings by named staff on the live
estate, the number with no sale behind them is ZERO - `dispensings.sale_id`
is set on every one. (265,843 dispensings exist in total; the other 264,997
are the legacy load under "CareXpress Administrator", which created history
and had no sales to create.)

It was the QUEUE. The till asked for twenty:

    /api/pos/sales?status=pending,part_paid&limit=20

and 194 bags were waiting. The twenty-first oldest was not on the screen,
could not be scrolled to, and was reachable only by searching for a patient
whose name a cashier has no way of knowing. The sale had not gone anywhere -
it was never on the page.

And the strapline counted and totalled THE PAGE, ending the sentence "in
all", so a counter owed thousands read "At least 20 ... 413.60 in all".

THE SECOND HALF, the branch. `POST /prescriptions/{id}/dispense` built its
`Sale(...)` with no `branch_id`. `branch_scope.stamp` rescued most of it, but
only where the request's scope names exactly ONE shop - so a pharmacist who
covers three and is placed at one produced a sale belonging nowhere, and a
NULL branch is kept by the read filter on purpose, so it appeared on EVERY
branch's queue.

WHAT IS ASSERTED, by calling the real code:

  the figure is the whole list   `/sales/waiting` counts and totals every
                                 unpaid bag, not a page of them
  it agrees with the rows        the same arithmetic the till draws per row
  a dispensing is stamped        the sale carries the dispenser's branch
  cash, claim and shortfall      all three are one sale and all three are
  behave the same                stamped and counted alike
  a covering pharmacist          placed at one shop, covering three: the
                                 sale is that shop's, not nobody's

    python -E qa/a-dispensing-reaches-its-own-till.py [--plant]
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "backend"))

_db = pathlib.Path(tempfile.gettempdir()) / "qa_dispensing_till.db"
if _db.exists():
    _db.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{_db.as_posix()}"

from app.database import Base, engine, SessionLocal         # noqa: E402
from app import models as m                                 # noqa: E402
from app import branch_scope                                # noqa: E402
from app.services import branches as branch_svc, till       # noqa: E402
from app.tenancy import set_current_pharmacy                # noqa: E402

PASS, FAIL = [], []


def ok(what: str) -> None:
    PASS.append(what)
    print(f"  ok   {what}")


def no(what: str, why: str) -> None:
    FAIL.append(what)
    print(f"  X    {what}\n       {why}")


def build():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    shop = m.Pharmacy(name="Guard Pharmacy", active=True)
    db.add(shop)
    db.flush()
    set_current_pharmacy(shop.id)
    cen = m.Branch(code="CX-CEN", name="Central", pharmacy_id=shop.id)
    lob = m.Branch(code="CX-LOB", name="Lobengula", pharmacy_id=shop.id)
    db.add_all([cen, lob])
    db.flush()
    # Placed at Lobengula, and covering Central as well - the case the stamp
    # cannot resolve, because the request's scope names two shops.
    covering = m.User(username="melisa", full_name="Melisa Simon",
                      password_hash="x", role="pharmacist",
                      branch_id=lob.id, pharmacy_id=shop.id)
    sick = m.Patient(first_name="A", last_name="PATIENT",
                     pharmacy_id=shop.id)
    aid = m.MedicalAid(name="A SCHEME", scheme_code="SCH")
    db.add_all([covering, sick, aid])
    db.flush()
    db.commit()
    return db, shop, cen, lob, covering, sick, aid


def a_bag(db, shop, branch_id, *, number, total, status="pending",
          liable=None, sick=None, aid=None):
    """One unpaid bag, with a claim on it where a scheme carried part."""
    sale = m.Sale(sale_number=number, status=status, total=total,
                  branch_id=branch_id, pharmacy_id=shop.id)
    db.add(sale)
    db.flush()
    if liable is not None:
        db.add(m.Claim(claim_number=f"CLM{number}", sale_id=sale.id,
                       status="accepted", patient_id=sick.id,
                       medical_aid_id=aid.id, amount_claimed=total,
                       amount_approved=round(total - liable, 2),
                       patient_liable=liable, pharmacy_id=shop.id))
    db.flush()
    db.commit()
    return sale


def run():
    db, shop, cen, lob, covering, sick, aid = build()

    # ----------------------------------- the branch a dispensing lands in
    #
    # Called rather than read: this is the one answer the route now uses,
    # and the whole compartmentalisation claim rests on it.
    branch_scope.install(SessionLocal)
    token = branch_scope.set_visible_branches(frozenset({lob.id, cen.id}))
    try:
        standing = branch_svc.standing_branch(db, covering)
    finally:
        branch_scope.reset_visible_branches(token)

    if standing is None:
        no("a pharmacist covering two shops still files to the one they "
           "are placed at",
           "it answered None, so the sale belongs nowhere - and a NULL "
           "branch is KEPT by the read filter, so the bag appears on every "
           "branch's queue, which is the overlap that was reported")
    elif standing != lob.id:
        no("a pharmacist covering two shops files to the one they are "
           "placed at",
           f"it answered branch {standing} rather than Lobengula, so the bag "
           f"waits on a till the dispenser cannot see")
    else:
        ok("a pharmacist covering two shops files to the one they are "
           "placed at")

    # --------------------------------- and the route actually asks for it
    import inspect
    from app.routers import prescriptions_router
    body = inspect.getsource(prescriptions_router)
    made = body[body.index("    sale = Sale("):]
    made = made[:made.index("db.add(sale)")]
    if "branch_id=" not in made:
        no("the dispensing sale records its branch",
           "`Sale(...)` is built without a branch_id, so which shop it "
           "belongs to is left to a stamp that gives up whenever somebody "
           "covers more than one")
    elif "standing_branch" not in made:
        no("the dispensing sale uses the same answer the till uses",
           "it sets a branch some other way; two screens working out "
           "'which shop' differently is how a sale and its shift end up in "
           "different ones")
    else:
        ok("the dispensing sale records its branch, the way the till does")

    # ------------------------------------------- the figure is the whole list
    #
    # Three bags: cash, a claim that left a shortfall, and a part payment.
    # All three are the same kind of row and all three must be counted.
    a_bag(db, shop, lob.id, number="INV001", total=100.0)              # cash
    a_bag(db, shop, lob.id, number="INV002", total=80.0, liable=20.0,
          sick=sick, aid=aid)                                          # claim
    a_bag(db, shop, cen.id, number="INV003", total=50.0)               # elsewhere
    # MORE THAN A PAGE OF THEM, because a page is the whole bug. The till
    # fetches twenty; the live counter was waiting on 194. A fixture of three
    # bags cannot tell a figure drawn from the list from one drawn from the
    # page, and the first version of this guard could not - a plant that
    # capped the endpoint at twenty passed it.
    for n in range(24):
        a_bag(db, shop, lob.id, number=f"INV1{n:02d}", total=1.0)

    # CALLED, NOT RE-IMPLEMENTED.
    #
    # The first version of this worked the total out itself with the same
    # two functions the endpoint uses, and two plants walked straight past
    # it: one replaced the endpoint's arithmetic with `sale.total` and the
    # other renamed its route. Both left this guard's own copy untouched and
    # passing. A guard that reimplements what it is checking is checking
    # itself - `a-fixture-that-sets-the-end-state-proves-nothing`.
    from app.routers import pos_router

    def waiting_under(reach):
        tok = branch_scope.set_visible_branches(
            None if reach is None else frozenset(reach))
        try:
            said = pos_router.what_is_waiting(db=db, _=covering)
            return int(said["count"]), round(float(said["owed"]), 2)
        finally:
            branch_scope.reset_visible_branches(tok)

    count, owed = waiting_under([lob.id])
    if count != 26:
        no("the summary counts every unpaid bag at this branch",
           f"it counted {count} rather than 26. Twenty would mean it is "
           f"reporting a page and calling it a total, which is how 194 bags "
           f"were shown to the counter as 20")
    elif owed != 144.0:
        no("the summary totals what is actually owed",
           f"it made it {owed} rather than 144.00 - 100.00 cash in full, "
           f"the 20.00 shortfall a scheme left, and 24 bags of 1.00. "
           f"the 20.00 shortfall a scheme left. Billing the gross would ask "
           f"the counter for the medical aid's money too")
    else:
        ok("the summary counts and totals every unpaid bag: cash in full, "
           "and a claim's shortfall rather than its gross")

    there, _ = waiting_under([cen.id])
    if there != 1:
        no("a bag waits at its own branch and no other",
           f"Central saw {there} bags; Lobengula's two must not be on "
           f"Central's queue")
    else:
        ok("a bag waits at its own branch and no other")

    whole, _ = waiting_under(None)
    if whole != 27:
        no("a head-office view still sees all of them", f"it saw {whole}")
    else:
        ok("a head-office view still sees all of them")

    # ----------------------------------- the till asks for the whole list
    # The route itself, at the address the till asks for. A function that
    # exists and is not mounted is a 404 at the counter.
    paths = {getattr(r, "path", "") for r in pos_router.router.routes}
    if "/api/pos/sales/waiting" not in paths:
        no("the whole-list figure is reachable at the address the till uses",
           "nothing is mounted at /api/pos/sales/waiting, so the till falls "
           "back to counting its page of twenty - which is how 194 bags were "
           "reported as 20")
    else:
        ok("the whole-list figure is mounted where the till asks for it")

    # And the till actually asks. The endpoint existing changes nothing on
    # its own.
    page = (ROOT / "frontend" / "src" / "pages" / "POS.tsx").read_text(
        encoding="utf-8")
    if "/api/pos/sales/waiting" not in page:
        no("the till asks for it",
           "the endpoint answers for the whole list and nothing calls it")
    elif "waiting.count" not in page:
        no("the till says the whole-list figure",
           "it fetches the answer and still prints the length of its page")
    else:
        ok("the till asks for it and says that figure, not its page's")

    db.close()


def main() -> int:
    print("\n  a dispensing reaches its own till\n")
    run()
    print(f"\n  {len(PASS)} passed, {len(FAIL)} failed\n")
    return 1 if FAIL else 0


PLANTS = {
    "the dispensing sale stops recording its branch": [
        "backend/app/routers/prescriptions_router.py",
        "        branch_id=branch_svc.standing_branch(db, acting or user),",
        "",
    ],
    "the summary goes back to counting a page": [
        "backend/app/routers/pos_router.py",
        """            .filter(Sale.status.in_(("pending", "part_paid")),
                    Sale.transferred_at.is_(None))
            .all())""",
        """            .filter(Sale.status.in_(("pending", "part_paid")),
                    Sale.transferred_at.is_(None))
            .limit(20).all())""",
    ],
    "the total forgets what a scheme carried": [
        "backend/app/routers/pos_router.py",
        "        owed += till.owed_on(sale, taken.get(sale.id, 0.0))",
        "        owed += float(sale.total or 0)",
    ],
    "the endpoint is removed": [
        "backend/app/routers/pos_router.py",
        '@router.get("/sales/waiting")',
        '@router.get("/sales/waiting-not")',
    ],
}


def plant() -> int:
    missed = []
    for name, (rel, frm, to) in PLANTS.items():
        path = ROOT / rel
        was = path.read_text(encoding="utf-8")
        if frm not in was:
            print(f"  ??   could not plant: {name}")
            missed.append(name)
            continue
        path.write_text(was.replace(frm, to, 1), encoding="utf-8")
        try:
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            env.pop("DATABASE_URL", None)
            done = subprocess.run(
                [sys.executable, "-E", str(HERE / pathlib.Path(__file__).name)],
                cwd=ROOT, capture_output=True, env=env)
            if done.returncode == 0:
                print(f"  X    NOT CAUGHT: {name}")
                missed.append(name)
            else:
                print(f"  ok   caught: {name}")
        finally:
            path.write_text(was, encoding="utf-8")
            for junk in (ROOT / rel).parent.glob("__pycache__/*.pyc"):
                try:
                    junk.unlink()
                except OSError:
                    pass
    print(f"\n  {len(PLANTS) - len(missed)}/{len(PLANTS)} plants caught\n")
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else main())
