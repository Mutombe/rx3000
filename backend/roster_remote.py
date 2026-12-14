"""Whose card is on whose record, asked of the funders themselves. READ ONLY.

Same contract as `funds_remote.py`: the target comes from `SEED_TARGET_URL` in
backend/.env, read before `app.config` is imported, and credentials come from
the environment and are never printed.

WHAT THIS IS FOR

A dependant code identifies one beneficiary on a policy, and NH263 do not
refuse a code that belongs to a different beneficiary on that same policy.
They answer it - truthfully, about whoever holds it. So a membership that is
live comes back "off benefit" because the code on file is the husband's, and a
membership that was never this patient's comes back "terminated" because the
number belongs to somebody else entirely.

Those two look identical on the screen and they are not the same problem. One
is fixable from the funder's own answer, with nothing to ask anybody. The
other needs the card in the patient's hand. This sorts them.

Every patient imported into this installation carries dependant code 00, which
is the importer's default and not a code NH263 use for a principal - they
number the principal 01 - so the first bucket is expected to be the large one.

WHAT IT ASKS, AND WHAT IT DOES NOT WRITE

One member lookup per patient, sent with the ADMINISTRATOR'S code and no fund
code, which is what makes their platform resolve the member itself. The reply
carries the whole policy: their dictionary makes `dependants` a required field
on every response, so the roster costs no extra call.

Nothing is written. No gateway row, no claim, no patient. Run with --apply it
writes the corrected dependant code for the patients whose own name is on the
policy at exactly one other suffix, and nothing else, ever - a membership that
is not this patient's is never guessed at, because the only honest answer
there is the card.

    python roster_remote.py                   # CareXpress, the working set
    python roster_remote.py --all             # every insured patient
    python roster_remote.py --patients 10580 1782
    python roster_remote.py --apply           # and fix the unambiguous codes

THE ESTATE MATTERS MORE THAN ANY OF THIS. Run against NH263's rehearsal
service, "unknown here" means only that their sample does not hold the
membership: on 24 October 2026 it recognised 23 of 55 memberships asked of
their own fund. Those rows are not findings and are reported separately so
nobody mistakes them for one. The sweep is worth running again, whole, once
the pharmacy is pointed at production.
"""
from __future__ import annotations

import argparse
import csv
import datetime
import io
import os
import pathlib
import re
import sys


def _target() -> str:
    env = pathlib.Path(__file__).with_name(".env")
    if not env.exists():
        sys.exit("backend/.env not found; nothing to read the target from.")
    for line in env.read_text(encoding="utf-8").splitlines():
        if line.startswith("SEED_TARGET_URL="):
            url = line.split("=", 1)[1].strip()
            if url:
                return url
    sys.exit("SEED_TARGET_URL is not set in backend/.env.")


os.environ["DATABASE_URL"] = _target()
os.environ.setdefault("DB_CONNECT_TIMEOUT", "45")

parser = argparse.ArgumentParser()
parser.add_argument("pharmacy", nargs="?", type=int, default=5)
parser.add_argument("--all", action="store_true",
                    help="every insured patient, not just the working set")
parser.add_argument("--patients", nargs="*", type=int, default=None,
                    help="only these patient ids")
parser.add_argument("--limit", type=int, default=0,
                    help="stop after this many lookups")
parser.add_argument("--apply", action="store_true",
                    help="write the dependant codes that have nothing left "
                         "to decide")
parser.add_argument("--csv", default="",
                    help="write the whole result to this file as well")
args = parser.parse_args()
PHARMACY = args.pharmacy

#: This pharmacy's AHFoZ number. A lookup sent under another pharmacy's number
#: is answered "provider not launched" by every fund, so this is read from the
#: company profile for the pharmacy being swept and only falls back to the
#: environment. See `a-probe-must-run-scoped`.
PRACTICE_FALLBACK = os.environ.get("AHFOZ_NUMBER", "270822")

_CREDS = os.environ.get("NEXUS_ENV_FILE",
                        "C:/Users/PC/Desktop/render-env-rx5000.txt")
if pathlib.Path(_CREDS).exists():
    raw = io.open(_CREDS, encoding="utf-8", errors="replace").read()
    for match in re.finditer(r'(?m)^\s*([A-Z0-9_]+)\s*=\s*(.*?)\s*$', raw):
        name, value = match.group(1), match.group(2).strip().strip('"').strip("'")
        if name.startswith("NEXUS") and value and not os.environ.get(name):
            os.environ[name] = value
os.environ.setdefault("NEXUS_SOFTWARE_IDENTIFIER", "RX5000")
#: A QUESTION, NEVER A FILING - BUT THAT IS NOT THE SAME SWITCH.
#
# This set `NEXUS_LIVE_CLAIMS=0` to mean "ask, do not file", and that flag also
# decides the test indicator: 0 sends Y. **Production rejects Y outright**, so
# this probe could not reach production at all - it asked, was refused, and
# printed "the service answering has never heard of it", which reads as a
# verdict about the card. Its own closing line says to run it again once the
# pharmacy is on the production estate; we have been since 12 November and it
# still could not be.
#
# It asks member lookups and nothing else - no claim is built anywhere in this
# file - so the indicator follows whatever the pack says, and the pack for
# production says N. Set it yourself to override.
os.environ.setdefault("NEXUS_LIVE_CLAIMS", "0")

from sqlalchemy import or_                                    # noqa: E402
from app import nexus_funders                                 # noqa: E402
from app.database import SessionLocal, job_session            # noqa: E402
from app import models as m                                   # noqa: E402
from app.services import (claim_switch, fund_discovery,        # noqa: E402
                          member_standing, nexus, nexus_member)
from app.tenancy import set_current_pharmacy, unscoped        # noqa: E402

print(f"target: {os.environ['DATABASE_URL'].split('@')[-1].split('/')[0]}")
print(f"pharmacy {PHARMACY} · test indicator {nexus.test_indicator()} · "
      f"register {nexus_funders.PUBLISHED}")

creds = nexus.Credentials()
try:
    creds.require(nexus.Credentials.FOR_LOOKUP)
except nexus.NexusError as exc:
    sys.exit(f"The switch cannot be asked: {exc.detail}")

# EVERYTHING OUT OF THE DATABASE FIRST, AND THEN THE TELEPHONE.
#
# A lookup takes up to forty-five seconds and the pooler closes a connection
# that sits idle through a few hundred of them. The reading is seconds; the
# asking is long. So they are separated, exactly as `funds_remote` separates
# them and for the same reason.
db = SessionLocal()
with unscoped():
    # THE SAME READER THE CLAIM USES, asked by pharmacy. A second reading
    # of "which pharmacy is this" is how a probe ends up quoting another
    # pharmacy's number and hearing "provider not launched" from every fund.
    PRACTICE = ((claim_switch.provider_at(db, pharmacy_id=PHARMACY)
                 .get("ahfoz_number") or "").strip() or PRACTICE_FALLBACK)

    rows = (db.query(m.Patient)
            .filter(m.Patient.pharmacy_id == PHARMACY,
                    m.Patient.medical_aid_id.isnot(None),
                    m.Patient.medical_aid_number != ""))
    if args.patients:
        rows = rows.filter(m.Patient.id.in_(args.patients))
    elif not args.all:
        # THE WORKING SET: the patients this pharmacy has actually transacted
        # on or already asked about. Sweeping all 3,918 against a rehearsal
        # service produces a list that has to be thrown away and run again,
        # and 3,918 lookups is not a question, it is a load test.
        asked = {p.id for p in db.query(m.Patient.id)
                 .filter(m.Patient.pharmacy_id == PHARMACY,
                         m.Patient.biometric_enrolment != "").all()}
        traded = {r[0] for r in db.query(m.Sale.patient_id)
                  .filter(m.Sale.pharmacy_id == PHARMACY,
                          m.Sale.patient_id.isnot(None)).distinct().all()}
        traded |= {r[0] for r in db.query(m.Claim.patient_id)
                   .filter(m.Claim.patient_id.isnot(None)).distinct().all()}
        keep = asked | traded
        rows = rows.filter(m.Patient.id.in_(keep or {0}))

    schemes = {s.id: s for s in db.query(m.MedicalAid).all()}
    work = []
    for p in rows.order_by(m.Patient.id).all():
        scheme = schemes.get(p.medical_aid_id)
        work.append({
            "id": p.id,
            "first_name": (p.first_name or "").strip(),
            "last_name": (p.last_name or "").strip(),
            "number": (p.medical_aid_number or "").strip(),
            "suffix": (p.dependent_code or "").strip(),
            "scheme": scheme,
            "scheme_name": (getattr(scheme, "name", "") or "").strip(),
        })
db.close()

if args.limit:
    work = work[:args.limit]

print(f"practice {PRACTICE} · {len(work)} patient(s) to ask about"
      + ("  (--apply: unambiguous codes will be written)" if args.apply
         else "  (report only)") + "\n")

#: The buckets, in the order a person would act on them.
FIXABLE = "the code is wrong and the policy names them"
NOT_THEIRS = "this membership is not this patient's"
CONFIRMED = "confirmed, in force"
NOT_IN_FORCE = "theirs, and not in force"
UNKNOWN = "the service answering has never heard of it"
CANNOT = "nothing to ask with"
found: dict[str, list] = {k: [] for k in
                          (FIXABLE, NOT_THEIRS, CONFIRMED, NOT_IN_FORCE,
                           UNKNOWN, CANNOT)}


class Them:
    """A patient, in the shape `_which_of_them` compares against."""

    def __init__(self, row):
        self.first_name = row["first_name"]
        self.last_name = row["last_name"]
        self.date_of_birth = None


def ask(code: str, row: dict, suffix: str) -> dict:
    """One lookup, read with the patient's own name carried alongside."""
    body = nexus_member.request(
        {"policy_number": row["number"], "dependent_code": suffix,
         "national_id": ""},
        practice_number=PRACTICE,
        funder_code=code,
        fund_code="",
        system_identifier=creds.nexus_system_identifier,
        auth_key=creds.nexus_auth_key,
        test_indicator=nexus.test_indicator())
    return nexus_member.read(
        nexus_member.ask(body, timeout=45), suffix=suffix,
        expect={"first_name": row["first_name"],
                "last_name": row["last_name"]})


print(f"{'ID':>6}  {'PATIENT':24} {'MEMBERSHIP':14} {'ON':>3}  WHAT THEY SAID")
print("-" * 108)
report = []
for row in work:
    who = f"{row['first_name']} {row['last_name']}".strip()[:24]
    head = f"{row['id']:>6}  {who:24} {row['number'][:14]:14} " \
           f"{(row['suffix'] or '··'):>3}"
    entry = {"patient_id": row["id"], "patient": who,
             "membership": row["number"], "code_on_file": row["suffix"],
             "scheme": row["scheme_name"], "bucket": "", "said": "",
             "code_proposed": "", "standing": ""}

    if row["scheme"] is None:
        entry.update(bucket=CANNOT, said="no scheme on the record")
        print(f"{head}  no scheme on the record")
        found[CANNOT].append(entry)
        report.append(entry)
        continue
    try:
        code, _whose = fund_discovery._administrator(row["scheme"])
    except fund_discovery.CannotAsk as exc:
        entry.update(bucket=CANNOT, said=str(exc)[:80])
        print(f"{head}  cannot ask: {str(exc)[:60]}")
        found[CANNOT].append(entry)
        report.append(entry)
        continue

    try:
        said = ask(code, row, row["suffix"])
    except nexus_member.NotFound as exc:
        # NOT ON THE POLICY AT ALL. The refusal carries the roster, so the
        # answer to "which code then" is already in hand.
        policy = getattr(exc, "policy", None) or []
        instead = member_standing._which_of_them(Them(row), policy)
        if instead:
            entry.update(bucket=FIXABLE, code_proposed=instead,
                         said=f"not on the policy at {row['suffix'] or 'blank'}; "
                              f"their own name is at {instead}")
            print(f"{head}  the code is wrong; the policy has them at {instead}")
            found[FIXABLE].append(entry)
        elif policy:
            entry.update(bucket=NOT_THEIRS,
                         said="the policy holds "
                              + ", ".join(f"{d.get('first_name','')} "
                                          f"{d.get('last_name','')}".strip()
                                          for d in policy)[:120])
            print(f"{head}  nobody on this policy is this patient "
                  f"({len(policy)} on it)")
            found[NOT_THEIRS].append(entry)
        else:
            entry.update(bucket=UNKNOWN, said=str(exc)[:160])
            print(f"{head}  the service answering has no beneficiary on it")
            found[UNKNOWN].append(entry)
        report.append(entry)
        continue
    except Exception as exc:                                   # noqa: BLE001
        # SAY WHAT THEY SAID. The class name alone put a refusal, a timeout and
        # a rejected test indicator in one bucket called "never heard of it",
        # which reads as a verdict about the patient's card. It is not one.
        entry.update(bucket=UNKNOWN, said=f"{type(exc).__name__}: {exc}"[:160])
        print(f"{head}  could not be asked: {type(exc).__name__}: "
              f"{str(getattr(exc, 'detail', None) or exc)[:90]}")
        found[UNKNOWN].append(entry)
        report.append(entry)
        continue

    entry["standing"] = said.get("standing") or ""
    if said.get("name_agrees") is False:
        instead = member_standing._which_of_them(Them(row),
                                                said.get("policy") or [])
        theirs = said.get("member") or {}
        at = f"{theirs.get('first_name','')} {theirs.get('last_name','')}".strip()
        if instead:
            entry.update(bucket=FIXABLE, code_proposed=instead,
                         said=f"{row['suffix'] or 'blank'} answered about "
                              f"{at}; their own name is at {instead}")
            print(f"{head}  {row['suffix'] or 'blank'} is {at}; "
                  f"they are at {instead}")
            found[FIXABLE].append(entry)
        else:
            entry.update(bucket=NOT_THEIRS,
                         said=f"answered about {at}, standing "
                              f"{entry['standing']}")
            print(f"{head}  not this patient: it is {at} "
                  f"({entry['standing']})")
            found[NOT_THEIRS].append(entry)
        report.append(entry)
        continue

    if entry["standing"] == "ACTIVE":
        entry.update(bucket=CONFIRMED, said=said.get("said") or "in force")
        print(f"{head}  confirmed, in force")
        found[CONFIRMED].append(entry)
    else:
        entry.update(bucket=NOT_IN_FORCE,
                     said=f"theirs, standing {entry['standing']}")
        print(f"{head}  theirs, and {entry['standing']}")
        found[NOT_IN_FORCE].append(entry)
    report.append(entry)

print("-" * 108)
for bucket in (FIXABLE, NOT_THEIRS, NOT_IN_FORCE, CONFIRMED, UNKNOWN, CANNOT):
    if found[bucket]:
        print(f"{len(found[bucket]):>6}  {bucket}")

if found[UNKNOWN]:
    print(f"\n{len(found[UNKNOWN])} of these are the service and not the card. "
          f"Run this again once the pharmacy is on NH263's production estate.")

# WHAT A REHEARSAL ANSWER IS WORTH, SAID BEFORE ANYBODY ACTS ON ONE.
#
# Their rehearsal estate does not hold the funder's roster. It holds generated
# members, and the generator names them out of a word list: asked about this
# pharmacy's own memberships on 25 October 2026 it answered with GREEN ONIONS
# LOBSTER VOLLEYBALL, RUTABAGA ROOF TRUCK and APPLE BABY STAIRS, each on a
# real membership number belonging to a real patient.
#
# So on this estate "not this patient's" is mostly the estate. The comparison
# is doing exactly what it should - that name is not the patient's - and the
# conclusion a person would draw from it, that the card is wrong, does not
# follow. Nothing here is evidence until the sweep runs against production,
# which is also why --apply would have written nothing: the generated policies
# carry one member, so there is no second suffix to propose.
if nexus.test_indicator() == "Y" and found[NOT_THEIRS]:
    print(f"\nAND THESE ARE PROVISIONAL. This ran against NH263's rehearsal "
          f"service\n(test indicator Y), which answers from generated members "
          f"rather than the\nfunder's roster, so most of the "
          f"{len(found[NOT_THEIRS])} \"not this patient's\" rows are the "
          f"service.\nA name out of a word list - RUTABAGA ROOF TRUCK, APPLE "
          f"BABY STAIRS - is the\ngiveaway. Nobody should be asked for a card "
          f"on the strength of these.")

# --- and the one thing it will write, if asked -----------------------------

if args.apply and found[FIXABLE]:
    # ONLY WHERE THERE IS NOTHING LEFT TO DECIDE. `_which_of_them` returns a
    # code only when exactly one person on the policy carries this patient's
    # name, so there is no second candidate to weigh up. A membership that is
    # not this patient's is never touched: the only honest answer there is the
    # card, and guessing would put a stranger's identity on a claim, which is
    # the fault this whole tool exists to find.
    with job_session() as fix:
        set_current_pharmacy(PHARMACY)
        for entry in found[FIXABLE]:
            patient = fix.get(m.Patient, entry["patient_id"])
            if patient is None:
                continue
            was = (patient.dependent_code or "").strip()
            patient.dependent_code = entry["code_proposed"]
            print(f"  {patient.id:>6}  {was or 'blank'} -> "
                  f"{entry['code_proposed']}")
        fix.commit()
    print(f"\n{len(found[FIXABLE])} dependant code(s) written.")
elif args.apply:
    print("\nnothing had a code to write.")

if args.csv:
    out = pathlib.Path(args.csv)
    with out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(report[0].keys())
                                if report else ["patient_id"])
        writer.writeheader()
        writer.writerows(report)
    print(f"written: {out}  ({len(report)} row(s), "
          f"{datetime.datetime.now():%Y-%m-%d %H:%M})")
