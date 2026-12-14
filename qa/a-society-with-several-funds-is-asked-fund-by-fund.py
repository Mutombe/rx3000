"""One administrator's funds are asked by name, and the one that pays wins.

WHY THIS GUARD EXISTS

`fund_discovery.the_fund_they_answer_on` asked NH263 with the ADMINISTRATOR and
no fund code, on the documented promise that their platform resolves the fund
itself. It does not. Measured against their PRODUCTION service on 14 December
2026, FLIMAS membership a membership this pharmacy holds under 01, asked that way sixteen times in
one afternoon:

    FMFUZW   thirteen times   no beneficiary at all
    FLMUZW   twice            the patient on our record, ACTIVE
    FLMSZW   once             the patient on our record, TERMINATED

It picks a fund, and a different one from session to session. So the same card
answered "unknown", "active" and "terminated" inside one afternoon, and a
counter was told their patient had no beneficiary on a membership the funder
holds and calls ACTIVE - while the screen printed that patient's own name
underneath, off our own record. That is the contradiction that was reported.

Asked with each fund code NAMED, the same calls answer the same way every time.

AND THE FIRST HIT IS NOT THE ANSWER. The same person is on two of that
administrator's funds: FLMSZW holds him TERMINATED, FLMUZW holds him ACTIVE.
Register order puts the terminated one first, so taking the first hit turned
a patient with cover away.

    python -E qa/a-society-with-several-funds-is-asked-fund-by-fund.py
    python -E qa/a-society-with-several-funds-is-asked-fund-by-fund.py --plant
"""

from __future__ import annotations

import io
import os
import pathlib
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

#: A FILE, NOT `:memory:`. An in-memory SQLite engine is built on a
#: SingletonThreadPool, which refuses the `max_overflow` this app passes, so
#: importing `gateway` fails before a single assertion runs.
_SCRATCH = pathlib.Path(os.environ.get("SCRATCH", ".")) / "fund-walk-guard.sqlite"
if _SCRATCH.exists():
    _SCRATCH.unlink()
os.environ.setdefault("DATABASE_URL", "sqlite:///%s" % _SCRATCH.as_posix())
os.environ.setdefault("SECRET_KEY", "guard")

from app.services import fund_discovery, nexus, nexus_member    # noqa: E402

WALKER = BACKEND / "app" / "services" / "fund_discovery.py"

#: What the funder answers, keyed by the fund we name. Exactly what NH263's
#: production service returned for FLIMAS a membership this pharmacy holds / 01 on 14 December 2026.
ANSWERS = {
    "FLMSZW": "T",   # holds him, terminated - and FIRST in register order
    "FLMUZW": "A",   # holds him, in force
    "FMFUZW": None,  # holds nobody
}


class _Creds:
    #: The real class carries this as the set of fields a lookup needs, and
    #: the walker reads it off the CLASS - so a stand-in without it raises
    #: before a single funder is asked, and the guard passes by accident.
    FOR_LOOKUP = ()
    nexus_system_identifier = "RX5000"
    nexus_auth_key = "k"

    def require(self, _what):
        return None


def _fake_switch(asked: list):
    """Stand in for their platform, answering per fund as production does."""
    def request(member, **kw):
        return {"fund": (kw.get("fund_code") or "").strip().upper(),
                "suffix": member.get("dependent_code") or ""}

    def ask(body, timeout=0):
        asked.append(body["fund"])
        status = ANSWERS.get(body["fund"], None)
        deps = ([] if status is None else
                [{"suffix": body["suffix"], "firstName": "A",
                  "surname": "MEMBER", "status": status}])
        return {"data": {"fundCode": body["fund"], "dependants": deps,
                         "status": "S" if deps else "F", "messages": []}}
    return request, ask


def faults() -> list[str]:
    said: list[str] = []
    asked: list[str] = []
    request, ask = _fake_switch(asked)

    keep = (nexus_member.request, nexus_member.ask, nexus.Credentials,
            fund_discovery.gateway.record, fund_discovery.gateway.new_transaction_id)
    nexus_member.request, nexus_member.ask = request, ask
    nexus.Credentials = _Creds
    fund_discovery.gateway.record = lambda *a, **k: None
    fund_discovery.gateway.new_transaction_id = lambda: "T1"

    class _NoDb:
        def commit(self): return None
        def rollback(self): return None

    try:
        got = fund_discovery._each_fund_by_name(
            _NoDb(), funder_code="FLIMAS", administrator="Fidelity Life",
            policy="a membership this pharmacy holds", suffix="01", national="", practice="270822",
            deadline=time.monotonic() + 60)
    finally:
        (nexus_member.request, nexus_member.ask, nexus.Credentials,
         fund_discovery.gateway.record,
         fund_discovery.gateway.new_transaction_id) = keep

    # ---- EVERY FUND IS NAMED, NOT LEFT TO THEIR PLATFORM ----------------
    if not asked:
        said.append(
            "No fund was named at all. Asked with the administrator alone, "
            "their platform picks one of that administrator's funds and picks "
            "a different one next session - the same card then answers "
            "unknown, active and terminated inside an afternoon.")
    for fund in ("FLMSZW", "FLMUZW"):
        if fund not in asked:
            said.append(f"{fund} was never asked, so a member held there is "
                        f"reported as a member nobody can find.")

    # ---- AND THE ONE THAT WILL PAY IS THE ONE REPORTED -------------------
    if got != "FLMUZW":
        said.append(
            f"The fund reported was {got or 'none'}, not FLMUZW. FLMSZW holds "
            f"this person TERMINATED and comes first in the register; FLMUZW "
            f"holds the same person ACTIVE. Reporting the first hit turns away "
            f"a patient whose funder will pay.")

    # ---- A MEMBERSHIP NO FUND HOLDS STILL ANSWERS NOTHING ---------------
    asked.clear()
    request, ask = _fake_switch(asked)
    keep2 = (nexus_member.request, nexus_member.ask, nexus.Credentials,
             fund_discovery.gateway.record,
             fund_discovery.gateway.new_transaction_id)
    nexus_member.request = request
    nexus_member.ask = lambda body, timeout=0: {
        "data": {"fundCode": body["fund"], "dependants": [], "status": "F",
                 "messages": []}}
    nexus.Credentials = _Creds
    fund_discovery.gateway.record = lambda *a, **k: None
    fund_discovery.gateway.new_transaction_id = lambda: "T2"
    try:
        nobody = fund_discovery._each_fund_by_name(
            _NoDb(), funder_code="FLIMAS", administrator="Fidelity Life",
            policy="a membership one digit out from it", suffix="01", national="", practice="270822",
            deadline=time.monotonic() + 60)
    finally:
        (nexus_member.request, nexus_member.ask, nexus.Credentials,
         fund_discovery.gateway.record,
         fund_discovery.gateway.new_transaction_id) = keep2
    if nobody:
        said.append(
            f"A membership no fund of theirs holds came back as {nobody}. "
            "That number was one digit out from a real one, and naming a fund "
            "for it would file a claim against a society that never had them.")

    # ---- THE CLOCK STILL STOPS IT ---------------------------------------
    asked.clear()
    request, ask = _fake_switch(asked)
    keep3 = (nexus_member.request, nexus_member.ask, nexus.Credentials,
             fund_discovery.gateway.record,
             fund_discovery.gateway.new_transaction_id)
    nexus_member.request, nexus_member.ask = request, ask
    nexus.Credentials = _Creds
    fund_discovery.gateway.record = lambda *a, **k: None
    fund_discovery.gateway.new_transaction_id = lambda: "T3"
    try:
        fund_discovery._each_fund_by_name(
            _NoDb(), funder_code="FLIMAS", administrator="Fidelity Life",
            policy="a membership this pharmacy holds", suffix="01", national="", practice="270822",
            deadline=time.monotonic() - 1)
    finally:
        (nexus_member.request, nexus_member.ask, nexus.Credentials,
         fund_discovery.gateway.record,
         fund_discovery.gateway.new_transaction_id) = keep3
    if asked:
        said.append(
            "The walk asked a funder with the budget already spent. There is "
            "a patient at the counter, and a complete answer nobody waits for "
            "is worth less than the partial one already in hand.")
    return said


def plant() -> int:
    """Put each fault back and check the guard still sees it."""
    ok = True
    original = io.open(WALKER, encoding="utf-8", newline="").read()

    def run(label: str, word: str) -> bool:
        out = subprocess.run(
            [sys.executable, "-E", str(pathlib.Path(__file__).resolve())],
            capture_output=True, text=True, cwd=str(ROOT),
            # A PLANTED MODULE MUST NOT BE CACHED. The bytecode outlives the
            # restore and the next honest run fails on correct source.
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        seen = word in (out.stdout + out.stderr)
        print(f"{label:<50} {'seen' if seen else 'MISSED'}")
        return seen

    plants = [
        # Back to taking the first fund that holds them at all.
        ("the first fund that holds them, in force or not",
         '        if standing == "ACTIVE":\n            return code',
         '        return code',
         "turns away"),
        # Back to trusting their platform to pick the fund.
        ("the walk never opens",
         "    family = [f for f in nexus_funders.FUNDS\n"
         "              if (f[2] or \"\").upper() == funder_code]",
         "    family = []",
         "never asked"),
        # The clock no longer stops it.
        ("the budget ignored",
         "        if time.monotonic() >= deadline:",
         "        if False:",
         "budget already spent"),
    ]
    for label, find, put, word in plants:
        for nl in ("\r\n", "\n"):
            f, p_ = find.replace("\n", nl), put.replace("\n", nl)
            if original.count(f) == 1:
                hurt = original.replace(f, p_)
                break
        else:
            print(f"{label:<50} COULD NOT PLANT")
            ok = False
            continue
        io.open(WALKER, "w", encoding="utf-8", newline="").write(hurt)
        try:
            ok = run(label, word) and ok
        finally:
            io.open(WALKER, "w", encoding="utf-8", newline="").write(original)
    return 0 if ok else 1


if __name__ == "__main__":
    if "--plant" in sys.argv:
        raise SystemExit(plant())
    bad = faults()
    for line in bad:
        print(" - " + line)
    print("ok  each of a society's funds is named, and the one that pays wins"
          if not bad else "")
    raise SystemExit(1 if bad else 0)
