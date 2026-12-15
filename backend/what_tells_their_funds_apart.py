"""When every fund of an administrator answers ACTIVE, what differs?

Read only - it asks their platform and writes nothing.

WHY. `fund_discovery._each_fund_by_name` discriminates on one field: whether
the membership is in force on the fund it named. For First Mutual Health
that field does not discriminate - all 13 of their funds answer ACTIVE for
one membership - and for Generation Health all 7 do. So those two
administrators fall through to the pharmacy's own fund link, and a stale
link there denominates a claim in the wrong money.

This asks each fund of one administrator and then compares the WHOLE reply,
field by field, to find anything that does differ. A field that differs is a
discriminator; if nothing differs, their eligibility endpoint genuinely
cannot answer the question and the answer has to come from somewhere else.

No names are printed. A person's name, their dependants' names and their
membership number are redacted to a length and a last-four, because the
question here is which FIELDS differ, not who the patient is.

    python -E what_tells_their_funds_apart.py 115587 FMH
"""
from __future__ import annotations
import io, json, os, pathlib, sys, time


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

from app import branch_scope, nexus_funders, tenancy             # noqa: E402
from app.database import SessionLocal                            # noqa: E402
from app.models import Patient                                   # noqa: E402
from app.services import nexus, nexus_member                     # noqa: E402
from app.tenancy import set_current_pharmacy                     # noqa: E402

WHO = int(sys.argv[1]) if len(sys.argv) > 1 else 115587
ADMIN = (sys.argv[2] if len(sys.argv) > 2 else "FMH").upper()

#: Fields that carry a person rather than a fact about cover. Redacted, not
#: dropped: whether they DIFFER between funds is itself the measurement, and
#: a different name on a different fund would be the loudest finding here.
PERSONAL = {"firstName", "lastName", "otherNames", "fullName", "name",
            "memberNumber", "membershipNumber", "idNumber", "nationalId",
            "dateOfBirth", "cellNumber", "phoneNumber", "email", "address"}


def _safe(key: str, value):
    """A value we can print, which for a personal field is a fingerprint."""
    if key in PERSONAL and value not in (None, "", []):
        text = str(value)
        return f"<{len(text)} chars ending {text[-2:]}>"
    return value


def _flat(obj, prefix=""):
    """Every leaf of a reply, as dotted keys, so two replies can be compared."""
    out = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.update(_flat(v, f"{prefix}{k}."))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            out.update(_flat(v, f"{prefix}{i}."))
    else:
        out[prefix.rstrip(".")] = obj
    return out


set_current_pharmacy(5)
db = SessionLocal()
tenancy.stamp(db); branch_scope.stamp(db)
patient = db.get(Patient, WHO)
if patient is None:
    sys.exit(f"patient {WHO} is not at this pharmacy")
number = (patient.medical_aid_number or "").strip()
suffix = (getattr(patient, "medical_aid_dependant_code", "") or "").strip()
print(f"   patient {WHO} on {patient.medical_aid.name} "
      f"(label {patient.medical_aid.currency_code}), membership ends "
      f"{number[-4:]}, dependant code '{suffix or '(none)'}'")

creds = nexus.Credentials()
creds.require(nexus.Credentials.FOR_LOOKUP)
nexus_member._HELD.clear()

family = [f for f in nexus_funders.FUNDS if (f[2] or "").upper() == ADMIN]
if not family:
    sys.exit(f"no administrator {ADMIN} in the register")

print()
print("=" * 78)
print(f"EACH OF {ADMIN}'S {len(family)} FUNDS, ASKED BY NAME")
print("=" * 78)
replies = {}
for name, money, funder_code, _submission, fund in family:
    body = nexus_member.request(
        {"policy_number": number, "dependent_code": suffix,
         "national_id": (getattr(patient, "national_id", "") or "").strip()},
        practice_number="270822", funder_code=funder_code, fund_code=fund,
        system_identifier=creds.nexus_system_identifier,
        auth_key=creds.nexus_auth_key,
        test_indicator=nexus.test_indicator())
    began = time.monotonic()
    try:
        reply = nexus_member.ask(body, timeout=12)
        replies[fund] = reply
        try:
            said = nexus_member.read(reply, suffix=suffix)
            standing = str(said.get("standing") or "").strip().upper() or "-"
        except Exception as exc:
            standing = f"({type(exc).__name__})"
    except Exception as exc:
        standing = "(no answer)"
        print(f"   {fund:<9} {money:<4} {name:<26} {standing:<12} "
              f"{time.monotonic()-began:4.1f}s {str(exc)[:30]}")
        continue
    print(f"   {fund:<9} {money:<4} {name:<26} {standing:<12} "
          f"{time.monotonic()-began:4.1f}s")

print()
print("=" * 78)
print("WHAT DIFFERS BETWEEN THOSE REPLIES")
print("=" * 78)
flats = {fund: _flat(r) for fund, r in replies.items()}
keys = sorted({k for f in flats.values() for k in f})
same, differ = [], []
for k in keys:
    seen = {json.dumps(f.get(k), default=str) for f in flats.values()}
    (same if len(seen) == 1 else differ).append(k)
print(f"   leaves in a reply        : {len(keys)}")
print(f"   identical on every fund  : {len(same)}")
print(f"   differing                : {len(differ)}")
print()
if not differ:
    print("   NOTHING DIFFERS. Their eligibility endpoint cannot tell this")
    print("   administrator's funds apart for this membership, so no amount")
    print("   of asking it will name the fund. The answer has to come from")
    print("   somewhere other than a member enquiry.")
for k in differ:
    leaf = k.rsplit(".", 1)[-1]
    print(f"   {k}")
    for fund in flats:
        print(f"      {fund:<9} {_safe(leaf, flats[fund].get(k))}")
db.close()
