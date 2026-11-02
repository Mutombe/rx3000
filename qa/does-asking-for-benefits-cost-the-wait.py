"""Whether `includeBenefits` is what a member lookup is waiting for.

Every member lookup this software sends asks for the member's benefits, and
nothing has ever shown them. `benefits_said` is built by the server, typed by
the browser and rendered nowhere. On most switches the benefit figures are the
expensive half of an eligibility enquiry - the standing of a membership is a
row to read, and a balance is a sum over everything claimed this year - so this
is the first thing to take off the request before blaming their platform.

The experiment is the same question asked twice, alternating, so a slow minute
on their estate falls on both arms rather than on whichever went first.

NOTHING IS FILED: a member lookup is a question.

RUN IT AS:

    python -E qa/does-asking-for-benefits-cost-the-wait.py <env-file> [pairs]

from inside `backend/`. Nothing from the env file is ever printed.
"""
import os
import statistics
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path.cwd()))

os.environ.setdefault(
    "DATABASE_URL",
    "sqlite:///" + str(Path(os.environ.get("TEMP", ".")) / "benefits-probe.sqlite"))

MEMBERSHIP = "118705931"
SUFFIX = "02"
PRACTICE = "270822"          # Care Xpress. Theirs, and the only one to quote.
FUND = "BONVZW"
FUNDER = "BONVMA"


def load(path: Path) -> int:
    taken = 0
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key and value:
            os.environ[key] = value
            taken += 1
    return taken


def main() -> int:
    pairs = 4
    if len(sys.argv) > 1 and sys.argv[1] not in ("-h", "--help"):
        print(f"{load(Path(sys.argv[1]))} values read. None of them printed.")
    if len(sys.argv) > 2:
        pairs = max(1, int(sys.argv[2]))

    from app.services import nexus, nexus_member   # noqa: E402

    creds = nexus.Credentials()
    if any(not getattr(creds, n.lower(), "")
           for n in nexus.Credentials.FOR_LOOKUP):
        print("Cannot ask: the lookup credentials are not set.")
        return 2

    def body_for(benefits: bool) -> dict:
        return nexus_member.request(
            {"policy_number": MEMBERSHIP, "dependent_code": SUFFIX,
             "national_id": ""},
            practice_number=PRACTICE, funder_code=FUNDER, fund_code=FUND,
            system_identifier=creds.nexus_system_identifier,
            auth_key=creds.nexus_auth_key,
            test_indicator=nexus.test_indicator(),
            include_benefits=benefits)

    nexus.forget_token()
    nexus.headers()           # sign in first, so it is in neither arm

    arms: dict[str, list[float]] = {"with benefits": [], "without": []}
    stalls = {"with benefits": 0, "without": 0}
    missed = {"with benefits": 0, "without": 0}

    print(f"estate {nexus.API_BASE} · membership {MEMBERSHIP} · {SUFFIX} · "
          f"fund {FUND}\n")
    for n in range(1, pairs + 1):
        # ALTERNATING WITHIN THE PAIR TOO, so that neither arm is always the
        # one that warms their cache for the other.
        order = (True, False) if n % 2 else (False, True)
        for benefits in order:
            arm = "with benefits" if benefits else "without"
            started = time.monotonic()
            try:
                nexus_member.ask(body_for(benefits))
                seconds = time.monotonic() - started
                arms[arm].append(seconds)
                print(f"  {n}  {arm:<14} {seconds:6.2f}s  answered")
            except nexus.NexusError as exc:
                seconds = time.monotonic() - started
                if exc.code == "SWITCH_TIMEOUT":
                    stalls[arm] += 1
                elif exc.code == "SWITCH_UNAVAILABLE":
                    # NOT AN ANSWER. The connection never reached their
                    # platform, so timing it compares this machine's network
                    # with itself and calls the result a finding. Counted as
                    # neither arm having been asked.
                    missed[arm] += 1
                else:
                    arms[arm].append(seconds)
                print(f"  {n}  {arm:<14} {seconds:6.2f}s  {exc.code}")

    print()
    for arm, times in arms.items():
        if times:
            print(f"{arm:<14} answered {len(times)}, "
                  f"median {statistics.median(times):6.2f}s, "
                  f"fastest {min(times):.2f}s, slowest {max(times):.2f}s, "
                  f"{stalls[arm]} stalled, {missed[arm]} never reached them")
        else:
            print(f"{arm:<14} nothing answered · {stalls[arm]} stalled, "
                  f"{missed[arm]} never reached them")

    both = arms["with benefits"], arms["without"]
    if all(both):
        gap = statistics.median(both[0]) - statistics.median(both[1])
        print(f"\nAsking for benefits costs {gap:+.2f}s at the median.")
        if gap > 2:
            print("Worth taking off the standing lookup, which never shows "
                  "them.")
        elif abs(gap) <= 2:
            print("Not where the wait is. Take it off anyway - nothing shows "
                  "it - but look elsewhere for the stall.")
    else:
        print("\nOne arm never answered, so there is no comparison to draw "
              "yet. Their platform is stalling on more than the benefits.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
