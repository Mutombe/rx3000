# -*- coding: utf-8 -*-
"""The counter is told when money arrives at it, and told the right figure.

WHAT THIS IS ABOUT

No money is taken at a dispensary. A dispenser hands the bag over, the scheme
takes its share there and then, and the shortfall is the patient's to pay at
the front. So pressing Finish SENDS money to the till - and until now the
till's half of that was a tab somebody had to remember to look at, which is no
use to the one person who cannot look: a cashier facing a customer.

Four things had to become true, and each of them is a way to get it wrong:

  THE FIGURE. What the counter is called about is the patient's share, never
  the gross. A cashier shown the whole total asks a scheme member for the
  funder's money as well as their own, and they pay it.

  WHO IS CALLED. Only somebody at a counter. A dispenser interrupted by the
  money they themselves just sent would learn to dismiss the prompt, and then
  it is worth nothing to anybody.

  WHAT THEY MAY SEE. One branch is not called about another branch's takings
  and one pharmacy never hears about another's at all - the prompt polls from
  every screen in the product, so it is the broadest possible surface for that
  leak.

  AND WHAT ARRIVES LATER IS ALSO AN ARRIVAL. A held claim finally sent, a
  funder paying short, a rejection: each MOVES what the patient owes on a bag
  that is already on the counter's list. On ids alone the figure would change
  in silence under a row somebody had already decided about, which is why the
  prompt fingerprints the amount and this file proves the amount moves.

AND THE THREE ANSWERS THE PROMPT OFFERS

  take the money    the ordinary one.
  add more goods    one customer, one receipt. The claim is NOT re-opened: the
                    funder was asked about the medicine and is not asked about
                    the toothbrush, so the whole of what is added is the
                    patient's. Proved here by arithmetic, because getting it
                    wrong the other way makes a medical aid appear to have paid
                    for shop goods.
  deal with it later  a decision about this counter in the next few minutes,
                    which is why it is not written on the sale. Held in
                    sessionStorage, and this file checks the browser half of
                    that by reading the source.

WHAT IT RUNS AGAINST

Its own empty database, built here and thrown away. Two pharmacies, two
branches, and a claim that leaves a shortfall.

    python qa/the-till-is-called-when-money-arrives.py
"""
from __future__ import annotations

import os
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

# A SCRATCH DATABASE, NAMED BEFORE THE APP IS IMPORTED. Importing `app`
# builds the engine off DATABASE_URL, so setting it afterwards would point
# this guard at whatever the developer's own database happens to be - and this
# one writes.
_SCRATCH = Path(__file__).resolve().parent / "__pycache__" / "till-call-guard.db"
_SCRATCH.parent.mkdir(exist_ok=True)
_SCRATCH.unlink(missing_ok=True)
os.environ["DATABASE_URL"] = f"sqlite:///{_SCRATCH.as_posix()}"

from fastapi import HTTPException                              # noqa: E402

from app import branch_scope, schemas, tenancy                 # noqa: E402
from app.database import Base, engine, job_session             # noqa: E402
from app.models import (                                        # noqa: E402
    Branch, Claim, MedicalAid, Patient, Pharmacy, Product, Sale, SaleItem,
    SaleTender, Shift, User)
from app.routers import pos_router                             # noqa: E402
from app.services import till                                  # noqa: E402

SRC = ROOT / "frontend" / "src"

passed = failed = 0


def check(said: str, ok: bool, detail: str = "") -> bool:
    global passed, failed
    if ok:
        passed += 1
        print(f"  ok   {said}")
    else:
        failed += 1
        print(f"  X    {said}")
        if detail:
            print(f"       {detail}")
    return bool(ok)


def owed_for(user: User) -> dict[str, float]:
    """What the counter is called about, by sale number."""
    answer = till.call(db, user)
    return {row["sale_number"]: row["owed"] for row in answer["calls"]}


Base.metadata.create_all(bind=engine)
db = job_session()

print(__doc__.strip().splitlines()[0])

# --- the shop, the people and one bag with a shortfall --------------------
with tenancy.unscoped(), branch_scope.every_branch():
    ours = Pharmacy(name="Ours Pharmacy")
    theirs = Pharmacy(name="Theirs Pharmacy")
    db.add_all([ours, theirs])
    db.commit()

    front = Branch(pharmacy_id=ours.id, code="AV", name="Avondale")
    other = Branch(pharmacy_id=ours.id, code="BD", name="Borrowdale")
    db.add_all([front, other])
    db.commit()

    cimas = MedicalAid(name="Cimas", scheme_code="CIMZWA")
    nomsa = Patient(pharmacy_id=ours.id, first_name="Nomsa", last_name="Moyo",
                    medical_aid_number="14305110")
    # Airtime deliberately: the shared basket loop skips the shelf and the
    # controlled register for it, so "added to the bag" can be proved without
    # building batches, which is a different guard's job.
    brush = Product(pharmacy_id=ours.id, name="Toothbrush", unit_price=3.0,
                    vat_rate=0.0, category="airtime", schedule=0, active=True)
    pills = Product(pharmacy_id=ours.id, name="Amlodipine 5mg", unit_price=9.0,
                    vat_rate=0.0, category="airtime", schedule=3, active=True)
    db.add_all([cimas, nomsa, brush, pills])
    db.commit()

    def staff(shop, username, role, branch=None):
        row = User(pharmacy_id=shop.id, username=username, password_hash="x",
                   full_name=username.title(), role=role, active=True,
                   is_demo=False, branch_id=branch.id if branch else None)
        db.add(row)
        db.commit()
        return row

    cashier = staff(ours, "tari", "cashier", branch=front)
    dispenser = staff(ours, "ruth", "pharmacist", branch=front)
    far_cashier = staff(ours, "kudzi", "cashier", branch=other)
    their_cashier = staff(theirs, "someone", "cashier")

    def bag(number, total, *, branch, shop=None, status="pending",
            approved=None, claim_status="approved", agreed="", when=None):
        """A dispensing on its way to a counter, with or without a claim."""
        sale = Sale(pharmacy_id=(shop or ours).id, branch_id=branch.id,
                    sale_number=number, patient_id=nomsa.id,
                    subtotal=total, vat_amount=0.0, total=total,
                    status=status, agreed_payment=agreed,
                    created_at=when or datetime.utcnow())
        db.add(sale)
        db.commit()
        if approved is not None:
            db.add(Claim(pharmacy_id=(shop or ours).id,
                         claim_number=f"CL-{number}", sale_id=sale.id,
                         patient_id=nomsa.id, medical_aid_id=cimas.id,
                         amount_claimed=total, amount_approved=approved,
                         patient_liable=round(total - approved, 2),
                         status=claim_status))
            db.commit()
        return sale

    # The ordinary case: a hundred dollars, ninety on the scheme.
    shortfall = bag("S-SHORT", 100.0, branch=front, approved=90.0, agreed="card")
    # Covered in full. Nothing for the counter to collect.
    covered = bag("S-COVERED", 50.0, branch=front, approved=50.0)
    # Held: nothing has been SENT, so no funder has promised anything.
    held = bag("S-HELD", 40.0, branch=front, approved=0.0,
               claim_status="deferred")
    # An ordinary front-shop sale with no claim at all.
    plain = bag("S-PLAIN", 7.5, branch=front)
    # Already settled. Not a call.
    done = bag("S-DONE", 20.0, branch=front, status="paid")
    # Another branch of the same pharmacy, and another pharmacy entirely.
    elsewhere = bag("S-ELSEWHERE", 60.0, branch=other)
    not_ours = bag("S-THEIRS", 80.0, branch=front, shop=theirs)
    # Yesterday's uncollected bag: money owed, and not something to ring a
    # bell about this morning.
    stale = bag("S-STALE", 30.0, branch=front,
                when=datetime.utcnow() - timedelta(hours=40))
    # Part paid: five of the ten owed has been taken.
    part = bag("S-PART", 10.0, branch=front, status="part_paid")
    db.add(SaleTender(pharmacy_id=ours.id, sale_id=part.id, method="cash",
                      currency_code="USD", rate_used=1.0,
                      amount=5.0, amount_in_base=5.0))
    db.commit()

tenancy.set_current_pharmacy(ours.id)
branch_scope.set_visible_branches(frozenset({front.id}))

# ======================================================================
print("\nTHE FIGURE IS THE PATIENT'S SHARE, NEVER THE GROSS")

rows = owed_for(cashier)
check("a hundred-dollar script with ninety on the scheme calls for ten",
      rows.get("S-SHORT") == 10.0,
      f"got {rows.get('S-SHORT')!r}; the gross is 100.00 and asking for it "
      f"collects the funder's money from the patient as well as their own")
check("a script the scheme covered in full is not a call at all",
      "S-COVERED" not in rows,
      "ringing a bell to ask for nothing is how a bell stops meaning anything")
check("a HELD claim covers nothing, so the whole forty is the call",
      rows.get("S-HELD") == 40.0,
      f"got {rows.get('S-HELD')!r}. A claim nobody has sent is not cover: "
      f"`patient_liable` is zero because nothing was adjudicated, and reading "
      f"that zero as cover offers the bag for nothing")
check("an ordinary front-shop sale calls for its own total",
      rows.get("S-PLAIN") == 7.5, str(rows.get("S-PLAIN")))
check("a part-paid bag calls for the balance and not the total",
      rows.get("S-PART") == 5.0,
      f"got {rows.get('S-PART')!r}; five of ten has been tendered")
check("a settled sale is not a call", "S-DONE" not in rows, str(sorted(rows)))
check("and yesterday's uncollected bag is money owed, not a call",
      "S-STALE" not in rows,
      f"a bag {till.CALLS_FOR_HOURS}h old belongs on the money-owed list; a "
      f"bell about it at nine the next morning teaches a counter to ignore "
      f"the bell")
check("the total asked for is the sum of what is called about",
      abs(till.call(db, cashier)["owed"] - sum(rows.values())) < 0.005,
      str(till.call(db, cashier)["owed"]))

# ======================================================================
print("\nAND THE SERVER COLLECTS EXACTLY WHAT THE PROMPT SAID")

# The one disagreement that costs money: the figure on the prompt and the
# figure the settlement subtracts have to be the same subtraction.
check("the prompt's figure is the till's own arithmetic, not a second copy",
      pos_router._scheme_share(db, shortfall) == till.scheme_share(shortfall)
      == 90.0,
      f"{pos_router._scheme_share(db, shortfall)} vs "
      f"{till.scheme_share(shortfall)}")
check("and `_paid_on` and the prompt agree about what has been tendered",
      pos_router._paid_on(db, [part.id]).get(part.id) == 5.0,
      str(pos_router._paid_on(db, [part.id])))

# ======================================================================
print("\nONLY SOMEBODY AT A COUNTER IS CALLED")

at, why, post = till.at_a_till(db, cashier)
check("a cashier is at a counter whether or not they have opened a drawer",
      at and why, f"{at!r} {why!r}")
check("and the counter is their post, so they are called wherever they are",
      post, "a cashier checking a price is still the person the customer is "
            "walking towards")
at, why, post = till.at_a_till(db, dispenser)
check("a dispenser is not, so nobody is interrupted by money they sent",
      not at, f"{at!r} {why!r}")
check("and the dispenser's answer says that in its own shape, not as an "
      "empty list",
      till.call(db, dispenser)["mine"] is False
      and till.call(db, cashier)["mine"] is True,
      "a prompt that cannot tell 'not your counter' from 'your counter is "
      "clear' is a prompt nobody can tell is working")

with tenancy.unscoped(), branch_scope.every_branch():
    db.add(Shift(pharmacy_id=ours.id, branch_id=front.id,
                 user_id=dispenser.id, status="open"))
    db.commit()
at, why, post = till.at_a_till(db, dispenser)
check("a pharmacist who opens a drawer at lunchtime IS at a counter",
      at and "drawer" in why, f"{at!r} {why!r}")
check("and is called about the same ten dollars",
      owed_for(dispenser).get("S-SHORT") == 10.0,
      str(owed_for(dispenser)))

# ======================================================================
print("\nAND THE COUNTER'S WORK IS NOT PUT IN FRONT OF THE DISPENSARY")

# Reported from the counter: a pharmacist halfway through a script was
# prompted to take payment for the bag she had just dispensed, over the claim
# buttons she needed. She had covered the till earlier, so she had a drawer
# open and the prompt - which is written to interrupt wherever its person is
# - duly interrupted her. Nobody else was on a counter at that moment, which
# is the case where interrupting her is RIGHT, so the rule is about who else
# is on duty rather than about who she is.
check("with nobody else on a counter she is still interrupted, because the "
      "money has nowhere else to go",
      post, f"{post!r}: a one-person pharmacy would never collect anything")

# A COUNTER SOMEWHERE ELSE IS NOT THIS COUNTER. The other branch's cashier
# goes on duty first: a till twelve kilometres away attends to nothing here,
# and reading it as cover is how a shop with one pharmacist in it stops being
# told about its own money.
with tenancy.unscoped(), branch_scope.every_branch():
    db.add(Shift(pharmacy_id=ours.id, branch_id=other.id,
                 user_id=far_cashier.id, status="open"))
    db.add(Shift(pharmacy_id=theirs.id, user_id=their_cashier.id,
                 status="open"))
    db.commit()

at, why, post = till.at_a_till(db, dispenser)
check("a cashier at the other branch does not cover this shop's counter",
      at and post, f"{at!r} {why!r} {post!r}")

with tenancy.unscoped(), branch_scope.every_branch():
    db.add(Shift(pharmacy_id=ours.id, branch_id=front.id,
                 user_id=cashier.id, status="open"))
    db.commit()

at, why, post = till.at_a_till(db, dispenser)
check("once the cashier opens theirs, the pharmacist is no longer the "
      "counter", at and not post, f"{at!r} {why!r} {post!r}")
check("she may still take money, and is shown everything when she stands at "
      "the till",
      owed_for(dispenser).get("S-SHORT") == 10.0,
      "the entitlement is unchanged; what changed is who gets interrupted")
at, why, post = till.at_a_till(db, cashier)
check("and the cashier is still called wherever they are", at and post,
      f"{at!r} {why!r} {post!r}")
check("the answer says which of the two it is, in a field of its own",
      till.call(db, dispenser)["post"] is False
      and till.call(db, cashier)["post"] is True,
      "the screen cannot decide who to interrupt from `mine` alone")

# ======================================================================
print("\nONE COUNTER IS NEVER CALLED ABOUT ANOTHER'S MONEY")

check("this branch's cashier is not called about the other branch's bag",
      "S-ELSEWHERE" not in rows, str(sorted(rows)))
branch_scope.set_visible_branches(frozenset({other.id}))
theirs_rows = owed_for(far_cashier)
check("and the other branch's cashier is called about that one",
      "S-ELSEWHERE" in theirs_rows, str(sorted(theirs_rows)))
check("and not about this one",
      "S-SHORT" not in theirs_rows,
      "a till at one shop must not be called about another shop's takings")

tenancy.set_current_pharmacy(theirs.id)
branch_scope.set_visible_branches(None)
other_shop = owed_for(their_cashier)
check("another pharmacy's cashier is called about their own bag only",
      list(other_shop) == ["S-THEIRS"], str(sorted(other_shop)))
check("and never about ours",
      not {"S-SHORT", "S-HELD", "S-PLAIN"} & set(other_shop),
      "the prompt polls from every screen in the product, so this is the "
      "broadest surface in the system for that leak")

tenancy.set_current_pharmacy(ours.id)
branch_scope.set_visible_branches(frozenset({front.id}))

# ======================================================================
print("\nWHAT THE DISPENSER SAID TRAVELS, EXCEPT THE ONE WORD IT MUST NOT")

called = {row["sale_number"]: row for row in till.call(db, cashier)["calls"]}
check("the patient said card at the dispensary, so the prompt opens on card",
      called["S-SHORT"]["agreed_payment"] == "card",
      str(called["S-SHORT"]["agreed_payment"]))
check("the scheme is named, so a queried figure can be explained",
      called["S-SHORT"]["scheme"] == "Cimas", str(called["S-SHORT"]["scheme"]))
check("and the covered share is stated beside what is owed",
      called["S-SHORT"]["covered"] == 90.0, str(called["S-SHORT"]["covered"]))

with tenancy.unscoped(), branch_scope.every_branch():
    shortfall.agreed_payment = "medical_aid"
    db.commit()
called = {row["sale_number"]: row for row in till.call(db, cashier)["calls"]}
check("a bag marked 'medical aid' never opens the prompt on a claim",
      called["S-SHORT"]["agreed_payment"] == "",
      "a claim cannot be a till tender and the scheme's share has already "
      "come off; see CLAIM_IS_NOT_A_TILL_TENDER")
check("and the till's own row does not print it either",
      's.agreed_payment !== "medical_aid"' in
      (SRC / "pages" / "POS.tsx").read_text(encoding="utf-8"),
      "most dispensary bags say medical aid, because that is what the "
      "patient told the dispenser. Printed on the row it told a cashier to "
      "reach for something this till does not accept")
with tenancy.unscoped(), branch_scope.every_branch():
    shortfall.agreed_payment = "card"
    db.commit()

# ======================================================================
print("\nMONEY THAT ARRIVES LATER IS ALSO AN ARRIVAL")

was = owed_for(cashier)["S-HELD"]
with tenancy.unscoped(), branch_scope.every_branch():
    # The held claim is finally sent and the funder pays thirty of the forty.
    claim = db.query(Claim).filter(Claim.sale_id == held.id).one()
    claim.status = "partial"
    claim.amount_approved = 30.0
    claim.patient_liable = 10.0
    db.commit()
now = owed_for(cashier)["S-HELD"]
check("a held claim answered after the bag reached the counter moves the "
      "figure",
      was == 40.0 and now == 10.0, f"{was} then {now}")
check("so the fingerprint the prompt watches changes with it",
      f"{held.id}:{was:.2f}" != f"{held.id}:{now:.2f}",
      "on ids alone the figure would change in silence under a row somebody "
      "had already looked at and decided about")

# ======================================================================
print("\nONE CUSTOMER, ONE RECEIPT")

before_total = shortfall.total
grown = pos_router.add_to_sale(
    shortfall.id,
    schemas.SaleAddItems(items=[schemas.SaleItemIn(product_id=brush.id,
                                                  quantity=2)]),
    db=db, user=cashier, x_step_up="")
check("two toothbrushes at three dollars grow the bag by six",
      round(grown.total - before_total, 2) == 6.0,
      f"{before_total} then {grown.total}")
claim = db.query(Claim).filter(Claim.sale_id == shortfall.id).one()
check("and the funder's approved figure does not move",
      claim.amount_approved == 90.0,
      f"got {claim.amount_approved}; the scheme was asked about the medicine "
      f"and is not asked about the toothbrush")
check("so the whole of what was added is the patient's",
      claim.patient_liable == 16.0,
      f"got {claim.patient_liable}; it was 10.00 and six dollars of shop "
      f"goods went on")
check("the counter is now called about sixteen",
      owed_for(cashier).get("S-SHORT") == 16.0, str(owed_for(cashier)))
check("the scheme's share is still ninety and not ninety-six",
      till.scheme_share(shortfall) == 90.0,
      f"got {till.scheme_share(shortfall)}. Derived as total minus the "
      f"patient's share, so a total that grew without the patient's share "
      f"growing would make a medical aid appear to have paid for shop goods")
check("and the bag is still waiting to be paid for, not settled",
      shortfall.status == "pending", shortfall.status)
check("the lines are on the one sale, so there is one receipt",
      db.query(SaleItem).filter(SaleItem.sale_id == shortfall.id).count() == 1,
      "one line for the two brushes, on the bag the dispensary sent")

refused = ""
try:
    pos_router.add_to_sale(
        done.id,
        schemas.SaleAddItems(items=[schemas.SaleItemIn(product_id=brush.id,
                                                       quantity=1)]),
        db=db, user=cashier, x_step_up="")
except HTTPException as exc:
    refused = str(exc.detail)
check("nothing can be added to a sale that has already been receipted",
      "already been settled" in refused,
      f"got {refused!r}; a settled sale may have been filed with the revenue "
      f"authority, and adding a line changes a document somebody has")

refused = ""
try:
    pos_router.add_to_sale(
        plain.id,
        schemas.SaleAddItems(items=[schemas.SaleItemIn(product_id=pills.id,
                                                       quantity=1)]),
        db=db, user=cashier, x_step_up="")
except HTTPException as exc:
    refused = str(exc.detail)
check("and a prescription-only medicine still cannot be sold at a till "
      "through the new door",
      "cannot be sold at a till" in refused,
      f"got {refused!r}. Both endpoints share one basket loop for exactly "
      f"this reason: a second copy would be a second place for a PP to go "
      f"over the counter with no script, no prescriber and no register entry")

refused = ""
try:
    pos_router.add_to_sale(plain.id, schemas.SaleAddItems(items=[]),
                           db=db, user=cashier, x_step_up="")
except HTTPException as exc:
    refused = str(exc.detail)
check("an empty basket is refused rather than silently doing nothing",
      "Nothing was added" in refused, repr(refused))

# ======================================================================
print("\nMONEY OWED NO LONGER COUNTS THE FUNDER'S SHARE AS A DEBT")

owed_list = pos_router.money_owed(db=db, _=cashier)
by_number = {r["sale_number"]: r for r in owed_list["items"]}
check("the part-paid bag shows the balance the patient owes",
      by_number.get("S-PART", {}).get("balance") == 5.0,
      str(by_number.get("S-PART")))
check("and it says what the scheme covered rather than leaving a blank",
      "covered" in by_number.get("S-PART", {}),
      "never a dash: a figure the screen has is a figure it should say")

# ======================================================================
print("\nTHE CALL ITSELF WRITES NOTHING")

source = (ROOT / "backend" / "app" / "services" / "till.py").read_text(
    encoding="utf-8")
wrote = [w for w in (".commit(", ".flush(", ".add(", ".delete(", ".merge(")
         if w in source]
check("the service that answers the prompt makes no write of any kind",
      not wrote, str(wrote))
rows_before = db.query(Sale).count(), db.query(Claim).count()
till.call(db, cashier)
till.call(db, dispenser)
check("and polling it changes no row",
      (db.query(Sale).count(), db.query(Claim).count()) == rows_before,
      "it is asked every twenty seconds from every screen in the product")

# ======================================================================
print("\nTHE BROWSER HALF: THE RING, THE PROMPT AND THE THREE ANSWERS")

layout = (SRC / "components" / "Layout.tsx").read_text(encoding="utf-8")
call = (SRC / "components" / "TillCall.tsx").read_text(encoding="utf-8")
pos = (SRC / "pages" / "POS.tsx").read_text(encoding="utf-8")
store = (SRC / "tillCalls.ts").read_text(encoding="utf-8")
settle = (SRC / "components" / "SettleSale.tsx").read_text(encoding="utf-8")

check("the prompt is mounted in the shell, so it reaches every screen",
      "<TillCall />" in layout,
      "mounted on the till screen alone it is a prompt for somebody who was "
      "already looking at the till")

# ... AND REACHES EVERY SCREEN FOR THE PERSON WHOSE POST IT IS, which is not
# the same as reaching everybody. The server says which; the screen has to
# act on it, or the pharmacist is interrupted again by the next release.
check("the screen asks whose post the counter is before interrupting anybody",
      "post: boolean" in call and "!answer.post" in call,
      "`mine` alone cannot tell a cashier from a pharmacist covering a till")
check("somebody covering a till is answered at the till and nowhere else",
      '!next.post && !onTill.current' in call,
      "no sound, no bar and no dialog away from the counter: the queue has "
      "somebody attending to it")
check("and nothing is remembered while they are away",
      re.search(r"!next\.post && !onTill\.current[\s\S]{0,400}?"
                r"known\.current = null", call) is not None,
      "otherwise the hour of arrivals they were not told about counts as "
      "already known, and the bar never draws when they do reach the till")
check("the till screen is recognised by where they are standing",
      'where.pathname.startsWith("/pos")' in call)
check("and the dispensing console offers the way there rather than the money",
      'to={`/pos?settle=${doneSale.id}`}' in (
          SRC / "pages" / "Dispense.tsx").read_text(encoding="utf-8"),
      "a dispenser who wants to settle it themselves goes to the till; they "
      "are not handed the counter's queue in the middle of a script")

# ONE RING. Two watchers on one arrival is two notes played twice.
rings = sorted(p.relative_to(SRC).as_posix()
               for p in SRC.rglob("*.tsx")
               if "somethingArrived(" in p.read_text(encoding="utf-8"))
check("exactly one screen makes the sound",
      rings == ["components/TillCall.tsx"], str(rings))
check("and the till's own list no longer does",
      "somethingArrived" not in pos,
      "two notes a fifth apart played twice sounds like a fault")

check("the sound is made on an arrival and not on every answer",
      "if (!before) {" in call and "arrived" in call,
      "everything is new to a page that has just opened, and a till that "
      "chimes five times on load is a till whose speakers get turned off")
check("but the first answer still DRAWS what is already waiting",
      re.search(r"if \(!before\) \{[\s\S]{0,400}?setCalling\(", call)
      is not None,
      "it used to return here, so a cashier who sat down at a counter with "
      "four bags already on it was never told about any of them - the prompt "
      "only worked for somebody signed in at the moment Finish was pressed")
check("and it does that without ringing or opening anything",
      re.search(r"if \(!before\) \{[\s\S]{0,400}?\n *\}", call)
      is not None
      and "somethingArrived" not in re.search(
          r"if \(!before\) \{([\s\S]{0,400}?)\n *\}", call).group(1),
      "a payment dialog that appears the instant somebody signs in is one "
      "they close before reading")
check("the fingerprint it compares includes the amount",
      re.search(r"function fingerprint[\s\S]{0,200}call\.owed", call)
      is not None,
      "on ids alone a claim answered later moves the figure in silence")

check("the dialog opens by itself",
      "setDialog(rightNow)" in call and "!stillTyping()" in call,
      "'automatically, they should be prompted wherever they are'")
check("but never on top of somebody's typing",
      "stillTyping" in call and "isContentEditable" in call,
      "a dialog that eats a half-typed quantity is one people close without "
      "reading")
check("and a wrong moment is a wait rather than a refusal",
      "setOwedAPop(!rightNow)" in call and "ASK_AGAIN" in call,
      "the prompt was decided on the single tick the bag arrived on, so a "
      "cashier who happened to be typing at that second got the sound, the "
      "bar, and no dialog at all - for that bag, ever. The one person it "
      "exists to interrupt is the one who is busy")
check("and closing it clears the debt, so the X wins the argument",
      "setOwedAPop(false)" in call,
      "a second bag arriving while the dialog is open records another pop as "
      "owed, and without this a cashier who closed it would have it reopened "
      "a second later")
check("a cursor parked in a search box is not typing",
      "QUIET_FOR" in call and "lastKey" in call,
      "a cashier who clicks the search box, types nothing and looks up at the "
      "queue leaves the cursor there all afternoon; a prompt waiting for the "
      "field to be left is waiting for something that will not happen")
check("and never on top of a basket at the counter",
      "busyAtCounter()" in call and "setBusyAtCounter(cart.length > 0)" in pos,
      "the till is the only screen that knows whether somebody is mid-sale")
check("the bar is still drawn when the dialog is withheld, so nothing is "
      "missed",
      'className="tc-bar"' in call and "{live && !dialog &&" in call)

check("the payment type is pre-selected from what the dispensary chose",
      "live.agreed_payment || BY_DEFAULT" in call,
      "the patient said card at the dispensary; the machine is ready and the "
      "dialog should open on card")
check("and it is still changeable, because the dialog is the same Tenders "
      "the till uses",
      "<Tenders" in settle)

check("the dialog offers 'add more goods'",
      '"Add more goods"' in call and "addMore" in call)
check("which opens the till on that bag rather than copying its basket",
      "navigate(`/pos?add=" in call and 'params.get("add")' in pos,
      "a second basket somewhere else would be a second place for a "
      "prescription-only medicine to be sold")
check("and adding goes to the sale, not to a new one",
      "/items`" in pos and "addToWaitingBag" in pos, "")

check("the dialog offers 'deal with it later'",
      '"Deal with it later"' in call and "putItOff" in call)
check("which keeps it at the top of Awaiting payment",
      "tillCalls.putOff()" in pos and "fresh" in pos,
      "a decision to defer that leaves the row twentieth in a list of twenty "
      "is a decision to lose it")
check("and marks it fresh in words rather than only by position",
      'badge fresh' in pos,
      "a row merely out of date order reads as the sort being broken")
check("nothing is taken by putting it off",
      "Nothing has been taken" in call)

check("a bag whose amount changed stops being 'later'",
      "owedWhenPutOff" in call and "tillCalls.forget(c.id)" in call,
      "a bag put off at four dollars and now wanting forty is a NEW call, "
      "not one somebody has already decided about")
check("and anything settled elsewhere stops being 'later' too",
      "keepOnly" in call and "keepOnly" in store and "keepOnly" in pos,
      "otherwise a settled bag stays pinned to the top for the rest of the "
      "shift")

check("putting something off is not written on the sale",
      "sessionStorage" in store and "pharmacy_id" not in store,
      "it is a fact about one person at one counter for the next few "
      "minutes; a column would still be set by somebody who has gone home")
check("and a browser that refuses storage still prompts",
      store.count("catch") >= 2,
      "the worst case has to be one prompt too many, never a payment nobody "
      "is told about")

# ======================================================================
print("\nAND A COUNTER IS NOT SHOWN THE WHOLE DISPENSARY")

check("the dispensary's script screens are gated on dispensing a script",
      'const SCRIPTS = "dispense.prescription";' in layout,
      "a cashier holds `dispense.otc` and nothing else, which is the line "
      "between the two")
gated = len(re.findall(r"needs: SCRIPTS", layout))
check("and that gate is on the whole of the script side, not one screen",
      gated >= 10, f"only {gated} screens carry it")
check("the dispensary screen itself survives, because a cashier may sell "
      "over the counter",
      re.search(r'to: "/dispense".{0,90}needs: DISPENSES', layout, re.S)
      is not None,
      "gating it on one of the three routes would hide it from somebody "
      "entitled to it")
check("any one of the three routes is enough, which `some` and not `every` "
      "says",
      "want.some((cap) => session.can(cap))" in layout,
      "these are alternative routes to one screen, not a set of "
      "requirements")
check("the command palette is gated on the same capabilities as the rail",
      "needs: DISPENSES }" in layout and "group: \"Dispensing\", needs: SCRIPTS"
      in layout,
      "a dispensary hidden from the rail and offered by Ctrl+K is hidden "
      "from the person who reads and offered to the person who types")
check("and the unknown case still shows everything",
      # `mine(NAV)` where it used to be a bare `NAV`: the sections are put in
      # this person's order before anything is filtered, and the unknown case
      # skips only the filtering. Matched loosely on purpose — what this
      # check is about is that the branch returns the WHOLE rail, not which
      # order it is in.
      re.search(r"if \(!session\.known\) return (?:mine\()?NAV\)?;", layout)
      is not None
      and "|| !session.known" in layout,
      "a slow or failed read of the session has to look slow rather than "
      "look like a smaller product")
check("and putting somebody's own section first reorders the rail without "
      "shortening it",
      re.search(r"const mine = [^;]*\.sort\(", layout, re.S) is not None
      and re.search(r"const mine = [^;]*\.filter\(", layout, re.S) is None,
      "a sort keeps every section; a filter hides one, and a section missing "
      "from a rail is a feature somebody reports as lost")

# ======================================================================
print("\nSO THIS IS WHAT A CASHIER'S SIDEBAR ACTUALLY COMES TO")
#
# Worked out rather than asserted screen by screen: the rail is read out of
# the source, the gates are resolved through the capability table, and the
# answer is the list. A check that named ten routes by hand would pass
# against a rail that had quietly lost the till.
from app.services.permissions import CAPABILITIES              # noqa: E402
from app.auth import ROLES                                     # noqa: E402

GATES = {}
for name in ("SCRIPTS", "CLAIMS", "STOCK", "STOCK_SIGNS", "CRM"):
    found = re.search(rf'^const {name} = "([a-z_.]+)";', layout, re.M)
    GATES[name] = [found.group(1)] if found else []
many = re.search(r"^const DISPENSES = \[([^\]]+)\];", layout, re.M)
GATES["DISPENSES"] = re.findall(r'"([a-z_.]+)"', many.group(1)) if many else []
check("every gate named in the rail resolves to a real capability",
      all(GATES.values())
      and set(sum(GATES.values(), [])) <= {k for k, _s, _r in CAPABILITIES},
      str(GATES))


def holds(role: str) -> set[str]:
    """What a role has before anybody is granted anything by name."""
    if role == "admin":
        return {key for key, _said, _roles in CAPABILITIES}
    return {key for key, _said, roles in CAPABILITIES if role in roles}


def rail_for(role: str, *, one_branch: bool = True) -> list[str]:
    """The rail as one person would actually read it.

    `one_branch` because most staff are placed at a shop: a screen marked
    `groupWide` compares branches and a person who can see one gets a
    comparison with one column, which reads as a broken screen rather than a
    smaller one. `platform` is whoever operates RX5000 and never a customer.
    """
    mine = holds(role)
    seen = []
    for route, needs in re.findall(r'\{ to: "([^"]+)",([\s\S]{0,300}?)\},\s*\n',
                                   layout):
        if "platform: true" in needs:
            continue
        if one_branch and "groupWide: true" in needs:
            continue
        gate = re.search(r'needs: (?:(\[[^\]]*\])|([A-Z_]+)|"([a-z_.]+)")', needs)
        if not gate:
            seen.append(route)
            continue
        if gate.group(2):
            want = GATES.get(gate.group(2), [])
        elif gate.group(3):
            want = [gate.group(3)]
        else:
            want = re.findall(r'"([a-z_.]+)"', gate.group(1))
        if any(cap in mine for cap in want):
            seen.append(route)
    return seen


counter = rail_for("cashier")
check("the rail was read and is not empty, or nothing below means anything",
      len(counter) > 3, str(counter))
print(f"       a cashier sees: {', '.join(counter)}")

MUST_SEE = ["/pos", "/shifts", "/dispense", "/patients", "/money-owed",
            "/laybys"]
missing = [r for r in MUST_SEE if r not in counter]
check("a cashier still has the till, the drawer, the counter sale, the "
      "patients and the money owed",
      not missing, f"missing {missing}")

MUST_NOT = ["/scripts", "/repeats", "/to-follows", "/will-call",
            "/dispensing-history", "/register", "/compounding", "/my-codes",
            "/deliveries", "/drivers", "/reminders", "/dispensary/operations",
            "/claiming", "/claim-recovery", "/claims-held", "/remittances",
            "/ledger", "/reconciliation", "/payables", "/periods",
            "/stock", "/stock-take", "/orders", "/suppliers", "/recall",
            "/branches", "/compliance", "/head-office"]
shown = [r for r in MUST_NOT if r in counter]
check("and none of the dispensary, the claims cycle, the books or the stock "
      "room",
      not shown,
      f"still offered: {shown}. 'They don't have to see the whole dispensary "
      f"shenanigans. They just have to see the till and other necessary "
      f"tools.'")
# THE SIX COMMERCIAL SCREENS, WHICH USED TO BE IN EVERYBODY'S RAIL.
#
# Cases, key accounts, leads, opportunities, campaigns and revenue
# intelligence were ungated at both ends: no capability existed for them and
# their four routers were gated on being signed in and nothing more, so the
# pharmacy's whole prospect list was readable by anybody with a login. They
# are `crm.work` now, at both ends — the rail AND `crm_router`,
# `leads_router`, `marketing_router`, `helpdesk_router` — because hiding a
# menu entry over an open door is not a permission.
CRM_SCREENS = ["/helpdesk", "/accounts", "/leads", "/pipeline", "/marketing",
               "/crm-reports"]
still_open = [r for r in CRM_SCREENS if r in counter]
check("a cashier is no longer offered the sales pipeline",
      not still_open,
      f"still in a counter's rail: {still_open}")

ROUTERS = ["crm_router.py", "leads_router.py", "marketing_router.py",
           "helpdesk_router.py"]
ungated = [name for name in ROUTERS
           if 'requires("crm.work")' not in
           (ROOT / "backend" / "app" / "routers" / name).read_text(encoding="utf-8")]
check("and the four routers behind those screens are gated on the same "
      "capability, not merely on being signed in",
      not ungated,
      f"{ungated} would still answer a cashier who typed the URL, which "
      f"makes the hidden menu entry decoration")

selling = rail_for("sales")
check("somebody hired to sell has the six screens",
      all(r in selling for r in CRM_SCREENS),
      f"a sales role sees: {selling}")
check("and none of the dispensary, the claims cycle, the stock room or the "
      "books",
      not [r for r in ("/dispense", "/scripts", "/stock", "/orders",
                       "/ledger", "/reconciliation", "/payables", "/claiming")
           if r in selling],
      f"a sales role sees: {selling}")
# WHAT A SALESPERSON STILL SEES AND ARGUABLY SHOULD NOT, written down rather
# than hidden. The Front Shop's own screens — the till, the cash office, the
# lay-bys, the money owed — carry no capability between them, so they are in
# everybody's rail and always were. Gating them is a decision about who may
# stand at a counter, which is a bigger question than adding a role, and
# inventing the answer here would hide the till from an accountant and a
# supervisor on the way past. It is named so the next person reads a decision.
front = [r for r in ("/pos", "/shifts", "/fiscal", "/laybys", "/money-owed")
         if r in selling]
print(f"       still open to everybody, deliberately: {', '.join(front)} — "
      f"no capability exists for the Front Shop's own screens")

for role, route in [("pharmacist", "/scripts"), ("pharmacist", "/dispense"),
                    ("manager", "/ledger"), ("accountant", "/payables"),
                    ("assistant", "/stock-take"), ("supervisor", "/branches"),
                    ("admin", "/claiming"), ("manager", "/leads"),
                    ("admin", "/helpdesk")]:
    check(f"a {role} still has {route}", route in rail_for(role),
          "hiding a screen from somebody entitled to it costs their belief "
          "that the product works, and is not even recoverable by trying")

# ---- and the rail leads with the work, for the person doing it -----------
#
# The sections descend by how often a pharmacy as a whole touches them, which
# is the wrong order for every individual in it. `WORKS_IN` lifts somebody's
# own section to the top and names the screen they land on at sign-in, and
# the two have to be the same decision or the rail and the sign-in send one
# person to two places.
session_ts = (ROOT / "frontend" / "src" / "session.tsx").read_text(encoding="utf-8")
works = {role: (section, at) for role, section, at in re.findall(
    r'^\s*(\w+): \{ section: "([^"]+)", at: "([^"]+)" \},', session_ts, re.M)}
check("every role the product has says where it works",
      set(works) == set(ROLES),
      f"missing {sorted(set(ROLES) - set(works))}, "
      f"unknown {sorted(set(works) - set(ROLES))}")

sections = re.findall(r'^\s*section: "([^"]+)",', layout, re.M)
for role, (section, at) in sorted(works.items()):
    check(f"a {role} leads with {section}", section in sections,
          f"no section called {section!r} in the rail: {sections}")
    # The Command Centre is everybody's route and is not in a role's own
    # section, so it is the one landing screen the rail cannot vouch for.
    check(f"and lands on {at}, which is a screen they may open",
          at == "/" or at in rail_for(role),
          f"a {role} lands on {at} and the server would refuse it")

# ======================================================================
print()
db.close()
engine.dispose()                    # Windows will not unlink an open file.
_SCRATCH.unlink(missing_ok=True)

print(f"  {passed} passed, {failed} failed\n")
if failed:
    print("  The counter is the end of every dispensing in this product. A "
          "prompt that calls the wrong person, names the wrong figure or "
          "reaches across a branch is worse than no prompt: it is a cashier "
          "confidently collecting the wrong money.")
    raise SystemExit(1)
print("  money sent to the till rings at the till, for the person standing "
      "there, for what the patient actually owes - and they can take it, add "
      "to it, or come back to it")
