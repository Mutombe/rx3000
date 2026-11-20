"""Leaving the field does not rewrite the spacing somebody put in it.

FOUR ROUNDS ON THE WRONG KEY. The space bar was reported broken four times,
rewritten three times, and guarded twice - and every one of those fixes was in
the right place for the wrong fault. Driving the real component in a browser on
20 November 2026 showed that every case typed CORRECTLY:

    td + space                  ->  "TDS "          the suggestion is taken
    F + 4 spaces + APPLY        ->  "F    APPLY"    the spaces are all there
    SPRAY ACROSS THE SPINE + sp ->  kept
    1T + 2 spaces + TDS         ->  "1T  TDS"

and then the field was left:

    "F    APPLY"   ->   "AS PRESCRIBED APPLY."

`commit` ran `expandLocal`, which did `text.trim().split(/\\s+/)` and joined
back with ONE space. Everything a dispenser typed survived until they looked
away. Reported as:

    "the freedom to type whatever i want and it still allows me to do spaces
    after that, right now its so restrictive, WTF MAN, how many times do we
    have to discuss something for you actually do it"

A field that accepts a keystroke and discards it when you look away is worse
than one that refuses it, because nobody finds out until the label.

WHAT IS GUARDED, on the server's `expand`, which is the one place every printed
direction passes through and which did exactly the same thing:

  1. a run of spaces between two words survives
  2. a code still expands wherever it sits in that run
  3. the plural still agrees across a wide gap - "2    tablet" is tablets
  4. the full stop lands after the last word, not after a trailing space
  5. a direction with no codes at all comes back as it was typed, in capitals

The front-end half is driven in a real browser by
`qa/a-direction-survives-the-field.mjs`, because that is where the fault was
and no amount of reading the source found it.

Run: python -E qa/the-field-keeps-what-was-typed.py [--plant]
"""
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
RULE = ROOT / "backend/app/services/sig.py"
SCRATCH = pathlib.Path(
    os.environ.get("RX_GUARD_DB")
    or pathlib.Path(tempfile.gettempdir()) / "rx-typed.db")
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))
if SCRATCH.exists():
    SCRATCH.unlink()

from app.database import Base, SessionLocal, engine          # noqa: E402
from app.services import sig                                 # noqa: E402

Base.metadata.create_all(engine)

wrong: list[str] = []


def check():
    db = SessionLocal()
    try:
        sig.seed_if_empty(db)
        db.commit()

        def says(text):
            return sig.expand(db, text)

        # ---- 1 & 2. the gap survives, and a code in front of it expands ---
        # `tds` rather than the `f` of the report: `f` is a code CareXpress
        # added and the seeded book does not hold it, so a guard written on it
        # would pass for the wrong reason anywhere else.
        got = says("tds    apply")
        if "    " not in got:
            wrong.append(
                f"`tds    apply` came back {got!r}. The four spaces are four "
                f"keystrokes somebody made on purpose; collapsing them is the "
                f"field rewriting itself the moment anybody looks away, which "
                f"is what was reported four times as the space bar being "
                f"broken.")
        if got.strip().startswith("TDS"):
            wrong.append(
                f"`tds` did not expand in {got!r}. Keeping the spacing must not "
                f"cost the book: a code is a code wherever it sits.")

        # ---- 3. and the plural still reaches across the gap --------------
        got = says("2    tablet")
        if "TABLETS" not in got:
            wrong.append(
                f"`2    tablet` came back {got!r} - singular. The word before "
                f"`tablet` is `2`, not the gap: splitting on one space put "
                f"empty strings between the pieces of a wide gap and they "
                f"read as the preceding word, which silently switched the "
                f"plural off.")

        # ---- 4. the full stop goes after the words -----------------------
        got = says("take two  ")
        if got.rstrip().endswith(".") is False:
            wrong.append(f"{got!r} has no full stop at all.")
        elif got.endswith("."):
            wrong.append(
                f"{got!r} put the full stop after the trailing space the "
                f"dispenser left there. Mid-sentence, that is a full stop "
                f"appearing beyond their caret the moment they tab away.")

        # ---- 5. and plain English is returned as typed -------------------
        plain = "spray  across   the spine"
        got = says(plain)
        if got != (plain.upper() + "."):
            wrong.append(
                f"{plain!r} came back {got!r}. Ordinary English is a valid "
                f"direction - it passes through untouched but for the "
                f"capitals and the full stop, and its spacing is the "
                f"typist's.")
    finally:
        db.close()


def plant() -> int:
    """Collapse the whitespace again, exactly as it used to."""
    was = RULE.read_text(encoding="utf-8", newline="")
    good = 'for token in re.split(r"(\\s+)", text):'
    if was.count(good) != 1:
        print("PLANT CANNOT BE SET - the line it edits has moved:")
        print("  " + good)
        return 1
    broken = was.replace(good, 'for token in re.split(r"\\s+", text):')
    try:
        RULE.write_text(broken, encoding="utf-8", newline="")
        done = subprocess.run(
            [sys.executable, "-E", "-B", str(pathlib.Path(__file__).resolve())],
            cwd=str(ROOT), capture_output=True, text=True,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1",
                 "RX_GUARD_DB": str(SCRATCH.with_name("rx-typed-plant.db"))})
        if "FAIL" not in (done.stdout or ""):
            print("PLANT NOT CAUGHT - the spacing was collapsed again and "
                  "this guard passed:")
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
        print(f"\nFAIL  {len(wrong)} thing(s) the field does not keep\n")
        for w in wrong:
            print("  " + w)
        print()
        sys.exit(1)
    print("ok   the spacing somebody typed is the spacing that prints, and "
          "the book still expands inside it")
