import os
import tempfile
import unittest
from unittest.mock import patch

from agents.world_coder.session import environment
from core.config import Settings


class GatewayTests(unittest.TestCase):
    def test_subscription_only_replaces_coding_gateway(self):
        settings = Settings(coder_auth="subscription", coder_base_url="https://unused.invalid")
        self.assertEqual(settings.gateway_problems("world"), [])
        self.assertTrue(settings.gateway_problems("image"))
        self.assertTrue(settings.gateway_problems())
        with self.assertRaisesRegex(RuntimeError, "disabled"):
            _ = settings.coder_endpoint
        settings.base_url, settings.api_key = "https://gateway.invalid", "shared"
        settings.image_model = settings.text_model = settings.video_model = "example"
        self.assertEqual(settings.gateway_problems(), [])
        settings.coder_auth = "api"
        self.assertIn("coder_model", str(settings.gateway_problems()))

    @patch.dict(os.environ, {}, clear=True)
    def test_no_implicit_gateway_and_overrides(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertFalse(Settings.load(root).base_url)
            os.environ.update(WORLDMAX_BASE_URL="https://example.invalid/v1",
                              WORLDMAX_API_KEY="fake", WORLDMAX_IMAGE_MODEL="image")
            settings = Settings.load(root)
            self.assertEqual(settings.gateway_problems("image"), [])
            self.assertTrue(settings.gateway_problems("world"))
            self.assertEqual(settings.video_endpoint, ("https://example.invalid/v1", "fake"))
            settings.coder_model = settings.text_model = "text"
            self.assertTrue(settings.gateway_problems())
            settings.video_backend = "local"
            self.assertEqual(settings.gateway_problems(), [])

    @patch.dict(os.environ, {"PATH": "/bin", "GH_TOKEN": "fake",
                             "WORLDMAX_VIDEO_API_KEY": "video-only"}, clear=True)
    def test_coder_inherits_only_the_toolchain_and_selected_provider(self):
        env = environment(Settings(coder_backend="copilot", api_key="gateway-only"))
        self.assertEqual(env["PATH"], "/bin")
        self.assertEqual(env["COPILOT_PROVIDER_API_KEY"], "gateway-only")
        self.assertNotIn("GH_TOKEN", env)
        self.assertNotIn("WORLDMAX_VIDEO_API_KEY", env)
