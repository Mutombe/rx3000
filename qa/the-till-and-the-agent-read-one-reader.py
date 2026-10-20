# -*- coding: utf-8 -*-
"""The till and the agent read the same reader, and say the same things about it.

WHY THERE ARE TWO COPIES AT ALL

SecuGen's own Windows service owns the reader and offers it on loopback at
`https://localhost:8000/SGIFPCapture`. Two things in this product make that
call:

    device-agent/biometric.py   a Python program a pharmacy has to install
    frontend/src/reader.ts      the desktop shell, through reader.rs

The second exists because the first was never shipped by the installer. On a
real till the reader was plugged in, SecuGen's service was running, their own
demo page scanned a finger, and RX5000 reported no reader - the missing piece
was ours. The agent path stays, because a browser tab in development has no
shell to ask.

So the same contract is implemented twice, and the sentences a counter reads
when a scan fails are written twice. Two copies of a table drift the first time
either of them is edited, and the drift is invisible: the till keeps working,
and one of the two paths quietly starts saying "SecuGen code 55" where the
other says "No fingerprint reader is plugged into this till."

WHAT IS COMPARED

Every error number, every sentence against it, the template formats, and the
quality floor below which a print is refused here rather than sent and rejected
weeks later by the funder. Nothing is compared by eye: both tables are parsed
out of their own source files.

    Run: python qa/the-till-and-the-agent-read-one-reader.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AGENT = ROOT / "device-agent" / "biometric.py"
TILL = ROOT / "frontend" / "src" / "reader.ts"

passed = failed = 0


def check(what: str, ok: bool, detail: str = "") -> None:
    global passed, failed
    if ok:
        passed += 1
        print(f"  ok    {what}")
    else:
        failed += 1
        print(f"  FAIL  {what}")
        if detail:
            print(f"        {detail}")


def block(source: str, name: str, opener: str, closer: str) -> str:
    """The text between `name = <opener>` and its matching `<closer>`."""
    start = source.index(name)
    start = source.index(opener, start)
    depth = 0
    for i in range(start, len(source)):
        if source[i] == opener:
            depth += 1
        elif source[i] == closer:
            depth -= 1
            if depth == 0:
                return source[start + 1:i]
    raise AssertionError(f"{name} is not closed")


def sentences(text: str) -> dict[int, str]:
    """`54: "No finger was presented..."` in either language, as a dict."""
    out: dict[int, str] = {}
    for code, quote in re.findall(r'(\d+)\s*:\s*"((?:[^"\\]|\\.)*)"', text):
        out[int(code)] = quote.replace('\\"', '"')
    return out


def formats(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    # The keys are quoted in Python and bare in TypeScript; the mapping they
    # describe is the thing being compared, not how each language spells it.
    for key, value in re.findall(r'"?([A-Za-z0-9]+)"?\s*:\s*"([^"]+)"', text):
        out[key] = value
    return out


agent_src = AGENT.read_text(encoding="utf-8")
till_src = TILL.read_text(encoding="utf-8")

print("\nThe error table is one table\n")

agent_says = sentences(block(agent_src, "    SAYS = {", "{", "}"))
till_says = sentences(block(till_src, "const SAYS: Record<number, string> = {",
                            "{", "}"))

check("the agent's table was found", len(agent_says) > 15,
      f"parsed {len(agent_says)} codes out of {AGENT.name}")
check("the till's table was found", len(till_says) > 15,
      f"parsed {len(till_says)} codes out of {TILL.name}")

only_agent = sorted(set(agent_says) - set(till_says))
only_till = sorted(set(till_says) - set(agent_says))
check("both paths know the same error numbers",
      not only_agent and not only_till,
      f"only the agent explains {only_agent}; only the till explains {only_till}")

differ = [code for code in sorted(set(agent_says) & set(till_says))
          if agent_says[code] != till_says[code]]
check("and say the same sentence for each one", not differ,
      "; ".join(f"{c}: agent {agent_says[c]!r} vs till {till_says[c]!r}"
                for c in differ[:3]))

# The three a counter cannot act on without being told the actual fault, which
# is the whole reason the table is translated rather than passed through.
for code, must in ((55, "plugged"), (10003, "expired"), (54, "No finger")):
    check(f"code {code} is still an instruction, not a number",
          must.lower() in till_says.get(code, "").lower(),
          f"the till says {till_says.get(code)!r}")

print("\nThe template format is one vocabulary\n")

agent_std = formats(block(agent_src, "    STANDARDS = {", "{", "}"))
till_std = formats(block(till_src, "const STANDARDS: Record<string, string> = {",
                         "{", "}"))
check("both paths map SecuGen's format names to NH263's the same way",
      agent_std == till_std, f"agent {agent_std} vs till {till_std}")
check("and ISO is still the one NH263's own sample carries",
      till_std.get("ISO") == "ISO_19794_2", str(till_std))

print("\nThe quality floor is one number\n")

agent_floor = re.search(r'MIN_QUALITY\s*=\s*int\(os\.getenv\(\s*'
                        r'"BIOMETRIC_MIN_QUALITY",\s*"(\d+)"', agent_src)
till_floor = re.search(r'export const MIN_QUALITY\s*=\s*(\d+)', till_src)
check("the agent states a default floor", bool(agent_floor))
check("the till states one too", bool(till_floor))
check("and they are the same floor",
      bool(agent_floor and till_floor
           and agent_floor.group(1) == till_floor.group(1)),
      f"agent {agent_floor and agent_floor.group(1)} vs "
      f"till {till_floor and till_floor.group(1)}")

print("\nA poor print is refused without its template, on both paths\n")

# The dangerous shape is a scan below the floor that still carries a template:
# it becomes sendable by accident, and the funder rejects the claim weeks later.
check("the till withholds the template below the floor",
      "quality >= MIN_QUALITY ? template : undefined" in till_src)
# Run, not read: the driver is imported and asked for a poor scan, because the
# loose version of this check read "if quality < MIN_QUALITY" near the word
# `template` and passed while the driver was still returning one - the agent's
# HTTP layer stripped it, so only a caller that is not the agent could tell.
sys.path.insert(0, str(ROOT / "device-agent"))
import biometric                                             # noqa: E402

poor = biometric.SecuGenReader()._outcome(
    {"ErrorCode": 0, "TemplateBase64": "Rk1SACAyMAAA", "ImageQuality": 31},
    "right_index")
good = biometric.SecuGenReader()._outcome(
    {"ErrorCode": 0, "TemplateBase64": "Rk1SACAyMAAA", "ImageQuality": 84},
    "right_index")
check("and the agent, asked for one, refuses it the same way",
      poor.get("captured") is False and poor.get("retake") is True
      and "template" not in poor, str(sorted(poor)))
check("while a good print is a capture on both paths",
      good.get("captured") is True and good.get("template"))
check("and both report the score a funder quotes back",
      poor.get("quality") == 31 and good.get("quality") == 84)

print("\nNothing on either path keeps a print\n")

check("the till's facade has no storage for a template",
      not re.search(r"(writeStored|localStorage)[^\n]*template", till_src, re.I))
check("and writes none of its settings into the pharmacy's data",
      "reader_url" in till_src and "/api/" not in till_src)

print(f"\n  {passed} passed, {failed} failed")
if failed:
    print("\nThe two paths to the reader no longer agree. A counter is being "
          "told different things about the same fault depending on whether it "
          "is running the app or a browser tab.")
    sys.exit(1)
print("\nThe installed till and the device agent read the one reader, explain "
      "every refusal in the same words, and neither keeps a print.")
sys.exit(0)
