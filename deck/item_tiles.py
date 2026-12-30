"""Tiles for live items (sessions and the like), on the glass from tiles.py.

Top row: program glyph (left), remote cloud (middle), status badge (right).
Below: project name on one or two lines, then the tab name when it says something.
Drawn at 288px for a 72px key, so 4px here is one pixel on the deck.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageChops, ImageColor, ImageDraw, ImageFilter, ImageFont

from . import tiles as F

SIZE = 288
WHITE, INK = (255, 255, 255), (22, 12, 0)
FONTS = [p for p in ("/usr/share/fonts/noto/NotoSans-Bold.ttf",
                     "/usr/share/fonts/noto/NotoSans-SemiCondensedBold.ttf",
                     "/usr/share/fonts/noto/NotoSans-CondensedBold.ttf") if Path(p).exists()] or [F.FONT]
WIDTH = 248      # room for a line of text
FLOOR = 40       # smallest text, 10px on the deck
SQUEEZE = 0.80   # narrowest a line may be drawn before it is cut

# look -> pane base, glow, glow strength, text colour, second-line colour
LOOK = {
    "asking": ((255, 170, 0), (255, 226, 120), 170, INK, (58, 30, 0)),
    "done": ((0, 128, 52), (70, 255, 140), 120, WHITE, (205, 255, 222)),
    "working": ((8, 62, 214), (90, 160, 255), 120, WHITE, (205, 224, 255)),
    "idle": ((20, 25, 36), (120, 145, 190), 70, (226, 232, 242), (160, 174, 198)),
}


# ---- glass -----------------------------------------------------------------

@lru_cache(maxsize=None)
def _ground(look: str, colour: str | None = None) -> Image.Image:
    base, glow, strength, *_ = LOOK[look]
    if colour:
        base = ImageColor.getrgb(colour)
        glow = F._mix(base, WHITE, 0.4)
    im = F._pane(base, glow, strength, 0.6 if look == "idle" and not colour else 1.0).copy()
    if look == "asking" and not colour:
        # The pane fades to black at the foot; keep this one lit so dark text reads.
        body = F._shape(lambda d: d.rounded_rectangle([36, 36, 1115, 1115], 184, fill=255))
        F._layer(im, (255, 176, 10), ImageChops.multiply(body, F._ramp(0, 215, 70, 190)))
        ring = ImageChops.subtract(body, F._shape(
            lambda d: d.rounded_rectangle([68, 68, 1083, 1083], 152, fill=255)))
        F._layer(im, (255, 246, 205), ring)
    return im


# ---- glyphs and badges -----------------------------------------------------

@lru_cache(maxsize=128)
def _mark(icon: str, folder: str, look: str, dark: bool, box: int) -> Image.Image:
    box = round(box * 0.8) if icon.startswith("letter:") else box  # a bare letter looks larger than a mark
    mark = F._fit(F.mark(icon, "#A9B8D0" if ":" not in icon and "." not in icon else None, folder), box)
    if look != "idle" and ("agent:" in icon or ":" not in icon):  # single-colour marks take the text colour
        flat = Image.new("RGBA", mark.size, (*(INK if dark else WHITE), 255))
        flat.putalpha(mark.getchannel("A"))
        mark = flat
    return mark


@lru_cache(maxsize=None)
def _badge(status: str) -> Image.Image:
    """Status sign, 80px. Each has its own silhouette, so colour is not needed."""
    k = 8
    im = Image.new("RGBA", (80 * k, 80 * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)

    def line(points, width, fill):
        pts = [(x * k, y * k) for x, y in points]
        d.line(pts, fill=fill, width=width * k, joint="curve")
        for x, y in (pts[0], pts[-1]):
            r = width * k / 2
            d.ellipse([x - r, y - r, x + r, y + r], fill=fill)

    if status == "asking":      # solid dark disc, question mark
        d.ellipse([0, 0, 80 * k - 1, 80 * k - 1], fill=INK)
        d.text((40 * k, 40 * k), "?", font=ImageFont.truetype(F.FONT, 70 * k), fill="#FFC21A", anchor="mm")
    elif status == "done":       # solid white disc, tick
        d.ellipse([2 * k, 2 * k, 78 * k, 78 * k], fill="#FFFFFF")
        line([(22, 42), (35, 55), (59, 27)], 12, "#00702C")
    elif status == "working":    # open ring with a gap, as a spinner
        d.ellipse([6 * k, 6 * k, 74 * k, 74 * k], outline=(255, 255, 255, 80), width=12 * k)
        d.arc([6 * k, 6 * k, 74 * k, 74 * k], -90, 150, fill="#FFFFFF", width=12 * k)
    else:                        # idle: two small dim bars
        for x in (24, 46):
            d.rounded_rectangle([x * k, 20 * k, (x + 12) * k, 60 * k], 4 * k, fill="#8493AE")
    return im.resize((80, 80), Image.Resampling.LANCZOS)


@lru_cache(maxsize=None)
def _cloud(colour: tuple[int, int, int]) -> Image.Image:
    k = 8
    mask = Image.new("L", (56 * k, 40 * k), 0)
    d = ImageDraw.Draw(mask)
    d.ellipse([0, 15 * k, 24 * k, 39 * k], fill=255)
    d.ellipse([11 * k, 0, 41 * k, 30 * k], fill=255)
    d.ellipse([32 * k, 13 * k, 56 * k - 1, 39 * k], fill=255)
    d.rectangle([12 * k, 20 * k, 44 * k, 39 * k], fill=255)
    out = Image.new("RGBA", (56, 40), (*colour, 0))
    out.putalpha(mask.resize((56, 40), Image.Resampling.LANCZOS))
    return out


# ---- text ------------------------------------------------------------------

@lru_cache(maxsize=256)
def _font(path: str, px: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, px)


def _best(line: str, top: int) -> tuple[float, str, int]:
    """Largest size a line fits at, preferring the wider cut: (score, font, px)."""
    best = (0.0, FONTS[-1], 0)
    for n, path in enumerate(FONTS):
        px = min(top, int(WIDTH * 100 / max(1.0, _font(path, 100).getlength(line))))
        score = px * (1 - 0.06 * n)
        if score > best[0]:
            best = (score, path, px)
    return best


def _splits(name: str) -> list[tuple[str, str]]:
    """Every way to break a name in two at a space, separator or camel-case edge."""
    out = []
    for m in re.finditer(r"\s+|(?<=[-_./:])(?=\w)|(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", name):
        a, b = name[:m.start()].strip(), name[m.end():].strip()
        if a and b:
            out.append((a, b))
    return out


def _cut(text: str, tail: bool) -> str:
    """Trim to the narrowest allowed width; tail keeps the end of the text."""
    font = _font(FONTS[-1], FLOOR)
    if font.getlength(text) * SQUEEZE <= WIDTH:
        return text
    while len(text) > 1 and font.getlength(text + "\u2026") * SQUEEZE > WIDTH:
        text = text[1:] if tail else text[:-1]
    return "\u2026" + text.lstrip() if tail else text.rstrip() + "\u2026"


@lru_cache(maxsize=512)
def _lines(name: str, top1: int, top2: int) -> tuple[tuple[str, ...], str, int]:
    """Name as one or two lines with one shared font and size."""
    score, path, px = _best(name, top1)
    if px >= 44:
        return (name,), path, px
    # Slightly narrowed on one line still beats breaking inside a word.
    if _font(path, 44).getlength(name) * 0.88 <= WIDTH:
        return (name,), path, 44
    best = (score if px >= FLOOR else 0.0, (name,), path, px)
    for a, b in _splits(name):
        wide = max((a, b), key=lambda s: _font(FONTS[0], 100).getlength(s))
        s, p, size = _best(wide, top2)
        if s > best[0] + 0.01:
            best = (s, (a, b), p, size)
    _, lines, path, px = best
    if px < FLOOR and len(lines) == 1 and _splits(name):
        # Narrow the better-balanced break; a separator at the line end may go to save room.
        def width(pair):
            return max(_font(FONTS[-1], FLOOR).getlength(t) for t in pair)
        a, b = min(_splits(name), key=width)
        if _cut(a, False) != a:
            a = a.rstrip("-_./:")
        return (_cut(a, False), _cut(b, True)), FONTS[-1], FLOOR
    if px >= FLOOR:
        return lines, path, px
    if len(lines) == 1:
        if _cut(name, False) == name:
            return (name,), FONTS[-1], FLOOR
        # No natural break: head on one line, tail on the other.
        half = (len(name) + 1) // 2
        lines = (name[:half], name[half:])
    return (_cut(lines[0], False), _cut(lines[1], True)), FONTS[-1], FLOOR


def _useful(look: str, label: str, detail: str) -> str:
    """Second line, or nothing when it only repeats what the tile already shows."""
    text = " ".join(detail.split())
    return "" if text.lower() in ("", look, label.strip().lower()) else text


def _type(im: Image.Image, text: str, path: str, px: int, y: int, colour, dark: bool) -> None:
    font = _font(path, px)
    natural = max(1, round(font.getlength(text)))
    wide = Image.new("L", (natural + 24, SIZE), 0)
    ImageDraw.Draw(wide).text((12, y), text, font=font, fill=255, anchor="ls")
    if natural > WIDTH:
        wide = wide.resize((round(wide.width * WIDTH / natural), SIZE), Image.Resampling.LANCZOS)
    mask = Image.new("L", im.size, 0)
    mask.paste(wide, ((SIZE - wide.width) // 2, 0))
    if not dark:
        halo = ImageChops.offset(mask, 0, 3).filter(ImageFilter.GaussianBlur(4))
        F._layer(im, (0, 0, 0), halo.point(lambda a: min(255, round(a * 1.5))))
    F._layer(im, colour, mask)


# ---- tiles -----------------------------------------------------------------

def item_tile(item: dict, look: str = "idle", colour: str | None = None, folder: str = "") -> Image.Image:
    *_, ink, ink2 = LOOK[look]
    dark = look == "asking" and not colour
    if colour:
        ink, ink2 = WHITE, (222, 230, 244)
    remote, icon = item["remote"], item["icon"]
    name = " ".join(item["label"].split()) or "Item"
    extra = _useful(look, name, item["detail"])

    lines, path, px = _lines(name, 58 if extra else 72, 50 if extra else 58)
    rows = [(t, path, px, ink) for t in lines]
    if extra:
        _, p, size = _best(extra, 44)
        rows.append((_cut(extra, False), p, max(size, FLOOR), ink2) if size >= FLOOR
                    else (_cut(extra, False), FONTS[-1], FLOOR, ink2))
    box = {1: 104, 2: 88}.get(len(rows), 74)

    im = _ground(look, colour).copy()
    mark = _mark(icon, folder, look, dark, box)
    if remote and mark.width > 84:
        mark = _mark(icon, folder, look, dark, int(box * 84 / mark.width))
    top = 22
    middle = top + box // 2
    F._glass_mark(im, mark, 28, middle - mark.height // 2)
    sign = _badge(look)
    if box < 80:
        sign = sign.resize((box, box), Image.Resampling.LANCZOS)
    im.alpha_composite(sign, (SIZE - 26 - sign.width, middle - sign.height // 2))
    if remote:
        cloud = _cloud(ink)
        im.alpha_composite(cloud, ((28 + mark.width + SIZE - 26 - min(80, box) - cloud.width) // 2, middle - 20))

    # Share the space under the top row evenly between the lines.
    caps = [round(size * 0.714) for _, _, size, _ in rows]
    start, end = top + box + 6, SIZE - 26
    gap = min(26, (end - start - sum(caps)) / len(rows))
    y = start + (end - start - sum(caps) - gap * (len(rows) - 1)) / 2
    for (text, p, size, colour), cap in zip(rows, caps):
        y += cap
        _type(im, text, p, size, round(y), colour, dark)
        y += gap
    return im.convert("RGB")


@lru_cache(maxsize=32)
def count_tile(count: int, label: str) -> Image.Image:
    """A number worth acting on, or a quiet bell when there is none."""
    if count <= 0:
        im = _ground("idle").copy()
        bell = F._fit(F.glyph("bell-ring", "#66738C"), 118)
        F._glass_mark(im, bell, (SIZE - bell.width) // 2, 40)
        _type(im, "None", FONTS[0], 54, 240, (138, 151, 175), False)
        return im.convert("RGB")
    im = _ground("asking").copy()
    text = str(count) if count < 100 else "99+"
    px = {1: 200, 2: 136}.get(len(text), 84)
    bell = F._fit(F.glyph("bell-ring", "#160C00"), 104 if len(text) == 1 else 70)
    font = _font(FONTS[0] if len(text) == 1 else FONTS[-1], px)
    x = round((SIZE - bell.width - 10 - font.getlength(text)) / 2)
    im.alpha_composite(bell, (x, 110 - bell.height // 2))
    ImageDraw.Draw(im).text((x + bell.width + 10, 110 + px * 0.357), text, font=font, fill=INK, anchor="ls")
    _type(im, label, FONTS[0], 54, 246, INK, True)
    return im.convert("RGB")
