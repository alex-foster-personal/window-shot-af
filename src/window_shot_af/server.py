"""MCP server with two tools, screenshot and screenshot_preflight. It speaks over stdin and stdout."""

from __future__ import annotations

import asyncio
import base64
import json
from collections.abc import Callable
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import CallToolResult, ImageContent, TextContent, ToolAnnotations

from window_shot_af import __version__
from window_shot_af import capture as cap
from window_shot_af.config import LOCAL, Config


def create_server(
    config: Config,
    capture: Callable[..., cap.Shot] = cap.capture,
    preflight: Callable[[Config, str], cap.Finding] = cap.preflight,
) -> MCPServer:
    server: MCPServer = MCPServer("window-shot-af", version=__version__, instructions=(
        "PNG screenshots of a running macOS app's window, chosen by bundle id. "
        "Call screenshot_preflight if a capture fails or a host is new to you."))
    # Hammerspoon does one thing at a time, so calls to one host take turns.
    locks: dict[str, asyncio.Lock] = {host: asyncio.Lock() for host in config.hosts}
    known = ", ".join(config.hosts)

    def _lock(host: str) -> asyncio.Lock:
        if host not in locks:
            raise ToolError(f"unknown host {host!r}; known: {known}")
        return locks[host]

    @server.tool(
        name="screenshot",
        description=("PNG of a running app's window on a Mac. app: bundle id, e.g. com.apple.TextEdit. "
                     f"host: one of {known}, default {LOCAL} (this Mac). "
                     "window: index into the app's windows, default 0. "
                     f"max_px: largest long edge, default {config.max_px}."),
        annotations=ToolAnnotations(read_only_hint=True, idempotent_hint=True, open_world_hint=False),
    )
    async def screenshot(app: str, host: str = LOCAL, window: int = 0, max_px: int | None = None) -> CallToolResult:
        async with _lock(host):
            try:
                shot = await asyncio.to_thread(capture, config, app, host, window, max_px)
            except ValueError as exc:
                raise ToolError(str(exc)) from exc
            except cap.CaptureError as exc:
                finding = await asyncio.to_thread(preflight, config, host)
                if finding.ok:
                    raise ToolError(str(exc)) from exc
                raise ToolError(f"{exc}\npreflight: {json.dumps(finding.as_dict())}") from exc
        meta = {"host": shot.host, "app": shot.app, "window": shot.window, "title": shot.title,
                "width": shot.width, "height": shot.height, "bytes": len(shot.png)}
        return CallToolResult(content=[
            ImageContent(type="image", data=base64.b64encode(shot.png).decode(), mime_type="image/png"),
            TextContent(type="text", text=json.dumps(meta)),
        ])

    @server.tool(
        name="screenshot_preflight",
        description=(f"Can screenshot work on this host? host: one of {known}, default {LOCAL}. Reports "
                     "Hammerspoon missing, not running or not answering, no Screen Recording permission, "
                     "or host unreachable, with a command a person can run to fix it."),
        annotations=ToolAnnotations(read_only_hint=True, idempotent_hint=True, open_world_hint=False),
    )
    async def screenshot_preflight(host: str = LOCAL) -> dict[str, Any]:
        async with _lock(host):
            finding = await asyncio.to_thread(preflight, config, host)
        return finding.as_dict()

    return server
