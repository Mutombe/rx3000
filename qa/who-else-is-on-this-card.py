"""Who else is on a membership, and which of them NH263 holds a print for.

THE QUESTION THIS ANSWERS.

Asked from the counter: "any member on a medical aid should be able to take
medicine for the other member... John, who is on suffix 1, and Peter, who is on
suffix 2: when John is sick, Peter should be able to go to the pharmacy, use
John's medical aid card, and, using fingerprint, should be able to use his own
fingerprint to bring John medicine."

Their v1.4 specification does not describe that. It has three claim modes in
section 6.3 - a biometric-signed claim, a BioBypass claim carrying WRKFW which
it says "must not be allowed by default", and a BioLink claim which needs a
funder's 12/24/36-hour linking rule. The only person it lets collect for
somebody else is a legal guardian of a child under six, in 4.1.

But a feature cannot be designed against a roster nobody has looked at. Before
anything is built, two facts are needed from their platform rather than from
the document:

  1. does a lookup return the OTHER people on the card, with a suffix each
  2. does it say, per person, whether NH263 holds their fingerprint

Both are what the counter would be choosing between. If a card's roster comes
back with one person on it, or with no enrolment status per person, then the
screen has nothing to offer and the feature is a different shape entirely.

NOTHING IS DISPENSED, CLAIMED OR WRITTEN. This is one sign-in and one lookup
per membership, which is the same read the dispensary makes before every
script. The practice number is CareXpress's own, quoted explicitly rather than
taken from an unscoped session - see `a-probe-must-run-scoped`.

RUN IT AS:

    python -E qa/who-else-is-on-this-card.py <env-file> [membership] [suffix]

from inside `backend/`. Nothing from the env file is ever printed.
"""
import os
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path.cwd()))

# A SCRATCH DATABASE, SET BEFORE THE APP IS IMPORTED. Importing the app binds
# an engine at import time, and a probe has no business holding a connection to
# the pharmacy's own database to ask a question of somebody else's.
os.environ.setdefault(
    "DATABASE_URL",
    "sqlite:///" + str(Path(os.environ.get("TEMP", ".")) / "roster-probe.sqlite"))

MEMBERSHIP = os.environ.get("PROBE_MEMBERSHIP", "118705931")
SUFFIX = os.environ.get("PROBE_SUFFIX", "02")
FUND = os.environ.get("PROBE_FUND", "BONVZW")
FUNDER = os.environ.get("PROBE_FUNDER", "BONVMA")
#: Care Xpress. Theirs, and the only practice number this probe may quote.
PRACTICE = os.environ.get("PROBE_PRACTICE", "270822")

#: Their 1.5 spells the per-person enrolment flag this way, and their 1.4
#: table gives it Y / N / A - enrolled, not enrolled, amputee.
ENROLLED = {"Y": "has a print with NH263",
            "N": "NO print with NH263",
            "A": "no readable prints (amputee)"}


def load(path: Path) -> int:
    """Put a KEY=value file into the environment. Values are never printed."""
    taken = 0
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if not key or not value:
            continue
        os.environ[key] = value
        taken += 1
    return taken


def main() -> int:
    membership, suffix = MEMBERSHIP, SUFFIX
    if len(sys.argv) > 1 and sys.argv[1] not in ("-h", "--help"):
        taken = load(Path(sys.argv[1]))
        print(f"{taken} values read from the env file. None of them printed.")
    if len(sys.argv) > 2:
        membership = sys.argv[2].strip()
    if len(sys.argv) > 3:
        suffix = sys.argv[3].strip()

    from app.services import nexus, nexus_member   # noqa: E402

    creds = nexus.Credentials()
    missing = [name for name in nexus.Credentials.FOR_LOOKUP
               if not getattr(creds, name.lower(), "")]
    if missing:
        print("Cannot ask. These are not set: " + ", ".join(missing))
        return 2

    print(f"estate   {nexus.API_BASE}")
    print(f"asking   membership {membership} · {suffix}, fund {FUND}, "
          f"practice {PRACTICE}, test indicator {nexus.test_indicator()}\n")

    body = nexus_member.request(
        {"policy_number": membership, "dependent_code": suffix,
         "national_id": ""},
        practice_number=PRACTICE,
        funder_code=FUNDER,
        fund_code=FUND,
        system_identifier=creds.nexus_system_identifier,
        auth_key=creds.nexus_auth_key,
        test_indicator=nexus.test_indicator())

    try:
        reply = nexus_member.ask(body)
    except nexus.NexusError as exc:
        print(f"refused  {exc.code} · {exc.detail}")
        return 1

    data = (reply or {}).get("data") or {}
    people = [d for d in (data.get("dependants") or []) if isinstance(d, dict)]
    if not people:
        print("Their answer carries no roster at all, so the screen would "
              "have nobody to offer. That settles the shape of this.")
        return 1

    # WHAT THE SCREEN WOULD BE CHOOSING BETWEEN. Printed per person rather
    # than counted, because the useful question is not how many are on a card
    # but whether ANY of them could stand in for the sick one.
    print(f"{len(people)} on this card\n")
    enrolled = []
    for person in people:
        code = str(person.get("suffix") or "").strip() or "??"
        bio = str(person.get("bioEnrolmentStatus") or "").strip().upper()
        name = " ".join(str(person.get(k) or "").strip()
                        for k in ("firstName", "surname")).strip()
        status = str(person.get("status") or "").strip() or "?"
        print(f"  {code}  {(name or '(no name given)')[:28]:28s} "
              f"{status:11s} {ENROLLED.get(bio, f'said {bio or 'nothing'!r}')}")
        if bio == "Y":
            enrolled.append(code)

    print()
    if len(people) < 2:
        print("One person on the card, so nobody here could collect for "
              "anybody else. A card with a family on it is what to test.")
    elif not enrolled:
        print(f"{len(people)} people and NOT ONE of them has a print with "
              f"NH263. Whatever the rule turns out to be, this card could "
              f"not use it - which is the commoner case, and the reason the "
              f"counter wants a capture button rather than only an enrol.")
    else:
        print(f"{len(enrolled)} of {len(people)} could present a print "
              f"({', '.join(enrolled)}). So the screen HAS something to "
              f"offer, and the open question is the one their document does "
              f"not answer: whether a claim for one suffix may carry a "
              f"verification of another.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
