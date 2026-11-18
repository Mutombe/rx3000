"""Every sentence this product stores fits the column it is stored in.

    python qa/a-refusal-fits-in-the-column-that-records-it.py
    python qa/a-refusal-fits-in-the-column-that-records-it.py --plant

WHAT THIS IS ABOUT

A cashier typed a colleague's four digits at an authorisation prompt and was
answered "Something went wrong at our end. Quote 08874886". The code that ran
was the code written to explain a refusal kindly:

    "That PIN was not accepted. 4 attempt(s) left. This was checked against
     Anesu Ishemusekiwa, who is signed in here. If somebody else is
     authorising this, choose their name first - their own code works on any
     till."

211 characters, into `step_up_grants.reason`, which was `varchar(200)`.
Postgres refused the INSERT and the 500 replaced the explanation.

WHY NOTHING CAUGHT IT

**SQLite ignores a declared column width entirely.** `varchar(200)` accepts
two thousand characters without complaint, so every local suite and every
guard inserted that sentence happily. It can only fail where the pharmacies
are - the standing rule that a green local run proves nothing about Postgres,
in its second shape: not the DDL this time, the DATA.

It was hidden by the name as well. The sentence is 193 characters plus whoever
it names, so it fit for a person called seven characters or fewer and failed
for everybody else. A fixture called "Mary" passes; "Anesu Ishemusekiwa" is a
500.

HOW THIS CAN CHECK IT ANYWAY

It does not ask the database to enforce anything, because the only database
here will not. It reads the width DECLARED IN THE MODEL, then drives the real
code down each of its refusal branches with a realistically long name and
measures the sentences that come out. A string longer than its own column is a
fault on the strength of those two numbers, with no Postgres in the room.

Measured, not estimated: a formatted sentence's length is mostly whatever it
interpolates, and an earlier version of this guard priced `{said}` - itself a
whole sentence - as one name and passed a column that was 11 characters too
narrow.
"""
import os
import pathlib
import re
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
MODELS = ROOT / "backend" / "app" / "models.py"

#: A real name, because the fault was invisible with a short one.
A_REAL_NAME = "Anesu Ishemusekiwa"


def _declared_width(table: str, column: str):
    """The width the MODEL declares: an int, None for Text, or "missing"."""
    src = MODELS.read_text(encoding="utf-8", errors="replace")
    at = src.find(f'__tablename__ = "{table}"')
    if at < 0:
        return "missing"
    end = src.find("\nclass ", at)
    block = src[at:end if end > 0 else len(src)]
    # TO THE END OF THE LINE, not to the first `)`. An earlier version stopped
    # at `[^)]*`, which reads `Column(String(200), ...)` as the spec
    # `String(200` - the closing paren eaten - so `String\((\d+)\)` matched
    # nothing and a narrow column was reported as unbounded. The guard then
    # passed its own plant, which is the only reason it was found.
    found = re.search(rf"^\s*{re.escape(column)}\s*=\s*Column\((.*)$",
                      block, re.M)
    if not found:
        return "missing"
    spec = found.group(1).split("#")[0]
    size = re.search(r"String\((\d+)\)", spec)
    if size:
        return int(size.group(1))
    return None if "Text" in spec else None


def _the_sentences_it_can_store() -> list[tuple[str, str]]:
    """Drive each refusal branch and collect (label, sentence).

    Its own database, set before the app is imported - the house rule, and
    here it also means this cannot touch anything real.
    """
    scratch = pathlib.Path(tempfile.mkdtemp(prefix="rx5000-widths-"))
    os.environ["DATABASE_URL"] = f"sqlite:///{(scratch / 'w.db').as_posix()}"
    sys.path.insert(0, str(ROOT / "backend"))

    from app.database import Base, engine, job_session
    from app.models import User
    from app.services import pins, stepup

    Base.metadata.create_all(bind=engine)
    db = job_session()
    said: list[tuple[str, str]] = []
    try:
        holder = User(username="anesu", full_name=A_REAL_NAME, role="cashier",
                      active=True, password_hash="x")
        db.add(holder)
        db.flush()
        holder.pin_hash = pins.hash_pin("1122")

        other = User(username="chiedza", full_name="Chiedza Nyamhondoro",
                     role="pharmacist", active=True, password_hash="x")
        db.add(other)
        db.flush()
        other.pin_hash = pins.hash_pin("3344")
        db.commit()

        # A SELF-APPROVING ACTION, wrong code: the long apology.
        selfable = next((k for k, a in stepup.ACTIONS.items()
                         if a.self_approval), None)
        # AN ACTION NEEDING TWO, approved by the one person: the other long one.
        needs_two = next((k for k, a in stepup.ACTIONS.items()
                          if not a.self_approval), None)

        attempts = [
            ("a wrong code at a self-approving action", selfable,
             dict(actor=holder, pin="8888")),
            ("a wrong password", selfable,
             dict(actor=holder, password="nope")),
            ("neither a code nor a password", selfable, dict(actor=holder)),
            ("a name nobody here has", selfable,
             dict(actor=holder, pin="1122", approver_username="nobody")),
            ("one person approving what needs two", needs_two,
             dict(actor=holder, pin="1122")),
            ("a role that may not approve", needs_two,
             dict(actor=holder, pin="3344")),
        ]
        for label, action_key, kwargs in attempts:
            if not action_key:
                continue
            try:
                stepup.request(db, action_key=action_key, context="product 7",
                               **kwargs)
            except stepup.StepUpError as exc:
                said.append((label, str(exc)))
            except Exception:  # noqa: BLE001 - a branch that no longer exists
                continue
    finally:
        db.close()
    return said


def faults() -> list[str]:
    if not MODELS.exists():
        return ["`models.py` is gone, so nothing here can be judged."]
    width = _declared_width("step_up_grants", "reason")
    if width == "missing":
        return ["`step_up_grants.reason` is not declared any more, so this "
                "guard cannot tell whether what is written there fits."]

    sentences = _the_sentences_it_can_store()
    if not sentences:
        return ["No refusal could be produced at all, so this guard is "
                "measuring nothing. Check that `stepup.request` still "
                "refuses by raising `StepUpError`."]

    if width is None:
        return []             # Text: nothing to overflow.

    bad = []
    for label, text in sentences:
        if len(text) > width:
            bad.append(
                f"`step_up_grants.reason` is varchar({width}) and the refusal "
                f"for {label} is {len(text)} characters.\n"
                f"  Postgres refuses that INSERT, so the sentence written to "
                f"explain a refusal answers 500 instead - and SQLITE IGNORES "
                f"COLUMN WIDTHS, so no local test can see it. Make the column "
                f"`Text`.\n"
                f"  The sentence: {text[:110]}...")
    return bad


def report(bad: list[str]) -> int:
    if not bad:
        print("ok   every refusal this can store fits the column it is "
              "recorded in")
        return 0
    print(f"\nFAIL  {len(bad)} refusal(s) too long for the column that "
          f"records them\n")
    for line in bad:
        print("  " + line)
    return 1


def plant() -> int:
    """Narrow the column back and prove this notices.

    The dangerous direction: narrowing it is invisible on SQLite, passes every
    test, and fails only in a pharmacy.

    A fresh process, because this one has already imported `models`.
    """
    was = MODELS.read_bytes()
    broken = was.replace(b'reason = Column(Text, default="")',
                         b'reason = Column(String(200), default="")')
    if broken == was:
        print("PLANT could not find the `reason` column to narrow.")
        return 1
    try:
        MODELS.write_bytes(broken)
        done = subprocess.run([sys.executable, "-E", str(__file__)],
                              capture_output=True, text=True, cwd=str(ROOT))
        if done.returncode == 0:
            print("PLANT NOT CAUGHT - the guard passed with the column narrow")
            print(done.stdout[-600:])
            return 1
        print("plant caught:")
        for line in done.stdout.splitlines():
            if "varchar(200)" in line:
                print("   " + line.strip())
                break
        return 0
    finally:
        MODELS.write_bytes(was)


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
