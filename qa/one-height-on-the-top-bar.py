"""Every control on the top bar is the same height.

WHY THIS IS A GUARD AND NOT A TIDY-UP.

The bar had five heights on it and not one of them had been chosen. The
profile button was `height: auto`, so it came to whatever a 32px avatar plus
its padding and border happened to make - about 42px. The menu button was
38px. Two chips were 32px. The assistant chip was 30px. Each was locally
reasonable and the row was visibly crooked, which is the thing somebody sees
and cannot name.

`symmetry-is-a-rule-not-a-polish`: measure it and guard it, never nudge one
control until it looks right. So the rule is stated once here - everything
interactive on the top bar is `--control-sm` - and this fails the day a new
chip arrives with a height of its own, which is exactly how the last five
got there.

A STATIC READ OF THE STYLESHEET, deliberately. Measuring the real bar needs a
built front end, a running API and somebody signed in, so a browser check
would be skipped on every run that could not arrange all three - and a guard
that is usually skipped is not a guard. What is actually being asserted is a
property of the source: no control on this bar declares its own height.
"""
from __future__ import annotations

import pathlib
import re
import sys

CSS = (pathlib.Path(__file__).resolve().parent.parent
       / "frontend" / "src" / "styles.css")

#: Everything interactive that sits directly on the top bar.
CONTROLS = (".topbar-menu", ".ax-chip", ".update-chip", ".branch-chip", ".me")

#: The one height they must all declare.
HEIGHT = "var(--control-sm)"

#: Not a control: a hairline divider, which is meant to be shorter than what
#: it divides, and the avatar inside the profile button, which is sized to
#: fit that button rather than the bar.
IGNORED = (".topbar-sep", ".me-avatar")


def _blocks(css: str) -> dict[str, str]:
    """Every rule, as {selector: all of its declarations joined}.

    JOINED, NOT THE FIRST ONE. `.topbar-menu` is declared twice - once inside
    a `max-width` media query that only flips it to `display: inline-flex` on
    a phone, and once in the main stylesheet where its size is set. Keeping
    the first block found reported that the button sets no height, because
    the first block genuinely does not. Every height this selector declares
    has to agree, so every block it has is looked at.

    `:hover` and `.is-on` are different selectors and do not collide.
    """
    # COMMENTS COME OUT FIRST. This stylesheet explains itself at length, and
    # those explanations quote the very declarations being looked for - the
    # note on `.me` contains the words `height: auto` and `height:
    # var(--control-sm)` while describing the fault it fixed. Parsed as
    # source, a comment is a rule that says the opposite of the code.
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    out: dict[str, str] = {}
    for match in re.finditer(r"([^{}]+)\{([^{}]*)\}", css):
        body = match.group(2)
        for selector in match.group(1).split(","):
            selector = selector.strip()
            if selector:
                out[selector] = out.get(selector, "") + ";" + body
    return out


def faults() -> list[str]:
    css = CSS.read_text(encoding="utf-8")
    rules = _blocks(css)
    bad: list[str] = []

    for name in CONTROLS:
        body = rules.get(name)
        if body is None:
            bad.append(f"{name} has no rule in styles.css at all, so the bar "
                       f"cannot be checked. Was it renamed?")
            continue
        said = [h.strip() for h in
                re.findall(r"(?<![-\w])height\s*:\s*([^;}]+)", body)]
        if not said:
            bad.append(f"{name} sets no height, so it comes to whatever its "
                       f"contents make. That is how the bar ended up with "
                       f"five different heights on it.")
            continue
        for one in said:
            if one != HEIGHT:
                bad.append(f"{name} is {one}, not {HEIGHT}. Every control "
                           f"on the top bar is one height; a control that "
                           f"needs more room gets it from the token, not on "
                           f"its own.")

    # And the chips agree about their corners, too. A pill beside two
    # six-pixel chips reads as a different kind of thing rather than as the
    # same kind, emphasised.
    radii = {}
    for name in (".ax-chip", ".update-chip", ".branch-chip"):
        body = rules.get(name, "")
        found = re.search(r"border-radius\s*:\s*([^;}]+)", body)
        if found:
            radii[name] = found.group(1).strip()
    if len(set(radii.values())) > 1:
        said = ", ".join(f"{k} {v}" for k, v in radii.items())
        bad.append(f"The chips on the bar have different corners: {said}.")

    return bad


def report() -> int:
    bad = faults()
    for line in bad:
        print(f"  {line}")
    if bad:
        print(f"\n{len(bad)} fault(s) on the top bar.")
        return 1
    print(f"ok   every control on the top bar is {HEIGHT}, and the chips "
          f"share one corner radius")
    return 0


# ---------------------------------------------------------------- the plants
def plant(which: str) -> str:
    """Return the stylesheet with one fault put into it."""
    css = CSS.read_text(encoding="utf-8")
    if which == "a chip with a height of its own":
        return css.replace(
            "  height: var(--control-sm); padding: 0 12px; "
            "border-radius: var(--r-sm);",
            "  height: 30px; padding: 0 12px; border-radius: var(--r-sm);", 1)
    if which == "a control sized by its contents":
        return css.replace(
            "  height: var(--control-sm); padding: 0 var(--s1); "
            "box-sizing: border-box;",
            "  height: auto; padding: 0 var(--s1); box-sizing: border-box;", 1)
    if which == "a pill among the square chips":
        return css.replace(
            "height: var(--control-sm); padding: 0 12px; "
            "border-radius: var(--r-sm);",
            "height: var(--control-sm); padding: 0 12px; "
            "border-radius: var(--r-pill);", 1)
    raise SystemExit(f"no such plant: {which}")


PLANTS = ("a chip with a height of its own",
          "a control sized by its contents",
          "a pill among the square chips")


def _planted() -> int:
    """Each fault, put in and checked for in a fresh process.

    `a-plant-needs-a-fresh-process`: this one only reads a file, so it could
    re-read it in place - but the house rule is the house rule, and a guard
    that plants in-process is one refactor away from testing nothing.
    """
    import subprocess
    import tempfile

    original = CSS.read_text(encoding="utf-8")
    missed = []
    for which in PLANTS:
        broken = plant(which)
        if broken == original:
            print(f"  MISS  {which}: the plant changed nothing, so the "
                  f"anchor no longer matches the stylesheet.")
            missed.append(which)
            continue
        backup = tempfile.NamedTemporaryFile(
            "w", suffix=".css", delete=False, encoding="utf-8")
        backup.write(original)
        backup.close()
        try:
            CSS.write_text(broken, encoding="utf-8")
            run = subprocess.run(
                [sys.executable, "-E", str(pathlib.Path(__file__).resolve())],
                capture_output=True, text=True,
                env={"PYTHONDONTWRITEBYTECODE": "1", **_env()})
            caught = run.returncode != 0
            print(f"  {'caught' if caught else 'MISSED'}  {which}")
            if not caught:
                missed.append(which)
        finally:
            CSS.write_text(original, encoding="utf-8")
    return 1 if missed else 0


def _env() -> dict:
    import os
    return dict(os.environ)


if __name__ == "__main__":
    if "--plant" in sys.argv:
        raise SystemExit(_planted())
    raise SystemExit(report())
