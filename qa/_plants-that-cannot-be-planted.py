# -*- coding: utf-8 -*-
"""Which plants in this directory can no longer be placed.

WHY THIS EXISTS

A guard's plants are the only evidence that the guard works. A plant whose
needle no longer appears in the source it targets prints COULD NOT PLANT and
is counted as a failure - but only by somebody who runs `--plant` and reads
the output, and nobody runs 496 guards with `--plant` on a Tuesday.

Found by tripping over them, 16 December 2026:

  * `an-alteration-is-priced-and-dispensed-as-itself` - two of five plants had
    never run, because `AlterScript.tsx` grew a second price path and the
    planter demanded exactly one occurrence.
  * `a-converted-claim-says-whose-word-the-rate-is` - a plant quoting
    `sent as {money(`, a string the markup has NEVER contained, in the same
    commit that wrote the markup. The guard failed from birth and was read
    twice as a live money bug.

So this reads every plant's needle and asks whether it is still there. It
runs nothing and changes nothing.

IT IS A SHORTLIST, NOT A VERDICT, and that is a property of the thing it
reads rather than a weakness here. Guards in this directory write their plant
tuples in at least four orders, and some build a needle rather than quoting
one, so a plant whose needle this cannot see reads as one that cannot be
placed. Checked against the real planters on 16 December 2026: of three
guards it named, two were right to the plant - three and four - and one had
nothing wrong with it at all. So each line is a thing to go and run `--plant`
on, and the number at the top is an upper bound.

    python qa/_plants-that-cannot-be-planted.py          # the faults
    python qa/_plants-that-cannot-be-planted.py --all    # every plant
"""
from __future__ import annotations

import ast
import io
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def _text(path: Path) -> str:
    return path.open(encoding="utf-8", newline="").read()


def _strings(tree: ast.Module) -> dict[str, str]:
    """Module-level names bound to a plain string.

    Guards keep a needle in a constant - `MARKER = "claim_override_id: ..."` -
    and a file in one too, sometimes as a path relative to a `SRC` elsewhere
    in the file. Without these, the plant's real needle is invisible here and
    the sweep reports a guard that is perfectly fine.
    """
    out: dict[str, str] = {}
    for node in tree.body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and isinstance(node.value, ast.Constant)
                and isinstance(node.value.value, str)):
            out[node.targets[0].id] = node.value.value
    return out


def _constants(tree: ast.Module) -> dict[str, Path]:
    """Module-level names that resolve to a file, however they were written.

    Guards spell the same thing four ways - `ROOT / "a" / "b"`, a plain
    string, `ROOT / "a/b"` - so the resolution is by walking the expression
    rather than by matching one shape.
    """
    out: dict[str, Path] = {}

    def resolve(node) -> Path | None:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return Path(node.value)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            left, right = resolve(node.left), resolve(node.right)
            if left is not None and right is not None:
                return left / right
            return None
        if isinstance(node, ast.Name):
            if node.id in ("ROOT",):
                return ROOT
            if node.id in ("HERE",):
                return HERE
            return out.get(node.id)
        if isinstance(node, ast.Call):
            # Path(...) / Path(__file__).resolve().parent and friends - not
            # worth unwinding; the names above cover what guards actually use.
            return None
        return None

    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Name):
            continue
        got = resolve(node.value)
        if got is not None:
            out[target.id] = got
    return out


def plants_in(path: Path):
    """Each plant as (target file, needle), or nothing if there are none."""
    try:
        tree = ast.parse(_text(path))
    except SyntaxError:
        return []
    names = _constants(tree)
    words = _strings(tree)
    #: A string constant that names a file under one of this guard's own
    #: directories. `DOING = "components/Doing.tsx"` is a path and a needle is
    #: not, and the difference is whether anything is there.
    # A BARE STRING IS NOT A PATH UNTIL SOMETHING IS THERE.
    #
    # `_constants` reads any string constant as a Path, so
    # `DOING = "components/Doing.tsx"` became the relative path
    # `components/Doing.tsx` - which exists nowhere, and the sweep reported
    # ten perfectly good plants as targeting a file that is not there.
    # Dropped here so the promotion below can find where it really lives.
    names = {k: v for k, v in names.items() if v.exists()}
    for key, value in words.items():
        if key in names:
            continue
        for base in list(names.values()) + [ROOT]:
            try:
                if (base / value).is_file():
                    names[key] = base / value
                    break
            except OSError:
                continue
    found = []
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Name) or target.id != "PLANTS":
            continue
        if not isinstance(node.value, (ast.List, ast.Tuple)):
            continue
        for entry in node.value.elts:
            if not isinstance(entry, (ast.Tuple, ast.List)) or len(entry.elts) < 2:
                continue
            # THE TUPLE'S ORDER IS NOT ONE ORDER.
            #
            # Guards in this directory write `(path, find, hurt, label, says)`
            # and `(label, find, hurt, says)` and more. Reading element one as
            # the needle therefore reported a dozen guards as broken because
            # element one was an English sentence, which is a sweep nobody
            # would read twice. So the PATH is whichever element resolves to a
            # file, and the plant is placeable if ANY of its strings is still
            # in that file - which is conservative in the right direction:
            # it cannot cry wolf, and a plant where nothing matches is dead
            # whichever element was the needle.
            file = None
            strings: list[str] = []
            for part in entry.elts:
                if isinstance(part, ast.Name):
                    # A NAME IS EITHER THE FILE OR THE NEEDLE, and this used
                    # to assume the first. `MARKER = "claim_override_id: ..."`
                    # is a needle kept in a constant, and it was swallowed by
                    # the path branch and never counted - so a guard whose
                    # plant was perfectly placeable was reported as dead,
                    # which is the sweep making the mistake it exists to find.
                    got = names.get(part.id)
                    if got is not None and file is None:
                        file = got
                    elif part.id in words:
                        strings.append(words[part.id])
                elif isinstance(part, ast.BinOp):
                    try:
                        got = _constants(ast.Module(
                            body=[ast.Assign(
                                targets=[ast.Name(id="x", ctx=ast.Store())],
                                value=part)], type_ignores=[])).get("x")
                    except Exception:                            # noqa: BLE001
                        got = None
                    if got is not None and file is None:
                        file = got
                elif isinstance(part, ast.Name) and part.id in words:
                    strings.append(words[part.id])
                elif isinstance(part, ast.Constant) and isinstance(part.value, str):
                    if file is None and ("/" in part.value
                                         and (ROOT / part.value).exists()):
                        file = ROOT / part.value
                    elif len(part.value.strip()) >= 12:
                        strings.append(part.value)
            if file is None or not strings:
                continue
            found.append((file, strings))
    return found


def main() -> int:
    show_all = "--all" in sys.argv
    dead: list[str] = []
    several: list[str] = []
    checked = guards = 0

    for guard in sorted(HERE.glob("*.py")):
        if guard.name == Path(__file__).name:
            continue
        plants = plants_in(guard)
        if not plants:
            continue
        guards += 1
        #: Whether this guard's planter demands a single occurrence. Several
        #: is only a fault where it is - a planter that replaces every copy
        #: is the stronger one.
        strict = "count(find) != 1" in _text(guard)
        for file, strings in plants:
            checked += 1
            if not file.exists():
                dead.append(f"{guard.name}: plants into {file.name}, which is "
                            f"not there")
                continue
            body = _text(file)

            def hits(text: str) -> int:
                n = body.count(text)
                if n == 0 and "\r\n" in body:
                    n = body.count(text.replace("\n", "\r\n"))
                if n == 0 and "\n" in text:
                    n = body.count(text.replace("\r\n", "\n"))
                return n

            counts = [(hits(text), text) for text in strings]
            best = max(counts, key=lambda c: c[0])
            n, needle = best
            head = " ".join(needle.split())[:58]
            if n == 0:
                needle = max(strings, key=len)
                head = " ".join(needle.split())[:58]
                dead.append(f"{guard.name}\n      cannot plant into "
                            f"{file.name}: {head!r}")
            elif n > 1 and strict:
                several.append(f"{guard.name}\n      {n} matches in "
                               f"{file.name} and its planter wants one: "
                               f"{head!r}")
            elif show_all:
                print(f"  ok   {guard.name}: {head!r}")

    print(f"\n{checked} plants across {guards} guards\n")
    if dead:
        print(f"{len(dead)} LOOK UNPLACEABLE - confirm each with that "
              f"guard's own --plant before believing it:")
        for line in dead:
            print(f"  - {line}")
    if several:
        print(f"\n{len(several)} match more than once under a planter that "
              f"demands exactly one, so they print COULD NOT PLANT:")
        for line in several:
            print(f"  - {line}")
    if not dead and not several:
        print("Every plant in this directory can still be placed.")
    return 1 if (dead or several) else 0


if __name__ == "__main__":
    raise SystemExit(main())
