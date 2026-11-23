"""What a percentage means when somebody is weighing it out.

WHY THIS IS NOT A CALCULATOR

A prescription says "hydrocortisone 1% cream, make 50 g". The sum is small —
0.5 g — and a pharmacist can do it standing up. What they cannot do standing up,
fifty times a day, with a queue, is do it without ever slipping a decimal.

So this works the sum out, shows its working, and then gets out of the way. The
pharmacist is always allowed to correct it. What it must never do is forget what
it originally calculated: a quantity that was overridden and a quantity that was
computed look identical on a shelf, and only one of them is a decision somebody
made.

WHAT A PERCENTAGE ACTUALLY MEANS

Nothing, until the basis is known. The same "1%" is three different weights:

    w/w   grams of ingredient per 100 grams of finished preparation
    w/v   grams of ingredient per 100 millilitres of finished preparation
    v/v   millilitres of ingredient per 100 millilitres

A cream is made up by weight and an oral solution by volume, so a system that
assumes grams everywhere will quietly under- or over-dose every liquid it
touches. The basis is therefore required, not defaulted: `BASIS_UNKNOWN` is a
blocking fault and not a warning.

Q.S.

"Quantity sufficient" is the base, and it is whatever is left when the actives
are taken out of the target. It is not an ingredient with a strength; it is the
remainder, and it is the line that makes the preparation add up. More than one
q.s. line cannot be resolved, because the remainder would have to be split and
nothing here knows how.

WHAT THIS DELIBERATELY DOES NOT DO

It does not decide that a prescription should have been 2%. It does not invent
a formula for a preparation it has not been given. Those are the prescriber's
and the pharmacist's, and a system that guesses at them is a system that will
one day guess wrong in a way nobody notices. Every formula here is one somebody
entered or saved; the arithmetic is all this file claims.
"""
from __future__ import annotations

from dataclasses import dataclass, field

#: The three ways a strength can be expressed, and what each one measures.
BASES = {
    "w/w": ("g", "g", "grams of ingredient in 100 g of preparation"),
    "w/v": ("g", "ml", "grams of ingredient in 100 ml of preparation"),
    "v/v": ("ml", "ml", "millilitres of ingredient in 100 ml of preparation"),
}

#: What the pharmacist asked for, as against what the sum produced.
CALCULATED = "calculated"
OVERRIDDEN = "pharmacist's own figure"

#: How much a reading can be out before it is worth saying. A balance reading
#: to two places cannot settle a rounding argument at the twelfth.
TOLERANCE = 0.005


@dataclass
class Ingredient:
    """One line of a formula, before and after the sum."""
    name: str
    #: The prescribed strength, as a percentage. None where the line is q.s.
    percent: float | None = None
    #: Where this line is the base, taking up whatever is left.
    qs: bool = False
    #: COUNTED, NOT WEIGHED. A tablet crushed into a syrup is a number of
    #: tablets. It is not a proportion of the preparation and it is not a
    #: volume of it, so it takes no percentage and it does not come off the
    #: q.s. base - a 100ml syrup made from ten tablets still needs 100ml of
    #: base, and subtracting the 10 is what made the remainder wrong.
    counted: bool = False
    #: What the sum produced. Never overwritten by an override.
    calculated: float | None = None
    #: What will actually be weighed. Equal to `calculated` unless somebody
    #: changed it.
    final: float | None = None
    unit: str = ""
    product_id: int | None = None
    note: str = ""

    @property
    def measure(self) -> str:
        """How this line is given out: counted, made up, or weighed."""
        return "counted" if self.counted else ("q.s." if self.qs else "weighed")

    @property
    def source(self) -> str:
        if self.final is None or self.calculated is None:
            return CALCULATED
        return (OVERRIDDEN if abs(self.final - self.calculated) > TOLERANCE
                else CALCULATED)

    @property
    def overridden(self) -> bool:
        return self.source == OVERRIDDEN


@dataclass
class Note:
    """Something worth saying about a formula, and how loudly."""
    #: blocking | warning | information
    level: str
    code: str
    says: str


@dataclass
class Formula:
    """A preparation, its ingredients, and whether it adds up."""
    target: float
    #: g or ml. The unit the preparation is made up to.
    unit: str
    basis: str
    ingredients: list[Ingredient] = field(default_factory=list)
    notes: list[Note] = field(default_factory=list)

    @property
    def blocked(self) -> bool:
        return any(n.level == "blocking" for n in self.notes)

    @property
    def weighed(self) -> float:
        """What is actually made up, which excludes anything counted.

        A count and a volume cannot be added. Ten tablets in a 100ml syrup
        read as 110ml here and then reported that the formula did not
        reconcile, about a preparation that was perfectly correct.
        """
        return round(sum(i.final or 0.0 for i in self.ingredients
                         if not i.counted), 4)

    @property
    def says(self) -> str:
        return _says(self)


def work_out(target: float, unit: str, basis: str,
             lines: list[Ingredient]) -> Formula:
    """Fill in every quantity a formula implies, and say what does not add up.

    The actives are worked out from their percentages against the target. The
    q.s. line, where there is one, takes whatever is left. An override is left
    exactly as the pharmacist set it, and the figure that would have been
    calculated is kept beside it.
    """
    basis = (basis or "").strip().lower()
    unit = (unit or "").strip().lower()
    formula = Formula(target=target, unit=unit, basis=basis,
                      ingredients=list(lines))

    # ---- the things that stop this being arithmetic at all --------------
    if basis not in BASES:
        formula.notes.append(Note(
            "blocking", "basis-unknown",
            "The basis has not been said, so a percentage here does not mean "
            "anything yet. One per cent is 1g in 100g for a cream and 1g in "
            "100ml for a solution, and those are different weights."))
        return formula

    ingredient_unit, preparation_unit, _ = BASES[basis]
    if unit and unit != preparation_unit:
        formula.notes.append(Note(
            "blocking", "unit-mismatch",
            f"This is made up to {unit}, but {basis} measures a preparation "
            f"in {preparation_unit}. One of the two is wrong."))
        return formula
    if target <= 0:
        formula.notes.append(Note(
            "blocking", "no-target",
            "Nothing can be worked out until it is known how much is being "
            "made."))
        return formula

    qs_lines = [i for i in formula.ingredients if i.qs]
    if len(qs_lines) > 1:
        formula.notes.append(Note(
            "blocking", "two-bases",
            f"{len(qs_lines)} lines are marked q.s. The remainder would have "
            f"to be split between them and nothing here knows in what "
            f"proportion, so it has to be said outright."))
        return formula

    # ---- the actives ----------------------------------------------------
    actives = 0.0
    percent_total = 0.0
    for line in formula.ingredients:
        if line.qs:
            continue
        if line.counted:
            # A COUNT IS NOT A QUANTITY OF THE PREPARATION.
            #
            # It is not added to `actives`, so the base below still makes the
            # preparation up to its full target. That one `continue` is the
            # whole of "the q.s. for tablets is hard to work out on screen".
            if line.percent is not None:
                formula.notes.append(Note(
                    "warning", "counted-has-percent",
                    f"{line.name} is counted out in whole units, so a "
                    f"strength of {line.percent}% cannot be applied to it. "
                    f"Say how many to use instead."))
            if line.final is None:
                formula.notes.append(Note(
                    "warning", "nothing-said",
                    f"{line.name} has neither a strength nor a quantity, so "
                    f"nothing has been worked out for it."))
                continue
            line.calculated = (line.calculated if line.calculated is not None
                               else line.final)
            line.unit = line.unit or "tablets"
            continue
        if line.percent is None:
            # A line can carry a quantity without a percentage: somebody who
            # knows they want 2g of something should not have to convert it to
            # a percentage first to be allowed to type it.
            if line.final is None:
                formula.notes.append(Note(
                    "warning", "nothing-said",
                    f"{line.name} has neither a strength nor a quantity, so "
                    f"nothing has been worked out for it."))
                continue
            line.calculated = line.calculated if line.calculated is not None \
                else line.final
        else:
            line.calculated = round(line.percent / 100.0 * target, 4)
            percent_total += line.percent
            if line.final is None:
                line.final = line.calculated
        line.unit = line.unit or ingredient_unit
        actives += line.final or 0.0

    # ---- and the base, which is the remainder ---------------------------
    if qs_lines:
        base = qs_lines[0]
        base.calculated = round(target - actives, 4)
        # Q.S. ALWAYS FOLLOWS THE SUM, and this is the whole meaning of the
        # words: the base is not a quantity somebody chose, it is whatever is
        # left once the actives are in. Keeping a previous figure here the way
        # an active's override is kept made the base look hand-set the moment
        # any active changed — the formula then stopped adding up to its own
        # target, and a rescale carried the old base over and warned about it.
        # Somebody who wants to pin the base to a figure is not asking for q.s.
        base.final = base.calculated
        base.unit = base.unit or preparation_unit
        if base.calculated < 0:
            formula.notes.append(Note(
                "blocking", "over-full",
                f"The actives come to {actives:,.4g}{preparation_unit} and the "
                f"preparation is only {target:,.4g}{preparation_unit}. There "
                f"is no room left for {base.name}."))

    # ---- the things worth saying but not worth stopping for -------------
    if percent_total > 100 + TOLERANCE:
        formula.notes.append(Note(
            "warning", "over-100",
            f"The strengths add up to {percent_total:,.4g} per cent. That is "
            f"possible in a preparation that is all actives, and it is also "
            f"what a mistyped decimal looks like."))

    made = formula.weighed
    if abs(made - target) > max(TOLERANCE, target * 0.0001):
        formula.notes.append(Note(
            "warning", "does-not-reconcile",
            f"The ingredients come to {made:,.6g}{preparation_unit} against a "
            f"target of {target:,.6g}{preparation_unit}. "
            + ("Nothing is marked q.s., so there is no line to take up the "
               "difference." if not qs_lines else
               "A quantity has been changed by hand since the base was worked "
               "out.")))

    for line in formula.ingredients:
        if (line.final or 0) < 0:
            formula.notes.append(Note(
                "blocking", "negative",
                f"{line.name} comes to a negative quantity, which cannot be "
                f"weighed."))
        if line.overridden:
            formula.notes.append(Note(
                "information", "overridden",
                f"{line.name} was worked out as "
                f"{line.calculated:,.6g}{line.unit} and set to "
                f"{line.final:,.6g}{line.unit} by hand."))
    return formula


def strength_of(quantity: float, target: float) -> float | None:
    """The other direction: what percentage a weighed quantity represents.

    A pharmacist who knows they are putting in 0.5g of something, in 50g, is
    entitled to be told that this is 1% rather than made to work it out so the
    software will accept it.
    """
    if not target:
        return None
    return round(quantity / target * 100.0, 6)


def scale(formula: Formula, to: float) -> Formula:
    """The same formula, for a different batch size.

    The percentages are what the formula IS; the quantities are what this batch
    happens to need. So scaling re-runs the sum at the new target rather than
    multiplying the old answers, which keeps one rounding step instead of two.

    AN OVERRIDE IS NOT SCALED, and this is the part worth being careful about.
    Somebody who set 0.55g where the sum said 0.50g had a reason, and this
    cannot know whether the reason scales. Those lines come back as they were,
    carrying a note that says so, for the pharmacist to settle.
    """
    # A COUNTED LINE HAS NO PERCENTAGE TO RECOMPUTE FROM.
    #
    # Everything else is worked out again from its strength against the new
    # target. A count cannot be: "ten tablets" is not a proportion of
    # anything. So it is scaled from its own figure by the ratio of the two
    # batch sizes and rounded to a whole unit - twice the syrup is twice the
    # tablets, and half a tablet is not what the count meant.
    ratio = (to / formula.target) if formula.target else 1.0
    kept = []
    for line in formula.ingredients:
        counted_now = None
        if line.counted and line.final is not None:
            counted_now = float(max(0, round(line.final * ratio)))
        kept.append(Ingredient(
            name=line.name, percent=line.percent, qs=line.qs,
            counted=line.counted,
            unit=line.unit, product_id=line.product_id, note=line.note,
            # The hand-set figure is carried over untouched; everything else
            # is worked out again from the percentage.
            final=(counted_now if line.counted
                   else (line.final if line.overridden else None))))
    out = work_out(to, formula.unit, formula.basis, kept)
    for line in out.ingredients:
        if line.overridden:
            out.notes.append(Note(
                "warning", "override-not-scaled",
                f"{line.name} was set by hand at {line.final:,.6g}{line.unit} "
                f"for the old batch size and has been left at that figure. "
                f"The sum for this batch makes it "
                f"{line.calculated:,.6g}{line.unit}."))
    return out


def _says(formula: Formula) -> str:
    """The formula in one sentence, for somebody who reads nothing else."""
    if formula.blocked:
        first = next(n for n in formula.notes if n.level == "blocking")
        return first.says
    if not formula.ingredients:
        return "Nothing has been added yet."
    _, preparation_unit, _ = BASES.get(formula.basis, ("", formula.unit, ""))
    bits = []
    for line in formula.ingredients:
        if line.qs:
            bits.append(f"{line.name} to make up to "
                        f"{formula.target:,.6g}{preparation_unit}")
        elif line.counted:
            # A space before the noun: "10 tablets", not "10tablets". The
            # weighed branch below runs the figure and the unit together
            # because "0.5g" is how a weight is written and "10tablets" is
            # not how a count is.
            bits.append(f"{line.name} {line.final:,.6g} "
                        f"{line.unit or 'tablets'}")
        else:
            bits.append(f"{line.name} {line.final:,.6g}{line.unit}")
    warned = [n for n in formula.notes if n.level == "warning"]
    tail = f" {warned[0].says}" if warned else ""
    return (f"To make {formula.target:,.6g}{preparation_unit}: "
            + "; ".join(bits) + "." + tail)
