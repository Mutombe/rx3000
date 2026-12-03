"""A sale number is issued per pharmacy, so it must be read per pharmacy.

WHAT HAPPENED.

Lobengula could not dispense a single script. Two counter faults, both the
same key:

    duplicate key value violates unique constraint "uq_sales_tenant_sale_number"
    DETAIL: Key (pharmacy_id, sale_number)=(5, INV261200026) already exists

`helpers.next_number` reads the highest number issued this month and adds one.
`Sale` carries `BranchScoped`, so that read is filtered to the branches the
signed-in person can see - and the unique index is NOT: it is (pharmacy_id,
sale_number), pharmacy wide. A dispenser at one shop therefore read their own
shop's highest, added one, and landed on a number another shop had already
taken. Deterministically: the next attempt read the same answer and collided
again, which is why nothing dispensed rather than one thing in ten.

It had been there all along and was invisible, because Lobengula's stock was
all undated and nothing there ever reached the point of taking a number.

WHAT THIS GUARDS

  the read matches the index   a number issued at one branch is not handed out
                               again at another, even though the second branch
                               cannot see the first one's sales.

  the lock's short circuit     `next_number` skips its existence check when it
                               believes `max + 1` must be free. That belief is
                               only sound if `max` is read over the same rows
                               the index covers.

  the pharmacy is still shut   reading across branches must NOT read across
                               pharmacies. A number taken by another pharmacy
                               is none of this one's business, and widening
                               the wrong scope would be a worse bug than the
                               one being fixed.

  ordinary queries stay scoped the fix must not leak out of the allocator. A
                               branch still sees only its own sales.

    python qa/a-number-is-unique-where-the-index-is.py
    python qa/a-number-is-unique-where-the-index-is.py --plant
"""
import os
import pathlib
import sys
from datetime import datetime, timezone

SCRATCH = pathlib.Path(os.environ.get("SCRATCH", "."))/"one-number.sqlite"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"

BACKEND = pathlib.Path(__file__).resolve().parents[1]/"backend"
sys.path.insert(0, str(BACKEND))

from app.database import Base, engine, SessionLocal          # noqa: E402
from app import branch_scope, helpers, models, tenancy       # noqa: E402

PLANT = "--plant" in sys.argv

Base.metadata.create_all(engine)
failures = []


def check(condition, message):
    print(f"  {'ok  ' if condition else 'FAIL'} {message}")
    if not condition:
        failures.append(message)


def session():
    db = SessionLocal()
    tenancy.stamp(db)
    branch_scope.stamp(db)
    return db


# ---------------------------------------------------------------- the estate
#
# One pharmacy, two shops - which is CareXpress - and a second pharmacy, so
# that "across every branch" can be told apart from "across everything".
with tenancy.unscoped(), branch_scope.every_branch():
    db = SessionLocal()
    ours = models.Pharmacy(name="CareXpress")
    theirs = models.Pharmacy(name="Another chemist")
    db.add_all([ours, theirs])
    db.commit()

    central = models.Branch(code="CEN", name="Central", pharmacy_id=ours.id)
    lobengula = models.Branch(code="LOB", name="Lobengula", pharmacy_id=ours.id)
    far = models.Branch(code="OTH", name="Theirs", pharmacy_id=theirs.id)
    db.add_all([central, lobengula, far])
    db.commit()
    gid, cid, lid, fid, tid = ours.id, central.id, lobengula.id, far.id, theirs.id
    db.close()

STAMP = f"INV{datetime.now(timezone.utc):%y%m}"


def a_sale(number: str, branch_id: int, pharmacy_id: int):
    with tenancy.unscoped(), branch_scope.every_branch():
        db = SessionLocal()
        db.add(models.Sale(sale_number=number, branch_id=branch_id,
                           pharmacy_id=pharmacy_id))
        db.commit()
        db.close()


# Central has issued twenty-six this month. Lobengula has issued none, which
# is the state that could not dispense.
for i in range(1, 27):
    a_sale(f"{STAMP}{i:05d}", cid, gid)
# And the other chemist is well ahead, on its own numbering.
for i in range(1, 91):
    a_sale(f"{STAMP}{i:05d}", fid, tid)


def next_at(branch_id: int, pharmacy_id: int) -> str:
    token = tenancy.set_current_pharmacy(pharmacy_id)
    seen = branch_scope.set_visible_branches(frozenset({branch_id}))
    try:
        db = session()
        try:
            return helpers.next_number(db, models.Sale, "INV", "sale_number")
        finally:
            db.rollback()
            db.close()
    finally:
        branch_scope.reset_visible_branches(seen)
        tenancy.reset_current_pharmacy(token) if hasattr(
            tenancy, "reset_current_pharmacy") else token  # noqa: E702


if PLANT:
    # THE BUG ITSELF: read only what this branch can see. This is what the
    # code did before, spelled out, so the guard is run against the fault it
    # was written for rather than against a paraphrase of it.
    _real = branch_scope.every_branch

    class _blind:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    branch_scope.every_branch = _blind
    print("planted: the allocator reads only this branch's numbers\n")

print("the read matches the index")
at_lobengula = next_at(lid, gid)
check(at_lobengula == f"{STAMP}00027",
      f"Lobengula, which has issued none, is handed 27 - the number after "
      f"the one Central took, not its own first (got {at_lobengula})")

at_central = next_at(cid, gid)
check(at_central == f"{STAMP}00027",
      f"and Central is handed the same 27, because there is one series per "
      f"pharmacy (got {at_central})")

print("\nthe number it is handed is actually free")
taken = set()
with tenancy.unscoped(), branch_scope.every_branch():
    db = SessionLocal()
    taken = {n for (n,) in db.query(models.Sale.sale_number)
             .filter(models.Sale.pharmacy_id == gid).all()}
    db.close()
check(at_lobengula not in taken,
      "the number handed to Lobengula is not one this pharmacy already holds")

print("\nthe pharmacy is still shut")
at_theirs = next_at(fid, tid)
check(at_theirs == f"{STAMP}00091",
      f"the other chemist carries on from its own 90, unaffected by ours "
      f"(got {at_theirs})")
check(next_at(lid, gid) == f"{STAMP}00027",
      "and ours is unaffected by theirs, though they are further ahead")

if PLANT:
    branch_scope.every_branch = _real

print("\nordinary queries stay scoped")
token = tenancy.set_current_pharmacy(gid)
seen = branch_scope.set_visible_branches(frozenset({lid}))
db = session()
mine = db.query(models.Sale).count()
db.close()
branch_scope.reset_visible_branches(seen)
check(mine == 0,
      f"a dispenser at Lobengula still sees none of Central's sales - the "
      f"allocator widened its own read, not the session (got {mine})")

print()
if failures:
    print(f"{len(failures)} failure(s):")
    for f in failures:
        print(f"  - {f}")
    sys.exit(1)
print("A number is unique where the index is.")
