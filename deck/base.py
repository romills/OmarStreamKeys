"""Paths, settings, state files and messages to OpenDeck."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

ID = "io.github.romills.omarstreamkeys"
ROOT = Path(__file__).resolve().parent.parent
SELF = ROOT / "bin" / "omarstreamkeys"
HOME = Path.home()
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config")
STATE = Path(os.environ.get("XDG_STATE_HOME") or HOME / ".local/state") / "omarstreamkeys"
CACHE = Path(os.environ.get("XDG_CACHE_HOME") or HOME / ".cache") / "omarstreamkeys"
RUNTIME = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")
OPENDECK = CONFIG / "opendeck"
SETTINGS = CONFIG / "omarstreamkeys" / "config.json"

OWN = SETTINGS.parent  # the user's own keys.toml and apps/
SORT_WAYS = ("urgent", "name", "group", "app")
DEFAULTS = {"device": "", "monitor": True, "hold": 0.5, "home": [], "off": [], "sort": {}}


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(value, indent=2) + "\n")
    tmp.replace(path)


def read_json(path: Path, default):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return default


def settings() -> dict:
    """Saved settings over the defaults; anything malformed falls back to its default."""
    saved = read_json(SETTINGS, {})
    out = dict(DEFAULTS)
    if not isinstance(saved, dict):
        return out
    for key, default in DEFAULTS.items():
        value = saved.get(key, default)
        if key == "hold":
            ok = isinstance(value, (int, float)) and not isinstance(value, bool)
            value = min(2.0, max(0.2, float(value))) if ok else default
        elif type(value) is not type(default):
            value = default
        out[key] = value
    out["sort"] = {app: way for app, way in out["sort"].items() if way in SORT_WAYS}
    out["off"] = [app for app in out["off"] if isinstance(app, str)]
    out["home"] = [key if isinstance(key, str) else "." for key in out["home"]]
    return out


def save_settings(**changes) -> None:
    write_json(SETTINGS, settings() | changes)


def load(name: str, default):
    return read_json(STATE / name, default)


def store(name: str, value) -> None:
    write_json(STATE / name, value)


def notify(text: str) -> None:
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")  # bodies are markup
    subprocess.run(["notify-send", "-a", "OmarStreamKeys", "--", "Stream Deck", text], check=False)


# -- OpenDeck ------------------------------------------------------------------------

def decks() -> list[str]:
    """Decks OpenDeck knows that have 15 keys, the one layout this plugin draws."""
    found = []
    for folder in sorted((OPENDECK / "profiles").glob("*/")):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", folder.name):
            continue
        for page in sorted(folder.glob("*.json")):
            keys = read_json(page, {}).get("keys")
            if isinstance(keys, list):
                if len(keys) == 15:
                    found.append(folder.name)
                break
    return found


def device() -> str:
    known = decks()
    wanted = settings()["device"]
    return wanted if wanted in known else (known[0] if known else "")


def selected_file(dev: str) -> Path:
    return OPENDECK / "profiles" / f"{dev}.json"


def selected(dev: str) -> str:
    return read_json(selected_file(dev), {}).get("selected_profile", "")


_pid = ""


def running() -> bool:
    """Is OpenDeck up? Remembers its process so the usual check is one small read."""
    global _pid
    try:
        if _pid and Path(f"/proc/{_pid}/comm").read_text().strip() == "opendeck":
            return True
    except OSError:
        pass
    _pid = subprocess.run(["pgrep", "-u", str(os.getuid()), "-ox", "opendeck"],
                          capture_output=True, text=True, check=False).stdout.strip()
    return bool(_pid)


def opendeck_pid() -> int:
    return int(_pid) if running() else 0


def send(message: dict) -> None:
    """A message starts OpenDeck when it is closed, so callers check running() first."""
    quiet = {"check": False, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    words = ["opendeck", "--process-message", json.dumps(message)]
    # What a second OpenDeck does with these words, without the second and a half it takes to start one.
    if shutil.which("busctl") and subprocess.run(
            ["busctl", "--user", "--auto-start=no", "--timeout=5", "call", "me.amankhanna.opendeck.SingleInstance",
             "/me/amankhanna/opendeck/SingleInstance", "org.SingleInstance.DBus", "ExecuteCallback", "ass", "--",
             str(len(words)), *words, "/"], **quiet).returncode == 0:
        return
    subprocess.run([shutil.which("opendeck") or "opendeck", *words[1:]], **quiet)


def show_profile(name: str) -> None:
    dev = device()
    if dev and running():
        send({"event": "switchProfile", "device": dev, "profile": name})
