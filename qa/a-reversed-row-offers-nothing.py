"""A reversed dispensing says so, and offers nothing to press.

    python -E qa/a-reversed-row-offers-nothing.py
    python -E qa/a-reversed-row-offers-nothing.py --plant

WHY THIS EXISTS

    "did you make sure in the dispensary history that a reversed item, has
     no other action buttons except a label that says 'Reversed', dont
     break out UI alignment, this makes sense right ?"

It did not. Only the Reverse icon was withheld on a reversed row - the test
was `r.claim_status !== "reversed"` on that one button. The paperclip, the
printer and the dots stayed, so a claim that had been taken back still
offered to file a script against it, reprint its label, add it to a bill and
withdraw it again. Four controls whose endpoints either refuse or do
something nobody meant, on the one row where there is nothing left to do.

A control that cannot honestly be pressed is worse than no control, because
somebody presses it.

AND THE ALIGNMENT, WHICH IS THE OTHER HALF OF THE ASK. `.dh-actions` is a
grid of four FIXED tracks, and its own comment records the day a fourth child
silently pushed every claim row onto a second line - nothing overflowed,
nothing was clipped, and a width measurement agreed it fitted, because it did
fit, on two lines. So the label spans `1 / -1` rather than sitting in a
track: one line, one width, and every icon on every other row stays put.

MEASURED IN A REAL BROWSER before this was written, on a seeded reversed row
with ordinary rows above and below it:

    reversed row   0 visible buttons, label "Reversed", colour rgb(60,59,71)
    ordinary rows  3 and 4 buttons, unchanged
    all 11 cells   right edge 1608, width 176, row height 45

This guard is the cheap daily version of that: the browser check needs a
reversed claim that has a dispensing behind it, and CareXpress has none -
every one of their reversed claims is a claim with no dispensing, which is
why this fault survived so long unseen.

No browser, no database, no network.
"""
from __future__ import annotations

import os
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
PAGE = ROOT / "frontend" / "src" / "pages" / "DispensingHistory.tsx"
SHEET = ROOT / "frontend" / "src" / "styles.css"


def _actions_cell(source: str) -> str:
    """The one `<td className="actions dh-actions">` and everything in it.

    Read by brace-free bracket counting over `<td` / `</td>`, because the cell
    holds four controls, a RowMenu and several hundred lines of comment, and a
    regex for "the next </td>" finds the first one INSIDE it.
    """
    start = source.index('<td className="actions dh-actions">')
    depth = 0
    i = start
    while i < len(source):
        if source.startswith("<td", i):
            depth += 1
        elif source.startswith("</td>", i):
            depth -= 1
            if depth == 0:
                return source[start:i + 5]
        i += 1
    raise AssertionError("the actions cell never closes")


def _without_comments(tsx: str) -> str:
    """Comments say what a button WOULD do; only code puts one on a row."""
    tsx = re.sub(r"\{/\*.*?\*/\}", "", tsx, flags=re.S)
    return re.sub(r"/\*.*?\*/", "", tsx, flags=re.S)


def the_cell_answers_reversed_before_anything_else(page: str) -> list[str]:
    """The branch has to come FIRST, or the controls are drawn and then hidden.

    A reversed test applied per-button is how this was wrong to begin with:
    four controls each deciding for themselves, and three of them deciding no.
    """
    cell = _actions_cell(page)
    wrong = []
    if 'said?.word === "Reversed"' not in cell:
        return ["the actions cell does not ask whether the claim was reversed"]
    where = cell.index('said?.word === "Reversed"')
    before = _without_comments(cell[:where])
    if "<button" in before:
        wrong.append("a button is drawn before the reversed branch is reached")
    return wrong


def a_reversed_row_offers_nothing(page: str) -> list[str]:
    """Inside the reversed branch: one label, no controls."""
    cell = _actions_cell(page)
    # SAY IT, DO NOT RAISE IT. The check above reports a missing test and this
    # one used to crash on the same source, so a plant printed a traceback
    # instead of a sentence - caught, but unreadable, and a guard nobody can
    # read is a guard nobody fixes.
    if 'said?.word === "Reversed"' not in cell:
        return ["there is no reversed branch, so every row offers everything"]
    where = cell.index('said?.word === "Reversed"')
    # The branch runs to the `) : (<>` that opens the ordinary case.
    try:
        ends = cell.index(") : (<>", where)
    except ValueError:
        return ["the reversed branch has no ordinary case after it, so every "
                "row would lose its controls"]
    branch = _without_comments(cell[where:ends])
    wrong = []
    if "<button" in branch:
        wrong.append("the reversed row still renders a button")
    if "RowMenu" in branch:
        wrong.append("the reversed row still renders the dots menu")
    if "dh-reversed" not in branch:
        wrong.append("the reversed row carries no label")
    if ">\n                          Reversed\n" not in branch \
            and ">Reversed<" not in branch.replace(" ", "").replace("\n", ""):
        wrong.append("the label does not read 'Reversed'")
    return wrong


def an_ordinary_row_keeps_its_controls(page: str) -> list[str]:
    """Or "no buttons on a reversed row" passes by stripping every row.

    This is the plant that would otherwise be free: delete the controls and
    the headline check goes green.
    """
    cell = _actions_cell(page)
    where = cell.index(") : (<>")
    rest = _without_comments(cell[where:])
    wrong = []
    buttons = rest.count("<button")
    if buttons < 3:
        wrong.append(f"an ordinary row draws {buttons} button(s); it had the "
                     "reverse, the paperclip and the printer")
    # ON THE CONDITION, NOT ON THE COUNT.
    #
    # Counting `<button` alone cannot tell a control that is offered from one
    # whose branch can never be taken: the first plant written here turned
    # `{r.claim_id ? (` into `{false ? (`, which strips the reverse control
    # from every row in the product and leaves the source text untouched. The
    # guard passed. So the condition is read, not the markup.
    #
    # AND THE CONDITION HAS TO BE MATCHED TO ITS OWN BUTTON. Looking for the
    # bare text `{r.claim_id ? (` is not enough either: the paperclip is
    # behind the same test a few lines down, so the plant could blind the
    # reverse control and the string was still there. The pairing is what is
    # asserted - this condition, opening THIS button.
    if not re.search(r"\{r\.claim_id \? \(\s*<button\s+"
                     r'className="icon-btn is-reverse"', rest):
        wrong.append("the reverse control is no longer offered on claim rows; "
                     "its condition has been changed or removed")
    if not re.search(r"r\.prescription_id \? \(\s*<button", rest):
        wrong.append("the cash row's script filing is no longer offered")
    if "RowMenu" not in rest:
        wrong.append("an ordinary row has lost the dots menu")
    if "icon-btn is-gap" not in rest:
        wrong.append("the empty slot has gone, so a cash row's icons will "
                     "shift out of their tracks")
    return wrong


def the_label_spans_the_whole_cell(sheet: str) -> list[str]:
    """`1 / -1`, or the word sits in one track and leaves three hidden slots.

    `.dh-actions` is four fixed tracks. A child placed in the last one draws
    under the dots' column with the cell still three slots wide; a fifth child
    would go to a second row, silently, which this sheet has already been
    bitten by once.
    """
    rule = re.search(r"td\.actions\.dh-actions \.dh-reversed \{(.*?)\}",
                     sheet, flags=re.S)
    if not rule:
        return ["there is no style for .dh-reversed, so the label falls into "
                "track one and the cell keeps four tracks of empty space"]
    body = rule.group(1)
    wrong = []
    if "grid-column: 1 / -1" not in body:
        wrong.append("the label does not span the cell's four tracks")
    if "justify-self: end" not in body:
        wrong.append("the label is not aligned to the edge the dots end on")
    if "height: var(--control-sm)" not in body:
        wrong.append("the label does not take a control's height, so the row "
                     "can change height when a claim is reversed")
    return wrong


def main() -> int:
    page = PAGE.read_text(encoding="utf-8")
    sheet = SHEET.read_text(encoding="utf-8")
    checks = [(the_cell_answers_reversed_before_anything_else, page),
              (a_reversed_row_offers_nothing, page),
              (an_ordinary_row_keeps_its_controls, page),
              (the_label_spans_the_whole_cell, sheet)]
    bad = 0
    for check, source in checks:
        wrong = check(source)
        name = check.__name__.replace("_", " ")
        if wrong:
            bad += len(wrong)
            print(f"FAIL  {name}")
            for line in wrong:
                print(f"        {line}")
        else:
            print(f"ok    {name}")
    if bad:
        print(f"\n{bad} problem(s).")
        return 1
    print("\n  a reversed dispensing says 'Reversed' and offers nothing,")
    print("  across all four tracks, and every other row is untouched.")
    print("\nok")
    return 0


PLANTS = {
    "1": (PAGE,
          '{said?.word === "Reversed" ? (',
          '{false ? (',
          "stop asking whether the claim was reversed, which is the state "
          "this screen shipped in"),
    "2": (SHEET,
          "  grid-column: 1 / -1;\n  justify-self: end;",
          "  justify-self: end;",
          "let the label sit in one track, leaving three hidden slots beside "
          "it and the word under the dots' column"),
    "3": (PAGE,
          "                      {r.claim_id ? (\n"
          "                        <button\n"
          '                          className="icon-btn is-reverse"',
          "                      {false ? (\n"
          "                        <button\n"
          '                          className="icon-btn is-reverse"',
          "take the reverse control off every row, so 'a reversed row offers "
          "nothing' passes because nothing offers anything"),
    "4": (SHEET,
          "  height: var(--control-sm);\n  padding: 0 var(--s2);",
          "  padding: 0 var(--s2);",
          "let the label find its own height, so a reversed row is a "
          "different height from the rest of the column"),
}


if __name__ == "__main__":
    if "--plant" in sys.argv:
        named = [a for a in sys.argv[sys.argv.index("--plant") + 1:]
                 if a in PLANTS]
        failed = []
        for key in (named or list(PLANTS)):
            path, frm, to, what = PLANTS[key]
            original = path.read_text(encoding="utf-8")
            if frm not in original:
                print(f"plant {key}: anchor gone from {path.name}; "
                      "the guard cannot prove itself.")
                raise SystemExit(2)
            print(f"\n--- plant {key}: {what}")
            try:
                path.write_text(original.replace(frm, to, 1), encoding="utf-8")
                env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
                done = subprocess.run(
                    [sys.executable, "-E", str(pathlib.Path(__file__))],
                    capture_output=True, text=True, env=env)
                sys.stdout.write(done.stdout)
                sys.stdout.write(done.stderr[-500:] if done.returncode else "")
                code = done.returncode
            finally:
                path.write_text(original, encoding="utf-8")
            if code == 0:
                failed.append(key)
        if failed:
            print(f"\nPLANT(S) {', '.join(failed)} PASSED, "
                  "so the guard proves nothing there.")
            raise SystemExit(1)
        print("\nevery plant was caught, as they must be.")
        raise SystemExit(0)
    raise SystemExit(main())
