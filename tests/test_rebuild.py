"""Offline regressions for the edit → preview → rebuild workflow."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from test_editor import make_job

from agents import editor, rebuild
from agents.script_writer import intake
from core.config import Settings
from core.jsonutil import read_json


class RebuildTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.job = make_job(Path(temp.name))

    def test_import_keeps_edited_chain_after_screenplay_invalidation(self):
        job = self.job
        intake.import_bundle(job, editor.template({})["bundle"])
        draft = read_json(job.plot_chain_path)
        draft["script"]["title"] = "Edited title"
        draft["plots"].append(dict(draft["plots"][-1], plotId=4))
        editor.save_chain(job, draft)
        saved = read_json(job.plot_chain_path)
        rebuild.execute(job, {"all_stale": True})
        intake.run(job, Settings())
        self.assertFalse(job.screenplay_path.exists())
        self.assertEqual(read_json(job.plot_chain_path), saved)
        self.assertEqual(job.meta["scriptMode"], "edited")
