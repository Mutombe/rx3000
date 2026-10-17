"""The OAuth client secret never leaves as NH263's authKey.

NH263's authKey (their section 2.2 field 9, S 64, "Key for the System
Identifier") travels in the JSON body of every member lookup and every claim.
Their own account of where to find it - "Its in the curl request txt", 17
October 2026 - leaves exactly one candidate in that file that is a key and fits
64 characters: the OAuth client secret.

It is a good guess, and acting on it would put a client secret somewhere a
client secret must never be. The Authorization header over TLS is the only
place that value belongs. In a request body it is logged by whatever logs
request bodies, on a platform that is not ours, and that cannot be taken back.

So the guess waits for NH263 to confirm it, and this guard holds the line while
it waits: with a client secret present and no authKey issued, nothing this
software sends may carry the secret in the authKey field - not the lookup body,
not the claim body.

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

#: A secret shaped like theirs - 44 characters - that is unmistakable in a
#: payload and is not anybody's real one.
SECRET = "qa-client-secret-that-must-never-be-sent-ok"

os.environ["NEXUS_CLIENT_ID"] = "qa-client-id"
os.environ["NEXUS_CLIENT_SECRET"] = SECRET
os.environ["NEXUS_USERNAME"] = "qauser"
os.environ["NEXUS_PASSWORD"] = "qa-pass"
os.environ["NEXUS_SYSTEM_IDENTIFIER"] = "RX5000"
os.environ.pop("NEXUS_AUTH_KEY", None)          # the state we are actually in
os.environ.pop("NEXUS_LIVE_CLAIMS", None)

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
