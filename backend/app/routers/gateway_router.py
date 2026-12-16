"""Clearinghouse gateway endpoints.

The contract is what the caller sees: one unified payload, one error vocabulary,
and clean HTTP statuses regardless of which switch answered.
"""
import base64
import binascii
import json
import logging
import time
from datetime import datetime

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy import desc, func, or_
from sqlalchemy.orm import Session

from .. import schemas
from ..auth import create_token, get_current_user, verify_password
from ..config import settings
from ..database import get_db
from ..services import paging
from ..models import Funder, GatewayTransaction, Tariff, User
from .. import integrations, nexus_funders, parity
from ..services import (claim_documents, claim_switch, currency, fund_discovery,
                       gateway, member_standing)

router = APIRouter(prefix="", tags=["gateway"])

log = logging.getLogger("rx5000.claims")


def _owe_the_documents(db: Session, body: schemas.ClaimRequest, funder,
                       adapter, result, txn: str) -> dict:
    """Queue what the switch is owed behind an accepted claim, and try at once.

    THIS RUNS AFTER THE CLAIM IS FILED AND MUST NOT RAISE. The claim is already
    with the funder; a fault here would turn a filed claim into a 500 at the
    counter, and the dispenser would submit it again.

    The first upload attempt happens here rather than on the scheduler's next
    pass, because the hour is already running and the caller is the only one
    still holding the file. The queue is the retry, not the first try.
    """
    window = adapter.DOCUMENT_WINDOW
    if not window:
        return {"required": False}

    number = (result.claim_number or result.reference or txn)
    patient = body.patient_details
    rows = []

    try:
        # Nothing supplied is itself an obligation, recorded with the
        # consequence spelled out. See `claim_documents.owe`.
        for document in list(body.documents) or [None]:
            name, kind, content = "", "", b""
            if document is not None:
                name = document.file_name or "document"
                kind = document.document_type
                try:
                    content = base64.b64decode(document.content_base64 or "",
                                               validate=True)
                except (binascii.Error, ValueError):
                    # Not a refusal of the claim, which is already filed. The
                    # row records it as unsendable, which is the truth.
                    content = b""
            row = claim_documents.owe(
                db, switch_id=adapter.switch_id, claim_number=number,
                file_name=name, content=content, document_type=kind,
                # Their funderCode, which is the fund's own identifier at the
                # switch rather than our funder_id. The submission and fund
                # codes beside it address a claim; this addresses the funder.
                funder_code=(getattr(funder, "switch_funder_code", "")
                             or getattr(funder, "switch_fund_code", "") or ""),
                provider_number=body.provider_details.ahfoz_number,
                member_number=patient.policy_number,
                suffix=patient.dependent_code,
                transaction_number=txn)
            if row is not None:
                rows.append(row)

        for row in rows:
            if row.state == "waiting":
                claim_documents.deliver(db, row)
    except Exception as exc:                                   # noqa: BLE001
        # THE CLAIM IS ALREADY WITH THE FUNDER. A fault here must not become a
        # 500, because the dispenser would read that as "it did not go" and
        # send it again.
        log.exception("The document obligation for claim %s was not recorded", number)
        return {"required": True, "documents": [],
                "said": ("This claim was filed, but recording the supporting "
                         f"document it needs failed: {exc}. Upload the "
                         "prescription through the claim itself.")}

    now = datetime.utcnow()
    outstanding = [row for row in rows if row.state != "uploaded"]
    return {
        "required": True,
        "deadline": min((row.due_at for row in rows if row.due_at), default=None),
        "documents": [claim_documents.describe(row, now=now) for row in rows],
        "said": "; ".join(row.last_error for row in outstanding if row.last_error),
    }


def _fail(exc: gateway.GatewayError) -> HTTPException:
    """One shape for every gateway rejection, whatever caused it."""
    detail = {"error_code": exc.code, "message": exc.detail}
    if exc.line_number is not None:
        detail["line_number"] = exc.line_number
    return HTTPException(status_code=exc.http_status, detail=detail)


@router.post("/auth/token", response_model=schemas.TokenGrant)
def issue_token(body: schemas.ClientCredentials, db: Session = Depends(get_db)):
    """OAuth2 client credentials. The client id is a user, the secret its password."""
    if body.grant_type != "client_credentials":
        raise HTTPException(status_code=400, detail={
            "error_code": "UNSUPPORTED_GRANT",
            "message": "Only client_credentials is supported.",
        })
    user = db.query(User).filter(User.username == body.client_id, User.active).first()
    if not user or not verify_password(body.client_secret, user.password_hash):
        raise HTTPException(status_code=401, detail={
            "error_code": "INVALID_CLIENT",
            "message": "Client credentials were not accepted.",
        })
    return {
        "access_token": create_token(user, db),
        "token_type": "Bearer",
        "expires_in": settings.TOKEN_TTL_HOURS * 3600,
    }


@router.post("/eligibility/verify", response_model=schemas.EligibilityResponse,
             dependencies=[Depends(get_current_user)])
def verify_eligibility(body: schemas.EligibilityRequest, db: Session = Depends(get_db)):
    """Check benefits before dispensing. A rejection here costs nothing."""
    started = time.monotonic()
    txn = gateway.new_transaction_id()
    try:
        funder = gateway.resolve_funder(db, body.funder_id)
        gateway.validate_biometric(body.biometric, funder)
        adapter = gateway.adapter_for(funder, body.switch_id)
        result = adapter.eligibility(body.model_dump(), funder)
    except gateway.GatewayError as exc:
        gateway.record(db, transaction_id=txn, kind="eligibility", funder_id=body.funder_id,
                       switch_id=body.switch_id or "", status="REJECTED",
                       http_status=exc.http_status, error_code=exc.code,
                       request=body.model_dump(), response={"error": exc.detail},
                       started=started)
        raise _fail(exc) from exc

    payload = {"transaction_id": txn, **result}
    gateway.record(db, transaction_id=txn, kind="eligibility", funder_id=funder.funder_id,
                   switch_id=adapter.switch_id, status=result["status"], http_status=200,
                   request=body.model_dump(), response=payload, started=started)
    return payload


@router.post("/claims/submit", response_model=schemas.ClaimResponse,
             dependencies=[Depends(get_current_user)])
def submit_claim(body: schemas.ClaimRequest, db: Session = Depends(get_db)):
    """Validate, route, adjudicate. And keep the evidence either way."""
    started = time.monotonic()
    txn = gateway.new_transaction_id()
    header = body.transaction_header
    payload = body.model_dump()

    try:
        funder = gateway.resolve_funder(db, header.funder_id)
        gateway.validate_biometric(body.biometric, funder)

        currency = body.totals.currency.upper()
        if funder.currency_code and currency != funder.currency_code:
            raise gateway.GatewayError(
                "CURRENCY_MISMATCH",
                f"{funder.name} settles in {funder.currency_code}; the claim is in {currency}.",
            )

        # Everything below is rejected here rather than by the switch.
        gateway.validate_icd10(db, body.clinical_data.primary_icd10, required=True)
        if body.clinical_data.secondary_icd10:
            gateway.validate_icd10(db, body.clinical_data.secondary_icd10, required=False)

        if not body.claim_lines:
            raise gateway.GatewayError("VALIDATION_FAILED", "A claim needs at least one line.")

        # A MEDICINE IS NOT PRICED OUT OF THE TARIFF BOOK.
        #
        # The tariff book is the negotiated price list for SERVICES: a
        # consultation, a dressing, a dispensing fee. A dispensed medicine is
        # adjudicated on its NAPPI code against the funder's own formulary and
        # is not in that book at all, so checking it here rejected every
        # dispensing line with "not in the AHFoZ tariff book", which is true and
        # entirely beside the point.
        #
        # Nothing has to declare which kind a line is: a line carrying a NAPPI
        # code is a medicine. What a medicine is still checked for is that its
        # own arithmetic adds up, which is the part of `validate_tariff` that
        # was never about tariffs.
        year = gateway.current_financial_year()
        for line in body.claim_lines:
            if (line.nappi_code or "").strip():
                gateway.validate_line_arithmetic(line)
            else:
                gateway.validate_tariff(db, line, year, currency)

        declared = round(sum(line.total_price for line in body.claim_lines), 2)
        if abs(declared - body.totals.gross_amount) > 0.01:
            raise gateway.GatewayError(
                "VALIDATION_FAILED",
                f"Lines total {declared:.2f} but the header declares "
                f"{body.totals.gross_amount:.2f}.",
            )

        adapter = gateway.adapter_for(funder, header.switch_destination)
        result = adapter.claim(payload, funder)

    except gateway.GatewayError as exc:
        gateway.record(db, transaction_id=txn, kind="claim", funder_id=header.funder_id,
                       switch_id=header.switch_destination or "", status="REJECTED",
                       http_status=exc.http_status, error_code=exc.code,
                       claimed=body.totals.gross_amount,
                       request=payload,
                       response=(getattr(exc, "body", None)
                                 or {"error": exc.detail}),
                       started=started)
        raise _fail(exc) from exc

    shortfall = round(body.totals.gross_amount - result.approved, 2)
    out = {
        "gateway_status": "PROCESSED",
        "transaction_id": txn,
        "switch_reference": result.reference,
        "funder_reference": result.funder_reference,
        "adjudication_summary": {
            "status": result.status,
            "amount_claimed": round(body.totals.gross_amount, 2),
            "amount_approved": result.approved,
            "shortfall_amount": shortfall,
            "rejection_reason": result.rejection_reason,
        },
        "adjudicated_lines": result.lines,
        # The hour starts now, so it is answered now rather than left for
        # somebody to ask about. See `_owe_the_documents`.
        "supporting_documents": _owe_the_documents(db, body, funder, adapter,
                                                   result, txn),
    }
    gateway.record(db, transaction_id=txn, kind="claim", funder_id=funder.funder_id,
                   switch_id=adapter.switch_id, status=result.status, http_status=200,
                   claimed=body.totals.gross_amount, approved=result.approved,
                   switch_ref=result.reference, funder_ref=result.funder_reference,
                   request=payload, response=out, started=started)
    return out


@router.get("/api/gateway/funders", response_model=list[schemas.FunderOut],
            dependencies=[Depends(get_current_user)])
def list_funders(db: Session = Depends(get_db)):
    return db.query(Funder).filter(Funder.active).order_by(Funder.name).all()


@router.get("/api/gateway/routing", dependencies=[Depends(get_current_user)])
def claims_routing(db: Session = Depends(get_db)):
    """Which schemes can be claimed through the switch, and which cannot.

    One screenful of the only thing that decides whether a dispensing reaches a
    funder: `claim_switch.route` matches on `Funder.medical_aid_id`, so a
    scheme with no fund linked to it claims nothing however complete the rest
    of the integration is. Before this there was no way to see that short of
    reading the table by hand, and the first sign of it was a pharmacist being
    told at a counter that the scheme was not registered.

    Read-only. Loading the register is the endpoint below and is deliberately
    a separate, deliberate act.
    """
    from ..models import MedicalAid, Patient

    counts = dict(db.query(Patient.medical_aid_id, func.count(Patient.id))
                  .filter(Patient.medical_aid_number != "")
                  .group_by(Patient.medical_aid_id).all())
    linked = {f.medical_aid_id: f for f in db.query(Funder)
              .filter(Funder.medical_aid_id.isnot(None)).all()}

    schemes = db.query(MedicalAid).order_by(MedicalAid.name).all()
    by_id = {s.id: s for s in schemes}
    # Which scheme already answers for each of their funds, so an unrouted
    # scheme can be told to move its patients rather than offered a fund that
    # will be refused.
    taken_by = {f.switch_fund_code: by_id.get(f.medical_aid_id)
                for f in linked.values() if f.switch_fund_code}

    routed, unrouted = [], []
    for scheme in schemes:
        insured = int(counts.get(scheme.id) or 0)
        funder = linked.get(scheme.id)
        if funder is not None:
            # Only where there is a fund to test. A scheme with none cannot
            # claim by definition, and asking anyway would run the whole
            # "which fund is this likely to be" search twice for every one
            # of them - the unrouted branch below does that search already.
            ready = claim_switch.readiness(db, scheme)
            routed.append({
                "scheme_id": scheme.id,
                "scheme": scheme.name, "scheme_code": scheme.scheme_code or "",
                "currency": scheme.currency_code or "",
                "insured_patients": insured, "fund": funder.name,
                "fund_currency": funder.currency_code or "",
                "fund_code": funder.switch_fund_code or "",
                "submission_code": funder.switch_submission_code or "",
                "switch": funder.switch_id or "", "active": bool(funder.active),
                # THE ROUTE EXISTS AND STILL WILL NOT CARRY A CLAIM.
                #
                # `claim_switch.route_in` matches the fund's currency against
                # the SALE's, so a scheme pointed at a fund in the other
                # currency routes on this screen and refuses at the counter.
                # It is the exact shape of the First Mutual fault: the scheme
                # was linked, and every USD sale against it stayed here.
                # AND ZWL IS ZWG, which this comparison did not know while
                # every other reader of the column did. `nexus_funders.suggest`
                # normalises it - "Their register writes US dollars as USD and
                # Zimbabwe gold as ZWG; a scheme imported here may say ZWL for
                # the same thing" - so a row labelled ZWL pointed at their ZWG
                # fund is correctly linked everywhere except on this screen,
                # which would have called it a mismatch and sent somebody to
                # fix a fund that was right. No live row says ZWL today; an
                # imported register is one upload away from saying it again.
                "mismatch": currency.other_money(scheme.currency_code,
                                                 funder.currency_code),
                # AND THE WHOLE VERDICT, FROM THE CODE THAT ACTUALLY DECIDES.
                #
                # `mismatch` above is this screen's own reading of one of the
                # several reasons a route refuses, and it was the only one
                # drawn - so a funder pointed at the simulator, or a switch
                # with no adapter registered, appeared on this screen as a
                # scheme that claims and refused every claim at the counter.
                # `claim_switch.readiness` asks `route_in`, which is what the
                # counter asks, so this screen cannot say yes to something
                # the counter will say no to.
                "ready": ready.usable,
                "blocked": ready.said,
            })
            continue
        likely = nexus_funders.suggest(scheme.name, scheme.currency_code or "")
        # THE SAME FUND UNDER TWO SCHEME NAMES, which is the ordinary case in
        # a pharmacy that imported a patient list and was set up for NH263
        # afterwards: one scheme carries the patients and another carries the
        # code. Pointing the fund at this one is refused, correctly, because
        # it would unroute the other. So the answer is not a picker at all -
        # it is "move these patients onto that scheme" - and this is what
        # lets the screen say so instead of offering a dead end.
        twin = None
        for item in likely:
            holder = taken_by.get(item["fund_code"])
            if holder and holder.id != scheme.id:
                twin = {"fund": item["name"], "fund_code": item["fund_code"],
                        "scheme": holder.name, "scheme_id": holder.id,
                        "insured_patients": int(counts.get(holder.id) or 0)}
                break
        unrouted.append({
            "scheme_id": scheme.id,
            "scheme": scheme.name, "scheme_code": scheme.scheme_code or "",
            "insured_patients": insured,
            "currency": scheme.currency_code or "",
            # Offered, never chosen: see `nexus_funders.suggest`.
            "likely": likely,
            "twin": twin,
        })
    unrouted.sort(key=lambda row: -row["insured_patients"])
    # The ones that will refuse at the counter first, then by how many people
    # that is. A scheme that claims cleanly is not what anybody opened this
    # screen to read.
    routed.sort(key=lambda row: (row["ready"], -row["insured_patients"]))

    # WHETHER ANY OF THIS IS REAL, which nothing in the product said.
    #
    # Every call to NH263 carries their test indicator, and it is `Y` until a
    # deployment turns it off - section 2.2 field 11: "Y if sending request to
    # Test environment, N if sending directly to Prod". There is one set of
    # URLs, so the indicator is the whole difference between a rehearsal and a
    # claim. A pharmacy whose claims all go out marked as tests sees them
    # accepted, sees a transaction number come back, and is paid for none of
    # them - and until now there was no screen anywhere that said so.
    from ..services import nexus

    return {
        "register": nexus_funders.PUBLISHED,
        "funds_held": db.query(Funder).count(),
        "files_for_real": nexus.live_claims(),
        # AND WHICH OF THEIR SERVICES ANSWERED, which the indicator above does
        # not say. See `nexus.estate`: the combination that loses money
        # silently is a real funder being sent claims marked as tests, and
        # that reads identically to a claim that will be paid.
        "estate": nexus.estate(),
        "estate_is_rehearsal": nexus.on_rehearsal(),
        "routed": routed,
        "unrouted": unrouted,
        "insured_patients_unrouted": sum(r["insured_patients"] for r in unrouted),
        # WHAT WOULD REFUSE AT A COUNTER TODAY, counted here so a badge can
        # carry it to somebody who has not opened this screen. An unrouted
        # scheme is in this figure too: the question is not "is it linked" but
        # "would a claim for it reach anybody", and those are different.
        "not_ready": len([r for r in routed if not r["ready"]]) + len(unrouted),
        "insured_patients_not_ready":
            sum(r["insured_patients"] for r in routed if not r["ready"])
            + sum(r["insured_patients"] for r in unrouted),
        "funds": [{
            "name": name, "currency": currency, "funder_code": funder_code,
            "submission_code": submission, "fund_code": fund,
            "administrator": nexus_funders.ADMINISTRATORS.get(funder_code, ""),
            "taken_by": (taken_by.get(fund).name
                         if taken_by.get(fund) is not None else ""),
        } for name, currency, funder_code, submission, fund
            in nexus_funders.FUNDS],
    }


@router.post("/api/gateway/routing/load", dependencies=[Depends(get_current_user)])
def load_the_register(db: Session = Depends(get_db)):
    """Put NH263's published fund register into the funders table.

    `nexus_funders.load` was written months ago and had no caller anywhere in
    this software, so the register it holds had never been loaded: this
    installation carried one NH263 funder, with no fund code, no submission
    code and no scheme against it, and every insured patient in the shop routed
    nowhere. A table that only a developer at a prompt can populate is a table
    that stays empty.

    Adds and refreshes. Deletes nothing, switches nothing off, and links a
    scheme only where the scheme's own code is one of NH263's.
    """
    out = nexus_funders.load(db)
    return out | {"routing": "/api/gateway/routing"}


@router.get("/api/gateway/member-standing/{patient_id}",
            dependencies=[Depends(get_current_user)])
def member_standing_for(patient_id: int, fresh: bool = False,
                        db: Session = Depends(get_db)):
    """Who the funder says this member is, for the mark beside their name.

    Asked when a patient is chosen and again when a card is added to one who
    had none - which is NH263's own order of things, section 8.2, and is the
    order this software was not following. See `services/member_standing`.

    `fresh` is what the retry beside the mark sends, and it is the difference
    between the screen asking and a person asking. The screen may be shown
    what the funder said a minute ago; a person who pressed may not.

    Never fails the request. Every outcome is a state and a sentence, because
    the caller is an icon on a counter and a 500 there is a spinner that never
    stops while somebody waits to be served.
    """
    from ..models import Patient

    patient = db.get(Patient, patient_id)
    if patient is None:
        raise HTTPException(404, "No such patient.")
    return member_standing.look_up(db, patient, claim_switch.provider_at(db),
                                   fresh=fresh)


@router.post("/api/gateway/routing/scheme/{scheme_id}/ask-the-funder",
             dependencies=[Depends(get_current_user)])
def ask_the_funder_which_fund(scheme_id: int, patient_id: int = Body(0, embed=True),
                              db: Session = Depends(get_db)):
    """Put the question to the funder instead of making the pharmacy guess it.

    THE QUESTION WAS BEING ASKED OF THE WRONG PARTY. Thirteen of this
    installation's unlinked schemes are ambiguous between two or three funds,
    and every one of them is ambiguous WITHIN ONE ADMINISTRATOR: "Cimas Usd
    Manual" is Cimas Tongaat Hulett or Cimas Healthguard International, and
    nothing in this database says which. It is on the member's card.

    The administrator, though, a scheme's name does identify - and their
    platform will resolve a member to one of that administrator's funds if it
    is asked with the funder code rather than the fund code. So the thing a
    pharmacy cannot know is the thing the funder answers for free, and the
    thing a pharmacy can know is all this call needs to put the question.

    See `fund_discovery` for why this is a separate call from the ordinary
    lookup, and why nothing is linked on the strength of it.
    """
    from ..models import MedicalAid, Patient
    from ..services import nexus

    scheme = db.get(MedicalAid, scheme_id)
    if scheme is None:
        raise HTTPException(404, "No such scheme.")

    if patient_id:
        patient = db.get(Patient, patient_id)
        if patient is None or patient.medical_aid_id != scheme.id:
            raise HTTPException(404, "That patient is not on this scheme.")
    else:
        # ANY MEMBER OF IT WILL DO, because the question is about the fund and
        # not about them. The one with a membership number on file is picked,
        # since a lookup without one has nothing to match on.
        patient = (db.query(Patient)
                   .filter(Patient.medical_aid_id == scheme.id,
                           Patient.medical_aid_number != "")
                   .order_by(Patient.id).first())
        if patient is None:
            raise HTTPException(400, (
                f"No patient on {scheme.name} has a membership number on "
                f"file, so there is nobody for the funder to look up. The "
                f"question needs one member of the scheme to ask about."))

    provider = claim_switch.provider_at(db)
    try:
        return fund_discovery.ask_the_funder(db, scheme, patient, provider)
    except fund_discovery.CannotAsk as exc:
        raise HTTPException(400, str(exc)) from None
    except gateway.GatewayError as exc:
        # THEIR WORDS, which are the useful part. "Provider not launched for
        # soft-launch fund/funder: X" and "no beneficiary found" are weeks
        # apart in what they ask of whom, and a generic failure hides which.
        raise HTTPException(502 if not exc.answered else 400,
                            exc.detail) from None
    except nexus.NexusError as exc:
        raise HTTPException(502, exc.detail) from None


@router.post("/api/gateway/routing/scheme/{scheme_id}",
             dependencies=[Depends(get_current_user)])
def point_a_scheme_at_a_fund(scheme_id: int, fund_code: str = Body("", embed=True),
                             db: Session = Depends(get_db)):
    """Say which of NH263's funds a scheme is, so its claims can go.

    THE FIELD THAT DECIDED EVERYTHING AND HAD NO WRITER.

    `claim_switch.route` sends a claim only where a `Funder` row points at the
    patient's scheme, and `nexus_funders.load` makes that link only where the
    scheme's own code is already one of NH263's. So a pharmacy whose schemes
    were named by hand - which is every pharmacy that imported a patient list -
    had no route for any of them, and `MedicalAid.scheme_code` was read on six
    screens and written on none. There was no form, no endpoint and no import
    that could set it. The one field standing between a dispensing and a funder
    could only be changed by somebody with the database open.

    A claim filed with the wrong fund is settled to the wrong account and found
    on a remittance a month later, so this refuses rather than guesses:

      * a fund their register does not contain,
      * a fund already standing for another scheme, because one fund row points
        at one scheme and silently stealing it would unroute the other,
      * a fund in a currency the scheme is not in - which is the whole First
        Mutual fault, where "First Mutual Health" is their ZWG society and a
        USD sale against it could never have gone anywhere.

    Passing no code unlinks the scheme, which is how a mistake made here is
    undone without a developer.
    """
    from ..models import MedicalAid, Patient

    scheme = db.get(MedicalAid, scheme_id)
    if scheme is None:
        raise HTTPException(404, "No such scheme.")

    wanted = (fund_code or "").strip().upper()
    if not wanted:
        held = (db.query(Funder)
                .filter(Funder.medical_aid_id == scheme.id).first())
        if held is None:
            return {"linked": False,
                    "said": f"{scheme.name} was not pointed at a fund anyway."}
        was = held.name
        held.medical_aid_id = None
        db.commit()
        return {"linked": False, "said": (
            f"{scheme.name} is no longer claimed from {was}. Dispensings "
            "against it are adjudicated here until it is pointed at a fund "
            "again.")}

    fund = nexus_funders.by_fund_code(wanted)
    if fund is None:
        raise HTTPException(400, (
            f"{wanted} is not a fund in NH263's register ({nexus_funders.PUBLISHED}). "
            "The code has to come from them."))

    row = (db.query(Funder)
           .filter(Funder.funder_id == nexus_funders.funder_id(wanted)).first())
    if row is None:
        raise HTTPException(400, (
            f"{fund['name']} is in NH263's register and not in this "
            "pharmacy's funders table. Load the register first."))

    if row.medical_aid_id and row.medical_aid_id != scheme.id:
        other = db.get(MedicalAid, row.medical_aid_id)
        raise HTTPException(409, (
            f"{fund['name']} already stands for "
            f"{other.name if other else 'another scheme'} in this pharmacy. "
            "One fund answers for one scheme, so pointing it here would stop "
            f"{other.name if other else 'that scheme'} claiming. Move the "
            "patients onto one scheme instead, or take the fund off the other "
            "one first."))

    theirs = (fund["currency"] or "").upper()
    ours = (scheme.currency_code or "").upper()
    if ours and theirs and ours != theirs:
        raise HTTPException(400, (
            f"{scheme.name} is recorded in {ours} and {fund['name']} claims in "
            f"{theirs}. The same scheme in two currencies is two funds at "
            "NH263, and a claim in the wrong one is paid into the wrong "
            f"account. Point this scheme at their {ours} fund, or correct the "
            "currency on the scheme if it is wrong."))

    # Both ends, because either alone is half a link: the funder row is what
    # `route` reads, and the scheme's code is what a reload of the register
    # re-links from if the row is ever rebuilt.
    was = scheme.scheme_code or ""
    scheme.scheme_code = fund["submission_code"]
    # A scheme that never said which currency it was in takes the fund's. It
    # is the fund that decides, and a blank here is what let a USD sale be
    # attempted against a ZWG society in the first place.
    if not ours:
        scheme.currency_code = theirs
    row.medical_aid_id = scheme.id
    db.commit()

    insured = (db.query(func.count(Patient.id))
               .filter(Patient.medical_aid_id == scheme.id,
                       Patient.medical_aid_number != "").scalar() or 0)
    return {
        "linked": True,
        "scheme": scheme.name,
        "fund": fund["name"],
        "fund_code": fund["fund_code"],
        "submission_code": fund["submission_code"],
        "currency": theirs,
        "insured_patients": int(insured),
        "was": was,
        "said": (
            f"{scheme.name} now claims from {fund['name']} at NH263, in "
            f"{theirs}. {insured} insured patient"
            f"{'' if insured == 1 else 's'} on it will have their claims sent "
            "to the switch instead of being adjudicated here."),
    }


@router.get("/api/gateway/tariffs", response_model=list[schemas.TariffOut],
            dependencies=[Depends(get_current_user)])
def list_tariffs(q: str = "", year: int = 0, limit: int = 100,
                 db: Session = Depends(get_db)):
    query = db.query(Tariff).filter(
        Tariff.active,
        Tariff.financial_year == (year or gateway.current_financial_year()),
    )
    if q:
        query = query.filter(or_(Tariff.description.ilike(f"%{q}%"),
                                 Tariff.tariff_code.ilike(f"{q}%")))
    return query.order_by(Tariff.tariff_code).limit(limit).all()


def _txn_row(t):
    return {
        "transaction_id": t.transaction_id, "kind": t.kind, "funder_id": t.funder_id,
        "switch_id": t.switch_id, "status": t.status, "error_code": t.error_code,
        "http_status": t.http_status, "amount_claimed": t.amount_claimed,
        "amount_approved": t.amount_approved, "switch_reference": t.switch_reference,
        "funder_reference": t.funder_reference, "duration_ms": t.duration_ms,
        "created_at": t.created_at,
        # Whether the switch was told this was a test. Every other column on
        # this row reads the same for a rehearsal as for a claim.
        "filed_as_test": bool(getattr(t, "filed_as_test", True)),
    }


def _txn_query(db, kind):
    query = db.query(GatewayTransaction)
    if kind:
        query = query.filter(GatewayTransaction.kind == kind)
    return query.order_by(desc(GatewayTransaction.created_at))


@router.get("/api/gateway/transactions", dependencies=[Depends(get_current_user)])
def list_transactions(kind: str = "", limit: int = 100, db: Session = Depends(get_db)):
    """The audit trail, what was sent, what came back, and how long it took."""
    return [_txn_row(t) for t in _txn_query(db, kind).limit(limit).all()]


@router.get("/api/gateway/transactions/paged", dependencies=[Depends(get_current_user)])
def list_transactions_paged(kind: str = "", page: int = 1,
                            per_page: int = paging.DEFAULT_PER_PAGE,
                            db: Session = Depends(get_db)):
    """The switch audit trail, paged. 3,276 behind a cap of 100.

    When a claim is queried weeks later, the request and response that settled
    it are the evidence, and they are not in the most recent hundred.
    """
    result = paging.page(_txn_query(db, kind), page=page, per_page=per_page)
    return result.envelope(_txn_row)


@router.get("/api/gateway/transactions/{transaction_id}",
            dependencies=[Depends(get_current_user)])
def one_transaction(transaction_id: str, db: Session = Depends(get_db)):
    """What was sent on one call, and what came back, word for word.

    THE EVIDENCE WAS ALWAYS KEPT AND NEVER READABLE. Every call writes its
    request and the answer into `gateway_transactions`, and the only way to
    see either was a database client - so when NH263 refused a claim, the
    pharmacy's way of finding out why was to sign in to NH263's own portal
    and look the transaction up there. The row beside this one says a claim
    was REJECTED and gives their code; this says what they actually said.

    The request is the payload as this software built it, with any biometric
    template already stripped by `gateway.redact` before it was stored - the
    template has one life and an audit table is not part of it. Both are
    capped at eight thousand characters where they were written, so a long
    claim is the start of itself rather than nothing at all.
    """
    from ..models import GatewayTransaction

    row = (db.query(GatewayTransaction)
             .filter(GatewayTransaction.transaction_id == transaction_id)
             .first())
    if row is None:
        raise HTTPException(
            404, "There is no call by that number in this pharmacy's log.")

    def read(raw: str):
        """Their shape where it is JSON, their text where it is not."""
        text = (raw or "").strip()
        if not text:
            return None
        try:
            return json.loads(text)
        except ValueError:
            # Truncated at eight thousand characters, or never JSON. Showing
            # the characters beats showing nothing and saying nothing.
            return {"text": text}

    return {
        "transaction_id": row.transaction_id,
        "kind": row.kind,
        "status": row.status,
        "error_code": row.error_code,
        "http_status": row.http_status,
        "created_at": row.created_at,
        "filed_as_test": bool(getattr(row, "filed_as_test", True)),
        "request": read(row.request_json),
        "response": read(row.response_json),
    }


@router.get("/api/gateway/claims/documents", dependencies=[Depends(get_current_user)])
def list_document_obligations(db: Session = Depends(get_db)):
    """Every claim whose supporting documents have not got where they must.

    Waiting, unsendable and out of time together, soonest deadline first,
    because they are one question: which claims are about to stop being owed,
    or already have. A claim reversed for want of a prescription is money the
    pharmacy has spent and will not be paid for, and until something asks this
    the only place it is written down is the log.
    """
    rows = claim_documents.unresolved(db)
    return {
        "obligations": rows,
        "waiting": sum(1 for r in rows if r["state"] == "waiting"),
        "out_of_time": sum(1 for r in rows if r["state"] == "missed"),
        "unsendable": sum(1 for r in rows if r["state"] == "unsendable"),
    }


@router.get("/api/integrations", dependencies=[Depends(get_current_user)])
def list_integrations():
    """What is real and what is pretended, on this installation, right now.

    Published rather than kept in comments, because the answer decides whether a
    pharmacy can go live, and because "the demo worked" is not evidence that
    anything was filed with a funder or a revenue authority.
    """
    return {
        **integrations.production_readiness(),
        "integrations": [{
            "key": i.key, "name": i.name, "category": i.category, "state": i.state,
            "module": i.module, "blocked_on": list(i.blocked_on),
            "unblocks": i.unblocks, "notes": i.notes,
            "production_safe": i.production_safe,
        } for i in sorted(integrations.REGISTRY.values(),
                          key=lambda x: (x.category, x.name))],
    }


@router.get("/api/parity", dependencies=[Depends(get_current_user)])
def feature_parity(area: str = "", state: str = ""):
    """Where RX5000 stands against the system it has to displace.

    Published rather than kept in a document, because the honest answer changes
    every week and a stale document is worse than none.
    """
    features = [f for f in parity.REGISTRY.values()
                if (not area or f.area == area) and (not state or f.state == state)]
    return {
        **parity.summary(),
        "features": [{
            "key": f.key, "name": f.name, "area": f.area, "state": f.state,
            "incumbent": f.incumbent, "shortcut": f.shortcut,
            "why_it_matters": f.why_it_matters, "rx5000": f.rx5000,
        } for f in sorted(features, key=lambda x: (x.area, x.state != "missing", x.name))],
    }


@router.get("/api/gateway/errors", dependencies=[Depends(get_current_user)])
def error_vocabulary():
    """The full error contract, so a caller can code against it."""
    return [{"error_code": code, "http_status": status, "context": context}
            for code, (status, context) in sorted(gateway.ERRORS.items(),
                                                  key=lambda kv: kv[1][0])]
