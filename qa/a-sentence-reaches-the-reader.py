# -*- coding: utf-8 -*-
"""A sentence written for somebody to read is not thrown away on the way out.

WHAT THIS IS FOR

`errorText` turns a failure into the words a person sees. It passes through
`ApiError`, `Said` and `Refused` - the three types that mean "this message was
written to be read" - and replaces everything else with a generic sentence,
because nobody should be shown "Cannot read properties of undefined". That is
the right rule and `api.ts` argues it well.

The cost is quiet. A plain `throw new Error("...")` carrying a carefully
written sentence is caught by the same net: the sentence is discarded, the
reader is told "That did not work. Please try again.", and the real message is
logged to the console as an unhandled failure - a condition reported as a
defect.

It was reported from a pharmacy as the dispensary "just failing without saying
what the problem was". The throw was this, inside the dispensing itself:

    throw new Error("None of the lines on screen are on that script any more. "
                    + "Reopen it and try again.")

Two sentences naming the problem AND the fix, and nobody had ever seen either.
`api.ts` carries a note about the same fault in the download path, so this is
the second time it has been found by somebody meeting it rather than by a
check, which is the reason for this file.

THE RULE: in code whose errors reach `errorText`, a throw that carries prose
throws `Said`. A throw that carries a token for other code to match on - "not
ok", a developer's assertion about wiring - stays a plain `Error`, because it
is not for a reader and should be replaced by the generic sentence if it ever
reaches one.

    python qa/a-sentence-reaches-the-reader.py
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "frontend" / "src"

#: The portals read `e.message` themselves and never call `errorText`, so a
#: plain Error there reaches its reader intact. They are standalone pages with
#: their own fetch and their own error line; including them would be asking
#: them to import a type they have no use for.
EXEMPT_DIRS = {"portal"}

#: A throw whose message is a token for other code, not words for a person.
#: Each is listed with why, because an exemption nobody can justify is how a
#: check stops meaning anything.
ALLOWED = {
    # A sentinel the retry logic matches on; never shown.
    ("components/Connection.tsx", "not ok"),
    # A developer's assertion about component wiring. If a user ever sees it,
    # the generic sentence is the right thing to show them.
    ("components/Toast.tsx", "useToast must be used inside <ToastProvider>"),
}

#: Prose, as against a token: more than two words and at least one space, or
#: ending in a full stop. Deliberately generous - the cost of a false positive
#: is one `Said` where an `Error` would have done, and the cost of a miss is a
#: sentence nobody reads.
def is_prose(message: str) -> bool:
    text = message.strip()
    if not text:
        return False
    if text.endswith((".", "?", "!")):
        return True
    return len(text.split()) > 2


THROW = re.compile(r"throw new Error\(\s*(?:`([^`]*)`|\"([^\"]*)\"|'([^']*)')")


def files():
    for pattern in ("*.ts", "*.tsx"):
        for path in sorted(SRC.rglob(pattern)):
            parts = set(path.relative_to(SRC).parts)
            if "node_modules" in parts or parts & EXEMPT_DIRS:
                continue
            yield path


def main() -> int:
    faults = []
    for path in files():
        where = path.relative_to(SRC).as_posix()
        text = path.read_text(encoding="utf-8")
        for number, line in enumerate(text.splitlines(), start=1):
            bare = line.strip()
            if bare.startswith(("*", "//", "/*")):
                continue
            found = THROW.search(line)
            if not found:
                continue
            message = next(g for g in found.groups() if g is not None)
            if (where, message) in ALLOWED:
                continue
            if is_prose(message):
                faults.append((where, number, message))

    if not faults:
        print("Every sentence thrown for a reader is thrown as one.")
        return 0

    print("\nA sentence is being thrown as a plain Error and will be "
          "discarded.\n")
    for where, number, message in faults:
        print(f"    frontend/src/{where}:{number}")
        print(f"      {message[:96]}")
    print("\n  `errorText` passes through ApiError, Said and Refused and "
          "replaces\n  everything else with \"That did not work. Please try "
          "again.\" - so this\n  message will never be seen. Throw `Said` "
          "instead, from ./api.\n\n  If it is a token for other code rather "
          "than words for a person, add it\n  to ALLOWED in this file with "
          "the reason.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
