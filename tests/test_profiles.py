"""Profiles: multiple gateways, coding agents and video services with per-job pinning."""
import io
import json
import os
import sys
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pytest

from worldmax.app import pipeline
from worldmax.core import profiles as profiles_mod
from worldmax.core.config import ConfigError, Settings
from worldmax.core.profiles import (apply_profiles, load_profiles, public_profiles, save_profiles)
from worldmax.core.settings_io import public_settings

SHARED = "https://shared.invalid/v1"
OTHER = "https://video.invalid/v1"


def document():
    return {
        "gateways": [
            {"name": "内部统一网关", "base_url": SHARED, "api_key": "shared-key",
             "text_model": "text-a", "image_model": "image-a"},
            {"name": "外部视频网关", "base_url": OTHER, "api_key": "other-key"},
        ],
        "agents": [
            {"name": "Codex 内部", "backend": "codex", "auth": "api", "gateway_id": "", "model": "coder-a"},
            {"name": "Claude 主力", "backend": "claude", "auth": "subscription"},
            {"name": "Copilot 外部", "backend": "copilot", "auth": "api",
             "gateway_id": "gw_video", "model": "coder-b"},
        ],
        "videos": [
            {"name": "云端视频 A", "backend": "api", "gateway_id": "", "model": "video-a",
             "resolution": "720p", "reference": "reference"},
            {"name": "云端视频 B", "backend": "api", "gateway_id": "gw_video", "model": "video-b",
             "reference": "keyframes"},
            {"name": "H3-u421", "backend": "h3", "h3_base_url": "http://127.0.0.1:30053",
             "h3_model": "/models/MiniMax-H3", "h3_steps": 30, "h3_media": "inline"},
            {"name": "本地 H3", "backend": "local", "model_root": "models/local-h3",
             "text_device": "cuda:2", "generation_device": "cuda:1", "keep_steps": 0, "seed": 7},
        ],
        "defaults": {"gateway_id": "gw_shared", "agent_id": "ag_codex", "video_id": "vd_h3"},
    }


def with_ids():
    """Assign predictable ids so tests can select profiles."""
    doc = document()
    ids = {"gateways": ["gw_shared", "gw_video"], "agents": ["ag_codex", "ag_claude", "ag_copilot"],
           "videos": ["vd_api", "vd_video", "vd_h3", "vd_local"]}
    for section, names in ids.items():
        for item, name in zip(doc[section], names, strict=True):
            item["id"] = name
    return doc


def save(root: Path) -> dict:
    return save_profiles(root, with_ids())


def test_profiles_are_public_without_secrets_and_keep_them_on_update():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        assert public_profiles(root)["gateways"] == []
        saved = save(root)
        assert saved["defaults"] == {"gateway_id": "gw_shared", "agent_id": "ag_codex", "video_id": "vd_h3"}
        public = public_profiles(root)
        text = json.dumps(public)
        assert "shared-key" not in text and "other-key" not in text
        assert [row["has_api_key"] for row in public["gateways"]] == [True, True]
        assert public["videos"][2]["h3_steps"] == 30
        path = root / "profiles.json"
        assert path.stat().st_mode & 0o777 == 0o600
        assert "shared-key" in path.read_text(encoding="utf-8")

        edited = with_ids()
        edited["gateways"][0]["api_key"] = ""
        edited["gateways"][0]["name"] = "改名网关"
        save_profiles(root, edited)
        reloaded = load_profiles(root)
        assert reloaded["gateways"][0]["api_key"] == "shared-key"
        assert reloaded["gateways"][0]["name"] == "改名网关"

        edited["gateways"][0]["api_key"] = "rotated-key"
        save_profiles(root, edited)
        assert load_profiles(root)["gateways"][0]["api_key"] == "rotated-key"

        edited["gateways"][0]["api_key"] = ""
        edited["gateways"].pop(1)
        with pytest.raises(ValueError, match="missing gateway"):
            save_profiles(root, edited)
        assert len(load_profiles(root)["gateways"]) == 2


def test_new_profiles_get_generated_ids():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        doc = save_profiles(root, {
            "gateways": [{"name": "g", "base_url": SHARED}],
            "agents": [{"name": "a"}],
            "videos": [{"name": "v"}],
        })
        assert doc["gateways"][0]["id"].startswith("gw_")
        assert doc["agents"][0]["id"].startswith("ag_")
        assert doc["videos"][0]["id"].startswith("vd_")
        assert doc["agents"][0]["auth"] == "api" and doc["videos"][0]["backend"] == "api"
        h3 = save_profiles(root, {"videos": [{"name": "h3", "backend": "h3"}]})
        assert h3["videos"][0]["h3_base_url"] == "http://127.0.0.1:30053"
        assert h3["defaults"] == {"gateway_id": "", "agent_id": "", "video_id": ""}


def test_invalid_profiles_are_rejected_without_writing():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        save(root)
        original = (root / "profiles.json").read_bytes()
        cases = [
            ({"gateways": [{"name": "", "base_url": SHARED}]}, "needs a name"),
            ({"gateways": [{"name": "g", "base_url": "ftp://x"}]}, "http"),
            ({"gateways": [{"name": "g", "base_url": ""}]}, "required"),
            ({"agents": [{"name": "a", "backend": "nope"}]}, "backend must be one of"),
            ({"agents": [{"name": "a", "auth": "nope"}]}, "auth must be one of"),
            ({"agents": [{"name": "a", "gateway_id": "gw_missing"}]}, "missing gateway"),
            ({"videos": [{"name": "v", "backend": "nope"}]}, "video backend must be one of"),
            ({"videos": [{"name": "v", "reference": "nope"}]}, "reference must be one of"),
            ({"videos": [{"name": "v", "backend": "h3", "h3_base_url": "nope"}]}, "http"),
            ({"videos": [{"name": "v", "h3_steps": "many"}]}, "integer"),
            ({"defaults": {"video_id": "vd_missing"}}, "missing video"),
            ([], "JSON object"),
        ]
        for changes, message in cases:
            with pytest.raises(ValueError, match=message):
                save_profiles(root, changes)
            assert (root / "profiles.json").read_bytes() == original


def test_apply_profiles_maps_gateway_agent_and_video():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        saved = save(root)
        base = apply_profiles(Settings(), saved, root=root)
        assert base.base_url == SHARED and base.api_key == "shared-key"
        assert (base.text_model, base.image_model) == ("text-a", "image-a")
        assert base.coder_backend == "codex" and base.coder_auth == "api"
        assert base.coder_model == "coder-a"
        assert base.coder_endpoint == (SHARED, "shared-key")
        assert base.video_backend == "h3"
        assert base.h3_model == "/models/MiniMax-H3" and base.h3_steps == 30

        # An agent on a separate gateway gets that gateway's URL and key.
        copilot = apply_profiles(base, saved, agent_id="ag_copilot", root=root)
        assert copilot.coder_backend == "copilot" and copilot.coder_model == "coder-b"
        assert copilot.coder_endpoint == (OTHER, "other-key")

        # Subscription agents ignore the gateway entirely.
        claude = apply_profiles(base, saved, agent_id="ag_claude", root=root)
        assert (claude.coder_backend, claude.coder_auth) == ("claude", "subscription")
        assert claude.coder_model == ""
        with pytest.raises(ConfigError):
            _ = claude.coder_endpoint

        # A video service on the shared or a separate gateway.
        shared_video = apply_profiles(base, saved, video_id="vd_api", root=root)
        assert shared_video.video_backend == "api" and shared_video.video_model == "video-a"
        assert shared_video.video_resolution == "720p" and shared_video.video_reference == "reference"
        assert shared_video.video_endpoint == (SHARED, "shared-key")
        separate = apply_profiles(base, saved, video_id="vd_video", root=root)
        assert separate.video_reference == "keyframes"
        assert separate.video_endpoint == (OTHER, "other-key")

        local = apply_profiles(base, saved, video_id="vd_local", root=root)
        assert local.video_backend == "local"
        assert local.model_root == root / "models/local-h3"
        assert (local.text_device, local.generation_device) == ("cuda:2", "cuda:1")
        assert local.keep_steps == 0 and local.seed == 7

        chosen = apply_profiles(base, saved, gateway_id="gw_video", video_id="vd_api", root=root)
        assert chosen.base_url == OTHER and chosen.api_key == "other-key"
        # a pinned service that disappeared must not fall back to another provider
        for key in ("gateway_id", "agent_id", "video_id"):
            with pytest.raises(ConfigError, match="does not exist"):
                apply_profiles(base, saved, **{key: "gone"}, root=root)
        assert "other-key" not in repr(base)


@patch.dict(os.environ, {}, clear=True)
def test_settings_load_uses_profile_defaults_and_env_wins():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        assert Settings.load(root).base_url == ""
        saved = save(root)
        loaded = Settings.load(root)
        assert loaded.base_url == SHARED and loaded.api_key == "shared-key"
        assert loaded.coder_backend == "codex" and loaded.coder_model == "coder-a"
        assert loaded.video_backend == "h3" and loaded.h3_model == "/models/MiniMax-H3"
        os.environ.update(WORLDMAX_BASE_URL=OTHER, WORLDMAX_VIDEO_BACKEND="api",
                          WORLDMAX_CODER_BACKEND="claude", WORLDMAX_CODER_AUTH="subscription",
                          WORLDMAX_H3_STEPS="12")
        loaded = Settings.load(root)
        assert (loaded.base_url, loaded.video_backend) == (OTHER, "api")
        assert (loaded.coder_backend, loaded.coder_auth) == ("claude", "subscription")
        assert loaded.h3_steps == 12
        assert saved["defaults"]["video_id"] == "vd_h3"


def test_job_selection_pins_services_over_changing_defaults():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        saved = save(root)
        settings = apply_profiles(Settings(), saved, root=root)
        job = {"video_id": "vd_api", "agent_id": "ag_claude"}

        with patch.object(pipeline, "load_profiles", lambda: load_profiles(root)):
            effective, params = pipeline.resolve_run(settings, job, None)
            assert effective.video_backend == "api" and params["video_backend"] == "api"
            assert effective.video_model == "video-a"
            assert effective.coder_backend == "claude" and effective.coder_auth == "subscription"
            # dry-run style CLI overrides still win for this invocation only
            override, _ = pipeline.resolve_run(settings, job, None, coder_backend="codex", coder_auth="api")
            assert (override.coder_backend, override.coder_auth) == ("codex", "api")

            # a legacy job without pinned ids follows the current default
            legacy, legacy_params = pipeline.resolve_run(settings, None, None)
            assert legacy_params["video_backend"] == "h3"

            # A pinned video service defines the backend even when another backend is passed.
            forced, forced_params = pipeline.resolve_run(settings, job, {"video_backend": "local"})
            assert forced.video_backend == "api" and forced_params["video_backend"] == "api"
            # An agent on another gateway carries that gateway's endpoint.
            own, _ = pipeline.resolve_run(settings, {"agent_id": "ag_copilot"}, None)
            assert own.coder_endpoint == (OTHER, "other-key") and own.coder_model == "coder-b"
            with pytest.raises(ConfigError, match="does not exist"):
                pipeline.resolve_run(settings, {"video_id": "vd_gone"}, None)

        changed = with_ids()
        changed["defaults"].update(video_id="vd_video", agent_id="ag_copilot")
        save_profiles(root, changed)
        with patch.object(pipeline, "load_profiles", lambda: load_profiles(root)):
            again, _ = pipeline.resolve_run(Settings(), job, None)
            assert again.video_backend == "api" and again.video_model == "video-a"
            assert again.coder_backend == "claude"
            moved, _ = pipeline.resolve_run(apply_profiles(Settings(), load_profiles(root)), None, None)
            assert moved.video_backend == "api" and moved.video_model == "video-b"


@patch.dict(os.environ, {}, clear=True)
def test_public_settings_expose_profiles_but_not_keys():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        save(root)
        public = public_settings(root)
        assert public["video_backend"] == "h3"
        assert public["default_coder_backend"] == "codex"
        text = json.dumps(public)
        assert "shared-key" not in text and "other-key" not in text
        assert public["profiles"]["defaults"]["video_id"] == "vd_h3"
        assert [row["name"] for row in public["profiles"]["videos"]] == ["云端视频 A", "云端视频 B", "H3-u421", "本地 H3"]


@patch.dict(os.environ, {}, clear=True)
def test_public_backend_falls_back_to_dotenv(tmp_path):
    (tmp_path / ".env").write_text("WORLDMAX_VIDEO_BACKEND=local\n")
    assert public_settings(tmp_path)["video_backend"] == "local"
    save_profiles(tmp_path, {"agents": [{"name": "agent"}]})
    assert public_settings(tmp_path)["video_backend"] == "local"
    save(tmp_path)
    assert public_settings(tmp_path)["video_backend"] == "h3"
    os.environ["WORLDMAX_VIDEO_BACKEND"] = "api"
    assert public_settings(tmp_path)["video_backend"] == "api"


@patch.dict(os.environ, {}, clear=True)
def test_run_keeps_environment_over_selected_profiles(tmp_path, monkeypatch):
    save(tmp_path)
    monkeypatch.setattr(profiles_mod, "ROOT", tmp_path)
    os.environ.update(WORLDMAX_TEXT_MODEL="env-text", WORLDMAX_H3_STEPS="12",
                      WORLDMAX_CODER_BACKEND="copilot", WORLDMAX_VIDEO_BACKEND="api")
    settings = Settings.load(tmp_path)
    for stored in ({"agent_id": "ag_codex"}, {"video_id": "vd_h3", "gateway_id": "gw_video"}):
        effective, params = pipeline.resolve_run(settings, stored, None)
        assert (effective.text_model, effective.h3_steps, effective.coder_backend) == ("env-text", 12, "copilot")
        assert effective.video_backend == params["video_backend"] == "api"


@patch.dict(os.environ, {}, clear=True)
def test_create_and_resume_keep_original_services(tmp_path, monkeypatch):
    original = save(tmp_path)["defaults"]
    monkeypatch.setattr(profiles_mod, "ROOT", tmp_path)
    monkeypatch.setattr("worldmax.core.config.ROOT", tmp_path)
    monkeypatch.setattr(pipeline, "preflight", lambda *args, **kwargs: [])
    with redirect_stdout(io.StringIO()) as out:
        pipeline.main(["generate", "demo", "--create-only", "--outputs", str(tmp_path)])
    job = pipeline.Job.open(json.loads(out.getvalue())["job"])
    assert original.items() <= job.params.items()
    changed = with_ids()
    changed["defaults"].update(gateway_id="gw_video", agent_id="ag_claude", video_id="vd_api")
    save_profiles(tmp_path, changed)
    with patch.object(pipeline, "_execute") as execute:
        pipeline.main(["resume", str(job.root), "--gateway-id", "gw_video", "--agent-id", "ag_claude",
                       "--video-id", "vd_api", "--shots-limit", "1"])
        active = execute.call_args.args[1]
        assert (active.base_url, active.coder_backend, active.video_backend) == (OTHER, "claude", "api")
        assert original.items() <= job.params.items()
        assert job.params["video_backend"] == "h3" and job.params["shots_limit"] == 1
        pipeline.main(["resume", str(job.root)])
        active = execute.call_args.args[1]
        assert (active.base_url, active.coder_backend, active.h3_steps) == (SHARED, "codex", 30)
        assert active.video_backend == "h3"


@patch.dict(os.environ, {}, clear=True)
def test_legacy_resume_does_not_adopt_temporary_video_service(tmp_path, monkeypatch):
    save(tmp_path)
    monkeypatch.setattr(profiles_mod, "ROOT", tmp_path)
    job = pipeline.Job.create("legacy", outputs=tmp_path, params={"video_backend": "local"})
    with patch.object(pipeline, "preflight", return_value=[]), patch.object(pipeline, "_execute") as execute:
        pipeline.run(job=job, settings=Settings.load(tmp_path), params={"video_id": "vd_h3"})
        assert execute.call_args.args[1].video_backend == "h3"
        assert job.params["video_backend"] == "local"
        assert not any(key in job.params for key in ("gateway_id", "agent_id", "video_id"))
        pipeline.run(job=job, settings=Settings.load(tmp_path))
        assert execute.call_args.args[1].video_backend == "local"


def test_malformed_profiles_are_rejected_on_an_empty_root():
    cases = [
        ({"gateways": [{"name": "g", "base_url": "http://"}]}, "http://"),
        ({"gateways": [{"name": "g", "base_url": "https://"}]}, "http://"),
        ({"gateways": [{"name": "g", "base_url": SHARED, "api_key": True}]}, "api_key must be text"),
        ({"gateways": [{"id": "gw_same", "name": "g", "base_url": SHARED},
                       {"id": "gw_same", "name": "g", "base_url": SHARED}]}, "duplicate id"),
        ({"gateways": [{"id": "bad id!", "name": "g", "base_url": SHARED}]}, "invalid or duplicate id"),
        ({"gateways": ["not an object"]}, "must be an object"),
        ({"agents": {"name": "a"}}, "must be a list"),
        ({"gateways": [{"name": f"g{i}", "base_url": SHARED} for i in range(51)]}, "at most 50"),
        ({"gateways": [{"name": "x" * 501, "base_url": SHARED}]}, "is too long"),
        ({"videos": [{"name": "v", "backend": "h3", "h3_media": "file"}]}, "h3_media must be one of"),
        ({"videos": [{"name": "v", "gateway_id": "gw_missing"}]}, "references a missing gateway"),
        ({"videos": [{"name": "v", "keep_steps": True}]}, "keep_steps must be an integer"),
        ({"videos": [{"name": "v", "h3_steps": "12.5"}]}, "h3_steps must be an integer"),
        ({"defaults": []}, "defaults must be an object"),
        ({"defaults": {"gateway_id": "gw_missing"}}, "missing gateway"),
        ({"defaults": {"agent_id": "ag_missing"}}, "missing agent"),
    ]
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        for changes, message in cases:
            with pytest.raises(ValueError, match=message) as error:
                save_profiles(root, changes)
            assert message in str(error.value)
        assert not (root / "profiles.json").exists()

        saved = save_profiles(root, {"gateways": [{"name": "g", "base_url": "https://host.invalid/v1///"}]})
        assert saved["gateways"][0]["base_url"] == "https://host.invalid/v1"


def test_corrupt_profiles_are_reported_and_not_overwritten():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        path = root / "profiles.json"
        path.write_text("{not json", encoding="utf-8")
        for call in (lambda: load_profiles(root), lambda: public_profiles(root),
                     lambda: save_profiles(root, {"gateways": []})):
            with pytest.raises(ValueError, match="Cannot read profiles.json"):
                call()
        assert path.read_text(encoding="utf-8") == "{not json"

        path.write_text(json.dumps({"gateways": [{"name": "g", "base_url": "ftp://x"}]}), encoding="utf-8")
        with pytest.raises(ValueError, match="Cannot read profiles.json"):
            save_profiles(root, {"gateways": []})
        assert "ftp://x" in path.read_text(encoding="utf-8")


def test_apply_profiles_without_entries_keeps_settings():
    base = Settings(base_url=OTHER, api_key="env-key", video_backend="local", coder_backend="claude",
                    coder_model="env-model")
    same = apply_profiles(base, {"gateways": [], "agents": [], "videos": [], "defaults": {}})
    assert (same.base_url, same.api_key, same.video_backend) == (OTHER, "env-key", "local")
    assert (same.coder_backend, same.coder_model) == ("claude", "env-model")
    assert same is not base


@patch.dict(os.environ, {}, clear=True)
def test_profiles_override_env_file_and_environment_still_wins():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / ".env").write_text(
            "WORLDMAX_BASE_URL=https://envfile.invalid/v1\n"
            "WORLDMAX_VIDEO_BACKEND=local\n"
            "WORLDMAX_CODER_REPAIRS=5\n"
            "WORLDMAX_IMAGE_WORKERS=7\n",
            encoding="utf-8")
        before = Settings.load(root)
        assert before.base_url == "https://envfile.invalid/v1" and before.video_backend == "local"

        save(root)
        loaded = Settings.load(root)
        assert loaded.base_url == SHARED and loaded.api_key == "shared-key"
        assert loaded.video_backend == "h3"
        # Runtime knobs that no profile owns still come from .env.
        assert (loaded.coder_repairs, loaded.image_workers) == (5, 7)

        os.environ.update(WORLDMAX_BASE_URL=OTHER, WORLDMAX_VIDEO_BACKEND="api")
        loaded = Settings.load(root)
        assert (loaded.base_url, loaded.video_backend) == (OTHER, "api")


def test_profiles_cli_roundtrip_and_errors():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        with patch.object(profiles_mod, "ROOT", root), \
                patch.object(sys, "argv", ["profiles", "save"]), \
                patch.object(sys, "stdin", io.StringIO(json.dumps(with_ids()))), \
                redirect_stdout(io.StringIO()) as out:
            profiles_mod.main()
        reply = json.loads(out.getvalue())
        assert reply["ok"] is True and reply["defaults"]["video_id"] == "vd_h3"
        assert "shared-key" not in out.getvalue() and "other-key" not in out.getvalue()
        assert "shared-key" in (root / "profiles.json").read_text(encoding="utf-8")

        with patch.object(profiles_mod, "ROOT", root), \
                patch.object(sys, "argv", ["profiles", "read"]), \
                redirect_stdout(io.StringIO()) as out:
            profiles_mod.main()
        assert json.loads(out.getvalue())["gateways"][0]["has_api_key"] is True

        for argv, stdin, message in [
            (["profiles", "save"], json.dumps({"gateways": [{"name": "g", "base_url": "ftp://x"}]}), "http"),
            (["profiles", "save"], "[1]", "JSON object"),
            (["profiles", "save"], "{not json", "Expecting"),
            (["profiles", "other"], "{}", "Expected read or save"),
        ]:
            with patch.object(profiles_mod, "ROOT", root), \
                    patch.object(sys, "argv", argv), \
                    patch.object(sys, "stdin", io.StringIO(stdin)), \
                    redirect_stdout(io.StringIO()) as out:
                with pytest.raises(SystemExit) as error:
                    profiles_mod.main()
            assert error.value.code == 1
            reply = json.loads(out.getvalue())
            assert reply["ok"] is False and message in reply["error"]
        # Failed saves never touch the valid document already on disk.
        assert len(load_profiles(root)["gateways"]) == 2


def test_shared_endpoint_does_not_share_accounts():
    doc = with_ids()
    doc["gateways"][1]["base_url"] = SHARED
    selected = dict(agent_id="ag_copilot", video_id="vd_video")
    settings = apply_profiles(Settings(), doc, **selected)
    assert settings.api_key == "shared-key"
    assert settings.video_endpoint == settings.coder_endpoint == (SHARED, "other-key")
    assert settings.video_api_key == settings.coder_api_key == "other-key"
    doc["gateways"][1]["api_key"] = ""
    for key, identifier in selected.items():
        with pytest.raises(ConfigError, match="gateway API key"):
            apply_profiles(Settings(), doc, **{key: identifier})


@patch.dict(os.environ, {}, clear=True)
def test_nondefault_account_is_redacted_during_generation_and_resume(tmp_path, monkeypatch):
    save(tmp_path)
    monkeypatch.setattr(profiles_mod, "ROOT", tmp_path)
    monkeypatch.setattr(pipeline, "preflight", lambda settings: [])
    lines = []

    def stages(job, settings, report):
        assert settings.api_key == "other-key"
        report(f"{settings.api_key} shared-key")
        return job.root

    monkeypatch.setattr(pipeline, "_stages", stages)
    options = dict(settings=Settings.load(tmp_path), report=lines.append)
    root = pipeline.run("fixture", outputs=tmp_path, params={"gateway_id": "gw_video"}, **options)
    pipeline.run(job=pipeline.Job.open(root), **options)
    for text in ("\n".join(lines), (root / "run.log").read_text()):
        assert text.count("[redacted] [redacted]") == 2
        assert "other-key" not in text and "shared-key" not in text


@pytest.mark.parametrize("steps", [0, 51, 1.5, True])
def test_service_rejects_invalid_h3_steps(tmp_path, steps):
    doc = with_ids()
    doc["videos"][2]["h3_steps"] = steps
    with pytest.raises(ValueError, match="h3_steps"):
        save_profiles(tmp_path, doc)
    assert not (tmp_path / "profiles.json").exists()
