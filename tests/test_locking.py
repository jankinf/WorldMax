"""Exercise real file locks with temporary jobs and no external services."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from worldmax.agents import pipeline
from worldmax.core.job import JobBusyError


class LockTests(unittest.TestCase):
    def test_competing_run_and_editor_leave_files_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = pipeline.create("lock test", outputs=Path(tmp))
            job.final_dir.mkdir()
            job.final_video_path.touch()
            before = job.meta
            with job.exclusive(), patch.object(pipeline, "preflight", return_value=[]):
                with self.assertRaises(JobBusyError):
                    pipeline.run(job=job, from_stage="final", params={"shots_limit": 1})
                result = subprocess.run(
                    [sys.executable, "-m", "worldmax.agents.editor", "--job", str(job.root), "--action", "archive"],
                    input='{"shots":[0]}', text=True, capture_output=True, check=False)
                self.assertEqual(json.loads(result.stdout)["kind"], "conflict")
                self.assertEqual(job.running_pid, os.getpid())
                self.assertEqual(job.meta, before)
                self.assertTrue(job.final_video_path.exists())
            self.assertFalse(job.lock_path.exists())
            with job.exclusive():
                self.assertTrue(job.lock_path.exists())
