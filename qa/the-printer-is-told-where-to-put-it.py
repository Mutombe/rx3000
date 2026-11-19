"""What goes down the cable lands where the template says, to a tenth of a mm.

WHAT WENT WRONG. A photograph from the counter, 19 November 2026, of a claim
printed onto the bought pad: every value in the wrong box, and the report
"our values are badly postions, we are way way off".

Two causes, and this guard is about the second.

  THE GEOMETRY WAS WRONG. `claim_form.FORM` had been measured off a scan of a
  FILLED form of unknown scale, so it reproduced the previous system's errors
  as well as its own. It is now measured off a rectified photograph of a BLANK
  pad at ten pixels to the millimetre. That is `a-claim-form-lands-on-the-paper`
  and the overlay check beside it.

  THE GRID COULD NOT EXPRESS IT. The pad's drug table has a row pitch of
  6.21mm. A line at 6 lpi is 4.233mm, and 6.21 is not a multiple of it. The
  renderer rounded every position to the nearest line and character, so the
  five drug rows landed -1.57, +0.68, -1.29, +0.96 and -1.01mm from their
  boxes - wandering in and out of the ruling, with the sign changing every
  row, so NO calibration offset could straighten them. An offset shifts; it
  does not re-pitch.

WHAT IT CHECKS. The byte stream is replayed - `ESC J` feeds, `ESC $` head
positions, text, carriage returns - and where each value actually lands is
compared with where `claim_form.FORM` says it goes. This is the only check in
the suite that reads what the printer will read instead of what the renderer
meant.

AND THAT IT IS LEGIBLE, which was the other half of the same report: "AND MAKE
SURE OUR TEXT IS CLEAR AND PERFECT, NO MATTERED GIBERISH". Draft quality on a
nine-pin at 10 cpi is a dotted outline, and the carbonless copy underneath is
worse. Letter quality and one-direction printing are asserted here because
they are a line of the preamble that is easy to drop and impossible to notice
in a diff.
"""
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.services import claim_form_escp as escp                # noqa: E402
from app.services.claim_form import FORM                        # noqa: E402

ESC = 0x1B
STEP = 25.4 / 216.0          # ESC J feeds in 1/216 inch
ACROSS = 25.4 / 60.0         # ESC $ positions in 1/60 inch
CHAR = 25.4 / 10.0

#: How close is close enough. The printer's own steppers are good to about a
#: tenth of a millimetre and the paper itself moves more than that in a damp
#: shop, so anything under a third of a millimetre is the form, not us.
TOLERANCE = 0.35

VALUES = {
    "patient_name": "CHIPO MANYIKA", "postal_address": "14 SAMORA, HARARE",
    "medical_scheme": "CIMAS", "claim_date": "19/11/2026",
    "member_surname": "MANYIKA", "member_initials": "C T",
    "member_number": "7788123", "gross_claimed": "41.25",
    "dependant_suffix": "00", "birth_day": "14", "birth_month": "03",
    "birth_year": "78", "doctor_no": "0290775", "pharmacy_no": "270822",
    "prescription_no": "RX261100042", "pharmacy_name": "CARE XPRESS",
    "doctor_name": "DR A MACHINGURA", "gross_total": "41.25",
    "counsel_name": "CHIPO MANYIKA", "counsel_date": "19/11/2026",
}
LINES = [{"drug": f"MEDICINE NUMBER {n + 1}", "price_code": f"{2160 + n}",
          "quantity": "30", "day": "19", "month": "11", "year": "26",
          "charge": f"{10 + n}.50"} for n in range(5)]
COUNSEL = [f"TAKE {n + 1} TABLET(S) ONCE A DAY AFTER FOOD." for n in range(5)]


def replay(stream: bytes) -> list[tuple[float, float, str]]:
    """Where the printer actually puts each run of characters."""
    out, i, y, x = [], 0, 0.0, 0.0
    while i < len(stream):
        c = stream[i]
        if c == ESC:
            k = stream[i + 1:i + 2]
            if k == b"J":
                y += stream[i + 2] * STEP
                i += 3
            elif k == b"$":
                x = (stream[i + 2] + stream[i + 3] * 256) * ACROSS
                i += 4
            elif k in (b"x", b"U"):
                i += 3
            elif k == b"C":
                i += 4
            else:
                i += 2
            continue
        if c == 0x0D:
            x = 0.0
            i += 1
            continue
        if c in (0x0C, 0x0A):
            i += 1
            continue
        j = i
        while j < len(stream) and stream[j] not in (ESC, 0x0D, 0x0C, 0x0A):
            j += 1
        text = stream[i:j].decode("cp437")
        # The baseline sits below the paper position the printer stopped at.
        out.append((y + escp.CAP_MM, x, text))
        x += len(text) * CHAR
        i = j
    return out


def run() -> list[str]:
    wrong: list[str] = []
    want = escp.placements(VALUES, LINES, COUNSEL)
    stream = escp.render(VALUES, LINES, COUNSEL)
    got = replay(stream)

    # ---- 1. LEGIBLE, which is a preamble that is easy to lose -----------
    head = stream[:40]
    if escp.LETTER_QUALITY not in head:
        wrong.append(
            "the stream does not select letter quality, so every claim "
            "prints as a draft-quality dotted outline and the carbonless "
            "copy under it is worse. Reported from the counter as gibberish.")
    if escp.UNIDIRECTIONAL not in head:
        wrong.append(
            "the stream does not select one-direction printing, so "
            "alternate lines are laid down right to left and a column does "
            "not line up with itself.")

    # ---- 2. EVERY VALUE WHERE THE TEMPLATE PUT IT ------------------------
    if len(got) != len(want):
        wrong.append(f"{len(want)} values went in and {len(got)} came out of "
                     f"the stream, so something is being dropped or split.")
    else:
        for (wy, wx, wt), (gy, gx, gt) in zip(want, got):
            if wt != gt:
                wrong.append(f"{wt!r} reached the printer as {gt!r}")
                continue
            if abs(wy - gy) > TOLERANCE or abs(wx - gx) > TOLERANCE:
                wrong.append(
                    f"{wt!r} should print at {wx:.2f},{wy:.2f}mm and the "
                    f"stream puts it at {gx:.2f},{gy:.2f}mm - out by "
                    f"{abs(wx - gx):.2f} across and {abs(wy - gy):.2f} down. "
                    f"A pre-printed box is about 6mm deep.")

    # ---- 3. THE DRUG ROWS KEEP THEIR OWN PITCH ---------------------------
    rows = sorted({round(y, 2) for y, _, t in got if t.startswith("MEDICINE")})
    if len(rows) != FORM.table.rows:
        wrong.append(f"{len(rows)} drug row(s) printed, not "
                     f"{FORM.table.rows}.")
    else:
        for n in range(1, len(rows)):
            pitch = rows[n] - rows[n - 1]
            if abs(pitch - FORM.table.row_height) > TOLERANCE:
                wrong.append(
                    f"drug rows {n} and {n + 1} print {pitch:.2f}mm apart and "
                    f"the pad's ruling is {FORM.table.row_height:.2f}mm. Rows "
                    f"at the wrong pitch walk out of their boxes down the "
                    f"page, and an offset cannot correct a pitch.")

    # ---- 4. NOTHING PRINTS OVER ANYTHING ELSE ----------------------------
    for said in escp.collisions(want):
        wrong.append(said)

    # ---- 5. THE CALIBRATION STILL MOVES THE WHOLE LOT --------------------
    moved = replay(escp.render(VALUES, LINES, COUNSEL, offset=(2, 1)))
    if len(moved) == len(got):
        dx = [round(b[1] - a[1], 2) for a, b in zip(got, moved)]
        dy = [round(b[0] - a[0], 2) for a, b in zip(got, moved)]
        if max(dx) - min(dx) > TOLERANCE or max(dy) - min(dy) > TOLERANCE:
            wrong.append(
                "two characters right and one line down did not move every "
                "value by the same amount, so the calibration offset bends "
                "the form instead of shifting it.")
        elif abs(dx[0] - 2 * CHAR) > TOLERANCE or abs(dy[0] - 25.4 / 6) > TOLERANCE:
            wrong.append(
                f"an offset of two characters and one line moved things by "
                f"{dx[0]:.2f}mm across and {dy[0]:.2f}mm down, and a "
                f"character is {CHAR:.2f}mm and a line {25.4 / 6:.2f}mm.")
    return wrong


def plant() -> int:
    """The old behaviour: round every position to the 6 lpi grid."""
    src = ROOT / "backend/app/services/claim_form_escp.py"
    was = src.read_text(encoding="utf-8", newline="")
    good = "        ticks = int(round((want - at) / step))"
    if was.count(good) != 1:
        print("PLANT CANNOT BE SET - the line it edits has moved:")
        print("  " + good.strip())
        return 1
    broken = was.replace(good, "        ticks = int(round(round("
                               "want / LINE_MM) * LINE_MM / step - at / step))", 1)
    # THE CHILD GETS THE WHOLE ENVIRONMENT. Handing it only PATH and
    # SYSTEMROOT looked tidy and made Windows resolve %SystemDrive% to
    # nothing, so it created a directory LITERALLY CALLED "%SystemDrive%" in
    # the repository and filled it with cache files - which were then added
    # by `git add -A` and pushed. A plant must leave no trace but the one it
    # plants.
    try:
        src.write_text(broken, encoding="utf-8", newline="")
        # A fresh process that writes no bytecode: a planted module cached by
        # the child outlives the restore and fails the next honest run.
        done = subprocess.run([sys.executable, "-E", "-B", str(__file__)],
                              capture_output=True, text=True, cwd=str(ROOT),
                              env={**os.environ,
                                   "PYTHONDONTWRITEBYTECODE": "1"})
        if "FAIL" not in done.stdout:
            print("PLANT NOT CAUGHT - positions were rounded back onto the "
                  "6 lpi grid and this guard passed:")
            print((done.stdout or done.stderr)[-700:])
            return 1
        print("plant caught:")
        for line in done.stdout.splitlines():
            if line.startswith("  ") and line.strip():
                print(line[:170])
                break
        return 0
    finally:
        src.write_text(was, encoding="utf-8", newline="")


if __name__ == "__main__":
    if "--plant" in sys.argv:
        raise SystemExit(plant())
    complaints = run()
    if complaints:
        print(f"\nFAIL  {len(complaints)} thing(s) wrong with what reaches "
              f"the printer\n")
        for c in complaints:
            print("  " + c)
        print()
        raise SystemExit(1)
    print("ok   every value reaches the printer within a third of a "
          "millimetre of its box, in letter quality, in one direction")
