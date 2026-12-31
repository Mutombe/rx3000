"""A quotation to a company: its facts, its numbering and its defaults.

WHAT THEY HAD. A Word file with the entire quotation pasted in as ONE PNG.
Not a document with a picture in it - a picture of a document. It could not
be edited, searched, totalled, reprinted or added to; changing a quantity
meant making another one from scratch; and the arithmetic was done by hand
somewhere else and typed in.

Reading it back is what settled the shape of this module, because it shows
what they actually need on the paper:

    the logo, the address, the telephone
    Date, CUSTOMER
    Drug | QTY | Unit price | Total Price
    a heading row in the middle of the lines - "IV SOLUTIONS"
    a pack description inside the drug column - "AMP", "1L", "200ML"
    two bank accounts, USD and ZWG
    and a line reading "$700usd" beside "ZWG24500"

That last one is not decoration. A clinic paying locally needs the figure it
will actually transfer, so a quotation carries a second currency and the
RATE IT WAS CONVERTED AT, stored on the quote. Looked up at print time
instead, a quotation reprinted a fortnight later would quietly show
different money from the one the customer is holding.

MINIMUM WORK IS THE REQUIREMENT, so the defaults do the work: a new
quotation arrives with the bank details, the terms and a validity date
already on it, taken from settings, and adding a line fills the description,
the pack and the price from the catalogue. Everything then edits.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..models import (Company, Product, Quotation, QuotationItem, Setting,
                      User)

#: How long a price holds unless somebody says otherwise. Thirty days is what
#: their own paperwork implies and is short enough to survive a rate move.
HOLDS_FOR_DAYS = 30

#: THE TWO WAYS A LINE CAN BE QUOTED, and the reason this module has to know
#: the difference rather than leave it to whoever is typing.
#:
#: A clinic asks for "60 Amlodipine 5mg" and a wholesaler asks for "2 boxes of
#: 30". The paper looked the same either way - a Qty, a wording in the Unit
#: column, a Unit price - but the PRICE does not: `product.unit_price` is what
#: a PACK sells for and `product.per_unit()` is a thirtieth of it. Quoting the
#: units and leaving the pack price standing is a quotation thirty times the
#: real figure, and nothing on the screen said so, because the Unit column is
#: free text and free text cannot drive arithmetic.
#:
#: So the basis is a FACT ON THE LINE, per line, and the price follows it.
BASES = ("pack", "unit")


def basis(said: str | None, product: "Product | None" = None) -> str:
    """Settle which basis a line is on, defaulting from the product.

    A product that comes one to a pack has no pack to speak of - a 1L bag of
    saline is the thing itself - so it defaults to units; anything that comes
    thirty to a box defaults to packs, which is what every line written before
    this existed meant. A free-text line has no catalogue to ask, so it keeps
    whatever it was given and falls back to packs.
    """
    want = (said or "").strip().lower()
    if want in BASES:
        return want
    if product is not None and product.per_pack <= 1:
        return "unit"
    return "pack"


def unit_word(product: "Product | None") -> str:
    """What one of them is called, for the Unit column of a unit line.

    The dosage form is what the catalogue holds - "Tablet", "Capsule" - and is
    already how the counter talks about a single one. Where there is none,
    "each" is honest and says nothing untrue.
    """
    said = ((getattr(product, "dosage_form", "") or "") if product is not None
            else "").strip()
    return (said.lower() or "each")[:40]


def catalogue_price(product: "Product | None", on: str) -> float:
    """What the catalogue says ONE of whatever is being quoted costs.

    The single place the two prices are chosen between. Anything that copies a
    price onto a line goes through here, so a basis can never be changed
    without the money following it.
    """
    if product is None:
        return 0.0
    return float(product.per_unit() if on == "unit"
                 else (product.unit_price or 0.0))


def pack_label(product: "Product | None", on: str) -> str:
    """The default wording in the Unit column for this basis.

    Still free text afterwards - their own quote carries "AMP", "1L" and
    "200ML" and none of those come out of a catalogue - but it starts off
    saying the same thing the arithmetic is doing.
    """
    if product is None:
        return ""
    if on == "unit":
        return unit_word(product)
    return f"{product.per_pack}s" if product.per_pack > 1 else ""

#: The settings a quotation fills itself in from. Each is plain text the
#: pharmacy edits once; a quote takes a COPY, so changing these next year
#: does not rewrite what a customer was told last year.
DEFAULTS = {
    "quotation.banking": (
        "Bank Name: CABS\n"
        "Account Name: Carexpress Pharmacy\n"
        "USD Account: 1149442905\n"
        "ZWG Account: 1149441879"),
    "quotation.terms": (
        "Prices are quoted per the quantities above and hold until the date "
        "shown.\n"
        "Availability is subject to stock at the time of order.\n"
        "Payment on delivery unless an account has been agreed."),
}


def setting(db: Session, key: str) -> str:
    row = (db.query(Setting).filter(Setting.key == key).first())
    if row is not None and (row.value or "").strip():
        return row.value
    return DEFAULTS.get(key, "")


def next_number(db: Session) -> str:
    """QT-00014. Per pharmacy, because the scope filter is already on."""
    last = (db.query(func.max(Quotation.number))
            .filter(Quotation.number.like("QT-%")).scalar()) or ""
    try:
        n = int(str(last).split("-")[-1]) + 1
    except (ValueError, IndexError):
        n = 1
    # A GAP IS BETTER THAN A COLLISION. Two people starting a quotation in
    # the same second would otherwise be handed the same number, and a
    # quotation number is what a customer quotes back.
    while db.query(Quotation.id).filter(
            Quotation.number == f"QT-{n:05d}").first():
        n += 1
    return f"QT-{n:05d}"


def start(db: Session, *, user: User | None, company_id: int | None = None,
          customer_name: str = "", branch_id: int | None = None,
          currency_code: str = "USD", also_currency: str = "",
          also_rate: float | None = None) -> Quotation:
    """A new quotation, already filled in as far as it can be."""
    company = None
    if company_id:
        company = db.query(Company).filter(Company.id == company_id).first()

    row = Quotation(
        number=next_number(db),
        branch_id=branch_id or getattr(user, "branch_id", None),
        company_id=company.id if company else None,
        customer_name=(customer_name.strip()
                       or (company.name if company else ""))[:160],
        customer_address=(company.address if company else "") or "",
        customer_contact=(company.phone or company.email
                          if company else "") or "",
        quoted_on=date.today(),
        valid_until=date.today() + timedelta(days=HOLDS_FOR_DAYS),
        currency_code=(currency_code or "USD").upper()[:5],
        also_currency=(also_currency or "").upper()[:5],
        also_rate=also_rate,
        banking=setting(db, "quotation.banking"),
        terms=setting(db, "quotation.terms"),
        status="draft",
        prepared_by_id=getattr(user, "id", None),
    )
    db.add(row)
    db.flush()
    return row


def add_line(db: Session, row: Quotation, *, product_id: int | None = None,
             description: str = "", pack: str = "", quantity: float = 1.0,
             unit_price: float | None = None, sold_as: str | None = None,
             is_heading: bool = False) -> QuotationItem:
    """One line, filled from the catalogue where a product was named.

    THE PRICE IS COPIED ONTO THE LINE, not referenced. See `Quotation`: a
    quote that re-read the catalogue would change under the customer's feet
    between being sent and being accepted.
    """
    product = None
    if product_id:
        product = db.query(Product).filter(Product.id == product_id).first()

    # WHICH BASIS, AND THEREFORE WHICH PRICE. Settled before anything is
    # copied: see `BASES`. `shelf` is what the catalogue says one of them
    # costs ON THIS BASIS, so a typed price is compared against the right
    # figure and `was_priced_at` does not report a negotiation that never
    # happened.
    on = basis(sold_as, product)
    shelf = catalogue_price(product, on)
    price = shelf if unit_price is None else float(unit_price)
    at = db.query(func.coalesce(func.max(QuotationItem.sort_order), -1)).filter(
        QuotationItem.quotation_id == row.id).scalar()

    item = QuotationItem(
        quotation_id=row.id,
        product_id=product.id if product is not None else None,
        description=(description.strip()
                     or (product.name if product is not None else ""))[:200],
        pack=(pack.strip() or pack_label(product, on))[:40],
        sold_as=on,
        quantity=0.0 if is_heading else float(quantity or 0),
        unit_price=0.0 if is_heading else round(price, 4),
        line_total=0.0 if is_heading
        else round(float(quantity or 0) * price, 2),
        # SAID WHERE IT WAS NEGOTIATED. A price typed over the shelf one is
        # a decision somebody made, and the quote can show it as such rather
        # than pretending the shelf price was always this.
        was_priced_at=(round(shelf, 2)
                       if (product is not None and not is_heading
                           and abs(shelf - price) > 0.005) else None),
        is_heading=bool(is_heading),
        sort_order=int(at) + 1,
    )
    # ONTO THE PARENT'S OWN COLLECTION, not just into the session.
    #
    # `db.add(item)` alone writes the row and leaves `row.items` exactly as it
    # was last loaded, so a caller that already read the quotation goes on
    # seeing it without this line. The router survives that by re-querying on
    # every request; anything working inside one session - a guard, a job, a
    # second call in the same handler - does not, and the line it just added
    # is missing from the total it then prints.
    #
    # Caught by appending a heading after a product line and finding one line
    # in the Word file. Autoflush is off on these sessions, so nothing
    # corrected it on the way past.
    row.items.append(item)
    db.flush()
    return item


def reprice(item: QuotationItem, *, quantity: float | None = None,
            unit_price: float | None = None, sold_as: str | None = None,
            product: Product | None = None) -> None:
    """Change a line and keep its total - and its basis - with it.

    CHANGING THE BASIS RE-PRICES THE LINE, which is the whole point of the
    basis being a fact rather than a word in a text box. Turning "2 packs of
    30" into units means 2 TABLETS, and leaving the pack price on it would
    quote two tablets at a box each; the price has to move with it or the
    flexibility is just a new way to be wrong.
    """
    if sold_as is not None:
        want = basis(sold_as, product)
        moved = want != (item.sold_as or "pack")
        item.sold_as = want
        # Re-read the catalogue for the new basis, UNLESS this same call is
        # setting a price by hand - somebody switching to units and typing
        # their own figure meant the figure they typed.
        if moved and product is not None and unit_price is None:
            item.unit_price = round(catalogue_price(product, want), 4)
            # And the wording, where it was still the one this module wrote.
            # A label somebody typed themselves - "AMP", "200ML" - is theirs
            # and is left alone.
            other = "unit" if want == "pack" else "pack"
            if (item.pack or "") in ("", pack_label(product, other)):
                item.pack = pack_label(product, want)[:40]
    if quantity is not None:
        item.quantity = float(quantity)
    if unit_price is not None:
        item.unit_price = round(float(unit_price), 4)
    # BOTH SIDES COUNT THE SAME THING, whichever thing that is. `quantity` is
    # in packs on a pack line and in single units on a unit line, and
    # `unit_price` was copied to match it in `add_line` or just above, so this
    # multiplication is true on either basis. A row reads "2 | 30s | 14.00 |
    # 28.00" - two packs at the pack price - or "60 | tablet | 0.4667 | 28.00"
    # - sixty tablets at a thirtieth of it.
    item.line_total = (0.0 if item.is_heading
                       else round((item.quantity or 0)
                                  * (item.unit_price or 0), 2))


def facts(db: Session, row: Quotation) -> dict:
    """Everything a format needs, settled once.

    Written the way `order_document` is, and for its reason: a quotation
    leaves here as a screen, a PDF and a Word file, and each working out its
    own totals is how three documents with the same number come to disagree.
    """
    from .. import models
    from . import pharmacy_identity

    pharmacy = (db.query(models.Pharmacy)
                .filter(models.Pharmacy.id == row.pharmacy_id).first())
    branch = (db.query(models.Branch).filter(models.Branch.id == row.branch_id)
              .first() if row.branch_id else None)
    who = (db.query(User).filter(User.id == row.prepared_by_id).first()
           if row.prepared_by_id else None)
    us = pharmacy_identity.of(db, branch)

    lines = []
    for item in sorted(row.items, key=lambda i: (i.sort_order, i.id)):
        lines.append({
            "id": item.id,
            "is_heading": bool(item.is_heading),
            "description": item.description or "",
            "pack": item.pack or "",
            #: PACKS OR SINGLE UNITS. The screen draws the choice and the
            #: paper says it in words, so a customer reading "60" knows
            #: whether sixty boxes or sixty tablets are being quoted.
            "sold_as": (item.sold_as or "pack"),
            "quantity": (None if item.is_heading
                         else round(float(item.quantity or 0), 2)),
            #: FOUR PLACES, NOT TWO, and only because a single unit can
            #: cost less than a cent. A thirtieth of 14.00 is 0.4667, and
            #: handing the documents 0.47 gives them a column that does not
            #: multiply out: 0.47 x 60 is 28.20 beside a line total of 28.00,
            #: and a customer with a calculator is holding a quotation the
            #: pharmacy cannot explain. Rounding the STORED price instead was
            #: the other way out and is worse - see `Product.per_unit`: a
            #: capsule out of a tub of a thousand is a twentieth of a cent,
            #: and two places turn it into nothing or into double.
            #:
            #: The renderers print two places where two are exact and four
            #: where they are not, so an ordinary pack quotation is unchanged.
            "unit_price": (None if item.is_heading
                           else round(float(item.unit_price or 0), 4)),
            "line_total": (None if item.is_heading
                           else round(float(item.line_total or 0), 2)),
            "was_priced_at": item.was_priced_at,
            "product_id": item.product_id,
        })

    total = round(sum(l["line_total"] or 0 for l in lines), 2)
    rate = float(row.also_rate or 0)

    # ---- THE LINES, GROUPED THE WAY THEY ARE READ -----------------------
    #
    # A heading opens a section and everything under it belongs to it, until
    # the next heading. Anything quoted before the first heading is its own
    # unnamed group rather than being dropped or forced under a heading
    # somebody did not write.
    #
    # EACH SECTION CARRIES ITS OWN SUBTOTAL, which is the thing a customer
    # with a budget per trade actually reads: "what are the IV fluids going
    # to cost me" is not answerable from a flat list of forty lines and a
    # grand total. The subtotals are summed here, once, for the same reason
    # the grand total is - so the screen, the PDF and the Word file cannot
    # disagree about them.
    sections: list[dict] = []
    for line in lines:
        if line["is_heading"] or not sections:
            sections.append({
                "title": (line["description"] if line["is_heading"] else ""),
                "lines": [],
                "subtotal": 0.0,
                "count": 0,
            })
            if line["is_heading"]:
                continue
        here = sections[-1]
        here["lines"].append(line)
        here["count"] += 1
        here["subtotal"] = round(here["subtotal"] + (line["line_total"] or 0), 2)
    # A heading somebody typed and never put anything under is not a section,
    # it is an unfinished thought, and printing an empty band with a 0.00
    # beside it makes the document look wrong rather than the quotation look
    # unfinished.
    sections = [s for s in sections if s["lines"]]

    tax_pct = row.tax_percent
    tax = (round(total * float(tax_pct) / 100.0, 2)
           if tax_pct not in (None, "") else None)
    due = round(total + (tax or 0), 2)

    # ---- WHAT THEY HAVE ALREADY HANDED OVER, AND WHAT IS LEFT ------------
    #
    # Worked out HERE, with the rest of the money, because the screen, the
    # PDF and the Word file all read this one dictionary. A balance computed
    # on the editor and again in the document is two subtractions that agree
    # until somebody changes the tax rate.
    #
    # Capped at the bill. A deposit larger than the quotation is somebody
    # typing, or a quotation that shrank after a deposit was taken, and
    # printing "balance due -40.00" invites the customer to ask for forty
    # dollars at a counter that has no idea what they are talking about.
    # The overpayment is reported separately so the screen can say so.
    paid = round(min(max(float(row.amount_paid or 0.0), 0.0), due), 2)
    over = round(max(float(row.amount_paid or 0.0) - due, 0.0), 2)
    balance = round(due - paid, 2)
    return {
        #: THE ROW'S OWN ID, which this did not carry and should have.
        #:
        #: Without it, creating a quotation could not open it: the console
        #: posted, got back a number, and then had to SEARCH for that number
        #: to find the id - a second round trip on the critical path of a
        #: button somebody presses to start typing. So "New quotation" sat
        #: there spinning on the list page instead of landing on the editor,
        #: which already draws itself as skeletons while it loads.
        "id": row.id,
        "number": row.number,
        "status": row.status,
        "quoted_on": row.quoted_on.isoformat() if row.quoted_on else "",
        #: THE SAME SHAPE AS `holds_until_said`, and for the same reason: the
        #: two dates sit one above the other on the paper, and an ISO date
        #: beside a written one reads as a mistake in the document rather
        #: than as two formats.
        "quoted_on_said": (row.quoted_on.strftime("%d %B %Y")
                           if row.quoted_on else "no date"),
        "valid_until": (row.valid_until.isoformat()
                        if row.valid_until else ""),
        #: SAID, NOT LEFT BLANK. A quotation with no expiry is a price
        #: promised forever, and the paper has to admit that rather than
        #: print an empty field somebody reads as "no limit intended".
        "holds_until_said": (row.valid_until.strftime("%d %B %Y")
                             if row.valid_until
                             else "no expiry date was set on this quotation"),
        "currency": row.currency_code or "USD",
        "also_currency": row.also_currency or "",
        "also_rate": row.also_rate,
        "customer": {
            "name": row.customer_name or "",
            "address": row.customer_address or "",
            "contact": row.customer_contact or "",
            "reference": row.their_reference or "",
            "company_id": row.company_id,
        },
        #: WHOSE PHARMACY THIS IS, from the one place that settles it.
        #: `pharmacy_identity.of` already falls the right way round - the
        #: branch's own address and telephone where it has them, the
        #: business's where it does not - because "telephone the shop that
        #: served you" has to reach that shop. Working it out here again is
        #: how a quotation comes to print a different address from the
        #: statement that follows it.
        #:
        #: It also carries the pharmacy's own LOGO, which is what was asked
        #: for and which no printed document was using. See `brand.mark`.
        "from": dict(us, email=(pharmacy.email if pharmacy else "") or ""),
        "subject": row.subject or "",
        "lines": lines,
        "sections": sections,
        "count": sum(1 for l in lines if not l["is_heading"]),
        #: Before tax. `due` is what they will actually pay.
        "total": total,
        "tax_percent": tax_pct,
        "tax": tax,
        "due": due,
        #: Nought prints nothing: a quotation with no deposit must not carry
        #: a line reading "less paid 0.00", which looks like a mistake.
        "paid": paid,
        "paid_note": row.paid_note or "",
        #: What the customer actually owes now. Equal to `due` where nothing
        #: has been paid, so a document can print this line always and a
        #: screen can decide whether the pair above it is worth showing.
        "balance": balance,
        #: A deposit bigger than the bill, said rather than hidden in a
        #: negative balance. Nought in the ordinary case.
        "overpaid": over,
        #: The same money in the currency they will actually transfer. Off
        #: `due` rather than `total`, because a clinic transferring locally
        #: transfers the whole bill and not the part before tax.
        "also_total": (round(due * rate, 2) if rate > 0 else None),
        #: The same conversion for what is actually left to transfer. A
        #: customer who has paid a deposit transfers the balance, and a
        #: document that converts only the full bill makes them do the sum
        #: in the wrong currency.
        "also_balance": (round(balance * rate, 2) if rate > 0 else None),
        "banking": row.banking or "",
        "terms": row.terms or "",
        "notes": row.notes or "",
        "prepared_by": (who.full_name or who.username) if who else "",
    }


def mark_sent(db: Session, row: Quotation) -> None:
    if row.status == "draft":
        row.status = "sent"
    row.sent_at = datetime.utcnow()
    db.flush()
