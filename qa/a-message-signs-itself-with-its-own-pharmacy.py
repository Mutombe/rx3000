# -*- coding: utf-8 -*-
"""A patient hears from the pharmacy that is writing to them.

"Messages that are sent through the patients adherence page should be pharmacy
scoped. right now even in care xpress its saying RX5000 Pharmacy Central."

`pharmacy_identity`'s own docstring already records this bug for labels:
"every label printed by every tenant said RX5000 Pharmacy... CareXpress
printed another company's name on their own boxes." The labels and the
receipts were converted. The MESSAGES were not, and the shape of what was
left behind is worth keeping in mind - `scheduler.py` sets the tenant per
pharmacy, explains why at length, and then signed every message with one
environment variable.

MEASURED on production, after:

    pharmacy  1  RX5000 Pharmacy Central
    pharmacy  2  Mbare Community Pharmacy
    pharmacy  5  Care Xpress Pharmacies
    pharmacy  6  RX5000 Demo

and `settings.PHARMACY_NAME` is 'RX5000 Pharmacy', which is what all eight
said before.

The rule: anything a PATIENT or a CUSTOMER reads takes the name from the
tenant in force. The environment is the fallback for a desktop install
serving one shop, which is the only case those variables were right for.

    python -E qa/a-message-signs-itself-with-its-own-pharmacy.py
    python -E qa/a-message-signs-itself-with-its-own-pharmacy.py --plant
"""
import os
import re
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "backend" / "app"

#: Every file that composes something a patient or a customer reads. A new one
#: added here without a thought is the whole way this happened.
OUTWARD = {
    "services/scheduler.py": "the repeat, auto-refill and birthday messages",
    "routers/marketing_router.py": "a campaign's {pharmacy} token",
    "routers/accounts_router.py": "the account statement",
}

#: Where the environment is still the right answer. Each of these describes
#: the INSTALLATION rather than a tenant, so there is no pharmacy to ask:
#:
#:   station.py         the licence this copy runs under, and a diagnostics
#:                      payload about this machine. "Which pharmacy is in
#:                      force" is not a question either one is asking
#:   main.py            the health probe, which answers before any tenant
#:   ai_service.py      an internal snapshot, read by staff, never sent out
#:   config.py          where the variable is declared
#:   pharmacy_identity  the fallback itself
ALLOWED = {
    "main.py", "services/pharmacy_identity.py", "services/ai_service.py",
    "config.py", "services/station.py",
}

#: A LOOKUP WITH THE ENVIRONMENT BEHIND IT is the correct shape, and the one
#: the claim copy already had:
#:
#:     pharmacy=(pharmacy.name if pharmacy else settings.PHARMACY_NAME)
#:
#: The first draft of this guard demanded the literal word `pharmacy_identity`
#: within eight lines, and so called both claim-copy sites faults. They are
#: not: they ask the tenant first and fall back only when there is none. What
#: is a fault is reaching for the environment with nothing asked at all.
FALLBACK = re.compile(r"\bif\s+\w+\s+else\s+settings\.PHARMACY_NAME")

findings: list[str] = []


def report(ok: bool, said: str) -> None:
    print(f"  {'ok  ' if ok else 'FAIL'}  {said}")
    if not ok:
        findings.append(said)


def sweep() -> None:
    print("A message signs itself with the pharmacy sending it")

    # ---- 1. the helper exists, and falls back rather than failing -------
    ident = (APP / "services/pharmacy_identity.py").read_text(
        encoding="utf-8", errors="replace")
    report("def name_of(" in ident, "pharmacy_identity.name_of exists")
    got = re.search(r"def name_of\(.*?\n(.*?)\n\n\ndef ", ident, re.S)
    report(got is not None and "settings.PHARMACY_NAME" in got.group(1),
           "and falls back to the environment for a single-tenant install")
    # AND ACTUALLY ASKS. Having a fallback is not the same as having a
    # lookup: a `name_of` that returned the environment unconditionally would
    # satisfy every other check in this file - every caller would still be
    # calling the right function, and every message would still be wrong.
    # A plant caught that; reading the checks did not.
    report(got is not None and re.search(r"\bof\(db\)", got.group(1))
           is not None,
           "and reads the pharmacy in force before falling back")

    # ---- 2. the outward-facing files use it ----------------------------
    for rel, what in OUTWARD.items():
        text = (APP / rel).read_text(encoding="utf-8", errors="replace")
        report("pharmacy_identity" in text, f"{what} knows about the tenant")
        report("settings.PHARMACY_NAME" not in text,
               f"{what} does not reach for the environment")

    # ---- 3. nowhere else quietly grew one ------------------------------
    stray = []
    for path in sorted(APP.rglob("*.py")):
        rel = path.relative_to(APP).as_posix()
        if rel in ALLOWED or "__pycache__" in rel:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for n, line in enumerate(text.splitlines(), 1):
            if "settings.PHARMACY_NAME" not in line:
                continue
            # A fallback BEHIND a real lookup is the correct shape,
            # whether that lookup is pharmacy_identity or a Pharmacy
            # row fetched by hand a line earlier.
            window = "\n".join(text.splitlines()[max(0, n - 8):n + 2])
            if "pharmacy_identity" in window or FALLBACK.search(window):
                continue
            stray.append(f"{rel}:{n}")
    report(not stray,
           "no outward text takes the pharmacy name from the environment"
           + (f" - {', '.join(stray[:4])}" if stray else ""))


PLANTS = [
    (APP / "services/scheduler.py",
     "            shop_name = pharmacy_identity.name_of(db)",
     "            shop_name = settings.PHARMACY_NAME",
     "every tenant's repeats are signed by one pharmacy again"),
    (APP / "services/scheduler.py",
     '                    f"from all of us at {pharmacy_identity.name_of(db)}."',
     '                    f"from all of us at {settings.PHARMACY_NAME}."',
     "the birthday message goes back to the environment"),
    (APP / "routers/marketing_router.py",
     '                .replace("{pharmacy}", pharmacy_identity.name_of(db)))',
     '                .replace("{pharmacy}", settings.PHARMACY_NAME))',
     "a campaign tells every tenant's customers the same name"),
    (APP / "services/pharmacy_identity.py",
     '    return (of(db).get("name") or "").strip() or settings.PHARMACY_NAME',
     '    return settings.PHARMACY_NAME',
     "the helper itself stops reading the tenant"),
]


def plant() -> int:
    bad = 0
    for path, anchor, broken, says in PLANTS:
        original = path.read_bytes()
        text = original.decode("utf-8").replace("\r\n", "\n")
        if text.count(anchor) != 1:
            print(f"  PLANT   {says}: source moved, cannot plant")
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
        print(f"  {'bites ' if caught else 'MISSED'}  {says}")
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
