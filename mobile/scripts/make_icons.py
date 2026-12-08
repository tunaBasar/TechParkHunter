"""frontend/public/favicon.svg simgesinden Expo ikon/splash PNG'lerini üretir (Pillow).

Çalıştırma: python3 mobile/scripts/make_icons.py
Simge: teal zemin, beyaz büyüteç ve onay işareti (favicon.svg ile aynı geometri, 512 birim).
"""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parents[1] / "assets"
TEAL = (15, 118, 110, 255)
WHITE = (255, 255, 255, 255)
SS = 4  # süper örnekleme


def glyph(draw: ImageDraw.ImageDraw, size: int, scale: float, color) -> None:
    """favicon.svg glifini `scale` oranında ortalayarak çizer."""
    k = size * scale / 512
    off = size * (1 - scale) / 2

    def p(x, y):
        return (off + x * k, off + y * k)

    r, w = 110 * k, 38 * k
    cx, cy = p(236, 236)
    draw.ellipse([cx - r - w / 2, cy - r - w / 2, cx + r + w / 2, cy + r + w / 2], fill=color)
    draw.ellipse([cx - r + w / 2, cy - r + w / 2, cx + r - w / 2, cy + r - w / 2], fill=(0, 0, 0, 0))
    lw = 42 * k
    a, b = p(318, 318), p(402, 402)
    draw.line([a, b], fill=color, width=round(lw))
    for q in (a, b):
        draw.ellipse([q[0] - lw / 2, q[1] - lw / 2, q[0] + lw / 2, q[1] + lw / 2], fill=color)
    cw = 30 * k
    pts = [p(196, 236), p(226, 266), p(278, 206)]
    draw.line(pts, fill=color, width=round(cw), joint="curve")
    for q in (pts[0], pts[-1]):
        draw.ellipse([q[0] - cw / 2, q[1] - cw / 2, q[0] + cw / 2, q[1] + cw / 2], fill=color)


def render(name: str, size: int, *, bg=None, scale=1.0, color=WHITE, rounded=False) -> None:
    big = size * SS
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if bg:
        if rounded:
            d.rounded_rectangle([0, 0, big, big], radius=big * 112 / 512, fill=bg)
        else:
            d.rectangle([0, 0, big, big], fill=bg)
    # İç halkanın deliğini zemin rengiyle değil saydam çizdiğimiz için glifi ayrı katmanda çiz.
    layer = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    glyph(ImageDraw.Draw(layer), big, scale, color)
    img.alpha_composite(layer)
    img.resize((size, size), Image.LANCZOS).save(OUT / f"{name}.png")


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    render("icon", 1024, bg=TEAL, scale=0.78)  # iOS: tam kare, köşeyi sistem yuvarlar
    render("android-icon-foreground", 1024, scale=0.5)  # adaptif ikon güvenli alanı (%66) içinde
    render("android-icon-background", 1024, bg=TEAL, scale=0, color=(0, 0, 0, 0))
    render("android-icon-monochrome", 1024, scale=0.5)
    render("splash-icon", 1024, scale=0.9, color=WHITE)
    render("favicon", 48, bg=TEAL, scale=0.8, rounded=True)
    print("ikonlar:", OUT)
