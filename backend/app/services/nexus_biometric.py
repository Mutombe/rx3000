"""The member's print, matched against the funder's vault before the medicine goes.

WHY THIS IS A SEPARATE CALL FROM THE CLAIM

A print on a claim is evidence filed with a bill. It is read when the claim is
adjudicated, which is minutes or days after the patient has walked out with
the bag. If it was the wrong finger, a poor image, or the wrong person
entirely, the pharmacy finds out from a rejection - by which time the medicine
is gone and the money is the pharmacy's to chase.

Their section 4 says what to do about that, in one line: "ENROL once per
beneficiary, then for every claim event call VERIFY to confirm identity." A
verify is a 1:1 match against the vault NH263 hold, answered in seconds, while
the person is still at the counter. It is the difference between knowing and
hoping.

WHAT ABOUT PRE-SIGN

Their section 8 says "the biometric signature call (pre-sign) triggers the
claim", which would make a successful scan submit the claim by itself. It does
not, any more: the document control page of v1.4, 18 August 2026, says
"Removed Presign requests". The `/api/biometric/presign` row in section 4.6,
the `presignToken` field in 4.7 and the sample in 9.7 are what is left of it
after the removal, and section 6.3 - which is the part a vendor is required to
implement - describes three claim modes, none of which is triggered by a scan.

So nothing here submits anything. A verify answers a question and changes
nothing at either end.

WHAT IS SENT, WHERE THEIR OWN TWO DESCRIPTIONS DIFFER

Their section 4.2 lists the request fields; their section 9.6 is a working
sample of the same call. They disagree in three places, and in each one this
follows the precedent already set in `nexus_member`, for the same reason: a
required field that is missing is a rejection, and a field their own sample
sends is a field their platform is known to accept.

* **The provider's number.** 4.2 field 7 calls it `practiceNumber`; the sample
  sends `ahfozNumber`. Both are sent, carrying the same number, because they
  are the same number and neither spelling can be the wrong one.

* **The fund.** The sample puts `fundCode` and `funderCode` side by side inside
  `member`. Their live validator refused exactly that on the member lookup -
  NX0001, "provide exactly one of fundCode or funderCode" - so one goes, and
  it is the fund code, for the reason set out in `nexus_member.request`: asked
  with a funder code alone their platform picks a fund of its own choosing.

* **The finger.** 4.5 marks `indicator` required - RIGHT_THUMB through
  LEFT_LITTLE - and their sample omits it. It is sent, because the reader
  knows which finger was asked for and a verify against the wrong finger of
  the right person is a false "not matched" that a pharmacy would read as a
  false card.

THE TEMPLATE LIVES EXACTLY AS LONG AS THE CALL

It arrives from the till, is put in the body, and is never returned, logged or
written down. `gateway.redact` strips it from the audit row; this module keeps
nothing at all. See `schemas.BiometricCapture`.
"""
from __future__ import annotations

from . import nexus

#: Their section 4.6.
VERIFY_PATH = "/api/biometric/verify"

#: The other half of their section 4, from the same table in 4.6 and the
#: sample in 9.5. Spelled with two Ls, which is theirs and not a typo here.
ENROL_PATH = "/api/biometric/enroll"

#: Their section 4.2 field 1.
OPERATION = "BIOMETRIC_VERIFY"
OPERATION_ENROL = "BIOMETRIC_ENROLL"

#: Their 4.1: "A minimum of 6 biometric records is required when enrolling a
#: person", and 5.4 caps the payload at ten. Checked here rather than at the
#: platform because a part-enrolled beneficiary is worse than one nobody
#: tried to enrol: their vault would hold prints that cannot satisfy their
#: own rule, and every later verification would fail for a reason nobody
#: could see from this end.
ENROL_LEAST = 6
ENROL_MOST = 10

#: Their section 4.5 `type`. FIM is minutiae - a template, which is what a
#: reader returns and what is sent. Note that this is NOT the code the CLAIM
#: carries for the same print: a claim says FPI, which is not in this list at
#: all. Two vocabularies for one fingerprint, one question for NH263, and
#: each call follows the document that describes it. See `nexus_claim`.
MINUTIAE = "FIM"

#: Their section 4.5 `biometricStandard`, keyed on what the reader was asked
#: for. SecuGen's WebAPI takes ISO, ANSI or its own SG400 as a template format
#: and returns the format it used; these are the three NH263 name for a
#: fingerprint, which is the one piece of this where the two vendors agree.
STANDARDS = {
    "ISO": "ISO_19794_2",
    "ISO19794": "ISO_19794_2",
    "ISO_19794_2": "ISO_19794_2",
    "ANSI": "ANSI378",
    "ANSI378": "ANSI378",
    "SG400": "SG400",
    "SG": "SG400",
}

#: The default where the reader did not say. ISO is what RX5000 asks SecuGen
#: for - see `frontend/src/reader.ts` - so a blank format means the request
#: went out with the default and came back in it.
DEFAULT_STANDARD = "ISO_19794_2"

#: Their section 4.5 `indicator`, from the finger the dialog asked for.
FINGERS = {
    "right_thumb": "RIGHT_THUMB",
    "right_index": "RIGHT_INDEX",
    "right_middle": "RIGHT_MIDDLE",
    "right_ring": "RIGHT_RING",
    "right_little": "RIGHT_LITTLE",
    "left_thumb": "LEFT_THUMB",
    "left_index": "LEFT_INDEX",
    "left_middle": "LEFT_MIDDLE",
    "left_ring": "LEFT_RING",
    "left_little": "LEFT_LITTLE",
}

#: Their section 4.4 `memberCodeType`.
BY_MEMBER = "MEMBER_NUMBER"
BY_NATIONAL_ID = "NATIONAL_ID"

#: EVERY ANSWER THEIR VAULT HAS GIVEN THIS PRODUCT, and what each one means.
#:
#: Their 4.7 types `message` as free text and documents no values for it, so
#: this is the observed list rather than a published one. It is written down
#: because the alternative is a counter reading their phrasing verbatim, and
#: their phrasing is written for an integrator reading a log, not for somebody
#: standing in front of the person it is about.
#:
#: Matched on a lower-cased fragment, first hit wins, same shape as
#: `nexus.REFUSALS`. Add to it rather than editing a sentence in place: the
#: date beside each one is what makes this a record of their behaviour.
REFUSALS: list[tuple[str, str, str]] = [
    # 21 October 2026, the first BIOMETRIC_VERIFY RX5000 ever sent them.
    ("invalid fingerprint minutiae format", "OUR_FORMAT",
     "The reader's template is not in the format NH263 expect for this fund. "
     "Nothing about the patient is in question; this till's reader is set to "
     "a different template standard. Change it on This Till and scan again."),
    # 21 October 2026, asked about a membership number that does not exist.
    ("member not found", "NO_SUCH_MEMBER",
     "NH263 have no beneficiary under this membership number and dependant "
     "code, so there was no enrolled print to compare with. The number or the "
     "dependant code is what to check, not the finger."),
    ("time zone is a required field", "OUR_REQUEST",
     "NH263 refused the request over a field this till left out, so no print "
     "was compared. This is ours to fix and says nothing about the patient."),
]

#: What they say when they will not say anything.
#:
#: OBSERVED 23 OCTOBER 2026: all three verifies that reached the vault came
#: back as exactly this, with status FAILED, matched false, and every one of
#: their three scores null. Four words, and read literally they were being
#: reported at a counter as "the funder did not match this print to this
#: membership" - which is an accusation about the person holding the card,
#: made on no evidence at all.
#:
#: THEIR SPECIFICATION DOCUMENTS NO VALUES FOR THIS FIELD. v1.4 types
#: `message` as free text and publishes one error table in the whole
#: document, for OAuth. The only phrasing it shows is the success sample's
#: "Biometric verified successfully", and that sample returns all three
#: scores null as well - so a null score is not itself the tell, and this
#: matches on their words.
#:
#: The common causes of a bare refusal, in the order they are likely: the
#: beneficiary has no print in NH263's vault - their 4.1 requires an ENROL of
#: at least six records before any VERIFY, and nothing in this product enrols
#: anybody; the finger sent is not one of the six they hold; or the image was
#: too poor for their extractor. Somebody else's hand is last, not first.
GENERIC = ("biometric verify failed", "verify failed", "failed")


class NotChecked(Exception):
    """They answered, and no print was ever compared.

    OBSERVED 21 OCTOBER 2026: their platform refuses a malformed request
    inside the same response shape it uses for a real answer - status FAILED,
    matched false, and `biometricSignatureResponse` empty. Read as a refusal
    to match, "Time Zone is a required field" becomes "this print is not this
    member's", which is a serious thing to say about a patient on the strength
    of a field WE left out.

    So the empty list is the tell: a vault that got as far as the membership
    says so in that list. Asked about a number that does not exist it answers
    "Verify operation failed: Member not found with package code: First Mutual
    Health and member number: 00000000" - inside the list, because that is an
    answer about the card in somebody's hand and the counter should hear it.
    A field missing from our own request is not, and arrives outside it.
    """

    def __init__(self, said: str, detail: dict | None = None):
        super().__init__(said)
        self.said = said
        self.detail = detail or {}


class NotVerified(Exception):
    """The funder answered and the print is not this member's.

    Not an outage and not a fault: a wrong card, a wrong finger, or somebody
    else's hand on the sensor. It carries what to say to the person holding it.
    """

    def __init__(self, said: str, detail: dict | None = None):
        super().__init__(said)
        self.said = said
        self.detail = detail or {}


class NotEnrolled(Exception):
    """They answered and the beneficiary is not in their vault.

    Kept apart from `NotVerified` because the two say different things about
    a person: a verification that fails is about the hand on the sensor, and
    an enrolment that fails is about the request, the membership or the fund.
    Nobody is accused of anything by an enrolment that did not take.
    """

    def __init__(self, said: str, detail: dict | None = None):
        super().__init__(said)
        self.said = said
        self.detail = detail or {}


#: WHAT THEIR VAULT HAS SAID TO AN ENROLMENT, and what each one means.
#:
#: One entry, because one enrolment has been sent. Their 4.7 documents no
#: values for `message` on this call either, so this grows the same way
#: `REFUSALS` did - by their platform answering and the answer being written
#: down with the date it arrived on.
ENROL_REFUSALS: list[tuple[str, str, str]] = [
    # 25 October 2026, sent as their own 9.5 sample shows it: funderCode
    # alone, no fundCode. Their vault files an enrolment under the fund.
    ("fund with code null not found", "OUR_FUND",
     "NH263 would not file this enrolment because no fund code went with it. "
     "That is this pharmacy's routing to fix - the fund code NH263 know this "
     "scheme by is not recorded against it - and nothing about the member or "
     "their prints is in question."),
    ("member not found", "NO_SUCH_MEMBER",
     "NH263 have no beneficiary under this membership number and dependant "
     "code, so there is nobody to enrol. The number or the dependant code is "
     "what to check."),
    # 2 November 2026, Generation Health USD (GHMA/GENHZW), sent as their 9.5
    # describes it and with the fund code their platform asked for in October:
    # status FAILED, "Enrollment failed: 6 biometrics failed." Six is how many
    # went, so their vault evaluated every record and kept none of them.
    #
    # WHAT IT IS NOT IS A DUPLICATE. This was the second enrolment of the same
    # beneficiary and the obvious reading is that their vault already held the
    # first, but their own register says otherwise: asked about that
    # membership the same minute, their member lookup returned
    # bioEnrolmentStatus null - not true, not false - along with a null
    # enrolmentDescription. So there is no evidence either enrolment was
    # filed, and calling this "already enrolled" would tell a counter the
    # member is covered by a print that nobody can show exists.
    #
    # Their message names no record and no reason, so neither does this one.
    # The two things worth saying are the two that are certain: their vault
    # has nothing of this person, and the prints can be taken again, because
    # nothing was stored at either end.
    ("biometrics failed", "THEIR_VAULT_KEPT_NONE",
     "NH263 would not take any of the fingerprints sent, so this member is "
     "still not enrolled with them and nothing was filed at either end. They "
     "did not say which print they objected to or why. The prints can be "
     "taken again; if they answer the same way a second time it is NH263's "
     "to look at, and the transaction number on this screen is what to quote."),
]


def standard_for(fmt: str) -> str:
    """Which of their standards the reader's own format name means."""
    return STANDARDS.get((fmt or "").strip().upper(), DEFAULT_STANDARD)


def finger_for(finger: str) -> str:
    """Their indicator for the finger this print was taken from."""
    return FINGERS.get((finger or "").strip().lower(), "RIGHT_INDEX")


def request(member: dict, biometric: dict, *, reference: str,
            practice_number: str, fund_code: str, funder_code: str,
            system_identifier: str, auth_key: str,
            test_indicator: str) -> dict:
    """Their section 4.2, with 9.6's spellings where the two differ."""
    template = str(biometric.get("template") or "").strip()
    national_id = str(member.get("national_id") or "").strip()
    number = str(member.get("policy_number") or "").strip()
    by = BY_MEMBER if number else BY_NATIONAL_ID

    # SEE THE MODULE NOTE: exactly one of the two, and it is the fund code.
    identifier = ({"fundCode": fund_code} if str(fund_code or "").strip()
                  else {"funderCode": funder_code})

    return {
        "operation": OPERATION,
        "reference": reference,
        # Their 4.2 fields 3 and 4. A bypass belongs on a CLAIM - it is their
        # section 6.3 mode 2 - and there is no sense in asking the vault to
        # match a print while telling it not to. Sent as N explicitly because
        # the field is read, and absent reads as nothing rather than as no.
        "bypassIndicator": "N",
        "bypassReason": "",
        # 4.3. Nothing in this product knows where a till is, and a location
        # invented from the pharmacy's address would be a coordinate on a
        # claim record that nobody checked. The field is optional; it is left
        # out rather than filled in.
        "member": {
            "numberOfBioRecords": 1,
            "memberCodeType": by,
            "memberCode": number or national_id,
            **identifier,
            # 4.4: compulsory, and "00" is the principal member. A dependant
            # code sent as blank matches the wrong beneficiary on a family
            # policy, which is the one failure here that looks like success.
            "beneficiarySuffix": (str(member.get("dependent_code") or "").strip()
                                  or "00"),
            "biometricPayload": [{
                "type": MINUTIAE,
                "indicator": finger_for(biometric.get("finger")),
                "biometricStandard": standard_for(biometric.get("format")),
                "biometricSignature": template,
            }],
        },
        # Both spellings of the one number. See the module note.
        "practiceNumber": practice_number,
        "ahfozNumber": practice_number,
        "systemIdentifier": system_identifier,
        "authKey": auth_key,
        "countryCode": "ZW",
        # BOTH SPELLINGS OF THE TIME ZONE, for the same reason as the two
        # spellings of the provider's number, and this one is not a guess:
        # their platform answered a request carrying `timeZone` - which is
        # how their section 4.2 field 11 spells it - with "Time Zone is a
        # required field". Their member API takes `timezone`. One of the two
        # is read; sending both costs a line and nothing else.
        "timeZone": "Africa/Harare",
        "timezone": "Africa/Harare",
        "testIndicator": test_indicator,
    }


def enrol_request(member: dict, prints: list, *, reference: str,
                  practice_number: str, fund_code: str, funder_code: str,
                  system_identifier: str, auth_key: str,
                  test_indicator: str) -> dict:
    """Their section 9.5: the verify envelope, with one record per finger.

    WHAT IS DIFFERENT FROM A VERIFICATION, AND IT IS ONLY THREE THINGS. The
    operation, the number of records, and `indicator` on every record - which
    a verification leaves out because the vault is being asked to find the
    finger rather than told which one it is.

    AND THE FUND CODE IS SENT, THOUGH THEIR OWN SAMPLE LEAVES IT OUT. Their
    9.5 carries `funderCode` alone where 9.6 carries both. Sent that way, on
    25 October 2026, their platform answered status FAILED, "Fund with code
    null not found" - so the enrolment reads the same identifier a
    verification does, and it goes through the same line that decides it.

    Enrolment still looks like a fact about a person rather than about a
    benefit, and their vault evidently files it under the fund anyway. Worth
    asking them whether a beneficiary enrolled on one fund is enrolled on the
    others that administrator runs, because the answer decides whether a
    pharmacy has to enrol somebody twice.
    """
    kept = [item for item in (prints or [])
            if str((item or {}).get("template") or "").strip()]
    if len(kept) < ENROL_LEAST:
        raise ValueError(
            f"NH263 require at least {ENROL_LEAST} fingerprints to enrol "
            f"somebody, and {len(kept)} were taken. Take the rest on the "
            f"reader before enrolling.")
    if len(kept) > ENROL_MOST:
        raise ValueError(
            f"NH263 take at most {ENROL_MOST} records in one enrolment, and "
            f"{len(kept)} were offered.")

    # The envelope is the verification's, built by the one function that
    # knows every spelling their platform has refused a request over.
    body = request(member, kept[0], reference=reference,
                   practice_number=practice_number, fund_code=fund_code,
                   funder_code=funder_code,
                   system_identifier=system_identifier, auth_key=auth_key,
                   test_indicator=test_indicator)
    body["operation"] = OPERATION_ENROL
    body["member"]["numberOfBioRecords"] = len(kept)
    body["member"]["biometricPayload"] = [{
        "type": MINUTIAE,
        "indicator": finger_for(item.get("finger")),
        "biometricStandard": standard_for(item.get("format")),
        "biometricSignature": str(item.get("template") or "").strip(),
    } for item in kept]
    return body


def enrol(body: dict, *, timeout: int = nexus.CALL_TIMEOUT) -> dict:
    """Put a beneficiary's prints in their vault. Nothing is kept here.

    A template exists for the length of this request, the same as a
    verification's: `gateway.redact` strips it from the audit row and this
    module writes nothing down. What the pharmacy keeps is that the
    beneficiary was enrolled, and on what day, which is the fact a later
    verification is read against.
    """
    return nexus.call(ENROL_PATH, body, timeout=timeout,
                      answers_for=OPERATION_ENROL)


def read_enrol(reply: dict) -> dict:
    """Whether their vault now holds this beneficiary's prints.

    READ THE OTHER WAY ROUND FROM A VERIFICATION, and deliberately. A
    verification that cannot be read is reported as "not checked", because
    the conservative half of that question is to ask for the print again. An
    enrolment's conservative half is the opposite: a pharmacy told somebody is
    enrolled will never enrol them again, and every claim from then on goes
    out expecting a print the funder has never held. So nothing but their own
    SUCCESS is read as enrolled, and anything else - a status they have not
    used before, a reply this software cannot make sense of - is a refusal
    with their words carried verbatim for whoever has to ask them about it.

    NO SUCCESSFUL ENROLMENT HAS BEEN SEEN FROM THEM YET. Their 9.5 publishes
    the request and no response, and the one enrolment this product has sent
    came back FAILED on a missing fund code. The status and the message are
    where their answer is, and both are kept.
    """
    data = reply.get("data") if isinstance(reply.get("data"), dict) else reply
    data = data or {}
    member = data.get("member") if isinstance(data.get("member"), dict) else {}
    records = member.get("biometricSignatureResponse")
    records = records if isinstance(records, list) else []

    first = records[0] if records and isinstance(records[0], dict) else {}
    status = str(data.get("status") or "").strip().upper()
    # THEIRS ON THE CALL FIRST, then the one on the record. A refusal of the
    # whole enrolment - the missing fund code - arrives on the call, and a
    # complaint about one print would arrive on the record.
    said = (str(data.get("message") or "").strip()
            or str(first.get("message") or "").strip())
    out = {
        "enrolled": status == "SUCCESS",
        # HOW MANY THEY SAY THEY TOOK, which is not necessarily how many were
        # sent: a vault that kept four of six has not satisfied their own 4.1
        # and the counter is owed the number rather than a tick.
        "records": len(records) or int(member.get("numberOfBioRecords") or 0),
        "status": status or "UNKNOWN",
        "reference": str(data.get("reference") or "").strip(),
        "their_message": said,
        "their_status": status,
        "said": said,
    }
    if out["enrolled"]:
        out["said"] = (
            said or "NH263 have filed this member's fingerprints. From now on "
                    "their claims carry a print rather than a bypass.")
        return out

    low = said.lower()
    for fragment, code, sentence in ENROL_REFUSALS:
        if fragment in low:
            out["code"] = code
            out["said"] = sentence
            raise NotEnrolled(sentence, out)

    out["said"] = said or (
        "NH263 did not file this enrolment and gave no reason for it. The "
        "prints were taken and nothing was stored at either end, so this can "
        "be tried again; if it answers the same way twice it is theirs to "
        "look at.")
    raise NotEnrolled(out["said"], out)


def ask(body: dict, *, timeout: int = nexus.CALL_TIMEOUT) -> dict:
    # THEIR "NO" ARRIVES AT A REFUSING STATUS. Asked about a membership
    # number that does not exist, their platform answers with the whole of
    # their section 4.7 - operation, status FAILED, matched false - behind an
    # HTTP status that reads as "the request was bad". The request was fine;
    # the answer is no. See `nexus._their_answer`.
    return nexus.call(VERIFY_PATH, body, timeout=timeout,
                      answers_for=OPERATION)


def _score(raw) -> float | None:
    """One of their three scores, which arrive as strings, numbers or null.

    Their 4.8 types all three as S 10 and their own sample returns null for
    every one of them, so a score is reported where there is one and never
    invented where there is not.
    """
    if raw in (None, ""):
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    return value if 0.0 <= value <= 1.0 else None


def read(reply: dict) -> dict:
    """What the funder said about the print, in words a counter can act on.

    Raises `NotVerified` where the vault answered and the print is not this
    member's, because that is a different thing from the call having failed:
    the funder is reachable, the membership is real, and the hand on the
    sensor is not the one on the card.
    """
    data = reply.get("data") if isinstance(reply.get("data"), dict) else reply
    data = data or {}
    member = data.get("member") if isinstance(data.get("member"), dict) else {}
    signatures = member.get("biometricSignatureResponse")
    first = signatures[0] if isinstance(signatures, list) and signatures else {}
    if not isinstance(first, dict):
        first = {}

    status = str(data.get("status") or "").strip().upper()
    matched = data.get("matched")
    scores = {
        "match_score": _score(first.get("matchScore")),
        "quality_score": _score(first.get("qualityScore")),
        "liveness": _score(first.get("livenessProb")),
    }
    # THEIR TWO ANSWERS, AND WHAT TO DO WHEN THEY DISAGREE. `status` is the
    # call's outcome and `matched` is the question's. A SUCCESS with matched
    # false is a call that worked and a print that is not theirs; a FAILED
    # with matched true is not something they document, and is read as the
    # conservative half - not matched - because a till must not hand over
    # medicine on an answer nobody can explain.
    ok = status == "SUCCESS" and matched is True

    said = (str(first.get("message") or "").strip()
            or str(data.get("message") or "").strip())
    out = {
        "matched": ok,
        "status": status or "UNKNOWN",
        **scores,
        "reference": str(data.get("reference") or "").strip(),
        # THEIRS, WORD FOR WORD, KEPT SEPARATELY FROM OURS. What a counter
        # reads is written here; what they actually sent is what anybody
        # debugging this needs, and the two were one field - so improving the
        # sentence destroyed the evidence it was written from.
        "their_message": said,
        "their_status": status,
        "said": said,
    }
    if ok:
        out["said"] = said or "The funder matched this print to this member."
        return out

    # NOTHING WAS COMPARED, SO NOTHING WAS DECIDED ABOUT THIS PERSON. See
    # NotChecked: their request validation refuses in the same shape as their
    # vault, and only the vault fills this list in.
    unchecked = not isinstance(signatures, list) or not signatures

    # THEIR PHRASE, WHERE IT IS ONE WE KNOW. See REFUSALS.
    low = said.lower()
    for fragment, code, sentence in REFUSALS:
        if fragment in low:
            out["code"] = code
            out["said"] = sentence
            if unchecked or code in ("OUR_FORMAT", "OUR_REQUEST"):
                raise NotChecked(sentence, out)
            raise NotVerified(sentence, out)

    if unchecked:
        raise NotChecked(
            said or "The funder answered without checking the print.", out)

    # A REFUSAL WITH NO NUMBER BEHIND IT IS NOT EVIDENCE ABOUT A PATIENT.
    #
    # See GENERIC. Their four words plus three null scores were being read out
    # as "the funder did not match this print to this membership", which names
    # the person holding the card as the problem on the strength of nothing.
    # Where they give a score, they compared something and the sentence can
    # say so; where they give none, this says what they said and what actually
    # produces it, in the order those are likely.
    nothing_said = (not said) or low.strip(" .") in GENERIC
    if nothing_said and scores["match_score"] is None:
        out["generic"] = True
        out["said"] = (
            "NH263 refused this print without saying why - their whole answer "
            "was \"" + (said or "no message") + "\", with no match score. That "
            "is usually a member with no fingerprint enrolled with them, or a "
            "different finger from the one they hold. It is not a finding "
            "about this patient, and the claim can still go with the funder's "
            "own bypass.")
        raise NotVerified(out["said"], out)

    out["said"] = said or (
        "The funder compared this print and did not match it to this "
        "membership. Check the card is this person's, and try the finger "
        "they enrolled.")
    raise NotVerified(out["said"], out)
