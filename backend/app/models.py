import json
from datetime import datetime, date

from sqlalchemy import (
    Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, LargeBinary,
    String, Text, UniqueConstraint,
)
from sqlalchemy.orm import relationship

from .database import Base
from .tenancy import TenantMixin

#: How long a shelf location may be, in one place.
#:
#: The client's own export has sixty four distinct bins, none longer than ten
#: characters, so twenty is generous. What matters is that every importer and
#: every form cuts at the same number as the column, which is what was not true
#: before: see Product.bin_location.
BIN_MAX = 20


class User(Base, TenantMixin):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    username = Column(String(50), unique=True, nullable=False, index=True)
    password_hash = Column(String(200), nullable=False)
    full_name = Column(String(120), nullable=False)
    #: See auth.ROLES. The default is the narrowest role that can actually do
    #: something: it was "assistant", which was retired for granting nothing at
    #: all, so a row created without a role got an account that could not work
    #: and nobody found out until the person tried to use it.
    role = Column(String(20), nullable=False, default="cashier")
    #: Which blobatar this person picked, as the seed it is drawn from.
    #:
    #: A pharmacy is not a social network and nobody is uploading a photograph
    #: of themselves to a till, but a wall of identical grey discs makes a staff
    #: list unreadable and a dispensing history anonymous. So everybody gets a
    #: drawn one, generated from a string and therefore free to store: no file,
    #: no upload, no moderation, and the same seed draws the same face for ever.
    #:
    #: Empty means nobody has chosen, and the screen falls back to a seed made
    #: from their name. That is deliberate rather than a gap: a new user has a
    #: distinct avatar the first time they sign in, without being sent to a
    #: settings page to pick one before the product looks finished.
    avatar_seed = Column(String(64), default="")
    active = Column(Boolean, default=True)

    # ---- what KIND of user this is -------------------------------------
    #
    # `role` says what a member of staff may do. It cannot say what somebody
    # IS, and the three kinds who sign in here are not variations of one
    # another — they arrive by different doors, prove themselves differently,
    # and reach different halves of the system.
    #
    #   staff       username and password, then a PIN at the till. Reaches the
    #               application; `role` and the capability grants decide how
    #               much of it.
    #   patient     a signed link and a four-digit code. Reaches their own
    #               record and nothing else — never the application.
    #   prescriber  their own account tied to a practice number, because a
    #               link that can prescribe is a prescription pad held by
    #               everybody it was ever forwarded to.
    #
    # Held as a column rather than inferred from whether `patient_id` is set,
    # because "this is a patient login" is a fact somebody decided, and a fact
    # inferred from a null is a fact that changes when somebody fixes a null.
    user_type = Column(String(16), nullable=False, default="staff", index=True)
    #: The patient this login belongs to, where it is a patient's.
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=True, index=True)
    #: The prescriber it belongs to, where it is a prescriber's.
    doctor_id = Column(Integer, ForeignKey("doctors.id"), nullable=True, index=True)
    # A short code for the till, hashed like any other secret.
    #
    # Not a replacement for the password: the password starts a session, the PIN
    # says who is standing at a machine that is already signed in. On a shared
    # till that is the only honest way to attribute an action — logging out
    # between customers loses the basket, so nobody does it, and every action
    # then belongs to whoever opened the shop.
    pin_hash = Column(String(255), nullable=True)
    pin_set_at = Column(DateTime, nullable=True)
    # Consecutive failures, and the lock that follows them. Four digits is ten
    # thousand combinations; without a lockout that is an afternoon's work.
    pin_failures = Column(Integer, default=0)
    pin_locked_until = Column(DateTime, nullable=True)
    #: WHEN THIS PERSON LAST LOOKED AT WHERE THEIR OWN CODE HAS BEEN USED.
    #:
    #: Four digits typed at a counter can be read over a shoulder, and a
    #: watched code cannot be disproved: the trail becomes CONFIDENTLY wrong
    #: rather than absent, which is worse than no trail at all. The only
    #: person who can tell a real entry from a stolen one is whoever the code
    #: belongs to, and they can only do it if they are shown where and when
    #: it was used.
    #:
    #: So this marks what they have already seen, and the notice shows what
    #: has happened since. Null means they have never looked, and the notice
    #: then offers the most recent few rather than every act of their career.
    #:
    #: On the user rather than in a settings bag because it is read on every
    #: confirmation and written when somebody dismisses the notice, and
    #: because it is a fact about a person rather than a preference.
    code_uses_seen_at = Column(DateTime, nullable=True)

    #: HOW MANY TIMES THIS PERSON HAS STOOD DOWN. The revocation a signed
    #: token cannot otherwise have.
    #:
    #: A confirmation at the counter is a signed token (`at_the_counter`), and
    #: a signature cannot be withdrawn - which meant that until this existed,
    #: somebody who named themselves at a till and then went home stayed the
    #: recorded actor there until the backstop ran out. Twenty minutes is a
    #: short window and it is still a window in which the trail names the
    #: wrong person, on a machine they are not standing at.
    #:
    #: So the number is signed into the token and compared against this
    #: column on every use. Signing out, or pressing "that is not me", bumps
    #: it, and every token naming that person dies at once - on this machine
    #: and on any other, which a cleared browser header cannot do.
    #:
    #: An integer rather than a timestamp on purpose: two stand-downs inside
    #: one clock tick are two distinct events, and a token issued in the same
    #: second as a stand-down must lose rather than tie.
    actor_epoch = Column(Integer, nullable=False, default=0)
    # A demo account, and when it stops working.
    #
    # Kept on the user rather than only in the token because a token is a copy:
    # once issued it says what it said, and a demo that could be extended by
    # holding on to an old one is not a demo. Every request re-reads this, so
    # revoking a demo early is a single UPDATE.
    #: Operates the platform, not a pharmacy.
    #:
    #: Deliberately a flag and not a role. `admin` already means "runs this
    #: pharmacy" and is held by a customer; whoever sells the system to them is
    #: a different kind of person entirely, and conflating the two would let any
    #: customer's administrator create tenants and move users between them —
    #: which is the whole tenancy undone from inside.
    is_platform_admin = Column(Boolean, default=False, index=True)
    is_demo = Column(Boolean, default=False)
    demo_expires_at = Column(DateTime, nullable=True)

    # ---- which shop this person works in --------------------------------
    #
    # Staff belong to a branch. The dispenser at Avondale counts Avondale's
    # stock, rings up Avondale's sales and cashes up Avondale's till, and the
    # Borrowdale figures are not a thing she should be reading, correcting, or
    # accidentally posting against.
    #
    # Without this the product has one shop's worth of thinking in a group's
    # worth of data: everybody signs in and sees every branch, so the stock
    # figure on the screen is the group's, the takings are the group's, and the
    # only way to know which shop a number belongs to is to remember. A group
    # with four branches then trains four teams to ignore three quarters of
    # every screen.
    #
    #: The shop they work in. NULL means nobody has said, and is read as "every
    #: branch" rather than "no branch" — every user in the system predates this
    #: column, and a scoping rule that empties the product on the morning it
    #: ships is one that gets turned off by lunchtime. Assigning a branch is
    #: what switches the narrowing on for that person.
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=True,
                       index=True)
    #: Sees the whole group regardless of the above: the owner, the group
    #: pharmacist, head office. Held separately from `role` because "how much
    #: may they do" and "how far can they see" are different questions, and a
    #: bookkeeper who must reconcile all four branches needs the second without
    #: the first.
    all_branches = Column(Boolean, default=False, index=True)

    branch = relationship("Branch", foreign_keys=[branch_id])


class UserBranch(Base, TenantMixin):
    """A branch somebody may work in besides their own.

    The relief pharmacist covers Avondale on Mondays and Borrowdale on
    Thursdays. The area manager has three shops. Neither is a transfer, and
    neither is "all branches" — modelling them with the only two tools a single
    `branch_id` offers means either giving that person the whole group or
    moving them every week, and the second is what people actually do until
    they give up and do the first.
    """
    __tablename__ = "user_branches"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False,
                     index=True)
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=False,
                       index=True)
    #: Ends on its own, for a locum's cover. NULL is standing.
    until = Column(Date, nullable=True, index=True)
    reason = Column(String(200), default="")
    added_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    added_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", foreign_keys=[user_id])
    branch = relationship("Branch", foreign_keys=[branch_id])
    added_by = relationship("User", foreign_keys=[added_by_id])

    __table_args__ = (
        UniqueConstraint("user_id", "branch_id", name="uq_user_branch"),
    )


class RolePermission(Base, TenantMixin):
    """What a role may do in THIS pharmacy.

    `permissions.CAPABILITIES` carries a sensible default for each role, and a
    default is all it can be. Pharmacies genuinely differ: one lets any cashier
    take a return because the shop is small and the owner is always there;
    another lets nobody but a manager touch one because it had a problem two
    years ago and now it does not. Both are right about their own shop.

    Without a way to say so, the second pharmacy is fine and the first has to
    grant "take a return" to eleven people by name, one at a time, and again
    for every new starter. What actually happens is that the eleven people are
    made managers, and the role column stops meaning anything.

    So this is the role default, per pharmacy, editable. The per-person grants
    in `UserPermission` still sit on top of it and a denial still beats
    everything — this moves the floor, not the ceiling.

    A missing row means "use the built-in default", which is deliberate: it
    keeps a pharmacy that has never opened the screen behaving exactly as it
    did, and it means a capability added in a later version arrives with its
    default rather than switched off for everybody.
    """
    __tablename__ = "role_permissions"

    id = Column(Integer, primary_key=True)
    role = Column(String(20), nullable=False, index=True)
    #: See services.permissions.CAPABILITIES.
    capability = Column(String(60), nullable=False, index=True)
    allowed = Column(Boolean, default=False)
    set_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    set_at = Column(DateTime, default=datetime.utcnow)

    set_by = relationship("User", foreign_keys=[set_by_id])

    __table_args__ = (
        UniqueConstraint("pharmacy_id", "role", "capability",
                         name="uq_role_capability_per_pharmacy"),
    )


class StaffTransfer(Base, TenantMixin):
    """A move from one branch to another, kept.

    "Unless transferred" is the ordinary case, not an exception: staff move
    between shops for cover, for promotion, and because somebody left. What
    matters afterwards is not where they are now, which the user row already
    says, but where they were in March, when the stock went missing.

    Overwriting `branch_id` answers the first question and destroys the second.
    A branch that cannot say who was working in it on a given day cannot
    investigate anything, and the controlled register is signed by people whose
    branch at the time is exactly what an inspector asks about.
    """
    __tablename__ = "staff_transfers"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False,
                     index=True)
    #: NULL where somebody is being placed for the first time.
    from_branch_id = Column(Integer, ForeignKey("branches.id"), nullable=True)
    to_branch_id = Column(Integer, ForeignKey("branches.id"), nullable=True)
    moved_on = Column(Date, default=date.today, index=True)
    reason = Column(String(300), default="")
    moved_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", foreign_keys=[user_id])
    from_branch = relationship("Branch", foreign_keys=[from_branch_id])
    to_branch = relationship("Branch", foreign_keys=[to_branch_id])
    moved_by = relationship("User", foreign_keys=[moved_by_id])


class PayOffice(Base):
    """Who actually settles a claim.

    Several schemes are administered, and paid, by one office, so claims are
    batched and reconciled per pay office rather than per scheme. This is the
    unit an administrator sends a claim batch to.
    """
    __tablename__ = "pay_offices"
    id = Column(Integer, primary_key=True)
    code = Column(String(20), unique=True, nullable=False, index=True)
    name = Column(String(160), nullable=False)
    submission = Column(String(20), default="manual")   # manual | realtime
    contact = Column(String(160), default="")
    phone = Column(String(30), default="")
    email = Column(String(160), default="")
    active = Column(Boolean, default=True)

    schemes = relationship("MedicalAid", back_populates="pay_office")


class FeeModel(Base):
    """How a dispensed price is built from the base price.

    Medicine pricing is regulated and derived, never typed: a base price (the
    single exit price) plus a professional fee that steps by price band. The
    bands are data because they are set by regulation and change — hard-coding
    a percentage would make every fee revision a code release.
    """
    __tablename__ = "fee_models"
    id = Column(Integer, primary_key=True)
    code = Column(String(30), unique=True, nullable=False, index=True)
    name = Column(String(160), nullable=False)
    basis = Column(String(20), default="sep")     # sep | cost | list
    vat_on_fee = Column(Boolean, default=True)
    # Cap the medicine portion at the reference price for the molecule where the
    # scheme applies one (maximum medical aid price).
    apply_mmap = Column(Boolean, default=False)
    notes = Column(Text, default="")
    active = Column(Boolean, default=True)

    tiers = relationship("FeeTier", back_populates="fee_model",
                         cascade="all, delete-orphan",
                         order_by="FeeTier.up_to.is_(None), FeeTier.up_to")


class FeeTier(Base):
    """One price band of a fee model. `up_to` NULL means the open-ended top band."""
    __tablename__ = "fee_tiers"
    id = Column(Integer, primary_key=True)
    fee_model_id = Column(Integer, ForeignKey("fee_models.id"), nullable=False, index=True)
    up_to = Column(Float, nullable=True)
    percentage = Column(Float, default=0.0)
    fixed_fee = Column(Float, default=0.0)
    min_fee = Column(Float, default=0.0)
    max_fee = Column(Float, nullable=True)

    fee_model = relationship("FeeModel", back_populates="tiers")


class Funder(Base):
    """A medical aid funder as the clearinghouse sees it.

    `switch_id` is the routing decision: the same unified payload goes to a
    different platform, and a different wire format, depending on it.
    """
    __tablename__ = "funders"
    id = Column(Integer, primary_key=True)
    funder_id = Column(String(40), unique=True, nullable=False, index=True)  # CIMAS_ZW
    name = Column(String(160), nullable=False)
    switch_id = Column(String(40), default="SIMULATOR")   # HEALTH_263 | MEDISWITCH | DIRECT
    medical_aid_id = Column(Integer, ForeignKey("medical_aids.id"), nullable=True)
    currency_code = Column(String(5), default="USD")
    realtime = Column(Boolean, default=True)
    # Funders on a biometric switch will not adjudicate for an unverified member,
    # so the gateway refuses the claim here rather than after a round trip.
    biometric_required = Column(Boolean, default=False)

    #: Whether this funder accepts NH263's documented biometric override.
    #:
    #: A DIFFERENT FACT FROM `biometric_required` ABOVE, AND CONFLATING THE
    #: TWO BLOCKS THE COUNTER. That one means "will not adjudicate without a
    #: print", and `gateway.validate_biometric` refuses the dispensing until
    #: one is taken. This one means "will not adjudicate WITH an override",
    #: and the answer to it is to send the claim with no biometric object at
    #: all - their 6.3 linking mode. For a member the funder has never
    #: enrolled there is no print to take, so treating the second as the first
    #: would refuse the dispensing instead of sending the claim their own
    #: refusal asked for.
    #:
    #: First Mutual Health, code 143, 25 October 2026: "Biometric overrides
    #: not allowed, please resubmit without selecting an override" - a claim
    #: whose medicine, member, money and provider they had all accepted.
    #: Generation Health answer NX1222 to the same override and allow it.
    #:
    #: True until the funder's own refusal sets it false, rather than by
    #: hand: nobody can keep this right across sixty-one funds. See
    #: `claim_switch.learn_their_override_rule`.
    #:
    #: AND IT IS NOT PERMISSION. "Nothing was refused" is not the same fact as
    #: "something was allowed", so this column alone no longer puts an
    #: override on a claim; `override_enabled` below has to say yes too.
    accepts_override = Column(Boolean, default=True)

    #: Whether this funder has enabled that override FOR THIS PHARMACY.
    #:
    #: FALSE UNTIL A FUNDER HAS ALLOWED ONE, which is their own instruction
    #: about the token. 6.3.2: "WRKFW - Workflow due to retrospective
    #: billing. Must not be allowed by default and should only be enabled for
    #: specific providers." Every print-less claim this product filed carried
    #: it, which is precisely the default that sentence forbids, and the
    #: funders that enforce it refused claims they had otherwise accepted.
    #:
    #: Learned from their own words, like the flag above: a funder that
    #: answers NX1222 to a claim which actually carried the override has
    #: allowed one here. Nothing else is read as permission - NX1222 on a
    #: claim that carried none is about their linking rule, not about us, so
    #: `nexus_claim.carried_the_bypass` gates it.
    #:
    #: THE ROW IS SHARED, SO THIS IS PER DEPLOYMENT AND NOT PER BRANCH.
    #: `Funder` carries no pharmacy, so "enabled here" means enabled for the
    #: provider number this deployment files claims under. A second claiming
    #: provider on the same database would need this fact held against the
    #: pharmacy rather than against the fund.
    override_enabled = Column(Boolean, default=False)

    #: Whether this funder refuses a claim that carries no diagnosis.
    #:
    #: FALSE UNTIL A FUNDER HAS SAID SO, because silence is not a
    #: requirement and no funder speaks for another. BonVie Medical Aid
    #: Scheme refused two claims whole on 25 October 2026 - "Diagnosis is
    #: required for each service item" - having accepted the member, the
    #: provider, the print and every NAPPI code on them. Once that is
    #: written down here, `claim_switch.a_line_has_no_diagnosis` holds the
    #: next such claim at the counter instead of sending it to the same
    #: refusal. Set from their own answer by `learn_their_diagnosis_rule`.
    requires_diagnosis = Column(Boolean, default=False)

    #: The linking window this funder has approved, in hours.
    #:
    #: Their 6.3.3 is conditional: the claim may be sent with no biometric
    #: object "if the funder has approved the 12/24/36 Hour Linking Rule", and
    #: it links to a verification received inside that window. Three windows,
    #: per funder, and the approval is paperwork this product cannot see - so
    #: it is recorded rather than assumed. Zero means no approved rule, and
    #: then a verification does not stand in for a print.
    #:
    #: ZERO IS THE DEFAULT, HAVING BEEN 24. The column defaulted to 24 and
    #: nothing ever wrote to it, so all sixty-nine active routes recorded an
    #: approval no funder has given - the assumption the sentence above says
    #: this column exists to avoid. First Mutual then proved it wrong in their
    #: own words: CLM261000058 went up forty-six seconds after a verification
    #: they had answered "Biometric matched to beneficiary", and came back
    #: NX1233, "no matching biometric verification on record". Their platform
    #: does not link, whatever their 6.3.3 allows a funder to approve.
    #:
    #: So a funder links only where somebody records that it may. Asking for
    #: the print again is the cost of being wrong this way round; a claim
    #: refused for the want of one is the cost of the other.
    linking_hours = Column(Integer, default=0)
    active = Column(Boolean, default=True)

    # WHAT THE SWITCH CALLS THIS FUND. THREE CODES, AND THEY ARE NOT THE SAME.
    #
    # A switch does not know a fund by its name or by `funder_id`, which is
    # ours. NH263's register gives each of its sixty-eight funds three separate
    # codes and they are used in different places:
    #
    #   switch_funder_code      the administrator, shared by all its funds
    #                           (Alliance Health is AHA for four of them)
    #   switch_submission_code  the submission route for this one fund
    #   switch_fund_code        the fund itself, and what a claim carries as
    #                           its destinationCode
    #
    # Named for the switch rather than for NH263 because `switch_id` already
    # says whose dialect these are in, and Mediswitch will have its own codes
    # for the same funds. A funder routes to one switch, so one set of three
    # columns serves either.
    #
    # THE SAME SCHEME IN TWO CURRENCIES IS TWO FUNDS HERE, which is not a
    # modelling choice but theirs: Cimas USD and Cimas MAIN carry different
    # codes, claim separately and settle separately. `currency_code` above is
    # what tells them apart.
    switch_funder_code = Column(String(20), default="")
    switch_submission_code = Column(String(20), default="")
    switch_fund_code = Column(String(20), default="")

    medical_aid = relationship("MedicalAid")


class Tariff(Base):
    """AHFoZ global tariff book entry for a financial year.

    A price outside the negotiated band is rejected before it reaches a switch —
    a downstream rejection costs a round trip and a resubmission.
    """
    __tablename__ = "tariffs"
    id = Column(Integer, primary_key=True)
    tariff_code = Column(String(20), nullable=False, index=True)
    description = Column(String(300), nullable=False)
    financial_year = Column(Integer, nullable=False, index=True)
    currency_code = Column(String(5), default="USD")
    unit_price = Column(Float, default=0.0)
    # Prices are negotiated bands, not fixed points.
    min_price = Column(Float, default=0.0)
    max_price = Column(Float, default=0.0)
    practice_type = Column(String(80), default="")
    active = Column(Boolean, default=True)


class BiometricVerification(Base, TenantMixin):
    """That a print was matched, when, and for whom. Never the print itself.

    WHAT THIS IS FOR, WHICH IS NOT AUDIT. `GatewayTransaction` already keeps
    every call for dispute. This exists because NH263's section 6.3 gives a
    claim three ways to satisfy their biometric requirement, and one of them -
    BioLink - is "a verification received within the last 12/24/36 hours". A
    claim can travel with no biometric object at all if one of those exists,
    and without somewhere to look it up, every dispensing re-verifies a member
    who was verified ten minutes ago at the same counter.

    So this is the index that question is answered from: membership, suffix and
    funder, with the moment it happened.

    THE TEMPLATE IS NOT HERE AND WILL NOT BE. A fingerprint is biometric
    personal data under the Cyber and Data Protection Act, the matching happens
    in the funder's vault and not on this machine, and a pharmacy that stored
    one would be keeping the one thing in this exchange worth stealing. What is
    kept is that a match happened, which is a fact about an event rather than
    about a body.

    THE WINDOW IS THE FUNDER'S TO SET. Their 6.3 lists 12, 24 and 36 hours and
    says the rule applies where the funder has approved it. Nothing here
    assumes approval; `biometric_mode` reads the window from one place and the
    sentence it produces says what it is relying on.
    """
    __tablename__ = "biometric_verifications"
    id = Column(Integer, primary_key=True)
    #: Where there is one. A verification is about a membership, and a
    #: membership can be presented by somebody with no patient record yet.
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=True, index=True)
    member_number = Column(String(40), default="", index=True)
    dependant_suffix = Column(String(4), default="00")
    #: Whose vault answered. A verification with one funder is not evidence to
    #: another, so the link is only ever followed within the same one.
    funder_id = Column(String(40), default="", index=True)
    fund_code = Column(String(20), default="")
    verified_at = Column(DateTime, default=datetime.utcnow, index=True)
    #: Our own reference for the call, so this row and the audit row that
    #: carries their whole answer can be put side by side.
    transaction_id = Column(String(40), default="", index=True)
    #: Theirs, where they gave one. Their own sample returns null for it even
    #: on a success, so it is recorded when present and never relied upon.
    match_score = Column(Float, nullable=True)
    finger = Column(String(20), default="")


class GatewayTransaction(Base, TenantMixin):
    """Every call through the gateway, kept for dispute and audit.

    A funder query six months later is answered from here, not from memory.
    """
    __tablename__ = "gateway_transactions"
    id = Column(Integer, primary_key=True)
    transaction_id = Column(String(40), unique=True, nullable=False, index=True)
    kind = Column(String(20), default="claim")        # eligibility | claim
    funder_id = Column(String(40), default="", index=True)
    switch_id = Column(String(40), default="")
    status = Column(String(30), default="")           # PROCESSED | REJECTED | ERROR
    error_code = Column(String(40), default="")
    http_status = Column(Integer, default=200)
    amount_claimed = Column(Float, default=0.0)
    amount_approved = Column(Float, default=0.0)
    switch_reference = Column(String(60), default="")
    funder_reference = Column(String(60), default="")
    request_json = Column(Text, default="")
    response_json = Column(Text, default="")
    duration_ms = Column(Integer, default=0)
    #: Whether this call went out marked as a test.
    #:
    #: NH263 carry one character on every call - section 2.2 field 11, "Y if
    #: sending request to Test environment, N if sending directly to Prod" -
    #: and there is one set of URLs, so that character is the whole difference
    #: between a rehearsal and a claim. A claim marked as a test is accepted,
    #: answered with a transaction number, and never paid.
    #:
    #: WRITTEN DOWN RATHER THAN WORKED OUT LATER. The indicator comes from a
    #: deployment setting that changes, so a claim filed as a rehearsal last
    #: week would read as real the day the setting is turned off. Nothing in
    #: the row would say otherwise, and the pharmacy would be chasing money
    #: for claims nobody was ever going to pay.
    #:
    #: True by default, and for everything raised before this column existed,
    #: because nothing had been filed for real up to that point. It is the
    #: safe way round: a real claim mistaken for a rehearsal understates, and
    #: a rehearsal mistaken for a real claim has a pharmacy expecting money.
    filed_as_test = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


class SwitchDocument(Base, TenantMixin):
    """A supporting document a switch is owed, and by when.

    WHY A QUEUE AND NOT A FUNCTION CALL

    NH263 give a provider one hour from submitting a claim to upload the
    prescription behind it. Miss the hour and they reverse the claim
    automatically and tell nobody: the medicine has gone out, the receivable is
    on the books, and the funder owes nothing. It surfaces weeks later as an
    unexplained shortfall, by which time the script is in a box.

    An upload that is simply attempted once would therefore fail in the worst
    available way — silently, after the money was counted. So the obligation is
    written down with its deadline before anything is sent, the attempt is
    retried while the hour lasts, and a row still waiting when the hour is up
    says so in words instead of looking sent.

    WHY THE BYTES ARE HERE AND THEN NOT

    The document that is sent has to be the document that was meant, so it is
    held rather than re-rendered at upload time: a claim copy rebuilt an hour
    later from a changed shelf price is a different document, and re-rendering
    is also one more thing that can fail inside the hour.

    Once the switch has it, `content` is dropped and the digest stays. The
    digest is what answers the only question anybody asks later — "you say you
    sent the prescription, prove it" — and keeping megabytes of PDF per claim
    to say the same thing would grow this table without end.
    """
    __tablename__ = "switch_documents"
    id = Column(Integer, primary_key=True)
    switch_id = Column(String(40), default="", index=True)
    #: Our own reference for the claim this belongs to, as the gateway issued it.
    transaction_id = Column(String(40), default="", index=True)
    #: The claim row where there is one. There is not always: the gateway can
    #: be called for a claim this product did not raise.
    claim_id = Column(Integer, ForeignKey("claims.id"), nullable=True, index=True)
    #: THEIRS. What the document is filed against at the far end, and the one
    #: field without which an upload cannot be addressed at all.
    claim_number = Column(String(40), default="", index=True)
    funder_code = Column(String(40), default="")
    provider_number = Column(String(40), default="")
    member_number = Column(String(40), default="")
    dependant_suffix = Column(String(4), default="00")

    #: Their vocabulary: SUPPORTING, ORIGPAPPRS and the rest.
    document_type = Column(String(20), default="SUPPORTING")
    file_name = Column(String(80), default="")
    mime_type = Column(String(40), default="")
    byte_count = Column(Integer, default=0)
    #: Ours, of what was sent.
    sha256 = Column(String(64), default="")
    #: Dropped once the switch has it. See the note above.
    content = Column(LargeBinary, nullable=True)

    #: waiting | uploaded | missed | unsendable
    #:
    #: `unsendable` is the one that saves an hour: a file that is neither a PDF
    #: nor a JPEG, or is too large, is refused here and now rather than
    #: attempted every five minutes until the window shuts.
    state = Column(String(12), default="waiting", index=True)
    #: When the switch stops accepting it. Nothing about this is ours to set
    #: past the moment the claim was submitted.
    due_at = Column(DateTime, nullable=True, index=True)
    attempts = Column(Integer, default=0)
    last_attempt_at = Column(DateTime, nullable=True)
    last_error = Column(Text, default="")

    uploaded_at = Column(DateTime, nullable=True)
    #: Theirs: where they put it, and their digest of what they stored.
    storage_key = Column(String(255), default="")
    their_sha256 = Column(String(64), default="")
    #: What they said about it, virus scan and all, for a later dispute.
    said = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


class ScriptDocument(Base, TenantMixin):
    """A scan or a photograph of the paper behind a dispensing.

    WHAT IT IS

    A prescription arrives in a Zimbabwean pharmacy on paper, in a patient's
    hand. Everything this product knows about it afterwards was typed in by a
    dispenser, and the paper goes in a box. When a funder queries a claim
    eighteen months later - and a funder with a shortfall to argue always
    does - the question is not what the system says was prescribed; it is to
    see the doctor's own writing. The box is in a storeroom, filed by nothing
    anybody can search.

    So the paper is photographed at the counter and kept here against the
    script, where the claim that was built from it can be found beside it.

    ANY FILE AT ALL

    A pharmacy photographs with the phone in its pocket, scans to PDF on the
    office machine, and is sent authorisations as whatever the funder's office
    produced that morning. Refusing a file for its type would mean the paper
    does not get uploaded at all, which is the state this is here to end. What
    the switch itself will accept is a narrower list, and that is checked when
    a document is sent rather than when it is taken in: a document the funder
    will not take is still the document that answers the query.

    WHY THE BYTES ARE ON THE ROW

    The same reason the compliance certificates are: a pharmacy running one
    machine in a back office has no object store, and a path into a filesystem
    is a broken link the first time somebody restores a backup onto a different
    box. These are kept, and not dropped the way `SwitchDocument.content` is -
    that one is a copy held long enough to prove what was sent, this one is
    the pharmacy's own record of what it was handed.
    """
    __tablename__ = "script_documents"

    id = Column(Integer, primary_key=True)
    #: The script this is the paper for. Nullable because a photograph is
    #: sometimes taken before anybody knows which script it belongs to - an
    #: authorisation faxed ahead of the patient, a page of a repeat book - and
    #: a document that cannot be filed until it is identified is a document
    #: that stays on somebody's phone.
    prescription_id = Column(Integer, ForeignKey("prescriptions.id"),
                             nullable=True, index=True)
    #: Who it is about, which is known even when the script is not.
    patient_id = Column(Integer, ForeignKey("patients.id"),
                        nullable=True, index=True)
    #: prescription | authorisation | identity | other. Free text for the same
    #: reason the compliance kinds are: a pharmacy will be handed something
    #: nobody anticipated and should not have to wait for a release to file it.
    kind = Column(String(20), default="prescription", index=True)
    file_name = Column(String(200), default="")
    mime_type = Column(String(80), default="")
    byte_count = Column(Integer, default=0)
    #: Ours, of what was taken in. What answers "is this the same file you
    #: sent the funder" without comparing two megabytes by eye.
    sha256 = Column(String(64), default="")
    content = Column(LargeBinary, nullable=True)
    #: What the person who uploaded it says it is.
    note = Column(String(300), default="")
    uploaded_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

    links = relationship("ClaimDocumentLink", back_populates="document",
                         cascade="all, delete-orphan")


class ClaimDocumentLink(Base, TenantMixin):
    """One document, filed against one claim, by one person, at one time.

    WHY A TABLE AND NOT A COLUMN

    One photograph of one script backs every claim raised off it, which on a
    six month repeat is six claims. The funder wants the paper against each of
    them, and the pharmacy should photograph it once.

    WHY IT IS KEPT AFTER THE UPLOAD

    This is the linking history, and it is read in an argument: who linked the
    prescription to the claim the funder says has none, and when. The upload's
    own fate - queued, sent, refused by the virus scanner, missed inside the
    hour - belongs to `SwitchDocument` and is pointed at from here rather than
    copied, so the two cannot disagree about whether the funder has it.
    """
    __tablename__ = "claim_document_links"

    id = Column(Integer, primary_key=True)
    document_id = Column(Integer, ForeignKey("script_documents.id"),
                         nullable=False, index=True)
    claim_id = Column(Integer, ForeignKey("claims.id"), nullable=False,
                      index=True)
    #: The upload this link asked for, where the claim went to a switch at
    #: all. A claim adjudicated in the dispensary has none, and the link is
    #: still worth having: it is the pharmacy's own filing.
    switch_document_id = Column(Integer, ForeignKey("switch_documents.id"),
                                nullable=True, index=True)
    linked_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    #: Why it was unlinked, where it was. Nothing is deleted: a document that
    #: was linked to the wrong claim and taken off again is exactly the thing
    #: somebody asks about later.
    removed_at = Column(DateTime, nullable=True)
    removed_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    removed_reason = Column(String(200), default="")

    document = relationship("ScriptDocument", back_populates="links")


class Mixture(Base, TenantMixin):
    """An extemporaneous preparation: a recipe made up in the dispensary.

    A compound is not a product on a shelf: it is assembled from ingredients at
    the moment it is needed. Two consequences drive the design. Its cost is the
    sum of what went into it plus the labour, and **its schedule is the highest
    schedule of any ingredient** — a cream containing a controlled substance is
    dispensed under controlled rules, not as a cream.
    """
    __tablename__ = "mixtures"
    id = Column(Integer, primary_key=True)
    code = Column(String(30), nullable=False, index=True)
    name = Column(String(200), nullable=False)
    form = Column(String(40), default="mixture")   # mixture | ointment | cream | capsules
    yield_quantity = Column(Float, default=1.0)    # how much one preparation makes
    yield_unit = Column(String(20), default="ml")
    # HOW ITS PERCENTAGES ARE MEASURED: w/w, w/v or v/v. One per cent is 1g in
    # 100g of a cream and 1g in 100ml of a solution, so a preparation that does
    # not say which cannot have its strengths worked out at all. Nullable
    # because the mixtures already on file predate the column and must be
    # answered for deliberately rather than defaulted into a wrong one.
    basis = Column(String(8), nullable=True)
    # WHERE IT GOES, which is a different question from what it is. The same
    # solution is an ordinary bench job for the mouth and a licensed-unit job
    # for the eye, so sterility follows this and never the form. Indexed
    # because the history screen filters on it.
    route = Column(String(20), nullable=True, index=True)
    compounding_fee = Column(Float, default=0.0)
    shelf_life_days = Column(Integer, default=30)
    method = Column(Text, default="")              # how to make it up
    directions = Column(Text, default="")          # what goes on the label
    active = Column(Boolean, default=True)

    ingredients = relationship("MixtureIngredient", back_populates="mixture",
                               cascade="all, delete-orphan")


class MixtureIngredient(Base, TenantMixin):
    """One component of a recipe, drawn from ordinary stock when prepared."""
    __tablename__ = "mixture_ingredients"
    id = Column(Integer, primary_key=True)
    mixture_id = Column(Integer, ForeignKey("mixtures.id"), nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    quantity = Column(Float, default=1.0)
    unit = Column(String(20), default="ml")
    note = Column(String(200), default="")

    # ---- what the prescription actually said -------------------------------
    #
    # A compounded preparation is prescribed as a strength, not as a weight:
    # "hydrocortisone 1% cream, make 50g" is the instruction, and 0.5g is what
    # somebody works out from it. Holding only the 0.5 threw away the thing the
    # prescriber wrote, so the same formula could not be made up at another
    # batch size without doing the sum backwards first.
    percent = Column(Float, nullable=True)
    #: This line is the base, taking up whatever the actives leave.
    qs = Column(Boolean, default=False)
    #: What the arithmetic produced, kept even where it was overruled. A
    #: quantity somebody chose and a quantity a machine worked out look
    #: identical on a shelf, and only one of them is a decision.
    calculated_quantity = Column(Float, nullable=True)

    mixture = relationship("Mixture", back_populates="ingredients")
    product = relationship("Product")


class Formulary(Base):
    """A scheme's list of what it will pay for.

    `default_rule` decides what happens to a product with no explicit entry:
    an open formulary pays unless told otherwise, a closed one pays only what is
    listed. Getting this backwards is the difference between over-claiming and
    rejecting everything.
    """
    __tablename__ = "formularies"
    id = Column(Integer, primary_key=True)
    code = Column(String(30), unique=True, nullable=False, index=True)
    name = Column(String(160), nullable=False)
    default_rule = Column(String(20), default="covered")   # covered | excluded
    active = Column(Boolean, default=True)
    notes = Column(Text, default="")

    entries = relationship("FormularyEntry", back_populates="formulary",
                           cascade="all, delete-orphan")


class FormularyEntry(Base):
    """One product's standing on a formulary."""
    __tablename__ = "formulary_entries"
    id = Column(Integer, primary_key=True)
    formulary_id = Column(Integer, ForeignKey("formularies.id"), nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    # covered      — paid in full at the scheme's fee model
    # reference    — paid up to a reference price, patient pays the difference
    # authorisation— paid only against an authorisation number
    # excluded     — the scheme will not pay for this at all
    status = Column(String(20), default="covered")
    reference_price = Column(Float, default=0.0)
    max_quantity = Column(Integer, default=0)      # 0 = no limit, per dispensing
    requires_authorisation = Column(Boolean, default=False)
    note = Column(String(300), default="")

    formulary = relationship("Formulary", back_populates="entries")
    product = relationship("Product")


class DrugCode(Base):
    """The national drug code book, as the funders publish it.

    A claim line is adjudicated on this code. The funder matches the code and
    not the name, so a line carrying the wrong one is paid for the wrong
    medicine and a line carrying none is not paid at all.

    WHAT WE FOUND WHEN WE READ THEIR LISTS SIDE BY SIDE

    Nine funders published nine spreadsheets, which looks like nine code
    systems and is not. Of the 3,234 medicines named by more than one of them,
    2,820 carry THE SAME CODE at every funder: it is one national book - what
    Alliance Health's own file calls the "H263 Code" beside its own column of
    the same numbers unpadded. So this table holds the book once, and
    `SchemeProductCode` holds only the places a funder genuinely differs.

    SIX DIGITS, ZERO-PADDED, ALWAYS

    Their files disagree about the padding and only the padding: Alliance
    writes 000127 and BonVie writes 127 for the same medicine, because Excel
    reads a code as a number and eats the leading zeros. The padded form is the
    real one - `services/scheme_codes.nappi_shaped` refuses anything shorter
    than six digits, and Alliance Health rejected a live claim on 18 October
    2026 with "A21 Drug/Tariff code/ICD not found" against a four-digit code.
    So the padding is applied on the way in, here, once, rather than left for
    every reader to remember.

    WHY THE DESCRIPTION IS PART OF THE KEY

    Because one code carries several descriptions across their files - the
    brand at one funder and the molecule at another, and both truncated to
    twenty-eight characters by whatever produced the sheet. All of them are
    kept, because matching a shelf label against the book succeeds on whichever
    spelling happens to be closer, and throwing eight of nine away would throw
    away the one that would have matched.

    WHAT THIS TABLE IS NOT

    It is not a mapping to the pharmacy's own catalogue. Matching 16,457 shelf
    lines to 20,344 published descriptions by text cannot be done safely
    without a person: measured here, it put "1ML SYRINGE PROCEDURE" against a
    box of needles and proposed a different code for a medicine that already
    had a valid one. A wrong code is worse than a missing one and does not look
    worse, so this is the book to search and to propose from, and the writing
    of a code against a medicine stays a decision somebody makes.
    """
    __tablename__ = "drug_codes"
    __table_args__ = (
        UniqueConstraint("country", "code", "description",
                         name="uq_drug_code_description"),
    )
    id = Column(Integer, primary_key=True)
    #: The book is national. Zimbabwe's is NH263's; South Africa's is not this.
    country = Column(String(2), default="ZW", index=True)
    #: Six digits, zero-padded. See the note above - this is not optional.
    code = Column(String(12), nullable=False, index=True)
    description = Column(String(220), nullable=False)
    #: The description reduced to the words that say WHICH medicine, for
    #: matching against a shelf label. Indexed because that is the only
    #: question ever asked of it.
    match_key = Column(String(220), default="", index=True)
    #: The dose figures in the description, comparable: "20mg", "10mg 1000mg".
    #: Held beside the name because a combination is written in either order
    #: and the strength is what tells two codes for one molecule apart.
    strengths = Column(String(120), default="")
    #: Which funders publish this code UNDER THIS DESCRIPTION, comma-joined.
    #:
    #: Per row and not per code, because the row is per (code, description) and
    #: the funders describe one code differently: 007313 is "ACCUMAX CO (
    #: QUINAPRIL/ HCT 10/12.5 MG" at BonVie and "ACCUMAX CO QUINAPRIL HCT TABS
    #: 10/12.5" at Alliance, so it is two rows with one funder each. Asking a
    #: single row who publishes a code therefore gets a partial answer - which
    #: is why `services/code_proposals.describe` unions the rows for a code
    #: before answering, and why anything showing "will First Mutual recognise
    #: this" has to go through that rather than read this column.
    listed_by = Column(String(200), default="", index=True)
    #: Where the file came from and when, so a pharmacy can see which edition
    #: it is working from. These change annually.
    source = Column(String(120), default="")
    loaded_at = Column(DateTime, default=datetime.utcnow)
    #: Withdrawn from a later edition. Kept, never deleted: a claim filed last
    #: year under a code that has since gone still has to be explainable.
    active = Column(Boolean, default=True, index=True)


class DiagnosisCode(Base):
    """ICD-10. A claim line without one is rejected by the scheme."""
    __tablename__ = "diagnosis_codes"
    id = Column(Integer, primary_key=True)
    code = Column(String(12), unique=True, nullable=False, index=True)
    description = Column(String(300), nullable=False)
    chapter = Column(String(160), default="")
    # Some codes may not be used as the primary reason for a claim.
    valid_primary = Column(Boolean, default=True)
    active = Column(Boolean, default=True)


class MedicalAid(Base):
    __tablename__ = "medical_aids"
    id = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=False)
    scheme_code = Column(String(20), nullable=False)
    phone = Column(String(30), default="")

    #: The society this row belongs to, so a counter picks a medical aid and
    #: not a currency. Thirty-eight rows in the live register are about
    #: fourteen societies - "Cimas Usd Manual", "Cimas Zwl Manual", "Cimas
    #: Usd Biometric" and "Cimas Main Biometric" are one aid in four
    #: costumes - and the dispenser was being made to choose between them
    #: with no way of knowing which the claim would go to.
    #:
    #: SEEDED, SHOWN AND CORRECTABLE, never derived on the fly. No rule is
    #: right: by name, "Fmh Usd Manual" misses First Mutual Health; by
    #: administrator, Alliance and Northern merge because they share AHA.
    #: Blank means ungrouped, and an ungrouped row still shows on its own -
    #: Cellmed, Northern, Maisha and Masca exist here only as variants.
    society = Column(String(120), default="", index=True)

    pay_office_id = Column(Integer, ForeignKey("pay_offices.id"), nullable=True, index=True)
    fee_model_id = Column(Integer, ForeignKey("fee_models.id"), nullable=True)
    formulary_id = Column(Integer, ForeignKey("formularies.id"), nullable=True)
    # Schemes are commonly offered in more than one currency; each variant
    # claims separately and settles separately.
    currency_code = Column(String(5), default="")
    biometric_required = Column(Boolean, default=False)
    realtime = Column(Boolean, default=False)
    # Patient levy: a fixed amount or a percentage of the claim, whichever the
    # scheme uses. Both may be zero.
    levy_fixed = Column(Float, default=0.0)
    levy_percent = Column(Float, default=0.0)
    discount_percent = Column(Float, default=0.0)   # scheme discount off the claim
    extra_markup_percent = Column(Float, default=0.0)
    # How much unsettled claim value the pharmacy is willing to carry for this
    # scheme. Zero means no limit has been set, not a limit of nothing — a
    # scheme with no agreed ceiling is the normal starting state, and treating
    # zero as "stop dispensing" would close the counter on day one.
    #
    # This is the pharmacy's exposure, not the patient's benefit. A scheme that
    # pays ninety days late is lending money from the dispensary, and until now
    # there was nowhere to record how much of that was acceptable.
    credit_limit = Column(Float, default=0.0)
    active = Column(Boolean, default=True)

    # The agreement, and the two dates a pharmacy actually plans around.
    #
    # Claiming is not continuous: a pharmacy signs terms with each funder that
    # say when a month's claims must be in by and when the money comes back.
    # Miss the cut-off and the claim waits a whole extra cycle, which for a
    # shop running on its float is the difference between paying staff and not.
    # None of that was written down anywhere, so "when does CIMAS pay" was
    # answered from somebody's memory.
    #: Day of the month claims must be submitted by. 0 when there is no cut-off.
    claim_cutoff_day = Column(Integer, default=0)
    #: Day of the month the funder settles. 0 when it is terms-based instead.
    settlement_day = Column(Integer, default=0)
    #: Days after submission the funder is expected to pay, where the agreement
    #: is expressed as terms rather than a fixed day.
    settlement_days = Column(Integer, default=0)
    #: The memorandum this was agreed in, so somebody can find the paper.
    agreement_reference = Column(String(60), default="")
    agreement_note = Column(Text, default="")

    patients = relationship("Patient", back_populates="medical_aid")
    pay_office = relationship("PayOffice", back_populates="schemes")
    fee_model = relationship("FeeModel")
    formulary = relationship("Formulary")


class Prescriber(Base):
    """Everybody licensed to write a script in this country, as one register.

    GLOBAL, LIKE THE ICD-10 CODES AND THE FUNDER REGISTER, AND FOR THE SAME
    REASON. A prescriber is not a fact about a pharmacy. Dr Moyo at Parirenyatwa
    is the same Dr Moyo whichever counter her script is carried into, and every
    pharmacy in Zimbabwe typing her in by hand produces a different spelling of
    her, a different speciality and, where somebody guesses, a different
    practice number. `Doctor` stays per-pharmacy because the things on it are:
    the portal login this pharmacy granted, the number this pharmacy holds for
    her, whether this pharmacy has retired her from its own picker.

    WHY IT IS NOT MERGED INTO `Doctor`

    Because then it would be copied five thousand times into every new tenant,
    and a correction to one spelling would correct it for one pharmacy. The
    register is loaded once and read by everyone; a pharmacy's own row is made
    from it the first time a script is actually captured against that
    prescriber, so a shop that has seen forty prescribers holds forty rows and
    not the whole country.

    ONE REGISTER PER COUNTRY. `country` carries the ISO code because the
    register is national law: the Zimbabwean one is the HPA's, South Africa's
    is the HPCSA's, and a row from one means nothing in the other.

    WHAT IT CANNOT DO ON ITS OWN

    The register published as names and specialities carries no practice
    number, and a funder adjudicates a claim on that number. So loading it
    makes every prescriber in the country FINDABLE and does not by itself make
    one CLAIMABLE: the number is still the pharmacy's to record, which is what
    `Doctor.ahfoz_number` is for and what `importers/carexpress_prescribers`
    fills from a pharmacy's own script history.
    """
    __tablename__ = "prescribers"
    __table_args__ = (
        UniqueConstraint("country", "match_name", "speciality",
                         name="uq_prescriber_in_register"),
    )
    id = Column(Integer, primary_key=True)
    #: ISO country code. The register is national, and a South African
    #: prescriber is not findable from a Zimbabwean counter.
    country = Column(String(2), default="ZW", index=True)
    name = Column(String(160), nullable=False, index=True)
    #: The name with its spacing, case and titles taken out, which is the only
    #: thing two lists of the same person ever agree on. Indexed because it is
    #: what both the search and the de-duplication look up.
    match_name = Column(String(160), default="", index=True)
    title = Column(String(20), default="")
    #: "Medical Practitioner", "Specialist Paediatrician", "Dental Therapist".
    #: Recorded rather than filtered on: who may prescribe what is a clinical
    #: judgement and a legal one, it differs by schedule, and a register that
    #: silently hides a dental therapist is a register that looks broken to the
    #: dispenser holding her script.
    speciality = Column(String(120), default="", index=True)
    email = Column(String(160), default="")
    phone = Column(String(40), default="")
    #: Health Professions Authority registration, where the register gives one.
    hpa_number = Column(String(40), default="", index=True)
    #: Which list this row came off, and when. A register is republished and
    #: somebody has to be able to see which edition a pharmacy is working from.
    source = Column(String(80), default="")
    loaded_at = Column(DateTime, default=datetime.utcnow)
    #: Struck off, retired or dead. Kept, never deleted, so every script that
    #: names them goes on naming them.
    active = Column(Boolean, default=True, index=True)


class Doctor(Base, TenantMixin):
    __tablename__ = "doctors"
    id = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=False)
    #: The national register entry this prescriber was taken from, where they
    #: came off it rather than being typed at a counter. Nullable for ever:
    #: every prescriber on file before the register existed has none, and a
    #: locum who is genuinely not on it should still be dispensable.
    prescriber_id = Column(Integer, ForeignKey("prescribers.id"),
                           nullable=True, index=True)
    #: The practice number on the prescriber's own stationery.
    practice_number = Column(String(30), default="")
    #: What a Zimbabwean funder adjudicates a claim on.
    #:
    #: AHFoZ issues a provider number to each practice, and a claim for a script
    #: written by a prescriber the funder cannot identify is rejected — so this
    #: is asked for beside the practice number rather than folded into it: they
    #: are two numbers, from two registers, and a pharmacy that has one has not
    #: got the other.
    ahfoz_number = Column(String(40), default="")
    #: Health Professions Authority registration, where the pharmacy records it.
    hpa_number = Column(String(40), default="")
    speciality = Column(String(80), default="")
    phone = Column(String(30), default="")
    email = Column(String(120), default="")
    # Prescriber portal. Null until the pharmacy enables it — a prescriber who
    # can write into this system is a decision the pharmacy makes, never a
    # self-service signup.
    portal_password_hash = Column(String(255))
    portal_active = Column(Boolean, default=False)
    # A prescriber who has retired, moved abroad or been struck off should stop
    # appearing when a script is captured, while every script they ever wrote
    # still says who wrote it. Retired, never deleted.
    active = Column(Boolean, default=True, index=True)

    # ---- the portal's own four digits -------------------------------------
    #
    # Named identically on every row a portal link can point at — patient,
    # supplier, prescriber, driver — so `services/portal_pins.py` needs to
    # know nothing about which kind of row it has been handed. A hash, never
    # the code.
    portal_pin_hash = Column(String(255), default="")
    portal_pin_set_at = Column(DateTime, nullable=True)
    #: Wrong codes in a row, and the wait that follows five of them.
    portal_failed = Column(Integer, default=0)
    portal_locked_until = Column(DateTime, nullable=True)
    portal_last_seen = Column(DateTime, nullable=True)

    prescriber = relationship("Prescriber")


class Patient(Base, TenantMixin):
    __tablename__ = "patients"
    id = Column(Integer, primary_key=True)
    #: `PT2609` + a five-digit sequence, issued once when the patient is first
    #: written and never changed. Unique within a pharmacy. Nullable only so a
    #: database can take the column before its existing patients are numbered;
    #: every new patient gets one at flush (patient_numbers.py).
    profile_number = Column(String(20), nullable=True, index=True)
    #: The customer's side of a tax invoice. Blank for almost every walk-in,
    #: and the reason it exists is the one that is not: a business buying from
    #: a pharmacy claims the VAT back and cannot without its own number on the
    #: invoice, so the pharmacy is asked for a re-issue it cannot produce.
    tin = Column(String(30), default="")
    vat_number = Column(String(30), default="")
    #: Registered although they matched this patient, by somebody who said they
    #: were a different person. Kept so a merge review starts from a list.
    possible_duplicate_of_id = Column(Integer, nullable=True, index=True)
    first_name = Column(String(80), nullable=False)
    last_name = Column(String(80), nullable=False, index=True)
    id_number = Column(String(30), default="", index=True)
    date_of_birth = Column(Date, nullable=True)
    phone = Column(String(30), default="")
    email = Column(String(120), default="")
    address = Column(Text, default="")
    allergies = Column(Text, default="")
    chronic_conditions = Column(Text, default="")
    medical_aid_id = Column(Integer, ForeignKey("medical_aids.id"), nullable=True)
    medical_aid_number = Column(String(40), default="")
    dependent_code = Column(String(10), default="00")
    #: WHAT THE FUNDER LAST SAID ABOUT THIS BENEFICIARY'S PRINTS, in the words
    #: of `nexus_member.ENROLMENT`: ENROLLED, NOT_ENROLLED, NO_READABLE_PRINTS,
    #: or blank where they have never been asked.
    #:
    #: Kept because the claim needs it and the claim cannot ask. Their 6.3
    #: lets a claim go with no biometric object for a beneficiary registered as
    #: having no readable fingerprints - and that registration is THEIR answer
    #: to a member lookup, which happens at the counter when a patient is
    #: chosen, not when the sale is settled. Without somewhere to put it, the
    #: screen said "no print needed, they have no readable prints" and the
    #: claim then went out with a bypass reason anyway, the two disagreeing
    #: about the same dispensing.
    #:
    #: Written only from their answer, the same way `dependent_code` is
    #: corrected from it. Never guessed, and no print is implied by it: this is
    #: a word about a membership, not biometric data.
    biometric_enrolment = Column(String(20), default="")

    #: WHICH OF THE ADMINISTRATOR'S FUNDS THEY SAY THIS MEMBERSHIP IS ON.
    #:
    #: Their word, written only from their own lookup reply, exactly like
    #: `biometric_enrolment` above. Never guessed and never typed.
    #:
    #: WHY IT HAS TO BE KEPT. One administrator runs many funds - Cimas alone
    #: answers on CIMUZW, CIMSZW and CHINZW - and a scheme on this side is
    #: linked to whichever of them somebody set up. The fund decides the
    #: vault a fingerprint is matched against AND the account a claim settles
    #: into, so the wrong one is not a near miss: their platform answers
    #: "Biometric VERIFY Failed" with no score, which reads at the counter as
    #: a patient whose print does not match their own card.
    #:
    #: Measured at Care Xpress Chinamano, 19 November 2026: of every
    #: fingerprint sent under the fund the funder had NAMED, 25 matched. Of
    #: every one sent under a different fund of the same administrator, 0
    #: matched and 18 were refused. The same wrong fund then priced one
    #: Cimas claim in ZWG for a member their own reply put on a USD fund.
    #:
    #: It costs no call. `member_standing` already asks this question when a
    #: patient is chosen at the counter, and `gateway.eligibility` already
    #: returns `fund_code`, `currency` and a flag named
    #: `answered_on_another_fund`. All three were read and dropped.
    funder_fund_code = Column(String(20), default="")
    #: When they last said it, so a stale answer can be told from a fresh one
    #: rather than trusted for ever.
    funder_fund_seen_at = Column(DateTime, nullable=True)

    loyalty_points = Column(Integer, default=0)

    # ---- the portal ---------------------------------------------------
    #
    # A four-digit code, given to the patient with the link.
    #
    # The link used to be secured by date of birth, which is the wrong second
    # factor twice over: a forwarded WhatsApp message usually reaches somebody
    # who knows the patient's birthday, and a patient who mistypes it is told
    # their own date of birth is wrong, which is the most insulting error a
    # system can produce. A code the pharmacy hands over is known by exactly
    # the people who should know it, and can be changed the moment a phone is
    # lost.
    # Kept only so the plaintext codes already in the database can be moved
    # into `portal_pin_hash` on first use; nothing writes it any more and
    # nothing reads it back to a screen. See services/portal_pins.py.
    portal_code = Column(String(8), default="")
    portal_code_set_at = Column(DateTime, nullable=True)
    #: The same four digits, hashed the way a staff PIN is.
    portal_pin_hash = Column(String(255), default="")
    portal_pin_set_at = Column(DateTime, nullable=True)
    #: Wrong codes in a row. A link that reaches the wrong phone should not be
    #: guessable at ten thousand tries; five is generous for four digits.
    portal_failed = Column(Integer, default=0)
    portal_locked_until = Column(DateTime, nullable=True)
    portal_last_seen = Column(DateTime, nullable=True)
    # Who looks after this patient. Not next of kin and not an emergency
    # contact: the person who actually collects the medicine, signs for a
    # delivery, takes the reminder call and answers the survey. For an elderly
    # or paediatric patient that is almost never the patient, and a reminder
    # placed to the patient's own number reaches nobody.
    caregiver_name = Column(String(120), default="")
    caregiver_phone = Column(String(30), default="")
    caregiver_relationship = Column(String(40), default="")
    # Whether the caregiver is the right person to contact by default. A patient
    # who manages their own medicine should not have calls diverted.
    contact_caregiver_first = Column(Boolean, default=False)
    marketing_opt_in = Column(Boolean, default=True)  # POPIA consent for campaigns
    created_at = Column(DateTime, default=datetime.utcnow)

    medical_aid = relationship("MedicalAid", back_populates="patients")
    prescriptions = relationship("Prescription", back_populates="patient")

    @property
    def app_ready(self) -> bool:
        """Could this patient sign into the app right now.

        Both halves or neither: the four digits prove who they are and the
        number is what they type them against, so a patient with a code and no
        number on file cannot sign in and is not ready. Asked here rather than
        worked out on each screen, so the patient list's filter and the
        patient's own page cannot disagree about it.
        """
        return bool((self.phone or "").strip()
                    and (self.portal_pin_hash or "").strip())


class Supplier(Base, TenantMixin):
    __tablename__ = "suppliers"
    id = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=False)
    contact_person = Column(String(120), default="")
    phone = Column(String(30), default="")
    email = Column(String(120), default="")
    # Where money is sent, and on what terms.
    #
    # A supplier record with no bank details is one where the details live in
    # somebody's email, which is exactly the message a fraudster imitates, and
    # a wholesaler genuinely changing its account is indistinguishable from one
    # pretending to. Held here, changed deliberately, and visible to whoever
    # pays.
    account_number = Column(String(60), default="")
    payment_terms = Column(String(60), default="")
    notes = Column(Text, default="")

    # ---- WHAT A CREDITORS LEDGER NEEDS AND A BUYER NEVER DID --------------
    #
    # Asked for by the accountants on 10 December 2026, setting the creditors
    # section up for the first time: "we need to register all of our
    # suppliers into the system, we need to create vendor numbers, put their
    # Vat and Tin numbers, addresses, contact details and bank details".
    #
    # The record was built for BUYING - who to ring, where to send the money.
    # Everything here is for PAYING and for the return that follows it, and
    # none of it was anywhere: a VAT invoice from a supplier whose VAT number
    # the system does not hold cannot be supported in a ZIMRA return, so it
    # was living in a spreadsheet beside the one this is replacing.
    #
    #: THEIR CODE IN THE LEDGER, not ours and not a database id. An
    #: accountant reconciling to a statement reads this, and the statement is
    #: printed by the wholesaler.
    vendor_number = Column(String(40), default="", index=True)
    #: ZIMRA VAT registration. Without it an input-tax claim has no
    #: supporting number on the face of the invoice.
    vat_number = Column(String(40), default="")
    #: Taxpayer identification number, which ZIMRA now asks for beside the
    #: VAT number and which is NOT the same number.
    tin_number = Column(String(40), default="")
    #: Where they are, for the remittance advice and for a return that has to
    #: physically go back.
    address = Column(Text, default="")

    #: WHO THE ACCOUNT BELONGS TO, WHICH IS THE FRAUD CHECK. `account_number`
    #: above is the number money is sent to; a number alone cannot be checked
    #: against anything. A payment to "T. Moyo" on an invoice from a
    #: wholesaler is the thing a clerk is supposed to notice, and they can
    #: only notice it if the name is recorded.
    bank_account_name = Column(String(120), default="")
    bank_name = Column(String(120), default="")
    bank_branch = Column(String(120), default="")
    # Retired, never deleted: the name is on every order they ever fulfilled.
    active = Column(Boolean, default=True, index=True)

    # ---- the portal's own four digits -------------------------------------
    #
    # Named identically on every row a portal link can point at — patient,
    # supplier, prescriber, driver — so `services/portal_pins.py` needs to
    # know nothing about which kind of row it has been handed. A hash, never
    # the code: see that module for why the wholesalers get one too.
    portal_pin_hash = Column(String(255), default="")
    portal_pin_set_at = Column(DateTime, nullable=True)
    #: Wrong codes in a row, and the wait that follows five of them.
    portal_failed = Column(Integer, default=0)
    portal_locked_until = Column(DateTime, nullable=True)
    portal_last_seen = Column(DateTime, nullable=True)


class StockCategory(Base, TenantMixin):
    """What kind of thing a product is, as the pharmacy itself groups them.

    Every pharmacy already has this and calls it a department: dispensary, over
    the counter, cosmetics, consignment. It decides where a line sits on a
    stocktake sheet, which margin is expected of it, and which report it lands
    in, so a catalogue where the answer lives in a free-text field is one where
    "COSMETICS", "Cosmetics" and "cosmetic" become three departments and no
    total is right.

    Deliberately separate from `Product.category`, which asks a different
    question with a confusingly similar name. That one says whether a line is a
    medicine, a front-shop item or airtime, and code branches on it — airtime is
    kept out of stocktakes, only medicines reach the dispensing routes. This one
    is the pharmacy's own grouping and is theirs to rename.
    """
    __tablename__ = "stock_categories"

    id = Column(Integer, primary_key=True)
    #: The pharmacy's own department code, as it appears on their reports.
    code = Column(String(20), default="", index=True)
    name = Column(String(80), nullable=False)
    #: The margin expected of this department, where a pharmacy works that way.
    #: A cosmetics line and a dispensary line are not judged on the same number.
    target_margin = Column(Float, default=0.0)
    #: How far ahead to warn about expiry for THIS department, in days.
    #:
    #: Null means the pharmacy's own setting, which means the module default
    #: of ninety. The blueprint asks for the threshold to vary by category and
    #: the reason is practical: a wholesaler takes short dated antibiotics back
    #: at sixty days and will not look at cosmetics at any notice, so one
    #: number for the whole shop is either too late to return the medicines or
    #: too noisy about the shampoo.
    expiry_alert_days = Column(Integer, nullable=True)
    notes = Column(Text, default="")
    active = Column(Boolean, default=True)
    #: Whether the dispensary offers what is filed here.
    #:
    #: A pharmacy sells crisps, phone chargers and shampoo, and none of them
    #: belongs in the list a dispenser searches while a patient waits. The
    #: department already says which is which — it is the pharmacy's own
    #: grouping — so this is the switch that keeps a script's medicine search to
    #: medicines, and it is theirs to change: a shop that dispenses from its
    #: surgical department turns that one on.
    dispensable = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    products = relationship("Product", back_populates="stock_category")


class Product(Base, TenantMixin):
    __tablename__ = "products"
    id = Column(Integer, primary_key=True)
    name = Column(String(200), nullable=False, index=True)
    nappi_code = Column(String(30), default="", index=True)
    barcode = Column(String(40), default="", index=True)
    # Where it lives on the shelf. A picking list in bin order is walked once;
    # a picking list in product order is walked three times.
    #
    # BIN_MAX is the width, named once, because it was not: the column said
    # twenty and two importers truncated at forty. SQLite does not enforce a
    # VARCHAR length, so that ran for months on a development machine and would
    # have raised "value too long" on the first Postgres import with a long bin.
    bin_location = Column(String(BIN_MAX), default="", index=True)
    #: Two more places the same line is kept.
    #:
    #: The blueprint asks for up to three bin locations per item, and the
    #: pharmacy's own bin report already has a second column: the importer
    #: has been parsing `bin2` and throwing it away since it was written.
    #: A line lives in the dispensary AND the back store AND sometimes a
    #: fridge, and a picker sent to one of the three finds an empty shelf.
    #:
    #: Three columns rather than a table, because the blueprint says three
    #: and a table would put a join in front of every picking list to buy
    #: flexibility nobody has asked for. `bin_location` stays the primary and
    #: keeps its index, so every query that already reads it is untouched.
    bin_location_2 = Column(String(BIN_MAX), default="", index=True)
    bin_location_3 = Column(String(BIN_MAX), default="", index=True)

    def bins(self) -> list[str]:
        """Every place this line is kept, primary first, without blanks."""
        found = []
        for value in (self.bin_location, self.bin_location_2, self.bin_location_3):
            text = (value or "").strip()
            if text and text.upper() not in {f.upper() for f in found}:
                found.append(text)
        return found
    # Who makes it, as against who sells it to us. Two suppliers can carry the
    # same manufacturer's product, and a recall names the manufacturer.
    manufacturer = Column(String(120), default="", index=True)
    # The regulated maximum, where one is published. Zimbabwe does not operate a
    # single exit price the way South Africa does, so this is left blank rather
    # than invented, and the comparison report says so when nothing is set.
    sep_price = Column(Float, default=0.0)

    category = Column(String(40), default="medicine")  # medicine | front_shop | airtime
    #: The pharmacy's own department. See StockCategory for why this is separate
    #: from `category` above.
    category_id = Column(Integer, ForeignKey("stock_categories.id"),
                         nullable=True, index=True)
    #: The code this pharmacy knows the line by — what is on their shelf labels
    #: and their own reports. Not the NAPPI code, which is national.
    stock_code = Column(String(40), default="", index=True)
    #: What the stock cost on average, as against the last price paid. A
    #: pharmacy values its shelf on this, and the two differ enough to matter.
    average_cost = Column(Float, default=0.0)
    #: THE STRICTNESS RANK. An ordinal, and only an ordinal: eleven places
    #: in this codebase compare it by magnitude, where `>= 3` means a
    #: prescription is required and `>= 5` means the patient's identity must
    #: be verified. A compound inherits `max()` of its ingredients. Nothing
    #: may be inserted into this scale without changing what every stored
    #: number means, which is why the letter below is a separate field.
    schedule = Column(Integer, default=0)
    #: THE LEGAL CATEGORY, which is a different fact from the rank.
    #:
    #: Two categories can be equally strict and still be different things to
    #: a regulator. PCM - pharmacy complementary medicine - sits at exactly
    #: the same rank as P, so there is no number free for it between P and
    #: HR, and renumbering would have changed the meaning of every schedule
    #: already on file. The rank stays an ordinal; this says which category
    #: it actually is.
    #:
    #: BLANK MEANS "NOT STATED", not "no category". Every medicine already on
    #: file has a rank and no letter, so the letter is derived from the rank
    #: when this is empty - see `schedule_policy.code_of`. Filling it in is
    #: what makes a distinction the rank cannot carry, and nothing is
    #: reclassified by adding the column.
    schedule_code = Column(String(10), default="")
    #: WHAT IT IS: tablet, cream, injection, pessary. One per product, and
    #: only ever a form.
    #:
    #: This column spent a long while holding ROUTES - ORAL on 839 products,
    #: TOPICAL on 143 - because a catalogue reads "oral solution" as one
    #: thing. `services/preparations` says in its first paragraph why that
    #: cannot work: a preparation is a form AND a route chosen separately,
    #: since eye drops, nasal drops and oral drops are one form going three
    #: places, and what separates them is sterility, not the form.
    #:
    #: It reached a patient. The dispensing label printed the quantity and
    #: then this field, so a tube of cream went home saying "1 TOPICAL".
    dosage_form = Column(String(60), default="")
    #: WHERE IT GOES: oral, topical, intramuscular, rectal, vaginal.
    #:
    #: Usually empty and that is correct, because the form implies it -
    #: `preparations.Form.usual_route` answers for a tablet without anybody
    #: typing anything. This carries the cases where the usual route is NOT
    #: the one, which is the only time a route is worth storing.
    route = Column(String(40), default="")
    strength = Column(String(60), default="")
    # The molecule, not the brand. Two products sharing this are substitutable,
    # which is what makes a formulary rejection actionable rather than a dead end.
    active_ingredient = Column(String(160), default="", index=True)
    #: WHAT IT IS, AND WHAT IT IS CALLED, AS TWO FACTS.
    #:
    #: `name` above is one free-text field that has had to carry both, plus
    #: the strength and often the pack: "AMARIL 1MG TABS 30S(GLIMEPIRIDE)".
    #: A dispenser looking for glimepiride has to know somebody typed it in
    #: brackets, and a dispenser looking for Amaril has to know it is first.
    #:
    #: So they are asked for separately now, and the product form asks for
    #: these two instead of `name`:
    #:
    #:   generic_name   the molecule as a prescriber writes it - GLIMEPIRIDE
    #:   brand_name     what is printed on the box - AMARIL
    #:
    #: `name` is NOT going away and is not deprecated. 379 places read it,
    #: it is what the label prints and what a claim carries, and it is the
    #: only one of the three that every product has. It becomes a COMPOSED
    #: column: `compose_name` below builds it from these two, and a product
    #: that predates them keeps the name it already had, untouched.
    #:
    #: `active_ingredient` above is deliberately not reused. It is the
    #: substitutability axis - two products sharing it are interchangeable -
    #: and it is indexed and read by the formulary. A generic NAME is what
    #: somebody types in a search box. On most rows they will be the same
    #: words, and on a combination product they are not: TEN300/LAM300/
    #: DOLUTEGRAVIR is one generic name and three ingredients.
    generic_name = Column(String(160), default="", index=True)
    brand_name = Column(String(160), default="", index=True)
    #: What the pack is called on the box — "30S", "100ml", "1000s". Free text,
    #: because that is what a supplier's file contains, and therefore useless
    #: for arithmetic. `units_per_pack` below is the number.
    pack_size = Column(String(60), default="")
    #: How many dispensable units are in one pack. 30 tablets, 1000 capsules.
    #:
    #: 1 means the pack IS the unit — a bottle of syrup, a tube of cream, and
    #: every front-shop line. That is also the default, and it is the safe one
    #: in both directions: a product nobody has told us about prices and stocks
    #: exactly as it did before this column existed.
    units_per_pack = Column(Integer, default=1)
    #: What ONE PACK sells for. Not one tablet — see `per_unit()`.
    #:
    #: The name is a lie of long standing and is kept because it is on every
    #: importer, every price list and half the reports. `per_unit()` is the
    #: accessor that means what this column's name says.
    unit_price = Column(Float, default=0.0)
    #: What ONE PACK cost. Same caveat.
    cost_price = Column(Float, default=0.0)
    # Reference price for the molecule. Where a scheme applies MMAP the medicine
    # portion is capped here, and the patient pays the difference.
    mmap_price = Column(Float, default=0.0)
    vat_rate = Column(Float, default=0.15)

    @staticmethod
    def compose_name(brand: str, generic: str, fallback: str = "") -> str:
        """The one display name, built from the two facts that make it.

        THE ORDER IS THE PHARMACY'S OWN, not a preference. Every medicine in
        this client's catalogue that carries both is written brand first with
        the molecule after it - "AMARIL 1MG TABS 30S(GLIMEPIRIDE)" - because
        that is what is readable on a shelf: the box says AMARIL, and the
        bracket answers "what is it" for whoever is substituting.

        WITH ONLY ONE OF THEM the name is that one, with no empty bracket and
        no stray punctuation. A generic-only line is the commonest row in the
        catalogue and must not read "(PARACETAMOL)".

        WITH NEITHER the fallback stands. That is a product created before
        these columns existed, and rewriting its name to nothing would take
        the only name it has - which is what 379 other places read.
        """
        brand = (brand or "").strip()
        generic = (generic or "").strip()
        if brand and generic and brand.upper() != generic.upper():
            return f"{brand} ({generic})"[:200]
        return (brand or generic or (fallback or "").strip())[:200]

    @property
    def per_pack(self) -> int:
        """Units in a pack, never zero. Division by this must always be safe."""
        try:
            return max(int(self.units_per_pack or 1), 1)
        except (TypeError, ValueError):
            return 1

    def per_unit(self) -> float:
        """What ONE dispensable unit sells for.

        The number Proppharm shows in its UnitPrice column, computed the same
        way: the pack price over the pack size. Not rounded — a capsule out of a
        tub of a thousand is a twentieth of a cent, and rounding here turns a
        script for thirty into nothing or into double.
        """
        return (self.unit_price or 0.0) / self.per_pack

    def unit_cost(self) -> float:
        """What ONE dispensable unit cost. The other half of every margin."""
        return (self.cost_price or 0.0) / self.per_pack
    #: Stock, counted in DISPENSABLE UNITS.
    #:
    #: A tub of 1000 capsules is 1000, not 1. Receiving a pack adds
    #: `units_per_pack`; dispensing 30 subtracts 30. Before this it counted
    #: packs while dispensing subtracted units, so a single script took a
    #: thousand capsules off the shelf figure.
    quantity_on_hand = Column(Integer, default=0)
    #: The floor. At or below it the line is on the reorder list.
    reorder_level = Column(Integer, default=10)
    #: The ceiling, and the half of the pair this system never had.
    #:
    #: A floor alone answers "order now" and says nothing about "how much",
    #: which is the question that follows it. Worse, it cannot catch the other
    #: mistake: a line nobody is selling, quietly reordered to the same level
    #: every month until there is a year of it on the shelf and a write-off
    #: at the end. A maximum is what makes overstock visible while it is still
    #: only money rather than expiry.
    #:
    #: Zero means nobody has set one, which is different from a maximum of
    #: zero, and no line is ever flagged over a ceiling that does not exist.
    max_level = Column(Integer, default=0)
    reorder_quantity = Column(Integer, default=20)
    supplier_id = Column(Integer, ForeignKey("suppliers.id"), nullable=True)
    active = Column(Boolean, default=True)

    supplier = relationship("Supplier")
    stock_category = relationship("StockCategory", back_populates="products")
    barcodes = relationship(
        "ProductBarcode", back_populates="product", cascade="all, delete-orphan"
    )


class ProductBarcode(Base, TenantMixin):
    """The other codes a product answers to.

    `Product.barcode` stays where it is and stays authoritative — it is what
    prints on a shelf label and what an operator sees on the product page. This
    table is for everything else the same article legitimately scans as: the
    originator's pack alongside the generic, the outer carton's ITF-14 next to
    the inner EAN-13, and the pharmacy's own label on a repack.

    Learned codes matter as much as imported ones. When a scan misses and the
    operator picks the product by hand, we can offer to remember the pairing, so
    the second person to scan that pack does not have to search. `source` keeps
    those distinguishable from codes that came off a supplier's price file.
    """
    __tablename__ = "product_barcodes"
    __table_args__ = (UniqueConstraint("code", name="uq_product_barcode_code"),)

    id = Column(Integer, primary_key=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    code = Column(String(64), nullable=False, index=True)
    # How many dispensing units this pack contains. Scanning an outer carton at
    # goods receipt should book in the case, not one tablet, and that number is
    # the only thing standing between a delivery and a stock count that is wrong
    # by a factor of twenty.
    pack_size = Column(Integer, default=1)
    label = Column(String(80), default="")       # "Outer carton", "Cipla pack"
    source = Column(String(20), default="manual")  # manual | learned | import
    # TRUE WHEN THE SYSTEM PUT THIS CODE ON THE PRODUCT ITSELF.
    #
    # A product with no barcode at all adopts the first code it is taught, so
    # that shelf labels and the product page stop showing a blank. That is
    # convenient and it created an asymmetry: taking the taught code off left
    # the adopted copy behind in `Product.barcode`, and the scan carried on
    # resolving to a product nobody could see a code for.
    #
    # The flag is what makes releasing it safe. A barcode somebody typed in by
    # hand is theirs and is left alone; one this table lent to the product is
    # taken back when the row goes. Without it the two cases are
    # indistinguishable, and guessing means either a code that will not die or
    # a pharmacy's own data quietly deleted.
    adopted_primary = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)

    product = relationship("Product", back_populates="barcodes")


class ScanEvent(Base, TenantMixin):
    """Every code read anywhere in the pharmacy, and what it turned out to be.

    WHY A TABLE OF ITS OWN

    There was already a record of sorts. `AuditMiddleware` logs state-changing
    calls, and because resolving a scan is a POST it has been writing one row
    per scan for months: "POST /api/scan, 200". It names nobody's pack, no
    product, and not whether anything was found, so the one question it could
    have answered it cannot. It is the highest-volume line in the audit log and
    the least informative.

    What is actually asked, by real people, after a scan has gone wrong:

    - *This code rings up the wrong medicine. Who taught it that?* A code
      learned against the wrong product is silent and permanent, and the only
      later sign is a stock count that will not reconcile. The pairing is in
      `product_barcodes`; who scanned what, when, and at which till is here.
    - *What are we scanning that we do not stock?* Every miss is either a
      catalogue gap or a line nobody has got round to teaching, and until now
      each one vanished the moment the operator closed the dialog. Thirty of
      them in a week is a buying list.
    - *The phone says it sent it and nothing happened.* `ScannerScan` proves
      the phone's side. This proves what the station then made of it.

    APPEND-ONLY, AND NOTHING DERIVED IS STORED

    A row is written once and never touched again. In particular there is no
    "resolved" flag on a miss: whether a code is still unknown is a question
    about the catalogue right now, not about what was true when it was scanned,
    so it is answered by looking the code up again at the moment somebody asks.
    A code taught on Tuesday stops appearing on the list on Tuesday, without
    anything having to go back and amend the history.

    WHAT IS DELIBERATELY NOT HERE

    No scan of a patient's own record or a staff card, because nothing scans
    those. No raw image. And the string is kept as read rather than only
    normalised, because "the scanner is reading one digit short" is a question
    this table should be able to answer, and a normalised code has already
    thrown that away.
    """
    __tablename__ = "scan_events"

    id = Column(Integer, primary_key=True)
    #: The article number as `barcodes.read` normalised it. Blank where the
    #: string carried nothing usable at all.
    code = Column(String(200), nullable=False, index=True)
    #: The whole string off the reader, including any GS1 application
    #: identifiers around the article number.
    raw = Column(String(400), default="")
    symbology = Column(String(12), default="plain")   # plain | gs1 | ean13 | upc | itf14
    #: What it turned out to mean: a pack, or one of our own script labels.
    kind = Column(String(16), default="product")      # product | prescription
    context = Column(String(16), default="")          # pos | stock | receive | dispense
    source = Column(String(12), default="barcode")    # barcode | ocr | typed
    found = Column(Boolean, default=False, index=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=True, index=True)
    #: How it was recognised, in the same words the station was given: the
    #: product's own barcode, an alternate code's label, a NAPPI code, a script
    #: number. Blank on a miss.
    matched_on = Column(String(40), default="")
    #: Read off the pack where the code carried them, so a miss can hand its
    #: batch and expiry to whatever the operator does next.
    batch_number = Column(String(40), default="")
    expiry_date = Column(Date, nullable=True)
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

    product = relationship("Product")
    user = relationship("User")


class Prescription(Base, TenantMixin):
    __tablename__ = "prescriptions"
    id = Column(Integer, primary_key=True)
    rx_number = Column(String(30), nullable=True, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False)
    # A draft may not know the prescriber yet — that is often the field
    # the pharmacist is still chasing when they are interrupted.
    doctor_id = Column(Integer, ForeignKey("doctors.id"), nullable=True)
    date_prescribed = Column(Date, default=date.today)
    notes = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow)

    # draft | active | cancelled
    #
    # A script half-captured when the phone rings has to be resumable, or the
    # pharmacist re-keys it, and re-keying is where dispensing errors come from.
    status = Column(String(12), default="active", index=True)
    # A draft holds no Rx number. The register is a numbered sequence, and a
    # number burnt on a capture somebody abandoned leaves a gap that has to be
    # explained to an inspector. Drafts carry a working reference instead and
    # take their number only when they become real.
    draft_ref = Column(String(30), default="", index=True)
    started_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow)
    finalised_at = Column(DateTime, nullable=True)

    patient = relationship("Patient", back_populates="prescriptions")
    started_by = relationship("User")
    doctor = relationship("Doctor")
    items = relationship("PrescriptionItem", back_populates="prescription", cascade="all, delete-orphan")


class PrescriptionHold(Base, TenantMixin):
    """A script put down on purpose (services/holds.py).

    A row per hold rather than a status on the script, so a script held twice
    keeps both, and how long each one waited can be reported.
    """
    __tablename__ = "prescription_holds"
    id = Column(Integer, primary_key=True)
    prescription_id = Column(Integer, ForeignKey("prescriptions.id"), nullable=False, index=True)
    reason_code = Column(String(30), nullable=False)
    note = Column(Text, default="")
    placed_by_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    placed_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    #: Empty while the hold is open — which is what "on hold" means.
    cleared_at = Column(DateTime, nullable=True, index=True)
    cleared_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    clear_note = Column(Text, default="")


class PrescriptionItem(Base, TenantMixin):
    __tablename__ = "prescription_items"
    id = Column(Integer, primary_key=True)
    prescription_id = Column(Integer, ForeignKey("prescriptions.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    dosage_instructions = Column(Text, default="")
    quantity = Column(Integer, default=1)
    repeats_allowed = Column(Integer, default=0)
    repeats_used = Column(Integer, default=0)
    repeat_interval_days = Column(Integer, default=30)
    next_repeat_date = Column(Date, nullable=True)
    auto_refill = Column(Boolean, default=False)
    # Diagnosis for this line. Schemes reject a claim line without one.
    icd10_code = Column(String(12), default="", index=True)
    # How many days this quantity is meant to last. Schemes adjudicate on days
    # of supply as much as on quantity, and it drives when a repeat is due.
    supply_days = Column(Integer, default=30)
    # Per-line billing decisions. One line of a script can be cash while the
    # rest is claimed, or not be supplied at all — without these the pharmacist
    # has to split the script by hand, which is where mistakes come from.
    no_claim = Column(Boolean, default=False)
    not_dispensed = Column(Boolean, default=False)
    #: A price set by hand instead of taken from the catalogue, per UNIT.
    #:
    #: Null on almost every line, and that is the point: null means "whatever the
    #: shelf says today", so a script captured in March and repeated in June
    #: reprices itself, which is what a repeat should do. A figure here means
    #: somebody decided this line's price and a `PriceOverride` row says who
    #: authorised it.
    unit_price_override = Column(Float, nullable=True)
    #: What the scheme is asked to pay for this line, set by hand.
    #:
    #: The dispenser knows things the rule does not: that this funder covers
    #: this medicine to a fixed amount, that an authorisation came back for
    #: less, that half of it is being claimed and half is cash. The rule works
    #: off the product's category and a cover percentage, and where it is wrong
    #: the line was being sent to the funder wrong.
    #:
    #: It does NOT change what the line costs. The patient pays the difference,
    #: so the script totals the same and the shortfall moves — which is what a
    #: shortfall is. A field that quietly reduced the price would be a discount
    #: nobody approved wearing a claim's name.
    #:
    #: Null on almost every line, and null means "whatever the rule decides",
    #: so a repeat re-adjudicates rather than carrying a decision made once in
    #: March.
    claim_override = Column(Float, nullable=True)

    prescription = relationship("Prescription", back_populates="items")
    product = relationship("Product")
    dispensings = relationship("Dispensing", back_populates="prescription_item")
    #: What this line is billed to the funder as, where it is not billed
    #: as itself. Owns them: a script line that goes away takes its
    #: ingredients with it, or the next edit leaves rows pointing at an
    #: id that no longer exists - which Postgres refuses outright and
    #: SQLite accepts in silence.
    components = relationship(
        "ClaimComponent",
        order_by="ClaimComponent.position, ClaimComponent.id",
        cascade="all, delete-orphan")

    def billed_per_unit(self) -> float:
        """What this line charges for one unit — the override, or the shelf.

        One place, because six sites price a dispensary line and a hand-set
        price honoured in five of them is a discount that reappears at the till.
        """
        if self.unit_price_override is not None:
            return float(self.unit_price_override)
        return self.product.per_unit() if self.product else 0.0


class Dispensing(Base, TenantMixin):
    __tablename__ = "dispensings"
    id = Column(Integer, primary_key=True)
    prescription_item_id = Column(Integer, ForeignKey("prescription_items.id"), nullable=False)
    quantity = Column(Integer, default=1)
    dispensed_by_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    # --- the will-call shelf ------------------------------------------------
    #
    # Dispensed is not collected. Medicine is checked, labelled and bagged, and
    # then it sits on a shelf behind the counter until somebody comes for it —
    # sometimes that afternoon, sometimes never. Until now the system treated
    # the moment of dispensing as the end of the story, so a bag nobody came
    # back for was indistinguishable from one handed over, and the only way to
    # find it was to look at the shelf.
    #
    # That matters three ways: the patient is not taking their medicine, the
    # stock is off the shelf and unsellable, and on a scheme script the claim has
    # been made for medicine the patient never received.
    #
    # Collection belongs here rather than on the prescription because a script
    # can be dispensed in parts — two items today, the third when stock lands —
    # and each bag is collected separately or not at all.
    collected_at = Column(DateTime, nullable=True, index=True)
    collected_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    # Who actually took it. Often not the patient: a relative, a driver, a
    # neighbour going that way. Recorded as typed, because on a controlled item
    # this is the answer to "who had it".
    collected_name = Column(String(120), default="")
    dispensed_at = Column(DateTime, default=datetime.utcnow)
    is_repeat = Column(Boolean, default=False)
    sale_id = Column(Integer, ForeignKey("sales.id"), nullable=True)

    #: WHICH SHOP HANDED IT OVER.
    #:
    #: The column has been in the database for a long time and was not on this
    #: class, so nothing wrote it, nothing read it, and the dispensary history
    #: was the one list in the product that every branch saw whole. The boot
    #: backfill could not see it either - it finds a branch column by `hasattr`
    #: on the MODEL - but something once stamped the raw table, and stamped it
    #: from an unscoped default: 264,998 of one pharmacy's dispensings carried
    #: a branch belonging to a DIFFERENT pharmacy. Declaring it is what makes
    #: that readable; `fix_dispensing_branches.py` is what made it true, and it
    #: had to run BEFORE this model joined `branch_scoped_models` or every one
    #: of those rows would have gone invisible to the shop that dispensed it.
    #:
    #: NULL IS AN ANSWER HERE, NOT A GAP, hence `__branch_optional__`. A
    #: dispensing imported from the system a pharmacy used before carries no
    #: branch and never will: there is no sale behind it, no stock movement,
    #: and nothing on the script that records where anybody stood. Branding
    #: those with the default branch would hand one shop the whole group's
    #: history and hide it from everybody else. Left NULL they are what they
    #: are - the history from before branches - and `branch_scope` shows a
    #: NULL row to every branch, which is exactly what a dispenser needs when
    #: a patient walks in holding an old box.
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=True,
                       index=True)
    __branch_optional__ = True

    # Controlled-substance compliance record (S5/S6 "dangerous drugs")
    dispense_type = Column(String(20), default="prescription")  # prescription | controlled
    schedule = Column(Integer, default=0)
    id_verified = Column(Boolean, default=False)
    id_number_seen = Column(String(30), default="")
    script_sighted = Column(Boolean, default=False)
    prescriber_verified = Column(Boolean, default=False)
    # The dispensing pharmacist's initials, typed at the point of handover.
    #
    # This replaces a second user acting as witness. A witness requirement that
    # cannot be met, one pharmacist on a Sunday, is either ignored or worked
    # around by sharing a login, and a shared login is worse than no control at
    # all because it makes the record actively wrong. An initial is a claim by a
    # named, logged-in person that they checked it, which is what the record
    # needs to say.
    pharmacist_initial = Column(String(8), default="")
    # Kept for scripts dispensed before the change. Nothing writes to it.
    witness_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    compliance_notes = Column(Text, default="")
    # ---- counselling (services/counselling.py) ----
    #: The points covered, as comma-separated keys from counselling.POINTS.
    counselling_points = Column(Text, default="")
    counselling_notes = Column(Text, default="")
    #: Who recorded it. Empty when nothing was recorded.
    counselled_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    # ---- the pack, scanned against the script ----
    #: The code read off the pack, and whether it resolved to this line's medicine.
    scan_code = Column(String(64), default="")
    scan_verified = Column(Boolean, default=False)

    # ---- how it reached them, how it was paid, what they thought ----------
    #
    # COLUMNS, NOT A JSON BAG.
    #
    # These are the four facts anybody actually asks a dispensing record for
    # after the fact — how the medicine got to the patient, how it was paid
    # for, whether it was signed for, and whether the patient was happy — and
    # every one of them is asked as "how many", "which ones" or "compared
    # with last month". A blob answers none of those. A report has to be able
    # to filter and group on them, so they are columns on the row that a
    # report already walks.
    #
    # The signature is the exception and is not here: it lives on the waybill
    # beside the name it belongs to, because it is shown and never sorted,
    # and a dispensing reaches it through the sale they share.

    #: counter | will_call | delivery. Worked out rather than asked for: the
    #: till knows whether somebody walked out with it, the shelf knows whether
    #: it waited, and raising a waybill says it was driven.
    supply_type = Column(String(12), default="", index=True)
    #: cash | card | mobile | scheme | account | split. Taken from the sale's
    #: own tenders when it is paid, because the money was already recorded
    #: properly and asking a second time is how two records disagree.
    payment_type = Column(String(24), default="", index=True)

    #: What the patient thought, one to five, from their own portal. Nought
    #: where they have not said, which is a different fact from a low score
    #: and is kept different.
    rating = Column(Integer, default=0, index=True)
    review_note = Column(Text, default="")
    reviewed_at = Column(DateTime, nullable=True)

    # ---- supplied, and then came back ------------------------------------
    #
    # A pharmacy next to a hospital gets a call for supplies, sends them, and
    # some of it comes back the same afternoon — the ward over-ordered, the
    # patient was discharged, the consultant changed the order. Until now the
    # only way to express that was to leave the dispensing standing and tidy
    # up the stock by hand, which leaves three records disagreeing: the shelf
    # says one thing, the dispensing register says another, and the money says
    # a third.
    #
    # SUPPLIED THEN RETURNED, NOT NEVER SUPPLIED.
    #
    # The script line is NOT re-opened. The medicine did leave the pharmacy,
    # it was dispensed against that line by a named person on a named day, and
    # a controlled item's register has already said so. Re-opening the line
    # would make the script claim it was never filled, which is false and, on
    # a schedule 5, false in a register the inspector reads. What happened is
    # that it was supplied and then returned, and that is two facts, both
    # kept.
    #
    # Partial, because a ward returns eight of ten as readily as ten of ten.
    #: How many units came back. Nought is a dispensing that stands.
    returned_quantity = Column(Integer, default=0)
    #: When it was reversed, and on whose word. `None` is "not reversed",
    #: which is a different fact from "reversed nothing" and stays different.
    reversed_at = Column(DateTime, nullable=True, index=True)
    reversed_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    #: Said in words, because "why is this back" is the first question anybody
    #: asks of one of these and the stock movement alone cannot answer it.
    reversal_reason = Column(String(200), default="")
    #: Whether it went back on the shelf. A ward returning a sealed box and a
    #: ward returning one that sat in a corridor for six hours are different
    #: events, and only one of them is stock.
    reversal_restocked = Column(Boolean, default=True)

    prescription_item = relationship("PrescriptionItem", back_populates="dispensings")
    dispensed_by = relationship("User", foreign_keys=[dispensed_by_id])
    collected_by = relationship("User", foreign_keys=[collected_by_id])
    witness = relationship("User", foreign_keys=[witness_id])


class OTCSale(Base, TenantMixin):
    """Pharmacy-medicine (S1/S2) counter-sale record — no script, but the
    pharmacist, indication and counselling must be recorded."""
    __tablename__ = "otc_sales"
    id = Column(Integer, primary_key=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    quantity = Column(Integer, default=1)
    schedule = Column(Integer, default=0)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=True)
    customer_name = Column(String(160), default="")
    pharmacist_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    indication = Column(String(200), default="")
    counselling_given = Column(Boolean, default=False)
    referred_to_doctor = Column(Boolean, default=False)
    notes = Column(Text, default="")
    sale_id = Column(Integer, ForeignKey("sales.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

    product = relationship("Product")
    patient = relationship("Patient")
    pharmacist = relationship("User")


class CreditAccount(Base, TenantMixin):
    """Somebody the pharmacy bills rather than charges at the counter.

    A hospital that sends patients, a company that settles monthly, a person
    known well enough to take medicine now and pay later. The account is the
    PAYER, and that is the whole of the idea: a sale already records who
    received the goods, and until now the product assumed that was also who
    owed for them. A hospital is the case where it is not.

    NOT TO BE CONFUSED WITH THE OTHER TWO THINGS CALLED ACCOUNT HERE, which is
    why this one carries a longer name than it would like:

      * `Account` is the chart of accounts - "1000 Cash on hand". Bookkeeping.
      * `PatientAccount` is a patient's phone-number login for the mobile app.

    Neither is a debtor, and a reader who conflates them will reach for the
    wrong one. The name is deliberate.
    """

    __tablename__ = "credit_accounts"
    __table_args__ = (
        # One number per pharmacy, not per estate. The same mistake the chart
        # of accounts made - a globally unique code - left sixteen pharmacies
        # unable to seed anything at all. See `Account` above.
        UniqueConstraint("pharmacy_id", "account_number",
                         name="uq_credit_account_number"),
    )

    id = Column(Integer, primary_key=True)
    #: What the account is called. A hospital's name, or a person's.
    name = Column(String(160), nullable=False, index=True)
    account_number = Column(String(30), nullable=False, index=True)

    #: WHICH BRANCH KEEPS THIS DEBTOR, where one does.
    #:
    #: NULL IS THE GROUP, as it is on `JournalEntry.branch_id`, and it is the
    #: right answer in three different cases: a head-office account any
    #: branch may bill, a pharmacy with one shop, and every row written
    #: before this column existed. The filter keeps NULLs, so nothing left a
    #: screen on the day this shipped.
    #:
    #: WHY IT WAS NEEDED. A debtor belonged to the whole pharmacy, so all 416
    #: on the live account showed at every branch - and 316 of those were
    #: loaded from "Debtors Age Analysis for Trading period 202609, Care
    #: Xpress Cen". Lobengula was therefore being shown Central Avenue's
    #: book, which is what the dispensary reported: "the ones it has right
    #: now are not its own". No amount of loading Lobengula's debtors fixes
    #: that while every branch shares one list.
    #:
    #: Note what this is NOT: a restriction on who may be billed. A sale
    #: still names its payer by id, and nothing here refuses one.
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=True,
                       index=True)

    #: Set when the account IS a person - "that person will be called an
    #: account holder". Null for an institution, which has a contact rather
    #: than a patient record.
    holder_patient_id = Column(Integer, ForeignKey("patients.id"),
                               nullable=True, index=True)

    #: NULL MEANS NO LIMIT, not a limit of nothing. A pharmacy that has not
    #: thought about a ceiling for this account must not thereby refuse every
    #: charge, which is what zero would do.
    credit_limit = Column(Float, nullable=True)
    #: Days from the charge to when it is due. Drives the aged buckets.
    terms_days = Column(Integer, default=30)

    contact_name = Column(String(120), default="")
    contact_phone = Column(String(40), default="")
    contact_email = Column(String(160), default="")
    address = Column(Text, default="")
    notes = Column(Text, default="")

    #: A pharmacy that wants a hard stop sets this false: the limit warns and
    #: does not refuse, deliberately, so this is the only refusal there is.
    active = Column(Boolean, default=True, index=True)
    #: CLOSED, NOT DELETED. An account with history cannot be removed without
    #: taking the history with it, and a closed account must still be
    #: collectable - that is usually the reason it is being closed.
    closed_at = Column(DateTime, nullable=True)

    opened_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    opened_at = Column(DateTime, default=datetime.utcnow, index=True)

    holder = relationship("Patient", foreign_keys=[holder_patient_id])
    opened_by = relationship("User", foreign_keys=[opened_by_id])

    @property
    def usable(self) -> bool:
        """Whether anything may be charged to this today."""
        return bool(self.active) and self.closed_at is None


class AccountPayment(Base, TenantMixin):
    """One payment against an account, covering however many bills it covers.

    A HOSPITAL DOES NOT PAY A SALE. It pays an amount against a statement, and
    the pharmacy decides what that clears. Collecting one bill at a time works
    for a person settling a single shortfall and is unusable for a month of
    ward issues, which is the case this exists for.

    WHAT THIS ROW IS, AND WHAT IT IS NOT.

    It is the HEADER: the money as it arrived - one figure, one currency, one
    instrument, one drawer, one reference. What it is not is the record of the
    money reaching the sales. Each allocation writes a real `SaleTender`
    against the sale it clears, which is the whole trick here: the cash
    office, `till.collected_on`, every balance on every screen and the day's
    takings all read tenders, and not one of them has to learn a new idea.
    A payment that did not reach the cash office would be a payment that did
    not happen.

    `unallocated` is what is left over when the money is more than the bills.
    It cannot be a tender - there is no sale to hang it on - so it stays here
    as a credit and comes off the account's balance.
    """

    __tablename__ = "account_payments"

    id = Column(Integer, primary_key=True)
    account_id = Column(Integer, ForeignKey("credit_accounts.id"),
                        nullable=False, index=True)
    reference_no = Column(String(30), nullable=False, index=True)

    #: As it was handed over, in the currency it was handed over in.
    amount = Column(Float, default=0.0)
    currency_code = Column(String(5), nullable=False)
    rate_used = Column(Float, default=1.0)
    #: The same money in base, which is what every balance here is counted in.
    amount_in_base = Column(Float, default=0.0)
    #: What could not be put against a bill, held as credit on the account.
    unallocated = Column(Float, default=0.0)

    #: How it arrived, named the way the drawer names it.
    method = Column(String(20), default="cash")
    instrument = Column(String(30), default="", index=True)
    reference = Column(String(60), default="")
    notes = Column(Text, default="")

    #: Whose drawer it landed in and who took it. Money arriving at a till
    #: belongs to a drawer somebody opened in their own name, exactly as it
    #: does when it arrives against a sale.
    shift_id = Column(Integer, ForeignKey("shifts.id"), nullable=True, index=True)
    taken_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    taken_at = Column(DateTime, default=datetime.utcnow, index=True)

    account = relationship("CreditAccount")
    taken_by = relationship("User", foreign_keys=[taken_by_id])
    allocations = relationship("AccountPaymentAllocation",
                               back_populates="payment",
                               cascade="all, delete-orphan")


class AccountOpeningBalance(Base, TenantMixin):
    """What an account already owed on the day it arrived in this system.

    WHY IT CANNOT BE A SALE

    A balance here is the sum of unpaid sales and nothing else, which is
    right for every bill this pharmacy raises and wrong for the day it
    changes systems. CareXpress came across with 99 accounts and 91,531.59
    already on them, aged over months in software being switched off. Writing
    that as sales would put ninety-one thousand dollars of medicine through
    today's takings, today's reconciliation and today's VAT, for stock that
    left the shelf last year.

    So it is its own row: counted in what the account owes and shown on the
    statement in its own aged buckets, and invisible to anything that counts
    what was sold or what came into a drawer. `a-brought-forward-balance-is-
    owed-but-never-taken` holds both halves of that.

    IT IS NOT PAID OFF HERE

    A payment against an account with no open bill already lands as
    `AccountPayment.unallocated` and the statement already states it as
    credit rather than quietly netting it off - "a payer is entitled to see
    that the pharmacy is holding it". A brought-forward balance is settled
    the same way and by the same arithmetic, so nothing about taking money
    changes.

    ONE ROW PER ACCOUNT

    This is a migration from another system, not a running ledger. A second
    row would be a second opinion about the same history.
    """
    __tablename__ = "account_opening_balances"
    __table_args__ = (
        UniqueConstraint("account_id", name="uq_opening_balance_account"),
    )

    id = Column(Integer, primary_key=True)
    account_id = Column(Integer, ForeignKey("credit_accounts.id"),
                        nullable=False, index=True)
    #: The day the figures were true, which is the day the old system was
    #: read - not the day somebody got round to typing them in.
    as_at = Column(Date, nullable=False, default=date.today)
    #: The ageing as the previous system had it. `current` is its trading
    #: period; the rest age what came before. They are kept apart rather than
    #: summed because a pharmacy chasing a debt has to say how old it is.
    current = Column(Float, default=0.0)
    days_30 = Column(Float, default=0.0)
    days_60 = Column(Float, default=0.0)
    days_90 = Column(Float, default=0.0)
    days_older = Column(Float, default=0.0)
    #: Where it came from, in the words somebody would use in an argument
    #: about it a year from now.
    source = Column(String(120), default="")
    note = Column(Text, default="")
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    account = relationship("CreditAccount")

    @property
    def total(self) -> float:
        """Everything brought across, which is what the account owed."""
        return round((self.current or 0.0) + (self.days_30 or 0.0)
                     + (self.days_60 or 0.0) + (self.days_90 or 0.0)
                     + (self.days_older or 0.0), 2)


class AccountPaymentAllocation(Base, TenantMixin):
    """Which bill a slice of a payment cleared, and for how much.

    OLDEST FIRST IS A DEFAULT, NOT A TRUTH. A payer who says "this is for
    September" has to be able to say so, or the pharmacy's books and theirs
    stop agreeing and nobody can tell why afterwards. So the split is
    proposed, shown, and changeable before the money is taken - and recorded
    once it has been.

    The amount is in base, because that is what a sale's balance is in. The
    tender this writes carries both that and the figure in the currency the
    money actually arrived in.
    """

    __tablename__ = "account_payment_allocations"

    id = Column(Integer, primary_key=True)
    payment_id = Column(Integer, ForeignKey("account_payments.id"),
                        nullable=False, index=True)
    sale_id = Column(Integer, ForeignKey("sales.id"), nullable=False, index=True)
    #: In base. See the class docstring.
    amount = Column(Float, default=0.0)
    #: The tender this wrote, so the two can be reconciled and so removing a
    #: payment knows exactly what to take back out of the drawer.
    tender_id = Column(Integer, ForeignKey("sale_tenders.id"), nullable=True)

    payment = relationship("AccountPayment", back_populates="allocations")
    sale = relationship("Sale")


class Sale(Base, TenantMixin):
    __tablename__ = "sales"
    id = Column(Integer, primary_key=True)
    sale_number = Column(String(30), nullable=False, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=True)
    #: Who rang it up. On a dispensary sale that is the dispenser, at the
    #: moment the medicine left the shelf — not whoever later took the money.
    cashier_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    #: Who actually took the payment, and when.
    #:
    #: Every cash-up and shift report used to attribute a sale by `cashier_id`,
    #: which for a dispensary sale is the dispenser. So the cashier who really
    #: took the cash at the front was short of it in their own drawer, and the
    #: dispenser's figures carried money they never handled. Neither person can
    #: answer for the other's total, and on a short drawer that is exactly what
    #: they are asked to do.
    #: Print this receipt without naming the medicines.
    #:
    #: A dispensing receipt carries somebody's health on it. "FLUOXETINE 20MG"
    #: on a slip handed across a counter, in a queue, is a disclosure the patient
    #: never agreed to — and the person who most needs it discreet is exactly the
    #: person who will not ask for it in front of everybody.
    #:
    #: Decided at the dispensary, before anything prints, and kept on the SALE
    #: rather than on the moment: the billing often goes to the till and the
    #: receipt is printed there, by somebody who never met the patient and has no
    #: way to know. The choice has to travel with the money.
    #:
    #: Totals, tax and the invoice number always print — it is a tax invoice, and
    #: the pharmacy can reconstruct the lines from the number.
    receipt_private = Column(Boolean, default=False)
    settled_by_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    settled_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    subtotal = Column(Float, default=0.0)          # ex VAT
    vat_amount = Column(Float, default=0.0)
    total = Column(Float, default=0.0)             # inc VAT
    payment_method = Column(String(20), default="cash")  # cash | card | medical_aid | account
    #: How the patient SAID they would pay, recorded at the dispensary.
    #:
    #: NOT `payment_method`, and the distinction is the whole reason this
    #: column exists. `payment_method` is what the till writes when the money
    #: is actually taken; writing it at dispensing would record a payment that
    #: has not happened, against a cashier who has not seen the patient, on a
    #: sale that is still pending. A pharmacy reading its own takings would
    #: find cash it never had.
    #:
    #: This is a note from the dispenser to the cashier: the patient said card,
    #: so have the machine ready. It is advisory in both directions - the
    #: cashier may take something else entirely and the till records what
    #: really happened, which is the point of keeping the two apart.
    #:
    #: Empty where nobody said, which is most scripts and is not a gap: the
    #: question only comes up when the patient volunteers it.
    agreed_payment = Column(String(20), default="")
    #: Whether the medicine on this sale has actually come off the shelf.
    #:
    #: True for every ordinary sale and for every row that existed before this
    #: column: dispensing puts the medicine in a bag, which is a real movement
    #: and is recorded as one.
    #:
    #: False means the goods were NOT taken, and there is exactly one way that
    #: happens: a claim the funder refused. A refused claim is a bag that is as
    #: likely to come back to the shelf as it is to be paid for, and deducting
    #: it on the dispenser's press was a quiet lie about what the pharmacy
    #: holds - reported from the counter as "stop deducting stock when the
    #: claim is rejected, unless it gets BILLED at the till".
    #:
    #: It goes back to True when the till bills it, through
    #: `services.stock_at_the_till.bill_the_stock`, which is the ONE place
    #: allowed to turn it - so the deduction happens once and happens where
    #: the money does.
    stock_taken = Column(Boolean, default=True, nullable=False)
    amount_tendered = Column(Float, default=0.0)
    change_due = Column(Float, default=0.0)
    #: What the counter is asked for, less what the arithmetic produced.
    #:
    #: A scheme settles a shortfall to the cent and nobody at a counter can
    #: take 7.37 — there are no coins in circulation here, so the cashier
    #: either asks for 7.40 and has no change or asks for 7.00 and loses the
    #: rest. The dispensing pharmacist settles which, and this carries their
    #: answer to the till.
    #:
    #: Positive where more was asked for than the claim left, negative where
    #: less. It changes NOTHING else: `total`, `subtotal`, `vat_amount`, every
    #: line price and the claim's own three figures are all exactly what they
    #: were, because the invoice is worth what it is worth and the funder was
    #: asked for what it was asked for. Only what the patient hands over
    #: moves, which is the same rule `PrescriptionItem.claim_override` states
    #: from the other end.
    #:
    #: It reaches the counter through `till.owed_on` and nowhere else, and it
    #: is bounded by `till.rounding_limit` — see services/rounding.py for why
    #: an unbounded one would be a discount wearing a rounding's name.
    rounding = Column(Float, default=0.0)
    #: Who rounded it and when. A few cents with nobody's name against them is
    #: how a cent a script becomes a question nobody can answer.
    rounding_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    rounding_at = Column(DateTime, nullable=True)
    loyalty_points_earned = Column(Integer, default=0)
    loyalty_points_redeemed = Column(Integer, default=0)
    status = Column(String(20), default="pending")  # pending | paid | void
    #: WHY IT WAS TAKEN BACK, in the words of whoever took it back.
    #:
    #: `Claim.reversal_reason` has existed since claims could be reversed; a
    #: till void recorded nothing, so "why is this invoice void" was answered
    #: by asking whoever was on that morning. The step-up already records WHO
    #: authorised it and WHEN - what was missing is the one thing only the
    #: person there can supply.
    #:
    #: Empty on every sale that was never voided, and on the ones voided
    #: before there was anywhere to put it. That is a void with no reason
    #: RECORDED, which is a different fact from a void for no reason, and the
    #: screen has to say which in words rather than drawing a blank.
    void_reason = Column(Text, default="")

    # The till's own reference for this sale, generated before it was first
    # sent. A sale taken while the line was down is retried until the server
    # confirms it, and a retry cannot tell "never arrived" apart from "arrived,
    # and the reply was lost". Without this, the second case posts the sale
    # twice: stock decremented twice, takings overstated, a phantom transaction
    # on a patient's record. Unique, so the database refuses a duplicate even if
    # the application logic is wrong.
    client_ref = Column(String(64), unique=True, nullable=True, index=True)
    # A sale awaiting payment is a COD — cash on delivery. Its state is already
    # carried by `status`: pending is outstanding, paid is settled, void is
    # cancelled. Adding a second status column to say the same thing again
    # would give two fields that can disagree, and the one on the report is the
    # one nobody checks.
    #
    # Transfer is the exception: moving an unpaid sale onto a debtor's account
    # is a real event that nothing else records, so it gets a column and no
    # more than that.
    transferred_at = Column(DateTime, nullable=True, index=True)
    transferred_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    #: WHO IS BEING BILLED, which is not always who took the goods.
    #:
    #: `patient_id` above is the person the medicine was handed to and
    #: keeps that meaning exactly. This is the payer. For almost every
    #: sale ever rung up they are the same person and this is null, which
    #: is why adding it cannot disturb anything.
    #:
    #: A hospital account is the case where they differ: the patient is a
    #: real person with a real record, and the bill goes to the hospital.
    #: Without this column the pharmacy has to choose which of the two to
    #: record, and either choice loses something it needs.
    account_id = Column(Integer, ForeignKey("credit_accounts.id"),
                        nullable=True, index=True)

    # When the till actually took the money, as against when the server heard
    # about it. On a queued sale these are hours apart, and the first is the one
    # that belongs on the receipt and in the day's figures.
    taken_offline_at = Column(DateTime, nullable=True)
    shift_id = Column(Integer, ForeignKey("shifts.id"), nullable=True, index=True)

    # Card tender detail — what the terminal slip carries. Without these a card
    # sale can be totalled but never matched against the acquirer's settlement.
    card_auth_code = Column(String(20), default="", index=True)
    card_reference = Column(String(40), default="", index=True)
    card_last4 = Column(String(4), default="")
    card_scheme = Column(String(20), default="")     # visa | mastercard | amex …
    terminal_id = Column(String(30), default="")
    card_batch = Column(String(30), default="")

    # Currency of the sale total. Line prices are held in the base currency;
    # tenders may arrive in any trading currency and are converted on the way in.
    currency_code = Column(String(5), default="")
    # Which shop sold it. Drives the branch takings and the branch VAT return.
    branch_id = Column(Integer, ForeignKey("branches.id"), index=True)

    patient = relationship("Patient")
    # Two columns point at users now, who rang it up, and who moved it to an
    # account, so the join has to say which one it means. Adding the second
    # FK without this broke every report in the catalogue at once.
    cashier = relationship("User", foreign_keys=[cashier_id])
    settled_by = relationship("User", foreign_keys=[settled_by_id])

    @property
    def cashier_name(self) -> str:
        """Who rang it up, in the name a person is called by."""
        return (self.cashier.full_name or self.cashier.username) if self.cashier else ""

    @property
    def settled_by_name(self) -> str:
        """Who took the money. Empty until somebody has."""
        return (self.settled_by.full_name or self.settled_by.username) if self.settled_by else ""
    transferred_by = relationship("User", foreign_keys=[transferred_by_id])
    account = relationship("CreditAccount", foreign_keys=[account_id])
    tenders = relationship("SaleTender", back_populates="sale", cascade="all, delete-orphan")
    items = relationship("SaleItem", back_populates="sale", cascade="all, delete-orphan")
    #: THE SALE'S LIVE CLAIM, NEWEST FIRST.
    #:
    #: This was a scalar relationship with no ordering, so a sale carrying
    #: more than one claim returned whichever row the database happened to
    #: hand back. A sale is supposed to have one - but a claim recorded by
    #: hand and then withdrawn and re-recorded leaves two, and that is an
    #: ordinary correction, not an exotic state.
    #:
    #: 16 December 2026: a manual claim was reversed and re-recorded with
    #: the funder's figure in the right money. The till went on reading the
    #: REVERSED row, so it showed "Claim reversed" and asked for the whole
    #: 30.00 while the live claim beside it said the patient owed 8.00. A
    #: patient stood at the counter waiting for a receipt nobody could
    #: produce.
    #:
    #: Newest first, which is the one that is true: a correction is recorded
    #: after the thing it corrects. Every screen reading `sale.claim` gets
    #: this - the till, the register, the dispensing history - so they
    #: cannot disagree about which claim a sale has.
    claim = relationship("Claim", back_populates="sale", uselist=False,
                         order_by="desc(Claim.id)")

    @property
    def account_name(self) -> str:
        """Whose account this is billed to, named. Empty for most sales.

        Derived rather than stored, exactly as `rx_number` below is: a
        copy of the name would go stale the first time an account was
        renamed, and a receipt naming a hospital that has changed its
        name is a receipt somebody has to explain.
        """
        return self.account.name if self.account else ""

    @property
    def rx_number(self) -> str:
        """The script this sale came off, or empty for a counter sale.

        Derived rather than stored. There is no `Sale.prescription_id` and
        there should not be: one sale can settle more than one script, and a
        column would have to pick one of them and be quietly wrong about the
        rest. The link that does exist is per line —
        `SaleItem.prescription_item_id` — and it is the truthful one.

        Here because the till now finds a sale BY this number, and a cashier who
        searches RX260900015 and is shown a list of invoice numbers has been
        answered in a language they did not ask in. The row says which script it
        is.

        The first script found, in line order, because a bag handed over the
        counter is one script in practice and the label on it says so. Where a
        sale really does span two, the number shown is the one on the first
        line, and the lines themselves carry the rest.

        Walks what is already loaded. `_sale_graph` in the till's router eager
        loads the line, its prescription item and that item's script, so this
        costs nothing there; anywhere that has not, it is a lazy load per line
        and the caller should add it.
        """
        for line in self.items:
            item = getattr(line, "prescription_item", None)
            script = getattr(item, "prescription", None) if item else None
            number = getattr(script, "rx_number", None) if script else None
            if number:
                return number
        return ""


class SaleItem(Base, TenantMixin):
    __tablename__ = "sale_items"
    #: A line belongs to whichever pharmacy the sale does — never to whichever
    #: pharmacy happened to be writing it. See tenancy.stamp.
    TENANT_PARENT = "sale"
    id = Column(Integer, primary_key=True)
    sale_id = Column(Integer, ForeignKey("sales.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    description = Column(String(220), default="")
    quantity = Column(Integer, default=1)
    unit_price = Column(Float, default=0.0)   # inc VAT
    vat_rate = Column(Float, default=0.15)
    line_total = Column(Float, default=0.0)   # inc VAT
    # How much of this line has come back over the counter.
    #
    # A customer returning one of four things was impossible: void and the
    # fiscal credit note both take back the whole sale, so the pharmacy
    # reversed all four and rang three up again, which changes the receipt
    # number, reverses the claim, earns the loyalty points twice and counts the
    # day's sales wrong in both directions. In practice it was done on paper,
    # and the stock drifted. Held per line so a second return cannot take back
    # more than was sold.
    quantity_returned = Column(Integer, default=0)
    # What the goods cost *at the moment they were sold*. Frozen here rather
    # than read from the product later, because a product's cost price changes
    # every time stock is bought, and computing last month's margin from this
    # month's cost price gives an answer that is confidently wrong.
    unit_cost = Column(Float, default=0.0)
    # Which script line this came from, where there was one. Without it a sale
    # line cannot be traced back to what was prescribed, so the per-line
    # billing decisions on the script have nothing to attach to, and a query
    # about what was dispensed against a script has to be answered by matching
    # product and date and hoping.
    prescription_item_id = Column(Integer, ForeignKey("prescription_items.id"),
                                  nullable=True, index=True)

    sale = relationship("Sale", back_populates="items")
    product = relationship("Product")
    prescription_item = relationship("PrescriptionItem")


class ClaimBatch(Base, TenantMixin):
    """A set of claims submitted to one pay office as a unit.

    Realtime schemes settle line by line; the rest are batched, sent, and
    reconciled against a remittance. The batch is what an administrator
    acknowledges, so it carries its own number and running totals.
    """
    __tablename__ = "claim_batches"
    id = Column(Integer, primary_key=True)
    batch_number = Column(String(30), nullable=False, index=True)
    pay_office_id = Column(Integer, ForeignKey("pay_offices.id"), nullable=False, index=True)
    period_from = Column(DateTime, nullable=True)
    period_to = Column(DateTime, nullable=True)
    status = Column(String(20), default="open")   # open | submitted | settled | rejected
    claim_count = Column(Integer, default=0)
    total_gross = Column(Float, default=0.0)
    total_discount = Column(Float, default=0.0)
    total_levy = Column(Float, default=0.0)
    total_claimed = Column(Float, default=0.0)
    total_settled = Column(Float, default=0.0)
    submitted_at = Column(DateTime, nullable=True)
    settled_at = Column(DateTime, nullable=True)
    reference = Column(String(80), default="")
    notes = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow)

    pay_office = relationship("PayOffice")
    claims = relationship("Claim", back_populates="batch")


class Claim(Base, TenantMixin):
    __tablename__ = "claims"
    id = Column(Integer, primary_key=True)
    claim_number = Column(String(30), nullable=False, index=True)
    sale_id = Column(Integer, ForeignKey("sales.id"), nullable=False)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False)
    medical_aid_id = Column(Integer, ForeignKey("medical_aids.id"), nullable=False)
    #: What the fund was asked for and what it allowed, in the FUND's currency
    #: — `currency_code` below. NH263 register the same scheme once per
    #: currency and their claim request carries no currency field, so a fund
    #: held in ZiG reads these figures as ZiG whatever was meant by them. These
    #: two are also what their remittance will quote and what
    #: `claim_matching` reconciles against, so they stay in that money.
    amount_claimed = Column(Float, default=0.0)
    amount_approved = Column(Float, default=0.0)
    #: WHAT THIS PERSON OWES ON THIS SALE, IN THE BASE CURRENCY, which is a
    #: different kind of number from the two above and deliberately not in the
    #: same money.
    #:
    #: The price list, the sale, the till, the receipt and the fiscal filing
    #: are all in the base currency; `pos_router` collects this column at the
    #: counter and re-derives it when a basket is added to a dispensary bag.
    #: The funder's share is converted back across before it comes off the
    #: total — see `claim_switch._answered`. Holding this in the fund's money
    #: instead would have asked a patient for 53.16 for two dollars of
    #: amoxycillin, at the one rate where the mistake is 26 times the bill.
    patient_liable = Column(Float, default=0.0)
    #: The currency `amount_claimed` and `amount_approved` are in, which is the
    #: fund's. `patient_liable` above is in the base currency.
    #:
    #: Carried on the claim rather than read off the sale behind it. That join
    #: works for one claim and is a step somebody forgets the moment claims are
    #: summed — and the short-payments screen did forget, reporting USD 15 short
    #: and ZWG 2,000 short as 2,015, printed as "US$2,015.00". A figure that is
    #: neither currency, under the name of whichever sorted first.
    #:
    #: Empty means nobody has established it, rather than defaulting to USD and
    #: asserting the common case. The migration fills it from the sale, which is
    #: where it has always really lived.
    currency_code = Column(String(5), default="")
    # submitted | approved | partial | rejected | reversed | deferred
    #
    # `deferred` is the one that earns its keep. The switch is down, or the
    # member has left their card at home, and the medicine still has to go out.
    # Without it the pharmacy either turns the patient away or loses the claim,
    # and in practice they do the second and never notice.
    status = Column(String(20), default="submitted")
    # Why it is being held, and what to tell the pharmacist when they look.
    deferred_reason = Column(String(200), default="")
    deferred_at = Column(DateTime, nullable=True)
    submitted_at = Column(DateTime, nullable=True)
    submit_attempts = Column(Integer, default=0)
    response_message = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow)

    # Priced breakdown — what the scheme is actually being asked to pay.
    gross = Column(Float, default=0.0)          # before scheme discount
    discount = Column(Float, default=0.0)
    levy = Column(Float, default=0.0)           # patient co-payment
    dispensing_fee = Column(Float, default=0.0)
    icd10_code = Column(String(12), default="")
    authorisation = Column(String(40), default="")
    #: WHEN THIS WAS LAST PUT BACK TO THE SCHEME AND ASKED ABOUT.
    #:
    #: A pharmacy sends a scheme a list of scripts it has not been paid for and
    #: asks why. Without recording that, the same hundred scripts go back every
    #: month and nobody can tell a claim nobody has chased from one chased
    #: three times and still unpaid — which are completely different problems
    #: with completely different next steps.
    queried_at = Column(DateTime, nullable=True)
    #: What the pharmacy called that query, so a reply can be tied to it.
    query_reference = Column(String(40), default="")
    batch_id = Column(Integer, ForeignKey("claim_batches.id"), nullable=True, index=True)
    settled_amount = Column(Float, default=0.0)
    settled_at = Column(DateTime, nullable=True)

    #: WHAT THE FUNDER ACTUALLY ANSWERED, KEPT WHOLE.
    #:
    #: `response_message` is one sentence written for a toast, and
    #: `amount_approved` is one number. Between them they lost everything a
    #: pharmacist asks about afterwards: which line was cut and by how much,
    #: what the warning on it said, the transaction number to quote, the
    #: funder's own code for the plan, and the message telling them to link
    #: the prescription within the hour. All of it arrived and all of it was
    #: thrown away, so the only way to see a capture result was to log in to
    #: the funder's own portal and find the claim again.
    #:
    #: JSON rather than columns because it is the funder's shape, not ours: it
    #: is read back and shown, never filtered or summed. What a report needs
    #: is already in the columns above.
    #:
    #: Empty on every claim raised before this, and on every claim that never
    #: reached a funder. The screen says which of the two it is in words
    #: rather than drawing an empty result.
    capture_json = Column(Text, default="")
    #: The gateway transaction that carries the request and the raw reply, so
    #: the capture result can get to the evidence without searching JSON.
    capture_transaction_id = Column(String(40), default="", index=True)
    #: Whether this went to the funder marked as a test.
    #:
    #: NH263 carry one character on every call - section 2.2 field 11, "Y if
    #: sending request to Test environment, N if sending directly to Prod" -
    #: and there is one set of URLs, so that character is the whole difference
    #: between a rehearsal and a claim. A claim marked as a test is accepted,
    #: answered with a transaction number, and never paid.
    #:
    #: WRITTEN DOWN RATHER THAN WORKED OUT LATER. The indicator comes from a
    #: deployment setting that changes, so a claim filed as a rehearsal last
    #: week would read as real the day the setting is turned off. Nothing in
    #: the row would say otherwise, and the pharmacy would be chasing money
    #: for claims nobody was ever going to pay.
    #:
    #: True by default, and for everything raised before this column existed,
    #: because nothing had been filed for real up to that point. It is the
    #: safe way round: a real claim mistaken for a rehearsal understates, and
    #: a rehearsal mistaken for a real claim has a pharmacy expecting money.
    filed_as_test = Column(Boolean, default=True)
    #: When it was taken back off the funder, and why somebody did that.
    #: `status` already says "reversed"; these say when and on whose word,
    #: which is what the funder asks when the two systems disagree.
    reversed_at = Column(DateTime, nullable=True)
    reversal_reason = Column(String(200), default="")
    #: THIS CLAIM WAS MADE ON THE FUNDER'S OWN PLATFORM AND TYPED IN HERE.
    #:
    #: A "manual claim": the pharmacy raised it on NH263 themselves and
    #: recorded the answer so the shortfall reaches the till, the stock moves
    #: and the money reconciles. `status` is `approved` or `partial` because
    #: for every purpose that counts money it IS answered and part paid -
    #: and that is exactly why this column has to exist beside it. Without
    #: it a figure nobody here verified is indistinguishable from one the
    #: switch got back, on every report and in the short-payments queue.
    #:
    #: NOT A STATUS OF ITS OWN. A fifth status would have to be taught to
    #: every screen, report and filter that reads this column, and each one
    #: would have to decide again whether it counts as paid. It does count as
    #: paid. What differs is who established it, which is one bit.
    #:
    #: `from_the_funder` on the capture stays false - our gateway was never
    #: asked - so the result screen reads this column before it reads that
    #: one. See `ClaimCapture.badge`.
    recorded_by_hand = Column(Boolean, default=False)

    sale = relationship("Sale", back_populates="claim")
    patient = relationship("Patient")
    medical_aid = relationship("MedicalAid")
    batch = relationship("ClaimBatch", back_populates="claims")

    @property
    def scheme_name(self) -> str:
        """Who paid, in the words on the member's card.

        Derived rather than stored, the same way `Sale.rx_number` is: the
        relationship has always been here and only the claim number was ever
        sent out, so a receipt could say a scheme paid $12.40 without saying
        which scheme — which is not a document anybody can argue a rejection
        from, and the number means nothing to the person holding the slip.
        """
        return (self.medical_aid.name if self.medical_aid else "") or ""


class StockMovement(Base, TenantMixin):
    """Every unit that moved, and who moved it.

    WHY A MOVEMENT CAN NAME A SCRIPT

    A correction made at the counter is almost always made *about* something.
    A dispenser reaches for a box, finds the shelf says four and holds three,
    and fixes it on the spot with a script open in front of them. The movement
    row recorded the product, the figure and the person, and nothing at all
    about the thing they were doing at the time, so the question asked later
    could not be answered: was the count on this script corrected while it was
    being dispensed, and by whom?

    Inferring it from timing was the alternative and it is not good enough.
    "Same product, same user, within two minutes" is a guess that reads as a
    fact, and on a busy counter it is wrong in both directions. So the screen
    that was open says so, and a movement made anywhere else leaves this null,
    which is the honest answer rather than a coincidence dressed up as a link.
    """
    __tablename__ = "stock_movements"
    id = Column(Integer, primary_key=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    movement_type = Column(String(20), nullable=False)  # receive | sale | adjustment | return
    quantity_delta = Column(Integer, nullable=False)
    balance_after = Column(Integer, default=0)
    reference = Column(String(60), default="")
    notes = Column(Text, default="")
    #: WHY, from a list, as against `notes`, which is whatever somebody typed.
    #:
    #: The dialog that makes these has asked for a reason from five choices
    #: since it was written, and then flattened the answer into a sentence at
    #: the front of `notes`. So the information existed and was immediately
    #: made unqueryable: "how much did we write off to damage last quarter"
    #: could only be answered by matching words in free text, which finds
    #: "damaged" and misses "broken" and counts "not damaged" as damage.
    #:
    #: Empty on every movement written before this and on the ones no person
    #: chose a reason for, which is most of them: a sale, a receipt and a
    #: transfer all say why in `movement_type` already.
    reason_code = Column(String(20), default="", index=True)
    #: The lot this movement took from or added to, where one is known.
    #:
    #: Written into `notes` before this, as "batch OPENING exp 2028-01-26", on
    #: 99% of movements. The information was there and unqueryable, so the only
    #: answerable half of "where did this batch go" was the part sold through a
    #: till: `BatchAllocation` is joined through `sale_item_id`, so a write-off,
    #: a transfer, a stock take and a compounding draw left nothing to find.
    #: Those are the movements a recall is most about.
    #:
    #: Null where there genuinely is no lot: a product with no batches at all,
    #: and every movement written before this column existed that the backfill
    #: could not match to one.
    batch_id = Column(Integer, ForeignKey("stock_batches.id"), nullable=True,
                      index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id"), index=True)
    #: The script that was on screen when this was done, where there was one.
    #: Null for a correction made from the stock screens, which is most of them.
    prescription_id = Column(Integer, ForeignKey("prescriptions.id"),
                             nullable=True, index=True)

    product = relationship("Product")
    user = relationship("User")
    branch = relationship("Branch")

    # SAID IN WORDS, BESIDE THE CODES.
    #
    # The codes were stored and nothing rendered them, so "who moved this and
    # why" — the only two questions a stock movement is ever asked — had no
    # answer on screen. Resolved here rather than in each caller so there is
    # one copy of the mapping, and read through the relationships the list
    # endpoints eager load: left lazy, a page of twenty five rows becomes
    # fifty more round trips, which on a hosted database is a visible wait.
    @property
    def reason(self) -> str:
        from .services import stock_reasons
        return stock_reasons.label(self.reason_code or "")

    @property
    def user_name(self) -> str:
        return (self.user.full_name if self.user else "") or ""

    @property
    def branch_name(self) -> str:
        return (self.branch.name if self.branch else "") or ""


class PurchaseOrder(Base, TenantMixin):
    __tablename__ = "purchase_orders"
    id = Column(Integer, primary_key=True)
    order_number = Column(String(30), nullable=False, index=True)
    #: Which shop raised it, and which shop the goods are for.
    #:
    #: Purchasing was the one measure on the branch scorecard that genuinely
    #: could not be split by branch — because an order recorded none. A group
    #: buying for three shops through one system could not see which of them
    #: was ordering what. "We cannot measure that" was true only in the sense
    #: that nothing had been written down, which is a gap and not a law.
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=True, index=True)
    supplier_id = Column(Integer, ForeignKey("suppliers.id"), nullable=False)
    status = Column(String(20), default="draft")  # draft | sent | received | cancelled
    #: When this order was actually transmitted, and to where.
    #:
    #: "Sent" used to be a word in a column. The order never left, so an order
    #: marked sent and an order nobody had told the supplier about looked
    #: identical — and the first anybody knew was a wholesaler saying no order
    #: had ever arrived. `sent_to` keeps the address it really went to rather
    #: than the one on the supplier record today, because that record changes.
    sent_at = Column(DateTime, nullable=True)
    sent_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    sent_to = Column(String(200), default="")

    #: Who raised it, and who signed it off.
    #:
    #: No purchase order needed a second person, at any value. A pharmacy can
    #: commit thousands of dollars to a wholesaler on one login, and the only
    #: place that shows up is a bank statement six weeks later. Both the
    #: raiser and the approver are kept because the interesting control is
    #: that they are different people.
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    approved_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    approved_at = Column(DateTime, nullable=True)
    #: The order's value at the moment it was approved.
    #:
    #: Without it, approving a small order and then adding lines to it is a
    #: way to get anything signed off: the approval stays attached and the
    #: order grows underneath it. Compared on send, and a changed value means
    #: the approval no longer covers what is about to be bought.
    approved_value = Column(Float, default=0.0)
    created_at = Column(DateTime, default=datetime.utcnow)
    received_at = Column(DateTime, nullable=True)
    notes = Column(Text, default="")

    # WHAT THE WHOLESALER SAID BACK.
    #
    # "When is it coming" is the commonest telephone call a pharmacy makes,
    # and the answer lived in whoever took it. These three let the supplier
    # answer once, in writing, on their own link: that they have it, when it
    # will arrive, and anything they need to say about it.
    acknowledged_at = Column(DateTime, nullable=True)
    #: When THEY say it will arrive. Kept apart from anything the pharmacy
    #: guessed, and compared with what actually happened afterwards: a
    #: supplier who is reliably late is a different problem from one who is
    #: reliably short, and neither was measurable before.
    promised_date = Column(Date, nullable=True)
    supplier_note = Column(Text, default="")

    supplier = relationship("Supplier")
    items = relationship("PurchaseOrderItem", back_populates="order", cascade="all, delete-orphan")


class Rfq(Base, TenantMixin):
    """A request for a price, sent to several wholesalers at once.

    WHY THIS IS NOT THE `quotes` TABLE

    That one is a QUOTE THIS PHARMACY GIVES a customer, hanging off a CRM
    deal. This is the opposite direction: a pharmacy asking several suppliers
    what they would charge, and then comparing the answers. Sharing a table
    between the two would mean one row that is sometimes outbound and
    sometimes inbound, with half its columns null either way.

    WHY IT IS WORTH HAVING

    A purchase order names one supplier and a price somebody typed in. Where
    that price came from was a telephone call, remembered. Nothing recorded
    that three wholesalers were asked, what each said, or why the dearest was
    chosen — which is exactly what an owner asks about afterwards, and exactly
    what makes the difference between buying well and buying from whoever
    answered the phone.
    """
    __tablename__ = "rfqs"
    id = Column(Integer, primary_key=True)
    reference = Column(String(30), nullable=False, index=True)
    #: True when the nightly job raised it rather than a person. Shown on
    #: the screen, because a draft nobody remembers creating is a draft
    #: nobody trusts, and the answer to "who asked for this" is "nobody, a
    #: line ran out".
    raised_automatically = Column(Boolean, default=False)
    #: draft | sent | awaiting_approval | closed | cancelled
    status = Column(String(20), default="draft", index=True)
    notes = Column(Text, default="")
    #: When answers stop being accepted. A request with no closing date is one
    #: that is never compared, because there is always a reason to wait.
    closes_at = Column(DateTime, nullable=True)
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    sent_at = Column(DateTime, nullable=True)

    # WHO DECIDED WHERE THE MONEY GOES, AND WHO AGREED.
    #
    # Asking three wholesalers commits the pharmacy to nothing. Choosing
    # which one wins commits it to the money, so that is the decision that
    # carries a name and, over a value the pharmacy sets, a second one.
    awarded_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    awarded_at = Column(DateTime, nullable=True)
    #: Why the cheapest did not win. Required only when it did not, and asked
    #: for at the one moment anybody still knows the answer.
    award_reason = Column(Text, default="")
    approved_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    approved_at = Column(DateTime, nullable=True)
    #: What it was worth when it was approved. Without this, approving a
    #: small award and then changing it is a way to get anything signed off.
    approved_value = Column(Float, default=0.0)
    #: A refusal the buyer can act on. One with no reason produces the same
    #: proposal again tomorrow.
    award_refused_reason = Column(Text, default="")
    award_refused_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    award_refused_at = Column(DateTime, nullable=True)

    lines = relationship("RfqLine", back_populates="rfq",
                         cascade="all, delete-orphan")
    invited = relationship("RfqSupplier", back_populates="rfq",
                           cascade="all, delete-orphan")
    awarded_by = relationship("User", foreign_keys=[awarded_by_id])
    approved_by = relationship("User", foreign_keys=[approved_by_id])
    award_refused_by = relationship("User", foreign_keys=[award_refused_by_id])


class RfqLine(Base, TenantMixin):
    """One medicine being asked about, and how many."""
    __tablename__ = "rfq_lines"
    id = Column(Integer, primary_key=True)
    rfq_id = Column(Integer, ForeignKey("rfqs.id"), nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    quantity = Column(Integer, default=0)
    #: Which wholesaler won this line. Written when the award is PROPOSED,
    #: not held on somebody's screen, so that what a second person approves
    #: is what actually gets raised.
    chosen_rfq_supplier_id = Column(Integer, ForeignKey("rfq_suppliers.id"),
                                    nullable=True)

    rfq = relationship("Rfq", back_populates="lines")
    product = relationship("Product")
    chosen = relationship("RfqSupplier", foreign_keys=[chosen_rfq_supplier_id])


class RfqSupplier(Base, TenantMixin):
    """A wholesaler this request went to, and whether they answered."""
    __tablename__ = "rfq_suppliers"
    id = Column(Integer, primary_key=True)
    rfq_id = Column(Integer, ForeignKey("rfqs.id"), nullable=False, index=True)
    supplier_id = Column(Integer, ForeignKey("suppliers.id"), nullable=False)
    sent_at = Column(DateTime, nullable=True)
    #: The address it actually went to, kept rather than read off the supplier
    #: later, for the same reason a purchase order keeps its own.
    sent_to = Column(String(200), default="")
    responded_at = Column(DateTime, nullable=True)
    #: Who entered the answer. Until a supplier can sign in and type it
    #: themselves, somebody at the pharmacy writes down what they were told,
    #: and it matters who.
    recorded_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    #: True when the wholesaler typed it into their own link rather than
    #: reading it down the telephone to somebody here. A separate column
    #: because a null `recorded_by_id` cannot tell "they entered it" from "we
    #: do not know who did", and those are opposite levels of confidence.
    self_quoted = Column(Boolean, default=False)
    #: When their link was last opened. Separates a wholesaler who never saw
    #: the request from one who read it and has not answered.
    opened_at = Column(DateTime, nullable=True)
    declined = Column(Boolean, default=False)
    note = Column(Text, default="")

    rfq = relationship("Rfq", back_populates="invited")
    supplier = relationship("Supplier")
    recorded_by = relationship("User", foreign_keys=[recorded_by_id])
    quotes = relationship("RfqQuote", back_populates="invited",
                          cascade="all, delete-orphan")


class RfqQuote(Base, TenantMixin):
    """What one wholesaler said about one line."""
    __tablename__ = "rfq_quotes"
    id = Column(Integer, primary_key=True)
    rfq_supplier_id = Column(Integer, ForeignKey("rfq_suppliers.id"),
                             nullable=False, index=True)
    rfq_line_id = Column(Integer, ForeignKey("rfq_lines.id"),
                         nullable=False, index=True)
    unit_price = Column(Float, default=0.0)
    #: Whether they have it at all. A supplier who cannot supply is a real
    #: answer and a different one from an expensive supplier, and comparing
    #: on price alone hides it.
    available = Column(Boolean, default=True)
    lead_days = Column(Integer, nullable=True)
    note = Column(Text, default="")

    invited = relationship("RfqSupplier", back_populates="quotes")
    line = relationship("RfqLine")


class PurchaseOrderItem(Base, TenantMixin):
    __tablename__ = "purchase_order_items"
    id = Column(Integer, primary_key=True)
    order_id = Column(Integer, ForeignKey("purchase_orders.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    quantity_ordered = Column(Integer, default=0)
    quantity_received = Column(Integer, default=0)
    #: What the wholesaler says they will actually send, from their own
    #: acknowledgement. NULL until they say, which is not the same as nought:
    #: an unanswered line is not a refused one. Knowing on Monday that only
    #: sixty of the hundred are coming is the difference between ordering the
    #: rest elsewhere and finding out on Thursday when the van arrives.
    quantity_confirmed = Column(Integer, nullable=True)
    unit_cost = Column(Float, default=0.0)

    order = relationship("PurchaseOrder", back_populates="items")
    product = relationship("Product")



class SupplierContact(Base, TenantMixin):
    """One person at a wholesaler, of the several a pharmacy actually deals with.

    WHY A TABLE AND NOT THREE MORE COLUMNS

    `Supplier` carries one `contact_person`, one `phone` and one `email`, and
    a wholesaler has none of those things singular. Asked for plainly: "a
    supplier can have more than one email and phone number and contacts, so
    add that flexibility." At CAPS the person who takes an order, the person
    who answers a query about an invoice and the person who reschedules a
    delivery are three people, and a pharmacy that can only record one writes
    the other two in the notes field - where nothing can send to them, and
    nobody finds them under pressure.

    THE SUPPLIER'S OWN COLUMNS STAY, AND ARE THE PRIMARY.

    `supplier.email` is read in a dozen places - the order that goes out, the
    remittance, the portal invitation - and rewriting all of them to pick a
    row out of a list would be a large change that alters no behaviour for
    the pharmacies with one contact, which is most of them. So the row marked
    primary is MIRRORED onto those columns whenever it changes, and
    everything that reads the supplier keeps working while the screen gains
    the list. One fact, one place to read it from.
    """

    __tablename__ = "supplier_contacts"

    id = Column(Integer, primary_key=True)
    supplier_id = Column(Integer, ForeignKey("suppliers.id"), nullable=False,
                         index=True)
    name = Column(String(120), default="")
    #: What they are FOR - "Orders", "Accounts", "Deliveries", "Rep". Free
    #: text rather than a list: every wholesaler names these differently and
    #: a dropdown that does not hold their word gets answered with "Other".
    role = Column(String(60), default="")
    email = Column(String(120), default="")
    phone = Column(String(40), default="")
    #: THE ONE THE REST OF THE PRODUCT USES. Exactly one per supplier, kept
    #: true by `supplier_record.set_primary` rather than by a constraint: a
    #: partial unique index is not portable to SQLite, which the development
    #: database and every guard runs on.
    is_primary = Column(Boolean, default=False)
    notes = Column(String(300), default="")
    created_at = Column(DateTime, default=datetime.utcnow)

    supplier = relationship("Supplier")

class SupplierInvoice(Base, TenantMixin):
    """What the supplier says is owed, as against what we thought we ordered.

    The purchase order is our intention and the goods receipt is what arrived.
    Neither is a bill. Until this table existed the ledger raised the creditor
    from the order's own costs, which quietly assumes the supplier charged what
    we expected, so a price rise between ordering and delivery was absorbed
    without anybody seeing it, and a supplier who billed for twelve when ten
    arrived was paid for twelve.
    """
    __tablename__ = "supplier_invoices"
    id = Column(Integer, primary_key=True)
    #: The supplier's number, not ours. Two suppliers may well use the same one.
    invoice_number = Column(String(40), nullable=False, index=True)
    supplier_id = Column(Integer, ForeignKey("suppliers.id"), nullable=False, index=True)
    #: The order it bills for. Nullable: some invoices arrive for stock nobody
    #: raised an order against, and refusing to record those would push them
    #: back onto the spike on the counter, which is where they were before.
    order_id = Column(Integer, ForeignKey("purchase_orders.id"), nullable=True, index=True)
    invoice_date = Column(Date, default=date.today, index=True)
    due_date = Column(Date, nullable=True, index=True)
    #: As billed, gross of tax, in the invoice's own currency.
    total = Column(Float, default=0.0)
    vat_total = Column(Float, default=0.0)
    currency_code = Column(String(3), default="USD")
    #: unmatched | matched | queried | approved | paid
    #:
    #: `queried` is a real state, not a failure: a disputed invoice is not
    #: unmatched, and the difference between the two is whether anybody has
    #: telephoned the supplier yet.
    status = Column(String(20), default="unmatched", index=True)
    query_note = Column(Text, default="")
    approved_at = Column(DateTime, nullable=True)
    approved_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    posted_reference = Column(String(30), default="")
    notes = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

    # WHICH SHOP WAS BILLED, WHERE ONE SHOP WAS.
    #
    # The SUPPLIER has no branch and must not grow one: the same wholesaler
    # delivers to all three Care Xpress shops, and a supplier that belonged to
    # Chinamano would vanish from Lobengula's list the moment Lobengula
    # ordered from them. What belongs to a place is the BILL.
    #
    # NULL IS THE GROUP, and that is the common case rather than a leftover:
    # a wholesaler's monthly statement, an insurance premium, an accountant's
    # fee, and every invoice recorded before this column existed. The filter
    # in `branch_scope` keeps NULL rows for exactly that reason, so nothing
    # disappears from a screen on the day this ships - which matters on the
    # pharmacies that never asked for branch creditors at all.
    #
    # The LEDGER ENTRY behind an invoice still carries no branch, and that is
    # not an oversight to tidy up later. See `payables._post`: the goods were
    # already debited to the branch that received them, so booking the
    # creditor at a branch too would put the same purchase in two places.
    # This column says who was billed. It does not move any money.
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=True, index=True)

    #: NULL HERE MEANS THE GROUP, SO THE BOOT BACKFILL MUST LEAVE IT ALONE.
    #:
    #: `branches.ensure_backfilled` finds every model with a `branch_id` by
    #: `hasattr` and stamps all its NULLs with the default branch at startup.
    #: That is right for stock on a shelf, where a row belonging to no shop is
    #: stock that has vanished - and exactly wrong here, where it would brand
    #: every group-wide invoice as Central Avenue's on the first boot after
    #: this ships, silently and with no way back to what was true.
    __branch_optional__ = True

    #: THE INVOICE ITSELF, as the supplier issued it.
    #:
    #: The figures live in the columns above and in `items`; this is the
    #: paper they were keyed from. A creditor's query weeks later is
    #: settled by the document rather than by the keying - "your invoice
    #: says 1,240 and we have 1,204" is answered by opening it. The same
    #: store as a prescription and a transfer note's photographed sheet.
    document_id = Column(Integer, ForeignKey("script_documents.id"),
                         nullable=True)
    supplier = relationship("Supplier")
    order = relationship("PurchaseOrder")
    items = relationship("SupplierInvoiceItem", back_populates="invoice",
                         cascade="all, delete-orphan")


class SupplierInvoiceItem(Base, TenantMixin):
    """A billed line. Optional, and the match says so when they are absent.

    Entering every line off a wholesaler's invoice is real work, so a pharmacy
    is allowed to record the total alone. What it must not do is call that a
    three-way match, because a total that agrees can still hide two errors
    cancelling out.
    """
    __tablename__ = "supplier_invoice_items"
    id = Column(Integer, primary_key=True)
    invoice_id = Column(Integer, ForeignKey("supplier_invoices.id"), nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=True)
    #: What the invoice calls it, kept verbatim: matching by name is how an
    #: unrecognised line gets identified later.
    description = Column(String(200), default="")
    quantity = Column(Integer, default=0)
    unit_cost = Column(Float, default=0.0)
    line_total = Column(Float, default=0.0)

    invoice = relationship("SupplierInvoice", back_populates="items")
    product = relationship("Product")


class SupplierPayment(Base, TenantMixin):
    """Money going out. Before this, trade creditors only ever grew."""
    __tablename__ = "supplier_payments"
    id = Column(Integer, primary_key=True)
    supplier_id = Column(Integer, ForeignKey("suppliers.id"), nullable=False, index=True)
    paid_on = Column(Date, default=date.today, index=True)
    amount = Column(Float, default=0.0)
    #: bank | cash | ecocash | cheque
    method = Column(String(20), default="bank")
    reference = Column(String(60), default="")
    currency_code = Column(String(3), default="USD")
    posted_reference = Column(String(30), default="")
    notes = Column(Text, default="")
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    #: THE RECEIPT, OR THE BANK'S PROOF THAT THE MONEY WENT.
    #:
    #: The other half of a creditor's file: the invoice says what was
    #: owed and this says it was paid. A supplier chasing an invoice that
    #: is already settled is answered by sending this back to them.
    document_id = Column(Integer, ForeignKey("script_documents.id"),
                         nullable=True)
    supplier = relationship("Supplier")
    allocations = relationship("SupplierPaymentAllocation", back_populates="payment",
                               cascade="all, delete-orphan")


class SupplierPaymentAllocation(Base, TenantMixin):
    """Which invoice a payment settled.

    Kept separate from the payment because one transfer routinely settles five
    invoices, and a remittance advice the supplier can reconcile is the whole
    reason to record it at that grain. An unallocated payment is still a real
    payment; it sits against the supplier until somebody says what it was for.
    """
    __tablename__ = "supplier_payment_allocations"
    id = Column(Integer, primary_key=True)
    payment_id = Column(Integer, ForeignKey("supplier_payments.id"), nullable=False, index=True)
    invoice_id = Column(Integer, ForeignKey("supplier_invoices.id"), nullable=False, index=True)
    amount = Column(Float, default=0.0)

    payment = relationship("SupplierPayment", back_populates="allocations")
    invoice = relationship("SupplierInvoice")


class RegisterEntry(Base, TenantMixin):
    """Electronic schedule register, immutable log for S5/S6 substances."""
    __tablename__ = "register_entries"
    id = Column(Integer, primary_key=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    schedule = Column(Integer, nullable=False)
    entry_type = Column(String(20), nullable=False)  # dispense | receive | adjustment
    quantity_delta = Column(Integer, nullable=False)
    balance_after = Column(Integer, default=0)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=True)
    doctor_id = Column(Integer, ForeignKey("doctors.id"), nullable=True)
    prescription_item_id = Column(Integer, ForeignKey("prescription_items.id"), nullable=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    reference = Column(String(60), default="")
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    #: WHICH SHOP'S REGISTER THIS LINE IS IN.
    #:
    #: An inspector asks ONE shop for its S5/S6 register and a group
    #: answer is not an answer. Note for whoever reads this next:
    #: `balance_after` is a running total and is still computed across
    #: the group, so a per-shop register reads correct line by line and
    #: its balance column does not. Fixing that is a separate piece of
    #: work and it is deliberately not pretended here.
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=True, index=True)

    product = relationship("Product")
    patient = relationship("Patient")
    doctor = relationship("Doctor")
    user = relationship("User")


# ==================== CRM ====================

class Company(Base, TenantMixin):
    """A corporate account, clinic, old-age home, employer, wholesale buyer."""
    __tablename__ = "companies"
    id = Column(Integer, primary_key=True)
    name = Column(String(160), nullable=False, index=True)
    account_type = Column(String(30), default="business")  # clinic | old_age_home | employer | wholesale | business
    phone = Column(String(30), default="")
    email = Column(String(120), default="")
    address = Column(Text, default="")
    vat_number = Column(String(30), default="")
    credit_terms_days = Column(Integer, default=30)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    status = Column(String(20), default="active")  # active | prospect | dormant
    notes = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow)

    owner = relationship("User")
    contacts = relationship("Contact", back_populates="company")


class Contact(Base, TenantMixin):
    """A person in the CRM. A lead, a corporate contact, or a linked patient."""
    __tablename__ = "contacts"
    id = Column(Integer, primary_key=True)
    first_name = Column(String(80), nullable=False)
    last_name = Column(String(80), nullable=False, index=True)
    job_title = Column(String(120), default="")
    email = Column(String(120), default="")
    phone = Column(String(30), default="")
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=True)
    lifecycle_stage = Column(String(20), default="lead")  # lead | qualified | customer | lost
    source = Column(String(40), default="")  # walk_in | referral | website | campaign | event
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    marketing_opt_in = Column(Boolean, default=False)
    notes = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow)

    company = relationship("Company", back_populates="contacts")
    patient = relationship("Patient")
    owner = relationship("User")


class Lead(Base, TenantMixin):
    """An unqualified enquiry, converts into Account + Contact + Opportunity."""
    __tablename__ = "leads"
    id = Column(Integer, primary_key=True)
    first_name = Column(String(80), nullable=False)
    last_name = Column(String(80), nullable=False, index=True)
    company_name = Column(String(160), default="")
    job_title = Column(String(120), default="")
    email = Column(String(120), default="", index=True)
    phone = Column(String(30), default="")
    source = Column(String(40), default="")     # web | referral | event | campaign | walk_in | phone
    status = Column(String(20), default="new")  # new | working | nurturing | converted | disqualified
    rating = Column(String(10), default="cold")  # hot | warm | cold — derived from score
    score = Column(Integer, default=0)
    estimated_value = Column(Float, default=0.0)
    interest = Column(Text, default="")
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    campaign_id = Column(Integer, ForeignKey("campaigns.id"), nullable=True)
    marketing_opt_in = Column(Boolean, default=False)
    disqualified_reason = Column(String(200), default="")
    converted_at = Column(DateTime, nullable=True)
    converted_company_id = Column(Integer, ForeignKey("companies.id"), nullable=True)
    converted_contact_id = Column(Integer, ForeignKey("contacts.id"), nullable=True)
    converted_deal_id = Column(Integer, ForeignKey("deals.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

    owner = relationship("User")
    campaign = relationship("Campaign")


class DealItem(Base, TenantMixin):
    """A product line on an opportunity. The deal value is the sum of its lines."""
    __tablename__ = "deal_items"
    id = Column(Integer, primary_key=True)
    deal_id = Column(Integer, ForeignKey("deals.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=True)
    description = Column(String(220), default="")
    quantity = Column(Integer, default=1)
    unit_price = Column(Float, default=0.0)
    discount_percent = Column(Float, default=0.0)
    line_total = Column(Float, default=0.0)

    deal = relationship("Deal", back_populates="items")
    product = relationship("Product")


class Quote(Base, TenantMixin):
    """A versioned quotation generated from an opportunity."""
    __tablename__ = "quotes"
    id = Column(Integer, primary_key=True)
    quote_number = Column(String(30), nullable=False, index=True)
    deal_id = Column(Integer, ForeignKey("deals.id"), nullable=False)
    version = Column(Integer, default=1)
    status = Column(String(20), default="draft")  # draft | sent | accepted | declined | expired
    valid_until = Column(Date, nullable=True)
    subtotal = Column(Float, default=0.0)
    vat_amount = Column(Float, default=0.0)
    total = Column(Float, default=0.0)
    terms = Column(Text, default="")
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    sent_at = Column(DateTime, nullable=True)
    decided_at = Column(DateTime, nullable=True)

    deal = relationship("Deal")
    created_by = relationship("User")


class EmailTemplate(Base, TenantMixin):
    """Reusable message templates for campaigns and ticket replies."""
    __tablename__ = "email_templates"
    id = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=False)
    category = Column(String(30), default="general")  # campaign | ticket | deal | general
    channel = Column(String(10), default="email")
    subject = Column(String(200), default="")
    body = Column(Text, default="")
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    created_by = relationship("User")


class AutomationRule(Base, TenantMixin):
    """Declarative CRM automation, assignment, escalation and lead scoring."""
    __tablename__ = "automation_rules"
    id = Column(Integer, primary_key=True)
    name = Column(String(160), nullable=False)
    rule_type = Column(String(30), nullable=False)  # lead_assignment | lead_scoring | ticket_assignment | ticket_escalation | deal_task
    trigger_field = Column(String(60), default="")   # e.g. source, category, priority, stage
    trigger_value = Column(String(120), default="")  # matched case-insensitively; blank = any
    action = Column(String(30), default="")          # assign | score | escalate | create_task
    action_value = Column(String(160), default="")   # user id, score delta, priority, task subject
    active = Column(Boolean, default=True)
    sort_order = Column(Integer, default=100)
    times_fired = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)


class Deal(Base, TenantMixin):
    """A sales opportunity, supply contract, wellness programme, chronic delivery."""
    __tablename__ = "deals"
    id = Column(Integer, primary_key=True)
    title = Column(String(180), nullable=False)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=True)
    contact_id = Column(Integer, ForeignKey("contacts.id"), nullable=True)
    value = Column(Float, default=0.0)
    stage = Column(String(20), default="new", index=True)  # new|qualified|proposal|negotiation|won|lost
    probability = Column(Integer, default=10)
    expected_close_date = Column(Date, nullable=True)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    source = Column(String(40), default="")
    notes = Column(Text, default="")
    lost_reason = Column(String(200), default="")
    campaign_id = Column(Integer, ForeignKey("campaigns.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    closed_at = Column(DateTime, nullable=True)

    company = relationship("Company")
    contact = relationship("Contact")
    owner = relationship("User")
    campaign = relationship("Campaign")
    items = relationship("DealItem", back_populates="deal",
                         cascade="all, delete-orphan", order_by="DealItem.id")


class Activity(Base, TenantMixin):
    """A call, meeting, task or note against any CRM record."""
    __tablename__ = "activities"
    id = Column(Integer, primary_key=True)
    activity_type = Column(String(20), default="note")  # call | meeting | task | note | email
    subject = Column(String(200), nullable=False)
    body = Column(Text, default="")
    due_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=True)
    contact_id = Column(Integer, ForeignKey("contacts.id"), nullable=True)
    deal_id = Column(Integer, ForeignKey("deals.id"), nullable=True)
    ticket_id = Column(Integer, ForeignKey("tickets.id"), nullable=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    owner = relationship("User")
    company = relationship("Company")
    contact = relationship("Contact")
    deal = relationship("Deal")


class Campaign(Base, TenantMixin):
    """A marketing campaign to a data-driven segment of patients/contacts."""
    __tablename__ = "campaigns"
    id = Column(Integer, primary_key=True)
    name = Column(String(160), nullable=False)
    channel = Column(String(10), default="sms")  # sms | email
    segment = Column(String(40), default="all_patients")
    subject = Column(String(200), default="")
    body = Column(Text, default="")
    status = Column(String(20), default="draft")  # draft | sent
    audience_size = Column(Integer, default=0)
    sent_count = Column(Integer, default=0)
    failed_count = Column(Integer, default=0)
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    sent_at = Column(DateTime, nullable=True)

    created_by = relationship("User")


class Ticket(Base, TenantMixin):
    """A customer-service / help-desk ticket with an SLA target."""
    __tablename__ = "tickets"
    id = Column(Integer, primary_key=True)
    ticket_number = Column(String(30), nullable=False, index=True)
    subject = Column(String(200), nullable=False)
    description = Column(Text, default="")
    category = Column(String(30), default="query")  # query | complaint | refund | script_issue | delivery | stock | other
    priority = Column(String(10), default="normal")  # low | normal | high | urgent
    status = Column(String(20), default="open", index=True)  # open | pending | resolved | closed
    channel = Column(String(20), default="walk_in")  # walk_in | phone | email | sms | web
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=True)
    contact_id = Column(Integer, ForeignKey("contacts.id"), nullable=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=True)
    assigned_to_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    due_at = Column(DateTime, nullable=True)
    first_response_at = Column(DateTime, nullable=True)
    resolved_at = Column(DateTime, nullable=True)
    satisfaction = Column(Integer, nullable=True)  # 1-5 CSAT

    patient = relationship("Patient")
    contact = relationship("Contact")
    company = relationship("Company")
    assigned_to = relationship("User", foreign_keys=[assigned_to_id])
    created_by = relationship("User", foreign_keys=[created_by_id])
    messages = relationship("TicketMessage", back_populates="ticket",
                            cascade="all, delete-orphan", order_by="TicketMessage.created_at")


class TicketMessage(Base, TenantMixin):
    __tablename__ = "ticket_messages"
    id = Column(Integer, primary_key=True)
    ticket_id = Column(Integer, ForeignKey("tickets.id"), nullable=False)
    author_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    from_customer = Column(Boolean, default=False)
    internal_note = Column(Boolean, default=False)
    body = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    ticket = relationship("Ticket", back_populates="messages")
    author = relationship("User")


class AuditLog(Base, TenantMixin):
    """Immutable per-user action log for every state-changing API call."""
    __tablename__ = "audit_logs"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    username = Column(String(50), default="", index=True)
    action = Column(String(10), nullable=False)       # HTTP method
    path = Column(String(200), nullable=False)
    summary = Column(String(200), default="")         # human-readable description
    status_code = Column(Integer, default=0)
    ip_address = Column(String(45), default="")

    # Who was REALLY doing this.
    #
    # When head office signs in as a branch user to see what they see, every
    # row they write would otherwise be attributed to that user, so the trail
    # would say a cashier in Bulawayo voided a sale at two in the morning when
    # it was actually somebody at head office. An impersonated action has to
    # name both people or the audit log is actively misleading, which is worse
    # than not having one.
    acted_as_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    acted_as = Column(String(50), default="")

    #: WHO WAS STANDING AT THE KEYBOARD, as distinct from whose session it was.
    #:
    #: A till is signed in when the shop opens and used by whoever is free, so
    #: `user_id` answers "which machine's session" and not "who did this". On
    #: a busy counter those are different people several times an hour, and
    #: before this the trail only ever had the first one.
    #:
    #: Not the same fact as `acted_as_id` above, which is impersonation: head
    #: office signing in AS a branch user. This is one real session with the
    #: keyboard changing hands inside it.
    actor_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    actor_name = Column(String(80), default="")
    #: HOW SURE WE ARE, which is a separate question from who.
    #:
    #:   session    nobody named themselves; this is the signed-in user, and
    #:              before this column existed that is what every row was.
    #:   confirmed  tapped a name and entered their own code.
    #:   named      tapped a name with no code checked, because the line was
    #:              down and a code cannot be verified without the server.
    #:              The same trade `Dispensing.pharmacist_initial` makes, and
    #:              recorded rather than hidden - refusing to trade offline is
    #:              the wrong answer, and so is pretending it was confirmed.
    #:   unreadable a token arrived that could not be resolved.
    #:
    #: "Who did it" is a fact the record needs. "How do we know" is a question
    #: only the trail is ever asked, which is why it lives here and nowhere
    #: else.
    actor_basis = Column(String(12), default="")
    #: WHAT THE ACT WAS WORTH, and which bounded authority it was taken
    #: under. Both nullable, and null is the honest answer for the whole
    #: history: before these existed the trail recorded that a sale was
    #: voided and never what it was worth.
    #:
    #: THEY EXIST TO MAKE A DAILY ALLOWANCE BINDING. `PermissionGrant` has
    #: carried `daily_limit` since it was written - "may void a sale under
    #: twenty dollars, and no more than a hundred dollars of voids in a day"
    #: - and the second half of that sentence could never be enforced,
    #: because a day's spending can only be measured from the one record
    #: that spans every screen the capability is exercised from. That is
    #: this table, and it carried no figure. So every daily limit any
    #: pharmacy ever set was compared against nothing and passed. See
    #: `permissions._used_today`, which is written to read exactly these two
    #: columns and returned "cannot say" until they existed.
    #:
    #: Set from `request.state` by the dependency that checked the ceiling,
    #: so the figure recorded is the same one the decision was made on
    #: rather than a second reading of it.
    amount = Column(Float, nullable=True)
    #: Which bounded authority or protected action this was taken under -
    #: a `permissions` capability where a figure was weighed, a `stepup`
    #: action key where a grant was spent. Two namespaces in one column
    #: deliberately: every reader of it asks the same question, which is
    #: "which protected thing was this", and splitting them would mean every
    #: reader checking both.
    capability = Column(String(50), nullable=True, index=True)
    #: WHICH MACHINE, where the shop has vouched for one.
    #:
    #: Null for a browser, for a machine not enrolled, and for the whole
    #: history - all of which read as "not recorded" rather than as nowhere.
    #:
    #: It exists for one screen: the notice that tells somebody their own
    #: code was used, and where. A watched code is otherwise unprovable -
    #: four digits typed at a counter can be read over a shoulder, and the
    #: trail then becomes CONFIDENTLY wrong rather than absent, which is
    #: worse. The only person who can tell a real entry from a stolen one is
    #: the person whose code it is, and they can only do it if they are told
    #: where and when. "Your code was used at Front counter 1 at 14:02" is a
    #: sentence somebody either recognises or does not.
    terminal_id = Column(Integer, ForeignKey("terminals.id"), nullable=True,
                         index=True)

    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    #: WHERE THE ACTION WAS TAKEN. An audit log that cannot be read per
    #: shop is one a branch manager cannot use: at twenty branches the
    #: question is never "who did this" in the abstract, it is "who did
    #: this here".
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=True, index=True)

    # Two columns point at users now, who the action was recorded against,
    # and who was really doing it, so the join has to say which one it means.
    user = relationship("User", foreign_keys=[user_id])
    acted_as_user = relationship("User", foreign_keys=[acted_as_id])
    actor = relationship("User", foreign_keys=[actor_id])


class FiscalDay(Base, TenantMixin):
    """A trading day as the revenue authority sees it.

    Fiscalisation regimes work in days: you open one, submit receipts against
    it, and close it with totals (the Z-report). Receipt counters reset per day;
    the global counter never does.
    """
    __tablename__ = "fiscal_days"
    id = Column(Integer, primary_key=True)
    day_number = Column(Integer, nullable=False, index=True)
    device_id = Column(String(40), default="")
    opened_at = Column(DateTime, default=datetime.utcnow)
    closed_at = Column(DateTime, nullable=True)
    status = Column(String(20), default="open")     # open | closed | submitted | rejected
    receipt_count = Column(Integer, default=0)
    total_sales = Column(Float, default=0.0)        # base currency
    total_vat = Column(Float, default=0.0)
    total_credit_notes = Column(Float, default=0.0)
    submitted_at = Column(DateTime, nullable=True)
    response_ref = Column(String(80), default="")
    error = Column(Text, default="")

    receipts = relationship("FiscalReceipt", back_populates="fiscal_day")


class FiscalReceipt(Base, TenantMixin):
    """The fiscal record of one sale — immutable once accepted.

    `previous_hash` chains each receipt to the one before it, so removing or
    editing a receipt after the fact breaks the chain and is detectable. This
    is the core of every fiscal-device regime and is why a fiscalised sale can
    never be voided — it is reversed with a credit note instead.
    """
    __tablename__ = "fiscal_receipts"
    id = Column(Integer, primary_key=True)
    sale_id = Column(Integer, ForeignKey("sales.id"), nullable=False, index=True)
    fiscal_day_id = Column(Integer, ForeignKey("fiscal_days.id"), nullable=False, index=True)
    receipt_type = Column(String(20), default="sale")   # sale | credit_note
    receipt_counter = Column(Integer, default=0)        # resets each fiscal day
    global_counter = Column(Integer, default=0)         # never resets
    currency_code = Column(String(5), default="")
    total = Column(Float, default=0.0)
    vat_amount = Column(Float, default=0.0)
    previous_hash = Column(String(64), default="")
    receipt_hash = Column(String(64), default="", index=True)
    signature = Column(Text, default="")
    qr_data = Column(Text, default="")
    verification_url = Column(String(300), default="")
    # queued keeps the till trading while the authority is unreachable
    status = Column(String(20), default="queued")       # queued | submitted | accepted | rejected
    attempts = Column(Integer, default=0)
    submitted_at = Column(DateTime, nullable=True)
    response_code = Column(String(40), default="")
    response_message = Column(Text, default="")
    reverses_receipt_id = Column(Integer, ForeignKey("fiscal_receipts.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

    sale = relationship("Sale")
    fiscal_day = relationship("FiscalDay", back_populates="receipts")


class ExchangeRate(Base, TenantMixin):
    """A dated exchange rate against the base currency.

    Rates are appended, never edited, so a sale settled last week keeps the rate
    that applied at the time. In a fast-moving currency that is the difference
    between books that reconcile and books that do not.

    `units_per_base` is how the rate is actually quoted on the street: how many
    units of this currency buy one unit of the base. 26 ZiG to the USD is 26.0.
    """
    __tablename__ = "exchange_rates"
    id = Column(Integer, primary_key=True)
    currency_code = Column(String(5), nullable=False, index=True)
    units_per_base = Column(Float, nullable=False)
    effective_from = Column(DateTime, default=datetime.utcnow, index=True)
    source = Column(String(40), default="manual")
    note = Column(String(200), default="")
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    created_by = relationship("User")


class SaleTender(Base, TenantMixin):
    """One payment against a sale.

    A sale can be settled with several of these at once — part USD cash, part
    ZiG cash, part card, which is ordinary behaviour in a dual-currency market.
    Each records the rate used so the base-currency value never drifts.
    """
    __tablename__ = "sale_tenders"
    id = Column(Integer, primary_key=True)
    sale_id = Column(Integer, ForeignKey("sales.id"), nullable=False, index=True)
    method = Column(String(20), default="cash")      # cash | card | mobile_money | medical_aid | loyalty
    currency_code = Column(String(5), nullable=False)
    amount = Column(Float, default=0.0)              # as handed over, in that currency
    rate_used = Column(Float, default=1.0)           # units of this currency per base
    amount_in_base = Column(Float, default=0.0)
    is_change = Column(Boolean, default=False)       # change given back, held as a negative tender
    reference = Column(String(60), default="")       # auth code, EcoCash reference…
    # WHICH ecocash, WHICH bank. The wallet used to be parsed back out of the
    # first word of `reference`, which meant a cashier typing "Ecocash-0779"
    # moved the money to a wallet the pharmacy does not have — silently, and
    # only on the screen that did the parsing. It is a fact about the payment,
    # so it is a column. See PaymentInstrument.
    instrument = Column(String(30), default="", index=True)
    #: The instrument row behind that code, so its NAME can be served.
    #:
    #: WHY THE CODE ON ITS OWN WAS A BUG ON EVERY SCREEN.
    #:
    #: `instrument` holds a code — `cash_usd`, `ecocash`, `medical_aid` — and
    #: `PaymentInstrument.name` holds what a person calls it, "Cash (USD)".
    #: `howPaid.ts` printed the code, believing it to be a label, so the till's
    #: register, the shift screens and the takings sheet all read `cash_usd` in
    #: the column headed How. The front end could not have known better: the
    #: label was never sent.
    #:
    #: A relationship rather than a foreign key, because that is what the
    #: existing shape allows: the code is unique PER PHARMACY
    #: (`uq_instrument_code`), two shops have their own `cash_usd` row, and a
    #: tender belongs to one of them. Both halves of that are in the join, so a
    #: tender can never pick up another pharmacy's name for the same code.
    #:
    #: `viewonly`, deliberately. This is a way of reading the name, not a way
    #: of changing which instrument a payment was on — that is the `instrument`
    #: column and must stay the only writer.
    instrument_row = relationship(
        "PaymentInstrument",
        primaryjoin=(
            "and_(foreign(SaleTender.instrument) == PaymentInstrument.code,"
            " foreign(SaleTender.pharmacy_id) == PaymentInstrument.pharmacy_id)"),
        viewonly=True, uselist=False, lazy="selectin",
    )

    @property
    def instrument_name(self) -> str:
        """What a person calls the thing this money arrived on.

        Empty when the payment names no instrument, which is most older
        records; empty too when the code names a row this pharmacy does not
        have, which is a tidier answer than a code on a screen.
        """
        row = self.instrument_row
        return (row.name or "") if row is not None else ""
    #: The drawer this particular payment went into.
    #:
    #: WHY IT IS NOT ENOUGH TO ASK THE SALE.
    #:
    #: A sale carries one drawer and a part payment is collected twice. The
    #: patient finds eighteen of fifty-five on Tuesday at Rudo's till and comes
    #: back for the balance on Thursday, when Tanaka is on the counter. The
    #: thirty-seven goes into Tanaka's drawer and the sale still says Rudo's,
    #: so Rudo's run is over by thirty-seven on a day she did not work and
    #: Tanaka's is short by it.
    #:
    #: NULL on every tender written before this column existed. The cash-up
    #: falls back to the sale's drawer for those, which is what it used to do
    #: for all of them, so nothing moves on historical data.
    shift_id = Column(Integer, ForeignKey("shifts.id"), nullable=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    sale = relationship("Sale", back_populates="tenders")


class Shift(Base, TenantMixin):
    """Cashier shift with opening float and end-of-shift cash-up."""
    __tablename__ = "shifts"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    opened_at = Column(DateTime, default=datetime.utcnow)
    closed_at = Column(DateTime, nullable=True)
    #: WHAT WAS IN THE DRAWER WHEN TRADING STARTED, OR NOTHING IF NOBODY
    #: COUNTED IT.
    #:
    #: Null is a real answer here and it is not the same as zero. Most of the
    #: pharmacies this is installed in open the drawer by hand and start with
    #: whatever last night left in it, and the cashier is not always in a
    #: position to count it before the first customer. A figure typed to get
    #: past a form is not a control: it makes the end-of-day variance a
    #: measurement against a fiction, and every count then looks either fine
    #: or catastrophic for reasons that have nothing to do with the money.
    #:
    #: So the uncounted case is carried as itself, and every screen that
    #: reports it says so in words. The one thing it must never become is
    #: 0.00, which reads as "the drawer started empty" and is a statement
    #: nobody made.
    opening_float = Column(Float, nullable=True)
    #: WHAT WAS IN THE DRAWER WHEN IT WAS COUNTED - OR NOTHING, IF IT WAS NOT.
    #:
    #: Defaulted to 0.0 and read, on the cash office list, as "Counted $0.00"
    #: against every drawer still trading. That is not an empty cell; it is the
    #: figure a drawer gets when somebody counted it and found it empty, which
    #: on a till that has taken money all morning is an accusation.
    counted_cash = Column(Float, nullable=True)
    #: WHAT SHOULD BE IN THE DRAWER, AND BY HOW MUCH IT IS OUT - OR NOTHING.
    #:
    #: These two are the verdict, and they only exist once somebody has
    #: counted. Until then there is no expected figure and no variance, and a
    #: default of 0.0 made a drawer that had never been near a count report
    #: "expected $0.00, over/short $0.00" - which reads as a drawer that was
    #: counted and found exactly right. They carry nothing instead, and
    #: `counted_at` is what says whether a verdict exists at all.
    expected_cash = Column(Float, nullable=True)
    variance = Column(Float, nullable=True)
    card_total = Column(Float, default=0.0)
    medical_aid_total = Column(Float, default=0.0)
    sales_count = Column(Integer, default=0)
    notes = Column(Text, default="")
    status = Column(String(10), default="open")  # open | closed

    # Which drawer, on which till, on which run. The incumbent keys its whole
    # cash-up on these three and it is the right key: a till can be cashed up
    # more than once a day, and two people can share one till across a
    # handover, so "today's takings" is not a unit anyone can reconcile.
    till_no = Column(String(10), default="")
    run_number = Column(Integer, default=0, index=True)
    draw_no = Column(String(10), default="")
    branch_id = Column(Integer, ForeignKey("branches.id"), index=True)
    # The full reconciliation as counted, including the denomination breakdown.
    # "The drawer was 12 short" is not a useful record without knowing whether
    # that was one missing twenty and eight extra singles.
    cashup_json = Column(Text, default="")
    counted_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    counted_at = Column(DateTime, nullable=True)
    # Two columns now point at users, whose shift it is, and who counted
    # the drawer, so the join has to say which one it means.
    user = relationship("User", foreign_keys=[user_id])
    counted_by = relationship("User", foreign_keys=[counted_by_id])


class StockBatch(Base, TenantMixin):
    """A received lot of a product with its own expiry date. FEFO consumption."""
    __tablename__ = "stock_batches"
    id = Column(Integer, primary_key=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    batch_number = Column(String(60), nullable=False)
    expiry_date = Column(Date, nullable=True, index=True)
    quantity_received = Column(Integer, default=0)
    quantity_remaining = Column(Integer, default=0)
    unit_cost = Column(Float, default=0.0)
    reference = Column(String(60), default="")
    received_at = Column(DateTime, default=datetime.utcnow)
    # Stock is held per branch. A batch without one is stock nobody can locate.
    branch_id = Column(Integer, ForeignKey("branches.id"), index=True)

    #: "available" or "quarantined". Goods still owned that may not go out.
    #:
    #: Expired stock was already unsellable, because the FEFO walk filters on
    #: the date. That achieves the safety outcome and nothing else: the stock
    #: is invisible rather than held. Nobody can list what is quarantined,
    #: nobody is asked to do anything about it, and a batch pulled for damage
    #: or a recall had no way to be marked at all — the recall module's own
    #: docstring says it reports "how much is still on the shelf to
    #: quarantine", a verb that did not exist.
    #:
    #: Quarantined stock is STILL COUNTED as owned. The pharmacy paid for it
    #: and it is on a shelf; taking it out of the valuation would be writing
    #: it off, which is a separate decision with a credit note behind it. It
    #: is held apart from what can be dispensed, which is a different thing
    #: from being gone.
    status = Column(String(16), default="available", nullable=False, index=True)
    quarantined_at = Column(DateTime, nullable=True)
    quarantined_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    #: Why, from services/stock_reasons. "expired" where the sweep did it.
    quarantine_reason = Column(String(20), default="")
    quarantine_note = Column(String(200), default="")

    product = relationship("Product")
    quarantined_by = relationship("User")

    @property
    def held(self) -> bool:
        """Owned, on a shelf, and not allowed out."""
        return (self.status or "available") == "quarantined"


class BatchAllocation(Base, TenantMixin):
    """Which batch(es) a stock-out drew from, enables exact void restoration."""
    __tablename__ = "batch_allocations"
    id = Column(Integer, primary_key=True)
    batch_id = Column(Integer, ForeignKey("stock_batches.id"), nullable=False)
    sale_item_id = Column(Integer, ForeignKey("sale_items.id"), nullable=True, index=True)
    quantity = Column(Integer, nullable=False)
    reference = Column(String(60), default="")
    created_at = Column(DateTime, default=datetime.utcnow)

    batch = relationship("StockBatch")
    sale_item = relationship("SaleItem", backref="allocations")


class Repack(Base, TenantMixin):
    """A manufacturer's bulk pack broken down into smaller ones.

    WHY A PHARMACY DOES THIS AT ALL

    Most of what a counter sticks a typed label on arrived in a tin of a
    thousand. Paracetamol, amoxicillin, chlorpheniramine: the manufacturer
    sells the pharmacy a drum and the patient buys twenty. Somebody counts
    twenty into a bag, writes on it, and hands it over - and until now the
    system knew nothing about any of it. The thousand stayed a thousand on
    the shelf figure until a stocktake found it short, and the twenty was a
    sticker typed out by hand with no medicine behind it.

    WHY IT IS NOT A STOCK ADJUSTMENT, WHICH IS WHAT IT LOOKS LIKE

    Two adjustments - a thousand off the drum, a thousand onto the pack line -
    are two unexplained corrections a month apart in the movement list, and
    either one alone is a shrinkage. They are one act: this row is what says
    so, and it is what lets the label be printed again next week without
    anybody counting anything twice.

    THE UNITS ARE UNITS ON BOTH SIDES. `Product.quantity_on_hand` counts
    DISPENSABLE UNITS, not packs - a drum of 1,000 is 1,000. So making fifty
    packs of twenty moves a thousand units from one line to the other and the
    count is conserved exactly. `pack_size` is what one of the new line's
    packs holds, and it is written on this row as well as on the product
    because a product's pack size can be edited afterwards and this is a
    record of what was actually counted into a bag on the day.
    """
    __tablename__ = "repacks"
    id = Column(Integer, primary_key=True)
    #: The drum it came out of, and the line it went on to. Never the same
    #: product: a pack made from itself is stock going round in a circle.
    from_product_id = Column(Integer, ForeignKey("products.id"),
                             nullable=False, index=True)
    to_product_id = Column(Integer, ForeignKey("products.id"),
                           nullable=False, index=True)
    pack_size = Column(Integer, nullable=False)
    packs_made = Column(Integer, nullable=False)
    #: `packs_made * pack_size`, written down rather than recomputed, because
    #: this is the number that left the drum and the arithmetic behind it is
    #: what an auditor is checking.
    units_taken = Column(Integer, nullable=False)
    #: The batch the units were drawn from, carried onto the new packs. A
    #: recall reaches a repack only if this follows the medicine across.
    batch_number = Column(String(60), default="")
    expiry_date = Column(Date, nullable=True)
    #: What goes on the sticker. Usually "As directed" on an over-the-counter
    #: pack, which is why it is not required.
    directions = Column(String(200), default="")
    reference = Column(String(60), default="", index=True)
    made_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    made_at = Column(DateTime, default=datetime.utcnow, index=True)

    from_product = relationship("Product", foreign_keys=[from_product_id])
    to_product = relationship("Product", foreign_keys=[to_product_id])
    made_by = relationship("User")


class Message(Base, TenantMixin):
    """Outbound patient communication: repeat reminders, birthdays, free-type."""
    __tablename__ = "messages"
    id = Column(Integer, primary_key=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False)
    channel = Column(String(10), nullable=False, default="sms")  # sms | email
    message_type = Column(String(20), default="custom")  # repeat | birthday | custom | auto_refill
    subject = Column(String(200), default="")
    body = Column(Text, default="")
    status = Column(String(20), default="pending")  # pending | sent | failed
    detail = Column(String(200), default="")
    scheduled_for = Column(DateTime, default=datetime.utcnow)
    sent_at = Column(DateTime, nullable=True)
    campaign_id = Column(Integer, ForeignKey("campaigns.id"), nullable=True)

    patient = relationship("Patient")


# ---------------------------------------------------------------------------
# Pre-authorisation
#
# An authorisation is not a number to file against a claim — it is a promise
# with an expiry date and a balance. A pharmacy that stores only the number will
# dispense against an authorisation that has run out or lapsed, and find out
# when the claim is rejected weeks later. So what was authorised and what has
# been drawn against it are both tracked, and the draw is what the claim checks.
# ---------------------------------------------------------------------------

class Authorisation(Base, TenantMixin):
    __tablename__ = "authorisations"
    id = Column(Integer, primary_key=True)
    reference = Column(String(40), nullable=False, index=True)
    authorisation_number = Column(String(60), default="", index=True)  # the funder's own
    funder_id = Column(String(40), default="", index=True)
    switch_id = Column(String(40), default="")
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=True)
    policy_number = Column(String(40), default="")
    dependent_code = Column(String(10), default="")
    product_id = Column(Integer, ForeignKey("products.id"), nullable=True)
    description = Column(String(200), default="")
    icd10_code = Column(String(12), default="")
    motivation = Column(Text, default="")             # why it is being asked for

    requested_quantity = Column(Float, default=0.0)
    approved_quantity = Column(Float, default=0.0)
    requested_amount = Column(Float, default=0.0)
    approved_amount = Column(Float, default=0.0)
    currency_code = Column(String(5), default="USD")

    valid_from = Column(Date, nullable=True)
    valid_to = Column(Date, nullable=True)
    # requested | approved | partial | declined | expired | exhausted | cancelled
    status = Column(String(20), default="requested", index=True)
    decision_reason = Column(Text, default="")
    conditions = Column(Text, default="")

    switch_reference = Column(String(60), default="")
    transaction_id = Column(String(40), default="")
    requested_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    decided_at = Column(DateTime, nullable=True)

    patient = relationship("Patient")
    product = relationship("Product")
    requested_by = relationship("User")
    uses = relationship("AuthorisationUse", back_populates="authorisation",
                        cascade="all, delete-orphan")


class AuthorisationUse(Base, TenantMixin):
    """One draw against an authorisation, so the remaining balance is a fact."""
    __tablename__ = "authorisation_uses"
    id = Column(Integer, primary_key=True)
    authorisation_id = Column(Integer, ForeignKey("authorisations.id"), nullable=False, index=True)
    quantity = Column(Float, default=0.0)
    amount = Column(Float, default=0.0)
    reference = Column(String(60), default="")        # sale, claim or dispensing reference
    claim_id = Column(Integer, ForeignKey("claims.id"), nullable=True)
    reversed = Column(Boolean, default=False)         # released when the sale is reversed
    created_at = Column(DateTime, default=datetime.utcnow)

    authorisation = relationship("Authorisation", back_populates="uses")


# ---------------------------------------------------------------------------
# Electronic remittance advice
#
# Approved is not paid. A claim approved at 100 can be remitted at 85 because of
# a levy, a tariff adjustment or a line struck out, and the 15 is the
# pharmacy's exposure, to bill or to write off. Without the advice parsed and
# matched, that gap is invisible until someone reads a bank statement.
# ---------------------------------------------------------------------------

class Remittance(Base, TenantMixin):
    __tablename__ = "remittances"
    id = Column(Integer, primary_key=True)
    remittance_number = Column(String(60), nullable=False, index=True)
    funder_id = Column(String(40), default="", index=True)
    payment_reference = Column(String(60), default="")
    payment_date = Column(Date, nullable=True)
    #: WHAT THIS PAYMENT IS IN, AND BLANK WHERE THE ADVICE DOES NOT SAY.
    #:
    #: The default was "USD", which is not a default but an assertion: a
    #: funder settling a ZiG fund pays ZiG, and a row claiming dollars about
    #: it let `era` find agreement with a dollar claim and settle it at par.
    #: Blank is a question, and `era._which_money` refuses to settle across
    #: one. Existing rows keep whatever they were imported with.
    currency_code = Column(String(5), default="")
    total_claimed = Column(Float, default=0.0)
    total_paid = Column(Float, default=0.0)
    # imported | reconciled | disputed
    status = Column(String(20), default="imported", index=True)
    source = Column(String(20), default="switch")     # switch | upload
    notes = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

    lines = relationship("RemittanceLine", back_populates="remittance",
                         cascade="all, delete-orphan")


class RemittanceLine(Base, TenantMixin):
    __tablename__ = "remittance_lines"
    id = Column(Integer, primary_key=True)
    remittance_id = Column(Integer, ForeignKey("remittances.id"), nullable=False, index=True)
    line_number = Column(Integer, default=0)
    claim_reference = Column(String(60), default="", index=True)
    policy_number = Column(String(40), default="")
    member_name = Column(String(120), default="")
    service_date = Column(Date, nullable=True)
    amount_claimed = Column(Float, default=0.0)
    amount_allowed = Column(Float, default=0.0)
    amount_paid = Column(Float, default=0.0)
    reason_code = Column(String(30), default="")
    reason = Column(String(200), default="")
    # matched | short_paid | rejected | unmatched | overpaid |
    # suspended | wrong_money
    #
    # `wrong_money` is paid, in a currency the claim is not held in. It is
    # not a shortfall and not a refusal: the figures look paid in full
    # because a funder quotes our own number back in their money, and what
    # was recovered depends on a rate nobody has chosen. See
    # `era._which_money`.
    status = Column(String(20), default="unmatched", index=True)
    variance = Column(Float, default=0.0)             # claimed - paid
    claim_id = Column(Integer, ForeignKey("claims.id"), nullable=True)
    gateway_transaction_id = Column(String(40), default="")
    #: HOW this line was matched to its claim, not just that it was.
    #:
    #: The strategy that succeeded — our own claim number, the switch's
    #: reference, the member and the amount, the patient and the date. It was
    #: being written into `gateway_transaction_id`, a field that means the
    #: switch's own transaction id, so a line matched on member and amount
    #: carried the string "amount_and_member" where a reference belongs.
    #:
    #: It is worth its own column because a match is a claim about two records
    #: describing one event, and some of those claims are much stronger than
    #: others. Anybody auditing a month needs to know which were which.
    #: Not indexed, deliberately. `ALTER TABLE ... ADD COLUMN` cannot create
    #: one, so an indexed column here would exist on a fresh database and not
    #: on a migrated one — the kind of divergence that is invisible until a
    #: query is fast in testing and slow at the customer. There are five
    #: distinct values; a scan is the right plan anyway.
    matched_by = Column(String(40), default="")
    written_off = Column(Boolean, default=False)
    patient_billed = Column(Boolean, default=False)
    # Our note about how the shortfall was settled, kept apart from `reason`.
    # It used to be appended to the funder's own words, which meant every
    # resolution rewrote what the scheme had said and a line resolved a few times
    # ended up reading "Reduced by the member's levy. | uneconomic | uneconomic |
    # uneconomic". The funder's reason is evidence; ours is a working note, and
    # the two must not be mixed.
    resolution_note = Column(String(300), default="")

    # ---- WHEN A PERSON HAD TO DECIDE SOMETHING ABOUT THIS LINE ------------
    #
    # A funder that settles in a currency we did not claim in has not told us
    # how much we recovered: that depends on a rate, and choosing one is a
    # judgement with money in it. So nothing converts by itself, and when
    # somebody does convert, `amount_paid` becomes the figure credited while
    # these two keep what the advice actually said. The funder will quote
    # their own number back, and a reconciliation that cannot produce it has
    # lost the argument before it starts.
    amount_as_advised = Column(Float, nullable=True)
    rate_used = Column(Float, nullable=True)

    # Why this line left a decision queue without being matched. Somebody
    # looked at it, said it is not ours, and it must not be at the top of the
    # same list again tomorrow - it goes to the ordinary unallocated pool,
    # where it is money waiting for its claim rather than a question waiting
    # for an answer. Empty for the overwhelming majority, which never needed
    # anybody to decide anything.
    set_aside = Column(String(30), default="")

    remittance = relationship("Remittance", back_populates="lines")
    claim = relationship("Claim")


# ---------------------------------------------------------------------------
# Trading periods
#
# The accounting period everything is filed under. A pharmacy reconciles by
# period, not by date range: "August" must mean the same set of transactions
# every time it is asked for, and must stop meaning something new once the
# month has been signed off. That only holds if a closed period refuses to
# accept new postings — otherwise a backdated sale silently changes a figure
# somebody has already reported.
# ---------------------------------------------------------------------------

class TradingPeriod(Base, TenantMixin):
    __tablename__ = "trading_periods"
    id = Column(Integer, primary_key=True)
    code = Column(String(10), nullable=False, index=True)   # 202608
    name = Column(String(60), default="")                                # August 2026
    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=False)
    # open   — trading; postings allowed
    # closed — signed off; no new postings, but can be reopened by an admin
    # locked — permanently sealed, typically after a tax return or an audit
    status = Column(String(10), default="open", index=True)
    opened_at = Column(DateTime, default=datetime.utcnow)
    opened_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    closed_at = Column(DateTime, nullable=True)
    closed_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    notes = Column(Text, default="")

    # Totals frozen at close, so a report of a closed period never has to be
    # recomputed, and any later disagreement is itself the evidence.
    closing_sales = Column(Float, default=0.0)
    closing_vat = Column(Float, default=0.0)
    closing_cost = Column(Float, default=0.0)
    closing_transactions = Column(Integer, default=0)

    opened_by = relationship("User", foreign_keys=[opened_by_id])
    closed_by = relationship("User", foreign_keys=[closed_by_id])


# ---------------------------------------------------------------------------
# Step-up authorisation
#
# Being logged in is not authorisation for everything. Two different needs sit
# behind the same prompt, and conflating them is the usual mistake:
#
#   re-authentication  "prove you are still the person who logged in" — the till
#                      has been unattended, and the action is destructive
#   supervisor override "get someone senior to approve what you cannot" — the
#                      cashier cannot discount, so the manager walks over and
#                      types their own password
#
# The second is the one that actually happens in a pharmacy, and it is why the
# grant records both who performed the action and who approved it.
# ---------------------------------------------------------------------------

class StepUpGrant(Base, TenantMixin):
    __tablename__ = "step_up_grants"
    id = Column(Integer, primary_key=True)
    action = Column(String(40), nullable=False, index=True)
    token = Column(String(64), unique=True, nullable=False, index=True)
    # Who is at the till, and who authorised them. The same person for a
    # re-authentication; different people for a supervisor override.
    requested_by_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    approved_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    granted = Column(Boolean, default=False)
    # A SENTENCE, NOT A CODE, so it gets a column a sentence fits in. The
    # longest refusal this writes is 193 characters plus the name it names,
    # and it was varchar(200) - so it answered a cashier with a 500 instead
    # of the explanation, for every colleague called more than seven
    # characters.
    reason = Column(Text, default="")                 # why it was refused, if it was
    context = Column(String(200), default="")         # what it was for: sale 412, product 7
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    expires_at = Column(DateTime, nullable=True)
    used_at = Column(DateTime, nullable=True)

    requested_by = relationship("User", foreign_keys=[requested_by_id])
    approved_by = relationship("User", foreign_keys=[approved_by_id])


class StockAlert(Base, TenantMixin):
    """Something about the stock that somebody should be told, once.

    WHY THIS EXISTS WHEN THERE IS ALREADY A DASHBOARD

    Expiry, low stock and out of stock were all visible and none of them was
    ever told to anybody. A sidebar badge counts lines below reorder level, the
    command centre lists what to do today with the money attached, and there
    are reports for all of it. Every one of those is PULL: it requires somebody
    to open the screen on the day it matters. A batch expires whether or not
    anybody opened the dashboard that morning, and the branch that most needs
    telling is the one whose manager is busiest.

    WHY A ROW RATHER THAN A RECOMPUTED LIST

    Because the useful question is not "what is wrong now", which the reports
    already answer. It is "what is NEWLY wrong", and that can only be answered
    against what was already known. A row is written the first time a finding
    appears and is not written again while it stands, so a line that has been
    below its reorder level for three months stops shouting after the first
    morning. `last_seen_at` moves so that a stale row can be closed when the
    finding goes away.

    WHY IT IS NOT DELETED WHEN IT RESOLVES

    "This was short for eleven days in March" is the question somebody asks
    when a patient complains, and a table that only holds today's problems
    cannot answer it. Resolving sets `resolved_at`; nothing is removed.
    """
    __tablename__ = "stock_alerts"
    __table_args__ = (
        # One open finding of a kind, per product, per branch. The job runs
        # every morning and must not stack eleven identical rows by Friday.
        UniqueConstraint("pharmacy_id", "branch_id", "product_id", "kind",
                         "resolved_at", name="uq_stock_alert_open"),
    )

    id = Column(Integer, primary_key=True)
    #: expiring | expired | out_of_stock | below_reorder
    kind = Column(String(20), nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=True, index=True)
    #: The batch this is about, where it is about one.
    batch_id = Column(Integer, ForeignKey("stock_batches.id"), nullable=True)

    #: What the finding was when it was found. Kept rather than recomputed, so
    #: the row still reads correctly after the shelf has moved on.
    detail = Column(String(300), default="")
    #: What it is worth, where that can be said: the stock at risk, or the cost
    #: of reordering. Ranking by money is how the dashboard already decides
    #: what to put first, and this should agree with it.
    worth = Column(Float, default=0.0)
    #: How pressing: 1 worth knowing, 2 act this week, 3 act today.
    urgency = Column(Integer, default=1, index=True)

    first_seen_at = Column(DateTime, default=datetime.utcnow, index=True)
    last_seen_at = Column(DateTime, default=datetime.utcnow)
    #: Set when the finding no longer holds. Never deleted: "this was short for
    #: eleven days in March" is a question somebody asks later.
    resolved_at = Column(DateTime, nullable=True, index=True)
    #: Somebody has seen it. Separate from resolved, because reading that a
    #: batch expires in a fortnight does not make it stop expiring.
    seen_at = Column(DateTime, nullable=True)
    seen_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    product = relationship("Product")
    branch = relationship("Branch")
    seen_by = relationship("User")


class PriceChange(Base, TenantMixin):
    """What a line used to cost, what it costs now, and who moved it.

    A pharmacy's selling prices are not set once. They are loaded from a
    supplier file, rounded to something a person can hand over cash for,
    held at last month's figure for a regular, and quietly corrected when
    somebody notices a margin that cannot be right. Every one of those is a
    decision, and until now not one of them was written down.

    What existed was three things that each answer a different question:
    `supplier_price_variance` compares the last two receipts, so it is about
    COST and is derived rather than recorded; `price_overrides` is one sale
    at the counter, authorised with a code; and the audit log records that
    somebody opened PUT /api/products without saying which field moved or
    what it moved from. Between them nobody could answer "what has this line
    been priced at this year, and who decided".

    WHY COST AND SELLING SHARE ONE TABLE

    They are the same event asked about from two sides. A buyer asks "what
    are we paying"; an owner asks "what are we charging"; the margin between
    them is the question both are really asking, and it can only be read if
    the two are on one timeline. `field` says which moved.

    WHY THE REASON IS FREE TEXT AND OFTEN EMPTY

    A price loaded from a supplier file has no reason beyond the file, and
    demanding one would put "import" in ten thousand rows. Where a person
    typed a reason it is kept; where the software knows the cause it says so
    in `source` instead, which is the honest division.
    """
    __tablename__ = "price_changes"

    id = Column(Integer, primary_key=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    #: "selling" or "cost". Both per PACK, the same as the columns they track.
    field = Column(String(10), nullable=False, default="selling", index=True)
    was = Column(Float, default=0.0)
    now = Column(Float, default=0.0)
    #: Where the change came from: form | import | counter | margin.
    #: A cause the software knows, as opposed to a reason a person gave.
    source = Column(String(16), default="form", index=True)
    reason = Column(String(200), default="")
    changed_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

    product = relationship("Product")
    changed_by = relationship("User")

    @property
    def difference(self) -> float:
        return round((self.now or 0.0) - (self.was or 0.0), 4)

    @property
    def percent(self) -> float:
        """How far it moved, against what it was.

        Zero when it came from nothing: a line priced for the first time has
        not risen by infinity, it has simply been priced.
        """
        base = self.was or 0.0
        if not base:
            return 0.0
        return round(((self.now or 0.0) - base) / base * 100, 2)


class BranchStockLevel(Base, TenantMixin):
    """What ONE branch wants of a line, where it differs from the group.

    Reorder levels live on the product, so all three Care Xpress shops share
    one. That is right for most of a catalogue and wrong for the lines that
    matter: the branch by the clinic gets through four times the amoxicillin,
    and a level set for the group either leaves it short every week or leaves
    the other two carrying stock they cannot sell.

    AN OVERRIDE, NOT A REPLACEMENT

    `Product.reorder_level` and its two companions are read in fifty three
    places across fourteen files. Repointing all of them at a new table would
    be a large change with a large blast radius, to give every pharmacy a
    per-branch answer whether they wanted one or not.

    So this holds only what a branch has DECIDED to differ on, and each column
    is nullable: a row that sets a minimum and leaves the maximum null takes
    the group's maximum. A product with no row anywhere behaves exactly as it
    does today, which is what almost every product will do.

    See services/levels for the one function that resolves the two.
    """
    __tablename__ = "branch_stock_levels"
    __table_args__ = (
        # One row per line per shop. Two would mean two answers to the same
        # question, and whichever the query returned first would win.
        UniqueConstraint("branch_id", "product_id",
                         name="uq_branch_stock_level"),
    )
    id = Column(Integer, primary_key=True)
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    #: Each nullable, and null means "use the group's". Zero is a real answer
    #: and a different one: a branch that never wants to hold a line sets its
    #: maximum to zero, and that must not read as "nobody has said".
    reorder_level = Column(Integer, nullable=True)
    max_level = Column(Integer, nullable=True)
    reorder_quantity = Column(Integer, nullable=True)
    note = Column(String(200), default="")
    set_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow)

    branch = relationship("Branch")
    product = relationship("Product")
    set_by = relationship("User")


class ProductMonth(Base, TenantMixin):
    """What one line did in one month at one branch, as history.

    WHY THIS IS NOT `StockMovement`, AND MUST NEVER BE READ AS IF IT WERE.

    `StockMovement` is the system's own record: every row of it was written
    because something physically happened while we were watching. Usage
    reports, margins and stock valuations are built on it, and they are
    trustworthy precisely because nothing may be put there that did not
    happen here.

    This table is the opposite kind of fact. It is a MONTHLY TOTAL carried
    over from the system a shop used before us - one number for a whole month,
    with no movements under it, no batches, no sale and no person. Chinamano
    came to us with a year of trade behind it and nothing in our movement log,
    so every demand figure for that year reads zero: not "we do not know", but
    a confident nought. Reordering off that buys the wrong things.

    Writing those months into `StockMovement` would have been the easy answer
    and the wrong one. Twelve fabricated rows per line is a year of movements
    nobody made, indistinguishable from real ones the moment they are stored,
    and every report that trusts the movement log would quietly stop being
    about what happened.

    So it is a second table with a different name and a narrower audience:
    reordering and forecasting may read it, and nothing that values stock or
    reports margin may. `imported_from` says where a row came from, and is
    never blank on a row we did not compute ourselves.

    ONE ROW PER LINE PER BRANCH PER MONTH. `month` is the first day of that
    month, as a date, because a month is a period and a date is the only way
    to sort and compare one without parsing a string.
    """
    __tablename__ = "product_months"
    __table_args__ = (
        # Loading the same export twice is the ordinary accident here - a
        # report is re-run, somebody re-sends it, the loader is pointed at the
        # new copy. Without this the second load doubles a year of demand and
        # every figure above it stays plausible.
        UniqueConstraint("branch_id", "product_id", "month",
                         name="uq_product_month"),
    )
    id = Column(Integer, primary_key=True)
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    #: The first day of the month this row is about.
    month = Column(Date, nullable=False, index=True)
    #: UNITS, not packs. Their export gives both and they disagree with each
    #: other by the pack size; see the memory this repository keeps about two
    #: of their files meaning different things by `Qty`. The loader converts
    #: once, here, so nothing downstream has to know which file it came from.
    quantity_used = Column(Float, default=0.0)
    quantity_purchased = Column(Float, default=0.0)
    #: As the old system held them that month, per PACK, in the base currency.
    #: Nullable rather than zero: a line nobody priced that month has no price,
    #: and a zero would read as free.
    cost_price = Column(Float, nullable=True)
    retail_price = Column(Float, nullable=True)
    #: Where this row came from. Blank only on a row we computed ourselves,
    #: which is why a reader can tell carried-over history from our own.
    imported_from = Column(String(80), default="")
    created_at = Column(DateTime, default=datetime.utcnow)

    branch = relationship("Branch")
    product = relationship("Product")


class HiddenProduct(Base, TenantMixin):
    """A line one branch has taken off its searches, and why.

    WHAT THIS IS FOR

    "The manager should be able to hide certain stock, so the product is not
    visible when it is searched in that branch - not in the dispensary, not
    anywhere else. There should be a modal where they click their reason."

    A batch is recalled at nine in the morning. A line's selling price is
    wrong and must not go out until somebody has looked at it. A shelf holds
    nothing but expired packs and the good stock is a week away. In each case
    the medicine must stop being findable TODAY, and in none of them is a
    write-off the right answer - a write-off destroys the quantity, which is
    a much larger claim than "do not offer this to anybody until I say".

    WHY A ROW RATHER THAN A FLAG ON THE PRODUCT

    `Product.active` exists and is pharmacy-wide, so one manager hiding a
    line would decide it for every other shop. The catalogue has no branch:
    all three Care Xpress shops read the same sixteen thousand rows. So the
    hiding lives here, keyed by the pair, exactly as `BranchStockLevel`
    above keeps a reorder level that differs from the group's.

    A row existing is the whole state: there is no `hidden` boolean to get
    out of step with it. Unhiding deletes the row, and the audit trail keeps
    the history - which is where a question about who hid what belongs,
    rather than in a table that grows a dead row per decision.

    DELIBERATELY NOT IN `branch_scoped_models`

    Every other branch-owned table is filtered automatically against the
    reader's visible branches. This one is read to ANSWER a question about a
    named branch - "what is hidden at CX-LOB" - which is asked while serving
    somebody whose own scope may be wider or narrower. An automatic filter
    would silently answer about the reader instead of about the branch, and
    the one reading is sometimes head office looking at all three. So
    `branch_id` is always passed explicitly, and `product_visibility` is the
    only module that queries this table.
    """

    __tablename__ = "hidden_products"
    __table_args__ = (
        UniqueConstraint("branch_id", "product_id",
                         name="uq_hidden_product"),
    )
    id = Column(Integer, primary_key=True)
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=False,
                       index=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False,
                        index=True)
    #: One of `product_visibility.REASONS`. A closed set rather than free
    #: text, so "what is hidden and why" is a report rather than a read of
    #: somebody's typing. The sentence shown on screen lives in that module;
    #: only the code is stored, so the wording can be improved later without
    #: a migration over rows people are relying on.
    reason = Column(String(40), nullable=False, default="")
    #: Anything the person wanted to add. Optional, and never the reason.
    note = Column(String(300), default="")
    hidden_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    hidden_at = Column(DateTime, default=datetime.utcnow)

    branch = relationship("Branch")
    product = relationship("Product")
    hidden_by = relationship("User")


class GoodsReceipt(Base, TenantMixin):
    """One delivery, as a document. The GRV.

    An order is what we asked for and an invoice is what we are billed. The
    delivery itself is neither, and it was the one of the three this system
    did not write down. Stock went onto the shelf stamped with the ORDER
    number, so two vans arriving a week apart against one order left batches
    and movements that were indistinguishable: same reference, same supplier,
    nothing saying which day, which driver's note, or who signed for it.

    WHAT THAT COST, CONCRETELY

    A supplier return has to name the delivery it is returning against, and
    the blueprint says so. Without this, the best a claim could say was "one
    of the two deliveries on order PO-1183". A short delivery could be seen in
    the outstanding quantity but not attributed to a particular van. And a
    pharmacy querying an invoice had nothing to hold it against: the invoice
    says twelve, the order says twelve, and the only record of the ten that
    actually arrived was spread across batch rows.

    WHY IT CARRIES THE SUPPLIER'S OWN NUMBERS

    `delivery_note` and `invoice_number` are what is written on the paperwork
    in somebody's hand at the back door. They are kept verbatim and not
    validated into anything, because the moment to capture them is that one,
    and a system that demands the invoice be on file first simply does not get
    them captured at all.

    WHY IT IS NOT THE INVOICE

    `SupplierInvoice` already exists and is the bill. This is the goods. They
    are linked where somebody has matched them and separate until then, which
    is the ordinary state of affairs for the fortnight between the van and the
    statement.
    """
    __tablename__ = "goods_receipts"
    id = Column(Integer, primary_key=True)
    #: Ours, not the supplier's. GRV-00014.
    grv_number = Column(String(30), nullable=False, index=True)
    supplier_id = Column(Integer, ForeignKey("suppliers.id"), nullable=False, index=True)
    #: The order it came against. Nullable, because stock does arrive with no
    #: order behind it and refusing to book that in is how it ends up on a
    #: shelf with no record at all.
    order_id = Column(Integer, ForeignKey("purchase_orders.id"), nullable=True, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=True, index=True)
    #: open while a scanner is still working through the pallet; received once
    #: it is signed off. A GRV is never deleted, because the goods are on the
    #: shelf either way.
    status = Column(String(16), default="open", nullable=False, index=True)
    #: The driver's note and the invoice, as written on them.
    delivery_note = Column(String(40), default="", index=True)
    invoice_number = Column(String(40), default="", index=True)
    #: Set once somebody matches this delivery to a bill on file.
    invoice_id = Column(Integer, ForeignKey("supplier_invoices.id"),
                        nullable=True, index=True)
    #: What arrived, at cost. Packs times pack cost, summed over the lines.
    goods_total = Column(Float, default=0.0)
    #: WHAT THE SUPPLIER'S OWN INVOICE SAYS IT COMES TO, keyed at the counter
    #: before the first carton is scanned. `goods_total` has always held what
    #: was actually booked in and had nothing to be compared against, so a
    #: cost keyed per unit instead of per pack, or a pack counted twice, was
    #: only ever found when the bill was paid weeks later. Nullable, because
    #: a delivery note without an invoice is ordinary and a zero would read
    #: as an invoice for nothing.
    invoice_total = Column(Float, nullable=True)
    notes = Column(Text, default="")
    received_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    received_at = Column(DateTime, default=datetime.utcnow, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

    supplier = relationship("Supplier")
    order = relationship("PurchaseOrder")
    invoice = relationship("SupplierInvoice")
    received_by = relationship("User", foreign_keys=[received_by_id])
    lines = relationship("GoodsReceiptLine", back_populates="parent",
                         cascade="all, delete-orphan")


class GoodsReceiptLine(Base, TenantMixin):
    """One lot off one van."""
    __tablename__ = "goods_receipt_lines"
    #: A line belongs to whichever pharmacy the receipt does.
    TENANT_PARENT = "parent"
    id = Column(Integer, primary_key=True)
    receipt_id = Column(Integer, ForeignKey("goods_receipts.id"), nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    #: The order line this satisfies, where there is one.
    order_item_id = Column(Integer, ForeignKey("purchase_order_items.id"),
                           nullable=True, index=True)
    #: The shelf stock this created. This is the link a supplier return walks
    #: backwards to say which delivery a returned lot came off.
    batch_id = Column(Integer, ForeignKey("stock_batches.id"), nullable=True, index=True)
    #: In PACKS, like the order line it answers. The batch it created holds
    #: the same goods in units.
    quantity = Column(Integer, default=0)
    #: Per PACK, as invoiced.
    unit_cost = Column(Float, default=0.0)
    batch_number = Column(String(50), default="")
    expiry_date = Column(Date, nullable=True)
    #: good | damaged. Damaged goods are received and then held: they are ours,
    #: they are counted, and they may not be sold. Writing them off instead
    #: loses the claim against the supplier, which is the money in the box.
    condition = Column(String(16), default="good")

    parent = relationship("GoodsReceipt", back_populates="lines")
    product = relationship("Product")
    batch = relationship("StockBatch")

    @property
    def line_total(self) -> float:
        return round((self.unit_cost or 0.0) * (self.quantity or 0), 2)


class SupplierReturn(Base, TenantMixin):
    """Goods going back to the wholesaler, and the credit expected for them.

    The one part of the stock lifecycle with no record at all. Returns happen
    constantly — a short dated delivery, a cracked bottle, a line ordered in
    error, a manufacturer recall — and every one of them was done by telephone
    and a note on a spike. The stock was adjusted out as a write-off, if it was
    adjusted at all, so the shelf was right and the story was gone: nobody
    could say what had gone back to whom, what it was worth, or which credits
    were still owed.

    That last one is money. A pharmacy that cannot list what it is owed does
    not chase it.

    WHY IT IS RAISED BEFORE IT IS APPROVED

    Because the goods have to stop moving the moment somebody decides they are
    going back. Raising a return QUARANTINES the batches on it, so they cannot
    be dispensed, sold or transferred while the paperwork is done. Without
    that the stock sits on the shelf looking available, somebody hands it to a
    patient, and the return is approved against goods that have left.

    Approval is what actually removes them, which is the order the blueprint
    sets out and the right one: until a supervisor has agreed, nothing has
    been written off and the batch can be released back.
    """
    __tablename__ = "supplier_returns"
    id = Column(Integer, primary_key=True)
    reference = Column(String(30), nullable=False, index=True)
    supplier_id = Column(Integer, ForeignKey("suppliers.id"), nullable=False, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=True, index=True)
    #: raised | approved | credited | cancelled
    status = Column(String(16), default="raised", nullable=False, index=True)
    #: Why the goods are going back, from services/stock_reasons.
    reason_code = Column(String(20), default="")
    notes = Column(Text, default="")
    #: What the supplier calls the credit when it arrives. Empty until it does,
    #: which is the whole point of being able to list them.
    credit_note = Column(String(40), default="", index=True)
    credited_at = Column(DateTime, nullable=True)
    #: What we expect back, at what the goods cost us.
    total = Column(Float, default=0.0)

    raised_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    approved_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    approved_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

    supplier = relationship("Supplier")
    raised_by = relationship("User", foreign_keys=[raised_by_id])
    approved_by = relationship("User", foreign_keys=[approved_by_id])
    lines = relationship("SupplierReturnLine", back_populates="parent",
                         cascade="all, delete-orphan")


class SupplierReturnLine(Base, TenantMixin):
    """One batch going back, and how much of it."""
    __tablename__ = "supplier_return_lines"
    #: A line belongs to whichever pharmacy the return does.
    TENANT_PARENT = "parent"
    id = Column(Integer, primary_key=True)
    return_id = Column(Integer, ForeignKey("supplier_returns.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    #: The exact batch. A return is always OF something received: a credit
    #: claim that cannot name the lot is one a supplier can refuse.
    batch_id = Column(Integer, ForeignKey("stock_batches.id"), nullable=True, index=True)
    #: In dispensable units, like every other quantity on the shelf.
    quantity = Column(Integer, nullable=False)
    #: Per unit, at what it cost. Frozen here rather than read back later,
    #: because the catalogue cost moves and a claim is for what was paid.
    unit_cost = Column(Float, default=0.0)

    parent = relationship("SupplierReturn", back_populates="lines")
    product = relationship("Product")
    batch = relationship("StockBatch")

    @property
    def line_total(self) -> float:
        return round((self.quantity or 0) * (self.unit_cost or 0.0), 2)


class SupplierProduct(Base, TenantMixin):
    """What one supplier calls a line we stock, and how they sell it.

    THE THING THAT MAKES AN ORDER MACHINE READABLE

    A purchase order leaves here with OUR stock code on it. A wholesaler's
    ordering system matches on THEIRS, and the two have never been the same
    number. Today the gap is closed by a person at an order desk reading the
    description and typing their own code, which works, costs a few minutes
    an order, and is why every order has to be read by a human at the other
    end. Nothing in the product has ever held the other half of that pair.

    It is not only for the file. A supplier's price list arrives keyed on
    their code too, so importing one means the same lookup in reverse, and
    "what did they actually charge us for this" is a question about a line
    identified their way.

    AND HOW THEY SELL IT, WHICH IS NOT HOW WE DISPENSE IT

    A wholesaler sells a case of twenty boxes of thirty tablets; the shelf
    holds boxes and the patient gets tablets. `pack_size` here is what ONE of
    their units contains in ours, so an order for 600 tablets becomes an order
    for one case rather than six hundred of something. Defaulting to 1 means a
    supplier nobody has told us about behaves exactly as today.

    ONE ROW PER SUPPLIER PER LINE. Two would be two answers to "what do they
    call it", and whichever the query returned first would win.
    """
    __tablename__ = "supplier_products"
    __table_args__ = (
        UniqueConstraint("supplier_id", "product_id",
                         name="uq_supplier_product"),
    )
    id = Column(Integer, primary_key=True)
    supplier_id = Column(Integer, ForeignKey("suppliers.id"), nullable=False,
                         index=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False,
                        index=True)
    #: Their catalogue number. The whole point of the row.
    their_code = Column(String(60), default="", index=True)
    #: What their own file calls it, kept verbatim. Useful when their code
    #: changes and somebody has to work out which line this was.
    their_name = Column(String(200), default="")
    #: How many of OUR units are in one of THEIRS. See the note above.
    pack_size = Column(Integer, default=1)
    #: What they last quoted, per one of their units. Not a price list: the
    #: buying record in `sourcing` is still what decides who to buy from.
    last_cost = Column(Float, default=0.0)
    #: Where this came from: typed, or the name of the price file it was read
    #: out of. A code nobody can account for is one nobody will trust.
    source = Column(String(60), default="")
    updated_at = Column(DateTime, default=datetime.utcnow)

    supplier = relationship("Supplier")
    product = relationship("Product")


class StockFileFormat(Base, TenantMixin):
    """How one wholesaler wants a file, as a row rather than as code.

    WHY THIS IS DATA

    The system this replaces has one menu item per wholesaler — X-Procure,
    Orderwise, Order Direct, Order Dynamics and three more — and behind each
    one is a function somebody wrote. That is why it took twenty years to
    accumulate and why the eighth wholesaler is a release rather than an
    afternoon.

    The files themselves are not interesting. They are a few columns of code,
    quantity and description, separated by something, in an order somebody
    decided. What differs between them is entirely describable: which columns,
    in which order, with what between them, with or without a heading line.
    So it is described, and one renderer reads the description.

    WHAT IS DELIBERATELY NOT HERE

    Anything conditional. The moment a format needs "if the line is a
    controlled drug then", this stops being a description and becomes a
    programming language with no debugger, which is a worse way to write code
    than code. A wholesaler that needs logic gets a renderer with its name on
    it, and the fact that none has yet is the point.
    """
    __tablename__ = "stock_file_formats"
    id = Column(Integer, primary_key=True)
    #: Who it is for, as a person would say it: "X-Procure".
    name = Column(String(80), nullable=False)
    #: What it is for. order | stock | price. An order goes out, a stock file
    #: says what is on the shelf, a price file comes back in.
    kind = Column(String(16), default="order", index=True)
    #: out | in. Reading a supplier's file is the same description backwards,
    #: and a format that can only be written is half a format.
    direction = Column(String(4), default="out")
    #: The supplier this belongs to, where it belongs to one. Null is a format
    #: anybody can use — the spreadsheet every order desk can open.
    supplier_id = Column(Integer, ForeignKey("suppliers.id"), nullable=True,
                         index=True)

    #: What goes between fields. A literal, so a tab is a tab and not the word.
    delimiter = Column(String(8), default=",")
    #: What wraps a field containing the delimiter. Empty means nothing does,
    #: which is what a fixed width or tab separated file wants.
    quote = Column(String(2), default='"')
    #: CRLF by default, because these are read by Windows order desks and a
    #: bare newline is the commonest reason a file "will not open".
    line_ending = Column(String(4), default="\r\n")
    encoding = Column(String(20), default="utf-8")
    #: A heading row, where the other end expects one.
    has_header = Column(Boolean, default=True)
    #: What to put at the top and bottom, verbatim. Some order systems want a
    #: line saying who sent it and how many lines follow.
    preamble = Column(Text, default="")
    postamble = Column(Text, default="")
    #: What the file should be called when it is written, with the usual
    #: stand-ins. "ORD{order_number}.csv".
    filename = Column(String(120), default="{kind}-{number}.csv")

    active = Column(Boolean, default=True, index=True)
    #: Where the description came from: a sample file, their documentation, or
    #: somebody's best guess. A format nobody can account for is one nobody
    #: should send an order through.
    source = Column(String(200), default="")
    notes = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow)

    fields = relationship("StockFileField", back_populates="format",
                          cascade="all, delete-orphan",
                          order_by="StockFileField.position")
    supplier = relationship("Supplier")


class StockFileField(Base, TenantMixin):
    """One column of one format.

    `source` names a fact on the canonical document rather than a column in a
    table, so a format is written against what an order IS rather than against
    how it happens to be stored. See services/order_document.py for the list,
    which is also what the screen offers: a format cannot name a fact that
    does not exist, because there is nowhere to type one.
    """
    __tablename__ = "stock_file_fields"
    #: A field belongs to whichever pharmacy its format does.
    TENANT_PARENT = "format"
    id = Column(Integer, primary_key=True)
    format_id = Column(Integer, ForeignKey("stock_file_formats.id"),
                       nullable=False, index=True)
    #: Left to right. Not the id: fields get reordered, and an order that
    #: depends on insertion is one that changes when somebody fixes a typo.
    position = Column(Integer, default=0, index=True)
    #: What this column holds. One of the keys in order_document.FACTS.
    source = Column(String(40), nullable=False)
    #: What the heading row calls it, where there is one.
    heading = Column(String(60), default="")
    #: A fixed width field is padded to this. Zero means it takes what it
    #: takes, which is what a delimited file wants.
    width = Column(Integer, default=0)
    #: left | right. Which end a fixed width field is padded at: numbers right,
    #: words left, and getting it the wrong way round is the commonest reason
    #: a fixed width file is rejected.
    align = Column(String(6), default="left")
    #: Decimal places for a number. Null leaves it as it is.
    decimals = Column(Integer, nullable=True)
    #: strftime for a date.
    date_format = Column(String(30), default="%Y-%m-%d")
    #: upper | lower | none. Some catalogues are keyed on upper case codes.
    letter_case = Column(String(6), default="none")
    #: What to write where the fact is missing. Empty by default, because a
    #: wholesaler's parser usually prefers a blank to the word "None".
    when_missing = Column(String(40), default="")
    #: Written instead of the fact, where the column is the same on every line.
    literal = Column(String(80), default="")

    format = relationship("StockFileFormat", back_populates="fields")


class BinMove(Base, TenantMixin):
    """A line changing shelf: where it was, where it went, who moved it.

    WHY THIS IS NOT IN price_changes

    `PriceChange` holds two floats and computes a percentage difference, which
    is the right shape for money and the wrong shape for "B12" becoming "A3".
    Forcing a bin through it would mean a text column nothing else uses and a
    percentage that means nothing.

    WHY IT IS WORTH RECORDING AT ALL

    A bin change is the one stock event that leaves no trace anywhere else. A
    quantity change writes a StockMovement, a price change writes a PriceChange,
    a transfer writes a BranchTransfer. Moving a line to another shelf changes
    one string on the product and, until now, the only record was the audit log
    saying somebody opened PUT /api/products.

    That matters on the day a line cannot be found. Somebody reorganised the
    dispensary in March, forty lines moved, and the question in June is which
    ones and who to ask. It also matters for the reverse: a picking list sends
    a locum to bin 14 and the stock is not there, and the trail says it left
    bin 14 three weeks ago and nobody updated the shelf label.
    """
    __tablename__ = "bin_moves"

    id = Column(Integer, primary_key=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    #: Empty means the line had no bin, which is a first assignment rather than
    #: a move, and the screen says so instead of showing a blank arrow.
    was = Column(String(BIN_MAX), default="")
    now = Column(String(BIN_MAX), default="")
    #: form | import | merge. Where the change came from, which the software
    #: knows, as against a reason, which only a person can give.
    source = Column(String(16), default="form", index=True)
    #: Which of the product's three shelves this move was about. 1 on every
    #: row written before there were three, which is what they all were.
    slot = Column(Integer, default=1)
    reason = Column(String(200), default="")
    moved_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

    product = relationship("Product")
    moved_by = relationship("User")


class PriceOverride(Base, TenantMixin):
    """A price changed by hand at the counter, and who stood behind it.

    Shelf prices come off a catalogue that is reloaded from a supplier file, and
    they are wrong often enough that a dispenser has to be able to change one:
    a margin loaded wrong on import, a figure that wants rounding to something a
    person can hand over cash for, a line the pharmacist has agreed to hold at
    last month's price. Refusing that outright does not stop it happening — it
    moves it onto a calculator and a handwritten receipt, where nothing is
    recorded at all.

    So it is allowed, and it costs a code. The step-up grant proves somebody
    authorised it; this row is what survives, because a grant is a permission
    slip and the question asked six weeks later is a different one: *which*
    medicine, on whose script, from what to what, and did it ever reach a sale.

    Written when the code is accepted, not when the script is finished. An
    override that was authorised and then abandoned is the interesting one, and
    it would leave no trace at all if the row waited for a sale that never came.
    """
    __tablename__ = "price_overrides"
    id = Column(Integer, primary_key=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    # Both per UNIT, the same divisor the dispensary bills on, so a row can be
    # read against a sale line without knowing the pack size on the day.
    was = Column(Float, default=0.0)
    now = Column(Float, default=0.0)
    quantity = Column(Integer, default=1)
    reason = Column(String(160), default="")
    #: WHICH FIGURE WAS SET BY HAND: "price" or "claim".
    #:
    #: They are the same act — somebody overrode a computed number and somebody
    #: signed for it — so they share this table, the step-up that guards it and
    #: the report that lists it. What differs is which number moves. A price
    #: changes what the line costs; a claim changes what the scheme is asked
    #: for, and the patient covers the difference, so the line costs the same.
    #:
    #: Kept apart rather than inferred, because reading one as the other would
    #: either bill a funder a unit price or charge a patient a claim amount.
    kind = Column(String(10), default="price", index=True)
    # Who typed it and who signed for it — the same pair the grant carries, kept
    # here so the trail reads without a join to a table that expires.
    requested_by_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    approved_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    grant_id = Column(Integer, ForeignKey("step_up_grants.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    # Where it landed. Null on an override that was authorised and abandoned.
    used_at = Column(DateTime, nullable=True)
    prescription_item_id = Column(Integer, ForeignKey("prescription_items.id"),
                                  nullable=True, index=True)
    #: THE SCRIPT IT WAS DONE ON, which is not the same as the line.
    #:
    #: `prescription_item_id` above was declared as the link and never once
    #: written: all twenty overrides on this database carry NULL, because an
    #: override is authorised while the line is still being typed and the item
    #: row does not exist yet. A field that is only ever null is not a link, it
    #: is a comment, and it made "was this script repriced" unanswerable.
    #:
    #: The script does exist by then, so it is what gets recorded. The item is
    #: still filled in where it is known, because it says WHICH line, but
    #: nothing depends on it being there.
    prescription_id = Column(Integer, ForeignKey("prescriptions.id"),
                             nullable=True, index=True)
    sale_item_id = Column(Integer, ForeignKey("sale_items.id"), nullable=True, index=True)
    #: WHICH SHOP THE PRICE WAS CHANGED IN.
    #:
    #: Discounting is a question asked of a place as much as of a person: a
    #: branch manager reconciling their own margin cannot read a group-wide
    #: list, and "who is discounting" has a different answer in each shop. The
    #: report had every other fact about an override - the medicine, the
    #: figures, who typed it, who signed for it, whether it reached a sale -
    #: and could not say where it happened.
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=True, index=True)

    product = relationship("Product")
    requested_by = relationship("User", foreign_keys=[requested_by_id])
    approved_by = relationship("User", foreign_keys=[approved_by_id])

    @property
    def difference(self) -> float:
        return round((self.now or 0.0) - (self.was or 0.0), 4)


class ClaimComponent(Base, TenantMixin):
    """What the funder is billed INSTEAD of one dispensed medicine.

    A combination product is one box with two active ingredients - AMLOTEL is
    amlodipine and telmisartan in one tablet - and a medical aid that has no
    code for the combination very often has a code for each ingredient. With
    no code the line is refused and the whole price falls on the patient; sent
    as its two ingredients it is paid. The pharmacist already knows this and
    has been doing it by telephone.

    WHAT THIS IS NOT. It is not a kit, not a recipe, and not a second
    dispensing. The patient is handed ONE box of AMLOTEL, one box leaves the
    shelf, and the sale, the stock movement, the register and the label all
    say AMLOTEL. These rows exist on the claim and nowhere else. That is the
    whole point and it is also the thing most likely to be broken later by
    somebody reasonably assuming a component is a product being supplied:

      * no component is ever a `SaleItem`, so no component moves stock;
      * no component is ever a `Dispensing`, so none reaches the register,
        the label, the patient's history or a repeat;
      * and the money is a SPLIT of the parent line, never an addition to it
        - see `claim_switch.lines`, which normalises the split so that
        billing by components and billing the parent ask the funder for the
        same figure to the cent. A component that could change the claim
        total would be a way to overclaim by typing, which is fraud however
        accidental.

    HUNG OFF THE SCRIPT LINE, where every other per-line billing decision
    already lives - `no_claim`, `not_dispensed`, `claim_override`. A dispenser
    deciding how a line is billed is doing one kind of thing, and keeping
    those together is what lets `claims_engine._line_flags` stay the one place
    that reads them.

    THE COMPONENT IS A CATALOGUE PRODUCT, not free text, because the code has
    to come from somewhere. `SchemeProductCode` already holds what each funder
    calls each product and already learns from a dispenser correcting one at
    the counter. A component that was a typed string would need a second,
    parallel code book that learns nothing.
    """
    __tablename__ = "claim_components"
    id = Column(Integer, primary_key=True)
    #: The script line this stands in for on the claim.
    prescription_item_id = Column(
        Integer, ForeignKey("prescription_items.id"), nullable=False, index=True)
    #: The ingredient, as a product this pharmacy stocks or at least lists.
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    #: How much of the ingredient the funder is told about. Independent of the
    #: parent's quantity: 30 tablets of a combination is 30 of each, but a
    #: pharmacist splitting a pack differently must be able to say so.
    quantity = Column(Float, default=0.0)
    #: This component's share of what the funder is asked for, in the shop's
    #: own currency. Normalised at send time against the parent line, so the
    #: figure here is a PROPORTION in practice rather than a promise.
    amount = Column(Float, default=0.0)
    #: The order they are listed and sent in. A claim read back by a human
    #: beside the script should run in the same order as the script.
    position = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    product = relationship("Product")

    @property
    def name(self) -> str:
        """The ingredient's name, for a screen reading a script back.

        A property rather than a stored copy: a product renamed in the
        catalogue would otherwise go on being listed under the name it had on
        the day somebody typed it, which is how a claim comes to disagree with
        the shelf.
        """
        return self.product.name if self.product else ""


class SchemeProductCode(Base, TenantMixin):
    """What one funder calls this medicine.

    A NAPPI code identifies a medicine on a claim, and the funder adjudicates on
    it: a line they cannot identify is a line they do not pay. The catch is that
    the code is not a property of the medicine. Each scheme issues its own, most
    of them never tell a pharmacy when one changes, and a pharmacy dispensing to
    six funders is holding six different codes for the same box.

    So it is a code per (scheme, product) rather than a column on the product.
    `Product.nappi_code` stays as the pharmacy's own general one and is the
    fallback where a scheme has said nothing — which is most of them. Cimas is
    the exception that publishes a list, and that list lands here.

    Kept against the product rather than the script line on purpose. The code is
    the same on every script that medicine ever appears on, so a dispenser who
    corrects it once at the counter has corrected it for the whole pharmacy and
    for everybody after them — the way an unrecognised barcode is taught to the
    catalogue instead of being fixed on one sale.
    """
    __tablename__ = "scheme_product_codes"
    __table_args__ = (
        UniqueConstraint("medical_aid_id", "product_id",
                         name="uq_scheme_product_code"),
    )
    id = Column(Integer, primary_key=True)
    medical_aid_id = Column(Integer, ForeignKey("medical_aids.id"), nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    code = Column(String(24), default="", index=True)
    #: Where it came from — a published formulary, or somebody at the counter.
    #: A code the pharmacy typed should not be silently overwritten by next
    #: year's file, and one from a file should be replaceable when it changes.
    source = Column(String(40), default="")
    set_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    medical_aid = relationship("MedicalAid")
    product = relationship("Product")
    set_by = relationship("User")


class OwedItem(Base, TenantMixin):
    """A "to follow" — medicine the patient has paid for and the pharmacy still owes.

    The pharmacy is out of stock, the patient is at the counter, and the choice
    is to send them away or to supply what there is and owe the rest. Every
    pharmacy chooses the second, which means the debt exists whether or not the
    software knows about it. If the software does not, it lives on a note stuck
    to the till, and it is forgotten, or honoured twice, or argued about.

    This is that debt as a record: what is owed, to whom, against which script
    line, and what has been handed over since.
    """
    __tablename__ = "owed_items"
    id = Column(Integer, primary_key=True)
    reference = Column(String(30), nullable=False, index=True)
    prescription_item_id = Column(Integer, ForeignKey("prescription_items.id"),
                                  nullable=True, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=True, index=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    # The sale where the patient paid for the whole quantity, including the part
    # not handed over. It is why this is a debt and not simply a short supply.
    sale_id = Column(Integer, ForeignKey("sales.id"), nullable=True)

    quantity_owed = Column(Integer, default=0)
    quantity_settled = Column(Integer, default=0)
    # outstanding | settled | cancelled
    status = Column(String(20), default="outstanding", index=True)
    promised_for = Column(Date, nullable=True)      # what the patient was told
    notes = Column(Text, default="")

    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    settled_at = Column(DateTime, nullable=True)
    cancelled_reason = Column(String(200), default="")

    prescription_item = relationship("PrescriptionItem")
    patient = relationship("Patient")
    product = relationship("Product")
    created_by = relationship("User")


class CounterMessage(Base, TenantMixin):
    """A note that must surface at the counter, not one filed somewhere.

    Propharm devotes five tabs to these — patient, member, medical aid, scheme
    user, allergies — because the information that stops a mistake is useless if
    it lives on a record nobody opens mid-transaction. A note the pharmacist has
    to go looking for is not a note.

    `severity` is the part that earns its keep:

        info   shown, and that is all
        warn   shown prominently; the pharmacist may proceed
        stop   dispensing is refused until somebody acknowledges it by name

    `stop` is deliberately rare and deliberately blocking. A patient with a
    documented anaphylactic allergy is not a case for a yellow banner that a
    busy assistant scrolls past.
    """
    __tablename__ = "counter_messages"
    id = Column(Integer, primary_key=True)
    # patient | member | scheme | product | doctor
    scope = Column(String(16), nullable=False, index=True)
    target_id = Column(Integer, nullable=True, index=True)   # null = every target in scope
    severity = Column(String(8), default="info", index=True)  # info | warn | stop
    body = Column(Text, nullable=False)
    category = Column(String(30), default="")   # allergy | debt | scheme_rule | clinical
    active = Column(Boolean, default=True, index=True)
    expires_on = Column(Date, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    created_by = relationship("User")


class MessageAcknowledgement(Base, TenantMixin):
    """Who read a blocking message, and when. The reason `stop` is worth having."""
    __tablename__ = "message_acknowledgements"
    id = Column(Integer, primary_key=True)
    # No foreign key: a derived warning (an allergy match) has a negative
    # pseudo-id and no stored row, and it still has to be acknowledgeable.
    message_id = Column(Integer, nullable=False, index=True)
    prescription_id = Column(Integer, ForeignKey("prescriptions.id"), nullable=True)
    acknowledged_by_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    acknowledged_at = Column(DateTime, default=datetime.utcnow)
    note = Column(String(200), default="")

    acknowledged_by = relationship("User")


class Reprint(Base, TenantMixin):
    """Every reprint of a script or a label.

    Labels jam, peel and end up on the wrong box, so reprinting is a daily
    action rather than an exception, but a second label for a controlled
    substance is also the easiest way to make one dispensing look like two.
    Recording who reprinted what costs nothing and answers the question later.
    """
    __tablename__ = "reprints"
    id = Column(Integer, primary_key=True)
    kind = Column(String(12), nullable=False)        # script | label
    prescription_id = Column(Integer, ForeignKey("prescriptions.id"), nullable=True, index=True)
    sale_id = Column(Integer, ForeignKey("sales.id"), nullable=True, index=True)
    reason = Column(String(200), default="")
    printed_by_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    printed_at = Column(DateTime, default=datetime.utcnow, index=True)

    prescription = relationship("Prescription")
    printed_by = relationship("User")


# ---------------------------------------------------------------------------
# General ledger
#
# Double entry, because it is the only bookkeeping that can tell you it is
# wrong. A single-entry list of transactions always adds up to whatever it adds
# up to; a balanced journal cannot hide a missing side.
# ---------------------------------------------------------------------------

class Account(Base, TenantMixin):
    # A code is unique WITHIN a pharmacy, not across the estate.
    #
    # It was globally unique, which reads as harmless until you notice what it
    # means on a shared database: the first pharmacy to start seeds "1000 Cash
    # on hand" and every pharmacy after it fails to seed anything at all,
    # because 1000 is taken. Seventeen pharmacies on this database and exactly
    # one of them had a chart of accounts. Every ledger screen for the other
    # sixteen was empty and nothing anywhere said why.
    __table_args__ = (
        UniqueConstraint("pharmacy_id", "code", name="uq_accounts_tenant_code"),
    )
    __tablename__ = "accounts"
    id = Column(Integer, primary_key=True)
    code = Column(String(10), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    # asset | liability | equity | income | expense
    type = Column(String(12), nullable=False, index=True)
    #: What the pharmacy's accountant calls this account in their own books.
    #:
    #: Ours and theirs are both right and are rarely the same number. An
    #: export that assumes they match is one a bookkeeper re-keys line by
    #: line, which is exactly the work the export exists to remove. Empty
    #: means nobody has said, and the export says so rather than guessing.
    external_code = Column(String(20), default="")
    # A control account is the general ledger's summary of a subledger. Its
    # balance must equal the subledger it controls, and the day it does not is
    # the day something was posted around the subledger instead of through it.
    # That check is the whole reason to keep them separate.
    subledger = Column(String(20), default="", index=True)  # debtors | creditors | stock | vat
    parent_code = Column(String(10), default="")
    # Where this account appears on a statement. `type` says what an account is;
    # this says where a reader expects to find it. Stock and a delivery van are
    # both assets and belong in different halves of the balance sheet, and no
    # amount of inspecting the type column will separate them.
    #
    # current_asset | non_current_asset | current_liability |
    # non_current_liability | equity | revenue | cogs | operating_expense |
    # other_income | other_expense
    section = Column(String(24), default="", index=True)
    # Whether this account IS cash. A cash flow statement has to know, and no
    # combination of type and section can tell it: cash, stock and money owed by
    # a medical scheme are all current assets, and only one of them is something
    # you can pay a supplier with.
    is_cash = Column(Boolean, default=False, index=True)
    active = Column(Boolean, default=True)
    notes = Column(Text, default="")


class JournalEntry(Base, TenantMixin):
    __tablename__ = "journal_entries"
    id = Column(Integer, primary_key=True)
    reference = Column(String(30), nullable=False, index=True)
    period_code = Column(String(10), default="", index=True)
    entry_date = Column(Date, nullable=False, index=True)
    description = Column(String(240), default="")
    # What in the business caused this: sale, credit note, stock receipt.
    source = Column(String(30), default="", index=True)
    source_id = Column(Integer, nullable=True, index=True)
    currency_code = Column(String(5), default="USD")
    # posted | reversed
    status = Column(String(12), default="posted", index=True)
    reverses_id = Column(Integer, ForeignKey("journal_entries.id"), nullable=True)
    #: Which shop the entry belongs to, where it belongs to one.
    #:
    #: Without this the ledger was pharmacy-wide and nothing else was: stock
    #: sits on one shelf, a sale is rung up at one till, and the accounts that
    #: recorded both knew only the group. A four-shop pharmacy could see which
    #: branch sold the most and never which branch made anything, because gross
    #: profit lives here and here had no branches in it.
    #:
    #: NULL is not a gap, it is a real and common answer: a bank charge, a
    #: depreciation run, a head-office invoice and every entry posted before
    #: this column existed belong to the group rather than to a shop. So the
    #: branch filter keeps NULL rows (see branch_scope.install) and the income
    #: statement reports them as unallocated rather than hiding them, because an
    #: expense that silently belongs to nobody is how branch figures stop
    #: adding up to the group's.
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    lines = relationship("JournalLine", back_populates="entry",
                         cascade="all, delete-orphan")
    created_by = relationship("User")


class JournalLine(Base, TenantMixin):
    __tablename__ = "journal_lines"
    id = Column(Integer, primary_key=True)
    entry_id = Column(Integer, ForeignKey("journal_entries.id"), nullable=False, index=True)
    account_code = Column(String(10), nullable=False, index=True)
    debit = Column(Float, default=0.0)
    credit = Column(Float, default=0.0)
    description = Column(String(240), default="")
    # Which subledger party this line belongs to, where it belongs to one — the
    # patient who owes, the supplier who is owed. Without it a control account
    # can be reconciled in total but never by party, which is the only way an
    # actual disagreement gets found.
    party_type = Column(String(20), default="", index=True)   # patient | supplier | scheme
    party_id = Column(Integer, nullable=True, index=True)

    entry = relationship("JournalEntry", back_populates="lines")


class Waybill(Base, TenantMixin):
    """Medicine leaving the shop for somewhere other than the counter.

    A delivery is the one point where dispensed medicine is out of the
    pharmacy's hands and not yet in the patient's. Without a document there is
    no answer to "who had it and when", which matters ordinarily for a lost
    parcel and considerably more when the parcel held a controlled substance.

    Also the hook the deliverer app will need: a waybill is the unit of work
    that gets assigned, carried and signed for.
    """
    __tablename__ = "waybills"
    id = Column(Integer, primary_key=True)
    waybill_number = Column(String(30), nullable=False, index=True)
    sale_id = Column(Integer, ForeignKey("sales.id"), nullable=True, index=True)
    prescription_id = Column(Integer, ForeignKey("prescriptions.id"), nullable=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=True, index=True)

    recipient = Column(String(160), default="")
    address = Column(Text, default="")
    phone = Column(String(30), default="")
    instructions = Column(Text, default="")
    # pending | out | delivered | failed | cancelled
    status = Column(String(12), default="pending", index=True)
    driver_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    # Who actually took it. A delivery signed for by nobody is not a delivery.
    received_by = Column(String(120), default="")
    #: Their actual signature, drawn on the driver's phone at the door, kept
    #: as a data URI.
    #:
    #: A typed name is a claim by the driver about the recipient; a signature
    #: is the recipient's own mark, and it is what a disputed delivery is
    #: argued from when a funder or a patient says the parcel never arrived.
    #: Held as an image rather than parsed, because nothing sorts or filters
    #: on it — it is shown beside the name and that is all.
    signature = Column(Text, default="")
    #: Where the parcel was actually handed over, read off the driver's phone
    #: at the moment they pressed Delivered.
    #:
    #: Not geocoded from `address`, because a Zimbabwean delivery address does
    #: not geocode: "222 Second Street Epworth" comes back from any geocoder
    #: as somewhere approximate or as nothing at all. The driver stood there
    #: and their handset knew exactly where it was, which is better data than
    #: any service would have sold us, free, and already correct.
    delivered_latitude = Column(Float, nullable=True)
    delivered_longitude = Column(Float, nullable=True)
    failure_reason = Column(String(200), default="")
    # A controlled substance leaving the premises needs identity checked at the
    # door, not at the counter it never reached.
    requires_id_check = Column(Boolean, default=False)
    id_number_seen = Column(String(30), default="")

    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    dispatched_at = Column(DateTime, nullable=True)
    delivered_at = Column(DateTime, nullable=True)
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=True, index=True)

    # ---- what the round is worth, and what comes back from it ------------
    #
    # A delivery moves two sums of money and the shop needs both. The fee is
    # revenue the pharmacy earns for driving; the COD is the sale itself, paid
    # at the door instead of at the counter. Neither was recorded anywhere, so
    # a shop running twenty deliveries a day could not say what delivering cost
    # it, what it charged for it, or how much of its takings was in a driver's
    # pocket rather than in a till.
    delivery_fee = Column(Float, default=0.0)
    #: What the driver is to collect. Zero on a delivery already paid for.
    cod_amount = Column(Float, default=0.0)
    #: What the driver actually came back with. Not the same figure — that is
    #: the entire point of recording both.
    cod_collected = Column(Float, default=0.0)
    cod_instrument = Column(String(30), default="")
    cod_reference = Column(String(60), default="")
    #: Handed in and reconciled. Until this is set, the money is on the road,
    #: which is why it must not be counted against the counter's drawer.
    cod_settled_at = Column(DateTime, nullable=True)
    cod_shift_id = Column(Integer, ForeignKey("shifts.id"), nullable=True, index=True)

    #: The driver as a person the pharmacy employs or contracts, which is not
    #: the same as a login. See Driver.
    driver_profile_id = Column(Integer, ForeignKey("drivers.id"),
                               nullable=True, index=True)

    sale = relationship("Sale")
    patient = relationship("Patient")
    driver = relationship("User", foreign_keys=[driver_id])
    created_by = relationship("User", foreign_keys=[created_by_id])
    driver_profile = relationship("Driver", back_populates="waybills")

    @property
    def cod_outstanding(self) -> float:
        """What this delivery still owes the shop."""
        if self.cod_settled_at:
            return 0.0
        return round((self.cod_amount or 0.0) - (self.cod_collected or 0.0), 2)


class Driver(Base, TenantMixin):
    """Somebody who carries medicine out of the shop.

    A driver was a foreign key to `users`, which meant a driver had to be a
    person with a login, and most are not. The runner on the motorbike does
    not use the dispensing system, the courier the shop uses on Saturdays is
    not staff at all, and neither should need a seat licence to be named on a
    waybill.

    It also meant there was nowhere to keep the things you actually need about
    a driver: which vehicle, whose licence, whether it is still valid, what
    their phone number is when a patient has been waiting two hours. And no way
    to ask the questions a delivery operation is run on, who is out right now,
    who is holding cash, whose deliveries fail.

    The `user_id` link stays optional. A driver who is also a staff member gets
    one; a contractor does not.
    """
    __tablename__ = "drivers"
    id = Column(Integer, primary_key=True)
    code = Column(String(20), default="", index=True)
    full_name = Column(String(120), nullable=False)
    phone = Column(String(30), default="")
    alternate_phone = Column(String(30), default="")
    national_id = Column(String(30), default="")

    #: A staff driver has a login; a contracted one does not.
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    #: WHICH SHOP THIS DRIVER WORKS OUT OF, OR ALL OF THEM.
    #:
    #: NULL is "the whole group", and for a driver it is the ORDINARY answer,
    #: not a leftover. A shop with three branches in one city runs one set of
    #: runners between them: the man on the motorbike collects from Central
    #: in the morning and drops at Chinamano after lunch, and a waybill raised
    #: at either shop has to be able to name him. `branch_scope`'s filter
    #: keeps NULL rows at every branch, so one row serves all three - which is
    #: also the only version of this that stays true when somebody adds a
    #: fourth shop.
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=True, index=True)

    #: SO THE BOOT BACKFILL LEAVES THAT NULL ALONE.
    #:
    #: `branches.ensure_backfilled` stamps every NULL `branch_id` it can find
    #: with the default branch at startup. For a driver that would take the
    #: group's runners and quietly make them Central Avenue's on the first
    #: restart - the other two shops' delivery pages would empty overnight,
    #: with nothing said and no record of what the rows used to be.
    __branch_optional__ = True

    #: motorbike | car | van | bicycle | on_foot
    vehicle_type = Column(String(20), default="motorbike")
    vehicle_registration = Column(String(20), default="")
    licence_number = Column(String(40), default="")
    #: A licence that expired last month is a driver who should not be sent
    #: out, and nobody finds that out from a filing cabinet.
    licence_expiry = Column(Date, nullable=True)

    #: Cash the driver holds to make change with on a round. Reconciled the
    #: same way a till float is.
    cash_float = Column(Float, default=0.0)
    #: Above this in uncollected COD the driver should be back at the shop.
    #: A round carrying eight hundred dollars is a different risk from one
    #: carrying forty, and somebody should have set the line in advance.
    cod_limit = Column(Float, default=0.0)

    active = Column(Boolean, default=True, index=True)
    notes = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow)

    # ---- the portal's own four digits -------------------------------------
    #
    # Named identically on every row a portal link can point at — patient,
    # supplier, prescriber, driver — so `services/portal_pins.py` needs to
    # know nothing about which kind of row it has been handed. A hash, never
    # the code.
    portal_pin_hash = Column(String(255), default="")
    portal_pin_set_at = Column(DateTime, nullable=True)
    #: Wrong codes in a row, and the wait that follows five of them.
    portal_failed = Column(Integer, default=0)
    portal_locked_until = Column(DateTime, nullable=True)
    portal_last_seen = Column(DateTime, nullable=True)

    user = relationship("User", foreign_keys=[user_id])
    branch = relationship("Branch", foreign_keys=[branch_id])
    waybills = relationship("Waybill", back_populates="driver_profile")


class Quotation(Base, TenantMixin):
    """A price offered to a company, as at a date.

    WHAT A QUOTATION IS, WHICH DECIDES EVERY FIELD BELOW. It is a PROMISE:
    these medicines, these quantities, at these prices, until this date. A
    clinic takes it to its board and comes back a fortnight later expecting
    the same figures.

    So THE PRICE IS STORED ON THE LINE and never re-read from the catalogue.
    A quote that recomputed itself would change under the customer's feet
    between being sent and being accepted, and the pharmacy would be arguing
    about a document it cannot reproduce. `valid_until` is the honest way to
    stop honouring a price, and it is printed on the paper.

    The one they had was a Word file with the whole thing pasted in as a
    single image - which is why it could not be edited, searched, totalled or
    reprinted, and why the only way to change a quantity was to make another
    one.
    """

    __tablename__ = "quotations"

    id = Column(Integer, primary_key=True)
    #: Ours, sequential per pharmacy. QT-00014.
    number = Column(String(30), nullable=False, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=True,
                       index=True)

    #: WHO IT IS FOR. A company on file where there is one, and the name
    #: written out either way - a quotation is sent to a person at an
    #: address, and half of these go to a clinic nobody has set up as a
    #: customer yet. Making them create the company first is the kind of
    #: step that sends somebody back to Word.
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=True,
                        index=True)
    customer_name = Column(String(160), default="")
    customer_address = Column(Text, default="")
    customer_contact = Column(String(160), default="")
    #: Their own reference, where they gave one. A clinic's procurement
    #: office matches on it and will ask for it back.
    their_reference = Column(String(60), default="")
    #: WHAT THE QUOTATION IS FOR, in a few words - "Stretch Ceilings",
    #: "Clinic resupply, October". A procurement office files by subject and
    #: a quotation with none is one of forty called Quotation.
    subject = Column(String(160), default="")
    #: Most medicines here are zero-rated, so this is null far more often
    #: than not and the line is simply absent when it is. A hard-coded rate
    #: would put VAT on a quotation that should carry none.
    tax_percent = Column(Float, nullable=True)
    #: WHAT THE CUSTOMER HAS ALREADY HANDED OVER against this quotation.
    #:
    #: A deposit, a part payment, a trade-in allowance. It is not a tender -
    #: no drawer has moved in this system and a quotation is not a sale - it
    #: is a FACT ABOUT THE DOCUMENT: "you have paid this much, this is what
    #: is left". Printed on the quotation because that is the figure the
    #: customer reads, and kept here rather than typed into the notes so the
    #: balance can be arithmetic rather than prose.
    #:
    #: Nought by default, which prints nothing: a quotation with no deposit
    #: should not carry a line saying "less paid 0.00".
    amount_paid = Column(Float, default=0.0)
    #: How and when, in their words - "deposit by EcoCash, 12 Dec". Free
    #: text on purpose: this is a receipt somebody else issued and we are
    #: repeating it, not a payment we are recording.
    paid_note = Column(String(120), default="")

    quoted_on = Column(Date, default=date.today, nullable=False, index=True)
    #: HOW LONG THE PRICES HOLD. Never blank in practice: a quotation with no
    #: expiry is a price promised forever, and in this market that is a
    #: promise about the exchange rate as much as about the medicine.
    valid_until = Column(Date, nullable=True)

    currency_code = Column(String(5), default="USD")
    #: A SECOND CURRENCY ON THE SAME PAPER, because that is what they do.
    #: Their existing quote shows "$700usd" and "ZWG24500" on one line, and
    #: a clinic paying locally needs the figure it will actually transfer.
    #: Converted at a rate STORED ON THE QUOTE rather than looked up when it
    #: is printed, for exactly the reason the line prices are stored.
    also_currency = Column(String(5), default="")
    also_rate = Column(Float, nullable=True)

    #: draft while it is being built, sent once it has gone, then accepted,
    #: declined or expired. Never deleted: a price that was offered was
    #: offered.
    status = Column(String(16), default="draft", nullable=False, index=True)
    sent_at = Column(DateTime, nullable=True)

    #: THE PARAGRAPHS, COPIED ONTO THE QUOTE AND EDITABLE AFTERWARDS.
    #: The pharmacy's bank details and standard terms are a setting, so a
    #: new quotation arrives with them already filled in - "minimum work" -
    #: and taking a copy rather than a reference means changing the setting
    #: next year does not silently rewrite what a customer was told last
    #: year.
    banking = Column(Text, default="")
    terms = Column(Text, default="")
    notes = Column(Text, default="")

    prepared_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

    items = relationship("QuotationItem", back_populates="quotation",
                         cascade="all, delete-orphan",
                         order_by="QuotationItem.sort_order")

    def total(self) -> float:
        return round(sum(i.line_total or 0.0 for i in self.items), 2)


class QuotationItem(Base, TenantMixin):
    """One line of a quotation."""

    __tablename__ = "quotation_items"

    id = Column(Integer, primary_key=True)
    quotation_id = Column(Integer, ForeignKey("quotations.id"),
                          nullable=False, index=True)
    #: The catalogue row this came from, WHERE IT CAME FROM ONE. Nullable on
    #: purpose: their quote carries "VACOLITERS" and "IV SOLUTIONS" as
    #: headings and quotes things this pharmacy does not stock, and refusing
    #: a line that is not in the catalogue is how a quotation gets written in
    #: Word instead.
    product_id = Column(Integer, ForeignKey("products.id"), nullable=True)
    #: What the customer reads. Taken from the product and then EDITABLE,
    #: because a clinic's tender asks for its own wording.
    description = Column(String(200), nullable=False, default="")
    #: "AMP", "1L", "200ML" - how it is supplied, which their quote carries
    #: in the drug column and which decides whether a price is comparable.
    pack = Column(String(40), default="")

    quantity = Column(Float, default=1.0)
    #: STORED, NOT DERIVED. See the note on `Quotation`: a quote that
    #: recomputed itself from the catalogue would change between being sent
    #: and being accepted.
    unit_price = Column(Float, default=0.0)
    line_total = Column(Float, default=0.0)
    #: Set where somebody typed over the catalogue's price, so the quote can
    #: say it was a negotiated figure rather than the shelf one.
    was_priced_at = Column(Float, nullable=True)

    #: A heading row - "IV SOLUTIONS" - rather than something being sold.
    #: Theirs has them and they are how a long quote is read.
    is_heading = Column(Boolean, default=False)
    sort_order = Column(Integer, default=0)

    quotation = relationship("Quotation", back_populates="items")


class Setting(Base, TenantMixin):
    """Key/value configuration that belongs to the pharmacy, not to the build.

    Columns would need a migration on every customer's database each time one
    pharmacy asks for a field the others do not have. A row does not.

    WHY THIS IS SCOPED, HAVING NOT BEEN

    It was the one configuration table with no pharmacy on it, and `key` was
    globally unique. On a database serving more than one pharmacy that means
    there was exactly one `company.trading_name`, one `company.vat_no`, one
    `company.bank_account` and one `company.logo` for all of them: whichever
    tenant saved last owned the letterhead, and the next pharmacy to print a
    statement printed somebody else's banking details under somebody else's
    logo, with a VAT number belonging to a different taxpayer.

    Nothing looked wrong. The screen showed what had been saved, the document
    rendered cleanly, and the only way to notice was for two customers to
    compare their invoices.

    Uniqueness is now on (pharmacy_id, key), which is what it always meant: one
    value per key PER PHARMACY.
    """
    __tablename__ = "settings"
    __table_args__ = (
        UniqueConstraint("pharmacy_id", "key", name="uq_settings_pharmacy_key"),
    )

    id = Column(Integer, primary_key=True)
    key = Column(String(120), nullable=False, index=True)
    value = Column(Text, default="")
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class Pharmacy(Base):
    """One pharmacy business. The tenant.

    Everything above a branch: the company that holds the licence, signs the
    medical-aid agreements and owns the patient records. A single-shop pharmacy
    has one of these and one branch under it and never thinks about either.

    This sits above `Branch` rather than replacing it because the two answer
    different questions. A branch is where stock physically is — the Avondale
    shelf tells you nothing about Bulawayo. A pharmacy is who the data belongs
    to, and crossing that line is not an inconvenience, it is one business
    reading another's patients.
    """
    __tablename__ = "pharmacies"

    id = Column(Integer, primary_key=True)
    name = Column(String(160), nullable=False)
    trading_name = Column(String(160), default="")
    # The regulator's number for the business. Branches carry their own too.
    registration_no = Column(String(60), default="")
    #: What a tax invoice has to carry. Read off a real till slip: it prints
    #: the shop's VAT number under the address, above the customer's own.
    vat_number = Column(String(30), default="")
    #: The ZIMRA taxpayer number. Separate from the VAT number on purpose —
    #: a shop can be registered for one and not the other.
    tin = Column(String(30), default="")
    phone = Column(String(30), default="")
    email = Column(String(160), default="")
    address = Column(Text, default="")
    city = Column(String(80), default="")
    #: Suspending a tenant has to be possible without deleting their records —
    #: a pharmacy that stops paying still owns its patients' histories, and the
    #: regulator requires those be kept.
    active = Column(Boolean, default=True, index=True)
    #: A demonstration tenant rather than a pharmacy.
    #:
    #: Explicit, rather than worked out from the name. demo_tenant.py names it
    #: "RX5000 Demonstration Pharmacy" and renames it again when a demo is
    #: abandoned, so every reader that wanted to exclude it was matching on a
    #: string somebody else owned. The patient app's directory is the first
    #: screen in the product that lists the estate, and a prospect's practice
    #: shop appearing in a real patient's pharmacy picker is the kind of thing
    #: a name match stops catching the day the name changes.
    is_demo = Column(Boolean, default=False, index=True)

    #: THE MOMENT THIS SHOP STARTED TRADING FOR REAL, where it has had one.
    #:
    #: A pharmacy is rehearsed in before it is used. Staff ring up fictional
    #: baskets to learn the till, a trainer dispenses to a made-up patient, and
    #: somebody tests a claim against a funder's sandbox. All of it lands in
    #: the same tables as the real thing, because it IS the same software - and
    #: on the morning the doors open, the shop's own history is mostly
    #: rehearsal and nothing says so.
    #:
    #: What that costs is not tidiness. Care Xpress went live with 45,000
    #: practice sales behind it and sixteen rehearsal bags sitting in the
    #: awaiting-payment queue, which is $660 of money no cashier can ever
    #: collect, offered to three counters, every day, for ever. A takings
    #: report for "this month" averaged a real morning against a fortnight of
    #: training. Neither is a bug in the report; both are the report faithfully
    #: adding up two different kinds of row.
    #:
    #: ONE FACT, AND EVERYTHING ELSE IS DERIVED. Not a flag on every row -
    #: 45,000 of them, and the next pharmacy's 45,000 after that, each needing
    #: a backfill that can only guess. A single moment per shop answers it for
    #: every table that carries a date, for rows written before this column
    #: existed, and for the ones written tomorrow.
    #:
    #: NULL means nobody has said, and that is not the same as "all of it is
    #: real". A shop that has never recorded going live is read as entirely
    #: live, because that is what every pharmacy on this system was before
    #: this column existed and a column must not rewrite their history by
    #: appearing. See `services/going_live.py`, which is the only place that
    #: interprets it.
    went_live_at = Column(DateTime, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)

    branches = relationship("Branch", back_populates="pharmacy")


class Branch(Base, TenantMixin):
    """One trading location of the business.

    A single-shop pharmacy has exactly one of these and never thinks about it.
    A group has several, and then the thing that matters is that **stock is held
    per branch**: the Avondale shop having twenty boxes tells you nothing about
    what is on the shelf in Bulawayo. Anything that counts stock has to say which
    branch it is counting, or the number is worse than no number.

    `is_default` exists so that every row written before branches existed, and
    every till that has not been told where it is, has somewhere to belong. A
    nullable branch on a sale would mean "we do not know which shop sold this",
    which is not a state worth allowing.
    """
    __tablename__ = "branches"

    id = Column(Integer, primary_key=True)
    #: Which business this shop belongs to. The anchor of the whole tenancy:
    #: anything reachable from a branch is reachable from exactly one pharmacy.
    pharmacy_id = Column(Integer, ForeignKey("pharmacies.id"), nullable=True, index=True)
    code = Column(String(12), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    # Its own registration: a branch is licensed in its own right, and the
    # number that prints on a receipt is the branch's, not the group's.
    registration_no = Column(String(40), default="")
    #: THE NUMBER A FUNDER PAYS, where this shop has its own.
    #:
    #: AHFoZ issue a provider number per premises and every claim is
    #: adjudicated against it: it is what NH263 call `practiceNumber` and what
    #: tells the funder which pharmacy to pay. The prescriber's own has been on
    #: `Doctor` since the beginning; the pharmacy's own had nowhere to go,
    #: which did not matter while claims were adjudicated in this software and
    #: is the first thing a real switch asks for.
    #:
    #: Blank means this shop claims under the business's number, which is the
    #: ordinary case and is kept with the pharmacy's other statutory
    #: identifiers in the company profile rather than repeated here.
    ahfoz_number = Column(String(40), default="")
    phone = Column(String(40), default="")
    email = Column(String(120), default="")
    address = Column(Text, default="")
    city = Column(String(80), default="")
    responsible_pharmacist = Column(String(120), default="")
    is_default = Column(Boolean, default=False)
    active = Column(Boolean, default=True)

    # ---- stopped from head office -------------------------------------
    #
    # Distinct from `active`, which means "this shop exists". Frozen means the
    # shop exists and nobody there may write anything: no sale, no dispensing,
    # no stock movement, no cash-up. It is what head office reaches for when a
    # branch is under investigation, when a stock take must not move underneath
    # the counters, or when a manager has walked out with the keys.
    #
    # Reading is deliberately still allowed. A frozen branch that cannot even
    # look up a patient's allergies is a branch that will find a way around the
    # freeze, and the point is to stop the money moving rather than to stop the
    # pharmacists thinking.
    frozen = Column(Boolean, default=False, index=True)
    frozen_at = Column(DateTime, nullable=True)
    frozen_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    #: Never optional in the API. A branch stopped without a stated reason is
    #: an argument nobody can settle afterwards.
    frozen_reason = Column(String(300), default="")

    #: Where the shop is, for the map. Nullable because a pharmacy that has not
    #: pinned its branches yet should not be shown at latitude nought, which is
    #: in the Gulf of Guinea.
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)

    pharmacy = relationship("Pharmacy", back_populates="branches")
    frozen_by = relationship("User", foreign_keys=[frozen_by_id])


class UserPermission(Base, TenantMixin):
    """One thing a person may do that their role does not already allow.

    A role is a good default and a bad rule. Every pharmacy has the assistant
    who is trusted to void a sale, the locum pharmacist who must not touch
    pricing, the manager who runs two branches and the owner's daughter who
    does the banking on Fridays, and none of them fits a five-word role.

    What happens without this is not that those people are refused. It is that
    somebody gives them an administrator's login, because that is the only
    thing that works, and from then on the audit trail says "admin" for
    everything and the whole control structure is decoration.

    So a grant is one capability, on one person, optionally on one branch, from
    somebody named, with a reason. `allow=False` is the other direction: a
    role that permits something this person specifically may not do.
    """
    __tablename__ = "user_permissions"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    #: See services.permissions.CAPABILITIES.
    capability = Column(String(60), nullable=False, index=True)
    #: Scoped to one shop where it should be. A manager who may authorise a
    #: write-off at Avondale should not thereby authorise one in Bulawayo.
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=True, index=True)
    #: False takes the capability away from somebody whose role would grant it.
    allow = Column(Boolean, default=True)
    reason = Column(String(300), default="")

    # ---- the dimensions a yes/no cannot express ------------------------
    #
    # Real authority in a pharmacy is bounded, and the bound is the whole
    # point. "May void a sale" is not how anybody actually delegates: it is
    # "may void a sale under twenty dollars, at this branch, until the locum
    # leaves, and anything larger needs me". A permission model that can only
    # say yes or no forces every one of those into a yes, which is how an
    # assistant ends up able to void a five-hundred-dollar sale because
    # somebody needed them to void a five-dollar one.
    #
    #: The ceiling, in base currency or in units depending on the capability.
    #: Nought means no ceiling.
    limit_value = Column(Float, default=0.0)
    #: Per day rather than per act, where that is the sensible bound — four
    #: small voids in an afternoon is a pattern a single-transaction limit
    #: cannot see.
    daily_limit = Column(Float, default=0.0)
    #: Above the ceiling, may they proceed with somebody else's approval, or
    #: not at all? A refusal that cannot be escalated is one people work around.
    escalates = Column(Boolean, default=True)
    #: Requires a second named person every time, whatever the amount. For the
    #: acts where one signature was never enough.
    dual_approval = Column(Boolean, default=False)
    #: Only during the hours this person is on. Blank means any time.
    #: "00:00-23:59" style, kept as text because a pharmacy that trades over
    #: midnight makes a time column into two columns and an argument.
    hours = Column(String(20), default="")
    #: Which days, as initials — "MTWTFSS" with blanks for the days off.
    #: Blank means any day.
    days = Column(String(7), default="")

    granted_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    granted_at = Column(DateTime, default=datetime.utcnow)
    #: A locum's grant should die with the locum. Nullable for a standing one.
    expires_on = Column(Date, nullable=True, index=True)
    active = Column(Boolean, default=True, index=True)

    user = relationship("User", foreign_keys=[user_id])
    granted_by = relationship("User", foreign_keys=[granted_by_id])
    branch = relationship("Branch", foreign_keys=[branch_id])


class ComplianceDocument(Base, TenantMixin):
    """A licence, certificate or clearance a branch must hold, and when it dies.

    A pharmacy in Zimbabwe trades on a stack of paper that all expires: the
    MCAZ premises licence, the responsible pharmacist's practice certificate,
    the city health shop licence, fire brigade clearance, the ZIMRA tax
    clearance, the dangerous drugs permit. Each has its own issuer, its own
    renewal month and its own consequence for lapsing, and the consequence for
    the first two is that the shop closes.

    Every pharmacy manages this in a lever-arch file and a diary, and the
    failure is always the same: nobody notices a certificate expired until an
    inspector does, or until a wholesaler refuses an order because the licence
    number on file has lapsed. The renewal is rarely difficult. Knowing it is
    due is the whole problem.

    WHY THE DOCUMENT IS STORED HERE AND NOT ONLY THE DATE

    A date without the certificate behind it is a claim. An inspector asks to
    see the licence, not to see a system saying there is one, and the copy in
    the file is at head office while the inspection is at the branch. The file
    is held as bytes on the row for the same reason the logo is: a pharmacy
    running one machine in a back office has no object store, and a path into a
    filesystem is a broken link the first time somebody restores a backup onto
    a different box.
    """
    __tablename__ = "compliance_documents"

    id = Column(Integer, primary_key=True)
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=False, index=True)
    #: Which of the known kinds this is — see services.compliance.KINDS. Free
    #: text rather than an enum so a pharmacy can hold a document nobody
    #: anticipated without waiting for a release.
    kind = Column(String(40), nullable=False, index=True)
    #: What it is called where a kind does not cover it.
    title = Column(String(160), default="")
    #: The number on the certificate — the thing a wholesaler or an inspector
    #: asks for, and the reason a lapsed one blocks an order.
    reference = Column(String(80), default="")
    issuer = Column(String(120), default="")
    issued_on = Column(Date, nullable=True)
    #: The date everything here exists for. Nullable because some documents do
    #: not expire, and pretending they do puts a false renewal in a diary.
    expires_on = Column(Date, nullable=True, index=True)
    #: What it costs to renew, so a year of compliance can be budgeted rather
    #: than discovered a certificate at a time.
    renewal_cost = Column(Float, default=0.0)

    #: The certificate itself. A date without the document behind it is a
    #: claim; an inspector asks to see the licence.
    file_name = Column(String(200), default="")
    file_type = Column(String(80), default="")
    file_data = Column(Text, default="")          # base64 data URI
    file_bytes = Column(Integer, default=0)

    notes = Column(Text, default="")
    #: Superseded rather than deleted. Last year's certificate is the proof the
    #: shop was licensed last year, which is exactly what an audit asks about.
    superseded_by_id = Column(Integer, ForeignKey("compliance_documents.id"),
                              nullable=True)
    active = Column(Boolean, default=True, index=True)

    created_at = Column(DateTime, default=datetime.utcnow)
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    branch = relationship("Branch")
    created_by = relationship("User", foreign_keys=[created_by_id])

    @property
    def days_left(self) -> int | None:
        if not self.expires_on:
            return None
        return (self.expires_on - date.today()).days


class TransferNote(Base, TenantMixin):
    """One movement of stock between two branches: the document, not the line.

    WHY THIS EXISTS AT ALL

    `BranchTransfer` holds one product and one quantity, and the reference is
    minted per row. So a van carrying fourteen products produced fourteen
    unrelated transfers, fourteen references and fourteen pieces of paper for
    one journey - and nothing in the system could say that those fourteen
    things travelled together, were signed for together, or went missing
    together.

    The pharmacies already had the right shape and we did not. Their IBT
    credit note is one header - two branches, a document number, an assistant,
    a station - with many stock lines under it, and a custody block at the
    foot naming the driver, the vehicle and the security guard who checked it
    out of the building. That document is what a dispute is actually argued
    from, so this model is it rather than an idea of it.

    WHAT `status` MEANS, AND THE ONE WORD THAT FIXES A REAL BUG

        requested   raised, over the approval threshold, nothing has moved
        despatched  it has left the sending branch and nobody has looked at it
        counted     somebody at the receiving branch has counted it
        closed      every line agreed, or every disagreement has been settled
        cancelled   it never went

    **"In transit" means `despatched` and deliberately not `counted`.**

    Before this, receiving part of a transfer left the rest outstanding for
    ever: send ten, book in nine, and one unit sat in the group's
    stock-in-transit figure with nobody told and nothing to resolve. At the
    next stocktake the receiving branch was short and looked wrong. The system
    quietly accused the person who had been honest about the count.

    A note that has been counted has ARRIVED, whatever the counts said. The
    disagreement is a `TransferDiscrepancy` with an owner and an ending, and
    the stock-in-transit figure goes back to meaning what it says: boxes
    nobody has opened yet.
    """
    __tablename__ = "transfer_notes"

    id = Column(Integer, primary_key=True)
    reference = Column(String(30), nullable=False, index=True)
    from_branch_id = Column(Integer, ForeignKey("branches.id"), nullable=False,
                            index=True)
    to_branch_id = Column(Integer, ForeignKey("branches.id"), nullable=False,
                          index=True)
    #: requested | despatched | counted | closed | cancelled
    status = Column(String(12), default="despatched", nullable=False,
                    index=True)

    raised_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    #: The till or desk it was captured at, which their own note carries as
    #: "Station No". Free text rather than a terminal id: a note is often
    #: written up at a desk that is not an enrolled till, and refusing to
    #: record the station because the machine is not enrolled would lose the
    #: one fact that lets somebody find who captured it.
    station_no = Column(String(20), default="")
    #: Their "Order No": whatever the receiving branch asked for this against.
    order_no = Column(String(40), default="")
    notes = Column(Text, default="")

    #: WHERE A SEND-BACK POINTS. Their form carries "Original Invoice Nr" and
    #: "Reason For Send Back" on the same sheet, because sending stock back is
    #: the same document travelling the other way rather than a new kind of
    #: thing. Null on an ordinary note.
    original_note_id = Column(Integer, ForeignKey("transfer_notes.id"),
                              nullable=True)
    send_back_reason = Column(Text, default="")

    # ---- the custody block, straight off their paper ------------------
    #
    # Recorded rather than printed blank, because the question a dispute asks
    # is "who had the box", and a signature on a sheet in a filing cabinet in
    # another building cannot answer it. The printed note still carries ruled
    # lines for the wet signatures; these are what the system knows.
    driver_name = Column(String(80), default="")
    vehicle_registration = Column(String(20), default="")
    driver_signed = Column(Boolean, default=False)
    security_signed_by = Column(String(80), default="")
    security_signed_at = Column(DateTime, nullable=True)
    company_reference = Column(String(40), default="")

    #: A PHOTOGRAPH OF THE PAPER, which is optional and is not the record.
    #:
    #: The branches already fill in an IBT note by hand and sign it, and that
    #: sheet is what gets waved in a disagreement three weeks later. The
    #: system holds the counts, the names and the times; what it cannot hold
    #: is the driver's and the security guard's wet signatures. So the
    #: receiving end may hang the photograph on the note.
    #:
    #: Optional on purpose. A required photograph means a count sheet that
    #: cannot be submitted because somebody's phone is flat, and the count is
    #: the thing worth having. It points at `script_documents`, which is
    #: already a general file store with its own size limit, hash and
    #: mime-type handling - a second one would be a second thing to get wrong.
    paper_document_id = Column(Integer, ForeignKey("script_documents.id"),
                               nullable=True)

    #: WHO AUTHORISED IT FROM OUTSIDE THE BRANCH, where somebody despatched
    #: stock from a shop they do not work in. Ordinarily null. The check is in
    #: `branches.despatch`; this is the record of the override being used, so
    #: that head office can list every one rather than discovering them.
    authorised_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    despatched_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    despatched_at = Column(DateTime, default=datetime.utcnow)
    #: WHEN THE RECEIVING SHOP ASKED, where this began as a request
    #: rather than as a despatch.
    #:
    #: A note raised by the holding shop IS the despatch; one asked for
    #: by the receiving shop waits until the holding shop agrees.
    #: Afterwards the two are the same row in the same status, so
    #: "where did this transfer come from" could only be guessed from
    #: whether the raiser happened to work at the other end. NULL means
    #: it was never a request, which is most of them.
    requested_at = Column(DateTime, nullable=True)
    counted_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    counted_at = Column(DateTime, nullable=True)
    closed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    from_branch = relationship("Branch", foreign_keys=[from_branch_id])
    to_branch = relationship("Branch", foreign_keys=[to_branch_id])
    lines = relationship("BranchTransfer", back_populates="note")


class TransferDiscrepancy(Base, TenantMixin):
    """Two counts of one line disagree, and that disagreement is a record.

    NOBODY FILES THIS AGAINST ANYBODY

    It is raised by the system, from two numbers, the moment a count is
    recorded. That is the whole design: the person at the receiving end is
    asked to record what they counted, and nothing more. They do not report a
    shortage, they do not accuse a colleague in another shop, and the row that
    appears is not addressed to anybody's conduct.

    This matters because of what was happening without it. The receiving
    screen could only confirm the whole transfer, so somebody holding nine
    boxes against a note for ten had two options: confirm a figure they had
    not counted, or do nothing and let the difference surface weeks later as
    their own shrinkage. Both of those end with the honest person in trouble,
    which is how a control stops being used.

    WHERE THE DIFFERENCE GOES

    `carried_by_branch_id` is the decision, and it defaults to the SENDING
    branch: a hub picking for twelve shops should carry its own picking errors
    rather than pushing them onto the shops. Whoever settles can put it
    somewhere else - stock genuinely lost on the road is not the sender's
    picking error - and has to say so in `settlement`.

    Settling is `stock.settle_transfer`, it is bounded like the four acts that
    carry a figure, and it writes one explicit stock movement. Never a silent
    adjustment: a difference that corrects itself invisibly is the bug this
    table exists to remove, wearing a different hat.
    """
    __tablename__ = "transfer_discrepancies"

    id = Column(Integer, primary_key=True)
    note_id = Column(Integer, ForeignKey("transfer_notes.id"), nullable=False,
                     index=True)
    line_id = Column(Integer, ForeignKey("branch_transfers.id"),
                     nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)

    sent_quantity = Column(Integer, nullable=False)
    counted_quantity = Column(Integer, nullable=False)
    #: counted minus sent. Negative is short, positive is over. Stored rather
    #: than derived so a report can filter and sum on it without recomputing
    #: a subtraction in six places.
    difference = Column(Integer, nullable=False)

    #: short | over | damaged | wrong_item | expiry_mismatch
    #:
    #: `short` and `over` are set from the arithmetic. The other three are
    #: what the receiving branch can say about a line they counted in full -
    #: ten arrived and two were broken is not a disagreement about the count.
    kind = Column(String(16), default="short", nullable=False, index=True)
    #: open | answered | settled
    status = Column(String(10), default="open", nullable=False, index=True)

    raised_at = Column(DateTime, default=datetime.utcnow)
    #: What the receiving branch said about it when they counted.
    counted_note = Column(Text, default="")

    #: The sending branch's account of it. Asked for as "what do you think
    #: happened", never as "explain yourself".
    answered_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    answer = Column(Text, default="")
    answered_at = Column(DateTime, nullable=True)

    settled_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    settlement = Column(Text, default="")
    settled_at = Column(DateTime, nullable=True)
    carried_by_branch_id = Column(Integer, ForeignKey("branches.id"),
                                  nullable=True)
    #: The movement settling it wrote, so the row points at its own
    #: consequence rather than leaving somebody to match it up by timestamp.
    movement_id = Column(Integer, ForeignKey("stock_movements.id"),
                         nullable=True)

    note = relationship("TransferNote")
    product = relationship("Product")


class BranchTransfer(Base, TenantMixin):
    """Stock moving from one branch to another.

    Deliberately two-sided and not instant. Goods despatched from Avondale are
    not yet on the shelf in Bulawayo, and a system that pretends otherwise will
    show stock at the receiving branch that nobody can physically sell. A
    transfer is raised, then received, and the difference between the two is
    stock in transit, which is a real thing a group needs to see.
    """
    __tablename__ = "branch_transfers"

    id = Column(Integer, primary_key=True)
    #: WHICH DOCUMENT THIS LINE IS ON. Nullable only for the rows that existed
    #: before notes did; the migration gives each of those its own one-line
    #: note, because that is honestly what they were.
    note_id = Column(Integer, ForeignKey("transfer_notes.id"), nullable=True,
                     index=True)
    reference = Column(String(30), nullable=False, index=True)
    from_branch_id = Column(Integer, ForeignKey("branches.id"), nullable=False)
    to_branch_id = Column(Integer, ForeignKey("branches.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    quantity = Column(Integer, nullable=False)
    # requested | despatched | received | cancelled
    #
    # "requested" exists because the blueprint asks for a supervisor to agree
    # a transfer before the stock leaves, and because moving stock between
    # shops had no gate of any kind: anybody holding `stock.transfer` could
    # send any branch's stock anywhere, instantly, and nothing about the
    # screen looked wrong.
    #
    # It is not compulsory. The client's own blueprint lists the transfer
    # approval model as a decision still to be confirmed with them — all
    # transfers, or only those above a threshold — so this ships with the
    # threshold at zero, meaning no approval, which is exactly how it behaved
    # before. A pharmacy turns it on by naming a figure.
    status = Column(String(12), default="despatched")
    requested_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    approved_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    approved_at = Column(DateTime, nullable=True)
    #: How much of it has actually arrived. A lorry that brings eight of ten
    #: is the ordinary case, and a transfer that can only be received whole
    #: forces somebody to lie about one or the other.
    quantity_received = Column(Integer, default=0)
    #: WHAT SOMEBODY SAID THEY COUNTED, which is not the same fact as what was
    #: booked onto the shelf and must not share a column with it.
    #:
    #: `quantity_received` is stock: it moves shelves and it can only ever be
    #: what physically arrived. This is testimony: a person stood in front of
    #: the boxes and said how many there were. On an ordinary line the two are
    #: equal and nothing is learned by having both. On the line that matters -
    #: the one where the note says ten and the counter says nine - they are
    #: the two halves of the disagreement, and collapsing them into one column
    #: would destroy the evidence at exactly the moment it is needed.
    #:
    #: Null means nobody has counted this line yet, which is different from
    #: counting it and finding nothing. Zero is a count.
    counted_quantity = Column(Integer, nullable=True)
    #: Which batches actually left, as [{batch_number, expiry_date, quantity}].
    #:
    #: Written when the stock is despatched and replayed when it is received, so
    #: that the boxes arrive carrying what they left with. Without it the
    #: receiving branch created one batch with no expiry at all, and a transfer
    #: silently erased the dates off every pack it moved: stock that had been
    #: dated at one shop arrived at the next looking like stock nobody had ever
    #: checked, and a genuinely short-dated pack arrived indistinguishable from
    #: the rest.
    #:
    #: A list rather than a column because one transfer can draw on several
    #: batches with different expiries, and flattening them to a single date
    #: would have to choose between overstating and understating the shelf life.
    #:
    #: Held as JSON text, the way `cashup_json` and the gateway's request and
    #: response bodies are, rather than as a JSON column: this codebase keeps no
    #: JSON columns, and the type maps differently on SQLite and PostgreSQL,
    #: which is a dialect problem nobody needs for a field only two functions
    #: read. `drawn_lines()` is the only thing that should parse it.
    drawn_json = Column(Text, default="")

    def drawn_lines(self) -> list[dict]:
        """What left the sending branch, batch by batch. Empty for older rows."""
        if not self.drawn_json:
            return []
        try:
            lines = json.loads(self.drawn_json)
        except (TypeError, ValueError):
            return []
        return lines if isinstance(lines, list) else []
    notes = Column(Text, default="")
    despatched_by_id = Column(Integer, ForeignKey("users.id"))
    received_by_id = Column(Integer, ForeignKey("users.id"))
    despatched_at = Column(DateTime, default=datetime.utcnow)
    received_at = Column(DateTime)

    from_branch = relationship("Branch", foreign_keys=[from_branch_id])
    to_branch = relationship("Branch", foreign_keys=[to_branch_id])
    product = relationship("Product")
    note = relationship("TransferNote", back_populates="lines")


class PaymentInstrument(Base, TenantMixin):
    """One thing money can arrive on, named the way the pharmacy names it.

    "Mobile money 119.00" is not a figure anybody can reconcile. EcoCash, Omari
    and InnBucks are three different businesses that settle into three
    different accounts on three different timetables, and the incumbent's own
    cash-up sheet has a column for each — USD, EcoCash USD, Swipe USD, Swipe
    ZWG, EcoCash ZWG — because that is what the bank statements look like.

    The till already knew this and had nowhere to put it, so it wrote the
    wallet into the front of the tender's free-text reference and the takings
    screen read it back out by splitting on the first space. That works until
    somebody types "Ecocash-0779", or a part payment writes "part payment"
    into the same field, and then the money moves to a wallet nobody has, in
    silence. An instrument is a fact about a payment, not a note about it.

    A row rather than a constant because the list is not the same in two
    pharmacies: one banks with CBZ and one with Stanbic, one takes InnBucks and
    one does not, and a new wallet appearing in the market should not need a
    release. Both the till and the cash-up read this table, which is the point
    — they cannot disagree about what the columns are if there is only one list.
    """
    __tablename__ = "payment_instruments"
    __table_args__ = (
        UniqueConstraint("pharmacy_id", "code", name="uq_instrument_code"),
    )

    id = Column(Integer, primary_key=True)
    code = Column(String(30), nullable=False, index=True)
    name = Column(String(60), nullable=False)
    #: Which of the coarse tender families this belongs to. The ledger and the
    #: existing reports group on this, so it stays.
    method = Column(String(20), default="cash", index=True)
    #: Comma-separated currency codes this instrument can actually take.
    #: InnBucks is USD only; offering ZiG on it produces a payment the customer
    #: cannot make.
    currencies = Column(String(60), default="")
    #: Where it lands. A wallet number, a merchant code, a bank account — what
    #: somebody needs in order to tick this column off against a statement.
    settles_to = Column(String(120), default="")
    #: Does this one physically sit in the drawer at close of trade? Cash does.
    #: A swipe does not, and asking somebody to count it is how a cash-up comes
    #: to be signed off without being read.
    is_cash_drawer = Column(Boolean, default=False)
    #: Money the driver collects at the door. Never in the till while the round
    #: is out, and reconciled against the driver rather than the cashier.
    is_delivery = Column(Boolean, default=False)
    active = Column(Boolean, default=True, index=True)
    sort_order = Column(Integer, default=100)
    created_at = Column(DateTime, default=datetime.utcnow)

    @property
    def currency_list(self) -> list:
        return [c.strip().upper() for c in (self.currencies or "").split(",") if c.strip()]


class PettyCash(Base, TenantMixin):
    """Money in or out of the drawer that was not a sale.

    A pharmacy pays the window cleaner out of the till, buys milk, refunds a bus
    fare. Without a record of it the drawer is short at cash-up by exactly that
    amount, every time, and the cashier is asked to explain a variance that is
    not theirs. The incumbent's cash-up screen carries the note "Petty Cash
    Transactions NOT shown in Grid" — it knows the money left and keeps it out
    of the sales list, which is right.

    Signed rather than typed: negative is money out, positive is money in
    (a float top-up, change brought from the safe). One column and a sign beats
    two columns and a rule about which to use.
    """
    __tablename__ = "petty_cash"
    id = Column(Integer, primary_key=True)
    shift_id = Column(Integer, ForeignKey("shifts.id"), nullable=True, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=True, index=True)
    amount = Column(Float, nullable=False)
    currency_code = Column(String(5), default="")
    category = Column(String(40), default="")     # cleaning, transport, refreshments…
    description = Column(String(240), default="")
    reference = Column(String(60), default="")
    # Whether a receipt or slip was produced. A payout with no receipt is not
    # forbidden, a bus fare rarely has one, but it should be countable.
    receipt_seen = Column(Boolean, default=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

    user = relationship("User")


class DrawerOpening(Base, TenantMixin):
    """The drawer came open. Which drawer, who, and whether a sale asked for it.

    WHY A ROW RATHER THAN NOTHING AT ALL.

    A drawer that opens on a sale needs no record: the sale is the record. The
    one that matters is the other one — the drawer opened with no sale behind
    it, to break a twenty or to put a float back. Every till in the world has
    that button and it is the oldest hole in retail: open the drawer, take a
    note, close it, and the count at the end is short with nothing to point at.

    The control is not to forbid it, because making change is real work and a
    counter that cannot open its own drawer gets one propped open with a pen.
    The control is that it is counted and attributed. "Opened eleven times
    without a sale, nine of them by one person, on the day the drawer was forty
    short" is a sentence somebody can act on, and it cannot be written without
    these rows.

    So a no-sale is recorded with a name against it and shown on the cash-up
    beside the variance, in the same place and for the same reason as the
    voids.
    """
    __tablename__ = "drawer_openings"
    id = Column(Integer, primary_key=True)
    #: The run it belongs to. NULL only where somebody opened a drawer with no
    #: shift of their own open, which the endpoint refuses, so in practice set.
    shift_id = Column(Integer, ForeignKey("shifts.id"), nullable=True, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    #: "sale" where a receipt opened it, "no_sale" where a person asked.
    #: Sales are not recorded here today — the sale is its own record — but the
    #: column exists so that counting no-sales never depends on this table
    #: holding only one kind of thing.
    reason = Column(String(20), default="no_sale", index=True)
    #: What the person said they were opening it for. Required by the endpoint
    #: for a no-sale: a row reading "opened" with nothing beside it is a hole
    #: with a timestamp on it.
    note = Column(String(200), default="")
    #: Whether the pulse actually reached a printer. A drawer kicked at a till
    #: with no roll configured did not open, and recording it as though it did
    #: would put a phantom opening on somebody's cash-up.
    opened = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

    user = relationship("User")


class LayBy(Base, TenantMixin):
    """Goods set aside, paid for over time, collected when settled.

    Different from a COD in the way that matters: with a COD the goods have
    gone and the money has not. With a lay-by the money is coming and the goods
    have not gone — they are off the shelf, in the back, belonging to nobody
    until the last instalment.

    Two consequences the accounting has to respect, and both are easy to get
    wrong in a way that flatters the figures:

    **A deposit is not income.** It is money held on behalf of a customer, and
    the pharmacy owes either the goods or the money back. Booking it as revenue
    overstates profit and hides a liability, and the day a lay-by is cancelled
    the "revenue" has to be unwound. Nothing here recognises a sale until the
    final payment.

    **The stock is gone from the shelf the moment the lay-by is raised.** It is
    physically in the back and cannot be sold to anybody else, so it comes out
    of available stock immediately — not on completion. A system that leaves it
    on hand will cheerfully sell the same box twice.
    """
    __tablename__ = "laybys"
    id = Column(Integer, primary_key=True)
    layby_number = Column(String(30), nullable=False, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=True, index=True)
    # open | completed | cancelled
    status = Column(String(12), default="open", index=True)
    total = Column(Float, default=0.0)
    # What the customer must have paid before the goods can leave. Held on the
    # record rather than recomputed, because a policy that changes next month
    # must not retrospectively alter an agreement made today.
    minimum_deposit = Column(Float, default=0.0)
    due_date = Column(Date, nullable=True, index=True)
    notes = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    completed_at = Column(DateTime, nullable=True)
    cancelled_at = Column(DateTime, nullable=True)
    # Kept when a lay-by is cancelled, where the pharmacy's terms allow it. The
    # rest is refunded.
    cancellation_fee = Column(Float, default=0.0)
    # The sale raised on completion, so the two records point at each other.
    sale_id = Column(Integer, ForeignKey("sales.id"), nullable=True)

    patient = relationship("Patient")
    created_by = relationship("User", foreign_keys=[created_by_id])
    items = relationship("LayByItem", back_populates="layby",
                         cascade="all, delete-orphan")
    payments = relationship("LayByPayment", back_populates="layby",
                            cascade="all, delete-orphan")

    @property
    def paid(self) -> float:
        return round(sum(p.amount for p in self.payments), 2)

    @property
    def balance(self) -> float:
        return round((self.total or 0) - self.paid, 2)


class LayByItem(Base, TenantMixin):
    """A line on a lay-by, priced when it was agreed.

    The price is copied rather than looked up, because a lay-by is an agreement
    made on a day. A customer paying over three months should not find the
    balance has moved because the shelf price did.
    """
    __tablename__ = "layby_items"
    id = Column(Integer, primary_key=True)
    layby_id = Column(Integer, ForeignKey("laybys.id"), nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    quantity = Column(Integer, default=1)
    unit_price = Column(Float, default=0.0)

    layby = relationship("LayBy", back_populates="items")
    product = relationship("Product")


class LayByPayment(Base, TenantMixin):
    """One instalment. Append-only: a correction is a negative payment."""
    __tablename__ = "layby_payments"
    id = Column(Integer, primary_key=True)
    layby_id = Column(Integer, ForeignKey("laybys.id"), nullable=False, index=True)
    amount = Column(Float, nullable=False)
    method = Column(String(20), default="cash")
    currency_code = Column(String(5), default="")
    reference = Column(String(60), default="")
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    layby = relationship("LayBy", back_populates="payments")
    user = relationship("User")




class StockTake(Base, TenantMixin):
    """A physical count of the shelves, against what the system believes.

    Shrinkage is invisible without this. A pharmacy can reconcile its till to
    the cent every day and still be losing stock, because the till only knows
    about things that were sold.

    A count is a session rather than an event: it opens, lines are counted over
    hours or days, and it is closed once — at which point the variances become
    stock movements and the shelves and the system agree again. Nothing is
    adjusted before the close, so a half-finished count leaves the system exactly
    as it was.
    """
    __tablename__ = "stock_takes"
    id = Column(Integer, primary_key=True)
    reference = Column(String(30), nullable=False, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=True, index=True)
    # open | closed | abandoned
    status = Column(String(12), default="open", index=True)
    # Narrows what is expected to be counted, so a pharmacy can count one aisle
    # on a Tuesday rather than the whole shop on a Sunday.
    scope_category = Column(String(40), default="")
    scope_bin = Column(String(20), default="")

    #: THE SCHEDULE, because a controlled drug is not on the same cycle as
    #: paracetamol. The controlled register has to tie to the shelf, and that
    #: count is weekly where the front shop is quarterly - so it is a scope
    #: dimension rather than something a counter picks out by eye.
    scope_schedule = Column(String(20), default="")

    #: ONLY WHAT HAS NOT BEEN COUNTED FOR THIS LONG. A cycle count, and the
    #: only kind a busy pharmacy keeps up: the real failure of stock taking
    #: is not inaccuracy, it is that the same easy aisle is counted every
    #: month while the back of the dispensary has not been counted since the
    #: shop opened. Nought means "however recently it was counted".
    scope_stale_days = Column(Integer, default=0)
    notes = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    closed_at = Column(DateTime, nullable=True)
    closed_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    created_by = relationship("User", foreign_keys=[created_by_id])
    closed_by = relationship("User", foreign_keys=[closed_by_id])
    lines = relationship("StockTakeLine", back_populates="stock_take",
                         cascade="all, delete-orphan")


class StockTakeLine(Base, TenantMixin):
    """One product counted.

    `expected` is captured when the line is counted rather than read at close,
    because a count that takes two days would otherwise compare Monday's count
    against Wednesday's system figure and call the difference shrinkage.
    """
    __tablename__ = "stock_take_lines"
    id = Column(Integer, primary_key=True)
    stock_take_id = Column(Integer, ForeignKey("stock_takes.id"),
                           nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    counted = Column(Integer, nullable=False)
    expected = Column(Integer, nullable=False)
    unit_cost = Column(Float, default=0.0)
    counted_at = Column(DateTime, default=datetime.utcnow)
    counted_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    note = Column(String(240), default="")

    #: WHAT THE FIRST PASS SAID, kept when a line is counted again.
    #:
    #: Recounting already replaced the figure, which is the right behaviour
    #: and threw away the only evidence that anybody had been wrong: a line
    #: counted 40 and then 4 is a different conversation from a line counted
    #: 4 first time, and after the overwrite they were the same record. Null
    #: on a line nobody has had to count twice, which is almost all of them.
    first_counted = Column(Integer, nullable=True)
    recounted_at = Column(DateTime, nullable=True)
    recounted_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    #: HOW MANY OF THE UNITS COUNTED WERE OUT OF DATE.
    #:
    #: A stock take is the only time anybody looks at every box on a shelf,
    #: so it is when expired stock is found - and a count that comes back as
    #: one number throws that away. Counted INSIDE the figure, not beside it:
    #: the units are physically on the shelf and the count has to agree with
    #: the shelf. Taking them off it is a separate decision by a separate
    #: person, which is why nothing here writes them off.
    expired_units = Column(Integer, default=0)
    #: WHAT THE PRICES SHOULD BE, PROPOSED WHILE SOMEBODY HOLDS THE BOX.
    #:
    #: A count is the one occasion in the year anybody reads every label on
    #: a shelf, so it is the cheapest moment to notice that a cost is stale
    #: or a price was never put up. Writing it straight to the product would
    #: change what the till charges in the middle of a count that has not
    #: been signed off - so it is recorded here and applied when the count
    #: is committed, beside the stock it was found with.
    #:
    #: Null means nobody proposed a change, which is not the same as
    #: proposing nought: a product that genuinely costs nothing is a
    #: statement somebody has to make on purpose.
    new_cost_price = Column(Float, nullable=True)
    new_unit_price = Column(Float, nullable=True)
    priced_at = Column(DateTime, nullable=True)
    priced_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    #: the take, because a count is reconciled line by line and a line
    #: that has to join to its parent to say where it was counted is a
    #: line that gets reported without it.
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=True, index=True)

    stock_take = relationship("StockTake", back_populates="lines")
    product = relationship("Product")
    # BOTH NAMED, because there are now two people on a line: whoever counted
    # it and whoever counted it again. Left implicit, the second foreign key
    # made the first ambiguous and the whole model stopped mapping.
    counted_by = relationship("User", foreign_keys=[counted_by_id])
    recounted_by = relationship("User", foreign_keys=[recounted_by_id])

    @property
    def variance(self) -> int:
        return (self.counted or 0) - (self.expected or 0)


class StockTakeBatch(Base, TenantMixin):
    """One batch of one product, as it was found on the shelf.

    WHY A COUNT THAT ONLY TOTALS IS HALF A COUNT

    `StockTakeLine` records that seventy were on the shelf against sixty on
    the system. For a pharmacy the ten is rarely the interesting part. What
    the count is FOR is finding that thirty of those seventy expire in March
    and nobody had noticed - a figure a product total cannot hold and that
    `expired_units` could only say as one lump, with no batch and no date
    against it.

    So a line may carry its batches. Each row is what a person read off a
    box: the number printed on it, the expiry printed on it, and how many
    were there.

    THE BATCH MAY BE ONE THE SYSTEM HAS NEVER HEARD OF, which is why
    `stock_batch_id` is nullable. A box on a shelf that the records do not
    know about is the most important thing a count can find, and a model
    that could only describe batches it already held would quietly discard
    it. The number and the date are therefore kept as text and a date in
    their own right, never only as a pointer.

    THE LINE'S TOTAL REMAINS THE COUNT. These rows explain it; they do not
    replace it. `line.counted` is what the variance is posted from, and a
    sum of batches that disagreed with it would be two answers to "how many
    were on the shelf" - see `stocktake.batch_total`, which is the one place
    that reconciles them and says so on the screen rather than picking one.
    """
    __tablename__ = "stock_take_batches"
    id = Column(Integer, primary_key=True)
    stock_take_line_id = Column(Integer, ForeignKey("stock_take_lines.id"),
                                nullable=False, index=True)
    #: The batch this is, where the system knows it. Null for a box found on
    #: a shelf that no delivery ever recorded.
    stock_batch_id = Column(Integer, ForeignKey("stock_batches.id"),
                            nullable=True, index=True)
    #: As printed on the box. Kept whether or not `stock_batch_id` is set,
    #: because the pointer can be wrong and the carton cannot.
    batch_number = Column(String(60), default="")
    expiry_date = Column(Date, nullable=True)
    counted = Column(Integer, nullable=False, default=0)
    #: What the system believed this batch held when the line was counted.
    #: Nought for a batch it had never heard of, which is itself the finding.
    expected = Column(Integer, nullable=False, default=0)
    note = Column(String(240), default="")
    counted_at = Column(DateTime, default=datetime.utcnow)
    counted_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=True,
                       index=True)

    line = relationship("StockTakeLine", backref="batches")

    @property
    def variance(self) -> int:
        return int(self.counted or 0) - int(self.expected or 0)


class LegacyTransaction(Base, TenantMixin):
    """One bill, payment or credit note raised in the previous system.

    WHY THIS EXISTS

    When the debtors' book came across, all that came with it was an age
    analysis: five buckets per account and nothing else. 304 accounts, no
    invoices, no dates, no medicines. So a statement could say an account
    owed 21,832.84 and account for 159.00 of it - the part this system had
    billed - and the rest sat in a paragraph saying it had been carried over.
    Handing that to a hospital's accounts office is asking them to pay a
    number on trust.

    These rows are the old system's own transaction report, imported as it
    was written. They are NOT sales: nothing dispensed them here, no stock
    moved for them, and no claim was raised. They exist so a statement can
    show one continuous history in date order instead of a cliff at the day
    the pharmacy changed software.

    THE BALANCE IS NOT RECOMPUTED FROM THEM. `AccountOpeningBalance` remains
    what is owed and what it is aged at - those figures were aged by the
    software that raised the bills. These explain that figure; they do not
    restate it, and a statement that added them together would double the
    debt.
    """
    __tablename__ = "legacy_transactions"
    id = Column(Integer, primary_key=True)
    account_id = Column(Integer, ForeignKey("credit_accounts.id"),
                        nullable=False, index=True)
    #: As printed on the old report: INV, PMT, CRN.
    kind = Column(String(12), default="INV", index=True)
    reference = Column(String(40), default="", index=True)
    happened_at = Column(DateTime, nullable=True, index=True)
    gross = Column(Float, default=0.0)
    discount = Column(Float, default=0.0)
    #: What the transaction came to. Negative for a payment or a credit
    #: note, so a column of them sums to the movement on the account.
    net = Column(Float, default=0.0)
    #: The old system's own running balance after this row, kept because it
    #: is the figure the customer has seen on every statement until now.
    running = Column(Float, nullable=True)
    source = Column(String(120), default="")
    imported_at = Column(DateTime, default=datetime.utcnow)

    account = relationship("CreditAccount")


class LegacyTransactionLine(Base, TenantMixin):
    """One item on a transaction from the previous system."""
    __tablename__ = "legacy_transaction_lines"
    id = Column(Integer, primary_key=True)
    transaction_id = Column(Integer, ForeignKey("legacy_transactions.id"),
                            nullable=False, index=True)
    #: The old system's own code. Kept as text: it is not this system's
    #: catalogue and must never be matched into it by accident.
    item_code = Column(String(60), default="")
    description = Column(String(240), default="")
    quantity = Column(Float, default=0.0)
    gross = Column(Float, default=0.0)
    discount_percent = Column(Float, default=0.0)
    net = Column(Float, default=0.0)

    transaction = relationship("LegacyTransaction", backref="lines")


class ScriptChange(Base, TenantMixin):
    """What changed on a prescription, and who changed it.

    A script is the one record in this system that carries clinical weight, and
    it is editable. Without a trail, "the dose was changed" has no answer to
    "by whom, from what, and when", and that question is asked precisely when
    something has gone wrong.

    Append-only. A correction is another row.
    """
    __tablename__ = "script_changes"
    id = Column(Integer, primary_key=True)
    prescription_id = Column(Integer, ForeignKey("prescriptions.id"),
                             nullable=False, index=True)
    prescription_item_id = Column(Integer, ForeignKey("prescription_items.id"),
                                  nullable=True, index=True)
    field = Column(String(40), nullable=False)
    old_value = Column(String(240), default="")
    new_value = Column(String(240), default="")
    reason = Column(String(240), default="")
    changed_at = Column(DateTime, default=datetime.utcnow, index=True)
    changed_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    changed_by = relationship("User")




class DosageAbbreviation(Base):
    """A short code a dispenser types, and the words that print on the label.

    Typing "one tablet three times a day after food" forty times a day is how
    directions end up abbreviated on the label itself, which is where a patient
    reads them. So the abbreviation lives here and the full sentence prints:
    the dispenser types `1t tds pc`, the label says what the patient needs.

    Seeded with the codes in common use, and editable — every pharmacy has its
    own shorthand and one it inherited from whoever trained there.
    """
    __tablename__ = "dosage_abbreviations"
    id = Column(Integer, primary_key=True)
    code = Column(String(20), unique=True, nullable=False, index=True)
    # What prints on the label, in words a patient can follow.
    expansion = Column(String(200), nullable=False)
    # Latin or trade origin, for a dispenser who wants to know what it means.
    meaning = Column(String(120), default="")
    category = Column(String(30), default="")   # frequency | route | timing | quantity
    # Where a code is known to be read two ways. ISMP publishes a list of
    # abbreviations implicated in real dispensing errors, and several of them
    # are in daily use in Zimbabwean practice — `od` is once-daily here and the
    # right eye in the ophthalmic literature. This system never prints a code on
    # a label, which removes most of that risk, but the ambiguity is still there
    # at the moment somebody types it. So it is written down beside the code
    # rather than left to whoever trained the dispenser.
    caution = Column(String(200), default="")
    active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class MedicalAidDueDate(Base):
    """When a scheme is contracted to pay, so the pharmacy can chase on time.

    A memorandum of understanding gives a pharmacy the dates it will be paid on.
    Nothing in this system knew them, so "are we overdue or is it simply not due
    yet" was a question answered from memory, and a claim chased too early
    annoys the scheme while one chased too late is written off.
    """
    __tablename__ = "medical_aid_due_dates"
    id = Column(Integer, primary_key=True)
    medical_aid_id = Column(Integer, ForeignKey("medical_aids.id"),
                            nullable=False, index=True)
    # Day of the month a submission is due, and the day payment is expected.
    submit_by_day = Column(Integer, default=0)
    payment_day = Column(Integer, default=0)
    # Days after submission, where a scheme works to a lag rather than a date.
    payment_lag_days = Column(Integer, default=0)
    notes = Column(Text, default="")
    reminder_days_before = Column(Integer, default=3)
    active = Column(Boolean, default=True)
    updated_at = Column(DateTime, default=datetime.utcnow)

    medical_aid = relationship("MedicalAid")



class DispenseAttempt(Base, TenantMixin):
    """A dispensing that was tried and refused, so it can be come back to.

    WHAT HAPPENED BEFORE THIS TABLE EXISTED: nothing. A dispenser pressed Pay
    & dispense, the server refused it - no AHFoZ number on the pharmacy, a
    repeat already spent, a pack that would not scan, a scheme with no member
    number - a red notice appeared, and that was the end of the record. The
    script went back on the worklist looking exactly like one nobody had
    touched. At a counter with four people waiting, the next dispenser repeats
    the attempt, gets the same refusal, and nobody can answer "how often does
    this happen and on what" because the only trace was a toast nobody kept.

    So each refusal is kept with the words the dispenser was shown, and the
    lines that were selected, which is what makes it something to come back to
    rather than a complaint: the script is reopened with the same items ticked.

    IT IS NOT AN AUDIT ROW. `AuditLog` already records the request and its
    status, and it is the wrong place to look for this: it is written for
    whoever is investigating, keyed on paths and users, and nobody at a
    dispensary counter opens it. This is a worklist, read by the person who has
    to finish the job.

    A row is closed when the same script does go out - see `settled_at`. The
    trail keeps the closed ones: "it failed twice at eleven and went out at
    noon" is the sentence somebody will need when the scheme asks why the
    claim is late.
    """
    __tablename__ = "dispense_attempts"
    id = Column(Integer, primary_key=True)
    prescription_id = Column(Integer, ForeignKey("prescriptions.id"),
                             index=True, nullable=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), index=True,
                        nullable=True)
    #: Who was standing at the counter. Null only if the refusal happened
    #: before anybody was identified, which should not be reachable.
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    attempted_at = Column(DateTime, default=datetime.utcnow, index=True)
    #: What the dispenser was shown, in the words they read. Stored rather than
    #: regenerated: the message is the record, and the rule behind it may well
    #: have been changed by the time anybody reads this.
    reason = Column(Text, default="")
    #: The HTTP status, which is how a refusal ("you may not") is told apart
    #: from a fault ("it broke"). The screen groups on it.
    status_code = Column(Integer, default=0)
    #: The prescription lines that were ticked, comma separated, so reopening
    #: the script restores the same selection rather than all of it.
    item_ids = Column(String(300), default="")
    #: The medicines, as they read, for somebody scanning the list. Held as
    #: text because the lines may have changed or gone by the time this is
    #: read, and what was attempted is the fact being recorded.
    lines = Column(Text, default="")
    #: When the same script was dispensed successfully. Null while it is still
    #: outstanding, which is what the screen's default filter asks for.
    settled_at = Column(DateTime, nullable=True)
    #: The sale that finally carried it, for the row that wants to link on.
    settled_sale_id = Column(Integer, ForeignKey("sales.id"), nullable=True)

    patient = relationship("Patient")
    prescription = relationship("Prescription")
    user = relationship("User")


# Fail here rather than on the first query.
#
# SQLAlchemy configures mappers lazily, so a broken relationship — two foreign
# keys to the same table and no `foreign_keys=` to say which one is meant —
# imports perfectly and then raises on whatever query happens to run first.
# That has happened twice in this file: once on Shift.user, once on
# Sale.cashier, and the second time it broke all sixty reports at once while
# `from app.main import app` still printed "ok".
#
# Configuring eagerly turns a silent import into a loud one.
from sqlalchemy.orm import configure_mappers as _configure_mappers  # noqa: E402

_configure_mappers()


class AiConversation(Base, TenantMixin):
    """One question put to the assistant, and what it answered.

    Kept because the useful ones are asked once and wanted again a week later:
    "what did it say about the slow-moving lines". Holding them only in the tab
    means the answer to a question worth twelve seconds of a model's time is
    thrown away by a page refresh.

    Stored per user rather than per pharmacy. The questions people ask an
    assistant are working notes, and a shared log of everybody's half-formed
    queries is something staff learn to avoid rather than use.

    The answer is kept verbatim, including the figures it quoted. Re-running the
    question later would answer about today, which is a different question, and
    silently substituting one for the other is how a record stops being one.
    """
    __tablename__ = "ai_conversations"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=False)
    question = Column(Text, nullable=False)
    answer = Column(Text, nullable=False, default="")
    # Which model wrote it. An answer from a different model a year from now is
    # not the same evidence, and the log should say so rather than imply it is.
    model = Column(String(60), default="")
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

    user = relationship("User")


class SampleReceipt(Base, TenantMixin):
    """Medicine samples received from a manufacturer's representative.

    A rep leaves a box of something on the counter. It is medicine, it is in the
    pharmacy, and it is not stock: it was not bought, it cannot be sold, and it
    does not appear on any invoice. Which is exactly why it goes missing from the
    records — every other medicine in the building arrives through a purchase
    order and leaves through a till, and a sample does neither.

    MCAZ expects a pharmacy to account for what it holds. A box of samples with
    no paper trail is the easiest thing in the shop to be wrong about, and
    "a rep left them, I think in March" is not an answer.

    Modelled as a receipt with movements against it, the same shape as the
    controlled register, because it is the same question: what came in, what went
    out, to whom, and what is left.
    """
    __tablename__ = "sample_receipts"
    id = Column(Integer, primary_key=True)
    reference = Column(String(30), nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    # Who left them. A company and a person, because the company is who the
    # pharmacy deals with and the person is who actually walked in.
    supplier_name = Column(String(160), default="")
    representative = Column(String(120), default="")
    batch_number = Column(String(60), default="")
    expiry_date = Column(Date, nullable=True, index=True)
    quantity_received = Column(Integer, default=0)
    quantity_remaining = Column(Integer, default=0)
    received_at = Column(DateTime, default=datetime.utcnow, index=True)
    received_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    notes = Column(Text, default="")

    product = relationship("Product")
    received_by = relationship("User")
    movements = relationship("SampleMovement", back_populates="receipt",
                             cascade="all, delete-orphan")


class SampleMovement(Base, TenantMixin):
    """One thing that happened to a sample: issued, returned, destroyed, expired.

    A sample is never sold, so there is no sale to attach it to and no till entry
    to find it in later. This is the only record that it left, and the balance it
    carries is the only figure anybody can check against the shelf.
    """
    __tablename__ = "sample_movements"
    id = Column(Integer, primary_key=True)
    receipt_id = Column(Integer, ForeignKey("sample_receipts.id"), nullable=False, index=True)
    # issued | returned | destroyed | expired | counted
    movement = Column(String(20), nullable=False)
    quantity = Column(Integer, default=0)
    balance_after = Column(Integer, default=0)
    # Who got it. A patient where there is one on file, and a name either way,
    # because a sample is often handed to somebody who is not a patient yet.
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=True)
    given_to = Column(String(120), default="")
    # Destroying medicine needs a second person watching, the same as writing off
    # a controlled item. The field exists so the requirement can be enforced.
    witness_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    reason = Column(Text, default="")
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    #: WHERE THE SAMPLE WENT OR CAME FROM. Samples are held on a shelf
    #: in one shop like any other stock.
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=True, index=True)

    receipt = relationship("SampleReceipt", back_populates="movements")
    patient = relationship("Patient")
    user = relationship("User", foreign_keys=[user_id])
    witness = relationship("User", foreign_keys=[witness_id])


class ConsentEvent(Base, TenantMixin):
    """Permission given or withdrawn, as an event rather than a flag.

    `marketing_opt_in = True` answers "may we message them" and nothing else. It
    cannot answer when they agreed, what they were told, through which channel,
    who recorded it, or whether they have since said stop, and those are the
    questions asked when somebody complains, which is the only time the answer
    matters.

    So the boolean stays as a fast read and this is the record behind it. A
    withdrawal never deletes the grant: the fact that somebody once agreed and
    later changed their mind is two facts, and erasing the first one leaves a
    pharmacy unable to say why it ever sent anything.
    """
    __tablename__ = "consent_events"
    id = Column(Integer, primary_key=True)
    # patient | lead | contact — one table rather than three near-identical ones,
    # because the question and the evidence are the same whoever it is about.
    subject_type = Column(String(16), nullable=False, index=True)
    subject_id = Column(Integer, nullable=False, index=True)
    # sms | whatsapp | email | phone | post | all
    channel = Column(String(16), default="all", index=True)
    # granted | withdrawn
    state = Column(String(12), nullable=False)
    # How it was taken: verbal at the counter, a signed form, the patient portal,
    # a reply of STOP, or imported from whatever came before. "Imported" is not
    # consent and is recorded as what it is.
    captured_via = Column(String(24), default="counter")
    # What they were actually told. Consent to wording nobody kept is not
    # evidence of anything.
    wording = Column(Text, default="")
    note = Column(Text, default="")
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    #: WHERE THE PATIENT GAVE IT. Recorded, and deliberately NOT used to
    #: hide the consent from another shop: a patient who consented at
    #: one branch and presents at another has consented, and a branch
    #: that could not see it would ask them again. See
    #: `branch_scope.STAMPED_NOT_SCOPED`.
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=True, index=True)

    user = relationship("User")


class ClinicalTerm(Base):
    """A word the pharmacy is allowed to record in a clinical field.

    Allergies and chronic conditions were free text, and both are read by code
    rather than only by people. An allergy raises a blocking warning at
    dispensing by matching the typed words against product names and active
    ingredients; a chronic condition decides whether a patient's repeat is
    treated as urgent. So "penicilin" with one L is not a typo that somebody
    tidies up later — it is a safety check that silently never fires, on the
    one record whose whole purpose is to fire.

    A catalogue fixes that by making the common answer a click rather than a
    spelling. It stays open, though: `POST /api/clinical-terms` adds a term at
    the moment somebody needs one, because a locked vocabulary in a pharmacy is
    a vocabulary people work around by typing into the notes field, and an
    allergy recorded in the notes warns nobody at all.

    `synonyms` exist because the patient says one word and the box says another
    — "aspirin" for acetylsalicylic acid, "sulfa" for sulphonamides. They widen
    what the dispensing check matches without asking the counter to know the
    pharmacological name.
    """
    __tablename__ = "clinical_terms"
    id = Column(Integer, primary_key=True)
    # allergy | condition
    kind = Column(String(20), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    # Comma-separated alternatives matched alongside the name.
    synonyms = Column(String(300), default="")
    # drug | food | environmental | "" — grouping for the picker, not clinical.
    category = Column(String(40), default="")
    # Seeded terms are common enough to offer first; ones added at the counter
    # are kept but not promoted until somebody uses them.
    common = Column(Boolean, default=False, index=True)
    active = Column(Boolean, default=True)
    times_used = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    created_by = relationship("User")

    __table_args__ = (
        UniqueConstraint("kind", "name", name="uq_clinical_term_kind_name"),
    )


class ScannerLink(Base, TenantMixin):
    """A phone borrowed as a barcode scanner, and the counter it is serving.

    A pharmacy that has not bought a scanner for every station still has a
    camera in everybody's pocket. This is the pairing between one of those and
    one workstation, so that a scan taken in somebody's hand appears on the
    screen they are standing at.

    WHY THE PHONE IS A DUMB INPUT DEVICE

    It sends a string and is told "sent". It is never given the patient, the
    medicine or the script, and the token it holds can do nothing else. That
    is the whole security design: a phone left on a counter, or a pairing
    forwarded to somebody who should not have it, can put a code into one
    screen that a pharmacist is looking at. It cannot read a record.

    WHY THE PAIRING CODE IS DRAWN AS A QR OF A LINK

    It was a Code 128 of the six characters, because this product could
    already draw one and the scanner page could already read one. That was
    true and it still left the step this feature exists to remove: the phone
    had to be ON the scanner page before its camera was any use, so somebody
    had to find the page first and point second.

    A phone's own camera app acts on one kind of payload, a URL, and will not
    surface a Code 128 at all. So the symbol is now a QR of an address
    carrying the code: point the camera, open what it offers, and the page
    pairs as it loads. The characters are still printed under it and the
    scanner page still reads a code through its own viewfinder, so the
    original two routes survive as the fallbacks they always were.

    WHY IT EXPIRES THREE TIMES

    `expires_at` is how long an unclaimed code is worth offering — minutes,
    because it is on a screen in a dispensary. `closed_at` is the end of the
    session itself. A pairing that lives until somebody remembers to end it is
    a pairing that outlives the shift, the member of staff, and the phone.

    `prior_until` is the third, and it is there because the code now rotates
    while somebody is looking at it. See the two columns themselves.
    """
    __tablename__ = "scanner_links"
    id = Column(Integer, primary_key=True)
    #: Short, single use, and only useful before it is claimed.
    code = Column(String(16), nullable=False, index=True)
    #: The code this one replaced, still claimable until `prior_until`.
    #:
    #: WHY A ROTATING CODE NEEDS A MEMORY
    #
    #: The code changes every half minute while the pairing panel is open, so
    #: that what is on the screen is never stale and never worth
    #: photographing. Between a camera reading the symbol and the phone
    #: actually claiming it there is a PERSON: the camera shows a banner, they
    #: look at it, they tap it, the page loads. That is seconds, sometimes
    #: ten, and a rotation landing inside it would refuse the one scan with
    #: "that code is not one this pharmacy is showing" — at the first thing a
    #: new user is ever asked to do.
    #:
    #: So the code it replaced goes on working for a window longer than any
    #: plausible human delay. Both are single use and both still die; what
    #: this buys is that the rotation is invisible rather than a coin toss.
    prior_code = Column(String(16), nullable=True, index=True)
    prior_until = Column(DateTime, nullable=True)
    #: pending | live | closed
    status = Column(String(10), default="pending", nullable=False, index=True)
    #: Whose session this is. Scans arrive as though this person had scanned.
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=True, index=True)
    #: What the desktop calls itself, so the phone can say what it is attached
    #: to. "Dispensing 2" is the difference between a scan going to the right
    #: counter and somebody wondering why nothing happened.
    station = Column(String(60), default="")
    #: What the phone calls itself, for the same reason in the other direction.
    device = Column(String(80), default="")
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    expires_at = Column(DateTime, nullable=True)
    claimed_at = Column(DateTime, nullable=True)
    last_seen_at = Column(DateTime, nullable=True)
    closed_at = Column(DateTime, nullable=True)

    user = relationship("User")


class ScannerScan(Base, TenantMixin):
    """One string a paired phone sent, waiting to be picked up.

    Written down rather than pushed through memory. The obvious design is an
    in-process queue and a socket, and it is wrong here for a dull reason:
    nothing guarantees the phone's request and the desktop's stream are being
    served by the same worker, and a scan delivered to the wrong process is a
    scan that silently never arrives. A row is seen by every worker, survives a
    restart mid-shift, and costs a poll of a tiny indexed table.

    The latency that buys is under half a second, against a person moving a
    phone to the next box.
    """
    __tablename__ = "scanner_scans"
    #: A scan belongs to whichever pharmacy the link does.
    TENANT_PARENT = "link"
    id = Column(Integer, primary_key=True)
    link_id = Column(Integer, ForeignKey("scanner_links.id"), nullable=False, index=True)
    #: The raw string off the camera. Resolved by the desktop, not here: the
    #: phone is an input device and the screen is what knows the context.
    code = Column(String(200), nullable=False)
    #: How the phone read it: "barcode" off the bars, or "ocr" off the printed
    #: digits on a pack whose bars are missing, faded or were never there.
    #:
    #: Carried all the way to the station rather than dropped here, because it
    #: decides whether the reading may act on its own. A decoder either
    #: decodes or stays silent; the camera reading digits misreads
    #: confidently, and a station that cannot tell the two apart has to treat
    #: both as gospel or neither. Defaults to "barcode", which is what every
    #: scan sent before this column existed was.
    source = Column(String(12), default="barcode")
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    #: Set when a desktop stream has handed it over. Kept rather than deleted,
    #: so "the phone says it sent it and nothing happened" has an answer.
    delivered_at = Column(DateTime, nullable=True, index=True)

    link = relationship("ScannerLink")


class PrescriptionCapture(Base, TenantMixin):
    """A photograph of a script, and what was read off it.

    WHY NOT A `ScannerScan`

    A scan is a string: `code` is `String(200)` and the whole contract of that
    table is "a string the desktop resolves". A capture is a photograph that
    gets read, proposed, accepted or thrown away - it has a state, a lifetime
    and an answer - so it gets its own table rather than being squeezed into a
    column that was never about images.

    WHAT IT IS FOR

    Everything this product knows about a prescription was typed in by a
    dispenser: the patient, the prescriber, three to six medicines, their
    quantities, their directions. That typing is the slowest part of a
    dispensing and the place where a mistake reaches a patient. The phone
    already paired to the counter has a camera; this is what it sends.

    A PARSE IS A PROPOSAL, NEVER AN ANSWER

    `parsed_json` is what a reading of the paper suggests, and the station
    shows it as somebody else's reading until a dispenser has looked at it.
    Which is why the parse is kept here and the console is filled FROM it,
    rather than the parse being written straight onto a script: a proposal
    that has already been saved is not a proposal.

    THE BYTES ARE NOT HERE

    They are in a `ScriptDocument`, which already knows how to keep a file
    with its digest, how to find it again by patient, and how to be sent to a
    funder. A second place to keep an image would be a second place for the
    pharmacy's own record of the paper to go missing from.
    """
    __tablename__ = "prescription_captures"
    #: A capture belongs to whichever pharmacy the pairing does - the same rule
    #: as a scan, and for the same reason: there is no signed-in user on the
    #: phone's side of this, so the pairing is the only thing that knows.
    TENANT_PARENT = "link"

    id = Column(Integer, primary_key=True)
    #: The pairing it was taken on. What says which counter's screen this is
    #: about to move, and nullable for nothing: a capture with no pairing has
    #: nowhere to go.
    link_id = Column(Integer, ForeignKey("scanner_links.id"), nullable=False,
                     index=True)
    #: The file itself, kept where every other photograph of paper is kept.
    document_id = Column(Integer, ForeignKey("script_documents.id"),
                         nullable=True, index=True)
    #: reading | read | unreadable | used | discarded
    #:
    #: `reading` is what the counter's skeletons are standing in for, and it is
    #: the state the row is created in - before the reading is attempted, not
    #: after - because the screen is told to go and wait the instant the image
    #: lands. `unreadable` is a real answer and says so in `error`; a capture
    #: that failed must not look like one that is still going.
    state = Column(String(12), default="reading", index=True)
    #: What the OCR read, verbatim, kept for two reasons: a dispenser who can
    #: see the words can find a medicine the catalogue did not match, and a
    #: parse that went wrong can be explained afterwards instead of guessed at.
    ocr_text = Column(Text, default="")
    #: The structured proposal, as JSON: patient, prescriber, lines. Every
    #: field in it carries what was READ beside what was matched, so a failed
    #: match cannot render the same as an empty one.
    parsed_json = Column(Text, default="")
    #: Filled only where the reading identified one person beyond doubt - a
    #: unique name AND date of birth. Anything less is candidates on the
    #: screen, because a script dispensed under the wrong patient's name is a
    #: fault this product has already had.
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=True,
                        index=True)
    #: Where the dispenser took the proposal, once they did. A capture that
    #: filled a script is the evidence linking the paper to the claim.
    prescription_id = Column(Integer, ForeignKey("prescriptions.id"),
                             nullable=True, index=True)
    taken_at = Column(DateTime, default=datetime.utcnow, index=True)
    #: Set when a desktop stream has told the counter about it. The same rule
    #: as a scan, and for the same reason: a high-water mark held inside one
    #: open stream loses anything that arrives while that stream is
    #: reconnecting, and a capture the phone says it sent and no screen ever
    #: moved for is the worst failure this feature has.
    delivered_at = Column(DateTime, nullable=True, index=True)
    #: How long the reading took, in milliseconds. On the row rather than in
    #: the log because the whole proposal rests on this being quick enough to
    #: stand behind a skeleton, and that is a claim somebody should be able to
    #: check against real scripts rather than a demo.
    read_ms = Column(Integer, nullable=True)
    #: In words, for the screen. Empty while it is going and while it worked.
    error = Column(String(300), default="")

    link = relationship("ScannerLink")
    document = relationship("ScriptDocument")


class Terminal(Base, TenantMixin):
    """A machine the shop has vouched for, so a four-digit code works on it.

    A code is not a password. It is four digits, it is tapped in beside a name
    on an open roster, and its whole security case is that it is worth nothing
    away from the counter. This row is what "away from the counter" means.

    Without it, a code entered anywhere a session exists is honoured - which
    is what the till lock already did before `at_the_counter` existed, and is
    why a stolen four digits typed into a laptop at home was indistinguishable
    from the same four digits typed at the till it belongs to. A terminal
    turns that into a claim the shop has to have made once, in person, by
    somebody who could already sign in.

    WHAT IT IS NOT: AUTHORITY
    -------------------------
    This grants nothing. It says only "this machine is in this shop", and the
    person's own code and their own role decide everything that follows. That
    is the reason the token can live in a plain file beside the executable
    where anyone at the machine can read it: whoever can read it is already
    standing in the pharmacy, and on its own it opens nothing at all.

    It is therefore the opposite of a machine fingerprint, which is what the
    obvious design reaches for. `services/station` derives its station id
    server-side rather than storing one, and says in its own comment that this
    is deliberate, so a restored backup cannot inherit another machine's
    identity. A token issued once and held in a file has the same property for
    the same reason: the identity is the token, and a copied database carries
    no machines with it.

    WHY A BROWSER IS NEVER A TERMINAL
    ---------------------------------
    The token is injected by the desktop shell before any page script runs
    (`window.__RX5000_TERMINAL__`, set from `terminal.txt` in `main.rs`). A
    browser tab has nothing to inject it, so a browser simply has no terminal
    and asks for a username and a password - the rule implemented by doing
    nothing at all, which is the only way a rule like this holds.

    WHY IT DOES NOT EXPIRE ON IDLE
    ------------------------------
    `ScannerLink`, which this mirrors in nearly every other respect, unpairs
    itself after four quiet hours, and that is right for a phone somebody
    borrowed. A shop's own till is not borrowed. A terminal that died
    overnight would greet the morning shift with an enrolment screen, so
    revocation here is explicit - `close()`, plus the status check on every
    request - and `last_seen_at` is for a human reading a list of machines,
    not for the server deciding anything.
    """
    __tablename__ = "terminals"
    id = Column(Integer, primary_key=True)
    #: What the counter calls itself. "Dispensing 2" is what a person reading a
    #: list of machines, or a trail of codes, actually recognises.
    name = Column(String(60), nullable=False, default="")
    #: What the machine calls itself, recorded when it claims the code, so a
    #: list of terminals can be matched against the hardware in the building
    #: by somebody who was not there when it was enrolled.
    machine = Column(String(120), default="")
    #: Short, single use, and worth nothing once claimed.
    code = Column(String(16), nullable=False, index=True)
    #: The code this one replaced, still claimable until `prior_until`. The
    #: same rotation `ScannerLink` uses and for the identical reason: between
    #: the code appearing on one screen and a person typing it into another
    #: there are seconds of a human reading, and a rotation landing inside
    #: that window would refuse the one enrolment with "that code is not one
    #: this pharmacy is showing".
    prior_code = Column(String(16), nullable=True, index=True)
    prior_until = Column(DateTime, nullable=True)
    #: pending | live | closed
    status = Column(String(10), default="pending", nullable=False, index=True)
    #: WHICH SHOP, AND NOT NULL ON PURPOSE.
    #:
    #: A terminal is a physical thing in one building. A nullable branch would
    #: mean a machine that vouches for codes in every shop in the group, which
    #: is precisely the claim this table exists to narrow.
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=False,
                       index=True)
    #: The till this machine IS, so a shift opened on it stops asking somebody
    #: to type "Till 2" and spell it four ways. Blank where the machine is not
    #: a till - a dispensary bench or an office - and blank is honest there.
    till_no = Column(String(20), default="")
    #: Who vouched for the machine. Somebody who could already sign in, which
    #: is what makes enrolment a claim the shop made rather than one a machine
    #: made about itself.
    enrolled_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    #: How long the unclaimed code is worth offering. Minutes: it is on a
    #: screen in a dispensary, not in an email.
    expires_at = Column(DateTime, nullable=True)
    claimed_at = Column(DateTime, nullable=True)
    last_seen_at = Column(DateTime, nullable=True)
    closed_at = Column(DateTime, nullable=True)
    #: WRONG CODES ON THIS MACHINE, ACROSS EVERY NAME.
    #:
    #: `pins.check` already locks one account out after five failures, which is
    #: the right control for a guess at one person. It cannot see the other
    #: shape: four tries on Jane, four on Mary, four on Tendai is twelve
    #: guesses with nobody locked and nothing recorded as unusual. So the
    #: machine counts too, at a wider threshold, and pauses ITSELF rather than
    #: blaming whoever is standing there.
    #:
    #: Deliberately not per IP address. The reasoning is already written at
    #: `auth_router`'s demo endpoint: a Zimbabwean pharmacy is one address with
    #: several machines behind it, and locking the second till out of trading
    #: is a worse failure than the rows a determined guesser leaves behind.
    code_failures = Column(Integer, default=0)
    code_locked_until = Column(DateTime, nullable=True)

    enrolled_by = relationship("User")
    branch = relationship("Branch")


# ---------------------------------------------------------------------------
# THE PATIENT APP: one person, many pharmacies
#
# Everything above this line belongs to a pharmacy. These two do not, and that
# is the entire design.
#
# A pharmacy's record of a person is a `Patient` row, scoped like everything
# else: the same human is Patient 412 at one shop and Patient 88 at another,
# and those two rows must never see each other. That is not a limitation to be
# worked around, it is the thing the tenancy filter exists to guarantee.
#
# The app needs a person to sign in once and see all of it. So the person is
# modelled ABOVE the pharmacies rather than across them: an account that
# belongs to nobody, and a link per pharmacy that says "this account has
# proved it is that Patient row".
#
# The consequence worth stating, because it is what keeps this safe: reading a
# patient's record STILL goes through the per pharmacy path, one pharmacy at a
# time, with `set_current_pharmacy` set to that link's pharmacy. Nothing
# widens the filter. The aggregate the app shows is a LOOP over links, not a
# query across tenants, so the dangerous query is never written and therefore
# cannot be got wrong later.
# ---------------------------------------------------------------------------


class PatientAccount(Base):
    """A person who has the app. Estate wide, and DELIBERATELY NOT a tenant.

    No `TenantMixin` here. It is the one table in this file that must be
    readable before anybody knows which pharmacy is being talked about,
    because at the moment somebody types their phone number nobody does.

    The identity is the phone number, for the reason it is everywhere else in
    this country: it is the thing a patient already has, already gives the
    pharmacy, and can be proved with a message rather than a password nobody
    will remember between repeats.
    """

    __tablename__ = "patient_accounts"

    id = Column(Integer, primary_key=True, index=True)
    #: The identity, stored one way: digits with a country code and nothing
    #: else, so that 0772..., +263772... and 263 772 ... are one person. See
    #: services/phone_number.py, which is the only thing allowed to make one.
    phone = Column(String(24), unique=True, nullable=False, index=True)
    #: What they call themselves in the app. Not their name on any pharmacy's
    #: record, which stays the pharmacy's to hold and to correct.
    display_name = Column(String(120), default="")
    #: Set the first time a code is proved. Until then the row exists and can
    #: do nothing: an unverified account is a phone number somebody typed.
    verified_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    last_seen_at = Column(DateTime, nullable=True)
    #: Set rather than deleted, so a revoked account cannot be re-made by
    #: typing the same number, and so the links it proved stay auditable.
    disabled_at = Column(DateTime, nullable=True)

    #: The one time code, hashed exactly as every other secret here is: mixed
    #: with the application secret before stretching, so a stolen database is
    #: not enough to attack six digits.
    otp_hash = Column(String(255), default="")
    otp_expires_at = Column(DateTime, nullable=True)
    otp_failed = Column(Integer, default=0)
    otp_locked_until = Column(DateTime, nullable=True)

    links = relationship("PatientLink", back_populates="account",
                         cascade="all, delete-orphan")

    @property
    def usable(self) -> bool:
        return bool(self.verified_at) and not self.disabled_at


class PatientLink(Base):
    """This account has proved it is that patient, at that pharmacy.

    ALSO NOT A TenantMixin, and the column named `pharmacy_id` below is a
    plain column rather than the mixin's, on purpose. The app reads this table
    with no pharmacy set, which is exactly the state in which the tenancy
    filter narrows a scoped table to nothing. A link the patient cannot read
    is a patient who cannot sign in.

    It carries the pharmacy anyway, because the pharmacy is what the reader
    then sets before touching anything scoped. The link is the key; it is not
    itself the lock.

    HOW A LINK IS PROVED, AND WHY IT MATTERS MORE THAN ANYTHING ELSE HERE

    This row is the only thing standing between somebody who knows a name and
    somebody else's medical record. Typing "I am Nomsa Khumalo" must never be
    enough, and `proved_by` records which of the three real answers was used,
    so a link made the weak way can be found again later.
    """

    __tablename__ = "patient_links"
    __table_args__ = (
        # One link per account per patient record. A person may be on the
        # books of five pharmacies and will have five rows; they may not have
        # the same row twice, which is how a duplicate would show the same
        # script twice in the app's aggregate.
        UniqueConstraint("account_id", "patient_id", name="uq_patient_link"),
    )

    id = Column(Integer, primary_key=True, index=True)
    account_id = Column(Integer, ForeignKey("patient_accounts.id"),
                        nullable=False, index=True)
    #: Which pharmacy's books. Set before reading anything scoped.
    pharmacy_id = Column(Integer, ForeignKey("pharmacies.id"),
                         nullable=False, index=True)
    #: The pharmacy's own row for this person.
    patient_id = Column(Integer, ForeignKey("patients.id"),
                        nullable=False, index=True)
    #: How this link was proved, which is the only thing standing between
    #: somebody who knows a name and somebody else's record:
    #:
    #: "code"  the counter issued this person four digits and they typed
    #:         them, which is the app's own front door and the strongest of
    #:         these: the pharmacy identified the person face to face.
    #: "phone" the number this account had already proved is on the
    #:         pharmacy's patient record, and the patient added that pharmacy
    #:         themselves. The pharmacy wrote the number down; the handset
    #:         answered for it.
    #: "staff" a member of staff linked it with the person in front of them.
    #: "otp"   historical. A code texted to the handset, from before the app
    #:         used the four digits the pharmacy already issues. Nothing
    #:         writes this any more; rows carrying it are real links and are
    #:         left alone. See services/app_door.py.
    proved_by = Column(String(12), nullable=False, default="code")
    linked_at = Column(DateTime, default=datetime.utcnow, index=True)
    #: Set when the patient unlinks, or the pharmacy does. Kept, not deleted:
    #: "who could see this record in March" is a question with an answer.
    revoked_at = Column(DateTime, nullable=True, index=True)

    account = relationship("PatientAccount", back_populates="links")

    @property
    def live(self) -> bool:
        return self.revoked_at is None


class DriverPing(Base, TenantMixin):
    """Where a driver's phone was, once. The round, as it actually happened.

    WHY STORE THE TRACK AND NOT JUST THE LAST POSITION

    A last-known position answers "where is he now", which is the question
    somebody asks when a patient rings. It cannot answer the two that follow:
    how far did that round actually go, and did the parcel that is marked
    delivered get delivered anywhere near the address on it. Those need the
    line, not the point, and a line cannot be reconstructed afterwards from a
    column that was overwritten every thirty seconds.

    WHY THE DEVICE CLOCK AND THE SERVER CLOCK ARE BOTH KEPT

    The phone is offline for half of every round in this country. Pings are
    held on the handset and sent in a batch when there is signal, so the
    moment they ARRIVE says nothing about the moment they happened, and
    ordering a path by arrival draws a line that doubles back on itself.
    `at` is what the path is drawn and measured by; `received_at` is how late
    it was, which is the only way to tell a driver who has stopped from a
    driver who is in a dip with no bars.

    SCOPED, like everything operational. A ping belongs to the pharmacy whose
    round it is.
    """

    __tablename__ = "driver_pings"

    id = Column(Integer, primary_key=True, index=True)
    driver_profile_id = Column(Integer, ForeignKey("drivers.id"),
                               nullable=False, index=True)
    #: The drop being driven to, where the phone knew of one. Nullable,
    #: because a driver between two drops is still on the round and the
    #: distance they cover getting there is still the pharmacy's fuel.
    waybill_id = Column(Integer, ForeignKey("waybills.id"), nullable=True,
                        index=True)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    #: The handset's own estimate of how wrong it might be, in metres. Kept
    #: because it is what tells a fifteen metre hop from a real one: see
    #: services/driver_track.py, which refuses to count movement it cannot
    #: distinguish from the phone sitting still on a seat.
    accuracy_m = Column(Float, nullable=True)
    #: The device clock, when the fix was taken. What the path is ordered by.
    at = Column(DateTime, nullable=False, index=True)
    #: The server clock, when it finally arrived.
    received_at = Column(DateTime, default=datetime.utcnow, index=True)


class PushToken(Base):
    """A handset that has agreed to be told things.

    NOT a tenant table, and not tied to `PatientAccount` either. `kind` and
    `subject_id` are the same shape `portal_tokens` uses, because the same
    question is being asked: which of several unrelated sorts of person is
    this, and which one of them. A patient's handset and a driver's handset
    are both rows here and neither belongs to a pharmacy.

    THE TOKEN IS THE IDENTITY OF A HANDSET, NOT OF A PERSON

    Expo re-issues it on reinstall, on some updates, and when a backup is
    restored onto a different phone. So it is unique on its own and a person
    may have several: the tablet in the kitchen and the phone in the pocket
    are two rows and both should ring. What must never happen is the row
    outliving the handset, which is what `failed_at` is for; see
    services/push.py, where a DeviceNotRegistered reply deletes the row rather
    than retrying it forever.
    """

    __tablename__ = "push_tokens"
    __table_args__ = (
        UniqueConstraint("token", name="uq_push_token"),
    )

    id = Column(Integer, primary_key=True, index=True)
    #: "account" for a patient's app, "driver" for the staff app's round.
    kind = Column(String(12), nullable=False, index=True)
    subject_id = Column(Integer, nullable=False, index=True)
    #: ExponentPushToken[...]. Opaque, and never shown to anybody.
    token = Column(String(255), nullable=False)
    platform = Column(String(12), default="")
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    last_used_at = Column(DateTime, nullable=True)
    #: When the push service last said this handset is gone. Kept for a sweep
    #: rather than deleted inline, so a single bad reply during an outage does
    #: not silently unsubscribe somebody.
    failed_at = Column(DateTime, nullable=True, index=True)


class RepeatRequest(Base, TenantMixin):
    """A patient has asked for a repeat. Not a dispensing, and not a script.

    WHAT THIS IS AND IS NOT

    It is a message with a state: somebody opened the app, saw that a repeat
    was due, and said they would like it. It is NOT a clinical act. Nothing
    comes off a shelf, no repeat is counted, no stock moves. A pharmacist
    reads it, decides, and dispenses in the ordinary way, and this row records
    that the asking happened and what came of it.

    Modelling it as anything stronger would be wrong in both directions. A new
    Prescription would invent a script no prescriber wrote. Incrementing
    `repeats_used` would spend a repeat on an intention.

    SCOPED, and the pharmacy is the one the patient is linked to. A request is
    made TO a pharmacy; it is their queue it joins and their stock it will
    come out of.
    """

    __tablename__ = "repeat_requests"

    id = Column(Integer, primary_key=True, index=True)
    #: The line being asked for, which is what carries the repeats.
    prescription_item_id = Column(Integer, ForeignKey("prescription_items.id"),
                                  nullable=False, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False,
                        index=True)
    #: Which app account asked. Not a tenant row, so a plain column: it is who
    #: to tell when the answer comes.
    account_id = Column(Integer, ForeignKey("patient_accounts.id"),
                        nullable=True, index=True)

    #: "collect" or "deliver". Asked at the moment of asking, because a
    #: patient who wants it brought is a different job to plan for and the
    #: pharmacy would otherwise find out at the counter.
    want = Column(String(10), nullable=False, default="collect")
    #: Where to bring it, when they want it brought. Copied from the patient's
    #: record at the time and editable in the app, because the address a
    #: parcel goes to today is not always the one on file.
    deliver_to = Column(Text, default="")
    #: Anything they want to say, kept short on purpose: this is a request,
    #: not a consultation, and a long note here would be clinical advice
    #: sought in the one place nobody is watching.
    note = Column(String(200), default="")

    #: asked -> ready | declined | cancelled, and ready -> collected.
    #:
    #: `cancelled` is the patient's own; `declined` is the pharmacy's and
    #: carries a reason, because "no" with no reason is a phone call.
    status = Column(String(12), nullable=False, default="asked", index=True)
    asked_at = Column(DateTime, default=datetime.utcnow, index=True)
    answered_at = Column(DateTime, nullable=True)
    answered_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    reason = Column(String(200), default="")

    item = relationship("PrescriptionItem")
    patient = relationship("Patient")

    @property
    def open(self) -> bool:
        return self.status in ("asked", "ready")


class PatientMessage(Base, TenantMixin):
    """Something a patient said to their pharmacy, and what came back.

    TWO KINDS, ONE TABLE, because they are the same shape: a person wrote
    something, a pharmacist read it and replied, and somebody is waiting in
    between. Two tables would mean two rails, two screens and two ways of
    saying "waiting for an answer".

      "question"  they asked a pharmacist something.
      "detail"    they think something on their record is wrong.

    WHY A QUESTION IS NOT A CONSULTATION

    This is a message to a shop during its hours. It is not an emergency
    service, nothing here is monitored out of hours, and the app says so where
    the message is written rather than in terms nobody reads. A pharmacy that
    answers is giving advice as a pharmacy always has; what this must never do
    is imply somebody is standing by.

    WHY A DETAIL IS PROPOSED AND NOT APPLIED

    `Patient.address` and `Patient.phone` are on a clinical record. A handset
    that has been left on a table is not the place a clinical record gets
    edited, and the phone number is worse than the rest: it is the identity
    the whole account was proved against, so an app able to change it is an
    app able to re-point somebody's account at another handset.

    So the patient proposes, a human at the pharmacy applies, and this row is
    the audit of who changed what and when. A one-off delivery address needs
    none of this and does not come through here: see RepeatRequest.deliver_to.
    """

    __tablename__ = "patient_messages"

    id = Column(Integer, primary_key=True, index=True)
    kind = Column(String(10), nullable=False, default="question", index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False,
                        index=True)
    account_id = Column(Integer, ForeignKey("patient_accounts.id"),
                        nullable=True, index=True)

    #: What they wrote. Capped: this is a message, and a field that invites an
    #: essay invites a medical history nobody is watching for.
    body = Column(String(600), default="")

    #: For a "detail": which one, and what they say it should be.
    field = Column(String(20), default="")
    proposed = Column(String(200), default="")

    #: asked -> answered | applied | declined, or withdrawn by the patient.
    status = Column(String(12), nullable=False, default="asked", index=True)
    #: The pharmacy's own words. Shown in the app, never in a notification:
    #: see services/push.py on what may appear on a locked screen.
    reply = Column(String(600), default="")

    asked_at = Column(DateTime, default=datetime.utcnow, index=True)
    answered_at = Column(DateTime, nullable=True)
    answered_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    patient = relationship("Patient")


class PriceGroup(Base, TenantMixin):
    """A set of customers who are charged differently from the shelf price.

    Pensioners, staff, a corporate account, a church that buys for a clinic.
    Every pharmacy here has two or three and every one of them was being
    honoured by a cashier remembering, then typing an override, then an
    authorisation code being approved by somebody who had to be found — for a
    discount that was agreed months ago and applies every single time.

    The group is the thing the pharmacy negotiates with, so it is a row rather
    than a flag on a patient: the terms change once and apply to everybody in
    it, which is how the agreement actually works.
    """
    __tablename__ = "price_groups"
    id = Column(Integer, primary_key=True)
    name = Column(String(80), nullable=False, index=True)
    #: Why this group exists, in the pharmacist's words. Shown where the group
    #: is chosen, because "Group B" six months on means nothing to anybody.
    note = Column(Text, default="")
    active = Column(Boolean, default=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class PriceGroupMember(Base, TenantMixin):
    """One customer's membership of one price group.

    A table rather than a column on `Patient` for two reasons. A patient can
    be in more than one — staff who is also on a scheme — and the rules then
    have to decide which wins, which is a decision worth making explicitly
    rather than losing to whichever column was written last. And it leaves the
    patients table alone, which on a live estate is the difference between a
    new table and an ALTER on a hundred thousand rows.
    """
    __tablename__ = "price_group_members"
    id = Column(Integer, primary_key=True)
    group_id = Column(Integer, ForeignKey("price_groups.id"), nullable=False,
                      index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False,
                        index=True)
    #: Who put them in it and when, because a discount somebody cannot account
    #: for is a discount that gets withdrawn from everybody.
    added_by = Column(String(50), default="")
    created_at = Column(DateTime, default=datetime.utcnow)


class PriceRule(Base, TenantMixin):
    """A price the shelf does not say, decided by a rule rather than a person.

    THE THREE THINGS THIS IS, AND WHY THEY ARE ONE TABLE

    A customer-group price, a promotion and a bundle are the same sentence with
    different blanks filled in: *for these customers*, *on these products*,
    *during this period*, *charge this instead*. Modelled as three tables they
    drift apart — three screens, three precedence orders, three places for a
    rule to be honoured at the till and forgotten on the receipt.

    WHAT HAPPENS WHEN TWO APPLY

    They will. A pensioner buys a promoted item in a bundle. So every rule
    carries a `priority` and the highest wins, outright, rather than stacking —
    because stacking a 20% staff discount on a 30% promotion gives 44% off and
    nobody intended that. One rule applies, it is named on the receipt, and the
    others are recorded as considered.

    NEVER BELOW COST

    A rule that prices under what the stock cost is refused when it is written,
    not when it is rung up. A till that silently sells at a loss is worse than
    one that refuses a price, because the loss is only discovered at stocktake.
    """
    __tablename__ = "price_rules"
    id = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=False)
    #: group | promotion | bundle. Only for reading and reporting: the
    #: arithmetic is decided by `how`, not by this.
    kind = Column(String(20), default="promotion", index=True)

    # ---- who it is for. All null means everybody. -----------------------
    price_group_id = Column(Integer, ForeignKey("price_groups.id"),
                            nullable=True, index=True)
    medical_aid_id = Column(Integer, ForeignKey("medical_aids.id"),
                            nullable=True, index=True)

    # ---- what it is on. All null means everything. ----------------------
    product_id = Column(Integer, ForeignKey("products.id"), nullable=True,
                        index=True)
    category_id = Column(Integer, ForeignKey("stock_categories.id"),
                         nullable=True, index=True)

    # ---- what it does --------------------------------------------------
    #: percent_off | fixed_price | buy_n_pay_for_m
    how = Column(String(20), default="percent_off")
    percent = Column(Float, default=0.0)
    amount = Column(Float, default=0.0)
    #: For a bundle: buy `buy_n`, pay for `pay_for_m`.
    buy_n = Column(Integer, default=0)
    pay_for_m = Column(Integer, default=0)
    #: The smallest quantity that qualifies at all.
    min_quantity = Column(Integer, default=1)

    # ---- when ----------------------------------------------------------
    starts_on = Column(Date, nullable=True)
    ends_on = Column(Date, nullable=True)
    active = Column(Boolean, default=True, index=True)

    #: Highest wins, outright. Rules never stack.
    priority = Column(Integer, default=100, index=True)

    created_at = Column(DateTime, default=datetime.utcnow)
    created_by = Column(String(50), default="")


class ClaimEvent(Base, TenantMixin):
    """One thing that happened to a claim, and when, and who says so.

    WHY A TRAIL AND NOT MORE COLUMNS

    `Claim` already carries `created_at`, `submitted_at`, `queried_at`,
    `deferred_at` and `settled_at`, and for the ordinary life of a claim those
    are enough. They hold the LAST of each, which is where they fail.

    A funder disputing a submission deadline is the case that breaks them:
    "we submitted on the 24th, you rejected it on the 26th, we corrected the
    member number and resubmitted on the 27th" is three events and one
    `submitted_at`, which by then says the 27th — the date that loses the
    argument. The pharmacy was inside the deadline and cannot show it.

    So the columns stay, because every screen reads them and they are the fast
    path, and this is the record underneath that can answer a question nobody
    anticipated. One row per thing that happened, appended, never updated.

    WHAT COUNTS AS AN EVENT

    Something that happened TO the claim, outside the pharmacy's own head: it
    was sent, something answered, money arrived, somebody asked about it. Not
    every field edit — that is what the audit trail is for, and duplicating it
    here would bury the four events that matter in four hundred that do not.
    """
    __tablename__ = "claim_events"
    id = Column(Integer, primary_key=True)
    claim_id = Column(Integer, ForeignKey("claims.id"), nullable=False,
                      index=True)

    #: created | submitted | acknowledged | adjudicated | queried | paid
    #: | short_paid | rejected | reversed | reconciled
    #:
    #: Deliberately more granular than `Claim.status`, which is the claim's
    #: current standing and has to stay small enough to filter on. These are
    #: the things that happen; the status is where they leave it.
    what = Column(String(20), nullable=False, index=True)

    #: When it happened, which is NOT when it was recorded. A remittance
    #: imported in March for a payment made in January is a January event, and
    #: recording it as March is how a pharmacy proves the wrong thing about
    #: its own ageing.
    at = Column(DateTime, nullable=False, index=True)
    recorded_at = Column(DateTime, default=datetime.utcnow)

    #: Who says so: us | switch | advice | person.
    #:
    #: The weight of an event depends on it. "The funder received this" is
    #: worth something when the switch said so and nothing when a dispenser
    #: typed it, and a dispute turns on exactly that distinction.
    source = Column(String(10), default="us")

    #: Their reference for it, where there is one — the switch's transaction
    #: id, the advice's number. This is what a funder asks for.
    reference = Column(String(60), default="")

    #: The money the event moved, where it moved any.
    amount = Column(Float, default=0.0)
    currency_code = Column(String(5), default="")

    #: What happened, in a sentence somebody can read in a dispute.
    said = Column(Text, default="")
    by_user = Column(String(50), default="")
    #: WHICH SHOP THE CLAIM WAS WORKED FROM. The claim belongs to a
    #: dispensing that happened at a counter, and a funder arguing a
    #: claim six weeks later asks which counter.
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=True, index=True)


class ProductDirection(Base, TenantMixin):
    """The directions this pharmacy uses for a product, set deliberately.

    WHY THIS EXISTS BESIDE THE HISTORY

    Most of the time the best answer is what the pharmacy has actually typed
    before: 134 of 184 amitriptyline lines say "one daily", and that is this
    pharmacy's own wording for its own patients. Reading it off the history
    costs nothing and improves on its own.

    The history is not always right. Measured on this pharmacy's data, two
    products — metformin and gliclazide, both tablets — have "inject as
    instructed, keep refrigerated" as their commonest direction. Copying that
    onto a label is a dispensing error with a pharmacist's name on it.

    So a pharmacist can pin the wording for a product, and what is pinned wins
    over what is merely frequent. That is the difference between a system that
    learns and a system that repeats.
    """
    __tablename__ = "product_directions"
    id = Column(Integer, primary_key=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False,
                        index=True)
    #: What goes on the label, in words a patient can follow.
    directions = Column(Text, nullable=False)
    #: Why it is here: `house` is pinned by this pharmacy, `reference` is a
    #: standard direction shipped with the software and not yet reviewed.
    source = Column(String(12), default="house")
    #: Said on screen beside the suggestion, where there is something a
    #: dispenser should know before accepting it — a maximum daily dose, a
    #: duration limit, the fact that a child's dose is by weight.
    caution = Column(String(200), default="")
    set_by = Column(String(50), default="")
    created_at = Column(DateTime, default=datetime.utcnow)


class DosageAbbreviationOverride(Base, TenantMixin):
    """One person's own version of a code, or one branch's, or the shop's.

    WHOSE BOOK IT IS

    A dispensary's shorthand is inherited from wherever somebody trained. Two
    dispensers at the same counter will disagree about what `bd` should print
    and both of them will be right about their own habit, so a book with one
    global edit button is a book where the last person to touch it wins and
    everybody else is quietly slowed down.

    So an override carries who it is for, and the narrowest one wins:

        this user, at this branch   — their own habit at the counter they work
        this user                   — their own habit anywhere
        this branch                 — a house style one shop agreed
        this pharmacy               — what an administrator decided for all of it
        nothing                     — the book this software ships

    A dispenser changing a code changes it for themselves. An administrator can
    push the same change up a level, deliberately, and that is a different act
    with a different button.

    REVERTING IS DELETING

    There is no "default" row and no flag. The shipped book is what is left
    when the overrides are gone, which is why reverting cannot half-work and
    why a code nobody has touched costs nothing to store.
    """
    __tablename__ = "dosage_abbreviation_overrides"
    id = Column(Integer, primary_key=True)
    code = Column(String(20), nullable=False, index=True)

    #: Who it applies to. All null is the whole pharmacy, which only an
    #: administrator may write.
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=True,
                       index=True)

    #: What it should print. Empty means the code is hidden for whoever this
    #: applies to — a dispenser who never wants `azo` offered should not have
    #: to look at it.
    expansion = Column(String(200), default="")
    meaning = Column(String(120), default="")
    category = Column(String(30), default="")
    caution = Column(String(200), default="")
    hidden = Column(Boolean, default=False)

    set_by = Column(String(50), default="")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow,
                        onupdate=datetime.utcnow)


class FreetypeLabel(Base, TenantMixin):
    """A label typed out and printed, with nothing dispensed behind it.

    WHY A LABEL WITHOUT A DISPENSING

    Plenty of what a pharmacy sticks a label on was never dispensed. A bottle
    already on the shelf, something handed over the counter and paid for at the
    till, a pack that needs directions on it and no claim behind it. Making
    somebody raise a script to get a sticker means either a false dispensing in
    the record or a label written by hand, and both are worse than this.

    These are not usually claimable, which is the other half of why they are
    separate: a claim is built from a dispensing, and there is no dispensing
    here to build one from.

    SIXTEEN LINES AND NO OPINIONS

    The lines are free text because the point is that the software does not
    know what is going on the label. It is a typewriter with a memory: what it
    adds is that the same label can be printed again next week without being
    retyped, and that the pharmacy's own details go on without anybody copying
    them out.

    The line count matches the roll rather than this file: sixteen is what fits
    on the sticker these are printed on.
    """
    __tablename__ = "freetype_labels"
    id = Column(Integer, primary_key=True)
    #: What it is called in the list. Not printed; this is how it is found.
    description = Column(String(120), nullable=False, index=True)
    #: The sixteen lines, in order, as they will print. Held as text rather
    #: than sixteen columns: nothing queries an individual line, and a column
    #: per line is a migration every time the roll changes.
    lines = Column(Text, default="")
    #: How many came off the roll last time, as the default for next time.
    last_copies = Column(Integer, default=1)
    times_printed = Column(Integer, default=0)
    last_printed_at = Column(DateTime, nullable=True)
    created_by = Column(String(50), default="")
    active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow,
                        onupdate=datetime.utcnow)


class Notification(Base, TenantMixin):
    """Something worth telling somebody, addressed to whoever it concerns.

    THE FIRST THING IN THIS PRODUCT THAT CAN TELL A BRANCH ANYTHING

    Until this, a shop found out that stock was on its way to it by looking -
    opening the transfers screen and reading a list. That works exactly as
    well as remembering to look, which is why deliveries sat uncounted for
    days and the first anybody knew about a disagreement was a stocktake.

    WHO IT IS ADDRESSED TO, AND WHY THREE WAYS

    Exactly one of these is set:

    * `to_branch_id` - everybody who works at this shop. "Stock is on its way
      to you" is about the shop, not about a person; the right reader is
      whoever is standing there when the van arrives.
    * `to_capability` - whoever holds a named authority. "A difference needs
      settling" goes to people who may settle one, which is a question the
      permission table already answers and this must not duplicate.
    * `to_user_id` - one named person.

    ONE ROW PER EVENT, NOT ONE PER READER

    The obvious design is to fan out: twenty staff at a branch, twenty rows.
    It is simpler to query and it is wrong - the same event becomes twenty
    facts that can drift apart, and a notification sent to a shop before a
    new starter joins is one they can never see. So the row is the event, and
    `NotificationSeen` carries who has read it.

    `dedupe_key` IS WHAT KEEPS THE BELL WORTH LOOKING AT

    A bell that is noisy on day one is a bell people switch off, and a bell
    that has been switched off does not get switched back on. Events are one
    row each and that is fine - a transfer arrives a few times a day. Running
    totals are not: "14 products are below reorder level", recomputed nightly,
    would be fourteen rows tonight and fourteen more tomorrow until the list
    is unreadable.

    So a producer of a standing fact sets a key - pharmacy, branch, kind and
    period - and writing the same key UPDATES the row rather than inserting
    beside it. One notification that says fourteen today and nine tomorrow.
    """
    __tablename__ = "notifications"

    id = Column(Integer, primary_key=True)
    #: transfer.incoming | transfer.disagreed | transfer.settled |
    #: transfer.awaiting_approval | stock.low | stock.expiring
    kind = Column(String(40), nullable=False, index=True)

    to_branch_id = Column(Integer, ForeignKey("branches.id"), nullable=True,
                          index=True)
    to_user_id = Column(Integer, ForeignKey("users.id"), nullable=True,
                        index=True)
    #: A capability key from `services/permissions`. Resolved when the list is
    #: read rather than when the row is written, so somebody granted the
    #: authority this afternoon sees what was raised this morning.
    to_capability = Column(String(60), nullable=True, index=True)

    title = Column(String(140), nullable=False, default="")
    body = Column(Text, default="")
    #: What it is about, so the row can be a link rather than a dead end.
    entity_type = Column(String(30), default="")
    entity_id = Column(Integer, nullable=True)
    #: ordinary | needs_attention. Not a number: three levels invite a fourth,
    #: and nobody can say what level three means.
    urgency = Column(String(16), default="ordinary")

    #: See the note above. Null for an event, which is most of them.
    dedupe_key = Column(String(120), nullable=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    #: Bumped when a deduped row is rewritten, so "14 became 9" surfaces again
    #: rather than staying buried under everything newer.
    updated_at = Column(DateTime, default=datetime.utcnow)

    #: WHEN THE WORK IT WAS ABOUT WAS DONE, which is not the same fact as
    #: anybody having read it.
    #:
    #: `NotificationSeen` says "I looked at this". That is per person and it
    #: is the right model for a thing somebody has to read. It is the wrong
    #: model for a thing somebody has to DO: the branch counts the transfer
    #: in, the job is finished, and the bell went on offering it to the other
    #: nineteen members of staff and to the person who did it, because none of
    #: them had opened the list. Reported in those words - "if they resolve
    #: eg. an IBT, then that notification can be marked as read and done and
    #: not show in the top nav indicator AND TOP NAV list".
    #:
    #: So this is a fact about the WORLD rather than about a reader, and it
    #: clears the notification for everybody at once. Set through
    #: `notifications.done`, which takes the entity rather than the id: the
    #: act knows which transfer it finished and should not have to know which
    #: notifications were written about it.
    settled_at = Column(DateTime, nullable=True, index=True)
    #: Who finished it, where a person did. Null for a standing fact that
    #: simply stopped being true.
    settled_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    #: What happened, in the words the list would have shown. Kept rather than
    #: deleting the row: "Lobengula counted it in" is the answer to "what
    #: became of that transfer", and a notification that vanishes takes the
    #: answer with it.
    settled_said = Column(String(200), default="")

    branch = relationship("Branch", foreign_keys=[to_branch_id])


class NotificationSeen(Base, TenantMixin):
    """One person has read one notification.

    Separate from the notification for the reason in its docstring: the row is
    the event and this is each reader's own relationship to it. A pharmacy
    with twenty staff gets one notification and up to twenty of these, written
    only by people who actually looked.
    """
    __tablename__ = "notification_seen"
    __table_args__ = (
        UniqueConstraint("notification_id", "user_id", name="uq_seen_once"),
    )

    id = Column(Integer, primary_key=True)
    notification_id = Column(Integer, ForeignKey("notifications.id"),
                             nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False,
                     index=True)
    seen_at = Column(DateTime, default=datetime.utcnow)


# ---------------------------------------------------------------------------
# Targets, and the months that happened before this software
# ---------------------------------------------------------------------------

class BranchTarget(Base, TenantMixin):
    """What one branch promised for one month, and who promised it.

    WHY THIS IS NOT A CONFIG KEY

    Targets already existed, as seven rows in `config`:
    `dispensary.target.turnover_month` and the rest. One figure per pharmacy,
    rewritten in place whenever anybody changed it. That shape answers "what
    is the target" and cannot answer either of the two questions a group
    actually asks:

        which branch is this target for
        what was the target in September, now that September is over

    Both matter the moment there is more than one shop. A group target of
    forty thousand is not a target for the shop that takes six per cent of
    it, and grading that shop against the group's figure marks it failing
    every month it exists. And a target rewritten in place takes last
    month's promise with it, so a month closed at ninety-four per cent of
    target becomes a month closed at whatever the figure happens to be now.

    So: one row per branch, per month, per measure. Nothing is overwritten
    when next month's figures are set, and the row carries who set it.

    WHAT `basis` IS FOR

    A figure head office typed and a figure the system worked out are not the
    same promise, and a branch manager reading "your target is 4,812.50"
    deserves to know which it is. `shared` means it came out of a group total
    split across the shops; `typed` means a person chose that number for that
    shop; `carried` means last month's figure was kept.
    """
    __tablename__ = "branch_targets"
    __table_args__ = (
        UniqueConstraint("pharmacy_id", "branch_id", "period_code", "key",
                         name="uq_branch_target"),
    )

    id = Column(Integer, primary_key=True)
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=False,
                       index=True)
    #: YYYY-MM. The month the promise is about, not the month it was made in.
    period_code = Column(String(7), nullable=False, index=True)
    #: One of dispensary_performance.TARGET_KEYS.
    key = Column(String(30), nullable=False, index=True)
    value = Column(Float, nullable=False, default=0.0)
    #: typed | shared | carried. See the note above.
    basis = Column(String(10), default="typed")
    #: What the group figure was, when this was a share of one. Kept so the
    #: split can be read back and checked: eight branch targets that do not
    #: add up to the group's is the fault this column exists to expose.
    group_value = Column(Float, nullable=True)
    note = Column(String(200), default="")
    set_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    set_at = Column(DateTime, default=datetime.utcnow)

    branch = relationship("Branch")
    set_by = relationship("User")


class HistoricMonth(Base, TenantMixin):
    """A month this pharmacy traded through, before it traded through here.

    WHY A TABLE AND NOT AN IMPORT INTO `sales`

    Care Xpress went live on 12 November 2026 and has been in business for
    years. Every tracker in this product measures sales, dispensings and
    receipts, so every tracker starts in November - which makes a September
    comparison impossible and makes this month look like the best month the
    business has ever had.

    The tempting fix is to import the old system's sales as sales. It is the
    wrong fix and it is not reversible: invented sale rows carry invented
    line items, invented batches and invented stock movements, they reconcile
    to nothing, they appear in the VAT return, in the fiscal day, in every
    audit trail and in the debtors' ledger, and no later reader can tell them
    from the real ones.

    So a historic month is its own kind of thing, with its own table, and it
    is what it actually is: a HEADLINE, typed or loaded from a file, for a
    month nobody here measured. It can be charted beside a measured month and
    it can never be mistaken for one, because a measured month comes out of
    `sales` and this does not.

    `branch_id` is null for a figure that belongs to the whole pharmacy,
    which is what most old systems can export.
    """
    __tablename__ = "historic_months"

    id = Column(Integer, primary_key=True)
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=True,
                       index=True)
    #: YYYY-MM.
    period_code = Column(String(7), nullable=False, index=True)

    #: The figures a monthly summary from any pharmacy system carries. Every
    #: one of them is nullable, and null means THE FILE DID NOT SAY - which
    #: is a different fact from nought and is reported as one.
    turnover = Column(Float, nullable=True)
    dispensary = Column(Float, nullable=True)
    pos = Column(Float, nullable=True)
    cost = Column(Float, nullable=True)
    gross_profit = Column(Float, nullable=True)
    scripts = Column(Integer, nullable=True)
    purchases = Column(Float, nullable=True)

    #: Where it came from, in the words of whoever loaded it: the file's own
    #: name, or "typed in". A figure with no provenance is a rumour.
    source = Column(String(160), default="")
    notes = Column(Text, default="")
    loaded_at = Column(DateTime, default=datetime.utcnow)
    loaded_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    branch = relationship("Branch")
    loaded_by = relationship("User")


class Expense(Base, TenantMixin):
    """Money the pharmacy spent that was not stock.

    WHY THIS EXISTS WHEN THERE IS A LEDGER

    There is a full double-entry ledger here, with a chart of accounts that
    already carries Salaries and wages, Rent, Electricity and water,
    Telephone and internet, Licences and subscriptions, Repairs and
    maintenance, Depreciation and Bank charges. Expenses are not missing from
    this product; a WAY TO RECORD ONE is.

    The only door into those accounts is `POST /api/ledger/entries`, which
    takes a balanced journal: two lines, debits equal to credits, the right
    account code on each side. A branch manager paying the landlord does not
    have that, should not need it, and will not use it. So Fungi's "assess
    expenses versus sales" could not be answered - not because the question
    is hard, but because nothing on the expense side was ever written down.

    This is the counter's version of that journal. It records what a person
    knows: what it was for, how much, which branch, who paid it and what the
    receipt says. `posting.py` turns it into the journal entry, against the
    account `category` names, so the ledger stays the single source of truth
    and this stays the single way an ordinary person gets something into it.

    A row that has been posted carries `journal_reference`, and that is what
    stops it being posted twice.
    """
    __tablename__ = "expenses"

    id = Column(Integer, primary_key=True)
    reference = Column(String(30), nullable=False, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=True,
                       index=True)
    spent_on = Column(Date, default=date.today, nullable=False, index=True)
    #: The expense account this belongs to, by its code in the chart of
    #: accounts. Not a free-text category: a category somebody types is a
    #: category nobody can total, and the chart already names them.
    account_code = Column(String(10), nullable=False, index=True)
    description = Column(String(200), default="")
    amount = Column(Float, nullable=False, default=0.0)
    currency_code = Column(String(5), default="USD")
    #: cash | bank | card | mobile_money | credit. How it left, because an
    #: expense paid from the drawer is also a reason the drawer is short.
    paid_how = Column(String(16), default="cash", index=True)
    supplier_id = Column(Integer, ForeignKey("suppliers.id"), nullable=True)
    reference_number = Column(String(60), default="")
    #: recorded | posted | void
    status = Column(String(12), default="recorded", index=True)
    journal_reference = Column(String(30), default="", index=True)
    notes = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    branch = relationship("Branch")
    supplier = relationship("Supplier")
    created_by = relationship("User")


# ===========================================================================
#  THE PEOPLE
#
#  AN EMPLOYEE IS NOT A USER, and this is the first thing to get right. A
#  `User` is a login: it has a password, a role and permissions, and it
#  exists so somebody can operate the till. Half the people a pharmacy pays
#  never touch the till - the cleaner, the driver, the security guard, the
#  student on attachment - and some logins are not people at all.
#
#  Modelled as its own record with an OPTIONAL link to a login, so a person
#  can be paid without being given a password, and a password can be taken
#  away without deleting the person who was paid last month.
# ===========================================================================

class Employee(Base, TenantMixin):
    """One person the pharmacy employs.

    THE REGISTRATION FIELDS ARE NOT ADMINISTRATIVE DETAIL. A pharmacist whose
    practising certificate has lapsed may not dispense, and the pharmacy -
    not the pharmacist - is what the regulator closes. In Zimbabwe that is
    the Pharmacists Council for pharmacists and technicians and the AHPCZ for
    the allied professions, and the certificate runs to the calendar year. So
    the expiry date is a field with a reminder against it rather than a note
    in a drawer.

    THE STATUTORY NUMBERS ARE EACH A DIFFERENT AUTHORITY. The NSSA number is
    social security, the BP number is ZIMRA's taxpayer reference, and neither
    can be derived from the other or from the national ID. A payroll that
    cannot produce them cannot file a return.
    """
    __tablename__ = "employees"
    id = Column(Integer, primary_key=True)
    #: Per tenant, like every other human-facing number in this system.
    employee_number = Column(String(30), nullable=False, index=True)

    # ---- who they are ----------------------------------------------------
    first_name = Column(String(60), nullable=False)
    last_name = Column(String(60), nullable=False)
    other_names = Column(String(60), default="")
    #: As it appears on the ID, which is not always how the person is known.
    #: Payroll and the bank both want the legal name; the shop floor wants
    #: the other one, and a single `full_name` cannot be both.
    known_as = Column(String(60), default="")
    national_id = Column(String(30), default="", index=True)
    date_of_birth = Column(Date, nullable=True)
    gender = Column(String(12), default="")
    marital_status = Column(String(20), default="")

    # ---- how to reach them -----------------------------------------------
    phone = Column(String(30), default="")
    email = Column(String(120), default="")
    address = Column(Text, default="")
    town = Column(String(60), default="")
    #: WHO TO TELEPHONE IF SOMETHING HAPPENS AT WORK. Not sentiment: a
    #: pharmacy handles controlled substances and sharps, and the one time
    #: this is needed is the one time nobody can go and look it up.
    next_of_kin = Column(String(120), default="")
    next_of_kin_phone = Column(String(30), default="")
    next_of_kin_relationship = Column(String(40), default="")

    # ---- the job ---------------------------------------------------------
    job_title = Column(String(80), default="")
    department = Column(String(60), default="")
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=True,
                       index=True)
    reports_to_id = Column(Integer, ForeignKey("employees.id"), nullable=True)
    #: permanent | contract | casual | locum | attachment
    #:
    #: A locum is paid by the shift and a student on attachment may be paid
    #: nothing at all; both are on the premises and both are the pharmacy's
    #: responsibility, so both are employees here even though neither is on
    #: the monthly payroll.
    employment_type = Column(String(20), default="permanent")
    engaged_on = Column(Date, nullable=True)
    probation_ends_on = Column(Date, nullable=True)
    #: Null on a permanent contract, which is the point: a contract with no
    #: end date and a contract whose end date nobody recorded look the same
    #: in a list, so `employment_type` carries the fact and this carries the
    #: date.
    contract_ends_on = Column(Date, nullable=True)
    #: active | on_leave | suspended | resigned | dismissed | retired | died
    status = Column(String(20), default="active", index=True)
    left_on = Column(Date, nullable=True)
    leaving_reason = Column(String(200), default="")

    # ---- practising ------------------------------------------------------
    #: PCZ | AHPCZ | MCAZ | none
    registration_body = Column(String(20), default="")
    registration_number = Column(String(40), default="")
    registration_expires_on = Column(Date, nullable=True)
    qualifications = Column(Text, default="")

    # ---- being paid ------------------------------------------------------
    bank_name = Column(String(80), default="")
    bank_branch = Column(String(80), default="")
    account_name = Column(String(120), default="")
    account_number = Column(String(40), default="")
    #: Social security. A separate authority from the tax number and not
    #: derivable from it.
    nssa_number = Column(String(30), default="")
    #: ZIMRA's taxpayer reference, the "BP number".
    tax_number = Column(String(30), default="")
    pension_number = Column(String(40), default="")
    medical_aid_number = Column(String(40), default="")
    #: Whether PAYE is withheld at all. A student on attachment below the
    #: threshold and a contractor who invoices are both "no", for completely
    #: different reasons, so the reason is recorded beside the flag.
    paye_applies = Column(Boolean, default=True)
    nssa_applies = Column(Boolean, default=True)
    tax_note = Column(String(200), default="")

    # ---- the login, if they have one -------------------------------------
    #: OPTIONAL, AND THAT IS THE DESIGN. Half the people a pharmacy pays
    #: never touch a till. A person can be paid without being given a
    #: password, and a password can be withdrawn without deleting the person
    #: who was paid last month.
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True,
                     index=True)

    photo_url = Column(String(300), default="")
    notes = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    branch = relationship("Branch", foreign_keys=[branch_id])
    reports_to = relationship("Employee", remote_side=[id],
                              foreign_keys=[reports_to_id])
    user = relationship("User", foreign_keys=[user_id])
    created_by = relationship("User", foreign_keys=[created_by_id])
    pay = relationship("EmployeePay", back_populates="employee",
                       cascade="all, delete-orphan")

    @property
    def name(self) -> str:
        """What to call them on a screen: the known-as name if there is one."""
        first = (self.known_as or self.first_name or "").strip()
        return f"{first} {self.last_name or ''}".strip()

    @property
    def legal_name(self) -> str:
        """What the bank and ZIMRA want, which is not always the above."""
        bits = [self.first_name, self.other_names, self.last_name]
        return " ".join(b.strip() for b in bits if (b or "").strip())


class EmployeePay(Base, TenantMixin):
    """What somebody is paid, from a date.

    EFFECTIVE DATED, NEVER OVERWRITTEN, and this is the whole reason it is a
    separate table. A payroll has to be reproducible: asked in March why
    February's payslip said what it said, "the salary field currently reads
    900" is not an answer. A raise is a new row.

    It also means a back-dated payroll is correct by construction rather than
    by somebody remembering to put the old figure back.
    """
    __tablename__ = "employee_pay"
    id = Column(Integer, primary_key=True)
    employee_id = Column(Integer, ForeignKey("employees.id"), nullable=False,
                         index=True)
    effective_from = Column(Date, nullable=False, index=True)

    #: THE CURRENCY IS PART OF THE PAY, not a presentation choice. A
    #: Zimbabwean pharmacy pays some people in USD and some in ZWG, the PAYE
    #: tables are different for each, and converting one to the other to
    #: compute tax is how a payroll overstates everybody's liability.
    currency_code = Column(String(5), default="USD")
    #: monthly | fortnightly | weekly | daily | hourly
    frequency = Column(String(12), default="monthly")
    basic = Column(Float, default=0.0)

    #: Allowances kept apart rather than rolled into the basic, because they
    #: are not all taxed the same way and a payslip has to show them. Which
    #: of them is taxable is a question for the tax table, not for this row.
    housing_allowance = Column(Float, default=0.0)
    transport_allowance = Column(Float, default=0.0)
    other_allowance = Column(Float, default=0.0)
    other_allowance_label = Column(String(60), default="")

    #: Standing deductions. A percentage for pension because that is how
    #: pension schemes are written, and a figure for the rest because that is
    #: how they are deducted.
    pension_employee_pct = Column(Float, default=0.0)
    pension_employer_pct = Column(Float, default=0.0)
    union_dues = Column(Float, default=0.0)
    medical_aid_employee = Column(Float, default=0.0)
    medical_aid_employer = Column(Float, default=0.0)

    #: WHY IT CHANGED. A salary history with no reasons is a list of numbers;
    #: with them it answers the question anybody actually asks of it, which
    #: is "when was she last reviewed".
    reason = Column(String(200), default="")
    created_at = Column(DateTime, default=datetime.utcnow)
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    employee = relationship("Employee", back_populates="pay",
                            foreign_keys=[employee_id])
    created_by = relationship("User", foreign_keys=[created_by_id])

    @property
    def gross(self) -> float:
        return round((self.basic or 0) + (self.housing_allowance or 0)
                     + (self.transport_allowance or 0)
                     + (self.other_allowance or 0), 2)


# ===========================================================================
#  TAX
#
#  ZIMRA'S TABLES ARE DATA, NOT CODE. They change every year, they are
#  different for USD and ZWG, and they are different again for a monthly
#  payer and an annual one. A payroll with the bands written into a Python
#  file is a payroll that is wrong every January and cannot reproduce last
#  year's payslip at all.
# ===========================================================================

class TaxTable(Base, TenantMixin):
    """One PAYE table: a currency, a period, and a date it came into force."""
    __tablename__ = "tax_tables"
    id = Column(Integer, primary_key=True)
    name = Column(String(80), nullable=False)
    currency_code = Column(String(5), default="USD", index=True)
    #: monthly | annual. Zimbabwe publishes both and they are not a simple
    #: multiple of each other, so the one that matches the pay frequency is
    #: the one that must be used.
    frequency = Column(String(12), default="monthly")
    effective_from = Column(Date, nullable=False, index=True)
    #: Null means "still current". A table with an end date is history and is
    #: kept, because a payslip has to be reproducible years later.
    effective_to = Column(Date, nullable=True)
    #: The AIDS levy, charged on the PAYE itself rather than on income. Three
    #: per cent at the time of writing, and a field because it has changed.
    aids_levy_pct = Column(Float, default=3.0)
    note = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow)

    bands = relationship("TaxBand", back_populates="table",
                         cascade="all, delete-orphan")


class TaxBand(Base, TenantMixin):
    """One row of a PAYE table.

    Written the way ZIMRA publishes it - a rate and a deduction - rather than
    as a cumulative calculation, so a clerk can check the table on the screen
    against the one on the authority's own circular, line by line. A table
    somebody cannot check is a table nobody trusts.
    """
    __tablename__ = "tax_bands"
    id = Column(Integer, primary_key=True)
    table_id = Column(Integer, ForeignKey("tax_tables.id"), nullable=False,
                      index=True)
    from_amount = Column(Float, default=0.0)
    #: Null is the top band, which is open-ended.
    to_amount = Column(Float, nullable=True)
    rate_pct = Column(Float, default=0.0)
    #: ZIMRA's tables are "multiply by the rate, then subtract this", which
    #: is how the progressive bands below are credited back.
    deduct = Column(Float, default=0.0)

    table = relationship("TaxTable", back_populates="bands",
                         foreign_keys=[table_id])


# ===========================================================================
#  PAYROLL
# ===========================================================================

class PayrollRun(Base, TenantMixin):
    """One pay period, for one currency.

    ONE CURRENCY PER RUN, deliberately. A pharmacy paying some people in USD
    and some in ZWG runs payroll twice, because the PAYE table, the bank
    transfer and the ZIMRA return are all per currency - and a single run
    holding both would have to add them up somewhere to report a total,
    which is the one thing it must never do.
    """
    __tablename__ = "payroll_runs"
    id = Column(Integer, primary_key=True)
    reference = Column(String(30), nullable=False, index=True)
    period_start = Column(Date, nullable=False)
    period_end = Column(Date, nullable=False, index=True)
    pay_date = Column(Date, nullable=True)
    currency_code = Column(String(5), default="USD")
    frequency = Column(String(12), default="monthly")
    branch_id = Column(Integer, ForeignKey("branches.id"), nullable=True,
                       index=True)
    #: draft | approved | paid | cancelled
    #:
    #: DRAFT IS WHERE EVERYTHING HAPPENS. A payroll is built, checked, sent
    #: back, and built again; nothing leaves the building until somebody
    #: approves it. A run that computed and paid in one step would be a
    #: system nobody dares press.
    status = Column(String(12), default="draft", index=True)
    tax_table_id = Column(Integer, ForeignKey("tax_tables.id"), nullable=True)

    employees = Column(Integer, default=0)
    gross = Column(Float, default=0.0)
    paye = Column(Float, default=0.0)
    aids_levy = Column(Float, default=0.0)
    nssa_employee = Column(Float, default=0.0)
    nssa_employer = Column(Float, default=0.0)
    pension_employee = Column(Float, default=0.0)
    pension_employer = Column(Float, default=0.0)
    other_deductions = Column(Float, default=0.0)
    net = Column(Float, default=0.0)

    notes = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    approved_at = Column(DateTime, nullable=True)
    approved_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    paid_at = Column(DateTime, nullable=True)

    branch = relationship("Branch", foreign_keys=[branch_id])
    tax_table = relationship("TaxTable", foreign_keys=[tax_table_id])
    created_by = relationship("User", foreign_keys=[created_by_id])
    approved_by = relationship("User", foreign_keys=[approved_by_id])
    payslips = relationship("Payslip", back_populates="run",
                            cascade="all, delete-orphan")

    @property
    def cost_to_employer(self) -> float:
        """What the month actually costs, which is not the gross.

        The figure a proprietor plans around: gross plus the employer's own
        social security and pension. A payroll that reports only the gross
        understates the wage bill by a tenth or more, every month.
        """
        return round((self.gross or 0) + (self.nssa_employer or 0)
                     + (self.pension_employer or 0), 2)


class Payslip(Base, TenantMixin):
    """One person, one period.

    EVERY FIGURE IS STORED RATHER THAN RECOMPUTED. A payslip is a statement
    the employee keeps and may produce two years later in front of a labour
    officer, and recomputing it from today's salary, today's tax table and
    today's allowances would quietly produce a different document. So the
    numbers are written down, including which tax table was used.
    """
    __tablename__ = "payslips"
    id = Column(Integer, primary_key=True)
    run_id = Column(Integer, ForeignKey("payroll_runs.id"), nullable=False,
                    index=True)
    employee_id = Column(Integer, ForeignKey("employees.id"), nullable=False,
                         index=True)
    currency_code = Column(String(5), default="USD")

    # ---- earnings --------------------------------------------------------
    basic = Column(Float, default=0.0)
    housing_allowance = Column(Float, default=0.0)
    transport_allowance = Column(Float, default=0.0)
    other_allowance = Column(Float, default=0.0)
    overtime = Column(Float, default=0.0)
    bonus = Column(Float, default=0.0)
    commission = Column(Float, default=0.0)
    #: Earnings added on this run that are not part of the standing salary.
    extra_earnings = Column(Float, default=0.0)
    gross = Column(Float, default=0.0)
    #: WHAT PAYE WAS ACTUALLY COMPUTED ON. Not the gross: the pension
    #: contribution comes off first and some allowances are exempt. Stored,
    #: because it is the one figure an employee cannot derive from the others
    #: and the one a dispute turns on.
    taxable = Column(Float, default=0.0)

    # ---- deductions ------------------------------------------------------
    paye = Column(Float, default=0.0)
    aids_levy = Column(Float, default=0.0)
    nssa_employee = Column(Float, default=0.0)
    pension_employee = Column(Float, default=0.0)
    union_dues = Column(Float, default=0.0)
    medical_aid_employee = Column(Float, default=0.0)
    loan_repayment = Column(Float, default=0.0)
    advance_recovered = Column(Float, default=0.0)
    other_deductions = Column(Float, default=0.0)
    net = Column(Float, default=0.0)

    # ---- what it costs the pharmacy --------------------------------------
    nssa_employer = Column(Float, default=0.0)
    pension_employer = Column(Float, default=0.0)
    medical_aid_employer = Column(Float, default=0.0)

    # ---- the period they actually worked ---------------------------------
    days_in_period = Column(Integer, default=0)
    days_worked = Column(Integer, default=0)
    days_unpaid_leave = Column(Integer, default=0)
    days_paid_leave = Column(Integer, default=0)

    #: A COPY, NOT A JOIN. The employee's name, number and bank details as
    #: they were on the day. An employee who changes bank in April must not
    #: silently change March's payslip, and a payslip for somebody who has
    #: since left has to be printable after the record is archived.
    employee_name = Column(String(160), default="")
    employee_number_at_the_time = Column(String(30), default="")
    job_title = Column(String(80), default="")
    bank_name = Column(String(80), default="")
    account_number = Column(String(40), default="")

    note = Column(String(300), default="")
    created_at = Column(DateTime, default=datetime.utcnow)

    run = relationship("PayrollRun", back_populates="payslips",
                       foreign_keys=[run_id])
    employee = relationship("Employee", foreign_keys=[employee_id])


class PayrollEntry(Base, TenantMixin):
    """Something added to or taken off one payslip on one run.

    Overtime, a bonus, a staff purchase, an advance being recovered, a
    deduction a labour officer ordered. Kept as lines rather than as more
    columns on the payslip because the list is open-ended and a pharmacy will
    invent one next month - and because each line needs its own label on the
    printed slip. "Other deductions: 47.50" is the figure people query.

    `taxable` is on the line, since whether a bonus is taxed and whether a
    reimbursement is taxed are different answers and neither is guessable
    from the amount.
    """
    __tablename__ = "payroll_entries"
    id = Column(Integer, primary_key=True)
    run_id = Column(Integer, ForeignKey("payroll_runs.id"), nullable=False,
                    index=True)
    employee_id = Column(Integer, ForeignKey("employees.id"), nullable=False,
                         index=True)
    #: earning | deduction
    kind = Column(String(12), default="earning")
    code = Column(String(30), default="")
    label = Column(String(80), default="")
    amount = Column(Float, default=0.0)
    taxable = Column(Boolean, default=True)
    note = Column(String(200), default="")
    created_at = Column(DateTime, default=datetime.utcnow)
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    employee = relationship("Employee", foreign_keys=[employee_id])
    created_by = relationship("User", foreign_keys=[created_by_id])


# ===========================================================================
#  LEAVE
# ===========================================================================

class LeaveType(Base, TenantMixin):
    """A kind of leave, and the rules that go with it.

    Data rather than an enumeration, because Zimbabwe's statutory minima -
    one month's annual leave, ninety days' sick on full pay and ninety on
    half, ninety-eight days' maternity - are MINIMA, and a pharmacy's own
    contracts and any works council agreement sit on top of them. A system
    that hard-codes the statute cannot express the contract.
    """
    __tablename__ = "leave_types"
    id = Column(Integer, primary_key=True)
    name = Column(String(60), nullable=False)
    code = Column(String(20), default="")
    days_per_year = Column(Float, default=0.0)
    #: Whether the days are paid at all. Unpaid leave still has to be
    #: recorded, because it changes the payslip.
    paid = Column(Boolean, default=True)
    #: Half pay after the full-pay entitlement runs out, which is how sick
    #: leave works here. Nought means there is no half-pay stage.
    half_pay_days = Column(Float, default=0.0)
    accrues_monthly = Column(Boolean, default=True)
    carry_over_days = Column(Float, default=0.0)
    #: Whether a certificate or other evidence is expected. A sick note is
    #: the usual case and the reason a request can sit as "requested" without
    #: anybody being obstructive.
    needs_evidence = Column(Boolean, default=False)
    active = Column(Boolean, default=True)
    note = Column(Text, default="")

    @property
    def days_per_month(self) -> float:
        return round((self.days_per_year or 0) / 12.0, 4)


class LeaveRequest(Base, TenantMixin):
    """Somebody asking to be away, and what was decided.

    THE DECISION IS RECORDED WITH THE DECIDER. Leave is the commonest source
    of a labour dispute in a small business, and "she said I could" against
    "I never agreed to that" is unanswerable unless the system wrote it down
    at the time.
    """
    __tablename__ = "leave_requests"
    id = Column(Integer, primary_key=True)
    employee_id = Column(Integer, ForeignKey("employees.id"), nullable=False,
                         index=True)
    leave_type_id = Column(Integer, ForeignKey("leave_types.id"),
                           nullable=True, index=True)
    from_date = Column(Date, nullable=False, index=True)
    to_date = Column(Date, nullable=False)
    #: Working days, which is not the span. Stored rather than derived
    #: because which days a pharmacy counts as working days is a local fact
    #: and it changes when a public holiday is declared at short notice -
    #: which in Zimbabwe it is.
    days = Column(Float, default=0.0)
    reason = Column(String(300), default="")
    #: requested | approved | declined | cancelled | taken
    status = Column(String(12), default="requested", index=True)
    decided_at = Column(DateTime, nullable=True)
    decided_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    decision_note = Column(String(300), default="")
    evidence_note = Column(String(200), default="")
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    employee = relationship("Employee", foreign_keys=[employee_id])
    leave_type = relationship("LeaveType", foreign_keys=[leave_type_id])
    decided_by = relationship("User", foreign_keys=[decided_by_id])
    created_by = relationship("User", foreign_keys=[created_by_id])


class Holiday(Base, TenantMixin):
    """A day the pharmacy is closed or on holiday rates.

    WHY THIS IS DATA AND NOT A CALENDAR LIBRARY. `LeaveRequest.days` already
    carried the reason, written before this table existed: a leave request is
    stored in working days rather than in the span between two dates, and
    "which days a pharmacy counts as working days is a local fact - it
    changes when a public holiday is declared at short notice, which in
    Zimbabwe it is." A national day of mourning, a re-run election, a holiday
    moved to the Monday: each is announced by notice, sometimes inside a
    week, and none of them is in any library.

    IT IS ALSO NOT THE SAME LIST FOR EVERY PHARMACY. `TenantMixin`, because
    a branch in a shopping centre trades on a public holiday and a clinic
    dispensary does not, and because a pharmacy's own closure - a stock take,
    a funeral, the week between Christmas and the new year - belongs on the
    same calendar as the statutory days. `kind` keeps the two apart so a
    pharmacy can see at a glance which of its closed days are its own doing.
    """
    __tablename__ = "holidays"
    id = Column(Integer, primary_key=True)
    name = Column(String(80), nullable=False)
    on_date = Column(Date, nullable=False, index=True)
    #: public | pharmacy
    #:
    #: `public` is a statutory holiday. `pharmacy` is this pharmacy's own
    #: closure. Both stop a day being a working day; only the first is
    #: somebody else's decision, and only the first should be checked
    #: against a government notice each year.
    kind = Column(String(12), default="public")
    #: Whether this one falls on the same date every year.
    #:
    #: Christmas does. Easter does not, and neither does a holiday the
    #: government moves to the following Monday. A recurring row is a
    #: convenience for the seeding, NOT a promise - the seed writes real
    #: dated rows for one year at a time precisely so that a date nobody
    #: checked cannot quietly become a day the pharmacy did not open.
    recurring = Column(Boolean, default=False)
    #: Whether the pharmacy actually closes. A holiday it trades through is
    #: still worth recording - it changes pay, not attendance.
    closed = Column(Boolean, default=True)
    note = Column(String(200), default="")
    created_at = Column(DateTime, default=datetime.utcnow)
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    created_by = relationship("User", foreign_keys=[created_by_id])
