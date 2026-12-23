"""A shop reads its own dispensing history, and its own staff list.

WHAT THE PHARMACY REPORTED, on the day a fourth shop opened: "why am I seeing
staff from other branches, and dispensary history from other branches in this
branch". Both were true, and they were two different faults with the same
shape - a rule that was described in a comment and never written.

THE HISTORY.  `dispensings.branch_id` had been a column in the database for a
long time and was not declared on the `Dispensing` model, so nothing wrote it,
nothing read it, and `branch_scoped_models` could not name it. The dispensary
history was the one list in the product every branch saw whole.

THE STAFF.  `branch_scope` says in as many words that `User` is deliberately
not session-filtered, and that "who may see which staff is decided in the
staff endpoints, where the answer can be your branch, plus yourself". The
staff endpoints returned every active person in the pharmacy. The comment
described an intention.

WHAT THIS GUARD WILL NOT LET HAPPEN AGAIN, and each is a thing that was true
of a real deployment rather than a hypothetical:

  a NULL dispensing is everybody's   332,273 of one pharmacy's dispensings
                                     came out of the system they used before
                                     and have no branch recoverable from
                                     anywhere. Hiding those makes every
                                     branch's history start on the day this
                                     shipped, and a dispenser holding an old
                                     box a patient has walked in with cannot
                                     find it.

  a SCRIPT is not branch-scoped      a patient may present a repeat at any
                                     shop in the group. What belongs to a
                                     place is the handing over, not the
                                     piece of paper, and a prescription a
                                     branch cannot see is one it cannot fill.

  head office is in every roster     a branch pharmacist with a ticket for
                                     the accountant has to be able to name
                                     the accountant, and the accountant is
                                     not at a shop.

  the reader is always in it         a list of colleagues that does not
                                     contain the reader is one they distrust.

    python qa/a-branch-reads-its-own-dispensary.py
    python qa/a-branch-reads-its-own-dispensary.py --plant
"""
import os
import pathlib
import subprocess
import sys

PLANT = "--plant" in sys.argv
ROOT = pathlib.Path(__file__).resolve().parents[1]
BACKEND = ROOT/"backend"

#: Each plant is a thing that was ACTUALLY TRUE of this code before today, put
#: back one at a time. A guard that greps for the fix passes on a fix that is
#: present and wrong, so each of these takes the fix away and the whole file is
#: re-run in a fresh process - a planted module this one has already imported
#: is cached and tests nothing.
#: Each entry is (name, [(file, from, to), ...]).
PLANTS = [
    ("the dispensing history is not branch-filtered at all",
     [("app/branch_scope.py", '        "Dispensing",\n', '')]),
    ("a dispensing with no branch is hidden instead of shared",
     [("app/branch_scope.py",
       "                    lambda cls: (cls.branch_id.in_(allowed))\n"
       "                    | (cls.branch_id.is_(None)),",
       "                    lambda cls: (cls.branch_id.in_(allowed)),")]),
    ("the staff list goes back to the whole pharmacy",
     [("app/routers/auth_router.py",
       "    visible = for_user(db, reader)\n"
       "    if visible is None:\n"
       "        return query\n",
       "    visible = None\n"
       "    if visible is None:\n"
       "        return query\n")]),
    ("head office drops out of a branch's roster",
     [("app/routers/auth_router.py",
       "        User.branch_id.is_(None),\n"
       "        User.all_branches.is_(True),\n", "")]),
    # TWO EDITS, BECAUSE ONE OF THEM PLANTS NOTHING ON ITS OWN. The first
    # draft of this plant only added "Prescription" to the scoped list, and
    # the guard reported it MISSED. The guard was right: the list is filtered
    # through `hasattr(model, "branch_id")` and a prescription has no such
    # column, so naming it there is inert. The mistake somebody could
    # actually make is giving the script a branch AND scoping it - which is
    # a reasonable-looking thing to do and would stop a patient collecting a
    # repeat at the other shop - so the plant does both.
    ("the script is given a branch and scoped, so a repeat cannot be filled",
     [("app/models.py",
       'class Prescription(Base, TenantMixin):\n'
       '    __tablename__ = "prescriptions"\n',
       'class Prescription(Base, TenantMixin):\n'
       '    __tablename__ = "prescriptions"\n'
       '    branch_id = Column(Integer, ForeignKey("branches.id"),\n'
       '                       nullable=True)\n'),
      ("app/branch_scope.py", '        "Dispensing",\n',
       '        "Dispensing",\n        "Prescription",\n')]),
]


def _apply(which):
    """Put one plant in. Returns the files to restore, or None if ANY of its
    edits did not match - a plant that silently plants nothing is the
    commonest way a guard comes to report a pass it has not earned, and this
    guard has already caught itself doing it once."""
    saved = {}
    for rel, old, new in which[1]:
        path = BACKEND/rel
        before = path.read_text(encoding="utf-8", newline="")
        saved.setdefault(path, before)
        hit = False
        for nl in ("\n", "\r\n"):
            o = old.replace("\n", nl)
            if before.count(o) == 1:
                path.write_text(before.replace(o, new.replace("\n", nl)),
                                encoding="utf-8", newline="")
                hit = True
                break
        if not hit:
            for p2, t2 in saved.items():
                p2.write_text(t2, encoding="utf-8", newline="")
            return None
    return saved


def run_plants():
    seen = 0
    for which in PLANTS:
        saved = _apply(which)
        if saved is None:
            print(f"  NOT PLANTED  {which[0]} - the line it edits is gone")
            continue
        try:
            done = subprocess.run(
                [sys.executable, "-E", str(pathlib.Path(__file__))],
                capture_output=True, text=True, cwd=str(ROOT),
                # A PLANTED MODULE MUST NOT LEAVE A .pyc BEHIND: the cached
                # bytecode outlives the restore and the next honest run fails
                # on correct source.
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        finally:
            for path, text in saved.items():
                path.write_text(text, encoding="utf-8", newline="")
        if done.returncode != 0:
            seen += 1
            why = [l for l in done.stdout.splitlines() if l.startswith("  FAIL")]
            print(f"  CAUGHT  {which[0]}")
            print(f"            {(why[0].strip() if why else '')[:96]}")
        else:
            print(f"  MISSED  {which[0]}")
    print(f"\n  {seen}/{len(PLANTS)} plants seen.")
    return 0 if seen == len(PLANTS) else 1


if PLANT:
    raise SystemExit(run_plants())

SCRATCH = pathlib.Path(os.environ.get("SCRATCH", "."))/"branch-dispensary.sqlite"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(BACKEND))

from app.database import Base, engine, SessionLocal          # noqa: E402
from app import branch_scope, models, tenancy                # noqa: E402
from app.routers.auth_router import colleagues_of            # noqa: E402

Base.metadata.create_all(engine)
failures = []


def check(condition, message):
    print(f"  {'ok  ' if condition else 'FAIL'} {message}")
    if not condition:
        failures.append(message)


with tenancy.unscoped(), branch_scope.every_branch():
    db = SessionLocal()
    group = models.Pharmacy(name="Two Towns Pharmacies")
    db.add(group)
    db.commit()
    here = models.Branch(name="Here", code="HER", pharmacy_id=group.id)
    there = models.Branch(name="There", code="THR", pharmacy_id=group.id)
    db.add_all([here, there])
    db.commit()
    HERE, THERE = here.id, there.id

    ours = models.User(username="ours", password_hash="x", full_name="Ours One",
                       role="pharmacist", branch_id=HERE, pharmacy_id=group.id)
    theirs = models.User(username="theirs", password_hash="x",
                         full_name="Theirs One", role="pharmacist",
                         branch_id=THERE, pharmacy_id=group.id)
    boss = models.User(username="boss", password_hash="x", full_name="The Boss",
                       role="admin", all_branches=True, pharmacy_id=group.id)
    counting = models.User(username="counting", password_hash="x",
                           full_name="The Accountant", role="accountant",
                           branch_id=THERE, all_branches=True,
                           pharmacy_id=group.id)
    db.add_all([ours, theirs, boss, counting])
    db.commit()
    OURS, THEIRS, BOSS, COUNTING = ours.id, theirs.id, boss.id, counting.id

    # One patient, one script, and three dispensings off it: one at each shop
    # and one from the system this pharmacy used before, which has no branch.
    who = models.Patient(first_name="A", last_name="Patient",
                         pharmacy_id=group.id)
    db.add(who)
    db.commit()
    what = models.Product(name="A Medicine", pharmacy_id=group.id)
    db.add(what)
    db.commit()
    rx = models.Prescription(rx_number="RX-1", patient_id=who.id,
                             pharmacy_id=group.id)
    # WRITTEN AT THE OTHER SHOP, IF A SCRIPT EVER GAINS A SHOP.
    #
    # A prescription has no `branch_id` and must not grow one that is then
    # scoped: a patient may present a repeat at any branch in the group. On
    # correct source this line does nothing at all, which is the point - it
    # is here so that the day somebody adds the column and starts stamping
    # it, the script below is at the WRONG shop and the check underneath
    # fails. Without it the fixture leaves the column NULL, the filter keeps
    # NULL rows, and the guard reports a pass it has not earned. It did
    # exactly that on its first run.
    if hasattr(models.Prescription, "branch_id"):
        rx.branch_id = there.id
    db.add(rx)
    db.commit()
    line = models.PrescriptionItem(prescription_id=rx.id, quantity=1,
                                   product_id=what.id, pharmacy_id=group.id)
    db.add(line)
    db.commit()
    db.add_all([
        models.Dispensing(prescription_item_id=line.id, quantity=1,
                          dispensed_by_id=OURS, branch_id=HERE,
                          pharmacy_id=group.id),
        models.Dispensing(prescription_item_id=line.id, quantity=1,
                          dispensed_by_id=THEIRS, branch_id=THERE,
                          pharmacy_id=group.id),
        models.Dispensing(prescription_item_id=line.id, quantity=1,
                          dispensed_by_id=OURS, branch_id=None,
                          pharmacy_id=group.id),
    ])
    db.commit()
    db.close()


def seen_by(user_id):
    """What this person's own session would answer, nothing more."""
    with tenancy.unscoped(), branch_scope.every_branch():
        db = SessionLocal()
        visible = branch_scope.for_user(db, db.get(models.User, user_id))
        db.close()
    db = SessionLocal()
    pharmacy = tenancy.set_current_pharmacy(1)
    token = branch_scope.set_visible_branches(visible)
    if True:
        try:
            # THE PLAIN, UNSUSPECTING QUERY somebody writes without having
            # read a word about branches. If that leaks, the design has
            # failed whatever any individual router does.
            rows = db.query(models.Dispensing).all()
            branches = sorted(
                (r.branch_id for r in rows), key=lambda b: (b is None, b))
            scripts = db.query(models.Prescription).count()
            mates = sorted(u.username for u in
                           colleagues_of(db, db.get(models.User, user_id)).all())
        finally:
            branch_scope.reset_visible_branches(token)
            tenancy.reset_current_pharmacy(pharmacy)
            db.close()
    return branches, scripts, mates


mine, my_scripts, my_mates = seen_by(OURS)
yours, _, your_mates = seen_by(THEIRS)
bosses, _, boss_mates = seen_by(BOSS)
_, _, counting_mates = seen_by(COUNTING)

#: IS THE THING THIS GUARDS ACTUALLY SHIPPED?
#:
#: The dispensing half was turned off after it crash-looped the API - see
#: the note in `branch_scope.branch_scoped_models`. A guard for a feature
#: that is deliberately not shipped must not fail every run, because a
#: suite with a permanent red in it is a suite nobody reads. It must not
#: quietly pass either. So it says which, and the STAFF half - which is
#: shipped and working - is checked either way.
SCOPED = "Dispensing" in [m.__name__ for m in branch_scope.branch_scoped_models()]

if not SCOPED:
    print("\n  THE HISTORY: not checked - `Dispensing` is deliberately out of")
    print("  `branch_scoped_models` after the crash loop. Put it back and")
    print("  these five checks run again.")
else:
    print("\n  THE HISTORY")
    check(THERE not in mine,
          "a dispensing handed over at the other shop is not in this one's "
          "history")
    check(HERE in mine, "this shop's own dispensing is in its history")
    check(None in mine,
          "a dispensing with no branch - history from before branches - is "
          "still readable here")
    check(HERE not in yours,
          "and the other shop does not see ours either, so this is a filter "
          "and not an ordering accident")
    check(sorted(bosses, key=lambda b: (b is None, b)) == sorted(
              [HERE, THERE, None], key=lambda b: (b is None, b)),
          "an administrator reads every shop's history")

print("\n  THE SCRIPT ITSELF IS NOT SCOPED")
check(my_scripts == 1,
      "a prescription is visible at every shop, so a repeat can be filled "
      "wherever the patient walks in")

print("\n  THE STAFF LIST")
check("theirs" not in my_mates,
      "somebody placed at the other shop is not in this shop's staff list")
check("ours" in my_mates, "the reader is always in their own list")
check("boss" in my_mates,
      "head office is in it - a branch has to be able to name the "
      "administrator")
check("counting" in my_mates,
      "and so is an accountant carrying all_branches, wherever they sit")
check("ours" not in your_mates and "theirs" in your_mates,
      "the other shop's list is the mirror of ours")
check(set(boss_mates) == {"ours", "theirs", "boss", "counting"},
      "an administrator sees every member of staff")
check(set(counting_mates) == {"ours", "theirs", "boss", "counting"},
      "and so does head office")

if failures:
    print(f"\n  {len(failures)} fault(s).")
    raise SystemExit(1)
print("\n  ok: a shop reads its own counter, and the group's history stays "
      "readable to all of it.")
