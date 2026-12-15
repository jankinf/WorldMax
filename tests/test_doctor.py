from contextlib import redirect_stdout
from io import StringIO
from unittest import TestCase
from unittest.mock import patch

from worldmax.agents import doctor
from worldmax.core.config import Settings


class DoctorTests(TestCase):
    def check(self, settings, args=(), tools=()):
        with patch.object(Settings, "load", return_value=settings), \
                patch.object(doctor, "tool_checks", return_value=tools), redirect_stdout(StringIO()) as output:
            code = doctor.main(args)
        return code, output.getvalue()

    def test_missing_private_key(self):
        config = Settings(api_key="sensitive", video_base_url="https://video.invalid")
        code, output = self.check(config)
        self.assertEqual(code, 1)
        self.assertIn("WORLDMAX_VIDEO_API_KEY", output)
        self.assertNotIn("sensitive", output)
        self.assertNotIn("video.invalid", output)

    def test_auth_and_backend_overrides(self):
        config = Settings(base_url="https://test.invalid", api_key="token", text_model="t", image_model="i")
        args = ["--coder-backend", "copilot", "--coder-auth", "subscription", "--video-backend", "local"]
        code, output = self.check(config, args)
        self.assertEqual(code, 0)
        self.assertNotIn("WORLDMAX_CODER_MODEL", output)
        self.assertIn("copilot login", output)
        self.assertIn("not checked", output)
        code, output = self.check(config, args, [("Local MiniMax-H3", ["No CUDA"])])
        self.assertEqual(code, 1)
        self.assertIn("No CUDA", output)
