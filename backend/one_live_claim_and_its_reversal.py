"""Send ONE real claim for a real member, read the answer, reverse it.

WHAT THIS DOES TO PRODUCTION. It creates a prescription, a dispensing and a
sale for one real CareXpress patient, files a real claim with NH263, prints
what they said, then reverses it through the product's own reversal - which
tells the funder, puts the stock back, withdraws the sale, undoes the
dispensing and reopens the script.

WHAT IT IS FOR. To show, on their live service, that the fund a claim is
addressed to and the money it is denominated in are now the same fact and
the right one.

HONEST RISK. A reversal is not guaranteed to clear at the funder: a BonVie
line stayed consumed after a reversal they confirmed. This spends one line
of one member's benefit.

    python -E one_live_claim_and_its_reversal.py            # dry run
    python -E one_live_claim_and_its_reversal.py --send     # for real
"""
from __future__ import annotations
import io, os, pathlib, sys
from datetime import datetime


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
from app.models import (Dispensing, Patient, Prescription,       # noqa: E402
                        PrescriptionItem, Product, Sale, SaleItem, User)
from app.services import (biometric_mode, claim_capture,         # noqa: E402
                          claims_engine, claim_switch, currency,
                          member_standing)
from app import branch_scope, tenancy                             # noqa: E402
from app.tenancy import set_current_pharmacy                     # noqa: E402

SEND = "--send" in sys.argv
PHARMACY, BRANCH = 5, 5
PROVIDER = {"ahfoz_number": "270822"}


def _arg(flag: str, fallback: str) -> str:
    return (sys.argv[sys.argv.index(flag) + 1]
            if flag in sys.argv and len(sys.argv) > sys.argv.index(flag) + 1
            else fallback)


#: WHICH MEMBERSHIP, AND WHY IT IS NOT THE FIRST ONE FOUND.
#:
#: The first run of this probe took the first patient on a scheme and was
#: refused three times: no prescriber, then no diagnosis, then "Claim
#: requires a biometric link" - the last of which is not a fault at all. That
#: member has fingerprints registered with their funder and that fund does
#: not accept a claim bypassing one, so no claim this product can file will
#: ever be accepted for them until there is a reader at the counter.
#:
#: So the subject is chosen from memberships this counter has actually been
#: PAID for in the last fortnight - see `who_gets_paid_here.py` - which is
#: the only way to tell a refusal about the fix from a refusal about the
#: member.
SCHEME = _arg("--scheme", "CELLMED USD MANUAL")
ONLY = _arg("--patient", "2041")

set_current_pharmacy(PHARMACY)
db = SessionLocal()
# THE PHARMACY IS STAMPED ONTO NEW ROWS BY A LISTENER BOUND TO THE SESSION,
# never by the model, so a raw SessionLocal() writes rows belonging to
# nobody. This probe's first two claims came out with pharmacy_id null -
# invisible to every tenant - and because Postgres treats nulls as distinct
# the per-pharmacy unique index on claim_number let both of them take
# CLM261200326. Neither was a fault in the product: `get_db` and
# `job_session` both register these, and 1,249 of production's 1,251 claims
# are stamped correctly. A probe that skips them is testing a session the
# product never uses.
tenancy.stamp(db)
branch_scope.stamp(db)

row = db.execute(sa.text("""
    select p.id from patients p join medical_aids a on a.id = p.medical_aid_id
    where p.pharmacy_id = :ph and a.name = :s
      and coalesce(p.medical_aid_number,'') <> ''
      and (:only = '' or p.id = cast(nullif(:only,'') as integer))
    order by p.id limit 1"""),
    {"ph": PHARMACY, "s": SCHEME, "only": ONLY}).first()
if row is None:
    sys.exit(f"no {SCHEME} patient at pharmacy {PHARMACY}")
patient = db.get(Patient, row.id)

print("=" * 74)
print("1. WHO, AND WHICH FUND THEY ANSWER ON")
print("=" * 74)
said = member_standing.look_up(db, patient, PROVIDER, fresh=True)
db.refresh(patient)
route = claim_switch.route_in(db, patient, "USD")
money, rate = currency.for_a_claim(db, patient)
fund = getattr(route, "funder", None)
print(f"   scheme on the record : {patient.medical_aid.name} "
      f"({patient.medical_aid.currency_code})")
print(f"   funder says          : {str(said.get('standing') or said.get('said'))[:60]}")
print(f"   fund they named      : {patient.funder_fund_code or '(none)'}")
print(f"   claim is addressed to: {getattr(fund, 'name', None) or getattr(route, 'said', '-')}")
print(f"   and denominated in   : {money}  (rate {rate})")

# WILL THEY EVEN TAKE A CLAIM WITH NO FINGERPRINT ON IT? Asked BEFORE
# anything is created, because the answer decides whether a refusal that
# follows is about the fix or about the member. Three claims were spent
# finding this out the other way round.
verdict = biometric_mode.decide(
    db, funder=fund, patient=patient,
    member_number=(patient.medical_aid_number or "").strip(),
    dependent_code=(getattr(patient, "medical_aid_dependant_code", "") or "").strip(),
    enrolment=(said.get("biometric") or {}),
    scheme_name=getattr(fund, "name", "") or patient.medical_aid.name)
print(f"   their print says    : "
      f"{str((said.get('biometric') or {}).get('state') or 'UNKNOWN')}")
print(f"   so the claim goes as: {verdict.get('mode')}")
print(f"   because             : {str(verdict.get('why') or '')[:150]}")

# A REAL MEDICINE THIS FUNDER'S KIND HAS PAID FOR, not the cheapest thing on
# the shelf. The cheapest was a loose mint: a claim for confectionery is
# meaningless as a test and is not a thing to put in front of an insurer.
# Albendazole is in stock, costs USD 2.00, and funders at this shop have
# approved it three times, so a rejection here would be about the fund or
# the member and not about a code they do not recognise.
MEDICINE = 461
prod = db.execute(sa.text(
    "select id, name, unit_price, quantity_on_hand from products "
    "where id = :i"), {"i": MEDICINE}).first()
who = db.execute(sa.text(
    "select id, full_name from users where pharmacy_id = :ph "
    "and coalesce(active, true) order by id limit 1"),
    {"ph": PHARMACY}).first()

# A PRESCRIBER THE FUNDER CAN IDENTIFY, OR THE CLAIM IS REFUSED FOR THAT
# ALONE. The first attempt at this probe was rejected by FLIMAS with "The
# claim did not name the practitioner who prescribed the medicine" - not a
# fault in the product but in this fixture, which wrote a script with no
# doctor on it. `claim_switch.prescriber` sends nothing at all rather than
# put the dispensary's own number in the practitioner's place, so a script
# with no prescriber is a claim with no prescriber. The one chosen here is
# the prescriber at this shop with an AHFoZ number who has written the most
# scripts, which makes them the prescriber this funder has already seen.
doc = db.execute(sa.text(
    """select d.id, d.name, d.ahfoz_number, count(r.id) as scripts
         from doctors d left join prescriptions r on r.doctor_id = d.id
        where d.pharmacy_id = :ph and coalesce(d.ahfoz_number,'') <> ''
          and coalesce(d.active, true)
        group by d.id, d.name, d.ahfoz_number
        order by scripts desc, d.id limit 1"""),
    {"ph": PHARMACY}).first()
if doc is None:
    sys.exit("no prescriber with an AHFoZ number at this pharmacy - the claim "
             "would be refused for not naming the practitioner")
print()
print(f"   medicine             : {prod.name} at {prod.unit_price}")
print(f"   dispensed by         : {who.full_name}")
print(f"   prescribed by        : {doc.name} (AHFoZ {doc.ahfoz_number}, "
      f"{doc.scripts} scripts)")
print(f"   shelf before         : {prod.quantity_on_hand}")

if not SEND:
    print()
    print("DRY RUN. Nothing was created, nothing was sent, nothing was")
    print("reversed. Re-run with --send to file this claim for real.")
    db.rollback(); db.close(); raise SystemExit(0)

print()
print("=" * 74)
print("2. FILING IT")
print("=" * 74)
user = db.get(User, who.id)
stamp = datetime.utcnow()
rx = Prescription(patient_id=patient.id, pharmacy_id=PHARMACY,
                  doctor_id=doc.id,
                  rx_number=f"LIVE{int(stamp.timestamp())}",
                  status="active", date_prescribed=stamp.date())
db.add(rx); db.flush()
# A DIAGNOSIS, BECAUSE A LINE WITHOUT ONE IS REFUSED. The second attempt
# was rejected by FLIMAS with "Diagnosis is required for each service item" -
# again this fixture and not the product, which then learned the rule and
# logged it. Z76.9 is not chosen from a textbook: it is the only ICD-10 code
# ever recorded against albendazole at this shop, and the commonest code
# here by a distance, so it is the diagnosis these funders have in fact
# been accepting.
item = PrescriptionItem(prescription_id=rx.id, product_id=prod.id,
                        quantity=1, repeats_allowed=0, repeats_used=0,
                        icd10_code="Z76.9")
db.add(item); db.flush()
# A SALE THE TILL HAS NOT YET TAKEN MONEY FOR, which is what a claim is
# raised against. The first attempt wrote `completed` with a `settled_at`,
# and `claim_capture._refuse_if_settled` rightly refused to reverse it:
# a sale already paid at the till is given back by a refund, not a reversal,
# because a reversal puts the stock back and leaves the money claimed. The
# real sequence at a counter is claim first, settle after the funder has
# answered - so this fixture stops where the claim is raised.
sale = Sale(sale_number=f"LIVE{int(stamp.timestamp())}", patient_id=patient.id,
            pharmacy_id=PHARMACY, branch_id=BRANCH, cashier_id=user.id,
            subtotal=float(prod.unit_price), vat_amount=0.0,
            total=float(prod.unit_price), status="pending",
            payment_method="medical_aid", agreed_payment="medical_aid",
            currency_code="USD", created_at=stamp)
db.add(sale); db.flush()
line = SaleItem(sale_id=sale.id, product_id=prod.id,
                prescription_item_id=item.id, quantity=1,
                unit_price=float(prod.unit_price),
                line_total=float(prod.unit_price), vat_rate=0.0,
                description=prod.name)
db.add(line); db.flush()
disp = Dispensing(prescription_item_id=item.id, dispensed_by_id=user.id,
                  sale_id=sale.id, quantity=1, pharmacy_id=PHARMACY,
                  dispensed_at=stamp, is_repeat=False,
                  pharmacist_initial="QA")
db.add(disp); db.flush()

# THE MEDICINE LEAVES THE SHELF, because the reversal puts it back.
# `helpers.return_sale_stock` restores one unit on the way out, so a fixture
# that never took one off would leave this product one unit richer than it
# started and the proof would have moved real stock. One off here, one on
# there, and the shelf reads the same at the end as at the start.
from app import helpers as _helpers                             # noqa: E402
_helpers.move_stock(db, db.get(Product, prod.id), -1, "sale", user.id,
                    reference=sale.sale_number, notes="live claim probe")
db.commit()
print(f"   script {rx.rx_number}, sale {sale.sale_number}, dispensing {disp.id}")

claim = claims_engine.submit_claim(db, sale, patient, user=user)
db.commit()
print()
print(f"   claim number   : {claim.claim_number}")
print(f"   status         : {claim.status}")
print(f"   asked          : {claim.currency_code} {claim.amount_claimed}")
print(f"   funder allowed : {claim.currency_code} {claim.amount_approved}")
print(f"   patient liable : {claim.patient_liable}")
print(f"   they said      : {str(getattr(claim, 'response_message', '') or '')[:120]}")

print()
print("=" * 74)
print("3. REVERSING IT")
print("=" * 74)
out = claim_capture.reverse(db, claim, reason="Engineering test of the "
                            "fund and currency fix; reversed immediately.",
                            user=user)
db.commit()
db.refresh(claim)
print(f"   funder said    : {str(out)[:200]}")
print(f"   reversed_at    : {claim.reversed_at}")

shelf = db.execute(sa.text("select quantity_on_hand from products where id=:i"),
                   {"i": prod.id}).scalar_one()
left = db.execute(sa.text("select status from sales where id=:i"),
                  {"i": sale.id}).scalar_one_or_none()
print(f"   shelf now      : {shelf}")
print(f"   sale status    : {left}")
db.close()
