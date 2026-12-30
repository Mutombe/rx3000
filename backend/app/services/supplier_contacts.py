# -*- coding: utf-8 -*-
"""The several people a pharmacy deals with at one wholesaler.

`Supplier` carries one `contact_person`, one `phone` and one `email`. A
wholesaler has none of those things singular: the person who takes an order,
the person who answers a query about an invoice and the person who
reschedules a delivery are three people. A pharmacy that can only record one
writes the other two into the notes field, where nothing can send to them.

THE SUPPLIER'S OWN COLUMNS REMAIN THE PRIMARY, AND ARE MIRRORED HERE.

`supplier.email` is read in a dozen places - the order that goes out, the
remittance, the portal invitation. Rewriting all of them to pick a row out of
a list would be a large change that alters no behaviour for the pharmacies
with one contact, which is most of them. So the row marked primary is written
back onto those columns every time the list changes, and everything that
reads the supplier keeps working while the screen gains the list.

That mirroring is the whole reason this is a service and not four CRUD
endpoints: the invariant - exactly one primary, and the supplier agreeing
with it - has to hold after every one of add, change, remove and promote, and
four endpoints each doing it their own way is four chances to disagree.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from ..models import Supplier, SupplierContact


class ContactError(Exception):
    """Something a person can fix, said in words they can act on."""


def _supplier(db: Session, supplier_id: int) -> Supplier:
    row = db.get(Supplier, supplier_id)
    if row is None:
        raise ContactError("That supplier is not on file.")
    return row


def listing(db: Session, supplier_id: int) -> list[dict]:
    rows = (db.query(SupplierContact)
            .filter(SupplierContact.supplier_id == supplier_id)
            # The primary first, then by name: a list somebody scans for a
            # telephone number should open on the one they usually ring.
            .order_by(SupplierContact.is_primary.desc(),
                      SupplierContact.name)
            .all())
    return [describe(r) for r in rows]


def describe(row: SupplierContact) -> dict:
    return {
        "id": row.id,
        "name": row.name or "",
        "role": row.role or "",
        "email": row.email or "",
        "phone": row.phone or "",
        "is_primary": bool(row.is_primary),
        "notes": row.notes or "",
    }


def add(db: Session, *, supplier_id: int, name: str, role: str = "",
        email: str = "", phone: str = "", notes: str = "",
        is_primary: bool = False) -> SupplierContact:
    supplier = _supplier(db, supplier_id)
    name = (name or "").strip()
    email = (email or "").strip()
    phone = (phone or "").strip()
    if not name and not email and not phone:
        # A row with none of the three is a row nobody can use and nobody
        # can tell apart from the next one.
        raise ContactError("Give the contact a name, a telephone number or "
                           "an email address - a row with none of the three "
                           "cannot be used or told apart from another.")
    row = SupplierContact(
        pharmacy_id=supplier.pharmacy_id, supplier_id=supplier_id,
        name=name, role=(role or "").strip(), email=email, phone=phone,
        notes=(notes or "").strip())
    db.add(row)
    db.flush()
    # THE FIRST ONE IS THE PRIMARY WHETHER OR NOT ANYBODY SAID SO. A list
    # whose first entry is not the one the orders go to is a list that has
    # quietly stopped describing the supplier.
    only_one = (db.query(SupplierContact)
                .filter(SupplierContact.supplier_id == supplier_id)
                .count() == 1)
    if is_primary or only_one:
        set_primary(db, supplier_id=supplier_id, contact_id=row.id)
    db.commit()
    db.refresh(row)
    return row


def change(db: Session, *, contact_id: int, **fields) -> SupplierContact:
    row = db.get(SupplierContact, contact_id)
    if row is None:
        raise ContactError("That contact is not on file.")
    for key in ("name", "role", "email", "phone", "notes"):
        if key in fields and fields[key] is not None:
            setattr(row, key, str(fields[key]).strip())
    db.flush()
    if fields.get("is_primary"):
        set_primary(db, supplier_id=row.supplier_id, contact_id=row.id)
    elif row.is_primary:
        # Editing the primary's email has to reach the supplier, or the
        # orders keep going to the address that was just corrected.
        _mirror(db, row)
    db.commit()
    db.refresh(row)
    return row


def remove(db: Session, *, contact_id: int) -> None:
    row = db.get(SupplierContact, contact_id)
    if row is None:
        raise ContactError("That contact is not on file.")
    supplier_id, was_primary = row.supplier_id, bool(row.is_primary)
    db.delete(row)
    db.flush()
    if was_primary:
        # SOMEBODY HAS TO BE THE PRIMARY. Removing the one the orders go to
        # and leaving none would send the next order to whatever was last
        # mirrored onto the supplier - a stale address nobody chose.
        nxt = (db.query(SupplierContact)
               .filter(SupplierContact.supplier_id == supplier_id)
               .order_by(SupplierContact.id).first())
        if nxt is not None:
            set_primary(db, supplier_id=supplier_id, contact_id=nxt.id)
    db.commit()


def set_primary(db: Session, *, supplier_id: int, contact_id: int) -> None:
    """Exactly one, and the supplier agrees with it."""
    rows = (db.query(SupplierContact)
            .filter(SupplierContact.supplier_id == supplier_id).all())
    chosen = None
    for row in rows:
        row.is_primary = (row.id == contact_id)
        if row.is_primary:
            chosen = row
    if chosen is None:
        raise ContactError("That contact does not belong to this supplier.")
    db.flush()
    _mirror(db, chosen)


def _mirror(db: Session, contact: SupplierContact) -> None:
    """Write the primary back onto the columns the rest of the product reads.

    Only where the contact actually HAS the value: a rep with a mobile and
    no email must not blank the accounts address that orders go to, which
    would be this feature quietly breaking the thing it was added beside.
    """
    supplier = db.get(Supplier, contact.supplier_id)
    if supplier is None:
        return
    if contact.name:
        supplier.contact_person = contact.name[:120]
    if contact.email:
        supplier.email = contact.email[:120]
    if contact.phone:
        supplier.phone = contact.phone[:30]
