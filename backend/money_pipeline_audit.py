"""Walk the money from the till to the cash office and check it adds up.

WHAT THIS IS FOR

Money enters at a counter as a sale - a prescription or an over-the-counter
item - and is handed over in one or more currencies. Each hand-over is a
`SaleTender` carrying the amount AS HANDED OVER, the rate used, and the value
in the base currency. The drawer it went into is a `Shift`. At the end of the
run somebody counts the drawer, `cashup.reconcile` compares the count to what
the system saw, and the answer is stamped on the shift, where the cash office
reads it.

Every join in that chain is a place a figure can be right on one side and
wrong on the other. This reads the live data and checks each one, rather than
reasoning about the code that wrote it.

IT WRITES NOTHING. Read-only, by construction: no commit, no flush, and the
only session it opens is a plain query session.

    python -E money_pipeline_audit.py            # CareXpress, every branch
    python -E money_pipeline_audit.py --days 60
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent

PHARMACY = 5
# A cent. Anything at or under this is rounding, not a fault: every figure in
# the chain is rounded to 2dp at least twice on its way through.
CENT = 0.011


def target_url() -> str:
    for line in (HERE / ".env").read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("No SEED_TARGET_URL in backend/.env")


def money(x: float) -> str:
    return f"{x:,.2f}"


def heading(text: str) -> None:
    print()
    print(text)
    print("-" * len(text))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=120)
    ap.add_argument("--pharmacy", type=int, default=PHARMACY)
    args = ap.parse_args()

    os.environ["DATABASE_URL"] = target_url()
    sys.path.insert(0, str(HERE))

    from app import tenancy
    from app.database import SessionLocal
    from app.models import (AccountPayment, Branch, ExchangeRate,
                            PaymentInstrument, Sale, SaleTender, Shift, User)
    from app.services import cashup
    from sqlalchemy import func

    db = SessionLocal()
    tenancy.set_current_pharmacy(args.pharmacy)
    since = datetime.utcnow() - timedelta(days=args.days)

    branches = {b.id: b.name for b in db.query(Branch).all()}
    base = cashup._base_code()
    print(f"Base currency: {base}   window: last {args.days} days   "
          f"pharmacy {args.pharmacy}")

    faults: list[str] = []

    # ---------------------------------------------------------------- 1 ----
    # THE RATE. `amount_in_base` must equal `amount / rate_used`, because
    # `rate_used` is units of this currency per unit of base. A tender that
    # disagrees with its own rate is money mis-valued at the moment it was
    # taken, and nothing downstream can detect it: every later figure is
    # computed FROM `amount_in_base`.
    heading("1. Does every tender agree with its own rate?")
    rows = (db.query(SaleTender)
              .join(Sale, Sale.id == SaleTender.sale_id)
              .filter(Sale.created_at >= since).all())
    print(f"{len(rows):,} tender(s) in the window")

    off_rate, no_rate, unit_rate = [], [], []
    for t in rows:
        amount = float(t.amount or 0.0)
        rate = float(t.rate_used or 0.0)
        in_base = float(t.amount_in_base or 0.0)
        cur = (t.currency_code or "").upper()
        if rate <= 0:
            no_rate.append(t)
            continue
        if abs(amount / rate - in_base) > max(CENT, abs(in_base) * 0.005):
            off_rate.append((t, amount / rate, in_base))
        # A FOREIGN TENDER AT 1.0 is the quiet one. It converts ZiG at par
        # with the dollar, so the drawer is overstated by the whole spread and
        # every total above it inherits that.
        if cur and cur != base and abs(rate - 1.0) < 1e-9 and abs(amount) > 0:
            unit_rate.append(t)

    if no_rate:
        faults.append(f"{len(no_rate)} tender(s) carry no usable rate")
        print(f"  NO RATE: {len(no_rate)}")
    if off_rate:
        faults.append(f"{len(off_rate)} tender(s) disagree with their own rate")
        print(f"  DISAGREES WITH ITS OWN RATE: {len(off_rate)}")
        for t, want, got in off_rate[:6]:
            print(f"    tender {t.id} sale {t.sale_id} {t.currency_code} "
                  f"{money(float(t.amount or 0))} at {t.rate_used} "
                  f"-> base {money(got)}, arithmetic says {money(want)}")
    if unit_rate:
        faults.append(f"{len(unit_rate)} foreign tender(s) converted at 1.0")
        print(f"  FOREIGN CURRENCY AT PAR WITH THE BASE: {len(unit_rate)}")
        worst = defaultdict(float)
        for t in unit_rate:
            worst[(t.currency_code or "").upper()] += float(t.amount_in_base or 0)
        for cur, total in sorted(worst.items(), key=lambda kv: -abs(kv[1])):
            print(f"    {cur}: {money(total)} booked as base")
    if not (no_rate or off_rate or unit_rate):
        print("  every tender agrees with its own rate")

    # ---------------------------------------------------------------- 2 ----
    # WHAT EACH CURRENCY ACTUALLY TOOK, which is the figure a shop thinks in.
    heading("2. What came in, by currency and by method")
    per = defaultdict(lambda: {"amount": 0.0, "base": 0.0, "n": 0})
    for t in rows:
        if (t.sale and t.sale.status == "void"):
            continue
        k = ((t.currency_code or "?").upper(), t.method or "cash")
        per[k]["amount"] += float(t.amount or 0.0)
        per[k]["base"] += float(t.amount_in_base or 0.0)
        per[k]["n"] += 1
    print(f"  {'currency':<10} {'method':<14} {'as handed over':>18} "
          f"{'in ' + base:>14} {'n':>7}")
    for (cur, method), v in sorted(per.items(), key=lambda kv: -abs(kv[1]["base"])):
        print(f"  {cur:<10} {method:<14} {money(v['amount']):>18} "
              f"{money(v['base']):>14} {v['n']:>7,}")

    # ---------------------------------------------------------------- 3 ----
    # RX OR OTC. The user asked how money arrives, and it arrives two ways.
    heading("3. Prescription money against over-the-counter money")
    # THERE IS NO `Sale.prescription_id`. The link is per LINE, through
    # `SaleItem.prescription_item_id`, and `Sale.rx_number` derives it the
    # same way. A sale is a dispensing if any line of it came off a script -
    # a basket routinely holds both a dispensed item and a tube of cream.
    from app.models import SaleItem
    scripted = {r[0] for r in db.query(SaleItem.sale_id)
                                .filter(SaleItem.prescription_item_id.isnot(None))
                                .distinct().all()}
    rx_n = rx_v = otc_n = otc_v = 0.0
    for sid, total in (db.query(Sale.id, Sale.total)
                         .filter(Sale.created_at >= since,
                                 Sale.status.in_(("paid", "part_paid"))).all()):
        if sid in scripted:
            rx_n += 1; rx_v += float(total or 0.0)
        else:
            otc_n += 1; otc_v += float(total or 0.0)
    print(f"  carries a dispensed line : {int(rx_n):>7,} sale(s)  {money(rx_v):>16}")
    print(f"  over the counter only    : {int(otc_n):>7,} sale(s)  {money(otc_v):>16}")

    # HOW MUCH OF THE MONEY EVEN HAS A TENDER BREAKDOWN.
    #
    # Everything above this line is read off `SaleTender`. If most sales have
    # none, then most of the money travels the OTHER path - the sale's own
    # `payment_method` and `total` - and a check that only reads tenders has
    # audited a corner of the shop. Both paths exist in `system_totals` for
    # exactly this reason; this says how much rides on each.
    settled = (db.query(func.count(Sale.id), func.coalesce(func.sum(Sale.total), 0.0))
                 .filter(Sale.created_at >= since,
                         Sale.status.in_(("paid", "part_paid"))).one())
    with_t = (db.query(func.count(func.distinct(Sale.id)),
                       func.coalesce(func.sum(Sale.total), 0.0))
                .join(SaleTender, SaleTender.sale_id == Sale.id)
                .filter(Sale.created_at >= since,
                        Sale.status.in_(("paid", "part_paid"))).one())
    print(f"  settled sales            : {settled[0]:>7,}   {money(settled[1]):>16}")
    print(f"  ...of those, with tenders: {with_t[0]:>7,}   {money(with_t[1]):>16}")
    if settled[0]:
        share = 100.0 * with_t[0] / settled[0]
        print(f"  so {share:.1f}% of settled sales carry a tender breakdown; the "
              f"rest reconcile off the sale's own method")

    # ---------------------------------------------------------------- 4 ----
    # THE SALE AGAINST ITS OWN TENDERS. A paid sale whose tenders do not come
    # to its total is money the drawer will be asked for and does not have, or
    # holds and cannot explain.
    heading("4. Does each settled sale agree with what was handed over?")
    sums = dict(
        db.query(SaleTender.sale_id, func.sum(SaleTender.amount_in_base))
          .join(Sale, Sale.id == SaleTender.sale_id)
          .filter(Sale.created_at >= since)
          .group_by(SaleTender.sale_id).all())
    paid = (db.query(Sale)
              .filter(Sale.created_at >= since, Sale.status == "paid",
                      Sale.id.in_(list(sums.keys()) or [0])).all())

    # THE TILL IS NOT OWED THE WHOLE BILL ON AN AID SALE.
    #
    # Written first as "tenders must come to `Sale.total`", which called 86
    # perfectly good sales broken for 2,562.67 - every one of them a medical
    # aid sale where the patient paid a co-payment and the funder was claimed
    # the rest. The drawer is owed the PATIENT's share and nothing else.
    #
    # `Claim.patient_liable` is that share and it is in the base currency,
    # while `amount_claimed`/`amount_approved` are in the FUND's - the model
    # says so and the data agrees: sale 59236 totalled 143.00 as 19.57 from
    # the patient plus ZWG 4,320 approved, which is 123.43 at 35.
    from app.models import Claim
    liable_by_sale: dict[int, float] = defaultdict(float)
    claims_by_sale: dict[int, list] = defaultdict(list)
    for c in (db.query(Claim)
                .filter(Claim.sale_id.in_([s.id for s in paid] or [0])).all()):
        # A reversed or rejected claim covers nothing, so the patient owes the
        # whole line and the drawer should hold it.
        if (c.status or "").lower() in ("rejected", "reversed", "cancelled"):
            continue
        liable_by_sale[c.sale_id] += float(c.patient_liable or 0.0)
        claims_by_sale[c.sale_id].append(c)

    short = []
    for s in paid:
        got = float(sums.get(s.id) or 0.0)
        if s.id in claims_by_sale:
            want = round(liable_by_sale[s.id], 2)
        else:
            want = float(s.total or 0.0)
        # Cash rounding is a real, recorded adjustment, not a discrepancy.
        want = round(want - float(s.rounding or 0.0), 2)
        if abs(got - want) > max(0.75, abs(want) * 0.02):
            short.append((s, want, got))
    print(f"  {len(paid):,} settled sale(s) carry tenders "
          f"({len(claims_by_sale):,} of them on a medical aid)")
    if short:
        gap = sum(g - w for _, w, g in short)
        faults.append(f"{len(short)} settled sale(s) disagree with their tenders "
                      f"({money(gap)} net)")
        print(f"  DISAGREE: {len(short)}, net {money(gap)}")
        for s, want, got in sorted(short, key=lambda r: -abs(r[2] - r[1]))[:8]:
            print(f"    sale {s.id} ({s.sale_number or '-'}) owed {money(want)} "
                  f"tendered {money(got)}  diff {money(got - want)}")
    else:
        print("  every settled sale agrees with its tenders, aid share allowed for")

    # ------------------------------------------------------------ 4b ----
    # THE FUND'S MONEY AGAINST OURS.
    #
    # `total = patient_liable + approved/rate` is the identity the whole aid
    # path rests on. Reading the implied rate back out of it catches the fault
    # that cost real money before: a claim DENOMINATED in a currency it was
    # not priced in. A ZWG claim whose implied rate comes back near 1.0 was
    # billed as if ZiG were dollars.
    heading("4b. Does the funder's share convert at a believable rate?")
    by_cur = defaultdict(list)
    for sid, cs in claims_by_sale.items():
        sale = next((x for x in paid if x.id == sid), None)
        if sale is None:
            continue
        ours = round(float(sale.total or 0.0) - liable_by_sale[sid], 2)
        theirs = round(sum(float(c.amount_approved or c.amount_claimed or 0.0)
                           for c in cs), 2)
        cur = (cs[0].currency_code or "").upper() or base
        if ours > 0.01 and theirs > 0.01:
            by_cur[cur].append((sale, theirs / ours))
    for cur, pairs in sorted(by_cur.items()):
        rates = sorted(r for _, r in pairs)
        mid = rates[len(rates) // 2]
        print(f"  {cur}: {len(pairs):,} aid sale(s), implied rate median "
              f"{mid:,.4f}  (range {rates[0]:,.4f} to {rates[-1]:,.4f})")
        if cur != base:
            odd = [(s, r) for s, r in pairs if r < mid * 0.5 or r > mid * 2.0]
            if odd:
                faults.append(f"{len(odd)} {cur} claim(s) convert at an "
                              f"implausible rate")
                print(f"    OUT BY MORE THAN DOUBLE: {len(odd)}")
                for s, r in sorted(odd, key=lambda kv: kv[1])[:5]:
                    print(f"      sale {s.id} ({s.sale_number or '-'}) implied "
                          f"{r:,.4f} against a median of {mid:,.4f}")

    # ---------------------------------------------------------------- 5 ----
    # MONEY WITH NO DRAWER. It was taken, so somebody is holding it, and no
    # cash-up will ever ask for it.
    heading("5. Money taken with no drawer open")
    orphan = (db.query(func.count(Sale.id), func.coalesce(func.sum(Sale.total), 0.0))
                .filter(Sale.created_at >= since, Sale.shift_id.is_(None),
                        Sale.status.in_(("paid", "part_paid"))).one())
    if orphan[0]:
        faults.append(f"{orphan[0]} sale(s) worth {money(orphan[1])} on no drawer")
        print(f"  {orphan[0]:,} sale(s), {money(orphan[1])} - on no drawer, so no "
              f"cash-up asks for it")
    else:
        print("  none")

    # ---------------------------------------------------------------- 6 ----
    # THE STORED COUNT AGAINST THE LIVE ENGINE. This is the till-to-cash-office
    # join: what the cash office reads is what was stamped on the shift at the
    # moment it was counted. If re-running the reconciliation today gives a
    # different expected figure, the sheet the shop signed and the screen the
    # office reads have drifted apart.
    heading("6. Does the stamped cash-up still agree with the engine?")
    counted = (db.query(Shift)
                 .filter(Shift.counted_at.isnot(None), Shift.opened_at >= since)
                 .order_by(Shift.opened_at.desc()).all())
    print(f"  {len(counted):,} counted shift(s) in the window")
    drifted, unstamped = [], []
    for sh in counted:
        live = cashup.system_totals(db, sh)
        live_cash = round(float(live.get("cash", 0.0)), 2)
        stamped = sh.expected_cash
        if stamped is None:
            unstamped.append(sh)
            continue
        # `expected_cash` includes the opening float; `system_totals` is
        # takings alone. Compare like with like.
        want = round(live_cash + float(sh.opening_float or 0.0), 2)
        if abs(want - float(stamped)) > max(CENT, abs(want) * 0.005):
            drifted.append((sh, float(stamped), want))
    if unstamped:
        print(f"  {len(unstamped)} counted shift(s) carry no expected figure")
    if drifted:
        faults.append(f"{len(drifted)} counted shift(s) no longer reconcile")
        print(f"  DRIFTED: {len(drifted)}")
        for sh, was, now in drifted[:8]:
            print(f"    shift {sh.id} till {sh.till_no or '-'} run {sh.run_number} "
                  f"{branches.get(sh.branch_id, '?')}: stamped {money(was)}, "
                  f"engine now says {money(now)}  diff {money(now - was)}")
    elif counted:
        print("  every stamped cash-up still agrees with the engine")

    # ---------------------------------------------------------------- 7 ----
    # WHAT THE CASH OFFICE IS LOOKING AT RIGHT NOW.
    heading("7. The cash office view")
    opens = (db.query(Shift).filter(Shift.status == "open")
               .order_by(Shift.opened_at.asc()).all())
    print(f"  {len(opens)} drawer(s) open")
    now = datetime.utcnow()
    for sh in opens:
        who = db.get(User, sh.user_id)
        tot = cashup.system_totals(db, sh)
        age = (now - sh.opened_at).total_seconds() / 86400.0
        print(f"    shift {sh.id:<5} {branches.get(sh.branch_id, '?'):<26} "
              f"till {sh.till_no or '-'} run {sh.run_number:<4} "
              f"{(who.username if who else '?'):<13} open {age:>5.1f}d  "
              f"cash {money(tot.get('cash', 0.0)):>12}")

    # ---------------------------------------------------------------- 8 ----
    # UNATTRIBUTED. `system_totals` surfaces a split sale with no tender rows
    # under `_unattributed` rather than guessing a column for it.
    heading("8. Money the engine could not attribute to a method")
    stuck = 0.0
    for sh in counted + opens:
        stuck += float(cashup.system_totals(db, sh).get("_unattributed", 0.0) or 0.0)
    if abs(stuck) > CENT:
        faults.append(f"{money(stuck)} could not be attributed to a method")
        print(f"  {money(stuck)} - split sales with no tender breakdown")
    else:
        print("  none")

    # ---------------------------------------------------------------- 9 ----
    heading("9. Rates on file")
    for cur, in db.query(SaleTender.currency_code).distinct().all():
        cur = (cur or "").upper()
        if not cur or cur == base:
            continue
        n = db.query(func.count(ExchangeRate.id)).filter(
            func.upper(ExchangeRate.currency_code) == cur).scalar() or 0
        latest = (db.query(ExchangeRate)
                    .filter(func.upper(ExchangeRate.currency_code) == cur)
                    .order_by(ExchangeRate.id.desc()).first())
        if not n:
            faults.append(f"{cur} was tendered and has no rate on file")
            print(f"  {cur}: NO RATE ON FILE, and it has been tendered")
        else:
            print(f"  {cur}: {n} rate(s), latest {getattr(latest, 'rate', '?')}")

    # --------------------------------------------------------------------
    heading("Verdict")
    if faults:
        for f in faults:
            print(f"  - {f}")
        return 1
    print("  the pipe is clean: till to cash office, every join agrees")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
