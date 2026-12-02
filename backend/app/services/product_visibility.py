"""A line a branch has taken off its searches.

    "The manager should be able to hide certain stock, so the product is not
    visible when it is searched in that branch. Once they make it invisible
    it should not be visible in the dispensary console or anywhere else. The
    only place they can undo it is in the product list. There should be a
    modal where they click their reason."

THE ONE DISTINCTION THIS MODULE EXISTS TO HOLD

A hide stops a product being FOUND. It does not touch a product already
chosen, and it does not touch the stock figure.

    hidden from          every search a person types into - the dispensary
                         console, the till, the counter, a quotation
    still answers        a script line already written against it, a sale
                         already rung up, a report, a stock take, a receipt
                         from a supplier
    unchanged            the quantity on hand. Hiding is not a write-off.
                         Nothing is destroyed and nothing is adjusted

That split is the whole safety of the feature. A hide that reached lookups
as well would break scripts written yesterday - a dispenser would open a
repeat and find the medicine gone from a line they are legally responsible
for. So `only_visible` is applied to SEARCHES, by name, and never to a
query that resolves an id somebody has already committed to.

WHY THE PRODUCTS LIST IS THE EXCEPTION

A manager has to be able to see what they have hidden in order to put it
back, so `GET /stock/products` passes `include_hidden=True` and the row is
returned MARKED rather than removed. Every other search omits it entirely.
That is the asked-for behaviour - "the only place where they can undo that
action is in the product" - and it is also the only arrangement in which
hiding is reversible by the person who did it.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from ..models import HiddenProduct, Product

#: WHY IT WAS HIDDEN. A closed set, chosen by the pharmacy, so that "what is
#: off the floor and why" is a report rather than a read of somebody's
#: typing - and so the reason can be acted on later. A recall is a different
#: thing from a price query and should not have to be told apart by reading
#: prose.
#:
#: The code is what is stored; the sentence is what is shown, and can be
#: improved without migrating rows people are relying on.
REASONS: dict[str, str] = {
    "recalled": "Recalled or quarantined",
    "price_review": "Price or cost under review",
    "bad_stock": "Expired or damaged stock only",
}

#: The sentence a screen shows where a reason is missing or no longer known.
#: Never a dash: a hide with no reason recorded is a fact worth stating in
#: words, and an older row written before the list changed is exactly that.
UNSAID = "no reason was recorded"


def said(code: str | None) -> str:
    """The reason, in words."""
    return REASONS.get(str(code or ""), UNSAID)


def hidden_ids(db: Session, branch_id: int | None) -> set[int]:
    """Which products are hidden at this branch.

    An empty set for a pharmacy with no branch resolved. That is the right
    answer rather than a safe-looking one: a hide BELONGS to a branch, so
    where there is no branch there is nothing hidden, and a caller who
    cannot say which shop they are in must not have a catalogue silently
    thinned by somebody else's decision.
    """
    if branch_id is None:
        return set()
    rows = (db.query(HiddenProduct.product_id)
            .filter(HiddenProduct.branch_id == int(branch_id)).all())
    return {int(r[0]) for r in rows}


def only_visible(query, db: Session, branch_id: int | None):
    """Take the hidden lines out of a product SEARCH.

    Applied to searches by name, code or barcode - never to a lookup of an
    id a person has already chosen. See the module note: a hide that reached
    lookups would empty a script line written yesterday.

    A subquery rather than a fetched set of ids, so a catalogue of sixteen
    thousand lines does not travel into Python to be excluded again.
    """
    if branch_id is None:
        return query
    mine = (db.query(HiddenProduct.product_id)
            .filter(HiddenProduct.branch_id == int(branch_id)))
    return query.filter(~Product.id.in_(mine))


def hidden_at(db: Session, product_id: int,
              branch_id: int | None) -> HiddenProduct | None:
    """The hiding row for one product at one branch, if there is one."""
    if branch_id is None:
        return None
    return (db.query(HiddenProduct)
            .filter(HiddenProduct.product_id == int(product_id),
                    HiddenProduct.branch_id == int(branch_id)).first())


def hide(db: Session, product_id: int, branch_id: int, reason: str,
         user, note: str = "") -> HiddenProduct:
    """Take a line off this branch's searches.

    Idempotent: hiding something already hidden updates the reason rather
    than failing, because the person pressing it is telling us something
    about today and the unique constraint is not an error they should have
    to understand.
    """
    row = hidden_at(db, product_id, branch_id)
    if row is None:
        row = HiddenProduct(product_id=int(product_id),
                            branch_id=int(branch_id))
        # THE PHARMACY, TAKEN OFF THE PRODUCT RATHER THAN LEFT TO THE STAMP.
        #
        # `tenancy.stamp` fills this for a request, because `get_db` registers
        # it per session - but a job or a script holds a bare session with no
        # stamp, and a row written with no pharmacy is invisible to the tenant
        # that created it. The hide would then appear to do nothing: the row
        # is there, the read filter cannot see it, and the medicine goes on
        # being offered. The tenancy module's own note asks callers to pass it
        # explicitly off the record they are about, so that is what this does.
        owner = db.query(Product.pharmacy_id).filter(
            Product.id == int(product_id)).scalar()
        if owner is not None:
            row.pharmacy_id = owner
        db.add(row)
    row.reason = str(reason or "")[:40]
    row.note = str(note or "")[:300]
    row.hidden_by_id = getattr(user, "id", None)
    row.hidden_at = datetime.utcnow()
    db.flush()
    return row


def show(db: Session, product_id: int, branch_id: int) -> bool:
    """Put it back. True if it had been hidden, False if it was not."""
    row = hidden_at(db, product_id, branch_id)
    if row is None:
        return False
    db.delete(row)
    db.flush()
    return True
