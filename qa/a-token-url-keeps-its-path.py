# -*- coding: utf-8 -*-
"""A host where an endpoint was wanted, which NH263 answer as a refused password.

WHAT THIS IS FOR

`NEXUS_API_BASE` and `NEXUS_TOKEN_URL` sit beside each other in the server
settings and look like the same kind of thing. They are not: the first is a
base that paths are appended to, the second is a whole endpoint with
`/oauth2/token` already on it. Move the pair from rehearsal to production and
write the host for both - the obvious thing to do - and every call fails as a
401 saying the authorization information was invalid or missing.

It is not. Their gateway is answering a POST to the root of a host that was
never asked for a token. CareXpress read that as its credentials being
rejected for two days, on the week it went live, and the same credentials
signed in first time once the path was back.

    A TOKEN URL WITHOUT A PATH IS A HOST, AND A HOST IS NOT AN ENDPOINT.

Reads `_token_endpoint` directly rather than through the environment, because
`TOKEN_URL` is resolved once at import and this has to try many values.
"""
from __future__ import annotations

import pathlib
import sys

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "backend"))

ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCE = ROOT / "backend" / "app" / "services" / "nexus.py"

#: The line that puts the path back. Removing it is the fault this guard is
#: for, and it has to be removed in a FRESH PROCESS: this one has already
#: imported the module, so rewriting the file under it would prove nothing.
KEEPS_THE_PATH = "        return url + TOKEN_PATH"

if "--plant" in sys.argv:
    import subprocess

    text = SOURCE.read_text(encoding="utf-8")
    assert text.count(KEEPS_THE_PATH) == 1, "the planted line moved"
    broken = text.replace(KEEPS_THE_PATH,
                          "        return url  # PLANTED", 1)
    SOURCE.write_text(broken, encoding="utf-8")
    try:
        run = subprocess.run([sys.executable, "-E", __file__],
                             capture_output=True, text=True, cwd=ROOT)
    finally:
        SOURCE.write_text(text, encoding="utf-8")
        assert SOURCE.read_text(encoding="utf-8") == text, "RESTORE FAILED"
    print(run.stdout[-700:])
    if run.returncode == 0:
        print("PLANT NOT CAUGHT: a bare host passed the guard.")
        raise SystemExit(1)
    print("ok  the plant was caught, and nexus.py is back as it was.")
    raise SystemExit(0)

from app.services.nexus import TOKEN_PATH, _token_endpoint   # noqa: E402

PRD = "https://iams.prd.health263.co.zw"
PEEK = "https://iams.peek.health263.co.zw"

CASES = [
    ("the bare production host, which is what was on Render",
     PRD, PRD + TOKEN_PATH),
    ("the bare host with a trailing slash",
     PRD + "/", PRD + TOKEN_PATH),
    ("the bare rehearsal host",
     PEEK, PEEK + TOKEN_PATH),
    ("a value that already names the path is left exactly as it is",
     PRD + TOKEN_PATH, PRD + TOKEN_PATH),
    ("a trailing slash on a full endpoint is dropped, not doubled",
     PRD + TOKEN_PATH + "/", PRD + TOKEN_PATH),
    ("a path of their choosing is theirs, not ours to correct",
     PRD + "/connect/token", PRD + "/connect/token"),
    ("unset falls back to rehearsal, with the path on it",
     "", PEEK + TOKEN_PATH),
    ("whitespace is not a setting", "   ", PEEK + TOKEN_PATH),
]

bad = 0
print()
print("WHAT A TOKEN URL RESOLVES TO")
for said, given, want in CASES:
    got = _token_endpoint(given)
    if got == want:
        print(f"   ok   {said}")
    else:
        bad += 1
        print(f"   FAIL {said}")
        print(f"        given {given!r}")
        print(f"        wanted {want}")
        print(f"        got    {got}")

print()
print("AND IT IS ALWAYS AN ENDPOINT")
for _, given, _ in CASES:
    got = _token_endpoint(given)
    tail = got.split("//", 1)[-1]
    if "/" not in tail:
        bad += 1
        print(f"   FAIL {given!r} resolved to a bare host: {got}")
if not bad:
    print("   ok   every value above resolves to a host AND a path")

print()
if bad:
    print(f"FAIL  {bad} token URL(s) would be posted to the wrong place.")
    raise SystemExit(1)
print("ok  a token URL carries its path, however it was written down.")
