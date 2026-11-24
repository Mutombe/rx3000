"""Reading one sale back, with everything the response renders, in one go.

WHY THIS IS ITS OWN MODULE.

Two paths end by handing a whole sale to a counter: the till settling one
(`pos_router.create_sale`) and the dispensary dispensing a script
(`prescriptions_router._dispense`). Both used to finish with `db.refresh` and
return the row, and both then paid for serialisation to walk the schema and
fetch the rest one relation at a time - AFTER the money was taken and the
medicine was off the shelf, for a response that was already decided.

The till's version of this was fixed first and lived as a private helper
inside `pos_router`. The dispensary needed the identical thing, and a second
copy of a loader list is a second thing to forget to update the day `SaleOut`
grows a field. So it lives here, where both can ask for it.

SaleOut is deeper than it looks, which is the whole trap: it carries the
tenders, the lines, the claim and the patient; SaleItemOut carries the batch
allocations; AllocationOut carries the batch; PatientOut carries the medical
aid; and `rx_number`, `cashier_name` and `settled_by_name` each reach further
again. An eager load has to go as deep as the SCHEMA does, not as deep as the
query looks like it needs.
"""
from __future__ import annotations

from sqlalchemy.orm import Session, joinedload

from ..models import (BatchAllocation, Patient, PrescriptionItem, Sale,
                      SaleItem, SaleTender)


def one_sale_fully(db: Session, sale_id: int) -> Sale:
    """One sale with everything `SaleOut` renders, in ONE statement.

    WHY THIS IS JOINED WHERE A LIST IS SELECTIN.

    A list query joining two one-to-many relations multiplies the rows out, so
    a page of twenty-five sales comes back hundreds of times over - which is
    why `pos_router._sale_graph` uses `selectinload`. For a SINGLE sale that
    multiplication is a few dozen rows and the ROUND TRIPS are what cost:
    selectin would be one statement per relation, joined is one statement for
    all of them. At 95ms a round trip, on the path somebody is waiting on,
    that is the difference between a settle and a slow one.

    WHAT IT REPLACED, ON BOTH PATHS. `db.refresh(sale)` and return, which then
    fetched the tenders, the lines, each line's allocations, each allocation's
    batch, each line's script, that script's prescription, the claim, the
    patient, their medical aid, the cashier and whoever settled it - one lazy
    load at a time. Measured on the dispensary's path: ten round trips after
    the commit, about a second, spent assembling a reply.

    `populate_existing` because the sale is already in this session's identity
    map - it was just written. Without it the loader options are skipped, the
    cached object is handed straight back unfilled, and every lazy load comes
    back exactly as before.
    """
    return (db.query(Sale)
            .options(
                joinedload(Sale.patient).joinedload(Patient.medical_aid),
                joinedload(Sale.items)
                .joinedload(SaleItem.allocations)
                .joinedload(BatchAllocation.batch),
                # `SaleOut.rx_number` walks line -> prescription item ->
                # prescription, which is a THREE-DEEP chain of dependent round
                # trips for one string on the response.
                joinedload(Sale.items)
                .joinedload(SaleItem.prescription_item)
                .joinedload(PrescriptionItem.prescription),
                joinedload(Sale.tenders)
                .joinedload(SaleTender.instrument_row),
                joinedload(Sale.claim),
                # `cashier_name` and `settled_by_name` each read a user off the
                # row, which is two more lazy loads on a response that has
                # already been worked out.
                joinedload(Sale.cashier),
                joinedload(Sale.settled_by),
            )
            .populate_existing()
            .filter(Sale.id == sale_id)
            .one())
