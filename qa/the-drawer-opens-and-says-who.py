"""Does the drawer open when the software says so, and does it say who?

TWO FAULTS, ONE PIECE OF HARDWARE.

The cash drawer is a coil of wire on the end of a telephone cable plugged into
the back of the receipt printer. Windows cannot see it, no driver lists it, and
the only way to open it is to send the printer `ESC p m t1 t2` and let the
printer put twenty-four volts down the cable. The device agent could do that
and did. The desktop shell — the route a till with the app actually prints on —
could not: `printLines` rendered the receipt and sent it, and the drawer stayed
shut. So the hardware worked at every counter running the browser and at none
of the ones running the application, and `kickDrawer()` sat in `deviceAgent.ts`
with no caller anywhere in the front end.

The second fault was narrower and worse. The agent opened the drawer when
`sale.payment_method === "cash"`, which is one word about a sale that may have
been paid with three things. A scheme member paying the eighteen dollars their
fund would not cover is a sale stored as "split", and so is a patient who puts
forty on a card and twelve in notes: the drawer stayed shut for exactly the
sales where notes most often change hands, and the cashier pulled it open by
hand.

AND THE MOMENTS THAT ARE NOT A SALE.

A drawer opens twenty times a shift for reasons that are not a sale. Breaking
a fifty. A coin on the floor. The float at eight o'clock. The count at six. A
cashier with no way to open it from the software is handed the drawer key, and
after that the drawer has no lock and nothing is written down. So there is a
button, a cashier may press it, and every press carries a name, a time and a
sentence saying why — which comes out again on the cash-up sheet beside the
voids, where a short drawer that came open eleven times for nothing is a
question a manager gets to ask.

WHAT THIS PROVES RATHER THAN ASSERTS.

The pulse is checked against `device-agent/printing.py` by running that
function and comparing the bytes, not by reading both and agreeing they look
similar. Two renderers of the same command that drift apart leave one route
opening the drawer and the other silently not, and nobody finds out which.

    python qa/the-drawer-opens-and-says-who.py
"""
from __future__ import annotations

import os
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

# A SCRATCH DATABASE, NAMED BEFORE THE APP IS IMPORTED, because this guard
# commits: the endpoint under test writes a row and commits it, and a guard
# that rolls that back is not testing the endpoint. `app.config` reads this
# once at import and `app.database` builds its engine from it.
_SCRATCH = Path(__file__).resolve().parent / "__pycache__" / "drawer-guard.db"
_SCRATCH.parent.mkdir(exist_ok=True)
_SCRATCH.unlink(missing_ok=True)
os.environ["DATABASE_URL"] = f"sqlite:///{_SCRATCH.as_posix()}"

from fastapi import HTTPException                              # noqa: E402

from app import tenancy                                        # noqa: E402
from app.database import Base, engine, job_session             # noqa: E402
from app.models import (Branch, DrawerOpening, Pharmacy,       # noqa: E402
                        Shift, User)
from app.routers import shifts_router                          # noqa: E402
from app.services import cashup, permissions                   # noqa: E402

FRONTEND = ROOT / "frontend" / "src"
AGENT = ROOT / "device-agent" / "printing.py"

#: Who presses the button, and who may not. A cashier may, because the
#: alternative is the drawer key. An accountant may not: they review a till,
#: they do not stand at one, and the whole value of the role is that the
#: register can tell the two apart.
MAY = "cashier"
MAY_NOT = "accountant"

#: The note the cashier types. Required, because a row with nothing in it is a
#: tally mark and a tally mark cannot be asked about.
WHY = "Broke a 50 for a customer"

passed = 0
failures: list[str] = []


def check(ok: bool, said: str, wrong: str) -> bool:
    global passed
    if ok:
        passed += 1
        print(f"  ok   {said}")
    else:
        failures.append(wrong)
        print(f"  X    {wrong}")
    return ok


def source(name: str) -> str:
    path = FRONTEND / name
    return path.read_text(encoding="utf-8") if path.exists() else ""


def refused(fn, *args, **kwargs) -> str:
    """Call something that should refuse, and hand back what it said."""
    try:
        fn(*args, **kwargs)
    except HTTPException as e:
        return str(e.detail)
    return ""


class Body:
    """What the till posts. Not the pydantic model: this guard calls the
    endpoint function, and the model's own parsing is FastAPI's business."""

    def __init__(self, reason="no_sale", note=""):
        self.reason = reason
        self.note = note


def the_pulse_is_the_agent_s_pulse() -> None:
    """The one check here that proves rather than reads.

    `escpos.ts` says it mirrors `device-agent/printing.py` byte for byte. That
    claim is worth exactly as much as something that checks it, so the agent's
    own function is run and its bytes are compared with the numbers written in
    the TypeScript.
    """
    print("\nthe bytes that open the drawer")
    sys.path.insert(0, str(AGENT.parent))
    try:
        from printing import drawer_pulse            # type: ignore
    except Exception as e:                           # pragma: no cover
        check(False, "", f"the agent's printing module would not import: {e}")
        return

    ts = source("escpos.ts")
    match = re.search(r"export function drawerPulse\([^)]*\)[^{]*\{\s*"
                      r"return Uint8Array\.from\(\[([^\]]+)\]\)", ts)
    if not check(bool(match), "escpos.ts has a drawerPulse that returns bytes",
                 "escpos.ts has no drawerPulse returning a byte array, so the "
                 "shell route has nothing to send"):
        return

    written = match.group(1)
    for pin in (2, 5):
        want = list(drawer_pulse(pin))
        # The TypeScript picks the pin byte with a conditional, so the literal
        # is read with that conditional resolved for each pin in turn.
        resolved = re.sub(r"pin === 2 \? (\d+) : (\d+)",
                          lambda m: m.group(1) if pin == 2 else m.group(2),
                          written)
        got = [int(n.strip(), 0) if not n.strip().startswith("ESC")
               else 0x1b
               for n in resolved.split(",")]
        check(got == want,
              f"and on pin {pin} they are the agent's own bytes, {want}",
              f"on pin {pin} the front end sends {got} and the agent sends "
              f"{want}, so one route opens the drawer and the other does not")


def the_shell_route_opens_it() -> None:
    print("\nthe route a till with the desktop app prints on")
    shell = source("shellPrinter.ts")
    check("drawerPulse" in shell,
          "the shell printer knows the pulse",
          "shellPrinter.ts never imports drawerPulse, so a till running the "
          "desktop app prints the slip and leaves the drawer shut")
    check(re.search(r"printLines\([^)]*openDrawer", shell, re.S) is not None
          or "openDrawer = false" in shell,
          "and printLines can be asked to send it",
          "printLines takes no openDrawer, so nothing can ask it to")
    check(re.search(r"1, \"receipt\", tookCash\(sale\)", shell) is not None,
          "and printReceiptDirect asks for it on a sale that took cash",
          "printReceiptDirect does not pass tookCash(sale), so the shell "
          "route still never opens the drawer")
    check("kickDrawerDirect" in shell,
          "and the drawer can be opened with nothing printed",
          "there is no way to open the drawer without printing a receipt, so "
          "a float, a payout and a count all need a key")


def the_agent_opens_it_on_any_cash() -> None:
    print("\nand the drawer opens for any cash, not for one stored word")
    agent = source("deviceAgent.ts")
    check("open_drawer: tookCash(sale)" in agent,
          "the agent is asked on any cash tender",
          "the agent is still asked on payment_method === \"cash\", so a "
          "scheme member paying their own balance in notes gets a shut drawer")
    check('payment_method === "cash"' not in agent,
          "and the one-word test is gone",
          "deviceAgent.ts still tests payment_method === \"cash\" somewhere")

    paid = source("howPaid.ts")
    check("export function tookCash" in paid,
          "and the question is asked in one place",
          "there is no tookCash in howPaid.ts, so each route decides for "
          "itself what counts as cash")
    # Change counts. A fifty against a thirty-eight total needs the drawer
    # open twice as much as a sale paid to the cent, so `is_change` is
    # deliberately not filtered the way `customerTenders` filters it.
    check(re.search(r"export function tookCash[\s\S]{0,400}?is_change",
                    paid) is None,
          "and change is not filtered out of it",
          "tookCash filters out change, so a sale paid with a big note and "
          "owed change in return does not open the drawer")


def the_button_exists_and_is_wired() -> None:
    print("\nthe button a cashier may press")
    nosale = source("components/NoSale.tsx")
    check(bool(nosale), "there is a no-sale button",
          "components/NoSale.tsx does not exist")
    check('useCan("cash.nosale")' in nosale,
          "and it is shown to whoever may use it",
          "the no-sale button does not ask whether this person may open the "
          "drawer, so somebody is refused in front of a customer")
    check("required: true" in nosale,
          "and it will not go through without a reason",
          "the no-sale dialog does not require the note, so the record can "
          "be a tally mark")
    # The record first, the drawer second. A drawer that opened with no record
    # is the hole this exists to close; a record with no drawer is untidy.
    record = nosale.find("/api/shifts/drawer/open")
    kick = nosale.find("openTheDrawer()")
    check(0 <= record < kick,
          "and it writes the record before it opens the drawer",
          "the no-sale button opens the drawer before writing the record, so "
          "a refusal leaves a drawer open and nothing written down")

    run = source("labelRun.ts")
    check("export async function openTheDrawer" in run,
          "one function opens the drawer by whichever route this till has",
          "labelRun.ts has no openTheDrawer, so each screen picks a route")
    check("kickDrawer" in run,
          "and the agent's own kick is finally called by something",
          "nothing in labelRun.ts calls kickDrawer, so it still has no "
          "caller anywhere in the front end")

    pos = source("pages/POS.tsx")
    check("NoSale" in pos, "and the button is on the till",
          "POS.tsx does not mount NoSale, so the button exists and is on no "
          "screen")

    for screen, what in (("components/CashUp.tsx", "the count"),
                         ("components/PettyCash.tsx", "a payout")):
        text = source(screen)
        check("openTheDrawer" in text and "drawerIsWired" in text,
              f"and the drawer opens for {what}, where this till can",
              f"{screen} never opens the drawer, so {what} starts with "
              f"somebody fetching a key")


def the_opening_is_recorded() -> None:
    print("\nand every opening carries a name, a time and a reason")
    Base.metadata.create_all(bind=engine)
    db = job_session()
    try:
        with tenancy.unscoped():
            shop = Pharmacy(name="Care Xpress Pharmacy (Pvt) Ltd",
                            trading_name="Care Xpress")
            db.add(shop)
            db.commit()
        tenancy.set_current_pharmacy(shop.id)

        branch = Branch(code="CX-LOB", name="Care Xpress Southerton",
                        city="Harare", is_default=True)
        db.add(branch)
        db.commit()

        rudo = User(username="rmakoni", full_name="Rudo Makoni",
                    password_hash="x", role=MAY, branch_id=branch.id)
        tanaka = User(username="tmoyo", full_name="Tanaka Moyo",
                      password_hash="x", role=MAY, branch_id=branch.id)
        books = User(username="pbooks", full_name="Patience Nyoni",
                     password_hash="x", role=MAY_NOT, branch_id=branch.id)
        db.add_all([rudo, tanaka, books])
        db.commit()

        opened = datetime.utcnow() - timedelta(hours=2)
        hers = Shift(user_id=rudo.id, branch_id=branch.id, till_no="1",
                     run_number=1, opening_float=100.0, status="open",
                     opened_at=opened)
        his = Shift(user_id=tanaka.id, branch_id=branch.id, till_no="2",
                    run_number=1, opening_float=100.0, status="open",
                    opened_at=opened)
        db.add_all([hers, his])
        db.commit()

        said = refused(shifts_router.open_the_drawer,
                       Body(note=""), db=db, user=rudo)
        check("why" in said.lower(),
              "a press with no reason typed is refused, and says why",
              f"an empty note was accepted, or refused with {said!r}")

        said = refused(shifts_router.open_the_drawer,
                       Body(reason="because I felt like it", note=WHY),
                       db=db, user=rudo)
        check(bool(said) and "no_sale" in said,
              "a reason this build does not know is refused rather than "
              "filed as 'other'",
              f"an unknown reason was accepted, or refused with {said!r}")

        # The roles, asked of the service that decides rather than of a list
        # written here, so a later change to the table moves this guard too.
        check(permissions.check(db, rudo, "cash.nosale")["allowed"],
              f"a {MAY} may open the drawer, because the alternative is the "
              f"drawer key",
              f"a {MAY} may not open the drawer, so the key comes out of the "
              f"safe and the drawer stops being locked")
        check(not permissions.check(db, books, "cash.nosale")["allowed"],
              f"and a{'n' if MAY_NOT[0] in 'aeiou' else ''} {MAY_NOT} may "
              f"not: they review a till, they do not stand at one",
              f"a{'n' if MAY_NOT[0] in 'aeiou' else ''} {MAY_NOT} may open a "
              f"drawer, so the register cannot tell reviewing a till from "
              f"working one")

        out = shifts_router.open_the_drawer(Body(note=WHY), db=db, user=rudo)
        check(out["note"] == WHY and rudo.full_name in out["message"],
              "a good press is recorded and says so with the name on it",
              f"the press came back as {out!r}, which does not name who made "
              f"it")

        row = db.query(DrawerOpening).filter(
            DrawerOpening.id == out["id"]).one()
        check(row.shift_id == hers.id and row.branch_id == branch.id
              and row.user_id == rudo.id,
              "and the row belongs to the drawer, the shop and the person",
              f"the row landed on shift {row.shift_id}, branch "
              f"{row.branch_id}, user {row.user_id}")

        print("\nand the cash-up sheet is where a manager reads it")
        hers_sheet = cashup.reconcile(db, hers, {})
        his_sheet = cashup.reconcile(db, his, {})
        check(hers_sheet["no_sale_count"] == 1,
              "her sheet counts her one opening",
              f"her sheet counts {hers_sheet['no_sale_count']} openings, "
              f"not 1")
        check(his_sheet["no_sale_count"] == 0,
              "and his counts none, because it was not his drawer",
              f"his sheet counts {his_sheet['no_sale_count']} of her "
              f"openings, which is somebody else's explanation for his "
              f"variance")
        listed = hers_sheet["no_sale_openings"]
        check(len(listed) == 1 and listed[0]["note"] == WHY
              and listed[0]["by"] == rudo.full_name,
              "and it reads in the words she used, with her name",
              f"the sheet lists {listed!r}")
        # No figure, ever. Nobody records what came out of the drawer, so a
        # number here would be an invention presented as a count.
        check(not any("total" in k or "amount" in k
                      for k in hers_sheet if "no_sale" in k),
              "and it is a count and a list, never an amount nobody wrote "
              "down",
              "the sheet puts a figure against the no-sale openings, which "
              "nobody recorded and nobody can check")

        print("\nand an opening that belongs to no drawer is not lost")
        orphan = DrawerOpening(shift_id=None, branch_id=branch.id,
                               user_id=tanaka.id, reason="no_sale",
                               note="Put the float in before keying the till",
                               created_at=opened + timedelta(minutes=5))
        db.add(orphan)
        db.commit()
        loose = cashup.reconcile(db, hers, {})["no_drawer"]
        check(loose.get("openings") == 1 and loose["any"],
              "it shows on the line for what no count can account for",
              f"the no-drawer line reads {loose!r}, so a drawer opened by "
              f"somebody with no drawer of their own is written and never "
              f"read")

        print("\nand a drawer nobody closed is said out loud")
        stale = Shift(user_id=tanaka.id, branch_id=branch.id, till_no="3",
                      run_number=1, opening_float=500.0, status="open",
                      opened_at=datetime.utcnow() - timedelta(days=39))
        db.add(stale)
        db.commit()
        notice = shifts_router.standing_drawers(db=db)
        ids = {d["id"] for d in notice["drawers"]}
        check(stale.id in ids,
              "a drawer open for thirty-nine days is on the notice",
              "a drawer open since last month is not reported, so a month of "
              "takings reads as one shift and nothing says so")
        check(hers.id not in ids and his.id not in ids,
              "and the two drawers opened two hours ago are not",
              "a drawer opened two hours ago is called stale, which puts a "
              "notice on the screen every day until nobody reads it")
        check(str(round((datetime.utcnow() - stale.opened_at).days))
              in notice["says"] or "39" in notice["says"],
              "and the sentence says how long in days, not in hours",
              f"the notice says {notice['says']!r}, which makes the reader "
              f"do the arithmetic")
    finally:
        db.close()


def main() -> int:
    the_pulse_is_the_agent_s_pulse()
    the_shell_route_opens_it()
    the_agent_opens_it_on_any_cash()
    the_button_exists_and_is_wired()
    the_opening_is_recorded()

    print()
    if failures:
        print("the drawer is not under the software's control:")
        for f in failures:
            print(f"  - {f}")
        return 1
    print(f"{passed} checks: the software opens the drawer, on both routes, "
          f"for any cash, and every opening that is not a sale carries a "
          f"name, a time and a reason")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
