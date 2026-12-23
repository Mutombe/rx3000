"""The demonstration tenant's sign-ins, on RX5000 letterhead.

Reads `backend/demo-tenant-logins.txt` rather than carrying the passwords
in source. That file is gitignored; this script is not, and a credential
committed to a repository is a credential published to everyone who ever
clones it.

    python -E build_demo_credentials.py
"""
import io
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT / "docs" / "onboarding"))

import build_pack                                             # noqa: E402

SOURCE = ROOT / "backend" / "demo-tenant-logins.txt"
OUT = pathlib.Path(r"C:\Users\PC\Downloads") / "RX5000 - Demonstration tenant sign-ins.pdf"

#: The shops the demonstration tenant trades in, and what each is for.
BRANCHES = [
    ["Branch", "Code", "What it is for"],
    ["Head Office", "HQ", "Oversight only. Holds no stock and takes no money."],
    ["Harare CBD", "CBD", "The busiest shop, and where the pharmacist is placed."],
    ["Avondale", "AVN", "A second Harare shop, for branch comparisons."],
    ["Bulawayo", "BYO", "Shows a group trading across cities."],
    ["Mutare", "MUT", "A smaller shop, for the quieter end of a report."],
    ["Gweru", "GWE", "The smallest, so a league table has a bottom."],
]


def read_logins() -> list[list[str]]:
    """The sign-ins, lifted out of the text file the build wrote."""
    if not SOURCE.exists():
        raise SystemExit(f"No such file: {SOURCE}\n"
                         f"It is gitignored, so a fresh clone will not have "
                         f"it. Rebuild the tenant or restore it from your "
                         f"password manager.")
    rows = [["Role", "Username", "Password", "Can see"]]
    for line in io.open(SOURCE, encoding="utf-8", newline=""):
        bits = re.split(r"\s{2,}", line.strip())
        if len(bits) == 4 and bits[0] in ("admin", "pharmacist", "cashier"):
            rows.append(bits)
    if len(rows) == 1:
        raise SystemExit(f"No sign-ins found in {SOURCE}")
    return rows


def main() -> int:
    logins = read_logins()
    blocks = [
        ("warn", "These sign-ins reach a live tenant on the production "
                 "system. It holds invented patients and invented trade and "
                 "no real person's records, but it is the same database as "
                 "every pharmacy on the platform. Treat this page as you "
                 "would any other password."),
        ("h2", "1. What this tenant is"),
        ("p", "RX5000 Pharmacies Inc is a demonstration pharmacy: six "
              "branches, a year of invented trade, and stock on the shelves "
              "of all five shops that sell. It exists so that a prospect can "
              "be shown the product working against real-looking figures "
              "without anybody touching a customer's data."),
        ("h2", "2. The sign-ins"),
        ("table", logins),
        ("p", "The administrator sees every branch. The pharmacist is placed "
              "at Harare CBD and sees that shop alone, which is what makes "
              "branch separation worth demonstrating: sign in as each in "
              "turn and the same screen answers differently."),
        ("h2", "3. The branches"),
        ("table", BRANCHES),
        ("h2", "4. What it will not show"),
        ("p", "The tenant has no dispensing history, so the dispensary's "
              "history screens are empty and the reports that read from them "
              "will say so rather than show a figure. Trade, stock, branches "
              "and the books are all populated."),
        ("note", "Change these passwords before the tenant is shown to "
                 "anyone outside the business, and change them again "
                 "afterwards. A demonstration sign-in that has been read "
                 "aloud in a meeting is a sign-in everybody in that meeting "
                 "has."),
    ]
    build_pack.build(
        OUT, number="", title="Demonstration tenant sign-ins",
        kind="INTERNAL", blocks=blocks,
        subtitle="RX5000 Pharmacies Inc - the demonstration pharmacy",
        footer="RX5000 - demonstration tenant sign-ins")
    print(f"  written: {OUT}")
    print(f"  {len(logins) - 1} sign-in(s), {OUT.stat().st_size // 1024} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
