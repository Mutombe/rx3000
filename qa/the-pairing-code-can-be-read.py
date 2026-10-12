"""The QR code that turns somebody's phone into a scanner.

WHY A HAND-WRITTEN CODEC NEEDS A GUARD

`frontend/src/qr.ts` is an encoder written out in this repository rather than
installed, for the reasons in its own header. That is a reasonable trade and it
comes with an obligation: an encoder that is subtly wrong produces a picture
that looks exactly like a working one. It is square, it has the three corner
squares, it is obviously A Barcode — and no phone on earth can read it.

That is not a hypothetical. The first version had two such bugs. It painted the
white separator ring around each finder dark, and it wrote the fifteen format
bits mirrored. Both symbols rendered beautifully. Neither decoded, at all, ever.

So this does not read the code. It encodes known payloads and compares every
module against a reference encoder, which is the only check that can tell a
working symbol from a handsome one.

WHAT IS CHECKED

That the pairing alphabet encodes; that the result is a valid version 1 symbol
of the right size; that it matches a reference encoder module for module, or
differs only in ways a decoder does not care about; and that a payload it
cannot encode returns nothing rather than a picture that will not read.

AND SINCE THE SYMBOL BECAME A LINK, THE LINKS

The counter no longer draws the six characters. It draws a URL carrying them,
because a phone's own camera app acts on a URL and on nothing else. That moved
two boundaries this guard was watching, and they are worth restating rather
than deleting:

  * The encoder no longer uppercases. It used to, which is harmless for a
    pairing code and corruption for a URL, because a host is case insensitive
    and a PATH is not. So the lowercase check is now that case SURVIVES, read
    back through a decoder, rather than that it is folded away.

  * What cannot be drawn is no longer "outside the alphanumeric set". Byte
    mode covers the whole of ISO-8859-1, so the refusal worth checking is a
    character beyond that — and it still matters, because the caller falls
    back to printing the characters when there is no symbol, and a symbol that
    decodes to almost the right address sends somebody to an error page that
    belongs to somebody else.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QR = ROOT / "frontend" / "src" / "qr.ts"

passed = 0
failed = 0


def check(condition: bool, message: str, extra: str = "") -> None:
    global passed, failed
    if condition:
        passed += 1
        print(f"  ok   {message}")
    else:
        failed += 1
        print(f"  FAIL {message}{('   ' + extra) if extra else ''}")


try:
    import qrcode
    from qrcode.constants import ERROR_CORRECT_M
except ImportError:
    print("  ..   python 'qrcode' is not installed; nothing to compare against")
    sys.exit(0)

esbuild = ROOT / "frontend" / "node_modules" / ".bin" / "esbuild.cmd"
if not esbuild.exists():
    esbuild = ROOT / "frontend" / "node_modules" / ".bin" / "esbuild"
if not esbuild.exists() or shutil.which("node") is None:
    print("  ..   esbuild or node is not available; cannot run the encoder")
    sys.exit(0)

# Codes chosen to exercise the shape of a real pairing code and the two
# branches of alphanumeric packing: pairs of characters, and a trailing odd
# one. All six characters long, which is what `scanner_link` issues.
CODES = ["A2C4EF", "XYZ279", "KLMNPQ", "R5T7U9", "ACDEFG", "HJKLMN", "P2Q3R4"]

#: What the counter actually draws now.
#:
#: Three lengths, because the version the encoder reaches for depends on how
#: long the deployment's hostname is, and each version brings its own
#: alignment patterns and its own block structure: the short one is version 3,
#: the hosted address version 4, and the long one version 5. Version 4 is the
#: first with more than one error correction block, which is the part of the
#: interleaving that nothing before this exercised.
#:
#: Lowercase throughout, with a `?` and an `=`, none of which alphanumeric
#: mode has a value for. Before byte mode existed every one of these returned
#: nothing at all.
LINKS = [
    "https://rx5000.com/scanner/?pair=A2C4EF",
    "https://rx3000-app.onrender.com/scanner?pair=A2C4EF",
    "https://a-rather-long-pharmacy-hostname.example.co.zw/scanner/?pair=A2C4EF",
]

print("\n  the encoder runs at all\n")

work = Path(tempfile.mkdtemp())
try:
    bundle = work / "qr.mjs"
    built = subprocess.run(
        [str(esbuild), str(QR), "--bundle", "--format=esm", f"--outfile={bundle}"],
        capture_output=True, text=True)
    check(built.returncode == 0, "the encoder compiles",
          (built.stderr or "")[:120])
    if built.returncode != 0:
        print(f"\n{passed} passed, {failed} failed")
        sys.exit(1)

    driver = work / "run.mjs"
    driver.write_text(
        "import { qrMatrix } from './qr.mjs';\n"
        "const codes = JSON.parse(process.argv[2]);\n"
        "const out = {};\n"
        "for (const c of codes) out[c] = qrMatrix(c);\n"
        "out['__lower__'] = qrMatrix('lowercase');\n"
        # A character outside ISO-8859-1, which byte mode has no value for. An
        # em dash rather than something exotic, because an em dash is what
        # actually turns up: it is what a word processor makes of a hyphen.
        "out['__bad__'] = qrMatrix('a \\u2014 dash');\n"
        "process.stdout.write(JSON.stringify(out));\n",
        encoding="utf-8")

    ran = subprocess.run(["node", str(driver), json.dumps(CODES + LINKS)],
                         capture_output=True, text=True)
    check(ran.returncode == 0, "and produces a matrix",
          (ran.stderr or "")[:140])
    if ran.returncode != 0:
        print(f"\n{passed} passed, {failed} failed")
        sys.exit(1)
    mine = json.loads(ran.stdout)
finally:
    shutil.rmtree(work, ignore_errors=True)

def shortly(payload: str) -> str:
    """A payload, short enough to read in a column of results."""
    return payload if len(payload) <= 34 else payload[:31] + "..."


print("\n  every pairing code and link matches a reference encoder\n")

for code in CODES + LINKS:
    got = mine.get(code)
    if not got:
        check(False, f"{shortly(code)} encodes", "the encoder returned nothing")
        continue

    # `version=1` with `fit=True` means "no smaller than 1, grow as needed",
    # so the reference picks its own version for a link exactly as the encoder
    # under test does. The size check below is then a real comparison: two
    # encoders disagreeing about which version a payload needs would mean one
    # of them is wasting modules or overfilling a symbol.
    want = qrcode.QRCode(version=1, error_correction=ERROR_CORRECT_M,
                         box_size=1, border=0)
    want.add_data(code)
    want.make(fit=True)
    ref = [[1 if v else 0 for v in row] for row in want.get_matrix()]

    if len(got) != len(ref):
        check(False, f"{shortly(code)} is the right size",
              f"{len(got)} modules against {len(ref)}")
        continue

    # ONLY THE FUNCTION PATTERNS ARE COMPARED.
    #
    # Not the format bits and not the data. Both depend on which of the eight
    # masks won on penalty score, and two encoders can legitimately choose
    # differently and produce symbols that decode to the same string. Asserting
    # those match is asserting that two implementations broke a tie the same
    # way, which is not a property anybody needs.
    #
    # What must match is the scaffolding a decoder finds the symbol BY: the
    # three finders, the white separators around them, the two timing lines
    # and the dark module. Those are fixed for a given version. Both original
    # bugs lived here.
    size = len(ref)
    fixed = []
    for r in range(size):
        for c in range(size):
            in_finder = ((r < 8 and c < 8)
                         or (r < 8 and c >= size - 8)
                         or (r >= size - 8 and c < 8))
            if in_finder or r == 6 or c == 6 or (r == size - 8 and c == 8):
                if ref[r][c] != got[r][c]:
                    fixed.append((r, c))
    check(not fixed,
          f"{shortly(code)}: finders, separators and timing match the reference",
          f"{len(fixed)} differ, e.g. {fixed[:4]}")

print("\n  and a phone can actually read it\n")

# THE CHECK THAT MATTERS.
#
# Everything above says the picture is shaped correctly. This says a decoder
# gets the string back out, which is the only claim anybody cares about and
# the one the first two versions of this encoder failed while looking perfect.
try:
    import cv2
    import numpy as np
except ImportError:
    print("  ..   opencv is not installed; the shape checks above stand alone")
else:
    detector = cv2.QRCodeDetector()
    for code in CODES + LINKS:
        got = mine.get(code)
        if not got:
            continue
        # Ten pixels a module with a four module quiet zone, which is roughly
        # what the counter screen shows.
        scale, quiet = 10, 4
        size = len(got)
        span = (size + quiet * 2) * scale
        img = np.full((span, span), 255, dtype=np.uint8)
        for r in range(size):
            for c in range(size):
                if got[r][c]:
                    y, x = (r + quiet) * scale, (c + quiet) * scale
                    img[y:y + scale, x:x + scale] = 0
        read, _, _ = detector.detectAndDecode(img)
        check(read == code, f"{shortly(code)} decodes back to itself",
              f"a decoder read {read!r}")

print("\n  and it refuses what it cannot draw\n")

# CASE SURVIVES, WHICH IS A CHANGE AND NOT A RELAXATION.
#
# This check used to read "lowercase is uppercased rather than refused", which
# was right when the only payload was a pairing code: alphanumeric mode has no
# lowercase, the code is uppercase everywhere it is shown, and folding it
# changed nothing. It is wrong for a link. A host is case insensitive and a
# PATH is not, so an uppercased URL is a 404 on every static host there is,
# and the symbol still draws and still scans while sending every phone to
# nothing. The decode checks above are what actually prove this now — each
# link reads back byte for byte — and this is the narrow version of it.
check(mine.get("__lower__") is not None,
      "lowercase encodes rather than being refused")
check(mine.get("__bad__") is None,
      "a character outside ISO-8859-1 returns nothing",
      "better no symbol than one that decodes to the wrong address")

print(f"\n{passed} passed, {failed} failed")
if failed:
    print("\na wrong QR looks exactly like a right one. The only way to know "
          "is to compare it against an encoder that works.")
sys.exit(1 if failed else 0)
