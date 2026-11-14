"""Which of the three things a bare 401 from NH263 actually is.

WHY THIS EXISTS

NH263 answer a refused sign-in with HTTP 401 and nothing else. Four different
faults produce that one byte, and the pharmacy is told the same thing by all
of them - that its credentials were refused - on a day when three of the four
have nothing to do with the credentials being wrong:

  THE TWO HALVES DISAGREE. Their identity service issues the token and their
  API spends it, and they are different hosts on purpose. Set one to
  production and leave the other on rehearsal and every call is a 401.
  `nexus.halves_agree` already refuses to spend a password on this, so it
  shows up named rather than as a 401 - but it is still the first thing to
  rule out, because it is the one that arrives on go-live day.

  SOMETHING IS NOT SET. An empty client secret is not a wrong one, and the
  difference matters: the first is a server setting somebody has to fill in
  and the second is a conversation with NH263.

  THE PASSWORD HAS EXPIRED, or the account is locked, or the client was
  revoked. These are theirs to answer and only they can.

WHAT IT PRINTS, AND WHAT IT NEVER PRINTS

Names and lengths. Never a value. An access token in a terminal is a token
anybody reading over a shoulder can spend until it expires, and their own
section 8 asks for it not to be logged.

ABOUT ACTUALLY TRYING

Reading the settings costs nothing and touches nobody, so that part always
runs. ATTEMPTING A SIGN-IN DOES NOT RUN UNLESS YOU ASK FOR IT with `--try`,
because if the account is already locked out by failed attempts, another
attempt is how it stays locked. Rule out the first two causes before spending
an attempt on the third.

    python -E qa/why-nh263-will-not-sign-us-in.py          # settings only
    python -E qa/why-nh263-will-not-sign-us-in.py --try    # and one sign-in
"""
import os
import pathlib
import sys

sys.stdout.reconfigure(encoding="utf-8")

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

TRY_IT = "--try" in sys.argv

from app.services import nexus                                    # noqa: E402

NEEDED = ("NEXUS_CLIENT_ID", "NEXUS_CLIENT_SECRET",
          "NEXUS_USERNAME", "NEXUS_PASSWORD")

print()
print("THE TWO ADDRESSES")
print(f"   sign in at   {nexus.TOKEN_URL}")
print(f"   claim at     {nexus.API_BASE}")
token_estate = nexus._which_estate(nexus.TOKEN_URL)
api_estate = nexus._which_estate(nexus.API_BASE)
if nexus.halves_agree():
    print(f"   ok  both are their '{token_estate}' estate")
else:
    print(f"   FAIL they are different estates: '{token_estate}' for signing "
          f"in and '{api_estate}' for claiming.")
    print("        A token issued by the first is refused by the second, as a")
    print("        401. This is the whole fault; nothing else below matters")
    print("        until NEXUS_TOKEN_URL and NEXUS_API_BASE name one estate.")

print()
print("WHAT IS SET (names and lengths only, never a value)")
missing = []
for name in NEEDED:
    value = os.getenv(name, "").strip()
    if value:
        print(f"   ok   {name:<24} set, {len(value)} characters")
    else:
        print(f"   FAIL {name:<24} NOT SET")
        missing.append(name)

for name in ("NEXUS_SOFTWARE_IDENTIFIER", "NEXUS_SYSTEM_IDENTIFIER",
             "NEXUS_DESTINATION_CODE", "NEXUS_LIVE_CLAIMS"):
    value = os.getenv(name, "").strip()
    print(f"        {name:<24} "
          + (f"set, {len(value)} characters" if value else "not set (a default is used)"))

if missing:
    print()
    print("   Nothing was sent. Those are server settings, not something NH263")
    print("   has to answer: fill them in where the service reads its")
    print("   environment and try again.")
    raise SystemExit(1)

if not TRY_IT:
    print()
    print("Settings only. To spend ONE sign-in attempt and print their exact")
    print("words, run this again with --try - but read the note at the top")
    print("first: if the account is locked by failed attempts, another")
    print("attempt is how it stays locked.")
    raise SystemExit(0)

print()
print("ASKING THEM")
nexus.forget_token()
try:
    # The public door, the same one a lookup goes through. Its value is read
    # for its length and then dropped on the floor.
    sent = nexus.headers()
except Exception as exc:                                          # noqa: BLE001
    print(f"   FAIL they refused: {exc}")
    raise SystemExit(1)
else:
    bearer = str(sent.get("Authorization", ""))
    org = sent.get("x-nexus-org", "")
    print(f"   ok   they signed us in. The token is {max(len(bearer) - 7, 0)} "
          "characters and is not printed.")
    print(f"        organisation: {org or '(none carried)'}")
    print()
    print("So the credentials are good and the fault is elsewhere. If a lookup")
    print("still fails, it is the call being refused rather than the sign-in,")
    print("and the switch audit trail carries their own words for it.")
    raise SystemExit(0)

print()
print("If they refused and everything above is ok, the credentials themselves")
print("are the question, and only NH263 can answer it: an expired password, a")
print("locked account, or a revoked client all look exactly like this.")
