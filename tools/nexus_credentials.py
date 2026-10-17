"""Move the NH263 credentials out of a downloads folder and into one safe file.

WHAT THIS IS FOR

NH263 supply their onboarding pack as documents, and one of them is a cURL
request with four live secrets in plain text: the client id and secret as a
Base64 Basic blob, the provider user name, and that account's password. In a
downloads folder they are readable by anything that runs as you, they are
backed up to wherever that folder syncs, and the obvious next step for anybody
integrating is to paste the request into a test file, which publishes them.

This reads that file once and writes `~/.rx5000/secrets.env`, which is outside
every checkout, beside the updater signing key that lives there for the same
reason. `app/config.py` reads that file at startup, so nothing else has to
change and no credential is ever typed into the repository.

WHAT IT DOES NOT DO

Print them. Not once, not partially, not in an error. It reports which
variables it wrote and how many characters each value has, which is enough to
see that it worked and not enough to use. The original file is left exactly
where it was: deleting somebody's download without being asked is not this
script's decision, and it says so at the end.

    python tools/nexus_credentials.py "C:/Users/me/Downloads/NH263/TOKEN CURL REQUEST.txt"
    python tools/nexus_credentials.py --check

WHAT IT UNDERSTANDS

Their request, as they send it: a `--header 'Authorization: Basic <blob>'` whose
blob decodes to `client_id:client_secret`, and `--data-urlencode` or `--data`
fields carrying the grant. Also an ordinary `KEY=value` file, so a pack that
arrives in another shape can be typed into a text file and fed through the same
place rather than by hand into a shell.
"""
from __future__ import annotations

import base64
import binascii
import os
import re
import stat
import sys
import urllib.parse
from pathlib import Path

HOME = Path.home() / ".rx5000"
SECRETS = HOME / "secrets.env"

#: What `nexus.Credentials` looks for, and where each one comes from.
WANTED = {
    "NEXUS_CLIENT_ID": "the client id, from inside the Basic blob",
    "NEXUS_CLIENT_SECRET": "the client secret, from inside the Basic blob",
    "NEXUS_USERNAME": "the provider user account",
    "NEXUS_PASSWORD": "that account's password",
    "NEXUS_SYSTEM_IDENTIFIER": "the systemIdentifier NH263 assigned to RX5000",
    "NEXUS_AUTH_KEY": "the authKey that goes with it",
    "NEXUS_SCOPE": "the scope the working request asks for",
}

_BASIC = re.compile(r"(?i)authorization\s*:\s*basic\s+([A-Za-z0-9+/=]+)")
_FIELD = re.compile(r"""(?ix) --data(?:-urlencode|-raw)? \s+ (['"]) (.*?) \1 """)
_PAIR = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$")

#: Their own grant field names, and ours.
FROM_GRANT = {
    "username": "NEXUS_USERNAME",
    "password": "NEXUS_PASSWORD",
    "scope": "NEXUS_SCOPE",
    "client_id": "NEXUS_CLIENT_ID",
    "client_secret": "NEXUS_CLIENT_SECRET",
}


def read_pack(path: Path) -> dict:
    """Pull what we need out of their request. Returns {variable: value}."""
    text = path.read_text(encoding="utf-8", errors="replace")
    found: dict[str, str] = {}

    blob = _BASIC.search(text)
    if blob:
        try:
            decoded = base64.b64decode(blob.group(1) + "=" * (-len(blob.group(1)) % 4))
            client_id, _, client_secret = decoded.decode("utf-8", "replace").partition(":")
            if client_id and client_secret:
                found["NEXUS_CLIENT_ID"] = client_id.strip()
                found["NEXUS_CLIENT_SECRET"] = client_secret.strip()
        except (binascii.Error, ValueError):
            pass

    for _, field in _FIELD.findall(text):
        for part in field.split("&"):
            name, _, value = part.partition("=")
            ours = FROM_GRANT.get(name.strip().lower())
            if ours and value.strip():
                found.setdefault(ours, urllib.parse.unquote_plus(value.strip()))

    # And a plain KEY=value file, for a pack that arrives in another shape.
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("#") or line.startswith("--") or line.startswith("curl"):
            continue
        pair = _PAIR.match(line)
        if pair and pair.group(1).upper() in WANTED:
            value = pair.group(2).strip().strip("'\"")
            if value:
                found[pair.group(1).upper()] = value

    return found


def existing() -> dict:
    """What is already in the secrets file, so nothing else there is lost."""
    if not SECRETS.exists():
        return {}
    out = {}
    for line in SECRETS.read_text(encoding="utf-8", errors="replace").splitlines():
        pair = _PAIR.match(line.strip())
        if pair:
            out[pair.group(1)] = pair.group(2)
    return out


def write(values: dict) -> None:
    """Replace the file, keeping everything in it that is not ours to change."""
    HOME.mkdir(parents=True, exist_ok=True)
    keep = {k: v for k, v in existing().items() if k not in values}
    lines = [
        "# RX5000 credentials. Outside every checkout on purpose: see the note",
        "# at the top of backend/app/config.py. Read at startup, never logged.",
        "",
    ]
    for name, value in sorted({**keep, **values}.items()):
        lines.append(f"{name}={value}")
    SECRETS.write_text("\n".join(lines) + "\n", encoding="utf-8")
    try:
        # Readable by its owner and nobody else. On Windows this is advisory
        # rather than enforced, which is why the file is in the user's own
        # profile in the first place.
        SECRETS.chmod(stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass


def check() -> int:
    """Say what is set and what is missing, without saying any of it."""
    held = existing()
    print(f"\n  {SECRETS}\n")
    missing = []
    for name, what in WANTED.items():
        value = os.getenv(name) or held.get(name, "")
        where = "environment" if os.getenv(name) else (
            "secrets.env" if held.get(name) else "")
        if value:
            print(f"  ok   {name:28} {len(value):>3} characters, from {where}")
        else:
            missing.append(name)
            print(f"  X    {name:28} not set: {what}")
    extra = sorted(set(held) - set(WANTED))
    if extra:
        print(f"\n  also in the file, left alone: {', '.join(extra)}")
    if missing:
        print(f"\n  {len(missing)} still to come from NH263 or from their pack.")
        return 1
    print("\n  Everything Nexus needs is in place. Claims still default to "
          "their test mode until NEXUS_LIVE_CLAIMS says otherwise.")
    return 0


def main(argv: list) -> int:
    if not argv or argv[0] in ("--check", "-c"):
        return check()
    if argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0

    source = Path(argv[0]).expanduser()
    if not source.exists():
        print(f"There is no file at {source}.")
        return 2

    found = read_pack(source)
    if not found:
        print(f"Nothing in {source.name} looked like a credential. It should be "
              "NH263's token request, or a file of KEY=value lines naming "
              f"{', '.join(sorted(WANTED))}.")
        return 1

    write(found)
    print(f"\n  Wrote {len(found)} value(s) to {SECRETS}:\n")
    for name in sorted(found):
        print(f"    {name:28} {len(found[name]):>3} characters")
    print(f"\n  {source} still holds them in plain text. Delete it, or move it "
          "somewhere encrypted; nothing in RX5000 reads it again.\n")
    return check()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
