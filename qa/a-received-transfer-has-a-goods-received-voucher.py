# -*- coding: utf-8 -*-
"""Stock that arrives from another shop can be vouchered, correctly valued.

WHAT WAS ASKED FOR

"we need a downloadable GRV in our IBT items". An inter-branch transfer had
two documents and both are written for the two BRANCHES: the note says what
left, the receipt says what was counted and where the two disagree. Neither
is what accounts need, which is the stock that went onto a shelf - by batch,
with its expiry, valued - so that it can be posted.

THE THREE WAYS THIS DOCUMENT CAN LIE, each of which is a check below

  the wrong quantity   `counted` and `on_shelf` are the same number on almost
                       every line and are NOT the same fact. `branches.receive`
                       books in `min(counted, sent)`, so eleven counted
                       against ten sent puts TEN away. A voucher claiming
                       eleven is a stock figure nobody can reconcile.

  the wrong basis      `Product.cost_price` is a PACK figure and a transfer's
                       quantity is in UNITS. Measured on the live estate two
                       independent ways: `cost_price / StockBatch.unit_cost`
                       is the pack size across 5,090 batches, and
                       `cost_price / SaleItem.unit_cost` is the pack size
                       again. Valued per pack against a unit quantity, a
                       1,000-tablet line reads 1,216 times its worth - and
                       the transfer note had been doing exactly that, under a
                       column headed "Cost ea".

  the wrong batches    a transfer received in two parts has arrived only as
                       far as the manifest's first `quantity_received` units.
                       Valuing the whole manifest vouchers a pallet that is
                       still on a lorry.

AND TWO THINGS IT MUST REFUSE TO SAY

  a note nobody has counted has no voucher, and
  a note counted with NOTHING arriving has no stock to voucher. A page
  totalling nought would be filed as a receipt of nought rather than read as
  "nothing came".

WHAT IS CHECKED, by building the document and reading the page back - not by
reading the source. A guard that greps for `on_shelf` passes on a line that
fetches the figure and prints the other one.

Run: python qa/a-received-transfer-has-a-goods-received-voucher.py [--plant]
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import tempfile
from datetime import datetime

sys.stdout.reconfigure(encoding="utf-8")

ROOT = pathlib.Path(__file__).resolve().parent.parent
PDF = ROOT / "backend" / "app" / "services" / "transfer_pdf.py"
BRANCHES = ROOT / "backend" / "app" / "services" / "branches.py"
ROUTER = ROOT / "backend" / "app" / "routers" / "transfer_notes_router.py"
sys.path.insert(0, str(ROOT / "backend"))

SCRATCH = pathlib.Path(tempfile.gettempdir()) / "rx-grv-guard.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"

PASSWORD = "guard-grv-4417"
bad: list[str] = []
ok: list[str] = []


def says(good: bool, said: str, otherwise: str = "") -> None:
    (ok if good else bad).append(said if good else (otherwise or said))


def words_of(body: bytes) -> str:
    """Everything printed on the voucher, as one string.

    READ BACK OFF THE PAGE. The figure that matters is the one an accountant
    sees, and a test that inspects the dict handed to the builder cannot tell
    the difference between a column computed right and a column computed
    right and then printed from a different variable.
    """
    import fitz

    with fitz.open(stream=body, filetype="pdf") as doc:
        return " ".join(page.get_text() for page in doc).replace("\n", " ")


def a_said(lines: list[dict], **over) -> dict:
    """The dict `transfer_notes_router._shape` hands the builder."""
    said = {
        "reference": "IBT-GUARD-0001", "status": "closed",
        "from_branch": "Guard Central", "to_branch": "Guard Chinamano",
        "order_no": "ORD-GUARD-1", "counted_at": datetime(2026, 12, 20, 9, 5),
        "counted_by": "Guard Receiver", "despatched_by": "Guard Sender",
        "lines": lines,
    }
    said.update(over)
    return said


def a_line(**over) -> dict:
    line = {"id": 1, "product_id": 1, "product": "GUARD TABLET 5MG",
            "stock_code": "GRD001", "pack_size": 1, "cost": 1.00,
            "retail": 2.00, "sent": 1, "counted": 1, "on_shelf": 1,
            "status": "received", "batches": [], "needs_expiry": False}
    line.update(over)
    return line


def build():
    """A shop with two counters, a product, and one counted transfer."""
    from app import auth, models, tenancy
    from app.database import Base, engine, job_session

    Base.metadata.create_all(bind=engine)
    with tenancy.unscoped():
        with job_session() as db:
            shop = models.Pharmacy(name="Guard Pharmacy", active=True)
            db.add(shop)
            db.flush()
            tenancy.set_current_pharmacy(shop.id)

            here = models.Branch(name="Guard Central", code="GC",
                                 pharmacy_id=shop.id, is_default=True)
            there = models.Branch(name="Guard Chinamano", code="GH",
                                  pharmacy_id=shop.id)
            db.add_all([here, there])
            db.flush()

            who = models.User(
                username="guardgrv", full_name="Guard Manager",
                role="admin", pharmacy_id=shop.id, branch_id=there.id,
                active=True, password_hash=auth.hash_password(PASSWORD))
            item = models.Product(
                name="GUARD TABLET 5MG", stock_code="GRD001",
                pharmacy_id=shop.id, units_per_pack=30, cost_price=11.00,
                unit_price=20.00)
            db.add_all([who, item])
            db.flush()

            made = {}
            for key, counted, received, state in (
                    ("done", 30, 30, "closed"),
                    # STOCK IN, NOTE NOT COUNTED. `/transfers/{id}/receive`
                    # books a line in without touching the note, so this is
                    # reachable - and it is the only state where the
                    # counted-at refusal is the ONLY thing standing in the
                    # way, which is what makes the plant below honest.
                    ("open", None, 30, "despatched"),
                    ("empty", 0, 0, "closed")):
                note = models.TransferNote(
                    reference=f"IBT-GUARD-{key}", pharmacy_id=shop.id,
                    from_branch_id=here.id, to_branch_id=there.id,
                    status=state, order_no=f"ORD-{key}",
                    despatched_at=datetime(2026, 12, 19, 8, 0),
                    counted_at=(datetime(2026, 12, 20, 9, 5)
                                if counted is not None else None),
                    counted_by_id=who.id if counted is not None else None)
                db.add(note)
                db.flush()
                db.add(models.BranchTransfer(
                    note_id=note.id, reference=note.reference,
                    pharmacy_id=shop.id, from_branch_id=here.id,
                    to_branch_id=there.id, product_id=item.id,
                    quantity=30, counted_quantity=counted,
                    quantity_received=received, status="received",
                    drawn_json='[{"batch_number": "GB1", '
                               '"expiry_date": "2028-04-30", '
                               '"quantity": 30, "unit_cost": 0.3667}]'))
                made[key] = note.id
            db.commit()
            return shop.id, made


def run() -> int:
    from fastapi.testclient import TestClient

    from app.services import branches, transfer_pdf

    shop_id, notes = build()

    # ---- 1. The quantity is what went on the shelf --------------------
    #
    # Eleven counted against ten sent. `branches.receive` books in ten, and
    # the voucher must say ten - and say WHY it is not eleven, or the two
    # documents contradict each other with nothing to explain it.
    page = words_of(transfer_pdf.grv_bytes(
        a_said([a_line(sent=10, counted=11, on_shelf=10, pack_size=1,
                       cost=4.00, batches=[])]),
        pharmacy="Guard Pharmacy"))
    says("40.00" in page,
         "the voucher values what went on the shelf (10 at 4.00)",
         f"the voucher does not total 40.00 for ten units at four. It is "
         f"vouchering a quantity the shelf never received: {page[:400]}")
    says("44.00" not in page,
         "and not what was counted",
         "the voucher valued ELEVEN - what was counted - when ten went on "
         "the shelf. Only what was sent can be received, so the stock "
         "figure and this voucher now disagree by a unit nobody has.")
    says("11" in page and "10" in page,
         "and it says both figures, so the difference is not a mystery",
         "the voucher quietly printed the smaller number. A reader "
         "comparing it with the receipt finds two documents disagreeing "
         "and nothing on either saying why.")

    # ---- 2. A pack price is divided by the pack -----------------------
    #
    # THE FAULT THIS GUARD WAS WRITTEN AROUND. `cost_price` 11.00 is what a
    # pack of thirty costs. Thirty units arrived, so the voucher is 11.00.
    # Multiplied out per unit it reads 330.00.
    page = words_of(transfer_pdf.grv_bytes(
        a_said([a_line(sent=30, counted=30, on_shelf=30, pack_size=30,
                       cost=11.00, batches=[])]),
        pharmacy="Guard Pharmacy"))
    says("11.00" in page and "330.00" not in page,
         "a pack cost is divided by the pack before it meets a unit count",
         f"thirty units of a product whose PACK costs 11.00 were not "
         f"valued at 11.00. `Product.cost_price` is a pack figure and the "
         f"quantity beside it is in units: multiplied out, a 1,000-tablet "
         f"line reads 1,216 times its worth. Page: {page[:400]}")
    says("estimate" in page.lower(),
         "and a value taken from today's price says it is an estimate",
         "the voucher fell back to today's cost price without saying so, "
         "so a figure nobody recorded at the time reads as one that was.")

    # ---- 3. Only the batches that arrived --------------------------
    page = words_of(transfer_pdf.grv_bytes(
        a_said([a_line(sent=40, counted=10, on_shelf=10, pack_size=1,
                       cost=None,
                       batches=[{"batch_number": "AA1",
                                 "expiry_date": "2028-04-30",
                                 "quantity": 40, "unit_cost": 1.00}])]),
        pharmacy="Guard Pharmacy"))
    says("10.00" in page and "40.00" not in page,
         "a part receipt vouchers only the part that arrived",
         f"ten of forty arrived and the voucher valued the whole manifest. "
         f"That is stock still on a lorry, posted to a shelf: {page[:400]}")
    says("AA1" in page and "2028" in page,
         "and it carries the batch number and expiry it arrived with",
         "the voucher does not print the batch and expiry, which is most "
         "of why accounts and the pharmacist want it rather than the "
         "receipt.")

    # ---- 4. A missing fact is said in words ---------------------------
    page = words_of(transfer_pdf.grv_bytes(
        a_said([a_line(sent=3, counted=3, on_shelf=3, pack_size=1,
                       cost=6.34, batches=[])]),
        pharmacy="Guard Pharmacy"))
    says("no batch recorded" in page and "no expiry recorded" in page,
         "a line with no batch record says so rather than leaving a gap",
         "the batch and expiry columns were left empty on a line that has "
         "neither. An empty cell reads as a field somebody forgot to fill "
         "in; 7,480 of this pharmacy's transfer lines are imported and have "
         "no manifest at all.")

    # ---- 5. The arithmetic is the service's own -----------------------
    walk = branches.units_that_arrived(
        [{"quantity": 4, "unit_cost": 1.0}, {"quantity": 6, "unit_cost": 2.0}],
        skip=4, take=3)
    says([p["quantity"] for p in walk] == [3]
         and [p["unit_cost"] for p in walk] == [2.0],
         "the manifest walk skips what has already been booked in",
         f"the walk `branches.receive` uses to book stock in returned "
         f"{walk!r} for 'skip the first four of ten, take three'. The "
         f"voucher and the shelf are now walking the same list two ways.")

    # ---- 6. What it refuses to say ------------------------------------
    from app.main import app

    client = TestClient(app, raise_server_exceptions=False)
    grant = client.post("/api/auth/login",
                        json={"username": "guardgrv", "password": PASSWORD})
    if grant.status_code != 200:
        print(f"could not sign in: {grant.status_code} {grant.text[:200]}")
        return 1
    head = {"Authorization": f"Bearer {grant.json()['access_token']}"}

    r = client.get(f"/api/transfers/notes/{notes['done']}/grv.pdf",
                   headers=head)
    says(r.status_code == 200
         and r.content[:5] == b"%PDF-",
         "a counted note serves a voucher as a PDF",
         f"the voucher route answered {r.status_code} "
         f"{r.content[:120]!r} - there is no downloadable GRV.")
    says("grv.pdf" in (r.headers.get("content-disposition") or ""),
         "and names the file so it can be found again",
         f"the voucher arrives without a filename of its own: "
         f"{r.headers.get('content-disposition')!r}. A browser hides "
         f"`Content-Disposition` unless the API exposes it, and the app's "
         f"last resort is the button's label with no extension on it.")

    r = client.get(f"/api/transfers/notes/{notes['open']}/grv.pdf",
                   headers=head)
    says(r.status_code == 409 and "counted" in (r.text or "").lower(),
         "a note nobody has counted is refused, in words",
         f"a voucher was produced for a note nobody has counted "
         f"({r.status_code}): a page of blanks that would be filed as a "
         f"receipt of nothing.")

    # THE RECEIPT HAS THE SAME RULE AND IT CAME HERE TO BE TESTED.
    # `a-transfer-note-is-a-file-somebody-can-send` checked it by quoting
    # the `if` out of the source, and renaming a parameter made that guard
    # fail against correct code. A rule tested by calling it does not care
    # what the variable is called.
    r = client.get(f"/api/transfers/notes/{notes['open']}/received.pdf",
                   headers=head)
    says(r.status_code == 409 and "no receipt to download" in (r.text or ""),
         "and so is a receipt for a note nobody has counted",
         f"a receipt was served for a note nobody has counted "
         f"({r.status_code}). Every line would read as a disagreement with "
         f"nothing - a document accusing the branch that has not opened the "
         f"boxes yet: {r.text[:200]}")

    r = client.get(f"/api/transfers/notes/{notes['empty']}/grv.pdf",
                   headers=head)
    says(r.status_code == 409 and "shelf" in (r.text or "").lower(),
         "a note where nothing arrived is refused, and says so",
         f"a voucher was produced for a note counted at nought "
         f"({r.status_code}). Nothing went on a shelf, so there is no stock "
         f"to post and the page would be filed as a receipt of nought.")

    # The other two documents must still be themselves. `_as_a_file` now
    # chooses between three builders, and the day it chose wrongly it would
    # serve one document under another's name.
    r = client.get(f"/api/transfers/notes/{notes['done']}/received.pdf",
                   headers=head)
    says(r.status_code == 200
         and "received.pdf" in (r.headers.get("content-disposition") or "")
         and "transfer received" in words_of(r.content).lower(),
         "the receipt is still the receipt",
         f"the receipt route no longer serves the receipt: "
         f"{r.status_code} {r.headers.get('content-disposition')!r}")
    r = client.get(f"/api/transfers/notes/{notes['done']}/note.pdf",
                   headers=head)
    says(r.status_code == 200
         and "note.pdf" in (r.headers.get("content-disposition") or "")
         and "transfer note" in words_of(r.content).lower(),
         "and the note is still the note",
         f"the note route no longer serves the note: "
         f"{r.status_code} {r.headers.get('content-disposition')!r}")

    # ---- 7. The note's own money is on the same basis -----------------
    page = words_of(transfer_pdf.note_bytes(
        a_said([a_line(sent=30, counted=None, on_shelf=0, pack_size=30,
                       cost=11.00, retail=20.00, batches=[])]),
        pharmacy="Guard Pharmacy"))
    says("330.00" not in page,
         "the transfer note's Nett is on the same per-unit basis",
         "the note still multiplies a PACK cost by a UNIT quantity, so the "
         "voucher and the note now disagree about what the same stock is "
         "worth - which is the one thing two documents about one transfer "
         "must never do.")

    for line in ok:
        print(f"ok  {line}")
    for line in bad:
        print(f"FAIL: {line}")
    return 1 if bad else 0


PLANTS = [
    (PDF,
     """        on_shelf = int(line.get("on_shelf") or 0)""",
     """        on_shelf = int(line.get("counted") or line.get("on_shelf") or 0)""",
     "the voucher prints what was counted, not what went on the shelf",
     "valued ELEVEN"),
    (PDF,
     """                cost = _per_unit(line.get("cost"), line.get("pack_size") or 1)""",
     """                cost = line.get("cost")""",
     "a pack cost is valued against a unit count on the voucher",
     "pack figure and the quantity beside it is in units"),
    (PDF,
     """        cost = _per_unit(line.get("cost"), pack)""",
     """        cost = line.get("cost")""",
     "a pack cost is valued against a unit count on the note",
     "multiplies a PACK cost by a UNIT quantity"),
    (PDF,
     """        parts = _arrived(line.get("batches") or [], on_shelf)""",
     """        parts = list(line.get("batches") or [])""",
     "the voucher claims the whole manifest on a part receipt",
     "valued the whole manifest"),
    (PDF,
     """                cost = _per_unit(line.get("cost"), line.get("pack_size") or 1)
                if cost is not None:
                    estimated += 1""",
     """                cost = _per_unit(line.get("cost"), line.get("pack_size") or 1)""",
     "a value taken from today's price is not said to be an estimate",
     "today's cost price without saying so"),
    (PDF,
     """                Paragraph(part.get("batch_number")
                          or "no batch recorded", st["small"]),""",
     """                Paragraph(part.get("batch_number") or "", st["small"]),""",
     "a line with no batch record leaves the cell blank",
     "left empty on a line that has neither"),
    (ROUTER,
     """    if which == "grv" and not any(int(l.get("on_shelf") or 0) > 0
                                  for l in said.get("lines") or []):""",
     """    if False:""",
     "a voucher is produced for a note where nothing arrived",
     "counted at nought"),
    (ROUTER,
     """    if which in ("received", "grv") and not said.get("counted_at"):""",
     """    if which == "received" and not said.get("counted_at"):""",
     "a voucher is produced for a note nobody has counted",
     "nobody has counted"),
    (ROUTER,
     """    if which in ("received", "grv") and not said.get("counted_at"):""",
     """    if False:""",
     "a receipt is served before anybody has counted",
     "accusing the branch"),
    (BRANCHES,
     """        if skip >= have:
            skip -= have
            continue""",
     """        if False:
            skip -= have
            continue""",
     "the manifest walk stops skipping what has already arrived",
     "walking the same list two ways"),
]


def plant() -> int:
    bad_plants = 0
    for path, find, hurt_with, label, must_say in PLANTS:
        original = path.open(encoding="utf-8", newline="").read()
        needle, hurt = find, hurt_with
        if needle not in original and "\r\n" in original:
            needle = needle.replace("\n", "\r\n")
            hurt = hurt.replace("\n", "\r\n")
        if needle not in original:
            print(f"  CANNOT PLANT {label}: the source has moved on")
            bad_plants += 1
            continue
        try:
            path.open("w", encoding="utf-8", newline="").write(
                original.replace(needle, hurt, 1))
            # A FRESH PROCESS, and no bytecode. This guard imports the
            # modules it plants into. See `a-plant-needs-a-fresh-process`.
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            env.pop("DATABASE_URL", None)
            done = subprocess.run(
                [sys.executable, "-E", str(pathlib.Path(__file__))],
                capture_output=True, text=True, env=env)
            said = done.stdout + done.stderr
            if done.returncode == 0:
                print(f"  MISSED  {label}")
                bad_plants += 1
            elif must_say not in said:
                print(f"  CAUGHT BUT SAID THE WRONG THING  {label}")
                print("    " + said.strip().replace("\n", "\n    ")[-700:])
                bad_plants += 1
            else:
                print(f"  seen    {label}")
        finally:
            path.open("w", encoding="utf-8", newline="").write(original)
    return bad_plants


if __name__ == "__main__":
    if "--plant" in sys.argv:
        print("planting the mistakes this guard exists to catch:")
        missed = plant()
        print(f"\n{len(PLANTS) - missed}/{len(PLANTS)} plants seen")
        raise SystemExit(1 if missed else 0)
    raise SystemExit(run())
