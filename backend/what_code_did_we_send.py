"""What drug code every filed claim actually carried, and where it came from.

Read only. Prints no patient name and no membership number.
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

print("=== 1. the catalogue's own NAPPI field, pharmacy 5 ===")
for r in db.execute(sa.text("""
    select case when coalesce(nappi_code,'') = '' then 'blank'
                else length(trim(nappi_code))::text || ' chars' end as shape,
           count(*) as products
      from products where pharmacy_id = 5
     group by 1 order by 2 desc limit 14""")).all():
    print(f"  {r.shape:<12} {r.products}")

print("\n=== 2. what each funder has published to us (scheme_product_codes) ===")
for r in db.execute(sa.text("""
    select a.name as scheme, count(*) as codes,
           count(*) filter (where c.source ilike '%published list%') as from_list,
           count(*) filter (where c.source ilike '%counter%') as typed
      from scheme_product_codes c join medical_aids a on a.id = c.medical_aid_id
     group by 1 order by 2 desc limit 25""")).all():
    print(f"  {r.scheme[:44]:<45} {r.codes:>7} codes  list {r.from_list:>6}  typed {r.typed}")
tot = db.execute(sa.text("select count(*) from scheme_product_codes")).scalar()
print(f"  TOTAL {tot} scheme-specific codes across all schemes")

print("\n=== 3. every claim call, what code went on the wire ===")
rows = db.execute(sa.text("""
    select t.id, t.transaction_id, t.funder_id, t.status, t.error_code,
           t.http_status, t.created_at, t.filed_as_test, t.request_json,
           t.response_json
      from gateway_transactions t
     where t.pharmacy_id = 5 and t.kind = 'claim'
       and coalesce(t.request_json,'') <> ''
     order by t.created_at desc limit 400""")).all()
print(f"  {len(rows)} claim calls with a stored request")

shapes = collections.Counter()
per_funder = collections.defaultdict(lambda: collections.Counter())
recent = []
for r in rows:
    try:
        req = json.loads(r.request_json)
    except Exception:
        continue
    codes = []
    def walk(node):
        if isinstance(node, dict):
            if node.get("codeSet") == "N":
                codes.append((node.get("code") or "").strip())
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(req)
    for c in codes:
        k = "blank" if not c else f"{len(c)} chars"
        shapes[k] += 1
        per_funder[r.funder_id][k] += 1
    if len(recent) < 12:
        recent.append((r.created_at, r.funder_id, r.status, r.error_code, codes))

print("  code lengths on the wire, all funders:")
for k, n in shapes.most_common():
    print(f"    {k:<10} {n} lines")
print("  by funder:")
for f, c in sorted(per_funder.items()):
    print(f"    {f:<16} " + ", ".join(f"{k}:{n}" for k, n in c.most_common()))

print("\n=== 4. the most recent calls, newest first ===")
for at, f, st, ec, codes in recent:
    print(f"  {at:%Y-%m-%d %H:%M} {f:<14} {st:<12} {ec or '-':<10} codes={codes}")

print("\n=== 5. any claim where a line went out with no code at all ===")
print("  (counted above as 'blank')")

print("\n=== 6. combination billing in use ===")
r = db.execute(sa.text("""
    select count(*) as rows, count(distinct prescription_item_id) as lines
      from claim_components where pharmacy_id = 5""")).one()
print(f"  {r.rows} component rows over {r.lines} script lines at pharmacy 5")
