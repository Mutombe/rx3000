"""Which fund each scheme is, asked of the funders themselves. READ ONLY.

Same contract as `check_remote.py`: the target comes from `SEED_TARGET_URL` in
backend/.env, read before `app.config` is imported.

WHAT THIS IS FOR. Twenty-seven of this pharmacy's scheme rows carry no NH263
fund code, so every claim for them is worked out here and filed with nobody,
and the counter says so on every dispensing. The codes are not the problem -
all sixty-one ship with the product - the LINK is: which of an administrator's
funds a given member is on, which is on their card and in the funder's system
and nowhere in this database.

So this asks them. One member lookup per scheme, sent with the FUNDER code and
no fund code, which is what makes their platform resolve the member itself and
name the fund. See `services/fund_discovery` for why that is a different call
from the ordinary lookup.

IT WRITES NOTHING. Not to this database and not to theirs: a member lookup is
a question. The linking itself is a decision about where money lands, and it
belongs to somebody who can see the cards - the Claims routing screen does it
in two presses per scheme, informed by exactly this answer.

    python funds_remote.py            # CareXpress, pharmacy 5
    python funds_remote.py 13

Credentials come from the environment and are never printed.
"""
from __future__ import annotations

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
PHARMACY = int(sys.argv[1]) if len(sys.argv) > 1 else 5

#: How many of a scheme's members to ask about before giving up on it. Their
#: platform answered the same lookup twice in five on 23 October 2026, so one
#: member is not evidence of anything.
MEMBERS_TRIED = int(os.environ.get("MEMBERS_TRIED", "3"))

#: The dependant codes to try, in order. "AS FILED" is whatever this pharmacy
#: holds; "01" is how NH263 number a principal, which is what every patient
#: imported here should have had and does not.
SUFFIXES = ("AS FILED", "01", "00")

#: This pharmacy's AHFoZ number. See `carexpress-has-an-ahfoz-number-only`.
PRACTICE = os.environ.get("AHFOZ_NUMBER", "270822")

#: The switch credentials, from wherever this machine keeps them. Lengths only
#: are ever reported, and nothing here prints a value.
_CREDS = os.environ.get("NEXUS_ENV_FILE", "C:/Users/PC/Desktop/render-env-rx5000.txt")
if pathlib.Path(_CREDS).exists():
    raw = io.open(_CREDS, encoding="utf-8", errors="replace").read()
    for match in re.finditer(r'(?m)^\s*([A-Z0-9_]+)\s*=\s*(.*?)\s*$', raw):
        name, value = match.group(1), match.group(2).strip().strip('"').strip("'")
        if name.startswith("NEXUS") and value and not os.environ.get(name):
            os.environ[name] = value
os.environ.setdefault("NEXUS_SOFTWARE_IDENTIFIER", "RX5000")
#: A rehearsal, always. This asks questions; it does not file anything.
os.environ["NEXUS_LIVE_CLAIMS"] = "0"

from sqlalchemy import func                                   # noqa: E402
from app import nexus_funders                                # noqa: E402
from app.database import SessionLocal                        # noqa: E402
from app import models as m                                  # noqa: E402
from app.services import fund_discovery, gateway, nexus, nexus_member  # noqa: E402
from app.tenancy import unscoped                             # noqa: E402

print(f"target: {os.environ['DATABASE_URL'].split('@')[-1].split('/')[0]}")
print(f"pharmacy {PHARMACY} · test indicator {nexus.test_indicator()} · "
      f"register {nexus_funders.PUBLISHED}\n")

creds = nexus.Credentials()
try:
    creds.require(nexus.Credentials.FOR_LOOKUP)
except nexus.NexusError as exc:
    sys.exit(f"The switch cannot be asked: {exc.detail}")

db = SessionLocal()
with unscoped():
    linked = {f.medical_aid_id for f in
              db.query(m.Funder).all()
              if f.medical_aid_id}
    heads = dict(db.query(m.Patient.medical_aid_id, func.count(m.Patient.id))
                 .filter(m.Patient.pharmacy_id == PHARMACY,
                         m.Patient.medical_aid_id.isnot(None),
                         m.Patient.medical_aid_number != "")
                 .group_by(m.Patient.medical_aid_id).all())

    # NEITHER `medical_aids` NOR `funders` CARRIES A PHARMACY. They are shared
    # across tenants by design - a society is a society - so the pharmacy only
    # scopes the member counts, which is what decides whether there is anybody
    # here to ask about.
    schemes = db.query(m.MedicalAid).all()
    stuck = sorted((s for s in schemes if s.id not in linked),
                   key=lambda s: -int(heads.get(s.id) or 0))

    # EVERYTHING OUT OF THE DATABASE FIRST, AND THEN THE TELEPHONE.
    #
    # The first run of this held a Neon connection open across forty-three
    # lookups of up to forty-five seconds each and the pooler closed it
    # fifteen schemes in - which is not a fault in the database, it is asking
    # a connection to sit idle for half an hour. The reading is seconds; the
    # asking is long. So they are separated.
    work = []
    for scheme in stuck:
        people = int(heads.get(scheme.id) or 0)
        members = [] if not people else [
            {"number": (row.medical_aid_number or "").strip(),
             "suffix": (row.dependent_code or "").strip()}
            for row in (db.query(m.Patient)
                        .filter(m.Patient.pharmacy_id == PHARMACY,
                                m.Patient.medical_aid_id == scheme.id,
                                m.Patient.medical_aid_number != "")
                        .order_by(m.Patient.id).limit(MEMBERS_TRIED).all())]
        work.append({
            "name": scheme.name,
            "currency": (scheme.currency_code or ""),
            "people": people,
            "members": members,
            "scheme": scheme,
        })
db.close()

print(f"{len(schemes)} scheme(s), {len(linked)} linked to a fund, "
      f"{len(stuck)} not.")
print(f"up to {MEMBERS_TRIED} member(s) per scheme, suffixes {', '.join(SUFFIXES)}\n")
print(f"{'SCHEME':30} {'CUR':4} {'MEMBERS':>7}  WHAT THE FUNDER SAID")
print("-" * 100)


def ask(code: str, number: str, suffix: str):
    """One lookup. Returns their fund dict, or raises."""
    body = nexus_member.request(
        {"policy_number": number, "dependent_code": suffix, "national_id": ""},
        practice_number=PRACTICE,
        funder_code=code,
        fund_code="",
        system_identifier=creds.nexus_system_identifier,
        auth_key=creds.nexus_auth_key,
        test_indicator=nexus.test_indicator())
    return nexus_member.read(nexus_member.ask(body, timeout=45), suffix=suffix)


answered = 0
for row in work:
    head = f"{row['name'][:30]:30} {(row['currency'] or '-'):4} {row['people']:>7,}"
    if not row["members"]:
        print(f"{head}  no member with a number on file, so nobody to ask about")
        continue
    try:
        code, who = fund_discovery._administrator(row["scheme"])
    except fund_discovery.CannotAsk as exc:
        print(f"{head}  cannot ask: {str(exc)[:58]}")
        continue

    # SEVERAL MEMBERS, AND BOTH DEPENDANT CODES.
    #
    # One member is not evidence here, for two reasons that compound. Every
    # patient imported into this installation carries dependant code 00, which
    # is the importer's default and not a code any funder uses - NH263 number
    # the principal 01 - so the likeliest single answer is "no such
    # beneficiary" about a membership that exists. And their platform is not
    # consistent: the same lookup five times on 23 October answered twice.
    #
    # So it asks until somebody answers, and reports how many it took.
    found = None
    tried = 0
    trouble = ""
    for member in row["members"]:
        # The same suffix twice is the same question twice. Theirs answers in
        # a few seconds, but forty-three schemes times a handful of members
        # times a repeat is half an hour of asking nothing new.
        seen = set()
        for suffix in SUFFIXES:
            use = member["suffix"] if suffix == "AS FILED" else suffix
            if use in seen:
                continue
            seen.add(use)
            tried += 1
            try:
                said = ask(code, member["number"], use)
            except nexus_member.NotFound:
                continue
            except nexus.NexusError as exc:
                trouble = f"{exc.code} {(exc.detail or '')[:40]}"
                continue
            except Exception as exc:                           # noqa: BLE001
                trouble = type(exc).__name__
                continue
            theirs = (said.get("fund_code") or "").strip().upper()
            fund = nexus_funders.by_fund_code(theirs) if theirs else None
            if fund:
                found = (fund, said, tried)
                break
        if found:
            break

    if not found:
        detail = trouble or f"no beneficiary on any of {tried} lookup(s)"
        print(f"{head}  {who}: reached, {detail}")
        continue

    fund, said, tried = found
    answered += 1
    clash = (row["currency"]
             and fund["currency"].upper() != row["currency"].upper())
    product = (said.get("product_name") or "").strip()
    print(f"{head}  {fund['name']} [{fund['submission_code']}] {fund['currency']}"
          + (f" · {product}" if product else "")
          + f" · on lookup {tried}"
          + ("  << CURRENCY DISAGREES" if clash else ""))

print(f"\n{answered} of {len(stuck)} answered with a fund.")
print("Nothing was written. The Claims routing screen links them, two "
      "presses each.")
