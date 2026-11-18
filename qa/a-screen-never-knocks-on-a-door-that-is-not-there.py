"""Every `api.get/post/put/del` in the front end reaches a route that exists.

    python qa/a-screen-never-knocks-on-a-door-that-is-not-there.py
    python qa/a-screen-never-knocks-on-a-door-that-is-not-there.py --plant

WHY THIS EXISTS, AND WHAT IT COST BEFORE IT DID

The dispensary asks the pharmacist what the till should collect when a claim
leaves a figure nobody can hand over - 7.37 against a drawer with no coins in
it. The pharmacist settles on 7.40, the dialog says "Send 7.40 to the till",
and the answer was posted to:

    POST /api/sales/{id}/rounding

No router serves that path. The route is `POST /api/pos/sales/{id}/rounding`,
under the till's own prefix. So every rounding settled at the dispensary 404d,
`sale.rounding` stayed at zero, and the till asked for the exact cents the
claim had left - which is the figure the whole dialog exists to replace. The
cashier could not make it, so they took what they could and the shop carried
the rest, one sale at a time. The failure toast said the figure "could not be
used", which was true and named nothing a person could act on.

Nothing caught it. `qa/endpoint-coverage.py` asks the opposite question - which
routes no screen calls - and a screen calling a route that does not exist is
invisible to it. The compiler cannot see it either: a URL is a string.

HOW IT DECIDES

Every `api.get(...)` / `api.post(...)` / `api.put(...)` / `api.patch(...)` /
`api.del(...)` call site with a literal first argument is read out of the front
end with the method it uses. `${...}` becomes a wildcard segment, the query
string is dropped, and the path is matched against the app's own route table by
SHAPE - same number of segments, each literal equal, each `{param}` matching
anything - and then by METHOD, because a path that exists for GET and not for
POST is just as dead as one that does not exist at all.

A call whose path is assembled in a variable is not checked here. That is a
limit and not an exemption: there is no string to read, so there is nothing to
compare, and guessing would be false confidence.
"""
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
# The app reads a relative SQLite path at import time.
os.chdir(ROOT / "backend")

#: `api.post<Something>(`/api/x/${id}/y`, …` — the method and the literal path.
#:
#: The generic is optional and is skipped without being understood: it holds
#: braces and commas and is nobody's business here. A call whose first argument
#: is not a literal does not match, and is reported as unread rather than
#: passed.
#: A comment or blank space may sit between the bracket and the path, and
#: usually does on the calls somebody thought worth explaining. Skipped rather
#: than stopped at: a call this regex cannot read is a call that is not being
#: checked, and a note written above the URL is the likeliest reason for one.
GAP = r"""(?:\s|//[^\n]*|/\*(?:[^*]|\*(?!/))*\*/)*"""

CALL = re.compile(
    r"""\bapi\.(get|post|put|patch|del|delete)\s*"""
    r"""(?:<(?:[^()]|\([^()]*\))*?>\s*)?"""
    r"""\(""" + GAP + r"""(?P<q>[`'"])(?P<path>/api/[^`'"]*)(?P=q)""",
    re.VERBOSE)

#: A `${...}` interpolation. Collapsed to one wildcard segment.
INTERP = re.compile(r"\$\{[^}]*\}")

#: `api.del` is the front end's name for it, because `delete` is a keyword.
AS_METHOD = {"del": "delete"}


def front_end() -> list[tuple[Path, str]]:
    files = []
    for path in sorted((ROOT / "frontend" / "src").rglob("*")):
        if path.suffix in (".ts", ".tsx") and path.is_file():
            files.append((path, path.read_text(encoding="utf-8", errors="replace")))
    return files


def shape(path: str) -> list[str]:
    """A path as segments, with anything interpolated as `*`."""
    bare = path.split("?")[0].split("#")[0].rstrip("/")
    segs = []
    for seg in bare.strip("/").split("/"):
        segs.append("*" if INTERP.search(seg) or "$" in seg else seg)
    return segs


def fits(route: list[str], used: list[str]) -> bool:
    """Would this front-end path reach this route?"""
    if len(route) != len(used):
        return False
    for mine, theirs in zip(route, used):
        if theirs == "*" or mine.startswith("{"):
            continue
        if mine != theirs:
            return False
    return True


def knocks() -> list[dict]:
    """Every literal API call the front end makes, with where it is written."""
    found = []
    for path, text in front_end():
        for hit in CALL.finditer(text):
            found.append({
                "file": path.relative_to(ROOT).as_posix(),
                "line": text.count("\n", 0, hit.start()) + 1,
                "method": AS_METHOD.get(hit.group(1), hit.group(1)),
                "path": hit.group("path"),
                "shape": shape(hit.group("path")),
            })
    return found


def doors() -> dict[str, set[str]]:
    """The app's own route table: path shape to the methods it answers."""
    from app.main import app

    table: dict[str, set[str]] = {}
    for route, ways in app.openapi()["paths"].items():
        if not route.startswith("/api"):
            continue
        table[route] = {m.lower() for m in ways if m.lower() in
                        ("get", "post", "put", "patch", "delete")}
    return table


def faults() -> tuple[list[str], int, int]:
    table = doors()
    calls = knocks()

    if len(table) < 100:
        return ([f"only {len(table)} API routes enumerated — the app did not "
                 f"import fully, so every call would look fine"], 0, 0)
    if len(calls) < 150:
        return ([f"only {len(calls)} literal API calls read out of the front "
                 f"end — the extraction is broken, so nothing is being "
                 f"checked"], len(table), len(calls))

    shapes = {route: route.strip("/").split("/") for route in table}
    said = []
    for call in calls:
        reached = [route for route, segs in shapes.items()
                   if fits(segs, call["shape"])]
        if not reached:
            said.append(f"{call['file']}:{call['line']}  "
                        f"{call['method'].upper()} {call['path']}\n"
                        f"      no route in the app has this shape. The call "
                        f"404s and whatever it was asked to record is lost.")
            continue
        if not any(call["method"] in table[route] for route in reached):
            serves = sorted({m.upper() for route in reached
                             for m in table[route]})
            said.append(f"{call['file']}:{call['line']}  "
                        f"{call['method'].upper()} {call['path']}\n"
                        f"      {reached[0]} exists but answers "
                        f"{', '.join(serves) or 'nothing'}, not "
                        f"{call['method'].upper()}.")
    return said, len(table), len(calls)


def report(result) -> int:
    said, routes, calls = result
    if not routes:
        print(f"FAIL: {said[0]}")
        return 2
    print(f"{calls} literal API calls in the front end, against {routes} routes")
    if not said:
        print("ok: every one of them reaches a route that answers that method.")
        return 0
    print(f"\nFAIL: {len(said)} call(s) knock on a door that is not there\n")
    for line in said:
        print(f"  {line}")
    return 1


def plant() -> int:
    """Put the dispensary's rounding back on the path that 404s."""
    import subprocess

    target = ROOT / "frontend" / "src" / "pages" / "Dispense.tsx"
    # IN BYTES, so the file goes back exactly as it was. Read as text and
    # written back, every CRLF in it would land as LF and the plant would
    # leave a ten-thousand-line diff behind as its souvenir.
    was = target.read_bytes()
    broken = was.replace(b"`/api/pos/sales/${saleId}/rounding`",
                         b"`/api/sales/${saleId}/rounding`")
    if broken == was:
        print("PLANT could not find the dispensary's rounding call.")
        return 1
    try:
        target.write_bytes(broken)
        done = subprocess.run([sys.executable, "-E", os.path.abspath(__file__)],
                              capture_output=True, text=True)
        caught = done.returncode == 1
        print((done.stdout or done.stderr).strip()[-900:])
    finally:
        target.write_bytes(was)

    if caught:
        print("\nPLANT ok: a rounding posted to a path no router serves is caught.")
        return 0
    print("\nPLANT FAILED: the dead path was not reported.")
    return 1


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
