"""A claim's figures are shown in the money the claim was raised in.

    python -E qa/a-claim-is-labelled-in-the-money-it-was-raised-in.py
    python -E qa/a-claim-is-labelled-in-the-money-it-was-raised-in.py --plant

WHY THIS EXISTS

    "this claim was about $20, why is it responding with rediculous figures,
     you broke something again didn't you"

Nothing was broken. CLM261200048, Care Xpress Chinamano, 8 December 2026:

    the sale              USD    28.00   four chronic lines, 30 tablets each
    sent to the funder    ZWG   980.00   28.00 at 35, which is the claim
    they allowed          ZWG    35.40
    the patient owes      USD    26.99   `patient_liable`, what the till takes

Every one of those figures is right. The panel drew the first three as
"USD980.00", "USD35.40" and "USD944.60" over a patient who owed twenty-seven
dollars, because `claim_capture.result` took the currency out of the FUNDER'S
reply and First Mutual and Maisha started answering ZiG funds with
`"currency": "USD"` on 3 December 2026. Four ZiG claims since; all four wrong.
All forty-five ZiG claims in November came back correctly marked ZWG.

Their answer cannot be restating ours: NH263's claim request carries no
currency field at all, which is the entire reason `claim_switch.payload`
converts the whole claim into the fund's money before sending it. A currency
in their reply is their own system's default, not a fact about this claim. So
the claim row wins, and the old rule - fill it in only when theirs is blank -
was half a rule.

AND THE OTHER HALF, WHICH LABELLING CORRECTLY DOES NOT FIX. With "ZWG" on it
the panel is honest and still answers the wrong question: the person reading
it is about to ask somebody for money in the money the shop takes. The claim
already holds that figure. It is quoted rather than divided, so the panel and
the till cannot produce two answers.

WHAT IT CHECKS

  the claim's money wins        - over a funder echoing a different one
  an agreeing echo is left be   - the common case changes nothing
  a silent funder is covered    - the old rule still holds where theirs is blank
  the till's figure travels     - and only where the two monies differ
  the screen draws it           - ClaimCapture renders it under Patient pays

Its own SQLite database. No network.
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
# ONE FILE PER PROCESS. The plant runner is a subprocess and this parent still
# holds its own engine; a shared name kills the child on PermissionError
# before it runs a check, and a crash exits non-zero, which reads as "caught".
SCRATCH = (pathlib.Path(tempfile.gettempdir())
           / f"rx-claim-money-{os.getpid()}.db")
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))
if SCRATCH.exists():
    SCRATCH.unlink()

from app import models, tenancy                                   # noqa: E402
from app.database import Base, SessionLocal, engine                # noqa: E402

Base.metadata.create_all(engine)

CAPTURE = ROOT / "backend" / "app" / "services" / "claim_capture.py"
PANEL = ROOT / "frontend" / "src" / "components" / "ClaimCapture.tsx"


class Shop:
    """One pharmacy, one patient, and three claims that differ only in money.

    THE AMOUNTS ARE THE REAL ONES, at the real rate, because the fault was
    invisible at any rate near 1 and obvious at 35. A fixture priced in round
    tens would let a wrong currency and a right one print the same shape.
    """

    def __init__(self, db):
        group = models.Pharmacy(name="Rushinga Pharmacies")
        db.add(group)
        db.commit()
        self.gid = group.id

        patient = models.Patient(first_name="Nyarai", last_name="Masango",
                                 pharmacy_id=self.gid)
        # MedicalAid is not tenanted - the register is shared - so no
        # pharmacy_id, and `scheme_code` is not nullable.
        aid = models.MedicalAid(name="Maisha Health", scheme_code="MAISHA")
        db.add_all([patient, aid])
        db.commit()

        sale = models.Sale(sale_number="INV-MONEY-1", patient_id=patient.id,
                           total=28.00, pharmacy_id=self.gid)
        db.add(sale)
        db.commit()
        self.sale = sale.id

        def claim(number, code, kept) -> int:
            row = models.Claim(
                claim_number=number, sale_id=sale.id, patient_id=patient.id,
                # `scheme_name` is a read-only property off the aid.
                medical_aid_id=aid.id, currency_code=code,
                amount_claimed=980.00, amount_approved=35.40,
                patient_liable=26.99, status="partial",
                capture_json=json.dumps(kept), pharmacy_id=self.gid)
            db.add(row)
            db.commit()
            return row.id

        answered = {
            "funder": "Maisha Health", "from_the_funder": True,
            "lines": [], "messages": [],
            "totals": {"currency": "USD", "gross": 980.00, "nett": 35.40,
                       "patient_pays": 944.60, "patient_pays_is_ours": False,
                       "asked_for": 980.00, "levy": 0.0,
                       "dispensing_fee": 0.0, "professional_fee": 0.0,
                       "discount": 0.0},
        }
        #: The live fault: raised in ZiG, answered "USD".
        self.wrong_echo = claim("CLM-ECHO-WRONG", "ZWG", answered)
        #: The common case: raised in ZiG, answered ZWG. Must not move.
        agrees = json.loads(json.dumps(answered))
        agrees["totals"]["currency"] = "ZWG"
        self.agreeing_echo = claim("CLM-ECHO-RIGHT", "ZWG", agrees)
        #: A funder that said nothing about money, which is the case the old
        #: rule was written for and which still has to work.
        silent = json.loads(json.dumps(answered))
        silent["totals"]["currency"] = ""
        self.silent_echo = claim("CLM-ECHO-SILENT", "ZWG", silent)
        #: And a claim in the shop's own money, where there is no second
        #: figure to quote and quoting one would repeat the line above it.
        home = json.loads(json.dumps(answered))
        home["totals"].update({"currency": "USD", "gross": 28.00,
                               "nett": 1.01, "patient_pays": 26.99,
                               "asked_for": 28.00})
        self.base_money = claim("CLM-ECHO-HOME", "USD", home)


def _totals(db, claim_id: int) -> dict:
    from app.services import claim_capture
    claim = db.get(models.Claim, claim_id)
    return (claim_capture.result(db, claim).get("totals") or {})


# ---------------------------------------------------------------- the checks

def the_claims_own_money_beats_the_funders_echo(db, shop) -> list[str]:
    """The live fault, in one assertion.

    A ZiG claim answered "USD" must still read ZWG. This is the whole of
    CLM261200048: three correct figures under a wrong three-letter code.
    """
    got = _totals(db, shop.wrong_echo).get("currency")
    if got != "ZWG":
        return [f"a claim raised in ZWG and answered 'USD' is labelled "
                f"{got!r}; the funder's code was taken over the claim's own, "
                f"and the panel reads ZWG 980.00 as dollars"]
    return []


def an_echo_that_agrees_changes_nothing(db, shop) -> list[str]:
    """The common case, which must not move while the rare one is fixed."""
    got = _totals(db, shop.agreeing_echo).get("currency")
    if got != "ZWG":
        return [f"a claim raised in ZWG and answered ZWG is labelled {got!r}"]
    return []


def a_funder_that_names_no_money_is_still_covered(db, shop) -> list[str]:
    """The rule this replaced, which was right as far as it went.

    A refusal often comes back with the currency blank - there was no
    adjudication - and "$0.00" on a ZiG claim is how that was found.
    """
    got = _totals(db, shop.silent_echo).get("currency")
    if got != "ZWG":
        return [f"a claim the funder priced in no currency at all is "
                f"labelled {got!r} instead of the claim's own ZWG"]
    return []


def the_till_figure_travels_where_the_monies_differ(db, shop) -> list[str]:
    """What the counter will actually take, beside what the fund says.

    Quoted from the claim rather than divided out of the funder's figure: two
    derivations of one amount is how a panel and a till come to disagree.
    """
    wrong = []
    fund = _totals(db, shop.wrong_echo)
    if fund.get("patient_pays_base") is None:
        wrong.append("a ZiG claim in a dollar shop carries no till figure, so "
                     "the panel asks for ZWG 944.60 and the drawer wants "
                     "USD 26.99")
    elif abs(float(fund["patient_pays_base"]) - 26.99) >= 0.005:
        wrong.append(f"the till figure is {fund['patient_pays_base']}, not the "
                     f"claim's own patient_liable of 26.99")
    elif (fund.get("base_currency") or "").upper() != "USD":
        wrong.append(f"the till figure is not labelled in the shop's money: "
                     f"{fund.get('base_currency')!r}")
    # AND NOT WHERE THEY ARE THE SAME, or the panel prints one number twice
    # and invites somebody to add them.
    home = _totals(db, shop.base_money)
    if home.get("patient_pays_base") is not None:
        wrong.append("a claim in the shop's own money carries a second till "
                     "figure, which is the same number said twice")
    return wrong


def the_panel_draws_the_till_figure(db, shop) -> list[str]:
    """A field the server sends and no screen reads is a field nobody has.

    Read off the source, because this is the one half of the fix a type-check
    cannot notice going missing: the property is optional by design, so
    deleting the line that renders it compiles.
    """
    page = PANEL.read_text(encoding="utf-8")
    wrong = []
    if "patient_pays_base" not in page:
        wrong.append("the capture panel never mentions the till figure")
        return wrong
    # It has to be rendered, not merely declared in the type.
    body = page[page.index('label="Patient pays"'):]
    body = body[:body.index('label="Levy"')] if 'label="Levy"' in body else body
    # ON THE PAIRING, NOT ON THE NAME.
    #
    # Looking for `patient_pays_base` alone is not enough: the first plant
    # written here replaced the rendered expression with an empty string and
    # left the condition that guards it standing, so the name was still in
    # the file and the guard passed. "at the till" is no better - the
    # refusal sentence directly above carries those same words. What is
    # asserted is that the VALUE is formatted into the output.
    if not re.search(r"money\(\s*t\.patient_pays_base\s*,", body):
        wrong.append("the till figure is read but never drawn: the panel "
                     "shows only the fund's figure")
    if not re.search(r"t\.base_currency", body):
        wrong.append("the till figure is drawn without the money it is in")
    if "at the till" not in body:
        wrong.append("the till figure is drawn without saying it is the till's")
    return wrong


def main() -> int:
    db = SessionLocal()
    # SCOPED, LIKE A REQUEST. The services are tenant-filtered, so a fixture
    # built unscoped and then read through them finds nothing.
    with tenancy.unscoped():
        shop = Shop(db)
    tenancy.set_current_pharmacy(shop.gid)
    checks = [the_claims_own_money_beats_the_funders_echo,
              an_echo_that_agrees_changes_nothing,
              a_funder_that_names_no_money_is_still_covered,
              the_till_figure_travels_where_the_monies_differ,
              the_panel_draws_the_till_figure]
    bad = 0
    for check in checks:
        wrong = check(db, shop)
        name = check.__name__.replace("_", " ")
        if wrong:
            bad += len(wrong)
            print(f"FAIL  {name}")
            for line in wrong:
                print(f"        {line}")
        else:
            print(f"ok    {name}")
    db.close()
    engine.dispose()
    try:
        SCRATCH.unlink(missing_ok=True)
    except OSError:
        pass
    if bad:
        print(f"\n{bad} problem(s).")
        return 1
    print("\n  a claim is labelled in the money it was raised in, whatever")
    print("  the funder echoes back, and the figure the counter will take")
    print("  stands beside the figure the fund settles in.")
    print("\nok")
    return 0


#: Each plant is how this has actually been got wrong, or is one edit from it.
PLANTS = {
    "1": (CAPTURE,
          "    ours = (claim.currency_code or \"\").strip()\n"
          "    if ours:\n"
          "        totals[\"currency\"] = ours",
          "    ours = (claim.currency_code or \"\").strip()\n"
          "    if ours and not (totals.get(\"currency\") or \"\").strip():\n"
          "        totals[\"currency\"] = ours",
          "go back to filling in a blank currency only, which is the rule "
          "that drew ZWG 980.00 as USD980.00 on 8 December 2026"),
    "2": (CAPTURE,
          "    if fund and fund != base and liable is not None:",
          "    if fund and liable is not None:",
          "quote a second 'at the till' figure on a claim already in the "
          "shop's own money, so the panel says 26.99 twice"),
    "3": (CAPTURE,
          "                  \"patient_pays_base\": round(float(liable or 0.0), 2),",
          "                  \"patient_pays_base\": round(float(\n"
          "                      totals.get(\"patient_pays\") or 0.0), 2),",
          "derive the till figure from the funder's own share instead of "
          "quoting the claim, so the panel asks for 944.60 US dollars"),
    "4": (PANEL,
          "                     ? `${money(t.patient_pays_base,\n"
          "                                t.base_currency || undefined)} at the till`",
          "                     ? \"\"",
          "stop drawing the till figure, so the server sends it and the "
          "counter never sees it"),
}


if __name__ == "__main__":
    if "--plant" in sys.argv:
        named = [a for a in sys.argv[sys.argv.index("--plant") + 1:]
                 if a in PLANTS]
        failed = []
        for key in (named or list(PLANTS)):
            path, frm, to, what = PLANTS[key]
            original = path.read_text(encoding="utf-8")
            if frm not in original:
                print(f"plant {key}: anchor gone from {path.name}; "
                      "the guard cannot prove itself.")
                raise SystemExit(2)
            print(f"\n--- plant {key}: {what}")
            try:
                path.write_text(original.replace(frm, to, 1), encoding="utf-8")
                env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
                env.pop("DATABASE_URL", None)
                done = subprocess.run(
                    [sys.executable, "-E", str(pathlib.Path(__file__))],
                    capture_output=True, text=True, env=env)
                sys.stdout.write(done.stdout)
                sys.stdout.write(done.stderr[-600:] if done.returncode else "")
                code = done.returncode
            finally:
                path.write_text(original, encoding="utf-8")
            if code == 0:
                failed.append(key)
        if failed:
            print(f"\nPLANT(S) {', '.join(failed)} PASSED, "
                  "so the guard proves nothing there.")
            raise SystemExit(1)
        print("\nevery plant was caught, as they must be.")
        raise SystemExit(0)
    raise SystemExit(main())
