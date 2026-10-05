"""Put the right mark on every action button whose verb names an act.

WHY A SCANNER AND NOT A REGULAR EXPRESSION

The obvious pattern for an opening tag is `<button[^>]*>`, and it is wrong
here, because almost every button in this product carries an arrow function:

    <button className="btn" onClick={() => setFailing(null)}>Cancel</button>

`[^>]*` stops at the `>` of `=>`, so the "body" comes out as
`setFailing(null)}>Cancel` and the label is lost in it. Measured with that
pattern, 257 buttons looked as though they had complicated labels. They had
"Cancel", "Restore", "Retire" and "Did not deliver".

So this walks the tag, counting braces and respecting quotes, and stops at the
first `>` that is actually the end of the tag. Then it takes the body up to the
matching close tag, which is enough because these do not nest.

WHAT IT WILL NOT TOUCH

A button that already carries a mark. A body with an element or an expression
in it, because the label is then conditional or decorated and the verb is not
a single word anybody can look up. And any verb not in the table, which is the
honest answer for "Only", "The patient" and "Never mind": a mark that does not
mean something precise is noise on a screen people scan.

Run from the repository root:
    python tools/add_button_icons.py            # say what it would do
    python tools/add_button_icons.py --write    # do it
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from button_icons import icon_for                           # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "frontend" / "src"
TAGS = ("button", "Link", "BusyButton")
#: A mark already there, in any of the shapes this codebase writes one.
HAS_ICON = re.compile(r"<[A-Z][A-Za-z0-9]*[\s/]")


def end_of_tag(src: str, start: int) -> int:
    """Index just past the `>` that closes the opening tag at `start`.

    Counts `{}` and skips over quoted strings, so the `>` in `=>` inside a
    handler does not end the tag.
    """
    depth = 0
    i = start
    quote = ""
    while i < len(src):
        ch = src[i]
        if quote:
            if ch == "\\":
                i += 2
                continue
            if ch == quote:
                quote = ""
        elif ch in "\"'`":
            quote = ch
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        elif ch == ">" and depth == 0:
            return i + 1
        i += 1
    return -1


def buttons(src: str):
    """Every action button: (tag, open_start, open_end, body_end)."""
    for m in re.finditer(r"<(" + "|".join(TAGS) + r")\b", src):
        tag = m.group(1)
        open_end = end_of_tag(src, m.start())
        if open_end < 0 or src[open_end - 2] == "/":        # self closing
            continue
        close = src.find(f"</{tag}>", open_end)
        if close < 0:
            continue
        yield tag, m.start(), open_end, close


def wants_icon(opening: str) -> bool:
    if "className=" not in opening:
        return False
    cls = re.search(r'className=(?:"([^"]*)"|\{`([^`]*)`\})', opening)
    return bool(cls) and "btn" in (cls.group(1) or cls.group(2) or "")


QUOTED = re.compile(r"""\"([^\"]*)\"|'([^']*)'|`([^`]*)`""")
BRACED = re.compile(r"\{[^{}]*\}")


def icon_for_body(body: str) -> str | None:
    """The mark for a button whose words may be decided while it runs.

    A LABEL CAN BE AN EXPRESSION; A MARK DOES NOT HAVE TO BE.

    A third of what was left said something like
    `{editing ? "Save patient" : "Add patient"}`. Both branches are the same
    ACT — a form footer confirming — so the mark is the same whichever way the
    ternary goes, and putting it beside the expression is correct and needs no
    new state.

    So every string the expression could produce is read, and the mark is only
    taken when they all agree. `{open ? "Close" : "Choose another"}` produces
    two different acts and is left bare, which is the right answer: a mark that
    contradicts the word under it is worse than no mark.
    """
    if "{" not in body:
        label = " ".join(body.split())
        return icon_for(label) if label else None
    words = [a or b or c for a, b, c in QUOTED.findall(body)]
    # Any bare text outside the braces too, as in `{n} selected`.
    outside = " ".join(BRACED.sub(" ", body).split())
    if outside:
        words.append(outside)
    names = {icon_for(w) for w in words if w.strip()}
    return names.pop() if len(names) == 1 else None


def run(write: bool) -> int:
    touched = 0
    files = 0
    for f in sorted(SRC.rglob("*.tsx")):
        src = f.read_text(encoding="utf-8")
        edits: list[tuple[int, str]] = []
        icons: set[str] = set()

        for tag, start, open_end, close in buttons(src):
            opening = src[start:open_end]
            if not wants_icon(opening):
                continue
            body = src[open_end:close]
            if HAS_ICON.search(body) or "<" in body:
                continue
            name = icon_for_body(body)
            if not name:
                continue
            edits.append((open_end, f'<{name} size={{14}} weight="bold" /> '))
            icons.add(name)

        if not edits:
            continue
        for at, text in sorted(edits, reverse=True):
            src = src[:at] + text + src[at:]
        src = add_imports(src, icons)
        touched += len(edits)
        files += 1
        if write:
            f.write_text(src, encoding="utf-8")
        else:
            print(f"  {len(edits):3d}  {f.relative_to(SRC)}  "
                  + ", ".join(sorted(icons)))
    print(f"{touched} button(s) in {files} file(s)"
          + ("" if write else "  (nothing written; pass --write)"))
    return 0


def add_imports(src: str, icons: set[str]) -> str:
    """Make sure every mark used is imported, without disturbing the rest."""
    m = re.search(r'import\s*\{([^}]*)\}\s*from\s*"@phosphor-icons/react";', src)
    if m:
        have = {x.strip() for x in m.group(1).split(",") if x.strip()}
        need = sorted(have | icons)
        return (src[:m.start()]
                + "import { " + ", ".join(need) + ' } from "@phosphor-icons/react";'
                + src[m.end():])
    # No icon import yet. BEFORE THE FIRST IMPORT, not after the last one:
    # an import may span several lines, and a bare `import {` on its own
    # line is how this product writes a long one, so "after the last line
    # starting with import" landed INSIDE one and broke the file. The top of
    # the import block is always a safe place to stand.
    lines = src.split(chr(10))
    first = next((i for i, l in enumerate(lines) if l.startswith("import ")),
                 len(lines))
    lines.insert(first,
                 "import { " + ", ".join(sorted(icons))
                 + ' } from "@phosphor-icons/react";')
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(run("--write" in sys.argv))
