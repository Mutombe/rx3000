"""The reconciliation workbook, in the shape this pharmacy already sends.

WHY THIS SHAPE AND NOT ONE OF OUR OWN

CareXpress already does this. A real workbook of theirs — two sheets, a
per-currency summary and a line for every script — travels over WhatsApp to
schemes and to their own office, and the conversation around it is how the
month gets closed. A product that produces a BETTER file in a different shape
asks everybody in that conversation to learn a new one; a product that
produces the same file slots into a habit nobody has to change.

So the sheets, the column names and the order are theirs:

  Summary        Medical aid | Remittance received | Claims | Claimed |
                 Paid | Outstanding | Recovery %
                 ...restarted under a "Currency: USD" heading for each
                 currency, and totalled per currency, never across.

  Claims Detail  Script # | Rx date | Medical aid | Currency | Surname |
                 Initials | Member No | Claimed | Paid | Outstanding | Status

TWO THINGS THEIRS DOES THAT ARE WORTH COPYING EXACTLY

"Remittance received" is Yes/No and is NOT the same question as "has anything
been paid". Their own file shows a scheme with 91% recovered and "No" against
it: money arrived without an advice to explain it. Conflating the two hides
precisely the case somebody needs to chase an advice for.

And `Status` carries HOW each line was matched — `matched_patient_name_date`
in theirs. A match is a claim that two records describe one event, and some of
those claims are far stronger than others; a month being audited needs to tell
them apart.

OUTSTANDING IS NOT CLAMPED HERE. A scheme can pay more than was claimed — a
tariff uplift, a correction — and their file shows it as a negative
outstanding. Clamping it at zero would quietly lose the overpayment, and an
overpayment a pharmacy does not know about is one it has to return later.
"""
from __future__ import annotations

import io
from datetime import date, datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..models import (Claim, MedicalAid, Patient, Prescription,
                      PrescriptionItem, Remittance, RemittanceLine, Sale,
                      SaleItem)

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


FALLBACK_CURRENCY = "USD"

SUMMARY_HEADERS = ["Medical aid", "Remittance received", "Claims", "Claimed",
                   "Paid", "Outstanding", "Recovery %"]
DETAIL_HEADERS = ["Script #", "Rx date", "Medical aid", "Currency", "Surname",
                  "Initials", "Member No", "Claimed", "Paid", "Outstanding",
                  "Status"]


def _initials(first_name: str | None) -> str:
    """"Kudzai Tendai" -> "K T". What the funder's own file carries."""
    return " ".join(w[0].upper() for w in (first_name or "").split() if w)


def rows(db: Session, *, days: int = 270,
         scheme_id: int | None = None) -> list[dict]:
    """Every claim in the window, with what has actually been paid against it."""
    since = date.today() - timedelta(days=max(1, days))

    paid_by_claim = dict(
        db.query(RemittanceLine.claim_id,
                 func.coalesce(func.sum(RemittanceLine.amount_paid), 0.0))
        .filter(RemittanceLine.claim_id.isnot(None))
        .group_by(RemittanceLine.claim_id).all())
    how_by_claim = dict(
        db.query(RemittanceLine.claim_id, func.max(RemittanceLine.matched_by))
        .filter(RemittanceLine.claim_id.isnot(None))
        .group_by(RemittanceLine.claim_id).all())

    q = (db.query(Claim, Sale, Patient, MedicalAid)
         .join(Sale, Claim.sale_id == Sale.id)
         .join(Patient, Claim.patient_id == Patient.id)
         .join(MedicalAid, Claim.medical_aid_id == MedicalAid.id)
         .filter(Claim.created_at >= datetime.combine(since, datetime.min.time()))
         .filter(~Claim.status.in_(("reversed",))))
    if scheme_id is not None:
        q = q.filter(Claim.medical_aid_id == scheme_id)

    out = []
    found = q.order_by(Claim.created_at.desc()).all()

    # THE SCRIPT NUMBERS, IN ONE QUERY INSTEAD OF SIX HUNDRED AND SIXTY TWO.
    #
    # `Sale.rx_number` is derived, and rightly so — one sale can settle more
    # than one script, so a column would have to pick one and be quietly wrong
    # about the rest. But it walks `items → prescription_item → prescription`,
    # and its own docstring says the caller should eager load. This one did
    # not: 442 claims cost 442 queries on sale_items and 110 each on
    # prescriptions and prescription_items, which is 1.24 seconds of a 1.65
    # second screen spent asking the same question four hundred times.
    #
    # The first line carrying a script number wins, which is what the property
    # does; `MIN(prescription_items.id)` is how "first" is expressed in SQL.
    sale_ids = [s.id for _, s, _, _ in found]
    scripts: dict[int, str] = {}
    for chunk in range(0, len(sale_ids), 500):
        ids = sale_ids[chunk:chunk + 500]
        if not ids:
            continue
        for sale_id, number in (
                db.query(SaleItem.sale_id, Prescription.rx_number)
                .join(PrescriptionItem,
                      SaleItem.prescription_item_id == PrescriptionItem.id)
                .join(Prescription,
                      PrescriptionItem.prescription_id == Prescription.id)
                .filter(SaleItem.sale_id.in_(ids))
                .filter(Prescription.rx_number.isnot(None))
                .filter(Prescription.rx_number != "")
                .order_by(SaleItem.sale_id, PrescriptionItem.id)
                .all()):
            scripts.setdefault(sale_id, number)

    for claim, sale, patient, scheme in found:
        claimed = round(float(claim.amount_claimed or 0), 2)
        paid = round(float(paid_by_claim.get(claim.id, 0.0)), 2)
        out.append({
            "script": (scripts.get(sale.id)
                       or sale.sale_number or f"#{sale.id}"),
            "date": claim.created_at.date() if claim.created_at else None,
            "scheme": scheme.name,
            "scheme_id": scheme.id,
            "currency": (sale.currency_code or "").strip().upper() or FALLBACK_CURRENCY,
            "patient_id": patient.id,
            "surname": patient.last_name or "",
            "initials": _initials(patient.first_name),
            "member": (patient.medical_aid_number or "").strip(),
            "claimed": claimed,
            "paid": paid,
            # NOT clamped. A scheme that overpays shows a negative, as it does
            # in their own file, because an overpayment nobody knows about is
            # one the pharmacy has to give back later.
            "outstanding": round(claimed - paid, 2),
            "status": how_by_claim.get(claim.id) or (
                "paid" if paid > 0.004 else "unpaid"),
            "claim_id": claim.id,
            "queried_at": (claim.queried_at.date().isoformat()
                           if claim.queried_at else None),
            "query_reference": claim.query_reference or "",
        })
    return out


def _advice_arrived(db: Session, scheme: MedicalAid, since: date) -> bool:
    """Whether an advice has come in for this scheme, which is not "has paid".

    Their own workbook shows a scheme 91% recovered with "No" here: money
    arrived and no advice explained it. That is the case worth chasing, and
    conflating the two hides it.
    """
    return bool(
        db.query(Remittance.id)
        .filter(DATED_SINCE(since))
        .filter(func.lower(func.trim(Remittance.funder_id))
                == (scheme.scheme_code or "").strip().lower())
        .first())


def unpaid(db: Session, *, days: int = 270,
           scheme_id: int | None = None) -> list[dict]:
    """The scripts a scheme has not paid for, which is what gets sent back.

    This is the list a pharmacy emails a funder with "please explain these".
    Their own file is called UNPAID SCRIPTS and carries exactly the columns of
    the detail sheet, which is the point: the scheme is being asked about the
    same rows the reconciliation reports, so the two cannot disagree.

    Carries when it was last asked about, because a claim nobody has chased
    and one chased three times and still unpaid are different problems with
    different next steps, and a list that cannot tell them apart sends the
    same hundred scripts every month.
    """
    out = []
    for r in rows(db, days=days, scheme_id=scheme_id):
        if r["outstanding"] <= 0.004:
            continue
        out.append(r)
    out.sort(key=lambda r: -r["outstanding"])
    return out


def unpaid_workbook(db: Session, *, days: int = 270,
                    scheme_id: int | None = None) -> bytes:
    """The unpaid scripts, in the one-sheet shape this pharmacy already sends.

    Split by currency across sheets, as theirs is: a funder reading a list of
    what it owes should not have to sort two currencies apart, and a total
    that adds them is wrong in both.
    """
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    lines = unpaid(db, days=days, scheme_id=scheme_id)
    book = Workbook()
    book.remove(book.active)
    head_font = Font(bold=True, color="FFFFFF")
    head_fill = PatternFill("solid", fgColor="2F2F3A")

    currencies = sorted({r["currency"] for r in lines}) or [FALLBACK_CURRENCY]
    for currency in currencies:
        here = [r for r in lines if r["currency"] == currency]
        sheet = book.create_sheet(currency[:31])
        for i, header in enumerate(DETAIL_HEADERS, start=1):
            cell = sheet.cell(row=1, column=i, value=header)
            cell.font, cell.fill = head_font, head_fill
        for r, row in enumerate(here, start=2):
            for i, key in enumerate(["script", "date", "scheme", "currency",
                                     "surname", "initials", "member", "claimed",
                                     "paid", "outstanding", "status"], start=1):
                cell = sheet.cell(row=r, column=i, value=row[key])
                if key == "date" and row[key] is not None:
                    cell.number_format = "yyyy-mm-dd"
                if key in ("claimed", "paid", "outstanding"):
                    cell.number_format = "#,##0.00"
        sheet.freeze_panes = "A2"
        for i, width in enumerate([12, 12, 22, 10, 22, 10, 18, 12, 12, 14, 26],
                                  start=1):
            sheet.column_dimensions[chr(64 + i)].width = width

    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def workbook(db: Session, *, days: int = 270,
             scheme_id: int | None = None) -> bytes:
    """The two sheets, in the order and the wording this pharmacy already uses."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    detail = rows(db, days=days, scheme_id=scheme_id)
    since = date.today() - timedelta(days=max(1, days))

    book = Workbook()
    summary = book.active
    summary.title = "Summary"

    bold = Font(bold=True)
    head_font = Font(bold=True, color="FFFFFF")
    head_fill = PatternFill("solid", fgColor="2F2F3A")

    summary.cell(row=1, column=1, value="Claims Reconciliation").font = Font(
        bold=True, size=14)
    summary.cell(row=2, column=1,
                 value=f"Generated {datetime.now():%Y-%m-%d %H:%M}").font = Font(
        size=9, italic=True, color="777777")

    at = 4
    for currency in sorted({r["currency"] for r in detail}):
        here = [r for r in detail if r["currency"] == currency]
        summary.cell(row=at, column=1, value=f"Currency: {currency}").font = bold
        at += 1
        for i, header in enumerate(SUMMARY_HEADERS, start=1):
            cell = summary.cell(row=at, column=i, value=header)
            cell.font, cell.fill = head_font, head_fill
            cell.alignment = Alignment(horizontal="center")
        at += 1

        by_scheme: dict[int, list[dict]] = {}
        for r in here:
            by_scheme.setdefault(r["scheme_id"], []).append(r)

        for sid, lines in sorted(by_scheme.items(),
                                 key=lambda kv: -sum(x["claimed"] for x in kv[1])):
            scheme = db.get(MedicalAid, sid)
            claimed = round(sum(x["claimed"] for x in lines), 2)
            paid = round(sum(x["paid"] for x in lines), 2)
            summary.cell(row=at, column=1, value=lines[0]["scheme"])
            summary.cell(row=at, column=2,
                         value="Yes" if scheme is not None
                         and _advice_arrived(db, scheme, since) else "No")
            summary.cell(row=at, column=3, value=len(lines))
            summary.cell(row=at, column=4, value=claimed)
            summary.cell(row=at, column=5, value=paid)
            summary.cell(row=at, column=6, value=round(claimed - paid, 2))
            summary.cell(row=at, column=7,
                         value=round((paid / claimed) * 100, 2) if claimed else 0.0)
            at += 1

        claimed = round(sum(x["claimed"] for x in here), 2)
        paid = round(sum(x["paid"] for x in here), 2)
        total = summary.cell(row=at, column=1, value=f"All {currency} schemes")
        total.font = bold
        summary.cell(row=at, column=3, value=len(here)).font = bold
        summary.cell(row=at, column=4, value=claimed).font = bold
        summary.cell(row=at, column=5, value=paid).font = bold
        summary.cell(row=at, column=6, value=round(claimed - paid, 2)).font = bold
        summary.cell(row=at, column=7,
                     value=round((paid / claimed) * 100, 2) if claimed else 0.0
                     ).font = bold
        at += 2

    for i, width in enumerate([26, 20, 10, 14, 14, 14, 12], start=1):
        summary.column_dimensions[chr(64 + i)].width = width

    sheet = book.create_sheet("Claims Detail")
    for i, header in enumerate(DETAIL_HEADERS, start=1):
        cell = sheet.cell(row=1, column=i, value=header)
        cell.font, cell.fill = head_font, head_fill
    for r, row in enumerate(detail, start=2):
        for i, key in enumerate(["script", "date", "scheme", "currency",
                                 "surname", "initials", "member", "claimed",
                                 "paid", "outstanding", "status"], start=1):
            cell = sheet.cell(row=r, column=i, value=row[key])
            if key == "date" and row[key] is not None:
                cell.number_format = "yyyy-mm-dd"
            if key in ("claimed", "paid", "outstanding"):
                cell.number_format = "#,##0.00"
    sheet.freeze_panes = "A2"
    for i, width in enumerate([12, 12, 22, 10, 22, 10, 18, 12, 12, 14, 26],
                              start=1):
        sheet.column_dimensions[chr(64 + i)].width = width

    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()
