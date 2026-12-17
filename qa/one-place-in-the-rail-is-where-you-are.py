# -*- coding: utf-8 -*-
"""Exactly one entry in the sidebar claims to be where you are.

WHAT WENT WRONG

Reported: "when I open the branch transfer page the Branches tab also becomes
active, can you correct that please."

`navLink` rendered every entry with `end={l.to === "/"}`. React Router's
NavLink matches on PREFIX unless `end` is set, so only the root was exact and
every other link lit up for anything beneath it. "/branches/transfers" starts
with "/branches", so both lit, and a rail where two sections say "you are
here" is a rail people stop reading.

It was true of five screens, not the one reported:

    /branches   over  /branches/transfers  and  /branches/differences
    /people     over  /people/diary, /people/holidays, /people/leave

WHAT IS CHECKED

  computed, not listed   the set of parent links is derived from NAV itself.
                         A hand-kept flag would have to be remembered by
                         whoever adds the next nested screen, and they are
                         not reading this.
  every parent is exact  for each parent found in NAV, `end` must be true -
                         otherwise it stays lit on its own children.
  the root still matches  `end` on "/" was right and stays.

Run: python qa/one-place-in-the-rail-is-where-you-are.py [--plant]
"""
from __future__ import annotations

import os
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
LAYOUT = ROOT / "frontend" / "src" / "components" / "Layout.tsx"


def faults() -> list[str]:
    out: list[str] = []
    src = LAYOUT.open(encoding="utf-8", newline="").read()

    tos = sorted(set(re.findall(r'\{\s*to:\s*"([^"]+)"', src)))
    parents = sorted({a for a in tos if a != "/"
                      and any(b != a and b.startswith(a.rstrip("/") + "/")
                              for b in tos)})
    if not parents:
        out.append("no nav entry has another nested under it, so this guard "
                   "can no longer tell whether the rule holds - if that is "
                   "right, the rule is free and this should say so")

    end = re.search(r"end=\{([^}]*)\}", src)
    if not end:
        out.append("navLink no longer passes `end`, so every entry matches on "
                   "prefix and a parent stays lit on its children")
        return out
    rule = end.group(1)

    if "hasChildren" not in rule:
        shown = ", ".join(parents[:4]) or "none"
        out.append(
            f"`end` is `{rule.strip()}`, which does not ask whether anything "
            f"is nested under this link. {len(parents)} entr(ies) have "
            f"children ({shown}) and each one stays lit while you are on one "
            f"of them, so two places in the rail claim to be where you are")

    derived = re.search(r"const hasChildren = React\.useMemo\(\(\) => \{(.*?)\}, \[\]\);",
                        src, re.S)
    if not derived:
        out.append("hasChildren is not computed here any more")
    elif "NAV" not in derived.group(1):
        out.append("hasChildren no longer reads NAV, so it is a second list "
                   "of the same fact and the next nested screen will be "
                   "missing from it")

    if '"/"' not in rule:
        out.append("the root is no longer matched exactly, so the Command "
                   "Centre is lit on every screen in the product")
    return out


PLANTS = [
    (LAYOUT,
     '      end={l.to === "/" || hasChildren.has(l.to)}',
     '      end={l.to === "/"}',
     "every link goes back to matching on prefix",
     "claim to be where you are"),
    (LAYOUT,
     "    const all = NAV.flatMap((s) => s.links.map((l) => l.to));",
     '    const all = ["/branches"];',
     "the parent list stops being read from NAV",
     "second list of the same fact"),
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
        print("PASS: one entry in the rail is where you are - a parent is "
              "matched exactly wherever another screen sits beneath it.")
    raise SystemExit(1 if problems else 0)
