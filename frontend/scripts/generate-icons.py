"""Generate OfferFlow PWA icons (matches public/favicon.svg: white flow
arrow on brand green #0f7a45). Run: python3 scripts/generate-icons.py
Requires Pillow. Icons are committed; rerun only if the brand mark changes.
"""
from pathlib import Path

from PIL import Image, ImageDraw

GREEN = (15, 122, 69, 255)  # --color-brand-600
WHITE = (255, 255, 255, 255)
OUT = Path(__file__).resolve().parent.parent / "public" / "icons"
SS = 4  # supersampling factor for smooth edges


def draw_mark(draw: ImageDraw.ImageDraw, size: int, scale: float) -> None:
    """Flow-arrow mark from the 32x32 favicon grid, centered, `scale` of size."""
    unit = size * scale / 32
    offset = (size - 32 * unit) / 2
    pts = [(x * unit + offset, y * unit + offset)
           for x, y in [(8, 21.5), (13.5, 16), (17.5, 20), (24, 13.5)]]
    head = [(x * unit + offset, y * unit + offset)
            for x, y in [(19.5, 13.5), (24, 13.5), (24, 18)]]
    width = max(1, round(2.6 * unit))
    for line in (pts, head):
        draw.line(line, fill=WHITE, width=width, joint="curve")
        r = width / 2  # round caps
        for x, y in (line[0], line[-1]):
            draw.ellipse([x - r, y - r, x + r, y + r], fill=WHITE)


def icon(size: int, *, rounded: bool, mark_scale: float) -> Image.Image:
    big = size * SS
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    if rounded:
        draw.rounded_rectangle([0, 0, big - 1, big - 1], radius=big * 8 / 32, fill=GREEN)
    else:  # full-bleed: the platform applies its own mask (maskable / iOS)
        draw.rectangle([0, 0, big, big], fill=GREEN)
    draw_mark(draw, big, mark_scale)
    return img.resize((size, size), Image.LANCZOS)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    icon(192, rounded=True, mark_scale=1.0).save(OUT / "icon-192.png")
    icon(512, rounded=True, mark_scale=1.0).save(OUT / "icon-512.png")
    # Maskable: keep the mark inside the ~80% safe zone.
    icon(512, rounded=False, mark_scale=0.62).save(OUT / "icon-maskable-512.png")
    icon(180, rounded=False, mark_scale=0.85).save(OUT / "apple-touch-icon.png")
    print(f"wrote icons to {OUT}")


if __name__ == "__main__":
    main()
