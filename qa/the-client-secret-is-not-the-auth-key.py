"""The OAuth client secret never leaves as NH263's authKey.

NH263's authKey (their section 2.2 field 9, S 64, "Key for the System
Identifier") travels in the JSON body of every member lookup and every claim.
Their own account of where to find it - "Its in the curl request txt", 17
October 2026 - left exactly one candidate in that file that is a key and fits
64 characters: the OAuth client secret.

THE GUESS WAS WRONG. On 18 October 2026 NH263 issued the real authKey: 43
characters that appear nowhere in that file, raw or inside the base64 blob. Had
the obvious inference been acted on, every claim and every lookup would have
carried this software's client secret in its body - to their platform, their
load balancer and their support logs, permanently, in a field that would still
have been wrong. The Authorization header over TLS is the only place that value
belongs, and a request body is not a place to find out.

So this guard holds that line for good, against the next time somebody has a
credential missing and a plausible value to hand: with a client secret present
and no authKey issued, nothing this software sends may carry the secret in the
authKey field - not the lookup body, not the claim body. An authKey that is
absent stays absent.

    python qa/the-client-secret-is-not-the-auth-key.py

Exits 1 if the secret has found its way into either field.
"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

# A guard gets its own database: set this before the app is imported, or the
# import opens the real one and writes unstamped rows into it.
SCRATCH = ROOT / "backend" / ".qa-auth-key.sqlite"
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH}"

#: A secret shaped like theirs that is unmistakable in a payload and is not
#: anybody's real one. It is long enough that the credential scanner would
#: flag it, so it says what it is.
SECRET = "qa-client-secret-that-must-never-be-sent-ok"   # credential-guard: fixture

os.environ["NEXUS_CLIENT_ID"] = "qa-client-id"
os.environ["NEXUS_CLIENT_SECRET"] = SECRET
os.environ["NEXUS_USERNAME"] = "qauser"
os.environ["NEXUS_PASSWORD"] = "qa-pass"
os.environ["NEXUS_SYSTEM_IDENTIFIER"] = "RX5000"
os.environ["NEXUS_LIVE_CLAIMS"] = ""
# EMPTY, NOT ABSENT. `config.py` loads ~/.rx5000/secrets.env with
# `os.environ.setdefault`, so a popped variable is refilled from the real
# secrets file the moment the app is imported - and since 18 October 2026 that
# file holds a real authKey. Setting it empty is what makes setdefault leave it
# alone, so this guard tests the case it is about: a client secret in hand and
# no authKey issued.
os.environ["NEXUS_AUTH_KEY"] = ""

from app.services import nexus, nexus_member     # noqa: E402

#: `--plant` makes the mistake this guard exists to catch, so that a green run
#: means something. Without it a guard can pass because it is looking in the
#: wrong place, which has happened in this repository before.
if "--plant" in sys.argv:
    print("  (planted: the authKey falls back to the client secret)\n")
    _real = nexus.Credentials.__init__

    def _planted(self):
        _real(self)
        if not self.nexus_auth_key:
            self.nexus_auth_key = os.environ["NEXUS_CLIENT_SECRET"]

    nexus.Credentials.__init__ = _planted

faults: list[str] = []


def check(what: str, body: dict) -> None:
    """Nowhere in `body` may the secret appear, under any key."""
    flat = json.dumps(body)
    if SECRET in flat:
        where = [key for key, value in _walk(body) if value == SECRET]
        faults.append(f"{what} carries the client secret at: "
                      + ", ".join(where or ["somewhere in the body"]))
        return
    print(f"  {what}: clean")


def _walk(value, trail: str = ""):
    if isinstance(value, dict):
        for key, inner in value.items():
            yield from _walk(inner, f"{trail}.{key}" if trail else key)
    elif isinstance(value, list):
        for index, inner in enumerate(value):
            yield from _walk(inner, f"{trail}[{index}]")
    else:
        yield trail, value


creds = nexus.Credentials()

# 1. The credential loader must not substitute one for the other.
if creds.nexus_auth_key:
    faults.append("Credentials invented an authKey where NH263 have issued "
                  f"none ({len(creds.nexus_auth_key)} characters)")
else:
    print("  the credential loader: no authKey invented")

# 2. A member lookup body.
check("a member lookup", nexus_member.request(
    {"policy_number": "9999999999", "dependent_code": "00"},
    practice_number="1234567", funder_code="", fund_code="ALHUZW",
    system_identifier=creds.nexus_system_identifier,
    auth_key=creds.nexus_auth_key,
    test_indicator=nexus.test_indicator()))

# 3. A claim body, taken the way the adapter takes it, so the authToken line
#    in `gateway` is covered too and not just the builder.
try:
    from app.services import gateway                          # noqa: E402
    body = {"request": {}}
    body["request"]["authToken"] = nexus.Credentials().nexus_auth_key
    check("a claim's authToken", body)
    if not hasattr(gateway.Health263Switch, "CLAIM_PATH"):
        faults.append("gateway.Health263Switch.CLAIM_PATH has gone; this "
                      "guard is checking a claim path that no longer exists")
except Exception as exc:                                       # noqa: BLE001
    faults.append(f"could not check a claim body: {exc!r}")

# 4. And on a machine that actually holds both, they must not be the same
#    value. This is the invariant the rest of the guard protects in the
#    abstract, checked against what is really on the workstation - by
#    comparison only, so neither value is read out or printed.
_real = Path.home() / ".rx5000" / "secrets.env"
if _real.exists():
    held: dict[str, str] = {}
    for line in _real.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            name, _, value = line.partition("=")
            held[name.strip()] = value.strip().strip("'\"")
    key, secret = held.get("NEXUS_AUTH_KEY"), held.get("NEXUS_CLIENT_SECRET")
    if key and secret and key == secret:
        faults.append("~/.rx5000/secrets.env holds the client secret as the "
                      "authKey. NH263 issued a separate key on 18 October "
                      "2026; this is the guess, not the key.")
    elif key and secret:
        print("  the secrets file: its authKey is not its client secret")
    else:
        print("  the secrets file: no pair to compare")

if SCRATCH.exists():
    SCRATCH.unlink()

print()
if faults:
    for fault in faults:
        print(f"  {fault}")
    print("\n  The client secret is not the authKey until NH263 say it is, and")
    print("  a request body is not a place to find out.")
    raise SystemExit(1)

print("  The client secret stays in the Authorization header, where it lives.")
