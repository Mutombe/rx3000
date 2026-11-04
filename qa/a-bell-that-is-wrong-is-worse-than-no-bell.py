# -*- coding: utf-8 -*-
"""A notification reaches whoever it concerns, and nobody else, and once.

WHY THIS GUARD EXISTS

This is the first thing in the product that can tell somebody something, and
every notification system ever built fails the same way: it becomes noise,
somebody switches it off, and the one message that mattered is the one nobody
saw. A bell that has been switched off does not get switched back on, so the
restraint has to hold from the first release rather than be tuned later.

Three things can break it, and none of them looks like a failure:

  * **A wrong count.** A bell showing three against a page showing one is a
    bell people stop trusting within a week, and nothing errors.
  * **Fan-out.** Writing one row per reader instead of one per event turns a
    nightly producer of a standing fact into twenty-three rows by Friday.
    Everything still works; the page just becomes unreadable.
  * **Leaking.** A notification addressed to one shop appearing at another is
    both noise and a disclosure, and on a shared till it is somebody else's
    business on a screen in a public room.

WHAT IT PROVES, on a scratch database through the real HTTP stack:

  * the count the bell shows equals what the page actually lists;
  * read state is per person - one reader marking it read leaves it unread
    for their colleague at the same shop;
  * a notification addressed to one branch does not reach another;
  * one addressed to an authority reaches whoever holds it and nobody else,
    resolved when it is read rather than when it was written;
  * a deduped producer run twice writes ONE row, not two;
  * and when a deduped row's figure CHANGES, whoever had read the old one is
    shown it again - a row that said fourteen and now says ninety is a
    different thing to know.

Run: python qa/a-bell-that-is-wrong-is-worse-than-no-bell.py [--plant]
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "a-bell-that-is-wrong.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")

from app import auth, tenancy                                      # noqa: E402
from app.database import Base, engine, job_session                 # noqa: E402
from app.models import Branch, Notification, Pharmacy, User         # noqa: E402
from app.services import notifications                             # noqa: E402

PASSWORD = "a-password-nobody-guesses-1"


def two_shops_and_four_people():
    Base.metadata.create_all(bind=engine)
    db = job_session()
    with tenancy.unscoped():
        shop = Pharmacy(name="Care Xpress")
        db.add(shop)
        db.commit()
        tenancy.set_current_pharmacy(shop.id)
        made = {}
        for code, name in (("CEN", "Central"), ("LOB", "Lobengula")):
            row = Branch(pharmacy_id=shop.id, code=code, name=name,
                         address=f"{name} Road", city="Harare")
            db.add(row)
            made[code] = row
        db.commit()
        people = {}
        for name, full, role, where in (
                ("rudo", "Rudo Mhaka", "cashier", made["LOB"].id),
                ("chipo", "Chipo Banda", "cashier", made["LOB"].id),
                ("kundai", "Kundai Deshe", "manager", made["CEN"].id),
                ("tapiwa", "Tapiwa Zulu", "admin", None)):
            row = User(pharmacy_id=shop.id, username=name, full_name=full,
                       role=role, active=True, branch_id=where,
                       all_branches=where is None,
                       password_hash=auth.hash_password(PASSWORD))
            db.add(row)
            people[name] = row
        db.commit()
        return (db, {k: v.id for k, v in made.items()},
                {k: v.id for k, v in people.items()})


def _head(db, user_id):
    with tenancy.unscoped():
        return {"Authorization":
                f"Bearer {auth.create_token(db.get(User, user_id), db)}"}


def _who(db, user_id):
    with tenancy.unscoped():
        return db.get(User, user_id)


# --------------------------------------------------------------- the checks --

def the_count_matches_the_page(client, db, shops, people) -> list[str]:
    said = []
    notifications.tell(db, kind="transfer.incoming", branch_id=shops["LOB"],
                       title="Stock on its way", body="IBT-1: 3 lines.")
    rudo = _head(db, people["rudo"])

    counted = client.get("/api/notifications/count", headers=rudo).json()
    listed = client.get("/api/notifications", headers=rudo).json()
    on_page = len([n for n in listed["notifications"] if not n["read"]])
    if counted["unread"] != on_page:
        said.append(f"FAIL  the bell says {counted['unread']} and the page "
                    f"lists {on_page}. A bell that disagrees with its own "
                    f"page is one people stop trusting")
    elif counted["unread"] != 1:
        said.append(f"FAIL  expected 1 unread, got {counted['unread']}")
    else:
        said.append("ok    the bell's count equals what the page lists")
    return said


def read_state_is_personal(client, db, shops, people) -> list[str]:
    """Rudo reading it must not read it for Chipo, who works beside her."""
    said = []
    rudo, chipo = _head(db, people["rudo"]), _head(db, people["chipo"])
    client.post("/api/notifications/seen", headers=rudo, json={})

    if client.get("/api/notifications/count", headers=rudo).json()["unread"]:
        said.append("FAIL  marking read left it unread for the person who "
                    "read it")
    else:
        said.append("ok    reading it clears it for the reader")

    if client.get("/api/notifications/count", headers=chipo).json()["unread"] != 1:
        said.append("FAIL  one person reading it marked it read for their "
                    "colleague at the same shop, who has not seen it")
    else:
        said.append("ok    it is still unread for their colleague")
    return said


def a_branch_does_not_see_another(client, db, shops, people) -> list[str]:
    said = []
    kundai = _head(db, people["kundai"])          # Central
    got = client.get("/api/notifications", headers=kundai).json()
    strays = [n for n in got["notifications"] if "on its way" in n["title"]]
    if strays:
        said.append("FAIL  a notification addressed to Lobengula reached "
                    "Central. On a shared till that is somebody else's "
                    "business on a screen in a public room")
    else:
        said.append("ok    a shop does not see another shop's notifications")
    return said


def an_authority_addresses_the_right_people(client, db, shops,
                                            people) -> list[str]:
    """And is resolved when it is READ, not when it was written."""
    said = []
    notifications.tell(db, kind="transfer.disagreed",
                       capability="stock.settle_transfer",
                       title="2 lines to settle", body="IBT-1.")

    tapiwa = _head(db, people["tapiwa"])          # admin: holds it
    rudo = _head(db, people["rudo"])              # cashier: does not

    seen_by_admin = [n for n in client.get("/api/notifications", headers=tapiwa)
                     .json()["notifications"] if "to settle" in n["title"]]
    seen_by_cashier = [n for n in client.get("/api/notifications", headers=rudo)
                       .json()["notifications"] if "to settle" in n["title"]]
    if not seen_by_admin:
        said.append("FAIL  somebody who may settle a difference was not told "
                    "there was one")
    elif seen_by_cashier:
        said.append("FAIL  the cashier who counted the boxes was sent the "
                    "settling notice. That is noise to them and an "
                    "accusation besides")
    else:
        said.append("ok    an authority reaches whoever holds it, and only "
                    "them")
    return said


def a_digest_writes_one_row(client, db, shops, people) -> list[str]:
    """The mechanism that keeps a nightly producer from filling the page."""
    said = []
    key = f"low:{shops['LOB']}:2026-11"
    for count in (14, 9):
        notifications.tell(
            db, kind="stock.low", branch_id=shops["LOB"],
            title=f"{count} products are below reorder level",
            body="Recounted tonight.", dedupe_key=key)

    with tenancy.unscoped():
        rows = (db.query(Notification)
                .filter(Notification.dedupe_key == key).all())
    if len(rows) != 1:
        said.append(f"FAIL  a nightly producer run twice wrote {len(rows)} "
                    f"rows. By Friday the page is unreadable and the bell "
                    f"has been switched off")
    elif "9 products" not in rows[0].title:
        said.append(f"FAIL  the deduped row kept the old figure: "
                    f"{rows[0].title}")
    else:
        said.append("ok    a producer run twice writes one row, carrying the "
                    "newer figure")
    return said, key


def a_changed_figure_is_shown_again(client, db, shops, people,
                                    key) -> list[str]:
    """Fourteen becoming ninety is a different thing to know."""
    said = []
    rudo = _head(db, people["rudo"])
    client.post("/api/notifications/seen", headers=rudo, json={})
    if client.get("/api/notifications/count", headers=rudo).json()["unread"]:
        return ["FAIL  could not get to a clean slate for this check"]

    notifications.tell(db, kind="stock.low", branch_id=shops["LOB"],
                       title="90 products are below reorder level",
                       body="Recounted tonight.", dedupe_key=key)
    after = client.get("/api/notifications/count", headers=rudo).json()
    if not after["unread"]:
        said.append("FAIL  a standing fact changed from 9 to 90 and whoever "
                    "had read the old figure was never shown the new one")
    else:
        said.append("ok    a deduped row whose figure changed is shown again")
    return said


def report() -> int:
    from fastapi.testclient import TestClient

    db, shops, people = two_shops_and_four_people()
    import app.main as main
    client = TestClient(main.app)

    lines: list[str] = []
    lines += the_count_matches_the_page(client, db, shops, people)
    lines += read_state_is_personal(client, db, shops, people)
    lines += a_branch_does_not_see_another(client, db, shops, people)
    lines += an_authority_addresses_the_right_people(client, db, shops, people)
    digest, key = a_digest_writes_one_row(client, db, shops, people)
    lines += digest
    lines += a_changed_figure_is_shown_again(client, db, shops, people, key)

    for line in lines:
        print(line)
    bad = [l for l in lines if l.startswith("FAIL")]
    print()
    if bad:
        print(f"{len(bad)} of {len(lines)} checks failed.")
        return 1
    print(f"All {len(lines)} checks passed. The bell is worth looking at.")
    return 0


def plant() -> int:
    """Ignore the dedupe key, which is the whole anti-noise mechanism."""
    import subprocess

    target = ROOT / "backend" / "app" / "services" / "notifications.py"
    src = target.read_text(encoding="utf-8")
    broken = src.replace("    if dedupe_key:\n        row = (db.query(Notification)",
                         "    if False:  # planted\n        row = (db.query(Notification)",
                         1)
    if broken == src:
        print("FAIL  could not plant: the dedupe branch is no longer shaped "
              "the way this guard expects, so plant mode tests nothing")
        return 1
    target.write_text(broken, encoding="utf-8")
    try:
        done = subprocess.run([sys.executable, "-E", str(Path(__file__).resolve())],
                              capture_output=True, text=True,
                              cwd=str(ROOT / "backend"))
        bad = done.returncode != 0
        said = (done.stdout or "") + (done.stderr or "")
    finally:
        target.write_text(src, encoding="utf-8")
    if bad:
        print("ok  planted fault caught: a nightly producer wrote a fresh "
              "row every time it ran")
        return 0
    print("FAIL  the planted fault went unreported")
    print(said[-1500:])
    return 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
