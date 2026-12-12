# -*- coding: utf-8 -*-
"""Every third-party module the API imports is in requirements.txt.

WHY THIS EXISTS

`services/ocr_vision.py` imported `requests` at module scope and `requests`
was not in requirements.txt. It is installed on the machine the code was
written on, by way of something else, so every test and every guard passed.
The hosted deployment installs requirements.txt and nothing more, and that
module is imported by `routers/captures_router`, which is imported by
`main.py` - so uvicorn could not load the application at all. Not the capture
feature: THE WHOLE API. Tills, claims, reports, the lot, with
`ModuleNotFoundError: No module named 'requests'` as the only clue.

It had happened before with `openpyxl`, which broke every xlsx download on the
hosted deployment for as long as reports had existed, for exactly the same
reason and with exactly the same invisibility. Twice is a pattern, and a
pattern gets a guard.

WHAT IT CHECKS

Every `import x` and `from x import y` in `backend/app`, with the standard
library and the application's own modules removed, has to be satisfied by a
line in requirements.txt - either by name or as a package that declares it.

Run: python -E qa/every-import-is-declared.py [--plant]
"""
from __future__ import annotations

import ast
import os
import re
import sys
import sysconfig
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "backend" / "app"
REQUIREMENTS = ROOT / "backend" / "requirements.txt"

#: The import name against the distribution that provides it, where the two
#: differ. Every one of these is a real trap: nobody pip-installs `jwt`.
BY_ANOTHER_NAME = {
    "jwt": "PyJWT",
    "yaml": "pyyaml",
    "dotenv": "python-dotenv",
    "multipart": "python-multipart",
    # Pillow is not declared on its own and does not need to be: it
    # arrives with reportlab, which cannot draw a raster image without it.
    # `brand.py` says so at the import and returns the logo untrimmed if it
    # is ever missing, so a cosmetic fault cannot become a failed document.
    "PIL": "reportlab",
    "dateutil": "python-dateutil",
    # requirements.txt declares python-docx, which installs a module called
    # `docx`. Without this line the guard reports a dependency that is
    # sitting in the file it just read.
    "docx": "python-docx",
    "google": "google-auth",
    "apscheduler": "apscheduler",
    "psycopg2": "psycopg",
    "sqlalchemy": "sqlalchemy",
    "starlette": "fastapi",      # fastapi declares it
    "jose": "python-jose",
    "bcrypt": "bcrypt",
    "passlib": "passlib",
    "httpx": "httpx",
    "requests": "requests",
    "openpyxl": "openpyxl",
    "reportlab": "reportlab",
    "boto3": "boto3",
    "botocore": "boto3",
    "anthropic": "anthropic",
    "pydantic": "pydantic",
    "fastapi": "fastapi",
    "uvicorn": "uvicorn",
}

#: Modules that come with Python but are not in `sys.stdlib_module_names` on
#: every version, plus the ones a 3.13 host has and a 3.14 host does not.
ALSO_STANDARD = {"__future__", "typing_extensions", "zoneinfo", "tomllib"}

#: DELIBERATELY NOT INSTALLED ON THE SERVER, with the reason, because a silent
#: skip here is how the next outage hides. Each of these may only be imported
#: INSIDE a function - an undeclared module at the top of a file is what stops
#: uvicorn loading the application - and the code around it has to cope with
#: its absence.
NOT_ON_THE_SERVER = {
    "fitz": "PyMuPDF, ~50MB, used only by importers/carexpress_binreport to "
            "read one pharmacy's bin report on a workstation. Nobody runs an "
            "importer on the hosted deployment, and the API should not carry "
            "the weight of a tool it never calls.",
}


def declared() -> set[str]:
    """Every distribution requirements.txt asks for, lowercased."""
    out: set[str] = set()
    for line in REQUIREMENTS.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        # fastapi>=0.115, psycopg[binary]>=3.2.10, uvicorn[standard]>=0.30
        name = re.split(r"[\[<>=!;]", line, maxsplit=1)[0].strip()
        if name:
            out.add(name.lower().replace("_", "-"))
    return out


def ours() -> set[str]:
    """The application's own top-level module names."""
    out = {"app"}
    for path in APP.rglob("*.py"):
        out.add(path.stem)
    for path in APP.iterdir():
        if path.is_dir():
            out.add(path.name)
    return out


def _at_module_scope(tree: ast.Module) -> set[int]:
    """The line of every import that runs when the file is merely imported.

    THE DISTINCTION THIS GUARD TURNS ON. An import inside a function fails
    when that feature is used, which is a 500 on one screen. The same import
    at the top of the file fails when the module is loaded - and because
    `main.py` imports the routers, that is uvicorn refusing to start and the
    whole API answering nothing. Top-level `if` and `try` count as module
    scope: a guarded import still runs at load time, which is exactly why
    guarding one is the fix.
    """
    lines: set[int] = set()

    def walk(body):
        for node in body:
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                lines.add(node.lineno)
            elif isinstance(node, (ast.If, ast.Try, ast.With)):
                for part in ("body", "orelse", "finalbody", "handlers"):
                    got = getattr(node, part, None) or []
                    if part == "handlers":
                        for handler in got:
                            walk(handler.body)
                    else:
                        walk(got)
    walk(tree.body)
    return lines


def imported() -> dict[str, list[str]]:
    """Top-level module name -> the files that import it.

    A file is listed twice over if it imports the same name at module scope
    and inside a function; the module-scope mention is marked, because that is
    the one that can stop the application loading.
    """
    found: dict[str, list[str]] = {}
    for path in sorted(APP.rglob("*.py")):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:
            continue
        top = _at_module_scope(tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                # A relative import is our own code.
                if node.level or not node.module:
                    continue
                names = [node.module.split(".")[0]]
            else:
                continue
            where = str(path.relative_to(ROOT)).replace("\\", "/")
            if node.lineno in top:
                where += " (at the top of the file)"
            for name in names:
                found.setdefault(name, []).append(where)
    return found


def faults() -> list[str]:
    bad: list[str] = []
    have = declared()
    mine = ours()
    standard = set(sys.stdlib_module_names) | ALSO_STANDARD
    seen = imported()

    if not have:
        return ["requirements.txt declares nothing, so this guard cannot "
                "check anything"]

    for name, files in sorted(seen.items()):
        if name in standard or name in mine or name.startswith("_"):
            continue
        wants = BY_ANOTHER_NAME.get(name, name).lower().replace("_", "-")
        if wants in have:
            continue
        if name in NOT_ON_THE_SERVER:
            # Allowed, but only where it cannot stop the API from loading.
            at_top = [f for f in files if "at the top of the file" in f]
            if at_top:
                bad.append(
                    f"`{name}` is not installed on the server on purpose "
                    f"({NOT_ON_THE_SERVER[name]}) and is imported at the top "
                    f"of {', '.join(sorted(set(at_top)))} - which stops "
                    "uvicorn loading the whole application, not just that "
                    "feature. Move it inside the function that needs it.")
            continue
        # A name this guard has never heard of is reported rather than
        # guessed at: a new dependency is exactly the case it exists for.
        where = ", ".join(sorted(set(files))[:3])
        bad.append(f"`{name}` is imported by {where} and nothing in "
                   f"requirements.txt provides it (looked for {wants!r}), so "
                   "the hosted deployment will not have it")
    return bad


def report() -> int:
    bad = faults()
    if not bad:
        print("ok  every third-party module the API imports is declared in "
              "backend/requirements.txt, so what runs on a laptop is what "
              "the hosted deployment installs")
        return 0
    print(f"\nFAIL  {len(bad)} undeclared import(s)\n")
    for line in bad:
        print("  " + line)
    print("\n  An undeclared import at module scope inside a router does not "
          "break a feature.\n  It stops uvicorn loading the application, and "
          "the whole API answers nothing.")
    return 1


def plant() -> int:
    """Take `requests` back out of requirements.txt.

    Which is the exact state that took the API down on 21 November 2026, and
    the reason it was invisible: the laptop has `requests`, so everything
    local stays green.
    """
    # FOUND BY REGEX, NOT BY ITS VERSION. This used to look for the literal
    # "requests>=2.32". The pin was later tightened to requests==2.34.2 and
    # the plant stopped being able to find the line it takes out - so the
    # plant failed on a correct guard, which is the same cost as a guard
    # failing on correct code. The name is the stable part of the line.
    src = REQUIREMENTS.read_text(encoding="utf-8")
    line = re.search(r"(?m)^requests\s*[=<>!~].*$", src)
    if not line:
        print("FAIL  could not plant: requirements.txt does not declare "
              "`requests`, which means this guard should already be failing")
        return 1
    broken = src.replace(line.group(0), "# taken out by the plant", 1)
    REQUIREMENTS.write_text(broken, encoding="utf-8")
    try:
        import subprocess
        done = subprocess.run(
            [sys.executable, "-E", str(Path(__file__).resolve())],
            capture_output=True, text=True, cwd=str(ROOT / "backend"),
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        caught = done.returncode != 0
        said = (done.stdout or "") + (done.stderr or "")
    finally:
        REQUIREMENTS.write_text(src, encoding="utf-8")
    if caught:
        print("ok  planted fault caught: a module the API imports was not "
              "declared, which is a hosted deployment that cannot start")
        return 0
    print("FAIL  the planted fault went unreported")
    print(said[-1500:])
    return 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
