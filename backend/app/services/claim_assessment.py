"""What the funders actually paid against what was asked, and why they differ.

TWO QUESTIONS, NOT ONE

"Did they pay this script correctly" is answerable from one line: claimed,
paid, the difference, and the reason given. That is the assessment, and a
pharmacy querying one script needs exactly it.

"Are they paying us correctly" is not answerable from one line at all, and it
is the question that is worth money. Seven hundred lines short by a few cents
each is not seven hundred problems; it is one tariff disagreement, worth one
telephone call. Reading them individually is how a pharmacy spends a week
confirming what a single pattern would have said in a sentence.

So this reports both: every short payment, and the few things wrong with them.

WHAT MAKES A PATTERN WORTH REPORTING

Three things, all of which have to hold:

  IT REPEATS. Twice is chance. A pattern is claimed only where the same thing
  has happened enough times that it cannot be a run of bad luck.

  IT COSTS. A hundred lines short by a cent is a rounding difference somebody
  should know about and nobody should telephone a funder about. The patterns
  are ordered by money lost, not by how many lines they touch.

  IT HAS A NEXT STEP. "CIMAS pays 8% under on dispensing fees" is a
  conversation. "Some claims were short" is a feeling. Every finding here
  names the scheme, the sum and what to do, or it is not reported.

WHAT THIS DELIBERATELY DOES NOT DO

Decide anything. A tariff disagreement may be the funder being wrong or the
pharmacy pricing above an agreement it signed. This says which it looks like
and how much it is worth; the person who knows the agreement decides.
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from . import claim_recovery
from ..models import (Claim, MedicalAid, Patient, Remittance, RemittanceLine,
                      Sale, SaleItem)

# A REMITTANCE WITH NO PAYMENT DATE IS STILL A REMITTANCE.
#
# Every money screen narrowed on `payment_date >= since`, which quietly
# excludes any advice that arrived without one — and a spreadsheet schedule
# very often has none, because the scheme is telling you what it owes rather
# than announcing a payment run. Imported, it matched 400 claims and then
# appeared on nothing: not the recovery figures, not the short payments, not
# the correction queue. 293 short payments invisible, and no error anywhere.
#
# Undated is included. A date nobody wrote down is not a reason to pretend the
# money did not arrive.
def DATED_SINCE(since):
    """Within the window, or undated."""
    from sqlalchemy import or_
    return or_(Remittance.payment_date >= since,
               Remittance.payment_date.is_(None))


#: Below this a difference is rounding, not a short payment. Funders round
#: differently from us and a cent either way is not worth anybody's morning.
NOISE = 0.05

#: How many times something has to happen before it is a pattern rather than
#: a run. Twice is chance.
REPEATS = 3


@dataclass
class Finding:
    """One thing wrong, across many lines, with what it costs."""
    kind: str
    scheme: str
    scheme_id: int
    said: str
    fix: str
    lines: int
    lost: float

    def as_dict(self) -> dict:
        return {"kind": self.kind, "scheme": self.scheme,
                "scheme_id": self.scheme_id, "said": self.said, "fix": self.fix,
                "lines": self.lines, "lost": round(self.lost, 2)}


def _short_lines(db: Session, *, days: int, scheme_id: int | None):
    """Every line a funder paid less for than was claimed."""
    since = date.today() - timedelta(days=max(1, days))
    q = (db.query(RemittanceLine, Remittance, Claim, MedicalAid, Patient)
         .join(Remittance, RemittanceLine.remittance_id == Remittance.id)
         .join(Claim, RemittanceLine.claim_id == Claim.id)
         .join(MedicalAid, Claim.medical_aid_id == MedicalAid.id)
         .join(Patient, Claim.patient_id == Patient.id)
         .filter(RemittanceLine.claim_id.isnot(None))
         .filter(DATED_SINCE(since))
         .filter(RemittanceLine.amount_claimed
                 - RemittanceLine.amount_paid > NOISE))
    if scheme_id is not None:
        q = q.filter(Claim.medical_aid_id == scheme_id)
    return q.all()


def lines(db: Session, *, days: int = 270, scheme_id: int | None = None,
          limit: int = 300, currency: str = "") -> dict:
    """Every short payment, biggest shortfall first.

    The assessment proper: one row per line, with what was asked, what came,
    the difference and the reason the funder gave for it.
    """
    out = []
    for line, remittance, claim, scheme, patient in _short_lines(
            db, days=days, scheme_id=scheme_id):
        claimed = round(float(line.amount_claimed or 0), 2)
        paid = round(float(line.amount_paid or 0), 2)
        out.append({
            "line_id": line.id,
            "claim_id": claim.id,
            "claim_number": claim.claim_number,
            "scheme": scheme.name,
            "scheme_id": scheme.id,
            "currency": (remittance.currency_code or "USD").upper(),
            "patient": f"{patient.first_name} {patient.last_name}",
            "patient_id": patient.id,
            "service_date": (line.service_date.isoformat()
                             if line.service_date else None),
            "claimed": claimed,
            "paid": paid,
            "short": round(claimed - paid, 2),
            # As a share, because that is what tells a tariff disagreement
            # (the same percentage every time) from a levy (the same amount).
            "short_percent": round(((claimed - paid) / claimed) * 100, 1)
            if claimed > 0 else 0.0,
            "reason_code": line.reason_code or "",
            "reason": line.reason or "",
            "status": line.status,
        })
    # WHAT WAS HELD BACK, PER CURRENCY, BECAUSE IT WAS BEING ADDED UP.
    #
    # This summed `short` across every line and handed back one figure, and the
    # screen labelled it with the first line's currency — so a pharmacy with
    # USD and ZWG short payments read a total that was neither, under the name
    # of whichever happened to sort first. The arithmetic and the label were
    # both wrong and the number looked authoritative.
    #
    # Sorting had the same fault: biggest shortfall first, across currencies,
    # puts every ZWG line above every USD one because the number is larger. The
    # biggest number is not the biggest debt.
    books: dict[str, dict] = {}
    for r in out:
        book = books.setdefault(r["currency"], {"lines": 0, "lost": 0.0})
        book["lines"] += 1
        book["lost"] = round(book["lost"] + r["short"], 2)

    if currency:
        out = [r for r in out if r["currency"].upper() == currency.upper()]

    out.sort(key=lambda r: (r["currency"], -r["short"]))

    # `lost` CARRIES ITS CURRENCY OR IT IS A TRAP.
    #
    # Narrowed to one currency this is that currency's shortfall and obviously
    # fine. Across all of them it was the sum of every shortfall in every
    # currency — USD 15 and ZWG 2,000 reported as 2,015 — and whatever the
    # screen in front of it did, any other reader of this answer got a figure
    # that is neither currency with nothing saying so.
    #
    # So when more than one book exists and none has been chosen, `lost` is
    # the LARGEST book's shortfall and `lost_currency` names it. One figure,
    # one currency, true as read. `by_currency` holds the rest.
    biggest = max(books.items(), key=lambda kv: kv[1]["lost"],
                  default=(currency.upper(), {"lost": 0.0}))
    lost = (round(sum(r["short"] for r in out), 2) if currency or len(books) < 2
            else biggest[1]["lost"])
    lost_currency = (currency.upper() if currency
                     else next(iter(books), "") if len(books) < 2
                     else biggest[0])

    return {"total": len(out), "shown": min(len(out), limit),
            "lost": lost,
            "lost_currency": lost_currency,
            "currency": currency.upper(),
            "currencies": claim_recovery.trading_currencies(books),
            "by_currency": books,
            "lines": out[:max(1, limit)]}


def findings(db: Session, *, days: int = 270,
             scheme_id: int | None = None, currency: str = "") -> list[dict]:
    """The few things wrong, rather than the many lines they are wrong on.

    Narrowed to one currency where asked, because a finding's worth is a sum
    and a sum across two currencies is not a figure anybody can act on.
    """
    rows = _short_lines(db, days=days, scheme_id=scheme_id)
    if currency:
        rows = [r for r in rows
                if (r[1].currency_code or "USD").upper() == currency.upper()]
    if not rows:
        return []

    by_scheme: dict[int, list] = {}
    for row in rows:
        by_scheme.setdefault(row[3].id, []).append(row)

    found: list[Finding] = []
    for sid, group in by_scheme.items():
        scheme = group[0][3]
        shorts = [(float(l.amount_claimed or 0), float(l.amount_paid or 0),
                   l.reason_code or "", l.reason or "")
                  for l, _r, _c, _s, _p in group]
        lost = sum(c - p for c, p, _, _ in shorts)

        # ---- what the funder SAID, which beats what the shape suggests --
        #
        # ORDER MATTERS HERE AND I HAD IT BACKWARDS. The shape findings below
        # infer a cause from the arithmetic; this one reads the cause the
        # funder actually stated. When they disagree the funder wins — they
        # know why they did it and I am guessing from three numbers.
        #
        # It showed up on a test where three lines happened to be short by
        # exactly 40 each: reported as "took exactly 40.00 off 3 lines", a
        # levy, while every one of them said "No valid pre-authorisation was
        # held". True arithmetic, wrong story, and the wrong next step — one
        # sends somebody to the till rules and the other to the authorisations.
        reasons: dict[str, tuple[int, float]] = {}
        for c, p_, code, said in shorts:
            key = said or code
            if not key:
                continue
            n, cost = reasons.get(key, (0, 0.0))
            reasons[key] = (n + 1, cost + (c - p_))
        explained = 0
        for said, (n, cost) in sorted(reasons.items(), key=lambda kv: -kv[1][1]):
            if n < REPEATS:
                continue
            share = cost / lost if lost else 0
            if share < 0.4:
                continue
            explained = max(explained, n)
            found.append(Finding(
                "reason", scheme.name, sid,
                f"{int(share * 100)}% of what {scheme.name} has held back is "
                f"for one reason: {said}",
                "One cause doing most of the damage is the one worth fixing "
                "first — it is a single change at this end or a single "
                "question at theirs.",
                n, cost))

        # ---- the same percentage every time: a tariff disagreement ---------
        #
        # Only where the funder did not already explain it. A consistent
        # percentage IS the shape of a tariff repricing, but if they have said
        # so the finding above says it better, and if they have said something
        # else they are right and this is a coincidence.
        shares = [round(((c - p_) / c) * 100, 1) for c, p_, _, _ in shorts if c > 0]
        if len(shares) >= REPEATS and explained < len(shares):
            spread = statistics.pstdev(shares) if len(shares) > 1 else 0.0
            middle = statistics.median(shares)
            if spread <= 1.5 and middle >= 1.0:
                found.append(Finding(
                    "tariff", scheme.name, sid,
                    f"{scheme.name} is paying about {middle:.0f}% under on "
                    f"{len(shares)} lines, and by almost exactly that much "
                    f"every time.",
                    "A consistent percentage is a tariff disagreement rather "
                    "than a series of mistakes — one conversation about the "
                    "agreed rate, not a query per script.",
                    len(shares), lost))

        # ---- the same amount every time: a levy nobody accounted for -------
        amounts = [round(c - p_, 2) for c, p_, _, _ in shorts]
        common = max(set(amounts), key=amounts.count) if amounts else 0.0
        repeats = amounts.count(common)
        if repeats >= REPEATS and common > NOISE and explained < repeats:
            found.append(Finding(
                "levy", scheme.name, sid,
                f"{scheme.name} took exactly {common:.2f} off {repeats} lines.",
                "The same amount every time is a co-payment or levy being "
                "deducted that the claim did not allow for. If it is the "
                "member's to pay, it should be taken at the till rather than "
                "written off here.",
                repeats, common * repeats))

    found.sort(key=lambda f: -f.lost)
    return [f.as_dict() for f in found]


def assessment(db: Session, *, days: int = 270,
               scheme_id: int | None = None, currency: str = "") -> dict:
    """Both halves: what is wrong, and the lines it is wrong on."""
    detail = lines(db, days=days, scheme_id=scheme_id, currency=currency)
    return {
        "findings": findings(db, days=days, scheme_id=scheme_id,
                             currency=currency),
        **detail,
    }
