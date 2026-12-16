"""File a real claim billing a combination as its two ingredients, per scheme.

WHAT THIS DOES TO PRODUCTION. For each scheme named below it creates a
prescription, a dispensing and a sale for one real CareXpress patient, marks
the line as billed to the funder as its two ingredients, files a real claim
with NH263, prints EVERY line the funder answered on, then reverses it.

WHAT IT IS FOR. To find out whether billing a combination as its parts is
accepted, and whether the funder recognises the codes we send for the parts -
which is the question behind "the medical aid said they received a code for
an unidentifiable drug".

HONEST RISK. A reversal is not guaranteed to clear at the funder: a BonVie
line stayed consumed after a reversal they confirmed. Each run spends one
line of one member's benefit per scheme.

    python -E a_claim_billed_as_its_ingredients.py                 # dry run
    python -E a_claim_billed_as_its_ingredients.py --send          # for real
    python -E a_claim_billed_as_its_ingredients.py --send --only "FMH USD MANUAL"
    python -E a_claim_billed_as_its_ingredients.py --send --whole  # bill it as itself
"""
from __future__ import annotations
import io, os, pathlib, sys, traceback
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
from app.models import (ClaimComponent, Dispensing, Patient,     # noqa: E402
                        Prescription, PrescriptionItem, Product, Sale,
                        SaleItem, User)
from app.services import (biometric_mode, claim_capture,         # noqa: E402
                          claims_engine, claim_switch, currency,
                          member_standing, scheme_codes)
from app import branch_scope, helpers, tenancy                   # noqa: E402
from app.tenancy import set_current_pharmacy                     # noqa: E402

SEND = "--send" in sys.argv
WHOLE = "--whole" in sys.argv          # bill it as itself, for the comparison
PHARMACY, BRANCH = 5, 5
PROVIDER = {"ahfoz_number": "270822"}

#: THE COMBINATION, AND THE TWO MEDICINES IT IS MADE OF.
#:
#: AMLOTEL 10/40 is amlodipine 10mg and telmisartan 40mg in one tablet. It is
#: the medicine that started this: filed on FMH USD MANUAL on 15 December
#: 2026 carrying 12956, which is this pharmacy's own catalogue number and not
#: a code First Mutual publish, and refused. 331 packs on the shelf, so the
#: test does not take the last one.
PARENT = 635
#: Chosen because the funders code them. Amlodipine 10mg 30s is coded by 38
#: schemes and telmisartan 40mg by 54, which is what makes this a test of
#: whether the SPLIT is accepted rather than a second test of a missing code.
PARTS = [(607, "amlodipine 10mg"), (17499, "telmisartan 40mg")]
#: ANY PACK OF THE SAME MEDICINE WILL DO, AND WHICH ONE IS THE SCHEME'S
#: CHOICE, NOT OURS. A funder publishes against a pack, so this catalogue's
#: eleven amlodipine 10mg rows are coded by between 0 and 79 schemes each.
#: Fixing on one pack skipped six schemes that code a different pack of the
#: same tablet - which would have read as "this scheme cannot be tested"
#: when it was only this fixture picking the wrong box. So the pack is
#: searched for, per scheme, by what the medicine is.
LIKE = {607: "amlodipine 10mg%", 17499: "telmisartan 40mg%"}

#: One membership per scheme that this counter has actually been PAID for,
#: from `who_gets_paid_here.py`. A refusal on a member whose funder refuses
#: everything from this counter would say nothing about the split.
SUBJECTS = [
    ("CIMAS USD MANUAL", 115617),
    ("ALLIANCE USD MANUAL", 4850),
    ("FIRST MUTUAL HEALTH ZWG", 115587),
    ("FMH USD MANUAL", 15746),
    ("PSMAS", 115603),
    ("GENERATION HEALTH", 115605),
    ("CELLMED USD MANUAL", 2041),
    ("FLIMAS MANUAL", 975),
    ("NYARADZO MEDICAL AID", 115590),
    ("CELLMED ZWL MANUAL", 804),
    ("FBC USD MANUAL", 115620),
    ("FLIMAS (USD)", 1090),
    ("BONVIE USD MANUAL", 9114),
    ("MAISHA HEALTH MANUAL", 112072),
    ("FMH GOLD USD BIOMETRIC", 2211),
    ("GENERATION HEALTH FUND (USD)", 111975),
    ("MAISHA ECOSURE HEALTH FUND USD FUNDS", 112004),
    ("FBC HOLDINGS SELF - MANAGED FUND (USD)", 19858),
    ("CELLMED PREMIUM (USD)", 5090),
    ("FBC USD BIOMETRIC", 111639),
]
only = None
if "--only" in sys.argv and len(sys.argv) > sys.argv.index("--only") + 1:
    only = sys.argv[sys.argv.index("--only") + 1]
    SUBJECTS = [s for s in SUBJECTS if s[0] == only]
    if not SUBJECTS:
        sys.exit(f"no subject for {only!r}")

set_current_pharmacy(PHARMACY)
db = SessionLocal()
tenancy.stamp(db)
branch_scope.stamp(db)

prod = db.get(Product, PARENT)
who = db.execute(sa.text(
    "select id, full_name from users where pharmacy_id = :ph "
    "and coalesce(active, true) order by id limit 1"), {"ph": PHARMACY}).first()
doc = db.execute(sa.text(
    """select d.id, d.name, d.ahfoz_number, count(r.id) as scripts
         from doctors d left join prescriptions r on r.doctor_id = d.id
        where d.pharmacy_id = :ph and coalesce(d.ahfoz_number,'') <> ''
          and coalesce(d.active, true)
        group by d.id, d.name, d.ahfoz_number
        order by scripts desc, d.id limit 1"""), {"ph": PHARMACY}).first()
user = db.get(User, who.id)

print("=" * 78)
print(f"BILLING {prod.name} AS ITS INGREDIENTS" if not WHOLE
      else f"BILLING {prod.name} AS ITSELF (the comparison)")
print("=" * 78)
print(f"  parent        : {prod.id} {prod.name} at {prod.unit_price}, "
      f"shelf {prod.quantity_on_hand}")
for pid, label in PARTS:
    p = db.get(Product, pid)
    print(f"  ingredient    : {p.id} {p.name} ({label})")
print(f"  prescriber    : {doc.name} (AHFoZ {doc.ahfoz_number})")
print(f"  dispensed by  : {who.full_name}")
print(f"  schemes       : {len(SUBJECTS)}")
print()


def parts_for(aid_id: int) -> list[tuple[int, str, str, str]]:
    """The ingredient products this scheme has a code for, and the code.

    The preferred pack first, then any other pack of the same medicine this
    scheme has published against.
    """
    out = []
    for pid, label in PARTS:
        codes = scheme_codes.for_products(db, aid_id, [pid])
        pick, got = pid, codes.get(pid) or {}
        if got.get("origin") != scheme_codes.SCHEME:
            alt = db.execute(sa.text("""
                select c.product_id, c.code from scheme_product_codes c
                  join products p on p.id = c.product_id
                 where c.medical_aid_id = :a and p.pharmacy_id = :ph
                   and p.name ilike :like and coalesce(c.code,'') <> ''
                 order by p.quantity_on_hand desc, p.id limit 1"""),
                {"a": aid_id, "ph": PHARMACY, "like": LIKE[pid]}).first()
            if alt is not None:
                pick = alt.product_id
                got = {"code": alt.code, "origin": scheme_codes.SCHEME}
        out.append((pick, label, got.get("code", ""), got.get("origin", "none")))
    return out


def run(scheme: str, patient_id: int) -> None:
    print("-" * 78)
    print(f"{scheme}  (patient {patient_id})")
    print("-" * 78)
    patient = db.get(Patient, patient_id)
    if patient is None or patient.medical_aid is None:
        print("   no such patient at this pharmacy"); return
    aid = patient.medical_aid

    on_the_parent = scheme_codes.for_products(db, aid.id, [PARENT]).get(PARENT) or {}
    print(f"   this scheme's code for the combination: "
          f"{on_the_parent.get('code') or '(none)'} "
          f"[{on_the_parent.get('origin')}] - {on_the_parent.get('source') or ''}")
    chosen = parts_for(aid.id)
    for pid, label, code, origin in chosen:
        print(f"   {label:<18} product {pid:<6} code {code or '(none)':<9} [{origin}]")
    if not WHOLE and any(o != scheme_codes.SCHEME for _, _, _, o in chosen):
        print("   SKIPPED: this scheme publishes no code for an ingredient, so a "
              "split would send our own number again")
        return

    said = member_standing.look_up(db, patient, PROVIDER, fresh=True)
    db.refresh(patient)
    route = claim_switch.route_in(db, patient, "USD")
    money, rate = currency.for_a_claim(db, patient)
    fund = getattr(route, "funder", None)
    verdict = biometric_mode.decide(
        db, funder=fund, patient=patient,
        member_number=(patient.medical_aid_number or "").strip(),
        dependent_code=(getattr(patient, "medical_aid_dependant_code", "") or "").strip(),
        enrolment=(said.get("biometric") or {}),
        scheme_name=getattr(fund, "name", "") or aid.name)
    print(f"   fund            : {getattr(fund, 'name', None) or getattr(route, 'said', '-')}")
    print(f"   money           : {money} (rate {rate})")
    print(f"   standing        : {str(said.get('standing') or said.get('said'))[:54]}")
    print(f"   claim goes as   : {verdict.get('mode')}")

    if not SEND:
        print("   DRY RUN - nothing created, nothing sent.")
        return

    stamp = datetime.utcnow()
    tag = f"ING{int(stamp.timestamp())}{patient_id % 1000}"
    rx = Prescription(patient_id=patient.id, pharmacy_id=PHARMACY,
                      doctor_id=doc.id, rx_number=tag, status="active",
                      date_prescribed=stamp.date())
    db.add(rx); db.flush()
    item = PrescriptionItem(prescription_id=rx.id, product_id=prod.id,
                            quantity=1, repeats_allowed=0, repeats_used=0,
                            icd10_code="I10")
    db.add(item); db.flush()
    if not WHOLE:
        half = round(float(prod.unit_price) / 2.0, 2)
        for position, (pid, _label, _code, _origin) in enumerate(chosen, start=1):
            db.add(ClaimComponent(prescription_item_id=item.id, product_id=pid,
                                  quantity=1.0, amount=half, position=position,
                                  created_by_id=user.id))
    sale = Sale(sale_number=tag, patient_id=patient.id, pharmacy_id=PHARMACY,
                branch_id=BRANCH, cashier_id=user.id,
                subtotal=float(prod.unit_price), vat_amount=0.0,
                total=float(prod.unit_price), status="pending",
                payment_method="medical_aid", agreed_payment="medical_aid",
                currency_code="USD", created_at=stamp)
    db.add(sale); db.flush()
    db.add(SaleItem(sale_id=sale.id, product_id=prod.id,
                    prescription_item_id=item.id, quantity=1,
                    unit_price=float(prod.unit_price),
                    line_total=float(prod.unit_price), vat_rate=0.0,
                    description=prod.name))
    disp = Dispensing(prescription_item_id=item.id, dispensed_by_id=user.id,
                      sale_id=sale.id, quantity=1, pharmacy_id=PHARMACY,
                      dispensed_at=stamp, is_repeat=False,
                      pharmacist_initial="QA")
    db.add(disp)
    helpers.move_stock(db, db.get(Product, PARENT), -1, "sale", user.id,
                       reference=sale.sale_number,
                       notes="ingredient billing probe")
    db.commit()

    claim = claims_engine.submit_claim(db, sale, patient, user=user)
    db.commit()
    print(f"   >> claim {claim.claim_number}: {claim.status}  asked "
          f"{claim.currency_code} {claim.amount_claimed}  allowed "
          f"{claim.amount_approved}  patient {claim.patient_liable}")
    print(f"   >> they said: {str(getattr(claim, 'response_message', '') or '')[:300]}")

    sent = db.execute(sa.text(
        "select request_json, response_json from gateway_transactions "
        "where transaction_id = :t"),
        {"t": claim.capture_transaction_id}).first()
    if sent:
        import json
        try:
            req = json.loads(sent.request_json or "{}")
            for ln in (req.get("claim_lines") or []):
                print(f"      sent line {ln.get('line_number')}: "
                      f"code={ln.get('nappi_code') or '(blank)':<9} "
                      f"{(ln.get('description') or '')[:40]:<41} "
                      f"{ln.get('quantity')} @ {ln.get('total_price')}")
        except Exception:
            pass
        try:
            data = ((json.loads(sent.response_json or "{}").get("their_reply")
                     or {}).get("data") or {}).get("response") or {}
            for svc in (data.get("serviceResponse") or []):
                for con in (svc.get("consumableResponse") or []):
                    msgs = "; ".join(
                        f"{m.get('code')} {m.get('description')}"
                        for m in (con.get("message") or []))
                    print(f"      they answered code={con.get('code')} "
                          f"benefit={con.get('benefitCode')} "
                          f"paid={((con.get('totalValues') or {}).get('nettAmount'))} "
                          f"| {msgs[:120]}")
        except Exception:
            pass

    out = claim_capture.reverse(db, claim, reason="Engineering test of billing "
                                "a combination as its ingredients; reversed "
                                "immediately.", user=user)
    db.commit()
    db.refresh(claim)
    print(f"   << reversed: {str(out)[:160]}  at {claim.reversed_at}")


for scheme, patient_id in SUBJECTS:
    try:
        run(scheme, patient_id)
    except Exception:
        db.rollback()
        print("   FAILED:")
        for l in traceback.format_exc().strip().splitlines()[-4:]:
            print(f"     {l}")
    print()

shelf = db.execute(sa.text("select quantity_on_hand from products where id=:i"),
                   {"i": PARENT}).scalar_one()
print(f"shelf for {prod.name}: {shelf}")
db.close()
