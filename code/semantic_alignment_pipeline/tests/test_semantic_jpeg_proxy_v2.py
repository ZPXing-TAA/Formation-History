from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image


SCRIPT_PATH = Path(__file__).parents[1] / "scripts" / "build_semantic_jpeg_proxy_v2.py"
SPEC = importlib.util.spec_from_file_location("semantic_jpeg_proxy_v2_script", SCRIPT_PATH)
assert SPEC is not None and SPEC.loader is not None
proxy = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(proxy)

AUDIT_SCRIPT_PATH = Path(__file__).parents[1] / "scripts" / "audit_semantic_jpeg_proxy_v2.py"
AUDIT_SPEC = importlib.util.spec_from_file_location(
    "audit_semantic_jpeg_proxy_v2_script", AUDIT_SCRIPT_PATH
)
assert AUDIT_SPEC is not None and AUDIT_SPEC.loader is not None
audit = importlib.util.module_from_spec(AUDIT_SPEC)
AUDIT_SPEC.loader.exec_module(audit)

PILOT_SCRIPT_PATH = Path(__file__).parents[1] / "scripts" / "select_semantic_proxy_pilot.py"
PILOT_SPEC = importlib.util.spec_from_file_location(
    "select_semantic_proxy_pilot_script", PILOT_SCRIPT_PATH
)
assert PILOT_SPEC is not None and PILOT_SPEC.loader is not None
pilot = importlib.util.module_from_spec(PILOT_SPEC)
PILOT_SPEC.loader.exec_module(pilot)


class SemanticJpegProxyV2Tests(unittest.TestCase):
    def _build_dataset(
        self,
        root: Path,
        *,
        source_size: tuple[int, int] = (80, 40),
        max_edge: int = 32,
    ) -> tuple[Path, dict, dict]:
        dataset_root = root / "dataset"
        image_root = dataset_root / "images"
        image_root.mkdir(parents=True)
        source = root / "source.jpg"
        Image.new("RGB", source_size, color=(10, 20, 30)).save(source, quality=88)
        record = {
            "dataset": "test",
            "image_id": "test:one",
            "image_path": str(source),
            "source_format": "JPEG",
            "width": source_size[0],
            "height": source_size[1],
        }
        destination = image_root / proxy.proxy_name(record)
        sidecar = destination.with_suffix(".json")
        policy = proxy.build_policy(
            max_edge=max_edge,
            quality=95,
            raw_recipe_id=proxy.DEFAULT_RAW_RECIPE,
            versions=proxy.runtime_versions(False),
        )
        converted = proxy.convert_one(
            (0, record, str(destination), str(sidecar), policy, False)
        )
        self.assertEqual(converted["status"], "complete")
        proxy.write_json(image_root / "proxy_policy.json", policy)
        proxy.write_jsonl(dataset_root / "manifest.jsonl", [converted["record"]])
        proxy.write_jsonl(dataset_root / "errors.jsonl", [])
        return dataset_root, converted["record"], policy

    def _run_audit(self, dataset_root: Path) -> tuple[int, dict]:
        report_path = dataset_root / "qa.json"
        argv = [
            str(AUDIT_SCRIPT_PATH),
            "--dataset-root",
            str(dataset_root),
            "--expected-records",
            "1",
            "--output",
            str(report_path),
            "--verify-file-hashes",
        ]
        with patch.object(sys, "argv", argv):
            status = audit.main()
        return status, json.loads(report_path.read_text(encoding="utf-8"))

    def test_proxy_name_is_stable_and_does_not_expose_dataset(self) -> None:
        record = {"dataset": "FODB", "image_id": "fodb:d01:scene-0001"}
        name = proxy.proxy_name(record)
        self.assertEqual(name, proxy.proxy_name(dict(record)))
        self.assertRegex(name, r"^[0-9a-f]{32}\.jpg$")
        self.assertNotIn("fodb", name)

    def test_raster_proxy_is_versioned_reusable_and_rejects_stale_policy(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.jpg"
            Image.new("RGB", (80, 40), color=(10, 20, 30)).save(source, quality=88)
            record = {
                "dataset": "test",
                "image_id": "test:one",
                "image_path": str(source),
                "source_format": "JPEG",
                "width": 80,
                "height": 40,
            }
            destination = root / proxy.proxy_name(record)
            sidecar = destination.with_suffix(".json")
            policy = proxy.build_policy(
                max_edge=32,
                quality=95,
                raw_recipe_id=proxy.DEFAULT_RAW_RECIPE,
                versions=proxy.runtime_versions(False),
            )
            job = (0, record, str(destination), str(sidecar), policy, False)

            first = proxy.convert_one(job)
            second = proxy.convert_one(job)

            self.assertEqual(first["status"], "complete")
            self.assertFalse(first["reused"])
            self.assertEqual(second["status"], "complete")
            self.assertTrue(second["reused"])
            self.assertEqual(first["record"]["semantic_proxy"]["width"], 32)
            self.assertEqual(first["record"]["semantic_proxy"]["height"], 16)
            self.assertEqual(first["record"]["semantic_proxy"]["metadata_keys"], [])
            self.assertEqual((first["record"]["width"], first["record"]["height"]), (32, 16))
            self.assertEqual(
                (first["record"]["source_width"], first["record"]["source_height"]),
                (80, 40),
            )
            self.assertEqual(first["record"]["relative_proxy_path"], destination.name)
            self.assertEqual(first["record"]["relative_sidecar_path"], sidecar.name)
            self.assertEqual(
                policy["converter_implementation_sha256"], proxy.sha256_path(SCRIPT_PATH)
            )

            changed_policy = proxy.build_policy(
                max_edge=32,
                quality=90,
                raw_recipe_id=proxy.DEFAULT_RAW_RECIPE,
                versions=proxy.runtime_versions(False),
            )
            stale = proxy.convert_one(
                (0, record, str(destination), str(sidecar), changed_policy, False)
            )
            self.assertEqual(stale["status"], "failed")
            self.assertIn("policy does not match", stale["error"]["error_message"])

    def test_audit_accepts_no_upscale_and_validates_full_lineage(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            dataset_root, record, _ = self._build_dataset(
                Path(directory), source_size=(20, 10), max_edge=32
            )
            self.assertEqual((record["width"], record["height"]), (20, 10))

            status, report = self._run_audit(dataset_root)

            self.assertEqual(status, 0)
            self.assertEqual(report["status"], "complete")
            self.assertEqual(report["jpeg_quantization_signatures"], 1)

    def test_audit_rejects_manifest_sidecar_and_quantization_mismatches(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            dataset_root, record, _ = self._build_dataset(Path(directory))
            record["image_id"] = "test:tampered"
            record["semantic_proxy"] = dict(record["semantic_proxy"])
            record["semantic_proxy"]["jpeg_quantization_sha256"] = "0" * 64
            proxy.write_jsonl(dataset_root / "manifest.jsonl", [record])

            status, report = self._run_audit(dataset_root)

            self.assertEqual(status, 1)
            errors = "\n".join(report["errors"])
            self.assertIn("proxy ID does not match dataset/image identity", errors)
            self.assertIn("JPEG quantization hash differs from manifest", errors)
            self.assertIn("semantic proxy differs from sidecar", errors)
            self.assertIn("source identity image ID differs", errors)

    def test_audit_accepts_legacy_artifact_without_relative_paths(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            dataset_root, record, _ = self._build_dataset(Path(directory))
            record.pop("relative_proxy_path")
            record.pop("relative_sidecar_path")
            record.pop("source_width")
            record.pop("source_height")
            record["width"] = 80
            record["height"] = 40
            sidecar_path = dataset_root / "images" / f"{record['proxy_id']}.json"
            sidecar = json.loads(sidecar_path.read_text(encoding="utf-8"))
            sidecar.pop("relative_proxy_path")
            sidecar.pop("relative_sidecar_path")
            proxy.write_json(sidecar_path, sidecar)
            proxy.write_jsonl(dataset_root / "manifest.jsonl", [record])

            status, report = self._run_audit(dataset_root)

            self.assertEqual(status, 0)
            self.assertEqual(report["status"], "complete")

    def test_matching_pilot_rejects_duplicate_ids(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = root / "manifest.jsonl"
            matching = root / "matching.jsonl"
            output = root / "output.jsonl"
            proxy.write_jsonl(
                manifest,
                [
                    {"image_id": "one", "camera_model": "a"},
                    {"image_id": "two", "camera_model": "b"},
                ],
            )
            proxy.write_jsonl(matching, [{"image_id": "one"}, {"image_id": "one"}])
            argv = [
                str(PILOT_SCRIPT_PATH),
                "--manifest",
                str(manifest),
                "--output",
                str(output),
                "--count",
                "2",
                "--match-ids-from",
                str(matching),
            ]
            with patch.object(sys, "argv", argv), self.assertRaisesRegex(
                ValueError, "duplicate image IDs"
            ):
                pilot.main()


if __name__ == "__main__":
    unittest.main()
