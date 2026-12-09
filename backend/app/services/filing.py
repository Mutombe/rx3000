"""A swallowed failure, kept where somebody can read it.

PAST THE POINT WHERE THE MONEY IS IN THE DRAWER, nothing may tell the counter
the payment failed, because the counter's only way to act on "it failed" is to
take the money again. So the bookkeeping, the filing and the paperwork behind a
settled sale all swallow their own failures.

SWALLOWING IS NOT THE SAME AS HIDING. A step that must not be allowed to fail
the sale still has to be visible, or "the receipt did not print" and "the
ledger is short" become mysteries nobody can open. The server log has it, and
nobody at a pharmacy - or diagnosing one remotely - can read the server log.

WHERE THIS CAME FROM. It lived in `pos_router` as
`_write_down_the_filing_failure`, called by `_file_after_the_money`, which ran
these steps inside the request while a cashier waited. The steps now run in
`posting.post_in_background`, after the counter has its reply, so the recorder
moved out here where both can reach it. Care Xpress is why it exists: on 14
November a filing step failed part way through a flush on two paid sales,
marks 57990786 and 58472785, and the cashier was shown "Something went wrong
at our end" about a sale that had completely succeeded.
"""
from __future__ import annotations

import logging
import sys
import traceback
from datetime import datetime

log = logging.getLogger("rx5000")


def write_down(what: str, number: str) -> None:
    """Record a filing step that failed behind a sale that is already paid.

    On its OWN session, deliberately. The caller's may have just been rolled
    back out of a failed flush, and a recorder that needs the broken thing to
    work records nothing on exactly the occasions it is for.
    """
    try:
        from ..database import SessionLocal
        from ..models import AuditLog

        exc = sys.exc_info()[1]
        detail = f"{type(exc).__name__}: {exc}".replace("\n", " ") if exc else ""
        if not detail:
            detail = (traceback.format_exc() or "").replace("\n", " ")[:160]
        db = SessionLocal()
        try:
            db.add(AuditLog(
                action="FILING",
                path=f"after {number} was paid"[:200],
                summary=f"{what} failed: {detail}"[:200],
                # NOT 500. The sale succeeded; this is a note about paperwork,
                # and marking it as a server error would put it in the same
                # list as the faults that actually reached a counter.
                status_code=200,
                created_at=datetime.utcnow()))
            db.commit()
        finally:
            db.close()
    except Exception:                                  # noqa: BLE001
        # A recorder that fails must never become the thing that fails.
        pass
