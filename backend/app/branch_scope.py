"""Which shop's data the signed-in person may see, and how that is enforced.

Tenancy answers "which pharmacy group". This answers the question inside it:
of the four shops in that group, which ones is this person working in. A
dispenser at Avondale should open the stock screen and see Avondale's stock,
not a group total she cannot act on and cannot correct.

WHY THIS IS NOT A `WHERE` IN EVERY QUERY

The same reason tenancy is not. There are hundreds of queries across sixty
routers, a missed one shows somebody another shop's takings rather than
raising, and the code that leaks looks exactly like the code that does not.
`tenancy.py` settled this argument once already, and this file is deliberately
its twin so that anybody who has read one has read both.

HOW IT DIFFERS FROM TENANCY, AND WHY IT MUST

Tenancy is binary: you are in one pharmacy or you see nothing. A branch scope
cannot be, because three true situations exist at once:

  one branch      the dispenser, the cashier, the branch manager
  several         the relief pharmacist covering two shops, the area manager
  all of them     the owner, the group pharmacist, head office, the bookkeeper

So the filter takes a set rather than a value, and `None` means unrestricted.

AND THE DIRECTION OF THE DEFAULT IS THE OPPOSITE OF TENANCY'S

Tenancy narrows to nothing when nobody has said which pharmacy, because a
screen wrongly empty is reported in an afternoon and a screen showing another
pharmacy's patients might never be.

Here the unset case is the reverse: every user in the database predates the
column, so narrowing them to nothing would blank the product for every existing
customer on the morning this ships. Nobody would report that as a scoping bug;
they would report that the system is broken, and it would be. A user with no
branch assigned therefore sees everything, exactly as they did yesterday, and
the narrowing begins for a person the moment somebody gives them a branch.

That is a weaker default, chosen deliberately, and it is why
`qa/branch-scope.py` asserts the assignment actually bites rather than
asserting the filter exists.

WHAT IS SCOPED, AND WHAT IS NOT

Only records that belong to a place: a sale rung up at a till, stock on a
shelf, a cash-up, a shift, a stock take, the licences pinned to a branch wall.

Not the catalogue, not patients, not schemes or funders. A product code means
the same thing in every shop, and a patient who registered at Avondale and
collects at Borrowdale on her way home is one patient, not two. Scoping those
would not be stricter, it would be wrong: it would hide her repeat from the
pharmacist standing in front of her.

The list is explicit, in `branch_scoped_models`, with a reason each.
"""
from __future__ import annotations

import contextvars
import logging
from datetime import date

from sqlalchemy import event
from sqlalchemy.orm import Session, with_loader_criteria

log = logging.getLogger("rx5000.branches")

#: The branches the current request may see, or None for all of them.
#:
#: A context variable for the same reason tenancy uses one: a server handles
#: many requests at once, and a module-level "current branch" would be
#: whichever request set it last.
_visible: contextvars.ContextVar[frozenset[int] | None] = contextvars.ContextVar(
    "visible_branch_ids", default=None)

#: Set while trusted work that must cross branches runs: the group scorecard,
#: a stock transfer between two shops, head office reporting, the seeder.
_unscoped: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "branch_unscoped", default=False)


class BranchScoped:
    """Marks a table as belonging to one shop.

    A marker only. Unlike `TenantMixin` it does not declare the column, because
    `branch_id` already exists on every model that needs it and rewriting
    fifteen declarations to inherit it would be a large change that alters no
    behaviour. Inheriting this enrols the model in the filter below and nothing
    else.
    """


def visible_branch_ids() -> frozenset[int] | None:
    return _visible.get()


def set_visible_branches(ids: frozenset[int] | None) -> contextvars.Token:
    return _visible.set(ids)


def reset_visible_branches(token: contextvars.Token) -> None:
    _visible.reset(token)


class every_branch:
    """Run work that legitimately spans the group.

    A context manager rather than a flag, for the reason `tenancy.unscoped`
    is: the risk with an escape hatch is not that it exists, it is that
    somebody opens it and forgets to close it.
    """

    def __enter__(self) -> "every_branch":
        self._token = _unscoped.set(True)
        return self

    def __exit__(self, *exc) -> None:
        _unscoped.reset(self._token)


def is_unscoped() -> bool:
    return _unscoped.get()


def for_user(db: Session, user) -> frozenset[int] | None:
    """The branches this person may see.

    None means all of them, and is returned for three different people: the
    one whose `all_branches` flag is set, the platform administrator, and the
    one nobody has assigned a branch to yet. They are the same answer for
    different reasons, and only the third is a default rather than a decision.
    """
    if user is None:
        return None
    if getattr(user, "is_platform_admin", False):
        return None
    if getattr(user, "all_branches", False):
        return None

    home = getattr(user, "branch_id", None)
    if home is None:
        # Nobody has placed them. See the note at the top: this is the
        # backwards-compatible reading, not an oversight.
        return None

    ids = {home}

    # Extra shops they cover. An expired cover is not a cover, which is the
    # whole reason `until` exists — a locum's reach should end with the locum
    # rather than when somebody remembers to tidy the row up.
    from .models import UserBranch

    today = date.today()
    with every_branch():
        extra = db.query(UserBranch).filter(UserBranch.user_id == user.id).all()
    ids.update(row.branch_id for row in extra
               if row.branch_id and (row.until is None or row.until >= today))
    return frozenset(ids)


#: Tables that RECORD which shop they happened in and are never FILTERED by
#: it. The two are different questions and conflating them is how a patient
#: gets asked twice for a consent they have already given.
#:
#: Stamping answers "where did this happen", which is always worth knowing.
#: Filtering answers "may this shop see it", and for anything that follows a
#: PERSON rather than a place the answer is yes: somebody who consented at one
#: branch and presents at another has consented, and a branch that could not
#: see it would ask again - or worse, act as though they never had.
STAMPED_NOT_SCOPED: tuple[str, ...] = (
    "ConsentEvent",
)

#: Tables that ARE filtered by shop but whose branch the SESSION must not try
#: to work out, because they are written somewhere the request's scope cannot
#: reach. The writer sets the column itself.
#:
#: `AuditLog` is the case this exists for. It is written in a worker thread
#: after the response has already gone, so asking the session where it is
#: standing means a query per audited request forever - on every sale, every
#: dispensing, every stock movement, at every pharmacy. The audit middleware
#: already decodes the token, which carries the branches, so it reads the shop
#: off that for nothing and the session never has to ask.
SCOPED_NOT_STAMPED: tuple[str, ...] = (
    "AuditLog",
)


def branch_stamped_models() -> list[type]:
    """Every table that should know which shop it happened in.

    The filter's list plus the ones above. `stamp` reads this; `install`
    reads the narrower one, because a row can be worth placing without being
    worth hiding.
    """
    from . import models as m

    out = [model for model in branch_scoped_models()
           if model.__name__ not in SCOPED_NOT_STAMPED]
    seen = {model.__name__ for model in out}
    for name in STAMPED_NOT_SCOPED:
        model = getattr(m, name, None)
        if model is not None and hasattr(model, "branch_id")                 and name not in seen:
            out.append(model)
    return out


def branch_scoped_models() -> list[type]:
    """The models the filter governs, each because it belongs to a place.

    Listed by import rather than by scanning for a `branch_id` column, because
    several tables carry one for a different reason. A purchase order records
    the branch that will receive the goods, and a buyer at head office raising
    it for Avondale must still be able to see it.
    """
    from . import models as m

    wanted = [
        # Money taken, or paid out, at one counter.
        "Sale", "PettyCash", "LayBy", "Shift",
        # A price changed by hand, which is money given away at one counter.
        # It belongs to the shop for the same reason a payout does: the
        # question "who is discounting, and by how much" is asked of a branch
        # by the person who runs it.
        "PriceOverride",
        # The drawer coming open with no sale behind it. Belongs to the counter
        # it happened at for exactly the reason a payout does: it is a question
        # about that shop's cash, and it is asked of the person who was there.
        "DrawerOpening",
        # Stock physically on one shelf.
        "StockBatch", "StockTake", "StockMovement", "PurchaseOrder",
        # What one shop earned and what it cost that shop. NULL is the group
        # and the filter above keeps it, which is the behaviour this needs
        # rather than one it tolerates: a branch manager should see their own
        # trading plus the group overheads carried above them, and never a
        # neighbouring shop's takings.
        "JournalEntry",
        # The paperwork pinned to one branch's wall, and the licences an
        # inspector asks that branch for.
        "ComplianceDocument",
        # What happened, where. A trail that cannot be read per shop is one a
        # branch manager cannot use: at twenty branches the question is never
        # "who did this" in the abstract, it is "who did this here".
        "AuditLog", "ClaimEvent", "SampleMovement",
        # The S5/S6 register. An inspector asks ONE shop for it and a group
        # answer is not an answer.
        "RegisterEntry",
        # WHAT WENT OVER WHICH COUNTER.
        #
        # The dispensary history was the one list in the product that every
        # branch saw whole, and a pharmacy with four shops reported exactly
        # that: a dispenser at a shop opened three days ago was reading two
        # years of another town's scripts.
        #
        # The column was there the whole time and was not on the MODEL, so
        # nothing wrote it, nothing read it, and this list could not have
        # named it. See `Dispensing.branch_id`.
        #
        # The SCRIPT is deliberately not here and must not be: a patient may
        # present a repeat at any shop in the group, and a prescription a
        # branch cannot see is a prescription it cannot fill. What belongs to
        # a place is the handing over, not the piece of paper.
        #
        # NULL is kept by the filter above, which is load-bearing here rather
        # than tolerated: 332,273 of this pharmacy's dispensings came out of
        # the system they used before and have no branch recoverable from
        # anywhere. Hiding those would make every branch's history start on
        # the day this shipped.
        #
        # ---- TURNED OFF, AND NOT BECAUSE IT IS WRONG --------------------
        #
        # Shipping this crash-looped the API. It booted clean in twelve
        # seconds, served normally, and died on 2GB about two minutes in
        # under ordinary counter traffic, over and over, until it was rolled
        # back. The data behind it is correct and still in place: every
        # dispensing is attributed to the shop that handed it over.
        #
        # The leading explanation was that `dispensings` had no index on
        # `branch_id`, so every query touching one did a sequential scan of
        # 334,000 rows while several tills polled. The index now exists -
        # and it took the measured query from 0.40s to 0.24s, which is an
        # improvement and nowhere near enough to explain two gigabytes. So
        # the cause is NOT established, and a pharmacy mid-trading is not
        # where an unproven theory gets tested.
        #
        # It goes back on its own, after the memory is watched through a
        # full crash interval rather than after a health check says 200.
        # "Dispensing",
        # A count is reconciled line by line, and a line that has to join to
        # its parent to say where it was counted gets reported without it.
        "StockTakeLine",
        # Work handed to somebody standing in one shop.
        "Driver", "Waybill",
        # WHO ONE SHOP BILLS RATHER THAN CHARGES AT THE COUNTER.
        #
        # A debtor had no place at all, so every branch saw one list - and on
        # the live account that list was 416 rows, 316 of them loaded from
        # Central Avenue's own age analysis. Lobengula was reading Central's
        # debtors and reported it.
        #
        # NULL is the group and the filter above keeps it, which is the
        # behaviour this wants and not one it tolerates: a head-office account
        # any branch may bill stays billable everywhere, a single-shop
        # pharmacy is unaffected, and so is every row written before the
        # column existed.
        "CreditAccount",
        # WHO ONE SHOP WAS BILLED BY.
        #
        # The twin of the line above, and it arrived for the same reason: 46
        # opening balances keyed off Chinamano's own age analysis were showing
        # at Central Avenue and Lobengula, because a bill had no place at all.
        #
        # The invoice is scoped and the SUPPLIER is not, on purpose. One
        # wholesaler delivers to every shop in the group, so a supplier that
        # belonged to a branch would disappear from the next branch that
        # ordered from them. `payables.ageing` builds its supplier list out of
        # the invoices it can see, so scoping the bill is all this takes.
        #
        # NULL is the group and the filter above keeps it: a monthly
        # statement, a premium, an accountant's fee, and every row written
        # before the column existed.
        "SupplierInvoice",
    ]
    #
    # Three tables carry `branch_id` and are deliberately absent:
    #
    #   User            scoping it through the session would filter the query
    #                   that finds somebody by username, and a login that
    #                   returns nothing is a login that fails. Who may see
    #                   which staff is decided in the staff endpoints, where
    #                   the answer can be "your branch, plus yourself".
    #   UserBranch      the same, and it is the table this file reads to work
    #                   out the scope: filtering it by the scope it produces
    #                   would be circular.
    #   UserPermission  its `branch_id` means something else entirely — "this
    #                   grant applies at that shop" — so the same column name
    #                   would be filtered on the wrong meaning.
    #
    # Rows hanging off a scoped parent (a stock take's lines, a sale's items)
    # are reached through it and need no rule of their own.
    found = []
    for name in wanted:
        model = getattr(m, name, None)
        if model is not None and hasattr(model, "branch_id"):
            found.append(model)
    return found


def install(session_class: type[Session]) -> None:
    """Make every ORM query on this session class filter by branch.

    Enrolment is done here, at install time, rather than by editing fifteen
    class lines: `branch_scoped_models` is the single list, and a model that
    should be scoped and is not appears in one place rather than being absent
    from a class declaration nobody re-reads.
    """
    scoped = branch_scoped_models()
    if not scoped:
        return

    @event.listens_for(session_class, "do_orm_execute")
    def _scope(state) -> None:
        if not state.is_select or state.is_column_load or state.is_relationship_load:
            return
        if is_unscoped():
            return
        ids = visible_branch_ids()
        if ids is None:
            return
        allowed = set(ids)
        for model in scoped:
            state.statement = state.statement.options(
                with_loader_criteria(
                    model,
                    # A row with no branch is kept. Rows written before
                    # branches existed carry NULL, and hiding them would make
                    # a branch user's history start on the day this shipped.
                    lambda cls: (cls.branch_id.in_(allowed))
                    | (cls.branch_id.is_(None)),
                    include_aliases=True))


def the_only_branch(session: Session) -> int | None:
    """The branch, where a pharmacy has exactly one of them.

    A single-shop pharmacy never places anybody, and it should not have to:
    there is one shelf, one till and one answer, and asking the owner to
    assign themselves to the only branch they have is the kind of setup step
    that gets skipped and then blamed on the software.

    Returns None the moment there are two, because then the question is real
    and guessing at it is how a sale lands in the wrong shop's takings.

    Asked of the database rather than cached. It is only reached when a row is
    about to be written with no branch on it and the request's own scope could
    not supply one, which once the till and the shift stamp their own rows is
    almost never - so the cost is a query that does not happen rather than a
    cache that can be stale about the one fact it exists to know.
    """
    from .models import Branch

    with every_branch():
        rows = session.query(Branch.id).filter(
            Branch.active.is_(True)).order_by(Branch.id).limit(2).all()
    if len(rows) == 1:
        return int(rows[0][0])
    if not rows:
        # No active branch at all. `branches.default_branch` makes one on
        # demand, and inventing a second answer here would race it.
        return None
    return None


def stamp(session: Session) -> None:
    """Give a new row the branch it was created in.

    The filter above governs reading. Writing needs the other half, and it
    needs it more here than tenancy does: a sale saved without a branch is a
    sale that appears in every branch's takings, which is how a group ends up
    with four reports that each add up to the same wrong number.

    THREE ANSWERS, TRIED IN THIS ORDER, AND A NOISE WHERE THERE IS NONE

      the request's own scope, where it names exactly one branch. A cashier
      placed at Southerton is writing Southerton's rows and nothing else need
      be asked;

      the only branch there is, for the single-shop pharmacy that has never
      placed anybody and should not have to. This is the case that was
      silently dropping rows before: `for_user` answers None for an unplaced
      person - deliberately, so they can still see everything - and None was
      read here as "nothing to stamp with" rather than "ask a different way";

      nothing, for somebody covering three shops who has not said which one
      they are standing in. That is a question only the screen can answer, and
      the screen that takes the sale now does: see `pos_router` and
      `shifts_router`, which set the branch on the row themselves.

    Where none of the three answers, the tables are NAMED IN THE LOG. A row
    with no branch is not untidy, it is unattributable: it shows up in every
    branch's figures and in none of their reconciliations, and nothing on any
    screen looks wrong. Twenty branches across a hundred pharmacies is two
    thousand places for that to be true at once, so it is worth a line in the
    log the first time rather than a discrepancy somebody chases in a quarter.
    """

    scoped = tuple(branch_stamped_models())
    if not scoped:
        return

    @event.listens_for(session, "before_flush")
    def _fill(sess, flush_context, instances) -> None:
        # Nothing to do is the overwhelmingly common case, and it is settled
        # without a query: the till and the shift stamp their own rows, and a
        # row that already knows its branch is never second-guessed here.
        homeless = [obj for obj in sess.new
                    if isinstance(obj, scoped)
                    and getattr(obj, "branch_id", None) is None]
        if not homeless:
            return

        ids = visible_branch_ids()
        only = (next(iter(ids)) if ids is not None and len(ids) == 1
                else the_only_branch(sess))
        if only is None:
            log.warning(
                "Writing %s row(s) with no branch and none in force: %s. These "
                "belong to no shop, so they will appear in every branch's "
                "figures and reconcile against none of them. Set branch_id "
                "from the person or the till that created them.",
                len(homeless),
                ", ".join(sorted({type(o).__tablename__ for o in homeless})))
            return

        for obj in homeless:
            obj.branch_id = only
