"""The sign-in asks for every scope their platform will hand over.

WHAT THIS COST. Every supporting document Care Xpress has ever sent NH263 came
back 403 - 43 uploads across 38 claims, from 14 November 2026, the first day on
their production estate, to 19 November. Not one succeeded. Their section 7
gives a provider one hour to get the prescription up and reverses the claim if
it elapses, so each of those 38 claims was reversed an hour after it was
accepted, with the medicine gone.

THE CAUSE WAS HALF OURS. `nexus.py`'s own opening note records that their
specification gives four different scope strings, and that this product picked
the one from the cURL request NH263 supplied already working, reasoning that "a
request somebody has run beats a table somebody has typed". That reasoning is
sound and it is why member lookups and claims have worked since day one. It is
also how `nexus-profile` and `email` - required by their 1.2 table, absent from
the cURL sample - came to be scopes we never asked for.

MEASURED AGAINST THEIR PRODUCTION AUTHORISATION SERVER, 19 November 2026, one
sign-in per string:

    asked  openid nexus-access profile groups nexus-web   (what we sent)
    got    groups nexus-web openid profile                nexus-access DROPPED

    asked  openid profile email nexus-web nexus-profile   (their 1.2 table)
    got    email nexus-profile nexus-web openid profile   nothing dropped

    asked  openid nexus-access                            nexus-access DROPPED
    asked  every scope either document names              nexus-access DROPPED

So `nexus-access` is refused to this client whatever is asked, which is their
documented 403 "insufficient_scope - Requested scope is not permitted for this
client" and is theirs to grant. Everything else they give for the asking.

WHAT IS GUARDED

  1. every scope their 1.2 requires is asked for, whatever is configured
  2. a configured scope is never dropped
  3. nothing is asked for twice
  4. the sign-in actually calls `_scope()` rather than reading SCOPE

Point 1 is the whole file. The scope is an environment variable so a
correction needs no release - which also means production holds its own copy,
and a fix written only as a new default would never reach it.

THIS GUARD CANNOT PROVE THE UPLOAD WORKS. Only an upload can, and the next real
one will. What it holds is that we are asking for everything they will give.

Run: python -E qa/the-token-asks-for-everything-they-grant.py [--plant]
"""
import os
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
RULE = ROOT / "backend/app/services/nexus.py"
sys.path.insert(0, str(ROOT / "backend"))

from app.services import nexus                              # noqa: E402

wrong: list[str] = []


def check():
    # ---- 1. their 1.2 list survives any configured value ----------------
    #
    # Including the one production is actually holding, which is the case
    # that mattered: it names neither `nexus-profile` nor `email`.
    for configured in ("openid nexus-access profile groups nexus-web",
                       "openid",
                       "",
                       "nexus-web groups"):
        asked = nexus._scope(configured).split()
        for needed in nexus.REQUIRED_SCOPES:
            if needed not in asked:
                wrong.append(
                    f"configured as {configured!r}, the sign-in asks for "
                    f"{' '.join(asked)!r} - without `{needed}`, which their "
                    f"1.2 says it must include. Their platform grants it for "
                    f"the asking; not asking is how 43 document uploads came "
                    f"back 403.")

        # ---- 2. and nothing configured is thrown away -------------------
        #
        # A scope their server refuses is dropped from the GRANT rather than
        # refused outright, so asking costs nothing - but dropping one here
        # would silently narrow what a working deployment had.
        for word in configured.split():
            if word not in asked:
                wrong.append(
                    f"`{word}` was configured and is not asked for. The "
                    f"variable exists so a correction needs no release; a "
                    f"union that quietly drops what it was given is not a "
                    f"correction, it is a second opinion.")

        # ---- 3. once each --------------------------------------------
        twice = [w for w in set(asked) if asked.count(w) > 1]
        if twice:
            wrong.append(f"asked for {twice} more than once.")

    # ---- 4. AND THE SIGN-IN USES IT ---------------------------------
    #
    # Bounded to the token request. A loose search finds the word `_scope`
    # in this rule's own docstring and passes while the request still sends
    # the bare configured string.
    source = RULE.read_text(encoding="utf-8", errors="replace")
    at = source.find('"grant_type": "password"')
    if at < 0:
        wrong.append("the password grant has moved; this guard can no longer "
                     "see what the sign-in sends as its scope.")
    else:
        request = source[at:at + 500]
        if not re.search(r'"scope":\s*_scope\(', request):
            wrong.append(
                "the token request does not send `_scope()`. Whatever "
                "`_scope` works out, the sign-in is still asking for the bare "
                "configured value - which on production omits `nexus-profile` "
                "and `email`.")


def plant() -> int:
    """Send the configured scope, as it was before."""
    was = RULE.read_text(encoding="utf-8", newline="")
    good = '"scope": _scope(),'
    if was.count(good) != 1:
        print("PLANT CANNOT BE SET - the line it edits has moved:")
        print("  " + good)
        return 1
    try:
        RULE.write_text(was.replace(good, '"scope": SCOPE,'),
                        encoding="utf-8", newline="")
        done = subprocess.run(
            [sys.executable, "-E", "-B", str(pathlib.Path(__file__).resolve())],
            cwd=str(ROOT), capture_output=True, text=True,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        if "FAIL" not in (done.stdout or ""):
            print("PLANT NOT CAUGHT - the sign-in went back to the configured "
                  "scope and this guard passed:")
            print((done.stdout or done.stderr or "")[-700:])
            return 1
        print("plant caught:")
        for line in (done.stdout or "").splitlines():
            if line.startswith("  ") and line.strip():
                print(line[:170])
                break
        return 0
    finally:
        RULE.write_text(was, encoding="utf-8", newline="")


if __name__ == "__main__":
    if "--plant" in sys.argv:
        sys.exit(plant())
    check()
    if wrong:
        print(f"\nFAIL  {len(wrong)} thing(s) wrong with what the sign-in "
              f"asks for\n")
        for w in wrong:
            print("  " + w)
        print()
        sys.exit(1)
    print("ok   the sign-in asks for every scope their 1.2 requires and keeps "
          "whatever is configured")
