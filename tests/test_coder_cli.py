"""Check the CLI adapters without installing agents or contacting a gateway."""
import base64
import io
import json
import os
import subprocess
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from PIL import Image

from worldmax.app import editor, pipeline
from worldmax.backends.coding import session
from worldmax.core.config import ConfigError, Settings


class CoderTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.image = self.work / "frame.png"
        Image.new("RGB", (16, 16)).save(self.image)
        self.settings = Settings(coder_model="test-model", api_key="shared-secret",
                                 coder_base_url="https://coding.invalid/v1", coder_api_key="coder-secret")

    def exercise(self, launch):
        with patch.object(session, "available", return_value=True), patch("subprocess.run", launch):
            session.run(self.work, "repair the scene", self.settings)
            self.assertEqual(session.verdict(session.review_code(self.work, "brief", self.settings)), "ok")
            text = session.review(self.work, [self.image], "brief", self.settings)
            self.assertEqual(session.verdict(text), "ok")
        for log in (self.work / "logs").glob("*.log"):
            self.assertNotIn("coder-secret", log.read_text())

    def test_copilot_session_logs_filter_credentials_and_download_urls(self):
        self.settings.coder_backend = "copilot"
        self.settings.video_api_key = "video-secret"

        def launch(argv, **_):
            output = "verdict: OK\ncoder-secret shared-secret video-secret Bearer ambient-secret"
            return subprocess.CompletedProcess(argv, 0, output, "https://example.test/?sign=private")

        self.exercise(launch)
        for log in (self.work / "logs").glob("*.log"):
            self.assertNotIn("secret", log.read_text())
            self.assertNotIn("private", log.read_text())

    def test_web_login_check_exposes_only_status_and_rejects_unknown_tools(self):
        with patch.object(session, "available", return_value=False):
            self.assertEqual(editor.coder_login_check({"backend": "copilot"}), {"status": "missing"})
        with patch.object(session, "available", return_value=True), patch("subprocess.run") as run:
            with self.assertRaises(editor.EditorError):
                editor.coder_login_check({"backend": "/tmp/other"})
            self.assertEqual(editor.coder_login_check({"backend": "copilot"}), {"status": "runtime"})
            run.assert_not_called()
            run.return_value = subprocess.CompletedProcess([], 0, "private", "Logged in using ChatGPT")
            self.assertEqual(editor.coder_login_check({"backend": "codex"}), {"status": "signed_in"})
            run.return_value = subprocess.CompletedProcess([], 1, "private", "secret")
            result = editor.coder_login_check({"backend": "claude"})
            self.assertEqual(result["status"], "unavailable")
            self.assertNotIn("private", str(result))
            self.assertNotIn("secret", str(result))

    def test_cli_override_is_temporary_and_dry_run_reports_auth(self):
        with patch.dict(os.environ, {}, clear=True):
            (self.work / ".env").write_text("WORLDMAX_CODER_AUTH=api\n")
            with patch.object(Settings, "load", return_value=Settings.load(self.work)), \
                    patch.object(pipeline, "preflight", return_value=[]) as check, \
                    redirect_stdout(io.StringIO()) as out:
                pipeline.main(["offline", "--coder-backend", "copilot", "--coder-auth", "subscription", "--dry-run"])
            self.assertEqual(check.call_args.args[0].coder_auth, "subscription")
            data = json.loads(out.getvalue())
            self.assertEqual(data["coder_auth"], "subscription")
            self.assertIn("copilot login", data["notes"][0])
            self.assertNotIn("coder_auth", data["params"])
            self.assertEqual(Settings.load(self.work).coder_auth, "api")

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

    def test_native_login_for_all_roles_ignores_gateway_and_ambient_keys(self):
        self.settings.coder_auth = "subscription"
        profiles = {"codex": "CODEX_HOME", "claude": "CLAUDE_CONFIG_DIR", "copilot": "COPILOT_HOME"}
        ambient = dict.fromkeys(("GH_TOKEN", "GITHUB_TOKEN", "COPILOT_GITHUB_TOKEN", "OPENAI_API_KEY",
                                 "CODEX_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_API_KEY",
                                 "COPILOT_PROVIDER_BASE_URL", "ANTHROPIC_BASE_URL"), "ambient-secret")
        ambient.update({key: str(self.work / key) for key in profiles.values()})
        calls = []

        def launch(argv, **opts):
            env = opts["env"]
            self.assertNotIn("secret", str(env))
            self.assertNotIn("test-model", argv)
            self.assertNotIn("coding.invalid", str(env))
            self.assertEqual(env[profiles[argv[0]]], ambient[profiles[argv[0]]])
            self.assertEqual(set(profiles.values()) & set(env), {profiles[argv[0]]})
            if argv[:3] == ["codex", "login", "status"]:
                return subprocess.CompletedProcess(argv, 0, "", "Logged in using ChatGPT\n")
            if argv[-3:] == ["auth", "status", "--json"]:
                result = '{"loggedIn":true,"authMethod":"claude.ai","apiProvider":"firstParty"}'
                return subprocess.CompletedProcess(argv, 0, result, "")
            calls.append(argv[0])
            output = "verdict: OK"
            if argv[0] == "codex":
                self.assertIn("--ignore-user-config", argv)
                self.assertNotIn("--model", argv)
                Path(argv[argv.index("--output-last-message") + 1]).write_text(output)
            elif argv[0] == "claude":
                self.assertNotIn("--bare", argv)
                self.assertNotIn("--model", argv)
                output = json.dumps({"type": "result", "result": output})
            else:
                self.assertEqual(argv[argv.index("--model") + 1], "auto")
                self.assertFalse(any(key.startswith("COPILOT_PROVIDER_") for key in env))
            return subprocess.CompletedProcess(argv, 0, output, "")

        with patch.dict(os.environ, ambient, clear=True):
            for backend in profiles:
                self.settings.coder_backend = backend
                self.exercise(launch)
        self.assertEqual(calls, [backend for backend in profiles for _ in range(3)])

    def test_unconfirmed_login_stops_before_generation_and_keeps_status_private(self):
        self.settings.coder_auth = "subscription"
        for backend, status, hint in (
            ("codex", "Logged in using an API key private", "codex login"),
            ("claude", '{"loggedIn":true,"authMethod":"api_key","email":"private"}', "claude auth login"),
            ("claude", "private", "claude auth login"),
        ):
            self.settings.coder_backend = backend
            proc = subprocess.CompletedProcess(["status"], 0, status, "")
            with patch.object(session, "available", return_value=True), patch("subprocess.run", return_value=proc) as run:
                with self.assertRaisesRegex(session.SessionError, hint) as caught:
                    session.run(self.work, "repair", self.settings)
                self.assertNotIn("private", str(caught.exception))
                run.assert_called_once()
        self.assertFalse((self.work / "logs").exists())

    def test_copilot_login_failure_never_retries_with_the_api(self):
        self.settings.coder_auth = "subscription"
        self.settings.coder_backend = "copilot"
        with patch.object(session, "available", return_value=True), patch("subprocess.run") as run:
            run.return_value = subprocess.CompletedProcess(["copilot"], 1, "", "private")
            with self.assertRaisesRegex(session.SessionError, "copilot login"):
                session.run(self.work, "repair", self.settings)
            run.assert_called_once()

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
