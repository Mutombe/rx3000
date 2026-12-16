"""Read-only: build the statement PDF for one account and save it locally."""
import io, os, sys
def _t():
    for l in io.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"),
                     encoding="utf-8", newline=""):
        if l.startswith("SEED_TARGET_URL="):
            return l.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("no url")
os.environ["DATABASE_URL"] = _t()
os.environ.setdefault("DB_CONNECT_TIMEOUT", "45")
from app.database import SessionLocal
from app.tenancy import set_current_pharmacy
from app.routers.accounts_router import statement
from app.services import account_statement_pdf, pharmacy_identity
set_current_pharmacy(5)
db = SessionLocal()
want = int(sys.argv[1]) if len(sys.argv) > 1 else 86
said = statement(want, db=db, _=None)
bills = said["items"]
lines = sum(len(b.get("items") or []) for b in bills)
print(f"account: {said['account']['name']}  owed {said['owed']}")
print(f"{len(bills)} bill(s), {lines} line(s) of detail")
for b in bills[:3]:
    print(f"  {b['sale_number']} {b['owed']}")
    for l in (b.get("items") or [])[:4]:
        print(f"      {l['quantity']} x {l['what'][:38]:<38} {l['line_total']}")
pdf = account_statement_pdf.build(said, pharmacy=pharmacy_identity.name_of(db),
                                  printed_by="RX5000")
out = (r"C:\Users\PC\AppData\Local\Temp\claude\f75bc92afcbc0b3b"
       r"\6d5bc22f-b856-4dc0-91e1-75f436accb9d\scratchpad\look\statement.pdf")
open(out, "wb").write(pdf)
print("wrote", out, len(pdf), "bytes")
