"""Run the real shell scripts against a fake hs (and fake pgrep and ssh), including real sips."""

from __future__ import annotations

import os
import shlex
import sys
from pathlib import Path

import pytest
from helpers import png, script

from window_shot_af import capture as cap
from window_shot_af.config import Config

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="needs macOS sh, sips and pgrep")


def _fake_hs(tmp_path: Path, width: int, height: int, title: str = "Example Window") -> Config:
    """An hs that writes a PNG where the Lua says to, then prints a window title."""
    (tmp_path / "source.png").write_bytes(png(width, height))
    hs = script(tmp_path / "hs", f"""
out=$(printf %s "$4" | sed -n 's/.*saveToFile("\\([^"]*\\)").*/\\1/p')
cp "{tmp_path}/source.png" "$out"
printf %s "$out" > "{tmp_path}/out-path"
echo "{title}" """)
    return Config(hs_path=str(hs))


def test_small_window_is_not_enlarged_and_temp_folder_is_removed(tmp_path: Path) -> None:
    shot = cap.capture(_fake_hs(tmp_path, 300, 200), "com.example.notes")
    assert (shot.title, shot.width, shot.height) == ("Example Window", 300, 200)
    assert not Path((tmp_path / "out-path").read_text()).parent.exists()


def test_large_window_is_shrunk_to_max_px(tmp_path: Path) -> None:
    shot = cap.capture(_fake_hs(tmp_path, 900, 450), "com.example.notes", max_px=300)
    assert (shot.width, shot.height) == (300, 150)


def test_app_not_running_is_reported_without_a_preflight_hint(tmp_path: Path) -> None:
    hs = script(tmp_path / "hs", 'echo "NOAPP com.example.notes is not running"; exit 1')
    with pytest.raises(cap.CaptureError, match="NOAPP com.example.notes") as caught:
        cap.capture(Config(hs_path=str(hs)), "com.example.notes")
    assert "preflight" not in str(caught.value)


def test_remote_capture_survives_ssh_quoting(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Like ssh, the fake hands its last argument to a shell.
    script(tmp_path / "ssh", f'printf "%s\\n" "$@" > "{tmp_path}/ssh-args"\nfor last; do :; done\nexec sh -c "$last"')
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    local = _fake_hs(tmp_path, 300, 200)
    config = Config(hs_path=local.hs_path, remote_hosts={"studio": "user@studio.example.com"})
    shot = cap.capture(config, "com.example.notes", "studio")
    assert (shot.host, shot.width) == ("studio", 300)
    sent = (tmp_path / "ssh-args").read_text()
    assert "--\nuser@studio.example.com\n" in sent
    # The remote login shell must see the whole script as one argument to /bin/sh. The capture above
    # can succeed even without that, because the login shell would run the lines itself.
    words = shlex.split(sent.partition("user@studio.example.com\n")[2])
    assert words[:2] == ["/bin/sh", "-c"] and len(words) == 3


@pytest.mark.parametrize(("pgrep", "hs", "reason", "fix_has"), [
    (0, "echo true", "ok", None),
    (0, "echo false", "no-grant", "Privacy_ScreenCapture"),
    (0, "echo cannot reach message port; exit 1", "hs-ipc", "hs.ipc"),
    (1, "echo true", "hs-not-running", "open -a Hammerspoon"),
    (0, None, "hs-missing", "brew install --cask hammerspoon"),
])
def test_preflight_names_the_next_step(pgrep: int, hs: str | None, reason: str, fix_has: str | None,
                                       tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    script(tmp_path / "pgrep", f"exit {pgrep}")
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    if hs:
        script(tmp_path / "hs", hs)
    finding = cap.preflight(Config(hs_path=str(tmp_path / "hs")))
    assert (finding.ok, finding.reason) == (reason == "ok", reason)
    assert (finding.fix_cmd is None) if fix_has is None else (fix_has in (finding.fix_cmd or ""))
