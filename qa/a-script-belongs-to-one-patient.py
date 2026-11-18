"""A script on the dispensing console can only be dispensed to its own patient.

    python qa/a-script-belongs-to-one-patient.py
    python qa/a-script-belongs-to-one-patient.py --plant

WHAT THIS IS ABOUT

On 18 November 2026 a dispensing at Care Xpress failed with "None of the lines
on screen are on that script any more", on a toast that read "Dispensing
RX261100057 for Tasariroona Makasi". RX261100057 is prescription 30431 and it
belongs to a different patient - ncube mtokozisi, one line, betamethasone
ointment.

The console had taken a new patient and kept the previous patient's script
attached. `choosePatient` - the ordinary way a patient is taken, the exact
match and the near miss both - set the patient, cleared the search, set the
identity number, advanced the lane, and never released `fromRx`. So Finish
re-fetched the OTHER patient's script and dispensed against it.

It was stopped by luck. The two scripts shared no product, so the line filter
selected nothing and raised that message. Had they shared one line - a
paracetamol, the commonest thing in the shop - the supply, the sale and the
claim would all have been raised against ncube mtokozisi while Tasariroona
Makasi's name was on the bag and on the label. Nothing on the screen would
have looked wrong.

The message was not the bug. The message was the only thing working.

WHAT IS CHECKED

  * the link knows WHOSE script it is. `fromRx` carries `patientId`, so the
    console can tell that the script it holds and the patient it is serving
    have come apart. Without that field nothing downstream can ask.
  * every attach site fills it in. This is the half that rots: the field is
    easy to add and easy to forget on the ninth `setFromRx`, and a link with
    no patient on it is a link the guard below cannot judge.
  * the link is RELEASED when the patient changes. One effect, not a line
    repeated at each of the eleven places that set a patient - written
    per-call-site it would be missing again the next time somebody adds a
    twelfth, which is exactly how this happened.
  * and the dispense REFUSES a mismatch outright, against the server's own
    `patient_id` for the script it just handed back rather than against
    anything the screen was holding. The effect stops this arising; this stops
    it mattering if it ever arises again.
  * the refusal comes BEFORE the line filter, so a script belonging to
    somebody else is never reported as "no lines in common" - a sentence that
    describes the symptom and hides the fault.
"""
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
BENCH = ROOT / "frontend" / "src" / "pages" / "Dispense.tsx"

#: An object literal handed to `setFromRx`, which is an attach: a script is
#: being taken onto the screen. `setFromRx(null)` and `setFromRx(before.x)`
#: are not attaches and are not matched.
ATTACH = re.compile(r"setFromRx\(\s*\{(?P<body>[^{}]*(?:\{[^{}]*\}[^{}]*)*)\}",
                    re.DOTALL)


def faults() -> list[str]:
    bad: list[str] = []
    if not BENCH.exists():
        return ["`pages/Dispense.tsx` is gone, so nothing here can be judged."]
    src = BENCH.read_text(encoding="utf-8", errors="replace")

    # ---- the link carries the patient -----------------------------------
    if not re.search(r"const \[fromRx, setFromRx\] = useState<[\s\S]{0,400}?"
                     r"patientId\?: number", src):
        bad.append(
            "`fromRx` does not carry a `patientId`. The console then holds a "
            "script with no idea whose it is, and cannot tell that the script "
            "and the patient on screen have come apart - which is how "
            "RX261100057 came to be dispensed for somebody who is not its "
            "patient.")

    attaches = [m.group("body") for m in ATTACH.finditer(src)]
    if len(attaches) < 4:
        # A floor, not a count. If this file is refactored so scripts are
        # attached some other way, this guard has stopped reading the thing it
        # was written about and must say so rather than passing.
        bad.append(
            f"Only {len(attaches)} place(s) attach a script to the console "
            f"({'; '.join(a[:40] for a in attaches) or 'none'}). This guard "
            f"expects the several that exist; it has lost track of the code "
            f"and is no longer checking anything.")
    for body in attaches:
        if "patientId" not in body:
            bad.append(
                "A script is taken onto the screen without a `patientId` on "
                "it: `setFromRx({" + " ".join(body.split())[:70] + "…}`. A "
                "link with no patient cannot be released when the patient "
                "changes, so this one script can still be dispensed against "
                "the wrong person.")

    # ---- and it is released when they stop matching ----------------------
    released = re.search(
        r"fromRx\??\.patientId[\s\S]{0,200}?fromRx\.patientId !== patient\.id"
        r"[\s\S]{0,120}?setFromRx\(null\)", src)
    if not released:
        bad.append(
            "Nothing releases the script when the patient on screen changes. "
            "`choosePatient` sets a patient and leaves whatever script was "
            "open attached to it, which is the fault itself.")

    # ---- the dispense refuses a mismatch --------------------------------
    refusal = re.search(
        r"(?P<owner>\w+)\s*=\s*\(rx as any\)\.patient_id[\s\S]{0,200}?"
        r"if \(\s*\1 && \1 !== patient\.id\s*\)[\s\S]{0,400}?throw new Said",
        src)
    if not refusal:
        bad.append(
            "The dispense does not refuse a script whose patient is not the "
            "patient being served. The release effect stops that arising; "
            "without this there is nothing to stop it mattering if it arises "
            "again, and what it costs is a supply, a sale and a claim against "
            "the wrong person's record.")

    # ---- in that order, so the right fault is named ---------------------
    filt = src.find("None of the lines on screen are on that script")
    if filt < 0:
        bad.append(
            "The dispense no longer refuses a script with no line in common "
            "with the screen. That filter is what caught this in the first "
            "place.")
    elif refusal and refusal.start() > filt:
        bad.append(
            "The patient check sits AFTER the line filter, so a script "
            "belonging to somebody else is reported as 'none of the lines are "
            "on that script' - which describes the symptom and hides the "
            "fault. That sentence is exactly what was read at the counter on "
            "18 November 2026, and it sent everybody looking at the lines.")
    return bad


def report(bad: list[str]) -> int:
    if not bad:
        print("ok   a script is released when the patient changes, and a "
              "dispense refuses one that is not theirs")
        return 0
    for line in bad:
        print(f"FAIL {line}")
    return 1


def plant() -> int:
    """Put the fault back - `choosePatient`'s kept link - and prove this
    notices.

    The release effect is removed rather than the `patientId` field, because
    the release is what was actually missing: the field would have been
    carried along happily and judged by nobody.
    """
    # In bytes, so the page goes back exactly as it was rather than with every
    # CRLF in it flattened - see `a-heredoc-eats-backslashes` and the fix to
    # this plant's own siblings.
    was = BENCH.read_bytes()
    broken = was.replace(b"fromRx.patientId !== patient.id",
                         b"fromRx.patientId === patient.id", 1)
    if broken == was:
        print("PLANT could not find the release effect to break.")
        return 1
    try:
        BENCH.write_bytes(broken)
        done = subprocess.run([sys.executable, "-E", str(__file__)],
                              capture_output=True, text=True)
        if done.returncode == 0:
            print("PLANT NOT CAUGHT - the guard passed with the fault back in")
            return 1
        print("plant caught:")
        print("   " + done.stdout.strip().splitlines()[0])
        return 0
    finally:
        BENCH.write_bytes(was)


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
