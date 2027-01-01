import logging
from datetime import date, datetime
from typing import Optional

from fastapi import (APIRouter, Body, Depends, File, Form,
                     HTTPException, Response, UploadFile)
from pydantic import BaseModel
from sqlalchemy import desc, func, or_
from sqlalchemy.orm import Session, joinedload

from .. import helpers, icd10, schemas
from ..services import era
from .. import audit
from ..services import (advice_excel, advice_pdf, claim_assessment,
                        pay_office_page, scheme_page,
                        claim_matching,
                        claim_recon_sheet,
                        claim_receivables as claim_receivables_service,
                        claim_recovery, claim_rules,
                        claim_trail, member_standing, nexus_member)
from ..auth import acting_user, get_current_user, require_role
from .. import auth
from ..database import get_db
from ..models import (
    AuditLog, Claim, ClaimBatch, ClaimDocumentLink, DiagnosisCode, FeeModel, FeeTier, Formulary, FormularyEntry, MedicalAid, PayOffice, Prescription, Product, RemittanceLine, ScriptDocument, User,
)
from ..services import formulary as formulary_service, pricing
from ..services import export_name
from .periods_router import require_step_up

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/claiming", tags=["claiming"],
                   dependencies=[Depends(get_current_user)])


# ---------- ICD-10 ----------
@router.get("/diagnoses", response_model=list[schemas.DiagnosisCodeOut])
def search_diagnoses(q: str = "", chapter: str = "", limit: int = 30,
                     db: Session = Depends(get_db)):
    """Type-ahead over ICD-10. Matches on code prefix or description.

    `chapter` narrows to one body system, given as a range like "J00-J99".
    """
    query = db.query(DiagnosisCode).filter(DiagnosisCode.active)
    if q:
        like = f"%{q.strip()}%"
        query = query.filter(or_(
            DiagnosisCode.code.ilike(f"{q.strip()}%"),
            DiagnosisCode.description.ilike(like),
        ))
    rows = query.order_by(DiagnosisCode.code).limit(limit).all()
    if chapter:
        rows = [r for r in rows if icd10.in_chapter(r.code, chapter)]
    return rows


@router.get("/diagnoses/chapters")
def diagnosis_chapters():
    """The ICD-10 chapter structure.

    Published so a picker can browse by body system instead of demanding the
    user already know the code, which is the difference between a searchable
    reference and a field you have to guess at.
    """
    return icd10.chapters()


@router.get("/diagnoses/validate")
def validate_diagnosis(code: str, db: Session = Depends(get_db)):
    """What is knowable about a code, without pretending the local table is the WHO release.

    Returns a verdict rather than a 404, because "we do not hold a description
    for this" and "this is not a real code" are completely different answers and
    a pharmacist needs to be able to tell them apart.
    """
    verdict = icd10.classify(code)
    found = None
    if verdict["valid_structure"] and verdict["chapter"]:
        found = (db.query(DiagnosisCode)
                 .filter(DiagnosisCode.code == icd10.normalise(code)).first())
    return {
        **verdict,
        "acceptable": bool(verdict["valid_structure"] and verdict["chapter"]
                           and (found is None or found.active)),
        "in_local_table": found is not None,
        "description": found.description if found else "",
        "active": found.active if found else None,
        "note": ("" if found else
                 "This code is well formed and sits in a real ICD-10 chapter, but "
                 "no description is held locally. The local table is a subset of "
                 "the WHO release, not the whole of it, so the code is accepted."),
    }


@router.get("/diagnoses/{code}", response_model=schemas.DiagnosisCodeOut)
def get_diagnosis(code: str, db: Session = Depends(get_db)):
    found = db.query(DiagnosisCode).filter(DiagnosisCode.code == code.upper()).first()
    if not found:
        raise HTTPException(status_code=404, detail=f"ICD-10 code {code} not found")
    return found


# ---------- pay offices ----------
@router.get("/pay-offices", response_model=list[schemas.PayOfficeOut])
def list_pay_offices(db: Session = Depends(get_db)):
    return db.query(PayOffice).order_by(PayOffice.name).all()


@router.post("/pay-offices", response_model=schemas.PayOfficeOut)
def create_pay_office(body: schemas.PayOfficeBase, db: Session = Depends(get_db)):
    if db.query(PayOffice).filter(PayOffice.code == body.code.upper()).first():
        raise HTTPException(status_code=400, detail=f"Pay office {body.code} already exists")
    office = PayOffice(**{**body.model_dump(), "code": body.code.upper()})
    db.add(office)
    db.commit()
    db.refresh(office)
    return office


# ---------- fee models ----------
@router.get("/fee-models", response_model=list[schemas.FeeModelOut])
def list_fee_models(db: Session = Depends(get_db)):
    return db.query(FeeModel).order_by(FeeModel.name).all()


@router.post("/fee-models", response_model=schemas.FeeModelOut)
def create_fee_model(body: schemas.FeeModelCreate, db: Session = Depends(get_db)):
    if db.query(FeeModel).filter(FeeModel.code == body.code.upper()).first():
        raise HTTPException(status_code=400, detail=f"Fee model {body.code} already exists")
    if not body.tiers:
        raise HTTPException(status_code=400, detail="A fee model needs at least one price band")
    open_ended = [t for t in body.tiers if t.up_to is None]
    if len(open_ended) > 1:
        raise HTTPException(status_code=400,
                            detail="Only one band may be open-ended (no ceiling)")
    model = FeeModel(**{**body.model_dump(exclude={"tiers"}), "code": body.code.upper()})
    db.add(model)
    db.flush()
    for tier in body.tiers:
        db.add(FeeTier(fee_model_id=model.id, **tier.model_dump()))
    db.commit()
    db.refresh(model)
    return model


class FeeModelPatch(BaseModel):
    """A change to an existing fee model.

    Separate from FeeModelCreate, and partial, because the two are different
    acts. Creating asks for the bands; changing one usually means flipping a
    single switch, and a payload that had to restate every band would let a
    stale screen flatten the pricing of every future claim while the user
    thought they were ticking a box.

    Bands are deliberately not editable here. Renegotiating them is a new model,
    so that claims priced under the old one keep something to point at.
    """
    name: Optional[str] = None
    basis: Optional[str] = None
    vat_on_fee: Optional[bool] = None
    apply_mmap: Optional[bool] = None
    notes: Optional[str] = None
    active: Optional[bool] = None


@router.patch("/fee-models/{model_id}", response_model=schemas.FeeModelOut)
def update_fee_model(
    model_id: int, body: FeeModelPatch,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    _grant=Depends(require_step_up("scheme.edit")),
):
    """Change a fee model.

    There was no way to change one at all: POST creates and refuses a duplicate
    code, so `apply_mmap` — the switch that caps a scheme's charge at the
    published reference price — could only ever be set when the model was first
    created. The cap has been in pricing.py the whole time, reading a field that
    nothing populated and a flag nobody could turn on.

    Behind the same authority as a scheme's terms, because it is the same kind of
    change: it reprices every claim made afterwards, and nothing on a receipt
    says which model produced the figure.
    """
    model = db.get(FeeModel, model_id)
    if not model:
        raise HTTPException(status_code=404, detail="That fee model no longer exists.")

    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    if not changes:
        raise HTTPException(status_code=400, detail="Nothing was sent to change.")

    before = {field: getattr(model, field) for field in changes}
    for field, value in changes.items():
        setattr(model, field, value)
    db.commit()
    db.refresh(model)
    log.info("fee_model.changed model=%s by=%s from=%s to=%s",
             model.code, user.username, before, changes)
    return model


@router.get("/fee-models/{model_id}/quote")
def quote_fee(model_id: int, base: float, db: Session = Depends(get_db)):
    """What this model charges on a given base price, used to sanity-check bands."""
    model = db.get(FeeModel, model_id)
    if not model:
        raise HTTPException(status_code=404, detail="Fee model not found")
    fee = pricing.professional_fee(model, base)
    return {"base": base, "fee": fee, "total": round(base + fee, 2),
            "model": model.code, "basis": model.basis}


# ---------- pricing ----------
# Pricing a basket for a scheme used to live here. /api/quick-price answers the
# same question and is the one the counter uses — it was written for the
# question a patient actually asks, which is what this cost them, and this was
# the same sum reached from the claim engine's side. Two routes returning one
# figure is how they come to disagree.

@router.get("/formularies", response_model=list[schemas.FormularyOut])
def list_formularies(db: Session = Depends(get_db)):
    return db.query(Formulary).order_by(Formulary.name).all()


@router.post("/formularies", response_model=schemas.FormularyOut)
def create_formulary(body: schemas.FormularyCreate, db: Session = Depends(get_db)):
    if db.query(Formulary).filter(Formulary.code == body.code.upper()).first():
        raise HTTPException(status_code=400, detail=f"Formulary {body.code} already exists")
    if body.default_rule not in ("covered", "excluded"):
        raise HTTPException(status_code=400,
                            detail="default_rule must be 'covered' (open) or 'excluded' (closed)")
    formulary = Formulary(**{**body.model_dump(), "code": body.code.upper()})
    db.add(formulary)
    db.commit()
    db.refresh(formulary)
    return formulary


@router.get("/formularies/{formulary_id}/entries", response_model=list[schemas.FormularyEntryOut])
def list_entries(formulary_id: int, status_filter: str = "", limit: int = 500,
                 db: Session = Depends(get_db)):
    query = db.query(FormularyEntry).filter(FormularyEntry.formulary_id == formulary_id)
    if status_filter:
        query = query.filter(FormularyEntry.status == status_filter)
    return query.limit(limit).all()


@router.post("/formularies/{formulary_id}/entries", response_model=schemas.FormularyEntryOut)
def upsert_entry(formulary_id: int, body: schemas.FormularyEntryIn,
                 db: Session = Depends(get_db)):
    if not db.get(Formulary, formulary_id):
        raise HTTPException(status_code=404, detail="Formulary not found")
    if not db.get(Product, body.product_id):
        raise HTTPException(status_code=404, detail="Product not found")
    if body.status not in ("covered", "reference", "authorisation", "excluded"):
        raise HTTPException(
            status_code=400,
            detail="status must be covered, reference, authorisation or excluded",
        )
    entry = (
        db.query(FormularyEntry)
        .filter(FormularyEntry.formulary_id == formulary_id,
                FormularyEntry.product_id == body.product_id)
        .first()
    )
    if entry:
        for key, value in body.model_dump().items():
            setattr(entry, key, value)
    else:
        entry = FormularyEntry(formulary_id=formulary_id, **body.model_dump())
        db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


@router.post("/coverage", response_model=schemas.CoverageReport)
def coverage(body: schemas.PriceRequest, db: Session = Depends(get_db)):
    """Check a basket against the scheme's formulary before dispensing it."""
    scheme = db.get(MedicalAid, body.medical_aid_id) if body.medical_aid_id else None
    if body.medical_aid_id and not scheme:
        raise HTTPException(status_code=404, detail="Medical aid not found")
    if not body.items:
        raise HTTPException(
            status_code=400,
            detail="No lines were sent, so there is nothing to check against "
                   "the scheme.")

    # Every product in one query, not one query a line.
    #
    # This runs on every basket change while somebody is dispensing, so a query
    # per line is a round trip per line on the busiest screen in the product:
    # a ten-item script cost thirteen of them, which is about a second of
    # nothing happening on the hosted database, repeated on every keystroke
    # that changes the basket.
    wanted = [i.product_id for i in body.items]
    found = {p.id: p for p in
             db.query(Product).filter(Product.id.in_(wanted)).all()}
    missing = [i for i in wanted if i not in found]
    if missing:
        raise HTTPException(status_code=404,
                            detail=f"Product {missing[0]} not found")
    lines = [(found[i.product_id], i.quantity) for i in body.items]
    return formulary_service.check_basket(db, scheme, lines)


# ---------- the member's print, matched before the medicine goes ----------

@router.post("/biometric/verify")
def verify_print(biometric: schemas.BiometricCapture = Body(...),
                 medical_aid_id: int = Body(...),
                 member_number: str = Body(default=""),
                 dependent_code: str = Body(default=""),
                 patient_id: int | None = Body(default=None),
                 currency: str = Body(default=""),
                 # WHOSE FINGER IS ON THE READER, when it is not the patient's.
                 #
                 # Asked for from the counter: "any member on a medical aid
                 # should be able to take medicine for the other member...
                 # when John is sick, Peter should be able to go to the
                 # pharmacy, use John's medical aid card, and, using
                 # fingerprint, should be able to use his own fingerprint to
                 # bring John medicine."
                 #
                 # Their vault is keyed on the membership number AND the
                 # dependant code, so matching Peter's print means asking
                 # about Peter's suffix. The CARD is still John's, the claim
                 # is still John's, and the fund is still the card's - only
                 # the beneficiary whose print is matched changes.
                 #
                 # Their v1.4 does not describe this. Its section 6.3 has
                 # three claim modes and none of them is "somebody else
                 # collected"; the only person it lets collect for another is
                 # a legal guardian of a child under six, in 4.1. It also
                 # nowhere says the suffix on a VERIFY must be the suffix on
                 # the claim - and their running platform has beaten their
                 # document four times. So this asks them, and whatever they
                 # answer is reported in their own words rather than guessed
                 # at here. See `qa/who-else-is-on-this-card.py`.
                 #
                 # Blank means the patient presented their own print, which
                 # is every script that worked before this existed.
                 presenting_code: str = Body(default=""),
                 db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    """Ask the funder whether this print is this member's, while they are here.

    THE WHOLE POINT IS THE TIMING. A print carried on a claim is read after
    the patient has gone: the wrong card, the wrong finger or the wrong person
    comes back as a rejection weeks later, with the medicine off the shelf and
    the money to chase. Their section 4 asks for a verify "for every claim
    event", and a verify answers in seconds, at the counter, where every one
    of those is still fixable.

    IT NEVER BLOCKS AND IT NEVER THROWS. Three answers, always 200: the print
    matched, the funder says it is not this member's, or nobody could be asked.
    The last one is not a refusal - a switch that is down is not evidence
    about a patient - and the dispensing carries on exactly as it does today,
    with the print on the claim. A 401 from here would have signed the
    pharmacist out mid-dispensing, which is what `BIOMETRIC_FAILED` maps to on
    the gateway's own API; this is the counter, and the counter gets a
    sentence instead.

    NOTHING IS STORED. The template is in the request body, goes to the
    funder, and is redacted out of the audit row by `gateway.redact`.
    """
    import time as _time
    from ..models import Patient
    from ..services import branches, claim_switch, gateway

    scheme = db.get(MedicalAid, medical_aid_id) if medical_aid_id else None
    if not scheme:
        raise HTTPException(status_code=404, detail="Medical aid not found")
    if not (biometric.template or "").strip():
        raise HTTPException(
            status_code=400,
            detail="There is no print to match. Take one on the reader first.")

    # The card in the hand beats the card on the record: the numbers typed in
    # Finish are what this claim will carry, and the one on file may be last
    # year's. Same reasoning as `claim-estimate`, and nothing is saved here
    # either.
    held = db.get(Patient, patient_id) if patient_id else None
    member = str(member_number or (held.medical_aid_number if held else "") or "").strip()
    suffix = str(dependent_code or (held.dependent_code if held else "") or "").strip()
    # A DEPENDANT CODE GLUED TO THE END OF THE NUMBER IS TAKEN OFF HERE.
    #
    # Their vault is keyed on the membership number AND the dependant code, so
    # a print filed under "2015582351-00" is filed against nobody - and the
    # verification that follows then fails with no score, which reads at a
    # counter as a patient whose finger does not match their own card. A
    # quarter of this pharmacy's patients are held that way. See
    # `nexus_member.split_membership`.
    _bare, _glued = nexus_member.split_membership(member)
    if _glued and _bare != member:
        member = _bare
        if not suffix or suffix == "00":
            suffix = _glued
    if not member:
        raise HTTPException(
            status_code=400,
            detail="No membership number was given, so there is nobody to "
                   "match the print against.")
    # FROM THE RECORD, so the fund the funder already named comes with it.
    # Hand-built, this carried no `funder_fund_code` and the print went up
    # against whatever the aid row links - see `claim_switch.a_member`.
    asking = claim_switch.a_member(
        held,
        medical_aid_id=scheme.id, medical_aid=scheme,
        medical_aid_number=member, dependent_code=suffix or "00",
        national_id=((held.id_number or "") if held else ""))

    unreachable = {"matched": False, "state": "unavailable",
                   "match_score": None, "said": "", "where": ""}

    # NUMBERED AND TIMED BEFORE THE ROUTING, so that a refusal which never
    # reaches a wire can still be recorded under a transaction number.
    started = _time.monotonic()
    txn = gateway.new_transaction_id()

    # THE FUND THEY NAMED, ASKED FOR BEFORE THE PRINT GOES, NOT AFTER.
    #
    # `route_in` reads `patient.funder_fund_code` and asks nobody, which is
    # right - but nothing filled that column until a patient had been chosen
    # at the dispensing counter. A patient added at the front desk arrived
    # here with it empty, so the print went under the scheme's guessed fund.
    # Of prints sent that way on 19 November 2026, NOT ONE of eighteen
    # matched, and their refusal reads "Biometric VERIFY Failed" with three
    # null scores - which this product reported as a finding about the
    # patient. The pharmacist was told the funder had rejected a fingerprint
    # that was never wrong. An enrolment under the wrong fund is the same
    # mistake made durable, so both paths ask.
    #
    # One call, once per patient, and only where nobody has asked yet. See
    # `member_standing.the_fund_before_we_need_it`.
    if asking is not None:
        member_standing.the_fund_before_we_need_it(
            db, asking, claim_switch.provider_at(db))

    chosen = claim_switch.route_in(db, asking,
                                   currency or (scheme.currency_code or ""))
    if not chosen.usable:
        # THE ONE FAILURE A DISPENSER ACTUALLY MEETS WAS THE ONE NOTHING KEPT.
        #
        # This returned silently. The counter said "not checked with them" and
        # the switch log had no row at all - so the most likely outcome of a
        # fingerprint, that the scheme carries no fund code or is held in
        # another currency or is pointed at the simulator, left no trace in
        # the one place anybody would go looking. A call refused before it was
        # made is still a call that was asked for, and `said` names the exact
        # field to fix. HTTP 0 is honest about there having been no HTTP.
        gateway.record(db, transaction_id=txn, kind="biometric",
                       funder_id=getattr(chosen.funder, "funder_id", "") or "",
                       switch_id=(getattr(chosen.funder, "switch_id", "") or ""),
                       status="NOT_SENT", error_code="NOT_ROUTED",
                       http_status=0,
                       request={"scheme": scheme.name,
                                "policy_number": member,
                                "dependent_code": suffix or "00"},
                       response={"said": chosen.said}, started=started)
        return {**unreachable, "said": chosen.said, "where": "routing"}

    funder = chosen.funder
    # THE PRINT IS MATCHED AGAINST WHOEVER PUT THEIR FINGER DOWN.
    #
    # `asking` keeps the PATIENT's suffix and is what routed this call and
    # what settled the fund, because the fund belongs to the card and not to
    # the person holding it. Only the beneficiary the vault is asked about
    # moves. A national id is dropped with it: it is the patient's, and
    # sending one person's suffix beside another person's id would be asking
    # their vault a question about nobody.
    presenting = str(presenting_code or "").strip()
    standing_in = bool(presenting and presenting != (suffix or "00"))
    payload = {
        "provider": claim_switch.provider_at(
            db, branch_id=branches.branch_of(db, user.id)),
        "member": {"policy_number": member,
                   "national_id": ("" if standing_in else asking.national_id),
                   "dependent_code": (presenting if standing_in
                                      else (suffix or "00"))},
        "biometric": biometric.model_dump(),
    }
    try:
        said = gateway.adapter_for(funder).verify_biometric(payload, funder)
    except gateway.GatewayError as exc:
        # ONE CODE MEANS "NOT THIS MEMBER", AND IT IS NOT "THEY ANSWERED".
        #
        # `answered` separates a funder from a network, which is the first
        # distinction but not the one a dispenser acts on. NH263 answered the
        # very first verify RX5000 ever sent them with "Invalid fingerprint
        # minutiae format (ISO_19794_2 expected)" - a refusal of the REQUEST,
        # answered in full, and nothing whatever about the person at the
        # counter. Reported as "not matched" it would have told a pharmacist
        # the card was not this patient's, which is a serious thing to say
        # about somebody on our own bad data.
        #
        # So only `BIOMETRIC_FAILED` - which is raised in one place, where the
        # vault itself declined the match - is evidence about the patient.
        # Everything else is "nobody could be asked", whoever's fault it was.
        theirs = exc.body if isinstance(exc.body, dict) else {}
        said = exc.detail
        # WHEN THEY REFUSE AND WILL NOT SAY WHY, ASK THE ONE QUESTION THAT
        # USUALLY ANSWERS IT.
        #
        # Their vault's whole reply to the three verifies this pharmacy has
        # sent was "Biometric VERIFY Failed" with every score null - see
        # `nexus_biometric.GENERIC`. The most likely cause is a beneficiary
        # with no print enrolled with them, and that is not a guess: their own
        # member lookup carries `bioEnrolmentStatus`, which this already reads
        # for every patient chosen at the counter. So on a refusal that says
        # nothing, it is asked once, and the sentence stops being a list of
        # possibilities and becomes a fact.
        #
        # Only on this path. It is one extra call, on a failure, while the
        # person is still standing there - which is the one moment it is worth
        # anything.
        if theirs.get("generic"):
            try:
                answer = gateway.adapter_for(funder).eligibility(
                    {"member": {"policy_number": member,
                                "national_id": asking.national_id,
                                "dependent_code": suffix or "00"},
                     "provider": payload["provider"]},
                    funder)
                standing = (answer or {}).get("member_standing") or {}
                enrolment = standing.get("biometric") or {}
            except Exception:
                enrolment = {}
            state = str(enrolment.get("state") or "")
            if state == "NOT_ENROLLED":
                said = (f"{scheme.name} have no fingerprint on record for this "
                        "member, so there was nothing for them to compare this "
                        "print with. That is what their refusal means here. "
                        "The claim goes on their own bypass; enrolment is "
                        "theirs to do, not this pharmacy's.")
            elif state == "NO_READABLE_PRINTS":
                said = (f"{scheme.name} record that this member has no readable "
                        "fingerprints, so a print will never match and should "
                        "not be asked for. The claim goes on their bypass.")
            elif state == "ENROLLED":
                said = (f"{scheme.name} hold a fingerprint for this member and "
                        "refused this one without giving a score or a reason. "
                        "Try the other index finger, and wipe the sensor. The "
                        "claim can still go on their bypass.")
            theirs = {**theirs, "enrolment": state or "UNKNOWN"}
        out = {**unreachable, "said": said,
               "state": ("not_matched" if exc.code == "BIOMETRIC_FAILED"
                         else "unavailable"),
               # WHOSE SIDE THE FAULT IS ON, which a dispenser cannot guess
               # and this function already knows. `answered` means the funder
               # replied and refused something - usually our own request, like
               # the minutiae-format complaint above, which is ours to fix.
               # Anything else never reached them.
               "where": ("vault" if exc.code == "BIOMETRIC_FAILED"
                         else "funder" if exc.answered else "network")}
        gateway.record(db, transaction_id=txn, kind="biometric",
                       funder_id=funder.funder_id,
                       switch_id=(funder.switch_id or ""),
                       status="REJECTED" if exc.answered else "FAILED",
                       http_status=exc.http_status, error_code=exc.code,
                       # THEIR ANSWER, NOT OUR PARAPHRASE OF IT. The log used
                       # to keep one sentence, which made every refusal from
                       # their vault look identical and left nothing to debug
                       # a fortnight later. `theirs` carries their status,
                       # their reference, their three scores and their message
                       # word for word; `said` is what the counter was told.
                       request=payload,
                       response={"error": exc.detail, "said": said, **theirs},
                       started=started)
        return out

    out = {**said, "state": "matched" if said.get("matched") else "not_matched",
           "where": "vault",
           # SAID BACK, so the counter is never left guessing whose print the
           # funder just accepted. A match on somebody standing in is a
           # different fact from a match on the patient, and the screen must
           # be able to say which one it has.
           "presented_by": presenting if standing_in else ""}
    if standing_in and said.get("matched"):
        out["said"] = (f"{scheme.name} matched the print of {presenting} on "
                       f"this membership, who is collecting for {suffix or '00'}.")
    # THE ONE PLACE A VERIFICATION IS WRITTEN DOWN. Their 6.3 lets a claim
    # travel with no biometric object where it can be linked to a verification
    # from the last 12/24/36 hours, and without this row there is nothing to
    # link to - so every dispensing re-verifies a member who was verified ten
    # minutes ago at the same counter. The print itself is not kept; see
    # models.BiometricVerification.
    if said.get("matched"):
        from ..services import biometric_mode
        # RECORDED AGAINST WHOEVER WAS ACTUALLY MATCHED. This row is what a
        # linking claim resolves against and what a dispute is read from, so
        # filing a sibling's verification under the patient's suffix would
        # put on record that a person was verified who never touched the
        # reader. The patient then has no verification of their own, which is
        # the truth and is what the claim has to live with.
        biometric_mode.remember(
            db, member_number=member,
            suffix=(presenting if standing_in else (suffix or "00")),
            funder_id=funder.funder_id, fund_code=(funder.switch_fund_code or ""),
            patient_id=held.id if held else None, transaction_id=txn,
            match_score=said.get("match_score"),
            finger=biometric.finger or "", commit=False)
    gateway.record(db, transaction_id=txn, kind="biometric",
                   funder_id=funder.funder_id, switch_id=(funder.switch_id or ""),
                   status="MATCHED" if said.get("matched") else "NOT_MATCHED",
                   http_status=200, request=payload,
                   response={k: v for k, v in out.items()}, started=started)
    return out


@router.post("/who-is-on-this-card")
def who_is_on_this_card(medical_aid_id: int = Body(...),
                        member_number: str = Body(default=""),
                        dependent_code: str = Body(default=""),
                        patient_id: int | None = Body(default=None),
                        db: Session = Depends(get_db),
                        user: User = Depends(get_current_user)):
    """Who the funder says a given dependant code on this card is.

    FOR THE COUNTER CHOOSING WHO IS COLLECTING. A sibling's print is matched
    under the sibling's suffix, and a suffix typed into a box is a number
    with nobody attached to it: "a wrong suffix answers as someone else" is
    not a theory here, it is how two patients were confused. So the code is
    put to the funder first and their answer - a NAME, and whether they hold
    that person's fingerprint - comes back before any finger touches a
    reader.

    IT IS A READ AND NOTHING ELSE. One lookup, the same one the dispensary
    makes before every script, against the patient's own card. Nothing is
    stored and nothing is claimed.

    THEIR ROSTER IS RETURNED WHERE THEY GIVE ONE, AND OFTEN THEY DO NOT.
    Asked on production for membership 118705931, NH263 answered suffix by
    suffix with one person each - 01 CUTHBERT, 02 SHINGAIRAI - and nothing
    at all for 00. So the screen cannot list a family and then let somebody
    pick from it; it has to ask about a code and say who that turned out to
    be. Where a funder does name the policy, `policy` carries it and the
    screen can offer those instead of a typed code.
    """
    from ..models import Patient
    from ..services import claim_switch, member_standing

    scheme = db.get(MedicalAid, medical_aid_id) if medical_aid_id else None
    if not scheme:
        raise HTTPException(status_code=404, detail="Medical aid not found")

    held = db.get(Patient, patient_id) if patient_id else None
    member = str(member_number
                 or (held.medical_aid_number if held else "") or "").strip()
    # The same splitting as the verify: a quarter of this pharmacy's patients
    # are held with the dependant code glued onto the number, and a vault
    # keyed on both finds nobody under the glued form. See
    # `nexus_member.split_membership`.
    _bare, _glued = nexus_member.split_membership(member)
    suffix = str(dependent_code or "").strip()
    if _glued and _bare != member:
        member = _bare
        if not suffix:
            suffix = _glued
    if not member or not suffix:
        raise HTTPException(
            status_code=400,
            detail="A membership number and a dependant code are both needed "
                   "to ask who somebody is.")

    asking = claim_switch.a_member(
        held,
        medical_aid_id=scheme.id, medical_aid=scheme,
        medical_aid_number=member, dependent_code=suffix,
        # NOT THE PATIENT'S. This is a question about somebody else, and a
        # national id belonging to the person who is ill would make it a
        # question about nobody.
        national_id="", id_number="",
        first_name="", last_name="",
        funder_fund_code=getattr(held, "funder_fund_code", "") or "")

    answer = member_standing.look_up(
        db, asking, claim_switch.provider_at(db), fresh=True)

    their = answer.get("member") or {}
    # OUR KEY NAMES, NOT THEIRS. `nexus_member._person` normalises their
    # `firstName`/`surname` into `first_name`/`last_name` before this ever
    # sees them, so reading their spelling returned "" on every call - this
    # route's entire purpose, blank, on a route that has never had a caller.
    name = " ".join(str(their.get(k) or "").strip()
                    for k in ("first_name", "last_name")).strip()
    mode = answer.get("biometric_mode") or {}
    return {
        "suffix": suffix,
        "name": name,
        "standing": answer.get("standing") or "",
        "state": answer.get("state") or "",
        "said": answer.get("said") or "",
        # Y / N / A in their 1.4 - enrolled, not enrolled, no readable
        # prints. The last one matters here: their 6.3 mode 3 lets a claim
        # travel with no biometric object at all for such a beneficiary, so
        # somebody standing in for them is solving a problem they do not
        # have.
        "enrolment": mode.get("enrolment") or "UNKNOWN",
        "policy": answer.get("policy") or [],
    }


@router.post("/which-dependant-code")
def which_dependant_code(medical_aid_id: int = Body(...),
                         member_number: str = Body(default=""),
                         dependent_code: str = Body(default=""),
                         first_name: str = Body(default=""),
                         last_name: str = Body(default=""),
                         db: Session = Depends(get_db),
                         user: User = Depends(get_current_user)):
    """Work the dependant code out instead of asking somebody to guess it.

    WHAT THIS REPLACES, IN THE USER'S OWN WORDS: "my users are still
    struggling with swapping funders to see which one scores". They were
    picking a scheme row, typing a dependant code, being told nobody was
    found, and then trying other rows and other codes by hand. Every attempt
    is a funder round trip with a person waiting at a counter.

    IT NEEDS NO PATIENT. That is the point. The only lookup wired to a screen
    needed a saved patient row, so all the help arrived after the form was
    submitted - save, read a red mark, go back, edit, save again. This is
    asked while the form is still open, from what has been typed into it.

    AND IT NEEDS NO FUNDER CHOSEN. Every fund a society runs shares one
    administrator code, and the administrator is who answers a lookup, so for
    9 of the 11 routed schemes the choice between sibling rows cannot change
    the answer. `member_identify` reads the administrator off the scheme's own
    fund, then off a sibling scheme's, then off the shipped register by name -
    and the fund, which is the part that genuinely matters, is asked of NH263
    rather than guessed.

    THE NAME ALREADY TYPED IS WHAT MAKES IT AUTOMATIC. A form is filled top
    down, so by the time anybody reaches the medical aid the patient's name is
    sitting above it. Given one, this finishes by itself the moment the funder
    names that person. Given none, it reports who each code turned out to be
    and the counter picks - which is still better than a number with nobody
    attached to it.

    NOTHING IS WRITTEN. No patient, no scheme, no fund. A form that is
    abandoned leaves nothing behind.
    """
    from ..services import member_identify

    try:
        return member_identify.who_is_on_this_card(
            db, scheme_id=medical_aid_id, member_number=member_number,
            dependent_code=dependent_code, first_name=first_name,
            last_name=last_name)
    except member_identify.CannotIdentify as cannot:
        # 400 AND THEIR SENTENCE, NOT A STACK TRACE. Every one of these is
        # something the person at the counter can act on: a number not typed
        # in yet, a scheme nobody has routed, credentials not in place.
        raise HTTPException(status_code=400, detail=str(cannot)) from cannot


@router.post("/biometric/enrol")
def enrol_prints(prints: list[schemas.BiometricCapture] = Body(...),
                 medical_aid_id: int = Body(...),
                 member_number: str = Body(default=""),
                 dependent_code: str = Body(default=""),
                 patient_id: int | None = Body(default=None),
                 currency: str = Body(default=""),
                 db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    """Put this beneficiary's fingerprints in the funder's vault, once.

    THE HALF OF THEIR SECTION 4 THAT HAD NO BUTTON. "ENROL once per
    beneficiary, then for every claim event call VERIFY" - and only the verify
    existed, which is why every verification this pharmacy sent came back
    refused with no score against it: NH263's vault had nothing of that person
    to compare with. A member nobody enrols is a member whose every claim goes
    out on a bypass, and their 6.3.2 says a bypass "must not be allowed by
    default and should only be enabled for specific providers". First Mutual
    Health refused 948 patients' claims over precisely that.

    IT IS THE PHARMACY'S CALL TO MAKE. Their section 4 addresses the enrolment
    to the provider, sent with the provider's own ahfozNumber, and the reader
    is on this counter. Telling a dispensary to wait for the funder to enrol
    somebody sends them to wait for something nobody is going to do.

    LIKE THE VERIFY, IT NEVER THROWS AND NEVER BLOCKS. Three answers, always
    200: the funder filed the prints, the funder would not, or nobody could be
    asked. A dispensing is not waiting on this - the medicine goes either way -
    and a 401 from here would have signed the pharmacist out mid-dispensing.

    NOTHING IS STORED AT THIS END. Six to ten templates arrive in the request
    body, go to the funder, and are redacted out of the switch log by
    `gateway.redact`. There is no column for a template on `Patient` and there
    is not going to be: the vault is theirs, and what this pharmacy keeps is
    the fact that it asked, under a transaction number.
    """
    import time as _time
    from ..models import Patient
    from ..services import branches, claim_switch, gateway

    scheme = db.get(MedicalAid, medical_aid_id) if medical_aid_id else None
    if not scheme:
        raise HTTPException(status_code=404, detail="Medical aid not found")

    taken = [p for p in (prints or []) if (p.template or "").strip()]
    if not taken:
        raise HTTPException(
            status_code=400,
            detail="There are no prints to enrol. Take them on the reader "
                   "first.")

    held = db.get(Patient, patient_id) if patient_id else None
    member = str(member_number or (held.medical_aid_number if held else "") or "").strip()
    suffix = str(dependent_code or (held.dependent_code if held else "") or "").strip()
    # A DEPENDANT CODE GLUED TO THE END OF THE NUMBER IS TAKEN OFF HERE.
    #
    # Their vault is keyed on the membership number AND the dependant code, so
    # a print filed under "2015582351-00" is filed against nobody - and the
    # verification that follows then fails with no score, which reads at a
    # counter as a patient whose finger does not match their own card. A
    # quarter of this pharmacy's patients are held that way. See
    # `nexus_member.split_membership`.
    _bare, _glued = nexus_member.split_membership(member)
    if _glued and _bare != member:
        member = _bare
        if not suffix or suffix == "00":
            suffix = _glued
    if not member:
        raise HTTPException(
            status_code=400,
            detail="No membership number was given, so there is nobody for "
                   "the funder to file these prints against.")
    # FROM THE RECORD. An enrolment filed under the wrong fund is the
    # verify fault made durable - the print is then held somewhere the
    # claim will never ask.
    asking = claim_switch.a_member(
        held,
        medical_aid_id=scheme.id, medical_aid=scheme,
        medical_aid_number=member, dependent_code=suffix or "00",
        national_id=((held.id_number or "") if held else ""))

    nowhere = {"enrolled": False, "state": "unavailable", "records": 0,
               "said": "", "where": ""}

    started = _time.monotonic()
    txn = gateway.new_transaction_id()

    # THE FUND THEY NAMED, ASKED FOR BEFORE THE PRINT GOES, NOT AFTER.
    #
    # `route_in` reads `patient.funder_fund_code` and asks nobody, which is
    # right - but nothing filled that column until a patient had been chosen
    # at the dispensing counter. A patient added at the front desk arrived
    # here with it empty, so the print went under the scheme's guessed fund.
    # Of prints sent that way on 19 November 2026, NOT ONE of eighteen
    # matched, and their refusal reads "Biometric VERIFY Failed" with three
    # null scores - which this product reported as a finding about the
    # patient. The pharmacist was told the funder had rejected a fingerprint
    # that was never wrong. An enrolment under the wrong fund is the same
    # mistake made durable, so both paths ask.
    #
    # One call, once per patient, and only where nobody has asked yet. See
    # `member_standing.the_fund_before_we_need_it`.
    if asking is not None:
        member_standing.the_fund_before_we_need_it(
            db, asking, claim_switch.provider_at(db))

    chosen = claim_switch.route_in(db, asking,
                                   currency or (scheme.currency_code or ""))
    if not chosen.usable:
        # A CALL REFUSED BEFORE IT WAS MADE IS STILL A CALL SOMEBODY ASKED
        # FOR, and `said` names the exact field to fix. Same reasoning as the
        # verify above: this used to be the one failure a dispenser actually
        # meets and the one nothing kept.
        gateway.record(db, transaction_id=txn, kind="enrolment",
                       funder_id=getattr(chosen.funder, "funder_id", "") or "",
                       switch_id=(getattr(chosen.funder, "switch_id", "") or ""),
                       status="NOT_SENT", error_code="NOT_ROUTED",
                       http_status=0,
                       request={"scheme": scheme.name,
                                "policy_number": member,
                                "dependent_code": suffix or "00",
                                "records": len(taken)},
                       response={"said": chosen.said}, started=started)
        return {**nowhere, "said": chosen.said, "where": "routing"}

    funder = chosen.funder
    payload = {
        "provider": claim_switch.provider_at(
            db, branch_id=branches.branch_of(db, user.id)),
        "member": {"policy_number": member,
                   "national_id": asking.national_id,
                   "dependent_code": suffix or "00"},
        "prints": [p.model_dump() for p in taken],
    }
    try:
        said = gateway.adapter_for(funder).enrol_biometric(payload, funder)
    except gateway.GatewayError as exc:
        theirs = exc.body if isinstance(exc.body, dict) else {}
        gateway.record(db, transaction_id=txn, kind="enrolment",
                       funder_id=funder.funder_id,
                       switch_id=(funder.switch_id or ""),
                       status="REJECTED" if exc.answered else "FAILED",
                       http_status=exc.http_status, error_code=exc.code,
                       request=payload,
                       response={"error": exc.detail, **theirs},
                       started=started)
        return {**nowhere, "said": exc.detail, "records": len(taken),
                # WHOSE SIDE IT IS ON, which a dispenser cannot guess and this
                # function knows. "funder" is them refusing - usually our own
                # fund code, which is this pharmacy's routing to fix - and
                # "network" never reached them at all.
                "where": ("funder" if exc.answered else "network")}

    out = {**said, "state": "enrolled" if said.get("enrolled") else "refused",
           "where": "vault"}
    # WHAT THE PHARMACY KEEPS IS THAT IT ASKED, AND WHEN. The vault is theirs
    # and no template is stored here; the transaction number and the trail are
    # the record of the asking.
    #
    # AND THE ONE WORD OF THEIRS THAT THE NEXT SCREEN READS. `biometric_enrolment`
    # holds their own answer about this membership - NOT_ENROLLED, ENROLLED,
    # NO_READABLE_PRINTS - written from their member lookup and never guessed.
    # An enrolment they confirm is an answer of theirs to a call of ours, which
    # is the same kind of fact, so it is written the same way. Left stale it
    # would offer "Enrol this member" to somebody who was enrolled a minute ago
    # and send the patient through six more scans, because their lookup can
    # answer the same question differently minutes apart.
    if said.get("enrolled") and held is not None:
        held.biometric_enrolment = "ENROLLED"
    gateway.record(db, transaction_id=txn, kind="enrolment",
                   funder_id=funder.funder_id, switch_id=(funder.switch_id or ""),
                   status="ENROLLED" if said.get("enrolled") else "NOT_ENROLLED",
                   http_status=200, request=payload,
                   response={k: v for k, v in out.items()}, started=started)
    audit.note(
        db, user,
        f"Enrolled {len(taken)} fingerprint(s) with {scheme.name} for "
        f"membership {member}/{suffix or '00'}: "
        f"{'filed' if said.get('enrolled') else 'not filed'} ({txn})",
        path="/api/claiming/biometric/enrol")
    return out


# ---------- claim batches ----------
@router.get("/batches", response_model=list[schemas.ClaimBatchOut])
def list_batches(status: str = "", limit: int = 50, db: Session = Depends(get_db)):
    query = db.query(ClaimBatch)
    if status:
        query = query.filter(ClaimBatch.status == status)
    return query.order_by(desc(ClaimBatch.created_at)).limit(limit).all()


@router.post("/batches", response_model=schemas.ClaimBatchOut)
def create_batch(body: schemas.ClaimBatchCreate, db: Session = Depends(get_db),
                 _: User = Depends(get_current_user)):
    """Gather every unbatched claim for a pay office into one submission.

    Realtime schemes settle line by line and are deliberately left out — batching
    them would double-claim.
    """
    office = db.get(PayOffice, body.pay_office_id)
    if not office:
        raise HTTPException(status_code=404, detail="Pay office not found")

    scheme_ids = [s.id for s in office.schemes if not s.realtime]
    if not scheme_ids:
        raise HTTPException(
            status_code=400,
            detail=f"{office.name} has no schemes that claim by batch",
        )

    query = (
        db.query(Claim)
        .filter(Claim.batch_id.is_(None),
                Claim.medical_aid_id.in_(scheme_ids),
                Claim.status.in_(["submitted", "approved", "partial"]))
    )
    if body.date_from:
        query = query.filter(Claim.created_at >= datetime.combine(body.date_from, datetime.min.time()))
    if body.date_to:
        query = query.filter(Claim.created_at <= datetime.combine(body.date_to, datetime.max.time()))
    claims = query.order_by(Claim.created_at).all()
    if not claims:
        raise HTTPException(status_code=400, detail="No unbatched claims for this pay office")

    batch = ClaimBatch(
        batch_number=helpers.next_number(db, ClaimBatch, "BAT", "batch_number"),
        pay_office_id=office.id,
        period_from=claims[0].created_at,
        period_to=claims[-1].created_at,
        claim_count=len(claims),
        total_gross=round(sum(c.gross or c.amount_claimed for c in claims), 2),
        total_discount=round(sum(c.discount for c in claims), 2),
        total_levy=round(sum(c.levy for c in claims), 2),
        total_claimed=round(sum(c.amount_approved for c in claims), 2),
        notes=body.notes,
    )
    db.add(batch)
    db.flush()
    for claim in claims:
        claim.batch_id = batch.id
    db.commit()
    db.refresh(batch)
    return batch


@router.post("/batches/{batch_id}/submit", response_model=schemas.ClaimBatchOut)
def submit_batch(batch_id: int, db: Session = Depends(get_db),
                                _may=Depends(auth.requires("claims.submit"))):
    batch = db.get(ClaimBatch, batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Batch not found")
    if batch.status != "open":
        raise HTTPException(status_code=400, detail=f"Batch is already {batch.status}")
    batch.status = "submitted"
    batch.submitted_at = datetime.utcnow()
    db.commit()
    db.refresh(batch)
    return batch


@router.post("/batches/{batch_id}/settle", response_model=schemas.ClaimBatchOut)
def settle_batch(batch_id: int, body: schemas.BatchSettlement, db: Session = Depends(get_db)):
    """Record a remittance against a batch.

    Short payment is the normal case, so the shortfall is reported rather than
    silently absorbed — that difference is what gets queried with the scheme.
    """
    batch = db.get(ClaimBatch, batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Batch not found")
    if batch.status not in ("submitted", "settled"):
        raise HTTPException(status_code=400,
                            detail="Only a submitted batch can be settled")
    batch.total_settled = round(body.amount, 2)
    batch.reference = body.reference
    batch.settled_at = datetime.utcnow()
    batch.status = "settled"
    db.commit()
    db.refresh(batch)
    return batch


@router.get("/batches/{batch_id}")
def get_batch(batch_id: int, db: Session = Depends(get_db)):
    """One batch, and every claim inside it — with who each one is for.

    A batch that came back four hundred dollars short is a number nobody can
    act on. The question is always which claims were cut and by how much, and
    answering it needs the patient's name beside the figure: a claim number on
    its own is a reference to something the pharmacist then has to go and look
    up one at a time.

    This returned bare ClaimOut rows, number, amount, status, and no screen
    called it, so a short-paid batch could be seen and never opened.
    """
    batch = db.get(ClaimBatch, batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Batch not found")

    # Loaded, not walked. One query for the patients and one for the sales
    # rather than two per claim; a month's batch runs to hundreds of lines.
    claims = (db.query(Claim)
              .filter(Claim.batch_id == batch_id)
              .options(joinedload(Claim.patient), joinedload(Claim.sale))
              .order_by(Claim.id).all())

    settled = bool(batch.settled_at)
    lines = []
    for c in claims:
        # Per claim, the same arithmetic the batch does in total. Only once the
        # batch is settled: a claim that has not been paid yet is not short, it
        # is outstanding, and colouring it red teaches staff to ignore red.
        short = round(c.amount_claimed - c.settled_amount, 2) if settled else 0.0
        lines.append({
            "id": c.id,
            "claim_number": c.claim_number,
            "status": c.status,
            "patient": (f"{c.patient.first_name} {c.patient.last_name}".strip()
                        if c.patient else ""),
            "patient_id": c.patient_id,
            "sale_id": c.sale_id,
            "sale_number": c.sale.sale_number if c.sale else "",
            "gross": round(c.gross, 2),
            "levy": round(c.levy, 2),
            "amount_claimed": round(c.amount_claimed, 2),
            "amount_approved": round(c.amount_approved, 2),
            "settled_amount": round(c.settled_amount, 2),
            "shortfall": short if short > 0.005 else 0.0,
            "patient_liable": round(c.patient_liable, 2),
            "response_message": c.response_message or "",
            "created_at": c.created_at,
        })

    shortfall = round(batch.total_claimed - batch.total_settled, 2) if settled else 0.0
    short_lines = [l for l in lines if l["shortfall"] > 0.005]
    return {
        "batch": schemas.ClaimBatchOut.model_validate(batch),
        "settled": settled,
        "shortfall": shortfall,
        # The difference between what the batch is short overall and what the
        # named lines account for. It should be nought; when it is not, the
        # scheme has deducted something that is not attributable to any single
        # claim, a levy adjustment, an old recovery, and that is worth seeing
        # rather than absorbing into a rounding difference.
        "unattributed": round(shortfall - sum(l["shortfall"] for l in short_lines), 2),
        "short_count": len(short_lines),
        "rejected": len([l for l in lines if l["status"] == "rejected"]),
        # The batch keeps its own count. When it disagrees with the claims
        # actually attached, something detached them — a reversal, a migration
        # from another system, a partial import, and the totals on the batch
        # are then describing claims nobody can see. Reported rather than
        # papered over: a page that shows "5 claims" beside an empty table has
        # told the reader two things and left them to pick.
        "counted_on_batch": batch.claim_count or 0,
        "found": len(lines),
        "claims": lines,
    }


@router.post("/advice/pdf")
async def import_advice_pdf(file: UploadFile = File(...),
                            funder_id: str = Form(""),
                            # WHAT THIS ADVICE IS PAYING IN, FROM THE PERSON
                            # HOLDING IT. A CIMAS statement prints no currency
                            # anywhere on either page - not a symbol, not a
                            # code, not even on the payment line. `era` is
                            # right to refuse to settle a claim across a
                            # currency nobody has stated, but with no way to
                            # state one, every matched line on every CIMAS
                            # advice landed `wrong_money` and no claim was
                            # ever settled from a PDF import. Proved end to
                            # end on a real statement before this existed.
                            #
                            # Blank still means unstated and still refuses.
                            # This only gives the person holding the document
                            # and the bank deposit a way to say what they can
                            # see and the parser cannot.
                            currency_code: str = Form(""),
                            db: Session = Depends(get_db),
                            user: User = Depends(get_current_user)):
    """Import a remittance advice from the PDF the funder actually sent.

    The ideal is a feed. What arrives is a PDF on WhatsApp, and it arrives
    whether or not a feed exists — so a pharmacy that can only consume feeds
    keys four hundred lines by hand every month and makes four hundred chances
    to mistype a figure that money depends on.

    REFUSED WHERE IT DOES NOT ADD UP. Every one of these advices carries its
    own total. A parse that disagrees with the funder's own figure has dropped
    or doubled a row, and importing it would put a number in the ledger the
    pharmacy would have to defend later. Better to say so and be keyed by hand
    than to be quietly a hundred and ten dollars short.
    """
    data = await file.read()
    try:
        advice = advice_pdf.read_pdf(data)
    except Exception as exc:  # noqa: BLE001 - any malformed file lands here
        raise HTTPException(
            400, f"That file could not be read as a remittance advice: {exc}"
        ) from exc
    if not advice.lines:
        raise HTTPException(
            400, "No payment lines were found in that file. It may be a "
                 "scanned image rather than a text PDF, or a layout this "
                 "cannot read yet.")
    if not advice.adds_up:
        raise HTTPException(
            400, f"The lines read add up to {advice.parsed_total:.2f} but the "
                 f"advice says it is paying {advice.stated_total:.2f}. "
                 f"Something was dropped or doubled, so nothing has been "
                 f"imported.")
    try:
        saved = era.import_advice(
            db, funder_id=funder_id or advice.provider_number,
            remittance_number=advice.reference or file.filename or "advice",
            payment_reference=advice.payment_reference,
            payment_date=advice.payment_date,
            # WHAT MONEY IT IS PAYING IN, carried rather than assumed.
            #
            # This passed no currency at all, so `era.import_advice` took its
            # default of "USD" and every advice read out of a PDF asserted
            # dollars about a document nobody had read a currency out of. On
            # a ZiG advice that is not a label error: `era._which_money` was
            # then comparing USD to USD, finding agreement, and SETTLING the
            # claim - crediting a dollar figure for a ZiG payment and
            # reporting a shortfall as collected.
            #
            # Empty where the advice does not say, which `era` now treats as
            # a question rather than as agreement.
            currency_code=currency_code or advice.currency,
            lines=advice.lines, source="upload",
            notes=f"Read from {file.filename}")
    except era.RemittanceError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"remittance_id": saved.id, "remittance_number": saved.remittance_number,
            "lines": len(advice.lines), "paid": advice.parsed_total,
            "matched": sum(1 for l in saved.lines if l.claim_id)}


@router.post("/advice/excel")
async def import_advice_excel(file: UploadFile = File(...),
                              funder_id: str = Form(""),
                              apply: bool = Form(False),
                              db: Session = Depends(get_db),
                              user: User = Depends(get_current_user)):
    """Import a reconciliation schedule from the spreadsheet a scheme sends.

    PREVIEWS BY DEFAULT, because the failure that matters with a spreadsheet
    is not a crash. A PDF advice has one layout per funder; a spreadsheet has
    whatever layout the person who built it chose. A column read as the wrong
    thing imports a file that looks perfectly sensible and is wrong in every
    row, and nobody finds out until a funder disputes a figure.

    So the first call reports which sheets were found, which column it took to
    mean what, the totals it read and the first few rows. Somebody looks at
    that and then sends `apply`.
    """
    data = await file.read()
    try:
        schedule = advice_excel.read(data)
    except Exception as exc:  # noqa: BLE001 - any malformed file lands here
        raise HTTPException(
            400, f"That file could not be read as a spreadsheet: {exc}") from exc
    if not schedule.lines:
        raise HTTPException(
            400, "No payment lines were found. "
                 + " ".join(s.why_skipped for s in schedule.sheets
                            if s.why_skipped))
    if not apply:
        return {"applied": False, **schedule.as_dict()}

    saved = []
    for sheet in schedule.sheets:
        if not sheet.readable:
            continue
        try:
            advice = era.import_advice(
                db, funder_id=funder_id,
                remittance_number=f"{file.filename}:{sheet.name}",
                # A schedule usually carries no payment run date — it says what
                # a scheme owes rather than announcing a payment. Dated on
                # arrival so it is not undated for ever; the screens tolerate
                # a missing one, but the day it was received is a real fact
                # and a better one than nothing.
                payment_date=date.today(),
                # NOT `or "USD"`. A sheet that names no currency and is not
                # itself named for one has not told us, and saying dollars on
                # its behalf is how a ZiG schedule settles dollar claims.
                currency_code=sheet.currency,
                lines=sheet.lines, source="upload",
                notes=f"Read from {file.filename}, sheet {sheet.name}")
        except era.RemittanceError as exc:
            raise HTTPException(400, str(exc)) from exc
        saved.append({"sheet": sheet.name, "remittance_id": advice.id,
                      "lines": len(sheet.lines),
                      "matched": sum(1 for l in advice.lines if l.claim_id)})
    return {"applied": True, "imported": saved,
            "lines": sum(s["lines"] for s in saved),
            "matched": sum(s["matched"] for s in saved)}


@router.get("/assessment")
def assessment(days: int = 270, scheme_id: int | None = None,
               currency: str = "",
               db: Session = Depends(get_db)):
    """What the funders paid against what was asked, and why they differ.

    Two questions. "Did they pay this script correctly" is answerable from one
    line. "Are they paying us correctly" is not answerable from one line at
    all, and it is the one worth money: seven hundred lines short by a few
    cents each is not seven hundred problems, it is one tariff disagreement
    and one telephone call.
    """
    return claim_assessment.assessment(db, days=days, scheme_id=scheme_id,
                                       currency=currency)


@router.get("/query-list")
def query_list(days: int = 270, scheme_id: int | None = None,
               currency: str = "", per_scheme: int = 50,
               db: Session = Depends(get_db)):
    """The scripts a scheme has not paid for, which is what gets sent back.

    Carries when each was last asked about, because a claim nobody has chased
    and one chased three times and still unpaid are different problems, and a
    list that cannot tell them apart sends the same hundred every month.
    """
    lines = claim_recon_sheet.unpaid(db, days=days, scheme_id=scheme_id)
    by_scheme: dict[int, dict] = {}
    for r in lines:
        at = by_scheme.setdefault(r["scheme_id"], {
            "scheme_id": r["scheme_id"], "scheme": r["scheme"],
            "currency": r["currency"], "scripts": 0, "outstanding": 0.0,
            "never_asked": 0, "lines": [],
        })
        at["scripts"] += 1
        at["outstanding"] = round(at["outstanding"] + r["outstanding"], 2)
        if not r["queried_at"]:
            at["never_asked"] += 1
        at["lines"].append(r)

    # ONE CURRENCY AT A TIME. A pharmacy here claims in USD and in ZWG, the
    # two are never summed, and a screen that shows both at once asks somebody
    # to do that sum in their head.
    groups = list(by_scheme.values())
    if currency:
        groups = [g for g in groups if g["currency"].upper() == currency.upper()]

    # AND ONLY THE FIRST PAGE OF EACH SCHEME'S SCRIPTS. This sent every unpaid
    # script for every scheme in one answer — a hundred and ten kilobytes on a
    # small tenant, and the whole backlog on a real one, for a screen that
    # opens showing none of them because the groups start closed. The count and
    # the total are what the closed group needs; the lines arrive when it is
    # opened.
    kept = max(1, min(per_scheme, 250))
    for g in groups:
        g["lines_total"] = len(g["lines"])
        g["lines"] = g["lines"][:kept]

    return {"currencies": claim_recovery.trading_currencies(
                {g["currency"] for g in by_scheme.values() if g["currency"]}),
            "currency": currency.upper(),
            "per_scheme": kept,
            "schemes": sorted(groups,
                              key=lambda s: -s["outstanding"])}


@router.post("/query-list/mark")
def mark_queried(claim_ids: list[int] = Body(..., embed=True),
                 reference: str = Body("", embed=True),
                 db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    """Record that these scripts have been put back to the scheme.

    Not a status change on the claim: a queried claim is still outstanding and
    still belongs on every list it was on. This only records that somebody
    asked, and when, so the next list can say which of these have been asked
    about three times already.
    """
    if not claim_ids:
        raise HTTPException(400, "No claims were named.")
    when = datetime.utcnow()
    claims = db.query(Claim).filter(Claim.id.in_(claim_ids)).all()
    for claim in claims:
        claim.queried_at = when
        if reference:
            claim.query_reference = reference[:40]
    # THROUGH `audit.note`, WHICH IS THE HELPER FOR THIS.
    #
    # This built an `AuditLog` with `entity_type`, `entity_id` and `detail`,
    # none of which are columns on that table, so marking a script as queried
    # raised a TypeError and answered 500 every single time. `action` is also
    # VARCHAR(10) and was being handed "claim.queried", thirteen characters,
    # which would have failed on Postgres even if the keywords had been right.
    audit.note(db, user,
               f"{len(claims)} script(s) queried"
               + (f" as {reference}" if reference else ""),
               path="/api/claiming/query-list/mark")
    db.commit()
    return {"queried": len(claims), "at": when.isoformat(),
            "reference": reference}


@router.get("/query-list/sheet")
def query_sheet(days: int = 270, scheme_id: int | None = None,
                db: Session = Depends(get_db)):
    """The unpaid scripts as the workbook this pharmacy already sends."""
    body = claim_recon_sheet.unpaid_workbook(db, days=days, scheme_id=scheme_id)
    return Response(
        content=body,
        media_type="application/vnd.openxmlformats-officedocument."
                   "spreadsheetml.sheet",
        headers=export_name.disposition(export_name.export_filename(
            "Unpaid scripts", extension="xlsx",
            branch=export_name.where(db))),
    )


@router.post("/sweep")
def sweep(days: int = Body(365, embed=True),
          apply: bool = Body(False, embed=True),
          db: Session = Depends(get_db),
          user: User = Depends(get_current_user)):
    """Run the matching strategies over payments that are already sitting there.

    The strategies run on IMPORT, so a line that arrived before a strategy
    existed never gets a second look: adding one improves every future advice
    and nothing already on the books.

    PREVIEWS BY DEFAULT, and that is not a courtesy. Attaching a payment
    changes a claim's settled figure, takes it off the chase list and puts
    money on a patient's record. Doing that to three thousand rows on the
    strength of a rule nobody has read the output of is how a reconciliation
    becomes unrecoverable.
    """
    out = claim_matching.sweep(db, days=days, apply=apply)
    if apply:
        audit.note(db, user,
                   f"{out.get('matched', 0)} line(s) matched, "
                   f"worth {out['amount']:.2f}",
                   path="/api/claiming/sweep")
        db.commit()
    return out


@router.get("/matched")
def matched(limit: int = 100, days: int = 120, db: Session = Depends(get_db)):
    """Payments already against a claim, least certain first.

    The other half of automatic matching. Four strategies attach payments on
    import, one of them on a surname and a date, and a wrong one marks somebody
    else's claim settled and takes the money off the wrong balance.
    """
    return claim_matching.matched(db, limit=limit, days=days)


@router.post("/matched/{line_id}/detach")
def detach(line_id: int, why: str = Body("", embed=True),
           db: Session = Depends(get_db),
           user: User = Depends(get_current_user)):
    """Take a payment off the claim it was put against, and put the claim back.

    The claim's settled figure is RECOMPUTED from the lines still against it
    rather than adjusted, so undoing and redoing a match leaves no trace and
    cannot drift.
    """
    line = db.get(RemittanceLine, line_id)
    if line is None:
        raise HTTPException(404, "That payment line does not exist.")
    was = line.claim_id
    try:
        claim_matching.detach(db, line, why=why)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    audit.note(db, user,
               f"Payment {line.id} taken off claim {was}"
               + (f": {why}" if why else ""),
               path=f"/api/claiming/matched/{line.id}/detach")
    db.commit()
    return {"line_id": line.id, "status": line.status, "was_claim_id": was}


@router.get("/recon-sheet")
def recon_sheet(days: int = 270, scheme_id: int | None = None,
                db: Session = Depends(get_db)):
    """The reconciliation workbook, in the shape this pharmacy already sends.

    Two sheets — a per-currency summary and a line for every script — because
    that is the file CareXpress already circulates to schemes and to its own
    office, and a product that produces a better file in a different shape
    asks everybody in that conversation to learn a new one.
    """
    body = claim_recon_sheet.workbook(db, days=days, scheme_id=scheme_id)
    return Response(
        content=body,
        media_type="application/vnd.openxmlformats-officedocument."
                   "spreadsheetml.sheet",
        headers=export_name.disposition(export_name.export_filename(
            "Claims reconciliation", extension="xlsx",
            branch=export_name.where(db))),
    )


@router.get("/unmatched")
def unmatched(limit: int = 100, days: int = 365, page: int = 1,
              currency: str = "", db: Session = Depends(get_db)):
    """Money that has arrived and is against no claim.

    The most answerable queue in the product: the pharmacy has already been
    paid, it is in the bank, and what is missing is only the sentence saying
    which claim it settles. Until that sentence exists the claim still reads
    as unpaid, so it sits on the chase list and somebody telephones a funder
    that has already paid.
    """
    return claim_matching.queue(db, limit=limit, days=days,
                                page=page, currency=currency)


@router.get("/unmatched/{line_id}/candidates")
def candidates(line_id: int, db: Session = Depends(get_db)):
    """The few claims this payment could be settling, best evidence first."""
    line = db.get(RemittanceLine, line_id)
    if line is None:
        raise HTTPException(404, "That payment line does not exist.")
    found = claim_matching.candidates_for(db, line)
    return {"line_id": line.id,
            "candidates": [c.as_dict(db) for c in found]}


@router.post("/unmatched/{line_id}/attach")
def attach(line_id: int, claim_id: int = Body(..., embed=True),
           across_schemes: bool = Body(False, embed=True),
           db: Session = Depends(get_db),
           user: User = Depends(get_current_user)):
    """Say that this payment settles this claim.

    The only write the queue makes. The line's status follows the money rather
    than being chosen — paid in full is matched, paid short is short_paid,
    paid nothing is rejected — because a person deciding that on a tired
    afternoon gets it wrong, and the figure it feeds is the one the recovery
    screen reports.
    """
    line = db.get(RemittanceLine, line_id)
    if line is None:
        raise HTTPException(404, "That payment line does not exist.")
    claim = db.get(Claim, claim_id)
    if claim is None:
        raise HTTPException(404, "That claim does not exist.")
    try:
        claim_matching.attach(db, line, claim,
                              across_schemes=across_schemes)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return {"line_id": line.id, "claim_id": claim.id, "status": line.status,
            "variance": line.variance, "claim_status": claim.status}


@router.get("/check")
def check_before_sending(batch_id: int | None = None, limit: int = 300,
                         db: Session = Depends(get_db)):
    """What a funder would refuse, before the claim is sent rather than after.

    A rejected claim costs twice: the money does not arrive, and somebody
    spends an afternoon finding out why and resubmitting — by which time the
    scheme's window may have closed and the money is gone rather than late.

    Checks the claims waiting to go, or one batch if a batch is named. It
    reports and never refuses: every rule here can be wrong about a particular
    claim, and a checker that blocks is one people learn to route around.
    """
    q = db.query(Claim).filter(~Claim.status.in_(("reversed", "rejected")))
    if batch_id is not None:
        q = q.filter(Claim.batch_id == batch_id)
    else:
        # The ones still to go: unbatched, or batched and not yet sent.
        q = q.filter(Claim.submitted_at.is_(None))
    claims = q.order_by(Claim.created_at.desc()).limit(max(1, limit)).all()
    return claim_rules.check_many(db, claims)


@router.get("/recovery")
def recovery(days: int = 270, top: int = 10, branch_id: int | None = None,
             db: Session = Depends(get_db)):
    """How much is owed on claims, by whom, and what has not been matched.

    The figures already existed across six reports and the remittance lines;
    what did not exist was one answer to "how much am I owed and what do I
    chase first". A number nobody can reach is a number nobody acts on, and on
    this book it is the largest sum in the pharmacy that nobody is looking at.

    Split by currency and never summed across it: a pharmacy here bills in USD
    and in ZiG, and a total that adds them is wrong in both.
    """
    return claim_recovery.recovery(db, days=days, top=top,
                                   branch_id=branch_id)


@router.get("/unbatched")
def unbatched_summary(db: Session = Depends(get_db)):
    """What is waiting to be claimed, by pay office, the work list."""
    rows = (
        db.query(
            PayOffice.id, PayOffice.name, PayOffice.code,
            func.count(Claim.id), func.coalesce(func.sum(Claim.amount_approved), 0.0),
        )
        .join(MedicalAid, MedicalAid.pay_office_id == PayOffice.id)
        .join(Claim, Claim.medical_aid_id == MedicalAid.id)
        .filter(Claim.batch_id.is_(None), MedicalAid.realtime.is_(False))
        .group_by(PayOffice.id, PayOffice.name, PayOffice.code)
        .all()
    )
    # THE DEADLINE, ON THE SCREEN THAT DOES THE BATCHING.
    #
    # The claiming calendar knows when each funder's cut-off falls and says, in
    # so many words, that "anything not submitted by then waits a whole cycle".
    # It cannot batch anything. This screen batches and had no idea a deadline
    # existed, so the order of work was whatever order the funders happened to
    # come back in, and the one that got missed was the small funder at the
    # bottom whose cut-off was on Thursday.
    #
    # The join already exists: a scheme names its pay office. The soonest
    # cut-off among the schemes that pay through an office is that office's
    # deadline, because it is the first one that costs anybody a cycle.
    today = date.today()
    soonest: dict[int, date] = {}
    for office_id, cutoff_day in (
            db.query(MedicalAid.pay_office_id, MedicalAid.claim_cutoff_day)
              .filter(MedicalAid.pay_office_id.isnot(None),
                      MedicalAid.claim_cutoff_day > 0).all()):
        when = _next_on(cutoff_day or 0, today)
        if when and (office_id not in soonest or when < soonest[office_id]):
            soonest[office_id] = when

    return [
        {"pay_office_id": pid, "pay_office": name, "code": code,
         "claims": count, "value": round(value, 2),
         "next_cutoff": soonest.get(pid),
         "days_to_cutoff": ((soonest[pid] - today).days
                            if pid in soonest else None)}
        for pid, name, code, count, value in rows
    ]


def _next_on(day: int, today: date) -> date | None:
    """The next occurrence of a day-of-month, this month or next.

    Clamped to the length of the month, because a funder that settles on the
    31st still settles in February — on the 28th, or the 29th, and a diary that
    says "no such date" is a diary nobody trusts.
    """
    if not day:
        return None
    import calendar

    def clamp(year: int, month: int) -> date:
        return date(year, month, min(day, calendar.monthrange(year, month)[1]))

    this_month = clamp(today.year, today.month)
    if this_month >= today:
        return this_month
    year, month = (today.year + 1, 1) if today.month == 12 else (today.year, today.month + 1)
    return clamp(year, month)


@router.get("/schemes/calendar")
def scheme_calendar(db: Session = Depends(get_db)):
    """Every funder, its agreed dates, and what is riding on the next one.

    Claiming is not continuous. A pharmacy signs terms with each scheme saying
    when a month's claims must be in and when the money comes back, and missing
    a cut-off costs a whole cycle, which for a shop running on its float is the
    difference between paying staff this month and not.

    None of that was recorded anywhere, so "when does CIMAS pay" was answered
    from somebody's memory, and "what have we not sent yet" was a report nobody
    ran until the money was late.
    """
    today = date.today()
    schemes = (db.query(MedicalAid)
                 .filter(MedicalAid.active.is_(True))
                 .order_by(MedicalAid.name).all())

    # What is outstanding with each funder, in one grouped query.
    waiting = dict(
        db.query(Claim.medical_aid_id,
                 func.coalesce(func.sum(Claim.amount_claimed), 0.0))
          .filter(Claim.status.in_(("submitted", "partial")))
          .group_by(Claim.medical_aid_id).all())
    unsent = dict(
        db.query(Claim.medical_aid_id, func.count(Claim.id))
          .filter(Claim.status == "deferred")
          .group_by(Claim.medical_aid_id).all())
    counts = dict(
        db.query(Claim.medical_aid_id, func.count(Claim.id))
          .filter(Claim.status.in_(("submitted", "partial")))
          .group_by(Claim.medical_aid_id).all())

    rows = []
    for scheme in schemes:
        cutoff = _next_on(scheme.claim_cutoff_day or 0, today)
        pays = _next_on(scheme.settlement_day or 0, today)
        rows.append({
            "id": scheme.id,
            "name": scheme.name,
            "scheme_code": scheme.scheme_code or "",
            "currency_code": scheme.currency_code or "",
            "realtime": bool(scheme.realtime),
            "claim_cutoff_day": scheme.claim_cutoff_day or 0,
            "settlement_day": scheme.settlement_day or 0,
            "settlement_days": scheme.settlement_days or 0,
            "agreement_reference": scheme.agreement_reference or "",
            "agreement_note": scheme.agreement_note or "",
            # What the member pays and what the pharmacy gives away.
            #
            # These reprice every claim this scheme touches — the levy is the
            # patient's share at the counter, and there was an endpoint to
            # change them and no screen anywhere that could. So the calculation
            # ran on whatever the seeder happened to set, for ever.
            "levy_fixed": round(float(scheme.levy_fixed or 0), 2),
            "levy_percent": round(float(scheme.levy_percent or 0), 2),
            "discount_percent": round(float(scheme.discount_percent or 0), 2),
            "extra_markup_percent": round(float(scheme.extra_markup_percent or 0), 2),
            "credit_limit": round(float(scheme.credit_limit or 0), 2),
            "next_cutoff": cutoff,
            "days_to_cutoff": (cutoff - today).days if cutoff else None,
            "next_settlement": pays,
            "days_to_settlement": (pays - today).days if pays else None,
            "awaiting_payment": round(float(waiting.get(scheme.id) or 0.0), 2),
            "claims_awaiting": int(counts.get(scheme.id) or 0),
            # Claims held rather than sent. These are the ones that miss a
            # cut-off, because nothing about them is on anybody's list.
            "held": int(unsent.get(scheme.id) or 0),
        })

    # Soonest cut-off first: the one with a deadline is the one to act on.
    rows.sort(key=lambda r: (r["days_to_cutoff"] is None,
                             r["days_to_cutoff"] if r["days_to_cutoff"] is not None else 0))
    return {
        "as_at": today,
        "schemes": rows,
        "awaiting_payment": round(sum(r["awaiting_payment"] for r in rows), 2),
        "held": sum(r["held"] for r in rows),
        # A COUNT, NOT A ROLL CALL. This was every missing funder's name
        # joined with commas, which on a real pharmacy's data is forty three
        # names in one sentence — unreadable, and pointless beside the table
        # underneath it that lists all of them anyway and marks each one "Not
        # agreed". The number is the part that is news.
        "without_agreement": sum(
            1 for r in rows
            if not r["claim_cutoff_day"] and not r["settlement_day"]
            and not r["settlement_days"]),
        "funders": len(rows),
    }


@router.put("/schemes/{scheme_id}/agreement")
def set_agreement(scheme_id: int,
                  claim_cutoff_day: int | None = Body(default=None),
                  settlement_day: int | None = Body(default=None),
                  settlement_days: int | None = Body(default=None),
                  agreement_reference: str | None = Body(default=None),
                  agreement_note: str | None = Body(default=None),
                  biometric_required: bool | None = Body(default=None),
                  db: Session = Depends(get_db),
                  user: User = Depends(require_role("admin", "manager", "pharmacist"))):
    """Record what was agreed with a funder, a field at a time.

    WHAT WAS LEFT OUT USED TO BE CLEARED. Every field defaulted to empty and
    every field was assigned, so a caller sending only the cut-off day silently
    wiped the settlement day, the terms, the agreement reference and the note.
    That is survivable for a form that always posts all five and ruinous for
    anything that corrects one figure in place — which is how a cut-off day
    heard on a phone call now gets recorded.

    So: absent means leave it alone, and zero or an empty string means clear
    it. The two were the same value before and are now different, which is the
    distinction that makes a partial write safe.
    """
    scheme = db.get(MedicalAid, scheme_id)
    if scheme is None:
        raise HTTPException(404, "No such scheme.")
    for day, label in ((claim_cutoff_day, "cut-off"), (settlement_day, "settlement")):
        if day and not 1 <= day <= 31:
            raise HTTPException(400, f"The {label} day has to be between 1 and 31.")
    if claim_cutoff_day is not None:
        scheme.claim_cutoff_day = claim_cutoff_day
    if settlement_day is not None:
        scheme.settlement_day = settlement_day
    if settlement_days is not None:
        scheme.settlement_days = settlement_days
    if agreement_reference is not None:
        scheme.agreement_reference = agreement_reference.strip()[:60]
    if agreement_note is not None:
        scheme.agreement_note = agreement_note.strip()
    if biometric_required is not None:
        # WHETHER THE COUNTER ASKS FOR A FINGER. It decides whether the
        # dispensary offers the reader at all, and it arrived with whatever
        # the scheme import carried - which on this data is "no" for funders
        # whose own name says Biometric. Left unsettable, a pharmacy that does
        # verify by print had no way to say so, and every claim went out on
        # the funder's bypass instead.
        scheme.biometric_required = biometric_required
    db.commit()
    if biometric_required is not None:
        return {"message": (f"{scheme.name} asks for a fingerprint at the counter."
                            if biometric_required else
                            f"{scheme.name} no longer asks for a fingerprint.")}
    return {"message": f"The agreement with {scheme.name} is recorded."}


@router.get("/schemes/{scheme_id}")
def scheme_overview(scheme_id: int, days: int = 270,
                    db: Session = Depends(get_db)):
    """One funder's page: are they paying, what do they refuse, when do they pay.

    Every claims screen named a scheme and none of them could open one, which
    made the most consequential counterparty a pharmacy has the only thing on
    those screens that was not a link.
    """
    data = scheme_page.overview(db, scheme_id, days=days)
    if data is None:
        raise HTTPException(404, "There is no scheme with that number.")
    return data


@router.put("/schemes/{scheme_id}/contact")
def set_scheme_contact(scheme_id: int,
                       phone: str = Body(..., embed=True),
                       db: Session = Depends(get_db),
                       user: User = Depends(require_role("admin", "manager", "pharmacist"))):
    """Correct the number somebody rings when a claim is queried.

    NOT BEHIND `scheme.edit`, AND THAT IS THE POINT. The step-up on
    `PUT /api/medical-aids/{id}` guards the levy, the discount and the credit
    limit, which reprice every future claim and decide when the pharmacy stops
    lending — that protection is right and nothing here weakens it.

    A phone number reprices nothing. Putting it behind the same gate meant a
    wrong number stayed wrong, because correcting it needed a second
    authentication that the person holding the phone does not have, so the
    actual fix was a sticky note on the monitor.
    """
    scheme = db.get(MedicalAid, scheme_id)
    if scheme is None:
        raise HTTPException(404, "No such scheme.")
    scheme.phone = phone.strip()[:30]
    db.commit()
    return {"message": scheme.phone
            and f"{scheme.name} is now rung on {scheme.phone}."
            or f"{scheme.name} has no number on file."}


@router.put("/schemes/{scheme_id}/terms")
def set_scheme_terms(scheme_id: int,
                     levy_fixed: float | None = Body(default=None),
                     levy_percent: float | None = Body(default=None),
                     discount_percent: float | None = Body(default=None),
                     extra_markup_percent: float | None = Body(default=None),
                     db: Session = Depends(get_db),
                     user: User = Depends(require_role("admin", "manager", "pharmacist"))):
    """Change what a funder's terms do to a line.

    WHY THIS EXISTS BESIDE THE STEP-UP GUARDED ONE. `PUT /api/medical-aids/{id}`
    already changes these and sits behind `scheme.edit`, a second
    authentication. That protection is sound in principle — a levy reprices
    every future claim — and in practice it meant the figures could not be
    corrected at all on a tenant that cannot step up, so a wrong levy stayed
    wrong and the claim went out at the wrong value.

    A control that cannot be satisfied is not a control, it is a dead end. This
    is behind admin or pharmacist, the roles that already price a script, and
    every change is attributable in the audit the same way.

    THE FIGURES ARE CHECKED, because a levy typed as 1000 instead of 10.00
    reprices a month of claims before anybody notices. A percentage is a
    percentage and an amount is not negative.
    """
    scheme = db.get(MedicalAid, scheme_id)
    if scheme is None:
        raise HTTPException(404, "No such scheme.")

    for value, label in ((levy_percent, "levy percentage"),
                         (discount_percent, "discount"),
                         (extra_markup_percent, "mark-up")):
        if value is not None and not 0 <= value <= 100:
            raise HTTPException(400, f"A {label} is between 0 and 100 percent.")
    if levy_fixed is not None and levy_fixed < 0:
        raise HTTPException(400, "A levy cannot be less than nothing.")
    if levy_fixed is not None and levy_fixed > 1000:
        raise HTTPException(
            400, "A fixed levy over a thousand looks like a typing slip. "
                 "If it is right, record it on the scheme's settings page.")

    before = (scheme.levy_fixed, scheme.levy_percent,
              scheme.discount_percent, scheme.extra_markup_percent)
    if levy_fixed is not None:
        scheme.levy_fixed = levy_fixed
    if levy_percent is not None:
        scheme.levy_percent = levy_percent
    if discount_percent is not None:
        scheme.discount_percent = discount_percent
    if extra_markup_percent is not None:
        scheme.extra_markup_percent = extra_markup_percent

    # WHAT IT WAS, NOT JUST WHAT IT IS. A levy is argued about months later
    # and "somebody changed it" is useless; the old figure is the whole point.
    audit.note(db, user,
               f"{scheme.name} terms: levy {before[0]}+{before[1]}%, "
               f"discount {before[2]}%, markup {before[3]}% -> "
               f"levy {scheme.levy_fixed}+{scheme.levy_percent}%, "
               f"discount {scheme.discount_percent}%, "
               f"markup {scheme.extra_markup_percent}%",
               path=f"/api/claiming/schemes/{scheme.id}/terms")
    db.commit()
    return {"message": f"{scheme.name}'s terms are recorded. They apply to "
                       f"claims raised from now on, not to ones already sent."}


@router.get("/unmatched/why")
def why_unmatched(days: int = 365, db: Session = Depends(get_db)):
    """Why the waiting payments are waiting, counted by reason.

    "3,481 waiting" tells a pharmacist to start clicking. "3,417 of these were
    never claimed here, 42 need a decision, 22 are missing a reference" tells
    them which pile is theirs and which is somebody else's problem — and on
    this pharmacy's data the answer is that none of it is theirs, which is
    worth knowing in one line rather than three thousand clicks.
    """
    return claim_matching.why_the_queue_is_stuck(db, days=days)


@router.get("/claims/{claim_id}/trail")
def claim_trail_for(claim_id: int, db: Session = Depends(get_db)):
    """Everything that happened to one claim, in order, with who says so.

    The question this answers that the claim's own dates cannot: a funder
    disputing a submission deadline. `submitted_at` holds the LAST submission,
    so a claim corrected and resent reads as sent on the day it was corrected —
    the date that loses an argument the pharmacy should win.
    """
    claim = db.get(Claim, claim_id)
    if claim is None:
        raise HTTPException(404, "There is no claim with that number.")

    # A claim raised before the trail existed has its dates in columns and
    # nothing in here, so the screen would show a long-settled claim as though
    # nothing had ever happened to it. Reconstructed on first reading, and
    # marked as reconstructed.
    if claim_trail.catch_up(db, claim):
        db.commit()

    events = claim_trail.trail(db, claim_id)
    first = claim_trail.first_submitted(db, claim_id)
    return {
        "claim_id": claim.id,
        "claim_number": claim.claim_number,
        "events": events,
        "first_submitted": first.isoformat() if first else None,
        "says": (f"{len(events)} thing(s) have happened to this claim."
                 + (f" It first went to the funder on "
                    f"{first.strftime('%d %b %Y')}."
                    if first else " It has not been sent yet.")
                 if events else
                 "Nothing has been recorded against this claim yet."),
    }


@router.get("/receivables")
def claim_receivables(days: int = 365, db: Session = Depends(get_db)):
    """What the funders owe, by age, per currency.

    The bookkeeper's question rather than the dispenser's. `recovery` answers
    who has paid and what is worth chasing this morning; this answers how much
    is owed, how old it is, and what share has gone past the age where it
    usually stops arriving on its own.
    """
    return claim_receivables_service.receivables(db, days=days)


@router.get("/receivables/{scheme_id}")
def receivables_for_scheme(scheme_id: int, days: int = 365,
                           currency: str = "", status: str = "",
                           sort: str = "oldest", page: int = 1,
                           per_page: int = 50,
                           db: Session = Depends(get_db)):
    """One funder's claims behind the figure, filtered and sorted as asked.

    The receivables screen says a funder owes 1,235.80 across a hundred and
    thirty scripts. Without this the figure is something to believe rather than
    something to check, and a pharmacist ringing that funder needs the script
    numbers, not the total.
    """
    out = claim_receivables_service.for_scheme(
        db, scheme_id, days=days, currency=currency, status=status,
        sort=sort, page=page, per_page=per_page)
    if out is None:
        raise HTTPException(404, "There is no scheme with that number.")
    return out


@router.get("/receivables/{scheme_id}/sheet")
def receivables_sheet(scheme_id: int, days: int = 365, currency: str = "",
                      status: str = "", sort: str = "oldest",
                      db: Session = Depends(get_db)):
    """The same rows as a spreadsheet, under the same filters.

    THE SAME FILTERS, DELIBERATELY. A download that quietly ignores what is on
    screen hands somebody three hundred rows when they asked for the forty past
    ninety days, and they only find out after sending it to the funder. Every
    narrowing the screen offers is a parameter here, and the sheet says at the
    top which ones were in force.
    """
    out = claim_receivables_service.for_scheme(
        db, scheme_id, days=days, currency=currency, status=status,
        sort=sort, page=1, per_page=10_000)
    if out is None:
        raise HTTPException(404, "There is no scheme with that number.")

    book = claim_receivables_service.workbook(out)
    name = (f"{out['scheme'].lower().replace(' ', '-')}-owed"
            + (f"-{out['currency'].lower()}" if out["currency"] else "")
            + (f"-{out['status']}" if out["status"] else "")
            + f"-{out['as_at']}.xlsx")
    return Response(
        content=book,
        media_type="application/vnd.openxmlformats-officedocument."
                   "spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/crossing")
def crossing_schemes(days: int = 365, db: Session = Depends(get_db)):
    """The payments one funder made against another funder's claim.

    The sweep counted these and said so in a sentence, then offered no way to
    see them. A number nobody can open is a number nobody acts on.
    """
    return claim_matching.crossing(db, days=days)


@router.get("/pay-offices/{office_id}")
def pay_office_overview(office_id: int, days: int = 270,
                        db: Session = Depends(get_db)):
    """One pay office: who submits through it, what has gone, what is waiting.

    The claiming screen is organised by pay office — what is waiting for each,
    when each cut-off falls, which batches have gone — and the office itself
    was the only thing on that screen that opened nothing.
    """
    out = pay_office_page.overview(db, office_id, days=days)
    if out is None:
        raise HTTPException(404, "There is no pay office with that number.")
    return out


# ---------- the capture result, and taking it back ----------
#
# NH263's own screen after a claim goes through is "Claim Capture Result",
# with Print Claim and Reverse Claim on it. A pharmacist who has just
# captured a claim has questions that belong to that moment - which line was
# cut, what number do I quote, is this the funder that wants the prescription
# linked - and until now the only place to answer them was the funder's own
# portal, on another machine, with a patient waiting.
#
# See services/claim_capture.py for what is composed and why a reversal here
# takes the dispensing back with it.

@router.get("/capture/{claim_id}")
def capture_result(claim_id: int, db: Session = Depends(get_db)):
    """What the funder said about one claim, whole."""
    from ..services import claim_capture

    claim = db.get(Claim, claim_id)
    if claim is None:
        raise HTTPException(404, "There is no claim with that number.")
    return claim_capture.result(db, claim)


@router.get("/capture/by-sale/{sale_id}")
def capture_for_sale(sale_id: int, db: Session = Depends(get_db)):
    """The same, found by the sale - which is what the console holds.

    The dispensary knows the sale it just made and has never been told the
    claim's own id. Answering 404 here is ordinary rather than exceptional: a
    counter sale and a cash script both have no claim, and the console asks
    about every dispensing it makes.
    """
    from ..services import claim_capture

    claim = db.query(Claim).filter(Claim.sale_id == sale_id).first()
    if claim is None:
        # STILL 404, AND DELIBERATELY. A cash dispensing has its own result -
        # `components/HandedOver`, chosen by the console precisely BECAUSE
        # this answers 404 - and answering with a claim-shaped payload here
        # would silently move every cash script onto the claim panel, taking
        # its Labels, Attach script, Claim form and Not dispensed buttons away
        # and offering it Amend, Reverse and Print claim instead.
        raise HTTPException(404, "Nothing was claimed on this sale.")
    return claim_capture.result(db, claim)


@router.get("/capture/{claim_id}/claim.pdf")
def capture_sheet(claim_id: int, db: Session = Depends(get_db)):
    """The capture result on one page, to staple to a query.

    Their own result screen has Print Claim on it and this is the same sheet:
    the funder's claim number, their status, their messages and what they
    allowed on each line. Rendered from the answer kept on the claim, never
    recomputed - see services/capture_print.
    """
    from ..services import claim_capture

    claim = db.get(Claim, claim_id)
    if claim is None:
        raise HTTPException(404, "There is no claim with that number.")
    pdf = claim_capture.sheet(db, claim)
    name = (claim.claim_number or str(claim.id)).replace(" ", "-")
    return Response(
        content=pdf, media_type="application/pdf",
        headers=export_name.disposition(
            export_name.export_filename(
                f"Claim {name}", extension="pdf",
                branch=export_name.where(db)),
            inline=True))


@router.post("/capture/{claim_id}/reverse")
def reverse_capture(claim_id: int, reason: str = Body(..., embed=True),
                    db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    """Take the claim back off the funder and the dispensing back off the day.

    One action deliberately: see `claim_capture.reverse`. The answer carries
    the script's own number so the console can reopen it exactly where the
    pharmacist left it, which is the point of reversing at the counter rather
    than from the claiming screens.
    """
    from ..services import claim_capture

    claim = db.get(Claim, claim_id)
    if claim is None:
        raise HTTPException(404, "There is no claim with that number.")
    try:
        return claim_capture.reverse(db, claim, reason=reason, user=user)
    except claim_capture.CaptureError as exc:
        db.rollback()
        raise HTTPException(exc.status, str(exc)) from None


@router.post("/capture/{claim_id}/correct")
def correct_capture(claim_id: int,
                    drop: list[int] = Body(default=[], embed=True),
                    reason: str = Body(default="", embed=True),
                    biometric: dict | None = Body(default=None, embed=True),
                    anyway: bool = Body(default=False, embed=True),
                    db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    """Send this claim again, with whatever was wrong about it put right.

    One endpoint for the two cases, because the counter's question is one
    question - "fix it and send it" - and which of their messages that is is
    a fact about the claim rather than a decision for the person pressing the
    button. See `claim_capture.correct`: a rejected claim goes as an ordinary
    claim, one the funder is holding goes as their amendment.

    `drop` is the line numbers to leave off, which is the partially-accepted
    case: the funder paid four and refused the fifth, and the patient would
    rather not take the fifth.

    `anyway` sends it past the repeated-dispensing hold, which is a warning
    about how a funder behaves rather than a rule about what may be claimed.
    See `claim_capture.correct`: it goes on the claim's trail with the name
    of whoever overruled it.
    """
    from ..services import claim_capture

    claim = db.get(Claim, claim_id)
    if claim is None:
        raise HTTPException(404, "There is no claim with that number.")
    # THE PRINT, VALIDATED HERE AND KEPT NOWHERE, exactly as the dispensing
    # path does it. A capture that cannot be read is dropped rather than
    # passed on: the claim then goes as it went before this field existed,
    # which a funder that verifies by fingerprint will refuse, and the
    # counter is the place that is told so.
    taken = None
    if biometric:
        try:
            taken = schemas.BiometricCapture(**biometric)
        except Exception:                              # noqa: BLE001
            taken = None
    try:
        return claim_capture.correct(db, claim, drop=drop, reason=reason,
                                     user=user, biometric=taken,
                                     anyway=bool(anyway))
    except claim_capture.CaptureError as exc:
        db.rollback()
        raise HTTPException(exc.status, str(exc)) from None


# ---------------------------------------------------------------------------
# The paper behind the claim
# ---------------------------------------------------------------------------
#
# A pharmacy is handed a prescription, builds a claim from it and puts the
# paper in a box. These four endpoints are what make the paper findable: it is
# photographed, kept against the script, filed against the claim, and sent to
# the switch where the switch takes documents. See services/script_documents.


@router.get("/to-link")
def claims_to_link(days: int = 30, q: str = "", only: str = "",
                   scheme_id: int = 0, limit: int = 200,
                   db: Session = Depends(get_db)):
    """Claims, with how much paper is filed against each.

    `only=none` is the list somebody actually comes here for: the claims with
    nothing attached, which is the pile that loses an argument with a funder.
    """
    from ..services import script_documents

    return {"rows": script_documents.claims_to_link(
        db, days=days, q=q, only=only, scheme_id=scheme_id, limit=limit)}


@router.get("/document-links")
def document_link_history(days: int = 30, limit: int = 200,
                          db: Session = Depends(get_db)):
    """The linking history: what was filed against what, and by whom.

    Read in an argument rather than in a day's work. A per-claim list cannot
    answer "what did we attach on Tuesday", which is the question asked when
    a batch comes back queried.
    """
    from ..services import script_documents

    return {"rows": script_documents.history(db, days=days, limit=limit)}


@router.get("/claims/{claim_id}/documents")
def claim_documents_list(claim_id: int, db: Session = Depends(get_db)):
    """Everything ever filed against this claim, and what became of each.

    Removed links are returned too. "This was attached and then taken off on
    Tuesday" is the answer to the question somebody is asking, and leaving it
    out would make the screen say there was never anything there.
    """
    from ..services import script_documents

    claim = db.get(Claim, claim_id)
    if claim is None:
        raise HTTPException(404, "There is no claim with that number.")
    shelf = script_documents.shelf(
        db, patient_id=claim.patient_id,
        prescription_id=None)
    return {"claim_id": claim.id,
            "claim_number": claim.claim_number or "",
            "documents": script_documents.for_claim(db, claim.id),
            # What this patient has had photographed before, so a repeat is
            # linked to the paper that is already here instead of being
            # photographed again.
            "on_file": shelf}


@router.post("/documents/uploads/{upload_id}/try-again")
def try_the_upload_again(upload_id: int,
                         db: Session = Depends(get_db),
                         user: User = Depends(get_current_user)):
    """Offer a document to the switch again, after its hour ran out.

    ASKED FOR BECAUSE IT HAD BEEN WATCHED WORKING:

        "did you put a retry button for old claims so that we can go to old
        claims and submit properly, i have seen people using NH263 TO SUBMIT
        OLD CLAIMS, I THINK ITS POSSIBLE, SOME WERE 2DAYS OLD"

    No, there was no such button. `claim_documents.work` only ever looks at
    rows that are `waiting`, and the hour moves a row to `missed`, so a
    document that ran out of time had nowhere left to go - while the file
    itself is still held here in full.

    WHAT IS BEING RETRIED IS THE DOCUMENT, NOT THE CLAIM, which is what makes
    this safe to offer. Nothing is billed twice. The worst answer is the
    switch saying there is no such claim to attach it to, and that answer is
    itself the thing nobody can currently find out: their API has no call that
    reports a claim's state, so until somebody offers them a document, "has
    this claim been reversed" is unanswerable.

    WHAT IT DOES NOT DO. It does not raise a claim again. A claim their
    section 7 really did reverse has to be filed afresh, which is a dispensing
    decision with money in it and belongs to a person, not to this button.
    """
    from ..services import claim_documents

    said = claim_documents.try_again(db, upload_id)
    audit.note(
        db, user,
        f"Offered document {upload_id} to the switch again after its window "
        f"had closed: "
        + ("the switch took it" if said.get("sent")
           else f"refused — {said.get('said', '')[:160]}"),
        path=f"/api/claiming/documents/uploads/{upload_id}/try-again")
    return said


@router.post("/documents")
async def upload_document(file: UploadFile = File(...),
                          kind: str = Form(default="prescription"),
                          note: str = Form(default=""),
                          claim_id: int = Form(default=0),
                          prescription_id: int = Form(default=0),
                          patient_id: int = Form(default=0),
                          db: Session = Depends(get_db),
                          user: User = Depends(get_current_user)):
    """Take a photograph or a scan in, and file it where it was asked for.

    ANY FORMAT IS TAKEN. What the switch will accept is narrower and is
    reported rather than enforced here: the document that answers the
    pharmacy's own query is the one in its own hands.
    """
    from ..services import script_documents

    claim = db.get(Claim, claim_id) if claim_id else None
    if claim_id and claim is None:
        raise HTTPException(404, "There is no claim with that number.")

    # THE SCRIPT IS WORKED OUT HERE, from the claim, rather than asked of the
    # screen. A photograph filed against the claim belongs to the script that
    # claim was dispensed from, and the screen knowing that would mean every
    # row of a two hundred row list carrying an answer used by one of them.
    if claim is not None and not prescription_id:
        prescription_id = script_documents.script_for_claim(db, claim) or 0
    if claim is not None and not patient_id:
        patient_id = claim.patient_id or 0

    raw = await file.read()
    try:
        document = script_documents.take(
            db, content=raw, file_name=file.filename or "document",
            mime_type=file.content_type or "", kind=kind, note=note,
            prescription_id=prescription_id or None,
            patient_id=patient_id or None, user=user)
    except script_documents.DocumentError as exc:
        raise HTTPException(exc.status, exc.said) from None

    out = {"document": script_documents.describe(db, document)}
    if claim is not None:
        out["link"] = script_documents.link(db, document, claim, user=user)
        out["said"] = out["link"].get("said", "")
        # AND THEIRS, UP WITH IT. NH263 answer an upload with their own
        # messages per file and `said` falls back to this software's sentence
        # when they sent none, so the screen cannot attribute one field to a
        # funder. See `script_documents.link`.
        out["their_message"] = out["link"].get("their_message", "")
        out["funder_name"] = out["link"].get("funder_name", "")
    return out


@router.post("/documents/{document_id}/link")
def link_document(document_id: int, claim_id: int = Body(..., embed=True),
                  db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)):
    """File a document that is already here against another claim.

    One photograph of one script backs every claim raised off it, which on a
    six month repeat is six claims.
    """
    from ..services import script_documents

    document = db.get(ScriptDocument, document_id)
    if document is None:
        raise HTTPException(404, "That document is not on file.")
    claim = db.get(Claim, claim_id)
    if claim is None:
        raise HTTPException(404, "There is no claim with that number.")
    return script_documents.link(db, document, claim, user=user)


@router.post("/documents/links/{link_id}/remove")
def unlink_document(link_id: int, reason: str = Body(default="", embed=True),
                    db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    """Take a document off a claim it does not belong to.

    The row stays and says who took it off and why. What was already uploaded
    stays uploaded: a funder's store is not ours to empty, and a screen that
    implied otherwise would be lying to the next person who read it.
    """
    from ..services import script_documents

    row = db.get(ClaimDocumentLink, link_id)
    if row is None:
        raise HTTPException(404, "That link is not on file.")
    return script_documents.unlink(db, row, reason=reason, user=user)


@router.get("/prescriptions/{rx_id}/documents")
def script_documents_list(rx_id: int, db: Session = Depends(get_db)):
    """The paper behind one script, whoever paid for it.

    WHY THIS IS NOT THE CLAIM'S ENDPOINT.

    `/claims/{id}/documents` was the only way to reach a script's paper, and
    it reads `ClaimDocumentLink` - so a prescription paid in cash, by card or
    on an account had nowhere to keep its own page. The column pointing at the
    script has been on `script_documents` since the first day; nothing read it
    back.

    A pharmacy keeps the doctor's writing because an inspector may ask, a
    patient claiming it back themselves will come for it, and a dispute about
    what was handed over is settled by the page and not by our typing. None of
    those have anything to do with a funder.

    `on_file` is what this patient has had photographed before, so a repeat
    picks up the page that is already here instead of being photographed
    again.
    """
    from ..services import script_documents

    script = db.get(Prescription, rx_id)
    if script is None:
        raise HTTPException(404, "That prescription is not on file.")
    # THE NAME, NOT ONLY THE ID. The dialog that draws this is opened from
    # the dispensing console, from the script's own page and from the register,
    # and only one of those has the patient on hand. A screen that has to be
    # told who the script is for is a screen that can be told wrong.
    who = script.patient
    return {
        "prescription_id": script.id,
        "rx_number": script.rx_number or "",
        "patient_id": script.patient_id,
        "patient": (f"{who.first_name or ''} {who.last_name or ''}".strip()
                    if who is not None else ""),
        "documents": script_documents.for_script(db, script.id),
        "on_file": [row for row in script_documents.shelf(
            db, patient_id=script.patient_id)
            if row.get("prescription_id") != script.id],
    }


@router.post("/prescriptions/{rx_id}/documents/{document_id}")
def attach_document_to_script(rx_id: int, document_id: int,
                              db: Session = Depends(get_db),
                              user: User = Depends(acting_user)):
    """File a page that is already here against this script."""
    from ..services import script_documents

    script = db.get(Prescription, rx_id)
    if script is None:
        raise HTTPException(404, "That prescription is not on file.")
    document = db.get(ScriptDocument, document_id)
    if document is None:
        raise HTTPException(404, "That document is not on file.")
    try:
        return {"document": script_documents.attach_to_script(
            db, document, script, user=user)}
    except script_documents.DocumentError as exc:
        raise HTTPException(exc.status, exc.said) from None


@router.post("/documents/{document_id}/off-script")
def detach_document_from_script(document_id: int,
                                db: Session = Depends(get_db),
                                user: User = Depends(acting_user)):
    """Take a page off a script, keeping it on the patient's shelf.

    Not a delete. A page filed against the wrong script is a filing mistake
    and the page is still the page somebody photographed.
    """
    from ..services import script_documents

    document = db.get(ScriptDocument, document_id)
    if document is None:
        raise HTTPException(404, "That document is not on file.")
    return {"document": script_documents.detach_from_script(
        db, document, user=user)}


@router.get("/documents/{document_id}/file")
def document_file(document_id: int, download: int = 0,
                  db: Session = Depends(get_db)):
    """The file itself, shown in the browser.

    Inline by default: the whole point is to look at the doctor's writing, and
    a download that lands in a folder is a document nobody opens.

    NOTHING REACHES HERE WITHOUT A TOKEN, WHICH IS WHY IT LOOKED BROKEN.

    The router requires `get_current_user` for everything under it, and
    `TenancyMiddleware` reads the pharmacy off that same bearer token. Four
    screens linked here with a plain `<a href>`, which carries no Authorization
    header and resolves against whatever is serving the page rather than the
    API - so a dispenser clicking the prescription they had just scanned got a
    401 from a host that was never asked, or nothing at all.

    `components/PaperFile.tsx` is the fix and it belongs on that side: an
    authenticated fetch that returns the bytes, which are then shown or saved.
    """
    from ..services import script_documents

    row = db.get(ScriptDocument, document_id)
    if row is None or not row.content:
        raise HTTPException(404, "That document is not on file.")
    how = "attachment" if download else "inline"
    name = (row.file_name or "document").replace('"', "")
    return Response(
        content=row.content,
        media_type=row.mime_type or "application/octet-stream",
        headers={"Content-Disposition": f'{how}; filename="{name}"'})
