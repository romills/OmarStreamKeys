"""What the config page shows and changes. Everything is passed as JSON."""

from __future__ import annotations

import json
import shutil
from hashlib import sha256
from importlib.util import find_spec

from . import apps, base, desktop, pages


def name_of(key: str) -> str:
    if key == ".":
        return "Empty"
    label = pages.home_place(key).spec["label"]
    return f"{label} page" if key.startswith("open/") else label


def preview(key: str) -> str:
    """Path of a small picture of the key, drawn once."""
    if key == ".":
        return ""
    place, folder = pages.home_place(key), base.CACHE / "preview"
    version = json.loads((base.ROOT / "manifest.json").read_text())["version"]
    facts = json.dumps([version, place.kind, place.spec, bool(place.hold), str(place.app and place.app.folder)])
    path = folder / (sha256(facts.encode()).hexdigest()[:20] + ".png")
    if not path.is_file():
        folder.mkdir(parents=True, exist_ok=True)
        place.tile().resize((144, 144)).save(path)
    return str(path)


def choices() -> list[dict]:
    keys = [".", *(f"open/{app}" for app in apps.active() if app != "settings"),
            *(f"agent/{a}" for a in desktop.installed_agents()), *pages.home_keys()]
    listed = [{"value": key, "label": name_of(key)} for key in keys]
    found = [{"value": f"app/{app}", "label": info["name"]} for app, info in desktop.apps().items() if not info["hidden"]]
    return listed + sorted(found, key=lambda c: c["label"].casefold())


def app_list() -> list[dict]:
    from .live import sort_of
    found, wrong = apps.everything()
    on = apps.active()
    rows = [{"id": name, "name": app.name, "on": name in on, "fixed": name == "settings", "own": app.own, "problem": "",
             "sort": sort_of(app), "sorts": app.items.get("sorts", [])} for name, app in found.items()]
    return rows + [{"id": name, "name": name, "on": False, "fixed": True, "own": True, "problem": desktop.plain(what)[:300],
                    "sort": "", "sorts": []} for name, what in wrong.items()]


def state() -> dict:
    now, dev = base.settings(), base.device()
    ready, set_up = find_spec("PIL") is not None, pages.is_set_up(dev)
    out = {"pillow": ready, "opendeck": shutil.which("opendeck") is not None, "running": base.running(),
           "device": dev, "devices": base.decks(), "setUp": set_up,
           "changed": set_up and base.load("applied.json", "") != pages.signature(),
           "monitor": now["monitor"], "hold": now["hold"], "settingsSlot": pages.SETTINGS_SLOT,
           "apps": app_list(), "home": [], "choices": []}
    if ready:
        out["home"] = [{"key": k, "label": name_of(k), "image": preview(k)} for k in pages.home()]
        out["choices"] = choices() if not apps.everything()[1].get("keys.toml") else []
    return out


def change(name: str, value: str) -> None:
    """Save one setting, refusing anything the config page would not send."""
    now, (what, _, app) = base.settings(), name.partition(".")
    if name == "monitor" and value in ("true", "false"):
        base.save_settings(monitor=value == "true")
    elif name == "hold" and 0.2 <= float(value) <= 2:
        base.save_settings(hold=round(float(value), 2))
    elif name == "device" and value in base.decks():
        base.save_settings(device=value)
    elif what == "sort" and app in apps.everything()[0] and value in apps.everything()[0][app].items.get("sorts", []):
        base.save_settings(sort=now["sort"] | {app: value})
    elif what == "app" and app in apps.everything()[0] and app != "settings" and value in ("on", "off"):
        base.save_settings(off=[a for a in now["off"] if a != app] + ([app] if value == "off" else []))
    else:
        raise SystemExit(f"Cannot set {name} to {value}.")


def set_key(index: str, key: str) -> None:
    at = int(index)
    if not 0 <= at < 15 or at == pages.SETTINGS_SLOT or not pages.valid(key):
        raise SystemExit("That key cannot be changed to that.")
    saved = base.settings()["home"]
    keys = list(saved) if len(saved) == 15 else pages.home()  # keys of switched-off apps are kept
    keys[at] = key
    base.save_settings(home=keys)
