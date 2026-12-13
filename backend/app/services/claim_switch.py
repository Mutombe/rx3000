"""Putting the dispensary's own claim through the switch, where there is one.

WHAT WAS WRONG WITH THIS BEFORE

`claims_engine` says of itself that it is "a simulated switch with the same
request/response shape a real integration would use". It adjudicates a claim
against a rule in this software, writes "Approved in full by CIMAS" against it,
and tells nobody that CIMAS has never heard of it. Meanwhile the gateway - the
validation, the error vocabulary, the audit trail, the NH263 adapter - sits
beside it with no caller in the product at all.

So there were two claiming paths: a real one nothing used, and a simulated one
the counter used all day. This is the bridge.

WHAT IT WILL NOT DO

Change what happens for a pharmacy that has no switch. A funder has to be
registered against the scheme, and routed to something other than the
simulator, before a claim leaves the building; without that, the dispensary
adjudicates the way it always has. That is deliberate: the shops running this
today claim on paper and by spreadsheet, and a release that started sending
their claims somewhere would be a release that stopped their counter.

WHEN THE SWITCH CANNOT ANSWER, THE CLAIM IS DEFERRED AND NOT INVENTED

`claims_engine.defer_claim` already exists for exactly this and says why: the
switch is down and the medicine still has to go out. A funder that refuses the
claim is a rejection, in the funder's own words; a switch that cannot be
reached is a deferral, to be sent again later. Those are different things and
the one thing neither of them is, is an approval.
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from types import SimpleNamespace

from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import nexus_funders, tenancy
from ..models import Branch, Funder, Patient, Pharmacy, Sale, ScriptDocument
from . import claim_documents, claim_trail, currency, gateway, scheme_codes

log = logging.getLogger("rx5000.claims")

#: The gateway's seven adjudication outcomes, as the `Claim.status` this
#: product keeps. PENDED is the one worth looking at twice: a funder has taken
#: the claim and a human there has to decide, so it is still submitted and the
#: money is still coming. Calling it rejected writes off what has not been
#: refused.
STATUS = {
    "APPROVED": "approved",
    "PARTIAL": "partial",
    "PENDED": "submitted",
    "SETTLED": "approved",
    "REJECTED": "rejected",
    "REVERSED": "reversed",
    "REVERSAL_FAILED": "submitted",
}

#: Gateway error codes that mean the claim never reached a funder, so it is
#: worth sending again. Everything else is the funder having answered.
WORTH_ANOTHER_GO = ("SWITCH_TIMEOUT", "SWITCH_UNAVAILABLE",
                    "SWITCH_NOT_CONFIGURED", "SWITCH_REJECTED_CREDENTIALS")


@dataclass
class Route:
    """Whether this claim has a switch to go to, and what to say if not."""
    funder: Funder | None = None
    said: str = ""
    #: Whether this scheme is pointed at a fund at all, which is a different
    #: question from whether the claim can go.
    #:
    #: A scheme with no fund against it was never set up to claim through a
    #: switch, and answering it in this pharmacy is the arrangement rather
    #: than a fault - most schemes in Zimbabwe are not on NH263 and are
    #: claimed on a batch. A scheme that IS pointed at a fund and still will
    #: not carry a claim is a different thing entirely: somebody meant it to
    #: go, it did not, and nothing will pick it up later, because a real-time
    #: scheme is excluded from batching. That is the claim that has to be
    #: held for a person instead of filed as settled.
    linked: bool = False

    @property
    def usable(self) -> bool:
        return self.funder is not None

    @property
    def meant_to_go(self) -> bool:
        """It was pointed at a fund and still cannot be sent."""
        return self.linked and not self.usable


def route(db: Session, patient: Patient, sale: Sale) -> Route:
    """The funder behind this patient's scheme, in the currency it settles in.

    THE SAME SCHEME IN TWO CURRENCIES IS TWO FUNDS, which is NH263's own
    arrangement and not a modelling choice: Cimas USD and Cimas ZWG carry
    different codes, claim separately and settle separately. So a claim in US
    dollars must go to the US dollar fund, and where only the other one is
    registered the claim does not go at all - billing a ZWG fund in dollars is
    worse than not billing it.

    THE CURRENCY IS THE FUND'S, NOT THE SALE'S. This read `sale.currency_code`
    and so asked the question in whatever the shop priced in, which for a
    dollar shop meant a ZiG scheme could never be claimed from: 275 insured
    patients at CareXpress, correctly refused for ever. Marking their sales
    ZiG instead made the routing work by making the sale lie about its own
    figures, which is how a claim went out asking a ZiG fund for 2.00 against
    medicine priced at 2.00 USD.

    So the fund decides, the sale keeps its own money, and the claim converts
    between them. `sale` is still taken because every caller has one and a
    later rule may need it, but the currency no longer comes off it.
    """
    answered = route_in(db, patient, currency.for_a_patient(db, patient))
    if answered.usable:
        return answered

    # AND IF OUR OWN TABLE CANNOT SAY WHICH FUND, THEIRS CAN.
    #
    # Everything above is this pharmacy's own setup, and a claim held because
    # of it is a claim held for a reason the patient had nothing to do with.
    # The scheme's name always identifies the ADMINISTRATOR, and their
    # platform will say which of their funds this member is actually on - in
    # one call, section 8.2, the same call the standing mark already makes.
    #
    # So the fund stops being something to infer. It is a fact to be fetched,
    # and it comes from the only party entitled to state it.
    #
    # ONLY HERE, AND NOT IN `route_in`. This is the claim-sending path and it
    # already costs a round trip; `route_in` is also what the sidebar badge
    # and the dispensary's estimate ask, and putting a network call behind a
    # badge that refreshes on every navigation is how a counter comes to wait
    # on sixteen funders to draw a number nobody asked for.
    theirs = member_fund(db, patient, sale)
    if theirs is not None:
        return theirs
    return answered


def member_fund(db: Session, patient: Patient, sale: Sale) -> Route | None:
    """The fund the funder themselves say this member is on.

    Returns `None` where the question could not be put or was not answered,
    and the caller keeps whatever its own table concluded.

    WHY THIS IS NOT A GUESS, which is the whole reason it exists. The first
    attempt at routing an unlinked scheme took the administrator's first fund,
    and against the live register that sent a Northern Alliance member to
    Alliance Health Options - a different society - and a Nyaradzo member to
    BonVie Platinum. The administrator answers a lookup; the FUND decides the
    verdict, so an administrator-shaped guess is a claim adjudicated against
    the wrong benefit and settled to the wrong account.

    This asks instead. `fund_discovery.ask_the_funder` sends the membership
    under the administrator's code with NO fund code, precisely so the fund in
    the reply is theirs rather than ours echoed back, and every one of their
    sixty-one funds already has a row in this table - so there is nothing to
    create and nothing to link. The claim goes to the fund they named.

    Their refusals are left to the caller's own sentence. A lookup that
    reaches them and finds no beneficiary is a fact about the card, not about
    this routing, and `member_standing` is where a counter is told about it.
    """
    scheme = getattr(patient, "medical_aid", None)
    if scheme is None:
        return None
    from . import fund_discovery
    try:
        asked = fund_discovery.ask_the_funder(db, scheme, patient,
                                              provider(db, sale))
    except Exception:                                      # noqa: BLE001
        # Every failure here is a reason the claim stays where it was, and
        # every one of them is already said in words by whatever the caller
        # had concluded. Swallowed rather than raised: a lookup that cannot be
        # put must not take the dispensing down with it.
        return None

    code = (asked.get("fund_code") or "").strip().upper()
    if not code:
        return None
    row = (db.query(Funder)
           .filter(func.upper(Funder.switch_fund_code) == code,
                   Funder.active.is_(True))
           .order_by(Funder.id).first())
    if row is None:
        return None
    adapter = gateway.ADAPTERS.get((row.switch_id or "").upper())
    if adapter is None or adapter.switch_id == "SIMULATOR":
        return None
    return Route(funder=row, linked=True)


#: EVERY FACT ABOUT A MEMBER THAT ROUTING, PRICING OR AN ENQUIRY READS.
#:
#: Derived rather than chosen: these are the names that appear in
#: `getattr(patient, ...)` across the services and the routers. If a new one
#: is added there it belongs here too, and `a_member` will then carry it
#: everywhere without four separate edits.
MEMBER_FACTS = (
    "id", "pharmacy_id",
    "medical_aid_id", "medical_aid", "medical_aid_number", "dependent_code",
    "first_name", "last_name", "date_of_birth",
    "national_id", "id_number",
    "funder_fund_code", "funder_fund_seen_at", "biometric_enrolment",
)


def a_member(patient=None, **said):
    """A stand-in for a member, carrying every fact routing reads.

    WHY THIS EXISTS, AND WHAT IT REPLACED.

    Four places built one of these by hand, as a `SimpleNamespace` with the
    fields each author happened to need:

        verify a print      claiming_router    the fingerprint
        enrol a print       claiming_router    the enrolment
        who is this         claiming_router    an enquiry about somebody else
        estimate a claim    prescriptions_router

    `funder_fund_code` - the fund the funder's own platform named for a
    membership, and the fact `named_fund` routes on - was carried by exactly
    ONE of the four. The other three omitted it, and omitting it is not
    neutral: `named_fund` reads it with `getattr(patient, ..., "")`, so an
    object that never had the field is indistinguishable from a membership
    the funder has not yet placed. Routing then falls through to the aid's
    own links, which is a DIFFERENT FUND, and on this register often a
    different currency.

    Reported as "why is fingerprint scanning a gamble". A print verified for
    a member whose record says FMGUZW - First Mutual's US dollar fund - went
    up against whichever fund the ZWG aid row links, and their vault holds a
    print for the member but not under that fund, so it refuses WITH EVERY
    SCORE NULL. That is the one branch that prints "try the other index
    finger, and wipe the sensor". Nothing is wrong with the finger.

    THE FIX IS THAT THE STAND-IN NOW INHERITS. Every fact defaults from the
    record, so forgetting one is no longer possible; a caller overrides only
    what this particular question changes. An unknown keyword raises, so a
    typo fails here instead of quietly routing somewhere else.

    `a_member(held, medical_aid=scheme, medical_aid_id=scheme.id)` asks about
    the patient on their own card. Blanking a fact is explicit and stays
    possible - the "who is this" enquiry passes `national_id=""` because it
    is a question about somebody else.
    """
    unknown = set(said) - set(MEMBER_FACTS)
    if unknown:
        raise TypeError(
            f"a_member() got {sorted(unknown)}, which routing never reads. "
            f"Add it to MEMBER_FACTS if it is a fact about a member.")
    facts = {k: getattr(patient, k, None) for k in MEMBER_FACTS}
    facts.update(said)
    # STRINGS, NOT None. `split_membership` and the funder payloads call
    # `.strip()` on these, and a stand-in built from no patient at all would
    # otherwise carry None where the record carries "".
    for k in ("medical_aid_number", "dependent_code", "first_name",
              "last_name", "national_id", "id_number", "funder_fund_code",
              "biometric_enrolment"):
        if facts.get(k) is None:
            facts[k] = ""
    return SimpleNamespace(**facts)


def named_fund(db: Session, patient: Patient):
    """The fund the funder's OWN PLATFORM named for this membership, or None.

    THE FUND THEY NAMED BEATS ANYTHING THIS SIDE CAN WORK OUT.

    `patients.funder_fund_code` is a column, written by `member_standing` from
    the lookup that already happens when a patient is chosen at the counter.
    No call is made here.

    Measured at Care Xpress Chinamano on 19 November 2026 against their
    production estate: every fingerprint sent under a fund the funder had
    named matched (25 of 39); every one sent under a different fund of the
    same administrator was refused (0 of 18). Their platform answers a
    wrong-fund verify with "Biometric VERIFY Failed" and three null scores,
    which this product then read out as a finding about the patient.

    WHY IT IS A FUNCTION OF ITS OWN, which is the lesson of 9 December 2026.

    This test used to live inside `route_in` alone, so the claim was ROUTED by
    the fund the funder named and DENOMINATED by `currency.for_a_patient`,
    which read the currency off the active funds on the patient's medical aid
    row. Those are two different facts about one claim, and 39 patients at
    Care Xpress had them disagree ACROSS A CURRENCY. On CLM261200081 the
    card is on FMGUZW, First Mutual's US dollar fund, while the patient
    record sits on the FIRST MUTUAL HEALTH ZWG row, so it asked a US
    dollar vault for 910.00 against a 26.00 US dollar script - the rate, 35,
    applied to a claim that was never going to a ZiG vault - and they
    part-paid 136.74. CLM261100213 went the same way and was APPROVED at
    490.00.

    It also explains the four December claims whose stored answer said "USD"
    on what we had recorded as a ZiG claim. That was read on 8 December as
    NH263 echoing the wrong currency. They were right and we were wrong: the
    claim really had gone to a US dollar fund. See
    `a-funders-echo-can-name-the-wrong-money`.

    So the fund is decided ONCE, here, and both the routing and the money ask
    this question rather than each answering it for itself.
    """
    if patient is None:
        return None
    named = str(getattr(patient, "funder_fund_code", "") or "").strip().upper()
    if not named:
        return None
    theirs = (db.query(Funder)
              .filter(func.upper(Funder.switch_fund_code) == named,
                      Funder.active.is_(True))
              .order_by(Funder.id).first())
    if theirs is None:
        return None
    adapter = gateway.ADAPTERS.get((theirs.switch_id or "").upper())
    # A simulator is not a switch; see `decide`. Falling through to the aid's
    # own table is right - their fund existing on a row that goes nowhere is
    # not a reason to stop claiming, and the money must fall through with it
    # or the two disagree again.
    if adapter is None or adapter.switch_id == "SIMULATOR":
        return None
    return theirs


def route_in(db: Session, patient: Patient, currency: str) -> Route:
    """The same routing for a counter that has a currency and no sale yet.

    A print is matched against the funder before the dispensing exists, and it
    must be matched against the SAME fund the claim will go to - the US dollar
    fund and the ZWG fund hold different vaults under one scheme's name.
    """
    if not patient or not patient.medical_aid_id:
        return Route(said="This patient has no medical aid on file.")

    # THE FUND THEY NAMED BEATS ANYTHING THIS SIDE CAN WORK OUT.
    #
    # WHAT THIS IS FIXING, because the first version of it was shipped with a
    # headline wider than the thing itself. `member_fund` asks the funder
    # which fund a member is on - and it hangs off `route`, which only
    # reaches it when `route_in` has FAILED. A scheme with fund rows linked
    # never fails, so every such patient kept the guess below: the fund whose
    # currency matches, and where several match, the lowest row id.
    #
    # Measured at Care Xpress Chinamano on 19 November 2026, against their
    # production estate: every fingerprint sent under a fund the funder had
    # named matched (25 of 39); every one sent under a different fund of the
    # same administrator was refused (0 of 18). Their platform answers a
    # wrong-fund verify with "Biometric VERIFY Failed" and three null scores,
    # which this product then read out as a finding about the patient. One
    # Cimas member whose own reply put them on CHINZW in US dollars had their
    # print refused seven times and their claim priced in ZWG.
    #
    # NO CALL IS MADE HERE. This is a column, written by `member_standing`
    # from the lookup that already happens when a patient is chosen at the
    # counter. `route_in` is what the sidebar badge asks on every navigation
    # and on a timer, and it stays as cheap as it was - which was the whole
    # reason the question was left to `route`, and the whole reason this is
    # remembered rather than asked.
    theirs = named_fund(db, patient)
    if theirs is not None:
        return Route(funder=theirs, linked=True)

    funders = (db.query(Funder)
               .filter(Funder.medical_aid_id == patient.medical_aid_id,
                       Funder.active.is_(True))
               .order_by(Funder.id).all())
    if not funders:
        # THE ADMINISTRATOR ANSWERS, SO ASK THEM, rather than holding the
        # claim here and telling a dispenser to go and edit a patient record.
        # See `kin_funder` - the message that used to appear here is the whole
        # reason this branch exists.
        kin = kin_funder(db, patient.medical_aid)
        if kin is not None:
            return Route(funder=kin, linked=True)
        return Route(said=_unrouted(db, patient))
    return decide(funders, currency)


def decide(funders: list, currency: str) -> Route:
    """Which of a scheme's funds a claim goes to, once the rows are in hand.

    SPLIT OUT OF `route_in` SO THERE IS STILL ONLY ONE OF IT. The sidebar
    badge has to count the schemes whose claims reach nobody, and it has a
    budget of three queries for the whole sidebar - so it loads every scheme
    and its funds in one go and asks this per scheme, rather than calling
    `route_in` and paying for a query each. Writing the same four tests a
    second time for the badge is how a badge comes to disagree with the
    counter, and the day it did, the badge would read zero.

    Takes the ACTIVE funders for one scheme and the currency the claim will be
    in. `funders` is never empty here: a scheme with no fund cannot claim and
    its explanation needs the database, which is `_unrouted`'s job.
    """
    currency = (currency or "").upper()
    if currency:
        matching = [f for f in funders
                    if (f.currency_code or "").upper() == currency]
        if not matching:
            # A CLAIM CARRIES NO CURRENCY, SO THERE IS NO WRONG ONE TO PAY IN.
            #
            # This refused the claim and said "a claim in the wrong currency
            # would be paid in the wrong currency". `payload` directly below
            # says the opposite, and it is the one that builds the request:
            # NH263's claim has no currency field, so the fund decides, and
            # `currency.for_a_claim` converts the whole claim into the fund's
            # own currency before it goes. There was never a currency on the
            # wire for the two to disagree about.
            #
            # WHAT IT COST. Their register publishes 61 funds and exactly one
            # is called plainly "First Mutual Health": it is ZWG, because
            # every plain society fund there is. A pharmacy carrying its
            # patients on a USD "First Mutual Health" row therefore matched
            # nothing, and a dispensary with the bag packed was told at the
            # counter that the scheme had "no NH263 fund code" - about a
            # funder whose thirteen codes we hold in full. The code was never
            # missing. This check refused the only one that fits.
            #
            # ONE FUND IS NOT A CHOICE, SO IT IS NOT A QUESTION. Where the
            # scheme has exactly one fund, that fund is where the claim goes
            # and the figures convert into it.
            if len(funders) == 1:
                funders = list(funders)
            else:
                # SEVERAL, IN A CURRENCY THIS SALE IS NOT IN, IS GENUINELY
                # AMBIGUOUS - a USD vault and a ZWG vault under one name hold
                # different money and picking for somebody would be guessing
                # with their benefit. Said in one line, because the counter
                # cannot settle it either way.
                held = ", ".join(sorted({(f.currency_code or "?").upper()
                                         for f in funders}))
                return Route(said=(
                    f"This sale is in {currency} and this scheme has several "
                    f"funds, none of them in that currency ({held}). A claim "
                    f"converts into its fund's currency, so with more than "
                    f"one there is no way to tell which vault it belongs "
                    f"to."), linked=True)
        else:
            funders = matching
    elif len(funders) > 1:
        return Route(said=(
            "This sale does not say which currency it is in and the switch "
            "knows this scheme in more than one, so there is no way to tell "
            "which fund to claim from."), linked=True)

    funder = funders[0]
    adapter = gateway.ADAPTERS.get((funder.switch_id or "").upper())
    if adapter is None:
        return Route(linked=True,
                     said=f"No adapter is registered for switch "
                          f"{funder.switch_id!r}, so the claim stayed here.")
    # A SIMULATOR IS NOT A SWITCH. Routing to it would move a fabricated
    # adjudication from one place to another and make it look like it had been
    # somewhere, which is worse than leaving it where everybody knows it is.
    if adapter.switch_id == "SIMULATOR":
        return Route(said=(f"{funder.name} is routed to the claims simulator, "
                           "which adjudicates here and files nothing with "
                           "anybody."), linked=True)
    return Route(funder=funder, linked=True)


#: The membership number and dependant code as they should go on the wire.
#:
#: A quarter of CareXpress's patients are held with the dependant code written
#: onto the end of the number - "2015582351-00" - and NH263 match nobody on
#: that form. `member_standing` asks the number both ways and writes back the
#: one the funder answered on, so a patient who has been looked up is already
#: clean. One who has NOT - a claim raised on a record nobody opened today,
#: a fingerprint taken straight away - still carries the glued form, and
#: every path below read the column raw.
#:
#: So the split is applied at the wire, by the one copy of the rule. The
#: dependant code on the record WINS where it is set to anything but the
#: importer's default: the funder may already have corrected it, and a tail on
#: a number is weaker evidence than an answer.
def _on_the_wire(patient) -> tuple[str, str]:
    """This beneficiary's membership number and dependant code, for NH263."""
    from . import nexus_member
    stored = str(getattr(patient, "medical_aid_number", "") or "").strip()
    filed = str(getattr(patient, "dependent_code", "") or "").strip()
    bare, glued = nexus_member.split_membership(stored)
    if not glued or bare == stored:
        return stored, filed
    return bare, (filed if filed and filed != "00" else glued)


def kin_funder(db: Session, scheme) -> Funder | None:
    """The fund that reaches this scheme's administrator, on a sibling row.

    WHY A CLAIM IS NO LONGER HELD OVER A FUND CODE.

    `_unrouted` already found this row. It looked up the administrator from the
    scheme's name, found the sibling scheme whose fund reaches them, and then
    returned a sentence telling the dispenser to move the patient onto it -
    with the medicine bagged and the patient watching. The system knew the
    answer and asked a person to carry it out, which is the one thing this
    product is not supposed to do.

    And the instruction could not be followed anyway. One fund answers for one
    scheme, so the fund cannot be moved onto the row the patients are on; and
    moving the patient means editing their record at a till over a code that
    has nothing to do with them. Meanwhile the claim sat here as "worked out
    locally" - which is a real-time scheme excluded from batching, so nothing
    would ever pick it up.

    WHAT THE FUND CODE ACTUALLY DECIDES. Not who answers - the ADMINISTRATOR
    answers, and `fund_discovery._administrator` is how we know which one. The
    fund code decides the verdict and the currency the funder settles in; an
    NH263 claim carries no currency field of its own. So a USD sale on a
    scheme whose only registered fund is ZWG is not a claim in the wrong
    currency - it is a claim whose fund converts, which is what the register
    says that fund is for.

    SO THE CLAIM GOES, AND NOTHING IS SAID AT THE COUNTER. A lookup the
    administrator answers carries no prose; the route is on the claim's trail,
    where somebody reconciling can see it, and not in front of a patient.

    Returns `None` where no sibling reaches them, which is the genuine
    configuration fault `_unrouted` still explains.
    """
    if scheme is None:
        return None
    from . import fund_discovery
    try:
        admin_code, _who = fund_discovery._administrator(scheme)
    except Exception:                                          # noqa: BLE001
        return None
    if not admin_code:
        return None

    # BY THE ADMINISTRATOR'S OWN CODE, NEVER BY THE NAME. The name is the
    # thing that failed to match in the first place - a plain "First Mutual
    # Health" against a register that holds "First Mutual Health ZWG".
    # No join: the sibling scheme's own row is not needed, only that the fund
    # belongs to a different one.
    kin = (db.query(Funder)
           .filter(func.upper(Funder.switch_funder_code) == admin_code.upper(),
                   Funder.active.is_(True),
                   Funder.medical_aid_id != scheme.id)
           .order_by(Funder.id).all())
    # ONE FUND, OR NOTHING. THIS IS THE CORRECTION THAT MATTERS.
    #
    # The first version of this took the administrator's first fund. Run
    # against the live register that sent "Northern Usd Biometric" to Alliance
    # Health Options - a DIFFERENT SOCIETY from Northern Alliance, both
    # administered by AHA - and "Nyaradzo Medical Aid", twenty-six cards, to
    # BonVie Platinum while "BonVie Nyaradzo Fund" sat unused.
    #
    # The administrator answers a lookup. THE FUND DECIDES THE VERDICT. So
    # getting the administrator right and the fund wrong is not most of the
    # way there: it is a claim adjudicated against the wrong benefit and
    # settled to the wrong account, found on a remittance a month later -
    # exactly what `nexus_funders.load` refuses to risk by matching on names.
    # Held at a counter is the better failure, because somebody sees it.
    #
    # So the fund has to be the only candidate there is. Where the
    # administrator publishes several, the scheme needs pointing at one by a
    # person, once, and `_unrouted` says so.
    # AND NOT BY CURRENCY EITHER, which was the second version of this and
    # the same mistake in a better disguise. Preferring the fund whose
    # currency matches the scheme's looks like narrowing on a fact; against
    # FMH's thirteen funds it picks "FMH Gold USD" for a plain First Mutual
    # member, because Gold happens to be the dollar one. A product fund is
    # not the society's fund, and the member is not on it.
    #
    # So: exactly one candidate, or nothing. Where the administrator publishes
    # several, `route` asks THEM which fund the member is on - see
    # `member_fund` - and that answer is a fact rather than a preference.
    return _the_only_fund(kin)


def _the_only_fund(candidates) -> "Funder | None":
    """The single reachable fund among these, or nothing.

    EXTRACTED SO THERE IS ONE COPY OF IT.

    `kin_funder` asks per scheme and `kin_funders_for` asks for a whole
    register at once, and both have to answer identically. Two
    implementations of this rule is how a claim reaches the right
    administrator and the wrong fund - adjudicated against another society's
    benefit and settled to their account, found on a remittance a month
    later. One function, called twice.
    """
    usable = [f for f in candidates
              if (gateway.ADAPTERS.get((f.switch_id or "").upper()) is not None
                  and gateway.ADAPTERS[(f.switch_id or "").upper()].switch_id
                  != "SIMULATOR")]
    return usable[0] if len(usable) == 1 else None


def kin_funders_for(db: Session, schemes) -> dict:
    """`kin_funder` for many schemes, in one query instead of one each.

    WHY THIS EXISTS AT ALL.

    `count_that_cannot_claim` feeds the sidebar badge, which is asked on every
    navigation and again on a ninety-second timer, and it called `kin_funder`
    inside a loop over every scheme with no fund of its own. Measured on the
    development register that was ten statements of the fifteen the whole
    sidebar sent; the live estate carries 38 schemes over 61 funds, so it is
    worse there, on every screen, all day.

    Each of those statements was fast. That is not the point: the hosted
    database is in us-east-2, so what is being paid for is the journey and not
    the query, and ten journeys cost the same whether they read one row or a
    thousand. What one journey costs there was not measured and is not
    guessed at here; nine fewer of them is the measured change.

    The whole active register is 61 rows - fetched once, grouped by the
    administrator's code, and the loop then asks a dictionary.

    Returns {scheme.id: Funder | None}, by the same rule, for every scheme
    handed in.
    """
    held = [sc for sc in schemes if sc is not None]
    if not held:
        return {}
    from . import fund_discovery

    # One journey for the register. `switch_funder_code` is what the lookup
    # matches on, never the name - see `kin_funder`.
    by_admin: dict[str, list] = {}
    for f in (db.query(Funder).filter(Funder.active.is_(True))
              .order_by(Funder.id).all()):
        by_admin.setdefault((f.switch_funder_code or "").upper(), []).append(f)

    answer: dict = {}
    for scheme in held:
        try:
            admin_code, _who = fund_discovery._administrator(scheme)
        except Exception:                                      # noqa: BLE001
            answer[scheme.id] = None
            continue
        if not admin_code:
            answer[scheme.id] = None
            continue
        # `Funder.medical_aid_id != scheme.id` in the single-scheme query: a
        # fund on this scheme's own row is not a sibling's.
        kin = [f for f in by_admin.get(admin_code.upper(), [])
               if f.medical_aid_id != scheme.id]
        answer[scheme.id] = _the_only_fund(kin)
    return answer


def readiness(db: Session, scheme, currency: str = "") -> Route:
    """Could a claim for this scheme reach anybody, asked with no patient.

    "NOBODY WAS EVER ASKED" IS A CONFIGURATION FAULT AND IT IS KNOWABLE THE
    MOMENT A SCHEME IS SET UP.

    Every reason `route_in` refuses, bar one, is a fact about this pharmacy's
    own setup rather than anything about the person at the counter: the scheme
    carries no NH263 fund code, the fund it points at is held in another
    currency, the switch has no adapter, or the funder is pointed at the
    simulator. None of those need a patient to discover, and all of them were
    discovered the same way - by a pharmacist being told at a counter, with
    the medicine already bagged, that the claim had stayed here.

    So this asks the question with a stand-in subject, and it asks `route_in`
    itself rather than re-deciding. A SECOND CHECKER WOULD DRIFT, and the
    routing screen already proves it: it tested the fund's currency against
    the scheme's by hand and therefore passed a funder pointed at the
    simulator, which refuses every claim at the counter.

    The one reason this cannot see is a patient with no medical aid, which is
    not a fault at all - it is a cash sale, and nobody should be asked.
    """
    stand_in = SimpleNamespace(
        medical_aid_id=scheme.id, medical_aid=scheme,
        medical_aid_number="", dependent_code="00", national_id="")
    return route_in(db, stand_in, currency or (scheme.currency_code or ""))


def count_that_cannot_claim(db: Session) -> int:
    """How many carried schemes a claim could not be sent for. For a badge.

    THE NUMBER HAS TO REACH SOMEBODY WHO NEVER OPENS THE ROUTING SCREEN. A
    fault visible only on a screen nobody has a reason to open is a fault that
    waits for a counter to find it, which is the whole complaint: every reason
    a claim stops here is a field in this pharmacy's own setup and all of them
    were true before anybody walked in.

    ONE QUERY, AND THE COUNTER'S OWN DECISION. The whole sidebar has a budget
    of three selects, because it refreshes on every navigation and on a timer
    (see `qa/nav-counts.py`). So every scheme and its active funds are loaded
    in one statement and `decide` is asked per scheme in memory - the same
    function `route_in` asks, so this cannot disagree with what the counter
    will do.

    Only schemes somebody actually carries a card for. A dormant scheme with
    nobody on it is a tidy-up, and a badge that counts those is a badge that
    always shows a number and therefore means nothing.
    """
    from sqlalchemy import and_, exists

    from ..models import MedicalAid, Patient

    rows = (db.query(MedicalAid, Funder)
            .outerjoin(Funder, and_(Funder.medical_aid_id == MedicalAid.id,
                                    Funder.active.is_(True)))
            .filter(MedicalAid.active.is_(True),
                    exists().where(and_(
                        Patient.medical_aid_id == MedicalAid.id,
                        Patient.medical_aid_number != "")))
            .all())

    funds: dict[int, list] = {}
    schemes: dict[int, MedicalAid] = {}
    for scheme, funder in rows:
        schemes[scheme.id] = scheme
        if funder is not None:
            funds.setdefault(scheme.id, []).append(funder)

    # A scheme with no fund of its own may still reach its administrator
    # through a sibling's, and since `route_in` now sends those, counting them
    # here would put a number on the sidebar that the counter disagrees with.
    #
    # Asked for all of them in ONE query. It used to be one query per such
    # scheme, inside the loop below, on a badge that refreshes on every
    # navigation - see `kin_funders_for`.
    orphans = [sc for sid, sc in schemes.items() if not funds.get(sid)]
    kin = kin_funders_for(db, orphans)

    total = 0
    for scheme_id, scheme in schemes.items():
        held = funds.get(scheme_id)
        if not held:
            if kin.get(scheme_id) is None:
                total += 1
        elif not decide(held, scheme.currency_code or "").usable:
            total += 1          # linked, and the counter would refuse it
    return total


# ---------------------------------------------------------------------------
# A dispensing the funder is already holding
# ---------------------------------------------------------------------------

#: Claim states in which the funder has this dispensing and may still pay it.
#:
#: `rejected` is deliberately absent. Being refused once is the ordinary reason
#: a claim is corrected and sent again, and a guard that read a refusal as a
#: payment would make a corrected claim unsendable - which is worse than the
#: fault it is guarding against. `deferred` is absent too: nobody was asked.
STILL_THEIRS = ("approved", "partial", "submitted")

#: How much of a medicine's name fits before the reason column's 200 runs out.
NAME_ENOUGH = 28


def _as_much_of(name: str) -> str:
    """The medicine's name, cut at a word and not through a bracket.

    A dispensary's own label is written for a dispenser and carries the brand
    in brackets - "AMOXYCILLIN 250MG 1000S (CAPS) CAPSULES" - so a straight cut
    at 28 ends "1000S (CAP", which reads like a fault in the name rather than
    a name that was shortened.
    """
    name = (name or "").strip()
    if len(name) <= NAME_ENOUGH:
        return name
    shorter = name[:NAME_ENOUGH].rsplit(" ", 1)[0].rstrip(" (,-")
    return shorter or name[:NAME_ENOUGH]


#: Claim states where the claim went to the funder and is not theirs now.
#:
#: A REVERSED CLAIM IS STILL ONE THEY HAVE SEEN. BonVie took CLM261000040 back
#: on request - "Successfully reversed" - and then refused the same medicine,
#: quantity and date again as a duplicate. So a reversal gives the money back
#: and does not give the dispensing back, which is why `reversed` is here and
#: why `already_paid_for` stops caring about a claim once it is reversed.
SEEN_AND_NOT_THEIRS = ("rejected", "reversed")


def _same_lines_today(db: Session, sale: Sale, patient: Patient, *,
                      statuses: tuple, lines: list | None = None,
                      reversed_too: bool = True,
                      same_sale: bool = False,
                      not_claim: int | None = None) -> dict:
    """This patient's medicines on another claim today, by medicine and count.

    Keyed on the product and the quantity together, because that is what a
    funder matches on: BonVie paid 020079 x32 at 10:12 and 020079 x30 at
    10:23 on the same day for the same member without a murmur, and refused
    the second 020079 x30 as a duplicate. The quantity is part of the identity
    of a dispensing, not a detail of it.

    Each value is the claim number, the medicine's name and when it went.
    """
    from ..models import Claim
    from . import claims_engine

    asked = claims_engine.claimable_lines(sale) if lines is None else lines
    mine = {(item.product_id, int(item.quantity or 0)) for item in asked}
    if not mine:
        return {}

    # THE SAME CALENDAR DAY, AS A RANGE AND NOT A DATE FUNCTION. `date(x)` and
    # `x::date` are not the same SQL, and this query runs on SQLite here and
    # on Postgres live.
    when = sale.created_at or datetime.utcnow()
    opened = datetime(when.year, when.month, when.day)
    query = (db.query(Claim)
             .join(Sale, Sale.id == Claim.sale_id)
             .filter(Claim.patient_id == patient.id,
                     Claim.status.in_(statuses),
                     Sale.created_at >= opened,
                     Sale.created_at < opened + timedelta(days=1)))
    if not same_sale:
        query = query.filter(Claim.sale_id != sale.id)
    if not_claim is not None:
        query = query.filter(Claim.id != not_claim)
    if not reversed_too:
        query = query.filter(Claim.reversed_at.is_(None))

    # WHAT THE OTHER CLAIM ASKED FOR, not what its sale held: a line the
    # patient paid for themselves was never put to the funder, so it cannot be
    # the thing the funder has twice.
    found: dict[tuple, tuple] = {}
    for other in query.order_by(Claim.id).all():
        if other.sale is None:
            continue
        for item in claims_engine.claimable_lines(other.sale):
            key = (item.product_id, int(item.quantity or 0))
            if key in mine and key not in found:
                found[key] = (other.claim_number or "an earlier claim",
                              (item.description or "this medicine").strip(),
                              other.submitted_at or other.created_at)
    return found


def seen_before(db: Session, sale: Sale, patient: Patient, *,
                lines: list | None = None, not_claim: int | None = None,
                known_route: "Route | None" = None) -> str:
    """Where this funder has already seen one of these lines and let it go.

    SAID, AND NOT ACTED ON. This is the other half of `already_paid_for`: a
    line on a claim the funder REFUSED or took back is one the claim may still
    be sent with, because correcting a refused claim and sending it again is
    the ordinary way a pharmacy gets paid. So nothing is held here. It is
    written on the claim's own panel instead, because of what BonVie did on 25
    October 2026:

      11:46  CLM261000043, three medicines          refused, duplicate
      12:58  CLM261000044, the same three           refused, duplicate
      14:06  CLM261000044 again, the repeat left off  refused, duplicate
      14:11  CLM261000045, a claim number new to them refused, duplicate
      14:19  CLM261000040 reversed at our request     "Successfully reversed"
      14:20  CLM261000046, all three again            refused, duplicate

    Their memory is of the dispensing - member, medicine, quantity, service
    date - and it survives a refusal, a new claim number and a reversal. A
    pharmacist resending one of these is owed the sentence that says so
    before they spend the afternoon on it.

    Whether every funder behaves this way is not known: this pharmacy is
    connected to NH263's rehearsal service. So it is a note and not a rule.
    """
    if not patient or not sale:
        return ""
    # Handed down rather than worked out again - see `known_route` in `send`.
    chosen = known_route if known_route is not None else route(db, patient, sale)
    if not chosen.usable:
        return ""

    seen = _same_lines_today(db, sale, patient, statuses=SEEN_AND_NOT_THEIRS,
                             lines=lines, same_sale=True, not_claim=not_claim)
    if not seen:
        return ""

    number, description, when = next(iter(seen.values()))
    # THE NAME THE PANEL ITSELF SHOWS, which is the scheme row's and not the
    # fund's. This pharmacy's row reads "Bonvie Zwl Manual" where the funder
    # answers as "BonVie Medical Aid Scheme", and a note naming one under a
    # header naming the other reads as two different funders. The panel heads
    # itself with `claim.scheme_name`, so this follows it; which of the two
    # names is the better one to show is a question about that row, not about
    # this sentence.
    scheme = ((patient.medical_aid.name if patient.medical_aid else "")
              or getattr(chosen.funder, "name", "") or "The funder")
    clock = f" at {when:%H:%M}" if when else ""
    also = ("" if len(seen) == 1 else
            " One other medicine on it has been sent today too."
            if len(seen) == 2 else
            f" {len(seen) - 1} other medicines on it have been sent today too.")
    return (f"{scheme} has already been sent {_as_much_of(description)} for "
            f"this patient today, on {number}{clock}, and is not holding that "
            f"claim now. A funder may read the same medicine, quantity and day "
            f"as a duplicate however it answered the first time.{also}")


def already_paid_for(db: Session, sale: Sale, patient: Patient, *,
                     lines: list | None = None,
                     being: int | None = None,
                     known_route: "Route | None" = None) -> str:
    """Where this dispensing repeats one the funder is already holding.

    ONE REPEATED MEDICINE TAKES THE WHOLE CLAIM DOWN WITH IT.

    CLM261000044 asked BonVie for three medicines worth ZWG 10,008.02 on 25
    October 2026 and came back "Claim has been rejected, suspected for
    duplicate request", twice over, with every penny handed to the patient.
    Nothing in it duplicated anything else in it: three distinct NAPPI codes,
    020079, 021001 and 020296. What it repeated was AMOXYCILLIN 250MG x30
    dispensed that same day, which BonVie had already APPROVED under
    CLM261000040 twenty-three minutes earlier. They match on the dispensing -
    member, medicine, quantity, service date - and not on our claim number,
    which was new both times and did not save it.

    So MIRENA at ZWG 9,966.56 was lost with it, having duplicated nothing. That
    is what this is for: the claim is held before it leaves, the repeated
    medicine is named along with the claim already carrying it, and the
    pharmacist can leave that one line off and send the rest.

    `lines` is what is actually being asked for, where that is narrower than
    the dispensing - which is how a pharmacist gets past this. Leaving the
    repeated line off, on the capture screen or by marking it the patient's
    own, makes the rest of the claim sendable, and it has to, or the advice in
    the sentence below would be advice into a dead end.

    `being` is the id of the claim being sent, where there is one. It is used
    for nothing but the WORDING, and the wording was the complaint.

    WHY THE ADVICE HAD TO STOP BEING THE ONLY ADVICE

    Measured on the live estate: of 89 rejected claims, 11 are held by this
    guard, and in all 11 the claim holding them is a LATER one on the same
    medicine that the funder went on to pay - 8 `partial`, 3 `approved`. Not
    one was held by a claim that had itself failed.

    That is the pharmacist's own retry succeeding. CLM261100078 was refused by
    FBC at 11:54 for not naming the prescriber; CLM261100079 went at 11:56 and
    FBC paid 20.80 of 22.00 on it. The money arrived. But the old claim still
    offers Send again, and pressing it produced "leave it off and send the
    rest" - on a one-line claim, where there is no rest. So the counter reads
    a refusal with advice that cannot be followed, concludes the software is
    refusing them a retry, and goes looking for a way round: reversing the
    rejected claim, which the funder then refuses because their memory is of
    the dispensing and survives a reversal. An afternoon, over a claim that
    was paid two minutes after it failed.

    The refusal itself stays. Sending CLM261100078 again would ask FBC to pay
    a second time for eye drops they have already paid for, and that is a
    double claim however it arose. What changes is that the sentence now says
    which of the two situations this is: a repeat on a claim with other lines
    that can still go, or a claim that has already been superseded and paid,
    where the honest instruction is to stop.

    Returns the sentence, or "" where nothing is repeated - and "" as well
    where this claim is not going to a switch, because a dispensary
    adjudicating its own claims has not asked anybody twice.
    """
    if not patient or not sale:
        return ""
    # Handed down rather than worked out again - see `known_route` in `send`.
    chosen = known_route if known_route is not None else route(db, patient, sale)
    if not chosen.usable:
        return ""

    held = _same_lines_today(db, sale, patient, statuses=STILL_THEIRS,
                             lines=lines, reversed_too=False)
    if not held:
        return ""

    number, description, _when = next(iter(held.values()))
    # THE NAME THE PANEL ITSELF SHOWS, which is the scheme row's and not the
    # fund's. This pharmacy's row reads "Bonvie Zwl Manual" where the funder
    # answers as "BonVie Medical Aid Scheme", and a note naming one under a
    # header naming the other reads as two different funders. The panel heads
    # itself with `claim.scheme_name`, so this follows it; which of the two
    # names is the better one to show is a question about that row, not about
    # this sentence.
    scheme = ((patient.medical_aid.name if patient.medical_aid else "")
              or getattr(chosen.funder, "name", "") or "The funder")
    # ---- has this claim already been superseded and paid? ------------------
    #
    # Only asked on the refusal path, which is rare, and only where there is a
    # claim to compare against - the pre-send checks in `claims_engine` are
    # looking at a claim that does not exist yet.
    # Imported here, as `_same_lines_today` does it and for the same reason:
    # `claims_engine` imports this module back.
    from ..models import Claim as _Claim
    from . import claims_engine

    asked = (claims_engine.claimable_lines(sale) if lines is None else lines)
    wanted = {(item.product_id, int(item.quantity or 0)) for item in asked}
    # EVERY line being asked for is on the other claim, so there is no
    # remainder to send and "leave it off" has nothing to leave.
    nothing_left = bool(wanted) and len(held) >= len(wanted)
    holder = (db.query(_Claim).filter(_Claim.claim_number == number).first()
              if number and being is not None else None)
    paid = float(getattr(holder, "amount_approved", 0.0) or 0.0)
    superseded = (holder is not None and holder.id > being and paid > 0
                  and nothing_left)
    if superseded:
        where = (f"{holder.currency_code} {paid:,.2f}"
                 if holder.currency_code else f"{paid:,.2f}")
        return (f"This was already sent again as {number}, and {scheme} paid "
                f"{where} on it. Nothing more is owed on this one and sending "
                f"it again would ask them to pay twice. The claim to work "
                f"from is {number}.")
    if nothing_left:
        # HELD, AND THE ADVICE BELOW WOULD BE A DEAD END. Every line is on the
        # other claim, so there is no remainder - but that claim has not been
        # paid, so this is not a supersession either. Say what is true and
        # name the one act that is open.
        return (f"{scheme} already has every medicine on this dispensing for "
                f"this patient today, on {number}, so there is nothing left "
                f"to send separately. Work from {number} instead, or take "
                f"this one back.")
    # The count goes LAST, because the reason column keeps the first 200
    # characters and the medicine and the claim number are what is acted on.
    also = ("" if len(held) == 1 else
            " One more medicine on this dispensing is on it too."
            if len(held) == 2 else
            f" {len(held) - 1} more medicines on this dispensing are on it too.")
    return (f"{scheme} already has {_as_much_of(description)} for this "
            f"patient today, on {number}. A funder refuses the whole claim "
            f"over one repeat, so leave it off and send the rest.{also}")


# ---------------------------------------------------------------------------
# What the gateway is given
# ---------------------------------------------------------------------------

def _unrouted(db: Session, patient: Patient) -> str:
    """Why a scheme claimed nothing, and the one thing that would change it.

    This said "X is not registered with a claims switch in this system, so the
    claim was adjudicated here" and stopped, which is true and useless: it names
    no file, no screen and no field, and the person reading it is a pharmacist
    at a counter. The switch is registered. What is missing is the code that
    says which of NH263's sixty-one funds this scheme is, and that is one field
    on the scheme.

    So the sentence names the codes the scheme is most likely to be. It does not
    pick one - see `nexus_funders.suggest` for why a name may not make that
    decision by itself - and where nothing in their register resembles the
    scheme it says that plainly rather than offering a guess.
    """
    from ..models import MedicalAid

    scheme = patient.medical_aid if patient.medical_aid else None
    name = scheme.name if scheme else "This scheme"
    likely = nexus_funders.suggest(name, scheme.currency_code if scheme else "")
    if not likely:
        # NO FUND NAME MATCHES, AND THE FUNDER CAN STILL BE ASKED.
        #
        # This branch used to end "so the code has to come from them", which
        # read as an email to NH263 and a wait. It is no longer true. Their
        # register's plain First Mutual fund is ZWG, so a USD scheme against
        # it resembles nothing and landed here - while First Mutual Health
        # themselves will say which fund the member is on, in one press, as
        # soon as the administrator is known. And the administrator is what a
        # scheme's name does identify. See `fund_discovery`.
        from . import fund_discovery
        try:
            admin_code, administrator = fund_discovery._administrator(scheme) \
                if scheme else ("", "")
        except Exception:                                      # noqa: BLE001
            admin_code = administrator = ""

        # AND FIRST, WHETHER ANOTHER ROW ALREADY REACHES THAT ADMINISTRATOR.
        #
        # This is the sentence that cost CareXpress an afternoon. A scheme in
        # a currency the register has no fund for - a plain USD First Mutual,
        # where their only First Mutual fund is ZWG - resembles nothing, so it
        # landed here and was told to ask the funder. The funder then answered
        # correctly, with a ZWG fund, and `point_a_scheme_at_a_fund` refused it
        # because the currencies disagree. Ask, answer, refuse, repeat.
        #
        # Meanwhile the row that does reach them was sitting there empty. So
        # look for it by the administrator's own code rather than by the name,
        # which is the thing that failed to match in the first place.
        if admin_code and scheme is not None:
            kin = (db.query(MedicalAid, Funder)
                     .join(Funder, Funder.medical_aid_id == MedicalAid.id)
                     .filter(func.upper(Funder.switch_funder_code)
                             == admin_code.upper(),
                             MedicalAid.id != scheme.id)
                     .first())
            if kin is not None:
                # REACHED ONLY WHERE THAT FUND CANNOT CARRY A CLAIM EITHER -
                # no adapter, or the simulator. `route_in` sends it otherwise
                # and says nothing, so the sentence that used to stand here,
                # telling a dispenser to move the patient at the counter, is
                # gone. See `kin_funder`.
                other, their_funder = kin
                return (f"{name} has no NH263 fund code. {other.name} reaches "
                        f"{administrator} as {their_funder.name}, but that "
                        f"fund cannot carry a claim either, so this was "
                        f"worked out here.")
        if administrator:
            return (f"{name} has no NH263 fund code, so this was worked out "
                    f"here. Ask {administrator} which fund this member is on: "
                    f"Claims routing, then Ask the funder.")
        return (f"{name} has no NH263 fund code, so this was worked out here. "
                f"Nothing in NH263's register resembles the name, so the code "
                f"has to come from them.")

    # THE SAME FUND UNDER TWO SCHEME NAMES, WHICH IS THE COMMON CASE HERE.
    #
    # A pharmacy that imported its patient list and was later set up for NH263
    # has both: "Cimas Usd Manual" carrying the patients and "Cimas Usd
    # Biometric" carrying the code. One fund row points at one scheme, so the
    # coded one routes and the populated one does not - and telling the
    # pharmacist to type the code onto the second scheme would not work either,
    # because a code held by two schemes identifies neither.
    #
    # The fix is to move the patients, so that is what this says, by name.
    for item in likely:
        twin = (db.query(Funder)
                .filter(Funder.switch_fund_code == item["fund_code"],
                        Funder.medical_aid_id.isnot(None))
                .first())
        if twin is None:
            continue
        other = db.get(MedicalAid, twin.medical_aid_id)
        if other is None or (scheme is not None and other.id == scheme.id):
            continue
        return (f"{name} has no NH263 fund code, so this was worked out here. "
                f"{other.name} is the same fund and does claim, as "
                f"{item['name']}. Move this patient onto it and claims go.")

    # WHICH OF THEM IS A QUESTION FOR THE FUNDER, NOT FOR THE COUNTER. The
    # candidates are named because somebody checking a card can recognise one,
    # but the sentence leads with the press that settles it rather than with a
    # list to choose from under a patient's gaze.
    offered = "; ".join(f"{item['name']} ({item['submission_code']})"
                        for item in likely[:2])
    return (f"{name} has no NH263 fund code, so this was worked out here. "
            f"Claims routing, then Ask the funder. Likely {offered}.")


def provider(db: Session, sale: Sale) -> dict:
    """Which pharmacy is claiming, in the shape the gateway asks for.

    The branch's own AHFoZ number where it has one, and the business's
    otherwise: AHFoZ issue per premises and a group may hold several, while a
    single-shop pharmacy has one and records it in the company profile, where
    its registration and VAT numbers already are.

    AND FAILING BOTH, THE NUMBER ALREADY ON THE PRINTED CLAIM FORM.
    `claimform.pharmacy_no` is where a pharmacy puts its AHFoZ number to have
    it printed on the claim forms it hands patients, and it has been filled in
    on this installation since 2 October 2026 - the same number NH263 confirmed
    as launched on 18 October. A pharmacy that has told this software its
    provider number once should not be asked for it again under a second name,
    and the alternative here is refusing to claim for want of a thing we hold.

    The order matters and is not arbitrary: the specific beats the general.
    A branch's own number beats the company's, and anything entered for the
    switch beats one entered for stationery, because a group with several
    premises could have the form configured for whichever shop prints them.
    """
    return provider_at(db, pharmacy_id=sale.pharmacy_id,
                       branch_id=sale.branch_id)


def provider_at(db: Session, *, pharmacy_id=None, branch_id=None) -> dict:
    """The same answer for a till that has no sale yet.

    A fingerprint is matched against the funder BEFORE anything is dispensed,
    so the call that asks has a counter and a patient and no sale at all. The
    number it must quote is the same number the claim will quote, and two
    readings of "which pharmacy is this" would differ on exactly the group
    that has more than one.
    """
    from ..models import Setting

    pharmacy = db.get(Pharmacy, pharmacy_id) if pharmacy_id else None
    branch = db.get(Branch, branch_id) if branch_id else None

    number = (branch.ahfoz_number or "").strip() if branch else ""

    # SAID WHICH PHARMACY, BECAUSE THIS ONE DECIDES WHOSE CLAIM IT IS.
    #
    # The two settings were read with no filter but the key. Inside a request
    # the tenant filter is on and the right row comes back, so nothing in the
    # product was wrong - but `Setting` holds one row per pharmacy under the
    # same key, and anything running with the filter off takes whichever row
    # the database hands over first. On 24 October 2026 that was pharmacy 1's
    # 124578 instead of CareXpress's 270822, and every lookup came back
    # "NH263 have not enabled this pharmacy for that fund yet" - twelve funds
    # and 3,385 patients apparently unlaunched, none of them actually so.
    #
    # The number on this payload is the provider NH263 adjudicate and settle
    # against. A background job quoting the wrong one would file a real claim
    # under another pharmacy's provider number, so it is asked for by
    # pharmacy, and the scoped read stays as the fallback for a caller that
    # did not say which.
    # THE REQUEST'S OWN COPY, BUT ONLY WHERE IT IS THIS SHOP BEING ASKED
    # ABOUT. The cache in `settings_router` holds the settings of the pharmacy
    # IN FORCE. This function is deliberately able to ask about a different
    # one - a background job must quote the right provider number and not
    # whichever shop happens to be scoped - so the cache is used only when the
    # two are the same, and the scoped read stays for when they are not.
    from ..routers.settings_router import _settings_now

    held = (_settings_now(db)
            if (not pharmacy_id or pharmacy_id == tenancy.current_pharmacy_id())
            else None)
    for key in ("company.ahfoz_number", "claimform.pharmacy_no"):
        if number:
            break
        if held is not None:
            number = (held.get(key) or "").strip()
            continue
        rows = db.query(Setting).filter(Setting.key == key)
        if pharmacy_id:
            rows = rows.filter(Setting.pharmacy_id == pharmacy_id)
        row = rows.first()
        number = (row.value or "").strip() if row else ""

    # A PHARMACY'S GROUP PRACTICE NUMBER IS ALWAYS EMPTY, so this is a
    # constant rather than a lookup. The funder confirmed the number goes to
    # multi-practitioner clinical practices only; a pharmacy has an AHFoZ
    # number and nothing else. The key stays on the payload, sent as null,
    # because their own sample sends null and their normalised copy of a claim
    # carries the field either way. If this ever serves a practice that does
    # have one, it belongs on the company and never on a branch - the group's
    # number is the business's, which is the whole point of it.
    return {
        "ahfoz_number": number,
        "group_practice_number": "",
        "practice_type": "Pharmacy",
        "facility_name": ((branch.name if branch else "")
                          or (pharmacy.name if pharmacy else "")),
    }


def prescriber(db: Session, claimable: list) -> dict:
    """Who wrote the script, which a funder adjudicates the claim against.

    A pharmacy claim has two providers on it: the dispensary that supplied the
    medicine and the practitioner who prescribed it. `Doctor.ahfoz_number`
    already says why, in a comment written long before the switch existed - "a
    claim for a script written by a prescriber the funder cannot identify is
    rejected". Until now nothing carried it onto the claim.

    The first line with a prescription behind it decides. One dispensing can
    hold items from more than one script in principle, but a claim carries one
    referring provider, and the practical case is a single script dispensed in
    one go. Where the lines disagree the first is sent rather than none: a
    funder can be told which prescriber, and cannot be told nobody.

    Returns {} where no line came from a script, where the script never
    recorded a prescriber - their field is nullable because a draft often does
    not know yet - or where the prescriber has no AHFoZ number on file. In each
    of those cases nothing is sent, because the alternative is putting the
    pharmacy's own number in the prescriber's place, which is a false statement
    about who wrote the script.
    """
    from ..models import Doctor, Prescription

    for item in claimable:
        script = getattr(item, "prescription_item", None)
        script_id = getattr(script, "prescription_id", None)
        if not script_id:
            continue
        head = db.get(Prescription, script_id)
        if head is None or not head.doctor_id:
            continue
        doctor = db.get(Doctor, head.doctor_id)
        if doctor is None:
            continue
        number = (doctor.ahfoz_number or "").strip()
        if not number:
            continue
        return {
            "ahfoz_number": number,
            # Their own register's number, kept beside it because the two come
            # from two registers and are not interchangeable.
            "practice_number": (doctor.practice_number or "").strip(),
            "name": (doctor.name or "").strip(),
        }
    return {}


#: What goes on a claim as the reason no fingerprint was taken, where the
#: pharmacy has not written its own. Their field is forty characters and this
#: is forty characters.
#:
#: A claim with no biometric data and no reason for having none is refused by
#: NH263 outright - NX1233, "no biometric data, no authorisation, and no
#: matching biometric verification on record" - and until 18 October 2026 this
#: software sent neither, so every claim it filed would have been refused on
#: that ground alone. `nexus_claim._biometric` has carried their
#: retrospective-billing bypass all along and nothing ever filled it in.
#:
#: The sentence has to be true, because NX1222 is their answer to it - "allowed
#: without biometrics, but may be checked by the funder" - and a funder that
#: checks is reading this. There is no fingerprint reader in this product yet,
#: so that is what it says. A pharmacy with a different true reason, or with a
#: reader, puts its own in `claims.biometric_bypass_reason`.
NO_FINGERPRINT = "No fingerprint reader at this dispensary"

#: Where a pharmacy writes its own, if the default above is not its reason.
BYPASS_SETTING = "claims.biometric_bypass_reason"


def bypass_reason(db: Session, sale: Sale, funder=None) -> str:
    """Why this claim carries no fingerprint, in words a funder may read.

    EMPTY IS AN ANSWER AND IT IS THEIR THIRD MODE. `nexus_claim._biometric`
    sends no biometric object at all when this is blank, which is their 6.3
    BioLink: the claim is linked to a verification their platform already has,
    or allowed outright for a beneficiary who cannot give a print.

    This used to be incapable of returning blank, so every print-less claim
    went out as a bypass - including the ones that should have linked, and
    including, after a reader arrived, claims whose stated reason was "no
    fingerprint reader at this dispensary" while a reader sat on the counter.
    A reason on a claim is read by the funder, so a reason that is not true is
    worse than the claim having no print.

    All three of their link cases are checked: a verification this pharmacy
    took inside the window, a child under their age bar, and a beneficiary
    they register as having no readable prints - the last read off the patient,
    where `member_standing` wrote their answer when the patient was chosen.
    """
    from ..models import Setting
    from . import biometric_mode

    patient = getattr(sale, "patient", None)
    funder_id = str(getattr(funder, "funder_id", "") or "")
    member, suffix = _on_the_wire(patient)       # see `_on_the_wire`
    suffix = suffix or "00"

    # THE FUNDER'S OWN WINDOW, not a flat 24 hours: their 6.3.3 links inside
    # the 12, 24 or 36 hours that funder has approved, and a funder recorded
    # as having approved nothing does not link at all. `biometric_mode.decide`
    # reads the same column, so the sentence at the counter and the object on
    # the claim cannot disagree about why no print was sent.
    hours = getattr(funder, "linking_hours", None)
    hours = 0 if hours is None else int(hours)
    if funder_id and member and hours > 0 and biometric_mode.last_verification(
            db, member_number=member, suffix=suffix, funder_id=funder_id,
            within_hours=hours):
        return ""

    if biometric_mode.under_their_age_bar(patient):
        return ""

    if str(getattr(patient, "biometric_enrolment", "") or "") == "NO_READABLE_PRINTS":
        return ""

    row = (db.query(Setting)
           .filter(Setting.key == BYPASS_SETTING).first())
    written = (row.value or "").strip() if row else ""
    return (written or NO_FINGERPRINT)[:40]


#: What a funder may be asked for about its own member, and only ever to fill
#: a gap in this pharmacy's record. Never to overrule it: the name a pharmacist
#: has on the patient in front of them is the name they will argue a claim on.
#:
#: NOT `id_type`. Their member lookup answers it in the lookup's own
#: vocabulary - NATIONAL_ID, from the list in their section 2.2 - and their
#: claim endpoint will not take that word, or "N" either: the claim comes back
#: "Malformed JSON request" with it and is read without it. Isolated one field
#: at a time on 18 October 2026: idType was the only one of the six that broke
#: the claim, and dropping it alone was enough. The same two-vocabularies
#: problem as the biometric type codes, which `nexus_claim._biometric` already
#: has a note about.
FROM_THE_FUNDER = ("date_of_birth", "gender", "id_number", "initials", "title")

#: Refusals from an enquiry that are the funder's verdict on the membership
#: rather than a failure to reach them. These stop the claim, in their words.
THEIR_VERDICT = ("MEMBER_NOT_COVERED", "MEMBER_SUSPENDED")


def beneficiary(db: Session, patient: Patient, funder: Funder,
                provider_details: dict) -> dict:
    """The patient as the funder has them, where this pharmacy's record is short.

    NOT ONE OF 3,917 INSURED PATIENTS AT THIS PHARMACY HAS A DATE OF BIRTH.

    NH263 match a beneficiary on it and will not take a claim without one, so
    on 18 October 2026 every real claim this software could file was going to
    be refused for a field that is blank on every patient in the shop - a
    hundred per cent of them, because the patient list was imported from a
    system that did not carry it. Asking a pharmacist to key in 3,917 dates is
    not a plan.

    The funder already knows. Their member lookup returns the beneficiary's
    date of birth, gender and identity number, it is live today, and it is
    better evidence than anything that could be typed here: it is the record
    the claim will be adjudicated against. So where this pharmacy's record is
    short, the funder is asked.

    GAPS ONLY. A value the pharmacy holds is never replaced by the funder's -
    not the name, not the membership number. This fills blanks.

    Nothing is written back. The patient belongs to the pharmacy and a lookup
    is not consent to rewrite their record; the answer is used for this claim
    and forgotten. A pharmacy that wants it kept has a patient screen to keep
    it on.

    Returns {} where there is nothing missing, where no adapter is registered,
    or where the lookup could not be made - and in that last case the claim
    goes on to be refused in `nexus_claim` by name, which is the right place
    for it, rather than being refused here for a lookup that failed.
    """
    if patient.date_of_birth:
        return {}
    adapter = gateway.ADAPTERS.get((funder.switch_id or "").upper())
    if adapter is None or adapter.switch_id == "SIMULATOR":
        return {}

    _number, _suffix = _on_the_wire(patient)
    enquiry = {
        "member": {
            # See `_on_the_wire`: a dependant code glued to the end of the
            # membership number is taken off here, or this asks about nobody.
            "policy_number": _number,
            "dependent_code": _suffix,
            "national_id": (patient.id_number or "").strip(),
        },
        "provider": provider_details,
        # WHO THIS PHARMACY BELIEVES THAT BENEFICIARY TO BE.
        #
        # Without it the gateway compares no names, so a refusal about
        # somebody else arrives here as a plain verdict and is re-raised as
        # the claim's own sentence: the counter is told THIS patient's cover
        # is not in force. `member_standing` has always sent this and says
        # "this membership number is not this patient's" from the same reply -
        # so the mark beside the patient and the claim under them disagreed,
        # which is how Jairos Hlatywayo was told his membership was suspended
        # on 25 October 2026 by a funder who had answered about CHERRIES
        # VOLLEYBALL KIWI.
        "expect": {"first_name": getattr(patient, "first_name", "") or "",
                   "last_name": getattr(patient, "last_name", "") or ""},
    }
    try:
        answer = adapter.eligibility(enquiry, funder)
    except gateway.GatewayError as exc:
        # A VERDICT ON THE MEMBER IS NOT A FAILED LOOKUP, AND IT IS THE BETTER
        # SENTENCE.
        #
        # The first real membership tried came back "The funder knows this
        # membership but has no beneficiary 00 on it. There are 3 on the
        # policy, so check the dependant code on the card." Every patient
        # imported into this installation carries dependant code 00 by
        # default, so that will be most of them - and swallowing it meant the
        # claim was refused two steps later for a missing date of birth, which
        # is true and is not the problem. The funder's own words name the card
        # and the field. They are passed through.
        if exc.code in THEIR_VERDICT:
            raise
        log.info("No beneficiary detail for patient %s: %s", patient.id, exc.code)
        return {}
    except Exception:                                          # noqa: BLE001
        log.exception("Beneficiary lookup for patient %s failed", patient.id)
        return {}

    person = ((answer.get("member_standing") or {}).get("member") or {})
    return {key: person.get(key) for key in FROM_THE_FUNDER if person.get(key)}


def _split_evenly(amount: float, shares: list[float]) -> list[float]:
    """Divide what the funder is asked for between a line's ingredients.

    THE SUM IS THE POINT. Billing a combination as its two ingredients must
    ask the funder for exactly what billing the combination would have - to
    the cent, every time. Anything else is a way to change a claim total by
    typing, which is overclaiming however accidental, and it would be
    invisible: the screen would show the parent's price and the wire would
    carry something else.

    So the figures a dispenser types are treated as PROPORTIONS and scaled
    onto the parent's amount, rather than being sent as they stand. Typing
    nothing sensible - all nought, or a negative - splits evenly rather than
    refusing, because a refusal here lands at the moment of claiming and the
    even split is both defensible and visible on the result.

    The rounding remainder goes on the LARGEST share, where it is
    proportionally smallest; spreading a cent across small lines is how a
    0.01 appears on a line the pharmacist did not price.
    """
    n = len(shares)
    if not n:
        return []
    clean = [max(float(x or 0.0), 0.0) for x in shares]
    whole = sum(clean)
    if whole <= 0.005:
        clean = [1.0] * n
        whole = float(n)
    out = [round(amount * part / whole, 2) for part in clean]
    drift = round(amount - sum(out), 2)
    if abs(drift) >= 0.005:
        biggest = max(range(n), key=lambda i: out[i])
        out[biggest] = round(out[biggest] + drift, 2)
    return out


def components_for(db: Session, claimable: list) -> dict:
    """The ingredients each script line is billed as, where it is billed as any.

    Asked for the whole basket in one query rather than a line at a time, for
    the reason `scheme_codes.for_products` is: this runs while somebody is
    waiting at a counter.
    """
    from ..models import ClaimComponent

    ids = [getattr(item, "prescription_item_id", None) for item in claimable]
    ids = [int(x) for x in ids if x]
    if not ids:
        return {}
    rows = (db.query(ClaimComponent)
            .filter(ClaimComponent.prescription_item_id.in_(ids))
            .order_by(ClaimComponent.position, ClaimComponent.id).all())
    out: dict = {}
    for row in rows:
        out.setdefault(row.prescription_item_id, []).append(row)
    return out


def lines(db: Session, sale: Sale, patient: Patient, claimable: list) -> list:
    """The claim lines, each with what this funder calls the medicine.

    The NAPPI code is resolved per scheme, because it is per scheme: the same
    box has a different code at each funder and `scheme_codes` already holds
    the pharmacy's answer to that. A line with no code at all still goes, and
    the gateway's own validation is what refuses it - this is not the place to
    decide a claim is unsendable, because the message for that belongs on the
    screen where somebody can fix it.
    """
    from . import claims_engine

    # A LINE MAY BE BILLED AS ITS INGREDIENTS INSTEAD OF ITSELF.
    #
    # A combination product the funder has no code for, sent as the two
    # medicines it is made of, which the funder DOES have codes for. The
    # patient is handed one box and one box leaves the shelf; only the claim
    # is in two parts. See `models.ClaimComponent`.
    parts = components_for(db, claimable)

    # The codes wanted are the ones that will actually be SENT: the parent's
    # where a line goes as itself, the ingredients' where it does not. Asking
    # for the parent's code on a line that is billed as its ingredients is a
    # lookup whose answer is thrown away - and the reason the line is being
    # split is usually that the parent has no code at this funder at all.
    wanted: list[int] = []
    for item in claimable:
        mine = parts.get(getattr(item, "prescription_item_id", None) or 0)
        if mine:
            wanted.extend(c.product_id for c in mine if c.product_id)
        elif item.product_id:
            wanted.append(item.product_id)
    codes = scheme_codes.for_products(db, patient.medical_aid_id, wanted)

    out = []
    number = 0
    for item in claimable:
        script = getattr(item, "prescription_item", None)
        amount = claims_engine.asked_for(item)
        quantity = float(item.quantity or 0) or 1.0

        mine = parts.get(getattr(item, "prescription_item_id", None) or 0)
        if mine:
            # THE SCRIPT LINE'S OWN FACTS GO ON EVERY INGREDIENT. The
            # diagnosis, the days of supply and the directions belong to what
            # was prescribed, and the funder adjudicates each line against
            # them; sending them on one ingredient and not the other is two
            # lines the funder reads as different treatments.
            shares = _split_evenly(amount, [c.amount for c in mine])
            for part, money in zip(mine, shares):
                number += 1
                each = float(part.quantity or 0) or quantity
                out.append({
                    "line_number": number,
                    "service_date": (sale.created_at.date() if sale.created_at
                                     else datetime.utcnow().date()),
                    "tariff_code": "",
                    "nappi_code": (codes.get(part.product_id) or {}).get("code", ""),
                    "description": (part.product.name if part.product else ""),
                    "quantity": each,
                    "unit_price": round(money / each, 4) if each else money,
                    "total_price": money,
                    "supply_days": int(getattr(script, "supply_days", 0) or 0),
                    "icd10_code": (getattr(script, "icd10_code", "") or "").strip(),
                    "directions": (getattr(script, "dosage_instructions", "")
                                   or "").strip(),
                    # WHAT WAS ACTUALLY HANDED OVER. Never sent - see
                    # `nexus_claim._consumable`, which builds the wire record
                    # from named keys - but the capture result is built from
                    # this same payload and is the last place the dispensed
                    # basket exists once the console has cleared. Without it a
                    # basket copied off the claim result comes back as the
                    # ingredients, and the next dispenser hands over two
                    # medicines instead of the one on the script.
                    "billed_for": item.description or "",
                    "billed_for_product_id": item.product_id,
                })
            continue

        number += 1
        out.append({
            "line_number": number,
            "service_date": (sale.created_at.date() if sale.created_at
                             else datetime.utcnow().date()),
            # A dispensed medicine has no tariff code and is not in the tariff
            # book; a NAPPI is what it is adjudicated on. The gateway reads an
            # empty tariff with a NAPPI beside it as a dispensing line.
            "tariff_code": "",
            "nappi_code": (codes.get(item.product_id) or {}).get("code", ""),
            "description": item.description or "",
            "quantity": quantity,
            "unit_price": round(amount / quantity, 4) if quantity else amount,
            "total_price": amount,
            "supply_days": int(getattr(script, "supply_days", 0) or 0),
            "icd10_code": (getattr(script, "icd10_code", "") or "").strip(),
            # THE DIRECTIONS, WHICH NO FUNDER IS SENT AND THE RESULT SCREEN
            # NEEDS. `nexus_claim._consumable` builds their records from named
            # keys, so nothing here reaches the wire - but the capture result
            # is built from this same payload, and it is the last place a
            # dispensed basket exists once the console has cleared. Without
            # this, a basket copied off the claim result pasted back with six
            # medicines and no directions on any of them.
            "directions": (getattr(script, "dosage_instructions", "")
                           or "").strip(),
        })
    return out


def payload(db: Session, sale: Sale, patient: Patient, claim, funder: Funder,
            *, claimable: list, document: bool = True, biometric=None) -> dict:
    """One gateway claim, built from the rows the dispensing actually wrote."""
    from . import biometric_mode, claims_engine

    rows = lines(db, sale, patient, claimable)

    # INTO THE FUND'S MONEY, BECAUSE THAT IS WHAT THEY WILL READ IT AS.
    #
    # `lines` prices from the sale, and the sale is held in the base currency.
    # NH263's claim request carries no currency field, so a fund registered in
    # ZiG reads every figure on the claim as ZiG - there is no way to send a
    # dollar amount to it and no way to say that is what you meant. The
    # funder's own currency therefore converts the whole claim or none of it.
    #
    # Measured on the first claim this product ever landed: CLM261000032 asked
    # Generation Health for 2.00 against 2.00 USD of amoxycillin, which at
    # 26.5775 is eight US cents, and the only reason it cost nothing is that
    # their service was down and refused it.
    code, rate = currency.for_a_claim(db, patient)
    if rate != 1.0:
        for row in rows:
            row["unit_price"] = round(row["unit_price"] * rate, 4)
            row["total_price"] = currency.from_base(row["total_price"],
                                                    code, rate)

    primary = next((row["icd10_code"] for row in rows if row["icd10_code"]), "")
    provider_details = provider(db, sale)
    # The funder's own record of its member, for the fields this pharmacy's
    # patient list does not carry. Gaps only, nothing written back.
    theirs = beneficiary(db, patient, funder, provider_details)
    return {
        "transaction_header": {
            "source_system": "DISPENSARY",
            "timestamp": sale.created_at or datetime.utcnow(),
            "switch_destination": funder.switch_id,
            "funder_id": funder.funder_id,
        },
        "provider_details": provider_details,
        "prescriber_details": prescriber(db, claimable),
        # THE BYPASS IS THE SECOND ANSWER, NOT THE ONLY ONE.
        #
        # It was the only one: nothing in this product captured a print, so
        # every claim went on NH263's documented bypass. A dispensary with a
        # reader now takes the print at the counter and it travels here, and
        # `nexus_claim._biometric` prefers it - a print on the claim is their
        # first mode, the bypass their second, and which one is used is
        # decided by what was supplied rather than guessed.
        #
        # The reason is still worked out beside it. It costs nothing, it is
        # what carries the claim at a dispensary with no reader whose funder
        # has enabled the bypass there, and a claim that arrives with both is
        # not ambiguous: their section 6.3 reads the print first.
        "bypass_reason": bypass_reason(db, sale, funder),
        # AND WHETHER THAT FUNDER HAS ENABLED ONE HERE, WHICH IS NOT A
        # DEFAULT. Their 6.3.2: the bypass "must not be allowed by default and
        # should only be enabled for specific providers". So an override goes
        # only to a funder whose own answer allowed one at this pharmacy - see
        # `biometric_mode.the_bypass_is_enabled_here` for why nothing-refused
        # is not the same fact as something-allowed - and every other claim
        # goes with no biometric object, which is their 6.3.3 linking mode.
        "no_override": not biometric_mode.the_bypass_is_enabled_here(funder),
        # A CHILD'S CLAIM CARRIES NO PRINT, WHATEVER WAS TAKEN AT THE
        # COUNTER.
        #
        # The two lines above this already treat a child under their age bar
        # as their 6.3 linking mode: no bypass reason, and the dialog says
        # "no print is asked for". But a print that reached here anyway won,
        # because `nexus_claim._biometric` reads the template FIRST - it is
        # their first mode, and it overrides the other two.
        #
        # That is how CLM261100336 and CLM261100334 came back rejected on
        # 30 November 2026 carrying NX1230 and 123 together: "allowed without
        # biometrics because the beneficiary is under 6 years old", and "no
        # match found for biometric", in one reply. USD 45.00, after the
        # medicine had gone out. See `biometric_mode.under_their_age_bar`.
        #
        # DROPPED HERE RATHER THAN ONLY ON THE SCREEN. The screen should not
        # offer the scan either and no longer does, but the claim is the
        # thing the funder adjudicates and this is the last place it can be
        # true. A print taken for some other reason - an enrolment check, a
        # sibling verified a moment earlier - must not become the child's
        # signature on the way past.
        "biometric": ({} if biometric_mode.under_their_age_bar(patient)
                      else _print_block(biometric)),
        "patient_details": {
            # See `_on_the_wire`. A claim filed under the glued form is a
            # claim about nobody, and it is refused after the medicine has
            # gone out.
            "policy_number": _on_the_wire(patient)[0],
            "dependent_code": _on_the_wire(patient)[1] or "00",
            "first_name": patient.first_name or "",
            "last_name": patient.last_name or "",
            # The patient's own record first, and the funder's where this
            # pharmacy has none: see `beneficiary` for why, and for why the
            # answer is not written back.
            "date_of_birth": patient.date_of_birth or theirs.get("date_of_birth"),
            # Nothing in this product records a patient's gender, and their
            # Record 15 takes U for one nobody has stated. A guess from a first
            # name would be a guess printed on a claim - but the funder's own
            # record of its member is not a guess.
            "gender": theirs.get("gender") or "",
            "title": theirs.get("title") or "",
            "initials": theirs.get("initials") or "",
            "id_number": ((patient.id_number or "").strip()
                          or theirs.get("id_number") or ""),
            # Deliberately not taken from the lookup: see FROM_THE_FUNDER.
            "id_type": "",
        },
        "clinical_data": {
            "primary_icd10": primary,
            "secondary_icd10": "",
            "referral_number": (claim.authorisation or "").strip(),
        },
        "claim_lines": rows,
        "totals": {
            # The currency the lines above were just converted into, which is
            # the fund's. Reading it off the sale was how a base-currency
            # figure came to be labelled as somebody else's money.
            "currency": code,
            "gross_amount": round(sum(row["total_price"] for row in rows), 2),
        },
        # Our own number for it, which is what a reversal names and what their
        # supporting-document upload is addressed to.
        "claim_number": claim.claim_number,
    }


# ---------------------------------------------------------------------------
# Sending it
# ---------------------------------------------------------------------------

def _print_block(biometric) -> dict:
    """The fingerprint as the wire wants it, or nothing at all.

    Takes whatever the counter sent - a `BiometricCapture`, a plain dict, or
    None - because this is called from a request path and the shape of what
    arrives there is not this module's to insist on. A block with no template
    is the same as no block: a reader that timed out has not verified anybody.
    """
    if biometric is None:
        return {}
    block = (biometric if isinstance(biometric, dict)
             else getattr(biometric, "__dict__", {}) or {})
    if not isinstance(block, dict):
        return {}
    template = str(block.get("template") or "").strip()
    if not template:
        return {}
    return {
        "template": template,
        "format": str(block.get("format") or ""),
        "quality": block.get("quality"),
        "finger": str(block.get("finger") or "right_index"),
        "device_id": str(block.get("device_id") or ""),
    }


def send(db: Session, sale: Sale, patient: Patient, claim, *,
         claimable: list | None = None, user=None, biometric=None,
         correcting: str = "",
         known_route: "Route | None" = None) -> dict | None:
    """Put one claim through the switch. None where there is no switch to use.

    The claim row is updated in place with what the funder decided, the call is
    recorded in the gateway's own audit trail either way, and the prescription
    behind it is queued for upload where the switch gives a window for that.

    NEVER RAISES. This runs in the middle of settling a sale at a counter, and
    a fault in claiming must not become a fault in dispensing: the medicine has
    gone out and the patient is standing there. An unexpected failure holds the
    claim instead, which is a state the product already has a screen for, and
    says in the deferral reason what went wrong.
    """
    # THE ROUTE THE CALLER ALREADY WORKED OUT, WHERE IT DID.
    #
    # `route` is neither cheap nor local: where the scheme carries no usable
    # fund code it calls `member_fund`, which ASKS THE FUNDER - an HTTPS call
    # to NH263 with a sixty-second timeout - and it reads eight rows getting
    # there.
    #
    # FOUR FUNCTIONS ON ONE CLAIM PATH WORKED IT OUT SEPARATELY:
    # `already_paid_for`, `a_line_has_no_diagnosis`, this one, and then
    # `claims_engine` again for the sentence saying why nobody was asked. Same
    # patient, same sale, same answer by construction, up to four times - and
    # on an unroutable scheme, up to four funder lookups for one dispensing.
    #
    # So the caller works it out once and hands it down. Nothing is cached
    # between requests: a fund linked a minute ago must be seen by the next
    # claim, and a cache keyed on a patient is exactly how it would not be.
    chosen = known_route if known_route is not None else route(db, patient, sale)
    if not chosen.usable:
        # A CLAIM NOBODY WAS ASKED ABOUT IS STILL A CLAIM THAT WAS TRIED.
        #
        # This returned None and wrote nothing, so the commonest reason a
        # claim does not reach a funder - no fund code, the wrong currency,
        # the simulator, no adapter - was invisible in the switch log, which
        # held only the calls that got as far as a socket. The trail already
        # carries `said` for the claim itself; this is for the person
        # comparing a quiet counter against an empty log and finding nothing
        # on either side. `commit=False` because a sale is being settled
        # around this and its own commit covers the row.
        gateway.record(db, transaction_id=gateway.new_transaction_id(),
                       kind="claim",
                       funder_id=getattr(chosen.funder, "funder_id", "") or "",
                       switch_id=(getattr(chosen.funder, "switch_id", "") or ""),
                       status="NOT_SENT", error_code="NOT_ROUTED",
                       http_status=0,
                       claimed=float(getattr(claim, "amount_claimed", 0.0) or 0.0),
                       request={"claim_number": getattr(claim, "claim_number", ""),
                                "scheme": getattr(
                                    getattr(patient, "medical_aid", None),
                                    "name", "") or ""},
                       response={"said": chosen.said},
                       started=time.monotonic(), commit=False)
        return None

    try:
        return _attempt(db, sale, patient, claim, chosen.funder,
                        claimable=claimable, user=user, biometric=biometric,
                        correcting=correcting)
    except Exception as exc:                                   # noqa: BLE001
        log.exception("Claiming %s through %s failed unexpectedly",
                      claim.claim_number, chosen.funder.switch_id)
        _refused(db, claim, gateway.GatewayError(
            "SWITCH_UNAVAILABLE",
            "This claim could not be sent, so it is being held rather than "
            f"lost. It can be sent again from the held claims screen. ({exc})"))
        return {"sent": False, "switch_id": chosen.funder.switch_id,
                "status": claim.status, "said": claim.response_message,
                "error_code": "SWITCH_UNAVAILABLE"}


def _attempt(db: Session, sale: Sale, patient: Patient, claim, funder: Funder,
             *, claimable: list | None = None, user=None, biometric=None,
             correcting: str = "") -> dict:
    """The call itself, once there is a funder to make it to.

    `correcting` is the claim number this one REPLACES at the funder, which
    makes it their type AM rather than a second claim for the same medicine.
    Empty for every ordinary claim, including one sent again after a rejection
    - a rejected claim is not held by anybody, so there is nothing to amend.
    """
    from . import claims_engine, nexus, nexus_claim

    # SET BEFORE THE CALL, not after it. A claim refused by the funder, or one
    # that never gets an answer, was still filed under whichever indicator was
    # in force - and those are exactly the claims somebody reads back later to
    # work out why no money came.
    claim.filed_as_test = not nexus.live_claims()

    if claimable is None:
        claimable = claims_engine.claimable_lines(sale)

    # A FUNDER THAT VERIFIES BY FINGERPRINT IS NOT BYPASSED.
    #
    # `gateway.validate_biometric` has existed since the gateway did and was
    # reachable only from the gateway's own HTTP routes, never from the counter
    # - so a dispensing claimed through here went to a biometric funder with no
    # capture and NH263's bypass in place of one, which is a claim asserting
    # that verification was waived by a funder that does not waive it. Refused
    # here instead, in the words the gateway already had.
    #
    # It used to be called with a hard `None`, which is to say that a
    # biometric funder could not be claimed to at all - correct while nothing
    # captured a print, and a dead end once something did. The print from the
    # counter is what is checked now: its absence refuses the claim with the
    # sentence that tells somebody to use the reader, and a poor image refuses
    # it with the one that tells them to wipe the sensor.
    print_taken = _print_block(biometric)
    # EXCEPT WHERE THEIR OWN RULE ALLOWS THE CLAIM WITHOUT ONE.
    #
    # Their 6.3 BioLink: a verification inside the linking window, or a
    # beneficiary who cannot give a print, and the claim goes as it is. A
    # blank bypass reason IS that case - see `bypass_reason` - so refusing the
    # claim here would be this product enforcing a rule the funder does not
    # have. No live funder carries the flag today, so nothing changes now;
    # this is here so that ticking one later refuses the right claims.
    links = not print_taken and not bypass_reason(db, sale, funder)
    if not links:
        try:
            gateway.validate_biometric(
                SimpleNamespace(template=print_taken.get("template", ""),
                                quality=print_taken.get("quality"))
                if print_taken else None,
                funder)
        except gateway.GatewayError as exc:
            _refused(db, claim, exc)
            return {"sent": False, "switch_id": funder.switch_id,
                    "status": claim.status, "said": claim.response_message,
                    "error_code": exc.code}

    try:
        body = payload(db, sale, patient, claim, funder, claimable=claimable,
                       biometric=print_taken)
    except gateway.GatewayError as exc:
        # The enquiry inside `beneficiary` reached the funder and the funder
        # placed no such beneficiary, or the membership is not in force. Their
        # sentence onto the claim: nothing was submitted, so nothing is being
        # reported as submitted.
        _refused(db, claim, exc)
        return {"sent": False, "switch_id": funder.switch_id,
                "status": claim.status, "said": claim.response_message,
                "error_code": exc.code}

    adapter = gateway.adapter_for(funder)
    transaction = gateway.new_transaction_id()
    started = time.monotonic()

    kind = "amendment" if correcting else "claim"
    try:
        result = (adapter.amend(body, funder, claim_number=correcting)
                  if correcting else adapter.claim(body, funder))
    except gateway.GatewayError as exc:
        gateway.record(db, transaction_id=transaction, kind=kind,
                       funder_id=funder.funder_id, switch_id=adapter.switch_id,
                       status="REJECTED", http_status=exc.http_status,
                       error_code=exc.code, claimed=claim.amount_claimed,
                       request=nexus_claim.without_prints(body),
                       # THEIR WORDS, NOT OURS. The sentence goes on the claim
                       # for the counter to read; this row is the evidence,
                       # and their codes and per-line messages are what
                       # anybody asking "why did this fail" needs.
                       response=(getattr(exc, "body", None)
                                 or {"error": exc.detail}),
                       started=started, commit=False)
        _refused(db, claim, exc, transaction=transaction)
        return {"sent": True, "switch_id": adapter.switch_id,
                "status": claim.status, "said": claim.response_message,
                "error_code": exc.code, "transaction_id": transaction}

    # WHETHER THE CLAIM THAT WAS ANSWERED ACTUALLY CARRIED AN OVERRIDE.
    #
    # Read here because this is where the request exists, and the funder's
    # answer alone cannot tell you: their NX1222 is also what a claim carrying
    # no biometric object at all is answered with. See
    # `learn_their_override_rule`.
    _answered(db, claim, result, funder, transaction=transaction,
              carried=nexus_claim.carried_the_bypass(body))
    out = {
        "sent": True, "switch_id": adapter.switch_id, "status": claim.status,
        "said": claim.response_message, "transaction_id": transaction,
        "switch_reference": result.reference,
        "funder_reference": result.funder_reference,
        "approved": result.approved,
    }
    gateway.record(db, transaction_id=transaction, kind=kind,
                   funder_id=funder.funder_id, switch_id=adapter.switch_id,
                   status=result.status, http_status=200,
                   claimed=claim.amount_claimed, approved=result.approved,
                   switch_ref=result.reference, funder_ref=result.funder_reference,
                   # BOTH HALVES, AND A PRINT IN NEITHER.
                   #
                   # `out` is our reading of the answer and `their_reply` is
                   # the answer. Only the first was kept, so when the per-line
                   # verdict turned out to be wrong the claims already
                   # answered could not be read again - the evidence was a
                   # summary of the thing in dispute. The request goes through
                   # the same scrub because a claim carrying a real print puts
                   # the template in `patient.biometricData.data`, and that
                   # was being written to this row.
                   request=nexus_claim.without_prints(body),
                   response={**out, "their_reply": result.raw},
                   started=started, commit=False)

    out["documents"] = _documents(db, sale, claim, funder, adapter, result,
                                  transaction, user=user)
    return out


#: Their words for "this funder does not accept your bypass", by code and by
#: phrase. Code 143 is First Mutual Health's; the phrase is there because the
#: code is an AHFoZ-style number rather than one of their NX codes, and a
#: different administrator may number the same refusal differently while
#: saying the same thing.
#: NX1225 IS THE SAME REFUSAL IN THEIR OTHER VOCABULARY.
#:
#: Alliance Health answered a claim for a child on 23 November 2026 with two
#: points together: NX1230, "Claim has been allowed without biometrics because
#: the beneficiary is under 6 years old", and NX1225, "Not authorised to
#: submit biometric bypass" - and rejected it. USD 10.00 claimed, USD 0.00
#: paid, the whole of it left on a patient whose scheme covers it.
#:
#: Neither the code nor the words were in this list, so the refusal taught
#: nothing and the next child's claim repeated it. First Mutual's code 143 is
#: the only one that had ever been written down, which is why this looked like
#: a First Mutual rule rather than a thing funders do.
NO_OVERRIDES = ("143", "NX1225")
NO_OVERRIDES_SAID = ("overrides not allowed", "override not allowed",
                     "without selecting an override",
                     "not authorised to submit biometric bypass",
                     "not authorized to submit biometric bypass")

#: Their words for "this claim needed a diagnosis and had none".
#:
#: The phrase and not a code, because BonVie answer it with no code of their
#: own attached - the message arrives as plain text beside NX0950 - and a
#: different administrator may well number it while saying the same thing.
NEEDS_A_DIAGNOSIS_SAID = ("diagnosis is required",
                          "diagnosis is mandatory",
                          "no diagnosis",
                          "icd-10 is required")

#: And their word for "your bypass was allowed", which is the only thing read
#: as this funder having enabled one for this pharmacy - and only on a claim
#: that carried one, since the same code answers a claim that carried none.
OVERRIDE_ALLOWED = ("NX1222",)


def learn_their_override_rule(db: Session, funder: Funder, capture: dict,
                              *, carried: bool = False) -> bool:
    """Write down what this funder has just said about overrides, either way.

    WHY THIS IS LEARNED AND NOT LISTED

    A claim carries NH263's documented override only where the funder has
    enabled one for this pharmacy, and the funders differ: Generation Health
    allow it and say so, NX1222; First Mutual Health refuse the claim for it,
    code 143, on a claim whose medicine, member, money and provider they had
    all accepted.

    Nobody can keep that straight by hand across sixty-one funds, and the
    funder states it themselves on the first refusal. So the first refusal
    sets it and the next claim goes without the override.

    AND IT IS NOT `biometric_required`. That flag means the funder will not
    adjudicate without a print, and `gateway.validate_biometric` then refuses
    the dispensing at the counter until one is taken. For a member their own
    funder has never enrolled there is no print to take, so setting it here
    would stop the dispensing instead of sending the claim their refusal
    actually asked for.

    Returns True ONLY where the override was turned off by this answer,
    because that is the one a dispenser is told about: it is the refusal worth
    another go. A funder being turned ON changes nothing about this claim and
    is not announced.

    `carried` says whether the claim this answer is about actually had an
    override on it, from `nexus_claim.carried_the_bypass`. Their NX1222 also
    answers a linking claim that carried none, so without that gate a funder
    this pharmacy may not bypass would be recorded as having allowed one.
    """
    rows = capture.get("messages") or []
    refusal = any(
        str(row.get("code") or "").strip() in NO_OVERRIDES
        or any(word in str(row.get("said") or row.get("theirs") or "").lower()
               for word in NO_OVERRIDES_SAID)
        for row in rows)

    # THE REFUSAL IS READ FIRST AND IT WINS. First Mutual's own reply carries
    # NX1222 and code 143 together - "allowed without biometrics" beside
    # "overrides not allowed, resubmit without selecting an override" - and
    # reading the permission out of that reply would re-enable the thing the
    # same reply refused.
    if refusal:
        if not getattr(funder, "accepts_override", True):
            return False
        funder.accepts_override = False
        funder.override_enabled = False
        db.add(funder)
        log.warning(
            "%s refused a claim for carrying a biometric override, so "
            "claims to this funder will now be sent without one",
            funder.name)
        return True

    if carried and any(str(row.get("code") or "").strip() in OVERRIDE_ALLOWED
                       for row in rows):
        if not getattr(funder, "override_enabled", False):
            funder.override_enabled = True
            db.add(funder)
            log.info(
                "%s allowed a claim that carried a biometric override, so "
                "the bypass is enabled for this pharmacy at that funder",
                funder.name)
    return False


def learn_their_diagnosis_rule(db: Session, funder: Funder,
                              capture: dict) -> bool:
    """Write down that this funder will not adjudicate without a diagnosis.

    One-way, like `accepts_override`'s refusal half: a funder that has
    refused a claim for want of a diagnosis is not later recorded as not
    minding, because the claims that go from here all carry one and so none
    of them can prove it. Turning it back off is a question about that
    funder's rules rather than about any one claim.

    Returns True only where this answer is what turned it on, which is the
    one a dispenser is told about.
    """
    rows = capture.get("messages") or []
    said = any(
        any(word in str(row.get("said") or row.get("theirs") or "").lower()
            for word in NEEDS_A_DIAGNOSIS_SAID)
        for row in rows)
    if not said or getattr(funder, "requires_diagnosis", False):
        return False
    funder.requires_diagnosis = True
    db.add(funder)
    log.warning(
        "%s refused a claim for carrying no diagnosis, so a dispensing with "
        "no ICD-10 on it will be held at the counter for this funder rather "
        "than sent", funder.name)
    return True


def a_line_has_no_diagnosis(db: Session, sale: Sale, patient: Patient, *,
                            lines: list | None = None,
                            known_route: "Route | None" = None) -> str:
    """Where this funder wants a diagnosis and the dispensing carries none.

    WHY THE TEST IS "NONE" AND NOT "EVERY LINE".

    `payload` takes the first ICD-10 it finds across the dispensed lines as
    the claim's primary diagnosis and every line falls back to it, which is
    the shape NH263's own Record 19 has and which their platform accepts. So
    one code anywhere on the script makes the whole claim sendable, and the
    only unsendable case is a script with none at all.

    Returns the sentence a dispenser reads, or "" where there is nothing
    wrong - and "" as well where this claim is not going to a switch, or
    where the funder has never said they need one.
    """
    if not patient or not sale:
        return ""
    # Handed down rather than worked out again - see `known_route` in `send`.
    chosen = known_route if known_route is not None else route(db, patient, sale)
    if not chosen.usable:
        return ""
    if not bool(getattr(chosen.funder, "requires_diagnosis", False)):
        return ""

    from . import claims_engine

    asked = lines if lines is not None else claims_engine.claimable_lines(sale)
    for item in asked:
        script = getattr(item, "prescription_item", None)
        if (getattr(script, "icd10_code", "") or "").strip():
            return ""
    if not asked:
        return ""

    scheme = ((patient.medical_aid.name if patient.medical_aid else "")
              or getattr(chosen.funder, "name", "") or "The funder")
    return (f"{scheme} will not adjudicate a claim unless it carries a "
            f"diagnosis, and nothing on this dispensing has one. Put the "
            f"ICD-10 code on the script - one line is enough, the rest take "
            f"it from there - and the claim goes.")


def the_whole_bill(db: Session, claim) -> float:
    """What the sale behind this claim came to, in the shop's own money.

    The claim's own `amount_claimed` is NOT this figure. Since a claim is
    converted into the currency its fund settles in, that column holds ZiG for
    a ZiG fund while the sale, the till and every screen that says "the
    patient owes" are in the base currency. Reading one as the other asked a
    patient for 53.16 against two dollars of amoxycillin.

    The sale is the authority because it is what was actually charged. The
    claim's asked-for figure brought back across is the fallback for a row
    whose sale has gone, and it is never the fund's currency by accident.
    """
    whole = getattr(getattr(claim, "sale", None), "total", None)
    if whole is not None:
        return round(float(whole), 2)
    code, rate = currency.as_claimed(db, claim)
    asked = float(claim.amount_claimed or 0.0)
    return round(asked if rate == 1.0
                 else currency.to_base(asked, code, rate), 2)


def what_they_say_the_patient_owes(db: Session, claim,
                                  capture: dict | None = None) -> float:
    """The funder's own Patient Pay Amount, in the shop's money, or 0.00.

    Section 5.20, record 19 field 7: "Patient Pay Amount - total amount due by
    patient to SP (may consist of levy + surcharge + limits-exceeded value +
    any other short payment made by the funder)". It is the funder stating
    what they expect the counter to collect, and it is not the same arithmetic
    as the bill less what they allowed: a levy is a charge they expect us to
    take rather than a reduction in what they pay, and the two arrive in
    different fields of the same reply.

    `capture` is the answer already in hand where there is one; otherwise it
    is read from the claim's own stored copy, which is what the till has half
    an hour later.

    Zero means they named nothing. The field is optional in their dictionary,
    so an absent one and a stated nothing look identical here - which is why
    every caller takes this figure only upwards.
    """
    if capture is None:
        try:
            capture = json.loads(claim.capture_json or "{}") or {}
        except (TypeError, ValueError):
            return 0.0
    named = float((capture.get("totals") or {}).get("patient_pays") or 0.0)
    if named <= 0.0:
        return 0.0
    code, rate = currency.as_claimed(db, claim)
    return round(named if rate == 1.0
                 else currency.to_base(named, code, rate), 2)


def _answered(db: Session, claim, result, funder: Funder, *,
              transaction: str = "", carried: bool = False) -> None:
    """What the funder decided, onto the claim row and into its trail."""
    # THE WHOLE ANSWER, BEFORE ANYTHING IS SUMMARISED OUT OF IT.
    #
    # Everything below flattens the reply into a status, a figure and a
    # sentence, which is what the dispensing needs and is not what the
    # pharmacist needs half an hour later. See `Claim.capture_json`.
    #
    # Written even when it is empty - a switch that produces no capture
    # result leaves the column empty rather than leaving yesterday's answer
    # on a claim that has been sent again.
    capture = dict(result.capture or {})
    if capture:
        capture.setdefault("funder", funder.name)
        capture.setdefault("funder_code", funder.funder_id)
        capture["status"] = result.status
    claim.capture_json = json.dumps(capture) if capture else ""
    claim.capture_transaction_id = (transaction or "")[:40]

    # WHAT THIS FUNDER HAS JUST TOLD US ABOUT ITS OWN RULES.
    #
    # Read before the figures, because it changes what the next claim sends
    # rather than anything about this one. See `learn_their_biometric_rule`.
    learned = learn_their_override_rule(
        db, funder, capture, carried=carried)
    # READ FROM THE SAME ANSWER, and separately, because a funder can refuse
    # a claim for both reasons at once and each one changes a different
    # thing about the next claim.
    learn_their_diagnosis_rule(db, funder, capture)

    claim.status = STATUS.get(result.status, "submitted")
    claim.amount_approved = round(float(result.approved or 0.0), 2)

    # THE FUNDER'S FIGURES ARE IN THE FUND'S MONEY; THE PATIENT'S IS IN OURS.
    #
    # `amount_claimed` and `amount_approved` are what a ZiG fund was asked for
    # and allowed, in ZiG, because that is what their remittance will say and
    # what `claim_matching` reconciles against. `patient_liable` is not that
    # kind of number: its column means "what this person owes on this sale",
    # every screen in the product reads it that way, and `pos_router` collects
    # it at a till that works in the base currency.
    #
    # So it is derived from the SALE, with the funder's share brought back
    # across at the same rate the claim went out on. Subtracting the approved
    # figure from `amount_claimed` gave the right answer for as long as both
    # were the same currency, and the moment a ZiG fund answered it would have
    # charged a patient 53.16 for two dollars of amoxycillin.
    code, rate = currency.as_claimed(db, claim)
    theirs = (claim.amount_approved if rate == 1.0
              else currency.to_base(claim.amount_approved, code, rate))
    whole = the_whole_bill(db, claim)
    derived = round(max(float(whole) - theirs, 0.0), 2)

    # AND THEIR OWN FIGURE FOR IT, WHERE THEY NAMED ONE AND IT IS HIGHER.
    #
    # Section 5.20, record 19 field 7: "Patient Pay Amount - total amount due
    # by patient to SP (may consist of levy + surcharge + limits-exceeded
    # value + any other short payment made by the funder)". It is the funder
    # saying what they expect the counter to collect, and the subtraction
    # above cannot see most of what it is made of: a levy is not a reduction
    # in what they allow, it is a charge they expect us to take, and the two
    # arrive in different fields.
    #
    # Where they simply allow part of a claim the two agree, and the figure
    # changes nothing. Where they disagree it is because of a levy, a generic
    # surcharge or a limit reached, and theirs is the one the remittance will
    # be reconciled against.
    #
    # TAKEN ONLY UPWARDS, and that is deliberate. The field is optional in
    # their own dictionary, so a funder that omits it sends nothing and
    # `_amount` reads nothing as 0.00 - indistinguishable from a funder
    # stating that the patient owes nothing at all. Letting an absent field
    # reduce the patient's share would hand the shortfall to the pharmacy
    # every time a funder left it out, so what they allow stays the floor and
    # their figure can only add to it. Capped at the sale, because nobody is
    # charged more than the medicine they were given.
    named = what_they_say_the_patient_owes(db, claim, capture)
    claim.patient_liable = round(min(max(derived, named), float(whole)), 2)
    claim.submitted_at = datetime.utcnow()
    claim.submit_attempts = (claim.submit_attempts or 0) + 1
    claim.authorisation = (result.funder_reference or claim.authorisation or "")[:40]
    claim.response_message = (
        f"{funder.name} answered {result.status}"
        + (f": {result.message}" if result.message else ".")
        # SAID AT THE COUNTER, because this refusal is the one that is worth
        # another go and the dispenser cannot know that from their code.
        + (f" {funder.name} do not accept a biometric override, so this "
           "claim can be sent again without one."
           if learned else "")
    )[:2000]

    claim_trail.record(db, claim.id, "submitted", at=claim.submitted_at,
                       source="us", currency=claim.currency_code,
                       amount=claim.amount_claimed,
                       said=f"Sent to {funder.name} through {funder.switch_id}.")
    claim_trail.record(db, claim.id, "adjudicated", source="switch",
                       reference=result.reference,
                       currency=claim.currency_code,
                       amount=claim.amount_approved,
                       said=claim.response_message)
    if claim.status == "rejected":
        claim_trail.record(db, claim.id, "rejected", source="switch",
                           reference=result.reference,
                           said=result.rejection_reason or claim.response_message)
    db.flush()


def _refused(db: Session, claim, exc: gateway.GatewayError, *,
             transaction: str = "") -> None:
    """A claim the funder refused, or one that never got there.

    `transaction` is the gateway row that carries what was sent and what came
    back, where a call was made at all. Empty when nothing left the building.
    """
    claim.submit_attempts = (claim.submit_attempts or 0) + 1
    # WHERE THE EVIDENCE FOR A REFUSAL LIVES, and it is not here.
    #
    # `capture_json` holds the funder's answer in the shape `_answered` builds
    # - a claim number, the lines, their messages - and the result screen
    # reads those keys. Their refusal is a different shape entirely, and
    # putting it in this column would leave that screen drawing an empty
    # capture result in place of the sentence that actually says what
    # stopped the claim. So the whole refusal goes to the gateway row, which
    # is the audit trail, and the claim keeps the pointer to it.
    #
    # UNLESS THEY ADJUDICATED IT AND THEN REFUSED IT, which is a different
    # thing again and was being thrown away. A claim their switch read, priced
    # line by line and then declined comes back with a full capture result
    # attached to the refusal - what each medicine was cut to, what took the
    # money off it, what the patient is left owing. Keeping it is the
    # difference between a screen that says "rejected" and one that says
    # which line and by how much, and it is theirs either way.
    if transaction:
        claim.capture_transaction_id = transaction[:40]
    adjudicated = exc.body if isinstance(exc.body, dict) else {}
    if exc.answered and adjudicated.get("lines"):
        adjudicated = dict(adjudicated)
        adjudicated.setdefault("funder", getattr(claim, "funder_name", "") or "")
        adjudicated["status"] = "REJECTED"
        claim.capture_json = json.dumps(adjudicated)
    if exc.code in WORTH_ANOTHER_GO:
        # HELD, NOT LOST. The medicine has gone out; this is the state
        # `defer_claim` was written for, and the claim is sent again later.
        claim.status = "deferred"
        claim.deferred_reason = exc.detail[:200]
        claim.deferred_at = datetime.utcnow()
        claim.amount_approved = 0.0
        claim.patient_liable = 0.0
        claim.response_message = (
            f"Held to send again: {exc.detail}")[:2000]
        claim_trail.record(db, claim.id, "created", said=claim.response_message)
    else:
        claim.status = "rejected"
        claim.submitted_at = datetime.utcnow()
        claim.amount_approved = 0.0
        # THE WHOLE BILL, IN THE SHOP'S MONEY, and not `amount_claimed`.
        #
        # A refused claim leaves the patient the lot, which is the sale - and
        # a claim to a ZiG fund was asked for in ZiG, so reading its asked-for
        # figure here would have stood a patient at the till with 53.16 to pay
        # for two dollars of medicine.
        claim.patient_liable = the_whole_bill(db, claim)
        claim.response_message = exc.detail[:2000]
        claim_trail.record(db, claim.id, "submitted", at=claim.submitted_at,
                           currency=claim.currency_code,
                           amount=claim.amount_claimed)
        claim_trail.record(db, claim.id, "rejected", source="switch",
                           said=exc.detail)
    db.flush()


def _documents(db: Session, sale: Sale, claim, funder: Funder, adapter,
               result, transaction: str, *, user=None) -> dict:
    """Queue the prescription behind an accepted claim, inside their window.

    Never raises. The claim is already with the funder, and a failure to render
    a PDF must not turn a filed claim into an error at the counter - the row
    records what happened and the sweep in `claim_documents` carries on.
    """
    if not adapter.DOCUMENT_WINDOW or claim.status in ("rejected", "deferred"):
        return {"required": bool(adapter.DOCUMENT_WINDOW)}

    from . import claim_copy

    try:
        content = claim_copy.for_sale(db, sale, user=user)
    except Exception as exc:                                   # noqa: BLE001
        log.exception("The claim copy for %s could not be rendered", claim.claim_number)
        content = b""
        said = f"the claim copy could not be produced: {exc}"
    else:
        said = ""

    row = claim_documents.owe(
        db, switch_id=adapter.switch_id,
        claim_number=result.claim_number or claim.claim_number,
        file_name=f"claim-copy-{claim.claim_number}.pdf",
        content=content,
        document_type="",
        funder_code=(funder.switch_funder_code or funder.switch_fund_code or ""),
        provider_number=provider(db, sale)["ahfoz_number"],
        member_number=(claim.patient.medical_aid_number or "")
                      if claim.patient else "",
        suffix=(claim.patient.dependent_code or "00") if claim.patient else "00",
        # THEIR TRANSACTION NUMBER, NOT OURS, AND THE TWO LOOK IDENTICAL.
        #
        # This is why no supporting document this product ever queued has
        # been filed. NH263's upload finds the claim by `transactionNumber`,
        # and the number it wants is the one their own reply came back with -
        # `transactionResponse.number`, which arrives as `result.reference`.
        # What was being sent was `gateway.new_transaction_id()`, this
        # software's own id for the call, and the platform answered "No claim
        # found for transactionNumber=TXN-20261025-B14993B253" on the claim
        # copy for CLM261000051 at 18:43 on 25 October 2026.
        #
        # Both numbers are TXN-YYYYMMDD- followed by ten hex characters, so
        # the wrong one is indistinguishable from the right one in a log, in
        # the row, and on the screen. That is the whole reason this took three
        # sessions to find, and it is why the fallback below is last rather
        # than first: ours is better than nothing on a switch that returns no
        # reference, but it is never the preferred answer.
        transaction_number=(result.reference or transaction),
        claim_id=claim.id,
        commit=False)
    if row is None:
        return {"required": False}

    # NOT UPLOADED HERE. A document goes up in its own time, for two reasons:
    # a patient is standing at the counter and their change does not wait on a
    # PDF crossing a Zimbabwean connection, and the upload would have to commit
    # to record its outcome while the sale around it is unfinished. The window
    # is an hour and the sweep runs every four minutes, so the queue is where
    # this belongs. See `claim_documents.work`.
    if said:
        row.last_error = f"{said}. {row.last_error or ''}".strip()[:500]
    db.flush()

    paper = _queue_the_real_prescription(db, sale, claim, funder, adapter,
                                         result, transaction)

    return ({"required": True} | claim_documents.describe(row)
            | ({"prescription": paper} if paper else {}))


def _queue_the_real_prescription(db: Session, sale: Sale, claim, funder: Funder,
                                 adapter, result, transaction: str) -> dict:
    """Send the funder the actual photographed script, beside the claim copy.

    WHY THIS EXISTS

    Everything above queues `claim-copy-CLM….pdf`, which this software draws
    itself. It is a faithful statement of what was dispensed and it is not the
    prescription: the funder has never once received the doctor's own writing,
    because uploading the paper was a separate job inside a one-hour window
    and at a counter nobody does a separate job. Sixteen documents at Care
    Xpress Chinamano are now permanently unlinkable, against USD 541.81 and
    ZWG 3,344.85 of claims, and the funder reverses what it cannot see.

    A script photographed at the counter is already on file by the time the
    claim is raised, so it goes up with it and that backlog stops being
    possible.

    THE CLAIM COPY IS KEPT.

    Deliberately, and said here so it can be argued with. NH263 have been
    accepting the generated copy for weeks; dropping it would be a second
    change to a live claim path in the same release, and the two documents
    answer different questions - what the pharmacy says it dispensed, and what
    the doctor wrote. `claim_documents` already uploads one file per row
    precisely so one file their scanner dislikes does not take the other down.

    NEVER RAISES. The claim is with the funder and the patient is at the
    counter; a photograph that could not be queued is a line in the log and a
    document to link by hand, not a failed dispensing.
    """
    try:
        from . import prescription_capture

        script_id = _script_of(sale)
        if not script_id:
            return {}
        shot = prescription_capture.for_prescription(db, script_id)
        if shot is None or not shot.document_id:
            return {}
        document = db.get(ScriptDocument, shot.document_id)
        if document is None or not document.content:
            return {}
        row = claim_documents.owe(
            db, switch_id=adapter.switch_id,
            claim_number=result.claim_number or claim.claim_number,
            file_name=(document.file_name
                       or f"prescription-{claim.claim_number}.jpg"),
            content=document.content,
            document_type="",
            funder_code=(funder.switch_funder_code
                         or funder.switch_fund_code or ""),
            provider_number=provider(db, sale)["ahfoz_number"],
            member_number=(claim.patient.medical_aid_number or "")
                          if claim.patient else "",
            suffix=(claim.patient.dependent_code or "00")
                   if claim.patient else "00",
            # Their transaction number, for the same hard-won reason the claim
            # copy uses it: NH263 find the claim by the number their own reply
            # carried, and ours is indistinguishable from theirs in a log.
            transaction_number=(result.reference or transaction),
            claim_id=claim.id,
            commit=False)
        if row is None:
            return {}
        db.flush()
        log.info("Queued the photographed prescription for claim %s",
                 claim.claim_number)
        return claim_documents.describe(row)
    except Exception:                                          # noqa: BLE001
        log.exception("The photographed prescription for claim %s could not "
                      "be queued", getattr(claim, "claim_number", "?"))
        return {}


def _script_of(sale: Sale) -> int | None:
    """The prescription this sale dispensed, where it dispensed one.

    Reached through the sale's lines, because nothing points straight at it: a
    `SaleItem` names a `PrescriptionItem` and the item names its script. There
    is no `Claim.prescription_id` and no `Sale.prescription_id`, which is
    worth saying here rather than discovering again - a `getattr` for either
    returns None for ever and looks like a script that was not found.
    """
    for line in (getattr(sale, "items", None) or []):
        item = getattr(line, "prescription_item", None)
        got = getattr(item, "prescription_id", None) if item else None
        if got:
            return got
    return None
