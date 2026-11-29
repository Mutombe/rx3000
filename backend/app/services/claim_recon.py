"""The reference names the claim, and something else disagrees.

WHAT THIS IS FOR

`claim_matching` answers "which claim is this payment for". This answers the
question underneath it, which is the one that actually stops a reconciliation:
the payment has ALREADY been identified - the funder quoted our own claim
number - and it still cannot be knocked off, because one other fact on the
line contradicts the claim.

There are exactly three of those facts, and each needs a different person to
decide:

    THE SCHEME      the money came from a different funder than the claim
                    names. A group paying for its subsidiary, a society
                    settling its own ZiG arm. Real, and not something a rule
                    may assume, so it waits for somebody to authorise it.

    THE CURRENCY    they settled in a currency we did not claim in.
                    Converting means choosing a rate, and the rate decides
                    how much was actually recovered - so nothing converts by
                    itself. Until somebody decides, the claim credits nothing
                    and reads as fully outstanding, which is the honest state.

    THE MEMBERSHIP  the reference is right and the member number is not. A
                    dependant billed under the policyholder, a card retyped,
                    a membership that changed mid-year.

Computed in ONE pass rather than three, because they are one query - the
lines whose reference names a claim we hold - and three passes over the same
rows is how three screens come to disagree about how many there are.

A LINE MAY DISAGREE TWICE. It is reported under the strongest concern it
raises: the scheme first, because money arriving from a funder nobody expected
is a different question from a rate; then the currency, which is a decision
nobody can take for you; then the membership. It is never listed twice, so
the three counts add up to the number of lines and a person clearing one
queue is not clearing another's rows behind their back.

WHAT NH263 SAYS, SEPARATELY

CareXpress's own reconciliation tool uploads an NH263 report and matches it to
their claims schedule by member number and treatment date, because their
system has no other way to hear from NH263. Ours submits to NH263 live and
keeps the answer on the claim - the transaction number, the status, the
amount they allowed, the words they said. So the same reconciliation is a
read here rather than an upload, and it is better evidence: it is what NH263
told US about THIS claim, not a line in a report matched back by guesswork.

The three-way question stays the same, and it is the valuable one: NH263 said
they would pay, the funder's remittance has not arrived, and those are
different people to telephone.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from . import currency as currency_svc
from .nexus_member import membership_stem
from ..models import (Claim, MedicalAid, Patient, Remittance, RemittanceLine,
                      Sale)

#: Why a line that names a claim still cannot be knocked off.
SCHEME = "scheme"
CURRENCY = "currency"
MEMBER = "member"

#: The order they are decided in, strongest concern first. A line raising two
#: is reported under the first of these it matches and under no other.
CONCERNS = (SCHEME, CURRENCY, MEMBER)

#: Aging, as a pharmacy's own debtors are aged. The last bucket is open at the
#: top because "older than ninety days" is one conversation with a funder,
#: not four.
BUCKETS = ((0, 30), (31, 60), (61, 90), (91, None))


def _tidy(value: str | None) -> str:
    return "".join(ch for ch in (value or "").lower() if ch.isalnum())


def bucket_of(days: int) -> str:
    for low, high in BUCKETS:
        if days >= low and (high is None or days <= high):
            return f"{low}-{high} days" if high else f"over {low} days"
    return "not dated"


def _answered(claim: Claim) -> dict:
    """What NH263 said about this claim, read off the claim itself.

    A REFUSAL IS THEIRS OR OURS AND THE RECORD SAYS WHICH. A claim carrying
    their transaction number was answered by them; one carrying none never
    reached them, and the two are different problems with different people to
    chase. Reported as separate states rather than folded into "unpaid",
    because a claim that never went is ours to send and a claim they refused
    is ours to query.
    """
    txn = (claim.capture_transaction_id or "").strip()
    if not txn:
        return {"heard": False,
                "state": "never went to NH263",
                "says": "This claim carries no transaction number, so NH263 "
                        "never answered it. It is ours to send, not theirs "
                        "to pay."}
    allowed = float(claim.amount_approved or 0)
    state = (claim.status or "").lower()
    if state == "rejected":
        return {"heard": True, "state": "refused", "allowed": allowed,
                "says": "NH263 refused this claim. Chasing the funder for "
                        "money will not move it; the refusal has to be "
                        "answered or the patient billed."}
    if state == "reversed":
        return {"heard": True, "state": "reversed", "allowed": 0.0,
                "says": "This claim was reversed, so there is nothing "
                        "outstanding to recover. A balance here is already "
                        "explained."}
    if state == "partial":
        return {"heard": True, "state": "part allowed", "allowed": allowed,
                "says": f"NH263 allowed {allowed:,.2f} of this claim. The "
                        f"rest is the patient's, not the funder's, and is "
                        f"not a shortfall to chase."}
    return {"heard": True, "state": "allowed", "allowed": allowed,
            "says": f"NH263 said this claim would be paid in full "
                    f"({allowed:,.2f}). If no remittance has arrived, this "
                    f"is the funder to telephone and this is the "
                    f"transaction number to quote."}


def _paid_on(db: Session, claim_ids: list[int]) -> dict[int, float]:
    """What has actually been knocked off each claim, in one query.

    Asked per claim this was one round trip per row, and the screens that
    need it are lists. See `the-orm-sends-one-insert-per-row`: the shape of
    the question is per claim, the shape of the answer has to be per page.
    """
    if not claim_ids:
        return {}
    rows = (db.query(RemittanceLine.claim_id,
                     func.coalesce(func.sum(RemittanceLine.amount_paid), 0.0))
            .filter(RemittanceLine.claim_id.in_(claim_ids))
            .group_by(RemittanceLine.claim_id).all())
    return {cid: float(paid or 0) for cid, paid in rows}


# ---------------------------------------------------------------------------
#  The three queues, in one pass
# ---------------------------------------------------------------------------

def _named_claim(db: Session, lines: list[RemittanceLine]) -> dict[int, Claim]:
    """For each line, the claim its reference names - exactly, or not at all.

    DELIBERATELY ONLY THE EXACT NUMBER. The looser rungs of `era._match_line`
    belong to the matcher; the point of these three queues is that
    identification is NOT in doubt - the funder quoted our number - and only
    one other fact disagrees. A fuzzy reference would put "we think this is
    probably that claim, and also the scheme is wrong" in front of somebody,
    which is two questions and no decision.
    """
    wanted = {(line.claim_reference or "").strip()
              for line in lines if (line.claim_reference or "").strip()}
    if not wanted:
        return {}
    found = (db.query(Claim)
             .filter(Claim.claim_number.in_(sorted(wanted)))
             .all())
    by_number = {(c.claim_number or "").strip(): c for c in found}
    out = {}
    for line in lines:
        claim = by_number.get((line.claim_reference or "").strip())
        if claim is not None:
            out[line.id] = claim
    return out


def disagreements(db: Session, *, limit: int = 500) -> dict:
    """Every unmatched line whose reference names a claim, sorted by concern.

    One pass. The three queues read their own slice of this, so the counts
    on the three tabs cannot drift apart.
    """
    lines = (db.query(RemittanceLine)
             .filter(RemittanceLine.claim_id.is_(None))
             .filter(RemittanceLine.claim_reference != "")
             # A DECISION SOMEBODY HAS ALREADY TAKEN IS NOT A QUESTION. A
             # queue that offers it again tomorrow is a queue people stop
             # reading, and then it stops being cleared at all.
             .filter(or_(RemittanceLine.set_aside.is_(None),
                         RemittanceLine.set_aside == ""))
             .order_by(RemittanceLine.id.desc())
             .limit(limit).all())
    named = _named_claim(db, lines)
    if not named:
        return {key: [] for key in CONCERNS}

    claims = list({c.id: c for c in named.values()}.values())
    schemes = {a.id: a for a in db.query(MedicalAid)
               .filter(MedicalAid.id.in_([c.medical_aid_id for c in claims
                                          if c.medical_aid_id])).all()}
    patients = {p.id: p for p in db.query(Patient)
                .filter(Patient.id.in_([c.patient_id for c in claims
                                        if c.patient_id])).all()}
    advices = {r.id: r for r in db.query(Remittance)
               .filter(Remittance.id.in_([l.remittance_id for l in lines
                                          if l.remittance_id])).all()}

    out: dict[str, list] = {key: [] for key in CONCERNS}
    for line in lines:
        claim = named.get(line.id)
        if claim is None:
            continue
        advice = advices.get(line.remittance_id)
        scheme = schemes.get(claim.medical_aid_id)
        patient = patients.get(claim.patient_id)

        their_scheme = (advice.funder_id or "") if advice else ""
        ours_scheme = (scheme.scheme_code or "") if scheme else ""
        their_money = (advice.currency_code or "") if advice else ""
        our_money = (claim.currency_code or "") or currency_svc.base_code()
        their_member = line.policy_number or ""
        our_member = (patient.medical_aid_number or "") if patient else ""

        row = {
            "line_id": line.id,
            "claim_id": claim.id,
            "claim_number": claim.claim_number,
            "scheme": scheme.name if scheme else "no scheme on the claim",
            "patient": (f"{patient.first_name} {patient.last_name}".strip()
                        if patient else "no patient on the claim"),
            "service_date": (line.service_date.isoformat()
                             if line.service_date else ""),
            "claimed": float(claim.amount_claimed or 0),
            "paid": float(line.amount_paid or 0),
            "advice": advice.remittance_number if advice else "",
            "source": (advice.source or "") if advice else "",
        }

        if their_scheme and ours_scheme and _tidy(their_scheme) != _tidy(ours_scheme):
            out[SCHEME].append({**row,
                "their_scheme": their_scheme, "our_scheme": ours_scheme,
                "says": f"{their_scheme} paid a claim this pharmacy filed "
                        f"under {scheme.name if scheme else ours_scheme}. "
                        f"The reference is ours, so the payment is for this "
                        f"script - but money arriving from a funder nobody "
                        f"expected is authorised by a person, not by a rule."})
            continue

        if their_money and _tidy(their_money) != _tidy(our_money):
            when = (claim.created_at.date() if claim.created_at
                    else date.today())
            rate, comes_to = _rate_for(db, their_money, our_money, when,
                                       float(line.amount_paid or 0))
            out[CURRENCY].append({**row,
                "their_currency": their_money, "our_currency": our_money,
                "rate": rate,
                "comes_to": comes_to,
                "says": f"Claimed in {our_money} and settled in "
                        f"{their_money}. Converting means choosing a rate and "
                        f"the rate decides how much was actually recovered, "
                        f"so nothing is converted here until somebody says "
                        f"so. Until then this claim credits nothing and its "
                        f"full value still counts as outstanding."})
            continue

        if (their_member and our_member
                and membership_stem(their_member) != membership_stem(our_member)):
            out[MEMBER].append({**row,
                "their_member": their_member, "our_member": our_member,
                "says": f"The advice quotes membership {their_member}; this "
                        f"claim is for {our_member}. The reference is ours "
                        f"and the money is real, so this is usually a "
                        f"dependant billed under the policyholder or a card "
                        f"retyped - but it is somebody's balance, so it is "
                        f"looked at rather than assumed."})
            continue

    return out


def _rate_for(db: Session, theirs: str, ours: str, when: date,
              amount: float) -> tuple[float | None, float | None]:
    """The rate on that day, and what their payment comes to in our currency.

    THE RATE DIVIDES, IT DOES NOT MULTIPLY. `current_rate` is "units of this
    currency that buy one unit of the base", so ZWG at 35 means 35 ZWG to the
    dollar and a payment of ZWG 665 is USD 19 - not 23,275. Written through
    `to_base`/`from_base` rather than by hand so that the one place in this
    product which knows the direction stays the only place that knows it.

    Both legs, because neither side is guaranteed to be the base currency: a
    ZWG claim settled in USD is the same question pointing the other way.

    Returns (None, None) where there is no rate on record. A rate nobody
    wrote down is not a rate to guess - guessing one misstates what was
    recovered, which is the entire thing this queue exists to stop.
    """
    at = datetime.combine(when, datetime.min.time())
    try:
        theirs_rate = currency_svc.current_rate(db, theirs, at)
        ours_rate = currency_svc.current_rate(db, ours, at)
    except Exception:
        return None, None
    if not theirs_rate or not ours_rate:
        return None, None
    in_base = currency_svc.to_base(amount, theirs, theirs_rate)
    return theirs_rate, currency_svc.from_base(in_base, ours, ours_rate)


def _line_and_claim(db: Session, line_id: int, claim_id: int | None = None):
    line = db.get(RemittanceLine, line_id)
    if line is None:
        raise ValueError("That payment line no longer exists.")
    if line.claim_id:
        raise ValueError("That payment is already against a claim.")
    reference = (line.claim_reference or "").strip()
    claim = (db.get(Claim, claim_id) if claim_id else
             db.query(Claim).filter(Claim.claim_number == reference).first())
    if claim is None:
        raise ValueError(
            "The claim that line names is no longer here, so there is "
            "nothing to settle it against.")
    return line, claim


def authorise_cross_scheme(db: Session, line_id: int, who: str) -> dict:
    """Say out loud that this funder may settle this scheme's claim.

    The gate itself lives in `claim_matching.attach`, which refuses a
    cross-scheme match unless it is told. This is the place a person tells
    it, and the only one - so the refusal stays a refusal everywhere else.
    """
    from . import claim_matching
    line, claim = _line_and_claim(db, line_id)
    crossing = claim_matching.crosses_schemes(db, line, claim)
    claim_matching.attach(db, line, claim, across_schemes=True)
    line.resolution_note = (
        f"Cross-scheme payment authorised by {who}: {crossing or 'schemes differ'}."
    )[:300]
    db.commit()
    return {"claim_number": claim.claim_number,
            "says": f"{line.amount_paid:,.2f} knocked off "
                    f"{claim.claim_number}. Recorded as a cross-scheme "
                    f"match, which is what a month-end review looks for."}


def convert(db: Session, line_id: int, rate: float, who: str) -> dict:
    """Credit a payment made in another currency, at a rate somebody chose.

    `amount_paid` becomes the figure credited, because that is what settles
    the claim and what every recovery figure reads. What the advice actually
    said is kept beside it, with the rate - the funder will quote their own
    number back, and a reconciliation that cannot produce it has lost the
    argument before it starts.
    """
    line, claim = _line_and_claim(db, line_id)
    advice = db.get(Remittance, line.remittance_id) if line.remittance_id else None
    theirs = (advice.currency_code if advice else "") or currency_svc.base_code()
    ours = (claim.currency_code or "") or currency_svc.base_code()
    rate = float(rate or 0)
    if rate <= 0:
        raise ValueError(
            "A conversion needs a positive rate. Without one there is no "
            "saying how much of this claim was actually recovered.")
    advised = float(line.amount_paid or 0)
    in_base = currency_svc.to_base(advised, theirs, rate)
    try:
        ours_rate = currency_svc.current_rate(db, ours)
    except Exception:
        ours_rate = 1.0
    credited = currency_svc.from_base(in_base, ours, ours_rate or 1.0)

    from . import claim_matching
    line.amount_as_advised = advised
    line.rate_used = rate
    line.amount_paid = credited
    claim_matching.attach(db, line, claim)
    line.resolution_note = (
        f"Settled in {theirs} {advised:,.2f}, converted at {rate:,.4f} to "
        f"{ours} {credited:,.2f} by {who}.")[:300]
    db.commit()
    return {"claim_number": claim.claim_number, "credited": credited,
            "says": f"{theirs} {advised:,.2f} credited as {ours} "
                    f"{credited:,.2f} against {claim.claim_number}. The "
                    f"advice's own figure and the rate are kept on the line."}


def accept_member(db: Session, line_id: int, who: str) -> dict:
    """Settle a line whose reference is ours and whose member number is not."""
    line, claim = _line_and_claim(db, line_id)
    from . import claim_matching
    quoted = line.policy_number or "no number"
    claim_matching.attach(db, line, claim)
    line.resolution_note = (
        f"Membership mismatch accepted by {who}: advice quoted {quoted}.")[:300]
    db.commit()
    return {"claim_number": claim.claim_number,
            "says": f"{line.amount_paid:,.2f} knocked off "
                    f"{claim.claim_number}, with the membership difference "
                    f"recorded on the line."}


def set_aside(db: Session, line_id: int, why: str, who: str) -> dict:
    """Take a line out of a decision queue without settling it.

    IT IS NOT A DELETION AND IT IS NOT A WRITE-OFF. The money is still money
    and the line goes to the ordinary unallocated pool, where it waits for
    the claim it really belongs to. What changes is only that nobody is being
    asked this question again - a queue that re-offers a decision somebody
    has already taken is a queue people stop reading.
    """
    line = db.get(RemittanceLine, line_id)
    if line is None:
        raise ValueError("That payment line no longer exists.")
    if line.claim_id:
        raise ValueError(
            "That payment has already been matched, so there is no decision "
            "left to set aside. Unallocate it first if it is wrong.")
    line.set_aside = (why or "not ours")[:30]
    line.resolution_note = (
        f"Set aside by {who}: {why or 'decided this payment is not for the '
                                     'claim its reference names'}.")[:300]
    db.commit()
    return {"says": "Taken off this list. The money stays in the unallocated "
                    "pool, where it waits for the claim it does belong to."}


def counts(db: Session) -> dict:
    """The badge numbers, which is the whole reason anybody opens these pages.

    A queue nobody can see the size of is a queue nobody clears. Returned as
    nulls rather than noughts where there is nothing, because the tab strip
    renders a count only when there is one - "Cross-scheme (0)" reads as a
    broken counter rather than as good news.
    """
    found = disagreements(db)
    waiting = (db.query(func.count(RemittanceLine.id))
               .filter(RemittanceLine.claim_id.is_(None)).scalar() or 0)
    return {
        "cross_scheme": len(found[SCHEME]) or None,
        "currency": len(found[CURRENCY]) or None,
        "member": len(found[MEMBER]) or None,
        "unallocated": int(waiting) or None,
        "should_have_been_paid": nh263_owed(db)["claims"] or None,
    }


# ---------------------------------------------------------------------------
#  NH263, read rather than uploaded
# ---------------------------------------------------------------------------

def nh263_owed(db: Session) -> dict:
    """Claims NH263 said would be paid, where no money has arrived.

    THE MOST CHASEABLE NUMBER IN THE PRODUCT, and the reason the three-way
    reconciliation is worth having at all. The funder has committed in
    writing, through their own switch, with a transaction number we hold -
    and the remittance has not come. That is a telephone call with evidence
    on our side, which is a different call from "we think you owe us".
    """
    rows = (db.query(Claim)
            .filter(Claim.capture_transaction_id != "")
            .filter(Claim.status.in_(("approved", "partial")))
            .all())
    if not rows:
        return {"claims": 0, "value": 0.0, "by_scheme": []}
    paid = _paid_on(db, [c.id for c in rows])
    schemes = {a.id: a.name for a in db.query(MedicalAid).all()}
    owed, total, per_scheme = 0, 0.0, {}
    for claim in rows:
        allowed = float(claim.amount_approved or 0)
        got = paid.get(claim.id, 0.0)
        short = round(allowed - got, 2)
        if short <= 0.01:
            continue
        owed += 1
        total += short
        name = schemes.get(claim.medical_aid_id, "no scheme")
        bucket = per_scheme.setdefault(name, {"scheme": name, "claims": 0,
                                              "value": 0.0})
        bucket["claims"] += 1
        bucket["value"] = round(bucket["value"] + short, 2)
    return {"claims": owed, "value": round(total, 2),
            "by_scheme": sorted(per_scheme.values(),
                                key=lambda b: -b["value"])}


def _page_of(whole: list, page: int, per_page: int,
             scanned: int, limit: int) -> dict:
    """One page of a detail list, plus everything the pager needs.

    THE HOUSE ENVELOPE'S OWN FIELD NAMES, because `Pagination` reads exactly
    these and a second spelling of the same idea is how a product ends up
    with three different pagers.

    `scanned` and `capped` are the pair that matter here. These two
    reconciliations summarise a set that is capped at `limit`, so the total
    below is the number of DETAIL rows the page can offer - and if the cap
    bit, the summary above the table is standing on part of the evidence.
    A screen that cannot say that is a screen that answers "did they pay us
    for everything" confidently and wrongly.
    """
    total = len(whole)
    per_page = max(1, min(int(per_page or 100), 200))
    pages = max(1, -(-total // per_page))
    page = max(1, min(int(page or 1), pages))
    start = (page - 1) * per_page
    return {
        "page_rows": whole[start:start + per_page],
        "total": total,
        "page": page,
        "pages": pages,
        "per_page": per_page,
        "has_more": page < pages,
        "showing_from": 0 if not total else start + 1,
        "showing_to": min(start + per_page, total),
        # How many claims were in range altogether, and whether the cap bit.
        "scanned": scanned,
        "capped": scanned > limit,
        "cap": limit,
    }


def nh263(db: Session, *, days: int = 180, scheme_id: int | None = None,
          state: str = "", limit: int = 400,
          page: int = 1, per_page: int = 100) -> dict:
    """Every claim against what NH263 said about it, and what the money says.

    Three records of one fact: what we asked for, what NH263 answered, and
    what arrived. The assessment is a sentence rather than a code, because
    the whole point is that a balance NH263 already explains - a reversal, a
    part-allowance that is the patient's - reads differently from one NH263
    itself says should have been paid, and a status column cannot say that.
    """
    since = date.today() - timedelta(days=max(1, min(int(days or 180), 1095)))
    query = (db.query(Claim)
             .filter(func.date(Claim.created_at) >= since.isoformat()))
    if scheme_id:
        query = query.filter(Claim.medical_aid_id == scheme_id)
    # THE SUMMARY IS BUILT FROM THIS SET, so this set is not paged.
    #
    # The loop below walks `rows` twice over: once to build the detail the
    # table shows, and once to build the summary above it - the state tally
    # here, the buckets and the by-scheme matrix in `aging`. Slicing the
    # query would therefore have made the summary describe one page, so the
    # ageing buckets on page two would have been the buckets of page two.
    #
    # `scanned` is the honest part. `limit` still caps what the summary
    # stands on, and before this nothing said so: measured against the
    # development database, nh263 came back with exactly 400 rows - its cap
    # - and no field on the response hinted that there were more. Now the
    # screen can say it.
    query = query.order_by(Claim.created_at.desc())
    scanned = query.order_by(None).count()
    rows = query.limit(limit).all()

    paid = _paid_on(db, [c.id for c in rows])
    schemes = {a.id: a.name for a in db.query(MedicalAid).all()}
    patients = {p.id: p for p in db.query(Patient)
                .filter(Patient.id.in_([c.patient_id for c in rows
                                        if c.patient_id])).all()} if rows else {}

    out, tally = [], {}
    for claim in rows:
        said = _answered(claim)
        got = paid.get(claim.id, 0.0)
        claimed = float(claim.amount_claimed or 0)
        allowed = float(said.get("allowed") or 0)
        # THE VARIANCE IS AGAINST WHAT THEY ALLOWED, not against what we
        # asked for. A claim they part-allowed and then paid in full has no
        # variance; measuring it against the ask would report a shortfall
        # that is the patient's share and send somebody to argue about it.
        base = allowed if said["heard"] else claimed
        row = {
            "claim_id": claim.id,
            "claim_number": claim.claim_number,
            "rx_date": (claim.created_at.date().isoformat()
                        if claim.created_at else ""),
            "scheme": schemes.get(claim.medical_aid_id, "no scheme"),
            "member": (patients.get(claim.patient_id).medical_aid_number
                       if patients.get(claim.patient_id) else ""),
            "currency": claim.currency_code or currency_svc.base_code(),
            "claimed": round(claimed, 2),
            "allowed": round(allowed, 2) if said["heard"] else None,
            "paid": round(got, 2),
            "outstanding": round(max(0.0, base - got), 2),
            "nh263": said["state"],
            "heard": said["heard"],
            "transaction": claim.capture_transaction_id or "",
            "remit": "paid in full" if got >= base - 0.01 and base > 0
                     else ("part paid" if got > 0.01 else "no remittance yet"),
            "says": said["says"],
        }
        tally[said["state"]] = tally.get(said["state"], 0) + 1
        if state and said["state"] != state:
            continue
        out.append(row)

    paged = _page_of(out, page, per_page, scanned, limit)
    return {
        "since": since.isoformat(),
        # STILL `rows`, so nothing on the screen has to be renamed - it is
        # now one page of them rather than all of them, and every figure
        # beside it still describes the whole set.
        "rows": paged.pop("page_rows"),
        **paged,
        "states": [{"state": k, "claims": v}
                   for k, v in sorted(tally.items(), key=lambda kv: -kv[1])],
        "owed": nh263_owed(db),
        # Said in words rather than left as an empty table. A screen that
        # draws nothing has not told anybody whether it looked.
        "nothing": "" if out else (
            "No claim in this window matches those filters. NH263 answers are "
            "read off the claims themselves here, so a claim that never went "
            "to NH263 appears as exactly that rather than as missing."),
    }


# ---------------------------------------------------------------------------
#  Aging
# ---------------------------------------------------------------------------

def aging(db: Session, *, currency: str = "", scheme_id: int | None = None,
          limit: int = 2000,
          page: int = 1, per_page: int = 100) -> dict:
    """What is outstanding, by how long it has been outstanding.

    A pharmacy carries a funder for sixty days without noticing because each
    claim is small and the delay is invisible one claim at a time. Bucketed,
    it is one number and one conversation.

    Outstanding is measured against what the funder ALLOWED where they have
    answered, and against what was claimed where they have not - the same
    rule as the NH263 view, so the two screens cannot report different debts
    for one claim.
    """
    query = db.query(Claim).filter(
        ~Claim.status.in_(("reversed", "rejected", "draft")))
    if scheme_id:
        query = query.filter(Claim.medical_aid_id == scheme_id)
    if currency:
        query = query.filter(Claim.currency_code == currency)
    # THE SUMMARY IS BUILT FROM THIS SET, so this set is not paged.
    #
    # The loop below walks `rows` twice over: once to build the detail the
    # table shows, and once to build the summary above it - the state tally
    # here, the buckets and the by-scheme matrix in `aging`. Slicing the
    # query would therefore have made the summary describe one page, so the
    # ageing buckets on page two would have been the buckets of page two.
    #
    # `scanned` is the honest part. `limit` still caps what the summary
    # stands on, and before this nothing said so: measured against the
    # development database, nh263 came back with exactly 400 rows - its cap
    # - and no field on the response hinted that there were more. Now the
    # screen can say it.
    query = query.order_by(Claim.created_at.desc())
    scanned = query.order_by(None).count()
    rows = query.limit(limit).all()

    paid = _paid_on(db, [c.id for c in rows])
    schemes = {a.id: a.name for a in db.query(MedicalAid).all()}
    patients = {p.id: p for p in db.query(Patient)
                .filter(Patient.id.in_([c.patient_id for c in rows
                                        if c.patient_id])).all()} if rows else {}

    today = date.today()
    detail, matrix = [], {}
    for claim in rows:
        when = claim.created_at.date() if claim.created_at else None
        allowed = float(claim.amount_approved or 0)
        base = allowed if (claim.capture_transaction_id or "").strip() \
            else float(claim.amount_claimed or 0)
        short = round(base - paid.get(claim.id, 0.0), 2)
        if short <= 0.01:
            continue
        age = (today - when).days if when else 0
        slot = bucket_of(age) if when else "not dated"
        code = claim.currency_code or currency_svc.base_code()
        name = schemes.get(claim.medical_aid_id, "no scheme")
        patient = patients.get(claim.patient_id)
        detail.append({
            "claim_number": claim.claim_number,
            "rx_date": when.isoformat() if when else "",
            "age_days": age if when else None,
            "bucket": slot,
            "scheme": name,
            "currency": code,
            "surname": (patient.last_name if patient else ""),
            "member": (patient.medical_aid_number if patient else ""),
            "outstanding": short,
        })
        cell = matrix.setdefault((name, code), {
            "scheme": name, "currency": code, "claims": 0, "total": 0.0,
            **{bucket_of(low): 0.0 for low, _ in BUCKETS}})
        cell["claims"] += 1
        cell[slot] = round(cell.get(slot, 0.0) + short, 2)
        cell["total"] = round(cell["total"] + short, 2)

    # SORTED BEFORE IT IS PAGED. Oldest first is the whole point of an
    # ageing report, and paging an unsorted list would put an arbitrary
    # hundred on page one.
    paged = _page_of(sorted(detail, key=lambda d: -(d["age_days"] or 0)),
                     page, per_page, scanned, limit)
    return {
        **{k: v for k, v in paged.items() if k != "page_rows"},
        # The buckets and the matrix are built from every row in range, not
        # from this page. They are the answer; the detail below is the
        # evidence for it.
        "buckets": [bucket_of(low) for low, _ in BUCKETS],
        "matrix": sorted(matrix.values(), key=lambda c: -c["total"]),
        "detail": paged["page_rows"],
        "nothing": "" if detail else (
            "Nothing is outstanding on these filters. Every claim that has "
            "been answered has been settled for what was allowed."),
    }
