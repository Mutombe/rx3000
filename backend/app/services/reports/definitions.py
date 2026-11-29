"""The report catalogue.

Each entry is a declaration. If one of these needs more than about forty lines,
that is a signal the engine is missing something the report should not have to
solve on its own.

This first batch is chosen to exercise every part of the engine — a date range,
a select, a branch filter, money and percent columns, footer totals, a
drill-down and a step-up, so that the reports added after it have a worked
example of every shape they might need.
"""
from datetime import date, datetime, timedelta

from sqlalchemy import case, func
from sqlalchemy.orm import Session

from ... import schedule_policy
from ...models import (
    Branch, BranchTransfer, Dispensing, Patient, Prescription, PrescriptionItem,
    PriceOverride, Product, Sale, SaleItem, SaleTender, StockBatch,
    StockMovement, Supplier, User,
)
from .engine import Column, Param, Report, days_ago, month_start, register, today


def _branch_options(db: Session):
    from ...models import Branch
    return [{"value": "", "label": "All branches"}] + [
        {"value": b.id, "label": b.name}
        for b in db.query(Branch).order_by(Branch.name).all()
    ]


#: How many ids to put in one `IN` clause.
#:
#: WHY THIS EXISTS
#:
#: A report gathers its rows, collects the ids off them, and fetches the names
#: in one query — which is right, and is what stops a report doing a thousand
#: single-row lookups. But `IN (?, ?, ?, ...)` spends one bind variable per id
#: and a database will only take so many: this SQLite build stops at 32,766,
#: and PostgreSQL at 65,535 because the wire protocol counts parameters in a
#: sixteen-bit integer.
#:
#: A page of a hundred rows never comes close, so this could not fail on
#: screen. An export does not page — a spreadsheet of one page is not an
#: export — so it gathers every row, and the invoice lookup over a full year
#: sent fifty thousand ids and was refused outright. The screen worked and the
#: export it offered did not, which is the worse arrangement of the two.
#:
#: Five hundred is well inside every engine's limit and still one query per
#: five hundred rows.
ID_CHUNK = 500


def _fetch(db: Session, model, column, ids):
    """Every row of `model` whose `column` is in `ids`, in safe batches.

    Stands in for `db.query(M).filter(M.id.in_(ids)).all()` wherever the id
    count grows with the data, because the limit does not grow with it.
    """
    wanted = [i for i in set(ids) if i is not None]
    if not wanted:
        return []
    found = []
    for at in range(0, len(wanted), ID_CHUNK):
        found.extend(db.query(model)
                     .filter(column.in_(wanted[at:at + ID_CHUNK])).all())
    return found


DATE_FROM = Param("date_from", "From", "date", default=month_start)
DATE_TO = Param("date_to", "To", "date", default=today)
BRANCH = Param("branch_id", "Branch", "select", options=_branch_options)


# One rule for "how much of this actually sold", shared with the product
# page, which had the same bug and would otherwise have needed its own copy.
from ..sold import last_sold_at, units_sold_since  # noqa: E402
# cost_price and unit_price are PER PACK and the quantities below are in
# UNITS. Stated once in services/valuation rather than in ten places.
from .. import stock_reasons, supply_facts, valuation  # noqa: E402


def line_cost():
    """What a sold line cost us, as one rule used by every margin report.

    Two sources, and neither is right on its own. `SaleItem.unit_cost` is the
    cost captured when the sale happened, which is the correct figure for a
    historical period, but it is absent on 39% of the lines in this database,
    because it was added after trading began. `Product.cost_price` is always
    present but is *today's* cost, which silently restates last year's margin
    every time a supplier raises a price.

    So: the captured cost where there is one, today's cost where there is not.
    Stated once here because two reports using two different rules disagreed
    about the same period's gross profit by more than two hundred thousand, and
    both looked authoritative.
    """
    return func.coalesce(func.nullif(SaleItem.unit_cost, 0), Product.cost_price, 0)


def _sales_in(db: Session, p: dict):
    query = db.query(Sale).filter(
        func.date(Sale.created_at) >= p["date_from"],
        func.date(Sale.created_at) <= p["date_to"],
    )
    if p.get("branch_id"):
        query = query.filter(Sale.branch_id == int(p["branch_id"]))
    return query


# --------------------------------------------------------------- till / POS

register(Report(
    key="sales_by_hour",
    title="Sales by hour",
    module="Till",
    purpose="Which hours actually take money, so staffing matches trade rather "
            "than habit.",
    params=[DATE_FROM, DATE_TO, BRANCH],
    columns=[
        Column("hour", "Hour", "text"),
        Column("transactions", "Transactions", "number", total=True),
        Column("units", "Items", "number", total=True),
        Column("amount", "Takings", "money", total=True),
        Column("average", "Average sale", "money"),
    ],
    rows=lambda db, p: _sales_by_hour(db, p),
))


def _sales_by_hour(db: Session, p: dict):
    # Two aggregate queries rather than a walk over every sale and its items.
    base = (
        db.query(Sale)
        .filter(func.date(Sale.created_at) >= p["date_from"])
        .filter(func.date(Sale.created_at) <= p["date_to"])
        .filter(Sale.status != "void")
    )
    if p.get("branch_id"):
        base = base.filter(Sale.branch_id == int(p["branch_id"]))

    buckets = {}
    for sale_id, created, total in base.with_entities(
            Sale.id, Sale.created_at, Sale.total).all():
        hour = created.hour
        row = buckets.setdefault(hour, {
            "hour": "%02d:00" % hour, "transactions": 0, "units": 0, "amount": 0.0,
        })
        row["transactions"] += 1
        row["amount"] = round(row["amount"] + float(total or 0), 2)

    units_q = (
        db.query(func.sum(SaleItem.quantity), Sale.created_at)
        .join(Sale, Sale.id == SaleItem.sale_id)
        .filter(func.date(Sale.created_at) >= p["date_from"])
        .filter(func.date(Sale.created_at) <= p["date_to"])
        .filter(Sale.status != "void")
    )
    if p.get("branch_id"):
        units_q = units_q.filter(Sale.branch_id == int(p["branch_id"]))
    for quantity, created in units_q.group_by(Sale.created_at).all():
        row = buckets.get(created.hour)
        if row:
            row["units"] += int(quantity or 0)

    rows = []
    for row in buckets.values():
        # An hour the shop was shut is not a finding, it is noise.
        if not row["transactions"]:
            continue
        row["average"] = round(row["amount"] / row["transactions"], 2)
        rows.append(row)
    rows.sort(key=lambda r: r["hour"])
    return rows


register(Report(
    key="department_sales",
    title="Department sales",
    module="Till",
    purpose="What each category contributes, and at what margin.",
    params=[DATE_FROM, DATE_TO, BRANCH],
    columns=[
        Column("department", "Department", "text"),
        Column("units", "Units", "number", total=True),
        Column("amount", "Sales", "money", total=True),
        Column("cost", "Cost", "money", total=True),
        Column("profit", "Gross profit", "money", total=True),
        Column("margin", "Margin", "percent"),
    ],
    rows=lambda db, p: _department_sales(db, p),
))


def _department_sales(db: Session, p: dict):
    # Aggregated in the database rather than by walking every sale in Python.
    # The Python version issued one query per sale to reach its items, which on
    # a few thousand sales was slow enough that the browser gave up on the
    # request before it answered — a report nobody can wait for is a report
    # nobody has.
    # WHAT A DEPARTMENT TOOK HAS TO ADD UP TO WHAT THE TILL TOOK.
    #
    # This summed the lines — quantity times the price captured on each — and
    # so reported 473,030 for a year in which the till banked 454,453. Every
    # other sales report agrees with the till; this one was out by four per
    # cent, and a department total that cannot be reconciled with the takings
    # is a number nobody can use.
    #
    # The cause is in the data rather than the arithmetic: about one sale in a
    # hundred has lines that do not sum to its own total, by ratios as absurd
    # as sixty-six to one, across 2025 and 2026 alike. Which of the two is
    # right is not this report's to decide — but `Sale.total` is what was
    # charged and banked, so that is the figure the departments must share
    # between them.
    #
    # So each line takes the fraction of its sale that its own value
    # represents, and that fraction of the sale's actual total. Where a sale's
    # lines come to nothing, the line falls back to its own value rather than
    # dividing by zero.
    line_sum = (
        db.query(SaleItem.sale_id.label("sale_id"),
                 func.sum(SaleItem.line_total).label("lines"))
        .group_by(SaleItem.sale_id).subquery()
    )
    share = case(
        (line_sum.c.lines > 0,
         SaleItem.line_total / line_sum.c.lines * Sale.total),
        else_=SaleItem.line_total,
    )
    query = (
        db.query(
            Product.category,
            func.sum(SaleItem.quantity),
            func.sum(share),
            func.sum(line_cost() * SaleItem.quantity),
        )
        .join(Sale, Sale.id == SaleItem.sale_id)
        .join(Product, Product.id == SaleItem.product_id)
        .join(line_sum, line_sum.c.sale_id == SaleItem.sale_id)
        .filter(func.date(Sale.created_at) >= p["date_from"])
        .filter(func.date(Sale.created_at) <= p["date_to"])
        .filter(Sale.status != "void")
    )
    if p.get("branch_id"):
        query = query.filter(Sale.branch_id == int(p["branch_id"]))

    rows = []
    for category, units, amount, cost in query.group_by(Product.category).all():
        amount = round(float(amount or 0), 2)
        cost = round(float(cost or 0), 2)
        rows.append({
            "department": (category or "uncategorised").replace("_", " "),
            "units": int(units or 0),
            "amount": amount,
            "cost": cost,
            "profit": round(amount - cost, 2),
            "margin": round((amount - cost) / amount * 100, 1) if amount else 0.0,
        })
    rows.sort(key=lambda r: -r["amount"])
    return rows


register(Report(
    key="cashier_performance",
    title="Cashier report",
    module="Till",
    purpose="Takings, transaction count and average basket by the person who "
            "served. Also where a variance pattern shows up.",
    params=[DATE_FROM, DATE_TO, BRANCH],
    # Who took how much is about a named person, so it sits behind the same
    # override the incumbent puts on it.
    step_up=True,
    columns=[
        Column("cashier", "Cashier", "text"),
        Column("transactions", "Transactions", "number", total=True),
        Column("amount", "Takings", "money", total=True),
        Column("average", "Average basket", "money"),
        Column("voids", "Voids", "number", total=True),
    ],
    rows=lambda db, p: _cashier_performance(db, p),
))


def _cashier_performance(db: Session, p: dict):
    groups: dict[int, dict] = {}
    for sale in _sales_in(db, p).all():
        # Who took the money, where that is recorded; who rang it up otherwise,
        # which is every sale from before the two were told apart.
        key = sale.settled_by_id or sale.cashier_id or 0
        row = groups.setdefault(key, {
            "cashier": "(not recorded)", "transactions": 0,
            "amount": 0.0, "voids": 0, "_id": key,
        })
        if (sale.status or "") == "void":
            row["voids"] += 1
            continue
        row["transactions"] += 1
        row["amount"] = round(row["amount"] + (sale.total or 0), 2)
    names = {
        u.id: (u.full_name or u.username)
        for u in db.query(User).filter(User.id.in_([k for k in groups if k])).all()
    }
    rows = []
    for key, row in groups.items():
        row["cashier"] = names.get(key, row["cashier"])
        row["average"] = round(row["amount"] / row["transactions"], 2) if row["transactions"] else 0.0
        row.pop("_id", None)
        rows.append(row)
    rows.sort(key=lambda r: -r["amount"])
    return rows


# ------------------------------------------------------------------- stock

register(Report(
    key="expiring_stock",
    title="Expiring stock",
    module="Stock",
    purpose="What will expire on the shelf, while there is still time to move "
            "it or return it.",
    params=[
        Param("days", "Expiring within (days)", "text", default="90"),
        BRANCH,
    ],
    columns=[
        Column("product", "Product", "text"),
        Column("batch", "Batch", "code"),
        Column("expiry", "Expires", "date"),
        Column("days_left", "Days left", "number"),
        Column("quantity", "On hand", "number", total=True),
        Column("value", "Value at cost", "money", total=True),
    ],
    rows=lambda db, p: _expiring(db, p),
    drill=lambda row: f"/products/{row.get('product_id')}",
))


def _expiring(db: Session, p: dict):
    try:
        days = max(1, int(p.get("days") or 90))
    except (TypeError, ValueError):
        days = 90
    horizon = date.today() + timedelta(days=days)
    query = (
        db.query(StockBatch)
        .filter(StockBatch.quantity_remaining > 0)
        .filter(StockBatch.expiry_date.isnot(None))
        .filter(StockBatch.expiry_date <= horizon)
    )
    if p.get("branch_id"):
        query = query.filter(StockBatch.branch_id == int(p["branch_id"]))
    rows = []
    for batch in query.order_by(StockBatch.expiry_date.asc()).all():
        product = db.query(Product).get(batch.product_id)
        cost = (product.cost_price if product else 0) or 0
        rows.append({
            "product_id": batch.product_id,
            "product": product.name if product else f"#{batch.product_id}",
            "batch": batch.batch_number,
            "expiry": batch.expiry_date.isoformat() if batch.expiry_date else "",
            "days_left": (batch.expiry_date - date.today()).days if batch.expiry_date else None,
            "quantity": batch.quantity_remaining,
            "value": round(cost * batch.quantity_remaining, 2),
        })
    return rows


register(Report(
    key="dead_stock",
    title="Dead stock",
    module="Stock",
    purpose="Money sitting on a shelf that has not moved. The most expensive "
            "thing in a pharmacy that nobody has a report for.",
    params=[
        Param("days", "No movement for (days)", "text", default="90"),
        BRANCH,
    ],
    columns=[
        Column("product", "Product", "text"),
        Column("category", "Department", "text"),
        Column("quantity", "On hand", "number", total=True),
        Column("value", "Value at cost", "money", total=True),
        Column("last_sold", "Last sold", "date"),
        Column("days_idle", "Days idle", "number"),
    ],
    rows=lambda db, p: _dead_stock(db, p),
    drill=lambda row: f"/products/{row.get('product_id')}",
))


def _dead_stock(db: Session, p: dict):
    try:
        days = max(1, int(p.get("days") or 90))
    except (TypeError, ValueError):
        days = 90
    cutoff = date.today() - timedelta(days=days)

    # When each line last sold, off sale lines rather than the stock ledger.
    #
    # This read movements of type "sale". An invoice import writes none, so on
    # a pharmacy that brought its history in, nothing had ever sold and every
    # single line with stock on it came back as dead: 1,731 products and 12.7
    # million at cost, on a catalogue most of which was selling that week. The
    # most expensive report in the product, confidently wrong in the direction
    # that makes somebody write off good stock.
    last_sale = last_sold_at(db)
    rows = []
    for product in db.query(Product).filter(Product.active, Product.quantity_on_hand > 0).all():
        when = last_sale.get(product.id)
        if when and when.date() > cutoff:
            continue
        rows.append({
            "product_id": product.id,
            "product": product.name,
            "category": (product.category or "").replace("_", " "),
            "quantity": product.quantity_on_hand,
            "value": valuation.at_cost(product),
            "last_sold": when.date().isoformat() if when else "",
            # Never sold is worse than sold long ago, so it sorts to the top
            # rather than being left blank and drifting to the bottom.
            "days_idle": (date.today() - when.date()).days if when else 9999,
        })
    rows.sort(key=lambda r: -r["value"])
    return rows


register(Report(
    key="stock_valuation",
    title="Stock valuation",
    module="Stock",
    purpose="What the shelves are worth, at cost and at retail, with the "
            "margin held in stock.",
    params=[BRANCH],
    columns=[
        Column("category", "Department", "text"),
        Column("lines", "Products", "number", total=True),
        Column("units", "Units", "number", total=True),
        Column("cost_value", "At cost", "money", total=True),
        Column("retail_value", "At retail", "money", total=True),
        Column("margin", "Margin", "percent"),
    ],
    rows=lambda db, p: _valuation(db, p),
))


def _valuation(db: Session, p: dict):
    groups: dict[str, dict] = {}
    for product in db.query(Product).filter(Product.active).all():
        quantity = product.quantity_on_hand or 0
        if quantity <= 0:
            continue
        key = (product.category or "uncategorised").replace("_", " ")
        row = groups.setdefault(key, {
            "category": key, "lines": 0, "units": 0,
            "cost_value": 0.0, "retail_value": 0.0,
        })
        row["lines"] += 1
        row["units"] += quantity
        row["cost_value"] = round(row["cost_value"] + valuation.at_cost(product, quantity), 2)
        row["retail_value"] = round(
            row["retail_value"] + valuation.at_retail(product, quantity), 2)
    rows = []
    for row in groups.values():
        retail = row["retail_value"]
        row["margin"] = round((retail - row["cost_value"]) / retail * 100, 1) if retail else 0.0
        rows.append(row)
    rows.sort(key=lambda r: -r["cost_value"])
    return rows


register(Report(
    key="reorder_suggestions",
    title="Reorder suggestions",
    module="Stock",
    purpose="What to order, how much, and from whom, everything at or below "
            "its reorder level.",
    params=[BRANCH],
    columns=[
        Column("product", "Product", "text"),
        Column("supplier", "Supplier", "text"),
        Column("on_hand", "On hand", "number", total=True),
        Column("reorder_level", "Reorder at", "number"),
        Column("suggested", "Order", "number", total=True),
        Column("cost", "Est. cost", "money", total=True),
    ],
    rows=lambda db, p: _reorder(db, p),
    drill=lambda row: f"/products/{row.get('product_id')}",
))


def _reorder(db: Session, p: dict):
    suppliers = {s.id: s.name for s in db.query(Supplier).all()}
    rows = []
    for product in (
        db.query(Product)
        .filter(Product.active)
        .filter(Product.quantity_on_hand <= Product.reorder_level)
        .all()
    ):
        quantity = product.reorder_quantity or 0
        rows.append({
            "product_id": product.id,
            "product": product.name,
            "supplier": suppliers.get(product.supplier_id, "(none set)"),
            "on_hand": product.quantity_on_hand,
            "reorder_level": product.reorder_level,
            "suggested": quantity,
            "cost": valuation.at_cost(product, quantity),
        })
    rows.sort(key=lambda r: (r["supplier"], r["product"]))
    return rows


# -------------------------------------------------------------- dispensary

register(Report(
    key="drug_usage",
    title="Drug usage",
    module="Dispensary",
    purpose="What is actually being dispensed, by volume and by value.",
    params=[DATE_FROM, DATE_TO],
    columns=[
        Column("product", "Product", "text"),
        Column("schedule", "Sch", "text"),
        Column("scripts", "Scripts", "number", total=True),
        Column("units", "Units", "number", total=True),
        Column("value", "Value", "money", total=True),
    ],
    rows=lambda db, p: _drug_usage(db, p),
))


def _drug_usage(db: Session, p: dict):
    # A dispensing does not carry a product. It hangs off a prescription item,
    # and the item is what names the drug, so the join is through the item, not
    # a convenient `.items` collection that does not exist.
    groups: dict[int, dict] = {}
    rows_q = (
        db.query(Dispensing, PrescriptionItem, Product)
        .join(PrescriptionItem, Dispensing.prescription_item_id == PrescriptionItem.id)
        .join(Product, PrescriptionItem.product_id == Product.id)
        .filter(func.date(Dispensing.dispensed_at) >= p["date_from"])
        .filter(func.date(Dispensing.dispensed_at) <= p["date_to"])
    )
    for dispensing, item, product in rows_q.all():
        entry = groups.setdefault(product.id, {
            "product": product.name,
            "schedule": (schedule_policy.code_for(product.schedule)
                         if product.schedule else "unscheduled"),
            "scripts": 0, "units": 0, "value": 0.0,
        })
        quantity = dispensing.quantity or 0
        entry["scripts"] += 1
        entry["units"] += quantity
        entry["value"] = round(entry["value"] + valuation.at_retail(product, quantity), 2)
    return sorted(groups.values(), key=lambda r: -r["value"])


register(Report(
    key="schedule_register",
    title=f"{schedule_policy.range_for(5, 6)} register",
    module="Dispensary",
    purpose="Every controlled item dispensed, with who dispensed it and to "
            "whom. This is the register an inspector asks for.",
    params=[DATE_FROM, DATE_TO],
    step_up=True,
    columns=[
        Column("date", "Date", "datetime"),
        Column("product", "Product", "text"),
        Column("schedule", "Sch", "text"),
        Column("quantity", "Qty", "number", total=True),
        Column("patient", "Patient", "text"),
        Column("dispenser", "Dispensed by", "text"),
        Column("reference", "Reference", "code"),
    ],
    rows=lambda db, p: _schedule_register(db, p),
))


def _schedule_register(db: Session, p: dict):
    from ...models import RegisterEntry

    entries = (
        db.query(RegisterEntry)
        .filter(func.date(RegisterEntry.created_at) >= p["date_from"])
        .filter(func.date(RegisterEntry.created_at) <= p["date_to"])
        .order_by(RegisterEntry.created_at.desc())
        .all()
    )
    if not entries:
        return []

    # Looked up in three queries rather than three per row. The previous version
    # fetched the product, patient and user individually for every entry, which
    # on six hundred entries is eighteen hundred round trips — slow enough that
    # the browser abandoned the request, and a report nobody can wait for is a
    # report nobody has.
    product_ids = {e.product_id for e in entries if e.product_id}
    patient_ids = {e.patient_id for e in entries if e.patient_id}
    user_ids = {e.user_id for e in entries if e.user_id}

    products = {
        pr.id: pr.name
        for pr in db.query(Product).filter(Product.id.in_(product_ids)).all()
    } if product_ids else {}
    patients = {
        pt.id: (pt.first_name + " " + pt.last_name).strip()
        for pt in db.query(Patient).filter(Patient.id.in_(patient_ids)).all()
    } if patient_ids else {}
    users = {
        u.id: (u.full_name or u.username)
        for u in db.query(User).filter(User.id.in_(user_ids)).all()
    } if user_ids else {}

    return [
        {
            "date": e.created_at.isoformat(sep=" ", timespec="minutes"),
            "product": products.get(e.product_id, "#" + str(e.product_id)),
            "schedule": schedule_policy.code_for(e.schedule),
            "quantity": abs(e.quantity_delta or 0),
            "patient": patients.get(e.patient_id) or "no patient on the entry",
            "dispenser": users.get(e.user_id) or "not recorded",
            "reference": e.reference or "",
        }
        for e in entries
    ]


# --------------------------------------------------------- third batch
#
# Every field referenced below was checked against the model first. Three of the
# defects in this catalogue so far were invented column names that a clean
# typecheck and a green build both waved through.

register(Report(
    key="voids_and_refunds",
    title="Voids and refunds",
    module="Till",
    # WHY IT EXISTS AND WHAT IT MUST NOT BE READ AS - moved off the printed
    # page, where it was three sentences of reasoning above the figures the
    # reader opened the document for. Kept here, because it is all true and
    # the next person to change this report needs it:
    #
    #  Every cancelled sale, with who cancelled it and which way. A void
    #  cancels a sale before the money is banked; a refund gives it back
    #  afterwards. Both are ways to take money out of a till, so the report
    #  exists whether or not anyone is suspected.
    purpose="Every cancelled sale, with who cancelled it and whether the "
            "money had already been banked.",
    params=[DATE_FROM, DATE_TO],
    step_up=True,
    columns=[
        Column("date", "When", "datetime"),
        Column("sale_number", "Sale", "code"),
        Column("what", "What happened", "text"),
        Column("cashier", "Cashier", "text"),
        Column("method", "Tender", "text"),
        Column("amount", "Amount", "money", total=True),
    ],
    rows=lambda db, p: _voids(db, p),
))


#: The two ways a sale stops counting. A till void cancels a sale before the
#: money is banked; a credit gives money back after it was. The rest of the
#: system has always known both — `services/sold.py` excludes
#: `("void", "credited")` in six places and `services/cashup.py` reports them
#: together — and this report looked at the first only.
CANCELLED = ("void", "credited")

#: What the status means to somebody reading it. "credited" is the word the
#: ledger uses and not the word anybody says at a counter.
CANCELLED_AS = {"void": "voided at the till", "credited": "refunded"}


def _voids(db: Session, p: dict):
    """Every cancelled sale, which is what the title has always promised.

    THE FAULT THIS WAS WRITTEN AFTER

    This filtered `status == "void"` alone, while a refund is written as
    `credited` — `services/returns.py:203` and `routers/fiscal_router.py:198`
    both do it. So a report called "Voids and refunds", whose purpose says
    "every cancelled sale", showed no refunds at all. On the data it was found
    on there were no voids whatever and two hundred and thirty-eight refunds,
    so the report was permanently blank while a quarter of a thousand
    cancellations sat behind it.

    This is the report that exists for loss prevention. It demands a second
    person to open — `step_up=True` — because it is what somebody reaches for
    when they suspect a cashier of taking money out of a till, and a refund is
    the easier of the two ways to do that: a void leaves nothing in the drawer
    to explain, a refund hands cash over the counter. An empty screen reads as
    "nothing to see" to the one person who most needed to see something.

    The two acts are now both counted and still told apart, because reporting a
    refund as a void would be the opposite mistake.
    """
    names = {u.id: (u.full_name or u.username) for u in db.query(User).all()}
    rows = (
        db.query(Sale)
        .filter(Sale.status.in_(CANCELLED))
        .filter(func.date(Sale.created_at) >= p["date_from"])
        .filter(func.date(Sale.created_at) <= p["date_to"])
        .order_by(Sale.created_at.desc())
        .all()
    )
    return [
        {
            "date": s.created_at.isoformat(sep=" ", timespec="minutes"),
            "sale_number": s.sale_number or ("#" + str(s.id)),
            "what": CANCELLED_AS.get(s.status, s.status),
            "cashier": names.get(s.settled_by_id or s.cashier_id) or "not recorded",
            "method": s.payment_method or "not recorded",
            "amount": round(s.total or 0, 2),
        }
        for s in rows
    ]


register(Report(
    key="payment_mix",
    title="Payment mix",
    module="Till",
    purpose="How customers actually pay. What the pharmacy banks, what it "
            "waits for, and what it pays a fee on.",
    params=[DATE_FROM, DATE_TO],
    columns=[
        Column("method", "Tender", "text"),
        Column("transactions", "Transactions", "number", total=True),
        Column("amount", "Value", "money", total=True),
        Column("share", "Share", "percent"),
        Column("average", "Average", "money"),
    ],
    rows=lambda db, p: _payment_mix(db, p),
))


def _payment_mix(db: Session, p: dict):
    # Tenders where a sale recorded them, because a split payment is two facts
    # about how money arrived and one row on the sale.
    tendered = (
        db.query(SaleTender.method, func.count(SaleTender.id),
                 func.sum(SaleTender.amount_in_base))
        .join(Sale, Sale.id == SaleTender.sale_id)
        .filter(func.date(Sale.created_at) >= p["date_from"])
        .filter(func.date(Sale.created_at) <= p["date_to"])
        .filter(Sale.status != "void")
        .group_by(SaleTender.method)
        .all()
    )
    seen = {
        r[0] for r in
        db.query(SaleTender.sale_id).join(Sale, Sale.id == SaleTender.sale_id)
        .filter(func.date(Sale.created_at) >= p["date_from"])
        .filter(func.date(Sale.created_at) <= p["date_to"])
        .distinct().all()
    }
    groups = {}
    for method, count, amount in tendered:
        row = groups.setdefault(method, {"method": method, "transactions": 0, "amount": 0.0})
        row["transactions"] += int(count or 0)
        row["amount"] = round(row["amount"] + float(amount or 0), 2)

    simple = (
        db.query(Sale.payment_method, func.count(Sale.id), func.sum(Sale.total))
        .filter(func.date(Sale.created_at) >= p["date_from"])
        .filter(func.date(Sale.created_at) <= p["date_to"])
        .filter(Sale.status != "void")
        .filter(~Sale.id.in_(seen) if seen else True)
        .group_by(Sale.payment_method)
        .all()
    )
    for method, count, amount in simple:
        row = groups.setdefault(method or "unrecorded",
                                {"method": method or "unrecorded",
                                 "transactions": 0, "amount": 0.0})
        row["transactions"] += int(count or 0)
        row["amount"] = round(row["amount"] + float(amount or 0), 2)

    total = sum(r["amount"] for r in groups.values()) or 1
    rows = []
    for row in groups.values():
        row["method"] = row["method"].replace("_", " ")
        row["share"] = round(row["amount"] / total * 100, 1)
        row["average"] = (round(row["amount"] / row["transactions"], 2)
                          if row["transactions"] else 0.0)
        rows.append(row)
    rows.sort(key=lambda r: -r["amount"])
    return rows


register(Report(
    key="cashup_history",
    title="Cash-up history",
    module="Till",
    purpose="Every drawer count and what it came to. Where a pattern shows up "
            "that no single cash-up ever would.",
    params=[DATE_FROM, DATE_TO],
    step_up=True,
    columns=[
        Column("opened", "Opened", "datetime"),
        Column("cashier", "Cashier", "text"),
        Column("counted_by", "Counted by", "text"),
        Column("float_amount", "Float", "money"),
        Column("expected", "Expected", "money"),
        Column("counted", "Counted", "money", total=True),
        Column("variance", "Over/short", "money", total=True),
        # WHY A ROW CAN BE BLANK, SAID ON THE ROW.
        #
        # Three of the columns above are empty on a drawer whose float nobody
        # counted, because there is no honest figure to put in them. An empty
        # money cell with nothing beside it is the same fault as a dash: the
        # reader cannot tell "nothing" from "nobody said". This column is what
        # tells them, and it is the one a manager should sort by — a shop whose
        # drawers are mostly unverifiable is a finding in itself.
        Column("checked", "Can it be checked", "text"),
    ],
    rows=lambda db, p: _cashup_history(db, p),
))


def _cashup_history(db: Session, p: dict):
    from ...models import Shift

    names = {u.id: (u.full_name or u.username) for u in db.query(User).all()}
    rows = (
        db.query(Shift)
        .filter(func.date(Shift.opened_at) >= p["date_from"])
        .filter(func.date(Shift.opened_at) <= p["date_to"])
        .order_by(Shift.opened_at.desc())
        .all()
    )
    return [
        {
            "opened": s.opened_at.isoformat(sep=" ", timespec="minutes"),
            "cashier": names.get(s.user_id) or "not recorded",
            "counted_by": names.get(getattr(s, "counted_by_id", None)) or "not recorded",
            "float_amount": (round(s.opening_float, 2)
                             if s.opening_float is not None else None),
            "expected": (round(s.expected_cash, 2)
                         if s.expected_cash is not None else None),
            "counted": (round(s.counted_cash, 2)
                        if s.counted_cash is not None else None),
            "variance": (round(s.variance, 2) if s.variance is not None else None),
            "checked": ("Yes" if s.opening_float is not None
                        else "No - the float was never counted"),
        }
        for s in rows
    ]


register(Report(
    key="expired_stock",
    title="Expired stock",
    module="Stock",
    purpose="Batches already past their expiry with units still on hand. This "
            "should be empty, and anything on it is sitting on a shelf where a "
            "dispenser could reach for it.",
    params=[],
    columns=[
        Column("product", "Product", "text"),
        Column("batch", "Batch", "code"),
        Column("expiry", "Expired", "date"),
        Column("days_over", "Days over", "number"),
        Column("quantity", "Still on hand", "number", total=True),
        Column("value", "Value at cost", "money", total=True),
    ],
    rows=lambda db, p: _expired(db, p),
    # The row already knows which one it is; without this the reader
    # retypes a name into a search box to reach it.
    drill=lambda row: "/products/" + str(row.get("product_id")),
))


def _expired(db: Session, p: dict):
    today_ = date.today()
    rows = []
    for batch in (
        db.query(StockBatch)
        .filter(StockBatch.quantity_remaining > 0)
        .filter(StockBatch.expiry_date.isnot(None))
        .filter(StockBatch.expiry_date < today_)
        .order_by(StockBatch.expiry_date.asc())
        .all()
    ):
        product = db.query(Product).get(batch.product_id)
        cost = (product.cost_price if product else 0) or 0
        rows.append({
            "product_id": batch.product_id,
            "product": product.name if product else "#" + str(batch.product_id),
            "batch": batch.batch_number,
            "expiry": batch.expiry_date.isoformat(),
            "days_over": (today_ - batch.expiry_date).days,
            "quantity": batch.quantity_remaining,
            "value": round(cost * batch.quantity_remaining, 2),
        })
    return rows


register(Report(
    key="top_customers",
    title="Top customers",
    module="CRM",
    purpose="Who actually spends. The list a pharmacy should know by name and "
            "usually does not.",
    params=[DATE_FROM, DATE_TO],
    columns=[
        Column("patient", "Customer", "text"),
        Column("visits", "Visits", "number", total=True),
        Column("spend", "Spend", "money", total=True),
        Column("average", "Average basket", "money"),
        Column("last_seen", "Last seen", "date"),
    ],
    rows=lambda db, p: _top_customers(db, p),
    drill=lambda row: "/patients/" + str(row.get("patient_id")),
))


def _top_customers(db: Session, p: dict):
    agg = (
        db.query(Sale.patient_id, func.count(Sale.id), func.sum(Sale.total),
                 func.max(Sale.created_at))
        .filter(Sale.patient_id.isnot(None))
        .filter(func.date(Sale.created_at) >= p["date_from"])
        .filter(func.date(Sale.created_at) <= p["date_to"])
        .filter(Sale.status != "void")
        .group_by(Sale.patient_id)
        .all()
    )
    ids = [r[0] for r in agg]
    people = {
        pt.id: (pt.first_name + " " + pt.last_name).strip()
        for pt in db.query(Patient).filter(Patient.id.in_(ids)).all()
    } if ids else {}
    rows = []
    for patient_id, visits, spend, last in agg:
        spend = round(float(spend or 0), 2)
        rows.append({
            "patient_id": patient_id,
            "patient": people.get(patient_id, "#" + str(patient_id)),
            "visits": int(visits or 0),
            "spend": spend,
            "average": round(spend / visits, 2) if visits else 0.0,
            "last_seen": last.date().isoformat() if last else "",
        })
    rows.sort(key=lambda r: -r["spend"])
    return rows


# ------------------------------------------------------- stock, second batch
#
# Everything below is a declaration. That is the whole point of the engine:
# these came to about thirty lines each, and every one gets date handling,
# paging, sorting, footer totals, Excel, CSV and print without asking.

register(Report(
    key="fast_movers",
    title="Fast movers",
    module="Stock",
    # WHY IT EXISTS AND WHAT IT MUST NOT BE READ AS - moved off the printed
    # page, where it was three sentences of reasoning above the figures the
    # reader opened the document for. Kept here, because it is all true and
    # the next person to change this report needs it:
    #
    #  The lines this pharmacy actually turns over, and whether there is
    #  enough of them on the shelf. The mirror of Slow movers, and the one
    #  people ask for first: a shop knows what it sells and wants to see it
    #  ranked, with the ones about to run out marked.
    purpose="The lines this pharmacy turns over fastest, and whether there "
            "is enough of them on the shelf.",
    params=[
        Param("days", "Over the last (days)", "text", default="90"),
        Param("min_turns", "More turns per year than", "text", default="6"),
    ],
    columns=[
        Column("product", "Product", "text"),
        Column("sold", "Sold in period", "number", total=True),
        Column("a_month", "A month", "number"),
        Column("on_hand", "On hand", "number", total=True),
        Column("turns", "Turns/year", "number"),
        Column("weeks_cover", "Weeks of cover", "number"),
        Column("revenue", "Sold for", "money", total=True),
        Column("standing", "Standing", "text"),
    ],
    rows=lambda db, p: _fast_movers(db, p),
    # The row already knows which one it is; without this the reader
    # retypes a name into a search box to reach it.
    drill=lambda row: "/products/" + str(row.get("product_id")),
))


def _fast_movers(db: Session, p: dict):
    """What turns over, ranked, with the ones about to run out marked.

    Counted off sale lines: see `units_sold_since` for why, and for what was
    wrong with counting stock movements. A sale line carries the script line
    it came from, so the dispensary is counted alongside the front shop
    without needing the stock ledger to be present.

    Weeks of cover is the column that makes this actionable rather than
    merely interesting. A line selling two hundred a month with three weeks
    left is the one to order today; the same line with four months of cover
    is simply a good line.
    """
    try:
        days = max(7, int(p.get("days") or 90))
        min_turns = float(p.get("min_turns") or 6)
    except (TypeError, ValueError):
        days, min_turns = 90, 6.0
    since = date.today() - timedelta(days=days)

    sold = units_sold_since(db, since)
    if not sold:
        return []

    rows = []
    for product in (db.query(Product)
                    .filter(Product.id.in_(list(sold)))
                    .filter(Product.active).all()):
        line = sold.get(product.id) or {}
        units = float(line.get("units") or 0)
        if units <= 0:
            continue
        on_hand = product.quantity_on_hand or 0
        annual = units * (365.0 / days)
        monthly = annual / 12
        weekly = annual / 52

        # A line with nothing on the shelf has no turns figure to speak of,
        # and excluding it would hide exactly the lines that ran out because
        # they move fastest. It is kept, and its standing says so.
        turns = round(annual / on_hand, 2) if on_hand > 0 else 0.0
        if on_hand > 0 and turns < min_turns:
            continue

        # A shelf in deficit has no cover, not negative cover. The
        # minus sign is real in the count and meaningless as a duration.
        weeks = round(on_hand / weekly, 1) if weekly and on_hand > 0 else 0.0
        rows.append({
            "product_id": product.id,
            "product": product.name,
            "sold": int(units),
            "a_month": round(monthly, 1),
            "on_hand": on_hand,
            "turns": turns,
            "weeks_cover": weeks,
            "revenue": line.get("revenue", 0.0),
            "standing": ("Out of stock" if on_hand <= 0
                         else "Under two weeks left" if weeks < 2
                         else "Under a month left" if weeks < 4.5
                         else "Comfortable"),
        })
    # By what it sold for. A line that moves in tens of thousands of cheap
    # units matters less than one that moves the money, and the money is what
    # an owner is deciding about.
    rows.sort(key=lambda r: -r["revenue"])
    return rows


register(Report(
    key="slow_movers",
    title="Slow movers",
    module="Stock",
    purpose="Lines that still sell, but too slowly for the money tied up in "
            "them. The step before something becomes dead stock.",
    params=[
        Param("days", "Over the last (days)", "text", default="90"),
        Param("max_turns", "Fewer turns per year than", "text", default="2"),
    ],
    columns=[
        Column("product", "Product", "text"),
        Column("on_hand", "On hand", "number", total=True),
        Column("sold", "Sold in period", "number", total=True),
        Column("turns", "Turns/year", "number"),
        Column("months_cover", "Months of cover", "number"),
        Column("value", "Tied up", "money", total=True),
    ],
    rows=lambda db, p: _slow_movers(db, p),
    # The row already knows which one it is; without this the reader
    # retypes a name into a search box to reach it.
    drill=lambda row: "/products/" + str(row.get("product_id")),
))


def _slow_movers(db: Session, p: dict):
    try:
        days = max(7, int(p.get("days") or 90))
        max_turns = float(p.get("max_turns") or 2)
    except (TypeError, ValueError):
        days, max_turns = 90, 2.0
    since = date.today() - timedelta(days=days)

    sold = units_sold_since(db, since)
    rows = []
    for product in db.query(Product).filter(
            Product.active, Product.quantity_on_hand > 0).all():
        units = float((sold.get(product.id) or {}).get("units") or 0)
        # No sales at all is dead stock, which has its own report. Mixing the
        # two makes both harder to act on.
        if units <= 0:
            continue
        annual = units * (365.0 / days)
        turns = round(annual / product.quantity_on_hand, 2) if product.quantity_on_hand else 0.0
        if turns > max_turns:
            continue
        monthly = annual / 12 if annual else 0
        rows.append({
            "product_id": product.id,
            "product": product.name,
            "on_hand": product.quantity_on_hand,
            "sold": int(units),
            "turns": turns,
            "months_cover": round(product.quantity_on_hand / monthly, 1) if monthly else 999,
            "value": valuation.at_cost(product),
        })
    rows.sort(key=lambda r: -r["value"])
    return rows


register(Report(
    key="stock_movements",
    title="Stock movement history",
    module="Stock",
    purpose="Every movement in and out, with who did it. Where a discrepancy "
            "gets traced back to a decision.",
    params=[
        DATE_FROM, DATE_TO,
        Param("movement_type", "Type", "text", help="receive, sale, adjustment"),
    ],
    columns=[
        Column("date", "When", "datetime"),
        Column("product", "Product", "text"),
        Column("type", "Type", "text"),
        Column("delta", "Change", "number", total=True),
        Column("balance", "Balance after", "number"),
        Column("reference", "Reference", "code"),
        Column("why", "Reason", "text"),
        Column("user", "By", "text"),
    ],
    rows=lambda db, p: _movements_report(db, p),
))


def _movements_report(db: Session, p: dict):
    query = (
        db.query(StockMovement)
        .filter(func.date(StockMovement.created_at) >= p["date_from"])
        .filter(func.date(StockMovement.created_at) <= p["date_to"])
    )
    if p.get("movement_type"):
        query = query.filter(StockMovement.movement_type == p["movement_type"])
    names = {u.id: (u.full_name or u.username) for u in db.query(User).all()}
    products = {pr.id: pr.name for pr in db.query(Product).all()}
    return [
        {
            "date": m.created_at.isoformat(sep=" ", timespec="minutes"),
            "product": products.get(m.product_id, "#" + str(m.product_id)),
            "type": m.movement_type,
            "delta": m.quantity_delta,
            "balance": m.balance_after,
            "reference": m.reference or "",
            # In words, because a report is read by a person. Blank where
            # nobody chose one, which is every sale, receipt and transfer:
            # those say why in the type beside them.
            "why": stock_reasons.label(m.reason_code),
            "user": names.get(m.user_id) or "not recorded",
        }
        # No cap. A limit here makes the footer report the cap as the total,
        # which looks complete and is not — the exact failure this engine
        # exists to prevent. This regressed once already, when restoring
        # this batch from an older copy re-introduced the limit, so it is
        # worth the comment: the date range is what bounds the volume.
        for m in query.order_by(StockMovement.created_at.desc()).all()
    ]


register(Report(
    key="negative_stock",
    title="Stock exceptions",
    module="Stock",
    purpose="Lines below zero, or where the product total and its batches "
            "disagree. Always a fault, never a judgement call.",
    params=[],
    columns=[
        Column("product", "Product", "text"),
        Column("on_hand", "Product says", "number", total=True),
        Column("batches", "Batches say", "number", total=True),
        Column("gap", "Gap", "number", total=True),
        Column("supplier", "Supplier", "text"),
    ],
    rows=lambda db, p: _negative_stock(db, p),
    # The row already knows which one it is; without this the reader
    # retypes a name into a search box to reach it.
    drill=lambda row: "/products/" + str(row.get("product_id")),
))


def _negative_stock(db: Session, p: dict):
    suppliers = {s.id: s.name for s in db.query(Supplier).all()}
    batched = dict(
        db.query(StockBatch.product_id, func.sum(StockBatch.quantity_remaining))
        .group_by(StockBatch.product_id).all()
    )
    rows = []
    for product in db.query(Product).filter(Product.active).all():
        # Airtime has no batches by design, so it is not an exception.
        if (product.category or "") == "airtime":
            continue
        on_hand = product.quantity_on_hand or 0
        in_batches = int(batched.get(product.id) or 0)
        # Either figure being negative is a fault, and so is the two of them
        # disagreeing: the product row and its batches are meant to be two
        # views of one truth.
        if on_hand >= 0 and in_batches >= 0 and on_hand == in_batches:
            continue
        rows.append({
            "product_id": product.id,
            "product": product.name,
            "on_hand": on_hand,
            "batches": in_batches,
            "gap": on_hand - in_batches,
            "supplier": suppliers.get(product.supplier_id) or "no supplier set",
        })
    rows.sort(key=lambda r: (r["on_hand"] >= 0, -abs(r["gap"])))
    return rows


register(Report(
    key="purchases_by_supplier",
    title="Purchases by supplier",
    module="Procurement",
    purpose="What was bought from whom, and how much of it actually arrived.",
    params=[DATE_FROM, DATE_TO],
    columns=[
        Column("supplier", "Supplier", "text"),
        Column("orders", "Orders", "number", total=True),
        Column("ordered", "Units ordered", "number", total=True),
        Column("received", "Units received", "number", total=True),
        Column("fill_rate", "Fill rate", "percent"),
        Column("value", "Value", "money", total=True),
    ],
    rows=lambda db, p: _purchases_by_supplier(db, p),
))


def _purchases_by_supplier(db: Session, p: dict):
    from ...models import PurchaseOrder

    groups = {}
    suppliers = {s.id: s.name for s in db.query(Supplier).all()}
    orders = (
        db.query(PurchaseOrder)
        .filter(func.date(PurchaseOrder.created_at) >= p["date_from"])
        .filter(func.date(PurchaseOrder.created_at) <= p["date_to"])
        .all()
    )
    for order in orders:
        row = groups.setdefault(order.supplier_id, {
            "supplier": suppliers.get(order.supplier_id) or "no supplier set",
            "orders": 0, "ordered": 0, "received": 0, "value": 0.0,
        })
        row["orders"] += 1
        for line in order.items:
            row["ordered"] += line.quantity_ordered or 0
            row["received"] += line.quantity_received or 0
            row["value"] = round(
                row["value"] + (line.unit_cost or 0) * (line.quantity_ordered or 0), 2)
    rows = []
    for row in groups.values():
        row["fill_rate"] = (round(row["received"] / row["ordered"] * 100, 1)
                            if row["ordered"] else 0.0)
        rows.append(row)
    rows.sort(key=lambda r: -r["value"])
    return rows


register(Report(
    key="goods_received_not_invoiced",
    title="Received not invoiced",
    module="Procurement",
    purpose="Stock on the shelf that no supplier invoice has arrived for. A "
            "liability the books do not know about yet.",
    params=[],
    columns=[
        Column("order_number", "Order", "code"),
        Column("supplier", "Supplier", "text"),
        Column("received_at", "Received", "date"),
        Column("units", "Units", "number", total=True),
        Column("value", "Value at cost", "money", total=True),
        Column("days", "Days waiting", "number"),
    ],
    rows=lambda db, p: _grni(db, p),
    # The row already knows which one it is; without this the reader
    # retypes a name into a search box to reach it.
    drill=lambda row: "/orders/" + str(row.get("order_id")),
))


def _grni(db: Session, p: dict):
    from ...models import PurchaseOrder

    suppliers = {s.id: s.name for s in db.query(Supplier).all()}
    rows = []
    for order in db.query(PurchaseOrder).filter(
            PurchaseOrder.status == "received").all():
        received = sum(l.quantity_received or 0 for l in order.items)
        if not received:
            continue
        # An invoice reference recorded against the order means it has been
        # billed. The notes field is where that lands today.
        if "invoice" in (order.notes or "").lower():
            continue
        when = order.received_at or order.created_at
        rows.append({
            "order_id": order.id,
            "order_number": order.order_number,
            "supplier": suppliers.get(order.supplier_id) or "no supplier set",
            "received_at": when.date().isoformat() if when else "",
            "units": received,
            "value": round(sum((l.unit_cost or 0) * (l.quantity_received or 0)
                               for l in order.items), 2),
            "days": (date.today() - when.date()).days if when else 0,
        })
    rows.sort(key=lambda r: -r["days"])
    return rows


# --------------------------------------------------------- fourth batch

register(Report(
    key="gross_profit_by_product",
    title="Gross profit by product",
    module="Till",
    purpose="What each line actually earns. Volume and profit are different "
            "leagues, and the best seller is often not the best earner.",
    params=[DATE_FROM, DATE_TO],
    columns=[
        Column("product", "Product", "text"),
        Column("category", "Department", "text"),
        Column("units", "Units", "number", total=True),
        Column("revenue", "Revenue", "money", total=True),
        Column("cost", "Cost", "money", total=True),
        Column("profit", "Gross profit", "money", total=True),
        Column("margin", "Margin", "percent"),
    ],
    rows=lambda db, p: _gross_profit(db, p),
    drill=lambda row: "/products/" + str(row.get("product_id")),
))


def _gross_profit(db: Session, p: dict):
    # Aggregated in SQL. Three reports in this catalogue shipped with an N+1
    # before the rule was written down: never reach for a related record inside
    # a loop over rows.
    query = (
        db.query(
            Product.id, Product.name, Product.category,
            func.sum(SaleItem.quantity),
            # units ok: SaleItem.unit_price is the price CAPTURED on the
            # line, in whatever unit that line was sold in, not the
            # catalogue's pack price. The two agree by construction:
            # quantity times unit_price is line_total.
            func.sum(SaleItem.unit_price * SaleItem.quantity),
            func.sum(line_cost() * SaleItem.quantity),
        )
        .join(Sale, Sale.id == SaleItem.sale_id)
        .join(Product, Product.id == SaleItem.product_id)
        .filter(func.date(Sale.created_at) >= p["date_from"])
        .filter(func.date(Sale.created_at) <= p["date_to"])
        .filter(Sale.status != "void")
        .group_by(Product.id, Product.name, Product.category)
    )
    rows = []
    for pid, name, category, units, revenue, cost in query.all():
        revenue = round(float(revenue or 0), 2)
        cost = round(float(cost or 0), 2)
        rows.append({
            "product_id": pid,
            "product": name,
            "category": (category or "").replace("_", " "),
            "units": int(units or 0),
            "revenue": revenue,
            "cost": cost,
            "profit": round(revenue - cost, 2),
            "margin": round((revenue - cost) / revenue * 100, 1) if revenue else 0.0,
        })
    rows.sort(key=lambda r: -r["profit"])
    return rows


register(Report(
    key="loyalty_summary",
    title="Loyalty points",
    module="Till",
    purpose="Points earned against points redeemed. Unredeemed points are a "
            "promise the pharmacy has made and not yet paid for.",
    params=[DATE_FROM, DATE_TO],
    columns=[
        Column("day", "Day", "date"),
        Column("sales", "Sales", "number", total=True),
        Column("earned", "Earned", "number", total=True),
        Column("redeemed", "Redeemed", "number", total=True),
        Column("net", "Net outstanding", "number", total=True),
    ],
    rows=lambda db, p: _loyalty(db, p),
))


def _loyalty(db: Session, p: dict):
    rows_q = (
        db.query(
            func.date(Sale.created_at),
            func.count(Sale.id),
            func.sum(Sale.loyalty_points_earned),
            func.sum(Sale.loyalty_points_redeemed),
        )
        .filter(func.date(Sale.created_at) >= p["date_from"])
        .filter(func.date(Sale.created_at) <= p["date_to"])
        .filter(Sale.status != "void")
        .group_by(func.date(Sale.created_at))
        .all()
    )
    rows = []
    for day, count, earned, redeemed in rows_q:
        earned = int(earned or 0)
        redeemed = int(redeemed or 0)
        if not earned and not redeemed:
            continue
        rows.append({
            "day": str(day),
            "sales": int(count or 0),
            "earned": earned,
            "redeemed": redeemed,
            "net": earned - redeemed,
        })
    rows.sort(key=lambda r: r["day"], reverse=True)
    return rows


register(Report(
    key="dispenser_activity",
    title="Dispenser activity",
    module="Dispensary",
    purpose="Who dispensed what, and how much of it. Workload, and the first "
            "place to look when a dispensing question needs a person.",
    params=[DATE_FROM, DATE_TO],
    columns=[
        Column("dispenser", "Dispenser", "text"),
        Column("items", "Items dispensed", "number", total=True),
        Column("units", "Units", "number", total=True),
        Column("controlled", f"Of which {schedule_policy.range_for(5, 6)}",
               "number", total=True),
        Column("busiest_day", "Busiest day", "date"),
    ],
    rows=lambda db, p: _dispenser_activity(db, p),
))


def _dispenser_activity(db: Session, p: dict):
    rows_q = (
        db.query(Dispensing, Product.schedule)
        .join(PrescriptionItem, Dispensing.prescription_item_id == PrescriptionItem.id)
        .join(Product, PrescriptionItem.product_id == Product.id)
        .filter(func.date(Dispensing.dispensed_at) >= p["date_from"])
        .filter(func.date(Dispensing.dispensed_at) <= p["date_to"])
        .all()
    )
    if not rows_q:
        return []

    groups = {}
    days = {}
    for dispensing, schedule in rows_q:
        key = dispensing.dispensed_by_id or 0
        row = groups.setdefault(key, {
            "_id": key, "items": 0, "units": 0, "controlled": 0,
        })
        row["items"] += 1
        row["units"] += dispensing.quantity or 0
        if (schedule or 0) >= 5:
            row["controlled"] += 1
        day = dispensing.dispensed_at.date().isoformat()
        days.setdefault(key, {}).setdefault(day, 0)
        days[key][day] += 1

    names = {
        u.id: (u.full_name or u.username)
        for u in db.query(User).filter(User.id.in_([k for k in groups if k])).all()
    } if any(groups) else {}

    out = []
    for key, row in groups.items():
        per_day = days.get(key, {})
        busiest = max(per_day, key=per_day.get) if per_day else ""
        out.append({
            "dispenser": names.get(key, "(not recorded)"),
            "items": row["items"],
            "units": row["units"],
            "controlled": row["controlled"],
            "busiest_day": busiest,
        })
    out.sort(key=lambda r: -r["items"])
    return out


# ---------------------------------------------------------- fifth batch

register(Report(
    key="repeats_due",
    title="Repeats due",
    module="Dispensary",
    purpose="Patients with a repeat now due or overdue. The most direct list "
            "of business already won and not yet collected.",
    params=[
        Param("overdue_only", "Overdue only", "bool", default=False),
        Param("horizon", "Due within (days)", "text", default="14"),
    ],
    columns=[
        Column("patient", "Patient", "text"),
        Column("phone", "Phone", "text"),
        Column("product", "Medicine", "text"),
        Column("due", "Due", "date"),
        Column("days", "Days", "number"),
        Column("remaining", "Repeats left", "number", total=True),
    ],
    rows=lambda db, p: _repeats_due(db, p),
    drill=lambda row: "/patients/" + str(row.get("patient_id")),
))


def _repeats_due(db: Session, p: dict):
    from ...models import Prescription

    try:
        horizon = max(0, int(p.get("horizon") or 14))
    except (TypeError, ValueError):
        horizon = 14
    overdue_only = bool(p.get("overdue_only"))
    today_ = date.today()
    cutoff = today_ + timedelta(days=horizon)

    query = (
        db.query(PrescriptionItem, Prescription, Product)
        .join(Prescription, PrescriptionItem.prescription_id == Prescription.id)
        .join(Product, PrescriptionItem.product_id == Product.id)
        .filter(PrescriptionItem.next_repeat_date.isnot(None))
        .filter(PrescriptionItem.next_repeat_date <= cutoff)
        .filter(PrescriptionItem.repeats_used < PrescriptionItem.repeats_allowed)
    )
    if overdue_only:
        query = query.filter(PrescriptionItem.next_repeat_date < today_)

    patient_ids = set()
    found = query.all()
    for item, script, product in found:
        if script.patient_id:
            patient_ids.add(script.patient_id)
    people = {
        pt.id: ((pt.first_name + " " + pt.last_name).strip(), pt.phone or "")
        for pt in db.query(Patient).filter(Patient.id.in_(patient_ids)).all()
    } if patient_ids else {}

    rows = []
    for item, script, product in found:
        name, phone = people.get(script.patient_id, ("(unknown)", ""))
        due = item.next_repeat_date
        rows.append({
            "patient_id": script.patient_id,
            "patient": name,
            "phone": phone,
            "product": product.name,
            "due": due.isoformat(),
            # Negative reads as overdue, which is the ordering that matters.
            "days": (due - today_).days,
            "remaining": (item.repeats_allowed or 0) - (item.repeats_used or 0),
        })
    rows.sort(key=lambda r: r["days"])
    return rows


register(Report(
    key="margin_exceptions",
    title="Selling at or below cost",
    module="Stock",
    purpose="Lines priced at or under what they cost. Every one of these loses "
            "money on every sale, quietly, until somebody looks.",
    params=[
        Param("min_margin", "Flag margin under (%)", "text", default="0"),
    ],
    columns=[
        Column("product", "Product", "text"),
        Column("category", "Department", "text"),
        Column("cost_price", "Cost", "money"),
        Column("unit_price", "Selling", "money"),
        Column("margin", "Margin", "percent"),
        Column("on_hand", "On hand", "number", total=True),
        Column("exposure", "Loss if all sold", "money", total=True),
    ],
    rows=lambda db, p: _margin_exceptions(db, p),
    drill=lambda row: "/products/" + str(row.get("product_id")),
))


def _margin_exceptions(db: Session, p: dict):
    try:
        threshold = float(p.get("min_margin") or 0)
    except (TypeError, ValueError):
        threshold = 0.0
    rows = []
    for product in db.query(Product).filter(Product.active).all():
        cost = product.cost_price or 0
        price = product.unit_price or 0
        # A line with no cost recorded is a different problem — it cannot be
        # said to be selling at a loss, only that nobody knows.
        if cost <= 0 or price <= 0:
            continue
        margin = (price - cost) / price * 100
        if margin > threshold:
            continue
        quantity = product.quantity_on_hand or 0
        rows.append({
            "product_id": product.id,
            "product": product.name,
            "category": (product.category or "").replace("_", " "),
            "cost_price": round(cost, 2),
            "unit_price": round(price, 2),
            "margin": round(margin, 1),
            "on_hand": quantity,
            "exposure": round((cost - price) * quantity, 2),
        })
    rows.sort(key=lambda r: -r["exposure"])
    return rows


register(Report(
    key="uncosted_products",
    title="Products with no cost price",
    module="Stock",
    purpose="Lines the system cannot value or report a margin on. They quietly "
            "distort stock valuation and every profit figure that uses it.",
    params=[],
    columns=[
        Column("product", "Product", "text"),
        Column("category", "Department", "text"),
        Column("unit_price", "Selling", "money"),
        Column("on_hand", "On hand", "number", total=True),
        Column("supplier", "Supplier", "text"),
    ],
    rows=lambda db, p: _uncosted(db, p),
    drill=lambda row: "/products/" + str(row.get("product_id")),
))


def _uncosted(db: Session, p: dict):
    suppliers = {s.id: s.name for s in db.query(Supplier).all()}
    rows = []
    for product in db.query(Product).filter(Product.active).all():
        if (product.cost_price or 0) > 0:
            continue
        # Airtime is bought and sold at face value and has no cost of its own,
        # so it is not a gap in the data.
        if (product.category or "") == "airtime":
            continue
        rows.append({
            "product_id": product.id,
            "product": product.name,
            "category": (product.category or "").replace("_", " "),
            "unit_price": round(product.unit_price or 0, 2),
            "on_hand": product.quantity_on_hand or 0,
            "supplier": suppliers.get(product.supplier_id, "(none set)"),
        })
    rows.sort(key=lambda r: -r["on_hand"])
    return rows


# ---------------------------------------------------------- sixth batch
#
# Finance. The ledger is the best-instrumented part of the system and had no
# reports at all, which meant the only way to answer "who owes us" was to open a
# screen and read it.

def _party_balances(db: Session, subledger: str, p: dict):
    """Net balance per party against a subledger's control accounts.

    Grouped in SQL, then named in one lookup per party type. The alternative —
    a query per party — is the N+1 that three reports in this catalogue shipped
    with before it was written down as a rule.
    """
    from ...models import Account, JournalEntry, JournalLine

    controls = [
        a.code for a in db.query(Account).filter(Account.subledger == subledger).all()
    ]
    if not controls:
        return []

    rows = (
        db.query(
            JournalLine.party_type,
            JournalLine.party_id,
            func.sum(JournalLine.debit),
            func.sum(JournalLine.credit),
            func.max(JournalEntry.entry_date),
        )
        .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
        .filter(JournalEntry.status == "posted")
        .filter(JournalLine.account_code.in_(controls))
        .filter(JournalEntry.entry_date <= p["as_at"])
        .group_by(JournalLine.party_type, JournalLine.party_id)
        .all()
    )

    # Debtors are debit-positive, creditors credit-positive. Getting this the
    # wrong way round prints every balance as a negative, which is the fastest
    # way to make a finance report unreadable.
    debit_positive = subledger == "debtors"

    wanted = {"patient": set(), "supplier": set(), "scheme": set()}
    for party_type, party_id, _d, _c, _last in rows:
        if party_type in wanted and party_id:
            wanted[party_type].add(party_id)

    names = {}
    if wanted["patient"]:
        for row in db.query(Patient).filter(Patient.id.in_(wanted["patient"])).all():
            names[("patient", row.id)] = (row.first_name + " " + row.last_name).strip()
    if wanted["supplier"]:
        for row in db.query(Supplier).filter(Supplier.id.in_(wanted["supplier"])).all():
            names[("supplier", row.id)] = row.name
    if wanted["scheme"]:
        try:
            from ...models import MedicalAid

            for row in db.query(MedicalAid).filter(MedicalAid.id.in_(wanted["scheme"])).all():
                names[("scheme", row.id)] = row.name
        except Exception:
            # A scheme table that is not there or not shaped as expected must
            # not take the report down; the balance is still the point.
            pass

    out = []
    for party_type, party_id, debit, credit, last in rows:
        balance = float(debit or 0) - float(credit or 0)
        if not debit_positive:
            balance = -balance
        balance = round(balance, 2)
        # Settled parties are not debtors any more, and leaving them in pads the
        # list with rows that need no action.
        if abs(balance) < 0.005:
            continue
        out.append({
            "party": names.get((party_type, party_id))
                     or ("unattributed" if not party_type else party_type + " #" + str(party_id)),
            "kind": party_type or "unattributed",
            "balance": balance,
            "last_movement": str(last) if last else "",
        })
    out.sort(key=lambda r: -abs(r["balance"]))
    return out


AS_AT = Param("as_at", "As at", "date", default=today)


register(Report(
    key="debtor_balances",
    # DEBTORS, BECAUSE THAT IS THE WORD.
    #
    # This was "Who owes us" and its twin was "Who we owe", which is a
    # sentence describing a report rather than the report's name. Every other
    # thing in the building already says it properly — the sidebar says
    # Creditors and Debtor accounts, the incumbent's own file is called
    # "Debtors Age Analysis", and the ledger reconciles control accounts
    # called `debtors` and `creditors`. A report list that renames them is a
    # report list somebody searches twice.
    title="Debtors",
    module="Finance",
    purpose="Every patient and scheme with money outstanding, largest first. "
            "The balance sheet gives the total; this gives the names.",
    params=[AS_AT],
    columns=[
        Column("party", "Account", "text"),
        Column("kind", "Type", "text"),
        Column("balance", "Owing", "money", total=True),
        Column("last_movement", "Last movement", "date"),
    ],
    rows=lambda db, p: _party_balances(db, "debtors", p),
))


register(Report(
    key="creditor_balances",
    title="Creditors",
    module="Finance",
    purpose="Every supplier with a balance outstanding. What the pharmacy is "
            "carrying, and to whom.",
    params=[AS_AT],
    columns=[
        Column("party", "Supplier", "text"),
        Column("kind", "Type", "text"),
        Column("balance", "Owed", "money", total=True),
        Column("last_movement", "Last movement", "date"),
    ],
    rows=lambda db, p: _party_balances(db, "creditors", p),
))


register(Report(
    key="journal",
    title="Journal",
    module="Finance",
    purpose="Every posting, with what caused it. Where a figure on a statement "
            "is traced back to the event that produced it.",
    params=[
        DATE_FROM, DATE_TO,
        Param("source", "Source", "text", help="sale, stock_receipt, adjustment"),
    ],
    columns=[
        Column("date", "Date", "date"),
        Column("reference", "Reference", "code"),
        Column("account", "Account", "code"),
        Column("description", "Description", "text"),
        Column("debit", "Debit", "money", total=True),
        Column("credit", "Credit", "money", total=True),
        Column("source", "Caused by", "text"),
    ],
    # Unreachable: paged_rows takes precedence everywhere, including export.
    # Kept because the field is part of a report's declaration, and made
    # small deliberately — a capped query sitting in a definition is how
    # this catalogue shipped a truncated total four separate times.
    rows=lambda db, p: _journal_shape(_journal_query(db, p).limit(1).all(), db),
    paged_rows=lambda db, p, offset, limit: _journal_page(db, p, offset, limit),
    paged_totals=lambda db, p: _journal_totals(db, p),
))


def _journal_query(db: Session, p: dict):
    from ...models import JournalEntry, JournalLine

    query = (
        db.query(JournalLine, JournalEntry)
        .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
        .filter(JournalEntry.entry_date >= p["date_from"])
        .filter(JournalEntry.entry_date <= p["date_to"])
    )
    if p.get("source"):
        query = query.filter(JournalEntry.source == p["source"])
    return query.order_by(JournalEntry.entry_date.desc(), JournalEntry.id.desc())


def _journal_shape(rows, db):
    from ...models import Account

    names = {a.code: a.name for a in db.query(Account).all()}
    return [
        {
            "date": str(entry.entry_date),
            "reference": entry.reference,
            "account": line.account_code + " " + names.get(line.account_code, ""),
            "description": line.description or entry.description or "",
            "debit": round(line.debit or 0, 2),
            "credit": round(line.credit or 0, 2),
            # A reversed entry still shows, because pretending it never happened
            # is exactly what a journal must not do.
            "source": entry.source + (" (reversed)" if entry.status == "reversed" else ""),
        }
        for line, entry in rows
    ]


def _journal_page(db: Session, p: dict, offset: int, limit: int):
    query = _journal_query(db, p)
    total = query.order_by(None).count()
    return total, _journal_shape(query.offset(offset).limit(limit).all(), db)


def _journal_totals(db: Session, p: dict):
    """Debits and credits across the whole journal, in one aggregate.

    Computed separately rather than by summing the page, because their
    agreement is the proof the ledger balances, and a page of a hundred lines
    balancing says nothing at all about the other eight thousand.
    """
    from ...models import JournalEntry, JournalLine

    query = (
        db.query(func.coalesce(func.sum(JournalLine.debit), 0.0),
                 func.coalesce(func.sum(JournalLine.credit), 0.0))
        .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
        .filter(JournalEntry.entry_date >= p["date_from"])
        .filter(JournalEntry.entry_date <= p["date_to"])
    )
    if p.get("source"):
        query = query.filter(JournalEntry.source == p["source"])
    debit, credit = query.one()
    return {"debit": round(float(debit or 0), 2), "credit": round(float(credit or 0), 2)}


# ------------------------------------------------- financial statements
#
# These already existed as screens under Ledger, with their own layouts, and
# none of them could be exported. An accountant wants a balance sheet in a
# spreadsheet, and a report that can only be looked at is a report that gets
# retyped. Putting them in the catalogue is not duplication: the screen is for
# reading and this is for taking away.
#
# A statement is hierarchical and a report row is flat, so the section is a
# column rather than a nesting level. That is also how an accountant pastes it
# into a working paper.

def _statement_rows(sections, subtotal_label="Total"):
    """Flatten a statement's sections into rows, keeping the shape legible."""
    rows = []
    for section in sections:
        rows.append({
            "section": section["heading"],
            "line": section["heading"],
            "code": "",
            "amount": section["total"],
            "level": "section",
        })
        for account in section.get("accounts", []):
            rows.append({
                "section": section["heading"],
                "line": account["name"],
                "code": account["code"],
                "amount": account["amount"],
                "level": "account",
            })
    return rows


register(Report(
    key="trial_balance",
    title="Trial balance",
    module="Finance",
    purpose="Every account with a movement, and the proof the whole thing "
            "balances. The statement every other statement is checked against.",
    params=[Param("upto", "Up to", "date", default=today)],
    columns=[
        Column("code", "Code", "code"),
        Column("name", "Account", "text"),
        Column("type", "Type", "text"),
        Column("debit", "Debit", "money", total=True),
        Column("credit", "Credit", "money", total=True),
        # Debits and credits are totalled because their agreement is the point
        # of a trial balance. The balance column is not: summing reader-signed
        # balances across assets, liabilities, equity, income and expense gives
        # a number that looks authoritative and means nothing.
        Column("balance", "Balance", "money"),
    ],
    rows=lambda db, p: _trial_balance(db, p),
))


def _trial_balance(db: Session, p: dict):
    from ...services import ledger

    result = ledger.trial_balance(db, upto=p["upto"])
    return result.get("lines", [])


register(Report(
    key="income_statement_report",
    title="Income statement",
    module="Finance",
    purpose="Revenue through to profit for the financial year, with cost of "
            "sales separated out.",
    params=[
        Param("start", "From", "date", default=None,
              help="Defaults to the start of the financial year"),
        Param("upto", "To", "date", default=today),
    ],
    columns=[
        Column("section", "Section", "text"),
        Column("code", "Code", "code"),
        Column("line", "Line", "text"),
        # Deliberately not totalled. These rows carry section subtotals and the
        # accounts that make them up, so a column sum double counts everything
        # and produces a confident, meaningless figure. The statement states its
        # own totals as rows.
        Column("amount", "Amount", "money"),
    ],
    rows=lambda db, p: _income_rows(db, p),
))


def _income_rows(db: Session, p: dict):
    from ...services import statements
    from ...routers.ledger_router import _year_start

    upto = p["upto"]
    start = p.get("start") or _year_start(upto)
    result = statements.income_statement(db, start=start, upto=upto)
    rows = _statement_rows(result["sections"])
    # The figures a reader actually looks for, stated rather than left to be
    # derived from the sections above them.
    for label, value in (
        ("Gross profit", result["gross_profit"]),
        ("Net profit", result["net_profit"]),
    ):
        rows.append({"section": "Result", "line": label, "code": "",
                     "amount": value, "level": "total"})
    return rows


register(Report(
    key="balance_sheet_report",
    title="Balance sheet",
    module="Finance",
    purpose="What the pharmacy owns and owes at a date, split current and "
            "non-current, including the profit earned so far this year.",
    params=[Param("upto", "As at", "date", default=today)],
    columns=[
        Column("section", "Section", "text"),
        Column("code", "Code", "code"),
        Column("line", "Line", "text"),
        # Deliberately not totalled. These rows carry section subtotals and the
        # accounts that make them up, so a column sum double counts everything
        # and produces a confident, meaningless figure. The statement states its
        # own totals as rows.
        Column("amount", "Amount", "money"),
    ],
    rows=lambda db, p: _balance_rows(db, p),
))


def _balance_rows(db: Session, p: dict):
    from ...services import statements
    from ...routers.ledger_router import _year_start

    upto = p["upto"]
    result = statements.balance_sheet(db, upto=upto, year_start=_year_start(upto))
    rows = _statement_rows(result["sections"])
    rows.append({"section": "Check", "line": "Total assets", "code": "",
                 "amount": result["total_assets"], "level": "total"})
    rows.append({"section": "Check", "line": "Liabilities and equity", "code": "",
                 "amount": round(result["total_liabilities"] + result["total_equity"], 2),
                 "level": "total"})
    # Whether it balances travels with the figures. A balance sheet exported
    # without that is a balance sheet nobody can check.
    rows.append({"section": "Check",
                 "line": result["note"], "code": "",
                 "amount": result["difference"], "level": "note"})
    return rows


register(Report(
    key="cash_flow_report",
    title="Cash flow",
    module="Finance",
    purpose="Why the bank balance moved, which profit alone never explains. "
            "Checked against the actual movement on the cash accounts.",
    params=[
        Param("start", "From", "date", default=None,
              help="Defaults to the start of the financial year"),
        Param("upto", "To", "date", default=today),
    ],
    columns=[
        Column("section", "Section", "text"),
        Column("line", "Line", "text"),
        Column("note", "Effect", "text"),
        # Not totalled, for the same reason as the other statements: the rows
        # include their own subtotals.
        Column("amount", "Amount", "money"),
    ],
    rows=lambda db, p: _cash_flow_rows(db, p),
))


def _cash_flow_rows(db: Session, p: dict):
    from ...services import statements
    from ...routers.ledger_router import _year_start

    upto = p["upto"]
    start = p.get("start") or _year_start(upto)
    result = statements.cash_flow(db, start=start, upto=upto)
    rows = []
    for section in result["sections"]:
        for line in section["lines"]:
            rows.append({
                "section": section["heading"],
                "line": line["label"],
                "note": line.get("note", ""),
                "amount": line["amount"],
            })
        rows.append({"section": section["heading"], "line": "Subtotal",
                     "note": "", "amount": section["total"]})
    rows.append({"section": "Cash", "line": "Opening", "note": start.isoformat(),
                 "amount": result["opening_cash"]})
    rows.append({"section": "Cash", "line": "Closing", "note": upto.isoformat(),
                 "amount": result["closing_cash"]})
    rows.append({"section": "Cash", "line": "Reconciliation", "note": result["note"],
                 "amount": result["difference"]})
    return rows


register(Report(
    key="aged_analysis",
    title="Aged analysis",
    module="Finance",
    purpose="How old the money is, by who owes it. A total is nearly useless "
            "on its own; the buckets are the report.",
    params=[
        Param("subledger", "Ledger", "select", default="debtors",
              options=[{"value": "debtors", "label": "Owed to us"},
                       {"value": "creditors", "label": "Owed by us"}]),
        Param("asof", "As at", "date", default=today),
    ],
    columns=[
        Column("name", "Account", "text"),
        Column("current", "Current", "money", total=True),
        Column("d30", "30 days", "money", total=True),
        Column("d60", "60 days", "money", total=True),
        Column("d90", "90 days", "money", total=True),
        Column("d120", "120+ days", "money", total=True),
        Column("total", "Total", "money", total=True),
    ],
    rows=lambda db, p: _aged_rows(db, p),
))


def _aged_rows(db: Session, p: dict):
    from ...services import ledger, reporting

    which = (p.get("subledger") or "debtors").strip() or "debtors"
    try:
        result = reporting.ageing(db, which, asof=p["asof"])
    except ledger.LedgerError as exc:
        # A missing control account is a configuration fault, not an empty
        # report, and saying so beats returning nothing.
        raise ValueError(str(exc))

    keys = {"current": "current", "30 days": "d30", "60 days": "d60",
            "90 days": "d90", "120+ days": "d120"}
    rows = []
    for party in result["parties"]:
        row = {"name": party["name"], "total": party["total"]}
        for label, key in keys.items():
            row[key] = party["buckets"].get(label, 0.0)
        rows.append(row)
    return rows


register(Report(
    key="vat_return",
    title="VAT return",
    module="Finance",
    purpose="The figures a VAT return is filed from, taken from the ledger so "
            "the return agrees with the accounts behind it.",
    params=[Param("period_code", "Trading period", "text",
                  help="e.g. 202608")],
    columns=[
        Column("line", "Line", "text"),
        Column("amount", "Amount", "money", total=False),
    ],
    rows=lambda db, p: _vat_rows(db, p),
))


def _vat_rows(db: Session, p: dict):
    from ...models import TradingPeriod
    from ...services import ledger, reporting

    code = (p.get("period_code") or "").strip()
    if not code:
        # Default to the period the pharmacy is actually trading in, so the
        # report opens with something rather than an empty form.
        period = (db.query(TradingPeriod)
                  .order_by(TradingPeriod.start_date.desc()).first())
        if not period:
            return []
        code = period.code
    try:
        result = reporting.vat_return(db, code)
    except ledger.LedgerError as exc:
        raise ValueError(str(exc))

    return [
        {"line": "Trading period", "amount": None, "text": result["period_name"]},
        {"line": "Turnover excluding VAT", "amount": result["turnover_excluding_vat"]},
        {"line": "Output tax (on sales)", "amount": result["output_tax"]},
        {"line": "Input tax (on purchases)", "amount": result["input_tax"]},
        {"line": result["direction"], "amount": result["payable"]},
    ]


# ------------------------------------------------------- stock, fourth batch

register(Report(
    key="stock_usage_per_item",
    title="Stock usage per item",
    module="Stock",
    purpose="How much of each line moved, in and out, over a period. What a "
            "reorder level should actually be set from.",
    params=[DATE_FROM, DATE_TO],
    columns=[
        Column("product", "Product", "text"),
        Column("received", "Received", "number", total=True),
        Column("sold", "Sold", "number", total=True),
        Column("adjusted", "Adjusted", "number", total=True),
        Column("on_hand", "On hand now", "number", total=True),
        Column("weeks_cover", "Weeks of cover", "number"),
    ],
    rows=lambda db, p: _usage_per_item(db, p),
    drill=lambda row: "/products/" + str(row.get("product_id")),
))


def _usage_per_item(db: Session, p: dict):
    days = max(1, (p["date_to"] - p["date_from"]).days + 1)
    moved = (
        db.query(StockMovement.product_id, StockMovement.movement_type,
                 func.sum(StockMovement.quantity_delta))
        .filter(func.date(StockMovement.created_at) >= p["date_from"])
        .filter(func.date(StockMovement.created_at) <= p["date_to"])
        .group_by(StockMovement.product_id, StockMovement.movement_type)
        .all()
    )
    # Sold is counted off sale lines, received and adjusted off the ledger.
    #
    # They are different records and only one of them survives an import. An
    # invoice import writes sales and deliberately writes no stock movements,
    # because the closing figures it is loaded beside already reflect them. So
    # a pharmacy that brought its history with it had a "Sold" column of
    # zeroes on every line, in the one report whose stated purpose is what a
    # reorder level should be set from.
    sold = units_sold_since(db, p["date_from"], p["date_to"])

    ids = {m[0] for m in moved} | set(sold)
    if not ids:
        return []
    products = {pr.id: pr for pr in db.query(Product).filter(Product.id.in_(ids)).all()}

    def row_for(product_id):
        product = products.get(product_id)
        if not product:
            return None
        return rows.setdefault(product_id, {
            "product_id": product_id, "product": product.name,
            "received": 0, "sold": 0, "adjusted": 0,
            "on_hand": product.quantity_on_hand or 0,
        })

    rows = {}
    for product_id, kind, delta in moved:
        row = row_for(product_id)
        if row is None:
            continue
        amount = int(delta or 0)
        if kind == "receive":
            row["received"] += amount
        elif kind == "sale":
            # Live trading writes one of these per sale. Counting it here as
            # well as off the sale line would double every unit sold since go
            # live, so the ledger's own sale rows are left to the sale lines.
            continue
        else:
            row["adjusted"] += amount

    for product_id, line in sold.items():
        row = row_for(product_id)
        if row is not None:
            row["sold"] = int(line["units"])

    for row in rows.values():
        weekly = row["sold"] / (days / 7) if row["sold"] else 0
        # 999 rather than blank for a line that never sells: it sorts to the end
        # and reads as "effectively forever", which is the truth.
        row["weeks_cover"] = round(row["on_hand"] / weekly, 1) if weekly else 999
    return sorted(rows.values(), key=lambda r: -r["sold"])


register(Report(
    key="min_max_order",
    title="Min to max order report",
    module="Stock",
    purpose="Where each line sits against its reorder level and target, and "
            "what ordering to the target would cost.",
    params=[BRANCH],
    columns=[
        Column("product", "Product", "text"),
        Column("supplier", "Supplier", "text"),
        Column("on_hand", "On hand", "number", total=True),
        Column("minimum", "Minimum", "number"),
        Column("target", "Target", "number"),
        Column("shortfall", "Short by", "number", total=True),
        Column("cost", "Cost to fill", "money", total=True),
    ],
    rows=lambda db, p: _min_max(db, p),
    drill=lambda row: "/products/" + str(row.get("product_id")),
))


def _min_max(db: Session, p: dict):
    suppliers = {s.id: s.name for s in db.query(Supplier).all()}
    rows = []
    for product in db.query(Product).filter(Product.active).all():
        on_hand = product.quantity_on_hand or 0
        minimum = product.reorder_level or 0
        target = minimum + (product.reorder_quantity or 0)
        if on_hand > minimum:
            continue
        shortfall = max(0, target - on_hand)
        rows.append({
            "product_id": product.id,
            "product": product.name,
            "supplier": suppliers.get(product.supplier_id, "(none set)"),
            "on_hand": on_hand,
            "minimum": minimum,
            "target": target,
            "shortfall": shortfall,
            "cost": valuation.at_cost(product, shortfall),
        })
    rows.sort(key=lambda r: (r["supplier"], -r["cost"]))
    return rows


register(Report(
    key="stock_on_order",
    title="Stock on order",
    module="Stock",
    purpose="What has been ordered and not yet arrived. The stock a reorder "
            "decision should account for and usually does not.",
    params=[],
    columns=[
        Column("product", "Product", "text"),
        Column("supplier", "Supplier", "text"),
        Column("order_number", "Order", "code"),
        Column("ordered", "Ordered", "number", total=True),
        Column("received", "Received", "number", total=True),
        Column("outstanding", "Still due", "number", total=True),
        Column("value", "Value", "money", total=True),
        Column("days", "Days since ordered", "number"),
    ],
    rows=lambda db, p: _on_order(db, p),
))


def _on_order(db: Session, p: dict):
    from ...models import PurchaseOrder, PurchaseOrderItem

    suppliers = {s.id: s.name for s in db.query(Supplier).all()}
    orders = (
        db.query(PurchaseOrder)
        .filter(PurchaseOrder.status.in_(("draft", "sent")))
        .all()
    )
    if not orders:
        return []
    order_ids = [o.id for o in orders]
    lines = (
        db.query(PurchaseOrderItem)
        .filter(PurchaseOrderItem.order_id.in_(order_ids))
        .all()
    )
    products = {
        pr.id: pr.name for pr in
        db.query(Product).filter(Product.id.in_({l.product_id for l in lines})).all()
    }
    by_order = {o.id: o for o in orders}

    rows = []
    for line in lines:
        outstanding = (line.quantity_ordered or 0) - (line.quantity_received or 0)
        if outstanding <= 0:
            continue
        order = by_order[line.order_id]
        rows.append({
            "product": products.get(line.product_id, "#" + str(line.product_id)),
            "supplier": suppliers.get(order.supplier_id) or "no supplier set",
            "order_number": order.order_number,
            "ordered": line.quantity_ordered or 0,
            "received": line.quantity_received or 0,
            "outstanding": outstanding,
            "value": round((line.unit_cost or 0) * outstanding, 2),
            "days": (date.today() - order.created_at.date()).days if order.created_at else 0,
        })
    # Oldest first: an order outstanding for six weeks is the one to chase.
    rows.sort(key=lambda r: -r["days"])
    return rows


register(Report(
    key="stock_transfers",
    title="Stock moved between branches",
    module="Stock",
    # WHY IT EXISTS AND WHAT IT MUST NOT BE READ AS - moved off the printed
    # page, where it was three sentences of reasoning above the figures the
    # reader opened the document for. Kept here, because it is all true and
    # the next person to change this report needs it:
    #
    #  Every transfer from one shop to another: what left, what arrived, who
    #  despatched it and who booked it in. A transfer is the one stock
    #  movement with two people and two shelves in it, and until now it
    #  appeared on no report at all, so stock could cross the estate and
    #  leave nothing anybody would look at.
    purpose="Every transfer between shops: what left, what arrived, and who "
            "handled each end.",
    params=[DATE_FROM, DATE_TO],
    step_up=True,
    columns=[
        Column("reference", "Reference", "code"),
        Column("despatched", "Sent", "datetime"),
        Column("from_branch", "From", "text"),
        Column("to_branch", "To", "text"),
        Column("product", "Product", "text"),
        Column("quantity", "Units", "number", total=True),
        Column("status", "Status", "text"),
        Column("despatched_by", "Sent by", "text"),
        Column("received", "Booked in", "datetime"),
        Column("received_by", "Booked in by", "text"),
        Column("hours_in_transit", "Hours in transit", "number"),
        Column("notes", "Note", "text"),
    ],
    rows=lambda db, p: _transfers(db, p),
))


def _transfers(db: Session, p: dict):
    """Transfers despatched in the window, whether or not they arrived.

    Keyed on the despatch rather than the arrival, deliberately: a transfer
    that never arrived is the one worth finding, and keying on receipt would
    hide exactly those.
    """
    rows = (
        db.query(BranchTransfer)
        .filter(func.date(BranchTransfer.despatched_at) >= p["date_from"])
        .filter(func.date(BranchTransfer.despatched_at) <= p["date_to"])
        .order_by(BranchTransfer.despatched_at.desc())
        .all()
    )
    if not rows:
        return []

    branches = {
        b.id: b.name for b in db.query(Branch).filter(Branch.id.in_(
            {t.from_branch_id for t in rows} | {t.to_branch_id for t in rows})).all()
    }
    products = {
        pr.id: pr.name for pr in db.query(Product).filter(
            Product.id.in_({t.product_id for t in rows})).all()
    }
    people = {
        u.id: (u.full_name or u.username) for u in db.query(User).filter(
            User.id.in_({t.despatched_by_id for t in rows if t.despatched_by_id}
                        | {t.received_by_id for t in rows if t.received_by_id})).all()
    }

    out = []
    for t in rows:
        hours = None
        if t.received_at and t.despatched_at:
            hours = round((t.received_at - t.despatched_at).total_seconds() / 3600, 1)
        out.append({
            "reference": t.reference or "",
            "despatched": t.despatched_at,
            "from_branch": branches.get(t.from_branch_id, ""),
            "to_branch": branches.get(t.to_branch_id, ""),
            "product": products.get(t.product_id, ""),
            "quantity": t.quantity or 0,
            # Said in words rather than as the stored token, because "in
            # transit" on a transfer sent three weeks ago is the finding.
            "status": ("Booked in" if t.status == "received"
                       else "Still in transit" if t.status == "despatched"
                       else (t.status or "").replace("_", " ").capitalize()),
            "despatched_by": people.get(t.despatched_by_id, ""),
            "received": t.received_at,
            "received_by": people.get(t.received_by_id, ""),
            "hours_in_transit": hours,
            "notes": t.notes or "",
        })
    return out


register(Report(
    key="hand_adjustments_on_scripts",
    title="Changed by hand while dispensing",
    module="Dispensary",
    # WHY IT EXISTS AND WHAT IT MUST NOT BE READ AS - moved off the printed
    # page, where it was three sentences of reasoning above the figures the
    # reader opened the document for. Kept here, because it is all true and
    # the next person to change this report needs it:
    #
    #  Prices set by hand and shelf counts corrected with a script on
    #  screen, against the script they were done on. The two acts are
    #  recorded in different tables and are the same question to a manager:
    #  what about this dispensing did somebody decide rather than the system
    #  compute, and who was it.
    purpose="Prices set by hand and shelf counts corrected on a script, "
            "against the script they were done on.",
    params=[DATE_FROM, DATE_TO],
    step_up=True,
    columns=[
        Column("date", "When", "datetime"),
        Column("rx_number", "Script", "code"),
        Column("patient", "Patient", "text"),
        Column("what", "What changed", "text"),
        Column("product", "Product", "text"),
        Column("detail", "From, to", "text"),
        Column("by", "By", "text"),
        Column("approved_by", "Approved by", "text"),
        Column("reason", "Reason", "text"),
    ],
    rows=lambda db, p: _hand_adjustments(db, p),
))


def _hand_adjustments(db: Session, p: dict):
    """Both kinds, on one timeline, newest first."""
    out = []

    overrides = [
        (o, o.prescription_id) for o in
        db.query(PriceOverride)
        .filter(PriceOverride.prescription_id.isnot(None))
        .filter(func.date(PriceOverride.created_at) >= p["date_from"])
        .filter(func.date(PriceOverride.created_at) <= p["date_to"])
        .all()
    ]
    moves = (
        db.query(StockMovement)
        .filter(StockMovement.prescription_id.isnot(None))
        .filter(func.date(StockMovement.created_at) >= p["date_from"])
        .filter(func.date(StockMovement.created_at) <= p["date_to"])
        .all()
    )

    rx_ids = ({rx for _, rx in overrides if rx}
              | {m.prescription_id for m in moves if m.prescription_id})
    scripts = {
        r.id: r for r in db.query(Prescription).filter(
            Prescription.id.in_(rx_ids or [0])).all()
    }
    patients = {
        pt.id: f"{pt.first_name} {pt.last_name}".strip()
        for pt in db.query(Patient).filter(Patient.id.in_(
            {r.patient_id for r in scripts.values() if r.patient_id} or [0])).all()
    }
    products = {
        pr.id: pr.name for pr in db.query(Product).filter(Product.id.in_(
            ({o.product_id for o, _ in overrides} | {m.product_id for m in moves}) or [0]
        )).all()
    }
    people = {
        u.id: (u.full_name or u.username) for u in db.query(User).filter(
            User.id.in_(
                ({o.requested_by_id for o, _ in overrides}
                 | {o.approved_by_id for o, _ in overrides if o.approved_by_id}
                 | {m.user_id for m in moves if m.user_id}) or [0])).all()
    }

    def script_of(rx_id):
        rx = scripts.get(rx_id)
        return (rx.rx_number if rx else "",
                patients.get(rx.patient_id, "") if rx else "")

    for o, rx_id in overrides:
        number, who = script_of(rx_id)
        out.append({
            "date": o.created_at,
            "rx_number": number,
            "patient": who,
            "what": ("Claim amount set by hand" if o.kind == "claim"
                     else "Price set by hand"),
            "product": products.get(o.product_id, ""),
            "detail": f"{(o.was or 0):,.2f} to {(o.now or 0):,.2f}"
                      + ("" if o.used_at else ", never reached a sale"),
            "by": people.get(o.requested_by_id, ""),
            "approved_by": people.get(o.approved_by_id, ""),
            "reason": o.reason or "",
        })

    for m in moves:
        number, who = script_of(m.prescription_id)
        delta = m.quantity_delta or 0
        out.append({
            "date": m.created_at,
            "rx_number": number,
            "patient": who,
            "what": "Shelf corrected while dispensing",
            "product": products.get(m.product_id, ""),
            "detail": f"{delta:+,} to {m.balance_after:,} on the shelf",
            "by": people.get(m.user_id, ""),
            "approved_by": "",
            "reason": m.notes or m.reference or "",
        })

    out.sort(key=lambda r: r["date"] or datetime.min, reverse=True)
    return out


register(Report(
    key="stock_write_offs",
    title="Write-offs and adjustments",
    module="Stock",
    purpose="Stock removed without being sold, with who removed it. Shrinkage "
            "is only visible if somebody looks at this.",
    params=[DATE_FROM, DATE_TO],
    step_up=True,
    columns=[
        Column("date", "When", "datetime"),
        Column("product", "Product", "text"),
        Column("delta", "Change", "number", total=True),
        Column("value", "Value at cost", "money", total=True),
        Column("reference", "Reference", "code"),
        Column("user", "By", "text"),
        Column("notes", "Reason", "text"),
    ],
    rows=lambda db, p: _write_offs(db, p),
))


def _write_offs(db: Session, p: dict):
    rows_q = (
        db.query(StockMovement)
        .filter(func.date(StockMovement.created_at) >= p["date_from"])
        .filter(func.date(StockMovement.created_at) <= p["date_to"])
        .filter(StockMovement.movement_type.notin_(("sale", "receive")))
        .order_by(StockMovement.created_at.desc())
        .all()
    )
    if not rows_q:
        return []
    products = {
        pr.id: pr for pr in
        db.query(Product).filter(Product.id.in_({m.product_id for m in rows_q})).all()
    }
    names = {
        u.id: (u.full_name or u.username) for u in
        db.query(User).filter(User.id.in_({m.user_id for m in rows_q if m.user_id})).all()
    }
    out = []
    for m in rows_q:
        product = products.get(m.product_id)
        cost = (product.cost_price if product else 0) or 0
        out.append({
            "date": m.created_at.isoformat(sep=" ", timespec="minutes"),
            "product": product.name if product else "#" + str(m.product_id),
            "delta": m.quantity_delta,
            # Signed, not absolute. abs() valued an opening-stock adjustment as
            # though it were a loss, so the column read 235,000 of shrinkage on a
            # net movement of 332 units: a frightening figure that was wrong.
            "value": round(cost * (m.quantity_delta or 0), 2),
            "reference": m.reference or "",
            "user": names.get(m.user_id) or "not recorded",
            "notes": (m.notes or "")[:120],
        })
    return out


register(Report(
    key="department_stock",
    title="Stock by department",
    module="Stock",
    purpose="Where the money on the shelves actually sits, by category.",
    params=[],
    columns=[
        Column("category", "Department", "text"),
        Column("lines", "Lines", "number", total=True),
        Column("in_stock", "Lines in stock", "number", total=True),
        Column("units", "Units", "number", total=True),
        Column("cost_value", "At cost", "money", total=True),
        Column("share", "Share of stock", "percent"),
    ],
    rows=lambda db, p: _department_stock(db, p),
))


def _department_stock(db: Session, p: dict):
    groups = {}
    for product in db.query(Product).filter(Product.active).all():
        key = (product.category or "uncategorised").replace("_", " ")
        row = groups.setdefault(key, {
            "category": key, "lines": 0, "in_stock": 0, "units": 0, "cost_value": 0.0,
        })
        quantity = product.quantity_on_hand or 0
        row["lines"] += 1
        if quantity > 0:
            row["in_stock"] += 1
            row["units"] += quantity
            row["cost_value"] = round(
                row["cost_value"] + valuation.at_cost(product, quantity), 2)
    total = sum(r["cost_value"] for r in groups.values()) or 1
    rows = []
    for row in groups.values():
        row["share"] = round(row["cost_value"] / total * 100, 1)
        rows.append(row)
    rows.sort(key=lambda r: -r["cost_value"])
    return rows


register(Report(
    key="supplier_price_variance",
    title="Cost price changes",
    module="Stock",
    purpose="Lines whose cost moved on the last receipt, and by how much. What "
            "a supplier increase looks like before it reaches the margin.",
    params=[DATE_FROM, DATE_TO],
    columns=[
        Column("product", "Product", "text"),
        Column("supplier", "Supplier", "text"),
        Column("old_cost", "Was", "money"),
        Column("new_cost", "Now", "money"),
        Column("change", "Change", "money", total=True),
        Column("percent", "Change", "percent"),
        Column("selling", "Selling", "money"),
        Column("margin_now", "Margin now", "percent"),
    ],
    rows=lambda db, p: _price_variance(db, p),
    drill=lambda row: "/products/" + str(row.get("product_id")),
))


def _price_variance(db: Session, p: dict):
    """Compare each batch's landed cost against the product's current cost.

    Batches carry the cost they were received at, so a change between the
    newest batch in the window and the product's own cost price is a supplier
    price movement that has already happened and not yet been priced for.
    """
    batches = (
        db.query(StockBatch)
        .filter(func.date(StockBatch.received_at) >= p["date_from"])
        .filter(func.date(StockBatch.received_at) <= p["date_to"])
        .filter(StockBatch.unit_cost > 0)
        .order_by(StockBatch.received_at.desc())
        .all()
    )
    if not batches:
        return []

    suppliers = {s.id: s.name for s in db.query(Supplier).all()}
    products = {
        pr.id: pr for pr in
        db.query(Product).filter(Product.id.in_({b.product_id for b in batches})).all()
    }
    seen = set()
    rows = []
    for batch in batches:
        if batch.product_id in seen:
            continue
        seen.add(batch.product_id)
        product = products.get(batch.product_id)
        if not product:
            continue
        old = round(product.cost_price or 0, 2)
        new = round(batch.unit_cost or 0, 2)
        if not old or abs(new - old) < 0.005:
            continue
        selling = round(product.unit_price or 0, 2)
        rows.append({
            "product_id": product.id,
            "product": product.name,
            "supplier": suppliers.get(product.supplier_id) or "no supplier set",
            "old_cost": old,
            "new_cost": new,
            "change": round(new - old, 2),
            "percent": round((new - old) / old * 100, 1),
            "selling": selling,
            "margin_now": round((selling - new) / selling * 100, 1) if selling else 0.0,
        })
    rows.sort(key=lambda r: -abs(r["percent"]))
    return rows


# ---------------------------------------------------------- till, second batch

register(Report(
    key="daily_totals",
    title="Daily totals",
    module="Till",
    purpose="One line a day: what was taken, over how many sales, and at what "
            "margin. The report a manager reads first.",
    params=[DATE_FROM, DATE_TO, BRANCH],
    columns=[
        Column("day", "Day", "date"),
        Column("sales", "Sales", "number", total=True),
        Column("items", "Items", "number", total=True),
        Column("takings", "Takings", "money", total=True),
        Column("cost", "Cost", "money", total=True),
        Column("profit", "Gross profit", "money", total=True),
        Column("margin", "Margin", "percent"),
        Column("average", "Average sale", "money"),
        Column("voids", "Voids", "number", total=True),
    ],
    rows=lambda db, p: _daily_totals(db, p),
))


def _daily_totals(db: Session, p: dict):
    day = func.date(Sale.created_at)
    base = (
        db.query(day, func.count(Sale.id), func.sum(Sale.total))
        .filter(day >= p["date_from"]).filter(day <= p["date_to"])
        .filter(Sale.status != "void")
    )
    voided = (
        db.query(day, func.count(Sale.id))
        .filter(day >= p["date_from"]).filter(day <= p["date_to"])
        .filter(Sale.status == "void")
    )
    lines = (
        db.query(day, func.sum(SaleItem.quantity),
                 func.sum(line_cost() * SaleItem.quantity))
        .join(Sale, Sale.id == SaleItem.sale_id)
        .join(Product, Product.id == SaleItem.product_id)
        .filter(day >= p["date_from"]).filter(day <= p["date_to"])
        .filter(Sale.status != "void")
    )
    if p.get("branch_id"):
        branch = int(p["branch_id"])
        base = base.filter(Sale.branch_id == branch)
        voided = voided.filter(Sale.branch_id == branch)
        lines = lines.filter(Sale.branch_id == branch)

    rows = {}
    for d, count, total in base.group_by(day).all():
        rows[str(d)] = {
            "day": str(d), "sales": int(count or 0),
            "takings": round(float(total or 0), 2),
            "items": 0, "cost": 0.0, "voids": 0,
        }
    for d, quantity, cost in lines.group_by(day).all():
        row = rows.get(str(d))
        if row:
            row["items"] = int(quantity or 0)
            row["cost"] = round(float(cost or 0), 2)
    for d, count in voided.group_by(day).all():
        row = rows.setdefault(str(d), {
            "day": str(d), "sales": 0, "takings": 0.0, "items": 0, "cost": 0.0, "voids": 0,
        })
        row["voids"] = int(count or 0)

    out = []
    for row in rows.values():
        row["profit"] = round(row["takings"] - row["cost"], 2)
        row["margin"] = round(row["profit"] / row["takings"] * 100, 1) if row["takings"] else 0.0
        row["average"] = round(row["takings"] / row["sales"], 2) if row["sales"] else 0.0
        out.append(row)
    out.sort(key=lambda r: r["day"], reverse=True)
    return out


register(Report(
    key="monthly_summary",
    title="Monthly sales summary",
    module="Till",
    purpose="Month against month, with the trend. Where a quiet season shows "
            "up as a season rather than as a bad week.",
    params=[
        Param("months", "Months back", "text", default="12"),
        BRANCH,
    ],
    columns=[
        Column("month", "Month", "text"),
        Column("sales", "Sales", "number", total=True),
        Column("takings", "Takings", "money", total=True),
        Column("average", "Average sale", "money"),
        Column("change", "vs previous", "percent"),
    ],
    rows=lambda db, p: _monthly(db, p),
))


def _monthly(db: Session, p: dict):
    try:
        months = max(1, min(int(p.get("months") or 12), 60))
    except (TypeError, ValueError):
        months = 12
    # Roughly, then trimmed: a month is not a fixed number of days and the
    # report only needs a floor to filter from.
    since = date.today() - timedelta(days=months * 31)

    query = (
        db.query(Sale.created_at, Sale.total)
        .filter(func.date(Sale.created_at) >= since)
        .filter(Sale.status != "void")
    )
    if p.get("branch_id"):
        query = query.filter(Sale.branch_id == int(p["branch_id"]))

    buckets = {}
    for created, total in query.all():
        key = created.strftime("%Y-%m")
        row = buckets.setdefault(key, {"month": key, "sales": 0, "takings": 0.0})
        row["sales"] += 1
        row["takings"] = round(row["takings"] + float(total or 0), 2)

    ordered = sorted(buckets.values(), key=lambda r: r["month"])
    ordered = ordered[-months:]
    for i, row in enumerate(ordered):
        row["average"] = round(row["takings"] / row["sales"], 2) if row["sales"] else 0.0
        previous = ordered[i - 1]["takings"] if i else 0
        row["change"] = round((row["takings"] - previous) / previous * 100, 1) if previous else 0.0
    ordered.reverse()
    return ordered


register(Report(
    key="tender_register",
    title="Tender detail register",
    module="Till",
    purpose="Every payment of one kind, individually. What a cash-up is checked "
            "against when a figure is disputed.",
    params=[
        # Cash, not card. This defaulted to card and there were no card
        # tenders at all, so the register opened empty while ninety-eight
        # tenders sat behind it -- and widening the dates cannot help, because
        # the parameter that is wrong is not a date. The purpose names the
        # right default itself: what a cash-up is checked against when a
        # figure is disputed, and a cash-up is disputed over cash.
        Param("method", "Tender", "select", default="cash",
              options=[{"value": m, "label": l} for m, l in
                       (("cash", "Cash"), ("card", "Card"),
                        ("mobile_money", "Mobile money"), ("medical_aid", "Medical aid"),
                        ("voucher", "Voucher"), ("cheque", "Cheque"),
                        ("direct", "Direct deposit"))]),
        DATE_FROM, DATE_TO,
    ],
    columns=[
        Column("date", "When", "datetime"),
        Column("sale_number", "Sale", "code"),
        Column("cashier", "Cashier", "text"),
        Column("currency", "Currency", "text"),
        Column("amount", "Amount", "money", total=True),
        Column("in_base", "In base", "money", total=True),
        Column("reference", "Reference", "code"),
    ],
    rows=lambda db, p: _tender_register(db, p),
))


def _tender_register(db: Session, p: dict):
    method = (p.get("method") or "card").strip() or "card"
    rows_q = (
        db.query(SaleTender, Sale)
        .join(Sale, Sale.id == SaleTender.sale_id)
        .filter(SaleTender.method == method)
        .filter(func.date(Sale.created_at) >= p["date_from"])
        .filter(func.date(Sale.created_at) <= p["date_to"])
        .order_by(Sale.created_at.desc())
        .all()
    )
    if not rows_q:
        return []
    names = {
        u.id: (u.full_name or u.username) for u in
        db.query(User).filter(User.id.in_(
            {s.settled_by_id or s.cashier_id for _t, s in rows_q
             if (s.settled_by_id or s.cashier_id)})).all()
    }
    return [
        {
            "date": sale.created_at.isoformat(sep=" ", timespec="minutes"),
            "sale_number": sale.sale_number or ("#" + str(sale.id)),
            "cashier": names.get(sale.settled_by_id or sale.cashier_id) or "not recorded",
            "currency": tender.currency_code or "",
            "amount": round(tender.amount or 0, 2),
            "in_base": round(tender.amount_in_base or 0, 2),
            "reference": tender.reference or "",
        }
        for tender, sale in rows_q
    ]


register(Report(
    key="price_overrides",
    title="Price overrides",
    module="Till",
    # WHY IT EXISTS AND WHAT IT MUST NOT BE READ AS - moved off the printed
    # page, where it was three sentences of reasoning above the figures the
    # reader opened the document for. Kept here, because it is all true and
    # the next person to change this report needs it:
    #
    #  Discounting is only visible if somebody looks. Including the ones
    #  that were authorised and then never reached a sale.
    purpose="Where a price was set by hand instead of taken off the shelf, "
            "who typed it and who signed for it.",
    params=[DATE_FROM, DATE_TO],
    step_up=True,
    columns=[
        Column("date", "When", "datetime"),
        Column("sale_number", "Sale", "code"),
        # WHICH SHOP. A group reads this report per branch or not at all: "who
        # is discounting" has a different answer in every shop, and a branch
        # manager handed the group's list cannot act on any of it.
        Column("branch", "Shop", "text"),
        Column("product", "Product", "text"),
        Column("shelf_price", "Shelf", "money"),
        Column("sold_at", "Sold at", "money"),
        Column("difference", "Difference", "money", total=True),
        Column("percent", "Discount", "percent"),
        Column("cashier", "Set by", "text"),
        Column("approved_by", "Approved by", "text"),
        Column("reason", "Reason", "text"),
    ],
    rows=lambda db, p: _overrides(db, p),
))


def _shop(db: Session, branch_id: int | None) -> str:
    """The shop's name, or words saying why there is none.

    Never a dash. A row written before this table knew about branches has no
    shop and should say so, because "older than the question" and "nobody
    recorded it" are different facts and only one of them is worth chasing.
    """
    if not branch_id:
        return "no shop recorded"
    from ...models import Branch
    row = db.get(Branch, int(branch_id))
    return (row.name or row.code or f"branch {branch_id}") if row else         f"branch {branch_id}, which is no longer on file"


def _overrides(db: Session, p: dict):
    """Every hand-set price in the window, from two places that both count.

    The authorised ones are rows of their own — they carry who approved them and
    why, and they are here whether or not a sale ever followed, because an
    override somebody got a password for and then abandoned is the interesting
    one.

    The till's own lines are still found by comparing what was charged against
    the shelf, because a cashier editing a line there writes no such row. That
    comparison must use the same divisor the line was billed on: a dispensary
    line is priced per UNIT and the catalogue price is per PACK, so comparing
    the two called every line of every multi-pack medicine a discount of
    ninety-something percent. Dispensary lines are left to the rows above.
    """
    out = []
    seen_sale_items = set()

    authorised = (
        db.query(PriceOverride)
        .filter(func.date(PriceOverride.created_at) >= p["date_from"])
        .filter(func.date(PriceOverride.created_at) <= p["date_to"])
        .order_by(PriceOverride.created_at.desc())
        .all()
    )
    sales = {}
    if authorised:
        sale_item_ids = {r.sale_item_id for r in authorised if r.sale_item_id}
        if sale_item_ids:
            sales = {
                si.id: sale for si, sale in
                db.query(SaleItem, Sale).join(Sale, Sale.id == SaleItem.sale_id)
                .filter(SaleItem.id.in_(sale_item_ids)).all()
            }
    for row in authorised:
        sale = sales.get(row.sale_item_id) if row.sale_item_id else None
        if sale is not None and sale.status == "void":
            continue
        if row.sale_item_id:
            seen_sale_items.add(row.sale_item_id)
        was = round(row.was or 0.0, 2)
        now = round(row.now or 0.0, 2)
        quantity = row.quantity or 1
        out.append({
            "date": row.created_at.isoformat(sep=" ", timespec="minutes"),
            "sale_number": (sale.sale_number or ("#" + str(sale.id))) if sale
                           else "not sold",
            "product": row.product.name if row.product else "not on file",
            "shelf_price": was,
            "sold_at": now,
            "difference": round((now - was) * quantity, 2),
            "percent": round((now - was) / was * 100, 1) if was else 0.0,
            "cashier": (row.requested_by.full_name or row.requested_by.username)
                       if row.requested_by else "not recorded",
            "approved_by": (row.approved_by.full_name or row.approved_by.username)
                           if row.approved_by else "nobody approved it",
            "reason": row.reason or "",
            "branch": _shop(db, row.branch_id),
        })

    # Till lines: sold for something other than the pack price, with no row of
    # their own. Dispensary lines are excluded — they are priced per unit and
    # would every one of them look like a discount.
    rows_q = (
        db.query(SaleItem, Sale, Product)
        .join(Sale, Sale.id == SaleItem.sale_id)
        .join(Product, Product.id == SaleItem.product_id)
        .filter(func.date(Sale.created_at) >= p["date_from"])
        .filter(func.date(Sale.created_at) <= p["date_to"])
        .filter(Sale.status != "void")
        .filter(SaleItem.prescription_item_id.is_(None))
        .filter(SaleItem.unit_price != Product.unit_price)
        .order_by(Sale.created_at.desc())
        .all()
    )
    names = {
        u.id: (u.full_name or u.username) for u in
        db.query(User).filter(User.id.in_(
            {s.settled_by_id or s.cashier_id for _i, s, _p in rows_q
             if (s.settled_by_id or s.cashier_id)} or {0})).all()
    } if rows_q else {}
    for item, sale, product in rows_q:
        if item.id in seen_sale_items:
            continue
        shelf = round(product.unit_price or 0, 2)
        sold = round(item.unit_price or 0, 2)
        quantity = item.quantity or 0
        out.append({
            "date": sale.created_at.isoformat(sep=" ", timespec="minutes"),
            "sale_number": sale.sale_number or ("#" + str(sale.id)),
            "product": product.name,
            "shelf_price": shelf,
            "sold_at": sold,
            "difference": round((sold - shelf) * quantity, 2),
            "percent": round((sold - shelf) / shelf * 100, 1) if shelf else 0.0,
            "cashier": names.get(sale.settled_by_id or sale.cashier_id) or "not recorded",
            "approved_by": "no override on record",
            "reason": "no reason recorded",
            "branch": _shop(db, sale.branch_id),
        })

    out.sort(key=lambda r: r["difference"])
    return out


#: What each drawer reason is called on a screen. The code is an enumeration
#: so that openings can be COUNTED; these are what a person reads instead.
NO_SALE_WORDS = {
    "no_sale": "making change, or putting a float back",
    "sale": "a sale asked for it",
}


register(Report(
    key="no_sales",
    title="No-sales (drawer opened without a sale)",
    module="Till",
    # WHY IT EXISTS AND WHAT IT MUST NOT BE READ AS - moved off the printed
    # page, where it was three sentences of reasoning above the figures the
    # reader opened the document for. Kept here, because it is all true and
    # the next person to change this report needs it:
    #
    #  Every time a drawer came open with no sale behind it: which till, who
    #  asked, and what they said it was for. The oldest hole in retail is
    #  open the drawer, take a note, close it - and this is the only record
    #  that it happened.
    purpose="Every time a drawer came open with no sale behind it: which "
            "till, who asked, and what for.",
    params=[DATE_FROM, DATE_TO],
    # A shrinkage control is read by somebody checking up on a counter, which
    # is the same reason the voids report asks for a second person.
    step_up=True,
    columns=[
        Column("date", "When", "datetime"),
        Column("branch", "Shop", "text"),
        Column("till", "Till", "code"),
        Column("run", "Run", "number"),
        Column("cashier", "Opened by", "text"),
        Column("what_for", "Said it was for", "text"),
        Column("note", "Note", "text"),
        Column("reached_the_till", "Drawer", "text"),
    ],
    rows=lambda db, p: _no_sales(db, p),
))


def _no_sales(db: Session, p: dict):
    """Drawer openings with no sale behind them, newest first.

    THE COUNT IS THE POINT, which is why the person and the shop are columns
    rather than something to join for. "Opened eleven times without a sale,
    nine of them by one person, on the day the drawer was forty short" is a
    sentence somebody can act on; eleven rows with a user id on them is not.
    The universal person filter reads the Opened by column, so narrowing to
    one cashier is typing their name.

    A row whose pulse never reached a printer is kept and SAID SO rather than
    dropped. The drawer did not physically open, so it is not a cash control
    question - but somebody pressed the button, and a no-sale button being
    pressed at a till with no roll configured is worth seeing once.
    """
    from ...models import Branch, DrawerOpening, Shift

    rows = (
        db.query(DrawerOpening)
        .filter(func.date(DrawerOpening.created_at) >= p["date_from"])
        .filter(func.date(DrawerOpening.created_at) <= p["date_to"])
        .order_by(DrawerOpening.created_at.desc())
        .all()
    )
    if not rows:
        return []

    shifts = {s.id: s for s in db.query(Shift).filter(
        Shift.id.in_({r.shift_id for r in rows if r.shift_id} or {0})).all()}
    people = {u.id: (u.full_name or u.username) for u in db.query(User).filter(
        User.id.in_({r.user_id for r in rows if r.user_id} or {0})).all()}
    shops = {b.id: (b.name or b.code) for b in db.query(Branch).filter(
        Branch.id.in_({r.branch_id for r in rows if r.branch_id} or {0})).all()}

    out = []
    for row in rows:
        shift = shifts.get(row.shift_id)
        out.append({
            "date": row.created_at.isoformat(sep=" ", timespec="minutes")
                    if row.created_at else "not recorded",
            "branch": shops.get(row.branch_id) or "no shop recorded",
            "till": (shift.till_no or "not recorded") if shift else
                    "no shift open at the time",
            "run": (shift.run_number or 0) if shift else 0,
            "cashier": people.get(row.user_id) or "not recorded",
            # The reason code is an enumeration precisely so it can be
            # counted; shown in words because nobody reads "no_sale".
            "what_for": NO_SALE_WORDS.get(row.reason or "",
                                          row.reason or "not recorded"),
            "note": row.note or "nothing written down",
            "reached_the_till": ("the drawer opened" if row.opened else
                                 "the pulse did not reach a printer"),
        })
    return out


register(Report(
    key="audit_log",
    title="Audit log",
    module="Till",
    purpose="Who did what, and whether it worked. The record that answers a "
            "question about an action nobody admits to.",
    params=[
        # A week rather than the month every other report defaults to. This log
        # takes an entry per request, so a month of it is tens of thousands of
        # rows — enough that the browser gives up before the answer arrives, and
        # a report nobody can wait for is a report nobody has. The window is a
        # default and not a cap: widen it and the total widens with it.
        Param("date_from", "From", "date", default=days_ago(7)),
        DATE_TO,
        Param("user", "User", "text", help="username, or leave blank for all"),
        Param("failures_only", "Failures only", "bool", default=False),
    ],
    step_up=True,
    columns=[
        Column("date", "When", "datetime"),
        Column("username", "User", "text"),
        Column("action", "Action", "text"),
        Column("summary", "Detail", "text"),
        Column("status_code", "Result", "number"),
        Column("ip_address", "From", "code"),
    ],
    rows=lambda db, p: _audit(db, p, 0, 200),
    paged_rows=lambda db, p, offset, limit: _audit_page(db, p, offset, limit),
))


def _audit_query(db: Session, p: dict):
    from ...models import AuditLog

    query = (
        db.query(AuditLog)
        .filter(func.date(AuditLog.created_at) >= p["date_from"])
        .filter(func.date(AuditLog.created_at) <= p["date_to"])
    )
    if p.get("user"):
        query = query.filter(AuditLog.username.ilike("%" + str(p["user"]) + "%"))
    if p.get("failures_only"):
        # Anything the server refused. A log filtered to failures is how a
        # question about a refused action gets answered in one screen.
        query = query.filter(AuditLog.status_code >= 400)
    return query.order_by(AuditLog.created_at.desc())


def _audit_shape(rows):
    return [
        {
            "date": a.created_at.isoformat(sep=" ", timespec="minutes"),
            "username": a.username or "no username",
            "action": a.action or "",
            "summary": (a.summary or a.path or "")[:140],
            "status_code": a.status_code,
            "ip_address": a.ip_address or "",
        }
        for a in rows
    ]


def _audit_page(db: Session, p: dict, offset: int, limit: int):
    """Count and one page, both in the database.

    The count is a separate query rather than len() of the rows, for the reason
    this engine keeps insisting on: a page that reports its own length as the
    total looks complete and is not.
    """
    query = _audit_query(db, p)
    total = query.order_by(None).count()
    return total, _audit_shape(query.offset(offset).limit(limit).all())


def _audit(db: Session, p: dict, offset: int = 0, limit: int = 200):
    return _audit_shape(_audit_query(db, p).offset(offset).limit(limit).all())


register(Report(
    key="quotes",
    title="Quotes",
    module="Till",
    purpose="Every quote and what became of it. The ones still open are work "
            "that has been done and not yet paid for.",
    params=[DATE_FROM, DATE_TO],
    columns=[
        Column("date", "Raised", "date"),
        Column("quote_number", "Quote", "code"),
        Column("status", "Status", "text"),
        Column("total", "Value", "money", total=True),
        Column("valid_until", "Valid until", "date"),
        Column("days_open", "Days open", "number"),
        Column("raised_by", "Raised by", "text"),
    ],
    rows=lambda db, p: _quotes(db, p),
))


def _quotes(db: Session, p: dict):
    from ...models import Quote

    rows_q = (
        db.query(Quote)
        .filter(func.date(Quote.created_at) >= p["date_from"])
        .filter(func.date(Quote.created_at) <= p["date_to"])
        .order_by(Quote.created_at.desc())
        .all()
    )
    if not rows_q:
        return []
    names = {
        u.id: (u.full_name or u.username) for u in
        db.query(User).filter(User.id.in_({q.created_by_id for q in rows_q if q.created_by_id})).all()
    }
    today_ = date.today()
    return [
        {
            "date": q.created_at.date().isoformat() if q.created_at else "",
            "quote_number": q.quote_number,
            "status": q.status or "",
            "total": round(q.total or 0, 2),
            "valid_until": q.valid_until.isoformat() if q.valid_until else "",
            # Days open stops at the decision, so a quote settled last month is
            # not still ageing.
            "days_open": ((q.decided_at.date() if q.decided_at else today_)
                          - q.created_at.date()).days if q.created_at else 0,
            "raised_by": names.get(q.created_by_id) or "not recorded",
        }
        for q in rows_q
    ]


# ------------------------------------------------- dispensary, second batch

register(Report(
    key="script_analysis",
    title="Script analysis",
    module="Dispensary",
    purpose="Scripts dispensed by day, with how many were repeats. The shape "
            "of the dispensary's work rather than its total.",
    params=[DATE_FROM, DATE_TO],
    columns=[
        Column("day", "Day", "date"),
        Column("scripts", "Scripts", "number", total=True),
        Column("items", "Items", "number", total=True),
        Column("repeats", "Of which repeats", "number", total=True),
        Column("controlled", f"Of which {schedule_policy.range_for(5, 6)}",
               "number", total=True),
        Column("value", "Value", "money", total=True),
    ],
    rows=lambda db, p: _script_analysis(db, p),
))


def _script_analysis(db: Session, p: dict):
    rows_q = (
        db.query(Dispensing, PrescriptionItem, Product, Prescription)
        .join(PrescriptionItem, Dispensing.prescription_item_id == PrescriptionItem.id)
        .join(Product, PrescriptionItem.product_id == Product.id)
        .join(Prescription, PrescriptionItem.prescription_id == Prescription.id)
        .filter(func.date(Dispensing.dispensed_at) >= p["date_from"])
        .filter(func.date(Dispensing.dispensed_at) <= p["date_to"])
        .all()
    )
    days = {}
    seen_scripts = {}
    for dispensing, item, product, script in rows_q:
        key = dispensing.dispensed_at.date().isoformat()
        row = days.setdefault(key, {
            "day": key, "scripts": 0, "items": 0,
            "repeats": 0, "controlled": 0, "value": 0.0,
        })
        # A script with four items is one script, not four. Counting items as
        # scripts is the usual way this report ends up quadrupling itself.
        scripts_today = seen_scripts.setdefault(key, set())
        if script.id not in scripts_today:
            scripts_today.add(script.id)
            row["scripts"] += 1
        row["items"] += 1
        if dispensing.is_repeat:
            row["repeats"] += 1
        if (product.schedule or 0) >= 5:
            row["controlled"] += 1
        row["value"] = round(
            row["value"] + valuation.at_retail(product, dispensing.quantity or 0), 2)
    out = sorted(days.values(), key=lambda r: r["day"], reverse=True)
    return out


register(Report(
    key="prescriber_activity",
    title="Prescribers",
    module="Dispensary",
    purpose="Which doctors send work, and what they prescribe. The list a "
            "pharmacy should know and rarely has in one place.",
    params=[DATE_FROM, DATE_TO],
    columns=[
        Column("doctor", "Prescriber", "text"),
        Column("practice", "Practice no.", "code"),
        Column("scripts", "Scripts", "number", total=True),
        Column("items", "Items", "number", total=True),
        Column("patients", "Patients", "number", total=True),
        Column("value", "Value", "money", total=True),
    ],
    rows=lambda db, p: _prescribers(db, p),
))


def _prescribers(db: Session, p: dict):
    from ...models import Doctor

    rows_q = (
        db.query(Dispensing, PrescriptionItem, Product, Prescription)
        .join(PrescriptionItem, Dispensing.prescription_item_id == PrescriptionItem.id)
        .join(Product, PrescriptionItem.product_id == Product.id)
        .join(Prescription, PrescriptionItem.prescription_id == Prescription.id)
        .filter(func.date(Dispensing.dispensed_at) >= p["date_from"])
        .filter(func.date(Dispensing.dispensed_at) <= p["date_to"])
        .all()
    )
    if not rows_q:
        return []
    doctors = {
        d.id: d for d in
        db.query(Doctor).filter(
            Doctor.id.in_({s.doctor_id for _d, _i, _p, s in rows_q if s.doctor_id})).all()
    }
    groups = {}
    for dispensing, item, product, script in rows_q:
        key = script.doctor_id or 0
        doctor = doctors.get(key)
        row = groups.setdefault(key, {
            "doctor": doctor.name if doctor else "(not recorded)",
            "practice": doctor.practice_number if doctor else "",
            "scripts": set(), "items": 0, "patients": set(), "value": 0.0,
        })
        row["scripts"].add(script.id)
        row["patients"].add(script.patient_id)
        row["items"] += 1
        row["value"] = round(
            row["value"] + valuation.at_retail(product, dispensing.quantity or 0), 2)
    out = []
    for row in groups.values():
        row["scripts"] = len(row["scripts"])
        row["patients"] = len(row["patients"])
        out.append(row)
    out.sort(key=lambda r: -r["value"])
    return out


register(Report(
    key="dispensing_holds",
    title="Dispensing holds",
    module="Dispensary",
    purpose="Every script put on hold in the period: why, who held it, who "
            "released it, and how long it waited. The ones still held are the "
            "patients still waiting.",
    params=[DATE_FROM, DATE_TO],
    columns=[
        Column("placed_at", "Held", "datetime"),
        Column("rx_number", "Script", "code"),
        Column("patient", "Patient", "text"),
        Column("reason", "Reason", "text"),
        Column("placed_by", "Held by", "text"),
        Column("cleared_at", "Released", "datetime"),
        Column("cleared_by", "Released by", "text"),
        Column("hours_held", "Hours held", "number"),
        Column("status", "Status", "text"),
    ],
    rows=lambda db, p: _dispensing_holds(db, p),
))


def _dispensing_holds(db: Session, p: dict):
    """CareXpress To-Be blueprint §8: hold duration tracked and reported."""
    from ...models import PrescriptionHold
    from ..holds import REASONS, hours_held

    held = (
        db.query(PrescriptionHold, Prescription)
        .join(Prescription, PrescriptionHold.prescription_id == Prescription.id)
        .filter(func.date(PrescriptionHold.placed_at) >= p["date_from"])
        .filter(func.date(PrescriptionHold.placed_at) <= p["date_to"])
        .order_by(PrescriptionHold.placed_at.desc())
        .all()
    )
    if not held:
        return []
    patients = {
        pt.id: f"{pt.first_name} {pt.last_name}".strip() for pt in
        db.query(Patient).filter(
            Patient.id.in_({rx.patient_id for _h, rx in held if rx.patient_id})).all()
    }
    user_ids = {h.placed_by_id for h, _rx in held} | {h.cleared_by_id for h, _rx in held if h.cleared_by_id}
    users = {u.id: (u.full_name or u.username) for u in
             db.query(User).filter(User.id.in_(user_ids)).all()}
    return [{
        "placed_at": h.placed_at,
        "rx_number": rx.rx_number or f"#{rx.id}",
        "patient": patients.get(rx.patient_id) or "no patient on the script",
        "reason": REASONS.get(h.reason_code, h.reason_code),
        "placed_by": users.get(h.placed_by_id, ""),
        "cleared_at": h.cleared_at,
        "cleared_by": users.get(h.cleared_by_id, "") if h.cleared_by_id else "",
        "hours_held": hours_held(h),
        "status": "Released" if h.cleared_at else "Still held",
    } for h, rx in held]


register(Report(
    key="script_book",
    title="Script book",
    module="Dispensary",
    purpose="Every script dispensed, in order, with who wrote it and who "
            "dispensed it. The chronological record.",
    params=[DATE_FROM, DATE_TO],
    columns=[
        Column("date", "When", "datetime"),
        Column("rx_number", "Script", "code"),
        Column("patient", "Patient", "text"),
        Column("product", "Item", "text"),
        Column("quantity", "Qty", "number", total=True),
        Column("repeat", "Repeat", "text"),
        Column("prescriber", "Prescriber", "text"),
        Column("dispenser", "Dispensed by", "text"),
        # How it reached them, how it was paid for, whether anybody signed at
        # the door and what they thought of it. Four facts this record could
        # not answer, and the four a claim or a complaint is argued from.
        Column("how", "How supplied", "text"),
        Column("paid", "Paid by", "text"),
        Column("signed", "Signed for", "text"),
        Column("rating", "Rated", "text"),
    ],
    rows=lambda db, p: _script_book(db, p),
))


def _script_book(db: Session, p: dict):
    from ...models import Doctor

    rows_q = (
        db.query(Dispensing, PrescriptionItem, Product, Prescription)
        .join(PrescriptionItem, Dispensing.prescription_item_id == PrescriptionItem.id)
        .join(Product, PrescriptionItem.product_id == Product.id)
        .join(Prescription, PrescriptionItem.prescription_id == Prescription.id)
        .filter(func.date(Dispensing.dispensed_at) >= p["date_from"])
        .filter(func.date(Dispensing.dispensed_at) <= p["date_to"])
        .order_by(Dispensing.dispensed_at.desc())
        .all()
    )
    if not rows_q:
        return []
    doctors = {d.id: d.name for d in db.query(Doctor).all()}
    patients = {
        pt.id: (pt.first_name + " " + pt.last_name).strip() for pt in
        db.query(Patient).filter(
            Patient.id.in_({s.patient_id for _d, _i, _p, s in rows_q if s.patient_id})).all()
    }
    users = {
        u.id: (u.full_name or u.username) for u in
        db.query(User).filter(
            User.id.in_({d.dispensed_by_id for d, _i, _p, _s in rows_q if d.dispensed_by_id})).all()
    }
    # Which of these were signed for at the door. One query for the whole
    # report rather than one per row, and only whether there is a signature:
    # the mark itself is shown on the waybill's own screen.
    from ...models import Waybill
    sale_ids = {d.sale_id for d, _i, _p, _s in rows_q if d.sale_id}
    signed = {sid for (sid,) in
              db.query(Waybill.sale_id)
              .filter(Waybill.sale_id.in_(sale_ids or [0]),
                      Waybill.signature != "").all()}

    return [
        {
            "date": d.dispensed_at.isoformat(sep=" ", timespec="minutes"),
            "rx_number": script.rx_number or ("#" + str(script.id)),
            # Named rather than dashed. A dash in a column is a reader
            # wondering whether the software lost it or nobody filled it in.
            "patient": patients.get(script.patient_id, "") or "Walk-in",
            "product": product.name,
            "quantity": d.quantity or 0,
            "repeat": "Repeat" if d.is_repeat else "",
            "prescriber": doctors.get(script.doctor_id, "") or "Not recorded",
            "dispenser": users.get(d.dispensed_by_id, "") or "Not recorded",
            "how": supply_facts.SUPPLY_SAID.get(d.supply_type or "",
                                                "Not recorded"),
            "paid": supply_facts.PAYMENT_SAID.get(d.payment_type or "",
                                                  "No sale"),
            "signed": "Signed" if d.sale_id in signed else "",
            "rating": f"{d.rating} of 5" if d.rating else "",
        }
        for d, item, product, script in rows_q
    ]


register(Report(
    key="how_it_reaches_people",
    title="How medicine reaches people",
    module="Dispensary",
    purpose="Counter, will-call shelf or delivery — how much of each, what it "
            "is worth, how it was paid for, and what the patients said. The "
            "report behind 'is delivery worth doing'.",
    params=[DATE_FROM, DATE_TO],
    columns=[
        Column("how", "How supplied", "text"),
        Column("paid", "Paid by", "text"),
        Column("items", "Items", "number", total=True),
        Column("value", "Value", "money", total=True),
        Column("signed", "Signed for", "number", total=True),
        Column("rated", "Rated", "number", total=True),
        Column("average", "Average rating", "text"),
    ],
    rows=lambda db, p: _how_it_reaches_people(db, p),
))


def _how_it_reaches_people(db: Session, p: dict):
    """Grouped by how it got there and how it was paid for.

    Two dimensions rather than one, because the pair is the question: cash at
    the counter and cash at the door are different risks, and a pharmacy
    deciding whether to keep running a delivery round needs to see what the
    round is worth beside what it collected and what people thought of it.
    """
    from ...models import Waybill

    rows_q = (
        db.query(Dispensing, PrescriptionItem, Product)
        .join(PrescriptionItem, Dispensing.prescription_item_id == PrescriptionItem.id)
        .join(Product, PrescriptionItem.product_id == Product.id)
        .filter(func.date(Dispensing.dispensed_at) >= p["date_from"])
        .filter(func.date(Dispensing.dispensed_at) <= p["date_to"])
        .all()
    )
    if not rows_q:
        return []

    sale_ids = {d.sale_id for d, _i, _p in rows_q if d.sale_id}
    signed = {sid for (sid,) in
              db.query(Waybill.sale_id)
              .filter(Waybill.sale_id.in_(sale_ids or [0]),
                      Waybill.signature != "").all()}

    groups: dict[tuple, dict] = {}
    for d, item, product in rows_q:
        key = (d.supply_type or "", d.payment_type or "")
        row = groups.setdefault(key, {
            "how": supply_facts.SUPPLY_SAID.get(key[0], "Not recorded"),
            "paid": supply_facts.PAYMENT_SAID.get(key[1], "No sale"),
            "items": 0, "value": 0.0, "signed": 0, "rated": 0,
            "_stars": 0,
        })
        row["items"] += 1
        row["value"] = round(
            row["value"] + valuation.at_retail(product, d.quantity or 0), 2)
        if d.sale_id in signed:
            row["signed"] += 1
        if d.rating:
            row["rated"] += 1
            row["_stars"] += int(d.rating)

    out = []
    for row in groups.values():
        stars = row.pop("_stars")
        # Nought ratings is "nobody has said", which is a different fact from
        # a low score and is never printed as 0.0 out of 5.
        row["average"] = (f"{stars / row['rated']:.1f} of 5" if row["rated"]
                          else "Nobody has said")
        out.append(row)
    out.sort(key=lambda r: r["items"], reverse=True)
    return out


register(Report(
    key="generic_substitution",
    title="Generic substitution",
    module="Dispensary",
    purpose="How often a molecule was dispensed as a generic rather than the "
            "originator. Margin and adherence both live here.",
    params=[DATE_FROM, DATE_TO],
    columns=[
        Column("ingredient", "Active ingredient", "text"),
        Column("brands", "Products used", "number"),
        Column("items", "Items", "number", total=True),
        Column("cheapest", "Cheapest", "money"),
        Column("dearest", "Dearest", "money"),
        Column("spread", "Spread", "percent"),
    ],
    rows=lambda db, p: _substitution(db, p),
))


def _substitution(db: Session, p: dict):
    rows_q = (
        db.query(Dispensing, Product)
        .join(PrescriptionItem, Dispensing.prescription_item_id == PrescriptionItem.id)
        .join(Product, PrescriptionItem.product_id == Product.id)
        .filter(func.date(Dispensing.dispensed_at) >= p["date_from"])
        .filter(func.date(Dispensing.dispensed_at) <= p["date_to"])
        .filter(Product.active_ingredient != "")
        .all()
    )
    groups = {}
    for dispensing, product in rows_q:
        key = product.active_ingredient
        row = groups.setdefault(key, {
            "ingredient": key, "items": 0, "_prices": [], "_products": set(),
        })
        row["items"] += 1
        row["_products"].add(product.id)
        if product.unit_price:
            row["_prices"].append(product.unit_price)
    out = []
    for row in groups.values():
        prices = row.pop("_prices")
        row["brands"] = len(row.pop("_products"))
        # Only interesting where there was a choice: one product for a molecule
        # is not a substitution decision.
        if row["brands"] < 2 or not prices:
            continue
        row["cheapest"] = round(min(prices), 2)
        row["dearest"] = round(max(prices), 2)
        row["spread"] = round((row["dearest"] - row["cheapest"]) / row["cheapest"] * 100, 1)
        out.append(row)
    out.sort(key=lambda r: -r["spread"])
    return out


register(Report(
    key="controlled_compliance",
    title="Controlled dispensing compliance",
    module="Dispensary",
    purpose=f"{schedule_policy.range_for(5, 6)} items dispensed without the "
            "checks recorded. "
            "What an inspector looks for and what a defence rests on.",
    params=[DATE_FROM, DATE_TO],
    step_up=True,
    columns=[
        Column("date", "When", "datetime"),
        Column("product", "Product", "text"),
        Column("schedule", "Sch", "text"),
        Column("quantity", "Qty", "number", total=True),
        Column("dispenser", "Dispensed by", "text"),
        Column("missing", "Not recorded", "text"),
    ],
    rows=lambda db, p: _controlled(db, p),
))


def _controlled(db: Session, p: dict):
    rows_q = (
        db.query(Dispensing, Product)
        .join(PrescriptionItem, Dispensing.prescription_item_id == PrescriptionItem.id)
        .join(Product, PrescriptionItem.product_id == Product.id)
        .filter(func.date(Dispensing.dispensed_at) >= p["date_from"])
        .filter(func.date(Dispensing.dispensed_at) <= p["date_to"])
        .filter(Product.schedule >= 5)
        .order_by(Dispensing.dispensed_at.desc())
        .all()
    )
    if not rows_q:
        return []
    users = {
        u.id: (u.full_name or u.username) for u in
        db.query(User).filter(
            User.id.in_({d.dispensed_by_id for d, _p in rows_q if d.dispensed_by_id})).all()
    }
    out = []
    for dispensing, product in rows_q:
        gaps = []
        if not dispensing.id_verified:
            gaps.append("identity")
        if not dispensing.script_sighted:
            gaps.append("script sighted")
        if not dispensing.prescriber_verified:
            gaps.append("prescriber")
        if (product.schedule or 0) >= 6 and not dispensing.witness_id:
            gaps.append("witness")
        # Only the ones with something missing. A compliance report listing
        # everything that went right is a report nobody reads to the end.
        if not gaps:
            continue
        out.append({
            "date": dispensing.dispensed_at.isoformat(sep=" ", timespec="minutes"),
            "product": product.name,
            "schedule": schedule_policy.code_for(product.schedule),
            "quantity": dispensing.quantity or 0,
            "dispenser": users.get(dispensing.dispensed_by_id) or "not recorded",
            "missing": ", ".join(gaps),
        })
    return out


register(Report(
    key="patients_by_scheme",
    title="Patients by medical aid",
    module="Dispensary",
    purpose="How the patient book splits across schemes, and which schemes "
            "actually bring dispensing work.",
    params=[],
    columns=[
        Column("scheme", "Medical aid", "text"),
        Column("patients", "Patients", "number", total=True),
        Column("share", "Share", "percent"),
    ],
    rows=lambda db, p: _by_scheme(db, p),
))


def _by_scheme(db: Session, p: dict):
    from ...models import MedicalAid

    schemes = {m.id: m.name for m in db.query(MedicalAid).all()}
    counts = (
        db.query(Patient.medical_aid_id, func.count(Patient.id))
        .group_by(Patient.medical_aid_id)
        .all()
    )
    total = sum(c for _s, c in counts) or 1
    rows = [
        {
            "scheme": schemes.get(scheme_id, "Private / cash"),
            "patients": int(count or 0),
            "share": round(count / total * 100, 1),
        }
        for scheme_id, count in counts
    ]
    rows.sort(key=lambda r: -r["patients"])
    return rows


# ----------------------------------------------------- procurement, second batch

register(Report(
    key="purchase_orders",
    title="Purchase orders",
    module="Procurement",
    purpose="Every order and where it got to. The list a buyer works from.",
    params=[DATE_FROM, DATE_TO,
            Param("status", "Status", "select", default="",
                  options=[{"value": "", "label": "All"},
                           {"value": "draft", "label": "Draft"},
                           {"value": "sent", "label": "Sent"},
                           {"value": "received", "label": "Received"},
                           {"value": "cancelled", "label": "Cancelled"}])],
    columns=[
        Column("order_number", "Order", "code"),
        Column("date", "Raised", "date"),
        Column("supplier", "Supplier", "text"),
        Column("status", "Status", "text"),
        Column("lines", "Lines", "number", total=True),
        Column("ordered", "Units", "number", total=True),
        Column("received", "Received", "number", total=True),
        Column("value", "Value", "money", total=True),
        Column("age", "Days old", "number"),
    ],
    rows=lambda db, p: _purchase_orders(db, p),
    drill=lambda row: "/orders/" + str(row.get("order_id")),
))


def _purchase_orders(db: Session, p: dict):
    from ...models import PurchaseOrder

    query = (
        db.query(PurchaseOrder)
        .filter(func.date(PurchaseOrder.created_at) >= p["date_from"])
        .filter(func.date(PurchaseOrder.created_at) <= p["date_to"])
    )
    if p.get("status"):
        query = query.filter(PurchaseOrder.status == p["status"])
    orders = query.order_by(PurchaseOrder.created_at.desc()).all()
    if not orders:
        return []
    suppliers = {s.id: s.name for s in db.query(Supplier).all()}
    today_ = date.today()
    rows = []
    for order in orders:
        lines = order.items
        rows.append({
            "order_id": order.id,
            "order_number": order.order_number,
            "date": order.created_at.date().isoformat() if order.created_at else "",
            "supplier": suppliers.get(order.supplier_id) or "no supplier set",
            "status": order.status or "",
            "lines": len(lines),
            "ordered": sum(l.quantity_ordered or 0 for l in lines),
            "received": sum(l.quantity_received or 0 for l in lines),
            "value": round(sum((l.unit_cost or 0) * (l.quantity_ordered or 0) for l in lines), 2),
            # Age stops at receipt, so a delivered order is not still ageing.
            "age": ((order.received_at.date() if order.received_at else today_)
                    - order.created_at.date()).days if order.created_at else 0,
        })
    return rows


register(Report(
    key="supplier_performance",
    title="Supplier performance",
    module="Procurement",
    purpose="Who delivers what they promised, and how long they take. The "
            "figures behind a conversation about terms.",
    params=[DATE_FROM, DATE_TO],
    columns=[
        Column("supplier", "Supplier", "text"),
        Column("orders", "Orders", "number", total=True),
        Column("delivered", "Delivered", "number", total=True),
        Column("fill_rate", "Fill rate", "percent"),
        Column("avg_days", "Avg days to deliver", "number"),
        Column("slowest", "Slowest", "number"),
        Column("value", "Spend", "money", total=True),
    ],
    rows=lambda db, p: _supplier_performance(db, p),
))


def _supplier_performance(db: Session, p: dict):
    from ...models import PurchaseOrder

    orders = (
        db.query(PurchaseOrder)
        .filter(func.date(PurchaseOrder.created_at) >= p["date_from"])
        .filter(func.date(PurchaseOrder.created_at) <= p["date_to"])
        .all()
    )
    if not orders:
        return []
    suppliers = {s.id: s.name for s in db.query(Supplier).all()}
    groups = {}
    for order in orders:
        row = groups.setdefault(order.supplier_id, {
            "supplier": suppliers.get(order.supplier_id) or "no supplier set",
            "orders": 0, "delivered": 0, "_ordered": 0, "_received": 0,
            "_days": [], "value": 0.0,
        })
        row["orders"] += 1
        for line in order.items:
            row["_ordered"] += line.quantity_ordered or 0
            row["_received"] += line.quantity_received or 0
            row["value"] = round(
                row["value"] + (line.unit_cost or 0) * (line.quantity_ordered or 0), 2)
        if order.received_at and order.created_at:
            row["delivered"] += 1
            row["_days"].append((order.received_at.date() - order.created_at.date()).days)

    out = []
    for row in groups.values():
        ordered = row.pop("_ordered")
        received = row.pop("_received")
        days = row.pop("_days")
        row["fill_rate"] = round(received / ordered * 100, 1) if ordered else 0.0
        # Averaged over delivered orders only. Including orders still outstanding
        # would report a supplier as fast because their late orders have not
        # arrived to be counted yet.
        row["avg_days"] = round(sum(days) / len(days), 1) if days else 0
        row["slowest"] = max(days) if days else 0
        out.append(row)
    out.sort(key=lambda r: -r["value"])
    return out


register(Report(
    key="order_price_difference",
    title="Order price differences",
    module="Procurement",
    purpose="Lines invoiced at a different cost from the one ordered. Where a "
            "supplier increase arrives without being agreed.",
    params=[DATE_FROM, DATE_TO],
    columns=[
        Column("order_number", "Order", "code"),
        Column("supplier", "Supplier", "text"),
        Column("product", "Product", "text"),
        Column("ordered_cost", "Ordered at", "money"),
        Column("received_cost", "Received at", "money"),
        Column("difference", "Difference", "money", total=True),
        Column("percent", "Change", "percent"),
        Column("quantity", "Units", "number", total=True),
        Column("exposure", "Total effect", "money", total=True),
    ],
    rows=lambda db, p: _order_price_diff(db, p),
))


def _order_price_diff(db: Session, p: dict):
    """Compare a line's ordered cost against what the batch actually landed at.

    The batch carries the cost it was received at and the order line carries
    what was agreed, so a gap between them is a price change that has already
    been paid for.
    """
    from ...models import PurchaseOrder, PurchaseOrderItem

    orders = (
        db.query(PurchaseOrder)
        .filter(PurchaseOrder.status == "received")
        .filter(func.date(PurchaseOrder.created_at) >= p["date_from"])
        .filter(func.date(PurchaseOrder.created_at) <= p["date_to"])
        .all()
    )
    if not orders:
        return []
    refs = {o.order_number: o for o in orders}
    batches = (
        db.query(StockBatch)
        .filter(StockBatch.reference.in_(list(refs.keys())))
        .filter(StockBatch.unit_cost > 0)
        .all()
    )
    if not batches:
        return []
    suppliers = {s.id: s.name for s in db.query(Supplier).all()}
    products = {
        pr.id: pr.name for pr in
        db.query(Product).filter(Product.id.in_({b.product_id for b in batches})).all()
    }
    lines = {}
    for line in db.query(PurchaseOrderItem).filter(
            PurchaseOrderItem.order_id.in_([o.id for o in orders])).all():
        lines[(line.order_id, line.product_id)] = line

    rows = []
    for batch in batches:
        order = refs.get(batch.reference)
        if not order:
            continue
        line = lines.get((order.id, batch.product_id))
        if not line or not line.unit_cost:
            continue
        ordered = round(line.unit_cost, 2)
        landed = round(batch.unit_cost, 2)
        if abs(landed - ordered) < 0.005:
            continue
        quantity = batch.quantity_received or 0
        rows.append({
            "order_number": order.order_number,
            "supplier": suppliers.get(order.supplier_id) or "no supplier set",
            "product": products.get(batch.product_id, "#" + str(batch.product_id)),
            "ordered_cost": ordered,
            "received_cost": landed,
            "difference": round(landed - ordered, 2),
            "percent": round((landed - ordered) / ordered * 100, 1),
            "quantity": quantity,
            "exposure": round((landed - ordered) * quantity, 2),
        })
    rows.sort(key=lambda r: -abs(r["exposure"]))
    return rows


register(Report(
    key="patient_activity",
    title="Patient activity",
    module="CRM",
    purpose="Who has been in, when they were last seen, and who has stopped "
            "coming. A lapsed regular is the cheapest customer to win back.",
    params=[
        Param("quiet_days", "Not seen for (days)", "text", default="0",
              help="0 shows everyone"),
    ],
    columns=[
        Column("patient", "Patient", "text"),
        Column("phone", "Phone", "text"),
        Column("visits", "Visits", "number", total=True),
        Column("spend", "Total spend", "money", total=True),
        Column("last_seen", "Last seen", "date"),
        Column("days_since", "Days since", "number"),
    ],
    rows=lambda db, p: _patient_activity(db, p),
    drill=lambda row: "/patients/" + str(row.get("patient_id")),
))


def _patient_activity(db: Session, p: dict):
    try:
        quiet = max(0, int(p.get("quiet_days") or 0))
    except (TypeError, ValueError):
        quiet = 0

    agg = (
        db.query(Sale.patient_id, func.count(Sale.id), func.sum(Sale.total),
                 func.max(Sale.created_at))
        .filter(Sale.patient_id.isnot(None))
        .filter(Sale.status != "void")
        .group_by(Sale.patient_id)
        .all()
    )
    if not agg:
        return []
    people = {
        pt.id: pt for pt in
        db.query(Patient).filter(Patient.id.in_([a[0] for a in agg])).all()
    }
    today_ = date.today()
    rows = []
    for patient_id, visits, spend, last in agg:
        person = people.get(patient_id)
        if not person:
            continue
        since = (today_ - last.date()).days if last else 9999
        if quiet and since < quiet:
            continue
        rows.append({
            "patient_id": patient_id,
            "patient": (person.first_name + " " + person.last_name).strip(),
            "phone": person.phone or "",
            "visits": int(visits or 0),
            "spend": round(float(spend or 0), 2),
            "last_seen": last.date().isoformat() if last else "",
            "days_since": since,
        })
    rows.sort(key=lambda r: -r["days_since"] if quiet else -r["spend"])
    return rows


register(Report(
    key="petty_cash",
    title="Petty cash",
    module="Till",
    purpose="Money in and out of the drawer that was not a sale, with what it "
            "was for. Unrecorded, every one of these shows up as a shortage.",
    params=[DATE_FROM, DATE_TO],
    columns=[
        Column("date", "When", "datetime"),
        Column("description", "What for", "text"),
        Column("category", "Category", "text"),
        Column("amount", "Amount", "money", total=True),
        Column("receipt", "Receipt", "text"),
        Column("reference", "Reference", "code"),
        Column("user", "By", "text"),
    ],
    rows=lambda db, p: _petty_cash(db, p),
))


def _petty_cash(db: Session, p: dict):
    from ...models import PettyCash

    rows_q = (
        db.query(PettyCash)
        .filter(func.date(PettyCash.created_at) >= p["date_from"])
        .filter(func.date(PettyCash.created_at) <= p["date_to"])
        .order_by(PettyCash.created_at.desc())
        .all()
    )
    if not rows_q:
        return []
    names = {
        u.id: (u.full_name or u.username) for u in
        db.query(User).filter(User.id.in_({r.user_id for r in rows_q if r.user_id})).all()
    }
    return [
        {
            "date": r.created_at.isoformat(sep=" ", timespec="minutes"),
            "description": r.description or "",
            "category": r.category or "",
            "amount": round(r.amount, 2),
            # Named rather than left blank: "no receipt" is a fact worth
            # counting, and a blank reads as unknown.
            "receipt": "yes" if r.receipt_seen else "no receipt",
            "reference": r.reference or "",
            "user": names.get(r.user_id) or "not recorded",
        }
        for r in rows_q
    ]


# --------------------------------------------------------------------- CODs
#
# A COD is a sale awaiting payment. Its state lives on the sale itself —
# pending is outstanding, paid is settled, void is cancelled, so these three
# reports read that rather than a second status kept alongside it.

def _cod_rows(db: Session, p: dict, status: str, transferred=None):
    from ...models import Waybill

    query = (
        db.query(Sale)
        .filter(Sale.status == status)
        .filter(func.date(Sale.created_at) >= p["date_from"])
        .filter(func.date(Sale.created_at) <= p["date_to"])
    )
    if transferred is True:
        query = query.filter(Sale.transferred_at.isnot(None))
    elif transferred is False:
        query = query.filter(Sale.transferred_at.is_(None))
    sales = query.order_by(Sale.created_at.desc()).all()
    if not sales:
        return []

    people = {
        pt.id: pt for pt in
        db.query(Patient).filter(
            Patient.id.in_({s.patient_id for s in sales if s.patient_id})).all()
    }
    users = {
        u.id: (u.full_name or u.username) for u in
        db.query(User).filter(
            User.id.in_({s.settled_by_id or s.cashier_id for s in sales
                         if (s.settled_by_id or s.cashier_id)}
                        | {s.transferred_by_id for s in sales if s.transferred_by_id})).all()
    }
    # Whether the goods actually left, which is what makes an unpaid sale a COD
    # rather than a basket somebody abandoned at the counter.
    delivered = {
        w.sale_id for w in
        _fetch(db, Waybill, Waybill.sale_id, [s.id for s in sales])
    }
    today_ = date.today()

    rows = []
    for sale in sales:
        person = people.get(sale.patient_id)
        rows.append({
            "sale_id": sale.id,
            "date": sale.created_at.date().isoformat() if sale.created_at else "",
            "sale_number": sale.sale_number or ("#" + str(sale.id)),
            "customer": ((person.first_name + " " + person.last_name).strip()
                         if person else "(no customer on the sale)"),
            "phone": (person.phone or "") if person else "",
            "amount": round(sale.total or 0, 2),
            "delivered": "yes" if sale.id in delivered else "",
            "days": (today_ - sale.created_at.date()).days if sale.created_at else 0,
            "cashier": users.get(sale.settled_by_id or sale.cashier_id) or "not recorded",
            "transferred_by": users.get(sale.transferred_by_id) or "not recorded",
            "transferred_on": (sale.transferred_at.date().isoformat()
                               if sale.transferred_at else ""),
        })
    return rows


register(Report(
    key="cod_outstanding",
    title="Outstanding CODs",
    module="Till",
    purpose="Goods that have gone out and not been paid for. Oldest first, "
            "because that is the order they need chasing in.",
    params=[DATE_FROM, DATE_TO],
    columns=[
        Column("date", "Raised", "date"),
        Column("sale_number", "Sale", "code"),
        Column("customer", "Customer", "text"),
        Column("phone", "Phone", "text"),
        Column("delivered", "Delivered", "text"),
        Column("days", "Days outstanding", "number"),
        Column("amount", "Amount", "money", total=True),
        Column("cashier", "Raised by", "text"),
    ],
    rows=lambda db, p: sorted(_cod_rows(db, p, "pending", transferred=False),
                              key=lambda r: -r["days"]),
    drill=lambda row: "/pos",
))


register(Report(
    key="cod_cancelled",
    title="Cancelled CODs",
    module="Till",
    purpose="Unpaid sales that were voided rather than settled. Goods that went "
            "out and came back, or never went at all.",
    params=[DATE_FROM, DATE_TO],
    step_up=True,
    columns=[
        Column("date", "Raised", "date"),
        Column("sale_number", "Sale", "code"),
        Column("customer", "Customer", "text"),
        Column("delivered", "Was delivered", "text"),
        Column("amount", "Amount", "money", total=True),
        Column("cashier", "Raised by", "text"),
    ],
    rows=lambda db, p: _cod_rows(db, p, "void"),
))


register(Report(
    key="cod_transferred",
    title="Transferred CODs",
    module="Till",
    purpose="Unpaid sales moved onto a customer account. They stop being a "
            "doorstep collection and start being a debt that ages.",
    params=[DATE_FROM, DATE_TO],
    columns=[
        Column("date", "Raised", "date"),
        Column("sale_number", "Sale", "code"),
        Column("customer", "Customer", "text"),
        Column("amount", "Amount", "money", total=True),
        Column("transferred_on", "Moved on", "date"),
        Column("transferred_by", "Moved by", "text"),
        Column("days", "Days since raised", "number"),
    ],
    rows=lambda db, p: _cod_rows(db, p, "pending", transferred=True),
))


# PUT BACK AFTER BEING REMOVED BY ACCIDENT. It was defined among the lay-by
# row-builders, so cutting that block took it with it - and two reports below
# call it. The undefined-name guard caught it; nothing else would have, because
# the module still imported and the break was a 500 on two report screens.
def _schemes(db):
    from ...models import MedicalAid

    return {m.id: m.name for m in db.query(MedicalAid).all()}


register(Report(
    key="claims_outstanding",
    title="Outstanding claims",
    module="Claims",
    purpose="Claims submitted and not yet settled, oldest first. Money a "
            "scheme owes that nobody is chasing until it appears on a list.",
    params=[
        Param("min_days", "Outstanding at least (days)", "text", default="0"),
    ],
    columns=[
        Column("claim_number", "Claim", "code"),
        Column("scheme", "Medical aid", "text"),
        Column("submitted", "Submitted", "date"),
        Column("days", "Days outstanding", "number"),
        Column("claimed", "Claimed", "money", total=True),
        Column("approved", "Approved", "money", total=True),
        Column("status", "Status", "text"),
    ],
    rows=lambda db, p: _claims_outstanding(db, p),
))


def _claims_outstanding(db: Session, p: dict):
    from ...models import Claim

    try:
        min_days = max(0, int(p.get("min_days") or 0))
    except (TypeError, ValueError):
        min_days = 0
    rows_q = (
        db.query(Claim)
        .filter(Claim.settled_at.is_(None))
        .filter(Claim.status.notin_(("rejected", "cancelled")))
        .all()
    )
    schemes = _schemes(db)
    today_ = date.today()
    out = []
    for c in rows_q:
        when = c.submitted_at or c.created_at
        days = (today_ - when.date()).days if when else 0
        if days < min_days:
            continue
        out.append({
            "claim_number": c.claim_number,
            "scheme": schemes.get(c.medical_aid_id) or "no scheme on the claim",
            "submitted": when.date().isoformat() if when else "",
            "days": days,
            "claimed": round(c.amount_claimed or 0, 2),
            "approved": round(c.amount_approved or 0, 2),
            "status": c.status or "",
        })
    out.sort(key=lambda r: -r["days"])
    return out


register(Report(
    key="claims_by_scheme",
    title="Claims by medical aid",
    module="Claims",
    purpose="What each scheme has been claimed, approved and settled, and how "
            "long it takes them. The figures behind a conversation with a "
            "scheme that pays slowly.",
    params=[DATE_FROM, DATE_TO],
    columns=[
        Column("scheme", "Medical aid", "text"),
        Column("claims", "Claims", "number", total=True),
        Column("claimed", "Claimed", "money", total=True),
        Column("approved", "Approved", "money", total=True),
        Column("settled", "Settled", "money", total=True),
        Column("shortfall", "Not paid", "money", total=True),
        Column("approval_rate", "Approved", "percent"),
        Column("avg_days", "Avg days to pay", "number"),
    ],
    rows=lambda db, p: _claims_by_scheme(db, p),
))


def _claims_by_scheme(db: Session, p: dict):
    from ...models import Claim

    rows_q = (
        db.query(Claim)
        .filter(func.date(Claim.created_at) >= p["date_from"])
        .filter(func.date(Claim.created_at) <= p["date_to"])
        .all()
    )
    schemes = _schemes(db)
    groups = {}
    for c in rows_q:
        row = groups.setdefault(c.medical_aid_id, {
            "scheme": schemes.get(c.medical_aid_id) or "no scheme on the claim",
            "claims": 0, "claimed": 0.0, "approved": 0.0, "settled": 0.0, "_days": [],
        })
        row["claims"] += 1
        row["claimed"] = round(row["claimed"] + (c.amount_claimed or 0), 2)
        row["approved"] = round(row["approved"] + (c.amount_approved or 0), 2)
        row["settled"] = round(row["settled"] + (c.settled_amount or 0), 2)
        if c.settled_at and c.submitted_at:
            row["_days"].append((c.settled_at.date() - c.submitted_at.date()).days)
    out = []
    for row in groups.values():
        days = row.pop("_days")
        # Averaged over settled claims only. Counting unsettled ones as zero
        # would make the slowest scheme look like the fastest, because its
        # money has not arrived to be measured.
        row["avg_days"] = round(sum(days) / len(days), 1) if days else 0
        row["shortfall"] = round(row["claimed"] - row["settled"], 2)
        row["approval_rate"] = (round(row["approved"] / row["claimed"] * 100, 1)
                                if row["claimed"] else 0.0)
        out.append(row)
    out.sort(key=lambda r: -r["claimed"])
    return out


register(Report(
    key="claim_rejections",
    title="Rejections and short payments",
    module="Claims",
    purpose="Every line a scheme refused or paid short, with the reason it "
            "gave. A rejection code nobody reads is money written off by "
            "default.",
    params=[DATE_FROM, DATE_TO],
    columns=[
        Column("reason", "Reason given", "text"),
        Column("code", "Code", "code"),
        Column("lines", "Lines", "number", total=True),
        Column("claimed", "Claimed", "money", total=True),
        Column("paid", "Paid", "money", total=True),
        Column("shortfall", "Lost", "money", total=True),
        Column("written_off", "Written off", "number", total=True),
    ],
    rows=lambda db, p: _rejections(db, p),
))


def _rejections(db: Session, p: dict):
    from ...models import Remittance, RemittanceLine

    rows_q = (
        db.query(RemittanceLine)
        .join(Remittance, Remittance.id == RemittanceLine.remittance_id)
        .filter(func.date(Remittance.payment_date) >= p["date_from"])
        .filter(func.date(Remittance.payment_date) <= p["date_to"])
        .all()
    )
    groups = {}
    for line in rows_q:
        claimed = round(line.amount_claimed or 0, 2)
        paid = round(line.amount_paid or 0, 2)
        # Only the lines where money went missing. A remittance that paid in
        # full is not a rejection and padding the report with them is how the
        # ones that matter stop being read.
        if paid >= claimed - 0.005:
            continue
        key = (line.reason_code or "", line.reason or "(no reason given)")
        row = groups.setdefault(key, {
            "code": key[0], "reason": key[1], "lines": 0,
            "claimed": 0.0, "paid": 0.0, "written_off": 0,
        })
        row["lines"] += 1
        row["claimed"] = round(row["claimed"] + claimed, 2)
        row["paid"] = round(row["paid"] + paid, 2)
        if line.written_off:
            row["written_off"] += 1
    out = []
    for row in groups.values():
        row["shortfall"] = round(row["claimed"] - row["paid"], 2)
        out.append(row)
    out.sort(key=lambda r: -r["shortfall"])
    return out


register(Report(
    key="claim_batches",
    title="Claim batches",
    module="Claims",
    purpose="Batches sent to pay offices and what came back. Schemes settle in "
            "batches, so this is the unit a reconciliation actually works in.",
    params=[DATE_FROM, DATE_TO],
    columns=[
        Column("batch_number", "Batch", "code"),
        Column("status", "Status", "text"),
        Column("period", "Covering", "text"),
        Column("claims", "Claims", "number", total=True),
        Column("claimed", "Claimed", "money", total=True),
        Column("settled", "Settled", "money", total=True),
        Column("outstanding", "Outstanding", "money", total=True),
        Column("days", "Days since sent", "number"),
    ],
    rows=lambda db, p: _batches(db, p),
))


def _batches(db: Session, p: dict):
    from ...models import ClaimBatch

    rows_q = (
        db.query(ClaimBatch)
        .filter(func.date(ClaimBatch.created_at) >= p["date_from"])
        .filter(func.date(ClaimBatch.created_at) <= p["date_to"])
        .order_by(ClaimBatch.created_at.desc())
        .all()
    )
    today_ = date.today()
    out = []
    for b in rows_q:
        claimed = round(b.total_claimed or 0, 2)
        settled = round(b.total_settled or 0, 2)
        sent = b.submitted_at or b.created_at
        out.append({
            "batch_number": b.batch_number,
            "status": b.status or "",
            "period": (f"{b.period_from} to {b.period_to}"
                       if b.period_from and b.period_to else ""),
            "claims": b.claim_count or 0,
            "claimed": claimed,
            "settled": settled,
            "outstanding": round(claimed - settled, 2),
            "days": (today_ - sent.date()).days if sent else 0,
        })
    return out


register(Report(
    key="remittance_reconciliation",
    title="Remittance reconciliation",
    module="Claims",
    purpose="What each scheme said it paid against what was claimed, and "
            "whether the lines add up to the payment. A remittance that does "
            "not reconcile is money nobody has chased.",
    params=[DATE_FROM, DATE_TO],
    columns=[
        Column("remittance_number", "Remittance", "code"),
        Column("payment_date", "Paid", "date"),
        Column("reference", "Payment ref", "code"),
        Column("lines", "Lines", "number", total=True),
        Column("claimed", "Claimed", "money", total=True),
        Column("paid", "Paid", "money", total=True),
        Column("line_sum", "Lines add to", "money", total=True),
        Column("difference", "Unreconciled", "money", total=True),
    ],
    rows=lambda db, p: _remittances(db, p),
))


def _remittances(db: Session, p: dict):
    from ...models import Remittance, RemittanceLine

    rows_q = (
        db.query(Remittance)
        .filter(func.date(Remittance.payment_date) >= p["date_from"])
        .filter(func.date(Remittance.payment_date) <= p["date_to"])
        .order_by(Remittance.payment_date.desc())
        .all()
    )
    if not rows_q:
        return []
    sums = dict(
        db.query(RemittanceLine.remittance_id,
                 func.coalesce(func.sum(RemittanceLine.amount_paid), 0.0))
        .filter(RemittanceLine.remittance_id.in_([r.id for r in rows_q]))
        .group_by(RemittanceLine.remittance_id).all()
    )
    counts = dict(
        db.query(RemittanceLine.remittance_id, func.count(RemittanceLine.id))
        .filter(RemittanceLine.remittance_id.in_([r.id for r in rows_q]))
        .group_by(RemittanceLine.remittance_id).all()
    )
    out = []
    for r in rows_q:
        paid = round(r.total_paid or 0, 2)
        line_sum = round(float(sums.get(r.id) or 0), 2)
        out.append({
            "remittance_number": r.remittance_number,
            "payment_date": str(r.payment_date) if r.payment_date else "",
            "reference": r.payment_reference or "",
            "lines": int(counts.get(r.id) or 0),
            "claimed": round(r.total_claimed or 0, 2),
            "paid": paid,
            "line_sum": line_sum,
            # The check that makes this worth running: the lines must add up to
            # the payment. Where they do not, either a line is missing or the
            # scheme paid something it has not explained.
            "difference": round(paid - line_sum, 2),
        })
    out.sort(key=lambda r: -abs(r["difference"]))
    return out


register(Report(
    key="claims_deferred",
    title="Held claims",
    module="Claims",
    purpose="Claims not submitted, and why they were held. The switch was "
            "down, a card was absent. Every one is revenue waiting on "
            "somebody to come back to it.",
    params=[],
    columns=[
        Column("claim_number", "Claim", "code"),
        Column("scheme", "Medical aid", "text"),
        Column("held_on", "Held", "date"),
        Column("days", "Days held", "number"),
        Column("reason", "Why", "text"),
        Column("attempts", "Attempts", "number", total=True),
        Column("claimed", "Amount", "money", total=True),
    ],
    rows=lambda db, p: _deferred(db, p),
))


def _deferred(db: Session, p: dict):
    from ...models import Claim

    rows_q = (
        db.query(Claim)
        .filter(Claim.submitted_at.is_(None))
        .filter(Claim.status.notin_(("cancelled",)))
        .all()
    )
    schemes = _schemes(db)
    today_ = date.today()
    out = []
    for c in rows_q:
        when = c.deferred_at or c.created_at
        out.append({
            "claim_number": c.claim_number,
            "scheme": schemes.get(c.medical_aid_id) or "no scheme on the claim",
            "held_on": when.date().isoformat() if when else "",
            "days": (today_ - when.date()).days if when else 0,
            "reason": c.deferred_reason or c.response_message or "(not recorded)",
            "attempts": c.submit_attempts or 0,
            "claimed": round(c.amount_claimed or 0, 2),
        })
    out.sort(key=lambda r: -r["days"])
    return out


# ------------------------------------------------- statements and chase lists

def _party_ledger(db: Session, subledger: str, p: dict, party_type: str | None = None):
    """Every posting against a subledger, party by party, with a running balance.

    A statement is not a balance. It is how the balance was arrived at. A
    customer disputing what they owe wants the lines, in order, with the total
    moving down the page, and a report that gives only the closing figure
    invites the phone call it was meant to prevent.
    """
    from ...models import Account, JournalEntry, JournalLine

    controls = [a.code for a in db.query(Account).filter(Account.subledger == subledger).all()]
    if not controls:
        return []
    rows = (
        db.query(JournalLine, JournalEntry)
        .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
        .filter(JournalEntry.status == "posted")
        .filter(JournalLine.account_code.in_(controls))
        .filter(JournalEntry.entry_date <= p["as_at"])
        .order_by(JournalEntry.entry_date.asc(), JournalEntry.id.asc())
        .all()
    )
    if not rows:
        return []

    debit_positive = subledger == "debtors"
    names = {}
    ids = {(l.party_type, l.party_id) for l, _e in rows if l.party_id}
    for pt in db.query(Patient).filter(
            Patient.id.in_({i for t, i in ids if t == "patient"})).all():
        names[("patient", pt.id)] = (pt.first_name + " " + pt.last_name).strip()
    for sp in db.query(Supplier).filter(
            Supplier.id.in_({i for t, i in ids if t == "supplier"})).all():
        names[("supplier", sp.id)] = sp.name
    try:
        from ...models import MedicalAid

        for sc in db.query(MedicalAid).filter(
                MedicalAid.id.in_({i for t, i in ids if t == "scheme"})).all():
            names[("scheme", sc.id)] = sc.name
    except Exception:
        pass

    running: dict = {}
    out = []
    for line, entry in rows:
        key = (line.party_type or "", line.party_id)
        if party_type and line.party_type != party_type:
            continue
        movement = (line.debit or 0) - (line.credit or 0)
        if not debit_positive:
            movement = -movement
        running[key] = round(running.get(key, 0.0) + movement, 2)
        out.append({
            "party": names.get(key) or ("unattributed" if not key[0]
                                        else f"{key[0]} #{key[1]}"),
            "date": str(entry.entry_date),
            "reference": entry.reference,
            "description": line.description or entry.description or "",
            "charge": round(line.debit if debit_positive else line.credit, 2) or 0,
            "payment": round(line.credit if debit_positive else line.debit, 2) or 0,
            "balance": running[key],
        })
    # Grouped by party, oldest first inside each: that is the shape of a
    # statement, and sorting the whole thing by date interleaves customers.
    out.sort(key=lambda r: (r["party"], r["date"]))
    return out


AS_AT_P = Param("as_at", "As at", "date", default=today)

register(Report(
    key="debtor_statements",
    title="Debtor statements",
    module="Finance",
    purpose="Every charge and payment against each customer account, with the "
            "balance running down the page. What you send when somebody asks "
            "what they owe and why.",
    params=[AS_AT_P],
    columns=[
        Column("party", "Account", "text"),
        Column("date", "Date", "date"),
        Column("reference", "Reference", "code"),
        Column("description", "Detail", "text"),
        Column("charge", "Charged", "money", total=True),
        Column("payment", "Paid", "money", total=True),
        Column("balance", "Balance", "money"),
    ],
    rows=lambda db, p: _party_ledger(db, "debtors", p),
))


register(Report(
    key="creditor_statements",
    title="Creditor statements",
    module="Finance",
    purpose="Every invoice and payment against each supplier, with the balance "
            "running down the page. What you check a supplier statement "
            "against.",
    params=[AS_AT_P],
    columns=[
        Column("party", "Supplier", "text"),
        Column("date", "Date", "date"),
        Column("reference", "Reference", "code"),
        Column("description", "Detail", "text"),
        Column("charge", "Invoiced", "money", total=True),
        Column("payment", "Paid", "money", total=True),
        Column("balance", "Balance", "money"),
    ],
    rows=lambda db, p: _party_ledger(db, "creditors", p),
))


register(Report(
    key="debtors_to_chase",
    title="Debtors to chase",
    module="Finance",
    purpose="Who to ring today, with their number. An ageing report says how "
            "bad it is; this says what to do about it.",
    params=[
        Param("over_days", "Overdue by more than (days)", "text", default="30"),
        Param("min_amount", "Owing at least", "text", default="0"),
    ],
    columns=[
        Column("customer", "Customer", "text"),
        Column("phone", "Phone", "text"),
        Column("balance", "Owing", "money", total=True),
        Column("oldest", "Oldest item", "date"),
        Column("days", "Days overdue", "number"),
        Column("last_payment", "Last paid", "date"),
    ],
    rows=lambda db, p: _to_chase(db, p),
    drill=lambda row: "/patients/" + str(row.get("patient_id")),
))


def _to_chase(db: Session, p: dict):
    from ...models import Account, JournalEntry, JournalLine

    try:
        over = max(0, int(p.get("over_days") or 30))
        floor = float(p.get("min_amount") or 0)
    except (TypeError, ValueError):
        over, floor = 30, 0.0

    controls = [a.code for a in db.query(Account).filter(Account.subledger == "debtors").all()]
    if not controls:
        return []
    rows = (
        db.query(JournalLine, JournalEntry)
        .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
        .filter(JournalEntry.status == "posted")
        .filter(JournalLine.account_code.in_(controls))
        .filter(JournalLine.party_type == "patient")
        .all()
    )
    if not rows:
        return []
    agg: dict = {}
    for line, entry in rows:
        row = agg.setdefault(line.party_id, {
            "balance": 0.0, "oldest": None, "last_payment": None,
        })
        charge = (line.debit or 0) - (line.credit or 0)
        row["balance"] = round(row["balance"] + charge, 2)
        if charge > 0 and (row["oldest"] is None or entry.entry_date < row["oldest"]):
            row["oldest"] = entry.entry_date
        if charge < 0 and (row["last_payment"] is None or entry.entry_date > row["last_payment"]):
            row["last_payment"] = entry.entry_date

    people = {
        pt.id: pt for pt in
        db.query(Patient).filter(Patient.id.in_(list(agg.keys()))).all()
    }
    today_ = date.today()
    out = []
    for pid, row in agg.items():
        person = people.get(pid)
        if not person or row["balance"] < max(0.005, floor):
            continue
        days = (today_ - row["oldest"]).days if row["oldest"] else 0
        if days < over:
            continue
        out.append({
            "patient_id": pid,
            "customer": (person.first_name + " " + person.last_name).strip(),
            "phone": person.phone or "(no number on file)",
            "balance": row["balance"],
            "oldest": row["oldest"].isoformat() if row["oldest"] else "",
            "days": days,
            "last_payment": row["last_payment"].isoformat() if row["last_payment"] else "",
        })
    out.sort(key=lambda r: -r["balance"])
    return out


register(Report(
    key="remittance_advice",
    title="Remittance advice",
    module="Claims",
    purpose="Line by line, what a scheme paid against what was claimed. The "
            "document you work through when a payment does not match.",
    params=[DATE_FROM, DATE_TO],
    columns=[
        Column("remittance", "Remittance", "code"),
        Column("paid_on", "Paid", "date"),
        Column("member", "Member", "text"),
        Column("service_date", "Service", "date"),
        Column("claimed", "Claimed", "money", total=True),
        Column("allowed", "Allowed", "money", total=True),
        Column("paid", "Paid", "money", total=True),
        Column("variance", "Short by", "money", total=True),
        Column("reason", "Reason", "text"),
    ],
    rows=lambda db, p: _remittance_advice(db, p),
))


def _remittance_advice(db: Session, p: dict):
    from ...models import Remittance, RemittanceLine

    rows_q = (
        db.query(RemittanceLine, Remittance)
        .join(Remittance, Remittance.id == RemittanceLine.remittance_id)
        .filter(func.date(Remittance.payment_date) >= p["date_from"])
        .filter(func.date(Remittance.payment_date) <= p["date_to"])
        .order_by(Remittance.payment_date.desc(), RemittanceLine.line_number.asc())
        .all()
    )
    return [
        {
            "remittance": rem.remittance_number,
            "paid_on": str(rem.payment_date) if rem.payment_date else "",
            "member": line.member_name or line.policy_number or "not given",
            "service_date": str(line.service_date) if line.service_date else "",
            "claimed": round(line.amount_claimed or 0, 2),
            "allowed": round(line.amount_allowed or 0, 2),
            "paid": round(line.amount_paid or 0, 2),
            "variance": round((line.amount_claimed or 0) - (line.amount_paid or 0), 2),
            "reason": line.reason or line.reason_code or "",
        }
        for line, rem in rows_q
    ]


register(Report(
    key="otc_sales",
    title="Pharmacist-only sales",
    module="Dispensary",
    purpose=f"{schedule_policy.range_for(2, 3)} items sold without a "
            "prescription, with the "
            "indication and whether counselling was given. The record a "
            "pharmacist is accountable for.",
    params=[DATE_FROM, DATE_TO],
    columns=[
        Column("date", "When", "datetime"),
        Column("product", "Product", "text"),
        Column("schedule", "Sch", "text"),
        Column("quantity", "Qty", "number", total=True),
        Column("customer", "Customer", "text"),
        Column("indication", "Indication", "text"),
        Column("counselling", "Counselled", "text"),
        Column("referred", "Referred", "text"),
        Column("pharmacist", "Pharmacist", "text"),
    ],
    rows=lambda db, p: _otc(db, p),
))


def _otc(db: Session, p: dict):
    from ...models import OTCSale

    rows_q = (
        db.query(OTCSale)
        .filter(func.date(OTCSale.created_at) >= p["date_from"])
        .filter(func.date(OTCSale.created_at) <= p["date_to"])
        .order_by(OTCSale.created_at.desc())
        .all()
    )
    if not rows_q:
        return []
    products = {
        pr.id: pr.name for pr in
        db.query(Product).filter(Product.id.in_({r.product_id for r in rows_q})).all()
    }
    users = {
        u.id: (u.full_name or u.username) for u in
        db.query(User).filter(
            User.id.in_({r.pharmacist_id for r in rows_q if r.pharmacist_id})).all()
    }
    people = {
        pt.id: (pt.first_name + " " + pt.last_name).strip() for pt in
        db.query(Patient).filter(
            Patient.id.in_({r.patient_id for r in rows_q if r.patient_id})).all()
    }
    return [
        {
            "date": r.created_at.isoformat(sep=" ", timespec="minutes"),
            "product": products.get(r.product_id, "#" + str(r.product_id)),
            "schedule": schedule_policy.code_for(r.schedule) if r.schedule else "",
            "quantity": r.quantity or 0,
            "customer": people.get(r.patient_id) or r.customer_name or "(walk-in)",
            "indication": r.indication or "",
            # Named rather than blank. "Not recorded" is a finding; an empty
            # cell reads as nothing happening.
            "counselling": "yes" if r.counselling_given else "not recorded",
            "referred": "referred" if r.referred_to_doctor else "",
            "pharmacist": users.get(r.pharmacist_id) or "not recorded",
        }
        for r in rows_q
    ]


register(Report(
    key="members",
    title="Medical aid members",
    module="Dispensary",
    purpose="Every patient on a scheme, with their membership and dependent "
            "code. What a claim is rejected for when it is wrong.",
    params=[],
    columns=[
        Column("patient", "Patient", "text"),
        Column("scheme", "Medical aid", "text"),
        Column("membership", "Membership no.", "code"),
        Column("dependent", "Dep.", "code"),
        Column("phone", "Phone", "text"),
        Column("missing", "Incomplete", "text"),
    ],
    rows=lambda db, p: _members(db, p),
    drill=lambda row: "/patients/" + str(row.get("patient_id")),
))


def _members(db: Session, p: dict):
    from ...models import MedicalAid

    schemes = {m.id: m.name for m in db.query(MedicalAid).all()}
    rows = (
        db.query(Patient)
        .filter(Patient.medical_aid_id.isnot(None))
        .order_by(Patient.last_name, Patient.first_name)
        .all()
    )
    out = []
    for pt in rows:
        gaps = []
        if not (pt.medical_aid_number or "").strip():
            gaps.append("membership number")
        if not (pt.dependent_code or "").strip():
            gaps.append("dependent code")
        out.append({
            "patient_id": pt.id,
            "patient": (pt.first_name + " " + pt.last_name).strip(),
            "scheme": schemes.get(pt.medical_aid_id) or "no scheme",
            "membership": pt.medical_aid_number or "",
            "dependent": pt.dependent_code or "",
            "phone": pt.phone or "",
            # The point of the report: a claim fails on exactly these fields,
            # and finding out at submission is finding out too late.
            "missing": ", ".join(gaps),
        })
    # Incomplete first — those are the ones that will bounce.
    out.sort(key=lambda r: (not r["missing"], r["patient"]))
    return out


# ------------------------------------------------------------- final batch

register(Report(
    key="deliveries",
    title="Deliveries",
    module="Dispensary",
    # WHY IT EXISTS AND WHAT IT MUST NOT BE READ AS - moved off the printed
    # page, where it was three sentences of reasoning above the figures the
    # reader opened the document for. Kept here, because it is all true and
    # the next person to change this report needs it:
    #
    #  The one point where dispensed medicine is out of the pharmacy's hands
    #  and not yet in the patient's.
    purpose="Medicine that left the shop for somewhere other than the "
            "counter, and whether it arrived.",
    params=[DATE_FROM, DATE_TO],
    columns=[
        Column("date", "Raised", "datetime"),
        Column("waybill", "Waybill", "code"),
        Column("recipient", "To", "text"),
        Column("address", "Address", "text"),
        Column("status", "Status", "text"),
        Column("driver", "Driver", "text"),
        Column("received_by", "Received by", "text"),
        Column("hours", "Hours in transit", "number"),
    ],
    rows=lambda db, p: _deliveries(db, p),
))


def _deliveries(db: Session, p: dict):
    from ...models import Waybill

    rows_q = (
        db.query(Waybill)
        .filter(func.date(Waybill.created_at) >= p["date_from"])
        .filter(func.date(Waybill.created_at) <= p["date_to"])
        .order_by(Waybill.created_at.desc())
        .all()
    )
    if not rows_q:
        return []
    users = {
        u.id: (u.full_name or u.username) for u in
        db.query(User).filter(User.id.in_({w.driver_id for w in rows_q if w.driver_id})).all()
    }
    now = datetime.utcnow()
    out = []
    for w in rows_q:
        start = w.dispatched_at or w.created_at
        end = w.delivered_at or now
        out.append({
            "date": w.created_at.isoformat(sep=" ", timespec="minutes") if w.created_at else "",
            "waybill": w.waybill_number,
            "recipient": w.recipient or "",
            "address": (w.address or "")[:60],
            # A failure carries its reason, because "failed" alone tells nobody
            # whether to redeliver or refund.
            "status": (w.status or "") + (f": {w.failure_reason}" if w.failure_reason else ""),
            "driver": users.get(w.driver_id) or "no driver assigned",
            "received_by": w.received_by or "",
            "hours": round((end - start).total_seconds() / 3600, 1) if start else 0,
        })
    return out


register(Report(
    key="branch_transactions",
    title="Branch transactions",
    module="Till",
    purpose="What each branch took, and what moved between them. A group total "
            "is the wrong answer to a branch manager's question.",
    params=[DATE_FROM, DATE_TO],
    columns=[
        Column("branch", "Branch", "text"),
        Column("sales", "Sales", "number", total=True),
        Column("takings", "Takings", "money", total=True),
        Column("average", "Average sale", "money"),
        Column("transfers_out", "Transfers out", "number", total=True),
        Column("transfers_in", "Transfers in", "number", total=True),
    ],
    rows=lambda db, p: _branch_transactions(db, p),
))


def _branch_transactions(db: Session, p: dict):
    from ...models import Branch, BranchTransfer

    branches = {b.id: b.name for b in db.query(Branch).all()}
    sales = (
        db.query(Sale.branch_id, func.count(Sale.id), func.sum(Sale.total))
        .filter(func.date(Sale.created_at) >= p["date_from"])
        .filter(func.date(Sale.created_at) <= p["date_to"])
        .filter(Sale.status != "void")
        .group_by(Sale.branch_id).all()
    )
    rows = {}
    for bid, count, total in sales:
        rows[bid] = {
            "branch": branches.get(bid, "(not recorded)"),
            "sales": int(count or 0),
            "takings": round(float(total or 0), 2),
            "transfers_out": 0, "transfers_in": 0,
        }
    for t in db.query(BranchTransfer).all():
        for attr, key in (("from_branch_id", "transfers_out"), ("to_branch_id", "transfers_in")):
            bid = getattr(t, attr, None)
            if bid is None:
                continue
            row = rows.setdefault(bid, {
                "branch": branches.get(bid, "(not recorded)"),
                "sales": 0, "takings": 0.0, "transfers_out": 0, "transfers_in": 0,
            })
            row[key] += 1
    out = []
    for row in rows.values():
        row["average"] = round(row["takings"] / row["sales"], 2) if row["sales"] else 0.0
        out.append(row)
    out.sort(key=lambda r: -r["takings"])
    return out


register(Report(
    key="messages_sent",
    title="Messages sent",
    module="CRM",
    purpose="Every reminder and notice sent to a patient, and whether it got "
            "there. A reminder that failed silently is a repeat nobody "
            "collected.",
    params=[DATE_FROM, DATE_TO,
            Param("failed_only", "Failures only", "bool", default=False)],
    columns=[
        Column("date", "When", "datetime"),
        Column("channel", "Channel", "text"),
        Column("recipient", "To", "text"),
        Column("kind", "Kind", "text"),
        Column("status", "Status", "text"),
        Column("detail", "Detail", "text"),
    ],
    rows=lambda db, p: _messages(db, p, 0, 200),
    paged_rows=lambda db, p, offset, limit: _messages_page(db, p, offset, limit),
))


def _messages_query(db: Session, p: dict):
    from ...models import Message

    # A message has a scheduled time and a sent time and no created time. Which
    # one matters depends on the question: a reminder queued for next Tuesday is
    # not activity today. Reported on when it was sent, falling back to when it
    # was scheduled for the ones that never went.
    when = func.coalesce(Message.sent_at, Message.scheduled_for)
    query = (
        db.query(Message)
        .filter(func.date(when) >= p["date_from"])
        .filter(func.date(when) <= p["date_to"])
    )
    if p.get("failed_only"):
        query = query.filter(Message.status.notin_(("sent", "delivered")))
    return query.order_by(when.desc())


def _messages_shape(db: Session, rows_q):
    if not rows_q:
        return []

    people = {
        pt.id: (pt.first_name + " " + pt.last_name).strip() for pt in
        db.query(Patient).filter(
            Patient.id.in_({m.patient_id for m in rows_q if m.patient_id})).all()
    }
    out = []
    for m in rows_q:
        stamp = m.sent_at or m.scheduled_for
        out.append({
            "date": stamp.isoformat(sep=" ", timespec="minutes") if stamp else "",
            "channel": m.channel or "not recorded",
            "recipient": people.get(m.patient_id) or "no patient on the message",
            "kind": m.message_type or "",
            # An unsent message is not a failure and not a success; saying
            # "queued" beats leaving the cell to be guessed at.
            "status": m.status or ("sent" if m.sent_at else "queued"),
            "detail": (m.detail or m.subject or "")[:120],
        })
    return out


def _messages_page(db: Session, p: dict, offset: int, limit: int):
    """Count and one page, both in the database.

    Written first with .limit(5000), which made the footer report 5,000 as the
    total when there were 7,001 — the third time this catalogue has shipped that
    exact bug. A cap looks like a safety measure and behaves like a lie.
    """
    query = _messages_query(db, p)
    total = query.order_by(None).count()
    return total, _messages_shape(db, query.offset(offset).limit(limit).all())


def _messages(db: Session, p: dict, offset: int = 0, limit: int = 200):
    return _messages_shape(db, _messages_query(db, p).offset(offset).limit(limit).all())


register(Report(
    key="claims_by_pay_office",
    title="Claims by pay office",
    module="Claims",
    purpose="A scheme can settle through several pay offices and they pay at "
            "different speeds. Averaging them together hides the slow one.",
    params=[DATE_FROM, DATE_TO],
    columns=[
        Column("pay_office", "Pay office", "text"),
        Column("batches", "Batches", "number", total=True),
        Column("claims", "Claims", "number", total=True),
        Column("claimed", "Claimed", "money", total=True),
        Column("settled", "Settled", "money", total=True),
        Column("outstanding", "Outstanding", "money", total=True),
        Column("avg_days", "Avg days to settle", "number"),
    ],
    rows=lambda db, p: _by_pay_office(db, p),
))


def _by_pay_office(db: Session, p: dict):
    from ...models import ClaimBatch

    rows_q = (
        db.query(ClaimBatch)
        .filter(func.date(ClaimBatch.created_at) >= p["date_from"])
        .filter(func.date(ClaimBatch.created_at) <= p["date_to"])
        .all()
    )
    offices = {}
    try:
        from ...models import PayOffice

        offices = {o.id: o.name for o in db.query(PayOffice).all()}
    except Exception:
        pass

    groups = {}
    for b in rows_q:
        row = groups.setdefault(b.pay_office_id, {
            "pay_office": offices.get(b.pay_office_id, f"pay office #{b.pay_office_id}"
                                      if b.pay_office_id else "(not recorded)"),
            "batches": 0, "claims": 0, "claimed": 0.0, "settled": 0.0, "_days": [],
        })
        row["batches"] += 1
        row["claims"] += b.claim_count or 0
        row["claimed"] = round(row["claimed"] + (b.total_claimed or 0), 2)
        row["settled"] = round(row["settled"] + (b.total_settled or 0), 2)
        if b.settled_at and b.submitted_at:
            row["_days"].append((b.settled_at.date() - b.submitted_at.date()).days)
    out = []
    for row in groups.values():
        days = row.pop("_days")
        row["avg_days"] = round(sum(days) / len(days), 1) if days else 0
        row["outstanding"] = round(row["claimed"] - row["settled"], 2)
        out.append(row)
    out.sort(key=lambda r: -r["claimed"])
    return out


# Dispensing fees and levies is deliberately not registered.
#
# Claim carries gross, discount, levy and dispensing_fee, and every one of them
# is zero on all 449 claims: the columns exist and nothing writes to them. A
# report over them would render, total, and show zeros, which is
# indistinguishable from "the pharmacy earned no professional fees this period".
#
# The same reasoning kept tariff usage out. A report over data that does not
# exist is a screen that lies quietly, and it is worse than a gap because a gap
# is visible. When claims start carrying fees, this is a thirty-line
# declaration.

register(Report(
    key="markup",
    title="Markup report",
    module="Stock",
    purpose="What each line is marked up by, against what it should be. A "
            "product priced by hand years ago drifts, and nothing points at it.",
    params=[
        Param("below", "Marked up less than (%)", "text", default="",
              help="blank shows everything"),
    ],
    columns=[
        Column("product", "Product", "text"),
        Column("category", "Department", "text"),
        Column("cost", "Cost", "money"),
        Column("price", "Selling", "money"),
        Column("markup", "Markup", "percent"),
        Column("margin", "Margin", "percent"),
        Column("on_hand", "On hand", "number", total=True),
    ],
    rows=lambda db, p: _markup(db, p),
    drill=lambda row: "/products/" + str(row.get("product_id")),
))


def _markup(db: Session, p: dict):
    try:
        below = float(p["below"]) if str(p.get("below") or "").strip() else None
    except (TypeError, ValueError):
        below = None
    rows = []
    for product in db.query(Product).filter(Product.active).all():
        cost = product.cost_price or 0
        price = product.unit_price or 0
        # A line with no cost cannot have a markup, and reporting it as 0%
        # would put it top of a list it does not belong on. Products with no
        # cost price have their own report.
        if cost <= 0 or price <= 0:
            continue
        markup = (price - cost) / cost * 100
        if below is not None and markup >= below:
            continue
        rows.append({
            "product_id": product.id,
            "product": product.name,
            "category": (product.category or "").replace("_", " "),
            "cost": round(cost, 2),
            "price": round(price, 2),
            "markup": round(markup, 1),
            "margin": round((price - cost) / price * 100, 1),
            "on_hand": product.quantity_on_hand or 0,
        })
    rows.sort(key=lambda r: r["markup"])
    return rows


register(Report(
    key="repeats_lapsed",
    title="Repeats not collected",
    module="Dispensary",
    purpose="Repeats that fell due and were never filled. A patient who "
            "stopped collecting a chronic medicine is a clinical problem "
            "before it is a commercial one.",
    params=[Param("overdue_by", "Overdue by more than (days)", "text", default="14")],
    columns=[
        Column("patient", "Patient", "text"),
        Column("phone", "Phone", "text"),
        Column("product", "Medicine", "text"),
        Column("due", "Was due", "date"),
        Column("days", "Days late", "number"),
        Column("remaining", "Repeats left", "number", total=True),
    ],
    rows=lambda db, p: _lapsed(db, p),
    drill=lambda row: "/patients/" + str(row.get("patient_id")),
))


def _lapsed(db: Session, p: dict):
    try:
        overdue = max(1, int(p.get("overdue_by") or 14))
    except (TypeError, ValueError):
        overdue = 14
    cutoff = date.today() - timedelta(days=overdue)

    rows_q = (
        db.query(PrescriptionItem, Prescription, Product)
        .join(Prescription, PrescriptionItem.prescription_id == Prescription.id)
        .join(Product, PrescriptionItem.product_id == Product.id)
        .filter(PrescriptionItem.next_repeat_date.isnot(None))
        .filter(PrescriptionItem.next_repeat_date < cutoff)
        .filter(PrescriptionItem.repeats_used < PrescriptionItem.repeats_allowed)
        .all()
    )
    if not rows_q:
        return []
    people = {
        pt.id: pt for pt in
        db.query(Patient).filter(
            Patient.id.in_({s.patient_id for _i, s, _p in rows_q if s.patient_id})).all()
    }
    today_ = date.today()
    out = []
    for item, script, product in rows_q:
        person = people.get(script.patient_id)
        out.append({
            "patient_id": script.patient_id,
            "patient": ((person.first_name + " " + person.last_name).strip()
                        if person else "walk in"),
            "phone": (person.phone or "") if person else "",
            "product": product.name,
            "due": item.next_repeat_date.isoformat(),
            "days": (today_ - item.next_repeat_date).days,
            "remaining": (item.repeats_allowed or 0) - (item.repeats_used or 0),
        })
    out.sort(key=lambda r: -r["days"])
    return out


register(Report(
    key="invoice_reprints",
    title="Invoice lookup",
    module="Till",
    purpose="Find a sale by number, customer or day, to reprint or query it. "
            "The report somebody runs while a customer waits at the counter.",
    params=[
        DATE_FROM, DATE_TO,
        Param("q", "Sale number or customer", "text"),
    ],
    columns=[
        Column("date", "When", "datetime"),
        Column("sale_number", "Invoice", "code"),
        Column("customer", "Customer", "text"),
        Column("items", "Items", "number", total=True),
        Column("total", "Total", "money", total=True),
        Column("method", "Paid by", "text"),
        Column("status", "Status", "text"),
        Column("cashier", "Served by", "text"),
    ],
    rows=lambda db, p: _invoice_lookup(db, p, 0, 200),
    paged_rows=lambda db, p, offset, limit: _invoice_page(db, p, offset, limit),
))


def _invoice_query(db: Session, p: dict):
    query = (
        db.query(Sale)
        .filter(func.date(Sale.created_at) >= p["date_from"])
        .filter(func.date(Sale.created_at) <= p["date_to"])
    )
    term = str(p.get("q") or "").strip()
    if term:
        like = f"%{term}%"
        matching = {
            pt.id for pt in db.query(Patient).filter(
                (Patient.first_name.ilike(like)) | (Patient.last_name.ilike(like))).all()
        }
        query = query.filter(
            Sale.sale_number.ilike(like) | Sale.patient_id.in_(matching or {-1})
        )
    return query.order_by(Sale.created_at.desc())


def _invoice_shape(db: Session, rows_q):
    if not rows_q:
        return []
    people = {
        pt.id: (pt.first_name + " " + pt.last_name).strip() for pt in
        _fetch(db, Patient, Patient.id,
               {s.patient_id for s in rows_q if s.patient_id})
    }
    users = {
        u.id: (u.full_name or u.username) for u in
        _fetch(db, User, User.id,
               {s.settled_by_id or s.cashier_id for s in rows_q
                if (s.settled_by_id or s.cashier_id)})
    }
    # Batched, because this is reached by the export as well as the screen and
    # the export does not page: a year of sales put fifty thousand ids in one
    # `IN` and the database refused the statement outright.
    counts = {}
    ids = [s.id for s in rows_q]
    for at in range(0, len(ids), ID_CHUNK):
        counts.update(dict(
            db.query(SaleItem.sale_id, func.sum(SaleItem.quantity))
            .filter(SaleItem.sale_id.in_(ids[at:at + ID_CHUNK]))
            .group_by(SaleItem.sale_id).all()
        ))
    return [
        {
            "date": s.created_at.isoformat(sep=" ", timespec="minutes"),
            "sale_number": s.sale_number or ("#" + str(s.id)),
            "customer": people.get(s.patient_id, "(walk-in)"),
            "items": int(counts.get(s.id) or 0),
            "total": round(s.total or 0, 2),
            "method": (s.payment_method or "").replace("_", " "),
            "status": s.status or "",
            "cashier": users.get(s.settled_by_id or s.cashier_id) or "not recorded",
        }
        for s in rows_q
    ]


def _invoice_page(db: Session, p: dict, offset: int, limit: int):
    query = _invoice_query(db, p)
    total = query.order_by(None).count()
    return total, _invoice_shape(db, query.offset(offset).limit(limit).all())


def _invoice_lookup(db: Session, p: dict, offset: int = 0, limit: int = 200):
    return _invoice_shape(db, _invoice_query(db, p).offset(offset).limit(limit).all())


# ------------------------------------------- over the newly recorded data

register(Report(
    key="bin_locations",
    title="Stock by bin location",
    module="Stock",
    purpose="What sits where, in bin order. A picking list in bin order is "
            "walked once; the same list in product order is walked three times.",
    params=[Param("bin", "Bin starts with", "text")],
    columns=[
        Column("bin_location", "Bin", "code"),
        Column("product", "Product", "text"),
        Column("on_hand", "On hand", "number", total=True),
        Column("value", "Value at cost", "money", total=True),
    ],
    rows=lambda db, p: _bins(db, p),
    drill=lambda row: "/products/" + str(row.get("product_id")),
))


def _bins(db: Session, p: dict):
    query = db.query(Product).filter(Product.active)
    prefix = str(p.get("bin") or "").strip()
    if prefix:
        query = query.filter(Product.bin_location.ilike(prefix + "%"))
    rows = []
    unassigned = 0
    for product in query.all():
        if not (product.bin_location or "").strip():
            unassigned += 1
            continue
        rows.append({
            "product_id": product.id,
            "bin_location": product.bin_location,
            "product": product.name,
            "on_hand": product.quantity_on_hand or 0,
            "value": valuation.at_cost(product),
        })
    rows.sort(key=lambda r: (r["bin_location"], r["product"]))
    if unassigned and not prefix:
        # Stated as a row rather than left out. A picking list that silently
        # omits everything without a bin is a picking list that misses stock.
        rows.append({
            "product_id": None,
            "bin_location": "(no bin set)",
            "product": f"{unassigned} product(s) have no bin location recorded",
            "on_hand": 0, "value": 0,
        })
    return rows


register(Report(
    key="stock_take_variance",
    title="Stock take variance",
    module="Stock",
    purpose="What the shelves held against what the system believed. This is "
            "where shrinkage becomes visible. A till can reconcile perfectly "
            "while stock walks out of the back.",
    params=[DATE_FROM, DATE_TO],
    step_up=True,
    columns=[
        Column("reference", "Count", "code"),
        Column("date", "Counted", "date"),
        Column("product", "Product", "text"),
        Column("expected", "System said", "number", total=True),
        Column("counted", "Actually there", "number", total=True),
        Column("variance", "Variance", "number", total=True),
        Column("value", "Value", "money", total=True),
        Column("counted_by", "Counted by", "text"),
        Column("note", "Note", "text"),
    ],
    rows=lambda db, p: _take_variance(db, p),
))


def _take_variance(db: Session, p: dict):
    from ...models import StockTake, StockTakeLine

    rows_q = (
        db.query(StockTakeLine, StockTake)
        .join(StockTake, StockTake.id == StockTakeLine.stock_take_id)
        .filter(func.date(StockTakeLine.counted_at) >= p["date_from"])
        .filter(func.date(StockTakeLine.counted_at) <= p["date_to"])
        .all()
    )
    if not rows_q:
        return []
    products = {
        pr.id: pr.name for pr in
        db.query(Product).filter(
            Product.id.in_({l.product_id for l, _t in rows_q})).all()
    }
    users = {
        u.id: (u.full_name or u.username) for u in
        db.query(User).filter(
            User.id.in_({l.counted_by_id for l, _t in rows_q if l.counted_by_id})).all()
    }
    out = []
    for line, take in rows_q:
        variance = line.variance
        # Lines that agreed are left out. A variance report listing everything
        # that matched is a report nobody reads to the end, and the ones that
        # matched are exactly the ones needing no attention.
        if variance == 0:
            continue
        out.append({
            "reference": take.reference,
            "date": line.counted_at.date().isoformat() if line.counted_at else "",
            "product": products.get(line.product_id, "#" + str(line.product_id)),
            "expected": line.expected,
            "counted": line.counted,
            "variance": variance,
            "value": round(variance * (line.unit_cost or 0), 2),
            "counted_by": users.get(line.counted_by_id) or "not recorded",
            "note": line.note or "",
        })
    out.sort(key=lambda r: r["value"])
    return out


register(Report(
    key="script_change_history",
    title="Script change history",
    module="Dispensary",
    purpose="What was altered on a script after capture, from what to what, by "
            "whom and why. The question asked precisely when something has "
            "gone wrong.",
    params=[DATE_FROM, DATE_TO,
            Param("field", "Field", "text", help="quantity, dosage_instructions…")],
    step_up=True,
    columns=[
        Column("date", "When", "datetime"),
        Column("rx_number", "Script", "code"),
        Column("patient", "Patient", "text"),
        Column("field", "Changed", "text"),
        Column("old_value", "From", "text"),
        Column("new_value", "To", "text"),
        Column("reason", "Reason given", "text"),
        Column("changed_by", "By", "text"),
    ],
    rows=lambda db, p: _script_changes(db, p),
))


def _script_changes(db: Session, p: dict):
    from ...models import ScriptChange

    query = (
        db.query(ScriptChange, Prescription)
        .join(Prescription, Prescription.id == ScriptChange.prescription_id)
        .filter(func.date(ScriptChange.changed_at) >= p["date_from"])
        .filter(func.date(ScriptChange.changed_at) <= p["date_to"])
    )
    if p.get("field"):
        query = query.filter(ScriptChange.field.ilike("%" + str(p["field"]) + "%"))
    rows_q = query.order_by(ScriptChange.changed_at.desc()).all()
    if not rows_q:
        return []
    people = {
        pt.id: (pt.first_name + " " + pt.last_name).strip() for pt in
        db.query(Patient).filter(
            Patient.id.in_({s.patient_id for _c, s in rows_q if s.patient_id})).all()
    }
    users = {
        u.id: (u.full_name or u.username) for u in
        db.query(User).filter(
            User.id.in_({c.changed_by_id for c, _s in rows_q if c.changed_by_id})).all()
    }
    return [
        {
            "date": c.changed_at.isoformat(sep=" ", timespec="minutes"),
            "rx_number": script.rx_number or ("#" + str(script.id)),
            "patient": people.get(script.patient_id) or "no patient on the script",
            "field": (c.field or "").replace("_", " "),
            "old_value": (c.old_value or "(blank)")[:80],
            "new_value": (c.new_value or "(blank)")[:80],
            "reason": c.reason or "",
            "changed_by": users.get(c.changed_by_id) or "not recorded",
        }
        for c, script in rows_q
    ]


# --------------------------------------------------------------- regulated pricing
#
# `sep_price` is the published maximum for a product and `mmap_price` the
# reference price for its molecule. Both columns existed for weeks with a value
# of 0 on all 545 products, because the price-file importer aliased a SEP column
# to the selling price instead of to its own field. pricing.py caps scheme
# charges at the MMAP but only when it is above zero, so that cap had never once
# applied.
#
# Two reports rather than one, deliberately. A breach report that returns nothing
# reads as "we comply with every published price" when it can equally mean "no
# published prices have ever been loaded", and those two states could not be
# told apart from the screen. The coverage report is what distinguishes them, and
# it is named in the breach report's purpose so whoever reads an empty table
# knows where to look.

register(Report(
    key="price_ceiling_breaches",
    title="Prices above the published maximum",
    module="Stock",
    # WHY IT EXISTS AND WHAT IT MUST NOT BE READ AS - moved off the printed
    # page, where it was three sentences of reasoning above the figures the
    # reader opened the document for. Kept here, because it is all true and
    # the next person to change this report needs it:
    #
    #  An empty list here means one of two things, nothing is overpriced, or
    #  no ceilings have been imported. So read it next to 'Published price
    #  coverage'.
    purpose="Every product being sold for more than its published ceiling.",
    params=[
        Param("basis", "Compare against", "select", default="sep", options=lambda db: [
            {"value": "sep", "label": "Published maximum (SEP)"},
            {"value": "mmap", "label": "Reference price (MMAP)"},
        ]),
    ],
    columns=[
        Column("product", "Product", "text"),
        Column("nappi", "NAPPI", "code"),
        Column("price", "Selling price", "money"),
        Column("ceiling", "Maximum", "money"),
        Column("over_by", "Over by", "money", total=True),
        Column("over_pct", "Over by", "percent"),
        Column("on_hand", "On hand", "number", total=True),
    ],
    rows=lambda db, p: _price_ceiling_breaches(db, p),
    drill=lambda row: f"/products/{row.get('product_id')}",
))


def _price_ceiling_breaches(db: Session, p: dict):
    mmap = (p.get("basis") or "sep") == "mmap"
    ceiling = Product.mmap_price if mmap else Product.sep_price
    rows = (
        db.query(Product)
        # Zero is not a ceiling of nothing, it is an absent ceiling. Comparing
        # against it would report every priced product as a breach.
        .filter(ceiling > 0)
        .filter(Product.unit_price > ceiling)
        .filter(Product.active.is_(True))
        .order_by((Product.unit_price - ceiling).desc())
        .all()
    )
    out = []
    for product in rows:
        cap = (product.mmap_price if mmap else product.sep_price) or 0
        over = round((product.unit_price or 0) - cap, 2)
        out.append({
            "product_id": product.id,
            "product": product.name,
            "nappi": product.nappi_code or "",
            "price": round(product.unit_price or 0, 2),
            "ceiling": round(cap, 2),
            "over_by": over,
            "over_pct": round(over / cap * 100, 1) if cap else None,
            "on_hand": product.quantity_on_hand or 0,
        })
    return out


register(Report(
    key="published_price_coverage",
    title="Published price coverage",
    module="Stock",
    # WHY IT EXISTS AND WHAT IT MUST NOT BE READ AS - moved off the printed
    # page, where it was three sentences of reasoning above the figures the
    # reader opened the document for. Kept here, because it is all true and
    # the next person to change this report needs it:
    #
    #  This is the report that tells you whether a clean compliance check
    #  means compliance or means an empty column.
    purpose="How much of the catalogue has a published maximum and a "
            "reference price at all.",
    columns=[
        Column("measure", "Measure", "text"),
        # No footer total. Each row counts the same catalogue a different way and
        # one product can appear in two of them, so a sum reported 1,068 products
        # in a catalogue of 534 — the same meaningless-total mistake as the
        # balance sheet whose columns added to six times its assets.
        Column("products", "Products", "number"),
        Column("share", "Share of catalogue", "percent"),
    ],
    rows=lambda db, p: _published_price_coverage(db, p),
))


def _published_price_coverage(db: Session, p: dict):
    active = db.query(func.count(Product.id)).filter(Product.active.is_(True)).scalar() or 0

    def counted(condition):
        return db.query(func.count(Product.id)).filter(
            Product.active.is_(True)).filter(condition).scalar() or 0

    has_sep = counted(Product.sep_price > 0)
    has_mmap = counted(Product.mmap_price > 0)
    neither = counted((func.coalesce(Product.sep_price, 0) <= 0)
                      & (func.coalesce(Product.mmap_price, 0) <= 0))

    def row(measure, n):
        return {
            "measure": measure,
            "products": n,
            # Share of the active catalogue, so the rows do not sum to 100% and
            # are not presented as though they should: a product can have both.
            "share": round(n / active * 100, 1) if active else None,
        }

    return [
        row("Active products in the catalogue", active),
        row("With a published maximum (SEP)", has_sep),
        row("With a reference price (MMAP)", has_mmap),
        row("With neither", neither),
    ]


# ------------------------------------------------------------ scheme exposure
#
# A scheme that pays ninety days late is borrowing from the dispensary, and the
# pharmacy had nowhere to say how much of that it was prepared to carry.
# `medical_aids.credit_limit` records the agreed ceiling; this reports the
# outstanding balance against it.
#
# Unsettled value is claimed minus settled, matching "Claims by scheme" so the
# two cannot disagree on screen. Deliberately not approved-minus-settled: what a
# scheme has approved is what it admits it owes, and the pharmacy's exposure is
# everything it has dispensed and not been paid for, including what is still
# being argued about.

register(Report(
    key="scheme_exposure",
    title="Scheme exposure against credit limit",
    module="Claims",
    # WHY IT EXISTS AND WHAT IT MUST NOT BE READ AS - moved off the printed
    # page, where it was three sentences of reasoning above the figures the
    # reader opened the document for. Kept here, because it is all true and
    # the next person to change this report needs it:
    #
    #  A limit of zero means none has been set, it is not a limit of
    #  nothing, and those rows are marked rather than treated as breaches.
    #  Counted from the claims themselves; 'Debtors' counts the same money
    #  from the posted ledger, so the two answer slightly differently
    #  whenever a claim has been raised but not yet posted.
    purpose="What each scheme owes, against what the pharmacy agreed to "
            "carry.",
    columns=[
        Column("scheme", "Scheme", "text"),
        Column("outstanding", "Outstanding", "money", total=True),
        Column("limit", "Credit limit", "money"),
        Column("headroom", "Headroom", "money"),
        Column("used_pct", "Limit used", "percent"),
        Column("oldest_days", "Oldest unpaid (days)", "number"),
        Column("claims", "Open claims", "number", total=True),
        Column("state", "State", "text"),
    ],
    rows=lambda db, p: _scheme_exposure(db, p),
))


def _scheme_exposure(db: Session, p: dict):
    from ...models import Claim, MedicalAid

    # One grouped query rather than a claim-by-claim walk. The claims table is
    # the largest in the system and three earlier reports had to be rewritten
    # after the browser gave up waiting on exactly this shape of loop.
    rows = (
        db.query(
            Claim.medical_aid_id,
            func.count(Claim.id),
            func.coalesce(func.sum(Claim.amount_claimed), 0.0),
            func.coalesce(func.sum(Claim.settled_amount), 0.0),
            func.min(Claim.created_at),
        )
        .filter(Claim.status != "rejected")
        .group_by(Claim.medical_aid_id)
        .all()
    )

    today_ = date.today()
    out = []
    for aid_id, count, claimed, settled, oldest in rows:
        outstanding = round(float(claimed or 0) - float(settled or 0), 2)
        # A scheme that has paid everything is not exposure and does not belong
        # on a list of what is owed.
        if outstanding <= 0.005:
            continue
        aid = db.get(MedicalAid, aid_id) if aid_id else None
        limit = round(float(getattr(aid, "credit_limit", 0) or 0), 2)
        oldest_days = (today_ - oldest.date()).days if oldest else None
        out.append({
            "scheme": aid.name if aid else "Unattributed",
            "outstanding": outstanding,
            "limit": limit or None,
            "headroom": round(limit - outstanding, 2) if limit else None,
            "used_pct": round(outstanding / limit * 100, 1) if limit else None,
            "oldest_days": oldest_days,
            "claims": int(count or 0),
            "state": ("No limit set" if not limit
                      else "Over limit" if outstanding > limit
                      else "Near limit" if outstanding >= limit * 0.8
                      else "Within limit"),
        })
    # Breaches first, then the largest exposure. Somebody opening this report is
    # looking for what to chase, not for an alphabetical list of schemes.
    order = {"Over limit": 0, "Near limit": 1, "Within limit": 2, "No limit set": 3}
    out.sort(key=lambda r: (order[r["state"]], -r["outstanding"]))
    return out


# ----------------------------------------------------------------- tariff usage
#
# I had this listed as blocked on a schema decision for weeks: claims carry no
# tariff column, so there was nowhere to read usage from. That was wrong. Every
# claim submitted through the gateway is kept whole in
# `gateway_transactions.request_json` for dispute and audit, tariff lines
# included — 1,918 claims across three codes were sitting there the entire time.
#
# Read from the stored payloads rather than from a new column, because a new
# column only knows about claims submitted after it exists and would report
# nothing for all the history that is already here. The parse is the cost of
# that: a few thousand small documents per run, on a report nobody opens in a
# hot path.
#
# Out-of-band charging is the point of the report. The gateway refuses a line
# priced outside its negotiated band at submission time, so a breach here means
# the band moved afterwards — a renegotiated tariff, or a book loaded for a new
# financial year, and every claim already submitted at the old price is now
# wrong in the funder's eyes.

register(Report(
    key="tariff_usage",
    title="Tariff usage",
    module="Claims",
    # WHY IT EXISTS AND WHAT IT MUST NOT BE READ AS - moved off the printed
    # page, where it was three sentences of reasoning above the figures the
    # reader opened the document for. Kept here, because it is all true and
    # the next person to change this report needs it:
    #
    #  Which AHFoZ tariff codes the pharmacy actually bills, how much they
    #  brought in, and any line priced outside the band published for it.
    #  Read from submitted claims, so it covers what was really sent.
    purpose="Which AHFoZ tariff codes the pharmacy bills, what they brought "
            "in, and any line priced outside its band.",
    params=[DATE_FROM, DATE_TO],
    columns=[
        Column("tariff_code", "Code", "code"),
        Column("description", "Service", "text"),
        Column("claims", "Claims", "number", total=True),
        Column("lines", "Lines", "number", total=True),
        Column("quantity", "Quantity", "number", total=True),
        Column("charged", "Charged", "money", total=True),
        Column("average", "Average price", "money"),
        Column("band", "Published band", "text"),
        Column("out_of_band", "Outside band", "number", total=True),
    ],
    rows=lambda db, p: _tariff_usage(db, p),
))


def _tariff_usage(db: Session, p: dict):
    import json as _json

    from ...models import GatewayTransaction, Tariff

    rows = (
        db.query(GatewayTransaction.request_json)
        .filter(GatewayTransaction.kind == "claim")
        .filter(GatewayTransaction.request_json != "")
        .filter(func.date(GatewayTransaction.created_at) >= p["date_from"])
        .filter(func.date(GatewayTransaction.created_at) <= p["date_to"])
        .all()
    )

    book = {t.tariff_code: t for t in db.query(Tariff).filter(Tariff.active).all()}
    groups: dict[str, dict] = {}

    for (raw,) in rows:
        try:
            payload = _json.loads(raw)
        except (ValueError, TypeError):
            # A payload we cannot read is not a reason to fail the whole report,
            # but it is counted rather than skipped in silence.
            groups.setdefault("(unreadable)", {
                "tariff_code": "(unreadable)", "description": "Payload could not be parsed",
                "claims": 0, "lines": 0, "quantity": 0.0, "charged": 0.0, "out_of_band": 0,
            })["claims"] += 1
            continue

        seen_in_this_claim = set()
        for line in payload.get("claim_lines") or []:
            if not isinstance(line, dict):
                continue
            code = (line.get("tariff_code") or "").strip()
            if not code:
                continue
            group = groups.setdefault(code, {
                "tariff_code": code,
                "description": (book[code].description if code in book
                                else line.get("description") or ""),
                "claims": 0, "lines": 0, "quantity": 0.0, "charged": 0.0,
                "out_of_band": 0,
            })
            # A claim with three lines on one code is one claim, not three.
            if code not in seen_in_this_claim:
                group["claims"] += 1
                seen_in_this_claim.add(code)
            group["lines"] += 1
            group["quantity"] += float(line.get("quantity") or 0)
            group["charged"] = round(group["charged"] + float(line.get("total_price") or 0), 2)

            tariff = book.get(code)
            if tariff:
                low = tariff.min_price or tariff.unit_price or 0
                high = tariff.max_price or tariff.unit_price or 0
                unit = float(line.get("unit_price") or 0)
                if high and not (low - 0.005 <= unit <= high + 0.005):
                    group["out_of_band"] += 1

    out = []
    for group in groups.values():
        tariff = book.get(group["tariff_code"])
        if tariff:
            low = tariff.min_price or tariff.unit_price or 0
            high = tariff.max_price or tariff.unit_price or 0
            group["band"] = (f"{low:.2f}–{high:.2f} {tariff.currency_code}".strip()
                            if high else "")
        else:
            # Billed against a code that is not in the active book. Named, not
            # blanked: it is the most interesting row on the report.
            group["band"] = "not in the active book"
        group["quantity"] = round(group["quantity"], 2)
        group["average"] = (round(group["charged"] / group["quantity"], 2)
                            if group["quantity"] else None)
        out.append(group)

    out.sort(key=lambda r: (-r["out_of_band"], -r["charged"]))
    return out


register(Report(
    key="write_off_reasons",
    title="What stock was written off for",
    module="Stock",
    # WHY IT EXISTS AND WHAT IT MUST NOT BE READ AS - moved off the printed
    # page, where it was three sentences of reasoning above the figures the
    # reader opened the document for. Kept here, because it is all true and
    # the next person to change this report needs it:
    #
    #  Where stock goes when it does not go to a patient. Damage, expiry,
    #  recall and theft are four different problems with four different
    #  answers, and until the reason was recorded as a code they could only
    #  be told apart by reading notes.
    purpose="Where stock went when it did not go to a patient, by reason.",
    params=[DATE_FROM, DATE_TO],
    columns=[
        Column("why", "Reason", "text"),
        Column("lines", "Times", "number", total=True),
        Column("units", "Units", "number", total=True),
        Column("value", "Value at cost", "money", total=True),
        Column("worst", "Most of it", "text"),
    ],
    rows=lambda db, p: _write_off_reasons(db, p),
))


def _write_off_reasons(db: Session, p: dict):
    """Grouped by reason, with the line that lost the most under each.

    The single figure a pharmacy wants from this is which of the four is
    costing them, and the second is what to do about it. "Expiry, 4,180.00"
    leads to a conversation about ordering; the same money under "theft" leads
    to a different one entirely. Naming the worst line under each is what
    turns the total into something somebody can act on this week.
    """
    rows = (
        db.query(StockMovement, Product)
        .join(Product, Product.id == StockMovement.product_id)
        .filter(StockMovement.reason_code != "",
                StockMovement.quantity_delta < 0)
        .filter(func.date(StockMovement.created_at) >= p["date_from"])
        .filter(func.date(StockMovement.created_at) <= p["date_to"])
        .all()
    )
    groups: dict[str, dict] = {}
    worst: dict[str, dict] = {}
    for movement, product in rows:
        units = abs(movement.quantity_delta or 0)
        value = valuation.at_cost(product, units)
        row = groups.setdefault(movement.reason_code, {
            "why": stock_reasons.label(movement.reason_code),
            "lines": 0, "units": 0, "value": 0.0, "worst": "",
        })
        row["lines"] += 1
        row["units"] += units
        row["value"] = round(row["value"] + value, 2)
        seen = worst.get(movement.reason_code)
        if seen is None or value > seen["value"]:
            worst[movement.reason_code] = {"name": product.name, "value": value}

    for code, row in groups.items():
        top = worst.get(code)
        if top and row["value"] > 0:
            share = top["value"] / row["value"] * 100
            row["worst"] = f"{top['name']} ({share:.0f}%)"
    return sorted(groups.values(), key=lambda r: -r["value"])


register(Report(
    key="sep_compliance",
    title="Against the published maximum",
    module="Stock",
    # WHY IT EXISTS AND WHAT IT MUST NOT BE READ AS - moved off the printed
    # page, where it was three sentences of reasoning above the figures the
    # reader opened the document for. Kept here, because it is all true and
    # the next person to change this report needs it:
    #
    #  The blueprint asks for this at goods receipt; it is also worth asking
    #  of the shelf, because a price loaded once from a supplier file stays
    #  wrong until somebody looks.
    purpose="Lines bought or sold above the published Single Exit Price.",
    params=[Param("what", "Compare", "text", default="cost",
                  help="cost, retail or both")],
    columns=[
        Column("product", "Product", "text"),
        Column("sep", "Regulated maximum", "money"),
        Column("cost", "What we pay", "money"),
        Column("retail", "What we charge", "money"),
        Column("over", "Over by", "money", total=True),
        Column("says", "What it says", "text"),
    ],
    rows=lambda db, p: _sep_compliance(db, p),
    drill=lambda row: "/products/" + str(row.get("product_id")),
))


def _sep_compliance(db: Session, p: dict):
    """Where a line breaches the published maximum, on cost or on price.

    TWO COMPARISONS, AND ONLY ONE OF THEM IS UNAMBIGUOUS

    COST is the default, and it is the one to act on. A wholesaler invoicing
    above a published maximum has overcharged, the amount is arithmetic, and
    it is recoverable. On this catalogue that is 131 lines and a thousand
    dollars, which is a morning's work and a real thousand dollars.

    RETAIL is offered and is NOT the default, because what it means depends on
    a jurisdiction. In South Africa the single exit price is what a
    manufacturer may charge, and a pharmacy adds a regulated dispensing fee on
    top, so selling above SEP is ordinary and lawful. Zimbabwe does not
    operate SEP that way at all, which is why the model documents `sep_price`
    as left blank rather than invented. On this pharmacy's data the column
    tracks cost closely, which suggests it holds a list price rather than a
    retail ceiling.

    Defaulting to retail would have put 1,113 lines on a compliance report,
    most of them an ordinary markup, and a compliance report that cries wolf
    a thousand times is one nobody opens the day it is right. So the wording
    says what is measured and not what it proves.

    Only lines that HAVE a maximum are considered: 9,606 of this catalogue's
    16,457 carry one, and the rest are silent rather than passing.
    """
    what = str(p.get("what") or "both").strip().lower()
    rows = (
        db.query(Product)
        .filter(Product.active, Product.sep_price > 0)
        .all()
    )
    out = []
    for product in rows:
        sep = round(product.sep_price or 0.0, 2)
        cost = round(product.cost_price or 0.0, 2)
        retail = round(product.unit_price or 0.0, 2)
        faults = []
        over = 0.0
        if what in ("both", "cost") and cost > sep:
            faults.append(f"the supplier is charging {cost - sep:,.2f} above the "
                          "published maximum, which is recoverable")
            over = max(over, cost - sep)
        if what in ("both", "retail") and retail > sep:
            # Stated as a fact rather than as a breach. See the note above.
            faults.append(f"priced {retail - sep:,.2f} above the published "
                          "maximum, before any dispensing fee")
            over = max(over, retail - sep)
        if not faults:
            continue
        out.append({
            "product_id": product.id,
            "product": product.name,
            "sep": sep, "cost": cost, "retail": retail,
            "over": round(over, 2),
            "says": " and ".join(faults).capitalize() + ".",
        })
    out.sort(key=lambda r: -r["over"])
    return out


register(Report(
    key="controlled_stock_sheet",
    title="Controlled medicines stock sheet",
    module="Dispensary",
    purpose=f"Opening and closing balances for {schedule_policy.range_for(5, 6)} "
            "lines, with "
            "what went out between them. What an inspector asks for, and the "
            "arithmetic they check first.",
    params=[DATE_FROM, DATE_TO],
    step_up=True,
    columns=[
        Column("product", "Medicine", "text"),
        Column("schedule", "Sch", "text"),
        Column("opening", "Opening", "number", total=True),
        Column("received", "Received", "number", total=True),
        Column("dispensed", "Dispensed", "number", total=True),
        Column("adjusted", "Adjusted", "number", total=True),
        Column("closing", "Closing", "number", total=True),
        Column("on_hand", "On the shelf", "number", total=True),
        Column("agrees", "Reconciles", "text"),
    ],
    rows=lambda db, p: _controlled_stock_sheet(db, p),
    drill=lambda row: "/products/" + str(row.get("product_id")),
))


def _controlled_stock_sheet(db: Session, p: dict):
    """Opening, received, dispensed, closing, per controlled line.

    WHY IT IS NOT BUILT ON THE REGISTER

    There is a controlled-substances register in this system, it is the right
    place for this, and on the pharmacy this was written for it holds NOTHING:
    zero entries against 115 Schedule 5 lines and 3,354 controlled dispensings
    on file. The register is written as medicines are dispensed live, and a
    pharmacy that brought two years of history in has none of it. A stock
    sheet built on that source would print zeroes for a shop that has been
    dispensing pethidine all year, which is worse than printing nothing.

    So it is built on what is actually recorded: the dispensings themselves,
    the receipts on the stock ledger, and the shelf figure now.

    RECEIPTS ARE OFTEN ZERO HERE, AND THAT IS THE DATA SPEAKING

    An invoice import writes no stock movements, so a pharmacy that brought
    its history in has no receipts on the ledger for the period, and the
    opening balance absorbs them: it is derived by winding today's shelf back
    through what is recorded. The figures still reconcile and the shape is
    still right, but a period with no receipts against heavy dispensing means
    the receiving was done in the old system, not that nothing arrived.

    WHY CLOSING AND ON THE SHELF ARE BOTH SHOWN

    Closing is derived — the shelf now, wound back through what moved in the
    period. On the shelf is what the record says today. They should be the
    same number by definition, and where they are not it means something moved
    without being written down, which is the single thing an inspector is
    looking for. Showing one without the other would hide exactly that, so
    both are printed and the last column says whether they agree.
    """
    products = (
        db.query(Product)
        .filter(Product.active, Product.schedule >= 5)
        .all()
    )
    if not products:
        return []
    ids = [p.id for p in products]

    dispensed = dict(
        db.query(PrescriptionItem.product_id, func.coalesce(func.sum(Dispensing.quantity), 0))
        .join(Dispensing, Dispensing.prescription_item_id == PrescriptionItem.id)
        .filter(PrescriptionItem.product_id.in_(ids))
        .filter(func.date(Dispensing.dispensed_at) >= p["date_from"])
        .filter(func.date(Dispensing.dispensed_at) <= p["date_to"])
        .group_by(PrescriptionItem.product_id).all()
    )
    received = dict(
        db.query(StockMovement.product_id,
                 func.coalesce(func.sum(StockMovement.quantity_delta), 0))
        .filter(StockMovement.product_id.in_(ids),
                StockMovement.movement_type == "receive")
        .filter(func.date(StockMovement.created_at) >= p["date_from"])
        .filter(func.date(StockMovement.created_at) <= p["date_to"])
        .group_by(StockMovement.product_id).all()
    )
    # Anything else that moved: adjustments, write-offs, transfers. Kept out of
    # the three named columns and used only to test whether they add up,
    # because a stock sheet that quietly folds a write-off into "dispensed" is
    # a stock sheet that hides a loss inside a lawful figure.
    other = dict(
        db.query(StockMovement.product_id,
                 func.coalesce(func.sum(StockMovement.quantity_delta), 0))
        .filter(StockMovement.product_id.in_(ids),
                StockMovement.movement_type.notin_(("receive", "sale")))
        .filter(func.date(StockMovement.created_at) >= p["date_from"])
        .filter(func.date(StockMovement.created_at) <= p["date_to"])
        .group_by(StockMovement.product_id).all()
    )

    rows = []
    for product in products:
        out = int(dispensed.get(product.id, 0) or 0)
        took_in = int(received.get(product.id, 0) or 0)
        moved = int(other.get(product.id, 0) or 0)
        on_hand = int(product.quantity_on_hand or 0)
        # Wind the shelf back over the period to get where it started.
        opening = on_hand - took_in - moved + out
        closing = opening + took_in + moved - out
        agrees = closing == on_hand
        if not (out or took_in or moved or on_hand):
            continue          # a controlled line nobody has touched or holds
        rows.append({
            "product_id": product.id,
            "product": product.name,
            "schedule": schedule_policy.code_for(product.schedule),
            "opening": opening,
            "received": took_in,
            "dispensed": out,
            # SHOWN, because otherwise the row does not add up on the page.
            #
            # The first version computed adjustments and kept them out of the
            # printed columns, so a line read "opening 8,137, received 0,
            # dispensed 8,137, closing 21" — which is arithmetic an inspector
            # does in their head and finds wrong. The 21 was a write-off
            # nobody could see. A stock sheet whose own figures do not
            # reconcile in public is worse than no stock sheet.
            "adjusted": moved,
            "closing": closing,
            "on_hand": on_hand,
            "agrees": "Yes" if agrees else f"No, out by {abs(closing - on_hand)}",
        })
    rows.sort(key=lambda r: (r["agrees"] == "Yes", -r["dispensed"]))
    return rows

# ------------------------------------------------ what the shelves are earning
#
# WHY THESE ARE HERE AND NOT ONLY ON THE SCREEN THEY WERE BUILT FOR.
#
# `services/movement` has answered the buying question since it was written -
# which lines earn their shelf space and which are eating the float - and it
# was reachable from exactly one page, which offered an Export button that
# exported the product catalogue instead. So the most useful analysis in the
# stock module could not be taken out of the building at all, and the figure
# the whole thing exists for could not be put in front of anybody who was not
# sitting at that screen.
#
# Declared here, it is in the catalogue beside the other ninety-seven: it runs
# from the reports index, it exports as a document, a workbook and a CSV
# through one route, it is charted by the same rules as everything else, and
# the screen it came from can go on drawing its own richer tables. Nothing is
# computed twice - both call `movement.analyse`.

register(Report(
    key="shelf_performance",
    title="What the shelves are earning",
    module="Stock",
    # WHY IT EXISTS AND WHAT IT MUST NOT BE READ AS - moved off the printed
    # page, where it was three sentences of reasoning above the figures the
    # reader opened the document for. Kept here, because it is all true and
    # the next person to change this report needs it:
    #
    #  Which lines earn the money tied up in them. Gross profit per dollar
    #  of stock held is the column a buying decision turns on, and it is the
    #  one a units-sold report cannot show: a line with a lovely margin that
    #  sells twice a year looks healthy by every other measure on this page.
    purpose="Which lines earn the money tied up in them, as gross profit "
            "per dollar of stock held.",
    params=[
        Param("days", "Over the last (days)", "text", default="90"),
        BRANCH,
        Param("limit", "Lines", "text", default="200"),
    ],
    columns=[
        Column("product", "Product", "text"),
        Column("department", "Department", "text"),
        Column("units", "Units out", "number", total=True),
        Column("occasions", "Times asked for", "number", total=True),
        Column("revenue", "Revenue", "money", total=True),
        Column("profit", "Gross profit", "money", total=True),
        Column("margin", "Margin", "percent"),
        Column("on_hand", "On hand", "number"),
        Column("held_at_cost", "Tied up", "money", total=True),
        Column("days_cover", "Days of cover", "number"),
        Column("gmroi", "Return per dollar held", "number"),
    ],
    rows=lambda db, p: _shelf_performance(db, p),
    drill=lambda row: f"/products/{row.get('product_id')}",
))


def _shelf_performance(db: Session, p: dict):
    from .. import movement

    def whole(key, fallback):
        try:
            return max(1, int(p.get(key) or fallback))
        except (TypeError, ValueError):
            return fallback

    report = movement.analyse(
        db, days=whole("days", 90), limit=whole("limit", 200),
        branch_id=int(p["branch_id"]) if p.get("branch_id") else None)
    return report.get("products", [])


register(Report(
    key="dead_money",
    title="Money that is not moving",
    module="Stock",
    # WHY IT EXISTS AND WHAT IT MUST NOT BE READ AS - moved off the printed
    # page, where it was three sentences of reasoning above the figures the
    # reader opened the document for. Kept here, because it is all true and
    # the next person to change this report needs it:
    #
    #  This is cash the pharmacy has already spent and cannot spend again,
    #  and it is the single most expensive thing in a dispensary that nobody
    #  is looking at.
    purpose="Stock that has not left the shelf in the period, valued at "
            "what it cost.",
    params=[
        Param("days", "No movement for (days)", "text", default="90"),
        BRANCH,
    ],
    columns=[
        Column("product", "Product", "text"),
        Column("department", "Department", "text"),
        Column("on_hand", "On hand", "number", total=True),
        Column("held_at_cost", "Tied up", "money", total=True),
        Column("movement", "Standing", "text"),
    ],
    rows=lambda db, p: _dead_money(db, p),
    drill=lambda row: f"/products/{row.get('product_id')}",
))


def _dead_money(db: Session, p: dict):
    from .. import movement

    try:
        days = max(1, int(p.get("days") or 90))
    except (TypeError, ValueError):
        days = 90
    report = movement.analyse(
        db, days=days, limit=5000,
        branch_id=int(p["branch_id"]) if p.get("branch_id") else None)
    rows = report.get("dead", [])
    # Worth the most first. A list of dead lines sorted by name is a list; the
    # same list sorted by what it cost is a decision about which four to
    # return this week.
    return sorted(rows, key=lambda r: -(r.get("held_at_cost") or 0))

# -------------------------------------------------------- between the branches
#
# A GROUP THAT MOVES STOCK BETWEEN SHOPS AND CANNOT REPORT ON IT.
#
# Inter-branch transfers have had screens, documents, a count sheet and a
# discrepancy record for some time, and not one line in the report catalogue.
# So the three questions a head office actually asks about them - what is on
# the road right now, where did the stock go this month, and which counts
# disagreed and are still unsettled - could only be answered by opening the
# transfers screen and reading it, one branch at a time, which is the thing a
# report exists to stop.
#
# Stock in transit is money the group owns and cannot sell, and a count that
# two branches disagree about is an argument that ages into a stocktake
# variance nobody can explain. Both belong on paper.

register(Report(
    key="stock_in_transit",
    title="Stock on the road",
    module="Stock",
    # WHY IT EXISTS AND WHAT IT MUST NOT BE READ AS - moved off the printed
    # page, where it was three sentences of reasoning above the figures the
    # reader opened the document for. Kept here, because it is all true and
    # the next person to change this report needs it:
    #
    #  This is stock the group owns and nobody can sell, and every line on
    #  it is either still in a van or lost.
    purpose="Lines despatched from one branch and not yet counted in at the "
            "other.",
    params=[BRANCH],
    columns=[
        Column("reference", "Note", "text"),
        # NOT "Sent", which is what the quantity column is called. Two
        # columns of the same name in one table is a table nobody can quote a
        # figure out of, and the chart drawn from it was headed "At cost by
        # sent".
        Column("despatched", "Despatched", "date"),
        Column("days", "Days out", "number"),
        Column("from_branch", "From", "text"),
        Column("to_branch", "To", "text"),
        Column("product", "Product", "text"),
        Column("quantity", "Sent", "number", total=True),
        Column("received", "Counted in", "number", total=True),
        Column("outstanding", "Still out", "number", total=True),
        Column("value", "At cost", "money", total=True),
    ],
    rows=lambda db, p: _in_transit(db, p),
))


def _in_transit(db: Session, p: dict):
    from ...models import Branch, BranchTransfer

    names = {b.id: b.name for b in db.query(Branch).all()}
    query = (db.query(BranchTransfer)
             .filter(BranchTransfer.status.in_(("despatched", "requested"))))
    if p.get("branch_id"):
        branch = int(p["branch_id"])
        query = query.filter(
            (BranchTransfer.from_branch_id == branch)
            | (BranchTransfer.to_branch_id == branch))
    today_ = date.today()
    rows = []
    for line in query.all():
        outstanding = (line.quantity or 0) - (line.quantity_received or 0)
        if outstanding <= 0:
            continue
        product = db.query(Product).get(line.product_id)
        cost = float((product.average_cost if product else 0)
                     or (product.cost_price if product else 0) or 0)
        sent = line.despatched_at.date() if line.despatched_at else None
        rows.append({
            "product_id": line.product_id,
            "reference": line.reference,
            "despatched": sent.isoformat() if sent else "",
            "days": (today_ - sent).days if sent else None,
            "from_branch": names.get(line.from_branch_id, ""),
            "to_branch": names.get(line.to_branch_id, ""),
            "product": product.name if product else f"#{line.product_id}",
            "quantity": line.quantity or 0,
            "received": line.quantity_received or 0,
            "outstanding": outstanding,
            "value": round(cost * outstanding, 2),
        })
    # Longest on the road first. A transfer three days out is a lorry; one
    # forty days out is a conversation somebody has been avoiding.
    rows.sort(key=lambda r: -(r["days"] or 0))
    return rows


register(Report(
    key="branch_transfers",
    title="Stock moved between branches",
    module="Stock",
    # WHY IT EXISTS AND WHAT IT MUST NOT BE READ AS - moved off the printed
    # page, where it was three sentences of reasoning above the figures the
    # reader opened the document for. Kept here, because it is all true and
    # the next person to change this report needs it:
    #
    #  Read when a shop's stock figure does not match what it bought and
    #  sold, because the rest of it went next door.
    purpose="Every line that left one branch for another in the period, and "
            "what arrived.",
    params=[DATE_FROM, DATE_TO, BRANCH],
    columns=[
        Column("reference", "Note", "text"),
        # NOT "Sent", which is what the quantity column is called. Two
        # columns of the same name in one table is a table nobody can quote a
        # figure out of, and the chart drawn from it was headed "At cost by
        # sent".
        Column("despatched", "Despatched", "date"),
        Column("from_branch", "From", "text"),
        Column("to_branch", "To", "text"),
        Column("product", "Product", "text"),
        Column("quantity", "Sent", "number", total=True),
        Column("received", "Counted in", "number", total=True),
        Column("value", "At cost", "money", total=True),
        Column("standing", "Standing", "text"),
    ],
    rows=lambda db, p: _transfers_moved(db, p),
))


def _transfers_moved(db: Session, p: dict):
    from ...models import Branch, BranchTransfer

    names = {b.id: b.name for b in db.query(Branch).all()}
    query = db.query(BranchTransfer)
    if p.get("date_from"):
        query = query.filter(func.date(BranchTransfer.despatched_at)
                             >= p["date_from"])
    if p.get("date_to"):
        query = query.filter(func.date(BranchTransfer.despatched_at)
                             <= p["date_to"])
    if p.get("branch_id"):
        branch = int(p["branch_id"])
        query = query.filter(
            (BranchTransfer.from_branch_id == branch)
            | (BranchTransfer.to_branch_id == branch))

    #: What a status means to somebody who does not work on this code.
    SAID = {
        "requested": "Waiting to be agreed",
        "despatched": "On the road",
        "received": "Arrived",
        "cancelled": "Cancelled",
    }
    rows = []
    for line in (query.order_by(BranchTransfer.despatched_at.desc())
                 .limit(5000).all()):
        product = db.query(Product).get(line.product_id)
        cost = float((product.average_cost if product else 0)
                     or (product.cost_price if product else 0) or 0)
        rows.append({
            "product_id": line.product_id,
            "reference": line.reference,
            "despatched": (line.despatched_at.date().isoformat()
                           if line.despatched_at else ""),
            "from_branch": names.get(line.from_branch_id, ""),
            "to_branch": names.get(line.to_branch_id, ""),
            "product": product.name if product else f"#{line.product_id}",
            "quantity": line.quantity or 0,
            "received": line.quantity_received or 0,
            "value": round(cost * (line.quantity or 0), 2),
            "standing": SAID.get(line.status or "", line.status or ""),
        })
    return rows


register(Report(
    key="transfer_disagreements",
    title="Counts that disagree",
    module="Stock",
    # WHY IT EXISTS AND WHAT IT MUST NOT BE READ AS - moved off the printed
    # page, where it was three sentences of reasoning above the figures the
    # reader opened the document for. Kept here, because it is all true and
    # the next person to change this report needs it:
    #
    #  Lines where the branch that sent the stock and the branch that
    #  counted it in do not agree about how much there was. Neither branch
    #  is accused of anything by this report: two counts disagree, and until
    #  somebody settles it the difference is a stocktake variance waiting to
    #  happen.
    purpose="Transfers where the branch that sent the stock and the branch "
            "that counted it in do not agree.",
    params=[DATE_FROM, DATE_TO],
    columns=[
        Column("raised", "Raised", "date"),
        Column("reference", "Note", "text"),
        Column("from_branch", "Sent by", "text"),
        Column("to_branch", "Counted by", "text"),
        Column("product", "Product", "text"),
        Column("sent", "Said sent", "number", total=True),
        Column("counted", "Said counted", "number", total=True),
        Column("difference", "Apart by", "number", total=True),
        Column("value", "At cost", "money", total=True),
        Column("standing", "Standing", "text"),
    ],
    rows=lambda db, p: _disagreements(db, p),
))


def _disagreements(db: Session, p: dict):
    from ...models import (Branch, BranchTransfer, TransferDiscrepancy,
                           TransferNote)

    names = {b.id: b.name for b in db.query(Branch).all()}
    query = db.query(TransferDiscrepancy)
    if p.get("date_from"):
        query = query.filter(func.date(TransferDiscrepancy.raised_at)
                             >= p["date_from"])
    if p.get("date_to"):
        query = query.filter(func.date(TransferDiscrepancy.raised_at)
                             <= p["date_to"])

    #: In the words both branches see on the row. Nobody is "at fault" here
    #: and no status says they are: a difference is open, it has been
    #: answered, or it has been settled.
    SAID = {"open": "Nobody has answered yet",
            "answered": "The sending branch has answered",
            "settled": "Settled"}
    rows = []
    for d in query.order_by(TransferDiscrepancy.raised_at.desc()).all():
        note = db.query(TransferNote).get(d.note_id) if d.note_id else None
        line = (db.query(BranchTransfer).get(d.line_id) if d.line_id else None)
        product = db.query(Product).get(d.product_id)
        cost = float((product.average_cost if product else 0)
                     or (product.cost_price if product else 0) or 0)
        rows.append({
            "product_id": d.product_id,
            "raised": d.raised_at.date().isoformat() if d.raised_at else "",
            "reference": (note.reference if note
                          else (line.reference if line else "")),
            "from_branch": names.get(
                note.from_branch_id if note
                else (line.from_branch_id if line else 0), ""),
            "to_branch": names.get(
                note.to_branch_id if note
                else (line.to_branch_id if line else 0), ""),
            "product": product.name if product else f"#{d.product_id}",
            "sent": d.sent_quantity or 0,
            "counted": d.counted_quantity or 0,
            "difference": abs(d.difference or 0),
            "value": round(cost * abs(d.difference or 0), 2),
            "standing": SAID.get(d.status or "", d.status or ""),
        })
    return rows

# ------------------------------------------------- where the three worlds meet
#
# EVERY REPORT ABOVE ANSWERS ABOUT ONE PLACE AT A TIME.
#
# There are reports of what the till took, reports of what the dispensary
# handed over and reports of what is on the shelf, and until these there was
# not one that put two of them on the same row. So the questions a pharmacy
# actually argues about had no report at all:
#
#   - this medicine is going out fast; is there any of it left?
#   - the front shop took eleven thousand dollars; what did that cost us, and
#     what is still sitting on the shelf unsold?
#   - the dispensary is the busiest part of the building; is it the part
#     earning the money?
#
# Each of those is one join away and nobody could run it. These are those
# joins, written down.
#
# TWO RULES THESE FOLLOW THAT SOME OF THE OLDER REPORTS ABOVE DO NOT.
#
# A sale that did not happen is `void` OR `credited`, so these filter on
# `CANCELLED` rather than on `void` alone. Filtering on one of the two counts
# refunded money as takings.
#
# Cost and retail on a product are PER PACK and every quantity here is in
# units, so dispensary money is worked out through `valuation`, never by
# multiplying a unit count by a pack price in SQL. A report that gets that
# wrong is wrong by the pack size, which is quietly plausible and completely
# false.


register(Report(
    key="till_activity",
    title="What happened at the till",
    module="Till",
    purpose="Every sale in the period, line by line, with who served it, when, "
            "what went out, what it cost and how it was paid. The register the "
            "other till reports summarise.",
    params=[DATE_FROM, DATE_TO, BRANCH],
    columns=[
        Column("when", "When", "datetime"),
        Column("sale", "Sale", "text"),
        Column("served_by", "Served by", "text"),
        Column("product", "What", "text"),
        Column("quantity", "Units", "number", total=True),
        Column("value", "Taken", "money", total=True),
        Column("cost", "Cost", "money", total=True),
        Column("margin", "Margin", "money", total=True),
        Column("paid", "Paid by", "text"),
    ],
    rows=lambda db, p: _till_activity(db, p),
))


def _till_activity(db: Session, p: dict):
    query = (
        db.query(Sale.created_at, Sale.sale_number, Sale.payment_method,
                 User.full_name, User.username, Product.name,
                 SaleItem.quantity, SaleItem.line_total,
                 (line_cost() * SaleItem.quantity).label("spent"))
        .join(SaleItem, SaleItem.sale_id == Sale.id)
        .join(Product, Product.id == SaleItem.product_id)
        .outerjoin(User, User.id == Sale.cashier_id)
        .filter(func.date(Sale.created_at) >= p["date_from"])
        .filter(func.date(Sale.created_at) <= p["date_to"])
        .filter(~Sale.status.in_(CANCELLED))
    )
    if p.get("branch_id"):
        query = query.filter(Sale.branch_id == int(p["branch_id"]))

    out = []
    for (when, number, method, full, username, product, qty, total,
         spent) in query.order_by(Sale.created_at.desc()).limit(20000).all():
        taken = float(total or 0)
        cost = float(spent or 0)
        out.append({
            "when": when.isoformat(sep=" ", timespec="minutes") if when else "",
            "sale": number or "",
            "served_by": full or username or "",
            "product": product or "",
            "quantity": int(qty or 0),
            "value": round(taken, 2),
            "cost": round(cost, 2),
            "margin": round(taken - cost, 2),
            "paid": (method or "").replace("_", " "),
        })
    return out


register(Report(
    key="dispensary_activity",
    title="What happened in the dispensary",
    module="Dispensary",
    purpose="Every line dispensed in the period, with who dispensed it, when, "
            "for whom, what it was worth and what it cost. The register the "
            "other dispensary reports summarise.",
    params=[DATE_FROM, DATE_TO],
    columns=[
        Column("when", "When", "datetime"),
        Column("script", "Script", "text"),
        Column("dispensed_by", "Dispensed by", "text"),
        Column("patient", "For", "text"),
        Column("product", "What", "text"),
        Column("quantity", "Units", "number", total=True),
        Column("value", "Worth", "money", total=True),
        Column("cost", "Cost", "money", total=True),
        Column("margin", "Margin", "money", total=True),
    ],
    rows=lambda db, p: _dispensary_activity(db, p),
))


def _dispensary_activity(db: Session, p: dict):
    rows = (
        db.query(Dispensing, Product, Prescription, Patient, User)
        .join(PrescriptionItem,
              PrescriptionItem.id == Dispensing.prescription_item_id)
        .join(Product, Product.id == PrescriptionItem.product_id)
        .join(Prescription, Prescription.id == PrescriptionItem.prescription_id)
        .outerjoin(Patient, Patient.id == Prescription.patient_id)
        .outerjoin(User, User.id == Dispensing.dispensed_by_id)
        .filter(func.date(Dispensing.dispensed_at) >= p["date_from"])
        .filter(func.date(Dispensing.dispensed_at) <= p["date_to"])
        .order_by(Dispensing.dispensed_at.desc())
        .limit(20000)
        .all())

    out = []
    for dispensing, product, script, patient, person in rows:
        units = dispensing.quantity or 0
        worth = valuation.at_retail(product, units)
        cost = valuation.at_cost(product, units)
        out.append({
            "when": (dispensing.dispensed_at.isoformat(sep=" ", timespec="minutes")
                     if dispensing.dispensed_at else ""),
            "script": script.rx_number or "",
            "dispensed_by": (person.full_name or person.username) if person else "",
            "patient": (f"{patient.first_name or ''} {patient.last_name or ''}".strip()
                        if patient else ""),
            "product": product.name,
            "quantity": units,
            "value": round(worth, 2),
            "cost": round(cost, 2),
            "margin": round(worth - cost, 2),
        })
    return out


register(Report(
    key="dispensary_against_stock",
    title="What the dispensary is using, and what is left",
    module="Dispensary",
    # WHY IT EXISTS AND WHAT IT MUST NOT BE READ AS - moved off the printed
    # page, where it was three sentences of reasoning above the figures the
    # reader opened the document for. Kept here, because it is all true and
    # the next person to change this report needs it:
    #
    #  Each medicine the dispensary handed over in the period, what it
    #  earned and cost, and what is still on the shelf. Answers whether the
    #  fastest-moving line is about to run out, which is otherwise two
    #  reports read side by side.
    purpose="Each medicine the dispensary handed over, what it earned and "
            "cost, and what is still on the shelf.",
    params=[DATE_FROM, DATE_TO],
    columns=[
        Column("product", "Medicine", "text"),
        Column("quantity", "Dispensed", "number", total=True),
        Column("value", "Earned", "money", total=True),
        Column("cost", "Cost", "money", total=True),
        Column("margin", "Margin", "money", total=True),
        Column("on_hand", "On the shelf", "number", total=True, timeless=True),
        Column("shelf_value", "Shelf at cost", "money", total=True,
               timeless=True),
        Column("a_day", "Used a day", "number"),
        Column("cover", "Days left", "number"),
    ],
    rows=lambda db, p: _crossed(db, p, source="dispensary"),
))


register(Report(
    key="till_against_stock",
    title="What the till is selling, and what is left",
    module="Till",
    purpose="Each line the till sold in the period, what it earned and cost, "
            "and what is still on the shelf. The front shop's half of the same "
            "question the dispensary report asks.",
    params=[DATE_FROM, DATE_TO, BRANCH],
    columns=[
        Column("product", "Product", "text"),
        Column("quantity", "Sold", "number", total=True),
        Column("value", "Taken", "money", total=True),
        Column("cost", "Cost", "money", total=True),
        Column("margin", "Margin", "money", total=True),
        Column("on_hand", "On the shelf", "number", total=True, timeless=True),
        Column("shelf_value", "Shelf at cost", "money", total=True,
               timeless=True),
        Column("a_day", "Sold a day", "number"),
        Column("cover", "Days left", "number"),
    ],
    rows=lambda db, p: _crossed(db, p, source="till"),
))


def _crossed(db: Session, p: dict, *, source: str):
    """One row per product: what went out, what it was worth, what is left.

    THE SAME SHAPE FROM TWO DIFFERENT PLACES. The till knows its own lines and
    the dispensary knows its own; the shelf does not care which of them took
    the stock. So the gathering differs and everything after it does not,
    which is why this is one function and not two that drift apart.
    """
    span = max(1, (_spanned(p["date_to"]) - _spanned(p["date_from"])).days + 1)

    went: dict[int, dict] = {}
    if source == "till":
        query = (
            db.query(SaleItem.product_id,
                     func.sum(SaleItem.quantity),
                     func.sum(SaleItem.line_total),
                     func.sum(line_cost() * SaleItem.quantity))
            .join(Sale, Sale.id == SaleItem.sale_id)
            .join(Product, Product.id == SaleItem.product_id)
            .filter(func.date(Sale.created_at) >= p["date_from"])
            .filter(func.date(Sale.created_at) <= p["date_to"])
            .filter(~Sale.status.in_(CANCELLED)))
        if p.get("branch_id"):
            query = query.filter(Sale.branch_id == int(p["branch_id"]))
        for pid, qty, value, cost in query.group_by(SaleItem.product_id).all():
            went[pid] = {"quantity": int(qty or 0),
                         "value": float(value or 0),
                         "cost": float(cost or 0)}
    else:
        # The quantities are added in SQL and priced in Python through
        # `valuation`, because a product's price is per pack and these counts
        # are in units. Multiplying one by the other in the query would be
        # wrong by the pack size on every row.
        rows = (
            db.query(PrescriptionItem.product_id, func.sum(Dispensing.quantity))
            .join(PrescriptionItem,
                  PrescriptionItem.id == Dispensing.prescription_item_id)
            .filter(func.date(Dispensing.dispensed_at) >= p["date_from"])
            .filter(func.date(Dispensing.dispensed_at) <= p["date_to"])
            .group_by(PrescriptionItem.product_id)
            .all())
        went = {pid: {"quantity": int(qty or 0)} for pid, qty in rows}

    if not went:
        return []

    shelf = {
        pr.id: pr for pr in
        db.query(Product).filter(Product.id.in_(went.keys())).all()
    }

    out = []
    for pid, moved in went.items():
        product = shelf.get(pid)
        if product is None:
            continue
        if source == "dispensary":
            moved["value"] = valuation.at_retail(product, moved["quantity"])
            moved["cost"] = valuation.at_cost(product, moved["quantity"])
        on_hand = int(product.quantity_on_hand or 0)
        a_day = moved["quantity"] / span
        out.append({
            "product_id": pid,
            "product": product.name,
            "quantity": moved["quantity"],
            "value": round(moved["value"], 2),
            "cost": round(moved["cost"], 2),
            "margin": round(moved["value"] - moved["cost"], 2),
            "on_hand": on_hand,
            "shelf_value": round(valuation.at_cost(product, on_hand), 2),
            "a_day": round(a_day, 2),
            # NOT A DASH AND NOT A ZERO. Where nothing went out, the shelf
            # will last as long as it likes and this report has no opinion,
            # so it gives no figure and the renderer says so in words.
            #
            # AND NEVER A NEGATIVE NUMBER OF DAYS. This database holds real
            # negative stock - there is a whole report about it - and
            # dividing it gave Fluoxetine "-52 days left", which is not a
            # smaller number than zero days, it is a sentence that means
            # nothing. A shelf that is oversold has none left, and sorting
            # puts it at the top where it belongs.
            "cover": (round(max(on_hand, 0) / a_day) if a_day > 0 else None),
        })
    # The one about to run out, first.
    out.sort(key=lambda r: r["cover"] if r["cover"] is not None else 10 ** 9)
    return out


def _spanned(value) -> date:
    """A date parameter as a date, whichever way it arrived."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


register(Report(
    key="counter_and_bench",
    title="The counter against the bench",
    module="Till",
    # WHY IT EXISTS AND WHAT IT MUST NOT BE READ AS - moved off the printed
    # page, where it was three sentences of reasoning above the figures the
    # reader opened the document for. Kept here, because it is all true and
    # the next person to change this report needs it:
    #
    #  Every product that moved anywhere in the period, with what the till
    #  sold, what the dispensary handed over, what each of them earned, and
    #  what is still on the shelf. The one row that holds all three facts,
    #  for the argument about which half of the shop is paying for itself.
    purpose="Every product that moved anywhere: what the till sold, what "
            "the dispensary handed over, and what each earned.",
    params=[DATE_FROM, DATE_TO],
    columns=[
        Column("product", "Product", "text"),
        Column("till_units", "Sold at till", "number", total=True),
        Column("till_value", "Till took", "money", total=True),
        Column("script_units", "Dispensed", "number", total=True),
        Column("script_value", "Dispensary earned", "money", total=True),
        Column("value", "Together", "money", total=True),
        Column("cost", "Cost of it", "money", total=True),
        Column("margin", "Margin", "money", total=True),
        Column("on_hand", "On the shelf", "number", total=True, timeless=True),
        Column("shelf_value", "Shelf at cost", "money", total=True,
               timeless=True),
    ],
    rows=lambda db, p: _counter_and_bench(db, p),
))


def _counter_and_bench(db: Session, p: dict):
    """Both halves of the shop, on one row per product.

    WHICH HALF IS PAYING FOR ITSELF is the question an owner asks and no
    report in this system could answer, because the till's reports and the
    dispensary's reports were two separate stacks of paper with no product in
    common. A medicine that goes out thirty times on scripts and four times
    over the counter appeared in both, and was reconciled by hand or not at
    all.
    """
    till = {r["product_id"]: r for r in _crossed(db, p, source="till")}
    bench = {r["product_id"]: r for r in _crossed(db, p, source="dispensary")}

    out = []
    for pid in set(till) | set(bench):
        sold, handed = till.get(pid), bench.get(pid)
        seen = sold or handed
        value = (sold["value"] if sold else 0) + (handed["value"] if handed else 0)
        cost = (sold["cost"] if sold else 0) + (handed["cost"] if handed else 0)
        out.append({
            "product": seen["product"],
            "till_units": sold["quantity"] if sold else 0,
            "till_value": sold["value"] if sold else 0.0,
            "script_units": handed["quantity"] if handed else 0,
            "script_value": handed["value"] if handed else 0.0,
            "value": round(value, 2),
            "cost": round(cost, 2),
            "margin": round(value - cost, 2),
            # The shelf is one shelf. Taken from whichever side saw the
            # product, so the column's total is the stock held and not twice
            # the stock held.
            "on_hand": seen["on_hand"],
            "shelf_value": seen["shelf_value"],
        })
    out.sort(key=lambda r: -r["value"])
    return out

