# OmarStreamKeys

Live [Stream Deck](https://www.elgato.com/stream-deck) pages for [Omarchy](https://omarchy.org/),
through [OpenDeck](https://github.com/nekename/OpenDeck). Keys for your apps, windows and sound, and
one key per [Herdr](https://github.com/herdrdev/herdr) agent session that shows who needs you.

Every page is a text file, and live keys come from a script beside it, so you can change all of it or
[add pages for your own apps](docs/APPS.md).

![The config page](preview.png)

## What you need

- Omarchy with its shell plugins
- A Stream Deck with 15 keys (3 rows of 5). Other sizes are not supported yet.
- OpenDeck, opened at least once with the deck connected. Tested with 2.14.3 from the system
  packages; the Flatpak version is not supported.
- `python-pillow`, which draws the keys: `omarchy pkg add python-pillow`
- Herdr's desktop app, optional. Without it the session pages are left out.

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
- **Pages**: switch each app's pages on or off, choose how its live keys are sorted, and press
  **Customise** to get your own copy of its files to edit.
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
| Light outline | A session kept at the top, or the option in use |
| Red | Muted, or about to close something |
| Faded | Nothing to do right now |

Sessions are amber when an agent asked you something, green when it finished, blue while it works
and dark when idle.

| Key | Tap | Hold |
|---|---|---|
| Session | Go there; again for its next tab | Keep it at the top, or put it back |
| Sessions (while on that page) | – | Sorting |
| Page up / Page down | One page | First / last page |
| Herdr | Open Herdr and its sessions | Go to the agent that needs you most |
| + agent, + Shell | New tab | New space |
| Claude Code, Grok Build | Open | Continue the last session |
| Next tab | Next | Previous |
| Close tab | A reminder | Closes the tab on screen after 1.5 seconds |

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
[Herdr](https://github.com/herdrdev/herdr) and [Material Design Icons](https://github.com/Templarian/MaterialDesign) by Pictogrammers.
It began on top of [opendeck-mcp](https://github.com/kastro5/opendeck-mcp) by kastro5. Everyone it owes something to
is in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## License

[MIT](LICENSE). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for the icons and credits.
OmarStreamKeys is not affiliated with Elgato, OpenDeck, Herdr or the makers of the apps it opens.
