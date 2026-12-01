# -*- coding: utf-8 -*-
"""Nothing opens a document by handing a blob URL to a new window.

WHY THIS EXISTS

    "the sheet button does nothing when i click it in the [cash office] page"

And it did nothing. The button was:

    const url = URL.createObjectURL(file.body);
    window.open(url, "_blank", "noopener");

A WebView has no tabs, so `window.open` returns null and the press lands on
nothing. The request went out, the server built the PDF, the bytes arrived in
the browser's memory and were thrown away a minute later. NOTHING FAILED, so
there was no error to report and nothing to explain the silence.

This is the same shape as the anchor-click download that `downloads.tsx` was
written to replace, and it recurred for the same reason: the fix was worked out
once, in `components/PaperFile.tsx`, and inlined there. Seven other call sites
went on doing it the browser way:

  the cash office's Sheet button, on the page and in the CashUp panel
  a compliance certificate, in the register and on a document's own page
  the dosage code sheet
  a claim form and a claim copy, on the branch taken when no printer is
    routed for claims - so a till with no claim printer could neither print
    the form nor look at it

THE RULE THIS FILE HOLDS

A document is opened through `openDocument.ts` and nowhere else. That module
asks the shell to save the file and asks the machine to open it; a browser
still gets a tab, claimed inside the press so it is not a pop-up; and a
browser that blocks the tab says so instead of looking like a dead button.

A `window.open` on something that is NOT an object URL is left alone - a real
address in a new tab works everywhere, and that is a different act.

WHAT IS GUARDED

  1. no `window.open` is handed a variable that holds an object URL
  2. `openDocument.ts` still goes through the shell, so the module every
     caller was pointed at does not quietly become the old trick again
  3. the shell's own two steps are both there: saved, THEN opened. Saving
     without opening is a download wearing an Open button's label.

Run: python -E qa/a-document-opens-where-the-app-runs.py [--plant]
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "frontend" / "src"
DOOR = SRC / "openDocument.ts"

#: The one module allowed to turn a blob into something a person can look at.
#: Its own `window.open` is the browser arm of the answer.
THE_DOOR = {"openDocument.ts"}


def sources() -> list[Path]:
    out = []
    for suffix in ("*.ts", "*.tsx"):
        for path in sorted(SRC.rglob(suffix)):
            if "node_modules" in path.parts:
                continue
            out.append(path)
    return out


def no_blob_goes_to_a_new_window() -> list[str]:
    """1. The fault itself, found by following the variable.

    Matching `window.open` alone would catch every honest link to a real
    address, and matching the two lines adjacent would miss the case where
    something sits between them. So the object URLs each file makes are
    collected by name first, and then the window opens are checked against
    that set.
    """
    wrong = []
    for path in sources():
        if path.name in THE_DOOR:
            continue
        src = path.read_text(encoding="utf-8")
        rel = path.relative_to(ROOT).as_posix()

        # Every local name in this file that holds an object URL.
        blobs = {m.group(1) for m in re.finditer(
            r"(?:const|let|var)\s+([\w$]+)\s*=\s*URL\.createObjectURL\b", src)}
        if not blobs:
            continue
        for hit in re.finditer(r"window\.open\(\s*([\w$]+)", src):
            if hit.group(1) in blobs:
                line = src.count("\n", 0, hit.start()) + 1
                wrong.append(
                    f"FAIL {rel}:{line} opens a blob URL in a new window, "
                    f"which returns null in the desktop shell - the press "
                    f"lands and nothing happens, and nothing fails. Use "
                    f"openDocument.ts")
    return wrong


def the_door_asks_the_shell() -> list[str]:
    """2 and 3. The module everything was pointed at still does the work."""
    src = DOOR.read_text(encoding="utf-8")
    wrong = []
    if "canPrintDirect" not in src:
        wrong.append("FAIL openDocument.ts no longer asks whether it is in "
                     "the shell, so every till is back on the browser path")
    cut = src.find("export async function openTheBytes")
    if cut < 0:
        return wrong + ["openTheBytes is gone from openDocument.ts"]
    body = src[cut:]
    shell = body[body.find("if (canPrintDirect())"):]
    shell = shell[:shell.find("\n  const url")] if "\n  const url" in shell \
        else shell
    if "saveToDownloads" not in shell:
        wrong.append("FAIL the shell branch does not save the file, so there "
                     "is nothing on the machine for it to open")
    if "openSaved" not in shell:
        wrong.append("FAIL the shell branch saves the file and never opens "
                     "it, which is a download wearing an Open button's "
                     "label - the fault this module was written for, in a "
                     "quieter form")
    return wrong


CHECKS = [
    ("no blob URL is opened in a new window", no_blob_goes_to_a_new_window),
    ("the one door asks the shell", the_door_asks_the_shell),
]


def report() -> int:
    wrong: list[str] = []
    for said, check in CHECKS:
        found = check()
        print(("  ok   " if not found else "  FAIL ") + said)
        for line in found:
            print("         " + line)
        wrong += found
    if wrong:
        print(f"\n{len(wrong)} problem(s)")
        return 1
    print("\nEvery document opens where the app is running.")
    return 0


def plant() -> int:
    """Put the cash office's dead Sheet button back, in a fresh subprocess."""
    where = SRC / "pages" / "Shifts.tsx"
    src = where.read_text(encoding="utf-8")
    broken = src.replace(
        """  function sheet(shiftId: number) {
    return openDocument(`/api/shifts/${shiftId}/cashup.pdf`, "that sheet",
                        `cash-up-shift-${shiftId}.pdf`);
  }""",
        """  async function sheet(shiftId: number) {
    const file = await api.blob(`/api/shifts/${shiftId}/cashup.pdf`);
    const url = URL.createObjectURL(file.body);
    window.open(url, "_blank", "noopener");
  }""")
    if broken == src:
        print("could not plant: Shifts.sheet is not written as expected")
        return 1
    where.write_text(broken, encoding="utf-8")
    try:
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        done = subprocess.run([sys.executable, "-E", str(Path(__file__))],
                              capture_output=True, text=True, env=env)
        said = done.stdout + done.stderr
        print(said)
        if "opens a blob URL in a new window" in said:
            print("PLANT CAUGHT")
            return 0
        print("PLANT MISSED - a button that does nothing in the shell passed")
        return 1
    finally:
        where.write_text(src, encoding="utf-8")


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
