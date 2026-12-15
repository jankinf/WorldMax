"""Check the CLI adapters without installing agents or contacting a gateway."""
import base64
import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from PIL import Image

from agents.world_coder import session
from core.config import ConfigError, Settings


class CoderTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.image = self.work / "frame.png"
        Image.new("RGB", (16, 16)).save(self.image)
        self.settings = Settings(coder_backend="codex", coder_model="test-model", api_key="shared-secret",
                                 coder_base_url="https://coding.invalid/v1", coder_api_key="coder-secret")

    def exercise(self, launch):
        with patch.object(session, "available", return_value=True), patch("subprocess.run", launch):
            session.run(self.work, "repair the scene", self.settings)
            self.assertEqual(session.verdict(session.review_code(self.work, "brief", self.settings)), "ok")
            text = session.review(self.work, [self.image], "brief", self.settings)
            self.assertEqual(session.verdict(text), "ok")
        for log in (self.work / "logs").glob("*.log"):
            self.assertNotIn("coder-secret", log.read_text())

    def test_codex_roles_and_credentials(self):
        roles = []

        def launch(argv, **opts):
            self.assertEqual(argv[:2], ["codex", "exec"])
            self.assertEqual(opts["cwd"], self.work)
            self.assertIn("test-model", argv)
            self.assertNotIn("coder-secret", str(argv))
            self.assertNotIn("shared-secret", str(opts["env"]))
            self.assertEqual(opts["env"]["WORLDMAX_CODEX_KEY"], "coder-secret")
            home = Path(opts["env"]["CODEX_HOME"])
            self.assertIn('base_url = "https://coding.invalid/v1"', (home / "config.toml").read_text())
            self.assertNotIn("coder-secret", (home / "config.toml").read_text())
            roles.append((argv[argv.index("--sandbox") + 1], "--image" in argv))
            if len(roles) == 1:
                self.assertIn("repair the scene", opts["input"])
                self.assertIn("Managed rendering is enabled", opts["input"])
            else:
                self.assertIn("verdict:", opts["input"])
            Path(argv[argv.index("--output-last-message") + 1]).write_text("verdict: OK")
            return subprocess.CompletedProcess(argv, 0, "", "")

        self.exercise(launch)
        self.assertEqual(roles, [("workspace-write", False), ("read-only", False), ("read-only", True)])

    def test_claude_tools_and_images(self):
        self.settings.coder_backend = "claude"
        roles = []

        def launch(argv, **opts):
            self.assertEqual(argv[0], "claude")
            self.assertNotIn("coder-secret", str(argv))
            self.assertNotIn("shared-secret", str(opts["env"]))
            self.assertEqual(opts["env"]["ANTHROPIC_BASE_URL"], "https://coding.invalid")
            self.assertEqual(opts["env"]["ANTHROPIC_API_KEY"], "coder-secret")
            self.assertEqual(argv[argv.index("--permission-mode") + 1], "dontAsk")
            content = json.loads(opts["input"])["message"]["content"]
            roles.append(argv[argv.index("--tools") + 1])
            if len(roles) == 3:
                self.assertEqual(base64.b64decode(content[1]["source"]["data"]), self.image.read_bytes())
            else:
                self.assertEqual(len(content), 1)
            output = '{"type":"assistant","text":"verdict: DEFECTS"}\n{"type":"result","result":"verdict: OK"}'
            return subprocess.CompletedProcess(argv, 0, output, "")

        self.exercise(launch)
        self.assertEqual(roles, ["Read,Glob,Grep,Edit,Write,Bash", "Read,Glob,Grep", ""])

    def test_claude_rejects_incomplete_or_error_events(self):
        self.settings.coder_backend = "claude"
        for output in ('{"type":"assistant"}', '{"type":"result","is_error":true,"result":"error"}'):
            proc = subprocess.CompletedProcess(["cli"], 0, output, "")
            with patch.object(session, "available", return_value=True), patch("subprocess.run", return_value=proc):
                with self.assertRaises(session.SessionError):
                    session.run(self.work, "repair", self.settings)

    def test_no_implicit_fallback(self):
        with patch.dict(os.environ, {"WORLDMAX_CODER_BACKEND": "invalid"}):
            with self.assertRaises(ConfigError):
                Settings.load(self.work)
        with patch("shutil.which", return_value=None) as which:
            with self.assertRaisesRegex(session.SessionError, "codex"):
                session.run(self.work, "repair", self.settings)
            which.assert_called_once_with("codex")

    def test_timeout_and_failure(self):
        with patch.object(session, "available", return_value=True):
            with patch("subprocess.run", side_effect=subprocess.TimeoutExpired("cli", 3)):
                with self.assertRaisesRegex(session.SessionError, "timed out"):
                    session.review_code(self.work, "brief", self.settings)
            failed = subprocess.CompletedProcess(["cli"], 1, "", "coder-secret")
            with patch("subprocess.run", return_value=failed):
                with self.assertRaisesRegex(session.SessionError, "exit 1"):
                    session.run(self.work, "test", self.settings)
            self.assertNotIn("coder-secret", (self.work / "logs/coder.log").read_text())
