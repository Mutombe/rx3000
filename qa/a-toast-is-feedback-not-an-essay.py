# -*- coding: utf-8 -*-
"""Every toast is short, square, and says one thing.

WHAT A TOAST IS FOR

It is feedback. Something happened; the person who did it looks at the corner
of the screen for as long as it takes to read one line, and goes back to the
queue. This is a pharmacy operating system and the two screens it lives or dies
on, dispensing and the till, are worked at speed with somebody waiting.

A toast is therefore NOT the place for an explanation. One arrived reading

    This script for Simbarashe Manyaira. Dispensed.

over four wrapped lines, beside a button reading "Take the $0.08 shortfall at
the till". The patient's name was already on the screen behind it. The
shortfall's figure was the only new fact in either of them.

    Dispensed.                      $0.08 at the till

WHAT THIS CHECKS, AND WHAT IT CANNOT

The LENGTH of what is written, which is a proxy and a generous one. A message
carrying a product's name is longer at runtime than it reads here, and that is
the point: a line with no room to spare in the source has none at all on the
screen.

And the SHAPE: a toast and the dispensing chip share ONE radius, and it is the
small one. They were made square for a while, on the argument that a notice
passing through should not read as an object that belongs on the page. That was
overruled for a better reason: nothing else in this product has a hard corner,
so a square toast read as a different product rather than as a different kind of
thing. What the check is really for is that the two agree with each other and
with the rest of the product, whatever the radius is.

It cannot check whether the words are the right ones. That is a judgement, and
the limit exists to force it to be made.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

# This prints the product's own words back, and some of them carry an arrow or
# a middle dot. Windows hands Python a cp1252 console, which cannot encode
# either, so the guard died while REPORTING a real finding: it had done its job
# and then crashed describing it.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "frontend" / "src"
CSS = SRC / "styles.css"

#: One line at the toast's width, near enough. Over this and it wraps on the
#: screen it is read on, and a wrapped toast is one somebody stops to read
#: rather than glances at.
LIMIT = 64

#: Messages that have earned their length. Each is here because the extra words
#: prevent a mistake rather than describe one.
ALLOWED = {
    # A refusal that names the way out is not an essay; it is the only route
    # out of the state it reports.
    "Loyalty points cannot be redeemed offline. The balance cannot be checked.",
    "This sale could not be saved on the till, so it has NOT been recorded.",
}

QUOTED = re.compile(
    r'"([^"\\]*(?:\\.[^"\\]*)*)"'
    r"|'([^'\\]*(?:\\.[^'\\]*)*)'"
    r"|`([^`\\]*(?:\\.[^`\\]*)*)`"
)


def strip_comments(src: str) -> str:
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    return re.sub(r"^\s*//.*$", "", src, flags=re.M)


def joined(src: str) -> str:
    """Put a message split across lines by `+` back onto one line.

    A long message is usually WRITTEN long, as concatenation down the file,
    which is exactly the shape this is looking for. Joining first means the
    length measured is the length read.
    """
    return re.sub(r'\+\s*\n\s*(?=["\'`])', "+ ", src)


def unsubstituted(text: str) -> str:
    """Replace every `${...}` with a stand-in of about the length it renders.

    A template expression is long in the source and short on the screen:
    `${res.messages_sent}` is twenty characters here and one or two there.
    Counting the source punished the wrong thing, and the docstring above
    claimed it did not. So each one becomes a fixed stand-in and the measure
    is roughly what a person actually reads.

    Written as a scan rather than a regex because these nest: a conditional
    inside an expression carries its own braces, and a non-greedy match stops
    at the first one and leaves the rest as text.
    """
    out: list[str] = []
    i = 0
    while i < len(text):
        if text.startswith("${", i):
            depth = 1
            j = i + 2
            while j < len(text) and depth:
                if text[j] == "{":
                    depth += 1
                elif text[j] == "}":
                    depth -= 1
                j += 1
            #: A name, a number or a figure. Eight is a patient's first name,
            #: a sale number's tail, or $123.45.
            out.append("x" * 8)
            i = j
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


def literals(call: str) -> str:
    """The text of every string literal in one call, run together.

    Deliberately not a parser. It takes the quoted runs and measures what they
    will read as, with substitutions standing in at the length they typically
    render; see `unsubstituted`.
    """
    out = [next(g for g in m.groups() if g is not None)
           for m in QUOTED.finditer(call)]
    joined_up = " ".join(unsubstituted(x) for x in out)
    return re.sub(r"\s+", " ", joined_up).strip()


def messages() -> list[tuple[int, str, str, int]]:
    """Every toast and every dispensing chip line, with where it is written.

    LINE BY LINE, NOT ACROSS THE FILE. A lazy regex over the whole source with
    DOTALL ran from one backtick to a matching one thousands of lines later and
    reported a 39,835 character "message", which is a guard describing its own
    regex rather than the product.
    """
    out: list[tuple[int, str, str, int]] = []
    for f in sorted(SRC.rglob("*.tsx")):
        src = joined(strip_comments(f.read_text(encoding="utf-8")))
        rows = src.split("\n")
        for n, line in enumerate(rows, 1):
            for pattern in (r"toast\.(?:ok|warn|error)\((.*)",
                            r"\bsaid:\s*(.*)",
                            r"\blabel:\s*(.*?),\s*$"):
                m = re.search(pattern, line)
                if not m:
                    continue
                # `label:` ALSO NAMES A FILTER BUTTON AND A CHART SERIES. Only
                # the one paired with a `go:` is an action offered inside a
                # notice, which is what this is about. The rest are headings
                # and have every right to their words.
                if pattern.startswith(r"\blabel:") and not any(
                        "go:" in rows[k]
                        for k in range(n - 1, min(n + 2, len(rows)))):
                    continue
                text = literals(m.group(1))
                if text:
                    out.append((len(text), f.name, text, n))
                break
    return out


def the_words() -> list[str]:
    bad: list[str] = []
    for n, where, text, line in sorted(messages(), reverse=True):
        if text in ALLOWED or n <= LIMIT:
            continue
        bad.append(f'{where}:{line} is {n} characters, over {LIMIT}: "{text}"')
    return bad


def the_shape() -> list[str]:
    bad: list[str] = []
    css = CSS.read_text(encoding="utf-8")

    for selector, what in ((".toast", "a toast"),
                           (".doing-chip", "the dispensing chip")):
        m = re.search(re.escape(selector) + r"\s*\{(.*?)\}", css, re.S)
        if not m:
            bad.append(f"{selector} has no rule, so this guard is checking "
                       f"nothing about {what}")
            continue
        radius = re.search(r"border-radius:\s*([^;]+);", m.group(1))
        if not radius:
            bad.append(f"{what} sets no border-radius, so it inherits one")
        elif radius.group(1).strip() != "var(--r-sm)":
            bad.append(f"{what} has border-radius {radius.group(1).strip()}, "
                       f"not var(--r-sm). The toast and the chip appear in the "
                       f"same corner of the same screen and must agree; a "
                       f"literal here is also a radius that stops following "
                       f"the scale")
    return bad


def the_room() -> list[str]:
    """The sentence must be given the width, not what the button leaves over.

    THIS IS WHAT ACTUALLY WENT WRONG, and measuring words alone would not have
    caught it. The sentence in the screenshot was forty six characters, well
    inside any limit worth setting. It wrapped onto four lines because
    `.doing-what` had no `flex`, so it shrank to whatever the action button did
    not want, beside a button sitting comfortably on one line.

    Short words and no room is still four lines. Both halves are checked.
    """
    bad: list[str] = []
    css = CSS.read_text(encoding="utf-8")

    m = re.search(r"\.doing-what\s*\{(.*?)\}", css, re.S)
    if not m:
        bad.append(".doing-what has no rule, so the sentence takes whatever "
                   "width is left over")
    elif not re.search(r"flex:\s*1", m.group(1)):
        bad.append(".doing-what does not claim the width with `flex: 1`. It "
                   "then gets what the action button does not want, and a "
                   "forty six character sentence wraps onto four lines beside "
                   "a button on one")

    m = re.search(r"\.doing-act\s*\{(.*?)\}", css, re.S)
    if m and "nowrap" not in m.group(1):
        bad.append(".doing-act may wrap. An offered action is one line, or it "
                   "is the wrong words")
    return bad


def faults() -> list[str]:
    return the_shape() + the_room() + the_words()


def report() -> int:
    bad = faults()
    total = len(messages())
    if not bad:
        print(f"ok  all {total} toast and chip messages fit a line, and both "
              f"kinds of notice share one radius")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) too long for a glance, of {total}\n")
    for line in bad:
        print("  " + line)
    return 1


def plant() -> int:
    """Put a real essay back.

    Not the sentence from the screenshot: that one was forty six characters and
    wrapped for want of room, which `the_room` checks. This is the other half,
    a message too long however much space it is given.
    """
    f = SRC / "pages" / "Dispense.tsx"
    src = f.read_text(encoding="utf-8")
    needle = "toast.warn(`${money(owed)} to pay"
    at = src.find(needle)
    if at == -1:
        print("FAIL  could not plant: the shortfall toast has moved")
        return 1
    end = src.index(");", at) + 2
    essay = ("toast.warn(`${made.sale_number}: the scheme left "
             "${money(owed)} of ${money(made.total)}. It is on the till, "
             "under this script number.`);")
    f.write_text(src[:at] + essay + src[end:], encoding="utf-8")
    try:
        bad = the_words()
    finally:
        f.write_text(src, encoding="utf-8")
    if not bad:
        print("FAIL  an essay went back into a toast and this said nothing")
        return 1
    print(f"ok  planted fault caught: {bad[0][:130]}")
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
