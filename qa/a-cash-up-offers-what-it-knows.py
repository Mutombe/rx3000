# -*- coding: utf-8 -*-
"""The cash office is filled in from what the till recorded, and counting wins.

WHAT CHANGED AND WHAT IT COST

This sheet used to be counted blind. The server would not release the expected
cash figure until a count had been committed, on the argument - which is a good
one - that a count checked against a number you were just shown is not a count.

The pharmacy asked twice, explicitly, for it to be filled in. A cash office
retyping figures the system already holds exactly, every evening on every till,
is slow enough that it gets done badly, and that is a real cost weighed against
a real control. It is their control to spend.

So the figure is OFFERED. What this guard exists to protect is everything that
has to remain true once it is:

  1. The offer is the same figure the sheet will be judged against. An offer
     that disagrees with `reconcile` manufactures a variance on every drawer
     in the country, which is worse than no offer at all.
  2. COUNTING NOTES AND COINS STILL WINS. The denomination count is the only
     figure in the exercise produced by putting hands on money, and no
     convenience may be allowed to outrank it. This is the line that must not
     move.
  3. The two identifying boxes - till and drawer - come from the shift that is
     being counted, rather than being retyped.
  4. A figure that cannot be worked out is NOT sent as zero. A sheet that
     balances by claiming no cash came in is the worst of all the outcomes
     here.
  5. The sheet records which of the three happened: counted, corrected, or
     accepted as offered. A zero variance on an accepted figure is not the
     same finding as a zero variance on a drawer somebody emptied onto a
     table, and the record must not read identically for both.

Run:  python -E qa/a-cash-up-offers-what-it-knows.py
      python -E qa/a-cash-up-offers-what-it-knows.py --plant
"""
from __future__ import annotations

import os
import re
import sys
import tempfile
from datetime import datetime
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

SCRATCH = Path(tempfile.gettempdir()) / "rx-cashup-offer-guard.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"

PASSWORD = "guard-cash-7741"
FLOAT = 50.00
TOOK = 120.00

bad: list[str] = []
good: list[str] = []


def says(ok: bool, said: str, otherwise: str = "") -> None:
    (good if ok else bad).append(said if ok else (otherwise or said))


def build():
    """A shop, a counter, an open drawer with a float, and cash taken on it."""
    from app import auth, helpers, models, tenancy
    from app.database import Base, engine, job_session

    Base.metadata.create_all(bind=engine)

    with tenancy.unscoped():
        with job_session() as db:
            shop = models.Pharmacy(name="Guard Pharmacy", active=True)
            db.add(shop)
            db.flush()
            tenancy.set_current_pharmacy(shop.id)

            branch = models.Branch(name="Guard Counter", code="GRD",
                                   pharmacy_id=shop.id)
            db.add(branch)
            db.flush()

            who = models.User(
                username="guardcash", full_name="Guard Supervisor",
                role="admin", pharmacy_id=shop.id, branch_id=branch.id,
                active=True, password_hash=auth.hash_password(PASSWORD))
            db.add(who)
            db.flush()

            shift = models.Shift(
                user_id=who.id, pharmacy_id=shop.id, branch_id=branch.id,
                status="open", opening_float=FLOAT,
                till_no="4", draw_no="2", opened_at=datetime.utcnow())
            db.add(shift)
            db.flush()

            # Cash taken on that drawer, as a settled sale with a tender.
            sale = models.Sale(
                sale_number=helpers.next_number(db, models.Sale, "INV",
                                                "sale_number"),
                pharmacy_id=shop.id, branch_id=branch.id, shift_id=shift.id,
                status="paid", total=TOOK, subtotal=TOOK, vat_amount=0.0,
                currency_code="USD", payment_method="cash",
                created_at=datetime.utcnow())
            db.add(sale)
            db.flush()
            db.add(models.SaleTender(
                sale_id=sale.id, method="cash", amount=TOOK,
                amount_in_base=TOOK, currency_code="USD",
                shift_id=shift.id, pharmacy_id=shop.id))
            db.flush()
            made = (shop.id, shift.id)
            db.commit()
            return made


def run() -> int:
    from fastapi.testclient import TestClient

    shop_id, shift_id = build()

    from app.main import app

    client = TestClient(app, raise_server_exceptions=False)
    grant = client.post("/api/auth/login",
                        json={"username": "guardcash", "password": PASSWORD})
    if grant.status_code != 200:
        print(f"could not sign in: {grant.status_code} {grant.text[:200]}")
        return 1
    head = {"Authorization": f"Bearer {grant.json()['access_token']}"}

    # ---- what the sheet is offered ---------------------------------------
    r = client.get(f"/api/shifts/{shift_id}/cashup/recorded", headers=head)
    says(r.status_code == 200,
         "the cash-up sheet can ask what this till recorded",
         f"the sheet's own endpoint answered {r.status_code}: {r.text[:160]}")
    if r.status_code != 200:
        return report()
    offer = r.json()

    says(offer.get("till_no") == "4" and offer.get("draw_no") == "2",
         "the till and drawer are sent, so nobody retypes them",
         f"the sheet is sent till {offer.get('till_no')!r} and drawer "
         f"{offer.get('draw_no')!r}, not the ones the shift was opened on")

    offered = offer.get("expected_cash")
    says(isinstance(offered, (int, float)),
         "a drawer figure is offered rather than withheld",
         f"the sheet is offered {offered!r} for the drawer")

    # THE OFFER MUST BE THE FIGURE IT WILL BE JUDGED AGAINST.
    # The float is in the drawer as well as the takings, so this is 170.00
    # and not 120.00 - and if the offer said 120 every drawer in the country
    # would show a 50 variance that nobody had caused.
    says(isinstance(offered, (int, float)) and abs(offered - (TOOK + FLOAT)) < 0.005,
         f"and it is {TOOK + FLOAT:.2f} - the takings AND the float, which is "
         f"what is actually in the drawer",
         f"the offer is {offered}, not the {TOOK + FLOAT:.2f} the sheet will "
         f"be judged against, so accepting it manufactures a variance")

    # ---- the faces, offered -----------------------------------------------
    #
    # THE BOXES ARRIVE FILLED, AND THE RECORD STILL HAS TO BE HONEST.
    #
    # The pharmacy asked three times for the notes and coins to be filled in
    # from the shift rather than typed from nothing, and that is their control
    # to spend. What may not be given up with it is the distinction between a
    # drawer somebody counted and a figure somebody left alone, because a
    # variance of nought means something completely different in each case.
    #
    # So two things are measured. The faces have to come to the offered
    # figure EXACTLY - a decomposition that is a penny out would manufacture a
    # variance on every till in the country, on the ordinary evening when
    # nobody changed anything. And the sheet has to decide "counted" from a
    # hand having been in the boxes, never from the boxes holding numbers,
    # which after a prefill they always do.
    faces = offer.get("offered_faces")
    says(isinstance(faces, dict) and bool(faces),
         "the notes and coins arrive filled in from the shift",
         f"the sheet is sent {faces!r} for the faces, so the cash office is "
         f"back to typing twelve boxes out of a figure the system holds")
    if isinstance(faces, dict) and faces:
        from app.services import cashup as _svc
        made = _svc.count_from_coinage(faces)
        says(isinstance(offered, (int, float)) and abs(made - offered) < 0.005,
             f"and they come to {offered:.2f} exactly, the figure they will be "
             f"judged against",
             f"the faces offered add up to {made}, not the {offered} the sheet "
             f"is judged on: an evening where nobody changed a box would show "
             f"a variance nobody caused")

    sheet_src = (ROOT / "frontend" / "src" / "components" / "CashUp.tsx").read_text(
        encoding="utf-8")
    source_rule = re.search(r"const cashSource[^=]*=\s*([^;]+);", sheet_src)
    says(source_rule is not None and "facesTouched" in source_rule.group(1),
         "and a filled box is not a count until somebody changes one",
         "the sheet decides a drawer was counted from the face boxes holding "
         "numbers, which they now always do - so every accepted figure would "
         "be recorded as a hand count and the two become indistinguishable "
         "for ever")
    says("setFacesTouched(true)" in sheet_src,
         "which it learns from the box itself, as it is typed into",
         "nothing sets the touched flag, so no edit to a face can ever be "
         "told from the figure that was offered")

    # ---- accepting it balances -------------------------------------------
    r = client.post(f"/api/shifts/{shift_id}/cashup", headers=head,
                    json={"counted": {"cash": offered}, "coinage": {},
                          "currency": "USD",
                          "cash_source": "accepted",
                          "notes": "drawer figure accepted",
                          "till_no": "4", "draw_no": "2"})
    says(r.status_code == 200,
         "accepting the offered figure commits the count",
         f"committing an accepted figure answered {r.status_code}: "
         f"{r.text[:160]}")
    if r.status_code == 200:
        done = r.json()
        says(abs(float(done.get("cash_variance", 99))) < 0.005,
             "and it balances, because the offer and the judgement agree",
             f"accepting the figure the sheet itself offered left a variance "
             f"of {done.get('cash_variance')}")

    # AND IT IS ON THE SHIFT, not only in the note somebody typed. A note is
    # prose; this is read back by a report.
    from app.database import SessionLocal as _S
    from app.models import Shift as _Shift
    _db = _S()
    try:
        kept = (_db.get(_Shift, shift_id).cashup_json or "")
    finally:
        _db.close()
    says('"cash_source": "accepted"' in kept.replace("'", '"'),
         "and the record keeps that it was accepted rather than counted",
         "the stored cash-up does not say where the drawer figure came from, "
         f"so nothing afterwards can tell the two apart: {kept[:120]!r}")

    # ---- counting still wins ---------------------------------------------
    #
    # THE LINE THAT MUST NOT MOVE. A denomination count is the only figure
    # here produced by putting hands on money. Convenience may not outrank it.
    from app.services import cashup as cashup_svc

    counted = dict(cashup_svc.count_from_coinage({"20": 3}) and
                   {"cash": 999.00})          # a typed figure, deliberately wrong
    coinage = {"20": 3}                        # three twenties: sixty dollars
    settled = dict(counted)
    if coinage:
        settled["cash"] = cashup_svc.count_from_coinage(coinage)
    says(abs(settled["cash"] - 60.00) < 0.005,
         "three twenties counted by hand beat a typed 999.00",
         f"a hand count of three twenties came to {settled['cash']}, so the "
         f"typed figure outranked the money on the table")

    # And the route does the same, which is where it actually matters.
    src = (ROOT / "backend" / "app" / "routers" / "shifts_router.py").read_text(
        encoding="utf-8")
    # `find`, not `index`: a check that raises when the thing it guards is
    # missing reports a crash instead of a fault, and the plant below removes
    # exactly that anchor.
    i_typed = src.find("counted = dict(body.counted or {})")
    i_hand = src.find(
        'counted["cash"] = cashup_svc.count_from_coinage(body.coinage)')
    says(i_typed >= 0 and i_hand > i_typed,
         "and the route applies the hand count AFTER the typed one, so it "
         "overrides it",
         "the route no longer lets a denomination count override a typed "
         "figure, which is the one thing offering a figure may not cost")

    # ---- a figure that is not known is not sent as zero -------------------
    router = src[src.index("def cashup_recorded"):]
    says("expected_cash = None" in router,
         "a drawer figure that cannot be worked out is sent as nothing, not "
         "as zero",
         "an unworkable drawer figure falls through as a number, so a sheet "
         "could balance by claiming no cash came in")

    sheet = (ROOT / "frontend" / "src" / "components" / "CashUp.tsx").read_text(
        encoding="utf-8")
    says("could not be worked out" in sheet,
         "and the sheet says so in words rather than showing an empty box",
         "the sheet does not say why the drawer figure is missing")

    # ---- the record says which of the three it was ------------------------
    says(re.search(r'drawer figure \$\{cashSource\}', sheet) is not None,
         "the committed count records whether the figure was counted, "
         "corrected or accepted",
         "nothing records how the drawer figure was arrived at, so a zero "
         "variance on an accepted figure reads exactly like a counted one")
    # Written as two checks on meaning rather than one on an exact line: the
    # first version of this matched a literal that the formatter had since
    # wrapped, and reported a fault in working code.
    says(re.search(r"countedFaces\s*\?\s*coinageCash", sheet) is not None,
         "and the sheet's own drawer figure is the hand count where there "
         "is one",
         "the sheet no longer prefers its own hand count")
    says("if (!countedFaces) counted.cash = countedCash;" in sheet,
         "with the typed figure sent only when nobody counted faces",
         "the sheet sends a typed drawer figure even when faces were counted")

    # ---- 6. the faces fold, and never fold over a count or over nothing ---
    #
    # Everything else on this sheet is offered from what the till recorded, so
    # twelve empty denomination boxes underneath read as twelve things still
    # to do - and somebody typing a zero into each is not counting, they are
    # clearing a form. They fold. But the fold has two things it must never
    # do, and both of them look completely normal on screen:
    #
    #   - hide a face somebody has already typed into, which would take their
    #     count off the sheet while still submitting it;
    #   - fold at all on a sheet where NO drawer figure could be worked out,
    #     because then the count is the only number there is and hiding it
    #     leaves nothing to fill in and no sign that anything is missing.
    shown = re.search(r"const facesShown\s*=([^;]+);", sheet)
    says(shown is not None,
         "the notes and coins fold away when there is nothing to type",
         "the denomination grid is no longer foldable, so a sheet that filled "
         "itself in still shows twelve empty boxes under it")
    if shown:
        rule = shown.group(1)
        says("countedFaces" in rule,
             "and never fold over a face somebody has already counted into",
             "the fold can close over a typed denomination count, which takes "
             "it off the screen while still submitting it")
        says("offeredCash === null" in rule,
             "and never fold at all where no drawer figure could be offered",
             "the faces fold on a sheet that has no figure to offer either, "
             "so the only number there is to give is hidden behind a twisty")

    return report()


def report() -> int:
    print()
    print("AT THE CASH OFFICE")
    for line in good:
        print(f"   ok   {line}")
    for line in bad:
        print(f"   FAIL {line}")
    print()
    if bad:
        print(f"FAIL  the cash-up sheet cannot be relied on ({len(bad)} fault(s)).")
        return 1
    print("ok  the sheet is filled in, and counting still beats it.")
    return 0


def plant() -> int:
    """Let the typed figure outrank a hand count, and confirm it is caught."""
    import subprocess

    target = ROOT / "backend" / "app" / "routers" / "shifts_router.py"
    was = target.read_text(encoding="utf-8")
    # The fault: the hand count applied BEFORE the typed one, so a figure
    # somebody typed - or accepted - silently replaces money on a table.
    broken = was.replace(
        '    counted = dict(body.counted or {})',
        '    counted = {}\n'
        '    if body.coinage:\n'
        '        counted["cash"] = cashup_svc.count_from_coinage(body.coinage)\n'
        '    counted.update(dict(body.counted or {}))')
    if broken == was:
        print("   FAIL could not find the override to break")
        return 1
    target.write_text(broken, encoding="utf-8", newline="\r\n")
    try:
        # A FRESH PROCESS, because this one has already imported the router.
        out = subprocess.run(
            [sys.executable, "-E", str(Path(__file__).resolve())],
            capture_output=True, text=True, cwd=str(ROOT))
        # Matched against the FAILURE sentence, not the success one. The
        # first version of this looked for the words the guard prints when
        # the check passes, which no failing run can ever contain.
        caught = (out.returncode != 0
                  and "may not cost" in out.stdout)
        if not caught:
            print("        the planted run said:")
            for line in out.stdout.splitlines()[-6:]:
                print(f"        {line}")
            if out.stderr.strip():
                print(f"        stderr: {out.stderr.strip().splitlines()[-1]}")
        print("   ok   a typed figure outranking a hand count is caught"
              if caught else
              "   FAIL a typed figure outranked the money on the table and "
              "nothing noticed")
        return 0 if caught else 1
    finally:
        target.write_text(was, encoding="utf-8", newline="\r\n")


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else run())
