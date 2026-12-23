"""Input checks and parsing, with the command runner replaced."""

from __future__ import annotations

import subprocess

import pytest
from helpers import png

from window_shot_af import capture as cap
from window_shot_af.config import Config

CONFIG = Config(remote_hosts={"studio": "user@studio.example.com"})


@pytest.fixture(autouse=True)
def _on_a_mac(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cap.sys, "platform", "darwin")


def _answer(monkeypatch: pytest.MonkeyPatch, code: int, out: bytes = b"", err: bytes = b"") -> None:
    monkeypatch.setattr(cap, "_run", lambda dest, script: subprocess.CompletedProcess([], code, out, err))


def _forbid_run(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cap, "_run", lambda *a: pytest.fail("bad input reached a shell"))


@pytest.mark.parametrize("app", ['com.example.x"; rm -rf ~', "com example", "com.example.x;id",
                                 "com.example.x\n", "", "x"])
def test_bad_bundle_id_never_reaches_a_shell(app: str, monkeypatch: pytest.MonkeyPatch) -> None:
    _forbid_run(monkeypatch)
    with pytest.raises(ValueError):
        cap.capture(CONFIG, app)


@pytest.mark.parametrize("kwargs", [{"host": "evil.example.com"}, {"window": -1}, {"window": True},
                                    {"window": "0"}, {"max_px": 10}, {"max_px": 100000}])
def test_bad_host_window_or_size_is_rejected(kwargs: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    _forbid_run(monkeypatch)
    with pytest.raises(ValueError):
        cap.capture(CONFIG, "com.example.notes", **kwargs)


def test_title_and_size_are_read(monkeypatch: pytest.MonkeyPatch) -> None:
    _answer(monkeypatch, 0, b"Untitled\n" + png(640, 400))
    shot = cap.capture(CONFIG, "com.example.notes")
    assert (shot.host, shot.title, shot.width, shot.height) == ("local", "Untitled", 640, 400)


def test_bytes_that_are_not_a_png_are_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    _answer(monkeypatch, 0, b"t\nnot a png")
    with pytest.raises(cap.CaptureError):
        cap.capture(CONFIG, "com.example.notes")


def test_local_capture_off_a_mac_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cap.sys, "platform", "linux")
    _forbid_run(monkeypatch)
    with pytest.raises(cap.CaptureError, match="needs macOS"):
        cap.capture(CONFIG, "com.example.notes")
    assert cap.preflight(CONFIG).reason == "not-macos"


def test_unreachable_remote_host(monkeypatch: pytest.MonkeyPatch) -> None:
    _answer(monkeypatch, 255, err=b"Could not resolve hostname studio.example.com")
    finding = cap.preflight(CONFIG, "studio")
    assert (finding.ok, finding.reason, finding.fix_cmd) == (False, "unreachable", None)
