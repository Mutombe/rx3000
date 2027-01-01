from datetime import date, datetime, timezone
from typing import List, Optional

import re

from pydantic import (BaseModel, ConfigDict, Field, field_serializer,
                      field_validator)

#: What a code cannot contain, as against what it may.
#:
#: The first version was an allowlist of letters, digits, hyphens and slashes,
#: and it was wrong: this pharmacy's own catalogue holds "++", "567489*" and
#: "50S5=L-M-0", which are their codes and not damage. An allowlist has to
#: predict every punctuation mark a pharmacy has ever typed, and it cannot.
#:
#: So it names the two shapes that mean something WENT WRONG rather than
#: guessing at what is allowed. A decimal point is Excel having read a code as
#: a number, which is how "0010" comes back "0.1" and there are two of those
#: in their file. A space or a comma means a cell picked up more than one
#: field. Everything else is somebody's code scheme and none of our business.
_DAMAGED = re.compile(r"[\s,]|^\d+\.\d+$")


#: What a NULL becomes, per declared type, where the type has one
#: unambiguous empty value.
#:
#: Extended from `str` alone after the same trap took down two more
#: screens. A product page 500'd because 970 of one customer's 2,631
#: batches have no `received_at`; the movements list was one NULL away
#: from going the same way in four separate fields. A sweep of the
#: schemas found 161 required fields sitting over nullable columns, which
#: is not 161 mistakes — it is one mistake made structurally, because
#: `Column(Integer, default=0)` reads as "always set" and the default
#: applies to an ORM insert and to nothing else. Anything that arrived by
#: import, by migration or by raw SQL carries NULL quite legitimately.
#:
#: A count that is NULL is nought, a flag that is NULL is false, an amount
#: that is NULL is zero, and a text field that is NULL is empty. Each of
#: those is what the column's own default says a new row would hold, so
#: the answer is the same one the database would have given.
#:
#: Dates are deliberately NOT here. There is no empty date: nought would
#: be 1970 and today would be a lie, and a screen showing either is worse
#: than one saying nothing. Those fields are declared Optional where the
#: column allows NULL, and a reader must handle "not recorded".
EMPTY_FOR = {str: "", int: 0, float: 0.0, bool: False}


class ORM(BaseModel):
    """Base for anything read out of the database.

    A text column that is NULL reads as empty text rather than as a validation
    failure. This is not cosmetic: `field: str = ""` only supplies the default
    when the key is *missing*, and reading from an ORM object the attribute is
    always present, so a single NULL in one row of one column makes Pydantic
    reject the entire response.

    That is exactly what happened. Adding `bin_location` and `manufacturer` left
    545 existing products NULL, and `GET /api/products` answered 500 for every
    caller — the whole catalogue, the stock screens, and the offline catalogue
    sync, from two columns nobody had filled in yet. The friendly error worked
    perfectly and told nobody which two columns.

    Coercing here rather than per-field because the trap is structural: every
    `str` field over a nullable column is the same outage waiting for its first
    NULL, and adding a column is the most ordinary change there is. Only
    non-optional `str` fields are touched, where None was already a guaranteed
    error, so this can turn a 500 into a sane answer and nothing else.
    """

    model_config = ConfigDict(from_attributes=True)

    @field_serializer("*", when_used="json", check_fields=False)
    def _say_which_zone(self, value):
        """A timestamp that leaves here says it is UTC.

        EVERY TIME IN THIS PRODUCT READ TWO HOURS EARLY, AND HAD FOR EVER.

        Everything is written with `datetime.utcnow()` and nothing records a
        zone, so a sale rung up at 08:17 in Harare is stored as 06:17 - which
        is correct. Pydantic then serialised that naive value with no `Z` and
        no offset, and `new Date("2026-12-16T06:17:00")` reads a string with
        no offset as LOCAL. So the till showed 06:17 for a bag taken ninety
        seconds earlier, and the cashier reported, rightly, that the times
        "are really incorrectly timed".

        Neither end was wrong on its own. The wire between them did not say
        which zone it meant, and both ends guessed - differently.

        ONE CHARACTER, ON THE BASE EVERY READ MODEL INHERITS, rather than on
        the fields somebody remembers. `"*"` costs a call per field, which is
        the price of not having this come back on the next model that adds a
        date.

        AN AWARE DATETIME IS LEFT ALONE: it already says what it means, and
        stamping UTC on a value that carries another offset would move it.
        """
        if isinstance(value, datetime) and value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc).isoformat().replace(
                "+00:00", "Z")
        return value

    # Per field rather than per model, deliberately. A model-level 'before'
    # validator would have to flatten the ORM instance into a dict to override
    # anything on it, and that means a getattr on every field — including
    # relationships, which would fire a lazy load per row and turn a fixed 500
    # into an N+1. This sees one value at a time and touches nothing else.
    # Per field rather than per model, deliberately. A model-level 'before'
    # validator would have to flatten the ORM instance into a dict to override
    # anything on it, and that means a getattr on every field — including
    # relationships, which would fire a lazy load per row and turn a fixed 500
    # into an N+1. This sees one value at a time and touches nothing else.
    @field_validator("*", mode="before")
    @classmethod
    def _null_scalar_is_empty(cls, v, info):
        if v is not None:
            return v
        field = cls.model_fields.get(info.field_name)
        if field is None:
            return v
        # Only a bare scalar. `Optional[int]` means "None is meaningful here"
        # and must be left alone, and anything else — a date, a nested model,
        # a list — must keep failing loudly rather than being invented.
        return EMPTY_FOR.get(field.annotation, v)


# ---------- auth ----------
class LoginRequest(BaseModel):
    username: str
    password: str
    #: WHICH VERSION OF THE TILL APPLICATION THIS IS, where it is one.
    #:
    #: Nothing in this product has ever reported it, and the cost of that was
    #: not theoretical: one shop's tills ran several releases behind another's
    #: and the question "which of our tills are behind" had no answer anywhere
    #: - not in a report, not in a log, not in the database. A till whose
    #: update check had been failing for five releases looked exactly like one
    #: that was up to date.
    #:
    #: Empty from a browser, which has no installer and updates by loading the
    #: page. Optional, so an older till that does not send it still signs in.
    app_version: str = ""


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: "UserOut"


class UserOut(ORM):
    id: int
    username: str
    full_name: str
    role: str
    #: SET ONCE AND NEVER AGAIN, on the single response that created the
    #: account or reissued its password. It is not a column and no later read
    #: carries it: the hash is all that is kept, so this is the only moment
    #: the password exists anywhere it can be read.
    temporary_password: str = ""
    #: Where they work, so the staff list does not need a request per person.
    branch_id: int | None = None
    branch_name: str = ""
    active: bool = True
    #: The seed their drawn avatar is generated from. Empty means they have not
    #: chosen, and the screen draws one from their name instead, so a row is
    #: never a blank disc. Carried on every user the client renders, because an
    #: avatar that is right in the corner and wrong in the staff list is worse
    #: than no avatar at all.
    avatar_seed: str = ""
    # Carried on every auth response so the countdown starts from an absolute
    # server time rather than a duration the client has to hold on to. A client
    # counting down from "four hours" drifts, sleeps with the laptop lid, and
    # then insists there is an hour left after the server has closed the demo.
    is_demo: bool = False
    demo_expires_at: datetime | None = None
    #: Whoever operates RX5000, as against a pharmacy's own administrator.
    #:
    #: Carried so the screens can stop offering what the server will refuse.
    #: It is a flag rather than a role on purpose — `require_role` treats
    #: `admin` as passing everything, which is right inside a pharmacy and
    #: exactly wrong for the one part of the system that crosses tenants — so
    #: it cannot be answered out of `can`, which is built from roles. The
    #: client reads the same fact `require_platform_admin` reads.
    is_platform_admin: bool = False


class BranchBrief(BaseModel):
    id: int
    name: str
    code: str = ""


class MeOut(UserOut):
    """The signed-in user, plus everything the screens need to gate themselves.

    Separate from `UserOut` because the staff list has no business carrying a
    permission matrix per row, and because the extra fields are answers the
    server computed rather than columns it stored.
    """
    #: capability key -> may they. Resolved by the server; see the note on
    #: `/auth/me` for why the client never works one out for itself.
    can: dict[str, bool] = {}
    #: The shops this person may see. One for most staff, all of them for the
    #: owner and for anybody nobody has placed yet.
    branches: list[BranchBrief] = []
    #: Where they work, of those. Null for head office and the unplaced.
    branch: BranchBrief | None = None
    all_branches: bool = False
    #: Every branch this person could switch to, as against the one they are
    #: currently narrowed to.
    #:
    #: DECLARED, because a response_model silently drops what it does not
    #: name. The endpoint has always computed this and it has never once
    #: reached the browser: `Layout` reads `me.may_switch ?? []`, so the
    #: branch switcher in the top bar has been permanently empty and a
    #: multi-branch pharmacy could not change which shop it was looking at.
    #:
    #: This is the fourth time this exact trap has cost this codebase a
    #: feature that was computed on every request and thrown away on the way
    #: out. See `POOut.sep_breaches` and `POOut.grv_number` for two of the
    #: others.
    may_switch: list[BranchBrief] = []


class UserCreate(BaseModel):
    username: str
    #: OPTIONAL, AND USUALLY LEFT OUT. A manager opening an account for
    #: somebody who is not standing at the keyboard has no password to type -
    #: the alternative is that they invent one, and what they invent is
    #: "pharmacy123" for everybody. Left empty, the server generates a strong
    #: temporary one and returns it ONCE, to be sent on and changed.
    password: str = ""
    full_name: str
    #: The narrowest role that can actually do something, so a request that
    #: omits it creates somebody who works rather than somebody who cannot.
    #:
    #: It defaulted to "assistant", which was retired for granting nothing at
    #: all — a caller that left the field out was silently creating an account
    #: with no authority, and the person holding it found out at a counter.
    role: str = "cashier"


# ---------- reference data ----------
class MedicalAidOut(ORM):
    id: int
    name: str
    scheme_code: str
    phone: str = ""
    #: The society this row belongs to, so a picker can offer a medical aid
    #: instead of a currency. Six of these rows are Cimas and five are First
    #: Mutual; the counter was choosing between them with nothing to choose
    #: on, because the currency and the mechanism are the funder's answer.
    #: Blank means ungrouped, and an ungrouped row is shown under its own
    #: name - four societies in the live register exist only as variants.
    society: str = ""
    # The terms that decide what a claim pays and how much the pharmacy will
    # carry. Returned so the exposure report and the scheme screen read the same
    # figures rather than each holding their own idea of them.
    levy_fixed: float = 0.0
    levy_percent: float = 0.0
    discount_percent: float = 0.0
    credit_limit: float = 0.0
    #: Whether this funder verifies its members by fingerprint. Returned so the
    #: dispensary can ask for the print BEFORE the medicine goes out: a funder
    #: that runs biometric verification refuses a claim that carries none, and
    #: the pharmacy used to learn that from a remittance weeks later.
    biometric_required: bool = False

    #: WHICH FUND THIS SCHEME ACTUALLY REACHES, IN NH263'S OWN WORDS.
    #:
    #: `name` above is the PHARMACY's name for the scheme, and at a real
    #: installation those are the names an old system left behind: "Cellmed
    #: Zwl Manual" is their Cellmed Zesa Group, "Bonvie Usd Manual" is BonVie
    #: Platinum, and "Generation Health Usd" is Generation Health LITE, which
    #: is a different product from "Generation Health USD" two rows above it.
    #:
    #: Reported from the counter: "I was looking for CellMed Zesa and i
    #: couldnt see it in the dropdown". It was there, under a name nobody
    #: could connect to it.
    #:
    #: So the fund travels with the scheme and the pickers show it and search
    #: it. Empty where the scheme has no fund - which is a real state, said
    #: in words elsewhere, and never filled in with a guess.
    fund_code: str = ""
    fund_name: str = ""
    fund_currency: str = ""


class MedicalAidTerms(BaseModel):
    """A change to what a scheme pays, or to what we will carry for it.

    Every field optional: this is used to change one figure at a time, and a
    payload that had to restate all of them would let a stale screen quietly
    revert a colleague's edit to a field it was not touching.
    """
    levy_fixed: Optional[float] = None
    levy_percent: Optional[float] = None
    discount_percent: Optional[float] = None
    credit_limit: Optional[float] = None
    # pricing.py adds this on top of the medicine price for schemes that allow a
    # higher margin. It was read on every priced claim and settable nowhere, so
    # the markup was always zero: the feature existed only in the calculation.
    extra_markup_percent: Optional[float] = None


class DoctorBase(BaseModel):
    name: str
    practice_number: str = ""
    #: The funder's number for this prescriber. Claims are adjudicated on it.
    ahfoz_number: str = ""
    hpa_number: str = ""
    speciality: str = ""
    phone: str = ""
    email: str = ""


class DoctorOut(ORM, DoctorBase):
    id: int
    #: The national register entry this prescriber was taken from, where they
    #: came off it. None for anybody typed at a counter, and for every
    #: prescriber on file before the register existed.
    prescriber_id: Optional[int] = None


class SupplierBase(BaseModel):
    name: str
    contact_person: str = ""
    phone: str = ""
    email: str = ""
    # SETTABLE AT CREATION, not only afterwards. A bookkeeper registering a
    # wholesaler types the vendor number and the tax numbers off the
    # statement in front of them; making them an edit afterwards is how a
    # register ends up full of half-made suppliers.
    vendor_number: str = ""
    vat_number: str = ""
    tin_number: str = ""
    address: str = ""
    bank_account_name: str = ""
    bank_name: str = ""
    bank_branch: str = ""
    account_number: str = ""
    payment_terms: str = ""


class SupplierOut(ORM, SupplierBase):
    id: int
    # ACCEPTED ON THE WAY IN AND NEVER RETURNED.
    #
    # `update_supplier` takes all of these, and the comment above it explains
    # why the bank account matters: "a wholesaler changes its bank account,
    # which they do, and which is exactly the message a fraudster imitates".
    # None of them were in this response, so a pharmacy could record the new
    # account number and then had no way to read it back and check it — which
    # is the entire point of recording it.
    # The rest of the record is on `SupplierBase` now, settable at creation
    # and returned here by inheriting it - which is the point: a field a
    # pharmacy can set and cannot read back is a field nobody can check, and
    # a VAT number in a write-only box is worth nothing on the day ZIMRA
    # asks for it.
    notes: str = ""
    active: bool = True


# ---------- patients ----------
class PatientBase(BaseModel):
    first_name: str
    last_name: str
    id_number: str = ""
    date_of_birth: Optional[date] = None
    phone: str = ""
    email: str = ""
    address: str = ""
    allergies: str = ""
    chronic_conditions: str = ""
    medical_aid_id: Optional[int] = None
    medical_aid_number: str = ""
    dependent_code: str = "00"
    # Who to deal with when it is not the patient themselves — an elderly
    # patient's daughter, a child's parent. Used for reminders, for signing on
    # delivery, and for the follow-up calls.
    #
    # The columns and the worklist that reads them both existed already, and
    # nothing could set them: they were absent from this schema, so a caregiver
    # sent by the front end was discarded without complaint on all 161 patients.
    caregiver_name: str = ""
    caregiver_phone: str = ""
    caregiver_relationship: str = ""
    # Where the caregiver is the right first point of contact. A patient with
    # dementia should not be the one receiving the reminder.
    contact_caregiver_first: bool = False


class PatientCreate(PatientBase):
    pass


class PatientRegistration(PatientCreate):
    """A new patient, and what the person registering them knows about matches.

    Separate from PatientCreate on purpose: the edit endpoint writes every
    field of that schema back onto the record, so adding these there would
    have wiped a patient's duplicate flag every time their phone number was
    corrected.
    """
    # Registering despite a possible match is allowed — namesakes exist — but
    # it has to be said, not stumbled into.
    confirmed_distinct: bool = False
    # The record they might duplicate, kept so a later merge starts from a list
    # rather than a search (blueprint §7: "duplicate flagged for merge").
    possible_duplicate_of_id: Optional[int] = None


class PatientOut(ORM, PatientBase):
    id: int
    #: Whether this patient could sign into the app right now: a number to
    #: type and four digits to type with it.
    #:
    #: THE HASH ITSELF IS NEVER SENT, which is why this is a property on the
    #: model rather than the column. The code was once kept in clear text and
    #: returned to the staff screen, so a pharmacy's database backup carried
    #: the working code to every patient portal in the shop. The counter sees
    #: a code once, at the moment it is issued, and after that the only
    #: readable fact is whether there is one.
    app_ready: bool = False
    # Issued by the system, never accepted from a client: it is on the output
    # schema only, so a registration cannot choose its own number.
    profile_number: Optional[str] = None
    possible_duplicate_of_id: Optional[int] = None
    loyalty_points: int = 0
    medical_aid: Optional[MedicalAidOut] = None


# ---------- products / stock ----------
class ProductBase(BaseModel):
    # A blank name was accepted, which puts an unnameable line in the catalogue:
    # it cannot be searched for, cannot be recognised on a shelf, and prints as
    # an empty row on a receipt. Whitespace is stripped first so " " is caught
    # too: the constraint has to reject what the user can actually type.
    name: str = Field(min_length=1, max_length=200)
    #: The scheme code, and NOT validated as a South African NAPPI.
    #:
    #: The blueprint asks for "NAPPI format validation", which in South Africa
    #: means six or nine digits. This client's own catalogue holds 7,834 of
    #: these and they are one to eight digits, plus a handful like CA0365 and
    #: AVAK0096. A six-or-nine rule would reject almost every code the
    #: pharmacy actually uses, which is building to the document and against
    #: the people who have to type into it.
    #:
    #: What IS worth refusing is a code that cannot be a code. Two rows in
    #: their file read "0.1", which is a spreadsheet having turned a code into
    #: a number, and a space or a comma in one means a cell picked up more
    #: than it should have. So: letters, digits, hyphens and slashes, nothing
    #: else. That rejects the damage and nothing they use.
    nappi_code: str = ""
    barcode: str = ""
    #: The pharmacy's OWN code for the line, and it was not on this schema.
    #:
    #: It is on their shelf labels, on every report their old system prints,
    #: and it is what a stock import matches on. It was settable only by an
    #: importer, and because a response_model drops what it does not declare,
    #: it never reached the screen either: the product page renders a stock
    #: code and the API had already thrown it away.
    stock_code: str = ""
    # Where it sits on the shelf, who makes it, and the regulated
    # maximum where one is published. All optional: a pharmacy that
    # does not use bin locations should not be made to invent them.
    bin_location: str = ""
    #: Two more places the same line is kept. See Product.bins().
    bin_location_2: str = ""
    bin_location_3: str = ""
    manufacturer: str = ""
    sep_price: float = 0.0
    category: str = "medicine"
    schedule: int = 0
    dosage_form: str = ""
    strength: str = ""
    active_ingredient: str = ""
    #: The molecule as a prescriber writes it, and what is on the box. The
    #: product form asks for these two instead of `name`, and the server
    #: composes `name` from them - see `Product.compose_name`. Both optional,
    #: because every product created before them has neither and editing one
    #: must not be made to invent them.
    generic_name: str = ""
    brand_name: str = ""
    #: What the box is called — "1000s", "100ml". Free text, and therefore
    #: useless for arithmetic; `units_per_pack` is the number.
    pack_size: str = ""
    #: How many dispensable units are in one pack.
    #:
    #: On the wire because the dispensary divides by it: `unit_price` below is
    #: what a PACK costs, and a script quantity counts tablets. Without this
    #: field the browser has nothing to divide by, so it falls back to 1 and
    #: shows a pack price against a unit quantity — which is exactly what it did
    #: after the server was fixed and this was not.
    units_per_pack: int = 1
    #: What one PACK sells for. See `units_per_pack`.
    unit_price: float = 0.0
    #: What one PACK cost.
    cost_price: float = 0.0
    vat_rate: float = 0.15
    reorder_level: int = 10
    #: The ceiling. Zero means nobody has set one, and a line is never
    #: flagged over a maximum that does not exist.
    max_level: int = 0
    reorder_quantity: int = 20
    supplier_id: Optional[int] = None
    #: The pharmacy's own department. It decides which stocktake sheet the line
    #: appears on, which margin it is judged against — and now whether the
    #: dispensary offers it while a patient waits, so it has to be settable
    #: where the product is created rather than only by the bulk tagger.
    category_id: Optional[int] = None

    @field_validator("nappi_code", "barcode", "stock_code", mode="before")
    @classmethod
    def _a_code_is_a_code(cls, value):
        """Refuse a code that a spreadsheet has damaged.

        Not a format rule: see the note on `nappi_code`. This rejects the
        shapes a code cannot have. A decimal point means Excel read the cell
        as a number and "0010" came back "0.1"; a space or a comma means the
        cell picked up more than one field. Both put a code in the catalogue
        that will never match the file it came from again.
        """
        if value in (None, ""):
            return ""
        text = str(value).strip()
        if not text:
            return ""
        if _DAMAGED.search(text):
            raise ValueError(
                f"{text!r} does not look like a code that survived the trip. "
                "A space or comma means a cell picked up more than one field, "
                "and a decimal point means a spreadsheet read it as a number.")
        return text


class ProductWrite(ProductBase):
    """What comes IN from a form, where the display name is COMPOSED.

    `name` is required and non-empty on ProductBase because a nameless row in
    the catalogue cannot be searched for, recognised on a shelf, or printed on
    a receipt. That is right for what goes OUT and was wrong for what comes
    in: the form stopped asking for a name when it was split into a brand and
    a generic, and both write routes build `name` from those two with
    `Product.compose_name`.

    Pydantic runs before the route body does, so the constraint refused the
    request before the name could be composed - and every product created from
    the screen, of every kind, failed with "Name cannot be empty". The rule
    itself has not gone anywhere: both routes refuse a product they cannot
    name, and say which of the three fields would answer it.
    """
    name: str = Field(default="", max_length=200)


class ProductCreate(ProductWrite):
    quantity_on_hand: int = 0


class ProductOut(ORM, ProductBase):
    """What goes OUT, which is never refused for the shape of a code.

    The validator on ProductBase guards what comes IN. Because this inherits
    it, it was also guarding what went out, and a stricter version of it took
    the whole product list down with a 500: three rows in this pharmacy's
    catalogue hold codes it did not like, and every screen that lists
    products died on them rather than on anything the reader had done.

    That is the wrong way round in principle as well as in effect. A record
    already in the database is a fact; refusing to show it because it offends
    a rule written afterwards means nobody can find it to correct it. Input is
    where a rule belongs, and this overrides the inherited one with a
    pass-through of the same name so reads cannot fail on old data.
    """

    @field_validator("nappi_code", "barcode", "stock_code", mode="before")
    @classmethod
    def _a_code_is_a_code(cls, value):
        return "" if value in (None, "") else str(value)

    id: int
    quantity_on_hand: int
    active: bool = True
    #: What THIS branch can actually hand over, and what it is holding that it
    #: cannot.
    #:
    #: `quantity_on_hand` is the pharmacy's whole shelf across every branch, and
    #: the dispensary was showing it beside a medicine while the counter drew
    #: from in-date stock at one branch. So the search said "5 in stock" and the
    #: server answered "not enough stock at this branch" — two different numbers
    #: with one label, which reads as the software being broken.
    #:
    #: None where nothing has worked it out (the till, stock lists), so a screen
    #: that has not asked the question does not show a confident zero.
    here: Optional[int] = None
    here_undated: Optional[int] = None
    #: WHETHER THIS MAY BE SOLD AT A TILL, AND WHERE TO TAKE IT IF NOT.
    #:
    #: `counter_only` used to DELETE scheduled lines from the till's search,
    #: so a counter typing the full name of a medicine with 9 on the shelf
    #: was told "Nothing on file matches". A product that exists, in stock,
    #: in front of the person asking, reported as not existing. The rule was
    #: right and the way it was expressed was a lie.
    #:
    #: Marked instead of removed: the line appears, the screen says it needs
    #: a prescription and belongs in the dispensary, and the sale is still
    #: refused by `pos_router.create_sale` whatever any client sends.
    counter_sale: Optional[bool] = None
    counter_note: Optional[str] = None
    #: TAKEN OFF THIS BRANCH'S SEARCHES, and why, in words.
    #:
    #: Only the products list fills these: it is the one screen that returns a
    #: hidden line at all, marked, because it is where the hiding is undone.
    #: Every other search omits the row entirely, so `hidden` there is None -
    #: not False. A screen that never asked must not show a confident "on the
    #: floor" on a line nobody checked.
    hidden: Optional[bool] = None
    hidden_reason: Optional[str] = None


class HideProduct(BaseModel):
    """Why a branch is taking a line off its searches.

    The reason is required and comes from a closed list, so that "what is off
    the floor and why" is a report rather than a read of somebody's typing. A
    recall and a price query need telling apart without reading prose.
    """

    reason: str
    note: str = ""


class StockAdjust(BaseModel):
    product_id: int
    quantity_delta: int
    movement_type: str = "adjustment"  # receive | adjustment | return
    #: Why, from services/stock_reasons. Empty is allowed and is the honest
    #: answer for a movement nobody chose a reason for; anything not on the
    #: list is refused rather than stored.
    reason_code: str = ""
    reference: str = ""
    notes: str = ""
    batch_number: str = ""              # used when receiving stock
    expiry_date: Optional[date] = None  # used when receiving stock
    #: The script on screen when the correction was made, where there was one.
    #: It makes "was this script's stock corrected while it was dispensed" a
    #: fact the movement carries rather than a guess about timing.
    prescription_id: Optional[int] = None


class BatchOut(ORM):
    id: int
    product_id: int
    batch_number: str
    expiry_date: Optional[date] = None
    quantity_received: int
    quantity_remaining: int
    unit_cost: float
    reference: str
    # Optional because the COLUMN is optional. `received_at` carries
    # `default=datetime.utcnow`, which a reader takes for "always set" and
    # which only applies to an ORM insert: a batch that arrived through an
    # opening-stock import or a raw insert has NULL there quite legitimately.
    #
    # Declared as required, one such batch made the whole product page 500.
    # Not the batch, not the batches panel — the page, because a response
    # model that fails to serialise fails the entire response. A product a
    # pharmacy could not open, and a generic "something went wrong at our
    # end" that named nothing.
    received_at: Optional[datetime] = None
    product: Optional[ProductOut] = None


class BatchLite(ORM):
    batch_number: str
    expiry_date: Optional[date] = None


class AllocationOut(ORM):
    quantity: int
    batch: Optional[BatchLite] = None


class StockMovementOut(ORM):
    id: int
    product_id: int
    movement_type: str
    quantity_delta: int
    # Optional because every one of these columns is nullable, the same way
    # BatchOut.received_at was: `default=` applies to an ORM insert and to
    # nothing else, and one NULL in a required field does not blank a cell,
    # it 500s the whole list.
    balance_after: Optional[int] = None
    reference: Optional[str] = ""
    notes: Optional[str] = ""
    created_at: Optional[datetime] = None
    product: Optional[ProductOut] = None

    # WHO DID THIS, AND WHY, WHICH WAS RECORDED AND NEVER SHOWN.
    #
    # `reason_code`, `user_id` and `branch_id` have been written on every
    # movement since the adjustment dialog was built. None of them were in
    # this response, so the two questions anybody actually asks of a stock
    # movement — who moved it and why — could not be answered from the
    # screen that exists to answer them. The data was there the whole time.
    reason_code: Optional[str] = ""
    #: The reason in words, resolved server side from `stock_reasons` so the
    #: screen does not keep a second copy of the list that can drift.
    reason: Optional[str] = ""
    user_id: Optional[int] = None
    #: Who, by name. A staff id on a screen is not an answer to "who".
    user_name: Optional[str] = ""
    branch_id: Optional[int] = None
    branch_name: Optional[str] = ""
    #: The script that was on screen when this happened, where there was one.
    prescription_id: Optional[int] = None


class ProductDetail(BaseModel):
    """Everything the product record page renders, in one response."""
    product: ProductOut
    batches: list[BatchOut]
    movements: list[StockMovementOut]
    units_dispensed: int
    units_sold: int
    stock_value: float
    #: The figures a buyer decides on: packs and units, what this branch holds,
    #: average cost off the shelf rather than out of the catalogue, what is on
    #: order, and how many days of cover that is. Free-form because it is a
    #: computed view rather than a record, and naming each one here would mean
    #: two places to change every time the page learns another.
    shelf: dict = {}
    #: What this line has been priced at, and who moved it. A list of plain
    #: dictionaries for the same reason `shelf` is free form: it is a view
    #: built for the screen, and declaring every key here would mean two
    #: places to change.
    #:
    #: Declared at all because a response_model silently DROPS anything it
    #: does not name. Both of these were being computed on every request and
    #: thrown away on the way out, which reads as the feature not working.
    price_history: list[dict] = []
    #: Who this line was last bought from, and what was paid.
    buying: list[dict] = []
    #: Who to buy it from next time, and each supplier's actual record.
    sourcing: dict = {}
    #: Which shelves this line has lived on, and who moved it. Named here for
    #: the same reason as the two above: undeclared keys are dropped.
    bin_history: list[dict] = []


# ---------- prescriptions ----------
class PrescriptionItemCreate(BaseModel):
    product_id: int
    dosage_instructions: str = ""
    quantity: int = 1
    repeats_allowed: int = 0
    repeat_interval_days: int = 30
    auto_refill: bool = False
    # Diagnosis for this line — schemes reject a claim line without one.
    icd10_code: str = ""
    # Days this quantity should last. Schemes adjudicate on it, and it is what
    # makes a repeat due on the right date rather than a fixed interval.
    supply_days: int = 30
    no_claim: bool = False
    not_dispensed: bool = False
    # An authorised price set by hand, quoted rather than sent.
    #
    # The *price* never comes from the browser: this is the id of a record
    # written when somebody's code was accepted, and the server reads the figure
    # off that row. A client that simply named a price would have found the way
    # round the password.
    price_override_id: Optional[int] = None
    # And the same for what the scheme is asked to pay for this line. Quoted,
    # not named, for exactly the same reason: a browser free to say what a
    # funder is billed has gone round the code rather than through it.
    claim_override_id: Optional[int] = None
    # WHAT THIS LINE IS BILLED TO THE FUNDER AS, where it is not billed as
    # itself: a combination product sent as the ingredients it is made of,
    # because the funder has a code for each of those and none for the box.
    #
    # The money here is NOT a price and cannot become one. It is a proportion,
    # scaled onto the line's own claimable amount by
    # `claim_switch._split_evenly` when the claim is built, so nothing a
    # client sends in this list can change what the funder is asked for. That
    # is the same reasoning as the two fields above and the opposite
    # mechanism: those cannot be named, this one cannot matter.
    components: List["ClaimComponentIn"] = []


class ClaimComponentIn(BaseModel):
    product_id: int
    #: How much of the ingredient the funder is told about. Nought means "the
    #: same as the line", which is the ordinary case for a combination tablet.
    quantity: float = 0.0
    #: This ingredient's share. See the note above: a proportion, not a price.
    amount: float = 0.0


class PrescriptionCreate(BaseModel):
    patient_id: int
    # A draft may not have a prescriber yet — often the thing still being chased.
    doctor_id: Optional[int] = None
    date_prescribed: Optional[date] = None
    notes: str = ""
    # Save what has been captured so far and come back to it. The script takes
    # no Rx number and cannot be dispensed until it is finished.
    draft: bool = False
    items: list[PrescriptionItemCreate] = []


class PrescriptionRef(ORM):
    id: int
    rx_number: Optional[str] = None
    patient: Optional[PatientOut] = None


class PrescriptionItemOut(ORM):
    id: int
    product_id: int
    dosage_instructions: str
    quantity: int
    repeats_allowed: int
    repeats_used: int
    repeat_interval_days: int
    next_repeat_date: Optional[date] = None
    auto_refill: bool
    icd10_code: str = ""
    supply_days: int = 30
    no_claim: bool = False
    not_dispensed: bool = False
    #: A PRICE SOMEBODY SET BY HAND ON THIS LINE, per unit, and what the scheme
    #: was asked for. Both were on the row and neither was ever sent out, so
    #: every screen that copies a script - "Put these on a new script", "Same
    #: script, another patient" - rebuilt the basket at the shelf price and the
    #: dispenser had to notice. They are READ-ONLY here: a price only becomes
    #: real again behind a fresh authorisation, which is what `/price-overrides`
    #: is for. Null means "whatever the catalogue and the cover rule say today",
    #: which is what a repeat should do.
    unit_price_override: Optional[float] = None
    claim_override: Optional[float] = None
    product: Optional[ProductOut] = None
    prescription: Optional[PrescriptionRef] = None
    #: WHAT THIS LINE WAS BILLED TO THE FUNDER AS, where it was not billed as
    #: itself. Empty on all but a handful of lines.
    #:
    #: Read back so that re-opening a dispensed script SHOWS how it was
    #: claimed. A screen that re-opened the script without these would be
    #: quietly saying the line went to the funder as itself - and the next
    #: dispenser, seeing no ingredients, would re-do the work or claim it
    #: wrong. It is also what makes a repeat of a combination keep the
    #: arrangement that got it paid last month.
    components: list["ClaimComponentOut"] = []
    #: WHAT HAS ALREADY GONE OUT AGAINST THIS LINE, and it was never sent.
    #:
    #: Every screen that corrects a script needs it, and three of them
    #: already read `item.dispensings` as though it were here: the alter
    #: dialog styles a supplied row differently, badges it "N dispensed",
    #: and warns when every line on the script has gone - none of which has
    #: ever appeared, because the field was not on the wire. The console's
    #: Finish button reads it too, to know whether a press on a script
    #: opened through Alter is handing anything over or only writing a
    #: correction.
    #:
    #: The QUANTITY and nothing else. Who dispensed it, when, and against
    #: which sale are all real questions and all answered elsewhere; what
    #: these screens ask is "how much of this line has left the shelf", and
    #: a fuller object here would be a second place for the dispensing
    #: record to be read from.
    #:
    #: EAGERLY LOADED BY `_rx_loaded`. Left lazy this is a query per line on
    #: a list of a hundred scripts - the exact N+1 that comment is about.
    dispensings: list["DispensedSoFar"] = []


class DispensedSoFar(ORM):
    """How much of one line went out, once."""
    quantity: int = 0


class ClaimComponentOut(ORM):
    product_id: int
    quantity: float = 0.0
    amount: float = 0.0
    #: Named here so a screen reading a script back does not have to look up
    #: every ingredient to draw a list.
    name: str = ""


class PrescriptionOut(ORM):
    id: int
    rx_number: Optional[str] = None
    status: str = "active"
    draft_ref: str = ""
    patient_id: int
    doctor_id: Optional[int] = None
    date_prescribed: date
    notes: str
    items: list[PrescriptionItemOut] = []
    patient: Optional[PatientOut] = None
    doctor: Optional[DoctorOut] = None


class DispenseClaim(BaseModel):
    """Paid by medical aid, as chosen in Finish.

    The scheme and member number are what is on the card at the counter. Where
    they differ from the patient's record, or the patient had none, the record is
    updated with them when the script is dispensed. `hold` raises the claim
    without sending it — the scheme cannot be reached, or an authorisation is
    pending — and needs the reason.
    """
    medical_aid_id: int
    member_number: str
    dependent_code: str = "00"
    #: The dependant code of whoever actually collected, where that was not
    #: the patient.
    #:
    #: "any member on a medical aid should be able to take medicine for the
    #: other member... when John is sick, Peter should be able to go to the
    #: pharmacy, use John's medical aid card, and, using fingerprint, should
    #: be able to use his own fingerprint to bring John medicine."
    #:
    #: THE CLAIM DOES NOT MOVE. `dependent_code` above is still the patient's
    #: and is what the claim carries; this is only the record of who stood at
    #: the counter and whose print signed it. It is written to the claim's
    #: trail rather than onto the claim, because it is a fact about the
    #: collection and the thing a dispute turns on - "a pharmacy that cannot
    #: say who collected has no defence" - and not a figure the funder
    #: adjudicates.
    #:
    #: Blank on every script where the patient came themselves.
    collected_by: str = ""
    hold: bool = False
    hold_reason: str = ""
    #: The member's fingerprint, taken on the reader at this counter a moment
    #: ago, for a scheme that verifies members that way.
    #:
    #: IN TRANSIT ONLY. The shape is `BiometricCapture`, which is declared
    #: further down this file and so cannot be named here; the dispensing path
    #: validates it through that model. It is passed to the switch and nothing
    #: in RX5000 ever writes a template down - see `gateway.redact`, and
    #: `Patient`, which deliberately has no column for one.
    #:
    #: Absent on every claim to a scheme that does not ask for a print, which
    #: is most of them, and absent at a dispensary with no reader - where the
    #: funder's own documented bypass carries the claim instead. See
    #: `claim_switch.bypass_reason`.
    biometric: Optional[dict] = None

    #: Send it even though a claim today already carries one of these
    #: medicines for this member.
    #:
    #: THE COUNTER'S CALL, NOT THIS SOFTWARE'S. The hold it passes is a
    #: prediction about how a funder behaves, and a funder that refused a
    #: claim is holding nothing - so a second claim for the same medicine
    #: after a rejection is an ordinary thing to need. A pharmacist can see
    #: the patient, the script and the bag; this software can see neither.
    #: Recorded against the claim with their name when taken.
    claim_anyway: bool = False

    #: THE CLAIM WAS ALREADY MADE, ON THE FUNDER'S OWN PLATFORM, BY HAND.
    #:
    #: The pharmacy raised it on NH263 themselves - the switch was down, the
    #: scheme is one we do not route, an authorisation had to be argued on
    #: the phone - and what is wanted here is the record of it: the medicines,
    #: what the funder actually paid for each one, the shortfall for the till,
    #: and the stock movement. Nothing is sent. See
    #: `claims_engine.record_by_hand`.
    #:
    #: Mutually exclusive with `hold`, and the router refuses both at once
    #: rather than picking one: they are opposite claims about the same fact.
    manual: bool = False
    #: What the funder allowed, per line, IN THE FUND'S OWN CURRENCY.
    #:
    #: Keyed by product id, as a string, because that is what a JSON object
    #: gives us. The value is what the dispenser read off the funder's screen.
    #:
    #: A PRODUCT THAT IS NOT IN HERE IS NOT NOUGHT. A line the funder refused
    #: outright is 0.00 and is a fact; a line nobody has typed yet is absent
    #: and is the absence of one. The two fall to the patient in the same way
    #: and mean completely different things on the record, so they are stored
    #: differently - see `record_by_hand`.
    paid_by_line: dict[str, float] = Field(default_factory=dict)
    #: WHICH MONEY THOSE FIGURES ARE IN, SAID OUT LOUD.
    #:
    #: It used to be a convention: "the fund's currency", written in a
    #: docstring on one side of the wire and implemented in a React component
    #: on the other. Those two halves do not ship together. The backend
    #: deploys on every push; the console only reaches a till when somebody
    #: publishes a release AND the till installs it.
    #:
    #: So there was a four-day window - release 1.8.186 on 12 December 2026 to
    #: 1.8.214 at 20:27 on the 15th - where the server read these as the
    #: fund's money and every till was still sending the shop's. On a fund
    #: that settles in ZiG the funder's share came out a thirty-fifth of what
    #: was meant and the till asked the patient for the difference. Three
    #: claims, USD 228.29 over-asked, the largest of them 162.23 on a 194.00
    #: sale - the dispenser's own words were that the modal's shortfall was
    #: right and the recorded one was a number he could not understand.
    #:
    #: Stating it costs one field and makes that class of skew impossible: a
    #: client that says "these are dollars" is believed whatever the fund
    #: settles in. Empty means an older console that did not say, and the
    #: server keeps the old assumption and writes it on the trail, so the
    #: guess is visible instead of silent.
    paid_currency: str = ""
    #: The funder's own number for the claim they already hold.
    #:
    #: Their remittance will quote THEIR reference, not ours, so without this
    #: a manual claim can never match an advice line automatically and lands
    #: in the review queue by hand every month - see
    #: `claim_matching.candidates_for`, which now reads it. Asked for, not
    #: required: it is often on another screen and a dispensing must not stop
    #: for it.
    funder_reference: str = ""
    #: Why it was done by hand, in the dispenser's words. Kept because "the
    #: switch was down" and "this scheme does not route" are different
    #: problems and only one of them is ours to fix.
    manual_reason: str = ""


class DispenseRequest(BaseModel):
    item_ids: list[int]
    #: THIS IS A CORRECTION OF A SCRIPT, NOT A FRESH ISSUE OF ONE.
    #:
    #: Set by the console when the script was opened through Alter. It changes
    #: one thing and says why it changes it: the repeats check is a question
    #: about issuing a script AGAIN, and a correction is not a second issue.
    #:
    #: Reported from the counter: "COTRIMOXAZOLE: no repeats remaining (0/0).
    #: A fresh prescription is required." - said to a dispenser who was
    #: correcting the medicine on a script that had gone out once. `is_repeat`
    #: is true there purely because the line has a dispensing behind it, which
    #: is true of EVERY script anybody could want to correct. The rule was
    #: answering a question nobody asked and blocking the only people who
    #: could not get round it.
    #:
    #: It does not loosen anything else: the schedule, the hold, the stock and
    #: the claim are all asked exactly as before.
    altering: bool = False
    #: Send this bag to the till even though the same script's items are
    #: already sitting there unpaid.
    #:
    #: Off by default, and the dispenser only ever sees it after being told
    #: which sale is in the way. A further supply hours later is a real
    #: second bag - a balance that came in on the van, a part-supply the
    #: patient came back for - so the check predicts and says so rather than
    #: forbidding. Inside two minutes nothing is asked: that is one press
    #: arriving twice and the first sale is returned.
    send_anyway: bool = False
    # Blocking counter messages the pharmacist acknowledged at the counter, by
    # id. Recorded against this script in the dispensing user's name before the
    # guard runs, so a new script can be acknowledged and dispensed in one act.
    # Only ids actually blocking this dispensing are taken.
    acknowledged_message_ids: list[int] = []
    payment_method: str = "cash"  # settled at POS; sale created as pending
    #: How the patient said they would pay, if they said.
    #:
    #: A note from the dispenser to the cashier, not a payment: see
    #: `Sale.agreed_payment`. One of cash, card, mobile_money, medical_aid, or
    #: empty where nobody said - which is most scripts, and is not a gap.
    agreed_payment: str = ""
    #: Which account settles this bag, where the dispenser chose one. Carried
    #: from here because the dispensary is where a hospital's patient is
    #: identified, and the till would otherwise be guessing. Validated
    #: against the pharmacy's own accounts, never trusted.
    account_id: Optional[int] = None
    #: Print the receipt without naming the medicines. Decided at the
    #: dispensary, before anything prints, and carried on the sale so the
    #: till honours it too.
    receipt_private: bool = False
    # Hand over less than the script asks and owe the balance, keyed by
    # prescription item id. The patient pays for the whole quantity; what was
    # not handed over becomes a "to follow". Omit an item to supply it in full.
    supply: dict[int, int] = {}
    # What the patient was told, per item. Shown on the to-follow queue.
    promised_for: Optional[date] = None
    # Controlled-substance (S5/S6) compliance — required when the script
    # contains a dangerous drug; ignored otherwise.
    id_verified: bool = False
    id_number_seen: str = ""
    script_sighted: bool = False
    prescriber_verified: bool = False
    # The initials of the pharmacist who checked the dispensing. This replaced
    # the independent-witness requirement: a second member of staff standing
    # there to countersign is a rule that gets satisfied by whoever is nearest,
    # while an initial names the person who takes responsibility for the check.
    #
    # The column and the setting that requires it both existed already, and
    # nothing captured or enforced either — a dispensing recorded no initial at
    # all, on 1,047 rows.
    pharmacist_initial: str = ""
    compliance_notes: str = ""
    # What the patient was told, as keys from services/counselling.POINTS, and
    # anything the points cannot hold. Required when the pharmacy's setting
    # says so for this script; recorded whenever it is given.
    counselling_points: list[str] = []
    counselling_notes: str = ""
    # The code scanned off the pack for each line, by prescription item id. The
    # server resolves each one again and refuses a code that is not that line's
    # medicine, so a check cannot be claimed for the wrong pack.
    scanned_codes: dict[int, str] = {}
    # The expiry printed on the pack, by product id, for a line that can only go
    # out from stock with no expiry recorded. Written onto that stock before it
    # is drawn (helpers.date_undated_stock).
    pack_expiries: dict[int, date] = {}
    # The lot to take ahead of the rotation, by prescription item id, keyed the
    # same way as `scanned_codes` because it comes from the same act: a pack
    # scanned at the shelf that turns out not to be the front one. A lot that
    # IS the front one is not an override and passes without ceremony; any
    # other needs a reason below and a supervisor's password.
    batch_choice: dict[int, int] = {}
    batch_reason: str = ""
    batch_note: str = ""
    #: The photograph this script was filled from, where it was filled from
    #: one.
    #:
    #: IT TRAVELS WITH THE DISPENSING AND IT HAS TO. The paper is filed
    #: against the script before the claim is raised - and the claim is raised
    #: inside this request. Filing it afterwards, which is what the console
    #: did, meant `claim_switch` looked for a photograph that was not yet
    #: linked and found none: the funder received the generated claim copy and
    #: never the doctor's own writing, which is the whole second half of why
    #: the feature exists. The console's own call after dispensing cannot be
    #: early enough, because by then the claim is answered.
    capture_id: Optional[int] = None
    # Paid by medical aid, chosen at Finish. Absent, a patient with a scheme on
    # file is claimed automatically, as before.
    claim: Optional[DispenseClaim] = None
    #: Which lines the dispenser took OFF the claim at Finish, by prescription
    #: item id. The rest of the selected lines go to the funder.
    #:
    #: A SCRIPT IS NOT ALL-OR-NOTHING, and `PrescriptionItem.no_claim` has said
    #: so since it was added - "one line of a script can be cash while the rest
    #: is claimed" - but nothing could set it at the moment the decision is
    #: actually made, which is the moment the bag is handed over. So a mixed
    #: script had to be split into two scripts by hand, which is where mistakes
    #: come from.
    #:
    #: NONE IS NOT THE EMPTY LIST, and the difference matters. None means the
    #: client did not express an opinion, and the flags already on the rows are
    #: left exactly as they are; an empty list means the dispenser looked at
    #: every line and put none of them on the till. The desktop app updates on
    #: its own schedule, so a build that does not know about this field must not
    #: silently un-mark a line somebody marked cash on the script.
    not_on_aid: Optional[list[int]] = None
    #: What the counter should ask for, rounded by the dispenser.
    #:
    #: A FIGURE, not an amount to move by. The dispenser was looking at a
    #: shortfall and typed what to ask for instead; the server works out the
    #: difference against the figure the adjudication actually produced, which
    #: is the only one the till will collect. Sending the difference would
    #: round by the right amount off the wrong number on any script where the
    #: funder answered differently from the estimate.
    #:
    #: Null on every script where nobody rounded anything, which is every
    #: script with no shortfall and every pharmacy that has set the limit to
    #: zero. See services/rounding.py.
    round_to: Optional[float] = None


class SchedulePolicyOut(BaseModel):
    schedule: int
    # What a human sees: "S5" in South Africa, "PP10" in Zimbabwe. Display this,
    # never `schedule` — that is an internal ordinal, not a legal classification.
    code: str = ""
    label: str
    route: str
    requires_prescription: bool
    requires_pharmacist: bool
    register_entry: bool
    max_repeats: int
    max_repeat_months: int
    requires_id_verification: bool
    requires_script_sighted: bool
    requires_prescriber_verification: bool
    requires_witness: bool
    counselling_required: bool
    notes: str


class OTCLine(BaseModel):
    """One medicine on a counter sale."""
    product_id: int
    quantity: int = 1
    # The expiry printed on the pack, when this can only go out from stock with
    # no expiry recorded. Same question the dispensary and the till both ask.
    pack_expiry: Optional[date] = None
    #: A lot named at the shelf, to be taken ahead of the rotation.
    batch_id: Optional[int] = None
    batch_reason: str = ""
    batch_note: str = ""


class OTCSaleCreate(BaseModel):
    """A counter sale: one consultation, one payment, one or more medicines.

    It took a single `product_id`, because the screen that posted it was a
    one-medicine lane sitting behind its own tab. With the tabs gone the
    counter sale is the same basket as everything else, and a customer buying
    paracetamol and a cough syrup together is one consultation and one payment,
    not two sales that happen to be seconds apart.

    The single-product fields are still accepted and are folded into a one-line
    basket, so nothing that already posts this keeps working by accident rather
    than on purpose.
    """
    lines: list[OTCLine] = []
    product_id: Optional[int] = None
    quantity: int = 1
    pack_expiry: Optional[date] = None
    patient_id: Optional[int] = None
    customer_name: str = ""
    indication: str = ""
    counselling_given: bool = False
    referred_to_doctor: bool = False
    notes: str = ""
    payment_method: str = "cash"
    amount_tendered: float = 0.0
    #: A lot named at the shelf, to be taken ahead of the rotation. The front
    #: lot passes without ceremony; any other needs the reason and a
    #: supervisor's password.
    batch_id: Optional[int] = None
    batch_reason: str = ""
    batch_note: str = ""


class OTCSaleOut(ORM):
    id: int
    product_id: int
    quantity: int
    schedule: int
    patient_id: Optional[int] = None
    customer_name: str
    indication: str
    counselling_given: bool
    referred_to_doctor: bool
    notes: str
    sale_id: Optional[int] = None
    created_at: datetime
    product: Optional[ProductOut] = None
    patient: Optional[PatientOut] = None
    pharmacist: Optional[UserOut] = None


class OTCSaleResult(BaseModel):
    """What a counter sale produced: one payment, and its register rows.

    The endpoint used to return the single `OTCSale` row it had just written,
    which stopped being a whole answer the moment a sale could hold more than
    one medicine.
    """
    sale_id: int
    total: float
    change_due: float
    records: list[OTCSaleOut]


class DispensingOut(ORM):
    id: int
    quantity: int
    dispensed_at: datetime
    is_repeat: bool
    dispense_type: str
    schedule: int
    id_verified: bool
    id_number_seen: str
    script_sighted: bool
    prescriber_verified: bool
    compliance_notes: str
    # Who checked it. `witness` is kept so historical rows that recorded one
    # still show it, but nothing writes it any more: the initials replaced it.
    pharmacist_initial: str = ""
    dispensed_by: Optional[UserOut] = None
    witness: Optional[UserOut] = None


# ---------- currency ----------
class ExchangeRateCreate(BaseModel):
    currency_code: str
    units_per_base: float
    effective_from: Optional[datetime] = None
    source: str = "manual"
    note: str = ""


class ExchangeRateOut(ORM):
    id: int
    currency_code: str
    units_per_base: float
    effective_from: datetime
    source: str
    note: str
    created_by: Optional[UserOut] = None


class CurrencyOut(BaseModel):
    code: str
    symbol: str
    decimals: int
    rate: float
    is_base: bool


class CurrencyState(BaseModel):
    base: str
    currencies: list[CurrencyOut]
    multi_currency: bool


class TenderIn(BaseModel):
    """One payment on a sale. Several may be supplied to split a tender."""
    method: str = "cash"
    currency_code: str = ""       # defaults to the base currency
    amount: float = 0.0
    reference: str = ""
    #: Which EcoCash, which bank. Resolved from the method and the reference
    #: where the till does not send one, so older clients keep working.
    instrument: str = ""


class TenderOut(ORM):
    id: int
    method: str
    currency_code: str
    amount: float
    rate_used: float
    amount_in_base: float
    is_change: bool
    reference: str
    instrument: str = ""
    #: The instrument's name, resolved by the server.
    #:
    #: Sent beside the code rather than instead of it: the code is what the
    #: reconciliation groups by and what a filter is expressed in, and the name
    #: is what a column prints. Sending only the name would have moved the bug
    #: rather than fixed it. See `SaleTender.instrument_name`.
    instrument_name: str = ""


# ---------- POS ----------
class SaleItemIn(BaseModel):
    product_id: int
    quantity: int = 1
    # A price set by hand at the counter, quoted rather than sent.
    #
    # The id of a `PriceOverride` written when somebody's code was accepted; the
    # figure is read off that row. A till free to name its own price would have
    # walked round the code rather than through it.
    price_override_id: Optional[int] = None
    #: A lot named at the shelf, to be taken ahead of the rotation. Per line,
    #: because a basket holds several medicines and only one of them is
    #: usually the pack somebody is holding.
    batch_id: Optional[int] = None
    batch_reason: str = ""
    batch_note: str = ""


class CardTender(BaseModel):
    """Detail read off the terminal slip, needed to reconcile card takings."""
    card_auth_code: str = ""
    card_reference: str = ""
    card_last4: str = ""
    card_scheme: str = ""
    terminal_id: str = ""
    card_batch: str = ""


class SaleCreate(CardTender):
    patient_id: Optional[int] = None
    #: WHO IS BILLED, where that is not the patient. A hospital
    #: account pays for a real person's medicine; both are recorded,
    #: because choosing one of them loses something the pharmacy
    #: needs. Null on almost every sale ever rung up.
    account_id: Optional[int] = None
    items: list[SaleItemIn]
    payment_method: str = "cash"
    amount_tendered: float = 0.0
    loyalty_points_redeemed: int = 0
    # Split tender. When supplied this replaces payment_method/amount_tendered;
    # the single-tender fields remain for callers that do not need it.
    tenders: list[TenderIn] = []
    change_currency: str = ""
    # Hold the claim instead of sending it: the switch is down, or the member's
    # card is not present. The medicine goes out, the patient settles in full,
    # and the claim is submitted when it can be.
    claim_later: bool = False
    claim_later_reason: str = ""
    # Take less than is due and let the patient owe the rest.
    part_payment: bool = False
    part_payment_note: str = ""
    # Set by a till replaying a sale it took while offline. Same value on every
    # retry, which is what lets the server recognise a repeat.
    client_ref: str = ""
    taken_offline_at: Optional[datetime] = None
    #: WHO WAS STANDING AT THE TILL WHEN IT WAS TAKEN, on a sale the line was
    #: down for.
    #:
    #: Everywhere else the acting person travels as a signed `X-Actor` header,
    #: which the server mints and verifies. That cannot work for a queued
    #: sale: the header would be minted now and flushed in an hour, by which
    #: time it has expired - and a code cannot be checked at all without the
    #: server, so there was never anything to mint from.
    #:
    #: The choice is refuse to trade while the line is down, or write down who
    #: it was without having verified it. Refusing to trade is the wrong
    #: answer in a Zimbabwean pharmacy, so this is the other one, recorded as
    #: what it is: the audit row says `named`, not `confirmed`, and the
    #: difference is the point. `Dispensing.pharmacist_initial` already makes
    #: exactly this trade, for exactly this reason.
    #:
    #: ATTRIBUTION ONLY, AND NEVER AUTHORITY. Authority follows the named
    #: person everywhere else in the product, which is precisely why it must
    #: not follow this one: nothing has been checked, so honouring it would
    #: let a till claim a pharmacist's rights by typing a number. The
    #: permissions on a replayed sale stay the session's, which is the account
    #: that was signed in when the shop opened and is itself entitled to sell.
    #:
    #: Only honoured together with `taken_offline_at`. An online sale has a
    #: real header available and has no business naming anybody in a body.
    named_by_id: Optional[int] = None
    # The expiry printed on the pack, by product id, for a line that can only be
    # met from stock with no expiry recorded. Written onto that stock before it
    # is drawn, exactly as the dispensary does it — see services/pack_dates.
    pack_expiries: dict[int, date] = {}


class SaleAddItems(BaseModel):
    """Front-shop goods added to a bag the dispensary has already sent over.

    ONE RECEIPT, BECAUSE THERE IS ONE CUSTOMER.

    A patient collecting a script with a shortfall picks up a toothbrush on the
    way to the counter. Rung up separately that is two sales, two receipts and
    two card payments for one person standing in one queue — and if they pay by
    card, two bank charges the pharmacy carries.

    So the lines go onto the sale that is already waiting. The claim is left
    exactly as it was: the funder was asked about the medicine and is not asked
    about the toothbrush, which is why `claims_engine` is not called from here
    and why the patient's own share grows by the whole of what was added.
    """
    items: list[SaleItemIn]
    #: The expiry printed on the pack, by product id, exactly as on a new sale.
    pack_expiries: dict[int, date] = {}


class SaleItemOut(ORM):
    id: int
    product_id: int
    description: str
    quantity: int
    unit_price: float
    unit_cost: float = 0.0
    vat_rate: float
    line_total: float
    # How much of this line has come back over the counter, so the return
    # screen cannot offer more than is left and the sale reads honestly.
    quantity_returned: int = 0
    # Which script line this came from, where there was one. Exposed because a
    # sale that cannot be traced to what was prescribed cannot be queried, and
    # the per-line billing decisions live on the script.
    prescription_item_id: Optional[int] = None
    allocations: list[AllocationOut] = []


class ClaimOut(ORM):
    id: int
    claim_number: str
    amount_claimed: float
    amount_approved: float
    patient_liable: float
    status: str
    response_message: str
    #: WHO PAID. A receipt that says a scheme paid $12.40 and does not say
    #: which scheme is not a document anybody can argue a rejection from, and
    #: the claim number alone means nothing to the person holding the slip.
    #: The relationship is already on the model; only the number was sent.
    scheme_name: str = ""


class SaleOut(ORM):
    id: int
    sale_number: str
    #: Why it was taken back, where it was. Empty on a sale that was never
    #: voided AND on one voided before there was anywhere to record it - the
    #: till says which in words rather than drawing a blank, because "no
    #: reason recorded" and "voided for no reason" are different facts.
    void_reason: str = ""
    #: How the patient said they would pay, taken at the dispensary. Read by
    #: the till so the cashier knows what to have ready; never a statement
    #: that anything has been paid. See `Sale.agreed_payment`.
    agreed_payment: str = ""
    #: WHO IS BILLED, where that is not the patient. The till reads this off
    #: a waiting bag so the cashier is told whose account it goes on rather
    #: than having to know. Null on almost every sale.
    account_id: Optional[int] = None
    #: That account's name, so the till can say it without a second request.
    account_name: str = ""
    #: The script this came off, or empty for a counter sale. Derived on the
    #: model from the sale's own lines — see `Sale.rx_number` for why it is not
    #: a column. The till searches on it and shows it, because a bag on the
    #: counter is identified by the label stapled to it and that label says RX.
    rx_number: str = ""
    #: Who rang it up, and who took the money — two people on a dispensary sale,
    #: and each answers only for their own half of it.
    cashier_id: Optional[int] = None
    cashier_name: str = ""
    settled_by_id: Optional[int] = None
    #: Print it without naming the medicines. Travels with the sale so the
    #: till honours a choice the dispensary made.
    receipt_private: bool = False
    settled_by_name: str = ""
    settled_at: Optional[datetime] = None
    patient_id: Optional[int] = None
    created_at: datetime
    subtotal: float
    vat_amount: float
    total: float
    payment_method: str
    amount_tendered: float
    change_due: float
    #: What the counter is asked for, less what the arithmetic produced.
    #:
    #: Zero on almost every sale. A few cents either way on a scheme sale
    #: whose shortfall came out between the notes people actually carry: see
    #: `Sale.rounding`. The till shows it beside the figure, because a cashier
    #: asked for 7.40 against a claim that says 7.37 will be queried on it.
    rounding: float = 0.0
    #: What happened to the rounding that was asked for, in words.
    #:
    #: Set on the way out of a dispensing and nowhere else, so it is empty
    #: everywhere else and that is not a gap. It exists because the one case
    #: worth saying out loud cannot be read off the figure: a funder that
    #: answered differently from the estimate can leave the dispenser's chosen
    #: figure further away than the pharmacy allows, and then the exact figure
    #: stands. The screen says so rather than quietly showing a round number
    #: the till will not ask for.
    rounding_said: str = ""
    loyalty_points_earned: int
    loyalty_points_redeemed: int
    status: str
    card_auth_code: str = ""
    card_reference: str = ""
    card_last4: str = ""
    card_scheme: str = ""
    terminal_id: str = ""
    card_batch: str = ""
    currency_code: str = ""
    #: When this sale was moved onto the customer's account.
    #:
    #: A transferred sale stays `pending` — it is still unpaid, it has simply
    #: moved from "money expected at the door" to "money owed on an account".
    #: The column has been on the model since the transfer was written and was
    #: sent to nothing, so the screen had no way to tell the two apart and the
    #: button invited a second press that did nothing.
    transferred_at: Optional[datetime] = None
    #: THE BAG THIS ONE REPLACED, where it replaced one.
    #:
    #: Set only on a correction sent again from Alter. The counter has to be
    #: told the earlier sale is gone, or they go looking for it on the
    #: awaiting-payment list and find it voided with no explanation. Carries
    #: the sale it superseded and what was undone to get there - stock back
    #: on the shelf, a bill re-totalled or voided. Null on every ordinary
    #: dispensing, which is nearly all of them.
    #: See `services/correcting_the_bag.py`.
    superseded: Optional[dict] = None
    tenders: list[TenderOut] = []
    items: list[SaleItemOut] = []
    claim: Optional[ClaimOut] = None
    patient: Optional[PatientOut] = None


class CardReconcileRequest(BaseModel):
    csv_text: str
    date_from: Optional[date] = None
    date_to: Optional[date] = None


class ReconMatch(BaseModel):
    sale_id: int
    sale_number: str
    sale_total: float
    statement_amount: float
    difference: float
    matched_on: str
    auth_code: str = ""
    reference: str = ""
    statement_line: int
    created_at: datetime


class ReconStatementLine(BaseModel):
    line: int
    auth_code: str = ""
    reference: str = ""
    amount: float
    # NB: not named `date` — a Pydantic field whose name matches its own type
    # resolves the annotation against the class namespace, where the default has
    # already bound the name, silently turning Optional[date] into Optional[None].
    txn_date: Optional[date] = None
    last4: str = ""
    terminal: str = ""
    batch: str = ""


class ReconUnbanked(BaseModel):
    sale_id: int
    sale_number: str
    sale_total: float
    auth_code: str = ""
    reference: str = ""
    terminal_id: str = ""
    created_at: datetime


class CardReconciliation(BaseModel):
    statement_lines: int
    card_sales: int
    statement_total: float
    system_total: float
    variance: float
    matched: list[ReconMatch]
    mismatched: list[ReconMatch]
    missing_in_system: list[ReconStatementLine]
    missing_in_statement: list[ReconUnbanked]
    weak_matches: int
    warnings: list[str]


class PayRequest(CardTender):
    payment_method: str = "cash"
    #: Put this bag on an account at the till, where the dispensary
    #: did not. The customer says at the counter as often as at the
    #: dispensary - and on a front-shop basket there is no dispensary
    #: to have said it. Leaves the sale's own account alone when
    #: omitted, so a bag that arrived billed stays billed.
    account_id: Optional[int] = None
    amount_tendered: float = 0.0
    loyalty_points_redeemed: int = 0
    tenders: list[TenderIn] = []
    change_currency: str = ""
    # Hold the claim instead of sending it: the switch is down, or the member's
    # card is not present. The medicine goes out, the patient settles in full,
    # and the claim is submitted when it can be.
    claim_later: bool = False
    claim_later_reason: str = ""
    # Take less than is due and let the patient owe the rest. Needs a
    # pharmacist's authorisation, because the pharmacy is lending money.
    part_payment: bool = False
    part_payment_note: str = ""


# ---------- purchase orders ----------
class POItemIn(BaseModel):
    product_id: int
    quantity_ordered: int
    unit_cost: float = 0.0


class POCreate(BaseModel):
    supplier_id: int
    items: list[POItemIn]
    notes: str = ""


class ReceivedBatch(BaseModel):
    """One lot within a delivered line.

    A supplier sends three cartons of the same product from three lots. That
    is ONE order line and three batches, each with its own number and its own
    expiry, and it is the ordinary case rather than an exotic one. The
    receive body used to carry a single batch number per line, so two of the
    three had to be discarded or invented.
    """
    batch_number: str = ""
    expiry_date: Optional[date] = None
    #: In PACKS, like the order line it belongs to.
    quantity: int = 0
    #: good | damaged. A damaged lot is still received: the goods are ours the
    #: moment they are signed for, and writing them off at the door loses the
    #: claim against the wholesaler. It goes on the books and into quarantine.
    condition: str = "good"


class ReceiveLine(BaseModel):
    item_id: int
    #: How many PACKS actually arrived. None means "all of what is
    #: outstanding", which is the common case and what the old body meant.
    quantity: Optional[int] = None
    #: The single batch, kept because most deliveries are one lot and every
    #: existing caller sends it this way.
    batch_number: str = ""
    expiry_date: Optional[date] = None
    #: Or several, where the carton says so. Takes precedence when present.
    batches: list[ReceivedBatch] = []


class ReceiveOrderBody(BaseModel):
    lines: list[ReceiveLine] = []
    #: What is written on the driver's paperwork, captured at the back door
    #: because that is the only moment anybody has it in their hand. Kept
    #: verbatim on the goods receipt and never validated into anything.
    delivery_note: str = ""
    invoice_number: str = ""
    delivery_notes: str = ""


class SepBreach(BaseModel):
    """A line invoiced above the published maximum, noticed at goods receipt."""
    product_id: int
    product: str
    sep: float
    cost: float
    over: float
    packs: int
    says: str


class POItemOut(ORM):
    id: int
    product_id: int
    quantity_ordered: int
    quantity_received: int
    #: What the wholesaler says they will actually send, from their own
    #: portal. Optional and NOT coerced to nought: a line they have not
    #: answered is a different fact from one they have refused, and the
    #: receiving screen needs to tell them apart. Declared here because a
    #: response_model silently drops what it does not name, which would have
    #: made the whole supplier acknowledgement invisible to staff.
    quantity_confirmed: Optional[int] = None
    unit_cost: float
    product: Optional[ProductOut] = None


class POOut(ORM):
    id: int
    order_number: str
    supplier_id: int
    status: str
    created_at: datetime
    received_at: Optional[datetime] = None
    notes: str
    items: list[POItemOut] = []
    supplier: Optional[SupplierOut] = None
    #: When the order actually left, who sent it, and the address it went to.
    #: Declared here for the same reason as the note below: a response_model
    #: silently drops what it does not name, and an order that says "sent"
    #: with no evidence of sending is the state this was built to remove.
    sent_at: Optional[datetime] = None
    sent_by_id: Optional[int] = None
    sent_to: str = ""
    #: Who raised it and who signed it off. The control is that they differ.
    created_by_id: Optional[int] = None
    approved_by_id: Optional[int] = None
    approved_at: Optional[datetime] = None
    approved_value: float = 0.0
    #: What the wholesaler said back on their own link: that they have the
    #: order, when it is coming, and anything they needed to add. Same
    #: reason for being declared: undeclared is invisible.
    acknowledged_at: Optional[datetime] = None
    promised_date: Optional[date] = None
    supplier_note: str = ""
    #: Lines invoiced above the published maximum, noticed as they were booked
    #: in. Declared here because a response_model silently DROPS what it does
    #: not name, and this exact mistake has already cost this codebase a
    #: feature that was computed on every request and thrown away on the way
    #: out. Empty on every receipt that is priced properly, which is most.
    sep_breaches: list[SepBreach] = []
    #: The delivery document this receipt raised, so the screen can say it
    #: while the driver's note is still on the counter. Declared for the same
    #: reason as the line above.
    grv_number: str = ""


# ---------- register ----------
class RegisterEntryOut(ORM):
    id: int
    schedule: int
    entry_type: str
    quantity_delta: int
    balance_after: int
    reference: str
    created_at: datetime
    product: Optional[ProductOut] = None
    patient: Optional[PatientOut] = None
    doctor: Optional[DoctorOut] = None


# ---------- messages ----------
class MessageCreate(BaseModel):
    patient_id: int
    channel: str = "sms"
    subject: str = ""
    body: str
    message_type: str = "custom"


class MessageOut(ORM):
    id: int
    patient_id: int
    channel: str
    message_type: str
    subject: str
    body: str
    status: str
    detail: str
    scheduled_for: datetime
    sent_at: Optional[datetime] = None
    patient: Optional[PatientOut] = None


# ---------- shifts / cash-up ----------
class ShiftOpen(BaseModel):
    #: None means "not counted", which is a different fact from 0.00. See
    #: models.Shift.opening_float.
    opening_float: Optional[float] = None
    # Which physical till and drawer this run belongs to. Asked at the start
    # rather than at cash-up, because a run number that only exists after the
    # money is counted cannot be printed on anything that happened during it.
    till_no: str = ""
    draw_no: str = ""


class ShiftClose(BaseModel):
    counted_cash: Optional[float] = None
    notes: str = ""


class ShiftOut(ORM):
    id: int
    user_id: int
    opened_at: datetime
    closed_at: Optional[datetime] = None
    #: None where the drawer was never counted. Not 0.00.
    opening_float: Optional[float] = None
    counted_cash: Optional[float] = None
    #: When the drawer was counted, which `closed_at` does not say. A shift
    #: can be closed by other means; only a counted one has a sheet to print,
    #: and the screen must not offer one for a run that has none.
    counted_at: Optional[datetime] = None
    #: Both None on a drawer whose float nobody counted: there is no figure it
    #: should have held, so there is no amount it is over or short by. See
    #: models.Shift.opening_float.
    expected_cash: Optional[float] = None
    variance: Optional[float] = None
    card_total: float
    medical_aid_total: float
    sales_count: int
    notes: str
    status: str
    # Till / Run / Draw. Returned so the cashier is told their run number when
    # the shift opens — it was allocated and then never reported, which meant
    # nobody could quote the number the cash-up is keyed on.
    till_no: str = ""
    run_number: int = 0
    draw_no: str = ""
    #: Whose drawer it is - the person who opened it and is answerable for it.
    user: Optional[UserOut] = None
    #: AND WHO ACTUALLY COUNTED IT, which is not the same person.
    #:
    #: A till operator may now close any drawer at the shop they work in,
    #: because the rule that said otherwise produced five open drawers on one
    #: physical till at Chinamano - the operator on duty could not close the
    #: one that was there, so they opened another. What makes that safe is
    #: that the count carries the counter's own name.
    #:
    #: It was stored from the start and reached the printed slip and the shift
    #: detail page, and it was missing from exactly the screen somebody scans
    #: to see the day's drawers. A fact kept but not shown is not tracked.
    #: The relationship already existed on the model; only this was missing.
    counted_by: Optional[UserOut] = None


# ---------- audit ----------
class AuditLogOut(ORM):
    id: int
    user_id: Optional[int] = None
    username: str
    action: str
    path: str
    summary: str
    status_code: int
    ip_address: str
    created_at: datetime

    # WHO WAS REALLY DOING THIS.
    #
    # The model has carried this since impersonation was built, with a comment
    # saying an impersonated action "has to name both people or the audit log
    # is actively misleading, which is worse than not having one". It was not
    # in this response, so the log was exactly that: a row written while head
    # office was signed in as a branch cashier is indistinguishable from one
    # that cashier wrote themselves.
    #
    # That is the single worst thing an audit log can get wrong, because the
    # whole point of it is answering "who did this" when somebody disputes it.
    acted_as_id: Optional[int] = None
    acted_as: str = ""

    # WHO WAS STANDING AT THE KEYBOARD, which on a shared till is not whose
    # session it was. See models.AuditLog and services/at_the_counter.py.
    #
    # `actor_basis` is carried alongside deliberately. A name with no
    # provenance invites the reader to treat every row as equally certain,
    # and they are not: a code was checked for some of them, a name was
    # tapped while the line was down for others, and for everything written
    # before this existed there was only ever the session. The screen says
    # which, because a trail that overstates what it knows is worse than one
    # that admits the gap.
    actor_id: Optional[int] = None
    actor_name: str = ""
    actor_basis: str = ""


# ---------- admin: price import & backups ----------
class PriceImportRequest(BaseModel):
    csv_text: str
    apply: bool = False        # False = dry-run preview
    update_cost: bool = True
    update_selling: bool = True


class PriceImportLine(BaseModel):
    row: int
    key: str
    product_name: str = ""
    matched: bool
    old_cost: Optional[float] = None
    new_cost: Optional[float] = None
    old_price: Optional[float] = None
    new_price: Optional[float] = None
    # The published ceiling and the molecule's reference price. Shown separately
    # from the selling price because they are not the same decision: one is what
    # the pharmacy charges, the other is the most it is allowed to.
    old_sep: Optional[float] = None
    new_sep: Optional[float] = None
    old_mmap: Optional[float] = None
    new_mmap: Optional[float] = None
    message: str = ""


class PriceImportResult(BaseModel):
    applied: bool
    total_rows: int
    matched: int
    unmatched: int
    updated: int
    lines: list[PriceImportLine]


class BackupOut(BaseModel):
    filename: str
    size_bytes: int
    created_at: datetime
    # Whether this file was opened and proven restorable, not merely
    # whether it was written.
    verified: bool = False
    checked_at: Optional[datetime] = None
    problem: str = ""


# ---------- labels ----------
# `ORM`, NOT `BaseModel`, AND THIS IS WHY.
#
# Every `str = ""` below is fed from a column that may be NULL, and a default
# only applies when the key is MISSING - an explicit None still fails
# validation. A patient with no identity number on file therefore 500'd the
# whole labels call, so NOTHING on that script could be printed at all: not the
# line with the blank, not the other three. The counter saw a fault mark and a
# queue, which is how this was reported.
#
# `ORM` already turns a NULL scalar into empty text and leaves `Optional`
# fields alone, so this fixes the field that fired AND the dozen beside it
# that had not yet met a null. Fixing `patient_id_number` on its own would
# have been waiting for the next one.
class LabelOut(ORM):
    patient_name: str
    patient_id_number: str = ""
    rx_number: str
    product_name: str
    strength: str = ""
    dosage_form: str = ""
    quantity: int
    dosage_instructions: str
    warnings: str = ""
    schedule: int = 0
    #: What the law here calls that schedule, and what belongs on the sticker:
    #: "S4" in South Africa, "PP" in Zimbabwe. The label printed `S{schedule}`,
    #: so a Harare pharmacy was putting a South African classification on a box
    #: it hands to a patient. The number is an internal ordinal; this is the
    #: classification.
    schedule_code: str = ""
    batch_number: str = ""
    #: WHAT GOES WHERE THE BATCH AND EXPIRY WOULD BE WHEN THERE IS NO RECORD
    #: OF EITHER. A label is never refused over them - see the note in
    #: routers/prescriptions_router.py - so these carry the words instead, and
    #: a blank is never left to be read as "checked, nothing to report".
    batch_note: str = ""
    expiry_note: str = ""
    #: WHAT TO PRINT WHERE THE BATCH WOULD GO, when there is no batch to name
    #: and there never was one. A dispensing imported from the previous system
    #: has no sale line and no batch allocation - the importers write
    #: `Dispensing` rows directly - so no label for any pre-RX5000 script could
    #: ever print, and the same is true of a line whose stock was adjusted by
    #: hand. Refusing those is refusing for ever over data that was never
    #: captured: a queue at a counter in exchange for nothing.
    #:
    #: So they print, and they say so on the sticker rather than leaving the
    #: line off: a box with no batch line reads as a box whose batch nobody
    #: thought to check, and the two are not the same thing.
    batch_note: str = ""
    #: Who made it. A patient reacting to a medicine, and a recall, both start
    #: with the manufacturer and the batch; the box has both and the sticker
    #: covering the box had neither.
    manufacturer: str = ""
    expiry_date: Optional[date] = None
    repeats_remaining: int = 0
    next_repeat_date: Optional[date] = None
    doctor_name: str = ""
    dispensed_by: str = ""
    dispensed_at: datetime
    pharmacy_name: str
    pharmacy_reg_no: str
    pharmacy_address: str = ""
    pharmacy_phone: str = ""
    # Which item of how many, so a patient with four boxes can tell whether one
    # is missing, and the practice number the prescriber is registered under.
    item_number: int = 1
    item_count: int = 1
    # Whether this label may be printed at all, and if not, why — in words a
    # dispenser can act on. A medicine label that cannot name its batch and
    # expiry is refused rather than printed with those lines missing: they are
    # what a recall is traced by (CareXpress To-Be blueprint §5 and §7).
    printable: bool = True
    blocked_reason: str = ""
    doctor_practice_no: str = ""
    unit_price: float = 0.0
    line_total: float = 0.0
    # The branch that actually handed the medicine over, which on a chain is not
    # the same as the company on the licence. A patient telephoning about a box
    # rings the shop they collected it from, so the sticker has to carry that
    # shop's address, its number and its code — not head office's.
    branch_code: str = ""
    branch_name: str = ""
    branch_address: str = ""
    branch_phone: str = ""
    branch_reg_no: str = ""
    #: Which physical label this is of how many for the same item, e.g. a
    #: hundred tablets split across two boxes.
    dispensing_id: Optional[int] = None


# ==================== CRM ====================
class CompanyBase(BaseModel):
    name: str
    account_type: str = "business"
    phone: str = ""
    email: str = ""
    address: str = ""
    vat_number: str = ""
    credit_terms_days: int = 30
    owner_id: Optional[int] = None
    status: str = "active"
    notes: str = ""


class CompanyOut(ORM, CompanyBase):
    id: int
    created_at: datetime
    owner: Optional[UserOut] = None


class ContactBase(BaseModel):
    first_name: str
    last_name: str
    job_title: str = ""
    email: str = ""
    phone: str = ""
    company_id: Optional[int] = None
    patient_id: Optional[int] = None
    lifecycle_stage: str = "lead"
    source: str = ""
    owner_id: Optional[int] = None
    marketing_opt_in: bool = False
    notes: str = ""


class CompanyLite(ORM):
    id: int
    name: str
    account_type: str = "business"


class ContactOut(ORM, ContactBase):
    id: int
    created_at: datetime
    company: Optional[CompanyLite] = None
    owner: Optional[UserOut] = None


class ContactLite(ORM):
    id: int
    first_name: str
    last_name: str
    email: str = ""
    phone: str = ""


class DealBase(BaseModel):
    title: str
    company_id: Optional[int] = None
    contact_id: Optional[int] = None
    value: float = 0.0
    stage: str = "new"
    probability: int = 10
    expected_close_date: Optional[date] = None
    owner_id: Optional[int] = None
    source: str = ""
    notes: str = ""


class DealOut(ORM, DealBase):
    id: int
    lost_reason: str = ""
    campaign_id: Optional[int] = None
    created_at: datetime
    closed_at: Optional[datetime] = None
    company: Optional[CompanyLite] = None
    contact: Optional[ContactLite] = None
    owner: Optional[UserOut] = None
    items: list["DealItemOut"] = []


class DealStageUpdate(BaseModel):
    stage: str
    lost_reason: str = ""


class ActivityBase(BaseModel):
    activity_type: str = "note"
    subject: str
    body: str = ""
    due_at: Optional[datetime] = None
    company_id: Optional[int] = None
    contact_id: Optional[int] = None
    deal_id: Optional[int] = None
    ticket_id: Optional[int] = None
    patient_id: Optional[int] = None


class ActivityOut(ORM, ActivityBase):
    id: int
    completed_at: Optional[datetime] = None
    created_at: datetime
    owner: Optional[UserOut] = None
    company: Optional[CompanyLite] = None
    contact: Optional[ContactLite] = None


# ---------- leads ----------
class LeadBase(BaseModel):
    first_name: str
    last_name: str
    company_name: str = ""
    job_title: str = ""
    email: str = ""
    phone: str = ""
    source: str = ""
    interest: str = ""
    estimated_value: float = 0.0
    owner_id: Optional[int] = None
    campaign_id: Optional[int] = None
    marketing_opt_in: bool = False


class LeadOut(ORM, LeadBase):
    id: int
    status: str
    rating: str
    score: int
    disqualified_reason: str = ""
    converted_at: Optional[datetime] = None
    converted_company_id: Optional[int] = None
    converted_contact_id: Optional[int] = None
    converted_deal_id: Optional[int] = None
    created_at: datetime
    owner: Optional[UserOut] = None


class LeadStatusUpdate(BaseModel):
    status: str
    disqualified_reason: str = ""


class LeadConvert(BaseModel):
    create_company: bool = True
    create_deal: bool = True
    deal_title: str = ""
    deal_value: Optional[float] = None
    account_type: str = "business"


class LeadConvertResult(BaseModel):
    lead_id: int
    company_id: Optional[int] = None
    contact_id: int
    deal_id: Optional[int] = None


class DuplicateWarning(BaseModel):
    field: str
    value: str
    existing_type: str
    existing_id: int
    existing_label: str


class LeadScoreFactor(BaseModel):
    label: str
    points: int
    max: int
    group: str


class LeadScoreExplanation(BaseModel):
    score: int
    raw_score: int
    rating: str
    capped: bool
    factors: list[LeadScoreFactor]


class LeadBulkAssign(BaseModel):
    lead_ids: list[int]
    owner_id: int


# ---------- deal line items & quotes ----------
class DealItemIn(BaseModel):
    product_id: Optional[int] = None
    description: str = ""
    quantity: int = 1
    unit_price: float = 0.0
    discount_percent: float = 0.0


class DealItemOut(ORM):
    id: int
    product_id: Optional[int] = None
    description: str
    quantity: int
    unit_price: float
    discount_percent: float
    line_total: float
    product: Optional[ProductOut] = None


class QuoteCreate(BaseModel):
    valid_days: int = 30
    terms: str = ""


class QuoteOut(ORM):
    id: int
    quote_number: str
    deal_id: int
    version: int
    status: str
    valid_until: Optional[date] = None
    subtotal: float
    vat_amount: float
    total: float
    terms: str
    created_at: datetime
    sent_at: Optional[datetime] = None
    decided_at: Optional[datetime] = None
    created_by: Optional[UserOut] = None


# ---------- templates & automation ----------
class EmailTemplateBase(BaseModel):
    name: str
    category: str = "general"
    channel: str = "email"
    subject: str = ""
    body: str = ""


class EmailTemplateOut(ORM, EmailTemplateBase):
    id: int
    created_at: datetime


class AutomationRuleBase(BaseModel):
    name: str
    rule_type: str
    trigger_field: str = ""
    trigger_value: str = ""
    action: str = ""
    action_value: str = ""
    active: bool = True
    sort_order: int = 100


class AutomationRuleOut(ORM, AutomationRuleBase):
    id: int
    times_fired: int
    created_at: datetime


# ---------- web-to-lead / web-to-case ----------
class WebLeadIn(BaseModel):
    first_name: str
    last_name: str
    company_name: str = ""
    email: str = ""
    phone: str = ""
    interest: str = ""
    source: str = "web"
    marketing_opt_in: bool = False


class WebCaseIn(BaseModel):
    name: str
    email: str = ""
    phone: str = ""
    subject: str
    description: str = ""
    category: str = "query"


# ---------- marketing ----------
class SegmentOut(BaseModel):
    key: str
    label: str
    description: str
    size: int


class CampaignCreate(BaseModel):
    name: str
    channel: str = "sms"
    segment: str = "all_patients"
    subject: str = ""
    body: str


class CampaignOut(ORM):
    id: int
    name: str
    channel: str
    segment: str
    subject: str
    body: str
    status: str
    audience_size: int
    sent_count: int
    failed_count: int
    created_at: datetime
    sent_at: Optional[datetime] = None
    created_by: Optional[UserOut] = None


# ---------- help desk ----------
class TicketCreate(BaseModel):
    subject: str
    description: str = ""
    category: str = "query"
    priority: str = "normal"
    channel: str = "walk_in"
    patient_id: Optional[int] = None
    contact_id: Optional[int] = None
    company_id: Optional[int] = None
    assigned_to_id: Optional[int] = None


class TicketUpdate(BaseModel):
    status: Optional[str] = None
    priority: Optional[str] = None
    category: Optional[str] = None
    assigned_to_id: Optional[int] = None
    satisfaction: Optional[int] = None


class TicketMessageCreate(BaseModel):
    body: str
    from_customer: bool = False
    internal_note: bool = False


class TicketMessageOut(ORM):
    id: int
    from_customer: bool
    internal_note: bool
    body: str
    created_at: datetime
    author: Optional[UserOut] = None


class TicketOut(ORM):
    id: int
    ticket_number: str
    subject: str
    description: str
    category: str
    priority: str
    status: str
    channel: str
    patient_id: Optional[int] = None
    created_at: datetime
    due_at: Optional[datetime] = None
    first_response_at: Optional[datetime] = None
    resolved_at: Optional[datetime] = None
    satisfaction: Optional[int] = None
    patient: Optional[PatientOut] = None
    contact: Optional[ContactLite] = None
    company: Optional[CompanyLite] = None
    assigned_to: Optional[UserOut] = None
    messages: list[TicketMessageOut] = []


# ---------- AI ----------
class AIAskRequest(BaseModel):
    question: str


class AIInteractionRequest(BaseModel):
    patient_id: int
    product_ids: list[int]


class AITextResponse(BaseModel):
    text: str
    enabled: bool = True

# ---------- claiming ----------
class DiagnosisCodeOut(ORM):
    id: int
    code: str
    description: str
    chapter: str = ""
    valid_primary: bool = True


class PayOfficeBase(BaseModel):
    code: str
    name: str
    submission: str = "manual"
    contact: str = ""
    phone: str = ""
    email: str = ""
    active: bool = True


class PayOfficeOut(ORM, PayOfficeBase):
    id: int


class FeeTierIn(BaseModel):
    up_to: Optional[float] = None
    percentage: float = 0.0
    fixed_fee: float = 0.0
    min_fee: float = 0.0
    max_fee: Optional[float] = None


class FeeTierOut(ORM, FeeTierIn):
    id: int


class FeeModelCreate(BaseModel):
    code: str
    name: str
    basis: str = "sep"
    vat_on_fee: bool = True
    apply_mmap: bool = False
    notes: str = ""
    active: bool = True
    tiers: list[FeeTierIn] = []


class FeeModelOut(ORM):
    id: int
    code: str
    name: str
    basis: str
    vat_on_fee: bool
    apply_mmap: bool
    notes: str = ""
    active: bool
    tiers: list[FeeTierOut] = []


class PriceItem(BaseModel):
    product_id: int
    quantity: int = 1


class PriceRequest(BaseModel):
    items: list[PriceItem]
    medical_aid_id: Optional[int] = None


class PricedLineOut(BaseModel):
    product_id: int
    description: str
    quantity: int
    base_price: float
    mmap_cap: float
    mmap_excess: float
    medicine_portion: float
    dispensing_fee: float
    markup: float
    gross: float
    discount: float
    levy: float
    claimable: float
    patient_portion: float
    fee_model: str
    basis: str
    notes: str = ""


class PricedBasket(BaseModel):
    lines: list[PricedLineOut]
    gross: float
    dispensing_fee: float
    discount: float
    levy: float
    mmap_excess: float
    claimable: float
    patient_portion: float
    scheme: Optional[str] = None
    fee_model: Optional[str] = None


class ClaimBatchCreate(BaseModel):
    pay_office_id: int
    date_from: Optional[date] = None
    date_to: Optional[date] = None
    notes: str = ""


class BatchSettlement(BaseModel):
    amount: float
    reference: str = ""


class ClaimBatchOut(ORM):
    id: int
    batch_number: str
    pay_office_id: int
    status: str
    claim_count: int
    total_gross: float
    total_discount: float
    total_levy: float
    total_claimed: float
    total_settled: float
    period_from: Optional[datetime] = None
    period_to: Optional[datetime] = None
    submitted_at: Optional[datetime] = None
    settled_at: Optional[datetime] = None
    reference: str = ""
    notes: str = ""
    created_at: datetime
    pay_office: Optional[PayOfficeOut] = None


class ClaimBatchDetail(BaseModel):
    batch: ClaimBatchOut
    shortfall: float
    claims: list[ClaimOut] = []


class FormularyCreate(BaseModel):
    code: str
    name: str
    default_rule: str = "covered"     # covered = open, excluded = closed
    active: bool = True
    notes: str = ""


class FormularyOut(ORM):
    id: int
    code: str
    name: str
    default_rule: str
    active: bool
    notes: str = ""


class FormularyEntryIn(BaseModel):
    product_id: int
    status: str = "covered"
    reference_price: float = 0.0
    max_quantity: int = 0
    requires_authorisation: bool = False
    note: str = ""


class FormularyEntryOut(ORM, FormularyEntryIn):
    id: int
    formulary_id: int
    product: Optional[ProductOut] = None


class CoverageAlternative(BaseModel):
    product_id: int
    name: str
    strength: str
    status: str
    unit_price: float
    saving: float


class CoverageLine(BaseModel):
    product_id: int
    product: str
    status: str
    claimable: bool
    reason: str
    reference_price: float = 0.0
    max_quantity: int = 0
    quantity_exceeded: bool = False
    requires_authorisation: bool = False
    formulary: str = ""
    alternatives: list[CoverageAlternative] = []


class CoverageReport(BaseModel):
    scheme: Optional[str] = None
    formulary: Optional[str] = None
    lines: list[CoverageLine]
    all_claimable: bool
    blocked_count: int
    authorisation_required: bool


# ---------- compounding ----------
class MixtureIngredientIn(BaseModel):
    product_id: int
    quantity: float = 1.0
    unit: str = "ml"
    note: str = ""
    # WHAT THE FORMULA ACTUALLY SAYS. A preparation saved as "0.5g of this,
    # 49.5g of that" can only ever be made at fifty grams: the next person who
    # needs two hundred has to work backwards to the percentage first. Saved as
    # "1 per cent, and base to make up", it is a formula and it scales.
    percent: Optional[float] = None
    qs: bool = False
    calculated_quantity: Optional[float] = None


class MixtureIngredientOut(ORM, MixtureIngredientIn):
    id: int
    product: Optional[ProductOut] = None


class MixtureCreate(BaseModel):
    code: str
    name: str
    form: str = "mixture"
    yield_quantity: float = 1.0
    yield_unit: str = "ml"
    # w/w, w/v or v/v. One per cent is 1g in 100g of a cream and 1g in 100ml of
    # a solution, so a preparation whose strengths are percentages cannot be
    # worked out at all until this is said.
    basis: Optional[str] = None
    route: Optional[str] = None
    compounding_fee: float = 0.0
    shelf_life_days: int = 30
    method: str = ""
    directions: str = ""
    active: bool = True
    ingredients: list[MixtureIngredientIn] = []


class MixtureOut(ORM):
    id: int
    code: str
    name: str
    form: str
    # NULLABLE IN THE TABLE AND NOT HERE, WHICH TOOK THE WHOLE LIST DOWN.
    #
    # Nothing requires a yield on the way in and the column has always
    # allowed null, so a formula loaded from another system arrives without
    # one. Declared as a bare float, that one row failed validation and
    # `GET /mixtures` answered 500 for the ENTIRE formula book - not a gap in
    # a column, the whole screen. A schema has to admit what its column
    # admits.
    #
    # Carried as null rather than coerced to 0: a batch that yields nothing
    # is a claim, and this is the absence of one. `yieldSays` in
    # `Compounding.tsx` puts it in words wherever it is shown.
    yield_quantity: Optional[float] = None
    yield_unit: str
    basis: Optional[str] = None
    route: Optional[str] = None
    compounding_fee: float
    shelf_life_days: int
    method: str = ""
    directions: str = ""
    active: bool
    ingredients: list[MixtureIngredientOut] = []


# ---------- clearinghouse gateway ----------
class ClientCredentials(BaseModel):
    grant_type: str = "client_credentials"
    client_id: str
    client_secret: str


class TokenGrant(BaseModel):
    access_token: str
    token_type: str = "Bearer"
    expires_in: int


class GatewayProvider(BaseModel):
    ahfoz_number: str
    bhasco_code: str = ""


class GatewayMember(BaseModel):
    policy_number: str
    dependent_code: str = "00"
    first_name: str = ""
    last_name: str = ""
    national_id: str = ""


class BiometricCapture(BaseModel):
    """One fingerprint impression, in transit only.

    It arrives from the till's reader, goes to the switch, and is redacted
    before anything is recorded. Nothing in RX5000 stores a template.
    """
    template: str = ""
    format: str = ""
    quality: Optional[int] = None
    finger: str = "right_index"
    device_id: str = ""


class EligibilityRequest(BaseModel):
    funder_id: str
    switch_id: str = ""
    provider: GatewayProvider
    member: GatewayMember
    biometric: Optional[BiometricCapture] = None


class Benefit(BaseModel):
    """One pot of cover, with its own remaining balance.

    A funder that publishes cover this way does not have an overall limit to
    publish. See `services/nexus_member.py`: a member with $40 of chronic
    medicine left and $300 of dental cover cannot buy $340 of anything, so the
    balances are carried as they arrive and never added up.
    """
    code: str
    description: str = ""
    currency: str = ""
    #: None where the funder published the benefit without a balance, which is
    #: different from a balance of nothing.
    balance: Optional[float] = None
    quantity_left: Optional[float] = None


class BenefitDetails(BaseModel):
    """What is left, in whichever of the two shapes the funder publishes.

    One limit and a balance against it, which is what AHFoZ funders send, or a
    list of benefits each with its own balance, which is what NH263 send. The
    fields are optional because a null is the only honest way to say "this
    funder does not publish that", and a zero in a limit reads as "no cover"
    while a zero in a co-payment reads as "nothing to pay" - both of which are
    assertions nobody made.
    """
    global_limit: Optional[float] = None
    available_balance: Optional[float] = None
    co_payment_required: Optional[bool] = None
    co_payment_percentage: Optional[float] = None
    benefits: list[Benefit] = []
    #: What a screen says where there is no overall figure to show. Never a
    #: dash: the absence of a number is a fact about the funder and has to be
    #: readable as one.
    said: str = ""


class MemberStanding(BaseModel):
    """Whether the membership is in force, and who the beneficiary is."""
    standing: str = ""                   # ACTIVE | LAPSED | SUSPENDED | TERMINATED
    said: str = ""
    funder_name: str = ""
    product_name: str = ""
    member: dict = {}
    beneficiaries_on_policy: int = 0
    #: The dependant code their platform answered under, where it differed from
    #: the one on file and the record was corrected to match. Empty when the
    #: code on file was right, which is the ordinary case.
    #:
    #: It is published because a dispenser holding the card should be told the
    #: two disagreed rather than have it changed under them.
    dependant_code_corrected: str = ""
    #: The membership number they answered on, where it differed from the one
    #: on file and the record was corrected to match - the dependant code
    #: taken off the end of a glued "2015582351-00". Published for the same
    #: reason as the code above: the console reads the card off its own state
    #: and must be told when the funder has disowned it.
    membership_number_corrected: str = ""
    #: THE PAIR THEY ANSWERED ON, stated always and not only on a difference.
    #: This lookup asks per (number, dependant code) and tries several of
    #: each, so "which beneficiary did we ask about" is a real question with a
    #: real answer, and it is the first thing worth knowing when the funder
    #: then refuses a fingerprint for no stated reason.
    asked_under: str = ""
    asked_number: str = ""
    #: Every pair that was put to them, in order, ending with the one that
    #: answered. A one-element list is a clean first-try lookup; a longer one
    #: says the record disagreed with the funder and by how much.
    codes_asked: list[str] = []
    numbers_asked: list[str] = []
    #: Whether a fingerprint can be asked for at all, which decides which of
    #: the funder's claim modes is available before anything is dispensed.
    biometric: dict = {}
    #: WHICH OF NH263'S THREE CLAIM MODES THIS DISPENSING WILL USE, worked out
    #: from their own answer about this beneficiary rather than from a tick on
    #: a scheme row. `mode` is sign, link, bypass or none; `why` is the
    #: sentence the counter reads. See `services/biometric_mode.py`.
    biometric_mode: dict = {}
    #: THE FUND THE FUNDER ANSWERED ON, in their own words about this member.
    #:
    #: Their section 2.4 publishes funderCode, funderName and productName, and
    #: their platform returns a fundCode as well. It is the only statement of
    #: which of an administrator's funds a member is actually on that does not
    #: come from reading a scheme's name and hoping - and it decides which
    #: account a claim settles into.
    #:
    #: A pydantic model drops what it does not declare, so these were being
    #: discarded twice over: once in `gateway.eligibility` and again here.
    fund_code: str = ""
    currency: str = ""
    #: Set where they answered on a fund other than the one asked under. An
    #: administrator with four funds has one picked by their platform, and a
    #: claim then filed under the fund this pharmacy asked with would be a
    #: claim against the wrong pocket.
    answered_on_another_fund: bool = False
    asked_under: str = ""


class EligibilityResponse(BaseModel):
    status: str
    transaction_id: str
    funder_response_code: str
    benefit_details: BenefitDetails
    # Present only when a print was submitted and the funder matched it.
    biometric_verification: Optional[dict] = None
    #: Who the funder says this is, where the switch answers that as well as
    #: the balance. Absent for a switch that only reports money.
    member_standing: Optional[MemberStanding] = None


class TransactionHeader(BaseModel):
    source_system: str = ""
    timestamp: Optional[datetime] = None
    switch_destination: str = ""
    funder_id: str


class ProviderDetails(BaseModel):
    ahfoz_number: str
    practice_type: str = ""
    facility_name: str = ""


class PatientDetails(BaseModel):
    policy_number: str
    dependent_code: str = "00"
    first_name: str = ""
    last_name: str = ""
    # WHO THE PATIENT IS, WHICH A REAL SWITCH ASKS FOR AND A SIMULATOR DOES NOT.
    #
    # NH263's Record 15 makes the first name, the gender and the date of birth
    # compulsory on every claim, and their adjudication matches on them: a
    # dependant code alone does not identify which of four children on a policy
    # was dispensed to. Optional here because the simulator never needed them
    # and existing callers must keep working; the adapter that needs them
    # refuses by name rather than sending a blank.
    date_of_birth: Optional[date] = None
    gender: str = ""                     # M | F | U
    id_number: str = ""
    id_type: str = ""                    # ID | PS | UN
    title: str = ""
    initials: str = ""


class ClinicalData(BaseModel):
    primary_icd10: str
    secondary_icd10: str = ""
    referral_number: str = ""


class ClaimLine(BaseModel):
    line_number: int
    service_date: date
    tariff_code: str
    description: str = ""
    quantity: float = 1
    unit_price: float
    total_price: float
    # A DISPENSED MEDICINE IS NOT A TARIFF, AND A SWITCH TREATS THEM DIFFERENTLY.
    #
    # A funder adjudicates a medicine on its NAPPI code and a service on its
    # tariff code. They are different code books, they are validated against
    # different things, and NH263 carries them in different records: a tariff is
    # a service, a medicine is a consumable hanging underneath one.
    #
    # So a line carrying a NAPPI is a dispensed medicine, and a line carrying
    # only a tariff code is a service. Nothing has to say which it is.
    nappi_code: str = ""
    # Compulsory on a consumable, and the funder uses it to decide whether this
    # supply is early. Zero means it was not stated, not that it is nought days.
    supply_days: int = 0
    # The diagnosis this particular line is for, where it differs from the one
    # on the claim. A patient on four medicines is often on them for more than
    # one reason, and a funder pays per line against the line's own code.
    icd10_code: str = ""


class ClaimTotals(BaseModel):
    currency: str = "USD"
    gross_amount: float


class SupportingDocument(BaseModel):
    """A file that has to follow a claim to the switch, and quickly.

    NH263 give one hour from submitting a claim to uploading the prescription
    behind it and then reverse the claim automatically, so a document is not an
    attachment to be added later: it is part of the claim arriving at all. It
    travels base64 because this is a JSON endpoint and the alternative is a
    second request that can be the one that goes missing.
    """
    file_name: str
    content_base64: str
    #: Their vocabulary, and blank is the right default: what this software
    #: renders is a supporting document, not a digitisation of a prescription.
    document_type: str = ""


class ClaimRequest(BaseModel):
    transaction_header: TransactionHeader
    provider_details: ProviderDetails
    patient_details: PatientDetails
    clinical_data: ClinicalData
    claim_lines: list[ClaimLine]
    totals: ClaimTotals
    biometric: Optional[BiometricCapture] = None
    # The pharmacy's own number for this claim, which is the script number.
    #
    # A reversal has to name the claim it reverses, and it names it by this.
    # Where it is left out the gateway's transaction reference is sent instead,
    # which works but ties the funder's record to ours rather than to the script
    # a pharmacist can find on a shelf.
    claim_number: str = ""
    # Why this claim carries no fingerprint.
    #
    # Blank means it does, or that the funder's linking rule covers it. A reason
    # here is a deliberate bypass, which NH263 allows per provider and logs, so
    # it is never the default and never inferred: somebody says it.
    bypass_reason: str = ""
    #: The prescription, and anything else the funder is owed behind this claim.
    #:
    #: Empty is allowed and is not ignored: where the switch gives a window and
    #: nothing was supplied, the claim is recorded as undocumented with the
    #: deadline it is facing, because a claim that will be reversed in an hour
    #: should not look like a claim that succeeded.
    documents: list[SupportingDocument] = []


class AdjudicationSummary(BaseModel):
    status: str
    amount_claimed: float
    amount_approved: float
    shortfall_amount: float
    rejection_reason: Optional[str] = None


class AdjudicatedLine(BaseModel):
    line_number: int
    status: str
    approved_amount: float
    msg: str = ""


class DocumentObligation(BaseModel):
    """What the switch is still owed behind this claim, and by when."""
    file_name: str
    state: str                       # waiting | uploaded | missed | unsendable
    said: str = ""
    due_at: Optional[datetime] = None
    minutes_left: Optional[float] = None


class SupportingDocuments(BaseModel):
    """Whether this claim has a document deadline, and where it stands.

    Part of the claim's own answer rather than a separate enquiry: the caller
    that submitted the claim is the only one that still has the prescription in
    its hands, and the hour starts now.
    """
    required: bool = False
    deadline: Optional[datetime] = None
    documents: list[DocumentObligation] = []
    #: What to tell whoever is standing there, where there is anything to tell.
    said: str = ""


class ClaimResponse(BaseModel):
    gateway_status: str
    transaction_id: str
    switch_reference: str
    funder_reference: str
    adjudication_summary: AdjudicationSummary
    adjudicated_lines: list[AdjudicatedLine]
    supporting_documents: SupportingDocuments = SupportingDocuments()


class FunderOut(ORM):
    id: int
    funder_id: str
    name: str
    switch_id: str
    currency_code: str
    realtime: bool
    biometric_required: bool = False
    active: bool


class TariffOut(ORM):
    id: int
    tariff_code: str
    description: str
    financial_year: int
    currency_code: str
    unit_price: float
    min_price: float
    max_price: float
    practice_type: str = ""


# ---------- pre-authorisation ----------

class AuthorisationRequest(BaseModel):
    funder_id: str
    switch_id: str = ""
    patient_id: Optional[int] = None
    policy_number: str = ""
    dependent_code: str = ""
    product_id: Optional[int] = None
    description: str = ""
    icd10_code: str = ""
    motivation: str = ""
    requested_quantity: float = 0.0
    requested_amount: float = 0.0
    currency_code: str = ""


class AuthorisationUseIn(BaseModel):
    quantity: float = 0.0
    amount: float = 0.0
    reference: str = ""
    claim_id: Optional[int] = None


# ---------- remittance advice ----------

class RemittanceLineIn(BaseModel):
    line_number: int = 0
    claim_reference: str = ""
    policy_number: str = ""
    member_name: str = ""
    # Named to avoid shadowing `date` in this namespace, which would resolve the
    # annotation to Optional[None].
    service_date: Optional[date] = None
    amount_claimed: float = 0.0
    amount_allowed: float = 0.0
    amount_paid: float = 0.0
    reason_code: str = ""
    reason: str = ""


class RemittanceImport(BaseModel):
    funder_id: str
    remittance_number: str
    payment_reference: str = ""
    payment_date: Optional[date] = None
    #: EMPTY, NOT "USD". A caller that does not say what money a payment is in
    #: has not said, and `era._which_money` treats an unstated currency as a
    #: question. Defaulting to the commonest currency here made every advice
    #: assert dollars and disarmed the guard that withholds settlement across
    #: a currency boundary.
    currency_code: str = ""
    notes: str = ""
    lines: list[RemittanceLineIn]


class RemittanceCsvImport(BaseModel):
    funder_id: str
    remittance_number: str
    payment_reference: str = ""
    payment_date: Optional[date] = None
    #: Empty, not "USD" - see `RemittanceImport.currency_code`.
    currency_code: str = ""
    notes: str = ""
    content: str
