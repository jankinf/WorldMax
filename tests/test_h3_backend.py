"""The served H3 ref2va backend, using only in-memory HTTP and local ffmpeg."""

import base64
import json
import shlex
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

from worldmax.app.pipeline import _parse_args
from worldmax.backends import video
from worldmax.backends.video import h3
from worldmax.core.config import (
    CLIP_FRAMES,
    FFMPEG,
    HEIGHT,
    WIDTH,
    ConfigError,
    Settings,
    check_video,
    shot_timing,
)

MODEL = "/models/MiniMax-H3"


def make_video(path: Path, frames: int) -> Path:
    subprocess.run(
        [
            FFMPEG,
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"testsrc=size={WIDTH}x{HEIGHT}:rate=24",
            "-frames:v",
            str(frames),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        check=True,
    )
    return path


class H3Transport:
    """A /v1/videos service in memory, plus the exact calls it received."""

    def __init__(self, tmp: Path, frames: int = CLIP_FRAMES + 3):
        self.calls: list[str] = []
        self.payloads: list[dict] = []
        self.create = {"id": "vid-1"}
        self.status = {"status": "completed", "progress": 100}
        self.clip = make_video(tmp / "service.mp4", frames).read_bytes()
        self.reject = None
        self.network_error = False

    def respond(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request.url.path)
        if request.method == "POST":
            self.payloads.append(json.loads(request.content))
            if self.network_error:
                raise httpx.ConnectError("connection reset", request=request)
            if self.reject is not None:
                return httpx.Response(self.reject, json={"error": "no"})
            return httpx.Response(200, json=self.create)
        if request.url.path.endswith("/content"):
            return httpx.Response(200, content=self.clip)
        return httpx.Response(200, json=self.status)

    def patch(self):
        client = httpx.Client

        def offline(**kwargs):
            kwargs["transport"] = httpx.MockTransport(self.respond)
            return client(**kwargs)

        return patch.object(httpx, "Client", offline)


class UriTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.image = self.folder / "reference.png"
        self.image.write_bytes(b"\x89PNG\r\n\x1a\nimage-bytes")
        self.clip = self.folder / "proxy.mp4"
        self.clip.write_bytes(b"\x00\x00\x00\x18ftypisom")

    def test_inline_uri_carries_the_bytes_and_the_media_type(self):
        uri = h3._uri(self.image, "inline")
        self.assertTrue(uri.startswith("data:image/png;base64,"))
        self.assertEqual(base64.b64decode(uri.split(",", 1)[1]), self.image.read_bytes())
        self.assertTrue(h3._uri(self.clip, "inline").startswith("data:video/mp4;base64,"))
        self.assertEqual(h3._condition("image", uri), {"type": "image", "uri": uri, "role": "reference"})

    def test_path_uri_is_absolute_for_a_shared_host(self):
        self.assertEqual(h3._uri(self.image, "path"), str(self.image.resolve()))


class TaskTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.task = self.folder / "clip.task.json"
        self.version = "v1:test"
        self.payload = {"prompt": "one window"}

    def test_submit_records_the_id_before_polling(self):
        payloads = []

        def respond(request):
            payloads.append(request.url.path)
            return httpx.Response(200, json={"id": "vid-1"})

        with httpx.Client(base_url="http://h3.invalid", transport=httpx.MockTransport(respond)) as client:
            self.assertEqual(h3._submit(client, self.payload, self.task, self.version), "vid-1")
            self.assertEqual(json.loads(self.task.read_text())["id"], "vid-1")
            self.assertEqual(h3._submit(client, self.payload, self.task, self.version), "vid-1")
        self.assertEqual(payloads, ["/v1/videos"])

    def test_unconfirmed_submission_blocks_a_second_task(self):
        service = H3Transport(self.folder)
        service.network_error = True
        with service.patch():
            with httpx.Client(base_url="http://h3.invalid") as client:
                for _ in range(2):
                    with self.assertRaisesRegex(video.SubmissionError, "task history"):
                        h3._submit(client, self.payload, self.task, self.version)
        self.assertEqual(service.calls, ["/v1/videos"])
        self.assertEqual(json.loads(self.task.read_text())["state"], "unconfirmed")

    def test_rejection_is_not_billed_and_can_be_resubmitted(self):
        service = H3Transport(self.folder)
        service.reject = 400
        with service.patch():
            with httpx.Client(base_url="http://h3.invalid") as client:
                with self.assertRaises(video.SubmissionError):
                    h3._submit(client, self.payload, self.task, self.version)
        self.assertFalse(self.task.is_file())
        service.reject = None
        with service.patch():
            with httpx.Client(base_url="http://h3.invalid") as client:
                self.assertEqual(h3._submit(client, self.payload, self.task, self.version), "vid-1")
        self.assertEqual(service.calls, ["/v1/videos", "/v1/videos"])

    def test_changed_inputs_never_resume_an_old_task(self):
        h3._write_task(self.task, "vid-1", self.version)
        with httpx.Client(
            base_url="http://h3.invalid", transport=httpx.MockTransport(lambda _: httpx.Response(200))
        ) as client:
            with self.assertRaisesRegex(video.SubmissionError, "inputs changed"):
                h3._submit(client, self.payload, self.task, "v1:other")

    def test_provider_failure_allows_a_new_task(self):
        service = H3Transport(self.folder)
        service.status = {"status": "failed", "error": "oom"}
        h3._write_task(self.task, "vid-1", self.version)
        with service.patch():
            with httpx.Client(base_url="http://h3.invalid") as client:
                with self.assertRaises(video.TaskFailedError):
                    h3._poll(client, "vid-1", self.task)
        self.assertFalse(self.task.is_file())

    def test_download_refuses_the_json_placeholder(self):
        def respond(request):
            return httpx.Response(200, content=b'{"status": "processing"}')

        with httpx.Client(base_url="http://h3.invalid", transport=httpx.MockTransport(respond)) as client:
            with self.assertRaisesRegex(RuntimeError, "not an mp4"):
                h3._download(client, "vid-1", self.folder / "raw.mp4")


class RenderTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.proxy = make_video(self.folder / "proxy.mp4", CLIP_FRAMES)
        self.reference = self.folder / "reference.png"
        self.reference.write_bytes(b"\x89PNG\r\n\x1a\nimage-bytes")
        self.identity = self.folder / "sheet.png"
        self.identity.write_bytes(b"\x89PNG\r\n\x1a\nsheet-bytes")
        self.output = self.folder / "video.mp4"
        self.settings = Settings(
            video_backend="h3", h3_model=MODEL, h3_base_url="http://h3.invalid", shot_seconds=5
        )

    def test_one_window_joins_the_contract_and_conditions_follow_the_prompt_order(self):
        service = H3Transport(self.folder)
        with service.patch():
            result = video.generate(
                self.settings,
                proxy=self.proxy,
                reference=self.reference,
                prompt="A robot waters a flower",
                output=self.output,
                identity=[self.identity],
                seed=7,
            )
        self.assertEqual(result.backend, "h3")
        self.assertFalse(result.degraded)
        check_video(self.output, frames=CLIP_FRAMES)
        payload = service.payloads[0]
        self.assertEqual(payload["model"], MODEL)
        self.assertEqual(payload["task"], "ref2va")
        self.assertEqual(payload["seed"], 7)
        self.assertEqual(payload["num_inference_steps"], 24)
        self.assertEqual(payload["target"]["short_edge"], 768)
        conditions = payload["conditions"]
        self.assertEqual([c["type"] for c in conditions], ["image", "image", "video"])
        self.assertTrue(all(c["uri"].startswith("data:") for c in conditions))
        self.assertIn(base64.b64encode(self.reference.read_bytes()).decode(), conditions[0]["uri"])
        self.assertIn(base64.b64encode(self.identity.read_bytes()).decode(), conditions[1]["uri"])
        self.assertFalse((self.folder / "video.h3windows").exists())

    def test_finished_windows_are_not_submitted_twice(self):
        service = H3Transport(self.folder)
        timing = shot_timing(10)
        settings = Settings(
            video_backend="h3", h3_model=MODEL, h3_base_url="http://h3.invalid", shot_seconds=10
        )
        proxy = make_video(self.folder / "two-window.mp4", timing.frames)
        output = self.folder / "two.mp4"

        def generate(text="unchanged"):
            return video.generate(settings, proxy=proxy, reference=self.reference, prompt=text, output=output)

        render = h3._render_window

        def interrupt(client, settings, **kwargs):
            if kwargs["window"] == 1:
                raise KeyboardInterrupt
            return render(client, settings, **kwargs)

        with service.patch():
            with patch.object(h3, "_render_window", interrupt), self.assertRaises(KeyboardInterrupt):
                generate()
            self.assertEqual(service.calls.count("/v1/videos"), 1)
            with self.assertRaisesRegex(video.SubmissionError, "inputs changed"):
                generate("changed")
            generate()
        self.assertEqual(service.calls.count("/v1/videos"), 2)
        check_video(output, frames=timing.frames)

    def test_poll_retry_keeps_task_and_seed(self):
        from worldmax.agents.video_producer import agent
        from types import SimpleNamespace

        service = H3Transport(self.folder)
        job = SimpleNamespace(shot_dir=lambda _: self.folder)
        (self.folder / "reference_record.json").write_text(
            json.dumps({"identity": [{"sheet": str(self.identity)}]})
        )
        with (
            service.patch(),
            patch.object(agent, "prompt_for", return_value="test"),
            patch.object(h3, "_poll", side_effect=[video.RetryableError("timeout"), None]) as poll,
        ):
            agent.VideoWorker(self.settings).render(job, {"idx": 0})
        self.assertEqual(service.calls.count("/v1/videos"), 1)
        self.assertEqual([c.args[1] for c in poll.call_args_list], ["vid-1", "vid-1"])

    def test_legacy_api_cache(self):
        from worldmax.agents.video_producer import agent
        from worldmax.core.fingerprint import fingerprint, shot_inputs
        from types import SimpleNamespace

        job = SimpleNamespace(shot_dir=lambda _: self.folder)
        shot = {"idx": 0}
        self.output.write_bytes(self.proxy.read_bytes())
        version = fingerprint([shot_inputs(shot), "", "", None], [self.proxy, self.reference])
        (self.folder / "video.json").write_text(
            json.dumps({"backend": "api", "keyframes": False, "inputVersion": version})
        )
        with patch.object(video, "generate", side_effect=AssertionError("cache miss")):
            agent.VideoWorker(Settings(shot_seconds=5)).render(job, shot)
            with self.assertRaises(agent.InvalidClipError):
                agent.VideoWorker(self.settings).render(job, shot)
            self.reference.write_bytes(b"changed")
            with self.assertRaises(agent.InvalidClipError):
                agent.VideoWorker(Settings(shot_seconds=5)).render(job, shot)

    def test_generate_rejects_a_missing_model_or_bad_step_count(self):
        bad = Settings(video_backend="h3", h3_model="", shot_seconds=5)
        with self.assertRaisesRegex(ValueError, "WORLDMAX_H3_MODEL"):
            video.generate(bad, proxy=self.proxy, reference=self.reference, prompt="test", output=self.output)
        steps = Settings(video_backend="h3", h3_model=MODEL, h3_steps=99, shot_seconds=5)
        with self.assertRaisesRegex(ValueError, "WORLDMAX_H3_STEPS"):
            video.generate(
                steps, proxy=self.proxy, reference=self.reference, prompt="test", output=self.output
            )


class ConfigTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def load(self, bindings: dict) -> Settings:
        (self.root / ".env").write_text("".join(f"{k}='{v}'\n" for k, v in bindings.items()))
        return Settings.load(self.root)

    def test_h3_settings_are_checked_before_a_paid_call(self):
        self.assertEqual(Settings(video_backend="h3", h3_model=MODEL).gateway_checks()["H3 ref2va"], [])
        problems = Settings(video_backend="h3").gateway_problems()
        self.assertIn("Missing H3 ref2va settings", problems[0])
        self.assertIn("h3_model", problems[0])
        self.assertEqual(Settings(video_backend="h3", h3_model=MODEL).h3_endpoint, "http://127.0.0.1:30053")

    def test_invalid_backend_media_mode_and_endpoint_are_rejected(self):
        with self.assertRaises(ConfigError):
            self.load({"WORLDMAX_VIDEO_BACKEND": "bogus"})
        with self.assertRaisesRegex(ConfigError, "H3_MEDIA"):
            self.load({"WORLDMAX_H3_MEDIA": "inlinee"})
        with self.assertRaisesRegex(ConfigError, "WORLDMAX_H3_BASE_URL"):
            self.load({"WORLDMAX_VIDEO_BACKEND": "h3", "WORLDMAX_H3_BASE_URL": "127.0.0.1:30053"})
        self.assertEqual(
            self.load(
                {"WORLDMAX_VIDEO_BACKEND": "h3", "WORLDMAX_H3_MODEL": MODEL, "WORLDMAX_H3_STEPS": "12"}
            ).h3_steps,
            12,
        )

    def test_h3_steps_validated_before_rendering(self):
        for bad in ("0", "51"):
            with self.assertRaisesRegex(ConfigError, "WORLDMAX_H3_STEPS"):
                self.load({"WORLDMAX_H3_STEPS": bad})

    def test_pending_tasks_and_rebuild_scope(self):
        from worldmax.core.job import Job
        from worldmax.agents.video_producer import agent

        job = Job.create("fixture", outputs=self.root)
        scratch = job.shot_dir(0) / "video.h3windows"
        scratch.mkdir(parents=True)
        task = scratch / "clip_1.task.json"
        task.write_text('{"state":"unconfirmed"}')
        for stage in ("shots", "video"):
            with self.assertRaisesRegex(ValueError, "unresolved H3"):
                job.archive(stage)
        with self.assertRaisesRegex(video.SubmissionError, "H3 task"):
            agent.VideoWorker(Settings()).render(job, {"idx": 0})
        task.unlink()
        (scratch / "clip_0.mp4").touch()
        job.archive("video")
        self.assertFalse(scratch.exists())
        (job.shot_dir(0) / "video.task.json").write_text("{}")
        with self.assertRaisesRegex(video.SubmissionError, "API task"):
            agent.VideoWorker(Settings(video_backend="h3")).render(job, {"idx": 0})

    def test_cli_accepts_the_h3_backend(self):
        _, args = _parse_args(shlex.split('generate "an idea" --video-backend h3'))
        self.assertEqual(args.video_backend, "h3")

    def test_backend_identity_is_part_of_a_cached_clip_version(self):
        from worldmax.agents.video_producer.agent import _backend_identity
        from worldmax.core.fingerprint import fingerprint

        api = Settings(video_backend="api")
        served = Settings(video_backend="h3", h3_model=MODEL)
        self.assertNotEqual(
            fingerprint([_backend_identity(api)], [self._file()]),
            fingerprint([_backend_identity(served)], [self._file()]),
        )

    def _file(self):
        path = self.root / "worldmax-h3-identity"
        path.write_bytes(b"same input")
        return path


if __name__ == "__main__":
    unittest.main()
