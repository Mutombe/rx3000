# -*- coding: utf-8 -*-
"""The name on the screen is the name in the record.

WHY THIS GUARD EXISTS, AND IT IS NOT HYPOTHETICAL

A till locks rather than logging out, and the dialog has offered "Someone else
is taking over" since it was written. Its own header promised what that meant:
*"Someone else can take the till over by naming themselves, and what happens
next is recorded against them."*

It did not happen. The screen called `onActorChange`, Layout set the name and
refreshed the session, and the effect watching the session put the signed-in
user straight back one render later. Nothing ever reached the server at all.

So for the whole life of the feature the till said Mary and every row written
afterwards said Jane. That is the worst way for an audit trail to be wrong:
not missing, but confidently incorrect, and invisible from the screen, because
the screen was the thing that was right.

A guard is the only thing that catches this class of fault. You cannot see it
by using the product - the hand-over looks like it works - and you cannot see
it in a code review of either side, because each side is individually
reasonable. The only place the two meet is a record read back out of the
database.

WHAT IT PROVES

On a scratch database, through the real HTTP stack:

  * a cashier's session plus a pharmacist's code puts the PHARMACIST on
    `Sale.cashier_id` and `Sale.settled_by_id`;
  * and leaves `Shift.user_id` alone, because a drawer belongs to whoever
    opened it and will count it - that is a session-length fact and the money
    is theirs to answer for;
  * the audit row names BOTH, with `actor_basis = 'confirmed'`;
  * a tampered token is refused rather than quietly ignored;
  * a token of another kind is refused, so the signed kinds cannot be swapped;
  * and - the one that matters most for shipping this at all - a sale with NO
    actor named behaves exactly as it did before any of this existed.

The audit row is written on the app's own `SessionLocal` in a worker thread
after the response has gone, so this sets `DATABASE_URL` to a scratch file
BEFORE importing anything and lets every session land in the same place. An
overridden `get_db` would prove the sale and silently prove nothing about the
trail.

Run: python qa/the-code-at-the-counter-reaches-the-record.py [--plant]
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

#: A GUARD GETS ITS OWN DATABASE, AND IT HAS TO BE SET BEFORE THE IMPORT.
#: `app.database` builds its engine at import time off `settings.DATABASE_URL`,
#: so setting this afterwards would write a guard's planted pharmacy into
#: whatever the developer was last working on.
SCRATCH = Path(tempfile.gettempdir()) / "actor-reaches-the-record.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")

from app import auth, branch_scope, tenancy                   # noqa: E402
from app.database import Base, engine, job_session            # noqa: E402
from app.models import (Branch, Pharmacy, Product, Shift,     # noqa: E402
                        StockBatch, User)
from app.services import pins, portal_tokens                  # noqa: E402

JANE_CODE = "5837"
MARY_CODE = "6194"
PASSWORD = "a-password-nobody-guesses-1"


def a_counter():
    """One shop, a cashier with a drawer open, and a pharmacist beside her."""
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
        jane = User(pharmacy_id=shop.id, username="jane", full_name="Jane Moyo",
                    role="cashier", active=True,
                    password_hash=auth.hash_password(PASSWORD))
        mary = User(pharmacy_id=shop.id, username="mary",
                    full_name="Mary Chirwa", role="pharmacist", active=True,
                    password_hash=auth.hash_password(PASSWORD))
        db.add_all([jane, mary])
        db.commit()
        pins.set_pin(db, jane, JANE_CODE)
        pins.set_pin(db, mary, MARY_CODE)
        soap = Product(pharmacy_id=shop.id, name="Protex Soap 150g",
                       unit_price=2.50, cost_price=1.40, quantity_on_hand=40,
                       pack_size=1, units_per_pack=1)
        db.add(soap)
        db.commit()
        db.add(StockBatch(pharmacy_id=shop.id, product_id=soap.id,
                          batch_number="GUARD-1",
                          # Dated, or the till refuses the line for stock with
                          # no expiry recorded - which is correct and is not
                          # what this guard is about.
                          expiry_date=date.today() + timedelta(days=400),
                          quantity_received=40, quantity_remaining=40,
                          unit_cost=1.40, branch_id=branch.id, status="active"))
        # JANE'S DRAWER. Opened by her, counted by her at the end, and the
        # money in it is hers to answer for whoever rings a sale on it.
        db.add(Shift(pharmacy_id=shop.id, user_id=jane.id, branch_id=branch.id,
                     till_no="2", status="open", opening_float=100.0,
                     run_number=1))
        db.commit()
        return db, shop.id, branch.id, jane.id, mary.id, soap.id


def faults() -> list[str]:
    from fastapi.testclient import TestClient

    from app.main import app
    from app.models import AuditLog, Sale

    bad: list[str] = []
    db, shop_id, branch_id, jane_id, mary_id, soap_id = a_counter()
    client = TestClient(app)

    def sale_body():
        return {"items": [{"product_id": soap_id, "quantity": 1}],
                "payment_method": "cash", "amount_tendered": 5.0}

    signed_in = client.post("/api/auth/login",
                            json={"username": "jane", "password": PASSWORD})
    if signed_in.status_code != 200:
        return [f"the cashier could not sign in ({signed_in.status_code}: "
                f"{signed_in.text[:120]}), so this guard proves nothing"]
    jane_bearer = {"Authorization": f"Bearer {signed_in.json()['access_token']}"}

    # ---- the hand-over ----------------------------------------------------
    handed = client.post("/api/auth/unlock",
                         json={"pin": MARY_CODE, "user_id": mary_id},
                         headers=jane_bearer)
    if handed.status_code != 200:
        return [f"the pharmacist's code was refused at the cashier's till "
                f"({handed.status_code}: {handed.text[:160]}). Everything "
                f"below depends on it"]
    said = handed.json()
    if not said.get("took_over"):
        bad.append("the server did not report a take-over, so the screen has "
                   "no way to know the name changed")
    actor = said.get("actor_token") or ""
    if not actor:
        bad.append("no `actor_token` came back from the unlock. This is the "
                   "whole mechanism: without it the take-over is cosmetic, "
                   "which is exactly the defect this guard exists for")
        return bad

    # ---- a sale rung by whoever is standing there -------------------------
    rung = client.post("/api/pos/sales", json=sale_body(),
                       headers={**jane_bearer, "X-Actor": actor})
    if rung.status_code != 200:
        bad.append(f"the sale was refused ({rung.status_code}: "
                   f"{rung.text[:200]})")
        return bad
    sale_id = rung.json()["id"]

    with tenancy.unscoped():
        db.expire_all()
        sale = db.get(Sale, sale_id)
        if sale is None:
            bad.append("the sale was answered for and is not in the database")
            return bad
        if sale.cashier_id != mary_id:
            bad.append(
                f"`Sale.cashier_id` is {sale.cashier_id} and the pharmacist is "
                f"{mary_id}. The screen said one person rang this up and the "
                f"record says another, which is the defect this guard is for: "
                f"invisible from the till, and the only place it shows is here")
        if sale.settled_by_id != mary_id:
            bad.append(
                f"`Sale.settled_by_id` is {sale.settled_by_id}, not the "
                f"pharmacist ({mary_id}). Whoever took the money is a "
                f"separate column from whoever rang it up on purpose, and "
                f"both of them are the person standing at the counter")
        # AND THE DRAWER IS STILL JANE'S.
        shift = db.get(Shift, sale.shift_id) if sale.shift_id else None
        if shift is None:
            bad.append("the sale went into no drawer at all")
        elif shift.user_id != jane_id:
            bad.append(
                f"the drawer's `user_id` moved to {shift.user_id}. A shift "
                f"belongs to whoever opened it and will count it - that is a "
                f"session-length fact, and reassigning it mid-shift asks one "
                f"person to answer for another's cash")

    # ---- the trail names both --------------------------------------------
    row = _audit_for(db, "/api/pos/sales")
    if row is None:
        bad.append("no audit row was written for the sale, so nothing above "
                   "can be answered for later")
    else:
        if row.user_id != jane_id:
            bad.append(f"the audit row's `user_id` is {row.user_id}, not the "
                       f"session's ({jane_id}). That column means whose "
                       f"session the request arrived on and every historical "
                       f"row depends on it keeping that meaning")
        if row.actor_id != mary_id:
            bad.append(f"the audit row's `actor_id` is {row.actor_id}, not "
                       f"the pharmacist's ({mary_id}). A correct response and "
                       f"a correct screen with the wrong person in the trail "
                       f"is the invisible case")
        if row.actor_basis != "confirmed":
            bad.append(f"the audit row's basis is {row.actor_basis!r} rather "
                       f"than 'confirmed'. How sure we are is a separate fact "
                       f"from who, and a dispute is where the difference "
                       f"matters")

    # ---- nobody named behaves exactly as before --------------------------
    plain = client.post("/api/pos/sales", json=sale_body(), headers=jane_bearer)
    if plain.status_code != 200:
        bad.append(f"a sale with nobody named was refused "
                   f"({plain.status_code}: {plain.text[:160]}). This is the "
                   f"fallback that makes the whole change safe to ship: a "
                   f"machine where no code is ever entered must behave as it "
                   f"always did")
    else:
        with tenancy.unscoped():
            db.expire_all()
            alone = db.get(Sale, plain.json()["id"])
            if alone is not None and alone.cashier_id != jane_id:
                bad.append(
                    f"with no actor named, `cashier_id` is {alone.cashier_id} "
                    f"rather than the session's own {jane_id}")

    # ---- the signed kinds cannot be swapped, and tampering is refused ----
    for label, bogus in (
        ("a token with one character changed",
         actor[:-2] + ("aa" if not actor.endswith("aa") else "bb")),
        ("a patient's link presented as a person",
         portal_tokens.issue(kind="patient", subject_id=mary_id, ttl=600)),
    ):
        refused = client.post("/api/pos/sales", json=sale_body(),
                              headers={**jane_bearer, "X-Actor": bogus})
        if refused.status_code != 403:
            bad.append(
                f"{label} was answered with {refused.status_code} rather than "
                f"refused. A header that names somebody has to be checked or "
                f"it is a way to write another person's name onto a record")
    return bad


def _audit_for(db, path: str):
    """The audit row for a path, waiting for the write that is not awaited.

    `AuditMiddleware` deliberately does not await its own insert - the
    response has already gone and awaiting it added three hundred milliseconds
    to every sale. So the row lands a moment after the call returns, and a
    guard that reads immediately reads nothing and reports a missing trail.
    """
    from app.models import AuditLog

    for _ in range(40):
        with tenancy.unscoped():
            db.expire_all()
            row = (db.query(AuditLog)
                   .filter(AuditLog.path == path)
                   .order_by(AuditLog.id.desc())
                   .first())
        if row is not None:
            return row
        time.sleep(0.05)
    return None


def report() -> int:
    bad = faults()
    if not bad:
        print("ok  a cashier's session plus a pharmacist's code puts the "
              "pharmacist on the sale and in the trail, leaves the drawer "
              "with whoever opened it, refuses a tampered or borrowed token, "
              "and changes nothing at all where nobody is named")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) between the name on the screen and "
          f"the name in the record\n")
    for line in bad:
        print("  " + line)
    return 1


def plant() -> int:
    """Put the session user back on the sale, which is the shipped defect.

    This is the fault as it actually existed: everything else works, the
    unlock succeeds, the screen shows the new name, and the record says
    somebody else.
    """
    target = ROOT / "backend" / "app" / "routers" / "pos_router.py"
    src = target.read_text(encoding="utf-8")
    broken = src.replace("        cashier_id=rang.id,",
                         "        cashier_id=user.id,", 1)
    if broken == src:
        print("FAIL  could not plant: the sale's cashier line has moved, so "
              "this guard's plant mode is no longer testing anything")
        return 1
    target.write_text(broken, encoding="utf-8")
    try:
        bad = faults()
    finally:
        target.write_text(src, encoding="utf-8")
    if bad:
        print("ok  planted fault caught: the sale recorded the session rather "
              "than the person who was named, which is invisible from the "
              "screen")
        return 0
    print("FAIL  the planted fault went unreported. The take-over could go "
          "back to being cosmetic without this guard saying a word")
    return 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
