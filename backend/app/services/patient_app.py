"""The seam: one account, several pharmacies, and not one widened query.

READ THIS BEFORE CHANGING ANYTHING IN HERE

This module is the only place in the system where a person is allowed to be
about more than one pharmacy, and the only reason it is allowed is that the
person is asking about THEMSELVES. Every rule below exists to keep that true.

  1. THE AGGREGATE IS A LOOP, NEVER A QUERY. `everything` walks the account's
     links, sets the current pharmacy to that link's, and calls the ordinary
     per pharmacy `patient_portal.record` which knows nothing about any of
     this. No query here ever runs with the tenant filter widened, so the
     dangerous query does not exist to be copied.

  2. DISCOVERY COMES AFTER PROOF, NOT BEFORE. `pharmacies_holding` is the one
     genuinely estate wide read in the file. It refuses an account that has
     not proved its handset, so the question it answers is never "which
     pharmacies know this number" asked about somebody else's number. And it
     returns pharmacy identity only: never a name, a script, or anything that
     would make it a way to read a record without a link.

  3. A LINK IS NEVER MADE ON A TYPED NAME. The three ways in `proved_by` are
     the three ways somebody can actually show the record is theirs. There is
     no fourth, and adding one is a decision about medical confidentiality
     rather than about convenience.

WHY THE LOOP IS NOT A PERFORMANCE PROBLEM

A person deals with one pharmacy, occasionally two, rarely more. The loop is
over a handful of rows, and each pass is the query the patient portal already
runs for a single patient today. A join across tenants would be faster and
would also be the thing this file exists to avoid writing.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from .. import tenancy
from ..models import Patient, PatientAccount, PatientLink, Pharmacy
from . import app_door, patient_portal, phone_number


def account_for(db: Session, phone: str) -> PatientAccount:
    """The account for a number, made if this is the first time.

    `patient_accounts` is not a tenant table, so this needs no pharmacy and
    gets none. The number is normalised first, which is what stops one handset
    becoming four accounts; see services/phone_number.py.
    """
    number = phone_number.normalise(phone)
    account = (db.query(PatientAccount)
               .filter(PatientAccount.phone == number).first())
    if account is None:
        account = PatientAccount(phone=number)
        db.add(account)
        db.commit()
    return account


def _link(db: Session, account: PatientAccount, *, pharmacy_id: int,
          patient_id: int, proved_by: str) -> bool:
    """Make the link, or bring a revoked one back. Returns whether it changed.

    WHY THIS IS NOT A PLAIN INSERT, and why it is one function rather than
    the same four lines in `claim` and `sign_in`.

    `uq_patient_link` is on (account_id, patient_id) with no condition, so an
    account can hold exactly ONE row per patient record, ever. Both callers
    used to check `live_links`, which skips revoked rows, and then insert: a
    patient who took a pharmacy out of their app and added it back hit the
    unique constraint and got a 500 from a screen that had just worked. It is
    not a rare path. It is the obvious thing to do after unlinking the wrong
    shop.

    So a revoked row is revived rather than duplicated, and the proof is
    rewritten, because the proof that matters is the one it was re-linked by.
    The cost is honest and worth stating: the constraint means this table
    cannot keep a history of link, unlink, link for one record. It keeps the
    current state and when it was reached.
    """
    row = (db.query(PatientLink)
           .filter(PatientLink.account_id == account.id,
                   PatientLink.patient_id == patient_id).first())
    if row is None:
        db.add(PatientLink(account_id=account.id, pharmacy_id=pharmacy_id,
                           patient_id=patient_id, proved_by=proved_by))
        return True
    if row.revoked_at is None:
        return False
    row.revoked_at = None
    row.proved_by = proved_by
    row.linked_at = datetime.utcnow()
    return True


def sign_in(db: Session, *, phone: str, code: str) -> tuple[PatientAccount,
                                                               int]:
    """The app's front door. A number, and the four digits a pharmacy issued.

    THE SECOND ESTATE WIDE READ, and like the first it is confined to this
    file and named rather than spelled `unscoped()` wherever it was needed.
    Rule 2 at the top of this module says discovery comes after proof; this is
    the proof itself, so it necessarily runs before anything is proved. What
    makes it safe is what it does with what it finds: a candidate row is used
    ONLY to test the code against, and nothing about it is returned to the
    caller or to the handset unless the code opened it.

    SIGNING IN AND LINKING ARE ONE ACT HERE, which they were not before. The
    counter identified this person and gave them four digits; typing those
    digits is the same event as proving the record is theirs, so the link is
    made now and `proved_by` says "code", which is exactly what happened. A
    patient who deals with three pharmacies signs in with any one of the three
    codes and is linked to that one; the other two are added the ordinary way,
    from the pharmacies screen.

    Returns the account and how many links this sign in made, which is what
    the door uses to decide whether to open on the home screen or on the list.
    """
    number = phone_number.normalise(phone)

    with tenancy.unscoped():
        rows = (db.query(Patient)
                .filter(Patient.phone.isnot(None), Patient.phone != "",
                        Patient.pharmacy_id.isnot(None)).all())
        candidates = [r for r in rows
                      if phone_number.same(r.phone, number)]

    # Raises with the sentence to show. Every refusal is the same sentence for
    # a number nobody holds and a number held with the wrong code typed; see
    # services/app_door.py on why that matters here.
    opened = app_door.open_up(db, candidates, code)

    account = account_for(db, number)
    if account.disabled_at:
        raise app_door.Refused(
            "This account has been closed. Ring your pharmacy.")
    now = datetime.utcnow()
    if not account.verified_at:
        account.verified_at = now
    account.last_seen_at = now
    db.commit()

    made = 0
    for row in opened:
        if _link(db, account, pharmacy_id=row.pharmacy_id, patient_id=row.id,
                 proved_by="code"):
            made += 1
    if made:
        db.commit()
    return account, made


def live_links(db: Session, account: PatientAccount) -> list[PatientLink]:
    """The links that still stand, oldest first."""
    return (db.query(PatientLink)
            .filter(PatientLink.account_id == account.id,
                    PatientLink.revoked_at.is_(None))
            .order_by(PatientLink.linked_at.asc()).all())


def pharmacies_holding(db: Session, account: PatientAccount) -> list[dict]:
    """Which pharmacies have this handset on a patient record.

    THE ONE ESTATE WIDE READ. It is confined to this function on purpose, in
    the way `auth.py` confines the unscoped user lookup that login needs: an
    exception that can be read and audited beats the same `unscoped()` block
    copied into four routers by somebody who needed it to work.

    What it gives back is a pharmacy's name and nothing else. Not the patient
    row it matched, not the name on it, not how many scripts are on it. The
    answer to "is my pharmacy here" is a yes; the record itself still needs a
    link.
    """
    if not account.usable:
        # Asking this about a number nobody has proved they hold would make
        # the function a way to find out where a stranger gets their medicine.
        return []

    held: dict[int, dict] = {}
    with tenancy.unscoped():
        rows = (db.query(Patient.id, Patient.phone, Patient.pharmacy_id)
                .filter(Patient.phone.isnot(None), Patient.phone != "").all())
        shops = {p.id: p for p in db.query(Pharmacy).all()}

    for patient_id, phone, pharmacy_id in rows:
        if pharmacy_id is None or not phone_number.same(phone, account.phone):
            continue
        shop = shops.get(pharmacy_id)
        if shop is None:
            continue
        entry = held.setdefault(pharmacy_id, {
            "pharmacy_id": pharmacy_id,
            "name": shop.name,
            "patient_ids": [],
        })
        entry["patient_ids"].append(patient_id)

    linked = {l.patient_id for l in live_links(db, account)}
    for entry in held.values():
        entry["already_linked"] = all(p in linked for p in entry["patient_ids"])
    return sorted(held.values(), key=lambda e: e["name"].lower())


def claim(db: Session, account: PatientAccount, pharmacy_id: int) -> int:
    """Link this account to its patient record at one pharmacy.

    Only where the pharmacy's own record carries the number the account has
    already proved. That is what makes this `proved_by="phone"`: the pharmacy
    wrote the number down, the handset answered for it, and the two agree. It
    is the weaker of the two ways in and is recorded as the weaker one, which
    is the whole purpose of that column.

    Returns how many records were linked, which is normally one and is more
    only where a pharmacy has the same person on its books twice.
    """
    if not account.usable:
        raise PermissionError("Prove your number first.")

    made = 0
    with tenancy.unscoped():
        candidates = (db.query(Patient)
                      .filter(Patient.pharmacy_id == pharmacy_id,
                              Patient.phone.isnot(None),
                              Patient.phone != "").all())
        for patient in candidates:
            if not phone_number.same(patient.phone, account.phone):
                continue
            if _link(db, account, pharmacy_id=pharmacy_id,
                     patient_id=patient.id, proved_by="phone"):
                made += 1
        if made:
            db.commit()
    return made


def revoke(db: Session, account: PatientAccount, link_id: int) -> bool:
    """The patient taking a pharmacy back out of their app.

    Marked, not deleted: "who could see this record in March" is a question
    that should have an answer.
    """
    link = (db.query(PatientLink)
            .filter(PatientLink.id == link_id,
                    PatientLink.account_id == account.id,
                    PatientLink.revoked_at.is_(None)).first())
    if link is None:
        return False
    link.revoked_at = datetime.utcnow()
    db.commit()
    return True


def everything(db: Session, account: PatientAccount) -> dict:
    """What the app shows: every linked pharmacy's record of this person.

    THE LOOP. One pharmacy at a time, each pass scoped to that pharmacy and
    reading through the function the web portal already uses. Nothing here
    knows how to read two pharmacies at once, which is the point.

    The current pharmacy is restored afterwards so that a request which was
    scoped before it got here is scoped the same way after.
    """
    before = tenancy.current_pharmacy_id()
    out: list[dict] = []
    try:
        for link in live_links(db, account):
            tenancy.set_current_pharmacy(link.pharmacy_id)
            patient = db.get(Patient, link.patient_id)
            if patient is None:
                # The pharmacy deleted or merged the record the link points
                # at. Say so rather than dropping the pharmacy silently: a
                # patient whose pharmacy vanishes from the app with no word
                # rings the pharmacy, and the pharmacy has nothing to look at.
                out.append({
                    "link_id": link.id,
                    "pharmacy_id": link.pharmacy_id,
                    "pharmacy": _shop_name(db, link.pharmacy_id),
                    "unavailable": "This pharmacy's record of you has "
                                   "changed. Ring them and they will relink "
                                   "it.",
                })
                continue
            out.append({
                "link_id": link.id,
                "pharmacy_id": link.pharmacy_id,
                "pharmacy": _shop_name(db, link.pharmacy_id),
                "linked_at": link.linked_at,
                "record": patient_portal.record(db, patient),
            })
    finally:
        tenancy.set_current_pharmacy(before)

    return {
        "account": {
            "phone": account.phone,
            "display_name": account.display_name or "",
            "since": account.created_at,
        },
        "pharmacies": out,
    }


def _shop_name(db: Session, pharmacy_id: int) -> str:
    with tenancy.unscoped():
        shop = db.get(Pharmacy, pharmacy_id)
    return shop.name if shop else "a pharmacy"


def tell_the_patient(db: Session, *, patient_id: int, pharmacy_id: int,
                     notice: str, data: dict | None = None) -> int:
    """Notify whoever has this patient record in the app, if anybody does.

    The reverse of a link: the pharmacy has done something to a `Patient` row
    and wants the person told. Most patients are not on the app and this
    quietly does nothing, which is the common case and is not a failure.

    Deliberately takes the pharmacy and uses it: a link is to ONE pharmacy's
    record, so a dispatch from Alpha must only reach accounts linked to
    Alpha's row for that person, even where the same account also holds a row
    at Beta.

    Never raises. A notification is a courtesy; a dispatch that could not
    leave the shop because a phone was off would be a worse product.
    """
    from . import push

    try:
        links = (db.query(PatientLink)
                 .filter(PatientLink.patient_id == patient_id,
                         PatientLink.pharmacy_id == pharmacy_id,
                         PatientLink.revoked_at.is_(None)).all())
        if not links:
            return 0
        name = _shop_name(db, pharmacy_id)
        return sum(push.tell(db, kind="account", subject_id=link.account_id,
                             notice=notice, pharmacy=name, data=data)
                   for link in links)
    except Exception:                                      # noqa: BLE001
        import logging

        logging.getLogger("rx5000.push").warning(
            "could not tell the patient about %s", notice, exc_info=True)
        return 0
