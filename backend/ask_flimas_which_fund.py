"""Ask FLIMAS which of their three funds each of these memberships is on.

WHY THIS IS A BACKFILL AND NOT A FIX

`member_standing.the_fund_before_we_need_it` already asks, at every moment a
counter touches a patient, and `ASK_AGAIN_AFTER` is one hour, so an empty
answer re-asks by itself. Nothing here is a workaround for that.

What it is for: 134 FLIMAS MANUAL memberships were asked on 11 December 2026
under code that could not record an answer - five bugs, fixed in e3cf0201,
1ca4f4f2, d2b66243, 71233c05 and 57502131 - and nought of the 134 came back
with a fund. The ONE member asked after those fixes, on 15 December, was
answered: FLMUZW, which is FLIMAS's **USD** fund. Their scheme row is
labelled ZWG and linked to FLMSZW, the ZWG one, so every claim for them is
being priced in the wrong money until somebody asks.

Those members will each be asked again the next time they come to a counter.
This asks now instead, because the next time may be a month away and the
claim filed in between is already wrong.

ONE CALL PER MEMBERSHIP, to the administrator, with the funder code alone -
see `the-system-walks-the-fund-not-the-user`. Read-only at FLIMAS's end: it
is the same enquiry a dispensing makes. It WRITES here: `funder_fund_code`
and `funder_fund_seen_at` on the patient.

    python -E ask_flimas_which_fund.py                 # say who would be asked
    python -E ask_flimas_which_fund.py --ask            # ask them
    python -E ask_flimas_which_fund.py --ask --limit 10 # ask the first ten
"""
from __future__ import annotations
import collections, io, os, pathlib, sys, time, traceback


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
from app.database import SessionLocal                            # noqa: E402
from app.models import Patient                                   # noqa: E402
from app.services import member_standing                         # noqa: E402
from app import branch_scope, tenancy                            # noqa: E402
from app.tenancy import set_current_pharmacy                     # noqa: E402

ASK = "--ask" in sys.argv
PHARMACY = 5
PROVIDER = {"ahfoz_number": "270822"}
LIMIT = 0
if "--limit" in sys.argv and len(sys.argv) > sys.argv.index("--limit") + 1:
    LIMIT = int(sys.argv[sys.argv.index("--limit") + 1])

set_current_pharmacy(PHARMACY)
db = SessionLocal()
tenancy.stamp(db)
branch_scope.stamp(db)

#: Every FLIMAS scheme row at this pharmacy. All of them, not just the big
#: one: FLIMAS (USD), FLIMAS USD BIOMETRIC and FIDELITY LIFE MEDICAL AID hold
#: another 16 memberships between them and the same question applies.
rows = db.execute(sa.text("""
    select p.id, a.name as scheme, coalesce(a.currency_code,'') as label,
           coalesce(p.funder_fund_code,'') as fund, p.funder_fund_seen_at
      from patients p join medical_aids a on a.id = p.medical_aid_id
     where p.pharmacy_id = 5
       and (a.name ilike '%flimas%' or a.name ilike '%fidelity%')
       and coalesce(p.medical_aid_number,'') <> ''
       and coalesce(p.funder_fund_code,'') = ''
     order by a.name, p.id""")).all()
if LIMIT:
    rows = rows[:LIMIT]

per_scheme = collections.Counter(r.scheme for r in rows)
print(f"{len(rows)} FLIMAS memberships hold no fund their funder named:")
for scheme, n in per_scheme.most_common():
    print(f"   {scheme[:40]:<41} {n}")
if not ASK:
    print("\nDRY RUN. Nothing was asked and nothing was written. Re-run with "
          "--ask to put the question to FLIMAS.")
    raise SystemExit(0)

print()
named: collections.Counter = collections.Counter()
quiet = 0
broke = 0
started = time.time()
for n, r in enumerate(rows, start=1):
    patient = db.get(Patient, r.id)
    try:
        member_standing.the_fund_before_we_need_it(db, patient, PROVIDER)
        # `look_up` writes onto the record, and nothing on this path commits.
        db.commit()
        db.refresh(patient)
    except Exception:
        db.rollback()
        broke += 1
        if broke <= 3:
            print(f"   patient {r.id} FAILED:")
            for l in traceback.format_exc().strip().splitlines()[-3:]:
                print(f"     {l}")
        continue
    got = (patient.funder_fund_code or "").strip()
    if got:
        named[got] += 1
        print(f"   {n:>4}/{len(rows)} patient {r.id:<7} {r.scheme[:28]:<29} "
              f"-> {got}")
    else:
        quiet += 1
    if n % 25 == 0:
        print(f"   ... {n} asked, {sum(named.values())} named, {quiet} silent, "
              f"{broke} failed, {time.time()-started:.0f}s")

print()
print(f"asked        : {len(rows)}")
print(f"named a fund : {sum(named.values())}")
for fund, k in named.most_common():
    print(f"   {fund:<10} {k}")
print(f"said nothing : {quiet}")
print(f"failed       : {broke}")
print(f"took         : {time.time()-started:.0f}s")
db.close()
