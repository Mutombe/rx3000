# -*- coding: utf-8 -*-
"""What a drawer should hold is for whoever checks it, not whoever counts it.

WHAT WENT WRONG

The Cash Office screen opens with a row of tiles:

    OPENING FLOAT   CASH TAKINGS   MOBILE MONEY   CARD   MEDICAL AID   TRANSACTIONS

and directly underneath them is the box the operator types their count into.
Float plus cash takings IS what the drawer should hold. So the answer was in
the largest type on the page, six inches above the question.

Photographed at Chinamano on 19 December 2026: the tiles read a $100 float
and $362 of cash takings, and the denomination boxes below - four hundreds,
a fifty, a ten, a two - came to $462.00 exactly. Reported as "apparently
cashiers can use them to cheat". The person signed in was a pharmacist, so
this was never only about cashiers.

`CashUp` had the principle written down the whole time:

    "a control that relies on the front end choosing not to display
     something it was given is not a control, it is an honour system with
     extra steps."

`get_current` honours it - it withholds `expected_cash` until a count is
committed, reasoning that what is left "tells you nothing about what should
be in the drawer". That is true of the float and the clock, and false of
`/shifts/{id}/takings`, which is a DIFFERENT ROUTE and was open to anybody
signed in. Hiding the tiles alone would have left that route answering.

WHO MAY SEE IT

`cash.reconcile` - admin, manager, accountant. The people who CHECK a
drawer. `cash.count` is everyone and is untouched: the operator still puts
their hands on the money and types what is there, which is the whole job.

WHAT IS CHECKED, by calling the endpoints as each role

  takings          refused to a cashier and to a pharmacist, served to a
                   manager. This is the control; the tiles are its echo.
  the open shift   a cashier is still told their drawer is OPEN - the till
                   reads this to decide whether it may take money, and a
                   refusal would read as a closed till - but the money
                   totals on it come back blank.
  a manager        sees the figures, or the cash office cannot be done.
  the screen       does not render the tiles without the capability, and
                   does not ASK for takings it may not have.

Run: python qa/a-drawer-is-counted-without-being-told-the-answer.py [--plant]
"""
from __future__ import annotations

import atexit
import os
import pathlib
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta

ROOT = pathlib.Path(__file__).resolve().parents[1]
SHIFTS = ROOT / "backend" / "app" / "routers" / "shifts_router.py"
SCREEN = ROOT / "frontend" / "src" / "pages" / "Shifts.tsx"
sys.path.insert(0, str(ROOT / "backend"))

SCRATCH = (pathlib.Path(tempfile.gettempdir())
           / f"a-drawer-counted-blind-{os.getpid()}.sqlite")
if SCRATCH.exists():
    SCRATCH.unlink()


def _sweep_up() -> None:
    try:
        SCRATCH.unlink(missing_ok=True)
    except OSError:
        pass


atexit.register(_sweep_up)
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")


def faults() -> list[str]:
    from fastapi import HTTPException
    from app import branch_scope, models, tenancy
    from app.database import Base, SessionLocal, engine
    from app import auth
    from app.routers import shifts_router as sr
    from app.services import permissions

    Base.metadata.create_all(engine)
    bad: list[str] = []

    with tenancy.unscoped(), branch_scope.every_branch():
        db = SessionLocal()
        tenancy.stamp(db)
        branch_scope.stamp(db)
        shop = models.Pharmacy(name="Guard Pharmacy")
        db.add(shop)
        db.flush()
        who = {}
        for role in ("cashier", "pharmacist", "manager", "admin",
                     "accountant"):
            u = models.User(username=f"g-{role}", full_name=f"A {role}",
                            password_hash="x", role=role,
                            pharmacy_id=shop.id)
            db.add(u)
            who[role] = u
        db.flush()
        shift = models.Shift(user_id=who["cashier"].id, pharmacy_id=shop.id,
                             opened_at=datetime.utcnow() - timedelta(hours=3),
                             opening_float=100.0, status="open")
        db.add(shift)
        db.flush()
        # REAL MONEY ON IT. With no sales every total is 0.00 and blanking
        # them is indistinguishable from not blanking them - the first
        # version of this guard passed with the protection planted out.
        for n, (method, amount) in enumerate((("card", 282.0),
                                              ("medical_aid", 40.0),
                                              ("cash", 362.0)), start=1):
            sale = models.Sale(sale_number=f"GUARD-{n}",
                               pharmacy_id=shop.id,
                               cashier_id=who["cashier"].id,
                               shift_id=shift.id, total=amount,
                               payment_method=method, status="paid",
                               created_at=datetime.utcnow())
            db.add(sale)
        db.flush()
        db.expire_all()
        shift = db.get(models.Shift, shift.id)

        # ---- the control: who may read what the drawer should hold -------
        may = {"admin", "manager", "accountant"}
        for role, user in who.items():
            allowed = permissions.check(db, user, "cash.reconcile")["allowed"]
            if allowed != (role in may):
                bad.append(f"cash.reconcile is {'' if allowed else 'not '}"
                           f"granted to {role}, which is not the rule: it is "
                           f"for whoever CHECKS a drawer.")
            # THE GATE, CALLED - NOT THE HANDLER.
            #
            # `takings(shift.id, db, user)` runs the function body with the
            # user sitting in the `_` slot and the `Depends` never resolved,
            # because Depends is the framework's and not Python's. It served
            # everybody and the guard reported a hole that was not there.
            # So the dependency the route is declared with is built and
            # called, which is the thing that actually decides.
            try:
                auth.requires("cash.reconcile")(user=user, db=db)
                served = True
            except HTTPException:
                served = False
            if served and role not in may:
                bad.append(
                    f"a {role} was served /shifts/{{id}}/takings. Cash "
                    f"takings plus the opening float is what the drawer "
                    f"should hold, so the count is no longer independent of "
                    f"the figure it is checked against.")
            if not served and role in may:
                bad.append(f"a {role} was refused the takings, so the cash "
                           f"office cannot be done.")

        # AND THAT THE ROUTE IS ACTUALLY DECLARED WITH IT. The check above
        # proves the gate refuses the right people; this proves the takings
        # route is still wired to it. Neither is worth anything alone.
        import inspect
        wiring = inspect.getsource(sr.takings)
        if 'auth.requires("cash.reconcile")' not in wiring:
            bad.append(
                "the takings route no longer depends on cash.reconcile, so "
                "the count is no longer independent of the figure it is "
                "checked against - whatever the gate would have said.")

        # ---- but the till still learns its drawer is open ----------------
        for role in ("cashier", "manager"):
            got = sr.get_current(db, who[role])
            if role == "cashier":
                if got is None:
                    bad.append(
                        "a cashier is no longer told their drawer is open. "
                        "The till reads this to decide whether it may take "
                        "money, so a refusal here reads as a closed till.")
                else:
                    if got.card_total:
                        bad.append("a cashier is still sent the card total "
                                   "on the open shift.")
                    if got.medical_aid_total:
                        bad.append("a cashier is still sent the medical aid "
                                   "total on the open shift.")
                    if got.expected_cash is not None:
                        bad.append("a cashier is sent the expected cash "
                                   "outright, which ends the blind count.")
        db.rollback()

    # ---- and the screen does not render what it may not have ------------
    page = SCREEN.open(encoding="utf-8", newline="").read()
    if 'can("cash.reconcile")' not in page:
        bad.append("the Cash Office screen no longer asks who may reconcile.")
    # NAMED BY WHAT IT WRAPS. A bare "{mayReconcile && (" is also how the
    # two money TABLES below are wrapped, so the check passed with the tiles
    # themselves ungated - it was reading the wrong guard of the two.
    tiles = page.find('<div className="stat-six">')
    before = page[max(0, tiles - 240):tiles] if tiles >= 0 else ""
    if tiles < 0 or "mayReconcile &&" not in before:
        bad.append(
            "the tile row is rendered for everybody again, so the answer is "
            "back in the largest type on the page, above the box the count "
            "is typed into.")
    tables = page.find("{mayReconcile && (<>")
    if tables < 0:
        bad.append(
            "the money tables below the count are rendered for everybody. "
            "Gating the tiles alone moves the answer six inches down the "
            "page: takings by currency is cash per drawer.")
    if "shift && mayReconcile" not in page:
        bad.append(
            "the screen asks for takings it may not have, so a cashier "
            "doing nothing wrong is shown a red refusal.")
    return bad


PLANTS = [
    (SHIFTS,
     '''            _: User = Depends(auth.requires("cash.reconcile"))):''',
     '''            _: User = Depends(get_current_user)):''',
     "the takings route is open to anybody signed in",
     "no longer independent of the figure"),
    (SHIFTS,
     '''        if not permissions.check(db, user, "cash.reconcile")["allowed"]:
            shift.card_total = 0.0''',
     '''        if False:
            shift.card_total = 0.0''',
     "the open shift carries its money totals to everybody",
     "still sent the card total"),
    (SCREEN,
     '''          {mayReconcile && (
          <div className="stat-six">''',
     '''          {true && (
          <div className="stat-six">''',
     "the tiles come back for everybody",
     "back in the largest type"),
]


def plant() -> int:
    bad = 0
    for path, find, hurt_with, label, must_say in PLANTS:
        original = path.open(encoding="utf-8", newline="").read()
        needle, hurt = find, hurt_with
        if needle not in original and "\r\n" in original:
            needle = needle.replace("\n", "\r\n")
            hurt = hurt.replace("\n", "\r\n")
        if needle not in original:
            print(f"  CANNOT PLANT {label}: the source has moved on")
            bad += 1
            continue
        try:
            path.open("w", encoding="utf-8", newline="").write(
                original.replace(needle, hurt, 1))
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            env.pop("DATABASE_URL", None)
            done = subprocess.run(
                [sys.executable, "-E", str(pathlib.Path(__file__))],
                capture_output=True, text=True, env=env)
            said = done.stdout + done.stderr
            if done.returncode == 0:
                print(f"  MISSED  {label}")
                bad += 1
            elif must_say not in said:
                print(f"  CAUGHT BUT SAID THE WRONG THING  {label}")
                print("    " + said.strip().replace("\n", "\n    ")[:700])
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
        print("PASS: what a drawer should hold is served to whoever checks "
              "it and withheld from whoever counts it, on the server and on "
              "the screen.")
    raise SystemExit(1 if problems else 0)
