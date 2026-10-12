"""The rotation interval and the grace window stay in a workable relationship.

    python qa/a-pairing-code-does-not-go-stale-while-it-is-watched.py

WHAT CAN GO WRONG HERE WITHOUT ANYTHING LOOKING WRONG

The pairing code on an open panel is replaced every `ROLL_SECONDS`. The code
it replaced goes on being claimable for `GRACE_SECONDS`. Those two numbers
live in different languages — the interval is a timer in `ScannerChip.tsx`,
the window is a column deadline in `services/scanner_link.py` — and nothing
makes them agree.

If the grace is ever SHORTER than the interval, there are moments with exactly
one live code and moments with none that is old enough to have been read, and
pairing becomes intermittent. Intermittent is the worst failure this feature
can have: it is the first thing a new user is asked to do, it works when they
try it in front of a colleague, and it fails in front of a customer.

The gap it protects is not a network round trip. A camera reads the symbol,
then the PERSON reads the banner their own phone put up, looks at it, and taps
it. That is seconds, sometimes ten. So the grace has to be longer than one
whole rotation, not merely longer than a request.

THE THIRD NUMBER

`PAIRING_SECONDS` is repeated in `ScannerChip.tsx` to work out how OLD a code
the server handed back is — an offer is reused rather than remade, so a panel
opened later shows a code made earlier. Reading a different number there than
the server uses would misjudge every code's age.

This is a source check and it is the cheap half. That the rotation actually
happens, and that a code replaced mid-pairing is still accepted, is driven
through the real screens by
`qa/a-camera-is-pointed-at-a-link-not-a-code.mjs`.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SERVER = ROOT / "backend" / "app" / "services" / "scanner_link.py"
PANEL = ROOT / "frontend" / "src" / "components" / "ScannerChip.tsx"

failures: list[str] = []


def check(ok: bool, said: str) -> None:
    print(f"  {'ok  ' if ok else 'FAIL'} {said}")
    if not ok:
        failures.append(said)


def number(where: Path, name: str, pattern: str) -> int | None:
    """One named constant out of a file, or None when it is not there."""
    try:
        found = re.search(pattern, where.read_text(encoding="utf-8"), re.M)
    except OSError:
        return None
    return int(found.group(1)) if found else None


if not SERVER.exists() or not PANEL.exists():
    print("cannot run: the scanner pairing files are not where this expects "
          f"them ({SERVER.name}, {PANEL.name})")
    sys.exit(2)

roll_server = number(SERVER, "ROLL_SECONDS", r"^ROLL_SECONDS\s*=\s*(\d+)")
grace = number(SERVER, "GRACE_SECONDS", r"^GRACE_SECONDS\s*=\s*(\d+)")
offer = number(SERVER, "PAIRING_SECONDS", r"^PAIRING_SECONDS\s*=\s*(\d+)")
roll_panel = number(PANEL, "ROLL_SECONDS", r"^const ROLL_SECONDS\s*=\s*(\d+)")
offer_panel = number(PANEL, "PAIRING_SECONDS", r"^const PAIRING_SECONDS\s*=\s*(\d+)")

missing = [name for name, value in (
    ("ROLL_SECONDS in scanner_link.py", roll_server),
    ("GRACE_SECONDS in scanner_link.py", grace),
    ("PAIRING_SECONDS in scanner_link.py", offer),
    ("ROLL_SECONDS in ScannerChip.tsx", roll_panel),
    ("PAIRING_SECONDS in ScannerChip.tsx", offer_panel),
) if value is None]
if missing:
    # Not a pass. A constant that has been renamed is a constant this guard
    # has stopped watching, and saying so is the entire job.
    for name in missing:
        check(False, f"{name} could not be read")
    print(f"\n{len(failures)} check(s) failed.")
    sys.exit(1)

print("\n  the three numbers this depends on\n")
print(f"       an offer lives {offer}s, the panel rotates every "
      f"{roll_panel}s, a replaced code lasts {grace}s\n")

check(roll_panel == roll_server,
      f"the panel rotates at the interval the server documents "
      f"({roll_panel}s against {roll_server}s)")
check(offer_panel == offer,
      f"the panel judges a code's age against the server's own life for it "
      f"({offer_panel}s against {offer}s)")
check(grace > roll_server,
      f"a replaced code outlives a whole rotation, so there is never a moment "
      f"with nothing claimable ({grace}s against {roll_server}s)")
check(offer > grace,
      f"an offer lives longer than the grace on a replaced one, or a rotation "
      f"would extend a code past its own expiry ({offer}s against {grace}s)")
# Ten seconds is the human part: the banner a phone raises, read and tapped.
check(grace - roll_server >= 10,
      f"the grace leaves room for somebody to read and tap their phone's own "
      f"banner ({grace - roll_server}s spare)")

print()
if failures:
    print(f"{len(failures)} check(s) failed.")
    sys.exit(1)
print("The code on screen is always fresh and the one before it still works.")
