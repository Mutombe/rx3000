"""The claim capture result: what the funder said, kept where it happened.

WHAT THIS IS FOR

A claim is sent from the dispensary in the second between the medicine being
bagged and the patient walking to the till. Until now what came back was a
status, a figure and a four second toast, and then the console cleared itself
for the next patient. Everything else the funder said - the transaction number
to quote, the line it cut and by how much, the warning that the amount claimed
exceeded their tariff, the message telling the pharmacy to link the
prescription and NOT to send a paper claim - arrived and was dropped.

So a pharmacist with a question about a claim they had just made had exactly
one way to answer it: open the funder's own web portal on another machine, log
in, find the claim, and read their Claim Capture Result screen. That screen is
the model for this one, deliberately: the pharmacists who use this product
already know it, and two screens that show the same facts in two different
orders is one more thing to learn for no reason.

WHAT IT ADDS TO THEIRS

  OUR WORDS BESIDE THEIR CODES, which `nexus.MESSAGES` has held all along and
  nothing was showing. "Please link the prescription" is their sentence; which
  prescription, and by when, is ours.

  THE MEDICINES BY NAME. Their result names a consumable code. The pharmacy
  dispensed Amoxicillin 500mg, and the line that was cut is the line somebody
  has to go and look at.

  WHAT IS MISSING, IN WORDS. A claim raised before this existed, one that
  never reached a funder, one adjudicated here because the scheme has no fund
  code: all three have no capture result, and all three are different. None of
  them is a dash.

REVERSAL IS THE OTHER HALF

Their screen puts Reverse Claim beside Print Claim, and it is the honest place
for it: the moment a pharmacist knows the capture went wrong is the moment
they are reading the capture. A reversal here is not only a message to the
funder - it takes the dispensing back as well, so the script returns to the
console the way it was before anybody pressed Dispense. See `reverse`.
"""
from __future__ import annotations

import json
import logging
import re
import time
from datetime import datetime

from sqlalchemy.orm import Session

from ..models import Claim, Dispensing, Patient, Sale
from . import (claim_switch, claim_trail, claims_engine, gateway,
               script_documents)
#: Aliased because `result` has a local named `currency` in its totals block
#: and a bare import would be shadowed by it on the one line that matters.
from . import currency as _currency

log = logging.getLogger("rx5000.claim_capture")

#: What the pharmacist can do about a claim in each state. Held here rather
#: than written out in the browser so the button and the endpoint cannot
#: disagree about it - which is how a screen comes to offer a reversal the
#: server then refuses.
REVERSIBLE = claims_engine.REVERSIBLE


class CaptureError(Exception):
    """Something cannot be done, in the words of whoever has to read it."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def reversal_standing(db: Session, claim: Claim | None) -> dict:
    """Whether Reverse claim can go, and the sentence to show where it cannot.

    ASKED OF THE ACT ITSELF, NOT OF A COPY OF ITS RULES. Three screens offer
    this now - the capture result, the claim's own page and the dispensing's -
    and the counter found the first of those was the only one that had it. A
    second list of conditions written on each page would eventually disagree
    with the one the POST enforces, and both ways of disagreeing are bad: a
    button that is offered and then fails, or no button on a claim the
    reversal would have taken back without complaint. So the checks that
    would refuse it are run here, in the same order, and their own words come
    back for the screen to print.
    """
    if claim is None:
        return {"may": False,
                "why_not": "Nothing was claimed on this dispensing, so there "
                           "is nothing to take back off a funder."}
    # THE TIME IT WAS TAKEN BACK, AND NOT THE WORD ON THE STATUS.
    #
    # `reversed_at` is written by one thing: a funder answering a reversal.
    # The status carried the word for a second, different fact until
    # `claims_engine.reverse_claim` was corrected - a sale voided here - and
    # reading it made the void withdraw the button, so a claim the funder was
    # still holding could never be taken back off them. A claim genuinely
    # cancelled here is refused two lines down, in words that are true of it.
    if claim.reversed_at:
        return {"may": False, "why_not": "This claim has already been reversed."}
    if not claims_engine.may_reverse(claim):
        return {"may": False,
                "why_not": f"A claim that is {claim.status or 'in this state'} "
                           "has nothing left to take back off a funder."}
    if not claims_engine.is_at_the_funder(claim):
        return {"may": False,
                "why_not": "This claim is still held here and was never sent, "
                           "so there is nothing for the funder to take back. "
                           "Send it or cancel the dispensing instead."}
    if claim.sale is None:
        return {"may": False,
                "why_not": "The sale behind this claim is missing, so the "
                           "dispensing cannot be taken back with it."}
    try:
        _refuse_if_settled(db, claim.sale)
    except CaptureError as stop:
        return {"may": False, "why_not": str(stop)}
    return {"may": True, "why_not": ""}


# ---------------------------------------------------------------------------
# Reading one
# ---------------------------------------------------------------------------

def result(db: Session, claim: Claim) -> dict:
    """The capture result for one claim, whole, in the shape a screen reads.

    Composed from three places on purpose: the funder's own answer where there
    is one, the claim row always, and the sale behind it for the medicines.
    A claim with no funder answer still produces a result - it says what
    happened instead, which is the thing a dispenser actually needs to know.
    """
    kept = _kept(claim)
    sale = claim.sale
    patient = claim.patient
    funder_name = claim.scheme_name or kept.get("funder") or ""
    totals = dict(kept.get("totals") or {})

    # WHAT THE CLAIM ROW KNOWS, WHERE THE FUNDER SAID NOTHING.
    #
    # A deferred or locally adjudicated claim has amounts and no capture, and
    # a screen that shows nothing for those is hiding figures it holds. They
    # are marked as ours rather than theirs, because the difference between
    # "the funder allowed $349" and "we worked out $349" is the whole point of
    # the screen.
    theirs = bool(kept)
    if not totals:
        totals = {
            "currency": claim.currency_code or "",
            "gross": round(float(claim.amount_claimed or 0.0), 2),
            "nett": round(float(claim.amount_approved or 0.0), 2),
            "patient_pays": round(float(claim.patient_liable or 0.0), 2),
            "levy": round(float(claim.levy or 0.0), 2),
            "dispensing_fee": round(float(claim.dispensing_fee or 0.0), 2),
            "professional_fee": 0.0,
            "discount": round(float(claim.discount or 0.0), 2),
        }

    # AND WHOSE MONEY IT IS, WHERE THEY ANSWERED WITHOUT SAYING.
    #
    # A funder who refuses a claim often returns the totals block with the
    # currency empty - there was no adjudication, so there is nothing to put a
    # currency on. The screen then had a figure and no code, and `money()`
    # falls back to the base symbol: Generation Health's refusal of Emmah
    # Muzvidziwa's ZiG claim read "$0.00" on 25 October 2026, in a shop where
    # a dollar is twenty-six ZiG.
    #
    # The claim's own code is the right answer and not a guess: a claim is
    # raised in the currency of the fund it is addressed to, so a figure that
    # came back from that fund is in that currency whether they restated it or
    # not.
    #
    # AND WHEN THEY RESTATE IT WRONGLY, WHICH IS THE WORSE CASE AND WAS NOT
    # COVERED. Filling in a blank was half the rule. Since 3 December 2026
    # NH263 have been answering ZiG funds with `"currency": "USD"` - four
    # claims, four out of four, where all forty-five ZiG claims in November
    # came back correctly marked ZWG. CLM261200048, 8 December: a USD 28.00
    # script, converted at 35 and claimed as ZWG 980.00, which is what we
    # sent and what the gateway row still holds - and the capture panel drew
    # it as "Claimed USD980.00 / MAISHA HEALTH MANUAL PAYS USD35.40 /
    # PATIENT PAYS USD944.60" over a patient who owed USD 26.99. Every
    # figure arithmetically right, every one of them labelled in a money
    # thirty-five times its own.
    #
    # Their reply cannot be restating ours, because there is nothing to
    # restate: NH263's claim request carries no currency field at all (their
    # 5.4, and `claim_switch.payload` converts the whole claim for exactly
    # that reason). A code in their answer is their own system's default,
    # not a fact about this claim. So the claim row wins outright wherever
    # it has one, and theirs is kept only where ours is empty - a claim
    # raised before `currency_code` existed.
    #
    # AND A DISAGREEMENT IS NOW SAID OUT LOUD RATHER THAN OVERRIDDEN IN
    # SILENCE, which is the lesson of the day after this was written. On 9
    # December 2026 CLM261200081 came back naming USD on
    # what our row called a ZiG claim, and this time THEY WERE RIGHT: the
    # claim had been routed to First Mutual's US dollar fund and denominated
    # off her medical aid's ZiG row, so it asked a dollar vault for 910.00
    # against a 26.00 dollar script. The cause is fixed where it belongs -
    # `currency.for_a_patient` now takes the money off the fund the claim is
    # actually sent to, see `claim_switch.named_fund` - and a rule that
    # quietly prefers our own record would have hidden it for a second time.
    # So the override stands, because our row is now the authority, and the
    # log carries the disagreement.
    ours = (claim.currency_code or "").strip()
    theirs = (totals.get("currency") or "").strip()
    if ours and theirs and ours.upper() != theirs.upper():
        log.warning(
            "Claim %s is recorded in %s and the funder answered in %s. The "
            "fund a claim is sent to decides what its figures mean, so one of "
            "the two is wrong about where this claim went - check "
            "patients.funder_fund_code against the fund on the medical aid.",
            claim.claim_number, ours, theirs)
    if ours:
        totals["currency"] = ours
    elif not theirs:
        totals["currency"] = ""

    # AND WHAT THE PATIENT PAYS WHERE THE WHOLE CLAIM WAS REFUSED.
    #
    # The same reading `nexus_claim` now makes as the reply arrives, applied
    # to captures taken before it did. A funder who refuses pays nothing, so
    # the patient pays what was billed - and their nought under "Patient
    # pays" said the opposite of that to the one person who has to collect
    # it. `asked_for` is what was claimed, which is also the figure their
    # echoed gross is nought for on a refusal.
    billed = round(float(claim.amount_claimed or 0.0), 2)
    if "patient_pays_is_ours" not in totals:
        ours = bool(str(claim.status or "").lower() == "rejected"
                    and not totals.get("patient_pays") and billed)
        totals = {**totals, "patient_pays_is_ours": ours,
                  "patient_pays": billed if ours else totals.get("patient_pays")}
    if not totals.get("asked_for"):
        totals = {**totals, "asked_for": billed}

    # AND WHAT THE COUNTER WILL ACTUALLY TAKE, WHERE THAT IS A DIFFERENT
    # MONEY FROM THE REST OF THE PANEL.
    #
    # Every figure above is in the fund's currency, correctly, because that
    # is the claim. The person reading the panel is about to ask somebody for
    # money in the base currency, and on a ZiG fund the two differ by the
    # rate: ZWG 944.60 against USD 26.99 on CLM261200048. Labelling it right
    # stops it being a lie; it does not stop it being the wrong question.
    #
    # `patient_liable` is already the base-currency answer and is what
    # `pos_router` collects - see its note on the models - so this says it
    # rather than deriving a second one that could disagree with the till.
    # Only where the two monies differ: on a USD fund in a USD shop the
    # sentence would repeat the figure above it.
    base = _currency.base_code()
    fund = (claim.currency_code or "").strip().upper()
    liable = claim.patient_liable
    if fund and fund != base and liable is not None:
        totals = {**totals,
                  "patient_pays_base": round(float(liable or 0.0), 2),
                  "base_currency": base}

    lines = kept.get("lines") or _lines_from_sale(db, sale)
    # AND WHICH MEDICINE EACH OF THEM IS, IN THIS PHARMACY'S OWN TERMS.
    lines = _name_the_medicines(db, sale, lines)
    # WHAT THE PATIENT PAYS ON A CAPTURE TAKEN BEFORE THIS WAS ASKED.
    #
    # Worked out when the screen asks rather than written back over a stored
    # answer, for the same reason the per-medicine question is: what a funder
    # said is what they said, and a refusal they returned noughts against is
    # still their reply. Only the reading of it changes.
    lines = [_who_pays_a_refused_line(line) for line in lines]
    per_line = kept.get("money_per_line")
    if per_line is None and theirs:
        per_line = _did_they_price_the_medicines(lines, claim)
    if per_line is False:
        lines = [_with_no_money_of_its_own(line) for line in lines]

    return {
        "claim_id": claim.id,
        "sale_id": claim.sale_id,
        "sale_number": sale.sale_number if sale else "",
        "prescription_id": _script_of(db, sale),
        "patient": f"{patient.first_name} {patient.last_name}".strip()
                   if patient else "",
        "patient_id": claim.patient_id,
        "funder": funder_name,
        "funder_code": kept.get("funder_code") or "",
        "status": claim.status or "",
        "said": claim.response_message or "",
        "from_the_funder": theirs,
        # AND WHETHER A PERSON TYPED IT IN OFF THE FUNDER'S OWN SCREEN.
        #
        # Read off the claim, not off the stored capture, so it is true for a
        # row however the JSON was written. The result screen tests this
        # BEFORE `from_the_funder`: a manual claim is genuinely answered -
        # the funder allowed money and the patient owes the rest - but our
        # gateway was never asked, and without this the screen would head it
        # "Nobody was asked" over figures a funder really did pay.
        "recorded_by_hand": bool(getattr(claim, "recorded_by_hand", False)),
        # THE REST OF THEIR HEADER FIGURES AND WHETHER THEY PRICED THE
        # MEDICINES, both of which decide what the table is allowed to draw.
        # See `_did_they_price_the_medicines`.
        "header_values": kept.get("header_values") or [],
        "money_per_line": per_line,
        "simulated": bool(kept.get("simulated")),
        "claim_number": kept.get("claim_number") or claim.claim_number or "",
        "provider_number": kept.get("provider_number") or "",
        # The group's number, where the pharmacy bills under one. Empty on
        # almost every capture, and the screen draws no fact that is empty.
        "group_practice_number": kept.get("group_practice_number") or "",
        # A REHEARSAL LOOKS EXACTLY LIKE A CLAIM ON THIS SCREEN OTHERWISE.
        # The funder accepts one marked as a test, answers it with a
        # transaction number and approved amounts, and pays none of it. Read
        # off the claim rather than off today's setting, so a result opened
        # after going live still says what it was when it was filed.
        "filed_as_test": bool(getattr(claim, "filed_as_test", True)),
        "member_number": kept.get("member_number")
                         or (patient.medical_aid_number if patient else "") or "",
        "suffix": kept.get("suffix")
                  or (patient.dependent_code if patient else "") or "",
        "transaction_number": kept.get("transaction_number") or "",
        "response_code": kept.get("response_code") or "",
        "response_said": kept.get("response_said") or "",
        "authorisation": kept.get("authorisation") or claim.authorisation or "",
        "captured_at": _when(kept.get("captured_at")) or claim.submitted_at,
        "reversed_at": claim.reversed_at,
        "reversal_reason": claim.reversal_reason or "",
        "totals": totals,
        "biometric": kept.get("biometric") or "",
        "messages": kept.get("messages") or [],
        "lines": lines,
        # AND THE MEDICINES NOBODY WAS ASKED ABOUT, at the bottom of the same
        # table. In the TILL's money, never the fund's - see `cash_lines`.
        "cash_lines": cash_lines(db, sale),
        "cash_currency": _currency.base_code(),
        # Why there is nothing from the funder, where there is nothing. Said
        # here rather than worked out in the browser, because the reason is a
        # fact about the claim and the browser only has the shape of it.
        "nothing_from_the_funder": "" if theirs else _why_nothing(db, claim),
        # THEIR MESSAGES AS POINTS RATHER THAN AS ONE RUN-ON SENTENCE. A
        # funder answers with several at once - a refusal, a warning, two
        # notes about the test environment and a transaction id - and joined
        # with semicolons they read as one long apology in which the single
        # sentence that matters is impossible to find. Numbered, each one can
        # be pointed at, argued with and quoted back to them on its own.
        "nothing_points": [] if theirs else _points(claim),
        # WHAT THIS FUNDER HAS ALREADY BEEN SENT TODAY, where the claim was
        # not held by them. It is said and not acted on - see
        # `claim_switch.seen_before` - because a refused claim is corrected
        # and sent again as a matter of course, and BonVie refused the same
        # dispensing six times on 25 October 2026 through a new claim number
        # and a successful reversal both. A pharmacist about to spend the
        # afternoon on the seventh is owed the sentence.
        "seen_before": (claim_switch.seen_before(db, sale, patient,
                                                 not_claim=claim.id)
                        if sale is not None and patient is not None else ""),
        # THE SAME ANSWER THE OTHER TWO SCREENS GET, and the same one the POST
        # enforces. This read `may_reverse(claim) and not reversed_at`, which
        # is three of the five conditions: it offered the button on a claim
        # held here and never sent, and on a sale already paid at the till,
        # and both failed at the press.
        "may_reverse": reversal_standing(db, claim)["may"],
        # WHICH OF THEIR MESSAGES WOULD CORRECT THIS ONE: "send" for a claim
        # nobody is holding, "amend" for one a funder has accepted in whole or
        # in part, "none" where neither applies. The screen draws a different
        # button for each, because "Send again" on a claim that has been paid
        # is an invitation to be paid twice.
        "may_correct": how_to_correct(claim),
        # WHO THE FUNDER WILL ADJUDICATE THIS AGAINST, and the record to go
        # and fix when they do not recognise the number. Their NX0309 - "the
        # prescriber's number is not one their register knows" - is answered
        # by one field on one row, and until now the only way to reach it from
        # this screen was to remember the doctor's name and go looking.
        "prescriber": _prescriber_of(db, sale),
        # HOW MUCH PAPER IS ALREADY ON IT. Carried on the result because the
        # console's Attach script button has to say "done" or "not done yet",
        # and a dispenser with the script still in hand reading a button that
        # says nothing will attach it twice or not at all. One extra query on
        # a path that has just made six.
        "documents": script_documents.counts_for(db, [claim.id]).get(claim.id, 0),
        "trail": _trail(db, claim),
    }


def _kept(claim: Claim) -> dict:
    """The funder's answer off the claim row, or nothing at all.

    Never raises on bad JSON. A capture result that cannot be read is the same
    to a dispenser as one that was never taken, and a 500 in front of a
    patient over a column nobody can see is not an improvement on either.
    """
    raw = (claim.capture_json or "").strip()
    if not raw:
        return {}
    try:
        kept = json.loads(raw)
    except ValueError:
        log.warning("the capture result on claim %s could not be read", claim.id)
        return {}
    return kept if isinstance(kept, dict) else {}


def _points(claim: Claim) -> list:
    """Their answer broken back into the messages it was joined from.

    The gateway joins a funder's messages with "; " to make one sentence a
    toast can carry. A screen has room for all of them and a dispenser has to
    act on exactly one, so they are split apart again here rather than read as
    a paragraph. A single message is still a single point: a list of one is
    drawn as a sentence at the other end.
    """
    if (claim.status or "").lower() != "rejected":
        return []
    return [point["said"] for point in points_of(claim)["points"]]


#: Their stamp saying which estate answered. It arrives on every single call
#: against the rehearsal service, says nothing about this claim, and read as a
#: point among the funder's reasons it is three quarters of the list.
REHEARSAL_SAID = ("test environment", "test enviroment")

#: Their correlation id, which arrives as a message and is not a sentence.
#: Quoted back to NH263 when a claim is queried, so it is kept - as a
#: reference, beside the claim number, rather than as a reason the claim
#: failed.
A_REFERENCE = re.compile(
    r"^[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-"
    r"[0-9A-Fa-f]{12}$|^[0-9A-Fa-f]{16,}$")


def points_of(claim: Claim | None) -> dict:
    """A funder's answer as numbered points, however it was stored.

    WHY EVERY SCREEN ASKS FOR THIS RATHER THAN SPLITTING THE SENTENCE ITSELF.
    A funder answers with several messages at once - one refusal, a warning
    about the prescriber, two stamps saying the rehearsal estate answered, and
    a correlation id - and they are joined with "; " to make the one line a
    toast and a claim row can carry. Three screens then showed that line
    whole, so the sentence a pharmacist has to act on sat fourth in a
    paragraph that opened with something the funder did anyway, and ended in a
    hexadecimal id.

    THE KIND IS KNOWN AND WAS BEING THROWN AWAY. `capture_json` keeps their
    messages as rows with their type on each - R refused, W warned, I noted -
    so a claim that reached a funder can be told apart point by point and
    coloured by whose decision each one was. Only a claim with no capture at
    all falls back to splitting the joined sentence, where the kind is gone
    and every point is drawn the same.

    The refusals lead, because a warning is never what stopped a claim.
    """
    out: dict = {"points": [], "rehearsal": False, "reference": ""}
    if claim is None:
        return out

    rows = []
    kept = _kept(claim)
    for row in (kept.get("messages") or []):
        if not isinstance(row, dict):
            continue
        said = str(row.get("said") or row.get("theirs") or "").strip()
        if said:
            rows.append({"kind": str(row.get("kind") or "information"),
                         "code": str(row.get("code") or ""),
                         "said": said,
                         "theirs": str(row.get("theirs") or "")})
    if not rows:
        joined = (claim.response_message or claim.deferred_reason or "").strip()
        rows = [{"kind": "", "code": "", "said": part.strip(), "theirs": ""}
                for part in joined.split("; ") if part.strip()]

    kinds = {"refused": 0, "warning": 1, "information": 2}
    keep = []
    for row in rows:
        said = row["said"]
        if A_REFERENCE.match(said):
            out["reference"] = out["reference"] or said
            continue
        if any(word in said.lower() for word in REHEARSAL_SAID):
            out["rehearsal"] = True
            continue
        keep.append(row)
    keep.sort(key=lambda row: kinds.get(row["kind"], 1))
    out["points"] = [dict(row, n=at) for at, row in enumerate(keep, start=1)]
    return out


def _why_nothing(db: Session, claim: Claim) -> str:
    """Why this claim has no funder's answer, in the dispensary's words."""
    status = (claim.status or "").lower()
    if status == "deferred":
        return (f"Nothing has been sent yet. {claim.deferred_reason.strip()}"
                if (claim.deferred_reason or "").strip()
                else "Nothing has been sent to the funder yet; the claim is "
                     "being held here.")
    if status == "rejected" and (claim.response_message or "").strip():
        # WHETHER IT REACHED ANYBODY IS KNOWN, SO IT IS NOT GUESSED AT. This
        # used to open "The claim did not reach a funder" on every rejection,
        # including ones the funder had read, priced and declined in their own
        # words - so the screen denied the funder had seen it and then quoted
        # them, in one sentence. `capture_transaction_id` is the gateway row
        # for the call, and a claim that has one was sent and answered.
        #
        # AND "NOTHING REACHED A FUNDER" WAS STILL TOO STRONG. A claim stopped
        # because the funder's own member lookup said the membership was
        # terminated has no claim call behind it - so it took that branch, and
        # the screen read "Nothing reached a funder, so there is no result
        # from one. What stopped it: The funder reports this membership was
        # terminated", which denies the funder was reached and then quotes
        # them. What is true of every claim in this branch is narrower: this
        # CLAIM was not sent. Whether somebody spoke to the funder about the
        # member is a different question, and the answer to it is often the
        # reason printed underneath.
        reached = bool((claim.capture_transaction_id or "").strip())
        lead = ("The funder answered this claim but sent no line-by-line "
                "result with it."
                if reached else
                "This claim was not sent, so no funder has answered it.")
        return f"{lead} What stopped it:"
    if status == "reversed":
        return "This claim has been taken back off the funder."
    # THE ROUTING'S OWN SENTENCE, WHICH NAMES THE FIELD TO FIX.
    #
    # This used to end here, with "settled here rather than at a funder" and
    # nothing else - true of every locally answered claim and useful about
    # none of them. `claim_switch.route` worked out WHICH reason it was at the
    # moment it declined to send, and `claims_engine` now keeps that sentence
    # on the claim's trail. Read from the trail rather than recomputed,
    # because a scheme coded since would have this screen explaining a claim
    # from last week in terms of a configuration it was never filed under.
    #
    # AND IT IS ON THE `deferred` EVENT NOW, NOT ON `settled_here`.
    #
    # A claim nobody was asked used to split two ways: held where the route
    # would not carry it, and filed as settled where no fund was coded at all.
    # `claims_engine.submit_claim` ended that - there is one situation, no
    # funder has answered, and all of them are held - so nothing has written a
    # `settled_here` event since. This went on reading only that one, found
    # nothing, and fell back to "answered in this pharmacy" with no reason
    # attached: exactly the sentence the paragraph above says it replaced.
    # Both are read, newest first, so a claim filed under the old shape still
    # answers and a claim filed today answers too.
    said = (claim_trail.said(db, claim.id, "settled_here")
            or claim_trail.said(db, claim.id, "deferred"))
    stayed = ("This claim was answered in this pharmacy and no funder has "
              "seen it. The amounts below are this pharmacy's own working.")
    return f"{stayed} {said}" if said else stayed


def _did_they_price_the_medicines(lines: list, claim: Claim) -> bool:
    """Whether the funder's answer carries money against any one medicine.

    ASKED OF CAPTURES TAKEN BEFORE THE FUNDER WAS ASKED THIS QUESTION. From
    26 October 2026 `nexus_claim` records it at the moment the reply is read;
    everything captured before that has to be worked out from the figures,
    and there is no migration because rewriting a stored funder answer is not
    something this software is entitled to do.

    BonVie adjudicate the SERVICE: on CLM261000054 they accepted the claim in
    part, paid ZWG 1,425.30 of ZWG 1,444.22, and sent all six medicines back
    with nought against each. Read literally that is six medicines allowed
    nothing on a claim that was paid.

    A REFUSED CLAIM KEEPS ITS NOUGHTS, because there the nought is the
    finding: they allowed nothing, and saying so is the whole answer.
    """
    if str(claim.status or "").lower() in ("rejected", "reversed"):
        return True
    return any(line.get("nett") or line.get("their_gross")
               or line.get("patient_pays") for line in lines)


def _who_pays_a_refused_line(line: dict) -> dict:
    """The patient's share on a line the funder refused, where they named none.

    From 26 October 2026 `nexus_claim` settles this as the reply is read and
    marks it `patient_pays_is_ours`; a capture taken before that carries a
    bare `patient_pays` of null on every refused line, and the screen said
    "not said" about money the till was collecting. The figure is the line's
    own billed price, which is on the row already.

    Leaves a line alone where the funder DID name a share, and where this has
    already been settled once.
    """
    if "patient_pays_is_ours" in line:
        return line
    refused = (str(line.get("status") or "").upper() == "REJECTED"
               and not line.get("nett"))
    ours = line.get("gross") if refused else None
    if ours is None or line.get("patient_pays"):
        return {**line, "patient_pays_is_ours": False}
    return {**line, "patient_pays": ours, "patient_pays_is_ours": True}


def _with_no_money_of_its_own(line: dict) -> dict:
    """The same line with the funder's noughts taken off it.

    What was billed stays: `gross` is this pharmacy's own figure and is the
    one number on the row that is certainly true. What goes is the three that
    were read off a funder who never broke the claim down this far.
    """
    return {**line, "nett": None, "patient_pays": None, "their_gross": None}


def _name_the_medicines(db: Session, sale: Sale | None, lines: list) -> list:
    """Put this pharmacy's own catalogue id on each line of a funder's reply.

    THEIR REPLY NAMES THE MEDICINE IN THEIR VOCABULARY AND NOT IN OURS.

    A capture line carries their code and the description that was sent with
    it, and neither of those identifies a row in this catalogue: the same box
    is a different code at every funder, and the description is free text a
    funder is entitled to restate. So the result screen could show a medicine
    and could not say WHICH medicine, which is the question behind every use
    of it — put these on a new script, take this line off and send the rest,
    copy the basket out and build it again.

    The correspondence is positional and documented: `claim_switch.lines`
    numbers the claim from `claims_engine.claimable_lines(sale)` starting at
    one, and the reply is read back in the order it was sent. So the check is
    that the numbering is still exactly one to n in order — a reply that has
    been reordered, padded or cut gets no ids at all rather than wrong ones.
    Attaching the wrong product to a line would put the wrong medicine on the
    next script, which is worse than attaching none.
    """
    if sale is None or not lines:
        return lines
    ours = list(claims_engine.claimable_lines(sale))
    if len(ours) != len(lines):
        return lines
    for at, line in enumerate(lines, start=1):
        if int(line.get("line_number") or 0) != at:
            return lines
    return [line if line.get("product_id")
            else {**line, "product_id": item.product_id}
            for item, line in zip(ours, lines)]


def cash_lines(db: Session, sale: Sale | None) -> list:
    """The medicines on this dispensing that no funder was asked about.

    WHY THEY BELONG ON THE CLAIM RESULT AT ALL

    A script is not all-or-nothing. The dispenser unticks the lines that are
    going straight to the till and claims the rest, and until now the result
    screen showed only the rest - so the page that answers "what happened to
    this script" listed four medicines out of six and said nothing about the
    other two. The counter then has to hold the missing ones in their head
    while reading a figure off the screen to a patient.

    THEY ARE NOT CLAIM LINES AND MUST NOT BE COUNTED AS ANY. Nothing here
    goes to a funder, nothing here is in the fund's currency, and none of it
    is in `amount_claimed`. They are the rest of the bill, in the till's own
    money, which is why `patient_pays` on each is simply the whole of it.

    `claims_engine.claimable_lines` is the one place that decides what a
    funder is asked about, so this asks it rather than repeating its rule -
    the two disagreeing would put a medicine on both halves of the page or
    neither.
    """
    if sale is None:
        return []
    claimed = {id(item) for item in claims_engine.claimable_lines(sale)}
    out = []
    for item in sale.items:
        if id(item) in claimed:
            continue
        flags = claims_engine._line_flags(item)
        if flags.get("not_dispensed"):
            # Never handed over, so it is on nobody's bill. The script says
            # what happened to it; a result screen claiming the patient owes
            # for it would be wrong in the expensive direction.
            continue
        out.append({
            "line_number": len(out) + 1,
            "product_id": item.product_id,
            "description": item.description or "",
            "quantity": item.quantity,
            # THE TILL'S OWN MONEY, ALWAYS. A claim's figures are in the
            # fund's currency and these are not a claim, so they are never
            # converted - see `totals.base_currency`, which is what the
            # screen labels them with.
            "gross": round(float(getattr(item, "line_total", 0.0) or 0.0), 2),
            # WHY IT IS CASH, because "cash" is a conclusion and the reason
            # is what a dispenser argues with. Only one reason reaches here
            # today; it is a field so the next one does not need a column.
            "reason": ("taken off the aid at the counter"
                       if flags.get("no_claim") else
                       "no medical aid on this sale"),
        })
    return out


def _lines_from_sale(db: Session, sale: Sale | None) -> list:
    """The medicines, where the funder answered nothing about them.

    A rejected claim still has to show what was on it: "which line was wrong"
    is the first question asked, and an empty table answers none of it.
    """
    if sale is None:
        return []
    out = []
    for number, item in enumerate(claims_engine.claimable_lines(sale), start=1):
        out.append({
            "line_number": number,
            "code": "",
            #: Which row of this catalogue it is. A funder's reply cannot say,
            #: so it is said here — see `_name_the_medicines`.
            "product_id": item.product_id,
            "description": item.description or "",
            "icd10": "",
            "quantity": item.quantity,
            "gross": round(float(claims_engine.asked_for(item)), 2),
            # NO FUNDER SAID ANYTHING ABOUT THIS LINE, and this pharmacy's own
            # working does not split per medicine either: `_not_sent` takes
            # the scheme's levy off the claim as a whole, which is how the
            # scheme charges it. So there is no per-line figure to show, and
            # the screen drops the two columns and says so in a sentence
            # rather than printing "not said" twice on every row.
            "nett": None,
            "their_gross": None,
            "patient_pays": None,
            "status": "",
            "said": "",
            "funder_reference": "",
            "values": [],
        })
    return out


def _prescriber_of(db: Session, sale: Sale | None) -> dict:
    """The prescriber behind this claim, as the record that can be corrected.

    `claim_switch.prescriber` answers the same question for the wire and
    returns {} where there is no AHFoZ number - which is right there and wrong
    here: a prescriber with no number is exactly the one somebody needs to
    open and fix. So this finds the doctor the same way and reports them
    whether or not the number is on file, with `id` so the screen can edit the
    row rather than describe it.
    """
    from ..models import Doctor, Prescription

    if sale is None:
        return {}
    for item in claims_engine.claimable_lines(sale):
        script = getattr(item, "prescription_item", None)
        script_id = getattr(script, "prescription_id", None)
        if not script_id:
            continue
        head = db.get(Prescription, script_id)
        if head is None or not head.doctor_id:
            continue
        doctor = db.get(Doctor, head.doctor_id)
        if doctor is None:
            continue
        return {
            "id": doctor.id,
            "name": doctor.name or "",
            "ahfoz_number": (doctor.ahfoz_number or "").strip(),
            "practice_number": (doctor.practice_number or "").strip(),
            "phone": (doctor.phone or "").strip(),
        }
    return {}


def _script_of(db: Session, sale: Sale | None) -> int | None:
    """The prescription this sale dispensed, for the console to reopen."""
    if sale is None:
        return None
    row = (db.query(Dispensing.prescription_item_id)
           .filter(Dispensing.sale_id == sale.id).first())
    if not row:
        return None
    from ..models import PrescriptionItem

    item = db.get(PrescriptionItem, row[0])
    return item.prescription_id if item else None


def _when(stamp: str):
    """Their yyyymmddhhmmss, or their ISO, or nothing readable at all."""
    text = (stamp or "").strip()
    if not text:
        return None
    for shape in ("%Y%m%d%H%M%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S",
                  "%Y-%m-%d"):
        try:
            return datetime.strptime(text[:len(datetime.now().strftime(shape))],
                                     shape)
        except ValueError:
            continue
    return None


def _trail(db: Session, claim: Claim) -> list:
    """What has happened to this claim, oldest first, in sentences.

    `claim_trail.trail` already answers this for the claim screens and
    already writes it in English. A second shape for the same story is a
    second thing to keep in step with it.
    """
    return claim_trail.trail(db, claim.id)


def sheet(db: Session, claim: Claim) -> bytes:
    """The capture result as one page of paper. See services/capture_print.

    The details the result itself does not carry - who dispensed it, who
    prescribed it, when the patient was born - are read here rather than
    stored on the capture, because they are the pharmacy's own records and
    the capture is the funder's answer. Mixing the two would mean a claim
    reprinted next year quoting a prescriber who has since been corrected as
    though the funder had said so.
    """
    from . import capture_print

    out = result(db, claim)
    sale = claim.sale
    patient = claim.patient
    provider = claim_switch.provider(db, sale) if sale else {}
    claimable = claims_engine.claimable_lines(sale) if sale else []
    wrote = claim_switch.prescriber(db, claimable) if claimable else {}

    dispensed_by = ""
    if sale is not None:
        row = (db.query(Dispensing)
               .filter(Dispensing.sale_id == sale.id).first())
        if row is not None and row.dispensed_by_id:
            from ..models import User

            user = db.get(User, row.dispensed_by_id)
            dispensed_by = (user.full_name if user else "") or ""

    return capture_print.build(
        out,
        pharmacy=provider.get("facility_name") or "",
        pharmacy_address="",
        captured_by=dispensed_by,
        prescriber=wrote.get("name") or "",
        prescriber_number=wrote.get("ahfoz_number")
                          or wrote.get("practice_number") or "",
        patient_born=(patient.date_of_birth.strftime("%d %b %Y")
                      if patient is not None and patient.date_of_birth else ""),
    )


# ---------------------------------------------------------------------------
# Taking one back
# ---------------------------------------------------------------------------

def reverse(db: Session, claim: Claim, *, reason: str, user) -> dict:
    """Take the claim back off the funder, and the dispensing back off the day.

    WHY BOTH, AND NOT JUST THE CLAIM

    A pharmacist reverses a capture because something about it was wrong - the
    wrong member, the wrong quantity, a line that should not have been on it.
    Reversing only the money would leave the medicine recorded as dispensed,
    the stock off the shelf, and the script closed, so the correction they
    actually want to make could not be made at all. They would have to go to
    the sale, void it, find the script, and start again.

    So this is one action: the funder is told, the stock goes back to the
    batches it came from, the sale is withdrawn, the dispensings are undone
    and the script is active again - which is what puts it back on the console
    for them to fix and send again.

    WHAT IT REFUSES, AND WHY EACH

      a sale already paid    the patient has their money's worth; that is a
                             refund, which is the till's to do and has its own
                             record
      a bag already given    the medicine has left the building, so putting
                             the stock back would be a lie about the shelf
      a claim not sent       there is nothing at the funder to reverse

    The funder is told FIRST. If their answer is a refusal, nothing here has
    moved: a pharmacy whose stock went back while the funder still holds the
    claim is in a worse state than one that was told it could not be done.
    """
    why = (reason or "").strip()
    if len(why) < 3:
        raise CaptureError("Say why the claim is being reversed. It goes on the "
                           "claim's record and the funder is told.")
    # The time it was taken back, not the word on the status: see
    # `reversal_standing`, which refuses on the same fact and in the same
    # order, and `claims_engine.reverse_claim` for why they were ever
    # different things.
    if claim.reversed_at:
        raise CaptureError("This claim has already been reversed.")
    if not claims_engine.may_reverse(claim):
        raise CaptureError(
            f"A claim that is {claim.status or 'in this state'} has nothing "
            "left to take back off a funder.")
    # AND HELD IS NOT SENT. See `claims_engine.is_at_the_funder`: a claim this
    # pharmacy held before submitting has no transaction at the switch, and
    # telling the funder to reverse it names a claim they have never had.
    if not claims_engine.is_at_the_funder(claim):
        raise CaptureError(
            "This claim is still held here and was never sent, so there is "
            "nothing for the funder to take back. Send it or cancel the "
            "dispensing instead.")

    sale = claim.sale
    if sale is None:
        raise CaptureError("The sale behind this claim is missing, so the "
                           "dispensing cannot be taken back with it.", 409)

    _refuse_if_settled(db, sale)

    # IS THERE ANYTHING OF THEIRS IN THIS CLAIM AT ALL?
    #
    # The rule above - the funder is told first, and a refusal moves nothing -
    # was written for a claim a funder is PAYING, and for that claim it is
    # right: stock back on the shelf while they still hold the claim is a
    # worse state than being told no.
    #
    # It is not right for a claim they REFUSED. A rejected claim with nothing
    # approved has no money of theirs in it, so there is nothing for a
    # reversal to protect, and their answer about taking back a claim they
    # never accepted decides nothing here. In practice they often answer their
    # Y - "Claim Failed to reverse from the funder systems" - which for a
    # claim that failed is simply true, and that true answer was stranding the
    # dispensing: the claim could not be sent, could not be reversed, and the
    # medicine stayed recorded as dispensed with the stock off the shelf. No
    # way out from either end.
    #
    # So they are still told, and their words are still recorded on the trail
    # and in the switch log - but on a refused claim they are being INFORMED
    # rather than ASKED, and the dispensing comes back either way.
    nothing_at_stake = (claim.status == "rejected"
                        and float(claim.amount_approved or 0.0) <= 0.0)
    answer = _tell_the_funder(db, claim, sale, why, user,
                             must_agree=not nothing_at_stake)

    # ---- the dispensing, undone --------------------------------------
    from .. import helpers

    reference = f"REVERSAL {sale.sale_number}"
    helpers.return_sale_stock(db, sale, getattr(user, "id", None),
                              reference=reference)
    rx_id = _undo_dispensings(db, sale, user)
    sale.status = "void"

    # AND A FUNDER WHO HAS JUST AGREED IS NOT A SALE VOIDED AT THE TILL.
    #
    # `claims_engine.reverse_claim` is the local act - a sale taken back here
    # with nobody told - and it deliberately refuses to touch the status of a
    # claim a funder is still holding. Called from HERE, four lines after the
    # funder answered, it did two wrong things to CLM261100028 on 10 November
    # 2026: it left the claim reading `approved` and "Accepted in full" on
    # every screen after Alliance had given it back, and it wrote a trail line
    # saying "the funder has not been told" 0.4 seconds above their own
    # "Successful reversal". The funder HAS been told on this path - that is
    # the entire difference between the two - so this path says so itself.
    claim.status = "reversed"
    claim.response_message = ((claim.response_message or "")
                              + " | Claim reversed.")
    claim.reversed_at = datetime.utcnow()
    claim.reversal_reason = why[:200]
    claim_trail.record(db, claim.id, "reversed", source="us",
                       currency=claim.currency_code,
                       amount=claim.amount_approved,
                       said=f"Reversed by {getattr(user, 'full_name', '')}: {why}")
    # AND WHAT THEY SAID BACK, AS A SECOND EVENT IN THEIR OWN VOICE.
    #
    # `answer` is their platform's own sentence where they sent one - see
    # `_tell_the_switch`, which falls back to ours only when nobody was told.
    # It reached a toast and nothing else, so the one screen a pharmacy or
    # NH263 would look at a fortnight later recorded the pharmacy reversing a
    # claim and not the funder accepting the reversal. Two facts, two rows,
    # and the source says which is which.
    theirs = (answer.get("their_message") or "").strip()
    ours = (answer.get("said") or "").strip()
    if theirs or ours:
        claim_trail.record(db, claim.id, "reversed", source="switch",
                           currency=claim.currency_code,
                           said=theirs or ours)
    db.commit()

    return {
        "reversed": True,
        "claim_id": claim.id,
        "prescription_id": rx_id,
        "sale_number": sale.sale_number,
        "said": ours,
        # THEIR ANSWER, ATTRIBUTED, FOR THE SCREEN TO QUOTE RATHER THAN
        # PARAPHRASE. Empty where they answered a reversal with a bare
        # response code, which their section 5.21 allows and documents no
        # message text for - and an empty field is how the screen knows to
        # show its own sentence instead of putting ours in their mouth.
        "their_message": theirs,
        "funder_name": answer.get("funder_name") or "",
        "reference": answer.get("reference") or "",
    }


def _refuse_if_settled(db: Session, sale: Sale) -> None:
    """The states where undoing a dispensing would be a lie.

    There were three. The fourth - a receipt filed with ZIMRA - went with
    fiscalisation itself: nothing is filed any more, so there is no filing
    for a refusal to stand on.
    """
    if (sale.status or "") == "void":
        raise CaptureError("This sale has already been withdrawn.")
    if (sale.status or "") not in ("pending", "held", "parked"):
        raise CaptureError(
            "This sale has already been paid at the till, so taking it back "
            "is a refund rather than a reversal. The sale's own screen does "
            "that, and it keeps the money right.")
    handed = (db.query(Dispensing)
              .filter(Dispensing.sale_id == sale.id,
                      Dispensing.collected_at.isnot(None)).count())
    if handed:
        raise CaptureError(
            "This medicine has already been collected, so the stock cannot be "
            "put back. Reverse the claim from the claiming screens instead, "
            "which leaves the dispensing standing.")


def _the_beneficiary_as_filed(db: Session, claim: Claim, fresh: dict) -> dict:
    """The patient block from the claim this reversal is about.

    A REVERSAL NAMES THE SAME PERSON THE CLAIM NAMED, OR IT IS ABOUT SOMEBODY
    ELSE.

    `claim_switch.payload` builds the whole claim again from the sale, and
    where this pharmacy's patient record is short of a field NH263 need it
    asks the funder for it - see `claim_switch.beneficiary`, which exists
    because not one insured patient here carries a date of birth. That is
    right for a claim. For a reversal it means the beneficiary is worked out a
    second time, from a lookup made minutes or weeks after the one the claim
    went out on, and the two can differ: a membership corrected since, a
    dependant code fixed, or - as happened here - no answer at all.

    CLM261100025, 10 November 2026. Alliance's own member lookup returned
    1953-10-15 at 10:18:21, the claim went out carrying it and they accepted
    it in part. At 10:41:22 the reversal asked them again, got nothing back,
    and was refused before it was sent for a date of birth the funder had
    supplied twenty-three minutes earlier and this software had not kept.

    So the identity on a reversal is taken from the request that was actually
    filed, which is on the claim's own gateway transaction. What is missing
    there is filled from today's, because a blank is not a correction.
    """
    sent = (claim.capture_transaction_id or "").strip()
    if not sent:
        return fresh
    from ..models import GatewayTransaction

    row = (db.query(GatewayTransaction)
           .filter(GatewayTransaction.transaction_id == sent).first())
    try:
        # Truncated at 8,000 characters by `gateway.record`, so a long claim's
        # request may not parse. A reversal built from today's lookup is the
        # right thing to fall back to; a half-read one is not.
        filed = json.loads(row.request_json or "{}") if row is not None else {}
        theirs = filed.get("patient_details") or {}
    except Exception:                                          # noqa: BLE001
        return fresh
    if not isinstance(theirs, dict) or not theirs:
        return fresh
    return {**fresh, **{k: v for k, v in theirs.items() if v not in (None, "")}}


def _tell_the_funder(db: Session, claim: Claim, sale: Sale, why: str,
                     user, *, must_agree: bool = True) -> dict:
    """The RV message itself, recorded as its own gateway transaction.

    `must_agree` is whether their "no" stops us. It is True whenever the
    funder has money in this claim, and False on a claim they REFUSED and
    paid nothing on, where they are holding nothing to give back and their
    answer about giving it back therefore decides nothing here. See the note
    on `nothing_at_stake` in `reverse`. Either way they are told and their
    words are recorded; the only difference is whether we stop.

    A reversal is a second fact about a claim rather than an amendment of the
    first, which is why it is recorded separately - see the note on
    `realtime_reverse`, which does the same thing from the gateway screens.

    THREE FIELDS AND NOT ONE SENTENCE. This returned a single string, which
    reached a toast as "INV261100034 reversed. <something>" where the
    something was their words on one claim and this software's words on the
    next, with no way for the screen or the person reading it to tell which.
    So what they said comes back on its own, with the funder's name to
    attribute it to, and `said` stays the sentence to show when they said
    nothing at all.
    """
    patient = db.get(Patient, claim.patient_id)
    if patient is None:
        raise CaptureError("The patient on this claim is missing, so the "
                           "funder cannot be told who it is for.", 409)

    chosen = claim_switch.route(db, patient, sale)
    if not chosen.usable:
        # NOTHING TO TELL, AND STILL SOMETHING TO UNDO.
        #
        # Most schemes on a Zimbabwean pharmacy's list carry no fund code, so
        # their claims are adjudicated here and never sent anywhere. Refusing
        # the whole reversal for those would mean the one case the counter
        # most often needs - wrong member, wrong quantity, caught while the
        # patient is still there - could not be corrected from the screen it
        # happened on. There is nothing to take back at a funder; the
        # dispensing is taken back all the same, and the sentence says which
        # of the two happened.
        return {"said": (f"{claim.scheme_name or 'This scheme'} was "
                         "adjudicated here rather than at a funder, so there "
                         "was nothing to take back there."),
                "their_message": "", "funder_name": "", "reference": ""}

    funder = chosen.funder
    adapter = gateway.adapter_for(funder)
    body = claim_switch.payload(db, sale, patient, claim, funder,
                                claimable=claims_engine.claimable_lines(sale),
                                document=False)
    # AND THE BENEFICIARY AS FILED, NOT AS LOOKED UP A SECOND TIME.
    body["patient_details"] = _the_beneficiary_as_filed(db, claim,
                                                        body["patient_details"])
    transaction = gateway.new_transaction_id()
    started = time.monotonic()
    try:
        answer = adapter.reverse(body, funder,
                                 claim_number=claim.claim_number or "")
    except gateway.GatewayError as exc:
        gateway.record(db, transaction_id=transaction, kind="reversal",
                       funder_id=funder.funder_id, switch_id=adapter.switch_id,
                       status="REVERSAL_FAILED", http_status=exc.http_status,
                       error_code=exc.code, claimed=claim.amount_claimed,
                       request={"reverses": claim.claim_number, "reason": why},
                       response={"error": exc.detail}, started=started)
        if not must_agree:
            # THEY COULD NOT BE REACHED, AND THEY ARE HOLDING NOTHING.
            # Recorded, named, and not allowed to strand a dispensing the
            # funder already refused to pay for.
            return {"said": (f"{funder.name} could not be reached to be told, "
                             f"so the claim was taken back here. They refused "
                             f"this claim and paid nothing on it, so there is "
                             f"nothing of theirs left in it."),
                    "their_message": exc.detail or "", "they_refused": True,
                    "funder_name": funder.name or "", "reference": ""}
        raise CaptureError(
            f"{funder.name} did not take the claim back: {exc.detail} "
            "Nothing has been undone here, so the dispensing still stands.",
            409) from None

    gateway.record(db, transaction_id=transaction, kind="reversal",
                   funder_id=funder.funder_id, switch_id=adapter.switch_id,
                   status=answer.status, http_status=200,
                   claimed=claim.amount_claimed,
                   approved=-(claim.amount_approved or 0.0),
                   switch_ref=answer.reference,
                   funder_ref=answer.funder_reference,
                   request={"reverses": claim.claim_number, "reason": why,
                            "by": getattr(user, "full_name", "")},
                   response={"status": answer.status,
                             "message": answer.message,
                             # THEIRS IN THE LOG TOO, under its own key. The
                             # switch log is what a conformance pack is read
                             # out of, and `message` there is this software's
                             # wording on every reversal they answered with a
                             # bare response code.
                             "their_message": answer.their_message},
                   # COMMITTED WHERE THEY SAID NO, because the row is the
                   # evidence and the refusal below rolls the request back.
                   started=started, commit=answer.status != "REVERSED")
    # AND "NO" IS AN ANSWER, NOT A TRANSPORT FAULT.
    #
    # Only a GatewayError was treated as a refusal, which is the connection
    # failing, the switch refusing the shape of the message, or a 400. Their
    # section 5.21 has a response code for a reversal they will not do: Z is
    # "Successful Reversal", Y is "Unsuccessful Reversal - Claim Failed to
    # reverse from the funder systems", and Y arrives as an ordinary HTTP 200
    # with a body. `read` turns it into REVERSAL_FAILED correctly and nothing
    # looked.
    #
    # So a funder answering "we did not reverse it" put the stock back on the
    # shelf, deleted the dispensings, voided the sale, marked the claim
    # reversed and told the counter "reversed" - while the funder went on
    # holding the claim. That is this morning's fault from the other side:
    # there, a void spoke for the funder; here, the funder spoke and nobody
    # listened.
    #
    # REVERSED is the only answer that means it happened. Anything else -
    # their Y, or a claim response code arriving where a reversal code should
    # be - leaves the dispensing standing and says so in their words.
    if answer.status != "REVERSED":
        theirs = (answer.their_message or "").strip()
        if not must_agree:
            # AND WHERE THEY REFUSED THE CLAIM, THEIR "NO" HERE DECIDES
            # NOTHING. This is the case the counter kept hitting: a claim the
            # funder rejected, a reversal the funder then also refused -
            # "Claim Failed to reverse from the funder systems", which for a
            # claim they never accepted is very often just true - and a
            # dispensing that could not be taken back from either end. There
            # is no money of theirs in this claim, so nothing here can be a
            # lie about their books. The dispensing comes back.
            return {"said": (f"{funder.name} would not record a reversal, "
                             f"which changes nothing: they refused this claim "
                             f"and paid nothing on it, so the claim has been "
                             f"taken back here."),
                    "their_message": theirs, "they_refused": True,
                    "funder_name": funder.name or "",
                    "reference": answer.reference or ""}
        raise CaptureError(
            f"{funder.name} did not take the claim back"
            + (f": {theirs}" if theirs else
               f", and answered {answer.status} without saying why.")
            + " Nothing has been undone here, so the dispensing still stands.",
            409)
    return {"said": answer.message or f"{funder.name} took the claim back.",
            "their_message": answer.their_message or "",
            "funder_name": funder.name or "",
            "reference": answer.reference or answer.funder_reference or ""}


def _undo_dispensings(db: Session, sale: Sale, user) -> int | None:
    """Put the script back the way it was before Dispense was pressed.

    The dispensing rows are deleted rather than flagged. They are the record
    of medicine having gone out, and medicine that came straight back over the
    counter did not go out - a kept row with a `reversed` flag on it would be
    counted by the controlled register, the worklist, the patient's own
    history and every stock report, each of which would have to learn about
    the flag. The claim's trail is where the fact that this happened lives,
    and the stock movements record the goods coming back.
    """
    from ..models import PrescriptionItem

    rows = db.query(Dispensing).filter(Dispensing.sale_id == sale.id).all()
    rx_id = None
    for row in rows:
        item = db.get(PrescriptionItem, row.prescription_item_id)
        if item is not None:
            rx_id = item.prescription_id
            if row.is_repeat and (item.repeats_used or 0) > 0:
                item.repeats_used -= 1
            item.next_repeat_date = None
        db.delete(row)

    if rx_id is not None:
        from ..models import Prescription

        rx = db.get(Prescription, rx_id)
        if rx is not None and (rx.status or "") in ("completed", "dispensed"):
            # Back on the worklist, which is what puts it back on the console.
            rx.status = "active"
    db.flush()
    return rx_id


# ---------------------------------------------------------------------------
# Sending it again, and correcting what the funder already holds
#
# THREE DIFFERENT THINGS THAT ALL LOOK LIKE "TRY AGAIN"
#
# A pharmacist looking at a claim that did not go the way they wanted wants
# one button, and which button it should be depends entirely on what the
# funder is holding:
#
#   rejected          the funder holds NOTHING. There is nothing to amend and
#                     nothing to reverse. Correct whatever was wrong and send
#                     it as an ordinary claim - their type CL, a new
#                     transaction number, no link to anything.
#
#   accepted, or      the funder holds a claim. Replacing it is their type AM
#   accepted in part  and is ONE message: the claim as it should have been,
#                     linked to the original by their field 8. Reversing and
#                     refiling would leave two documents at the funder for one
#                     dispensing, and a gap in between where a pharmacy that
#                     has handed over medicine is owed nothing for it.
#
#   more medicine     their type ADD, carrying ONLY the new lines. Sending the
#                     whole claim as an ADD asks the funder to pay for every
#                     line a second time.
#
# So the three are kept apart here rather than left to a screen to decide, and
# the one that is offered is worked out from the claim's own status.
# ---------------------------------------------------------------------------

#: What the funder is holding, and therefore which message corrects it.
#: Their 6.5 again: an amendment is for a claim that was accepted, in whole or
#: in part. Everything else is either a fresh claim or nothing at all.
THEY_HOLD_IT = ("approved", "partial", "submitted")
NOTHING_TO_UNDO = ("rejected", "deferred")


def how_to_correct(claim: Claim | None) -> str:
    """Which of their messages would correct this claim: send, amend or none.

    Returned as a word rather than a boolean because the screen says it: a
    button labelled "Send again" on a claim the funder has already paid is an
    invitation to be paid twice.
    """
    status = (getattr(claim, "status", "") or "").lower()
    if not claim or getattr(claim, "reversed_at", None):
        return "none"
    if status in NOTHING_TO_UNDO:
        return "send"
    if status in THEY_HOLD_IT:
        return "amend"
    return "none"


#: The sentence that tells the counter a hold can be overruled, and the
#: string the console matches on to offer it.
#:
#: ONE PLACE FOR IT. `Dispense.tsx` recognises the overrulable hold by
#: `SEND_ANYWAY_CUE` below, so if this wording and that cue ever drift
#: apart the override silently disappears from the screen while every
#: test of the backend keeps passing.
#: `qa/a-rejection-is-not-a-dead-end.py` holds them together.
SEND_ANYWAY_CUE = "send it anyway"
SEND_ANYWAY = (" If you mean to " + SEND_ANYWAY_CUE + ", say so and it "
               "will go, with your name on the decision.")


def correct(db: Session, claim: Claim, *, drop: list | None = None,
            reason: str = "", user=None, biometric=None,
            anyway: bool = False) -> dict:
    """Send this claim again, as whichever of their messages fits.

    `anyway` sends it past the repeated-dispensing hold. The hold is a WARNING
    about the funder's behaviour, not a fact about what may be claimed, so it
    is the pharmacist's to overrule: they can see the patient, the script and
    the bag, and this software cannot. Taken, it is recorded on the claim's
    trail with their name, because overruling it is a decision somebody made
    and not a thing that happened.

    `drop` is the line numbers to leave off - the case a counter actually
    meets, where a funder pays four medicines and refuses the fifth and the
    patient would rather not take the fifth at all.

    WHAT IS NOT DONE HERE, DELIBERATELY. The stock is not put back and the
    dispensing is not undone. A line dropped from a claim is a line the
    PATIENT is paying for, not one that never left the shelf; undoing the
    dispensing as well would take medicine out of a bag that has been handed
    over. Taking the whole thing back is `reverse`, which exists and says so.
    """
    mode = how_to_correct(claim)
    if mode == "none":
        raise CaptureError(
            f"A claim that is {claim.status or 'in this state'} cannot be sent "
            "again. A claim already reversed has to be raised fresh.")

    sale = claim.sale
    if sale is None:
        raise CaptureError("The sale behind this claim is missing, so there is "
                           "nothing to send.", 409)
    patient = db.get(Patient, claim.patient_id)
    if patient is None:
        raise CaptureError("The patient on this claim is missing, so the "
                           "funder cannot be told who it is for.", 409)
    _refuse_if_settled(db, sale)

    keep = claims_engine.claimable_lines(sale)
    leave_off = {int(n) for n in (drop or []) if str(n).strip().isdigit()}
    if leave_off:
        keep = [line for at, line in enumerate(keep, start=1)
                if at not in leave_off]
        if not keep:
            raise CaptureError(
                "Leaving every line off would send the funder an empty claim. "
                "To take the whole thing back, reverse it instead.")

    # A MEDICINE THE FUNDER IS ALREADY HOLDING, CHECKED AGAINST WHAT IS LEFT.
    #
    # `keep` is what this press would actually send, so dropping the repeated
    # line here is what gets the rest of the claim through - and the refusal
    # names the line and the claim carrying it so the pharmacist knows which
    # one to drop. BonVie refused CLM261000044 whole over a single repeat and
    # took ZWG 9,966.56 of MIRENA down with it.
    # `being` so the sentence can tell a repeat that can be dropped from a
    # claim that has already been superseded and paid. See
    # `claim_switch.already_paid_for`: all 11 live refusals are the second.
    repeat = claim_switch.already_paid_for(db, sale, patient, lines=keep,
                                           being=claim.id)
    if repeat and not anyway:
        # NAMED AS OVERRULABLE, or it reads as a wall. A hold nobody is told
        # they can pass is indistinguishable from a refusal, and that is what
        # it was taken for: the counter went looking for a way round instead
        # of a way through, and reversing a rejected claim is the way round
        # that does not work.
        raise CaptureError(repeat + SEND_ANYWAY, 409)
    if repeat and anyway:
        claim_trail.record(
            db, claim.id, "repeat_overruled", source="us",
            said=f"Sent again although: {repeat[:260]}",
            by=(getattr(user, "full_name", None) or ""))

    before = claim.status or ""
    answer = claim_switch.send(
        db, sale, patient, claim, claimable=keep, user=user,
        # THE PRINT GOES WITH IT, OR THE SEND IS A WASTED ONE.
        #
        # This sent nothing, and a funder that verifies by fingerprint
        # refuses a claim that carries none. Observed on CLM261000058, 26
        # October 2026: the dispensing itself was signed - First Mutual
        # answered "Biometric matched to beneficiary" - and the very next
        # press of Send it again, forty-six seconds later, went with no
        # biometric object and came back NX1233, "no biometric data, no
        # authorisation, and no matching biometric verification on record".
        # The pharmacist had done everything right and the correction threw
        # the print away.
        #
        # CARRIED, NOT FETCHED. There is nowhere to fetch one from: a
        # template is never written down. The counter either still has the
        # one it took a moment ago or takes another, and a resubmission from
        # a screen with no reader sends none - which is what happened before
        # and is now a thing the counter decides rather than a thing that
        # silently happens.
        biometric=biometric,
        # ONLY WHERE THE FUNDER IS HOLDING ONE. Sending AM for a claim they
        # rejected links it to a claim they do not have; sending CL for one
        # they accepted asks to be paid twice.
        correcting=(claim.claim_number or "") if mode == "amend" else "")

    claim_trail.record(
        db, claim.id,
        "amended" if mode == "amend" else "submitted",
        source="us", currency=claim.currency_code, amount=claim.amount_claimed,
        said=((f"Sent again as an amendment of {claim.claim_number}."
               if mode == "amend" else "Sent again after a rejection.")
              + (f" {len(leave_off)} line(s) left off." if leave_off else "")
              + (f" {reason.strip()}" if (reason or "").strip() else "")))
    db.commit()

    if answer is None:
        raise CaptureError(
            f"{claim.scheme_name or 'This scheme'} is answered in this "
            "pharmacy rather than at a funder, so there is nothing to send "
            "again.", 409)
    return {"was": before, "now": claim.status or "", "mode": mode,
            "said": claim.response_message or "", "dropped": sorted(leave_off),
            "capture": result(db, claim)}
