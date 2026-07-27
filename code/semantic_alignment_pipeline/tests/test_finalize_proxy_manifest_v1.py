from __future__ import annotations

import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image


SCRIPT = Path(__file__).parents[1] / "scripts" / "finalize_proxy_manifest_v1.py"
SPEC = importlib.util.spec_from_file_location("finalize_proxy_manifest_v1_script", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
finalizer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(finalizer)


class FinalizedProxyManifestTests(unittest.TestCase):
    def _fixture(
        self,
        root: Path,
        *,
        dataset: str = "RAISE",
        image_id: str = "raise:one",
    ) -> dict[str, Path]:
        dataset_root = root / "legacy"
        image_root = dataset_root / "images"
        image_root.mkdir(parents=True)
        source = root / "source.raw"
        source.write_bytes(b"immutable source bytes")
        converter = root / "legacy_converter.py"
        converter.write_text("# immutable converter\n", encoding="utf-8")
        policy = {
            "schema_version": "semantic_jpeg_proxy_policy_v2",
            "policy_id": "semantic-jpeg-32-q95-test",
            "resize": {
                "max_edge": 32,
                "allow_upscale": False,
                "preserve_aspect_ratio": True,
                "size_rounding": "round_half_up",
            },
            "jpeg": {"quality": 95, "subsampling": "4:4:4"},
        }
        policy["policy_sha256"] = finalizer.canonical_sha256(policy)
        finalizer.write_json(image_root / "proxy_policy.json", policy)

        proxy_id = finalizer._expected_proxy_id(dataset, image_id)
        proxy = image_root / f"{proxy_id}.jpg"
        Image.new("RGB", (32, 16), color=(3, 4, 5)).save(
            proxy, format="JPEG", quality=95, subsampling=0, optimize=False, progressive=False
        )
        jpeg_audit = finalizer._inspect_jpeg(proxy)
        source_stat = source.stat()
        source_identity = {
            "image_id": image_id,
            "dataset": dataset,
            "source_path": str(source.resolve()),
            "source_format": "RAW",
            "source_size_bytes": source_stat.st_size,
            "source_mtime_ns": source_stat.st_mtime_ns,
            "source_sha256": None,
        }
        semantic_proxy = {
            "schema_version": "semantic_jpeg_proxy_v2",
            "proxy_id": proxy_id,
            "policy_id": policy["policy_id"],
            "policy_sha256": policy["policy_sha256"],
            "source_format": "RAW",
            "decode": {"decoder": "mock"},
            "pre_resize_size": [80, 40],
            **jpeg_audit,
        }
        sidecar = {
            "schema_version": "semantic_jpeg_proxy_sidecar_v2",
            "proxy_id": proxy_id,
            "source_identity": source_identity,
            "policy": policy,
            "policy_sha256": policy["policy_sha256"],
            "semantic_proxy": semantic_proxy,
        }
        sidecar_path = proxy.with_suffix(".json")
        finalizer.write_json(sidecar_path, sidecar)
        legacy_record = {
            "record_type": "camera_image",
            "candidate_modality": "image",
            "image_id": image_id,
            "dataset": dataset,
            "image_path": str(proxy.resolve()),
            "source_image_path": str(source.resolve()),
            "relative_source_path": source.name,
            "source_format": "RAW",
            "source_size_bytes": source_stat.st_size,
            "width": 80,
            "height": 40,
            "proxy_id": proxy_id,
            "semantic_proxy": semantic_proxy,
            "native_tags": ["outdoor"],
        }
        legacy_manifest = dataset_root / "manifest.jsonl"
        finalizer.write_jsonl(legacy_manifest, [legacy_record])
        ledger = root / "ledger.jsonl"
        ledger_row = {
            "schema_version": finalizer.LEDGER_SCHEMA,
            "image_id": image_id,
            "dataset": dataset,
            "source_path": str(source.resolve()),
            "relative_source_path": source.name,
            "source_format": "RAW",
            "source_size_bytes": source_stat.st_size,
            "source_mtime_ns": source_stat.st_mtime_ns,
            "source_sha256": finalizer.sha256_path(source),
        }
        finalizer.write_jsonl(ledger, [ledger_row])
        finalizer.write_json(
            ledger.with_suffix(ledger.suffix + ".meta.json"),
            {
                "schema_version": finalizer.LEDGER_SCHEMA,
                "status": "complete",
                "records": 1,
                "manifest_path": str(legacy_manifest.resolve()),
                "manifest_sha256": finalizer.sha256_path(legacy_manifest),
                "output": str(ledger.resolve()),
                "ledger_sha256": finalizer.sha256_path(ledger),
            },
        )
        overlay = root / "overlay.jsonl"
        finalizer.write_jsonl(
            overlay,
            [
                {
                    "image_id": image_id,
                    "dataset": dataset,
                    "camera_model": "Model One",
                    "camera_device_id": "device:opaque",
                }
            ],
        )
        return {
            "dataset_root": dataset_root,
            "source": source,
            "proxy": proxy,
            "sidecar": sidecar_path,
            "manifest": legacy_manifest,
            "ledger": ledger,
            "converter": converter,
            "overlay": overlay,
            "output": root / "manifests" / "raise_finalized_v1.jsonl",
            "report": root / "manifests" / "raise_finalized_v1.qa.json",
        }

    def _build(self, paths: dict[str, Path], *, overlay: Path | None = None) -> dict:
        return finalizer.build_finalized_manifest(
            dataset_id="raise",
            legacy_dataset_root=paths["dataset_root"],
            source_ledger=paths["ledger"],
            converter_tool=paths["converter"],
            metadata_overlay=overlay,
            output_manifest=paths["output"],
            report_path=paths["report"],
        )

    def test_builds_portable_content_bound_manifest_without_mutating_legacy(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            paths = self._fixture(Path(directory))
            before = {
                name: finalizer.sha256_path(paths[name])
                for name in ("manifest", "ledger", "proxy", "sidecar")
            }

            report = self._build(paths, overlay=paths["overlay"])
            row = finalizer.read_jsonl(paths["output"])[0]

            self.assertEqual(report["status"], "complete")
            self.assertEqual(report["output_manifest_sha256"], finalizer.sha256_path(paths["output"]))
            self.assertEqual(report["coverage"]["camera_model"], 1)
            self.assertEqual((row["width"], row["height"]), (32, 16))
            self.assertEqual((row["source_catalog_width"], row["source_catalog_height"]), (80, 40))
            self.assertEqual((row["source_rendered_width"], row["source_rendered_height"]), (80, 40))
            self.assertEqual(row["portable_proxy_path"], f"images/{row['proxy_id']}.jpg")
            self.assertEqual(row["relative_proxy_path"], row["portable_proxy_path"])
            self.assertEqual(row["immutable_proxy_dataset_root"], str(paths["dataset_root"].resolve()))
            self.assertEqual(row["source_sha256"], finalizer.sha256_path(paths["source"]))
            self.assertEqual(row["proxy_sha256"], finalizer.sha256_path(paths["proxy"]))
            self.assertEqual(row["proxy_sidecar_sha256"], finalizer.sha256_path(paths["sidecar"]))
            self.assertEqual(row["legacy_proxy_manifest_sha256"], before["manifest"])
            self.assertEqual(row["source_sha256_ledger_sha256"], before["ledger"])
            self.assertEqual(row["converter_tool_sha256"], finalizer.sha256_path(paths["converter"]))
            self.assertEqual(row["camera_model"], "Model One")
            self.assertEqual(
                before,
                {
                    name: finalizer.sha256_path(paths[name])
                    for name in ("manifest", "ledger", "proxy", "sidecar")
                },
            )

            audited = finalizer.audit_finalized_manifest(
                dataset_id="raise",
                legacy_dataset_root=paths["dataset_root"],
                source_ledger=paths["ledger"],
                converter_tool=paths["converter"],
                metadata_overlay=paths["overlay"],
                output_manifest=paths["output"],
                report_path=paths["report"],
            )
            self.assertEqual(audited["output_manifest_sha256"], report["output_manifest_sha256"])

    def test_rejects_overlay_core_fields_and_non_bijective_ids(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            paths = self._fixture(Path(directory))
            finalizer.write_jsonl(
                paths["overlay"],
                [{"image_id": "raise:one", "source_sha256": "0" * 64}],
            )
            with self.assertRaisesRegex(ValueError, "core field"):
                self._build(paths, overlay=paths["overlay"])

        with tempfile.TemporaryDirectory() as directory:
            paths = self._fixture(Path(directory))
            finalizer.write_jsonl(paths["overlay"], [{"image_id": "raise:other", "camera_model": "x"}])
            with self.assertRaisesRegex(ValueError, "one-to-one"):
                self._build(paths, overlay=paths["overlay"])

    def test_rejects_stale_ledger_and_proxy_binding(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            paths = self._fixture(Path(directory))
            rows = finalizer.read_jsonl(paths["ledger"])
            rows[0]["source_mtime_ns"] += 1
            finalizer.write_jsonl(paths["ledger"], rows)
            meta_path = paths["ledger"].with_suffix(paths["ledger"].suffix + ".meta.json")
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            meta["ledger_sha256"] = finalizer.sha256_path(paths["ledger"])
            finalizer.write_json(meta_path, meta)
            with self.assertRaisesRegex(ValueError, "size/mtime is stale"):
                self._build(paths)

        with tempfile.TemporaryDirectory() as directory:
            paths = self._fixture(Path(directory))
            sidecar = json.loads(paths["sidecar"].read_text(encoding="utf-8"))
            sidecar["source_identity"]["image_id"] = "raise:wrong"
            finalizer.write_json(paths["sidecar"], sidecar)
            with self.assertRaisesRegex(ValueError, "source_identity.image_id"):
                self._build(paths)

    def test_rejects_extra_proxy_and_audit_detects_output_tampering(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            paths = self._fixture(Path(directory))
            Image.new("RGB", (8, 8)).save(paths["dataset_root"] / "images" / "extra.jpg")
            with self.assertRaisesRegex(ValueError, "filesystem coverage"):
                self._build(paths)

        with tempfile.TemporaryDirectory() as directory:
            paths = self._fixture(Path(directory))
            self._build(paths)
            row = finalizer.read_jsonl(paths["output"])[0]
            row["camera_model"] = "tampered"
            finalizer.write_jsonl(paths["output"], [row])
            with self.assertRaisesRegex(ValueError, "strictly reconstructed"):
                finalizer.audit_finalized_manifest(
                    dataset_id="raise",
                    legacy_dataset_root=paths["dataset_root"],
                    source_ledger=paths["ledger"],
                    converter_tool=paths["converter"],
                    output_manifest=paths["output"],
                    report_path=paths["report"],
                )


if __name__ == "__main__":
    unittest.main()
