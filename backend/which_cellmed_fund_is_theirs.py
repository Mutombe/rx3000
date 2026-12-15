"""Ask each of one administrator's funds, by name, about one membership.

Read only - it asks their platform and writes nothing.

WHY. `fund_discovery.the_fund_they_answer_on` names a fund only when exactly
ONE of an administrator's funds says the member is in force. For this
membership it named none, and a claim then goes to whichever fund
`claim_switch.route_in` falls back to. Cellmed run six funds, three of them
USD, so "none" and "the right one" are a long way apart and the difference
is which fund pays. This prints what each fund actually said.
"""
from __future__ import annotations
import io, os, pathlib, sys, time


def _t():
    for l in io.open(pathlib.Path(__file__).resolve().parent / ".env",
                     encoding="utf-8", newline=""):
        if l.startswith("SEED_TARGET_URL="):
            return l.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("no SEED_TARGET_URL")


os.environ["DATABASE_URL"] = _t()
os.environ.setdefault("DB_CONNECT_TIMEOUT", "45")
for _l in io.open("C:/Users/PC/.rx5000/secrets.prd.env", encoding="utf-8",
                  newline=""):
    if "=" in _l and not _l.lstrip().startswith("#"):
        n, v = _l.split("=", 1); n, v = n.strip(), v.strip().strip('"').strip("'")
        if n.startswith("NEXUS") and v and not os.environ.get(n):
            os.environ[n] = v
os.environ.setdefault("NEXUS_SOFTWARE_IDENTIFIER", "RX5000")

import sqlalchemy as sa                                          # noqa: E402
from app import branch_scope, nexus_funders, tenancy             # noqa: E402
from app.database import SessionLocal                            # noqa: E402
from app.models import Patient                                   # noqa: E402
from app.services import nexus, nexus_member                     # noqa: E402
from app.tenancy import set_current_pharmacy                     # noqa: E402

WHO = int(sys.argv[1]) if len(sys.argv) > 1 else 2041
ADMIN = sys.argv[2] if len(sys.argv) > 2 else "CHMF"

set_current_pharmacy(5)
db = SessionLocal()
tenancy.stamp(db); branch_scope.stamp(db)
patient = db.get(Patient, WHO)
number = (patient.medical_aid_number or "").strip()
suffix = (getattr(patient, "medical_aid_dependant_code", "") or "").strip()
print(f"   patient {WHO} on {patient.medical_aid.name}, "
      f"membership ends {number[-4:]}, dependant code '{suffix or '(none)'}'")
print()
print("=" * 74)
print(f"EACH {ADMIN} FUND, ASKED BY NAME")
print("=" * 74)
nexus_member._HELD.clear()
creds = nexus.Credentials()
creds.require(nexus.Credentials.FOR_LOOKUP)
for name, money, funder_code, submission, fund in nexus_funders.FUNDS:
    if (funder_code or "").upper() != ADMIN.upper():
        continue
    # BUILT BY THEIR OWN BUILDER, NOT BY HAND. A hand-rolled body was
    # refused six times out of six - "lookupBy is required", "member object
    # is required", "Provide exactly one" - which reads exactly like a
    # funder declining a member and is nothing of the kind. One enquiry has
    # one shape and `nexus_member.request` is where it lives.
    body = nexus_member.request(
        {"policy_number": number, "dependent_code": suffix,
         "national_id": (getattr(patient, "national_id", "") or "").strip()},
        practice_number="270822", funder_code=funder_code, fund_code=fund,
        system_identifier=creds.nexus_system_identifier,
        auth_key=creds.nexus_auth_key,
        test_indicator=nexus.test_indicator())
    began = time.monotonic()
    try:
        # THE REPLY IS NOT THE ANSWER. `ask` returns their raw body and
        # `read` is what turns it into a standing for a given dependant
        # code; reading the raw body gave six blanks, which looks exactly
        # like six funds declining a member and is nothing of the kind.
        reply = nexus_member.ask(body, timeout=12)
        said = nexus_member.read(reply, suffix=suffix)
        standing = str(said.get("standing") or "").strip().upper()
        bio = str((said.get("biometric") or {}).get("state") or "")
        note = str(said.get("said") or "")[:46]
    except Exception as exc:
        standing, bio, note = "(no answer)", "", str(exc)[:46]
    print(f"   {fund:<9} {money:<4} {name:<24} {standing:<12} "
          f"{bio:<18} {time.monotonic()-began:4.1f}s {note}")
db.close()
