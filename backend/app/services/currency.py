"""Multi-currency money handling.

A pharmacy in a dual-currency market prices in one currency of account and
takes payment in several. Three rules keep the books honest:

1. **Line prices are always held in the base currency.** Converting on display
   is safe; converting on storage compounds rounding into the VAT figures.
2. **Every tender records the rate used.** Rates move; a sale settled last week
   must keep last week's rate or historical totals silently drift.
3. **Change is a negative tender**, not a subtraction, so the drawer can be
   reconciled per currency — a customer paying USD and taking ZiG change moves
   both drawers, and only a per-tender record shows that.
"""
import re
from datetime import datetime

from sqlalchemy import desc
from sqlalchemy.orm import Session

from ..config import settings
from ..models import ExchangeRate, Sale, SaleTender


class CurrencyError(ValueError):
    """Raised for an unknown currency or a missing rate."""


#: Codes that name a currency this country already has under another name.
#:
#: Zimbabwe renamed the dollar to the gold in April 2024 and nobody's data
#: caught up at once. NH263's register writes ZWG; a scheme list imported from
#: a pharmacy's old system writes ZWL; a remittance PDF writes ZiG. All three
#: are one currency, and reading them as three is how a correctly linked fund
#: reads as a mismatch on one screen and as a match on the next.
RENAMED = {"ZWL": "ZWG", "ZIG": "ZWG"}


def tidy_code(code) -> str:
    """A currency code as the rest of this system spells it.

    ONE PLACE, because this was three. `nexus_funders.suggest` folded ZWL into
    ZWG so the fund walk matched; `advice_pdf` folded ZWL and ZiG so a
    remittance parsed; `gateway_router` folded neither, so the routing screen
    was the only reader that would call a ZWL scheme row pointed at their ZWG
    fund a currency mismatch - and send somebody to correct a fund that was
    already right.
    """
    c = str(code or "").strip().upper()
    return RENAMED.get(c, c)


def other_money(a, b) -> bool:
    """Are these two codes different currencies, where both are stated?

    False when either side says nothing: an absent currency is a question, not
    a disagreement, and treating it as one puts a warning on every row that
    has simply never been labelled. Four scheme rows at Care Xpress carry no
    currency at all.
    """
    one, two = tidy_code(a), tidy_code(b)
    return bool(one) and bool(two) and one != two


def base_code() -> str:
    return settings.jurisdiction.base_currency.code


def supported() -> list[str]:
    return [c.code for c in settings.jurisdiction.currencies]


def decimals_for(code: str) -> int:
    for c in settings.jurisdiction.currencies:
        if c.code == code.upper():
            return c.decimals
    return 2


def quantise(amount: float, code: str) -> float:
    return round(amount, decimals_for(code))


def current_rate(db: Session, code: str, at: datetime | None = None) -> float:
    """Units of `code` that buy one unit of the base currency.

    The base currency is always 1. Any other currency needs a rate on record —
    guessing one would silently misstate takings, so this raises instead.
    """
    code = (code or "").upper()
    if not code:
        raise CurrencyError("No currency supplied")
    if code == base_code():
        return 1.0
    if code not in supported():
        raise CurrencyError(
            f"{code} is not a trading currency for {settings.jurisdiction.name} "
            f"(expected one of {', '.join(supported())})"
        )
    query = db.query(ExchangeRate).filter(ExchangeRate.currency_code == code)
    if at:
        query = query.filter(ExchangeRate.effective_from <= at)
    rate = query.order_by(desc(ExchangeRate.effective_from), desc(ExchangeRate.id)).first()
    if not rate:
        raise CurrencyError(f"No exchange rate on record for {code}")
    if rate.units_per_base <= 0:
        raise CurrencyError(f"Exchange rate for {code} is not positive")
    return rate.units_per_base


def for_a_patient(db: Session, patient) -> str:
    """The currency a dispensing for this patient is billed in.

    THE SAME SCHEME IN TWO CURRENCIES IS TWO FUNDS AT NH263, and a claim only
    reaches a fund if the sale it comes from is in that fund's currency. So a
    patient whose scheme is held in ZiG needs a ZiG dispensing, or their claim
    is correctly refused for ever: 275 insured patients at CareXpress on 24
    October 2026, across Flimas, Maisha, Cellmed ZWL, Cimas ZWL, First Mutual
    and three others. Not one sale in that shop's 45,777 had ever carried a
    currency other than the base one.

    This is worked out rather than asked. A dispenser standing at the counter
    knows the patient's card and not which vault their administrator settles
    from, and a control that can be set wrong bills the wrong fund - which is
    paid into the wrong currency and found a month later on a remittance.

    THE FUNDER'S CURRENCY, NOT THE SCHEME'S LABEL. `claim_switch.decide`
    matches the sale against `Funder.currency_code`, so that is what has to
    agree; a scheme row's own code is a label beside it. Where a scheme has
    active funds in more than one currency there is no single answer and the
    base currency is used, because sending a claim to a fund nobody chose is
    the fault this exists to prevent.

    SO THE QUESTION IS ASKED IN FOUR PLACES, BEST EVIDENCE FIRST: the fund the
    funder's own platform named for this membership; the funds this scheme row
    links, where they agree; the single currency an administrator settles in,
    read off NH263's published register; and last the scheme row's own label,
    which beats the base currency because the base currency is a fact about
    the shelf and not about the patient. Each is a weaker answer than the one
    before it and a stronger one than a default.

    AND ONLY A CURRENCY THIS SHOP CAN PRICE. A dispensing in a currency with
    no rate on record cannot be totalled, VATed, tendered or banked, and an
    unpriceable sale is far worse than a held claim - the held claim says what
    to do about itself. So a missing rate falls back to the base currency and
    the claim waits, which is exactly what it did before this function
    existed.
    """
    from ..models import Funder

    base = base_code()
    aid_id = getattr(patient, "medical_aid_id", None) if patient else None
    if not aid_id:
        return base

    # THE FUND THE CLAIM IS ACTUALLY SENT TO DECIDES THE MONEY.
    #
    # THE FAULT THIS FIXES, found on 9 December 2026. A claim is ROUTED by
    # `patients.funder_fund_code` - the fund the funder's own platform named
    # for that membership, which `claim_switch.route_in` prefers above the
    # aid's links - and it was DENOMINATED here off the aid's own fund rows.
    # Two facts about one claim, and at Care Xpress 39 patients had them
    # disagree across a currency.
    #
    # On CLM261200081 the card is on FMGUZW, First Mutual's US dollar fund
    # while the patient record sits on the FIRST MUTUAL HEALTH ZWG row, so it
    # was sent to the US dollar vault with 26.00 multiplied by 35 on it, asked
    # for 910.00, and was part-paid 136.74. CLM261100213 went the same way at
    # 490.00 and was APPROVED. It also accounts for the four December claims
    # whose stored answer named USD on what we had recorded as ZiG: the
    # funder's echo was right and our record was wrong.
    #
    # `named_fund` is `route_in`'s own test, called rather than copied, so the
    # money and the routing cannot drift apart again - including when it falls
    # through, which it does for a fund this register does not hold or one
    # whose switch goes nowhere.
    from .claim_switch import named_fund

    theirs = named_fund(db, patient)
    if theirs is not None and (theirs.currency_code or "").strip():
        return _usable(db, (theirs.currency_code or "").upper())

    codes = {(f.currency_code or "").upper()
             for f in db.query(Funder).filter(Funder.medical_aid_id == aid_id,
                                              Funder.active.is_(True)).all()
             if (f.currency_code or "").strip()}
    if len(codes) == 1:
        return _usable(db, codes.pop())

    # NO FUND LINKED IS NOT A REASON TO GUESS THE MONEY.
    #
    # Falling straight through to the base currency here is itself a currency
    # decision, and the wrong one wherever the administrator does not settle
    # in base. MEASURED at Care Xpress on 15 December 2026: 24 scheme rows
    # carry 320 patients and 355 filed claims while linking NO fund at all.
    # 137 of those patients are on one of SEVEN PSMAS rows, and NH263 publish
    # exactly one PSMAS fund - PSMAZW, in ZiG. So a PSMAS claim was
    # denominated in US dollars against a vault that settles in ZiG, which is
    # the same fault the fund lottery caused, from a different cause.
    #
    # Their own register answers it. Where every fund an administrator runs
    # is in one currency there is nothing to choose between, and that is the
    # money whatever this pharmacy's row happens to say. Where the
    # administrator runs both, there genuinely is a choice and the base
    # currency stands as before - this narrows the guess, it does not
    # pretend to remove it.
    try:
        from .fund_discovery import _administrator
        from .. import nexus_funders

        scheme = getattr(patient, "medical_aid", None)
        if scheme is not None:
            who, _pretty = _administrator(scheme)
            theirs = {(f[1] or "").upper() for f in nexus_funders.FUNDS
                      if (f[2] or "").upper() == (who or "").upper()
                      and (f[1] or "").strip()}
            if len(theirs) == 1:
                return _usable(db, theirs.pop())
    except Exception:                                          # noqa: BLE001
        # A register this scheme's name does not appear in, or a scheme with
        # no administrator to find. Nothing is worse off than before.
        pass

    # AND LAST, THE ROW'S OWN LABEL - WHICH IS EVIDENCE, AND WAS BEING THROWN
    # AWAY IN FAVOUR OF A DEFAULT.
    #
    # `MedicalAid.currency_code` is the pharmacy's own record of which
    # currency variant of a scheme a card is on, and everything above is a
    # better answer than it: the fund the funder named, the fund this row
    # links, the single money an administrator settles in. Where all three
    # have nothing to say, the choice is between the label and the base
    # currency, and the base currency is not a fact about this patient at
    # all - it is a fact about the shelf. A row labelled ZWG saying nothing
    # and a row labelled nothing saying nothing were being answered
    # identically.
    #
    # IS THE LABEL WORTH TRUSTING? It is the one thing here that was
    # measurable, so it was measured, on the live estate on 15 December 2026.
    # Of 68 fund rows linked to a scheme, 64 agree with that scheme's label
    # and NONE disagree; the other four carry no label. Wherever the label
    # can be checked against the fund the claim actually reaches, it is
    # right. `nexus_funders.load` now reports it when that stops being true.
    #
    # WHAT IT CHANGES, which is small and ought to be stated: 30 scheme rows
    # at Care Xpress link no fund, carrying 320 patients. The register
    # already settles 137 of them (six PSMAS rows, whose administrator runs
    # the single ZiG fund PSMAZW). Of the rest, four rows carry a label that
    # is not the base currency - 37 patients, 34 of them on FMH ZWL MANUAL -
    # and those move from US dollars to ZiG. Every other row is labelled USD
    # or not labelled, and nothing moves.
    #
    # AND IT IS STILL BELOW THE FUNDER'S WORD, deliberately. Two PSMAS rows
    # are labelled USD while NH263 publish one PSMAS fund, in ZiG; the
    # register branch above answers those before this line is reached, and
    # must keep doing so. The label is the last thing asked, not the first.
    scheme = getattr(patient, "medical_aid", None)
    label = tidy_code(getattr(scheme, "currency_code", "") if scheme else "")
    if label:
        return _usable(db, label)
    return base


def _usable(db: Session, code: str) -> str:
    """`code`, where this shop can actually price in it; the base code if not.

    AND ONLY A CURRENCY THIS SHOP CAN PRICE. A dispensing in a currency with
    no rate on record cannot be totalled, VATed, tendered or banked, and an
    unpriceable sale is far worse than a held claim - the held claim says what
    to do about itself. So a missing rate falls back to the base currency and
    the claim waits.

    Split out because both halves of `for_a_patient` need it and a second copy
    of these three tests is a second answer to "may this shop quote in ZiG".
    """
    base = base_code()
    if not code or code == base or code not in supported():
        return base
    try:
        current_rate(db, code)
    except CurrencyError:
        return base
    return code


def whose_word_the_money_is(db, patient) -> tuple[bool, str]:
    """Is the money this claim converts into the FUNDER's answer, or ours?

    WHY ANYBODY NEEDS TELLING. A claim settles in the money of the fund it
    reaches, so a USD 45.00 script addressed to a ZiG fund leaves as ZWG
    1,575.00. That is right when the fund is right. The conversion is the
    largest single act this software performs on a figure - everything on the
    claim multiplied by thirty-five - and it is performed on whatever fund
    the claim is routed to.

    MEASURED AT CAREXPRESS, 15 December 2026: of 5,482 insured patients, 442
    would have a claim CONVERTED today, and the number of those whose fund
    the funder has actually named is ZERO. Every conversion this pharmacy
    makes rests on the pharmacy's own record of which scheme the patient is
    on. 202 of them are FLIMAS MANUAL, an administrator whose platform CAN
    name the fund and has not been asked for these members.

    So this does not ask whether the fund is wrong. It asks who said it, and
    returns the sentence for a dispenser when the answer is "we did".

    NOT A HOLD. The claim still goes. A wall here would send a counter
    looking for a way round, and the figure is usually right - see
    `a-hold-is-a-prediction-not-a-rule`. What it is not is a figure anybody
    should meet for the first time on a remittance.

    Silent, deliberately, in three cases where there is nothing to warn
    about:

      the claim is not converted at all, which is 4,723 of those 5,482;
      the funder named the fund, so the money is their word and not ours;
      the administrator runs exactly ONE fund, so there was never a choice
        to get wrong - thirty PSMAS patients here, whose single fund PSMAZW
        the register settles without anybody asking.

    Returns (theirs, said). `said` is empty whenever `theirs` is True.
    """
    try:
        code, rate = for_a_claim(db, patient)
    except Exception:                                          # noqa: BLE001
        return True, ""
    if not rate or abs(rate - 1.0) < 1e-9:
        return True, ""

    # THE COLUMN'S WHOLE MEANING IS "THE FUND THEIR OWN PLATFORM NAMED".
    # Set, and the money is theirs; `member_standing` also fills it without
    # asking where an administrator runs one fund, which is just as certain.
    if str(getattr(patient, "funder_fund_code", "") or "").strip():
        return True, ""

    scheme = getattr(patient, "medical_aid", None)
    who = pretty = ""
    runs = 0
    try:
        from .fund_discovery import _administrator
        from .. import nexus_funders

        if scheme is not None:
            who, pretty = _administrator(scheme)
            runs = len({(f[4] or "").upper() for f in nexus_funders.FUNDS
                        if (f[2] or "").upper() == (who or "").upper()
                        and (f[4] or "").strip()})
    except Exception:                                          # noqa: BLE001
        runs = 0
    if runs == 1:
        return True, ""

    name = (pretty or getattr(scheme, "name", "") or "This scheme").strip()
    many = (f"which of their {runs} funds" if runs > 1 else "which fund")
    return False, (
        f"{name} have not told us {many} this membership is on, so this "
        f"claim is being priced in {code} on the pharmacy's own record of "
        f"the scheme rather than on their answer. Every figure on it is "
        f"multiplied by {rate:g}. If this member is in fact on one of their "
        f"{base_code()} funds, the claim leaves {rate:g} times too large.")


def for_a_claim(db: Session, patient) -> tuple[str, float]:
    """The currency a claim for this patient settles in, and the rate to it.

    A SALE AND A CLAIM ARE DOCUMENTS IN DIFFERENT CURRENCIES, and conflating
    them cost real money on 25 October 2026.

    The price list here is held in the base currency - a tin of amoxycillin is
    48.00 USD on the shelf - and a sale is totalled from it, settled against
    tenders that each carry their own currency and rate, and filed in the till
    book under the sale's own code. So a sale's figures are base-currency
    figures, and writing another code on the sale says those figures are
    something they are not: the till book files USD takings in a ZiG column
    and the fiscal receipt declares a ZiG total it never took.

    A claim is the other way round. NH263 register the same scheme twice, once
    per currency, and their claim request carries no currency field at all -
    the fund code alone decides what the claim settles in. So the figures sent
    to a ZiG fund are read as ZiG whatever we meant by them. Emmah
    Muzvidziwa's claim CLM261000032 went out asking Generation Health for 2.00
    against medicine priced at 2.00 USD, which at the rate on record is eight
    US cents: had their service been up and allowed it, this pharmacy would
    have been paid a twenty-sixth of the bill.

    So the conversion happens here, once, at the boundary where the claim is
    built. The rate is not stored alongside it because it does not need to be:
    rates are append-only and never edited, so `current_rate(db, code, at=...)`
    at the claim's own timestamp returns the same number for ever.

    Returns the base currency and a rate of 1.0 whenever there is nothing to
    convert - no scheme, one unsupported currency, several currencies among
    the active funds with nothing else to go on, or no rate on record -
    because `for_a_patient` collapses all of those to the base code.
    """
    base = base_code()
    code = for_a_patient(db, patient)
    if code == base:
        return base, 1.0
    return code, current_rate(db, code)


def as_claimed(db: Session, claim) -> tuple[str, float]:
    """The currency a claim already carries, and the rate it was valued at.

    FOR A CLAIM THAT ALREADY EXISTS, which is not the same question as
    `for_a_claim`. A held claim's `amount_claimed` was converted when the
    claim was raised, and the deferred screen may send it a week later. Using
    today's rate on the patient's half of the same claim would split one
    document across two rates, so the rate is read at the claim's own
    timestamp.

    That lookup is exact rather than approximate because rates are
    append-only: a correction is a new entry and the past is never rewritten,
    so the rate in force at a given instant is the same answer for ever.
    """
    base = base_code()
    code = (getattr(claim, "currency_code", "") or "").upper()
    if not code or code == base:
        return base, 1.0
    try:
        return code, current_rate(db, code, at=getattr(claim, "created_at", None))
    except CurrencyError:
        # The rate has gone from under a claim that was raised with one. The
        # figures on the claim stay as they were - they are what was asked
        # for - and nothing further is converted.
        return code, 1.0


def to_base(amount: float, code: str, rate: float) -> float:
    """Convert an amount in `code` into the base currency at `rate`."""
    if rate <= 0:
        raise CurrencyError("Exchange rate must be positive")
    return round(amount / rate, 2)


def from_base(amount: float, code: str, rate: float) -> float:
    return quantise(amount * rate, code)


def rate_table(db: Session, at: datetime | None = None) -> dict[str, float]:
    """Every trading currency and its current rate, for display and receipts."""
    table = {}
    for code in supported():
        try:
            table[code] = current_rate(db, code, at)
        except CurrencyError:
            table[code] = 0.0      # no rate yet — the UI shows it as unusable
    return table


def record_tender(db: Session, sale: Sale, *, method: str, currency_code: str,
                  amount: float, reference: str = "", is_change: bool = False,
                  instrument: str = "", shift_id: int | None = None) -> SaleTender:
    """Attach one payment (or one lot of change) to a sale.

    The instrument -- which wallet, which bank -- is stored as a column rather
    than left in the front of the reference for a screen to parse back out.
    Where the caller does not name one it is resolved from the method, the
    currency and the reference, and where it genuinely cannot be resolved it is
    left empty. An empty instrument shows in the cash-up under its family,
    which is honest; a guessed one sends somebody looking for money in a
    statement it was never in.

    `shift_id` is the drawer the money went into, which is a fact about the
    payment and not about the sale: a balance collected on Thursday goes into
    Thursday's drawer however the sale was started. Callers that know it pass
    it; where it is not passed the cash-up falls back to the sale's drawer,
    which is what it did for every tender before this column existed.
    """
    from .instruments import resolve

    code = (currency_code or base_code()).upper()
    rate = current_rate(db, code)
    signed = -abs(amount) if is_change else amount
    tender = SaleTender(
        sale_id=sale.id, method=method, currency_code=code,
        amount=quantise(signed, code), rate_used=rate,
        amount_in_base=to_base(signed, code, rate),
        is_change=is_change, reference=reference,
        shift_id=shift_id,
        instrument=resolve(db, instrument=instrument, method=method,
                           currency_code=code, reference=reference),
    )
    db.add(tender)
    return tender


def settled_in_base(sale: Sale) -> float:
    """What the sale actually collected, net of change, in base currency."""
    return round(sum(t.amount_in_base for t in sale.tenders), 2)


def takings_by_currency(sales: list[Sale]) -> dict:
    """Per-currency, per-method takings — what the drawer should hold.

    Cash is reported net of change because change physically leaves the drawer
    in whichever currency it was given.
    """
    out: dict[str, dict] = {}
    for sale in sales:
        for tender in sale.tenders:
            bucket = out.setdefault(tender.currency_code, {
                "currency": tender.currency_code, "cash": 0.0, "card": 0.0,
                "mobile_money": 0.0, "medical_aid": 0.0, "other": 0.0,
                "total": 0.0, "in_base": 0.0,
            })
            key = tender.method if tender.method in bucket else "other"
            bucket[key] = round(bucket[key] + tender.amount, 2)
            bucket["total"] = round(bucket["total"] + tender.amount, 2)
            bucket["in_base"] = round(bucket["in_base"] + tender.amount_in_base, 2)
    return out


def strip_symbols(raw) -> str:
    """Reduce a money string from a file to digits, a sign and a decimal point.

    Supplier price files and bank statements arrive with whatever the exporting
    system felt like: "R 1 234,56", "$1,234.56", "ZiG 400", "(88.10)" for a
    credit. This stripped only "R", which quietly produced wrong numbers the
    moment the country changed — the parse did not fail, it just read "$12" as
    nothing and moved on.

    Parentheses are read as negative, which is how every accounting export in
    the world writes a credit and how none of them label it.
    """
    text = str(raw or "").strip()
    if not text:
        return ""
    negative = text.startswith("(") and text.endswith(")")
    # Anything that is not a digit, a separator or a leading sign is a symbol.
    cleaned = re.sub(r"[^0-9,.\-]", "", text)
    # A comma used as the decimal point, as in "1 234,56": no dot present and
    # exactly two digits after the last comma.
    if "." not in cleaned and re.search(r",\d{2}$", cleaned):
        cleaned = cleaned.replace(",", ".")
    else:
        cleaned = cleaned.replace(",", "")
    if negative and not cleaned.startswith("-"):
        cleaned = "-" + cleaned
    return cleaned
