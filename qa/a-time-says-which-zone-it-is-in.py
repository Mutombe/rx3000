# -*- coding: utf-8 -*-
"""A time that leaves this server says which zone it is in.

WHAT WAS WRONG, AND IT WAS EVERY TIME IN THE PRODUCT

Everything here is written with `datetime.utcnow()` and nothing records a
zone, so a sale rung up at 08:17 in Harare is stored as 06:17. That is
correct. Pydantic then serialised the naive value with no `Z` and no offset -
`"2026-12-16T06:17:00"` - and `new Date()` reads a string with no offset as
LOCAL time.

So the till showed 06:17 for a bag it had taken ninety seconds earlier, and
the cashier reported, rightly, that the times "are really incorrectly timed".
Two hours, on every screen, for as long as there have been screens.

Neither end was wrong on its own. The wire between them did not say which
zone it meant and both ends guessed, differently.

BOTH HALVES ARE HELD HERE, because either alone leaves it broken for
somebody. The server states the zone, for every client there will ever be.
The console supplies UTC where a timestamp still states nothing, which is
what fixes the screens today and what keeps dict-returning endpoints right -
those hand-build `.isoformat()` strings and never pass through a schema.

AND NEITHER MAY DOUBLE-CORRECT. A console that stamped UTC onto a string
already carrying `Z` would move every time two hours the other way, which is
the same bug with the sign flipped.

Run: python qa/a-time-says-which-zone-it-is-in.py [--plant]
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCHEMAS = ROOT / "backend" / "app" / "schemas.py"
API = ROOT / "frontend" / "src" / "api.ts"

sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")
os.environ["DATABASE_URL"] = "sqlite:///" + str(
    Path(tempfile.gettempdir()) / "a-time-zone.db").replace("\\", "/")
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")


def _read(path: Path) -> str:
    return path.open(encoding="utf-8", newline="").read()


def faults() -> list[str]:
    out: list[str] = []
    from app import schemas                                      # noqa: E402

    class Row(schemas.ORM):
        at: datetime
        name: str = ""

    said = Row(at=datetime(2026, 12, 16, 6, 17, 0), name="x").model_dump_json()
    if '"at":"2026-12-16T06:17:00Z"' not in said:
        out.append(f"a naive timestamp leaves without saying it is UTC: "
                   f"{said}. Every browser then reads it as local, which on "
                   f"this estate is two hours early on every screen.")
    if '"name":"x"' not in said:
        out.append(f"the serialiser has eaten a field that is not a date: "
                   f"{said}")

    aware = Row(at=datetime(2026, 12, 16, 6, 17, 0,
                            tzinfo=timezone.utc)).model_dump_json()
    if '"at":"2026-12-16T06:17:00Z"' not in aware:
        out.append(f"a timestamp that already states its zone was changed: "
                   f"{aware}")

    # AND THE OBJECT SURVIVES A PYTHON-MODE DUMP. Half this codebase reads
    # `model_dump()` and does arithmetic on the result.
    kept = Row(at=datetime(2026, 12, 16, 6, 17, 0)).model_dump()["at"]
    if not isinstance(kept, datetime):
        out.append(f"model_dump() no longer returns a datetime but a "
                   f"{type(kept).__name__}, so anything doing arithmetic on "
                   f"one is now broken")

    # ---- the console's half, read from the source --------------------
    api = _read(API)
    if "export function instant(" not in api:
        out.append("the console has no one place that turns a timestamp into "
                   "an instant, so every formatter guesses on its own and one "
                   "of them stays wrong")
        return out

    body = api.split("export function instant(")[1].split("\n}")[0]
    # THE Z IT APPENDS, NOT ANY Z. Looking for the letter passed while the
    # append had been removed, because the offset test beside it also
    # contains one - so the plant that broke this was missed.
    if "}Z`" not in body:
        out.append("the console does not supply UTC for a timestamp that "
                   "states no zone, so a dict-returning endpoint - which "
                   "never passes through a schema - still reads two hours "
                   "early")
    # The double-correction guard: it has to TEST for an existing offset.
    if not re.search(r"\[\+\-\]|\[\+-\]|Z\|", body):
        out.append("the console does not check for an offset that is already "
                   "there, so a timestamp carrying Z is corrected twice and "
                   "every time moves two hours the other way")
    # And a bare date must not become an instant.
    if "d{2}:" not in body and "\\d{2}:" not in body:
        out.append("the console does not require a time of day before it "
                   "supplies a zone, so a plain date - a date of birth - is "
                   "shifted into the day before")

    # EVERY FORMATTER GOES THROUGH IT. One left on `new Date(s)` is one
    # column of the product still two hours out.
    for name in ("fmtDate", "fmtWhen", "fmtDateTime", "whenWords"):
        where = api.split(f"export function {name}(")
        if len(where) < 2:
            out.append(f"`{name}` has gone, so this guard cannot tell whether "
                       f"it reads a timestamp correctly")
        elif "instant(s)" not in where[1].split("\n}")[0]:
            out.append(f"`{name}` does not read its timestamp as an instant, "
                       f"so whatever it prints is two hours early")
    return out


PLANTS = [
    (SCHEMAS, 'return value.replace(tzinfo=timezone.utc).isoformat().replace(',
     'return value.isoformat().replace(',
     "the server stops saying which zone it means",
     "without saying it is UTC"),
    (API, "return new Date(naive ? `${text.replace(\" \", \"T\")}Z` : text);",
     "return new Date(text);",
     "the console stops supplying UTC",
     "does not supply UTC"),
    (API, "&& !/(?:Z|[+-]\\d{2}:?\\d{2})$/.test(text);",
     ";",
     "the console corrects a timestamp that was already correct",
     "corrected twice"),
    (API, "  return safeFormat(instant(s), { year: \"numeric\", month: \"short\", day: \"numeric\" });",
     "  return safeFormat(new Date(s), { year: \"numeric\", month: \"short\", day: \"numeric\" });",
     "one formatter is left behind",
     "`fmtDate` does not read its timestamp as an instant"),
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
        print("PASS: a time leaves the server saying it is UTC, the console "
              "supplies UTC only where nothing was said, and every formatter "
              "goes through the one place that decides.")
    raise SystemExit(1 if problems else 0)
