"""The MCP tools, called through an in-memory client with fake capture and preflight."""

from __future__ import annotations

import asyncio
import base64
import json
from typing import Any

from helpers import png
from mcp.client.client import Client

from window_shot_af import __version__
from window_shot_af import capture as cap
from window_shot_af.config import Config
from window_shot_af.server import create_server


def _call(tool: str, args: dict[str, Any], **fakes: Any) -> Any:
    async def go() -> Any:
        async with Client(create_server(Config(), **fakes)) as client:
            return await client.call_tool(tool, args)

    return asyncio.run(go())


def test_screenshot_returns_an_image_and_metadata() -> None:
    image = png(320, 240)

    def fake(config: Config, app: str, host: str, window: int, max_px: int | None) -> cap.Shot:
        return cap.Shot(host, app, window, "Untitled", image, 320, 240)

    result = _call("screenshot", {"app": "com.example.notes"}, capture=fake)
    assert not result.is_error
    block = next(c for c in result.content if c.type == "image")
    assert block.mime_type == "image/png" and base64.b64decode(block.data) == image
    meta = json.loads(next(c for c in result.content if c.type == "text").text)
    assert (meta["host"], meta["title"], meta["width"]) == ("local", "Untitled", 320)


def test_failed_capture_carries_the_preflight_finding() -> None:
    def boom(*_: Any) -> cap.Shot:
        raise cap.CaptureError("hs not found")

    finding = cap.Finding("local", False, "hs-missing", "not found", "brew install --cask hammerspoon")
    result = _call("screenshot", {"app": "com.example.notes"}, capture=boom, preflight=lambda c, h: finding)
    assert result.is_error
    assert "hs not found" in result.content[0].text and "hs-missing" in result.content[0].text


def test_unknown_host_is_a_tool_error() -> None:
    result = _call("screenshot_preflight", {"host": "attic"})
    assert result.is_error and "attic" in result.content[0].text


def test_server_reports_the_package_version() -> None:
    async def go() -> str:
        async with Client(create_server(Config())) as client:
            return client.server_info.version

    assert asyncio.run(go()) == __version__
