from datetime import datetime

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session, selectinload

from .. import schemas
from ..auth import get_current_user
from ..database import get_db
from ..services import paging
from sqlalchemy import func

from ..models import Patient, Product, RegisterEntry
from .periods_router import require_step_up

router = APIRouter(prefix="/api/register", tags=["schedule-register"], dependencies=[Depends(get_current_user)])


def _entries(db: Session):
    """The register, with the three names each line is read by.

    Every row names a medicine, a patient and a prescriber, and each was being
    fetched one at a time as the response was built: three hundred rows became
    nine hundred separate queries. On a database in the same building that is
    slow; on a hosted one it is fatal, because each of those queries costs a
    round trip. Opening the register took seventy-four seconds against the live
    database, for a query that runs in under a millisecond.

    Loaded up front instead, which is three queries for the whole page however
    many rows it holds. `selectinload` rather than a join: these are many-to-one
    and a join would repeat the whole medicine row against every entry that
    names it.
    """
    return (db.query(RegisterEntry)
            .options(selectinload(RegisterEntry.product),
                     # The patient's scheme comes with the patient. It is on
                     # PatientOut, so leaving it behind only moved the problem
                     # one level down: the register still ran a query for every
                     # distinct patient who carries a medical aid.
                     selectinload(RegisterEntry.patient).selectinload(Patient.medical_aid),
                     selectinload(RegisterEntry.doctor)))


#: WHAT A REGISTER IS KEPT FOR, in this country.
#:
#: Schedule 6 is DD - dangerous drugs, the Dangerous Drugs Act (Chapter
#: 15:02) the category is named for, and the bound book with a page per
#: drug. Schedule 5 is PP10, the Tenth Schedule: also a statutory record,
#: and a DIFFERENT one. Both were being shown in the same list, which is
#: how a pregabalin hand-over came to sit in what a pharmacist calls the DD
#: register.
#:
#: Asked for from the dispensary: "the controlled register should only have
#: DDs, dangerous drugs". So this screen is DD, and schedule 5 stays
#: reachable by asking for it - losing a legal record because it was not
#: the one being asked about would be the worse mistake.
DANGEROUS_DRUGS = 6


@router.get("/drugs")
def drugs_with_a_register(
    schedule: int = DANGEROUS_DRUGS,
    db: Session = Depends(get_db),
    _grant=Depends(require_step_up("register.view")),
):
    """The drugs that have a register page, and what each one stands at.

    THE BOOK HAS A PAGE PER DRUG. The paper register is headed "Name of
    Drug" and every line beneath it is that one substance - received,
    supplied, and the running stock on hand. A single list of every
    controlled movement in date order is a different document, and not the
    one an inspector opens.

    A product is listed whether or not it has moved: an empty page is the
    honest answer for a drug held and not yet dispensed, and leaving it out
    would make the register look like the shelf.
    """
    rows = (db.query(Product)
            .filter(Product.schedule == schedule)
            .order_by(Product.name).all())
    if not rows:
        return {"schedule": schedule, "drugs": []}

    ids = [p.id for p in rows]
    # One query for the counts and one for the last movement, rather than
    # two per drug: seventeen products is thirty-four round trips on a
    # hosted database, which is most of a second for a list this short.
    counted = dict(
        db.query(RegisterEntry.product_id, func.count(RegisterEntry.id))
        .filter(RegisterEntry.product_id.in_(ids))
        .group_by(RegisterEntry.product_id).all())
    last = dict(
        db.query(RegisterEntry.product_id, func.max(RegisterEntry.created_at))
        .filter(RegisterEntry.product_id.in_(ids))
        .group_by(RegisterEntry.product_id).all())
    return {
        "schedule": schedule,
        "drugs": [{
            "product_id": p.id,
            "name": p.name or "",
            "strength": getattr(p, "strength", "") or "",
            "stock_code": p.stock_code or "",
            # THE SHELF, NOT THE BOOK'S LAST LINE. They should agree, and
            # where they do not that is the thing worth seeing - so both
            # are sent and the screen can say so.
            "quantity_on_hand": int(p.quantity_on_hand or 0),
            "entries": int(counted.get(p.id, 0) or 0),
            "last_entry": last.get(p.id),
            # WHAT IT IS, so the list can be narrowed by it. A DD register
            # holds morphine tablets beside pethidine ampoules beside a
            # codeine syrup, and "show me the injections" is the question
            # somebody counting a controlled cupboard actually asks -
            # ampoules are counted, signed for and stored apart from
            # tablets. Sent per drug rather than worked out from the name
            # on the screen, because the name is not where this is
            # recorded and a second reading of it would drift.
            "dosage_form": (p.dosage_form or "").strip().lower(),
            "route": (getattr(p, "route", "") or "").strip().lower(),
        } for p in rows],
    }


@router.get("", response_model=list[schemas.RegisterEntryOut])
def list_entries(
    product_id: int | None = None,
    schedule: int | None = None,
    date_from: str = "",
    date_to: str = "",
    limit: int = 300,
    db: Session = Depends(get_db),
    _grant=Depends(require_step_up("register.view")),
):
    """The whole filtered register, as one list. Behind a code.

    `register.view` was registered as a protected action with its reasoning
    written out - "a legal record of who received which controlled medicine;
    access should be deliberate and attributable, not incidental to being
    logged in" - and no endpoint had ever asked for it. It appeared in the
    published catalogue and on the permissions screen, so a pharmacy could
    name who may approve it and have named nothing.

    THIS ROUTE AND NOT THE PAGED ONE, and the difference is the act rather
    than the data. `/api/register/paged` is somebody reading down the screen,
    twenty-five rows at a time; a grant is single-use, so asking here would
    mean a code for every page turn, and a control that makes the screen
    unusable is a control somebody switches off.

    This one answers with the whole filtered range in a single list, and the
    front end calls it in exactly one place: taking the register out as a
    printed document for an inspector. That is the deliberate, attributable
    act the action was written for - and the grant records who asked and who
    approved, which a page view never would.

    What this does not cover, said plainly: reading the register on screen is
    still available to whoever holds the screen. Closing that needs a longer
    grant than step-up issues, not a prompt in a different place.
    """
    query = _entries(db)
    if product_id:
        query = query.filter(RegisterEntry.product_id == product_id)
    if schedule:
        # THE BOOK A DRUG IS IN IS THE DRUG'S, NOT THE LINE'S.
        #
        # Every entry carries a copy of the schedule as it stood when the
        # line was written. Filtering on that copy strands history the
        # moment a substance is reclassified: Ritalin and the codeine
        # combinations moved from the PP10 book to the DD book, and their
        # earlier lines went on claiming schedule 5 - so the DD page showed
        # a drug with an empty page while its movements sat in the other
        # register, reachable only by asking for the book it had left.
        #
        # A drug is in ONE book, and it is the one its schedule names now.
        query = query.join(Product, Product.id == RegisterEntry.product_id) \
                     .filter(Product.schedule == schedule)
    if date_from:
        query = query.filter(RegisterEntry.created_at >= datetime.fromisoformat(date_from))
    if date_to:
        query = query.filter(RegisterEntry.created_at <= datetime.fromisoformat(date_to + "T23:59:59"))
    return query.order_by(RegisterEntry.created_at.desc()).limit(limit).all()


@router.get("/paged")
def list_entries_paged(
    product_id: int | None = None,
    schedule: int | None = None,
    date_from: str = "",
    date_to: str = "",
    page: int = 1,
    per_page: int = paging.DEFAULT_PER_PAGE,
    db: Session = Depends(get_db),
):
    """The controlled-drugs register, paged.

    This one matters more than the others. The register is a statutory record an
    inspector may ask to see, and a screen that showed 300 of 612 entries with
    no total was not an incomplete view. It was a misleading one.
    """
    query = _entries(db)
    if product_id:
        query = query.filter(RegisterEntry.product_id == product_id)
    if schedule:
        # THE BOOK A DRUG IS IN IS THE DRUG'S, NOT THE LINE'S.
        #
        # Every entry carries a copy of the schedule as it stood when the
        # line was written. Filtering on that copy strands history the
        # moment a substance is reclassified: Ritalin and the codeine
        # combinations moved from the PP10 book to the DD book, and their
        # earlier lines went on claiming schedule 5 - so the DD page showed
        # a drug with an empty page while its movements sat in the other
        # register, reachable only by asking for the book it had left.
        #
        # A drug is in ONE book, and it is the one its schedule names now.
        query = query.join(Product, Product.id == RegisterEntry.product_id) \
                     .filter(Product.schedule == schedule)
    if date_from:
        query = query.filter(RegisterEntry.created_at >= datetime.fromisoformat(date_from))
    if date_to:
        query = query.filter(RegisterEntry.created_at <= datetime.fromisoformat(date_to + "T23:59:59"))
    result = paging.page(query.order_by(RegisterEntry.created_at.desc()),
                         page=page, per_page=per_page)
    return result.envelope(
        lambda x: schemas.RegisterEntryOut.model_validate(x, from_attributes=True).model_dump()
    )
