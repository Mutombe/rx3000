"""What the dispense preview now says about the money, on real patients."""
import io, os, sys
def _t():
    for l in io.open("C:/Users/PC/documents/rx3000/backend/.env", encoding="utf-8", newline=""):
        if l.startswith("SEED_TARGET_URL="):
            return l.split("=",1)[1].strip().strip('"').strip("'")
    sys.exit("no SEED_TARGET_URL")
os.environ["DATABASE_URL"] = _t(); os.environ.setdefault("DB_CONNECT_TIMEOUT","45")
from app import branch_scope, tenancy
from app.database import SessionLocal
from app.models import Patient
from app.services import currency
from app.tenancy import set_current_pharmacy
set_current_pharmacy(5)
db = SessionLocal(); tenancy.stamp(db); branch_scope.stamp(db)
# One at risk from each group, one PSMAS (single fund), one at par, one named.
for who, note in ((264, "FLIMAS MANUAL, ZWG, no fund named"),
                  (1134, "MAISHA HEALTH MANUAL, ZWG, no fund named"),
                  (453, "FIRST MUTUAL HEALTH ZWG, no fund named"),
                  (115603, "PSMAS - one fund in their whole register"),
                  (2041, "CELLMED USD MANUAL - fund NAMED by the funder"),
                  (1090, "FLIMAS (USD) - fund NAMED, and at par")):
    p = db.get(Patient, who)
    if p is None:
        print(f"   patient {who}: not here"); continue
    code, rate = currency.for_a_claim(db, p)
    theirs, said = currency.whose_word_the_money_is(db, p)
    print(f"   patient {who:<7} {note}")
    print(f"      claims in {code} x{rate}   money is "
          f"{'THEIRS' if theirs else 'OURS'}")
    if said:
        print(f"      says: {said}")
    print()
db.close()
