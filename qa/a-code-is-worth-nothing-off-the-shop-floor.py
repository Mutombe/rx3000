# -*- coding: utf-8 -*-
"""Four digits work at the counter they belong to, and nowhere else.

WHY THIS GUARD EXISTS

A four-digit code is not a password and was never meant to be one. Ten
thousand combinations is nothing; what makes it defensible is that it is worth
nothing away from the counter it belongs to. Everything else about the
mechanism - the five-failure lockout, the tapped name, the twenty-minute
backstop - assumes that.

Nothing in an HTTP request says where the counter is. So the pharmacy says it
once, per machine, and `services/terminals` holds the claim.

THE SHAPE OF THE FAULT THIS CATCHES

It leaves no trace when it is missing. A code honoured on a laptop at home
looks exactly like a code honoured at the till: the same 200, the same token,
the same audit row. There is no error to notice, nothing in the log, and the
screen is identical. The only way to know whether the rule is in force is to
try the thing it forbids and look at the answer.

It is also the easiest piece in the whole feature to lose. `X-Terminal` is one
spread in one object literal in `api.ts`; the check is one `if` in
`at_the_counter.confirm`; the arming rule is one query in
`terminals.required`. Any of the three could be refactored away by somebody
tidying up, and nothing anywhere would fail.

WHAT IT PROVES, on a scratch database through the real HTTP stack:

  * BEFORE the shop has vouched for anything, a code works exactly as it did
    before this existed. That is not a loophole, it is the upgrade path: a
    release that made the rule absolute would take the till lock away from
    every pharmacy already running this product.
  * ONCE one machine is enrolled, the same code on a machine with no
    enrolment is refused - and the refusal says what to do.
  * A withdrawn machine is refused, and a password still works there.
  * Another pharmacy's terminal is refused, so the header cannot be used to
    borrow somebody else's shop floor.
  * A confirmation already in hand is void off the terminal, because a token
    lives twenty minutes and could otherwise be carried away inside it.
  * Eleven wrong codes across three different names pause the MACHINE, which
    is the hole `pins.check` cannot see: it counts per account, so four tries
    each on three people locks nobody out.
  * And a right code afterwards clears the count, because the counter is
    there to catch a search through the staff list rather than to tally how
    clumsy a counter is.

Run: python qa/a-code-is-worth-nothing-off-the-shop-floor.py [--plant]
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

#: A GUARD GETS ITS OWN DATABASE, SET BEFORE THE IMPORT. `app.database` builds
#: its engine at import time, so setting this afterwards would plant a
#: pharmacy in whatever database the developer was last working on.
SCRATCH = Path(tempfile.gettempdir()) / "code-off-the-shop-floor.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")

from app import auth, tenancy                                  # noqa: E402
from app.database import Base, engine, job_session             # noqa: E402
from app.models import Branch, Pharmacy, Terminal, User        # noqa: E402
from app.services import pins, portal_tokens, terminals        # noqa: E402

PASSWORD = "a-password-nobody-guesses-1"
JANE_CODE = "5837"
MARY_CODE = "6194"
TENDAI_CODE = "4712"


def two_pharmacies():
    """One shop with three staff and a till, and a second shop next door.

    The second one is not decoration: a terminal header is a string somebody
    can set, and "this machine is in a shop" has to mean "in THIS shop".
    """
    Base.metadata.create_all(bind=engine)
    db = job_session()
    with tenancy.unscoped():
        ours = Pharmacy(name="Southerton Pharmacy")
        theirs = Pharmacy(name="Chinamano Pharmacy")
        db.add_all([ours, theirs])
        db.commit()

        here = Branch(pharmacy_id=ours.id, code="STN", name="Southerton",
                      address="4 Highfield Road", city="Harare")
        over_there = Branch(pharmacy_id=theirs.id, code="CHN",
                            name="Chinamano", address="18 Chinamano Avenue",
                            city="Harare")
        db.add_all([here, over_there])
        db.commit()

        jane = User(pharmacy_id=ours.id, username="jane", full_name="Jane Moyo",
                    role="cashier", active=True,
                    password_hash=auth.hash_password(PASSWORD))
        mary = User(pharmacy_id=ours.id, username="mary",
                    full_name="Mary Chirwa", role="pharmacist", active=True,
                    password_hash=auth.hash_password(PASSWORD))
        tendai = User(pharmacy_id=ours.id, username="tendai",
                      full_name="Tendai Ncube", role="assistant", active=True,
                      password_hash=auth.hash_password(PASSWORD))
        db.add_all([jane, mary, tendai])
        db.commit()
        pins.set_pin(db, jane, JANE_CODE)
        pins.set_pin(db, mary, MARY_CODE)
        pins.set_pin(db, tendai, TENDAI_CODE)
        return db, ours.id, theirs.id, here.id, over_there.id, \
            jane.id, mary.id, tendai.id


def _enrol(db, *, pharmacy_id: int, branch_id: int, name: str,
           status: str = "live") -> str:
    """A machine the shop has vouched for, and its token.

    Built directly rather than through the HTTP claim, because what is under
    test here is whether the token is HONOURED - the claim flow has its own
    coverage in the router. Minting through `portal_tokens` with the real kind
    is what makes this a true test of the read path.
    """
    with tenancy.unscoped():
        row = Terminal(pharmacy_id=pharmacy_id, branch_id=branch_id,
                       name=name, code=name.upper()[:6].ljust(6, "X"),
                       status=status, till_no="2")
        db.add(row)
        db.commit()
        return portal_tokens.issue(kind=terminals.TOKEN_KIND,
                                   subject_id=row.id,
                                   ttl=terminals.TOKEN_SECONDS)


def faults() -> list[str]:
    from fastapi.testclient import TestClient

    from app.main import app

    bad: list[str] = []
    (db, ours, theirs, here, over_there,
     jane_id, mary_id, tendai_id) = two_pharmacies()
    client = TestClient(app)

    signed_in = client.post("/api/auth/login",
                            json={"username": "jane", "password": PASSWORD})
    if signed_in.status_code != 200:
        return [f"the cashier could not sign in ({signed_in.status_code}), so "
                f"this guard proves nothing"]
    jane = {"Authorization": f"Bearer {signed_in.json()['access_token']}"}

    def offer_code(pin, user_id, headers=None):
        return client.post("/api/auth/unlock", json={"pin": pin,
                                                     "user_id": user_id},
                           headers={**jane, **(headers or {})})

    # ---- 1. BEFORE ANY MACHINE IS ENROLLED, NOTHING CHANGES ---------------
    #
    # The upgrade path, and the reason this release is safe to ship: a
    # pharmacy that has vouched for nothing behaves exactly as it did.
    first = offer_code(MARY_CODE, mary_id)
    if first.status_code != 200:
        bad.append(
            f"a code was refused ({first.status_code}: {first.text[:140]}) in "
            f"a pharmacy that has enrolled no machines. That is not a "
            f"tightening, it is every existing shop losing its till lock on "
            f"upgrade, with nothing on screen but an instruction to go and "
            f"enrol something")
    carried = (first.json().get("actor_token") or "") if first.status_code == 200 else ""

    # ---- 2. ONE ENROLMENT ARMS THE RULE -----------------------------------
    ours_token = _enrol(db, pharmacy_id=ours, branch_id=here,
                        name="Front counter 1")

    bare = offer_code(MARY_CODE, mary_id)
    if bare.status_code == 200:
        bad.append(
            "a code was accepted with no `X-Terminal` at all, in a pharmacy "
            "that HAS enrolled a machine. Four digits are only safe because "
            "they are worth nothing away from the counter, so this is the "
            "whole claim gone - and it leaves no trace, because an accepted "
            "code looks identical wherever it was typed")
    elif terminals.NOT_ENROLLED[:40] not in bare.text:
        bad.append(
            "a code on an un-enrolled machine was refused without saying "
            "what to do about it. The person reading that is standing at a "
            "counter with a customer, and 'forbidden' sends them to support")

    good = offer_code(MARY_CODE, mary_id, {"X-Terminal": ours_token})
    if good.status_code != 200:
        bad.append(
            f"the right code on the shop's OWN enrolled machine was refused "
            f"({good.status_code}: {good.text[:160]}). The rule is supposed "
            f"to narrow where a code works, not stop it working")

    # ---- 3. A WITHDRAWN MACHINE, AND A PASSWORD STILL WORKS THERE ---------
    closed_token = _enrol(db, pharmacy_id=ours, branch_id=here,
                          name="Scrapped till", status="closed")
    withdrawn = offer_code(MARY_CODE, mary_id, {"X-Terminal": closed_token})
    if withdrawn.status_code == 200:
        bad.append(
            "a code was accepted on a machine whose enrolment had been "
            "withdrawn. `close()` is the ONLY revocation this feature has - a "
            "signed token cannot be recalled - so a withdrawal that does not "
            "take effect means a stolen or scrapped machine keeps working")
    again = client.post("/api/auth/login",
                        json={"username": "jane", "password": PASSWORD})
    if again.status_code != 200:
        bad.append(
            "a username and password stopped working once a machine was "
            "withdrawn. A terminal governs CODES and nothing else; if it can "
            "lock a pharmacy out of signing in, it has become the single "
            "point of failure it was meant to avoid")

    # ---- 4. ANOTHER PHARMACY'S SHOP FLOOR IS NOT THIS ONE'S ---------------
    theirs_token = _enrol(db, pharmacy_id=theirs, branch_id=over_there,
                          name="Their counter")
    borrowed = offer_code(MARY_CODE, mary_id, {"X-Terminal": theirs_token})
    if borrowed.status_code == 200:
        bad.append(
            "a code was accepted on ANOTHER PHARMACY'S terminal. Tenancy is "
            "the boundary between two customers and is never crossed by a "
            "header somebody can set")

    # ---- 5. A CONFIRMATION IN HAND IS VOID OFF THE TERMINAL ---------------
    #
    # A token lives twenty minutes, so without this it could be lifted from a
    # till and used elsewhere inside that window - the one thing the terminal
    # exists to stop, and the signature alone cannot see it.
    if carried:
        away = client.post("/api/stock-takes", json={},
                           headers={**jane, "X-Actor": carried})
        if away.status_code == 200:
            bad.append(
                "a confirmation minted before the shop enrolled anything went "
                "on authorising writes with no terminal. A name is only good "
                "where the code that minted it would be, or a token copied off "
                "a till carries the counter's authority home with somebody")
        elif "X-Actor-Void" not in away.headers:
            bad.append(
                "a write on a machine that cannot honour names was refused "
                "without `X-Actor-Void`, so the till has no way to drop the "
                "name. Without that header it keeps offering a code that is "
                "refused for the same reason every time, which is a loop at "
                "the counter")

    # ---- 6. GUESSING ACROSS NAMES PAUSES THE MACHINE ----------------------
    #
    # The hole `pins.check` cannot see. It counts per ACCOUNT, so four wrong
    # tries each on Jane, Mary and Tendai is twelve guesses with nobody locked
    # out and nothing recorded as unusual.
    wrong = {"X-Terminal": ours_token}
    for who in (jane_id, mary_id, tendai_id):
        for _ in range(4):
            offer_code("0000", who, wrong)
    paused = offer_code(MARY_CODE, mary_id, wrong)
    if paused.status_code == 200:
        bad.append(
            f"twelve wrong codes across three different names left the "
            f"machine accepting them. The per-account lockout "
            f"({pins.MAX_FAILURES} tries) never sees this shape, so without a "
            f"count on the machine a staff grid can be searched four guesses "
            f"at a time")
    elif "stopped accepting" not in paused.text:
        bad.append(
            "the machine refused a code after a run of wrong ones without "
            "saying that the MACHINE had paused. Said to the wrong person - "
            "and it usually is the wrong person - 'you are locked out' is how "
            "a control gets switched off")

    # ---- 7. AND A RIGHT CODE CLEARS THE COUNT -----------------------------
    with tenancy.unscoped():
        db.expire_all()
        row = (db.query(Terminal)
               .filter(Terminal.name == "Front counter 1").first())
        row.code_failures = 3
        row.code_locked_until = None
        db.commit()
    cleared = offer_code(MARY_CODE, mary_id, wrong)
    if cleared.status_code == 200:
        with tenancy.unscoped():
            db.expire_all()
            row = (db.query(Terminal)
                   .filter(Terminal.name == "Front counter 1").first())
            if int(row.code_failures or 0) != 0:
                bad.append(
                    f"a correct code left {row.code_failures} failures "
                    f"standing against the machine. The count is there to "
                    f"catch a search through the staff list, not to tally a "
                    f"busy counter's typing, and a tally that only ever rises "
                    f"pauses an honest till in the end")

    return bad


def report() -> int:
    bad = faults()
    if not bad:
        print("ok  a code works on the counter the shop vouched for, is "
              "refused with no terminal, on a withdrawn one and on another "
              "pharmacy's, cannot be carried off the floor inside its own "
              "lifetime, and a search through the staff list pauses the "
              "machine rather than blaming a person")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) about where a four-digit code is "
          f"worth something\n")
    for line in bad:
        print("  " + line)
    return 1


def plant() -> int:
    """Honour a code wherever a session is, which is what shipped before this.

    Chosen because it is the fault as it would actually recur: somebody
    tidying `confirm` drops the terminal check, every existing test still
    passes, the product behaves identically at the counter, and the only
    difference is that the same four digits now work from anywhere.
    """
    target = ROOT / "backend" / "app" / "services" / "at_the_counter.py"
    src = target.read_text(encoding="utf-8")
    broken = src.replace("        if terminals.required(db):\n"
                         "            raise NotConfirmed(terminals.NOT_ENROLLED)",
                         "        pass", 1)
    if broken == src:
        print("FAIL  could not plant: the terminal check in `confirm` has "
              "moved, so this guard's plant mode is no longer testing "
              "anything")
        return 1
    target.write_text(broken, encoding="utf-8")
    try:
        bad = faults()
    finally:
        target.write_text(src, encoding="utf-8")
    if bad:
        print("ok  planted fault caught: a code was honoured away from the "
              "counter it belongs to, which is invisible from the screen and "
              "from the log")
        return 0
    print("FAIL  the planted fault went unreported. A four-digit code could "
          "go back to working from anywhere without this guard saying a word")
    return 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
