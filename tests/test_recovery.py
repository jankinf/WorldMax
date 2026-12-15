"""Exercise interrupted and explicitly rebuilt jobs without any remote calls."""
from tempfile import TemporaryDirectory
from unittest import TestCase

from worldmax.core.job import Job
from worldmax.core.jsonutil import write_json


class RecoveryTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.job = Job.create("offline", outputs=tmp.name)
        self.first, self.second = [self.job.shot_dir(idx) for idx in range(2)]
        for folder in (self.first, self.second):
            folder.mkdir(parents=True)
            for name in ("reference_last.png", "reference_last_prompt.txt", "sheet_prop_1.png",
                         "last_frame.png", "proxy.mp4", "video.mp4"):
                (folder / name).touch()
            write_json(folder / "video.task.json", {"task_id": "done", "url": "https://example.invalid"})

    def test_stage_rebuild_scope(self):
        backup = self.job.archive("video")
        for name in ("last_frame.png", "video.task.json", "video.mp4"):
            self.assertFalse((self.first / name).exists())
            self.assertTrue((backup / "shots/shot_000" / name).is_file())
        self.assertTrue((self.first / "reference_last.png").exists())
        self.job.archive("references")
        self.assertEqual(list(self.first.iterdir()), [self.first / "proxy.mp4"])

    def test_pending_tasks_block_before_any_mutation(self):
        write_json(self.second / "video.task.json", {"task_id": "pending"})
        before = sorted(self.job.root.rglob("*"))
        for rebuild in (lambda: self.job.archive("script"), lambda: self.job.archive("video"),
                        lambda: self.job.archive_shots([0, 1], media=True)):
            with self.assertRaisesRegex(ValueError, "shot_001"):
                rebuild()
            self.assertEqual(sorted(self.job.root.rglob("*")), before)
        self.job.archive_shots([0], media=True)
        self.assertEqual(list(self.first.iterdir()), [self.first / "proxy.mp4"])
        self.assertTrue((self.second / "video.task.json").exists())
        self.assertTrue((self.second / "last_frame.png").exists())

    def test_cache_validation_and_local_last_frame_recovery(self):
        import subprocess
        from unittest.mock import patch
        from worldmax.agents.video_producer.agent import VideoWorker
        from worldmax.core.config import FFMPEG, Settings

        clip = self.first / "video.mp4"
        last = self.first / "last_frame.png"
        last.unlink()
        worker = VideoWorker(Settings(shot_seconds=5), lambda _: None)
        with patch("worldmax.backends.video.generate") as generate:
            subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i",
                            "color=size=960x544:rate=24", "-frames:v", "121",
                            "-c:v", "libx264", "-movflags", "+faststart", str(clip)], check=True)
            original = clip.read_bytes()
            before = clip.stat().st_mtime_ns
            worker.render(self.job, {"idx": 0})
            self.assertGreater(last.stat().st_size, 0)
            self.assertEqual(clip.stat().st_mtime_ns, before)
            for seconds, content in ((10, original), (5, b""), (5, original[:len(original) // 2])):
                worker.settings.shot_seconds = seconds
                clip.write_bytes(content)
                with self.assertRaisesRegex(ValueError, "cached shot 000"):
                    worker.render(self.job, {"idx": 0})
                self.assertEqual(clip.read_bytes(), content)
            generate.assert_not_called()

    def test_changed_cached_inputs_block_automatic_reuse(self):
        from unittest.mock import patch
        from worldmax.agents.world_coder.agent import WorldError, code_shot
        from worldmax.agents.video_producer.agent import InvalidClipError, VideoWorker
        from worldmax.core.config import Settings
        from worldmax.core.fingerprint import fingerprint, shot_inputs

        folder = self.first
        shot = {"idx": 0, "ffDesc": "before"}
        write_json(folder / "manifest.json", {"inputVersion": fingerprint([0, shot_inputs(shot), 10])})
        with self.assertRaisesRegex(WorldError, "changed"):
            code_shot(self.job, None, [dict(shot, ffDesc="after")], 0, Settings())
        ref = folder / "reference.png"
        ref.write_bytes(b"old")
        version = fingerprint([shot_inputs(shot), "", "", None], [folder / "proxy.mp4", ref])
        write_json(folder / "video.json", {"inputVersion": version, "keyframes": False})
        ref.write_bytes(b"new")
        with patch("worldmax.backends.video.generate") as generate, self.assertRaises(InvalidClipError):
            VideoWorker(Settings()).render(self.job, shot)
        generate.assert_not_called()

    def test_expanding_a_trial_resets_only_range_dependent_stages(self):
        job = self.job
        job.update_params({"shots_limit": 1})
        downstream = ("shots", "references", "video", "final")
        for stage in ("world", "assets", *downstream):
            job.mark(stage)
        job.update_params({"shots_limit": None})
        self.assertTrue(job.done("world") and job.done("assets"))
        self.assertTrue((self.first / "video.mp4").exists())
        self.assertFalse(any(job.done(stage) for stage in downstream))
        for stage in downstream:
            job.stage_begin(stage)
            job.progress(stage, 1, 3)
            self.assertFalse(job.done(stage))
            self.assertEqual(job.status["stage"], stage)
            job.stage_failed(stage, "interrupted")
            self.assertFalse(job.done(stage))
            job.stage_begin(stage)
            self.assertNotIn("progress", job.meta["stages"][stage])
            job.progress(stage, 2, 3)
            job.mark(stage, done=3, total=3)
        self.assertTrue(all(job.done(stage) for stage in downstream))
        job.progress("video", 1, 3)
        self.assertFalse(job.done("video"))
