"""An order, as facts, before anybody decides what it looks like.

WHY THERE IS A DOCUMENT AND NOT JUST AN ORDER

A purchase order already leaves here three ways: as the plain text a
wholesaler's order desk reads, as the screen a buyer looks at, and as a line
in the ledger. Each one reaches into `PurchaseOrder` and its items and works
out what it needs, and each one works out something slightly different —
whether a quantity is in packs or units, whose code to print, what to do when
a supplier has no account number.

A fourth way out is a file another company's software parses, and that is
where "slightly different" stops being survivable: a file is not read by a
person who can tell that 600 means tablets. So the facts are settled once,
here, and every way out is a view of the same settled thing.

WHAT A FACT IS

Everything in `FACTS` below is something about this order that is true before
anybody has chosen a format. A format names facts; it cannot invent one,
because the screen that builds a format offers this list and nothing else.
That is the whole reason a wholesaler becomes a row rather than a function.

THE TWO FACTS THAT ARE NOT OBVIOUS

`their_code` and `their_quantity`. A wholesaler matches on THEIR catalogue
number and sells in THEIR unit — a case of twenty boxes. Our stock code and
our tablet count are both correct and both useless to their parser. Where
`SupplierProduct` holds the pair, these carry it; where it does not, they are
empty and the file says so rather than quietly sending our number under their
heading, which is how an order for one case becomes an order for six hundred.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

from sqlalchemy.orm import Session

from .. import tenancy
from ..models import (Branch, Pharmacy, Product, PurchaseOrder,
                      PurchaseOrderItem, Supplier, SupplierProduct)


@dataclass
class Line:
    """One medicine on one order, in both parties' terms."""
    number: int
    #: Ours.
    code: str
    barcode: str
    name: str
    #: Theirs, where the pair is on record. Empty, never guessed.
    their_code: str
    their_name: str
    #: What we ordered, in the units the shelf is counted in.
    quantity: int
    #: The same order in the supplier's own unit, where their pack is known.
    #: None where it is not, which is a different thing from one.
    their_quantity: int | None
    pack_size: str
    units_per_pack: int
    unit_cost: float
    line_total: float
    schedule: int


@dataclass
class Document:
    """One order, settled."""
    number: str
    raised_on: datetime
    # ---- who is buying ------------------------------------------------
    buyer: str
    buyer_registration: str
    buyer_vat: str
    buyer_address: str
    buyer_phone: str
    buyer_email: str
    branch: str
    deliver_to: str
    # ---- who is selling -----------------------------------------------
    supplier: str
    supplier_account: str
    supplier_email: str
    supplier_terms: str
    # ---- what ----------------------------------------------------------
    lines: list[Line] = field(default_factory=list)
    notes: str = ""

    @property
    def total(self) -> float:
        return round(sum(line.line_total for line in self.lines), 2)

    @property
    def line_count(self) -> int:
        return len(self.lines)


#: Every fact a format may name, and what to call it on a screen.
#:
#: The key is what a format stores; the first word of the description is what
#: the heading row says by default. Ordered as somebody building a format
#: thinks: the line first, because that is what a file is mostly made of.
FACTS: dict[str, str] = {
    # ---- the line ------------------------------------------------------
    "line.number": "Line number, counting from one",
    "line.code": "Our stock code",
    "line.barcode": "Barcode",
    "line.name": "Medicine, as we call it",
    "line.their_code": "Their catalogue number, where we hold it",
    "line.their_name": "Medicine, as they call it",
    "line.quantity": "Quantity, in the units the shelf is counted in",
    "line.their_quantity": "Quantity, in their pack",
    "line.pack_size": "Pack, as written on the box",
    "line.units_per_pack": "Units in one of our packs",
    "line.unit_cost": "Cost of one, as last known",
    "line.line_total": "Cost of the line",
    "line.schedule": "Schedule",
    # ---- the order -----------------------------------------------------
    "order.number": "Our order number",
    "order.raised_on": "The date it was raised",
    "order.total": "What the whole order comes to",
    "order.line_count": "How many lines are on it",
    "order.notes": "Anything written on the order",
    # ---- who is buying --------------------------------------------------
    "buyer.name": "This pharmacy",
    "buyer.registration": "This pharmacy's registration number",
    "buyer.vat": "This pharmacy's VAT number",
    "buyer.address": "This pharmacy's address",
    "buyer.phone": "This pharmacy's telephone",
    "buyer.email": "This pharmacy's email",
    "buyer.branch": "The shop it is for",
    "buyer.deliver_to": "Where it is to be delivered",
    # ---- who is selling -------------------------------------------------
    "supplier.name": "The supplier",
    "supplier.account": "Our account number with them",
    "supplier.email": "Their email",
    "supplier.terms": "Their payment terms",
}


#: Where a fact's name differs from the attribute holding it.
#:
#: `buyer.name` is `Document.buyer` rather than `Document.buyer_name`, and
#: the branch and the delivery address belong to the order although they
#: read better under the buyer. Four exceptions, written down rather than
#: expressed as a condition inside the lookup, where they were a line
#: nobody could read twice the same way.
_NAMED: dict[str, str] = {
    "buyer.name": "buyer",
    "buyer.branch": "branch",
    "buyer.deliver_to": "deliver_to",
    "supplier.name": "supplier",
}


def _of(document: Document, line: Line | None, key: str):
    """One fact, by name. Returns None where the order does not have it."""
    if key in _NAMED:
        return getattr(document, _NAMED[key], None)
    where, _, what = key.partition(".")
    if where == "line":
        return getattr(line, what, None) if line is not None else None
    if where == "order":
        return getattr(document, what, None)
    if where in ("buyer", "supplier"):
        return getattr(document, f"{where}_{what}", None)
    return None


def fact(document: Document, line: Line | None, key: str):
    """The public way in. Unknown keys answer None rather than raising.

    A format may name a fact that was removed in a later version, and a file
    that comes out with one blank column is a problem somebody can see and
    fix. A 500 in the middle of a buying run is not.
    """
    return _of(document, line, key)


def _address(parts: list[str]) -> str:
    return ", ".join(p.strip() for p in parts if p and p.strip())


def of_order(db: Session, order: PurchaseOrder) -> Document:
    """Settle one order into facts.

    Reads rather than computes wherever it can. `their_code` and the supplier
    pack come from `SupplierProduct`, in one query for the whole order, and
    are left empty where nobody has recorded them.
    """
    supplier = db.get(Supplier, order.supplier_id) if order.supplier_id else None
    branch = db.get(Branch, order.branch_id) if getattr(order, "branch_id", None) else None
    # THE PHARMACY, NOT A COMPANY.
    #
    # `Company` is the CRM's — a clinic, an employer, a wholesale account. The
    # buyer on a purchase order is the tenant itself, and a document that put
    # a customer's name in the From line would be a real order sent in
    # somebody else's name. Read unscoped because `Pharmacy` is the table
    # tenancy is keyed on and therefore is not itself scoped by it.
    us = None
    pharmacy_id = tenancy.current_pharmacy_id()
    if pharmacy_id:
        with tenancy.unscoped():
            us = db.get(Pharmacy, pharmacy_id)

    items: list[PurchaseOrderItem] = list(order.items or [])
    product_ids = [i.product_id for i in items if i.product_id]
    theirs: dict[int, SupplierProduct] = {}
    if supplier and product_ids:
        theirs = {
            row.product_id: row for row in
            db.query(SupplierProduct)
            .filter(SupplierProduct.supplier_id == supplier.id,
                    SupplierProduct.product_id.in_(product_ids)).all()}
    # The medicines in one query, like their codes above. An order of eighty
    # lines was eighty round trips for something one `IN` answers, and this
    # runs on every preview, every download and every send.
    goods: dict[int, Product] = {
        product.id: product for product in
        db.query(Product).filter(Product.id.in_(product_ids)).all()
    } if product_ids else {}

    lines: list[Line] = []
    for n, item in enumerate(items, start=1):
        product = goods.get(item.product_id) if item.product_id else None
        pair = theirs.get(item.product_id)
        quantity = int(item.quantity_ordered or 0)
        # Their unit, where their pack is on record and holds more than one of
        # ours. A pack of one is the same as not knowing, and saying "1 case"
        # when a case is a box helps nobody.
        their_quantity = None
        if pair and (pair.pack_size or 1) > 1:
            size = int(pair.pack_size or 1)
            # Rounded UP: a wholesaler cannot send two thirds of a case, and a
            # short order is the failure this is meant to prevent.
            their_quantity = -(-quantity // size)
        lines.append(Line(
            number=n,
            code=(product.stock_code or "") if product else "",
            barcode=(product.barcode or "") if product else "",
            name=(product.name or "") if product else "",
            their_code=(pair.their_code or "") if pair else "",
            their_name=(pair.their_name or "") if pair else "",
            quantity=quantity,
            their_quantity=their_quantity,
            pack_size=(product.pack_size or "") if product else "",
            units_per_pack=int(getattr(product, "units_per_pack", 1) or 1) if product else 1,
            unit_cost=round(float(item.unit_cost or 0.0), 2),
            line_total=round(float(item.unit_cost or 0.0) * quantity, 2),
            schedule=int(getattr(product, "schedule", 0) or 0) if product else 0,
        ))

    return Document(
        number=order.order_number or "",
        raised_on=order.created_at or datetime.utcnow(),
        # The trading name where there is one: it is what is over the door
        # and what a wholesaler's account is in.
        buyer=((us.trading_name or us.name) if us else "") or "",
        buyer_registration=(us.registration_no if us else "") or "",
        buyer_vat=(us.vat_number if us else "") or "",
        buyer_address=_address([
            (us.address if us else ""), (us.city if us else "")]),
        buyer_phone=(us.phone if us else "") or "",
        buyer_email=(us.email if us else "") or "",
        branch=(branch.name if branch else "") or "",
        deliver_to=_address([
            getattr(branch, "address", "") if branch else "",
            getattr(branch, "city", "") if branch else "",
        ]) or (us.address if us else "") or "",
        supplier=(supplier.name if supplier else "") or "",
        supplier_account=(supplier.account_number if supplier else "") or "",
        supplier_email=(supplier.email if supplier else "") or "",
        supplier_terms=(supplier.payment_terms if supplier else "") or "",
        lines=lines,
        notes=order.notes or "",
    )


def missing_their_codes(document: Document) -> list[Line]:
    """Lines this supplier's own system will not recognise.

    Said rather than sent. A file keyed on a column that is blank for half its
    lines is one the other end rejects in full, and finding out which half
    from their error report is a morning nobody has.
    """
    return [line for line in document.lines if not line.their_code]
