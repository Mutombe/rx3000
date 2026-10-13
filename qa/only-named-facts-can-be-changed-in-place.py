# -*- coding: utf-8 -*-
"""Double-clicking a value changes that value, and reaches nothing else.

WHAT THIS IS GUARDING

Every record in this product can now be corrected where it is read: double
click the value, change it, Enter. One endpoint serves all of it, and the
client names the field. That shape has exactly one way to go catastrophically
wrong, and it is one line long:

    setattr(row, field, value)

With the field coming off the wire that reaches `pharmacy_id`, which moves a
patient to another pharmacy; `portal_pin_hash`, which is a credential;
`loyalty_points`, which is money; and `quantity_on_hand`, which is the stock
figure the whole adjustment trail exists to protect. Nothing about the request
would look unusual in a log.

So `services/editable.py` is an allowlist, and these checks are mostly about
the things it must REFUSE. Two of them matter more than the rest:

* A field that is not listed is refused out loud, not ignored. A save that
  answers 200 and changes nothing is the worst outcome available here: the
  screen says it saved, the operator watches the value return to what it was,
  and will swear afterwards that they corrected it.
* A refusal leaves the record exactly as it was. Half a correction is worse
  than none, because none is visible.

AND THAT THE PERMISSION IS THE FACT'S, NOT THE RECORD'S

A pharmacist may correct a strength or a pack size and may not move a price;
the product form has enforced that since it was written, and an inline editor
that forgot it would be a quieter way to do a thing you are not allowed to do.
Checked in both directions, because a gate that refuses everybody is not a
gate, it is a wall somebody will remove.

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
_SCRATCH = Path(__file__).resolve().parent / "__pycache__" / "edit-guard.db"
_SCRATCH.parent.mkdir(exist_ok=True)
_SCRATCH.unlink(missing_ok=True)
os.environ["DATABASE_URL"] = f"sqlite:///{_SCRATCH.as_posix()}"

from sqlalchemy import create_engine                        # noqa: E402
from sqlalchemy.orm import sessionmaker                     # noqa: E402

from app import tenancy                                     # noqa: E402
from app.database import Base                               # noqa: E402
from app.models import (AuditLog, BinMove, MedicalAid,      # noqa: E402
                        Patient, PriceChange, Pharmacy,
                        Product, ProductBarcode, StockCategory, User)
from app.services import editable                           # noqa: E402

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


def refused(entity, pk, field, value, actor):
    """Try a change and hand back the refusal, or None if it went through."""
    try:
        editable.change(db, actor, entity, pk, field, value)
        return None
    except editable.Refused as no:
        return no


# ---------------------------------------------------------------------------
# One pharmacy, three members of staff with different standing, and a product.
# ---------------------------------------------------------------------------
engine = create_engine("sqlite://")
Base.metadata.create_all(bind=engine)
Session = sessionmaker(bind=engine, autoflush=False)
tenancy.install(Session)
db = Session()
tenancy.stamp(db)

with tenancy.unscoped():
    shop = Pharmacy(name="Guard Pharmacy")
    other = Pharmacy(name="Someone Else's Pharmacy")
    db.add_all([shop, other])
    db.commit()
tenancy.set_current_pharmacy(shop.id)

boss = User(username="boss", full_name="A Manager", password_hash="x",
            role="manager")
pharmacist = User(username="rp", full_name="A Pharmacist", password_hash="x",
                  role="pharmacist")
db.add_all([boss, pharmacist])
db.commit()

amoxil = Product(name="Amoxil 500mg caps", unit_price=10.0, cost_price=6.0,
                 quantity_on_hand=200, barcode="5000111222333")
panado = Product(name="Panado 500mg tabs", barcode="6009876543210")
db.add_all([amoxil, panado])
db.commit()

print("A fact that is written down")

answer = editable.change(db, pharmacist, "product", amoxil.id, "strength",
                         "500mg")
db.refresh(amoxil)
check("changes, and the record holds it",
      amoxil.strength == "500mg", f"strength is {amoxil.strength!r}")
check("and comes back said in a sentence naming the record",
      "Amoxil 500mg caps" in answer["said"] and "500mg" in answer["said"],
      f"said: {answer['said']!r}")

trail = (db.query(AuditLog)
         .filter(AuditLog.path.like("/api/edit/product/%"))
         .order_by(AuditLog.id.desc()).first())
check("and a trail line says which fact moved and what it was",
      bool(trail) and "strength" in trail.summary.lower()
      and "500mg" in trail.summary,
      f"summary: {trail.summary if trail else 'no trail line at all'!r}")

editable.change(db, pharmacist, "product", amoxil.id, "strength", "250mg")
again = (db.query(AuditLog)
         .filter(AuditLog.path.like("/api/edit/product/%"))
         .order_by(AuditLog.id.desc()).first())
check("a second change says what it was before, not only what it is now",
      "500mg" in again.summary and "250mg" in again.summary,
      f"summary: {again.summary!r}")

# ---------------------------------------------------------------------------
# AND EVERYTHING THAT IS NOT WRITTEN DOWN IS REFUSED, OUT LOUD.
# ---------------------------------------------------------------------------
print("\nA fact that is not")

for field, value, why in (
    ("quantity_on_hand", 9999,
     "stock moves by adjustment, with a reason and a trail"),
    ("pharmacy_id", other.id,
     "this would hand the product to another pharmacy"),
    ("average_cost", 1.0, "a figure the system works out for itself"),
    ("active", False, "retiring a product is its own decision"),
):
    was = getattr(amoxil, field)
    no = refused("product", amoxil.id, field, value, boss)
    db.refresh(amoxil)
    check(f"{field} cannot be changed in place, and says so",
          no is not None and bool(no.said),
          "it went through, or it failed silently")
    check(f"and {field} is untouched",
          getattr(amoxil, field) == was,
          f"{field} moved from {was!r} to {getattr(amoxil, field)!r} "
          f"({why})")

no = refused("patient", 1, "portal_pin_hash", "anything", boss)
check("a credential column is not reachable either",
      no is not None and no.status == 400)

no = refused("nonsense", 1, "name", "x", boss)
check("an entity nobody registered is a 404 rather than a traceback",
      no is not None and no.status == 404)

# ---------------------------------------------------------------------------
# THE GATE BELONGS TO THE FACT.
# ---------------------------------------------------------------------------
print("\nWho may move a price")

no = refused("product", amoxil.id, "unit_price", "14.50", pharmacist)
db.refresh(amoxil)
check("a pharmacist is refused, with the reason a person can act on",
      no is not None and no.status == 403 and len(no.said) > 20,
      f"said: {no.said if no else 'allowed it'!r}")
check("and the price has not moved",
      amoxil.unit_price == 10.0, f"it is now {amoxil.unit_price}")
check("while the same pharmacist may still correct the catalogue",
      editable.change(db, pharmacist, "product", amoxil.id, "pack_size",
                      "28 caps")["changed"],
      "a gate that refuses everybody is a wall, not a gate")

editable.change(db, boss, "product", amoxil.id, "unit_price", "14.50")
db.refresh(amoxil)
check("a manager may, because that is what the product form says",
      amoxil.unit_price == 14.50, f"it is {amoxil.unit_price}")
moved = (db.query(PriceChange)
         .filter(PriceChange.product_id == amoxil.id).all())
check("and the price trail is written, exactly as the form writes it",
      len(moved) == 1 and moved[0].was == 10.0 and moved[0].now == 14.50,
      "a price that moves with no history is one nobody can explain next "
      f"month: {[(m.was, m.now, m.source) for m in moved]}")

# The permission is reported before anybody tries, so no pencil is drawn over
# a value the server is going to refuse.
told = {f["field"]: f for f in
        editable.fields(db, pharmacist, "product")["facts"]}
check("the screen is told in advance which facts it may offer",
      bool(told["unit_price"]["refuse"]) and not told["pack_size"]["refuse"],
      "an editor that looks available and refuses on save is the most "
      "annoying way software can say no")

# ---------------------------------------------------------------------------
# A VALUE THAT WOULD BREAK SOMETHING ELSE.
# ---------------------------------------------------------------------------
print("\nA value that cannot be kept")

no = refused("product", amoxil.id, "name", "   ", boss)
check("a product cannot be left with no name",
      no is not None and "name" in no.said.lower())
db.refresh(amoxil)
check("and it still has the one it had",
      amoxil.name == "Amoxil 500mg caps")

no = refused("product", amoxil.id, "unit_price", "about twelve", boss)
check("a price that is not a number is refused in words",
      no is not None and "number" in no.said.lower(),
      f"said: {no.said if no else 'allowed it'!r}")

no = refused("product", amoxil.id, "units_per_pack", "-4", boss)
check("a pack cannot hold fewer than one unit",
      no is not None)

no = refused("product", panado.id, "barcode", "5000111222333", boss)
check("a barcode another product already carries is refused by name",
      no is not None and "Amoxil 500mg caps" in no.said,
      "two products answering to one code rings up the wrong medicine")

db.add(ProductBarcode(product_id=amoxil.id, code="4001111111111",
                      pack_size=1))
db.commit()
no = refused("product", panado.id, "barcode", "4001111111111", boss)
check("and so is one that is already TAUGHT to another product",
      no is not None,
      "a taught code is what a scan finds first, so this product would "
      "never come up")

no = refused("product", amoxil.id, "schedule", "9", boss)
check("a choice outside the offered list is refused",
      no is not None,
      "the choices are the server's, and a value the dropdown could not "
      "have produced did not come from the dropdown")

# ---------------------------------------------------------------------------
# WHAT HAPPENS ALONGSIDE STILL HAPPENS.
# ---------------------------------------------------------------------------
print("\nThe trails that go with a change")

editable.change(db, boss, "product", amoxil.id, "bin_location",
                "  B12   04 ")
db.refresh(amoxil)
# Trimmed and collapsed, and deliberately NOT uppercased: a pharmacy that
# labels its shelves "a3" is not wrong. `bins.normalise` says so and this goes
# through it rather than carrying its own idea of what a shelf looks like.
check("a shelf is tidied the way the bins module tidies it",
      amoxil.bin_location == "B12 04", f"it is {amoxil.bin_location!r}")
check("and the bin move is filed",
      db.query(BinMove).filter(BinMove.product_id == amoxil.id).count() == 1)

editable.change(db, boss, "product", amoxil.id, "bin_location", "B12 04")
check("filing nothing when nothing moved",
      db.query(BinMove).filter(BinMove.product_id == amoxil.id).count() == 1,
      "a history full of B12 to B12 is one nobody reads")

# ---------------------------------------------------------------------------
# A PATIENT, WHICH IS WHERE THE FEATURE CAME FROM.
# ---------------------------------------------------------------------------
print("\nA patient, corrected from the list they were found in")

scheme = MedicalAid(name="AHSS Zimbabwe", scheme_code="AHSS")
db.add(scheme)
db.commit()
nomsa = Patient(first_name="Nomsa", last_name="Dube", phone="0772 123 456")
db.add(nomsa)
db.commit()

editable.change(db, pharmacist, "patient", nomsa.id, "phone", "0772123456")
db.refresh(nomsa)
check("a telephone number is kept in the one stored shape",
      nomsa.phone == "+263772123456", f"it is {nomsa.phone!r}")

editable.change(db, pharmacist, "patient", nomsa.id, "phone", "04 123 456")
db.refresh(nomsa)
check("and a number this country's rules cannot place is kept as typed",
      nomsa.phone == "04 123 456",
      "the book is full of numbers written years ago and they are not this "
      f"software's to reject: {nomsa.phone!r}")

answer = editable.change(db, pharmacist, "patient", nomsa.id,
                         "medical_aid_id", str(scheme.id))
db.refresh(nomsa)
check("a scheme is chosen by id and reported by name",
      nomsa.medical_aid_id == scheme.id
      and answer["display"] == "AHSS Zimbabwe",
      f"display: {answer['display']!r}")

editable.change(db, pharmacist, "patient", nomsa.id, "date_of_birth",
                "1979-03-03")
db.refresh(nomsa)
check("a date of birth arrives as the control sends it",
      str(nomsa.date_of_birth) == "1979-03-03")

editable.change(db, pharmacist, "patient", nomsa.id, "email",
                "nomsa@example.co.zw")
answer = editable.change(db, pharmacist, "patient", nomsa.id, "email", "")
db.refresh(nomsa)
check("clearing a fact says what is now missing rather than going quiet",
      nomsa.email == "" and "no email" in answer["said"].lower(),
      f"said: {answer['said']!r}")

# ---------------------------------------------------------------------------
# AND NOT ANOTHER PHARMACY'S RECORD, AT ALL.
# ---------------------------------------------------------------------------
print("\nSomebody else's record")

with tenancy.unscoped():
    theirs = Patient(first_name="Not", last_name="Ours",
                     pharmacy_id=other.id)
    db.add(theirs)
    db.commit()
    theirs_id = theirs.id
db.expunge_all()

# The staff rows were expunged with everything else, and a detached User
# cannot be asked for its grants.
boss = db.query(User).filter(User.username == "boss").one()
no = refused("patient", theirs_id, "phone", "0772000000", boss)
check("is not found, which is the same answer as one that does not exist",
      no is not None and no.status == 404,
      "the scoped session is what refuses this, and it has to be the query "
      "path rather than `db.get`, which answers from the identity map")
with tenancy.unscoped():
    still = db.query(Patient).filter(Patient.id == theirs_id).first()
check("and is untouched",
      (still.phone or "") == "", f"phone is {still.phone!r}")

# ---------------------------------------------------------------------------
# THE REGISTRY ITSELF HAS TO AGREE WITH THE MODELS.
#
# A fact naming a column that does not exist is a pencil that appears on a
# screen and throws when anybody uses it, and nothing before this point would
# catch it: these checks only exercise the facts they mention by name.
# ---------------------------------------------------------------------------
print("\nEvery fact in the registry")

from sqlalchemy import inspect as sa_inspect                # noqa: E402

bad = []
for record in editable.RECORDS:
    columns = sa_inspect(record.model).columns
    for fact in record.facts:
        if fact.field not in columns:
            bad.append(f"{record.entity}.{fact.field} is not a column")
        if fact.options and fact.options not in editable.SOURCES:
            bad.append(f"{record.entity}.{fact.field} wants choices from "
                       f"{fact.options!r}, which nothing provides")
        if fact.after and fact.after not in editable.AFTER:
            bad.append(f"{record.entity}.{fact.field} wants {fact.after!r} "
                       f"to happen alongside, which nothing does")
        if fact.unique and fact.unique not in editable.CHECKS:
            bad.append(f"{record.entity}.{fact.field} wants a {fact.unique!r} "
                       f"collision check, which nothing implements")
        if fact.kind not in ("text", "tel", "email", "date", "number",
                             "select", "terms"):
            bad.append(f"{record.entity}.{fact.field} is a {fact.kind!r}, "
                       f"which no control renders")
check("names a real column, and a control that exists",
      not bad, "; ".join(bad))

for record in editable.RECORDS:
    answer = editable.fields(db, boss, record.entity)
    if len(answer["facts"]) != len(record.facts):
        bad.append(record.entity)
check("and every registered record can be asked what it offers",
      not bad, "; ".join(bad))

print(f"\n  {passed} passed, {failed} failed")
if failed:
    print("\nA value can be changed that should not be, or a refusal is not "
          "leaving the record alone.")
    sys.exit(1)
print("\nOnly the facts written down can be changed in place, the permission "
      "belongs to the fact, and a refusal leaves the record as it was.")
sys.exit(0)
