"""A document on file is fetched by this session, never by a bare link.

WHY THIS GUARD EXISTS

The supplier record offered the word "Open" against every invoice and receipt
it had a scan for, drawn as:

    <a href={`${apiBase}/api/payables/invoices/${i.id}/paper`}>Open</a>

It had never worked once. An `<a href>` carries no Authorization header, so
the request arrived at the API with no bearer token, `TenancyMiddleware` had
no pharmacy to put it in, and the endpoint answered 401 about a document that
was sitting in the store. Measured on the running API: 401 bare, 200 with a
token, against the same invoice.

WHAT MADE IT SURVIVE SO LONG. A document that will not fetch and a document
that was never filed look identical from the outside - you press Open, nothing
opens, and the obvious reading is that there is nothing there. There is no
error on the screen, nothing in the console, and the row still says the paper
is on file. Nobody reports a feature they have concluded does not exist.

`components/PaperFile.tsx` opens with this exact argument, made about four
claiming screens, and fixed it for them with `api.blob`. The creditor side was
the fifth and was never swept up, which is the whole reason this is a guard
and not a comment: the argument was already written down, in the right words,
in a file twenty lines from the code that was about to repeat the mistake.

WHAT IS ALLOWED

`fetch()` and `api.blob()` against `apiBase`, which attach the token
themselves. What is refused is an `href`, a `src` or a `window.open` whose
value is built from `apiBase` - the three ways a browser can be made to ask
for a URL with no headers on it.

A public endpoint - a portal link carrying its own token in the path - is not
an exception worth coding, because none of them is currently reached this way;
if one ever is, it belongs on ALLOWED below with the reason written out.

    python -E qa/a-filed-document-is-fetched-with-the-session.py
    python -E qa/a-filed-document-is-fetched-with-the-session.py --plant
"""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
WEB = ROOT / "frontend" / "src"

#: Attributes and calls that make the browser fetch a URL with no headers.
BARE = re.compile(
    r"""(?:
          \b(?:href|src)\s*=\s*\{?\s*`?[^`"'}\n]{0,40}\$\{?apiBase
        | \bwindow\.open\s*\(\s*`?[^`"')\n]{0,40}\$\{?apiBase
        | \b(?:href|src)\s*=\s*\{?\s*apiBase\s*\+
        | \bwindow\.open\s*\(\s*apiBase\s*\+
        )""",
    re.VERBOSE)

#: Written out with its reason, never as a bare filename.
ALLOWED: dict[str, str] = {}

passed = failed = 0


def check(said, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
        print(f"  ok   {said}")
    else:
        failed += 1
        print(f"  X    {said}")
        if detail:
            print(f"       {detail}")


def scan() -> list[str]:
    """Every place a bare browser fetch is built from `apiBase`."""
    hits = []
    for f in sorted([*WEB.rglob("*.tsx"), *WEB.rglob("*.ts")]):
        name = str(f.relative_to(WEB)).replace("\\", "/")
        if name in ALLOWED:
            continue
        body = f.read_text(encoding="utf-8", errors="replace")
        for m in BARE.finditer(body):
            # The comment in `SupplierPaper` quotes the dead link it replaced,
            # which is the one place the shape is meant to appear.
            line_no = body[:m.start()].count("\n") + 1
            line = body.split("\n")[line_no - 1]
            if line.lstrip().startswith(("*", "//", "/*")):
                continue
            hits.append(f"{name}:{line_no}")
    return hits


planting = "--plant" in sys.argv
print(__doc__.strip().split("\n")[0])
print()

files = [*WEB.rglob("*.tsx"), *WEB.rglob("*.ts")]
check(f"there is something to check ({len(files)} modules)", len(files) > 200)

uses = sum(1 for f in files
           if "apiBase" in f.read_text(encoding="utf-8", errors="replace"))
check(f"apiBase is still a thing screens reach for ({uses} of them)", uses > 3)

found = scan()
check("no screen asks the API for a file through a bare href, src or "
      "window.open", not found,
      f"{len(found)} place(s): " + ", ".join(found[:10]))

# The paper control a creditor's row offers must be the authenticated one.
detail = (WEB / "pages" / "SupplierDetail.tsx").read_text(encoding="utf-8")
check("the creditor's rows open their paper through SupplierPaper",
      "SupplierPaper" in detail and "FiledPaper" not in detail,
      "SupplierDetail is back on a component that cannot authenticate")

paper = (WEB / "components" / "PaperFile.tsx").read_text(encoding="utf-8")
check("PaperFile can be pointed at a store other than claiming",
      "file.path ||" in paper,
      "the path is hard-coded again, so the next store repeats this")

if planting:
    # A REAL FILE, NOT A STRING PUSHED ONTO THE LIST. A plant that simulates
    # its own detection proves the arithmetic and nothing else; this one is
    # written to disk, read by the same walk that reads every other screen,
    # and removed afterwards whatever happens.
    print()
    print("  PLANT: a screen fetches a filed document with a bare <a href>")
    seeded = WEB / "pages" / "_PlantedBareLink.tsx"
    try:
        seeded.write_text(
            "import { apiBase } from \"../api\";\n"
            "export default function P({ id }: { id: number }) {\n"
            "  return <a href={`${apiBase}/api/payables/invoices/${id}/paper`}>"
            "Open</a>;\n"
            "}\n", encoding="utf-8")
        hurt = scan()
    finally:
        seeded.unlink(missing_ok=True)
    check("the guard fails on the planted bare link", len(hurt) > len(found),
          "it did not notice, so it would not have noticed the real one")

print(f"\n  {passed} passed, {failed} failed\n")
sys.exit(1 if failed else 0)
