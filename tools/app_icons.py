"""Build the two apps' icons and splash screens from the one mark.

    python tools/app_icons.py

WHY GENERATED RATHER THAN DRAWN

There is one RX5000 mark, at backend/app/assets/logo-mark.png, and it is
already the thing on the printed documents and in the interface. Hand cutting
six PNGs from it is six chances for the patient app and the staff app to end
up subtly different, and for both to drift from the paper the next time the
mark is touched. Re-run this instead.

WHY THE GROUND IS LIGHT, HAVING FIRST BEEN NAVY

The first build put the mark on the wordmark's own navy, which seemed obvious
and was wrong the moment it was looked at. The mark is half red and half
NAVY, drawn for the white paper it has always been printed on; on a navy
ground its navy half disappears and the icon reads as a red smear. Nothing in
the hex values said so. Looking at it did.

So both apps sit on near white, which is what the mark was designed for.

WHAT TELLS THEM APART

A ring, not a different ground. The staff app carries a navy rim; the patient
app does not. It reads at the size an icon is actually seen, it uses only the
brand's own colour, and it keeps the mark itself identical, which is the point:
they are one product and should look it.

ANDROID'S ADAPTIVE ICON CROPS

The launcher may mask the icon to a circle, a squircle or a rounded square,
and it crops hard: the outer 18 per cent on each side can be cut off entirely.
So the foreground is drawn into the middle 60 per cent and nothing of the mark
is ever near an edge. Getting this wrong is the icon with its corners shaved
off that nobody notices until it is on a phone.
"""
from __future__ import annotations

import pathlib

from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parent.parent
MARK = ROOT / "backend" / "app" / "assets" / "logo-mark.png"

#: Near white rather than white: a pure white icon has no edge against a pale
#: launcher wallpaper, and this is the tint brand.py already uses for a quiet
#: surface.
GROUND = "#f7f8fb"
#: The rim that marks the staff app, in the wordmark's lighter navy.
RIM = "#12306b"
APPS = {"patient": False, "staff": True}

#: What each file is for, and how much of its width the mark may occupy.
#:
#: `adaptive-icon` is the smallest because Android crops it hardest; `splash`
#: is small because a splash is a held breath, not a poster.
#: name -> (pixels, how much of the width the mark takes, where the rim sits)
#:
#: The rim inset is per plate and must leave the rim OUTSIDE the mark. The
#: first version used one inset for all four and drew a circle smaller than
#: the mark it was supposed to surround, so the ring cut straight through its
#: arms. Visible immediately at icon size and in no number anywhere.
#:
#: `None` means no rim: a splash is already captioned with the app's name, and
#: a 48px favicon has no room for one.
PLATES = {
    "icon.png": (1024, 0.62, 0.11),
    "adaptive-icon.png": (1024, 0.46, 0.21),
    "splash-icon.png": (1024, 0.34, None),
    "favicon.png": (48, 0.72, None),
}


def plate(mark: Image.Image, size: int, share: float,
          rim: float | None) -> Image.Image:
    from PIL import ImageDraw

    canvas = Image.new("RGBA", (size, size), GROUND)
    if rim is not None:
        inset = int(size * rim)
        width = max(2, int(size * 0.022))
        ImageDraw.Draw(canvas).ellipse(
            [inset, inset, size - inset, size - inset],
            outline=RIM, width=width)
    wide = max(1, int(size * share))
    scaled = mark.resize((wide, wide), Image.LANCZOS)
    at = (size - wide) // 2
    canvas.alpha_composite(scaled, (at, at))
    return canvas


def build() -> None:
    if not MARK.exists():
        raise SystemExit(f"{MARK} is missing; nothing to build from.")
    mark = Image.open(MARK).convert("RGBA")

    for app, rimmed in APPS.items():
        out = ROOT / "mobile" / "apps" / app / "assets"
        out.mkdir(parents=True, exist_ok=True)
        print(f"{app} on {GROUND}" + (f" with a {RIM} rim" if rimmed else ""))
        for name, (size, share, rim) in PLATES.items():
            path = out / name
            plate(mark, size, share, rim if rimmed else None).save(
                path, "PNG", optimize=True)
            print(f"  {name:20} {size}x{size}  "
                  f"{path.stat().st_size / 1024:5.1f} kB")


if __name__ == "__main__":
    build()
