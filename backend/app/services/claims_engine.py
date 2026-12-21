"""Realtime medical aid claiming.

This is a simulated switch with the same request/response shape a real
integration (e.g. MediSwitch / Healthbridge) would use — swap `submit_claim`
for a real HTTP call when credentials are available.
"""
import json
import logging
from datetime import datetime

from sqlalchemy.orm import Session

from ..models import Claim, Patient, Sale
from . import claim_trail, currency
# Function-local everywhere else in this file; here it is read at the
# moment a held claim is written, and `nexus` imports nothing from
# this module, so there is no cycle to avoid.
from . import nexus

log = logging.getLogger("rx5000.claims")


def _next_claim_number(db: Session) -> str:
    """The next claim number, read from what has been issued.

    This counted claims and added one, which is the fault `helpers.next_number`
    was written to end and which its docstring describes at length. Claims were
    never moved over. A claim that is reversed leaves its number behind and
    drops the count, so the next dispensing to a medical aid is handed a number
    that already exists, the per-pharmacy unique index refuses the insert, and
    a pharmacist at the counter is told "Something went wrong at our end" in
    the middle of serving somebody. Reproduced on the demonstration database:
    CLM260900374, on an ordinary script for a scheme patient.
    """
    from ..helpers import next_number
    return next_number(db, Claim, "CLM", "claim_number")


def claimable_lines(sale: Sale) -> list:
    """The lines a scheme is actually being asked to pay for.

    A script is not all-or-nothing. One line may be cash by the patient's choice
    or the scheme's rule, and another may not have been supplied at all. Sending
    those to the funder either overclaims, which is fraud, however accidental —
    or invites a rejection that holds up the whole claim. Both are avoided by
    asking the line, not the script.
    """
    out = []
    for item in sale.items:
        flags = _line_flags(item)
        if flags.get("not_dispensed") or flags.get("no_claim"):
            continue
        out.append(item)
    return out


def _line_flags(item) -> dict:
    """Read the per-line billing decisions off the script line behind a sale line.

    A POS sale has no script behind it, so the flags simply do not apply there.
    """
    link = getattr(item, "prescription_item", None)
    if link is None:
        return {}
    return {"no_claim": bool(getattr(link, "no_claim", False)),
            "not_dispensed": bool(getattr(link, "not_dispensed", False)),
            "claim_override": getattr(link, "claim_override", None)}


def asked_of_the_funder(sale: Sale) -> float:
    """What the scheme is being asked for on this sale, in the base currency.

    THE CLAIMABLE LINES, NOT THE SALE'S TOTAL, and the difference is the whole
    of a mixed script. A dispenser can put two medicines on the aid and send the
    other two to the till - `claimable_lines` is what decides which, and it has
    said so since it was written: "sending those to the funder either
    overclaims, which is fraud, however accidental".

    Both claim-raising paths wrote `sale.total` here. On a whole-script claim
    that is the same number and nothing was ever wrong; on a mixed one it asks a
    medical aid to pay for the medicines the patient is paying for in cash,
    records it on the claim, and reconciles against it for months.

    A line's own `claim_override` is honoured through `asked_for`, because a
    dispenser who signed for "ask them for this much" meant it here too.
    """
    return round(sum(asked_for(item) for item in claimable_lines(sale)), 2)


def the_money_this_claim_is_in(db: Session, patient: Patient) -> tuple[str, float]:
    """The fund's currency and its rate, with the funder asked first.

    ONE QUESTION, ASKED ONCE, IN FRONT OF EVERY CLAIM THIS FILE WRITES.

    `currency.for_a_claim` prefers `patients.funder_fund_code` - the fund the
    funder's own platform named for that membership - and falls back to what
    this side can work out only when nobody has asked yet. That column is
    filled by `member_standing.the_fund_before_we_need_it`, and until now the
    only things that called it were the two fingerprint paths and a claim
    recorded by hand. A SWITCH CLAIM NEVER ASKED.

    So a patient whose fingerprint had not been taken reached the funder
    denominated by our own record of their scheme. MEASURED at Care Xpress on
    21 December 2026: of 207 claims whose patient the funder has since named a
    fund for, 36 carry a currency that fund disagrees with, and the four most
    recent - 17, 19 and 21 December, two of them sent to the switch - are
    exactly this: the column was empty when the claim was written and filled
    afterwards. CLM261200517 asked a ZiG vault for a membership First Mutual
    place on FMGUZW, their US dollar fund.

    It is not a second answer to the question. `for_a_claim` is still the only
    thing that decides, and this only makes sure the best evidence is on the
    patient record before it is asked. The three claim-writing paths in this
    file call it instead of `for_a_claim` so the ask cannot be remembered on
    one path and forgotten on the next - which is how this happened.

    CHEAP, AND IT NEVER RAISES. `the_fund_before_we_need_it` returns at once
    when the column is filled or was asked recently, so this is one member
    enquiry per patient and none thereafter; a funder who cannot be reached
    leaves exactly what this file concluded before it existed.
    """
    from . import claim_switch, member_standing
    try:
        member_standing.the_fund_before_we_need_it(
            db, patient, claim_switch.provider_at(db))
    except Exception:                                          # noqa: BLE001
        # A claim at a counter is not held up because a lookup would not go.
        log.exception("could not ask which fund patient %s is on before "
                      "pricing their claim", getattr(patient, "id", None))
    return currency.for_a_claim(db, patient)


def defer_claim(db: Session, sale: Sale, patient: Patient, reason: str) -> Claim:
    """Hold a claim rather than lose it.

    Created against the sale exactly as a submitted claim would be, so nothing
    downstream has to know it was held; it simply has not been sent yet. The
    patient is liable for the whole amount until it is, because promising them
    otherwise commits money the funder has not agreed to.
    """
    # Resolved once rather than per field: it reads the funder row and the
    # rate, and three fields below want the same answer.
    code, rate = the_money_this_claim_is_in(db, patient)
    claim = Claim(
        claim_number=_next_claim_number(db),
        sale_id=sale.id,
        patient_id=patient.id,
        medical_aid_id=patient.medical_aid_id,
        amount_claimed=currency.from_base(asked_of_the_funder(sale), code, rate),
        amount_approved=0.0,
        # NOT CONVERTED, AND NOT AN OVERSIGHT. The two above are what a fund
        # is being asked for, in its own money. This one is what the person at
        # the counter owes, its column says so, and `pos_router` collects it
        # at a till that works in the base currency.
        patient_liable=sale.total,
        # THE CURRENCY TRAVELS WITH THE AMOUNT. Carried on the claim so that
        # no screen which adds claims up has to remember the join — and the
        # short-payments screen did forget, reporting USD 15 and ZWG 2,000 as
        # 2,015.
        #
        # It is the FUND's currency and the amounts beside it have been
        # converted into it. Reading it off the sale instead put a dollar
        # figure under a ZiG code, which is the same mistake in the other
        # direction and a worse one: a claim is what the funder pays against.
        currency_code=code,
        status="deferred",
        # A HELD CLAIM IS NOT A REHEARSAL, AND THE SCREEN SAID IT WAS.
        #
        # `Claim.filed_as_test` defaults to True - rightly, for the reason
        # its own comment gives: nothing had been filed for real when the
        # column was added, and a real claim mistaken for a rehearsal
        # understates while the opposite has a pharmacy chasing money
        # nobody owes. A claim that is HELD is never sent, so nothing ever
        # corrected the default, and the result screen badged it TEST - in
        # production, on a live patient, beside a figure the counter was
        # being asked to collect.
        #
        # It is read from the same place `claim_switch` reads it when a
        # claim really goes, so a held claim and a sent one agree about
        # which estate this pharmacy is on. Where the switch is live this
        # is False and the badge goes; where it is not, the claim would
        # genuinely have been a rehearsal and the badge is right.
        filed_as_test=not nexus.live_claims(),
        deferred_reason=reason[:200],
        deferred_at=datetime.utcnow(),
        response_message=f"Held for later submission: {reason}",
    )
    db.add(claim)
    return claim


def record_by_hand(db: Session, sale: Sale, patient: Patient, *,
                   paid_by_line: dict, paid_currency: str = "",
                   funder_reference: str = "",
                   reason: str = "", by: str = "") -> Claim:
    """A claim the pharmacy already made on the funder's own platform.

    THE CASE. The switch was down, the scheme is one we do not route, or an
    authorisation had to be argued on the telephone - so somebody raised the
    claim on NH263 themselves and the funder has already answered. What this
    building still needs is the consequence of that answer: the shortfall at
    the till, the stock off the shelf, and a row the month's reconciliation
    can find. Typing it in is the whole of this function.

    NOTHING IS SENT. There is no gateway call here and there must never be
    one: the funder has this claim already, and sending it again is a
    duplicate against a member's benefit. `prescriptions_router` reaches this
    instead of `submit_claim`, never as well.

    THE MONEY, WHICH IS THE PART THAT CAN HURT
    ------------------------------------------
    `paid_by_line` is what the dispenser read off the funder's screen, and
    `paid_currency` is the money they read it in. The till is in the base
    currency. Subtracting one from the other is the mistake
    `Claim.patient_liable` carries a scar from: it "would have asked a
    patient for 53.16 for two dollars of amoxycillin, at the one rate where
    the mistake is 26 times the bill."

    So the funder's share is brought back across before it comes off the
    sale, exactly as `claim_switch._answered` does it for a real reply.

    AND THE MONEY IS STATED NOW, NOT ASSUMED. It used to be a convention -
    "the fund's currency" - written in this docstring and implemented in a
    React component, and those two halves do not ship together. The backend
    deploys on every push; the console only reaches a till when a release is
    published and the till installs it. For four days, from release 1.8.186
    on 12 December 2026 to 1.8.214 at 20:27 on the 15th, this function read
    these figures as the fund's money while every till was still sending the
    shop's. On a ZiG fund the funder's share came out a thirty-fifth of what
    was meant and the till asked the patient for the rest: three claims, USD
    228.29 over-asked, the largest 162.23 on a 194.00 sale.

    An empty `paid_currency` is an older console that did not say. The old
    assumption is kept - changing it would break the tills that DO send the
    fund's money - and it is written onto the trail, so a guess is visible
    rather than silent. See
    `qa/a-recorded-claim-is-read-in-the-money-it-was-typed-in.py`.

    A LINE WITH NO AMOUNT IS NOT A LINE PAID NOUGHT
    -----------------------------------------------
    Three different things, and the arithmetic only treats two of them
    alike:

      not ticked        the funder was never asked. `claimable_lines`
                        already drops it, so it is not in here at all and
                        the patient pays it as cash.
      ticked, 0.00      the funder was asked and allowed nothing. A refusal,
                        and worth having on the record as one.
      ticked, no entry  nobody has typed it yet. The patient pays it for now
                        and the line says so in words rather than showing a
                        nought, which would read as the funder refusing it.

    The caller is expected to have warned about the third - see the Record
    button - but it is handled here rather than rejected, because a part
    recorded claim is better than a dispensing that would not finish.
    """
    code, rate = the_money_this_claim_is_in(db, patient)
    claimable = claimable_lines(sale)
    base = currency.base_code()

    def in_fund(amount: float) -> float:
        return round(currency.from_base(float(amount), code, rate), 2)

    #: WHAT THE PERSON SAID THEY WERE TYPING IN - ANY MONEY THIS SHOP CAN
    #: PRICE, NOT TWO.
    #:
    #: This used to understand exactly two answers: the fund's own money and
    #: the shop's. That held while a scheme row decided the fund, because the
    #: two were then the only moneys in the room.
    #:
    #: IT STOPPED HOLDING ON 21 DECEMBER 2026, when a claim began asking the
    #: funder which fund the member is on. First Mutual answer ELIGIBLE on
    #: FMGUZW - their US DOLLAR fund - for members whose row here reads FIRST
    #: MUTUAL HEALTH ZWG. The claim is then held in USD and the till is in
    #: USD, so "the fund's money" and "the shop's money" became the SAME
    #: CODE - and a dispenser reading a ZiG figure off the funder's screen
    #: had no way left to say so. Four claims were refused at the counter
    #: that morning with "the funder cannot have allowed 210.00 on a line
    #: billed at 8.00" and nothing on the screen to answer it with.
    #:
    #: The refusal was RIGHT: nobody allows USD 210 on a USD 8.00 line, and
    #: the old behaviour took that 210 as ZWG against ZWG 280 and billed the
    #: patient from it. What was wrong was that it could not be answered.
    #:
    #: So any currency with a rate on record is accepted and converted. A
    #: code this shop cannot price is still refused rather than guessed -
    #: inventing a rate is the exact thing this field exists to stop - and
    #: the trail says what was assumed.
    stated = currency.tidy_code(paid_currency)
    typed_in = ""
    if stated:
        try:
            typed_rate = (1.0 if stated == currency.tidy_code(base)
                          else currency.current_rate(db, stated))
            typed_in = stated
        except currency.CurrencyError:
            typed_rate = 0.0
    else:
        typed_rate = 0.0
    if not typed_in:
        # Nothing usable was said, so the documented contract stands: the
        # figures are in the fund's own money.
        typed_in, typed_rate = currency.tidy_code(code), float(rate)
    assumed = "" if stated == typed_in and stated else (
        "The console did not say which money these figures were in"
        if not stated else
        f"The console said {stated}, which this shop has no rate for, so "
        f"the figures were read as {typed_in}")
    #: Kept because the trail and the screens below both read it: whether
    #: what was typed was the till's money rather than the fund's.
    in_the_shops_money = (typed_in == currency.tidy_code(base)
                          and typed_in != currency.tidy_code(code))

    def as_the_fund_sees_it(amount: float) -> float:
        """One typed figure, in the money this claim is held in."""
        if typed_in == currency.tidy_code(code):
            return round(float(amount), 2)
        # Through base, because that is the only rate either currency has.
        return round(currency.from_base(
            currency.to_base(float(amount), typed_in, typed_rate),
            code, rate), 2)

    lines: list[dict] = []
    allowed = 0.0
    unpriced = 0
    for number, item in enumerate(claimable, start=1):
        gross = in_fund(asked_for(item))
        said = paid_by_line.get(str(item.product_id))
        if said is None:
            unpriced += 1
            nett = None
            pays = None
        else:
            nett = round(max(as_the_fund_sees_it(said), 0.0), 2)
            # A FUNDER CANNOT ALLOW MORE THAN WAS ASKED, AND THE OLD
            # ARITHMETIC TURNED THAT INTO A SHORTFALL OF NOTHING.
            #
            # This was floored - `max(gross - nett, 0.0)` - on the reasoning
            # that an over-allowance is a typo and the place to catch a typo
            # is the field it is typed into. Nothing caught it there, so the
            # typo became a zero: the patient owed nothing, the till asked
            # for nothing, the result page drew blank labels, and the only
            # trace was a claim saying a funder had allowed more than the
            # bill.
            #
            # 16 December 2026: a ZiG fund's claim was denominated in US
            # dollars, so 770 read off the funder's screen was taken as
            # 770.00 USD against a 30.00 sale. `max(30 - 770, 0)` is nought.
            # A patient went to the till owing nothing on a script they owed
            # 8.00 on, and a pharmacist spent an afternoon on it.
            #
            # So it refuses, by name, with both figures. A dispenser holding
            # the funder's screen can tell in one glance whether they typed
            # the wrong money or the wrong number; nobody can tell anything
            # from a blank field an hour later. The tolerance is a cent,
            # because rounding across a rate genuinely lands there - see
            # CLM261100075, 770.76 against 770.75.
            if nett > gross + 0.01:
                # THE REFUSAL NAMES THE CLAIM'S MONEY, ALWAYS, AND SAYS
                # WHAT TO TYPE.
                #
                # It used to explain only where the fund's money differed
                # from the till's, on the reasoning that there was nothing
                # to confuse otherwise. Since a claim began asking the
                # funder which fund a member is on, the commonest cause of
                # this refusal is a claim held in the TILL's own currency -
                # First Mutual answer ELIGIBLE on their US DOLLAR fund for
                # members whose row here reads ZWG - so the two agreed, the
                # sentence was suppressed, and a dispenser copying ZiG off
                # the funder's portal got a bare contradiction.
                #
                # Reported from a counter on 21 December 2026: "the funder
                # cannot have allowed 210.00 on a line billed at 8.00",
                # four times in a morning, with the scheme chip reading USD
                # a few inches above it and nothing joining the two up.
                #
                # IT DOES NOT OFFER TO CONVERT, and that is deliberate.
                # 210.00 against 8.00 is 26.25 to the dollar, which is
                # First Mutual's own rate; this pharmacy's is 35. Doing the
                # arithmetic for them would record 6.00 where the funder
                # allowed 8.00 and send the patient to the till for the
                # difference - the same fault in a politer coat. It names
                # the money and lets the person holding the advice answer.
                raise ValueError(
                    f"{item.description or 'This line'}: "
                    f"{nett:,.2f} is more than the {gross:,.2f} this line is "
                    f"billed at. This claim is in {code} - enter what the "
                    f"funder allowed in {code}. Nothing has been recorded.")
            allowed += nett
            pays = round(max(gross - nett, 0.0), 2)
        script = getattr(item, "prescription_item", None)
        lines.append({
            "line_number": number,
            "code": "",
            "product_id": item.product_id,
            "description": item.description or "",
            "icd10": (getattr(script, "icd10_code", "") or "").strip(),
            "directions": (getattr(script, "dosage_instructions", "") or "").strip(),
            "quantity": item.quantity,
            "gross": gross,
            "their_gross": None,
            "nett": nett,
            "patient_pays": pays,
            # OURS, AND SAID SO. Every figure on this line was worked out in
            # this building from one number somebody typed. The result screen
            # draws that distinction already and it has never mattered more
            # than it does here.
            "patient_pays_is_ours": True,
            "status": "" if nett is None else ("refused" if nett <= 0 else "paid"),
            "said": ("No amount has been recorded for this medicine yet."
                     if nett is None else ""),
            "answered": nett is not None,
            "said_is_about_the_claim": False,
            "funder_reference": funder_reference or "",
            "values": [],
        })

    asked = in_fund(asked_of_the_funder(sale))
    allowed = round(allowed, 2)
    # Back into the shop's money before it touches the sale - see above.
    theirs = (allowed if rate == 1.0
              else currency.to_base(allowed, code, rate))
    whole = round(float(sale.total or 0.0), 2)
    liable = round(min(max(whole - theirs, 0.0), whole), 2)

    # THE EXISTING VOCABULARY, NOT A NEW WORD FOR IT.
    #
    # For every purpose that counts money this claim IS answered: part of it
    # was allowed and the rest is the patient's. A fifth status would have to
    # be taught to every report, filter and queue that reads this column, and
    # each one would have to decide again whether it counts as paid. It does.
    # What differs is who established it, and that is `recorded_by_hand`.
    if asked and allowed <= 0:
        status = "rejected"
    elif allowed + 0.005 >= asked:
        status = "approved"
    else:
        status = "partial"

    claim = Claim(
        claim_number=_next_claim_number(db),
        sale_id=sale.id,
        patient_id=patient.id,
        medical_aid_id=patient.medical_aid_id,
        amount_claimed=asked,
        amount_approved=allowed,
        patient_liable=liable,
        currency_code=code,
        status=status,
        recorded_by_hand=True,
        # NOT A REHEARSAL, and this is the one path where that default is
        # wrong. `filed_as_test` is True by default because nothing had been
        # filed for real when the column was added - but a manual claim is a
        # claim the pharmacy really did raise on the funder's platform and
        # really does expect to be paid for. Marking it as a test would hide
        # it from every screen that asks what is owed.
        filed_as_test=False,
        # THEIR NUMBER FOR IT. `claim_matching` reads this alongside our own
        # claim number, because their remittance quotes theirs.
        authorisation=(funder_reference or "")[:40],
        submitted_at=datetime.utcnow(),
        response_message=_recorded_said(allowed, asked, code, unpriced, reason),
    )
    db.add(claim)
    db.flush()

    capture = {
        "funder": getattr(getattr(patient, "medical_aid", None), "name", "") or "",
        "status": status,
        # FALSE, AND IT HAS TO STAY FALSE. Our gateway was never asked, and
        # the one thing this screen must never do is show a figure nobody
        # here verified under a heading that says the funder sent it. The
        # result screen reads `recorded_by_hand` first and says what this
        # actually is - see `ClaimCapture.badge`.
        "from_the_funder": False,
        "recorded_by_hand": True,
        "claim_number": funder_reference or claim.claim_number,
        "authorisation": funder_reference or "",
        "member_number": patient.medical_aid_number or "",
        "suffix": patient.dependent_code or "",
        "captured_at": claim.submitted_at,
        "money_per_line": any(line["nett"] is not None for line in lines),
        "lines": lines,
        "totals": {
            "currency": code,
            "gross": asked,
            "asked_for": asked,
            "nett": allowed,
            "patient_pays": round(max(asked - allowed, 0.0), 2),
            "patient_pays_is_ours": True,
            "levy": 0.0,
            "dispensing_fee": 0.0,
            "professional_fee": 0.0,
            "discount": 0.0,
        },
        "messages": [],
    }
    claim.capture_json = json.dumps(capture, default=str)

    claim_trail.record(
        db, claim.id, "recorded_by_hand", source="person", by=(by or "")[:50],
        currency=code, amount=allowed,
        said=(f"Raised on the funder's own platform and recorded here"
              + (f" as {funder_reference}" if funder_reference else "")
              + (f". {reason}" if reason else ".")
              + (f" {unpriced} line(s) have no amount recorded."
                 if unpriced else "")
              # THE ASSUMPTION, WHERE ONE WAS MADE. A figure read in the
              # wrong money is the one mistake on this path that can hand
              # somebody a bill many times what they owe, so when nobody
              # said which money it was, the record says that nobody said.
              + (f" {assumed}, so they were read as {code}."
                 if assumed else
                 (f" Typed in {stated} and converted to {code}."
                  if in_the_shops_money else ""))))
    db.flush()
    return claim


def _recorded_said(allowed: float, asked: float, code: str,
                   unpriced: int, reason: str) -> str:
    """The sentence on a claim nobody here sent. Says who worked it out."""
    said = (f"Recorded by hand from the funder's own platform: "
            f"{code} {allowed:.2f} allowed of {code} {asked:.2f}.")
    if unpriced:
        said += (f" {unpriced} line(s) have no amount recorded, so the "
                 f"patient is carrying them for now.")
    if reason:
        said += f" {reason}"
    return said[:2000]


def submit_deferred(db: Session, claim: Claim) -> Claim:
    """Send a claim that was held, to the funder, or leave it held.

    THE PRESS ON THE DEFERRED SCREEN HAS TO ACTUALLY SEND SOMETHING.

    This used to call the local adjudication and then stamp `submitted_at`, so
    a held claim pressed on that screen came back `approved` without anything
    leaving the building - the same fault as `submit_claim` had, in the one
    place a user goes specifically to get a claim sent. A pharmacist clearing
    the deferred list was manufacturing approvals one press at a time.

    It asks the switch. If the switch carries it, the funder's own answer is
    on the claim and the hold is over. If it still cannot go, the claim stays
    held with the reason refreshed, because the reason is usually the thing
    the pharmacist is about to fix.
    """
    from . import claim_switch

    if claim.status != "deferred":
        raise ValueError(f"{claim.claim_number} is {claim.status}, not deferred.")
    sale = claim.sale
    patient = claim.patient
    claim.submit_attempts = (claim.submit_attempts or 0) + 1

    # THE PRESS THAT SENDS THEM ALL IS WHERE A REPEAT GOES OUT TWICE.
    # A held claim is sent from a screen built for clearing the list, so the
    # same check that held it has to run here too, or one press undoes it.
    # Worked out once and used twice, for the same reason as in
    # `submit_claim`: `route` asks the funder, and the hold below quotes it.
    to = claim_switch.route(db, patient, sale)
    repeat = claim_switch.already_paid_for(db, sale, patient, known_route=to)
    sent = (None if repeat else
            claim_switch.send(db, sale, patient, claim, known_route=to))
    if sent is not None:
        # The funder answered, refused, or could not be reached, and
        # `claim_switch` has written which on the claim and in its trail.
        claim.deferred_reason = None
        claim.deferred_at = None
        claim.submitted_at = datetime.utcnow()
        db.commit()
        return claim

    # STILL NOWHERE TO SEND IT, so it is still held. `submitted_at` is left
    # alone: a date in that column with no funder behind it is what made a
    # claim read as sent on a screen that was built to list the unsent.
    stayed = to
    said = repeat or stayed.said
    held_in, held_at = currency.as_claimed(db, claim)
    _not_sent(claim, sale, patient, code=held_in, rate=held_at)
    claim.status = "deferred"
    claim.deferred_reason = said[:200]
    claim.deferred_at = datetime.utcnow()
    claim.response_message = (
        f"Still held, and still not sent to {patient.medical_aid.name}. "
        f"{said} {claim.response_message or ''}").strip()
    claim_trail.record(db, claim.id, "deferred", at=claim.deferred_at,
                       currency=claim.currency_code,
                       amount=claim.amount_claimed, said=said)
    db.commit()
    return claim


#: What a scheme covers, as one rule used in two places.
#:
#: It was written inline inside the claim answer, which meant the only way to know
#: what a patient would owe was to dispense the medicine and find out. The
#: dispensary needs the same answer *before* that — a dispenser handing over a
#: bag says "that is four dollars at the till", and cannot say it from a figure
#: that does not exist yet.
#:
#: The obvious source for that estimate was `pricing.price_basket`, which
#: already computes a patient portion. It is the wrong number and would have
#: been a bad bug: that service models the scheme's *regulated* price — a fee
#: model, a professional fee, a levy and an MMAP cap — while the sale a claim is
#: raised against is billed at shelf price. Two coherent calculations of two
#: different things. Showing one as the other is arithmetic on mismatched data,
#: and it would have been wrong by a plausible-looking margin on every scheme
#: line, which is the kind of wrong nobody catches.
#:
#: So the estimate calls this, and so does the adjudication. They cannot drift,
#: because there is nothing to drift from.
#:
#: THE TWO NUMBERS THAT USED TO BE HERE, AND WHAT THEY COST.
#:
#: `MEDICINE_COVER = 1.0` and `FRONT_SHOP_COVER = 0.8` were a stand-in funder,
#: from when this software was the only adjudication there was. They knew
#: nothing about any particular scheme, and by the end they survived in one
#: place: the function that answered a claim when no switch had answered it.
#:
#: Which means that for a scheme with no fund link, a medicine line was
#: "covered in full", `patient_liable` came out at 0.00, the claim was filed
#: `approved`, and the sale completed with nothing taken at the till - against
#: a claim that could not be sent to anybody, ever. Measured at CareXpress on
#: 24 October 2026: eight claims, 381.89 of stock handed over against a
#: promise no funder had made, 320.00 of it on one Alliance dispensing.
#:
#: The estimate the dispensary shows had already been fixed on exactly these
#: grounds - a scheme with no recorded terms returns `basis: "unknown"`,
#: `scheme_pays: 0.0` and "The claim decides what the patient pays" - so the
#: engine was contradicting, three seconds after the fact, the one figure
#: `estimate` exists to agree with.
#:
#: There is no house rule now. Where the pharmacy has recorded a scheme's
#: terms, those terms are a real agreement and are worked out from. Where it
#: has not, nothing is worked out: the patient is liable for the whole amount
#: and the claim is held until somebody can actually send it. That is the rule
#: `defer_claim` has stated all along, four hundred lines above - "promising
#: them otherwise commits money the funder has not agreed to".


def recorded_terms(scheme) -> tuple[float, float, float] | None:
    """(discount %, levy %, fixed levy) the pharmacy has recorded, or None.

    All three zero is read as NOTHING RECORDED rather than as full cover,
    because in this schema the two are the same row. Every scheme starts at
    zero on the day it is created, and a new scheme is the one most likely to
    have nobody who knows its terms yet - so reading zero as "this scheme pays
    everything" would put the most confident possible figure in front of a
    dispenser on the least information. `credit_limit` next to it already
    reads its own zero the same way, for the same reason.
    """
    if scheme is None:
        return None
    discount = float(scheme.discount_percent or 0.0)
    percent = float(scheme.levy_percent or 0.0)
    fixed = float(scheme.levy_fixed or 0.0)
    if discount == 0.0 and percent == 0.0 and fixed == 0.0:
        return None
    return discount, percent, fixed


def patient_share(scheme, claimed_total: float) -> float | None:
    """What this scheme's own terms leave to the patient, or None if unknown.

    The same levy rule `pricing.price_line` applies - the greater of the fixed
    amount and the percentage, taken after the scheme's discount, never more
    than the claim - because it is the same levy, and two readings of one
    scheme's terms would disagree in front of a patient eventually.

    The discount is the pharmacy's, not the patient's: it reduces what the
    scheme is billed, so it belongs in the base the percentage is taken on and
    nowhere else. Adding it to the patient's share would charge somebody for a
    discount their scheme negotiated.
    """
    terms = recorded_terms(scheme)
    if terms is None:
        return None
    discount, percent, fixed = terms
    after = round(claimed_total - claimed_total * discount / 100.0, 2)
    levy = round(max(fixed, after * percent / 100.0), 2)
    return min(max(levy, 0.0), max(after, 0.0))


def asked_for(item) -> float:
    """What the scheme is being asked for on one sale line.

    The line total, unless somebody set the claim by hand and signed for it.
    The override does not change what the line COSTS — the patient covers the
    difference — so this is the only place it belongs: it moves what the funder
    is asked for and leaves the sale alone.

    Read off the script line rather than passed in, because every path that
    adjudicates a claim comes through here and one that took the line total
    directly would bill the funder a figure the screen never showed.
    """
    override = _line_flags(item).get("claim_override")
    if override is None:
        return float(item.line_total or 0.0)
    # Never more than the line is worth. The endpoint refuses it and the column
    # is a float somebody could have written directly.
    return round(min(float(override), float(item.line_total or 0.0)), 2)


def estimate(db, patient, lines: list[tuple]) -> dict:
    """What the scheme will carry and what the patient will owe, before dispensing.

    `lines` are (product, quantity) as they stand on the script being built, and
    are priced the way the sale will be priced, because an estimate that does
    not agree with the sale three seconds later is worse than no estimate.

    Per UNIT: a script quantity is a count of tablets, and `unit_price` is what
    a pack costs despite its name. Multiplying the two told a patient their
    twenty-one capsules would come to $1,050 and then charged them $1.05 — or,
    before the sale was fixed too, actually took the $1,050.

    A line may also carry the two things a dispenser can set by hand and sign
    for, as (product, quantity, each, claim). Both are optional and both are
    None on almost every line, meaning "off the shelf, and ask the funder for
    what the line comes to".

    They are here because they were NOT, and the sentence two paragraphs above
    was therefore untrue. `_not_sent` reads both off the sale through
    `asked_for`, so an authorised price reached the till and the claim, and
    this — the figure the dispenser reads while agreeing the money with the
    patient in front of them — went on quoting the catalogue. A script whose
    line had been authorised at $1.11 each showed a gross of $0.76 in the
    finish dialog and $2.55 on the row above it. The estimate disagreeing with
    the sale is exactly what this function exists not to do.

    A claim override never exceeds what the line comes to, the same clamp
    `asked_for` applies, because the endpoint that records one refuses a bigger
    figure and the column behind it is a float somebody could have written
    directly.
    """
    priced, claimed = [], []
    for line in lines:
        product, qty = line[0], line[1]
        each = line[2] if len(line) > 2 else None
        claim = line[3] if len(line) > 3 else None
        # And whether this line is going to the funder at all, which is the
        # dispenser's to decide per line. A line taken off the claim is still
        # SOLD - it is in the total and the patient pays for it - it is simply
        # not asked of the scheme. Same rule `claimable_lines` applies to the
        # sale once it exists; this is the estimate saying the same thing
        # before the medicine has gone, so the figure the dispenser reads to
        # the patient is the figure the till will ask for.
        off_aid = bool(line[4]) if len(line) > 4 else False
        unit = product.per_unit() if each is None else float(each)
        amount = round(unit * max(1, int(qty or 1)), 2)
        priced.append((product, amount))
        # What the FUNDER is asked for, which the price does not decide. A hand
        # set claim moves this and leaves the line's own cost alone; the patient
        # covers the difference.
        claimed.append((product, 0.0 if off_aid
                        else (amount if claim is None
                              else round(min(float(claim), amount), 2))))
    total = round(sum(amount for _, amount in priced), 2)

    # No membership is not a small shortfall, it is the whole bill. Said the
    # same way `_not_sent` says it, so the estimate does not promise cover
    # that the claim will refuse three seconds later.
    if not patient or not patient.medical_aid_id or not patient.medical_aid_number:
        return {
            "total": total, "claimed": 0.0,
            "scheme_pays": 0.0, "patient_pays": total,
            "covered": False, "basis": "none",
            "why": ("No active membership on file, so the patient pays the "
                    "whole amount." if patient and patient.medical_aid_id
                    else ""),
        }

    scheme = patient.medical_aid
    name = scheme.name if scheme else "the scheme"
    claimable_total = round(sum(amount for _, amount in claimed), 2)
    share = patient_share(scheme, claimable_total)

    # NO TERMS ON FILE MEANS NO FIGURE, NOT A GUESSED ONE.
    #
    # This used to answer from `_apply_rule` - medicine in full, everything
    # else at four fifths - whoever the scheme was and whatever had been agreed
    # with it. The dispensary printed the result as "estimated shortfall" with
    # a money figure in bold, and a dispenser reads a figure in bold out loud.
    # It was a house constant wearing a scheme's name.
    #
    # So where the pharmacy has recorded what this scheme leaves to the
    # patient, that is quoted. Where it has not, the honest answer is that
    # nobody here knows until the claim is answered, and `basis` says which of
    # the two this is so the screen can say it in words instead of printing a
    # number with nothing behind it.
    if share is None:
        return {
            "total": total, "claimed": claimable_total,
            "scheme_pays": 0.0, "patient_pays": total,
            "covered": True, "basis": "unknown",
            "scheme": scheme.name if scheme else "",
            # SHORT, because a dispenser reads this with a patient at the
            # counter. What it used to say - which terms are recorded, when
            # the figure becomes known, what the till does meanwhile - was
            # three true sentences explaining a number nobody had disputed.
            "why": f"The claim decides what the patient pays.",
        }

    approved = round(min(claimable_total - share, claimable_total, total), 2)
    return {
        "total": total,
        # What the funder is ASKED for, which is known whoever they are: it is
        # what the pharmacy is about to bill. Separate from what they will PAY,
        # which only their own adjudication settles.
        "claimed": claimable_total,
        "scheme_pays": max(approved, 0.0),
        "patient_pays": round(total - max(approved, 0.0), 2),
        "covered": True,
        "basis": "terms",
        "scheme": scheme.name if scheme else "",
        "why": "",
    }


def _not_sent(claim: Claim, sale: Sale, patient: Patient, *,
              code: str = "", rate: float = 1.0) -> None:
    """The figures on a claim nobody has answered, which settle nothing.

    THIS FUNCTION USED TO ADJUDICATE, AND IT HAD NO BUSINESS DOING SO.

    It was called `_adjudicate`, and for a scheme with no recorded terms it
    reached for a house constant that covered medicine in full. A claim no
    funder could be shown therefore came out `approved`, with `patient_liable`
    at 0.00, and the sale completed with nothing taken. Eight of them at
    CareXpress by 24 October 2026, 381.89 of stock, one of them 320.00.

    A pharmacy cannot settle a claim. Only the funder who owes the money can,
    and where no funder has been asked the honest position is the one
    `defer_claim` has always taken: the patient is liable for the whole
    amount, and the claim waits until it can be sent.

    So two cases, and no third:

    - The pharmacy has RECORDED this scheme's terms. That is a real agreement,
      written down by somebody here who knows it, and splitting the bill by it
      is legitimate. The status is still held, because the terms say what the
      scheme owes and not that the scheme has paid.
    - It has NOT. Then there is no figure. `amount_approved` is zero and the
      patient owes the lot - which is exactly what `estimate` already tells
      the dispenser before the medicine is handed over, and the two now agree.

    NOTHING HERE MAY BE WORDED AS A FUNDER'S DECISION. These sentences once
    said "Approved in full by Cimas (CIM)" on a claim no funder had been
    shown. They are read back weeks later, printed, and quoted to a patient,
    so naming a scheme as having approved something is a statement about a
    third party that the third party never made.
    """
    # EVERY FIGURE BELOW IS WORKED OUT FROM THE SALE AND WRITTEN ONTO A CLAIM.
    #
    # The sale is held in the base currency and the claim is addressed to a
    # fund that may settle in another, so this is the one step between them.
    # At a rate of 1.0 it is the identity, which is the ordinary case and all
    # of them before 25 October 2026; the caller passes the fund's code and
    # rate where there is a conversion to do.
    def _billed(amount: float) -> float:
        if rate == 1.0 or not code:
            return round(amount, 2)
        return currency.from_base(amount, code, rate)

    money = f"{code} " if code and rate != 1.0 else ""

    # AND WHAT THE PATIENT OWES IS NOT CONVERTED AT ALL.
    #
    # `_billed` is for the funder's side of the claim, which is in the fund's
    # money. `patient_liable` is the other kind of number: its column means
    # what this person owes on this sale, the till collects it in the base
    # currency, and every screen in the product reads it that way. So it is
    # the sale's own figure, untouched, and the two sides of this row are
    # deliberately in two currencies because the transaction is.
    if not patient.medical_aid_id or not patient.medical_aid_number:
        claim.status = "rejected"
        claim.amount_approved = 0.0
        claim.patient_liable = sale.total
        claim.response_message = (
            "No claim was raised: there is no medical aid membership on file "
            "for this patient, so there is nobody to claim from.")
        return

    lines = claimable_lines(sale)
    rows = [(i.product, asked_for(i)) for i in lines]
    claimable_total = round(sum(amount for _, amount in rows), 2)
    share = patient_share(patient.medical_aid, claimable_total)

    if share is None:
        # NO TERMS, SO NO FIGURE. Not zero as a guess - zero because nobody
        # has agreed to anything, and the patient is the only person in the
        # transaction who has. The claim still carries what the scheme is
        # ASKED for, which is known whoever they are and is what a batch or a
        # later submission goes out with.
        claim.amount_approved = 0.0
        claim.patient_liable = sale.total
        claim.response_message = (
            f"Not sent, and not settled. No terms are recorded for "
            f"{patient.medical_aid.name} and no funder has answered, so "
            f"there is no figure to split this by: the patient owes the "
            f"whole amount until the claim is sent and answered.")
        return

    # Never more than the scheme was asked for: lines flagged cash or not
    # dispensed are the patient's, not the funder's.
    # Worked out in the sale's own money and converted once at the end, so the
    # subtraction never has two currencies in it.
    approved = min(round(claimable_total - share, 2),
                   claimable_total, sale.total)
    liable = round(sale.total - approved, 2)
    if liable < 0:
        liable = 0.0
    claim.amount_approved = _billed(approved)
    claim.patient_liable = liable
    claim.response_message = (
        f"Not sent, and not settled. Split on "
        f"{patient.medical_aid.name}'s recorded terms, which is what this "
        f"pharmacy has written down for them and not their answer: "
        f"{money}{claim.amount_approved:.2f} to claim and "
        f"{currency.base_code()} {claim.patient_liable:.2f} to the patient."
        if money else
        f"Not sent, and not settled. Split on "
        f"{patient.medical_aid.name}'s recorded terms, which is what this "
        f"pharmacy has written down for them and not their answer: "
        f"{claim.amount_approved:.2f} to claim and "
        f"{claim.patient_liable:.2f} to the patient.")


def submit_claim(db: Session, sale: Sale, patient: Patient, *, user=None,
                 biometric=None, anyway: bool = False) -> Claim:
    """Claim for a dispensing: through the switch where there is one.

    THE SWITCH FIRST, AND THE LOCAL RULE ONLY IF THERE IS NO SWITCH.

    Everything below the `claim_switch.send` call is what this function has
    always done, and it still runs for every pharmacy that has not got a funder
    routed to a real switch - which today is all of them. What it produces is
    an adjudication made in this software, so it is a stand-in and not an
    answer; `claim_switch` is where a real one comes from, and the register in
    `integrations.py` is where the difference is written down.

    `anyway` sends it past the two holds that are PREDICTIONS about a
    funder - a medicine already on a claim today, and a line with no
    diagnosis on a funder that has refused one before. Neither is a fact
    about whether the claim may be made, and a funder that rejected a claim
    is holding nothing, so claiming the same medicine again after a
    rejection is ordinary. The counter can see the patient, the script and
    the bag; this cannot. Taken, it is on the claim.
    """
    from . import claim_switch

    # THE FUND'S CURRENCY, AND CONVERTED INTO IT, BEFORE ANYTHING IS SENT.
    #
    # It has to be settled here rather than after the send, because
    # `claim_switch` works out what the patient owes by subtracting the
    # funder's approved amount - which arrives in the fund's currency - from
    # `amount_claimed`. A base-currency figure on that line of arithmetic
    # subtracts ZiG from dollars and the difference is handed to a patient.
    code, rate = the_money_this_claim_is_in(db, patient)

    claim = Claim(
        claim_number=_next_claim_number(db),
        sale_id=sale.id,
        patient_id=patient.id,
        medical_aid_id=patient.medical_aid_id,
        amount_claimed=currency.from_base(asked_of_the_funder(sale), code, rate),
        currency_code=code,
    )
    # ADDED BEFORE THE SWITCH IS ASKED, because the claim has to exist for its
    # own trail and for the supporting document queued against it to point at
    # anything. Nothing is committed here: the sale around this is unfinished.
    db.add(claim)
    db.flush()

    # A MEDICINE THE FUNDER IS ALREADY HOLDING IS NOT SENT A SECOND TIME.
    #
    # BonVie refuses a claim whole for one repeated dispensing, so the other
    # medicines on it are refused along with the repeat - ZWG 9,966.56 of
    # MIRENA on CLM261000044, which duplicated nothing. Held here instead,
    # naming the medicine and the claim already carrying it, so the line can
    # come off and the rest can go. `claim_switch.already_paid_for` has the
    # whole account of it.
    # OVERRULABLE. This holds a claim the funder would probably refuse; it
    # does not decide whether the claim may be made. A rejected claim means
    # the funder paid nothing, so a fresh claim for the same medicine is an
    # ordinary thing to need - a prescriber's AHFoZ number corrected, a new
    # script written, the member re-verified - and the counter can see all
    # of that and this software cannot. So `anyway` sends it, with the
    # decision recorded under somebody's name.
    # ONE ROUTE, WORKED OUT ONCE, FOR EVERY QUESTION THAT NEEDS IT.
    #
    # Four places wanted the same answer - the repeat hold, the diagnosis
    # hold, the send itself, and the sentence below saying why nobody was
    # asked - and each worked it out from scratch. `claim_switch.route` asks
    # the FUNDER where the scheme has no usable fund code, so an unroutable
    # claim was making up to four NH263 lookups, each with a sixty-second
    # timeout, to reach the same conclusion four times.
    to = claim_switch.route(db, patient, sale)

    repeat = ("" if anyway else
              claim_switch.already_paid_for(db, sale, patient,
                                            known_route=to))

    # AND A CLAIM THIS FUNDER HAS ALREADY SAID IT WILL NOT READ.
    #
    # BonVie refused CLM261000048 and CLM261000049 whole - "Diagnosis is
    # required for each service item" - after accepting the member, the
    # provider, the print and every NAPPI code on them. Sending the next one
    # anyway spends an hour of the documenting window and tells the dispenser
    # nothing they could not have been told at the counter.
    repeat = repeat or ("" if anyway else
                        claim_switch.a_line_has_no_diagnosis(
                            db, sale, patient, known_route=to))

    # The print, where one was taken. Carried rather than fetched: it exists
    # for the length of this request and is never written down, so there is
    # nowhere to fetch it from, which is the point.
    sent = None if repeat else claim_switch.send(db, sale, patient, claim,
                                                 user=user,
                                                 biometric=biometric,
                                                 known_route=to)
    if sent is not None:
        # The funder answered, or refused, or could not be reached, and
        # `claim_switch` has recorded which on the claim and in its trail.
        return claim

    _not_sent(claim, sale, patient, code=code, rate=rate)
    # WHY NOBODY WAS ASKED. `route` works this out before it declines to send
    # and writes it as a sentence naming the one field that would change it -
    # which scheme has no fund code, which currency the fund is not held in,
    # which funder is pointed at the simulator. It was being thrown away, so
    # every locally answered claim showed the same sentence and none of them
    # said what to do about it.
    stayed = to
    # WHICHEVER OF THE TWO REASONS ACTUALLY APPLIES. A repeated dispensing is
    # held on a route that works, so `stayed.said` would name a fund code that
    # is not missing and say nothing about the duplicate.
    said = repeat or stayed.said

    # A CLAIM NOBODY WAS ASKED IS HELD. ALL OF THEM, NOT SOME OF THEM.
    #
    # This used to split two ways on `meant_to_go`. A scheme pointed at a fund
    # whose claim would not carry was held, correctly. A scheme with no fund
    # against it was filed as SUBMITTED and SETTLED, on the reasoning that
    # answering it here is the arrangement and it goes out on a paper batch
    # like any other - "and `approved` is the right word for it".
    #
    # It is not the right word. A batch claim has not been approved by anybody
    # either; it has been posted. And the figure it was approved FOR came from
    # a house constant, so the claim carried a number no funder had seen
    # attached to a word that said one had. The sale then took nothing at the
    # till, because `patient_liable` was zero.
    #
    # There is one situation here, not two: no funder has answered. So the
    # claim is held, the reason is on it, and it lands on the deferred-claims
    # screen where one press sends every one of them the moment a fund code or
    # a currency is corrected. If the arrangement really is a paper batch,
    # that batch takes held claims; what it must not take is claims already
    # marked settled.
    claim.status = "deferred"
    claim.deferred_reason = said[:200]
    claim.deferred_at = datetime.utcnow()
    claim.response_message = (
        f"Held, and not yet sent to {patient.medical_aid.name}. "
        f"{said} {claim.response_message or ''}").strip()
    db.flush()

    # THE TRAIL, FROM THE FIRST EVENT. `submitted_at` holds the LAST
    # submission, so a claim corrected and resent reads as sent on the day it
    # was corrected — the date that loses a deadline argument the pharmacy
    # should win. The column stays, because every screen reads it; this is the
    # record underneath that can still answer when it first went.
    claim_trail.record(db, claim.id, "created", at=claim.created_at,
                       currency=claim.currency_code,
                       amount=claim.amount_claimed)
    # No `submitted` event, because it was not submitted, and no `settled_here`
    # event, because nothing was settled. The trail of a claim nobody was asked
    # has to be readable as "raised, and waiting" - which is the only thing
    # that is true about it, and the thing a deadline argument turns on.
    claim_trail.record(db, claim.id, "deferred", at=claim.deferred_at,
                       currency=claim.currency_code,
                       amount=claim.amount_claimed, said=said)
    return claim


#: A claim in one of these has been put to the funder in some form, so taking
#: the sale back means taking the claim back too.
#:
#: `submitted` and `deferred` are here because they were NOT, and that was the
#: case a patient actually walks away in: they are told at the counter that the
#: scheme has left them a shortfall, they decide to try a pharmacy that will not,
#: and the sale is reversed before the funder has answered. The claim was left
#: standing, so the pharmacy had billed a scheme for medicine it had taken back,
#: and the first anybody knew of it was a remittance weeks later.
#:
#: `reversed` is excluded because it is done, and `rejected` because the funder
#: has already refused it — there is nothing to take back and saying so twice
#: would overwrite the reason they gave.
REVERSIBLE = ("submitted", "approved", "partial", "deferred")


def may_reverse(claim: Claim | None) -> bool:
    """Whether this claim still has to be taken back off the funder.

    Asked here rather than at each call site because there are two — a void and
    a credit note — and they had the same list written out separately. They also
    had the SHORTER list, which is how `submitted` came to be missed in both.

    A REFUSAL THAT PAID SOMETHING IS STILL MONEY AT THE FUNDER.

    `rejected` is off the list above because a funder that refused a claim is
    holding nothing of ours. Alliance Health broke that on CLM261100024,
    10 November 2026: their claim header carried `responseCode` R with
    `nettAmount` 44 against a gross of 444 — two lines approved in full, one
    excluded, and the whole thing stamped Rejected. Their own section 5.21
    defines P for exactly that and they did not use it.

    So the status is their word and stays their word, and whether there is
    anything to take back is decided by the money instead. A claim they
    refused and paid nothing on is unchanged; one they refused and allowed
    something on can be reversed, because otherwise the only way to cancel
    that dispensing is to leave their 0.44 standing.

    AND THE MONEY WAS STILL THE WRONG TEST.

    10 November 2026, 20:01: Alliance reversed CLM261100024 - a claim they had
    stamped Rejected - and answered "Successful reversal". Their 6.5 is two
    sentences, reuse the endpoint with RV and name the original claim, and
    says nothing about which claims qualify; their 5.21 gives Z and Y as codes
    with no rule about when either applies. There is no eligibility rule in
    v1.4 at all, so whether a rejected claim can be taken back is the funder's
    answer and never ours to predict - and NH263's own pack asserts the
    opposite of what their platform did.

    A claim that was actually SENT therefore goes to them and they decide.
    What this still refuses is a rejected claim nobody was ever sent, which is
    a local cancellation and has no funder in it.
    """
    if claim is None:
        return False
    if claim.status in REVERSIBLE:
        return True
    if claim.status != "rejected":
        return False
    return bool(float(claim.amount_approved or 0.0) > 0
                or is_at_the_funder(claim))


def is_at_the_funder(claim: Claim | None) -> bool:
    """Whether a funder has actually been sent this claim.

    NOT THE SAME QUESTION AS `may_reverse`, AND CONFLATING THEM OFFERS TO
    REVERSE A CLAIM NOBODY HAS SEEN. `deferred` is this product's word for two
    different things: a claim the funder pended, and one this pharmacy held
    before sending - a duplicate warning, a code the funder would not know.
    Every one of the 67 deferred claims on the live estate is the second kind,
    with no `submitted_at` and no transaction at the switch, and Reverse claim
    was offered on all of them: CLM261100009 would have told BonVie to take
    back a claim they were never sent.

    `may_reverse` keeps the broader list on purpose, because a void and a
    credit note DO have to cancel a held claim - locally, which is all
    `reverse_claim` does. This is the narrower question the funder call needs.
    """
    if claim is None:
        return False
    return bool(claim.submitted_at
                or (claim.capture_transaction_id or "").strip())


def reverse_claim(db: Session, claim: Claim) -> Claim:
    """Cancel a claim because the sale behind it has been taken back here.

    THIS IS NOT A REVERSAL AT THE FUNDER, AND IT USED TO SAY IT WAS.

    Both callers are local acts - `void_sale` and the credit note - and
    neither of them speaks to a switch. All this did was write `reversed` onto
    the status, with no `reversed_at`, no reason and no event. The captures
    list falls back to the status word where there is no `reversed_at`, so a
    claim cancelled at the till read as "Reversed" beside claims the funder
    really had taken back, and nothing anywhere said which was which.

    CLM261100025, 10 November 2026. Alliance accepted it in part at 10:18:31.
    The one reversal message we tried to send them was refused at 10:41:22 for
    a missing date of birth, so they were never told. The sale was then
    voided, this turned the claim's status to `reversed`, and from that moment
    every screen in this pharmacy said the claim had been taken back while
    Alliance held a part-paid claim for a sale that no longer existed. Worse:
    `reversal_standing` and `reverse` both refused to act on a claim already
    marked reversed, so the void had quietly removed the only way to tell
    them.

    SO THE STATUS IS ONLY CHANGED WHERE IT IS TRUE. A claim no funder was
    sent is cancelled here and that is the whole of it. A claim a funder is
    holding keeps their word for it - `partial` stays `partial` - and the
    withdrawal is recorded as what it is, so the claim is still reversible and
    the captures list can say the sale is gone and the funder has not been
    told.
    """
    if claim is None:
        return claim

    theirs = is_at_the_funder(claim)
    claim_trail.record(
        db, claim.id, "sale_withdrawn", source="us",
        currency=claim.currency_code, amount=claim.amount_approved,
        said=("The sale was taken back here. The funder has not been told, "
              "and is still holding this claim - reverse it from the claim's "
              "own screen once whatever stopped the reversal is fixed."
              if theirs else
              "The sale was taken back here. No funder had been sent this "
              "claim, so there was nothing to take back off one."))
    if theirs:
        return claim

    claim.status = "reversed"
    claim.response_message = (claim.response_message or "") + " | Claim reversed."
    return claim
