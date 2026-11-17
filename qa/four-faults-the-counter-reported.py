"""Four faults a dispenser met at the counter on 17 November 2026.

Each was found from the mark the product printed - "Quote 38045408" - against
the audit trail, which is what that mark is for. Two were 500s with a real
traceback; two were screens quietly holding the wrong thing.

1. A MONTH THAT WAS NOT GIVEN.
   `GET /api/export/dispensary-day` and `/api/export/script-by-dispenser`
   pass `month or ""` into `_month_bounds`, `"".split("-")[:2]` is `[""]`,
   and `int("")` raises. The Download button said "Something went wrong at
   our end" while nothing on the screen had gone wrong. The default now
   lives beside the parsing, so every caller has it rather than every
   caller having to remember it.

2. A CODE TAUGHT TWICE.
   `uq_scheme_product_code` is unique on (medical_aid_id, product_id) and
   the read in `remember` happens before the write, so two overlapping
   saves both insert and one loses. The field fired on Enter AND on blur,
   so one keystroke made both of them - which is why a success toast and a
   fault arrived together. Three in the trail within two minutes.

3. A CARD THAT ONLY FILLED FOR A PATIENT WHO WAS CHOSEN.
   The Finish card ran on `[patient?.id]`, so adding a new patient filled
   it and putting a medical aid onto an existing one did not - the id had
   not moved. Which is the one case where the dispenser has just read the
   card out loud.

4. AND IT MUST STILL NOT OVERWRITE A PERSON.
   The record is a starting point; what is typed in Finish is a card in a
   hand. So the fill is held the moment anybody edits one of the three.
"""
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

PERF = ROOT / "backend" / "app" / "services" / "dispensary_performance.py"
CODES = ROOT / "backend" / "app" / "services" / "scheme_codes.py"
FIELD = ROOT / "frontend" / "src" / "components" / "SchemeCode.tsx"
PAGE = ROOT / "frontend" / "src" / "pages" / "Dispense.tsx"
CSS = ROOT / "frontend" / "src" / "styles.css"


def faults() -> list[str]:
    bad: list[str] = []

    # 1. A blank month is this month, everywhere, and a bad one is refused.
    from app.services.dispensary_performance import (_month_bounds,
                                                     _months_before)
    for nothing in ("", None, "   "):
        try:
            start, through = _month_bounds(nothing)
        except Exception as exc:
            bad.append(f"A month of {nothing!r} raises {type(exc).__name__}, "
                       f"which is the Download button answering 'something "
                       f"went wrong at our end'.")
            continue
        if start.day != 1 or through < start:
            bad.append(f"A month of {nothing!r} gives {start}..{through}, "
                       f"which is not a whole month.")
    try:
        _months_before("", 3)
    except Exception as exc:
        bad.append(f"`_months_before` still breaks on a blank month: "
                   f"{type(exc).__name__}.")
    try:
        _month_bounds("2026-13")
        bad.append("'2026-13' is accepted as a month, so a figure is "
                   "reported under a period that does not exist.")
    except ValueError:
        pass

    # 2. Teaching the same code twice is not an error, on either side.
    codes = CODES.read_text(encoding="utf-8", errors="replace")
    if "IntegrityError" not in codes:
        bad.append("`scheme_codes.remember` does not survive the unique "
                   "constraint, so two tills teaching one medicine at once "
                   "gives one of them a 500 after the code was saved.")
    field = FIELD.read_text(encoding="utf-8", errors="replace")
    if "sent.current" not in field:
        bad.append("The scheme-code field does not remember what it sent, so "
                   "Enter saves and the blur that follows saves again.")
    if "onBlur" in field and "if (busy || sent.current" not in field:
        bad.append("The field saves on blur with nothing stopping the second "
                   "request.")

    # 3 and 4. The card follows the record until somebody types.
    page = PAGE.read_text(encoding="utf-8", errors="replace")
    if "aidTouched" not in page:
        bad.append("Nothing tracks whether the Finish card was typed in, so "
                   "the fill either misses a fresh link or overwrites a "
                   "dispenser. There is no third option.")
    else:
        at = page.index("setAidScheme(patient?.medical_aid_id")
        deps = page[at:at + 900]
        if "patient?.medical_aid_id," not in deps:
            bad.append("The card fill still watches only the patient's id, so "
                       "putting a medical aid onto an existing patient leaves "
                       "Finish showing no scheme.")
        if "if (aidTouched) return;" not in page[max(0, at - 400):at]:
            bad.append("The card fill is not held once somebody has typed, so "
                       "a record refresh overwrites the card in their hand.")

    # The dialog that was being scrolled.
    css = CSS.read_text(encoding="utf-8", errors="replace")
    if ".disp-finish.is-pay" not in css:
        bad.append("Pay and dispense has no size of its own.")
    else:
        at = css.index(".disp-finish.is-pay")
        block = css[at:at + 400]
        if "max-height" not in block:
            bad.append("Pay and dispense takes the shared dialog height, so "
                       "it scrolls on the counter screens it is used on.")
    return bad


def report(bad: list[str]) -> int:
    if not bad:
        print("ok   a blank month, a code taught twice, and a card put on an "
              "existing patient all behave")
        return 0
    for line in bad:
        print(f"FAIL {line}")
    return 1


def plant() -> int:
    """Put fault 1 back - it is the one with a traceback - in a subprocess."""
    was = PERF.read_text(encoding="utf-8", errors="replace")
    try:
        PERF.write_text(was.replace(
            '    parts = [p for p in str(month or "").split("-")[:2] if p.strip().isdigit()]\n'
            "    if len(parts) < 2:\n"
            '        parts = _this_month().split("-")\n',
            '    parts = str(month or "").split("-")[:2]\n', 1),
            encoding="utf-8")
        done = subprocess.run([sys.executable, "-E", str(__file__)],
                              capture_output=True, text=True)
        if done.returncode == 0:
            print("PLANT NOT CAUGHT - the guard passed with the fault back in")
            return 1
        print("plant caught:")
        print("   " + done.stdout.strip().splitlines()[0])
        return 0
    finally:
        PERF.write_text(was, encoding="utf-8")


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
