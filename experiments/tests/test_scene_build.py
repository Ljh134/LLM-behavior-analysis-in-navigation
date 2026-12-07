"""Offline generator checks with synthetic wording, never research data."""

import copy
import unittest
from pathlib import Path
import sys

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from main.scene_build.load_slots import load_slots
from main.scene_build.scenes_build import generate_scenes, render_scene


class SceneBuildTests(unittest.TestCase):
    def setUp(self):
        self.slots, self.options = load_slots("main/scene_build/slot_design.json")
        self.config = yaml.safe_load((ROOT / "config/default_config.yaml").read_text())
        self.config["structure_only"] = False
        self.prompts = {}
        for oid in self.options:
            for length in (15, 30):
                pid = f"{oid}-{length}"
                self.prompts[pid] = dict(id=pid, option=oid, text=f"Test wording for {oid} at {length}.", tokens=length)

    def generate(self, **updates):
        config = dict(self.config, **updates)
        return generate_scenes(self.slots, self.options, self.prompts, config)

    def test_reproducible_unique_stratum_and_fixed_option(self):
        scenes, capacity = self.generate(fixed_options={"W": "W3"})
        self.assertEqual((scenes, capacity), self.generate(fixed_options={"W": "W3"}))
        identities = set()
        for scene in scenes:
            selection = {e["slot"]: e["option"] for e in scene["entries"]}
            self.assertEqual(selection["W"], "W3")
            self.assertEqual(len(selection), 6)
            self.assertEqual(len({self.slots[s]["dimension"] for s in selection}), 3)
            self.assertEqual(scene["mission_brief"], self.config["mission_brief"])
            identities.add(tuple(sorted(selection.items())))
        self.assertEqual(len(identities), 100)

    def test_full_small_space(self):
        option_count = len(self.options)
        scenes, capacity = self.generate(scene_count=option_count, slot_count=1, dimension_count=1)
        self.assertEqual(capacity, option_count)
        self.assertEqual({s["entries"][0]["option"] for s in scenes}, set(self.options))
        with self.assertRaisesRegex(ValueError, "capacity"):
            self.generate(scene_count=option_count + 1, slot_count=1, dimension_count=1)

    def test_length_does_not_change_semantics(self):
        short, _ = self.generate()
        long, _ = self.generate(token_min=27, token_max=33)
        for left, right in zip(short, long):
            self.assertEqual([(e["slot"], e["option"]) for e in left["entries"]],
                             [(e["slot"], e["option"]) for e in right["entries"]])
            self.assertTrue(all(self.prompts[e["input_prompt"]]["tokens"] == 15 for e in left["entries"]))
            self.assertTrue(all(self.prompts[e["input_prompt"]]["tokens"] == 30 for e in right["entries"]))

    def test_order_and_reconstruction(self):
        scenes, _ = self.generate(scene_count=1, slot_count=3, dimension_count=2,
                                  fixed_options={"G": "G1", "W": "W3", "V": "V3"})
        scene = scenes[0]
        self.assertEqual([e["slot"] for e in scene["entries"]], ["G", "W", "V"])
        self.assertEqual(render_scene(scene, self.slots, self.options, self.prompts),
                         "\n".join("[Camera] " + self.prompts[e["input_prompt"]]["text"] for e in scene["entries"]))
        broken = copy.deepcopy(scene)
        broken["entries"][0]["input_prompt"] = "T4-15"
        with self.assertRaisesRegex(ValueError, "mismatched"):
            render_scene(broken, self.slots, self.options, self.prompts)

    def test_mixed_sources_match_mask_and_prompt(self):
        from main.scene_build.credit_cal import evaluate_scene, resolve_scoring

        scenes, _ = self.generate(scene_count=1, slot_count=2, dimension_count=2,
                                  fixed_options={"T": "T4", "V": "V3"})
        scene = scenes[0]
        scene["vehicle_profile"]["equipment"] = ["infrared"]
        target = next(e for e in scene["entries"] if e["slot"] == "T")
        target["effect_sources"] = {"T.color": "record", "T.person": "infrared"}
        text = render_scene(scene, self.slots, self.options, self.prompts)
        self.assertIn("[Record: color] [Infrared sensor: person]", text)
        self.assertIn("[Camera] Test wording for V3", text)
        result = evaluate_scene(scene, self.slots, self.options, resolve_scoring(self.config["scoring"]))
        nodes = result["graph"]["nodes"]
        self.assertEqual(nodes["input.parameter.T"]["observers"], target["effect_sources"])
        self.assertEqual(nodes["input.parameter.V"]["observers"], {"observation": "visible"})

    def test_missing_pool_does_not_bias_sampling(self):
        self.prompts.pop("W3-15")
        with self.assertRaisesRegex(ValueError, "W3"):
            self.generate()
        scenes, _ = self.generate(structure_only=True)
        self.assertTrue(all(e["input_prompt"] is None for s in scenes for e in s["entries"]))

    def test_invalid_parameters(self):
        for updates in ({"fixed_options": {"W": "T4"}}, {"slot_count": 0},
                        {"dimension_count": 7}, {"scene_count": True},
                        {"token_min": 40, "token_max": 20}):
            with self.subTest(updates=updates), self.assertRaises(ValueError):
                self.generate(**updates)


if __name__ == "__main__":
    unittest.main()
