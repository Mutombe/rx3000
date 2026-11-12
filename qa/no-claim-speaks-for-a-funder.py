"""Nothing says a funder decided something a funder was never asked.

A claim raised for a scheme with no fund behind it is worked out in this
software. That is a legitimate arrangement - most schemes in Zimbabwe are not
on NH263 and are claimed on a batch - and it stops being legitimate the moment
the record pretends somebody else made the decision.

Three things were pretending.

  THE SENTENCE. `_adjudicate` wrote "Approved in full by Cimas (CIM)" and
  "Partially approved by Cimas" onto claims no funder had been shown. That
  sentence is read back weeks later, printed, and quoted to a patient: it is a
  statement about a third party that the third party never made.

  THE STATUS. A scheme pointed at a fund that still would not carry the claim
  was filed as approved - money a funder owed, on a claim no funder had heard
  of, and nothing downstream collects it because the batch list leaves out
  real-time schemes precisely because they are meant to have gone already.

  THE BOOKS. `claim_receivables` counted every claim that was not reversed, so
  the ledger carried claims nobody had been asked for as debt, and a pharmacy
  chasing them is telephoning a funder about a claim they were never sent.

And one rule about wording, which is not pedantry: no sentence a pharmacist or
a patient reads may blame this software. It costs the pharmacy confidence in
the product in front of its own customers and tells them nothing they can act
on. What happened and what to do about it, every time; the diagnosis belongs
in the error detail and in the switch log.

Run:  python qa/no-claim-speaks-for-a-funder.py
"""
from __future__ import annotations

import io
import os
import pathlib
import sys

SCRATCH = pathlib.Path(os.environ.get("SCRATCH", ".")) / "claim-truth.sqlite"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.database import Base, SessionLocal, engine        # noqa: E402
from app import branch_scope, models, tenancy              # noqa: E402
from app.services import claims_engine                     # noqa: E402

ENGINE = ROOT / "backend" / "app" / "services" / "claims_engine.py"
SWITCH = ROOT / "backend" / "app" / "services" / "claim_switch.py"
BOOKS = ROOT / "backend" / "app" / "services" / "claim_receivables.py"

#: Files whose strings a pharmacist or a patient reads.
READ_AT_A_COUNTER = [ENGINE, SWITCH, BOOKS,
                     ROOT / "backend" / "app" / "services" / "claim_capture.py",
                     ROOT / "backend" / "app" / "services" / "claim_trail.py"]

#: Wording that blames the product to the person using it.
SELF_BLAME = ("fault in this software", "fault in our software",
              "a bug in this software", "the system's own making",
              "our software failed", "this software failed")


def read(path) -> str:
    return io.open(path, encoding="utf-8").read()


def claim_message_body(src: str) -> str:
    """Only the lines that build `response_message`, lowercased.

    The notes in these files quote the wording they replaced, on purpose, so a
    plain search over the file finds the history as well as the code. This
    looks at the sentences actually assembled.
    """
    out = []
    keep = False
    for line in src.splitlines():
        if "response_message" in line:
            keep = True
        if keep:
            out.append(line)
        if keep and line.rstrip().endswith(")") and "=" not in line:
            keep = False
    return "\n".join(out).lower()


def session():
    db = SessionLocal()
    tenancy.stamp(db)
    branch_scope.stamp(db)
    return db


Base.metadata.create_all(engine)
failures = []


def check(condition, message):
    print(f"  {'ok  ' if condition else 'FAIL'} {message}")
    if not condition:
        failures.append(message)


# ---------------------------------------------------------------------------
print("\n1. the sentence on a claim nobody was asked about\n")

with tenancy.unscoped(), branch_scope.every_branch():
    db = session()
    scheme = models.MedicalAid(name="Cimas Usd Manual", scheme_code="CIMAS",
                               currency_code="USD", active=True,
                               levy_fixed=0.0, levy_percent=0.0)
    db.add(scheme)
    db.flush()
    patient = models.Patient(first_name="Tendai", last_name="Moyo",
                             medical_aid_id=scheme.id,
                             medical_aid_number="14305110")
    db.add(patient)
    db.flush()
    sale = models.Sale(sale_number="CX-1", total=100.0, status="paid",
                       currency_code="USD")
    db.add(sale)
    db.flush()
    claim = models.Claim(claim_number="CLM-1", sale_id=sale.id,
                         patient_id=patient.id, medical_aid_id=scheme.id,
                         amount_claimed=100.0, currency_code="USD")
    db.add(claim)
    db.flush()

    claims_engine._not_sent(claim, sale, patient)
    said = claim.response_message
    print(f"        {said}")

    check("approved by" not in said.lower() and "approved in full by" not in said.lower(),
          "no claim says the scheme approved it")
    check("not settled" in said.lower(),
          "and it says plainly that nothing was settled")
    check("no funder has answered" in said.lower(),
          "and that no funder has answered")
    check(scheme.name in said,
          "the scheme is still named, so the claim is still readable")

    # A SCHEME WITH NO RECORDED TERMS GETS NO FIGURE AT ALL.
    check("no terms are recorded" in said.lower(),
          "a scheme with no terms on file says so")

    # AND THE MONEY, WHICH IS THE PART THAT WAS NOT A WORDING PROBLEM.
    #
    # This scheme carries no levy, so the old house rule covered the medicine
    # in full: `amount_approved` came out at the whole 100.00, `patient_liable`
    # at nothing, the claim was filed `approved`, and the sale completed with
    # nothing taken at the till - for a claim that could not be sent to
    # anybody. Eight of them at CareXpress by 24 October 2026, 381.89 of stock
    # against a promise no funder had made, 320.00 of it on one dispensing.
    check(claim.amount_approved == 0.0,
          f"a claim nobody was asked approved {claim.amount_approved:.2f}")
    check(abs(claim.patient_liable - sale.total) < 0.005,
          f"the patient was left owing {claim.patient_liable:.2f} of "
          f"{sale.total:.2f} on a claim that cannot be sent")
    db.close()

# ---------------------------------------------------------------------------
print("\n2. and the old wording cannot come back\n")

src = read(ENGINE)
# THE CODE, NOT THE PROSE. The note above `_adjudicate` quotes the old
# sentences so the next reader knows what was wrong with them, so this looks
# for the interpolation that would put a scheme's name after "approved by" -
# which only a format string does.
check('f"Approved in full by {' not in src,
      "the engine no longer writes 'Approved in full by <scheme>'")
check('f"Partially approved by {' not in src,
      "nor 'Partially approved by <scheme>'")
check("approved by" not in claim_message_body(src),
      "and no other sentence it builds says a scheme approved anything")
check('claim.status = "deferred"' in src,
      "a claim somebody meant to send is held rather than filed as settled")
check("meant_to_go" in src and "meant_to_go" in read(SWITCH),
      "and the two sides agree on what 'meant to send' means")

# ---------------------------------------------------------------------------
print("\n3. the books leave out what nobody has been asked for\n")

books = read(BOOKS)
check("claim_switch.readiness" in books,
      "the ledger asks the counter's own code which schemes reach a funder")
check('"never_sent"' in books,
      "and carries what was never put to anybody as its own figure")
check("capture_transaction_id" in books,
      "a claim that did reach a switch is still counted as the debt it is")
check("never_sent" in read(ROOT / "frontend" / "src" / "pages"
                          / "ClaimReceivables.tsx"),
      "the screen knows about it too")

# ---------------------------------------------------------------------------
print("\n4. nothing a pharmacist reads blames the product\n")

for path in READ_AT_A_COUNTER:
    body = read(path).lower()
    found = [phrase for phrase in SELF_BLAME if phrase in body]
    check(not found,
          f"{path.name} says nothing like {found[0]!r}" if found
          else f"{path.name} blames the product to nobody")

# ---------------------------------------------------------------------------
print("\n5. a rehearsal is tagged as one, and stays tagged\n")

MODELS = read(ROOT / "backend" / "app" / "models.py")
check(MODELS.count("filed_as_test = Column(Boolean, default=True)") == 2,
      "the claim and the call each carry it, defaulting to a rehearsal")
check('"filed_as_test": "BOOLEAN DEFAULT 1"' in read(ROOT / "backend" / "app"
                                                     / "migrate.py"),
      "and an install that predates the column gains it, set to a rehearsal")
check("filed_as_test=not nexus.live_claims()" in read(ROOT / "backend" / "app"
                                                      / "services" / "gateway.py"),
      "every call records which it was as it is written")
check("claim.filed_as_test = not nexus.live_claims()" in read(SWITCH),
      "and the claim is tagged before the call goes, not after it answers")

for path, what in (
        (ROOT / "backend" / "app" / "services" / "claim_capture.py",
         "the capture result"),
        (ROOT / "backend" / "app" / "services" / "capture_print.py",
         "the printed copy"),
        (ROOT / "frontend" / "src" / "components" / "ClaimCapture.tsx",
         "the capture screen"),
        (ROOT / "frontend" / "src" / "components" / "FunderCalls.tsx",
         "the list of calls"),
        (ROOT / "backend" / "app" / "routers" / "gateway_router.py",
         "the switch log")):
    check("filed_as_test" in read(path), f"{what} says which it was")

check("files_for_real" in read(ROOT / "frontend" / "src" / "pages"
                               / "ClaimsRouting.tsx"),
      "and one screen says which the pharmacy is doing right now")

# AND WHICH OF THEIR TWO SERVICES ANSWERED, because the indicator alone
# cannot distinguish the only combination that loses money quietly.
#
# Rehearsal with the flag on refuses every claim in NH263's own words, so it
# announces itself. Production with the flag off does not: a real funder
# accepts the claim, numbers it, files it as a test and pays none of them, and
# every screen reads exactly as it does on a claim that will be paid. The host
# is the only thing that tells those apart, so it is on the payload and it is
# said out loud on the one screen that makes the claim.
NEXUS_SRC = read(ROOT / "backend" / "app" / "services" / "nexus.py")
ROUTING = read(ROOT / "frontend" / "src" / "pages" / "ClaimsRouting.tsx")
check("def estate()" in NEXUS_SRC,
      "the server can say which of NH263's services it is talking to")
check('"estate": nexus.estate()' in read(ROOT / "backend" / "app" / "routers"
                                         / "gateway_router.py"),
      "and it says so on the switch status")
check("{data.estate}" in ROUTING,
      "the screen names that service rather than leaving it to be assumed")
check("estate_is_rehearsal === false" in ROUTING,
      "a real funder being sent claims marked as tests is named as that")
check("estate_is_rehearsal === true" in ROUTING,
      "and so is a live claim pointed at the service that invents its people")

# AND THE HALF-MOVED SETTING, which is the same fault a step earlier. Their
# identity service and their API are different hosts, so going live is two
# variables; moving one of them makes every call a 401, and a 401 is also
# what a locked account and a changed password look like.
check("def halves_agree()" in NEXUS_SRC,
      "signing in on one of their estates and claiming on the other is caught")
check("if not halves_agree():" in NEXUS_SRC,
      "and it is caught before the password is spent on it")
check("NEXUS_TOKEN_URL and NEXUS_API_BASE" in NEXUS_SRC,
      "naming both settings, since the fault is that they disagree")

# ---------------------------------------------------------------------------
print("\n6. one screen, one story\n")

# THE COUNTER CONTRADICTED ITSELF IN FOUR PLACES AT ONCE. On a scheme with no
# fund behind it, the bill read "First Mutual Health pays $2.44" immediately
# above "This claim will not reach a funder"; the hover on that same figure
# said it was what the scheme "is asked for"; the prints line said the claim
# "goes to First Mutual Health"; and the same sixty-word reason was printed
# twice, once on the fingerprint row and once on the warning, with a patient
# waiting. The figures are right - they are what the scheme's terms carry, and
# they decide what the patient pays - so none of this is about the arithmetic.
# It is about who is named as the payer of a claim nobody will ever see.
DISPENSE = read(ROOT / "frontend" / "src" / "pages" / "Dispense.tsx")

check(DISPENSE.count("will_reach_funder === false") >= 4,
      "the bill, the hover, the prints line and the warning all ask first")
check('? "Worked out here"' in DISPENSE,
      "the bill stops naming the scheme as the payer")
check("because no funder will see this claim" in DISPENSE,
      "the prints line says where the copy is really going")
check("What this pharmacy worked out, line by line." in DISPENSE,
      "and the hover on the figure says whose working it is")
# STRONGER THAN IT WAS. The row no longer carries the reason inline at all:
# it says what became of the print in one line, and where its reason differs
# from the bill's - the only case where this row is the sole place it appears
# - the words hang off a mark rather than wrapping the dialog.
check("printCheck.said !== split?.routing_said" in DISPENSE,
      "the reason is said once on a screen, not twice")
check("data-tip={printCheck.said}" in DISPENSE,
      "and where the row must carry its own, it is one hover, not three lines")

# ---------------------------------------------------------------------------
print("\n7. a refused print is not a finding about a patient\n")

# WHAT THEIR VAULT ACTUALLY SAYS, AND WHAT IT WAS BEING TURNED INTO.
#
# All three BIOMETRIC_VERIFY calls that have reached NH263's vault from this
# pharmacy came back with the four words "Biometric VERIFY Failed", status
# FAILED, and all three of their scores null. That was being read out at a
# counter as "the funder did not match this print to this membership" - which
# names the person holding the card as the problem on the strength of nothing
# at all, and is the same fault as the rest of this file in a different place.
#
# So: their phrase is kept verbatim for whoever debugs it, the sentence a
# counter reads is ours, and a refusal with no score behind it does not get to
# say whose hand was on the sensor.
BIO = read(ROOT / "backend" / "app" / "services" / "nexus_biometric.py")

check("REFUSALS" in BIO and "GENERIC" in BIO,
      "what their vault has answered is written down rather than remembered")
check('"their_message"' in BIO and '"their_status"' in BIO,
      "their words are kept apart from ours, so improving one keeps the other")
check('out["generic"] = True' in BIO,
      "a refusal that says nothing is marked as saying nothing")
check("It is not a finding " in BIO,
      "and the sentence says so, rather than naming the patient")
check('scores["match_score"] is None' in BIO,
      "a score is what separates a comparison from a refusal")

VERIFY = read(ROOT / "backend" / "app" / "routers" / "claiming_router.py")
check('theirs.get("generic")' in VERIFY,
      "the counter asks the one question that usually explains it")
check("bioEnrolmentStatus" in read(ROOT / "backend" / "app" / "services"
                                   / "nexus_member.py"),
      "which their own member lookup answers")
check('"said": said, **theirs' in VERIFY,
      "and the switch log keeps their answer, not a paraphrase of it")

GATE = read(ROOT / "backend" / "app" / "services" / "gateway.py")
check(GATE.count("body=exc.detail") >= 2,
      "nothing of theirs is dropped on the way through the gateway")

# ---------------------------------------------------------------------------
# 8. AN UNKNOWN MEMBERSHIP SAYS SO, IN WHICHEVER WORDS THEY USED
#
# Their administrators phrase the same answer four ways, and three of them
# used to miss the membership sentence and reach a generic refusal instead:
# "Member with number ... not found", "Entity does not exist" (all seven
# Generation Health funds), and "No beneficary(ies) found for lookup criteria"
# - their spelling. A dispenser reading "Nexus refused this request" has no
# field to go and look at, which is the whole purpose of the sentence.
#
# The wordings are exercised through the real table rather than matched in the
# source, because what matters is the code a counter ends up with.
print()
print("8. an unknown membership says so, in whichever words they used")
import importlib                                                   # noqa: E402
nexus_mod = importlib.import_module("app.services.nexus")
THEIR_WORDINGS = (
    "Member with number 14305110 and suffix 00 not found",
    "Entity does not exist",
    "No beneficary(ies) found for lookup criteria",
    "member not found",
)
for wording in THEIR_WORDINGS:
    answered = nexus_mod._by_their_words(
        {"description": wording, "code": "", "type": "R"})
    check(answered.code == "MEMBER_NOT_COVERED"
          and "no beneficiary on that membership" in answered.detail,
          f"{wording[:38]!r} sends a dispenser to the card")
# AND THE ONE THAT REALLY IS THE FUND CODE STILL DOES NOT, because a fragment
# added carelessly above it would swallow this one and send every pharmacist to
# re-read a card that is correct.
fund_code = nexus_mod._by_their_words(
    {"description": "Fund with code NOTAFUND not found", "code": "",
     "type": "R"})
check(fund_code.code == "VALIDATION_FAILED"
      and "fund code" in fund_code.detail,
      "while a fund code that does not exist still says so")

# A LOOKUP THAT FOUND NOBODY SAYS WHICH SERVICE ANSWERED, where their reply
# stamps itself as the rehearsal one. Measured 24 October 2026: it recognised
# 23 of 55 memberships, so without this a dispenser is sent to re-read a card
# that is correct, on a membership that is live.
MEMBER = read(ROOT / "backend" / "app" / "services" / "nexus_member.py")
check('"test environment" in said_by_them.lower()' in MEMBER,
      "and a rehearsal answer is told apart from a real one")
check("rehearsal service" in MEMBER,
      "so the sentence names the service rather than the card alone")

# ---------------------------------------------------------------------------
print()
print("9. the badge on the claim result reads the same fact as the sentence")
print()

# THE WORD ABOVE THE EXPLANATION WAS STILL THE FUNDER'S. Everything in section
# 1 fixed what the claim SAYS; the capture console went on heading it with a
# status word chosen from `claim.status` alone. So a claim for a scheme with
# no fund code came up as "Accepted", in the ok green, with "Transaction: None
# recorded" beside it and "This claim was answered in this pharmacy and no
# funder has seen it" three lines below. Reported from the dispensary on 24
# October 2026, by somebody who read the badge and believed the claim had been
# accepted by Generation Health.
#
# The component already had `from_the_funder` and was already using it to draw
# that very sentence, the table head and the test tag. The badge was the one
# place that did not ask.
CAPTURE = read(ROOT / "frontend" / "src" / "components" / "ClaimCapture.tsx")

check("if (!c.from_the_funder) {" in CAPTURE,
      "the badge asks whether a funder answered before it picks a word")
check('word: "Nobody was asked"' in CAPTURE,
      "an approval nobody was asked for is not headed Accepted")
# THE CODE, NOT THE PROSE, as in section 2: the note above `standing` quotes
# the words it used to return so the next reader knows what was wrong with
# them. Only `word:` puts one in the badge.
check('word: "Settled here"' not in CAPTURE
      and 'word: "Part settled here"' not in CAPTURE,
      "and it does not claim the pharmacy settled it either, which it cannot")
check('word: "Refused here"' in CAPTURE,
      "a refusal raised here is not dressed as the funder's refusal")
check("is-ours" in CAPTURE and ".cap.is-ours" in read(
          ROOT / "frontend" / "src" / "styles.css"),
      "and it does not wear the green that means somebody agreed to pay")

# AND THE FIGURE UNDER IT IS NOT HEADED WITH THE SCHEME'S NAME EITHER.
#
# The badge and the sentence both told the truth and the money row went on
# saying "Generation Health pays USD1.28" on a claim the same panel had just
# said was never sent. Reported from the dispensary, 24 October 2026.
check('label={capture.from_the_funder' in CAPTURE,
      "the money row asks whether a funder answered before naming a payer")
check(': "To claim"' in CAPTURE,
      "and an unsent claim says what will be claimed, not who is paying")

# ---------------------------------------------------------------------------
print()
print("10. and it says it on one line, because the modal has room for one")
print()

# A TRUE SENTENCE STILL HAS TO FIT. The routing note is four sentences, and it
# was drawn in full inside the pay-and-dispense modal, where every other row is
# a single line. It wrapped to five, pushed the prints section under the fold
# and moved the dispense button down the screen while it was being read. The
# rule for this panel, given twice from the dispensary, is that nothing in it
# takes two lines and anything that tries is truncated.
#
# Nothing is shortened and nothing is withheld: the whole of the sentence is
# the hover. Only the first line is given room.
check("is-warn is-oneline" in DISPENSE,
      "the routing note is drawn on one line")
check(DISPENSE.count("is-warn is-oneline") >= 2,
      "and so is the cover note beside it, which is just as long")
check('title={"This claim will not reach a funder. "' in DISPENSE,
      "the whole sentence is still there, on the hover")
check("text-overflow: ellipsis" in read(ROOT / "frontend" / "src" / "styles.css")
      .split(".fin-note.is-oneline > span")[-1][:200],
      "and a line too long for the panel ends in an ellipsis, not a wrap")

# ---------------------------------------------------------------------------
print()
if failures:
    print(f"{len(failures)} thing(s) a claim still says that is not true:")
    for f in failures:
        print(f"  - {f}")
    raise SystemExit(1)
print("a claim says who decided it, and no funder is quoted unasked")
