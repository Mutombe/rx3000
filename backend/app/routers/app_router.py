"""The patient app's own API. One account, several pharmacies, no staff session.

WHY A ROUTER OF ITS OWN

Everything else in this folder answers a member of staff with a pharmacy
behind them, or a portal link that already names its subject. This answers a
person holding a phone who has not said which pharmacy they mean, and may mean
several. It therefore has its own dependency, `current_account`, which has
nothing to do with `get_current_user` and grants nothing a staff session
grants. Keeping the two apart is deliberate: a bug in one must not be a way
into the other.

WHAT DOES NOT HAPPEN HERE

No query in this file widens the tenant filter, and none reads a patient
directly. Everything about a patient goes through `services/patient_app.py`,
which loops one pharmacy at a time. See that module's note; it is the whole
safety argument and this router is only its front door.

SAYING NOTHING ABOUT WHO EXISTS

`POST /otp` answers the same way whatever is typed. A number nobody has ever
heard of, a number on three pharmacies' books and a number that is locked out
are indistinguishable from the outside, because the alternative turns the
sign in screen into a way of asking whether a given person uses a pharmacy.
The person who actually holds the handset learns the difference from the
message, or from its absence.
"""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Branch, PatientAccount, Pharmacy
from ..services import (app_otp, messaging, patient_app, patient_messages,
                        phone_number, push, repeat_requests)
from ..services import portal_tokens
from .. import tenancy

router = APIRouter(prefix="/api/app", tags=["patient app"])

#: How long a signed-in app session lasts. Longer than a portal link, because
#: this is an installed app a person expects to stay signed in to, and shorter
#: than forever because a lost handset should stop working by itself.
SESSION_TTL = 30 * 24 * 3600
KIND = "app"


# --------------------------------------------------------------------- bodies
class PhoneIn(BaseModel):
    phone: str


class CodeIn(BaseModel):
    phone: str
    code: str


class ClaimIn(BaseModel):
    pharmacy_id: int


class NameIn(BaseModel):
    display_name: str


class HandsetIn(BaseModel):
    token: str
    platform: str = ""


class SayIn(BaseModel):
    pharmacy_id: int
    body: str = ""


class ProposeIn(BaseModel):
    pharmacy_id: int
    field: str
    value: str
    body: str = ""


class RateIn(BaseModel):
    pharmacy_id: int
    ids: list[int] = []
    rating: int
    note: str = ""


class AskIn(BaseModel):
    pharmacy_id: int
    item_id: int
    want: str = "collect"
    deliver_to: str = ""
    note: str = ""


# ----------------------------------------------------------------- the session
def current_account(
    authorization: str = Header(default=""),
    db: Session = Depends(get_db),
) -> PatientAccount:
    """The account behind an app session, or 401.

    Deliberately not `get_current_user`. An app token is minted by proving a
    handset and can reach exactly one thing: the links that account has made.
    """
    token = ""
    if authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    if not token:
        raise HTTPException(status_code=401, detail="Sign in first.")
    try:
        account_id = portal_tokens.read(token, expect=KIND)
    except Exception:                                      # noqa: BLE001
        raise HTTPException(status_code=401,
                            detail="Please sign in again.") from None
    account = db.get(PatientAccount, account_id)
    if account is None or not account.usable:
        raise HTTPException(status_code=401, detail="Please sign in again.")
    return account


# --------------------------------------------------------------- signing in
@router.post("/otp")
def request_code(body: PhoneIn, db: Session = Depends(get_db)) -> dict:
    """Text a code to a handset. Answers the same way whatever is typed.

    The only refusal it will admit to is a number that is not a Zimbabwean
    mobile at all, because that is a typing mistake the person needs told
    about rather than a fact about anybody.
    """
    try:
        number = phone_number.normalise(body.phone)
    except phone_number.NotAPhoneNumber as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None

    account = patient_app.account_for(db, number)
    try:
        code = app_otp.issue(db, account)
    except app_otp.OtpError:
        # Locked out, or asking again too soon. Not said out loud: see the
        # module note on what the sign in screen must not become.
        return {"sent": True}

    messaging.send_sms(
        number,
        f"{code} is your RX5000 code. It lasts "
        f"{app_otp.TTL_MINUTES} minutes. If you did not ask for it, ignore "
        f"this message.")
    return {"sent": True}


@router.post("/session")
def sign_in(body: CodeIn, db: Session = Depends(get_db)) -> dict:
    """Prove the handset and get a session."""
    try:
        number = phone_number.normalise(body.phone)
    except phone_number.NotAPhoneNumber as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None

    account = (db.query(PatientAccount)
               .filter(PatientAccount.phone == number).first())
    if account is None:
        # No account means no code was ever issued for this number. Worded as
        # the code being wrong, which from the typist's side it is.
        raise HTTPException(status_code=400,
                            detail="That code is not right. Ask for a new one.")
    try:
        app_otp.check(db, account, body.code)
    except app_otp.OtpError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None

    return {
        "token": portal_tokens.issue(kind=KIND, subject_id=account.id,
                                     ttl=SESSION_TTL),
        "account": {"phone": account.phone,
                    "display_name": account.display_name or ""},
        "linked": len(patient_app.live_links(db, account)),
    }


@router.post("/me/name")
def set_name(body: NameIn, account: PatientAccount = Depends(current_account),
             db: Session = Depends(get_db)) -> dict:
    """What the app calls them. Not their name on any pharmacy's record."""
    account.display_name = (body.display_name or "").strip()[:120]
    db.commit()
    return {"display_name": account.display_name}


# ------------------------------------------------------------- the pharmacies
def a_door(branch: Branch) -> bool:
    """Whether this branch is somewhere a patient could actually be sent.

    One named test rather than a filter inside the query, for two reasons.
    It is the rule the directory is built on and it deserves a name; and a
    guard can replace it, which a WHERE clause compiled into a route cannot
    be. qa/the-app-lists-only-real-pharmacies.py does exactly that.
    """
    return bool(branch.active and (branch.address or "").strip())


@router.get("/pharmacies")
def directory(db: Session = Depends(get_db)) -> dict:
    """Every pharmacy on the system, with its branches and where they are.

    Public, and it carries nothing about any patient. This is a shop list: the
    same facts a pharmacy puts on its own door. `Branch.latitude` and
    `longitude` are already here because head office pins them for its map,
    which is what lets the app offer "the branch nearest you" without anybody
    typing a thing.

    ONLY PHARMACIES SOMEBODY COULD WALK INTO.

    The estate is not only shops. It carries demonstration tenants, which are
    renamed and deactivated when a demo is abandoned, and fixtures left by
    guards. Listed to a patient they read as pharmacies: the first version of
    this screen offered "RX5000 Demonstration Pharmacy (abandoned 2026-09-20
    1704)" and "Leak Sweep (test fixture)" among the real ones, which is how a
    product looks unfinished to the only people who see it.

    So a pharmacy appears here if it is active and has at least one active
    branch WITH AN ADDRESS. The address is the test that works, and it is the
    directory's own question rather than a trick: this screen exists to tell
    somebody where to go, and a branch nobody can be sent to is not an entry.

    Measured against the real estate before choosing it. Every fixture and
    every demonstration tenant has no address on any branch; both actual
    pharmacies have one. The obvious alternative, a registration number, was
    wrong: the client's own pharmacy has not filled one in, so it would have
    hidden the one customer and kept nothing out.
    """
    with tenancy.unscoped():
        shops = (db.query(Pharmacy)
                 .filter(Pharmacy.active.is_(True),
                         # A prospect's practice shop is not somewhere a
                         # patient collects medicine. Asked of the row rather
                         # than worked out from the name, which demo_tenant
                         # rewrites when a demo ends.
                         Pharmacy.is_demo.isnot(True)).all())
        branches = [b for b in db.query(Branch).all() if a_door(b)]

    by_shop: dict[int, list] = {}
    for branch in branches:
        by_shop.setdefault(branch.pharmacy_id, []).append({
            "id": branch.id,
            "name": branch.name,
            "address": branch.address or "",
            "city": branch.city or "",
            "phone": branch.phone or "",
            "latitude": branch.latitude,
            "longitude": branch.longitude,
        })
    return {"pharmacies": [
        {"id": shop.id, "name": shop.name,
         "branches": by_shop.get(shop.id, [])}
        for shop in sorted(shops, key=lambda s: (s.name or "").lower())
        # No branch anybody could be sent to, no entry. See the note above.
        if by_shop.get(shop.id)
    ]}


@router.get("/pharmacies/holding")
def holding(account: PatientAccount = Depends(current_account),
            db: Session = Depends(get_db)) -> dict:
    """Which pharmacies have this handset on a patient record."""
    return {"pharmacies": patient_app.pharmacies_holding(db, account)}


# -------------------------------------------------------------- the links
@router.get("/links")
def links(account: PatientAccount = Depends(current_account),
          db: Session = Depends(get_db)) -> dict:
    out = []
    for link in patient_app.live_links(db, account):
        with tenancy.unscoped():
            shop = db.get(Pharmacy, link.pharmacy_id)
        out.append({"id": link.id, "pharmacy_id": link.pharmacy_id,
                    "pharmacy": shop.name if shop else "a pharmacy",
                    "proved_by": link.proved_by, "linked_at": link.linked_at})
    return {"links": out}


@router.post("/links")
def add_link(body: ClaimIn, account: PatientAccount = Depends(current_account),
             db: Session = Depends(get_db)) -> dict:
    """Link this account to its record at one pharmacy."""
    try:
        made = patient_app.claim(db, account, body.pharmacy_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from None
    if not made:
        raise HTTPException(
            status_code=404,
            detail="That pharmacy does not have this number on a patient "
                   "record. Ask them to add it, and then try again.")
    return {"linked": made}


@router.delete("/links/{link_id}")
def drop_link(link_id: int,
              account: PatientAccount = Depends(current_account),
              db: Session = Depends(get_db)) -> dict:
    if not patient_app.revoke(db, account, link_id):
        raise HTTPException(status_code=404, detail="No such link.")
    return {"revoked": True}


# ------------------------------------------------------------ what they came for
@router.get("/me")
def me(account: PatientAccount = Depends(current_account),
       db: Session = Depends(get_db)) -> dict:
    """Every linked pharmacy's record of this person.

    A loop over links, one pharmacy at a time, through the same function the
    web portal uses. See services/patient_app.py.
    """
    account.last_seen_at = datetime.utcnow()
    db.commit()
    return patient_app.everything(db, account)


# ---------------------------------------------------------------- being told
@router.post("/push")
def remember_handset(body: HandsetIn,
                     account: PatientAccount = Depends(current_account),
                     db: Session = Depends(get_db)) -> dict:
    """This handset would like to be told when something is waiting.

    What it will be told is fixed in services/push.NOTICES and never names a
    medicine: a notification is read off a locked screen by whoever is nearby.
    """
    token = (body.token or "").strip()
    if not token.startswith("ExponentPushToken"):
        raise HTTPException(status_code=400, detail="That is not a push token.")
    push.register(db, kind="account", subject_id=account.id, token=token,
                  platform=body.platform)
    return {"registered": True}


@router.delete("/push")
def forget_handset(body: HandsetIn,
                   account: PatientAccount = Depends(current_account),
                   db: Session = Depends(get_db)) -> dict:
    """Turning notifications off, or signing out on this handset."""
    return {"forgotten": push.forget(db, (body.token or "").strip())}


# ------------------------------------------------------- asking for a repeat
def _link_at(db: Session, account: PatientAccount, pharmacy_id: int):
    """The account's live link to one pharmacy, or 404.

    Every repeat endpoint takes the link rather than the pharmacy id, so that
    "is this account allowed to touch this pharmacy's books" is answered once,
    here, instead of at four call sites.
    """
    for link in patient_app.live_links(db, account):
        if link.pharmacy_id == pharmacy_id:
            return link
    raise HTTPException(status_code=404,
                        detail="You have not added that pharmacy.")


@router.post("/repeats")
def ask_for_a_repeat(body: AskIn,
                     account: PatientAccount = Depends(current_account),
                     db: Session = Depends(get_db)) -> dict:
    """Ask the pharmacy for one more of something already on a script.

    Writes a request and nothing else. No repeat is counted and no stock
    moves; a pharmacist reads it and dispenses in the ordinary way. See
    services/repeat_requests.py.
    """
    link = _link_at(db, account, body.pharmacy_id)
    tenancy.set_current_pharmacy(link.pharmacy_id)
    tenancy.stamp(db)
    try:
        row = repeat_requests.ask(
            db, link=link, item_id=body.item_id, want=body.want,
            deliver_to=body.deliver_to, note=body.note)
    except repeat_requests.CannotAsk as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    return {"request": repeat_requests._said(row)}


@router.get("/repeats")
def my_repeats(account: PatientAccount = Depends(current_account),
               db: Session = Depends(get_db)) -> dict:
    """Everything this account has asked for, at every pharmacy it has added."""
    before = tenancy.current_pharmacy_id()
    out = []
    try:
        for link in patient_app.live_links(db, account):
            tenancy.set_current_pharmacy(link.pharmacy_id)
            name = patient_app._shop_name(db, link.pharmacy_id)
            for said in repeat_requests.mine(db, link=link):
                out.append({**said, "pharmacy": name,
                            "pharmacy_id": link.pharmacy_id})
    finally:
        tenancy.set_current_pharmacy(before)
    out.sort(key=lambda r: r["asked_at"], reverse=True)
    return {"requests": out}


@router.delete("/repeats/{request_id}")
def unask(request_id: int, pharmacy_id: int,
          account: PatientAccount = Depends(current_account),
          db: Session = Depends(get_db)) -> dict:
    """Changing their mind, which they are allowed to do until it is answered."""
    link = _link_at(db, account, pharmacy_id)
    tenancy.set_current_pharmacy(link.pharmacy_id)
    if not repeat_requests.cancel(db, link=link, request_id=request_id):
        raise HTTPException(
            status_code=404,
            detail="That request has already been answered.")
    return {"cancelled": True}


# ------------------------------------------------- saying something to the shop
@router.post("/messages")
def say_something(body: SayIn,
                  account: PatientAccount = Depends(current_account),
                  db: Session = Depends(get_db)) -> dict:
    """A question for the pharmacy.

    A message to a shop, read when the shop is open. Not an emergency line,
    and the app says so where it is written rather than in terms nobody reads.
    """
    link = _link_at(db, account, body.pharmacy_id)
    tenancy.set_current_pharmacy(link.pharmacy_id)
    tenancy.stamp(db)
    try:
        row = patient_messages.ask(db, link=link, body=body.body)
    except patient_messages.CannotSay as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    return {"message": patient_messages._said(row)}


@router.post("/details")
def propose_a_correction(body: ProposeIn,
                         account: PatientAccount = Depends(current_account),
                         db: Session = Depends(get_db)) -> dict:
    """Tell the pharmacy something on their record is wrong.

    Nothing changes here. The patient proposes and a person at the pharmacy
    applies; see services/patient_messages.py for why a handset does not edit
    a clinical record.
    """
    link = _link_at(db, account, body.pharmacy_id)
    tenancy.set_current_pharmacy(link.pharmacy_id)
    tenancy.stamp(db)
    try:
        row = patient_messages.propose(db, link=link, field=body.field,
                                       value=body.value, body=body.body)
    except patient_messages.CannotSay as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    return {"message": patient_messages._said(row)}


@router.get("/messages")
def my_messages(account: PatientAccount = Depends(current_account),
                db: Session = Depends(get_db)) -> dict:
    before = tenancy.current_pharmacy_id()
    out = []
    try:
        for link in patient_app.live_links(db, account):
            tenancy.set_current_pharmacy(link.pharmacy_id)
            name = patient_app._shop_name(db, link.pharmacy_id)
            for said in patient_messages.mine(db, link=link):
                out.append({**said, "pharmacy": name,
                            "pharmacy_id": link.pharmacy_id})
    finally:
        tenancy.set_current_pharmacy(before)
    out.sort(key=lambda r: r["asked_at"], reverse=True)
    return {"messages": out}


@router.delete("/messages/{message_id}")
def unsay(message_id: int, pharmacy_id: int,
          account: PatientAccount = Depends(current_account),
          db: Session = Depends(get_db)) -> dict:
    link = _link_at(db, account, pharmacy_id)
    tenancy.set_current_pharmacy(link.pharmacy_id)
    if not patient_messages.withdraw(db, link=link, message_id=message_id):
        raise HTTPException(status_code=404,
                            detail="That has already been answered.")
    return {"withdrawn": True}


# --------------------------------------------------------------- what they thought
@router.post("/rate")
def rate(body: RateIn, account: PatientAccount = Depends(current_account),
         db: Session = Depends(get_db)) -> dict:
    """A rating, against one handover rather than one medicine.

    The ids come from the handset, so they are checked against THIS patient's
    own dispensings rather than trusted. Same rule the web portal's review
    endpoint follows, and for the same reason.
    """
    from ..models import Dispensing, Prescription, PrescriptionItem

    if not 1 <= body.rating <= 5:
        raise HTTPException(status_code=400, detail="Give it one to five.")
    link = _link_at(db, account, body.pharmacy_id)
    tenancy.set_current_pharmacy(link.pharmacy_id)
    tenancy.stamp(db)

    rows = (db.query(Dispensing)
            .join(PrescriptionItem,
                  PrescriptionItem.id == Dispensing.prescription_item_id)
            .join(Prescription,
                  Prescription.id == PrescriptionItem.prescription_id)
            .filter(Dispensing.id.in_(body.ids or []),
                    Prescription.patient_id == link.patient_id).all())
    if not rows:
        raise HTTPException(status_code=404,
                            detail="There is nothing there to rate.")
    for row in rows:
        row.rating = body.rating
        row.review_note = (body.note or "").strip()[:400]
        row.reviewed_at = datetime.utcnow()
    db.commit()
    return {"rated": len(rows)}
