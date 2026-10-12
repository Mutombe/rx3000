"""A refusal partway through does not abandon the rest of the ticked rows.

    python qa/a-bulk-action-finishes-what-it-started.py

WHAT GOES WRONG, AND WHY IT IS INVISIBLE

Every refusal in this product is a per row fact. A supplier cannot be retired
while they are owed money. A period cannot be closed with a shift still open.
A claim cannot be sent while the switch is down. So of nine ticked rows it is
entirely normal for seven to go and two to be refused, for two different
reasons.

A loop that stops at the first refusal leaves the operator with some rows
written, some untouched, and no way to tell which is which: the toast says one
thing failed, the list has partly moved, and whether the remaining five would
have worked is unknowable without doing them one at a time. The screen looks
like it worked. That is the failure this guards.

It is a source check because there is no way to see it from outside. A bulk
action over rows the server happens to accept behaves identically whether it
would have stopped or not, and the demonstration data accepts almost
everything.

WHAT IT INSISTS ON

  * The runner attempts every row. No `break` and no `return` inside the
    `catch` that handles one row's refusal.
  * It runs them one at a time. `Promise.all` over the rows would finish
    sooner and leave an audit trail in no order anybody chose, against one
    tenant, on one process.
  * The refusals are named, and handed back so the ticks can narrow to them.
  * No page hand rolls its own version. Two pages did, each solving it once
    and unable to lend it to anybody, which is how thirty eight bulk bars
    ended up offering nothing but the export.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "frontend" / "src"
RUNNER = SRC / "hooks" / "useBulkWork.ts"

failures: list[str] = []


def check(ok: bool, said: str) -> None:
    print(f"  {'ok  ' if ok else 'FAIL'} {said}")
    if not ok:
        failures.append(said)


if not RUNNER.exists():
    print(f"cannot run: the runner is not at {RUNNER}")
    sys.exit(2)

source = RUNNER.read_text(encoding="utf-8")

print("\n  the runner\n")

# The loop over the rows, from `for (const row of rows) {` to the matching
# brace. Counted rather than matched with a regex, because the body holds
# braces of its own.
start = source.find("for (const row of rows)")
check(start != -1, "it walks the rows one at a time with a `for`")

body = ""
if start != -1:
    open_at = source.index("{", start)
    depth = 0
    for i in range(open_at, len(source)):
        if source[i] == "{":
            depth += 1
        elif source[i] == "}":
            depth -= 1
            if depth == 0:
                body = source[open_at:i + 1]
                break

check(bool(body), "the loop body can be read")
check("break" not in body,
      "no `break` in the loop, so one refusal does not abandon the rest")
check(not re.search(r"\breturn\b", body),
      "no `return` in the loop, for the same reason")
check("catch" in body and "refusedRows.push" in body,
      "a refused row is kept rather than thrown away")

check("Promise.all" not in source and "Promise.allSettled" not in source,
      "the rows are not fired off at once, so the audit trail they leave is "
      "in the order the operator ticked them")
check("plan.name(row)" in source,
      "a refused row is named, because a count of failures is not an answer")
check("plan.settle?.(refusedRows)" in source,
      "the refused rows are handed back, so the ticks can narrow to them")
check("if (done) plan.after?.(done)" in source,
      "the list reloads only when something actually landed")

print("\n  and no page doing it by hand\n")

#: A loop over the ticked rows, in a page, with a write inside it. The two
#: that existed were `Recall.textEveryone` and `DeferredClaims.submitAll`.
LOOP = re.compile(
    r"for\s*\(\s*const\s+\w+\s+of\s+(picked|pick\.rows|selected|chosen|reachable)\b",
)

pages = 0
for file in sorted(SRC.rglob("*.tsx")):
    text = file.read_text(encoding="utf-8")
    if "useRowPicker" not in text:
        continue
    pages += 1
    for m in LOOP.finditer(text):
        tail = text[m.end():m.end() + 900]
        if re.search(r"api\.(post|put|patch|delete|del)\b", tail):
            line = text[:m.start()].count("\n") + 1
            check(False,
                  f"{file.name}:{line} walks `{m.group(1)}` writing as it "
                  f"goes. `BulkAction` is that loop, and it reports what was "
                  f"refused")

print(f"\n  {pages} screen(s) with a row picker, none hand rolling the loop"
      if not failures else "")

print()
if failures:
    print(f"{len(failures)} check(s) failed. A bulk action that stops halfway "
          f"leaves a list nobody can reason about, and looks from the outside "
          f"exactly like one that worked.")
    sys.exit(1)
print("A bulk action attempts every row it was given and says what happened "
      "to each.")
