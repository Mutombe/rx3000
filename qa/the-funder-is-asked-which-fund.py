"""The pharmacy is not made to guess what the funder will tell us.

NH263's register ships with this product - sixty-one funds, transcribed from
their "NX FUNDER LIST AUG 2026" and checked against it row for row - so no code
has ever had to be obtained from anybody. What the register cannot say is which
of an administrator's funds a given member is on. That is on their card.

AND THIRTEEN OF THIS INSTALLATION'S UNLINKED SCHEMES ARE AMBIGUOUS WITHIN ONE
ADMINISTRATOR. "Cimas Usd Manual" is Cimas Tongaat Hulett or Cimas Healthguard
International; "Fmh Usd Manual" is FMH ZAOGA or FMH MSU Student. The screen
scored the names and offered two or three guesses, and a pharmacy picked one.

The administrator, though, the name does identify - and asked with the FUNDER
code rather than the fund code, their platform resolves the member itself and
names the fund in its reply. So the half nobody here can know is the half the
funder answers, and the half the funder needs is the half a name does carry.

WHY THE ORDINARY LOOKUP COULD NEVER HAVE TOLD US THIS, which is the subtlety
this guard exists to hold still: every ordinary lookup sends the FUND code,
because that is the fund the claim will be filed under. Their reply then echoes
it. Reading `fundCode` off that reply and calling it the funder's answer is
reading back this software's own input, and a feature built on it would look
like it worked and would confirm whatever was already there.

Run:  python qa/the-funder-is-asked-which-fund.py
"""
from __future__ import annotations

import io
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app import nexus_funders                               # noqa: E402

DISCOVERY = ROOT / "backend" / "app" / "services" / "fund_discovery.py"
MEMBER = ROOT / "backend" / "app" / "services" / "nexus_member.py"
GATEWAY = ROOT / "backend" / "app" / "services" / "gateway.py"
ROUTER = ROOT / "backend" / "app" / "routers" / "gateway_router.py"
SCREEN = ROOT / "frontend" / "src" / "pages" / "ClaimsRouting.tsx"

failures = []


def read(path) -> str:
    return io.open(path, encoding="utf-8").read()


def check(condition, message):
    print(f"  {'ok  ' if condition else 'FAIL'} {message}")
    if not condition:
        failures.append(message)


# ---------------------------------------------------------------------------
print("\n1. the question goes to the party that can answer it\n")

src = read(DISCOVERY)
check('fund_code=""' in src,
      "the discovery call sends no fund code, so the answer is not an echo")
check("funder_code=funder_code" in src,
      "it sends the administrator, which is what a scheme's name does identify")
check("_administrator" in src and "len(codes) != 1" in src,
      "and it refuses to ask where the name spans two administrators")

# THE ECHO, which is the whole reason this is a separate call. `nexus_member`
# sends exactly one of the two codes and prefers the fund code; an ordinary
# lookup therefore learns nothing it did not say first.
member = read(MEMBER)
check('{"fundCode": fund_code} if str(fund_code or "").strip()' in member,
      "an ordinary lookup still sends the fund code, as a claim must")

# ---------------------------------------------------------------------------
print("\n2. and their answer moves no money on its own\n")

check("NOTHING IS LINKED AUTOMATICALLY" in src,
      "the discovery call says in writing that it only reports")
check("scheme.scheme_code" not in src and "medical_aid_id" not in src,
      "and it writes nothing to the scheme or the funder row")
check("wrong_currency" in src,
      "an answer in the wrong currency is called out rather than offered")
check("about all of them" in src,
      "and one member's fund is reported as one member's")

# THE CLAIM PATH IS UNTOUCHED. A fund their platform picks is theirs, and a
# claim filed against it would be a claim against a pocket nobody chose.
gateway = read(GATEWAY)
check('fund_code=fund,' in gateway,
      "a claim's own lookup still names the fund the scheme is pointed at")
check('"answered_on_another_fund"' in gateway,
      "and where they answer on another fund, that is said rather than taken")

# ---------------------------------------------------------------------------
print("\n3. a person is the one who acts on it\n")

check("ask-the-funder" in read(ROUTER),
      "the question has an endpoint")
check("askTheFunder" in read(SCREEN) and "Ask the funder" in read(SCREEN),
      "and a press on the row that is stuck")
check("cr-theirs" in read(SCREEN),
      "their answer is drawn apart from this software's guesses")

# ---------------------------------------------------------------------------
print("\n4. the register is theirs, in full, unaltered\n")

check(len(nexus_funders.FUNDS) == 61,
      f"all 61 of their funds are held ({len(nexus_funders.FUNDS)})")
check(len({f[4] for f in nexus_funders.FUNDS}) == 61,
      "each with its own fund code")
check(len(nexus_funders.ADMINISTRATORS) == 16,
      f"under 16 administrators ({len(nexus_funders.ADMINISTRATORS)})")
# EVERY FUND'S ADMINISTRATOR IS NAMED, because `_administrator` reads the
# funder code back off the register and an unnamed one would make the
# discovery call refuse a scheme it could have asked about.
unnamed = sorted({f[2] for f in nexus_funders.FUNDS}
                 - set(nexus_funders.ADMINISTRATORS))
check(not unnamed, f"and every funder code has a name{f': {unnamed}' if unnamed else ''}")

# The ambiguity this is all for, measured rather than asserted.
pairs = [("Cimas Usd Manual", "USD"), ("Fmh Usd Manual", "USD"),
         ("Cellmed Usd Manual", "USD")]
for name, currency in pairs:
    likely = nexus_funders.suggest(name, currency, limit=99)
    admins = {(nexus_funders.by_fund_code(item["fund_code"]) or {}).get("funder_code")
              for item in likely}
    check(len(likely) > 1 and len(admins) == 1,
          f"{name} is {len(likely)} funds of one administrator, "
          f"so the funder can be asked which")

# ---------------------------------------------------------------------------
print()
if failures:
    print(f"{len(failures)} thing(s) still guessed that could be asked:")
    for f in failures:
        print(f"  - {f}")
    raise SystemExit(1)
print("the fund comes from the funder, and a person decides what to do with it")
