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

So this guard was put on the KEY: nothing in the directions field may be bound
to the space key at all.

AND THAT WAS THE WRONG RULE, WHICH IS THE THIRD REPORT.

    "you're not permitting the usre to make space with a space button, you're
    onlu give space after they press Enter, which is wrong ... after typing
    the stored direction its okay for the use to use space, once the user
    presses space it means the've selected waht they had typed,
    spacing='approve what is currently matched'"

Forbidding the key froze the swallow's opposite in place: a dispenser who
typed a code and pressed space got a space and no expansion, and had to reach
for Enter to approve the word they had just finished. "A space always arrives"
is the rule worth keeping; "nothing is bound to the key" was a proxy for it,
and a proxy for a rule is not the rule. A source search cannot tell the two
apart - both versions of this field contain `e.key === " "` and only one of
them is broken.

So THE SPACE CHECKS HAVE MOVED to `qa/a-space-arrives-every-time.mjs`, which
asks the front end's own `spaceApproves` what the key does and asserts the
invariant on the answer: however it decides, a space arrives. What is left
here is the part this file can actually test - that the label shouts - plus
the one source check that keeps the two guards tied together.

The note that `30` is a code in this book was also wrong, and it is worth
saying so because it was the reason given for forbidding the key. CareXpress's
book holds 0, 00, 1, 2, 3, 4, 5, 10, 12, 122, 223 and 324 as numeric codes and
no `30` at all, so "30 MINUTES" was never going to expand - the swallow alone
was the fault.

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

#: `expandLocal` MOVED on 20 November 2026, to `frontend/src/sigSpace.ts`,
#: which imports no React - so it can be CALLED by a guard instead of read.
#: It was in a component, no guard could bundle it, and the fault that cost
#: four rounds of "the space bar is broken" lived in it unseen: it collapsed
#: every run of spaces, on blur. The behaviour is now interrogated properly by
#: `qa/a-direction-survives-the-field.mjs`; what is left here is the source
#: half, pointed at the file the rule actually lives in.
SIGSPACE = ROOT / "frontend/src/sigSpace.ts"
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

    # ---- 1. THE SPACE KEY IS GUARDED SOMEWHERE THAT CAN TEST IT --------
    #
    # This used to be a search for `e.key === " "` and a failure on every hit.
    # See the note at the top: that forbade the correct behaviour along with
    # the broken one, and a source search cannot tell them apart. The rule now
    # lives in its own file so a test can call it.
    rule = ROOT / "frontend/src/sigSpace.ts"
    if not rule.exists():
        wrong.append(
            "frontend/src/sigSpace.ts is gone. The space key's rule has been "
            "wrong three times and guarded wrong once; it lives in a file of "
            "its own so `qa/a-space-arrives-every-time.mjs` can import it and "
            "assert on what it actually returns.")
    # THE CALL, not the word. The import line names it too, so searching for
    # the bare name passes on a field that imports the rule and never calls
    # it - which a plant proved, by doing exactly that.
    elif "spaceApproves(" not in code:
        wrong.append(
            "SigInput.tsx no longer calls `spaceApproves`, so the space key "
            "is back to doing nothing and a dispenser has to press Enter to "
            "approve a code they have finished typing.")

    # ---- 2. THE PREVIEW IS CAPITALS --------------------------------------
    #
    # Read off `sigSpace.ts`, where the rule moved: the behaviour itself is
    # interrogated by `qa/a-direction-survives-the-field.mjs`, which can now
    # CALL it because that file imports no React.
    if "return sentence.toUpperCase();" not in SIGSPACE.read_text(
            encoding="utf-8", errors="replace"):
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
    """Take the space rule out of the field, which is what this file checks.

    THE PLANT THIS REPLACES DID NOT BITE, and finding that out is the only
    reason it is written down here. It injected a space-SWALLOWING branch into
    the component and expected this guard to notice - and nothing here looks
    for one. Every check in this file reads either `sigSpace.ts` or the
    column; none of them can see a branch added to the component's own key
    handler. A plant that cannot fail is a guard reporting on itself.

    So the plant now removes the thing this file actually checks: the field's
    call into the rule.

    AND THE GAP IS NAMED RATHER THAN PAPERED OVER. The component's key handler
    is not covered by any guard in this repository. It is covered by driving
    the real component in a browser, which is how the fault of 20 November
    2026 was finally found after four rounds of reading the source -
    `expandLocal` collapsing every run of spaces on blur. The harness is
    `qa/harness/sig/`; `qa/a-direction-survives-the-field.mjs` carries the
    half that can be interrogated without a browser.
    """
    was = FIELD.read_text(encoding="utf-8", newline="")
    anchor = "spaceApproves("
    if was.count(anchor) < 1:
        print("PLANT CANNOT BE SET - the field no longer calls the rule:")
        print("  " + anchor)
        return 1
    broken = was.replace(anchor, "noSuchRule(", 1)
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
