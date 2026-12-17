from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from .. import auth
from ..auth import get_current_user
from ..config import settings
from ..database import get_db
from ..models import (
    Claim, Dispensing, Message, Patient, PrescriptionItem, Product, Sale, SaleItem, StockBatch,
    User,
)

router = APIRouter(prefix="/api/reports", tags=["reports"], dependencies=[Depends(get_current_user)])


def _range(date_from: str, date_to: str) -> tuple[datetime, datetime]:
    try:
        start = datetime.fromisoformat(date_from) if date_from else datetime.utcnow() - timedelta(days=30)
        end = datetime.fromisoformat(date_to + "T23:59:59") if date_to else datetime.utcnow()
    except ValueError:
        raise HTTPException(status_code=400, detail="Dates must be YYYY-MM-DD")
    return start, end


@router.get("/command-centre")
def command_centre(days: int = 14, db: Session = Depends(get_db),
                   _: User = Depends(auth.requires("reports.money"))):
    """Everything the owner's first screen of the morning needs, in one call.

    Not a set of counts. Every figure is money or leads to money, is compared
    with the same period before it so it can be read as good or bad, and is
    attached to the screen that can act on it.

    AND IT IS THE OWNER'S, WHICH WAS NEVER CHECKED.

    This router is declared `dependencies=[Depends(get_current_user)]` and
    nothing more, and this endpoint added nothing of its own, so being signed
    in was the whole test. A cashier could call it and be handed the business:
    takings, margin, cost and profit, every branch of it, in one response.
    Reported from the counter as "pharmacists and cashiers should not be able
    to see the Command Centre page" - and the sidebar was the smaller half of
    it, because a link can be ignored and an endpoint cannot.

    `reports.money` is already exactly this capability and already narrow:
    admin, manager and accountant, deliberately NOT pharmacist - the matrix
    grants a pharmacist `reports.read` instead, for the reports and what the
    shop spent, and says in writing that the books stay where they were.
    `session.tsx` already used `reports.money` as its stand-in for this screen
    when deciding where somebody lands. Every piece of the answer was here
    except the check.

    Guarded by `the-command-centre-is-for-whoever-runs-the-shop`, which signs
    each role in and asks the server rather than reading this line.
    """
    from ..services import command_centre as cc
    data = cc.overview(db, days=max(7, min(days, 90)))
    data["actions"] = cc.actions(data)
    return data


# GET /dashboard was here — four counts and a week of sales totals.
# /command-centre replaced it: the same figures with what they are worth,
# what they should be read against, and what to do about them. Two
# dashboards answering the same question differently is how a pharmacy
# comes to trust neither.


@router.get("/daily-totals")
def daily_totals(date_from: str = "", date_to: str = "", db: Session = Depends(get_db)):
    start, end = _range(date_from, date_to)
    rows = (
        db.query(
            func.date(Sale.created_at).label("day"),
            Sale.payment_method,
            func.count(Sale.id),
            func.coalesce(func.sum(Sale.total), 0.0),
            func.coalesce(func.sum(Sale.vat_amount), 0.0),
        )
        .filter(Sale.status == "paid", Sale.created_at >= start, Sale.created_at <= end)
        .group_by(func.date(Sale.created_at), Sale.payment_method)
        .order_by(func.date(Sale.created_at).desc())
        .all()
    )
    days: dict[str, dict] = {}
    for day, method, count, total, vat in rows:
        entry = days.setdefault(day, {"day": day, "transactions": 0, "total": 0.0, "vat": 0.0, "by_method": {}})
        entry["transactions"] += count
        entry["total"] = round(entry["total"] + total, 2)
        entry["vat"] = round(entry["vat"] + vat, 2)
        entry["by_method"][method] = round(entry["by_method"].get(method, 0.0) + total, 2)
    return list(days.values())


@router.get("/vat")
def vat_report(date_from: str = "", date_to: str = "", db: Session = Depends(get_db)):
    start, end = _range(date_from, date_to)
    totals = db.query(
        func.coalesce(func.sum(Sale.subtotal), 0.0),
        func.coalesce(func.sum(Sale.vat_amount), 0.0),
        func.coalesce(func.sum(Sale.total), 0.0),
        func.count(Sale.id),
    ).filter(Sale.status == "paid", Sale.created_at >= start, Sale.created_at <= end).one()
    return {
        "date_from": start.date().isoformat(),
        "date_to": end.date().isoformat(),
        "sales_ex_vat": round(totals[0], 2),
        "vat_collected": round(totals[1], 2),
        "sales_inc_vat": round(totals[2], 2),
        "transactions": totals[3],
        "vat_rate": settings.VAT_RATE,
    }


@router.get("/patient/{patient_id}/tax")
def patient_tax_report(patient_id: int, year: int | None = None, db: Session = Depends(get_db)):
    """Medical expense statement for a patient (SARS-style tax certificate data)."""
    patient = db.get(Patient, patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    year = year or date.today().year
    # The tax year window comes from the jurisdiction pack — South Africa runs
    # 1 March to end February, Zimbabwe runs the calendar year.
    j = settings.jurisdiction
    start = datetime(year, j.tax_year_start_month, j.tax_year_start_day)
    if (j.tax_year_start_month, j.tax_year_start_day) == (1, 1):
        end = datetime(year, 12, 31, 23, 59, 59)
    else:
        end = datetime(year + 1, j.tax_year_start_month, j.tax_year_start_day) - timedelta(seconds=1)

    sales = (
        db.query(Sale)
        .filter(Sale.patient_id == patient_id, Sale.status == "paid",
                Sale.created_at >= start, Sale.created_at <= end)
        .order_by(Sale.created_at)
        .all()
    )
    claims = {c.sale_id: c for c in db.query(Claim).filter(
        Claim.patient_id == patient_id, Claim.created_at >= start, Claim.created_at <= end
    ).all()}

    lines = []
    total_spent = total_claimed = total_out_of_pocket = 0.0
    for sale in sales:
        claim = claims.get(sale.id)
        approved = claim.amount_approved if claim and claim.status in ("approved", "partial") else 0.0
        out_of_pocket = round(sale.total - approved, 2)
        total_spent += sale.total
        total_claimed += approved
        total_out_of_pocket += out_of_pocket
        lines.append({
            "date": sale.created_at.date().isoformat(),
            "invoice": sale.sale_number,
            "total": sale.total,
            "medical_aid_paid": round(approved, 2),
            "out_of_pocket": out_of_pocket,
            "items": [i.description for i in sale.items],
        })
    return {
        "patient": f"{patient.first_name} {patient.last_name}",
        "id_number": patient.id_number,
        "medical_aid": patient.medical_aid.name if patient.medical_aid else None,
        "medical_aid_number": patient.medical_aid_number,
        "tax_year": f"{start.date()} to {end.date()}",
        "total_spent": round(total_spent, 2),
        "total_medical_aid_paid": round(total_claimed, 2),
        "total_out_of_pocket": round(total_out_of_pocket, 2),
        "lines": lines,
    }


@router.get("/patient/{patient_id}/history")
def patient_history(patient_id: int, db: Session = Depends(get_db)):
    patient = db.get(Patient, patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    # Joined for filtering AND loaded for reading.
    #
    # The joins below narrow to one patient; they do not populate anything. So
    # every one of the two hundred rows then went back to the database four
    # times over — for its line, that line's product, the script it belongs to
    # and who handed it over. Eight hundred round trips to draw one table. On
    # SQLite that is invisible; on the hosted database it is over a minute, and
    # a patient's history is opened at the counter with somebody waiting.
    dispensings = (
        db.query(Dispensing)
        .join(Dispensing.prescription_item)
        .join(PrescriptionItem.prescription)
        .filter_by(patient_id=patient_id)
        .options(
            joinedload(Dispensing.prescription_item)
            .joinedload(PrescriptionItem.product),
            joinedload(Dispensing.prescription_item)
            .joinedload(PrescriptionItem.prescription),
            joinedload(Dispensing.dispensed_by),
        )
        .order_by(Dispensing.dispensed_at.desc())
        .limit(200)
        .all()
    )

    # HOW EACH HANDOVER WAS PAID FOR, IN THREE QUERIES RATHER THAN SIX HUNDRED.
    #
    # The table said what left the shelf and nothing about the money, so the
    # one question a counter asks about a patient's history - what did they
    # pay, and did the aid cover it - was answered by opening each dispensing
    # in turn. Gathered here for the whole page at once, for the same reason
    # the joins above exist: on the hosted database a query per row is over a
    # minute with somebody waiting.
    from ..models import Claim, ScriptDocument
    from ..services import claims_engine

    line_ids = [d.prescription_item_id for d in dispensings if d.prescription_item_id]
    script_ids = {d.prescription_item.prescription_id for d in dispensings
                  if d.prescription_item is not None}

    #: What the till charged for each script line, and which sale it was on.
    money: dict[int, dict] = {}
    if line_ids:
        for si in (db.query(SaleItem)
                   .filter(SaleItem.prescription_item_id.in_(line_ids)).all()):
            money[si.prescription_item_id] = {
                "line_total": round(float(si.line_total or 0.0), 2),
                "sale_id": si.sale_id,
                "no_claim": bool(getattr(
                    getattr(si, "prescription_item", None), "no_claim", False)),
            }

    #: The claim raised against each of those sales, where one was.
    sale_ids = {m["sale_id"] for m in money.values() if m.get("sale_id")}
    claims: dict[int, Claim] = {}
    if sale_ids:
        for c in db.query(Claim).filter(Claim.sale_id.in_(sale_ids)).all():
            claims[c.sale_id] = c

    #: How much paper is on each script. A count, not the files: this is a
    #: list and the question it answers is "is there any", which is what the
    #: button needs to say before it is pressed.
    paper: dict[int, int] = {}
    if script_ids:
        for row in (db.query(ScriptDocument.prescription_id,
                             func.count(ScriptDocument.id))
                    .filter(ScriptDocument.prescription_id.in_(script_ids))
                    .group_by(ScriptDocument.prescription_id).all()):
            paper[row[0]] = int(row[1] or 0)

    def how_it_was_paid(d) -> dict:
        """What this handover cost and who carried it.

        FOUR STATES AND THEY ARE NOT DEGREES OF ONE THING. Cash is a line no
        funder was asked about. Covered, short and refused are three answers
        to a question that WAS asked, and a line that is short is not a
        lesser version of a line that is covered - it is the one the counter
        has to collect on. Where there is no sale behind the dispensing at
        all the state is empty rather than guessed: see
        `never-a-dash-for-missing-data`, which is about saying so in words.
        """
        mine = money.get(d.prescription_item_id) or {}
        claim = claims.get(mine.get("sale_id")) if mine.get("sale_id") else None
        out = {
            "line_total": mine.get("line_total"),
            "sale_id": mine.get("sale_id"),
            "claim_id": claim.id if claim else None,
            "claim_number": (claim.claim_number or "") if claim else "",
            "claim_status": (claim.status or "") if claim else "",
            # THE SHORTFALL IS THE SALE'S, NOT THE LINE'S, and it is named
            # that way. A funder answers a claim as a whole here far more
            # often than line by line, so splitting it per medicine would be
            # inventing a figure. The row says what it knows.
            "sale_patient_pays": (round(float(claim.patient_liable or 0.0), 2)
                                  if claim else None),
            "currency": (claim.currency_code or "") if claim else "",
        }
        flags = claims_engine._line_flags(d.prescription_item)
        if claim is None or flags.get("no_claim"):
            out["paid_by"] = "cash"
        elif (claim.status or "").lower() == "rejected":
            out["paid_by"] = "refused"
        elif float(claim.patient_liable or 0.0) > 0.005:
            out["paid_by"] = "short"
        else:
            out["paid_by"] = "covered"
        if not mine:
            # Dispensed with no sale line behind it - a to-follow handed over
            # later, or a bag withdrawn. Saying "cash" here would be a claim
            # about money nobody took.
            out["paid_by"] = ""
        return out

    return [
        {
            # The dispensing's own id, which is what the row IS.
            #
            # The comment below was written about the product, the script and
            # the dispenser, and it missed the one record the row is actually
            # about: the handover itself, which now has a page. Every name on
            # the row opened something and the row itself opened nothing.
            "id": d.id,
            "date": d.dispensed_at.isoformat(),
            "collected_at": d.collected_at.isoformat() if d.collected_at else None,
            # Every name here is a record somebody will want to open. The ids
            # were all in hand and none of them were sent, so a pharmacist
            # asking "which script was this?" had to go and search for it by
            # number on another screen.
            "product": d.prescription_item.product.name,
            "product_id": d.prescription_item.product_id,
            "strength": d.prescription_item.product.strength,
            "quantity": d.quantity,
            "dosage": d.prescription_item.dosage_instructions,
            "is_repeat": d.is_repeat,
            "rx_number": d.prescription_item.prescription.rx_number,
            "prescription_id": d.prescription_item.prescription_id,
            "dispensed_by": d.dispensed_by.full_name if d.dispensed_by else "",
            "dispensed_by_id": d.dispensed_by_id,
            # How much paper is already on the script this came off.
            "documents": paper.get(d.prescription_item.prescription_id, 0),
            **how_it_was_paid(d),
        }
        for d in dispensings
    ]


@router.get("/stock-valuation")
def stock_valuation(db: Session = Depends(get_db)):
    products = db.query(Product).filter(Product.active).all()
    lines = [
        {
            "product": p.name,
            "on_hand": p.quantity_on_hand,
            "cost_price": p.cost_price,
            # cost_price and unit_price are per PACK; quantity_on_hand counts
            # UNITS. Multiplying them reported this pharmacy's shelf at
            # 629,121,282,766.43 retail. See services/valuation.
            "value_at_cost": valuation.at_cost(p),
            "value_at_retail": valuation.at_retail(p),
        }
        for p in products if p.quantity_on_hand > 0
    ]
    return {
        "total_at_cost": round(sum(l["value_at_cost"] for l in lines), 2),
        "total_at_retail": round(sum(l["value_at_retail"] for l in lines), 2),
        "lines": sorted(lines, key=lambda l: -l["value_at_cost"]),
    }


# ---------------------------------------------------------- report engine
#
# Three endpoints serve the whole catalogue, however large it grows. Adding a
# report means declaring it, never touching this file, which is the difference
# between a catalogue that can reach a hundred reports and one that cannot.
from fastapi import Query, Request, Response  # noqa: E402
from ..services import reports as report_engine  # noqa: E402
from ..services import valuation  # noqa: E402


@router.get("/catalogue")
def report_catalogue():
    """Every report the system can run, for the reports index."""
    return {"reports": report_engine.catalogue()}


@router.get("/run/{key}")
def run_report(
    key: str,
    request: Request,
    page: int = 1, per_page: int = 100,
    sort: str = "", desc: bool = False,
    db: Session = Depends(get_db),
):
    """Run a report. Report-specific parameters arrive as ordinary query
    parameters and are validated by the report's own declaration."""
    given = {
        k: v for k, v in request.query_params.items()
        if k not in ("page", "per_page", "sort", "desc", "compare")
    }
    try:
        answer = report_engine.run(db, key, given, page=page,
                                   per_page=per_page, sort=sort, desc=desc)
        # ASKED FOR RATHER THAN ASSUMED, BECAUSE IT IS TWO MORE RUNS OF THE
        # SAME QUERY. The screen asks once the rows are on it, so the table
        # arrives at the speed it always did and the comparison fills in
        # behind it rather than holding it up. `compare` returns nothing
        # where there is nothing honest to say.
        if request.query_params.get("compare") in ("1", "true", "yes"):
            try:
                answer["comparison"] = report_engine.compare(
                    db, key, given, answer.get("totals"))
            except Exception:  # context must never cost somebody the report
                answer["comparison"] = None
        return answer
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'")) from exc
    except ValueError as exc:
        # A bad parameter is the user's mistake and is worth saying plainly,
        # rather than arriving as a 500 with no sentence in it.
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/export/{key}")
def export_report(
    key: str,
    request: Request,
    format: str = Query("xlsx", pattern="^(xlsx|csv|pdf)$"),
    sort: str = "", desc: bool = False,
    db: Session = Depends(get_db),
):
    """The same query the screen ran, as a file.

    Deliberately not a second implementation. An export that re-derives its own
    rows is an export that can disagree with what the person exporting it was
    looking at, and they are the last people who would notice.
    """
    given = {
        k: v for k, v in request.query_params.items()
        if k not in ("format", "sort", "desc")
    }
    try:
        report = report_engine.REGISTRY[key]
    except KeyError:
        raise HTTPException(status_code=404, detail=f"There is no report called '{key}'.")

    # WHAT A FILE IS CALLED IS PART OF WHAT IT SAYS. See
    # `report_doc.filename`: the title, the period it covers and the branch it
    # is about, rather than the title and the day somebody pressed the button.
    try:
        resolved = report_engine.resolve_params(report, given)
    except Exception:          # a name must never be the thing that fails
        resolved = dict(given)
    try:
        from ..services import branches as _branches
        where = _branches.default_branch(db).name or ""
    except Exception:
        where = ""

    def named(extension: str) -> dict:
        from ..services import report_doc
        return {"Content-Disposition": "attachment; filename=" + chr(34)
                + report_doc.filename(report, resolved, extension,
                                      branch=where) + chr(34)}
    try:
        if format == "csv":
            body = report_engine.to_csv(db, key, given, sort=sort, desc=desc)
            return Response(
                content=body, media_type="text/csv; charset=utf-8",
                headers=named("csv"),
            )
        if format == "pdf":
            # The one of the three that is a DOCUMENT rather than data: it
            # carries the pharmacy's letterhead, it is set in Manrope like
            # everything else this product prints, and it looks the same on
            # whatever machine it is opened on. That is what gets attached to
            # an email for a funder or handed to an inspector.
            body = report_engine.to_pdf(db, key, given, sort=sort, desc=desc)
            return Response(
                content=body, media_type="application/pdf",
                headers=named("pdf"),
            )
        body = report_engine.to_xlsx(db, key, given, sort=sort, desc=desc)
        return Response(
            content=body,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers=named("xlsx"),
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# ------------------------------------------------- the dispensary's own month
#
# NOT A REPORT IN THE CATALOGUE ABOVE, and the reason is in
# `services/dispensary_performance`: the catalogue serves one table per
# question, and this screen is a day graded against a target, a month drawn as
# charts, three months beside it and a written reading of the lot. Seven
# catalogue entries would be seven things nobody can see at once, which is the
# thing the pharmacy's own spreadsheet exists to avoid.


@router.get("/dispensary-performance")
def dispensary_performance(
    month: str = "", branch_id: int = 0, history: int = 3,
    db: Session = Depends(get_db),
):
    """Every panel on the dispensary performance screen, in one answer."""
    from ..services import dispensary_performance as perf

    if month:
        try:
            datetime.strptime(month, "%Y-%m")
        except ValueError:
            raise HTTPException(
                status_code=422,
                detail="A month is written as YYYY-MM, for example 2026-11.")
    try:
        return perf.performance(db, month=month or None,
                                branch_id=branch_id or None,
                                history=max(0, min(history, 12)))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/dispensary-performance/day")
def dispensary_day(
    since: str = "", until: str = "", branch_id: int = 0,
    # THE HOURS AND THE PHARMACIST, which the band itself had neither of.
    #
    # They existed on the dispensers panel further down the same screen and
    # nowhere on the band at the top of it, which is the part anybody
    # actually reads. Asked for twice in those words.
    #
    # A TIME THAT IS NOT A TIME IS NO FILTER, not a 422: `minutes_of` returns
    # None for a blank or a typo and the window is simply not applied. The
    # right answer to "to_time=banana" on a report somebody is reading is the
    # whole day, and the echo in the answer's `narrowed` block says plainly
    # which window was used - so a typo shows as an unfiltered screen rather
    # than as a screen claiming a filter it never applied.
    from_time: str = "", to_time: str = "", user_id: int = 0,
    db: Session = Depends(get_db),
):
    """What was taken, what the aids owe, and how many people were served.

    Defaults to TODAY, because that is the question being asked - the month is
    the rest of the screen's business. Both ends are inclusive, and either on
    its own is a real question: everything since the 3rd, everything up to the
    17th.

    `from_time`/`to_time` narrow the till, the customers, the split, the claims
    and the scripts; `user_id` narrows the scripts alone. The answer carries a
    `narrowed` block saying which of its figures the narrowing could not
    reach, so the screen marks those tiles instead of showing a shop-wide
    number under a filter. See `dispensary_performance.the_day`.
    """
    from ..services import dispensary_performance as perf

    def read(value: str, fallback: date) -> date:
        if not value:
            return fallback
        try:
            return datetime.strptime(value, "%Y-%m-%d").date()
        except ValueError:
            raise HTTPException(
                status_code=422,
                detail="A date is written as YYYY-MM-DD, for example "
                       f"{fallback.isoformat()}.")

    today = date.today()
    start = read(since, today)
    end = read(until, start if since else today)
    if end < start:
        start, end = end, start
    # A RANGE NOBODY CAN READ IS NOT A RANGE. Three months of days summed into
    # one band is a different screen; the month above is that screen.
    if (end - start).days > 92:
        raise HTTPException(
            status_code=422,
            detail="That is more than three months. Ask for a shorter range "
                   "here, or read the month on the panels below.")
    return perf.the_day(db, start, end, branch_id=branch_id or None,
                        from_time=from_time, to_time=to_time,
                        user_id=user_id or None)


def _said_time(given: str) -> str:
    """"08:30" back, or "" for anything that is not a time of day."""
    from ..services import dispensary_performance as perf

    minutes = perf.minutes_of(given)
    return "" if minutes is None else "%02d:%02d" % divmod(minutes, 60)


@router.get("/dispensary-performance/dispensers")
def dispensary_dispensers(
    since: str = "", until: str = "", branch_id: int = 0, user_id: int = 0,
    from_time: str = "", to_time: str = "",
    db: Session = Depends(get_db),
):
    """Who dispensed what, over any stretch of days and hours, for one or all.

    ASKED FOR FROM THE COUNTER: "we need a time filter and user[pharmacist
    filter], in the dispensary perfomance page." The panel it serves could
    only ever answer for the whole calendar month the rest of the screen is
    on, which is the wrong question twice over: a locum worked a fortnight,
    and the month is not where a manager wants to look when somebody asks
    about last week.

    THE REST OF THE SCREEN STAYS A MONTH, deliberately. Its charts compare
    this month with the three before it and divide each by its calendar days;
    a range of eleven days has no month to be compared against and no per-day
    division that means anything. So the range lives on this panel, where
    every figure is already per-dispenser, and the month above it is
    untouched.

    SHARE IS STILL THE SHARE OF EVERYBODY. The user filter is applied after
    the shares are worked out, so asking about one dispenser says what
    portion of the dispensary's work was theirs - not 100%, which is what a
    filter pushed down into the query would have said.

    THE HOURS, WHICH IS THE OTHER HALF OF "A TIME FILTER". Asked for as
    "time filters of the day". `from_time` and `to_time` are HH:MM and narrow
    to a stretch of the clock within each of those days - the morning rush,
    an afternoon, a late shift - which is the question behind "who was on
    when it was busy". Blank or unparseable means no limit, because the right
    answer to a typo in a query string is the whole day, not a 500 on a
    report somebody is reading.

    A share is a share of the SAME hours, not of the whole day. Both queries
    take the clause, so asking about 08:00-12:00 gives each dispenser's
    portion of the morning - which is the comparison somebody wants - rather
    than their morning measured against everybody's day.
    """
    from ..services import dispensary_performance as perf

    def read(value: str, fallback: date) -> date:
        if not value:
            return fallback
        try:
            return datetime.strptime(value, "%Y-%m-%d").date()
        except ValueError:
            raise HTTPException(
                status_code=422,
                detail="A date is written as YYYY-MM-DD, for example "
                       f"{fallback.isoformat()}.")

    today = date.today()
    first = today.replace(day=1)
    start = read(since, first)
    end = read(until, today)
    if end < start:
        start, end = end, start
    # A YEAR OF DISPENSINGS IS A DIFFERENT QUESTION and a slow one. Said with
    # the bound in it, so somebody who wants more knows what to ask for.
    if (end - start).days > 400:
        raise HTTPException(
            status_code=422,
            detail="That is more than about thirteen months. Ask for a "
                   "shorter stretch.")
    everybody = perf.dispensers_between(db, start, end,
                                        branch_id=branch_id or None,
                                        from_time=from_time, to_time=to_time)
    rows = ([r for r in everybody if r["id"] == int(user_id)]
            if user_id else everybody)
    return {
        "since": start.isoformat(),
        "until": end.isoformat(),
        "days": (end - start).days + 1,
        "user_id": int(user_id) or None,
        # THE HOURS AS THEY WERE ACTUALLY UNDERSTOOD, not as they were typed.
        # A query string saying `from_time=9` is no filter at all, and the
        # panel has to be able to say "the whole day" rather than "from 9".
        "from_time": _said_time(from_time),
        "to_time": _said_time(to_time),
        # EVERY DISPENSER OVER THE RANGE, so the picker offers the people who
        # actually worked it rather than every account the pharmacy has ever
        # opened - and so a name vanishing from the list is itself the answer
        # to "did she dispense anything last week".
        "who": [{"id": r["id"], "name": r["name"]} for r in everybody],
        "rows": rows,
        "shown": len(rows),
        "of": len(everybody),
    }


@router.get("/dispensary-performance/targets")
def dispensary_targets(db: Session = Depends(get_db)):
    """What this pharmacy is grading itself against."""
    from ..services import dispensary_performance as perf

    return {"targets": perf.targets(db)}


@router.put("/dispensary-performance/targets")
def set_dispensary_targets(body: dict, db: Session = Depends(get_db)):
    """Write the targets somebody typed.

    A blank box CLEARS the target rather than setting it to nought: the
    scorecard then says no target has been set, which is true, instead of
    marking every day a pass against zero.
    """
    from ..services import dispensary_performance as perf

    values = body.get("targets") if isinstance(body.get("targets"), dict) else body
    return {"targets": perf.save_targets(db, values or {})}
