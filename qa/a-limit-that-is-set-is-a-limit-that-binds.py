# -*- coding: utf-8 -*-
"""A ceiling a pharmacy sets is weighed, and a day's spending is measurable.

WHY THIS GUARD EXISTS

`PermissionGrant` has carried `limit_value` and `daily_limit` since it was
written, and the model's own comment says what they are for:

    "may void a sale under twenty dollars, at this branch, until the locum
    leaves, and anything larger needs me"

Neither bound has ever held.

  * The PER-ACT ceiling could not bind because nothing passed an amount.
    `permissions.check` has always accepted `amount=`, and every one of the
    nine real call sites in the product asked `check(db, user, capability)`
    with no figure. The only caller that passed one was the "try it out"
    preview on the permissions screen itself, so a ceiling was enforced in
    the simulator and nowhere else.
  * The DAILY allowance could not bind because a day's spending can only be
    measured from the one record that spans every screen a capability is
    exercised from - the audit trail - and that table carried no `amount` and
    no `capability`. `_used_today` returned "cannot say", and the honest
    `None` was the only reason this was ever visible at all.

So a manager could type "void up to twenty dollars, a hundred a day", save
it, see it on the screen, and the assistant could void anything. That is
worse than no feature: a control nobody set is a gap, and a control somebody
set and watched save is a gap they believe is closed.

WHAT IT PROVES, on a scratch database through the real HTTP stack:

  * a ceiling refuses the act that exceeds it, with the service's own
    sentence and `X-Needs-Approval` where it can be escalated;
  * and allows the one below it, so a bound is a bound and not a block;
  * a daily allowance refuses the act that takes somebody over it, which is
    the half that needed two new columns;
  * a REFUSED act costs nobody their allowance - otherwise five refusals
    would exhaust a day the person never spent;
  * the trail records the figure and the capability, because that is what the
    daily half is read back from;
  * a figure cannot be saved against an act that has no amount to weigh;
  * and every capability the server says is bounded is actually passed to
    `permissions.spend` somewhere - listing one without wiring it puts the
    fields back on the screen with nothing behind them.

Run: python qa/a-limit-that-is-set-is-a-limit-that-binds.py [--plant]
"""
from __future__ import annotations

import os
import re
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "a-limit-that-binds.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")

from app import auth, tenancy                                     # noqa: E402
from app.database import Base, engine, job_session                # noqa: E402
from app.models import (AuditLog, Branch, Pharmacy, Product,      # noqa: E402
                        User, UserPermission)
from app.services import permissions                              # noqa: E402

PASSWORD = "a-password-nobody-guesses-1"

#: One unit costs this, so a correction of N units is worth N x this and the
#: arithmetic in the assertions below is visible rather than derived.
UNIT_COST = 10.0
CEILING = 45.0        # four units is inside it, five is over
ALLOWANCE = 90.0      # two corrections of four units; the third is over


def a_shop_with_a_bounded_assistant():
    """One shop, a manager and a pharmacist, and stock worth a round figure."""
    Base.metadata.create_all(bind=engine)
    db = job_session()
    with tenancy.unscoped():
        shop = Pharmacy(name="Borrowdale Pharmacy")
        db.add(shop)
        db.commit()
        tenancy.set_current_pharmacy(shop.id)
        branch = Branch(pharmacy_id=shop.id, code="BRD", name="Borrowdale",
                        address="12 Harare Drive", city="Harare")
        db.add(branch)
        db.commit()
        people = {}
        for name, full, role in (("ruth", "Ruth Madziva", "admin"),
                                 ("peter", "Peter Nyoni", "pharmacist")):
            row = User(pharmacy_id=shop.id, username=name, full_name=full,
                       role=role, active=True,
                       password_hash=auth.hash_password(PASSWORD))
            db.add(row)
            people[name] = row
        db.commit()
        # One unit per pack, so `Product.unit_cost()` is exactly UNIT_COST
        # and every figure asserted below is the one a person would read.
        product = Product(
            pharmacy_id=shop.id, name="Paracetamol 500mg",
            stock_code="PARA500", category="medicine", units_per_pack=1,
            cost_price=UNIT_COST, unit_price=UNIT_COST * 2,
            quantity_on_hand=500, reorder_level=10)
        db.add(product)
        db.commit()
        # THE BOUND, set the way a pharmacy sets it on the permissions screen.
        db.add(UserPermission(
            pharmacy_id=shop.id, user_id=people["peter"].id,
            capability="stock.adjust", allow=True,
            limit_value=CEILING, daily_limit=ALLOWANCE, escalates=True,
            reason="A guard's bounded pharmacist",
            granted_by_id=people["ruth"].id))
        # A SECOND BOUND, on an act with no way to approve it up. A
        # pharmacist does not hold `stock.write_off` by default, so this is
        # both the entitlement and the ceiling, which is how a pharmacy
        # delegates a write-off to the person at the shelf.
        db.add(UserPermission(
            pharmacy_id=shop.id, user_id=people["peter"].id,
            capability="stock.write_off", allow=True,
            limit_value=CEILING, escalates=True,
            reason="A guard's bounded write-off",
            granted_by_id=people["ruth"].id))
        db.commit()
        return (db, shop.id, branch.id, product.id,
                {k: v.id for k, v in people.items()})


def _settle(db, accepted: int, *, within: float = 10.0) -> bool:
    """Wait until `accepted` audit rows for this capability have landed.

    THE ROW IS NOT WRITTEN BEFORE THE RESPONSE AND THAT IS DELIBERATE.
    `AuditMiddleware` hands it to a worker thread and does not await it, so
    the person at the counter does not wait on an INSERT and a COMMIT - about
    three hundred milliseconds against a hosted database, on every sale.

    Which means a daily allowance is read from rows that may be a moment
    behind the act. Polled rather than slept on a fixed delay, because a
    fixed delay is either flaky or slow and this is the one place the guard
    depends on something it does not control. Returns False on running out,
    so the caller can say "the trail did not settle" rather than report a
    fault that is only this function's patience.

    It is worth naming what this timing means in production: two corrections
    posted in the same instant can both be weighed against the same measured
    day. The allowance is a control on a person working through an afternoon,
    not a lock against a script, and `stock.adjust_threshold` plus the
    per-act ceiling are what stand in front of one large act.
    """
    import time

    deadline = time.monotonic() + within
    while time.monotonic() < deadline:
        with tenancy.unscoped():
            db.expire_all()
            landed = (db.query(AuditLog)
                      .filter(AuditLog.capability == "stock.adjust",
                              AuditLog.status_code < 400).count())
        if landed >= accepted:
            return True
        time.sleep(0.1)
    return False


def faults() -> list[str]:
    from fastapi.testclient import TestClient

    from app.main import app

    bad: list[str] = []
    db, shop_id, branch_id, product_id, who = a_shop_with_a_bounded_assistant()
    client = TestClient(app)

    def sign_in(name: str) -> dict:
        r = client.post("/api/auth/login",
                        json={"username": name, "password": PASSWORD})
        if r.status_code != 200:
            return {}
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    peter = sign_in("peter")
    if not peter:
        return ["the guard's pharmacist could not sign in, so it proves nothing"]

    def correct(units: int):
        """Adjust the shelf by `units`, worth units x UNIT_COST at cost."""
        return client.post("/api/stock/adjust",
                           json={"product_id": product_id,
                                 "quantity_delta": units,
                                 "movement_type": "adjustment",
                                 "reference": "a guard"},
                           headers=peter)

    # ---- 1. OVER THE CEILING IS REFUSED -----------------------------------
    over = correct(5)                                 # 50.00, ceiling is 45
    if over.status_code != 403:
        bad.append(
            f"a correction worth {5 * UNIT_COST:,.2f} against a ceiling of "
            f"{CEILING:,.2f} answered {over.status_code}, not 403. A ceiling "
            f"nobody weighs is the whole defect this guard exists for: a "
            f"manager types it, watches it save, reads it back off the "
            f"screen, and the figure applies to nothing")
    else:
        said = str(over.json().get("detail") or "")
        if f"{CEILING:,.2f}" not in said:
            bad.append(
                f"the refusal does not name the ceiling it hit. It said "
                f"{said!r}. A person told only 'no' asks a colleague for "
                f"their password; `permissions.check` writes the sentence "
                f"that says whose limit it was and how to get past it, and "
                f"this threw it away")
        if not over.headers.get("X-Needs-Approval"):
            bad.append(
                "the refusal carried no `X-Needs-Approval`, so the screen "
                "cannot offer to fetch somebody senior. The grant escalates, "
                "which means over the ceiling is a request for a second "
                "person and not a flat no")

    # ---- 2. AND NOTHING WAS WRITTEN ---------------------------------------
    with tenancy.unscoped():
        db.expire_all()
        on_hand = db.get(Product, product_id).quantity_on_hand
    if on_hand != 500:
        bad.append(
            f"the refused correction moved the shelf anyway: {on_hand} rather "
            f"than 500. A bound that refuses after the write is not a bound")

    # ---- 3. UNDER THE CEILING IS ALLOWED ----------------------------------
    first = correct(4)                                # 40.00
    if first.status_code != 200:
        bad.append(f"a correction inside the ceiling was refused "
                   f"({first.status_code}: {first.text[:200]}). A bound that "
                   f"blocks the work it was scoped to allow is worse than no "
                   f"bound, because the pharmacy's answer is a wider grant")
        return bad

    # ---- 4. THE TRAIL RECORDS WHAT IT WAS WORTH ---------------------------
    #
    # Not bookkeeping. The daily half below is read back from exactly these
    # two columns, so an act that does not record its figure silently raises
    # everybody's remaining allowance for the rest of the day.
    if not _settle(db, 1):
        bad.append("no audit row for the accepted correction landed within "
                   "ten seconds, so nothing below this can be measured")
        return bad
    with tenancy.unscoped():
        db.expire_all()
        rows = (db.query(AuditLog)
                .filter(AuditLog.capability == "stock.adjust",
                        AuditLog.status_code < 400).all())
    if not rows:
        bad.append(
            "no audit row carries `capability='stock.adjust'` and an amount, "
            "so a day's spending cannot be measured at all - which is how a "
            "daily allowance came to be checked against nothing for the life "
            "of the product")
        return bad
    if not any(abs((r.amount or 0) - 4 * UNIT_COST) < 0.01 for r in rows):
        bad.append(
            f"the trail records {[r.amount for r in rows]} where the "
            f"correction was worth {4 * UNIT_COST:,.2f}. The figure recorded "
            f"has to be the one the decision was made on, or the allowance is "
            f"measured against a second, different reading of the same act")

    # ---- 5. A DAY'S ALLOWANCE BINDS ---------------------------------------
    second = correct(4)                               # 80.00 of 90.00
    if second.status_code != 200:
        bad.append(f"the second correction was refused at "
                   f"{2 * 4 * UNIT_COST:,.2f} of an allowance of "
                   f"{ALLOWANCE:,.2f} ({second.text[:160]})")
    if not _settle(db, 2):
        bad.append("the second correction's audit row did not land, so the "
                   "daily allowance below cannot be read")
        return bad
    third = correct(4)                                # would be 120.00
    if third.status_code != 403:
        bad.append(
            f"a third correction took {4 * UNIT_COST:,.2f} past a daily "
            f"allowance of {ALLOWANCE:,.2f} and answered "
            f"{third.status_code}, not 403. Four small corrections in an "
            f"afternoon is the pattern a per-act ceiling cannot see, and it "
            f"is the pattern a daily allowance is set for")
    elif f"{ALLOWANCE:,.2f}" not in str(third.json().get("detail") or ""):
        bad.append(
            f"the refusal does not name the allowance. It said "
            f"{str(third.json().get('detail') or '')!r}")

    # ---- 6. A REFUSAL COSTS NOBODY THEIR ALLOWANCE ------------------------
    #
    # Five refusals would otherwise exhaust a day somebody never spent, and
    # the person would be locked out by their own mistyping.
    _settle(db, 2)
    with tenancy.unscoped():
        peter_row = db.get(User, who["peter"])
    used = permissions._used_today(db, peter_row, "stock.adjust",
                                   datetime.utcnow())
    if used is None:
        bad.append("a day's spending still cannot be measured, so the "
                   "allowance is not binding whatever the rest of this says")
    elif used > 2 * 4 * UNIT_COST + 0.01:
        bad.append(
            f"a day reads {used:,.2f} where only {2 * 4 * UNIT_COST:,.2f} was "
            f"accepted, so refused attempts are being counted as spending. A "
            f"person who mistypes five times would lose an allowance they "
            f"never used")

    # ---- 7. A FIGURE CANNOT BE SAVED WHERE IT CANNOT BE WEIGHED -----------
    ruth = sign_in("ruth")
    saved = client.post(f"/api/hq/users/{who['peter']}/permissions",
                        json={"capability": "stock.create", "allow": True,
                              "limit_value": 50.0, "reason": "a guard"},
                        headers=ruth)
    if saved.status_code == 200:
        bad.append(
            "a ceiling of 50.00 was saved against 'add a new product to the "
            "catalogue', which has no amount to weigh. It would be shown back "
            "on the permissions screen as a bound and bind nothing - the same "
            "defect as an unchecked ceiling, arriving from the other end")

    # ---- 8. A REFUSAL PROMISES NOTHING IT CANNOT DELIVER ------------------
    #
    # `escalates` means "over the ceiling, somebody senior may approve it",
    # and that can only happen through a step-up grant. A write-off has no
    # step-up action registered, so the sentence must not send somebody to
    # fetch a colleague who will then be refused as well - which is how a
    # control earns a reputation for being broken and gets switched off.
    off = client.post("/api/stock/adjust",
                      json={"product_id": product_id, "quantity_delta": -5,
                            "movement_type": "write_off",
                            "reason_code": "expired", "reference": "a guard"},
                      headers=peter)
    if off.status_code != 403:
        bad.append(
            f"a write-off worth {5 * UNIT_COST:,.2f} against a ceiling of "
            f"{CEILING:,.2f} answered {off.status_code}, not 403. A write-off "
            f"is goods leaving the building and is bounded separately from a "
            f"correction for exactly that reason")
    else:
        why = str(off.json().get("detail") or "")
        if "Somebody senior can approve it" in why:
            bad.append(
                "the refusal offers to have a write-off approved up, and "
                "there is no step-up action for `stock.write_off` to approve "
                "it with. A colleague walks over, enters their code, and the "
                "screen refuses again")
        if off.headers.get("X-Needs-Approval"):
            bad.append(
                "the refusal carries `X-Needs-Approval` for an act with no "
                "approval route, so the screen will offer a prompt that "
                "cannot succeed")

    # ---- 9. AND NOTHING IS LISTED AS BOUNDED THAT IS NOT WIRED ------------
    #
    # The static half, and the one that catches this regressing by addition:
    # somebody puts a capability in `BOUNDED` so the fields appear on the
    # grant form, and never reaches the endpoint.
    wired: set[str] = set()
    pattern = re.compile(r'permissions\.spend\(\s*db[^)]*?"([a-z_.]+)"', re.S)
    for path in (ROOT / "backend" / "app").rglob("*.py"):
        for hit in pattern.finditer(path.read_text(encoding="utf-8")):
            wired.add(hit.group(1))
    missing = sorted(set(permissions.BOUNDED) - wired)
    if missing:
        bad.append(
            f"the server says {', '.join(missing)} can be capped and no "
            f"endpoint passes {'its' if len(missing) == 1 else 'their'} "
            f"figure to `permissions.spend`. The fields appear on the grant "
            f"form, a manager sets a limit, and nothing weighs it")

    return bad


def report() -> int:
    bad = faults()
    if not bad:
        print("ok  a ceiling refuses what exceeds it and allows what does "
              "not, a daily allowance binds, a refusal costs nobody their "
              "allowance, the trail carries the figure the decision was made "
              "on, and a figure cannot be set against an act that has none")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) about a limit that was set\n")
    for line in bad:
        print("  " + line)
    return 1


def plant() -> int:
    """Go back to weighing every bounded act against nothing.

    The fault exactly as it stood: the ceiling is read, the sentence is
    written, the screen offers the field - and the figure never reaches the
    comparison, so every limit passes. One keyword argument.
    """
    target = ROOT / "backend" / "app" / "services" / "permissions.py"
    src = target.read_text(encoding="utf-8")
    broken = src.replace(
        "    decision = check(db, user, capability, amount=amount, "
        "branch_id=branch_id)",
        "    decision = check(db, user, capability, branch_id=branch_id)", 1)
    if broken == src:
        print("FAIL  could not plant: `spend` no longer weighs the amount "
              "where this guard expects it to, so plant mode is testing "
              "nothing")
        return 1
    # IN A FRESH PROCESS, because this one has already imported
    # `app.services.permissions`. Rewriting the file under a module that is
    # already in `sys.modules` changes nothing, and the plant would report
    # "no fault found" while testing the unmodified code - a plant mode that
    # always passes, which is worse than none.
    target.write_text(broken, encoding="utf-8")
    try:
        import subprocess
        done = subprocess.run([sys.executable, "-E", str(Path(__file__).resolve())],
                              capture_output=True, text=True, cwd=str(ROOT / "backend"))
        bad = done.returncode != 0
        said = (done.stdout or "") + (done.stderr or "")
    finally:
        target.write_text(src, encoding="utf-8")
    if bad:
        print("ok  planted fault caught: a ceiling was set, saved and shown, "
              "and the act that exceeded it went through")
        return 0
    print("FAIL  the planted fault went unreported")
    print(said[-1200:])
    return 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
