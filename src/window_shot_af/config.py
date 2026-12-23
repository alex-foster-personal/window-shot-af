"""Settings from a TOML file. With no file, only the Mac the tool runs on can be captured."""

from __future__ import annotations

import os
import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

CONFIG_ENV = "WINDOW_SHOT_AF_CONFIG"
DEFAULT_PATH = Path("~/.config/window-shot-af/config.toml")
LOCAL = "local"  # the built-in host: this Mac, no SSH
# The CLI inside the app bundle. It is there however Hammerspoon was installed into /Applications.
DEFAULT_HS_PATH = "/Applications/Hammerspoon.app/Contents/Frameworks/hs/hs"
DEFAULT_MAX_PX = 1600
MIN_MAX_PX, MAX_MAX_PX = 200, 4000
HOST_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,62}")
# [user@]hostname or an SSH config alias. A leading "-" would be read by ssh as an option.
SSH_DEST_RE = re.compile(r"(?:[A-Za-z0-9_][A-Za-z0-9._-]*@)?[A-Za-z0-9][A-Za-z0-9._-]*")


class ConfigError(ValueError):
    """The settings file is missing or wrong; the message says which part."""


@dataclass(frozen=True)
class Config:
    hs_path: str = DEFAULT_HS_PATH
    max_px: int = DEFAULT_MAX_PX
    remote_hosts: Mapping[str, str] = field(default_factory=dict)  # name -> SSH destination

    @property
    def hosts(self) -> list[str]:
        return [LOCAL, *self.remote_hosts]

    def destination(self, host: str) -> str | None:
        """The SSH destination for a host name, or None for this Mac."""
        if host == LOCAL:
            return None
        if host not in self.remote_hosts:
            raise ValueError(f"unknown host {host!r}; known: {', '.join(self.hosts)}")
        return self.remote_hosts[host]


def parse(data: Mapping[str, object]) -> Config:
    unknown = set(data) - {"hs_path", "max_px", "hosts"}
    if unknown:
        raise ConfigError(f"unknown setting(s): {', '.join(sorted(unknown))}")
    hs_path = data.get("hs_path", DEFAULT_HS_PATH)
    if not isinstance(hs_path, str) or not hs_path.startswith("/"):
        raise ConfigError(f"hs_path must be an absolute path, got {hs_path!r}")
    max_px = data.get("max_px", DEFAULT_MAX_PX)
    if type(max_px) is not int or not MIN_MAX_PX <= max_px <= MAX_MAX_PX:
        raise ConfigError(f"max_px must be a whole number {MIN_MAX_PX}..{MAX_MAX_PX}, got {max_px!r}")
    hosts = data.get("hosts", {})
    if not isinstance(hosts, Mapping):
        raise ConfigError("hosts must be a table of name = \"SSH destination\"")
    for name, dest in hosts.items():
        if name == LOCAL or not HOST_NAME_RE.fullmatch(name):
            raise ConfigError(f"bad host name {name!r} ({LOCAL!r} is reserved for this Mac)")
        if not isinstance(dest, str) or not SSH_DEST_RE.fullmatch(dest):
            raise ConfigError(f"host {name!r}: SSH destination must look like user@host or an alias, got {dest!r}")
    return Config(hs_path, max_px, dict(hosts))


def load(path: Path | None = None, environ: Mapping[str, str] | None = None) -> Config:
    """Read `path`, else $WINDOW_SHOT_AF_CONFIG, else the default file if there is one.

    A file that was asked for by path or variable must exist.
    """
    env = os.environ if environ is None else environ
    if path is None and env.get(CONFIG_ENV):
        path = Path(env[CONFIG_ENV])
    if path is None:
        path = DEFAULT_PATH.expanduser()
        if not path.exists():
            return Config()
    try:
        with path.expanduser().open("rb") as fh:
            return parse(tomllib.load(fh))
    except (OSError, tomllib.TOMLDecodeError, ConfigError) as exc:
        raise ConfigError(f"config {path}: {exc}") from exc
