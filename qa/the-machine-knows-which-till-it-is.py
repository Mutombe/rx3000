# -*- coding: utf-8 -*-
"""A till does not have to be typed, and history is not renumbered for it.

WHY THIS GUARD EXISTS

`till_no` has always been typed at the start of every drawer run, and a field
people type arrives as "2", "Till 2", "till2" and "TILL 2". That is four tills
in the reports where there is one on the counter, and
`branch_scorecard`'s `count(distinct till_no)` reads four. An enrolled machine
already knows which till it is, because somebody said so once when it was set
up.

The fix is one line. The trap is the line next to it.

A run number is allocated against the till STRING when the shift opens, and
reallocated at cash-up. So a machine enrolled as "Till 2" where people had
been typing "2" starts a SECOND sequence at run 1, beside an existing one at
run 403 - and the whole point of a run number, per `_next_run_number`'s own
docstring, is that "till 2, run 47" is a reference a person can find. Two
sequences in one drawer makes it findable twice.

And the tempting repair for that - backfilling history to one spelling - is
worse than the problem. `run_number` was allocated against the old string, so
rewriting it renumbers historical runs and breaks every printed reference to
them. A cash-up receipt in a shoebox stops matching anything.

WHAT IT PROVES, on a scratch database through the real HTTP stack:

  * a shift opened with nothing typed takes the enrolled machine's till;
  * and CONTINUES that till's run sequence rather than starting a new one -
    which is the whole reason the enrol screen offers the spellings already in
    use as suggestions instead of inventing a name;
  * a typed till still wins, so every existing caller is unaffected and this
    could land on its own;
  * on a machine with no enrolment, nothing changes at all;
  * and no historical row's `till_no` or `run_number` moved.

Run: python qa/the-machine-knows-which-till-it-is.py [--plant]
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "which-till-it-is.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")

from app import auth, tenancy                                  # noqa: E402
from app.database import Base, engine, job_session             # noqa: E402
from app.models import Branch, Pharmacy, Shift, Terminal, User  # noqa: E402
from app.services import portal_tokens, terminals              # noqa: E402

PASSWORD = "a-password-nobody-guesses-1"

#: What people had been typing, and what run that till had reached. The point
#: of the number is that it continues.
TYPED = "2"
REACHED = 403


def a_shop_with_history():
    """One shop, three staff with no drawer open, and till 2 at run 403."""
    Base.metadata.create_all(bind=engine)
    db = job_session()
    with tenancy.unscoped():
        shop = Pharmacy(name="Southerton Pharmacy")
        db.add(shop)
        db.commit()
        tenancy.set_current_pharmacy(shop.id)
        branch = Branch(pharmacy_id=shop.id, code="STN", name="Southerton",
                        address="4 Highfield Road", city="Harare")
        db.add(branch)
        db.commit()
        staff = []
        for name, full in (("jane", "Jane Moyo"), ("mary", "Mary Chirwa"),
                           ("tendai", "Tendai Ncube")):
            row = User(pharmacy_id=shop.id, username=name, full_name=full,
                       role="admin", active=True,
                       password_hash=auth.hash_password(PASSWORD))
            db.add(row)
            staff.append(row)
        db.commit()
        # HISTORY. Closed runs on till 2, under the spelling people typed.
        for run in range(REACHED - 2, REACHED + 1):
            db.add(Shift(pharmacy_id=shop.id, user_id=staff[0].id,
                         branch_id=branch.id, till_no=TYPED, status="closed",
                         opening_float=100.0, run_number=run))
        db.commit()
        return db, shop.id, branch.id, [s.id for s in staff]


def _enrol(db, *, pharmacy_id, branch_id, name, till_no) -> str:
    with tenancy.unscoped():
        row = Terminal(pharmacy_id=pharmacy_id, branch_id=branch_id,
                       name=name, code=name.upper()[:6].ljust(6, "X"),
                       status="live", till_no=till_no)
        db.add(row)
        db.commit()
        return portal_tokens.issue(kind=terminals.TOKEN_KIND,
                                   subject_id=row.id,
                                   ttl=terminals.TOKEN_SECONDS)


def faults() -> list[str]:
    from fastapi.testclient import TestClient

    from app.main import app

    bad: list[str] = []
    db, shop_id, branch_id, staff_ids = a_shop_with_history()
    client = TestClient(app)

    def sign_in(who: str) -> dict:
        r = client.post("/api/auth/login",
                        json={"username": who, "password": PASSWORD})
        if r.status_code != 200:
            return {}
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    jane = sign_in("jane")
    mary = sign_in("mary")
    tendai = sign_in("tendai")
    if not (jane and mary and tendai):
        return ["the guard's staff could not sign in, so it proves nothing"]

    # The history as found, so "nothing was renumbered" is a measurement
    # rather than an assumption.
    with tenancy.unscoped():
        before = sorted((s.id, s.till_no, s.run_number)
                        for s in db.query(Shift).all())

    at_the_till = _enrol(db, pharmacy_id=shop_id, branch_id=branch_id,
                         name="Front counter 1", till_no=TYPED)

    # ---- 1. NOTHING TYPED, ON AN ENROLLED MACHINE -------------------------
    opened = client.post("/api/shifts/open", json={"opening_float": 100.0},
                         headers={**jane, "X-Terminal": at_the_till})
    if opened.status_code != 200:
        bad.append(f"a drawer could not be opened on an enrolled machine "
                   f"({opened.status_code}: {opened.text[:200]})")
        return bad
    said = opened.json()
    if (said.get("till_no") or "") != TYPED:
        bad.append(
            f"a drawer opened on a machine enrolled as till {TYPED!r} recorded "
            f"{said.get('till_no')!r}. The machine knows which till it is and "
            f"somebody is still being asked to spell it, which is where four "
            f"spellings of one till come from")
    # ---- 2. AND IT CONTINUED THE SEQUENCE ---------------------------------
    if said.get("run_number") != REACHED + 1:
        bad.append(
            f"the run number is {said.get('run_number')} where till {TYPED!r} "
            f"had reached {REACHED}. A second sequence beside the first means "
            f"'till 2, run 47' names two different runs - and that reference, "
            f"per `_next_run_number`'s own docstring, is the one identifier a "
            f"person can actually find")

    # ---- 3. A TYPED TILL STILL WINS ---------------------------------------
    #
    # What makes this safe to land on its own: the schema is unchanged and
    # every existing caller behaves exactly as before.
    typed = client.post("/api/shifts/open",
                        json={"opening_float": 100.0, "till_no": "5"},
                        headers={**mary, "X-Terminal": at_the_till})
    if typed.status_code != 200:
        bad.append(f"a drawer with a till typed was refused "
                   f"({typed.status_code}: {typed.text[:160]})")
    elif (typed.json().get("till_no") or "") != "5":
        bad.append(
            f"a typed till of '5' was overridden by the machine's "
            f"{typed.json().get('till_no')!r}. A machine standing in for "
            f"another drawer has to be able to say so, or the only way to "
            f"count a different drawer is to withdraw the enrolment")

    # ---- 4. AND ON A MACHINE WITH NO ENROLMENT, NOTHING CHANGED -----------
    bare = client.post("/api/shifts/open", json={"opening_float": 100.0},
                       headers=tendai)
    if bare.status_code != 200:
        bad.append(f"a drawer could not be opened on a machine with no "
                   f"enrolment ({bare.status_code}: {bare.text[:160]}). That "
                   f"is every existing install")
    elif (bare.json().get("till_no") or "") != "":
        bad.append(
            f"a drawer opened with nothing typed and no enrolment recorded "
            f"{bare.json().get('till_no')!r}, so a till was invented from "
            f"somewhere. Blank is the honest answer there")

    # ---- 5. NO HISTORY MOVED ----------------------------------------------
    with tenancy.unscoped():
        db.expire_all()
        ids = {row[0] for row in before}
        after = sorted((s.id, s.till_no, s.run_number)
                       for s in db.query(Shift).all() if s.id in ids)
    if after != before:
        bad.append(
            f"a historical drawer run changed. {before} became {after}. "
            f"`run_number` was allocated against the old spelling, so "
            f"rewriting it renumbers closed runs and breaks every printed "
            f"reference to them - which is why nothing here is ever "
            f"backfilled")

    return bad


def report() -> int:
    bad = faults()
    if not bad:
        print("ok  an enrolled machine supplies the till, continues that "
              "till's run numbering rather than starting a second sequence, "
              "yields to a till that was typed, changes nothing where no "
              "machine is enrolled, and renumbers no closed run")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) about which till a drawer belongs to\n")
    for line in bad:
        print("  " + line)
    return 1


def plant() -> int:
    """Go back to taking the till only from what was typed.

    The fault as it would recur: somebody simplifies the two-line resolution
    back to one, every existing test passes, and the only symptom is that a
    field people were promised they would stop filling in is blank again.
    """
    target = ROOT / "backend" / "app" / "routers" / "shifts_router.py"
    src = target.read_text(encoding="utf-8")
    broken = src.replace(
        '''    till_no = body.till_no.strip() or (
        (terminal.till_no or "").strip() if terminal is not None else "")''',
        '''    till_no = body.till_no.strip()''', 1)
    if broken == src:
        print("FAIL  could not plant: the till resolution has moved, so this "
              "guard's plant mode is no longer testing anything")
        return 1
    target.write_text(broken, encoding="utf-8")
    try:
        bad = faults()
    finally:
        target.write_text(src, encoding="utf-8")
    if bad:
        print("ok  planted fault caught: the machine's own till was ignored "
              "and somebody is being asked to spell it again")
        return 0
    print("FAIL  the planted fault went unreported")
    return 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
