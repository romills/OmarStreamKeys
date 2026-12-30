# OmarStreamKeys

Live [Stream Deck](https://www.elgato.com/stream-deck) pages for [Omarchy](https://omarchy.org/),
through [OpenDeck](https://github.com/nekename/OpenDeck). Keys for your apps, windows, sound
and brightness, with recent windows and mute symbols that stay up to date by themselves.

Every page is a text file, and live keys come from a script beside it, so you can change all of it or
[add pages for your own apps](docs/APPS.md).

**Optional add-on:** if you use [Herdr](https://github.com/herdrdev/herdr), you also get live pages for its agent
sessions. They have [their own section](#herdr-add-on), and everything else works without them.

![The config page](preview.png)

## What you need

- Omarchy with its shell plugins
- A Stream Deck with 15 keys (3 rows of 5). Other sizes are not supported yet.
- OpenDeck, opened at least once with the deck connected. Tested with 2.14.3 from the system
  packages; the Flatpak version is not supported.
- `python-pillow`, which draws the keys: `omarchy pkg add python-pillow`

It also uses programs that come with Omarchy: Python, `librsvg`, `hyprctl`, `wpctl` and `pactl`.

## Install

```bash
omarchy plugin add https://github.com/romills/OmarStreamKeys --enable
omarchy-shell shell toggle io.github.romills.omarstreamkeys '{}'
```

The second command opens the config page. **Nothing on your deck changes until you choose "Set up
deck" there and confirm.** After that, the Configure key on the deck's Settings page opens it too.

## The config page

- **Home page**: click a key and pick an app, agent or action for it.
- **Live tiles**: turns the monitor on or off.
- **Long press**: how long a key is held before its second action runs.
- **Pages**: switch a set of pages on or off, or press **Customise** to get your own copy of its files
  to edit.
- **Set up / Update deck**: writes the pages. Changes to keys and
  layouts reach the deck only when you do this.

## Reading the keys

| Look | Meaning |
|---|---|
| Glass | Does something |
| Black with a yellow down arrow | Opens a page |
| Grey with a white up arrow | Goes back up |
| Plain grey | The menu you are in |
| Three dots | Holding it does something else |
| Light outline | The option in use |
| Red | Muted |
| Faded | Nothing to do right now |

## The pages and their keys

**Home** is yours to fill from the config page. Only the bottom left key is fixed: it opens Settings.
If you put Claude Code or Grok Build on Home, a tap opens it and a hold continues its last session.

**Windows**

| Key | What it does |
|---|---|
| Four recent windows | Go to that window. These update by themselves |
| Tile, Float, Full, Minimize | Change the window in front |
| Opacity | Turns its transparency on or off |
| Square | Keeps a window that is alone on screen square |
| Gaps | Turns the gaps between windows on or off |
| Save size, Load size | Remembers a window's width, and brings it back |

**System**

| Key | What it does |
|---|---|
| Previous, Play, Next | Control what is playing |
| Vol +, Vol −, Mute | Speaker. Mute is red while the speaker is muted |
| Mic | Mutes the microphone. Red while it is muted |

The System key on Home shows a small red symbol for each one that is muted.

**Settings**

| Key | What it does |
|---|---|
| Vol +, Vol −, Mute, Mic | As on System |
| Screen +, Screen − | Screen brightness |
| Deck +, Deck − | Brightness of the Stream Deck |
| Configure | Opens the config page |

## What it changes

- **OpenDeck**: setup adds pages whose names start with `OSK-` and selects `OSK-Home`. Your own pages
  are not edited. OpenDeck has to be closed for this, so it is closed and opened again.
- **Backups**: before every setup, update or removal, this deck's pages and pictures are copied to
  `~/.local/state/omarstreamkeys/backups/`.
- **Its own files**: settings and your own pages in `~/.config/omarstreamkeys/`, state in `~/.local/state/omarstreamkeys/`
  and pictures in `~/.cache/omarstreamkeys/`.

It makes no network requests and needs no administrator rights. The commands in `keys.toml` and `app.toml`
files run as you, so only use files from people you trust. The monitor runs inside your session
while the plugin is enabled, and only checks for changes while one of its pages is on the deck.

## Herdr add-on

[Herdr](https://github.com/herdrdev/herdr) runs coding agents side by side. This add-on gives each session a live key that
shows whether it needs you, and pages to start and arrange sessions.

### Setting it up

1. Install Herdr's desktop app, so that `herdr-app` is a command you can run.
2. On the config page, check that **Herdr** is switched on under Pages. There you also choose how sessions are sorted.
3. If there is no Herdr key on Home, click a key and pick **Herdr page**.
4. Choose **Update deck** (or **Set up deck** the first time).

To do without it, switch Herdr off under Pages and choose **Update deck**. Without Herdr installed, its pages are left out.

### The Herdr key on Home

Tap to open Herdr and its Sessions page. Hold to go straight to the agent that needs you most.

### On every Herdr page

The top row is the menu, and the page you are on is grey.

| Key | What it does |
|---|---|
| Herdr | Goes back to Home |
| Sessions, New, Panes | Open those pages |
| Waiting | Shows how many agents asked something or finished. Tap to go to the most urgent one |

### Sessions

One key per Herdr space. The colour shows its most urgent agent:

| Colour | Meaning |
|---|---|
| Amber | Asked you something |
| Green | Finished |
| Blue | Working |
| Dark | Idle |

A small cloud means it runs on another computer, `1/3` is the tab you are on, and a light outline means you
keep it at the top.

| Key | Tap | Hold |
|---|---|---|
| A session | Go there. Tap again for its next tab | Keep it at the top, or put it back |
| Page up, Page down | One page | First or last page |
| Sessions | – | Opens Sort |

**Sort** offers Urgent, A – Z, Computer and As in app (Herdr's own order). Unpin all puts back every session
you kept at the top.

### New

| Key | Tap | Hold |
|---|---|---|
| + Claude, + Grok, + Cursor, + Codex, + OpenCode, + Copilot | Start that agent in a new tab | Start it in a new space |
| + Shell | New tab with a shell | New space |
| + Space | New space | – |

Only agents you have installed are shown, five at most.

### Panes

These act on what is open in Herdr.

| Key | Tap | Hold |
|---|---|---|
| Split right, Split down | Split the pane | – |
| Zoom | Make the pane fill the tab, or put it back | – |
| Search | Search in the terminal | – |
| Palette | Herdr's command palette | – |
| Prev agent, Next agent | Step through agents | – |
| Next tab | Next tab | Previous tab |
| Close tab | A reminder to hold | Closes the tab on screen after 1.5 seconds. It turns red first; let go to keep the tab |

## Remove

1. On the config page, choose **Remove pages**. This deletes the `OSK-` pages and goes back to the page
   you had before.
2. Remove the plugin:

   ```bash
   omarchy plugin remove io.github.romills.omarstreamkeys
   ```

3. To delete its settings, your own pages, pictures and backups as well:

   ```bash
   rm -r ~/.config/omarstreamkeys ~/.local/state/omarstreamkeys ~/.cache/omarstreamkeys
   ```

## Development

```bash
omarchy plugin validate .
python3 -m unittest discover tests
```

`apps/` has the shipped pages, `keys.toml` the shared keys, and `deck/` the program that draws them.
Key labels are in English for now; the config page's text is in `i18n/`.

## Credits

OmarStreamKeys stands on [OpenDeck](https://github.com/nekename/OpenDeck) by nekename, [Omarchy](https://github.com/omacom/omarchy),
and [Material Design Icons](https://github.com/Templarian/MaterialDesign) by Pictogrammers.
The add-on is for [Herdr](https://github.com/herdrdev/herdr). It all began on top of [opendeck-mcp](https://github.com/kastro5/opendeck-mcp) by kastro5. Everyone it owes something to
is in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## License

[MIT](LICENSE). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for the icons and credits.
OmarStreamKeys is not affiliated with Elgato, OpenDeck, Herdr or the makers of the apps it opens.
