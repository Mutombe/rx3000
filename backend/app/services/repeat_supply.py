"""Can this repeat go out today — and when nobody can say, saying that.

THE FAULT THIS EXISTS BECAUSE OF.

A repeat line loaded from a pharmacy's previous system carries the medicine,
the patient and when it is next due. It does not carry HOW MUCH: the export had
no such column, so `PrescriptionItem.quantity` is NULL on every line that came
in that way. At CareXpress that is **3,642 of the 3,789 lines the call sheet
picks up on an ordinary day** — ninety-six per cent of the page.

Three readers of that column answered three different wrong things:

  * the call sheet compared it to the shelf with no guard at all, and threw
    ``'>=' not supported between instances of 'int' and 'NoneType'`` — a 500 at
    the counter, on the first row, so the page never loaded. That is the one
    somebody reported.
  * two others wrote ``on_hand >= (item.quantity or 0)``. Nothing is always
    enough, so every one of those lines reported as **ready to supply**. Same
    fault, silent, and the number it feeds is the one an owner acts on.
  * dispensing one priced ``per_unit * item.quantity`` and crashed as well.

The cause is not the missing guard. It is that a question needing a number was
being answered for lines that have no number — and `or 0` is not a guard, it is
an invented answer. So the verdict here has three values and not two, and the
third one is the honest one.

NEVER A DASH, AND NEVER A ZERO. The sentence says what is missing in words,
because "0 of 0" on a call sheet reads as a line somebody has already dealt
with.
"""
from __future__ import annotations

#: What the verdict means, said once so three endpoints cannot word it three
#: ways. `None` is "cannot be judged", which is not "no".
UNKNOWN_SAYS = "This repeat does not say how many, so it cannot be checked " \
               "against the shelf."


def judge(on_shelf: float | int | None,
          wanted: float | int | None) -> tuple[bool | None, str]:
    """``(verdict, says)`` for one repeat line.

    ``verdict`` is True when the shelf holds it, False when it does not, and
    **None when the line never said how much** — which no caller may treat as
    either of the other two. ``says`` is the sentence for the screen, and it is
    returned even when the verdict is plain, so a cell is never a bare tick
    somebody has to hover to understand.
    """
    shelf = 0 if on_shelf is None else on_shelf
    if wanted is None:
        return None, UNKNOWN_SAYS
    if shelf >= wanted:
        return True, f"{_count(shelf)} on the shelf, {_count(wanted)} needed."
    if not shelf:
        return False, f"None on the shelf, and {_count(wanted)} is needed."
    return False, (f"Only {_count(shelf)} on the shelf against "
                   f"{_count(wanted)} needed.")


def _count(n: float | int) -> str:
    """A count as a pharmacy writes it: 30, not 30.0."""
    try:
        whole = float(n)
    except (TypeError, ValueError):
        return str(n)
    return f"{int(whole):,}" if whole.is_integer() else f"{whole:,.2f}"


def tally(verdicts) -> dict:
    """How a list of verdicts breaks down, for the figures above a list.

    THE UNKNOWN ONES ARE COUNTED SEPARATELY AND NOT ROLLED INTO EITHER SIDE.
    Rolling them into "cannot supply" invents a shortage and a blocked value
    an owner would act on; rolling them into "can" invents stock. They are
    their own number, and the screen says what it is.
    """
    rows = list(verdicts)
    return {
        "can_supply": sum(1 for v in rows if v is True),
        "cannot_supply": sum(1 for v in rows if v is False),
        "quantity_unknown": sum(1 for v in rows if v is None),
    }
