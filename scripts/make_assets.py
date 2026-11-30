"""Generate the Snugger icon set.

Run with the project virtualenv:

    python scripts/make_assets.py

The result is assets/snugger.png (512 px) and assets/snugger.ico with the
small sizes Windows asks for. Everything is drawn here; there is no borrowed
artwork.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"

TERRACOTTA = (180, 86, 50)
TERRACOTTA_DARK = (142, 64, 37)
CREAM = (255, 252, 247)
GOLD = (184, 139, 69)


def _font(size: int) -> ImageFont.FreeTypeFont:
    candidates = [
        Path(r"C:\Windows\Fonts\georgiab.ttf"),
        Path(r"C:\Windows\Fonts\georgia.ttf"),
    ]
    for candidate in candidates:
        if candidate.exists():
            return ImageFont.truetype(str(candidate), size)
    return ImageFont.load_default()


def make(size: int = 1024) -> Image.Image:
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    margin = int(size * 0.045)
    radius = int(size * 0.225)
    box = (margin, margin, size - margin, size - margin)

    # A quiet vertical gradient, drawn in bands.
    top = margin
    bottom = size - margin
    for y in range(top, bottom):
        ratio = (y - top) / max(1, bottom - top)
        color = tuple(
            int(TERRACOTTA[i] + (TERRACOTTA_DARK[i] - TERRACOTTA[i]) * ratio)
            for i in range(3)
        )
        draw.line((margin, y, size - margin, y), fill=color + (255,))

    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle(box, radius=radius, fill=255)
    plate = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    plate.paste(image, (0, 0), mask)
    image = plate
    draw = ImageDraw.Draw(image)

    # Inner hairline, slightly lighter than the plate.
    inset = int(size * 0.075)
    draw.rounded_rectangle(
        (inset, inset, size - inset, size - inset),
        radius=int(radius * 0.82),
        outline=(255, 240, 228, 46),
        width=max(1, int(size * 0.006)),
    )

    letter = "s"
    font = _font(int(size * 0.60))
    bbox = draw.textbbox((0, 0), letter, font=font)
    width = bbox[2] - bbox[0]
    height = bbox[3] - bbox[1]
    x = (size - width) / 2 - bbox[0]
    y = (size - height) / 2 - bbox[1] - size * 0.035
    draw.text((x, y), letter, font=font, fill=CREAM + (255,))

    dot_radius = int(size * 0.038)
    dot_x = int(size * 0.705)
    dot_y = int(size * 0.275)
    draw.ellipse(
        (
            dot_x - dot_radius,
            dot_y - dot_radius,
            dot_x + dot_radius,
            dot_y + dot_radius,
        ),
        fill=GOLD + (255,),
    )
    return image


def main() -> int:
    ASSETS.mkdir(parents=True, exist_ok=True)
    master = make(1024)
    png = master.resize((512, 512), Image.Resampling.LANCZOS)
    png.save(ASSETS / "snugger.png")
    sizes = [16, 24, 32, 48, 64, 128, 256]
    master.save(
        ASSETS / "snugger.ico",
        format="ICO",
        sizes=[(size, size) for size in sizes],
    )
    print(f"Wrote {ASSETS / 'snugger.png'}")
    print(f"Wrote {ASSETS / 'snugger.ico'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
