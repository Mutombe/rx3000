"""Say why a claim asks for far more than the script is worth.

    python -E why_is_this_claim_so_big.py INV261200086
    python -E why_is_this_claim_so_big.py RX261200057 --pharmacy 5

A dispensary line is billed `product.per_unit() * quantity`, and `per_unit()`
is the PACK price divided by `units_per_pack`. Where a product's pack size has
never been set it defaults to 1, so the pack price becomes the tablet price
and a script for thirty tablets bills thirty packs. The claim then asks the
funder for that figure and the patient is shown the rest.

This prints, per line: the quantity, the pack price on the catalogue row, the
pack size the row claims, what the line was billed, and what it would have
been billed had the pack size been right. It does not guess the pack size --
it reads the one written in the product's own name (TABS 30S, 100S, and so
on), which is where a pack size is recorded when nobody has set the column.

Read-only. It opens a transaction, counts, and closes without writing.
"""
from __future__ import annotations

import argparse
import os
import pathlib
import re
import sys


def _target() -> str:
    env = pathlib.Path(__file__).with_name(".env")
    if not env.exists():
        sys.exit("backend/.env not found; nothing to read the target from.")
    for line in env.read_text(encoding="utf-8").splitlines():
        if line.startswith("SEED_TARGET_URL="):
            url = line.split("=", 1)[1].strip()
            if url:
                return url
    sys.exit("SEED_TARGET_URL is not set in backend/.env.")


parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
parser.add_argument("number", nargs="?", default="",
                    help="a sale number (INV…) or an Rx number")
parser.add_argument("--wire", type=int, default=0, metavar="N",
                    help="the last N claim gateway rows: the currency we "
                         "sent and the currency they answered")
parser.add_argument("--survey", action="store_true",
                    help="count, by month, the claims whose stored answer "
                         "names a currency the claim was not raised in")
parser.add_argument("--pharmacy", type=int, default=5)
parser.add_argument("--local", action="store_true",
                    help="run against the local database instead of the hosted one")
args = parser.parse_args()

if not args.local:
    os.environ["DATABASE_URL"] = _target()
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from app.database import SessionLocal                            # noqa: E402
from app import models as m                                      # noqa: E402
from app.tenancy import unscoped                                 # noqa: E402

#: "TABS 30S", "CAPS 100'S", "30S", "X 28" -- a pack size written in a name.
PACK_IN_NAME = re.compile(r"(?<![\d.])(\d{2,4})\s*'?S\b|\bX\s*(\d{2,4})\b",
                          re.IGNORECASE)


def pack_in_name(name: str) -> int | None:
    """The pack size the product's own name states, or None."""
    best = None
    for a, b in PACK_IN_NAME.findall(name or ""):
        try:
            n = int(a or b)
        except ValueError:
            continue
        if 2 <= n <= 5000:
            best = n if best is None else max(best, n)
    return best


def wire(db, n: int) -> int:
    """What left this building, and what came back, on the last N claims.

    The stored answer cannot say whose mistake a wrong currency is. The
    request can, and it is kept whole on the gateway row.
    """
    import json as _json
    rows = (db.query(m.GatewayTransaction)
            .filter(m.GatewayTransaction.kind == "claim")
            .order_by(m.GatewayTransaction.id.desc()).limit(n).all())
    print(f"  {'when':17} {'sent':5} {'said':5} {'sent gross':>11} "
          f"{'said gross':>11}  {'funder':12} status")
    for t in reversed(rows):
        def block(raw, key):
            try:
                d = _json.loads(raw or "{}")
            except ValueError:
                return {}
            return (d.get(key) or {}) if isinstance(d, dict) else {}
        req = block(t.request_json, "totals")
        # Their reply nests the money under the claim header; take whichever
        # of the two shapes is present rather than assuming one.
        try:
            res_all = _json.loads(t.response_json or "{}")
        except ValueError:
            res_all = {}
        res = {}
        if isinstance(res_all, dict):
            for path in (("totals",), ("claim", "totalValues"),
                         ("claimResponse", "totalValues"), ("totalValues",)):
                at = res_all
                for step in path:
                    at = at.get(step) if isinstance(at, dict) else None
                    if at is None:
                        break
                if isinstance(at, dict) and at:
                    res = at
                    break
        sent = str(req.get("currency") or "-").upper()
        said = str(res.get("currency") or "-").upper()
        sg = req.get("gross_amount")
        rg = res.get("grossAmount", res.get("gross"))
        print(f"  {str(t.created_at)[:17]:17} {sent:5} {said:5} "
              f"{(sg if isinstance(sg, (int, float)) else -1):>11.2f} "
              f"{(rg if isinstance(rg, (int, float)) else -1):>11.2f}  "
              f"{str(t.funder_id)[:12]:12} {t.status}")
    return 0


def survey(db) -> int:
    """How long a funder has been answering in a currency we did not raise.

    By month, because "did this start when I touched it" is the question, and
    a single count cannot answer it.
    """
    import json as _json
    import collections
    seen = collections.Counter()
    bad = collections.Counter()
    rows = (db.query(m.Claim)
            .filter(m.Claim.pharmacy_id == args.pharmacy)
            .order_by(m.Claim.id).all())
    pairs = collections.Counter()
    for c in rows:
        raw = (c.capture_json or "").strip()
        if not raw:
            continue
        try:
            kept = _json.loads(raw)
        except ValueError:
            continue
        said = str(((kept.get("totals") or {}).get("currency") or "")).strip().upper()
        if not said:
            continue
        month = (c.created_at or c.submitted_at)
        month = month.strftime("%Y-%m") if month else "unknown"
        seen[month] += 1
        ours = str(c.currency_code or "").strip().upper()
        if ours and said != ours:
            bad[month] += 1
            pairs[(ours, said)] += 1
    print("  month      answers  disagreeing")
    for month in sorted(seen):
        print(f"  {month:10} {seen[month]:7}  {bad.get(month, 0):11}")
    print()
    for (ours, said), n in pairs.most_common():
        print(f"  raised in {ours}, their answer says {said}: {n}")
    print(f"\n  {sum(bad.values())} of {sum(seen.values())} stored answers "
          f"name a currency the claim was not raised in.")
    # AND HOW OFTEN WE RAISE ONE IN THAT MONEY AT ALL. Four disagreements in
    # December and none in November is only a change if November had ZiG
    # claims to disagree about.
    by_month = collections.Counter()
    for c in rows:
        when = (c.created_at or c.submitted_at)
        when = when.strftime("%Y-%m") if when else "unknown"
        by_month[(when, str(c.currency_code or "?").strip().upper())] += 1
    print("\n  claims raised, by month and the money they were raised in")
    for (when, code), n in sorted(by_month.items()):
        print(f"  {when:10} {code:5} {n:6}")
    # AND WHICH SCHEMES THOSE WERE. A funder new this month that answers in
    # the wrong money is their fault and ours to defend against; the same
    # funder that answered correctly last month would be a regression.
    who = collections.Counter()
    for c in rows:
        if str(c.currency_code or "").strip().upper() != "ZWG":
            continue
        when = (c.created_at or c.submitted_at)
        when = when.strftime("%Y-%m") if when else "unknown"
        who[(when, c.scheme_name or f"scheme {c.medical_aid_id}")] += 1
    print("\n  ZiG claims, by month and scheme")
    for (when, name), n in sorted(who.items()):
        print(f"  {when:10} {str(name)[:38]:38} {n:5}")

    # WHAT WE SENT AND WHAT CAME BACK, side by side, on every ZiG claim.
    # The stored answer is the only thing the screen reads, but it cannot say
    # whose mistake it is. The request can.
    print("\n  ZiG claims: what we sent, and what they answered")
    print(f"  {'claim':18} {'month':8} {'sent':5} {'said':5} "
          f"{'sent gross':>11} {'said gross':>11}  scheme")
    for c in rows:
        if str(c.currency_code or "").strip().upper() != "ZWG":
            continue
        when = (c.created_at or c.submitted_at)
        when = when.strftime("%Y-%m-%d") if when else "?"
        try:
            kept = _json.loads((c.capture_json or "").strip() or "{}")
        except ValueError:
            kept = {}
        said = str(((kept.get("totals") or {}).get("currency") or "-")).upper()
        said_gross = ((kept.get("totals") or {}).get("gross"))
        # The claim does not hold the gateway row's id; the stored answer
        # does, because the funder quotes it back.
        number = str(kept.get("transaction_number") or "").strip()
        txn = (db.query(m.GatewayTransaction)
               .filter(m.GatewayTransaction.transaction_id == number)
               .one_or_none()) if number else None
        sent, sent_gross = "-", None
        if txn and txn.request_json:
            try:
                req = _json.loads(txn.request_json)
            except ValueError:
                req = {}
            t = (req.get("totals") or {})
            sent = str(t.get("currency") or "-").upper()
            sent_gross = t.get("gross_amount")
        # AND WHETHER THE MONEY IS RIGHT, which is the only question that
        # matters once the label is. The sale is in base, the claim is in the
        # fund's, and `patient_liable` is what the till takes: it must be the
        # sale less the funder's share converted back.
        #
        # THE RATE IS READ, NOT DERIVED. Dividing the claim by the sale only
        # gives the rate on a claim that covers the WHOLE sale, and plenty do
        # not - a cash line, a medicine the scheme does not carry - so that
        # arithmetic reported four honest claims as out by fifteen dollars.
        from app.services import currency as _cur
        s = db.get(m.Sale, c.sale_id) if c.sale_id else None
        total = float(getattr(s, "total", 0.0) or 0.0)
        rate = _cur.current_rate(db, "ZWG", c.created_at) or 1.0
        back = float(c.amount_approved or 0.0) / rate
        liable = float(c.patient_liable or 0.0)
        whole = abs(float(c.amount_claimed or 0.0) / rate - total) < 0.02
        off = abs((total - back) - liable)
        print(f"  {str(c.claim_number)[:18]:18} {when:8} {sent:5} {said:5} "
              f"{(sent_gross if sent_gross is not None else -1):>11.2f} "
              f"{(said_gross if said_gross is not None else -1):>11.2f}  "
              f"sale {total:>8.2f} rate {rate:>6.2f} "
              f"till {liable:>8.2f} "
              f"{('ok' if off < 0.02 else f'OUT BY {off:.2f}') if whole else 'part of the sale'}"
              f"  {str(c.scheme_name or '')[:22]}")
    return 0


def main() -> int:
    db = SessionLocal()
    try:
        with unscoped():
            if args.wire:
                return wire(db, args.wire)
            if args.survey:
                return survey(db)
            if not args.number:
                print("Give a sale number, an Rx number, or --survey.")
                return 2
            sale = (db.query(m.Sale)
                    .filter(m.Sale.pharmacy_id == args.pharmacy,
                            m.Sale.sale_number == args.number)
                    .one_or_none())
            if sale is None:
                rx = (db.query(m.Prescription)
                      .filter(m.Prescription.pharmacy_id == args.pharmacy,
                              m.Prescription.rx_number == args.number)
                      .one_or_none())
                if rx is None:
                    print(f"No sale or prescription numbered {args.number} "
                          f"at pharmacy {args.pharmacy}.")
                    return 1
                sale = (db.query(m.Sale)
                        .filter(m.Sale.pharmacy_id == args.pharmacy,
                                m.Sale.prescription_id == rx.id)
                        .order_by(m.Sale.id.desc()).first())
                if sale is None:
                    print(f"{args.number} has no sale behind it yet.")
                    return 1

            items = (db.query(m.SaleItem)
                     .filter(m.SaleItem.sale_id == sale.id)
                     .order_by(m.SaleItem.id).all())

            print(f"sale {sale.sale_number}  branch {sale.branch_id}  "
                  f"{len(items)} line(s)")
            print()
            billed = 0.0
            ought = 0.0
            suspect = 0
            for item in items:
                p = db.get(m.Product, item.product_id) if item.product_id else None
                qty = int(item.quantity or 0)
                pack = p.per_pack if p else 1
                pack_price = float(p.unit_price or 0.0) if p else 0.0
                says = pack_in_name(p.name if p else item.description or "")
                right_pack = says if (says and pack == 1) else pack
                each_now = (pack_price / pack) if pack else 0.0
                each_right = (pack_price / right_pack) if right_pack else 0.0
                line_now = float(item.line_total or 0.0)
                line_right = round(each_right * qty, 2)
                billed += line_now
                ought += line_right
                flag = ""
                if right_pack != pack:
                    suspect += 1
                    flag = f"  <-- pack size on the row is {pack}, its name says {right_pack}"
                print(f"  {(item.description or '')[:46]:46}")
                print(f"    qty {qty:>5}   pack price {pack_price:>9.2f}   "
                      f"pack size {pack:>5}   each {each_now:>8.4f}   "
                      f"billed {line_now:>10.2f}{flag}")
                if right_pack != pack:
                    print(f"    {'':>5}   {'':>9}              "
                          f"pack size {right_pack:>5}   each {each_right:>8.4f}   "
                          f"would be {line_right:>8.2f}")
            print()
            print(f"  billed on this sale      {billed:>10.2f}")
            print(f"  with the pack sizes read off the names  {ought:>10.2f}")
            print(f"  {suspect} of {len(items)} line(s) have a pack size of 1 "
                  f"and a pack size in their name")

            claims = (db.query(m.Claim)
                      .filter(m.Claim.pharmacy_id == args.pharmacy,
                              m.Claim.sale_id == sale.id)
                      .order_by(m.Claim.id).all())
            for c in claims:
                print()
                aid = db.get(m.MedicalAid, c.medical_aid_id)
                print(f"  claim {c.claim_number}  {c.status}")
                print(f"    scheme           {getattr(aid, 'name', '?')}")
                print(f"    currency_code    {c.currency_code!r}  "
                      f"(the FUND's money, not the sale's)")
                print(f"    amount_claimed   {float(c.amount_claimed or 0.0):.2f}")
                print(f"    amount_approved  {float(c.amount_approved or 0.0):.2f}")
                print(f"    patient_liable   {float(c.patient_liable or 0.0):.2f}  "
                      f"(base currency)")
                print(f"    sale total       {float(sale.total or 0.0):.2f}")
                if float(sale.total or 0.0):
                    print(f"    claimed / sale   "
                          f"{float(c.amount_claimed or 0.0) / float(sale.total):.4f}")
                # WHAT THE SCREEN ACTUALLY READS. `claim_capture.result`
                # prefers the funder's own totals block over the claim row,
                # so the currency on the screen is the one in here.
                import json as _json
                try:
                    kept = _json.loads((c.capture_json or "").strip() or "{}")
                except ValueError:
                    kept = {"unreadable": True}
                print(f"    capture totals   "
                      f"{_json.dumps(kept.get('totals') or {}, sort_keys=True)}")
                print(f"    capture currency "
                      f"{(kept.get('totals') or {}).get('currency')!r}")
                # AND WHAT THE SCREEN WILL ACTUALLY DRAW, which is neither of
                # the two above until `result` has reconciled them. Read-only.
                from app.services import claim_capture as _cap
                shown = (_cap.result(db, c).get("totals") or {})
                print(f"    screen draws     "
                      f"{shown.get('currency')!r} "
                      f"claimed {float(shown.get('gross') or 0):.2f}, "
                      f"scheme {float(shown.get('nett') or 0):.2f}, "
                      f"patient {float(shown.get('patient_pays') or 0):.2f}")
                if shown.get("patient_pays_base") is not None:
                    print(f"    at the till      "
                          f"{shown.get('base_currency')} "
                          f"{float(shown['patient_pays_base']):.2f}")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
