"""Why did that till ask for that much, and who was on shift when it did.

READ ONLY. It opens the hosted database, prints, and writes nothing - which is
the whole point of it existing as its own file rather than as a flag on a tool
that can write. Same contract as `import_remote.py`: the target comes from
`SEED_TARGET_URL` in backend/.env, read before `app.config` is imported,
because that module reads `DATABASE_URL` once and never looks again.

Exists because "the bill was supposed to be $11" is a question about FOUR
numbers that live in three tables, and answering it by reading them one at a
time in a console is how a wrong answer gets given confidently. The receipt
says what was asked for; the claim says what the funder allowed; the lines say
what each was for. Printed together they usually answer it on sight.

    python why_remote.py INV261100738     # a sale, by its invoice number
    python why_remote.py RX261100430      # or by the script it came from
    python why_remote.py CLM261100318     # or by the claim
    python why_remote.py --shifts 2026-11-28         # shifts that day
    python why_remote.py --shifts 2026-11-28 --till 1
    python why_remote.py --who 2026-11-28               # whose code, whose shift
    python why_remote.py --who 2026-11-28 --pharmacy 5
    python why_remote.py --staff --pharmacy 5         # the roster
"""
from __future__ import annotations

import os
import pathlib
import sys


def _target() -> str:
    env = pathlib.Path(__file__).with_name(".env")
    if not env.exists():
        sys.exit("backend/.env not found; nothing to read the target from.")
    for line in env.read_text(encoding="utf-8").splitlines():
        if line.startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("SEED_TARGET_URL is not in backend/.env.")


os.environ["DATABASE_URL"] = _target()

from sqlalchemy import text                                   # noqa: E402

from app.database import SessionLocal                         # noqa: E402
from app import models as m                                   # noqa: E402,F401
from app.tenancy import unscoped                              # noqa: E402


def _dig(blob, key):
    """The first value under `key`, however deep their envelope nests it.

    Their answer has been wrapped differently at different times and a reader
    that knows only this month's shape stops working silently. See
    `their-platform-beats-their-spec`.
    """
    if isinstance(blob, dict):
        if isinstance(blob.get(key), list) and blob[key]:
            return blob[key]
        for v in blob.values():
            got = _dig(v, key)
            if got:
                return got
    elif isinstance(blob, list):
        for v in blob:
            got = _dig(v, key)
            if got:
                return got
    return None


def money(x) -> str:
    return f"{float(x or 0):,.2f}"


def the_sale(db, which: str) -> None:
    """One sale, its lines, its tenders and whatever its claim came back with.

    Found by whichever number is in hand. A dispenser reads the invoice number
    off the slip, a pharmacist quotes the Rx, and the claim number is what the
    funder's own portal shows - so all three find the same row here rather
    than needing three different people to translate for each other.
    """
    row = db.execute(text("""
        SELECT s.id, s.sale_number, s.created_at, s.total, s.subtotal,
               s.vat_amount, s.amount_tendered, s.payment_method, s.status,
               s.pharmacy_id, s.cashier_id, s.shift_id, s.currency_code,
               (p.first_name || ' ' || p.last_name) AS patient,
               u.full_name AS served_by,
               u.username
          FROM sales s
          LEFT JOIN patients p ON p.id = s.patient_id
          LEFT JOIN users u ON u.id = s.cashier_id
         WHERE s.sale_number = :q
            OR s.id::text = :q
            OR s.id IN (SELECT sale_id FROM claims WHERE claim_number = :q)
            OR s.id IN (
                 SELECT si.sale_id FROM sale_items si
                   JOIN prescription_items pi ON pi.id = si.prescription_item_id
                   JOIN prescriptions rx ON rx.id = pi.prescription_id
                  WHERE rx.rx_number = :q)
         ORDER BY s.id DESC LIMIT 1"""), {"q": which}).mappings().first()
    if not row:
        print(f"\nNothing on this database answers to {which!r}.")
        return

    print(f"\n{row['sale_number']}   {row['created_at']}   "
          f"pharmacy {row['pharmacy_id']}   shift "
          f"{row['shift_id'] or 'none'}")
    print(f"   patient    {row['patient'] or 'not recorded'}")
    print(f"   served by  {row['served_by'] or row['username'] or 'nobody'}"
          f"  (cashier {row['cashier_id']})")
    print(f"   status     {row['status']}   paid by {row['payment_method']}")
    print(f"   subtotal {money(row['subtotal'])} + VAT "
          f"{money(row['vat_amount'])}")
    print(f"   TOTAL      {money(row['total'])} "
          f"{row['currency_code'] or ''}"
          f"   tendered {money(row['amount_tendered'])}")

    lines = db.execute(text("""
        SELECT si.description, si.quantity, si.unit_price, si.line_total,
               pr.name, pi.no_claim, rx.rx_number
          FROM sale_items si
          LEFT JOIN products pr ON pr.id = si.product_id
          LEFT JOIN prescription_items pi
                 ON pi.id = si.prescription_item_id
          LEFT JOIN prescriptions rx ON rx.id = pi.prescription_id
         WHERE si.sale_id = :s ORDER BY si.id"""),
        {"s": row["id"]}).mappings().all()
    if lines:
        print(f"\n   {'medicine':<40}{'qty':>5}{'each':>10}{'line':>10}"
              f"{'claimed?':>16}")
        for ln in lines:
            name = (ln["name"] or ln["description"] or "")[:38]
            # `no_claim` is only half of "not on the aid" - the commoner case
            # is a line the scheme simply does not carry, which this column
            # says nothing about. See `no-medical-aid-is-also-off-scheme`.
            where = ("marked off the aid" if ln["no_claim"]
                     else ("on the script" if ln["rx_number"] else "no script"))
            print(f"   {name:<40}{ln['quantity']:>5}"
                  f"{money(ln['unit_price']):>10}{money(ln['line_total']):>10}"
                  f"{where:>16}")

    tenders = db.execute(text("""
        SELECT method, amount, currency_code FROM sale_tenders
         WHERE sale_id = :s ORDER BY id"""), {"s": row["id"]}).mappings().all()
    if tenders:
        print("\n   taken at the till")
        for t in tenders:
            print(f"      {t['method']:<22}{money(t['amount']):>10} "
                  f"{t['currency_code'] or ''}")

    claims = db.execute(text("""
        SELECT c.claim_number, c.status, c.gross, c.discount, c.levy,
               c.dispensing_fee, c.amount_claimed, c.amount_approved,
               c.patient_liable, c.currency_code, c.response_message,
               c.capture_transaction_id, c.settled_amount, c.submitted_at,
               c.capture_json,
               a.name AS scheme
          FROM claims c
          LEFT JOIN medical_aids a ON a.id = c.medical_aid_id
         WHERE c.sale_id = :s ORDER BY c.id"""),
        {"s": row["id"]}).mappings().all()
    if not claims:
        print("\n   No claim was raised on this sale.")
        return

    for c in claims:
        print(f"\n   {c['claim_number']}   {c['scheme']}   {c['status']}"
              f"   {c['currency_code'] or ''}")
        print(f"      asked for          {money(c['amount_claimed'])}")
        print(f"      THEY ALLOWED       {money(c['amount_approved'])}")
        print(f"      patient liable     {money(c['patient_liable'])}")
        # The parts, because "partial" is the NAME of a difference and not an
        # explanation of one. A levy is the scheme's own rule and a discount
        # is ours; they land in the same gap and a dispenser cannot tell them
        # apart from the slip.
        print(f"      gross {money(c['gross'])}   discount "
              f"{money(c['discount'])}   levy {money(c['levy'])}   fee "
              f"{money(c['dispensing_fee'])}")
        if c["settled_amount"]:
            print(f"      settled            {money(c['settled_amount'])}")
        if c["capture_transaction_id"]:
            print(f"      their reference    {c['capture_transaction_id']}")
        if c["response_message"]:
            print(f"      they said          {c['response_message'][:300]}")

        # THE FUNDER'S OWN ANSWER, line by line. There is no claim-line table
        # here - the per-line verdict exists only inside what they sent back,
        # and "partial" at the top is the SUM of those verdicts. This is the
        # only place that says WHICH line was cut and by how much, so it is
        # printed rather than summarised.
        if c["capture_json"]:
            import json
            try:
                got = json.loads(c["capture_json"])
            except Exception:
                print(f"      their answer       "
                      f"{str(c['capture_json'])[:400]}")
                continue
            lines_in = None
            for key in ("claimLines", "lines", "items", "claimItems",
                        "responseLines"):
                found = _dig(got, key)
                if found:
                    lines_in = found
                    break
            if not lines_in:
                print("      their answer       "
                      + json.dumps(got)[:700])
                continue
            print(f"\n      what they said about each line")
            for item in lines_in:
                if not isinstance(item, dict):
                    print(f"         {item}")
                    continue
                bits = [f"{k}={v}" for k, v in item.items()
                        if v not in (None, "", 0) and not isinstance(v, (dict, list))]
                print("         " + "  ".join(bits)[:220])


def the_shifts(db, day: str, till: str = "") -> None:
    """Who was open on which till that day, and what each one holds.

    `till_no` is a string on the shift and is whatever was typed, so it is
    printed rather than matched on unless asked for.
    """
    rows = db.execute(text("""
        SELECT sh.id, sh.user_id, u.username, u.full_name, sh.till_no,
               sh.opened_at, sh.closed_at, sh.status, sh.sales_count,
               sh.opening_float, sh.counted_cash, sh.expected_cash,
               sh.card_total, sh.medical_aid_total, sh.pharmacy_id
          FROM shifts sh
          LEFT JOIN users u ON u.id = sh.user_id
         WHERE sh.opened_at::date = :d
            OR (sh.closed_at IS NULL AND sh.opened_at::date <= :d)
         ORDER BY sh.pharmacy_id, sh.till_no, sh.opened_at"""),
        {"d": day}).mappings().all()
    if till:
        rows = [r for r in rows if str(r["till_no"] or "") == till]
    if not rows:
        print(f"\nNo shift on {day}" + (f" at till {till}" if till else "")
              + ".")
        return

    print(f"\n{len(rows)} shift(s) touching {day}\n")
    for r in rows:
        print(f"   #{r['id']:<6} pharmacy {r['pharmacy_id']:<3} till "
              f"{str(r['till_no'] or '-'):<4} {r['status']:<7} "
              f"{(r['full_name'] or r['username'] or '?')[:26]:<26} "
              f"{r['opened_at']} -> {r['closed_at'] or 'still open'}")
        print(f"          {r['sales_count'] or 0} sale(s), float "
              f"{money(r['opening_float'])}, card "
              f"{money(r['card_total'])}, aid "
              f"{money(r['medical_aid_total'])}")

        # What was actually rung up under that shift, as opposed to what the
        # shift's own running totals say. The two disagreeing is the usual
        # reason somebody is reading this at all.
        took = db.execute(text("""
            SELECT count(*) AS n, coalesce(sum(total), 0) AS total,
                   min(created_at) AS first, max(created_at) AS last
              FROM sales
             WHERE shift_id = :s
               AND status NOT IN ('void', 'credited')"""),
            {"s": r["id"]}).mappings().first()
        if took and took["n"]:
            print(f"          sales on it: {took['n']} worth "
                  f"{money(took['total'])}, {took['first']} to {took['last']}")


def who_served(db, day: str, pharmacy: int = 5) -> None:
    """Every sale that day, in order, with WHOSE CODE rang it and WHICH shift
    it landed on.

    These are two different facts and the whole of the shift problem is that
    they can disagree: `cashier_id` is who was signed in, `shift_id` is the
    drawer the money was counted into. A cashier who never opened a shift
    still sells - the sale attaches to whatever shift the till had open,
    which may be somebody who went home yesterday.
    """
    rows = db.execute(text("""
        SELECT s.id, s.sale_number, s.created_at, s.total, s.status,
               s.shift_id, s.cashier_id, s.settled_by_id, s.currency_code,
               u.full_name, u.username,
               se.full_name AS settled_name, se.username AS settled_user,
               sh.user_id AS shift_user, su.full_name AS shift_name,
               sh.opened_at
          FROM sales s
          LEFT JOIN users u ON u.id = s.cashier_id
          LEFT JOIN users se ON se.id = s.settled_by_id
          LEFT JOIN shifts sh ON sh.id = s.shift_id
          LEFT JOIN users su ON su.id = sh.user_id
         WHERE s.created_at::date = :d AND s.pharmacy_id = :p
         ORDER BY s.created_at"""),
        {"d": day, "p": pharmacy}).mappings().all()
    if not rows:
        print(f"\nNo sale at pharmacy {pharmacy} on {day}.")
        return

    print(f"\n{len(rows)} sale(s) at pharmacy {pharmacy} on {day}\n")
    # THREE different people can be on one sale, and the slip prints a
    # fourth thing. `cashier_id` dispensed it, `settled_by_id` took the money
    # - which is what "Served by" on the slip actually means, see print.ts -
    # and the shift is the drawer it counted into. A cash-up argument is
    # almost always two of these three being read as though they were one.
    print(f"   {'time':<10}{'sale':<16}{'total':>10}  "
          f"{'dispensed by':<22}{'took the money':<22}{'whose shift':<20}")
    mismatched = 0
    for r in rows:
        when = str(r["created_at"])[11:19]
        rang = (r["full_name"] or r["username"] or "nobody")[:22]
        held = (r["shift_name"] or ("shift " + str(r["shift_id"]))
                if r["shift_id"] else "NO SHIFT")
        took = (r["settled_name"] or r["settled_user"] or "-")[:20]
        # Measured against whoever actually handled the money, falling back
        # to the dispenser only where nobody settled it.
        owner = r["settled_by_id"] or r["cashier_id"]
        flag = ""
        if r["shift_id"] and owner != r["shift_user"]:
            flag = "  <-"
            mismatched += 1
        print(f"   {when:<10}{r['sale_number']:<16}"
              f"{money(r['total']):>10}  {rang:<22}{took:<22}"
              f"{str(held)[:18]:<20}{flag}")

    print(f"\n   {mismatched} of {len(rows)} were taken by somebody "
          f"other than the person whose shift they landed on.")

    # And the same day summed the way a cash-up reads it, by the two
    # different answers, so the size of the disagreement is visible rather
    # than inferred from the list above.
    for label, col in (("counted into whose shift", "shift_user"),
                       ("dispensed under whose code", "cashier_id"),
                       ("money taken by", "settled_by_id")):
        tally: dict = {}
        for r in rows:
            key = (r["shift_name"] if col == "shift_user"
                   else (r["full_name"] or r["username"])
                   if col == "cashier_id"
                   else (r["settled_name"] or r["settled_user"]))
            tally[key or "nobody"] = tally.get(key or "nobody", 0) \
                + float(r["total"] or 0)
        print(f"\n   {label}")
        for k, v in sorted(tally.items(), key=lambda kv: -kv[1]):
            print(f"      {str(k)[:30]:<32}{money(v):>12}")


def the_staff(db, pharmacy: int = 5) -> None:
    """Who can sign in at that branch, and whether they hold a shift.

    Printed with ids because two people can share a first name on a slip and
    the only thing a correction can be aimed at is an id.
    """
    rows = db.execute(text("""
        SELECT u.id, u.username, u.full_name, u.role, u.active,
               (SELECT count(*) FROM shifts sh
                 WHERE sh.user_id = u.id AND sh.status = 'open') AS open_now
          FROM users u WHERE u.pharmacy_id = :p ORDER BY u.id"""),
        {"p": pharmacy}).mappings().all()
    print(f"\n{len(rows)} account(s) at pharmacy {pharmacy}\n")
    for r in rows:
        held = (f"{r['open_now']} shift open" if r["open_now"] else "")
        print(f"   {r['id']:<5}{(r['username'] or ''):<18}"
              f"{(r['full_name'] or 'no name'):<30}{(r['role'] or ''):<14}"
              f"{'active' if r['active'] else 'DISABLED':<10}{held}")


def main() -> int:
    with SessionLocal() as db, unscoped():
        if "--staff" in sys.argv:
            ph = next((a for i, a in enumerate(sys.argv)
                       if i and sys.argv[i - 1] == "--pharmacy"), "5")
            the_staff(db, int(ph))
            return 0
        if "--who" in sys.argv:
            at = sys.argv.index("--who")
            day = sys.argv[at + 1] if len(sys.argv) > at + 1 else ""
            if not day:
                sys.exit("--who needs a date, as 2026-11-28.")
            ph = next((a for i, a in enumerate(sys.argv)
                       if i and sys.argv[i - 1] == "--pharmacy"), "5")
            who_served(db, day, int(ph))
            return 0
        if "--shifts" in sys.argv:
            at = sys.argv.index("--shifts")
            day = sys.argv[at + 1] if len(sys.argv) > at + 1 else ""
            if not day:
                sys.exit("--shifts needs a date, as 2026-11-28.")
            till = next((a for i, a in enumerate(sys.argv)
                         if i and sys.argv[i - 1] == "--till"), "")
            the_shifts(db, day, till)
            return 0
        wanted = [a for a in sys.argv[1:] if not a.startswith("-")]
        if not wanted:
            sys.exit(__doc__)
        for which in wanted:
            the_sale(db, which)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
