"""A hidden line cannot be found, and everything already written still works.

THE REQUEST

"The manager should be able to hide certain stock, so the product is not
visible when it is searched in that branch. Once they make it invisible it
should not be visible in the dispensary console or anywhere else. The only
place where they can undo that action is in the product. There should be a
modal for confirmation where they click their reason."

THE TWO HALVES, AND WHY THE SECOND IS THE DANGEROUS ONE

A hide stops a product being FOUND. It must not touch a product already
chosen.

  hidden from      the dispensary console, the till and counter searches,
                   scan candidates
  still answers    a script line already written against it, a sale already
                   rung up, the products list (marked, because that is where
                   the hiding is undone)
  unchanged        the quantity on hand. Hiding is not a write-off

Had the filter been applied to lookups as well as searches, a dispenser
opening a repeat written yesterday would find the medicine gone from a line
they are legally responsible for. That is a worse fault than the one being
fixed, and nothing on screen would have explained it. So this guard asserts
BOTH directions, by calling the real routes.

WHAT IS ASSERTED

  the dispensary cannot find it    the search the request named
  the counter cannot find it       `/api/products`, used by the till
  a scan does not offer it         a scanned pack of a recalled batch
  the products list CAN            marked, with the reason in words
  a written script still opens     the lookup path, untouched
  the stock figure is untouched    this is not a write-off
  the other branch is unaffected   a manager decides for their own shop
  a reason is required             and must be one of the published list
  it is reversible                 and only from the products list

    python -E qa/a-hidden-product-is-gone-from-searches-only.py [--plant]
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "backend"))

_db = pathlib.Path(tempfile.gettempdir()) / "qa_hidden_product.db"
if _db.exists():
    _db.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{_db.as_posix()}"

from fastapi import HTTPException                            # noqa: E402

from app.database import Base, engine, SessionLocal          # noqa: E402
from app import models as m, schemas                         # noqa: E402
from app.services import product_visibility                  # noqa: E402
from app.tenancy import set_current_pharmacy                 # noqa: E402

PASS, FAIL = [], []


def ok(what: str) -> None:
    PASS.append(what)
    print(f"  ok   {what}")


def no(what: str, why: str) -> None:
    FAIL.append(what)
    print(f"  X    {what}\n       {why}")


def build():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    # A SESSION SHAPED LIKE A REQUEST'S, not a bare one.
    #
    # `tenancy.stamp` and `branch_scope.stamp` are registered per session by
    # `get_db`, never on the class, so a bare `SessionLocal()` writes rows
    # with no pharmacy and no branch - and the read filter then cannot see
    # them. The first run of this guard failed four checks for exactly that
    # reason and the product code was correct. `a-guard-gets-its-own-database`
    # is the memory of the same half-hour.
    from app import tenancy as _tenancy, branch_scope as _scope
    _tenancy.stamp(db)
    _scope.stamp(db)
    shop = m.Pharmacy(name="Guard Pharmacy", active=True)
    db.add(shop)
    db.flush()
    set_current_pharmacy(shop.id)
    lob = m.Branch(code="CX-LOB", name="Lobengula", pharmacy_id=shop.id)
    cen = m.Branch(code="CX-CEN", name="Central", pharmacy_id=shop.id)
    db.add_all([lob, cen])
    db.flush()
    boss = m.User(username="rayon", full_name="Rayon Bingandadi",
                  password_hash="x", role="manager", branch_id=lob.id,
                  pharmacy_id=shop.id)
    other = m.User(username="sonia", full_name="Sonia Moyo",
                   password_hash="x", role="manager", branch_id=cen.id,
                   pharmacy_id=shop.id)
    # The recalled line, and an ordinary one beside it so that "found
    # nothing" cannot pass for "hid the right thing".
    recalled = m.Product(name="AMOXICILLIN 500MG CAPS", stock_code="AMX500",
                         unit_price=4.5, cost_price=3.0, quantity_on_hand=120,
                         schedule=0, active=True, pharmacy_id=shop.id)
    fine = m.Product(name="AMOXICILLIN 250MG CAPS", stock_code="AMX250",
                     unit_price=3.0, cost_price=2.0, quantity_on_hand=80,
                     schedule=0, active=True, pharmacy_id=shop.id)
    db.add_all([boss, other, recalled, fine])
    db.flush()
    db.commit()
    return db, shop, lob, cen, boss, other, recalled, fine


def run():
    db, shop, lob, cen, boss, other, recalled, fine = build()
    from app.routers import stock_router, dispensing_router

    # ---------------------------------------------- hiding it, with a reason
    #
    # Through the route, because the route is what the button calls. A guard
    # that called the service directly would pass while the button 500'd.
    try:
        answer = stock_router.hide_product(
            product_id=recalled.id,
            body=schemas.HideProduct(reason="recalled"),
            db=db, user=boss, _may=None)
    except Exception as exc:                                 # noqa: BLE001
        no("a manager can hide a line", f"the route raised {exc!r}")
        return

    if "unchanged" not in str(answer.get("said", "")).lower():
        no("hiding says what it does NOT do",
           "the sentence does not mention that the stock figure is "
           "unchanged, so a manager cannot tell this apart from a write-off")
    else:
        ok("hiding says what it does not do: the stock figure is unchanged")

    # ------------------------------------------- a reason from the list only
    try:
        stock_router.hide_product(
            product_id=fine.id,
            body=schemas.HideProduct(reason="because i said so"),
            db=db, user=boss, _may=None)
        no("a reason outside the published list is refused",
           "anything typed was accepted, so it would be stored and read "
           "back as 'no reason was recorded' - worse than refusing")
    except HTTPException as exc:
        if exc.status_code != 400:
            no("a reason outside the published list is refused",
               f"it raised {exc.status_code} rather than 400")
        else:
            ok("a reason outside the published list is refused, by name")
    except Exception as exc:                                 # noqa: BLE001
        no("a reason outside the published list is refused",
           f"it raised {exc!r} rather than a readable 400")

    # ------------------------------------- THE DISPENSARY CANNOT FIND IT
    #
    # The search the request was actually about.
    found = dispensing_router.products_by_route(
        route="", q="AMOXICILLIN", limit=40, near=False, db=db, user=boss)
    names = {p.name for p in found}
    if recalled.name in names:
        no("the dispensary console cannot find a hidden line",
           "it is still offered to the one person who can put it in a bag, "
           "which is the whole reason for hiding a recalled batch")
    elif fine.name not in names:
        no("hiding takes away ONLY what was hidden",
           f"the 250mg line went too; the console found {sorted(names)}")
    else:
        ok("the dispensary console cannot find it, and still finds the rest")

    # ------------------------------------------- NOR CAN THE COUNTER
    counter = stock_router.list_products(
        q="AMOXICILLIN", category="", category_id=0, low_stock=False,
        limit=300, counter_only=False, include_hidden=False, db=db, user=boss)
    if recalled.name in {p.name for p in counter}:
        no("a counter search cannot find a hidden line",
           "`/api/products` is what the till and the medicine pickers call, "
           "so it is 'anywhere else' in the request")
    else:
        ok("a counter search cannot find it either")

    # ----------------------------- BUT THE PRODUCTS LIST CAN, MARKED
    listed = stock_router.list_products(
        q="AMOXICILLIN", category="", category_id=0, low_stock=False,
        limit=300, counter_only=False, include_hidden=True, db=db, user=boss)
    mine = next((p for p in listed if p.name == recalled.name), None)
    if mine is None:
        no("the products list still shows it, so it can be put back",
           "it is hidden from the one screen that undoes hiding, so a "
           "manager who hid something can never find it again")
    elif not getattr(mine, "hidden", False):
        no("the products list marks it as hidden",
           "the row comes back looking exactly like a line that is on the "
           "floor, so the screen cannot say what is going on")
    elif not getattr(mine, "hidden_reason", None):
        no("the products list carries the reason",
           "a recall and a price query are different situations and the "
           "row does not say which this is")
    else:
        ok(f"the products list shows it, marked: "
           f"{str(mine.hidden_reason).lower()}")

    # ------------------- AND A SCRIPT ALREADY WRITTEN STILL OPENS
    #
    # The dangerous direction. A hide that reached lookups would empty a
    # line somebody is legally responsible for.
    got = stock_router.get_product(product_id=recalled.id, db=db, user=boss) \
        if hasattr(stock_router, "get_product") else None
    looked_up = db.query(m.Product).filter(
        m.Product.id == recalled.id).first()
    if looked_up is None:
        no("a product already chosen still resolves",
           "a lookup by id came back empty, so a script line written "
           "yesterday would open with its medicine missing")
    else:
        ok("a product already chosen still resolves by id")
    if got is not None:
        ok("the product detail route still opens a hidden line")

    # --------------------------------- and the stock figure is untouched
    again = db.query(m.Product).filter(m.Product.id == recalled.id).first()
    if int(again.quantity_on_hand or 0) != 120:
        no("hiding does not touch the stock figure",
           f"it is now {again.quantity_on_hand} rather than 120. Hiding is "
           f"not a write-off: nothing is destroyed and nothing is adjusted")
    else:
        ok("hiding does not touch the stock figure - it is not a write-off")

    # ------------------------------------- THE OTHER BRANCH IS UNAFFECTED
    theirs = dispensing_router.products_by_route(
        route="", q="AMOXICILLIN", limit=40, near=False, db=db, user=other)
    if recalled.name not in {p.name for p in theirs}:
        no("a hide at one branch does not decide for another",
           "Central can no longer find it either, so one manager took a "
           "line off every shop's floor")
    else:
        ok("a hide at one branch does not decide for another")

    # ----------------------------------------------- and it is reversible
    back = stock_router.show_product(product_id=recalled.id, db=db,
                                     user=boss, _may=None)
    if back.get("hidden") is not False:
        no("it can be put back", f"the route answered {back}")
    else:
        after = dispensing_router.products_by_route(
            route="", q="AMOXICILLIN", limit=40, near=False, db=db, user=boss)
        if recalled.name not in {p.name for p in after}:
            no("putting it back makes it findable again",
               "the row was deleted and the dispensary still cannot see it")
        else:
            ok("putting it back makes it findable again")

    # ------------------------------------ the capability, and who holds it
    from app.services import permissions
    entry = next((c for c in permissions.CAPABILITIES
                  if c[0] == "product.hide"), None)
    if entry is None:
        no("hiding is a capability the pharmacy can move",
           "the route is open to anybody who can reach it")
    elif "cashier" in entry[2]:
        no("a till operator does not take a line off the dispensary",
           "a cashier holds `product.hide` by default, which is a decision "
           "reaching well past their own counter")
    elif not {"manager", "pharmacist"} <= set(entry[2]):
        no("the manager and the pharmacist both hold it",
           f"it is held by {entry[2]}. The pharmacist is who learns at nine "
           f"that a batch is recalled; a hide that waits for a manager to "
           f"come in is a hide that did not happen")
    else:
        ok(f"held by {', '.join(entry[2])}, and not by a cashier")

    # ------------------------------- the modal picks from the served list
    page = (ROOT / "frontend" / "src" / "pages" / "Stock.tsx").read_text(
        encoding="utf-8")
    if "/api/products/hide-reasons" not in page:
        no("the screen offers the reasons the server publishes",
           "the list is written into the screen as well, so the two drift "
           "and a reason stored today reads as unknown tomorrow")
    elif "choices:" not in page:
        no("the reason is picked, not typed",
           "a typed reason is a bug waiting - the point of a closed set is "
           "that 'recalled' is one value and not six spellings")
    elif "hidden_reason" not in page:
        no("a hidden row says so on the screen",
           "the icon changes and nothing else, so somebody scanning the "
           "list cannot see that a line is not being offered")
    else:
        ok("the reason is picked from the served list, and the row says so")

    db.close()


def main() -> int:
    print("\n  a hidden product is gone from searches only\n")
    run()
    print(f"\n  {len(PASS)} passed, {len(FAIL)} failed\n")
    return 1 if FAIL else 0


PLANTS = {
    "the dispensary stops filtering": [
        "backend/app/routers/dispensing_router.py",
        "    query = product_visibility.only_visible(query, db, _branch_of(db, user))",
        "    pass",
    ],
    "the counter stops filtering": [
        "backend/app/services/product_visibility.py",
        """    if branch_id is None:
        return query
    mine = (db.query(HiddenProduct.product_id)
            .filter(HiddenProduct.branch_id == int(branch_id)))
    return query.filter(~Product.id.in_(mine))""",
        "    return query",
    ],
    "the hide goes pharmacy-wide": [
        "backend/app/services/product_visibility.py",
        "            .filter(HiddenProduct.branch_id == int(branch_id)))\n    return query.filter",
        "            )\n    return query.filter",
    ],
    "the products list hides it from itself": [
        "backend/app/routers/stock_router.py",
        """    standing = _branch_of(db, user)
    search = _product_search(db, q, category, low_stock, category_id,
                             branch_id=standing,
                             include_hidden=include_hidden)""",
        """    standing = _branch_of(db, user)
    search = _product_search(db, q, category, low_stock, category_id,
                             branch_id=standing,
                             include_hidden=False)""",
    ],
    "any typed reason is accepted": [
        "backend/app/routers/stock_router.py",
        "    if body.reason not in product_visibility.REASONS:",
        "    if False:",
    ],
    "hiding writes the stock off as well": [
        "backend/app/routers/stock_router.py",
        """    row = product_visibility.hide(db, product_id, branch_id, body.reason,
                                  user, body.note)""",
        """    row = product_visibility.hide(db, product_id, branch_id, body.reason,
                                  user, body.note)
    product.quantity_on_hand = 0""",
    ],
    "a cashier is given the capability": [
        "backend/app/services/permissions.py",
        '''    ("product.hide", "Take a product off this branch's searches, and put it "
     "back", ("admin", "manager", "pharmacist")),''',
        '''    ("product.hide", "Take a product off this branch's searches, and put it "
     "back", ("admin", "manager", "pharmacist", "cashier")),''',
    ],
}


def plant() -> int:
    missed = []
    for name, (rel, frm, to) in PLANTS.items():
        path = ROOT / rel
        was = path.read_text(encoding="utf-8")
        if frm not in was:
            print(f"  ??   could not plant: {name}")
            missed.append(name)
            continue
        path.write_text(was.replace(frm, to, 1), encoding="utf-8")
        try:
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            env.pop("DATABASE_URL", None)
            done = subprocess.run(
                [sys.executable, "-E", str(pathlib.Path(__file__).resolve())],
                cwd=ROOT, capture_output=True, env=env)
            if done.returncode == 0:
                print(f"  X    NOT CAUGHT: {name}")
                missed.append(name)
            else:
                print(f"  ok   caught: {name}")
        finally:
            path.write_text(was, encoding="utf-8")
            for junk in path.parent.glob("__pycache__/*.pyc"):
                try:
                    junk.unlink()
                except OSError:
                    pass
    print(f"\n  {len(PLANTS) - len(missed)}/{len(PLANTS)} plants caught\n")
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else main())
