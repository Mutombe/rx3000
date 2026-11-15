"""A regex that was meant to say \\b and says backspace instead.

WHAT HAPPENED, TWICE.

`api.ts` carried this line, committed and shipped:

    const askingToBeLetIn = /^\\/api\\/auth\\/(login|pin|demo|refresh)<BS>/

where <BS> is one byte, 0x08. It was written as `\\b`, a word boundary, and
something between the editor and the file turned the two characters into the
control character they name. The regex then required a literal backspace after
"login", which no path contains, so it never matched — and the whole purpose of
that line is to tell "your password was wrong" apart from "your session ran
out". Every pharmacist who mistyped a password at the sign-in screen was told
their session had expired and had their token cleared. The comment above it is
four paragraphs long and explains in detail why that must not happen.

Nothing failed. TypeScript compiled it, the tests passed, the screen rendered,
and the sentence was simply the other one. The same fault was then introduced a
second time, in a printer-matching expression, by the same route.

WHAT THIS CHECKS.

No source file in this repository carries a control character that cannot be
there on purpose. Tab, newline and carriage return are ordinary whitespace and
are left alone. Everything else below 0x20, plus 0x7f, is reported with its
line and its byte, because there is no legitimate reason for a backspace, a
bell or a form feed to sit inside a string or an expression in this codebase.

A file that genuinely needs one — an ESC/POS builder, say — writes it as an
escape (`\\x1b`, `\\u0008`) which is ordinary printable text and passes.

Run by exit code. Nought is a pass.
"""
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

#: Where source lives. Deliberately not the whole tree: a .sqlite file beside
#: the repository root is full of bytes below 0x20 and is not source.
LOOK = [
    ("frontend/src", ("*.ts", "*.tsx", "*.css", "*.html")),
    ("backend/app", ("*.py",)),
    ("qa", ("*.py", "*.mjs")),
    ("desktop/src-tauri/src", ("*.rs",)),
    ("device-agent", ("*.py",)),
    ("mobile", ("*.ts", "*.tsx")),
    ("tools", ("*.py",)),
]

#: Whitespace that means what it looks like.
ALLOWED = {0x09, 0x0a, 0x0d}

SKIP = {"node_modules", "dist", "build", "__pycache__", "target", ".git"}


def named(code: int) -> str:
    """What to call the byte, in words rather than in hex alone."""
    common = {
        0x08: "backspace, almost certainly a \\b that lost its backslash",
        0x07: "bell, almost certainly a \\a",
        0x0b: "vertical tab, almost certainly a \\v",
        0x0c: "form feed, almost certainly an \\f",
        0x1b: "escape, which belongs in a string as \\x1b",
        0x00: "null",
        0x7f: "delete",
    }
    if code in common:
        return common[code]
    try:
        return unicodedata.name(chr(code)).lower()
    except ValueError:
        return "a control character"


def looked_at() -> list:
    out = []
    for folder, patterns in LOOK:
        base = ROOT / folder
        if not base.exists():
            continue
        for pattern in patterns:
            for path in base.rglob(pattern):
                if any(part in SKIP for part in path.parts):
                    continue
                out.append(path)
    return sorted(set(out))


def stray_returns(path: Path) -> list[int]:
    """Lines holding a carriage return that is not ending the line.

    THE BYTE THIS GUARD COULD NOT SEE.

    Every file here is CRLF on disk. A script that reads one with Python's
    text mode gets LF, inserts a line it believes is CRLF, and writes it back
    through a layer that turns every LF into CRLF again - so the inserted
    lines end `\r\r\n`. Two carriage returns.

    Nothing complains. Git shows the line as changed, the compiler does not
    care, the browser does not care, and this guard read the file with
    universal newlines so the extra byte was translated out of existence
    before it was looked at. It was found by counting bytes by hand, in a file
    that had already been committed and shipped.

    So this one reads the BYTES. A carriage return belongs immediately before
    a newline and nowhere else in this repository; anything else is a file an
    editor or a script has damaged, and the next person to search it, diff it
    or patch it by anchor will be matching text that is not what they see.
    """
    try:
        raw = path.read_bytes()
    except OSError:
        return []
    bad = []
    line = 1
    for index, byte in enumerate(raw):
        if byte == 0x0A:
            line += 1
        elif byte == 0x0D and raw[index + 1:index + 2] != b"\n":
            bad.append(line)
    return bad


def main() -> int:
    faults = []
    files = looked_at()
    returns = [(path, lines) for path in files
               if (lines := stray_returns(path))]
    for path in files:
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            # Not text, or not readable. Neither is this check's business.
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            for column, char in enumerate(line, start=1):
                code = ord(char)
                if code in ALLOWED or code >= 0x20 and code != 0x7f:
                    continue
                faults.append((path, number, column, code, line))

    if not faults and not returns:
        print(f"No control character hides in {len(files)} source files, "
              "and every carriage return in them is ending a line.")
        return 0

    for path, lines in returns:
        where = path.relative_to(ROOT).as_posix()
        many = ", ".join(str(n) for n in lines[:8])
        print(f"\n    {where}: a carriage return that is not ending a line, "
              f"on line(s) {many}{' and more' if len(lines) > 8 else ''}.")
        print("      Almost certainly a patch that wrote CRLF into text "
              "Python had already translated to LF. Collapse \\r\\r\\n "
              "back to \\r\\n.")
    if returns and not faults:
        return 1

    print("\nA control character is sitting in source where a backslash "
          "escape was meant.\n")
    for path, number, column, code, line in faults:
        where = f"{path.relative_to(ROOT).as_posix()}:{number}"
        # The line is printed with the offender made visible, because the
        # whole difficulty of this fault is that it is invisible.
        shown = line.replace(chr(code), f"<{code:#04x}>")
        print(f"    {where} column {column}: {named(code)}")
        print(f"      {shown.strip()[:140]}")
    print("\n  Written as two characters, it means what it says. Written as "
          "one, it is\n  a byte that no path, name or printer driver "
          "contains, so the expression\n  quietly never matches and nothing "
          "reports it.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
