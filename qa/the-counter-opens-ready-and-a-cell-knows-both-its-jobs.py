"""Three rules a dispenser asked for, each of which costs a keystroke a script.

    "1. in the dispensary console table in the Quantity field column, a single
    click should means editiing the quantity, a double click should mean
    wanting to overide stock... these are exceptions for that field becuase it
    has 2 functionalities in it

    2. why cant linked images be previewed in their modals in the desktop app
    the same way they can be previewed perfectly in the web application ?

    4. wehn the user clicks the dispensary tab in the side bar to go into the
    dispensary console, what they are expecting is that the systme will focus
    in the patient field automatically whout them touching the mouse, this
    saves them time. unless the fields are filled with draft
    its the same thing in the till, the focus goes into the product search
    field"

WHAT IS GUARDED

ONE CLICK IS THE QUANTITY, TWO IS THE SHELF. The quantity cell is the only one
on the row with two jobs. Both gestures must stop propagating, or they reach
`rx-item-head` underneath and open the row instead - which is the same class
of fault that ate every space in the directions field for the life of the
product. See `qa/a-row-does-not-eat-a-keystroke-meant-for-a-field.py`.

A BLOB IMAGE CAN BE DRAWN IN THE DESKTOP APP. `PaperFile` fetches a linked
file through the authenticated API and renders `URL.createObjectURL(...)` in an
`<img>`. The desktop app's CSP listed `blob:` under `media-src` and not under
`img-src`, so sound and video played and every prescription image was blocked -
in the desktop app only, because the web build has no CSP at all. That is
exactly the asymmetry that was reported, and it is one word.

THE CARET IS WHERE THE WORK STARTS. The dispensary opens with it in the
patient box and the till with it in the scan box, each unless there is already
a draft to come back to. Both must retry across frames: focusing a box the
browser has not laid out yet does nothing AND REPORTS NOTHING, so a single
`requestAnimationFrame` is a rule that works on a fast machine and silently
does not on a slow one - measured in a browser, a cold mount landed the caret
on the fourth frame.

Run: python -E qa/the-counter-opens-ready-and-a-cell-knows-both-its-jobs.py [--plant]
"""
import json
import os
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
DISPENSE = ROOT / "frontend/src/pages/Dispense.tsx"
POS = ROOT / "frontend/src/pages/POS.tsx"
CONF = ROOT / "desktop/src-tauri/tauri.conf.json"

wrong: list[str] = []


def code(path: pathlib.Path) -> str:
    """The file with its comments removed, so no check can pass on prose."""
    text = path.read_text(encoding="utf-8", errors="replace")
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    return "\n".join(re.sub(r"//.*$", "", ln) for ln in text.splitlines())


def the_quantity_cell(body: str) -> str:
    """The `rx-item-qty` opening tag, by matching its own braces and quotes."""
    at = body.find('className={`rx-item-qty')
    if at < 0:
        return ""
    # To the end of the opening tag: the first `>` that is not inside braces.
    depth, i = 0, at
    while i < len(body):
        c = body[i]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
        elif c == ">" and depth == 0:
            return body[at:i]
        i += 1
    return body[at:]


def check():
    # ---- 1. the cell's two jobs ------------------------------------
    body = code(DISPENSE)
    cell = the_quantity_cell(body)
    if not cell:
        wrong.append(
            "the quantity cell could not be found in Dispense.tsx, so none of "
            "the rules below could be checked. If `rx-item-qty` was renamed, "
            "rename it here too rather than leaving a guard that passes "
            "because it is looking in the wrong place.")
    else:
        if "onClick=" not in cell:
            wrong.append(
                "one click on the quantity cell no longer edits the "
                "quantity. That is the gesture the figure typed all day sits "
                "on, and the column carries two jobs on purpose.")
        if "onDoubleClick=" not in cell:
            wrong.append(
                "two clicks on the quantity cell no longer correct the shelf "
                "count. The column has two jobs and this is the second.")
        if "setAdjusting" not in cell:
            wrong.append(
                "the quantity cell's double-click does not open the stock "
                "correction. Whatever it does instead, it is not the job that "
                "was asked for.")
        # BOTH GESTURES, or the row underneath answers instead.
        if cell.count("stopPropagation") < 2:
            wrong.append(
                f"only {cell.count('stopPropagation')} of the quantity "
                f"cell's two gestures stops propagating. `rx-item-head` sits "
                f"underneath with its own `onClick` that opens the row, so "
                f"whichever gesture does not stop will open the row as well "
                f"as doing its own job - and the dispenser sees the line "
                f"spring open every time they correct a number.")

    # ---- 2. a blob image can be drawn on the desktop ---------------
    try:
        conf = json.loads(CONF.read_text(encoding="utf-8"))
        csp = str(conf["app"]["security"]["csp"])
    except Exception as exc:                                   # noqa: BLE001
        csp = ""
        wrong.append(f"the desktop app's CSP could not be read ({exc}).")
    if csp:
        img = re.search(r"img-src([^;]*)", csp)
        if not img:
            wrong.append("the desktop app's CSP has no `img-src` at all.")
        elif "blob:" not in img.group(1):
            wrong.append(
                "the desktop app's CSP does not allow `blob:` images. "
                "`PaperFile` fetches a linked file through the authenticated "
                "API and renders `URL.createObjectURL(...)` in an `<img>`, so "
                "every prescription image is blocked in the desktop app and "
                "shows perfectly on the web, which has no CSP. `media-src` "
                "already allows blob:, so sound and video play and only the "
                "pictures are missing.")

    # ---- 4. the caret is where the work starts ---------------------
    for path, what, box in ((DISPENSE, "the dispensary console",
                             "disp-patient"),
                            (POS, "the till", "scanRef")):
        text = code(path)
        at = text.find("landed.current")
        if at < 0:
            wrong.append(
                f"{what} no longer puts the caret in its first field when it "
                f"opens. That is one mouse-click paid on every script of the "
                f"day.")
            continue
        block = text[at:at + 1400]
        if box not in block:
            wrong.append(
                f"{what}'s focus-on-arrival no longer reaches {box}.")
        if "requestAnimationFrame" not in block:
            wrong.append(
                f"{what} focuses its field without waiting for a frame. "
                f"Focusing a box the browser has not laid out yet does "
                f"nothing and reports nothing.")
        # THE RETRY IS THE RULE, not a nicety: one frame is not enough on a
        # cold mount, measured in a browser.
        if "frame" not in block or "< 12" not in block:
            wrong.append(
                f"{what} tries to focus its field on a single frame. Measured "
                f"in a browser, a cold mount landed the caret on the FOURTH "
                f"frame - so one frame is a rule that works on a fast machine "
                f"and silently does not on a slow one, which is the worst "
                f"kind of rule to have.")
        if "document.body" not in block:
            wrong.append(
                f"{what} takes the caret without checking whether something "
                f"else already has it. A dialog open on arrival, or a "
                f"dispenser who started typing, would have the caret pulled "
                f"out from under them.")


def plant() -> int:
    """Let the double-click reach the row underneath, as a missing stop would."""
    was = DISPENSE.read_text(encoding="utf-8", newline="")
    # THE FILE'S OWN NEWLINE. These sources are CRLF, and an anchor
    # written with a bare line feed matches nothing in them - which makes
    # a plant that cannot be set look exactly like a guard that is fine.
    nl = chr(13) + chr(10) if chr(13) + chr(10) in was else chr(10)
    good = nl.join(("                            onDoubleClick={(e) => {",
                    "                              e.stopPropagation();"))
    if was.count(good) != 1:
        print("PLANT CANNOT BE SET - the block it edits has moved:")
        print("  " + good.strip()[:70])
        return 1
    try:
        DISPENSE.write_text(
            was.replace(good, "                            onDoubleClick={(e) => {"),
            encoding="utf-8", newline="")
        done = subprocess.run(
            [sys.executable, "-E", "-B", str(pathlib.Path(__file__).resolve())],
            cwd=str(ROOT), capture_output=True, text=True,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        if "FAIL" not in (done.stdout or ""):
            print("PLANT NOT CAUGHT - a gesture that also opens the row "
                  "underneath passed this guard:")
            print((done.stdout or done.stderr or "")[-700:])
            return 1
        print("plant caught:")
        for line in (done.stdout or "").splitlines():
            if "stops propagating" in line:
                print("  " + line.strip()[:150])
                break
        return 0
    finally:
        DISPENSE.write_text(was, encoding="utf-8", newline="")


if __name__ == "__main__":
    if "--plant" in sys.argv:
        sys.exit(plant())
    check()
    if wrong:
        print(f"\nFAIL  {len(wrong)} thing(s) a dispenser would have to ask "
              f"for twice\n")
        for w in wrong:
            print("  " + w)
        print()
        sys.exit(1)
    print("ok   the quantity cell knows both its jobs, a linked image draws on "
          "the desktop, and both counters open with the caret in them")
