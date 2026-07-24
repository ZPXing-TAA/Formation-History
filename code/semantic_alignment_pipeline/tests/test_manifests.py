from __future__ import annotations

import csv
import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from semantic_alignment.io import read_jsonl
from semantic_alignment.manifests import (
    build_generated_manifest,
    build_raise_manifest,
    build_task_manifest,
    combine_task_plans,
    materialize_selected_tasks,
    select_pilot_tasks,
)


class ManifestTests(unittest.TestCase):
    def test_generated_manifest_restores_semantic_lineage_from_response(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            asset = root / "ai_generated_root" / "production_pool" / "gen-a" / "sample.png"
            sidecar = asset.with_suffix(".json")
            response = root / "internal_logs" / "sample.response.json"
            asset.parent.mkdir(parents=True)
            response.parent.mkdir(parents=True)
            asset.touch()
            response.write_text(
                json.dumps(
                    {
                        "source_task": {
                            "task_id": "task-one",
                            "seed": 17,
                            "semantic_cluster_id": 9,
                            "caption_anchor_id": "raise-c09-a002",
                            "semantic_embedding_space": "Qwen3-VL-Embedding-2B",
                            "semantic_cluster_seed": 20260720,
                        }
                    }
                ),
                encoding="utf-8",
            )
            sidecar.write_text(
                json.dumps(
                    {
                        "relative_asset_path": asset.relative_to(root).as_posix(),
                        "raw_provider_response_ref": response.relative_to(root).as_posix(),
                        "generation_request_id": "request-one",
                        "generator_id": "gen-a",
                        "render_style_family": "photographic",
                    }
                ),
                encoding="utf-8",
            )
            output = root / "manifest.jsonl"

            report = build_generated_manifest(root, output)

            generated = read_jsonl(output)[0]
            self.assertEqual(report["records"], 1)
            self.assertEqual(generated["semantic_cluster_id"], 9)
            self.assertEqual(generated["caption_anchor_id"], "raise-c09-a002")
            self.assertEqual(generated["semantic_embedding_space"], "Qwen3-VL-Embedding-2B")
            self.assertEqual(generated["semantic_cluster_seed"], 20260720)

    def test_raise_manifest_normalizes_tags_and_uses_tiff(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tiff_root = root / "TIFF"
            tiff_root.mkdir()
            (tiff_root / "sample.TIF").touch()
            csv_path = root / "raise.csv"
            with csv_path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(
                    handle,
                    fieldnames=["File", "TIFF", "Device", "Keywords", "Image Size"],
                )
                writer.writeheader()
                writer.writerow(
                    {
                        "File": "sample",
                        "TIFF": "https://example.test/RAISE/TIFF/sample.TIF",
                        "Device": "Nikon D90",
                        "Keywords": "Indoor; Objects; indoor",
                        "Image Size": "L (4288 x 2848)",
                    }
                )
            output = root / "manifest.jsonl"
            report = build_raise_manifest(csv_path, tiff_root, output)
            record = read_jsonl(output)[0]
            self.assertEqual(report["records"], 1)
            self.assertEqual(record["native_tags"], ["indoor", "objects"])
            self.assertEqual(record["source_format"], "TIFF")
            self.assertFalse(record["raw_input_used"])
            self.assertEqual((record["width"], record["height"]), (4288, 2848))

    def test_task_manifest_excludes_nonphotographic_rows(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tasks = root / "tasks.jsonl"
            rows = [
                {
                    "generation_request_id": "photo-1",
                    "render_style_family": "photographic",
                    "prompt_text": "a camera photograph of a room",
                    "generator_id": "gen-a",
                },
                {
                    "generation_request_id": "graphic-1",
                    "render_style_family": "editorial_graphic",
                    "prompt_text": "an editorial illustration",
                    "generator_id": "gen-a",
                },
                {
                    "generation_request_id": "heldout-1",
                    "render_style_family": "photographic",
                    "prompt_text": "a held-out camera photograph",
                    "generator_id": "gen-heldout",
                    "role_bucket": "held_out_analysis_candidate",
                },
            ]
            tasks.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
            output = root / "manifest.jsonl"
            report = build_task_manifest(tasks, output)
            records = read_jsonl(output)
            self.assertEqual(report["records"], 1)
            self.assertEqual(records[0]["image_id"], "planned:photo-1")
            self.assertEqual(records[0]["candidate_modality"], "text")

    def test_materialize_selected_tasks_restores_original_record(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "tasks.jsonl"
            source_rows = [
                {"task_id": "one", "generation_request_id": "request-one"},
                {"task_id": "two", "generation_request_id": "request-two"},
            ]
            source.write_text(
                "".join(json.dumps(row) + "\n" for row in source_rows), encoding="utf-8"
            )
            selection = root / "selection.jsonl"
            selection.write_text(
                json.dumps(
                    {
                        "image_id": "planned:request-two",
                        "generation_request_id": "request-two",
                        "source_tasks_path": str(source),
                        "source_line_number": 2,
                        "cluster_id": 7,
                        "cluster_similarity": 0.81,
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            output = root / "materialized.jsonl"
            report = materialize_selected_tasks(selection, output)
            self.assertEqual(report["records"], 1)
            restored = read_jsonl(output)[0]
            self.assertEqual(restored["task_id"], "two")
            self.assertEqual(restored["semantic_cluster_id"], 7)
            self.assertEqual(restored["semantic_cluster_similarity"], 0.81)

    def test_combine_task_plans_checks_count_and_identifiers(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first = root / "first.jsonl"
            second = root / "second.jsonl"
            first.write_text(
                json.dumps({"task_id": "task-1", "generation_request_id": "request-1"}) + "\n",
                encoding="utf-8",
            )
            second.write_text(
                json.dumps({"task_id": "task-2", "generation_request_id": "request-2"}) + "\n",
                encoding="utf-8",
            )
            output = root / "combined.jsonl"
            report = combine_task_plans([first, second], output, expected_records=2)
            self.assertEqual(report["records"], 2)
            self.assertEqual(len(read_jsonl(output)), 2)

            second.write_text(
                json.dumps({"task_id": "task-1", "generation_request_id": "request-3"}) + "\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "duplicate task_id"):
                combine_task_plans([first, second], output)

    def test_select_pilot_tasks_matches_cluster_and_generator_quotas(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tasks_path = root / "tasks.jsonl"
            rows = []
            for cluster in range(2):
                for generator in ("gen-a", "gen-b"):
                    for seed in range(2):
                        rows.append(
                            {
                                "task_id": f"task-{cluster}-{generator}-{seed}",
                                "generation_request_id": f"request-{cluster}-{generator}-{seed}",
                                "semantic_cluster_id": cluster,
                                "generator_id": generator,
                                "prompt_group_id": f"group-{cluster}-{seed}",
                                "seed_index_in_group": seed + 1,
                            }
                        )
            tasks_path.write_text(
                "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
            )
            summary_path = root / "clusters.csv"
            with summary_path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=["cluster_id", "desired_count"])
                writer.writeheader()
                writer.writerows(
                    [{"cluster_id": 0, "desired_count": 3}, {"cluster_id": 1, "desired_count": 1}]
                )
            output = root / "pilot.jsonl"
            report = select_pilot_tasks(tasks_path, summary_path, output, desired_count=4)
            selected = read_jsonl(output)
            self.assertEqual(report["counts_by_generator"], {"gen-a": 2, "gen-b": 2})
            self.assertEqual(Counter(row["semantic_cluster_id"] for row in selected), {0: 3, 1: 1})

    def test_select_pilot_tasks_preserves_precomputed_exact_quotas(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tasks_path = root / "tasks.jsonl"
            rows = []
            for cluster in range(2):
                for generator in ("gen-a", "gen-b"):
                    for seed in range(6):
                        rows.append(
                            {
                                "task_id": f"task-{cluster}-{generator}-{seed}",
                                "generation_request_id": f"request-{cluster}-{generator}-{seed}",
                                "semantic_cluster_id": cluster,
                                "generator_id": generator,
                                "prompt_group_id": f"group-{cluster}-{seed % 3}",
                                "seed_index_in_group": seed + 1,
                            }
                        )
            tasks_path.write_text(
                "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
            )
            summary_path = root / "clusters.csv"
            with summary_path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=["cluster_id", "desired_count"])
                writer.writeheader()
                writer.writerows(
                    [{"cluster_id": 0, "desired_count": 5}, {"cluster_id": 1, "desired_count": 1}]
                )

            output = root / "pilot.jsonl"
            select_pilot_tasks(tasks_path, summary_path, output, desired_count=6)

            selected = read_jsonl(output)
            self.assertEqual(Counter(row["semantic_cluster_id"] for row in selected), {0: 5, 1: 1})
            cluster_zero_groups = {
                row["prompt_group_id"] for row in selected if row["semantic_cluster_id"] == 0
            }
            self.assertEqual(cluster_zero_groups, {"group-0-0", "group-0-1", "group-0-2"})

    def test_select_pilot_tasks_crosses_every_generator_within_clusters(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tasks_path = root / "tasks.jsonl"
            generators = [f"gen-{index}" for index in range(5)]
            rows = []
            for cluster in range(2):
                for generator in generators:
                    for anchor in range(3):
                        rows.append(
                            {
                                "task_id": f"task-{cluster}-{generator}-{anchor}",
                                "generation_request_id": f"request-{cluster}-{generator}-{anchor}",
                                "semantic_cluster_id": cluster,
                                "generator_id": generator,
                                "prompt_group_id": f"group-{cluster}-{anchor}",
                                "seed_index_in_group": 1,
                            }
                        )
            tasks_path.write_text(
                "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
            )
            summary_path = root / "clusters.csv"
            with summary_path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=["cluster_id", "desired_count"])
                writer.writeheader()
                writer.writerows(
                    [{"cluster_id": 0, "desired_count": 5}, {"cluster_id": 1, "desired_count": 5}]
                )

            output = root / "pilot.jsonl"
            select_pilot_tasks(tasks_path, summary_path, output, desired_count=10)

            selected = read_jsonl(output)
            for cluster in range(2):
                self.assertEqual(
                    {row["generator_id"] for row in selected if row["semantic_cluster_id"] == cluster},
                    set(generators),
                )


if __name__ == "__main__":
    unittest.main()
