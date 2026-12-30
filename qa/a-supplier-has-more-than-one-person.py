"""A wholesaler is several people, and the orders still reach the right one.

ASKED FOR: "for the metadata of the suppliers accountants should be able to
edit as well, and remember a supplier can have more than one email and phone
number and contacts, so add that flexibility."

`Supplier` carries ONE contact_person, ONE phone and ONE email. At a
wholesaler the person who takes an order, the person who answers a query
about an invoice and the person who reschedules a delivery are three people,
and a pharmacy that can only record one writes the other two into the notes
field - where nothing can send to them.

THE INVARIANT THIS GUARD IS FOR. The supplier's own columns stay, because a
dozen places read `supplier.email` - the order that goes out, the remittance,
the portal invitation - and the row marked primary is MIRRORED onto them. So
after every one of add, change, remove and promote, two things must hold:
exactly one contact is primary, and the supplier agrees with it. Four
endpoints each doing that for themselves is four chances to disagree, which
is why it lives in one service and why this guard exercises all four.

  1. The first contact becomes the primary whether or not anybody said so.
  2. Promoting another demotes the first, and the supplier follows.
  3. Correcting the primary's email reaches the supplier - or the orders
     keep going to the address that was just corrected.
  4. A contact with no name, no phone and no email is refused.
  5. Removing the primary promotes somebody, rather than leaving the
     supplier pointing at a stale address nobody chose.
  6. A rep with a mobile and no email does not BLANK the accounts address.
  7. An accountant may do all of it, and creating a supplier is gated at all.

    python -E qa/a-supplier-has-more-than-one-person.py [--plant]
"""
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
SERVICE = ROOT / "backend/app/services/supplier_contacts.py"
fails: list[str] = []


def main() -> int:
    db_path = pathlib.Path(tempfile.mkdtemp()) / "contacts.db"
    os.environ["DATABASE_URL"] = f"sqlite:///{db_path}"
    os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")
    sys.path.insert(0, str(ROOT / "backend"))

    from app.database import Base, SessionLocal, engine              # noqa: E402
    from app.tenancy import set_current_pharmacy                     # noqa: E402
    from app.models import Pharmacy, Supplier, SupplierContact       # noqa: E402
    from app.services import supplier_contacts as contacts           # noqa: E402
    from app.services.permissions import CAPABILITIES                # noqa: E402

    # ---- 7. who may keep it right ----------------------------------
    may = dict((k, r) for k, _n, r in CAPABILITIES)
    if "supplier.manage" not in may:
        fails.append("there is no `supplier.manage`, so a supplier's details "
                     "are gated on a role list or on nothing")
    elif "accountant" not in may["supplier.manage"]:
        fails.append("an accountant may not correct a supplier's details, "
                     "though they are the one reconciling against them")
    router = (ROOT / "backend/app/routers/stock_router.py").read_text(
        encoding="utf-8", errors="replace")
    if "def create_supplier(body: schemas.SupplierBase, db: Session = Depends(get_db)):" in router:
        fails.append("creating a supplier is gated on nothing at all - "
                     "anybody signed in can add a wholesaler")

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        shop = Pharmacy(name="Guard Pharmacy")
        db.add(shop)
        db.flush()
        set_current_pharmacy(shop.id)
        caps = Supplier(pharmacy_id=shop.id, name="CAPS Holdings",
                        email="orders@caps.co.zw", phone="0242 621 900",
                        contact_person="Nyasha Gwatidzo")
        db.add(caps)
        db.commit()

        def supplier():
            db.expire_all()
            return db.get(Supplier, caps.id)

        def primaries():
            return [c for c in db.query(SupplierContact)
                    .filter_by(supplier_id=caps.id).all() if c.is_primary]

        # ---- 1. the first one is the primary ------------------------
        orders = contacts.add(db, supplier_id=caps.id, name="Tendai Moyo",
                              role="Orders", email="tendai@caps.co.zw",
                              phone="0772 000 001")
        if not orders.is_primary:
            fails.append("the first contact was not made the primary, so "
                         "the supplier still points wherever it did before")
        if supplier().email != "tendai@caps.co.zw":
            fails.append("the first contact was not mirrored onto the "
                         "supplier, so orders go to the old address")

        # ---- 4. a row nobody can use --------------------------------
        try:
            contacts.add(db, supplier_id=caps.id, name="", email="", phone="")
            fails.append("a contact with no name, no phone and no email was "
                         "accepted - nobody can use it or tell it apart")
        except contacts.ContactError:
            pass

        # ---- 2. promoting another -----------------------------------
        accounts = contacts.add(db, supplier_id=caps.id, name="Rudo Chari",
                                role="Accounts", email="ap@caps.co.zw",
                                phone="0772 000 002")
        if accounts.is_primary:
            fails.append("a second contact took the primary without being "
                         "asked to")
        contacts.set_primary(db, supplier_id=caps.id, contact_id=accounts.id)
        db.commit()
        if len(primaries()) != 1:
            fails.append(f"{len(primaries())} contacts are primary; exactly "
                         f"one must be")
        if supplier().email != "ap@caps.co.zw":
            fails.append("promoting a contact did not reach the supplier")

        # ---- 3. correcting the primary ------------------------------
        contacts.change(db, contact_id=accounts.id,
                        email="creditors@caps.co.zw")
        if supplier().email != "creditors@caps.co.zw":
            fails.append("correcting the primary's email did not reach the "
                         "supplier, so orders keep going to the address that "
                         "was just corrected")

        # ---- 6. a mobile-only rep must not blank the address --------
        rep = contacts.add(db, supplier_id=caps.id, name="Blessing Rep",
                           role="Rep", phone="0772 000 003")
        contacts.set_primary(db, supplier_id=caps.id, contact_id=rep.id)
        db.commit()
        if not supplier().email:
            fails.append("promoting a contact with no email BLANKED the "
                         "supplier's address, so the next order goes nowhere")
        if supplier().phone != "0772 000 003":
            fails.append("promoting a contact did not mirror their telephone "
                         "number")

        # ---- 5. removing the primary --------------------------------
        contacts.remove(db, contact_id=rep.id)
        left = primaries()
        if len(left) != 1:
            fails.append(f"removing the primary left {len(left)} primaries, "
                         f"so the supplier points at a stale address nobody "
                         f"chose")
    finally:
        db.close()

    if fails:
        print("a supplier cannot hold the people it deals with:")
        for f in fails:
            print("  -", f)
        return 1
    print("ok a supplier holds several contacts, exactly one is the primary "
          "after every")
    print("   change, and the supplier's own columns follow it without being "
          "blanked")
    return 0


def plant() -> int:
    """Stop mirroring the primary onto the supplier."""
    was = SERVICE.read_bytes()
    text = was.decode("utf-8")
    broken = text.replace("    if contact.email:\n        supplier.email = contact.email[:120]",
                          "    if False:\n        supplier.email = contact.email[:120]", 1)
    if broken == text:
        broken = text.replace("    if contact.email:\r\n        supplier.email = contact.email[:120]",
                              "    if False:\r\n        supplier.email = contact.email[:120]", 1)
    if broken == text:
        print("plant could not be set", file=sys.stderr)
        return 1
    try:
        SERVICE.write_bytes(broken.encode("utf-8"))
        res = subprocess.run(
            [sys.executable, "-B", "-E", str(pathlib.Path(__file__).resolve())],
            capture_output=True, text=True, cwd=str(ROOT),
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    finally:
        SERVICE.write_bytes(was)
    out = res.stdout + res.stderr
    if res.returncode == 0:
        print("PLANT NOT CAUGHT: the primary stopped reaching the supplier "
              "and the guard passed anyway", file=sys.stderr)
        print(out, file=sys.stderr)
        return 1
    first = next((l for l in out.splitlines() if l.strip().startswith("-")), "")
    print("plant caught:", first.strip(" -") or out.strip().splitlines()[-1])
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else main())
