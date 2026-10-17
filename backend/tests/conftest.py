"""Nothing in the test suite talks to a real switch.

WHY THIS APPEARED

Until the NH263 credentials existed on a workstation, a test that forgot to
stub the network was harmless: `Credentials.require()` refused, the test failed
with "this pharmacy has not been given its Nexus credentials", and the mistake
was obvious. With credentials in `~/.rx5000/secrets.env` - which `config.py`
loads into the environment for every entry point - the same forgotten stub
reaches `iams.peek.health263.co.zw` instead, and in the worst case files a
claim for a member who does not exist.

So the variables are cleared for the whole session. A test that wants them sets
them itself, which every Nexus test already does, and one that forgets fails
the way it used to.

WHAT THIS DOES NOT COVER

Running a test file directly - `python tests/test_nexus_claim.py`, which is how
this project's guards are usually run - does not load conftest.py. The tests
that matter install their own stub over `urllib.request.urlopen` before the
first call and restore it afterwards, which is the real protection; this is the
belt as well as the braces, for pytest and for whatever runs the suite next.
"""
import os

import pytest

#: Anything that could reach a counterparty for real.
LIVE = ("NEXUS_", "PAYNOW_", "CLOUDESD_", "ZIMRA_")


@pytest.fixture(scope="session", autouse=True)
def _no_live_switch():
    held = {name: value for name, value in os.environ.items()
            if name.startswith(LIVE)}
    for name in held:
        os.environ.pop(name, None)
    # And belt-and-braces on the one that decides between a rehearsal and a
    # filing: absent means test, and absent is what it now is.
    os.environ.pop("NEXUS_LIVE_CLAIMS", None)
    yield
    os.environ.update(held)
