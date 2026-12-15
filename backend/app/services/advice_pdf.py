"""Read a funder's remittance advice out of the PDF they actually send.

WHY A PDF PARSER IS NOT THE WRONG ANSWER HERE

The ideal is a feed. What arrives is a PDF on WhatsApp, and it arrives whether
or not a feed exists, so a pharmacy that can only consume feeds is one that
keys four hundred lines by hand every month and makes four hundred chances to
mistype a figure that money depends on.

WHAT IT READS, AND HOW IT KNOWS IT READ IT RIGHT

The advice groups its lines under the member they belong to:

    Treatment Details: Member : MRS P MUNYEZA (2014130967) Patient : ...
    19/08/2026 25906 Accepted in full 1.00 1.00 0.00 1.00 0.00 0.00
    08/08/2026 38084 15211 1 6.00 2.27 0.00 2.27 0.00 0.00 6

A row is a date, the pharmacy's own invoice number, some description of the
treatment, then six figures — claimed, accepted, previously paid, pay to you,
pay to member, tax — and sometimes a reason code. The description varies and
the figures do not, so the figures are read from the END of the row and the
invoice number from the beginning. Nothing depends on the middle.

AND THE ADVICE CHECKS ITSELF. Every one of these carries its own total:
"Claims Processed, Due to you 520.19". A parse that does not add up to the
funder's own figure is a parse that has dropped or doubled a row, and
importing it would put a number in the ledger that the pharmacy would have to
defend later. So the total is read too, and a mismatch is reported rather than
imported.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime

from .currency import tidy_code

#: A money figure as this advice writes them: always two decimals, sometimes
#: negative. Deliberately strict — a quantity like "60" must not be read as a
#: figure, or every row with a pack size would come out one column shifted.
MONEY = re.compile(r"-?\d[\d,]*\.\d{2}")
ROW = re.compile(r"^(\d{2}/\d{2}/\d{4})\s+(\S+)\s*(.*)$")
MEMBER = re.compile(r"Member\s*:\s*(.+?)\s*\((\d+)\)\s*Patient\s*:\s*(.*)$")
DUE = re.compile(r"Claims Processed, Due to you\s+(-?[\d,]+\.\d{2})")
PAYMENT = re.compile(r"Payment \(Ref\.\s*([^)]+)\)\s+of\s+(-?[\d,]+\.\d{2})")
REF = re.compile(r"^Ref:\s*(\S+)")
PROVIDER = re.compile(r"\((\d+)\s*/\s*(\d+)\)")
RUN_DATE = re.compile(r"(\d{2}/\d{2}/\d{4})")
#: The legend at the foot: "6  Amount claimed exceeds tariff amount".
LEGEND = re.compile(r"^(\d{1,3})\s+([A-Z][a-z].{6,})$")

#: The currency the advice says it is paying in, where it says so.
#:
#: Matched only where the document NAMES the field - "Currency: ZWG",
#: "Currency ZWG", "Amounts in USD" - because a bare three-letter code could
#: be anything on a letterhead, and a currency invented from a letterhead
#: would settle claims. Where this finds nothing the currency stays empty,
#: which `era._which_money` treats as a question rather than as dollars.
#:
#: ZWL is read as ZWG. The country renamed the money in April 2024 and
#: funders' templates have not all caught up; they are the same currency and
#: this product holds it as ZWG, so a statement still headed ZWL must not
#: look like a currency nobody recognises.
CURRENCY = re.compile(
    r"(?:Currenc(?:y|ies)|Amounts?\s+(?:are\s+)?in|Paid\s+in|Settled\s+in)"
    r"\s*[:\-]?\s*([A-Z]{3})\b", re.I)
#: A renamed currency is renamed in ONE place: `currency.tidy_code`, which
#: this calls below. See its docstring for why three copies of this table was
#: the fault.

#: Where the payment rows stop and the advice starts totalling itself. Text
#: after one of these belongs to the statement, never to the row above it.
BOUNDARIES = ("Statement Total", "Provider Balances", "Opening Balance",
              "Closing Balance", "Reasons explained", "Statement columns",
              "Claims Processed")


def _money(text: str) -> float:
    return float(text.replace(",", ""))


def _as_date(text: str) -> date | None:
    try:
        return datetime.strptime(text, "%d/%m/%Y").date()
    except ValueError:
        return None


@dataclass
class Advice:
    """One remittance advice, as the funder sent it."""
    reference: str = ""
    funder: str = ""
    provider_number: str = ""
    payment_reference: str = ""
    payment_date: date | None = None
    #: What the funder says it is paying, from its own balances section.
    stated_total: float | None = None
    #: THE MONEY THIS ADVICE IS PAYING IN, where the advice states it.
    #:
    #: Empty where it does not, and empty is the honest answer rather than a
    #: gap to be filled in downstream. The route used to pass no currency at
    #: all, `era.import_advice` defaulted to "USD", and a ZiG advice then
    #: settled dollar claims at par - see `era._which_money`.
    #:
    #: NOT GUESSED FROM THE FIGURES. A funder quotes our own number back in
    #: their currency, so 45.00 claimed and 45.00 paid is what both a dollar
    #: advice and a ZiG advice look like. Nothing in the arithmetic can tell
    #: them apart, and a rule that tried would be inventing a fact about
    #: money.
    currency: str = ""
    lines: list[dict] = field(default_factory=list)
    reasons: dict[str, str] = field(default_factory=dict)

    @property
    def parsed_total(self) -> float:
        return round(sum(l["amount_paid"] for l in self.lines), 2)

    @property
    def adds_up(self) -> bool:
        """Whether what was read matches what the funder said it sent."""
        if self.stated_total is None:
            return True            # nothing to check against
        return abs(self.parsed_total - self.stated_total) <= 0.01


def read(text: str) -> Advice:
    """Parse the text of an advice. Takes text so the caller owns the PDF."""
    advice = Advice()
    raw = [l.rstrip() for l in text.split("\n")]

    # DOCUMENT-LEVEL FACTS COME FROM THE RAW TEXT, NOT THE JOINED ROWS.
    #
    # The reference, the stated total, the payment reference and the reason
    # legend are facts about the statement rather than about any row, and the
    # joiner glues them to whatever precedes them — after which whichever
    # pattern was checked first consumed the line and the rest were never
    # looked for. That is how this read every payment correctly and still
    # reported no payment reference and an empty reason legend.
    # The legend only counts after its own heading. Without that, the
    # letterhead "105 Jason Moyo Avenue/4TH Street, Harare" reads as reason
    # code 105 — harmless, since no line quotes it, and exactly the kind of
    # invented fact that makes somebody distrust the rest of the page.
    in_legend = False
    for line in raw:
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("Reasons explained"):
            in_legend = True
        elif stripped.startswith("Statement columns"):
            in_legend = False
        if advice.stated_total is None and (m := DUE.search(stripped)):
            advice.stated_total = _money(m.group(1))
        if not advice.payment_reference and (m := PAYMENT.search(stripped)):
            advice.payment_reference = m.group(1).strip()
            if (d := RUN_DATE.search(stripped)):
                advice.payment_date = _as_date(d.group(1))
        if not advice.reference and (m := REF.match(stripped)):
            advice.reference = m.group(1)
        if not advice.currency and (m := CURRENCY.search(stripped)):
            advice.currency = tidy_code(m.group(1))
        if in_legend and (m := LEGEND.match(stripped)):
            advice.reasons[m.group(1)] = m.group(2).strip()


    # Rows wrap: a date line can end mid-row and continue on the next. A line
    # that does not begin a row and holds no member heading belongs to the one
    # above it.
    joined: list[str] = []
    for line in raw:
        stripped = line.strip()
        if not stripped:
            continue
        # A SUBTOTAL IS NOT A PAYMENT, AND MUST NOT BE GLUED TO ONE.
        # The advice puts "Sub Totals 36.00 32.27 ..." under a member with
        # more than one line. Treated as a continuation it lends its figures
        # to the row above — and worse, a row whose own figures wrapped out of
        # reach would take the subtotal's instead and import the member's
        # whole total as one line.
        if stripped.startswith("Sub Totals"):
            continue
        # THE TOTALS SECTION IS NOT A CONTINUATION OF THE LAST ROW.
        #
        # It follows the final payment with no blank line the extractor keeps,
        # so it glued itself onto that row — which then held seventeen figures
        # and, worse, also held "Claims Processed, Due to you 520.19". The
        # parser matched that first and skipped the row entirely. The advice
        # lost its largest line, 110.00, and said so: parsed 410.19 against a
        # stated 520.19.
        #
        # That is the self-check earning its place. Without it this would have
        # imported a hundred and ten dollars short and nobody would have known
        # which line was missing.
        if any(stripped.startswith(edge) for edge in BOUNDARIES):
            joined.append(stripped)
            continue
        if (ROW.match(stripped) or "Treatment Details" in stripped
                or not joined):
            joined.append(stripped)
        else:
            joined[-1] = f"{joined[-1]} {stripped}"

    member_number = member_name = patient = ""
    for line in joined:
        if "Treatment Details" in line and (m := MEMBER.search(line)):
            member_name, member_number, patient = (
                m.group(1).strip(), m.group(2).strip(), m.group(3).strip())
            continue
        # The reason legend at the foot: "6 Amount claimed exceeds tariff".
        if (m := re.match(r"^(\d{1,3})\s+([A-Z][a-z].{6,})$", line)):
            advice.reasons[m.group(1)] = m.group(2).strip()
            continue
        if (m := PROVIDER.search(line)) and not advice.provider_number:
            advice.provider_number = m.group(2)
        if (m := ROW.match(line)):
            served, invoice, rest = m.group(1), m.group(2), m.group(3)
            figures = MONEY.findall(rest)
            # Six money columns. Fewer means the row wrapped somewhere this
            # could not follow, and a half-read row is worse than a skipped
            # one: it would import a payment against the wrong figure.
            if len(figures) < 6:
                continue
            claimed, accepted, previously, to_you, to_member, tax = (
                _money(x) for x in figures[:6])
            trailing = rest[rest.rfind(figures[5]) + len(figures[5]):].strip()
            code = trailing.split()[0] if trailing.split() else ""
            advice.lines.append({
                "claim_reference": invoice,
                "policy_number": member_number,
                "member_name": member_name or patient,
                "service_date": served_date if (served_date := _as_date(served))
                else None,
                "amount_claimed": claimed,
                "amount_allowed": accepted,
                "amount_paid": to_you,
                "previously_paid": previously,
                "paid_to_member": to_member,
                "tax": tax,
                "reason_code": code if code.isdigit() else "",
            })
    # The legend is read after the rows, so the reasons are attached now.
    for row in advice.lines:
        if row["reason_code"]:
            row["reason"] = advice.reasons.get(row["reason_code"], "")
        else:
            row["reason"] = ("Accepted in full"
                             if abs(row["amount_claimed"]
                                    - row["amount_allowed"]) <= 0.004 else "")
    return advice


def read_pdf(data: bytes) -> Advice:
    """The same, from the bytes of the file the funder sent."""
    import io

    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    return read("\n".join((page.extract_text() or "") for page in reader.pages))
