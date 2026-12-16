"""How many settled sales the cash office counts at more than was taken.

Read only. A sale with no SaleTender rows falls to the `simple` branch of
`cashup.system_totals`, which sums `Sale.total` for anything `paid`. That is
the right figure for an ordinary cash sale and the wrong one for a claimed
sale, where the patient hands over the shortfall and the aid owes the rest.
"""
import io, os, sys
from sqlalchemy import text
def _t():
    for l in io.open(".env", encoding="utf-8", newline="").read().splitlines():
        if l.startswith("SEED_TARGET_URL="):
            return l.split("=", 1)[1].strip()
    sys.exit("no SEED_TARGET_URL")
os.environ["DATABASE_URL"] = _t()

from app import tenancy                                   # noqa: E402
from app.database import SessionLocal                     # noqa: E402

tok = tenancy.set_current_pharmacy(5)
try:
    db = SessionLocal(); tenancy.stamp(db)
    rows = db.execute(text("""
        SELECT s.branch_id,
               count(*)                                         AS sales,
               sum(s.total)                                     AS counted,
               sum(coalesce(s.amount_tendered, 0))              AS taken,
               sum(s.total - coalesce(s.amount_tendered, 0))     AS phantom,
               min(s.created_at)::date                          AS first_day,
               max(s.created_at)::date                          AS last_day
          FROM sales s
         WHERE s.pharmacy_id = 5
           AND s.status = 'paid'
           AND NOT EXISTS (SELECT 1 FROM sale_tenders t WHERE t.sale_id = s.id)
           AND coalesce(s.amount_tendered, 0) < s.total - 0.01
         GROUP BY s.branch_id ORDER BY 5 DESC
    """)).fetchall()
    print("SETTLED SALES WITH NO TENDER BREAKDOWN THAT TOOK LESS THAN THEIR TOTAL")
    print(f"{'branch':>7} {'sales':>6} {'counted':>12} {'taken':>12} {'phantom':>12}  window")
    tp = tc = tt = 0.0; ts = 0
    for b, n, c, tk, ph, d1, d2 in rows:
        print(f"{b:>7} {n:>6} {float(c):>12.2f} {float(tk):>12.2f} "
              f"{float(ph):>12.2f}  {d1} .. {d2}")
        ts += n; tc += float(c); tt += float(tk); tp += float(ph)
    print(f"{'ALL':>7} {ts:>6} {tc:>12.2f} {tt:>12.2f} {tp:>12.2f}")

    print("\nHOW MANY OF THOSE CARRY A CLAIM")
    r = db.execute(text("""
        SELECT count(*) FILTER (WHERE c.id IS NOT NULL) AS with_claim,
               count(*) FILTER (WHERE c.id IS NULL)     AS without,
               sum(s.total - coalesce(s.amount_tendered,0))
                 FILTER (WHERE c.id IS NOT NULL)        AS claim_phantom
          FROM sales s
          LEFT JOIN LATERAL (SELECT 1 AS id FROM claims cl
                             WHERE cl.sale_id = s.id LIMIT 1) c ON TRUE
         WHERE s.pharmacy_id = 5 AND s.status = 'paid'
           AND NOT EXISTS (SELECT 1 FROM sale_tenders t WHERE t.sale_id = s.id)
           AND coalesce(s.amount_tendered,0) < s.total - 0.01
    """)).one()
    print(f"  with a claim    {r[0]}   phantom {float(r[2] or 0):.2f}")
    print(f"  without a claim {r[1]}")

    print("\nDO CLAIMED SALES EVER GET TENDER ROWS?")
    r = db.execute(text("""
        SELECT count(*) FILTER (WHERE t.id IS NOT NULL) AS has_tenders,
               count(*) FILTER (WHERE t.id IS NULL)     AS none
          FROM sales s
          JOIN LATERAL (SELECT 1 FROM claims cl WHERE cl.sale_id = s.id LIMIT 1) cc ON TRUE
          LEFT JOIN LATERAL (SELECT 1 AS id FROM sale_tenders t2
                             WHERE t2.sale_id = s.id LIMIT 1) t ON TRUE
         WHERE s.pharmacy_id = 5 AND s.status IN ('paid','part_paid')
    """)).one()
    print(f"  claimed sales with tender rows {r[0]}, without {r[1]}")

    print("\nTHE OPEN AND RECENT SHIFTS")
    rows = db.execute(text("""
        SELECT s.shift_id, s.branch_id, count(*),
               sum(s.total - coalesce(s.amount_tendered,0)) AS phantom
          FROM sales s
         WHERE s.pharmacy_id = 5 AND s.status = 'paid'
           AND NOT EXISTS (SELECT 1 FROM sale_tenders t WHERE t.sale_id = s.id)
           AND coalesce(s.amount_tendered,0) < s.total - 0.01
           AND s.created_at > now() - interval '3 days'
         GROUP BY 1,2 ORDER BY 4 DESC
    """)).fetchall()
    for sh, b, n, ph in rows:
        print(f"  shift {sh} branch {b}: {n} sales, drawer counted "
              f"{float(ph):.2f} over")
    db.close()
finally:
    tenancy.reset_current_pharmacy(tok)
