# Adding and changing pages

Everything on the deck comes from text files:

| File | What it holds |
|---|---|
| `keys.toml` | Keys any page can use, also offered for Home |
| `apps/<name>/app.toml` | One app: its pages, keys and live items |
| `apps/<name>/<script>` | Optional. Reports live items and carries out actions |

The shipped files are in the plugin's folder and are replaced when it updates. Put yours in
`~/.config/omarstreamkeys/`, in the same arrangement:

- **`keys.toml`** adds keys, or changes single fields of a shipped key.
- **`apps/<name>/`** replaces the shipped app of that name completely, or adds a new one. **Customise** on
  the config page makes the copy for you. Delete your copy to go back to the shipped one.

To use the program in the examples below, make a short name for it:

```bash
alias osk=~/.config/omarchy/plugins/io.github.romills.omarstreamkeys/bin/omarstreamkeys
```

`osk check` reports mistakes in your files. Changes to layouts, labels and commands need **Update deck** on the
config page. Changes to a live script are picked up within a few seconds.

## A key of your own

In `~/.config/omarstreamkeys/keys.toml`:

```toml
[Notes]
label = "Notes"
icon = "folder"
colour = "#7010E8"
tap = "xdg-open ~/Notes"
hold = "omarchy-launch-editor ~/Notes/today.md"
```

It is then in the list when you click a key on the config page.

## A live page in two files

This shows Docker containers: green when running, amber when unhealthy. Tap restarts one, hold pins it.

`~/.config/omarstreamkeys/apps/docker/app.toml`:

```toml
name = "Docker"
needs = "docker"
live = "$APP/containers"
every = 5

[home]
icon = "view-grid"
page = "Containers"

[items]
tap = "docker restart {id}"
hold = "@pin"
sorts = ["urgent", "name"]

[status]
unhealthy = { look = "asking", rank = 0 }
running = { look = "done", rank = 1 }
exited = { look = "idle", rank = 2 }

[pages.Containers]
layout = [
  "<Home|Docker  .      .      SortUrgent  SortName",
  "PageUp        @item  @item  @item       @item",
  "PageDown      @item  @item  @item       @item",
]

[keys.Docker]
label = "Docker"
icon = "view-grid"
```

`~/.config/omarstreamkeys/apps/docker/containers`, made executable with `chmod +x`:

```bash
#!/bin/bash
docker ps -a --format json | jq -sc '{items: map({
  id: .ID, label: .Names, detail: .Image,
  status: (if (.Status | test("unhealthy")) then "unhealthy" else .State end)})}'
```

Then `osk check`, `osk try docker` to see what the script reports, and **Update deck**.

## Layouts

A page is three rows of five:

| Write | For |
|---|---|
| `Name` | A key from this app's `[keys]`, or from `keys.toml` |
| `>Page` | Opens a page of this app. Drawn black with a down arrow |
| `<Page` or `<Home` | Goes back up. Drawn grey with an up arrow |
| `=Page` | The page you are on. Drawn grey |
| `<Home\|Name` | Any of these three, drawn like the key `Name` |
| `@item` | A live item |
| `@pick` | The next key from the page's `pick` list whose `needs` is installed |
| `.` | Nothing |

`>Page` takes its label and icon from the key with the same name as the page.

## Fields

### A key

| Field | Meaning |
|---|---|
| `label`, `icon` | What is drawn |
| `ink` | Icon colour, like `"#7DB4FF"` |
| `colour` | `app`, `nav`, `tool`, `audio`, `mute`, `media`, `window`, `light`, `new`, `danger`, `alarm`, `action`, or like `"#7010E8"` |
| `tap`, `hold` | Commands. A key with `hold` runs its tap when you let go |
| `hold_after` | Seconds, when this key needs longer than the config page's setting |
| `warn` | Turns the key red with these words during a hold. Letting go early then does nothing |
| `arm` | Runs when the key goes down. What it prints becomes `{armed}` in `hold`; if it fails, nothing else runs |
| `hold_here` | Runs when the key is held as `=Page` |
| `count` | Shows this number from the script's `counts` |
| `mute` | `speaker` or `microphone`: turns red while muted |
| `needs` | A program. The key is left out when it is not installed |
| `hidden` | In `keys.toml`: not offered for Home |

**Icons** are the name of a file in the plugin's `glyphs/`, `agent:claude` (any agent Omarchy has a mark for),
`app:<desktop id>`, `class:<window class>`, `letter:<word>`, or a `.svg` or `.png` in the app's folder.

### An app

| Field | Meaning |
|---|---|
| `name`, `needs` | As above. The app is left out when `needs` is not installed |
| `live` | The command that reports items |
| `every` | Seconds between runs of `live`. Leave it out for a command that keeps running |
| `[home]` | The key for Home: `page` to open, and `label`, `icon`, `ink`, `tap`, `hold`, `mute_badges` |
| `[items]` | `tap` and `hold` for items, where `{id}` is the item's ID, and `sorts` |
| `[status]` | For each status: `look` (`asking`, `done`, `working`, `idle`), `rank`, `colour` |

Sort orders are `urgent` (by `rank`), `name`, `group` and `app` (the order the script gives). The first one listed
is the default. Without `[status]`, items are drawn as plain keys.

## Commands

Commands run with `sh`, as you.

- `$APP` is the app's folder and `$OSK` is this plugin's program. `$OSK notify 'text'`, `$OSK show <app id>`,
  `$OSK focus <window class>` and `$OSK front` are there for scripts. Run `osk` alone for the full list.
- `{id}` and `{armed}` are quoted for you. Don't put quotes around them.
- Built-in actions start with `@`: `@page <Page>`, `@turn 1`, `@turn -1`, `@sort <order>`, `@pin` (for items),
  `@unpin-all`, and `@deck-brightness 10` as a tap.

## The live command

It prints JSON, one object on one line:

```json
{"items": [{"id": "a1", "label": "Build", "detail": "2/3 tests", "icon": "agent:claude",
            "status": "working", "group": "server", "remote": true}],
 "counts": {"waiting": 2},
 "keys": {"Deploy": {"label": "Deploying", "colour": "alarm"}}}
```

Only `items[].id` is required. `remote` draws a small cloud. `keys` changes a key's `label`, `icon`, `ink` or
`colour` for as long as it is reported.

There are two ways to run it:

- **With `every`**: it prints one line and exits, and is run again after that many seconds. Simplest.
- **Without `every`**: it keeps running and prints a line whenever something changes. A line on its standard
  input means "look again now", and the end of standard input means "stop". Use this for quick updates.

It runs only while one of the app's pages is on the deck. Print nothing when the app is closed, and the last
picture stays. Errors go to the shell's log: `journalctl --user -f | grep omarstreamkeys`.

`apps/herdr/herdr` is a complete example of the second kind.

## Keys that are hard to undo

Follow Herdr's Close tab key: a long `hold_after`, a `warn`, and an `arm` that prints what is about to be closed.
The `hold` command then closes only that, and only if it is still what you are looking at.
