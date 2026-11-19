"""Four digits name one person, and a shared code sorts itself out silently.

WHAT WENT WRONG, AND WHY A SENTENCE WAS NOT THE FIX.

`set_pin` has refused digits an active colleague already holds since the
uniqueness rule went in. It went in AFTER the codes at a live pharmacy did, so
a pair the rule would now forbid sits in the data - and the till met that pair
with a refusal:

    "Those four digits belong to more than one person here, so they cannot say
    who is at this till. Tap the name instead."

Reported from the counter:

    "why are we getting an error like this ... everyone should have a unique
    code ... i dont ever want to see this error and when people set pins, just
    tell them 'You cant have this one', if they set one that is already owned
    by someone in their branch, dont tell them 'someone has this' ... and if i
    use vanessa's code while logged in as another person, it should work,
    period, no recording components etc, its should all be happening in the
    background"

Three separate facts, so three separate checks:

1.  A SHARED CODE STILL UNLOCKS, and it names the person who set it first -
    which is the rule `set_pin` would have applied had it existed. The
    duplicate is cleared in the same transaction, so the sharing ends the
    first time the code is used rather than waiting for somebody to notice.
2.  THE REFUSAL AT SET TIME NAMES NOBODY. "Somebody else uses that code" made
    the prompt an oracle: four digits at a time, anybody could learn which
    codes are in use among the handful of people on the roster beside them.
3.  A DEMONSTRATION VISITOR CANNOT BLOCK A CODE. Every visitor is issued the
    same four digits on purpose. `whose` has always excluded them and
    `set_pin` never did, so the two halves of one rule disagreed about who
    counts and a real person could be refused on account of a visitor the till
    would never try their code against.

THE PLANT is the subtle one: the duplicate pair resolves to the LATER setter.
Everything still works, nothing is refused, the till unlocks - and the trail
names the wrong person, which is worse than no trail because nobody doubts it.
"""
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
#: A database of its own for the plant's re-check. See
#: `a-bag-and-a-basket-settle-as-one-bill.py` for what sharing one costs.
SCRATCH = pathlib.Path(
    os.environ.get("RX_GUARD_DB")
    or pathlib.Path(tempfile.gettempdir()) / "rx-fourdigits.db")
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))

if SCRATCH.exists():
    SCRATCH.unlink()

from datetime import datetime, timedelta                     # noqa: E402

from fastapi import HTTPException                            # noqa: E402

from app import branch_scope, models, tenancy                # noqa: E402
from app.database import Base, SessionLocal, engine          # noqa: E402
from app.routers import auth_router                          # noqa: E402
from app.services import pins                                # noqa: E402

Base.metadata.create_all(engine)

#: Four digits `validate` accepts: not a run, not a repeat, not on the weak
#: list. Written out rather than generated so a failing run is reproducible.
SHARED = "7412"
HERS_ALONE = "5836"
VISITORS = "9174"

_NTH = 0


def build():
    """One pharmacy, and the pair a live estate actually holds.

    Vanesa set the code first and the administrator set the same one later,
    which is the shape at the counter - and is only possible because neither
    went through today's `set_pin`. The second hash is written directly for
    that reason: a guard that could only produce this state through the door
    that forbids it would be testing nothing.
    """
    global _NTH
    _NTH += 1
    n = _NTH
    db = SessionLocal()
    with tenancy.unscoped(), branch_scope.every_branch():
        shop = models.Pharmacy(name=f"Code Pharmacy {n}")
        db.add(shop)
        db.flush()
        tenancy.stamp(db)
        branch = models.Branch(name="Main", code=f"CP{n}",
                               pharmacy_id=shop.id)
        db.add(branch)
        db.flush()
        branch_scope.stamp(db)

        earlier = datetime(2026, 9, 17, 10, 10)
        hers = models.User(username=f"vtokonyai{n}", password_hash="x",
                           full_name="Vanesa Tokonyai", role="pharmacist",
                           pharmacy_id=shop.id,
                           pin_hash=pins.hash_pin(SHARED),
                           pin_set_at=earlier)
        boss = models.User(username=f"theadmin{n}", password_hash="x",
                           full_name="The Administrator", role="admin",
                           pharmacy_id=shop.id,
                           pin_hash=pins.hash_pin(SHARED),
                           pin_set_at=earlier + timedelta(days=48))
        # The person signed in at the machine. Their own code is checked first
        # and alone, so it has to be a DIFFERENT one or the shared pair is
        # never reached.
        till = models.User(username=f"cashier{n}", password_hash="x",
                           full_name="Nyaradzo Shava", role="cashier",
                           pharmacy_id=shop.id,
                           pin_hash=pins.hash_pin(HERS_ALONE),
                           pin_set_at=earlier)
        # A demonstration visitor holding the code every visitor is issued.
        guest = models.User(username=f"demo-{n}", password_hash="x",
                            full_name="Demo user", role="admin",
                            pharmacy_id=shop.id, is_demo=True,
                            pin_hash=pins.hash_pin(VISITORS),
                            pin_set_at=earlier)
        db.add_all([hers, boss, till, guest])
        db.commit()
        for row in (hers, boss, till, guest):
            db.refresh(row)
    return db, shop, hers, boss, till, guest


def run() -> list[str]:
    wrong: list[str] = []
    db, shop, hers, boss, till, guest = build()
    held = tenancy.set_current_pharmacy(shop.id)
    try:
        # ---- 1. THE SHARED CODE UNLOCKS, AND NAMES THE FIRST SETTER -------
        try:
            said = auth_router.unlock_till(pin=SHARED, username="", user_id=0,
                                           db=db, user=till, terminal=None)
        except HTTPException as exc:
            wrong.append(
                f"a code two people hold was refused with "
                f"{exc.status_code}: {exc.detail!r}. The pair exists because "
                f"the uniqueness rule arrived after their codes did, and the "
                f"person typing it has done nothing wrong - this is the one "
                f"job four digits have, failing.")
            said = None
        if said:
            if said["user"]["id"] != hers.id:
                named = said["user"]["full_name"]
                wrong.append(
                    f"the code was granted to {named}, not to Vanesa "
                    f"Tokonyai, who set those digits 48 days earlier. The "
                    f"later holder would be refused them today, so the "
                    f"earlier one is who they belong to - and every write "
                    f"from here on is filed under whoever this named.")
            if not said["took_over"]:
                wrong.append(
                    "the unlock did not report a takeover, so the screen "
                    "keeps attributing work to the cashier who was signed in "
                    "while somebody else is standing at the keyboard.")

        # ---- the duplicate is gone, in the same transaction ---------------
        db.refresh(boss)
        db.refresh(hers)
        if boss.pin_hash is not None:
            wrong.append(
                "the administrator still holds the shared code, so the next "
                "person to type it meets the same ambiguity. A resolution "
                "that does not converge is a refusal with extra steps.")
        if hers.pin_hash is None:
            wrong.append(
                "Vanesa's own code was cleared. She set it first, so hers is "
                "the one that stands; clearing the holder leaves the "
                "pharmacy with one fewer working code and no gain.")

        # ---- and it was written down, not announced -----------------------
        with tenancy.unscoped():
            trail = (db.query(models.AuditLog)
                     .filter(models.AuditLog.summary
                             .ilike("%same till code%"))
                     .all())
        if not trail:
            wrong.append(
                "nothing in the activity log says a duplicate code was "
                "cleared. Clearing somebody's code without a record makes "
                "their next prompt an unexplained surprise, and the counter "
                "asked for this to happen in the background - which means "
                "recorded, not invisible.")

        # ---- it still works the second time -------------------------------
        try:
            again = auth_router.unlock_till(pin=SHARED, username="", user_id=0,
                                            db=db, user=till, terminal=None)
            if again["user"]["id"] != hers.id:
                wrong.append(
                    "the second use of the code named somebody else, so the "
                    "first use moved the code rather than settling it.")
        except HTTPException as exc:
            wrong.append(
                f"the code stopped working once the duplicate was cleared: "
                f"{exc.detail!r}")

        # ---- 2. THE REFUSAL AT SET TIME NAMES NOBODY ----------------------
        said_at_set = ""
        try:
            pins.set_pin(db, boss, HERS_ALONE)
            wrong.append(
                "a code the cashier already holds was accepted, so two "
                "people share again and the till is back where it started.")
        except pins.PinError as exc:
            said_at_set = str(exc)
        if said_at_set:
            if "you can't have this one" not in said_at_set.lower():
                wrong.append(
                    f"setting a taken code says {said_at_set!r}. The counter "
                    f"asked for 'You cant have this one' - the point is that "
                    f"it refuses without describing anybody.")
            leaks = [word for word in ("somebody", "someone", "else",
                                       "another person", "colleague",
                                       "in use", "already")
                     if word in said_at_set.lower()]
            if leaks:
                wrong.append(
                    f"the refusal says {said_at_set!r}, which tells the "
                    f"person that a colleague holds those digits "
                    f"({', '.join(leaks)}). Four digits at a time that turns "
                    f"the prompt into an oracle for the roster standing "
                    f"beside them.")

        # ---- 3. A VISITOR CANNOT BLOCK A CODE -----------------------------
        try:
            pins.set_pin(db, boss, VISITORS)
        except pins.PinError as exc:
            wrong.append(
                f"a real person was refused the digits a DEMONSTRATION "
                f"VISITOR holds: {str(exc)!r}. Every visitor is issued the "
                f"same four digits on purpose and `whose` never tries a code "
                f"against them, so they cannot make one ambiguous - the two "
                f"halves of one rule disagree about who counts.")
        else:
            db.refresh(guest)
            if guest.pin_hash is None:
                wrong.append(
                    "setting a code cleared a demonstration visitor's. "
                    "Uniqueness against visitors is not the rule; leaving "
                    "them alone is.")
    finally:
        tenancy.reset_current_pharmacy(held)
        db.close()
    return wrong


def plant() -> int:
    """The pair resolves to the LATER setter, and nothing looks wrong."""
    src = ROOT / "backend/app/services/pins.py"
    was = src.read_text(encoding="utf-8", newline="")
    good = "    keeps, loses = ordered[0], ordered[1:]"
    if good not in was:
        print("PLANT CANNOT BE SET - the line it edits has moved:")
        print("  " + good.strip())
        return 1
    broken = was.replace(good, "    keeps, loses = ordered[-1], ordered[:-1]",
                         1)
    mine = pathlib.Path(tempfile.gettempdir()) / "rx-fourdigits-plant.db"
    if mine.exists():
        mine.unlink()
    env = {**os.environ, "RX_GUARD_DB": str(mine),
           "DATABASE_URL": f"sqlite:///{mine.as_posix()}"}
    try:
        src.write_text(broken, encoding="utf-8", newline="")
        done = subprocess.run([sys.executable, "-E", str(__file__)],
                              capture_output=True, text=True, cwd=str(ROOT),
                              env=env)
        if "FAIL" not in done.stdout:
            print("PLANT NOT CAUGHT - the wrong person was named and it "
                  "passed, or the re-check never ran:")
            print((done.stdout or done.stderr)[-700:])
            return 1
        print("plant caught:")
        for line in done.stdout.splitlines():
            if line.startswith("  ") and line.strip():
                print(line[:160])
                break
        return 0
    finally:
        src.write_text(was, encoding="utf-8", newline="")


if __name__ == "__main__":
    if "--plant" in sys.argv:
        raise SystemExit(plant())
    complaints = run()
    if complaints:
        print(f"\nFAIL  {len(complaints)} thing(s) wrong with four digits "
              f"that should name one person\n")
        for c in complaints:
            print("  " + c)
        print()
        raise SystemExit(1)
    print("ok   a shared code unlocks in the first setter's name, the "
          "duplicate is cleared, and the refusal at set time names nobody")
