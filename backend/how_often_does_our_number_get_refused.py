"""Refusal rate per claim line, by whether the code was the funder's or ours.

Read only. No patient identifiers.
"""
from __future__ import annotations
import collections, io, json, os, pathlib, sys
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

published = collections.defaultdict(set)
for r in db.execute(sa.text(
        "select medical_aid_id, trim(code) as code from scheme_product_codes")).all():
    published[r.medical_aid_id].add(r.code)

#: The messages that are ABOUT THE CODE, as NH263's funders actually word
#: them. Not every refusal: a biometric refusal or a tariff ceiling says
#: nothing about whether the medicine was identified.
ABOUT_THE_CODE = ("A21", "14", "40")

rows = db.execute(sa.text("""
    select c.medical_aid_id, t.request_json, t.response_json
      from claims c
      join gateway_transactions t on t.transaction_id = c.capture_transaction_id
     where c.pharmacy_id = 5 and coalesce(t.response_json,'') <> ''
       and coalesce(t.request_json,'') <> ''""")).all()

seen = collections.Counter()
hit = collections.Counter()
words = collections.defaultdict(collections.Counter)
for r in rows:
    try:
        resp = json.loads(r.response_json)
    except Exception:
        continue
    data = ((resp.get("their_reply") or {}).get("data") or {}).get("response") or {}
    for svc in (data.get("serviceResponse") or []):
        for con in (svc.get("consumableResponse") or []):
            code = str(con.get("code") or "").strip()
            if not code:
                continue
            whose = ("theirs" if code in published.get(r.medical_aid_id, ())
                     else "ours")
            seen[whose] += 1
            for m in (con.get("message") or []):
                mc = str(m.get("code") or "")
                if mc in ABOUT_THE_CODE:
                    hit[whose] += 1
                    words[whose][f"{mc} {str(m.get('description'))[:52]}"] += 1
                    break

print("=== claim lines the funder answered on, and whether the medicine was "
      "identified ===")
for whose in ("theirs", "ours"):
    n, k = seen[whose], hit[whose]
    label = ("a code the funder published" if whose == "theirs"
             else "our own catalogue number")
    print(f"  {label:<30} {n:>5} lines, {k:>4} answered with a complaint "
          f"about the code  ({100*k/max(n,1):4.1f}%)")
    for w, c in words[whose].most_common(5):
        print(f"      {c:>4}  {w}")
