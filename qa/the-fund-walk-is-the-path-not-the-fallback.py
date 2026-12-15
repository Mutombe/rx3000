"""The fund a claim is routed and priced by is NAMED, never drawn.

WHY THIS GUARD EXISTS, AND WHY THE ONE BESIDE IT WAS NOT ENOUGH

`a-society-with-several-funds-is-asked-fund-by-fund` proves the walk works.
It calls `_each_fund_by_name` DIRECTLY. So it could not see, and did not see,
that the walk was wired into a failure branch and almost never ran.

`the_fund_they_answer_on` asked NH263 with the administrator and NO fund code
first, and trusted the fund in the reply. Their platform does not resolve the
fund: measured against production on 14 December 2026, one membership asked
that way sixteen times in an afternoon answered FMFUZW thirteen times (nobody),
FLMUZW twice (ACTIVE) and FLMSZW once (TERMINATED). It picks one, and a
different one from session to session.

That drawn fund went into `patients.funder_fund_code` - a column whose whole
meaning is "the fund their own platform named" - and `claim_switch.named_fund`
hands it to BOTH the routing and the money. So which vault a claim went to and
which currency it was denominated in were decided by a coin toss. At Care
Xpress 404 of 754 patients carrying a discovered fund had its currency
contradict their own scheme row: CELLMED USD MANUAL members claimed in ZiG,
FMH USD MANUAL members sent to FIRST MUTUAL HEALTH ZWG. The dispensary
reported it as "we are billing ZWL on USD and USD on ZWL".

It is the other report too. A 411 "no beneficiary matched" whose body still
names the member is this fault: they were asked about a fund the member is not
on and answered about that fund, and the counter read it as a verdict on a
person whose cover is live.

So this guard asks the question the other one cannot: GIVEN A MULTI-FUND
ADMINISTRATOR, DOES THE CODE THAT ACTUALLY RUNS NAME THE FUNDS? It drives
`the_fund_they_answer_on`, the real entry point, with a platform that behaves
as production does - answering the administrator-only ask with a plausible
WRONG fund, and answering truthfully when a fund is named.

    python -E qa/the-fund-walk-is-the-path-not-the-fallback.py
    python -E qa/the-fund-walk-is-the-path-not-the-fallback.py --plant
"""
import io
import os
import pathlib
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.services import fund_discovery, nexus, nexus_member  # noqa: E402

#: One administrator, three funds, and the member is on exactly one of them.
#: FLMUZW is the truth. FMFUZW is what their platform volunteers when asked
#: with the administrator alone - a real fund of the same administrator, in
#: the other currency, which is what makes the fault invisible.
TRUTH = "FLMUZW"
DRAWN = "FMFUZW"
HOLDS = {"FLMUZW": "A", "FLMSZW": "T"}


class _Creds:
    FOR_LOOKUP = ()
    nexus_system_identifier = "RX5000"
    nexus_auth_key = "k"

    def require(self, _what):
        return None


class _NoDb:
    def commit(self): return None
    def rollback(self): return None


def _platform(asked: list):
    """Their platform: truthful when named, a lottery when it is not."""
    def request(member, **kw):
        return {"fund": (kw.get("fund_code") or "").strip().upper(),
                "suffix": member.get("dependent_code") or ""}

    def ask(body, timeout=0):
        named = body["fund"]
        asked.append(named)
        if not named:
            # THE ADMINISTRATOR-ONLY ASK. Their platform picks a fund itself
            # and answers about that one. Here it picks the wrong one and
            # finds the member on it, which is the case that fooled us: the
            # reply looks like a complete, successful lookup.
            return {"data": {"fundCode": DRAWN, "status": "S", "messages": [],
                             "dependants": [{"suffix": body["suffix"],
                                             "firstName": "A",
                                             "surname": "MEMBER",
                                             "status": "A"}]}}
        status = HOLDS.get(named)
        deps = ([] if status is None else
                [{"suffix": body["suffix"], "firstName": "A",
                  "surname": "MEMBER", "status": status}])
        return {"data": {"fundCode": named, "dependants": deps,
                         "status": "S" if deps else "F", "messages": []}}
    return request, ask


def _run() -> tuple[str, list]:
    asked: list[str] = []
    request, ask = _platform(asked)
    keep = (nexus_member.request, nexus_member.ask, nexus.Credentials,
            fund_discovery.gateway.record,
            fund_discovery.gateway.new_transaction_id)
    nexus_member.request, nexus_member.ask = request, ask
    nexus.Credentials = _Creds
    fund_discovery.gateway.record = lambda *a, **k: None
    fund_discovery.gateway.new_transaction_id = lambda: "T1"
    try:
        got = fund_discovery.the_fund_they_answer_on(
            _NoDb(), funder_code="FLIMAS", administrator="Fidelity Life",
            policy="a membership this pharmacy holds", suffix="01",
            national="", practice="270822")
    finally:
        (nexus_member.request, nexus_member.ask, nexus.Credentials,
         fund_discovery.gateway.record,
         fund_discovery.gateway.new_transaction_id) = keep
    return got, asked


def _run_with(holds: dict, fail: set = frozenset()):
    """Drive the real entry point against a platform of our own choosing."""
    global HOLDS
    keep_holds = HOLDS
    HOLDS = holds
    asked: list[str] = []
    request, ask = _platform(asked)

    def flaky(body, timeout=0):
        if body["fund"] in fail:
            raise RuntimeError("their gate dropped the connection")
        return ask(body, timeout=timeout)

    keep = (nexus_member.request, nexus_member.ask, nexus.Credentials,
            fund_discovery.gateway.record,
            fund_discovery.gateway.new_transaction_id)
    nexus_member.request, nexus_member.ask = request, flaky
    nexus.Credentials = _Creds
    fund_discovery.gateway.record = lambda *a, **k: None
    fund_discovery.gateway.new_transaction_id = lambda: "T1"
    try:
        return fund_discovery.the_fund_they_answer_on(
            _NoDb(), funder_code="FLIMAS", administrator="Fidelity Life",
            policy="a membership this pharmacy holds", suffix="01",
            national="", practice="270822")
    finally:
        (nexus_member.request, nexus_member.ask, nexus.Credentials,
         fund_discovery.gateway.record,
         fund_discovery.gateway.new_transaction_id) = keep
        HOLDS = keep_holds


def faults() -> list[str]:
    said: list[str] = []
    got, asked = _run()

    # ---- A LOOKUP THAT CANNOT TELL THE FUNDS APART SAYS NOTHING ---------
    #
    # Measured against their production service on 15 December 2026: asked
    # about ONE membership with each fund NAMED, all thirteen of First
    # Mutual's funds answered ACTIVE, twice over. Their endpoint does not
    # discriminate by fund for that administrator. Taking the first of
    # thirteen in register order is the same guess the administrator-only
    # call was making, and it picked a ZiG fund for a member of an FMH USD
    # scheme - the dispensary's report word for word.
    everywhere = _run_with({"FLMUZW": "A", "FLMSZW": "A", "FMFUZW": "A"})
    if everywhere:
        said.append(
            f"Every fund of the administrator answered ACTIVE and the lookup "
            f"still named one ({everywhere}). It cannot know which; naming "
            f"one anyway writes a guess into the column that decides both "
            f"the vault a claim reaches and the money it is denominated in.")

    # ---- AND NEITHER DOES ONE THAT COULD NOT REACH THEM ALL ------------
    #
    # A fund that never answered is missing from the count of holders, so a
    # walk where the other holders happened to fail makes the one that got
    # through look like the single discriminating answer. One Cimas
    # membership answered "-", "CTHUZW", "-" on three consecutive walks.
    patchy = _run_with({"FLMUZW": "A", "FMFUZW": "A"}, fail={"FMFUZW"})
    if patchy:
        said.append(
            f"A fund of the family never answered and the lookup named one "
            f"anyway ({patchy}). The count of holders it reasoned from was "
            f"incomplete, which is how the same card answers differently on "
            f"two consecutive walks.")

    # ---- THE FUNDS ARE NAMED BY THE PATH THAT ACTUALLY RUNS -------------
    if not [f for f in asked if f]:
        said.append(
            "The entry point named no fund at all. Asked with the "
            "administrator alone their platform picks one of that "
            "administrator's funds and picks a different one next session, "
            "so the fund a claim is routed and priced by is drawn rather "
            "than established.")
    for fund in (TRUTH, "FLMSZW"):
        if fund not in asked:
            said.append(
                f"{fund} was never named by the path that runs. A fund that "
                f"is not asked about cannot be ruled in or out, and the "
                f"member is on one of them.")

    # ---- AND THE DRAWN ANSWER IS NOT WHAT COMES BACK --------------------
    if got == DRAWN:
        said.append(
            f"The fund their platform volunteered ({DRAWN}) was trusted. "
            f"That is the coin toss: it is a real fund of the same "
            f"administrator in the other currency, so the claim is routed to "
            f"the wrong vault AND denominated in the wrong money, and both "
            f"facts agree with each other so nothing looks wrong.")
    elif got != TRUTH:
        said.append(
            f"The fund that holds this member in force is {TRUTH}; the "
            f"lookup answered {got!r}. The money and the routing both follow "
            f"this one value.")

    # ---- A FAILURE TO ASK IS NOT AN ANSWER ------------------------------
    if not hasattr(fund_discovery, "_COULD_NOT_ASK"):
        said.append(
            "There is no way left to tell 'we could not ask' from 'they hold "
            "this membership on none of them'. Collapsing the two sends a "
            "membership nobody could ask about to the administrator-only "
            "call, which answers with a fund drawn at random.")
    else:
        leak = fund_discovery._COULD_NOT_ASK
        if got == leak:
            said.append(
                "The private sentinel reached a caller. It would be written "
                "into patients.funder_fund_code and a claim routed at a fund "
                "by that name.")
    return said


PLANTS = [
    ("backend/app/services/fund_discovery.py",
     "    if walked != _COULD_NOT_ASK:",
     "    if False:",
     "the walk back in the failure branch",
     "was trusted"),
    ("backend/app/services/fund_discovery.py",
     '                fund_code=code,',
     '                fund_code="",',
     "the walk asking without naming a fund",
     "named no fund at all"),
    ("backend/app/services/fund_discovery.py",
     "        if standing == \"ACTIVE\":",
     "        if standing == \"NOPE\":",
     "the fund that pays not winning",
     "holds this member in force"),
    ("backend/app/services/fund_discovery.py",
     "    if len(in_force) == 1:",
     "    if len(in_force) >= 1:",
     "naming one when they all answer alike",
     "still named one"),
    ("backend/app/services/fund_discovery.py",
     "    if never_answered:",
     "    if False:",
     "naming one from an incomplete walk",
     "never answered and the lookup named one"),
]


def plant() -> int:
    bad = 0
    for rel, find, hurt_with, label, must_say in PLANTS:
        path = ROOT / rel
        original = io.open(path, encoding="utf-8", newline="").read()
        if original.count(find) != 1:
            print(f"{label:<44} COULD NOT PLANT")
            bad += 1
            continue
        io.open(path, "w", encoding="utf-8", newline="").write(
            original.replace(find, hurt_with))
        try:
            out = subprocess.run(
                [sys.executable, "-E", str(pathlib.Path(__file__).resolve())],
                capture_output=True, text=True, cwd=str(ROOT),
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
            seen = must_say in (out.stdout + out.stderr)
            print(f"{label:<44} {'seen' if seen else 'MISSED'}")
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
        print("ok  the path that runs names every fund of the administrator, "
              "and the one that pays wins")
    raise SystemExit(1 if found else 0)
