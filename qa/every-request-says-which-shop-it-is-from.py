# -*- coding: utf-8 -*-
"""Every request that leaves the client says which shop it came from.

WHAT WENT WRONG

Reported from Chinamano: "when I export and print the files here they always
come out using the Central Avenue Branch - shouldn't everything be branch
scoped?" Three controls on the Cash Office were circled: Cash-up slip, Export,
and Reports.

The branch picker puts the chosen shop in `sessionStorage` and `api.ts` sends
it as `X-Branch` on every request. The server intersects it with what the
token allows and `pharmacy_identity.branch_in_force` reads it back, so a
document printed while standing in one shop carries that shop's name, address
and telephone number. Where no single shop is in force it falls back to the
business's own details, which is the right answer for an area manager.

`request()` sent the header. `blob()` did not - and `blob()` is what every
export, every downloaded report and every PDF goes through. It built its own
header object carrying the Authorization and nothing else, and `prefetch()`
did the same. So the picker worked on every screen in the product and stopped
at the moment somebody pressed Export.

AND THE FALLBACK HID IT. This group's `pharmacies` row holds "57 Central
Avenue, Whitecroft Building" - the same street and the same telephone number
as its Central Avenue branch - so "the business's details" and "Central
Avenue's details" are the same words. A document that had quietly lost its
branch did not look unscoped. It looked like the wrong shop.

The comment above `X-Branch` had already predicted it: "a branch that applies
to the dashboard but not to the report opened from it gives two different
answers and explains neither." It was right, and it happened anyway, because
there were two copies of the header list and only one of them was maintained.
There is one now - `sessionHeaders()` - and this guard is here to keep it that
way.

WHAT IS CHECKED

  one list        every `fetch(` in api.ts takes its headers from
                  `sessionHeaders()`. A call that hand-rolls `Authorization`
                  is the exact shape of the bug and is refused.
  it carries      `sessionHeaders` sends X-Branch, X-Actor and X-Terminal,
                  not just the token.
  the server      honours `x-branch` when deciding whose letterhead to print,
                  asked by calling it rather than by reading it.

Run: python qa/every-request-says-which-shop-it-is-from.py [--plant]
"""
from __future__ import annotations

import atexit
import os
import pathlib
import re
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
API = ROOT / "frontend" / "src" / "api.ts"

sys.path.insert(0, str(ROOT / "backend"))

SCRATCH = (pathlib.Path(tempfile.gettempdir())
           / f"which-shop-{os.getpid()}.sqlite")
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")


def _sweep_up() -> None:
    try:
        SCRATCH.unlink(missing_ok=True)
    except OSError:
        pass


atexit.register(_sweep_up)


def the_client() -> list[str]:
    """No call out of api.ts builds its own header list."""
    out: list[str] = []
    source = API.open(encoding="utf-8", newline="").read()

    builder = source.find("function sessionHeaders")
    if builder < 0:
        return ["api.ts has no sessionHeaders(): the one place every request's "
                "headers come from has gone, so each caller is deciding for "
                "itself again"]
    body = source[builder:builder + 2000]
    for header in ("X-Branch", "X-Actor", "X-Terminal", "Authorization"):
        if header not in body:
            out.append(f"sessionHeaders() no longer sends {header}, so no "
                       f"request out of this client carries it")

    #: THE ONE CALL THAT MAY NOT USE IT, named rather than pattern-matched.
    #:
    #: `takeTheShopSession` is how a terminal gets a session in the first
    #: place. It cannot go through `request`, and says so: "a 401 inside the
    #: 401 handler is a loop". It holds no token and is scoped to nothing,
    #: so there is no branch for it to name. Allowed BY NAME and not by
    #: loosening the rule, so the next bare fetch is still caught.
    ALLOWED = ("takeTheShopSession",)

    #: EVERY fetch, not the ones that look like they need it. The bug was in
    #: the one nobody thought of. The window is generous because the headers
    #: object carries comments between the brace and the spread.
    for match in re.finditer(r"fetch\(", source):
        at = match.start()
        if builder <= at < builder + 2000:
            continue
        window = source[at:at + 1200]
        if "headers" not in window:
            continue
        if "sessionHeaders()" in window or "sessionHeaders(stepUp)" in window:
            continue
        before = source[:at]
        owner = re.findall(r"function\s+(\w+)", before)
        if owner and owner[-1] in ALLOWED:
            continue
        line = before.count("\n") + 1
        snippet = window.split("\n")[1][:70].strip()
        out.append(
            f"api.ts line {line} calls fetch with headers it built itself "
            f"({snippet!r}). That is how Export lost its branch: a second "
            f"copy of the header list, kept by nobody")
    return out


def the_server() -> list[str]:
    """The server really does change the letterhead when told the shop."""
    from app import branch_scope, models, tenancy
    from app.database import Base, SessionLocal, engine
    from app.services import pharmacy_identity

    Base.metadata.create_all(engine)
    out: list[str] = []
    with tenancy.unscoped(), branch_scope.every_branch():
        db = SessionLocal()
        tenancy.stamp(db)
        branch_scope.stamp(db)
        shop = models.Pharmacy(name="Guard Group",
                               address="1 Head Office Road", city="Harare")
        db.add(shop)
        db.flush()
        near = models.Branch(name="Guard Chinamano", code="G-CHI",
                             pharmacy_id=shop.id, address="52 Chinamano Ave",
                             city="Harare")
        far = models.Branch(name="Guard Central", code="G-CEN",
                            pharmacy_id=shop.id, address="57 Central Avenue",
                            city="Harare")
        db.add_all([near, far])
        db.commit()
        gid, near_id = shop.id, near.id
        db.close()

    token = tenancy.set_current_pharmacy(gid)
    try:
        db = SessionLocal()
        tenancy.stamp(db)
        #: STANDING IN ONE SHOP - exactly the scope `X-Branch: 6` installs.
        #: Set the same way the tenancy middleware sets it, so this is the
        #: real path and not a near neighbour of it.
        held = branch_scope.set_visible_branches(frozenset({near_id}))
        try:
            got = pharmacy_identity.of(db)
            if got.get("address") != "52 Chinamano Ave":
                out.append(
                    f"standing in Chinamano, a document is headed "
                    f"{got.get('address')!r} rather than that shop's own "
                    f"address - the header reached the server and changed "
                    f"nothing")
        finally:
            branch_scope.reset_visible_branches(held)
        #: SEEING EVERYTHING - the group's details, which is right.
        with branch_scope.every_branch():
            got = pharmacy_identity.of(db)
            if got.get("address") != "1 Head Office Road":
                out.append(
                    f"seeing the whole group, a document is headed "
                    f"{got.get('address')!r} rather than the business's own "
                    f"address")
        db.close()
    finally:
        tenancy.reset_current_pharmacy(token)
    return out


def faults() -> list[str]:
    return the_client() + the_server()


PLANTS = [
    (API,
     "    const res = await fetch(BASE + path, { headers: sessionHeaders() });",
     "    const res = await fetch(BASE + path, {\n"
     "      headers: token ? { Authorization: `Bearer ${token}` } : {},\n"
     "    });",
     "the download path goes back to building its own headers",
     "built itself"),
    (API,
     '      ...(viewingBranch() ? { "X-Branch": viewingBranch() } : {}),',
     "",
     "the branch header is dropped from the one builder",
     "no longer sends X-Branch"),
]


def plant() -> int:
    bad = 0
    for path, find, hurt_with, label, must_say in PLANTS:
        original = path.open(encoding="utf-8", newline="").read()
        needle, hurt = find, hurt_with
        if needle not in original and "\r\n" in original:
            needle = needle.replace("\n", "\r\n")
            hurt = hurt.replace("\n", "\r\n")
        if needle not in original:
            print(f"  CANNOT PLANT {label}: the source has moved on")
            bad += 1
            continue
        try:
            path.open("w", encoding="utf-8", newline="").write(
                original.replace(needle, hurt, 1))
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            env.pop("DATABASE_URL", None)
            done = subprocess.run([sys.executable, "-E", str(pathlib.Path(__file__))],
                                  capture_output=True, text=True, env=env)
            said = done.stdout + done.stderr
            if done.returncode == 0:
                print(f"  MISSED  {label}")
                bad += 1
            elif must_say not in said:
                print(f"  CAUGHT BUT SAID THE WRONG THING  {label}")
                print("    " + said.strip().replace("\n", "\n    ")[:600])
                bad += 1
            else:
                print(f"  seen    {label}")
        finally:
            path.open("w", encoding="utf-8", newline="").write(original)
    return bad


if __name__ == "__main__":
    if "--plant" in sys.argv:
        print("planting the mistakes this guard exists to catch:")
        missed = plant()
        print(f"\n{len(PLANTS) - missed}/{len(PLANTS)} plants seen")
        raise SystemExit(1 if missed else 0)
    problems = faults()
    for p in problems:
        print(f"FAIL: {p}")
    if not problems:
        print("PASS: every request out of the client says which shop it is "
              "from, exports included, and the server heads the paper with "
              "that shop.")
    raise SystemExit(1 if problems else 0)
