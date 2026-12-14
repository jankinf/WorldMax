"""Gateway contracts and restart behavior, using only in-memory transports."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

from core import video
from core.config import Settings, shot_timing


class VideoTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        self.output = folder / "video.mp4"
        self.task = self.output.with_suffix(".task.json")
        self.proxy, self.ref = folder / "proxy.mp4", folder / "reference.png"
        for path in (self.proxy, self.ref):
            path.write_bytes(b"fixture")
        self.settings = Settings(base_url="https://gateway.invalid/api", api_key="fake", video_model="model")
        self.calls = []
        self.status = {"task_status": "succeed", "video_result": [{"url": "https://media.invalid/result"}]}
        self.create = {"task_id": "123"}

    def respond(self, request):
        self.calls.append(request.url.path)
        if request.url.host == "media.invalid":
            self.assertNotIn("authorization", request.headers)
            return httpx.Response(200, content=b"clip")
        self.assertEqual(request.headers["authorization"], "Bearer fake")
        if request.url.path == "/api/files":
            return httpx.Response(200, json={"url": "https://media.invalid/file"})
        if request.url.path == "/api/videos/generations":
            self.payload = json.loads(request.content)
            return httpx.Response(200, json=self.create)
        self.assertEqual(request.url.path, "/api/videos/123")
        return httpx.Response(200, json=self.status)

    def render(self):
        client = httpx.Client

        def offline(**kwargs):
            kwargs["transport"] = httpx.MockTransport(self.respond)
            return client(**kwargs)

        with patch.object(httpx, "Client", offline), patch("core.ffmpeg.uniform"):
            return video._api(self.settings, self.proxy, self.ref, "test", self.output, shot_timing(5))

    def test_reference_uploads(self):
        self.assertFalse(self.render().degraded)
        self.assertEqual(self.calls, ["/api/files"] * 2 + ["/api/videos/generations", "/api/videos/123", "/result"])
        self.assertNotIn("resolution", self.payload)
        self.assertIn("video", self.payload)
        self.assertFalse(self.task.exists())

    def test_resume_skips_upload_and_creation(self):
        self.task.write_text('{"task_id":"123"}')
        self.render()
        self.assertEqual(self.calls, ["/api/videos/123", "/result"])

    def test_resume_download_only(self):
        self.task.write_text('{"task_id":"123", "url":"https://media.invalid/result"}')
        self.render()
        self.assertEqual(self.calls, ["/result"])

    def test_broken_task_file_does_not_start_another_render(self):
        self.task.write_text("{")
        with self.assertRaises(RuntimeError):
            self.render()
        self.assertEqual(self.calls, [])
