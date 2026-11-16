"""What a shop bought is what reached that shop, and the group bought none of it.

WHY THIS GUARD EXISTS

"Purchases" on the dispensary performance screen read one table: goods
receipts. For a pharmacy where every delivery arrives from a wholesaler and
is booked in against a GRV, that is the whole answer. Care Xpress is not that
pharmacy. Stock from China lands at 52 Chinamano, is booked in there once,
and is then sent out to the other shops - so every branch but the hub showed
a purchases figure near nought beside a shelf that was visibly filling up,
and the hub showed the entire group's buying as its own.

Fungi asked for two more things to be counted, and each one is a different
kind of trap:

  AN INTER-BRANCH TRANSFER IS A PURCHASE AT A SHOP AND NOT AT THE GROUP.
  The shop that receives it has acquired stock it did not have, which is
  exactly what the figure is for. The GROUP has bought nothing - it moved its
  own stock from one shelf to another - so adding transfers into the
  pharmacy-wide figure reports the pharmacy spending money it never spent,
  and does it twice: once when the hub received the goods from the supplier
  and again when it sent them on.

  AN INVOICE IS COUNTED ONLY WHERE NO RECEIPT ALREADY COUNTED IT.
  A supplier invoice usually has a GRV pointing at it, and that GRV is
  already in the figure. Counting the invoice as well doubles every ordinary
  delivery in the shop - a fault that looks like a good month.

Both of those are off-by-a-whole-delivery mistakes that produce a perfectly
plausible number, which is why they are worth a guard rather than a comment:
nothing crashes, nothing logs, and the only symptom is a figure somebody acts
on.

Also checked, because the rest of the change rests on them: the transfer is
valued at cost and dated by when it ARRIVED, not when it was sent; and each
of the three sources survives as its own figure as well as inside the total,
because a shop supplied by the hub and a shop buying direct have the same
purchases figure and nothing else in common.

Run it from the repository root:

    python -E qa/a-purchase-is-counted-where-it-happened.py
    python -E qa/a-purchase-is-counted-where-it-happened.py --plant
"""

from __future__ import annotations

import io
import os
import pathlib
import subprocess
import sys
from datetime import date, datetime, timedelta

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent

# A scratch database, set BEFORE the app is imported, so this can never reach
# a real one - see `a-guard-gets-its-own-database`.
SCRATCH = pathlib.Path(os.environ.get("SCRATCH", ".")) / "purchases-guard.sqlite"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///%s" % SCRATCH.as_posix()

sys.path.insert(0, str(ROOT / "backend"))

from app.database import Base, engine, SessionLocal          # noqa: E402
from app import branch_scope, models, tenancy                # noqa: E402
from app.services import dispensary_performance as perf      # noqa: E402

PERF = str(ROOT / "backend" / "app" / "services" / "dispensary_performance.py")

WHEN = date.today() - timedelta(days=2)
AT = datetime(WHEN.year, WHEN.month, WHEN.day, 10, 0, 0)


def session():
    """Shaped like the session a request gets, tenant stamp and all."""
    db = SessionLocal()
    tenancy.stamp(db)
    branch_scope.stamp(db)
    return db


def build() -> tuple[int, int, int]:
    """A hub, a shop, and one of each kind of arrival."""
    Base.metadata.create_all(engine)
    with tenancy.unscoped(), branch_scope.every_branch():
        db = session()
        group = models.Pharmacy(name="Care Xpress")
        db.add(group)
        db.commit()

        hub = models.Branch(name="Chinamano", code="CHN", pharmacy_id=group.id)
        shop = models.Branch(name="Lobengula", code="LOB", pharmacy_id=group.id)
        db.add_all([hub, shop])
        supplier = models.Supplier(name="Wholesaler", pharmacy_id=group.id)
        db.add(supplier)
        db.commit()

        # Cost 10 a pack, so 30 packs moved is 300 of stock.
        product = models.Product(name="Stopayne", cost_price=10.0,
                                 pharmacy_id=group.id)
        db.add(product)
        db.commit()

        # 1. The hub books a delivery in from the wholesaler: 1,000.
        db.add(models.GoodsReceipt(
            grv_number="GRV001", supplier_id=supplier.id, branch_id=hub.id,
            goods_total=1000.0, received_at=AT, created_at=AT,
            pharmacy_id=group.id))

        # 2. An invoice WITH a receipt pointing at it. Already counted by the
        #    GRV above; counting it again doubles an ordinary delivery.
        billed = models.SupplierInvoice(
            invoice_number="INV900", supplier_id=supplier.id,
            invoice_date=WHEN, total=1000.0, pharmacy_id=group.id)
        db.add(billed)
        db.commit()
        db.add(models.GoodsReceipt(
            grv_number="GRV002", supplier_id=supplier.id, branch_id=hub.id,
            invoice_id=billed.id, goods_total=0.0,
            received_at=AT, created_at=AT, pharmacy_id=group.id))

        # 3. An invoice with NO receipt behind it, on an order placed by the
        #    shop: 250. Straight onto the shelf, as a wholesaler's van does.
        order = models.PurchaseOrder(
            order_number="PO001", branch_id=shop.id, supplier_id=supplier.id,
            pharmacy_id=group.id)
        db.add(order)
        db.commit()
        db.add(models.SupplierInvoice(
            invoice_number="INV901", supplier_id=supplier.id,
            order_id=order.id, invoice_date=WHEN, total=250.0,
            pharmacy_id=group.id))

        # 4. And the hub sends 30 packs on to the shop. Received, so it has
        #    arrived; 300 of stock at cost.
        db.add(models.BranchTransfer(
            reference="IBT001", from_branch_id=hub.id, to_branch_id=shop.id,
            product_id=product.id, quantity=30, quantity_received=30,
            status="received", despatched_at=AT, received_at=AT,
            pharmacy_id=group.id))
        db.commit()
        ids = (group.id, hub.id, shop.id)
        db.close()
    return ids


def rows(group_id: int, branch_id=None) -> dict:
    token = tenancy.set_current_pharmacy(group_id)
    try:
        with branch_scope.every_branch():
            db = session()
            try:
                return perf._purchases_by_day(db, WHEN, WHEN, branch_id)
            finally:
                db.close()
    finally:
        tenancy.reset_current_pharmacy(token)


def near(a, b) -> bool:
    return abs(float(a or 0) - float(b)) < 0.005


def faults() -> list[str]:
    said: list[str] = []
    group_id, hub_id, shop_id = build()
    iso = WHEN.isoformat()

    whole = rows(group_id).get(iso, {})
    hub = rows(group_id, hub_id).get(iso, {})
    shop = rows(group_id, shop_id).get(iso, {})

    # ---- the group bought a thousand and two hundred and fifty ----------
    #
    # 1,000 on the GRV, 250 on the invoice nobody receipted. The transfer is
    # not in it and the already-receipted invoice is not in it.
    if not near(whole.get("purchases"), 1250.0):
        said.append(
            "The group's purchases for the day came to %s against the "
            "1250.00 it actually spent (1,000 booked in, 250 invoiced with "
            "no receipt behind it)." % whole.get("purchases"))
    if whole.get("ibt_in_value"):
        said.append(
            "An inter-branch transfer is counted in the PHARMACY-WIDE "
            "purchases figure. Nothing is bought when the group moves its "
            "own stock between its own shelves, so this reports money the "
            "pharmacy never spent - on top of the delivery it already "
            "counted when the hub received it.")
    if not near(whole.get("invoiced"), 250.0):
        said.append(
            "Invoices came to %s against the 250.00 that had no receipt "
            "behind them. An invoice a GRV already points at is counted "
            "twice, which doubles every ordinary delivery in the shop."
            % whole.get("invoiced"))

    # ---- the hub bought the delivery, and only the delivery -------------
    if not near(hub.get("goods_received"), 1000.0):
        said.append(
            "The hub's goods received came to %s against 1000.00."
            % hub.get("goods_received"))
    if hub.get("ibt_in_value"):
        said.append(
            "The SENDING branch is credited with an incoming transfer. "
            "Stock that left is not stock that arrived.")
    if hub.get("invoiced"):
        said.append(
            "An invoice on another shop's order is counted at the hub. An "
            "invoice carries no branch of its own; the order it bills for "
            "does.")

    # ---- and the shop bought what reached it ----------------------------
    #
    # This is the whole point. Before the change the shop showed nought.
    if not near(shop.get("ibt_in_value"), 300.0):
        said.append(
            "The receiving shop's transfers in came to %s against the 300.00 "
            "of stock that arrived (30 packs at a cost of 10). A branch "
            "supplied by the hub reads as a branch that bought nothing, "
            "beside a shelf that is visibly filling up."
            % shop.get("ibt_in_value"))
    if shop.get("ibts_in") != 1:
        said.append(
            "The receiving shop is not told HOW MANY transfers made up its "
            "figure, so a shop supplied by the hub cannot be told apart "
            "from a shop buying direct.")
    if not near(shop.get("purchases"), 550.0):
        said.append(
            "The shop's purchases came to %s against 550.00 - 300 from the "
            "hub and 250 on its own invoice." % shop.get("purchases"))
    if not near(shop.get("invoiced"), 250.0):
        said.append(
            "The shop's own order's invoice is not counted at the shop.")

    # ---- each source survives as its own figure -------------------------
    blank = perf._blank_day(iso)
    for field in ("goods_received", "ibt_in_value", "ibts_in", "invoiced",
                  "invoices"):
        if field not in blank:
            said.append(
                "A day with nothing in it has no `%s`, so a quiet day and a "
                "day the hub supplied are the same shape to nobody and the "
                "screen cannot draw the second." % field)
    total = perf._total([blank, dict(blank, ibt_in_value=300.0, ibts_in=1)])
    if not near(total.get("ibt_in_value"), 300.0):
        said.append(
            "A period's total drops what arrived from other shops, so the "
            "split only exists day by day.")

    # ---- dated by arrival, valued at cost -------------------------------
    source = io.open(PERF, encoding="utf-8", newline="").read()
    body = source[source.find("def _purchases_by_day"):
                  source.find("def _transfers_by_day")]
    if "func.date(BranchTransfer.received_at)" not in body:
        said.append(
            "Stock from another shop is counted on the day it was "
            "DESPATCHED. A van that leaves on the 31st and arrives on the "
            "1st puts the purchase in the wrong month at both shops.")
    if "BranchTransfer.received_at.isnot(None)" not in body:
        said.append(
            "A transfer still on the road is counted as having arrived, so "
            "a shop's purchases include stock it has not seen.")
    if "Product.cost_price" not in body:
        said.append(
            "A transfer is no longer valued at cost. No branch invoices "
            "another, so there is no other figure it could honestly carry.")

    return said


def report(said: list[str]) -> int:
    if not said:
        print("ok  a purchase is counted where it happened")
        return 0
    for one in said:
        print(" -", one)
    return 1


def plant() -> int:
    """Each fault put back, in a fresh process.

    `dispensary_performance` is imported at the top of this file, so
    rewriting it here would test the copy already in memory - see
    `a-plant-needs-a-fresh-process`.
    """
    ok = True

    def planted(old: str, new: str, word: str, what: str,
                also: tuple = ()) -> bool:
        body = io.open(PERF, encoding="utf-8", newline="").read()
        nl = "\r\n" if "\r\n" in body else "\n"
        pairs = [(old, new)] + ([also] if also else [])
        pairs = [(a.replace("\n", nl), b.replace("\n", nl)) for a, b in pairs]
        if any(a not in body for a, _ in pairs):
            print("%-46s COULD NOT PLANT" % what)
            return False
        broken = body
        for a, b in pairs:
            broken = broken.replace(a, b, 1)
        io.open(PERF, "w", encoding="utf-8", newline="").write(broken)
        try:
            run = subprocess.run([sys.executable, "-E", os.path.abspath(__file__)],
                                 capture_output=True, text=True, cwd=str(ROOT))
            caught = word in (run.stdout + run.stderr)
        finally:
            io.open(PERF, "w", encoding="utf-8", newline="").write(body)
        print("%-46s %s" % (what, "seen" if caught else "MISSED"))
        return caught

    # The group buying its own stock from itself. The branch test and the
    # branch filter go together - lifting one without the other is a crash
    # rather than a wrong figure, and a crash is not the fault being tested.
    ok = planted(
        "    if branch_id:\n"
        "        when = func.date(BranchTransfer.received_at)",
        "    if True:\n"
        "        when = func.date(BranchTransfer.received_at)",
        "PHARMACY-WIDE",
        "a transfer counted at group level",
        also=("                 .filter(BranchTransfer.to_branch_id == int(branch_id))",
              "                 .filter(BranchTransfer.to_branch_id == int(branch_id)\n"
              "                         if branch_id\n"
              "                         else BranchTransfer.to_branch_id.isnot(None))")) and ok

    # Every ordinary delivery, counted twice.
    ok = planted(
        "                .filter(~SupplierInvoice.id.in_(db.query(billed.c.id))))",
        "                )",
        "doubles every ordinary delivery",
        "an invoice counted beside its own GRV") and ok

    # The shop supplied by the hub, back to nought.
    ok = planted(
        '            row["ibt_in_value"] = round(float(value or 0), 2)',
        '            row["ibt_in_value"] = 0.0',
        "reads as a branch that bought nothing",
        "a hub-supplied shop showing nothing") and ok

    # Counted when it left rather than when it arrived.
    ok = planted(
        "        when = func.date(BranchTransfer.received_at)",
        "        when = func.date(BranchTransfer.despatched_at)",
        "wrong month at both shops",
        "a transfer dated by despatch") and ok

    # And stock still on the road, counted as arrived.
    ok = planted(
        "                 .filter(BranchTransfer.received_at.isnot(None))",
        "                 .filter(BranchTransfer.id.isnot(None))",
        "stock it has not seen",
        "a transfer in transit counted as in") and ok

    # The three sources collapsed back into one number.
    ok = planted(
        '        row["purchases"] = round(row["goods_received"] + row["ibt_in_value"]',
        '        row["goods_received"] = 0.0\n'
        '        row["purchases"] = round(row["goods_received"] + row["ibt_in_value"]',
        "against 1000.00",
        "a source that stops being its own figure") and ok

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
