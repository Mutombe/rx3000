"""Password on sensitive actions.

Being logged in is not authorisation for everything. Two different needs sit
behind the same password prompt, and treating them as one is the usual mistake:

* **Re-authentication**: "prove you are still the person who logged in". Tills
  are left unlocked while the pharmacist walks to a shelf, and some actions
  destroy value or evidence.
* **Supervisor override**: "get someone senior to approve what you cannot".
  The cashier is not allowed to discount, so the manager walks over and types
  *their own* password on the cashier's till.

The second is the one that actually happens in a pharmacy, and it is why a grant
records two people: who performed the action, and who authorised it. A system
that only supported the first would force the manager to log the cashier out and
log themselves in, which in practice means the manager's password ends up known
to the whole shop.

Design rules the rest of the module follows:

* A grant is **single-action and single-use**. Approving a price override does
  not also approve a void an hour later.
* A grant is **short-lived**. Authority granted at the counter should not
  outlive the customer standing there.
* **Every attempt is recorded, including refusals.** A refused override is more
  interesting than a granted one — repeated refusals on the same till is what
  theft looks like from the outside.
"""
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from ..auth import verify_password
from . import pins, terminals
from ..models import StepUpGrant, User

# How long an approval stays usable. Long enough to finish the transaction the
# supervisor walked over for; short enough that it is not still valid when they
# have gone back to the dispensary.
GRANT_TTL_SECONDS = 180


@dataclass(frozen=True)
class Action:
    key: str
    name: str
    why: str
    # Who may approve it. A supervisor override needs someone in this list to
    # type their password, which may be the same person, if they qualify.
    approvers: tuple = ("admin",)
    # True when the person acting may approve themselves by re-entering their
    # own password. False forces a second person, which is the point for
    # anything where the risk is the operator rather than the unattended till.
    self_approval: bool = True


ACTIONS: dict[str, Action] = {}


def register(action: Action) -> Action:
    ACTIONS[action.key] = action
    return action


register(Action(
    key="transfer.other_branch",
    name="Send stock out of a shop you do not work in",
    why=("A branch's stock is that branch's to send. Despatching from a shop "
         "you are not placed at is how stock moves out of a building whose "
         "staff never agreed to it, and the paperwork afterwards names "
         "whoever was signed in rather than whoever decided. "
         "It is not forbidden, because it genuinely happens: a van is at the "
         "door, the person who should raise the note is not in, and refusing "
         "outright is how a control gets worked around with somebody else's "
         "login. So it is allowed with a second, senior person - and the "
         "note records who that was."),
    approvers=("admin", "manager"), self_approval=False))

register(Action(
    key="sale.void", name="Void a sale",
    why="Voiding destroys a completed transaction and returns stock. It is the "
        "simplest way to take cash from a till and leave no trace, so it is the "
        "action most worth a second signature.",
    approvers=("admin", "manager", "pharmacist"), self_approval=False))

# `sale.price_override` WAS REGISTERED HERE AND HAS BEEN REMOVED.
#
# It named an act that was already protected under another key. A price set
# by hand - at the till as much as in the dispensary - goes through
# `POST /api/price-override`, which asks for `script.price_set`,
# and the resulting row is the only thing a sale line may quote a price from
# (`pos_router._hand_set_price`). `POS.tsx` and `Dispense.tsx` both ask for
# `script.price_set` by name.
#
# So this key had zero call sites while appearing in the published catalogue
# and on the permissions screen, which is worse than missing: a pharmacy
# could name who may approve a price override, believe it was in force, and
# have granted nothing. Wiring it instead would have been worse again - two
# prompts and two codes for one price change, for which the honest reading is
# that it is one act with two names.
#
# Its stated reasoning was not lost. "A discount given at the counter is
# money out of the business, and a cashier under pressure from a customer is
# exactly who should not be able to decide it alone" is the argument for
# `script.price_set` refusing self-approval, which is where it now lives.

register(Action(
    key="script.claim_set",
    name="Set what a scheme is asked to pay",
    why=("The cover rule works off the medicine's category and a percentage, "
         "and a dispenser often knows better: this funder pays a fixed amount "
         "for this medicine, or an authorisation came back for less. Changing "
         "it changes what a funder is billed and how much the patient is asked "
         "for at the counter, so it is somebody's decision rather than a "
         "figure typed into a box."),
    approvers=("admin", "pharmacist", "manager"), self_approval=True))

register(Action(
    # THE ONE KEY FOR A PRICE SET BY HAND, at the till and in the
    # dispensary both. `sale.price_override` named the same act and is gone;
    # see the note above it. A discount given at the counter is money out of
    # the business, and a cashier under pressure from a customer is exactly
    # who should not decide it alone.
    key="script.price_set", name="Set a price on a script",
    why="Catalogue prices come off a supplier file and are wrong often enough "
        "that a dispenser has to be able to round one off or correct a margin. "
        "It is allowed, and it costs a code, because a price nobody can be "
        "named against is a price nobody set.",
    # Self-approval on purpose, and the one place it differs from a till
    # discount. The person dispensing is the senior person in the room, and
    # sending them to find a second pharmacist to round $8.97 to $9.00 does not
    # produce a second signature — it produces a calculator, a handwritten slip
    # and no record at all, which is what this exists to prevent.
    #
    # THE CASHIER IS NOW ON THE LIST, AND THE ARGUMENT ABOVE IS WHY.
    #
    # It used to end "A cashier is still not on the list", on the reasoning
    # that a cashier under pressure from a customer should not decide a
    # discount alone. The reasoning was sound and the outcome was not: at a
    # single-till shop the cashier IS the person in the room, so the rule did
    # not produce a second signature there either. It produced a queue, a
    # phone call to somebody out of the building, and — this is the part that
    # matters — the price being settled off-system, which is the one outcome
    # this action exists to stop. A price nobody can be named against is a
    # price nobody set, and that is exactly what a refusal here was causing.
    #
    # WHAT THIS REMOVES: the guarantee that a till discount was approved by
    # somebody senior to the person taking the money. That is a real control
    # and it is gone deliberately.
    #
    # WHAT STILL STANDS, and is now the whole of it: every override writes a
    # `PriceOverride` row naming who asked, who approved, the old price, the
    # new one, the reason and the script, the line may quote no price except
    # from that row, the code is still asked for so the row is signed, and
    # `set_a_price` refuses anything over a hundred times the shelf price as a
    # misplaced decimal point. A pharmacy that wants the old behaviour back
    # takes `cashier` out of this tuple.
    approvers=("admin", "pharmacist", "manager", "cashier"),
    self_approval=True))

register(Action(
    key="sale.part_payment", name="Let a patient owe the balance",
    why="Medicine leaving the shop unpaid for is the pharmacy lending money, and "
        "a cashier under the eye of somebody who cannot pay today is exactly who "
        "should not decide it alone. The debt is real and somebody has to own it.",
    approvers=("admin", "manager", "pharmacist"), self_approval=True))

register(Action(
    key="stock.adjust", name="Adjust stock without a document",
    why="An adjustment with no invoice or script behind it is how shrinkage is "
        "hidden. It should cost somebody a password.",
    approvers=("admin", "manager", "pharmacist"), self_approval=True))

register(Action(
    key="stock.batch_override", name="Take a lot ahead of the rotation",
    why="First expiry first out is what stops short dated stock quietly ageing "
        "into a write-off at the back of a shelf, and a dispenser who can step "
        "past it freely will, because the pack at the front is the easiest one "
        "to reach. Asking for a password is what makes it a decision somebody "
        "made rather than a habit nobody noticed. It is demanded only when the "
        "lot named is not the one the rotation would have taken.",
    approvers=("admin", "pharmacist", "manager"), self_approval=True))

register(Action(
    key="register.view", name="Open the controlled-substances register",
    why="A legal record of who received which controlled medicine. Access should "
        "be deliberate and attributable, not incidental to being logged in.",
    # Manager included: this is the register of what the dispensary handed
    # over, and a manager dispenses - see `auth.REGISTERED_TO_DISPENSE`. The
    # person answerable for the register was the one who could not open it.
    approvers=("admin", "manager", "pharmacist"), self_approval=True))

register(Action(
    key="stocktake.close", name="Close a stock take",
    why="Closing a count posts every variance as a stock movement, and a count "
        "can write off thousands of dollars in one call. It is the largest "
        "single adjustment anybody in the building can make, and the shape of "
        "action that should not rest on one login.",
    approvers=("admin", "manager", "pharmacist"), self_approval=False))

register(Action(
    key="payroll.approve", name="Approve a payroll",
    why="Approving a payroll fixes every figure on it and lets it leave the "
        "building: it is the largest single payment the pharmacy makes each "
        "month, it commits what is owed to ZIMRA and NSSA on top, and the "
        "payslips become what people are told they earned. Exactly the shape "
        "of action that should not rest on a session somebody left open.",
    # SELF-APPROVAL ALLOWED, deliberately, unlike closing a stock take. In a
    # pharmacy of this size the proprietor is often the only person who may
    # see salaries at all, and a second approver who does not exist means
    # payroll gets done outside the system instead. The password confirms the
    # person at the keyboard; it does not pretend to be a second pair of eyes.
    approvers=("admin",), self_approval=True))

register(Action(
    key="script.alter", name="Alter a captured script",
    why="A script is the one record here that carries clinical weight. Changing "
        "a dose or directions after capture is a clinical act, and the trail is "
        "worth nothing if the change itself was casual.",
    # Manager included, for the same reason and only that reason: altering a
    # dose is a clinical act, and whoever may dispense the script may correct
    # what it says. See `auth.REGISTERED_TO_DISPENSE`.
    approvers=("admin", "manager", "pharmacist"), self_approval=True))

register(Action(
    key="pettycash.record", name="Take money out of the till",
    why="A payout leaves the drawer with no sale behind it. Small amounts, often, "
        "with a description nobody checks is the oldest way to lose cash from a "
        "pharmacy.",
    approvers=("admin", "pharmacist", "manager"), self_approval=True))

register(Action(
    key="settings.global", name="Change global settings",
    why="These decide how the whole system behaves, VAT, currency, scheme terms, "
        "reminder rules. One wrong figure here is wrong on every transaction "
        "afterwards, silently.",
    approvers=("admin",), self_approval=True))

register(Action(
    key="scheme.edit", name="Change a medical scheme's terms",
    why="Levies, discounts and fee models decide what every future claim pays. A "
        "wrong figure here misprices thousands of transactions before anyone "
        "notices.",
    approvers=("admin",), self_approval=True))

register(Action(
    key="period.reopen", name="Reopen a closed trading period",
    why="Reopening a signed-off month lets a figure someone has already reported "
        "change underneath them.",
    approvers=("admin",), self_approval=True))

register(Action(
    key="user.manage", name="Create or change a user",
    why="Whoever can create users can create themselves a second identity.",
    approvers=("admin",), self_approval=True))


def approvers_phrase(roles: list[str]) -> str:
    """"an admin or pharmacist", not "a admin or pharmacist".

    Small, and it appears in the one message a cashier reads while a customer
    waits. Software that cannot write English is software people trust less
    about the things they cannot check.
    """
    joined = " or ".join(roles)
    article = "an" if joined[:1].lower() in "aeiou" else "a"
    return f"{article} {joined}"


class StepUpError(PermissionError):
    """Raised when an action is not authorised."""


def _expiry() -> datetime:
    return datetime.utcnow() + timedelta(seconds=GRANT_TTL_SECONDS)


def request(db: Session, *, action_key: str, actor: User, password: str = "",
            pin: str = "", approver_username: str = "", approver_id: int = 0,
            context: str = "", terminal=None) -> StepUpGrant:
    """Ask for authority to perform one action, once.

    `approver_username` names the person typing their credential when it is not
    the person at the till. Left empty, the actor is re-authenticating.

    Either a password or a PIN proves it. The PIN exists because this prompt
    appears mid-transaction on a shared till, with a patient waiting: a password
    typed at a counter is a password read over a shoulder, and one long enough to
    be worth having is long enough that people start choosing bad ones. Four
    digits, rate limited and locked after five failures, is the trade this
    prompt is for. The password path stays for anyone without a PIN set.
    """
    action = ACTIONS.get(action_key)
    if action is None:
        raise StepUpError(f"'{action_key}' is not a protected action.")

    approver = actor
    # TAPPED, NOT TYPED, where the screen can offer a roster.
    #
    # The same reasoning as the till's own prompt: a credential that has to
    # IDENTIFY somebody makes the identity part of the secret, so a supervisor
    # ends up telling a cashier their username in order to approve something.
    # Choosing the name first leaves only the code secret.
    #
    # `approver_username` is untouched and resolved after this, so
    # `demo.APPROVER_USERNAME` and every existing caller keep working.
    if approver_id and approver_id != actor.id:
        approver = (db.query(User)
                    .filter(User.id == approver_id, User.active).first())
        if approver is None:
            approver_username = approver_username or "that person"
    elif approver_username and approver_username != actor.username:
        approver = (db.query(User)
                    .filter(User.username == approver_username, User.active).first())

    def refuse(reason: str) -> StepUpGrant:
        # Recorded, not just returned. A refused override is the interesting one.
        #
        # CLAMPED, BECAUSE RECORDING A REFUSAL MUST NOT REPLACE IT.
        #
        # `reason` is a sentence written for a person to read, and the longest
        # one here is 193 characters PLUS THE NAME IT NAMES, against a column
        # that was varchar(200) - so it overflowed for anybody called more
        # than seven characters. A cashier typing a colleague's code at this
        # prompt got "Something went wrong at our end. Quote 08874886": a
        # 500, from the code that exists to explain a refusal politely.
        # Postgres refused the insert; SQLite ignores column widths, so
        # every local test passed.
        #
        # The column is `Text` now and this clamp is the belt: a sentence that
        # outgrows its column must cost the refusal its tail, never its
        # meaning, and never the explanation the person was owed.
        grant = StepUpGrant(
            action=action_key, token=secrets.token_urlsafe(24),
            requested_by_id=actor.id,
            approved_by_id=approver.id if approver and approver.id != actor.id else None,
            granted=False, reason=(reason or "")[:1000],
            context=(context or "")[:200], expires_at=_expiry())
        db.add(grant)
        db.commit()
        raise StepUpError(reason)

    # NOBODY NAMED, SO THE CODE NAMES THEM - the same rule as the lock screen.
    #
    # This prompt and the till's own lock asked the same question and only one
    # of them had learned the answer. A colleague's code typed here was checked
    # against whoever happened to be signed in, failed, and the prompt
    # explained at length that they should go and tap a name first - while the
    # lock screen two seconds earlier would have simply recognised them. The
    # same four digits, the same person, two different answers.
    #
    # `pins.whose` is the one read of the uniqueness rule, so the rules come
    # with it unchanged: active staff only, demonstration visitors excluded,
    # a ceiling past which nothing is tried, and two people on one code
    # refused rather than guessed between.
    #
    # WHAT THIS DOES NOT CHANGE: who the grant belongs to. It is still minted
    # against the acting person, so `require_step_up` still redeems it against
    # whoever is standing at the keyboard. And `self_approval=False` still
    # needs two people - being recognised by your code is how the SECOND
    # person proves it is them, not a way to become the first.
    #
    # AND IT RUNS EVEN WHERE A NAME WAS GIVEN, which is the whole of why this
    # did not work when it first shipped. The prompt PRE-SELECTS whoever is
    # signed in, so a request arrived carrying their name and their id without
    # anybody choosing anything - and this read that as "a name was given" and
    # stood aside. A pharmacist typing her own code at Vanesa's till was told
    # "That PIN was not accepted. This was checked against Vanesa Tokonyai",
    # which is exactly the sentence the identification exists to make
    # unnecessary.
    #
    # So the test is not "was a name sent" but "does the code belong to the
    # person it would otherwise be checked against". Where it does not, the
    # code is asked whose it is. A screen cannot get this wrong by sending a
    # default, and it works on a till that has not been updated.
    if pin and approver is not None:
        named_holds_it = bool(approver.pin_hash) and pins.verify_pin(
            pin, approver.pin_hash or "")[0]
        if not named_holds_it:
            # THE ONE DOOR. This used to refuse a shared code with "Two
            # people here use that code. Choose the name." - the same refusal
            # the till lock carried, and the counter would have met it here
            # after the till lock was fixed. `pins.identify` settles the pair
            # instead: whoever set those digits first keeps them, the later
            # duplicate is cleared, and the prompt goes through.
            found_who, _cleared = pins.identify(db, pin, actor=actor)
            if found_who is not None:
                approver = found_who
            elif approver.id == actor.id:
                # NOBODY HERE HOLDS THESE DIGITS, AND THAT IS WHAT IT SAYS.
                #
                # What used to happen: `approver` was left as it was - which
                # is whoever is signed in, because the prompt PRE-SELECTS
                # them - and the check below refused with that person's own
                # sentence and spent one of their five attempts. So a
                # colleague typing their own code at an administrator's till
                # was told "That PIN was not accepted. 4 attempt(s) left.
                # This was checked against System Administrator, who is signed
                # in here", which names the wrong person, counts against the
                # wrong person, and tells the colleague their good code is bad.
                #
                # Measured on production, 18 November 2026, and it is not an
                # edge case: at RX5000 Pharmacy Central exactly ONE of fifteen
                # active staff holds a code, and it is `admin`. Every colleague
                # code typed at that till matches nobody and landed here.
                #
                # The old comment said a code nobody holds is
                # indistinguishable from the named person mistyping theirs.
                # It is not, and the difference is the useful part: the
                # pharmacy can be told to set the colleague a code, which is
                # the actual remedy and which nothing was saying.
                #
                # THE FAILURE IS COUNTED AGAINST THE MACHINE, not the person.
                # `pins.whose` documents this as the control for exactly this
                # case - "counting it against all of them would let one
                # cashier's fat finger lock out the whole shop" - and a code
                # that belongs to nobody is evidence about the till, not about
                # whoever happens to be signed into it. Somebody searching for
                # a live code is stopped by `terminals.MACHINE_FAILURES` and
                # the pause that follows it.
                if terminal is not None:
                    terminals.code_refused(db, terminal)
                    held = terminals.paused(terminal)
                    if held:
                        refuse(held)
                # SHORT ON PURPOSE. This is read mid-transaction with a
                # patient waiting, and the long version was four sentences of
                # advice nobody had time for.
                refuse("Nobody here uses that code.")
            # A NAME WAS GENUINELY CHOSEN and the code is not theirs, so the
            # check below refuses with that person's own sentence and their
            # own attempt count. That is right: somebody was named, the code
            # was asked of them, and the lockout belongs where the naming
            # pointed.

    if approver is None:
        refuse(f"No active user is called '{approver_username}'.")
    if pin:
        try:
            pins.check(db, approver, pin)
        except pins.PinError as exc:
            # WHOSE CODE WAS TRIED, because "that code is wrong" is not what
            # happened and sent somebody looking for a fault in a good code.
            #
            # A code is checked against ONE account - that is what makes four
            # digits defensible, since the lockout then counts against the
            # person being tried rather than the whole staff grid. So a code
            # belonging to somebody else is not wrong, it is being asked of
            # the wrong person, and the prompt has to say which person it
            # asked so the answer ("tap the name first") is obvious.
            said = str(exc)
            if approver.id == actor.id and "no pin is set" not in said.lower():
                said = f"{said} Checked against you, not a colleague."
            refuse(said)
    elif password:
        if not verify_password(password, approver.password_hash):
            refuse("That password was not accepted.")
    else:
        refuse("Enter a PIN or a password to authorise this.")
    if approver.role not in action.approvers and approver.role != "admin":
        refuse(f"{approver.full_name} may not approve this. "
               f"It needs {' or '.join(action.approvers)}.")
    if approver.id == actor.id and not action.self_approval:
        refuse(f"'{action.name}' needs a second person. "
               f"Ask {approvers_phrase(action.approvers)}.")

    grant = StepUpGrant(
        action=action_key, token=secrets.token_urlsafe(24),
        requested_by_id=actor.id, approved_by_id=approver.id,
        granted=True, context=context, expires_at=_expiry())
    db.add(grant)
    db.commit()
    db.refresh(grant)
    return grant


def redeem(db: Session, *, action_key: str, token: str, actor: User) -> StepUpGrant:
    """Spend a grant. Single-use, single-action, and only by the person it was issued to."""
    grant = db.query(StepUpGrant).filter(StepUpGrant.token == (token or "")).first()
    if grant is None or not grant.granted:
        raise StepUpError("That authorisation is not valid.")
    if grant.action != action_key:
        raise StepUpError(
            f"That approval was for "
            f"'{ACTIONS[grant.action].name.lower()}'.")
    if grant.requested_by_id != actor.id:
        raise StepUpError("That authorisation was issued to a different user.")
    if grant.used_at is not None:
        raise StepUpError("That authorisation has already been used.")
    if grant.expires_at and datetime.utcnow() > grant.expires_at:
        raise StepUpError("That authorisation has expired, ask again.")
    grant.used_at = datetime.utcnow()
    db.commit()
    return grant


def describe(action_key: str) -> dict:
    action = ACTIONS.get(action_key)
    if action is None:
        return {}
    return {"key": action.key, "name": action.name, "why": action.why,
            "approvers": list(action.approvers), "self_approval": action.self_approval,
            "valid_seconds": GRANT_TTL_SECONDS}


def catalogue() -> list[dict]:
    return [describe(k) for k in sorted(ACTIONS)]


def demand(db: Session, *, action_key: str, token: str, actor: User) -> None:
    """The same gate as the dependency, but asked for from inside a handler.

    `require_step_up` is a FastAPI dependency, so it runs before the endpoint
    body and cannot know anything the body works out. That is fine for "voiding
    a sale always needs a password" and useless for "an adjustment needs one
    when it is worth more than a hundred", because the worth is computed from
    the request and the product.

    Raises the identical 428 with the identical payload, so a screen that
    already knows how to answer one of these needs no second implementation.
    """
    from fastapi import HTTPException

    if not token:
        detail = {"error_code": "STEP_UP_REQUIRED", **describe(action_key)}
        detail["message"] = (
            # Says code, because the dialog asks for a code. See the note on
            # the same message in periods_router.
            f"'{detail.get('name', action_key)}' needs your code before it "
            "can be done. " + ("Ask " + approvers_phrase(detail.get("approvers", []))
                           + " to approve it."
                           if not detail.get("self_approval") else
                           "Enter your code to confirm."))
        raise HTTPException(status_code=428, detail=detail)
    try:
        redeem(db, action_key=action_key, token=token, actor=actor)
    except StepUpError as exc:
        raise HTTPException(status_code=403, detail={
            "error_code": "STEP_UP_INVALID", "message": str(exc)}) from exc
