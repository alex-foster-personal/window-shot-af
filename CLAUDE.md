# Notes for coding agents

- `src/window_shot_af/capture.py` holds the shell and Lua; `cli.py` and `server.py` are thin front ends over it; `config.py` reads the settings.
- Check: `uv run --locked pytest && uv run --locked ruff check src tests && uv run --locked mypy`.
- Anything placed into the shell or Lua text must be validated or generated first. Keep the bundle id, host and SSH destination checks, and add a test when you touch them.
- Local capture is the default. Never add a built-in remote host.
- Tests use stand-in `hs`, `pgrep` and `ssh`. Do not make them depend on a real Hammerspoon.
- Do not commit screenshots or a real `config.toml`.
