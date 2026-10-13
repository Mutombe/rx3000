"""What may be corrected where it is read, and by whom.

WHY A REGISTRY AND NOT A HUNDRED LITTLE ENDPOINTS

Correcting a telephone number used to mean going back to the list, searching
for the record again, opening a form of thirty fields, finding the one, saving,
and navigating back to where you already were. `JitValue` fixed the gesture:
double-click the value, change it, Enter. Three pages adopted it, each with its
own endpoint or its own trick for getting the change to the server.

Those tricks are the problem this file exists for. Two of them resend the whole
record with one field swapped, which is fine on a detail page holding the whole
record and impossible in a table holding a projection of eight columns: sending
that projection to an endpoint that rewrites every field would blank everything
not in it. A convenience must not have a data loss shape.

So one endpoint, and an allowlist in front of it. `setattr(row, field, value)`
with the client naming the field is the whole hazard in one line: it reaches
`portal_pin_hash`, `pharmacy_id`, `loyalty_points` and `quantity_on_hand`, and
nothing about the call would look unusual. Nothing is writable here that is not
written down below.

THE GATE BELONGS TO THE FACT, NOT TO THE RECORD

`PUT /api/claiming/schemes/{id}/contact` already worked this out: the step-up on
the scheme form guards the levy and the credit limit, which reprice every future
claim, and a telephone number reprices nothing. Putting the number behind the
same gate meant a wrong number stayed wrong, because the person holding the
phone could not authenticate, so the real fix was a sticky note on the monitor.

Each fact therefore names its own permission. A product's name may be corrected
by whoever keeps the catalogue; its selling price may not, because `stock.price`
is a manager's decision and the product form has enforced that since it was
written. This is a faster way to do what you may already do, never a quieter
way to do what you may not.

WHAT IS DELIBERATELY ABSENT

* `Product.quantity_on_hand`. Stock moves by adjustment, with a reason and a
  trail, behind `stock.adjust` and a step-up. A quantity that could be typed
  over would make that trail optional, which is the same as not having one.
* `Product.category` -- medicine, front shop, airtime. Code branches on it:
  airtime is kept out of stocktakes and only medicines reach the dispensing
  routes. It looks like a label and it is a behaviour. `category_id`, the
  pharmacy's own department, is here, because that one really is a label.
* A patient's allergies and chronic conditions. They are a vocabulary with a
  clinical check behind them, and a text box over a lookup is how "Penicilin"
  with one L gets saved against an allergy warning.
* `profile_number`, `portal_code`, every `*_hash`, `loyalty_points`: an
  identifier the system issues, a credential, and a balance that is earned.
* Anything a step-up protects. Those stay on their forms. A second door into a
  guarded room is not a convenience.

WIDTHS ARE READ FROM THE MODEL

Every hand-rolled version of this carried its own `[:30]`, and the day a column
grew the truncation did not. The length comes off the column, so there is one
statement of how long a telephone number may be and it is the one the database
enforces.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from typing import Any, Callable, Sequence

from sqlalchemy import Float, Integer, inspect as sa_inspect
from sqlalchemy.orm import Session

from .. import audit, schedule_policy
from ..models import (Doctor, MedicalAid, Patient, Product, ProductBarcode,
                      StockCategory, Supplier, User)
from . import bins, permissions, phone_number, price_history

log = logging.getLogger("rx5000.editable")


class Refused(Exception):
    """The change may not be made, with a reason somebody can act on."""

    def __init__(self, said: str, status: int = 400):
        super().__init__(said)
        self.said = said
        self.status = status


@dataclass(frozen=True)
class Fact:
    """One thing about a record that may be corrected where it is shown."""

    field: str
    #: What it is called when the change is reported and in the trail. Written
    #: the way somebody would say it, because it lands in a sentence.
    label: str
    #: Which control fits. `JitValue` renders this and refuses to guess: a fact
    #: whose kind nobody has written a control for is not quietly turned into a
    #: text box.
    kind: str = "text"
    #: The permission this one fact needs, over and above being allowed to open
    #: the record at all. Empty means the record's own.
    capability: str = ""
    #: Roles that may change it, where the record's form is gated that way.
    #: Empty means the record's own. `admin` always passes, as in `require_role`.
    roles: tuple[str, ...] = ()
    #: Why it may not be left blank, said out loud, or empty if it may be.
    required: str = ""
    #: Where the choices come from, for `select`. A key into `SOURCES`.
    options: str = ""
    #: Which collision check runs before it is kept. A key into `CHECKS`.
    unique: str = ""
    low: float | None = None
    high: float | None = None
    #: A follow-up that happens in the same transaction: a price trail, a bin
    #: move. A key into `AFTER`.
    after: str = ""
    #: What the fact is for, where the name does not say. Shown to whoever is
    #: editing it.
    note: str = ""


@dataclass(frozen=True)
class Record:
    """A kind of record, and the facts about it that may be corrected."""

    entity: str
    model: Any
    #: What to call one of these in a sentence.
    noun: str
    #: How to name this particular row, for the trail and the confirmation.
    name: Callable[[Any], str]
    facts: Sequence[Fact]
    capability: str = ""
    roles: tuple[str, ...] = ()


# ---------------------------------------------------------------------------
# WHERE THE CHOICES COME FROM.
#
# Fetched when somebody opens the control, not with the page. That is why
# `JitValue` has an `onOpen` at all: a scheme list, a supplier list and a
# department list on every record page is three queries most visits never use.
# ---------------------------------------------------------------------------
def _suppliers(db: Session) -> list[dict]:
    rows = (db.query(Supplier)
            .filter(Supplier.active.is_(True))
            .order_by(Supplier.name).all())
    return [{"value": "", "label": "No usual supplier"}] + [
        {"value": str(s.id), "label": s.name} for s in rows]


def _departments(db: Session) -> list[dict]:
    rows = db.query(StockCategory).order_by(StockCategory.name).all()
    return [{"value": "", "label": "Not filed"}] + [
        {"value": str(c.id), "label": c.name, "hint": c.code or ""}
        for c in rows]


def _schemes(db: Session) -> list[dict]:
    rows = (db.query(MedicalAid)
            .filter(MedicalAid.active.is_(True))
            .order_by(MedicalAid.name).all())
    return [{"value": "", "label": "Pays for themselves"}] + [
        {"value": str(a.id), "label": a.name, "hint": a.scheme_code or ""}
        for a in rows]


def _prescribers(db: Session) -> list[dict]:
    rows = (db.query(Doctor)
            .filter(Doctor.active.is_(True))
            .order_by(Doctor.name).all())
    return [{"value": "", "label": "No usual prescriber"}] + [
        {"value": str(d.id), "label": d.name, "hint": d.practice_number or ""}
        for d in rows]


def _schedules(_db: Session) -> list[dict]:
    """The schedules this country has, written the way it writes them.

    NOT `f"Schedule {n}"`. A schedule number is an internal ordinal; the code
    is what a pharmacist says out loud, what is printed on the box and what an
    inspector asks about, and the two are only the same in South Africa.
    Offering "Schedule 5" to a pharmacy in Harare, whose every other screen
    says PP10, would be a dropdown that disagrees with the badge it sets.
    `schedule_policy.code_for` is where that is decided for everybody.

    The description comes with it, because a code is an abbreviation and a
    dropdown is the one place there is room to say what it stands for.
    """
    policies = sorted(schedule_policy.all_policies_raw(),
                      key=lambda p: p.schedule)
    # Two schedules can share a code -- here 3 and 4 are both PP, 7 and 8 both
    # SR -- and two choices spelled identically is a chooser where picking the
    # wrong one is silent and unnoticeable. The ordinal is added to tell those
    # apart and left off the rest, where it would be noise.
    seen: dict[str, int] = {}
    for policy in policies:
        code = schedule_policy.code_for(policy.schedule)
        seen[code] = seen.get(code, 0) + 1
    out = []
    for policy in policies:
        code = schedule_policy.code_for(policy.schedule)
        hint = policy.label or ""
        if seen[code] > 1:
            hint = f"{hint}, schedule {policy.schedule}".lstrip(", ")
        out.append({"value": str(policy.schedule), "label": code,
                    "hint": hint})
    return out


SOURCES: dict[str, Callable[[Session], list[dict]]] = {
    "suppliers": _suppliers,
    "departments": _departments,
    "schemes": _schemes,
    "prescribers": _prescribers,
    "schedules": _schedules,
}


# ---------------------------------------------------------------------------
# COLLISIONS THAT MATTER.
#
# Only where two rows holding one value changes what the software does. A
# barcode is that case: `scan._match` prefers the alias table over a product's
# own code, so pointing a second product at a code the aliases already answer
# for does not raise anything, it rings up the wrong medicine.
# ---------------------------------------------------------------------------
def _barcode_free(db: Session, row: Any, value: str) -> str:
    if not value:
        return ""
    other = (db.query(Product)
             .filter(Product.barcode == value, Product.id != row.id)
             .first())
    if other:
        return (f"{other.name} already carries that barcode. Two products "
                f"answering to one code means the till rings up whichever it "
                f"finds first.")
    alias = (db.query(ProductBarcode)
             .filter(ProductBarcode.code == value,
                     ProductBarcode.product_id != row.id)
             .first())
    if alias:
        held = (db.query(Product)
                .filter(Product.id == alias.product_id).first())
        return (f"That code is already taught to "
                f"{held.name if held else 'another product'}, and a taught "
                f"code is what a scan finds first, so this product would "
                f"never come up.")
    return ""


CHECKS: dict[str, Callable[[Session, Any, Any], str]] = {
    "barcode": _barcode_free,
}


# ---------------------------------------------------------------------------
# WHAT ELSE HAPPENS, IN THE SAME TRANSACTION.
#
# A price that moves without a price history entry is a price nobody can
# explain next month, and the product form has written that trail since it was
# written. This is a second way in; it is not a way round.
# ---------------------------------------------------------------------------
def _price_moved(db: Session, row: Any, fact: Fact, was, now,
                 user: User) -> None:
    price_history.record(
        db, row, field="selling" if fact.field == "unit_price" else "cost",
        was=was, now=now, user=user, source="inline")


def _bin_moved(db: Session, row: Any, fact: Fact, was, now,
               user: User) -> None:
    slot = {"bin_location": 1, "bin_location_2": 2,
            "bin_location_3": 3}[fact.field]
    bins.record(db, row, was or "", user=user, source="inline", slot=slot)


AFTER: dict[str, Callable[..., None]] = {
    "price": _price_moved,
    "bin": _bin_moved,
}


# ---------------------------------------------------------------------------
# THE ALLOWLIST ITSELF.
#
# Adding a fact is one line here and nothing anywhere else: the control, the
# permission, the trail and the confirmation all follow from it. Adding a
# record is one entry. That is the whole point of the shape -- the alternative
# was forty eight record pages each growing its own save function.
# ---------------------------------------------------------------------------
RECORDS: tuple[Record, ...] = (
    Record(
        entity="product", model=Product, noun="product",
        name=lambda p: p.name,
        # The capability the product form asks for. A pharmacist holding
        # `stock.create` may correct a strength or a pack size; the two price
        # facts below say otherwise for themselves.
        capability="stock.create",
        facts=(
            Fact("name", "Name",
                 required="A product needs a name. It is on the label, the "
                          "shelf talker and every report."),
            Fact("nappi_code", "AHFoZ code",
                 note="What a funder adjudicates the line on."),
            Fact("barcode", "Barcode", unique="barcode",
                 note="The code printed on the pack, which the till reads."),
            Fact("stock_code", "Stock code"),
            Fact("manufacturer", "Manufacturer"),
            Fact("active_ingredient", "Active ingredient"),
            Fact("dosage_form", "Dosage form"),
            Fact("strength", "Strength"),
            Fact("pack_size", "Pack size"),
            Fact("units_per_pack", "Units per pack", kind="number", low=1,
                 note="How many sellable units come out of one pack."),
            Fact("schedule", "Schedule", kind="select", options="schedules"),
            Fact("category_id", "Department", kind="select",
                 options="departments"),
            Fact("supplier_id", "Usual supplier", kind="select",
                 options="suppliers"),
            Fact("unit_price", "Selling price", kind="number", low=0,
                 capability="stock.price", after="price"),
            Fact("cost_price", "Cost price", kind="number", low=0,
                 capability="stock.price", after="price"),
            Fact("sep_price", "Single exit price", kind="number", low=0),
            Fact("mmap_price", "Maximum medicine price", kind="number", low=0),
            Fact("vat_rate", "VAT rate", kind="number", low=0, high=1,
                 note="As a fraction: 0.15 is fifteen percent."),
            Fact("reorder_level", "Reorder level", kind="number", low=0),
            Fact("reorder_quantity", "Reorder quantity", kind="number", low=0),
            Fact("max_level", "Maximum level", kind="number", low=0),
            Fact("bin_location", "Shelf", after="bin"),
            Fact("bin_location_2", "Second shelf", after="bin"),
            Fact("bin_location_3", "Third shelf", after="bin"),
        ),
    ),
    Record(
        entity="patient", model=Patient, noun="patient",
        name=lambda p: f"{p.first_name} {p.last_name}".strip(),
        # No capability, because `PUT /api/patients/{id}` asks for none: any
        # signed in member of staff may correct a patient's record, and this
        # must not be stricter than the form it replaces or it will be read as
        # broken rather than as a rule.
        facts=(
            Fact("first_name", "First name",
                 required="A patient needs a first name."),
            Fact("last_name", "Surname",
                 required="A patient needs a surname. It is how the record is "
                          "found again."),
            Fact("id_number", "ID number",
                 note="What a funder checks a member against."),
            Fact("date_of_birth", "Date of birth", kind="date"),
            Fact("phone", "Telephone number", kind="tel",
                 note="Where a reminder or a ready message is sent."),
            Fact("email", "Email address", kind="email"),
            Fact("address", "Address"),
            Fact("medical_aid_id", "Scheme", kind="select", options="schemes"),
            Fact("medical_aid_number", "Membership number"),
            Fact("dependent_code", "Dependent code",
                 note="00 for the main member."),
            Fact("tin", "Tax number"),
            Fact("vat_number", "VAT number"),
            Fact("caregiver_name", "Caregiver"),
            Fact("caregiver_phone", "Caregiver's number", kind="tel"),
            Fact("caregiver_relationship", "Caregiver's relationship"),
        ),
    ),
    Record(
        entity="supplier", model=Supplier, noun="supplier",
        name=lambda s: s.name,
        # Mirrors `PUT /api/suppliers/{id}`, which is a manager's. A wholesaler
        # changing its bank account is exactly what a fraudster imitates.
        roles=("admin", "manager"),
        facts=(
            Fact("name", "Name",
                 required="A supplier needs a name. It is on every order and "
                          "every invoice they send."),
            Fact("contact_person", "Contact"),
            Fact("phone", "Telephone number", kind="tel"),
            Fact("email", "Email address", kind="email"),
            Fact("account_number", "Account number",
                 note="The account the pharmacy is billed under."),
            Fact("payment_terms", "Payment terms"),
            Fact("notes", "Notes"),
        ),
    ),
    Record(
        entity="prescriber", model=Doctor, noun="prescriber",
        name=lambda d: d.name,
        facts=(
            Fact("name", "Name", required="A prescriber needs a name."),
            Fact("practice_number", "Practice number",
                 note="What a funder adjudicates the script on. A wrong one "
                      "rejects every claim carrying this prescriber."),
            Fact("ahfoz_number", "AHFoZ number"),
            Fact("hpa_number", "HPA number"),
            Fact("speciality", "Speciality"),
            Fact("phone", "Telephone number", kind="tel"),
            Fact("email", "Email address", kind="email"),
        ),
    ),
)

BY_ENTITY: dict[str, Record] = {r.entity: r for r in RECORDS}


# ---------------------------------------------------------------------------
# READING THE REGISTRY.
# ---------------------------------------------------------------------------
def _record(entity: str) -> Record:
    record = BY_ENTITY.get(entity)
    if record is None:
        raise Refused(f"Nothing here knows how to change a {entity}.", 404)
    return record


def _fact(record: Record, field: str) -> Fact:
    for fact in record.facts:
        if fact.field == field:
            return fact
    # Said rather than ignored. A save that answers 200 and changes nothing is
    # the fault this whole file is written in fear of: the operator watched the
    # value go back to what it was and will swear they changed it.
    raise Refused(
        f"A {record.noun}'s {field} is not something that can be changed "
        f"where it is read. It may be on the form, or it may be a figure the "
        f"system works out for itself.", 400)


def _row(db: Session, record: Record, pk: int) -> Any:
    """The row, through the scoped session.

    `db.query(...).first()` rather than `db.get()` deliberately: `get` answers
    from the identity map when it can, and the tenancy filter lives on the
    query path. A record belonging to another pharmacy is not found here, which
    is the same answer as one that does not exist, which is the right answer.
    """
    row = (db.query(record.model)
           .filter(record.model.id == int(pk))
           .first())
    if row is None:
        raise Refused(f"That {record.noun} no longer exists.", 404)
    return row


def refusal(db: Session, user: User, record: Record, fact: Fact) -> str:
    """Why this person may not change this fact, or empty if they may."""
    roles = fact.roles or record.roles
    if roles and user.role != "admin" and user.role not in roles:
        spoken = " or a ".join(roles)
        return (f"Changing the {fact.label.lower()} is a {spoken}'s. "
                f"Ask one of them, or open the form.")
    capability = fact.capability or record.capability
    if capability and not permissions.can(db, user, capability):
        return permissions.explain(db, user, capability)["why"]
    return ""


def _column(record: Record, fact: Fact):
    return sa_inspect(record.model).columns.get(fact.field)


def fields(db: Session, user: User, entity: str) -> dict:
    """What may be changed on this kind of record, by this person.

    Asked once per kind of record and held, so a table of fifty rows asks
    nothing extra. The browser is told what it may offer rather than working it
    out, because a permission decided in two places is one that disagrees with
    itself the first time either changes.
    """
    record = _record(entity)
    out = []
    for fact in record.facts:
        column = _column(record, fact)
        length = getattr(getattr(column, "type", None), "length", None)
        out.append({
            "field": fact.field,
            "label": fact.label,
            "kind": fact.kind,
            "note": fact.note,
            "max_length": length,
            # The options go with the answer rather than behind a second
            # request. A department list is four rows and a scheme list is
            # forty; a round trip to open a dropdown is felt, and this answer
            # is already being held for the whole visit.
            "options": (SOURCES[fact.options](db)
                        if fact.options in SOURCES else None),
            "refuse": refusal(db, user, record, fact),
        })
    return {"entity": record.entity, "noun": record.noun, "facts": out}


# ---------------------------------------------------------------------------
# KEEPING A CHANGE.
# ---------------------------------------------------------------------------
def _as_number(fact: Fact, column, raw: Any):
    text = str(raw if raw is not None else "").strip().replace(",", "")
    if not text:
        # A blank number is zero where the column cannot hold nothing, and
        # nothing where it can. Guessing zero for a nullable column would turn
        # "not recorded" into "recorded as none of them".
        return 0 if not column.nullable else None
    try:
        number = float(text)
    except ValueError:
        raise Refused(f"{fact.label} has to be a number. "
                      f"“{text}” is not one.")
    if fact.low is not None and number < fact.low:
        raise Refused(f"{fact.label} cannot be less than "
                      f"{fact.low:g}.")
    if fact.high is not None and number > fact.high:
        raise Refused(f"{fact.label} cannot be more than "
                      f"{fact.high:g}.")
    if isinstance(column.type, Integer):
        if number != int(number):
            raise Refused(f"{fact.label} is a whole number.")
        return int(number)
    if isinstance(column.type, Float):
        return number
    return number


def _as_date(fact: Fact, raw: Any):
    text = str(raw or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        raise Refused(f"{fact.label} has to be a date, written as "
                      f"1984-03-14.")


def _coerce(db: Session, record: Record, row: Any, fact: Fact, raw: Any):
    column = _column(record, fact)
    if fact.kind == "number":
        return _as_number(fact, column, raw)
    if fact.kind == "date":
        return _as_date(fact, raw)
    if fact.kind == "select":
        text = str(raw if raw is not None else "").strip()
        if not text:
            if not column.nullable:
                raise Refused(f"{fact.label} has to be one of the choices.")
            return None
        if fact.options in SOURCES:
            offered = {o["value"] for o in SOURCES[fact.options](db)}
            if text not in offered:
                raise Refused(f"That is not one of the choices for "
                              f"{fact.label.lower()}.")
        return int(text) if isinstance(column.type, Integer) else text

    text = str(raw if raw is not None else "").strip()
    if fact.kind == "tel":
        # Normalised where it can be, kept as typed where it cannot. The
        # pharmacy's book is full of numbers written years ago and they are not
        # this software's to reject.
        text = phone_number.tidy(text)
    if fact.field.startswith("bin_location"):
        text = bins.normalise(text)
    length = getattr(getattr(column, "type", None), "length", None)
    return text[:length] if length else text


def _spoken(db: Session, record: Record, fact: Fact, value) -> str:
    """The value as a person would read it, for the trail and the toast."""
    if value is None or value == "":
        return ""
    if fact.kind == "select" and fact.options in SOURCES:
        for option in SOURCES[fact.options](db):
            if option["value"] == str(value):
                return option["label"]
    if fact.kind == "date":
        return value.strftime("%d %b %Y") if hasattr(value, "strftime") \
            else str(value)
    return str(value)


def change(db: Session, user: User, entity: str, pk: int, field: str,
           value: Any) -> dict:
    """Keep one corrected fact, and write down that it was corrected.

    The trail is the half that makes this safe to offer. A form save says
    "Updated a patient" and leaves what moved to be guessed from a backup; one
    fact at a time can say which fact, what it was, and what it is now, which
    is the first time this product has been able to answer that.
    """
    record = _record(entity)
    fact = _fact(record, field)
    row = _row(db, record, pk)

    refused = refusal(db, user, record, fact)
    if refused:
        raise Refused(refused, 403)

    kept = _coerce(db, record, row, fact, value)

    if fact.required and (kept is None or kept == ""):
        raise Refused(fact.required)
    if fact.unique in CHECKS:
        clash = CHECKS[fact.unique](db, row, kept)
        if clash:
            raise Refused(clash)

    was = getattr(row, fact.field)
    if was == kept:
        # Nothing moved. Not an error, and not a trail entry either: a history
        # full of "shelf changed from B12 to B12" is one nobody reads, which is
        # the same as not having one.
        return {"ok": True, "changed": False, "field": fact.field,
                "value": kept, "display": _spoken(db, record, fact, kept),
                "said": f"{fact.label} is unchanged."}

    setattr(row, fact.field, kept)
    if fact.after in AFTER:
        AFTER[fact.after](db, row, fact, was, kept, user)

    before = _spoken(db, record, fact, was)
    after = _spoken(db, record, fact, kept)
    named = record.name(row)
    # THE CORRECTION IS COMMITTED BEFORE THE TRAIL IS WRITTEN.
    #
    # `audit.note` swallows its own failure and rolls the session back, which
    # is right where the note shares a transaction with something that must not
    # happen unrecorded. Here it would mean a failed INSERT into the log
    # silently discarding the change, while this function returned the new
    # value and the screen showed it kept. Of the two one-sided failures, a
    # correction that landed with no trail line is recoverable and a
    # correction that was reported and did not land is not.
    db.commit()

    # In words, both ways, because "changed the phone to +263..." does not say
    # what it was, and the old value is most of what anybody wants later.
    audit.note(
        db, user,
        f"{record.noun.title()} {named}: {fact.label.lower()} "
        + (f"changed from {before} to {after}" if before and after
           else f"set to {after}" if after
           else f"cleared, and was {before}"),
        path=f"/api/edit/{entity}/{pk}")

    return {
        "ok": True,
        "changed": True,
        "field": fact.field,
        "value": kept.isoformat() if hasattr(kept, "isoformat") else kept,
        "display": after,
        "said": (f"{named}: {fact.label.lower()} is now {after}."
                 if after else
                 f"{named} now has no {fact.label.lower()} on file."),
    }
