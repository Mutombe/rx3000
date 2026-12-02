"""One branch's debtors are its own, and a group account stays everybody's.

WHAT WAS WRONG

`CreditAccount` carried no `branch_id`, so a debtor belonged to the whole
pharmacy and every branch saw one list. On the live account that list was 416
rows, and 316 of them say where they came from in their own notes:

    Loaded from Debtors Age Analysis for Trading period 202609      316
    Debtors Age Analysis, trading period 202609, Care Xpress Cen    205

That is CENTRAL AVENUE's book, and Lobengula was being shown it. The
dispensary reported it as "the ones it has right now are not its own", which
was exactly right and could not be fixed by loading more rows: while every
branch shares one list, adding Lobengula's 60 would have given Lobengula 476
debtors instead of 416.

WHAT IS ASSERTED, by running queries under a real scope rather than by
reading the registry:

  a branch sees its own          a debtor stamped CX-LOB is invisible at
                                 CX-CEN and visible at CX-LOB
  NULL is the group              an unstamped debtor is visible EVERYWHERE,
                                 which is what keeps a head-office account
                                 billable, leaves single-shop pharmacies
                                 alone, and means nothing left a screen on
                                 the day the column shipped
  the registry agrees            `CreditAccount` is in `branch_scoped_models`,
                                 or the filter never runs at all
  unscoped still sees all        a head-office report is not a branch

    python -E qa/a-debtor-belongs-to-the-branch-that-keeps-it.py [--plant]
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

#: Its own file, per `a-guard-gets-its-own-database`.
_db = pathlib.Path(tempfile.gettempdir()) / "qa_debtor_branch.db"
if _db.exists():
    _db.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{_db.as_posix()}"

from app.database import Base, engine, SessionLocal          # noqa: E402
from app import models as m                                  # noqa: E402
from app import branch_scope                                 # noqa: E402
from app.tenancy import set_current_pharmacy                 # noqa: E402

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
    db.add_all([
        # Central's, as the live 316 are.
        m.CreditAccount(name="MARODZA, E", account_number="A6184",
                        branch_id=cen.id, pharmacy_id=shop.id, active=True),
        # Lobengula's, as the photographed book is. Note the SAME number
        # naming a DIFFERENT person, which is the live case: A6184 is
        # MARODZA at Central and STEEL BUILDING COMPANY on Lobengula's list.
        m.CreditAccount(name="STEEL BUILDING COMPANY",
                        account_number="A6184-LOB",
                        branch_id=lob.id, pharmacy_id=shop.id, active=True),
        # Nobody's in particular: a head-office account, and the shape of
        # every row written before the column existed.
        m.CreditAccount(name="ALLIANCE INSURANCE, AI",
                        account_number="A6666",
                        branch_id=None, pharmacy_id=shop.id, active=True),
    ])
    db.commit()
    return db, shop, cen, lob


def _migration_adds_it() -> bool:
    """Does `run_migrations` put `branch_id` on an existing debtor table?

    Built by hand in its own file, in the shape the live table had before
    this change, because that is the only way to exercise the path a database
    that already exists actually takes.
    """
    from sqlalchemy import create_engine, inspect, text
    from app.migrate import run_migrations

    old = pathlib.Path(tempfile.gettempdir()) / "qa_debtor_old_shape.db"
    if old.exists():
        old.unlink()
    engine_old = create_engine(f"sqlite:///{old.as_posix()}")
    with engine_old.begin() as conn:
        conn.execute(text(
            "CREATE TABLE credit_accounts ("
            " id INTEGER PRIMARY KEY,"
            " name VARCHAR(160) NOT NULL,"
            " account_number VARCHAR(30) NOT NULL,"
            " active BOOLEAN,"
            " pharmacy_id INTEGER)"))
    try:
        run_migrations(engine_old)
        cols = [c["name"] for c in
                inspect(engine_old).get_columns("credit_accounts")]
        return "branch_id" in cols
    except Exception as exc:                               # noqa: BLE001
        print(f"       (the migration raised: {type(exc).__name__}: {exc})")
        return False
    finally:
        engine_old.dispose()


def names_under(db, reach):
    """Every debtor a session with this reach can see.

    `set_visible_branches` hands back a context token rather than taking a
    reset, so the scope is put back by the token it gave.
    """
    token = branch_scope.set_visible_branches(
        None if reach is None else frozenset(reach))
    try:
        return {row.name for row in db.query(m.CreditAccount).all()}
    finally:
        branch_scope.reset_visible_branches(token)


def run():
    db, shop, cen, lob = build()
    branch_scope.install(SessionLocal)

    CENTRAL = "MARODZA, E"
    LOBENGULA = "STEEL BUILDING COMPANY"
    GROUP = "ALLIANCE INSURANCE, AI"

    # ----------------------------------- the path a LIVE database takes
    #
    # Everything below builds its schema from the model with `create_all`,
    # which is not what production does: those databases already exist and
    # are altered in place by `run_migrations`. A plant that deleted the
    # migration entry therefore sailed through the first version of this
    # guard - the model still had the column, so the guard still passed,
    # while the live estate would have gained nothing at all.
    #
    # So this one starts from a table shaped the way the live one was
    # BEFORE, and asserts the migration puts the column on it.
    if not _migration_adds_it():
        no("the migration adds the column to a database that already exists",
           "a fresh database gets it from the model and the live one gets it "
           "from `migrate.py`; without the entry there, Neon keeps the old "
           "table and every debtor stays shared")
    else:
        ok("the migration adds the column to a database that already exists")

    # ------------------------------------------------- the registry first
    names = [model.__name__ for model in branch_scope.branch_scoped_models()]
    if "CreditAccount" not in names:
        no("the filter governs a debtor at all",
           "CreditAccount is not in `branch_scoped_models`, so the column "
           "exists and nothing reads it - every branch still sees one list")
        print(f"\n  {len(PASS)} passed, {len(FAIL)} failed\n")
        return
    ok("the filter governs a debtor")

    # ---------------------------------------------------- one branch's own
    here = names_under(db, [lob.id])
    if CENTRAL in here:
        no("Lobengula does not see Central's debtors",
           f"it saw {CENTRAL}, which is the whole fault: 316 of the live 416 "
           f"came from Central Avenue's own age analysis")
    elif LOBENGULA not in here:
        no("Lobengula sees its own debtors",
           f"{LOBENGULA} is stamped CX-LOB and did not come back")
    else:
        ok("Lobengula sees its own debtors and not Central's")

    there = names_under(db, [cen.id])
    if LOBENGULA in there:
        no("Central does not see Lobengula's debtors",
           f"it saw {LOBENGULA}")
    elif CENTRAL not in there:
        no("Central sees its own debtors", f"{CENTRAL} did not come back")
    else:
        ok("Central sees its own debtors and not Lobengula's")

    # ------------------------------------------------ NULL is the group
    missing = [where for where, got in (("Lobengula", here), ("Central", there))
               if GROUP not in got]
    if missing:
        no("an unstamped debtor is visible at every branch",
           f"{GROUP} is missing at {', '.join(missing)}. NULL has to mean the "
           f"group, or a head-office account stops being billable and every "
           f"row written before this column existed disappears from a screen")
    else:
        ok("an unstamped debtor is visible at every branch, so nothing "
           "vanished on the day the column shipped")

    # -------------------------------------------- and the group report
    everything = names_under(db, None)
    if not {CENTRAL, LOBENGULA, GROUP} <= everything:
        no("a head-office view still sees all of them",
           f"it saw {sorted(everything)}; a group debtors report is not a "
           f"branch and must not be filtered like one")
    else:
        ok("a head-office view still sees all of them")

    db.close()


def main() -> int:
    print("\n  a debtor belongs to the branch that keeps it\n")
    run()
    print(f"\n  {len(PASS)} passed, {len(FAIL)} failed\n")
    return 1 if FAIL else 0


PLANTS = {
    "the debtor list goes back to being shared": [
        "backend/app/branch_scope.py",
        '        "CreditAccount",',
        "",
    ],
    "an unstamped debtor stops being everybody's": [
        "backend/app/models.py",
        """    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=True,
                       index=True)

    #: Set when the account IS a person""",
        """    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=False,
                       index=True, default=0)

    #: Set when the account IS a person""",
    ],
    "the column is dropped from the migration": [
        "backend/app/migrate.py",
        '    "credit_accounts": {"branch_id": "INTEGER"},',
        "",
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
