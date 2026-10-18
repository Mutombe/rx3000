"""Putting the dispensary's own claim through the switch, where there is one.

WHAT WAS WRONG WITH THIS BEFORE

`claims_engine` says of itself that it is "a simulated switch with the same
request/response shape a real integration would use". It adjudicates a claim
against a rule in this software, writes "Approved in full by CIMAS" against it,
and tells nobody that CIMAS has never heard of it. Meanwhile the gateway - the
validation, the error vocabulary, the audit trail, the NH263 adapter - sits
beside it with no caller in the product at all.

So there were two claiming paths: a real one nothing used, and a simulated one
the counter used all day. This is the bridge.

WHAT IT WILL NOT DO

Change what happens for a pharmacy that has no switch. A funder has to be
registered against the scheme, and routed to something other than the
simulator, before a claim leaves the building; without that, the dispensary
adjudicates the way it always has. That is deliberate: the shops running this
today claim on paper and by spreadsheet, and a release that started sending
their claims somewhere would be a release that stopped their counter.

WHEN THE SWITCH CANNOT ANSWER, THE CLAIM IS DEFERRED AND NOT INVENTED

`claims_engine.defer_claim` already exists for exactly this and says why: the
switch is down and the medicine still has to go out. A funder that refuses the
claim is a rejection, in the funder's own words; a switch that cannot be
reached is a deferral, to be sent again later. Those are different things and
the one thing neither of them is, is an approval.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from ..models import Branch, Funder, Patient, Pharmacy, Sale
from . import claim_documents, claim_trail, gateway, scheme_codes

log = logging.getLogger("rx5000.claims")

#: The gateway's seven adjudication outcomes, as the `Claim.status` this
#: product keeps. PENDED is the one worth looking at twice: a funder has taken
#: the claim and a human there has to decide, so it is still submitted and the
#: money is still coming. Calling it rejected writes off what has not been
#: refused.
STATUS = {
    "APPROVED": "approved",
    "PARTIAL": "partial",
    "PENDED": "submitted",
    "SETTLED": "approved",
    "REJECTED": "rejected",
    "REVERSED": "reversed",
    "REVERSAL_FAILED": "submitted",
}

#: Gateway error codes that mean the claim never reached a funder, so it is
#: worth sending again. Everything else is the funder having answered.
WORTH_ANOTHER_GO = ("SWITCH_TIMEOUT", "SWITCH_UNAVAILABLE",
                    "SWITCH_NOT_CONFIGURED", "SWITCH_REJECTED_CREDENTIALS")


@dataclass
class Route:
    """Whether this claim has a switch to go to, and what to say if not."""
    funder: Funder | None = None
    said: str = ""

    @property
    def usable(self) -> bool:
        return self.funder is not None


def route(db: Session, patient: Patient, sale: Sale) -> Route:
    """The funder behind this patient's scheme, in the currency of this sale.

    THE SAME SCHEME IN TWO CURRENCIES IS TWO FUNDS, which is NH263's own
    arrangement and not a modelling choice: Cimas USD and Cimas ZWG carry
    different codes, claim separately and settle separately. So a claim in US
    dollars must go to the US dollar fund, and where only the other one is
    registered the claim does not go at all - billing a ZWG fund in dollars is
    worse than not billing it.
    """
    if not patient or not patient.medical_aid_id:
        return Route(said="This patient has no medical aid on file.")

    funders = (db.query(Funder)
               .filter(Funder.medical_aid_id == patient.medical_aid_id,
                       Funder.active.is_(True))
               .order_by(Funder.id).all())
    if not funders:
        scheme = patient.medical_aid.name if patient.medical_aid else "this scheme"
        return Route(said=f"{scheme} is not registered with a claims switch in "
                          "this system, so the claim was adjudicated here.")

    currency = (sale.currency_code or "").upper()
    if currency:
        matching = [f for f in funders
                    if (f.currency_code or "").upper() == currency]
        if not matching:
            held = ", ".join(sorted({(f.currency_code or "?").upper()
                                     for f in funders}))
            return Route(said=(
                f"This sale is in {currency} and the switch knows this scheme "
                f"only in {held}. A claim in the wrong currency would be paid "
                "in the wrong currency, so it was not sent."))
        funders = matching
    elif len(funders) > 1:
        return Route(said=(
            "This sale does not say which currency it is in and the switch "
            "knows this scheme in more than one, so there is no way to tell "
            "which fund to claim from."))

    funder = funders[0]
    adapter = gateway.ADAPTERS.get((funder.switch_id or "").upper())
    if adapter is None:
        return Route(said=f"No adapter is registered for switch "
                          f"{funder.switch_id!r}, so the claim stayed here.")
    # A SIMULATOR IS NOT A SWITCH. Routing to it would move a fabricated
    # adjudication from one place to another and make it look like it had been
    # somewhere, which is worse than leaving it where everybody knows it is.
    if adapter.switch_id == "SIMULATOR":
        return Route(said=(f"{funder.name} is routed to the claims simulator, "
                           "which adjudicates here and files nothing with "
                           "anybody."))
    return Route(funder=funder)


# ---------------------------------------------------------------------------
# What the gateway is given
# ---------------------------------------------------------------------------

def provider(db: Session, sale: Sale) -> dict:
    """Which pharmacy is claiming, in the shape the gateway asks for.

    The branch's own AHFoZ number where it has one, and the business's
    otherwise: AHFoZ issue per premises and a group may hold several, while a
    single-shop pharmacy has one and records it in the company profile, where
    its registration and VAT numbers already are.

    AND FAILING BOTH, THE NUMBER ALREADY ON THE PRINTED CLAIM FORM.
    `claimform.pharmacy_no` is where a pharmacy puts its AHFoZ number to have
    it printed on the claim forms it hands patients, and it has been filled in
    on this installation since 2 October 2026 - the same number NH263 confirmed
    as launched on 18 October. A pharmacy that has told this software its
    provider number once should not be asked for it again under a second name,
    and the alternative here is refusing to claim for want of a thing we hold.

    The order matters and is not arbitrary: the specific beats the general.
    A branch's own number beats the company's, and anything entered for the
    switch beats one entered for stationery, because a group with several
    premises could have the form configured for whichever shop prints them.
    """
    from ..models import Setting

    pharmacy = db.get(Pharmacy, sale.pharmacy_id) if sale.pharmacy_id else None
    branch = db.get(Branch, sale.branch_id) if sale.branch_id else None

    number = (branch.ahfoz_number or "").strip() if branch else ""
    for key in ("company.ahfoz_number", "claimform.pharmacy_no"):
        if number:
            break
        row = db.query(Setting).filter(Setting.key == key).first()
        number = (row.value or "").strip() if row else ""

    return {
        "ahfoz_number": number,
        "practice_type": "Pharmacy",
        "facility_name": ((branch.name if branch else "")
                          or (pharmacy.name if pharmacy else "")),
    }


def prescriber(db: Session, claimable: list) -> dict:
    """Who wrote the script, which a funder adjudicates the claim against.

    A pharmacy claim has two providers on it: the dispensary that supplied the
    medicine and the practitioner who prescribed it. `Doctor.ahfoz_number`
    already says why, in a comment written long before the switch existed - "a
    claim for a script written by a prescriber the funder cannot identify is
    rejected". Until now nothing carried it onto the claim.

    The first line with a prescription behind it decides. One dispensing can
    hold items from more than one script in principle, but a claim carries one
    referring provider, and the practical case is a single script dispensed in
    one go. Where the lines disagree the first is sent rather than none: a
    funder can be told which prescriber, and cannot be told nobody.

    Returns {} where no line came from a script, where the script never
    recorded a prescriber - their field is nullable because a draft often does
    not know yet - or where the prescriber has no AHFoZ number on file. In each
    of those cases nothing is sent, because the alternative is putting the
    pharmacy's own number in the prescriber's place, which is a false statement
    about who wrote the script.
    """
    from ..models import Doctor, Prescription

    for item in claimable:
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
        number = (doctor.ahfoz_number or "").strip()
        if not number:
            continue
        return {
            "ahfoz_number": number,
            # Their own register's number, kept beside it because the two come
            # from two registers and are not interchangeable.
            "practice_number": (doctor.practice_number or "").strip(),
            "name": (doctor.name or "").strip(),
        }
    return {}


def lines(db: Session, sale: Sale, patient: Patient, claimable: list) -> list:
    """The claim lines, each with what this funder calls the medicine.

    The NAPPI code is resolved per scheme, because it is per scheme: the same
    box has a different code at each funder and `scheme_codes` already holds
    the pharmacy's answer to that. A line with no code at all still goes, and
    the gateway's own validation is what refuses it - this is not the place to
    decide a claim is unsendable, because the message for that belongs on the
    screen where somebody can fix it.
    """
    from . import claims_engine

    codes = scheme_codes.for_products(
        db, patient.medical_aid_id,
        [item.product_id for item in claimable if item.product_id])

    out = []
    for number, item in enumerate(claimable, start=1):
        script = getattr(item, "prescription_item", None)
        amount = claims_engine.asked_for(item)
        quantity = float(item.quantity or 0) or 1.0
        out.append({
            "line_number": number,
            "service_date": (sale.created_at.date() if sale.created_at
                             else datetime.utcnow().date()),
            # A dispensed medicine has no tariff code and is not in the tariff
            # book; a NAPPI is what it is adjudicated on. The gateway reads an
            # empty tariff with a NAPPI beside it as a dispensing line.
            "tariff_code": "",
            "nappi_code": (codes.get(item.product_id) or {}).get("code", ""),
            "description": item.description or "",
            "quantity": quantity,
            "unit_price": round(amount / quantity, 4) if quantity else amount,
            "total_price": amount,
            "supply_days": int(getattr(script, "supply_days", 0) or 0),
            "icd10_code": (getattr(script, "icd10_code", "") or "").strip(),
        })
    return out


def payload(db: Session, sale: Sale, patient: Patient, claim, funder: Funder,
            *, claimable: list, document: bool = True) -> dict:
    """One gateway claim, built from the rows the dispensing actually wrote."""
    from . import claims_engine

    rows = lines(db, sale, patient, claimable)
    primary = next((row["icd10_code"] for row in rows if row["icd10_code"]), "")
    return {
        "transaction_header": {
            "source_system": "DISPENSARY",
            "timestamp": sale.created_at or datetime.utcnow(),
            "switch_destination": funder.switch_id,
            "funder_id": funder.funder_id,
        },
        "provider_details": provider(db, sale),
        "prescriber_details": prescriber(db, claimable),
        "patient_details": {
            "policy_number": (patient.medical_aid_number or "").strip(),
            "dependent_code": (patient.dependent_code or "00").strip() or "00",
            "first_name": patient.first_name or "",
            "last_name": patient.last_name or "",
            "date_of_birth": patient.date_of_birth,
            # Nothing in this product records a patient's gender, and their
            # Record 15 takes U for one nobody has stated. A guess from a first
            # name would be a guess printed on a claim.
            "gender": "",
            "id_number": (patient.id_number or "").strip(),
        },
        "clinical_data": {
            "primary_icd10": primary,
            "secondary_icd10": "",
            "referral_number": (claim.authorisation or "").strip(),
        },
        "claim_lines": rows,
        "totals": {
            "currency": (sale.currency_code or funder.currency_code
                         or "USD").upper(),
            "gross_amount": round(sum(row["total_price"] for row in rows), 2),
        },
        # Our own number for it, which is what a reversal names and what their
        # supporting-document upload is addressed to.
        "claim_number": claim.claim_number,
    }


# ---------------------------------------------------------------------------
# Sending it
# ---------------------------------------------------------------------------

def send(db: Session, sale: Sale, patient: Patient, claim, *,
         claimable: list | None = None, user=None) -> dict | None:
    """Put one claim through the switch. None where there is no switch to use.

    The claim row is updated in place with what the funder decided, the call is
    recorded in the gateway's own audit trail either way, and the prescription
    behind it is queued for upload where the switch gives a window for that.

    NEVER RAISES. This runs in the middle of settling a sale at a counter, and
    a fault in claiming must not become a fault in dispensing: the medicine has
    gone out and the patient is standing there. An unexpected failure holds the
    claim instead, which is a state the product already has a screen for, and
    says in the deferral reason what went wrong.
    """
    chosen = route(db, patient, sale)
    if not chosen.usable:
        return None

    try:
        return _attempt(db, sale, patient, claim, chosen.funder,
                        claimable=claimable, user=user)
    except Exception as exc:                                   # noqa: BLE001
        log.exception("Claiming %s through %s failed unexpectedly",
                      claim.claim_number, chosen.funder.switch_id)
        _refused(db, claim, gateway.GatewayError(
            "SWITCH_UNAVAILABLE",
            "This claim could not be sent because of a fault in this software, "
            f"so it is being held rather than lost: {exc}"))
        return {"sent": False, "switch_id": chosen.funder.switch_id,
                "status": claim.status, "said": claim.response_message,
                "error_code": "SWITCH_UNAVAILABLE"}


def _attempt(db: Session, sale: Sale, patient: Patient, claim, funder: Funder,
             *, claimable: list | None = None, user=None) -> dict:
    """The call itself, once there is a funder to make it to."""
    from . import claims_engine

    if claimable is None:
        claimable = claims_engine.claimable_lines(sale)
    body = payload(db, sale, patient, claim, funder, claimable=claimable)
    adapter = gateway.adapter_for(funder)
    transaction = gateway.new_transaction_id()
    started = time.monotonic()

    try:
        result = adapter.claim(body, funder)
    except gateway.GatewayError as exc:
        gateway.record(db, transaction_id=transaction, kind="claim",
                       funder_id=funder.funder_id, switch_id=adapter.switch_id,
                       status="REJECTED", http_status=exc.http_status,
                       error_code=exc.code, claimed=claim.amount_claimed,
                       request=body, response={"error": exc.detail},
                       started=started, commit=False)
        _refused(db, claim, exc)
        return {"sent": True, "switch_id": adapter.switch_id,
                "status": claim.status, "said": claim.response_message,
                "error_code": exc.code, "transaction_id": transaction}

    _answered(db, claim, result, funder)
    out = {
        "sent": True, "switch_id": adapter.switch_id, "status": claim.status,
        "said": claim.response_message, "transaction_id": transaction,
        "switch_reference": result.reference,
        "funder_reference": result.funder_reference,
        "approved": result.approved,
    }
    gateway.record(db, transaction_id=transaction, kind="claim",
                   funder_id=funder.funder_id, switch_id=adapter.switch_id,
                   status=result.status, http_status=200,
                   claimed=claim.amount_claimed, approved=result.approved,
                   switch_ref=result.reference, funder_ref=result.funder_reference,
                   request=body, response=out, started=started, commit=False)

    out["documents"] = _documents(db, sale, claim, funder, adapter, result,
                                  transaction, user=user)
    return out


def _answered(db: Session, claim, result, funder: Funder) -> None:
    """What the funder decided, onto the claim row and into its trail."""
    claim.status = STATUS.get(result.status, "submitted")
    claim.amount_approved = round(float(result.approved or 0.0), 2)
    claim.patient_liable = round(max(
        float(claim.amount_claimed or 0.0) - claim.amount_approved, 0.0), 2)
    claim.submitted_at = datetime.utcnow()
    claim.submit_attempts = (claim.submit_attempts or 0) + 1
    claim.authorisation = (result.funder_reference or claim.authorisation or "")[:40]
    claim.response_message = (
        f"{funder.name} answered {result.status}"
        + (f": {result.message}" if result.message else ".")
    )[:2000]

    claim_trail.record(db, claim.id, "submitted", at=claim.submitted_at,
                       source="us", currency=claim.currency_code,
                       amount=claim.amount_claimed,
                       said=f"Sent to {funder.name} through {funder.switch_id}.")
    claim_trail.record(db, claim.id, "adjudicated", source="switch",
                       reference=result.reference,
                       currency=claim.currency_code,
                       amount=claim.amount_approved,
                       said=claim.response_message)
    if claim.status == "rejected":
        claim_trail.record(db, claim.id, "rejected", source="switch",
                           reference=result.reference,
                           said=result.rejection_reason or claim.response_message)
    db.flush()


def _refused(db: Session, claim, exc: gateway.GatewayError) -> None:
    """A claim the funder refused, or one that never got there."""
    claim.submit_attempts = (claim.submit_attempts or 0) + 1
    if exc.code in WORTH_ANOTHER_GO:
        # HELD, NOT LOST. The medicine has gone out; this is the state
        # `defer_claim` was written for, and the claim is sent again later.
        claim.status = "deferred"
        claim.deferred_reason = exc.detail[:200]
        claim.deferred_at = datetime.utcnow()
        claim.amount_approved = 0.0
        claim.patient_liable = 0.0
        claim.response_message = (
            f"Held to send again: {exc.detail}")[:2000]
        claim_trail.record(db, claim.id, "created", said=claim.response_message)
    else:
        claim.status = "rejected"
        claim.submitted_at = datetime.utcnow()
        claim.amount_approved = 0.0
        claim.patient_liable = round(float(claim.amount_claimed or 0.0), 2)
        claim.response_message = exc.detail[:2000]
        claim_trail.record(db, claim.id, "submitted", at=claim.submitted_at,
                           currency=claim.currency_code,
                           amount=claim.amount_claimed)
        claim_trail.record(db, claim.id, "rejected", source="switch",
                           said=exc.detail)
    db.flush()


def _documents(db: Session, sale: Sale, claim, funder: Funder, adapter,
               result, transaction: str, *, user=None) -> dict:
    """Queue the prescription behind an accepted claim, inside their window.

    Never raises. The claim is already with the funder, and a failure to render
    a PDF must not turn a filed claim into an error at the counter - the row
    records what happened and the sweep in `claim_documents` carries on.
    """
    if not adapter.DOCUMENT_WINDOW or claim.status in ("rejected", "deferred"):
        return {"required": bool(adapter.DOCUMENT_WINDOW)}

    from . import claim_copy

    try:
        content = claim_copy.for_sale(db, sale, user=user)
    except Exception as exc:                                   # noqa: BLE001
        log.exception("The claim copy for %s could not be rendered", claim.claim_number)
        content = b""
        said = f"the claim copy could not be produced: {exc}"
    else:
        said = ""

    row = claim_documents.owe(
        db, switch_id=adapter.switch_id,
        claim_number=result.claim_number or claim.claim_number,
        file_name=f"claim-copy-{claim.claim_number}.pdf",
        content=content,
        document_type="",
        funder_code=(funder.switch_funder_code or funder.switch_fund_code or ""),
        provider_number=provider(db, sale)["ahfoz_number"],
        member_number=(claim.patient.medical_aid_number or "")
                      if claim.patient else "",
        suffix=(claim.patient.dependent_code or "00") if claim.patient else "00",
        transaction_number=transaction,
        claim_id=claim.id,
        commit=False)
    if row is None:
        return {"required": False}

    # NOT UPLOADED HERE. A document goes up in its own time, for two reasons:
    # a patient is standing at the counter and their change does not wait on a
    # PDF crossing a Zimbabwean connection, and the upload would have to commit
    # to record its outcome while the sale around it is unfinished. The window
    # is an hour and the sweep runs every four minutes, so the queue is where
    # this belongs. See `claim_documents.work`.
    if said:
        row.last_error = f"{said}. {row.last_error or ''}".strip()[:500]
    db.flush()

    return {"required": True} | claim_documents.describe(row)
