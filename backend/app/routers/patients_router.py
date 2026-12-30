import logging
import re
from datetime import date, datetime, timedelta

from fastapi import (APIRouter, Body, Depends, File, Form, HTTPException,
                     UploadFile)
from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session, joinedload, selectinload

from .. import audit, auth, schemas
from ..auth import get_current_user
from ..config import settings
from ..database import get_db
from ..services import insurance_standing
from ..services import searching
from ..services import patient_duplicates
from ..services import paging
from ..models import (BatchAllocation, Dispensing, Doctor, MedicalAid, Patient,
                      Prescriber, Prescription, PrescriptionItem, Sale,
                      SaleItem, User)
from .periods_router import require_step_up

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["patients"], dependencies=[Depends(get_current_user)])


#: The questions a pharmacy actually asks of its patient list.
#:
#: Not a general query builder. Each of these is a question somebody walks up
#: to the screen already holding: who is on a scheme, who pays cash, who have
#: we just registered, and who has stopped coming. A filter nobody can name in
#: a sentence is a filter nobody uses.
#:
#: "Lapsed" is the one worth arguing about. Six months without a dispensing is
#: not proof that somebody has gone elsewhere, and it is the only signal a
#: pharmacy has: a patient who used to come monthly and has not been in since
#: March is a conversation worth having, whether or not the reason turns out to
#: be a move, a new doctor or a death. It is named for what is measured rather
#: than for what it is taken to mean.
PATIENT_FILTERS = ("aid", "private", "recent", "lapsed", "chronic",
                   "caregiver", "no_app_code", "app_ready")

#: What "recently added" and "lapsed" mean, in days. Stated once here rather
#: than spelled into three queries that can drift apart.
RECENT_DAYS = 30
LAPSED_DAYS = 180


#: Everything about a patient that somebody might type to find them.
#:
#: WIDER THAN IT WAS, AND WORD BY WORD. Six columns were searched and the
#: phrase was compared against each of them whole, so "Sonia Dumba" matched
#: nothing: there is no column holding both halves of a name. A dispenser
#: typing the name off the bag got "Nobody on file matches", and the next
#: thing on that screen is a button that registers them again.
#:
#: The caregiver is here because a child's medicine is collected by a parent
#: and the parent's name is what the counter is told; the email and the
#: address because a patient on the telephone gives whichever of those they
#: have to hand. See `services/searching.py`.
PATIENT_FIELDS = (
    Patient.first_name,
    Patient.last_name,
    Patient.id_number,
    Patient.phone,
    Patient.email,
    Patient.address,
    Patient.medical_aid_number,
    # A number read off a label or a card finds the patient.
    Patient.profile_number,
    Patient.caregiver_name,
    Patient.caregiver_phone,
)


def _patient_search(db: Session, q: str, view: str = ""):
    query = searching.narrowed(db.query(Patient), q, PATIENT_FIELDS)

    view = (view or "").strip().lower()
    if view == "aid":
        query = query.filter(Patient.medical_aid_id.isnot(None))
    elif view == "private":
        query = query.filter(Patient.medical_aid_id.is_(None))
    elif view == "recent":
        query = query.filter(
            Patient.created_at >= datetime.utcnow() - timedelta(days=RECENT_DAYS))
    elif view == "chronic":
        query = query.filter(
            func.coalesce(Patient.chronic_conditions, "") != "")
    elif view == "caregiver":
        query = query.filter(func.coalesce(Patient.caregiver_name, "") != "")
    elif view in ("no_app_code", "app_ready"):
        # WHO CAN USE THE APP, which became a question the shop has to be able
        # to ask in bulk the day the app's front door became these four digits.
        # Issuing them one patient at a time from each patient's own screen is
        # how a rollout does not happen.
        #
        # A number as well as a code: the code proves who they are and the
        # number is what they type, so a patient with one and not the other
        # cannot sign in and is not ready.
        has_phone = func.coalesce(Patient.phone, "") != ""
        has_code = func.coalesce(Patient.portal_pin_hash, "") != ""
        query = query.filter(
            and_(has_phone, has_code) if view == "app_ready"
            else and_(has_phone, ~has_code))
    elif view == "lapsed":
        # Nothing dispensed to them in the window. Expressed as "no dispensing
        # since" rather than "last seen before", so a patient who has never
        # been dispensed to is included: never having come back is the strongest
        # version of having stopped.
        seen = (
            db.query(Prescription.patient_id)
            .join(PrescriptionItem,
                  PrescriptionItem.prescription_id == Prescription.id)
            .join(Dispensing,
                  Dispensing.prescription_item_id == PrescriptionItem.id)
            .filter(Dispensing.dispensed_at
                    >= datetime.utcnow() - timedelta(days=LAPSED_DAYS))
        )
        query = query.filter(Patient.id.notin_(seen))

    # Newest first where the question is about recency, alphabetical otherwise:
    # "recently added" sorted by surname answers a different question than the
    # one that was asked.
    if view == "recent":
        return query.order_by(Patient.created_at.desc())
    return query.order_by(Patient.last_name, Patient.first_name)


@router.get("/patients", response_model=list[schemas.PatientOut])
def list_patients(q: str = "", limit: int = 100, near: bool = False,
                  db: Session = Depends(get_db)):
    """The unpaged list, kept for the pickers that need a short shortlist.

    Deliberately left alone rather than "fixed": a search box that offers ten
    matches wants a cheap capped query, not a page envelope. What was wrong was
    using this shape for the *browse* screen, where the cap silently hid rows.
    That screen now calls /patients/paged below.
    """
    if near:
        # THE SECOND PASS, AND ONLY WHERE THE FIRST FOUND NOBODY.
        #
        # Asked for by the screen, not decided here: the lane shows "Do you
        # mean ...?" under an empty result, so this costs nothing on the
        # ordinary keystroke and runs once, at the moment somebody is about to
        # conclude a patient is not on file. The rows come back in the same
        # shape as a match, because a suggestion the dispenser accepts is the
        # patient and the screen should not have to hold two kinds of row.
        if not q.strip() or _patient_search(db, q).limit(1).count():
            return []
        # THE SAME CARD, WRITTEN DOWN DIFFERENTLY, BEFORE ANY GUESSING AT
        # NAMES.
        #
        # 958 of this pharmacy's 3,950 membership numbers are stored with
        # the dependant code glued on - "2015582351-00". Somebody typing
        # "2015582351-01" off a card matches none of them by substring, is
        # told nobody is on file, and adds a SECOND record for a patient
        # already here. The history, the repeats and the debtor balance
        # then split, and it surfaces as a refill refused for somebody who
        # has one.
        #
        # `already_on_this_card` takes the formatting and the dependant
        # code off BOTH sides, so every way of writing one card finds the
        # others. It goes first because it is an identity match and the
        # fuzzy name pass below is a guess; and it is here, in the second
        # pass, so it costs nothing until somebody is about to conclude a
        # patient is not on file.
        from ..services import patient_on_a_card
        on_the_card = patient_on_a_card.already_on_this_card(db, q)
        if on_the_card:
            return on_the_card[:limit]
        candidates = searching.roughly(
            db.query(Patient).order_by(Patient.id.desc()),
            q, (Patient.first_name, Patient.last_name)).all()
        return searching.close_to(
            q, candidates,
            lambda p: f"{p.first_name or ''} {p.last_name or ''}",
            most=min(limit, 3))
    return _patient_search(db, q).limit(limit).all()


@router.get("/patients/paged")
def list_patients_paged(
    q: str = "",
    view: str = "",
    page: int = 1,
    per_page: int = paging.DEFAULT_PER_PAGE,
    db: Session = Depends(get_db),
):
    """The browse list, which always reports how many patients there are.

    A list that has been cut short must say so. Returning 100 of 159 with no
    total is not a smaller answer, it is a wrong one.

    `view` narrows it to one of PATIENT_FILTERS. An unknown value is ignored
    rather than refused: a stale bookmark should show the patient list, not an
    error page.
    """
    result = paging.page(_patient_search(db, q, view), page=page, per_page=per_page)
    return result.envelope(
        lambda p: schemas.PatientOut.model_validate(p, from_attributes=True).model_dump()
    )


@router.get("/patients/counts")
def patient_counts(q: str = "", db: Session = Depends(get_db)):
    """How many patients each filter would show, for the buttons themselves.

    A filter button that might show nothing is a button nobody presses twice.
    Counted against the same search text the list is using, so the numbers
    describe what pressing it would actually do.
    """
    return {
        "all": _patient_search(db, q).count(),
        **{name: _patient_search(db, q, name).count() for name in PATIENT_FILTERS},
    }


@router.post("/patients/duplicates")
def possible_duplicates(body: schemas.PatientCreate, db: Session = Depends(get_db)):
    """Who on file may already be this person — asked before registering.

    The registration form calls this first and shows the matches, because the
    client flattens an error body to a sentence and could not show a list from
    a refusal. The registration endpoint enforces the same rule regardless.
    """
    return patient_duplicates.find(
        db, first_name=body.first_name, last_name=body.last_name,
        id_number=body.id_number, date_of_birth=body.date_of_birth, phone=body.phone)


@router.post("/patients", response_model=schemas.PatientOut)
def create_patient(body: schemas.PatientRegistration, db: Session = Depends(get_db)):
    # Checked here as well as by the form, so a client that skips the review —
    # another integration, a second tab — cannot quietly make a second record.
    if not body.confirmed_distinct:
        matches = patient_duplicates.find(
            db, first_name=body.first_name, last_name=body.last_name,
            id_number=body.id_number, date_of_birth=body.date_of_birth, phone=body.phone)
        if matches:
            m = matches[0]
            more = f" and {len(matches) - 1} more" if len(matches) > 1 else ""
            raise HTTPException(status_code=409, detail=(
                f"{m['first_name']} {m['last_name']} ({m['profile_number'] or 'no profile number'}) "
                f"is already on file. {m['reasons'][0].lower()}{more}. Open that record, or "
                "confirm this is a different person to register them."))
    data = body.model_dump(exclude={"confirmed_distinct"})
    patient = Patient(**data)
    db.add(patient)
    db.commit()
    db.refresh(patient)
    if body.confirmed_distinct and body.possible_duplicate_of_id:
        log.info("Patient %s registered as distinct from possible duplicate %s",
                 patient.id, body.possible_duplicate_of_id)
    return patient


@router.get("/patients/{patient_id}", response_model=schemas.PatientOut)
def get_patient(patient_id: int, db: Session = Depends(get_db)):
    patient = db.get(Patient, patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    return patient


@router.put("/patients/{patient_id}", response_model=schemas.PatientOut)
def update_patient(patient_id: int, body: schemas.PatientCreate, db: Session = Depends(get_db)):
    patient = db.get(Patient, patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    for key, value in body.model_dump().items():
        setattr(patient, key, value)
    db.commit()
    db.refresh(patient)
    return patient


@router.get("/patients/{patient_id}/insurance")
def patient_insurance(patient_id: int, db: Session = Depends(get_db)):
    """Whether this member has cover, and whether their scheme is paying us.

    Read at the two moments it can change a decision: dispensing, and taking
    the money. Advisory on purpose — a slow funder is a commercial problem and
    the person at the counter is not the one who can resolve it. What this does
    is make sure the medicine is handed over knowingly.
    """
    standing = insurance_standing.patient_standing(db, patient_id)
    if not standing:
        raise HTTPException(status_code=404, detail="Patient not found")
    return standing


@router.get("/medical-aids/{medical_aid_id}/standing")
def scheme_insurance(medical_aid_id: int, db: Session = Depends(get_db)):
    """How a funder has behaved, for a patient who is not on file yet."""
    standing = insurance_standing.scheme_standing(db, medical_aid_id)
    if not standing:
        raise HTTPException(status_code=404, detail="Scheme not found")
    return standing


@router.get("/patients/{patient_id}/sales", response_model=list[schemas.SaleOut])
def patient_sales(patient_id: int, db: Session = Depends(get_db)):
    # Same shape as the till's list, and the same reason: SaleOut renders the
    # lines, the tenders and the claim, and a hundred purchases fetched one
    # relation at a time is four hundred round trips on the patient record.
    return (
        db.query(Sale)
        .options(selectinload(Sale.items)
                 .selectinload(SaleItem.allocations)
                 .joinedload(BatchAllocation.batch),
                 # And the script each line came off, for `Sale.rx_number`.
                 # Without it that property is two lazy loads per line across a
                 # hundred sales, which is the N+1 the rest of this graph was
                 # written to remove, reintroduced by a field being added to
                 # the schema somewhere else.
                 selectinload(Sale.items)
                 .joinedload(SaleItem.prescription_item)
                 .joinedload(PrescriptionItem.prescription),
                 selectinload(Sale.tenders),
                 joinedload(Sale.claim),
                 joinedload(Sale.patient).joinedload(Patient.medical_aid))
        .filter(Sale.patient_id == patient_id)
        .order_by(Sale.created_at.desc())
        .limit(100)
        .all()
    )


# ---------- reference data ----------
@router.get("/medical-aids", response_model=list[schemas.MedicalAidOut])
def list_medical_aids(db: Session = Depends(get_db)):
    """Every scheme this pharmacy deals with, and the fund each one reaches.

    THE NAME ON THE ROW IS THE PHARMACY'S, AND IT IS OFTEN NOT THE FUND'S.
    These names arrive from whatever system came before - "Cellmed Zwl
    Manual", "Fbc Usd Biometric", "Bonvie Usd Manual" - and a dispenser
    cannot tell from them which of NH263's sixty-one funds a claim will go
    to. One of them is actively wrong: "Generation Health Usd" is their
    Generation Health LITE, and "Generation Health USD" is the other one.

    So the fund comes back with the scheme, in NH263's own words, and the
    pickers show it and search it. See `schemas.MedicalAidOut`.

    ONE QUERY FOR THE FUNDS, not one per scheme: this list is read on the
    patient form, the cover panel, the dispensing console and three other
    screens, and an N+1 here is seventy-nine round trips behind a dropdown.
    """
    from ..models import Funder

    schemes = db.query(MedicalAid).order_by(MedicalAid.name).all()
    funds: dict = {}
    for row in (db.query(Funder)
                .filter(Funder.medical_aid_id.isnot(None),
                        Funder.active.is_(True))
                .order_by(Funder.id).all()):
        # A scheme carrying two funds is a scheme in two currencies, and
        # which one a claim goes to is `claim_switch`'s answer and not this
        # list's. The first is shown so the name is recognisable; the picker
        # does not pretend it is the routing.
        funds.setdefault(row.medical_aid_id, row)

    said = []
    for scheme in schemes:
        out = schemas.MedicalAidOut.model_validate(scheme)
        fund = funds.get(scheme.id)
        if fund is not None:
            out.fund_code = fund.switch_fund_code or ""
            out.fund_name = fund.name or ""
            out.fund_currency = fund.currency_code or ""
        said.append(out)
    return said


@router.put("/medical-aids/{aid_id}", response_model=schemas.MedicalAidOut)
def update_medical_aid_terms(
    aid_id: int, body: schemas.MedicalAidTerms,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    _grant=Depends(require_step_up("scheme.edit")),
):
    """Change a scheme's terms.

    Behind `scheme.edit`, which had been declared as a protected action since the
    step-up work went in and guarded nothing, because no endpoint existed to
    change a scheme at all. A declared control with no code behind it is worse
    than no control: it appears in the list of protected actions and in the audit
    configuration, so it reads as covered.

    Levies and discounts reprice every future claim, and the credit limit decides
    when the pharmacy stops lending to a scheme. Both are the kind of figure that
    is changed once, by one person, after a phone call, and then argued about
    months later, which is why the change is attributable.
    """
    aid = db.get(MedicalAid, aid_id)
    if not aid:
        raise HTTPException(status_code=404, detail="That scheme no longer exists.")

    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    if not changes:
        raise HTTPException(status_code=400, detail="Nothing was sent to change.")

    for field in ("levy_percent", "discount_percent", "extra_markup_percent"):
        value = changes.get(field)
        # A percentage outside 0–100 is a typo every time, and one that would
        # reprice every claim afterwards without anything looking wrong.
        if value is not None and not 0 <= value <= 100:
            raise HTTPException(
                status_code=400,
                detail=f"{field.replace('_', ' ').capitalize()} must be between 0 and 100.",
            )
    if changes.get("credit_limit") is not None and changes["credit_limit"] < 0:
        raise HTTPException(
            status_code=400,
            detail="A credit limit cannot be negative. Zero means no limit is set.",
        )

    before = {f: getattr(aid, f) for f in changes}
    for field, value in changes.items():
        setattr(aid, field, value)
    db.commit()
    db.refresh(aid)
    log.info(
        "scheme.terms_changed scheme=%s by=%s from=%s to=%s",
        aid.name, user.username, before, changes,
    )
    return aid


@router.get("/doctors", response_model=list[schemas.DoctorOut])
def list_doctors(include_retired: bool = False, db: Session = Depends(get_db)):
    """The prescribers a script can be captured against.

    Retired ones are left out, which is what retiring is *for* and what this
    did not do. `DELETE /doctors/{id}` has always set `active` to false rather
    than deleting — the model says "Retired, never deleted", because every
    script a prescriber wrote must go on naming them — but the picker read the
    whole table, so retiring somebody changed nothing anybody could see. A
    pharmacy with 539 prescribers it cannot identify to a funder had no way to
    get them out of the list it types into forty times a morning.

    `include_retired` is for the screens that maintain the list, where the
    point is to see the ones that have been put away.
    """
    query = db.query(Doctor)
    if not include_retired:
        query = query.filter(Doctor.active.is_(True))
    return query.order_by(Doctor.name).all()


@router.get("/prescribers/register")
def search_the_register(q: str = "", limit: int = 8,
                        db: Session = Depends(get_db)):
    """Everybody licensed to prescribe in this country, by name.

    The dispensary's picker reads the pharmacy's OWN prescribers, and when it
    finds none it says "No prescriber on file matches ... Add them" to somebody
    holding a script and a queue. What follows is a new record typed under
    pressure: a different spelling of a prescriber the shop already has, no
    speciality, and a practice number somebody guessed.

    So when the shop's own list has nothing, this is asked instead. It is
    searched rather than listed: five thousand prescribers is not a dropdown,
    and the picker already types before it chooses.

    WHAT COMES BACK IS NOT A PRESCRIBER THIS PHARMACY CAN CLAIM FOR YET. The
    published register carries no practice number, so every row here says so.
    Taking one creates the pharmacy's own record with the name and speciality
    right, which is the half that cannot be got wrong quietly; the number is
    still asked for.
    """
    wanted = squash_a_name(q)
    if len(wanted) < 2:
        return {"found": [], "said": "Type at least two letters of their name."}

    # ONE REGISTER PER COUNTRY, because the register is national law: the
    # Zimbabwean one is the HPA's and South Africa's is the HPCSA's. A row from
    # the wrong one is somebody who cannot legally write a script here, and
    # offering them at this counter is worse than offering nobody.
    here = (settings.jurisdiction.code or "ZW").upper()

    rows = (db.query(Prescriber)
            .filter(Prescriber.active.is_(True),
                    Prescriber.country == here,
                    Prescriber.match_name.contains(wanted))
            .order_by(Prescriber.name)
            .limit(max(1, min(limit, 25))).all())

    # The ones this pharmacy already holds, so the picker never offers to add
    # somebody who is already on the list under a slightly different spelling.
    held = {d.prescriber_id for d in db.query(Doctor)
            .filter(Doctor.prescriber_id.isnot(None)).all()}
    by_name = {squash_a_name(d.name) for d in db.query(Doctor).all()}

    return {
        "found": [{
            "id": p.id,
            "name": p.name,
            "title": p.title,
            "speciality": p.speciality,
            "email": p.email,
            # Already on this pharmacy's list, by the register or by the name
            # somebody typed before the register existed.
            "on_file": p.id in held or p.match_name in by_name,
        } for p in rows],
        "said": ("Nobody in the national register matches that name."
                 if not rows else
                 "From the national register. Their practice number is not in "
                 "it and is still to be recorded."),
    }


def squash_a_name(name: str) -> str:
    """A name with its spacing, case and titles taken out.

    The same reduction the register was loaded under, so a search matches what
    the import matched on. Shared with `importers/zim_practitioners` by
    repeating four characters of regex rather than by importing an importer
    into a router.
    """
    text = re.sub(r"\b(DR|DOCTOR|PROF|PROFESSOR|MISS|MRS|MR|MS|SR|SISTER)\b",
                  " ", (name or "").upper())
    return re.sub(r"[^A-Z]", "", text)


@router.post("/prescribers/register/{prescriber_id}/use",
             response_model=schemas.DoctorOut)
def take_one_onto_the_list(prescriber_id: int, db: Session = Depends(get_db)):
    """Put a registered prescriber on this pharmacy's own list.

    The register is read by every pharmacy and written by none of them. What a
    pharmacy keeps is its own row: the number it holds for this prescriber,
    whether it has granted them the portal, whether it has retired them from
    its own picker. That row is made here, the first time a script is actually
    captured against somebody - so a shop that has seen forty prescribers holds
    forty rows and not the whole country.
    """
    entry = db.get(Prescriber, prescriber_id)
    if entry is None or not entry.active:
        raise HTTPException(404, "That prescriber is not in the register.")
    here = (settings.jurisdiction.code or "ZW").upper()
    if (entry.country or "").upper() != here:
        # Refused rather than taken quietly. A prescriber on another country's
        # register cannot write a script here, and a claim naming one would be
        # rejected for a reason nobody at the counter could see.
        raise HTTPException(
            400,
            f"{entry.name} is on the {entry.country} register, and this "
            f"pharmacy dispenses in {here}. A prescriber has to be on this "
            f"country's register to write a script here.")

    # Already taken, under the register or under a name somebody typed first.
    # Returned rather than refused: the dispenser asked for this prescriber and
    # the pharmacy has them, which is the answer to what was asked.
    found = (db.query(Doctor).filter(Doctor.prescriber_id == entry.id).first()
             or next((d for d in db.query(Doctor).all()
                      if squash_a_name(d.name) == entry.match_name), None))
    if found is not None:
        if found.prescriber_id is None:
            # Tie the row somebody typed to the register entry it was always
            # meant to be, so the next search knows the pharmacy has them.
            found.prescriber_id = entry.id
            if not found.speciality:
                found.speciality = entry.speciality
            db.commit()
            db.refresh(found)
        return found

    doctor = Doctor(name=entry.name, prescriber_id=entry.id,
                    speciality=entry.speciality, email=entry.email,
                    phone=entry.phone, hpa_number=entry.hpa_number,
                    # NOT GUESSED. A funder adjudicates on the practice number
                    # and the register has none, so it is left visibly empty
                    # for the pharmacy to fill. A blank is missing; a plausible
                    # wrong one is rejected months later.
                    practice_number="", ahfoz_number="", active=True)
    db.add(doctor)
    db.commit()
    db.refresh(doctor)
    log.info("prescriber.taken_from_register id=%s name=%s", entry.id, entry.name)
    return doctor


@router.post("/doctors", response_model=schemas.DoctorOut)
def create_doctor(body: schemas.DoctorBase, db: Session = Depends(get_db)):
    doctor = Doctor(**body.model_dump())
    db.add(doctor)
    db.commit()
    db.refresh(doctor)
    return doctor


@router.put("/doctors/{doctor_id}", response_model=schemas.DoctorOut)
def update_doctor(doctor_id: int, body: dict = Body(...),
                  db: Session = Depends(get_db)):
    """Correct a prescriber.

    Prescribers could be created and listed and never changed. A practice
    number typed wrong was permanent, and a practice number is what a funder
    adjudicates on, so every claim carrying that prescriber was rejected for
    as long as the record stood, and the only way out was a second prescriber
    record with the same name.
    """
    doctor = db.get(Doctor, doctor_id)
    if not doctor:
        raise HTTPException(status_code=404, detail="Prescriber not found")

    if "name" in body:
        name = str(body["name"] or "").strip()
        if not name:
            raise HTTPException(status_code=400,
                                detail="A prescriber needs a name.")
        doctor.name = name[:120]
    for field, width in (("practice_number", 40), ("ahfoz_number", 40),
                         ("phone", 30),
                         ("email", 120), ("speciality", 80), ("address", 300),
                         ("hpa_number", 40), ("notes", 400)):
        if field in body and hasattr(doctor, field):
            setattr(doctor, field, str(body[field] or "").strip()[:width])
    if "active" in body and hasattr(doctor, "active"):
        doctor.active = bool(body["active"])
    db.commit()
    db.refresh(doctor)
    return doctor


@router.delete("/doctors/{doctor_id}")
def retire_doctor(doctor_id: int, db: Session = Depends(get_db)):
    """Retire a prescriber. Never deleted. Their name is on every script.

    A prescriber who has retired, moved abroad or been struck off should stop
    appearing in the picker, and every script they ever wrote must still say
    who wrote it. Those are not in tension; deleting the row breaks the second
    to achieve the first.
    """
    doctor = db.get(Doctor, doctor_id)
    if not doctor:
        raise HTTPException(status_code=404, detail="Prescriber not found")
    if not hasattr(doctor, "active"):
        raise HTTPException(
            status_code=400,
            detail="Prescribers on this database cannot be retired.")
    doctor.active = False
    db.commit()
    return {"ok": True,
            "message": (f"{doctor.name} will not appear when capturing a "
                        f"script. Their name stays on the ones they wrote.")}


# ---------------------------------------------------------------- bringing a
# ---------------------------------------------------------------- list in
#
# A pharmacy arriving on this system has its patients somewhere already: the
# system it is leaving, a spreadsheet a receptionist has kept for nine years,
# or a scheme's membership file. Typing four thousand of them in is not a
# migration plan, it is a reason to stay where they are.
#
# TWO PHASES, THE SAME AS STOCK.
#
# `apply=false` reads the file and says what WOULD happen, row by row, and
# writes nothing. `apply=true` does it. A bulk write nobody can preview is one
# nobody dares run, and the preview is most of the value: it is where somebody
# discovers that column D is a date in American order.

def _rows_from(raw: bytes, filename: str) -> list[dict]:
    """The uploaded file as dictionaries, whatever shape it arrived in."""
    import csv as _csv
    import io as _io

    from ..services import spreadsheet

    text, _sheet, _n = spreadsheet.read_any(raw, filename or "")
    reader = _csv.DictReader(_io.StringIO(text))
    return [{(k or "").strip().lower().replace(" ", "_"): (v or "").strip()
             for k, v in row.items()} for row in reader]


#: What a column may be called in somebody else's system. The left is ours.
ALIASES = {
    "last_name": ("last_name", "surname", "lastname", "family_name"),
    "first_name": ("first_name", "firstname", "given_name", "name", "forename"),
    "id_number": ("id_number", "id", "national_id", "identity_number"),
    "date_of_birth": ("date_of_birth", "dob", "birthday", "birth_date"),
    "phone": ("phone", "mobile", "cell", "telephone", "contact"),
    "email": ("email", "e_mail", "email_address"),
    "address": ("address", "street", "residential_address"),
    "medical_aid": ("medical_aid", "scheme", "funder", "medical_scheme"),
    "medical_aid_number": ("medical_aid_number", "member_number", "membership_number"),
    "dependent_code": ("dependent_code", "dependant_code", "suffix"),
    "allergies": ("allergies", "allergy"),
    "chronic_conditions": ("chronic_conditions", "chronic", "conditions"),
}


def _pick(row: dict, field: str) -> str:
    for name in ALIASES[field]:
        if row.get(name):
            return row[name]
    return ""


@router.post("/patients/import")
async def import_patients(
    file: UploadFile = File(...),
    apply: bool = Form(default=False),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Read a list of patients, say what would happen, and on request do it."""
    raw = await file.read()
    try:
        rows = _rows_from(raw, file.filename or "")
    except Exception as exc:
        raise HTTPException(400, f"That file could not be read: {exc}") from exc
    if not rows:
        raise HTTPException(400, "That file has no rows in it.")

    aids = {a.name.strip().lower(): a for a in db.query(MedicalAid).all()}
    plan: list[dict] = []
    made = 0

    for n, row in enumerate(rows, start=2):   # 2: row 1 is the header
        last = _pick(row, "last_name")
        first = _pick(row, "first_name")
        ident = _pick(row, "id_number")

        if not last and not first:
            plan.append({"row": n, "what": "skipped", "who": "",
                         "why": "No name in this row."})
            continue

        # The identity number is the only thing in a pharmacy's data that is
        # meant to be unique to a person, so it is what a second import is
        # matched on. Without one, a row is taken at face value: guessing that
        # two Tendai Moyos are the same person is a worse mistake than two
        # records somebody can merge.
        existing = (db.query(Patient).filter(Patient.id_number == ident).first()
                    if ident else None)
        who = f"{first} {last}".strip()
        if existing:
            plan.append({"row": n, "what": "already on file", "who": who,
                         "why": f"{ident} is {existing.first_name} "
                                f"{existing.last_name} already."})
            continue

        # A row with no identity number cannot be checked against what is
        # already here, so importing the same file twice would make a second
        # copy of this person. Said in the preview, where somebody can still
        # do something about it, rather than discovered afterwards in a list
        # with two of everybody.
        unchecked = not ident
        said = ["No identity number, so this one cannot be checked against the "
                "list. Importing this file again would add them a second time."
                ] if unchecked else []

        # THE DATE IS READ DURING THE PREVIEW, NOT ONLY WHEN WRITING.
        #
        # It used to be parsed inside the `if apply` below, so a date the
        # parser refused was dropped and the preview — the one screen whose
        # job is to say what WOULD happen — never mentioned it. Somebody
        # imported four thousand patients, three hundred of them arrived with
        # no date of birth, and nothing anywhere had said so.
        born, why_not = _a_date(_pick(row, "date_of_birth"))
        if why_not:
            said.append(why_not)

        plan.append({"row": n, "what": "new patient", "who": who,
                     "why": " ".join(said),
                     # Kept apart from the sentence, because the count above is
                     # about duplicates and the sentence now carries dates too.
                     "unchecked": unchecked,
                     "no_date": bool(why_not)})
        if apply:
            aid = aids.get(_pick(row, "medical_aid").strip().lower())
            db.add(Patient(
                first_name=first, last_name=last, id_number=ident,
                date_of_birth=born, phone=_pick(row, "phone"),
                email=_pick(row, "email"), address=_pick(row, "address"),
                allergies=_pick(row, "allergies"),
                chronic_conditions=_pick(row, "chronic_conditions"),
                medical_aid_id=aid.id if aid else None,
                medical_aid_number=_pick(row, "medical_aid_number"),
                dependent_code=_pick(row, "dependent_code") or "00",
            ))
            made += 1

    if apply:
        db.commit()
        log.info("Imported %s patient(s) from %s", made, file.filename)

    return {
        "applied": apply,
        "rows": len(rows),
        "new": sum(1 for p in plan if p["what"] == "new patient"),
        "already": sum(1 for p in plan if p["what"] == "already on file"),
        "skipped": sum(1 for p in plan if p["what"] == "skipped"),
        "unchecked": sum(1 for p in plan if p.get("unchecked")),
        # Rows that will arrive without a date of birth because the one in the
        # file could not be read. Counted separately: it is a different problem
        # with a different fix, and both are worth knowing before pressing.
        "no_date": sum(1 for p in plan if p.get("no_date")),
        # The whole plan, not a sample. Somebody about to write four thousand
        # records is entitled to read all four thousand lines first.
        "plan": plan,
    }


def _a_date(said: str) -> tuple[object, str]:
    """A date written however the other system wrote it, and what was refused.

    Returns the date, or None and a sentence saying why not. The sentence is
    the point: the first version of this returned None on its own, so a date it
    could not read was dropped in silence — in a preview whose entire job is to
    say what WOULD happen. A record arriving with no date of birth, and nothing
    anywhere saying one was thrown away, is the worst of the three outcomes.

    WHAT IT REFUSES, AND WHAT IT STOPPED REFUSING.

    03/04/1990 is refused, because it is April in one country and March in
    another and a date of birth six months out is worse than a blank one: a
    blank is asked about and a wrong one is trusted.

    25/12/1985 is NOT refused. The first version refused it too, which was
    over-refusal dressed up as caution: twenty-five cannot be a month, so
    there is only one reading, and a pharmacy in Harare writes most of its
    dates that way. Refusing those would have quietly dropped the date of
    birth on the majority of every list imported here.

    A two-digit year is refused. '65 is 1965 to a person and 2065 to a
    computer, and the computer cannot be told which by looking.
    """
    # What a spreadsheet hands back when the cell held a real date. openpyxl
    # gives a datetime, and stringifying that to re-parse it is how a perfectly
    # good date becomes a refused one. Checked before anything is stripped,
    # because a datetime has nothing to strip.
    if isinstance(said, datetime):
        return said.date(), ""
    if isinstance(said, date):
        return said, ""

    said = (said or "").strip()
    if not said:
        return None, ""

    # No two-figure-year shapes here on purpose: `%d %b %y` reads "01 Jan 65"
    # as 2065, which is the guess this function exists to refuse.
    for shape in ("%Y-%m-%d", "%d %b %Y", "%d %B %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(said, shape).date(), ""
        except ValueError:
            continue

    parts = re.split(r"[/.\-\s]+", said.strip())
    if len(parts) == 3 and all(p.isdigit() for p in parts):
        a, b, c = (int(p) for p in parts)
        if len(parts[0]) == 4:                      # 1985/12/25, unambiguous
            year, first, second = a, b, c
        elif len(parts[2]) == 4:
            year, first, second = c, a, b
        else:
            return None, (f"\"{said}\" has a two-figure year, which is 1965 to "
                          f"a person and 2065 to a computer. Written with four "
                          f"figures it reads straight in.")
        if len(parts[0]) == 4:
            day, month = second, first
        elif first > 12 and second <= 12:
            day, month = first, second              # 25/12 can only be d/m
        elif second > 12 and first <= 12:
            day, month = second, first              # 12/25 can only be m/d
        elif first == second:
            day, month = first, second              # 03/03 reads the same way
        else:
            # THE ADVICE MUST NOT TAKE THE SIDE THE CHECK REFUSES TO TAKE.
            #
            # This used to end "Written as 1990-03-04 it reads straight in",
            # built by putting the two figures back in the order they arrived.
            # For 03/04/1990 that names the fourth of March — which is the m/d
            # reading, chosen silently, by the very function whose whole
            # purpose is to refuse to choose. Somebody following that advice
            # would have written down a date six months out and believed the
            # software had checked it.
            #
            # So the sentence teaches the shape and says what the shape means,
            # and leaves the day to the person who has the file.
            return None, (f"\"{said}\" could be either day and month order, so "
                          f"it has been left blank rather than guessed at. "
                          f"Year, then month, then day is read the same way "
                          f"everywhere: {year}-04-03 is the third of April.")
        try:
            return date(year, month, day), ""
        except ValueError:
            return None, f"\"{said}\" is not a date that exists."

    return None, (f"\"{said}\" could not be read as a date. Year, month and day "
                  f"separated by hyphens is understood everywhere.")


@router.post("/patients/from-a-card", response_model=schemas.PatientOut)
def add_the_person_on_this_card(medical_aid_id: int = Body(...),
                                member_number: str = Body(...),
                                dependent_code: str = Body(default=""),
                                db: Session = Depends(get_db),
                                user: User = Depends(get_current_user)):
    """Create a patient from what their medical aid says about the card.

        "once we select the patient, we now have them in our database as
         well ... there will be no more need for adding the name and all
         that stuff"

    WHY THIS IS WORTH MORE THAN THE TYPING IT SAVES. The record is born with
    the FUNDER'S OWN SPELLING of the name, their date of birth, their
    national identity number and the dependant code they know the member
    under. Every one of those is a thing a claim is adjudicated against, and
    a typed one is a thing that can disagree. The patient whose evening this
    feature came out of was saved as the surname first with a doubled
    letter, and every lookup for her was refused on our own side for weeks.

    THE FUNDER IS ASKED HERE, NOT TRUSTED FROM THE CLIENT. The browser has
    just displayed an answer and could simply post it back, which would be
    one fewer call - and would also let anything holding a session write any
    name, date of birth and identity number it liked into the register. So
    the question is put again from the server and the record is built from
    the reply. One call, at the moment somebody taps Add.

    IT REFUSES RATHER THAN DUPLICATE. `already_on_this_card` widens the
    membership number on both sides, so a patient on file as
    "2015582351-00" is found when this is called with "2015582351-01" and
    the existing record is returned instead of a second one being made.
    """
    from ..services import member_identify, patient_on_a_card

    number = (member_number or "").strip()
    if not number:
        raise HTTPException(status_code=400,
                            detail="A membership number is needed.")
    scheme = db.get(MedicalAid, medical_aid_id)
    if scheme is None:
        raise HTTPException(status_code=404, detail="No such medical aid.")

    # ALREADY HERE? THEN THIS IS NOT AN ADD. Returned rather than refused,
    # because the counter's intent - "put this person on the script" - is
    # satisfied by the record that already exists, and an error here would
    # send them hunting for a patient the search had just told them was
    # absent.
    # THE SAME CARD AND THE SAME SUFFIX. Without the code this hands back
    # the father when the daughter is being added - one membership, three
    # people, and the search above deliberately shows all of them.
    held = patient_on_a_card.already_on_this_card(
        db, number, dependent_code=(dependent_code or "").strip() or "00")
    if held:
        log.info("from-a-card: %s is already patient %s",
                 number[:4] + "…", held[0].id)
        return held[0]

    try:
        said = member_identify.who_is_on_this_card(
            db, scheme_id=medical_aid_id, member_number=number,
            dependent_code=(dependent_code or "").strip())
    except member_identify.CannotIdentify as cannot:
        raise HTTPException(status_code=400, detail=str(cannot)) from cannot

    code = str((dependent_code or "").strip() or said.get("matched") or "")
    mine: dict = {}
    for one in (said.get("found") or []):
        if code and str(one.get("code") or "") != code:
            continue
        mine = dict(one.get("they_know") or {})
        break
    if not mine and len(said.get("found") or []) == 1:
        mine = dict((said["found"][0].get("they_know")) or {})

    first = str(mine.get("first_name") or "").strip()
    last = str(mine.get("last_name") or "").strip()
    if not (first and last):
        # AN UNFINISHED SEARCH IS NOT A VERDICT ON A PERSON.
        #
        # This refused with whatever sentence the search had produced, and
        # when the search had run out of budget with dependant codes unasked
        # that sentence described the people it HAD found as though they were
        # the family. So a counter who had just seen somebody listed pressed
        # Add and was told the funder has nobody - about a member whose cover
        # is live, whom the previous search had named. The walk ran shorter
        # the second time because their platform was answering slowly, which
        # is nothing to do with the card.
        #
        # So the two are told apart: they were ASKED and said nobody, or we
        # never finished asking. Only the first is an answer.
        if not said.get("complete", True):
            raise HTTPException(
                status_code=503,
                detail=(f"{scheme.name} are answering slowly and the search "
                        f"did not finish, so this is not an answer about "
                        f"this person. Nothing has been added - press Add "
                        f"again in a moment."))
        # THEY ANSWERED ABOUT NOBODY, OR ABOUT SEVERAL AND NOBODY SAID
        # WHICH. Either way there is no person to create, and inventing one
        # from a membership number is how a card ends up with a patient
        # called after the number on it.
        raise HTTPException(
            status_code=400,
            detail=(said.get("said")
                    or f"{scheme.name} did not name anybody on that "
                       f"membership, so there is nobody to add."))

    # WHERE THIS CARD BELONGS, which is not always the row that was tapped.
    #
    # Reported as "its still picking a funder with the wrong currency". The
    # counter taps a row by its name - and on this register a row called
    # "… ZWG" routinely holds memberships the funder places on a US dollar
    # fund of the same society. Everything downstream was already right:
    # `named_fund` routes on the fund, `currency.for_a_patient` prices on
    # it. The RECORD was filed under the guess, so every screen naming the
    # medical aid contradicted the money.
    #
    # The funder has now named the fund, so the row carrying that fund is
    # a better answer than the one tapped before anybody asked. Only where
    # EXACTLY ONE row carries it: two is a decision about how this pharmacy
    # keeps its register, and the counter is asked rather than overruled.
    # See `member_identify.aids_carrying`.
    filed_under = medical_aid_id
    named = str(said.get("fund_code") or "").strip().upper()
    if named:
        candidates = member_identify.aids_carrying(db, named)
        if len(candidates) == 1 and candidates[0].id != medical_aid_id:
            filed_under = candidates[0].id
            log.info("from-a-card: filing under %s (#%s), which carries %s, "
                     "rather than the row asked (#%s)",
                     candidates[0].name, filed_under, named, medical_aid_id)

    patient = Patient(
        first_name=first, last_name=last,
        id_number=str(mine.get("id_number") or "").strip(),
        # THE DATE READER IS THE ONE ABOVE, AND THERE IS ONLY ONE.
        #
        # This line used to call a second function of the same name,
        # defined at the foot of this module. Python rebinds a repeated
        # top-level def in silence, so the short one won and the long one
        # above ceased to exist - which broke the patient import preview,
        # whose caller unpacks the sentence this one returns.
        #
        # The funder answers an ISO date (member_standing reads the same
        # field with date.fromisoformat), so the reader above takes it
        # unchanged. It refuses an ambiguous day/month order rather than
        # guessing at a date of birth, and [0] is the date because there is
        # nobody standing here to read the refusal to.
        date_of_birth=_a_date(mine.get("date_of_birth"))[0],
        phone=str(mine.get("phone") or "").strip(),
        email=str(mine.get("email") or "").strip(),
        # AND WHERE THEY LIVE. Spec 2.5 gives every beneficiary an address
        # list and 2.7 its parts; nothing read it until now, so this was the
        # one box on the patient form that the funder could fill and we
        # still asked a counter to type. `_address` flattens their HOME
        # entry to the single line this record keeps.
        address=str(mine.get("address") or "").strip(),
        medical_aid_id=filed_under,
        medical_aid_number=number,
        dependent_code=code or "00",
        # THE FUND THEY NAMED, KEPT AT BIRTH. `route_in` prefers this over
        # anything this side works out, so a patient created here claims,
        # prices and prints against the right fund from their first script
        # rather than from their first fingerprint.
        funder_fund_code=str(said.get("fund_code") or "").strip().upper(),
        funder_fund_seen_at=datetime.utcnow(),
    )
    db.add(patient)
    db.commit()
    db.refresh(patient)
    log.info("from-a-card: added patient %s on %s from the funder's answer",
             patient.id, scheme.name)
    return patient


@router.post("/medical-aids", response_model=schemas.MedicalAidOut)
def create_medical_aid(body: dict = Body(...),
                       db: Session = Depends(get_db),
                       user: User = Depends(auth.requires("claims.submit"))):
    """Add a scheme that is not on the list yet, from where it is needed.

    WHY THIS EXISTS AT ALL. There was no way to add a scheme. The list is
    whatever came across from the system before, so the first time a funder
    the pharmacy has never billed sends a remittance advice, the person
    importing it has a document in their hand, a funder box that will not
    accept the name, and no screen anywhere that will take it. The honest
    thing they do next is type the nearest wrong scheme, and the advice is
    then filed against the wrong funder for ever.

    Asked for: "some of the fields like funder should just have a dropdown
    to select the funder since we have them all, but if we don't I think
    there can be a JIT adding functionality with a dropdown search and a
    not found add."

    `claims.submit` and not `scheme.edit`: adding a name to a list is not
    the same act as changing a scheme's LEVY, which reprices every future
    claim and is behind a step-up for that reason. Whoever may send a claim
    to a funder may name one.

    THE CODE IS DERIVED WHERE IT IS NOT GIVEN, because `scheme_code` is NOT
    NULL and nobody importing an advice at nine in the morning knows what
    this pharmacy's convention for it is. Upper case, spaces to underscores,
    which is the shape of every code already in the table.
    """
    name = str(body.get("name") or "").strip()
    if not name:
        raise HTTPException(400, "Give the scheme a name.")
    code = (str(body.get("scheme_code") or "").strip()
            or re.sub(r"[^A-Z0-9]+", "_", name.upper()).strip("_"))[:20]
    clash = (db.query(MedicalAid)
             .filter(func.lower(MedicalAid.name) == name.lower()).first())
    if clash is not None:
        # NOT AN ERROR. Two people importing two advices from the same new
        # funder within a minute of each other is ordinary, and the second
        # one wants the row rather than a refusal.
        return clash
    aid = MedicalAid(name=name, scheme_code=code)
    db.add(aid)
    db.commit()
    db.refresh(aid)
    audit.note(db, user, f"Added the scheme {name} ({code})")
    db.commit()
    return aid
