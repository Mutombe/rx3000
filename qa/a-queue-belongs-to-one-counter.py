# -*- coding: utf-8 -*-
"""A dispenser at one shop is not shown another shop's waiting work.

WHAT THIS IS ABOUT

`branch_scope.install` filters every ORM query on a model in
`branch_scoped_models`, and that is what makes a forgotten `WHERE` harmless
across sixty routers. The dispensary worklist is outside it and cannot be
inside it: it is built from `Prescription` and `PrescriptionItem`, and a
prescription HAS no branch column. There is nothing for the automatic filter
to filter on.

So the whole dispensary queue answered group-wide, to everybody. Measured on
the two-branch tenant before the fix: a session scoped to Bulawayo alone was
served all 456 of Central Ave's waiting lines, while the till's
awaiting-payment list in the next panel correctly returned 0 - same session,
same scope, one screen honouring it because `Sale` carries the column and one
unable to.

The only honest link from a waiting script to a counter is `started_by_id`,
the dispenser who captured it, and through them their branch. That is the
rule `worklist.started_here` implements and this guard holds in place.

WHAT IS ASSERTED

    the queue narrows          a line captured at one branch is not served to
                               a session scoped to the other
    the badge agrees           `pending_count` and `pending()` must return the
                               same number. They do NOT share a query -
                               `pending()` rebuilds the filter inline - so
                               scoping one and not the other is a live
                               possibility, and it HAPPENED during this fix:
                               the badge went to 134 while the panel still
                               showed 456
    nothing vanishes           a script nobody can place - no starter, or a
                               starter in no branch - stays visible rather
                               than disappearing from every console. A
                               prescription nobody can see is a patient
                               nobody serves
    unscoped still sees all    the owner, head office and anybody not placed
                               in a branch keep the group view they had

    python -E qa/a-queue-belongs-to-one-counter.py [--plant]
"""
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRATCH = pathlib.Path(tempfile.gettempdir()) / "rx-one-counter.db"
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))

if SCRATCH.exists():
    SCRATCH.unlink()

from app import branch_scope, models, tenancy                # noqa: E402
from app.database import Base, SessionLocal, engine          # noqa: E402
from app.services import worklist                            # noqa: E402

Base.metadata.create_all(engine)


def build():
    """One shop, two branches, and a waiting line captured at each.

    Plus a third line nobody can place, because that is the case the fix is
    allowed to get wrong in only one direction.
    """
    db = SessionLocal()
    with tenancy.unscoped(), branch_scope.every_branch():
        shop = models.Pharmacy(name="Guard Group")
        db.add(shop)
        db.flush()
        tenancy.stamp(db)
        tenancy.set_current_pharmacy(shop.id)

        here = models.Branch(name="Avondale", code="AVO", pharmacy_id=shop.id)
        there = models.Branch(name="Borrowdale", code="BOR",
                              pharmacy_id=shop.id)
        db.add_all([here, there])
        db.flush()

        mine = models.User(username="avo-disp", full_name="At Avondale",
                           role="pharmacist", password_hash="x",
                           pharmacy_id=shop.id, branch_id=here.id)
        theirs = models.User(username="bor-disp", full_name="At Borrowdale",
                             role="pharmacist", password_hash="x",
                             pharmacy_id=shop.id, branch_id=there.id)
        # Nobody has placed this one - head office, or a locum.
        nowhere = models.User(username="hq", full_name="At head office",
                              role="manager", password_hash="x",
                              pharmacy_id=shop.id, branch_id=None)
        drug = models.Product(name="METFORMIN 500MG TABS", units_per_pack=30,
                              cost_price=2.0, unit_price=3.0,
                              quantity_on_hand=100, pharmacy_id=shop.id)
        who = models.Patient(first_name="Ada", last_name="Mhlanga",
                             pharmacy_id=shop.id)
        db.add_all([mine, theirs, nowhere, drug, who])
        db.flush()

        def script(started_by, rx):
            rx_row = models.Prescription(
                patient_id=who.id, rx_number=rx, status="active",
                started_by_id=started_by, pharmacy_id=shop.id)
            db.add(rx_row)
            db.flush()
            db.add(models.PrescriptionItem(
                prescription_id=rx_row.id, product_id=drug.id, quantity=30,
                not_dispensed=False, pharmacy_id=shop.id))
            db.flush()

        script(mine.id, "RX-AVO-1")
        script(theirs.id, "RX-BOR-1")
        script(nowhere.id, "RX-HQ-1")
        script(None, "RX-IMPORTED-1")
        db.commit()
    return db, here, there


def ask(db, scope):
    """What a session with this scope is served: (panel total, badge)."""
    token = branch_scope.set_visible_branches(scope)
    try:
        db.expire_all()
        _rows, total, _every = worklist.pending(db)
        return total, worklist.pending_count(db)
    finally:
        branch_scope.reset_visible_branches(token)


def faults() -> list[str]:
    bad: list[str] = []
    db, here, there = build()

    everything, every_badge = ask(db, None)
    at_here, here_badge = ask(db, frozenset({here.id}))
    at_there, there_badge = ask(db, frozenset({there.id}))

    # Four lines exist: one Avondale, one Borrowdale, one head office, one
    # imported. The last two are placeable nowhere and show everywhere, so
    # each branch should see its own plus those two.
    if everything != 4:
        bad.append(f"unscoped sees {everything} of 4 waiting lines - the "
                   f"group view must not narrow")
    if at_here != 3:
        bad.append(f"a session scoped to Avondale sees {at_here} lines, not "
                   f"3 (its own, plus the two nobody can place)")
    if at_there != 3:
        bad.append(f"a session scoped to Borrowdale sees {at_there} lines, "
                   f"not 3")
    if at_here == everything and at_there == everything:
        bad.append("both branches see the whole group - the queue is not "
                   "narrowed at all, which is the leak this guard exists for")

    # THE BADGE AND THE PANEL. They do not share a query, and during this fix
    # they disagreed 134 against 456.
    for label, total, badge in (("unscoped", everything, every_badge),
                                ("Avondale", at_here, here_badge),
                                ("Borrowdale", at_there, there_badge)):
        if total != badge:
            bad.append(f"{label}: the tab says {badge} and the panel lists "
                       f"{total} - a number nothing below it explains")

    # NOTHING VANISHES. The unplaceable pair must be in BOTH branch views, so
    # a stricter rule that simply hides them is caught here rather than in a
    # month when somebody asks where a script went.
    token = branch_scope.set_visible_branches(frozenset({here.id}))
    try:
        db.expire_all()
        rows, _total, _every = worklist.pending(db)
        seen = {r.get("rx_number") for r in rows}
    finally:
        branch_scope.reset_visible_branches(token)
    for rx in ("RX-HQ-1", "RX-IMPORTED-1"):
        if rx not in seen:
            bad.append(f"{rx} is on no branch's console: a script nobody can "
                       f"place must stay visible, not disappear from every "
                       f"queue in the group")
    if "RX-BOR-1" in seen:
        bad.append("Borrowdale's own script is served to Avondale - this is "
                   "the leak itself")

    return bad


def report(bad: list[str]) -> int:
    print("\n  a queue belongs to one counter\n")
    if not bad:
        print("  ok   each branch sees its own waiting work, and the tab "
              "agrees with the panel")
        print("  ok   a script nobody can place stays visible to everybody\n")
        print("  1 passed, 0 failed\n")
        return 0
    for line in bad:
        print(f"  X    {line}")
    print(f"\n  0 passed, {len(bad)} failed\n")
    return 1


#: Per `a-plant-needs-a-fresh-process`, each re-check runs in a subprocess
#: with bytecode off: this process has imported these modules already.
PLANTS = {
    "the queue stops narrowing at all (the original leak)": (
        "backend/app/services/worklist.py",
        """    reach = branch_scope.visible_branch_ids()
    if reach is None or branch_scope.is_unscoped():
        return None""",
        """    reach = branch_scope.visible_branch_ids()
    if reach is None or branch_scope.is_unscoped() or True:
        return None""",
    ),
    "only the badge is scoped, not the panel": (
        "backend/app/services/worklist.py",
        """    mine = started_here()
    if mine is not None:
        rows = rows.filter(mine)
    rows = rows.all()""",
        """    rows = rows.all()""",
    ),
    "unplaceable work is hidden instead of shown": (
        "backend/app/services/worklist.py",
        """    return or_(
        Prescription.started_by_id.is_(None),
        Prescription.started_by_id.in_(
            select(User.id).where(or_(User.branch_id.is_(None),
                                      User.branch_id.in_(reach)))
        ),
    )""",
        """    return Prescription.started_by_id.in_(
        select(User.id).where(User.branch_id.in_(reach)))""",
    ),
}


def plant() -> int:
    missed = []
    for name, (rel, old, new) in PLANTS.items():
        path = ROOT / rel
        was = path.read_text(encoding="utf-8")
        if old not in was:
            print(f"  ??   could not plant: {name}")
            missed.append(name)
            continue
        path.write_text(was.replace(old, new, 1), encoding="utf-8")
        try:
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            env.pop("DATABASE_URL", None)
            done = subprocess.run([sys.executable, "-E", str(__file__)],
                                  capture_output=True, text=True, env=env,
                                  cwd=str(ROOT))
            if done.returncode == 0:
                print(f"  X    NOT CAUGHT: {name}")
                missed.append(name)
            else:
                print(f"  ok   caught: {name}")
        finally:
            path.write_text(was, encoding="utf-8")
    print(f"\n  {len(PLANTS) - len(missed)}/{len(PLANTS)} plants caught\n")
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
