"""A claim is denominated in the money of the fund it is actually sent to.

    python -E qa/a-claim-is-priced-in-the-money-of-the-fund-it-reaches.py
    python -E qa/a-claim-is-priced-in-the-money-of-the-fund-it-reaches.py --plant

WHY THIS EXISTS

    "she is saying that it returned as ZIG but her medical aid is USD, and
     thats very true, her medical aid is actually USD, did you mess up funder
     alignment"

Her medical aid is USD, and the funder alignment was indeed wrong - in the
money, not in the routing. Two different facts decided one claim:

  WHERE IT WENT  `claim_switch.route_in` prefers `patients.funder_fund_code`,
                 the fund the funder's own platform named for that membership,
                 above the aid's own links.
  WHAT IT SAID   `currency.for_a_patient` read the currency off the ACTIVE
                 FUNDER ROWS ON THE PATIENT'S MEDICAL AID.

NH263 register one scheme per currency, and their claim request carries NO
currency field at all - the fund decides what the figures mean. So a claim
routed to one vault and denominated in another's money asks for 35 times the
bill, or a 35th of it, and nothing on the wire can contradict it.

Measured on production, 9 December 2026: **39 patients at Care Xpress** were
routed to a fund in one money and priced in another.

  CLM261200081  the card is on FMGUZW, First Mutual's USD fund and the
                record on the FIRST MUTUAL HEALTH ZWG row, so a 26.00 USD
                script asked the USD vault for 910.00. Part-paid 136.74,
                then reversed.
  CLM261100213  the same shape, 490.00, and APPROVED.
  CLM261200039/040/046/048  the four read on 8 December as NH263 "echoing the
                wrong currency". Their echo was right and our record was
                wrong: those claims really had gone to US dollar funds.

So the fund is decided ONCE - `claim_switch.named_fund` - and the routing and
the money both ask it. This guard holds the two together.

WHAT IT CHECKS

  the named fund decides the money   - a USD card on a ZWG aid row prices USD
  and the other way round            - a ZWG card on a USD aid row prices ZWG
  routing and money agree            - the same fund answers both questions
  no answer falls back, together     - an unnamed fund uses the aid's rows and
                                       both halves fall through as one
  a fund we do not hold falls back   - a code the register has never seen
  an unpriceable currency is refused - no rate on record means the base code

Its own SQLite database. No network.
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import tempfile
from datetime import datetime

ROOT = pathlib.Path(__file__).resolve().parents[1]
# ONE FILE PER PROCESS: the plant runner is a subprocess and this parent holds
# its own engine; a shared name kills the child on PermissionError, and a
# crash exits non-zero, which reads as "caught".
SCRATCH = (pathlib.Path(tempfile.gettempdir())
           / f"rx-fund-money-{os.getpid()}.db")
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))
if SCRATCH.exists():
    SCRATCH.unlink()

from app import models, tenancy                                   # noqa: E402
from app.database import Base, engine, job_session                 # noqa: E402
from app.services import claim_switch, currency as cur             # noqa: E402

Base.metadata.create_all(engine)

#: The switch every fund here hangs off. NOT "SIMULATOR": both `route_in` and
#: `named_fund` deliberately ignore a fund whose switch goes nowhere, so a
#: fixture built on the simulator would test the fall-through and call it the
#: feature.
SWITCH = "HEALTH_263"


class Register:
    """One pharmacy, First Mutual twice - once per currency - and cards.

    THE REAL SHAPE, because the fault only exists where one administrator is
    registered twice. A fixture with one fund per scheme cannot produce it.
    """

    def __init__(self, db):
        self.db = db
        shop = models.Pharmacy(name="Rushinga Pharmacies")
        db.add(shop)
        db.commit()
        self.gid = shop.id
        tenancy.set_current_pharmacy(self.gid)
        # ZiG has to be priceable or every answer collapses to the base code
        # and the checks below would pass on a bug.
        db.add(models.ExchangeRate(currency_code="ZWG", units_per_base=35.0,
                                   effective_from=datetime(2026, 1, 1),
                                   pharmacy_id=self.gid))
        db.commit()

    def aid(self, name: str, code: str, ccy: str) -> int:
        # MedicalAid is not tenanted - the register is shared - and
        # `scheme_code` is not nullable.
        row = models.MedicalAid(name=name, scheme_code=code, currency_code=ccy)
        self.db.add(row)
        self.db.commit()
        return row.id

    def fund(self, aid_id: int, name: str, fund_code: str, ccy: str,
             switch: str = SWITCH, active: bool = True) -> int:
        # `funder_id` is the switch's own identifier for the organisation and
        # is not nullable; it plays no part in what is being tested here.
        row = models.Funder(funder_id=fund_code, medical_aid_id=aid_id,
                            name=name, switch_fund_code=fund_code,
                            switch_funder_code="FMH", switch_id=switch,
                            currency_code=ccy, active=active)
        self.db.add(row)
        self.db.commit()
        return row.id

    def card(self, aid_id: int, named: str | None, who: str = "FIRST"):
        row = models.Patient(first_name=who, last_name="MAKONI",
                             medical_aid_id=aid_id, medical_aid_number="14305110",
                             dependent_code="01",
                             funder_fund_code=(named or ""),
                             pharmacy_id=self.gid)
        self.db.add(row)
        self.db.commit()
        return row


def checks() -> list[str]:
    wrong: list[str] = []
    # `job_session` and not a bare `SessionLocal`: the tenant stamp is
    # registered per session, and rows written without it carry no pharmacy.
    db = job_session()
    reg = Register(db)

    usd_aid = reg.aid("FMH USD MANUAL", "FMHUSA", "USD")
    zwg_aid = reg.aid("FIRST MUTUAL HEALTH ZWG", "FMHZWA", "ZWG")
    reg.fund(usd_aid, "FMH GOLD USD", "FMGUZW", "USD")
    reg.fund(zwg_aid, "FIRST MUTUAL HEALTH", "FMHZW", "ZWG")

    def say(ok: bool, what: str) -> None:
        print(("  OK   " if ok else "   X   ") + what)
        if not ok:
            wrong.append(what)

    def both(patient) -> tuple[str, str]:
        """What the money says, and what the fund the claim reaches says."""
        money = cur.for_a_patient(db, patient)
        route = claim_switch.route_in(db, patient, money)
        reached = ((route.funder.currency_code or "").upper()
                   if route.funder is not None else "")
        return money, reached

    # ----- THE HEADLINE: a USD card on the ZWG row ---------------------
    theirs = reg.card(zwg_aid, "FMGUZW")
    money, reached = both(theirs)
    say(money == "USD",
        f"a USD card sitting on the ZWG row is priced in USD (got {money})")
    say(reached == "USD",
        f"and the claim reaches the USD fund (got {reached or 'nowhere'})")
    say(money == reached,
        f"so the money and the vault agree ({money} / {reached})")

    # ----- and the other way round ------------------------------------
    other = reg.card(usd_aid, "FMHZW", who="SECOND")
    money, reached = both(other)
    say(money == "ZWG",
        f"a ZWG card sitting on the USD row is priced in ZWG (got {money})")
    say(money == reached,
        f"and reaches the ZWG fund, so the two agree ({money} / {reached})")

    # ----- nobody asked: the aid's own rows, and both halves fall through
    nobody = reg.card(zwg_aid, "", who="UNASKED")
    money, reached = both(nobody)
    say(money == "ZWG",
        f"a card the funder has never been asked about uses the aid's own "
        f"fund (got {money})")
    say(money == reached,
        f"and the routing falls through with it ({money} / {reached})")

    # ----- a fund code this register has never heard of ----------------
    stranger = reg.card(zwg_aid, "NOSUCHFUND", who="STRANGER")
    money, reached = both(stranger)
    say(money == "ZWG",
        f"a fund the register does not hold falls back to the aid's own "
        f"(got {money})")
    say(money == reached,
        f"and again the two fall through together ({money} / {reached})")
    # AND THE SAME ON A US DOLLAR AID, which is the half that tells a genuine
    # fall-back apart from a fund invented on the spot: a fabricated row would
    # have to carry SOME currency, and on the ZiG aid above the two answers
    # look identical.
    foreign = reg.card(usd_aid, "NOSUCHFUND", who="FOREIGN")
    money, reached = both(foreign)
    say(money == "USD",
        f"and on a US dollar aid it does not acquire another money "
        f"(got {money})")

    # ----- a fund whose switch goes nowhere ----------------------------
    sim_aid = reg.aid("FMH SIMULATED", "FMHSIM", "USD")
    reg.fund(sim_aid, "FMH SIM", "FMSIMZ", "ZWG", switch="SIMULATOR")
    reg.fund(sim_aid, "FMH REAL USD", "FMREAL", "USD")
    simmed = reg.card(sim_aid, "FMSIMZ", who="SIMMED")
    money, reached = both(simmed)
    say(money == reached,
        f"a fund whose switch goes nowhere is ignored by BOTH halves "
        f"({money} / {reached})")

    # ----- a currency this shop cannot price --------------------------
    #
    # A claim in a money with no rate on record cannot be converted at all, so
    # the base code is the only safe answer and the claim waits. Checked last
    # because it needs a fund in a third currency.
    zar_aid = reg.aid("SOUTHERN HEALTH", "SHZAR", "ZAR")
    reg.fund(zar_aid, "SOUTHERN HEALTH ZAR", "SHZARZ", "ZAR")
    rand = reg.card(zar_aid, "SHZARZ", who="RAND")
    money, _reached = both(rand)
    say(money == cur.base_code(),
        f"a fund in a money with no rate on record falls back to the base "
        f"code (got {money})")

    db.close()
    wrong.extend(_an_unlinked_scheme_asks_the_register())
    return wrong


def report() -> int:
    wrong = checks()
    engine.dispose()
    SCRATCH.unlink(missing_ok=True)
    if wrong:
        print("\nA claim is not priced in the money of the fund it reaches:")
        for line in wrong:
            print("  - " + line)
        print("\nthe fund decides what the figures mean, because their claim "
              "carries no currency at all.")
        return 1
    print("\nok   the fund the funder named decides both where the claim goes "
          "and\n     what money it is in, and where there is no such fund "
          "both halves\n     fall back to the aid's own rows together")
    return 0


PLANTS = {
    # THE ONE THAT MATTERS, and the one that was live until 9 December 2026:
    # the money read off the aid's rows while the routing used the named fund.
    "the money read off the aid's rows, not the fund it reaches": (
        "backend/app/services/currency.py",
        "    theirs = named_fund(db, patient)\n"
        "    if theirs is not None and (theirs.currency_code or \"\").strip():\n"
        "        return _usable(db, (theirs.currency_code or \"\").upper())",
        "    theirs = None"),
    # And the mirror image: routing by the aid while the money uses the named
    # fund. Same wrong vault, arrived at from the other side.
    "the routing ignoring the fund the funder named": (
        "backend/app/services/claim_switch.py",
        "    theirs = named_fund(db, patient)\n"
        "    if theirs is not None:\n"
        "        return Route(funder=theirs, linked=True)",
        "    pass"),
    "a fund the register does not hold used anyway": (
        "backend/app/services/claim_switch.py",
        "    if theirs is None:\n        return None\n"
        "    adapter = gateway.ADAPTERS.get((theirs.switch_id or \"\").upper())",
        "    if theirs is None:\n"
        "        theirs = SimpleNamespace(currency_code=\"ZWG\",\n"
        "                                 switch_id=\"HEALTH_263\")\n"
        "    adapter = gateway.ADAPTERS.get((theirs.switch_id or \"\").upper())"),
    "a simulated fund taken as a real one by the money only": (
        "backend/app/services/currency.py",
        "    theirs = named_fund(db, patient)",
        "    from ..models import Funder as _F\n"
        "    theirs = (db.query(_F).filter(_F.switch_fund_code\n"
        "              == str(getattr(patient, 'funder_fund_code', '') or '')\n"
        "              .strip().upper()).first())"),
    "an unpriceable currency quoted anyway": (
        "backend/app/services/currency.py",
        "    if not code or code == base or code not in supported():\n"
        "        return base\n"
        "    try:\n"
        "        current_rate(db, code)\n"
        "    except CurrencyError:\n"
        "        return base\n"
        "    return code",
        "    return code or base"),
}


def plant() -> int:
    missed = []
    for name, (rel, old, new) in PLANTS.items():
        path = ROOT / rel
        original = path.read_bytes()
        text = original.decode("utf-8").replace("\r\n", "\n")
        if text.count(old) != 1:
            print("  ?? %s: the line to break was not found once (%d)"
                  % (name, text.count(old)))
            missed.append(name)
            continue
        try:
            path.write_text(text.replace(old, new, 1), encoding="utf-8")
            # A fresh process, and no bytecode: this one has already imported
            # the module being rewritten, and a cached .pyc outlives the
            # restore and fails the next honest run.
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            env.pop("DATABASE_URL", None)
            done = subprocess.run([sys.executable, "-E", __file__],
                                  capture_output=True, text=True,
                                  env=env, cwd=str(ROOT))
            if done.returncode == 0:
                print("  MISSED " + name)
                missed.append(name)
            else:
                print("  caught " + name)
        finally:
            path.write_bytes(original)
    print("%d/%d plants caught" % (len(PLANTS) - len(missed), len(PLANTS)))
    return 1 if missed else 0


def _an_unlinked_scheme_asks_the_register() -> list[str]:
    """A scheme row with no fund must not silently price in base.

    MEASURED at Care Xpress, 15 December 2026: 24 scheme rows carry 320
    patients and 355 filed claims while linking no fund at all. 137 of those
    patients sit on one of SEVEN PSMAS rows - two of them labelled USD - and
    NH263 publish exactly one PSMAS fund, PSMAZW, in ZiG. Falling through to
    the base currency denominated those claims in US dollars against a vault
    that settles in ZiG: the same financial fault as the fund lottery, from a
    different cause.

    Where every fund an administrator runs is in one currency there is
    nothing to choose between, so that is the money whatever the pharmacy's
    own row says. Where they run both, the base currency still stands.
    """
    said = []
    src = (ROOT / "backend" / "app" / "services" / "currency.py").read_text(
        encoding="utf-8")
    if "nexus_funders.FUNDS" not in src:
        said.append(
            "A scheme row with no fund linked prices in the base currency "
            "without consulting the administrator's own register. Where that "
            "administrator settles in one currency only - PSMAS in ZiG, and "
            "137 patients are on PSMAS rows - the claim goes out in the "
            "wrong money and nothing on the screen disagrees.")
    if "if len(theirs) == 1:" not in src:
        said.append(
            "The register is read but a single-currency administrator is not "
            "acted on, so the narrowing does nothing.")
    return said


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
