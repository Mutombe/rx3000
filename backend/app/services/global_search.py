"""One box, every record the person in front of it is allowed to see.

WHAT THERE WAS INSTEAD

Eleven search boxes, each on the screen that owns one kind of thing. To find a
patient you went to Patients; to find a script you went to Scripts; to find out
what a six-digit code was you went nowhere, because nothing listed the code
book. Which is fine for somebody who already knows which screen a thing lives
on, and that is precisely the knowledge a new dispenser does not have and a
busy one does not want to use. The question at the counter is "Moyo" or
"021186" or "RX-10428", never "which of the sixty screens is this on".

WHY THIS IS NOT ELASTICSEARCH, MEASURED RATHER THAN ASSUMED

Two reasons, and the first is the one that matters.

PERMISSION LIVES IN THE SESSION, NOT IN THE QUERY. `tenancy.py` and
`branch_scope.py` enforce who may see what inside the SQLAlchemy session, with
`with_loader_criteria`, precisely so that a query written anywhere - by anybody,
next year, in a hurry - is scoped whether or not its author remembered. A
search index is a second copy of the data sitting outside that machinery. Every
rule would have to be re-stated as filters on the index, by hand, per kind, and
a missed one does not raise: it shows one branch another branch's takings, or
one pharmacy another pharmacy's patients. That is the exact failure this
product has already had to answer for once, and the whole argument of those two
files is that it must not depend on remembering.

AND THE DATA IS SMALL. Measured on production, not guessed: 57,703 sales,
29,908 scripts, 17,114 products, 15,358 patients, 15,039 drug codes, 5,010
prescribers - about 140,000 searchable rows in total, which is less than one
large table in the systems search clusters are built for. Postgres answers this
from memory. Adding a distributed search engine, a second store to keep in
step, a second place to be down, and a second secret to rotate, to search less
data than fits in a laptop's RAM, would be paying all of the cost of scale for
none of it.

If a pharmacy group ever carries ten million rows and this gets slow, the
answer in order is: a trigram index (`pg_trgm`, already available on this
server and not yet installed, which is one migration), then a materialised
search table, and only then a search engine - by which point the permission
problem above has to be solved deliberately rather than inherited.

HOW A KIND EARNS ITS PLACE

Each `Kind` names the capability that the SCREEN for that thing is gated on, so
search and navigation cannot disagree about who may see something. Where the
screen is open to any signed-in member of staff, so is the kind: being stricter
here than the screen beside it would mean somebody can open a list and not
search it, which reads as a broken search rather than as a rule.

The scoping a `Kind` does NOT do is the point. It writes no `pharmacy_id` and
no `branch_id` filter, because the session applies both to every model that
declares them - so a kind added later by somebody who has not read this file is
still correctly scoped. `qa/the-search-shows-only-what-you-may-see.py` plants
a second pharmacy and a second branch and asserts it.

WHY THE COLOURS GROUP RATHER THAN ENUMERATE

Ten categories do not want ten hues. This sheet has about six distinguishable
semantic colours and a stated rule about them - "if everything is red, nothing
is" - so colour here says what KIND of thing a row is, and the label says which
one. Five families, each already meaning this elsewhere in the product:

  people     patients, prescribers, staff        the brand blue
  medicine   products, the code book, schemes    the schedule plum
  work       scripts, deliveries, orders         the amber of something pending
  money      sales                               the green of a settled figure
  place      screens and actions                 neutral: navigation, not data
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Callable

from sqlalchemy import and_, case, or_
from sqlalchemy.orm import Session

from ..models import (
    Doctor, DrugCode, MedicalAid, Patient, Prescriber, Prescription, Product,
    PurchaseOrder, Sale, Supplier, User, Waybill)
from . import permissions

#: How many of each kind to show, and how many to ask for.
#:
#: One more than shown, so "and 14 more" can be said without a second COUNT
#: over the same predicate. A dropdown that quietly shows six of two hundred is
#: the same lie as a total that reports its own cap - the rule the worklist
#: rail already follows.
SHOW = 6
ASK = SHOW + 1

#: Below this, every query matches almost everything and the answer is noise.
LEAST = 2

#: The colour families. See the note at the top of this file for why there are
#: five of these and not one per kind.
PEOPLE, MEDICINE, WORK, MONEY, PLACE = (
    "people", "medicine", "work", "money", "place")


@dataclass(frozen=True)
class Kind:
    """One sort of record the box can find."""
    key: str
    #: Plural, as the heading over its rows.
    label: str
    family: str
    #: The capability the SCREEN for this is gated on. "" means any signed-in
    #: member of staff, which is most of them.
    needs: str
    #: (db, query, limit) -> rows. Writes nothing and filters nothing by
    #: pharmacy or branch: the session does both.
    find: Callable[[Session, str, int], list[dict]]
    #: Whoever operates RX5000 rather than a customer's administrator.
    platform: bool = False


def _like(q: str) -> str:
    """A contains-match, with the caller's own wildcards taken literally.

    `%` and `_` are wildcards to SQL and ordinary characters to somebody
    typing a bin location or a note, so a search for "50%" must not become a
    search for everything beginning "50".
    """
    safe = q.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_")
    return f"%{safe}%"


def _digits(q: str) -> bool:
    return q.isdigit()


def _tokens(q: str) -> list[str]:
    """What was typed, split into the words it is made of.

    At most five, because somebody who has typed six words is pasting rather
    than searching and each one costs a term in the predicate.
    """
    return [t for t in re.split(r"[\s,]+", q.strip()) if t][:5]


def _matches(q: str, *columns) -> object:
    """EVERY word somewhere, not the whole string in one field.

    This is the difference between a search that works and one people stop
    using. A patient's name is two columns, and "nomsa moyo" is in neither of
    them: `first_name ILIKE '%nomsa moyo%'` is false and so is `last_name`,
    so the one search a dispenser is most likely to type found nothing at all.

    So each word must appear in SOME column, and all of them must appear
    somewhere - an AND of ORs. "nomsa moyo" and "moyo nomsa" both find her,
    which matters because a counter does not agree on which way round a name
    goes, and "moyo 0772" finds her by name and number together.

    A single word behaves exactly as before, which is most searches.
    """
    want = []
    for token in _tokens(q):
        like = _like(token)
        want.append(or_(*[c.ilike(like) for c in columns]))
    return and_(*want) if want else or_(*[c.ilike("%") for c in columns])


def _first(q: str, column) -> object:
    """Order by: what STARTS with what was typed, then everything else.

    "para" should offer PARACETAMOL before BLOCPAIN (ACECLOFENAC/PARACET), and
    a plain alphabetical order puts the one nobody meant at the top. Only the
    first word is used: it is the one somebody is most likely to have begun
    the name with.
    """
    tokens = _tokens(q)
    head = _like(tokens[0]).strip("%") if tokens else ""
    return case((column.ilike(f"{head}%"), 0), else_=1)


#: What the thing somebody typed looks like, which decides which group is
#: offered first.
#:
#: A FIXED ORDER IS WRONG FOR MOST SEARCHES. "021186" is a funder code and
#: nothing else, and offering six patients above it because people come before
#: medicine in the list makes somebody scroll past the answer. "RX-10428" is a
#: script. "0772..." is a phone number, so it is a person. Where the shape says
#: nothing, the standing order stands.
SHAPES: list[tuple[str, str, list[str]]] = [
    # (name, pattern, the group keys to lift to the top, in order)
    #
    # PHONE BEFORE CODE, and this order is the whole of the rule rather than an
    # accident of listing. "0772" is four digits, so a code pattern matches it
    # and put CHLOROQUINE PHOSPHATE above every patient whose number begins
    # 0772 - which is most of them, because 071, 073, 077 and 078 are the
    # Zimbabwean mobile prefixes and nothing else in this country starts that
    # way. A published code never begins 07 followed by nothing else, and
    # somebody typing those four digits is part way through a telephone
    # number every single time.
    ("phone", r"^0(7\d|86)\d*$|^0\d{6,}$|^\+?\d{9,}$",
     ["patients", "prescribers", "suppliers"]),
    ("code", r"^\d{4,6}$", ["codes", "patients", "products"]),
    ("script", r"^(rx|n)[-\s]?\d+", ["scripts", "patients"]),
    ("sale", r"^(s|inv|r)[-\s]?\d+", ["sales", "scripts"]),
    ("waybill", r"^(wb|w)[-\s]?\d+", ["deliveries", "sales"]),
]


def shape_of(q: str) -> tuple[str, list[str]]:
    """Which shape this is, and which groups it puts first."""
    text = q.strip().lower()
    for name, pattern, order in SHAPES:
        if re.match(pattern, text):
            return name, order
    return "words", []


def _name(patient: Patient | None) -> str:
    if patient is None:
        return "no patient on file"
    return f"{patient.first_name or ''} {patient.last_name or ''}".strip() \
        or "no name on file"


# --------------------------------------------------------------- the people
def _patients(db: Session, q: str, limit: int) -> list[dict]:
    rows = (db.query(Patient)
            .filter(_matches(q, Patient.first_name, Patient.last_name,
                             Patient.id_number, Patient.phone,
                             Patient.profile_number,
                             Patient.medical_aid_number,
                             Patient.caregiver_phone))
            .order_by(_first(q, Patient.last_name),
                      Patient.last_name.asc(), Patient.first_name.asc())
            .limit(limit).all())
    out = []
    for p in rows:
        # WHAT IS ON THE ROW IS WHAT IDENTIFIES THE RIGHT PERSON, and nothing
        # more. Two patients share a surname far more often than a phone
        # number, and allergies or conditions have no business in a dropdown
        # that opens over whatever else is on screen.
        said = [s for s in (p.profile_number, p.phone) if (s or "").strip()]
        out.append({"id": p.id, "title": _name(p),
                    "subtitle": " · ".join(said) or "no number on file",
                    "note": "on a scheme" if (p.medical_aid_id
                                              and (p.medical_aid_number or "").strip())
                            else "",
                    "to": f"/patients/{p.id}"})
    return out


def _prescribers(db: Session, q: str, limit: int) -> list[dict]:
    """The shop's own prescribers first, then the national register.

    Both, in one group, because "is Dr Moyo on our list" and "is Dr Moyo a
    real prescriber" are the same question asked by somebody holding a script,
    and the answer that helps is whichever is true. The register rows say they
    are the register, and they say what the register cannot give: a practice
    number is what a funder adjudicates on and the published register carries
    none.
    """
    out = []
    mine = (db.query(Doctor)
            .filter(Doctor.active.is_(True))
            .filter(_matches(q, Doctor.name, Doctor.practice_number,
                             Doctor.ahfoz_number, Doctor.speciality))
            .order_by(_first(q, Doctor.name), Doctor.name.asc())
            .limit(limit).all())
    for d in mine:
        number = (d.practice_number or d.ahfoz_number or "").strip()
        out.append({"id": d.id, "title": d.name or "no name on file",
                    "subtitle": d.speciality or "no speciality recorded",
                    "note": number or "no practice number on file",
                    "to": f"/prescribers/{d.id}"})
    if len(out) >= limit:
        return out
    # The register, for the ones this shop has never written down. Excluded by
    # name so somebody already on the list is not offered twice.
    had = {(d.name or "").strip().lower() for d in mine}
    rest = (db.query(Prescriber)
            .filter(Prescriber.active.is_(True))
            .filter(_matches(q, Prescriber.name, Prescriber.match_name,
                             Prescriber.speciality))
            .order_by(_first(q, Prescriber.name), Prescriber.name.asc())
            .limit(limit * 2).all())
    for p in rest:
        if (p.name or "").strip().lower() in had:
            continue
        out.append({"id": p.id,
                    "title": f"{(p.title or '').strip()} {p.name}".strip(),
                    "subtitle": p.speciality or "no speciality recorded",
                    "note": "national register — not on your list yet",
                    "to": ""})
        if len(out) >= limit:
            break
    return out


def _staff(db: Session, q: str, limit: int) -> list[dict]:
    """The pharmacy's own staff.

    `User` is deliberately NOT branch-scoped in the session - scoping it would
    filter the query that finds somebody by username, and a login that returns
    nothing is a login that fails - so this group is gated on the capability
    the Staff screen is gated on and shows what that screen shows. Being
    narrower here than the screen beside it would read as a broken search.

    Demo visitors are not staff, which is the same exclusion `list_users`
    makes.
    """
    rows = (db.query(User)
            .filter(User.is_demo.is_(False))
            .filter(_matches(q, User.full_name, User.username, User.role))
            .order_by(_first(q, User.full_name), User.full_name.asc())
            .limit(limit).all())
    return [{"id": u.id, "title": u.full_name or u.username,
             "subtitle": u.role or "no role set",
             "note": "" if u.active else "no longer works here",
             "to": f"/staff/{u.id}"} for u in rows]


# ------------------------------------------------------------- the medicine
def _products(db: Session, q: str, limit: int) -> list[dict]:
    rows = (db.query(Product)
            .filter(_matches(q, Product.name, Product.barcode,
                             Product.stock_code, Product.nappi_code,
                             Product.active_ingredient, Product.bin_location))
            # IN USE FIRST, then what starts with the word, then by name. A
            # line taken out of use is still worth finding and is never the one
            # somebody meant when a live one matches as well.
            .order_by(Product.active.desc(), _first(q, Product.name),
                      Product.name.asc())
            .limit(limit).all())
    out = []
    for p in rows:
        where = (p.bin_location or "").strip()
        out.append({
            "id": p.id,
            "title": f"{p.name} {p.strength or ''}".strip(),
            # ON HAND AND WHERE, because the question behind a product search
            # at the counter is almost always one of those two.
            "subtitle": (f"{int(p.quantity_on_hand or 0)} on hand"
                         + (f" · bin {where}" if where else "")),
            "note": "" if p.active else "not in use",
            "to": f"/products/{p.id}"})
    return out


def _codes(db: Session, q: str, limit: int) -> list[dict]:
    """The funders' code book, which had no screen at all.

    Searchable by the code and by what the funders call it, because both
    questions get asked: "what is 021186" at the claim, and "what is
    Actraphane's code" at the shelf. No route - the value of the row IS the
    code, and there is no page for a published number.
    """
    # Every word of the description, so "para 500" finds PARACETAMOL 500MG
    # and does not need the words in the order the funder happened to print
    # them.
    terms = [_matches(q, DrugCode.description, DrugCode.match_key)]
    if _digits(q):
        # THE PADDED EXACT MATCH, which is the whole reason a code search
        # works at all: somebody reading 21186 off a box means 021186, and
        # that is the form a funder adjudicates on. Listed before the
        # contains-match so an exact code is never buried under the forty
        # codes that happen to contain those digits.
        terms.append(DrugCode.code == q.zfill(6))
        terms.append(DrugCode.code.ilike(_like(q)))
    rows = (db.query(DrugCode)
            .filter(DrugCode.active.is_(True))
            .filter(or_(*terms))
            .order_by(case((DrugCode.code == q.zfill(6) if _digits(q)
                            else False, 0), else_=1),
                      DrugCode.code.asc())
            .limit(limit).all())
    return [{"id": r.id, "title": r.code,
             "subtitle": r.description,
             "note": (r.listed_by or "").replace(",", ", ")
                     or "no funder recorded against this row",
             "to": ""} for r in rows]


def _schemes(db: Session, q: str, limit: int) -> list[dict]:
    rows = (db.query(MedicalAid)
            .filter(_matches(q, MedicalAid.name, MedicalAid.scheme_code))
            .order_by(_first(q, MedicalAid.name), MedicalAid.name.asc())
            .limit(limit).all())
    return [{"id": s.id, "title": s.name,
             "subtitle": (s.scheme_code or "no scheme code recorded"),
             # WHETHER A CLAIM CAN ACTUALLY GO, which is the one fact about a
             # scheme that decides what happens next at the counter.
             "note": ("claims go" if (s.scheme_code or "").strip()
                      else "no fund code, so no claim can route"),
             "to": "/claims-routing"} for s in rows]


# ----------------------------------------------------------------- the work
def _scripts(db: Session, q: str, limit: int) -> list[dict]:
    """Scripts by their number, or by whose they are.

    The patient is JOINED rather than fetched afterwards, which also lets the
    search match a name: somebody asking for "Moyo's script" has the name and
    not the number, and a second query for the names could only decorate rows
    already chosen. The join is an outer one because a draft can exist before
    anybody has said who it is for, and those are exactly the ones worth
    finding.
    """
    rows = (db.query(Prescription, Patient)
            .outerjoin(Patient, Prescription.patient_id == Patient.id)
            .filter(_matches(q, Prescription.rx_number, Prescription.draft_ref,
                             Patient.first_name, Patient.last_name))
            # NEWEST FIRST. Among scripts that all match, the one being asked
            # about is almost always the recent one.
            .order_by(Prescription.created_at.desc()).limit(limit).all())
    return [{"id": r.id,
             "title": r.rx_number or r.draft_ref or f"#{r.id}",
             "subtitle": _name(patient),
             "note": r.status or "",
             "to": f"/prescriptions/{r.id}"} for r, patient in rows]


def _deliveries(db: Session, q: str, limit: int) -> list[dict]:
    rows = (db.query(Waybill)
            .filter(_matches(q, Waybill.waybill_number, Waybill.recipient,
                             Waybill.address, Waybill.phone))
            .order_by(Waybill.created_at.desc()).limit(limit).all())
    return [{"id": w.id, "title": w.waybill_number or f"#{w.id}",
             "subtitle": w.recipient or "no recipient recorded",
             "note": w.status or "",
             "to": f"/waybills/{w.id}"} for w in rows]


def _orders(db: Session, q: str, limit: int) -> list[dict]:
    # The supplier is joined, so an order is findable by who it went to as
    # well as by its number - which is the way somebody asks for it when the
    # delivery note is in their hand and the order number is not.
    rows = (db.query(PurchaseOrder, Supplier)
            .outerjoin(Supplier, PurchaseOrder.supplier_id == Supplier.id)
            .filter(_matches(q, PurchaseOrder.order_number, Supplier.name))
            .order_by(PurchaseOrder.created_at.desc()).limit(limit).all())
    return [{"id": o.id, "title": o.order_number or f"#{o.id}",
             "subtitle": (supplier.name if supplier else "no supplier recorded"),
             "note": o.status or "",
             "to": f"/orders/{o.id}"} for o, supplier in rows]


def _suppliers(db: Session, q: str, limit: int) -> list[dict]:
    rows = (db.query(Supplier)
            .filter(_matches(q, Supplier.name, Supplier.contact_person,
                             Supplier.account_number, Supplier.phone))
            .order_by(Supplier.active.desc(), _first(q, Supplier.name),
                      Supplier.name.asc())
            .limit(limit).all())
    return [{"id": s.id, "title": s.name,
             "subtitle": s.contact_person or s.phone or "no contact recorded",
             "note": "" if s.active else "not in use",
             "to": f"/suppliers/{s.id}"} for s in rows]


# ---------------------------------------------------------------- the money
def _sales(db: Session, q: str, limit: int) -> list[dict]:
    """Sales by their number, for the receipt somebody is standing there with.

    Branch-scoped by the session, which is what stops a till at one shop
    finding another shop's takings - `Sale` is in `branch_scoped_models` and
    this writes no filter of its own.
    """
    terms = [_matches(q, Sale.sale_number, Sale.client_ref)]
    if len(q) >= 4:
        # The last four of a card, which is what a cardholder can read off
        # their own statement when they query a charge.
        terms.append(Sale.card_last4 == q[-4:])
    rows = (db.query(Sale).filter(or_(*terms))
            .order_by(Sale.created_at.desc()).limit(limit).all())
    out = []
    for s in rows:
        # VOID AND CREDITED BOTH MEAN CANCELLED. Saying only one of them here
        # would show a cancelled sale as a live one.
        cancelled = (s.status or "").lower() in ("void", "voided", "credited")
        out.append({"id": s.id, "title": s.sale_number or f"#{s.id}",
                    "subtitle": f"{s.currency_code or ''} "
                                f"{float(s.total or 0):.2f}".strip(),
                    "note": "cancelled" if cancelled else (s.status or ""),
                    "to": f"/sales/{s.id}"})
    return out


#: Every kind, in the order a pharmacy asks for them.
#:
#: People first because a name is what somebody at a counter has. The code book
#: is last of the medicine group because it answers a question about a claim
#: rather than about a shelf.
KINDS: list[Kind] = [
    Kind("patients", "Patients", PEOPLE, "", _patients),
    Kind("prescribers", "Prescribers", PEOPLE, "", _prescribers),
    # The capability the Staff screen in the navigation is gated on, so the two
    # cannot disagree about who may look staff up.
    Kind("staff", "Staff", PEOPLE, "staff.manage", _staff),
    Kind("products", "Medicines", MEDICINE, "", _products),
    Kind("schemes", "Schemes", MEDICINE, "", _schemes),
    Kind("codes", "Funder codes", MEDICINE, "", _codes),
    Kind("scripts", "Scripts", WORK, "", _scripts),
    Kind("deliveries", "Deliveries", WORK, "", _deliveries),
    Kind("suppliers", "Suppliers", WORK, "", _suppliers),
    Kind("orders", "Orders", WORK, "stock.receive", _orders),
    Kind("sales", "Sales", MONEY, "", _sales),
]


def kinds_for(db: Session, user: User) -> list[Kind]:
    """The kinds this person may search, and no others.

    Decided once per request rather than per kind inside the loop, so the
    answer to "what may this person see" is a list that can be returned,
    logged and tested rather than a decision scattered through eleven queries.

    ONE PERMISSION READ, NOT ONE PER KIND. `permissions.everything` answers
    every capability from two queries, and its own docstring is a note about
    this exact mistake being made on `/api/auth/me`: seventeen questions, each
    re-reading the same two tables, four and a half seconds of a page load
    spent on round trips to a database in another country. Calling `can` in
    this loop was that bug written a second time - measured at 263ms per round
    trip against the live database, against 4-13ms of actual query time.
    """
    allowed = permissions.everything(db, user)
    out = []
    for kind in KINDS:
        if kind.platform and not getattr(user, "is_platform_admin", False):
            continue
        if kind.needs and not allowed.get(kind.needs, False):
            continue
        out.append(kind)
    return out


def look(db: Session, user: User, q: str) -> dict:
    """Search everything this person is allowed to see.

    Returns the groups that found something, each with up to `SHOW` rows and
    an honest count of what was left out. A group that found nothing is left
    out entirely: an empty heading tells somebody their search failed in a
    place they were not asking about.
    """
    q = (q or "").strip()
    if len(q) < LEAST:
        return {"query": q, "groups": [], "searched": [], "took_ms": 0,
                "read_as": "", "said": f"Type at least {LEAST} characters."}

    # TIMED, AND THE TIME IS RETURNED.
    #
    # Because the cost of this is round trips to the database and nothing
    # else, and how many milliseconds a round trip is depends entirely on
    # where the api is standing relative to the database - which is not
    # knowable from a laptop. Measured from here against the live database:
    # 263ms per round trip, 4-13ms of actual query time, so thirteen round
    # trips read as four seconds. Measured from the api, beside the database,
    # the same thirteen are a few milliseconds each.
    #
    # So the figure is sent rather than assumed, and anybody wondering whether
    # this needs a trigram index can read what it actually costs in the place
    # it actually runs instead of optimising the wrong half.
    began = time.perf_counter()
    groups = []
    searched = []
    for kind in kinds_for(db, user):
        searched.append(kind.key)
        rows = kind.find(db, q, ASK)
        if not rows:
            continue
        groups.append({
            "key": kind.key, "label": kind.label, "family": kind.family,
            "hits": rows[:SHOW],
            # One more was asked for than is shown, so this says "there are
            # more" without a second count. It deliberately does not say how
            # many more, because it does not know - and a made-up number here
            # would be the cap-as-total mistake in a new place.
            "more": len(rows) > SHOW,
        })
    # WHAT WAS TYPED DECIDES WHAT COMES FIRST.
    #
    # A fixed order is wrong for most searches. "021186" is a funder code and
    # nothing else; offering six patients above it, because people come before
    # medicine in the standing order, makes somebody scroll past the answer
    # they asked for. Where the shape says nothing - an ordinary word, which
    # is most searches - the standing order stands, so this reorders only when
    # it has a reason to.
    shape, lifted = shape_of(q)
    if lifted:
        groups.sort(key=lambda g: (lifted.index(g["key"])
                                   if g["key"] in lifted else len(lifted)))
    return {"query": q, "groups": groups, "searched": searched, "said": "",
            # Said out loud, because a reordered list is a claim about what
            # somebody meant and a search that silently decides is a search
            # nobody can correct. The box prints it beside the first heading.
            "read_as": shape,
            "took_ms": round((time.perf_counter() - began) * 1000, 1)}
