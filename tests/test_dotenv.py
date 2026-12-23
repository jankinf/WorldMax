"""Exercise the same dotenv store the CLI and Web settings panel use."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from worldmax.core.config import Settings
from worldmax.core.settings_io import migrate_yaml, public_settings, save_settings


@patch.dict(os.environ, {}, clear=True)
class DotenvTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / ".env"

    def test_default_coder_and_explicit_overrides(self):
        for content in ("", "WORLDMAX_CODER_BACKEND=\n"):
            self.path.write_text(content)
            self.assertEqual(Settings.load(self.root).coder_backend, "codex")
            self.assertEqual(public_settings(self.root)["default_coder_backend"], "codex")
        save_settings(self.root, {"coder_backend": "copilot"})
        self.assertEqual(Settings.load(self.root).coder_backend, "copilot")
        os.environ["WORLDMAX_CODER_BACKEND"] = "claude"
        self.assertEqual(Settings.load(self.root).coder_backend, "claude")

    def test_coder_auth_selection_preserves_api_settings(self):
        self.assertEqual(public_settings(self.root)["default_coder_auth"], "api")
        save_settings(self.root, {"coder_model": "model", "coder_api_key": "saved-key"})
        save_settings(self.root, {"coder_auth": "subscription"})
        self.assertEqual(Settings.load(self.root).coder_auth, "subscription")
        data = public_settings(self.root)
        self.assertEqual(data["config"]["coder_auth"], "subscription")
        self.assertNotIn("saved-key", json.dumps(data))
        with patch.dict(os.environ, WORLDMAX_CODER_AUTH="api", WORLDMAX_CODER_BACKEND="claude"):
            data = public_settings(self.root)
            self.assertEqual(data["config"]["coder_auth"], "api")
            self.assertEqual(data["config"]["coder_backend"], "claude")
            self.assertIn("coder_auth", data["overridden"])
        save_settings(self.root, {"coder_auth": "api"})
        self.assertEqual(Settings.load(self.root).coder_api_key, "saved-key")
        self.assertEqual(Settings.load(self.root).coder_model, "model")

    def test_shared_config(self):
        self.path.write_text("# keep\nUNRELATED_TOKEN=not-for-browser\nWORLDMAX_SEED=42\n")
        secret = r"mock #'\$${NOT_EXPANDED}="
        save_settings(self.root, {"api_key": secret, "video_api_key": "private", "video_backend": "local"})
        save_settings(self.root, {"api_key": "", "video_api_key": None, "seed": 16})
        config = Settings.load(self.root)
        self.assertEqual(config.api_key, secret)
        self.assertEqual(config.video_api_key, "private")
        self.assertEqual(config.seed, 16)
        self.assertNotIn("mock", repr(config))
        self.assertNotIn("private", repr(config))
        self.assertIn("# keep", self.path.read_text())
        os.environ["WORLDMAX_VIDEO_BACKEND"] = "api"
        public = public_settings(self.root)
        self.assertEqual(public["video_backend"], Settings.load(self.root).video_backend)
        self.assertTrue(public["has_api_key"] and public["has_video_api_key"])
        for text in ("not-for-browser", "mock", "private"):
            self.assertNotIn(text, json.dumps(public))
        if os.name == "posix":
            self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_separate_coder_key_stays_private(self):
        save_settings(self.root, {"api_key": "shared", "coder_base_url": "https://coder.invalid"})
        settings = Settings.load(self.root)
        self.assertIn("coder_api_key", str(settings.gateway_problems()))
        with self.assertRaisesRegex(RuntimeError, "CODER_API_KEY"):
            _ = settings.coder_endpoint
        save_settings(self.root, {"coder_api_key": "private-code"})
        save_settings(self.root, {"coder_api_key": ""})
        settings = Settings.load(self.root)
        self.assertEqual(settings.coder_endpoint, ("https://coder.invalid", "private-code"))
        public = public_settings(self.root)
        self.assertTrue(public["has_coder_api_key"])
        self.assertNotIn("private-code", json.dumps(public) + repr(settings))

    def test_invalid_input_does_not_change_file(self):
        save_settings(self.root, {"base_url": "https://example.invalid"})
        original = self.path.read_bytes()
        for changes in ({"coder_auth": "unknown"}, {"video_backend": "unknown"}, {"api_key": "bad\nline"}, {"PATH": "other"}):
            with self.assertRaises(ValueError):
                save_settings(self.root, changes)
            self.assertEqual(self.path.read_bytes(), original)
        self.path.write_text("WORLDMAX_API_KEY='broken")
        with self.assertRaisesRegex(ValueError, "line 1"):
            save_settings(self.root, {"seed": 1})
        self.assertEqual(self.path.read_text(), "WORLDMAX_API_KEY='broken")

    def test_migration_is_explicit_and_never_overwrites(self):
        legacy = self.root / "configs" / "worldmax.local.yaml"
        legacy.parent.mkdir()
        legacy.write_text("api_key: test-only\nimage_workers: 2\n")
        self.assertFalse(Settings.load(self.root).api_key)
        migrate_yaml(self.root)
        self.assertEqual(Settings.load(self.root).api_key, "test-only")
        self.assertEqual(Settings.load(self.root).image_workers, 2)
        with self.assertRaises(ValueError):
            migrate_yaml(self.root)
        self.assertTrue(legacy.is_file())

    def test_template_is_unconfigured(self):
        source = Path(__file__).resolve().parents[1] / ".env.example"
        for line in source.read_text().splitlines():
            if line and not line.startswith("#"):
                self.assertRegex(line, r"^WORLDMAX_[A-Z0-9_]+=$")

    def test_environment_cannot_hide_an_invalid_saved_choice(self):
        os.environ["WORLDMAX_VIDEO_BACKEND"] = "api"
        save_settings(self.root, {"video_backend": "local"})
        panel = public_settings(self.root)
        self.assertEqual(panel["config"]["video_backend"], "api")
        self.assertEqual(panel["choices"]["video_backend"], ("api", "local", "h3"))
        with self.assertRaises(ValueError):
            save_settings(self.root, {"video_backend": "invalid"})
        self.assertEqual(Settings.load(self.root, use_env=False).video_backend, "local")

    def test_shared_defaults_bounds_and_job_precedence(self):
        from worldmax.app.pipeline import resolve_run

        save_settings(self.root, {"shot_seconds": 5, "video_workers": 2})
        config = Settings.load(self.root)
        panel = public_settings(self.root)
        self.assertEqual(panel["workflow"]["defaults"]["shot_seconds"], 5)
        self.assertEqual(panel["bounds"]["video_workers"][0], 1)
        self.assertEqual(resolve_run(config, None, {})[1]["shot_seconds"], 5)
        self.assertEqual(resolve_run(config, {"shot_seconds": 10}, {})[1]["shot_seconds"], 10)
        self.assertEqual(resolve_run(config, {"shot_seconds": 10}, {"shot_seconds": 15})[1]["shot_seconds"], 15)
        before = self.path.read_bytes()
        for changes in ({"video_workers": 0}, {"image_workers": -1}, {"clip_retries": -1},
                        {"keep_steps": 21}, {"coding_timeout": 0}, {"shot_seconds": 8}):
            with self.assertRaises(ValueError):
                save_settings(self.root, changes)
            self.assertEqual(self.path.read_bytes(), before)
