"""Fonds verticaux des morceaux, dessinés en code : une scène par famille d'instrument (touches, rubans de cordes,
ondes de rosace, pulsations, portée) sur une palette nocturne tirée du titre. Rendu pur et déterministe : une même
graine donne toujours la même image."""
import math
import random
from io import BytesIO

from PIL import Image, ImageChops, ImageDraw, ImageFilter

W, H = 720, 1280
Color = tuple[int, int, int]

PALETTES: tuple[tuple[str, str, str, str], ...] = (
    ("#0b1426", "#123a4a", "#2ec4b6", "#9be7ff"),
    ("#120d2a", "#3a1f6b", "#ff5fa2", "#ffc2e2"),
    ("#1a0d12", "#5a1e2a", "#ff8a3d", "#ffd29a"),
    ("#07141a", "#0f3b3a", "#5cff9d", "#b4ffe0"),
    ("#0a0f2c", "#1c2f7a", "#6c8cff", "#c9d4ff"),
    ("#160b1e", "#4a1c4f", "#ff6f61", "#ffb38a"),
    ("#0f0e17", "#2d2a4a", "#f6c453", "#fff0c2"),
    ("#0a0a1f", "#2b145a", "#00d1ff", "#ff4ecd"),
)
SCENES = {"piano": "keys", "violon": "ribbons", "violin": "ribbons", "guitare": "rings", "guitar": "rings",
          "batterie": "pulse", "drums": "pulse"}


def _rgb(hex_: str) -> Color:
    return int(hex_[1:3], 16), int(hex_[3:5], 16), int(hex_[5:7], 16)


def scene_of(instrument: str | None) -> str:
    return SCENES.get((instrument or "").lower(), "staff")


def _base(deep: Color, mid: Color) -> Image.Image:
    mask = Image.linear_gradient("L").resize((W, H))
    return Image.composite(Image.new("RGB", (W, H), deep), Image.new("RGB", (W, H), mid), mask)


def _glow(rnd: random.Random, colors: list[Color]) -> Image.Image:
    """Halos flous dessinés au quart de la taille puis agrandis : le flou large y coûte seize fois moins."""
    small = Image.new("RGB", (W // 4, H // 4))
    d = ImageDraw.Draw(small)
    for c in colors:
        x, y, r = rnd.uniform(0, W / 4), rnd.uniform(0, H / 4), rnd.uniform(W / 10, W / 5)
        d.ellipse((x - r, y - r * 1.3, x + r, y + r * 1.3), fill=c)
    return small.filter(ImageFilter.GaussianBlur(28)).resize((W, H), Image.BICUBIC)


def _dim(c: Color, k: float) -> Color:
    return tuple(int(v * k) for v in c)  # type: ignore[return-value]


def _keys(d: ImageDraw.ImageDraw, rnd: random.Random, light: Color, accent: Color) -> None:
    y0, tilt, key = rnd.uniform(H * 0.55, H * 0.75), rnd.uniform(-0.22, -0.1), rnd.uniform(52, 70)
    for i in range(-4, int(W / key) + 6):
        x = i * key
        top = y0 + x * tilt
        d.polygon([(x + 3, top), (x + key - 3, top + key * tilt), (x + key - 3, top + key * tilt + 420),
                   (x + 3, top + 420)], fill=(*light, 38))
        if i % 7 not in (2, 6):
            bx = x + key * 0.68
            d.polygon([(bx, top + key * 0.68 * tilt - 4), (bx + key * 0.62, top + key * 1.3 * tilt - 4),
                       (bx + key * 0.62, top + key * 1.3 * tilt + 250), (bx, top + key * 0.68 * tilt + 250)],
                      fill=(*_dim(accent, 0.25), 150))


def _ribbons(d: ImageDraw.ImageDraw, rnd: random.Random, light: Color, accent: Color) -> None:
    a1, a2, f1, f2, p = rnd.uniform(60, 140), rnd.uniform(20, 60), rnd.uniform(1.2, 2.2), rnd.uniform(3, 5), rnd.random()
    n = rnd.randint(7, 11)
    for k in range(n):
        x0 = W * (0.15 + 0.7 * k / (n - 1))
        pts = [(x0 + a1 * math.sin((y / H * f1 + p) * math.tau) + a2 * math.sin((y / H * f2 + k * 0.07) * math.tau),
                float(y)) for y in range(-20, H + 21, 16)]
        d.line(pts, fill=(*(accent if k % 3 == 0 else light), 100 if k % 3 == 0 else 75), width=3 if k % 3 == 0 else 2)


def _rings(d: ImageDraw.ImageDraw, rnd: random.Random, light: Color, accent: Color) -> None:
    cx, cy = rnd.uniform(W * 0.2, W * 0.8), rnd.uniform(H * 0.35, H * 0.65)
    r, gap = 70.0, 18.0
    while r < H:
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(*light, max(20, int(130 - r / 10))), width=2)
        r += gap
        gap *= 1.09
    d.ellipse((cx - 64, cy - 64, cx + 64, cy + 64), fill=(*_dim(accent, 0.2), 170))
    for s in range(6):
        x = cx - 75 + s * 30
        d.line([(x - (s - 2.5) * 12, 0), (x + (s - 2.5) * 12, H)], fill=(*accent, 110), width=2)


def _pulse(d: ImageDraw.ImageDraw, rnd: random.Random, light: Color, accent: Color) -> None:
    for _ in range(3):
        cx, cy, r = rnd.uniform(0, W), rnd.uniform(H * 0.15, H * 0.85), rnd.uniform(90, 200)
        for k in range(4):
            rr = r + k * 46
            d.ellipse((cx - rr, cy - rr, cx + rr, cy + rr), outline=(*light, 70 - k * 15), width=6 - k)
    cx, cy = W / 2, H * rnd.uniform(0.4, 0.6)
    for k in range(40):
        a = k / 40 * math.tau + rnd.uniform(-0.03, 0.03)
        r0, r1 = rnd.uniform(160, 260), rnd.uniform(420, 900)
        d.line([(cx + r0 * math.cos(a), cy + r0 * math.sin(a)), (cx + r1 * math.cos(a), cy + r1 * math.sin(a))],
               fill=(*accent, 40), width=2)
    for _ in range(26):
        x, y, r = rnd.uniform(0, W), rnd.uniform(0, H), rnd.uniform(3, 12)
        d.ellipse((x - r, y - r, x + r, y + r), fill=(*light, rnd.randint(40, 110)))


def _staff(d: ImageDraw.ImageDraw, rnd: random.Random, light: Color, accent: Color) -> None:
    for band in range(rnd.randint(2, 3)):
        y0, amp, f, p = H * (0.25 + band * 0.27) + rnd.uniform(-40, 40), rnd.uniform(30, 90), rnd.uniform(0.6, 1.4), rnd.random()
        wave = lambda x, line: y0 + line * 16 + amp * math.sin((x / W * f + p) * math.tau)  # noqa: E731
        for line in range(5):
            d.line([(float(x), wave(x, line)) for x in range(-10, W + 11, 12)], fill=(*light, 95), width=2)
        for _ in range(rnd.randint(5, 9)):
            x = rnd.uniform(30, W - 30)
            y = wave(x, rnd.randint(0, 8) / 2)
            d.ellipse((x - 11, y - 8, x + 11, y + 8), fill=(*accent, 150))
            d.line([(x + 10, y), (x + 10, y - 58)], fill=(*accent, 120), width=3)


def _vignette() -> Image.Image:
    """Haut et bas assombris : le titre et les commandes restent lisibles par-dessus."""
    col = Image.new("L", (1, 64))
    col.putdata([int(255 * (0.55 + 0.45 * math.sin(math.pi * (y + 0.5) / 64) ** 0.6)) for y in range(64)])
    return col.resize((W, H), Image.BICUBIC).convert("RGB")


DRAW = {"keys": _keys, "ribbons": _ribbons, "rings": _rings, "pulse": _pulse, "staff": _staff}


def render(seed: int, scene: str) -> bytes:
    rnd = random.Random(seed)
    deep, mid, light, accent = (_rgb(c) for c in PALETTES[seed % len(PALETTES)])
    img = ImageChops.screen(_base(deep, _dim(mid, 0.45)), _glow(rnd, [_dim(mid, 0.7), _dim(light, 0.3), _dim(accent, 0.22)]))
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    DRAW[scene](ImageDraw.Draw(layer), rnd, light, accent)
    halo = layer.filter(ImageFilter.GaussianBlur(12))
    img = img.convert("RGBA")
    img.alpha_composite(halo)
    img = img.convert("RGBA")
    img.alpha_composite(halo)
    img.alpha_composite(layer.filter(ImageFilter.GaussianBlur(0.8)))
    grain = Image.frombytes("L", (W // 2, H // 2), rnd.randbytes(W * H // 4)).filter(ImageFilter.BoxBlur(1)).resize((W, H)).convert("RGB")
    img = Image.blend(img.convert("RGB"), ImageChops.overlay(img.convert("RGB"), grain), 0.05)
    img = ImageChops.multiply(img, _vignette())
    out = BytesIO()
    img.save(out, "JPEG", quality=82, progressive=True)
    return out.getvalue()
