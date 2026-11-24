"""Whose pharmacy this is, for anything a patient or a funder reads.

A dispensing label, a claim copy and a receipt all have to name the pharmacy
that handed the medicine over: its trading name, where it is, its telephone
number and the number it is registered under. That is not decoration. It is how
a patient with a reaction telephones the right shop at nine at night, and how an
inspector ties a sticker on a box to a licensed premises.

WHERE IT USED TO COME FROM, AND WHY THAT WAS WRONG

`settings.PHARMACY_NAME` and friends — environment variables on the server.
That is right for a desktop install serving one pharmacy and wrong for a hosted
server that holds several: every label printed by every tenant said "RX5000
Pharmacy", with the placeholder registration number `Y123456` under it, because
those are the defaults the software ships with. CareXpress printed another
company's name on their own boxes.

So the pharmacy's own record is the authority, then the branch that is more
specific than it, and the environment only where there is no record at all,
which is the single-tenant case those variables were written for.

A field nobody has filled in is left empty rather than defaulted. An empty
address line on a sticker is a gap somebody notices and fills; a plausible
wrong one is a gap nobody ever notices.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from .. import branch_scope
from ..config import settings
from ..models import Branch, Pharmacy
from ..tenancy import current_pharmacy_id, unscoped


def street_and_town(street: str | None, town: str | None) -> str:
    """One address line, without saying the town twice.

    Pharmacies write the town into the address field - "52 Josiah Chinamano
    Ave, Cnr Leopold Takawira, Harare" - and appending the city column to that
    gives "...Harare, Harare" on every sticker, slip and statement. Lived here
    in three copies before this: on the dispensing label, on the receipt and on
    neither of the two screens that needed it.
    """
    street = (street or "").strip().rstrip(",")
    town = (town or "").strip()
    if not town or street.lower().endswith(town.lower()):
        return street
    return f"{street}, {town}" if street else town


def branch_in_force(db: Session) -> Branch | None:
    """The one shop this request is standing in, where there is exactly one.

    Read off the branch scope the token already established for the request,
    so nothing has to be passed down through a printer. A dispenser belongs to
    one branch and that is her premises; a relief pharmacist covering two, an
    area manager and head office see several, and then there is no single shop
    to name - the business's own details are the right answer for them, and a
    guess between two shops would be worse than the group's address.

    The `x-branch` header narrows the same scope, so an area manager who has
    picked a shop on screen prints that shop's receipt rather than the group's.

    AND THE SHOP HAS TO BE THIS BUSINESS'S. The header is intersected with what
    the token allows, which bounds it for anybody placed in a branch - but the
    token of somebody who sees the whole group carries no branch list at all,
    so for them the intersection is whatever number they sent. Everywhere else
    that is harmless, because the queries it narrows are tenancy-scoped too and
    a foreign branch id simply matches nothing. Here it would be a different
    pharmacy's street printed at the head of this pharmacy's receipt, so the
    pharmacy is named in the query rather than left to a filter.
    """
    ids = branch_scope.visible_branch_ids()
    if ids is None or len(ids) != 1:
        return None
    pharmacy_id = current_pharmacy_id()
    if not pharmacy_id:
        return None
    # The branch filter is lifted and the tenancy check written out: asking a
    # branch row to prove it belongs to itself would match nothing, and the
    # tenancy is the half that must not be lifted.
    with branch_scope.every_branch(), unscoped():
        return (db.query(Branch)
                .filter(Branch.id == next(iter(ids)),
                        Branch.pharmacy_id == pharmacy_id)
                .first())


def name_of(db: Session) -> str:
    """What to sign a message to a patient with.

    `of()` returns ten fields and a message wants one, and the difference
    matters: a caller reaching for `settings.PHARMACY_NAME` because the full
    lookup looked like work is how every tenant's patients came to be wished a
    happy birthday by somebody else's pharmacy. One short call, no excuse.

    Falls back to the environment for the single-tenant desktop install, which
    is the one case those variables were ever right for.
    """
    return (of(db).get("name") or "").strip() or settings.PHARMACY_NAME


def of(db: Session, branch: Branch | None = None) -> dict:
    """The pharmacy in force: its name, registration number, address and phone.

    Overlaid with the branch's own where this request is standing in one shop.
    A receipt names the premises that sold the medicine and a label names the
    premises that dispensed it - a branch is licensed in its own right, and
    "telephone the shop that served you" has to reach that shop rather than
    head office. Pass `branch` where the caller knows better than the scope
    does, which is the case for a document printed about an older dispensing.
    """
    pharmacy = None
    pharmacy_id = current_pharmacy_id()
    if pharmacy_id:
        with unscoped():
            pharmacy = db.get(Pharmacy, pharmacy_id)
    if pharmacy is None:
        # No tenancy at all: the desktop install, where the environment is the
        # only place these have ever been.
        return {"name": settings.PHARMACY_NAME, "reg_no": settings.PHARMACY_REG_NO,
                "address": settings.PHARMACY_ADDRESS, "phone": settings.PHARMACY_PHONE,
                "registered_name": "", "city": "", "branch": "",
                "vat_number": "", "tin": "", "logo": ""}

    if branch is None:
        branch = branch_in_force(db)

    def mine(field: str) -> str:
        """The branch's own answer, or the business's where it has none.

        A blank on a branch is not a decision, it is a field nobody filled in,
        and a receipt with no telephone number on it is worse than one carrying
        head office's. So a blank falls through rather than overriding.
        """
        at_branch = (getattr(branch, field, "") or "").strip() if branch else ""
        return at_branch

    return {
        # The trading name is what is over the door; the registered name is what
        # is on the licence, and the patient knows the first one.
        "name": (pharmacy.trading_name or pharmacy.name or "").strip(),
        # THE SHOP, where the business has more than one and this request is
        # standing in it. The name over the door is the group's and the same on
        # every slip in the group; this is the one line that says which counter.
        "branch": (branch.name or "").strip() if branch else "",
        # A branch is licensed in its own right, and the number that prints on
        # a receipt is the premises' own.
        "reg_no": mine("registration_no") or (pharmacy.registration_no or "").strip(),
        # BOTH names, because a real till slip prints both: the trading name
        # over the door on the first line and the registered company under it.
        # The licence is held by one and the customer knows the other.
        "registered_name": (pharmacy.name or "").strip(),
        # WHERE IT IS, as one fact rather than two. A branch with a street and
        # no town, overlaid field by field, would print its own street under
        # head office's city - which in a group trading in two cities is a
        # street address in the wrong town, and reads as deliberate.
        **({"address": mine("address"), "city": mine("city")}
           if mine("address") else
           {"address": (pharmacy.address or "").strip(),
            "city": (pharmacy.city or "").strip()}),
        "phone": mine("phone") or (pharmacy.phone or "").strip(),
        # What makes the slip a TAX invoice rather than a till roll. Not
        # overlaid: a group holds ONE VAT registration and one taxpayer number,
        # and a branch that printed its own would be printing a number that
        # does not exist.
        "vat_number": (pharmacy.vat_number or "").strip(),
        "tin": (pharmacy.tin or "").strip(),
        # THE WORDMARK, read from the same setting the printed documents use.
        # A second copy of a logo is a second thing to replace when it changes,
        # and the till slip and the statement should never show two of them.
        "logo": _logo(db),
    }


def _logo(db) -> str:
    """The pharmacy's wordmark, or nothing where none was uploaded."""
    from ..models import Setting

    row = (db.query(Setting)
           .filter(Setting.key == "company.logo").first())
    return (getattr(row, "value", "") or "") if row is not None else ""
