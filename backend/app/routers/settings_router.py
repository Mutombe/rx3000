"""One place the pharmacy configures how the system behaves.

Settings were reachable only by editing rows, which meant the figures a pharmacy
adjusts most — its own name on a receipt, the deposit it takes on a lay-by, the
dates a scheme pays on — were the figures it could not adjust.

Two decisions worth stating:

**Every setting is declared, not free-form.** The store underneath is key/value,
which would happily accept `compnay.name` and silently do nothing. A declared
list means an unknown key is refused, the type is checked, and the screen can be
generated from the declaration rather than hand-built and drifting.

**Every setting says what it affects.** A field called `layby.minimum_deposit_pct`
with no explanation gets set to zero by somebody who wanted fewer arguments at
the counter, and nobody connects it to the stock sitting in the back nine months
later.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from .. import schedule_policy, tenancy

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session

from ..auth import get_current_user, require_role
from ..database import get_db
from ..models import Setting, User
from .periods_router import require_step_up

router = APIRouter(prefix="/api/settings", tags=["settings"],
                   dependencies=[Depends(get_current_user)])

Kind = Literal["text", "number", "percent", "money", "bool", "day_of_month"]


@dataclass(frozen=True)
class Declared:
    key: str
    label: str
    kind: Kind
    default: str
    group: str
    # What changing it actually does. Not a restatement of the label.
    effect: str
    unit: str = ""


#: Settings this screen knows about but deliberately does not edit, because
#: the choice only makes sense beside something else. `rfqs.auto` is one: it
#: is a three-way choice shown next to the list of lines that WOULD be asked
#: about, which a generic text box cannot do. Listed here so the screen stops
#: calling them unrecognised and telling the pharmacy they are being ignored.
ELSEWHERE: dict[str, str] = {
    "rfqs.auto": "Quotes, under Asking by itself",
    "portal.base_url": "set by whoever configures the public web address",
    # The address the pairing QR sends a phone to. Set for ONE shop whose
    # phones have to reach one machine — an install on a shop's own network,
    # where the counter is on a LAN address nothing outside the building can
    # see. Everywhere else it is left alone: the hosted product points every
    # tenant at the small scanner page on the marketing site through
    # SCANNER_BASE_URL in the deployment's environment, and with neither set
    # the address is derived from portal.base_url. See
    # services/scanner_link.address for the order.
    "scanner.base_url": "set only for an install on a shop's own network",
}


DECLARED: tuple[Declared, ...] = (
    # ---- what this installation is licensed to do
    #
    # ENTERABLE, WHICH IT WAS NOT. `station.licence()` read the key from the
    # environment alone, so licensing an installation meant a redeploy by
    # whoever owns the server - and a live pharmacy had therefore been reading
    # "unlicensed. It will run, and it will keep saying this" on its own
    # settings page since the day it was installed, with nothing it could do
    # about it. The environment still wins where it is set.
    Declared("licence.key", "Licence key", "text", "", "Licence",
             "The key issued for this installation. Until one is entered the "
             "settings page keeps saying the installation is unlicensed; "
             "nothing is switched off either way."),
    Declared("licence.holder", "Licensed to", "text", "", "Licence",
             "Whose licence this is, where that is not simply this pharmacy - "
             "a holding company, or a group that bought several. Left empty, "
             "the pharmacy's own name is used."),
    Declared("licence.expires", "Expires on", "text", "", "Licence",
             "The date the licence runs to, as 2027-03-31. Left empty, the "
             "licence is treated as perpetual."),
    Declared("licence.tills", "Tills licensed", "number", "0", "Licence",
             "How many tills the licence covers. Zero means it does not say."),

    # ---- the pharmacy itself
    Declared("company.trading_name", "Trading name", "text", "", "Pharmacy",
             "Prints on every receipt, label, statement and report header."),
    Declared("company.city", "City", "text", "", "Pharmacy",
             "Appears on documents and on the patient portal."),
    Declared("company.phone", "Telephone", "text", "", "Pharmacy",
             "Printed on labels so a patient with a question can ring the "
             "dispensary rather than guess."),
    Declared("company.registration_no", "Registration number", "text", "", "Pharmacy",
             "The pharmacy's regulatory number, printed where a document has to "
             "carry it."),
    Declared("company.responsible_pharmacist", "Responsible pharmacist", "text", "",
             "Pharmacy",
             "Named on controlled-substance records and regulatory reports."),

    # ---- the medical aid claim form
    #
    # Three settings for one sheet of paper, and all three exist because the
    # form is a physical object the software does not control.
    Declared("claimform.pharmacy_no", "Pharmacy number with the medical aids",
             "text", "", "Claim form",
             "Printed in the Pharmacy No. box on the claim form. It is the "
             "number the funders know this pharmacy by, which is not the "
             "regulatory registration number and is not held anywhere else."),
    # WHICH SHEET COMES OUT OF THE PRINTER, and the default is now the whole
    # form on plain paper.
    #
    # It used to be the overlay — the values alone, on an empty page the size
    # of the bought stationery — because that is what the funders are used to
    # receiving. In practice the box of continuous stationery is a thing
    # pharmacies run out of, the tractor feed is loaded by hand, and a sheet
    # printed at 97% puts every value in the wrong box. The plain-paper form
    # needs none of that: it draws the boxes and fills them, out of the A4
    # tray, at whatever scale the printer feels like, and the funders take it.
    # So that is what prints unless a pharmacy says otherwise.
    Declared("claimform.paper", "Claim form paper", "text", "plain",
             "Claim form",
             "Which sheet the claim form prints as. 'plain' draws the whole "
             "form and fills it in, on ordinary A4 out of the tray, and is "
             "what prints unless this says otherwise. 'bought' prints the "
             "values only, to go through the printer on top of the "
             "pre-printed stationery — it needs the two offsets below set "
             "once and it must print at exactly 100%. 'rx5000' is the same "
             "claim set as a document of ours, for a file copy somebody "
             "actually reads. 'matrix' is for a dot-matrix printer feeding "
             "the pre-printed pad — it sends characters on the printer's own "
             "grid rather than a page, so nothing in the path can scale it, "
             "and it is calibrated in whole lines and characters below."),
    Declared("claimform.offset_x", "Claim form: shift across", "number", "0",
             "Claim form",
             "Millimetres to move everything RIGHT on the printed claim form. "
             "Negative moves it left. Print the calibration sheet onto a spare "
             "form, see how far out the boxes are, and put that number here.",
             unit="mm"),
    Declared("claimform.offset_y", "Claim form: shift down", "number", "0",
             "Claim form",
             "Millimetres to move everything DOWN on the printed claim form. "
             "Negative moves it up. Set once per printer; set it again if the "
             "printer or the form supplier changes.",
             unit="mm"),
    # WHOLE CHARACTERS AND WHOLE LINES, and that is not a loss of precision.
    # It is the unit an impact printer works in: at 10 cpi and 6 lpi a
    # character is 2.54mm and a line is 4.23mm, and the machine's own stepper
    # enforces both. The operator's Micro Adjust button sets the top of form;
    # what is left is "one line too high", which is a thing somebody holding
    # a misprinted form can say out loud.
    Declared("claimform.escp_columns", "Dot matrix: shift across", "number",
             "0", "Claim form",
             "Whole characters to move everything RIGHT when the claim form "
             "is sent to a dot-matrix printer. Negative moves it left. One "
             "character is a tenth of an inch. Only used when the paper above "
             "is 'matrix'.",
             unit="characters"),
    Declared("claimform.escp_lines", "Dot matrix: shift down", "number", "0",
             "Claim form",
             "Whole lines to move everything DOWN when the claim form is sent "
             "to a dot-matrix printer. Negative moves it up. One line is a "
             "sixth of an inch. Set the top of form with the printer's own "
             "Micro Adjust first; this is for what is left.",
             unit="lines"),

    # ---- counter behaviour
    Declared("till.lock_everywhere", "Lock every screen when idle", "bool", "0",
             "Counter",
             "On, any screen left idle asks for a PIN, which suits a pharmacy "
             "where every machine is a shared counter. Off, only the screens "
             "where the keyboard actually changes hands lock, the till, the "
             "dispensary, the cash drawer, and a back-office machine stays "
             "signed in. Off by default: a manager who is asked for a PIN every "
             "five minutes while reading a report turns the lock off entirely, "
             "and then the till it was written for is unlocked all day too."),
    Declared("till.confirm_every_write", "Ask who is there before anything is written",
             "bool", "0", "Counter",
             "On, a counter rests with nobody named and asks who is at the "
             "keyboard the first time something would change: a sale, an "
             "adjustment, a drawer. Reading is never asked for, so a price "
             "lookup and a patient's history still answer at once. Off, the "
             "till locks after five quiet minutes instead, and four sales by "
             "three people inside those five minutes are all recorded "
             "against whoever unlocked it first. Off by default because it "
             "is one more interaction per hand-over, and whether that is "
             "worth it depends on how busy the counter is: try it in one "
             "branch before an estate."),
    Declared("cashup.variance_threshold", "Cash-up variance needing approval", "money",
             "20", "Counter",
             "A drawer out by more than this needs a manager before the shift can "
             "close, rather than being noted and forgotten."),
    Declared("pos.require_customer_over", "Require a customer above", "money", "0",
             "Counter",
             "Sales above this must be attached to a named customer. Zero means "
             "never. This is what stops large sales becoming untraceable."),
    # HOW FAR THE COUNTER'S FIGURE MAY BE MOVED, and nothing about what it is
    # moved to. A scheme settles a shortfall to the cent and there are no
    # coins in circulation here, so somebody has to decide between 7.40 and
    # 7.00 — the dispenser does, and this is the fence around that decision.
    Declared("till.rounding_limit", "Round the counter's figure by at most",
             "money", "1.00", "Counter",
             "A shortfall comes out to the cent and no drawer here holds one, "
             "so the dispenser rounds what the till asks for. This is how far "
             "they may move it, either way. A dollar covers rounding down to "
             "the whole dollar, which is the common one. Zero switches it off "
             "and the counter asks for the exact figure. Anything further than "
             "this is a price change rather than a rounding, and it is "
             "refused: the few cents are recorded against the person who "
             "rounded them and totalled to their own account in the ledger."),

    # ---- stock
    #
    # Every one of these was a constant in a module before it was a setting,
    # and the client's blueprint asks for each to be configurable. The default
    # in each line below is the constant it replaces, so a pharmacy that never
    # opens this screen behaves exactly as it did.
    Declared("stock.expiry_alert_days", "Warn about stock expiring within",
             "number", "90", "Stock",
             "How far ahead the nightly sweep looks. Shorter and short-dated "
             "stock is found too late to return or discount; longer and the "
             "list is too big to act on.", "days"),
    Declared("stock.variance_threshold", "Stock-take variance needing approval",
             "money", "0", "Stock",
             "A count whose variance is worth more than this needs a second "
             "person before it posts. Zero means every count does, which is "
             "the safest and the slowest."),
    Declared("stock.transfer_threshold", "Transfer needing approval",
             "money", "0", "Stock",
             "A transfer worth more than this is only requested, and somebody "
             "has to agree it before the stock leaves the shelf. Zero means "
             "none do, which is how transfers have always worked here."),
    # THE TWO THAT GUARD THE MONEY GOING OUT.
    #
    # Both were read by code and declared nowhere, so the pharmacy could not
    # set either of them: the only way to change one was for somebody to
    # write to the settings table by hand. A control the owner cannot reach
    # is not a control they have. See services/order_approval.
    Declared("orders.approve_over", "Purchase order needing a second signature",
             "money", "0", "Stock",
             "An order worth more than this cannot be sent until somebody "
             "else signs it off, and the person who raised it cannot be that "
             "somebody. Zero turns it off, which is how ordering worked "
             "before this existed. Set it at the figure you would want to be "
             "told about, not at the figure you order every week."),
    Declared("rfqs.approve_over", "Quotation award needing a second signature",
             "money", "0", "Stock",
             "Choosing which wholesaler wins is where the money is decided, "
             "so an award worth more than this needs a second person, and "
             "the buyer cannot approve their own choice. Kept separate from "
             "the order figure above because they guard different things: "
             "one guards what is spent, this guards where it goes. Zero "
             "turns it off."),
    Declared("stock.adjust_threshold", "Adjustment needing a password",
             "money", "0", "Stock",
             "An adjustment worth more than this asks for a second person's "
             "password. Zero means none do: small shelf corrections stay "
             "instant, and it is the large unexplained ones that cost "
             "somebody a moment."),

    # ---- dispensing
    Declared("dispensing.default_icd10", "Default diagnosis code", "text", "", "Dispensing",
             "Pre-filled on a new script line so a dispenser corrects one field "
             "rather than typing it every time. Left blank if the pharmacy would "
             "rather it were always deliberate."),
    Declared("dispensing.repeat_reminder_days", "Remind before a repeat is due", "number",
             "7", "Dispensing",
             "How far ahead a due repeat appears on the worklist and in reminders.",
             "days"),
    Declared("dispensing.require_pharmacist_initial", "Require a pharmacist initial",
             "bool", "true", "Dispensing",
             "Dispensing cannot be completed without initials. This is the record "
             "that somebody checked it."),
    Declared("dispensing.require_counselling", "Require a counselling record", "text",
             "never", "Dispensing",
             "never, controlled, or always. When required, a script cannot be "
             "dispensed until the points the patient was told are recorded. "
             f"Controlled means {schedule_policy.range_for(5, 6)} scripts only."),
    Declared("dispensing.after_till", "After sending a sale to the till", "text",
             "stay", "Dispensing",
             "stay, or go. A pharmacy with a cashier leaves the dispenser on the "
             "dispensary, the till is already showing what is waiting, and moving "
             "somebody's screen mid-script is how the next patient is kept waiting. "
             "Where one person does both, 'go' opens the till on that sale the "
             "moment it is raised. Either way the dispensing says where it went and "
             "offers to take you there."),
    Declared("dispensing.require_scan_check", "Require each pack to be scanned",
             "bool", "false", "Dispensing",
             "When on, a script cannot be dispensed until every pack has been "
             "scanned and matched to its line. Leave off on a till with no scanner."),

    # ---- claims
    Declared("claims.chase_after_days", "Chase a claim after", "number", "30", "Claims",
             "How long an unsettled claim waits before it appears on the chase "
             "list. Too short annoys the scheme, too long writes the money off.",
             "days"),
    Declared("claims.mou_reminder_days", "Warn before an MOU date", "number", "3",
             "Claims",
             "How many days before a submission or payment date the reminder "
             "appears.", "days"),

    # ---- backups
    Declared("backup.keep", "Backups to keep", "number", "20", "Backups",
             "Older backups are deleted, verified ones kept in preference to "
             "unverified. Below about seven this stops covering a long weekend."),
    Declared("backup.destination", "Where backups go", "text", "local", "Backups",
             "local, cloud, or both. Cloud is unavailable until a destination is "
             "configured, and an offline till always writes locally regardless."),
)

BY_KEY = {d.key: d for d in DECLARED}


def _typed(declared: Declared, raw: str):
    """Return the value in the shape a caller expects, not always a string."""
    if declared.kind == "bool":
        return str(raw).strip().lower() in ("1", "true", "yes", "on")
    if declared.kind in ("number", "percent", "money", "day_of_month"):
        try:
            value = float(raw)
        except (TypeError, ValueError):
            return float(declared.default or 0)
        return int(value) if value == int(value) else value
    return raw


#: Where this request's settings are kept, on the session, the same way
#: `permissions.role_matrix_rows` keeps the role matrix.
_SETTINGS_ON_SESSION = "_rx_settings_for"


def forget_settings(db: Session) -> None:
    """Drop this request's cached settings, because one has just been written.

    Called from every place that writes a `Setting` row. A request that sets a
    value and then reads it back - which the settings screen itself does - must
    see what it just wrote, not what was there when the request started.
    """
    try:
        delattr(db, _SETTINGS_ON_SESSION)
    except Exception:                                      # noqa: BLE001
        pass


def _settings_now(db: Session) -> dict[str, str] | None:
    """Every stored setting for the pharmacy in force, once per request.

    ONE QUERY INSTEAD OF ONE PER SETTING. `get_value` read a row per key, and
    a request asks for several: a dispensing asks three, and each was its own
    round trip - about 95ms each on the hosted database, on the path a
    pharmacist waits on. There are a few dozen settings in all, so reading the
    lot costs the same single journey as reading one of them.

    Held on the session, which lives exactly as long as the request, so there
    is no staleness to reason about between requests - and `forget_settings`
    covers the one case inside a request.

    KEYED BY THE PHARMACY IN FORCE, because `Setting` carries `TenantMixin`:
    the query below is already filtered to one shop, so a cache that ignored
    which shop would hand one pharmacy's settings to the next. That matters
    for the scheduled jobs, which walk every pharmacy on ONE session.

    Returns None where there is nothing safe to hold, and there are TWO such
    cases - the second one found by the guard rather than by thinking:

      nothing in force at all, outside a request; and

      INSIDE `tenancy.unscoped()`, where `current_pharmacy_id()` still
        answers. `unscoped` sets its own flag and the tenancy filter checks
        THAT, not the pharmacy - so the query below comes back with every
        pharmacy's rows while `whose` still names one of them. Cached, that
        hands one shop every other shop's settings, under its own key,
        whichever row happened to land last.

    In both the caller falls back to reading its one row.
    """
    whose = tenancy.current_pharmacy_id()
    if whose is None or tenancy.is_unscoped():
        return None
    held = getattr(db, _SETTINGS_ON_SESSION, None)
    if isinstance(held, tuple) and held[0] == whose:
        return held[1]
    rows = {s.key: s.value for s in db.query(Setting).all()}
    try:
        setattr(db, _SETTINGS_ON_SESSION, (whose, rows))
    except Exception:                                      # noqa: BLE001
        pass                      # a session that will not hold it still works
    return rows


def get_value(db: Session, key: str):
    """Read one setting, typed, falling back to its declared default."""
    declared = BY_KEY.get(key)
    if not declared:
        raise KeyError(key)
    held = _settings_now(db)
    if held is not None:
        raw = held.get(key, "")
    else:
        row = db.query(Setting).filter(Setting.key == key).first()
        raw = row.value if row else ""
    return _typed(declared, raw if raw != "" else declared.default)


@router.get("")
def listing(db: Session = Depends(get_db)):
    """Every setting, grouped, with its current value and what it affects."""
    stored = {s.key: s.value for s in db.query(Setting).all()}
    groups: dict[str, list[dict]] = {}
    for declared in DECLARED:
        raw = stored.get(declared.key, "")
        groups.setdefault(declared.group, []).append({
            "key": declared.key,
            "label": declared.label,
            "kind": declared.kind,
            "unit": declared.unit,
            "effect": declared.effect,
            "value": _typed(declared, raw if raw != "" else declared.default),
            "default": _typed(declared, declared.default),
            # Whether anybody has ever set it. A value that matches the default
            # is not the same as one somebody chose, and on a settings screen the
            # difference is what tells you whether it has been reviewed.
            "is_set": declared.key in stored and stored[declared.key] != "",
        })
    # Anything in the store that is not declared. Surfaced rather than hidden,
    # because a stray key is usually a typo that has been silently doing
    # nothing. Settings that belong to another screen are excluded: the
    # warning says they are "being ignored", and saying that about a key a
    # nightly job reads every morning is how it gets deleted.
    unknown = sorted(k for k in stored
                     if k not in BY_KEY and k not in ELSEWHERE)
    return {
        "groups": groups,
        "unrecognised": unknown,
        # Read by code, set somewhere better than here, and named so nobody
        # has to wonder whether they are live.
        "set_elsewhere": [
            {"key": k, "where": where, "value": stored.get(k, "")}
            for k, where in sorted(ELSEWHERE.items()) if k in stored
        ],
    }


@router.get("/{key:path}")
def one(key: str, db: Session = Depends(get_db)):
    """One setting, with its stored value or its declared default.

    A single-key read, because a screen that needs one flag should not fetch and
    filter the whole catalogue on every mount. Unknown keys 404 rather than
    answering empty: a typo that silently returns "" is a feature that quietly
    behaves as though it were switched off.
    """
    declared = next((d for d in DECLARED if d.key == key), None)
    if not declared:
        raise HTTPException(status_code=404, detail=f"No setting called '{key}'.")
    row = db.query(Setting).filter(Setting.key == key).first()
    return {
        "key": key,
        "value": row.value if row and row.value != "" else declared.default,
        "is_default": not (row and row.value != ""),
        "kind": declared.kind,
        "label": declared.label,
    }


@router.put("/{key:path}")
def update(key: str, value: str = Body(..., embed=True),
           db: Session = Depends(get_db),
           user: User = Depends(require_role("admin")),
           _grant=Depends(require_step_up("settings.global"))):
    """Change one setting.

    Behind a password because these decide how everything else behaves. One wrong
    figure here is wrong on every transaction afterwards, and silently — nothing
    on a receipt says which VAT rate produced it.
    """
    declared = BY_KEY.get(key)
    if not declared:
        raise HTTPException(
            status_code=400,
            detail=(
                f"'{key}' is not a setting this system has. The store underneath "
                "would accept it and quietly do nothing, which is why it is "
                "refused here."
            ),
        )

    text = str(value).strip()
    if declared.kind in ("number", "percent", "money", "day_of_month"):
        try:
            number = float(text)
        except ValueError:
            raise HTTPException(
                status_code=422,
                detail=f"{declared.label} is a number. '{text}' is not one.",
            )
        if number < 0:
            raise HTTPException(status_code=422,
                                detail=f"{declared.label} cannot be negative.")
        if declared.kind == "percent" and number > 100:
            raise HTTPException(status_code=422,
                                detail=f"{declared.label} is a percentage and cannot exceed 100.")
        if declared.kind == "day_of_month" and not 1 <= number <= 31:
            raise HTTPException(status_code=422,
                                detail=f"{declared.label} must be a day between 1 and 31.")
    if declared.kind == "bool" and text.lower() not in ("true", "false", "1", "0", "yes", "no"):
        raise HTTPException(status_code=422,
                            detail=f"{declared.label} is a yes or no setting.")

    row = db.query(Setting).filter(Setting.key == key).first()
    if row:
        row.value = text
        forget_settings(db)
        row.updated_at = datetime.utcnow()
    else:
        db.add(Setting(key=key, value=text, updated_at=datetime.utcnow()))
        forget_settings(db)
    db.commit()
    return {
        "key": key,
        "value": _typed(declared, text),
        "message": f"{declared.label} saved. {declared.effect}",
    }
