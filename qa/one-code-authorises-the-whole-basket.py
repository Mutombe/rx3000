# -*- coding: utf-8 -*-
"""One code prices a whole basket, not the first line of it.

WHY THIS GUARD EXISTS

A step-up grant is single-use, and it should be. `stepup.redeem` sets
`used_at` and refuses a token that has already been spent, because a grant
minted to approve one act must not go on to approve a second one nobody saw.

The dispensary, meanwhile, prices a BASKET. Pasting a copied script put six
hand-set prices up for authorisation, and the console sent six
`/api/price-override` requests carrying the same token. Whichever one reached
the database first spent the grant; the other five came back 403 "that
authorisation has already been used", were swallowed by their own
`.catch(() => null)`, and the script stood at the SHELF price on five lines
out of six. Six prices approved by somebody's code, one written. Reported
from the counter:

    "when i copy lines them paste them, they now donte have the overidden
    prices i gave them"

The same mechanism broke "set the script total" outright and worse: that one
looped the posts sequentially, so the first line was repriced, the second was
refused, the whole closure threw, and a script of two or more lines could not
have its total set at all - having already moved one line's price. A total
half spread is worse than a total refused, because the figure on the screen
is then nobody's decision.

WHAT IT PROVES, on a scratch database through the real HTTP stack:

  * a grant really is spent once, so the shape of the old bug is a fact about
    this product and not a story about it;
  * `/api/price-overrides` writes one `PriceOverride` per line under ONE
    grant, so every line carries the same approver and the same grant id and
    nothing downstream can tell it from a price typed on a single row;
  * it still refuses to run without a grant at all - a batch route is exactly
    where an authorisation could quietly go missing;
  * a line with a decimal point in the wrong place is refused BY ITSELF, in
    words, and the good lines still land: five correct prices and one typo is
    five prices the dispenser should keep;
  * and the console no longer sends one request per line, which is the
    regression that would bring all of the above back while every screen
    still looked right.

Run: python qa/one-code-authorises-the-whole-basket.py [--plant]
"""
from __future__ import annotations

import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "one-code-whole-basket.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")

from app import auth, tenancy                                     # noqa: E402
from app.database import Base, engine, job_session                # noqa: E402
from app.models import (Branch, Pharmacy, PriceOverride, Product,  # noqa: E402
                        User)

PASSWORD = "a-password-nobody-guesses-1"

#: One unit per pack, so `Product.per_unit()` is exactly this and every
#: figure below is the one a person would read off the screen.
SHELF = 10.0

#: What the dispenser set the three lines to. Each is well inside the
#: hundred-times guard, so nothing here is refused for the wrong reason.
BY_HAND = (7.5, 4.25, 9.0)


def a_shop_with_three_medicines():
    """A shop, an approver, a dispenser, and three things to reprice."""
    Base.metadata.create_all(bind=engine)
    db = job_session()
    with tenancy.unscoped():
        shop = Pharmacy(name="Borrowdale Pharmacy")
        db.add(shop)
        db.commit()
        tenancy.set_current_pharmacy(shop.id)
        db.add(Branch(pharmacy_id=shop.id, code="BRD", name="Borrowdale",
                      address="12 Harare Drive", city="Harare"))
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
        products = []
        for code, name in (("AMLO5", "Amlodipine 5mg"),
                           ("METF500", "Metformin 500mg"),
                           ("PARA500", "Paracetamol 500mg")):
            row = Product(pharmacy_id=shop.id, name=name, stock_code=code,
                          category="medicine", units_per_pack=1,
                          cost_price=SHELF / 2, unit_price=SHELF,
                          quantity_on_hand=500, reorder_level=10)
            db.add(row)
            products.append(row)
        db.commit()
        return db, [p.id for p in products], {k: v.id for k, v in people.items()}


def faults() -> list[str]:
    from fastapi.testclient import TestClient

    from app.main import app

    bad: list[str] = []
    db, products, who = a_shop_with_three_medicines()
    client = TestClient(app)

    r = client.post("/api/auth/login",
                    json={"username": "peter", "password": PASSWORD})
    if r.status_code != 200:
        return ["the guard's dispenser could not sign in, so it proves nothing"]
    peter = {"Authorization": f"Bearer {r.json()['access_token']}"}

    def a_grant() -> str:
        """One authorisation, approved by the admin, as the prompt mints it.

        `script.price_set` declines self-approval - a discount is money out of
        the business and the second person IS the control - so the approver is
        named and types their own password, which is what the screen does.
        """
        said = client.post("/api/step-up", headers=peter, json={
            "action": "script.price_set", "approver": "ruth",
            "password": PASSWORD, "context": "a guard's basket"})
        if said.status_code != 200:
            return ""
        return said.json().get("token") or ""

    def rows() -> list[PriceOverride]:
        with tenancy.unscoped():
            db.expire_all()
            return (db.query(PriceOverride)
                    .order_by(PriceOverride.id).all())

    # ------------------------------------------------------------------
    # 1. A GRANT IS SPENT ONCE. The premise of everything below, asserted
    #    rather than assumed: if this ever stopped being true the batch route
    #    would be solving a problem that had gone away, and somebody reading
    #    it would not be able to tell.
    # ------------------------------------------------------------------
    token = a_grant()
    if not token:
        return ["the guard could not mint a `script.price_set` grant, so it "
                "proves nothing"]
    first = client.post("/api/price-override", headers={**peter,
                                                        "X-Step-Up": token},
                        json={"product_id": products[0], "now": BY_HAND[0],
                              "was": SHELF, "quantity": 1,
                              "reason": "a guard's first line"})
    if first.status_code != 200:
        bad.append("a fresh grant could not price even one line "
                   f"({first.status_code}), so nothing below means anything")
    again = client.post("/api/price-override", headers={**peter,
                                                        "X-Step-Up": token},
                        json={"product_id": products[1], "now": BY_HAND[1],
                              "was": SHELF, "quantity": 1,
                              "reason": "a guard's second line"})
    if again.status_code == 200:
        bad.append("one step-up grant priced two lines through the single "
                   "route, so a grant is no longer single-use and this guard "
                   "is testing the wrong thing")

    # ------------------------------------------------------------------
    # 2. THE BASKET, UNDER ONE CODE. Three lines, one grant, one request.
    # ------------------------------------------------------------------
    before = len(rows())
    token = a_grant()
    many = client.post("/api/price-overrides", headers={**peter,
                                                        "X-Step-Up": token},
                       json={"lines": [
                           {"product_id": products[i], "now": BY_HAND[i],
                            "was": SHELF, "quantity": 2 + i}
                           for i in range(3)],
                           "reason": "Put back from a copied script"})
    if many.status_code != 200:
        bad.append("a basket of three hand-set prices was refused under one "
                   f"grant ({many.status_code}: {many.text[:160]})")
    else:
        said = many.json()
        landed = said.get("lines") or []
        if len(landed) != 3:
            bad.append(f"{len(landed)} of 3 lines came back priced, which is "
                       "the old bug wearing a new route")
        wrote = rows()[before:]
        if len(wrote) != 3:
            bad.append(f"{len(wrote)} `PriceOverride` rows were written for a "
                       "basket of 3, so some line is standing at the shelf "
                       "price with nobody told")
        # EVERY LINE NAMES THE SAME APPROVER AND THE SAME GRANT. This is what
        # makes one request indistinguishable downstream from three: the till,
        # the claim and the audit trail all read the row, and a row with no
        # approver on it is a price nobody authorised.
        if wrote:
            if len({r.grant_id for r in wrote}) != 1 or wrote[0].grant_id is None:
                bad.append("the rows a basket wrote do not all quote the one "
                           "grant they were authorised by")
            if {r.approved_by_id for r in wrote} != {who["ruth"]}:
                bad.append("a row written by the basket route does not name "
                           "the person who approved it")
            if {r.requested_by_id for r in wrote} != {who["peter"]}:
                bad.append("a row written by the basket route does not name "
                           "the person who asked for it")
            # The figures, per line, because the console applies them by
            # product id and a price applied to the wrong medicine is worse
            # than one not applied at all.
            by_product = {r.product_id: r.now for r in wrote}
            for i in range(3):
                want = round(BY_HAND[i], 4)
                got = by_product.get(products[i])
                if got is None or abs(float(got) - want) > 0.0005:
                    bad.append(f"line {i + 1} was written at {got} and the "
                               f"dispenser set {want}")
            # And the quantity each price was authorised against, which is
            # what the ceiling and the trail are read against later.
            if sorted(r.quantity for r in wrote) != [2, 3, 4]:
                bad.append("the quantities a basket was authorised against "
                           "did not survive into the rows")
        # The response has to name the figures per PRODUCT, not by position:
        # the console maps them onto its own rows and a positional answer is
        # one reorder away from pricing the wrong medicine.
        if landed and not all("product_id" in line and "id" in line
                             and "now" in line for line in landed):
            bad.append("the basket's answer does not name the product, the "
                       "override id and the figure for each line, so the "
                       "console cannot put the prices back on the right rows")

    # ------------------------------------------------------------------
    # 3. IT STILL NEEDS A CODE. A batch route is exactly where an
    #    authorisation can quietly go missing, because it looks like
    #    plumbing.
    # ------------------------------------------------------------------
    naked = client.post("/api/price-overrides", headers=peter, json={
        "lines": [{"product_id": products[0], "now": BY_HAND[0],
                   "was": SHELF, "quantity": 1}], "reason": "no code"})
    if naked.status_code != 428:
        bad.append(f"a basket of prices was accepted with no authorisation "
                   f"({naked.status_code}), so the route is a way round the "
                   "code rather than through it")

    # ------------------------------------------------------------------
    # 4. ONE BAD LINE IS ONE BAD LINE. A decimal point in the wrong place is
    #    refused by itself and said in words; the others are still priced,
    #    because five good prices and one typo is five prices to keep.
    # ------------------------------------------------------------------
    before = len(rows())
    token = a_grant()
    mixed = client.post("/api/price-overrides", headers={**peter,
                                                         "X-Step-Up": token},
                        json={"lines": [
                            {"product_id": products[0], "now": BY_HAND[0],
                             "was": SHELF, "quantity": 1},
                            # A hundred times the shelf price: the shape of a
                            # misplaced decimal point, not a decision.
                            {"product_id": products[1], "now": SHELF * 500,
                             "was": SHELF, "quantity": 1},
                        ], "reason": "a guard's typo"})
    if mixed.status_code != 200:
        bad.append("a basket with one bad line was refused whole "
                   f"({mixed.status_code}), so a typo costs the dispenser "
                   "every price they set")
    else:
        said = mixed.json()
        if len(said.get("lines") or []) != 1:
            bad.append("the good line in a basket with one typo was not priced")
        refused = said.get("refused") or []
        if len(refused) != 1:
            bad.append("a line a hundred times the shelf price was not refused")
        elif not (refused[0].get("why") or "").strip():
            bad.append("a refused line came back without a reason, so the "
                       "dispenser is told a number and left to guess which "
                       "line and why")
        elif refused[0].get("product_id") != products[1]:
            bad.append("the refusal does not name which medicine it is about")
        if len(rows()) - before != 1:
            bad.append("a line a hundred times the shelf price was written "
                       "anyway")

    # ------------------------------------------------------------------
    # 5. AND THE CONSOLE SENDS ONE REQUEST. The fault was never in the
    #    server: it was a browser spending one grant N times. A guard that
    #    only tested the new route would pass for ever while the console went
    #    back to its loop, and every screen would still look right.
    # ------------------------------------------------------------------
    console = (ROOT / "frontend" / "src" / "pages" / "Dispense.tsx")
    src = console.read_text(encoding="utf-8")
    # Each `guarded` closure that posts to the SINGULAR route more than once,
    # or posts to it from inside a loop or a Promise.all, is the bug.
    for name, body in re.findall(
            r"async function (\w+)\s*\([^)]*\)[^{]*\{(.*?)\n  \}", src,
            re.S):
        singles = body.count('"/api/price-override"')
        if singles > 1:
            bad.append(f"`{name}` posts to /api/price-override {singles} "
                       "times, and one grant cannot pay for two")
        if singles and re.search(r"(for\s*\(|\.map\(|Promise\.all)", body):
            # Only where the loop and the post are in the same closure: a
            # single-line route called once per USER ACTION is correct and is
            # how a price typed on a row is set.
            if re.search(r"(for\s*\([^)]*\)[^;]*\{|Promise\.all\()"
                         r"(?:(?!\n  \}).)*?\"/api/price-override\"",
                         body, re.S):
                bad.append(f"`{name}` posts to /api/price-override inside a "
                           "loop under one authorisation, which spends the "
                           "grant on the first line and refuses the rest")
    if '"/api/price-overrides"' not in src:
        bad.append("the console never calls /api/price-overrides, so whatever "
                   "it does with a basket of prices, it is not this")
    return bad


def report() -> int:
    bad = faults()
    if not bad:
        print("ok  a grant is spent once, a basket of hand-set prices is "
              "authorised by one code and written a row per line naming that "
              "approver, the route still demands a code, a misplaced decimal "
              "point is refused by itself in words, and the console asks once")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) about authorising a basket of prices\n")
    for line in bad:
        print("  " + line)
    return 1


def plant() -> int:
    """Go back to pricing only the first line of the basket.

    Not a typo - the behaviour exactly as it was. The route accepts the
    basket, answers 200, writes one row, and reports success. Every account
    screen reads correctly and the script quietly stands at the shelf price on
    every line but one, which is why this went out and stayed out.
    """
    target = ROOT / "backend" / "app" / "routers" / "dispensing_extras_router.py"
    src = target.read_text(encoding="utf-8")
    anchor = "    out: list[dict] = []\n    refused: list[dict] = []\n"
    if anchor not in src:
        print("FAIL  could not plant: `set_several_prices` no longer starts "
              "where this guard expects, so plant mode is testing nothing")
        return 1
    broken = src.replace(
        anchor, anchor + "    lines = lines[:1]  # planted\n", 1)
    # IN A FRESH PROCESS, because this one has already imported the router.
    # Rewriting a module that is in `sys.modules` changes nothing, and the
    # plant would report "no fault found" while testing untouched code.
    target.write_text(broken, encoding="utf-8")
    try:
        import subprocess
        done = subprocess.run(
            [sys.executable, "-E", str(Path(__file__).resolve())],
            capture_output=True, text=True, cwd=str(ROOT / "backend"),
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        caught = done.returncode != 0
        said = (done.stdout or "") + (done.stderr or "")
    finally:
        target.write_text(src, encoding="utf-8")
    if caught:
        print("ok  planted fault caught: the basket was authorised, answered "
              "200, and priced only its first line")
        return 0
    print("FAIL  the planted fault went unreported")
    print(said[-1500:])
    return 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
