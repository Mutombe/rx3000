"""A compounded preparation adds up to what was asked for.

WHY THIS NEEDS A GUARD AND NOT A UNIT TEST

The sums here are small enough to do standing up. That is exactly the danger:
0.5g is obviously right and 5g is obviously wrong, and neither is obvious at
all when it is the fortieth preparation of the day and the batch size changed
halfway through. What a patient gets is whatever the last number on the screen
said, so the arithmetic has to hold under the awkward cases rather than the
example in the textbook.

THE THREE PROPERTIES THAT MATTER

  * A formula adds up to its target. If the actives come to 0.55 instead of
    0.50 because somebody rounded up, the base has to come down by 0.05, or the
    preparation is not the size it claims to be.

  * A percentage without a basis is not a quantity. One per cent is 1g in 100g
    of a cream and 1g in 100ml of a solution. Defaulting that assumption is how
    every liquid a system touches ends up quietly mis-dosed, so an unstated
    basis blocks rather than warns.

  * What a pharmacist chose is never confused with what the machine worked out,
    and is never silently scaled. Somebody who set 0.55g where the sum said
    0.50g had a reason. Doubling that to 1.10g for a double batch assumes the
    reason scales, which this cannot know.

THE FAULT THIS WAS WRITTEN AFTER

The base was first treated like any other line: keep whatever figure is already
there. But q.s. does not mean a figure, it means the remainder. The moment any
active was overridden the base kept its old value, the preparation stopped
adding up to its own target, and a rescale carried the stale base across and
warned about a hand-set figure nobody had set. That is what `--plant` restores.

Run: python qa/a-formula-adds-up.py [--plant]
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.services import formulation                           # noqa: E402
from app.services.formulation import Ingredient, scale, work_out  # noqa: E402

TOLERANCE = 0.0001


def main() -> int:
    plant = "--plant" in sys.argv
    original = formulation.work_out

    if plant:
        # THE FAULT AS IT WAS: the base keeps whatever it already held instead
        # of being re-derived, so the formula stops adding up the moment an
        # active is changed by hand.
        def patched(target, unit, basis, lines):
            held = {id(l): l.final for l in lines if l.qs and l.final is not None}
            out = original(target, unit, basis, lines)
            for line in out.ingredients:
                if line.qs and id(line) in held:
                    line.final = held[id(line)]
            return out
        formulation.work_out = patched

    faults = []
    try:
        w = formulation.work_out

        # ---- the brief's own example ---------------------------------
        f = w(50, "g", "w/w", [Ingredient("Hydrocortisone", percent=1),
                               Ingredient("Base", qs=True)])
        if abs((f.ingredients[0].final or 0) - 0.5) > TOLERANCE:
            faults.append(f"1% of 50g came to {f.ingredients[0].final}, not 0.5")
        if abs(f.weighed - 50) > TOLERANCE:
            faults.append(f"the formula totals {f.weighed}, not its 50g target")

        # ---- a hand-set active, which the base must absorb -----------
        f.ingredients[0].final = 0.55
        f = w(50, "g", "w/w", f.ingredients)
        if abs(f.weighed - 50) > TOLERANCE:
            faults.append(
                f"after a quantity was set by hand the preparation totals "
                f"{f.weighed}g against a 50g target. The base is q.s. — the "
                f"remainder — so it has to come down by exactly what the "
                f"active went up by, or the preparation is not the size its "
                f"own label claims")
        if not f.ingredients[0].overridden:
            faults.append("a hand-set quantity is not being reported as one, "
                          "so nobody can tell it from a calculated figure")
        if abs((f.ingredients[0].calculated or 0) - 0.5) > TOLERANCE:
            faults.append("the originally calculated figure was overwritten by "
                          "the override, so what the machine worked out is lost")

        # ---- scaling, which must not scale a decision ----------------
        big = scale(f, 100)
        if abs((big.ingredients[0].final or 0) - 0.55) > TOLERANCE:
            faults.append(
                f"a hand-set 0.55g became {big.ingredients[0].final}g when the "
                f"batch was doubled. Scaling somebody's deliberate figure "
                f"assumes their reason scales, which nothing here knows")
        if abs(big.weighed - 100) > TOLERANCE:
            faults.append(f"the scaled formula totals {big.weighed}, not 100")
        if not any(n.code == "override-not-scaled" for n in big.notes):
            faults.append("a hand-set quantity was carried into a new batch "
                          "size without saying so")

        # ---- a percentage with no basis is not a quantity ------------
        none_said = w(50, "g", "", [Ingredient("Hydrocortisone", percent=1)])
        if not none_said.blocked:
            faults.append(
                "a formula with no basis was allowed through. One per cent is "
                "1g in 100g of a cream and 1g in 100ml of a solution, and "
                "guessing between them mis-doses every liquid it touches")

        # ---- and one that cannot fit --------------------------------
        over = w(10, "g", "w/w", [Ingredient("A", percent=60),
                                  Ingredient("B", percent=70),
                                  Ingredient("Base", qs=True)])
        if not over.blocked:
            faults.append("130 per cent of actives in a 10g preparation was "
                          "not refused, so the base came out negative")
    finally:
        formulation.work_out = original

    if plant:
        if faults:
            print("ok  planted fault caught: the base kept its old figure "
                  "instead of taking up the remainder, so the preparation "
                  "stopped adding up to its own target")
            return 0
        print("FAIL  a formula that does not add up went unreported")
        return 1

    if not faults:
        print("ok  formulas add up to their target, a basis is required before "
              "a percentage means anything, and a pharmacist's own figure is "
              "neither forgotten nor silently scaled")
        return 0

    print(f"\nFAIL  {len(faults)} fault(s) in the formulation engine\n")
    for line in faults:
        print("  " + line)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
