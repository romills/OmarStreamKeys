"""Reads keys.toml and apps/*/app.toml, the files that say what is on the deck.

The user's own files in ~/.config/omarstreamkeys come on top: keys.toml adds or changes
keys, and a folder in apps/ replaces the shipped one of the same name."""

from __future__ import annotations

import re
import shutil
import tomllib
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from . import base
from .base import ROOT, SORT_WAYS

KEY = {"label": str, "icon": str, "ink": str, "colour": str, "tap": str, "hold": str, "hold_after": (int, float),
       "hold_here": str, "arm": str, "warn": str, "count": str, "mute": str, "needs": str, "hidden": bool}
APP = {"name": str, "needs": str, "live": str, "every": (int, float), "home": dict, "items": dict, "status": dict,
       "pages": dict, "keys": dict}
HOME = {"label": str, "icon": str, "ink": str, "page": str, "tap": str, "hold": str, "mute_badges": bool}
ITEMS = {"tap": str, "hold": str, "sorts": list}
STATUS = {"look": str, "rank": (int, float), "colour": str}
PAGE = {"layout": list, "pick": list}
LOOKS = ("asking", "done", "working", "idle")
COLOURS = ("app", "nav", "tool", "audio", "mute", "media", "window", "light", "new", "danger", "alarm", "action")
BUILT_IN = {"page": 1, "turn": 1, "sort": 1, "unpin-all": 0, "pin": 0, "deck-brightness": 1}
HEX = re.compile(r"#[0-9a-fA-F]{6}")
NAME = re.compile(r"[A-Za-z0-9]+")


class Problem(Exception):
    """Something wrong in a file, worded for the person who wrote it."""


@dataclass
class App:
    id: str
    folder: Path
    name: str = ""
    live: str = ""
    every: float = 0.0
    home: dict = field(default_factory=dict)
    items: dict = field(default_factory=dict)
    status: dict = field(default_factory=dict)
    pages: dict = field(default_factory=dict)
    keys: dict = field(default_factory=dict)
    own: bool = False


@dataclass(frozen=True)
class Slot:
    """One place on a page."""
    kind: str           # empty, item, key, open, up or here
    name: str = ""      # the key drawn there
    page: str = ""      # where it leads


def check(table, allowed: dict, where: str) -> dict:
    if not isinstance(table, dict):
        raise Problem(f"{where} must be a table")
    for name, value in table.items():
        if name not in allowed:
            raise Problem(f'{where}: unknown setting "{name}"')
        wanted = allowed[name]
        if not isinstance(value, wanted) or (isinstance(value, bool) and wanted is not bool):
            kind = {str: "text", bool: "true or false", list: "a list", dict: "a table"}.get(wanted, "a number")
            raise Problem(f"{where}: {name} must be {kind}")
    return table


def check_command(command: str, where: str, pages=()) -> None:
    if not command.strip():
        raise Problem(f"{where}: the command is empty")
    if command.startswith("@"):
        verb, *args = command[1:].split()
        if verb not in BUILT_IN or len(args) != BUILT_IN[verb]:
            raise Problem(f'{where}: "{command}" is not a built-in action')
        if verb == "page" and args[0] not in pages:
            raise Problem(f'{where}: there is no page "{args[0]}"')
        if verb == "sort" and args[0] not in SORT_WAYS:
            raise Problem(f'{where}: sort by one of {", ".join(SORT_WAYS)}')
        if verb in ("turn", "deck-brightness") and not re.fullmatch(r"-?\d+", args[0]):
            raise Problem(f"{where}: @{verb} needs a whole number")


def check_key(spec, where: str, pages=()) -> dict:
    check(spec, KEY, where)
    colour, ink = spec.get("colour", "app"), spec.get("ink", "#FFFFFF")
    if colour not in COLOURS and not HEX.fullmatch(colour):
        raise Problem(f'{where}: colour is one of {", ".join(COLOURS)}, or like "#7010E8"')
    if not HEX.fullmatch(ink):
        raise Problem(f'{where}: ink must be like "#7010E8"')
    if spec.get("mute", "speaker") not in ("speaker", "microphone"):
        raise Problem(f'{where}: mute is "speaker" or "microphone"')
    if not 0.2 <= spec.get("hold_after", 0.5) <= 5:
        raise Problem(f"{where}: hold_after is between 0.2 and 5 seconds")
    for name in ("tap", "hold", "hold_here"):
        if name in spec:
            check_command(spec[name], f"{where}.{name}", pages)
    if spec.get("tap", "").startswith("@deck-brightness") and "hold" in spec:
        raise Problem(f"{where}: @deck-brightness cannot be combined with hold")
    return spec


def read(path: Path) -> dict:
    try:
        return tomllib.loads(path.read_text())
    except OSError as error:
        raise Problem(f"cannot read {path.name}: {error.strerror}") from None
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        raise Problem(f"{path.name}: {error}") from None


def slot(token: str, app: App, where: str) -> Slot:
    if token == ".":
        return Slot("empty")
    if token in ("@item", "@pick"):
        if token == "@item" and not app.live:
            raise Problem(f'{where}: @item needs "live", the command that prints the items')
        return Slot(token[1:])
    first, rest = token[0], token[1:]
    if first in "><=":
        page, bar, name = rest.partition("|")
        if page not in app.pages and not (first == "<" and page == "Home"):
            raise Problem(f'{where}: there is no page "{page}"')
        name = name or ("Back" if page == "Home" else page)
        key_of(app, name, where)
        return Slot({">": "open", "<": "up", "=": "here"}[first], name, page)
    if "tap" not in key_of(app, token, where):
        raise Problem(f'{where}: key "{token}" has no tap')
    return Slot("key", token)


def key_of(app: App | None, name: str, where: str = "") -> dict:
    spec = (app.keys.get(name) if app else None) or shared().get(name)
    if spec is None:
        raise Problem(f'{where}: there is no key "{name}"')
    return spec


def load(folder: Path, own: bool) -> App:
    """Read one app, checking all of it, so mistakes show up before anything reaches the deck."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", folder.name):
        raise Problem("the folder name may only have a-z, 0-9 and -")
    data = check(read(folder / "app.toml"), APP, "app.toml")
    app = App(folder.name, folder, data.get("name", folder.name), data.get("live", ""), data.get("every", 0.0), own=own)
    if app.every and not 0.5 <= app.every <= 3600:
        raise Problem("every is between 0.5 and 3600 seconds")
    app.pages = data.get("pages", {})
    if not app.pages:
        raise Problem("there are no pages")
    app.home = check(data.get("home", {}), HOME, "home")
    if app.home.get("page") not in app.pages:
        raise Problem("home: page must name one of the pages")
    for name in ("tap", "hold"):
        if name in app.home:
            check_command(app.home[name], f"home.{name}", app.pages)
    app.items = check(data.get("items", {}), ITEMS, "items")
    for name in ("tap", "hold"):
        if name in app.items:
            check_command(app.items[name], f"items.{name}", app.pages)
    if not all(way in SORT_WAYS for way in app.items.get("sorts", [])):
        raise Problem(f'items: sorts can have {", ".join(SORT_WAYS)}')
    for name, look in data.get("status", {}).items():
        check(look, STATUS, f"status.{name}")
        if look.get("look", "idle") not in LOOKS or not HEX.fullmatch(look.get("colour", "#000000")):
            raise Problem(f'status.{name}: look is one of {", ".join(LOOKS)}, and colour is like "#7010E8"')
    app.status = data.get("status", {})
    app.keys = {name: check_key(spec, f"keys.{name}", app.pages) for name, spec in data.get("keys", {}).items()}
    for name, page in app.pages.items():
        if not NAME.fullmatch(name) or name == "Home":
            raise Problem(f'pages.{name}: a page name has only letters and digits, and is not "Home"')
        check(page, PAGE, f"pages.{name}")
        rows = page.get("layout", [])
        if len(rows) != 3 or not all(isinstance(row, str) and len(row.split()) == 5 for row in rows):
            raise Problem(f"pages.{name}: layout must be 3 rows of 5 keys")
        for token in " ".join(rows).split():
            slot(token, app, f"pages.{name}")
        for key in page.get("pick", []):
            if "tap" not in key_of(app, str(key), f"pages.{name}.pick"):
                raise Problem(f'pages.{name}.pick: key "{key}" has no tap')
    return app


# Read once per run; the monitor calls forget() when a file changes.

@lru_cache(maxsize=1)
def shared() -> dict[str, dict]:
    keys = {name: check_key(spec, name) for name, spec in read(ROOT / "keys.toml").items()}
    if (base.OWN / "keys.toml").is_file():
        for name, spec in read(base.OWN / "keys.toml").items():
            if not NAME.fullmatch(name):
                raise Problem(f'keys.toml: "{name}" may only have letters and digits')
            keys[name] = keys.get(name, {}) | check_key(spec, f"keys.toml: {name}")
    return keys


@lru_cache(maxsize=1)
def everything() -> tuple[dict[str, App], dict[str, str]]:
    """All installed apps, and what is wrong with the ones that could not be read."""
    folders = {f.parent.name: (f.parent, False) for f in sorted((ROOT / "apps").glob("*/app.toml"))}
    folders |= {f.parent.name: (f.parent, True) for f in sorted((base.OWN / "apps").glob("*/app.toml"))}
    found, wrong = {}, {}
    try:
        shared()
    except Problem as problem:
        return {}, {"keys.toml": str(problem)}
    for name, (folder, own) in folders.items():
        try:
            app = load(folder, own)
            if installed(read(folder / "app.toml").get("needs", "")):
                found[name] = app
        except Problem as problem:
            wrong[name] = str(problem)
    return found, wrong


def forget() -> None:
    shared.cache_clear()
    everything.cache_clear()


def installed(command: str) -> bool:
    return not command or shutil.which(command) is not None


def active() -> dict[str, App]:
    """The apps that are switched on. Settings cannot be switched off."""
    off = base.settings()["off"]
    return {name: app for name, app in everything()[0].items() if name not in off or name == "settings"}


def stamps() -> list[tuple[str, int]]:
    """Changes when any of these files does."""
    files = [ROOT / "keys.toml", base.OWN / "keys.toml", *(ROOT / "apps").glob("*/*"), *(base.OWN / "apps").glob("*/*")]
    return sorted((str(f), f.stat().st_mtime_ns) for f in files if f.is_file())


def customise(name: str) -> Path:
    """Give the user their own copy of an app to edit. Never overwrites one."""
    source, copy = ROOT / "apps" / name, base.OWN / "apps" / name
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name) or not ((source / "app.toml").is_file() or copy.is_dir()):
        raise SystemExit(f"There is no app called {name}.")
    if not copy.exists():
        shutil.copytree(source, copy)
    return copy / "app.toml"
