"""What is on each page and what each key does. Writes the pages into OpenDeck."""

from __future__ import annotations

import json
import shlex
import shutil
import signal
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from os import kill
from pathlib import Path

from . import apps, base, desktop
from .base import OPENDECK, RUNTIME, SELF, STATE

SETTINGS_SLOT = 10  # bottom left of Home is always the way into Settings
PREFIX = "OSK-"  # keeps these pages apart from the user's own
ME = shlex.quote(str(SELF))


# -- pages are named "Home" or "<app>/<page>" ---------------------------------------------

def profile(ref: str) -> str:
    """The page's name in OpenDeck."""
    return PREFIX + ref.replace("/", "-")


def pages() -> list[str]:
    return ["Home", *(f"{app.id}/{page}" for app in apps.active().values() for page in app.pages)]


def ref_of(name: str) -> str:
    """The page an OpenDeck profile belongs to, or nothing."""
    return next((ref for ref in pages() if profile(ref) == name), "") if name.startswith(PREFIX) else ""


@dataclass
class Place:
    """One key of a page, with everything needed to draw it and act on it."""
    kind: str
    spec: dict
    app: apps.App | None = None
    leads: str = ""     # the page it opens
    tap: str = ""
    hold: str = ""

    @property
    def style(self) -> str:
        return {"open": "black", "up": "grey", "here": "here"}.get(self.kind, "glass")

    def tile(self, style: str = "", **changes):
        from . import tiles
        return tiles.tile(self.spec | changes, style or self.style, hold=bool(self.hold),
                          folder=str(self.app.folder) if self.app else "")


EMPTY = Place("empty", {})


def places(ref: str) -> list[Place]:
    if ref == "Home":
        return [home_place(key) for key in home()]
    ident, name = ref.split("/")
    app = apps.active()[ident]
    page = app.pages[name]
    pick = iter([key for key in page.get("pick", []) if apps.installed(apps.key_of(app, key).get("needs", ""))])
    return [place(app, apps.slot(token, app, name), pick) for token in " ".join(page["layout"]).split()]


def place(app: apps.App, slot: apps.Slot, pick) -> Place:
    if slot.kind == "pick":
        name = next(pick, None)
        slot = apps.Slot("key", name) if name else apps.Slot("empty")
    if slot.kind == "empty":
        return EMPTY
    if slot.kind == "item":
        return Place("item", app.items, app)
    spec = apps.key_of(app, slot.name)
    if slot.kind == "key":
        if not apps.installed(spec.get("needs", "")):
            return EMPTY
        return Place("key", spec, app, tap=spec["tap"], hold=spec.get("hold", ""))
    if slot.kind == "here":
        return Place("here", spec, app, hold=spec.get("hold_here", ""))
    return Place(slot.kind, spec, app, "Home" if slot.page == "Home" else f"{app.id}/{slot.page}")


# -- the Home page ---------------------------------------------------------------------

def home_place(key: str) -> Place:
    what, slash, name = key.partition("/")
    if key == ".":
        return EMPTY
    if not slash:
        spec = apps.shared()[key]
        return Place("key", spec, tap=spec["tap"], hold=spec.get("hold", ""))
    if what == "open":
        app = apps.active()[name]
        spec, leads = app.home, f"{name}/{app.home['page']}"
        tap = f"$OSK open {name}" if spec.get("tap") or spec.get("hold") else ""
        return Place("open", {"label": app.name} | spec, app, leads, tap, spec.get("hold", ""))
    quoted = shlex.quote(name)
    if what == "app":
        info = desktop.apps().get(name, {"name": name})
        return Place("key", {"label": info["name"], "icon": f"app:{name}"}, tap=f"$OSK app {quoted}")
    spec = {"label": desktop.AGENTS[name][1], "icon": f"agent:{name}"}
    hold = {"claude": "omarchy-agent --agent claude --continue --app-id=org.omarchy.claude",
            # omarchy-agent cannot continue a Grok session, so ask Grok itself
            "grok": "omarchy-launch-tui --app-id=org.omarchy.grok grok --continue"}.get(name, "")
    return Place("key", spec, tap=f"omarchy-agent --agent {quoted} --app-id=org.omarchy.{quoted}", hold=hold)


def home_keys() -> list[str]:
    return [name for name, spec in apps.shared().items()
            if spec.get("tap") and not spec.get("hidden") and apps.installed(spec.get("needs", ""))]


def valid(key: str) -> bool:
    """May this key be put on Home?"""
    what, slash, name = key.partition("/")
    if slash:
        return {"open": name in apps.active(), "agent": name in desktop.AGENTS,
                "app": bool(desktop.APP_ID.fullmatch(name))}.get(what, False)
    return key == "." or (key in home_keys())


def default_home() -> list[str]:
    agents = [f"agent/{a}" for a in desktop.installed_agents()][:5]
    top = [f"open/{name}" for name in apps.active() if name != "settings"][:3]
    top += ["."] * (3 - len(top)) + ["Capture", "Lock"]
    return top + agents + ["."] * (5 - len(agents)) + ["open/settings", "Terminal", "Files", "Browser", "."]


def home() -> list[str]:
    if apps.everything()[1].get("keys.toml"):
        return ["."] * 15
    saved = base.settings()["home"]
    keys = [key if valid(key) else "." for key in (saved if len(saved) == 15 else default_home())]
    keys[SETTINGS_SLOT] = "open/settings" if "settings" in apps.active() else "."
    return keys


# -- commands --------------------------------------------------------------------------

def environment(app: apps.App | None) -> dict[str, str]:
    return {"OSK": str(SELF)} | ({"APP": str(app.folder)} if app else {})


def shell(app: apps.App | None, command: str, **values: str) -> str:
    """A command from app.toml as a line for sh. {id} and {armed} are filled in, safely quoted."""
    if command.startswith("@"):
        return f"{ME} built-in {app.id if app else '-'} {command[1:]}" + (f" {shlex.quote(values['id'])}" if "id" in values else "")
    for name, value in values.items():
        command = command.replace("{" + name + "}", shlex.quote(value))
    names = " ".join(f"{k}={shlex.quote(v)}" for k, v in environment(app).items())
    return f'export {names} PATH="$PATH:$HOME/.local/bin"; {command}'


# -- writing to OpenDeck ---------------------------------------------------------------

STARTER = "com.amansprojects.starterpack"


def entry(index: int, kind: str, settings: dict, title: str) -> dict:
    uuid, name, page = {
        "run": ("runcommand", "Run Command", "runCommand"),
        "switch": ("switchprofile", "Switch Profile", "switchProfile"),
        "bright": ("devicebrightness", "Device Brightness", "deviceBrightness"),
    }[kind]
    folder = f"plugins/{STARTER}.sdPlugin"
    look = {"alignment": "bottom", "background_colour": "#000000", "colour": "#FFFFFF", "family": "Liberation Sans",
            "image_override": None, "image_scale": 100, "name": "", "size": 13, "stroke_colour": "#000000",
            "stroke_size": 3, "style": "Bold", "text_override": None, "underline": False}
    icon = f"{folder}/icons/{page}.png"
    return {
        "action": {
            "controllers": ["Keypad", "Encoder"], "disable_automatic_states": False, "encoder": None, "icon": icon,
            "name": name, "plugin": f"{STARTER}.sdPlugin",
            "property_inspector": f"{folder}/propertyInspector/{page}.html",
            "states": [look | {"image": icon, "show": True, "text": ""}],
            "supported_in_multi_actions": True, "tooltip": name, "uuid": f"{STARTER}.{uuid}",
            "visible_in_action_list": True},
        "children": None, "context": f"Keypad.{index}.0", "current_state": 0, "settings": settings,
        "states": [look | {"image": "0.png", "show": False, "text": title}],
    }


def press_and_hold(ref: str, index: int) -> dict:
    """OpenDeck reports press and release; `press` waits for the release and decides which it was."""
    mark = shlex.quote(str(RUNTIME / f"omarstreamkeys-{index}.up"))
    return {"down": f"rm -f {mark}; setsid -f {ME} press {mark} {ref} {index} >/dev/null 2>&1", "up": f"touch {mark}"}


def action(dev: str, ref: str, index: int, place: Place):
    from . import tiles
    spec, kind = place.spec, "run"
    if place.kind == "item":
        image = tiles.blank_tile()
        value = press_and_hold(ref, index) if spec.get("hold") else {"down": f"{ME} item {ref} {index}"}
    else:
        image = place.tile()
        if place.leads and not place.tap and not place.hold:
            kind, value = "switch", {"device": dev, "profile": profile(place.leads)}
        elif spec.get("tap", "").startswith("@deck-brightness"):
            step = int(spec["tap"].split()[1])
            kind, value = "bright", {"action": "increase" if step > 0 else "decrease", "value": abs(step)}
        elif place.hold:
            value = press_and_hold(ref, index)
        else:
            value = {"down": shell(place.app, place.tap) if place.tap else "true"}
    if kind == "run":
        value["show"] = False
    return entry(index, kind, value, spec.get("label", "")), image


def write_pages(root: Path, dev: str) -> None:
    for ref in pages():
        out = []
        for index, place in enumerate(places(ref)):
            if place.kind == "empty":
                out.append(None)
                continue
            item, image = action(dev, ref, index, place)
            folder = root / "images" / dev / profile(ref) / f"Keypad.{index}.0"
            folder.mkdir(parents=True, exist_ok=True)
            image.save(folder / "0.png", format="PNG", compress_level=4)
            out.append(item)
        base.write_json(root / "profiles" / dev / f"{profile(ref)}.json", {"infobars": [], "keys": out, "sliders": []})


def signature() -> str:
    """Changes when the pages on the deck are out of date."""
    facts = [[ref, [(p.kind, p.leads, p.style, p.spec, str(p.app.folder) if p.app else "") for p in places(ref)]] for ref in pages()]
    return sha256(json.dumps([str(SELF), facts], sort_keys=True).encode()).hexdigest()[:16]


def is_set_up(dev: str) -> bool:
    return bool(dev) and (OPENDECK / "profiles" / dev / f"{PREFIX}Home.json").is_file()


def backup(dev: str) -> Path:
    """Copy this deck's pages, pictures and selection before changing anything."""
    folder = STATE / "backups" / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    folder.mkdir(parents=True)
    for part in ("profiles", "images"):
        source = OPENDECK / part / dev
        if source.is_dir():
            shutil.copytree(source, folder / part / dev, symlinks=True)
    if base.selected_file(dev).is_file():
        shutil.copy2(base.selected_file(dev), folder / "profiles" / f"{dev}.json")
    return folder


class Closed:
    """OpenDeck rewrites its files while it runs, so close it for the change and open it again."""

    def __enter__(self):
        self.pid = base.opendeck_pid()
        if self.pid:
            kill(self.pid, signal.SIGTERM)
            for _ in range(50):
                if not base.running():
                    break
                time.sleep(0.2)
            else:
                raise SystemExit("OpenDeck did not close. Quit it and try again.")
        return self

    def __exit__(self, *_):
        if self.pid:
            subprocess.Popen(["uwsm-app", "--", "opendeck", "--hide"], start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def drop_pages(dev: str) -> None:
    """Remove this plugin's pages and nothing else."""
    for path in (OPENDECK / "profiles" / dev).glob(f"{PREFIX}*.json"):
        path.unlink()
    for path in (OPENDECK / "images" / dev).glob(f"{PREFIX}*"):
        shutil.rmtree(path)


def select(dev: str, name: str) -> None:
    path = base.selected_file(dev)
    base.write_json(path, base.read_json(path, {}) | {"selected_profile": name})


def set_up() -> None:
    wrong = apps.everything()[1]
    if wrong:
        raise SystemExit("Fix this first: " + "; ".join(f"{name}: {what}" for name, what in wrong.items()))
    dev = base.device()
    if not dev:
        raise SystemExit("No 15-key Stream Deck found in OpenDeck. Open OpenDeck with the deck connected first.")
    with Closed():
        backup(dev)
        now = base.selected(dev)
        if not now.startswith(PREFIX):
            base.store("before.json", {dev: now})
        drop_pages(dev)
        write_pages(OPENDECK, dev)
        select(dev, now if now in map(profile, pages()) else profile("Home"))
    base.store("applied.json", signature())


def remove() -> None:
    dev = base.device()
    if not is_set_up(dev):
        return
    with Closed():
        backup(dev)
        drop_pages(dev)
        left = sorted(p.stem for p in (OPENDECK / "profiles" / dev).glob("*.json"))
        before = base.load("before.json", {}).get(dev)
        select(dev, before if before in left else (left[0] if left else "Default"))
