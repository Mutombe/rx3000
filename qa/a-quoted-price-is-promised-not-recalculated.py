"""A quotation holds the prices it was written with, whatever the shelf does.

WHAT A QUOTATION IS, AND WHY IT IS THE ONLY THING THIS GUARD CARES ABOUT.

It is a PROMISE. These medicines, these quantities, at these prices, until
this date. A clinic takes it to its board, the board meets a fortnight later,
and somebody rings to accept. In those two weeks the pharmacy will have
repriced half its shelf - that is ordinary trade here, and `price_rules` does
it without anybody pressing anything.

So the one property that must hold is that the quotation does not move. If
any figure on it is worked out at the moment it is read rather than stored at
the moment it was written, then:

  - the PDF reprinted on acceptance disagrees with the one the customer is
    holding, and the pharmacy is arguing about a document it cannot reproduce;
  - a price somebody deliberately typed over the shelf price - the whole
    point of quoting - quietly reverts the moment nobody is looking;
  - and nothing announces any of it. The document still renders, the totals
    still add up, and the only way to notice is for the customer to compare
    two copies.

The one they had was the entire quotation pasted into Word as a single PNG.
That could not be edited or totalled, but it had this property absolutely: a
picture does not change. Replacing it with something live is only an
improvement if the figures are as fixed as the picture was.

THE SECOND PROPERTY: ONE ARITHMETIC. A quotation leaves here three ways - the
builder's screen, a PDF, and a Word file. `quotation.facts` settles every
figure and both renderers name facts. A renderer that adds up the lines
itself is a second opinion about the total, and the first time the two
disagree the pharmacy has sent a document nobody can defend.

WHAT THIS GUARD DOES NOT DO. It does not recompute a total and compare -
`a-guard-on-a-proxy-is-not-a-guard`. Every figure below comes out of
`quotation.add_line`, `quotation.reprice`, `quotation.facts` and the two
renderers, and the shelf price is moved by writing to `Product.unit_price`
the way a repricing would.

It runs against the LOCAL snapshot and rolls back, so it never writes.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

#: The shelf price when the quotation is written.
SHELF_THEN = 10.00
#: What she quotes instead - a deliberate discount, which is the reason a
#: quotation exists at all.
QUOTED = 7.50
#: What the shelf does afterwards. Up, because a price that rose is the case
#: where re-reading the catalogue costs the pharmacy nothing and the CUSTOMER
#: everything, so it is the one nobody would report.
SHELF_LATER = 18.00
QTY = 40


def faults() -> list[str]:
    import app.tenancy as tenancy
    from app.database import SessionLocal
    from app.models import Product, User
    from app.services import quotation as quotes
    from app.services import quotation_doc

    bad: list[str] = []

    # The tenant has to be picked before anything scoped is read.
    # UNSCOPED ONLY TO CHOOSE THE TENANT, then everything below runs inside
    # it. A scoped query with no pharmacy in force filters to nothing, which
    # reads exactly like an empty database.
    scratch = SessionLocal()
    with tenancy.unscoped():
        here = scratch.query(Product.pharmacy_id).filter(
            Product.pharmacy_id.isnot(None)).first()
    scratch.close()
    if here is None:
        return ["no pharmacy on the local snapshot to quote for"]
    tenancy.set_current_pharmacy(here[0])

    db = SessionLocal()
    tenancy.stamp(db)
    try:
        product = (db.query(Product)
                   .filter(Product.pharmacy_id == here[0]).first())
        user = db.query(User).filter(User.pharmacy_id == here[0]).first()
        if product is None:
            return ["no product on the local snapshot to quote"]

        product.unit_price = SHELF_THEN
        db.flush()

        row = quotes.start(db, user=user, customer_name="A Clinic",
                           currency_code="USD", also_currency="ZWG",
                           also_rate=35.0)
        line = quotes.add_line(db, row, product_id=product.id,
                               quantity=QTY, unit_price=QUOTED)
        db.flush()

        # ---- the override was taken, and recorded as an override ----
        if abs((line.unit_price or 0) - QUOTED) > 0.005:
            bad.append(
                f"a price typed over the shelf price was not kept: quoted "
                f"{QUOTED:.2f}, the line holds {line.unit_price}")
        if line.was_priced_at is None:
            bad.append(
                "a line priced away from the catalogue does not record what "
                "the shelf price was, so the quotation cannot say it was a "
                "negotiated figure")
        if abs((line.line_total or 0) - QUOTED * QTY) > 0.005:
            bad.append(
                f"the line total is not its quantity times its price: "
                f"{line.line_total} against {QUOTED * QTY:.2f}")

        before = quotes.facts(db, row)
        want = round(QUOTED * QTY, 2)
        if abs(before["total"] - want) > 0.005:
            bad.append(f"the quotation totals {before['total']}, not {want}")

        # ---- NOW THE SHELF MOVES, which is the whole guard ----
        product.unit_price = SHELF_LATER
        db.flush()
        db.expire_all()

        after = quotes.facts(db, row)
        if abs(after["total"] - want) > 0.005:
            bad.append(
                f"REPRICING THE SHELF MOVED A QUOTATION THAT WAS ALREADY "
                f"WRITTEN: it totalled {want:.2f} and now totals "
                f"{after['total']}. The customer is holding the first figure")
        shown = [l for l in after["lines"] if not l["is_heading"]]
        if shown and abs((shown[0]["unit_price"] or 0) - QUOTED) > 0.005:
            bad.append(
                f"the quoted unit price followed the catalogue: quoted "
                f"{QUOTED:.2f}, now shows {shown[0]['unit_price']}")

        # ---- a heading sells nothing ----
        # A QUANTITY AND A PRICE ARE SENT WITH IT, and must come to nothing.
        #
        # The screen's "add as a heading" button sends whatever is in the
        # quantity box, because that box is shared with the line above it.
        # A heading built from a call carrying 99 at 5.00 and silently
        # keeping them is a row that sells 495.00 of nothing - and a heading
        # added with no figures at all cannot show that, which is how this
        # check passed over a plant that removed the guard entirely.
        head = quotes.add_line(db, row, description="IV Solutions",
                               is_heading=True, quantity=99, unit_price=5.00)
        db.flush()
        if (head.line_total or 0) != 0 or (head.unit_price or 0) != 0:
            bad.append(
                f"a heading row carries money: {head.unit_price} x "
                f"{head.quantity} = {head.line_total}. A heading is not a "
                f"line with a missing price")
        # A LINE JUST ADDED IS ON THE QUOTATION, which sounds like nothing
        # and was the bug this guard found. `db.add` writes the row and
        # leaves the parent's loaded collection alone, so a caller that had
        # already read the quotation went on seeing it without the new line -
        # and the Word file printed one line where there were two. The router
        # hid it by re-querying every request.
        with_head = quotes.facts(db, row)
        if not any(l["is_heading"] for l in with_head["lines"]):
            bad.append(
                "a line added to a quotation is not on the quotation the "
                "next thing to read it sees, so a document printed in the "
                "same breath is short of a line")
        if abs(with_head["total"] - want) > 0.005:
            bad.append(
                f"adding a heading changed the total from {want:.2f} to "
                f"{with_head['total']}")
        if with_head["count"] != 1:
            bad.append(
                f"a heading is counted as something being sold: "
                f"{with_head['count']} line(s) for one product and one "
                f"heading")

        # ---- changing a quantity keeps the total with it ----
        quotes.reprice(line, quantity=QTY * 2)
        db.flush()
        doubled = quotes.facts(db, row)
        if abs(doubled["total"] - want * 2) > 0.005:
            bad.append(
                f"doubling a quantity did not double the total: "
                f"{doubled['total']} against {want * 2:.2f}")

        # ---- the second currency is off the stored rate ----
        if doubled["also_total"] is None:
            bad.append("a quotation with a second currency shows no second "
                       "total")
        elif abs(doubled["also_total"] - round(doubled["total"] * 35.0, 2)) > 0.01:
            bad.append(
                f"the second currency is not the total at the quotation's "
                f"own rate: {doubled['also_total']} against "
                f"{doubled['total'] * 35.0:.2f}")

        # ---- ONE ARITHMETIC: both documents carry the settled total ----
        #
        # A SECOND PRICED LINE, so that no single line equals the sum. With
        # one line the grand total and that line's total are the same string,
        # and a renderer that worked the total out for itself and got it
        # wrong still left the right number on the page - which is exactly
        # what happened: the plant that made the Word file total the lines
        # itself walked straight past this check.
        quotes.add_line(db, row, description="Sodium Chloride 0.9%",
                        pack="1L", quantity=10, unit_price=4.25)
        db.flush()
        settled = quotes.facts(db, row)
        apart = {f"{l['line_total']:,.2f}" for l in settled["lines"]
                 if l["line_total"]}
        money = f"{settled['total']:,.2f}"
        if money in apart:
            bad.append(
                f"the guard cannot tell a wrong total from a right one: the "
                f"grand total {money} is also a line total")

        doubled = settled
        pdf = quotation_doc.as_pdf(doubled)
        if not pdf.startswith(b"%PDF-"):
            bad.append("the PDF is not a PDF")
        try:
            docx = quotation_doc.as_docx(doubled)
        except quotation_doc.WordUnavailable as why:
            docx = b""
            bad.append(f"Word is unavailable on a machine that has it: {why}")
        if docx:
            if not docx.startswith(b"PK"):
                bad.append("the Word file is not a Word file")
            else:
                import re
                import zipfile
                with zipfile.ZipFile(__import__("io").BytesIO(docx)) as z:
                    xml = z.read("word/document.xml").decode("utf-8", "replace")
                words = " ".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", xml))
                if money not in words:
                    bad.append(
                        f"the Word file does not carry the quotation's own "
                        f"total ({money}), so it worked one out for itself")
                if "IV SOLUTIONS" not in words.upper():
                    bad.append("the Word file dropped the heading row")

        # ---- nothing is said as a dash ----
        row.valid_until = None
        db.flush()
        silent = quotes.facts(db, row)
        said = silent["holds_until_said"]
        if not said or said.strip() in ("-", "—", "", "None"):
            bad.append(
                f"a quotation with no expiry says {said!r} rather than saying "
                f"in words that no date was set")
    finally:
        db.rollback()
        db.close()

    return bad


PLANTS = {
    "the quoted price re-read from the catalogue": (
        "backend/app/services/quotation.py",
        '            "unit_price": (None if item.is_heading\n'
        '                           else round(float(item.unit_price or 0), 2)),',
        '            "unit_price": (None if item.is_heading\n'
        '                           else round(float(item.product.unit_price\n'
        '                                            if item.product_id else\n'
        '                                            item.unit_price or 0), 2)),',
    ),
    "the line total re-read from the catalogue": (
        "backend/app/services/quotation.py",
        '            "line_total": (None if item.is_heading\n'
        '                           else round(float(item.line_total or 0), 2)),',
        '            "line_total": (None if item.is_heading\n'
        '                           else round(float((item.quantity or 0)\n'
        '                                            * _shelf(item)), 2)),',
    ),
    "a typed price ignored in favour of the shelf": (
        "backend/app/services/quotation.py",
        "    price = shelf if unit_price is None else float(unit_price)",
        "    price = shelf",
    ),
    "an override that is never recorded as one": (
        "backend/app/services/quotation.py",
        "        was_priced_at=(round(shelf, 2)",
        "        was_priced_at=(None if True else round(shelf, 2)",
    ),
    "a quantity changed without its total": (
        "backend/app/services/quotation.py",
        "    if quantity is not None:\n        item.quantity = float(quantity)",
        "    if quantity is not None:\n        item.quantity = float(quantity)\n        return",
    ),
    "a heading given a price": (
        "backend/app/services/quotation.py",
        "        quantity=0.0 if is_heading else float(quantity or 0),\n"
        "        unit_price=0.0 if is_heading else round(price, 4),",
        "        quantity=float(quantity or 0),\n"
        "        unit_price=round(price, 4),",
    ),
    "a heading counted as something sold": (
        "backend/app/services/quotation.py",
        '        "count": sum(1 for l in lines if not l["is_heading"]),',
        '        "count": len(lines),',
    ),
    "the second currency off a rate looked up now": (
        "backend/app/services/quotation.py",
        '        "also_total": (round(total * rate, 2) if rate > 0 else None),',
        '        "also_total": (round(total * 1.0, 2) if rate > 0 else None),',
    ),
    "the Word file totalling the lines itself": (
        "backend/app/services/quotation_doc.py",
        '    last[3].text = _money(f["total"], cur)',
        '    last[3].text = _money(sum((l["line_total"] or 0) * 0.9\n'
        '                              for l in f["lines"]), cur)',
    ),
    "a missing expiry printed as a dash": (
        "backend/app/services/quotation.py",
        '                             else "no expiry date was set on this quotation"),',
        '                             else "-"),',
    ),
}


def report(bad: list[str]) -> int:
    if bad:
        print("FAIL a quotation moved after it was written")
        for line in bad:
            print(f"  - {line}")
        return 1
    print(f"ok   {QTY} at {QUOTED:.2f} quoted off a {SHELF_THEN:.2f} shelf "
          f"stays {QTY * QUOTED:.2f} after the shelf goes to "
          f"{SHELF_LATER:.2f}; the override is recorded, a heading carries no "
          f"money and is not counted, the second currency is the quotation's "
          f"own rate, both documents carry the one total, and no expiry is "
          f"said in words")
    return 0


def plant() -> int:
    missed = []
    for name, (rel, old, new) in PLANTS.items():
        path = ROOT / rel
        original = path.read_bytes()
        text = original.decode("utf-8")
        if "\r\n" in text:
            # THIS REPO IS CRLF. An anchor written with \n matches nothing,
            # and the guard reports STALE while the product is untouched.
            old = old.replace("\n", "\r\n")
            new = new.replace("\n", "\r\n")
        if text.count(old) != 1:
            print(f"  STALE  {name}: anchor appears {text.count(old)} times")
            missed.append(name)
            continue
        path.write_bytes(text.replace(old, new, 1).encode("utf-8"))
        try:
            # A FRESH PROCESS, AND NO BYTECODE. This process has already
            # imported the module being planted, so re-running `faults()`
            # here would test the copy in memory; and a .pyc written from
            # planted source outlives the restore and fails the next honest
            # run.
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            done = subprocess.run([sys.executable, "-E", __file__],
                                  capture_output=True, text=True,
                                  env=env, cwd=str(ROOT))
            if done.returncode == 0:
                print(f"  MISSED {name}")
                missed.append(name)
            else:
                print(f"  caught {name}")
        finally:
            path.write_bytes(original)
    print(f"{len(PLANTS) - len(missed)}/{len(PLANTS)} plants caught")
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
