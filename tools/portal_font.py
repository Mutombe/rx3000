"""Put Manrope on the public portals, cheaply enough that it is not a cost.

    python tools/portal_font.py

WHY THIS NEEDED AN ARGUMENT

`portal.css` sets the operating system's own font stack, deliberately, with
the comment: "no fetched font, nothing that costs a round trip on a Zimbabwean
mobile connection." That was the right call against the obvious alternative,
which is a stylesheet link to a font host: a third party DNS lookup, a TLS
handshake and two files, on a connection that drops.

It is the wrong call against this one. The portals are the only part of this
product anybody outside the pharmacy ever sees, and they were the only part
not wearing the product's typeface: the printed documents set Manrope, the
staff application set Inter, and the portals set whatever the handset
happened to have, which on a cheap Android is Roboto and on an iPhone is
something else. Three answers to one question, and the one the public sees
was the one nobody chose.

WHAT MAKES IT AFFORDABLE

  SUBSET. The full family is about 71kB a weight. Cut to the characters a
  pharmacy's own paperwork uses, it is nearer 14kB, and woff2 compresses
  what is left.

  TWO WEIGHTS, not five. The portals set 400, 500, 600, 650 and 700. Shipping
  five files to honour that is absurd; 400 and 700 are shipped and the browser
  synthesises nothing, because 500 and 600 round to the nearer real weight and
  650 to bold. A reader cannot tell, and it halves the bytes.

  SELF HOSTED. Same origin, same connection, already warm. No third party.

  font-display: swap. This is the part that answers the original objection
  properly rather than arguing with it. Text paints IMMEDIATELY in the system
  font and swaps when Manrope arrives. A patient on a dead connection sees
  exactly what they see today, at the same moment they see it today, and
  never a blank screen waiting on a typeface.

Re-run when the fonts in backend/app/assets/fonts change. The output is
committed, so nobody needs Python to build the front end.
"""
from __future__ import annotations

import pathlib

from fontTools.subset import main as subset

ROOT = pathlib.Path(__file__).resolve().parent.parent
FONTS = ROOT / "backend" / "app" / "assets" / "fonts"
OUT = ROOT / "frontend" / "src" / "portal" / "fonts"

#: The two the portals actually need. See the module note on why not five.
WEIGHTS = {"Regular": 400, "Bold": 700}

#: ASCII, Latin-1 and Latin Extended-A for names, then the marks a pharmacy's
#: paperwork uses. Identical to tools/doc_font.py's set on purpose: one
#: product, one repertoire, and a character that renders on a printed label
#: must render on the portal that announced it.
CHARS = (
    "".join(chr(c) for c in range(0x20, 0x7F))
    + "".join(chr(c) for c in range(0xA0, 0x180))
    + "·–—‘’“”…°±×÷"
    + "€£™©®−  ½¼¾"
)


def build() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    unicodes = ",".join(f"U+{ord(c):04X}" for c in sorted(set(CHARS)))
    total = 0
    for name, weight in WEIGHTS.items():
        src = FONTS / f"Manrope-{name}.ttf"
        if not src.exists():
            raise SystemExit(f"{src} is missing; nothing to subset.")
        dst = OUT / f"manrope-{weight}.woff2"
        subset([
            str(src),
            f"--unicodes={unicodes}",
            "--layout-features=kern,liga",
            "--flavor=woff2",
            "--no-hinting",
            "--desubroutinize",
            f"--output-file={dst}",
        ])
        size = dst.stat().st_size
        total += size
        print(f"  manrope-{weight}.woff2  {size / 1024:5.1f} kB "
              f"(from {src.stat().st_size / 1024:.0f} kB)")
    print(f"  {'total':<22} {total / 1024:5.1f} kB")
    print("\nReferenced by frontend/src/portal/portal.css. Vite fingerprints "
          "the files, so they cache forever and change name when they change.")


if __name__ == "__main__":
    build()
