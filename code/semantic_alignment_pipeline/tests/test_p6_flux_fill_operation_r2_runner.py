from __future__ import annotations

import importlib.util
import json
import sys
import types
import unittest
from pathlib import Path

import numpy as np
from PIL import Image


ROOT = Path(__file__).resolve().parents[1]

if importlib.util.find_spec("torch") is None:
    sys.modules["torch"] = types.ModuleType("torch")


def load_script(name: str, relative: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load script: {relative}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


runner = load_script(
    "fhv2_run_p6_flux_fill_smoke",
    "scripts/fhv2_qualification_v1/run_p6_flux_fill_smoke.py",
)
preparer = load_script(
    "fhv2_prepare_p6_flux_fill_inputs",
    "scripts/fhv2_qualification_v1/prepare_p6_flux_fill_inputs.py",
)
reviewer = load_script(
    "fhv2_record_p6_flux_fill_agent_review",
    "scripts/fhv2_qualification_v1/record_p6_flux_fill_agent_review.py",
)


class P6FluxFillOperationR2RunnerTests(unittest.TestCase):
    def test_inner_transition_never_changes_outside_M(self) -> None:
        source_array = np.full((8, 8, 3), 17, dtype=np.uint8)
        raw_array = np.full((8, 8, 3), 231, dtype=np.uint8)
        mask_array = np.zeros((8, 8), dtype=np.uint8)
        mask_array[2:6, 2:6] = 255
        restored, alpha = runner.inner_transition_restore(
            Image.fromarray(source_array, "RGB"),
            Image.fromarray(raw_array, "RGB"),
            Image.fromarray(mask_array, "L"),
            width_px=2,
        )
        restored_array = np.asarray(restored)
        outside = mask_array == 0
        self.assertTrue(np.array_equal(restored_array[outside], source_array[outside]))
        self.assertTrue(np.all(np.asarray(alpha)[outside] == 0))
        self.assertGreater(int(restored_array[3, 3, 0]), int(restored_array[2, 2, 0]))

    def test_outside_identity_is_not_a_human_review_dimension(self) -> None:
        self.assertNotIn("outside_M_identity", reviewer.REQUIRED_DIMENSIONS)

    def test_r3_review_summary_does_not_restate_run06_verdict(self) -> None:
        self.assertNotIn("replace-r2", reviewer.FINAL_SUMMARY)
        self.assertIn("逐 cell", reviewer.FINAL_SUMMARY)

    def test_r2_recipe_versions_are_distinct(self) -> None:
        payload = json.loads(
            (
                ROOT.parents[1]
                / "archive"
                / "configs"
                / "semantic_alignment_legacy"
                / "p6_flux1_fill_operation_recipes_v2.json"
            ).read_text(encoding="utf-8")
        )
        recipes = runner.operation_recipe_map(payload)
        versions = {row["recipe_version"] for row in recipes.values()}
        self.assertEqual(len(versions), 4)

    def test_r3_recipe_versions_are_distinct_and_prompts_do_not_say_mask(self) -> None:
        recipes_payload = json.loads(
            (ROOT / "configs/p6_flux1_fill_operation_recipes_v3.json").read_text(
                encoding="utf-8"
            )
        )
        inputs_payload = json.loads(
            (ROOT / "configs/p6_flux1_fill_smoke_inputs_v3.json").read_text(
                encoding="utf-8"
            )
        )
        recipes = runner.operation_recipe_map(recipes_payload)
        self.assertEqual(len({row["recipe_version"] for row in recipes.values()}), 4)
        for case in inputs_payload["cases"]:
            tokens = {
                token.strip(".,;:!?()[]{}\"'").lower()
                for token in case["prompt"].split()
            }
            self.assertNotIn("mask", tokens)
            self.assertNotIn("masks", tokens)
            if case["operation_family"] == "entity_remove":
                self.assertTrue(set(case["removed_entity_terms"]).isdisjoint(tokens))

    def test_delta_candidate_keeps_raw_low_threshold_support(self) -> None:
        source = np.zeros((10, 10, 3), dtype=np.uint8)
        output = np.zeros_like(source)
        output[:, :, 0] = np.arange(100, dtype=np.uint8).reshape(10, 10)
        causal = np.full((10, 10), 255, dtype=np.uint8)
        low, high, display, _, stats = runner.delta_candidates(
            Image.fromarray(source, "RGB"),
            Image.fromarray(output, "RGB"),
            Image.fromarray(causal, "L"),
        )
        self.assertEqual(int((np.asarray(low) > 0).sum()), 90)
        self.assertEqual(int((np.asarray(high) > 0).sum()), 41)
        self.assertEqual(stats["stored_S_candidate_channel"], "raw_low_threshold_no_morphology")
        self.assertAlmostEqual(stats["high_confidence_fraction_of_M"], 0.41)
        self.assertNotEqual(int((np.asarray(display) > 0).sum()), 90)

    def test_segmentation_retries_low_scoring_primary_proposal(self) -> None:
        class Predictor:
            def set_image(self, image):
                self.image = image

            def predict(self, *, box, **_):
                left = int(box[0, 0])
                masks = np.zeros((3, 8, 8), dtype=np.uint8)
                masks[:, 1:7, 1:7] = 1
                scores = np.array([0.4, 0.3, 0.2]) if left == 0 else np.array([0.85, 0.5, 0.1])
                return masks, scores, None

        detections = [
            {"score": 0.95, "box_xyxy": [0, 0, 4, 4], "label": "target"},
            {"score": 0.80, "box_xyxy": [1, 1, 5, 5], "label": "target"},
        ]
        selected, _, score, _, attempts = preparer.segment_with_proposal_fallback(
            Image.new("RGB", (8, 8), "black"),
            detections,
            {"kind": "rank", "value": 1},
            Predictor(),
            max_attempts=3,
            retry_reference=0.70,
        )
        self.assertIs(selected, detections[1])
        self.assertEqual(score, 0.85)
        self.assertEqual(len(attempts), 2)
        self.assertFalse(attempts[0]["selected"])
        self.assertTrue(attempts[1]["selected"])

    def test_frame_margin_uses_nearest_canvas_edge(self) -> None:
        self.assertEqual(preparer.frame_margin((20, 30, 900, 980)), 20)
        self.assertEqual(preparer.frame_margin(None), 0)


if __name__ == "__main__":
    unittest.main()
