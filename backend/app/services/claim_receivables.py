"""What the medical aids owe this pharmacy, and how long they have owed it.

WHY THIS IS NOT THE RECOVERY SCREEN AGAIN

`claim_recovery` answers the dispenser's question: who has paid, who has not,
what is worth chasing this morning. This answers the bookkeeper's: how much is
owed, how old it is, and what share of it has gone past the age where it
usually stops arriving.

They share their arithmetic and differ in what they are for, which is why the
figures must agree to the cent — a pharmacy whose claims screen and whose
books disagree about what a funder owes has two numbers and no answer.

WHY THE AGE IS THE REPORT

A total is nearly useless alone. A pharmacy owed 80,000 is in good health if
all of it is current and in trouble if half is past ninety days, and the same
number appears on the balance sheet either way. The buckets are the report;
the total is the footnote.

PER CURRENCY, NEVER SUMMED

A pharmacy here claims in USD and in ZWG. The two are banked and reconciled
separately and there is no rate at which adding them means anything, so every
figure belongs to one currency and a book is never folded into another.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..models import Claim, MedicalAid, Patient, RemittanceLine, Sale

#: How old, in days, and what to call it. The last bucket has no upper bound
#: and carries the weight: money past ninety days is money that needs a
#: telephone call today rather than a reminder next month.
BUCKETS = [(0, 30, "Under 30 days"),
           (31, 60, "31 to 60 days"),
           (61, 90, "61 to 90 days"),
           (91, 10_000, "Over 90 days")]

#: Past this, a claim is old enough that somebody has to do something about it
#: rather than wait. Named so the screen and the service cannot disagree.
STALE_FROM = 91


def _bucket(age: int) -> str:
    for low, high, name in BUCKETS:
        if low <= age <= high:
            return name
    return BUCKETS[-1][2]


def receivables(db: Session, *, days: int = 365,
                as_at: date | None = None) -> dict:
    """Every funder's outstanding claims, by age, per currency."""
    today = as_at or date.today()
    since = today - timedelta(days=max(1, days))

    paid_by_claim = dict(
        db.query(RemittanceLine.claim_id,
                 func.coalesce(func.sum(RemittanceLine.amount_paid), 0.0))
        .filter(RemittanceLine.claim_id.isnot(None))
        .group_by(RemittanceLine.claim_id).all())

    # A REFUSED CLAIM IS NOT A RECEIVABLE, and the difference has to be said.
    #
    # The recovery screen excludes only reversed claims, because its question
    # is "what have we claimed and what came back". This is the books, and a
    # claim the funder has refused is money the pharmacy is not owed — it is
    # owed by the patient, or by nobody. So the two screens legitimately show
    # different totals.
    #
    # Two screens showing different totals for one thing is how a pharmacy
    # ends up with two numbers and no answer, so the refused figure is carried
    # here and stated, and an accountant reconciling the two can see the whole
    # of the difference in one line rather than hunting it.
    rows = (db.query(Claim, Sale, MedicalAid)
            .join(Sale, Claim.sale_id == Sale.id)
            .join(MedicalAid, Claim.medical_aid_id == MedicalAid.id)
            .filter(Claim.created_at >= datetime.combine(since,
                                                         datetime.min.time()))
            .filter(~Claim.status.in_(("reversed",)))
            .all())
    refused: dict[str, float] = {}

    # AND A CLAIM NO FUNDER HAS SEEN IS NOT A RECEIVABLE EITHER.
    #
    # This counted every claim that had not been reversed, which includes the
    # ones worked out in this software and shown to nobody. A scheme with no
    # fund behind it produces a claim with an amount on it, a scheme name
    # against it and an age - and a funder who has never heard of it. Those
    # were sitting in the ledger as debt, and a pharmacy chasing them is
    # telephoning somebody about a claim they were never sent.
    #
    # Two tests, and both have to hold. The scheme reaches no funder today,
    # asked with `claim_switch.readiness` so this cannot disagree with the
    # counter - and the claim carries no gateway transaction, so a claim that
    # DID go somewhere before a setting was changed is still counted as the
    # debt it is. Decided once per scheme, not once per claim.
    #
    # It is carried and stated rather than dropped, for the same reason as
    # `refused` above: a figure that vanishes from one screen and not another
    # is how a pharmacy ends up with two numbers and no answer.
    from . import claim_switch

    unreachable = {
        scheme.id for scheme in db.query(MedicalAid).all()
        if not claim_switch.readiness(db, scheme).usable}
    unsent: dict[str, float] = {}

    # currency -> scheme_id -> the figures
    books: dict[str, dict[int, dict]] = {}
    for claim, sale, scheme in rows:
        claimed = round(float(claim.amount_claimed or 0), 2)
        paid = round(float(paid_by_claim.get(claim.id, 0.0)), 2)
        outstanding = round(claimed - paid, 2)

        # THE CLAIM'S OWN CURRENCY, falling back to the sale's for claims
        # raised before it carried one.
        currency = ((claim.currency_code or "").strip().upper()
                    or (sale.currency_code or "").strip().upper()
                    or "USD")
        raised = claim.created_at.date() if claim.created_at else today
        age = max(0, (today - raised).days)

        if (claim.status or "").lower() == "rejected":
            refused[currency] = round(refused.get(currency, 0.0) + claimed, 2)
            continue

        if (scheme.id in unreachable
                and not (claim.capture_transaction_id or "").strip()):
            unsent[currency] = round(unsent.get(currency, 0.0)
                                     + max(0.0, outstanding), 2)
            continue

        book = books.setdefault(currency, {})
        entry = book.setdefault(scheme.id, {
            "scheme_id": scheme.id, "scheme": scheme.name,
            "scripts": 0, "submitted": 0.0, "paid": 0.0, "outstanding": 0.0,
            "buckets": {name: 0.0 for _, _, name in BUCKETS},
            "oldest_days": 0})

        # SUBMITTED MEANS SUBMITTED. Counting only the claims still owed made
        # `paid` read zero on a book where everything settled — a receivables
        # report saying the funder has paid nothing is the one sentence it must
        # never say wrongly. Every claim counts towards submitted and paid;
        # only what is still owed is aged.
        entry["scripts"] += 1
        entry["submitted"] = round(entry["submitted"] + claimed, 2)
        entry["paid"] = round(entry["paid"] + paid, 2)
        if outstanding <= 0.004:
            continue
        entry["outstanding"] = round(entry["outstanding"] + outstanding, 2)
        entry["buckets"][_bucket(age)] = round(
            entry["buckets"][_bucket(age)] + outstanding, 2)
        entry["oldest_days"] = max(entry["oldest_days"], age)

    out = []
    for currency, schemes in sorted(books.items()):
        # Most owed first; a funder that has settled everything sits at the
        # bottom rather than vanishing, because "they are square with us" is
        # an answer somebody came for too.
        ranked = sorted(schemes.values(),
                        key=lambda s: (-s["outstanding"], -s["submitted"]))
        totals = {name: round(sum(s["buckets"][name] for s in ranked), 2)
                  for _, _, name in BUCKETS}
        owed = round(sum(s["outstanding"] for s in ranked), 2)
        stale = round(sum(s["buckets"][BUCKETS[-1][2]] for s in ranked), 2)
        out.append({
            "currency": currency,
            "schemes": ranked,
            "submitted": round(sum(s["submitted"] for s in ranked), 2),
            "paid": round(sum(s["paid"] for s in ranked), 2),
            "outstanding": owed,
            "buckets": totals,
            "past_90": stale,
            # THE SHARE THAT IS OLD, which is the health of the book. The same
            # total is a different business depending on this number.
            "past_90_percent": round((stale / owed) * 100, 1) if owed else 0.0,
            # What the recovery screen counts and this does not, so the two
            # can be reconciled in one line instead of hunted.
            "refused": refused.get(currency, 0.0),
            # And what was never put to anybody, which is not owed by a funder
            # and is not owed by the patient either - it is a claim waiting
            # for a setting to be corrected. See the note above the query.
            "never_sent": unsent.get(currency, 0.0),
            "says": _says(currency, owed, stale, len(ranked),
                          refused.get(currency, 0.0),
                          unsent.get(currency, 0.0)),
        })

    out.sort(key=lambda b: -b["outstanding"])
    return {"as_at": today.isoformat(), "days": days,
            "books": out,
            "bucket_names": [name for _, _, name in BUCKETS]}


def _says(currency: str, owed: float, stale: float, schemes: int,
          refused: float = 0.0, never_sent: float = 0.0) -> str:
    """The book in one sentence, for somebody who reads nothing else."""
    held = (f" {currency} {never_sent:,.2f} more was worked out here for "
            f"schemes that reach no funder, so it is not in this book: no "
            f"funder has been asked for it yet." if never_sent else "")
    if not owed:
        return f"Nothing is outstanding in {currency}.{held}"
    share = (stale / owed) * 100 if owed else 0
    note = (f" A further {currency} {refused:,.2f} was refused outright and "
            f"is not owed by anybody here, which is why the recovery screen "
            f"shows a larger figure." if refused else "") + held
    if not stale:
        return (f"{schemes} funder{'' if schemes == 1 else 's'} owe "
                f"{currency} {owed:,.2f}, and none of it is past ninety "
                f"days.{note}")
    return (f"{schemes} funder{'' if schemes == 1 else 's'} owe {currency} "
            f"{owed:,.2f}. {currency} {stale:,.2f} of that — {share:.0f}% — is "
            f"past ninety days, which is the part that needs a telephone call "
            f"rather than another reminder.{note}")


#: What a claim can be, for filtering. The vocabulary is closed so a screen and
#: the server cannot disagree about what "unpaid" means.
STATUSES = {
    "outstanding": "Still owed, in whole or in part",
    "part_paid": "Something came back, not all of it",
    "unpaid": "Nothing has come back at all",
    "settled": "Paid in full",
    "refused": "The funder said no",
}


def for_scheme(db: Session, scheme_id: int, *, days: int = 365,
               currency: str = "", status: str = "",
               sort: str = "oldest", as_at: date | None = None,
               page: int = 1, per_page: int = 50) -> dict | None:
    """One funder's claims, one row each, filtered and sorted as asked.

    THE PAGE BEHIND THE FIGURE. The receivables screen says CIMAS owes 1,235.80
    across a hundred and thirty scripts; this is those scripts. Without it the
    figure is something to believe rather than something to check, and a
    pharmacist ringing a funder needs the script numbers, not the total.
    """
    scheme = db.get(MedicalAid, scheme_id)
    if scheme is None:
        return None

    today = as_at or date.today()
    since = today - timedelta(days=max(1, days))

    paid_by_claim = dict(
        db.query(RemittanceLine.claim_id,
                 func.coalesce(func.sum(RemittanceLine.amount_paid), 0.0))
        .filter(RemittanceLine.claim_id.isnot(None))
        .group_by(RemittanceLine.claim_id).all())

    rows = (db.query(Claim, Sale, Patient)
            .join(Sale, Claim.sale_id == Sale.id)
            .outerjoin(Patient, Claim.patient_id == Patient.id)
            .filter(Claim.medical_aid_id == scheme_id)
            .filter(Claim.created_at >= datetime.combine(since,
                                                         datetime.min.time()))
            .filter(~Claim.status.in_(("reversed",)))
            .all())

    out = []
    seen_currencies: set[str] = set()
    for claim, sale, patient in rows:
        claimed = round(float(claim.amount_claimed or 0), 2)
        got = round(float(paid_by_claim.get(claim.id, 0.0)), 2)
        owed = round(claimed - got, 2)
        money = ((claim.currency_code or "").strip().upper()
                 or (sale.currency_code or "").strip().upper() or "USD")
        seen_currencies.add(money)

        refused = (claim.status or "").lower() == "rejected"
        if refused:
            standing = "refused"
        elif owed <= 0.004:
            standing = "settled"
        elif got > 0.004:
            standing = "part_paid"
        else:
            standing = "unpaid"

        raised = claim.created_at.date() if claim.created_at else today
        out.append({
            "claim_id": claim.id,
            "claim_number": claim.claim_number,
            "script": sale.sale_number or f"#{sale.id}",
            "patient": (f"{patient.first_name} {patient.last_name}".strip()
                        if patient is not None else "not on file"),
            "patient_id": patient.id if patient is not None else None,
            "member": ((patient.medical_aid_number or "").strip()
                       if patient is not None else ""),
            "raised_on": raised.isoformat(),
            "age_days": max(0, (today - raised).days),
            "bucket": _bucket(max(0, (today - raised).days)),
            "currency": money,
            "claimed": claimed,
            "paid": got,
            "outstanding": max(0.0, owed) if not refused else 0.0,
            "standing": standing,
            "says": STATUSES[standing],
            "queried_at": (claim.queried_at.date().isoformat()
                           if claim.queried_at else None),
        })

    if currency:
        out = [r for r in out if r["currency"] == currency.upper()]
    if status == "outstanding":
        out = [r for r in out if r["standing"] in ("unpaid", "part_paid")]
    elif status:
        out = [r for r in out if r["standing"] == status]

    # ONE SORT, NAMED, SO THE SCREEN AND THE EXPORT AGREE. A spreadsheet in a
    # different order from the screen it was taken off is a spreadsheet
    # somebody re-sorts by hand and then doubts.
    orders = {
        "oldest": lambda r: (-r["age_days"], -r["outstanding"]),
        "newest": lambda r: (r["age_days"], -r["outstanding"]),
        "biggest": lambda r: (-r["outstanding"], -r["age_days"]),
        "smallest": lambda r: (r["outstanding"], -r["age_days"]),
        "patient": lambda r: (r["patient"].lower(), -r["outstanding"]),
        "script": lambda r: (r["script"], -r["outstanding"]),
    }
    out.sort(key=orders.get(sort, orders["oldest"]))

    total = len(out)
    per_page = max(1, min(per_page, 250))
    pages = max(1, -(-total // per_page))
    current = min(max(1, page), pages)
    start = (current - 1) * per_page
    shown = out[start:start + per_page]

    # The totals are over everything the filters left, not over the page: a
    # page of fifty out of three hundred whose total describes the fifty is a
    # figure somebody quotes to a funder and cannot defend.
    def summed(field, where=None):
        return round(sum(r[field] for r in out
                         if where is None or where(r)), 2)

    return {
        "scheme_id": scheme.id,
        "scheme": scheme.name,
        "as_at": today.isoformat(),
        "days": days,
        "currency": currency.upper(),
        "currencies": sorted(seen_currencies),
        "status": status,
        "statuses": [{"key": k, "says": v} for k, v in STATUSES.items()],
        "sort": sort if sort in orders else "oldest",
        "sorts": list(orders),
        "page": current, "pages": pages, "per_page": per_page,
        "total": total,
        "claimed": summed("claimed"),
        "paid": summed("paid"),
        "outstanding": summed("outstanding"),
        "oldest_days": max((r["age_days"] for r in out
                            if r["outstanding"] > 0), default=0),
        "claims": shown,
    }


#: What the sheet carries, in the order a claims clerk reads them.
SHEET_COLUMNS = [
    ("Script", "script"), ("Claim", "claim_number"),
    ("Patient", "patient"), ("Member", "member"),
    ("Raised", "raised_on"), ("Age in days", "age_days"),
    ("Age band", "bucket"), ("Currency", "currency"),
    ("Claimed", "claimed"), ("Paid", "paid"), ("Outstanding", "outstanding"),
    ("Standing", "says"), ("Last queried", "queried_at"),
]


def workbook(answer: dict) -> bytes:
    """The rows on screen, as a spreadsheet, saying what was filtered.

    WHAT WAS IN FORCE, WRITTEN AT THE TOP. A sheet that does not say which
    window, which currency and which standing produced it is a sheet somebody
    finds in a folder three months later and cannot trust, so it gets rebuilt.
    Four lines of header are cheaper than that.
    """
    from io import BytesIO

    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    book = Workbook()
    sheet = book.active
    sheet.title = "Owed"

    bold = Font(bold=True)
    head_font = Font(bold=True, color="FFFFFF")
    head_fill = PatternFill("solid", fgColor="2B2A4C")

    sheet["A1"] = f"{answer['scheme']}: what is owed"
    sheet["A1"].font = Font(bold=True, size=14)
    sheet["A2"] = (f"As at {answer['as_at']}, claims raised in the last "
                   f"{answer['days']} days")
    sheet["A3"] = ("Showing: "
                   + (f"{answer['currency']} only" if answer["currency"]
                      else "every currency")
                   + ", "
                   + (STATUSES.get(answer["status"], answer["status"])
                      if answer["status"] else "every standing")
                   + f", {answer['total']} claim"
                   + ("" if answer["total"] == 1 else "s"))
    sheet["A4"] = (f"Claimed {answer['claimed']:,.2f}   "
                   f"Paid {answer['paid']:,.2f}   "
                   f"Outstanding {answer['outstanding']:,.2f}")
    sheet["A4"].font = bold

    at = 6
    for i, (label, _) in enumerate(SHEET_COLUMNS, start=1):
        cell = sheet.cell(row=at, column=i, value=label)
        cell.font, cell.fill = head_font, head_fill
        cell.alignment = Alignment(horizontal="center")
    at += 1

    for row in answer["claims"]:
        for i, (_, key) in enumerate(SHEET_COLUMNS, start=1):
            value = row.get(key)
            # NOT A DASH. A blank cell is a cell somebody has to ask about;
            # the words say which of "none" and "not recorded" it is.
            if value is None and key == "queried_at":
                value = "never asked about"
            elif value is None or value == "":
                value = "not recorded"
            sheet.cell(row=at, column=i, value=value)
        at += 1

    # A total row, because a sheet of figures without one gets summed by hand.
    sheet.cell(row=at, column=8, value="All of the above").font = bold
    for i, key in ((9, "claimed"), (10, "paid"), (11, "outstanding")):
        sheet.cell(row=at, column=i, value=answer[key]).font = bold

    widths = [16, 14, 24, 16, 12, 12, 16, 10, 12, 12, 13, 28, 14]
    for i, width in enumerate(widths, start=1):
        sheet.column_dimensions[sheet.cell(row=6, column=i)
                                .column_letter].width = width
    sheet.freeze_panes = sheet.cell(row=7, column=1)

    out = BytesIO()
    book.save(out)
    return out.getvalue()
