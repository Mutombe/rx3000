"""A claim multiplied by the rate says who chose the fund it is multiplied for.

WHY THIS GUARD EXISTS

A claim settles in the money of the FUND it reaches - NH263's request carries
no currency field at all - so a USD 45.00 script addressed to a ZiG fund
leaves as ZWG 1,575.00. Converting is correct. It is also the largest single
act this software performs on a figure, and it is performed on whichever fund
the claim happens to be routed to.

MEASURED AT CAREXPRESS, 15 December 2026, over all 5,482 insured patients:

    4,723  settle at par, nothing to convert
      317  have no fund to go on at all
        0  are converted on a fund THE FUNDER NAMED
      442  are converted on a fund THE PHARMACY INFERRED

Not one conversion at that shop rests on the funder's own answer. 202 of the
442 are FLIMAS MANUAL - an administrator whose platform CAN name the fund,
and which has simply never been asked about those members.

And nothing said so. The console showed the rate only when a dispenser was
typing a manual claim in; on an ordinary claim the only figure on screen was
the shop's, so 45.00 was displayed and 1,575.00 was sent.

WHAT THIS IS NOT. It is not a hold. The claim goes, because the figure is
usually right and a wall sends a counter looking for a way round - see
`a-hold-is-a-prediction-not-a-rule`. What it must not be is a number somebody
meets for the first time on a remittance.

AND IT MUST STAY QUIET WHERE THERE IS NOTHING TO SAY, or it is noise by the
tenth script and unread by the twentieth: a claim at par, a fund the funder
named, and a society whose whole register holds ONE fund - thirty PSMAS
patients here, converted at 35 with no choice to get wrong.

    python -E qa/a-converted-claim-says-whose-word-the-rate-is.py
    python -E qa/a-converted-claim-says-whose-word-the-rate-is.py --plant
"""
import io
import os
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")

CONSOLE = ROOT / "frontend/src/pages/Dispense.tsx"
ROUTER = ROOT / "backend/app/routers/prescriptions_router.py"


class Scheme:
    """A scheme row, as `_administrator` reads one."""
    def __init__(self, name, currency_code):
        self.name = name
        self.currency_code = currency_code


class Member:
    """A patient, as `whose_word_the_money_is` reads one."""
    def __init__(self, scheme, fund=""):
        self.medical_aid = scheme
        self.medical_aid_id = 1
        self.funder_fund_code = fund


def faults() -> list[str]:
    from app.services import currency

    said: list[str] = []

    # The real rate table is a database away; the rule under test is about
    # WHOSE fund it is, not what the rate is, so the rate is supplied.
    def asking(patient, code, rate):
        real = currency.for_a_claim
        currency.for_a_claim = lambda db, p: (code, rate)
        try:
            return currency.whose_word_the_money_is(None, patient)
        finally:
            currency.for_a_claim = real

    # ---- A SOCIETY WITH SEVERAL FUNDS, NONE OF THEM NAMED ---------------
    many = Member(Scheme("FLIMAS MANUAL", "ZWG"))
    theirs, words = asking(many, "ZWG", 35.0)
    if theirs:
        said.append(
            "A claim converted at 35 on a fund the funder never named is "
            "reported as the funder's own word. FLIMAS run three funds and "
            "were not asked about this membership; the 35 is ours.")
    if not words:
        said.append(
            "Nothing is said about it. The console shows the shop's figure, "
            "so 45.00 is on screen and 1,575.00 is sent, and the first time "
            "anybody sees the real number is on a remittance.")
    for ought in ("35", "ZWG"):
        if words and ought not in words:
            said.append(
                f"The sentence does not carry {ought!r}: {words[:90]!r}. A "
                f"warning that does not quote the rate or the money leaves "
                f"the dispenser to work out what it is warning about.")

    # ---- AND IT STAYS QUIET WHERE THERE IS NOTHING TO SAY ---------------
    #
    # Three separate silences. A guard that only proves the warning fires is
    # satisfied by a warning on every script, which is a warning nobody
    # reads by Wednesday.
    at_par = Member(Scheme("CIMAS USD MANUAL", "USD"))
    quiet, words = asking(at_par, "USD", 1.0)
    if not quiet or words:
        said.append(
            f"A claim at par - no conversion at all - is warned about: "
            f"{words[:70]!r}. 4,723 of this pharmacy's 5,482 insured "
            f"patients are at par.")

    named = Member(Scheme("FLIMAS MANUAL", "ZWG"), fund="FLMSZW")
    quiet, words = asking(named, "ZWG", 35.0)
    if not quiet or words:
        said.append(
            f"A fund the FUNDER named is reported as our guess: "
            f"{words[:70]!r}. `funder_fund_code` means exactly 'the fund "
            f"their own platform named'.")

    only = Member(Scheme("PSMAS", "ZWG"))
    quiet, words = asking(only, "ZWG", 35.0)
    if not quiet or words:
        said.append(
            f"A society whose whole register holds ONE fund is warned "
            f"about: {words[:70]!r}. PSMAZW is the only PSMAS fund NH263 "
            f"publish, so there was never a choice to get wrong, and 30 "
            f"patients here would carry this notice for nothing.")

    # ---- THE PREVIEW HAS TO CARRY IT TO THE SCREEN ----------------------
    #
    # Measured by reading the code, because the alternative is a rule that
    # is right in a service nothing calls - which is how the fund walk sat
    # in a failure branch for a month.
    router = io.open(ROUTER, encoding="utf-8", newline="").read()
    if "whose_word_the_money_is" not in router:
        said.append(
            "The dispense preview never asks whose word the money is, so "
            "the rule is right in a service and silent at the counter.")
    # BOUND TO THE VALUE, not merely present. A key wired to a constant -
    # `"money_said": ""` - satisfies a check for the key and ships a preview
    # that always says nothing, which is the state this guard exists to end.
    for field, value in (("money_is_theirs", "money_is_theirs"),
                         ("money_said", "money_said")):
        if f'"{field}": {value},' not in router:
            said.append(
                f"The preview does not return {field!r} bound to what the "
                f"service worked out, so the console cannot show it however "
                f"correct the service is.")

    console = io.open(CONSOLE, encoding="utf-8", newline="").read()
    if "money_said" not in console:
        said.append(
            "The console never reads `money_said`. The server composes the "
            "sentence and nothing puts it on a screen.")
    # THE FIGURE ITSELF, ON AN ORDINARY CLAIM. The rate used to be shown
    # only beside a manual claim, which is the one case where the dispenser
    # is already typing the funder's own figures and least needs telling.
    #
    # THIS CHECK LOOKED FOR `sent as {money(` AND THE MARKUP HAS NEVER SAID
    # THAT. It shipped in the same commit as this guard reading
    # `sent as{"\u00a0"}{inTheirMoney(`, so the guard failed from the moment
    # it was written and went on reporting a gap that the very same commit
    # had closed. A guard that is wrong in the failing direction is not
    # harmless: it was read twice as an open bug on live money.
    #
    # So the rule is bound to the thing that does the work - `inTheirMoney`,
    # which is the only place the rate is applied for display - and to the
    # BLOCK it has to appear in, which is the ordinary claim's bill and not
    # the manual one. Checking the whole file would be satisfied by the
    # manual path alone, which is the state this guard exists to end.
    ordinary = console.split("{schemeCarries && !manualClaim")
    if len(ordinary) < 2:
        said.append(
            "The ordinary claim's bill is not where this guard can read it - "
            "`{schemeCarries && !manualClaim` has gone, so nothing here can "
            "tell whether the converted figure is shown on it.")
    elif not re.search(r"sent as\{\"\\u00a0\"\}\s*\{inTheirMoney\(",
                       ordinary[1][:3000]):
        said.append(
            "The bill does not show what the claim is sent as. The figure "
            "on screen is the shop's and the figure that leaves is 35 times "
            "it, and only the manual path ever mentioned the difference.")
    return said


PLANTS = [
    ("backend/app/services/currency.py",
     '    if str(getattr(patient, "funder_fund_code", "") or "").strip():',
     '    if True:',
     "every fund counts as the funder's word",
     "is reported as the funder's own word"),
    ("backend/app/services/currency.py",
     "    if not rate or abs(rate - 1.0) < 1e-9:",
     "    if False:",
     "a claim at par is warned about",
     "no conversion at all - is warned about"),
    ("backend/app/services/currency.py",
     "    if runs == 1:",
     "    if runs == 0:",
     "a one-fund society is warned about",
     "holds ONE fund is warned"),
    ("backend/app/routers/prescriptions_router.py",
     '        "money_said": money_said,',
     '        "money_said": "",',
     "the preview drops the sentence",
     "does not return 'money_said' bound to"),
    #: THE MARKUP AS IT REALLY IS. This plant quoted `sent as {money(`,
    #: which the file has never contained - so it printed COULD NOT PLANT
    #: from the day it was written and the check it was meant to prove was
    #: never proven. Two occurrences now: the manual bill and the ordinary
    #: one, and breaking both is the stronger test.
    ("frontend/src/pages/Dispense.tsx",
     "sent as{\"\\u00a0\"}",
     "shown here as{\"\\u00a0\"}",
     "the bill stops saying what is sent",
     "does not show what the claim is sent as"),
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
        print("ok  a converted claim shows what it is sent as and says who "
              "chose the fund, and stays quiet when there is nothing to say")
    raise SystemExit(1 if found else 0)
