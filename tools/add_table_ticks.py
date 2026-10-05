"""Give a hand written table its ticks, its bulk bar and its export.

WHY A CODEMOD AND NOT FORTY SIX EDITS

The three insertions are always the same shape — a header tick, a row tick, the
bar — and the only thing that varied per page was which columns the export
should carry. That was the judgement that made this a day's work rather than an
afternoon, and it has been removed: the export now takes every plain field off
the row and names it from its own key, which is both automatable and better.
A spreadsheet is opened to do what the screen could not, so the fields the
screen left out are often the ones the question needs.

WHAT IT HAS TO FIND, AND WHAT IT REFUSES TO GUESS

  The rows being drawn, and the variable each one is called. Taken from the
  `.map(` that feeds the `<tbody>`.

  The id. Taken from the `key=` on the row element, because a React list
  already has to have one and it is already unique.

  Where the bar goes. After the `</table>`.

A page it cannot read is left alone and named at the end. Fifteen of the forty
six were only ever going to be done by hand; the point of this is the other
thirty one, and a codemod that half-edits a file it did not understand is worse
than one that skips it.

Run from the repository root:
    python tools/add_table_ticks.py            # say what it would do
    python tools/add_table_ticks.py --write    # do it
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGES = ROOT / "frontend" / "src" / "pages"

#: A row's noun, for the bar: "3 drivers selected". Taken from the file name,
#: which is what the screen is called, singularised crudely because "3 driver
#: selected" is the only thing worse than getting it wrong in a comment.
def noun_for(name: str) -> str:
    words = re.sub(r"(?<!^)(?=[A-Z])", " ", name.replace(".tsx", "")).lower()
    if words.endswith("ies"):
        return words[:-3] + "y"
    if words.endswith("ses") or words.endswith("ches"):
        return words[:-2]
    if words.endswith("s"):
        return words[:-1]
    return words


class CannotRead(Exception):
    """This page is not one of the shapes above, so it is left alone."""


def find_tbody_map(src: str) -> tuple[int, str, str]:
    """(index just after the map's `(`, the row variable, the rows expression)."""
    body = src.find("<tbody>")
    if body == -1:
        raise CannotRead("no <tbody>")
    m = re.search(r"\{\s*([\w.?\[\]]+)\s*\.map\(\s*\(?\s*(\w+)\s*\)?\s*=>\s*\(",
                  src[body:body + 1200])
    if not m:
        raise CannotRead("no row map under the <tbody>")
    return body + m.end(), m.group(2), m.group(1)


def find_row_open(src: str, at: int) -> tuple[int, str]:
    """Where the row element's opening tag ends, and the id expression on it."""
    m = re.search(r"<(tr|RowLink)\b", src[at:at + 400])
    if not m:
        raise CannotRead("no <tr> or <RowLink> starting the row")
    start = at + m.start()
    depth, quote, i = 0, "", start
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
            break
        i += 1
    else:
        raise CannotRead("the row's opening tag never closes")
    opening = src[start:i + 1]
    key = re.search(r"key=\{([^}]+)\}", opening)
    if not key:
        raise CannotRead("the row has no key= to take an id from")
    return i + 1, key.group(1).strip()


def do(path: Path) -> tuple[str, str]:
    src = path.read_text(encoding="utf-8")
    if "useRowPicker" in src or "useSelection" in src or "<DataTable" in src:
        raise CannotRead("already has ticks")

    after_map, row_var, rows_expr = find_tbody_map(src)
    row_open_end, id_expr = find_row_open(src, after_map)

    head = src.find("<thead>")
    if head == -1:
        raise CannotRead("no <thead>")
    head_tr = src.find("<tr>", head)
    if head_tr == -1 or head_tr > src.find("<tbody>"):
        raise CannotRead("no header row")

    close = src.find("</table>")
    if close == -1:
        raise CannotRead("no </table>")

    noun = noun_for(path.name)

    # THE HOOK SITS OUTSIDE THE GUARD THE TABLE SITS INSIDE.
    #
    # A page that draws `{overview && <table>…}` has narrowed `overview` only
    # INSIDE that expression, so a hook at the top of the component sees the
    # nullable thing. Sixteen pages failed on exactly that. Optional chaining
    # down the path and an empty list at the end costs nothing where the value
    # is never null, and is the difference between a codemod that works and one
    # that works on the easy half.
    safe_rows = rows_expr.replace("?.", ".").replace(".", "?.")
    # And the id: a `key=` may be `row.id` where id is `number | null`, which
    # does not satisfy `(row) => number`. The list is empty in that case and the
    # callback never runs, but the type still has to be true.
    safe_id = f"Number({id_expr})"

    hook = (
        "  /* Ticks, the bar and the export. The rows passed are the ones ON\n"
        "     SCREEN, so a filter or a page turn drops the ticks for anything\n"
        "     that left; see hooks/useRowPicker.tsx. */\n"
        f"  const pick = useRowPicker({safe_rows} ?? [], "
        f"({row_var}) => {safe_id}, "
        f'{{ noun: "{noun}" }});\n'
    )

    # Insert from the back so earlier offsets stay valid.
    out = src
    out = out[:close] + "      {pick.bar}\n      " + out[close:]
    out = out[:row_open_end] + f"\n                {{pick.cell({row_var})}}" \
        + out[row_open_end:]
    out = out[:head_tr + 4] + "\n              {pick.head}" + out[head_tr + 4:]

    # THE HOOK GOES IMMEDIATELY BEFORE THE RETURN THAT DRAWS THE TABLE.
    #
    # The first try put it after the last `useState` in the file, which is
    # wrong in two ways that broke twenty three pages: a file with several
    # components puts it in whichever one declared state last, and a page that
    # computes `shown` between its state and its return gets a hook that uses
    # `shown` before it exists.
    #
    # By the return, every local the component has is in scope, which is the
    # whole reason a component is written in that order.
    tbody_at = out.index("<tbody>")
    ret = out.rfind(chr(10) + "  return (", 0, tbody_at)
    if ret == -1:
        raise CannotRead("no `return (` before the table to put the hook above")
    out = out[:ret + 1] + hook + out[ret + 1:]
    if "useRowPicker" not in out.split("\n")[0:60][0] and \
            'from "../hooks/useRowPicker"' not in out:
        lines = out.split("\n")
        last = max(i for i, l in enumerate(lines) if l.startswith("import "))
        lines.insert(last + 1,
                     'import { useRowPicker } from "../hooks/useRowPicker";')
        out = "\n".join(lines)

    return out, noun


def main() -> int:
    write = "--write" in sys.argv
    done, skipped = [], []
    for path in sorted(PAGES.glob("*.tsx")):
        src = path.read_text(encoding="utf-8")
        if "<table" not in src:
            continue
        if re.search(r"(Detail|Dashboard|Day)\.tsx$", path.name):
            continue
        try:
            out, noun = do(path)
        except CannotRead as why:
            if "already has ticks" not in str(why):
                skipped.append(f"{path.name}: {why}")
            continue
        done.append(f"{path.name} ({noun})")
        if write:
            path.write_text(out, encoding="utf-8")

    for line in done:
        print(f"  tick  {line}")
    for line in skipped:
        print(f"  skip  {line}")
    print(f"{len(done)} table(s) given ticks, {len(skipped)} left for a person"
          + ("" if write else "   (nothing written; pass --write)"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
