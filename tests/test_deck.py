"""Run with: python3 -m unittest discover tests   (needs python-pillow and librsvg)

Uses a made-up home folder and stand-in programs, so it never touches a real deck."""

import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

TMP = tempfile.TemporaryDirectory()
HOME = Path(TMP.name)
os.environ.update(HOME=str(HOME), XDG_CONFIG_HOME=f"{HOME}/config", XDG_STATE_HOME=f"{HOME}/state",
                  XDG_CACHE_HOME=f"{HOME}/cache", XDG_DATA_HOME=f"{HOME}/data", XDG_DATA_DIRS=f"{HOME}/none",
                  XDG_RUNTIME_DIR=str(HOME))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from deck import __main__ as cli, apps, base, desktop, live, pages, panel, tiles  # noqa: E402

DEV = "sd-TEST"
DEMO = """
name = "Demo"
live = "$APP/feed"
[home]
page = "Main"
icon = "cog"
[items]
tap = "echo tap {id} >> $APP/log"
hold = "@pin"
sorts = ["urgent", "name", "group", "app"]
[status]
bad = { look = "asking", rank = 0 }
ok = { look = "idle", rank = 1, colour = "#7010E8" }
[pages.Main]
pick = ["Gone", "Close"]
layout = ["<Home|Main @pick @pick Many SortName", "PageUp @item @item @item @item", "PageDown . . . UnpinAll"]
[keys.Main]
label = "Main"
[keys.Gone]
needs = "no-such-program"
tap = "true"
[keys.Close]
label = "Close"
tap = "echo tap >> $APP/log"
arm = "cat $APP/armed"
hold = "echo close {armed} >> $APP/log"
hold_after = 0.4
warn = "Keep holding"
[keys.Many]
count = "many"
tap = "true"
"""


class Case(unittest.TestCase):
    def setUp(self):
        import shutil
        for name in ("config", "state", "data"):
            shutil.rmtree(HOME / name, ignore_errors=True)
        base.write_json(base.OPENDECK / "profiles" / DEV / "Mine.json", {"keys": [None] * 15})
        base.write_json(base.selected_file(DEV), {"selected_profile": "Mine"})
        apps = HOME / "data/applications"
        apps.mkdir(parents=True)
        (apps / "demo.desktop").write_text("[Desktop Entry]\nName=<img src=x> Demo\nStartupWMClass=DemoApp\n")
        (apps / "bad;id.desktop").write_text("[Desktop Entry]\nName=Bad\n")
        desktop.apps.cache_clear()
        self.demo = self.write("demo", DEMO)
        for target, value in (("deck.base.running", lambda: False), ("deck.desktop.installed_agents", lambda: ["claude", "grok"]),
                              ("deck.apps.installed", lambda command: command != "no-such-program")):
            patch = mock.patch(target, value)
            patch.start()
            self.addCleanup(patch.stop)


    def write(self, name, text):
        folder = base.OWN / "apps" / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "app.toml").write_text(text)
        apps.forget()
        return folder


class Pages(Case):
    def test_every_shipped_key_is_drawn_and_leads_somewhere(self):
        self.assertEqual(apps.everything()[1], {})
        for ref in pages.pages():
            for index, place in enumerate(pages.places(ref)):
                if place.kind == "empty":
                    continue
                item, image = pages.action(DEV, ref, index, place)
                self.assertEqual(image.size, (288, 288))
                self.assertTrue(item["settings"], (ref, index))
                if "profile" in item["settings"]:
                    self.assertIn(item["settings"]["profile"], map(pages.profile, pages.pages()))

    def test_an_app_that_is_not_installed_leaves_no_trace(self):
        with mock.patch("deck.apps.installed", lambda command: command != "herdr-app"):
            apps.forget()
            self.assertFalse([ref for ref in pages.pages() if ref.startswith("herdr/")])
            self.assertNotIn("open/herdr", pages.home())

    def test_pick_takes_the_next_installed_key(self):
        found = pages.places("demo/Main")
        self.assertEqual((found[1].spec["label"], found[2].kind), ("Close", "empty"))

    def test_set_up_and_remove_leave_the_users_pages_alone(self):
        mine = base.OPENDECK / "profiles" / DEV / "Mine.json"
        before = mine.read_bytes()
        pages.set_up()
        self.assertEqual(base.selected(DEV), "OSK-Home")
        self.assertFalse(panel.state()["changed"])
        pages.set_up()  # again: must still remember the user's own page
        pages.remove()
        self.assertEqual((mine.read_bytes(), base.selected(DEV)), (before, "Mine"))
        self.assertEqual(list((base.OPENDECK / "profiles" / DEV).glob("OSK-*")), [])
        self.assertTrue(list((base.STATE / "backups").iterdir()))

    def test_changes_are_reported_until_the_deck_is_updated(self):
        pages.set_up()
        panel.set_key("4", "Mic")
        self.assertTrue(panel.state()["changed"])
        pages.set_up()
        self.assertFalse(panel.state()["changed"])
        self.write("demo", DEMO.replace('label = "Main"', 'label = "Other"'))
        self.assertTrue(panel.state()["changed"])


class Messages(unittest.TestCase):
    def test_sent_directly_and_the_slow_way_only_when_that_fails(self):
        for code, calls in ((0, 1), (1, 2)):
            with mock.patch("deck.base.subprocess.run") as run, mock.patch("deck.base.shutil.which", lambda name: name):
                run.return_value.returncode = code
                base.send({"event": "x"})
            self.assertEqual(run.call_count, calls)
            direct = run.call_args_list[0][0][0]
            self.assertLess(direct.index("--"), direct.index("--process-message"))  # or busctl takes it for its own


class Files(Case):
    def test_mistakes_are_named_and_stop_set_up(self):
        for old, new, words in (
                ('page = "Main"', 'page = "Mian"', "home: page"), ("SortName", "SortNmae", 'no key "SortNmae"'),
                ("<Home|Main", ">Nowhere", 'no page "Nowhere"'), ('"@pin"', '"@pinn"', "not a built-in"),
                ('label = "Main"', "label = 4", "label must be text"), ('icon = "cog"', 'icno = "cog"', 'unknown setting "icno"'),
                ('"PageDown . . . UnpinAll"', '"PageDown . ."', "3 rows of 5"), ('look = "asking"', 'look = "angry"', "look is one of"),
                ("hold_after = 0.4", "hold_after = 99", "hold_after"), ('name = "Demo"', "name = ", "app.toml"),
                ('live = "$APP/feed"', "", '@item needs "live"')):
            with self.subTest(new):
                self.assertIn(old, DEMO)
                self.write("demo", DEMO.replace(old, new, 1))
                self.assertIn(words, apps.everything()[1].get("demo", "no problem reported"))
                self.assertIn("herdr", apps.active())  # the others still work
                with self.assertRaises(SystemExit):
                    pages.set_up()
        self.assertFalse(pages.is_set_up(DEV))

    def test_own_keys_add_to_and_change_shipped_ones(self):
        (base.OWN / "keys.toml").write_text('[Notes]\nlabel = "Notes"\ntap = "true"\n[Lock]\nlabel = "Bye"\n')
        apps.forget()
        self.assertIn("Notes", pages.home_keys())
        self.assertEqual((apps.shared()["Lock"]["label"], apps.shared()["Lock"]["tap"]), ("Bye", "omarchy-system-lock"))
        (base.OWN / "keys.toml").write_text("[Broken")
        apps.forget()
        self.assertEqual(panel.state()["apps"][0]["id"], "keys.toml")

    def test_customise_copies_once_and_keeps_edits(self):
        path = apps.customise("system")
        path.write_text(path.read_text().replace('name = "System"', 'name = "Mine"'))
        apps.customise("system")
        apps.forget()
        self.assertEqual((apps.active()["system"].name, apps.active()["system"].own), ("Mine", True))
        with self.assertRaises(SystemExit):
            apps.customise("../x")

    def test_switching_an_app_off_keeps_its_home_key_for_later(self):
        base.save_settings(home=["open/demo", *["."] * 14])
        panel.change("app.demo", "off")
        self.assertEqual(pages.home()[0], ".")
        panel.set_key("1", "Lock")
        panel.change("app.demo", "on")
        self.assertEqual(pages.home()[:2], ["open/demo", "Lock"])

    def test_ids_cannot_run_commands(self):
        app = apps.active()["demo"]
        cli.run(pages.shell(app, app.items["tap"], id="$(touch $APP/bad); 'x"), wait=True)
        self.assertFalse((self.demo / "bad").exists())
        self.assertEqual((self.demo / "log").read_text(), "tap $(touch $APP/bad); 'x\n")


class Settings(Case):
    def test_hostile_values_are_refused(self):
        for name, value in (("hold", "9"), ("hold", "nan"), ("sort.demo", "x"), ("sort.nobody", "name"), ("app.settings", "off"), ("device", "../../etc"), ("monitor", "1"), ("home", "[]")):
            with self.assertRaises((SystemExit, ValueError), msg=name):
                panel.change(name, value)
        for index, key in (("10", "Lock"), ("15", "Lock"), ("-1", "Lock"), ("0", "app/$(touch x)"), ("0", "agent/evil"), ("0", "open/nobody"), ("0", "PageUp")):
            with self.assertRaises(SystemExit, msg=key):
                panel.set_key(index, key)

    def test_damaged_settings_fall_back(self):
        base.SETTINGS.parent.mkdir(parents=True, exist_ok=True)
        base.SETTINGS.write_text('{"hold": "soon", "sort": {"demo": 4}, "home": ["rm -rf", 3], "monitor": null, "off": 1}')
        self.assertEqual(base.settings()["hold"], 0.5)
        self.assertEqual(len(pages.home()), 15)
        base.SETTINGS.write_text("{")
        self.assertEqual(base.settings(), base.DEFAULTS)

    def test_app_names_cannot_carry_markup(self):
        self.assertNotIn("<", desktop.apps()["demo"]["name"])
        self.assertNotIn("bad;id", desktop.apps())
        with mock.patch("subprocess.run") as run:
            base.notify("<img src=x> & more")
        self.assertEqual(run.call_args[0][0][-1], "&lt;img src=x&gt; &amp; more")

    def test_window_class_finds_its_app(self):
        self.assertEqual(desktop.app_for_class("demoapp"), "demo")
        for cls in ("DemoApp", "org.omarchy.claude", "chrome-example.com__-Default", "nobody.knows"):
            self.assertEqual(tiles.tile({"icon": f"class:{cls}", "label": desktop.name_of_class(cls)}).size, (288, 288))


class Press(Case):
    def press(self, held, index, armed="t1"):
        mark = HOME / "mark"
        for path in (mark, self.demo / "log", self.demo / "armed"):
            path.unlink(missing_ok=True)
        if armed:
            (self.demo / "armed").write_text(armed)
        base.save_settings(hold=0.2)
        live.keep("demo", "items", {"6": "a b"})
        live.keep("demo", "pins", [])
        timer = threading.Timer(held, mark.touch)
        timer.start()
        with mock.patch("deck.live.push") as push:
            cli.press(str(mark), "demo/Main", index)
        timer.join()
        time.sleep(0.1)
        log = self.demo / "log"
        return log.read_text().strip() if log.exists() else "", live.state("demo", "pins", None), push.call_count

    def test_item_tap_and_hold(self):
        self.assertEqual(self.press(0.05, "6"), ("tap a b", [], 0))
        python = HOME / "data/omarstreamkeys/venv/bin/python"  # built-in actions start the program again
        python.parent.mkdir(parents=True)
        python.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
        python.chmod(0o755)
        self.assertEqual(self.press(0.9, "6")[:2], ("", ["a b"]))

    def test_guarded_hold(self):
        self.assertEqual(self.press(0.9, "1"), ("close t1", [], 2))       # warned, then done
        self.assertEqual(self.press(0.05, "1")[0], "tap")
        self.assertEqual(self.press(0.36, "1")[0], "")                    # let go after the warning
        self.assertEqual(self.press(0.9, "1", armed=None), ("", [], 0))   # the app called it off


class LiveItems(Case):
    def start(self, items, ref="demo/Main"):
        now = live.Live(DEV)
        with mock.patch("deck.live.Feed") as feed:
            now.enter(ref)
        now.feed = feed.return_value
        now.feed.app, now.feed.data = apps.active()["demo"], live.cleaned(items)
        return now

    @staticmethod
    def some(count, **more):
        return [{"id": f"i{n:02}", "label": f"n{n:02}", "status": "ok"} | more for n in range(count)]

    def test_places_are_kept_and_pages_clamped(self):
        now = self.start({})
        many, spots = live.cleaned({"items": self.some(9)})["items"], [6, 7, 8, 9]
        live.keep("demo", "turn", 99)
        self.assertEqual(now.items(now.feed.app, many, spots, {}), (2, 3))
        live.keep("demo", "turn", 0)
        now.items(now.feed.app, many[1:], spots, {})
        self.assertEqual(live.state("demo", "items", {}), {"7": "i01", "8": "i02", "9": "i03"})

    def test_sorting_and_pins(self):
        items = live.cleaned({"items": [{"id": "a", "label": "beta", "status": "ok"}, {"id": "b", "label": "alpha", "status": "ok", "group": "x"},
                                        {"id": "c", "label": "gamma", "status": "bad", "group": "x"}]})["items"]
        app = apps.active()["demo"]
        self.assertEqual(["".join(live.sorted_ids(app, items, way, [])) for way in base.SORT_WAYS], ["cab", "bac", "abc", "abc"])
        self.assertEqual("".join(live.sorted_ids(app, items, "name", ["c", "gone"])), "cba")

    def test_only_changes_are_sent(self):
        now = self.start({"items": self.some(2), "counts": {"many": 3}, "keys": {"Close": {"label": "Busy"}}})
        with mock.patch("deck.live.push") as push:
            now.update()
            now.update()
            self.assertEqual(push.call_count, 1)
            now.feed.data = live.cleaned({"items": self.some(2), "counts": {"many": 4}, "keys": {"Close": {"label": "Busy"}}})
            now.update()
        self.assertEqual(list(push.call_args[0][2]), [3])

    def test_odd_output_is_dropped(self):
        for odd in (None, [], 3, {"items": 4}, {"items": [1, {}, {"id": 5}, {"id": ""}], "counts": {"x": "y", "z": True}, "keys": [1]}):
            self.assertEqual(live.cleaned(odd), {"items": [], "counts": {}, "keys": {}})

    def feed(self, script, every=0.0):
        path = self.demo / "feed"
        path.write_text("#!/bin/sh\n" + script)
        path.chmod(0o755)
        app = apps.active()["demo"]
        app.every = every
        feed = live.Feed(app)
        self.addCleanup(feed.stop)
        return feed

    def test_a_command_that_keeps_running(self):
        feed = self.feed('n=0; while :; do n=$((n+1)); echo "{\\"counts\\": {\\"many\\": $n}}"; read -r x || exit; done')
        self.assertTrue(feed.fresh.wait(3))
        feed.fresh.clear()
        self.assertFalse(feed.fresh.wait(0.3))
        feed.look_again()
        self.assertTrue(feed.fresh.wait(3))
        self.assertEqual(feed.data["counts"], {"many": 2})
        feed.stop()
        feed.process.wait(3)

    def test_a_command_run_again_and_again(self):
        feed = self.feed('echo x >> "$APP/runs"; echo \'{"items": [{"id": "a"}]}\'', every=0.5)
        time.sleep(1.4)
        self.assertGreaterEqual(len((self.demo / "runs").read_text().split()), 2)
        self.assertEqual(feed.data["items"][0]["label"], "a")


def space(ident, name, *statuses, active=False, machine=None, front=0):
    return {"id": ident, "name": name, "active": active, "machine": machine, "tabs": [
        {"id": f"{ident}-{n}", "name": str(n + 1), "active": n == front,
         "terminals": [{"terminal": f"{ident}-{n}", "app": "claude", "status": status}]}
        for n, status in enumerate(statuses)]}


class Herdr(unittest.TestCase):
    """The shipped Herdr script, with Herdr itself replaced."""

    def setUp(self):
        from importlib.machinery import SourceFileLoader
        from importlib.util import module_from_spec, spec_from_loader
        loader = SourceFileLoader("herdr_app", str(base.ROOT / "apps/herdr/herdr"))
        self.herdr = module_from_spec(spec_from_loader("herdr_app", loader))
        loader.exec_module(self.herdr)
        self.did = []
        self.herdr.do = lambda command, **args: self.did.append((command, args)) or True
        self.herdr.show = lambda: True
        self.herdr.notify = lambda text: None

    def world(self, *spaces, front=True):
        self.herdr.spaces, self.herdr.in_front = lambda: list(spaces), lambda: front
        self.did.clear()

    def test_item_shows_the_most_urgent_tab(self):
        item = self.herdr.item(space("b", "~", "working", "blocked", machine="box"))
        self.assertEqual((item["status"], item["label"], item["detail"], item["remote"]), ("blocked", "Home", "1/2", True))

    def test_second_press_goes_to_the_next_tab(self):
        for front, wanted in ((0, "b-1"), (1, "b-0")):
            self.world(space("b", "x", "idle", "idle", active=True, front=front))
            self.herdr.go("b")
            self.assertEqual(self.did, [("tab.select", {"id": wanted})])

    def test_first_press_arrives_at_what_needs_you(self):
        self.world(space("b", "x", "idle", "done"))
        self.herdr.go("b")
        self.world_did = list(self.did)
        self.assertEqual(self.world_did, [("agent.focus", {"terminal": "b-1"})])
        self.world(space("b", "x", "idle", "idle", active=True), front=False)  # Herdr was behind: only bring it back
        self.herdr.go("b")
        self.assertEqual(self.did, [("space.select", {"id": "b"})])

    def test_close_only_what_is_on_screen(self):
        here = space("b", "x", "idle", "idle", active=True)
        for tab, front, closes in (("b-0", True, 1), ("b-1", True, 0), ("b-0", False, 0)):
            self.world(here, front=front)
            self.herdr.close(tab)
            self.assertEqual(len(self.did), closes)


if __name__ == "__main__":
    unittest.main()
