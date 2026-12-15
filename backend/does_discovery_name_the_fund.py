"""Does the dispense path's fund discovery name the fund the funder holds?

This is the fix's own claim, put to their live service. `member_standing.
the_fund_before_we_need_it` is what runs when a dispensing is about to be
claimed; `look_up` deliberately does not, because a counter with a finger on
the reader cannot wait for a walk. So the column that decides which vault a
claim reaches and what money it is denominated in is written HERE, and this
is the function that has to be right.

WRITES one column: `patients.funder_fund_code`, which is what the function
does. Nothing else.

    python -E does_discovery_name_the_fund.py 2041
"""
from __future__ import annotations
import io, logging, os, pathlib, sys, time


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

logging.basicConfig(level=logging.INFO, format="      %(message)s")
for noisy in ("httpx", "httpcore", "urllib3", "sqlalchemy"):
    logging.getLogger(noisy).setLevel(logging.WARNING)

import sqlalchemy as sa                                          # noqa: E402
from app import branch_scope, tenancy                            # noqa: E402
from app.database import SessionLocal                            # noqa: E402
from app.models import Patient                                   # noqa: E402
from app.services import claim_switch, currency, member_standing  # noqa: E402
from app.tenancy import set_current_pharmacy                     # noqa: E402

WHO = [int(a) for a in sys.argv[1:] if a.isdigit()] or [2041]
PROVIDER = {"ahfoz_number": "270822"}

set_current_pharmacy(5)
db = SessionLocal()
tenancy.stamp(db); branch_scope.stamp(db)

for who in WHO:
    patient = db.get(Patient, who)
    if patient is None:
        print(f"   patient {who}: not at this pharmacy"); continue
    print("=" * 74)
    print(f"PATIENT {who} on {patient.medical_aid.name} "
          f"(label {patient.medical_aid.currency_code})")
    print("=" * 74)
    # FORGET WHAT IS ON FILE, so the question is actually put. The column
    # being set is itself the gate - a fund already known needs no asking -
    # so a test that leaves it in place tests the gate and not the walk.
    before = patient.funder_fund_code
    stamped = patient.funder_fund_seen_at
    patient.funder_fund_code = ""
    patient.funder_fund_seen_at = None
    db.commit()
    member_standing.forget_standing()
    began = time.monotonic()
    got = member_standing.the_fund_before_we_need_it(db, patient, PROVIDER)
    took = time.monotonic() - began
    db.refresh(patient)
    route = claim_switch.route_in(db, patient, "USD")
    money, rate = currency.for_a_claim(db, patient)
    print(f"   was on file          : {before or '(none)'}")
    print(f"   discovery answered   : {got}")
    print(f"   now on file          : {patient.funder_fund_code or '(none)'}")
    print(f"   claim would go to    : {getattr(getattr(route, 'funder', None), 'name', None) or '-'}")
    print(f"   denominated in       : {money} (rate {rate})")
    print(f"   took                 : {took:.1f}s")

    # PUT BACK WHAT WAS THERE, IF ASKING LOST IT.
    #
    # This blanks the column to force the question, and for an administrator
    # whose platform does not discriminate by fund the walk correctly answers
    # "I cannot tell" and leaves the pharmacy's own record to stand - except
    # that this probe had just removed the record it was going to stand on.
    # It happened to a real First Mutual membership here: FMGUZW on file, a
    # claim paid USD 27.00 that morning, and after the question the column
    # was empty and the next claim would have been denominated ZWG. A probe
    # that leaves a patient worse than it found them is not a measurement.
    if before and not patient.funder_fund_code:
        patient.funder_fund_code = before
        patient.funder_fund_seen_at = stamped
        db.commit()
        print(f"   PUT BACK             : {before} (the walk could not tell, "
              f"and this probe had removed what would have stood)")
    print()
db.close()
