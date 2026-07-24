from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from semantic_alignment.detector_ready import (
    assign_lineage_safe_splits,
    build_detector_ready_dataset,
    center_crop_box,
    deduplicate_exact_images,
    largest_remainder_counts,
    merge_split_groups,
    opaque_sample_id,
    rebalance_semantic_diagnostic_capacity,
)
from semantic_alignment.io import read_jsonl, write_jsonl


class DetectorReadyTests(unittest.TestCase):
    def test_crop_box_converts_three_two_to_four_three(self) -> None:
        box = center_crop_box(4928, 3264, 1024, 768)
        self.assertEqual(box[1], 0)
        self.assertEqual(box[3], 3264)
        self.assertAlmostEqual((box[2] - box[0]) / (box[3] - box[1]), 4 / 3, places=3)
        self.assertEqual(center_crop_box(1024, 768, 1024, 768), (0, 0, 1024, 768))

    def test_opaque_ids_are_stable_and_hide_source_prefix(self) -> None:
        first = opaque_sample_id("raise:sample", "test-namespace")
        second = opaque_sample_id("raise:sample", "test-namespace")
        self.assertEqual(first, second)
        self.assertEqual(len(first), 32)
        self.assertNotIn("raise", first)

    def test_largest_remainder_split_is_exact(self) -> None:
        counts = largest_remainder_counts(8153)
        self.assertEqual(sum(counts.values()), 8153)
        self.assertEqual(counts, {"train": 6523, "validation": 815, "controlled_test": 815})

    def test_lineage_and_duplicate_groups_never_cross_splits(self) -> None:
        records = []
        for cluster in range(6):
            for group in range(4):
                lineage = f"cluster-{cluster}-group-{group}"
                for generator in ("a", "b"):
                    records.append(
                        {
                            "sample_id": f"t2i-{cluster}-{group}-{generator}",
                            "history_label": "text_to_image",
                            "semantic_cluster_id": cluster,
                            "lineage_group_id": lineage,
                            "generator_id": generator,
                            "camera_model": None,
                            "technical": {
                                "decoded_pixel_sha256": f"pixel-t2i-{cluster}-{group}-{generator}",
                                "average_hash_64": f"{cluster:016x}",
                                "difference_hash_64": f"{group * 10 + ord(generator):016x}",
                            },
                        }
                    )
            for index in range(12):
                records.append(
                    {
                        "sample_id": f"real-{cluster}-{index}",
                        "history_label": "real",
                        "semantic_cluster_id": cluster,
                        "lineage_group_id": f"real-{cluster}-{index}",
                        "generator_id": None,
                        "camera_model": "camera-a" if index % 2 else "camera-b",
                        "technical": {
                            "decoded_pixel_sha256": f"pixel-real-{cluster}-{index}",
                            "average_hash_64": f"{100 + cluster:016x}",
                            "difference_hash_64": f"{1000 + cluster * 20 + index:016x}",
                        },
                    }
                )
        report = merge_split_groups(records)
        split_report = assign_lineage_safe_splits(records, 17)
        groups = {}
        for record in records:
            groups.setdefault(record["lineage_group_id"], set()).add(record["split"])
        self.assertTrue(all(len(splits) == 1 for splits in groups.values()))
        self.assertGreater(report["lineage_unions"], 0)
        self.assertEqual(sum(sum(values.values()) for values in split_report["split_counts_by_label"].values()), len(records))

    def test_diagnostic_capacity_rebalance_preserves_real_split_totals(self) -> None:
        records = [
            {
                "sample_id": "t2i-a",
                "history_label": "text_to_image",
                "semantic_cluster_id": 0,
                "semantic_diagnostic_candidate": True,
                "split": "controlled_test",
                "split_group_id": "t2i-group-a",
            },
            {
                "sample_id": "t2i-b",
                "history_label": "text_to_image",
                "semantic_cluster_id": 0,
                "semantic_diagnostic_candidate": True,
                "split": "controlled_test",
                "split_group_id": "t2i-group-b",
            },
            {
                "sample_id": "real-target",
                "history_label": "real",
                "semantic_cluster_id": 0,
                "semantic_diagnostic_candidate": False,
                "split": "controlled_test",
                "split_group_id": "real-target",
            },
            {
                "sample_id": "real-return",
                "history_label": "real",
                "semantic_cluster_id": 1,
                "semantic_diagnostic_candidate": False,
                "split": "controlled_test",
                "split_group_id": "real-return",
            },
            {
                "sample_id": "real-incoming-a",
                "history_label": "real",
                "semantic_cluster_id": 0,
                "semantic_diagnostic_candidate": False,
                "split": "validation",
                "split_group_id": "real-incoming-a",
            },
            {
                "sample_id": "real-incoming-b",
                "history_label": "real",
                "semantic_cluster_id": 0,
                "semantic_diagnostic_candidate": False,
                "split": "validation",
                "split_group_id": "real-incoming-b",
            },
        ]
        before = {
            split: sum(
                row["history_label"] == "real" and row["split"] == split for row in records
            )
            for split in ("train", "validation", "controlled_test")
        }
        report = rebalance_semantic_diagnostic_capacity(records, "unit-test")
        after = {
            split: sum(
                row["history_label"] == "real" and row["split"] == split for row in records
            )
            for split in ("train", "validation", "controlled_test")
        }
        controlled_real_cluster_zero = sum(
            row["history_label"] == "real"
            and row["split"] == "controlled_test"
            and row["semantic_cluster_id"] == 0
            for row in records
        )
        self.assertEqual(report["swap_count"], 1)
        self.assertEqual(before, after)
        self.assertEqual(controlled_real_cluster_zero, 2)

    def test_exact_dedup_prefers_caption_anchor(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            records = []
            for sample_id, lineage in (
                ("unanchored", "real_instance:unanchored"),
                ("anchored", "caption_anchor:raise-c00-a001"),
            ):
                path = root / f"{sample_id}.jpg"
                path.write_bytes(b"test")
                records.append(
                    {
                        "sample_id": sample_id,
                        "source_image_id": sample_id,
                        "image_relpath": path.name,
                        "history_label": "real",
                        "semantic_cluster_id": 0,
                        "lineage_group_id": lineage,
                        "semantic_diagnostic_candidate": False,
                        "technical": {"decoded_pixel_sha256": "same-pixels"},
                    }
                )
            retained, excluded = deduplicate_exact_images(records, root, "unit-test")
            self.assertEqual([row["sample_id"] for row in retained], ["anchored"])
            self.assertEqual(excluded[0]["excluded_sample_id"], "unanchored")
            self.assertFalse((root / "unanchored.jpg").exists())

    def test_small_detector_ready_export(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            camera_manifest = root / "camera.jsonl"
            camera_assignments = root / "camera_assignments.jsonl"
            generated_manifest = root / "generated.jsonl"
            candidate_weights = root / "weights.jsonl"
            selected_candidates = root / "selected.jsonl"
            camera_rows = []
            assignment_rows = []
            for index in range(8):
                image_id = f"raise:{index}"
                path = root / f"real-{index}.tif"
                Image.new("RGB", (120, 80), (index * 10, 20, 30)).save(path)
                camera_rows.append(
                    {
                        "image_id": image_id,
                        "image_path": str(path),
                        "width": 120,
                        "height": 80,
                        "camera_model": "test-camera",
                        "native_tags": ["indoor"],
                    }
                )
                assignment_rows.append(
                    {
                        "image_id": image_id,
                        "cluster_id": 0,
                        "cluster_similarity": 0.9,
                    }
                )
            generated_rows = []
            weight_rows = []
            selected_rows = []
            for index in range(4):
                image_id = f"generated:{index}"
                path = root / f"generated-{index}.png"
                Image.new("RGB", (96, 72), (20, index * 20, 40)).save(path)
                sidecar = root / f"generated-{index}.json"
                sidecar.write_text(json.dumps({"actual_resolution": [96, 72]}))
                row = {
                    "image_id": image_id,
                    "image_path": str(path),
                    "sidecar_path": str(sidecar),
                    "source_raise_image_id": "raise:0",
                    "caption_anchor_id": "raise-c00-a001",
                    "prompt_group_id": "prompt-c00-a001",
                    "generator_id": "generator-a" if index % 2 else "generator-b",
                    "semantic_cluster_id": 0,
                }
                generated_rows.append(row)
                weight_rows.append(
                    {
                        "image_id": image_id,
                        "cluster_id": 0,
                        "cluster_similarity": 0.8,
                        "semantic_weight": 1.0,
                    }
                )
                if index < 2:
                    selected_rows.append(row)
            write_jsonl(camera_manifest, camera_rows)
            write_jsonl(camera_assignments, assignment_rows)
            write_jsonl(generated_manifest, generated_rows)
            write_jsonl(candidate_weights, weight_rows)
            write_jsonl(selected_candidates, selected_rows)

            report = build_detector_ready_dataset(
                camera_manifest_path=camera_manifest,
                camera_assignments_path=camera_assignments,
                generated_manifest_path=generated_manifest,
                candidate_weights_path=candidate_weights,
                selected_candidates_path=selected_candidates,
                output_root=root / "export",
                namespace="unit-test",
                width=80,
                height=64,
                workers=1,
                split_seed=7,
            )

            release = read_jsonl(root / "export/manifests/detector_samples.jsonl")
            internal = read_jsonl(root / "export/manifests/internal_lineage.jsonl")
            diagnostic = read_jsonl(
                root / "export/manifests/semantic_matched_diagnostic_subset.jsonl"
            )
            full_real = read_jsonl(root / "export/manifests/full_real_pool.jsonl")
            full_t2i = read_jsonl(root / "export/manifests/full_t2i_pool.jsonl")
            self.assertEqual(report["records"], 12)
            self.assertEqual(len(release), 12)
            self.assertEqual(len(internal), 12)
            self.assertEqual(len(diagnostic), 4)
            self.assertEqual(len(full_real), 8)
            self.assertEqual(len(full_t2i), 4)
            self.assertEqual(report["recommended_training_manifest"], str(root / "export/manifests/detector_samples.jsonl"))
            self.assertTrue(all((root / "export" / row["image_relpath"]).is_file() for row in release))
            self.assertTrue(all(row["technical"]["exif_field_count"] == 0 for row in internal))


if __name__ == "__main__":
    unittest.main()
