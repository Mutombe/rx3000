"""Which NH263 estate this deployment is actually talking to. READ ONLY.

    python estate_remote.py            # say which estate, and whether it answers
    python estate_remote.py --quiet    # exit code only, for a deploy step

WHY THIS EXISTS

Everything this product has learned about NH263 was learned from `peek`, which
is their rehearsal estate. It answers, it adjudicates, it returns claim
numbers, and it pays nobody. A claim filed there is indistinguishable from a
real one on every screen in this product except for one informational message,
and the pharmacy has no way to tell. On 23 October 2026 turning the live-claims
flag on against it produced "Production transactions are not allowed in
test/development environments" at a counter with a patient waiting.

So the move to production is three environment variables and a set of
credentials, and the dangerous part is not making the change - it is not
knowing whether it took. This answers that in one command, before a patient is
standing there.

WHAT IT CHECKS, IN THE ORDER THAT MATTERS

1. The hostnames. `peek` in either URL is the rehearsal estate, whatever the
   credentials say.
2. The credentials, by name and length only. Never a value, anywhere.
3. A token. Their identity service is a different host from their APIs, so one
   working does not imply the other.
4. One member lookup, and whether their own reply says it was rehearsed.
   NX0950 "Transaction received in test environment" is the only statement
   from THEIR side about which estate answered, and it is the one that
   settles it. Everything above this line is our own configuration talking
   about itself.

It sends one lookup and files nothing. `NEXUS_LIVE_CLAIMS` is forced off for
the duration regardless of how the environment has it, because a readiness
check that files a live claim to find out whether it can file live claims is
not a check.
"""
from __future__ import annotations

import argparse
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
parser.add_argument("--quiet", action="store_true",
                    help="exit code only: 0 production and answering, "
                         "1 anything else")
args = parser.parse_args()

_CREDS = os.environ.get("NEXUS_ENV_FILE",
                        "C:/Users/PC/Desktop/render-env-rx5000.txt")
if pathlib.Path(_CREDS).exists():
    raw = io.open(_CREDS, encoding="utf-8", errors="replace").read()
    for match in re.finditer(r'(?m)^\s*([A-Z0-9_]+)\s*=\s*(.*?)\s*$', raw):
        name, value = match.group(1), match.group(2).strip().strip('"').strip("'")
        if name.startswith("NEXUS") and value and not os.environ.get(name):
            os.environ[name] = value
os.environ.setdefault("NEXUS_SOFTWARE_IDENTIFIER", "RX5000")
#: NOT NEGOTIABLE, see the docstring.
os.environ["NEXUS_LIVE_CLAIMS"] = "0"

from app import models as m                                   # noqa: E402
from app.database import SessionLocal                         # noqa: E402
from app.services import claim_switch, nexus, nexus_member    # noqa: E402
from app.tenancy import unscoped                              # noqa: E402

#: Their rehearsal hosts, by the part of the name that gives them away.
REHEARSAL = ("peek", "uat", "sit", "test", "dev", "staging", "demo")


def estate(url: str) -> str:
    host = (url or "").split("//")[-1].split("/")[0].lower()
    for mark in REHEARSAL:
        if f"{mark}." in host or f".{mark}" in host or f"-{mark}" in host:
            return "REHEARSAL"
    return "production" if host else "not set"


def say(*parts):
    if not args.quiet:
        print(*parts)


verdict = []

say("1. THE HOSTNAMES")
for name, url in (("NEXUS_TOKEN_URL", nexus.TOKEN_URL),
                  ("NEXUS_API_BASE", nexus.API_BASE)):
    where = estate(url)
    verdict.append(where == "production")
    say(f"   {name:16} {where:11} {url}")

say("\n2. THE CREDENTIALS, by name and length only")
creds = nexus.Credentials()
missing = []
for name in nexus.Credentials.FOR_LOOKUP:
    # `Credentials` lowercases each environment name into an attribute.
    value = str(getattr(creds, name.lower(), "") or "")
    if value:
        say(f"   {name:34} {len(value):>4} characters")
    else:
        missing.append(name)
        say(f"   {name:34} not set")
verdict.append(not missing)
if missing:
    say(f"   {len(missing)} of them are not set, so nothing below can run.")

say("\n3. A TOKEN FROM THEIR IDENTITY SERVICE")
if missing:
    say("   not asked for, because a credential is missing")
    verdict.append(False)
else:
    try:
        creds.require(nexus.Credentials.FOR_TOKEN)
        # The public accessor, which mints or reuses a token and returns the
        # headers a call goes out with. The token itself is never printed.
        head = nexus.headers()
        bearer = (head.get("Authorization") or "").removeprefix("Bearer ")
        say(f"   granted, {len(bearer)} characters, "
            f"organisation {head.get('x-nexus-org') or 'not stated'}")
        verdict.append(True)
    except Exception as exc:                                   # noqa: BLE001
        say(f"   refused: {type(exc).__name__}: "
            f"{getattr(exc, 'detail', exc)}")
        verdict.append(False)

say("\n4. WHAT THEIR OWN REPLY SAYS ABOUT WHICH ESTATE ANSWERED")
rehearsed = None
if missing or not verdict[-1]:
    say("   not asked, because no token was granted")
else:
    db = SessionLocal()
    with unscoped():
        practice = ((claim_switch.provider_at(db, pharmacy_id=args.pharmacy)
                     .get("ahfoz_number") or "").strip())
        row = (db.query(m.Patient)
               .filter(m.Patient.pharmacy_id == args.pharmacy,
                       m.Patient.medical_aid_id.isnot(None),
                       m.Patient.medical_aid_number != "")
               .order_by(m.Patient.id).first())
        number = (row.medical_aid_number or "").strip() if row else ""
        suffix = (row.dependent_code or "").strip() if row else ""
        scheme = (db.get(m.MedicalAid, row.medical_aid_id) if row else None)
    db.close()

    if not (practice and number and scheme is not None):
        say("   no membership on file at this pharmacy to ask about")
        verdict.append(False)
    else:
        from app.services import fund_discovery
        try:
            funder_code, _whose = fund_discovery._administrator(scheme)
            body = nexus_member.request(
                {"policy_number": number, "dependent_code": suffix,
                 "national_id": ""},
                practice_number=practice, funder_code=funder_code,
                fund_code="",
                system_identifier=creds.nexus_system_identifier,
                auth_key=creds.nexus_auth_key,
                test_indicator=nexus.test_indicator())
            reply = nexus_member.ask(body, timeout=45)
            words = str(reply).lower()
            rehearsed = ("test environment" in words
                         or "development environment" in words)
            say(f"   they answered, and their reply "
                + ("SAYS IT WAS REHEARSED" if rehearsed
                   else "does not mention a test environment"))
            verdict.append(rehearsed is False)
        except Exception as exc:                               # noqa: BLE001
            # A REFUSAL IS NOT A VERDICT ON THE ESTATE. "No beneficiary" is a
            # perfectly good answer from a production service about a
            # membership it does not hold, so the estate is judged on the
            # words in the reply and not on whether the lookup found anybody.
            words = str(getattr(exc, "detail", exc)).lower()
            rehearsed = "rehearsal" in words or "test environment" in words
            say(f"   refused, and the refusal "
                + ("names the rehearsal service" if rehearsed
                   else "does not mention one"))
            say(f"   {type(exc).__name__}: {str(getattr(exc, 'detail', exc))[:120]}")
            verdict.append(rehearsed is False)

ready = all(verdict)
say("\n" + ("-" * 70))
if ready:
    say("READY. Both hosts are production, the credentials are set, a token "
        "was\ngranted and their reply does not say it was rehearsed. Live "
        "claims can be\nturned on with NEXUS_LIVE_CLAIMS=1.")
else:
    say("NOT READY. Nothing above is a fault in this product - these are the "
        "server\nsettings, and whoever holds them can change them. Live "
        "claims must stay off\nuntil every line above is production: a claim "
        "filed on the rehearsal estate\nlooks exactly like a real one and "
        "pays nobody.")
sys.exit(0 if ready else 1)
