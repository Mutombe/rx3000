"""AHFoZ clearinghouse gateway.

One unified payload in; whichever wire format the destination switch speaks out.
The value is not the transport — it is everything that happens *before* it:

* **Reject early.** A tariff or ICD-10 error caught here costs nothing. The same
  error caught by a switch costs a round trip, a resubmission, and often a
  fortnight of the money not arriving.
* **Normalise what comes back.** Switches return wildly different error strings
  for the same condition. Callers get one vocabulary and clean HTTP statuses.
* **Keep the evidence.** Every call is recorded, because a funder query six
  months later is answered from the record, not from memory.
"""
import hashlib
import json
import os
import random
import secrets
import string
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from .. import icd10, integrations
from ..models import DiagnosisCode, Funder, GatewayTransaction, Tariff
from . import (nexus, nexus_biometric, nexus_claim, nexus_documents,
               nexus_member)

#: How long to hold a claim connection open before giving up on it.
#:
#: Sixty, because that is what the switch asks for. NH263's specification
#: (clause 6.2) says adjudication normally finishes inside ten seconds, may take
#: thirty, and that a vendor "should keep the connection open for at least 60s".
#:
#: This was fifteen, which is the dangerous kind of wrong. A claim abandoned at
#: fifteen seconds has not failed: it is still being adjudicated, and the switch
#: either answers into a closed socket or rolls the claim back. Either way the
#: pharmacy is told the claim did not go while the funder may well have it, and
#: the only safe thing left to do is ask a human to check before resubmitting.
#: Waiting is cheap; an uncertain claim is not.
SWITCH_TIMEOUT_SECONDS = 60

#: How long to wait for an answer about a MEMBER, which is a different bet.
#:
#: The sixty above is bought with a specific risk: a claim abandoned early may
#: still be adjudicating, and an uncertain claim costs more than a minute of
#: waiting. A member lookup carries none of that. Nothing is filed, nothing is
#: reversed, and abandoning one leaves the record exactly as it was - so the
#: only thing a longer wait buys is a later answer.
#:
#: Against that sits what it costs. The lookup happens the moment a patient is
#: chosen, with somebody at the counter and nothing dispensed yet, and where
#: the first dependant code draws a blank this asks again under two more (see
#: `member_standing`). At sixty seconds each that is three minutes before an
#: icon settles.
#:
#: AND THE SIXTY WAS NEVER ASKED FOR HERE. Clause 6.2 is section 6, Claims: it
#: describes a claim going to the funder's administration system and back, and
#: that is what "under ten seconds, thirty at the outside, hold the connection
#: for sixty" is about. Version 1.4 sets no time at all against a member
#: lookup, so nothing is being broken by choosing one. Twenty-five is borrowed
#: from the claims figure because it is the only figure they have published,
#: and it is as long as a question about a member is worth waiting for while
#: somebody stands at the counter.
#:
#: Raise it with SWITCH_LOOKUP_TIMEOUT where an estate is genuinely slower.
#: MEASURED, NOT BORROWED. Twenty-five came from their CLAIMS figure
#: because it was the only number they published. Against the live estate a
#: member enquiry answers in 0.9s and is refused in 2.6-2.8s, so twenty-five
#: was never a ceiling on anything that works - it was only the length of
#: time a counter stood still when their platform stopped answering. Ten is
#: more than three times the slowest real answer seen.
LOOKUP_TIMEOUT_SECONDS = max(
    5, int(os.environ.get("SWITCH_LOOKUP_TIMEOUT") or 10))

#: THE WHOLE ENQUIRY, NOT ONE CALL OF IT.
#:
#: A per-call ceiling does not bound what a counter waits, because a blank
#: dependant code is answered by asking again under another one. Three calls
#: that each come back inside their ceiling still add up past anything a person
#: will stand at a till for, which is the shape the slowness actually took.
#: Once this much has been spent the walk stops and reports what is known.
#: AND THE CEILING IS CHECKED BETWEEN CALLS, which is why forty was not
#: forty: a call starting at thirty-nine seconds runs to sixty-four. One
#: six-code sweep was measured at SEVENTY-EIGHT seconds with no gateway rows
#: recorded at all - time spent entirely on calls nobody answered.
#:
#: Twelve, with a ten-second call ceiling, bounds the worst case at about
#: twenty-two seconds instead of sixty-five, and the ordinary good case is
#: untouched because it finishes in two or three. A sweep that runs out
#: says so and reports what it learned; it does not fail.
LOOKUP_BUDGET_SECONDS = max(
    LOOKUP_TIMEOUT_SECONDS,
    int(os.environ.get("SWITCH_LOOKUP_BUDGET") or 12))

# Gateway error vocabulary -> HTTP status. One place, so a caller can rely on it.
ERRORS = {
    "INVALID_ICD10":      (400, "The diagnosis code does not exist in the standard lists."),
    "MEMBER_SUSPENDED":   (402, "The funder reports the member's premiums are in arrears."),
    # SUSPENDED AND NOT A MEMBER AT ALL ARE DIFFERENT SENTENCES AT A COUNTER.
    # Suspension is recoverable and the advice is "pay the subscription";
    # termination is not, and telling somebody who left the scheme in March to
    # pay their premiums wastes their morning. NH263 publish both, separately,
    # so the gateway carries both.
    "MEMBER_NOT_COVERED": (402, "The funder reports this membership is not in force."),
    "TARIFF_MISMATCH":    (422, "The price charged deviates from the negotiated AHFoZ band."),
    "TARIFF_UNKNOWN":     (422, "The tariff code is not in the active AHFoZ tariff book."),
    "SWITCH_TIMEOUT":     (504, "The switch did not reply within the timeout."),
    "SWITCH_UNAVAILABLE": (502, "The switch could not be reached."),
    # The two ways a switch refuses US rather than the claim. Separated from
    # SWITCH_UNAVAILABLE because they are nothing the counter can act on and
    # nothing that will clear by waiting: one is a pharmacy that has not been
    # onboarded yet, the other is a credential somebody has to go and fix.
    # Folded into "could not be reached" they read as a line problem, and a
    # pharmacy spends the morning restarting a router.
    "SWITCH_NOT_CONFIGURED":      (503, "This pharmacy has no credentials for that switch yet."),
    "SWITCH_REJECTED_CREDENTIALS": (502, "The switch did not accept this system's sign-in."),
    "UNKNOWN_FUNDER":     (400, "No funder is registered under that identifier."),
    "CURRENCY_MISMATCH":  (422, "The claim currency does not match the funder's pool currency."),
    "VALIDATION_FAILED":  (400, "The payload failed validation."),
    "BIOMETRIC_REQUIRED": (428, "The funder requires the member's fingerprint before this transaction."),
    "BIOMETRIC_FAILED":   (401, "The fingerprint did not match the member's enrolled print."),
    "BIOMETRIC_QUALITY":  (422, "The fingerprint image is too poor to submit, scan it again."),
    # AN ENROLMENT THAT DID NOT TAKE IS NOT A PRINT THAT DID NOT MATCH.
    # BIOMETRIC_FAILED is a 401, which the browser treats as a dead session -
    # it drops the token and navigates to /login - and it carries an
    # accusation about the person at the counter besides. An enrolment refused
    # over a fund code accuses nobody of anything, so it has its own code and
    # a status that reads as "the far end would not file this".
    "ENROLMENT_FAILED":   (422, "The funder did not file the member's fingerprints."),
    "AUTH_DECLINED":      (402, "The funder declined the authorisation request."),
    "AUTH_REQUIRED":      (428, "This item needs a pre-authorisation before it can be claimed."),
    "AUTH_INVALID":       (422, "The authorisation held is expired, exhausted or not valid for this claim."),
    "NOT_SUPPORTED":      (501, "The destination switch does not offer this operation."),
}

# Kept as an alias so existing callers keep working; the structure and chapter
# rules themselves live in icd10.py.
ICD10_PATTERN = icd10.PATTERN


class GatewayError(Exception):
    """Carries a gateway error code that maps to a known HTTP status."""

    def __init__(self, code: str, detail: str = "", line_number: int | None = None,
                 *, answered: bool = False, body: dict | None = None):
        self.code = code
        status, default = ERRORS.get(code, (400, "Gateway error"))
        self.http_status = status
        self.detail = detail or default
        self.line_number = line_number
        #: True when the counterparty itself refused this in words. A refusal
        #: and a failure to reach anybody read almost the same in a message and
        #: mean opposite things: one is the funder's decision, the other is an
        #: outage. The conformance harness needs to tell them apart, and so
        #: does anybody deciding whether to retry.
        self.answered = answered
        #: Their own answer, where they gave one. See `nexus.NexusError.body`:
        #: it is what the audit row keeps and what a screen shows when
        #: somebody asks why a claim was refused.
        self.body = body or {}
        super().__init__(self.detail)


@dataclass
class SwitchResult:
    reference: str
    funder_reference: str
    status: str                     # APPROVED | PARTIAL | REJECTED
    approved: float
    lines: list
    message: str = ""
    #: THEIR SENTENCES, WITH NONE OF OURS IN THEM.
    #
    # `message` is what a dispenser should read: their words where they sent
    # any, our wording for the response code where they did not, and a
    # refusal rewritten into something actionable. All three are useful and
    # none of them can be quoted to NH263 as what their platform said. This
    # is their text alone, empty when they sent nothing, so a screen showing
    # a funder's own answer never shows this product's instead.
    their_message: str = ""
    rejection_reason: str | None = None
    #: THE WHOLE ANSWER, for the screen that shows a capture result.
    #:
    #: The three fields above are what the gateway acts on. This is what a
    #: pharmacist reads afterwards: every message with its code, every line
    #: with what was cut off it, the transaction number to quote. It is the
    #: funder's shape rather than ours and it is never acted on here - see
    #: `nexus_claim.capture`. Empty from a switch that cannot produce one.
    capture: dict = field(default_factory=dict)
    #: THEIR REPLY AS IT ARRIVED, less any biometric template.
    #:
    #: `capture` is this read into our shape, and `message` is it summarised
    #: into a sentence; both are interpretations, and when one of them turned
    #: out to be wrong the claims already answered could not be re-read. This
    #: is the evidence underneath, so a parser corrected tomorrow can be
    #: applied to what a funder said today, and a dispute is argued from their
    #: words. Put through `nexus_claim.without_prints` first: a print is never
    #: written down. Empty from a switch that returns nothing readable.
    raw: dict = field(default_factory=dict)
    #: The number the claim is known by AT THE SWITCH, where that is not the
    #: same thing as the reference it answered with.
    #:
    #: NH263's supporting-document upload is addressed by claim number, and the
    #: claim number is the one we sent rather than one they issue: their own
    #: sample uses the same placeholder in the claim and in the upload. A reply
    #: carries a transaction reference, which is a different thing, so the
    #: adapter says which value to file documents against rather than leaving a
    #: caller to guess between two.
    claim_number: str = ""


# ---------------------------------------------------------------------------
# Validation engines — everything here runs before a switch is contacted
# ---------------------------------------------------------------------------

def validate_icd10(db: Session, code: str, *, required: bool = True) -> dict:
    """Reject what is definitely wrong; do not reject what is merely unfamiliar.

    The local diagnosis table holds a few dozen of the WHO release's 70,000-odd
    codes. Treating absence from it as invalidity would refuse most real
    prescriptions, so only two things are rejections here: a malformed code, and
    one that falls outside every ICD-10 chapter. Both are errors no clinician
    intended. A well-formed code in a real chapter that we happen not to hold is
    accepted and flagged as undescribed — the funder is the authority on whether
    it is claimable, not our seed data.

    An expired code is still refused: that is a fact we positively know.
    """
    code = icd10.normalise(code)
    if not code:
        if required:
            raise GatewayError("INVALID_ICD10", "A primary diagnosis code is required.")
        return {"code": "", "known": False}

    verdict = icd10.classify(code)
    if not verdict["valid_structure"] or verdict["chapter"] is None:
        raise GatewayError("INVALID_ICD10", verdict["reason"])

    found = db.query(DiagnosisCode).filter(DiagnosisCode.code == code).first()
    if found and not found.active:
        raise GatewayError("INVALID_ICD10",
                           f"ICD-10 code {code} is expired and no longer accepted.")
    return {
        "code": code,
        "known": found is not None,
        "description": found.description if found else "",
        "chapter": verdict["chapter"],
        "chapter_title": verdict["chapter_title"],
        "weak_primary": verdict.get("weak_primary", False),
    }


def validate_tariff(db: Session, line, financial_year: int, currency: str) -> Tariff:
    """Codes must exist in the active book, and prices must sit inside the band."""
    tariff = (
        db.query(Tariff)
        .filter(Tariff.tariff_code == line.tariff_code,
                Tariff.financial_year == financial_year,
                Tariff.active)
        .first()
    )
    if not tariff:
        raise GatewayError(
            "TARIFF_UNKNOWN",
            f"Tariff {line.tariff_code} is not in the {financial_year} AHFoZ tariff book.",
            line.line_number,
        )
    if tariff.currency_code and currency and tariff.currency_code != currency:
        raise GatewayError(
            "CURRENCY_MISMATCH",
            f"Tariff {line.tariff_code} is published in {tariff.currency_code}, "
            f"but the claim is in {currency}.",
            line.line_number,
        )

    low = tariff.min_price or tariff.unit_price
    high = tariff.max_price or tariff.unit_price
    if high and not (low - 0.005 <= line.unit_price <= high + 0.005):
        raise GatewayError(
            "TARIFF_MISMATCH",
            f"Tariff {line.tariff_code} is negotiated at "
            f"{low:.2f}–{high:.2f} {tariff.currency_code}; {line.unit_price:.2f} was charged.",
            line.line_number,
        )

    validate_line_arithmetic(line)
    return tariff


def validate_line_arithmetic(line) -> None:
    """A line's own price against its own quantity.

    Separated out because it is the one check that applies to a dispensed
    medicine as much as to a tariff: a line whose total does not match its
    quantity times its price is a line somebody will have to explain, whichever
    code book priced it.
    """
    # units ok: this is a CLAIM line, not a product. `claim_switch.lines`
    # builds it with `unit_price = amount / quantity`, so the price here is
    # already per whatever the quantity counts and the two are the same unit
    # by construction. `Product.unit_price` - the pack price - never reaches
    # this function.
    expected = round(line.unit_price * line.quantity, 2)
    if abs(expected - line.total_price) > 0.01:
        raise GatewayError(
            "TARIFF_MISMATCH",
            f"Line {line.line_number} totals {line.total_price:.2f} but "
            f"{line.quantity} × {line.unit_price:.2f} is {expected:.2f}.",
            line.line_number,
        )


# A fingerprint below this is a sensor problem, not an identity problem. Sending
# it anyway returns a failed match, which reads to the cashier as an accusation.
MIN_BIOMETRIC_QUALITY = 60


def validate_biometric(biometric, funder: Funder) -> None:
    """Enforce the funder's biometric rule before anything is sent.

    Funders that run biometric verification do not accept an unverified member,
    so a claim without a capture is refused here rather than after a round trip.
    """
    present = bool(biometric and biometric.template)
    if not present:
        if funder.biometric_required:
            raise GatewayError(
                "BIOMETRIC_REQUIRED",
                f"{funder.name} verifies members by fingerprint. Capture the "
                "member's print on the reader before submitting.",
            )
        return
    if biometric.quality is not None and biometric.quality < MIN_BIOMETRIC_QUALITY:
        raise GatewayError(
            "BIOMETRIC_QUALITY",
            f"The image scored {biometric.quality}%, below the {MIN_BIOMETRIC_QUALITY}% "
            "a switch will accept. Wipe the sensor and the finger, then scan again.",
        )


def _without_the_print(block: dict) -> dict:
    """One capture with its template taken out and the fact of it left in."""
    return {**{k: v for k, v in block.items() if k != "template"},
            "template": "[redacted]" if block.get("template") else ""}


def redact(payload: dict) -> dict:
    """Strip biometric templates before anything is written down.

    A fingerprint template is biometric personal data under the Cyber and Data
    Protection Act. It has one legitimate life: captured at the till, sent to
    the switch, discarded. An audit table that quietly accumulated templates
    would turn a useful record into a liability, so the record keeps the fact
    of the verification and never the print itself.

    TWO SHAPES, BECAUSE AN ENROLMENT IS NOT ONE PRINT. A verification carries
    a single `biometric`; their 4.1 takes six to ten records to enrol somebody,
    and they arrive as a list. Handling only the first shape would have written
    six templates per enrolment into the switch log - the one row that is kept
    for years and read by whoever is asked later why a claim was paid - which
    is six times the liability this function exists to prevent.
    """
    if not isinstance(payload, dict):
        return payload
    out = payload
    block = out.get("biometric")
    if isinstance(block, dict):
        out = {**out, "biometric": _without_the_print(block)}
    prints = out.get("prints")
    if isinstance(prints, list):
        out = {**out, "prints": [_without_the_print(p) if isinstance(p, dict)
                                 else p for p in prints]}
    return out


def resolve_funder(db: Session, funder_id: str) -> Funder:
    funder = (
        db.query(Funder)
        .filter(Funder.funder_id == (funder_id or "").strip().upper(), Funder.active)
        .first()
    )
    if not funder:
        raise GatewayError("UNKNOWN_FUNDER", f"Funder '{funder_id}' is not registered.")
    return funder


# ---------------------------------------------------------------------------
# Switch adapters
#
# The gateway contract above is settled. What each switch expects on the wire is
# not, and is not guessed at: Health 263 and Mediswitch each publish their own
# integration specification, and the transformation belongs in one method per
# adapter. Everything around them — validation, routing, error normalisation,
# audit — is finished and proven against the simulator.
# ---------------------------------------------------------------------------

class SwitchAdapter:
    switch_id = "BASE"

    #: How long this switch gives a provider to upload the documents behind a
    #: claim, or None where it asks for none.
    #:
    #: A deadline rather than a flag because the deadline is the consequence:
    #: NH263 reverse an undocumented claim when the hour is up. Anything that
    #: queues the obligation needs to know when it expires, and only the
    #: adapter knows.
    DOCUMENT_WINDOW = None

    def files_for_real(self) -> bool:
        """Whether a claim sent through this adapter now would really be filed.

        Asked by anything that exercises an adapter with invented data. A
        switch with a test mode answers False while that mode is on, and the
        conformance harness refuses to run where this is True rather than
        trusting a flag inside a payload to be honoured at the far end.
        """
        return False

    def check_document(self, file_name: str, content: bytes) -> tuple:
        """The name and format this switch will accept the file as, or a refusal.

        Called before anything is queued, so a file the switch would refuse is
        refused while somebody is still holding it rather than at the end of a
        window they cannot see.
        """
        raise GatewayError(
            "NOT_SUPPORTED",
            f"{self.switch_id} does not take supporting documents.")

    def upload_documents(self, claim: dict, documents: list) -> dict:
        """Send the documents behind one claim.

        `claim` names what they are filed against; each document carries its
        own name, format, type and bytes. Returns what the switch said: `ok`,
        and one outcome per document.
        """
        raise GatewayError(
            "NOT_SUPPORTED",
            f"{self.switch_id} does not take supporting documents.")

    def eligibility(self, payload: dict, funder: Funder) -> dict:
        raise NotImplementedError

    def verify_biometric(self, payload: dict, funder: Funder) -> dict:
        """Match a print against the funder's vault, while the person is here.

        A print on a claim is read after the medicine has gone; this is read
        before it goes. Returns whether it matched and whatever the funder
        scored it, and changes nothing at either end - it is a question, not a
        submission.
        """
        raise GatewayError(
            "NOT_SUPPORTED",
            f"{self.switch_id} does not match fingerprints before a claim.")

    def enrol_biometric(self, payload: dict, funder: Funder) -> dict:
        """Put a beneficiary's prints in the funder's vault, once.

        THE FIRST HALF OF AN INSTRUCTION WHOSE SECOND HALF WAS ALREADY HERE.
        NH263's section 4 reads "ENROL once per beneficiary, then for every
        claim event call VERIFY", and only the verify existed - which is why
        every verification this product sent came back refused with no score
        against it: the vault had nothing of that person to compare with.

        `payload` carries the provider, the member, and `prints`, a list of
        captures. Returns whether the funder now holds them and the sentence
        that says so. Nothing is stored at this end; see `redact`.
        """
        raise GatewayError(
            "NOT_SUPPORTED",
            f"{self.switch_id} has no fingerprint vault to enrol anybody in.")

    def claim(self, payload: dict, funder: Funder) -> SwitchResult:
        raise NotImplementedError

    def reverse(self, payload: dict, funder: Funder, *,
                claim_number: str) -> SwitchResult:
        """Take a claim back off the funder.

        Declared here so a caller can offer the button against any switch and
        be told which ones can actually do it, rather than discovering it as
        an AttributeError at a counter.
        """
        raise GatewayError(
            "NOT_SUPPORTED",
            f"{self.switch_id} has no way to reverse a claim, so this one has "
            "to be taken back with the funder directly.")

    def amend(self, payload: dict, funder: Funder, *,
              claim_number: str) -> SwitchResult:
        """Send a claim again with something about it corrected.

        A SECOND CLAIM IS NOT A CORRECTION. The obvious way to fix a claim with
        the wrong prescriber number on it, or with a line the funder would not
        pay, is to reverse it and file a fresh one - and that is two documents
        at the funder for one dispensing, a reversal that may fail on its own,
        and a window in between where the pharmacy is owed nothing for medicine
        that has gone out. An amendment is one message that replaces what was
        there, which is why their 6.5 has one.
        """
        raise GatewayError(
            "NOT_SUPPORTED",
            f"{self.switch_id} cannot amend a claim that has been filed, so "
            "this one has to be reversed and sent again.")

    def add_lines(self, payload: dict, funder: Funder, *,
                  claim_number: str) -> SwitchResult:
        """Put further medicines onto a claim the funder already holds."""
        raise GatewayError(
            "NOT_SUPPORTED",
            f"{self.switch_id} cannot add lines to a claim that has been "
            "filed, so the extra medicines need a claim of their own.")

    def authorisation(self, payload: dict, funder: Funder) -> dict:
        """Ask the funder to commit before the medicine leaves the shelf.

        Returns the decision: status, the funder's own authorisation number, the
        quantity and amount granted, and the window it is valid for.
        """
        raise GatewayError("NOT_SUPPORTED",
                           f"{self.switch_id} does not offer pre-authorisation.")

    def remittance_advice(self, db: Session, funder: Funder, since=None) -> list:
        """Fetch payment statements the funder has published.

        Each entry is a whole advice - the payment, and the lines it covers - in
        the shape `era.import_advice` takes.
        """
        raise GatewayError("NOT_SUPPORTED",
                           f"{self.switch_id} does not publish remittance advice.")


class SimulatorSwitch(SwitchAdapter):
    """Adjudicates locally so the whole flow is exercisable without a switch.

    Deliberate triggers rather than random failure: a policy number ending 000
    is suspended, and a claim over 1000 is partially approved, so both unhappy
    paths can be reproduced on demand.
    """

    switch_id = "SIMULATOR"

    @staticmethod
    def _refuse_in_production() -> None:
        """Every approval this class returns is fictional. Say so, loudly, once live."""
        try:
            integrations.require_live("switch.simulator")
        except integrations.NotLiveError as exc:
            raise GatewayError("SWITCH_UNAVAILABLE", str(exc)) from exc

    @staticmethod
    def _match(payload: dict) -> dict | None:
        """Stand in for the funder's own enrolment check.

        `right_index` is treated as the enrolled finger for every member, so a
        successful match and a mismatch are both reproducible on demand rather
        than left to chance.
        """
        block = payload.get("biometric") or {}
        if not block.get("template"):
            return None
        finger = (block.get("finger") or "").lower()
        if finger and finger != "right_index":
            raise GatewayError(
                "BIOMETRIC_FAILED",
                f"The {finger.replace('_', ' ')} print does not match the finger "
                "the member enrolled with this funder.",
            )
        return {"verified": True, "method": "fingerprint", "finger": finger or "right_index"}

    def eligibility(self, payload: dict, funder: Funder) -> dict:
        self._refuse_in_production()
        policy = str(payload["member"]["policy_number"])
        if policy.endswith("000"):
            raise GatewayError("MEMBER_SUSPENDED",
                               "Member premiums are in arrears; benefits are suspended.")
        verification = self._match(payload)
        limit = 5000.00
        used = round(len(policy) * 137.45 % 2000, 2)
        return {
            "status": "ELIGIBLE",
            "funder_response_code": "00",
            "biometric_verification": verification,
            "benefit_details": {
                "global_limit": limit,
                "available_balance": round(limit - used, 2),
                "co_payment_required": policy.endswith("5"),
                "co_payment_percentage": 10.0 if policy.endswith("5") else 0.0,
            },
        }

    def verify_biometric(self, payload: dict, funder: Funder) -> dict:
        """The same enrolled-finger rule `_match` applies, answered on its own.

        Fictional, like everything else this class returns, and it says so in
        the sentence it hands back - a dispenser reading "the funder matched
        this print" from a simulator would be reading a lie in the one place
        this product cannot afford one.
        """
        self._refuse_in_production()
        if self._match(payload) is None:
            raise GatewayError("BIOMETRIC_REQUIRED",
                               "There is no print to match.")
        return {
            "matched": True,
            "status": "SUCCESS",
            "match_score": None, "quality_score": None, "liveness": None,
            "reference": "",
            "said": "The claims simulator accepted this print. Nothing was "
                    "matched against a funder.",
        }

    def enrol_biometric(self, payload: dict, funder: Funder) -> dict:
        """Counts the records and says plainly that no vault holds them.

        An enrolment is the one answer on this screen that a pharmacy acts on
        for months afterwards: told a member is enrolled, nobody enrols them
        again, and every claim after that goes out expecting a print the
        funder has never held. So the simulator checks what their 4.1 checks
        and then says, in the sentence the counter reads, that this went
        nowhere.
        """
        self._refuse_in_production()
        kept = [p for p in (payload.get("prints") or [])
                if str((p or {}).get("template") or "").strip()]
        if len(kept) < nexus_biometric.ENROL_LEAST:
            raise GatewayError(
                "VALIDATION_FAILED",
                f"NH263 require at least {nexus_biometric.ENROL_LEAST} "
                f"fingerprints to enrol somebody, and {len(kept)} were taken.")
        return {
            "enrolled": False,
            "records": len(kept),
            "status": "SIMULATED",
            "reference": "",
            "said": f"The claims simulator took {len(kept)} prints and put "
                    f"them nowhere. No funder holds this member's "
                    f"fingerprints, so a later claim will still be refused a "
                    f"match. Enrol again once this scheme is on a real "
                    f"switch.",
        }

    def claim(self, payload: dict, funder: Funder) -> SwitchResult:
        self._refuse_in_production()
        policy = str(payload["patient_details"]["policy_number"])
        if policy.endswith("000"):
            raise GatewayError("MEMBER_SUSPENDED",
                               "Member premiums are in arrears; the claim cannot be paid.")
        self._match(payload)
        gross = float(payload["totals"]["gross_amount"])
        lines = payload["claim_lines"]

        # Over the per-claim ceiling the funder pays a share, not the lot.
        partial = gross > 1000.0
        factor = 0.8 if partial else 1.0
        adjudicated = []
        approved_total = 0.0
        for line in lines:
            amount = round(float(line["total_price"]) * factor, 2)
            approved_total += amount
            adjudicated.append({
                "line_number": line["line_number"],
                "status": "PAID" if not partial else "PART_PAID",
                "approved_amount": amount,
                "msg": ("Fully covered under basic benefit" if not partial
                        else "Above per-claim ceiling, funder share applied"),
            })
        approved_total = round(approved_total, 2)
        reference = "SIM-" + "".join(random.choices(string.digits, k=7))
        # A CAPTURE RESULT FROM THE SIMULATOR SAYS SO, IN THE RESULT.
        #
        # The screen that shows this is the one a pharmacist reads to settle
        # an argument with a funder, so a simulated result that looks like a
        # funder's is the worst thing this class could produce. The message
        # row carries the word, with no code, and the response code is the
        # real letter so the rest of the screen behaves as it does live.
        capture = {
            "provider_number": str((payload.get("provider_details") or {})
                                   .get("practice_number") or "").strip(),
            "claim_number": str(payload.get("claim_number") or "").strip(),
            "captured_at": "",
            "member_number": str((payload.get("patient_details") or {})
                                 .get("policy_number") or "").strip(),
            "suffix": str((payload.get("patient_details") or {})
                          .get("dependent_code") or "").strip(),
            "transaction_number": reference,
            "response_code": "P" if partial else "A",
            "response_said": "Accepted in part" if partial else "Accepted in full",
            "authorisation": "",
            "simulated": True,
            "totals": {
                "currency": str((payload.get("totals") or {}).get("currency") or ""),
                "gross": round(gross, 2),
                "nett": approved_total,
                "patient_pays": round(gross - approved_total, 2),
                "levy": 0.0, "dispensing_fee": 0.0,
                "professional_fee": 0.0, "discount": 0.0,
            },
            "messages": [{
                "code": "", "kind": "warning",
                "said": "Adjudicated by the claims simulator. No funder has "
                        "seen this claim and nothing here is owed by anybody.",
                "theirs": "",
            }],
            "lines": [{
                "line_number": line["line_number"],
                "code": line.get("nappi_code") or "",
                "description": line.get("description") or "",
                "icd10": line.get("icd10_code") or "",
                "quantity": line.get("quantity"),
                "gross": line.get("total_price"),
                "nett": answer["approved_amount"],
                "patient_pays": round(float(line.get("total_price") or 0)
                                      - float(answer["approved_amount"] or 0), 2),
                "status": answer["status"],
                "said": answer["msg"],
                "funder_reference": "",
            } for line, answer in zip(lines, adjudicated)],
        }
        return SwitchResult(
            reference=reference,
            funder_reference=f"{funder.funder_id.split('_')[0]}-CLM-"
                             + "".join(random.choices(string.ascii_uppercase + string.digits, k=6)),
            status="APPROVED" if not partial else "PARTIAL",
            approved=approved_total,
            lines=adjudicated,
            message="Adjudicated by simulator",
            capture=capture,
        )

    def amend(self, payload: dict, funder: Funder, *,
              claim_number: str) -> SwitchResult:
        """A corrected claim, adjudicated again from scratch.

        Which is what an amendment IS at a funder: the claim as it should have
        been, priced on its own merits. The simulator exists so the whole
        flow - correct the prescriber, drop the line they would not pay, send
        it again - can be walked through without a switch, and a path that
        cannot be rehearsed is a path nobody finds out about until a counter
        does.
        """
        self._refuse_in_production()
        if not claim_number:
            raise GatewayError(
                "VALIDATION_FAILED",
                "An amendment has to name the claim it corrects.")
        answer = self.claim(payload, funder)
        answer.claim_number = claim_number
        answer.message = ("Amended by the claims simulator. No funder has seen "
                          "this and nothing here is owed by anybody.")
        return answer

    def add_lines(self, payload: dict, funder: Funder, *,
                  claim_number: str) -> SwitchResult:
        """The new medicines only, priced as their own small claim."""
        self._refuse_in_production()
        if not claim_number:
            raise GatewayError(
                "VALIDATION_FAILED",
                "Added lines have to name the claim they belong to.")
        answer = self.claim(payload, funder)
        answer.claim_number = claim_number
        answer.message = ("Added to the claim by the claims simulator. No "
                          "funder has seen this and nothing here is owed.")
        return answer

    def reverse(self, payload: dict, funder: Funder, *,
                claim_number: str) -> SwitchResult:
        """Nothing to take back, said as plainly as the claim said it.

        The simulator never filed anything, so this cannot fail and must not
        read as though a funder agreed to anything.
        """
        self._refuse_in_production()
        if not claim_number:
            raise GatewayError(
                "VALIDATION_FAILED",
                "A reversal has to name the claim it reverses, and none was given.")
        return SwitchResult(
            reference="SIM-RV-" + "".join(random.choices(string.digits, k=6)),
            funder_reference="", status="REVERSED", approved=0.0, lines=[],
            message="Reversed by the claims simulator. No funder was told, "
                    "because none was ever sent this claim.",
            claim_number=claim_number,
        )

    # ---- pre-authorisation ----
    #
    # Deliberate triggers rather than random outcomes, so a decline and a partial
    # grant can both be reproduced on demand:
    #
    #   requested amount over 2000   granted in part, not in full
    #   ICD-10 beginning with Z      declined as not a covered indication
    #
    def authorisation(self, payload: dict, funder: Funder) -> dict:
        self._refuse_in_production()
        amount = float(payload.get("requested_amount") or 0.0)
        quantity = float(payload.get("requested_quantity") or 0.0)
        icd10 = str(payload.get("icd10_code") or "").upper()
        reference = "SIM-AUTH-" + "".join(random.choices(string.digits, k=6))

        if icd10.startswith("Z"):
            return {
                "status": "declined",
                "authorisation_number": "",
                "approved_quantity": 0.0,
                "approved_amount": 0.0,
                "decision_reason": "The diagnosis given is not a covered indication "
                                   "for this benefit.",
                "switch_reference": reference,
            }

        partial = amount > 2000.0
        factor = 0.5 if partial else 1.0
        today = date.today()
        return {
            "status": "partial" if partial else "approved",
            "authorisation_number": "AUTH-" + "".join(
                random.choices(string.ascii_uppercase + string.digits, k=8)),
            "approved_quantity": round(quantity * factor, 3),
            "approved_amount": round(amount * factor, 2),
            "valid_from": today,
            "valid_to": today + timedelta(days=182),
            "decision_reason": ("Granted in part - the balance needs a motivation from "
                               "the prescriber." if partial else
                               "Approved under the member's chronic benefit."),
            "conditions": "Dispense in the member's name only. Quote this number on every claim.",
            "switch_reference": reference,
        }

    # ---- remittance advice ----
    def remittance_advice(self, db: Session, funder: Funder, since=None) -> list:
        """Build an advice from claims this funder actually adjudicated.

        Derived from the gateway's own audit trail rather than invented, so the
        matching and reconciliation downstream are exercised against references
        that really were submitted - not ones manufactured to match. The funder
        pays what it approved, less a 10% levy on every third line, which is what
        makes the short-payment path real rather than theoretical.
        """
        self._refuse_in_production()
        query = (db.query(GatewayTransaction)
                 .filter(GatewayTransaction.kind == "claim",
                         GatewayTransaction.funder_id == funder.funder_id,
                         GatewayTransaction.amount_approved > 0))
        if since:
            query = query.filter(GatewayTransaction.created_at >= since)
        transactions = query.order_by(GatewayTransaction.created_at.desc()).limit(50).all()
        if not transactions:
            return []

        lines, paid_total, claimed_total = [], 0.0, 0.0
        for index, txn in enumerate(transactions, start=1):
            claimed = round(txn.amount_claimed or 0.0, 2)
            allowed = round(txn.amount_approved or 0.0, 2)
            levied = index % 3 == 0
            paid = round(allowed * 0.9, 2) if levied else allowed
            lines.append({
                "line_number": index,
                "claim_reference": txn.switch_reference or txn.transaction_id,
                "policy_number": "",
                "member_name": "",
                "service_date": txn.created_at.date() if txn.created_at else None,
                "amount_claimed": claimed,
                "amount_allowed": allowed,
                "amount_paid": paid,
                "reason_code": "LEVY" if levied else ("TARIFF" if paid < claimed else "PAID"),
                "reason": "",
            })
            claimed_total += claimed
            paid_total += paid

        # The advice number must be derived from the claims it covers, not from
        # chance. A funder republishing the same payment sends the same number,
        # and that number is the only thing standing between a re-fetch and the
        # money being counted twice. A random number here would make the import
        # guard untestable, and untestable is how it stops working.
        digest = hashlib.sha256(
            "|".join(sorted(line["claim_reference"] for line in lines)).encode()
        ).hexdigest()[:8].upper()
        today = date.today()
        return [{
            "remittance_number": f"{funder.funder_id}-RA-{digest}",
            "funder_id": funder.funder_id,
            "payment_reference": "EFT" + "".join(random.choices(string.digits, k=8)),
            "payment_date": today,
            "currency_code": funder.currency_code or "USD",
            "lines": lines,
            "total_claimed": round(claimed_total, 2),
            "total_paid": round(paid_total, 2),
        }]

    # --- supporting documents, so the hour can be rehearsed ----------------
    #
    # The simulator carries the same one-hour window as the real switch,
    # because the thing worth exercising is not the upload, it is what happens
    # when the upload does not work: the queue, the retries, and a claim that
    # ends up recorded as undocumented. None of that is reachable against an
    # adapter that takes no documents.
    DOCUMENT_WINDOW = timedelta(hours=1)

    def check_document(self, file_name: str, content: bytes) -> tuple:
        if not content:
            raise GatewayError("VALIDATION_FAILED",
                               "There is nothing in that file to send.")
        return (file_name or "document")[:60], "application/pdf"

    def upload_documents(self, claim: dict, documents: list) -> dict:
        """Accept them and fabricate a storage key. Nothing is filed anywhere.

        A filename containing the word "reject" is refused, so the unhappy path
        has a trigger rather than being unreachable, exactly as a policy
        ending 000 is suspended above.
        """
        self._refuse_in_production()
        outcomes = []
        for document in documents:
            name = document.get("file_name") or "document"
            refused = "reject" in name.lower()
            outcomes.append({
                "file_name": name,
                "storage_key": "" if refused else
                               f"simulated/{claim.get('claim_number')}/{name}",
                "sha256": hashlib.sha256(document.get("content") or b"").hexdigest(),
                "ok": not refused,
                "said": "This simulator filed nothing with anybody."
                        if not refused else
                        "Refused by the simulator because the filename says so.",
            })
        return {
            "claim_number": str(claim.get("claim_number") or ""),
            "outcomes": outcomes,
            "ok": bool(outcomes) and all(o["ok"] for o in outcomes),
            "said": "; ".join(o["said"] for o in outcomes),
        }


class Health263Switch(SwitchAdapter):
    """Health 263, trading as NH263 Nexus. REST and JSON.

    Written from their consolidated Provider Integration API Specification
    v1.4, 18 August 2026, and the JWT guide that ships with it.

    NEVER RUN AGAINST THEM. Every line here is from a document, and that is a
    different thing from working: `integrations.py` calls this state `unproven`
    for exactly this case, and the first real claim should be somebody's
    decision rather than a surprise. The shape of their payload is in
    `nexus_claim`, the token and the headers are in `nexus`, and what is left in
    this class is only the gateway's side of the contract.
    """

    switch_id = "HEALTH_263"

    #: Their section 8.1.
    CLAIM_PATH = "/api/claim/process"

    #: Their section 7. One hour from submission, then they reverse the claim.
    DOCUMENT_WINDOW = nexus_documents.WINDOW

    def files_for_real(self) -> bool:
        """True once a deployment has turned their test indicator off."""
        return nexus.live_claims()

    def check_document(self, file_name: str, content: bytes) -> tuple:
        try:
            return nexus_documents.check(file_name, content)
        except nexus_documents.Unsendable as exc:
            raise GatewayError(
                "VALIDATION_FAILED",
                f"Nexus will not take this document because {exc}.") from None

    def upload_documents(self, claim: dict, documents: list) -> dict:
        """Their section 7, and the hour it has to happen in.

        Raises rather than returning a failure where the upload did not get as
        far as an answer, so the queue can tell "they refused it" from "it
        never arrived" and retry only the second.
        """
        creds = nexus.Credentials()
        try:
            creds.require()
        except nexus.NexusError as exc:
            raise GatewayError(exc.code, exc.detail,
                               answered=exc.answered,
                               body=getattr(exc, "body", None)) from None

        number = str(claim.get("claim_number") or "")
        try:
            descriptors = [
                nexus_documents.descriptor(
                    document["file_name"], document["mime_type"],
                    document.get("document_type") or nexus_documents.SUPPORTING,
                    transaction_id=claim.get("transaction_number") or "",
                    # The document's own digest, which the queue has already
                    # taken to compare against the one they answer with.
                    document_id=nexus_documents.digest(document.get("content")),
                    when=document.get("created_at"))
                for document in documents]
            body = nexus_documents.payload(
                claim_number=number,
                funder_code=claim.get("funder_code") or "",
                provider_number=claim.get("provider_number") or "",
                member_number=claim.get("member_number") or "",
                suffix=claim.get("dependant_suffix") or "",
                transaction_number=claim.get("transaction_number") or "",
                system_identifier=creds.nexus_system_identifier,
                documents=descriptors)
        except nexus_documents.Unsendable as exc:
            raise GatewayError(
                "VALIDATION_FAILED",
                f"Nexus will not take this document without {exc}.") from None

        files = [(d["file_name"], d["mime_type"], d["content"]) for d in documents]
        try:
            reply = nexus_documents.send(number, body, files,
                                        timeout=SWITCH_TIMEOUT_SECONDS)
        except nexus.NexusError as exc:
            raise GatewayError(exc.code, exc.detail,
                               answered=exc.answered,
                               body=getattr(exc, "body", None)) from None
        return nexus_documents.read(reply)

    def eligibility(self, payload: dict, funder: Funder) -> dict:
        """Who the member is, what is left, and whether a print can be asked for.

        A MEMBER LOOKUP IS NOT THE SAME QUESTION AS "HOW MUCH IS LEFT". Nexus
        publish a balance per benefit and no overall ceiling, so this reports
        the benefits as they arrive and says in words that there is no single
        figure, rather than summing balances that are not addable or inventing
        a limit a screen would then show. See `nexus_member`.
        """
        creds = nexus.Credentials()
        try:
            # A lookup, not a claim: see Credentials.FOR_LOOKUP for what their
            # platform actually insists on, which is less than their
            # specification says.
            creds.require(nexus.Credentials.FOR_LOOKUP)
        except nexus.NexusError as exc:
            raise GatewayError(exc.code, exc.detail,
                               answered=exc.answered,
                               body=getattr(exc, "body", None)) from None

        member = payload.get("member") or {}
        provider = payload.get("provider") or {}
        practice = str(provider.get("ahfoz_number") or "").strip()
        if not practice:
            raise GatewayError(
                "VALIDATION_FAILED",
                "Nexus will not answer an enquiry that does not say which "
                "pharmacy is asking, and no practice number was given.")
        if not (str(member.get("policy_number") or "").strip()
                or str(member.get("national_id") or "").strip()):
            raise GatewayError(
                "VALIDATION_FAILED",
                "Nexus matches a member on a membership number or a national "
                "identity number, and neither was given.")

        fund = (funder.switch_fund_code or "").strip()
        if not fund:
            raise GatewayError(
                "VALIDATION_FAILED",
                f"The fund code NH263 knows {funder.name} by is not recorded "
                "against this funder, so there is nothing to look the member "
                "up under.")

        # BUILT IN ONE PLACE, BECAUSE TWO PLACES CANNOT BE KEPT IDENTICAL.
        # `nexus_member` holds a short memo keyed on the question, and
        # anything that wants to put these enquiries CONCURRENTLY has to
        # produce a byte-identical body or the memo misses and the work is
        # done twice. Reconstructing this call site by hand was tried and
        # the bodies did not match. See `the_member_enquiry`.
        body = the_member_enquiry(member, funder, practice, creds)

        # WHAT ACTUALLY WENT ON THE WIRE, WHERE THE RECORD WILL SEE IT.
        #
        # `gateway_transactions.request_json` stores the caller's INTERNAL
        # shape - `member.policy_number`, `provider`, `expect` - and not
        # this body, so the two identifiers that decide who was asked have
        # never been recorded at all. `last_lookups` has been reading them
        # out of that column since it was written and getting an empty
        # string every time.
        #
        # It cost a diagnosis today: a lookup makes six calls, three of
        # them under the same dependant code, and there was no way to tell
        # which were the code sweep and which were a hunt for the right
        # fund - because the only thing distinguishing them is the pair
        # below. Without it, "why is this slow" cannot be answered from
        # the log, only guessed at.
        #
        # WRITTEN ONTO THE PAYLOAD because the caller records it AFTER
        # this returns, and this is the same object. Named `wire` so it
        # reads as what was sent rather than as part of the question.
        payload["wire"] = {
            "funder_code": body.get("funderCode") or "",
            "fund_code": body.get("fundCode") or "",
            "lookup_by": body.get("lookupBy") or "",
            "test_indicator": body.get("testIndicator") or "",
        }

        try:
            reply = nexus_member.ask(body, timeout=LOOKUP_TIMEOUT_SECONDS)
        except nexus.NexusError as exc:
            raise GatewayError(exc.code, exc.detail,
                               answered=exc.answered,
                               body=getattr(exc, "body", None)) from None

        try:
            said = nexus_member.read(
                reply, suffix=str(member.get("dependent_code") or "").strip(),
                # WHO WE BELIEVE THAT CODE TO BE. Passed so the reply can be
                # checked against the record it was asked on behalf of: a
                # wrong dependant code is answered, not refused, and without
                # this the answer is about whoever that code belongs to.
                #
                # Carried BESIDE the member rather than in it. `request` sends
                # `member.first_name` and `member.last_name` to NH263 as
                # `firstName` and `lastName`, and nothing populates them
                # today; filling them to satisfy a comparison made here would
                # change what a working lookup puts on the wire and let their
                # own name matching decide the answer. This is our question
                # about their reply, so it never leaves the building.
                expect=payload.get("expect") or {})
        except nexus_member.NotFound as exc:
            # answered: the funder replied and placed no such beneficiary. Not
            # an outage, and the sentence names the card and the dependant
            # code to check.
            # `found: False` is how a caller tells "this suffix is wrong" from
            # "this member is off the scheme". Both are MEMBER_NOT_COVERED and
            # the advice is opposite: the first is worth re-asking under
            # another dependant code, the second is a conversation with the
            # patient. See `member_standing`, which does the re-asking.
            raise GatewayError(
                "MEMBER_NOT_COVERED", str(exc), answered=True,
                body={"found": False,
                      # The roster where their reply carried one, so the caller
                      # can tell "this policy exists and this patient is one of
                      # these people" from "nobody knows this membership".
                      "policy": list(getattr(exc, "policy", []) or []),
                      # AND WHAT THEY WROTE. `str(exc)` is this product's
                      # sentence with their text appended inside it as a
                      # clause; a caller that has to quote NH263 - which is
                      # every one of their negative member checks - needs the
                      # string on its own.
                      "their_message": getattr(exc, "their_message", "") or ""},
            ) from None

        # A MEMBERSHIP THAT IS NOT IN FORCE IS A REFUSAL, NOT A BALANCE. The
        # two are separated because the advice differs: a suspended member can
        # pay their subscription, a terminated one cannot.
        # Both carry `found: True`: the funder located this beneficiary and
        # then refused them, which is a different fact from not finding them
        # at all and is the one that settles the dependant code.
        # AND WHO IT WAS ABOUT TRAVELS WITH THE REFUSAL.
        #
        # These two raise before the answer below is built, so without this a
        # terminated relative is reported as the patient being terminated -
        # which is the commonest shape of the fault at CareXpress, where
        # almost every membership a funder recognises comes back TERMINATED.
        # Vanessa Tokonyai's membership number has one person on it, a man
        # called Arnold Kunaka, terminated; the counter was told her card was
        # dead. `member_standing` reads these keys and asks again under the
        # code her own name points at before believing any of it.
        refused = {"found": True, "standing": said["standing"],
                   "name_agrees": said["name_agrees"],
                   "policy": said["policy"],
                   "member": said["member"],
                   # THEIR OWN WORDS TRAVEL WITH THE REFUSAL. `whole` below is
                   # this product's sentence about it, written to be read at a
                   # counter; a caller that has to answer NH263 needs what
                   # NH263 actually wrote, and it was stopping here.
                   "their_message": said.get("their_message") or ""}

        # AND THE SENTENCE SAYS WHO IT WAS ABOUT, NOT ONLY THE BODY.
        #
        # `name_agrees` has travelled with this refusal since Vanessa
        # Tokonyai, and `member_standing` reads it - so the standing mark says
        # "this membership number is not this patient's" while the claim built
        # from the same refusal said "the funder reports this membership is
        # suspended". Seen side by side on Jairos Hlatywayo, 25 October 2026:
        # the mark named CHERRIES VOLLEYBALL KIWI as the person the answer was
        # about, and the claim told the counter his membership was suspended.
        #
        # The second sentence is a statement about the patient that the funder
        # did not make about the patient, which is the one thing a claim may
        # never do. The code is unchanged and so is everything that reads it;
        # only the words a person sees are put right.
        whole = said["said"]
        if said["name_agrees"] is False:
            who = said["member"] or {}
            other = " ".join(part for part in (who.get("first_name"),
                                               who.get("last_name"))
                             if part).strip()
            named = said.get("funder_name") or "The funder"
            whole = (
                f"{named} answered about somebody else"
                + (f", {other}" if other else "")
                + ", so this is not a finding about this patient. The "
                  "membership number needs re-reading from their card before "
                  "anybody is told their cover is not in force.")

        if said["standing"] in ("SUSPENDED", "LAPSED"):
            raise GatewayError("MEMBER_SUSPENDED", whole, answered=True,
                               body=refused)
        if said["standing"] == "TERMINATED":
            raise GatewayError("MEMBER_NOT_COVERED", whole,
                               answered=True, body=refused)

        benefits = said["benefits"]
        return {
            "status": "ELIGIBLE" if said["standing"] == "ACTIVE" else "UNKNOWN",
            "funder_response_code": said["standing"],
            # Nothing was submitted to be matched: this call asks who somebody
            # is, and a verification is a different call with a print in it.
            "biometric_verification": None,
            "benefit_details": {
                # Deliberately absent. See the module note in nexus_member.
                "global_limit": None,
                "available_balance": None,
                "co_payment_required": None,
                "co_payment_percentage": None,
                "benefits": benefits,
                "said": self._benefits_in_words(benefits, said),
            },
            "member_standing": {
                "standing": said["standing"],
                "said": said["said"],
                "funder_name": said["funder_name"] or funder.name,
                "product_name": said["product_name"],
                # WHICH FUND THEY ANSWERED ON, AND IN WHAT CURRENCY.
                #
                # `nexus_member.read` has always pulled both out of their
                # reply, with a note explaining why they matter, and this
                # method dropped them on the floor - so every lookup learned
                # the fund from the funder themselves and discarded it before
                # anything could read it.
                #
                # It is their answer about this member, not a guess from a
                # name, and it decides which account a claim settles into. An
                # enquiry that names a funder rather than a fund has one of
                # that administrator's funds chosen by their platform, and
                # where that is not the one this pharmacy asked under, the
                # money goes somewhere other than where the screen implies.
                "fund_code": said["fund_code"],
                "currency": said["currency"],
                #: Their fund against ours, said plainly, because nothing was
                #: comparing them. Empty where they named no fund.
                "answered_on_another_fund": bool(
                    said["fund_code"]
                    and said["fund_code"].upper() != fund.upper()),
                "asked_under": fund,
                "member": said["member"],
                #: WHETHER THEY ANSWERED ABOUT THE PERSON WE ASKED ABOUT.
                #
                #: A wrong dependant code is answered, not refused, so this is
                #: the only thing between a true reply about a relative and a
                #: screen reporting it as this patient's cover. `policy` is
                #: the roster to settle it with, and is empty unless there is
                #: something to settle. See `nexus_member.is_the_same_person`.
                "name_agrees": said["name_agrees"],
                "suffix_asked": said["suffix_asked"],
                "policy": said["policy"],
                "beneficiaries_on_policy": said["beneficiaries_on_policy"],
                "biometric": said["biometric"],
                # AND THEIR OWN TEXT, WHICH THIS DICT WAS DROPPING.
                #
                # `read` has returned `their_message` since their words were
                # first kept, and both refusal bodies above carry it. This
                # one is built field by field from `said`, and the field was
                # not among them - so on every lookup their platform ANSWERED,
                # which is most of them, their sentence reached here and went
                # no further. A screen showing it had nothing to show, and the
                # only words left were this product's.
                #
                # Measured against the production estate on 9 November 2026:
                # forty of the last forty eligibility replies carried an empty
                # one, and the newest of them had no such key at all.
                "their_message": said.get("their_message") or "",
            },
        }

    @staticmethod
    def _benefits_in_words(benefits: list, said: dict) -> str:
        """What to show where another funder would show one balance."""
        if not benefits:
            return ("This funder does not publish an overall limit, and it "
                    "returned no benefit balances for this membership. What is "
                    "left can only be established by claiming.")
        named = ", ".join(
            f"{b['description'] or b['code']} "
            + (f"{b['currency'] or ''} {b['balance']:.2f}".strip()
               if b["balance"] is not None else "balance not given")
            for b in benefits[:6])
        more = "" if len(benefits) <= 6 else f", and {len(benefits) - 6} more"
        return (f"This funder publishes a balance for each benefit rather than "
                f"one limit for the membership. {len(benefits)} benefit(s): "
                f"{named}{more}.")

    def verify_biometric(self, payload: dict, funder: Funder) -> dict:
        """Their section 4: match this print against the vault, now.

        Called between the scan and the dispensing, so a card that is not this
        person's is found while they are still at the counter rather than on a
        rejection three weeks later. Nothing is submitted and nothing is
        reserved - see the module note in `nexus_biometric`, and in particular
        what became of pre-sign.
        """
        creds = nexus.Credentials()
        try:
            # The same four this platform insists on for a lookup: a verify is
            # an enquiry, and the authKey NH263 have not issued yet is sent
            # when it exists rather than demanded before the call is allowed.
            creds.require(nexus.Credentials.FOR_LOOKUP)
        except nexus.NexusError as exc:
            raise GatewayError(exc.code, exc.detail,
                               answered=exc.answered,
                               body=getattr(exc, "body", None)) from None

        member = payload.get("member") or {}
        block = payload.get("biometric") or {}
        practice = str((payload.get("provider") or {}).get("ahfoz_number")
                       or "").strip()
        if not practice:
            raise GatewayError(
                "VALIDATION_FAILED",
                "Nexus will not match a print without knowing which pharmacy "
                "is asking, and no practice number is recorded.")
        if not str(block.get("template") or "").strip():
            raise GatewayError("BIOMETRIC_REQUIRED",
                               "There is no print to match.")
        fund = (funder.switch_fund_code or "").strip()
        if not fund and not (funder.switch_funder_code or "").strip():
            raise GatewayError(
                "VALIDATION_FAILED",
                f"The fund code NH263 knows {funder.name} by is not recorded "
                "against this funder, so there is no vault to match against.")

        body = nexus_biometric.request(
            member, block,
            reference=new_transaction_id(),
            practice_number=practice,
            fund_code=fund,
            funder_code=(funder.switch_funder_code or fund),
            system_identifier=creds.nexus_system_identifier,
            auth_key=creds.nexus_auth_key,
            test_indicator=nexus.test_indicator())

        try:
            # THE SAME BET AS A LOOKUP, NOT THE SAME BET AS A CLAIM. A
            # verification files nothing and reverses nothing: it asks their
            # vault whether a print matches, and abandoning the question
            # leaves their records exactly as they were, so it can simply be
            # asked again. What it does have that a lookup has not is a finger
            # held on a reader while somebody waits, which is the least
            # patient moment in the whole counter. Enrolment below keeps the
            # sixty, because that one does write to their vault.
            reply = nexus_biometric.ask(body, timeout=LOOKUP_TIMEOUT_SECONDS)
        except nexus.NexusError as exc:
            raise GatewayError(exc.code, exc.detail,
                               answered=exc.answered,
                               body=getattr(exc, "body", None)) from None

        try:
            return nexus_biometric.read(reply)
        # THEIR OWN ANSWER TRAVELS WITH THE REFUSAL, in `body`. It used to be
        # thrown away here: their status, their reference, their three scores
        # and their message verbatim all collapsed into one sentence, so the
        # switch log kept four words of theirs and nothing to debug from. The
        # sentence is for the counter; the body is for whoever is asked a
        # fortnight later why a print was refused.
        except nexus_biometric.NotChecked as exc:
            # They answered and compared nothing, which is a refusal of the
            # REQUEST and says nothing about the patient. VALIDATION_FAILED
            # rather than BIOMETRIC_FAILED, so the counter reads it as "not
            # checked" rather than "not this member". See NotChecked.
            raise GatewayError("VALIDATION_FAILED", exc.said,
                               answered=True, body=exc.detail) from None
        except nexus_biometric.NotVerified as exc:
            # answered: the vault was reached and the print is not this
            # member's. A counter has to be able to tell that apart from the
            # switch being down, because only one of the two is a reason to
            # stop handing over medicine.
            raise GatewayError("BIOMETRIC_FAILED", exc.said,
                               answered=True, body=exc.detail) from None

    def enrol_biometric(self, payload: dict, funder: Funder) -> dict:
        """Their section 4.1: six to ten prints, filed once per beneficiary.

        WHY A PHARMACY DOES THIS AT ALL, when it looks like the funder's job.
        Their section 4 puts enrolment at a POST the PROVIDER makes, sent with
        the provider's own ahfozNumber, and the reader is on the counter. A
        member their platform reports as not enrolled cannot have a print
        matched, so until somebody enrols them every claim for them travels on
        a bypass - and their 6.3.2 says a bypass "must not be allowed by
        default and should only be enabled for specific providers". First
        Mutual Health refused 948 patients' claims over exactly that. The
        pharmacy standing in front of the patient with the sensor is the one
        party able to end it.

        The checks their 4.1 publishes are made before the call rather than
        after it, in `nexus_biometric.enrol_request`: a part-enrolment is worse
        than none, because their vault would then hold prints that cannot
        satisfy their own rule and every later verification would fail for a
        reason invisible from this end.
        """
        creds = nexus.Credentials()
        try:
            creds.require(nexus.Credentials.FOR_LOOKUP)
        except nexus.NexusError as exc:
            raise GatewayError(exc.code, exc.detail,
                               answered=exc.answered,
                               body=getattr(exc, "body", None)) from None

        member = payload.get("member") or {}
        prints = payload.get("prints") or []
        practice = str((payload.get("provider") or {}).get("ahfoz_number")
                       or "").strip()
        if not practice:
            raise GatewayError(
                "VALIDATION_FAILED",
                "NH263 file an enrolment against the pharmacy that took the "
                "prints, and no practice number is recorded for this one.")
        fund = (funder.switch_fund_code or "").strip()
        if not fund and not (funder.switch_funder_code or "").strip():
            raise GatewayError(
                "VALIDATION_FAILED",
                f"The fund code NH263 know {funder.name} by is not recorded "
                "against this funder, so there is no vault to enrol into.")

        try:
            body = nexus_biometric.enrol_request(
                member, prints,
                reference=new_transaction_id(),
                practice_number=practice,
                fund_code=fund,
                funder_code=(funder.switch_funder_code or fund),
                system_identifier=creds.nexus_system_identifier,
                auth_key=creds.nexus_auth_key,
                test_indicator=nexus.test_indicator())
        # THEIR 4.1 MINIMUM, SAID AS AN INSTRUCTION. `enrol_request` raises
        # ValueError with the sentence a counter needs - how many were taken
        # and that the rest go on the reader - so it travels rather than
        # becoming a 500 with a Python message in it.
        except ValueError as exc:
            raise GatewayError("VALIDATION_FAILED", str(exc)) from None

        try:
            reply = nexus_biometric.enrol(body, timeout=SWITCH_TIMEOUT_SECONDS)
        except nexus.NexusError as exc:
            raise GatewayError(exc.code, exc.detail,
                               answered=exc.answered,
                               body=getattr(exc, "body", None)) from None

        try:
            return nexus_biometric.read_enrol(reply)
        except nexus_biometric.NotEnrolled as exc:
            # NOT `BIOMETRIC_FAILED`, which means "this print is not this
            # member's" and maps to a 401 on the gateway's own API. An
            # enrolment that did not take is nothing of the kind: nobody has
            # been refused and nobody has been accused, and the counter's
            # endpoint answers it with a sentence.
            raise GatewayError("ENROLMENT_FAILED", exc.said,
                               answered=True, body=exc.detail) from None

    def claim(self, payload: dict, funder: Funder) -> SwitchResult:
        return self._send(payload, funder, kind=nexus_claim.CLAIM)

    def reverse(self, payload: dict, funder: Funder, *, claim_number: str) -> SwitchResult:
        """Take back a claim the funder has already accepted.

        Their section 6.5: the same endpoint, the transaction type set to RV,
        and the original claim number named. A reversal is how a cancelled
        dispensing stops being owed, and without it the pharmacy is paid for
        medicine it has back on the shelf.
        """
        if not claim_number:
            raise GatewayError(
                "VALIDATION_FAILED",
                "A reversal has to name the claim it reverses, and none was given.")
        return self._send(payload, funder, kind=nexus_claim.REVERSAL,
                          reverses=claim_number)

    def amend(self, payload: dict, funder: Funder, *,
              claim_number: str) -> SwitchResult:
        """Their 6.5 amendment: the same endpoint, type AM, linked to the
        original. What is sent is the claim as it should have been - every
        line that is staying and the corrected details - rather than a diff,
        because their record format has no way to express a diff."""
        if not claim_number:
            raise GatewayError(
                "VALIDATION_FAILED",
                "An amendment has to name the claim it corrects, and none was "
                "given.")
        return self._send(payload, funder, kind=nexus_claim.AMENDED,
                          reverses=claim_number)

    def add_lines(self, payload: dict, funder: Funder, *,
                  claim_number: str) -> SwitchResult:
        """Their 6.5 added lines: type ADD, carrying ONLY the new medicines.

        The distinction from an amendment is the one that decides whether a
        pharmacy is paid twice: AM replaces what the funder holds, ADD is
        added to it. Sending the whole claim as an ADD would ask the funder to
        pay for every line a second time.
        """
        if not claim_number:
            raise GatewayError(
                "VALIDATION_FAILED",
                "Added lines have to name the claim they belong to, and none "
                "was given.")
        return self._send(payload, funder, kind=nexus_claim.ADDED_LINES,
                          reverses=claim_number)

    def _send(self, payload: dict, funder: Funder, *, kind: str,
              reverses: str = "") -> SwitchResult:
        creds = nexus.Credentials()
        try:
            creds.require()
        except nexus.NexusError as exc:
            # The gateway's callers are promised GatewayError and nothing else.
            # A NexusError escaping here is a 500 at a counter instead of a
            # sentence naming the credential nobody has been given.
            raise GatewayError(exc.code, exc.detail,
                               answered=exc.answered,
                               body=getattr(exc, "body", None)) from None

        header = payload.get("transaction_header") or {}
        number = str(header.get("transaction_id") or "").strip() or new_transaction_id()

        try:
            body = nexus_claim.build(
                payload, funder,
                transaction_number=number,
                system_identifier=creds.nexus_system_identifier,
                software_identifier=creds.software_identifier,
                test_indicator=nexus.test_indicator(),
                destination_code=creds.destination_code,
                kind=kind, reverses=reverses,
            )
        except nexus_claim.Short as exc:
            # Something compulsory is absent. Named in the words of the record
            # it is missing from rather than the words of their specification,
            # because the person who has to supply it is looking at a patient.
            raise GatewayError(
                "VALIDATION_FAILED",
                f"Nexus will not take this claim without {exc}.") from None

        # Their authKey is a per-call key for the integrated system, carried in
        # the body rather than a header. Added after the payload is built so it
        # is never part of what `nexus_claim` can be tested against, and so a
        # test fixture cannot accidentally contain a real one.
        body["request"]["authToken"] = creds.nexus_auth_key

        try:
            reply = nexus.call(self.CLAIM_PATH, body,
                               timeout=SWITCH_TIMEOUT_SECONDS)
        except nexus.NexusError as exc:
            raise GatewayError(exc.code, exc.detail,
                               answered=exc.answered,
                               body=getattr(exc, "body", None)) from None

        answer = nexus_claim.read(reply, payload)
        self._refuse_known_rejections(answer)

        return SwitchResult(
            reference=answer["reference"] or number,
            funder_reference=answer["funder_reference"],
            # The gateway publishes three statuses and Nexus has seven. Pended,
            # settled and reversed are real outcomes that are not any of the
            # three, so they are carried through rather than flattened: a
            # pended claim called REJECTED is money written off that is still
            # coming. Callers that only know three see the status and the
            # message together, which is what the screens read.
            status=answer["status"],
            approved=answer["approved"],
            lines=answer["lines"],
            message=answer["message"],
            their_message=answer.get("their_message") or "",
            rejection_reason=answer["rejection_reason"],
            capture=answer.get("capture") or {},
            # Their reply itself, so a reading of it can be corrected later.
            raw=nexus_claim.without_prints(reply if isinstance(reply, dict)
                                           else {}),
            # What `nexus_claim.build` put in claimHeader.claimNumber, which is
            # what their document upload has to be addressed to.
            claim_number=(str(payload.get("claim_number") or "").strip() or number),
        )

    @staticmethod
    def _refuse_known_rejections(answer: dict) -> None:
        """Turn the rejections that have their own gateway code into that code.

        ONLY THE ONES THAT CAN BE RECOGNISED. NH263's specification lists the
        seven claim response codes and does not publish the message codes that
        come with them: the examples show NX0950, NX1222, NX4001, 130, 151 and
        a bare 6 with no key anywhere. So this reads their words, which is
        fragile, and is deliberately narrow for that reason. Everything it does
        not recognise stays a rejection carrying the funder's own sentence,
        which is the honest outcome.

        Their message code list is the one thing still worth asking them for.

        ONE MESSAGE AT A TIME, AND ONLY THE REFUSALS. This used to read the
        whole reply joined into one string, and on 24 October 2026 that cost a
        real claim its answer. The funder sent two unrelated messages - a
        WARNING about the prescriber, "Referral provider number (role RF) does
        not match a valid provider in the system", and a refusal, "No match
        found for biometric". Joined, the string held "biometric" from one and
        "not match" from the other, so the failed-fingerprint rule matched
        across two sentences that neither of them says. The claim became a
        gateway error, its capture result was thrown away, and the screen told
        a dispenser the claim never reached a funder while quoting the funder.

        So each message is tested on its own, and a W or an I cannot contribute
        a word to a refusal's meaning: their W is a thing they did anyway.
        """
        if answer["status"] not in ("REJECTED",):
            return
        rows = ((answer.get("capture") or {}).get("messages")
                or [{"kind": "refused", "said": answer.get("message") or "",
                     "theirs": ""}])
        for row in rows:
            if str(row.get("kind") or "") != "refused":
                continue
            # Theirs and ours for the same message are one message, so both are
            # searched - their sentence is the specific one and ours is the
            # one that survives a wording change at their end.
            said = f"{row.get('theirs') or ''} {row.get('said') or ''}".lower()
            # THE REFUSAL, NOT THE WHOLE TRANSCRIPT. `message` is every
            # word they sent, and every test claim opens with
            # "Transaction processed in test environment".
            whole = answer.get("rejection_reason") or answer["message"]
            if "arrear" in said or "suspend" in said or "lapsed" in said:
                raise GatewayError("MEMBER_SUSPENDED", whole, answered=True,
                                   body=answer.get("capture") or {})
            if "biometric" in said and ("not match" in said or "mismatch" in said
                                        or "no match" in said or "failed" in said):
                raise GatewayError("BIOMETRIC_FAILED", whole, answered=True,
                                   body=answer.get("capture") or {})
            if "biometric" in said and "requir" in said:
                raise GatewayError("BIOMETRIC_REQUIRED", whole, answered=True,
                                   body=answer.get("capture") or {})
            if "authoris" in said and "requir" in said:
                raise GatewayError("AUTH_REQUIRED", whole, answered=True,
                                   body=answer.get("capture") or {})

    def authorisation(self, payload: dict, funder: Funder) -> dict:
        # Health 263 does offer this - clause 1.1.4 of the HSP contract - so it
        # is unavailable rather than unsupported. The distinction matters: one is
        # waiting on a document, the other will never exist.
        raise GatewayError("SWITCH_UNAVAILABLE",
                           "Health 263 offers authorisations, but the adapter is not "
                           "implemented - supply their REST specification.")

    def remittance_advice(self, db: Session, funder: Funder, since=None) -> list:
        raise GatewayError("SWITCH_UNAVAILABLE",
                           "Health 263 publishes remittance advice, but the adapter is "
                           "not implemented - supply their REST specification. Advices "
                           "can be imported as CSV in the meantime.")


class MediswitchSwitch(SwitchAdapter):
    """Mediswitch — SOAP/XML.

    NOT IMPLEMENTED. Needs the WSDL, the SOAP envelope shape, and the fault-code
    vocabulary so faults can be mapped onto the gateway error codes above.
    """

    switch_id = "MEDISWITCH"

    def eligibility(self, payload: dict, funder: Funder) -> dict:
        raise GatewayError("SWITCH_UNAVAILABLE",
                           "The Mediswitch adapter is not implemented, supply the WSDL "
                           "and fault-code list.")

    def claim(self, payload: dict, funder: Funder) -> SwitchResult:
        raise GatewayError("SWITCH_UNAVAILABLE",
                           "The Mediswitch adapter is not implemented.")


class DirectFunderSwitch(SwitchAdapter):
    """A funder integrated directly rather than through a switch."""

    switch_id = "DIRECT"

    def eligibility(self, payload: dict, funder: Funder) -> dict:
        raise GatewayError(
            "SWITCH_UNAVAILABLE",
            f"A direct adapter for {funder.funder_id} is not implemented. This "
            "funder is routed to DIRECT, which means it settles without a switch. "
            "Supply that funder's own API specification and add one adapter "
            "class, or route it to a switch instead.")

    def claim(self, payload: dict, funder: Funder) -> SwitchResult:
        raise GatewayError(
            "SWITCH_UNAVAILABLE",
            f"A direct adapter for {funder.funder_id} is not implemented. This "
            "funder is routed to DIRECT, which means it settles without a switch. "
            "Supply that funder's own API specification and add one adapter "
            "class, or route it to a switch instead.")


ADAPTERS = {a.switch_id: a for a in (
    SimulatorSwitch(), Health263Switch(), MediswitchSwitch(), DirectFunderSwitch(),
)}


def adapter_for(funder: Funder, override: str = "") -> SwitchAdapter:
    """Routing engine: the payload names a switch, the funder decides by default."""
    switch_id = (override or funder.switch_id or "SIMULATOR").upper()
    adapter = ADAPTERS.get(switch_id)
    if not adapter:
        raise GatewayError("SWITCH_UNAVAILABLE", f"No adapter registered for switch '{switch_id}'.")
    return adapter


# ---------------------------------------------------------------------------
# Audit
# ---------------------------------------------------------------------------


def the_member_enquiry(member: dict, funder, practice: str, creds) -> dict:
    """The wire body of a membership enquiry: the only place it is built.

    WHY IT IS A FUNCTION. `nexus_member.ask` holds an answer for a few
    seconds, keyed on the question, so the same enquiry put twice costs one
    round trip. That is what lets a caller fire a whole dependant-code
    sweep CONCURRENTLY and then let the ordinary serial walk read the
    answers back for free - but only if both produce the same body down to
    the field. A hand-written copy of this call site was tried and did not
    match: the memo missed, the walk asked everything again, and the warm
    -up had eaten the budget. One function, called by both, makes that
    failure impossible rather than unlikely.
    """
    fund = str(getattr(funder, "switch_fund_code", "") or "").strip()
    return nexus_member.request(
        member,
        practice_number=practice,
        funder_code=(getattr(funder, "switch_funder_code", "") or fund),
        fund_code=fund,
        system_identifier=creds.nexus_system_identifier,
        auth_key=creds.nexus_auth_key,
        test_indicator=nexus.test_indicator())


def credentials_for_a_lookup():
    """The credentials a member enquiry needs, refused the same way.

    Shared for the same reason as the body above: a second caller that
    builds its own is a second caller that can build a different one.
    """
    creds = nexus.Credentials()
    try:
        creds.require(nexus.Credentials.FOR_LOOKUP)
    except nexus.NexusError as exc:
        raise GatewayError(exc.code, exc.detail, answered=exc.answered,
                           body=getattr(exc, "body", None)) from None
    return creds


def new_transaction_id() -> str:
    """A transaction reference that will not collide.

    The first version of this was `TXN-<year>-<5 digits>`: ninety thousand
    possible values a year, against a column declared unique. A pharmacy
    submitting a few hundred claims a week reaches a one-in-a-hundred failure
    rate within a month and a one-in-ten within a year — arriving as a random
    500 on a claim the pharmacist has already dispensed against, and getting
    steadily worse in a way that looks like the system degrading with age.

    It is also the reference a funder quotes six months later when they query a
    payment, so two transactions sharing one is worse than a failure: it makes
    the audit trail ambiguous exactly when it is being relied on.

    Dated for readability, then ten hex characters — about a trillion per day.
    """
    return f"TXN-{datetime.utcnow():%Y%m%d}-{secrets.token_hex(5).upper()}"


def record(db: Session, *, transaction_id: str, kind: str, funder_id: str, switch_id: str,
           status: str, http_status: int, request: dict, response: dict,
           started: float, error_code: str = "", claimed: float = 0.0,
           approved: float = 0.0, switch_ref: str = "", funder_ref: str = "",
           commit: bool = True) -> None:
    """Keep the evidence. `commit=False` where the caller owns the transaction.

    The gateway's own endpoints are one call per request and commit here, which
    is what has always happened. The dispensary is not: a claim is written in
    the middle of settling a sale, and committing from inside that would save a
    half-settled sale if anything after it failed. So that caller flushes and
    its own commit covers this row too.
    """
    # WHETHER THE SWITCH WAS TOLD THIS WAS A TEST, settled here because the
    # indicator is one deployment setting and every adapter that has the
    # concept reads the same one. Written onto the row rather than worked out
    # when somebody looks: the setting changes, and a call made as a rehearsal
    # must not start reading as real the day it is turned off.
    db.add(GatewayTransaction(
        filed_as_test=not nexus.live_claims(),
        transaction_id=transaction_id, kind=kind, funder_id=funder_id, switch_id=switch_id,
        status=status, error_code=error_code, http_status=http_status,
        amount_claimed=claimed, amount_approved=approved,
        switch_reference=switch_ref, funder_reference=funder_ref,
        request_json=json.dumps(redact(request), default=str)[:8000],
        response_json=json.dumps(response, default=str)[:8000],
        duration_ms=int((time.monotonic() - started) * 1000),
    ))
    if commit:
        db.commit()
    else:
        db.flush()


def current_financial_year(today: date | None = None) -> int:
    return (today or date.today()).year
