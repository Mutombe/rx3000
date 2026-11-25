"""A till operator can read the credit accounts and cannot open one.

WHY THIS IS THE ONE TO GUARD

Asked for from the counter: "till operators should hhave access to the
creditor accounts page please". The page was gated on `reports.money`, which
is admin, manager and accountant only - so the one person who is actually
handed a cheque against a hospital's account, at a till, could not see the
accounts at all. It now opens on `account.charge`, which a cashier holds.

WIDENING A GATE IS THE KIND OF CHANGE THAT TAKES SOMETHING WITH IT, which is
why this exists. On that screen, besides reading, are Open an account, Edit,
Close and Reopen - and those commit the pharmacy to credit it may never get
back. They are `account.open`, which a cashier does not hold and must not.

The server has always refused: `_guard(db, user, "account.open")` sits on all
four endpoints. Until the page was opened up, nobody without the capability
could see the buttons, so nothing had to hide them - and a button whose only
possible outcome is a 403 is worse than no button, because the cashier
concludes the system is broken rather than that the answer is no.

So three things are held together here, and each is useless alone:

  1. a cashier HOLDS the capability the page is now gated on;
  2. a cashier does NOT hold the one the four write endpoints demand, and
     every one of them still demands it;
  3. the screen hides those four controls from whoever lacks it - and the
     account's own page hides taking a payment from whoever lacks
     `account.collect`, which is a third and separate question.

Run:  python -E qa/a-till-operator-reads-the-accounts.py
      python -E qa/a-till-operator-reads-the-accounts.py --plant
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

SCRATCH = Path(tempfile.gettempdir()) / "rx-account-gate-guard.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"

NAV = ROOT / "frontend" / "src" / "components" / "Layout.tsx"
LIST = ROOT / "frontend" / "src" / "pages" / "CreditAccounts.tsx"
PAGE = ROOT / "frontend" / "src" / "pages" / "CreditAccountDetail.tsx"
ROUTER = ROOT / "backend" / "app" / "routers" / "accounts_router.py"

#: The endpoints that commit the pharmacy to somebody's credit, by the name
#: each is defined under. Every one must ask for `account.open`.
COMMITS = ("def open_account", "def edit_account", "def close_account",
           "def reopen_account")


def what_the_nav_asks() -> list[str]:
    """The capabilities the sidebar accepts for the credit accounts link.

    Read out of the nav rather than hard-coded, because the whole question
    is whether the gate on the screen and the capability a cashier holds are
    the same fact.
    """
    src = NAV.read_text(encoding="utf-8")
    at = src.find('to: "/credit-accounts"')
    if at < 0:
        return []
    chunk = src[at:at + 400]
    shut = chunk.find("},")
    return re.findall(r'"([a-z_]+\.[a-z_]+)"', chunk[:shut if shut > 0 else None])


def whether(role: str, capability: str) -> bool:
    """May somebody in this role do this, asked of the real decision.

    Driven through `permissions.check` rather than read off the table: a
    capability can be granted, time-boxed or capped per user, and a guard
    that reads the literal tuple would agree with a table that the decision
    function no longer honours. See `a-guard-on-a-proxy-is-not-a-guard`.
    """
    from app import auth, models, tenancy
    from app.database import Base, engine, job_session
    from app.services import permissions

    Base.metadata.create_all(bind=engine)
    with tenancy.unscoped():
        with job_session() as db:
            shop = (db.query(models.Pharmacy).first()
                    or models.Pharmacy(name="Guard Pharmacy", active=True))
            if shop.id is None:
                db.add(shop)
                db.flush()
            tenancy.set_current_pharmacy(shop.id)
            user = (db.query(models.User)
                    .filter(models.User.username == f"guard-{role}")
                    .one_or_none())
            if user is None:
                user = models.User(
                    username=f"guard-{role}", full_name=f"Guard {role}",
                    role=role, pharmacy_id=shop.id, active=True,
                    password_hash=auth.hash_password("guard-gate-5512"))
                db.add(user)
                db.flush()
                db.commit()
            return bool(permissions.check(db, user, capability)["allowed"])


def faults() -> list[str]:
    bad: list[str] = []

    # ------------------------------------------------------------------
    # 1. A CASHIER CAN GET IN.
    # ------------------------------------------------------------------
    asks = what_the_nav_asks()
    if not asks:
        bad.append("the credit accounts link is gone from the sidebar, or no "
                   "longer names a capability, so this guard cannot say who "
                   "may reach the screen")
    elif not any(whether("cashier", cap) for cap in asks):
        bad.append(f"the credit accounts link asks for {asks}, none of which "
                   "a cashier holds - the one person who is handed a cheque "
                   "against a hospital's account cannot see the accounts")

    # ------------------------------------------------------------------
    # 2. AND CANNOT COMMIT THE PHARMACY TO ANYBODY'S CREDIT.
    # ------------------------------------------------------------------
    if whether("cashier", "account.open"):
        bad.append("a cashier may open, edit and close credit accounts, so "
                   "whoever can bill a hospital can also invent one")
    if not whether("manager", "account.open"):
        bad.append("a manager may not open a credit account, so nobody can - "
                   "this guard is measuring the wrong capability")
    # Taking the money IS a cashier's act, and a third question again.
    if not whether("cashier", "account.collect"):
        bad.append("a cashier may not take a payment against an account, "
                   "which is the thing they are standing at a till to do")

    router = ROUTER.read_text(encoding="utf-8")
    for name in COMMITS:
        at = router.find(name)
        if at < 0:
            bad.append(f"`{name}` is gone from the accounts router, so this "
                       "guard can no longer say what guards it")
            continue
        body = router[at:at + 700]
        if '_guard(db, user, "account.open")' not in body:
            bad.append(f"`{name}` no longer asks for `account.open`. The "
                       "screen is open to till operators now, so this is the "
                       "only thing standing between a cashier and a credit "
                       "account they opened for themselves")

    # ------------------------------------------------------------------
    # 3. AND IS NOT SHOWN BUTTONS THAT CAN ONLY 403.
    # ------------------------------------------------------------------
    screen = LIST.read_text(encoding="utf-8")
    if 'session.can("account.open")' not in screen:
        bad.append("the accounts list never asks whether this person may "
                   "open an account, so a cashier is shown Open an account, "
                   "Edit and Close - and a button whose only outcome is a "
                   "403 reads as a broken system rather than as a no")
    for control, what in (("openForm(null)", "Open an account"),
                          ("openForm(a)", "Edit"),
                          ("close(a)", "Close"),
                          ("reopen(a)", "Reopen")):
        at = screen.find(control)
        if at < 0:
            bad.append(f"{what} is gone from the accounts list")
            continue
        # The gate must be the nearest condition in front of the control,
        # not somewhere else in a 900-line file.
        if "mayOpen" not in screen[max(0, at - 320):at]:
            bad.append(f"{what} is drawn without checking `mayOpen`, so a "
                       "till operator is offered it")

    page = PAGE.read_text(encoding="utf-8") if PAGE.exists() else ""
    if not page:
        bad.append("`CreditAccountDetail.tsx` is gone, so an account has no "
                   "page of its own and the credit history has nowhere to be")
    else:
        if 'session.can("account.collect")' not in page:
            bad.append("the account's own page does not ask whether this "
                       "person may take a payment, so Take a payment is "
                       "offered to whoever opens it")
        at = page.find("setCollecting(true)")
        if at >= 0 and "mayCollect" not in page[max(0, at - 400):at]:
            bad.append("Take a payment is drawn without checking "
                       "`mayCollect`")
        # Editing the account is the list's form, reached by address. It is
        # still `account.open`, and must still be hidden.
        at = page.find("credit-accounts?edit=")
        if at >= 0 and "mayOpen" not in page[max(0, at - 400):at]:
            bad.append("the account's own page offers Edit without checking "
                       "`account.open`, so a cashier is sent to a form that "
                       "will refuse to save")
    return bad


def report() -> int:
    bad = faults()
    if not bad:
        print("ok  a cashier may reach the credit accounts and take money "
              "against one, may not open, edit or close one, the four "
              "endpoints that commit the pharmacy still demand "
              "`account.open`, and neither screen offers a control its "
              "reader cannot use")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) about who may read the accounts\n")
    for line in dict.fromkeys(bad):
        print("  " + line)
    return 1


#: file, what the fault would be, text to replace, what to put instead.
PLANTS = [
    (
        NAV,
        "the page gated back on `reports.money`, which no cashier holds",
        '''        needs: "account.charge" },''',
        '''        needs: "reports.money" },''',
    ),
    (
        ROUTER,
        "`account.open` taken off opening an account, which is the only "
        "thing standing between a cashier and an account they opened "
        "themselves",
        '''    """Open an account, which is a decision to carry somebody's credit."""
    _guard(db, user, "account.open")''',
        '''    """Open an account, which is a decision to carry somebody's credit."""''',
    ),
    (
        LIST,
        "the list showing Open an account to everybody, so a cashier "
        "presses it and reads a 403 as a broken system",
        """        take={mayOpen ? (""",
        """        take={true ? (""",
    ),
    (
        ROOT / "backend" / "app" / "services" / "permissions.py",
        "a cashier granted `account.open`, so whoever can bill a hospital "
        "can invent one",
        '''    ("account.open", "Open a credit account, set its limit, close it",
     ("admin", "manager")),''',
        '''    ("account.open", "Open a credit account, set its limit, close it",
     ("admin", "manager", "cashier")),''',
    ),
]


def plant() -> int:
    worst = 0
    for target, called, anchor, instead in PLANTS:
        src = target.read_text(encoding="utf-8", newline="")
        # THE FILE'S OWN LINE ENDING, NOT THIS SOURCE FILE'S. The checkout is
        # CRLF and these anchors span lines, so an anchor written with "\\n"
        # matches nothing and the plant reports "appears 0 times" - which
        # reads as a stale anchor and is actually a guard that never ran.
        nl = "\r\n" if "\r\n" in src else "\n"
        anchor = anchor.replace("\n", nl)
        instead = instead.replace("\n", nl)
        if src.count(anchor) != 1:
            print(f"FAIL  could not plant {called[:48]}...: the code it "
                  f"replaces appears {src.count(anchor)} times in "
                  f"{target.name}, not once")
            worst = 1
            continue
        target.write_text(src.replace(anchor, instead, 1), encoding="utf-8",
                          newline="")
        try:
            # A fresh process with bytecode off - see
            # `a-plant-needs-a-fresh-process`, `a-plant-must-not-write-bytecode`.
            done = subprocess.run(
                [sys.executable, "-E", str(Path(__file__).resolve())],
                capture_output=True, text=True, cwd=str(ROOT / "backend"),
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
            caught = done.returncode != 0
            said = done.stdout or done.stderr or ""
        finally:
            target.write_text(src, encoding="utf-8", newline="")
        if caught:
            told = said.split("FAIL")[-1].strip().splitlines()
            print(f"ok  planted fault caught - {called}:")
            print("      " + (told[-1].strip()[:150] if told else "reported"))
        else:
            print(f"FAIL  planted {called} and nothing was reported")
            print(said[-1200:])
            worst = 1
    return worst


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
