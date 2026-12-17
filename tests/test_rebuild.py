"""Offline regressions for the edit → preview → rebuild workflow."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from test_editor import make_job

from worldmax.app import editor, pipeline, rebuild
from worldmax.agents.script_writer import intake
from worldmax.core.config import Settings
from worldmax.core.jsonutil import read_json, write_json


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

    def test_optional_shot_fields_are_persisted(self):
        board = read_json(self.job.shots_path)
        for field in ("cast", "props", "dialogue"):
            del board["shots"][0][field]
        editor.save_storyboard(self.job, board)
        shot = read_json(self.job.shots_path)["shots"][0]
        for field in ("cast", "props", "dialogue"):
            self.assertEqual(shot[field], [])

    def test_world_rebuild_respects_storyboard_validity(self):
        job = self.job
        self.assertNotIn("storyboard", [s["stage"] for s in rebuild.plan(job, from_stage="world")["stages"]])
        chain = read_json(job.plot_chain_path)
        chain["script"]["globalLocations"][0]["name"] = "New location"
        for beat in chain["plots"]:
            beat["location"] = "New location"
        editor.save_chain(job, chain)
        result = rebuild.execute(job, {"all_stale": True})
        stages = [s["stage"] for s in result["stages"]]
        self.assertLess(stages.index("storyboard"), stages.index("world"))
        self.assertFalse(job.shots_path.exists())
        self.assertFalse(job.world_dir.exists())
        self.assertFalse(job.stale)

    def test_mixed_scopes_move_only_the_affected_files(self):
        job = self.job
        board = read_json(job.shots_path)
        board["shots"][0]["ffDesc"] = "Updated"
        editor.save_storyboard(job, board)
        job.mark_stale(["references", "video", "final"], "replacement", shots=[2])
        plan = rebuild.plan(job, all_stale=True)
        scopes = {s["stage"]: s.get("shots") for s in plan["stages"]}
        self.assertEqual(scopes, {"shots": [0], "references": [0, 2], "video": [0, 2], "final": None})
        self.assertEqual(plan["stages"], rebuild.execute(job, {"all_stale": True})["stages"])
        self.assertFalse(job.shot_dir(0).exists())
        self.assertTrue((job.shot_dir(1) / "video.mp4").exists())
        self.assertEqual(list(job.shot_dir(2).iterdir()), [job.shot_dir(2) / "proxy.mp4"])
        self.assertFalse(job.stale)

    def test_video_only_rebuild_skips_reference_images(self):
        job = self.job
        plan = rebuild.plan(job, video_shots=[1])
        scopes = {s["stage"]: s.get("shots") for s in plan["stages"]}
        self.assertEqual(scopes, {"video": [1], "final": None})
        self.assertEqual(plan["counts"]["image_calls"], 0)
        self.assertEqual(plan["counts"]["video_clips"], 1)
        self.assertEqual(rebuild.execute(job, {"videoShots": [1]})["stages"], plan["stages"])

    def test_proxy_continuity_is_distinct_from_video_anchors(self):
        job = self.job
        write_json(job.shot_dir(1) / "manifest.json", {"continuity": True})
        write_json(job.shot_dir(2) / "manifest.json", {"continuity": False})
        write_json(job.shot_dir(2) / "video.json", {"anchorAttached": True})
        plan = rebuild.execute(job, {"shots": [0]})
        self.assertEqual(plan["counts"]["shots_restaged"], 2)
        self.assertEqual(plan["counts"]["video_clips"], 3)
        self.assertFalse(job.shot_dir(1).exists())
        self.assertTrue((job.shot_dir(2) / "proxy.mp4").exists())
        self.assertFalse((job.shot_dir(2) / "video.mp4").exists())

    def test_only_attached_anchors_propagate_and_pending_tasks_block_every_move(self):
        job = self.job
        for idx in (1, 2):
            write_json(job.shot_dir(idx) / "video.json", {"anchorAttached": True})
        task = job.shot_dir(2) / "video.task.json"
        write_json(task, {"task_id": "pending"})
        with self.assertRaisesRegex(ValueError, "unresolved"):
            rebuild.execute(job, {"shots": [0]})
        self.assertTrue((job.shot_dir(0) / "video.mp4").exists())
        write_json(job.shot_dir(2) / "video.json", {"anchorAttached": False})
        plan = rebuild.execute(job, {"shots": [0]})
        self.assertEqual(plan["counts"]["video_clips"], 2)
        self.assertTrue((job.shot_dir(1) / "reference.png").exists())
        self.assertFalse((job.shot_dir(1) / "video.mp4").exists())
        self.assertTrue(task.exists())

    def test_two_beat_import_resumes_without_lowering_creation_minimum(self):
        bundle = editor.template({})["bundle"]
        chain = bundle["plotChain"]
        chain["plots"] = chain["plots"][:2]
        chain["relationships"] = chain["relationships"][:1]
        bundle["screenplay"]["scenes"] = bundle["screenplay"]["scenes"][:2]
        intake.import_bundle(self.job, bundle)
        self.assertEqual(pipeline.resolve_params(self.job.params, None)["plots"], 2)
        with self.assertRaises(ValueError):
            pipeline.resolve_params(None, {"plots": 2})

    def test_preflight_archive_and_execution_share_the_same_lock(self):
        job = self.job
        request = {"shots": [0], "revision": rebuild.plan(job, shots=[0])["revision"]}
        owners = []

        def check(*args):
            owners.append(job.running_pid)
            return []

        with patch.object(pipeline, "preflight", side_effect=check), patch.object(pipeline, "_stages", side_effect=check):
            pipeline.run(job=job, settings=Settings(), rebuild_request=request, on_rebuilt=check, report=lambda _: None)
        self.assertEqual(len(owners), 3)
        self.assertIsNotNone(owners[0])
        self.assertEqual(len(set(owners)), 1)
        self.assertFalse(job.lock_path.exists())

    def test_failed_rebuild_keeps_previous_film_available(self):
        job = self.job
        with patch.object(pipeline, "preflight", return_value=[]), \
                patch.object(pipeline, "_stages", side_effect=RuntimeError("interrupted")), \
                self.assertRaisesRegex(RuntimeError, "interrupted"):
            pipeline.run(job=job, settings=Settings(), rebuild_request={"shots": [0]}, report=lambda _: None)
        self.assertEqual(job.final_video_path.read_bytes(), b"final")
        archived = next((job.root / "archive").glob("*/final/final.mp4"))
        self.assertEqual(archived.read_bytes(), b"final")
        self.assertFalse(job.done("final"))

    def test_stale_preview_and_failed_preflight_do_not_archive(self):
        job = self.job
        request = {"shots": [0], "revision": rebuild.plan(job, shots=[0])["revision"]}
        kwargs = dict(job=job, settings=Settings(), rebuild_request=request, report=lambda _: None)
        with patch.object(pipeline, "preflight", return_value=["missing tool"]), self.assertRaises(RuntimeError):
            pipeline.run(**kwargs)
        self.assertTrue(job.final_video_path.exists())
        job.mark_stale(["video"], "another edit", shots=[1])
        with patch.object(pipeline, "preflight", return_value=[]), self.assertRaisesRegex(ValueError, "changed"):
            pipeline.run(**kwargs)
        self.assertFalse((job.root / "archive").exists())
        self.assertTrue(job.stale)
        self.assertFalse(job.lock_path.exists())
