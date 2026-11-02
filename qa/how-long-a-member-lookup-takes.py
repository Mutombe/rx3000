"""How long NH263 actually takes to answer a member lookup.

"Nexus keeps timing out" is a claim about their platform, and the only way to
hold anybody to clause 6.2 - "under ten seconds normally, up to thirty, hold
for sixty" - is a number per call rather than an impression at a counter.

WHAT THIS MEASURES, AND WHERE THE TIME GOES.

  sign-in   one password grant against their identity service, which is a
            different host from the APIs and is paid once per worker rather
            than once per lookup.
  lookup    the POST their platform answers, timed from the request leaving
            to the body being read.

Nothing is dispensed, nothing is claimed and nothing is written. Every request
carries the test indicator, and the practice number is read from the pharmacy
asking rather than typed, because an unscoped probe quotes somebody else's
AHFoZ number and every fund answers "provider not launched".

RUN IT AS:

    python -E qa/how-long-a-member-lookup-takes.py <env-file> [runs]

from inside `backend/`. The env file is a `KEY=value` list holding the NEXUS_*
credentials; nothing from it is ever printed. Without one, the credentials are
taken from the environment as the server takes them.
"""
import os
import statistics
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path.cwd()))

# A SCRATCH DATABASE, SET BEFORE THE APP IS IMPORTED. Importing the app binds
# an engine at import time, and a probe has no business holding a connection
# to the pharmacy's own database to ask a question of somebody else's.
os.environ.setdefault(
    "DATABASE_URL",
    "sqlite:///" + str(Path(os.environ.get("TEMP", ".")) / "lookup-probe.sqlite"))

#: The beneficiary the UAT enrolled, on the fund it was enrolled under.
MEMBERSHIP = os.environ.get("PROBE_MEMBERSHIP", "118705931")
SUFFIX = os.environ.get("PROBE_SUFFIX", "02")
FUND = os.environ.get("PROBE_FUND", "BONVZW")
FUNDER = os.environ.get("PROBE_FUNDER", "BONVMA")
#: Care Xpress. Theirs, and the only practice number this probe may quote.
PRACTICE = os.environ.get("PROBE_PRACTICE", "270822")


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
    runs = 5
    if len(sys.argv) > 1 and sys.argv[1] not in ("-h", "--help"):
        taken = load(Path(sys.argv[1]))
        print(f"{taken} values read from the env file. None of them printed.")
    if len(sys.argv) > 2:
        runs = max(1, int(sys.argv[2]))

    from app.services import nexus, nexus_member   # noqa: E402

    creds = nexus.Credentials()
    missing = [name for name in nexus.Credentials.FOR_LOOKUP
               if not getattr(creds, name.lower(), "")]
    if missing:
        print("Cannot ask. These are not set: " + ", ".join(missing))
        return 2

    print(f"estate   {nexus.API_BASE}")
    print(f"asking   membership {MEMBERSHIP} · {SUFFIX}, fund {FUND}, "
          f"practice {PRACTICE}, test indicator {nexus.test_indicator()}")
    print(f"ceiling  {nexus.CALL_TIMEOUT}s on a call, "
          f"{nexus.TOKEN_TIMEOUT}s on sign-in\n")

    # SIGN-IN, TIMED ON ITS OWN. It is paid once per worker, so counting it
    # inside the lookups would libel their platform by about a second a call.
    nexus.forget_token()
    started = time.monotonic()
    try:
        nexus.headers()
    except nexus.NexusError as exc:
        print(f"sign-in  FAILED after {time.monotonic() - started:.2f}s · "
              f"{exc.code} · {exc.detail}")
        return 1
    print(f"sign-in  {time.monotonic() - started:.2f}s")

    body = nexus_member.request(
        {"policy_number": MEMBERSHIP, "dependent_code": SUFFIX, "national_id": ""},
        practice_number=PRACTICE,
        funder_code=FUNDER,
        fund_code=FUND,
        system_identifier=creds.nexus_system_identifier,
        auth_key=creds.nexus_auth_key,
        test_indicator=nexus.test_indicator())

    took, timeouts, refusals, unreachable = [], 0, 0, 0
    for n in range(1, runs + 1):
        started = time.monotonic()
        try:
            reply = nexus_member.ask(body)
            seconds = time.monotonic() - started
            took.append(seconds)
            # Their own word for the outcome, not ours: a refusal that arrives
            # in two seconds is a fast answer, and the question here is speed.
            said = (reply or {}).get("status") or "answered"
            print(f"lookup {n:>2}  {seconds:6.2f}s  {said}")
        except nexus.NexusError as exc:
            seconds = time.monotonic() - started
            if exc.code == "SWITCH_TIMEOUT":
                timeouts += 1
            elif exc.code == "SWITCH_UNAVAILABLE":
                # NOT AN ANSWER AND NOT A SLOW ONE. The connection never got
                # as far as their platform, so timing it would put somebody
                # else's fault into their median.
                unreachable += 1
            else:
                refusals += 1
                took.append(seconds)
            print(f"lookup {n:>2}  {seconds:6.2f}s  {exc.code}")

    print()
    if took:
        ordered = sorted(took)
        print(f"answered {len(took)} of {runs} · "
              f"fastest {ordered[0]:.2f}s · "
              f"median {statistics.median(ordered):.2f}s · "
              f"slowest {ordered[-1]:.2f}s")
        over_ten = sum(1 for s in ordered if s > 10)
        if over_ten:
            print(f"{over_ten} of {len(took)} took longer than the ten seconds "
                  f"clause 6.2 calls normal.")
    if timeouts:
        print(f"{timeouts} of {runs} never answered inside "
              f"{nexus.CALL_TIMEOUT}s, which is their clause 6.2 ceiling.")
    if unreachable:
        print(f"{unreachable} of {runs} never reached their platform at all, "
              f"so {'it is' if unreachable == 1 else 'they are'} not counted "
              f"above.")
    if refusals:
        print(f"{refusals} of {runs} "
              f"{'was' if refusals == 1 else 'were'} refused rather than slow. "
              f"A refusal is an answer and is timed as one.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
