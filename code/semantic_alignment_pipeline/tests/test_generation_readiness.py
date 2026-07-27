from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from semantic_alignment.generation_readiness import (
    ASSIGNMENT_SCHEMA,
    CATALOG_SCHEMA,
    GENERATION_TASK_SCHEMA,
    PROMPT_FAMILY_SCHEMA,
    READINESS_CONFIG_SCHEMA,
    build_generation_readiness_bundle,
)
from semantic_alignment.io import read_jsonl, sha256_file, write_json, write_jsonl


class GenerationReadinessTests(unittest.TestCase):
    def _build_fixture(self, root: Path) -> dict[str, Path]:
        assignments_path = root / "semantic_assignments.jsonl"
        assignments = []
        index = 0
        for cluster_id in range(2):
            for split in ("train", "train", "validation", "test"):
                dataset_id = "fivek" if index % 2 == 0 else "raise"
                assignments.append(
                    {
                        "schema_version": ASSIGNMENT_SCHEMA,
                        "prototype_index": index,
                        "semantic_group_id": f"{dataset_id}:group-{index}",
                        "lineage_root_id": f"{dataset_id}:root-{index}",
                        "dataset_id": dataset_id,
                        "split": split,
                        "cluster_id": cluster_id,
                        "cluster_cosine_similarity": 0.8,
                        "second_cluster_id": 1 - cluster_id,
                        "second_cluster_cosine_similarity": 0.7,
                        "assignment_margin": 0.1,
                        "scope_index": index,
                    }
                )
                index += 1
        write_jsonl(assignments_path, assignments)

        catalog_path = root / "catalog.json"
        clusters = []
        for cluster_id in range(2):
            clusters.append(
                {
                    "cluster_id": cluster_id,
                    "semantic_summary": f"Machine summary {cluster_id}.",
                    "scene_types": ["garden", "courtyard"],
                    "main_subjects": ["trees", "flowers"],
                    "activities": ["walking", "resting"],
                    "lighting": ["daylight", "soft shade"],
                    "composition": ["open view", "layered foreground"],
                    "review_image_count": 6,
                    "human_review_flags": [],
                }
            )
        write_json(
            catalog_path,
            {
                "schema_version": CATALOG_SCHEMA,
                "clusters": clusters,
            },
        )

        sheets = root / "sheets"
        sheets.mkdir()
        (sheets / "clusters-00-03.png").write_bytes(b"review-sheet")

        registry_path = root / "generators.json"
        registry_path.write_text(
            json.dumps(
                [
                    {
                        "generator_id": generator_id,
                        "model_code": f"m{position}",
                        "provider_name": "provider",
                        "model_family": "family",
                        "model_release_label": f"release-{position}",
                        "pipeline_class": "Pipeline",
                        "prompt_routing_profile": "native_single",
                        "default_generation": {"width": 64, "height": 64},
                        "torch_dtype": "float32",
                        "supports_negative_prompt": True,
                        "rights_snapshot_ref": "terms",
                        "redistribution_status": "internal_only",
                        "role_bucket": "production_pool",
                        "seed_control_level": "fully_reproducible",
                    }
                    for position, generator_id in enumerate(("gen-a", "gen-b"))
                ]
            ),
            encoding="utf-8",
        )

        config_path = root / "config.json"
        write_json(
            config_path,
            {
                "schema_version": READINESS_CONFIG_SCHEMA,
                "readiness_plan_id": "test-readiness-v1",
                "expected_clusters": 2,
                "input_binding": {
                    "assignments_sha256": sha256_file(assignments_path),
                    "catalog_sha256": sha256_file(catalog_path),
                },
                "evaluation_policy_assumption": {
                    "primary_test": "in_domain",
                    "vision_role": "external_ood",
                },
                "prompt_family_count_per_cluster": 4,
                "prompt_family_split_counts": {
                    "train": 2,
                    "validation": 1,
                    "test": 1,
                },
                "generator_ids": ["gen-a", "gen-b"],
                "reviewed_summaries": [
                    {
                        "cluster_id": cluster_id,
                        "machine_summary": f"Machine summary {cluster_id}.",
                        "reviewed_summary": f"Reviewed content {cluster_id}.",
                    }
                    for cluster_id in range(2)
                ],
                "review_notes": {},
                "prompt_component_overrides": {},
            },
        )
        return {
            "assignments": assignments_path,
            "catalog": catalog_path,
            "sheets": sheets,
            "registry": registry_path,
            "config": config_path,
        }

    def test_builds_exact_split_owned_dry_run_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paths = self._build_fixture(root)
            output_dir = root / "output"
            bundle = build_generation_readiness_bundle(
                paths["assignments"],
                paths["catalog"],
                paths["sheets"],
                paths["config"],
                paths["registry"],
                output_dir,
            )

            families = read_jsonl(output_dir / "prompt_families.jsonl")
            tasks = read_jsonl(output_dir / "generation_tasks.dry_run.jsonl")
            quotas = json.loads(
                (output_dir / "semantic_target_quotas.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertEqual(bundle["counts"]["clusters"], 2)
            self.assertEqual(bundle["counts"]["prompt_families"], 8)
            self.assertEqual(bundle["counts"]["generation_tasks"], 8)
            self.assertEqual(quotas["target_total"], 8)
            self.assertFalse(bundle["execution_authorized"])
            self.assertTrue(
                all(row["schema_version"] == PROMPT_FAMILY_SCHEMA for row in families)
            )
            self.assertTrue(
                all(row["schema_version"] == GENERATION_TASK_SCHEMA for row in tasks)
            )
            owner = {row["prompt_family_id"]: row["owner_split"] for row in families}
            self.assertTrue(
                all(owner[row["prompt_family_id"]] == row["split"] for row in tasks)
            )
            self.assertEqual(len({row["seed_uint32"] for row in tasks}), len(tasks))

    def test_rejects_modified_assignment_input(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paths = self._build_fixture(root)
            with paths["assignments"].open("a", encoding="utf-8") as handle:
                handle.write("\n")
            with self.assertRaisesRegex(ValueError, "assignments SHA-256 differs"):
                build_generation_readiness_bundle(
                    paths["assignments"],
                    paths["catalog"],
                    paths["sheets"],
                    paths["config"],
                    paths["registry"],
                    root / "output",
                )


if __name__ == "__main__":
    unittest.main()
