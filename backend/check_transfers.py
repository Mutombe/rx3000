"""Check the transcribed transfers against the paper's own arithmetic.

WHAT THIS IS FOR. The lines in `ibt_data/transfers.py` were read off
photographs. A photograph read by eye can be misread, and a pharmacy shelf is
not where that should be discovered. Their printout carries two independent
checks and this applies both:

  per line      QTY x COST = NETT. Three numbers on one row that have to
                agree, so a misread digit in any of them fails against the
                other two.

  per document  the lines sum to the printed SUB TOTAL, and the quantities
                sum to the printed item count. A line read correctly but
                MISSED entirely passes the first check and fails this one.

A document that fails is not loaded. It is listed, with the line, for a
person to check against the paper.

    python -E check_transfers.py
"""
import sys

sys.path.insert(0, "ibt_data")

from transfers import TRANSFERS                               # noqa: E402

def line_tolerance(packs: int) -> float:
    """How far a line's arithmetic may be out before it is a misreading.

    NOT A FIXED TOLERANCE, AND THE DATA TAUGHT ME THAT. The first version
    allowed half a cent, which is right if the printed cost is the cost. It
    is not: on CRN0000246 a line reads 12 x 2.89 and totals 34.64, where
    12 x 2.89 is 34.68. Their system holds the cost to more decimals than
    it prints - 34.64 / 12 is 2.8867 - and rounds it for the column.

    That is their display, not my reading, and the document itself proves
    it: the same page's lines sum to 724.30 against a printed 724.30 and
    341 packs against a printed 341. A misread digit could not do that.

    So the slack is the biggest error a cost rounded to two decimals can
    produce, which is half a cent MULTIPLIED BY THE PACKS. A one-pack line
    still has to agree to the cent; a hundred-pack line is allowed the fifty
    cents that rounding can actually account for, and no more.
    """
    return max(0.005, packs * 0.005 + 0.005)


def main() -> int:
    bad: list[str] = []
    print()
    for doc in TRANSFERS:
        ref = doc["reference"]
        lines = doc["lines"]
        rounding = doc.get("printed_rounding", 0.0)

        wrong = []
        for code, name, packs, cost, nett in lines:
            made = round(packs * cost, 2)
            if abs(made - nett) > line_tolerance(packs):
                wrong.append(f"{code} {name[:34]}: {packs} x {cost:.2f} = "
                             f"{made:.2f}, printed {nett:.2f}")

        total = round(sum(l[4] for l in lines), 2)
        packs = sum(l[2] for l in lines)
        # A DOCUMENT WHOSE TOTAL THE SCAN CUT OFF CANNOT BE RECONCILED, and
        # saying so is the whole point. CRN0002399's printed total reads
        # "905.9" with a digit missing, so there is nothing to check the
        # lines against - only each line's own arithmetic, which is weaker:
        # it catches a misread digit and not a line missed altogether.
        if doc["printed_total"] is None:
            print(f"  {'OK  ' if not wrong else 'FAIL'} {ref:12s} "
                  f"{len(lines):>3} lines  nett {total:>9,.2f} / "
                  f"the page's total is CUT OFF BY THE SCAN - per-line "
                  f"arithmetic only")
            for w in wrong:
                print(f"        line: {w}")
                bad.append(f"{ref}: {w}")
            continue
        money_gap = round(abs(total - doc["printed_total"]), 2)
        count_gap = abs(packs - doc["printed_items"])

        ok = not wrong and money_gap <= rounding + 0.005 and count_gap < 0.01
        print(f"  {'OK  ' if ok else 'FAIL'} {ref:12s} "
              f"{len(lines):>3} lines  "
              f"nett {total:>9,.2f} / printed {doc['printed_total']:>9,.2f}"
              f"{'' if not rounding else f' (rounds {rounding:.2f})'}  "
              f"packs {packs:>4} / printed {doc['printed_items']:>5,.0f}")
        for w in wrong:
            print(f"        line: {w}")
            bad.append(f"{ref}: {w}")
        if money_gap > rounding + 0.005:
            msg = (f"the lines come to {total:,.2f} and the page says "
                   f"{doc['printed_total']:,.2f} - {money_gap:,.2f} apart")
            print(f"        total: {msg}")
            bad.append(f"{ref}: {msg}")
        if count_gap >= 0.01:
            msg = (f"the packs come to {packs} and the page says "
                   f"{doc['printed_items']:,.0f}")
            print(f"        packs: {msg}")
            bad.append(f"{ref}: {msg}")

    done = sum(len(d["lines"]) for d in TRANSFERS)
    print(f"\n  {len(TRANSFERS)} document(s), {done} line(s), "
          f"{len(bad)} thing(s) to check against the paper.")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
