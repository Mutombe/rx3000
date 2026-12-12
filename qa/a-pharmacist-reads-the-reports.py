"""A pharmacist can open the reports and see what the shop spent.

ASKED FOR: "pharmacist should have access to reports as well and
expenses".

WHY IT WAS NOT A ONE-WORD CHANGE. Both sat behind `reports.money` - "See
margin, cost and profit figures" - and so did nine other places,
including the LEDGER and HEAD OFFICE. Adding "pharmacist" to that would
have handed over the group's books to answer a question about the
dispensary, and `reports.money` means something specific that is worth
keeping narrow.

So the two screens that were asked for have a capability of their own.
A pharmacist runs the dispensary: what went out, what is slow, what was
spent keeping the doors open are their questions, and they were
answerable only by asking a manager. The books stay where they were.

NEITHER SCREEN HAD A SERVER-SIDE GATE. `/api/expenses` asks only that
somebody is signed in, and the reports router asks nothing - the
navigation was the whole barrier. Worth writing down, because it means
this change grants no data that was not already reachable by typing the
address, and the fix is in the one place that was doing the work.
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.services import permissions as pm                     # noqa: E402

LAYOUT = "frontend/src/components/Layout.tsx"


def grants(name: str) -> tuple:
    for row in getattr(pm, "CAPABILITIES", ()):
        if row[0] == name:
            return tuple(row[2])
    return ()


def checks() -> list[str]:
    wrong: list[str] = []

    def say(ok: bool, what: str) -> None:
        print(("  OK   " if ok else "   X   ") + what)
        if not ok:
            wrong.append(what)

    read = grants("reports.read")
    money = grants("reports.money")

    say("pharmacist" in read,
        f"a pharmacist may open the reports and the expenses "
        f"(reports.read -> {read})")
    say("pharmacist" not in money,
        f"and the margin, cost and profit capability is unchanged "
        f"(reports.money -> {money})")
    say(set(("admin", "manager", "accountant")) <= set(read),
        "everybody who could before still can")

    layout = (ROOT / LAYOUT).read_text(encoding="utf-8")
    say('{ to: "/reports", label: "Reports", icon: ChartLineUp, '
        'needs: "reports.read" }' in layout,
        "the Reports entry asks for the new one")
    say('icon: Receipt, needs: "reports.read" }' in layout,
        "and so does Expenses")

    # THE LEDGER AND HEAD OFFICE DID NOT COME WITH THEM. This is the whole
    # reason a second capability exists rather than a wider first one.
    for label in ("Ledger", "Head Office"):
        at = layout.find(f'label: "{label}"')
        near = layout[at:at + 240] if at >= 0 else ""
        say(at >= 0 and 'needs: "reports.money"' in near,
            f"{label} is still behind margin, cost and profit")

    return wrong


PLANTS = {
    "widenmoney": ("backend/app/services/permissions.py",
                   '    ("reports.money", "See margin, cost and profit figures",\n'
                   '     ("admin", "manager", "accountant")),',
                   '    ("reports.money", "See margin, cost and profit figures",\n'
                   '     ("admin", "manager", "accountant", "pharmacist")),'),
    "lockthemout": ("backend/app/services/permissions.py",
                    '    ("reports.read", "Open the reports and see what the shop spent",\n'
                    '     ("admin", "manager", "accountant", "pharmacist")),',
                    '    ("reports.read", "Open the reports and see what the shop spent",\n'
                    '     ("admin", "manager", "accountant")),'),
    "ledgertoo": ("frontend/src/components/Layout.tsx",
                  'label: "Ledger"', 'label: "Ledger_"'),
}


def plant(which: str) -> int:
    path, before, after = PLANTS[which]
    target = ROOT / path
    raw = target.read_bytes()
    flat = raw.decode("utf-8").replace("\r\n", "\n")
    if before not in flat:
        print(f"PLANT NOT APPLIED - what \"{which}\" plants against has moved")
        return 1
    target.write_text(flat.replace(before, after, 1), encoding="utf-8",
                      newline="")
    try:
        env = {**os.environ}
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        run = subprocess.run([sys.executable, "-E", str(pathlib.Path(__file__))],
                             capture_output=True, text=True, env=env, cwd=ROOT)
    finally:
        target.write_bytes(raw)
    if run.returncode == 0:
        print(f"PLANT NOT CAUGHT - \"{which}\" changed nothing this measures")
        return 1
    said = [ln for ln in run.stdout.splitlines() if ln.startswith("   X")]
    print(f"plant \"{which}\" caught:")
    print("  " + (said[0].strip() if said else run.stdout[-200:]))
    return 0


def main() -> int:
    if "--plant" in sys.argv:
        at = sys.argv.index("--plant")
        which = sys.argv[at + 1] if len(sys.argv) > at + 1 else ""
        if which not in PLANTS:
            print(f"PLANT NOT KNOWN: {which!r}. One of {list(PLANTS)}")
            return 1
        return plant(which)
    wrong = checks()
    if wrong:
        print(f"\nFAIL the reports are open to the wrong people "
              f"({len(wrong)} wrong)")
        return 1
    print("\nok   a pharmacist reads the reports and the expenses, and "
          "nothing else moved")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
