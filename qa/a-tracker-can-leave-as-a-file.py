# -*- coding: utf-8 -*-
"""Every tracker on the hub exports, and the file says what the screen said.

WHY

Four screens measured this pharmacy and three of them had no export at all,
so the figures that go in front of a board, a bank or an accountant were being
retyped out of a screen once a month. That is not a missing convenience: a
figure retyped is a figure that can be retyped wrong, and the spreadsheet then
outlives the screen it disagrees with.

The hub puts the export beside the way in on every card. This holds the two
things that have to be true for that to be worth anything.

WHAT THIS CHECKS

  1. EVERY DATASET THE HUB OFFERS ACTUALLY EXISTS, in all three formats, and
     comes back as a file rather than as an error page. Read off the hub's own
     source, so a card added later without an export is caught here rather
     than by whoever presses it.

  2. THE FILE AGREES WITH THE SCREEN. The dispensary's month is summed out of
     the exported rows and checked against the figure the page draws at the
     top of itself. A file that answers a different question from the screen
     it was taken from is worse than no file - nobody checks it, because they
     have no reason to think it needs checking.

  3. EVERY DATASET SAYS WHAT IT IS. A spreadsheet is emailed, printed and
     argued about a month later, and "which branch is this, and when" is the
     first question. The catalogue entry is what answers it, on the file.

Run:  python -E qa/a-tracker-can-leave-as-a-file.py
      python -E qa/a-tracker-can-leave-as-a-file.py --plant
"""
from __future__ import annotations

import csv
import io as _io
import os
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

HUB = ROOT / "frontend" / "src" / "pages" / "Performance.tsx"

bad: list[str] = []
good: list[str] = []


def says(ok: bool, said: str, otherwise: str = "") -> None:
    (good if ok else bad).append(said if ok else (otherwise or said))


def rows_of(text: str) -> list[dict]:
    """The rows of an exported CSV, past the provenance header."""
    body = [ln for ln in text.splitlines() if not ln.startswith("#")]
    return list(csv.DictReader(_io.StringIO("\n".join(body))))


def run() -> int:
    from fastapi.testclient import TestClient

    from app import auth, tenancy
    from app.database import SessionLocal
    from app.main import app
    from app.models import Sale, User
    from app.services import dataset_doc

    # ---- which datasets the hub offers, read off the hub ------------------
    source = HUB.read_text(encoding="utf-8")
    offered = sorted(set(re.findall(r'dataset="([a-z-]+)"', source)))
    says(bool(offered),
         f"the hub offers {len(offered)} tracker(s) as files: "
         + ", ".join(offered),
         "no `dataset=` appears in Performance.tsx at all, so either the hub "
         "has no exports on it or it is not written the way this reads it")
    if not offered:
        return report()

    # ---- each one is in the catalogue, so the file says what it is --------
    for name in offered:
        entry = dataset_doc.CATALOGUE.get(name)
        says(bool(entry and entry[0] and entry[1]),
             f"`{name}` says what it is on the file: {entry[0]!r}"
             if entry else "",
             f"`{name}` is offered on the hub and is not in the export "
             f"catalogue, so the file it writes carries the slug and no "
             f"sentence. See CATALOGUE in services/dataset_doc.py")

    # ---- and each one actually produces a file ----------------------------
    with tenancy.unscoped():
        with SessionLocal() as db:
            # The pharmacy that has traded, because an export of nothing
            # proves nothing about an export.
            busiest = (db.query(Sale.pharmacy_id)
                         .filter(Sale.status != "void").all())
            import collections
            shop = (collections.Counter(p for (p,) in busiest).most_common(1)
                    or [(None, 0)])[0][0]
            who = (db.query(User)
                     .filter(User.pharmacy_id == shop,
                             User.role.in_(("admin", "manager", "pharmacist")),
                             User.active.is_(True)).first())
            if who is None:
                says(False, "", "no admin, manager or pharmacist in the "
                                "database to export as")
                return report()
            token = auth.create_token(who, db)
            # The month this pharmacy last traded in, so the figures are real.
            from sqlalchemy import text as sql
            month = db.execute(sql(
                "SELECT substr(created_at,1,7) m FROM sales "
                "WHERE pharmacy_id = :p AND status != 'void' "
                "GROUP BY m ORDER BY sum(total) DESC LIMIT 1"),
                {"p": shop}).scalar()

    client = TestClient(app, raise_server_exceptions=False)
    head = {"Authorization": f"Bearer {token}"}
    WINDOW = {"month": month, "days": "90"}

    for name in offered:
        params = "&".join(f"{k}={v}" for k, v in WINDOW.items() if v)
        for fmt in ("csv", "xlsx", "pdf"):
            r = client.get(f"/api/export/{name}?{params}&format={fmt}",
                           headers=head)
            ok = r.status_code == 200 and len(r.content) > 200
            disp = r.headers.get("content-disposition", "")
            says(ok,
                 f"`{name}` exports as {fmt} "
                 f"({len(r.content) / 1024:.1f}kB)",
                 f"`{name}` as {fmt} answered {r.status_code} with "
                 f"{len(r.content)} bytes: {r.text[:160]}")
            if ok and fmt == "csv":
                says("filename=" in disp and name not in disp,
                     f"and the file is named in words, not by its slug",
                     f"`{name}` came back as {disp[:120]!r}, which is the "
                     f"internal slug. A folder of forty of these is "
                     f"indistinguishable without opening every one")

    # ---- the file and the screen are the same figures ---------------------
    screen = client.get(f"/api/reports/dispensary-performance?month={month}",
                        headers=head)
    if screen.status_code != 200:
        says(False, "", f"the dispensary's own screen answered "
                        f"{screen.status_code}, so the file cannot be checked "
                        f"against it")
        return report()
    mtd = (screen.json().get("mtd") or {})
    f = client.get(f"/api/export/dispensary-day?month={month}&format=csv",
                   headers=head)
    rows = rows_of(f.text)
    took = round(sum(float(r["turnover"] or 0) for r in rows), 2)
    scripts = sum(int(r["scripts"] or 0) for r in rows)
    says(abs(took - float(mtd.get("turnover") or 0)) < 0.05,
         f"the exported days sum to what the screen says the month took "
         f"({took})",
         f"the screen says this month took {mtd.get('turnover')} and the "
         f"exported days sum to {took}. The file and the screen must be one "
         f"query, or somebody reconciles them for an afternoon")
    says(scripts == int(mtd.get("scripts") or 0),
         f"and to the same {scripts} script(s)",
         f"the screen counts {mtd.get('scripts')} scripts this month and the "
         f"file counts {scripts}")

    # The dispenser table too, which is the one on Fungi's list by name.
    on_screen = screen.json().get("dispensers") or []
    g = client.get(
        f"/api/export/script-by-dispenser?month={month}&format=csv",
        headers=head)
    in_file = rows_of(g.text)
    says(len(in_file) == len(on_screen),
         f"scripts by dispenser: {len(in_file)} row(s) in the file, the same "
         f"as the screen",
         f"the screen lists {len(on_screen)} dispenser(s) and the file has "
         f"{len(in_file)}")
    if on_screen and in_file:
        says(sorted((r["name"], r["scripts"]) for r in on_screen)
             == sorted((r["dispenser"], int(r["scripts"])) for r in in_file),
             "and every dispenser's count is the same in both",
             "a dispenser's script count differs between the screen and the "
             "file, which is the worst shape this fault can take: both look "
             "right on their own")

    return report()


def report() -> int:
    for line in good:
        print(f"  ok   {line}")
    if bad:
        print(f"\nFAIL  {len(bad)} fault(s)\n")
        for line in bad:
            print("  " + line)
        return 1
    print("\nevery tracker on the hub leaves as a file, and the file says "
          "what the screen said")
    return 0


PLANTS = [
    ("an export that answers a different month from the screen",
     "backend/app/routers/dispensing_extras_router.py",
     '        start, through = perf._month_bounds(month or "")',
     '        start, through = perf._month_bounds("")',
     "exported days sum to"),
    ("a tracker on the hub with no catalogue entry behind it",
     "backend/app/services/dataset_doc.py",
     '    "script-by-dispenser": (\n        "Scripts by dispenser",',
     '    "script-by-dispenser-x": (\n        "Scripts by dispenser",',
     "is offered on the hub and is not in the export catalogue"),
]


def plant() -> int:
    """Each fault put back in a process that has not already read the file."""
    import subprocess

    ok = True
    for said, rel, find, replace, expect in PLANTS:
        path = ROOT / rel
        was = path.read_text(encoding="utf-8")
        caught, why = False, ""
        try:
            if was.count(find) != 1:
                why = f"could not find the line to break in {rel}"
            else:
                with open(path, "w", encoding="utf-8", newline="\r\n") as fh:
                    fh.write(was.replace(find, replace, 1))
                out = subprocess.run(
                    [sys.executable, "-E", str(Path(__file__).resolve())],
                    cwd=str(ROOT), capture_output=True, text=True)
                caught = out.returncode != 0 and expect in (out.stdout or "")
                if not caught:
                    why = (out.stdout or out.stderr or "").strip()[-260:]
        finally:
            with open(path, "w", encoding="utf-8", newline="\r\n") as fh:
                fh.write(was)
        print(f"  ok   {said} is caught" if caught
              else f"  FAIL {said} was put back and nothing noticed. {why}")
        ok = ok and caught
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else run())
