"""Draw the Deney Tasarla Vi icon with Pillow: a face-centred design grid (3 x 3 points of a
2-factor CCF design inside its square) on a violet -> cyan gradient tile, the points in the
app's accent hues.

Usage: python packaging/make_icon.py
Writes packaging/deney_tasarla_vi.ico (16-256 px) and doe_gui/assets/deney_tasarla_vi.png (256 px).
Every colour comes from ``doe_gui.theme`` (the one place for colours).
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from doe_gui import theme  # noqa: E402  (pure Python, no Qt import at module level)

S = 1024  # draw large, downsample for smooth edges


def rgb(token: str, alpha: int = 255) -> tuple[int, int, int, int]:
    h = theme.color(token).lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha


def draw() -> Image.Image:
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    # background: rounded square, diagonal gradient primary (violet) -> primary_end (cyan)
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle([40, 40, S - 40, S - 40], radius=210, fill=255)
    a, b = rgb("primary"), rgb("primary_end")
    grad = Image.new("RGBA", (S, S))
    px = grad.load()
    for y in range(S):
        for x in range(0, S, 4):
            t = (x + y) / (2 * (S - 1))
            c = tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3)) + (255,)
            for dx in range(4):
                px[x + dx, y] = c
    img.paste(grad, (0, 0), mask)
    d = ImageDraw.Draw(img)
    c, h = S // 2, 250
    white = rgb("primary_fg")
    # the design region and its grid lines
    d.rounded_rectangle([c - h, c - h, c + h, c + h], radius=36, outline=white, width=28)
    soft = rgb("primary_fg", 110)
    d.line([(c - h, c), (c + h, c)], fill=soft, width=14)
    d.line([(c, c - h), (c, c + h)], fill=soft, width=14)

    def dot(x, y, r, token):
        d.ellipse([x - r, y - r, x + r, y + r], fill=rgb(token), outline=white, width=12)

    for x in (c - h, c + h):           # factorial corners
        for y in (c - h, c + h):
            dot(x, y, 66, "cyan")
    for x, y in ((c - h, c), (c + h, c), (c, c - h), (c, c + h)):   # face-centred axial points
        dot(x, y, 56, "orange")
    dot(c, c, 74, "pink")              # centre point
    return img


def main() -> int:
    big = draw()
    ico = ROOT / "packaging" / "deney_tasarla_vi.ico"
    png = ROOT / "doe_gui" / "assets" / "deney_tasarla_vi.png"
    png.parent.mkdir(parents=True, exist_ok=True)
    big.resize((256, 256), Image.LANCZOS).save(png)
    big.resize((256, 256), Image.LANCZOS).save(
        ico, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print(ico, png)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
