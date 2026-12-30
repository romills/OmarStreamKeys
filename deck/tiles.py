"""Glass Stream Deck tiles: one glyph, one plain label, one colour per kind of key.

Drawn at 288px for a 72px key, so 4px here is one pixel on the deck.
glyphs/ holds Material Design Icons and this project's own drawings. App and agent marks
are read from what is installed on the computer.
"""

from __future__ import annotations

import io
import subprocess
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageChops, ImageColor, ImageDraw, ImageFilter, ImageFont, ImageStat

from . import desktop
from .base import ROOT

GLYPHS = ROOT / "glyphs"
FONT = next((p for p in ("/usr/share/fonts/noto/NotoSans-Bold.ttf",
                         "/usr/share/fonts/liberation/LiberationSans-Bold.ttf",
                         "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf") if Path(p).exists()), "")
SIZE = 288
SQUEEZE = 0.82  # narrowest a long label may be drawn, as a share of its natural width
KIND = {  # the colour names app.toml can use; "#rrggbb" works too
    "app": "#0B0D12",
    "nav": "#2F3A52",
    "tool": "#0E5A94",
    "audio": "#0A46F0",
    "mute": "#D90F1E",
    "media": "#7010E8",
    "window": "#007A72",
    "light": "#C25A00",
    "new": "#0B8A3A",
    "danger": "#5A1420",
    "alarm": "#F01020",
    "action": "#24365E",
}
WHITE = "#FFFFFF"

AGENT_COLOUR = {"claude": "#FF7A4D"}  # the rest read best in white on dark glass


def picture(path: Path) -> Image.Image | None:
    """An SVG or PNG file as a large image, or None when it cannot be read."""
    try:
        if path.suffix.lower() == ".svg":
            done = subprocess.run(["rsvg-convert", "-w", "768", "-h", "768", "--keep-aspect-ratio", str(path)],
                                  capture_output=True, check=True, timeout=10)
            return Image.open(io.BytesIO(done.stdout)).convert("RGBA")
        return Image.open(path).convert("RGBA")
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def tinted(mark: Image.Image, colour: str) -> Image.Image:
    flat = Image.new("RGBA", mark.size, (*ImageColor.getrgb(colour), 255))
    flat.putalpha(mark.getchannel("A"))
    return flat


@lru_cache(maxsize=None)
def glyph(name: str, colour: str) -> Image.Image:
    mark = picture(GLYPHS / f"{name}.svg")
    if mark is None:
        raise SystemExit("Could not draw a glyph. Is librsvg installed?")
    return tinted(mark, colour)


@lru_cache(maxsize=None)
def agent_glyph(agent: str, colour: str | None = None) -> Image.Image:
    path = desktop.agent_mark(agent)
    mark = picture(path) if path else None
    if mark is None:
        return letter(desktop.AGENTS.get(agent, ("", agent))[1])
    return tinted(mark, colour or AGENT_COLOUR.get(agent, WHITE))


def letter(text: str) -> Image.Image:
    im = Image.new("RGBA", (768, 768), (0, 0, 0, 0))
    first = next((c for c in text if c.isalnum()), "?").upper()
    ImageDraw.Draw(im).text((384, 384), first, font=ImageFont.truetype(FONT, 400), fill="#C9D1DC", anchor="mm")
    return im


def _fit(mark: Image.Image, box: int) -> Image.Image:
    """Crop to the ink and scale to an even visual weight, not just an even height."""
    bounds = mark.getchannel("A").point(lambda a: 255 if a > 8 else 0).getbbox()
    if bounds:
        mark = mark.crop(bounds)
    ink = ImageStat.Stat(mark.getchannel("A")).mean[0] / 255
    # Solid shapes look bigger than open ones of the same size.
    target = box * min(1.04, max(0.92, (0.55 / max(ink, 0.05)) ** 0.14))
    scale = min(target / (mark.width * mark.height) ** 0.5, box * 1.36 / mark.width, box / mark.height)
    return mark.resize(
        (max(1, round(mark.width * scale)), max(1, round(mark.height * scale))),
        Image.Resampling.LANCZOS)


def _mix(a, b, t: float) -> tuple[int, int, int]:
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def _ramp(top: float, bottom: float, start: int = 0, end: int = SIZE) -> Image.Image:
    """Vertical alpha ramp, 0-255."""
    col = Image.new("L", (1, SIZE))
    for y in range(SIZE):
        t = min(1.0, max(0.0, (y - start) / max(1, end - start)))
        col.putpixel((0, y), round(top + (bottom - top) * t))
    return col.resize((SIZE, SIZE))


def _shape(draw_fn) -> Image.Image:
    """Antialiased mask drawn at 4x."""
    big = Image.new("L", (SIZE * 4, SIZE * 4), 0)
    draw_fn(ImageDraw.Draw(big))
    return big.resize((SIZE, SIZE), Image.Resampling.LANCZOS)


def _layer(im: Image.Image, colour, mask: Image.Image) -> None:
    layer = Image.new("RGBA", im.size, (*colour, 0))
    layer.putalpha(mask)
    im.alpha_composite(layer)


def _average(mark: Image.Image) -> tuple[int, int, int]:
    """Mean colour of the visible part of a glyph; its coloured part decides when there is one."""
    small = mark.convert("RGBA").resize((48, 48), Image.Resampling.BOX)
    seen = [p for p in (small.getpixel((x, y)) for y in range(48) for x in range(48)) if p[3] > 128]
    vivid = [p for p in seen if max(p[:3]) - min(p[:3]) > 60]
    if vivid and len(vivid) > len(seen) * 0.12:
        return tuple(round(sum(p[i] for p in vivid) / len(vivid)) for i in range(3))
    dot = mark.convert("RGBa").resize((1, 1), Image.Resampling.BOX).convert("RGBA").getpixel((0, 0))
    return dot[:3]


@lru_cache(maxsize=None)
def _pane(base: tuple[int, int, int], glow: tuple[int, int, int], strength: int, haze: float = 1.0) -> Image.Image:
    """The empty glass key: body, inner glow, reflection, rim."""
    white, black = (255, 255, 255), (0, 0, 0)
    inset, radius = 5, 50
    body = _shape(lambda d: d.rounded_rectangle(
        [inset * 4, inset * 4, (SIZE - inset) * 4 - 1, (SIZE - inset) * 4 - 1], radius * 4, fill=255))
    face = Image.new("RGBA", (SIZE, SIZE), (*base, 255))
    _layer(face, white, _ramp(26 * haze, 0, 0, 120))
    _layer(face, black, _ramp(0, 165, 90, 235))
    light = _shape(lambda d: d.ellipse([54 * 4, 30 * 4, 234 * 4, 200 * 4], fill=strength))
    _layer(face, glow, light.filter(ImageFilter.GaussianBlur(38)))
    # Light pooling along the bottom edge, as in a thick pane.
    pool = _shape(lambda d: d.ellipse([20 * 4, 262 * 4, 268 * 4, 330 * 4], fill=round(110 * haze)))
    _layer(face, _mix(glow, white, 0.35), pool.filter(ImageFilter.GaussianBlur(14)))
    # Curved reflection across the top.
    arc = _shape(lambda d: d.ellipse([-110 * 4, -250 * 4, 398 * 4, 104 * 4], fill=255))
    _layer(face, white, ImageChops.multiply(arc, _ramp(84 * haze, 6 * haze, 0, 104)))
    # Bright rim, strongest at the top.
    inner = _shape(lambda d: d.rounded_rectangle(
        [(inset + 4) * 4, (inset + 4) * 4, (SIZE - inset - 4) * 4 - 1, (SIZE - inset - 4) * 4 - 1],
        (radius - 4) * 4, fill=255))
    rim = ImageChops.subtract(body, inner)
    _layer(face, white, ImageChops.multiply(rim, _ramp(235, 60)))
    out = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 255))
    out.paste(face, (0, 0), body)
    return out


def _glass_mark(im: Image.Image, mark: Image.Image, x: int, y: int) -> None:
    """Put a glyph on the pane: soft shadow, top-lit body, bright upper edge."""
    alpha = Image.new("L", im.size, 0)
    alpha.paste(mark.getchannel("A"), (x, y))
    # Dark surround first, so the mark has an edge on every side, then the drop shadow.
    _layer(im, (0, 0, 0), alpha.filter(ImageFilter.GaussianBlur(9)).point(lambda a: round(a * 0.55)))
    shadow = ImageChops.offset(alpha, 0, 7).filter(ImageFilter.GaussianBlur(7))
    _layer(im, (0, 0, 0), shadow.point(lambda a: round(a * 0.9)))
    im.alpha_composite(mark, (x, y))
    end = y + mark.height
    _layer(im, (255, 255, 255), ImageChops.multiply(alpha, _ramp(60, 0, y, y + mark.height // 2)))
    _layer(im, (10, 20, 50), ImageChops.multiply(alpha, _ramp(0, 14, y + mark.height // 2, end)))
    edge = ImageChops.subtract(alpha, ImageChops.offset(alpha, 0, 4))
    _layer(im, (255, 255, 255), edge.point(lambda a: round(a * 0.8)))


def _write(im: Image.Image, label: str, y: int, size: int, floor: int, colour=(255, 255, 255)) -> None:
    """Centred label: shrink a little, then narrow a little, then cut."""
    width = 264
    # Full width first, then slightly narrowed, then as narrow as allowed.
    tries = [(px, 1.0) for px in range(size, size - 8, -1)]
    tries += [(px, 0.91) for px in range(size - 7, floor + 3, -1)]
    tries += [(px, SQUEEZE) for px in range(size - 7, floor - 1, -1)]
    for px, narrow in tries:
        font = ImageFont.truetype(FONT, px)
        if font.getlength(label) <= width / narrow:
            break
    if font.getlength(label) > width / SQUEEZE:
        while label and font.getlength(label + "\u2026") > width / SQUEEZE:
            label = label[:-1]
        label = label.rstrip() + "\u2026"
    natural = max(1, round(font.getlength(label)))
    wide = Image.new("L", (natural + 40, SIZE), 0)
    ImageDraw.Draw(wide).text((20, y), label, font=font, fill=255, anchor="ls")
    if natural > width:
        wide = wide.resize((round(wide.width * width / natural), SIZE), Image.Resampling.LANCZOS)
    text = Image.new("L", im.size, 0)
    text.paste(wide, ((SIZE - wide.width) // 2, 0))
    halo = ImageChops.offset(text, 0, 3).filter(ImageFilter.GaussianBlur(4))
    _layer(im, (0, 0, 0), halo.point(lambda a: min(255, round(a * 1.6))))
    _layer(im, colour, text)


def _plain(colour: tuple[int, int, int]) -> Image.Image:
    im = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 255))
    body = _shape(lambda d: d.rounded_rectangle([20, 20, (SIZE - 5) * 4 - 1, (SIZE - 5) * 4 - 1], 200, fill=255))
    im.paste((*colour, 255), (0, 0), body)
    return im


def compose(mark: Image.Image, label: str, kind: str = "app", style: str = "glass", detail: str = "",
            hold: bool = False) -> Image.Image:
    """style: "glass" does something; "black" opens a page (down arrow); "grey" goes back up (up arrow);
    "here" is the menu you are in; "chosen" is the option in use; "faded" is a key with nothing to do right now."""
    mark = _fit(mark, 112 if detail else 142)
    base = ImageColor.getrgb(KIND.get(kind, kind))
    if style == "black":
        im = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 255))
    elif style in ("grey", "here"):
        im = _plain((104, 110, 122))
    elif kind == "app":
        tint = _average(mark)
        if max(tint) - min(tint) < 24:
            # A white mark would light the glass grey; keep the pane near black with a cool cast.
            im = _pane((9, 12, 20), (70, 98, 150), 70, 0.55).copy()
        else:
            im = _pane(_mix(base, tint, 0.14), tint, 95, 0.55).copy()
    else:
        im = _pane(base, _mix(base, (255, 255, 255), 0.35), 120).copy()
    x, y = (SIZE - mark.width) // 2, (84 if detail else 104) - mark.height // 2
    if style in ("glass", "faded", "chosen"):
        _glass_mark(im, mark, x, y)
    else:
        im.alpha_composite(mark, (x, y))
    if detail:
        _write(im, label, 200, 52, 40)
        _write(im, detail, 252, 42, 36, (214, 222, 236))
    else:
        _write(im, label, 248, 58, 42)
    if hold:
        # Three dots: holding this key does something else. The corner arrow has the right side.
        left = 24 if style == "black" else 206
        dots = _shape(lambda d: [d.ellipse([x * 4, 24 * 4, (x + 15) * 4, 39 * 4], fill=255)
                                 for x in (left, left + 21, left + 42)])
        _layer(im, (255, 255, 255), dots)
    if style == "chosen":
        im = outline(im).convert("RGBA")
    if style in ("black", "grey"):
        # Corner arrow: down into a page, or up out of this one.
        arrow = _fit(glyph("arrow-down-bold" if style == "black" else "arrow-up-bold",
                           "#FFC93C" if style == "black" else WHITE), 50)
        im.alpha_composite(arrow, (SIZE - 14 - arrow.width, 16))
    out = im.convert("RGB")
    return Image.blend(out, Image.new("RGB", out.size), 0.74) if style == "faded" else out


def outline(im: Image.Image) -> Image.Image:
    """A light frame just inside the key's edge."""
    im = im.convert("RGBA")
    ring = _shape(lambda d: d.rounded_rectangle([5 * 4, 5 * 4, 283 * 4 - 1, 283 * 4 - 1], 50 * 4, outline=255, width=11 * 4))
    _layer(im, (236, 246, 255), ring)
    return im.convert("RGB")


def with_badges(im: Image.Image, names: list[str]) -> Image.Image:
    """Small red discs down the left edge, one per glyph name."""
    im = im.convert("RGBA")
    for n, name in enumerate(names):
        y = 8 + n * 88
        disc = _shape(lambda d: d.ellipse([6 * 4, y * 4, 86 * 4, (y + 80) * 4], fill=255))
        _layer(im, ImageColor.getrgb(KIND["alarm"]), disc)
        mark = _fit(glyph(name, WHITE), 50)
        im.alpha_composite(mark, (46 - mark.width // 2, y + 40 - mark.height // 2))
    return im.convert("RGB")


def app_picture(app: str) -> Image.Image:
    info = desktop.apps().get(app, {})
    path = desktop.icon_file(info.get("icon", ""))
    return (picture(path) if path else None) or letter(info.get("name", app))


def class_picture(cls: str) -> Image.Image:
    """Mark of an open window's program."""
    agent = desktop.agent_of_class(cls)
    if agent:
        return agent_glyph(agent)
    app = desktop.app_for_class(cls)
    return app_picture(app) if app else letter(desktop.name_of_class(cls))


@lru_cache(maxsize=256)
def mark(icon: str, ink: str | None = None, folder: str = "") -> Image.Image:
    """icon: a file in glyphs/ (no ending), "agent:claude", "app:<desktop id>", "class:<window class>",
    "letter:<word>", or a .svg or .png path, relative to the app's folder."""
    what, colon, name = icon.partition(":")
    if colon and what in ("agent", "app", "class", "letter"):
        found = {"agent": lambda: agent_glyph(name, ink), "app": lambda: app_picture(name),
                 "class": lambda: class_picture(name), "letter": lambda: letter(name)}[what]()
        return tinted(found, ink) if ink and what != "agent" else found
    if icon.endswith((".svg", ".png")):
        found = picture(Path(folder, icon).expanduser()) or letter(icon)
        return tinted(found, ink) if ink else found
    if not (GLYPHS / f"{icon}.svg").is_file():
        return letter(icon or "?")
    return glyph(icon, ink or WHITE)


def tile(spec: dict, style: str = "glass", hold: bool = False, folder: str = "") -> Image.Image:
    """A key as described in TOML: label, icon, ink, colour."""
    icon, ink = spec.get("icon", ""), spec.get("ink")
    if style in ("grey", "here") and ":" not in icon:
        ink = WHITE
    colour = "audio" if style == "chosen" else spec.get("colour", "app")
    return compose(mark(icon, ink, folder), spec.get("label", ""), colour, style, hold=hold)


def blank_tile() -> Image.Image:
    return Image.new("RGB", (SIZE, SIZE), "#000000")
