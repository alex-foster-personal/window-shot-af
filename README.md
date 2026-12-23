# window-shot-af

A command line tool and MCP server that save a PNG of one macOS app window, chosen by the app's bundle id. It is for people who build or test Mac apps and want a coding agent (or a script) to see what a window looks like, on this Mac or on another one reachable by SSH.

Started Tue 20 Oct 2026 as a private tool. This public copy was cleaned up and published, with a fresh history, on Wed 23 Dec 2026.

![Using a stand-in for Hammerspoon and a drawing of a made-up recipe app, the tool checks it is ready, saves that app's window as a picture, and shows what a coding agent would see.](docs/demo.svg)

## Requirements

On each Mac you want to capture:

- macOS
- [Hammerspoon](https://www.hammerspoon.org/), running, with its command line support loaded and Screen Recording permission

On the machine that runs the tool:

- Python 3.11 or newer and [uv](https://docs.astral.sh/uv/)
- For other Macs only: SSH with key based login

## Install

Set up Hammerspoon once on each Mac to be captured:

```sh
brew install --cask hammerspoon
mkdir -p ~/.hammerspoon
echo 'require("hs.ipc")' >> ~/.hammerspoon/init.lua
open -a Hammerspoon      # if it was already running, choose Reload Config from its menu
```

Then switch Hammerspoon on under System Settings, Privacy & Security, Screen Recording (newer macOS calls it Screen & System Audio Recording), and restart Hammerspoon.

Get the tool:

```sh
git clone https://github.com/alex-foster-personal/window-shot-af
cd window-shot-af
uv sync --no-dev
.venv/bin/window-shot-af preflight
```

A working setup prints:

```json
{"host": "local", "ok": true, "reason": "ok", "detail": "Hammerspoon is running with Screen Recording permission", "fix_cmd": null}
```

Otherwise `reason` says what is wrong. Where there is a command that can fix it, `fix_cmd` holds it (if not, it is `null`). The tool never runs `fix_cmd` itself.

## Use

### Command line

Find an app's bundle id, open a window in that app, then capture it:

```sh
osascript -e 'id of app "TextEdit"'        # com.apple.TextEdit
.venv/bin/window-shot-af capture --app com.apple.TextEdit --out textedit.png
.venv/bin/window-shot-af capture --app com.apple.TextEdit --window 1 --max-px 800 --out second.png
```

| option | meaning |
|:--|:--|
| `--app` | bundle id (required) |
| `--out` | PNG file to write (required) |
| `--window` | index into the app's windows, default 0 |
| `--max-px` | shrink so the long edge is at most this, 200 to 4000, default 1600. Smaller windows are not enlarged |
| `--host` | a host name from the config file, default `local` |

Exit codes: 0 success, 1 capture or preflight failed, 2 bad argument or config.

### MCP server

The server speaks over stdin and stdout, so your MCP client starts it. With Claude Code, from the clone:

```sh
claude mcp add window-shot-af -- "$PWD/.venv/bin/window-shot-af" mcp
```

For clients configured with JSON:

```json
{"mcpServers": {"window-shot-af": {"command": "/path/to/window-shot-af/.venv/bin/window-shot-af", "args": ["mcp"]}}}
```

| tool | input | returns |
|:--|:--|:--|
| `screenshot` | `app`, and optionally `host`, `window`, `max_px` | a PNG image and JSON with host, app, window, title, width, height, bytes |
| `screenshot_preflight` | optionally `host` | `host`, `ok`, `reason`, `detail`, `fix_cmd` |

### Settings and other Macs

No config file is needed to capture the Mac the tool runs on, and no other host is contacted unless you list it. To change settings or add Macs:

```sh
mkdir -p ~/.config/window-shot-af
cp config.example.toml ~/.config/window-shot-af/config.toml
```

Edit the copy (the host in the example is made up), then:

```sh
.venv/bin/window-shot-af preflight                 # checks this Mac and every listed host
.venv/bin/window-shot-af capture --host studio --app com.apple.TextEdit --out studio.png
```

To use a file elsewhere, pass `--config path.toml` before the subcommand or set `WINDOW_SHOT_AF_CONFIG`.

For a remote Mac, log in over SSH as the same user who is logged in at its desktop, and connect once by hand first so its host key is accepted.

## How it works

One `/bin/sh` script runs per capture, locally or through SSH. It asks Hammerspoon (`hs -c`) to find the app by bundle id and snapshot the window into a new private folder under `/tmp`, shrinks the image with `sips` if it is larger than `max_px`, writes the PNG to stdout and removes the folder.

Hammerspoon is used because it holds the Screen Recording permission itself, so a capture started over SSH works without granting that permission to sshd. Windows are picked by bundle id because titles are unreliable: a terminal tab can carry any app's name.

`hs` has an 8 second timeout and the whole call is stopped after 60 seconds. The MCP server runs one capture at a time per host.

## Test

```sh
uv run --locked pytest
uv run --locked ruff check src tests
uv run --locked mypy
```

The tests need no Hammerspoon and no second Mac: they run the real shell scripts against stand-in `hs`, `pgrep` and `ssh` programs. The tests that run those scripts need macOS and are skipped elsewhere.

## Uninstall

Delete the clone, delete `~/.config/window-shot-af` if you made it, and remove the server from your MCP client (`claude mcp remove window-shot-af`). If you installed Hammerspoon only for this: `brew uninstall --cask hammerspoon`, and remove the `require("hs.ipc")` line.

## Known gaps

- There is no list of allowed apps. Anything that can call the tool can capture any running app's window, including private ones.
- Window indexes follow the order Hammerspoon reports, which can change as windows are focused or opened.
- Minimised windows and windows on another Space may fail to capture.
- The tests cover a second Mac only with a stand-in `ssh`, not a real remote Mac.
- Live capture has been tried only on the local Mac, on Apple silicon.
- Every Mac must have `hs` at the same `hs_path`.
- A call stopped by the 60 second limit can leave its temporary folder in `/tmp`.
- Capture errors from Hammerspoon include a fragment of the Lua source before the message.
- The MCP server has no network transport, only stdin and stdout.

## Licence

Apache-2.0, see [LICENSE](LICENSE). Copyright 2026 Alex Foster.
