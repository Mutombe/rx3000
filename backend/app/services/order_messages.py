"""An order, written out ready to copy into whatever the supplier actually uses.

WHY THIS EXISTS, IN NUMBERS

`order_send` emails the order to `Supplier.email` and refuses without one.
That is the right thing to do and it reaches nobody here: at the live
pharmacy there are **190 suppliers and not one has an email address or a
telephone number on file**, and across the whole estate **no order has ever
been transmitted** - not even at the pharmacies whose six suppliers all have
an address.

So the portal and the email button between them cover the suppliers a
Zimbabwean pharmacy does not have. The order desk is on WhatsApp, or it is a
phone call, or it is a rep who comes on Tuesdays. What the counter needs is
not another channel we control - it is the order written out properly, in the
shape the thing they are about to paste it into expects, with one tap to copy.

WHY THREE AND NOT ONE

Because a fixed-width document is unreadable on a phone. `order_send.document`
lays the order out in columns for an order desk reading it in an email client,
which is exactly right there and turns into ragged nonsense in WhatsApp on a
480px screen. The three are:

  EMAIL      the existing document, unchanged, with a subject line. Whoever
             has an address gets exactly what the Send button would have sent,
             so the two paths cannot drift apart.

  WHATSAPP   one line per item, no columns, no padding. Leads with the order
             number because that is what gets quoted back.

  SMS        the shortest honest version: the order number, how many lines,
             the total, and that the list is coming. An SMS cannot carry
             fourteen medicines and pretending otherwise sends half an order.

WHAT IS DELIBERATELY NOT HERE

This module does not send anything, and it records nothing. A pasted message
is a thing the pharmacy did, not a thing the system did, and writing
`sent_at` on the strength of somebody pressing Copy would make the order log
claim a transmission that may never have happened. `order_send` is still the
only thing that sets that field. The screen says so.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from ..models import Product, PurchaseOrder, Supplier
from . import order_send


def _lines(db: Session, order: PurchaseOrder) -> tuple[list[tuple], float]:
    """Every line as (quantity, name, code, value), and the order's total."""
    products = {
        p.id: p for p in db.query(Product).filter(
            Product.id.in_([i.product_id for i in order.items])).all()
    } if order.items else {}

    rows: list[tuple] = []
    total = 0.0
    for item in order.items:
        product = products.get(item.product_id)
        qty = item.quantity_ordered or 0
        value = (item.unit_cost or 0.0) * qty
        total += value
        rows.append((
            qty,
            order_send._named(product) if product else f"#{item.product_id}",
            ((product.stock_code or product.barcode or "") if product else ""),
            value,
        ))
    return rows, total


def _phone_for_whatsapp(raw: str) -> str:
    """A Zimbabwean number in the form wa.me wants.

    The same rule `SharePortalLink` applies to a patient's number: a local
    07… needs the country code, because wa.me silently fails on a national
    number and the counter is left looking at a dead link.
    """
    digits = "".join(c for c in (raw or "") if c.isdigit())
    if not digits:
        return ""
    if digits.startswith("263"):
        return digits
    if digits.startswith("0"):
        return "263" + digits[1:]
    return digits


def for_order(db: Session, order: PurchaseOrder, *,
              pharmacy_name: str = "") -> dict:
    """Three ready-to-paste messages, and who to paste them to."""
    supplier = (db.get(Supplier, order.supplier_id)
                if order.supplier_id else None)
    shop = pharmacy_name or "the pharmacy"
    rows, total = _lines(db, order)
    who = supplier.name if supplier else "the supplier"
    attn = (getattr(supplier, "contact_person", "") or "").strip()
    greeting = f"Good day {attn}" if attn else "Good day"

    # ---- email: the document the Send button would have sent --------------
    email_body = order_send.document(db, order, pharmacy_name=shop)

    # ---- whatsapp: no columns, one line per item --------------------------
    wa = [f"{greeting},", "",
          f"{shop} would like to place order {order.order_number}:", ""]
    for qty, name, code, _value in rows:
        wa.append(f"• {qty} × {name}" + (f" ({code})" if code else ""))
    wa += ["", f"{len(rows)} line(s), {total:,.2f} in total."]
    if order.notes:
        wa.append(f"Note: {order.notes}")
    wa += ["", "Please confirm you have these and when they can be "
               "delivered. Thank you."]
    whatsapp = "\n".join(wa)

    # ---- sms: short, and honest about being short ------------------------
    sms = (f"{shop}: order {order.order_number}, {len(rows)} line(s), "
           f"{total:,.2f}. Please confirm availability and a delivery date. "
           f"Full list on request.")

    terms = (getattr(supplier, "payment_terms", "") or "").strip()
    email_to = (getattr(supplier, "email", "") or "").strip()
    phone = (getattr(supplier, "phone", "") or "").strip()

    # WHY THE PHARMACY IS BEING ASKED TO COPY SOMETHING, said in words rather
    # than left for them to work out from a greyed-out button.
    if email_to:
        says = (f"{who} has an email address on file, so this order can be "
                f"sent from here. These are for when you would rather use "
                f"WhatsApp or ring them.")
    elif phone:
        says = (f"{who} has no email address on file, so the Send button "
                f"cannot reach them. Copy one of these instead.")
    else:
        says = (f"{who} has neither an email address nor a telephone number "
                f"on file, so nothing can be sent to them from here at all. "
                f"Copy a message and use whatever you normally use — and add "
                f"their details to the supplier so it can be sent next time.")

    return {
        "order_number": order.order_number,
        "supplier": who,
        "supplier_id": order.supplier_id,
        "email_to": email_to,
        "phone": phone,
        "whatsapp_to": _phone_for_whatsapp(phone),
        "terms": terms,
        "lines": len(rows),
        "total": round(total, 2),
        "says": says,
        "can_send_from_here": bool(email_to),
        "messages": {
            "email": {
                "label": "Email",
                "subject": f"Purchase order {order.order_number} — {shop}",
                "body": email_body,
            },
            "whatsapp": {"label": "WhatsApp", "subject": "",
                         "body": whatsapp},
            "sms": {"label": "SMS", "subject": "", "body": sms},
        },
    }
