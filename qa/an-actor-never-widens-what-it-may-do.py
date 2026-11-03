# -*- coding: utf-8 -*-
"""Naming the person narrows what may be done. It must never widen it.

WHY THIS IS THE DANGEROUS ONE

A till is signed in when the shop opens, often on an administrator's or a
manager's account, and then used by whoever is free. Naming the person at the
keyboard is what makes the record true - and it is also, if it is wired the
wrong way round, the fastest route to privilege escalation this product has.

Two failures, in opposite directions, and both are easy to introduce while
making the attribution work:

  THE CODE BUYS THE SESSION'S RIGHTS. A cashier enters her own four digits at
  a manager's till and the capability check still reads the SESSION, so she
  can do everything the manager could - and the trail now says she did it,
  which is worse than silence. This is the shape the code was in before any
  of this: `require_role` and `requires` both read `get_current_user`.

  THE SESSION BUYS THE CODE'S RIGHTS. The reverse: attribution is taken from
  the actor while authority stays with the session, so somebody with no rights
  signs in and borrows a pharmacist's by typing their number - except the
  number was never checked against the thing being authorised.

The honest rule is one sentence: THE PERSON WHO WAS CONFIRMED IS THE PERSON
WHOSE PERMISSIONS APPLY. Nothing about the terminal, the session, or who
signed in this morning adds to it.

WHAT THIS CHECKS

Against the real HTTP stack on a scratch database:

  * a cashier confirmed at an ADMINISTRATOR'S till is refused a pharmacist's
    act, which the session alone would have allowed;
  * a pharmacist confirmed at a CASHIER'S till is allowed it, because their
    own code was entered;
  * and in source, that the two gates in `auth.py` consult the acting person
    rather than the bearer - because a refusal proved once in one route says
    nothing about the other three hundred.

Run: python qa/an-actor-never-widens-what-it-may-do.py [--plant]
"""
from __future__ import annotations

import inspect
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "actor-never-widens.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")

from app import auth, tenancy                                 # noqa: E402
from app.database import Base, engine, job_session            # noqa: E402
from app.models import Branch, Pharmacy, User                 # noqa: E402
from app.services import pins                                 # noqa: E402

BOSS_CODE = "4817"
TILL_CODE = "5963"
RX_CODE = "7254"
PASSWORD = "a-password-nobody-guesses-1"

#: An act a cashier may not carry out and a pharmacist may: opening a stock
#: count, gated on `stock.count`, whose role list is admin, manager,
#: supervisor, pharmacist and assistant. Chosen because it needs no fixture
#: beyond a branch, so a failure here is about permissions and nothing else.
PHARMACIST_ONLY = "/api/stock-takes"
#: Only one count may be open per branch, so each attempt below asks for its
#: own shelf rather than colliding with the last one and reading as a refusal.
def a_count(note: str) -> dict:
    return {"notes": note}


def a_shop():
    Base.metadata.create_all(bind=engine)
    db = job_session()
    with tenancy.unscoped():
        shop = Pharmacy(name="Southerton Pharmacy")
        db.add(shop)
        db.commit()
        tenancy.set_current_pharmacy(shop.id)
        db.add(Branch(pharmacy_id=shop.id, code="STN", name="Southerton",
                      address="4 Highfield Road", city="Harare"))
        boss = User(pharmacy_id=shop.id, username="boss", full_name="Rudo Dube",
                    role="admin", active=True,
                    password_hash=auth.hash_password(PASSWORD))
        till = User(pharmacy_id=shop.id, username="till", full_name="Jane Moyo",
                    role="cashier", active=True,
                    password_hash=auth.hash_password(PASSWORD))
        rx = User(pharmacy_id=shop.id, username="rx", full_name="Mary Chirwa",
                  role="pharmacist", active=True,
                  password_hash=auth.hash_password(PASSWORD))
        db.add_all([boss, till, rx])
        db.commit()
        pins.set_pin(db, boss, BOSS_CODE)
        pins.set_pin(db, till, TILL_CODE)
        pins.set_pin(db, rx, RX_CODE)
        return db, boss.id, till.id, rx.id


def faults() -> list[str]:
    from fastapi.testclient import TestClient

    from app.main import app

    bad: list[str] = []
    db, boss_id, till_id, rx_id = a_shop()
    client = TestClient(app)

    def bearer(username: str) -> dict | None:
        got = client.post("/api/auth/login",
                          json={"username": username, "password": PASSWORD})
        if got.status_code != 200:
            bad.append(f"{username} could not sign in ({got.status_code})")
            return None
        return {"Authorization": f"Bearer {got.json()['access_token']}"}

    def confirm(session: dict, who: int, code: str) -> str | None:
        got = client.post("/api/auth/unlock", json={"pin": code, "user_id": who},
                          headers=session)
        if got.status_code != 200:
            bad.append(f"user {who}'s code was refused ({got.status_code}: "
                       f"{got.text[:140]})")
            return None
        return got.json().get("actor_token")

    boss, till = bearer("boss"), bearer("till")
    if not boss or not till:
        return bad

    # ---- the session alone opens it, which is the baseline ---------------
    base = client.post(PHARMACIST_ONLY, json=a_count("baseline"), headers=boss)
    if base.status_code == 403:
        bad.append(f"an administrator is refused {PHARMACIST_ONLY}, so this "
                   f"guard has nothing to narrow and is proving nothing")
        return bad

    # ---- A CASHIER'S CODE AT THE BOSS'S TILL MUST NOT INHERIT IT --------
    as_cashier = confirm(boss, till_id, TILL_CODE)
    if as_cashier:
        got = client.post(PHARMACIST_ONLY, json=a_count("as the cashier"),
                          headers={**boss, "X-Actor": as_cashier})
        if got.status_code != 403:
            bad.append(
                f"a cashier confirmed at an administrator's till was allowed "
                f"{PHARMACIST_ONLY} ({got.status_code}). The capability check "
                f"is reading the session rather than the person who was "
                f"named, so four digits buy whatever the machine was signed in "
                f"with - and the trail now says the cashier did it, which is "
                f"worse than recording nothing")

    # ---- AND A PHARMACIST'S OWN CODE MUST STILL OPEN IT -----------------
    as_rx = confirm(till, rx_id, RX_CODE)
    if as_rx:
        got = client.post(PHARMACIST_ONLY, json=a_count("as the pharmacist"),
                          headers={**till, "X-Actor": as_rx})
        if got.status_code == 403:
            bad.append(
                f"a pharmacist confirmed at a cashier's till was refused "
                f"{PHARMACIST_ONLY}. Authority is meant to follow the named "
                f"person in BOTH directions: if it only ever narrows, a "
                f"pharmacist covering the front counter cannot do their own "
                f"job, and the answer staff reach for is a shared password")
        # And the session on its own is still refused, so the right thing is
        # being allowed for the right reason rather than by the gate opening.
        alone = client.post(PHARMACIST_ONLY, json=a_count("as the till"),
                            headers=till)
        if alone.status_code != 403:
            bad.append(
                f"a cashier's session alone opens {PHARMACIST_ONLY} "
                f"({alone.status_code}), so the test above proves nothing")

    # ---- and both gates in auth.py consult the acting person ------------
    src = inspect.getsource(auth)
    for gate in ("require_role", "requires"):
        body = re.search(rf"\ndef {gate}\(.*?(?=\ndef |\Z)", src, re.S)
        if not body:
            bad.append(f"this guard cannot find `{gate}` in auth.py, so it is "
                       f"saying nothing about what that gate reads. Fix the "
                       f"pattern rather than trusting the silence")
            continue
        if "Depends(acting_user)" not in body.group(0):
            bad.append(
                f"`auth.{gate}` gates on `get_current_user` rather than on "
                f"`acting_user`. One refusal proved in one route says nothing "
                f"about the other three hundred: these two functions are "
                f"where every capability gate in the product is decided, so "
                f"this is the difference between a code naming somebody and a "
                f"code buying the morning's sign-in")
    return bad


def report() -> int:
    bad = faults()
    if not bad:
        print("ok  a cashier's code at an administrator's till buys nothing, a "
              "pharmacist's own code opens their own work, and both gates in "
              "auth.py read the person who was named")
        return 0
    print(f"\nFAIL  {len(bad)} way(s) a name could widen what may be done\n")
    for line in bad:
        print("  " + line)
    return 1


def plant() -> int:
    """Gate on the session again, which is both the old behaviour and the
    escalation. A cashier's four digits then open an administrator's till."""
    target = ROOT / "backend" / "app" / "auth.py"
    src = target.read_text(encoding="utf-8")
    broken = src.replace("    def gate(user: User = Depends(acting_user),",
                         "    def gate(user: User = Depends(get_current_user),",
                         1)
    if broken == src:
        print("FAIL  could not plant: the capability gate's dependency has "
              "moved, so this guard's plant mode is testing nothing")
        return 1
    target.write_text(broken, encoding="utf-8")
    try:
        bad = faults()
    finally:
        target.write_text(src, encoding="utf-8")
    if bad:
        print("ok  planted fault caught: the capability gate read the session, "
              "so a cashier's code at an administrator's till inherited the "
              "administrator's rights")
        return 0
    print("FAIL  the planted escalation went unreported")
    return 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
