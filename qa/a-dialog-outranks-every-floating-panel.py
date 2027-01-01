"""Nothing that floats may sit on top of a dialog.

WHAT THIS COST, MEASURED ON THE LIVE ESTATE

On 1 January 2027 a till at CareXpress could not void a sale. `bzhou` pressed
Reverse on INV270100113 four times - 13:36, 13:37, 13:55 and 13:59 - and every
one came back 428, "this needs a second person". Not one `/api/step-up` was
ever posted. The manager stood there and typed her password into a dialog
whose Authorise button was not hers to press.

The RX-Assistant dock is `position: fixed` at the bottom-right and stood at
`z-index: 120`. `.modal-backdrop` - EVERY dialog in this product - stands at
50. So the dock sat on top of every modal, and a modal is centred, which puts
its action buttons exactly where the dock is. The press went into the
assistant's conversation pane.

It had already bitten once the same morning, on the supplier record, where it
swallowed "Record an invoice". That fix padded the foot of the page so content
could be scrolled clear - which cannot help a dialog, because a dialog is
fixed and is not in the page's flow. Two reports, one cause, and the first fix
addressed the half that was visible.

WHAT IS ASSERTED

Every element in the stylesheet that is `position: fixed` with a `z-index`
must either be above the scrim it is a part of, or below the dialog layer.
There is no legitimate third option: a floating helper that outranks a dialog
is a helper that can eat a confirmation, and a confirmation is the last thing
standing between a counter and an irreversible act.

The dialog layer is `.modal-backdrop`'s own z-index, read from the sheet
rather than typed here, so moving the dialog layer moves the test with it.

    python -E qa/a-dialog-outranks-every-floating-panel.py [--plant]
"""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
SHEET = ROOT / "frontend" / "src" / "styles.css"

#: EVERY LAYER THAT STANDS ABOVE THE DIALOG LAYER TODAY, AND WHY.
#:
#: This is a baseline, not a blessing. Most of these are right: a `Select`
#: opened from inside a dialog must draw over it, a drawer is its own modal,
#: a toast reports what happened and is read over whatever is open. The point
#: of listing them is that a NEW one shows up as a change rather than as
#: nothing - which is how the assistant dock came to sit over every
#: confirmation in the product without anyone choosing that.
#:
#: Adding a name here is a decision: you are saying this panel may cover a
#: dialog's buttons. Say why, in the value.
ABOVE_ON_PURPOSE = {
    ".scan-sheet": "the scanning sheet takes the screen while a phone shoots",
    ".rx-dx-pop": "a diagnosis picker opened from inside the script dialog",
    ".cell-tip": "a cell's tooltip, which has to clear whatever it sits in",
    ".rx-dx-shade": "that picker's own shade",
    ".cell-menu": "a cell's menu, same reason as its tooltip",
    ".tc-taking": "the card terminal, which owns the screen while it reads",
    ".tc-bar": "as above",
    ".doing": "the running-work bar, read over anything it is running under",
    ".sel-panel": "a Select opened INSIDE a dialog must draw over it",
    ".df-panel": "a date field opened inside a dialog, same",
    ".lock": "the screen lock is above everything by definition",
    ".bulk-bar": "the floating multi-select bar",
    ".dl-stack": "a download's progress, read over whatever is open",
    ".drawer": "a drawer is its own modal layer",
    ".drawer-scrim": "that drawer's scrim",
    ".tip": "a tooltip",
    ".cf-backdrop": "a second backdrop of its own",
    ".lock-bar": "the lock's own bar",
    ".shell > .sidebar": "the rail, which a centred dialog does not reach",
    ".toasts": "a toast reports what happened and is read over anything",
    ".shell:not(.is-collapsed) .nav-scrim": "the rail's scrim on a phone",
}

passed = failed = 0


def ok(what):
    global passed
    passed += 1
    print(f"  ok   {what}")


def no(what, why):
    global failed
    failed += 1
    print(f"  X    {what}\n       {why}")


def rules(css: str):
    """Every rule with both `position: fixed` and a numeric `z-index`."""
    out = []
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", css):
        sel, body = m.group(1).strip(), m.group(2)
        if "position:" not in body or "fixed" not in body:
            continue
        z = re.search(r"z-index:\s*(-?\d+)", body)
        if not z:
            continue
        out.append((sel.split("\n")[-1].strip(), int(z.group(1))))
    return out


def main() -> int:
    css = SHEET.read_text(encoding="utf-8", errors="replace")

    layer = re.search(
        r"\.modal-backdrop\s*\{[^}]*z-index:\s*(\d+)", css, re.S)
    if not layer:
        no("the dialog layer states its z-index",
           "`.modal-backdrop` has none, so nothing can be ranked against it")
        return 1
    dialog = int(layer.group(1))
    ok(f"the dialog layer is z-index {dialog}")

    found = rules(css)
    ok(f"there is something to check ({len(found)} fixed, ranked rules)")

    bad = []
    for sel, z in found:
        if z <= dialog:
            continue
        if any(keep == sel or keep in sel for keep in ABOVE_ON_PURPOSE):
            continue
        bad.append(f"{sel} at {z}")

    if bad:
        no("no NEW floating panel outranks a dialog",
           f"{len(bad)}: " + "; ".join(bad[:6])
           + "\n       A dialog's buttons are centred, which is exactly where"
             "\n       a bottom-right panel sits. If this one genuinely"
             "\n       belongs over a dialog, name it in ABOVE_ON_PURPOSE"
             "\n       with the reason. See the module note.")
    else:
        ok("no floating panel outranks a dialog but the ones that should")

    # The one that did it, by name, so a revert is caught even if the rule
    # above is ever loosened.
    dock = re.search(r"\.ax-dock\s*\{[^}]*z-index:\s*(\d+)", css, re.S)
    if not dock:
        no("the assistant dock states its z-index", "it has none")
    elif int(dock.group(1)) >= dialog:
        no("the assistant dock sits below dialogs",
           f"it is {dock.group(1)} against the dialog layer's {dialog}; this "
           f"is the rank that stopped a till voiding a sale")
    else:
        ok(f"the assistant dock sits below dialogs "
           f"({dock.group(1)} against {dialog})")

    print(f"\n  {passed} passed, {failed} failed\n")
    return 1 if failed else 0


PLANTS = {
    "the dock is put back above dialogs": (
        "frontend/src/styles.css",
        "position: fixed; right: var(--s5); bottom: var(--s5); z-index: 45;",
        "position: fixed; right: var(--s5); bottom: var(--s5); z-index: 120;",
    ),
}


def plant() -> int:
    missed = []
    for name, (rel, frm, to) in PLANTS.items():
        path = ROOT / rel
        was = path.read_text(encoding="utf-8")
        if frm not in was:
            print(f"  ??   could not plant: {name}")
            missed.append(name)
            continue
        path.write_text(was.replace(frm, to, 1), encoding="utf-8")
        try:
            hurt = main()
            if hurt == 0:
                print(f"  X    NOT CAUGHT: {name}")
                missed.append(name)
            else:
                print(f"  ok   caught: {name}")
        finally:
            path.write_text(was, encoding="utf-8")
    print(f"\n  {len(PLANTS) - len(missed)}/{len(PLANTS)} plants caught\n")
    return 1 if missed else 0


if __name__ == "__main__":
    print(__doc__.strip().split("\n")[0])
    print()
    sys.exit(plant() if "--plant" in sys.argv else main())
