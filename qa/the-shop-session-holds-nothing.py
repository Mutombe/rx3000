# -*- coding: utf-8 -*-
"""A till is signed in as the shop, and the shop may do nothing at all.

WHY THIS GUARD EXISTS

A till now holds a session of its own so that nobody types a password on a
counter after the machine is installed. That session is the whole reason the
login page can disappear from a shop floor, and it is also the most dangerous
object in the product, because it is long-lived, it sits unattended on a
machine twelve people walk past, and its token is readable by anybody standing
there.

What makes it safe is one property: it holds nothing. Its role appears in no
capability's list and is deliberately absent from `auth.ROLES`, so
`permissions.role_has` answers False for every capability in the product and
there is no row a pharmacy could add on the role matrix to change it.

That property is one line away from being lost, in two directions:

  * **Adding the role to a capability's default list.** One word in
    `CAPABILITIES` and every till in the estate holds that capability, on a
    session nobody is standing at.
  * **Making the parent a person.** The obvious shortcut is to let the session
    of whoever enrolled the machine BE the machine's session. An administrator
    enrols a till on Monday and that till holds an administrator's authority
    until somebody notices - head office reachable from the shop floor by
    doing nothing at all.

Neither would show up as a failure. Both would look like a till that worked.

WHAT IT PROVES, on a scratch database through the real HTTP stack:

  * the shop's session is refused every capability the product declares,
    which is the headline;
  * head office refuses it specifically, by status code, because that is the
    screen the whole question was about;
  * it can still READ what a counter has to read - a till that cannot look up
    a price is not a till;
  * it cannot be signed into, with its own stored sentinel or anything else;
  * withdrawing the machine from head office stops its session within one
    request, which is what lets the session be long-lived at all;
  * a session's length is graded by what it can reach: days for a till, the
    short one for somebody who can reach past their own counter, the standing
    one for everybody else;
  * and nobody is invented in the trail: an unattributed write on a till
    records the machine, not a member of staff with the branch's name.

Run: python qa/the-shop-session-holds-nothing.py [--plant]
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "the-shop-holds-nothing.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")

from app import auth, tenancy                                     # noqa: E402
from app.database import Base, engine, job_session                # noqa: E402
from app.models import Branch, Pharmacy, Product, Terminal, User  # noqa: E402
from app.services import permissions, terminals, the_shop         # noqa: E402

PASSWORD = "a-password-nobody-guesses-1"


def a_shop_with_an_enrolled_till():
    """One shop, a till the shop has vouched for, and two members of staff."""
    Base.metadata.create_all(bind=engine)
    db = job_session()
    with tenancy.unscoped():
        shop = Pharmacy(name="Southerton Pharmacy")
        db.add(shop)
        db.commit()
        tenancy.set_current_pharmacy(shop.id)
        branch = Branch(pharmacy_id=shop.id, code="STN", name="Southerton",
                        address="9 Highfield Road", city="Harare")
        db.add(branch)
        db.commit()
        people = {}
        for name, full, role in (("grace", "Grace Chikomba", "admin"),
                                 ("tendai", "Tendai Moyo", "cashier")):
            row = User(pharmacy_id=shop.id, username=name, full_name=full,
                       role=role, active=True, branch_id=branch.id,
                       password_hash=auth.hash_password(PASSWORD))
            db.add(row)
            people[name] = row
        db.commit()
        db.add(Product(
            pharmacy_id=shop.id, name="Amoxicillin 250mg",
            stock_code="AMOX250", category="medicine", units_per_pack=1,
            cost_price=4.0, unit_price=9.0, quantity_on_hand=120,
            reorder_level=10))
        db.commit()
        # The machine, enrolled the way an administrator enrols one.
        till = Terminal(pharmacy_id=shop.id, name="Till 1", branch_id=branch.id,
                        till_no="1", code="ZZZZZZ", status="live",
                        machine="a guard's machine")
        db.add(till)
        db.commit()
        return db, shop.id, branch.id, till.id, {k: v.id for k, v in people.items()}


def the_shops_own_session(db, till_id):
    """The bearer an enrolled machine holds, and the principal behind it."""
    with tenancy.unscoped():
        till = db.get(Terminal, till_id)
        who = the_shop.for_terminal(db, till)
        return auth.create_token(who, db, terminal_id=till.id), who


# --------------------------------------------------------------- the checks --

def holds_no_capability(db, till_id, people) -> list[str]:
    """Every capability the product declares, asked of the shop's session.

    Asked of all of them rather than a sample, because the fault this is for
    is one word added to one capability's list, and a sample is exactly how
    that gets through.
    """
    said = []
    _, who = the_shops_own_session(db, till_id)
    with tenancy.unscoped():
        tenancy.set_current_pharmacy(who.pharmacy_id)
        held = [key for key, *_ in permissions.CAPABILITIES
                if permissions.check(db, who, key)["allowed"]]
    if held:
        said.append(f"FAIL  the shop's own session holds {len(held)} "
                    f"capabilit{'y' if len(held) == 1 else 'ies'}, and should "
                    f"hold none: {', '.join(sorted(held)[:6])}")
    else:
        said.append(f"ok    refused all {len(permissions.CAPABILITIES)} "
                    f"capabilities the product declares")

    # And the role is not one a pharmacy can be offered in a dropdown, which
    # is what keeps the role matrix from being able to grant it something.
    if the_shop.ROLE in auth.ROLES:
        said.append(f"FAIL  '{the_shop.ROLE}' is in auth.ROLES, so the role "
                    f"matrix offers it and a pharmacy can grant it a "
                    f"capability by hand")
    else:
        said.append(f"ok    '{the_shop.ROLE}' is not a role the matrix offers")
    return said


def cannot_be_signed_into(db, till_id) -> list[str]:
    """No password verifies against the principal, including its own sentinel."""
    said = []
    _, who = the_shops_own_session(db, till_id)
    tries = [the_shop.NO_PASSWORD, "", "admin123", PASSWORD, who.username]
    opened = [t for t in tries if auth.verify_password(t, who.password_hash)]
    if opened:
        said.append("FAIL  the till's principal can be signed into, so the "
                    "machine's session is reachable with a password instead "
                    "of only with the enrolment")
    else:
        said.append(f"ok    none of {len(tries)} passwords verify against the "
                    f"till's principal, its own stored sentinel included")

    if who.pin_hash:
        said.append("FAIL  the till's principal holds a PIN, so the machine "
                    "could be named at its own counter and vouch for itself")
    else:
        said.append("ok    the till's principal holds no code, so it cannot "
                    "be named at a counter")
    return said


def the_session_is_graded(db, people, till_id) -> list[str]:
    """Days for a till, the short one for reach, the standing one otherwise."""
    from app.config import settings

    said = []
    with tenancy.unscoped():
        grace = db.get(User, people["grace"])     # admin: reaches the estate
        tendai = db.get(User, people["tendai"])   # cashier: her own counter
        _, till = the_shops_own_session(db, till_id)
        tenancy.set_current_pharmacy(grace.pharmacy_id)
        hours = {
            "a till": auth.session_hours(till, db).total_seconds() / 3600,
            "an administrator": auth.session_hours(grace, db).total_seconds() / 3600,
            "a cashier": auth.session_hours(tendai, db).total_seconds() / 3600,
        }
    want_till = settings.TOKEN_TTL_TILL_DAYS * 24
    if abs(hours["a till"] - want_till) > 0.01:
        said.append(f"FAIL  a till's session lasts {hours['a till']:.0f}h, "
                    f"expected {want_till:.0f}h")
    elif hours["an administrator"] >= hours["a cashier"]:
        said.append(f"FAIL  an administrator's session "
                    f"({hours['an administrator']:.0f}h) is not shorter than "
                    f"a cashier's ({hours['a cashier']:.0f}h), so the session "
                    f"that can reach the most lasts the longest")
    else:
        said.append(f"ok    graded: a till {hours['a till']:.0f}h, a cashier "
                    f"{hours['a cashier']:.0f}h, an administrator "
                    f"{hours['an administrator']:.0f}h")
    return said


def a_withdrawn_machine_stops(client, db, till_id) -> list[str]:
    """Closing the terminal ends every session it issued, within one request.

    This is what lets the session be long-lived at all. Without it the expiry
    would be the only thing between a copied token and a working till, and the
    only way to withdraw one would be to rotate the signing key for the whole
    deployment.
    """
    said = []
    token, _ = the_shops_own_session(db, till_id)
    head = {"Authorization": f"Bearer {token}"}

    before = client.get("/api/auth/me", headers=head)
    if before.status_code != 200:
        return [f"FAIL  the shop's own session could not even read "
                f"/api/auth/me ({before.status_code}: "
                f"{before.text[:120]}), so nothing below means anything"]
    said.append("ok    the shop's own session reads its own /api/auth/me")

    with tenancy.unscoped():
        row = db.get(Terminal, till_id)
        tenancy.set_current_pharmacy(row.pharmacy_id)
        terminals.close(db, row)

    after = client.get("/api/auth/me", headers=head)
    if after.status_code != 401:
        said.append(f"FAIL  the machine was withdrawn and its session still "
                    f"works ({after.status_code}). A till's session is long "
                    f"lived, so this check is the only way to take one back")
    else:
        said.append("ok    withdrawing the machine ended its session on the "
                    "next request")

    # Put it back, so the checks after this one have a live machine.
    with tenancy.unscoped():
        row = db.get(Terminal, till_id)
        row.status = "live"
        db.commit()
    return said


def head_office_refuses_it(client, db, till_id) -> list[str]:
    """The screen the whole question was about, asked by status code."""
    said = []
    token, _ = the_shops_own_session(db, till_id)
    head = {"Authorization": f"Bearer {token}"}
    # ALL FIVE THAT WERE OPEN, and the two reads that sit behind a role.
    # Five head-office routes checked only that a session existed when this
    # guard was written, and this is the list that keeps them shut. The
    # `/capabilities` route is deliberately absent: it is the product's own
    # catalogue with no row of anybody's in it.
    for path in ("/api/hq/overview", "/api/hq/user-types", "/api/hq/pins",
                 "/api/hq/branches/1/people",
                 "/api/auth/users", "/api/admin/audit/paged"):
        got = client.get(path, headers=head)
        if got.status_code in (200, 201):
            said.append(f"FAIL  the shop's own session opened {path} "
                        f"({got.status_code}). Head office is reachable from "
                        f"a counter nobody is standing at")
        else:
            said.append(f"ok    {path} refused it ({got.status_code})")

    asked = client.post("/api/hq/check", headers=head,
                       json={"capability": "sale.void", "amount": 0.0})
    if asked.status_code in (200, 201):
        said.append("FAIL  the shop's own session could ask /api/hq/check who "
                    "holds what, which is a map of where this pharmacy's "
                    "authority sits")
    else:
        said.append(f"ok    /api/hq/check refused it ({asked.status_code})")
    return said


def a_counter_can_still_read(client, db, till_id) -> list[str]:
    """A till that cannot look a price up is not a till.

    The reason "holds nothing" is affordable: of 357 GET routes, 33 sit behind
    a capability or a role and every one of them is back-office. If that ever
    stops being true, this is what says so - and it says so as a product
    failure rather than as a security one.
    """
    said = []
    token, _ = the_shops_own_session(db, till_id)
    head = {"Authorization": f"Bearer {token}"}
    for path in ("/api/products?q=amox", "/api/auth/roster", "/api/branches"):
        got = client.get(path, headers=head)
        if got.status_code != 200:
            said.append(f"FAIL  a till cannot read {path} "
                        f"({got.status_code}: {got.text[:100]}). A counter "
                        f"that cannot look things up has to ask for a "
                        f"password, which is the thing this removes")
        else:
            said.append(f"ok    a till reads {path}")
    return said


def nobody_is_invented(db, till_id) -> list[str]:
    """The trail records a machine, not a member of staff with a branch's name."""
    said = []
    _, who = the_shops_own_session(db, till_id)
    if not the_shop.is_the_shop(who):
        said.append("FAIL  the till's principal does not answer as a till, so "
                    "the audit trail and the one-code path both read it as a "
                    "person who signed in")
    else:
        said.append("ok    the principal answers as a till, so the trail can "
                    "say nobody was named rather than naming it")

    from app.services import user_types
    if user_types.of(who) != the_shop.KIND:
        said.append(f"FAIL  the principal's kind is "
                    f"'{user_types.of(who)}', not '{the_shop.KIND}'")
    elif not user_types.may_use_application(who):
        said.append("FAIL  the principal cannot reach the application at all, "
                    "so an enrolled till gets 403 on every screen")
    else:
        said.append("ok    a fourth kind, admitted to the application and "
                    "holding nothing in it")

    # And it is not counted among staff who have no code, or a pharmacy would
    # be told its till is a person who cannot sign for a controlled handover.
    with tenancy.unscoped():
        tenancy.set_current_pharmacy(who.pharmacy_id)
        report = user_types.pin_report(db)
    named = [r["username"] for r in report["without_pin"]]
    if who.username in named:
        said.append("FAIL  the till is listed as a member of staff with no "
                    "code, so every pharmacy is told to go and give its till "
                    "a PIN")
    else:
        said.append("ok    the till is not counted among staff without a code")
    return said


def report() -> int:
    from fastapi.testclient import TestClient

    db, shop_id, branch_id, till_id, people = a_shop_with_an_enrolled_till()
    import app.main as main

    client = TestClient(main.app)

    lines: list[str] = []
    lines += holds_no_capability(db, till_id, people)
    lines += cannot_be_signed_into(db, till_id)
    lines += the_session_is_graded(db, people, till_id)
    lines += nobody_is_invented(db, till_id)
    lines += head_office_refuses_it(client, db, till_id)
    lines += a_counter_can_still_read(client, db, till_id)
    lines += a_withdrawn_machine_stops(client, db, till_id)

    for line in lines:
        print(line)
    bad = [l for l in lines if l.startswith("FAIL")]
    print()
    if bad:
        print(f"{len(bad)} of {len(lines)} checks failed.")
        return 1
    print(f"All {len(lines)} checks passed. A till is signed in as the shop, "
          f"and the shop may do nothing.")
    return 0


def plant() -> int:
    """Give the till's role a capability, the way one word would.

    The fault this reintroduces is the realistic one: somebody adds the role
    to a capability's default list - to make something work on a till without
    a code - and every till in the estate holds it, unattended.
    """
    import subprocess

    target = ROOT / "backend" / "app" / "services" / "permissions.py"
    src = target.read_text(encoding="utf-8")
    # `sale.discount` is an ordinary counter capability, which is exactly the
    # kind somebody would be tempted to hand a till.
    broken = src.replace(
        '("sale.discount",',
        '("sale.discount",  # planted\n     ', 1)
    needle = None
    for line in src.splitlines():
        if line.strip().startswith('("sale.discount"') and "(" in line:
            needle = line
            break
    if needle is None:
        print("FAIL  could not plant: `sale.discount` is no longer declared "
              "where this guard expects it, so plant mode is testing nothing")
        return 1
    # Add the till's role to that capability's list of roles.
    import re
    planted = re.sub(r'(\("sale\.discount",.*?\()([^)]*)(\))',
                     lambda m: m.group(1) + m.group(2).rstrip().rstrip(",")
                     + f', "{the_shop.ROLE}",' + m.group(3),
                     src, count=1, flags=re.S)
    if planted == src:
        print("FAIL  could not plant: the declaration's shape has changed, so "
              "plant mode is testing nothing")
        return 1

    # IN A FRESH PROCESS, because this one has already imported
    # `app.services.permissions`. Rewriting the file under a module already in
    # `sys.modules` changes nothing, and the plant would report "no fault
    # found" while testing the unmodified code.
    target.write_text(planted, encoding="utf-8")
    try:
        done = subprocess.run([sys.executable, "-E", str(Path(__file__).resolve())],
                              capture_output=True, text=True,
                              cwd=str(ROOT / "backend"))
        bad = done.returncode != 0
        said = (done.stdout or "") + (done.stderr or "")
    finally:
        target.write_text(src, encoding="utf-8")
    if bad:
        print("ok  planted fault caught: the till's role was given a "
              "capability and the shop's own session held it")
        return 0
    print("FAIL  the planted fault went unreported")
    print(said[-1500:])
    return 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
