"""Offline regression checks for the source launcher and its legacy forms."""
import io
import json
import os
import subprocess
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from worldmax.agents import pipeline
from worldmax.core.config import ROOT, Settings


class LauncherTests(TestCase):
    def test_help_and_version(self):
        for command, expected in [
            (["--help"], "generate"), (["--version"], "WorldMax "),
            (["web", "--help"], "--dev"), (["doctor", "--help"], "--video-backend"),
            (["generate", "--help"], "IDEA"), (["resume", "--help"], "--all-shots"),
        ]:
            with self.subTest(command=command):
                result = subprocess.run([ROOT / "worldmax", *command], check=True, timeout=15,
                                        env={**os.environ, "WORLDMAX_PYTHON": sys.executable},
                                        capture_output=True, text=True)
                self.assertIn(expected, result.stdout)

    def preview(self, *args):
        with patch.object(Settings, "load", return_value=Settings()), \
                patch.object(pipeline, "preflight", return_value=[]), redirect_stdout(io.StringIO()) as out:
            pipeline.main([*args, "--dry-run"])
        return json.loads(out.getvalue())["params"]

    def test_generate_and_legacy_idea(self):
        args = ["a new idea", "--shots-limit", "1", "--coder-auth", "subscription"]
        self.assertEqual(self.preview("generate", *args), self.preview(*args))
        with patch.object(pipeline, "run") as run, patch.object(Settings, "load", return_value=Settings()):
            pipeline.main(["generate", "resume"])
            self.assertEqual(run.call_args.args[0], "resume")
            self.assertIsNone(run.call_args.kwargs["job"])

    def test_resume_and_legacy_job(self):
        with TemporaryDirectory(prefix="test job ") as tmp:
            job = pipeline.create("test", outputs=Path(tmp), params={"shots_limit": 1})
            for command in ("resume", "--job"):
                args = [command, str(job.root)]
                self.assertEqual(self.preview(*args)["shots_limit"], 1)
                self.assertIsNone(self.preview(*args, "--all-shots")["shots_limit"])
                self.assertEqual(job.params["shots_limit"], 1)

    def test_invalid_commands_never_start_a_job(self):
        with patch.object(pipeline, "run") as run, redirect_stderr(io.StringIO()):
            for args in (["generate"], ["resume"], ["--job", "foo", "--create-only"], ["generate", "--job", "foo"],
                         ["resume", "dir", "--create-only"], ["generate", "idea", "--from", "world"],
                         ["resume", "dir", "--shots-limit", "1", "--all-shots"]):
                with self.subTest(args=args), self.assertRaises(SystemExit) as error:
                    pipeline.main(args)
                self.assertEqual(error.exception.code, 2)
            run.assert_not_called()
