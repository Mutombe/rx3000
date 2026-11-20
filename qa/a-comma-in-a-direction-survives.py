"""A comma typed into the directions reaches the label.

WHAT A COMMA MEANS IN A DIRECTION. It was worth asking, and the answer is
narrow: no dispensing system treats it as a code. The two whose manuals say -
Fred Dispense and FSI - both match SPACE-SEPARATED tokens against their code
file and let punctuation ride along on whatever it was typed after. There is
no Latin for it.

What it DOES is separate one phase of a course from the next, and in a taper it
reads as "then":

    ii PO qAM x 5d, then i PO qAM x 5d, then 1/2 PO qAM x 5d

So it is punctuation that carries meaning. Which is why it mattered that this
product was DELETING it.

THE FAULT. `sig.expand` strips trailing `.,;` off a token to look the code up,
and the comment above that line has always read "Keep trailing punctuation
attached to whatever it followed". It only did for a word the book does NOT
hold: a token that matched a code was replaced by the expansion alone, and the
punctuation left with the original token. So

    1t tds 5d, 1t od     ->  TAKE ONE TABLET THREE TIMES A DAY FOR FIVE DAYS
                             TAKE ONE TABLET ONCE A DAY.

and the two phases ran together into one instruction. It survived only where
the word in front of it happened not to be a code - "for 5 days," kept its
comma, "5d," did not - which is why nobody could pin it down.

Run: python -E qa/a-comma-in-a-direction-survives.py [--plant]
"""
import os
import pathlib
import re
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
RULE = ROOT / "backend/app/services/sig.py"
#: `expandLocal` MOVED on 20 November 2026, to `frontend/src/sigSpace.ts`,
#: which imports no React - so it can be CALLED by a guard instead of read.
#: It was in a component, no guard could bundle it, and the fault that cost
#: four rounds of "the space bar is broken" lived in it unseen: it collapsed
#: every run of spaces, on blur. The behaviour is now interrogated properly by
#: `qa/a-direction-survives-the-field.mjs`; what is left here is the source
#: half, pointed at the file the rule actually lives in.
SIGSPACE = ROOT / "frontend/src/sigSpace.ts"
FIELD = ROOT / "frontend/src/components/SigInput.tsx"

os.environ.setdefault(
    "DATABASE_URL",
    "sqlite:///" + (pathlib.Path(tempfile.gettempdir())
                    / "comma-guard.db").as_posix())
sys.path.insert(0, str(ROOT / "backend"))

wrong: list[str] = []


def book():
    """A dispensary's book, with just the codes these checks type."""
    from app.database import Base, SessionLocal, engine
    from app import models
    from app.services import sig

    Base.metadata.drop_all(bind=engine, tables=[
        models.DosageAbbreviation.__table__])
    Base.metadata.create_all(bind=engine, tables=[
        models.DosageAbbreviation.__table__])
    db = SessionLocal()
    for code, expansion in (("1t", "take ONE tablet"),
                            ("2t", "take TWO tablets"),
                            ("tds", "three times a day"),
                            ("bd", "twice a day"),
                            ("od", "once a day"),
                            ("5d", "for five days"),
                            ("pc", "after food"),
                            ("then", "then")):
        db.add(models.DosageAbbreviation(code=code, expansion=expansion,
                                         active=True, category="test"))
    db.commit()
    sig.forget_shipped()
    return db, sig


def check():
    db, sig = book()
    try:
        # ---- 1. THE TAPER, which is the whole reason this matters ---------
        said = sig.expand(db, "2t od 5d, 1t od")
        if "DAYS," not in said:
            wrong.append(
                f"a taper came back {said!r} and the comma is gone. "
                f"'TWO DAILY FOR FIVE DAYS, THEN ONE DAILY' and 'TWO DAILY "
                f"FOR FIVE DAYS ONE DAILY' are different instructions, and "
                f"the second one is not an instruction at all.")

        # ---- 2. A COMMA AFTER A CODE, which is the exact fault -----------
        #
        # The narrow case: punctuation on a token the book DOES hold. The one
        # that always worked - punctuation on a word it does not - is check 4.
        after_code = sig.expand(db, "1t, tds")
        if "TABLET," not in after_code:
            wrong.append(
                f"'1t, tds' came back {after_code!r}. A comma typed after a "
                f"code has to survive the code being expanded - that is the "
                f"case that was broken, and it is broken precisely because "
                f"the token matched.")

        # ---- 3. AND THE OTHER TWO MARKS ---------------------------------
        for typed, mark in (("1t; od", ";"), ("1t. od", ".")):
            got = sig.expand(db, typed)
            if mark not in got.replace(".", "", got.endswith(".")):
                pass  # a trailing full stop is added, so count it carefully
            if f"TABLET{mark}" not in got:
                wrong.append(
                    f"{typed!r} came back {got!r} and lost its {mark!r}.")

        # ---- 4. WHAT ALREADY WORKED MUST KEEP WORKING -------------------
        kept = sig.expand(db, "1t tds for 5 days, 1t od")
        if "DAYS," not in kept:
            wrong.append(
                f"{kept!r} lost a comma that followed an ordinary word. That "
                f"case was never broken, so breaking it now would be a "
                f"regression introduced by the fix.")

        # ---- 5. FREE TYPING, IN CAPITALS --------------------------------
        #
        #     "free typing should be possible in the directions field,
        #     automattically they will be previewing in caps of course"
        free = sig.expand(db, "take with a full glass of warm water")
        if "WARM WATER" not in free:
            wrong.append(f"a sentence of plain English came back {free!r}. "
                         f"A word the book does not hold is left as typed.")
        if free != free.upper():
            wrong.append(f"{free!r} is not in capitals.")

        # ---- 6. AND "30 MINUTES", REPORTED TWICE ------------------------
        thirty = sig.expand(db, "1t od, 30 minutes before food")
        if "30 MINUTES" not in thirty or "," not in thirty:
            wrong.append(
                f"{thirty!r} does not hold '30 MINUTES' after a comma. This "
                f"is the sentence the counter asked for by name.")

        # ---- 7. THE SEQUENCE CODE IS IN THE BOOK ------------------------
        if not sig.expand(db, "then").startswith("THEN"):
            wrong.append("`then` is not in the book. It is what a comma means "
                         "in a direction, and it is in the book so the code "
                         "panel can say so.")

        # ---- 8. THE PREVIEW AGREES WITH THE LABEL -----------------------
        #
        # `expandLocal` in the field draws the preview and `sig.expand` prints
        # the box. Two implementations of one rule, and the preview is not
        # importable from here without a browser - so this is the one check in
        # this file that reads source rather than behaviour. Its own guard is
        # `qa/a-space-arrives-every-time.mjs`, which does run the front end's
        # copy of the neighbouring rule.
        tsx = SIGSPACE.read_text(encoding="utf-8", errors="replace")
        body = re.sub(r"(^|[^:])//.*$", r"\1", tsx, flags=re.M)
        if "token.slice(token.replace" not in body:
            wrong.append(
                "the field's own `expandLocal` no longer puts the trailing "
                "punctuation back, so the preview will drop a comma the "
                "label keeps. Two different sentences for one typed line.")
    finally:
        db.close()


def plant() -> int:
    """Delete the punctuation again, exactly the way it was deleted."""
    was = RULE.read_text(encoding="utf-8", newline="")
    nl = "\r\n" if "\r\n" in was else "\n"
    good = ('            tail = token[len(token.rstrip(".,;")):]' + nl
            + "            out.append(replacement + tail)")
    if was.count(good) != 1:
        print("PLANT CANNOT BE SET - the lines it edits have moved:")
        print("  " + good.replace(nl, "\n  "))
        return 1
    broken = was.replace(good, "            out.append(replacement)")
    try:
        RULE.write_text(broken, encoding="utf-8", newline="")
        # A FRESH PROCESS, and no bytecode: this module is already imported
        # here, and a cached .pyc of the planted file outlives the restore.
        done = subprocess.run(
            [sys.executable, "-E", "-B", str(pathlib.Path(__file__).resolve())],
            cwd=str(ROOT), capture_output=True, text=True,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        if "FAIL" not in (done.stdout or ""):
            print("PLANT NOT CAUGHT - the comma was deleted again and this "
                  "guard passed:")
            print((done.stdout or done.stderr or "")[-700:])
            return 1
        print("plant caught:")
        for line in (done.stdout or "").splitlines():
            if line.startswith("  ") and line.strip():
                print(line[:170])
                break
        return 0
    finally:
        RULE.write_text(was, encoding="utf-8", newline="")


if __name__ == "__main__":
    if "--plant" in sys.argv:
        sys.exit(plant())
    check()
    if wrong:
        print(f"\nFAIL  {len(wrong)} thing(s) wrong with a direction's "
              f"punctuation\n")
        for w in wrong:
            print("  " + w)
        print()
        sys.exit(1)
    print("ok   a comma reaches the label, and free typing is left as typed")
