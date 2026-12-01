"""Which of NH263's three claim modes this dispensing is going to use.

THE RULE WAS IN THE WRONG PLACE AND IN THE WRONG SHAPE.

Until now one column decided it: `MedicalAid.biometric_required`, a tick on a
scheme row. Four of thirty-eight rows carried it, so two members of the same
administrator behaved differently depending on which imported row they happened
to sit on - a print demanded of one and never asked of the other, with nothing
about either of them deciding it.

Their section 6.3 does not work that way. It names three ways a claim may
satisfy their biometric requirement, and the first of them is the default:

  1. **Biometric signed claim** - "the default claim submission process that
     requires a biometric signature on each claim submitted".
  2. **BioBypass** - `bypassIndicator=Y` with a stated reason. Their own note:
     retrospective billing "must not be allowed by default and should only be
     enabled for specific providers".
  3. **BioLink** - no biometric object at all, where the funder has approved
     the 12/24/36-hour linking rule and a verification exists inside that
     window; OR the beneficiary is registered as having no readable
     fingerprints; OR the beneficiary is a child under their age bar - which
     their document puts at seven, their platform puts at six, and their own
     section 4.1 agrees with the platform. See `CHILD_UNDER`.

So the question is per claim and per beneficiary, and the facts that settle it
are facts NH263 themselves publish: `bioEnrolmentStatus` from the member
lookup, the beneficiary's age, and whether this pharmacy holds a recent
verification. None of them is a tick on a scheme.

WHAT THIS DELIBERATELY DOES NOT DO. It does not stop a dispensing, ever. It
decides what the claim will carry and says so in words, and the medicine goes
out either way - a funder who has not enrolled their own member is not a reason
to refuse somebody their medicine.

AND IT DOES NOT ASK FOR SOMETHING THAT CANNOT WORK. A member their platform
reports as not enrolled has no print in the vault to match against, so asking
for one produces a scan, a call, and a refusal, in front of the patient. That
case goes to the bypass with the reason stated, which is what their section 6.3
mode 2 is for.
"""
from __future__ import annotations

import os
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from ..models import BiometricVerification

#: How far back a verification still answers for a claim.
#:
#: THEIR 6.3 OFFERS 12, 24 AND 36 AND THE FUNDER CHOOSES. Twenty-four is the
#: middle of the three and what this deployment runs on; it is one number in
#: one place so that a funder who says otherwise is a one-line change rather
#: than a search.
#:
#: NOTHING HERE ASSUMES THE RULE WAS APPROVED. The linking rule applies "if the
#: funder has approved" it, which is paperwork this product cannot see. Where a
#: link is used the sentence says so, so a claim refused for a missing
#: biometric object is traceable to the assumption that caused it rather than
#: to a mystery.
#:
#: AND IT IS NOT A FALLBACK. This was what a funder with nothing recorded got,
#: which made it the assumption the paragraph above says it is not: a funder
#: nobody has asked was treated as having approved twenty-four hours. It is
#: now the middle of their three windows and nothing more - the figure to
#: write into the column for a funder that approves that one. A funder with
#: nothing recorded links for nought hours, which is to say not at all.
LINK_WINDOW_HOURS = 24

#: THEIR DOCUMENT SAYS SEVEN, THEIR PLATFORM SAYS SIX, AND THE PLATFORM IS
#: THE ONE THAT ADJUDICATES.
#:
#: Their 6.3 reads: "if the beneficiary is a child less than 7 years old, then
#: the claim can be submitted as-is and claim will be allowed automatically."
#: That sentence is what this constant used to be, and it is wrong by a year.
#:
#: On 25 October 2026 a claim for a seven-month-old beneficiary went to
#: Alliance Health Options with no biometric object on it - their third mode -
#: and their platform answered NX1230: "Claim has been allowed without
#: biometrics because the beneficiary is under 6 years old." Claim
#: CLM261000053, their transaction TXN-20261025-0437B02E86.
#:
#: Their own specification corroborates the six rather than the seven. Their
#: 4.1 says an enrolment takes six records minimum and nobody under six, so a
#: six-year-old is a beneficiary their platform will enrol and will therefore
#: expect a print from. Seven is the one age at which their two rules
#: contradict each other, and reading it as seven resolves that contradiction
#: the expensive way: it never asks a six-year-old to enrol, although they
#: may, and then sends their claim with no biometric object to a platform that
#: has just said it allows that under six. That is NX1233 - a refusal - for a
#: child who could have given the print.
#:
#: So six, and the strict comparison stands: a beneficiary is under the bar
#: until their sixth birthday. A six-year-old falls through to the rest of
#: this ladder, which is where they belong - enrolled and signed, linked
#: inside their funder's window, or bypassed where that funder allows it.
#:
#: Overridable without a release, because the number is theirs to set and this
#: software has now been wrong about it once on their own written authority. A
#: value that is not a number falls back to what their platform said rather
#: than stopping the application at import.
try:
    CHILD_UNDER = int((os.getenv("NEXUS_BIOMETRIC_CHILD_UNDER") or "6").strip())
except ValueError:
    CHILD_UNDER = 6

#: What travels as `bypassReason`, 40 characters in their 4.2 field 4.
#: Deliberately not WRKFW: their own note says retrospective billing must not
#: be allowed by default.
BYPASS_NOT_ENROLLED = "MEMBER NOT ENROLLED WITH FUNDER"
BYPASS_NO_READER = "NO FINGERPRINT READER AT THIS COUNTER"
BYPASS_DECLINED = "PRINT NOT OBTAINED AT COUNTER"


def _age_on(born, today: date | None = None) -> int | None:
    """How old somebody is, from a date, a datetime, or THEIR ISO STRING.

    THE STRING IS THE WHOLE REASON THIS TAKES THREE TYPES.

    NH263's member lookup carries the beneficiary's own date of birth, and
    `nexus_member._date` returns it as "yyyy-mm-dd" - deliberately, so an
    unreadable value cannot become today. Fed to a version of this that
    accepted only a `date`, their answer fell through `isinstance` and came
    back as "age unknown", silently, which is indistinguishable from never
    having asked. A claim for a seven-month-old then went out carrying a
    biometric bypass and Alliance answered NX1225, "Not authorised to submit
    biometric bypass", having said NX1230 in the same reply: "Claim has been
    allowed without biometrics because the beneficiary is under 6 years old."
    """
    if not born:
        return None
    if isinstance(born, str):
        try:
            born = date.fromisoformat(born.strip()[:10])
        except ValueError:
            return None
    if isinstance(born, datetime):
        born = born.date()
    if not isinstance(born, date):
        return None
    today = today or date.today()
    years = today.year - born.year
    if (today.month, today.day) < (born.month, born.day):
        years -= 1
    return years


def under_their_age_bar(patient=None, date_of_birth=None) -> bool:
    """Is this beneficiary too young for NH263 to hold a print for?

    THE ONE PLACE THAT ANSWERS IT, BECAUSE THREE PLACES ANSWERED IT AND ONE
    OF THEM DID NOT ASK.

    `decide` asked it and said "no print is needed". `bypass_reason` asked it
    and sent no bypass. The claim payload did not ask it at all, so a print
    somebody took anyway went onto the claim - and a print on a claim is
    NH263's first mode, which overrides both of the other two.

    What that costs, on three claims in two days (30 November 2026):

      CLM261100336  ZAYNA TADISA TAWHA, born 2023-03-13, Cellmed Zimplats
      CLM261100334  SAMUEL MUTARE, born 2025-08-03, Cimas

    Both came back REJECTED carrying two messages at once: NX1230, "Claim has
    been allowed without biometrics because the beneficiary is under 6 years
    old", and 123, "No match found for biometric". The funder said in the
    same breath that the claim needed no print and that the print did not
    match. USD 45.00 refused between them, after the medicine had gone out.

    It cannot ever match. Their 4.1 enrols nobody under six, so a child's
    print is not in the vault and never will be - which makes a print on a
    child's claim a guaranteed refusal rather than an unlucky one. Whoever's
    finger it actually was is beside the point: the vault is keyed on the
    membership number AND the dependant code, so NH263 match whatever arrives
    against the beneficiary the CLAIM names.

    Takes a patient or a bare date, for the same reason `_age_on` takes three
    types: the funder's own lookup answers the date as a string, and ours is
    blank for most dependants.
    """
    years = _age_on(date_of_birth if date_of_birth is not None
                    else getattr(patient, "date_of_birth", None))
    return years is not None and years < CHILD_UNDER


def last_verification(db: Session, *, member_number: str, suffix: str,
                      funder_id: str, within_hours: int = LINK_WINDOW_HOURS):
    """The most recent match for this beneficiary with this funder, if any.

    Scoped to the funder on purpose: a verification against one vault is not
    evidence to another, and their 6.3 link is a link to a verification THEY
    received.
    """
    if not member_number or not funder_id:
        return None
    since = datetime.utcnow() - timedelta(hours=within_hours)
    return (db.query(BiometricVerification)
              .filter(BiometricVerification.member_number == member_number,
                      BiometricVerification.dependant_suffix == (suffix or "00"),
                      BiometricVerification.funder_id == funder_id,
                      BiometricVerification.verified_at >= since)
              .order_by(BiometricVerification.verified_at.desc())
              .first())


def enrolled_here(db: Session, *, member_number: str, suffix: str,
                  funder_id: str, within_hours: int = 72) -> bool:
    """Did this pharmacy enrol this beneficiary, and did the funder confirm it?

    THEIR LOOKUP DOES NOT CATCH UP IMMEDIATELY, AND THE COUNTER CANNOT WAIT.

    Observed with Generation Health on 4 November 2026: an enrolment they
    answered 200 and filed, followed seconds later by a member lookup still
    reporting `bioEnrolmentStatus` N. So the dispenser, who had just taken six
    prints off a patient standing at the sensor, was shown "this funder has no
    fingerprint enrolled for this member - enrol the member on the reader"
    again, with the same button under it. There is nothing for them to do
    about that and no way for them to tell it from a failure.

    This is deliberately NOT the patient's own column. `Patient
    .biometric_enrolment` is written from their lookup and would be reading
    our own guess back to ourselves. What is read here is the switch log row
    for the enrolment call: `status="ENROLLED"` on that row means the funder's
    own answer to a POST this pharmacy made, with their reference on it. It is
    their word, kept, and it outranks a lookup of theirs that disagrees with
    it for the few minutes their vault takes to agree with itself.

    Bounded to three days because it is a stopgap for a lag, not a second
    record of who is enrolled. After that their lookup is the only authority
    again - and by then it has always agreed.
    """
    from ..models import GatewayTransaction

    if not member_number or not funder_id:
        return False
    since = datetime.utcnow() - timedelta(hours=within_hours)
    return db.query(
        db.query(GatewayTransaction)
          .filter(GatewayTransaction.kind == "enrolment",
                  GatewayTransaction.status == "ENROLLED",
                  GatewayTransaction.funder_id == funder_id,
                  GatewayTransaction.created_at >= since,
                  GatewayTransaction.request_json.contains(member_number))
          .exists()).scalar() or False


def remember(db: Session, *, member_number: str, suffix: str, funder_id: str,
             fund_code: str = "", patient_id: int | None = None,
             transaction_id: str = "", match_score: float | None = None,
             finger: str = "", commit: bool = True) -> None:
    """Write down that a print matched. Never the print.

    Called from one place - the moment the vault says yes - because a claim
    that links to a verification is relying on this row having been written,
    and a verification recorded from two places is a verification recorded
    twice or not at all.
    """
    if not member_number or not funder_id:
        return
    db.add(BiometricVerification(
        patient_id=patient_id, member_number=member_number,
        dependant_suffix=(suffix or "00"), funder_id=funder_id,
        fund_code=fund_code, transaction_id=transaction_id,
        match_score=match_score, finger=finger))
    if commit:
        db.commit()
    else:
        db.flush()


def _said_hours_ago(when: datetime) -> str:
    gap = datetime.utcnow() - when
    minutes = max(1, int(gap.total_seconds() // 60))
    if minutes < 60:
        return f"{minutes} minute{'' if minutes == 1 else 's'} ago"
    hours = minutes // 60
    return f"{hours} hour{'' if hours == 1 else 's'} ago"


def the_bypass_is_enabled_here(funder) -> bool:
    """Whether their BioBypass may be put on a claim to this funder at all.

    NO, UNTIL THAT FUNDER HAS ALLOWED ONE. Their 6.3.2 says the token "must
    not be allowed by default and should only be enabled for specific
    providers", and this product sent it on every print-less claim, which is
    that default exactly. First Mutual Health refused 948 patients' claims
    over it, code 143, on claims whose medicine, member, money and provider
    they had all accepted.

    TWO COLUMNS, AND BOTH HAVE TO AGREE, because they hold different facts. A
    fund that refused an override has said no. A fund nobody has ever sent
    one to has said nothing, and silence is not permission - so only a fund
    whose own answer allowed a bypass here is sent another.

    This is the one place that reads them, so the mode a counter is shown and
    the object on the claim cannot disagree about whether a bypass exists.
    """
    if funder is None:
        return False
    if not bool(getattr(funder, "accepts_override", True)):
        return False
    return bool(getattr(funder, "override_enabled", False))


def decide(db: Session, *, funder, patient=None, member_number: str = "",
           dependent_code: str = "", enrolment: dict | None = None,
           date_of_birth=None, scheme_name: str = "") -> dict:
    """Which mode this claim will use, and the sentence that says why.

    `enrolment` is the `biometric` block the member lookup returned - see
    `nexus_member._enrolment`. Absent or unknown is not treated as "no": their
    6.3 default is a signed claim, so an unanswered question means the print is
    asked for, which is the conservative half.
    """
    name = scheme_name or getattr(funder, "name", "") or "this funder"
    state = str((enrolment or {}).get("state") or "UNKNOWN").upper()
    #: THE SECOND FLAG, WHICH WAS PARSED AND THEN DROPPED.
    #:
    #: `nexus_member._enrolment` has read `mobileEnrolmentStatus` into this
    #: block since the lookup was written, and nothing has ever looked at it -
    #: not this function, not a screen. Their §3.3 gives it the same Y/N/A as
    #: the finger, and §4.5 says what it is: `type: MOB` with
    #: `biometricStandard: WEBAUTHN/FIDO2`, a passkey on the member's own
    #: handset approved with that phone's own biometric.
    #:
    #: IT IS NOT AN OTP, AND THERE IS NO OTP. Asked for as one - "the patient
    #: that has OTP instead of fingering" - and the whole of v1.4 contains no
    #: OTP, SMS, one-time, passcode or challenge. A code this product sent and
    #: checked could not go in `biometricPayload`, so it would prove nothing
    #: to a funder and no claim would be paid for it.
    phone = str((enrolment or {}).get("mobile") or "UNKNOWN").upper()

    # THEIR CONFIRMATION OUTRANKS THEIR LOOKUP WHILE THE TWO DISAGREE.
    #
    # Both are theirs; one is newer and was an answer to a thing this pharmacy
    # did. See `enrolled_here`. Only NOT_ENROLLED and UNKNOWN are overruled:
    # NO_READABLE_PRINTS is a statement about the person rather than about
    # their vault's contents, and overruling that would mean asking somebody
    # for a print they cannot give.
    if state in ("NOT_ENROLLED", "UNKNOWN") and funder is not None \
            and enrolled_here(db, member_number=member_number,
                              suffix=dependent_code,
                              funder_id=getattr(funder, "funder_id", "") or ""):
        state = "ENROLLED"

    # AND THEIR LAST ANSWER ABOUT SOMEBODY'S PRINTS STANDS WHILE THEY SAY
    # NOTHING AT ALL.
    #
    # `UNKNOWN` is what this gets when a lookup did not happen or did not
    # answer, and the rule below treats that as "ask for a print", which is
    # the conservative half for a member nobody knows anything about. For a
    # member the funder has ALREADY told us has no readable fingerprints it is
    # the opposite of conservative: it asks somebody at a counter to put a
    # finger on a sensor that cannot read it, waits for the capture to fail,
    # and sends them round again.
    #
    # That happened to a First Mutual member on 18 November 2026 - two
    # captures at 10:13 and 10:14, both answered 401 "No match found for
    # biometric" by NH263 - whose own record on this system read
    # NO_READABLE_PRINTS, written from the funder's own earlier lookup.
    #
    # `Patient.biometric_enrolment` IS THEIR WORD AND NOT OURS: `member
    # _standing` writes it from `bioEnrolmentStatus` in their reply and
    # nothing else writes it. The comment on `enrolled_here` warns against
    # reading this column, and it is right about what it is talking about -
    # ENROLLED is a statement about their vault's CONTENTS, which changes
    # whenever somebody enrols, so a cached copy of it goes stale and reading
    # one back would be this product answering its own question.
    #
    # NO_READABLE_PRINTS is not that kind of fact. It is a statement about a
    # person's fingers - an amputee, scarred or worn prints; their own A and
    # AMPUTEE codes map to it - and it does not become false while they are
    # not looking. Honoured ONLY in the silence, never over a live answer of
    # theirs: a funder who now says ENROLLED or NOT_ENROLLED has changed their
    # mind about this member and that is theirs to do.
    if state == "UNKNOWN" and str(
            getattr(patient, "biometric_enrolment", "") or "") \
            == "NO_READABLE_PRINTS":
        state = "NO_READABLE_PRINTS"
    # `window_hours` starts at nought rather than at the constant: the
    # branches below that reach a funder overwrite it with that funder's own
    # figure, and the ones that return before then - a child, no readable
    # prints, no funder at all - are not linking under anybody's rule.
    out = {"mode": "sign", "why": "", "bypass_reason": "",
           # WHETHER THIS IS A CHILD UNDER THEIR AGE BAR, as a fact rather
           # than as a sentence to be read.
           #
           # The counter offers "Enrol this member" wherever the funder's
           # vault holds no print for them, which is right for an adult and
           # wrong for a baby: "enrolment is for patients with availbale
           # medical aid but no fingerprint, and babies below 7 cant do
           # fingerprints". A child is NOT_ENROLLED in their vault and always
           # will be, so the enrolment flag alone can never tell the two
           # apart. This is the fact that can.
           "child": False,
           "enrolment": state, "linked_at": "", "window_hours": 0,
           # WHETHER A CLAIM WITH NO PRINT ON IT WOULD ACTUALLY BE TAKEN.
           #
           # Two separate facts, and the counter needs the AND of them: the
           # funder's own `accepts_override`, read off NH263's register, and
           # `override_enabled`, which is this pharmacy's permission for that
           # fund. Reported so the dialog does not have to guess - until now
           # it offered "Carry on without a print" on every scheme that asks
           # for one, including the two that refuse an override outright, and
           # told the dispenser the claim "goes on the funder's own documented
           # bypass, which they may check". For FMH Gold (USD) and First
           # Mutual Health (ZWG) that sentence is false: they answer code 143,
           # "Biometric overrides not allowed, please resubmit without
           # selecting an override", and the medicine has already gone.
           #
           # `sign` is the only mode this matters in. The other five do not
           # ask for a print, so there is nothing to carry on without.
           # ASKED OF THE ONE PLACE THAT READS THOSE COLUMNS, not worked
           # out again here. `the_bypass_is_enabled_here` already ANDs the
           # funder's own `accepts_override` with this pharmacy's
           # `override_enabled`, and its own docstring says it is "the one
           # place that reads them, so the mode a counter is shown and the
           # object on the claim cannot disagree about whether a bypass
           # exists". Repeating the AND here was a second copy of that rule
           # that could drift from it - and a planted fault proved it was
           # dead code, because removing it changed no answer.
           "can_bypass": the_bypass_is_enabled_here(funder)}

    if funder is None:
        # No funder, no biometric question: nothing is going to NH263 and the
        # claim is worked out here. Saying "a print is needed" on a claim
        # nobody will see is a demand with no claim behind it.
        return {**out, "mode": "none",
                "why": "This claim is not going to a funder, so no print is "
                       "needed for it."}

    # ---- their 6.3 mode 3, in the order the document lists the exceptions ---
    if under_their_age_bar(patient, date_of_birth):
        return {**out, "mode": "link", "child": True,
                "why": f"A child under {CHILD_UNDER} is not enrolled, and "
                       f"{name} allow the claim as it is. No print is asked "
                       f"for, and there is nothing to enrol."}

    # ---- the handset, where the finger is not available -------------------
    #
    # Checked BEFORE the two finger exceptions on purpose: a member with no
    # readable prints, or none enrolled, who HAS enrolled a handset has a
    # route that signs the claim properly. Both of those branches end in a
    # claim with no biometric on it, which is the thing funders refuse - First
    # Mutual Health answered 428 code 161 for exactly that on 18 November.
    #
    # Not checked for a member whose finger IS enrolled: the reader is on the
    # counter, it is one press, and their §4 order of operations is VERIFY per
    # claim event. Reaching for the patient's phone when the reader would do
    # is slower for everybody.
    #
    # NOBODY IS IN THIS STATE YET. A spread of 60 insured CareXpress patients
    # on their production estate, 19 November 2026: 39 answered, 34 ENROLLED
    # on the finger, 1 NO_READABLE_PRINTS, 4 UNKNOWN, and ZERO enrolled on a
    # handset. So this branch is correct and unreachable, and it is written
    # now because the alternative is a dispenser meeting the first enrolled
    # handset with a screen that asks for a finger the member was told they
    # would not need.
    if phone == "ENROLLED" and state in ("NOT_ENROLLED", "NO_READABLE_PRINTS"):
        return {**out, "mode": "phone",
                "why": f"{name} have no fingerprint for this member but do "
                       f"have their phone enrolled, so the claim is approved "
                       f"on the handset instead. Ask the member to approve it "
                       f"on their own phone."}

    if state == "NO_READABLE_PRINTS":
        # "THE CLAIM GOES AS IT IS" IS A PROMISE, AND ON SOME FUNDERS IT IS
        # NOT TRUE.
        #
        # This said it unconditionally. For First Mutual Health (ZWG) on
        # 18 November 2026 it was false twice over: NH263 answered the claim
        # 428 with code 161, "Claim requires a biometric link", that fund is
        # one of only two of the sixty-one that record `accepts_override`
        # false, and its `linking_hours` is nought - as every fund's is until
        # somebody records the window that fund has approved. So there was
        # nothing to link to, nothing allowed instead, and the screen had just
        # told the dispenser the claim would be fine.
        #
        # What that costs is the whole point of saying it here. The supply
        # went out, the patient was told the scheme had it, and the refusal
        # arrived afterwards - at which point the money is the pharmacy's to
        # chase. A dispenser told BEFORE dispensing can take it as a private
        # sale, which is a conversation at the counter instead of a debt.
        #
        # Everything in this sentence is read off that fund's own row, so a
        # fund that later records a linking window or allows an override
        # starts getting the encouraging sentence by itself.
        hours = int(getattr(funder, "linking_hours", None) or 0)
        if hours <= 0 and not the_bypass_is_enabled_here(funder):
            refused = not bool(getattr(funder, "accepts_override", True))
            return {**out, "mode": "link",
                    "why": f"{name} record that this member has no readable "
                           f"fingerprints, so there is no print to take - but "
                           f"{name} "
                           + ("do not accept a claim that bypasses one"
                              if refused else
                              "have not enabled claims without one for this "
                              "pharmacy")
                           + ", and no linking window has been agreed with "
                             "them, so a claim with no print on it is likely "
                             "to be refused. Dispensing is safe; expect to "
                             "collect from the patient, or take it as a "
                             "private sale and let them claim it back."}
        return {**out, "mode": "link",
                "why": f"{name} record that this member has no readable "
                       f"fingerprints, so the claim goes as it is. Asking for "
                       f"a print would be asking for something they cannot "
                       f"give."}

    # THE LINKING RULE IS THE FUNDER'S TO APPROVE, AND IT IS NOT ALWAYS 24.
    #
    # Their 6.3.3 is conditional: "IF the funder has approved the 12/24/36
    # Hour Linking Rule, then the claim can be submitted as-is ... linked to a
    # biometric verification received within the last 12/24/36 hours." Three
    # windows, per funder, and the approval is paperwork this product cannot
    # see - so it is a column rather than a constant, and a funder recorded as
    # having no approved rule does not link at all. Taking the print again is
    # the safe side of that: a claim sent as-is to a funder without the rule
    # arrives with no biometric object and no permission to omit one.
    hours = getattr(funder, "linking_hours", None)
    # NOTHING RECORDED IS NOT TWENTY-FOUR HOURS. It read `LINK_WINDOW_HOURS`
    # here, so a funder whose column was never written - which is every one
    # of them - linked for a day on nobody's authority.
    hours = 0 if hours is None else int(hours)
    out["window_hours"] = hours
    recent = (last_verification(
        db, member_number=member_number, suffix=dependent_code,
        funder_id=getattr(funder, "funder_id", "") or "",
        within_hours=hours) if hours > 0 else None)
    if recent is not None:
        return {**out, "mode": "link",
                "linked_at": recent.verified_at.isoformat(),
                "why": f"This member's print was matched by {name} "
                       f"{_said_hours_ago(recent.verified_at)}. Within their "
                       f"{hours}-hour linking rule the claim goes "
                       f"without another one."}

    # ---- their 6.3 mode 2 -------------------------------------------------
    #
    # THIS SENTENCE USED TO END "Enrolling the member is theirs to do", and
    # that was not true. Their section 4 puts enrolment at a POST to
    # /api/biometric/enroll, sent with the PROVIDER'S own ahfozNumber and
    # `operation: BIOMETRIC_ENROLL` - so a counter may enrol a beneficiary,
    # and their 4.1 says what it takes: six records minimum, nobody under six.
    # Telling a pharmacy that enrolment belongs to the funder sends them to
    # wait for something they could do themselves with the reader in front of
    # them, and it contradicted the member lookup's own sentence, which says
    # the prints can be enrolled at the counter.
    if state == "NOT_ENROLLED":
        # AND MODE 2 IS NOT A DEFAULT, BY THEIR OWN INSTRUCTION.
        #
        # Their 6.3 names it BioBypass and says of its token: "WRKFW -
        # Workflow due to retrospective billing. Must not be allowed by
        # default and should only be enabled for specific providers." This
        # product sent it on every print-less claim, which is precisely the
        # default the sentence forbids, and the funders differ on it: on 25
        # October 2026 Generation Health answered NX1222 and allowed it while
        # First Mutual Health answered code 143, "Biometric overrides not
        # allowed, please resubmit without selecting an override", and refused
        # a claim whose medicine, member, money and provider they had all
        # accepted.
        #
        # So where this provider is not enabled for it, the bypass is not the
        # answer and neither is a dead end: their section 4 order of
        # operations is "ENROL once per beneficiary, then for every claim
        # event call VERIFY", enrolment is a POST the provider itself makes
        # with its own ahfozNumber, and the reader is on the counter. The
        # member is enrolled, and then the claim is signed.
        # AND ENROLLING BEATS BYPASSING EVEN WHERE THE BYPASS IS ALLOWED.
        #
        # `override_enabled` is being turned on for the 74 funds that record
        # `accepts_override`, and on its own that would divert every
        # not-enrolled member from "enrol them" to "send it without a print" -
        # which is worse for the pharmacy in every direction. A bypassed claim
        # carries WRKFW, which their §6.3 calls retrospective billing and
        # which First Mutual Health refused outright with code 143; an
        # enrolled member signs this claim AND every later one.
        #
        # So the bypass is a route for somebody who CANNOT enrol, never a
        # shortcut past somebody who simply has not. A member who can put a
        # finger on the reader is enrolled, whatever the funder would tolerate.
        # The same one fact as the branch at the top of this ladder, asked
        # the other way round: somebody can be enrolled if they are NOT under
        # their age bar. `years` used to be a local here; it is one function
        # now, so this and the claim cannot disagree about who is a child.
        can_enrol = (state == "NOT_ENROLLED"
                     and not under_their_age_bar(patient, date_of_birth))
        if can_enrol or not the_bypass_is_enabled_here(funder):
            # TWO REASONS, AND A DISPENSER IS OWED THE RIGHT ONE. A funder
            # that refused an override has said no; a funder nobody has sent
            # one to has said nothing at all. The counter does the same thing
            # in both cases and would ask a different question about them.
            refused = not bool(getattr(funder, "accepts_override", True))
            stands = ("do not accept a claim that bypasses one."
                      if refused else
                      "would take a claim without one, but an enrolled print "
                      "signs this claim and every later one.")
            return {**out, "mode": "enrol",
                    "why": f"{name} have no fingerprint enrolled for this "
                           f"member and {stands} Enrol the member on the "
                           f"reader, then take their print: the claim goes "
                           f"once it is signed."}
        return {**out, "mode": "bypass",
                "bypass_reason": BYPASS_NOT_ENROLLED,
                "why": f"{name} have no fingerprint enrolled for this member, "
                       f"so there is nothing for a print to be matched "
                       f"against. The claim goes with the reason stated, and "
                       f"the member can be enrolled with {name} so that later "
                       f"claims carry a print."}

    # ---- their 6.3 mode 1, which is the default ---------------------------
    return {**out, "mode": "sign",
            "why": (f"{name} verify members by fingerprint on every claim. "
                    f"Take the member's print before dispensing."
                    if state == "ENROLLED" else
                    f"{name} did not say whether this member has enrolled a "
                    f"fingerprint, and a signed claim is the default. Take "
                    f"the print; if they refuse it the claim still goes.")}
