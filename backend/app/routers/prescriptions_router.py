from datetime import date, datetime, timedelta

from fastapi import APIRouter, Body, Depends, Header, HTTPException
from sqlalchemy.orm import Session, joinedload, selectinload

from .. import audit, auth, helpers, schedule_policy, schemas

#: Which capability each dispensing route needs.
#:
#: Routes are stable across jurisdiction packs — otc, prescription, controlled,
#: prohibited — while the schedules behind them are not, which is why this keys
#: on the route rather than on a schedule number.
#:
#: `prohibited` is absent on purpose: it is refused above this check for
#: everybody, including an administrator, and giving it a capability would imply
#: somewhere a pharmacy could switch it on.
ROUTE_CAPABILITY = {
    "otc": "dispense.otc",
    "prescription": "dispense.prescription",
    "controlled": "dispense.controlled",
}
from ..auth import get_current_user
from ..config import settings
from ..database import get_db

import logging

log = logging.getLogger("rx5000.dispensing")
from ..models import (
    Branch, Claim, Dispensing, Patient, Pharmacy, Prescription,
    PrescriptionCapture, PrescriptionItem,
    PriceOverride, Product, Sale, SaleItem, User,
)
# `sig` is imported here, at module level, and not inside one function.
# It was imported inside the shorthand-expansion endpoint only, while three
# other places in this file called `sig.expand(...)` — including
# `create_prescription`, which is the first step of every dispensing. Every
# attempt to create a prescription raised NameError and returned 500. A local
# import satisfies the function it sits in and quietly leaves the rest of the
# module referring to a name that does not exist.
from ..services import stock_at_the_till  # noqa: E402  (the shelf, at billing)
from ..services import (branches, claim_trail, claims_engine, counselling,
                        currency, fefo,
                        holds, messages, paging,
                        permissions, prescription_capture, proppharm, rounding,
                        sale_reading, sig, supply_facts, to_follows)
from ..services import export_name

router = APIRouter(prefix="/api", tags=["prescriptions"])


def _already_spent(db: Session, row, rx_id: int | None) -> bool:
    """Has this authorisation actually been used on something?

    IT IS SPENT WHEN THE MEDICINE WENT OUT, NOT WHEN A LINE WAS CREATED.

    This used to refuse the moment the line it was issued against sat on a
    DIFFERENT script - which is sound against a second line helping itself to
    one approval, and wrong in the case the counter actually hits:

      1. a price is authorised on a line, somebody typing their code for it
      2. the claim is refused by the funder - 161, a biometric link, whatever
      3. the counter presses "Put these on a new script", which is the button
         this product offers them for exactly this
      4. the new script's lines are new rows, the authorisation still points
         at the old ones, and every line comes back "That price authorisation
         has already been used."

    Nothing was used. The old script dispensed nothing, claimed nothing and
    will never be touched again. The approval was spent on a refusal, and the
    dispenser has to fetch a supervisor to type the same code a second time
    with a sick patient at the counter.

    Measured on production, 17 December 2026: 1,925 authorisations are bound
    to a line and 246 of those lines NEVER DISPENSED.

    So the question asked is the one the till has always asked - `pos_router`
    checks `sale_item_id or used_at`, which is a real spend - expressed for a
    script: has the line it was issued against handed medicine over? If it
    has, this is a second line reaching for one approval and is refused. If
    it has not, the approval is still unspent and travels with the dispenser.
    """
    if not row.prescription_item_id:
        return False
    held = db.get(PrescriptionItem, row.prescription_item_id)
    if held is None:
        return False
    # The same line being rewritten - a draft is saved by replacing every
    # item, and a script is temp-saved and then finished.
    if rx_id is not None and held.prescription_id == rx_id:
        return False
    return any((d.quantity or 0) > 0 and getattr(d, "reversed_at", None) is None
               for d in (held.dispensings or []))


def _hand_set_price(db: Session, user: User, override_id, product_id: int,
                    rx_id: int | None = None):
    """Turn "this line was authorised at another price" into the price itself.

    The browser quotes a record id, never a figure. The figure is read off the
    row that was written when somebody's code was accepted, which is the whole
    reason the code was asked for: a client free to name its own price has
    walked round the password rather than through it.

    Refuses somebody else's authorisation, an authorisation for a different
    medicine, and one already spent on somebody else's line — the three ways a
    single approval could otherwise be turned into a standing discount.

    It does *not* refuse the line it is already on. A draft is saved by
    replacing every item, and the same script is temp-saved and then finished, so
    a strictly single-use rule would have made Temp Save destroy the price it had
    just been given a password for.
    """
    if not override_id:
        return None, None
    row = db.get(PriceOverride, int(override_id))
    if row is None:
        raise HTTPException(status_code=404,
                            detail="That price authorisation could not be found.")
    # Prices and claim amounts share this table because they are the same act,
    # signed for the same way. They are not the same number: reading a claim
    # authorisation as a price would charge the patient what the scheme was
    # going to be asked for.
    if (row.kind or "price") != "price":
        raise HTTPException(status_code=400,
                            detail="That authorisation was for a claim amount, not a price.")
    if row.requested_by_id != user.id:
        raise HTTPException(status_code=403,
                            detail="That price authorisation was issued to somebody else.")
    if row.product_id != product_id:
        raise HTTPException(
            status_code=400,
            detail="That price authorisation was given for a different medicine.")
    if _already_spent(db, row, rx_id):
        raise HTTPException(
            status_code=409,
            detail="That price authorisation was already used on a line that "
                   "has been dispensed.")
    return row, float(row.now)


def _hand_set_claim(db: Session, user, override_id, product_id: int,
                    rx_id: int | None = None):
    """Turn "this line's claim was authorised" into the figure itself.

    The same rules the price beside it applies, for the same reasons: somebody
    else's authorisation, one given for a different medicine, and one already
    spent are the three ways a single approval becomes a standing one.
    """
    if not override_id:
        return None, None
    row = db.get(PriceOverride, int(override_id))
    if row is None:
        raise HTTPException(status_code=404,
                            detail="That claim authorisation could not be found.")
    if (row.kind or "price") != "claim":
        raise HTTPException(status_code=400,
                            detail="That authorisation was for a price, not a claim amount.")
    if row.requested_by_id != user.id:
        raise HTTPException(status_code=403,
                            detail="That claim authorisation was issued to somebody else.")
    if row.product_id != product_id:
        raise HTTPException(
            status_code=400,
            detail="That claim authorisation was given for a different medicine.")
    if _already_spent(db, row, rx_id):
        raise HTTPException(
            status_code=409,
            detail="That claim authorisation was already used on a line that "
                   "has been dispensed.")
    return row, float(row.now)


@router.post("/prescriptions/{rx_id}/items/{item_id}/claim")
def set_a_line_claim(rx_id: int, item_id: int,
                     claim_override_id: int = Body(..., embed=True),
                     db: Session = Depends(get_db),
                     user: User = Depends(get_current_user)):
    """Put an authorised claim amount onto a line already on the server.

    The same gap the price had: a script fetched off the worklist is dispensed
    as itself, so a claim set on one of its lines had nowhere to go.
    """
    rx = db.get(Prescription, rx_id)
    if not rx:
        raise HTTPException(status_code=404, detail="Prescription not found")
    line = db.get(PrescriptionItem, item_id)
    if not line or line.prescription_id != rx.id:
        raise HTTPException(status_code=404, detail="That line is not on this script.")
    if rx.status in ("cancelled", "dispensed"):
        raise HTTPException(
            status_code=400,
            detail=f"This script is {rx.status}. Its claim is what it was dispensed at.")

    authorised, amount = _hand_set_claim(db, user, claim_override_id,
                                         line.product_id, rx_id=rx.id)
    line.claim_override = amount
    if authorised:
        authorised.prescription_item_id = line.id
        authorised.used_at = datetime.utcnow()
    db.commit()
    return {"ok": True, "item_id": line.id, "claim": amount}


@router.post("/prescriptions/{rx_id}/items/{item_id}/price")
def set_a_line_price(rx_id: int, item_id: int,
                     price_override_id: int = Body(..., embed=True),
                     db: Session = Depends(get_db),
                     user: User = Depends(get_current_user)):
    """Put an authorised price onto a line that is already on the server.

    A script waiting on the worklist is dispensed *as itself* — the screen does
    not re-create it, it fetches it — so a price set on one of its lines had
    nowhere to go and was silently dropped at Finish. The patient was quoted one
    figure on screen and charged another at the till, which is the worst
    possible way for this to fail.

    The authorisation is checked here exactly as it is on capture. Nothing about
    a line already existing makes it cheaper to change its price.
    """
    rx = db.get(Prescription, rx_id)
    if not rx:
        raise HTTPException(status_code=404, detail="Prescription not found")
    line = db.get(PrescriptionItem, item_id)
    if not line or line.prescription_id != rx.id:
        raise HTTPException(status_code=404, detail="That line is not on this script.")
    if rx.status in ("cancelled", "dispensed"):
        raise HTTPException(
            status_code=400,
            detail=f"This script is {rx.status}. Its prices are what it was dispensed at.")

    authorised, hand_set = _hand_set_price(db, user, price_override_id,
                                           line.product_id, rx_id=rx.id)
    line.unit_price_override = hand_set
    if authorised:
        authorised.prescription_item_id = line.id
        authorised.used_at = datetime.utcnow()
    db.commit()
    return {"ok": True, "item_id": line.id, "unit_price": hand_set}


def _rx_loaded(query):
    """Load everything `PrescriptionOut` serialises, in a fixed few queries.

    The schema reaches for the patient, the prescriber, every item and every
    item's product. Left lazy that is four round trips per script — a hundred
    scripts became a hundred and fifty-five queries, which on a laptop is
    milliseconds and against a hosted database is sixteen seconds.

    `selectinload` for the items rather than `joinedload`: items are a
    collection, and a joined load with LIMIT applies the limit to the joined
    rows, so a script with three items would eat three of the hundred.
    """
    return query.options(
        joinedload(Prescription.patient),
        joinedload(Prescription.doctor),
        selectinload(Prescription.items).joinedload(PrescriptionItem.product),
        # WHAT HAS GONE OUT, in ONE more query for the whole page rather than
        # one per line. `PrescriptionItemOut.dispensings` is read by every
        # screen that corrects a script; left to the lazy loader it is the
        # N+1 this function exists to prevent.
        selectinload(Prescription.items)
        .selectinload(PrescriptionItem.dispensings),
    )


@router.get("/prescriptions", response_model=list[schemas.PrescriptionOut])
def list_prescriptions(
    patient_id: int | None = None,
    q: str = "",
    limit: int = 100,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Scripts, newest first, optionally searched by number, patient or prescriber.

    `q` was not a parameter here, and FastAPI drops a query string it does not
    declare. So a caller asking for `?q=RX260900123&limit=1` was not told the
    search was ignored: it got the single most recent script in the pharmacy,
    which looks exactly like a successful lookup.

    The Alter-a-script screen was that caller. Typing any number at all opened
    whatever had been captured last, and a correction typed there was applied to
    the wrong prescription — with a reason, a name and an audit entry attached
    to it, so it read afterwards as a deliberate edit of a script nobody had
    meant to touch.
    """
    if q.strip():
        from ..services import scripts

        return (scripts.search(db, q=q)
                .order_by(Prescription.created_at.desc()).limit(limit).all())
    query = _rx_loaded(db.query(Prescription))
    if patient_id:
        query = query.filter(Prescription.patient_id == patient_id)
    return query.order_by(Prescription.created_at.desc()).limit(limit).all()



@router.post("/claim-estimate")
def claim_estimate(patient_id: int | None = Body(default=None),
                   items: list[dict] = Body(default=[]),
                   medical_aid_id: int | None = Body(default=None),
                   member_number: str = Body(default=""),
                   db: Session = Depends(get_db),
                   _: User = Depends(get_current_user)):
    """What the scheme will carry and what the patient will owe, before dispensing.

    Asked while the script is being built, so the dispenser can hand over the
    bag and say "that is four dollars at the till" instead of the till operator
    discovering it in front of a queue.

    It calls the same rule the adjudication calls. Two implementations of "what
    does the scheme cover" would disagree eventually, and the day they disagreed
    somebody would be asked for the wrong amount.
    """
    patient = db.get(Patient, patient_id) if patient_id else None

    def _figure(line: dict, key: str) -> float | None:
        """A price or a claim the dispenser set by hand, or None for neither.

        Read defensively because it arrives from a browser: a blank field, a
        word, or a negative comes back as None and the line is priced off the
        shelf, which is what every line without one does anyway.
        """
        raw = line.get(key)
        if raw in (None, ""):
            return None
        try:
            value = float(raw)
        except (TypeError, ValueError):
            return None
        return value if value >= 0 else None

    rows = []
    for line in items:
        product = db.get(Product, int(line.get("product_id") or 0))
        if product:
            # The hand set price and the hand set claim travel with the line.
            # They used to be dropped here, so this endpoint answered with the
            # catalogue's price while the row on the screen showed an
            # authorised one and the sale charged it. See claims_engine.estimate.
            # `no_claim` travels with the line for the same reason the two
            # figures above it do: the console is showing a split that the
            # dispenser is about to agree with the patient, and an estimate
            # that claims a line the dispensing will not claim is a figure
            # read out loud and then contradicted at the till.
            rows.append((product, int(line.get("quantity") or 1),
                         _figure(line, "unit_price"), _figure(line, "claim"),
                         bool(line.get("no_claim"))))
    # The scheme and member number chosen in Finish, where they are not (yet) on
    # the patient's record: a card shown at the counter. Estimated against them
    # without saving anything — the record is only changed when the script is
    # actually dispensed on that claim.
    if medical_aid_id:
        from ..models import MedicalAid
        from ..services import claim_switch
        scheme = db.get(MedicalAid, medical_aid_id)
        if scheme:
            # FROM NO RECORD, BUT WITH EVERY FACT PRESENT. An estimate is
            # priced by `currency.for_a_patient`, which asks `named_fund`
            # what the claim would really be sent to.
            patient = claim_switch.a_member(
                None, medical_aid_id=scheme.id, medical_aid=scheme,
                medical_aid_number=(member_number or "").strip())

    out = claims_engine.estimate(db, patient, rows)

    # AND WHETHER ANY OF IT WILL REACH A FUNDER, ASKED BEFORE THE BAG GOES.
    #
    # This endpoint answered "the scheme carries 48.47 and the patient owes
    # 14.53" for a scheme whose claim could not be sent to anybody, because it
    # estimates the SCHEME'S TERMS and never asked whether there was a route.
    # The pharmacist found out afterwards, from a claim that had stayed here,
    # with the medicine already handed over - and every reason it stays here is
    # a fact about this pharmacy's own setup that was true before the patient
    # walked in: no NH263 fund code on the scheme, the fund held in another
    # currency, no adapter for the switch, a funder pointed at the simulator.
    #
    # Decided by `claim_switch.route_in`, which is what the claim itself will
    # ask. A second opinion here would eventually disagree with the one that
    # counts, and the day it did somebody would be told the claim had gone.
    going = None
    if patient is not None and getattr(patient, "medical_aid_id", None):
        from ..services import claim_switch

        # THE SAME SOURCE AS THE CLAIM ITSELF, which is the whole point of the
        # paragraph above. This read the scheme row's own `currency_code`,
        # which is a label on the pharmacy's record of the scheme; `route`
        # matches against the FUNDER's currency, which is NH263's. The two
        # disagree wherever a scheme was entered by hand - and when they do,
        # this note tells a dispenser the claim will not reach a funder while
        # the claim quietly goes, or the reverse.
        going = claim_switch.route_in(
            db, patient, currency.for_a_patient(db, patient))

    # AND WHAT MONEY THE FUND SETTLES IN, WITH THE RATE OUT TO THE TILL.
    #
    # For a MANUAL claim the console has to do arithmetic the server normally
    # owns: the dispenser types what the funder allowed, which is in the
    # fund's money, and the figure beside it has to be the shortfall the till
    # will take, which is in the shop's. Asked for as "the top right numbers
    # will be talking about the amount paid and the shortfall in real time as
    # we update", so it cannot wait for a round trip per keystroke.
    #
    # FROM `currency.for_a_claim`, which is the same call `record_by_hand`
    # uses to convert it for real. A second opinion in the browser would
    # disagree with the server eventually, and the day it did, the figure
    # read out to the patient and the figure the till asked for would differ.
    # The server's answer still decides what is stored; this is only so the
    # screen can show the same thing before it gets there.
    fund_code, fund_rate = "", 1.0
    money_is_theirs, money_said = True, ""
    if patient is not None and getattr(patient, "medical_aid_id", None):
        fund_code, fund_rate = currency.for_a_claim(db, patient)
        # AND WHOSE WORD THAT RATE IS.
        #
        # The two fields above are enough to DO the conversion and not
        # enough to judge it. Multiplying a USD 45.00 script into ZWG
        # 1,575.00 is the largest single act this software performs on a
        # figure, and it is performed on whichever fund the claim is routed
        # to - which, for 442 of this pharmacy's 5,482 insured patients, is
        # a fund the funder has never been asked about and has never named.
        # Measured the same day: the number of converted claims here resting
        # on a fund the funder DID name is nought.
        #
        # So the console is told who said it. Not to stop the claim - the
        # figure is usually right - but so that nobody meets it for the
        # first time on a remittance.
        money_is_theirs, money_said = currency.whose_word_the_money_is(
            db, patient)

    return out | {
        "will_reach_funder": bool(going.usable) if going is not None else None,
        # The sentence names the field to fix. Empty where the claim will go,
        # and None where there is no scheme at all - a cash sale asks nobody
        # anything and there is nothing wrong with that.
        "routing_said": (going.said if going is not None and not going.usable
                         else ""),
        "fund_currency": fund_code,
        "fund_rate": fund_rate,
        "base_currency": currency.base_code(),
        # True where the funder named this fund, or where their register
        # leaves no choice. False only where WE chose it and the claim is
        # converted on that choice.
        "money_is_theirs": money_is_theirs,
        # Empty whenever there is nothing to say, which is the overwhelming
        # majority - a claim at par, a fund they named, a one-fund society.
        "money_said": money_said,
        # AND WHAT THE FUND IS ACTUALLY CALLED.
        #
        # The console named the claim after the MEDICAL AID ROW on the
        # patient - "FIRST MUTUAL HEALTH ZWG" - while the claim is routed by
        # `funder_fund_code` to whatever fund the funder's platform named for
        # that membership. On one accepted claim that was FMGUZW, FMH GOLD
        # USD, and the funder said so themselves in message 401: "do not
        # submit a paper claim to FMH Gold USD for this claim". The screen
        # said ZWG, the money was USD, and it was read as the system picking
        # the wrong funder.
        #
        # It is not picking the wrong one. It was NAMING the wrong one. The
        # patient cannot simply be moved to the matching aid row either,
        # because two aids on this register hold FMGUZW - see
        # `a-second-row-can-share-a-fund-code`. So the claim says which fund
        # it reaches, and the aid row stays the patient's own record of who
        # they are with.
        "fund_name": (getattr(going.funder, "name", "") or ""
                      if going is not None and going.usable else ""),
    }


# ---------------------------------------------------------------------------
# The script table
#
# Every script the pharmacy holds, searchable by the number on it. See
# services/scripts.py for why there was no such screen and what a script ID is.
# ---------------------------------------------------------------------------

# Registered above /prescriptions/{rx_id}, which would otherwise match "table"
# as an id and answer 422 to a perfectly good request.
@router.get("/prescriptions/table")
def script_table(q: str = "", status: str = "", patient_id: int = 0,
                 doctor_id: int = 0, days: int = 0, altered_only: bool = False,
                 page: int = 1, per_page: int = paging.DEFAULT_PER_PAGE,
                 db: Session = Depends(get_db),
                 _: User = Depends(get_current_user)):
    """Scripts, newest first, searched by number, patient, ID or prescriber."""
    from ..services import scripts

    query = scripts.search(db, q=q, status=status, patient_id=patient_id,
                           doctor_id=doctor_id, days=days,
                           altered_only=altered_only)
    result = paging.page(query, page=page, per_page=per_page)
    return {**result.envelope(), "items": scripts.rows(db, result.items)}


# ---- holds (services/holds.py) ----------------------------------------------
# The clearing route is registered here, above every /prescriptions/{rx_id}
# route, so "holds" is never read as a script id.
@router.post("/prescriptions/holds/{hold_id}/clear")
def clear_hold(hold_id: int, note: str = Body(default="", embed=True),
               db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Release a held script. A pharmacist or a manager."""
    from ..models import PrescriptionHold

    hold = db.get(PrescriptionHold, hold_id)
    if not hold:
        raise HTTPException(status_code=404, detail="That hold was not found.")
    try:
        holds.clear(db, hold=hold, note=note, user=user)
    except holds.HoldError as exc:
        status = 400 if holds.may_clear(db, user) else 403
        raise HTTPException(status_code=status, detail=str(exc)) from exc
    db.commit()
    return holds.summarise(db, hold)


@router.get("/prescriptions/holds/reasons")
def hold_reasons():
    """The reason codes, in the order they are offered."""
    return [{"code": code, "label": label} for code, label in holds.REASONS.items()]


# Registered above /prescriptions/{rx_id} for the same reason as the one above:
# it would otherwise match "next-number" as an id and answer 422.
@router.get("/prescriptions/next-number")
def next_script_number(db: Session = Depends(get_db),
                       _: User = Depends(get_current_user)):
    """The number the next script will take, so the screen can show it on open.

    A prediction, not a reservation. Nothing is written and nothing is held:
    this reads the highest number issued this month and walks to the first free
    one, which is exactly what the capture does when it writes. Two tills
    asking at the same moment are told the same number, and whichever dispenses
    first takes it — so the screen presents it as the number this script will
    be given, not one it already owns.

    Reserving would be the alternative and it is worse: every script started
    and abandoned would burn a number, and a hole in a numbered register is
    precisely what an inspector asks about. See `helpers.next_number` for why
    counting rows is wrong.
    """
    return {"number": helpers.next_number(db, Prescription, "RX", "rx_number")}


@router.get("/prescriptions/{rx_id}/full")
def script_detail(rx_id: int, db: Session = Depends(get_db),
                  _: User = Depends(get_current_user)):
    """One script: its lines, what has been dispensed, and every alteration.

    A separate path from `/prescriptions/{rx_id}`, which answers the capture
    shape the dispensing screen expects. Changing that one to carry the trail
    would put an alteration history on every keystroke of a script being built.
    """
    from ..services import scripts

    rx = db.get(Prescription, rx_id)
    if not rx:
        raise HTTPException(status_code=404, detail="Script not found")
    return scripts.detail(db, rx)


def _prescriber_number(doctor) -> str:
    """The number a funder identifies a prescriber by.

    THE AHFoZ NUMBER, AND THE PRACTICE NUMBER ONLY WHERE THERE IS NO OTHER.

    They come from two registers and are not interchangeable.
    `claim_switch.prescriber` and `nexus_claim._referring` have sent the AHFoZ
    number on the wire since the switch first worked - `Doctor.ahfoz_number`
    says why in a comment older than the switch, "a claim for a script written
    by a prescriber the funder cannot identify is rejected" - while the paper
    claim form and the dispensing record were still printing the practice
    number beside it.

    One helper rather than the same expression in three files, because the
    three are the same question and the half that drifts is the half nobody
    looks at.
    """
    if doctor is None:
        return ""
    return ((getattr(doctor, "ahfoz_number", "") or "").strip()
            or (getattr(doctor, "practice_number", "") or "").strip())


def _default_icd10(db: Session) -> str:
    """The pharmacy's default diagnosis code, if it set one.

    Read per call rather than cached, because a setting that needs a restart to
    take effect is a setting people believe is broken.
    """
    try:
        from .settings_router import get_value

        return str(get_value(db, "dispensing.default_icd10") or "").strip().upper()
    except Exception:
        # A missing or unreadable setting must never stop a script being
        # captured. No default simply means the field stays blank.
        return ""


@router.post("/prescriptions", response_model=schemas.PrescriptionOut)
def create_prescription(
    body: schemas.PrescriptionCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    # A draft may legitimately be empty: a pharmacist often opens a script for a
    # patient before they have read the prescriber's handwriting. The check that
    # matters happens at finalise, when it becomes something that can be
    # dispensed.
    if not body.items and not getattr(body, "draft", False):
        raise HTTPException(status_code=400, detail="Prescription needs at least one item")
    if not db.get(Patient, body.patient_id):
        raise HTTPException(status_code=404, detail="Patient not found")

    draft = bool(getattr(body, "draft", False))
    if not draft and not body.doctor_id:
        raise HTTPException(status_code=400,
                            detail="A finalised script needs a prescriber.")
    rx = Prescription(
        # A draft takes no Rx number: the register is a numbered sequence, and a
        # number burnt on an abandoned capture leaves a gap somebody has to
        # explain. It gets one when it becomes real.
        rx_number=None if draft else helpers.next_number(db, Prescription, "RX", "rx_number"),
        draft_ref=(f"DRAFT{datetime.utcnow():%y%m%d%H%M%S}" if draft else ""),
        status="draft" if draft else "active",
        started_by_id=user.id,
        finalised_at=None if draft else datetime.utcnow(),
        patient_id=body.patient_id,
        doctor_id=body.doctor_id,
        date_prescribed=body.date_prescribed or date.today(),
        notes=body.notes,
    )
    db.add(rx)
    db.flush()
    # The whole script's products in one query.
    on_script = {p.id: p for p in db.query(Product)
                 .filter(Product.id.in_([i.product_id for i in body.items])).all()}
    for item in body.items:
        product = on_script.get(item.product_id)
        if not product:
            raise HTTPException(status_code=404, detail=f"Product {item.product_id} not found")
        policy = schedule_policy.policy_for(product.schedule)
        if policy.route == "prohibited":
            raise HTTPException(
                status_code=400,
                detail=f"{product.name} is {schedule_policy.code_for(product.schedule)} "
                       "and cannot be prescribed here.",
            )
        # repeats are capped by what the schedule legally allows
        repeats = schedule_policy.effective_max_repeats(product.schedule, item.repeats_allowed)
        claim_ok, claim_set = _hand_set_claim(db, user, item.claim_override_id,
                                              item.product_id)
        authorised, hand_set = _hand_set_price(db, user, item.price_override_id,
                                               item.product_id)
        line = PrescriptionItem(
            prescription_id=rx.id,
            product_id=item.product_id,
            dosage_instructions=sig.expand(db, item.dosage_instructions, user_id=user.id,
                          branch_id=getattr(user, "branch_id", None)),
            quantity=item.quantity,
            repeats_allowed=repeats,
            repeat_interval_days=item.repeat_interval_days,
            auto_refill=item.auto_refill and repeats > 0,
            # Falls back to the pharmacy's default where the line carries
            # none, so a dispenser corrects one field rather than typing
            # the same code all day. Blank by default: a pharmacy that
            # wants every diagnosis deliberate leaves the setting empty.
            icd10_code=((item.icd10_code or "").strip().upper()
                        or _default_icd10(db)),
            supply_days=item.supply_days,
            no_claim=item.no_claim,
            not_dispensed=item.not_dispensed,
            unit_price_override=hand_set,
            claim_override=claim_set,
        )
        db.add(line)
        if authorised or claim_ok or item.components:
            # Flushed so the override can point at the line it paid for. Without
            # the id the trail says a price was approved and not which line it
            # reached, which is the question that gets asked. The ingredients
            # need the id for the same reason.
            db.flush()
            for stamped in (authorised, claim_ok):
                if stamped is not None:
                    stamped.prescription_item_id = line.id
                    stamped.used_at = datetime.utcnow()
            _bill_as_components(db, line, item.components, user)
    db.commit()
    db.refresh(rx)
    return rx


def _bill_as_components(db: Session, line, wanted, user) -> None:
    """Record what this line goes to the funder as, where it is not itself.

    ONE HELPER BECAUSE THERE ARE TWO CALLERS. A script is built on one path
    and edited on another, and the two blocks that create a `PrescriptionItem`
    are already near-identical copies. A third near-identical copy is a thing
    that gets fixed in one place, and the half that keeps the old behaviour is
    the half nobody runs until a pharmacy does.

    The line must already be flushed: these rows point at its id.
    """
    from ..models import ClaimComponent

    # Always clears first. On the edit path the line is new, so there is
    # nothing to clear; on a path where it is not, billing a line as itself
    # again has to be possible, and an empty list is how that is said.
    (db.query(ClaimComponent)
       .filter(ClaimComponent.prescription_item_id == line.id)
       .delete(synchronize_session=False))
    for position, part in enumerate(wanted or [], start=1):
        if not part.product_id or part.product_id == line.product_id:
            # A medicine cannot be one of its own ingredients: the claim would
            # carry the parent's code, which is the code the funder does not
            # have and the reason the line is being split at all.
            continue
        db.add(ClaimComponent(
            prescription_item_id=line.id, product_id=part.product_id,
            quantity=float(part.quantity or 0.0),
            amount=round(float(part.amount or 0.0), 2),
            position=position,
            created_by_id=getattr(user, "id", None)))


@router.get("/prescriptions/{rx_id}", response_model=schemas.PrescriptionOut)
def get_prescription(rx_id: int, db: Session = Depends(get_db),
                     user: User = Depends(get_current_user)):
    """One script, with each line's shelf figure FOR THE BRANCH READING IT.

    WHY THE SHELF FIGURE IS ATTACHED HERE AT ALL.

        "why do i keep seeing this error in the [Pay & Dispense] modal
         [3 lines want more than the shelf holds] ... its happening even
         when the stock is there"

    Every product on this script came back as a plain `ProductOut` off the
    ORM, so `here` was null on all of them - and the dispensary console, given
    no branch figure, fell back to `Product.quantity_on_hand`, which is the
    WHOLE PHARMACY across every branch. ELTROXIN 50MCG reads 870 that way and
    Central Ave holds 15 of them. So the table said 870, the Finish check said
    15, and the dispenser was told a shelf they were looking at was short.

    The medicine search has sent `here` for weeks (see
    `dispensing_router._stock_here`, and the note there about the group total
    telling a dispenser there was plenty). A script loaded with `?rx=` never
    went through it. Two ways into the same console, one of them honest.

    Branch-scoped deliberately: the patient is standing at ONE counter, and
    what another shop holds is a transfer, not stock. `stock_check` names the
    other shop, which is the half of the answer this figure cannot carry.
    """
    from .dispensing_router import _branch_of, _stock_here

    rx = db.get(Prescription, rx_id)
    if not rx:
        raise HTTPException(status_code=404, detail="Prescription not found")

    out = schemas.PrescriptionOut.model_validate(rx, from_attributes=True)
    lines = [i for i in (out.items or []) if i.product is not None]
    if lines:
        # One query for the whole script, not one per line: a six-line script
        # on a hosted database is six round trips for a figure that is one.
        shelf = _stock_here(db, [i.product.id for i in lines], _branch_of(db, user))
        for line in lines:
            here, undated = shelf.get(line.product.id, (0, 0))
            line.product.here = here
            line.product.here_undated = undated
    return out


@router.get("/prescriptions/{rx_id}/holds")
def list_holds(rx_id: int, db: Session = Depends(get_db),
               _: User = Depends(get_current_user)):
    """Every hold this script has had, newest first. The open one, if any, first."""
    from ..models import PrescriptionHold

    if not db.get(Prescription, rx_id):
        raise HTTPException(status_code=404, detail="Prescription not found")
    rows = (db.query(PrescriptionHold)
            .filter(PrescriptionHold.prescription_id == rx_id)
            .order_by(PrescriptionHold.placed_at.desc()).all())
    return [holds.summarise(db, h) for h in rows]


@router.post("/prescriptions/{rx_id}/holds")
def place_hold(rx_id: int, reason_code: str = Body(...), note: str = Body(default=""),
               db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Put a script down, with the reason, until somebody releases it."""
    rx = db.get(Prescription, rx_id)
    if not rx:
        raise HTTPException(status_code=404, detail="Prescription not found")
    if rx.status == "draft":
        raise HTTPException(status_code=400, detail=(
            f"{rx.draft_ref or 'This script'} is still being captured. Save it for later "
            "instead. A hold is for a script that could otherwise be dispensed."))
    try:
        hold = holds.place(db, prescription=rx, reason_code=reason_code, note=note, user=user)
    except holds.HoldError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.commit()
    return holds.summarise(db, hold)


@router.post("/prescriptions/{rx_id}/cancel")
def cancel_script(rx_id: int, reason: str = Body(..., embed=True),
                  db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Take a script that was never dispensed off the worklist, with the reason."""
    from ..services import script_cancel

    rx = db.get(Prescription, rx_id)
    if not rx:
        raise HTTPException(status_code=404, detail="Prescription not found")
    try:
        script_cancel.cancel(db, rx=rx, reason=reason, user=user)
    except script_cancel.CancelError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    db.commit()
    return {"id": rx.id, "rx_number": rx.rx_number, "status": rx.status}


#: What a dispenser may record as the agreed way of paying. The till's own
#: list, so the note the cashier reads is in the words their own screen uses,
#: and an unknown value is dropped rather than stored - a sale carrying
#: "visa_maybe" would be a note nobody can act on and a column nobody can
#: group by.
# "account" is a way a bill gets settled like any other here: somebody
# else pays it, later. It is still only an INTENT - the till records what
# actually happened - but it is the one intent that also decides who the
# bill belongs to, which is why a sale carries the account as well.
AGREED_PAYMENTS = ("cash", "card", "mobile_money", "medical_aid",
                   "account")


def _billed_to(db: Session, account_id):
    """Which account this bag is billed to. One rule, not two.

    Borrowed from the till rather than written again: an account good
    enough to charge at one counter and not at the other is a difference
    nobody would ever find on purpose.
    """
    from .pos_router import _billed_to as checked
    return checked(db, account_id)


def _agreed(value: str) -> str:
    value = (value or "").strip().lower()
    return value if value in AGREED_PAYMENTS else ""


@router.post("/prescriptions/{rx_id}/dispense", response_model=schemas.SaleOut)
def dispense(
    rx_id: int,
    body: schemas.DispenseRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    acting: User = Depends(auth.acting_user),
    x_step_up: str = Header(default=""),
):
    """Dispense selected script items, and keep the attempt if it is refused.

    EVERY REFUSAL IN HERE USED TO VANISH. There are some thirty of them below -
    a spent repeat, a pack that is not that medicine, a hold somebody placed, a
    scheme with no member number, a shelf with less on it than the script asks
    for - and each raised a sentence onto one screen and left nothing behind.
    The script went back to the worklist looking untouched, the next dispenser
    tried the same thing, and "what keeps failing here" was unanswerable.

    So the whole of it is wrapped once, at the only place every path out of it
    passes through, rather than thirty `record` calls that the thirty-first
    refusal would not have. See `services/dispense_attempts.py` for why the row
    is written on its own session.
    """
    from ..services import (already_at_the_till, correcting_the_bag,
                            dispense_attempts)

    # A CORRECTION IS THE THIRD ANSWER, AND THERE USED TO BE ONLY TWO.
    #
    # `already_at_the_till` knows a duplicate press from a further supply.
    # A script sent again from Alter is neither: it is the same bag with the
    # money and the medicine put right. Falling into either answer was
    # wrong, and WHICH it fell into depended on a stopwatch - inside two
    # minutes the standing sale came back untouched, so the till collected
    # 180.00 for 720.00 of medicine; after two minutes the dispenser was
    # asked, said yes, and got two pending sales against one script line
    # with the shelf down fifty units for a patient owed forty. Both
    # reproduced on 1 January 2027; see `services/correcting_the_bag.py`.
    #
    # So the bag being corrected is superseded FIRST - stock back, bill
    # rewritten, dispensings gone - and the ordinary dispense below then
    # produces one sale carrying the corrected figures. It refuses, naming
    # the way out, where the money has been taken, where the controlled
    # register holds the line, or where a funder still holds the claim.
    superseded = None
    if getattr(body, "altering", False):
        standing = correcting_the_bag.standing_bag(
            db, getattr(body, "item_ids", []) or [])
        if standing is not None:
            from ..models import PrescriptionItem
            lines = (db.query(PrescriptionItem)
                     .filter(PrescriptionItem.prescription_id == rx_id,
                             PrescriptionItem.id.in_(
                                 [int(i) for i in
                                  (getattr(body, "item_ids", []) or []) if i]))
                     .all())
            try:
                superseded = correcting_the_bag.supersede(
                    db, db.get(Prescription, rx_id), lines, standing,
                    user=user, reason="corrected and sent again")
                db.commit()
            except HTTPException:
                db.rollback()
                raise

    # THE SAME BAG, SENT TWICE. Checked before anything moves, because what
    # this route does cannot be undone by returning early from the middle of
    # it: it takes stock off the shelf, writes a register entry for a
    # controlled medicine, spends a repeat and can raise a claim.
    #
    # Measured on the live estate: 11 pairs of look-alike sales sat on the
    # awaiting-payment list, 10 of them from one person pressing twice, and
    # KUSANGAYA TSITSI had THREE copies 1.8 and 1.3 seconds apart. See
    # `services/already_at_the_till.py` for the bands and why there are two
    # answers rather than one.
    #
    # NOT ON A CORRECTION. The bag it would have found has just been
    # superseded above, and a correction that reached this check would be
    # asked to confirm it is "a further supply" - which is precisely the
    # question that produced the duplicates.
    if not getattr(body, "send_anyway", False) and superseded is None \
            and not getattr(body, "altering", False):
        standing = already_at_the_till.waiting_for(
            db, getattr(body, "item_ids", []) or [])
        if standing is not None:
            if already_at_the_till.is_the_same_press(standing):
                # IDEMPOTENT, NOT REFUSED. A press arriving twice wants the
                # result of the first one, exactly as `pos_router` does with
                # a repeated `client_ref`: "from the till's point of view the
                # request succeeded and it needs the result".
                return standing
            # Older than that, so it may be a real further supply. Said, with
            # the sale named, and overrulable - a wall here would send
            # somebody looking for a way round it.
            raise HTTPException(status_code=409,
                                detail=already_at_the_till.said(standing))

    try:
        made = _dispense(rx_id, body, db, user, x_step_up, acting)
        if superseded is not None and made is not None:
            # WHAT WAS PUT RIGHT, SAID TO THE SCREEN. The counter has to know
            # the earlier bag is gone, or they go looking for it on the
            # awaiting-payment list. Set as an attribute rather than a key:
            # `_dispense` hands back the Sale itself and `SaleOut` reads it
            # off the object.
            try:
                made.superseded = superseded
            except Exception:                              # noqa: BLE001
                pass
        return made
    except HTTPException as exc:
        # A refusal has usually left the transaction dirty - rows were built
        # before the check that said no - and the row below is written on its
        # own session either way, so this only makes sure nothing half-built
        # is sitting on this one.
        db.rollback()
        dispense_attempts.record(
            rx_id=rx_id, item_ids=getattr(body, "item_ids", []), user=user,
            detail=exc.detail, status_code=exc.status_code)
        raise
    except Exception as exc:  # noqa: BLE001 - re-raised immediately
        db.rollback()
        # A fault, not a refusal: whatever the person was shown, what is worth
        # keeping is the exception itself, because the next question will be
        # "what broke" rather than "what rule stopped me".
        dispense_attempts.record(
            rx_id=rx_id, item_ids=getattr(body, "item_ids", []), user=user,
            detail=f"{type(exc).__name__}: {exc}", status_code=500)
        raise


def _dispense(
    rx_id: int,
    body: schemas.DispenseRequest,
    db: Session,
    user: User,
    x_step_up: str,
    #: Who is standing at the keyboard. `user` still owns the session and the
    #: drawer; this is who the dispensing is recorded against. Defaulted so a
    #: caller that has not been given one behaves as it always did.
    acting: User | None = None,
):
    """Dispense selected script items: stock out, register entries for S5/S6,
    repeat tracking, and a pending sale handed over to the POS for payment."""
    # One dispensing of a script at a time. Pressed from two terminals at once,
    # both requests found no dispensing yet and both went out. Taken before the
    # script is read, so what is read below is what the other request committed.
    from .. import concurrency
    # Whoever is standing at the keyboard. Defaulted to the session for the
    # paths and tests that call this without one, which is what it has always
    # meant: before the acting person existed, the two were the same.
    acting = acting or user
    concurrency.serialise(db, f"dispense:{rx_id}")
    rx = db.get(Prescription, rx_id)
    if rx and rx.status == "draft":
        raise HTTPException(
            status_code=400,
            detail=f"{rx.draft_ref} is an N-Repeat. Finish capturing it "
                   "before dispensing. It has no Rx number yet and cannot be "
                   "entered in the register.")
    if not rx:
        raise HTTPException(status_code=404, detail="Prescription not found")
    # Cancelled means it does not go out — reached by a link, an old tab, or a
    # screen opened before somebody cancelled it.
    if rx.status == "cancelled":
        raise HTTPException(status_code=400, detail=(
            f"{rx.rx_number or 'This script'} was cancelled and cannot be dispensed. "
            "Capture a new script if it is needed after all."))

    # A held script does not go out, whatever the screen that sent this thinks.
    # Somebody stopped it for a reason, and releasing it is a decision about
    # that reason, not a side effect of pressing Dispense.
    held = holds.open_hold(db, rx.id)
    if held:
        summary = holds.summarise(db, held)
        raise HTTPException(status_code=409, detail=(
            f"{rx.rx_number or 'This script'} is on hold. {summary['reason'].lower()}"
            + (f", placed by {summary['placed_by']}" if summary["placed_by"] else "")
            + ". A pharmacist or a manager clears the hold before it can be dispensed."))

    items = [i for i in rx.items if i.id in body.item_ids]
    if not items:
        raise HTTPException(status_code=400, detail="No valid items selected")

    # WHICH LINES ARE GOING TO THE FUNDER, SETTLED BEFORE ANYTHING IS PRICED.
    #
    # Here rather than next to the claim, because everything between reads
    # these flags: the sale's lines, `claims_engine.claimable_lines`, the
    # amount the till will be asked for. Deciding it halfway down would price
    # the script one way and claim it another.
    #
    # `None` leaves the rows alone - see `DispenseRequest.not_on_aid` for why
    # that is not the same as an empty list, and why an older desktop build
    # must not be able to un-mark a line somebody marked cash.
    if body.not_on_aid is not None:
        off_the_aid = {int(i) for i in body.not_on_aid}
        moved = False
        for item in items:
            want = item.id in off_the_aid
            if bool(item.no_claim) != want:
                item.no_claim = want
                moved = True
        # WRITTEN NOW, NOT LEFT PENDING, and this cost a measurement to find.
        #
        # The session is `autoflush=False`, so an attribute set and not flushed
        # is invisible to every query that follows - and `populate_existing`,
        # which the sale is read back with, OVERWRITES it from the database.
        # The flag was set on all four lines of a mixed script, the claim went
        # out covering all four, and `prescription_items.no_claim` was 0 in the
        # database afterwards. Nothing raised; the dispensing reported success
        # and billed the funder for the two lines the patient was paying for.
        #
        # Only when something actually moved. On the ordinary script - every
        # line on the aid, or every line already as the dispenser wants it -
        # nothing is dirty and this is not a round trip at all.
        if moved:
            db.flush()

    #: Whether the funder is being asked for anything at all.
    #:
    #: A dispenser who takes every line off the claim has said this is a cash
    #: script, and a claim with no lines on it is not a smaller claim - it is a
    #: request to a medical aid to pay for nothing, which `claim_switch` would
    #: dutifully send. The patient's own record is not updated from the card
    #: either, because no card is being used.
    anything_for_the_funder = any(
        not i.no_claim and not i.not_dispensed for i in items)

    # EVERY LINE'S MEDICINE AND EVERY LINE'S HISTORY, IN TWO READS.
    #
    # `i.product` and `i.dispensings` are lazy, and this function touches both
    # on every line: the schedule, to find the strictest on the script, and
    # whether anything has gone out before, to decide a repeat. Left lazy that
    # is two round trips PER MEDICINE - twelve on a six-medicine script, about
    # 1.1 seconds on the hosted database, for two questions that could be
    # asked once each.
    #
    # `populate_existing` because these very rows are already in the identity
    # map, loaded through `rx.items` above; without it the loaders are told to
    # fetch and then the cached objects are handed back unfilled, which is the
    # same number of round trips plus one.
    db.query(PrescriptionItem).filter(
        PrescriptionItem.id.in_([i.id for i in items])).options(
            joinedload(PrescriptionItem.product),
            selectinload(PrescriptionItem.dispensings),
        ).populate_existing().all()

    # ---- schedule policy enforcement (dangerous drugs vs ordinary medicine) ----
    # A blocking counter message stops the dispense until somebody takes
    # responsibility for it by name. This is the point where it has to bite —
    # a warning shown after the medicine is handed over is not a warning.
    # Acknowledged at the counter, before this script existed. A new script is
    # created and dispensed in one act, so there was never an id to record the
    # acknowledgement against until now — and without this, a patient with an
    # allergy match could not be dispensed that medicine from the dispensary at
    # all. Recorded in the dispensing user's name; only what is actually
    # blocking this dispensing is taken, so an id sent here cannot be used to
    # wave through something else.
    found = None
    if body.acknowledged_message_ids:
        found = messages.for_dispensing(
            db, patient_id=rx.patient_id,
            product_ids=[i.product_id for i in items],
            medical_aid_id=(rx.patient.medical_aid_id if rx.patient else None))
        blocking_ids = {m["id"] for m in found["blocking"]}
        already = messages.acknowledged_ids(db, rx.id)
        for message_id in sorted(set(body.acknowledged_message_ids) & (blocking_ids - already)):
            messages.acknowledge(
                db, message_id=message_id, prescription_id=rx.id, user_id=user.id,
                note="Acknowledged at the counter; recorded on dispensing.")

    try:
        messages.guard_dispense(
            db, prescription_id=rx.id, patient_id=rx.patient_id,
            product_ids=[i.product_id for i in items],
            medical_aid_id=(rx.patient.medical_aid_id if rx.patient else None),
            # Worked out just above where the counter sent acknowledgements,
            # and the same question. Computing it twice cost about nine round
            # trips of patient, products, messages, allergies, conditions and
            # refill timing. See `messages.guard_dispense` for why reusing it
            # is sound.
            known=found)
    except messages.MessageError as exc:
        raise HTTPException(status_code=409, detail={
            "error_code": "MESSAGE_UNACKNOWLEDGED", "message": str(exc)}) from exc

    highest = max((i.product.schedule or 0) for i in items)
    policy = schedule_policy.policy_for(highest)

    if policy.route == "prohibited":
        raise HTTPException(
            status_code=400,
            detail=f"{schedule_policy.code_for(highest)} substances cannot be "
                   "dispensed in a retail pharmacy without a departmental permit.",
        )
    # Two separate questions, and the stricter one wins.
    #
    # First: does this person hold the capability for this route? That is the
    # pharmacy's own rule, it lives on the role matrix, and it can be granted to
    # a named person for a reason with an end date. It is the question the three
    # tabs on the dispensary ask, asked again here — the tab is a courtesy, this
    # is the rule, and they read the same capability so they cannot drift.
    #
    # The schedule chooses the capability through the jurisdiction's own route,
    # so a pack that reclassifies a substance moves the permission with it.
    needed = ROUTE_CAPABILITY.get(policy.route)
    if needed:
        decision = permissions.check(db, user, needed)
        if not decision["allowed"]:
            raise HTTPException(status_code=403, detail=decision["why"])

    # Second: the law. `requires_pharmacist` is about somebody's registration,
    # not about what this pharmacy has chosen to allow, so it is checked
    # separately and cannot be ticked away on the matrix. A capability that
    # became a route around the Medicines Act would be worse than no capability.
    if policy.requires_pharmacist and user.role not in auth.REGISTERED_TO_DISPENSE:
        raise HTTPException(
            status_code=403,
            detail=f"{policy.label} must be dispensed by a pharmacist.",
        )

    # The setting has existed and been true by default while nothing read it, so
    # a dispensing could complete with no record of who checked it, which is the
    # one thing the initial is for.
    from ..routers.settings_router import get_value

    if get_value(db, "dispensing.require_pharmacist_initial"):
        initial = body.pharmacist_initial.strip()
        if not initial:
            raise HTTPException(
                status_code=400,
                detail=("Enter the initials of the pharmacist who checked this "
                        "dispensing. This is the record that somebody checked it."),
            )
        if len(initial) > 8:
            raise HTTPException(
                status_code=400,
                detail="Initials should be a few letters, not a full name.",
            )
    if policy.route == "controlled":
        missing = []
        if policy.requires_id_verification and not body.id_verified:
            missing.append("patient identity verification")
        if policy.requires_script_sighted and not body.script_sighted:
            missing.append("original prescription sighted")
        if policy.requires_prescriber_verification and not body.prescriber_verified:
            missing.append("prescriber verification")
        # Where the jurisdiction pack asks for an independent witness, this asks
        # for the checking pharmacist's initials instead. A witness is a second
        # body in the room; an initial is a name against the check, which is what
        # the record is actually for.
        if policy.requires_witness and not body.pharmacist_initial.strip():
            missing.append("the checking pharmacist's initials")
        if missing:
            raise HTTPException(
                status_code=400,
                detail=f"{policy.label} requires: {', '.join(missing)}.",
            )
        for item in items:
            allowed = schedule_policy.policy_for(item.product.schedule).max_repeats
            if allowed == 0 and (item.repeats_used > 0 or item.dispensings):
                raise HTTPException(
                    status_code=400,
                    detail=f"{item.product.name} is "
                           f"{schedule_policy.code_for(item.product.schedule)}, "
                           "no repeats are permitted. A fresh prescription "
                           "is required.",
                )

    # What the patient was told. Required when the pharmacy says so for this
    # script (CareXpress blueprint §5; when is §13's open decision, so it is a
    # setting). Unknown points are dropped rather than refused: the list is the
    # server's, and a stale client should not stop a dispensing over a label.
    counselled_points = counselling.clean(body.counselling_points)
    counselled_notes = (body.counselling_notes or "").strip()
    if counselling.required(db, controlled=policy.route == "controlled") and not counselled_points:
        raise HTTPException(status_code=400, detail=(
            "Record the counselling given before dispensing. Tick the points the "
            "patient was told. This pharmacy requires it"
            + (" for controlled medicines." if counselling.rule(db) == "controlled" else ".")))

    # The packs, scanned against the script (blueprint §5, §8). Every code sent
    # is resolved again here and must be that line's medicine: the screen's word
    # that a pack matched is not taken, because a check that can be claimed is
    # not a check. Done before anything is built, so a wrong pack refuses the
    # dispensing cleanly.
    from .scan_router import _match as match_scanned
    from ..services import barcodes as bc

    scanned: dict[int, str] = {}
    for item in items:
        code = (body.scanned_codes.get(item.id) or "").strip()
        if not code:
            continue
        found, _mult, _on = match_scanned(db, bc.read(code).keys)
        if not found or found.id != item.product_id:
            raise HTTPException(status_code=400, detail=(
                f"The pack scanned for {item.product.name} is "
                + (f"{found.name}" if found else "not a medicine this pharmacy stocks")
                + ". Scan the right pack, or clear the scan."))
        scanned[item.id] = code[:64]
    from .settings_router import get_value as setting

    if setting(db, "dispensing.require_scan_check"):
        unscanned = [i.product.name for i in items if i.id not in scanned]
        if unscanned:
            raise HTTPException(status_code=400, detail=(
                "Scan each pack against the script before dispensing. Not yet scanned: "
                + ", ".join(unscanned) + "."))

    # Paid by medical aid, chosen at Finish: checked before anything is built, so
    # a missing member number refuses the dispensing cleanly rather than leaving
    # a sale with a claim that cannot be raised.
    chosen_scheme = None
    if body.claim:
        from ..models import MedicalAid

        chosen_scheme = db.get(MedicalAid, body.claim.medical_aid_id)
        if not chosen_scheme:
            raise HTTPException(status_code=400, detail="Choose the medical aid scheme to claim from.")
        if not body.claim.member_number.strip():
            raise HTTPException(status_code=400, detail=(
                f"Enter the {chosen_scheme.name} member number from the patient's card."))
        if body.claim.hold and len(body.claim.hold_reason.strip()) < 3:
            raise HTTPException(status_code=400, detail="Say why the claim is being held.")
        # TWO OPPOSITE CLAIMS ABOUT THE SAME FACT, REFUSED RATHER THAN RANKED.
        # Held means nobody has answered it; recorded by hand means the funder
        # already has. Silently preferring one would write a claim the screen
        # did not ask for.
        if body.claim.manual and body.claim.hold:
            raise HTTPException(status_code=400, detail=(
                "A claim cannot be both held and already recorded by hand."))
        # AND RECORDING MONEY A FUNDER PAID IS NOT A COUNTER HAND'S JOB.
        # Every figure on a manual claim is typed by a person and verified by
        # nobody, and it reduces what a patient is asked for. The same reach
        # that may reverse a claim may record one.
        if body.claim.manual:
            from ..services import permissions as _permissions
            decision = _permissions.check(db, user, "claim.record_by_hand")
            if not decision["allowed"]:
                raise HTTPException(403, decision["why"])

    # The expiry read off the pack, for stock that arrived without one. Written
    # onto the undated stock before anything is drawn, inside this transaction —
    # so a dispensing that fails later leaves the batch as it was. A pack already
    # out of date is refused here, by name: the date was asked for to stop
    # exactly that pack going out.
    for item in items:
        expiry = body.pack_expiries.get(item.product_id)
        if not expiry:
            continue
        if expiry < date.today():
            raise HTTPException(status_code=400, detail=(
                f"The pack of {item.product.name} expired on {expiry:%d %b %Y}. "
                "Take another pack from the shelf."))
        helpers.date_undated_stock(db, item.product, expiry, user.id)

    # Imported here rather than at module scope, following this file's own
    # habit: `branches` reaches back into the models and a top-level import
    # makes a cycle.
    from ..services import branches as branch_svc
    sale = Sale(
        sale_number=helpers.next_number(db, Sale, "INV", "sale_number"),
        patient_id=rx.patient_id,
        # Who rang it up. See services/at_the_counter.py.
        cashier_id=acting.id,
        payment_method=body.payment_method,
        # WHAT THE PATIENT SAID, BESIDE WHAT THE TILL WILL RECORD.
        #
        # `payment_method` above is written here as "cash" before anybody has
        # paid anything, and overwritten by the till when the money is really
        # taken. That is long-standing and is left alone; what it is not is a
        # statement about this patient, so it cannot carry one. This can: the
        # dispenser heard "I'll put it on the card" and the cashier should have
        # the machine ready when the bag reaches them.
        agreed_payment=_agreed(getattr(body, "agreed_payment", "")),
        # WHO IS BILLED, carried from the counter that identified them.
        # Validated by the till's own rule: an account this pharmacy does
        # not have, or one since closed, would be a debt owed by nobody.
        account_id=_billed_to(db, getattr(body, "account_id", None)),
        status="pending",
        # WHICH SHOP DISPENSED IT.
        #
        # This route never filled the column. `branch_scope.stamp` caught
        # most of it on the way out - it fills a missing branch from the
        # request's scope - but ONLY where that names exactly one shop, so a
        # pharmacist who covers three and is placed at one produced a sale
        # belonging nowhere. The read filter keeps a NULL branch deliberately,
        # so such a bag appears on EVERY branch's awaiting-payment list, which
        # is the overlap the dispensary reported.
        #
        # `standing_branch` is the same answer the till uses for a counter
        # sale, and it is a better one than the stamp can reach: where a
        # person is PLACED wins, before the request's scope is consulted at
        # all. It still answers None for somebody covering several shops who
        # has not said which they are in, and None is right there - a bag
        # filed to the wrong shop disappears from the one that is owed for it,
        # which is worse than one that shows up in both.
        branch_id=branch_svc.standing_branch(db, acting or user),
        # THE CURRENCY, SET HERE AND NOT AT THE TILL, BECAUSE THE CLAIM LEAVES
        # HERE. The till has always written `sale.currency_code or base_code()`
        # when the money is taken, which is long after `claims_engine` has
        # already asked the switch which fund to claim from. So every claim
        # raised at a dispensing was asking that question with a blank
        # currency, and `claim_switch.decide` reads a blank as "no opinion" and
        # takes the scheme's only fund whatever currency it is held in.
        #
        # The guard that exists to stop a ZWG fund being billed in dollars
        # therefore could not fire on the one path that files claims: measured
        # on 24 October 2026, a dispensing for a patient whose scheme the
        # switch holds only in ZWG went to that ZWG fund from a dollar shop
        # without a word.
        #
        # AND IT IS THE BASE CURRENCY, BECAUSE THAT IS WHAT THESE FIGURES ARE.
        #
        # This line briefly read `currency.for_a_patient(db, rx.patient)`, so
        # that a patient whose scheme settles in ZiG got a sale marked ZWG and
        # the guard above would route their claim to the ZiG fund. It did
        # route it - and it marked a document whose every figure is a base
        # currency figure as being in another currency.
        #
        # The price list is held in the base currency, the lines below are
        # totalled from it, and the till settles the result against tenders
        # that each carry their own currency and their own rate. So the code
        # on the sale is read by everything that reports the sale's own money:
        # `till_report` opens a book per sale currency and files the takings
        # under it, and the fiscal receipt publishes the code beside the
        # total. A ZiG label on a dollar sale puts dollar takings in a ZiG
        # column and declares a ZiG total to the revenue authority that the
        # shop never took - on all 275 of those patients, not just the ones
        # who claim.
        #
        # The claim is the document that has to speak the fund's currency, and
        # it is the claim that converts: `currency.for_a_claim` is read where
        # the claim is built, which is also the only place that can record
        # what the conversion was. See `claims_engine.submit_claim`.
        currency_code=currency.base_code(),
        # Carried on the sale, not on the moment: the billing often goes to the
        # till and is printed by somebody who never met the patient.
        receipt_private=bool(getattr(body, "receipt_private", False)),
    )
    db.add(sale)
    db.flush()

    subtotal = vat_total = 0.0
    #: The rows written below, so what is true of them can be worked out once
    #: at the end rather than per line. See the settle call after the claim.
    # EVERY MEDICINE'S LOCK TAKEN HERE, ONCE, INSTEAD OF THREE ROUND TRIPS A
    # LINE INSIDE THE LOOP.
    #
    # `consume_stock_fefo` locks the medicine it is about to draw from, and
    # `concurrency.lock_product` is three things: the lock, a flush, and a
    # re-read of that one row. Per line. A six-medicine script therefore
    # flushed six times and re-read six single rows - twelve round trips,
    # about 1.1 seconds on the hosted database, for work that only has to
    # happen once. `lock_products` takes all the locks, flushes once, and
    # brings every locked row back in a single statement.
    #
    # AND IT TAKES THEM IN A FIXED ORDER, which closes a deadlock that was
    # open: the locks used to be taken in whatever order the lines happened to
    # be in, so two dispensings of the same two medicines in opposite orders
    # could each sit holding what the other was waiting for, and
    # `pg_advisory_xact_lock` neither times out nor is bounded by any
    # `lock_timeout`. See `concurrency.lock_products`.
    #
    # `already_locked=True` below is what spends it. A caller that forgets it
    # locks twice: slower, still correct - which is the right way round.
    concurrency.lock_products(db, [i.product for i in items])

    made: list[Dispensing] = []
    for position, item in enumerate(items, start=1):
        product = item.product
        # A line retired since the script was written. The picker would not
        # offer it today and a repeat captured months ago still names it, so
        # the refusal belongs here rather than only in the search.
        helpers.refuse_if_retired(product, "dispensed")
        is_repeat = item.repeats_used > 0 or bool(item.dispensings)
        # The count is the authority, with or without local history.
        #
        # This also required `item.dispensings`, so a line carrying
        # `5 used of 5` but no dispensing rows of ours sailed past and was
        # dispensed a sixth time. That is precisely the shape of an imported or
        # migrated script: the counter came across, the history did not. The
        # check that exists to stop a script going out more often than the
        # prescriber allowed was disabled for exactly the scripts whose history
        # this pharmacy cannot see.
        #
        # The schedule check twenty lines above already uses `or` for the same
        # pair. This one used `and`, and one row in this database reached
        # six of five because of it.
        # NOT WHEN THE SCRIPT IS BEING CORRECTED. See `DispenseRequest.
        # altering`: this asks whether a script may go out AGAIN, and a
        # correction is the same issue put right, not a second one. Every
        # script worth correcting has a dispensing behind it, so `is_repeat`
        # is always true here and the rule refused every correction there is -
        # including a one-off script, where 0 of 0 can never improve.
        if (is_repeat and not body.altering
                and item.repeats_used >= item.repeats_allowed):
            raise HTTPException(
                status_code=400,
                detail=f"{product.name}: no repeats remaining "
                       f"({item.repeats_used}/{item.repeats_allowed}). "
                       f"A fresh prescription is required.",
            )

        # A LINE THAT NEVER SAID HOW MUCH CANNOT BE DISPENSED BLIND.
        #
        # Everything below this prices, owes and bills against `item.quantity`,
        # and 3,642 of CareXpress's live repeats carry none: they were loaded
        # from the pharmacy's previous system, whose export had no such column.
        # Each of those three reads it, so a dispenser pressing Finish on one
        # got a 500 and no sale - the same missing column that was throwing the
        # repeats page.
        #
        # Refused with the way out in it rather than guessed at. A quantity
        # invented here is a quantity on an invoice and on a claim, and the
        # alter dialog puts the real one on the line in a few seconds.
        if item.quantity is None:
            raise HTTPException(
                status_code=400,
                detail=f"{product.name}: this repeat does not say how many. "
                       f"Put the quantity on the line, and it can go out.")

        # The patient is billed for what the script says; what is actually
        # handed over may be less, and the balance becomes a debt.
        supplied = body.supply.get(item.id, item.quantity)
        if supplied is None or supplied < 0 or supplied > item.quantity:
            raise HTTPException(
                status_code=400,
                detail=f"{product.name}: cannot supply {supplied} of {item.quantity}.")
        owed_qty = item.quantity - supplied
        if owed_qty:
            # Checked against the shelf this dispenser can actually reach.
            # Read from the group total, the message said there was plenty
            # while the counter was empty, and the dispenser recorded a debt
            # for medicine they were about to be refused.
            from ..services import branches as _branches
            _branch = _branches.branch_of(db, user.id)
            _here = (_branches.on_hand_many(
                db, [product.id], _branch, sellable_only=True).get(product.id, 0)
                if _branch is not None else (product.quantity_on_hand or 0))
            if _here < supplied:
                raise HTTPException(
                    status_code=400,
                    detail=f"{product.name}: only {_here} on this branch's shelf.")

        # Priced per UNIT, because `item.quantity` is a count of tablets.
        #
        # `product.unit_price` is what a PACK sells for despite its name, so
        # multiplying it by thirty charged a patient for thirty tubs. Nine
        # capsules of amoxicillin came to $274.50 on a $50 tub.
        #
        # The cost follows the same divisor, and it has to be the same divisor:
        # a price per unit against a cost per pack would report a margin of
        # minus several thousand percent and look like a pricing error rather
        # than an arithmetic one.
        #
        # A price set by hand at capture stands instead of the shelf price, and
        # only because a `PriceOverride` row says somebody authorised it. Read
        # off the line, not off the request: by the time it gets here the figure
        # has been through a password, and the browser is not asked again.
        per_unit = item.billed_per_unit()
        line_total = round(per_unit * item.quantity, 2)
        line_ex_vat = round(line_total / (1 + product.vat_rate), 2)
        subtotal += line_ex_vat
        vat_total += line_total - line_ex_vat
        sale_item = SaleItem(
            sale_id=sale.id,
            product_id=product.id,
            description=f"{product.name} {product.strength}".strip(),
            quantity=item.quantity,
            # Stored per unit, so a line re-read later reprices to what was
            # actually charged rather than to what the pack costs today.
            unit_price=per_unit,
            unit_cost=product.unit_cost(),
            vat_rate=product.vat_rate,
            line_total=line_total,
            prescription_item_id=item.id,
        )
        db.add(sale_item)
        db.flush()

        # The authorisation follows the money. Asked in six weeks' time who
        # discounted this sale, the answer is one join rather than a search
        # through scripts for a line that happens to match.
        if item.unit_price_override is not None:
            (db.query(PriceOverride)
             .filter(PriceOverride.prescription_item_id == item.id,
                     PriceOverride.sale_item_id.is_(None))
             .update({"sale_item_id": sale_item.id}, synchronize_session=False))

        # FEFO batch consumption — blocks expired stock from being dispensed.
        # Only what actually left the shelf moves; the owed balance is not stock
        # the pharmacy has, so it must not be deducted from stock it does have.
        if supplied:
            # A LOT NAMED AT THE SHELF, SETTLED BEFORE ANYTHING MOVES.
            #
            # Refusals belong here rather than inside the walk: every one of
            # them should leave the stock exactly where it was. Naming the lot
            # the rotation would have taken anyway costs nothing; naming any
            # other needs a reason and a supervisor's password.
            prefer, why_taken = fefo.authorise(
                db, product=product,
                batch_id=body.batch_choice.get(item.id),
                branch_id=branches.branch_of(db, user.id),
                reason=body.batch_reason, note=body.batch_note,
                user=user, acting=acting, token=x_step_up)
            helpers.consume_stock_fefo(
                db, product, supplied, "sale", user.id,
                reference=rx.rx_number, sale_item_id=sale_item.id,
                prefer_batch_id=prefer, override_note=why_taken,
                # Taken above, for every line at once and in a fixed order.
                already_locked=True,
            )
            helpers.record_register_entry(
                db, product, -supplied, "dispense", user.id,
                patient_id=rx.patient_id, doctor_id=rx.doctor_id,
                prescription_item_id=item.id, reference=rx.rx_number,
            )
        if owed_qty:
            to_follows.record(
                db, product=product, quantity_owed=owed_qty,
                patient_id=rx.patient_id, prescription_item_id=item.id,
                sale_id=sale.id, user_id=user.id, promised_for=body.promised_for,
                notes=f"Short supply on {rx.rx_number}: "
                      f"{supplied} of {item.quantity} handed over.",
            )

        item_policy = schedule_policy.policy_for(product.schedule)
        dispensing = Dispensing(
            prescription_item_id=item.id,
            # WHAT WENT OVER THE COUNTER, NOT WHAT THE SCRIPT ASKED FOR.
            #
            # This was `item.quantity`, so a short supply recorded the full
            # prescribed amount as having been handed over. Four of ten
            # dispensed wrote a dispensing of ten, and everything that reads
            # this column reads it as "how much went out":
            #
            #   - the controlled register, which is the legal record of how
            #     much of a dangerous drug left the premises, and which was
            #     therefore overstating it while the stock ledger beside it
            #     said four;
            #   - services/movement.py and the stock reports, which sum it as
            #     units moved and so disagreed with the batch consumption in
            #     the same transaction;
            #   - services/worklist.py, which decides a line is finished when
            #     the sum reaches the prescribed quantity, and so dropped a
            #     line with six still owing off the dispensary's queue;
            #   - services/script_scan.py and services/scripts.py, which both
            #     report `outstanding` as prescribed minus this, and so said
            #     nothing was outstanding;
            #   - the label, the patient's own record and the app, all of
            #     which told the patient ten when they were holding four.
            #
            # Nothing is lost by recording the true figure: what was
            # prescribed is on the line itself and every one of those readers
            # already has it. What was NOT recoverable was the opposite — how
            # much actually left the shelf, which only the stock movement knew.
            #
            # The money is unaffected and deliberately so. The patient is
            # billed for the whole quantity on the sale line above, and the
            # balance becomes a to-follow; that is a decision about the debt,
            # not about the medicine.
            quantity=supplied,
            # WHO DISPENSED IT. The one fact on this row a regulator asks
            # for by name, and it was the morning's sign-in on any shared
            # machine.
            dispensed_by_id=acting.id,
            is_repeat=is_repeat,
            sale_id=sale.id,
            # WHICH SHOP HANDED IT OVER - TAKEN FROM THE SALE, NOT WORKED OUT
            # AGAIN.
            #
            # The sale a few lines above is stamped with
            # `standing_branch(acting or user)`, and asking the same question a
            # second time here would be a second resolution of it: a dispenser
            # who covers three shops gets whichever answer each call happens to
            # reach, and the bag on the awaiting-payment list at one branch is
            # then in another branch's dispensing history. One sale, one shop,
            # one answer.
            #
            # None where the sale has none, and that is kept rather than
            # defaulted: `branch_scope` shows a NULL row to every branch, so a
            # dispensing nobody can place is visible to everybody instead of
            # being filed to a shop that did not do it.
            branch_id=sale.branch_id,
            dispense_type=item_policy.route if item_policy.route == "controlled" else "prescription",
            schedule=product.schedule or 0,
            id_verified=body.id_verified,
            id_number_seen=body.id_number_seen,
            script_sighted=body.script_sighted,
            prescriber_verified=body.prescriber_verified,
            # Stored on every dispensing, not only the controlled ones. It is the
            # line the label prints as "checked by", and a patient asking who
            # checked their medicine is not asking only about schedule 5.
            pharmacist_initial=body.pharmacist_initial.strip().upper(),
            compliance_notes=body.compliance_notes,
            counselling_points=",".join(counselled_points),
            counselling_notes=counselled_notes,
            counselled_by_id=acting.id if (counselled_points or counselled_notes) else None,
            scan_code=scanned.get(item.id, ""),
            scan_verified=item.id in scanned,
        )
        db.add(dispensing)
        made.append(dispensing)

        if is_repeat:
            item.repeats_used += 1
        if item.repeats_used < item.repeats_allowed:
            # `or 30` because the column is nullable with no server default:
            # the model's own default fills it for anything the product
            # creates, but a seeding script or an estate fix writing rows in
            # raw SQL can leave it NULL, and `timedelta(days=None)` is a 500
            # at the counter with the medicine already off the shelf. Both
            # live databases have nought such rows today; this is so the day
            # one appears it costs a default rather than a crash. 30 is the
            # model's own default, not a new number.
            item.next_repeat_date = date.today() + timedelta(
                days=item.repeat_interval_days or 30)
        else:
            item.next_repeat_date = None

    sale.subtotal = round(subtotal, 2)
    sale.vat_amount = round(vat_total, 2)
    sale.total = round(subtotal + vat_total, 2)

    # THE PHOTOGRAPH IS FILED AGAINST THE SCRIPT BEFORE THE CLAIM IS RAISED.
    #
    # Order, not politeness. `claim_switch._documents` sends the funder the
    # photographed script by looking for a capture already linked to this
    # prescription, and the claim goes out a few lines below. The console used
    # to file the photograph after this request returned, so that lookup found
    # nothing every single time: the paper was linked to the script correctly,
    # on screen and on the patient's record, and the funder still got only the
    # claim copy this software draws itself.
    #
    # Done for every dispensing, not only a claimed one. A patient paying cash
    # has no funder to send anything to, and the pharmacy's own record of the
    # paper behind the script is worth exactly as much either way.
    if body.capture_id:
        try:
            shot = db.get(PrescriptionCapture, body.capture_id)
            if shot is None or shot.pharmacy_id != rx.pharmacy_id:
                log.warning("dispensing %s named capture %s, which is not "
                            "this pharmacy's", rx.rx_number, body.capture_id)
            elif shot.prescription_id and shot.prescription_id != rx.id:
                log.warning("capture %s is already filed against script %s, "
                            "so it was not moved to %s", shot.id,
                            shot.prescription_id, rx.id)
            else:
                prescription_capture.used_on(db, shot, rx.id)
        except Exception as exc:                       # noqa: BLE001
            # The medicine has left the shelf. A photograph that could not be
            # filed is a document to link by hand, never a failed dispensing.
            log.warning("the photograph behind %s could not be filed: %s",
                        rx.rx_number, exc)

    # WHAT IS TRUE OF IT THE MOMENT IT EXISTS.
    #
    # `supply_facts.settle` was called wherever a dispensing's story moved on —
    # paid at the till, collected off the shelf, dispatched on a round, rated
    # by the patient — and never at the moment the story starts. So a script
    # dispensed and bagged carried no supply and no payment at all until
    # something else happened to it.
    #
    # Which is the wrong way round, because this is the one state the system
    # can work out with certainty: dispensed, not collected and not driven
    # anywhere is the will-call shelf, by definition, and the sale behind it is
    # pending, which is "not yet paid". `supply_of` and `payment_of` both say
    # so already. Nothing asked them.
    #
    # What that cost: the dispensing history's own filters read these columns,
    # so "what is sitting on the shelf" and "what has not been paid for" could
    # not see a single script until it had already stopped being either. The
    # export said "Not recorded" for a fact the system held, and the patient's
    # app left the line blank. Every older row looks right only because a
    # backfill filled it in; three rows on this database were blank, and all
    # three were dispensed today.
    #
    # Inside the transaction and before the commit, so it is one write rather
    # than a second round trip, and a dispensing that fails later leaves
    # nothing behind.
    supply_facts.settle_all(db, made)

    # The medicine went out, so whatever was refused on this script before now
    # is finished work rather than outstanding. On this transaction, not its
    # own: if the dispensing below is rolled back the refusals must stay open,
    # because nothing was handed to anybody.
    from ..services import dispense_attempts as _attempts

    _attempts.settle(db, rx_id=rx.id, sale_id=sale.id)

    # ---- THE DISPENSING IS FINISHED HERE, BEFORE THE FUNDER IS ASKED ----
    #
    # WHAT THIS COMMIT IS FOR, AND IT IS NOT SPEED.
    #
    # `concurrency.serialise` takes a `pg_advisory_xact_lock`, which is
    # TRANSACTION-scoped: it is held until this transaction ends and not a
    # moment less. By the time the claim below goes out, this one is holding
    #
    #   {pharmacy}:number:sales:sale_number:INV   taken by `next_number`
    #   {pharmacy}:product:{id}                   taken per line by FEFO
    #
    # and the claim speaks to NH263 over HTTPS with a sixty-second timeout,
    # as many as three calls in a row - the member lookup, fund discovery,
    # then the claim itself. No `lock_timeout` is set anywhere, so waiters do
    # not fail, they queue.
    #
    # `pos_router.create_sale` asks for that same invoice-number key. So one
    # patient's medical aid, waiting on their funder, FROZE EVERY TILL IN THE
    # BRANCH - for up to a minute, with nothing on any screen to say why. The
    # operator's delay was usually not her own request. That is the fault this
    # commit fixes, and it is an availability fault rather than a slow page.
    #
    # WHY IT IS SAFE TO COMMIT HERE. Everything above this line is the
    # dispensing: the medicine is off the shelf, the register entry is
    # written, the sale is totalled and the photograph is filed. This function
    # already says twice that none of it may be undone by a scheme that cannot
    # be reached - "the medicine has left the shelf ... a scheme that cannot be
    # reached must not undo that". Committing it says exactly that, in the one
    # place the database can hear it.
    #
    # WHAT IS DELIBERATELY LEFT BELOW. The claim, the shelf going back when it
    # is refused, and the rounding. All three need the funder's answer, and all
    # three are corrections to a dispensing that has already happened - which
    # is why they can run without a lock on anybody else's till.
    #
    # WHAT THIS COSTS. A dispensing that is committed and whose claim then
    # fails is a dispensing with no claim rather than a held one. That was
    # already possible - `submit_claim` raising is caught below and answered
    # with `defer_claim` - but a process that dies in the gap now leaves
    # nothing at all. The claiming screens list a sale with no claim on it the
    # same way they list a held one, so it is recoverable work rather than
    # lost work, and it is the same exposure the till has carried since
    # `client_ref` was added.
    db.commit()

    # Bill the scheme here, while the patient is still at the dispensary.
    #
    # The claim used to be raised at the till, which meant the pending sale
    # carried one gross figure and nobody could tell the patient what they
    # owed until they had walked to the counter and queued. Adjudicating now
    # means the dispenser says "that is four dollars at the till" while
    # handing the bag over, and the till collects a figure that is already
    # known rather than discovering it in front of the customer.
    #
    # Deliberately non-fatal. The medicine has left the shelf and the register
    # entry is written; a scheme that cannot be reached must not undo that. A
    # claim that could not be raised is held, which is the state the claiming
    # screens exist to work through.
    patient = rx.patient
    #: Whether this request tried to raise or hold a claim at all. The sale was
    #: created a moment ago in this same transaction, so if nothing below ran,
    #: no claim can exist to read - see the re-read further down.
    a_claim_was_attempted = False
    if (patient is not None and body.claim and chosen_scheme is not None
            and anything_for_the_funder):
        a_claim_was_attempted = True
        # Paid by medical aid, chosen at Finish. The card at the counter is the
        # authority: the patient's record takes its scheme and number, so the
        # claim, the next dispensing and the patient's page all agree with it.
        changed = (patient.medical_aid_id != chosen_scheme.id
                   or (patient.medical_aid_number or "") != body.claim.member_number.strip()
                   or (patient.dependent_code or "00") != (body.claim.dependent_code or "00"))
        patient.medical_aid_id = chosen_scheme.id
        patient.medical_aid_number = body.claim.member_number.strip()
        patient.dependent_code = (body.claim.dependent_code or "00").strip() or "00"
        if changed:
            log.info("Medical aid on patient %s set from the card at dispensing: %s %s",
                     patient.id, chosen_scheme.name, patient.medical_aid_number)
        db.flush()
        if body.claim.manual:
            # ALREADY RAISED ON THE FUNDER'S OWN PLATFORM.
            #
            # This branch sends nothing and must never grow a gateway call:
            # the funder has this claim, and submitting it again is a
            # duplicate against the member's benefit. It is an `if` of its
            # own above the hold rather than a flag inside the send, so
            # there is no path from here into `submit_claim`.
            # WHICH FUND THEY ARE ON, BEFORE THE MONEY IS DECIDED.
            #
            # `record_by_hand` asks `currency.for_a_claim`, which prefers
            # `patients.funder_fund_code` - the fund the funder's own
            # platform named - and falls back to the scheme row's label
            # only when nobody has asked yet. On a patient added at the
            # front desk that column is EMPTY, so the fallback decided, and
            # the two can disagree:
            #
            #   One patient's scheme row reads FIRST MUTUAL HEALTH ZWG.
            #   First Mutual's own platform, asked about that membership,
            #   answers with their USD fund and the product name to match.
            #   The claim was written as ZWG 595.00 for a USD 17.00 script
            #   - the rate, 35, apart - and the panel read ZWG595 /
            #   ZWG524.96 / ZWG70.04 beside a chip that said USD, because
            #   the chip reads the funder's answer and the claim read ours.
            #
            # THIS IS NOT THE GATEWAY CALL THE COMMENT ABOVE FORBIDS. That
            # one is submitting a claim the funder already has, and it would
            # double-claim a benefit. This is a MEMBER ENQUIRY - the same
            # read every console makes when a patient is opened, once per
            # patient, and only where nobody has asked yet. `claiming_router`
            # does exactly this before its own claim calls, for exactly this
            # reason, and a claim recorded by hand needs the answer just as
            # much: nothing is sent, but the money still has to be right.
            # THE ASK ITSELF NOW LIVES WHERE EVERY CLAIM IS WRITTEN. It was
            # put here first, on the one path a counter had complained
            # about, and a switch claim a few feet away still never asked -
            # which is the same fault with a different caller. See
            # `claims_engine.the_money_this_claim_is_in`, which all three
            # claim-writing paths go through, so it cannot be remembered on
            # one and forgotten on the next.

            try:
                claims_engine.record_by_hand(
                    db, sale, patient,
                    paid_by_line=body.claim.paid_by_line or {},
                    paid_currency=(body.claim.paid_currency or "").strip(),
                    funder_reference=body.claim.funder_reference.strip(),
                    reason=body.claim.manual_reason.strip(),
                    by=(user.username or ""))
            except ValueError as impossible:
                # A FIGURE THAT CANNOT BE TRUE, SAID AT THE COUNTER.
                #
                # `record_by_hand` refuses an allowance larger than the line
                # it is against, because the old arithmetic floored that to a
                # shortfall of nothing and the patient walked away owing
                # money nobody asked them for. 400 rather than 500: the
                # dispenser can fix this in the field they typed it in, and a
                # server error tells them only that something broke.
                raise HTTPException(status_code=400,
                                    detail=str(impossible)) from impossible
        elif body.claim.hold:
            claims_engine.defer_claim(db, sale, patient, body.claim.hold_reason.strip())
        else:
            # THE PRINT, VALIDATED HERE AND KEPT NOWHERE.
            #
            # Through `BiometricCapture` rather than straight off the request:
            # the field is a dict on the way in because the model is declared
            # further down that file, and a template is not something to pass
            # on unvalidated. A capture that cannot be read is dropped - the
            # claim then travels on the funder's bypass, or is refused by the
            # funder's own rule, which is the same two outcomes as a counter
            # with no reader. It is not stored: see schemas.BiometricCapture.
            taken = None
            if body.claim.biometric:
                try:
                    taken = schemas.BiometricCapture(**body.claim.biometric)
                except Exception as exc:               # noqa: BLE001
                    log.warning("the fingerprint sent with %s could not be "
                                "read and was dropped: %s", rx.rx_number, exc)
            try:
                send_anyway = bool(getattr(body.claim, "claim_anyway",
                                           False))
                raised = claims_engine.submit_claim(
                    db, sale, patient, biometric=taken, anyway=send_anyway)
                # WHO ACTUALLY STOOD AT THE COUNTER, WRITTEN DOWN.
                #
                # On a claim signed by somebody else's print the medicine
                # left with a person who is not the patient, and the only
                # defence against "we never got it" is a record of who took
                # it. The claim itself does not move - it is the patient's,
                # on the patient's dependant code - so this goes on the
                # trail, where a dispute is read from, with source="person"
                # because somebody at a counter asserted it.
                collected = (getattr(body.claim, "collected_by", "") or "").strip()
                mine = (body.claim.dependent_code or "00").strip() or "00"
                if raised is not None and collected and collected != mine:
                    try:
                        claim_trail.record(
                            db, raised.id, "collected_by", source="person",
                            by=(user.username or "")[:50],
                            said=(f"Collected by {collected} on this "
                                  f"membership, not by the patient on "
                                  f"{mine}, and signed with their print."))
                    except Exception as exc:           # noqa: BLE001
                        # A trail write must never break what it records.
                        log.warning("could not record who collected %s: %s",
                                    rx.rx_number, exc)
            except Exception as exc:                   # noqa: BLE001
                log.warning("claim for %s could not be raised: %s", rx.rx_number, exc)
                claims_engine.defer_claim(
                    db, sale, patient,
                    "Could not be adjudicated when dispensed; held at the counter.")
    # NO CLAIM IS RAISED BECAUSE THE PATIENT HAPPENS TO HAVE A CARD.
    #
    # What used to be here read: `elif patient is not None and
    # patient.medical_aid_id: submit_claim(...)`. So a pharmacist who chose
    # cash, card, mobile money or an account at Finish - and whose screen
    # correctly sent no claim at all - had a claim raised anyway, against a
    # scheme nobody had chosen, because the patient's record carried one from
    # some earlier visit.
    #
    # Everything downstream then followed the claim: the shortfall arithmetic,
    # the result the dispenser was shown, the figure the till asked for. The
    # pharmacist's own choice was overruled by a field on a patient record.
    # Reported from the counter: "as long as the patient has medical aid you
    # seem to go the claims routes instead of following what the user has
    # selected".
    #
    # A card on file is a FACT ABOUT THE PATIENT. It is not an instruction
    # about this dispensing. The dispenser decides how this one is paid for,
    # and `body.claim` above is where that decision arrives - present when
    # they chose the aid, absent when they chose anything else.

    # AND IF THE FUNDER REFUSED IT, THE SHELF IS PUT BACK.
    #
    # The medicine came off the shelf further up this function, when the
    # dispensing was made, which is right for every script that is going out
    # of the door. A refused claim is the one that often is not: the sale sits
    # at the till, the patient is asked for the whole bill they thought their
    # scheme was paying, and a good share of those bags come back.
    #
    # Deducting it anyway made the software quietly wrong about what the
    # pharmacy holds until somebody counted the shelf. So it goes back now,
    # as real movements, and comes off again when the till BILLS it - which
    # is `stock_at_the_till.bill_the_stock`, called from every path that
    # settles a sale. Sent to the till is not billed, and that distinction is
    # the whole of this.
    db.flush()
    # ASKED FOR DIRECTLY, NOT OFF `sale.claim`. The relationship was read
    # further up this function while there was no claim, so it is cached as
    # None and would still answer None for the claim that was raised four
    # lines ago - and the shelf would quietly stay deducted, which is the
    # exact fault this block exists to fix.
    #
    # AND NOT ASKED AT ALL ON A CASH DISPENSING. The sale was created in this
    # transaction, a few hundred lines up, so the only claim that could be on
    # it is one raised above - and if nothing above ran there is nothing to
    # find. The read went out on every cash dispensing in the product and came
    # back empty every time: one round trip, about 95ms, for a certainty.
    #
    # The flag rather than `body.claim`, because the condition above is three
    # terms and reproducing two of them here is how the two drift apart.
    raised = None
    if a_claim_was_attempted:
        raised = (db.query(Claim).filter(Claim.sale_id == sale.id)
                  .order_by(Claim.id.desc()).first())
    if raised is not None and stock_at_the_till.refused(raised):
        stock_at_the_till.put_the_stock_back(
            db, sale, user.id,
            f"{raised.claim_number or 'The claim'} was refused, so these "
            f"goods are not paid for yet")

    # WHAT THE COUNTER WILL BE ASKED FOR, ROUNDED.
    #
    # Here and not earlier, because until the claim above has been answered
    # there is no shortfall to round: the figure the dispenser saw was an
    # estimate of this one. So the rounding is applied against what the
    # adjudication actually left, which is what the till is going to collect.
    #
    # NOT FATAL, and that is deliberate. The medicine has left the shelf and
    # the register entry is written. If the funder answered differently from
    # the estimate and the figure the dispenser typed is now further away than
    # this pharmacy allows, the exact figure stands and the till asks for it —
    # which is a correct bill, told in the response so the dispenser sees it,
    # rather than a dispensing refused over a few cents.
    rounded_said = ""
    if body.round_to is not None:
        try:
            # THE CLAIM, RE-READ. It was created a few lines above, on this
            # same session, and `sale.claim` may well have been loaded as None
            # before it existed. `till.owed_on` asks that relationship what
            # the funder took, so a stale one would read the whole bill as the
            # patient's and round a figure nobody owes.
            db.flush()
            db.expire(sale, ["claim"])
            rounded_said = rounding.apply(
                db, sale, body.round_to, acting)["said"]
            # ON THE RECORD, NOT ONLY IN THE LOG. The same trail the till
            # leaves, for the same reason: a cent a script, decided by one
            # person, is only ever found by reading a list of who decided it.
            # Written here rather than inside `rounding.apply` so the service
            # stays callable from a guard with no request behind it.
            audit.note(db, user,
                       f"Rounded {sale.sale_number} at the dispensary: "
                       f"{rounded_said}",
                       path=f"/api/prescriptions/{rx.id}/dispense",
                       acting=acting)
        except rounding.TooFar as exc:
            rounded_said = (
                f"{exc} The till will ask for the exact figure.")
            log.info("the rounding sent with %s was not applied: %s",
                     rx.rx_number, exc)
        except Exception as exc:                       # noqa: BLE001
            log.warning("the rounding sent with %s could not be applied: %s",
                        rx.rx_number, exc)

    db.commit()
    # READ BACK IN ONE STATEMENT, NOT TEN.
    #
    # This was `db.refresh(sale)`, which refreshes the row and nothing else -
    # so serialisation then went and fetched the tenders, the lines, each
    # line's allocations, each allocation's batch, each line's script, that
    # script's prescription, the claim, the patient, their medical aid and the
    # cashier, one lazy load at a time. Measured: ten round trips, about a
    # second at 95ms, AFTER the medicine was off the shelf and the claim was
    # answered - spent assembling a reply that was already decided.
    #
    # Three of those ten were a chain rather than a fan: `SaleOut.rx_number`
    # walks line -> prescription item -> prescription, each waiting on the one
    # before, so no amount of concurrency would have helped either.
    sale = sale_reading.one_sale_fully(db, sale.id)
    # After the read, because it is not a column: what became of the rounding
    # the dispenser asked for, in words, for the one case the figure cannot
    # say by itself. See `schemas.SaleOut.rounding_said`.
    if rounded_said:
        sale.rounding_said = rounded_said
    return sale


CAUTION_LABELS = {
    "antibiotic": "Complete the full course even if you feel better.",
    "drowsy": "May cause drowsiness. Do not drive or operate machinery. Avoid alcohol.",
    "food": "Take with or just after food.",
    "inhaler": "Rinse mouth after use. Shake well before each dose.",
}
DROWSY_DRUGS = ("tramadol", "zolpidem", "morphine", "cetirizine", "codeine", "amitriptyline")
ANTIBIOTICS = ("amoxicillin", "penicillin", "azithromycin", "ciprofloxacin", "doxycycline")


def _warnings(product) -> str:
    name = (product.name or "").lower()
    notes = []
    if any(a in name for a in ANTIBIOTICS):
        notes.append(CAUTION_LABELS["antibiotic"])
    if any(d in name for d in DROWSY_DRUGS) or (product.schedule or 0) >= 5:
        notes.append(CAUTION_LABELS["drowsy"])
    if "inhaler" in (product.dosage_form or "").lower():
        notes.append(CAUTION_LABELS["inhaler"])
    if any(x in name for x in ("ibuprofen", "metformin", "diclofenac")):
        notes.append(CAUTION_LABELS["food"])
    return " ".join(notes)


def _initials_of(name: str) -> str:
    """The initials a person would sign with, from their full name.

    Tolerant of how staff are actually recorded: "T. Moyo (Pharmacist)" and
    "Tendai Moyo" both give TM, because the stops, the parenthetical and the
    case are decoration.
    """
    import re as _re

    cleaned = _re.sub(r"\([^)]*\)", " ", name or "")
    parts = [p for p in _re.split(r"[^A-Za-z]+", cleaned) if p]
    return "".join(p[0] for p in parts).upper()


def _dispenser(dispensing, acting) -> str:
    """Who handed the medicine over, in words a patient can read.

    `acting` IS THE PERSON WHO LAST ENTERED A CODE, not the morning's
    sign-in. It matters only in the fallback, and the fallback is the common
    case: labels are printed from the script BEFORE it is posted, so there is
    no dispensing row yet and this is the whole of the answer. Reported from
    the counter as "it always shows the person logged in instead of the
    person that did the last auth code".

    The dispensing, once it exists, already names the right person -
    `_dispense` records `dispensed_by_id=acting.id`. So the row was never
    wrong; the label printed before it was.

    The label used to print the pharmacist's initials, because the initials are
    what the checking pharmacist signed for while the login is only whoever was
    at the till. True, and useless to the person holding the box: "TM" answers
    nobody's question.

    So the full name is printed. Where an initial was recorded for somebody
    other than the logged-in user, which the shared-till case makes possible —
    it is kept alongside, because that is the one case where the two really do
    name different people and the accountability belongs to the initial.
    """
    if dispensing is None:
        return acting.full_name or acting.username

    full = (dispensing.dispensed_by.full_name
            if dispensing.dispensed_by else "").strip()
    initial = (dispensing.pharmacist_initial or "").strip()

    if not full:
        return initial
    if not initial or initial.upper() == _initials_of(full):
        return full
    return f"{full} ({initial})"


#: A sale that no longer stands. Both words mean cancelled, and reading only
#: one of them drops the other silently - `services/global_search.py` says the
#: same thing in the same words, and `reports/definitions.CANCELLED` is where
#: the pair is kept.
_NOT_A_SALE = ("void", "credited")


def _bag_stands(db: Session, sale_id: int | None,
                seen: dict[int, bool] | None = None) -> bool:
    """Whether the sale a dispensing was made on still stands.

    A dispensing with NO sale behind it stands. Those are the imported ones -
    `importers/carexpress_scripts.py` and `realseed.py` write `Dispensing`
    rows directly and write no sale - and a 2024 script still has to be able
    to produce a label.
    """
    if not sale_id:
        return True
    if seen is not None and sale_id in seen:
        return seen[sale_id]
    sale = db.get(Sale, int(sale_id))
    stands = sale is not None and (sale.status or "") not in _NOT_A_SALE
    if seen is not None:
        seen[sale_id] = stands
    return stands


def _label_dispensing(db: Session, item, bag: int = 0, one: int = 0,
                      seen: dict[int, bool] | None = None):
    """The dispensing a label for this line speaks for, or None.

    A LABEL IS PRINTED FOR A BAG AND WAS BEING FETCHED FOR A SCRIPT.

    This read `item.dispensings[-1]` - the newest dispensing of the line,
    whether or not it still stands. A pharmacy reported it: three medicines
    dispensed, the claim reversed, then the same script dispensed again with
    two lines taken off the screen, and the one-item bag printed three
    stickers. Two of them named medicine that had gone back on the shelf,
    carried the patient's name, the date and a batch number, and belonged to
    no box in the bag.

    `reversed_at` alone does not find them. Reversing a claim, and voiding
    the sale, both leave the dispensing row standing - measured on the live
    estate, 0 dispensings carry `reversed_at` while 20 claims do - so the
    sale behind the bag has to be looked at as well.

    `bag` narrows to one sale, which is what a reprint button sitting on a
    dispensing means by "this dispensing". `one` narrows to a single
    dispensing row, for the imported history that has no sale to name.
    """
    runs = sorted(item.dispensings or [],
                  key=lambda d: (d.dispensed_at or datetime.min, d.id))
    runs = [d for d in runs if not getattr(d, "reversed_at", None)]
    if one:
        runs = [d for d in runs if d.id == int(one)]
    if bag:
        runs = [d for d in runs if (d.sale_id or 0) == int(bag)]
    runs = [d for d in runs if _bag_stands(db, d.sale_id, seen)]
    return runs[-1] if runs else None


def _labelled_items(db: Session, rx, wanted: set[int], bag: int = 0,
                    one: int = 0, seen: dict[int, bool] | None = None) -> list:
    """Which lines of this script get a label.

    Three answers, in the order a caller is believed:

      the lines it named     `item_ids`, which the dispensary sends because it
                             knows exactly what it just handed over
      the lines in one bag   `sale_id` or `dispensing_id`, which is what a
                             reprint button on a dispensing is about
      the newest bag         nothing said. The alternative - every line the
                             script has ever carried - is the fault above

    A script nobody has dispensed yet answers with all of its lines, because
    there is no bag to be about and the reprint dialog is also how somebody
    looks at a label before the medicine goes into a bag.
    """
    if wanted:
        return [i for i in rx.items if i.id in wanted]
    if seen is None:
        seen = {}
    live = {i.id: _label_dispensing(db, i, bag, one, seen) for i in rx.items}
    out = [i for i in rx.items if live[i.id] is not None]
    if bag or one:
        return out
    if not out:
        return list(rx.items)
    newest = max(out, key=lambda i: (live[i.id].dispensed_at or datetime.min,
                                     live[i.id].id))
    held = live[newest.id].sale_id
    if not held:
        # An imported dispensing has no sale, so there is no bag to group the
        # rest of the script by. The line itself is the bag.
        return [newest]
    return [i for i in out if (live[i.id].sale_id or 0) == held]


@router.get("/prescriptions/{rx_id}/labels", response_model=list[schemas.LabelOut])
def prescription_labels(
    rx_id: int,
    item_ids: str = "",
    sale_id: int = 0,
    dispensing_id: int = 0,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    # WHOSE NAME GOES ON THE STICKER. The session is the machine's; this is
    # whoever last put their code in. See `_dispenser`.
    acting: User = Depends(auth.acting_user),
):
    """Dispensing-label data for one bag — patient, directions, cautions, batch.

    FOR ONE BAG, and not for every line the script has ever carried. See
    `_labelled_items` for what was wrong and how a caller names the bag:
    `item_ids` where it knows the lines, `sale_id` or `dispensing_id` where it
    is about one dispensing, and nothing where it means the newest.

    Directions are expanded from shorthand before they leave here. A dispenser
    types `1t tds pc` because typing the sentence forty times a day is what
    makes people abbreviate the label itself, and the label is where a patient
    reads what to do. The shorthand belongs in the input; the words belong on
    the box.
    """
    sig.seed_if_empty(db)
    # The label is expanded from whatever is in the book, and the Proppharm
    # vocabulary is half of it now. Short-circuits on one indexed lookup once
    # the import has run, so this is not a cost per label.
    proppharm.seed(db)
    rx = db.get(Prescription, rx_id)
    if not rx:
        raise HTTPException(status_code=404, detail="Prescription not found")
    wanted = {int(i) for i in item_ids.split(",") if i.strip().isdigit()}
    # WHICH BAG. A dispensing names its own sale, so a screen holding a
    # dispensing row is answered about the bag that row belongs to - every
    # item that went out together, which is what somebody reprinting a bag
    # wants - rather than about that one line.
    bag = int(sale_id or 0)
    one = int(dispensing_id or 0)
    if one and not bag:
        held = db.get(Dispensing, one)
        if held is not None and held.sale_id:
            bag, one = int(held.sale_id), 0
    # ASKED ONCE PER SALE, not once per sticker. `_label_dispensing` has to
    # know whether the bag behind a dispensing still stands, and a script of
    # six boxes would otherwise ask the same question six times - plus once
    # more for the branch. Shared from here down.
    stands: dict[int, bool] = {}
    items = _labelled_items(db, rx, wanted, bag, one, stands)

    # Which shop is handing this over.
    #
    # Resolved once for the script rather than per item: every item on one
    # script goes out over the same counter, and asking the database again for
    # each of five boxes is five round trips for an answer that cannot change.
    branch = None
    first_dispensing = next(
        (d for d in (_label_dispensing(db, i, bag, one, stands)
                     for i in items)
         if d is not None), None)
    if first_dispensing is not None and first_dispensing.sale_id:
        sale = db.get(Sale, first_dispensing.sale_id)
        if sale is not None and getattr(sale, "branch_id", None):
            branch = db.get(Branch, sale.branch_id)
    if branch is None:
        # WHERE THE PERSON PRINTING IS STANDING, and only then the default.
        #
        # This went straight from "no sale yet" to `default_branch`, which is
        # the row flagged `is_default` - at this group, Central Avenue. A
        # pharmacist at Kwekwe printed a label for a script she was still
        # dispensing, before any sale existed, and the sticker came out
        # reading "Care Xpress Central Ave", 57 Central Avenue, Harare, with
        # Central Avenue's telephone number and [CX-CEN] stamped on it. A
        # patient rings the number on the box and reaches a shop 200km from
        # the one that served them.
        #
        # `standing_at` is the same resolver the till, the dispensary and the
        # inventory page use: the branch the request names, else the one shop
        # the person's scope comes to, else where they are placed, else the
        # only branch there is - and `default_branch` last, which is the
        # honest meaning of a default. The comment below is still true and is
        # now the LAST step rather than the first.
        #
        # A single-shop pharmacy has one branch and never chose it. Falling
        # back to the default is what makes the address on the sticker right
        # for the nine pharmacies in ten that will never open a second
        # counter.
        branch = db.get(Branch, branches.standing_at(db, user))

    def _address(b) -> str:
        """Street and city, without saying the city twice.

        Pharmacies write the town into the address field — "114 Samora Machel
        Avenue, Harare", and appending the city column to that gives
        "…Harare, Harare" on every sticker printed.
        """
        street = (b.address or "").strip().rstrip(",")
        city = (b.city or "").strip()
        if not city or street.lower().endswith(city.lower()):
            return street
        return f"{street}, {city}" if street else city

    branch_address = _address(branch) if branch else ""
    # Whose pharmacy this is: their own record, not the server's defaults.
    from ..services import pharmacy_identity
    identity = pharmacy_identity.of(db)

    labels = []
    for position, item in enumerate(items, start=1):
        product = item.product
        dispensing = _label_dispensing(db, item, bag, one, stands)
        batch_number = expiry = None
        # WHICH LINK IN THE CHAIN IS MISSING, NOT "no batch was recorded".
        #
        # A label names its batch, and the batch is four hops from here:
        # dispensing -> sale -> sale line -> batch allocation -> batch. Every
        # one of those four used to collapse into one sentence, "No batch was
        # recorded when this line was dispensed" - which is a dead end for the
        # person reading it, because three of the four are not something a
        # dispenser did or can undo. A pharmacy reported labels silently not
        # printing for cash patients and the message could not tell us which
        # hop had broken; this is so that it can.
        missing = ""
        if dispensing and not dispensing.sale_id:
            missing = ("This dispensing is not attached to a sale, so there is "
                       "no line to trace the batch through.")
        elif dispensing and dispensing.sale_id:
            sale_item = (
                db.query(SaleItem)
                .filter(SaleItem.sale_id == dispensing.sale_id, SaleItem.product_id == product.id)
                .first()
            )
            if sale_item is None:
                missing = (f"The sale for this dispensing has no line for "
                           f"{product.name}, so the batch cannot be traced.")
            elif not sale_item.allocations:
                missing = ("No stock was booked out against this sale line, so "
                           "there is no batch to name. The stock may have been "
                           "adjusted by hand rather than dispensed.")
            else:
                allocation = sale_item.allocations[0]
                if not allocation.batch:
                    missing = ("The stock booked out against this line points "
                               "at a batch that is no longer on file.")
                else:
                    batch_number = allocation.batch.batch_number
                    expiry = allocation.batch.expiry_date

        # A medicine label names the batch it came from and when that batch
        # expires, or it does not print. It used to print regardless, with the
        # batch and expiry lines simply left off — so a box could leave the
        # counter carrying nothing a recall could be traced by, and nobody would
        # know until the recall. Refused here, with the reason a dispenser can
        # act on, and refused again in the browser in case this is an older
        # server that sends no verdict.
        # WHAT WAS NEVER CAPTURED PRINTS AND SAYS SO; WHAT CAN BE CAPTURED
        # NOW IS HELD UNTIL IT IS.
        #
        # The rule was "a label names the batch it came from, or it does not
        # print", and it blocked three quite different situations with one
        # sentence. Only one of them is a dispenser's to fix.
        #
        # An imported dispensing has no sale line and no allocation at all -
        # `importers/carexpress_scripts.py` and `realseed.py` write `Dispensing`
        # rows directly and neither writes a `BatchAllocation` - so EVERY label
        # for a pre-RX5000 script was refused, permanently, and (because
        # `sendLabels` returned an empty message) silently. The batch rule
        # exists so a recall can be traced; a 2024 dispensing has no
        # traceability to protect, because no batch was ever written down.
        # There is nothing to hold out for.
        #
        # A batch that IS on file and simply has no expiry is fixable, in
        # seconds, by the person standing there - and it is current stock,
        # where a recall is a live concern. That one still waits.
        # NOTHING HERE REFUSES A LABEL ANY MORE.
        #
        # The reason somebody reprints from a dispensing's page is usually that
        # the sticker DID NOT COME OUT when the medicine was dispensed. So the
        # rule bit precisely when the label was needed, with a patient waiting,
        # over a fact nobody at the counter can supply.
        #
        # On history it bit for ever: an imported dispensing has no sale line
        # and no batch allocation at all - the importers write `Dispensing`
        # rows directly and write no `BatchAllocation` - so no label for a
        # pre-RX5000 script could print, and because `sendLabels` returned an
        # empty message the button did nothing and said nothing. Same for a
        # line whose stock was adjusted by hand, which is why it looked like it
        # was about cash patients.
        #
        # The batch rule existed so a recall could be traced. A sticker that
        # never printed traces nothing either, and the batch is on the
        # dispensing record whatever the sticker says. So it prints, and it
        # SAYS what is not on file: a missing batch line reads as a box whose
        # batch nobody thought to check, which is untrue. `missing` above is
        # kept - it is the precise wording for which link is absent.
        blocked_reason = ""
        batch_note = expiry_note = ""
        if dispensing is None:
            batch_note = "Not dispensed yet"
        elif missing or not batch_number:
            batch_note = "Batch not recorded"
        if expiry is None and dispensing is not None and not batch_note:
            expiry_note = "Expiry not recorded"

        labels.append(schemas.LabelOut(
            printable=not blocked_reason,
            blocked_reason=blocked_reason,
            batch_note=batch_note,
            expiry_note=expiry_note,
            patient_name=f"{rx.patient.first_name} {rx.patient.last_name}",
            patient_id_number=rx.patient.id_number,
            rx_number=rx.rx_number,
            product_name=product.name,
            strength=product.strength,
            dosage_form=product.dosage_form,
            quantity=item.quantity,
            dosage_instructions=sig.expand(db, item.dosage_instructions, user_id=user.id,
                          branch_id=getattr(user, "branch_id", None)) or "As directed by your doctor",
            warnings=_warnings(product),
            schedule=product.schedule or 0,
            schedule_code=schedule_policy.policy_for(product.schedule).code,
            batch_number=batch_number or "",
            expiry_date=expiry,
            repeats_remaining=max(0, item.repeats_allowed - item.repeats_used),
            next_repeat_date=item.next_repeat_date,
            doctor_name=rx.doctor.name if rx.doctor else "",
            dispensed_by=_dispenser(dispensing, acting),
            dispensed_at=(dispensing.dispensed_at if dispensing else datetime.utcnow()),
            pharmacy_name=identity["name"],
            pharmacy_reg_no=identity["reg_no"],
            pharmacy_address=identity["address"],
            pharmacy_phone=identity["phone"],
            manufacturer=(product.manufacturer or ""),
            item_number=position,
            item_count=len(items),
            # THE SAME NUMBER THE CLAIM CARRIES. The field is named for the
            # practice register because the label template is, but a label
            # naming one number while the claim beside it names another is
            # two answers to "who wrote this". 182 of this pharmacy's 187
            # numbered prescribers have the same string in both, and the
            # fourteen with an AHFoZ number and no practice number get a
            # number on the label where they had a blank.
            doctor_practice_no=_prescriber_number(rx.doctor),
            # Per unit, matching what the sale actually charged. This read the
            # pack price, so a label for twenty-one capsules said $1,050.
            unit_price=round(item.billed_per_unit(), 2),
            line_total=round(item.billed_per_unit() * (item.quantity or 0), 2),
            branch_code=(branch.code or "") if branch else "",
            # The branch's own name and number where it has them, the company's
            # where it does not — an empty line on a sticker is worse than a
            # slightly less specific one.
            branch_name=((branch.name or "") if branch else "") or identity["name"],
            branch_address=branch_address or identity["address"],
            branch_phone=((branch.phone or "") if branch else "") or identity["phone"],
            branch_reg_no=((branch.registration_no or "") if branch else "") or identity["reg_no"],
            dispensing_id=dispensing.id if dispensing else None,
        ))
    return labels


@router.get("/repeats/due", response_model=list[schemas.PrescriptionItemOut])
def repeats_due(days: int = 7, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    horizon = date.today() + timedelta(days=days)
    # The row is a script line, and the screen shows the medicine and the
    # patient beside it. Both were fetched one at a time: two hundred and thirty
    # lines came to three hundred and eighty-four queries and thirty-five
    # seconds in production, for a list a pharmacist opens every morning.
    return (
        db.query(PrescriptionItem)
        .options(
            joinedload(PrescriptionItem.product),
            joinedload(PrescriptionItem.prescription)
            .joinedload(Prescription.patient),
        )
        .filter(
            PrescriptionItem.next_repeat_date.isnot(None),
            PrescriptionItem.next_repeat_date <= horizon,
            PrescriptionItem.repeats_used < PrescriptionItem.repeats_allowed,
        )
        .order_by(PrescriptionItem.next_repeat_date)
        .all()
    )


# ---------------------------------------------------------------------------
# N-Repeats — scripts captured but not finished, so holding no Rx number
#
# Called "unfinished" until the dispensary asked for the trade's own name. The
# route keeps its path: an endpoint is not a label, and renaming a URL breaks
# every bookmark, integration and cached client for a word nobody sees.
#
# A capture interrupted by the phone, a query, or a patient who has gone back to
# the car for their card. The alternative to resuming is re-keying, and re-keying
# is where dispensing errors come from.
# ---------------------------------------------------------------------------

# Two segments so it cannot be swallowed by /prescriptions/{rx_id}, which is
# registered earlier and would otherwise match "unfinished" as an id.
@router.get("/prescriptions/queue/unfinished",
            response_model=list[schemas.PrescriptionOut])
def unfinished(mine_only: bool = False, limit: int = 100,
               db: Session = Depends(get_db),
               user: User = Depends(get_current_user)):
    """Scripts started and not finished. NEWEST FIRST.

    IT WAS OLDEST FIRST, on the reasoning that the stalest draft is the
    biggest risk. That is true of a report somebody reads once a week and
    wrong about this list, which is opened by the person who put a draft down
    ninety seconds ago because the phone rang. Asked for from the counter:
    "in the drafts tab, why isnt the list starting with the latest on the
    top". The thing you reach for is the thing you just had.

    AND THE OLD ORDER HAD A TRAP IN IT. The list is capped at `limit`, so
    oldest-first means that once a pharmacy has more drafts than the cap, the
    newest ones are not on the page at all - the ones somebody is actually
    coming back for. CareXpress holds twelve today, so nothing was being cut
    off and this is about reach rather than about loss; at a hundred and one
    it would have been about loss.

    The stale ones have not gone anywhere: they are at the bottom, and a
    draft nobody finishes is answered by the drafts tab's own count rather
    than by burying this morning's work under November's.
    """
    query = _rx_loaded(db.query(Prescription)).filter(Prescription.status == "draft")
    if mine_only:
        query = query.filter(Prescription.started_by_id == user.id)
    # `id` after `updated_at`, so two drafts saved in the same second have a
    # stable order and a row cannot swap places between two reads of the list.
    return (query.order_by(Prescription.updated_at.desc(),
                           Prescription.id.desc())
            .limit(limit).all())


@router.put("/prescriptions/{rx_id}/draft", response_model=schemas.PrescriptionOut)
def save_draft(rx_id: int, body: schemas.PrescriptionCreate,
               db: Session = Depends(get_db),
               user: User = Depends(get_current_user)):
    """Replace what a draft holds. This is what Temp Save writes.

    The item list is replaced wholesale rather than merged: a pharmacist editing
    a draft has the whole script in front of them, and a merge would silently
    keep a line they had just deleted.
    """
    rx = db.get(Prescription, rx_id)
    if not rx:
        raise HTTPException(status_code=404, detail="Prescription not found")
    if rx.status != "draft":
        raise HTTPException(
            status_code=400,
            detail=f"{rx.rx_number} is already a finished script. Use Alter Script "
                   "to change it, so the change is recorded rather than overwritten.")

    rx.patient_id = body.patient_id or rx.patient_id
    rx.doctor_id = body.doctor_id
    rx.notes = body.notes
    rx.date_prescribed = body.date_prescribed or rx.date_prescribed
    rx.updated_at = datetime.utcnow()

    # THE LINES ARE RECONCILED, NOT DELETED AND REBUILT.
    #
    # This used to delete every line and write the list again, which broke in
    # two separate ways and both of them reached a counter.
    #
    # THE 500. Eight tables point at `prescription_items` and not one of them
    # cascades. Deleting a line that anything still references is a
    # ForeignKeyViolation, and on 16 December 2026 at 02:41 that is exactly
    # what a dispenser got - mark 88868388, "Something went wrong at our end",
    # on `price_overrides_prescription_item_id_fkey`. They had agreed a price
    # on a line while capturing, saved the draft, and come back to finish it.
    # The override pointed at the line; the line was being deleted under it.
    #
    # THE STALE IDS. Every save re-issued the ids, so the console's `item_id`
    # on every row was dead the moment anybody pressed Save for later or
    # Finish capturing - which `Dispense.tsx` has a long comment about,
    # because the dispense that followed posted an empty list and was told
    # "No valid items selected".
    #
    # Matching on the PRODUCT is what the console already does everywhere
    # else, and `addItem` refuses a second row for the same medicine, so a
    # product names at most one line on a script. A line that stays keeps its
    # id and everything pointing at it stays valid; a line the screen no
    # longer holds is released and then deleted, which is what makes "replace
    # wholesale" still true from the dispenser's side.
    from ..models import ClaimComponent, PriceOverride

    wanted = {item.product_id: item for item in body.items}
    held = {existing.product_id: existing for existing in rx.items}

    going = [line for product_id, line in held.items()
             if product_id not in wanted]
    if going:
        ids = [line.id for line in going]
        # A DRAFT CANNOT HAVE SUPPLIED ANYTHING, and if one somehow has, the
        # save is refused in words rather than dying on a constraint. A
        # dispensing or a sale line is a fact about medicine that left the
        # shelf and it outranks a draft being tidied.
        from ..models import Dispensing, SaleItem
        supplied = (db.query(Dispensing)
                    .filter(Dispensing.prescription_item_id.in_(ids)).first()
                    or db.query(SaleItem)
                    .filter(SaleItem.prescription_item_id.in_(ids)).first())
        if supplied is not None:
            raise HTTPException(
                status_code=400,
                detail="A medicine taken off this draft has already been "
                       "dispensed or sold, so it cannot simply be removed. "
                       "Put it back, or reverse the dispensing first.")
        # The ingredients a line was billed as go with it; a price somebody
        # authorised does NOT - it is a record of an approval that happened,
        # and it is released from the line rather than destroyed.
        (db.query(ClaimComponent)
           .filter(ClaimComponent.prescription_item_id.in_(ids))
           .delete(synchronize_session=False))
        (db.query(PriceOverride)
           .filter(PriceOverride.prescription_item_id.in_(ids))
           .update({PriceOverride.prescription_item_id: None},
                   synchronize_session=False))
        for line in going:
            db.delete(line)
        db.flush()

    for item in body.items:
        product = db.get(Product, item.product_id)
        if not product:
            raise HTTPException(status_code=404,
                                detail=f"Product {item.product_id} not found")
        repeats = schedule_policy.effective_max_repeats(product.schedule,
                                                        item.repeats_allowed)
        claim_ok, claim_set = _hand_set_claim(db, user, item.claim_override_id,
                                              item.product_id)
        authorised, hand_set = _hand_set_price(db, user, item.price_override_id,
                                               item.product_id, rx_id=rx.id)
        line = held.get(item.product_id)
        if line is None:
            line = PrescriptionItem(prescription_id=rx.id,
                                    product_id=item.product_id)
            db.add(line)
        # EXPANDED ONCE, NOT ON EVERY SAVE - the same rule, and the same
        # reason, as `revise_script`. `sig.expand` is not idempotent because
        # this pharmacy's own `10ml` expands to "take 10ml (two medicine
        # spoons)": the expansion contains its own trigger, so running it
        # over text that has already been through it adds another "TAKE" and
        # another "(TWO MEDICINE SPOONS)" every time. Twelve of their codes
        # do this. A draft saved three times printed a label reading "TAKE
        # TAKE TAKE 10ML ... (TWO MEDICINE SPOONS) (TWO MEDICINE SPOONS)".
        #
        # The console sends back the text it was given, already expanded, so
        # an unchanged string is left exactly as it is and only something a
        # dispenser altered goes through the book.
        if item.dosage_instructions != line.dosage_instructions:
            line.dosage_instructions = sig.expand(
                db, item.dosage_instructions, user_id=user.id,
                branch_id=getattr(user, "branch_id", None))
        line.quantity = item.quantity
        line.repeats_allowed = repeats
        line.repeat_interval_days = item.repeat_interval_days
        line.auto_refill = item.auto_refill and repeats > 0
        # Falls back to the pharmacy's default where the line carries
        # none, so a dispenser corrects one field rather than typing
        # the same code all day. Blank by default: a pharmacy that
        # wants every diagnosis deliberate leaves the setting empty.
        line.icd10_code = ((item.icd10_code or "").strip().upper()
                           or _default_icd10(db))
        line.supply_days = item.supply_days
        line.no_claim = item.no_claim
        line.not_dispensed = item.not_dispensed
        # ONLY WHERE ONE WAS AUTHORISED THIS TIME. A line that keeps its id
        # keeps the price somebody already approved on it; writing `None`
        # over it because this save mentioned no override would throw an
        # authorisation away every time the draft was touched.
        if hand_set is not None:
            line.unit_price_override = hand_set
        if claim_set is not None:
            line.claim_override = claim_set
        db.flush()
        for stamped in (authorised, claim_ok):
            if stamped is not None:
                stamped.prescription_item_id = line.id
                stamped.used_at = datetime.utcnow()
        _bill_as_components(db, line, item.components, user)
    db.commit()
    db.refresh(rx)
    return rx


@router.get("/claim-form/calibration.pdf")
def claim_form_calibration(paper: str = "", db: Session = Depends(get_db),
                           _: User = Depends(get_current_user)):
    """A sheet to hold against a blank claim form, to see how far out it is.

    Registered ABOVE /prescriptions/{rx_id} would not matter here — it is a
    different prefix — but it is first in the file because it is the thing
    somebody does FIRST, once, before the real one is ever printed.
    """
    from fastapi.responses import Response

    from ..services import claim_form, claim_switch, config

    # THE PAD'S CALIBRATION IS NOT A PDF, FOR THE SAME REASON THE FORM IS NOT.
    #
    # `claim_form_escp.calibration` was written with the character-stream form
    # and had no route, so a pharmacy set up for its impact printer had the
    # one thing it needs most - a pattern to hold against the pre-printed
    # boxes - available only as a PDF measured in millimetres, against a
    # machine whose offsets are whole CHARACTERS and whole LINES. Calibrating
    # in the wrong unit is how a form ends up half a column out for ever.
    #
    # Same setting as the form itself decides which comes back, so a pharmacy
    # cannot calibrate on one grid and print on the other.
    want = (paper or config.text(db, "claimform.paper", "plain")).lower()
    if want in ("matrix", "dotmatrix", "dot_matrix", "escp", "lx350"):
        from ..services import claim_form_escp

        stream = claim_form_escp.calibration(offset=(
            int(config.number(db, "claimform.escp_columns", 0)),
            int(config.number(db, "claimform.escp_lines", 0))))
        return Response(stream, media_type="application/octet-stream", headers={
            "Content-Disposition":
                export_name.export_filename(
                    "Claim form calibration", extension="prn")})

    pdf = claim_form.calibration_sheet(offset=(
        config.number(db, "claimform.offset_x", 0.0),
        config.number(db, "claimform.offset_y", 0.0)))
    return Response(pdf, media_type="application/pdf", headers={
        "Content-Disposition": 'inline; filename="claim-form-calibration.pdf"'})


@router.get("/prescriptions/{rx_id}/claim-form.pdf")
def claim_form_pdf(rx_id: int, paper: str = "", db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    """The values alone, to print onto the pre-printed claim form.

    NOT a document. An overlay: an empty page the size of the stationery with
    the figures in the places the boxes are, so the form the pharmacy bought
    goes through the printer and comes out filled in. See services/claim_form.py
    for why the positions are data and why the offset exists.

    Built from the SALE, for the same reason the claim copy is: the script says
    what was asked for and the sale says what went out and at what price.
    """
    from fastapi.responses import Response

    from ..services import claim_form, claim_switch, config

    rx = db.get(Prescription, rx_id)
    if not rx:
        raise HTTPException(status_code=404, detail="Prescription not found")

    sale = (db.query(Sale).filter(Sale.id.in_(
        db.query(SaleItem.sale_id).join(
            PrescriptionItem, SaleItem.prescription_item_id == PrescriptionItem.id)
        .filter(PrescriptionItem.prescription_id == rx.id)))
        .order_by(Sale.id.desc()).first())
    if sale is None:
        raise HTTPException(
            status_code=400,
            detail="Nothing has been dispensed on this script yet, so there is "
                   "nothing to claim for.")

    patient = rx.patient
    claim = sale.claim
    pharmacy = db.get(Pharmacy, user.pharmacy_id)
    day, month, year = claim_form.split_date(sale.created_at)
    dob_d, dob_m, dob_y = claim_form.split_date(
        patient.date_of_birth if patient else None)

    # The surname and initials are separate boxes on the form, and a patient is
    # stored as a first name and a last name, so the initials are made rather
    # than looked up: the first letter of each given name.
    initials = ""
    if patient and patient.first_name:
        initials = "".join(w[0].upper() for w in patient.first_name.split() if w)

    values = {
        "patient_name": (f"{patient.first_name} {patient.last_name}".strip()
                         if patient else ""),
        "postal_address": (patient.address or "") if patient else "",
        "medical_scheme": (patient.medical_aid.name
                           if patient and patient.medical_aid else ""),
        "claim_date": sale.created_at.strftime("%d %b %Y") if sale.created_at else "",
        "member_surname": (patient.last_name or "") if patient else "",
        "member_initials": initials,
        "member_number": (patient.medical_aid_number or "") if patient else "",
        "gross_claimed": claim_form.money(
            claim.amount_claimed if claim else sale.total),
        "dependant_suffix": (patient.dependent_code or "") if patient else "",
        "birth_day": dob_d, "birth_month": dob_m, "birth_year": dob_y,
        # THE PRESCRIBER'S AHFoZ NUMBER, WHICH IS WHAT A FUNDER READS.
        #
        # This printed the practice number. The two come from two registers
        # and are not interchangeable: `_referring` has sent the AHFoZ number
        # on the wire since the day the switch worked, and the paper claim -
        # the one somebody hands across a counter or posts - was carrying the
        # other one. Where a funder cannot identify the prescriber the claim
        # is rejected, and the form gave them the number that does not
        # identify them.
        #
        # Measured at CareXpress, 16 December 2026: 1,387 prescribers on
        # file, 197 with an AHFoZ number, 187 with a practice number, and 182
        # where the two are the same string - so this changes the form for
        # the fourteen with an AHFoZ number and no practice number, and
        # leaves the rest exactly as they were.
        #
        # The practice number is the fallback rather than nothing, because
        # four prescribers have only that and a number a funder can look up
        # beats an empty box on paper a human reads.
        "doctor_no": _prescriber_number(rx.doctor),
        # THE PHARMACY'S NUMBER WITH THE FUNDER, FOUND THE SAME WAY A CLAIM
        # FINDS IT.
        #
        # This read `claimform.pharmacy_no` alone - the stationery setting -
        # and on this installation that has never been filled in, so the
        # box printed empty on every form a patient was handed. The number
        # is held: `company.ahfoz_number` is 270822 and has been since
        # October, and it is what every live claim is filed under.
        #
        # `claim_switch.provider_at` already resolves this, in an order it
        # argues for at length: a branch's own AHFoZ number beats the
        # company's, and the company's beats one typed for stationery,
        # because a group holds one per premises. Asking the same question
        # a second way is how two numbers come to disagree, so this asks
        # the same way - and falls back to the stationery setting, which is
        # what it used to read, for an installation that only has that.
        "pharmacy_no": (
            (claim_switch.provider_at(db) or {}).get("ahfoz_number")
            or config.text(db, "claimform.pharmacy_no", "")),
        "prescription_no": rx.rx_number or str(rx.id),
        "pharmacy_name": (pharmacy.name if pharmacy else ""),
        "doctor_name": (rx.doctor.name or "") if rx.doctor else "",
        "gross_total": claim_form.money(sale.total),
        "counsel_name": (patient.last_name or "") if patient else "",
        "counsel_date": sale.created_at.strftime("%d %b %Y") if sale.created_at else "",
        "footer_1": (pharmacy.name if pharmacy else ""),
        "footer_2": config.text(db, "company.trading_name", ""),
        "footer_3": config.text(db, "company.city", ""),
        "footer_4": config.text(db, "company.phone", ""),
    }

    directions = {i.id: (i.dosage_instructions or "") for i in rx.items}
    lines, counselling = [], []
    for item in sale.items:
        lines.append({
            "drug": item.description or "",
            # PRICE CODE is the funder's column for the national drug code, so
            # it is the NAPPI number where the line has one. A pharmacy's own
            # stock code is the fallback and is better than an empty column: a
            # clerk pricing the claim by hand has something to search on.
            "price_code": ((item.product.nappi_code or item.product.stock_code
                            or "") if item.product else ""),
            "quantity": str(int(item.quantity or 0)),
            "day": day, "month": month, "year": year,
            "charge": claim_form.money(item.line_total),
            "repeats": "",
        })
        said = sig.expand(db, directions.get(item.prescription_item_id, ""),
                          user_id=user.id,
                          branch_id=getattr(user, "branch_id", None))
        counselling.append(
            f"{item.description}: {said}".strip().rstrip(":"))

    # ON BLANK PAPER OR ONTO THE BOUGHT FORM.
    #
    # `paper=blank` draws the form as well as filling it in, for the day the
    # box of stationery runs out and for a pharmacy that would rather not carry
    # pre-printed stock. Everything else overlays the stationery, which is the
    # default because it is what the funders are used to receiving.
    #
    # One template either way: the same field positions, so a position fixed
    # for one is fixed for both and the two cannot drift apart.
    #
    # AND PLAIN PAPER IS WHAT COMES OUT WHEN NOBODY SAYS. The overlay was the
    # default and it is the one that can go wrong without anybody noticing: a
    # sheet printed at 97%, or a tractor loaded a line high, puts every value
    # in the wrong box and the form is spoiled rather than wrong in a way
    # somebody sees. The plain-paper form has nothing to line up with. A
    # pharmacy that buys the stationery says so once, on the settings screen.
    want = (paper or config.text(db, "claimform.paper", "plain")).lower()
    # THE PRINTER THEY ACTUALLY OWN.
    #
    # The pad is multi-part carbonless on continuous stationery and it goes
    # through an Epson LX-350, which is a nine-pin impact printer. A PDF
    # reaches that machine as a bitmap: forty seconds a form instead of three,
    # and - the part that matters - a driver that is entitled to scale the
    # page. "Fit to page" at 97% moves the foot of the form six millimetres
    # while the pre-printed boxes stay where they are, and the result looks
    # correct and has every figure in the wrong box.
    #
    # So this one is not a document at all. It is characters on the printer's
    # own 10-cpi, 6-lpi grid, sent raw, with nothing in the path that can
    # scale it. See services/claim_form_escp.py.
    if want in ("matrix", "dotmatrix", "dot_matrix", "escp", "lx350"):
        from ..services import claim_form_escp

        stream = claim_form_escp.render(
            values, lines, counselling,
            offset=(int(config.number(db, "claimform.escp_columns", 0)),
                    int(config.number(db, "claimform.escp_lines", 0))))
        stamp = (rx.rx_number or str(rx.id)).replace("/", "-")
        return Response(
            stream, media_type="application/octet-stream", headers={
                "Content-Disposition":
                    f'attachment; filename="claim-form-{stamp}.prn"'})
    if want in ("rx5000", "house", "ours"):
        from ..services import claim_form_rx

        pdf = claim_form_rx.render(values, lines, counselling)
    elif want in ("blank", "bond", "a4", "plain", "plain_paper"):
        pdf = claim_form.render_full(values, lines, counselling, paper="A4")
    else:
        pdf = claim_form.render(
            values, lines, counselling,
            offset=(config.number(db, "claimform.offset_x", 0.0),
                    config.number(db, "claimform.offset_y", 0.0)))
    stamp = (rx.rx_number or str(rx.id)).replace("/", "-")
    return Response(pdf, media_type="application/pdf", headers={
        "Content-Disposition": f'inline; filename="claim-form-{stamp}.pdf"'})


@router.get("/prescriptions/{rx_id}/claim-copy.pdf")
def claim_copy(rx_id: int, db: Session = Depends(get_db),
               user: User = Depends(get_current_user),
               # The copy carries "Dispensed by" too, and it goes to the
               # funder and the inspector. Naming the morning's sign-in on a
               # document somebody is asked to stand behind is the same
               # fault as naming them on the sticker.
               acting: User = Depends(auth.acting_user)):
    """The A4 copy of a dispensing — for the funder, the inspector, the file.

    Reads the SALE lines rather than the script, because the script says what
    was asked for and the sale says what went out and at what price. A copy
    built from the script would reprice itself every time the shelf price moved
    and could never settle an argument about what was charged in March.
    """
    from fastapi.responses import Response

    from ..services import claim_copy as copy_service

    rx = db.get(Prescription, rx_id)
    if not rx:
        raise HTTPException(status_code=404, detail="Prescription not found")

    sale = (db.query(Sale).filter(Sale.id.in_(
        db.query(SaleItem.sale_id).join(
            PrescriptionItem, SaleItem.prescription_item_id == PrescriptionItem.id)
        .filter(PrescriptionItem.prescription_id == rx.id)))
        .order_by(Sale.id.desc()).first())
    if sale is None:
        raise HTTPException(
            status_code=400,
            detail="Nothing has been dispensed on this script yet, so there is "
                   "no claim copy to produce.")

    directions = {i.id: (i.dosage_instructions or "") for i in rx.items}
    lines = [{
        "description": si.description,
        "quantity": si.quantity,
        "unit_price": si.unit_price or 0.0,
        "line_total": si.line_total or 0.0,
        "directions": sig.expand(
            db, directions.get(si.prescription_item_id, ""),
            user_id=user.id, branch_id=getattr(user, "branch_id", None)),
    } for si in sale.items]

    pharmacy = db.get(Pharmacy, user.pharmacy_id)
    # The same fault as the label above: a claim copy named the default shop
    # rather than the one that dispensed. `standing_at` falls back to the
    # default itself, so a single-shop pharmacy is unaffected.
    branch = db.get(Branch, branches.standing_at(db, user))
    patient = rx.patient
    pdf = copy_service.build(
        pharmacy=(pharmacy.name if pharmacy else settings.PHARMACY_NAME),
        pharmacy_reg=settings.PHARMACY_REG_NO,
        pharmacy_address=settings.PHARMACY_ADDRESS,
        rx_number=rx.rx_number or f"#{rx.id}",
        dispensed_at=sale.created_at,
        patient_name=(f"{patient.first_name} {patient.last_name}".strip()
                      if patient else ""),
        patient_id=(patient.id_number or "") if patient else "",
        medical_aid=(patient.medical_aid.name
                     if patient and patient.medical_aid else ""),
        membership_no=(patient.medical_aid_number or "") if patient else "",
        doctor_name=(rx.doctor.name or "") if rx.doctor else "",
        doctor_practice=(rx.doctor.practice_number or "") if rx.doctor else "",
        doctor_ahfoz=(getattr(rx.doctor, "ahfoz_number", "") or "") if rx.doctor else "",
        branch=(branch.name if branch else ""),
        dispensed_by=(acting.full_name or acting.username),
        lines=lines,
        total=sale.total or 0.0,
    )
    stamp = (rx.rx_number or str(rx.id)).replace("/", "-")
    return Response(pdf, media_type="application/pdf", headers={
        "Content-Disposition": f'inline; filename="claim-copy-{stamp}.pdf"'})


@router.post("/prescriptions/{rx_id}/finalise", response_model=schemas.PrescriptionOut)
def finalise(rx_id: int, db: Session = Depends(get_db),
             _user: User = Depends(get_current_user)):
    """Turn a draft into a real script, taking the next Rx number as it does.

    The checks that were skipped while it was a draft happen here, at the point
    the script becomes something that can be dispensed and entered in a register.
    """
    rx = db.get(Prescription, rx_id)
    if not rx:
        raise HTTPException(status_code=404, detail="Prescription not found")
    if rx.status != "draft":
        raise HTTPException(status_code=400, detail=f"{rx.rx_number} is already finished.")
    if not rx.doctor_id:
        raise HTTPException(status_code=400,
                            detail="A script needs a prescriber before it can be finished.")
    if not rx.items:
        raise HTTPException(status_code=400,
                            detail="A script with no items cannot be finished.")
    for item in rx.items:
        policy = schedule_policy.policy_for(item.product.schedule)
        if policy.route == "prohibited":
            raise HTTPException(
                status_code=400,
                detail=f"{item.product.name} is {policy.code} and cannot be "
                       "dispensed here.")

    rx.rx_number = helpers.next_number(db, Prescription, "RX", "rx_number")
    rx.status = "active"
    rx.finalised_at = datetime.utcnow()
    rx.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(rx)
    return rx


@router.delete("/prescriptions/{rx_id}/unused")
def give_back_the_number(rx_id: int, db: Session = Depends(get_db),
                         user: User = Depends(get_current_user)):
    """Give an Rx number back, because the dispensing it was taken for failed.

    WHY A NUMBER MUST NOT SURVIVE A FAILED DISPENSING.

    A script is written and then dispensed as two calls, and the number is
    taken by the first. So a refusal in the second - no stock on the shelf, a
    lot needing a supervisor, a pack with no date - left a numbered,
    undispensed script behind. The dispenser, whose intention has not changed,
    presses Dispense again with the same medicines on the screen, and is told
    its lines do not belong to that script. They are then being asked to do
    paperwork about a number they never chose and cannot free, in front of a
    patient, for a dispensing that did not happen.

    So the number goes back. `helpers.next_number` reads the highest issued
    number rather than counting rows, which is exactly what makes this safe:
    delete the newest script and the next caller is handed its number again.
    Nothing is renumbered and no gap is left.

    REFUSED UNLESS NOTHING HAPPENED. Every one of these is a reason a script
    is a record rather than a scrap:

      * anything dispensed against it - stock has moved and a register entry
        exists;
      * a sale raised from it - money has been asked for;
      * a claim on it - a funder has been told something;
      * any status past the two a fresh script holds.

    A script that fails any of them is cancelled, which is a different act with
    a different trail, and this says so rather than doing it quietly.
    """
    from .models import Claim as _Claim

    rx = db.get(Prescription, rx_id)
    if not rx:
        raise HTTPException(status_code=404, detail="Prescription not found")
    if rx.status not in ("pending", "new", "draft"):
        raise HTTPException(
            status_code=400,
            detail=f"{rx.rx_number or rx.id} is {rx.status}, so its number "
                   "stays with it. A script that went out is a record.")

    gone = (db.query(Dispensing)
            .join(PrescriptionItem,
                  Dispensing.prescription_item_id == PrescriptionItem.id)
            .filter(PrescriptionItem.prescription_id == rx.id).first())
    if gone is not None:
        raise HTTPException(
            status_code=400,
            detail=f"Medicine has already gone out against {rx.rx_number}, so "
                   "its number stays with it.")
    if db.query(Sale).filter(Sale.prescription_id == rx.id).first() is not None:
        raise HTTPException(
            status_code=400,
            detail=f"{rx.rx_number} has a sale against it, so its number "
                   "stays with it. Void the sale if it was rung up wrong.")
    if db.query(_Claim).filter(_Claim.prescription_id == rx.id).first() is not None:
        raise HTTPException(
            status_code=400,
            detail=f"A claim has been raised on {rx.rx_number}, so its number "
                   "stays with it.")

    ref = rx.rx_number or f"#{rx.id}"

    # WHAT HANGS OFF A LINE, CLEARED FIRST.
    #
    # A price override points at a prescription item by foreign key, so
    # deleting the line under it raised ForeignKeyViolation - the whole
    # request rolled back and the dispenser was left holding the number this
    # endpoint exists to give back, with "Something went wrong at our end"
    # on the screen. Six times on production before anybody traced it.
    #
    # It happens on exactly the scripts most likely to need the number back:
    # a dispenser prices a line by hand, the dispensing is then refused for
    # some other reason, and the override is now the thing stopping the
    # retry.
    #
    # DELETING THE OVERRIDE IS RIGHT HERE and would not be anywhere else. It
    # records who authorised a price on a line that never went out, on a
    # script being withdrawn as though it had never been written. Nothing
    # was sold at that price and nothing was claimed at it - the checks above
    # have already refused if either happened - so there is no decision left
    # for it to account for. Every other route to removing a line keeps it.
    from ..models import PriceOverride

    line_ids = [line.id for line in rx.items]
    cleared = 0
    if line_ids:
        cleared = (db.query(PriceOverride)
                   .filter(PriceOverride.prescription_item_id.in_(line_ids))
                   .delete(synchronize_session=False))
    for line in list(rx.items):
        db.delete(line)
    db.delete(rx)
    db.commit()
    # SAID, NOT SILENT. A hand-priced line disappearing is worth a word: the
    # dispenser priced it deliberately and will have to do it again.
    return {"given_back": ref, "prices_cleared": cleared,
            "says": (f"{ref} is free to use again."
                     + (f" {cleared} hand-set price"
                        f"{'s' if cleared != 1 else ''} on it went with it, "
                        f"so price those lines again."
                        if cleared else ""))}


@router.delete("/prescriptions/{rx_id}/draft")
def discard_draft(rx_id: int, db: Session = Depends(get_db),
                  _: User = Depends(get_current_user)):
    """Throw a draft away. Only ever a draft. A real script is cancelled, not deleted.

    Signed in, which it was not. This deletes a prescription row and asked for
    no credential at all, so the only thing standing between a stranger and a
    dispensary's drafts was that with nobody signed in there is no pharmacy in
    force, tenancy narrows the lookup to rows with no pharmacy, and it found
    nothing. That is protection by accident: it reads as a closed door and is
    not one, and it stops being even that the moment a draft carries a null
    tenant.
    """
    rx = db.get(Prescription, rx_id)
    if not rx:
        raise HTTPException(status_code=404, detail="Prescription not found")
    if rx.status != "draft":
        raise HTTPException(
            status_code=400,
            detail=f"{rx.rx_number} is a finished script and cannot be deleted. "
                   "A dispensed script is a record.")
    ref = rx.draft_ref
    db.delete(rx)
    db.commit()
    return {"discarded": ref}
