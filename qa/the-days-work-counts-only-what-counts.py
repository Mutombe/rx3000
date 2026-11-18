"""A figure nobody can defend is worse than no figure.

    python qa/the-days-work-counts-only-what-counts.py
    python qa/the-days-work-counts-only-what-counts.py --plant

WHAT THIS IS ABOUT

The dispensary performance screen is read to judge a day, and two of its
figures were counting things that are not money.

  A CREDIT NOTE WAS A SALE. `_sales_by_day` excluded `void` and not
  `credited`, while `pos_router`, `stock_router` and `dispensing_router` all
  say `("void", "credited")`. Two words mean the same thing here - the money
  did not stay with the pharmacy - so every refund raised was counted as
  takings, and as margin on top of it. There are no credited rows in the data
  yet; the importer writes them from CRN lines and `fiscal_router` writes one
  for every credit note raised, so it was a wrong figure waiting for the first
  refund.

  A REFUSED CLAIM WAS INCOME. `_claims_by_day` summed `amount_claimed` across
  every claim whatever the scheme had said. On one real day that is fifteen
  claims counted where ten were answered, five were refused outright, and the
  refused ones carried the larger figures. Asked for from the counter in four
  words: "a rejected claim does not count".

WHAT IS CHECKED

  1. a sale that is void OR credited is out of the day's money.
  2. only `approved` and `partial` put anything into what a fund allowed, and
     `submitted`, `deferred`, `rejected` and `reversed` each put in nothing.
  3. what a fund allowed is kept per currency and never summed into one
     number - a fund answers in its own currency and the sale does not. See
     `the-fund-code-decides-the-currency`.
  4. the patient's own part includes a refused claim, because a refusal
     leaves the whole bill with the patient and the till really did collect
     it.
  5. what was taken is read from the tenders, which is where it is recorded -
     a sale carries no "amount paid" column at all.
  6. the screen says the rule out loud, because these figures get questioned
     at a handover and that is the moment they have to be arguable.
"""
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
PERF = ROOT / "backend" / "app" / "services" / "dispensary_performance.py"
BAND = ROOT / "frontend" / "src" / "components" / "TheDaysWork.tsx"


def faults() -> list[str]:
    bad: list[str] = []
    if not PERF.exists():
        return ["`dispensary_performance.py` is gone."]
    perf = PERF.read_text(encoding="utf-8", errors="replace")

    # 1 -- a credit note is not a sale.
    sales = re.search(r"def _sales_by_day\([\s\S]*?\n\ndef ", perf)
    body = sales.group(0) if sales else ""
    if not body:
        bad.append("`_sales_by_day` is gone.")
    elif 'notin_(("void", "credited"))' not in body:
        bad.append(
            "The day's money does not exclude BOTH `void` and `credited`. A "
            "credit note is a refund, so counting one as takings adds money "
            "the pharmacy gave back - and adds margin on it too.")

    # 2 -- only an answered claim is money.
    if "ANSWERED_YES" not in perf:
        bad.append(
            "`ANSWERED_YES` is gone, so there is nothing saying which claim "
            "statuses put money on the books.")
    else:
        spec = re.search(r"ANSWERED_YES = \(([^)]*)\)", perf)
        listed = {s.strip().strip('"\'')
                  for s in (spec.group(1).split(",") if spec else [])
                  if s.strip()}
        if listed != {"approved", "partial"}:
            bad.append(
                f"What counts as money is now {sorted(listed)}. Only "
                f"`approved` and `partial` are answers that put anything on "
                f"the books: `submitted` and `deferred` have not been "
                f"answered, `rejected` was refused, and `reversed` was paid "
                f"and taken back.")
        claims = re.search(r"def _claims_by_day\([\s\S]*?\n\ndef ", perf)
        cbody = claims.group(0) if claims else ""
        if "amount_approved" not in cbody:
            bad.append(
                "The day's medical-aid figure is not built from "
                "`amount_approved`. What was ASKED for is not income - a "
                "refused claim asks for the full amount and pays nothing.")
        if "claims_refused" not in cbody or "claims_waiting" not in cbody:
            bad.append(
                "A refused or unanswered claim is dropped silently instead of "
                "being counted as what it is. A figure that quietly leaves "
                "them out looks like a bad day rather than a pending one.")

    # 3 -- never one number across currencies.
    day = re.search(r"def the_day\([\s\S]*?\n\ndef ", perf)
    dbody = day.group(0) if day else ""
    if not dbody:
        bad.append("`the_day` is gone, so the band has nothing behind it.")
    else:
        if "aid_allowed" not in dbody:
            bad.append("`the_day` no longer reports what the funds allowed.")
        if re.search(r"sum\(\s*allowed\.values\(\)\s*\)", dbody):
            bad.append(
                "What the funds allowed is summed into one number. A fund "
                "answers in ITS currency and a sale does not, so one figure "
                "across currencies is a number about nothing.")
        # 4
        if "patient_part" not in dbody:
            bad.append(
                "The patient's own part is gone. It is the one claim figure "
                "that CAN be added up - it is in the pharmacy's own currency "
                "- and a refusal leaves the whole bill with the patient.")
        # 5
        if "SaleTender" not in dbody:
            bad.append(
                "What was taken is no longer read from the tenders. A sale "
                "has no `amount_paid` column, so anything else is a guess at "
                "what is in the drawer.")

    # 6 -- the rule is on the screen.
    if not BAND.exists():
        bad.append("`TheDaysWork.tsx` is gone, so the day is not on screen.")
    else:
        band = BAND.read_text(encoding="utf-8", errors="replace")
        for phrase, why in (
            ("refused claim is not counted",
             "that a refused claim is not money"),
            ("never was handed over" if "never was handed over" in band
             else "never handed over",
             "that a script nobody collected is not a script"),
        ):
            if phrase not in band:
                bad.append(
                    f"The band no longer says {why}. These figures get "
                    f"questioned at a handover, and the sentence under them "
                    f"is what makes them arguable rather than disputed.")
    return bad


def report(bad: list[str]) -> int:
    if not bad:
        print("ok   the day's work counts only what counts")
        return 0
    print(f"\nFAIL  {len(bad)} figure(s) that cannot be defended\n")
    for line in bad:
        print("  " + line)
    return 1


def plant() -> int:
    """Let a credit note be a sale again, which is where this started."""
    was = PERF.read_text(encoding="utf-8", newline="")
    broken = was.replace('.filter(Sale.status.notin_(("void", "credited")))',
                         '.filter(Sale.status != "void")', 1)
    if broken == was:
        print("PLANT could not find the sales filter.")
        return 1
    try:
        PERF.write_text(broken, encoding="utf-8", newline="")
        done = subprocess.run([sys.executable, "-E", str(__file__)],
                              capture_output=True, text=True, cwd=str(ROOT))
        if done.returncode == 0:
            print("PLANT NOT CAUGHT - a credit note counts as takings again")
            return 1
        print("plant caught:")
        for line in done.stdout.splitlines():
            if "credited" in line:
                print("   " + line.strip()[:140])
                break
        return 0
    finally:
        PERF.write_text(was, encoding="utf-8", newline="")


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
