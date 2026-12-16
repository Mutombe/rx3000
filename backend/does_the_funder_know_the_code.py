"""Does the funder come back with a benefit for the code we sent?

NH263's consumableResponse carries `benefitCode`. If a code the funder
published returns a real benefit and a code out of our own catalogue returns
UNK, then UNK is the funder saying "I do not know this medicine", and the
fallback in `scheme_codes.for_products` is what puts it there.

Read only. No patient identifiers printed.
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
from app.tenancy import set_current_pharmacy, unscoped           # noqa: E402

set_current_pharmacy(5)
db = SessionLocal()

published = collections.defaultdict(set)
for r in db.execute(sa.text(
        "select medical_aid_id, trim(code) as code from scheme_product_codes")).all():
    published[r.medical_aid_id].add(r.code)

rows = db.execute(sa.text("""
    select c.medical_aid_id, a.name as scheme, t.funder_id,
           t.request_json, t.response_json
      from claims c
      join gateway_transactions t on t.transaction_id = c.capture_transaction_id
      left join medical_aids a on a.id = c.medical_aid_id
     where c.pharmacy_id = 5 and coalesce(t.response_json,'') <> ''""")).all()

pairs = collections.Counter()
by_benefit = collections.defaultdict(lambda: collections.Counter())
line_msgs = collections.Counter()
for r in rows:
    try:
        req = json.loads(r.request_json or "{}")
        resp = json.loads(r.response_json or "{}")
    except Exception:
        continue
    sent = {}
    for ln in (req.get("claim_lines") or []):
        code = (ln.get("nappi_code") or "").strip()
        if code:
            sent[code] = ln
    data = ((resp.get("their_reply") or {}).get("data") or {}).get("response") or {}
    for svc in (data.get("serviceResponse") or []):
        for con in (svc.get("consumableResponse") or []):
            code = str(con.get("code") or "").strip()
            benefit = str(con.get("benefitCode") or "(none)")
            origin = ("the funder's own" if code in published.get(r.medical_aid_id, ())
                      else "ours or unknown")
            pairs[(origin, benefit)] += 1
            by_benefit[r.funder_id][benefit] += 1
            for m in (con.get("message") or []):
                line_msgs[(origin, str(m.get("code")), str(m.get("description"))[:60])] += 1

print("=== what came back, by where the code we sent came from ===")
for (origin, benefit), n in sorted(pairs.items(), key=lambda kv: -kv[1]):
    print(f"  {origin:<18} benefitCode={benefit:<18} {n} lines")

print("\n=== benefitCode by funder ===")
for f, c in sorted(by_benefit.items()):
    print(f"  {f:<14} " + ", ".join(f"{k}={n}" for k, n in c.most_common(6)))

print("\n=== what the funder said about the line itself ===")
for (origin, code, desc), n in sorted(line_msgs.items(), key=lambda kv: -kv[1])[:20]:
    print(f"  {origin:<18} {code:<6} {desc:<60} {n}")

print("\n=== is the ingredient split used anywhere at all? ===")
with unscoped():
    for r in db.execute(sa.text("""
        select pharmacy_id, count(*) as rows,
               count(distinct prescription_item_id) as lines,
               min(created_at) as first, max(created_at) as last
          from claim_components group by 1 order by 1""")).all():
        print(f"  pharmacy {r.pharmacy_id}: {r.rows} components over {r.lines} "
              f"script lines, {r.first} .. {r.last}")
    n = db.execute(sa.text("select count(*) from claim_components")).scalar()
    print(f"  {n} component rows in the whole database")
