# -*- coding: utf-8 -*-
"""A beneficiary on the roster says what the funder said about them.

WHAT THIS LOOKED LIKE AT A COUNTER

Asked for a membership, the funder names the family. The principal is asked
about and comes back ACTIVE; the others come off the policy list the reply
volunteered. The screen drew:

    Rudo Chari   01 . active
    Farai Moyo    02
    Tendai Moyo   03

and was reported as "their lookup is failing ... only the main member is the
one I'm adding successfully". Nothing had failed. Two things were being said
badly:

  * A POLICY LINE WAS NOT ASKED ABOUT, and a row drew NOTHING where it had
    no standing - which looks exactly like a row whose lookup came back
    empty. `never-a-dash-for-missing-data`: say which kind of nothing it is.

  * AND WHERE THE FUNDER DID ANSWER, IT ANSWERED IN SHORTHAND. Their 2.5
    sends one character, and the roster was the one reader in this codebase
    that did not put it through `STANDING` - so a direct lookup of 03 told
    the dispenser "03 Tendai Moyo . T" when what the funder had said was
    TERMINATED. The one place a counter meets a dependant was the one place
    the answer was in the funder's own letters.

Run: python qa/a-dependant-says-what-the-funder-said.py [--plant]
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MEMBER = ROOT / "backend" / "app" / "services" / "nexus_member.py"
CARD = ROOT / "frontend" / "src" / "components" / "WhoHoldsThisCard.tsx"

sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")
os.environ["DATABASE_URL"] = "sqlite:///" + str(
    Path(tempfile.gettempdir()) / "a-dependant-says.db").replace("\\", "/")
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")


def _read(path: Path) -> str:
    return path.open(encoding="utf-8", newline="").read()


def faults() -> list[str]:
    out: list[str] = []
    from app.services.nexus_member import STANDING, _standing_word  # noqa: E402

    # EVERY LETTER THEIR SPECIFICATION SENDS, AS A WORD.
    for code, want in (("T", "TERMINATED"), ("A", "ACTIVE"),
                       ("L", "LAPSED"), ("S", "SUSPENDED")):
        got = _standing_word(code)
        if got != want:
            out.append(f"the funder's {code!r} reaches the screen as {got!r} "
                       f"rather than {want!r}, so a dispenser reads their "
                       f"shorthand and takes it for a failed lookup")
    if _standing_word("t") != "TERMINATED":
        out.append("the letter is read case-sensitively, so a lowercase "
                   "status falls through as itself")
    # NOTHING IS NOTHING. A blank must not become a word, or "not asked"
    # becomes a claim about a subscription nobody checked.
    if _standing_word("") != "" or _standing_word(None) != "":
        out.append("an absent status is given a word, so a beneficiary "
                   "nobody asked about is reported as though somebody had")
    # AND AN UNKNOWN LETTER IS STILL THEIR ANSWER.
    if _standing_word("X") != "X":
        out.append("a status code this table has not met is blanked rather "
                   "than passed through, which says nobody asked when "
                   "somebody did")
    if "T" not in STANDING:
        out.append("the standing table no longer holds their letters at all")

    # THE ROSTER GOES THROUGH IT.
    member = _read(MEMBER)
    if '"status": _standing_word(d.get("status"))' not in member:
        out.append("the roster of dependants keeps the funder's raw letter, "
                   "so the one list a counter picks a person from is the one "
                   "place their shorthand reaches a screen")

    # AND THE SCREEN SAYS WHICH KIND OF NOTHING IT HAS.
    card = _read(CARD)
    if "not asked yet" not in card:
        out.append("a beneficiary the sweep never asked about is drawn with "
                   "nothing beside them, which is indistinguishable from one "
                   "whose lookup came back empty - and was read as a failing "
                   "lookup")
    return out


PLANTS = [
    (MEMBER, '"status": _standing_word(d.get("status"))',
     '"status": str(d.get("status") or "").strip()',
     "the roster keeps the funder's raw letter",
     "keeps the funder's raw letter"),
    (MEMBER, "    said = STANDING.get(code.upper())",
     "    said = STANDING.get(code)",
     "the letter is matched case-sensitively",
     "case-sensitively"),
    (MEMBER, '''    if not code:
        return ""''',
     '''    if not code:
        return "ACTIVE"''',
     "a beneficiary nobody asked about is reported as active",
     "given a word"),
    (MEMBER, "    return said[0] if said else code",
     '    return said[0] if said else ""',
     "an unknown letter is blanked",
     "blanked rather than passed through"),
    (CARD, "                    {\" \"}· not asked yet", "",
     "the screen stops saying which kind of nothing it has",
     "indistinguishable from one"),
]


def plant() -> int:
    bad = 0
    for path, find, hurt_with, label, must_say in PLANTS:
        original = _read(path)
        needle, hurt = find, hurt_with
        if needle not in original and "\r\n" in original:
            needle, hurt = needle.replace("\n", "\r\n"), hurt.replace("\n", "\r\n")
        if needle not in original:
            print(f"  CANNOT PLANT {label}: the source has moved on")
            bad += 1
            continue
        try:
            path.open("w", encoding="utf-8", newline="").write(
                original.replace(needle, hurt, 1))
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            done = subprocess.run([sys.executable, "-E", str(Path(__file__))],
                                  capture_output=True, text=True, env=env)
            said = done.stdout + done.stderr
            if done.returncode == 0:
                print(f"  MISSED  {label}")
                bad += 1
            elif must_say not in said:
                print(f"  CAUGHT BUT SAID THE WRONG THING  {label}")
                bad += 1
            else:
                print(f"  seen    {label}")
        finally:
            path.open("w", encoding="utf-8", newline="").write(original)
    return bad


if __name__ == "__main__":
    if "--plant" in sys.argv:
        print("planting the mistakes this guard exists to catch:")
        missed = plant()
        print(f"\n{len(PLANTS) - missed}/{len(PLANTS)} plants seen")
        raise SystemExit(1 if missed else 0)
    problems = faults()
    for p in problems:
        print(f"FAIL: {p}")
    if not problems:
        print("PASS: a beneficiary says what the funder said about them, in "
              "words, and says so when nobody asked.")
    raise SystemExit(1 if problems else 0)
