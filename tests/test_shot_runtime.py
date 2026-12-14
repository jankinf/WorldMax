"""The first frame must be in the shot, even for fractional film times."""
import json
from unittest import TestCase

from agents.world_coder import contract


class ShotRuntimeTests(TestCase):
    def test_offset_matches_generated_window(self):
        for seconds in (5, 10, 15):
            for idx in range(12):
                start, end = contract.shot_window(idx, seconds)
                settings = json.loads(json.dumps(contract.settings(start, seconds)))
                self.assertEqual(settings["timeOffset"], start)
                self.assertIn(f"window: [{start}, {end}]", contract.shots_index_js([idx], seconds))
