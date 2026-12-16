"""For every claim line ever sent: was the code the funder's own, or ours?

A funder adjudicates on a NAPPI. Where a scheme has published nothing for a
medicine, `scheme_codes.for_products` sends the pharmacy's own catalogue
number instead and labels it "general". The funder cannot identify a medicine
from our catalogue number. This counts how often that happened, per scheme.

Read only. Prints no patient name, no membership number, no patient id.
"""
from __future__ import annotations
import io, json, os, pathlib, sys, collections


def _t():
    for l in io.open(pathlib.Path(__file__).resolve().parent / ".env",
                     encoding="utf-8", newline=""):
        if l.startswith("SEED_TARGET_URL="):
            return l.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("no SEED_TARGET_URL")


os.environ["DATABASE_URL"] = _t()
os.environ.setdefault("DB_CONNECT_TIMEOUT", "45")
import sqlalchemy as sa                                          # noqa: E402
from app.database import SessionLocal                            # noqa: E402
from app.tenancy import set_current_pharmacy                     # noqa: E402

set_current_pharmacy(5)
db = SessionLocal()

# Every code each scheme has ever published or been taught, as a set.
published = collections.defaultdict(set)
for r in db.execute(sa.text("""
    select medical_aid_id, trim(code) as code from scheme_product_codes""")).all():
    published[r.medical_aid_id].add(r.code)

# Every code the catalogue itself carries.
ours = {r.code for r in db.execute(sa.text("""
    select distinct trim(nappi_code) as code from products
     where pharmacy_id = 5 and coalesce(nappi_code,'') <> ''""")).all()}
print(f"catalogue carries {len(ours)} distinct codes; "
      f"{sum(len(v) for v in published.values())} scheme-specific codes on file")

rows = db.execute(sa.text("""
    select c.id, c.status, c.medical_aid_id, a.name as scheme, c.created_at,
           t.funder_id, t.status as wire, t.request_json
      from claims c
      join gateway_transactions t on t.transaction_id = c.capture_transaction_id
      left join medical_aids a on a.id = c.medical_aid_id
     where c.pharmacy_id = 5 and coalesce(t.request_json,'') <> ''
     order by c.created_at desc""")).all()
print(f"{len(rows)} filed claims with a stored request\n")

per_scheme = collections.defaultdict(lambda: collections.Counter())
overall = collections.Counter()
examples = collections.defaultdict(list)
for r in rows:
    try:
        req = json.loads(r.request_json)
    except Exception:
        continue
    for ln in (req.get("claim_lines") or []):
        code = (ln.get("nappi_code") or "").strip()
        name = (ln.get("description") or "")[:46]
        if not code:
            kind = "NO CODE AT ALL"
        elif code in published.get(r.medical_aid_id, ()):
            kind = "the funder's own"
        elif code in ours:
            kind = "OUR CATALOGUE NUMBER"
        else:
            kind = "neither - came from nowhere"
        overall[kind] += 1
        per_scheme[r.scheme or "(no scheme)"][kind] += 1
        if kind != "the funder's own" and len(examples[kind]) < 14:
            examples[kind].append(
                f"{r.created_at:%Y-%m-%d} {r.scheme or '?':<28.28} "
                f"{r.wire:<9} {code:<9} {name}")

print("=== every claim line ever filed at CareXpress, by where its code came from ===")
total = sum(overall.values())
for k, n in overall.most_common():
    print(f"  {k:<30} {n:>6} lines  {100*n/max(total,1):5.1f}%")

print("\n=== by scheme (schemes with any line not carrying the funder's own code) ===")
for scheme, c in sorted(per_scheme.items(), key=lambda kv: -sum(kv[1].values())):
    bad = sum(n for k, n in c.items() if k != "the funder's own")
    if not bad:
        continue
    print(f"  {scheme[:40]:<41} " + ", ".join(f"{k}={n}" for k, n in c.most_common()))

print("\n=== the lines a funder could not identify us from ===")
for k, lines in examples.items():
    print(f"  -- {k} --")
    for l in lines:
        print(f"     {l}")
