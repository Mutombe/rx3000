"""Give the LOCAL dev database the real NH263 fund register.

The dev database ships with 15 medical aids and ZERO funders carrying a fund
code, so it cannot route a lookup at all and a UI test against it proves
nothing about fund discovery. This builds the real register locally - the
same `nexus_funders.FUNDS` the production code reads - so the patient modal
and the member-number search can be driven end to end against NH263's real
service without signing in to production or touching a real patient record.

LOCAL ONLY. It refuses to run against anything but the dev SQLite file.
"""
import sys

from app.config import settings

if "sqlite" not in str(settings.DATABASE_URL or ""):
    sys.exit("refusing: this seeds the LOCAL dev database only")

from app import nexus_funders
from app.database import SessionLocal
from app.models import Funder, MedicalAid
from app.tenancy import set_current_pharmacy

WANT = {"CELLMED USD MANUAL": "CHMF", "FMH USD MANUAL": "FMH",
        "CIMAS USD MANUAL": "CIMAS", "FLIMAS (USD)": "FLIMAS",
        "GENERATION HEALTH": "GHMA"}

set_current_pharmacy(1)
db = SessionLocal()
made_aids = made_funds = 0
for scheme, admin in WANT.items():
    aid = db.query(MedicalAid).filter(MedicalAid.name == scheme).first()
    if aid is None:
        aid = MedicalAid(name=scheme, scheme_code=scheme[:12].replace(" ", ""),
                         currency_code="USD" if "USD" in scheme else "ZWG")
        db.add(aid); db.flush(); made_aids += 1
    for name, currency, funder, submission, fund in nexus_funders.FUNDS:
        if (funder or "").upper() != admin.upper():
            continue
        code = (fund or "").strip().upper()
        if not code:
            continue
        if db.query(Funder).filter(Funder.switch_fund_code == code,
                                   Funder.medical_aid_id == aid.id).first():
            continue
        db.add(Funder(funder_id=f"NX_{code}", name=name,
                      medical_aid_id=aid.id, switch_id="HEALTH_263",
                      currency_code=(currency or "").upper(),
                      switch_funder_code=(funder or "").upper(),
                      switch_submission_code=(submission or ""),
                      switch_fund_code=code, active=True, realtime=True))
        made_funds += 1
db.commit()
print(f"dev database: {made_aids} medical aids added, {made_funds} funders added")
print("schemes now routable locally:")
for scheme in WANT:
    aid = db.query(MedicalAid).filter(MedicalAid.name == scheme).first()
    n = db.query(Funder).filter(Funder.medical_aid_id == aid.id).count()
    print(f"   {scheme:<24} {n} funds")
db.close()
