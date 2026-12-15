"""The first frame must be in the shot, even for fractional film times."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from worldmax.agents.world_coder import contract
from worldmax.agents.world_coder.agent import _prepare, _verify_shot_dispatch
from worldmax.core.config import CHROMIUM, ROOT
from worldmax.core.jsonutil import write_text
from worldmax.core.render import open_world


class ShotRuntimeTests(TestCase):
    def test_prepared_world_keeps_license_and_existing_page(self):
        with TemporaryDirectory() as folder:
            world = Path(folder)
            _prepare(world, 0.0, 5)
            self.assertEqual((world / "vendor/LICENSE.threejs").read_bytes(),
                             (ROOT / "LICENSES/ThreeJS-MIT.txt").read_bytes())
            page = world / "case/index.html"
            self.assertEqual(page.read_bytes(),
                             (ROOT / "src/worldmax/agents/world_coder/templates/index.template.html").read_bytes())
            page.write_text("custom", encoding="utf-8")
            _prepare(world, 5.0, 5)
            self.assertEqual(page.read_text(encoding="utf-8"), "custom")

    def test_offset_matches_generated_window(self):
        for seconds in (5, 10, 15):
            for idx in range(12):
                start, end = contract.shot_window(idx, seconds)
                settings = json.loads(json.dumps(contract.settings(start, seconds)))
                self.assertEqual(settings["timeOffset"], start)
                self.assertIn(f"window: [{start}, {end}]", contract.shots_index_js([idx], seconds))

    @skipUnless(CHROMIUM, "Set WORLDMAX_CHROMIUM to run the browser probe")
    def test_dispatch_before_shots_exist(self):
        with TemporaryDirectory() as folder:
            world = Path(folder)
            (world / "vendor").mkdir()
            case = world / "case"
            contract.write_generated(case, [], [])
            index = case / "shots/index.js"
            empty = index.read_bytes()
            write_text(world / "settings.json", json.dumps(contract.settings(shot_seconds=5)))
            page = case / "index.html"
            template = """<canvas></canvas><script type="module">
                import {shotModules} from './shots/index.js';
                for (const row of shotModules) row.module.build({});
                window.reconstruction = {
                    pause() {},
                    seek(t) {
                        for (const row of shotModules) {
                            const [a, b] = row.window;
                            if (a <= t && t < b) row.module.apply({}, t, t - a);
                        }
                    }
                };
            </script>"""
            write_text(page, template)
            _verify_shot_dispatch(world)
            for broken in ("row.apply?.({}, t, t - a)", "row.module.apply({}, t, t)"):
                write_text(page, template.replace("row.module.apply({}, t, t - a)", broken))
                with self.assertRaisesRegex(ValueError, "row.module.apply"):
                    _verify_shot_dispatch(world)
            self.assertEqual(empty, index.read_bytes())
            self.assertFalse((case / "shots/shot_001").exists())

    @skipUnless(CHROMIUM, "Set WORLDMAX_CHROMIUM to run the browser probe")
    def test_local_three_scene_without_an_http_server(self):
        with TemporaryDirectory() as folder:
            world = Path(folder)
            _prepare(world, 0.0, 5)
            write_text(world / "other.js", "export const value = 1;")
            write_text(world / "case/main.js", '''import * as THREE from "../vendor/three.module.js";
                const renderer = new THREE.WebGLRenderer();
                renderer.setSize(960, 544);
                document.body.appendChild(renderer.domElement);
                window.reconstruction = {pause(){}, seek(){renderer.clear();}};
            ''')
            with open_world(world) as stage:
                self.assertTrue(stage.capture(0))
                self.assertEqual(stage.page.evaluate("fetch('/other.js').then(r => r.status)"), 404)
