# -*- coding: utf-8 -*-
"""Nothing in this repository is a credential somebody could use.

WHY THIS GUARD EXISTS

NH263 supplied their onboarding pack as a folder of documents, and one of the
files in it is a cURL request carrying four live secrets in plain text: a client
id and secret as a Base64 Basic blob, a provider user name, and that account's
password. Their own specification, section 8, forbids hardcoding them and
forbids logging a token. Pasting that request into a test fixture to "see if it
works" is the obvious next step for anybody integrating, takes ten seconds, and
publishes the credentials of every pharmacy this software claims for to anyone
who can read the repository, for as long as git remembers.

A secret in a commit is not deleted by deleting it. It has to be rotated, which
means a telephone call to the switch operator and an afternoon of claims not
going out. That is why this runs before the commit rather than after.

WHAT IT LOOKS FOR, AND WHY NOT THE VALUES THEMSELVES

Shapes, not values. A guard that searched for the real password would have to
contain the real password, which is the thing it is guarding against. So it
looks for the shapes a credential takes:

  a credential variable assigned something long and random-looking
  an Authorization header carrying a Basic blob or a real-looking JWT
  a PEM private key
  a session cookie copied out of somebody's browser
  an environment file tracked by git

What it deliberately tolerates is the obvious placeholder: "client-secret",
"a-password", "not-the-real-key", "{{CLIENT_SECRET}}", "changeme". Tests have to
be able to set a credential to something, and a guard that forbids that is a
guard somebody switches off.

    python qa/no-credential-is-in-the-checkout.py
    python qa/no-credential-is-in-the-checkout.py --plant
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

#: Where a credential is allowed to be named but never valued.
SKIP_DIRS = {".git", "node_modules", "dist", "build", "__pycache__", ".venv",
             "venv", "coverage", ".pytest_cache", "target"}
#: Files that are not text worth reading.
SKIP_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".ico", ".webp", ".pdf",
                 ".woff", ".woff2", ".ttf", ".otf", ".eot", ".zip", ".gz",
                 ".exe", ".dll", ".msi", ".db", ".sqlite", ".pyc", ".map",
                 ".mp4", ".svg", ".xlsx", ".docx", ".lock"}

#: The names that mean "this is the thing that opens the door".
SECRET_NAMES = (
    "password", "passwd", "secret", "client_secret", "clientsecret",
    "api_key", "apikey", "auth_key", "authkey", "auth_token", "authtoken",
    "access_token", "accesstoken", "private_key", "privatekey", "token",
    "credential", "licence_key", "license_key",
)

#: Anything matching one of these is a placeholder, not a secret.
PLACEHOLDER = re.compile(
    # Not verbose: the alternatives contain spaces that matter.
    r"(?i)^(?:\s*"
    r"|.*\{\{.*\}\}.*"                     # {{CLIENT_SECRET}}
    r"|.*\$\{.*\}.*"                       # ${NEXUS_PASSWORD}
    r"|.*(?:not[-_ ]?the[-_ ]?real|example|sample|placeholder|changeme"
    r"|change[-_ ]me|your[-_ ]|dummy|fake|dev[-_ ]secret|test[-_ ]?only"
    r"|xxx+|\.\.\.|redact|elided|insert|todo|none|null|undefined).*"
    r"|[A-Za-z]+(?:[-_][A-Za-z]+){0,4}"    # client-secret, a-password
    r"|[0-9]+"
    r")$")

#: A value long enough and mixed enough to be real. Twenty characters of
#: base64, hex or random ASCII is nobody's placeholder.
LOOKS_REAL = re.compile(r"^[A-Za-z0-9+/=_\-.~!@#$%^&*]{20,}$")

#: AND A NAME IS NOT A VALUE. `api_key=settings.ANTHROPIC_API_KEY` and
#: `const token = started.access_token` are the correct way round and are what
#: most of this pattern's matches actually are: an identifier, a dotted path, or
#: a constant in capitals. A guard that reports those reports every careful file
#: in the project, which is how a guard comes to be ignored.
A_NAME_NOT_A_VALUE = re.compile(
    r"^(?:[A-Za-z_$][A-Za-z0-9_$]*)(?:\.[A-Za-z_$][A-Za-z0-9_$]*)*$")

ASSIGNMENT = re.compile(
    r"""(?ix)
    (?P<name>[A-Za-z0-9_.\-]*(?:""" + "|".join(SECRET_NAMES) + r"""))
    \s*[:=]\s*
    (?P<quote>['"]?)(?P<value>[^'"\s,;)}\]]{8,200})(?P=quote)
    """)

#: Shapes that are a credential whatever they are called.
SHAPES = (
    (re.compile(r"(?i)authorization\s*:\s*['\"]?\s*Basic\s+[A-Za-z0-9+/=]{24,}"),
     "an Authorization header carrying a real Basic credential"),
    (re.compile(r"(?i)authorization\s*:\s*['\"]?\s*Bearer\s+eyJ[A-Za-z0-9_\-]{20,}"),
     "an Authorization header carrying a real signed token"),
    (re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |PGP )?PRIVATE KEY-----"),
     "a private key"),
    # Not anchored to the start of a line: the one that started this guard
    # arrived inside a shell argument, as --header 'Cookie: paf=...'.
    (re.compile(r"(?i)cookie\s*:\s*[A-Za-z0-9_\-]+=[A-Za-z0-9%+/=_\-]{16,}"),
     "a session cookie copied out of a browser"),
    (re.compile(r"""(?ix) AKIA[0-9A-Z]{16}
                   | aws_secret_access_key \s* [:=] \s* ['"]? [A-Za-z0-9+/=]{20,}"""),
     "an Amazon access key"),
)


def _tracked() -> list[Path]:
    """Every file git is carrying, which is the only set that can be published."""
    try:
        said = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT,
                              capture_output=True, text=True, check=True)
        names = [n for n in said.stdout.split("\0") if n]
    except (OSError, subprocess.CalledProcessError):
        return [p for p in ROOT.rglob("*") if p.is_file()
                and not SKIP_DIRS & set(p.relative_to(ROOT).parts)]
    return [ROOT / name for name in names]


def _readable(path: Path) -> bool:
    if path.suffix.lower() in SKIP_SUFFIXES:
        return False
    if SKIP_DIRS & set(path.parts):
        return False
    try:
        return path.is_file() and path.stat().st_size < 2_000_000
    except OSError:
        return False


#: The one way to tell this guard that something is deliberate.
#:
#: Written on the line, in the file, where anybody reading the code sees it.
#: There is exactly one use of it in the project - the planted fixture below,
#: which has to contain the shapes this looks for or it proves nothing - and a
#: second one is a conversation, not a configuration change.
FIXTURE = "credential-guard: fixture"


def _deliberate(lines: list, text: str, start: int, end: int) -> bool:
    """Whether the lines a match spans are marked as a fixture."""
    first = text[:start].count("\n")
    last = text[:end].count("\n")
    return any(FIXTURE in line for line in lines[max(0, first - 1):last + 2])


def faults(extra: list[Path] | None = None) -> list[str]:
    bad: list[str] = []
    files = [p for p in (list(_tracked()) + list(extra or [])) if _readable(p)]

    for path in files:
        where = path.relative_to(ROOT).as_posix() if ROOT in path.parents else path.name

        # AN ENVIRONMENT FILE IS A CREDENTIAL FILE. This project keeps one at
        # backend/.env, deliberately ignored; tracking one is how it stops
        # being ignored.
        if path.name == ".env" or path.name.endswith(".env"):
            if path.name not in (".env.example", ".env.sample", ".env.template"):
                bad.append(f"{where}: an environment file is tracked by git")
                continue

        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue

        lines = text.splitlines()

        for pattern, said in SHAPES:
            for found in pattern.finditer(text):
                if _deliberate(lines, text, found.start(), found.end()):
                    continue
                bad.append(f"{where}:{text[:found.start()].count(chr(10)) + 1}: {said}")
                break

        for found in ASSIGNMENT.finditer(text):
            value = found.group("value")
            if PLACEHOLDER.match(value) or not LOOKS_REAL.match(value):
                continue
            if A_NAME_NOT_A_VALUE.match(value) or value.isupper():
                continue
            if _deliberate(lines, text, found.start(), found.end()):
                continue
            line = text[:found.start()].count("\n") + 1
            bad.append(f"{where}:{line}: {found.group('name')} is set to "
                       f"something {len(value)} characters long that looks real")

    return bad


def report() -> int:
    bad = faults()
    if not bad:
        print("ok  nothing tracked by git is a usable credential: no client "
              "secret, no password, no private key, no Basic blob, no browser "
              "cookie, and no environment file")
        return 0
    print(f"\nFAIL  {len(bad)} credential(s) in the checkout\n")
    for line in sorted(set(bad)):
        print("  " + line)
    print("\n  A secret in a commit is not removed by removing it. Rotate it "
          "with the counterparty, then keep it in an environment variable or "
          "in ~/.rx5000/, which is outside every checkout.")
    return 1


def plant() -> int:
    """Write NH263's own cURL request, with invented values, and see it caught."""
    import tempfile

    work = Path(tempfile.mkdtemp(prefix="credential-guard-"))
    planted = work / "token-request.txt"
    # Every value below is invented, and every line is marked so that this
    # guard does not report its own fixture. The marker is the only one in the
    # project: see FIXTURE above.
    planted.write_text(
        "curl --location 'https://iams.peek.health263.co.zw/oauth2/token' \\\n"
        "  --header 'Authorization: Basic "                # credential-guard: fixture
        "bm90LWEtcmVhbC1jbGllbnQ6bm90LWEtcmVhbC1zZWNyZXQtYXQtYWxs' \\\n"
        "  --header 'Cookie: paf=9f3c1d7ab4e25680cafe1234beefb0bb' \\\n"  # credential-guard: fixture
        "  --data-urlencode 'password=Zx9%kQ2vLm8pT4rWnB7hYu'\n",         # credential-guard: fixture
        encoding="utf-8")

    bad = faults(extra=[planted])
    mine = [line for line in bad if "token-request.txt" in line]
    if len(mine) < 3:
        print("FAIL  a token request with a Basic blob, a browser cookie and a "
              f"password was caught {len(mine)} time(s), expected three")
        return 1
    print("ok  planted fault caught:")
    for line in mine:
        print("    " + line)
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
