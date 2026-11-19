"""The directions field takes a space, and what it prints is capitals.

TWO REPORTS FROM THE COUNTER, AND THE FIRST ONE TWICE.

    "the directions fields in dispensary console should allow for putting
    spaces and typing time, spray, inhaler ... it should be flexible enought
    to let them put a space and type whats no in the codes, OKAY ?"

and then, after a fix that did not fix it:

    "THEY STILL STRUGGLING TO MAKE SPACES IN THE DIRECTIONS, SOMETIMES THEY
    JUST WANT TO WRITE 30 MINUTES, why is this so hard, after selecting an
    available thing its prohibits from making a space after, WTF ?"

WHY THE FIRST FIX MISSED. The field had TWO things bound to the space key: it
swallowed a space that landed where the field had already put one, and it
expanded the word before the caret when that word was a code. The first was
removed; the second was left, under a comment reading "A SPACE IS ALWAYS A
SPACE". It is not a space while any branch can take it, and `30` is a code in
this book, so "30 MINUTES" was unreachable with no key that would produce it.

So this guard is on the KEY, not on either branch: nothing in the directions
field may stop a space being a space. A code expands on Enter, on leaving the
field, and on being chosen from the list - three moments when the word is
genuinely finished, none of them a key pressed mid-sentence.

AND THE LABEL SHOUTS.

    "also all directions should be in CAPS(CAPITAL LETTERS)"

Checked through `sig.expand`, which is the one function every printed
direction passes - the dispensing label, the claim form's counselling half
and the A4 claim copy all call it - so a direction that reached the shelf by
some route other than this field is still capitals on the box.
"""
import os
import pathlib
import re
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRATCH = pathlib.Path(
    os.environ.get("RX_GUARD_DB")
    or pathlib.Path(tempfile.gettempdir()) / "rx-sigspace.db")
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))

if SCRATCH.exists():
    SCRATCH.unlink()

from app.database import Base, SessionLocal, engine                 # noqa: E402
from app.services import sig                                        # noqa: E402

Base.metadata.create_all(engine)

FIELD = ROOT / "frontend/src/components/SigInput.tsx"


def source() -> str:
    """The field's code with its comments taken out.

    Required, and not fussiness: the comments here QUOTE the removed branch
    and the counter's own words about it, so a guard reading the raw file
    finds `e.key === " "` in prose and reports a bug that is a paragraph.
    """
    text = FIELD.read_text(encoding="utf-8", errors="replace")
    text = re.sub(r"/\*[\s\S]*?\*/", "", text)
    return "\n".join(line for line in text.splitlines()
                     if not line.strip().startswith("//"))


def run() -> list[str]:
    wrong: list[str] = []
    code = source()

    # ---- 1. NOTHING IS BOUND TO THE SPACE KEY ----------------------------
    for hit in re.finditer(r'e\.key\s*===\s*" "', code):
        line = code[:hit.start()].count("\n") + 1
        wrong.append(
            f"SigInput.tsx line {line} still acts on the space key. A space "
            f"has to reach the box every time it is pressed; a dispenser who "
            f"wants to write \"30 MINUTES\" has no other key to try, and this "
            f"has been reported from the counter twice.")

    # A space must also not be stolen by the generic handler.
    for hit in re.finditer(r'key\s*===\s*["\']\s["\']', code):
        line = code[:hit.start()].count("\n") + 1
        wrong.append(
            f"SigInput.tsx line {line} compares a key against a space by "
            f"another spelling. Same rule: the space key is the typist's.")

    # ---- 2. THE PREVIEW IS CAPITALS --------------------------------------
    if "return sentence.toUpperCase();" not in code:
        wrong.append(
            "`expandLocal` does not return capitals, so the preview under "
            "the field and the label coming out of the printer disagree "
            "about the same script.")

    # ---- 3. THE PRINTED DIRECTION IS CAPITALS ----------------------------
    db = SessionLocal()
    try:
        said = sig.expand(db, "1t tds pc")
        if said and said != said.upper():
            wrong.append(
                f"`sig.expand` returned {said!r}. Every printed direction "
                f"passes through here, and the counter asked for capitals.")
        # ---- 4. AND NOTHING IS LOST ON THE WAY ---------------------------
        kept = sig.expand(db, "1t tds with warm water")
        for word in ("WARM", "WATER"):
            if word not in kept.upper():
                wrong.append(
                    f"{word!r} fell out of {kept!r}. A direction the book "
                    f"does not recognise must print as written - a label "
                    f"missing half its instruction shows nothing on the box.")
        mixed = sig.expand(db, "Take ONE tablet at 30 minutes before food")
        if mixed and mixed != mixed.upper():
            wrong.append(
                f"plain English typed straight in came back as {mixed!r} and "
                f"not in capitals.")
        if "30" not in mixed:
            wrong.append(
                f"the number in \"at 30 minutes\" did not survive: {mixed!r}")

        # ---- 5. AND THE ARCHIVE SHOUTS TOO ------------------------------
        # `expand` capitalises what it WRITES, so everything dispensed from
        # 19 Nov 2026 is already capitals in the column. A script dispensed
        # last month is not, and its label is reprinted from that column
        # without passing `expand` again - so the rule is applied where
        # directions are read as well.
        if sig.shown("Take one tablet daily.") != "TAKE ONE TABLET DAILY.":
            wrong.append(
                "`sig.shown` does not capitalise, so a label reprinted from "
                "a script dispensed before this rule came in prints in a "
                "different voice from the one beside it in the same bag.")
        for path, what in (
                ("backend/app/routers/dispensing_extras_router.py", "the label"),
                ("backend/app/services/scripts.py", "the script list"),
                ("backend/app/services/worklist.py", "the worklist")):
            text = (ROOT / path).read_text(encoding="utf-8", errors="replace")
            if '"dosage_instructions": sig.shown(' not in text:
                wrong.append(
                    f"{what} reads `dosage_instructions` straight out of the "
                    f"column instead of through `sig.shown`, so a direction "
                    f"stored before 19 Nov 2026 shows in sentence case.")
    finally:
        db.close()
    return wrong


def plant() -> int:
    """The space key is bound again, exactly as it used to be."""
    was = FIELD.read_text(encoding="utf-8", newline="")
    anchor = '            if (e.key === "Enter") { e.preventDefault(); commit(); }'
    if was.count(anchor) != 1:
        print("PLANT CANNOT BE SET - the Enter handler has moved:")
        print("  " + anchor.strip())
        return 1
    broken = was.replace(anchor, (
        '            if (e.key === " ") {\n'
        '              const caret = e.currentTarget.selectionStart ?? value.length;\n'
        '              const from = value.lastIndexOf(" ", Math.max(0, caret - 1)) + 1;\n'
        '              const word = value.slice(from, caret);\n'
        '              if (word && codes.has(word.toLowerCase())) {\n'
        '                e.preventDefault();\n'
        '                return;\n'
        '              }\n'
        '            }\n') + anchor, 1)
    mine = pathlib.Path(tempfile.gettempdir()) / "rx-sigspace-plant.db"
    if mine.exists():
        mine.unlink()
    env = {**os.environ, "RX_GUARD_DB": str(mine),
           "DATABASE_URL": f"sqlite:///{mine.as_posix()}",
           "PYTHONDONTWRITEBYTECODE": "1"}
    try:
        FIELD.write_text(broken, encoding="utf-8", newline="")
        # A fresh process, and one that writes no bytecode: a planted module
        # cached by the child outlives the restore below and fails the next
        # honest run on correct source.
        done = subprocess.run([sys.executable, "-E", "-B", str(__file__)],
                              capture_output=True, text=True, cwd=str(ROOT),
                              env=env)
        if "FAIL" not in done.stdout:
            print("PLANT NOT CAUGHT - the space key was bound again and this "
                  "guard passed:")
            print((done.stdout or done.stderr)[-700:])
            return 1
        print("plant caught:")
        for line in done.stdout.splitlines():
            if line.startswith("  ") and line.strip():
                print(line[:170])
                break
        return 0
    finally:
        FIELD.write_text(was, encoding="utf-8", newline="")


if __name__ == "__main__":
    if "--plant" in sys.argv:
        raise SystemExit(plant())
    complaints = run()
    if complaints:
        print(f"\nFAIL  {len(complaints)} thing(s) wrong with the directions "
              f"field\n")
        for c in complaints:
            print("  " + c)
        print()
        raise SystemExit(1)
    print("ok   the space key reaches the box, and every printed direction "
          "is capitals with nothing dropped from it")
