# -*- coding: utf-8 -*-
"""Going home stops the system believing you are standing there.

WHY THIS GUARD EXISTS

A confirmation at the counter is a signed token, and a signature cannot be
withdrawn. So until the stand-down counter existed, somebody who named
themselves at a till and then went home stayed the recorded actor on that
machine until the twenty-minute backstop ran out.

Twenty minutes is a short window. It is still a window in which the trail
names a person who is not in the building, on a machine they are not standing
at - and the trail does not say "probably", it says their name. A record that
is confidently wrong is worse than one that says nothing, because nobody goes
looking behind it.

Signing out has to be a CHOICE - somebody leaving may sign out or may simply
close the lid, and a counter is meant to keep working for the next person
either way. What cannot be optional is the system stopping believing them.
That is what this is: the half that is not a choice.

AND IT HAS TO REACH OTHER MACHINES. Clearing a header convinces one browser.
If the same person was confirmed at two tills - which happens on a floor where
people cover for each other - signing out at one has to end both, or the
window simply moves to the machine they did not touch.

WHAT IT PROVES, on a scratch database:

  * a confirmed code works, so the checks below are about the stand-down and
    not about a broken fixture;
  * standing down refuses that same token on its next use;
  * it refuses a token issued at a DIFFERENT machine too, which is the half a
    cleared header cannot do;
  * sliding a dead confirmation does not resurrect it - the counter travels
    with the token rather than being re-read from the row;
  * their password and their code still work afterwards, because this says
    "not standing here now" and not "no longer works here";
  * a token issued BEFORE any of this existed still works, so the upgrade
    does not throw a shop's whole floor out mid-shift;
  * and the till's own session answers the endpoint rather than erroring,
    because the front end calls it on every sign-out including the ones where
    nobody was named.

Run: python qa/signing-out-means-signed-out.py [--plant]
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "signing-out-means-signed-out.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")

from app import auth, tenancy                                       # noqa: E402
from app.database import Base, engine, job_session                  # noqa: E402
from app.models import Branch, Pharmacy, Terminal, User             # noqa: E402
from app.services import at_the_counter, pins, portal_tokens        # noqa: E402

PASSWORD = "a-password-nobody-guesses-1"
CODE = "7318"


def a_shop_with_two_tills():
    """One shop, one cashier with a code, and two machines she could stand at."""
    Base.metadata.create_all(bind=engine)
    db = job_session()
    with tenancy.unscoped():
        shop = Pharmacy(name="Avondale Pharmacy")
        db.add(shop)
        db.commit()
        tenancy.set_current_pharmacy(shop.id)
        branch = Branch(pharmacy_id=shop.id, code="AVD", name="Avondale",
                        address="4 King George Road", city="Harare")
        db.add(branch)
        db.commit()
        people = {}
        for name, full, role in (("ruth", "Ruth Madziva", "admin"),
                                 ("nomsa", "Nomsa Dube", "cashier")):
            row = User(pharmacy_id=shop.id, username=name, full_name=full,
                       role=role, active=True, branch_id=branch.id,
                       password_hash=auth.hash_password(PASSWORD))
            db.add(row)
            people[name] = row
        db.commit()
        pins.set_pin(db, people["nomsa"], CODE)
        tills = {}
        for name, no, code in (("one", "1", "AAAAAA"), ("two", "2", "BBBBBB")):
            row = Terminal(pharmacy_id=shop.id, name=f"Till {no}",
                           branch_id=branch.id, till_no=no, code=code,
                           status="live", machine=f"a guard's machine {no}")
            db.add(row)
            tills[name] = row
        db.commit()
        return (db, shop.id, {k: v.id for k, v in people.items()},
                {k: v.id for k, v in tills.items()})


def _nomsa(db, people):
    with tenancy.unscoped():
        return db.get(User, people["nomsa"])


def _session_user(db, people):
    with tenancy.unscoped():
        return db.get(User, people["ruth"])


# --------------------------------------------------------------- the checks --

def a_code_works_first(db, people, tills) -> list[str]:
    """The fixture, asserted. Everything below is about what changes."""
    with tenancy.unscoped():
        till = db.get(Terminal, tills["one"])
        token = at_the_counter.confirm(db, who=_nomsa(db, people), pin=CODE,
                                       terminal=till)
        who = at_the_counter.read_actor(db, token, _session_user(db, people))
    if who.id != people["nomsa"]:
        return ["FAIL  a freshly confirmed code did not resolve to the person "
                "it names, so nothing below this means anything"]
    return ["ok    a confirmed code names the person who entered it"]


def standing_down_kills_it(db, people, tills) -> list[str]:
    """The headline: the same token stops working."""
    said = []
    with tenancy.unscoped():
        till = db.get(Terminal, tills["one"])
        token = at_the_counter.confirm(db, who=_nomsa(db, people), pin=CODE,
                                       terminal=till)
        at_the_counter.stand_down(db, _nomsa(db, people))
        try:
            at_the_counter.read_actor(db, token, _session_user(db, people))
            said.append("FAIL  a confirmation still names somebody who has "
                        "signed out. The trail will go on recording work "
                        "against a person who is not in the building")
        except at_the_counter.NotConfirmed as exc:
            if "signed out" not in str(exc):
                said.append(f"FAIL  refused, but the sentence does not say "
                            f"why: {str(exc)[:100]}")
            else:
                said.append("ok    standing down refused the confirmation it "
                            "was holding")
    return said


def it_reaches_the_other_machine(db, people, tills) -> list[str]:
    """The half a cleared browser header cannot do.

    On a floor where people cover for each other the same person is confirmed
    at two counters inside an hour. If signing out at one only convinced that
    browser, the window would simply move to the machine they did not touch.
    """
    said = []
    with tenancy.unscoped():
        one = db.get(Terminal, tills["one"])
        two = db.get(Terminal, tills["two"])
        at_one = at_the_counter.confirm(db, who=_nomsa(db, people), pin=CODE,
                                        terminal=one)
        at_two = at_the_counter.confirm(db, who=_nomsa(db, people), pin=CODE,
                                        terminal=two)
        # She signs out at the first one.
        at_the_counter.stand_down(db, _nomsa(db, people))
        for where, token in (("the machine she signed out at", at_one),
                             ("the other machine", at_two)):
            try:
                at_the_counter.read_actor(db, token, _session_user(db, people))
                said.append(f"FAIL  her confirmation at {where} survived her "
                            f"signing out")
            except at_the_counter.NotConfirmed:
                said.append(f"ok    her confirmation at {where} was refused")
    return said


def sliding_does_not_resurrect(db, people, tills) -> list[str]:
    """A dead confirmation cannot be renewed into a live one.

    `slide` exists so somebody serving a queue is not asked again by a clock.
    It carries the counter through rather than re-reading the row, because
    re-reading would quietly bring a stood-down token back to life - and
    sliding happens automatically on every response, so nobody would see it.
    """
    said = []
    with tenancy.unscoped():
        till = db.get(Terminal, tills["one"])
        token = at_the_counter.confirm(db, who=_nomsa(db, people), pin=CODE,
                                       terminal=till)
        at_the_counter.stand_down(db, _nomsa(db, people))
        slid = at_the_counter.slide(token)
        try:
            at_the_counter.read_actor(db, slid, _session_user(db, people))
            said.append("FAIL  sliding a stood-down confirmation brought it "
                        "back to life, and sliding happens on every response")
        except at_the_counter.NotConfirmed:
            said.append("ok    sliding a stood-down confirmation keeps it dead")
    return said


def she_still_works_here(db, people, tills) -> list[str]:
    """Going home is not the same as being deactivated."""
    said = []
    with tenancy.unscoped():
        till = db.get(Terminal, tills["one"])
        again = at_the_counter.confirm(db, who=_nomsa(db, people), pin=CODE,
                                       terminal=till)
        try:
            who = at_the_counter.read_actor(db, again, _session_user(db, people))
            ok = who.id == people["nomsa"]
        except at_the_counter.NotConfirmed as exc:
            ok = False
            said.append(f"FAIL  her code no longer works after signing out: "
                        f"{str(exc)[:110]}. Going home has disabled her")
        if ok:
            said.append("ok    her code works again straight away, so signing "
                        "out did not disable her")
        if not auth.verify_password(PASSWORD, _nomsa(db, people).password_hash):
            said.append("FAIL  her password stopped working when she signed "
                        "out")
        else:
            said.append("ok    her password still works")
    return said


def an_old_token_survives_the_upgrade(db, people) -> list[str]:
    """A confirmation already in circulation is not thrown out by shipping this.

    Every token signed before the counter existed carries no counter at all,
    and a missing one reads as nought. Were it read as anything else, the
    release would refuse every live confirmation in every pharmacy at the
    moment it deployed - a whole floor asked to re-enter codes mid-sale.
    """
    said = []
    with tenancy.unscoped():
        nomsa = _nomsa(db, people)
        # Reset the counter so "no counter in the token" is the only
        # difference between this and a current one.
        nomsa.actor_epoch = 0
        db.commit()
        old = portal_tokens.issue(kind=at_the_counter.KIND,
                                  subject_id=nomsa.id,
                                  ttl=at_the_counter.BACKSTOP_SECONDS)
        try:
            at_the_counter.read_actor(db, old, _session_user(db, people))
            said.append("ok    a confirmation signed before this existed "
                        "still works, so the upgrade interrupts nobody")
        except at_the_counter.NotConfirmed as exc:
            said.append(f"FAIL  a confirmation signed before this existed is "
                        f"refused ({str(exc)[:90]}), so deploying it asks "
                        f"every counter to re-enter codes mid-sale")
    return said


def the_endpoint_answers_for_a_till(db, people, tills) -> list[str]:
    """The front end calls this on every sign-out, named or not."""
    from fastapi.testclient import TestClient

    import app.main as main
    from app.services import the_shop

    said = []
    client = TestClient(main.app)

    with tenancy.unscoped():
        till = db.get(Terminal, tills["one"])
        shop_token = auth.create_token(the_shop.for_terminal(db, till), db,
                                       terminal_id=till.id)
        person = auth.create_token(_nomsa(db, people), db)

    got = client.post("/api/auth/stand-down",
                      headers={"Authorization": f"Bearer {shop_token}"})
    if got.status_code != 200:
        said.append(f"FAIL  signing out on a till with nobody named returned "
                    f"{got.status_code}, and the front end calls this every "
                    f"time somebody signs out")
    elif got.json().get("stood_down") is not False:
        said.append("FAIL  the till's own session reported standing somebody "
                    "down, and there was nobody to stand down")
    else:
        said.append("ok    signing out on a till with nobody named answers "
                    "plainly instead of erroring")

    got = client.post("/api/auth/stand-down",
                      headers={"Authorization": f"Bearer {person}"})
    if got.status_code != 200 or not got.json().get("stood_down"):
        said.append(f"FAIL  a person signing out was not stood down "
                    f"({got.status_code}: {got.text[:100]})")
    else:
        said.append("ok    a person signing out is stood down, and the reply "
                    "says so in a sentence")
    return said


def report() -> int:
    db, shop_id, people, tills = a_shop_with_two_tills()

    lines: list[str] = []
    lines += a_code_works_first(db, people, tills)
    lines += standing_down_kills_it(db, people, tills)
    lines += it_reaches_the_other_machine(db, people, tills)
    lines += sliding_does_not_resurrect(db, people, tills)
    lines += she_still_works_here(db, people, tills)
    lines += an_old_token_survives_the_upgrade(db, people)
    lines += the_endpoint_answers_for_a_till(db, people, tills)

    for line in lines:
        print(line)
    bad = [l for l in lines if l.startswith("FAIL")]
    print()
    if bad:
        print(f"{len(bad)} of {len(lines)} checks failed.")
        return 1
    print(f"All {len(lines)} checks passed. Going home stops the system "
          f"believing you are standing there.")
    return 0


def plant() -> int:
    """Stop `read_actor` comparing the counter, which is the whole control."""
    import subprocess

    target = ROOT / "backend" / "app" / "services" / "at_the_counter.py"
    src = target.read_text(encoding="utf-8")
    broken = src.replace(
        "        if stood_down_at < int(getattr(who, \"actor_epoch\", 0) or 0):",
        "        if False:  # planted", 1)
    if broken == src:
        print("FAIL  could not plant: `read_actor` no longer compares the "
              "counter where this guard expects it to, so plant mode is "
              "testing nothing")
        return 1

    # IN A FRESH PROCESS: this one has already imported
    # `app.services.at_the_counter`, and rewriting a file under a module in
    # `sys.modules` changes nothing.
    target.write_text(broken, encoding="utf-8")
    try:
        done = subprocess.run([sys.executable, "-E", str(Path(__file__).resolve())],
                              capture_output=True, text=True,
                              cwd=str(ROOT / "backend"))
        bad = done.returncode != 0
        said = (done.stdout or "") + (done.stderr or "")
    finally:
        target.write_text(src, encoding="utf-8")
    if bad:
        print("ok  planted fault caught: somebody signed out and their "
              "confirmation went on naming them")
        return 0
    print("FAIL  the planted fault went unreported")
    print(said[-1500:])
    return 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
