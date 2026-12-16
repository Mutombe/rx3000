"""The funder's own answer on the lines whose code was ours, not theirs.

Read only. Prints only message text, codes and amounts - never a name, a
membership number or a patient id.
"""
from __future__ import annotations
import io, json, os, pathlib, re, sys, collections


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

print("=== 1. the AMLOTEL claim on FMH, 15 December ===")
for r in db.execute(sa.text("""
    select c.id, c.status, c.created_at, c.response_message, a.name as scheme,
           t.funder_id, t.status as wire, t.error_code, t.http_status,
           t.request_json, t.response_json
      from claims c
      join gateway_transactions t on t.transaction_id = c.capture_transaction_id
      left join medical_aids a on a.id = c.medical_aid_id
     where c.pharmacy_id = 5
       and t.request_json ilike '%AMLOTEL%'
     order by c.created_at desc limit 6""")).all():
    print(f"\n  claim {r.id} {r.created_at:%Y-%m-%d %H:%M} {r.scheme} "
          f"-> {r.funder_id} wire={r.wire} err={r.error_code or '-'} "
          f"http={r.http_status}")
    print(f"  our screen said: {(r.response_message or '')[:300]}")
    req = json.loads(r.request_json)
    for ln in (req.get("claim_lines") or []):
        print(f"    sent  code={ln.get('nappi_code'):<9} "
              f"{(ln.get('description') or '')[:52]}  "
              f"{ln.get('total_price')}")
    try:
        resp = json.loads(r.response_json or "{}")
    except Exception:
        resp = {}
    said = []

    def walk(n, path=""):
        if isinstance(n, dict):
            for k, v in n.items():
                if isinstance(v, (dict, list)):
                    walk(v, f"{path}{k}.")
                elif isinstance(v, str) and v.strip() and (
                        re.search(r"message|reason|description|status|code|error",
                                  k, re.I)):
                    said.append(f"{path}{k} = {v[:160]}")
        elif isinstance(n, list):
            for i, v in enumerate(n):
                walk(v, f"{path}{i}.")

    walk(resp)
    seen = set()
    for s in said:
        if s not in seen:
            seen.add(s)
            print(f"    they said  {s}")

print("\n\n=== 2. the 'came from nowhere' codes - where were they really from? ===")
rows = db.execute(sa.text("""
    select c.medical_aid_id, t.request_json
      from claims c
      join gateway_transactions t on t.transaction_id = c.capture_transaction_id
     where c.pharmacy_id = 5 and coalesce(t.request_json,'') <> ''""")).all()
published = collections.defaultdict(set)
for r in db.execute(sa.text(
        "select medical_aid_id, trim(code) as code from scheme_product_codes")).all():
    published[r.medical_aid_id].add(r.code)
any_scheme = set().union(*published.values()) if published else set()
ours = {r.code for r in db.execute(sa.text("""
    select distinct trim(nappi_code) as code from products
     where coalesce(nappi_code,'') <> ''""")).all()}
buckets = collections.Counter()
for r in rows:
    try:
        req = json.loads(r.request_json)
    except Exception:
        continue
    for ln in (req.get("claim_lines") or []):
        code = (ln.get("nappi_code") or "").strip()
        if not code or code in published.get(r.medical_aid_id, ()):
            continue
        if code in ours:
            buckets["our catalogue, any pharmacy"] += 1
        elif code in any_scheme:
            buckets["ANOTHER scheme's published code"] += 1
        else:
            buckets["on file nowhere at all now"] += 1
for k, n in buckets.most_common():
    print(f"  {k:<36} {n} lines")

print("\n=== 3. how big is the gap, measured on what is actually dispensed ===")
r = db.execute(sa.text("""
    with claimed as (
      select distinct c.medical_aid_id, si.product_id
        from claims c
        join sales s on s.id = c.sale_id
        join sale_items si on si.sale_id = s.id
       where c.pharmacy_id = 5 and si.product_id is not null
    )
    select count(*) as pairs,
           count(*) filter (where spc.id is not null) as funder_has_a_code,
           count(*) filter (where spc.id is null
                              and coalesce(p.nappi_code,'') <> '') as ours_stood_in,
           count(*) filter (where spc.id is null
                              and coalesce(p.nappi_code,'') = '') as nothing_at_all
      from claimed cl
      join products p on p.id = cl.product_id
      left join scheme_product_codes spc
             on spc.medical_aid_id = cl.medical_aid_id
            and spc.product_id = cl.product_id""")).one()
print(f"  {r.pairs} (scheme, medicine) pairs have been claimed at CareXpress")
print(f"    {r.funder_has_a_code} the funder published or was taught a code for")
print(f"    {r.ours_stood_in} went out carrying OUR catalogue number")
print(f"    {r.nothing_at_all} had no code at all")
