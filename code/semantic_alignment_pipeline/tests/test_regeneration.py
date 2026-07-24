import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from semantic_alignment.io import read_jsonl, write_json, write_jsonl
from semantic_alignment.regeneration import (
    build_full_regeneration_tasks,
    prepare_current_caption_anchors,
)


class RegenerationTests(unittest.TestCase):
    def test_prepares_current_grouped_representatives_for_captioning(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "representatives.jsonl"
            output = root / "anchors.jsonl"
            write_jsonl(
                source,
                [
                    {
                        "cluster_id": cluster,
                        "desired_generated_count": 3,
                        "target_share": 0.5,
                        "representatives": [
                            {
                                "cluster_similarity": similarity,
                                "image_id": f"c{cluster}-r{rank}",
                                "image_path": f"/images/c{cluster}-r{rank}.jpg",
                            }
                            for rank, similarity in ((1, 0.8), (2, 0.9), (3, 0.7))
                        ],
                    }
                    for cluster in range(2)
                ],
            )
            report = prepare_current_caption_anchors(
                source,
                output,
                reference_count=10,
                expected_clusters=2,
                representatives_per_cluster=2,
                cluster_seed=7,
            )
            anchors = read_jsonl(output)
            self.assertEqual(report["records"], 4)
            self.assertEqual([row["image_id"] for row in anchors[:2]], ["c0-r2", "c0-r1"])
            self.assertTrue(all(row["semantic_reference_count"] == 10 for row in anchors))

    def test_builds_exact_category_generator_regeneration_tasks(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            prompts = root / "prompts.jsonl"
            routes = root / "routes.json"
            category_map = root / "category_map.json"
            quota = root / "quota.json"
            plan = root / "plan.json"
            templates = root / "templates.jsonl"
            output = root / "tasks.jsonl"
            report_dir = root / "report"

            prompt_rows = []
            route_rows = {}
            for cluster in range(3):
                for anchor in range(2):
                    variant = f"pv-c{cluster}-a{anchor}"
                    prompt_rows.append(
                        {
                            "prompt_catalog_id": "test-v2",
                            "prompt_variant_id": variant,
                            "prompt_group_id": f"group-c{cluster}-a{anchor}",
                            "semantic_cluster_id": cluster,
                            "caption_anchor_id": f"anchor-c{cluster}-a{anchor}",
                            "source_raise_image_id": f"real-c{cluster}-a{anchor}",
                            "requested_resolution": [1024, 768],
                            "requested_aspect_ratio": "4:3",
                            "orientation_policy": "landscape_locked",
                            "render_style_family": "photographic",
                        }
                    )
                    route_rows[variant] = {
                        "prompt_en_short": f"short {variant}",
                        "prompt_en_full": f"full {variant}",
                        "negative_prompt_en_short": "negative",
                        "negative_prompt_en_full": "negative",
                    }
            write_jsonl(prompts, prompt_rows)
            write_json(
                routes,
                {
                    "schema_version": "ai_prompt_route_catalog_v1",
                    "route_catalog_id": "test-routes",
                    "routes": route_rows,
                },
            )
            write_json(
                category_map,
                {
                    "categories": [
                        {"category_id": "cat_a", "label": "A"},
                        {"category_id": "cat_b", "label": "B"},
                    ],
                    "clusters": [
                        {"cluster_id": 0, "category_id": "cat_a"},
                        {"cluster_id": 1, "category_id": "cat_a"},
                        {"cluster_id": 2, "category_id": "cat_b"},
                    ],
                },
            )
            write_json(
                quota,
                {
                    "cluster_guidance": [
                        {"cluster_id": 0, "raise_count": 3},
                        {"cluster_id": 1, "raise_count": 1},
                        {"cluster_id": 2, "raise_count": 2},
                    ]
                },
            )
            write_json(
                plan,
                {
                    "plan_id": "test-full-v2",
                    "output_policy": {"target_t2i_records": 6},
                    "category_targets": {"cat_a": 4, "cat_b": 2},
                    "generator_category_targets": {
                        "gen_one_001": {"cat_a": 2, "cat_b": 1},
                        "gen_two_001": {"cat_a": 2, "cat_b": 1},
                    },
                    "generation_policy": {
                        "canonical_negative_prompt_text": "negative v2"
                    },
                },
            )
            write_jsonl(
                templates,
                [
                    {
                        "generator_id": "gen_one_001",
                        "prompt_routing_profile": "clip_t5_english",
                        "guidance": 1.0,
                    },
                    {
                        "generator_id": "gen_two_001",
                        "prompt_routing_profile": "native_single",
                        "guidance": 2.0,
                    },
                ],
            )

            report = build_full_regeneration_tasks(
                prompts,
                routes,
                category_map,
                quota,
                plan,
                templates,
                output,
                report_dir,
            )
            tasks = read_jsonl(output)
            self.assertEqual(report["records"], 6)
            self.assertEqual(Counter(row["generator_id"] for row in tasks), {"gen_one_001": 3, "gen_two_001": 3})
            self.assertEqual(Counter(row["semantic_category_id"] for row in tasks), {"cat_a": 4, "cat_b": 2})
            self.assertEqual(Counter(row["semantic_cluster_id"] for row in tasks), {0: 3, 1: 1, 2: 2})
            self.assertEqual(len({row["task_id"] for row in tasks}), 6)
            self.assertTrue(all(row["semantic_reference_count"] == 7844 for row in tasks))
            self.assertEqual(report["unique_prompt_groups"], 5)
            self.assertEqual(report["catalog_prompt_groups"], 6)
            parsed_report = json.loads(
                (report_dir / "task_construction_report.json").read_text()
            )
            self.assertEqual(parsed_report["unique_generation_request_ids"], 6)


if __name__ == "__main__":
    unittest.main()
