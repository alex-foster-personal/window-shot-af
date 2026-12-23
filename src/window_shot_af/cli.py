"""window-shot-af: capture and preflight from a shell, or serve the same two things over MCP."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from window_shot_af import capture as cap
from window_shot_af import config as cfg


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="window-shot-af", description="PNG screenshots of a macOS app window.")
    ap.add_argument("--config", type=Path,
                    help=f"TOML settings file (default: ${cfg.CONFIG_ENV} or {cfg.DEFAULT_PATH})")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("capture", help="save one app window as a PNG")
    c.add_argument("--app", required=True, help="bundle id, e.g. com.apple.TextEdit")
    c.add_argument("--out", type=Path, required=True, help="PNG file to write")
    c.add_argument("--host", default=cfg.LOCAL, help="host name from the config file (default: this Mac)")
    c.add_argument("--window", type=int, default=0, help="index into the app's windows (default: 0)")
    c.add_argument("--max-px", type=int, help="shrink so the long edge is at most this")
    p = sub.add_parser("preflight", help="check that capture can work; exit 1 if any host fails")
    p.add_argument("--host", action="append", help="repeatable (default: every configured host)")
    sub.add_parser("mcp", help="run the MCP server on stdin and stdout")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        config = cfg.load(args.config)
        if args.cmd == "mcp":
            from window_shot_af.server import create_server

            create_server(config).run("stdio")
            return 0
        if args.cmd == "preflight":
            hosts = args.host or config.hosts
            for host in hosts:
                config.destination(host)  # reject a mistyped name before any check runs
            findings = [cap.preflight(config, host) for host in hosts]
            for finding in findings:
                print(json.dumps(finding.as_dict()))
            return 0 if all(f.ok for f in findings) else 1
        shot = cap.capture(config, args.app, args.host, args.window, args.max_px)
        args.out.write_bytes(shot.png)
        print(f"[OK] {shot.host} {shot.app} window {shot.window} {shot.title!r} "
              f"{shot.width}x{shot.height} -> {args.out}")
        return 0
    except ValueError as exc:  # bad argument or config
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2
    except (cap.CaptureError, OSError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1
