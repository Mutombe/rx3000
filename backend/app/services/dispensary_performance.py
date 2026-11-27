"""The dispensary's own performance: a day, a month, and the months before it.

WHY THIS IS NOT ANOTHER ENTRY IN `reports/definitions.py`

The ninety-seven reports in that file are each one table answering one
question, and the engine behind them is built for exactly that: parameters in,
rows out, totals on the footer, the same export for every one. This is not one
table. It is a day graded against a target, a month drawn as four charts, a
revenue centre compared with the three months before it, and a short written
reading of all of that - the four sheets of the workbook a pharmacy already
keeps by hand, which is where this came from.

Forcing it through the report engine would mean seven reports nobody could see
at once, which is the thing the pharmacy's own spreadsheet exists to avoid.

WHAT A FIGURE HERE IS ALLOWED TO BE

Every money figure below reconciles to `Sale.total`, by the same share method
`reports.definitions._department_sales` uses and for the same reason: about one
sale in a hundred has lines that do not sum to its own total, and `Sale.total`
is what was charged and banked. A dashboard that disagrees with the till is a
dashboard that gets argued with once and never opened again.

WHAT IT IS NOT ALLOWED TO BE

Nothing here is invented or imputed. Where a quantity is not recorded in this
product it is absent and says so in words, rather than appearing as a nought
that reads like a measurement. The pharmacy's own workbook carries two columns
- "MedAid Script Levies" and "Private Script Levies" - whose meaning cannot be
recovered from the sheet (August's medical-aid levies exceed that month's whole
dispensary turnover, and September's are 180.75 against August's 20,025). So
they are not reproduced under those names. What this reports instead is what
the database actually knows and can defend: the patient levy recorded on each
claim, and the value of script lines with no claim behind them.
"""

from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta

from sqlalchemy import and_, case, extract, func, or_
from sqlalchemy.orm import Session

from ..models import (BranchTransfer, Claim, Dispensing, GoodsReceipt,
                      Prescription, PrescriptionItem, Product, PurchaseOrder,
                      Sale, SaleItem, SaleTender, SupplierInvoice, User)
from . import config, currency

# --------------------------------------------------------------- the targets

#: What a day is graded against, and how to read each one.
#:
#: `ceiling` marks the ones where under is good - a purchases budget is passed
#: by spending less, which is the opposite of every other row and the single
#: easiest thing to get backwards on a scorecard.
#:
#: The seeded figures are Care Xpress's own, taken from the workbook this
#: screen was modelled on, and not numbers this software thought up. A
#: pharmacy that has not set a target is told so rather than graded against
#: somebody else's.
TARGETS = [
    {"key": "turnover_month", "label": "Turnover (month)", "kind": "money",
     "seed": 40000.0, "hint": "What the month is expected to take in total."},
    {"key": "turnover_day", "label": "Turnover (day)", "kind": "money",
     "seed": 1333.33, "hint": "The daily run rate the month's target implies."},
    {"key": "gp_pct", "label": "Gross profit %", "kind": "percent",
     "seed": 50.0, "hint": "Across the whole shop, dispensary and front."},
    {"key": "rx_gp_pct", "label": "Rx gross profit %", "kind": "percent",
     "seed": 70.0, "hint": "On dispensary lines only."},
    {"key": "pos_gp_pct", "label": "Front-shop gross profit %", "kind": "percent",
     "seed": 45.0, "hint": "On everything sold without a script."},
    {"key": "scripts_day", "label": "Scripts a day", "kind": "number",
     "seed": 40.0, "hint": "Dispensed scripts, counted once each."},
    {"key": "purchases_day", "label": "Purchases a day", "kind": "money",
     "seed": 2000.0, "ceiling": True,
     "hint": "Goods received. A ceiling: under it is the pass."},
]

TARGET_KEYS = {t["key"]: t for t in TARGETS}


def targets(db: Session) -> list[dict]:
    """Every target with its current value, seeded where nobody has set one."""
    out = []
    for spec in TARGETS:
        key = "dispensary.target.%s" % spec["key"]
        raw = config.text(db, key, "")
        out.append({**spec,
                    "value": config.number(db, key, spec["seed"]),
                    # WHETHER ANYBODY CHOSE THIS, which the figure cannot say.
                    # A seeded target and a target somebody typed look
                    # identical on a scorecard, and only one of them is a
                    # promise this pharmacy made.
                    "set_here": bool(raw.strip())})
    return out


def save_targets(db: Session, values: dict) -> list[dict]:
    """Write the targets somebody typed. Unknown keys are ignored, not an error."""
    for key, value in (values or {}).items():
        if key not in TARGET_KEYS:
            continue
        text = "" if value in (None, "") else str(value)
        config.put(db, "dispensary.target.%s" % key, text)
    db.commit()
    return targets(db)


# ------------------------------------------------------------- the arithmetic

def _line_cost():
    """What a line cost, preferring what was captured at the time it sold."""
    return func.coalesce(func.nullif(SaleItem.unit_cost, 0), Product.cost_price, 0)


def _share_subquery(db: Session):
    """Each sale's own line total, so a line can take its share of the sale.

    See the long note in `reports.definitions._department_sales`. The same
    correction, because the two screens have to agree.
    """
    return (db.query(SaleItem.sale_id.label("sale_id"),
                     func.sum(SaleItem.line_total).label("lines"))
            .group_by(SaleItem.sale_id).subquery())


def _sales_by_day(db: Session, start: date, end: date, branch_id=None,
                  from_minute=None, to_minute=None) -> dict:
    """Dispensary and front-shop money and cost, per day, reconciled to the till.

    A line is dispensary where it was dispensed against a script - which is
    `SaleItem.prescription_item_id`, written when the dispensing becomes a sale
    line - and front shop where it was not. That is the split at line level, so
    a patient who collects a script and buys a toothbrush is counted as both,
    which is what happened.
    """
    lines = _share_subquery(db)
    share = case(
        (lines.c.lines > 0, SaleItem.line_total / lines.c.lines * Sale.total),
        else_=SaleItem.line_total,
    )
    rx = SaleItem.prescription_item_id.isnot(None)
    day = func.date(Sale.created_at)
    query = (
        db.query(
            day,
            func.sum(case((rx, share), else_=0.0)),
            func.sum(case((rx, _line_cost() * SaleItem.quantity), else_=0.0)),
            func.sum(case((rx, 0.0), else_=share)),
            func.sum(case((rx, 0.0), else_=_line_cost() * SaleItem.quantity)),
            # HOW MANY LINES COULD BE PLACED AT ALL. See `_derive`: a day
            # whose lines carry no script link has no split, as against a
            # split of nought, and the two must not look alike on a chart.
            func.sum(case((rx, 1), else_=0)),
            func.count(SaleItem.id),
        )
        .join(Sale, Sale.id == SaleItem.sale_id)
        .join(Product, Product.id == SaleItem.product_id)
        .join(lines, lines.c.sale_id == SaleItem.sale_id)
        .filter(day >= start, day <= end)
        # VOID **AND** CREDITED. Two words mean the same thing here - the
        # money did not stay with the pharmacy - and this excluded one of
        # them, so every credit note raised was still counted as a day's
        # takings and as margin on top of it. `pos_router`, `stock_router`
        # and `dispensing_router` all say `("void", "credited")`; this one
        # place did not, which is exactly how a figure goes wrong on the
        # screen a month is judged by while every other screen agrees.
        #
        # There are no credited rows in the data today, so nothing on any
        # past report moves. The importer writes them from CRN lines and
        # `fiscal_router` writes one for every credit note raised, so this
        # was a figure waiting for the first refund.
        .filter(Sale.status.notin_(("void", "credited")))
    )
    clock = _in_the_working_day(Sale.created_at, from_minute, to_minute)
    if clock is not None:
        query = query.filter(clock)
    if branch_id:
        query = query.filter(Sale.branch_id == int(branch_id))

    out = {}
    for d, rx_sales, rx_cost, pos_sales, pos_cost, linked, lines_n \
            in query.group_by(day).all():
        out[str(d)] = {
            "dispensary": round(float(rx_sales or 0), 2),
            "dispensary_cost": round(float(rx_cost or 0), 2),
            "pos": round(float(pos_sales or 0), 2),
            "pos_cost": round(float(pos_cost or 0), 2),
            "linked_lines": int(linked or 0),
            "sale_lines": int(lines_n or 0),
        }
    return out


def _scripts_by_day(db: Session, start: date, end: date, branch_id=None,
                    from_minute=None, to_minute=None, user_id=None) -> dict:
    """Scripts dispensed each day, counted once each however many lines they carry.

    A script with four items is one script. Counting lines is the usual way a
    dispensary report ends up quadrupling itself - see `_script_analysis`,
    which makes the same point for the same reason.
    """
    day = func.date(Dispensing.dispensed_at)
    query = (
        db.query(day,
                 func.count(func.distinct(PrescriptionItem.prescription_id)),
                 func.count(Dispensing.id))
        .join(PrescriptionItem,
              PrescriptionItem.id == Dispensing.prescription_item_id)
        .filter(day >= start, day <= end)
    )
    clock = _in_the_working_day(Dispensing.dispensed_at, from_minute, to_minute)
    if clock is not None:
        query = query.filter(clock)
    # THE ONE FIGURE A PHARMACIST CAN BE HELD TO. Off
    # `Dispensing.dispensed_by_id`, never off the sale: a sale's `cashier_id`
    # holds the dispenser on a dispensary sale and whoever was on the till on
    # a front-shop one, so attributing through it would credit a pharmacist
    # with the chewing gum and miss every script dispensed and not yet paid
    # for. See `by_pharmacist`, which says the same thing at length.
    if user_id:
        query = query.filter(Dispensing.dispensed_by_id == int(user_id))
    if branch_id:
        # A DISPENSING CARRIES NO BRANCH OF ITS OWN, so it is placed by the
        # sale it became. One that never reached a sale cannot be placed at
        # all and is left out of a branch view rather than counted everywhere.
        query = (query.join(Sale, Sale.id == Dispensing.sale_id)
                 .filter(Sale.branch_id == int(branch_id)))
    return {str(d): {"scripts": int(n or 0), "lines": int(items or 0)}
            for d, n, items in query.group_by(day).all()}


def _pos_transactions_by_day(db: Session, start: date, end: date,
                             branch_id=None, from_minute=None,
                             to_minute=None) -> dict:
    """Sales that carried no script line at all."""
    day = func.date(Sale.created_at)
    scripted = (db.query(SaleItem.sale_id)
                .filter(SaleItem.prescription_item_id.isnot(None)).subquery())
    query = (db.query(day, func.count(Sale.id))
             .filter(day >= start, day <= end)
             .filter(Sale.status != "void")
             .filter(~Sale.id.in_(db.query(scripted.c.sale_id))))
    clock = _in_the_working_day(Sale.created_at, from_minute, to_minute)
    if clock is not None:
        query = query.filter(clock)
    if branch_id:
        query = query.filter(Sale.branch_id == int(branch_id))
    return {str(d): int(n or 0) for d, n in query.group_by(day).all()}


def _purchases_by_day(db: Session, start: date, end: date, branch_id=None) -> dict:
    """What came in, however it came in: receipts, transfers and bare invoices.

    See the long note at the head of this change in the repository history.
    Three sources, each kept as its own figure as well as rolled into the
    total, because a shop supplied by the hub and a shop buying direct have
    the same purchases figure and nothing else in common.
    """
    out: dict[str, dict] = {}

    def at(iso: str) -> dict:
        return out.setdefault(iso, {"purchases": 0.0, "receipts": 0,
                                    "goods_received": 0.0, "ibt_in_value": 0.0,
                                    "ibts_in": 0, "invoiced": 0.0,
                                    "invoices": 0})

    # ---- stock booked in against a receipt --------------------------------
    day = func.date(GoodsReceipt.received_at)
    query = (db.query(day, func.sum(GoodsReceipt.goods_total), func.count(GoodsReceipt.id))
             .filter(day >= start, day <= end))
    if branch_id:
        query = query.filter(GoodsReceipt.branch_id == int(branch_id))
    for d, value, n in query.group_by(day).all():
        row = at(str(d))
        row["goods_received"] = round(float(value or 0), 2)
        row["receipts"] = int(n or 0)

    # ---- stock that arrived from another shop -----------------------------
    #
    # Only in a branch view. Nothing is bought when the group moves its own
    # stock, so this would make the pharmacy-wide purchases figure larger
    # than the money the pharmacy actually spent.
    #
    # Valued at cost and counted on the day it was RECEIVED, not despatched:
    # it is a purchase to the shop that got it, and the shop that got it got
    # it when it arrived. The outgoing side is unchanged and still reported
    # as `ibt_value` against the sending branch, which is movement rather
    # than trade.
    if branch_id:
        when = func.date(BranchTransfer.received_at)
        moved = (db.query(when,
                          func.sum(func.coalesce(Product.cost_price, 0)
                                   * BranchTransfer.quantity_received),
                          func.count(BranchTransfer.id))
                 .join(Product, Product.id == BranchTransfer.product_id)
                 .filter(BranchTransfer.received_at.isnot(None))
                 .filter(when >= start, when <= end)
                 .filter(BranchTransfer.to_branch_id == int(branch_id))
                 .group_by(when).all())
        for d, value, n in moved:
            row = at(str(d))
            row["ibt_in_value"] = round(float(value or 0), 2)
            row["ibts_in"] = int(n or 0)

    # ---- and invoices nothing was booked in against -----------------------
    #
    # A supplier invoice ordinarily has a GRV pointing at it, and that GRV is
    # already counted above. Counting the invoice as well would double every
    # delivery in the shop. So only the ones no receipt refers to are added:
    # a wholesaler's delivery put straight on the shelf, a bill that arrived
    # without stock behind it.
    billed = (db.query(SupplierInvoice.id)
              .join(GoodsReceipt, GoodsReceipt.invoice_id == SupplierInvoice.id)
              .subquery())
    invoices = (db.query(SupplierInvoice.invoice_date,
                         func.sum(SupplierInvoice.total),
                         func.count(SupplierInvoice.id))
                .filter(SupplierInvoice.invoice_date >= start,
                        SupplierInvoice.invoice_date <= end)
                .filter(SupplierInvoice.status != "queried")
                .filter(~SupplierInvoice.id.in_(db.query(billed.c.id))))
    if branch_id:
        # An invoice carries no branch of its own; the order it bills for
        # does. One with no order behind it cannot be placed at a shop and is
        # left out of a branch view rather than counted at every shop.
        invoices = (invoices
                    .join(PurchaseOrder,
                          PurchaseOrder.id == SupplierInvoice.order_id)
                    .filter(PurchaseOrder.branch_id == int(branch_id)))
    for d, value, n in invoices.group_by(SupplierInvoice.invoice_date).all():
        if not d:
            continue
        row = at(str(d))
        row["invoiced"] = round(float(value or 0), 2)
        row["invoices"] = int(n or 0)

    for row in out.values():
        row["purchases"] = round(row["goods_received"] + row["ibt_in_value"]
                                 + row["invoiced"], 2)
    return out


def _transfers_by_day(db: Session, start: date, end: date, branch_id=None) -> dict:
    """Stock moved between branches, valued at cost.

    Counted against the day it was despatched and against the SENDING branch,
    because that is the branch whose stock left. A transfer has no money on it
    - no branch invoices another - so it is valued at the product's cost and
    reported as movement rather than trade.
    """
    # Despatch is when the stock left; a note still being counted at the other
    # end has already gone from this branch's shelf.
    day = func.date(BranchTransfer.despatched_at)
    query = (db.query(day,
                      func.sum(func.coalesce(Product.cost_price, 0)
                               * BranchTransfer.quantity),
                      func.count(BranchTransfer.id))
             .join(Product, Product.id == BranchTransfer.product_id)
             .filter(day >= start, day <= end))
    if branch_id:
        query = query.filter(BranchTransfer.from_branch_id == int(branch_id))
    return {str(d): {"ibt_value": round(float(v or 0), 2), "ibts": int(n or 0)}
            for d, v, n in query.group_by(day).all()}


#: WHAT A FUND HAS ACTUALLY AGREED TO PAY.
#:
#: `approved` and `partial` are the two answers that put money on the
#: pharmacy's books. Everything else does not, and each for its own reason:
#:
#:   submitted  nobody has answered yet
#:   deferred   they have not finished looking
#:   rejected   they said no, and the patient owes the lot
#:   reversed   it was paid and taken back
#:
#: Counting any of those as income is how a dispensary reads a good month off
#: a screen and finds the money is not there. Reported from the counter as "a
#: rejected claim does not count".
ANSWERED_YES = ("approved", "partial")

#: Still out. Not income, not a refusal - said in words rather than counted,
#: because a figure that silently leaves these out looks like a bad day.
WAITING_ON = ("submitted", "deferred")


def _claims_by_day(db: Session, start: date, end: date,
                   branch_id=None, from_minute=None, to_minute=None) -> dict:
    """What the schemes were asked for, allowed, and left to the patient.

    `Claim.levy` is the patient's co-payment on a medical-aid script: a real
    recorded figure, unlike the two levy columns in the workbook this screen
    replaces, whose meaning the sheet does not preserve.
    """
    day = func.date(Claim.created_at)
    query = (db.query(day, Claim.currency_code, Claim.status,
                      func.count(Claim.id),
                      func.sum(Claim.amount_claimed),
                      func.sum(Claim.amount_approved),
                      func.sum(Claim.levy),
                      func.sum(Claim.patient_liable))
             .filter(day >= start, day <= end)
             .group_by(day, Claim.currency_code, Claim.status))
    clock = _in_the_working_day(Claim.created_at, from_minute, to_minute)
    if clock is not None:
        query = query.filter(clock)
    # THE BRANCH, WHICH THIS WAS THE ONE COMPONENT NOT TO TAKE.
    #
    # Every other part of `days_between` is filtered to the branch being
    # looked at, and this was not, so a branch view showed that branch's
    # takings, scripts and customers beside the WHOLE GROUP's claims - the
    # aid figure, the answered and refused counts, and the shortfall, which
    # sits in the same band and reads as the patients of the branch on
    # screen. Nobody caught it because no day in the data yet has two
    # branches claiming, so the two readings have always been identical.
    #
    # A claim carries no branch of its own; it is the sale's. Asked about
    # from the counter: "are you retrieving correct data".
    if branch_id:
        query = (query.join(Sale, Sale.id == Claim.sale_id)
                 .filter(Sale.branch_id == int(branch_id)))
    out: dict = {}
    for d, currency, status, n, value, allowed, levy, liable in query.all():
        row = out.setdefault(str(d), {"claims": 0, "claimed": {},
                                      "levies": 0.0, "allowed": {},
                                      "claims_answered": 0,
                                      "claims_part": 0,
                                      "claims_waiting": 0,
                                      "claims_refused": 0,
                                      "patient_part": 0.0})
        state = (status or "").strip().lower()
        row["claims"] += int(n or 0)
        if state in ANSWERED_YES:
            row["claims_answered"] += int(n or 0)
            # AND HOW MANY OF THEM WERE ONLY PART-PAID, which `claims_answered`
            # cannot say. At Care Xpress Chinamano on 18 November 2026, 6 of
            # the 10 answered claims were partial - so "10 answered" read as a
            # good day when the funds had in fact declined part of most of it.
            if state != "approved":
                row["claims_part"] += int(n or 0)
            key_ok = (currency or "").strip() or "unstated"
            row["allowed"][key_ok] = round(
                row["allowed"].get(key_ok, 0.0) + float(allowed or 0), 2)
        elif state in WAITING_ON:
            row["claims_waiting"] += int(n or 0)
        elif state == "rejected":
            row["claims_refused"] += int(n or 0)
        # THE PATIENT'S OWN PART, where the fund has answered at all.
        # `patient_liable` is in the pharmacy's base currency - unlike the two
        # columns above, which are in the FUND's - so this one figure can be
        # added up. A rejection leaves the whole bill with the patient, and
        # that is money the till really did collect, so it belongs here even
        # though the claim itself counts for nothing.
        if state in ANSWERED_YES or state == "rejected":
            row["patient_part"] = round(row["patient_part"]
                                        + float(liable or 0), 2)
        # ONE SUM ACROSS CURRENCIES IS NOT A FIGURE. 38 claims in ZWG came to
        # 388,857 and 39 in USD to 2,420; added together they read as 391,277
        # of nothing, against a month that took 4,384 over the counter. A
        # claim converts at its fund code's currency and the sale does not
        # (see `the-fund-code-decides-the-currency`), so what is claimed is
        # kept per currency and is never collapsed into one number here.
        key = (currency or "").strip() or "unstated"
        row["claimed"][key] = round(row["claimed"].get(key, 0.0)
                                    + float(value or 0), 2)
        row["levies"] = round(row["levies"] + float(levy or 0), 2)
    return out


def _blank_day(iso: str) -> dict:
    return {"day": iso, "dispensary": 0.0, "dispensary_cost": 0.0,
            "pos": 0.0, "pos_cost": 0.0, "scripts": 0, "lines": 0,
            "linked_lines": 0, "sale_lines": 0,
            "pos_transactions": 0, "purchases": 0.0, "receipts": 0,
            # The three things `purchases` is now made of, kept apart. See
            # `_purchases_by_day`.
            "goods_received": 0.0, "ibt_in_value": 0.0, "ibts_in": 0,
            "invoiced": 0.0, "invoices": 0,
            "ibt_value": 0.0, "ibts": 0, "claims": 0, "levies": 0.0,
            "claimed": {},
            # WHAT A FUND AGREED TO, AND WHAT IT DID NOT. A day with no
            # claims has none of each rather than a gap, so a sum over a
            # range never has to ask whether a key is there.
            "allowed": {}, "claims_answered": 0, "claims_part": 0,
            "claims_waiting": 0,
            "claims_refused": 0, "patient_part": 0.0}


def _derive(row: dict) -> dict:
    """The figures that come out of the other figures, and never out of a guess.

    A percentage of nothing is not nought - it is nothing - so a day with no
    front-shop sales carries `None` for its front-shop margin and the screen
    says there were no sales rather than drawing a zero on the chart.
    """
    turnover = round(row["dispensary"] + row["pos"], 2)
    cost = round(row["dispensary_cost"] + row["pos_cost"], 2)
    row["turnover"] = turnover
    row["cost"] = cost
    row["gross_profit"] = round(turnover - cost, 2)
    row["gp_pct"] = (round((turnover - cost) / turnover * 100, 2)
                     if turnover else None)
    row["rx_gp_pct"] = (round((row["dispensary"] - row["dispensary_cost"])
                              / row["dispensary"] * 100, 2)
                        if row["dispensary"] else None)
    row["pos_gp_pct"] = (round((row["pos"] - row["pos_cost"])
                               / row["pos"] * 100, 2)
                         if row["pos"] else None)
    row["value_per_script"] = (round(row["dispensary"] / row["scripts"], 2)
                               if row["scripts"] else None)
    row["dispensary_share"] = (round(row["dispensary"] / turnover * 100, 2)
                               if turnover else None)
    # WHETHER THE SPLIT IS A MEASUREMENT OR AN ABSENCE.
    #
    # A sale line is dispensary because it carries `prescription_item_id`,
    # written when a dispensing becomes a line. The sales imported from Care
    # Xpress's old system carry none: 7,381 lines across July and August 2026,
    # not one of them linked, beside 8,250 dispensings with no sale at all.
    # Reported as a split those months are 100% front shop, which is false and
    # looks exactly like a dispensary that collapsed.
    #
    # So a period with sales but no linked line is marked unsplittable. Its
    # turnover, cost and margin are all still true - those come off the sale
    # itself - and only the dispensary/front-shop division is withheld, in
    # words, where a chart would otherwise draw a nought.
    row["split_known"] = bool(row["linked_lines"]) or not row["sale_lines"]
    if not row["split_known"]:
        row["dispensary_share"] = None
        row["rx_gp_pct"] = None
        row["pos_gp_pct"] = None
        row["value_per_script"] = None
    return row


def days_between(db: Session, start: date, end: date, branch_id=None,
                 from_minute=None, to_minute=None, user_id=None) -> list[dict]:
    """One row per calendar day in the range, including the days nothing happened.

    Every day is present. A chart drawn only from the days that traded hides
    the days that did not, which on a dispensary is the finding rather than a
    gap in the data.

    THE HOURS NARROW EVERY PART OF A DAY, not some of them. Each component
    below is keyed off its own timestamp - the sale's, the dispensing's, the
    claim's - and a clock applied to some and not others produces a row whose
    takings are a morning's and whose scripts are a whole day's. Nothing
    errors; the derived figures in `_derive` simply become nonsense that reads
    as a finding. `a-time-filter-narrows-the-money-too` guards the same
    property on the dispensers panel.

    THE PHARMACIST NARROWS THE SCRIPTS AND NOTHING ELSE, and that is not an
    oversight: no other figure on a day has a dispenser attached to it. The
    caller is responsible for saying so - see `the_day`, which reports which
    of its tiles the narrowing could reach.
    """
    money = _sales_by_day(db, start, end, branch_id, from_minute, to_minute)
    scripts = _scripts_by_day(db, start, end, branch_id, from_minute,
                              to_minute, user_id)
    pos_count = _pos_transactions_by_day(db, start, end, branch_id,
                                         from_minute, to_minute)
    purchases = _purchases_by_day(db, start, end, branch_id)
    transfers = _transfers_by_day(db, start, end, branch_id)
    claims = _claims_by_day(db, start, end, branch_id, from_minute, to_minute)

    rows = []
    cursor = start
    while cursor <= end:
        iso = cursor.isoformat()
        row = _blank_day(iso)
        row.update(money.get(iso) or {})
        row.update(scripts.get(iso) or {})
        row["pos_transactions"] = pos_count.get(iso, 0)
        row.update(purchases.get(iso) or {})
        row.update(transfers.get(iso) or {})
        row.update(claims.get(iso) or {})
        row["weekday"] = cursor.strftime("%a")
        rows.append(_derive(row))
        cursor += timedelta(days=1)
    return rows


#: What the till actually collected, and what it only invoiced. A sale that
#: has not been paid for is work done and money not in the drawer, and the two
#: must not arrive as one number on a screen somebody reads to find out how
#: their day went.
TAKEN = ("paid", "part_paid")
NOT_A_SALE = ("void", "credited")


def by_pharmacist(db: Session, start: date, end: date,
                  branch_id=None, from_minute=None, to_minute=None) -> list[dict]:
    """One row per person who dispensed, over this window.

    A BREAKDOWN RATHER THAN A FILTER, and the distinction is the point.

    Asked for as "filter by pharmacist". Most of what `the_day` reports -
    what was bought in, what moved between branches, what the funds allowed,
    what is still to collect - has no pharmacist attached to it and never
    will. Narrowing the figures that do while leaving those alone gives a
    screen where no two numbers are about the same thing, and the screen
    would not say which were which.

    So this carries ONLY what a dispenser can be held to: the scripts they
    dispensed, the lines on them, and how many different patients they
    served. Shown beside the day's figures rather than instead of them.

    IT IS NEVER NARROWED TO ONE PERSON, even when the screen above it is.
    This list is what fills the pharmacist selector and what shows each
    dispenser's share of the window; narrowed to the chosen person it would
    answer with one row, the selector would lose its other options, and there
    would be nothing on screen to compare the chosen person against.

    AND NO MONEY FIGURE, DELIBERATELY. There is no stored value on a
    dispensed line. `PrescriptionItem.charge_per_unit()` works it out from
    an override or the shelf price, and its own comment says why it is one
    method: "six sites price a dispensary line and a hand-set price honoured
    in five of them is a discount that reappears at the till". Rebuilding
    that arithmetic in a reporting query makes a seventh site, and the first
    time the two disagree the report is the one nobody can defend. Work done
    is countable without pricing anything; what each pharmacist earned the
    shop is a separate question and has to be answered through the same
    pricing path the till uses.

    COUNTED OFF `Dispensing.dispensed_by_id` AND `dispensed_at`, not off the
    sale. A sale carries `cashier_id`, which on a dispensary sale holds the
    dispenser and on a front-shop sale holds whoever was on the till, and
    `settled_by_id` for who actually took the money. Attributing dispensing
    work through the sale would credit a pharmacist with the chewing gum and
    would miss every script that has been dispensed and not yet paid for.
    """
    from ..models import Prescription, PrescriptionItem, User

    when = func.date(Dispensing.dispensed_at)
    query = (db.query(Dispensing.dispensed_by_id,
                      func.count(func.distinct(
                          PrescriptionItem.prescription_id)),
                      func.count(Dispensing.id),
                      func.count(func.distinct(Prescription.patient_id)))
             .join(PrescriptionItem,
                   PrescriptionItem.id == Dispensing.prescription_item_id)
             .join(Prescription,
                   Prescription.id == PrescriptionItem.prescription_id)
             .filter(when >= start, when <= end)
             .filter(Dispensing.reversed_at.is_(None))
             .group_by(Dispensing.dispensed_by_id))
    # THE SAME HOURS AS THE BAND ABOVE IT. Without this, choosing 08:00 to
    # 11:00 narrowed the band and left this table reporting the whole day, so
    # the breakdown's scripts would not add up to the headline it sits under.
    clock = _in_the_working_day(Dispensing.dispensed_at, from_minute, to_minute)
    if clock is not None:
        query = query.filter(clock)
    if branch_id:
        # A REVERSAL IS NOT WORK, and a branch that did not do it should not
        # carry it. `Dispensing` has no branch of its own, so the sale it
        # settled against is what places it; a script not yet paid for has
        # no sale and belongs to whoever is reading an unfiltered screen.
        query = (query.outerjoin(Sale, Sale.id == Dispensing.sale_id)
                 .filter(or_(Sale.branch_id == int(branch_id),
                             Dispensing.sale_id.is_(None))))

    names = {u.id: (u.full_name or u.username or f"user {u.id}")
             for u in db.query(User).all()}
    out = []
    for who, scripts, lines, people in query.all():
        out.append({
            "user_id": who,
            "who": names.get(who) or "somebody no longer on the staff list",
            "scripts": int(scripts or 0),
            "items": int(lines or 0),
            "patients": int(people or 0),
        })
    out.sort(key=lambda r: r["items"], reverse=True)
    return out


#: Which tiles on the day's band each narrowing can honestly reach.
#:
#: THIS IS DATA RATHER THAN A SENTENCE ON THE SCREEN, because the screen must
#: not be the thing that decides it. `by_pharmacist`'s docstring argued against
#: a pharmacist filter here at all, and the argument was right: most of what
#: this band reports has no dispenser attached to it and never will, so a
#: filter that narrowed the two figures that do and left the rest alone would
#: give a screen where no two numbers are about the same thing. The way to have
#: the filter anyway is for the answer to say which tiles it reached, and for
#: the ones it did not to say so on themselves.
#:
#: An HOUR WINDOW reaches everything keyed off a timestamp - the sale's, the
#: dispensing's, the claim's - and cannot reach the books: cost of sales and
#: expenses come off journal entries, and a journal entry carries a date with
#: no time of day on it.
#:
#: A PHARMACIST reaches the scripts and the items. Nothing else: till money
#: belongs to whoever was on the till, a dispensed line carries no stored
#: value (see the note on `by_pharmacist`), and the books have no dispenser.
HOURS_CANNOT_REACH = ("profit",)
PHARMACIST_CANNOT_REACH = ("collected", "profit", "aids", "shortfall",
                           "customers", "split")


def the_day(db: Session, start: date, end: date, branch_id=None,
            from_time: str = "", to_time: str = "", user_id=None) -> dict:
    """The day's work in the words the counter uses.

    WHY THIS EXISTS BESIDE A SCREEN THAT ALREADY HAS THE MONTH ON IT

    Everything else here answers a manager's question - how is the month
    going, against what it should be, against the three before it. The people
    doing the work have a different and simpler one, and they asked it
    plainly: what did we take today, how much of it is the medical aids', how
    much did patients pay on top, and how many people did we serve.

    None of that was on any screen. It was derivable from four of them, by
    somebody who knew which figures could be added together - and the two that
    cannot be are exactly the two a dispensary cares about most.

    EVERY FIGURE HERE IS ONE SOMEBODY COULD BE ASKED TO DEFEND

      * a credit note is not a sale, and neither is a void.
      * a refused claim is not income. Nor is one nobody has answered yet.
        Both are counted as what they are and SAID, rather than folded in or
        silently dropped.
      * what a fund allowed is in the FUND's currency, so it is kept per
        currency and never summed into one figure. See
        `the-fund-code-decides-the-currency`.
      * the patient's own part IS in the pharmacy's currency, so that one adds
        up - and a rejection leaves the whole bill with the patient, which is
        money the till really did collect.
      * a script counted here was dispensed. A script written and not handed
        over has no dispensing, so it cannot arrive in this count at all.
    """
    from_minute = minutes_of(from_time)
    to_minute = minutes_of(to_time)
    #: A SINGLE CLAUSE, BUILT ONCE AND APPLIED TO EVERY TILL QUERY BELOW.
    #:
    #: There are seven of them - what was collected, what the tills with no
    #: tender row took, what was invoiced, what is still out and two queries
    #: that net it off, and the walk-in count - and they all have to carry the
    #: same hours or the band reports a morning's takings against a whole
    #: day's invoicing. The derived sentence under the headline subtracts one
    #: from the other, so the mismatch appears as "still to collect" money
    #: that nobody is owed.
    till_clock = _in_the_working_day(Sale.created_at, from_minute, to_minute)

    def clocked(query):
        """One query, narrowed to the hours, if any were asked for."""
        return query if till_clock is None else query.filter(till_clock)

    who = int(user_id) if user_id else None
    rows = days_between(db, start, end, branch_id=branch_id,
                        from_minute=from_minute, to_minute=to_minute,
                        user_id=who)

    # WHAT WAS ACTUALLY COLLECTED, asked of the sales rather than the lines.
    # `days_between` works in line shares, which is right for a margin and
    # wrong for "what is in the drawer": a part-paid sale contributes its
    # whole value there and only what was handed over here.
    day = func.date(Sale.created_at)
    paid_q = (db.query(func.count(Sale.id),
                       func.sum(Sale.total),
                       func.count(func.distinct(Sale.patient_id)))
              .filter(day >= start, day <= end)
              .filter(Sale.status.notin_(NOT_A_SALE)))
    paid_q = clocked(paid_q)
    if branch_id:
        paid_q = paid_q.filter(Sale.branch_id == int(branch_id))
    sales_n, invoiced, named = paid_q.one()

    # COUNTED, BECAUSE THE SCREEN WAS SUBTRACTING TWO DIFFERENT THINGS.
    #
    # It drew "20 named - 18 walk-in" from `customers - patients_named`, which
    # is a count of SALES less a count of PEOPLE. Every named patient who came
    # back a second time was therefore counted once as named and once as a
    # walk-in. On 19 November, 23 sales belonged to 21 named people, so two
    # regulars were reported as strangers - and the error grows with exactly
    # the customers a pharmacy most wants to see in that figure.
    #
    # A walk-in is a sale with nobody on it. That is one query and it cannot
    # drift from the other two.
    walk_q = (db.query(func.count(Sale.id))
              .filter(day >= start, day <= end)
              .filter(Sale.status.notin_(NOT_A_SALE))
              .filter(Sale.patient_id.is_(None)))
    walk_q = clocked(walk_q)
    if branch_id:
        walk_q = walk_q.filter(Sale.branch_id == int(branch_id))
    walk_ins = walk_q.scalar()
    # AND THE OTHER HALF OF THE SAME COUNT, so the two add to the headline.
    # `patients_named` is a count of PEOPLE and belongs nowhere near a count
    # of sales: 41 sales on 19 November belonged to 21 named people and 18
    # walk-ins, and 21 + 18 is 39. A tile whose own two halves do not add to
    # its headline is a tile nobody can defend, which is the whole complaint
    # this was written for.
    named_sales = int((sales_n or 0) - (walk_ins or 0))

    # WHAT WAS HANDED OVER, FROM WHERE IT IS RECORDED. A sale carries no
    # "amount paid" column at all - what was taken lives on `SaleTender`, one
    # row per instrument, with change given back held as a negative row. So
    # the plain sum of `amount_in_base` is the net of the drawer, and a sale
    # settled in two currencies is counted once in the pharmacy's own.
    taken_q = (db.query(func.sum(SaleTender.amount_in_base))
               .join(Sale, Sale.id == SaleTender.sale_id)
               .filter(day >= start, day <= end)
               .filter(Sale.status.notin_(NOT_A_SALE)))
    taken_q = clocked(taken_q)
    if branch_id:
        taken_q = taken_q.filter(Sale.branch_id == int(branch_id))
    collected = float(taken_q.scalar() or 0)

    # AND THE TILLS THAT NEVER WROTE A TENDER ROW, WHICH ARE REAL TAKINGS.
    #
    # `SaleTender` is where a settlement is recorded now, and the sum above
    # was the whole answer - but a sale can be settled with the money written
    # on the SALE instead, in `amount_tendered` and `change_due`, and 32 of
    # them at this one pharmacy in November were. Every one is marked paid,
    # names its method - "cash", "card" - and holds the cash handed over and
    # the change given back. They are ordinary counter sales.
    #
    # They were worth 254.25 and NOT ONE CENT of it reached this figure. On
    # 19 November the screen led with 305.49 taken against 663.49 invoiced,
    # and 100.00 of the difference was eight cash and card sales it could not
    # see. A headline figure that is quietly short is worse than no headline:
    # somebody counts the drawer against it and finds a surplus they cannot
    # explain, which reads as a till error.
    #
    # So: tenders where there are tenders, and the sale's own record where
    # there are none. Never both for one sale - `tenderless` is exactly the
    # set the sum above missed - and `- change_due`, because what was taken is
    # what stayed in the drawer.
    tenderless = (db.query(func.sum(func.coalesce(Sale.amount_tendered, 0)
                                    - func.coalesce(Sale.change_due, 0)))
                  .filter(day >= start, day <= end)
                  .filter(Sale.status.notin_(NOT_A_SALE))
                  .filter(~Sale.id.in_(db.query(SaleTender.sale_id))))
    tenderless = clocked(tenderless)
    if branch_id:
        tenderless = tenderless.filter(Sale.branch_id == int(branch_id))
    collected += float(tenderless.scalar() or 0)

    # AND WHAT IS STILL OUT. Every sale raised and not settled in full, which
    # is the figure a dispensary chases rather than celebrates.
    owed_q = (db.query(func.count(Sale.id), func.sum(Sale.total))
              .filter(day >= start, day <= end)
              .filter(Sale.status.notin_(NOT_A_SALE))
              .filter(Sale.status != "paid"))
    owed_q = clocked(owed_q)
    if branch_id:
        owed_q = owed_q.filter(Sale.branch_id == int(branch_id))
    unpaid_n, unpaid_raised = owed_q.one()
    on_those = (db.query(func.sum(SaleTender.amount_in_base))
                .join(Sale, Sale.id == SaleTender.sale_id)
                .filter(day >= start, day <= end)
                .filter(Sale.status.notin_(NOT_A_SALE))
                .filter(Sale.status != "paid"))
    on_those = clocked(on_those)
    if branch_id:
        on_those = on_those.filter(Sale.branch_id == int(branch_id))
    # The same fallback, for the same reason: a part-settled sale that wrote
    # its money on itself would otherwise read as owing the whole bill.
    on_those_own = (db.query(func.sum(func.coalesce(Sale.amount_tendered, 0)
                                      - func.coalesce(Sale.change_due, 0)))
                    .filter(day >= start, day <= end)
                    .filter(Sale.status.notin_(NOT_A_SALE))
                    .filter(Sale.status != "paid")
                    .filter(~Sale.id.in_(db.query(SaleTender.sale_id))))
    on_those_own = clocked(on_those_own)
    if branch_id:
        on_those_own = on_those_own.filter(Sale.branch_id == int(branch_id))
    unpaid = round(float(unpaid_raised or 0) - float(on_those.scalar() or 0)
                   - float(on_those_own.scalar() or 0), 2)

    allowed: dict = {}
    for row in rows:
        for code, value in (row.get("allowed") or {}).items():
            allowed[code] = round(allowed.get(code, 0.0) + float(value), 2)

    def summed(key: str) -> float:
        return round(sum(float(r.get(key) or 0) for r in rows), 2)

    def counted(key: str) -> int:
        return int(sum(int(r.get(key) or 0) for r in rows))

    base = currency.base_code()

    # WHO DISPENSED, over the same hours. Computed here rather than in the
    # return below because the answer is wanted twice - as the breakdown and
    # as the chosen person's name - and it is a four-table join.
    dispensers = by_pharmacist(db, start, end, branch_id,
                               from_minute=from_minute, to_minute=to_minute)

    # WHAT IT COST, over exactly this window.
    #
    # Wrapped, because a screen that cannot draw its takings is still worth
    # drawing: if the chart of accounts has not been seeded or the ledger is
    # empty this must say so rather than take the whole summary down with it.
    try:
        from . import expenses as expense_books
        got = expense_books.against_sales(db, branch_id=branch_id,
                                          start=start, end=end)
        books = {
            "cost_of_sales": got.get("cost_of_sales"),
            "expenses": got.get("operating_expenses"),
            "gross_profit": got.get("gross_profit"),
            "net_profit": got.get("net_profit"),
            "gross_margin": got.get("gross_margin"),
            "net_margin": got.get("net_margin"),
            "expense_lines": got.get("lines") or [],
            "books_sales": got.get("sales"),
            "books_said": got.get("said") or "",
            # WHETHER ANYTHING IS RECORDED AT ALL, said rather than shown as
            # a zero. Nothing posted and 0.00 of expenses look identical on
            # a screen and mean completely different things - one is a shop
            # that spent nothing and the other is a shop that has not told
            # the system what it spent.
            "books_recorded": bool(got.get("recorded")),
        }
    except Exception as why:  # noqa: BLE001 - reported, never raised
        books = {"books_recorded": False, "expense_lines": [],
                 "books_said": f"The books could not be read: {why}"}

    return {
        "from": start.isoformat(),
        "to": end.isoformat(),
        "days": (end - start).days + 1,
        "base": base,
        # --- the money
        "collected": round(float(collected or 0), 2),
        "invoiced": round(float(invoiced or 0), 2),
        "still_to_collect": round(float(unpaid or 0), 2),
        "still_to_collect_count": int(unpaid_n or 0),
        "dispensary": summed("dispensary"),
        "front_shop": summed("pos"),
        # --- the medical aids
        "aid_allowed": allowed,
        "aid_answered": counted("claims_answered"),
        "aid_part": counted("claims_part"),
        "aid_waiting": counted("claims_waiting"),
        "aid_refused": counted("claims_refused"),
        "aid_claims": counted("claims"),
        # --- what the patient paid on top
        "shortfall": summed("patient_part"),
        "levies": summed("levies"),
        # --- the work
        "customers": int(sales_n or 0),
        "patients_named": int(named or 0),
        "walk_ins": int(walk_ins or 0),
        "named_sales": named_sales,
        "scripts": counted("scripts"),
        "items": counted("lines"),
        # --- WHAT IT COST AND WHAT IS LEFT, over this same window.
        #
        # Off the journal, through `expenses.against_sales`, because an
        # expense posted as an ordinary journal entry is a real expense and
        # a figure that only counted the expense form's own rows would
        # under-report every pharmacy that already does its books properly.
        #
        # The SAME from and to as everything above it. A profit figure over
        # a different window from the takings beside it is worse than none:
        # they would disagree and both would look authoritative.
        **books,
        # NEVER NARROWED TO THE CHOSEN PERSON. This is what fills the
        # pharmacist selector and what the chosen one is compared against;
        # narrowed, it would answer with one row and the selector would lose
        # its other options.
        "who_dispensed": dispensers,
        # ---- WHAT THE NARROWING WAS, AND WHAT IT COULD NOT REACH.
        #
        # Sent as data so the screen marks the tiles rather than deciding for
        # itself which of them a filter touched. A tile showing the whole
        # shop's figure under a pharmacist filter, with nothing saying so, is
        # exactly the screen `by_pharmacist` refused to build.
        "narrowed": {
            "from_time": said_time(from_minute),
            "to_time": said_time(to_minute),
            "user_id": who,
            # THE NAME OFF THE LIST ABOVE rather than a second query. The
            # first draft ran `by_pharmacist` twice - a four-table join for a
            # string the breakdown already holds.
            "who": next((r["who"] for r in dispensers
                         if r["user_id"] == who), "") if who else "",
            "cannot_reach": sorted(set(
                (HOURS_CANNOT_REACH if (from_minute is not None
                                        or to_minute is not None) else ())
                + (PHARMACIST_CANNOT_REACH if who else ()))),
            # WHETHER THE CHOSEN PERSON DISPENSED ANYTHING IN THIS WINDOW.
            # Nought scripts for a real pharmacist and a pharmacist who was
            # not here are different answers, and the screen says which.
            "who_worked": bool(who) and any(r["user_id"] == who
                                            for r in dispensers),
        },
    }


def _total(rows: list[dict]) -> dict:
    """A period from its days, with the percentages recomputed and never averaged.

    THE AVERAGE OF PERCENTAGES IS NOT THE PERCENTAGE OF THE TOTAL, and a month
    whose margin is worked out by averaging thirty daily margins gives the
    quietest day the same weight as the busiest. The workbook this came from
    makes the same correction by hand, in a SUMPRODUCT.
    """
    out = _blank_day("")
    for key in ("dispensary", "dispensary_cost", "pos", "pos_cost",
                "purchases", "goods_received", "ibt_in_value", "invoiced",
                "ibt_value", "levies"):
        out[key] = round(sum(r[key] for r in rows), 2)
    for key in ("scripts", "lines", "pos_transactions", "receipts",
                "ibts_in", "invoices",
                "ibts", "claims", "linked_lines", "sale_lines"):
        out[key] = sum(r[key] for r in rows)
    claimed: dict = {}
    for row in rows:
        for currency, value in (row.get("claimed") or {}).items():
            claimed[currency] = round(claimed.get(currency, 0.0) + value, 2)
    out["claimed"] = claimed
    # A LEVY OF NOUGHT ACROSS A WHOLE MONTH IS NOT A MEASUREMENT EITHER.
    # `Claim.levy` is populated by the pricing path and is empty on every
    # claim this estate has raised, so the figure is withheld rather than
    # reported as "patients paid nothing".
    out["levies_recorded"] = any(r["levies"] for r in rows)
    out.pop("day", None)
    return _derive(out)


# ------------------------------------------------------------- the scorecard

def _grade(spec: dict, actual, target) -> dict:
    """One line of the scorecard: the figure, the promise, and which way it went."""
    row = {"key": spec["key"], "label": spec["label"], "kind": spec["kind"],
           "actual": actual, "target": target,
           "ceiling": bool(spec.get("ceiling")), "hint": spec["hint"]}
    if actual is None:
        row["status"] = "unknown"
        row["said"] = "Nothing was recorded for this."
        return row
    if not target:
        # A TARGET NOBODY SET IS NOT A TARGET OF ZERO. Grading against one
        # would mark every day a pass, which is worse than saying nothing.
        row["status"] = "untargeted"
        row["said"] = "No target has been set for this."
        return row
    row["pct"] = round(actual / target * 100, 1) if target else None
    if spec.get("ceiling"):
        row["status"] = "over" if actual > target else "ok"
        row["said"] = ("Over the limit" if actual > target else "Within limit")
    else:
        row["status"] = "ok" if actual >= target else "below"
        row["said"] = "On target" if actual >= target else "Below"
    return row


def _scorecard(db: Session, latest: dict | None, mtd: dict,
               reported: int) -> list[dict]:
    chosen = {t["key"]: t["value"] for t in targets(db)}
    if latest is None:
        return []
    return [
        _grade(TARGET_KEYS["turnover_day"], latest["turnover"],
               chosen["turnover_day"]),
        _grade(TARGET_KEYS["gp_pct"], latest["gp_pct"], chosen["gp_pct"]),
        _grade(TARGET_KEYS["rx_gp_pct"], latest["rx_gp_pct"], chosen["rx_gp_pct"]),
        _grade(TARGET_KEYS["pos_gp_pct"], latest["pos_gp_pct"], chosen["pos_gp_pct"]),
        _grade(TARGET_KEYS["scripts_day"], float(latest["scripts"]),
               chosen["scripts_day"]),
        _grade(TARGET_KEYS["purchases_day"], latest["purchases"],
               chosen["purchases_day"]),
    ]


# ----------------------------------------------------------- the dispensers

def minutes_of(said: str):
    """"08:30" as 510 minutes past midnight, or None for anything else.

    Returns None rather than raising for a blank or a typo, because the only
    caller is a query string and the right answer to "not a time" is "no time
    filter", not a 500 on a report somebody is reading.
    """
    bits = str(said or "").strip().split(":")
    if len(bits) != 2 or not all(b.isdigit() for b in bits):
        return None
    hour, minute = int(bits[0]), int(bits[1])
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return hour * 60 + minute


def said_time(minute) -> str:
    """510 as "08:30", or "" for nothing.

    The inverse of `minutes_of`, here rather than in the router because the
    service's own answer echoes the window it applied - and an echo built in
    one place and read in another is how a screen comes to state a filter it
    is not showing.
    """
    if minute is None:
        return ""
    return "%02d:%02d" % divmod(int(minute), 60)


def _in_the_working_day(column, since, until):
    """A clause keeping only the rows dispensed between two clock times.

    WHY `extract` AND NOT A STRING COMPARE. `strftime` is SQLite's and
    `to_char` is Postgres's; this runs on SQLite locally and Postgres in
    production, and a report that is right in one and silently wrong in the
    other is the exact failure the portability guard exists for.
    SQLAlchemy's `extract` compiles to each dialect's own thing.

    IT HANDLES A SHIFT THAT CROSSES MIDNIGHT. 22:00 to 02:00 is four hours of
    a night pharmacy, not an empty set, so when the start is after the end
    the clause becomes "at or after the start OR at or before the end". Read
    the other way round it would quietly answer nothing, and a night shift
    with no scripts on it looks like a quiet night rather than a bug.
    """
    if since is None and until is None:
        return None
    clock = (extract("hour", column) * 60) + extract("minute", column)
    if since is None:
        return clock <= until
    if until is None:
        return clock >= since
    if since <= until:
        return and_(clock >= since, clock <= until)
    return or_(clock >= since, clock <= until)


def _dispensers(db: Session, start: date, end: date, branch_id=None,
                from_minute=None, to_minute=None) -> list[dict]:
    """Who dispensed what, over the period.

    TWO QUERIES, BECAUSE ONE OF THEM MULTIPLIES.

    The obvious version joins Dispensing to PrescriptionItem to SaleItem and
    sums the money in the same pass as it counts the scripts. It reported
    9,094.58 against an October whose dispensary took 1,743.47 - five times
    over - because the join fans out: a prescription item supplied across two
    visits has two dispensings, and the sale line behind it is then summed
    twice. The counts were right and the money was not, which is the worst
    shape for a mistake like this to take, because the table looks sensible.

    So the counting and the money are worked out separately and joined in
    Python. Counts come off the dispensings, where one row is one event.
    Money comes off the sale lines, where one row is one charge, attributed to
    whoever dispensed that prescription item FIRST - a line is charged once
    and so can only be credited once.
    """
    # ---- who dispensed each prescription item, earliest first --------
    # THE CLOCK NARROWS OWNERSHIP TOO, not only the counts. The money is
    # attributed through this subquery, so a line first dispensed outside the
    # hours being asked about must not be credited to somebody inside them.
    clock = _in_the_working_day(Dispensing.dispensed_at, from_minute, to_minute)
    first_q = (db.query(Dispensing.prescription_item_id.label("item_id"),
                        func.min(Dispensing.id).label("dispensing_id"))
               .filter(func.date(Dispensing.dispensed_at) >= start,
                       func.date(Dispensing.dispensed_at) <= end))
    if clock is not None:
        first_q = first_q.filter(clock)
    first = first_q.group_by(Dispensing.prescription_item_id).subquery()
    owner = (db.query(first.c.item_id.label("item_id"),
                      Dispensing.dispensed_by_id.label("user_id"))
             .join(Dispensing, Dispensing.id == first.c.dispensing_id)
             .subquery())

    # ---- the counts, one row per event -------------------------------
    day = func.date(Dispensing.dispensed_at)
    counts = (
        db.query(Dispensing.dispensed_by_id,
                 func.count(func.distinct(PrescriptionItem.prescription_id)),
                 func.count(Dispensing.id),
                 func.count(func.distinct(day)))
        .join(PrescriptionItem,
              PrescriptionItem.id == Dispensing.prescription_item_id)
        .filter(day >= start, day <= end)
    )
    if clock is not None:
        counts = counts.filter(clock)
    if branch_id:
        counts = (counts.join(Sale, Sale.id == Dispensing.sale_id)
                  .filter(Sale.branch_id == int(branch_id)))
    counted = {uid: (int(scripts or 0), int(items or 0), int(days or 0))
               for uid, scripts, items, days
               in counts.group_by(Dispensing.dispensed_by_id).all()}

    # ---- the money, one row per charge -------------------------------
    lines = _share_subquery(db)
    share = case(
        (lines.c.lines > 0, SaleItem.line_total / lines.c.lines * Sale.total),
        else_=SaleItem.line_total,
    )
    sold = (
        db.query(owner.c.user_id,
                 func.sum(share),
                 func.sum(_line_cost() * SaleItem.quantity))
        .select_from(SaleItem)
        .join(owner, owner.c.item_id == SaleItem.prescription_item_id)
        .join(Sale, Sale.id == SaleItem.sale_id)
        .join(Product, Product.id == SaleItem.product_id)
        .join(lines, lines.c.sale_id == SaleItem.sale_id)
        .filter(Sale.status != "void")
    )
    if branch_id:
        sold = sold.filter(Sale.branch_id == int(branch_id))
    money = {uid: (round(float(gross or 0), 2), round(float(cost or 0), 2))
             for uid, gross, cost in sold.group_by(owner.c.user_id).all()}

    names = dict(db.query(User.id, User.full_name)
                 .filter(User.id.in_([u for u in counted if u is not None]
                                     or [0])).all())

    rows = []
    for uid, (scripts, items, days) in counted.items():
        gross, cost = money.get(uid, (0.0, 0.0))
        rows.append({
            "id": uid,
            "name": names.get(uid) or "Not recorded",
            "days": days, "scripts": scripts, "items": items,
            "gross": gross, "profit": round(gross - cost, 2),
            "scripts_per_day": (round(scripts / days, 1) if days else None),
            "items_per_script": (round(items / scripts, 1) if scripts else None),
            "gross_per_script": (round(gross / scripts, 2) if scripts else None),
            "margin": (round((gross - cost) / gross * 100, 1) if gross else None),
        })
    rows.sort(key=lambda r: -r["scripts"])
    total = sum(r["scripts"] for r in rows) or 0
    for row in rows:
        row["share"] = (round(row["scripts"] / total * 100, 1) if total else None)
    return rows




def dispensers_between(db: Session, start: date, end: date,
                       branch_id=None, from_time="", to_time="") -> list[dict]:
    """The same table, over any stretch of days rather than a month.

    `_dispensers` was private and only ever called with a month's bounds,
    which is what the screen's own panel could ask for and nothing else. The
    counter asked for a time filter on that panel, and the work was already
    range-shaped - every query in there takes a start and an end - so this
    is the name it is asked for by, not a second implementation.

    The shares it returns are shares of EVERYBODY over the range. Narrowing
    to one dispenser is the caller's to do, after, for that reason.
    """
    return _dispensers(db, start, end, branch_id,
                       minutes_of(from_time), minutes_of(to_time))

# ------------------------------------------------------------ the whole thing

def _this_month() -> str:
    """The month the performance screen opens on, as these functions want it.

    THE DEFAULT LIVED IN ONE CALLER AND THE OTHERS CRASHED.

    `performance()` works out today's month before it asks for bounds, so the
    screen has always been fine. The export routes do not: they pass
    `month or ""` straight through, `"".split("-")[:2]` is `[""]`, and
    `int("")` raises - which the user meets as "Something went wrong at our
    end" on the Download button, with nothing on the screen having gone
    wrong. Two faults in the trail, 2026-11-17, ten seconds apart: the day
    sheet and the per-dispenser sheet.

    So the default belongs HERE, beside the parsing, where every caller gets
    it rather than every caller having to remember it.
    """
    today = date.today()
    return "%04d-%02d" % (today.year, today.month)


def _month_bounds(month: str) -> tuple[date, date]:
    """First and last day of a `YYYY-MM`. Nothing given means this month."""
    parts = [p for p in str(month or "").split("-")[:2] if p.strip().isdigit()]
    if len(parts) < 2:
        parts = _this_month().split("-")
    year, mon = int(parts[0]), int(parts[1])
    # A month outside 1-12 is a typed query string, not a date. Answering the
    # current month is right for a blank; answering December for "2026-13"
    # would be inventing a period and putting a figure under it.
    if not 1 <= mon <= 12:
        raise ValueError(f"{month!r} is not a month. It reads YYYY-MM.")
    return date(year, mon, 1), date(year, mon, calendar.monthrange(year, mon)[1])


def _months_before(month: str, count: int) -> list[str]:
    year, mon = (int(part) for part in _month_bounds(month)[0]
                 .strftime("%Y-%m").split("-")[:2])
    out = []
    for _ in range(count):
        mon -= 1
        if mon == 0:
            mon, year = 12, year - 1
        out.append("%04d-%02d" % (year, mon))
    return list(reversed(out))


def performance(db: Session, *, month: str | None = None, branch_id=None,
                history: int = 3) -> dict:
    """Everything the dispensary performance screen draws, in one answer.

    One request rather than seven, because every panel on that screen is a
    different cut of the same days and seven round trips would draw the page
    seven times. See `scoped-loading-is-the-rule`: the frame is written at
    once and only the figures wait.
    """
    today = date.today()
    month = month or today.strftime("%Y-%m")
    start, end = _month_bounds(month)
    # A month still running is reported to yesterday-or-today and no further:
    # the empty tail of the month is not a collapse in trade.
    through = min(end, today) if (start.year, start.month) == (today.year, today.month) else end

    daily = days_between(db, start, end, branch_id)
    reported = [r for r in daily if r["day"] <= through.isoformat()]
    traded = [r for r in reported if r["turnover"] > 0 or r["scripts"] > 0]
    mtd = _total(reported)
    latest = traded[-1] if traded else None

    months = []
    for key in _months_before(month, max(0, history)) + [month]:
        m_start, m_end = _month_bounds(key)
        m_through = min(m_end, today)
        if m_start > today:
            continue
        rows = days_between(db, m_start, m_through, branch_id)
        summary = _total(rows)
        summary["month"] = key
        summary["label"] = m_start.strftime("%b-%y")
        summary["days"] = len(rows)
        summary["partial"] = m_through < m_end
        summary["traded"] = len([r for r in rows
                                 if r["turnover"] or r["scripts"]])
        summary["per_day"] = _per_day(summary, len(rows))
        months.append(summary)

    chosen = {t["key"]: t["value"] for t in targets(db)}
    return {
        "month": month,
        "month_label": start.strftime("%B %Y"),
        "branch_id": int(branch_id) if branch_id else None,
        "days_in_month": len(daily),
        "days_reported": len(reported),
        "days_traded": len(traded),
        "latest_day": latest["day"] if latest else "",
        "latest": latest,
        "mtd": mtd,
        "mtd_per_day": _per_day(mtd, len(reported)),
        "targets": targets(db),
        "scorecard": _scorecard(db, latest, mtd, len(reported)),
        "month_progress": (round(mtd["turnover"] / chosen["turnover_month"] * 100, 1)
                           if chosen["turnover_month"] else None),
        "daily": daily,
        "months": months,
        "dispensers": _dispensers(db, start, through, branch_id),
        "revenue_centre": _revenue_centre(months, reported, traded),
        "findings": _findings(months, reported, traded, chosen),
    }


def _per_day(row: dict, days: int) -> dict:
    """The same period divided by its calendar days, which is how months compare.

    A 28-day month against a 31-day month is not a 10% decline, and comparing
    their totals says it is. The workbook makes the same division on its own
    'PER CALENDAR DAY' block.
    """
    if not days:
        return {}
    out = {}
    for key in ("dispensary", "pos", "turnover", "gross_profit", "purchases",
                "levies"):
        out[key] = round(row[key] / days, 2)
    for key in ("scripts", "pos_transactions"):
        out[key] = round(row[key] / days, 1)
    # `claimed` is a figure per currency and stays one. There is no such thing
    # as an average of ZWG and USD together, and a per-day line that quietly
    # added them would be the same fault one division further on.
    out["claimed"] = {k: round(v / days, 2)
                      for k, v in (row.get("claimed") or {}).items()}
    return out


def _revenue_centre(months: list[dict], reported: list[dict],
                    traded: list[dict]) -> dict:
    """The dispensary on its own: the months as daily averages, then this month's days.

    The shape of the pharmacy's own 'Dispensary Revenue Centre' sheet, which
    puts three monthly averages above the current month's individual days so
    that one day can be read against a normal one.
    """
    # COMPARED WITH THE LAST MONTH THAT COULD BE SPLIT, not simply the last
    # one. Measuring against an imported month whose dispensary reads nought
    # makes every ordinary day look like a record.
    base = next((m for m in reversed(months[:-1]) if m.get("split_known")), None)
    normal = (base or {}).get("per_day", {}).get("dispensary") or 0.0

    def against(value, known=True, traded=True):
        # A DAY THAT DID NOT TRADE IS NOT A DAY DOWN A HUNDRED PER CENT, and a
        # month whose lines carry no script link is not a month of nought
        # either. Both used to read as -100% beside the days that did trade.
        if not known or not traded or not normal:
            return None
        return round(value / normal * 100 - 100, 1)

    rows = []
    for m in months[:-1]:
        per = m["per_day"]
        rows.append({
            "split_known": m.get("split_known", True),
            "period": m["label"] + " daily avg", "day": "%d days" % m["days"],
            "dispensary": (per.get("dispensary")
                           if m.get("split_known", True) else None),
            "scripts": per.get("scripts"),
            "value_per_script": (round(per["dispensary"] / per["scripts"], 2)
                                 if per.get("scripts")
                                 and m.get("split_known", True) else None),
            "rx_gp_pct": m["rx_gp_pct"], "levies": per.get("levies"),
            "share": m["dispensary_share"],
            "against": against(per.get("dispensary", 0), m.get("split_known", True)),
            "kind": "average",
        })
    for row in reported:
        rows.append({
            "split_known": row["split_known"],
            "period": datetime.fromisoformat(row["day"]).strftime("%d-%b"),
            "day": row["weekday"], "dispensary": row["dispensary"],
            "scripts": row["scripts"], "value_per_script": row["value_per_script"],
            "rx_gp_pct": row["rx_gp_pct"], "levies": row["levies"],
            "share": row["dispensary_share"],
            "against": against(row["dispensary"], row["split_known"],
                               bool(row["turnover"] or row["scripts"])),
            "traded": bool(row["turnover"] or row["scripts"]),
            "kind": "day",
        })
    this = months[-1] if months else None
    if this:
        per = this["per_day"]
        rows.append({
            "split_known": this.get("split_known", True),
            "period": this["label"] + " MTD daily avg",
            "day": "%d days" % this["days"], "dispensary": per.get("dispensary"),
            "scripts": per.get("scripts"),
            "value_per_script": (round(per["dispensary"] / per["scripts"], 2)
                                 if per.get("scripts") else None),
            "rx_gp_pct": this["rx_gp_pct"], "levies": per.get("levies"),
            "share": this["dispensary_share"],
            "against": against(per.get("dispensary", 0),
                               this.get("split_known", True)),
            "kind": "total",
        })

    # Weekdays only, because a Sunday in the average is what makes a week look
    # like a decline. Offered beside the figure rather than instead of it.
    weekdays = [r for r in traded if r["weekday"] not in ("Sat", "Sun")]
    weekday = None
    if weekdays:
        money = sum(r["dispensary"] for r in weekdays)
        scripts = sum(r["scripts"] for r in weekdays)
        weekday = {
            "days": len(weekdays),
            "dispensary": round(money / len(weekdays), 2),
            "scripts": round(scripts / len(weekdays), 1),
            "value_per_script": (round(money / scripts, 2) if scripts else None),
            "against": against(money / len(weekdays)),
        }
    return {"rows": rows, "compared_with": (base or {}).get("label", ""),
            "weekday": weekday}


def _findings(months: list[dict], reported: list[dict], traded: list[dict],
              chosen: dict) -> list[str]:
    """A short reading of the numbers, in the words a manager would use.

    EVERY SENTENCE HERE IS DERIVED, NOT WRITTEN. Each one names the figures it
    is built from so it can be checked against the table above it, and a
    finding with nothing behind it is left out rather than softened into
    something that sounds like analysis.
    """
    said = []
    if len(months) < 2:
        return said
    this = months[-1]
    # A MONTH WHOSE SPLIT IS UNKNOWN CANNOT BE THE THING THIS ONE IS READ
    # AGAINST, so the comparison reaches back to the last month that can be,
    # and says which one it used. Silence is better than "the dispensary is up
    # 2,400%" against a month that was never measured.
    before = next((m for m in reversed(months[:-1]) if m.get("split_known")
                   and m["per_day"].get("turnover")), None)
    if before is None:
        return ["There is no earlier month this one can be read against: the "
                "sales before it carry no dispensary link, so their split "
                "between the dispensary and the front shop was never recorded."]
    now, was = this["per_day"], before["per_day"]

    if was.get("turnover"):
        change = now["turnover"] / was["turnover"] * 100 - 100
        said.append(
            "Turnover per day is %s on %s: %s against %s a day."
            % (_moved(change), before["label"],
               _money(now["turnover"]), _money(was["turnover"])))

    if was.get("dispensary"):
        change = now["dispensary"] / was["dispensary"] * 100 - 100
        said.append(
            "The dispensary is %s: %s a day against %s, and %s%% of turnover "
            "against %s%%."
            % (_moved(change), _money(now["dispensary"]), _money(was["dispensary"]),
               this["dispensary_share"], before["dispensary_share"]))

    if was.get("scripts") and now.get("scripts"):
        volume = now["scripts"] / was["scripts"] * 100 - 100
        this_value = (now["dispensary"] / now["scripts"]) if now["scripts"] else 0
        was_value = (was["dispensary"] / was["scripts"]) if was["scripts"] else 0
        if was_value:
            value = this_value / was_value * 100 - 100
            # WHICH OF THE TWO MOVED is the whole question. A dispensary that
            # is quiet and one whose baskets have shrunk need opposite answers,
            # and the turnover line alone cannot tell them apart.
            said.append(
                "The change is %s: scripts a day are %s (%s against %s) while "
                "the value of each is %s (%s against %s)."
                % ("volume" if abs(volume) > abs(value) else "value",
                   _moved(volume), now["scripts"], was["scripts"],
                   _moved(value), _money(this_value), _money(was_value)))

    if this["rx_gp_pct"] is not None and before["rx_gp_pct"] is not None:
        points = this["rx_gp_pct"] - before["rx_gp_pct"]
        said.append(
            "Dispensary margin is %s%s points at %s%%, against %s%% on %s."
            % ("up " if points >= 0 else "down ", abs(round(points, 1)),
               this["rx_gp_pct"], before["rx_gp_pct"], before["label"]))

    if was.get("pos") and now.get("pos"):
        change = now["pos"] / was["pos"] * 100 - 100
        if this["dispensary_share"] and before["dispensary_share"] \
                and this["dispensary_share"] < before["dispensary_share"] \
                and change > 0:
            said.append(
                "The front shop is masking it: POS is %s at %s a day while the "
                "dispensary's share of turnover fell to %s%%."
                % (_moved(change), _money(now["pos"]), this["dispensary_share"]))

    target = chosen.get("turnover_month")
    if target and this.get("turnover"):
        done = this["turnover"] / target * 100
        said.append("The month is %s%% of its %s target, over %d day%s."
                    % (round(done, 1), _money(target), this["days"],
                       "" if this["days"] == 1 else "s"))
    return said


def _moved(pct: float) -> str:
    if abs(pct) < 0.5:
        return "flat"
    return "%s %s%%" % ("up" if pct > 0 else "down", abs(round(pct, 1)))


def _money(value: float) -> str:
    return "%s%s" % ("-" if value < 0 else "", "{:,.2f}".format(abs(value)))
