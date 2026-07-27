from __future__ import annotations

import unittest

from ai_root_pipeline.config import DEFAULT_REGISTRY, load_registry
from ai_root_pipeline.tasks import build_tasks


class TaskIdOffsetTest(unittest.TestCase):
    def test_task_and_request_offsets_are_independent(self) -> None:
        registry = load_registry(DEFAULT_REGISTRY)
        prompt = {
            "prompt_template_id": "pt_test",
            "prompt_variant_id": "pv_test",
            "prompt_group_id": "pgrp_test",
            "prompt_family": "test",
            "visual_domain": "photographic_test",
            "prompt_language": "en",
            "prompt_text": "A camera photograph of a table.",
            "negative_prompt_text": "illustration",
            "prompt_constraint_strength": "high",
            "text_rendering_expected": False,
            "requested_aspect_ratio": "4:3",
            "requested_resolution": [1024, 768],
            "camera_anchor_module": "test",
            "camera_anchor_card_id": "TEST",
            "content_anchor_variant_id": "test",
            "prompt_slot_variant": "test",
            "view_geometry_bucket": "base",
            "distance_bucket": "medium",
            "lens_feel_bucket": "normal",
            "exposure_feel_bucket": "normal",
            "orientation_policy": "landscape_locked",
            "slot_alignment_confidence": "semantic_cluster",
            "render_style_family": "photographic",
            "shortcut_risk_tag": "low",
            "content_density_bucket": "medium",
        }
        tasks = build_tasks(
            [prompt],
            registry,
            ["gen_qwen_image_2512_001"],
            base_seed=20260720,
            collection_date="20260720",
            start_index=90_000_001,
            request_start_index=900_001,
            sweep_override=1,
        )
        self.assertEqual(tasks[0]["task_id"], "air_pend_qwen_90000001")
        self.assertEqual(
            tasks[0]["generation_request_id"],
            "genreq_qwen_20260720_900001",
        )

    def test_request_offset_must_be_positive(self) -> None:
        registry = load_registry(DEFAULT_REGISTRY)
        with self.assertRaisesRegex(ValueError, "request_start_index"):
            build_tasks(
                [],
                registry,
                ["gen_flux1_dev_001"],
                base_seed=1,
                request_start_index=0,
            )


if __name__ == "__main__":
    unittest.main()
