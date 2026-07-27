from __future__ import annotations

import csv
import json
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from semantic_alignment.io import read_jsonl
from semantic_alignment.manifests import (
    FODB_PROVENANCE_BRANCHES,
    _fivek_camera_metadata,
    build_fivek_manifest,
    build_fodb_manifest,
    build_generated_manifest,
    build_raise_manifest,
    build_raise_nef_manifest,
    build_task_manifest,
    combine_task_plans,
    materialize_selected_tasks,
    select_pilot_tasks,
)


class ManifestTests(unittest.TestCase):
    def test_fivek_camera_metadata_deduplicates_make_and_scopes_rawpy_dimensions(self) -> None:
        exif_image = MagicMock()
        exif_image.getexif.return_value = {
            271: "CANON",
            272: "Canon EOS 5D Mark II",
            50708: "Canon EOS 5D Mark II",
        }
        image_open = MagicMock()
        image_open.return_value.__enter__.return_value = exif_image

        raw_source = MagicMock()
        raw_source.sizes = SimpleNamespace(
            width=5616,
            height=3744,
            raw_width=5792,
            raw_height=3804,
        )
        fake_rawpy = SimpleNamespace(__version__="0.27.0", imread=MagicMock())
        fake_rawpy.imread.return_value.__enter__.return_value = raw_source

        with patch("PIL.Image.open", image_open), patch.dict(
            sys.modules, {"rawpy": fake_rawpy}
        ):
            metadata = _fivek_camera_metadata(Path("a0001-sample.dng"))

        self.assertEqual(metadata["camera_model"], "Canon EOS 5D Mark II")
        self.assertIsNone(metadata["width"])
        self.assertIsNone(metadata["height"])
        self.assertEqual(
            (metadata["rawpy_visible_width"], metadata["rawpy_visible_height"]),
            (5616, 3744),
        )
        self.assertEqual(metadata["rawpy_version"], "0.27.0")
        self.assertEqual(
            (metadata["raw_storage_width"], metadata["raw_storage_height"]),
            (5792, 3804),
        )

    def test_raise_nef_manifest_uses_raw_branch_without_double_counting(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            nef_root = root / "NEF"
            nef_root.mkdir()
            (nef_root / "sample.NEF").write_bytes(b"raw")
            csv_path = root / "raise.csv"
            with csv_path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(
                    handle,
                    fieldnames=["File", "NEF", "Device", "Keywords", "Image Size"],
                )
                writer.writeheader()
                writer.writerow(
                    {
                        "File": "sample",
                        "NEF": "https://example.test/RAISE/NEF/sample.NEF",
                        "Device": "Nikon D90",
                        "Keywords": "Outdoor",
                        "Image Size": "L (4288 x 2848)",
                    }
                )
            output = root / "manifest.jsonl"

            report = build_raise_nef_manifest(csv_path, nef_root, output)
            record = read_jsonl(output)[0]

            self.assertEqual(report["records"], 1)
            self.assertEqual(record["source_format"], "NEF")
            self.assertTrue(record["raw_input_used"])
            self.assertEqual(record["content_group_id"], "raise:sample")
            self.assertEqual(record["source_size_bytes"], 3)

    def test_fivek_manifest_requires_complete_unique_id_coverage(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first = root / "HQa1to700" / "photos" / "a0001-first.dng"
            second = root / "HQa1to700" / "photos" / "a0002-second.DNG"
            first.parent.mkdir(parents=True)
            first.write_bytes(b"one")
            second.write_bytes(b"two")
            output = root / "manifest.jsonl"

            report = build_fivek_manifest(root, output, expected_records=2)
            records = read_jsonl(output)

            self.assertEqual(report["records"], 2)
            self.assertEqual([record["image_id"] for record in records], ["fivek:a0001", "fivek:a0002"])
            self.assertTrue(all(record["raw_input_used"] for record in records))
            self.assertTrue(all(record["source_format"] == "DNG" for record in records))

            duplicate = root / "HQa1to700" / "photos" / "a0001-duplicate.dng"
            duplicate.write_bytes(b"duplicate")
            with self.assertRaisesRegex(ValueError, "duplicate FiveK IDs"):
                build_fivek_manifest(root, output, expected_records=2)

    def test_fivek_manifest_checks_id_set_even_when_count_matches(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "a0001-first.dng").write_bytes(b"one")
            (root / "a0003-third.dng").write_bytes(b"three")

            with self.assertRaisesRegex(ValueError, "ID coverage differs"):
                build_fivek_manifest(root, root / "manifest.jsonl", expected_records=2)

    def test_raise_tiff_empty_url_uses_tif_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tiff_root = root / "TIFF"
            tiff_root.mkdir()
            (tiff_root / "sample.TIF").touch()
            csv_path = root / "raise.csv"
            with csv_path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(
                    handle, fieldnames=["File", "TIFF", "Device", "Keywords"]
                )
                writer.writeheader()
                writer.writerow(
                    {"File": "sample", "TIFF": "", "Device": "D90", "Keywords": ""}
                )

            build_raise_manifest(csv_path, tiff_root, root / "manifest.jsonl")
            record = read_jsonl(root / "manifest.jsonl")[0]
            self.assertTrue(record["image_path"].endswith("sample.TIF"))

    def test_fodb_manifest_selects_orig_and_preserves_nuisance_groups(self) -> None:
        from PIL import Image

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            device = root / "D01_Motorola_E3_1"
            for branch in FODB_PROVENANCE_BRANCHES:
                branch_root = device / branch
                branch_root.mkdir(parents=True)
                for scene in (1, 2):
                    Image.new("RGB", (12 + scene, 8), color=(scene, 2, 3)).save(
                        branch_root / f"D01_img_{branch}_{scene:04d}.jpg"
                    )
            output = root / "manifest.jsonl"

            report = build_fodb_manifest(
                root,
                output,
                expected_records=2,
                expected_devices=1,
            )

            records = read_jsonl(output)
            self.assertEqual(report["records"], 2)
            self.assertEqual(
                report["branch_counts"],
                {branch: 2 for branch in FODB_PROVENANCE_BRANCHES},
            )
            self.assertEqual(report["verified_images"], 2)
            self.assertTrue(all("/orig/" in record["image_path"] for record in records))
            self.assertEqual(records[0]["image_id"], "fodb:d01:scene-0001")
            self.assertEqual(records[0]["camera_device_id"], "fodb:d01")
            self.assertEqual(records[0]["camera_model"], "Motorola E3")
            self.assertEqual(records[0]["content_group_id"], "fodb:scene-0001")
            self.assertEqual(records[0]["source_format"], "JPEG")
            self.assertEqual((records[0]["width"], records[0]["height"]), (13, 8))
            self.assertFalse(records[0]["social_network_derivative"])

    def test_fodb_manifest_rejects_unpaired_provenance(self) -> None:
        from PIL import Image

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            device = root / "D01_Motorola_E3_1"
            for branch in FODB_PROVENANCE_BRANCHES:
                branch_root = device / branch
                branch_root.mkdir(parents=True)
                if branch != "facebook":
                    Image.new("RGB", (8, 8)).save(branch_root / f"D01_img_{branch}_0001.jpg")

            with self.assertRaisesRegex(ValueError, "unpaired device-scene assets"):
                build_fodb_manifest(
                    root,
                    root / "manifest.jsonl",
                    expected_records=1,
                    expected_devices=1,
                )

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
