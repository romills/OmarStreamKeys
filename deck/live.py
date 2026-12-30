"""The monitor: keeps live tiles current on the page being shown. Run by Service.qml."""

from __future__ import annotations

import base64
import io
import json
import os
import signal
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

from . import apps, base, item_tiles, pages, tiles
from .base import OPENDECK, STATE, load, store

def push(dev: str, ref: str, drawn: dict[int, Image.Image]) -> None:
    """Show tiles on the page. Half size, because one message must stay under 128 KB."""
    def one(item) -> None:
        index, tile = item
        buf = io.BytesIO()
        tile.resize((144, 144), Image.Resampling.LANCZOS).save(buf, format="PNG")
        base.send({"event": "setImage", "context": f"{dev}.{pages.profile(ref)}.Keypad.{index}.0",
                   "payload": {"state": 0, "image": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()}})
    with ThreadPoolExecutor(5) as pool:
        list(pool.map(one, drawn.items()))


def save(dev: str, ref: str, drawn: dict[int, Image.Image]) -> None:
    for index, tile in drawn.items():
        folder = OPENDECK / "images" / dev / pages.profile(ref) / f"Keypad.{index}.0"
        folder.mkdir(parents=True, exist_ok=True)
        tmp = folder / f"0.png.{os.getpid()}"
        tile.save(tmp, format="PNG", compress_level=4)
        tmp.replace(folder / "0.png")


def muted(node: str) -> bool:
    done = subprocess.run(["wpctl", "get-volume", node], capture_output=True, text=True, check=False)
    return "MUTED" in done.stdout


def listen_for_sound(changed: threading.Event) -> None:
    """Set `changed` whenever a speaker, microphone or the default device changes."""
    while True:
        try:
            with subprocess.Popen(["pactl", "subscribe"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  text=True, env=os.environ | {"LC_ALL": "C"}) as feed:
                changed.set()
                for line in feed.stdout:
                    if " on sink #" in line or " on source #" in line or " on server" in line:
                        changed.set()
        except OSError:
            return  # no pactl: mute symbols then update only when a page opens
        time.sleep(3)  # the sound server restarted


# -- live items --------------------------------------------------------------------------

def state(app: str, name: str, default):
    return load(f"apps/{app}/{name}.json", default)


def keep(app: str, name: str, value) -> None:
    if value != state(app, name, None):
        store(f"apps/{app}/{name}.json", value)


def wake() -> None:
    """Makes the monitor look again at once."""
    store("wake.json", time.time_ns())


def sort_of(app: apps.App) -> str:
    allowed = app.items.get("sorts") or ["app"]
    chosen = base.settings()["sort"].get(app.id)
    return chosen if chosen in allowed else allowed[0]


def text(value, limit: int = 120) -> str:
    return value[:limit] if isinstance(value, str) else ""


def cleaned(data) -> dict:
    """What a script printed, with anything unexpected dropped."""
    data = data if isinstance(data, dict) else {}
    items, counts, keys = {}, data.get("counts"), data.get("keys")
    for item in data["items"][:300] if isinstance(data.get("items"), list) else []:
        if isinstance(item, dict) and text(item.get("id"), 300) and item["id"] == text(item["id"], 300):
            items[item["id"]] = {
                "id": item["id"], "label": text(item.get("label")) or item["id"][:120], "detail": text(item.get("detail")),
                "icon": text(item.get("icon"), 300) or "letter:" + (text(item.get("label")) or item["id"][:120]), "status": text(item.get("status")), "group": text(item.get("group")),
                "remote": item.get("remote") is True}
    return {"items": list(items.values()),
            "counts": {k: v for k, v in counts.items() if type(v) is int} if isinstance(counts, dict) else {},
            "keys": {k: v for k, v in keys.items() if isinstance(v, dict)} if isinstance(keys, dict) else {}}


def sorted_ids(app: apps.App, items: list[dict], sort: str, pins: list[str]) -> list[str]:
    def rank(item):
        return app.status.get(item["status"], {}).get("rank", 99)
    order = {"urgent": lambda i: (rank(i), i["remote"]), "name": lambda i: i["label"].casefold(),
             "group": lambda i: (i["group"].casefold(), i["label"].casefold()), "app": lambda i: 0}[sort]
    ids = [i["id"] for i in sorted(items, key=order)]
    top = [pin for pin in pins if pin in ids]
    return top + [i for i in ids if i not in top]


class Feed:
    """Runs an app's `live` command while one of its pages is showing, and keeps the last thing it printed."""

    def __init__(self, app: apps.App) -> None:
        self.app, self.data, self.fresh = app, None, threading.Event()
        self.stopping, self.again, self.process = threading.Event(), threading.Event(), None
        threading.Thread(target=self.run, daemon=True).start()

    def run(self) -> None:
        while not self.stopping.is_set():
            self.again.clear()
            started = time.monotonic()
            try:
                self.process = subprocess.Popen(
                    ["/bin/sh", "-c", self.app.live], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                    env=os.environ | pages.environment(self.app), start_new_session=True, errors="replace")
                if self.stopping.is_set():
                    self.end()
                if self.app.every:
                    self.process.stdin.close()
                    self.take(self.process.communicate(timeout=30)[0].strip().split("\n")[-1])
                else:
                    while line := self.process.stdout.readline(1_000_000):
                        self.take(line)
                    self.process.wait()
            except subprocess.TimeoutExpired:
                self.end()
            except (OSError, ValueError) as error:
                self.complain(error)
            if self.app.every:
                self.again.wait(self.app.every)
            elif not self.stopping.is_set():
                self.stopping.wait(5 if time.monotonic() - started < 5 else 1)  # it stopped by itself: try again

    def complain(self, error) -> None:
        if not self.stopping.is_set():
            print(f"{self.app.id}: {error}", file=sys.stderr, flush=True)

    def take(self, line: str) -> None:
        if line.strip():
            try:
                self.data = cleaned(json.loads(line))
                self.fresh.set()
            except ValueError:
                self.complain(f"live printed something that is not JSON: {line[:80]!r}")

    def look_again(self) -> None:
        self.again.set()
        if not self.app.every and self.process and self.process.poll() is None:
            try:
                self.process.stdin.write("\n")
                self.process.stdin.flush()
            except (OSError, ValueError):
                pass

    def end(self) -> None:
        try:
            os.killpg(self.process.pid, signal.SIGTERM)
        except (OSError, AttributeError):
            pass

    def stop(self) -> None:
        self.stopping.set()
        self.again.set()
        self.end()


class Live:
    """Redraws only what changed, and only on the page being shown."""

    def __init__(self, dev: str = "") -> None:
        self.dev, self.ref, self.places = dev, "", []
        self.drawn: dict[tuple[str, int], object] = {}
        self.order: list[str] = []
        self.sorted_by: object = None
        self.feed: Feed | None = None

    def show(self, wanted: dict) -> None:
        """wanted: key index -> (what the tile depends on, function that draws it)."""
        drawn = {}
        for index, (facts, draw) in wanted.items():
            if self.drawn.get((self.ref, index), self) != facts:
                drawn[index] = draw()
                self.drawn[self.ref, index] = facts
        if drawn:
            save(self.dev, self.ref, drawn)
            push(self.dev, self.ref, drawn)

    def enter(self, ref: str) -> None:
        """A page has come up. Only its own app's command runs."""
        before = self.ref.partition("/")[0]
        self.ref, self.order = ref, []
        self.places = pages.places(ref) if ref else []
        app = apps.active().get(ref.partition("/")[0])
        if self.feed and (not app or self.feed.app != app):
            self.feed.stop()
            self.feed = None
        if app and app.live and not self.feed:
            self.feed = Feed(app)
        elif self.feed:
            self.feed.fresh.set()
        if app and before != app.id:
            keep(app.id, "turn", 0)

    def close(self) -> None:
        if self.feed:
            self.feed.stop()

    def update(self) -> None:
        """Draw what the app's command last reported."""
        app, data = self.feed.app, self.feed.data
        if data is None:
            return
        wanted = {}
        spots = [i for i, p in enumerate(self.places) if p.kind == "item"]
        turn, count = self.items(app, data["items"], spots, wanted) if spots else (0, 1)
        for index, place in enumerate(self.places):
            if place.kind != "key":
                continue
            spec, tap = place.spec, place.spec["tap"].split()
            name = spec.get("count")
            changes = self.changes(app, place, data["keys"])
            if name:
                number = max(0, data["counts"].get(name, 0))
                wanted[index] = (number, lambda number=number, spec=spec: item_tiles.count_tile(number, spec.get("label", "")))
            elif tap[0] in ("@turn", "@sort", "@unpin-all"):
                if tap[0] == "@sort":
                    look = "chosen" if sort_of(app) == tap[1] else "glass"
                elif tap[0] == "@turn":
                    look = "faded" if (turn == 0 if int(tap[1]) < 0 else turn == count - 1) else "glass"
                else:
                    look = "glass" if state(app.id, "pins", []) else "faded"
                wanted[index] = (look, lambda place=place, look=look: place.tile(look))
            else:
                wanted[index] = (changes, lambda place=place, changes=changes: place.tile(**changes))
        self.show(wanted)

    def changes(self, app: apps.App, place: pages.Place, keys: dict) -> dict:
        """Label, icon or colour the command gave a key just now."""
        name = next((n for n in keys if app.keys.get(n) is place.spec), None)
        try:
            return apps.check(dict(keys[name]), {k: apps.KEY[k] for k in ("label", "icon", "ink", "colour")}, name) and \
                apps.check_key(dict(keys[name]), name) if name else {}
        except apps.Problem as problem:
            self.feed.complain(problem)
            return {}

    def items(self, app: apps.App, items: list[dict], spots: list[int], wanted: dict) -> tuple[int, int]:
        live = {i["id"]: i for i in items}
        pins = state(app.id, "pins", [])
        now = (sort_of(app), pins)
        if not self.order or self.sorted_by != now:
            # Sorted when the page opens or the sorting or a pin changes. After that, places are kept.
            self.sorted_by = now
            self.order = sorted_ids(app, items, *now)
        # One that went away leaves a gap; a new one fills the first gap or goes last.
        self.order = [i if i in live else "" for i in self.order]
        for new in (i for i in live if i not in self.order):
            if "" in self.order:
                self.order[self.order.index("")] = new
            else:
                self.order.append(new)
        while self.order and not self.order[-1]:
            self.order.pop()
        count = max(1, -(-len(self.order) // len(spots)))
        turn = max(0, min(state(app.id, "turn", 0), count - 1))
        part = self.order[turn * len(spots):(turn + 1) * len(spots)]
        shown = {i: live.get(part[n]) if n < len(part) else None for n, i in enumerate(spots)}
        keep(app.id, "pages", count)
        keep(app.id, "items", {str(i): item["id"] for i, item in shown.items() if item})
        for index, item in shown.items():
            pinned = bool(item) and item["id"] in pins
            wanted[index] = ((item and {k: item[k] for k in item if k not in ("id", "group")}, pinned),
                             lambda item=item, pinned=pinned: self.item(app, item, pinned))
        return turn, count

    @staticmethod
    def item(app: apps.App, item: dict | None, pinned: bool):
        if item is None:
            return tiles.blank_tile()
        if app.status:
            look = app.status.get(item["status"], {})
            tile = item_tiles.item_tile(item, look.get("look", "idle"), look.get("colour"), str(app.folder))
        else:
            tile = tiles.compose(tiles.mark(item["icon"], None, str(app.folder)), item["label"], detail=item["detail"])
        return tiles.outline(tile) if pinned else tile

    def has_sound(self) -> bool:
        return any(p.spec.get("mute") or p.spec.get("mute_badges") for p in self.places)

    def sound(self) -> None:
        off = {"speaker": muted("@DEFAULT_AUDIO_SINK@"), "microphone": muted("@DEFAULT_AUDIO_SOURCE@")}
        icons = {"speaker": "volume-off", "microphone": "microphone-off"}
        badges = [icons[name] for name in off if off[name]]
        wanted = {}
        for index, place in enumerate(self.places):
            name = place.spec.get("mute")
            if name:
                look = {"icon": icons[name], "colour": "alarm", "ink": "#FFFFFF",
                        "label": "Muted" if name == "speaker" else "Mic muted"} if off[name] else {}
                wanted[index] = (off[name], lambda place=place, look=look: place.tile(**look))
            elif place.spec.get("mute_badges"):
                wanted[index] = (badges, lambda place=place: tiles.with_badges(place.tile(), badges))
        self.show(wanted)


def changed_at(path) -> int:
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return 0


def watch() -> None:
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    sound, parent = threading.Event(), os.getppid()
    threading.Thread(target=listen_for_sound, args=(sound,), daemon=True).start()
    dev = base.device()
    live, files, stamp, checked = Live(dev), apps.stamps(), None, 0.0
    try:
        while os.getppid() == parent:  # the shell went away: stop too
            time.sleep(0.2)
            try:
                if time.monotonic() - checked > 2:  # an app was edited
                    checked = time.monotonic()
                    if (now := apps.stamps()) != files:
                        files, stamp = now, None
                now = [changed_at(p) for p in (base.selected_file(dev), STATE / "wake.json", base.SETTINGS, STATE / "applied.json")]
                if now != stamp:
                    if stamp is None or now[2:] != stamp[2:]:  # settings, pages or definitions changed: start over
                        live.close()
                        apps.forget()
                        dev = base.device()
                        live = Live(dev)
                    stamp = now
                    ref = pages.ref_of(base.selected(dev)) if dev else ""
                    if ref != live.ref:
                        live.enter(ref)
                        sound.set()
                    elif live.feed:
                        live.feed.fresh.set()
                        live.feed.look_again()
                # Without the running() checks a tile would start OpenDeck when it has been quit.
                if sound.is_set() and live.has_sound() and base.running():
                    sound.clear()
                    live.sound()
                if live.feed and live.feed.fresh.is_set() and base.running():
                    live.feed.fresh.clear()
                    live.update()
            except Exception as error:  # keep serving; the shell's log has the reason
                print(f"{type(error).__name__}: {error}", file=sys.stderr, flush=True)
                time.sleep(2)
    finally:
        live.close()
