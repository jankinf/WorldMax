"""Exercise interrupted and explicitly rebuilt jobs without any remote calls."""
from tempfile import TemporaryDirectory
from unittest import TestCase

from core.job import Job
from core.jsonutil import write_json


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
