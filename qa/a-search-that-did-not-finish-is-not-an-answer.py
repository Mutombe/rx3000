"""A partial roster says it is partial, and Add never calls it a verdict.

THE REPORT THIS COMES FROM

    "sometimes we are trying by searching the medical aid using the number
    and we select the the medical aid name and the members are listed and yet
    even when we add that member, through its add button and save, it fails
    with 'no beneficiary matched, but found {x}' and that {x} is the member
    we have been just adding"

MEASURED, NOT GUESSED. The same real card, searched twice against NH263's
production service minutes apart, answered "nobody named" and then "2 found";
another answered "3 found" and then "4 found"; in the browser one answered
with one person and then with the whole family of five.

WHY. The dependant-code sweep is bounded by a twelve-second budget, checked
between calls, and a refusal from their platform costs 2.6-2.8s. How many
codes get asked therefore depends on how fast they are answering that minute.
A sweep that stops early reports the people it DID find - and said nothing
about the ones it never asked about.

Two faults, and both are fixed here.

1.  THE FUND WAS DISCOVERED ONCE PER DEPENDANT CODE. `look_up` skips
    discovery when the member it is handed already carries a fund, and the
    sweep builds a FRESH stand-in for every code, so that gate never fired.
    Survivable while discovery was one call; not once discovery names every
    fund of an administrator and First Mutual has thirteen. A six-code sweep
    became up to seventy-eight enquiries inside a twelve-second budget. The
    fund is a fact about the MEMBERSHIP, so the first code that learns it now
    tells the rest.

2.  A PARTIAL LIST LOOKED COMPLETE. There was a sentence for an unfinished
    search and it was reachable only when the search had found NOBODY. The
    dangerous case is the other one. It is now attached to whatever sentence
    was built, on every path, and the Add button tells "we never finished
    asking" (503, try again) apart from "they were asked and said nobody"
    (400, a real verdict).

    python -E qa/a-search-that-did-not-finish-is-not-an-answer.py
    python -E qa/a-search-that-did-not-finish-is-not-an-answer.py --plant
"""
import io
import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

IDENT = ROOT / "backend" / "app" / "services" / "member_identify.py"
ADD = ROOT / "backend" / "app" / "routers" / "patients_router.py"


def _read(p: pathlib.Path) -> str:
    return io.open(p, encoding="utf-8", newline="").read()


def faults() -> list[str]:
    said: list[str] = []

    # ---- 1. A PARTIAL LIST SAYS SO, WHATEVER SENTENCE IT CAME FROM ------
    from app.services.member_identify import _still_asking

    whole = _still_asking("Two people are on this card.", True,
                          [{"code": "01"}, {"code": "02"}])
    if "not finished" in whole:
        said.append(
            "A COMPLETE search is being described as unfinished, which "
            "teaches a counter to ignore the warning on the ones that are.")

    partial = _still_asking("Two people are on this card.", False,
                            [{"code": "01"}, {"code": "02"}])
    if "not finished" not in partial:
        said.append(
            "A search that found people and ran out of budget describes them "
            "as though they were the family. The counter reads a complete "
            "list, the person they want is not on it, and Add then refuses "
            "somebody the funder holds - which is the report this came from.")
    if "Search again" not in partial:
        said.append(
            "The partial answer does not say what to do about it. 'There may "
            "be more' without 'search again' is a dead end at a counter.")

    # ---- 2. THE FUND IS LEARNED ONCE, NOT ONCE PER CODE -----------------
    ident = _read(IDENT)
    if "funder_fund_code=fund_so_far" not in ident:
        said.append(
            "The sweep builds a member with no fund for every dependant "
            "code, so fund discovery runs again for each one. On a "
            "thirteen-fund administrator a six-code sweep is seventy-eight "
            "enquiries inside a twelve-second budget, and the budget is what "
            "decides how much of the family gets found.")
    if "nonlocal fund_so_far" not in ident:
        said.append(
            "Nothing carries the fund from the code that learned it to the "
            "codes after it, so learning it once saves nothing.")

    # ---- 3. ADD TELLS 'NOT ASKED' FROM 'NOBODY' -------------------------
    add = _read(ADD)
    if 'if not said.get("complete", True):' not in add:
        said.append(
            "The Add button treats an unfinished search as a verdict on the "
            "person. It refuses a member whose cover is live, with a "
            "sentence about the funder having nobody, moments after the "
            "search named them.")
    if "status_code=503" not in add:
        said.append(
            "An unfinished search is refused with the same status as a real "
            "refusal, so nothing downstream can tell a counter to try again "
            "rather than to re-read the card.")
    return said


PLANTS = [
    (IDENT, "    if complete or not found:", "    if True:",
     "a partial list described as the family", "ran out of budget"),
    (IDENT, "                funder_fund_code=fund_so_far,", "",
     "the fund rediscovered for every code", "runs again for each one"),
    (ADD, 'if not said.get("complete", True):', "if False:",
     "Add calling an unfinished search a verdict", "verdict on the"),
]


def plant() -> int:
    bad = 0
    for path, find, hurt_with, label, must_say in PLANTS:
        original = _read(path)
        if original.count(find) != 1:
            print(f"{label:<44} COULD NOT PLANT")
            bad += 1
            continue
        io.open(path, "w", encoding="utf-8", newline="").write(
            original.replace(find, hurt_with))
        try:
            out = subprocess.run(
                [sys.executable, "-E", str(pathlib.Path(__file__).resolve())],
                capture_output=True, text=True, cwd=str(ROOT),
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
            seen = must_say in (out.stdout + out.stderr)
            print(f"{label:<44} {'seen' if seen else 'MISSED'}")
            bad += 0 if seen else 1
        finally:
            io.open(path, "w", encoding="utf-8", newline="").write(original)
    return 1 if bad else 0


if __name__ == "__main__":
    if "--plant" in sys.argv:
        raise SystemExit(plant())
    found = faults()
    for line in found:
        print(" - " + line)
    if not found:
        print("ok  a search that did not finish says so, and Add treats it as "
              "a retry rather than a verdict")
    raise SystemExit(1 if found else 0)
