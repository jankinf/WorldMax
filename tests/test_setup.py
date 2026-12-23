import os
import sys
from unittest.mock import patch

import pytest

from worldmax.app import doctor, setup
from worldmax.cli import main
from worldmax.web import launch


def test_setup_is_idempotent_and_private(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(setup, "ROOT", tmp_path)
    monkeypatch.setattr(setup, "CHROMIUM", None)
    monkeypatch.setattr(setup.Settings, "load", lambda: setup.Settings())
    (tmp_path / ".env.example").write_text("WORLDMAX_API_KEY=\n")
    target = tmp_path / ".env"
    with patch.object(setup.subprocess, "call", return_value=0) as install:
        assert main(["setup"]) == 0
        install.assert_called_once_with([sys.executable, "-m", "playwright", "install", "chromium"])
        assert target.read_text() == "WORLDMAX_API_KEY=\n"
        if os.name == "posix":
            assert target.stat().st_mode & 0o777 == 0o600
        target.write_text("WORLDMAX_API_KEY=secret-value\n")
        assert main(["setup", "--skip-browser"]) == 0
        assert install.call_count == 1
        assert target.read_text() == "WORLDMAX_API_KEY=secret-value\n"
        assert "secret-value" not in capsys.readouterr().out


def test_workspace_files(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(launch, "ROOT", tmp_path)
    web = tmp_path / "web"
    (web / "src").mkdir(parents=True)
    (web / "src/catalog.json").write_text("{}")
    assert not doctor.workspace_ready(tmp_path)
    monkeypatch.setattr(launch.shutil, "which", lambda name: None)
    with pytest.raises(SystemExit) as error:
        main(["web"])
    assert "npm --prefix web ci && npm --prefix web run build" in str(error.value)
    (web / "dist/assets").mkdir(parents=True)
    (web / "dist/index.html").write_text('<script src="/assets/app.js"></script>')
    assert not doctor.workspace_ready(tmp_path)
    (web / "dist/assets/app.js").write_text("export {};")
    assert doctor.workspace_ready(tmp_path)

    launch.prepare_ui(tmp_path)  # A complete release does not require npm.


def test_auto_build_once_and_refresh(tmp_path, monkeypatch):
    web = tmp_path / "web"

    (web / "src").mkdir(parents=True)
    (web / "src/catalog.json").write_text("{}")
    (web / "package-lock.json").write_text("{}")
    calls = []

    def build(command, **options):
        calls.append(command[1])
        if command[1] == "ci":
            (web / "node_modules/vite").mkdir(parents=True)
            (web / "node_modules/.package-lock.json").write_text("{}")
        else:
            (web / "dist/assets").mkdir(parents=True, exist_ok=True)
            (web / "dist/index.html").write_text('<script src="/assets/app.js"></script>')
            (web / "dist/assets/app.js").write_text("export {};")

    monkeypatch.setattr(launch.shutil, "which", lambda name: name)
    monkeypatch.setattr(launch.subprocess, "run", build)
    launch.prepare_ui(tmp_path)
    launch.prepare_ui(tmp_path)
    assert calls == ["ci", "run"]
    source = web / "src/catalog.json"
    os.utime(source, None)
    launch.prepare_ui(tmp_path)
    assert calls == ["ci", "run"]
    source.write_text('{"changed":true}')
    os.utime(source, (1, 1))
    launch.prepare_ui(tmp_path)
    assert calls == ["ci", "run", "run"]

    source.unlink()
    source.write_text("{}")
    (web / "src/extra.ts").write_text("export {}")
    launch.prepare_ui(tmp_path)
    (web / "src/extra.ts").unlink()
    launch.prepare_ui(tmp_path)
    assert calls == ["ci", "run", "run", "run", "run"]
