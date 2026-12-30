"""Commands run by the deck's keys, by app scripts, by the shell service and by the config page."""

from __future__ import annotations

import json
import select
import subprocess
import sys
import time
from pathlib import Path

from . import apps, base, desktop, pages

USAGE = """usage: omarstreamkeys <command>

Setting up
  state                       everything the config page shows, as JSON
  set-up | remove             write this plugin's pages to the deck, or take them off
  customise <app>             make your own copy of an app in ~/.config/omarstreamkeys/apps
  check [folder]              look for mistakes in your files, or in one app's folder
  try <app>                   run an app's live command once and show what the deck would get

For app scripts
  notify <text>               show a notification
  front                       print the class of the window in front
  focus <class>               bring a window forward
  show <app id>               the same, starting the app when it is closed
  app <app id>                focus or start an app without waiting
  windows <count>             live items for the most recent windows"""


def built_in(app: str, verb: str, *args: str) -> None:
    """The "@..." actions of app.toml."""
    from . import live
    if verb == "page":
        base.show_profile(pages.profile(f"{app}/{args[0]}"))
        return
    if verb == "turn":
        last = live.state(app, "pages", 1) - 1
        live.keep(app, "turn", max(0, min(last, live.state(app, "turn", 0) + int(args[0]))))
    elif verb == "sort":
        base.save_settings(sort=base.settings()["sort"] | {app: args[0]})
        live.keep(app, "turn", 0)
        home = apps.active()[app].home["page"]
        base.show_profile(pages.profile(f"{app}/{home}"))
    elif verb == "unpin-all":
        live.keep(app, "pins", [])
    elif verb == "pin":
        pins = live.state(app, "pins", [])
        if args[0] in pins:
            live.keep(app, "pins", [pin for pin in pins if pin != args[0]])
        else:
            live.keep(app, "pins", [*pins, args[0]])
            live.keep(app, "turn", 0)  # show where it went
    live.wake()


def run(command: str, wait: bool = False) -> None:
    if wait:
        subprocess.run(["/bin/sh", "-c", command], check=False)
    else:
        subprocess.Popen(["/bin/sh", "-c", command], start_new_session=True)


def press(mark: str, ref: str, index: str) -> None:
    """A key with a long press. The key's release command creates `mark`."""
    from . import live
    up, start, at = Path(mark), time.monotonic(), int(index)
    place = pages.places(ref)[at]
    spec, values = place.spec, {}
    tap, hold, limit = place.tap, place.hold, spec.get("hold_after", base.settings()["hold"])
    if place.kind == "item":
        ident = live.state(place.app.id, "items", {}).get(index)  # read before keys can move
        if ident is None:
            return
        tap, hold, values = spec.get("tap", ""), spec["hold"], {"id": ident}
    arm = subprocess.Popen(["/bin/sh", "-c", pages.shell(place.app, spec["arm"])], stdout=subprocess.PIPE,
                           stdin=subprocess.DEVNULL, text=True) if spec.get("arm") else None
    ready, warned, held = arm is None, False, False
    while not up.exists():
        if arm and not ready and arm.poll() is not None:
            if arm.returncode:
                return  # the app called it off
            values["armed"], ready = arm.stdout.read().strip(), True
        passed = time.monotonic() - start
        if ready and passed >= limit:
            held = not up.exists()
            break
        if ready and spec.get("warn") and passed >= 0.3 and not warned:
            warned = True
            live.push(base.device(), ref, {at: place.tile(label=spec["warn"], colour="alarm")})
        time.sleep(0.01)
    if held:
        run(pages.shell(place.app, hold, **values), wait=warned or place.kind == "item")
    elif tap and not warned:
        run(pages.shell(place.app, tap, **values), wait=place.kind == "item")
    if warned:
        live.push(base.device(), ref, {at: place.tile()})
    if place.kind == "item" or warned:
        live.wake()


def tap_item(ref: str, index: str) -> None:
    from . import live
    place = pages.places(ref)[int(index)]
    ident = live.state(place.app.id, "items", {}).get(index)
    if ident is not None and place.spec.get("tap"):
        run(pages.shell(place.app, place.spec["tap"], id=ident), wait=True)
        live.wake()


def windows(count: int) -> None:
    last = None
    while True:
        items = [{"id": row["class"], "label": desktop.name_of_class(row["class"]), "icon": f"class:{row['class']}"}
                 for row in desktop.recent_apps(count)]
        if items != last:
            print(json.dumps({"items": items}), flush=True)
            last = items
        if select.select([sys.stdin], [], [], 1)[0] and not sys.stdin.readline():
            return


def show(app: str) -> int:
    """Bring an app's window forward, starting the app and waiting for it when it is closed."""
    def found():
        return next((r["address"] for r in desktop.clients() if desktop.app_for_class(r.get("class") or "") == app), None)
    if app not in desktop.apps():
        return 1
    address, end = found(), time.time() + 15
    if not address:
        desktop.launch(app)
    while not address and time.time() < end:
        time.sleep(0.25)
        address = found()
    if address:
        desktop.focus(address)
    return 0 if address else 1


def check(folder: str | None) -> int:
    if folder:
        try:
            apps.load(Path(folder).resolve(), True)
            wrong = {}
        except apps.Problem as problem:
            wrong = {Path(folder).resolve().name: str(problem)}
    else:
        wrong = apps.everything()[1]
    for name, what in wrong.items():
        print(f"{name}: {what}")
    if not wrong:
        print("No mistakes found.")
    return 1 if wrong else 0


def try_app(name: str) -> int:
    from . import live
    app = apps.everything()[0].get(name)
    if not app or not app.live:
        print(f"{name} has no live command, or has a mistake. Run: omarstreamkeys check")
        return 1
    feed = live.Feed(app)
    arrived = feed.fresh.wait(10)
    feed.stop()
    print(json.dumps(feed.data, indent=2) if arrived else "It printed nothing usable within 10 seconds.")
    return 0 if arrived else 1


def main() -> int:
    cmd, *args = sys.argv[1:] or [""]
    count = len(args)
    if cmd == "watch":
        from . import live
        live.watch()
    elif cmd == "press" and count == 3:
        press(*args)
    elif cmd == "item" and count == 2:
        tap_item(*args)
    elif cmd == "built-in" and count >= 2 and args[0] in apps.active() and args[1] in apps.BUILT_IN:
        built_in(*args)
    elif cmd == "open" and count == 1 and args[0] in apps.active():
        app = apps.active()[args[0]]
        base.show_profile(pages.profile(f"{app.id}/{app.home['page']}"))
        if app.home.get("tap"):
            run(pages.shell(app, app.home["tap"]))
    elif cmd == "notify" and count == 1:
        base.notify(args[0])
    elif cmd == "front":
        print(desktop.front_class())
    elif cmd == "focus" and count == 1:
        desktop.focus(desktop.window(args[0]) or "")
    elif cmd == "show" and count == 1:
        return show(args[0])
    elif cmd == "app" and count == 1:
        desktop.launch(args[0])
    elif cmd == "windows" and count == 1:
        windows(max(1, min(15, int(args[0]))))
    elif cmd == "check" and count <= 1:
        return check(args[0] if args else None)
    elif cmd == "try" and count == 1:
        return try_app(args[0])
    elif cmd == "customise" and count == 1:
        print(apps.customise(args[0]))
    elif cmd in ("state", "set", "set-key", "set-up", "remove", "edit"):
        from . import panel
        if cmd == "set" and count == 2:
            panel.change(*args)
        elif cmd == "set-key" and count == 2:
            panel.set_key(*args)
        elif cmd == "edit" and count == 1:
            path = base.OWN / "keys.toml" if args[0] == "keys.toml" else apps.customise(args[0])
            subprocess.Popen(["omarchy-launch-editor", str(path)], start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif cmd == "set-up":
            pages.set_up()
        elif cmd == "remove":
            pages.remove()
        elif cmd != "state":
            raise SystemExit(USAGE)
        apps.forget()
        print(json.dumps(panel.state()))
    else:
        raise SystemExit(USAGE)
    return 0


if __name__ == "__main__":
    sys.exit(main())
