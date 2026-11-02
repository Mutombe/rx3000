"""Every list in the product should be built the same way, and most are not.

THE COMPLAINT THIS EXISTS TO ANSWER, in the words it was made in: the data
tables are not symmetrical, organised or condensed; a row carries data about
two or three things where it should carry one fact and its metadata; that
metadata is clipped under the end of the cell; the skeleton that stands in
while a list loads is a ghost that does not match the shape of what arrives;
and nothing is consistent from one screen to the next.

All of that is true, and it was never one table being wrong. There are over
two hundred and fifty `<table>` elements in this front end and ten list
surfaces go through the governed component. The rest were each written by
hand, on the day that screen was needed, by somebody deciding its column
widths afresh.

So this does not judge beauty. It counts the things that make a table either
part of a system or a one-off, so that "nothing is consistent" becomes a
number that goes down:

  1. GOVERNED. Is it `<DataTable>`, which brings the column model, the paging,
     the export, the empty state and the shaped skeleton with it — or is it a
     hand-rolled `<table>`?

  2. PROPORTIONED. Does anything declare how wide its columns are? A table
     that declares nothing lets the browser divide the space by the content it
     happens to have been given, so the same screen is laid out differently
     for two pharmacies, and a long supplier name squeezes the quantity column
     to three characters. This is the direct cause of the clipping.

  3. PAGED. Can the reader reach the end of the list? A table with no pager
     shows what the endpoint felt like returning and says nothing about the
     rest, which is how the till's history claimed 50 sales out of 4,292.

  4. STACKED. How many of its cells put three or more facts on top of each
     other? Two is often right — an invoice number over a date. Three is a
     paragraph in a column, and a table where many cells do it has no shape.

  5. GHOSTED AT THE RIGHT WIDTH. Where a screen holds exactly one table and
     one skeleton, the skeleton is standing in front of that table, and it
     must have as many columns. Ten screens did not: nine of them because the
     row of ticks down the left-hand side is a column whether or not it has a
     heading, and nothing was counting it — so every heading in the ghost sat
     one column to the left of the data coming to meet it, and the whole table
     stepped sideways as it landed. The tenth claimed nine columns in front of
     ten and had simply been missed when a column was added.

     Only that unambiguous case. A screen with four tables and four skeletons
     gives no way of telling which stands in front of which, and a header row
     built by mapping over a list of names cannot be counted from the source
     at all. Those are measured in a browser, against the rendered page, by
     qa/a-cell-is-not-cut-off.mjs and the skeleton guard beside it. A static
     check that guessed would report faults that are not there, which is worse
     than not checking.

A RATCHET, NOT A PASS MARK. Fixing 250 tables is months of work and the only
way through it is a number that may not go up. The counts below are what the
tree held when this was written; the guard fails if the hand-written total
rises or the governed total falls. Converting a screen means editing the
numbers down in the same commit, which is the moment somebody reads what the
conversion actually achieved.

Run by exit code. Nought is a pass. `--list` prints the worklist, worst first.
"""
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

SRC = Path(__file__).resolve().parent.parent / "frontend" / "src"

#: The governed component and the skeleton own tables that are not list
#: surfaces: they are the machinery every other list is meant to borrow.
INFRASTRUCTURE = {"components/DataTable.tsx", "components/Skeleton.tsx"}

#: What the tree held when this guard was written, and the direction of travel.
#: Lower these as screens are converted. Raising one needs a reason in the
#: commit message, because it means a new hand-rolled table was added to a
#: product that already has too many.
HANDWRITTEN_CEILING = 254
UNPROPORTIONED_CEILING = 203
UNPAGED_CEILING = 198
CROWDED_CEILING = 21
GOVERNED_FLOOR = 21

#: A cell holding this many stacked facts is a paragraph, not a column.
STACKED_IS_CROWDED = 3

#: Screens whose one skeleton stands in front of something other than their
#: one table, with the reason. ClaimQueries waits as a card per scheme —
#: "Scheme, Scripts, Outstanding" — and the table the file also contains is
#: the detail inside a card the reader has opened, which is not what is being
#: waited for. Counting those against each other reports a fault that is not
#: there.
GHOST_STANDS_ELSEWHERE = {
    "pages/ClaimQueries.tsx": "the ghost is the card list, not the open card's table",
}


def tsx_files() -> list[Path]:
    return sorted(
        p for p in SRC.rglob("*.tsx")
        if "__" not in p.name and not p.name.endswith(".test.tsx")
    )


def spans(text: str, open_tag: str, close_tag: str):
    """Every (start, end) of a tag pair, nesting ignored, outermost first."""
    out = []
    at = 0
    while True:
        start = text.find(open_tag, at)
        if start < 0:
            return out
        end = text.find(close_tag, start)
        if end < 0:
            return out
        out.append((start, end + len(close_tag)))
        at = end + len(close_tag)


def cells(body: str) -> list[str]:
    """The text of each `<td>` in a chunk of JSX."""
    return [body[start:end] for start, end in spans(body, "<td", "</td>")]


def stacked(cell: str) -> int:
    """How many facts this cell stacks on top of each other.

    A `<div>` inside a cell is a line of its own, and so is a `<br>`. The
    `muted small` pair is this product's way of writing a second line under a
    value, so more than one of those in a cell counts as lines too.
    """
    inner = cell[cell.find(">") + 1:]
    lines = len(re.findall(r"<div\b", inner)) + len(re.findall(r"<br\s*/?>", inner))
    unders = len(re.findall(r'className="[^"]*\b(?:muted|small|sub)\b', inner))
    return max(lines, unders if unders > 1 else 0, 1)


def width_bearing_classes() -> tuple[set[str], set[str]]:
    """The class names the stylesheet gives a width to.

    Widths in this product are not written on the element. They are written in
    styles.css against a class the header cell carries — `.sup-col-who { width:
    23% }` — or against the table itself with `nth-child`. Both count, and a
    check that only looked for `style={{ width }}` in the JSX found almost
    nothing and called well-proportioned tables unshaped.
    """
    css = (SRC / "styles.css").read_text(encoding="utf-8", errors="replace")
    on_a_cell: set[str] = set()
    on_a_table: set[str] = set()
    for rule in re.finditer(r"([^{}]+)\{([^{}]*)\}", css):
        selector, body = rule.group(1), rule.group(2)
        if not re.search(r"(^|[;\s])(width|min-width|max-width)\s*:", body):
            continue
        classes = re.findall(r"\.([A-Za-z0-9_-]+)", selector)
        if not classes:
            continue
        if "nth-child" in selector or "nth-of-type" in selector:
            # `.dt-drivers td:nth-child(2) { width: … }` sizes the table from
            # the outside, so the table's own class is what carries it.
            on_a_table.add(classes[0])
        else:
            on_a_cell.update(classes)
    return on_a_cell, on_a_table


CELL_WIDTH_CLASSES, TABLE_WIDTH_CLASSES = width_bearing_classes()


def header_row(table: str) -> str:
    """The header row's text, with the body left out."""
    thead = re.search(r"<thead\b", table)
    head = table[thead.start():] if thead else table
    tbody = re.search(r"<tbody\b", head)
    return head[:tbody.start()] if tbody else head


def header_cells(table: str) -> list[str]:
    """Each header cell's opening tag, `<th>` and this product's `<Th>` alike."""
    return re.findall(r"<[Tt]h\b[^>]*>", header_row(table))


def columns_in_the_header(table: str) -> int | None:
    """How many columns the header declares, counting the one with no heading.

    A row of ticks comes in as `{pick.head}` or `<SelectAll>`, which renders a
    `<th>` of its own from inside another component. It is a column. Nine
    screens drew their placeholder a column short because it reads as markup
    that is not there.
    """
    head = header_row(table)
    if ".map(" in head:
        return None
    n = len(header_cells(table))
    n += len(re.findall(r"\{pick\.head\}|<SelectAll\b", head))
    return n or None


def sized(tag: str) -> bool:
    """Whether this one header cell has been given a width.

    Three ways, all of them real: `<Th w="22ch">`, which is the shortest and
    says it beside the heading it belongs to; a width written into the style;
    or a class the stylesheet gives a width to.
    """
    if re.search(r"\bw=[\"{]", tag):
        return True
    if re.search(r"style=\{\{[^}]*(?:min-|max-)?width", tag):
        return True
    for names in re.findall(r"className=[\"{]([^\"}]*)", tag):
        if any(n in CELL_WIDTH_CLASSES for n in re.findall(r"[A-Za-z0-9_-]+", names)):
            return True
    return False


def declares_widths(table: str) -> bool:
    """Whether anything says how wide this table's columns should be.

    Every table in the product is `table-layout: fixed`, which divides the
    width EQUALLY between the columns when nothing says otherwise. Equal is
    not symmetrical: it gives a three-character quantity the same room as a
    medicine's full name, and the name is what gets cut. So the question is
    not whether the table looks tidy but whether anybody decided the
    proportions, and half the columns is the bar — one sized column among
    seven is still six columns sharing what is left.
    """
    # `<Proportions widths={…} />` is this product's colgroup: it shares one
    # list of per-column content widths out as percentages, so the table and
    # the skeleton standing in front of it are the same shape.
    if re.search(r"<colgroup\b|<col\b|<Proportions\b", table):
        return True
    opening = table[:table.find(">") + 1]
    for names in re.findall(r"className=[\"{]([^\"}]*)", opening):
        if any(n in TABLE_WIDTH_CLASSES for n in re.findall(r"[A-Za-z0-9_-]+", names)):
            return True
    heads = header_cells(table)
    if not heads:
        return False
    return sum(1 for h in heads if sized(h)) * 2 >= len(heads)


def ragged_ghost_rows(table: str):
    """A ghost `<tbody>` with a different number of cells than its own table.

    `GhostRows` renders its rows INSIDE the real table, so there is no guessing
    which table it stands in front of and no excuse for the count being wrong:
    too few and the ghost row stops short of the last column, too many and the
    table is wider while it loads than it is afterwards. Six were wrong, five
    of them because the row of ticks is a column, and the sixth left over from
    a column that had been taken out.
    """
    wanted = columns_in_the_header(table)
    if wanted is None:
        return []
    out = []
    for match in re.finditer(r"<GhostRows[^/>]*?\bcols=\{([^}]+)\}", table, re.S):
        raw = match.group(1).strip()
        if raw.isdigit() and int(raw) != wanted:
            out.append((wanted, int(raw)))
    return out


def a_ghost_short_of_its_table(rel: str, text: str, tables: list[str]):
    """The one case where source alone proves the placeholder is the wrong size.

    One table and one skeleton on a screen means the skeleton stands in front
    of that table. More of either, a header built in a loop, or a column count
    that is not a plain number, and this says nothing.
    """
    if rel in GHOST_STANDS_ELSEWHERE or len(tables) != 1:
        return None
    asked = re.findall(r"TableSkeleton[^/]*?\bcols=\{([^}]+)\}", text, re.S)
    if len(asked) != 1 or not asked[0].strip().isdigit():
        return None
    wanted = columns_in_the_header(tables[0])
    drawn = int(asked[0].strip())
    return None if wanted is None or wanted == drawn else (wanted, drawn)


def survey():
    """Every list surface in the front end: the governed ones and the rest."""
    governed = []
    handwritten = []
    short_ghosts = []
    for path in tsx_files():
        rel = path.relative_to(SRC).as_posix()
        text = path.read_text(encoding="utf-8", errors="replace")
        for match in re.finditer(r"<DataTable\b", text):
            governed.append({"file": rel,
                             "line": text.count("\n", 0, match.start()) + 1})
        if rel in INFRASTRUCTURE:
            continue
        mismatch = a_ghost_short_of_its_table(
            rel, text, [text[a:b] for a, b in spans(text, "<table", "</table>")])
        if mismatch:
            short_ghosts.append((rel, *mismatch, "table"))
        paged = bool(re.search(r"<Pager\b|<Pagination\b", text))
        for start, end in spans(text, "<table", "</table>"):
            table = text[start:end]
            for wanted, drawn in ragged_ghost_rows(table):
                short_ghosts.append((
                    f"{rel}:{text.count(chr(10), 0, start) + 1}",
                    wanted, drawn, "rows"))
            body = table
            tbody = re.search(r"<tbody\b", table)
            if tbody:
                body = table[tbody.start():]
            handwritten.append({
                "file": rel,
                "line": text.count("\n", 0, start) + 1,
                "columns": columns_in_the_header(table),
                "proportioned": declares_widths(table),
                "paged": paged,
                "crowded": sum(1 for c in cells(body)
                               if stacked(c) >= STACKED_IS_CROWDED),
            })
    return governed, handwritten, short_ghosts


def main(argv: list[str]) -> int:
    governed, handwritten, short_ghosts = survey()
    if not handwritten:
        print("Found no tables in the front end, which cannot be right.")
        return 1

    unproportioned = [t for t in handwritten if not t["proportioned"]]
    unpaged = [t for t in handwritten if not t["paged"]]
    crowded = [t for t in handwritten if t["crowded"]]

    if "--list" in argv:
        def weight(t):
            return ((not t["proportioned"]) * 2 + (not t["paged"]) * 2
                    + min(t["crowded"], 3)
                    + ((t["columns"] or 0) >= 7))
        print("The worklist, worst first. A table with no declared widths, no "
              "pager and crowded cells is a table nobody has shaped.\n")
        for t in sorted(handwritten, key=lambda t: (-weight(t), t["file"], t["line"])):
            flags = []
            if not t["proportioned"]:
                flags.append("no widths")
            if not t["paged"]:
                flags.append("no pager")
            if t["crowded"]:
                flags.append(f"{t['crowded']} crowded cell(s)")
            if not flags:
                continue
            wide = f"{t['columns']} columns" if t["columns"] else "columns in a loop"
            print(f"  {t['file']}:{t['line']}  {wide}  —  {', '.join(flags)}")
        print()

    faults = []
    for where, wanted, drawn, kind in short_ghosts:
        if kind == "rows":
            faults.append(
                f"{where} fills a table of {wanted} column(s) with ghost rows "
                f"{drawn} cell(s) wide, so each row "
                + ("stops short of the last column"
                   if drawn < wanted else "runs past the end of the table and "
                   "widens it while it loads")
                + ". `GhostRows` draws inside the table itself, so the count is "
                  "the table's own. A row of ticks is a column, whether or not "
                  "it has a heading.")
        else:
            faults.append(
                f"{where} draws a placeholder of {drawn} column(s) in front of "
                f"a table of {wanted}, so every heading in it stands "
                f"{'left' if drawn < wanted else 'right'} of the data coming "
                f"to meet it and the table steps sideways as the rows land — "
                f"which is the one thing a placeholder exists to prevent. A "
                f"row of ticks is a column, whether or not it has a heading.")
    if len(handwritten) > HANDWRITTEN_CEILING:
        faults.append(
            f"{len(handwritten)} hand-written tables, and the ceiling is "
            f"{HANDWRITTEN_CEILING}. A new one has been added rather than a "
            f"column model given to `DataTable`, which is how this product "
            f"came to have hundreds of tables that each decide their own "
            f"widths. Use the governed component, or raise the ceiling in this "
            f"file and say in the commit why that screen could not.")
    if len(unproportioned) > UNPROPORTIONED_CEILING:
        faults.append(
            f"{len(unproportioned)} tables declare nothing about how wide "
            f"their columns are, and the ceiling is {UNPROPORTIONED_CEILING}. "
            f"A table that declares nothing is laid out by whatever data it "
            f"was handed, so it is a different shape for every pharmacy and "
            f"clips whichever column lost.")
    if len(unpaged) > UNPAGED_CEILING:
        faults.append(
            f"{len(unpaged)} tables cannot be paged, and the ceiling is "
            f"{UNPAGED_CEILING}. A list with no pager shows what the endpoint "
            f"felt like returning and says nothing about the rest.")
    if len(crowded) > CROWDED_CEILING:
        faults.append(
            f"{len(crowded)} tables have a cell stacking "
            f"{STACKED_IS_CROWDED} facts or more, and the ceiling is "
            f"{CROWDED_CEILING}. Three facts in a cell is a paragraph in a "
            f"column: give the row fewer things to say, or give the table "
            f"another column to say them in.")
    if len(governed) < GOVERNED_FLOOR:
        faults.append(
            f"only {len(governed)} list surfaces go through `DataTable`, and "
            f"the floor is {GOVERNED_FLOOR}. A screen has been taken off the "
            f"governed component, which takes the paging, the export, the "
            f"empty state and the shaped skeleton off it as well.")

    if faults:
        print("\nA table should be built the way the others are:\n")
        for fault in faults:
            print(f"  X  {fault}")
        print(f"\n{len(faults)} fault(s).")
        return 1

    print(f"{len(governed) + len(handwritten)} list surfaces: "
          f"{len(governed)} governed, {len(handwritten)} hand-written — of "
          f"those, {len(unproportioned)} declare no widths, {len(unpaged)} "
          f"cannot be paged, {len(crowded)} crowd a cell. "
          f"Nothing has gone backwards.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
