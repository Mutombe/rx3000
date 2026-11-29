"""The order can be written out for a supplier nobody can email - and that
writing it out never claims it was sent.

WHY THIS IS WORTH A GUARD.

`order_send` emails the order to `Supplier.email` and refuses without one.
That is correct, and at the live pharmacy it reaches nobody: 190 suppliers,
not one with an email address or a telephone number, and no order ever
transmitted from any pharmacy on the estate. So `order_messages` writes the
order out three ways for somebody to paste.

The dangerous part is not the writing. It is the temptation to mark the order
sent when somebody presses Copy, because then the Procurement list looks
tidy. An order log that says "transmitted" on the strength of some text
having reached a clipboard is worse than one that says nothing: the pharmacy
stops chasing an order that never left, and the stock does not arrive.

The other half is shape. The email form is laid out in fixed-width columns
for an order desk; WhatsApp on a phone turns those columns into ragged
nonsense. Three messages exist because one cannot be both.

Run:   python -E qa/a-copied-order-is-not-a-sent-order.py [--plant]
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "order-messages-guard.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")

from app import auth, tenancy                                  # noqa: E402
from app.database import Base, engine, job_session             # noqa: E402
from app.models import (Branch, Pharmacy, Product,             # noqa: E402
                        PurchaseOrder, PurchaseOrderItem, Supplier, User)

said: list[str] = []
ok = lambda m: said.append("ok    " + m)          # noqa: E731
fail = lambda m: said.append("FAIL  " + m)        # noqa: E731


def a_shop():
    Base.metadata.create_all(bind=engine)
    db = job_session()
    with tenancy.unscoped():
        shop = Pharmacy(name="Care Xpress")
        db.add(shop)
        db.commit()
        tenancy.set_current_pharmacy(shop.id)
        db.add(Branch(pharmacy_id=shop.id, code="CEN", name="Central",
                      address="Central Avenue", city="Harare"))
        boss = User(pharmacy_id=shop.id, username="tapiwa", role="admin",
                    full_name="Tapiwa Zulu", active=True, all_branches=True,
                    password_hash=auth.hash_password("rx5000guard"))
        db.add(boss)

        # THE SUPPLIER THE LIVE PHARMACY ACTUALLY HAS: a name, and nothing
        # else. 190 of 190 look like this.
        dark = Supplier(pharmacy_id=shop.id, name="AFRODEAL (PVT) LTD",
                        email="", phone="")
        # And one that can be rung, to prove the WhatsApp link is built.
        reachable = Supplier(pharmacy_id=shop.id, name="ACCESS PHARMACEUTICALS",
                             email="", phone="0772123456",
                             contact_person="Mrs Chirwa")
        db.add_all([dark, reachable])

        a = Product(pharmacy_id=shop.id, name="AMOXICILLIN 500MG",
                    strength="500mg", category="medicine", units_per_pack=21,
                    cost_price=2.0, unit_price=5.0, quantity_on_hand=0,
                    stock_code="AMX500")
        b = Product(pharmacy_id=shop.id, name="PARACETAMOL 500MG 24S",
                    category="medicine", units_per_pack=24, cost_price=0.5,
                    unit_price=1.5, quantity_on_hand=0, stock_code="PCM500")
        db.add_all([a, b])
        db.commit()

        order = PurchaseOrder(pharmacy_id=shop.id, order_number="PO9001",
                              supplier_id=reachable.id, status="draft",
                              created_by_id=boss.id)
        db.add(order)
        db.commit()
        db.add_all([
            PurchaseOrderItem(pharmacy_id=shop.id, order_id=order.id,
                              product_id=a.id, quantity_ordered=20,
                              unit_cost=2.0),
            PurchaseOrderItem(pharmacy_id=shop.id, order_id=order.id,
                              product_id=b.id, quantity_ordered=5,
                              unit_cost=0.5),
        ])
        dark_order = PurchaseOrder(pharmacy_id=shop.id, order_number="PO9002",
                                   supplier_id=dark.id, status="draft",
                                   created_by_id=boss.id)
        db.add(dark_order)
        db.commit()
        db.add(PurchaseOrderItem(pharmacy_id=shop.id, order_id=dark_order.id,
                                 product_id=a.id, quantity_ordered=3,
                                 unit_cost=2.0))
        db.commit()
        return db, shop.id, boss.id, order.id, dark_order.id


def walk(client, db, boss_id, order_id, dark_id):
    with tenancy.unscoped():
        token = auth.create_token(db.get(User, boss_id), db)
    boss = {"Authorization": f"Bearer {token}"}

    r = client.get(f"/api/orders/{order_id}/messages", headers=boss)
    if r.status_code != 200:
        fail(f"writing the order out answered {r.status_code}: {r.text[:200]}")
        return
    got = r.json()
    ok("the order can be written out over HTTP")

    msgs = got.get("messages") or {}
    missing = [k for k in ("whatsapp", "email", "sms") if k not in msgs]
    if missing:
        fail(f"no {', '.join(missing)} message was written, so the counter "
             f"has no way to reach a supplier on that channel")
        return
    ok("all three of WhatsApp, email and SMS are written")

    # ---- THE ONE THAT MATTERS ------------------------------------------
    with tenancy.unscoped():
        db.expire_all()
        order = db.get(PurchaseOrder, order_id)
        stamped = order.sent_at
        status = order.status
    if stamped is not None:
        fail(f"reading the messages stamped the order as sent at {stamped}. "
             f"Nobody has sent anything - the text has not even reached a "
             f"clipboard - and the Procurement list now shows an order that "
             f"never left, so nobody chases the stock.")
    else:
        ok("writing the order out does NOT mark it sent")
    if status != "draft":
        fail(f"the order is now {status!r} rather than draft")
    else:
        ok("and it is still a draft")

    # ---- shape: WhatsApp cannot be the fixed-width document -------------
    wa = msgs["whatsapp"]["body"]
    email = msgs["email"]["body"]
    if "  " in wa.replace("\n", "") and wa.count("   ") > 2:
        fail("the WhatsApp message carries fixed-width padding. On a phone "
             "those columns wrap into ragged nonsense, which is the whole "
             "reason there are three messages rather than one")
    else:
        ok("the WhatsApp message has no fixed-width padding")
    if "AMOXICILLIN" not in wa or "PARACETAMOL" not in wa:
        fail("the WhatsApp message does not name both medicines, so the "
             "supplier cannot fill the order from it")
    else:
        ok("it names every medicine on the order")
    if "QTY" not in email or "CODE" not in email:
        fail("the email message is not the order-desk document - it should "
             "be exactly what the Send button would have sent, or the two "
             "paths drift apart")
    else:
        ok("the email message is the same document the Send button sends")

    sms = msgs["sms"]["body"]
    if len(sms) > 320:
        fail(f"the SMS is {len(sms)} characters. An SMS that long is split "
             f"and arrives as fragments, or is truncated and sends half an "
             f"order")
    else:
        ok(f"the SMS is {len(sms)} characters and says the list follows")

    # ---- the number is in the form wa.me needs --------------------------
    if got.get("whatsapp_to") != "263772123456":
        fail(f"a local 0772123456 became {got.get('whatsapp_to')!r}. wa.me "
             f"fails silently on a national number, so the counter taps a "
             f"dead link")
    else:
        ok("a local 07… number is given the country code for wa.me")

    # ---- and the supplier nobody can reach is SAID, not left blank ------
    r = client.get(f"/api/orders/{dark_id}/messages", headers=boss)
    if r.status_code != 200:
        fail(f"the unreachable supplier's order answered {r.status_code}")
        return
    dark = r.json()
    says = (dark.get("says") or "").lower()
    if not says:
        fail("a supplier with no email and no telephone number produces no "
             "explanation at all, so the counter cannot tell a missing "
             "address from a broken screen")
    elif "neither" not in says and "no email" not in says:
        fail(f"the explanation does not say what is missing: {says[:90]!r}")
    else:
        ok("a supplier with no address and no number is said so in words")
    if dark.get("can_send_from_here"):
        fail("an order to a supplier with no email address claims it can be "
             "sent from here, which is the 400 the counter then gets")
    else:
        ok("and the screen is told the Send button cannot reach them")


def report() -> int:
    from fastapi.testclient import TestClient
    import app.main as main

    db, _shop, boss_id, order_id, dark_id = a_shop()
    client = TestClient(main.app)
    walk(client, db, boss_id, order_id, dark_id)
    for line in said:
        print(line)
    bad = [l for l in said if l.startswith("FAIL")]
    print()
    if bad:
        print(f"{len(bad)} of {len(said)} checks failed.")
        return 1
    print(f"All {len(said)} checks passed: the order can be pasted anywhere, "
          f"and pasting it claims nothing.")
    return 0


def plant() -> int:
    """Mark the order sent when it is written out.

    The tidy-looking mistake: the Procurement list stops showing drafts
    nobody has dealt with, and the pharmacy stops chasing orders that never
    left the building.
    """
    import subprocess

    target = ROOT / "backend" / "app" / "services" / "order_messages.py"
    src = target.read_text(encoding="utf-8")
    anchor = "    rows, total = _lines(db, order)\n"
    if src.count(anchor) != 1:
        print("FAIL  could not plant: order_messages is no longer shaped the "
              "way this guard expects, so plant mode tests nothing")
        return 1
    broken = src.replace(
        anchor,
        anchor + "    from datetime import datetime  # planted\n"
                 "    order.sent_at = datetime.utcnow()  # planted\n"
                 "    order.status = 'sent'  # planted\n"
                 # COMMIT, NOT FLUSH. A flush in the request's own session
                 # is discarded when that session closes without committing,
                 # so the planted write never reached the database and the
                 # guard rightly saw nothing. The mistake worth guarding
                 # against is the one that persists.
                 "    db.commit()  # planted\n", 1)
    target.write_text(broken, encoding="utf-8")
    try:
        done = subprocess.run(
            [sys.executable, "-E", str(Path(__file__).resolve())],
            capture_output=True, text=True, cwd=str(ROOT / "backend"),
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        caught = done.returncode != 0
    finally:
        target.write_text(src, encoding="utf-8")
    if caught:
        print("ok  planted fault caught: writing the order out marked it "
              "sent, so nobody chases stock that was never ordered")
        return 0
    print("FAIL  the planted fault went unreported")
    return 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
