"""A till keeps itself current, and the estate can see which ones have.

WHY THIS GUARD EXISTS

One branch's tills were several releases behind another's, and nobody could
say why or even which ones. Three separate things made that possible, and all
three had to be true at once.

1.  UPDATING TOOK FIVE ACTS BY A TILL OPERATOR. Notice a chip in the top bar,
    open it, press Download, wait for six megabytes, press Install and
    restart. Mid-shift, with somebody at the counter, for something that does
    nothing for the customer in front of them. They did not do it, and that
    was the right decision every single time it was put to them.

    The rule it came from is sound and is KEPT: nothing installs itself in the
    middle of a day, because a till restarting during a sale is worse than a
    till running last month's version. What was wrong was applying that to
    LAUNCH, the one moment when there cannot be a sale, nothing is on screen,
    and nobody has even signed in. It now fetches without being asked - bytes
    onto a disk interrupt nobody - and installs within a few minutes of the
    window opening. After that it waits to be asked, exactly as before.

2.  NOTHING INSTALLED WHAT HAD NOT ARRIVED. A download that failed left the
    install to throw on a file that was not there, and the till reported "the
    update could not be installed" about a download that was what really
    failed. The download says whether it worked.

3.  AND NOTHING ANYWHERE REPORTED A VERSION. Not a report, not a log, not a
    column. A till whose update check had been failing silently for five
    releases looked exactly like one that updated this morning - the check is
    deliberately quiet, so there was nothing to tell them apart. The sign-in
    now says what the application is, and the note carries the shop AND THE
    BRANCH, because "which of our tills are behind" is a question about one
    branch and a row that cannot name one cannot answer it.

    That note is written DURING sign-in, when there is no tenant in force
    yet, so it must say which pharmacy it belongs to. Left to be inherited it
    landed with none - "invisible to every tenant", in the tenancy layer's own
    words - which would have made the whole measurement worthless.

AND SEPARATELY: A CLAIM BEING RECORDED DOES NOT ASK FOR A FINGERPRINT. A print
is how a funder verifies the member on a claim we are SENDING: it rides on the
message. A manual claim is not sent - it was answered on their portal, over
the telephone or on paper, and this screen writes down what they said. The
counter was being stopped by a sensor to record a claim settled days earlier.

    python -E qa/a-till-updates-itself-and-says-what-it-is.py
    python -E qa/a-till-updates-itself-and-says-what-it-is.py --plant
"""
import io
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
HOOK = ROOT / "frontend" / "src" / "hooks" / "useAppUpdate.ts"
LOGIN = ROOT / "frontend" / "src" / "pages" / "Login.tsx"
CONSOLE = ROOT / "frontend" / "src" / "pages" / "Dispense.tsx"
AUDIT = ROOT / "backend" / "app" / "audit.py"
SCHEMAS = ROOT / "backend" / "app" / "schemas.py"
AUTH = ROOT / "backend" / "app" / "routers" / "auth_router.py"


def _read(path: pathlib.Path) -> str:
    return io.open(path, encoding="utf-8", newline="").read()


def faults() -> list[str]:
    said: list[str] = []
    hook = _read(HOOK)

    # 1. IT FETCHES WITHOUT BEING ASKED, AND INSTALLS AT LAUNCH.
    if "const got = await download();" not in hook:
        said.append(
            "The till no longer fetches an update without being asked, so "
            "taking a release is back to five acts by a till operator "
            "mid-shift - which is how one branch ended up several versions "
            "behind another.")
    if "Date.now() - launched.current < QUIET_MS" not in hook:
        said.append(
            "The till no longer installs at launch. That was the one moment "
            "a restart costs nobody anything - no sale, nothing on screen, "
            "nobody signed in - and without it the update sits on the disk "
            "waiting for somebody to choose to be interrupted.")
    # ...and the rule it came from must still hold for the rest of the day.
    if "QUIET_MS" not in hook or "3 * 60 * 1000" not in hook:
        said.append(
            "The quiet window is gone or unbounded. Without a bound, a slow "
            "download started at launch can restart a till an hour into the "
            "morning, which is the exact thing the old rule existed to stop.")

    # 2. NOTHING IS INSTALLED THAT DID NOT ARRIVE.
    if "if (!got) return;" not in hook:
        said.append(
            "An install can run after a download that failed. It throws on a "
            "file that is not there, and the till reports that the update "
            "could not be installed about a download that was what failed.")
    if "Promise<boolean>" not in hook:
        said.append(
            "The download no longer says whether the bytes arrived, so "
            "whether to install has to be guessed from a stage that is set "
            "by both paths.")

    # 3. THE SIGN-IN SAYS WHAT THE TILL IS RUNNING, AND WHERE.
    if "app_version: str = \"\"" not in _read(SCHEMAS):
        said.append(
            "The sign-in no longer accepts a version, so nothing in the "
            "product knows what any till is running and 'which of ours are "
            "behind' has no answer anywhere.")
    if "Signed in on RX5000" not in _read(AUTH):
        said.append(
            "The sign-in no longer records the version it was told, so the "
            "till reports it and nobody can read it back.")
    if "app_version: await tillVersion()" not in _read(LOGIN):
        said.append(
            "The till no longer sends its version when signing in.")
    audit = _read(AUDIT)
    if 'pharmacy_id=getattr(actor, "pharmacy_id", None)' not in audit:
        said.append(
            "A note no longer says which pharmacy it belongs to. Written "
            "during sign-in there is no tenant in force to inherit one, so "
            "the row lands with none and is - in the tenancy layer's own "
            "words - invisible to every tenant.")
    if 'branch_id=getattr(actor, "branch_id", None)' not in audit:
        said.append(
            "A note no longer says which branch it belongs to, and 'which of "
            "our tills are behind' is a question about one branch.")

    # 4. RECORDING A CLAIM DOES NOT ASK FOR A FINGERPRINT.
    if ('const needsPrint = claiming && !manualClaim && signing?.mode === "sign";'
            not in _read(CONSOLE)):
        said.append(
            "Recording a manual claim asks for a fingerprint again. A print "
            "rides on a claim we SEND; a manual claim is not sent - it was "
            "answered elsewhere and this writes down what they said - so the "
            "counter is stopped by a sensor to record something settled days "
            "ago.")
    return said


PLANTS = [
    (HOOK, "const got = await download();",
     "const got = true; void download;",
     "the till waiting to be asked again",
     "no longer fetches an update without being asked"),
    (HOOK, "Date.now() - launched.current < QUIET_MS",
     "false",
     "the update sitting on the disk for ever",
     "no longer installs at launch"),
    (HOOK, "if (!got) return;",
     "if (!got) { /* on */ }",
     "installing a download that failed",
     "can run after a download that failed"),
    (AUDIT, 'pharmacy_id=getattr(actor, "pharmacy_id", None)',
     "status_code=200",
     "the note invisible to every tenant",
     "no longer says which pharmacy"),
    (CONSOLE, 'const needsPrint = claiming && !manualClaim && signing?.mode === "sign";',
     'const needsPrint = claiming && signing?.mode === "sign";',
     "a fingerprint asked for to record a claim",
     "asks for a fingerprint again"),
]


def plant() -> int:
    bad = 0
    for path, find, hurt_with, label, must_say in PLANTS:
        original = io.open(path, encoding="utf-8", newline="").read()
        if original.count(find) != 1:
            print(f"{label:<46} COULD NOT PLANT")
            bad += 1
            continue
        io.open(path, "w", encoding="utf-8", newline="").write(
            original.replace(find, hurt_with))
        try:
            out = subprocess.run(
                [sys.executable, "-E", str(pathlib.Path(__file__).resolve())],
                capture_output=True, text=True, cwd=str(ROOT),
                env={**__import__("os").environ,
                     "PYTHONDONTWRITEBYTECODE": "1"})
            seen = must_say in (out.stdout + out.stderr)
            print(f"{label:<46} {'seen' if seen else 'MISSED'}")
            bad += 0 if seen else 1
        finally:
            io.open(path, "w", encoding="utf-8", newline="").write(original)
    return 1 if bad else 0


if __name__ == "__main__":
    if "--plant" in sys.argv:
        raise SystemExit(plant())
    found = faults()
    for line in found:
        print(" - " + line)
    if not found:
        print("ok  a till takes a release at launch, installs only what "
              "arrived, and says what it is running and where")
    raise SystemExit(1 if found else 0)
