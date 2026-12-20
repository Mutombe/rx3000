"""Every script the pharmacy holds, as a table somebody can search.

WHY THERE WAS NO SUCH SCREEN

A script could be reached three ways and none of them was "look it up". Through
a patient, which needs the patient's name. Through the dispensing history —
which lists *dispensings*, the individual events, so a script dispensed in four
visits appears four times and a script dispensed never appears not at all.
Through the N-Repeat queue, which holds only the drafts.

So the question a dispensary asks constantly, "bring me script RX-0412", had no
answer except through the alter dialogue, which asks for the number, finds the
script, and then only lets you change a quantity. The record existed and the
door did not.

THE SCRIPT ID

Every script already carries one; it was simply never surfaced as an identifier
people could use. There are two, and which one applies is the script's state:

  `rx_number` is the register number, taken from a numbered sequence at the
    moment the script is finalised, and is the identity the register, the
    claim, the label and the inspector all use;
  `draft_ref` is what an N-Repeat carries instead, because a number burnt on a
    capture somebody abandons leaves a gap in a numbered register that a human
    then has to explain.

`script_id` below is whichever the script actually has, so a row always has an
identity a person can read out over a telephone. `id` remains the database key
and is what links point at, because a draft's reference becomes an Rx number
when it is finalised and a link that changed under somebody would be worse than
no link.

WHAT AN ALTERATION LOOKS LIKE HERE

`ScriptChange` has recorded every correction, per field, with the old value, the
new value, a reason and a name, since the alter endpoint was written. Nothing
read it back except a report nobody opens on the day it matters. It is on the
script now, in the order it happened, because "what did this used to say" is
asked about one script at a time and usually while somebody is on the phone.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import func, or_
from sqlalchemy.orm import Session, joinedload
from . import sig

from ..models import (Claim, Dispensing, Doctor, Patient, Prescription,
                      PrescriptionItem, Product, Sale, SaleItem, ScriptChange,
                      User)


def script_id(rx: Prescription) -> str:
    """What to call this script out loud.

    The register number where it has one, the draft reference where it does
    not. Never the database key: a dispenser reading a number to a doctor's
    rooms is reading the one on the script, not ours.
    """
    return (rx.rx_number or rx.draft_ref or f"#{rx.id}").strip()


def _loaded(query):
    return query.options(
        joinedload(Prescription.patient),
        joinedload(Prescription.doctor),
        joinedload(Prescription.items).joinedload(PrescriptionItem.product),
    )


def search(db: Session, *, q: str = "", status: str = "", patient_id: int = 0,
           doctor_id: int = 0, days: int = 0, altered_only: bool = False):
    """The list query, filters applied. Paging is the caller's."""
    query = _loaded(db.query(Prescription))

    if q.strip():
        like = f"%{q.strip()}%"
        # The number first, because that is what somebody types nine times in
        # ten, and every kind of number is searched — a dispenser holding an
        # N-Repeat has a draft reference in their hand, one holding a claim
        # copy has a claim number, and neither has any way to know this
        # system files them in different columns.
        # AND THE CLAIM NUMBER, by the chain that actually links them.
        #
        # There is no column joining a script to a claim, and there should not
        # be: the truthful link is per LINE, the same one `Sale.rx_number`
        # walks the other way. A claim knows its sale, a sale's lines know
        # their prescription items, and an item knows its script. So the way
        # back is three hops, and it is a subquery rather than three more
        # outer joins because a script with four claimed lines would otherwise
        # arrive four times.
        #
        # Why it belongs here at all: the till can now find a BAG by its claim
        # number, and a dispenser holding the same claim copy was the one
        # person who still could not find the SCRIPT. The question is the
        # same question; only the screen differs.
        off_a_claim = (
            db.query(PrescriptionItem.prescription_id)
            .join(SaleItem,
                  SaleItem.prescription_item_id == PrescriptionItem.id)
            .join(Claim, Claim.sale_id == SaleItem.sale_id)
            .filter(Claim.claim_number.ilike(like))
        )
        query = (query
                 .outerjoin(Patient, Prescription.patient_id == Patient.id)
                 .outerjoin(Doctor, Prescription.doctor_id == Doctor.id)
                 .filter(or_(
                     Prescription.rx_number.ilike(like),
                     Prescription.draft_ref.ilike(like),
                     Patient.first_name.ilike(like),
                     Patient.last_name.ilike(like),
                     Patient.id_number.ilike(like),
                     Doctor.name.ilike(like),
                     Prescription.id.in_(off_a_claim),
                 )))
    if status in ("ONHOLD", "WAITING", "COLLECTED"):
        # Filtered the way the list is read. `Prescription.status` answers
        # whether the record is a draft, live or cancelled; these answer where
        # the medicine is, which is the question somebody opens this screen with.
        from ..models import PrescriptionHold

        held = (db.query(PrescriptionHold.prescription_id)
                .filter(PrescriptionHold.cleared_at.is_(None)))
        uncollected = (db.query(PrescriptionItem.prescription_id)
                       .join(Dispensing,
                             Dispensing.prescription_item_id == PrescriptionItem.id)
                       .filter(Dispensing.collected_at.is_(None)))
        if status == "ONHOLD":
            query = query.filter(Prescription.id.in_(held))
        elif status == "WAITING":
            query = query.filter(~Prescription.id.in_(held),
                                 Prescription.id.in_(uncollected))
        else:
            query = query.filter(~Prescription.id.in_(held),
                                 ~Prescription.id.in_(uncollected),
                                 Prescription.status != "draft")
    elif status:
        query = query.filter(Prescription.status == status)
    if patient_id:
        query = query.filter(Prescription.patient_id == patient_id)
    if doctor_id:
        query = query.filter(Prescription.doctor_id == doctor_id)
    if days > 0:
        query = query.filter(
            Prescription.created_at >= datetime.utcnow() - timedelta(days=days))
    if altered_only:
        # A script that has been corrected since capture. Asked for by name at
        # an inspection, and previously answerable only by reading a report.
        query = query.filter(Prescription.id.in_(
            db.query(ScriptChange.prescription_id).distinct()))
    # NEWEST FIRST MEANS THE DATE ON THE SCREEN, AND NULLS LAST.
    #
    # This ordered on `created_at` alone, which is right only for scripts
    # this product wrote. Every imported script has created_at NULL, and
    # Postgres sorts NULLS FIRST under DESC - so the "newest first" list
    # opened on the OLDEST scripts in the estate, April 2025, and the
    # genuinely recent ones were pages away. 103,541 of 179,601 scripts sit
    # in a different place under the two orderings.
    #
    # `date_prescribed` is the date the row actually shows, so it is the one
    # to sort on; `created_at` breaks a tie between scripts written on the
    # same day, and the id breaks the last tie so paging is stable - without
    # a total order the same row can appear on two pages and another on
    # none.
    return query.order_by(Prescription.date_prescribed.desc().nullslast(),
                          Prescription.created_at.desc().nullslast(),
                          Prescription.id.desc())


def rows(db: Session, prescriptions: list[Prescription]) -> list[dict]:
    """One row each, with the counts a list is read for.

    The dispensed and altered counts come from two queries for the whole page
    rather than two per row. A list screen that issues a query per row is the
    one that gets slower every month a pharmacy trades.
    """
    ids = [rx.id for rx in prescriptions] or [0]

    dispensed = dict(
        db.query(PrescriptionItem.prescription_id, func.count(Dispensing.id))
        .join(Dispensing, Dispensing.prescription_item_id == PrescriptionItem.id)
        .filter(PrescriptionItem.prescription_id.in_(ids))
        .group_by(PrescriptionItem.prescription_id).all())

    altered = dict(
        db.query(ScriptChange.prescription_id, func.count(ScriptChange.id))
        .filter(ScriptChange.prescription_id.in_(ids))
        .group_by(ScriptChange.prescription_id).all())

    # Where each script has got to, in the counter's own words. Two queries for
    # the page, not two a row.
    #
    # `Prescription.status` answers a different question — whether the record is
    # a draft, live or cancelled — and a pharmacy does not think in those terms.
    # It asks whether the medicine is still on the shelf behind the counter or
    # has gone home with somebody, and whether anything is stopping it.
    from ..models import PrescriptionHold

    on_hold = {
        row[0] for row in
        db.query(PrescriptionHold.prescription_id)
        .filter(PrescriptionHold.prescription_id.in_(ids),
                PrescriptionHold.cleared_at.is_(None)).distinct().all()}

    # A bag still on the will-call shelf: dispensed, and nobody has come for it.
    waiting_bags = {
        row[0] for row in
        db.query(PrescriptionItem.prescription_id)
        .join(Dispensing, Dispensing.prescription_item_id == PrescriptionItem.id)
        .filter(PrescriptionItem.prescription_id.in_(ids),
                Dispensing.collected_at.is_(None)).distinct().all()}

    # WHAT THE SCHEME LEFT THE PATIENT TO PAY, which is the reason somebody
    # opens this list and then needs a claim form.
    #
    # One query for the page, joined through the sale's own lines because that
    # is the only link between a script and the money: a sale item carries the
    # prescription item it came from. Distinct rows rather than a SUM, because
    # a script dispensed over four visits has four sales and each is its own
    # bill - added together they would report a shortfall four times over.
    #
    # A refused claim counts, and counts as the whole bill: the funder was
    # asked and said no, so the patient owes all of it, and that is the case
    # the form is most needed for. A script with no claim behind it is not a
    # shortfall at all - it is a cash sale, and nobody claims for one.
    shortfall: dict[int, float] = {}
    rows_of_money = (
        db.query(PrescriptionItem.prescription_id, Sale.id, Sale.total,
                 Claim.id, Claim.status, Claim.patient_liable)
        .join(SaleItem, SaleItem.prescription_item_id == PrescriptionItem.id)
        .join(Sale, Sale.id == SaleItem.sale_id)
        .join(Claim, Claim.sale_id == Sale.id)
        .filter(PrescriptionItem.prescription_id.in_(ids))
        .distinct().all())
    for rx_id, _sale_id, total, _claim_id, status, liable in rows_of_money:
        owed = (float(total or 0.0) if status in ("rejected", "reversed")
                else float(liable or 0.0))
        shortfall[rx_id] = round(max(shortfall.get(rx_id, 0.0), owed), 2)

    out = []
    for rx in prescriptions:
        patient = rx.patient
        items = rx.items or []
        repeats_left = sum(max(0, (i.repeats_allowed or 0) - (i.repeats_used or 0))
                           for i in items)
        out.append({
            "id": rx.id,
            "script_id": script_id(rx),
            # Stated separately so a screen can tell a register number from a
            # draft reference without parsing the string for a prefix.
            "rx_number": rx.rx_number or "",
            "draft_ref": rx.draft_ref or "",
            "status": rx.status,
            "date_prescribed": rx.date_prescribed,
            "created_at": rx.created_at,
            "patient_id": rx.patient_id,
            "patient": (f"{patient.first_name} {patient.last_name}".strip()
                        if patient else ""),
            "doctor_id": rx.doctor_id,
            "doctor": rx.doctor.name if rx.doctor else "",
            "items": len(items),
            "repeats_left": repeats_left,
            "dispensed_count": dispensed.get(rx.id, 0),
            # The reason this list exists in the form it does: a script that has
            # been corrected is the one somebody comes looking for.
            "alterations": altered.get(rx.id, 0),
            # What the scheme left to the patient on this script, or nothing
            # where no claim was raised. The list draws the claim form's
            # button off this, because a shortfall is the only reason to want
            # one. Never a dash and never an empty cell: zero is a true answer
            # and means the funder covered it.
            "shortfall": shortfall.get(rx.id, 0.0),
            # COLLECTED, WAITING or ONHOLD: the three things a counter needs to
            # know about a script, in the order they override one another. A
            # hold outranks everything, because it is the reason nothing else
            # can happen.
            "state": ("ONHOLD" if rx.id in on_hold
                      else "WAITING" if (rx.id in waiting_bags
                                         or dispensed.get(rx.id, 0) < len(items))
                      else "COLLECTED" if dispensed.get(rx.id, 0)
                      else "WAITING"),
        })
    return out


def detail(db: Session, rx: Prescription) -> dict:
    """One script in full: its lines, what has gone out, and what changed."""
    items = []
    for item in rx.items or []:
        product = item.product
        went_out = sum(d.quantity or 0 for d in (item.dispensings or []))
        items.append({
            "id": item.id,
            "product_id": item.product_id,
            "product": (f"{product.name} {product.strength or ''}".strip()
                        if product else ""),
            "schedule": product.schedule if product else 0,
            "quantity": item.quantity,
            "dispensed_quantity": went_out,
            "dosage_instructions": sig.shown(item.dosage_instructions),
            "icd10_code": item.icd10_code or "",
            "supply_days": item.supply_days or 0,
            "repeats_allowed": item.repeats_allowed or 0,
            "repeats_used": item.repeats_used or 0,
            "next_repeat_date": item.next_repeat_date,
            # Whether this line can still be corrected, worked out here rather
            # than left for a screen to guess. It is the same rule the alter
            # endpoint enforces: what has left the shelf records something that
            # physically happened, and editing it would make the register
            # disagree with the medicine.
            "alterable": not item.dispensings,
        })

    changes = (db.query(ScriptChange)
               .filter(ScriptChange.prescription_id == rx.id)
               .order_by(ScriptChange.changed_at.desc()).all())
    who = {u.id: u.full_name for u in db.query(User).filter(
        User.id.in_([c.changed_by_id for c in changes] or [0])).all()}

    dispensings = (db.query(Dispensing)
                   .join(PrescriptionItem,
                         Dispensing.prescription_item_id == PrescriptionItem.id)
                   .filter(PrescriptionItem.prescription_id == rx.id)
                   .options(joinedload(Dispensing.dispensed_by),
                            joinedload(Dispensing.prescription_item)
                            .joinedload(PrescriptionItem.product))
                   .order_by(Dispensing.dispensed_at.desc()).all())

    # THE STATE OF THE BILL, WHICH THE TRAIL DID NOT KNOW.
    #
    # A script line that has gone out is often still owed for, and the screen
    # that shows the trail is where somebody stands when a patient asks to add
    # a bottle of water to what they are already paying. Offering that needs
    # the sale's status, because a settled bill cannot be added to — and a
    # button that leads only to a refusal is worse than no button.
    bills = {}
    sale_ids = {d.sale_id for d in dispensings if d.sale_id}
    if sale_ids:
        bills = {row.id: row for row in
                 db.query(Sale).filter(Sale.id.in_(sale_ids)).all()}

    # WHAT THE SCHEME LEFT THE PATIENT, which is what a claim form is for.
    #
    # The largest of this script's bills rather than their sum: a script
    # dispensed over four visits has four sales and each is its own claim, so
    # adding them would report a shortfall four times over. A refused claim
    # leaves the whole bill, which is the case the form is most needed for; a
    # sale with no claim behind it is a cash sale and leaves nothing to claim.
    owed = 0.0
    if sale_ids:
        for total, status, liable in db.query(
                Sale.total, Claim.status, Claim.patient_liable).join(
                Claim, Claim.sale_id == Sale.id).filter(
                Sale.id.in_(sale_ids)).all():
            owed = max(owed, float(total or 0.0)
                       if status in ("rejected", "reversed")
                       else float(liable or 0.0))

    patient = rx.patient
    return {
        "id": rx.id,
        "script_id": script_id(rx),
        "rx_number": rx.rx_number or "",
        "draft_ref": rx.draft_ref or "",
        "status": rx.status,
        "date_prescribed": rx.date_prescribed,
        "created_at": rx.created_at,
        "finalised_at": rx.finalised_at,
        "notes": rx.notes or "",
        "patient_id": rx.patient_id,
        "patient": (f"{patient.first_name} {patient.last_name}".strip()
                    if patient else ""),
        "patient_id_number": patient.id_number if patient else "",
        "doctor_id": rx.doctor_id,
        "doctor": rx.doctor.name if rx.doctor else "",
        "practice_number": rx.doctor.practice_number if rx.doctor else "",
        # What the funder left to the patient on this script, or nothing where
        # no claim was raised. Zero is a true answer and says the scheme
        # covered it; the page draws the claim form's button off this.
        "shortfall": round(owed, 2),
        "items": items,
        "alterations": [{
            "id": c.id,
            "item_id": c.prescription_item_id,
            "field": c.field,
            "old_value": c.old_value or "",
            "new_value": c.new_value or "",
            "reason": c.reason or "",
            "changed_at": c.changed_at,
            "changed_by": who.get(c.changed_by_id, ""),
        } for c in changes],
        "dispensings": [{
            "id": d.id,
            "dispensed_at": d.dispensed_at,
            "quantity": d.quantity,
            "product": (f"{d.prescription_item.product.name} "
                        f"{d.prescription_item.product.strength or ''}".strip()
                        if d.prescription_item and d.prescription_item.product
                        else ""),
            "is_repeat": bool(d.is_repeat),
            "dispensed_by": d.dispensed_by.full_name if d.dispensed_by else "",
            "sale_id": d.sale_id,
            "sale_number": getattr(bills.get(d.sale_id), "sale_number", "") or "",
            "sale_status": getattr(bills.get(d.sale_id), "status", "") or "",
            # Supplied, and then sent back. Said on the trail because the row
            # otherwise reads as a plain handover, and the quantity on it is
            # what went out rather than what the pharmacy still has out.
            "returned_quantity": int(getattr(d, "returned_quantity", 0) or 0),
            "reversed_at": getattr(d, "reversed_at", None),
            "reversal_reason": getattr(d, "reversal_reason", "") or "",
        } for d in dispensings],
    }
