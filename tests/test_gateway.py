import os
import tempfile
import unittest
from unittest.mock import patch

from core.config import Settings


class GatewayTests(unittest.TestCase):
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
