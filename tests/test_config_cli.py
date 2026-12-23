from __future__ import annotations

from pathlib import Path

import pytest

from window_shot_af import cli
from window_shot_af import config as cfg

EXAMPLE = Path(__file__).parent.parent / "config.example.toml"


@pytest.fixture(autouse=True)
def _no_user_config(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv(cfg.CONFIG_ENV, raising=False)
    monkeypatch.setattr(cfg, "DEFAULT_PATH", tmp_path / "absent.toml")


def test_no_file_means_this_mac_only() -> None:
    assert cfg.load().hosts == ["local"]


def test_example_file_loads() -> None:
    assert cfg.load(EXAMPLE).destination("studio") == "user@studio.example.com"


def test_environment_variable_picks_the_file() -> None:
    assert "studio" in cfg.load(environ={cfg.CONFIG_ENV: str(EXAMPLE)}).hosts


@pytest.mark.parametrize("text", ['max_px = 10', 'max_px = true', 'hs_path = "hs"', 'surprise = 1',
                                  '[hosts]\nlocal = "example.com"', '[hosts]\na = "-oProxyCommand=x"',
                                  '[hosts]\na = "two words"', 'not toml ['])
def test_bad_files_are_refused(text: str, tmp_path: Path) -> None:
    path = tmp_path / "c.toml"
    path.write_text(text)
    with pytest.raises(cfg.ConfigError):
        cfg.load(path)


def test_a_named_file_must_exist(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["--config", str(tmp_path / "nope.toml"), "preflight"]) == 2
    assert "nope.toml" in capsys.readouterr().err


def test_cli_rejects_an_unknown_host(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["capture", "--app", "com.example.notes", "--host", "attic", "--out", str(tmp_path / "x")]) == 2
    assert "unknown host 'attic'" in capsys.readouterr().err
