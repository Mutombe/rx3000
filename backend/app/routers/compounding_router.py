from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session, selectinload

from .. import schemas
from ..auth import get_current_user
from ..database import get_db
from ..models import Mixture, MixtureIngredient, Product, User
from ..services import compounding

router = APIRouter(prefix="/api/compounding", tags=["compounding"],
                   dependencies=[Depends(get_current_user)])


# ---------- made up at the counter, while the patient waits ----------
@router.post("/at-the-counter/quote")
def quote_counter_mix(body: dict = Body(...), db: Session = Depends(get_db),
                      user: User = Depends(get_current_user)):
    """What it would cost and what schedule it would be — writing nothing.

    The user is named rather than discarded because the answer depends on who
    is asking: "can I make this up" is a question about the shelf in the room,
    and which room that is comes from them.
    """
    from ..services import branches as branch_svc
    from ..services import counter_mixing

    try:
        return counter_mixing.quote(db, ingredients=body.get("ingredients") or [],
                                    fee=float(body.get("fee") or 0),
                                    branch_id=branch_svc.branch_of(db, user.id))
    except counter_mixing.MixingError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/at-the-counter")
def mix_at_the_counter(body: dict = Body(...), db: Session = Depends(get_db),
                       user: User = Depends(get_current_user)):
    """Make a preparation up now: ingredients out of stock, a batch of its own.

    A pharmacist's job, or a dispenser working under one — the same people the
    schedule of the strongest ingredient would require at the counter.
    """
    from ..services import branches as _branches
    from ..services import counter_mixing
    from .. import tenancy

    if user.role not in ("pharmacist", "admin", "manager"):
        raise HTTPException(
            status_code=403,
            detail="A preparation is made up by a pharmacist, or under one.")
    try:
        return counter_mixing.make(
            db,
            name=body.get("name") or "",
            ingredients=body.get("ingredients") or [],
            user_id=user.id,
            makes=int(body.get("makes") or 1),
            unit=body.get("unit") or "",
            shelf_life_days=int(body.get("shelf_life_days") or 30),
            directions=body.get("directions") or "",
            price=float(body.get("price") or 0),
            fee=float(body.get("fee") or 0),
            # The formula, where somebody worked in strengths rather than
            # straight quantities. Empty for an ordinary mix, which then
            # behaves exactly as it did.
            target=(float(body["target"]) if body.get("target") else None),
            target_unit=body.get("target_unit") or "",
            basis=body.get("basis") or "",
            form=body.get("form") or "",
            route=body.get("route") or "",
            keep_formula=bool(body.get("keep_formula")),
            # The bench this was mixed on, not the flagged row. Same
            # fault as the till: `default_branch` is Central Avenue, so
            # every mix in the group was recorded against it.
            branch_id=_branches.standing_at(db, user),
            pharmacy_id=tenancy.current_pharmacy_id(),
        )
    except counter_mixing.MixingError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/made")
def compounding_history(limit: int = 100, q: str = "",
                        # Narrowed by what was made and where it went, which
                        # are two dimensions and not one list: "all the eye
                        # preparations" and "all the suspensions" are both
                        # reasonable questions and neither is the other.
                        form: str = "", route: str = "", state: str = "",
                        sterile: bool | None = None,
                        since: str = "", until: str = "",
                        db: Session = Depends(get_db),
                        _: User = Depends(get_current_user)):
    """What has actually been made up, most recent first.

    The formula book says what CAN be made. This says what was, by whom, from
    what, and when it expires — which is the half a pharmacy is asked about in
    an inspection and the half that had no screen.

    No response_model on purpose: the shape is a job with its ingredients
    nested, and every field here is one the screen reads.
    """
    from ..services import counter_mixing

    from ..services import preparations

    made = counter_mixing.history(
        db, limit=limit, q=q, form=form, route=route, state=state,
        sterile=sterile, since=since, until=until)
    return {
        "made": made,
        # What there is to filter BY, served with the rows so the screen does
        # not need a second call to draw its own controls.
        "forms": [f.name for f in preparations.FORMS],
        "routes": [{"name": r.name, "says": r.says, "sterile": r.sterile}
                   for r in preparations.ROUTES],
        "states": list(preparations.STATES),
    }


@router.get("/mixtures", response_model=list[schemas.MixtureOut])
def list_mixtures(q: str = "", db: Session = Depends(get_db)):
    # Each mixture's ingredients, and each ingredient's product, were read per row
    # while serialising — six queries for two formulae, and it grows with the
    # formula book. Two queries now, whatever the size.
    query = (db.query(Mixture)
             .options(selectinload(Mixture.ingredients)
                      .joinedload(MixtureIngredient.product))
             .filter(Mixture.active))
    if q:
        query = query.filter(Mixture.name.ilike(f"%{q}%"))
    return query.order_by(Mixture.name).all()


@router.post("/mixtures", response_model=schemas.MixtureOut)
def create_mixture(body: schemas.MixtureCreate, db: Session = Depends(get_db)):
    if db.query(Mixture).filter(Mixture.code == body.code.upper()).first():
        raise HTTPException(status_code=400, detail=f"Mixture {body.code} already exists")
    if not body.ingredients:
        raise HTTPException(status_code=400, detail="A preparation needs at least one ingredient")
    for ing in body.ingredients:
        if not db.get(Product, ing.product_id):
            raise HTTPException(status_code=404, detail=f"Product {ing.product_id} not found")
        if ing.quantity <= 0:
            raise HTTPException(status_code=400, detail="Ingredient quantities must be positive")

    mixture = Mixture(**{**body.model_dump(exclude={"ingredients"}), "code": body.code.upper()})
    db.add(mixture)
    db.flush()
    for ing in body.ingredients:
        db.add(MixtureIngredient(mixture_id=mixture.id, **ing.model_dump()))
    db.commit()
    db.refresh(mixture)
    return mixture


# GET /mixtures/{id} was here. The screen reads the whole list and then
# /mixtures/{id}/cost for the one it opens, so a second fetch of the same
# record answered a question nothing asked.


@router.get("/mixtures/{mixture_id}/cost")
def cost_mixture(mixture_id: int, batches: float = 1.0,
                 db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    """What it costs to make up, and whether stock allows it."""
    mixture = db.get(Mixture, mixture_id)
    if not mixture:
        raise HTTPException(status_code=404, detail="Mixture not found")
    if batches <= 0:
        raise HTTPException(status_code=400, detail="Batches must be positive")
    try:
        from ..services import branches as branch_svc
        return compounding.cost(db, mixture, batches,
                                branch_id=branch_svc.branch_of(db, user.id))
    except compounding.CompoundingError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/mixtures/{mixture_id}/prepare")
def prepare_mixture(mixture_id: int, batches: float = 1.0, reference: str = "",
                    db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Make it up, draws the ingredients from stock through the usual FEFO path."""
    mixture = db.get(Mixture, mixture_id)
    if not mixture:
        raise HTTPException(status_code=404, detail="Mixture not found")
    if batches <= 0:
        raise HTTPException(status_code=400, detail="Batches must be positive")
    try:
        from ..services import branches as branch_svc
        return compounding.prepare(
            db, mixture, user.id, batches, reference,
            branch_id=branch_svc.branch_of(db, user.id))
    except compounding.CompoundingError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/forms")
def preparation_forms():
    """Every form and route a dispensary compounds, and what each pair settles.

    Served rather than held in the screen because the basis is the thing a
    percentage is meaningless without, and a second copy of that table in
    TypeScript is a second chance for a cream to end up measured by volume.

    The combinations are built from the two dimensions rather than listed, so
    "ophthalmic suspension" is not a row somebody remembered to add — it is a
    suspension going into an eye, and it works because both halves exist.
    """
    from ..services import preparations

    return {
        "forms": [{
            "name": f.name,
            "state": f.state,
            "basis": f.basis,
            "unit": f.unit,
            "routes": list(f.routes),
            "usual_route": f.usual_route,
            "note": f.note,
        } for f in preparations.FORMS],
        "routes": [{
            "name": r.name, "says": r.says, "sterile": r.sterile,
        } for r in preparations.ROUTES],
        "states": list(preparations.STATES),
        # Every pair, named the way a pharmacist says it, for a filter to offer.
        "combinations": preparations.combinations(),
    }


@router.get("/forms/implied")
def implied_by(form: str, route: str = ""):
    """What choosing this form and route settles, in a sentence.

    One question instead of four. A cream is semisolid, weighed out, not
    sterile; asking those separately lets them disagree, and a cream measured
    by volume is not an unusual preparation, it is a mistake.
    """
    from ..services import preparations

    return preparations.implied(form, route)
