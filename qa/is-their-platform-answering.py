"""Which of NH263's endpoints are answering, and how fast, right now.

"Member lookup is slow" and "their platform is slow" are different problems
with different people to ring, and from a counter they look identical. This
asks every door in turn and times each one.

NOTHING IS FILED. Every probe here is either a read or a body their own
validator refuses before anything is written:

  sign-in     a password grant. Reads nothing, writes nothing.
  lookup      a member enquiry, which is a question by definition. Two of
              them, on two funds, because a fund that is slow is not the same
              finding as a platform that is slow.
  verify      their biometric endpoint with no print in the body. Refused at
              validation; no vault is touched and no match is recorded.
  claim       /api/claim/process with an empty request. Refused at validation.
              A claim with no service items cannot adjudicate to anything, so
              there is nothing for it to file even if their validator let it
              through, and the test indicator is set besides.

A REFUSAL IS A PASS HERE. The question is not whether they like the body; it
is whether they answer at all and how long they take about it. An endpoint
that refuses in two seconds is healthy. One that holds the connection for
sixty and then says nothing is the fault being chased.

RUN IT AS:

    python -E qa/is-their-platform-answering.py <env-file> [rounds]

from inside `backend/`. The env file is a `KEY=value` list holding the NEXUS_*
credentials; nothing from it is ever printed.
"""
import os
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path.cwd()))

os.environ.setdefault(
    "DATABASE_URL",
    "sqlite:///" + str(Path(os.environ.get("TEMP", ".")) / "platform-probe.sqlite"))

#: The beneficiary the UAT enrolled, and the fund it was enrolled under.
MEMBERSHIP = "118705931"
SUFFIX = "02"
#: Care Xpress. Theirs, and the only practice number this probe may quote.
PRACTICE = "270822"

#: Which funds to ask about. BonVie is the one every UAT test ran on; First
#: Mutual is the one the counter reports as slower still.
FUNDS = [("BonVie Medical Aid Scheme", "BONVZW", "BONVMA"),
         ("First Mutual Health ZWG", "FMHZW", "FMH")]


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


def timed(what: str, call) -> float:
    """Run it, say how long it took and what came back. Never raises."""
    import app.services.nexus as nexus

    started = time.monotonic()
    try:
        reply = call()
        seconds = time.monotonic() - started
        said = (reply or {}).get("status") or "answered"
        print(f"  {what:<28} {seconds:6.2f}s  {said}")
    except nexus.NexusError as exc:
        seconds = time.monotonic() - started
        # Their refusal in their own words, cut short: the timing is the point
        # and a three-sentence business reason buries it.
        note = (exc.detail or "").strip()
        if len(note) > 70:
            note = note[:67] + "..."
        print(f"  {what:<28} {seconds:6.2f}s  {exc.code} · {note}")
    except Exception as exc:                                   # noqa: BLE001
        seconds = time.monotonic() - started
        print(f"  {what:<28} {seconds:6.2f}s  BROKE · {type(exc).__name__}: {exc}")
    return time.monotonic() - started


def main() -> int:
    rounds = 2
    if len(sys.argv) > 1 and sys.argv[1] not in ("-h", "--help"):
        print(f"{load(Path(sys.argv[1]))} values read from the env file. "
              f"None of them printed.")
    if len(sys.argv) > 2:
        rounds = max(1, int(sys.argv[2]))

    from app.services import nexus, nexus_biometric, nexus_member  # noqa: E402

    creds = nexus.Credentials()
    missing = [n for n in nexus.Credentials.FOR_LOOKUP
               if not getattr(creds, n.lower(), "")]
    if missing:
        print("Cannot ask. These are not set: " + ", ".join(missing))
        return 2

    print(f"estate  {nexus.API_BASE}")
    print(f"ceiling {nexus.CALL_TIMEOUT}s on a call, nothing filed, "
          f"test indicator {nexus.test_indicator()}\n")

    nexus.forget_token()
    print("sign-in")
    timed("oauth2/token", nexus.headers)

    for n in range(1, rounds + 1):
        print(f"\nround {n}")
        for name, fund, funder in FUNDS:
            body = nexus_member.request(
                {"policy_number": MEMBERSHIP, "dependent_code": SUFFIX,
                 "national_id": ""},
                practice_number=PRACTICE, funder_code=funder, fund_code=fund,
                system_identifier=creds.nexus_system_identifier,
                auth_key=creds.nexus_auth_key,
                test_indicator=nexus.test_indicator())
            timed(f"lookup · {name[:18]}", lambda b=body: nexus_member.ask(b))

        # THEIR VALIDATOR, NOT THEIR ADJUDICATOR. An empty request is refused
        # before anything is written, and the refusal is the proof the door
        # opens at all.
        timed("verify · empty body",
              lambda: nexus.call(nexus_biometric.VERIFY_PATH, {"request": {}}))
        timed("claim · empty body",
              lambda: nexus.call("/api/claim/process", {"request": {}}))

    print("\nA refusal that arrives quickly is a healthy door. A call that "
          f"holds for {nexus.CALL_TIMEOUT}s and says nothing is not.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
