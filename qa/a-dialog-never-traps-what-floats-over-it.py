# -*- coding: utf-8 -*-
"""A dialog does not become the screen for whatever is drawn over it.

WHAT WENT WRONG, AND WHY IT WAS INVISIBLE IN THE STYLESHEET

`.modal` carried `backdrop-filter: blur(30px)`. It painted nothing: `--surface`
is `#ffffff` by day and `#191920` by night, both fully opaque, so the blur of
whatever was behind the dialog sat under the dialog's own fill and no human
ever saw it. It read as a harmless piece of glass styling and survived every
pass over this file.

What it actually did is in the CSS positioning spec rather than in anything
visual. A `filter`, a `backdrop-filter`, a `transform`, a `perspective`, a
`contain` of layout or paint, or a `will-change` naming one of those, makes an
element the CONTAINING BLOCK for every `position: fixed` descendant. `fixed`
then means fixed to that box, not to the screen.

So a dialog opened from inside a dialog -- "Make these codes yours", reached
from the dosage code book, which is reached from the Directions field, which is
in the mixture dialog -- was laid out against the mixture dialog and then
clipped by it. Measured in the real application at 1366x768:

    the inner backdrop   188, 94   990 x 579
    the viewport           0,  0  1366 x 768

and the card's own heading was cut off above the dialog's top edge, which is
how it was reported: a half-sentence floating in the middle of the screen with
no title and no way to tell what it belonged to.

WHY A GUARD RATHER THAN A CAREFUL DEVELOPER

Because the property is free to add, looks like decoration, and breaks
something three components away that nobody is looking at. The next person to
want frosted glass on a dialog will add exactly this line for exactly the same
reason, and the failure will again show up somewhere else entirely.

WHAT THIS CHECKS

Every rule in the stylesheet whose selector names the dialog box itself, and
every rule naming a class a floating panel is drawn inside. None of them may
declare a property that creates a containing block for fixed positioning.

The backdrop is deliberately NOT checked. `.modal-backdrop` is itself fixed to
the viewport and fills it exactly, so a blur there contains fixed children
inside a box that is already the screen -- and that blur is the one in this
product a person can actually see.

Run: python qa/a-dialog-never-traps-what-floats-over-it.py [--plant]
"""
from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
CSS = ROOT / "frontend" / "src" / "styles.css"

#: Properties that make an element the containing block for `position: fixed`.
TRAPS = ("filter", "backdrop-filter", "-webkit-backdrop-filter", "transform",
         "perspective", "contain", "will-change")

#: The boxes that other things are drawn over the top of. A fixed descendant of
#: any of these has to mean fixed to the screen.
HOLDS_FLOATERS = (".modal", ".ft-modal", ".mix-modal", ".modal-narrow",
                  ".modal-wide", ".modal-full")

#: `contain: none` and `will-change: auto` are the initial values and trap
#: nothing; `transform: none` likewise.
HARMLESS = ("none", "auto", "initial", "unset", "revert")


def rules(css: str):
    """Every (selector list, declaration block, line number) in the file.

    Comments are stripped first, so a property written inside one -- and this
    file explains itself at length -- is not read as a declaration.
    """
    stripped = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"),
                      css, flags=re.S)
    for match in re.finditer(r"([^{}]+)\{([^{}]*)\}", stripped):
        selector = " ".join(match.group(1).split())
        if not selector or selector.startswith("@"):
            continue
        line = stripped[:match.start()].count("\n") + 1
        yield selector, match.group(2), line


def names_a_holder(selector: str) -> str | None:
    """The floated-over box this selector styles, or None.

    The selector has to END on the box: `.modal .thing` styles something
    inside a dialog and may trap whatever it likes, because nothing floats out
    of it. `.modal`, `.modal.is-wide` and `.ft-modal` are the box itself.
    """
    for one in selector.split(","):
        last = one.split()[-1].split(">")[-1].strip() if one.split() else ""
        # Drop pseudo-classes and pseudo-elements: `.modal:hover` is the modal.
        bare = re.split(r"::?", last)[0]
        for held in HOLDS_FLOATERS:
            if held in bare.split(":")[0].replace(".", " .").split():
                return held
            if bare == held or bare.startswith(held + "."):
                return held
    return None


def main() -> int:
    plant = "--plant" in sys.argv
    css = CSS.read_text(encoding="utf-8")
    if plant:
        # THE FAULT AS IT ARRIVED: one line of glass styling on the dialog.
        css = css.replace(".modal {\n  background: var(--surface);",
                          ".modal {\n  background: var(--surface);\n"
                          "  backdrop-filter: blur(30px);", 1)

    faults = []
    for selector, block, line in rules(css):
        held = names_a_holder(selector)
        if not held:
            continue
        for declaration in block.split(";"):
            if ":" not in declaration:
                continue
            prop, _, value = declaration.partition(":")
            prop = prop.strip().lower()
            value = value.strip().lower()
            if prop not in TRAPS or value in HARMLESS:
                continue
            faults.append(
                f"styles.css:{line}  `{selector}` declares `{prop}: {value}`. "
                f"That makes the dialog the containing block for every "
                f"`position: fixed` descendant, so anything drawn over it -- a "
                f"second dialog, a floated panel, a toast -- is laid out "
                f"against the dialog and clipped by it instead of covering the "
                f"screen.")

    if plant:
        if faults:
            print("ok  planted fault caught: " + faults[0])
            return 0
        print("FAIL  a dialog declaring `backdrop-filter` went unreported, so "
              "this guard would not have caught the fault it was written for")
        return 1

    if not faults:
        print(f"ok  no dialog traps what floats over it "
              f"({len(HOLDS_FLOATERS)} boxes checked against "
              f"{len(TRAPS)} properties)")
        return 0

    print(f"\nFAIL  {len(faults)} dialog(s) trapping what floats over them\n")
    for f in faults:
        print("  " + f)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
