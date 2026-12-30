"""Installed applications and open windows."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path

from .base import HOME, RUNTIME

APP_ID = re.compile(r"[A-Za-z0-9@._+-]+")
OMARCHY = Path(os.environ.get("OMARCHY_PATH") or "/usr/share/omarchy")
# Omarchy's agents: command to look for, name on the key.
AGENTS = {"claude": ("claude", "Claude Code"), "codex": ("codex", "Codex"), "grok": ("grok", "Grok Build"),
          "cursor-agent": ("cursor-agent", "Cursor"), "opencode": ("opencode", "OpenCode"),
          "copilot": ("copilot", "Copilot")}
AGENT_MARK = {"cursor-agent": "cursor"}


def data_dirs() -> list[Path]:
    dirs = [os.environ.get("XDG_DATA_HOME") or str(HOME / ".local/share")]
    dirs += (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
    return [Path(d) for d in dirs if d]


def plain(text: str) -> str:
    """App names reach the shell's own controls, which may read < as markup."""
    return " ".join(text.replace("<", "\u2039").replace(">", "\u203a").split())


@lru_cache(maxsize=1)
def apps() -> dict[str, dict]:
    """Desktop ID -> name, icon and window class of every app a launcher would show."""
    found: dict[str, dict] = {}
    for folder in data_dirs():
        for path in sorted((folder / "applications").glob("*.desktop")):
            if path.stem in found or not APP_ID.fullmatch(path.stem):
                continue
            entry, section = {}, ""
            try:
                lines = path.read_text(errors="ignore").splitlines()
            except OSError:
                continue
            for line in lines:
                if line.startswith("["):
                    section = line
                elif section == "[Desktop Entry]" and "=" in line:
                    key, _, value = line.partition("=")
                    entry.setdefault(key.strip(), value.strip())
            hidden = "true" in (entry.get("NoDisplay", "").lower(), entry.get("Hidden", "").lower())
            found[path.stem] = {"name": plain(entry.get("Name", path.stem))[:60], "icon": entry.get("Icon", ""),
                                "class": entry.get("StartupWMClass", ""), "hidden": hidden}
    return found


@lru_cache(maxsize=None)
def icon_file(name: str) -> Path | None:
    if not name:
        return None
    if name.startswith("/"):
        return Path(name) if Path(name).is_file() else None
    if "/" in name:
        return None
    for root in data_dirs():
        for size in ("scalable", "512x512", "256x256", "128x128", "96x96", "64x64", "48x48"):
            for kind in ("svg", "png"):
                path = root / "icons/hicolor" / size / "apps" / f"{name}.{kind}"
                if path.is_file():
                    return path
        for path in (root / "pixmaps" / f"{name}.svg", root / "pixmaps" / f"{name}.png"):
            if path.is_file():
                return path
    return None


def agent_mark(agent: str) -> Path | None:
    """Omarchy ships the agents' marks; this plugin does not carry copies."""
    path = OMARCHY / "shell/plugins/agents/assets" / f"{AGENT_MARK.get(agent, agent)}.svg"
    return path if path.is_file() else None


@lru_cache(maxsize=1)
def installed_agents() -> list[str]:
    return [agent for agent, (command, _) in AGENTS.items() if shutil.which(command)]


def app_for_class(cls: str) -> str | None:
    """Desktop ID of the app a window class belongs to."""
    known = apps()
    web = re.fullmatch(r"chrome-([a-p]{32})-.+", cls)
    wanted = {cls.casefold()} | ({f"crx_{web[1]}"} if web else set())
    for app, info in known.items():
        if info["class"].casefold() in wanted and info["class"]:
            return app
    return next((app for app in known if app.casefold() == cls.casefold()), None)


def agent_of_class(cls: str) -> str | None:
    agent = cls.removeprefix("org.omarchy.")
    return agent if agent != cls and agent in AGENTS else None


def name_of_class(cls: str) -> str:
    agent, app = agent_of_class(cls), app_for_class(cls)
    if agent:
        return AGENTS[agent][1]
    if app:
        return apps()[app]["name"]
    if cls.startswith("chrome-"):  # a web app: chrome-<site>_<path>-<profile>
        name = cls.removeprefix("chrome-").split("_")[0].removeprefix("www.").split(".")[0]
    else:
        name = cls.split(".")[-1]
    return plain(name.replace("-", " ").title())


# -- Hyprland ------------------------------------------------------------------------

def hypr_env() -> dict[str, str]:
    env = dict(os.environ)
    if not env.get("HYPRLAND_INSTANCE_SIGNATURE"):
        # OpenDeck may have started before the session's variables were set.
        found = sorted((RUNTIME / "hypr").glob("*/.socket.sock"), key=lambda p: p.stat().st_mtime)
        if found:
            env["HYPRLAND_INSTANCE_SIGNATURE"] = found[-1].parent.name
    return env


def hyprctl(*args: str):
    done = subprocess.run(["hyprctl", *args], capture_output=True, text=True, check=False, env=hypr_env())
    try:
        return json.loads(done.stdout)
    except ValueError:
        return None


def clients() -> list[dict]:
    rows = hyprctl("clients", "-j")
    rows = [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
    return sorted(rows, key=lambda r: r.get("focusHistoryID", 9999))


def front_class() -> str:
    row = hyprctl("activewindow", "-j")
    return row.get("class", "") if isinstance(row, dict) else ""


def focus(address: str) -> None:
    if re.fullmatch(r"0x[0-9a-f]+", address or ""):
        hyprctl("dispatch", f'hl.dsp.focus({{ window = "address:{address}" }})')


def window(cls: str) -> str | None:
    return next((r["address"] for r in clients() if r.get("class") == cls), None)


def recent_apps(limit: int) -> list[dict]:
    """The most recently used window of each program."""
    found: dict[str, dict] = {}
    for row in clients():
        cls = row.get("class") or row.get("initialClass") or ""
        if cls and row.get("address") and cls not in found:
            found[cls] = {"class": cls, "address": row["address"]}
        if len(found) == limit:
            break
    return list(found.values())


def launch(app: str) -> None:
    """Focus the app's window, or start the app."""
    if not APP_ID.fullmatch(app):
        return
    for row in clients():
        if app_for_class(row.get("class") or "") == app:
            focus(row["address"])
            return
    subprocess.Popen(["gtk-launch", app], start_new_session=True,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
