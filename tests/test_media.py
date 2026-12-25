"""Gateway contracts and restart behavior, using only in-memory transports."""
import base64
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx

from PIL import Image

from worldmax.agents.video_producer import agent
from worldmax.agents.reference_assets import selector
from worldmax.backends import image, video
from worldmax.core.config import Settings, shot_timing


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

    def render(self, timing=shot_timing(5)):
        client = httpx.Client

        def offline(**kwargs):
            kwargs["transport"] = httpx.MockTransport(self.respond)
            return client(**kwargs)

        with patch.object(httpx, "Client", offline), patch("worldmax.core.ffmpeg.uniform"):
            return video.api.render(self.settings, self.proxy, self.ref, "test", self.output, timing)

    def test_numeric_id_and_default_timing(self):
        self.create = {"task_id": 123}
        with patch("worldmax.backends.video.api._poll", side_effect=video.RetryableError("offline")):
            with self.assertRaises(video.RetryableError):
                self.render(None)
        self.assertEqual(json.loads(self.task.read_text())["task_id"], "123")
        self.assertEqual(self.payload["duration"], round(shot_timing(self.settings.shot_seconds).duration))
        self.render(None)
        self.assertEqual(self.calls.count("/api/videos/generations"), 1)

    def test_uncertain_create_blocks_resubmission_even_after_restart(self):
        for response in ({"accepted": True}, [], {"id": " "}, {"id": True}):
            with self.subTest(response=response):
                self.create = response
                self.calls.clear()
                for _ in range(2):
                    with self.assertRaisesRegex(video.SubmissionError, "gateway task history"):
                        self.render()
                self.assertEqual(self.calls.count("/api/videos/generations"), 1)
                self.assertEqual(json.loads(self.task.read_text())["state"], "unconfirmed")
                self.task.unlink()

    def test_recovered_id_cannot_be_reused_after_inputs_change(self):
        self.create = {}
        with self.assertRaises(video.SubmissionError):
            self.render()
        record = json.loads(self.task.read_text())
        record["task_id"] = "123"
        del record["state"]
        self.task.write_text(json.dumps(record))
        self.ref.write_bytes(b"changed")
        self.calls.clear()
        with self.assertRaisesRegex(video.SubmissionError, "inputs changed"):
            self.render()
        self.assertEqual(self.calls, [])
        self.ref.write_bytes(b"fixture")
        self.render()
        self.assertEqual(self.calls, ["/api/videos/123", "/result"])

    def test_creation_timeout_and_invalid_response_preserve_intent(self):
        original = self.respond
        for outcome in (httpx.ReadTimeout("timeout"), httpx.Response(502), httpx.Response(200, text="bad")):
            def respond(request):
                if request.url.path.endswith("/generations"):
                    self.assertTrue(self.task.exists())
                    if isinstance(outcome, Exception):
                        raise outcome
                    return outcome
                return original(request)

            with patch.object(self, "respond", respond):
                with self.assertRaises(video.SubmissionError):
                    self.render()
            self.calls.clear()
            with self.assertRaises(video.SubmissionError):
                self.render()
            self.assertEqual(self.calls, [])
            self.task.unlink()

    def test_rejected_create_allows_corrected_request(self):
        original = self.respond

        def reject(request):
            return httpx.Response(401) if request.url.path.endswith("/generations") else original(request)

        with patch.object(self, "respond", reject), self.assertRaisesRegex(video.SubmissionError, "401"):
            self.render()
        self.assertFalse(self.task.exists())
        self.render()

    def test_worker_does_not_retry_an_unconfirmed_submission(self):
        job = SimpleNamespace(shot_dir=lambda idx: self.output.parent)
        plan = {"levels": [[0]], "boundaries": []}
        with patch.object(agent.schedule, "plan", return_value=plan), \
                patch.object(agent, "prompt_for", return_value="prompt"), \
                patch.object(agent, "_identity_images", return_value=[self.ref]), \
                patch.object(agent, "_identity_sheets", return_value=[]), \
                patch.object(video, "generate", side_effect=video.SubmissionError("check history")) as create:
            with self.assertRaisesRegex(video.SubmissionError, "check history"):
                agent.run(self.settings, job, SimpleNamespace(script={}),
                          SimpleNamespace(shots=[{"idx": 0}]), report=lambda _: None)
            create.assert_called_once()

    def test_resume_only_missing_keyframe(self):
        self.settings.video_reference = "keyframes"
        job = SimpleNamespace(shot_dir=lambda idx: self.output.parent)
        self.ref.unlink()
        png = io.BytesIO()
        Image.new("RGB", (32, 32)).save(png, "PNG")
        ok = {"b64_json": base64.b64encode(png.getvalue())}

        def prepare():
            selector.prepare_shot(self.settings, job, None, {"idx": 0}, {})

        with patch.object(selector, "entries_for", return_value=([], [])), \
                patch.object(selector.prompts, "shot_frame", return_value="test"), \
                patch("worldmax.core.ffmpeg.first_frame", return_value=self.proxy), \
                patch("worldmax.core.ffmpeg.last_frame", return_value=self.proxy), \
                patch.object(image, "_request", side_effect=[ok, RuntimeError("tail"), ok]) as api:
            with self.assertRaisesRegex(RuntimeError, "tail"):
                prepare()
            before = self.ref.stat().st_mtime_ns
            prepare()
            prepare()
            self.assertEqual(before, self.ref.stat().st_mtime_ns)
            self.assertTrue(self.ref.with_name("reference_last.png").is_file())
            self.assertEqual(api.call_count, 3)
            self.proxy.write_bytes(b"new motion")
            with self.assertRaisesRegex(selector.AssetError, "Inputs changed"):
                prepare()
            self.assertEqual(api.call_count, 3)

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

    def test_changed_inputs_cannot_reuse_or_replace_a_pending_task(self):
        with patch("worldmax.backends.video.api._poll", side_effect=video.RetryableError("offline")):
            with self.assertRaises(video.RetryableError):
                self.render()
        before = self.task.read_bytes()
        self.ref.write_bytes(b"another reference")
        self.calls.clear()
        with self.assertRaisesRegex(video.SubmissionError, "inputs changed"):
            self.render()
        self.assertEqual(self.calls, [])
        self.assertEqual(self.task.read_bytes(), before)
        self.ref.write_bytes(b"fixture")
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

    def test_keyframes_with_flat_status_response(self):
        self.settings.video_reference = "keyframes"
        self.create = {"id": "123"}
        self.status = {"status": "completed", "url": "https://media.invalid/result"}
        self.assertTrue(self.render().degraded)
        self.assertIn("image", self.payload)
        self.assertNotIn("video", self.payload)
        self.assertEqual(self.calls, ["/api/files", "/api/videos/generations", "/api/videos/123", "/result"])


class ImageTests(unittest.TestCase):
    def test_image_envelopes_and_request_options(self):
        client = httpx.Client
        buf = io.BytesIO()
        Image.new("RGB", (2, 2)).save(buf, "PNG")
        result = {"b64_json": base64.b64encode(buf.getvalue()).decode()}
        for mode, response in (("basic", result), ("extended", {"data": [result]})):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as tmp:
                settings = Settings(base_url="https://gateway.invalid", api_key="fake", image_options=mode)
                def respond(request):
                    self.assertEqual(request.url.path, "/images/generations")
                    self.assertEqual("sequential_image_generation" in json.loads(request.content), mode == "extended")
                    return httpx.Response(200, json=response)
                def offline(**kwargs):
                    return client(transport=httpx.MockTransport(respond), **kwargs)
                with patch.object(httpx, "Client", offline):
                    path = image.generate(settings, "test", Path(tmp) / "result.png")
                    with Image.open(path) as img:
                        self.assertEqual(img.size, (2, 2))
