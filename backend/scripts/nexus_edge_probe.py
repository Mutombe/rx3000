"""One member lookup against NH263, and everything their answer carries.

WHY THIS EXISTS. On 30 November 2026 every member lookup from production
began coming back as HTTP 403 with an empty body, at 06:31, after twelve days
and 795 answered lookups with no such refusal at all. `switch_refusals.py`
says that much from our own trail. It cannot say WHOSE 403 it is, and that is
the whole question:

  - their APPLICATION refusing carries `messages[].description`, always;
  - their EDGE refusing carries nothing in the body - but it carries a great
    deal in the HEADERS, and nothing in this product has ever read those.

`Server`, `CF-Ray`, `X-Amzn-*`, `WWW-Authenticate`, `X-RateLimit-*` and
`Retry-After` each name a different culprit and a different fix. A WAF rule, a
rate limit, an expired entitlement and a revoked key look identical from
inside `nexus.py` and are four different telephone calls.

READ ONLY AT BOTH ENDS. It mints a token and performs one member lookup,
which is the same question a dispenser asks all day. It writes nothing here
and nothing there.

NOTHING SECRET IS PRINTED, and that is enforced rather than intended: the
credential pack is read into the environment and never echoed, the token is
reported only by its length, and the request body is printed with `authKey`
and `systemIdentifier` masked. The headers and the body of their ANSWER are
printed whole, because that is the thing being diagnosed.

Usage:
    python -E backend/scripts/nexus_edge_probe.py \
        --pack "C:/Users/PC/.rx5000/secrets.prd.env" \
        --member 00401663905 --suffix 02 --fund PSMAZW --ahfoz 270822

    --token-only   mint and stop, to separate "the sign-in fails" from "the
                   call fails", which the counter's one sentence conflates.

The pack is the production NH263 credentials. Point it at the rehearsal pack
to ask the same question of the rehearsal estate.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys
import urllib.error
import urllib.request


#: Printed as a length, never as a value.
SECRET = ("NEXUS_CLIENT_SECRET", "NEXUS_PASSWORD", "NEXUS_AUTH_KEY",
          "NEXUS_CLIENT_ID", "NEXUS_USERNAME")


def load_pack(path: str) -> list[str]:
    """Put a credential file into the environment and name only its keys."""
    p = pathlib.Path(path).expanduser()
    if not p.exists():
        raise SystemExit(f"no credential pack at {p}")
    names = []
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        # `export FOO=bar` is how these packs are usually written.
        if key.startswith("export "):
            key = key[len("export "):].strip()
        os.environ[key] = value.strip().strip('"').strip("'")
        names.append(key)
    return names


def mask(body: dict) -> dict:
    """The request as it will go, with the two secret fields in it hidden."""
    shown = json.loads(json.dumps(body))
    for field in ("authKey", "systemIdentifier"):
        if shown.get(field):
            shown[field] = f"<{len(str(shown[field]))} chars>"
    return shown


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pack", default="", help="a credentials .env to load first")
    ap.add_argument("--member", default="", help="membership number to ask about")
    ap.add_argument("--suffix", default="00")
    ap.add_argument("--fund", default="", help="their fundCode, e.g. PSMAZW")
    ap.add_argument("--funder", default="", help="their funderCode, if no fund")
    ap.add_argument("--ahfoz", default="270822", help="the practice number")
    ap.add_argument("--token-only", action="store_true")
    ap.add_argument("--scope", default="",
                    help="override NEXUS_SCOPE for this one sign-in, to find "
                         "out which scope releases a claim their gateway now "
                         "insists on. A scope they refuse is dropped from the "
                         "grant rather than erroring, so asking costs nothing.")
    ap.add_argument("--header", action="append", default=[],
                    help="an extra request header, Name:Value. Their gateway "
                         "refuses on a claim that is not on the token; this "
                         "is how to find out whether it will take the same "
                         "fact from a header instead, which is the difference "
                         "between a fix today and a fix when they answer.")
    args = ap.parse_args()

    if args.pack:
        names = load_pack(args.pack)
        print(f"loaded {len(names)} setting(s) from the pack: "
              + ", ".join(sorted(names)))
    # BEFORE THE IMPORT, not after. `nexus.SCOPE` is read from the
    # environment at import time, so a scope set afterwards is a no-op that
    # silently tests the scope we already had - the same trap `why.py`
    # records about DATABASE_URL.
    if args.scope:
        os.environ["NEXUS_SCOPE"] = args.scope
        print(f"asking for scope: {args.scope}")

    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
    from app.services import nexus                        # noqa: E402
    from app.services import nexus_member                 # noqa: E402

    print(f"estate:          {nexus.estate()}")
    print(f"rehearsal:       {nexus.on_rehearsal()}")
    print(f"test indicator:  {nexus.test_indicator()}")
    print(f"token endpoint:  {nexus.TOKEN_URL}")
    print(f"api base:        {nexus.API_BASE}\n")

    # ---- 1. the sign-in, on its own -----------------------------------
    try:
        head = nexus.headers()
    except nexus.NexusError as exc:
        print(f"THE SIGN-IN ITSELF FAILED: [{exc.code}] {exc}")
        return 1
    bearer = head.get("Authorization", "")
    print(f"signed in: a bearer of {len(bearer) - 7} characters, "
          f"org {head.get('x-nexus-org')!r}")

    # WHAT THE TOKEN ACTUALLY CARRIES. Their gateway refuses on a claim being
    # absent, so the claim NAMES are the diagnosis and nothing else is - the
    # values are the account's own and are not printed, except the handful
    # that are identifiers rather than secrets and that their own JWT guide
    # tells integrators to read.
    import base64                                          # noqa: E402
    try:
        payload = bearer.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        claims = json.loads(base64.urlsafe_b64decode(payload))
        print(f"  claims on it ({len(claims)}): "
              + ", ".join(sorted(claims)))
        for named in ("organization", "country", "tenant", "countryCode",
                      "scope", "aud", "iss"):
            if named in claims:
                print(f"    {named}: {claims[named]!r}")
        for named in ("country", "countryCode", "tenant"):
            if named not in claims:
                print(f"    {named}: NOT ON THE TOKEN")
    except Exception as exc:                                # noqa: BLE001
        print(f"  (the token's claims could not be read: {exc})")
    print()
    if args.token_only:
        return 0
    if not args.member:
        print("No --member given, so there is nothing to look up. The "
              "sign-in above is the part that worked.")
        return 0

    # ---- 2. one lookup, and their whole answer ------------------------
    creds = nexus.Credentials()
    body = nexus_member.request(
        {"policy_number": args.member, "dependent_code": args.suffix,
         "national_id": ""},
        practice_number=args.ahfoz,
        funder_code=args.funder or args.fund,
        fund_code=args.fund,
        system_identifier=creds.nexus_system_identifier,
        auth_key=creds.nexus_auth_key,
        test_indicator=nexus.test_indicator())
    print("sending:")
    print("  " + json.dumps(mask(body))[:900] + "\n")

    url = f"{nexus.API_BASE}{nexus_member.LOOKUP_PATH}"
    request = urllib.request.Request(url, method="POST")
    for name, value in head.items():
        request.add_header(name, value)
    for extra in args.header:
        name, _, value = extra.partition(":")
        request.add_header(name.strip(), value.strip())
        print(f"  (extra header {name.strip()}: {value.strip()})")
    data = json.dumps(body).encode()

    # DELIBERATELY NOT `nexus.call`. That one turns their answer into this
    # product's vocabulary, which is the layer that cannot see the headers -
    # and the headers are the entire point of this script.
    try:
        with urllib.request.urlopen(request, data=data, timeout=30) as answer:
            print(f"HTTP {answer.status}")
            for name, value in answer.headers.items():
                print(f"  {name}: {value}")
            raw = answer.read().decode(errors="replace")
            print(f"\nbody ({len(raw)} bytes):\n{raw[:2000]}")
        return 0
    except urllib.error.HTTPError as exc:
        print(f"HTTP {exc.code} {exc.reason}")
        # THE HEADERS, WHICH ARE THE ANSWER.
        #
        # A bare `Server: cloudflare` with a CF-Ray and no body is a WAF rule
        # and is theirs to lift. `WWW-Authenticate` names a scope the token
        # does not carry. `X-RateLimit-Remaining: 0` with a `Retry-After` is a
        # throttle, and a throttle is ours to stop causing. None of these can
        # be told apart from the body, because there isn't one.
        for name, value in exc.headers.items():
            print(f"  {name}: {value}")
        raw = exc.read().decode(errors="replace")
        print(f"\nbody ({len(raw)} bytes):\n{raw[:2000] or '(completely empty)'}")
        if exc.code == 403 and not raw.strip():
            print("\nAn empty 403. Their application did not write this - it "
                  "says why, every time. Read the Server and Ray headers "
                  "above: that is who turned it away.")
        return 1
    except Exception as exc:                                  # noqa: BLE001
        print(f"the call did not complete: {type(exc).__name__}: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
