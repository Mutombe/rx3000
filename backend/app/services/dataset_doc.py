"""A grid taken away as a file, labelled with what it is.

WHY THIS EXISTS
---------------

There are two ways a set of rows leaves this system. One is a report from the
catalogue: declared, titled, with a stated purpose and parameters, rendered by
`report_doc` into a document with a letterhead, the figures it is about, a
chart of them and a table with its totals. The other is the Export button that
sits on top of nearly every grid in the product, which served
`rx5000-products-2026-11-13.pdf` - a slug, a dash and the day somebody pressed
the button - through a second, thinner renderer of its own: equal column
widths, no purpose, no figures, no chart, and a heading made by replacing the
hyphens in the file name with spaces.

So the same pharmacy got two different qualities of document depending which
screen they happened to be standing on, and the worse one is the one on every
screen. This module closes that: a dataset is given a title, a sentence saying
what it is for, and real columns, and is then rendered by exactly the same
`report_doc.build` as the hundred reports in the catalogue.

THE NAME IS PART OF THE LABEL. A folder of forty of these could not be told
apart without opening every one, because every name was the dataset's internal
slug and today's date. A dataset is a snapshot rather than a period, so the
date it was taken is genuinely part of what it is - it is said as "as at", in
words, after a title a person would recognise.
"""
from __future__ import annotations

from dataclasses import replace

import datetime as _dt

from .reports.engine import Column, Report

#: Every dataset the export endpoint serves: its title, and what it is for.
#:
#: THE SENTENCE IS NOT DECORATION. These files are opened weeks later by
#: somebody who did not export them - an accountant, a funder's auditor, a
#: locum - and a page of columns with no statement of what it is and why it
#: was produced is a page that gets queried rather than used. The sentence is
#: the same one the document prints under its title.
CATALOGUE: dict[str, tuple[str, str]] = {
    "products": (
        "Product catalogue",
        "Every active line the pharmacy sells, with what is on hand and what "
        "it costs and sells for. This is the file a price review is worked "
        "from, and the one that moves the catalogue to another system."),
    "batches": (
        "Stock by batch",
        "Each batch still holding stock, with its expiry date and what it "
        "cost. Expiry is managed from this: a batch is only short-dated in "
        "relation to how much of it is left."),
    "count-variance": (
        "Stocktake variance report",
        "What a count found, priced at cost, worst first. One row per line "
        "that disagreed with the system - with the first figure where there "
        "was a recount, because a line counted 400 and corrected to 40 is "
        "the most interesting line on the count. This is the document that "
        "justifies moving the stock."),
    "count-batches": (
        "Stocktake batch trail",
        "Every box read off a shelf on one count: the number printed on it, "
        "the expiry printed on it, and how many were there. Batches the "
        "records do not hold are marked, because a carton nobody booked in "
        "is the most useful thing a count turns up."),
    "count-sheet": (
        "Stocktake count sheet",
        "A sheet to count against, line by line, with the system's figure "
        "deliberately beside a blank column. A count that is prefilled is a "
        "count nobody did."),
    "patients": (
        "Patient register",
        "Everybody on the pharmacy's books, with how to reach them, who "
        "funds them, and what they are allergic to. A recall list, a renewal "
        "mail merge, and the pharmacy's own copy of its own records."),
    "scripts": (
        "Prescriptions received",
        "Every script taken in, who wrote it and who it is for. Read "
        "alongside the dispensing register when a line has to be traced from "
        "the paper to the shelf."),
    "dispensings": (
        "Dispensing register",
        "What was handed over, to whom, by whom and when. The statutory "
        "record of the pharmacy's own activity, and the first thing an "
        "inspector asks for."),
    "will-call": (
        "Waiting to be collected",
        "Dispensed medicine still on the shelf behind the counter. Worked "
        "through to telephone patients before a script is old enough to need "
        "re-dispensing."),
    "repeats-due": (
        "Repeats due",
        "Patients whose next repeat is due or overdue. The call list that "
        "turns a chronic patient into a returning one rather than a lapsed "
        "one."),
    "claims": (
        "Claims submitted",
        "Every claim sent to a funder, what was asked for and what was "
        "allowed. Reconciled against a remittance to find what was shorted."),
    "to-follows": (
        "Owed to patients",
        "Medicine paid for or claimed for and not yet handed over. An "
        "obligation the pharmacy is carrying, and the oldest ones are the "
        "ones that become complaints."),
    "money-owed": (
        "Money owed to the pharmacy",
        "Sales still unsettled, with the patient's telephone number beside "
        "each. This is what a collections call is worked from, which is why "
        "it carries the number and not just the balance."),
    "journal": (
        "General journal",
        "Every accounting entry in date order, with its debit and its credit. "
        "The audit trail behind the trial balance."),
    "trial-balance": (
        "Trial balance",
        "Every account with its balance, debits against credits. If the two "
        "columns do not agree, nothing built on top of them can be trusted."),
    "account-ledger": (
        "Account movements",
        "Every line that moved one account, with the running balance beside "
        "it. What a query about a figure on the trial balance is settled "
        "with."),
    "accounts": (
        "Chart of accounts",
        "The accounts the ledger is kept in, and what each is for. Handed to "
        "an accountant at the start of an engagement."),
    "payables": (
        "Owed to suppliers",
        "Supplier invoices outstanding, oldest first. What the next payment "
        "run is decided from."),
    "suppliers": (
        "Supplier list",
        "Who the pharmacy buys from and how to reach them, with the terms "
        "each was agreed on."),
    "orders": (
        "Purchase orders",
        "Orders placed, what state each is in and how long it has been "
        "waiting. An order nobody chased is a line that goes out of stock."),
    "deliveries": (
        "Deliveries",
        "Waybills with the address, the telephone number and what is to be "
        "collected on arrival. This is carried, so it is built to be printed "
        "and handed to a driver."),
    "drivers": (
        "Drivers",
        "Who delivers for the pharmacy, and what each has out with them."),
    "shifts": (
        "Till shifts",
        "Each shift opened and closed, what the drawer should have held and "
        "what it did. A difference is a conversation, and this is the record "
        "it is had against."),
    "dispensary-today": (
        "The day's work",
        "What was taken, what the medical aids allowed, what patients owed on "
        "top and how many people were served. Every figure is one somebody "
        "can be asked to defend: a credit note is not a sale, a refused claim "
        "is not income, and a script that was never handed over is not a "
        "script. The claims nobody has answered yet are counted as exactly "
        "that, rather than folded into the money or quietly dropped."),
    "dispensary-day": (
        "The dispensary, day by day",
        "Every calendar day of the month with what the dispensary and the "
        "front shop each took, what it cost, what was bought in and how many "
        "scripts went out. The days nothing happened are here too, because on "
        "a dispensary that is the finding rather than a gap."),
    "branch-targets": (
        "What each branch is aiming at",
        "This month's target for every shop and every measure, with what the "
        "group's own figure is beside it. A shop showing the group's number "
        "has no target of its own set yet, and is being graded against a "
        "figure that was never about it."),
    "patient-requests": (
        "Requests that did not become a supply",
        "Every repeat a patient asked for through the app that they did not "
        "get, worth most first, with which of the three reasons it was: "
        "nobody answered, the pharmacy said no, or the patient cancelled. "
        "Only the first of those is anybody's to fix, and they are kept "
        "apart for that reason."),
    "request-turnaround": (
        "How long patients waited",
        "Asked to answered, and asked to the medicine actually being handed "
        "over, as a median and a mean. The median is the one to read: a "
        "single request left over a long weekend drags a mean past two days "
        "and makes a responsive month look like a bad one. Each row says how "
        "many requests it was measured over."),
    "expenses-vs-sales": (
        "What was spent, against what was taken",
        "Every expense account with something posted to it over the window, "
        "what it came to, and what share of the till it was. Read off the "
        "journal rather than off any one screen, so an expense a bookkeeper "
        "posted directly is counted the same as one recorded at the "
        "counter."),
    "cashup-variance": (
        "What the drawers are out by",
        "Each shop's counted drawers over the window: how many balanced to "
        "the cent, how much they were over, how much short, and the size of "
        "the error either way. Over and short are never netted - a till "
        "forty over and another forty short is two mistakes worth eighty "
        "dollars and a net of nothing."),
    "historic-months": (
        "Months loaded from the old system",
        "Figures for months this software did not measure, loaded from an "
        "export of whatever the pharmacy used before. Every row says where "
        "it came from. These are headlines rather than measurements, and "
        "nothing in them reconciles to a till, because no till here rang "
        "them up."),
    "script-by-dispenser": (
        "Scripts by dispenser",
        "Who dispensed what over the period, with the money attributed to "
        "whoever dispensed each line FIRST - a line is charged once and can "
        "only be credited once. Read for workload and for cover, not as a "
        "league table: a dispenser on the controlled register all week has "
        "fewer scripts and a harder day."),
    "branch-scorecard": (
        "Every branch, measured",
        "Each shop over the window, with what it took, how the money arrived, "
        "what is still unsettled and where a drawer did not balance. The "
        "group view that says which conversation to have this week."),
    "branch-movement": (
        "Stock movement by branch",
        "What moved through each branch over the window - in, out, and what "
        "is sitting still. Where the buying decisions are made from."),
    "cashbook": (
        "Cash book",
        "Every movement of actual cash in the window, in date order, with "
        "a running balance - what the tills took, what was paid out of the "
        "drawer, cash expenses and cash paid to suppliers. Card and wallet "
        "takings are deliberately not in it: they never reached a drawer."),
    "till-register": (
        "Till register",
        "Every sale this till has settled, in the days the register was "
        "showing, with how the money came in and what each sale came to. "
        "What a shift is reconciled from and what an accountant is sent."),
    # THESE TWO WERE DESCRIBING EACH OTHER'S DATA. `register` builds
    # RegisterEntry rows - scheduled medicine received and dispensed - and
    # was titled "Cash register entries", so the file somebody exported
    # from the controlled register, and may hand to an inspector, called
    # itself a till drawer. `compliance` builds ComplianceDocument rows,
    # which are licences and certificates, and was titled "Controlled
    # register". Neither export was wrong in its CONTENT; both said the
    # wrong thing about themselves on the cover.
    "register": (
        "Controlled substances register",
        "Scheduled medicine received and dispensed, with the running "
        "balance an inspector reads, kept as the law requires it to be "
        "kept. Produced for an inspection and for the pharmacy's own "
        "quarterly check."),
    "compliance": (
        "Licences and compliance documents",
        "The certificates and permits the pharmacy holds, who issued each "
        "one, when it expires and what renewing it costs. Read before an "
        "inspection rather than during one."),
    "samples": (
        "Samples and write-offs",
        "Stock that left without being sold, and why. Small amounts that add "
        "up to a real figure, which is the reason they are recorded at all."),
    "branches": (
        "Branches",
        "Every branch of the group, with what it is holding. The group's own "
        "summary of itself."),
    "leads": (
        "Leads",
        "Prospective business and where each has got to. What a sales "
        "follow-up is planned from."),
    "deals": (
        "Deals",
        "Opportunities in the pipeline, with their value and stage. The "
        "pipeline is only worth what the stages honestly say."),
    "tickets": (
        "Cases",
        "Queries raised, who holds each and how long it has been open. A "
        "case nobody answered is the one that is talked about outside."),
}

#: Which part of the pharmacy each dataset belongs to. Printed above the
#: title, so a document that has been printed and put in a pile says what it
#: is about before it is read - and so a stock export and a ledger export are
#: not both headed the same word.
DOMAIN: dict[str, str] = {
    "products": "Stock", "batches": "Stock", "count-sheet": "Stock",
    "count-variance": "Stock", "count-batches": "Stock",
    "samples": "Stock", "branches": "Group",
    "patients": "Patients", "scripts": "Dispensary",
    "dispensings": "Dispensary", "will-call": "Dispensary",
    "repeats-due": "Dispensary", "compliance": "Dispensary",
    "claims": "Claiming", "to-follows": "Claiming",
    "money-owed": "Accounts", "journal": "Accounts",
    "trial-balance": "Accounts", "accounts": "Accounts",
    "account-ledger": "Accounts",
    "payables": "Accounts",
    "suppliers": "Purchasing", "orders": "Purchasing",
    "deliveries": "Deliveries", "drivers": "Deliveries",
    "shifts": "Till", "register": "Till", "till-register": "Till",
    "cashbook": "Accounting",
    "dispensary-day": "Performance", "script-by-dispenser": "Performance",
    "branch-scorecard": "Performance", "branch-movement": "Performance",
    "branch-targets": "Performance", "patient-requests": "Performance",
    "request-turnaround": "Performance", "expenses-vs-sales": "Performance",
    "cashup-variance": "Performance", "historic-months": "Performance",
    "leads": "CRM", "deals": "CRM", "tickets": "CRM",
}

#: Headers that are not simply the key with its underscores removed. A column
#: called `on_hand` is "On hand", which the general rule gets right; one
#: called `cod_amount` is not "Cod Amount".
HEADERS: dict[str, str] = {
    # The performance trackers.
    "measured_over": "Measured over", "median_hours": "Usual wait (hours)",
    "mean_hours": "Average wait (hours)", "share_of_sales": "Share of sales",
    "waiting_days": "Waiting (days)", "asked_on": "Asked on",
    "out_by": "Out by", "drawers_balanced": "Balanced to the cent",
    "period_code": "Month", "set_by": "Set by", "group_figure": "Group figure",
    "gross_profit_value": "Gross profit",
    "taken": "Taken", "average_sale": "Average sale",
    "unsettled": "Not settled", "mobile_money": "Mobile money",
    "medical_aid": "Medical aid", "items_dispensed": "Items dispensed",
    "drawers_counted": "Drawers counted", "drawer_variance": "Out by",
    "claims_raised": "Claims raised", "claims_settled": "Claims settled",
    "stock_at_cost": "Stock at cost", "short_dated": "Short dated",
    "gross_profit": "Gross profit", "pos": "Front shop",
    "pos_transactions": "Counter sales", "ibt_value": "Branch transfers",
    "scripts_per_day": "Scripts a day", "items_per_script": "Items a script",
    "gross_per_script": "Value a script", "days_worked": "Days worked",
    "share": "Share of scripts",
    "nappi_code": "Code", "id_number": "ID number",
    "date_of_birth": "Date of birth", "member_number": "Member number",
    "dependent_code": "Dependant code", "chronic_conditions": "Conditions",
    "caregiver_phone": "Caregiver telephone", "phone": "Telephone",
    "on_hand": "On hand", "cost_price": "Cost", "unit_price": "Price",
    "unit_cost": "Unit cost", "to_collect": "To collect",
    "scheme_pays": "Funder pays", "first_reply": "First reply",
    "assigned_to": "Held by", "balance_after": "Balance after",
    "quantity_remaining": "Remaining", "medical_aid": "Funder",
    # The till register. "Vat" is what the general rule makes of a tax
    # everybody writes in capitals, and "Change" alone reads as an edit
    # rather than as coins handed back.
    "vat": "VAT", "how_paid": "How paid", "lines": "Items",
    "tendered": "Handed over", "change": "Change given",
}

#: Keys whose values are money whatever they look like. Inferred types get
#: quantities right and cannot tell a price from a count, and a price printed
#: without its currency on a document sent to a funder is a figure that will
#: be read as whatever the reader assumes.
MONEY = {
    "cost_price", "unit_price", "unit_cost", "total", "owed", "scheme_pays",
    "claimed", "approved", "amount", "balance", "debit", "credit", "value",
    "cod_amount", "to_collect", "collected", "paid", "outstanding", "price",
    "cost", "retail", "nett", "gross", "levy", "surcharge", "vat",
    "expected", "counted_value", "balance_after", "opening", "closing",
    "takings", "banked", "difference", "deposit", "paid_so_far",
    "still_to_pay", "sales", "stock_value",
    # The till register: what was handed over and what went back.
    "subtotal", "tendered", "change",
}

#: Keys that are a count rather than a measurement of money.
COUNTS = {
    "on_hand", "remaining", "quantity", "quantity_remaining", "days",
    "lines", "rows", "scripts", "items", "repeats", "age", "count",
}

#: Identifiers and classifications, whatever they look like.
#:
#: A SCHEDULE IS NOT A QUANTITY. `schedule` holds 0, 2, 4 and 5, so inferring
#: from the values made it a number: right-aligned, totalled across the
#: catalogue, and eligible to be the figure the chart is drawn from - "total
#: schedule 164" over a column of medicines. The same applies to every
#: reference the pharmacy prints: a membership number is not arithmetic, and a
#: telephone number with a thousands separator in it is wrong.
TEXTUAL = {
    "schedule", "code", "nappi_code", "batch", "batch_number", "phone",
    "id_number", "member_number", "dependent_code", "sale", "sale_number",
    "claim", "claim_number", "waybill", "order", "order_number", "account",
    "account_code", "ticket", "case", "reference", "pack", "pack_size",
    "year", "invoice", "receipt", "shift", "till", "station",
}

#: Money that is a RATE rather than an amount, so adding it up says nothing.
#:
#: A total under a column of unit prices is the sum of sixty unrelated price
#: tags. It is a real number and it means nothing, and printed in bold under a
#: column on a document it will be read as the value of the catalogue - which
#: is a different figure entirely and far larger. An amount a patient owes
#: totals; a price per unit does not.
PER_UNIT = {
    "cost_price", "unit_price", "unit_cost", "price", "cost", "retail",
    "rate", "unit_rate", "selling_price", "list_price", "tariff",
}


def _kind(key: str, values: list) -> str:
    """What sort of thing a column holds: from its values, and then its name.

    THE NAME IS A GUESS AND THE VALUES ARE THE FACT, and this had the two the
    wrong way round. "Collected" is money at a cash-up and a timestamp on a
    dispensing, and because the name was asked first, the dispensing history
    exported as a PDF tried to add up a column of datetimes and the whole
    export failed with a 500 - an error a pharmacist can do nothing with, on
    the one file a scheme audit is answered from.

    So anything whose values are unambiguous is settled by them. A column of
    dates is a date column whatever it is called; there is no name that makes
    a datetime into an amount. The name is still asked where the values alone
    cannot tell - every integer looks like every other integer, and only the
    name knows that `paid` is money and `rating` is a count - and it is asked
    FIRST only for the names that look numeric and are not, like a phone or an
    account number.
    """
    bare = key.lower()
    if bare in TEXTUAL or bare.endswith(("_code", "_number", "_ref")):
        return "text"

    seen = [v for v in values if v not in (None, "")]
    if seen:
        if all(isinstance(v, (_dt.date, _dt.datetime)) for v in seen):
            return "date"
        # An ISO date arriving as a string, which is how most of these come
        # back from the API layer.
        if all(isinstance(v, str) and len(v) >= 10
               and v[4:5] == "-" and v[7:8] == "-" for v in seen):
            return "date"
        # Before the integer test below, because a bool IS an int in Python
        # and a column of them would otherwise total to a count of yeses.
        if all(isinstance(v, bool) for v in seen):
            return "text"
        if not all(isinstance(v, (int, float)) for v in seen):
            return "text"

    if bare in MONEY or bare in PER_UNIT or bare.endswith(
            ("_total", "_value", "_cost", "_price", "_amount")):
        return "money"
    if bare in COUNTS or bare.endswith(("_count", "_qty", "_days")):
        return "number"
    return "number" if seen else "text"


def columns_for(rows: list[dict]) -> list[Column]:
    """Real columns for a dataset that never declared any.

    A report declares its columns, so it knows which are money, which are
    counts and which add up. A dataset is a list of dictionaries, and the old
    renderer treated every one of them as text in an equal-width column - so
    money lost its currency and its alignment, dates printed as the database
    stores them, and nothing totalled. The names are the pharmacy's own, and
    they carry enough to work this out.
    """
    if not rows:
        return []
    columns: list[Column] = []
    for key in rows[0].keys():
        values = [row.get(key) for row in rows]
        kind = _kind(key, values)
        header = HEADERS.get(key, key.replace("_", " ").strip())
        header = header[:1].upper() + header[1:] if header else key
        columns.append(Column(
            key=key, header=header, kind=kind,
            align="right" if kind in ("money", "number") else "",
            # Money adds up and is worth adding up - unless it is a rate. A
            # count of units on hand across six hundred products is a number
            # with no meaning, and a date never totals at all.
            total=kind == "money" and key.lower() not in PER_UNIT
            and not key.lower().endswith("_price"),
        ))
    return columns


#: WHAT A SHEET OF PAPER CAN ACTUALLY CARRY.
#:
#: A dataset's column list is written for a SPREADSHEET, where width is free
#: and twenty-one columns cost nothing. A landscape A4 has about 770pt of
#: measure, and twenty-one columns at the 34pt floor take 714 of it - so the
#: branch scorecard's headers needed 869pt for their longest words alone and
#: `report_doc.measure_columns` declined to lift them, exactly as its comment
#: says it will: "a table with more columns than the paper has room for cannot
#: be rescued here, and pretending otherwise would only move the damage".
#:
#: It was right, and the damage showed anyway: twelve headers went out broken
#: mid-word, so the scorecard PDF was headed "Uncollect / ed", "Item / s
#: dispensed" and "Drawe / rs counted". A column a reader cannot name is a
#: column they cannot use.
#:
#: SO THE PDF CARRIES FEWER COLUMNS AND THE SPREADSHEET CARRIES ALL OF THEM.
#: That is the honest division: a PDF is read across, a spreadsheet is worked
#: in. Nothing is lost - the CSV and the XLSX are untouched - and the page
#: says in words that it is the shorter view and where the rest is.
#:
#: Only datasets that genuinely do not fit belong here. Trimming one that fits
#: is throwing away a column for nothing.
ON_PAPER: dict[str, tuple[str, ...]] = {
    "branch-scorecard": (
        # Which shop, what it took, and how the money arrived - the row
        # somebody reads across when deciding which branch to ask about.
        "branch", "sales", "taken", "average_sale", "unsettled",
        "cash", "card", "mobile_money", "medical_aid",
        "items_dispensed", "drawer_variance",
    ),
}

#: Said on the page itself, so nobody takes the short view for the whole view.
ON_PAPER_SAID = ("Printed short: {kept} of {all} columns, the ones a page can "
                 "hold without breaking their own headings. The spreadsheet "
                 "of this export carries every column.")


def as_report(dataset: str, rows: list[dict]) -> Report:
    """A dataset, shaped as the document renderer already understands."""
    title, purpose = CATALOGUE.get(
        dataset,
        (dataset.replace("-", " ").capitalize(),
         "Taken from the screen of the same name."))
    return Report(key=f"dataset:{dataset}", title=title, module="export",
                  purpose=purpose, params=[], columns=columns_for(rows))


def for_paper(dataset: str, rows: list[dict]) -> Report:
    """The dataset as the PDF actually renders it.

    SEPARATE FROM `as_report` ON PURPOSE, AND NOT AS A TIDINESS.

    `as_report` is the full thing, and it is right for the CSV and the XLSX
    where width is free. The PDF cannot have all of it (see `ON_PAPER`), and
    the first version of this trimmed the columns inside `document()` - which
    meant the guard that checks whether a header fits its column was still
    measuring the untrimmed report and still reporting twelve broken headers
    that the PDF no longer had. A check that measures something other than
    what ships is worse than no check: it reports a fault that is fixed and
    would miss one that is not.

    So there is one function that says what is on the paper, and both the
    renderer and the guard call it.
    """
    report = as_report(dataset, rows)
    keep = ON_PAPER.get(dataset)
    if not keep:
        return report
    # In the dataset's own order, not the order written in `ON_PAPER`: the
    # columns are read left to right, and a list that silently reorders them
    # is a second place the layout gets decided.
    wanted = set(keep)
    narrower = [c for c in report.columns if c.key in wanted]
    if not narrower or len(narrower) >= len(report.columns):
        return report
    return replace(
        report,
        columns=narrower,
        purpose=(report.purpose + " " + ON_PAPER_SAID.format(
            kept=len(narrower), all=len(report.columns))))


def period_words(since: str = "", until: str = "") -> str:
    """"1 to 7 Oct 2026", from two instants, or nothing if neither was given.

    WHY A FILE NAMED AFTER THE DAY IT WAS PRESSED IS NOT ENOUGH.

    A register narrowed to last month and exported on the 15th arrives called
    "as at 15 Nov", which is the one date that has nothing to do with what is
    inside it. Three of those in a folder are indistinguishable, and the
    person who pulled them is the one who has to open each.

    `until` is exclusive everywhere in this product, so the day shown is the
    one before it: a range that ends at midnight on the 8th is the 7th, and
    naming it the 8th would claim a day that is not in the file.
    """
    def read(text: str):
        try:
            return _dt.datetime.fromisoformat((text or "").replace("Z", "+00:00"))
        except ValueError:
            return None

    opened, closed = read(since), read(until)
    if closed:
        closed = closed - _dt.timedelta(days=1)
    if opened and closed:
        if (opened.year, opened.month) == (closed.year, closed.month):
            return f"{opened:%d} to {closed:%d %b %Y}"
        return f"{opened:%d %b} to {closed:%d %b %Y}"
    if opened:
        return f"from {opened:%d %b %Y}"
    if closed:
        return f"up to {closed:%d %b %Y}"
    return ""


def filename(dataset: str, extension: str, *, branch: str = "",
             period: str = "", generated: _dt.datetime | None = None) -> str:
    """What the downloaded file is called.

    "rx5000-money-owed-2026-11-13.xlsx" is a slug and a stamp. A person
    looking for the debtors' list they pulled last Friday is looking for
    "Money owed to the pharmacy - as at 07 Nov 2026 - Avondale.xlsx", and
    finds it without opening anything.

    `period` replaces that stamp where the export was for a stretch of days
    rather than for the state of things today - a register, a shift, a
    month - because then the days IN the file are what somebody is looking
    for and the day it was pressed is noise.
    """
    # local time on purpose: this prints at the foot of a page somebody
    # reads in Harare, so it says the time on their own clock.
    generated = generated or _dt.datetime.now()
    title = CATALOGUE.get(dataset, (dataset.replace("-", " ").capitalize(),
                                    ""))[0]
    parts = [title, period or f"as at {generated:%d %b %Y}"]
    if branch:
        parts.append(branch)
    stem = " - ".join(parts)
    for bad in '\\/:*?"<>|%;\r\n\t':
        stem = stem.replace(bad, " ")
    return f"{' '.join(stem.split())[:120].strip(' .')}.{extension}"


def _added(rows: list[dict], key: str) -> float:
    """A column's total, from the cells that are actually numbers.

    A BAD CELL MUST NOT COST SOMEBODY THE WHOLE FILE. `float()` over a column
    raised on the first value that was not a number and took the entire export
    down with it - and the person on the other end got "something went wrong
    at our end", which tells them nothing and leaves them without the document
    they came for. A column that was judged wrong should print a total that is
    a little short, not no document at all.

    `_kind` above is what stops the wrong column being totalled in the first
    place; this is what stops being wrong from being fatal.
    """
    out = 0.0
    for row in rows:
        value = row.get(key)
        if value is None or value == "" or isinstance(value, bool):
            continue
        try:
            out += float(value)
        except (TypeError, ValueError):
            continue
    return round(out, 2)

def document(dataset: str, rows: list[dict], *, symbol: str = "",
             branch: str = "") -> bytes:
    """The dataset as the same document the report catalogue produces.

    THE PDF ONLY. The CSV and the XLSX are built elsewhere and carry every
    column, which is why trimming here loses nothing - see `ON_PAPER`.
    """
    from . import report_doc

    report = for_paper(dataset, rows)
    totals = {c.key: _added(rows, c.key) for c in report.columns if c.total}
    return report_doc.build(report, {}, rows, totals,
                            symbol=symbol, branch=branch, kind="EXPORT",
                            kicker=f"{DOMAIN.get(dataset, 'Pharmacy')} export",
                            noun="export")
