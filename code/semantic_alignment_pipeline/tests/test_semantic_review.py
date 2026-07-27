from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from semantic_alignment.io import read_jsonl, sha256_file, write_json, write_jsonl
from semantic_alignment.semantic_review import (
    SUMMARY_INSTRUCTION,
    build_candidate_cluster_catalog,
    build_semantic_review_manifest,
    parse_cluster_summary,
)


class SemanticReviewTests(unittest.TestCase):
    def _fixture(self, root: Path) -> tuple[Path, Path]:
        plan = root / "plan"
        plan.mkdir()
        images = root / "images"
        images.mkdir()
        representatives = []
        manifest = []
        assignments = []
        index = 0
        for cluster in range(2):
            for source in ("fivek", "raise"):
                image_id = f"{source}:a{cluster:04d}" if source == "fivek" else f"raise:r{cluster}"
                group_id = f"semantic:{source}:{cluster}"
                image_path = images / f"{source}-{cluster}.jpg"
                image_path.write_bytes(f"fixture-{source}-{cluster}".encode())
                representatives.append(
                    {
                        "schema_version": "raise_fivek_semantic_representative_v1",
                        "representative_role": "audit_only_not_generation_prompt",
                        "representative_scope": source,
                        "rank": 1,
                        "cluster_id": cluster,
                        "semantic_group_id": group_id,
                        "lineage_root_id": image_id,
                        "dataset_id": source,
                        "split": "train" if cluster == 0 else "test",
                        "cluster_cosine_similarity": 0.9,
                        "generation_prompt_eligible": False,
                    }
                )
                manifest.append(
                    {
                        "schema_version": "semantic_embedding_input_manifest_v1",
                        "image_id": image_id,
                        "image_path": str(image_path.resolve()),
                        "proxy_sha256": sha256_file(image_path),
                        "dataset_id": source,
                        "semantic_group_id": group_id,
                        "split": "train" if cluster == 0 else "test",
                        "fit_weight": 1.0,
                        "camera_device_id": None,
                        "scene_id": None,
                        "lineage_manifest_sha256": "a" * 64,
                    }
                )
                assignments.append(
                    {
                        "schema_version": "raise_fivek_semantic_assignment_v1",
                        "cluster_id": cluster,
                        "dataset_id": source,
                        "split": "train" if cluster == 0 else "test",
                        "assignment_margin": 0.08 if cluster == 0 else 0.03,
                    }
                )
                index += 1
        representatives_path = plan / "semantic_representatives.jsonl"
        write_jsonl(representatives_path, representatives)
        assignments_path = plan / "semantic_assignments.jsonl"
        write_jsonl(assignments_path, assignments)
        distributions_path = plan / "semantic_distributions.json"
        by_source = {
            source: {"total": 2, "counts": [1, 1], "shares": [0.5, 0.5]}
            for source in ("fivek", "raise")
        }
        write_json(
            distributions_path,
            {
                "schema_version": "raise_fivek_semantic_distribution_v1",
                "cluster_count": 2,
                "by_source": by_source,
                "equal_source_mixture": {
                    "source_weights": {"fivek": 0.5, "raise": 0.5},
                    "shares": [0.5, 0.5],
                },
                "balanced_source_posterior_by_cluster": [
                    {
                        "cluster_id": cluster,
                        "fivek": 0.5,
                        "raise": 0.5,
                        "source_purity": 0.5,
                    }
                    for cluster in range(2)
                ],
            },
        )

        def identity(path: Path) -> dict[str, object]:
            return {
                "path": path.name,
                "sha256": sha256_file(path),
                "size_bytes": path.stat().st_size,
            }

        write_json(
            plan / "bundle_manifest.json",
            {
                "schema_version": "raise_fivek_semantic_plan_bundle_v1",
                "status": "complete",
                "output_fingerprint_sha256": "b" * 64,
                "plan_id": "fixture-plan",
                "outputs": {
                    "representatives": identity(representatives_path),
                    "assignments": identity(assignments_path),
                    "distributions": identity(distributions_path),
                },
                "quota_created": False,
                "generation_plan_created": False,
            },
        )
        embedding_manifest = root / "embedding.jsonl"
        write_jsonl(embedding_manifest, manifest)
        return plan, embedding_manifest

    def test_build_review_manifest_binds_lineage_and_hides_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plan, embedding_manifest = self._fixture(root)
            output = root / "review.jsonl"
            report_path = root / "review.report.json"
            report = build_semantic_review_manifest(
                plan,
                embedding_manifest,
                output,
                report_path,
                expected_clusters=2,
            )
            rows = read_jsonl(output)
            self.assertEqual(len(rows), 4)
            self.assertEqual(report["anchors_by_source"], {"fivek": 2, "raise": 2})
            self.assertFalse(report["metadata_visible_to_model"])
            self.assertEqual(
                {tuple(row["model_input_fields"]) for row in rows},
                {("image_pixels", "fixed_content_only_instruction")},
            )
            self.assertTrue(all(not row["generation_prompt_eligible"] for row in rows))

    def test_generation_eligible_representative_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plan, embedding_manifest = self._fixture(root)
            path = plan / "semantic_representatives.jsonl"
            rows = read_jsonl(path)
            rows[0]["generation_prompt_eligible"] = True
            write_jsonl(path, rows)
            bundle = json.loads((plan / "bundle_manifest.json").read_text())
            bundle["outputs"]["representatives"] = {
                "path": path.name,
                "sha256": sha256_file(path),
                "size_bytes": path.stat().st_size,
            }
            write_json(plan / "bundle_manifest.json", bundle)
            with self.assertRaisesRegex(ValueError, "eligible for generation prompts"):
                build_semantic_review_manifest(
                    plan,
                    embedding_manifest,
                    root / "review.jsonl",
                    root / "report.json",
                    expected_clusters=2,
                )

    def test_parse_cluster_summary_accepts_exact_content_schema(self) -> None:
        parsed = parse_cluster_summary(
            """```json
            {
              "semantic_summary": "People walking through urban streets at night.",
              "scene_types": ["urban streets"],
              "main_subjects": ["people", "buildings"],
              "activities": ["walking"],
              "settings": ["outdoors"],
              "lighting": ["night illumination"],
              "composition": ["wide street views"],
              "multimodal": false,
              "diversity_notes": "The examples vary in crowd density.",
              "confidence": "medium"
            }
            ```"""
        )
        self.assertEqual(parsed["confidence"], "medium")
        self.assertFalse(parsed["multimodal"])

    def test_parse_cluster_summary_rejects_provenance_shortcuts(self) -> None:
        value = {
            "semantic_summary": "Smartphone photos of streets.",
            "scene_types": ["streets"],
            "main_subjects": ["people"],
            "activities": [],
            "settings": ["outdoors"],
            "lighting": ["daylight"],
            "composition": ["wide views"],
            "multimodal": False,
            "diversity_notes": "Similar content.",
            "confidence": "high",
        }
        with self.assertRaisesRegex(ValueError, "forbidden provenance"):
            parse_cluster_summary(json.dumps(value))

    def test_build_candidate_catalog_joins_machine_summaries_and_plan_audit(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plan, _ = self._fixture(root)
            summaries_path = root / "summaries.jsonl"
            summaries = []
            for cluster in range(2):
                summaries.append(
                    {
                        "schema_version": "raise_fivek_machine_cluster_summary_v1",
                        "cluster_id": cluster,
                        "summary_status": "complete",
                        "review_status": "machine_draft_needs_human_review",
                        "semantic_summary": (
                            "People walking through a square."
                            if cluster == 0
                            else "Mountain landscapes under daylight."
                        ),
                        "scene_types": ["public square" if cluster == 0 else "mountains"],
                        "main_subjects": ["people" if cluster == 0 else "mountains"],
                        "activities": ["walking"] if cluster == 0 else [],
                        "settings": ["outdoors"],
                        "lighting": ["daylight"],
                        "composition": ["wide view"],
                        "multimodal": cluster == 0,
                        "diversity_notes": "Varied examples.",
                        "confidence": "high",
                        "review_image_count": 2,
                        "generation_prompt_eligible": False,
                    }
                )
            write_jsonl(summaries_path, summaries)
            summary_report_path = root / "summaries.report.json"
            write_json(
                summary_report_path,
                {
                    "schema_version": "raise_fivek_semantic_review_report_v1",
                    "status": "complete_machine_draft_needs_human_review",
                    "summary_output_sha256": sha256_file(summaries_path),
                    "complete_clusters": 2,
                    "failed_clusters": 0,
                },
            )
            catalog_path = root / "catalog.json"
            report_path = root / "catalog.report.json"
            report = build_candidate_cluster_catalog(
                plan,
                summaries_path,
                summary_report_path,
                catalog_path,
                report_path,
                expected_clusters=2,
            )
            catalog = json.loads(catalog_path.read_text())
            self.assertEqual(catalog["cluster_count"], 2)
            self.assertEqual(catalog["clusters"][0]["semantic_units"], 2)
            self.assertEqual(
                catalog["clusters"][1]["human_review_flags"],
                ["mean_assignment_margin_lt_0_05"],
            )
            self.assertEqual(report["multimodal_clusters"], 1)
            self.assertTrue(report["all_machine_confidences_high"])
            self.assertFalse(report["machine_confidence_calibrated"])

    def test_parse_cluster_summary_allows_generic_composition_language(self) -> None:
        value = {
            "semantic_summary": "People walking through a public square.",
            "scene_types": ["public square"],
            "main_subjects": ["people"],
            "activities": ["walking"],
            "settings": ["outdoors"],
            "lighting": ["daylight from multiple light sources"],
            "composition": ["low camera angle"],
            "multimodal": False,
            "diversity_notes": "Similar public scenes.",
            "confidence": "high",
        }
        parsed = parse_cluster_summary(json.dumps(value))
        self.assertEqual(parsed["composition"], ["low camera angle"])

    def test_instruction_contains_no_dataset_or_device_metadata(self) -> None:
        instruction = SUMMARY_INSTRUCTION.lower()
        for token in (
            "dataset",
            "camera",
            "device",
            "phone",
            "dslr",
            "split",
            "white balance",
            "real",
            "generated",
        ):
            self.assertNotIn(token, instruction)


if __name__ == "__main__":
    unittest.main()
