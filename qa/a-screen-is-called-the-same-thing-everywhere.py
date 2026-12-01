"""A screen's name is Title Case, and it is the same words everywhere.

WHY THIS GUARD EXISTS

Asked for directly: *"the titles in the side bar should be consistent as title
cases [Drug codes -> Drug Codes], we should be consistent across all those
titles"*. Of 77 sidebar labels, 8 were Title Case and 69 were sentence case,
sitting next to each other in the same list - "Cash Office" above "Price
rules", "Control Panel" above "Debtor accounts". Nothing decided which; they
were written months apart.

AND THE HALF-FIX THAT WAS WORSE THAN THE PROBLEM

Casing the sidebar alone moved the inconsistency rather than removing it. A
breadcrumb reading "Dispensing history" under a sidebar entry reading
"Dispensing History", with the page heading disagreeing with both, is the same
fault one step further in - and harder to see, because the two words are never
on screen together. So 32 breadcrumbs and page headings naming a sidebar
destination were brought into line too, and this guard holds all of them.

WHAT IS CHECKED

1. Every sidebar label is Title Case, with small words down in the middle.
2. Every section heading in the sidebar likewise.
3. Nowhere else in the front end spells a sidebar name differently. This is
   the one that catches the half-fix: it compares case-insensitively, so a
   breadcrumb saying "will call" is caught while a real sentence is not
   considered at all.

WHAT IS DELIBERATELY NOT CHECKED

Most of this product's headings are SENTENCES and must stay that way: "Correct
what the shelf says", "Done - I have sent it", "Every branch, measured", "Count
this drawer now". Title-casing those would read as shouting and would be
wrong. So the only strings this guard has an opinion about are the ones the
sidebar already uses as a screen's name. A heading that is a sentence is
invisible to it, which is the point.

The command palette is also left alone: its entries are instructions - "Link a
prescription to a claim", "Dispense a script" - not names.

    python qa/a-screen-is-called-the-same-thing-everywhere.py [--plant]
"""
from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "frontend" / "src"
LAYOUT = SRC / "components" / "Layout.tsx"

PLANT = "--plant" in sys.argv

#: Kept lowercase inside a title, capitalised at either end.
SMALL = {"a", "an", "and", "as", "at", "but", "by", "for", "from", "in",
         "into", "nor", "of", "on", "or", "over", "per", "the", "to", "via",
         "vs", "with", "within"}

passed = failed = 0


def check(said, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
        print(f"  ok   {said}")
    else:
        failed += 1
        print(f"  X    {said}")
        if detail:
            print(f"       {detail}")


def is_titled(s: str) -> bool:
    """Does this read as a title?"""
    words = [w for w in re.split(r"\s+", s.strip()) if w]
    for i, w in enumerate(words):
        if w in ("&", "-"):
            continue
        first = w.split("-")[0]
        if not first[:1].isalpha():
            continue
        low = w.lower()
        # A small word in the middle may be down; anywhere else it must be up.
        if low in SMALL and 0 < i < len(words) - 1:
            continue
        # An initialism or somebody's own spelling - RX-Assistant, RX5000 -
        # already carries capitals and is left to it.
        if w[1:] != w[1:].lower():
            continue
        if not first[0].isupper():
            return False
    return True


layout = LAYOUT.read_text(encoding="utf-8")
labels = re.findall(r'\blabel: "([^"]+)"', layout)
sections = re.findall(r'\bsection: "([^"]+)"', layout)

if PLANT:
    # THE PLANT: one label back to sentence case. It is the whole fault in
    # miniature - a single entry out of 77 reading differently from its
    # neighbours is exactly what was reported, and exactly what is easy to
    # miss by eye.
    labels = ["Dispensing history" if x == "Dispensing History" else x
              for x in labels]

check(f"there is something to check ({len(labels)} labels, "
      f"{len(sections)} sections)", len(labels) > 50 and len(sections) > 5)

bad = [x for x in sorted(set(labels)) if not is_titled(x)]
check("every sidebar label is Title Case", not bad,
      f"{len(bad)}: " + ", ".join(repr(b) for b in bad[:8]))

bad = [x for x in sorted(set(sections)) if not is_titled(x)]
check("every sidebar section heading is Title Case", not bad,
      f"{len(bad)}: " + ", ".join(repr(b) for b in bad[:8]))

# ---- what the PAGE calls itself ----------------------------------------
# The first version of this guard checked `label:` and `section:` and missed
# `page:` entirely - the name a screen uses for itself where that is longer
# than the rail has room for, "Ledger" on the rail and "General ledger" on the
# page. 25 of its 31 entries were still sentence case, so the rail read
# "Stock Take" while the heading under it read "Stock take" and the command
# palette, which shows `page || label`, read the same. A guard that checks the
# rail alone passes on exactly the fault that was reported.
pages = re.findall(r'\bpage: "([^"]+)"', layout)
check(f"there are page names to check ({len(pages)})", len(pages) > 20)
bad = [x for x in sorted(set(pages)) if not is_titled(x)]
check("what a page calls itself is Title Case too", not bad,
      f"{len(bad)}: " + ", ".join(repr(b) for b in bad[:8]))

# The command palette's own entries. Most are INSTRUCTIONS - "Link a
# prescription to a claim" - and must stay sentences, so only the ones that
# are a sidebar name are checked.
canon_layout = {x.lower(): x for x in labels}
wrong_here = [f"{v!r} should be {canon_layout[v.lower()]!r}"
              for v in re.findall(r'\btitle: "([^"]+)"', layout)
              if canon_layout.get(v.lower(), v) != v]
check("the command palette spells a screen's name the sidebar's way",
      not wrong_here, "; ".join(wrong_here[:5]))

# ---- the half-fix check ------------------------------------------------
canon = {x.lower(): x for x in labels}
PAT = re.compile(r'\b(?:title|label)\s*[:=]\s*"([^"]+)"')
wrong = []
for f in sorted(SRC.rglob("*.tsx")) + sorted(SRC.rglob("*.ts")):
    if f.name == "Layout.tsx":
        continue
    for i, line in enumerate(f.read_text(encoding="utf-8").split("\n"), 1):
        for val in PAT.findall(line):
            right = canon.get(val.lower())
            if right and right != val:
                wrong.append(f"{f.relative_to(SRC).as_posix()}:{i} "
                             f"{val!r} should be {right!r}")
check("no breadcrumb or heading spells a sidebar name differently",
      not wrong, f"{len(wrong)}: " + "; ".join(wrong[:5]))

print(f"\n  {passed} passed, {failed} failed\n")
if PLANT:
    print("  (--plant: one label put back to sentence case)")
sys.exit(1 if failed else 0)
