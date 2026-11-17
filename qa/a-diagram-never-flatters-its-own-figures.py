"""No chart on a report draws anything that is not in the data.

WHY THIS GUARD EXISTS

Two charts on the export documents were drawn in fake three dimensions, and
both of them lied about the figures they carried. Not in a way anybody would
call a bug - nothing crashed, no total was wrong, and the numbers printed
beside the ink were correct. The PICTURE was wrong, and a picture is read
first and believed longest.

  THE PIE. A disc tilted away from the reader with a wall under it. Tilting
  foreshortens the disc, so a slice's area stops being proportional to its
  share, and the extruded wall belongs to whichever slice happens to be at
  the front. Three branches on exactly a third each drew as three visibly
  different wedges above three labels that all read "33%". The shading was
  also drawn on the WRONG HALF - `sin > 0` is the top of an ellipse on a PDF
  canvas, where y increases upwards - so dark wedges stuck out of the rim.

  THE COLUMNS. Each column had a lit cap drawn at `high + depth * 0.62`,
  which put the top of the ink six points ABOVE the value it marked. Every
  column overstated itself, and a reader comparing a column against the
  gridline behind it read the wrong number off their own eyes.

  AND THE ARITHMETIC. Each share was rounded on its own, so three thirds
  printed 33%, 33%, 33% and anybody who added them up got 99.

What all three have in common is that the fault is invisible to every test
that checks figures, because the figures were never wrong. Only the drawing
was. So this reads the drawing.

Run it from the repository root:

    python -E qa/a-diagram-never-flatters-its-own-figures.py
    python -E qa/a-diagram-never-flatters-its-own-figures.py --plant
"""

from __future__ import annotations

import io
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "backend"))

CHARTS = os.path.join(ROOT, "backend", "app", "services", "report_charts.py")

# Imported for its module, which builds an engine from DATABASE_URL. A
# scratch file, set BEFORE the import - see `a-guard-gets-its-own-database`.
import tempfile                                               # noqa: E402
SCRATCH = os.path.join(tempfile.gettempdir(), "rx5000-diagram-guard.sqlite")
os.environ["DATABASE_URL"] = "sqlite:///%s" % SCRATCH.replace("\\", "/")


def text() -> str:
    return io.open(CHARTS, encoding="utf-8", newline="").read().replace(
        "\r\n", "\n")


def code_only(source: str) -> str:
    """The source with its prose taken out.

    Needed because this guard talks about the very thing it forbids: the note
    above the flattened columns explains that the old ones put a lit cap at
    `high + depth * 0.62`, and a naive scan for "depth" finds that sentence
    and reports the fault it is describing. Comments and docstrings are
    dropped so the scan reads only what is drawn.
    """
    marks = ('"' * 3, "'" * 3)
    out, in_doc = [], False
    for line in source.split("\n"):
        bare = line.strip()
        if bare.startswith(marks):
            # A one-line docstring opens and closes on the same line.
            if len(bare) < 6 or not bare.endswith(bare[:3]):
                in_doc = not in_doc
            continue
        if in_doc or bare.startswith("#"):
            continue
        out.append(line.split("  #")[0])
    return "\n".join(out)


def body_of(source: str, opener: str) -> str:
    where = source.find(opener)
    if where < 0:
        return ""
    end = source.find("\nclass ", where + len(opener))
    return source[where:end if end > 0 else len(source)]


def faults() -> list[str]:
    said: list[str] = []
    from app.services import report_charts as rc

    # ---- every share adds up to a hundred -------------------------------
    #
    # Rounded down and the remainder handed out, so three thirds come to
    # 34/33/33 rather than 33/33/33.
    for values in ([1, 1, 1], [1, 1, 1, 1, 1, 1], [1, 3, 6], [7, 7, 7, 7],
                   [0.1, 0.2, 0.7], [5, 5, 5, 5, 5, 5, 5]):
        got = rc.Shares._shares(values)
        if sum(got) != 100:
            said.append(
                "%r is drawn as %r, which adds up to %d. A reader who totals "
                "the labels on a share chart and does not get a hundred stops "
                "believing the chart." % (values, got, sum(got)))
        if len(got) != len(values):
            said.append("%r loses a part on the way to %r." % (values, got))
        # ORDER IS KEPT. A part bigger than another must never come back
        # smaller. Two EQUAL parts may differ by the one point the remainder
        # hands out - that is the arithmetic working, not a reordering, and
        # an earlier version of this check called it a fault.
        if any(values[i] > values[j] and got[i] < got[j]
               for i in range(len(values)) for j in range(len(values))):
            said.append(
                "Rounding %r to %r puts a smaller part above a bigger one, "
                "so the blocks no longer rank the way the figures do."
                % (values, got))

    # ---- a share chart of identical parts says nothing -------------------
    S = rc.Slice
    same = [S(label="a", value=10, colour=rc.SERIES[0]),
            S(label="b", value=10, colour=rc.SERIES[1]),
            S(label="c", value=10, colour=rc.SERIES[2])]
    if rc.pie_is_honest(same):
        said.append(
            "Three parts of exactly the same size are offered as a share "
            "chart. An equal split is what a figure NOBODY HAS SET looks "
            "like - three branches each showing the group's own target - and "
            "drawing it reads as a finding about the business.")
    spread = [S(label="a", value=50, colour=rc.SERIES[0]),
              S(label="b", value=30, colour=rc.SERIES[1]),
              S(label="c", value=20, colour=rc.SERIES[2])]
    if not rc.pie_is_honest(spread):
        said.append(
            "A genuine 50/30/20 split is refused, which empties the reports "
            "of the one chart this is for.")

    source = code_only(text())

    # ---- nothing is drawn in a dimension the data does not have ----------
    for name, opener in (("the share chart", "class Shares(Flowable):"),
                         ("the column chart", "class Columns3D(Flowable):")):
        body = body_of(source, opener)
        if not body:
            said.append("%s is gone." % name)
            continue
        for tell, why in (
            ("depth", "an extruded depth"),
            ("0.62", "the cap offset the old three-dimensional columns used"),
            ("darker(", "a shaded side face"),
            ("lighter(", "a lit top face"),
        ):
            if tell in body:
                said.append(
                    "%s draws %s. Ink that is not a measurement sits on top "
                    "of ink that is, and on both of these charts it used to "
                    "sit exactly where the reader looks to read the value."
                    % (name, why))

    # ---- a column's top edge IS its value --------------------------------
    columns = body_of(source, "class Columns3D(Flowable):")
    if "_column(canvas" not in columns:
        said.append(
            "The columns are no longer drawn by `_column`, which is the one "
            "place that keeps the foot square on the axis and the top edge "
            "on the value.")
    helper = source[source.find("def _column("):source.find(
        "class Columns3D(Flowable):")]
    if "min(r, w / 2, h)" not in helper:
        said.append(
            "A column's corner radius is not held under its own height, so a "
            "short column is drawn as a lozenge floating near nought.")

    # ---- and the share chart is a bar, with a legend ---------------------
    shares = body_of(source, "class Shares(Flowable):")
    if "roundRect" not in shares:
        said.append("The share chart no longer draws blocks.")
    if "THICK" not in shares or "28" not in shares:
        said.append(
            "The part-to-whole bar has lost its ceiling. Past about 28 points "
            "it reads as a band of colour rather than as a measurement.")
    if "math.cos" in shares or "math.sin" in shares:
        said.append(
            "The share chart is drawing on a circle again. A share read off "
            "an angle is read badly; read off a length it is read well.")

    return said


def report(said: list[str]) -> int:
    if not said:
        print("ok  no diagram draws anything that is not in the data")
        return 0
    for one in said:
        print(" -", one)
    return 1


def plant() -> int:
    """Each fault put back, in a fresh process.

    `report_charts` is imported inside `faults`, so rewriting it here would
    test the copy already in memory - `a-plant-needs-a-fresh-process`.
    """
    ok = True

    def planted(old: str, new: str, word: str, what: str) -> bool:
        body = io.open(CHARTS, encoding="utf-8", newline="").read()
        nl = "\r\n" if "\r\n" in body else "\n"
        old, new = old.replace("\n", nl), new.replace("\n", nl)
        if old not in body:
            print("%-44s COULD NOT PLANT" % what)
            return False
        io.open(CHARTS, "w", encoding="utf-8", newline="").write(
            body.replace(old, new, 1))
        try:
            run = subprocess.run([sys.executable, "-E", os.path.abspath(__file__)],
                                 capture_output=True, text=True, cwd=ROOT)
            caught = word in (run.stdout + run.stderr)
        finally:
            io.open(CHARTS, "w", encoding="utf-8", newline="").write(body)
        print("%-44s %s" % (what, "seen" if caught else "MISSED"))
        return caught

    # Each share rounded on its own, so three thirds come to 99.
    ok = planted(
        "        for i in order[:max(0, left)]:\n            down[i] += 1",
        "        for i in order[:0]:\n            down[i] += 1",
        "adds up to 99",
        "shares that do not total a hundred") and ok

    # The equal split, offered as a finding again.
    ok = planted(
        "    spread = max(p.value for p in parts) - min(p.value for p in parts)\n"
        "    return spread > total * 0.005",
        "    return True",
        "reads as a finding about the business",
        "an equal split drawn as a share") and ok

    # The extrusion, back on the columns.
    ok = planted(
        "            canvas.setFillColor(hue)\n"
        "            _column(canvas, x0, low, bar_w, max(0.6, high - low),",
        "            canvas.setFillColor(lighter(hue, 0.30))\n"
        "            _column(canvas, x0, low, bar_w, max(0.6, high - low),",
        "a lit top face",
        "shading back on the columns") and ok

    # And the share chart, back on a circle.
    ok = planted(
        "            canvas.roundRect(x, y, w, thick, 3.5, fill=1, stroke=0)",
        "            canvas.roundRect(x + math.cos(0.0), y, w, thick, 3.5,\n"
        "                             fill=1, stroke=0)",
        "drawing on a circle again",
        "the share chart back on an angle") and ok

    # A column rounded at both ends, floating off its own axis.
    ok = planted(
        "    r = max(0.0, min(r, w / 2, h))",
        "    r = max(0.0, min(r, w / 2))",
        "floating near nought",
        "a column lifted off the baseline") and ok

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
