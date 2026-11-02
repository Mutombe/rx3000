"""A timestamp a browser will read says which zone it was measured in.

WHY THIS IS A GUARD AND NOT A COMMENT

`datetime.utcnow().isoformat()` produces "2026-11-02T17:23:11". There is
nothing in that string to say it is UTC, and `new Date(...)` reads a string
with no zone as LOCAL time. In Harare that is a silent two hours, in the wrong
direction, on every timestamp sent that way.

It was found on the one screen where it could not hide: the paper dialog
prints the claim's time from NH263's own transaction record - which their
specification stamps in Africa/Harare - directly beside the document's time
from our clock. On claim CLM261100012 the claim read 19:20 and a prescription
filed thirty seconds later read 17:23.

The hour is what makes it matter rather than merely look wrong. NH263 section
7 gives a provider one hour from submission to upload the supporting document,
after which the claim is reversed. "Did the paper go up in time" was being
asked of two clocks two hours apart.

This pins the fix in the module where it was made. It deliberately does not
sweep the whole codebase: that is a larger job, and a guard that fails on
three hundred pre-existing lines is a guard nobody runs.
"""
import re
import sys
from datetime import datetime
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

HERE = Path(__file__).resolve().parent.parent
WATCHED = HERE / "backend" / "app" / "services" / "script_documents.py"

#: The keys the paper dialog reads as moments in time.
MOMENTS = ("at", "removed_at", "uploaded_at", "created_at", "linked_at")

failures: list[str] = []


def bare_timestamps(path: Path) -> list[tuple[int, str]]:
    """Lines handing a moment to the browser without naming its zone."""
    out = []
    pattern = re.compile(
        r'"(' + "|".join(MOMENTS) + r')":\s*[^,]*\.isoformat\(\)')
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if pattern.search(line) and '+ "Z"' not in line:
            out.append((n, line.strip()))
    return out


def main() -> int:
    if not WATCHED.exists():
        print(f"{WATCHED} is not there any more; this guard needs rewriting.")
        return 2

    src = WATCHED.read_text(encoding="utf-8")

    found = bare_timestamps(WATCHED)
    if found:
        failures.append(
            f"{WATCHED.name} hands {len(found)} timestamp(s) to the browser "
            f"with no zone on them. A browser reads those as local time, "
            f"which in Harare is two hours early:")
        for n, line in found:
            failures.append(f"    {WATCHED.name}:{n}  {line}")

    if "_utc(" not in src:
        failures.append(
            f"{WATCHED.name} no longer uses the helper that marks a stored "
            f"time as UTC. If it was renamed, rename it here too.")
    else:
        # The helper itself, exercised rather than read.
        import importlib.util
        spec = importlib.util.spec_from_file_location("sd_probe", WATCHED)
        text = src
        # Running the module would pull in the whole app, so the helper is
        # lifted out of it and run on its own. The point is the output shape.
        start = text.index("def _utc(")
        end = text.index("\n\n\n", start)
        namespace: dict = {"datetime": datetime}
        exec(compile(text[start:end], str(WATCHED), "exec"), namespace)
        _utc = namespace["_utc"]

        said = _utc(datetime(2026, 11, 2, 17, 23, 11))
        if said != "2026-11-02T17:23:11Z":
            failures.append(
                f"the helper said {said!r}; the browser needs "
                f"'2026-11-02T17:23:11Z', with the Z, or it reads the time "
                f"as local.")
        if _utc(None) is not None:
            failures.append(
                "a moment that never happened must stay nothing, so the "
                "screen can say so in words rather than drawing 1970.")
        del spec

    if failures:
        print("\n".join(failures))
        print(f"\n{len([f for f in failures if not f.startswith('    ')])} "
              f"problem(s).")
        return 1

    print("Every moment the paper dialog sends names the clock it came from.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
