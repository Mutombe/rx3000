# -*- coding: utf-8 -*-
"""A schedule reaches a person as the code this country writes.

`schedules.ts` exists only to end one bug, and says so in its own opening
comment: a register printed for an inspector in Harare said "S5" where the
law, the box and the inspector all say PP10. `SchedulePolicy.code` has carried
that warning since it was written - "callers must display `code`, never
`schedule`".

The badges were fixed. The copies somebody HANDS OVER were not.

  Register.tsx            the controlled register's export - the one an
                          inspector asks for by date range - wrote the raw
                          ordinal 5 and 6 into the spreadsheet
  DispensingHistory.tsx   the same, on the dispensing history export
  NewPriceRule.tsx        a hint built with a literal S{n}

All three sat beside code that had already been corrected, which is why none
of them was noticed: the screen said PP10 while the file saved from that same
screen said 5. A fix that covers the screen and not the artefact fixes nobody.

So this guard does not check badges. It checks the places a schedule LEAVES
the application - an export column, a printed row, a sentence - and fails on a
raw ordinal or an `S{n}` literal in any of them.

    python -E qa/a-schedule-is-shown-as-its-own-code.py
    python -E qa/a-schedule-is-shown-as-its-own-code.py --plant
"""
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "frontend" / "src"

findings: list[str] = []


def report(ok: bool, said: str) -> None:
    print(f"  {'ok  ' if ok else 'FAIL'}  {said}")
    if not ok:
        findings.append(said)


#: A value handed out: an export column, or a printed row's schedule field.
#
#: Deliberately NOT a bare `schedule:` - that is how the ordinal is CARRIED,
#: and it has to be. `offline/catalogue.ts` caches the row, `NewMedicine.tsx`
#: posts it to the API and `Dispense.tsx` passes it to a function; all three
#: are correct, and an earlier draft of this guard called all three a fault,
#: which would have taught the next person to read a red line here as noise.
#: `sched` and `schedule_code` are the names a RENDERED field goes by.
HANDED_OUT = re.compile(
    r"""(?:
          value:\s*\([^)]*\)\s*=>\s*(?P<col>[A-Za-z_$][\w$]*)\.schedule\b
        | ^\s*(?:sched|schedule_code)\s*:\s*
          (?P<row>[A-Za-z_$][\w$]*)\.schedule\b
        )""",
    re.M | re.X)

#: The South African label, built by hand.
#:
#: ANYWHERE IN A TEMPLATE LITERAL, not only against the opening backtick. The
#: first version of this anchored on the backtick and walked straight past
#: ` \u00b7 S${h.schedule}` in the Mix dialog's ingredient picker - a
#: separator in front of the S was the whole of the disguise.
LITERAL = re.compile(r"\bS\$\{[^}]*schedule|\"S\"\s*\+\s*\w*schedule",
                     re.I)

#: The one place the fallback belongs, because it IS the fallback.
ALLOWED = {"schedules.ts"}
#: These two read a code the server already sent, with the old literal only as
#: a fallback for a payload that lacks it. Checked separately below.
FALLBACK_OK = {"labelPdf.ts", "print.ts"}


def sweep() -> None:
    print("A schedule leaves the application as its own code")
    raw: list[str] = []
    literal: list[str] = []
    for path in sorted(SRC.rglob("*.ts")) + sorted(SRC.rglob("*.tsx")):
        if path.name in ALLOWED:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        where = path.relative_to(SRC).as_posix()
        for got in HANDED_OUT.finditer(text):
            line = text[:got.start()].count("\n") + 1
            raw.append(f"{where}:{line}")
        if path.name in FALLBACK_OK:
            continue
        for got in LITERAL.finditer(text):
            line = text[:got.start()].count("\n") + 1
            literal.append(f"{where}:{line}")

    report(not raw,
           "no export or printed row hands out the raw ordinal"
           + (f" - found at {', '.join(raw[:6])}" if raw else ""))
    report(not literal,
           "no S{n} literal is built outside the fallback"
           + (f" - found at {', '.join(literal[:6])}" if literal else ""))

    # The two files that legitimately fall back must still PREFER the code.
    for name in sorted(FALLBACK_OK):
        hit = next(SRC.rglob(name), None)
        if hit is None:
            report(False, f"{name} has moved; this guard cannot see it")
            continue
        text = hit.read_text(encoding="utf-8", errors="replace")
        report("schedule_code" in text,
               f"{name} prefers the code the server sent")

    # And the server must actually send one, or that fallback is the only path.
    router = ROOT / "backend" / "app" / "routers" / "prescriptions_router.py"
    text = router.read_text(encoding="utf-8", errors="replace")
    report("schedule_code=schedule_policy.policy_for(" in text,
           "the label payload carries the code from the jurisdiction pack")


PLANTS = [
    ("frontend/src/pages/Register.tsx",
     "{ header: \"Schedule\", value: (e) => scheduleCode(e.schedule) },",
     "{ header: \"Schedule\", value: (e) => e.schedule },",
     "the register export goes back to the raw ordinal"),
    ("frontend/src/pages/DispensingHistory.tsx",
     "{ header: \"Schedule\", value: (r) => scheduleCode(r.schedule) },",
     "{ header: \"Schedule\", value: (r) => r.schedule },",
     "the dispensing history export goes back to the raw ordinal"),
    ("frontend/src/components/NewPriceRule.tsx",
     "? `${scheduleCode(p.schedule)}: priced from the single exit price "
     "and the `",
     "? `S${p.schedule}: priced from the single exit price and the `",
     "the price-rule hint goes back to a hand-built S{n}"),
    ("frontend/src/components/MixAtTheCounter.tsx",
     "{h.schedule ? ` \u00b7 ${sched(h.schedule)}` : \"\"}",
     "{h.schedule ? ` \u00b7 S${h.schedule}` : \"\"}",
     "an S{n} literal hides behind a separator"),
    ("backend/app/routers/prescriptions_router.py",
     "schedule_code=schedule_policy.policy_for(product.schedule).code,",
     "schedule_code=\"\",",
     "the label payload stops carrying the code"),
]


def plant() -> int:
    """Each plant runs the sweep in a FRESH process.

    Per `a-plant-needs-a-fresh-process`: this process has already read these
    files, and a re-check in the same one can read a cached copy and pass on
    source that is no longer there. `PYTHONDONTWRITEBYTECODE=1` as well, per
    `a-plant-must-not-write-bytecode` - a planted module cached to disk
    outlives the restore and fails the next honest run.
    """
    bad = 0
    for rel, anchor, broken, says in PLANTS:
        path = ROOT / rel
        original = path.read_bytes()
        # Normalised for CRLF: a plant anchor written with \n does not match a
        # file saved with \r\n, and the plant then silently never applies.
        text = original.decode("utf-8").replace("\r\n", "\n")
        if text.count(anchor) != 1:
            print(f"  PLANT  {says}: the source has moved, cannot plant")
            bad += 1
            continue
        path.write_text(text.replace(anchor, broken, 1), encoding="utf-8")
        try:
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            done = subprocess.run(
                [sys.executable, "-E", str(Path(__file__).resolve())],
                capture_output=True, text=True, env=env, cwd=str(ROOT))
            caught = done.returncode != 0
        finally:
            path.write_bytes(original)
        print(f"  {'bites' if caught else 'MISSED'}  {says}")
        if not caught:
            bad += 1
    return bad


if __name__ == "__main__":
    if "--plant" in sys.argv:
        print("Planting each fault and checking the guard bites")
        raise SystemExit(1 if plant() else 0)
    sweep()
    if findings:
        print(f"\n{len(findings)} finding(s)")
        raise SystemExit(1)
    print("\nclean")
