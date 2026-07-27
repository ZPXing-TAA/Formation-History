from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter


ROOT = Path(__file__).resolve().parents[1]
RUNNER_PATH = ROOT / "scripts" / "fhv2_feasibility_v1" / "run.py"
CONFIG_PATH = ROOT / "configs" / "fhv2_p1_p9_feasibility_diagnostic_v1.json"
SPEC = importlib.util.spec_from_file_location("fhv2_feasibility_run", RUNNER_PATH)
assert SPEC and SPEC.loader
RUNNER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(RUNNER)


class FeasibilityRunnerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))

    def test_config_boundary_and_camera_roots(self) -> None:
        self.assertEqual(self.config["baseline"]["commit"], "337be40b777830bcac911d31391c3f4c6013604d")
        self.assertEqual(self.config["boundary"]["quota_credit"], 0)
        self.assertFalse(self.config["boundary"]["formal_admission"])
        self.assertFalse(self.config["boundary"]["best_of_allowed"])
        roots = [row["root_id"] for row in self.config["source_roots"]]
        self.assertEqual(len(roots), len(set(roots)))
        self.assertEqual(set(self.config["matched_semantic_plan"]["shared_parts"]), {2, 7, 8, 9})
        amendment = self.config["composite_amendment"]
        self.assertEqual(amendment["prior_sample_id"], "p9-three-source-candidate")
        self.assertFalse("best_of" in amendment)
        self.assertGreater(amendment["real"]["width"], self.config["composites"]["p9"]["real"]["width"])

    def test_init_boundary_is_compatible_with_current_qualification_tools(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / self.config["run_id"]
            RUNNER.init_root(root, self.config, CONFIG_PATH)
            marker = RUNNER.boundary(root, self.config["run_id"])
            self.assertTrue(marker["diagnostic_only"])
            qualification = json.loads(
                (root / "CONTROL" / "QUALIFICATION_ONLY_DO_NOT_PROMOTE.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertEqual(qualification["quota_credit"], 0)
            self.assertFalse(qualification["production_writeback_allowed"])

    def test_deterministic_compositor_replays_exactly(self) -> None:
        background = Image.new("RGB", (1024, 1024), (100, 120, 140))
        rgb = Image.new("RGB", (100, 60), (200, 20, 30))
        hard = Image.new("L", rgb.size, 255)
        alpha = hard.filter(ImageFilter.GaussianBlur(2.0))
        component = {
            "component_id": "unit",
            "source_type": "camera",
            "rgb": rgb,
            "hard": hard,
            "alpha": alpha,
            "width": 200,
            "x": 512,
            "y": 700,
            "luma_match": True,
        }
        first, first_layers, first_events = RUNNER.render_layers(
            background, [component], use_soft_alpha=True, add_shadow=True
        )
        second, second_layers, second_events = RUNNER.render_layers(
            background, [component], use_soft_alpha=True, add_shadow=True
        )
        self.assertEqual(first.tobytes(), second.tobytes())
        self.assertEqual(first_events, second_events)
        for name in first_layers:
            self.assertEqual(first_layers[name].tobytes(), second_layers[name].tobytes())

    def test_p9_tiny_visibility_threshold_is_exercised(self) -> None:
        background = Image.new("RGB", (1024, 1024), "white")
        rgb = Image.new("RGB", (200, 100), "blue")
        hard = Image.new("L", rgb.size, 255)
        component = {
            "component_id": "tiny",
            "source_type": "generator",
            "rgb": rgb,
            "hard": hard,
            "alpha": hard,
            "width": 42,
            "x": 512,
            "y": 700,
            "luma_match": False,
        }
        _, _, events = RUNNER.render_layers(
            background, [component], use_soft_alpha=True, add_shadow=True
        )
        self.assertLess(events[0]["visible_fraction"], 0.005)
        self.assertGreater(np.asarray(background).size, 0)

    def test_p6_qualification_ledger_rows_map_to_part_6(self) -> None:
        for stage in (
            "fresh_grounded_semantic_instance_to_M_causal",
            "p6_flux1_fill_four_operation_smoke",
        ):
            self.assertEqual(RUNNER.ledger_part({"stage": stage}), 6)
        with self.assertRaises(ValueError):
            RUNNER.ledger_part({"attempt_id": "unmapped"})


if __name__ == "__main__":
    unittest.main()
