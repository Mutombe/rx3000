"""Which of NH263's sixty-one funds answer a member enquiry, and which stall.

"Their platform is slow" was measured on two funds, and NH263 say some will
work. That is a testable claim and this is the test: the same question, one
membership, put to every fund in their register in turn, timed.

WHAT A GOOD ANSWER LOOKS LIKE HERE IS A REFUSAL. The membership belongs to one
administrator, so every other one should come back with no beneficiary on it -
and come back quickly. A fund that says "no beneficiary" in a second has
answered; a fund that holds the connection open has not. The verdict being
chased is answered-or-not, never covered-or-not.

NOTHING IS FILED. A member enquiry is a question, the test indicator is set on
every one, and no claim path is touched.

The per-call ceiling is deliberately short. Sixty-one funds at a minute each is
an hour of waiting to learn nothing that twenty seconds would not have said,
and a fund that needs more than twenty seconds has already failed the thing
being asked about, which is whether a counter can wait for it.

RUN IT AS:

    python -E qa/which-medical-aids-answer.py <env-file> [seconds]

from inside `backend/`. The env file is a `KEY=value` list holding the NEXUS_*
credentials; nothing from it is ever printed.
"""
import os
import sqlite3
import statistics
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path.cwd()))

os.environ.setdefault(
    "DATABASE_URL",
    "sqlite:///" + str(Path(os.environ.get("TEMP", ".")) / "all-aids-probe.sqlite"))

#: The beneficiary the UAT enrolled. It belongs to BonVie, which is the point:
#: every other administrator should say so, and say it quickly.
MEMBERSHIP = "118705931"
SUFFIX = "02"
#: Care Xpress. Theirs, and the only practice number this probe may quote.
PRACTICE = "270822"

#: Where the register lives. Read-only, and only the three codes are taken.
REGISTER = "rx3000.db"


def load(path: Path) -> int:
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


def funds() -> list[tuple[str, str, str]]:
    """(name, fund code, funder code) for every fund that has codes."""
    with sqlite3.connect(f"file:{REGISTER}?mode=ro", uri=True) as db:
        return [tuple(row) for row in db.execute("""
            select name, switch_fund_code, switch_funder_code
            from funders
            where coalesce(switch_fund_code, '') <> ''
              and coalesce(switch_funder_code, '') <> ''
              and active = 1
            order by switch_funder_code, switch_fund_code
        """)]


def main() -> int:
    ceiling = 20
    if len(sys.argv) > 1 and sys.argv[1] not in ("-h", "--help"):
        print(f"{load(Path(sys.argv[1]))} values read. None of them printed.")
    if len(sys.argv) > 2:
        ceiling = max(5, int(sys.argv[2]))

    from app.services import nexus, nexus_member   # noqa: E402

    creds = nexus.Credentials()
    if any(not getattr(creds, name.lower(), "")
           for name in nexus.Credentials.FOR_LOOKUP):
        print("Cannot ask: the lookup credentials are not set.")
        return 2

    register = funds()
    if not register:
        print(f"No funds with codes in {REGISTER}.")
        return 2

    # SIGN IN FIRST, so the first fund does not carry the cost of the token.
    nexus.forget_token()
    started = time.monotonic()
    nexus.headers()
    print(f"signed in in {time.monotonic() - started:.2f}s")
    print(f"estate {nexus.API_BASE} · membership {MEMBERSHIP} · {SUFFIX} · "
          f"practice {PRACTICE} · ceiling {ceiling}s")
    print(f"{len(register)} funds across "
          f"{len({f[2] for f in register})} administrators\n")

    answered: list[tuple[str, str, float, str]] = []
    stalled: list[tuple[str, str, float]] = []
    unreached: list[tuple[str, str]] = []
    administrator = ""

    for name, fund, funder in register:
        if funder != administrator:
            administrator = funder
            print(f"{funder}")
        body = nexus_member.request(
            {"policy_number": MEMBERSHIP, "dependent_code": SUFFIX,
             "national_id": ""},
            practice_number=PRACTICE, funder_code=funder, fund_code=fund,
            system_identifier=creds.nexus_system_identifier,
            auth_key=creds.nexus_auth_key,
            test_indicator=nexus.test_indicator(),
            include_benefits=False)

        began = time.monotonic()
        try:
            reply = nexus_member.ask(body, timeout=ceiling)
            seconds = time.monotonic() - began
            said = (reply or {}).get("status") or "answered"
            answered.append((name, fund, seconds, str(said)))
            print(f"  {fund:<8} {seconds:6.2f}s  {said}")
        except nexus.NexusError as exc:
            seconds = time.monotonic() - began
            if exc.code == "SWITCH_TIMEOUT":
                stalled.append((name, fund, seconds))
                print(f"  {fund:<8} {seconds:6.2f}s  NO ANSWER")
            elif exc.code == "SWITCH_UNAVAILABLE":
                # THE CONNECTION NEVER REACHED THEM, so this is this machine's
                # network and not their fund. Neither answered nor stalled.
                unreached.append((name, fund))
                print(f"  {fund:<8} {seconds:6.2f}s  never reached them")
            else:
                answered.append((name, fund, seconds, exc.code))
                print(f"  {fund:<8} {seconds:6.2f}s  {exc.code}")

    print(f"\n{len(answered)} answered, {len(stalled)} held the connection "
          f"open past {ceiling}s, {len(unreached)} never reached them.")
    if answered:
        times = [s for _, _, s, _ in answered]
        print(f"answered in {min(times):.2f}s to {max(times):.2f}s, "
              f"median {statistics.median(times):.2f}s")
    if stalled:
        print("\nNo answer from:")
        for name, fund, _ in stalled:
            print(f"  {fund:<8} {name}")
    if unreached:
        print("\nNever reached (this machine's network, not their fund):")
        for name, fund in unreached:
            print(f"  {fund:<8} {name}")

    # WHICH ADMINISTRATORS ARE WHOLLY DOWN, because that is who gets rung. A
    # fund is a route; an administrator is a telephone number.
    by_funder: dict[str, list[bool]] = {}
    for name, fund, _, _ in answered:
        by_funder.setdefault(_funder_of(register, fund), []).append(True)
    for name, fund, _ in stalled:
        by_funder.setdefault(_funder_of(register, fund), []).append(False)
    whole = [f for f, results in by_funder.items() if not any(results)]
    part = [f for f, results in by_funder.items()
            if any(results) and not all(results)]
    if whole:
        print(f"\nAnswering on nothing at all: {', '.join(sorted(whole))}")
    if part:
        print(f"Answering on some funds and not others: {', '.join(sorted(part))}")
    if not whole and not part:
        print("\nEvery administrator answered on every fund.")
    return 0


def _funder_of(register: list[tuple[str, str, str]], fund: str) -> str:
    for _, code, funder in register:
        if code == fund:
            return funder
    return fund


if __name__ == "__main__":
    raise SystemExit(main())
