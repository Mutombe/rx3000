"""A repeat with no quantity is said, never guessed at and never a crash.

WHY THIS GUARD EXISTS

A repeat line loaded from a pharmacy's previous system carries the medicine,
the patient and when it is next due. It does not carry HOW MUCH: the export had
no such column. At CareXpress that is **3,642 of the 3,789 lines the call sheet
picks up on an ordinary day** - ninety-six per cent of the page.

Three readers answered three different wrong things, and only one of them was
visible:

  * the call sheet compared the shelf to it with no guard and threw
    ``'>=' not supported between instances of 'int' and 'NoneType'`` on its
    first row, so the page never drew. That is the 500 somebody quoted.
  * two others wrote ``on_hand >= (item.quantity or 0)``. Nothing is always
    enough, so every one of those lines reported as READY TO SUPPLY, and that
    is the number an owner acts on. Same fault, silent.
  * dispensing one priced ``per_unit * item.quantity`` and crashed as well, so
    pressing Finish on it lost the sale.

`or 0` is not a guard. It is an invented answer, and the invented answer is the
confident one. So the verdict has three values - yes, no, and **cannot be
judged** - and this holds all three of them in place.

    python -E qa/a-repeat-that-never-said-how-many.py
    python -E qa/a-repeat-that-never-said-how-many.py --plant
"""

from __future__ import annotations

import io
import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("SECRET_KEY", "guard")

from app.services import repeat_supply                            # noqa: E402

JUDGE = BACKEND / "app" / "services" / "repeat_supply.py"

#: Where the question is asked. Every one of these reads a repeat's quantity
#: and holds it up against a shelf, and every one of them got it wrong a
#: different way.
ASKED_AT = (
    BACKEND / "app" / "routers" / "dispensing_extras_router.py",
    BACKEND / "app" / "routers" / "detail_router.py",
)


def faults() -> list[str]:
    said: list[str] = []

    # ---- THE THIRD ANSWER EXISTS, AND IS NOT EITHER OF THE OTHER TWO ----
    verdict, says = repeat_supply.judge(30, None)
    if verdict is not None:
        said.append(
            "A repeat that does not say how many was judged anyway: the "
            f"answer came back {verdict!r}. Nothing is not a quantity, and a "
            "shelf cannot be held up against it.")
    if not says or "how many" not in says.lower():
        said.append(
            "A repeat with no quantity gives no sentence saying so. A blank "
            "cell or a bare cross reads as a line somebody has dealt with.")

    # ---- AND THE ORDINARY ANSWERS STILL WORK ----------------------------
    if repeat_supply.judge(30, 12)[0] is not True:
        said.append("Thirty on the shelf against twelve needed did not come "
                    "back as yes.")
    if repeat_supply.judge(5, 12)[0] is not False:
        said.append("Five on the shelf against twelve needed did not come "
                    "back as no.")
    if repeat_supply.judge(0, 12)[0] is not False:
        said.append("An empty shelf against twelve needed did not come back "
                    "as no.")
    # A shelf nobody has counted is not the same question: the LINE says how
    # many, so the verdict is a real no rather than an unknown.
    if repeat_supply.judge(None, 12)[0] is not False:
        said.append("A product with no count on the shelf and a repeat that "
                    "does say how many must still answer no, not unknown.")

    # ---- THE COUNTS KEEP THEM APART -------------------------------------
    got = repeat_supply.tally([True, True, False, None, None, None])
    if got.get("cannot_supply") != 1:
        said.append(
            f"Three repeats that cannot be judged were counted as "
            f"{got.get('cannot_supply')} that cannot be supplied. That is a "
            "shortage invented out of a missing column, and a blocked value "
            "an owner would act on.")
    if got.get("quantity_unknown") != 3:
        said.append("The repeats that cannot be judged are not counted at all, "
                    "so the page's two figures do not add up to its own list.")

    # ---- NOBODY ASKS THE QUESTION WITH `or 0` ANY MORE -------------------
    #
    # This is the shape of the silent half of the fault, and it reads as
    # careful code, which is why it survived in two files.
    for path in ASKED_AT:
        text = io.open(path, encoding="utf-8", errors="replace").read()
        for n, line in enumerate(text.splitlines(), 1):
            bare = line.strip()
            if bare.startswith("#"):
                continue
            if (("item.quantity or 0" in bare or "quantity or 0" in bare)
                    and (">=" in bare or "<=" in bare or " > " in bare
                         or " < " in bare)):
                said.append(
                    f"{path.relative_to(ROOT)}:{n} holds a shelf up against "
                    f"`quantity or 0`. Nothing is always enough, so every "
                    f"repeat with no quantity on file reports as ready to "
                    f"supply:\n      {bare}")
            if "quantity_on_hand >= item.quantity" in bare:
                said.append(
                    f"{path.relative_to(ROOT)}:{n} compares a shelf to a "
                    f"quantity that can be nothing at all, with no guard. "
                    f"That is the 500 the repeats page threw.")

    # ---- AND DISPENSING REFUSES RATHER THAN CRASHING ---------------------
    rx = BACKEND / "app" / "routers" / "prescriptions_router.py"
    text = io.open(rx, encoding="utf-8", errors="replace").read()
    if "this repeat does not say how many" not in text:
        said.append(
            "Dispensing does not refuse a repeat with no quantity. It prices, "
            "owes and bills against that number, so the dispenser presses "
            "Finish and gets a 500 and no sale.")

    return said


def plant() -> int:
    """Put each fault back and check the guard still sees it."""
    ok = True
    original = io.open(JUDGE, encoding="utf-8", newline="").read()

    def run(label: str, word: str) -> bool:
        out = subprocess.run(
            [sys.executable, "-E", str(pathlib.Path(__file__).resolve())],
            capture_output=True, text=True, cwd=str(ROOT),
            # A PLANTED MODULE MUST NOT BE CACHED. The bytecode outlives the
            # restore and the next honest run fails on correct source.
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        seen = word in (out.stdout + out.stderr)
        print(f"{label:<52} {'seen' if seen else 'MISSED'}")
        return seen

    plants = [
        # The `or 0` answer, back where it started.
        ("a missing quantity read as nothing",
         "    if wanted is None:\n        return None, UNKNOWN_SAYS\n",
         "    wanted = 0 if wanted is None else wanted\n",
         "judged anyway"),
        # The unknown ones folded into the shortage, which is the figure an
        # owner acts on.
        ("the unjudgeable counted as a shortage",
         '        "cannot_supply": sum(1 for v in rows if v is False),',
         '        "cannot_supply": sum(1 for v in rows if v is not True),',
         "shortage invented"),
        # The sentence taken away, leaving a blank cell.
        ("the sentence that says what is missing",
         'UNKNOWN_SAYS = "This repeat does not say how many, so it cannot be checked " \\\n'
         '               "against the shelf."',
         'UNKNOWN_SAYS = ""',
         "no sentence saying so"),
    ]
    for label, find, put, word in plants:
        hurt = original.replace(find, put)
        if hurt == original:
            print(f"{label:<52} COULD NOT PLANT")
            ok = False
            continue
        io.open(JUDGE, "w", encoding="utf-8", newline="").write(hurt)
        try:
            ok = run(label, word) and ok
        finally:
            io.open(JUDGE, "w", encoding="utf-8", newline="").write(original)
    return 0 if ok else 1


if __name__ == "__main__":
    if "--plant" in sys.argv:
        raise SystemExit(plant())
    bad = faults()
    for line in bad:
        print(" - " + line)
    print("ok  a repeat with no quantity is said, not guessed at"
          if not bad else "")
    raise SystemExit(1 if bad else 0)
