from datetime import datetime, timedelta

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy import func, or_
from sqlalchemy.orm import Session, selectinload

from .. import audit, auth, schemas
from ..auth import get_current_user
from ..database import get_db
from ..models import Branch, Sale, Shift, User
from ..services import currency, permissions, till_report, paging
from .periods_router import require_step_up

router = APIRouter(prefix="/api/shifts", tags=["shifts"])

from ..services.cashup import LOYALTY_POINT_VALUE, reached_the_drawer


def current_open_shift(db: Session, user_id: int) -> Shift | None:
    return (
        db.query(Shift)
        .filter(Shift.user_id == user_id, Shift.status == "open")
        .order_by(Shift.opened_at.desc())
        .first()
    )


def shift_at(db: Session, user_id: int, when: datetime) -> Shift | None:
    """The drawer this person had open at a given moment.

    For a till sending up a sale it took while the line was down. The money
    went into whichever drawer was open when the customer handed it over, and
    by the time the line comes back that drawer may have been counted and
    closed — so attaching the sale to "the shift open now" would put last
    night's cash on this morning's count, and attaching it to nothing would
    leave it on no count at all.

    An open shift matches from the moment it opened onwards, because a drawer
    that has not been closed has not stopped taking money.
    """
    return (
        db.query(Shift)
        .filter(Shift.user_id == user_id, Shift.opened_at <= when)
        .filter(or_(Shift.closed_at.is_(None), Shift.closed_at >= when))
        .order_by(Shift.opened_at.desc())
        .first()
    )


def require_drawer(db: Session, user: User) -> Shift:
    """The drawer this money is going into, or a refusal saying how to open one.

    A cash sale rung up with no drawer open used to be recorded with no drawer
    against it, and the cash-up read its figures off the clock — so the money
    went into a real drawer and landed on the count of whoever else happened to
    be trading at the time. The person who forgot was never the person who came
    up short.

    The refusal names the screen and the three things it asks for, because a
    message that only says no is answered by somebody borrowing a login that
    works.
    """
    shift = current_open_shift(db, user.id)
    if shift is not None:
        return shift
    raise HTTPException(
        status_code=409,
        detail=(
            "Open your drawer before taking money. Money taken at a till has "
            "to belong to a drawer somebody opened, or it lands on somebody "
            "else's count at the end of the day. Go to Cash Office, enter your "
            "till number, your draw number and the float you started with, and "
            "then take the payment — the basket is still here."
        ),
    )


def _shift_sales(db: Session, shift: Shift) -> list[Sale]:
    """Every paid sale in this drawer, WITH ITS TENDERS.

    ONE MORE STATEMENT INSTEAD OF ONE A SALE.

    Both callers walk `sale.tenders` - `_totals` to split the drawer into
    cash, card and medical aid, and `takings` to split it by currency - and
    that is a lazy relationship, so each one sent a SELECT a sale. A drawer
    holding twenty sales cost twenty-three round trips to answer
    `GET /api/shifts/current`, about 2.2 seconds on the hosted database, and
    it grew all day: by mid-afternoon the question "is my drawer open" cost
    more than ringing a sale up.

    The till asks on open, and `require_drawer` asks again before it will
    take money, so this is on the path to every payment.

    `selectinload` and not `joinedload`: one sale has many tenders, and a
    join would multiply the sale rows and then collapse them again.
    """
    return (db.query(Sale)
            .options(selectinload(Sale.tenders))
            .filter(Sale.shift_id == shift.id, Sale.status == "paid").all())


def _totals(db: Session, shift: Shift) -> dict:
    """Cash expected in the drawer, plus card / medical-aid takings, in base currency.

    A sale settled with split tender has no single payment_method, so its
    tenders are used when present and the legacy fields only when it has none.
    """
    sales = _shift_sales(db, shift)
    cash = card = aid = 0.0
    for sale in sales:
        if sale.tenders:
            for tender in sale.tenders:
                # amount_in_base is already signed: change is negative
                if tender.method == "cash":
                    cash += tender.amount_in_base
                elif tender.method == "card":
                    card += tender.amount_in_base
                elif tender.method == "medical_aid":
                    aid += tender.amount_in_base
        # WHAT IT TOOK, NOT WHAT THE BILL SAID - the same rule the cash
        # office sheet applies, asked of a sale already in hand.
        #
        # This answered `sale.total`. On a claimed sale that is the whole bill
        # when the patient handed over the shortfall alone, so the screen on
        # an OPEN drawer told Charmaine it held 154.00 against 21.00 of notes,
        # and went on saying it after the committed sheet behind it had been
        # corrected to 21.00. One rule asked twice must not give two answers.
        elif sale.payment_method == "cash":
            cash += reached_the_drawer(sale)
        elif sale.payment_method == "card":
            card += reached_the_drawer(sale)
        elif sale.payment_method == "medical_aid":
            aid += reached_the_drawer(sale)
    # WHAT THE DRAWER SHOULD HOLD IS ONLY KNOWABLE IF SOMEBODY SAID WHAT IT
    # STARTED WITH. Where nobody did, this is not zero and it is not the
    # takings either; it is unanswerable, and it is returned as unanswerable so
    # that no screen can print a figure the shop would act on.
    counted = shift.opening_float is not None
    return {
        "expected_cash": round(shift.opening_float + cash, 2) if counted else None,
        "float_counted": counted,
        "takings_cash": round(cash, 2),
        "card_total": round(card, 2),
        "medical_aid_total": round(aid, 2),
        "sales_count": len(sales),
    }


@router.get("/{shift_id}/takings")
def takings(shift_id: int, db: Session = Depends(get_db),
            _: User = Depends(auth.requires("cash.reconcile"))):
    """Takings split by currency — what each drawer should physically hold.

    Cash is net of change, because change leaves the drawer in whichever
    currency it was handed over.

    AND THAT IS WHY IT IS GATED. `get_current` withholds `expected_cash`
    until a count is committed, with a comment saying the rest "tell you
    nothing about what should be in the drawer". That is true of everything
    it sends and false of this route, which is a different one: the opening
    float is on the Cash Office screen beside these figures, and

        float + cash takings = what the drawer should hold.

    Photographed at Chinamano on 19 December 2026: the tiles read a $100
    float and $362 cash takings, and the denomination boxes underneath -
    four hundreds, a fifty, a ten, a two - came to $462.00 exactly. The
    count was not independent of the figure it was being checked against,
    which is the whole of what a count is for. Reported as "apparently
    cashiers can use them to cheat".

    `cash.reconcile` is admin, manager and accountant - the people who CHECK
    a drawer. `cash.count` is everyone, and counting is untouched: the
    operator still puts their hands on the money and types what is there.
    """
    shift = db.get(Shift, shift_id)
    if not shift:
        raise HTTPException(status_code=404, detail="Shift not found")
    sales = _shift_sales(db, shift)
    by_currency = currency.takings_by_currency(sales)

    # Sales with no tender rows predate split tender — fold them into the base
    # currency so the totals still reconcile.
    legacy = [s for s in sales if not s.tenders]
    if legacy:
        bucket = by_currency.setdefault(currency.base_code(), {
            "currency": currency.base_code(), "cash": 0.0, "card": 0.0,
            "mobile_money": 0.0, "medical_aid": 0.0, "other": 0.0,
            "total": 0.0, "in_base": 0.0,
        })
        for sale in legacy:
            method = sale.payment_method if sale.payment_method in bucket else "other"
            net = reached_the_drawer(sale)
            bucket[method] = round(bucket[method] + net, 2)
            bucket["total"] = round(bucket["total"] + net, 2)
            bucket["in_base"] = round(bucket["in_base"] + net, 2)

    base = currency.base_code()
    for code, bucket in by_currency.items():
        bucket["is_base"] = code == base
        if code == base:
            bucket["opening_float"] = shift.opening_float
            bucket["float_counted"] = shift.opening_float is not None
            bucket["expected_cash"] = (
                round(shift.opening_float + bucket["cash"], 2)
                if shift.opening_float is not None else None)
        else:
            # A float is held in the base currency only, so for every other
            # currency there is nothing uncounted to admit to: the drawer
            # should hold exactly what was taken in it.
            bucket["opening_float"] = 0.0
            bucket["float_counted"] = True
            bucket["expected_cash"] = bucket["cash"]

    # The same rule as /current: what should be in the drawer is not knowable
    # from the browser until a count exists. This endpoint computes it per
    # currency, which made it the more useful back door of the two.
    if not getattr(shift, "counted_at", None):
        for bucket in by_currency.values():
            bucket.pop("expected_cash", None)

    # ---- what the money actually came in on ------------------------------
    #
    # "Mobile money 119.00" is not something a teller can reconcile. Their own
    # cash-up sheet has five columns — USD, EcoCash USD, Swipe USD, Swipe ZWG,
    # EcoCash ZWG — because EcoCash and Omari settle separately, on their own
    # timetables, and so do the banks behind a swipe.
    #
    # THE SAME LIST THE CASH-UP USES, NOT A SECOND ONE.
    #
    # This screen built its own rows from the tenders and only from the
    # tenders, so a sale settled before split tender existed — which is most
    # of an imported history — appeared in the takings above and in no column
    # here. The same drawer read 2,843.05 on one panel and 1,083.77 on the
    # next, and a cashier reading the lower figure is reading a shortfall that
    # is not there. `cashup.instrument_totals` already folds those in, already
    # names the wallet from its own column rather than parsing it out of the
    # front of a reference, and already adds every standard instrument at zero
    # so a column nobody used today is still on the sheet. Two screens about
    # one drawer now cannot disagree, because there is one answer.
    from ..services import cashup as cashup_svc

    rows = [
        {"method": r["method"], "instrument": r["instrument"],
         "label": r["label"], "currency": r["currency"],
         "amount": round(r["amount"], 2), "in_base": round(r["in_base"], 2),
         "count": r["count"], "unnamed": r["unnamed"],
         "counted_in_drawer": r["counted_in_drawer"],
         "is_delivery": r["is_delivery"]}
        for r in cashup_svc.instrument_totals(db, shift)
    ]

    return {
        "shift_id": shift.id,
        "base_currency": base,
        "sales_count": len(sales),
        "currencies": sorted(by_currency.values(), key=lambda b: (not b["is_base"], b["currency"])),
        "instruments": [r for r in rows if r["count"] or round(r["in_base"], 2)],
    }


@router.get("/current", response_model=schemas.ShiftOut | None)
def get_current(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    shift = current_open_shift(db, user.id)
    if shift:
        for key, value in _totals(db, shift).items():
            setattr(shift, key, value)
        # The blind count only works if the expected figure is genuinely not in
        # the browser. This endpoint was sending it, which meant the count screen
        # could show a live variance as the operator typed, and a count that can
        # be adjusted until it balances is not a count.
        #
        # Withheld until a count has been committed. Everything else the shift
        # knows stays: how many sales, how long it has been open, the float.
        # None of those tell you what should be in the drawer.
        if not getattr(shift, "counted_at", None):
            shift.expected_cash = None
            shift.variance = None
        # AND THE REST OF THE MONEY, TO WHOEVER RECONCILES.
        #
        # The comment above says what is left "tells you nothing about what
        # should be in the drawer". True of the float and the clock; not
        # true of a row of totals standing over the box somebody types their
        # count into, which is how the Cash Office screen shows them.
        #
        # Blanked rather than refused: the till asks this route only to find
        # out WHETHER a drawer is open (`POS.askAboutDrawer` reads `!!shift`
        # and nothing else), and a 403 there would tell a cashier their till
        # was shut.
        if not permissions.check(db, user, "cash.reconcile")["allowed"]:
            shift.card_total = 0.0
            shift.medical_aid_total = 0.0
            shift.counted_cash = None
    return shift


def _next_run_number(db: Session, till_no: str, branch_id: int | None) -> int:
    """The next run number for a till.

    A run is one till's trading between two cash-ups, and it is what the whole
    cash-up is keyed on: Till / Run / Draw. Numbered per till IN ONE SHOP
    rather than globally, because "till 2, run 47" is a thing a person can
    find, while a global counter tells you only how many runs the shop has
    ever had - and a counter shared across a group tells you how many runs
    every other shop has had as well.

    Allocated when the shift opens. The system this replaces increments it when
    the cash-up is saved, which means nothing that happens *during* the run can
    carry the number — no invoice, no reprint, no query. Allocating up front
    costs nothing and makes the run identifiable while it is still open.

    The column existed and was reported by the cash-up before this, and nothing
    ever assigned it, so every run in the system was run 0 and the screen showed
    it as though it meant something.
    """
    highest = (
        db.query(func.max(Shift.run_number))
        .filter(func.coalesce(Shift.till_no, "") == (till_no or ""))
        # PER SHOP, NOT PER GROUP. "Till 1" exists in every branch, so counting
        # run numbers by till name alone gave Southerton's first drawer run
        # number 403 because Chinamano had had 402 of them - and made a run
        # number useless as a reference in either shop.
        .filter(Shift.branch_id == branch_id)
        .scalar()
    )
    return int(highest or 0) + 1


@router.post("/open", response_model=schemas.ShiftOut)
def open_shift(body: schemas.ShiftOpen, db: Session = Depends(get_db),
               user: User = Depends(get_current_user),
               terminal=Depends(auth.this_terminal)):
    """Open a drawer, taking the till from the machine where it knows it.

    WHICH TILL THIS IS, WITHOUT ASKING.

    `till_no` has always been typed, and a field people type is a field that
    arrives as "2", "Till 2", "till2" and "TILL 2" - four tills in the reports
    where there is one on the counter, and `count(distinct till_no)` on the
    branch scorecard reading four. An enrolled machine already knows, because
    somebody said so once when it was set up.

    THE BODY STILL WINS, which is what makes this safe to land on its own: the
    schema is unchanged, every existing caller behaves exactly as before, and a
    machine standing in for another drawer can still say so.

    `_next_run_number` is deliberately untouched and still keys on the string,
    so a machine whose `till_no` matches what people were typing CONTINUES
    that sequence instead of starting a second one at 1. That continuity is
    the reason the enrol screen offers the branch's existing spellings as
    suggestions rather than inventing a name.

    AND NOTHING IS BACKFILLED. `run_number` was allocated against the old
    string and reallocated at cash-up, so rewriting "2" to "Till 2" across
    history would renumber historical runs and break every printed reference
    to "till 2, run 47" - which `_next_run_number` says, correctly, is the one
    identifier a person can actually find.
    """
    if current_open_shift(db, user.id):
        raise HTTPException(status_code=400, detail="You already have an open shift, close it first")
    from ..services import branches as _branches
    branch_id = _branches.standing_branch(db, user)
    if branch_id is None:
        # Somebody who covers several shops has not said which one they are
        # standing in. Refused rather than guessed: a drawer counted against
        # the wrong shop is found at month end, and this is found now.
        raise HTTPException(
            status_code=400,
            detail=("This drawer needs to know which shop it is in. You cover "
                    "more than one, so choose the branch you are working in "
                    "and open the shift again."))
    from ..services import branches as branch_svc
    # What was typed, or what this machine was enrolled as. Resolved once, so
    # the row and the run number cannot disagree about which till this is.
    till_no = body.till_no.strip() or (
        (terminal.till_no or "").strip() if terminal is not None else "")
    shift = Shift(
        user_id=user.id, opening_float=body.opening_float, status="open",
        till_no=till_no, draw_no=body.draw_no.strip(),
        run_number=_next_run_number(db, till_no, branch_id),
        # WHICH SHOP THIS DRAWER IS IN. Never set, so every shift opened
        # belonged to no branch and the next boot swept it to the default one:
        # a hundred and two of them, which is the failure
        # `branches.ensure_backfilled` already records having repaired without
        # the cause ever being fixed. A cash-up filed to the wrong shop takes
        # its variance, its float and its whole drawer history with it.
        branch_id=branch_id,
    )
    db.add(shift)
    db.commit()
    db.refresh(shift)
    return shift


# A shift used to be closable here with a single counted figure. The real
# close is POST /{shift_id}/cashup: it takes the denomination breakdown, is
# one-shot so nobody re-counts after seeing the variance, and closes the shift
# itself. Two ways to close a drawer is one too many — "the drawer was 12
# short" is not a record without knowing whether that was a missing twenty and
# eight extra singles, and the shallow one recorded neither.


#: What an older caller used to be given, and still is.
#:
#: The route was `limit=50` and a bare list. Fifty is kept rather than
#: rounded, because a till running the previous release renders exactly what
#: it is handed and a different number would change that screen under it.
OLD_LIMIT = 50


@router.get("")
def list_shifts(page: int | None = None, per_page: int | None = None,
                limit: int = 0,
                db: Session = Depends(get_db),
                _: User = Depends(get_current_user)):
    """The shift history, a page at a time.

    IT USED TO BE `limit=50` AND A BARE LIST, which is the failure
    `services/paging` was written about: "a list endpoint that silently
    truncates is worse than one that refuses, because it returns something
    that looks complete". The shift history is the record a cashier is held
    to and the one an accountant goes back through, and the fifty-first shift
    back - about ten weeks on a single till, far less on a busy one - could
    not be reached from this screen at all. Nothing said so.

    `limit` is still accepted so an older caller asking for a flat list gets
    one, rather than a shape it cannot read.

    AND SO IS ASKING FOR NOTHING AT ALL, WHICH IS WHAT THE OLD CALLER DID.
    `page` defaulted to 1, so a request with no query string - which is
    exactly what the previous release sends, `api.get<Shift[]>("/api/shifts")`
    - was answered with the envelope. Every till that had not yet taken the
    new app did `.map` on an object, threw inside render, and showed a white
    screen where the Cash Office is. Reported from the counter as the page
    crashing.

    The desktop app and the API do not move together: the API redeploys on a
    push and a till updates when somebody restarts it, so there is always a
    window - sometimes days - where an old app is talking to a new API. A
    route that changes the SHAPE of its answer has to be asked for the new
    shape, never give it by default. `page` and `per_page` are therefore
    `None` until somebody names them, and only then is an envelope returned.

    Guarded by `qa/an-old-till-still-reads-the-shift-history.py`.
    """
    # NEWEST BY WHEN IT WAS LAST ACTED ON, NOT BY WHEN IT WAS OPENED.
    #
    # A drawer is counted to close it, and counting is the event somebody is
    # looking for when they come to this screen - they have just committed a
    # cash-up and want to see it. Ordering by `opened_at` files that count
    # under the day the DRAWER was opened, which is the same day only for a
    # drawer that was opened and closed in one shift.
    #
    # It is not. A till holds its drawer until somebody counts it, and a
    # drawer left standing over a weekend, a week or a fortnight keeps taking
    # money the whole time. One at Chinamano stood open from 29 November to 13
    # December; the cashier counted it, the count was written correctly, and
    # it sorted to row 13 of 38 among the November rows. Reported as the shift
    # disappearing - which is exactly what it looks like, because the one
    # place it could not be was the top.
    #
    # `COALESCE(closed_at, opened_at)` is "when did this drawer last do
    # something": the count for a closed one, the opening for a drawer still
    # standing, which is all that has happened to it yet. The row itself
    # already prints the whole span - "29 Nov, 15:30 to 13 Dec, 15:15" - so a
    # November drawer at the top explains itself rather than puzzling.
    #
    # The id is the tie-break. Two drawers counted in the same second sorted
    # by nothing at all, and a list whose order changes between two reads of
    # the same page is one nobody can check a figure against.
    rows = db.query(Shift).order_by(
        func.coalesce(Shift.closed_at, Shift.opened_at).desc(), Shift.id.desc())
    if limit:
        return rows.limit(limit).all()
    if page is None and per_page is None:
        return rows.limit(OLD_LIMIT).all()
    page = page or 1
    per_page = per_page or 25
    got = paging.page(rows, page=page, per_page=per_page)
    return got.envelope(
        lambda s: schemas.ShiftOut.model_validate(s, from_attributes=True))


@router.get("/standing")
def standing_drawers(db: Session = Depends(get_db),
                     _: User = Depends(get_current_user)):
    """Drawers that are still open long after anybody went home.

    WHY THIS IS A SCREEN AND NOT A JOB THAT CLOSES THEM. A drawer is closed by
    counting it, and nothing but a person with the money in their hands can do
    that. A nightly task that closed stale shifts would be a task that signs
    off a count nobody made, which is the one thing a cash-up may never be.

    So it is said instead, where the counting is done. A pharmacist at
    CareXpress had a drawer open from 21 September and was still being sent
    cash to collect in late October — five weeks of takings keyed to one run,
    with nothing anywhere saying so, because an open shift and a shift nobody
    closed look identical to everything that reads one. The only difference is
    how long it has been, and this is the screen that knows what the number
    means.

    The threshold is `till.STANDING_FOR_HOURS`, which already exists and
    already decides whether an open drawer means somebody is at a counter.
    One definition, so the two cannot disagree about the same drawer.
    """
    from ..services.till import STANDING_FOR_HOURS

    cutoff = datetime.utcnow() - timedelta(hours=STANDING_FOR_HOURS)
    rows = (db.query(Shift)
            .filter(Shift.status == "open", Shift.opened_at < cutoff)
            .order_by(Shift.opened_at.asc()).all())
    drawers = []
    for shift in rows:
        hours = (datetime.utcnow() - shift.opened_at).total_seconds() / 3600.0
        drawers.append({
            "id": shift.id,
            "user": shift.user.full_name if shift.user else "",
            "till_no": shift.till_no or "",
            "run_number": shift.run_number or 0,
            "opened_at": shift.opened_at.isoformat(),
            # Days, because an eighteen-hour drawer and a five-week one are
            # different problems and "812 hours" makes a reader do the sum.
            "days": round(hours / 24.0, 1),
        })
    return {
        "after_hours": STANDING_FOR_HOURS,
        "drawers": drawers,
        "says": _standing_says(drawers),
        # The explanation, for the screen to put behind an icon.
        "says_why": _standing_why(drawers),
    }


def _standing_says(drawers: list[dict]) -> str:
    """What a manager is told, in one line.

    THIS USED TO BE A PARAGRAPH, and a red one across the top of the screen.
    Four sentences: what happened, why it matters, what follows from that,
    and who is allowed to fix it. All true, and all of it read once - after
    which it is a wall of red above the figures somebody came to look at.

    A banner gets one line. It has to carry the fact and the consequence,
    because a reader who takes nothing else must still not trust the totals
    below. The rest - how a run works, who may count it - is an explanation,
    and `says_why` holds it for the screen to put behind an icon.
    """
    if not drawers:
        return "Every drawer that is open was opened today."
    if len(drawers) == 1:
        one = drawers[0]
        who = one["user"] or "Somebody"
        where = f" on till {one['till_no']}" if one["till_no"] else ""
        return (f"{who} has had a drawer open{where} for {one['days']:g} days, "
                f"so the takings below are that whole period rather than a "
                f"shift.")
    worst = max(d["days"] for d in drawers)
    return (f"{len(drawers)} drawers have been open since earlier days, the "
            f"oldest for {worst:g} days, so the takings below span all of "
            f"them.")


def _standing_why(drawers: list[dict]) -> str:
    """The part of it that is an explanation rather than a warning.

    Kept apart from `says` so the screen can hold it behind an icon. It is
    the same words as before; what changed is that nobody has to read them to
    get to the numbers.
    """
    if not drawers:
        return ""
    many = len(drawers) > 1
    return (
        f"Every sale taken at {'those tills' if many else 'that till'} since "
        f"{'those drawers were' if many else 'the drawer was'} opened is "
        f"keyed to {'those runs' if many else 'that one run'}, so the figures "
        f"on this screen are the total for the whole period and not for one "
        f"evening. Counting the drawer closes the run and starts a fresh one. "
        f"Only the person who has it, or a manager, can count it.")


# ------------------------------------------------------------------ cash-up
#
# The contract here is the whole point: there is no endpoint that returns the
# expected figure before a count has been submitted. Not "we choose not to show
# it" — it is not obtainable. A control that depends on the front end declining
# to display something it was given is not a control.
from pydantic import BaseModel, Field  # noqa: E402

from ..services import cashup as cashup_svc  # noqa: E402
from ..services import export_name


class CountIn(BaseModel):
    """A committed count. Submitting this is what makes the expected visible."""
    counted: dict[str, float] = Field(default_factory=dict)
    # {"100": 3, "20": 5, "0.5": 2} — what was physically in the drawer.
    coinage: dict[str, int] = Field(default_factory=dict)
    currency: str = "USD"
    notes: str = ""
    till_no: str = ""
    draw_no: str = ""
    #: "counted" where somebody put their hands on the money, "accepted" where
    #: they left the figure the till offered, "typed" where they wrote a total
    #: of their own. The sheet knows which and the record has to keep it: a
    #: variance of nought means two completely different things in the first
    #: and second case, and without this they are indistinguishable for ever.
    cash_source: str = ""


@router.get("/{shift_id}/cashup/recorded")
def cashup_recorded(shift_id: int, db: Session = Depends(get_db),
                    _: User = Depends(get_current_user)):
    """What the till already recorded on each non-cash tender, to count against.

    THE PART OF A CASH-UP THAT IS TRANSCRIPTION, NOT COUNTING.

    A cash-up sheet has two halves and they are different jobs. The drawer is
    counted: somebody puts their hands on the money. The other tenders are
    reconciled: somebody reads a figure off an EcoCash statement or a card
    terminal's totals slip and checks it against what the till thinks it took.
    That second half was being typed in from zero, every evening, on every
    instrument, out of records the system already holds exactly — which is
    transcription with an opportunity for a typing error and nothing else.

    So the recorded figure is sent for those rows, the sheet fills them in, and
    the person cashing up corrects whatever disagrees with the slip in front of
    them. The correction is the whole point: a row they change is a row where
    the statement and the till disagree, which is a finding.

    WHY THIS CANNOT DO THE SAME FOR CASH, AND WHY THAT IS NOT AN OVERSIGHT.

    Two reasons, and either alone would be enough.

    The first is that the figure does not exist. A tender row records how much
    cash came in, not which notes — there is no denomination breakdown behind
    it, because the till is told "forty dollars", not "two twenties". Filling
    the note and coin boxes would mean dividing a total into a plausible mix of
    faces and presenting an invention as a record.

    The second is that it would end the blind count. The expected cash figure
    is deliberately not obtainable before a count is committed — not withheld
    by the screen, not obtainable — because a count that is checked against a
    number you were just shown is not a count. Prefilling the drawer is the
    same disclosure wearing a different hat.

    So this route is restricted to rows that are not in the drawer, here rather
    than in the browser. A control that depends on a client choosing not to use
    what it was handed is not a control.
    """
    shift = db.get(Shift, shift_id)
    if not shift:
        raise HTTPException(status_code=404, detail="Shift not found")

    from ..services import cashup as cashup_svc

    rows = [
        {
            "instrument": r["instrument"],
            "label": r["label"],
            "method": r["method"],
            "currency": r["currency"],
            "unnamed": r["unnamed"],
            # What the sheet compares against. `reconcile` subtracts a counted
            # figure from `in_base`, so the figure offered has to be the one it
            # will be judged by, or the autofill manufactures a variance of its
            # own on every row in a second currency.
            "in_base": round(r["in_base"], 2),
            # And what the slip in their hand actually says, which is the
            # figure in the tender's own currency. Shown beside the box so a
            # converted figure is never mistaken for the statement's.
            "amount": round(r["amount"], 2),
            "count": r["count"],
        }
        for r in cashup_svc.instrument_totals(db, shift)
        # THE WHOLE CONTROL, IN ONE LINE.
        if not r["counted_in_drawer"] and not r["is_delivery"]
    ]
    # WHAT THE DRAWER SHOULD HOLD, OFFERED RATHER THAN WITHHELD.
    #
    # This route used to refuse to send it, and the reasoning above still
    # describes why: a count checked against a figure you were shown first is
    # not a count, and prefilling the drawer ends the blind count.
    #
    # The pharmacy has asked for it twice, explicitly, and it is their
    # control to spend. What they are weighing against it is real: a cash
    # office retyping figures the system already holds exactly, every evening,
    # on every till, is slow enough that it gets done badly.
    #
    # So it is offered as a figure to accept or correct, not written into the
    # note and coin boxes - those stay empty and stay the real count, and a
    # denomination entered still wins over anything offered here. What the
    # sheet records is WHICH of the two happened, so a variance of zero can
    # still be read honestly: counted, or accepted.
    #
    # Through `reconcile` with an empty count rather than a second copy of the
    # arithmetic, so the figure offered is exactly the figure it will be
    # judged against.
    chosen_currency = currency.base_code()
    try:
        expected_cash = round(float(cashup_svc.reconcile(
            db, shift, {})["expected_cash"]), 2)
    except Exception:                                  # noqa: BLE001
        # An offer that cannot be worked out is simply not made. The sheet
        # still counts, which is what it did before this existed.
        expected_cash = None

    # THE BOXES, FILLED IN, FROM THE FIGURE ABOVE.
    #
    # Asked for three times by the pharmacy that uses this: the cash office
    # wants the sheet to arrive filled from the shift they just worked and to
    # change what disagrees, rather than typing twelve boxes from nothing.
    # `faces_for` says what this is and is not - it is the expected total
    # divided into the fewest faces that make it, not a record of the tray.
    #
    # Sent as a separate field rather than inside the count, so the sheet can
    # tell the difference between a box somebody filled and a box we filled,
    # and can say so when it commits.
    offered_faces = (cashup_svc.faces_for(expected_cash, chosen_currency)
                     if expected_cash is not None else None)

    return {
        "shift_id": shift.id,
        "base_currency": currency.base_code(),
        # WHO WAS ON, AND BETWEEN WHICH TWO TIMES.
        #
        # The whole sheet is about one window - the one the operator worked -
        # and the window was the one thing on it the sheet could not say. A
        # cash office counting at eight in the evening has to know whether
        # this is the drawer that opened at seven this morning or the one that
        # opened at two this afternoon, and "the current shift" is not an
        # answer when two people share a till.
        "opened_at": (shift.opened_at.isoformat() if shift.opened_at else None),
        "closed_at": (shift.closed_at.isoformat() if shift.closed_at else None),
        "operator": (shift.user.full_name if shift.user else ""),
        "offered_faces": offered_faces,
        # Unfiltered, including the ones at zero. A cash-up sheet keeps a
        # column nobody used today, because a column that disappears on a quiet
        # day is how an instrument stops being checked at all.
        "rows": rows,
        "expected_cash": expected_cash,
        # The two boxes somebody retypes every evening out of the record of
        # the drawer they are standing at. Allocated when the drawer was
        # opened, and editable on the sheet exactly as before.
        "till_no": shift.till_no or "",
        "draw_no": shift.draw_no or "",
    }


@router.get("/cashup/denominations")
def cashup_denominations(currency: str = "", db: Session = Depends(get_db),
                         user: User = Depends(get_current_user)):
    """The notes and coins to count, biggest first, and what to count them into.

    Denominations from the jurisdiction pack rather than hard-coded. The system
    we are replacing lists pounds, which is a locale default nobody ever
    changed, and a Zimbabwean drawer holds neither pounds nor a single
    currency.

    The tender columns come from the pharmacy's own instrument list — the same
    list the till offers when it takes the money. They used to come from a
    constant in the cash-up service, which is how a cashier could take a
    payment on a tender there was then no column to count it into.
    """
    from ..config import settings
    from ..services import instruments as instrument_svc

    pack = settings.jurisdiction
    codes = [c.code for c in pack.currencies]
    chosen = (currency or pack.base_currency.code).upper()

    if instrument_svc.ensure(db, user.pharmacy_id):
        db.commit()
    offered = [
        {"method": i.method, "instrument": i.code, "label": i.name,
         "currencies": i.currency_list,
         "is_cash_drawer": bool(i.is_cash_drawer),
         # Money a driver is holding is not counted against this drawer. It is
         # offered here so it can be seen, and marked so it is not typed into
         # the count by somebody being helpful.
         "is_delivery": bool(i.is_delivery)}
        for i in instrument_svc.listing(db)
    ]
    return {
        "currencies": codes,
        "currency": chosen,
        "denominations": cashup_svc.denominations(chosen),
        "tenders": offered,
    }


@router.post("/{shift_id}/cashup")
def submit_cashup(
    shift_id: int, body: CountIn,
    db: Session = Depends(get_db), user: User = Depends(get_current_user),
                                   acting: User = Depends(auth.acting_user),
):
    """Commit a count and get the reconciliation back.

    One shot. Re-counting after seeing the variance is exactly the behaviour a
    blind count exists to prevent, so a shift that has been counted is refused
    rather than quietly overwritten — a correction is a supervisor's job and
    leaves its own record.

    WHOSE DRAWER DECIDES WHO MAY COUNT IT.

    This was gated on `cash.reconcile`, which is admin, manager and
    accountant. So the till operator — the one person in the building who
    knows what is in that drawer, having just counted it — could not commit
    their own count. Every shift in every shop ended with somebody going to
    find a manager, and a control that stops a shift closing ends up as a
    manager's password known at the counter.

    So: your own drawer is `cash.count`, which the cashier holds. Anybody
    else's is `cash.reconcile`, which is the same question the old gate asked
    and the one that is genuinely about authority over somebody else's money.
    The count is still blind, it still carries the counter's name, and
    `cashup.variance_threshold` still sends a drawer that is out by real money
    to a manager before the shift closes.
    """
    shift = db.query(Shift).get(shift_id)
    if not shift:
        raise HTTPException(status_code=404, detail="That shift no longer exists.")
    # Whose drawer decides who may count it: see `cashup.may_count`, which
    # owns the rule so it can be tested without a request.
    verdict = cashup_svc.may_count(db, acting, shift)
    if not verdict["allowed"]:
        raise HTTPException(status_code=403, detail=verdict["why"])
    if getattr(shift, "counted_at", None):
        raise HTTPException(
            status_code=409,
            detail=(
                "This till has already been cashed up. Counting again after the "
                "variance is known would defeat the point of the count; ask a "
                "manager to record a correction instead."
            ),
        )

    counted = dict(body.counted or {})
    # Where a denomination count was entered, it wins. It is the only figure in
    # the whole exercise that was produced by counting objects rather than by
    # someone doing arithmetic in their head.
    if body.coinage:
        counted["cash"] = cashup_svc.count_from_coinage(body.coinage)

    result = cashup_svc.reconcile(db, shift, counted)
    result["currency"] = body.currency

    if body.till_no and body.till_no.strip() != (shift.till_no or ""):
        # The run number was allocated against whichever till the shift opened
        # on. Moving the cash-up to a different till without re-allocating would
        # leave it numbered in the old till's sequence — a run 47 on till 2 that
        # collides with till 2's real run 47.
        shift.till_no = body.till_no.strip()
        shift.run_number = _next_run_number(db, shift.till_no, shift.branch_id)
    if body.draw_no:
        shift.draw_no = body.draw_no.strip()
    # WHO COUNTED IT, which is not the same as whose shift it is.
    # `shift.user_id` stays the person who opened the drawer and is answerable
    # for it: a shift is a session-length fact. Counting is one act, done by
    # whoever was standing there at the time it was done.
    shift.counted_by_id = acting.id
    shift.counted_at = datetime.utcnow()
    cashup_svc.store(shift, result, body.coinage, body.notes,
                     source=body.cash_source)

    # Counting the drawer is what ends the shift. Leaving it open afterwards
    # would mean sales could land in a run that has already been reconciled,
    # and the count would silently stop being true.
    if shift.status == "open":
        shift.status = "closed"
        shift.closed_at = datetime.utcnow()
    db.commit()
    result["shift_closed"] = True
    return result


@router.get("/{shift_id}/invoices")
def run_invoices(shift_id: int, db: Session = Depends(get_db),
                 _: User = Depends(get_current_user)):
    """Every document in the run — sales, voids and credits.

    Available only once the drawer has been counted, and that is not a detail.
    The system this replaces puts the invoice list on the cash-up screen next to
    the count boxes, which hands the counter the expected figure in a form they
    only have to add up. Withholding the expected total while publishing its
    addends is not a blind count.

    Voids and credits are listed rather than filtered out, because they are what
    a supervisor is looking for: a void is the standard way to make a sale
    disappear after the money has been taken, and it leaves no trace in a list
    that only shows what was paid.
    """
    shift = db.get(Shift, shift_id)
    if not shift:
        raise HTTPException(status_code=404, detail="That shift no longer exists.")
    if not getattr(shift, "counted_at", None):
        raise HTTPException(
            status_code=409,
            detail=(
                "The invoices for a run can be listed once the drawer has been "
                "counted. Until then they would add up to the figure the count "
                "is meant to arrive at independently."
            ),
        )

    # This run's documents, which means this drawer's.
    #
    # Read off the clock it listed every invoice the shop raised while this
    # drawer happened to be open, so a supervisor checking a sheet against the
    # list was reading the neighbouring till's trade as this one's — and the
    # list is the thing they reach for precisely when the sheet does not look
    # right.
    sales = (
        db.query(Sale)
        .filter(Sale.shift_id == shift.id)
        .order_by(Sale.created_at)
        .all()
    )

    rows = []
    for sale in sales:
        methods = sorted({t.method for t in sale.tenders}) if sale.tenders \
            else ([sale.payment_method] if sale.payment_method else [])
        rows.append({
            "id": sale.id,
            "sale_number": sale.sale_number,
            "at": sale.created_at.isoformat() if sale.created_at else None,
            "status": sale.status,
            "total": round(float(sale.total or 0), 2),
            "methods": methods,
            "cashier_id": sale.settled_by_id or sale.cashier_id,
            "rang_up_by_id": sale.cashier_id,
        })

    def summed(status: str) -> dict:
        picked = [r for r in rows if r["status"] == status]
        return {"count": len(picked),
                "total": round(sum(r["total"] for r in picked), 2)}

    # A run is normally a day at one till, but a till left open over a weekend is
    # not rare and there is no reason for one screen to carry thousands of rows.
    # The totals and counts are computed over everything and only the list is
    # shortened, with `showing` saying so — a truncated list reported as the whole
    # thing is the failure this codebase has made five times.
    LIMIT = 500
    return {
        "shift_id": shift.id,
        "till_no": shift.till_no,
        "run_number": shift.run_number,
        "draw_no": shift.draw_no,
        "documents": len(rows),
        "showing": min(len(rows), LIMIT),
        "paid": summed("paid"),
        "void": summed("void"),
        "credited": summed("credited"),
        "pending": summed("pending"),
        "invoices": rows[:LIMIT],
    }


@router.get("/{shift_id}/cashup")
def read_cashup(shift_id: int, db: Session = Depends(get_db),
                _: User = Depends(get_current_user)):
    """Read a cash-up back, after it has been committed.

    Signed in, which it was not. This router carries no dependency of its own
    and this handler asked for none, so a cash-up — what was counted, what was
    banked, what the variance was — could be read by anybody who could reach
    the API.

    What made that hard to notice is that it appeared to work correctly: with
    nobody signed in there is no pharmacy in force, tenancy narrows every
    query to rows with no pharmacy, and the lookup found nothing. So it
    answered "that shift no longer exists" and looked like a closed door. It
    was not one. It was the right answer arrived at by accident, and it would
    have stopped being the right answer the moment a single shift row carried
    a null tenant.
    """
    shift = db.query(Shift).get(shift_id)
    if not shift:
        raise HTTPException(status_code=404, detail="That shift no longer exists.")
    if not getattr(shift, "counted_at", None):
        # Deliberately not the figures. Until a count exists there is nothing
        # to report, and answering with the expected total here would be a
        # back door around the blind count.
        raise HTTPException(
            status_code=404,
            detail="This till has not been cashed up yet.",
        )
    import json as _json

    stored = _json.loads(shift.cashup_json or "{}")
    return {
        "counted_at": shift.counted_at.isoformat(),
        "counted_by": shift.counted_by_id,
        **stored,
    }


@router.get("/{shift_id}/cashup.pdf")
def cashup_sheet(shift_id: int, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    """The committed cash-up as a sheet, to file or to hand over with the bag.

    THE SAME DOOR AS READING IT, AND THE SAME REFUSAL. A cash-up that has not
    been committed has no sheet, because the expected figure is on it and
    handing a counter the expected figure before they count is the one thing a
    blind count exists to prevent. `read_cashup` above says this in the same
    words; neither can be reached round the other.

    Nothing on the page is recomputed. Every figure is read out of the
    reconciliation exactly as it was committed - not what the same arithmetic
    would produce today against a database that has moved on since.
    """
    from fastapi import Response

    from ..models import Pharmacy
    from ..services import branches as _branches
    from ..services import cashup_pdf

    shift = db.query(Shift).get(shift_id)
    if not shift:
        raise HTTPException(status_code=404,
                            detail="That shift no longer exists.")
    stored = cashup_pdf.stored_for(shift)
    if not stored:
        raise HTTPException(
            status_code=404,
            detail="This till has not been cashed up yet, so there is no "
                   "sheet to print. Count the drawer first.")

    pharmacy = db.get(Pharmacy, user.pharmacy_id)
    # The shift's own branch where it has one - it does, for every shift
    # opened since branches existed - and otherwise where the person
    # printing is standing rather than the flagged row.
    branch = (db.get(Branch, shift.branch_id) if shift.branch_id
              else db.get(Branch, _branches.standing_at(db, user)))
    counted = (db.get(User, shift.counted_by_id)
               if getattr(shift, "counted_by_id", None) else None)
    pdf = cashup_pdf.build(
        stored, shift=shift,
        pharmacy=pharmacy.name if pharmacy else "Pharmacy",
        branch=branch.name if branch else "",
        counted_by=(counted.full_name if counted else "") or "",
        printed_by=user.full_name or "")
    run = getattr(shift, "run_number", 0) or shift.id
    return Response(
        pdf, media_type="application/pdf",
        headers=export_name.disposition(
            export_name.export_filename(
                f"Cash up run {run}", extension="pdf",
                branch=export_name.where(db)),
            inline=True))


# ---------------------------------------------------------------- petty cash
class PettyCashIn(BaseModel):
    """Money out of the drawer, or into it.

    Signed: negative is a payout, positive is a top-up. One field and a sign
    beats two fields and a rule about which one to use.
    """
    amount: float
    #: Which drawer it came out of. The column has been on the record since it
    #: was written and nothing ever sent one, so every payout in a pharmacy
    #: running two currencies was an amount with no currency, and a ZiG taxi
    #: fare taken off the USD drawer is a variance nobody can explain.
    currency_code: str = ""
    category: str = ""
    description: str = ""
    reference: str = ""
    receipt_seen: bool = False


@router.post("/petty-cash")
def add_petty_cash(
    body: PettyCashIn,
    db: Session = Depends(get_db), user: User = Depends(get_current_user),
    _grant=Depends(require_step_up("pettycash.record")),
    _may=Depends(auth.requires("cash.petty")),
):
    from ..models import PettyCash

    if not body.amount:
        raise HTTPException(status_code=400, detail="Enter an amount.")
    if not body.description.strip():
        # The whole value of this record is what the money was for. An entry
        # reading "-20.00" and nothing else is not a record, it is a hole with
        # a number beside it.
        raise HTTPException(
            status_code=400,
            detail="Say what the money was for. That is the point of the record.",
        )

    shift = current_open_shift(db, user.id)
    row = PettyCash(
        shift_id=shift.id if shift else None,
        branch_id=getattr(shift, "branch_id", None) if shift else None,
        amount=round(body.amount, 2),
        currency_code=(body.currency_code or "").strip().upper()[:5],
        category=body.category.strip(),
        description=body.description.strip(),
        reference=body.reference.strip(),
        receipt_seen=body.receipt_seen,
        user_id=user.id,
        created_at=datetime.utcnow(),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    direction = "out of" if row.amount < 0 else "into"
    return {
        "id": row.id,
        "amount": row.amount,
        "message": f"{abs(row.amount):.2f} recorded {direction} the drawer.",
    }


class PettyCashEdit(BaseModel):
    """A correction to a movement already written down.

    Every field optional: a screen correcting a typo'd amount sends the
    amount and nothing else, and a field left out is left alone.
    """
    amount: float | None = None
    category: str | None = None
    description: str | None = None
    reference: str | None = None
    receipt_seen: bool | None = None
    #: Why it is being corrected. Not optional: a cash record that changes
    #: without a reason is indistinguishable from one that was wrong twice.
    reason: str = ""


def _the_entry(db, entry_id: int):
    from ..models import PettyCash

    row = db.get(PettyCash, entry_id)
    if not row:
        raise HTTPException(status_code=404,
                            detail="That movement is not on file.")
    return row


def _drawer_still_open(db, row) -> bool:
    """Has the shift this movement belongs to been counted yet?

    A petty-cash entry is counted into its shift's cash-up. Once that
    cash-up is done and signed, the figure is part of a count somebody
    stood behind - changing it afterwards makes a signed document wrong
    without anybody being told. While the shift is open there is no such
    document and a correction is just a correction.
    """
    from ..models import Shift

    if not row.shift_id:
        # No shift at all: nothing has counted it, so it can be corrected.
        return True
    shift = db.get(Shift, row.shift_id)
    return shift is None or shift.closed_at is None


@router.patch("/petty-cash/{entry_id}")
def correct_petty_cash(
    entry_id: int, body: PettyCashEdit,
    db: Session = Depends(get_db), user: User = Depends(get_current_user),
    _grant=Depends(require_step_up("pettycash.record")),
    _may=Depends(auth.requires("cash.petty")),
):
    """Correct a movement that was written down wrong.

    THERE WAS NO WAY TO DO THIS AT ALL, and the drawer paid for it. The
    endpoint could only ADD: a cashier who typed 20.00 for a 2.00 bus fare
    had eighteen dollars missing from their cash on hand for ever, and the
    only thing they could do about it was write a second entry that made
    the book say something else untrue. Reported from the counter on
    31 December 2026 as "i dont see any practical, CRUD buttons in the Till
    Expenses page, how is it going to be used".

    IT IS A CORRECTION WHILE THE DRAWER IS OPEN, AND A REVERSAL AFTER.
    Once the shift has been counted, this entry is inside a cash-up
    somebody signed; editing it would quietly change a document that has
    been agreed. So it is refused there and `reverse` is named - which
    leaves both facts on the book, which is what a cash book is for.
    """
    from ..models import PettyCash

    row = _the_entry(db, entry_id)
    if not body.reason.strip():
        raise HTTPException(status_code=400,
                            detail="Say why it is being corrected.")
    if not _drawer_still_open(db, row):
        raise HTTPException(
            status_code=400,
            detail="That shift has been cashed up, so this movement is "
                   "inside a count somebody signed. Reverse it instead - "
                   "that leaves both the original and the correction on "
                   "the book.")

    said: list[str] = []
    if body.amount is not None and round(body.amount, 2) != round(row.amount, 2):
        if not body.amount:
            raise HTTPException(status_code=400, detail="Enter an amount.")
        said.append(f"amount {row.amount:.2f} to {body.amount:.2f}")
        row.amount = round(body.amount, 2)
    if body.category is not None and body.category.strip() != (row.category or ""):
        said.append(f"category {row.category or 'none'} to "
                    f"{body.category.strip() or 'none'}")
        row.category = body.category.strip()
    if body.description is not None             and body.description.strip() != (row.description or ""):
        if not body.description.strip():
            # The same rule the create path states at greater length: the
            # whole value of the record is what the money was for.
            raise HTTPException(
                status_code=400,
                detail="Say what the money was for. That is the point of "
                       "the record.")
        said.append("what it was for")
        row.description = body.description.strip()
    if body.reference is not None and body.reference.strip() != (row.reference or ""):
        said.append("reference")
        row.reference = body.reference.strip()
    if body.receipt_seen is not None and bool(body.receipt_seen) != bool(row.receipt_seen):
        said.append("receipt " + ("seen" if body.receipt_seen else "not seen"))
        row.receipt_seen = bool(body.receipt_seen)

    if not said:
        return {"corrected": False, "reason": "Nothing was different."}

    # THE TRAIL GOES TO THE AUDIT LOG, NOT INTO THE REFERENCE.
    #
    # It went into `reference` first, which is a sixty-character field the
    # person typing fills in with the supplier's slip number - so the
    # correction's own stamp overwrote what somebody had written and then
    # got cut off halfway. A record is not a place to keep a different
    # record.
    audit.note(db, user,
               f"Petty cash #{row.id} corrected: {'; '.join(said)}. "
               f"{body.reason.strip()}",
               path="PATCH /api/petty-cash")
    db.commit()
    return {"corrected": True, "id": row.id, "changes": said,
            "amount": row.amount}


@router.post("/petty-cash/{entry_id}/reverse")
def reverse_petty_cash(
    entry_id: int, reason: str = Body(..., embed=True),
    db: Session = Depends(get_db), user: User = Depends(get_current_user),
    _grant=Depends(require_step_up("pettycash.record")),
    _may=Depends(auth.requires("cash.petty")),
):
    """Undo a movement by writing its opposite, never by deleting it.

    A DELETE WAS THE OBVIOUS THING AND IS THE WRONG ONE. Cash records are
    read backwards by people who were not there: a row that stops existing
    takes with it the fact that somebody once said twenty dollars left the
    drawer, and the cash-up that counted it is left explaining a figure
    that has no entry behind it.

    So the row stays and an equal and opposite one is written beside it,
    each naming the other. The drawer ends up right, the book shows what
    happened and what was done about it, and a cash-up that has already
    been signed is not contradicted - the reversal lands in the shift that
    is open now, which is where the money actually is.
    """
    from ..models import PettyCash

    row = _the_entry(db, entry_id)
    if not reason.strip():
        raise HTTPException(status_code=400,
                            detail="Say why it is being reversed.")
    if row.reverses_id:
        raise HTTPException(
            status_code=400,
            detail=f"#{row.id} is itself the reversal of #{row.reverses_id}. "
                   "Record a fresh movement rather than reversing a "
                   "reversal.")
    already = (db.query(PettyCash)
               .filter(PettyCash.reverses_id == row.id).first())
    if already:
        raise HTTPException(
            status_code=400,
            detail=f"That movement was already reversed by #{already.id}.")

    shift = current_open_shift(db, user.id)
    back = PettyCash(
        shift_id=shift.id if shift else None,
        branch_id=(getattr(shift, "branch_id", None) if shift
                   else row.branch_id),
        amount=round(-row.amount, 2),
        currency_code=row.currency_code,
        category=row.category,
        description=f"Reversal of: {row.description or f'#{row.id}'}",
        # The person's own reference is carried over, because the reversal
        # is about the same slip. Which row it undoes is the column's job.
        reference=row.reference,
        receipt_seen=row.receipt_seen,
        user_id=user.id,
        created_at=datetime.utcnow(),
        reverses_id=row.id,
    )
    db.add(back)
    db.flush()
    audit.note(db, user,
               f"Petty cash #{row.id} reversed by #{back.id}. "
               f"{reason.strip()}",
               path="POST /api/petty-cash/reverse")
    db.commit()
    return {"reversed": row.id, "by": back.id, "amount": back.amount}


@router.get("/petty-cash")
def list_petty_cash(
    limit: int = 50, db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """This shift's entries, so the person at the till can see what they logged."""
    from ..models import PettyCash

    shift = current_open_shift(db, user.id)
    query = db.query(PettyCash)
    if shift:
        query = query.filter(PettyCash.shift_id == shift.id)
    rows = query.order_by(PettyCash.created_at.desc()).limit(max(1, min(limit, 200))).all()
    # Which of these rows has already been undone, in one query rather
    # than one per row.
    undone = {u.reverses_id: u.id
              for u in db.query(PettyCash)
              .filter(PettyCash.reverses_id.in_([r.id for r in rows] or [0]))
              .all()}
    return {
        "net": round(sum(r.amount for r in rows), 2),
        "entries": [
            {
                "id": r.id, "amount": r.amount, "category": r.category,
                "description": r.description, "reference": r.reference,
                "receipt_seen": r.receipt_seen,
                # WHICH ROWS ARE SETTLED AND BY WHAT. Without these the
                # screen offers a pencil and a reverse on a row that has
                # already been reversed, and both answer 400.
                "reverses_id": r.reverses_id,
                "reversed_by": undone.get(r.id),
                # Who took the money out. The relationship existed and was never
                # returned, so a screen could show every payout without showing
                # who made it, which is most of what a petty-cash control is for.
                "user": r.user.full_name if r.user else "",
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ],
    }


#: Why a drawer came open with no sale behind it, and what each one needs.
#:
#: A reason is not a free-text field, because the whole value of the record is
#: that it can be counted: "the drawer at till 2 came open eleven times for no
#: sale on Thursday" is a question worth asking, and it is unaskable if every
#: opening carries a different sentence. The note beside it is free text and is
#: where the particular lives.
#:
#: Each reason brings its own capability, because they are not the same act. A
#: cashier breaking a note for somebody is the counter doing its job; paying
#: money out of the till is not, and nothing here lets the first become the
#: second. The capability is checked against the reason the caller names, and a
#: reason this build does not know is refused rather than filed as "other".
#:
#: WHY THERE IS ONLY ONE OF THEM, when the drawer physically opens at five
#: different moments. Because the other four are already written down
#: somewhere better. A cash sale is a sale, with a number and a total. A
#: payout is a `PettyCash` row with a category and a receipt flag. The float
#: is on the shift. The count at the end is the cash-up itself. Each of those
#: opens the drawer at the till and none of them calls this, because a second
#: row saying "and the drawer opened" would double every till's busiest fact
#: and bury the openings that have nothing behind them at all — which are the
#: only ones anybody needs to look at, and were the only ones nobody could.
DRAWER_REASONS = {
    "no_sale": ("cash.nosale", True),
}


class DrawerOpenIn(BaseModel):
    reason: str = "no_sale"
    note: str = ""


@router.post("/drawer/open")
def open_the_drawer(
    body: DrawerOpenIn,
    db: Session = Depends(get_db), user: User = Depends(get_current_user),
    acting: User = Depends(auth.acting_user),
):
    """Write down that the drawer was opened without a sale.

    THE SOFTWARE DOES NOT OPEN THE DRAWER FROM HERE. It cannot: the coil is on
    the back of a receipt printer standing on a counter somewhere, and this
    runs on a server. The till opens it itself, through the printer, and calls
    this so that it was written down — so the order matters, and the till
    calls this FIRST. A drawer that opened with no record is the hole this
    exists to close, and a record with no drawer behind it is merely untidy.

    WHY ONLY THE OPENINGS THAT ARE NOT SALES. A cash sale opens the drawer too
    and is not recorded here, because it is already recorded: it is a sale,
    with a number, a time, a cashier and a total. Writing a second row for it
    would double every till's busiest fact and bury the eleven openings that
    have nothing behind them, which are the only ones anybody needs to look
    at.
    """
    from ..models import DrawerOpening
    from ..services import permissions

    reason = (body.reason or "no_sale").strip().lower()
    if reason not in DRAWER_REASONS:
        raise HTTPException(
            status_code=400,
            detail=f"'{reason}' is not a reason this till knows for opening "
                   f"the drawer. It knows: "
                   f"{', '.join(sorted(DRAWER_REASONS))}.")
    capability, note_required = DRAWER_REASONS[reason]

    decision = permissions.check(db, user, capability)
    if not decision["allowed"]:
        raise HTTPException(status_code=403, detail=decision["why"])

    note = body.note.strip()[:200]
    if note_required and not note:
        # The point of the record is why. "The drawer came open" is already
        # known from the fact that there is a row; a row with nothing in the
        # note is a tally mark, and a tally mark cannot be asked about.
        raise HTTPException(
            status_code=400,
            detail="Say why the drawer has to come open. A manager reading "
                   "the cash-up sees how many times it did and asks about "
                   "each one, so a line nobody can answer for is worse than "
                   "no line at all.")

    shift = current_open_shift(db, user.id)
    row = DrawerOpening(
        shift_id=shift.id if shift else None,
        branch_id=getattr(shift, "branch_id", None) if shift else None,
        # Whoever pulled it open, which is the whole point of the row.
        user_id=acting.id, reason=reason, note=note, opened=True,
        created_at=datetime.utcnow(),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {
        "id": row.id, "reason": row.reason, "note": row.note,
        # Stated back, because a cashier who has just pressed this should know
        # it carries their name. A control nobody knows about deters nobody.
        "message": (
            f"Recorded against {user.full_name} at "
            f"{row.created_at.strftime('%H:%M')}"
            + (f", till {shift.till_no}." if shift and shift.till_no
               else ".")),
    }


@router.get("/{shift_id}/x-report")
def x_report(shift_id: int, db: Session = Depends(get_db),
             _: User = Depends(get_current_user)):
    """A mid-shift reading. Changes nothing, and can be taken as often as asked.

    A supervisor takes one before relieving a cashier, or when the drawer looks
    wrong and nobody wants to close the shift to find out.
    """
    out = till_report.read(db, shift_id, kind="x")
    if out is None:
        raise HTTPException(404, "There is no shift with that number.")
    return out


@router.get("/{shift_id}/z-report")
def z_report(shift_id: int, db: Session = Depends(get_db),
             _: User = Depends(get_current_user)):
    """The close: the figure the cash in the bag is checked against.

    Readable on an open shift on purpose, because a cashier wants to see what
    the close will say before committing to it — and the report says in words
    that nothing is final until the shift is closed, rather than printing a
    variance against an uncounted drawer.
    """
    out = till_report.read(db, shift_id, kind="z")
    if out is None:
        raise HTTPException(404, "There is no shift with that number.")
    return out


@router.get("/register")
def till_register(
    since: str = "",
    until: str = "",
    branch_id: int = 0,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    """The daily cash book: one row per shop per trading day.

    The sheet this pharmacy already keeps by hand, which is why the columns
    are theirs rather than ours - see `services/till_register`. It is read
    from the counter to answer "what is in the drawer" and from the office to
    answer "what did the week take", so it is one endpoint and the branch
    filter decides which question is being asked.

    The window defaults to the last seven days INCLUDING today, because the
    thing it is opened for is the week just gone.
    """
    from datetime import date as _date

    from ..services import till_register as register

    try:
        end = _date.fromisoformat(until) if until else _date.today()
        start = _date.fromisoformat(since) if since else end - timedelta(days=6)
    except ValueError:
        raise HTTPException(400, "Those dates could not be read.")
    if start > end:
        start, end = end, start
    # A WINDOW SOMEBODY CAN ACTUALLY READ, and a bound on the query behind
    # it. A year of four shops is 1,460 rows and nobody scrolls that; the
    # reports module is where a year belongs.
    if (end - start).days > 184:
        raise HTTPException(
            400, "That is more than six months. Narrow the dates, or use "
                 "Reports for a longer run.")
    out = register.book(db, since=start, until=end, branch_id=branch_id)
    out["since"] = start.isoformat()
    out["until"] = end.isoformat()
    return out
