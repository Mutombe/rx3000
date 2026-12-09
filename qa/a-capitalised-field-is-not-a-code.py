"""No field we uppercase is compared to a lower-case literal anywhere.

THE BUG THIS EXISTS FOR, WHICH WAS ONE COMMIT FROM SHIPPING.

`caps.NAMES` lists the columns stored in capitals. `Product.category` was on
that list because it reads like a name. It is not a name, it is a
discriminator: `product.category == "airtime"` decides whether something is
stock at all and appears in seven places across the till, the scanner,
receiving and stock; `== "medicine"` gates what the dispensing console
offers.

Uppercase the column and every one of those comparisons is quietly False.
Airtime becomes ordinary stock. Nothing on any screen looks wrong, no request
fails, and the first anybody knows is a stock count that will not reconcile.

A FIELD THAT CODE COMPARES TO A FIXED STRING IS A CODE, whatever it is
called, and codes are not capitalised. This fails the day somebody adds one
to the list - which is how `category` got there.

It reads the source rather than the database on purpose: the fault is not a
bad row, it is a rule and a comparison that cannot both be right.
"""
from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend" / "app"
FRONTEND = ROOT / "frontend" / "src"

sys.path.insert(0, str(ROOT / "backend"))


#: Field names too ordinary to look for on their own. `name` is the name of
#: a browser error, a tool, a database dialect and three hundred local
#: variables; matched bare it reports `error.name === "NotFoundError"` as a
#: fault about a product. These are looked for only when qualified by the
#: model that owns them.
AMBIGUOUS = {"name", "role", "active", "category", "address"}


def _fields() -> set[str]:
    from app.caps import NAMES
    out: set[str] = set()
    for columns in NAMES.values():
        out.update(columns)
    return out


def _patterns() -> list[tuple[str, str]]:
    """(what to call it, regex source) for every capitalised field.

    A distinctive field - `active_ingredient`, `first_name`, `dosage_form` -
    is looked for anywhere. An ordinary one has to be written against its own
    model: `Product.name`, `product.name`, `self.product.name`. That misses
    `row.name` where `row` happens to hold a Product, and that is the honest
    limit of reading source rather than running it.
    """
    from app.caps import NAMES
    out: list[tuple[str, str]] = []
    for model, columns in NAMES.items():
        holders = "|".join(sorted({model, model.lower(),
                                   re.sub(r"(?<!^)([A-Z])", r"_\1",
                                          model).lower()}))
        for field in columns:
            if field in AMBIGUOUS:
                out.append((f"{model}.{field}",
                            rf"(?:{holders})\s*\.\s*{re.escape(field)}"))
            else:
                out.append((field,
                            rf"(?<![-\w]){re.escape(field)}"))
    return out


def _sources():
    for base, globs in ((BACKEND, ("*.py",)),
                        (FRONTEND, ("*.ts", "*.tsx"))):
        for pattern in globs:
            for path in base.rglob(pattern):
                if "__pycache__" in path.parts or "node_modules" in path.parts:
                    continue
                yield path


def faults() -> list[str]:
    fields = _fields()
    if not fields:
        return ["caps.NAMES is empty, so nothing is being capitalised. "
                "Was the rule removed without removing this guard?"]

    # `category == "airtime"`, `.filter(X.category == 'medicine')`,
    # `category: "otc"` and `category.in_(["a", "b"])` all count. A literal
    # that is already upper case does not - that one agrees with the rule.
    looked_for = [(says, re.compile(rf"""{src}\s*(?:===?|==)\s*["']([^"']+)["']"""),
                   re.compile(rf"""{src}\s*\.\s*in_\s*\(\s*[\[(]([^\])]*)[\])]"""))
                  for says, src in _patterns()]

    bad: list[str] = []
    for path in _sources():
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        where = path.relative_to(ROOT).as_posix()
        for line_no, line in enumerate(text.splitlines(), 1):
            stripped = line.strip()
            if stripped.startswith("#") or stripped.startswith("//"):
                continue
            for field, compared, within in looked_for:
                for literal in compared.findall(line):
                    if literal and literal != literal.upper():
                        bad.append(
                            f"{where}:{line_no} compares {field} to "
                            f'"{literal}". {field} is stored in capitals, so '
                            f"this is always False. Either take it out of "
                            f"caps.NAMES because it is a code, or compare "
                            f"case-insensitively.")
                for inside in within.findall(line):
                    for literal in re.findall(r"""["']([^"']+)["']""", inside):
                        if literal and literal != literal.upper():
                            bad.append(
                                f"{where}:{line_no} tests {field} against "
                                f'"{literal}". {field} is stored in capitals, '
                                f"so that value can never match.")
    return bad


def report() -> int:
    bad = faults()
    for line in bad:
        print(f"  {line}")
    if bad:
        print(f"\n{len(bad)} comparison(s) that a capitalised field can "
              f"never satisfy.")
        return 1
    print(f"ok   none of the {len(_fields())} capitalised field(s) is "
          f"compared to a lower-case literal")
    return 0


# ---------------------------------------------------------------- the plants
PLANTS = ("category back on the list",
          "a lower-case comparison on a name")

TARGET = ROOT / "backend" / "app" / "caps.py"
VICTIM = ROOT / "backend" / "app" / "helpers.py"


def _planted() -> int:
    import os
    import subprocess

    missed = []
    for which in PLANTS:
        if which == "category back on the list":
            path, original = TARGET, TARGET.read_text(encoding="utf-8")
            broken = original.replace(
                '"Product": ("name", "active_ingredient", "manufacturer", '
                '"dosage_form"),',
                '"Product": ("name", "active_ingredient", "manufacturer", '
                '"category", "dosage_form"),', 1)
        else:
            path, original = VICTIM, VICTIM.read_text(encoding="utf-8")
            broken = original.replace(
                'if not product or product.category == "airtime":',
                'if not product or product.manufacturer == "varichem":', 1)
        if broken == original:
            print(f"  MISS  {which}: the plant changed nothing, so its "
                  f"anchor no longer matches the source.")
            missed.append(which)
            continue
        try:
            path.write_text(broken, encoding="utf-8")
            run = subprocess.run(
                [sys.executable, "-E", str(pathlib.Path(__file__).resolve())],
                capture_output=True, text=True,
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
            caught = run.returncode != 0
            print(f"  {'caught' if caught else 'MISSED'}  {which}")
            if not caught:
                missed.append(which)
        finally:
            path.write_text(original, encoding="utf-8")
    return 1 if missed else 0


if __name__ == "__main__":
    if "--plant" in sys.argv:
        raise SystemExit(_planted())
    raise SystemExit(report())
