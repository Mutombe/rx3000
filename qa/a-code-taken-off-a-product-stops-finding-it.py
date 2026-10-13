# -*- coding: utf-8 -*-
"""Removing a barcode from a product really removes it, and the scan is filed.

THE FAULT, WHICH IS THE WORST SHAPE A FAULT CAN HAVE

`POST /api/scan/link` teaches the catalogue a code, and a product that had no
barcode at all adopts the first code it is taught so that shelf labels and the
product page stop showing a blank. `DELETE /api/scan/codes/{id}` then removed
the taught row and left the adopted copy sitting in `Product.barcode`, where
`_match` goes on finding it.

So the code vanished from the list, the screen said "that code will no longer
find this product", and the next scan of the pack found the product anyway.
The stated outcome and the real one disagreed, and nothing looked wrong
anywhere: no error, no log line, no second row. A code learned against the
WRONG medicine is exactly the case somebody uses that button for, and they
came away believing they had fixed it.

Only the lent copy may be released. A barcode somebody typed in themselves is
the pharmacy's own data, and a delete that quietly wiped it would be the same
class of fault pointing the other way, so `ProductBarcode.adopted_primary`
records which of the two it is and this guard checks both directions.

AND THE HISTORY, BECAUSE IT IS WHAT MAKES THE REST ANSWERABLE

Every scan is filed in `scan_events`: what was read, where, by whom, and what
it came back as. Two things are checked about it, both of which have gone
wrong before in this codebase. One, the row is actually written on every path
out of a resolve, including the miss, which is the only path anybody cares
about afterwards. Two, it is stamped with a pharmacy — a tenant row written
with none is not untidy, it is invisible to the shop it is about, which has
happened three times here and was found each time by somebody noticing a
screen was emptier than it should be.

WHAT IT RUNS AGAINST

Its own empty database, built here and thrown away. Nothing is read from or
written to a real one.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

# A SCRATCH DATABASE, NAMED BEFORE THE APP IS IMPORTED.
#
# `app.config` reads this once at import and `app.database` builds its engine
# from it, so a guard that writes has to say where before the first import or
# it is writing to whatever the developer's own `.env` points at. A file rather
# than `sqlite://`: the app's engine is built with a connection pool that an
# in-memory database has no use for and refuses.
_SCRATCH = Path(__file__).resolve().parent / "__pycache__" / "code-guard.db"
_SCRATCH.parent.mkdir(exist_ok=True)
_SCRATCH.unlink(missing_ok=True)
os.environ["DATABASE_URL"] = f"sqlite:///{_SCRATCH.as_posix()}"

from sqlalchemy import create_engine                        # noqa: E402
from sqlalchemy.orm import sessionmaker                     # noqa: E402

from app import tenancy                                     # noqa: E402
from app.database import Base                               # noqa: E402
from app.models import (Pharmacy, Product, ProductBarcode,  # noqa: E402
                        ScanEvent, User)
from app.routers import scan_router                         # noqa: E402

passed = failed = 0


def check(said: str, ok: bool, detail: str = "") -> bool:
    global passed, failed
    if ok:
        passed += 1
        print(f"  ok   {said}")
    else:
        failed += 1
        print(f"  X    {said}")
        if detail:
            print(f"       {detail}")
    return ok


def a_pharmacy():
    """One shop, one user, and a product with no barcode of its own."""
    engine = create_engine("sqlite://")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False)
    tenancy.install(Session)
    db = Session()
    tenancy.stamp(db)

    with tenancy.unscoped():
        shop = Pharmacy(name="Guard Pharmacy")
        db.add(shop)
        db.commit()
    tenancy.set_current_pharmacy(shop.id)

    user = User(username="guard", full_name="Guard User",
                password_hash="x", role="admin")
    db.add(user)
    db.commit()
    return db, user


def teach(db, user, product_id: int, code: str, pack_size: int = 1):
    return scan_router.link(
        scan_router.LinkIn(code=code, product_id=product_id,
                           pack_size=pack_size),
        db, user)


print("A code that is taken off a product")

db, user = a_pharmacy()
bare = Product(name="Amoxil 500mg caps")
db.add(bare)
db.commit()

CODE = "5099991234567"
teach(db, user, bare.id, CODE)
db.refresh(bare)
row = db.query(ProductBarcode).filter(ProductBarcode.code == CODE).one()

check("a product with no barcode adopts the first code it is taught",
      bare.barcode == CODE, f"barcode is {bare.barcode!r}")
check("and the adoption is recorded as a loan rather than assumed",
      bool(row.adopted_primary))
check("the taught code finds the product",
      scan_router._match(db, [CODE])[0] is not None)

scan_router.remove_code(row.id, db)
db.refresh(bare)

check("removing it clears the barcode it had lent the product",
      (bare.barcode or "") == "", f"barcode is {bare.barcode!r}")
check("and NOTHING finds the product by that code any more",
      scan_router._match(db, [CODE])[0] is None,
      "this is the fault: the row is gone from the list and the scan still "
      "resolves, so the screen's promise is false")

# ---------------------------------------------------------------------------
# THE CHECK IS SENSITIVE TO THE FAULT, WHICH IS THE ONLY WAY TO TRUST IT.
#
# The old behaviour is reproduced exactly by clearing the flag: a taught code
# that the product is wearing, with nothing saying it was borrowed. If removing
# that left the product findable, this guard would have caught the original bug
# on the day it was written.
# ---------------------------------------------------------------------------
old = Product(name="Panado 500mg tabs")
db.add(old)
db.commit()
teach(db, user, old.id, "6009876543210")
legacy = db.query(ProductBarcode).filter(
    ProductBarcode.code == "6009876543210").one()
legacy.adopted_primary = False          # the state every old row was in
db.commit()
scan_router.remove_code(legacy.id, db)
db.refresh(old)
check("the same check, run against the old behaviour, sees it",
      old.barcode == "6009876543210"
      and scan_router._match(db, ["6009876543210"])[0] is not None,
      "the fault did not reproduce, so a pass above proves nothing")
old.barcode = ""
db.commit()

# ---------------------------------------------------------------------------
# AND IT DOES NOT TAKE WHAT IT WAS NEVER LENT.
# ---------------------------------------------------------------------------
typed = Product(name="Brufen 400mg tabs", barcode="7001112223334")
db.add(typed)
db.commit()
# A row of the same shape a hand-entered barcode could leave behind: the code
# is the product's own, and nothing says this table lent it.
mine = ProductBarcode(product_id=typed.id, code="7001112223334",
                      pack_size=1, source="import", adopted_primary=False)
db.add(mine)
db.commit()
scan_router.remove_code(mine.id, db)
db.refresh(typed)
check("a barcode somebody entered themselves is left alone",
      typed.barcode == "7001112223334", f"barcode is {typed.barcode!r}")

again = teach(db, user, typed.id, "7001112223334")
check("and teaching a product its own main barcode adds nothing",
      bool(again.get("already"))
      and db.query(ProductBarcode).filter(
          ProductBarcode.code == "7001112223334").count() == 0,
      "a second row carrying the main barcode makes the two cases "
      "indistinguishable, and then neither can be removed safely")

# ---------------------------------------------------------------------------
# EVERY SCAN IS FILED, INCLUDING THE ONE THAT FOUND NOTHING.
# ---------------------------------------------------------------------------
print("\nThe scanning history")

scan_router.resolve(scan_router.ScanIn(code="4001234567890", context="stock"),
                    db, user)
miss = db.query(ScanEvent).filter(ScanEvent.code == "4001234567890").first()
check("a code nothing answers to is written down",
      miss is not None and not miss.found,
      "a miss that is not recorded is a miss nobody can act on later")
check("with where it was read and who read it",
      bool(miss and miss.context == "stock" and miss.user_id == user.id))
check("and a pharmacy on it, so the shop it happened at can see it",
      bool(miss and miss.pharmacy_id),
      "an unstamped tenant row exists and is invisible to everybody")

scan_router.resolve(scan_router.ScanIn(code="7001112223334", context="pos"),
                    db, user)
hit = db.query(ScanEvent).filter(ScanEvent.code == "7001112223334").first()
check("a code that resolves is written down with the product it found",
      bool(hit and hit.found and hit.product_id == typed.id))

# The source says what the behavioural checks cannot: that there is ONE place
# the history is written, so a fifth way out of `_answer` cannot be added
# without it.
source = (ROOT / "backend/app/routers/scan_router.py").read_text(encoding="utf-8")
body = source.split("def resolve(", 1)[1].split("\ndef ", 1)[0]
check("the history is written once, outside the function that answers",
      "_remember(" in body and "_remember(" not in
      source.split("def _answer(", 1)[1].split("\ndef ", 1)[0],
      "a record written at each return is a record missing the branch "
      "somebody adds next")

still = db.query(ScanEvent).filter(ScanEvent.code == "4001234567890").count()
check("and the code it could not place is still on the unrecognised list",
      still == 1 and "4001234567890" in scan_router._still_unknown(
          db, ["4001234567890", "7001112223334"]),
      "a code is on that list because the catalogue has no answer for it, "
      "which is asked now rather than remembered")

print(f"\n  {passed} passed, {failed} failed")
if failed:
    print("\nA code taken off a product can still find it, or a scan is going "
          "unrecorded.")
    sys.exit(1)
print("\nTaking a code off a product stops it finding that product, a barcode "
      "somebody typed is left alone, and every scan is filed.")
sys.exit(0)
