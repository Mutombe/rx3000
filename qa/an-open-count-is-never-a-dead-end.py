# -*- coding: utf-8 -*-
"""A count you can still work on always offers somewhere to work on it.

WHAT WENT WRONG

Reported from the counter: "when I click an open stock take I get taken to
its detail page, but then how do I actually start counting?"

Nothing was broken. The counting screen exists, works, and has the shelf
search, the pack and loose boxes and the barcode field on it. The fault was
that two screens disagreed about what an open count is.

  /stock-take        is where counting happens, for the one count this
                     branch has open.
  /stock-takes/:id   is the record kept for months afterwards. Its own
                     header says so - "the record a pharmacy is most likely
                     to be asked to produce long after the count" - and it
                     is read-only, which is right for a closed one.

The list at the bottom of /stock-take asks for counts with NO status filter,
so every open count is listed there too, under a heading that said "Counts
already done" and an empty state that said "No counts have been closed yet".
Clicking one landed somebody on the read-only record of a count they were
standing in the middle of, with a back button and nothing to press.

Seven counts were open at one pharmacy when this was found.

WHAT IS CHECKED

  the list sends you to work   an open count links to /stock-take, not to
                               the archive page.
  the record offers a way in   /stock-takes/:id, for a count that is open,
                               carries an action to go and count it.
  and says so in words         not only on a button, because a page that is
                               read-only for a reason should give the reason.
  the heading is honest        the panel does not claim to hold finished
                               work while listing open counts.

Run: python qa/an-open-count-is-never-a-dead-end.py [--plant]
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
LIST = ROOT / "frontend" / "src" / "pages" / "StockTake.tsx"
RECORD = ROOT / "frontend" / "src" / "pages" / "StockTakeDetail.tsx"


def faults() -> list[str]:
    out: list[str] = []
    lst = LIST.open(encoding="utf-8", newline="").read()
    rec = RECORD.open(encoding="utf-8", newline="").read()

    # ---- the list sends an open count to the work ----------------------
    if 't.status === "open" ? (' not in lst or \
            '<EntityLink to="/stock-take">{t.reference}</EntityLink>' not in lst:
        out.append(
            "the count list sends every reference to /stock-takes/:id. That "
            "page is the record kept for months afterwards and is read-only, "
            "so an open count lands somebody on figures about work they are "
            "in the middle of with nothing to press")

    # ---- the heading does not claim finished work ----------------------
    if "Counts already done" in lst:
        out.append(
            'the panel is headed "Counts already done" and the request '
            'behind it carries no status filter, so it lists open counts '
            'under a claim that they are finished')

    # ---- the record offers a way into the work -------------------------
    if 'row?.status === "open" ? (' not in rec:
        out.append(
            "the count record treats an open count exactly like a closed "
            "one, so whoever arrives on it has no way to reach the screen "
            "that does the counting")
    elif "Count on this" not in rec:
        out.append("the record has no action naming what to do next")
    if 'to="/stock-take"' not in rec:
        out.append("the record does not link to the counting screen at all")

    # ---- and it says it, not only shows a button -----------------------
    if "Counting is done on the" not in rec:
        out.append(
            "the record does not say in words that it is read-only because "
            "the count is still open, so a reader is left to work out "
            "whether the screen is broken")
    return out


PLANTS = [
    (LIST,
     '''                      {t.status === "open" ? (
                        <EntityLink to="/stock-take">{t.reference}</EntityLink>
                      ) : (
                        <EntityLink to={`/stock-takes/${t.id}`}>{t.reference}</EntityLink>
                      )}''',
     '''                      <EntityLink to={`/stock-takes/${t.id}`}>{t.reference}</EntityLink>''',
     "an open count goes back to the read-only record",
     "nothing to press"),
    (RECORD,
     '''        row?.status === "open" ? (
          <Link to="/stock-take" className="btn primary">
            <ClipboardText size={13} weight="bold" /> Count on this
          </Link>
        ) : (''',
     '''        false ? (
          <Link to="/stock-take" className="btn primary">
            <ClipboardText size={13} weight="bold" /> Count on this
          </Link>
        ) : (''',
     "the record stops offering a way into the work",
     "no way to reach the screen"),
]


def plant() -> int:
    bad = 0
    for path, find, hurt_with, label, must_say in PLANTS:
        original = path.open(encoding="utf-8", newline="").read()
        needle, hurt = find, hurt_with
        if needle not in original and "\r\n" in original:
            needle = needle.replace("\n", "\r\n")
            hurt = hurt.replace("\n", "\r\n")
        if needle not in original:
            print(f"  CANNOT PLANT {label}: the source has moved on")
            bad += 1
            continue
        try:
            path.open("w", encoding="utf-8", newline="").write(
                original.replace(needle, hurt, 1))
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            done = subprocess.run([sys.executable, "-E", str(pathlib.Path(__file__))],
                                  capture_output=True, text=True, env=env)
            said = done.stdout + done.stderr
            if done.returncode == 0:
                print(f"  MISSED  {label}")
                bad += 1
            elif must_say not in said:
                print(f"  CAUGHT BUT SAID THE WRONG THING  {label}")
                print("    " + said.strip().replace("\n", "\n    ")[:500])
                bad += 1
            else:
                print(f"  seen    {label}")
        finally:
            path.open("w", encoding="utf-8", newline="").write(original)
    return bad


if __name__ == "__main__":
    if "--plant" in sys.argv:
        print("planting the mistakes this guard exists to catch:")
        missed = plant()
        print(f"\n{len(PLANTS) - missed}/{len(PLANTS)} plants seen")
        raise SystemExit(1 if missed else 0)
    problems = faults()
    for p in problems:
        print(f"FAIL: {p}")
    if not problems:
        print("PASS: an open count sends you to the screen that counts it, "
              "from the list and from its own record.")
    raise SystemExit(1 if problems else 0)
