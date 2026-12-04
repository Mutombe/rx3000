"""Put a swipe that was charged in ZiG back into the ZiG column, and
reconcile the shift it was counted on.

    python zig_swipe_remote.py "Anesu Ishemusekiwa" 2026-11-28
    python zig_swipe_remote.py "Anesu Ishemusekiwa" 2026-11-28 --slips 665.00,87.50
    python zig_swipe_remote.py "Anesu Ishemusekiwa" 2026-11-28 --slips 665.00,87.50 --write

Reads `SEED_TARGET_URL` from backend/.env, the same contract as
`check_remote.py`, before `app.config` is imported.

WHAT HAPPENED, AND WHY A SCRIPT RATHER THAN A SCREEN.

INV261100738 at Chinamano took a patient's 19.00 balance on the card machine.
That terminal is a dual account and charged 665.00 ZWG - 19.00 at the rate of
35, to the cent. The till recorded a USD swipe, because a tender opens in the
base currency and choosing "Swipe (card)" changes the method and not the
currency. The cash-up sheet files one row per instrument AND currency, so the
shift read Swipe-USD 19.00 with no USD slip behind it, and the cashier was
asked at the cash office for nineteen dollars she had never taken in dollars.

The product can now correct both halves - `retender` moves the currency, and
`Recheck` reconciles a committed count again - but her run was counted on
28 November and the sheet prints what was committed. So this does the two
corrections to her actual rows, using the SAME service functions the screens
call, with all of their refusals intact. Nothing here writes a column by hand.

WHAT IT WILL NOT DO.

It will not move a tender it cannot match to a slip you gave it. A swipe that
really was in USD looks exactly like one that was not, and the only thing
that tells them apart is the paper from the terminal. So the ZiG figures are
an argument, each one is matched to exactly one tender at the rate of the day,
and anything ambiguous is printed and skipped rather than guessed at.

It will not touch what anybody counted. The re-reconciliation reuses her
committed figures exactly as she typed them and works out only the system
side, which is the whole distinction between a correction and a second count.
"""
from __future__ import annotations

import os
import pathlib
import sys
from datetime import datetime, timedelta

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
WRITE = "--write" in sys.argv
SLIPS: list[float] = []
for flag in sys.argv[1:]:
    if flag.startswith("--slips="):
        SLIPS = [float(x) for x in flag.split("=", 1)[1].split(",") if x.strip()]
if "--slips" in sys.argv:
    at = sys.argv.index("--slips")
    if at + 1 < len(sys.argv):
        SLIPS = [float(x) for x in sys.argv[at + 1].split(",") if x.strip()]
        ARGS = [a for a in ARGS if a != sys.argv[at + 1]]

if len(ARGS) < 2:
    sys.exit('Say whose shift, and the day:\n'
             '  python zig_swipe_remote.py "Anesu Ishemusekiwa" 2026-11-28')
WANTED, DAY = ARGS[0], ARGS[1]
PHARMACY = int(ARGS[2]) if len(ARGS) > 2 else 5


def _target() -> str:
    # THE LOCAL SNAPSHOT, FOR REHEARSING THE SCRIPT ITSELF. Every path below
    # is the same; only the database differs. It exists because the one thing
    # that must not be rehearsed on production is a script nobody has run.
    if "--local" in sys.argv:
        return "sqlite:///" + (os.environ.get("RX_LOCAL_DB")
                               or str(pathlib.Path(__file__)
                                      .with_name("rx5000.db")))
    env = pathlib.Path(__file__).with_name(".env")
    if not env.exists():
        sys.exit("backend/.env not found; nothing to read the target from.")
    for line in env.read_text(encoding="utf-8").splitlines():
        if line.startswith("SEED_TARGET_URL="):
            url = line.split("=", 1)[1].strip()
            if url:
                return url
    sys.exit("SEED_TARGET_URL is not set in backend/.env.")


os.environ["DATABASE_URL"] = _target()

from app import models as m                                  # noqa: E402
from app.database import SessionLocal                        # noqa: E402
from app.services import cashup, currency, retender          # noqa: E402
from app.tenancy import set_current_pharmacy, unscoped       # noqa: E402

print(f"target: {os.environ['DATABASE_URL'].split('@')[-1].split('/')[0]}")
print(f"pharmacy {PHARMACY}  ·  {DAY}")
print("MODE: write\n" if WRITE else "MODE: dry run, nothing is saved\n")

db = SessionLocal()
set_current_pharmacy(PHARMACY)

start = datetime.strptime(DAY, "%Y-%m-%d")
until = start + timedelta(days=1)


def tidy(name: str) -> str:
    return " ".join((name or "").split()).strip().lower()


# ---------------------------------------------------------------- whose run
with unscoped():
    staff = db.query(m.User).filter(m.User.pharmacy_id == PHARMACY).all()
hits = [u for u in staff if tidy(u.full_name) == tidy(WANTED)]
if not hits:
    near = [u for u in staff if tidy(WANTED).split()[-1] in tidy(u.full_name)]
    print(f"nobody at this shop is called {WANTED!r}.")
    for u in near[:8]:
        print(f"  did you mean: {u.full_name}  ({u.role})")
    sys.exit(1)
if len(hits) > 1:
    for u in hits:
        print(f"  users#{u.id} {u.full_name} ({u.role})")
    sys.exit("More than one person has that name. Nothing changed.")
who = hits[0]

shifts = (db.query(m.Shift)
            .filter(m.Shift.user_id == who.id,
                    m.Shift.opened_at >= start, m.Shift.opened_at < until)
            .order_by(m.Shift.opened_at).all())
if not shifts:
    sys.exit(f"{who.full_name} has no shift opened on {DAY}.")
if len(shifts) > 1:
    print(f"{who.full_name} worked {len(shifts)} runs on {DAY}:")
    for s in shifts:
        print(f"  shift#{s.id}  run {s.run_number}  till {s.till_no or '-'}  "
              f"opened {s.opened_at:%H:%M}  "
              f"{'counted' if s.counted_at else 'not counted'}")
    print("\nAll of them are examined; a slip is moved onto whichever run "
          "holds its sale.")
print(f"\nperson: users#{who.id} {who.full_name}  ({who.role})")


def say_sheet(shift, heading: str) -> None:
    """What this run's cash-up says, per instrument and currency."""
    stored = {}
    try:
        import json
        stored = json.loads(shift.cashup_json or "{}")
    except ValueError:
        pass
    result = stored.get("result") or {}
    print(f"\n  {heading} — run {shift.run_number}, shift#{shift.id}")
    if not shift.counted_at:
        print("    not counted yet, so there is no committed sheet.")
        return
    rows = [r for r in (result.get("lines") or [])
            if r.get("counted") or r.get("system")
            or abs(r.get("difference") or 0) >= 0.005]
    if not rows:
        print("    counted, but no per-instrument breakdown was kept.")
    for r in rows:
        print(f"    {r.get('label', ''):<18} {r.get('currency') or '':<4} "
              f"system {float(r.get('system') or 0):>9.2f}   "
              f"counted {float(r.get('counted') or 0):>9.2f}   "
              f"difference {float(r.get('difference') or 0):>9.2f}")
    print(f"    {'the run is out by':<24} {float(result.get('variance') or 0):>9.2f}")
    print(f"    {'the drawer is out by':<24} "
          f"{float(result.get('cash_variance') or 0):>9.2f}")


for s in shifts:
    say_sheet(s, "as it stands")

# ------------------------------------------------------- the card tenders
cards = (db.query(m.SaleTender)
           .join(m.Sale, m.Sale.id == m.SaleTender.sale_id)
           .filter(m.SaleTender.shift_id.in_([s.id for s in shifts])
                   | m.Sale.shift_id.in_([s.id for s in shifts]))
           .filter(m.SaleTender.method == "card",
                   m.SaleTender.is_change.isnot(True))
           .all())
cards = [t for t in cards if (t.amount or 0) > 0]

print(f"\ncard payments on {DAY}: {len(cards)}")
base = currency.base_code()
offer: dict[float, list] = {}
for t in cards:
    sale = db.get(m.Sale, t.sale_id)
    code = (t.currency_code or "").upper()
    try:
        rate = currency.current_rate(db, "ZWG", at=sale.created_at)
    except currency.CurrencyError:
        rate = 0.0
    would = round(float(t.amount_in_base or 0) * rate, 2) if rate else None
    print(f"  tender#{t.id}  {sale.sale_number:<14} {sale.created_at:%H:%M}  "
          f"{float(t.amount or 0):>8.2f} {code:<4} "
          f"(base {float(t.amount_in_base or 0):>8.2f})"
          + (f"   = {would:,.2f} ZWG at {rate:g}" if would else
             "   no ZWG rate on file for that day"))
    if code == base and would:
        offer.setdefault(round(would, 2), []).append((t, sale, rate))

if not SLIPS:
    print("\nNothing has been changed. Give the ZiG figures off the FBC slips "
          "to move\nthe swipes that match them, for example:")
    print(f'  python zig_swipe_remote.py "{WANTED}" {DAY} --slips 665.00,87.50')
    db.close()
    raise SystemExit(0)

# --------------------------------------------------------- match the slips
print(f"\nslips given: {', '.join(f'{x:,.2f} ZWG' for x in SLIPS)}")
chosen = []
for want in SLIPS:
    found = offer.get(round(want, 2)) or []
    if not found:
        print(f"  {want:,.2f} ZWG — no USD card payment on these runs comes "
              "to that at the day's rate. Skipped.")
        continue
    if len(found) > 1:
        print(f"  {want:,.2f} ZWG — {len(found)} payments come to exactly "
              "that, so which one the slip belongs to cannot be told from "
              "here. Skipped:")
        for t, sale, _ in found:
            print(f"      tender#{t.id} on {sale.sale_number}")
        continue
    t, sale, rate = found[0]
    if any(c[0].id == t.id for c in chosen):
        print(f"  {want:,.2f} ZWG — already matched to tender#{t.id}. Skipped.")
        continue
    chosen.append((t, sale, rate, want))
    print(f"  {want:,.2f} ZWG — tender#{t.id} on {sale.sale_number} "
          f"({float(t.amount_in_base or 0):,.2f} {base} at {rate:g})")

if not chosen:
    print("\nNothing matched, so nothing would change.")
    db.close()
    raise SystemExit(1)

print(f"\nwould move {len(chosen)} payment(s) from {base} to ZWG:")
for t, sale, rate, want in chosen:
    print(f"  {sale.sale_number}: {float(t.amount or 0):,.2f} {base} becomes "
          f"{want:,.2f} ZWG. Its value in {base} stays "
          f"{float(t.amount_in_base or 0):,.2f} — the invoice, the VAT and "
          f"the claim do not move.")
print("\nand then reconcile the run(s) again, reusing what was counted.")

if not WRITE:
    print("\ndry run. Re-run with --write to apply it.")
    db.close()
    raise SystemExit(0)

# ------------------------------------------------------------------ do it
WHY = "A swipe was charged in ZiG and rung up in USD - FBC terminal slip"
touched = set()
for t, sale, rate, want in chosen:
    try:
        done = retender.move_instrument(
            db, sale=sale, tender=t, method="card",
            instrument=(t.instrument or ""), currency_code="ZWG",
            why=WHY, actor_id=None)
    except retender.RetenderError as refused:
        print(f"  {sale.sale_number}: REFUSED — {refused}")
        continue
    print(f"  {sale.sale_number}: now {done['amount_now']:,.2f} "
          f"{done['to_currency']} (was {done['moved']:,.2f} "
          f"{done['from_currency']}), value in base unchanged.")
    touched.add(t.shift_id or sale.shift_id)

for s in shifts:
    if s.id not in touched:
        continue
    if not s.counted_at:
        print(f"\n  run {s.run_number} was never counted, so there is no "
              "sheet to reconcile. It will be right when it is counted.")
        continue
    try:
        cashup.recount_against_corrected_system(
            db, s, why=WHY, actor_id=None)
        db.commit()
    except cashup.CountError as refused:
        print(f"\n  run {s.run_number}: REFUSED — {refused}")
        continue
    say_sheet(s, "as it now reads")

print("\nThe sheet keeps what it said before, with the reason against the "
      "change,\nand prints both. Download it again.")
db.close()
