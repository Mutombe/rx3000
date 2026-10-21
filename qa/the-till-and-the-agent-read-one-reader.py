# -*- coding: utf-8 -*-
"""The till and the agent read the same reader, and say the same things about it.

WHY THERE ARE TWO COPIES AT ALL

SecuGen's own Windows service owns the reader and offers it on loopback as
`SGIFPCapture` - on 8443 in the build they ship today, on 8000 in older ones.
Two things in this product make that call:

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

Every error number, every sentence against it, the template formats, the ports
their service is looked for on, and the quality floor below which a print is
refused here rather than sent and rejected weeks later by the funder. Nothing
is compared by eye: both tables are parsed out of their own source files.

AND THE TWO THINGS THE SERVICE ITSELF INSISTS ON

A port that is actually theirs, and an `Origin` header - no origin, ErrorCode
10004, and the sensor is never touched. Both were got wrong once, on both
paths at once, and neither is visible in a unit test: a till reported that
SecuGen's service was not running while their own demo page scanned a finger
on the same machine a second earlier.

    Run: python qa/the-till-and-the-agent-read-one-reader.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AGENT = ROOT / "device-agent" / "biometric.py"
TILL = ROOT / "frontend" / "src" / "reader.ts"
# The shell's own half of the till path: it makes the request, so it is the one
# that has to carry the header their service refuses a call without.
SHELL = ROOT / "desktop" / "src-tauri" / "src" / "reader.rs"
# A support call's first question, and it asks the service the same way.
SETUP = ROOT / "device-agent" / "setup-till.ps1"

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

print("\nThey look for the service in the same places\n")

def ports(text: str) -> list[str]:
    return re.findall(r'"(https?://localhost:\d+)"', text)


agent_ports = ports(block(agent_src, "    PORTS = (", "(", ")"))
till_ports = ports(block(till_src, "const PORTS = [", "[", "]"))
check("both paths try the same ports in the same order",
      agent_ports == till_ports and len(till_ports) > 1,
      f"agent {agent_ports} vs till {till_ports}")
check("8443 is tried, which is what the service they ship today binds",
      "https://localhost:8443" in till_ports, str(till_ports))
check("and 8000 too, which their manual calls the default",
      any(p.endswith(":8000") for p in till_ports), str(till_ports))

shell_src = SHELL.read_text(encoding="utf-8")
setup_src = SETUP.read_text(encoding="utf-8")
check("the till's setup script tries 8443 as well",
      "https://localhost:8443" in setup_src)

# AND THEY ASK THE MACHINE BEFORE THEY GUESS. SecuGen register no Windows
# service: their installer writes "sgibiosrv.exe -s -p:8443" into the Run key,
# so the port is stated on the machine. A list of known ports is the fallback,
# not the answer - a service somebody moved is found without anybody being
# told to configure anything.
for name, src in (("the shell", shell_src), ("the agent", agent_src),
                  ("the setup script", setup_src)):
    check(f"{name} reads the port out of SecuGen's Run entry",
          "CurrentVersion\\Run" in src and "-p:" in src)
check("and the page asks the shell for it", "secugen_port" in till_src)

print("\nEvery one of them sends an origin, because the service refuses a call "
      "without one\n")

# ErrorCode 10004: "WebAPI may not have received the origin header from the
# browser". A request without it is refused before the sensor is read, so this
# is not a nicety - it is the difference between a reader and no reader.
for name, src in (("the shell", shell_src), ("the agent", agent_src),
                  ("the setup script", setup_src)):
    check(f"{name} sends an Origin header",
          re.search(r'"Origin"\s*[:=]|Origin: https', src) is not None)
check("and both paths explain 10004 rather than printing the number",
      "origin" in till_says.get(10004, "").lower()
      and till_says.get(10004) == agent_says.get(10004),
      f"the till says {till_says.get(10004)!r}")

print("\nAnd they say the same thing when the service is not there at all\n")

for name, src in (("the till", till_src), ("the agent", agent_src)):
    check(f"{name} names the ports it tried",
          "Nothing answered on this till at" in src)
    check(f"{name} says which program is missing", "SgiBioSrv" in src)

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
