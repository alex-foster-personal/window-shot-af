"""Capture an app window as PNG bytes through Hammerspoon, on this Mac or over SSH.

Hammerspoon holds the Screen Recording permission and its ``hs`` command line tool asks the running
app to snapshot the window. A process started over SSH has no such permission of its own, so the same
route works locally and remotely. The window is found by bundle id, never by title, because any
terminal tab or document can carry an app's name in its title.
"""

from __future__ import annotations

import re
import secrets
import shlex
import struct
import subprocess
import sys
from dataclasses import dataclass

from window_shot_af.config import LOCAL, MAX_MAX_PX, MIN_MAX_PX, Config

HS_TIMEOUT_S = 8  # hs's own timeout (-t)
RUN_TIMEOUT_S = 60  # wall clock for the whole call; hs and ssh can hang
SSH_OPTS = ("-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
            "-o", "ServerAliveInterval=5", "-o", "ServerAliveCountMax=2")
BUNDLE_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9.-]{1,120}")
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
GRANT_PANE = "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture"
MARK = "WINDOWSHOT"  # prefixes the preflight's one status line
# Error words the Lua below raises; each already says what is wrong.
LUA_ERRORS = ("NOAPP", "NOWIN", "NOSNAP", "NOSAVE")


class CaptureError(RuntimeError):
    """The capture did not produce an image; the message says why."""


@dataclass(frozen=True)
class Finding:
    host: str
    ok: bool
    reason: str  # ok | not-macos | unreachable | check-failed | hs-missing | hs-not-running | hs-ipc | no-grant
    detail: str
    fix_cmd: str | None = None  # a command a person can run on that Mac, when one exists

    def as_dict(self) -> dict[str, object]:
        return {"host": self.host, "ok": self.ok, "reason": self.reason, "detail": self.detail, "fix_cmd": self.fix_cmd}


@dataclass(frozen=True)
class Shot:
    host: str
    app: str
    window: int
    title: str
    png: bytes
    width: int
    height: int


def png_size(data: bytes) -> tuple[int, int]:
    """Width and height from the PNG IHDR chunk; CaptureError if this is not a PNG."""
    if len(data) < 24 or not data.startswith(PNG_MAGIC) or data[12:16] != b"IHDR":
        raise CaptureError(f"got {len(data)} bytes that are not a PNG: {data[:80]!r}")
    width, height = struct.unpack(">II", data[16:24])
    return width, height


def _run(destination: str | None, script: str) -> subprocess.CompletedProcess[bytes]:
    """Run a POSIX sh script here (destination None) or on an SSH destination."""
    if destination is None:
        argv = ["/bin/sh", "-c", script]
    else:
        argv = ["ssh", *SSH_OPTS, "--", destination, f"/bin/sh -c {shlex.quote(script)}"]
    try:
        return subprocess.run(argv, capture_output=True, timeout=RUN_TIMEOUT_S, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired as exc:
        raise CaptureError(f"{destination or 'local'} command ran past {RUN_TIMEOUT_S} s and was killed") from exc
    except OSError as exc:
        raise CaptureError(f"could not start {argv[0]}: {exc}") from exc


def _preflight_script(hs_path: str) -> str:
    hs = shlex.quote(hs_path)
    return f"""
if [ ! -x {hs} ]; then echo "{MARK} hs-missing"; exit 0; fi
if ! pgrep -xq Hammerspoon; then echo "{MARK} hs-not-running"; exit 0; fi
s=$({hs} -t {HS_TIMEOUT_S} -c 'return tostring(hs.screenRecordingState())' 2>&1) ||
  {{ echo "{MARK} hs-ipc $s"; exit 0; }}
case "$s" in *true*) echo "{MARK} ok";; *) echo "{MARK} no-grant $s";; esac
"""


_ADD_IPC = ("(grep -q hs.ipc ~/.hammerspoon/init.lua 2>/dev/null || "
            "echo 'require(\"hs.ipc\")' >> ~/.hammerspoon/init.lua)")
_FIXES = {
    "hs-missing": ("Hammerspoon's hs tool was not found",
                   f"brew install --cask hammerspoon && mkdir -p ~/.hammerspoon && {_ADD_IPC} "
                   "&& open -a Hammerspoon"),
    "hs-not-running": ("Hammerspoon is installed but not running", "open -a Hammerspoon"),
    "hs-ipc": ("Hammerspoon runs but its hs tool gets no answer (does init.lua have require(\"hs.ipc\")?)",
               f"{_ADD_IPC} && osascript -e 'quit app \"Hammerspoon\"' && sleep 2 && open -a Hammerspoon"),
    "no-grant": ("Hammerspoon has no Screen Recording permission: switch it on in the pane that opens",
                 f"open '{GRANT_PANE}'"),
}


def preflight(config: Config, host: str = LOCAL) -> Finding:
    """Say whether a capture can work on this host and, if not, what a person has to do."""
    destination = config.destination(host)
    if destination is None and sys.platform != "darwin":
        return Finding(host, False, "not-macos", "local capture needs macOS")
    failed = "check-failed" if destination is None else "unreachable"
    try:
        proc = _run(destination, _preflight_script(config.hs_path))
    except CaptureError as exc:
        return Finding(host, False, failed, str(exc))
    line = next((ln for ln in proc.stdout.decode(errors="replace").splitlines() if ln.startswith(MARK)), "")
    if proc.returncode != 0 or not line:
        err = proc.stderr.decode(errors="replace").strip()[-300:]
        return Finding(host, False, failed, f"check exited {proc.returncode}: {err or '(no stderr)'}")
    reason, _, rest = line[len(MARK) + 1:].partition(" ")
    if reason == "ok":
        return Finding(host, True, "ok", "Hammerspoon is running with Screen Recording permission")
    detail, fix = _FIXES.get(reason, (f"unexpected preflight answer {line!r}", None))
    if reason == "hs-missing":
        detail = f"{detail} at {config.hs_path}"
    return Finding(host, False, reason, f"{detail}{': ' + rest if rest else ''}", fix)


def _lua(app: str, window: int, out: str) -> str:
    # app and window are validated by the caller and out is generated here: none of it is free text.
    return (
        f'local apps = hs.application.applicationsForBundleID("{app}") '
        f'if #apps == 0 then error("NOAPP {app} is not running") end '
        f'local wins = apps[1]:allWindows() '
        f'local w = wins[{window + 1}] '
        f'if not w then error("NOWIN {app} has " .. #wins .. " window(s), index {window} asked") end '
        f'local img = w:snapshot() '
        f'if not img then error("NOSNAP window snapshot returned nil (minimised, or on another Space)") end '
        f'if not img:saveToFile("{out}") then error("NOSAVE could not write {out}") end '
        f'return w:title()'
    )


def _capture_script(hs_path: str, app: str, window: int, max_px: int, folder: str) -> str:
    """Snapshot into a private temp folder, shrink if too big, print the title line then the PNG."""
    out = f"{folder}/shot.png"
    lua = _lua(app, window, out)
    # sips -Z also enlarges small images, so it only runs when the long edge is over max_px.
    return f"""
mkdir -m 700 {folder} || exit 3
trap 'rm -rf {folder}' EXIT
title=$({shlex.quote(hs_path)} -t {HS_TIMEOUT_S} -c {shlex.quote(lua)} 2>&1) ||
  {{ printf '%s\\n' "$title" >&2; exit 4; }}
edge=$(/usr/bin/sips -g pixelWidth -g pixelHeight {out} 2>/dev/null |
  awk '/pixel(Width|Height):/ {{ if ($2 + 0 > m) m = $2 + 0 }} END {{ print m + 0 }}')
if [ "$edge" -gt {max_px} ]; then
  /usr/bin/sips -Z {max_px} {out} >/dev/null 2>&1 || {{ echo "sips could not resize the image" >&2; exit 5; }}
fi
printf '%s\\n' "$(printf %s "$title" | tr -d '\\n' | head -c 200)"
cat {out}
"""


def capture(config: Config, app: str, host: str = LOCAL, window: int = 0, max_px: int | None = None) -> Shot:
    """Return one window of a running app. ValueError for bad input, CaptureError if no image results."""
    destination = config.destination(host)
    if not BUNDLE_ID_RE.fullmatch(app):
        raise ValueError(f"app must be a bundle id such as com.apple.TextEdit, got {app!r}")
    if type(window) is not int or window < 0:
        raise ValueError(f"window must be a whole number >= 0, got {window!r}")
    max_px = config.max_px if max_px is None else max_px
    if type(max_px) is not int or not MIN_MAX_PX <= max_px <= MAX_MAX_PX:
        raise ValueError(f"max_px must be {MIN_MAX_PX}..{MAX_MAX_PX}, got {max_px!r}")
    if destination is None and sys.platform != "darwin":
        raise CaptureError("local capture needs macOS; name a remote Mac in the config file and pass its host name")
    folder = f"/tmp/window-shot-af-{secrets.token_hex(8)}"  # hex only: safe unquoted in shell and Lua
    proc = _run(destination, _capture_script(config.hs_path, app, window, max_px, folder))
    if proc.returncode != 0:
        err = proc.stderr.decode(errors="replace").strip()[-500:]
        hint = "" if any(word in err for word in LUA_ERRORS) else f"; run preflight for {host}"
        raise CaptureError(f"capture {app} on {host} failed (exit {proc.returncode}): {err or '(no stderr)'}{hint}")
    title, _, png = proc.stdout.partition(b"\n")
    width, height = png_size(png)
    return Shot(host, app, window, title.decode(errors="replace"), png, width, height)
