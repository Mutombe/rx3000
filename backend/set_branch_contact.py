"""Give a branch its own address and telephone number.

EVERY DOCUMENT THAT NAMES THE PREMISES READS THESE. `pharmacy_identity.of`
overlays the branch's own answers over the business's and falls back where
a branch is blank - deliberately, because "a blank on a branch is not a
decision, it is a field nobody filled in". Kwekwe was blank, so its till
receipts, dispensing labels and free-type labels were all carrying head
office's address and somebody else's telephone number.

One place to set it, and every document follows.

    python -E set_branch_contact.py CX-KWE
    python -E set_branch_contact.py CX-KWE --write
"""
import io
import os
import sys

WRITE = "--write" in sys.argv
ASKED = [a for a in sys.argv[1:] if not a.startswith("--")]

#: What the pharmacy gave us, laid out the way the other three branches are:
#: street line, suburb, then the city in its own column.
CONTACT = {
    "CX-KWE": {
        "address": "9281 Metro Hypermarket, Kwekwe Township",
        "city": "Kwekwe",
        # Spaced like the other three - +263 719 242 805, +263 784 354 998 -
        # so a receipt does not show one branch's number in a different
        # shape from its neighbours'.
        "phone": "+263 790 793 593",
    },
}


def _target() -> str:
    for line in io.open(".env", encoding="utf-8", newline=""):
        if line.startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip()
    raise SystemExit("No SEED_TARGET_URL")


os.environ["DATABASE_URL"] = _target()

from app import branch_scope, tenancy                          # noqa: E402
from app.database import job_session                           # noqa: E402
from app.models import Branch                                  # noqa: E402


def main() -> int:
    if not ASKED:
        raise SystemExit(f"Name a branch code: {', '.join(CONTACT)}")
    code = ASKED[0]
    if code not in CONTACT:
        raise SystemExit(f"Nothing recorded for {code}.")
    db = job_session()
    tenancy.set_current_pharmacy(5)
    try:
        with branch_scope.every_branch():
            branch = (db.query(Branch)
                      .filter(Branch.pharmacy_id == 5,
                              Branch.code == code).first())
            if branch is None:
                raise SystemExit(f"No branch {code} at this pharmacy.")
            print(f"\n  #{branch.id} {branch.code} {branch.name}")
            for field, value in CONTACT[code].items():
                now = getattr(branch, field, None)
                print(f"    {field:9s} {now!r}")
                print(f"    {'':9s} -> {value!r}")
                if WRITE:
                    setattr(branch, field, value)
            if not WRITE:
                print("\n  Nothing written. Pass --write.\n")
                return 0
            db.commit()
            print("\n  written")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
