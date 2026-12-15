"""What every one of First Mutual's 13 funds says about one real membership."""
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
for _l in io.open("C:/Users/PC/.rx5000/secrets.prd.env", encoding="utf-8", newline=""):
    if "=" in _l and not _l.lstrip().startswith("#"):
        n, v = _l.split("=", 1); n, v = n.strip(), v.strip().strip('"').strip("'")
        if n.startswith("NEXUS") and v and not os.environ.get(n):
            os.environ[n] = v
os.environ.setdefault("NEXUS_SOFTWARE_IDENTIFIER", "RX5000")

import sqlalchemy as sa                                          # noqa: E402
from app import nexus_funders                                    # noqa: E402
from app.database import SessionLocal                            # noqa: E402
from app.services import nexus, nexus_member                     # noqa: E402
from app.tenancy import set_current_pharmacy                     # noqa: E402

PRACTICE = "270822"
set_current_pharmacy(5)
db = SessionLocal()
r = db.execute(sa.text("""
    select p.medical_aid_number as number, p.dependent_code as suffix,
           p.id_number as national
    from patients p join medical_aids a on a.id = p.medical_aid_id
    where p.pharmacy_id = 5 and a.name = 'FMH USD MANUAL'
      and coalesce(p.medical_aid_number,'') <> '' order by p.id limit 1""")).first()
number, suffix = (r.number or "").strip(), (r.suffix or "").strip()
if not suffix and len(number) > 2 and number[-2:].isdigit():
    number, suffix = number[:-2], number[-2:]

family = [f for f in nexus_funders.FUNDS if (f[2] or "").upper() == "FMH"]
print(f"First Mutual has {len(family)} funds. Asking each by name, twice.\n")
creds = nexus.Credentials(); creds.require(nexus.Credentials.FOR_LOOKUP)
for run in (1, 2):
    print(f"--- run {run}")
    for name, cur, _fc, _sub, fund in family:
        code = (fund or "").strip().upper()
        nexus_member._HELD.clear()
        began = time.monotonic()
        try:
            body = nexus_member.request(
                {"policy_number": number, "dependent_code": suffix,
                 "national_id": str(r.national or "")},
                practice_number=PRACTICE, funder_code="FMH", fund_code=code,
                system_identifier=creds.nexus_system_identifier,
                auth_key=creds.nexus_auth_key,
                test_indicator=nexus.test_indicator())
            reply = nexus_member.ask(body, timeout=20)
            try:
                said = nexus_member.read(reply, suffix=suffix)
                verdict = (said.get("standing") or "?").upper()
            except Exception as exc:                             # noqa: BLE001
                verdict = f"nobody ({getattr(exc,'code','') or '411'})"
        except Exception as exc:                                 # noqa: BLE001
            verdict = f"REFUSED {getattr(exc,'code','') or type(exc).__name__}"
        print(f"   {code:<8} {cur:<4} {name[:38]:<39} {verdict:<22} "
              f"{time.monotonic()-began:5.1f}s")
    print()
db.close()
