# -*- coding: utf-8 -*-
"""The dispensing history, read down rather than filtered one tab at a time.

Two faults, reported from the counter in one message.

  1. "In the dispensing history to the far right, the the options button is
      showing clustured shitty UI, why not just put 2-3 word buttons   also
      while we are in there, the dispensary history buttons should be
      horicontally aligned from top to bottom, nomatter how much few other are
      in their cells"

     The menu drew a sentence as each item's label and a SECOND sentence under
     it - four items, nine lines of grey prose, read through every time to
     find the one word that says which row to press. The labels are two or
     three words now and the sentence is on the hover, which is where a
     standing explanation belongs by the tenth visit.

     And the cell was right-aligned over however many buttons the row happened
     to need: a cash sale has no claim and therefore no paperclip, so the
     printer sat where the paperclip was on the row above and the dots moved
     with it. Three fixed slots, on every row.

  2. "we need color codign in our histoty to show rejected, accepted, etc, and
      we need that look we had when we had filters that showed a refused
      medical claim in its line in the table"

     `claim_status` was on every row of this table already and was drawn
     nowhere. A rejection looked exactly like a payment, and the only way to
     find one was to press the Rejected tab - which takes the rest of the
     morning off the screen. A tab that filters is not a list you can read.

     The word, the badge's colour and the mark down the left of the row, all
     three, so colour never carries the meaning alone.

    python -E qa/a-history-row-says-what-the-funder-did.py
    python -E qa/a-history-row-says-what-the-funder-did.py --plant
"""
import os
import re
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "frontend" / "src" / "pages" / "DispensingHistory.tsx"
MENU = ROOT / "frontend" / "src" / "components" / "RowMenu.tsx"
SHEET = ROOT / "frontend" / "src" / "styles.css"
BACK = ROOT / "backend" / "app" / "routers" / "dispensing_router.py"

findings: list[str] = []


def report(ok: bool, said: str) -> None:
    print(f"  {'ok  ' if ok else 'FAIL'}  {said}")
    if not ok:
        findings.append(said)


def sweep() -> None:
    print("A history row says what the funder did, and its buttons line up")
    page = PAGE.read_text(encoding="utf-8", errors="replace")
    menu = MENU.read_text(encoding="utf-8", errors="replace")
    sheet = SHEET.read_text(encoding="utf-8", errors="replace")
    back = BACK.read_text(encoding="utf-8", errors="replace")

    # ---- 1. two or three words, and the prose behind the hover ---------
    # THE LABELS THEMSELVES, counted. A label is what is read at a glance,
    # and four words is already a sentence in a column this narrow.
    labels = re.findall(r"^\s*label: \"([^\"]+)\",$", page, re.M)
    labels = [l for l in labels if "Quotation" not in l]
    long_ones = [l for l in labels if len(l.split()) > 3]
    report(not long_ones,
           "every menu item is two or three words"
           + (f" - {long_ones}" if long_ones else ""))
    report(len(labels) >= 4,
           f"and all four items are still offered ({len(labels)} found)")
    # THE HINT IS NOT DRAWN UNDER THE LABEL any more. Only the reason an item
    # is greyed is, and that one is not furniture: without it the item has
    # gone dim for no stated reason.
    report("{a.unavailable && (" in menu
           and "{(a.unavailable || a.hint) && (" not in menu,
           "the standing explanation is off the face of the menu")
    report("title={a.unavailable || a.hint || undefined}" in menu,
           "and is on the hover, so the first visit still has it")

    # ---- 2. three slots, whatever the row holds ------------------------
    report('<td className="actions dh-actions">' in page,
           "the action cell is the one the stylesheet gives fixed slots")
    report('<span className="icon-btn is-gap" aria-hidden="true" />' in page,
           "a row with no claim behind it keeps the empty slot, so the two "
           "controls beside it do not move")
    report(re.search(r"td\.actions\.dh-actions \{[^}]*display: grid", sheet)
           is not None,
           "and the cell is a grid, which is the only thing that gives a "
           "column its width with nothing in it")
    # `visibility`, not `display: none`: a grid track with nothing in it has
    # to still be there for the other two to line up.
    report(re.search(r"\.icon-btn\.is-gap \{ visibility: hidden; \}", sheet)
           is not None,
           "the empty slot is invisible rather than absent")

    # ---- 3. what the funder did, said three ways -----------------------
    said = re.search(r"function verdict\(.*?\n\}\n", page, re.S)
    if not said:
        report(False, "the verdict a row shows has gone")
        return
    said = said.group(0)
    for status, word in (("rejected", "Rejected"), ("reversed", "Reversed"),
                         ("submitted", "With the funder")):
        report(f'"{word}"' in said and status in said,
               f"a {status} claim says so on its row")
    # APPROVED WITH A LEVY IS A SHORTFALL, which is the reading the Shortfalls
    # tab takes. Written any other way the row and the tab disagree about the
    # same claim, which is the hand-checking this screen exists to end.
    report(re.search(r"liable > 0\.005[\s\S]{0,120}?Shortfall", said)
           is not None,
           "and a claim the funder approved with a levy on it is a shortfall, "
           "the same reading the Shortfalls tab takes")
    # THE ROW'S OWN KEY, not the bare word. `Claim.patient_liable` is read
    # elsewhere in this file - `view_condition` counts the Shortfalls tab on
    # it - so a check for the name alone passed with the row payload deleted.
    report('"patient_liable": round(claim.patient_liable' in back
           and "patient_liable: number;" in page,
           "the patient's share reaches the row, so that reading is possible "
           "at all")
    report('className={`dh-row${said?.row ? ` ${said.row}` : ""}`}' in page,
           "the row carries the mark")
    report('className={`badge ${said.badge} dh-verdict`}' in page,
           "and the word, so the colour is never alone")
    for mark in ("is-rejected", "is-shortfall", "is-accepted", "is-reversed"):
        report(f".dh-row.{mark}" in sheet, f"{mark} is drawn")
    # The same two-pixel inset the capture screen marks a refused line with:
    # two screens, one red, one thing learnt.
    report(re.search(r"\.dh-row\.is-rejected[^{]*\{\s*box-shadow: inset 2px",
                     sheet) is not None,
           "with the same inset the capture table already uses for a refusal")


PLANTS = [
    (PAGE,
     """                            label: "Alter script",""",
     """                            label: "Correct what is still outstanding",""",
     "a menu item goes back to being a sentence"),
    (MENU,
     """                {a.unavailable && (
                  <span className="rowmenu-hint">{a.unavailable}</span>
                )}""",
     """                {(a.unavailable || a.hint) && (
                  <span className="rowmenu-hint">{a.unavailable || a.hint}</span>
                )}""",
     "the prose comes back under every label"),
    (PAGE,
     """                        <span className="icon-btn is-gap" aria-hidden="true" />""",
     """                        <span />""",
     "the empty slot stops being a slot, so the buttons move again"),
    (PAGE,
     """  if (liable > 0.005) {
    return { word: "Shortfall", badge: "warn", row: "is-shortfall" };
  }""",
     """  if (false) {
    return { word: "Shortfall", badge: "warn", row: "is-shortfall" };
  }""",
     "an approved claim with a levy stops reading as a shortfall"),
    (PAGE,
     """                        <span className={`badge ${said.badge} dh-verdict`}""",
     """                        <span className={`dh-verdict`}""",
     "the verdict loses its colour"),
    (BACK,
     """            "patient_liable": round(claim.patient_liable or 0.0, 2)
                              if claim else 0.0,""",
     "",
     "the patient's share stops reaching the row"),
]


def plant() -> int:
    bad = 0
    for path, anchor, broken, says in PLANTS:
        original = path.read_bytes()
        text = original.decode("utf-8").replace("\r\n", "\n")
        if text.count(anchor) != 1:
            print(f"  PLANT   {says}: source moved ({text.count(anchor)})")
            bad += 1
            continue
        path.write_text(text.replace(anchor, broken, 1), encoding="utf-8")
        try:
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            done = subprocess.run(
                [sys.executable, "-E", str(Path(__file__).resolve())],
                capture_output=True, text=True, env=env, cwd=str(ROOT))
            caught = done.returncode != 0
        finally:
            path.write_bytes(original)
        print(f"  {'bites ' if caught else 'MISSED'}  {says}")
        if not caught:
            bad += 1
    return bad


if __name__ == "__main__":
    if "--plant" in sys.argv:
        print("Planting each fault and checking the guard bites")
        raise SystemExit(1 if plant() else 0)
    sweep()
    if findings:
        print(f"\n{len(findings)} finding(s)")
        raise SystemExit(1)
    print("\nclean")
