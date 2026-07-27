from __future__ import annotations

import json
import hashlib
import tempfile
import unittest
from collections import defaultdict
from pathlib import Path

from semantic_alignment.io import read_jsonl, write_jsonl
from semantic_alignment.multisource_lineage import (
    deterministic_group_split,
    finalize_multisource_lineage,
    parse_split_ratios,
)


def digest(character: str) -> str:
    return character * 64


class MultisourceLineageTests(unittest.TestCase):
    def _write_manifest_and_ledger(
        self,
        root: Path,
        name: str,
        records: list[dict[str, object]],
    ) -> tuple[Path, Path]:
        root.mkdir(parents=True, exist_ok=True)
        source_root = root / f"{name}_sources"
        source_root.mkdir()
        ledger_rows = []
        finalized = []
        for index, record in enumerate(records):
            source_path = source_root / f"source_{index}.{str(record['source_format']).lower()}"
            content_id = record.get("source_content_id") or f"{index}:{record['image_id']}"
            source_bytes = f"{name}:{content_id}".encode()
            source_path.write_bytes(source_bytes)
            stat = source_path.stat()
            row = {
                **record,
                "source_image_path": str(source_path.resolve()),
                "relative_source_path": source_path.name,
                "source_size_bytes": stat.st_size,
            }
            row.pop("source_content_id", None)
            finalized.append(row)
            ledger_rows.append(
                {
                    "schema_version": "source_sha256_ledger_v1",
                    "image_id": record["image_id"],
                    "dataset": record["dataset"],
                    "source_path": str(source_path.resolve()),
                    "relative_source_path": source_path.name,
                    "source_format": record["source_format"],
                    "source_size_bytes": stat.st_size,
                    "source_mtime_ns": stat.st_mtime_ns,
                    "source_sha256": hashlib.sha256(source_bytes).hexdigest(),
                }
            )
        manifest = root / f"{name}.jsonl"
        ledger = root / f"{name}.ledger.jsonl"
        write_jsonl(manifest, finalized)
        write_jsonl(ledger, ledger_rows)
        ledger_hash = hashlib.sha256(ledger.read_bytes()).hexdigest()
        manifest_hash = hashlib.sha256(manifest.read_bytes()).hexdigest()
        ledger.with_suffix(ledger.suffix + ".meta.json").write_text(
            json.dumps(
                {
                    "schema_version": "source_sha256_ledger_v1",
                    "status": "complete",
                    "records": len(ledger_rows),
                    "manifest_path": str(manifest.resolve()),
                    "manifest_sha256": manifest_hash,
                    "output": str(ledger.resolve()),
                    "ledger_sha256": ledger_hash,
                }
            ),
            encoding="utf-8",
        )
        return manifest, ledger

    def _write_inputs(self, root: Path) -> tuple[list[Path], list[Path]]:
        raise_path = root / "raise.jsonl"
        fivek_path = root / "fivek.jsonl"
        fodb_path = root / "fodb.jsonl"
        raise_path, raise_ledger = self._write_manifest_and_ledger(
            root,
            "raise",
            [
                {
                    "dataset": "RAISE",
                    "image_id": "raise:z-less-tags",
                    "source_format": "NEF",
                    "source_content_id": "duplicate-a",
                    "native_tags": ["indoor"],
                    "semantic_proxy": {"output_sha256": digest("1")},
                },
                {
                    "dataset": "RAISE",
                    "image_id": "raise:y-more-tags",
                    "source_format": "NEF",
                    "source_content_id": "duplicate-a",
                    "native_tags": ["people", "indoor"],
                    "semantic_proxy": {"output_sha256": digest("1")},
                },
                {
                    "dataset": "RAISE",
                    "image_id": "raise:singleton",
                    "source_format": "NEF",
                    "native_tags": ["outdoor"],
                    "semantic_proxy": {"output_sha256": digest("2")},
                },
            ],
        )
        fivek_path, fivek_ledger = self._write_manifest_and_ledger(
            root,
            "fivek",
            [
                {
                    "dataset": "MIT-Adobe FiveK",
                    "image_id": "fivek:a0001",
                    "source_format": "DNG",
                    "native_tags": [],
                    "semantic_proxy": {"output_sha256": digest("3")},
                }
            ],
        )
        fodb_path, fodb_ledger = self._write_manifest_and_ledger(
            root,
            "fodb",
            [
                {
                    "dataset": "FODB",
                    "image_id": f"fodb:d0{device}:scene-0001",
                    "source_format": "JPEG",
                    "native_tags": [],
                    "scene_id": "fodb:scene-0001",
                    "content_group_id": "fodb:scene-0001",
                    "camera_device_id": f"fodb:d0{device}",
                    "semantic_proxy": {"output_sha256": digest(str(device + 3))},
                }
                for device in (1, 2, 3)
            ],
        )
        return [raise_path, fivek_path, fodb_path], [raise_ledger, fivek_ledger, fodb_ledger]

    def _write_finalized_inputs(
        self, root: Path
    ) -> tuple[list[Path], list[Path], list[Path]]:
        legacy_manifests, ledgers = self._write_inputs(root)
        finalized_root = root / "finalized"
        finalized_root.mkdir()
        finalized_manifests: list[Path] = []
        for legacy_manifest, ledger in zip(legacy_manifests, ledgers, strict=True):
            ledger_rows = {
                (row["dataset"], row["image_id"]): row for row in read_jsonl(ledger)
            }
            metadata_path = ledger.with_suffix(ledger.suffix + ".meta.json")
            provenance = {
                "legacy_proxy_manifest_path": str(legacy_manifest.resolve()),
                "legacy_proxy_manifest_sha256": hashlib.sha256(
                    legacy_manifest.read_bytes()
                ).hexdigest(),
                "source_sha256_ledger_path": str(ledger.resolve()),
                "source_sha256_ledger_sha256": hashlib.sha256(
                    ledger.read_bytes()
                ).hexdigest(),
                "source_sha256_ledger_metadata_sha256": hashlib.sha256(
                    metadata_path.read_bytes()
                ).hexdigest(),
            }
            finalized_rows = []
            for row in read_jsonl(legacy_manifest):
                ledger_row = ledger_rows[(row["dataset"], row["image_id"])]
                finalized_rows.append(
                    {
                        **row,
                        "schema_version": "finalized_proxy_manifest_v1",
                        "proxy_sha256": row["semantic_proxy"]["output_sha256"],
                        "source_sha256": ledger_row["source_sha256"],
                        "source_mtime_ns": ledger_row["source_mtime_ns"],
                        **provenance,
                    }
                )
            finalized_path = finalized_root / f"{legacy_manifest.stem}.finalized.jsonl"
            write_jsonl(finalized_path, finalized_rows)
            finalized_manifests.append(finalized_path)
        return finalized_manifests, ledgers, legacy_manifests

    def test_finalization_groups_duplicates_and_fodb_scenes_without_dataset_balance(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inputs, ledgers = self._write_inputs(root)
            output = root / "joint.jsonl"
            report_path = root / "report.json"

            report = finalize_multisource_lineage(
                inputs,
                output,
                source_ledgers=ledgers,
                report_path=report_path,
                namespace="test-lineage-v1",
                expected_semantic_groups=4,
            )
            records = read_jsonl(output)
            by_id = {record["source_record_id"]: record for record in records}

            self.assertEqual(report["records"], 7)
            self.assertEqual(report["semantic_groups_by_dataset"], {"fivek": 1, "fodb": 1, "raise": 2})
            self.assertEqual(report["exact_duplicate_groups"], 1)
            self.assertEqual(report["exact_duplicate_records"], 2)
            self.assertEqual(report["duplicate_alias_records_excluded"], 1)
            self.assertEqual(report["native_tag_conflict_groups"], 1)
            self.assertFalse(report["dataset_balance_applied"])
            self.assertEqual(len(report["source_ledgers"]), 3)
            duplicate = [by_id["raise:z-less-tags"], by_id["raise:y-more-tags"]]
            self.assertEqual(len({record["semantic_group_id"] for record in duplicate}), 1)
            self.assertEqual(len({record["split"] for record in duplicate}), 1)
            self.assertEqual({record["representative_id"] for record in duplicate}, {"raise:y-more-tags"})
            self.assertFalse(by_id["raise:z-less-tags"]["eligible_for_generation"])
            self.assertEqual(by_id["raise:z-less-tags"]["fit_weight"], 0.0)
            self.assertTrue(by_id["raise:y-more-tags"]["eligible_for_semantic_fit"])
            self.assertEqual(by_id["raise:y-more-tags"]["fit_weight"], 1.0)
            self.assertEqual(by_id["raise:y-more-tags"]["group_native_tags_union"], ["indoor", "people"])
            self.assertTrue(by_id["raise:y-more-tags"]["group_native_tags_conflict"])
            self.assertEqual(
                by_id["raise:z-less-tags"]["generation_selection_status"],
                "excluded_exact_duplicate_alias",
            )
            fodb = [record for record in records if record["dataset_id"] == "fodb"]
            self.assertEqual(len({record["semantic_group_id"] for record in fodb}), 1)
            self.assertEqual(len({record["split_group_id"] for record in fodb}), 1)
            self.assertEqual(len({record["split"] for record in fodb}), 1)
            self.assertTrue(all(record["group_size"] == 3 for record in fodb))
            self.assertTrue(all(record["fit_weight"] == 1 / 3 for record in fodb))
            self.assertAlmostEqual(sum(record["fit_weight"] for record in fodb), 1.0)
            self.assertTrue(all(record["fodb_device_scene_quadrant"] != "not_applicable" for record in fodb))
            self.assertTrue(all(record["eligible_for_generation_candidate_pool"] for record in fodb))
            self.assertTrue(all(not record["eligible_for_generation"] for record in fodb))
            self.assertTrue(all(record["generation_selection_status"] == "pending_embedding_medoid" for record in fodb))
            self.assertTrue(all(record["generation_medoid_id"] is None for record in fodb))
            self.assertTrue(all(record["representative_role"] == "lineage_canonical_only_pending_embedding_medoid" for record in fodb))
            self.assertEqual(report["semantic_group_fit_weight_sum_errors"], 0)
            self.assertEqual(report["semantic_groups_crossing_splits"], 0)
            self.assertTrue(report["matches_configured_semantic_group_count"])
            self.assertFalse(report["matches_expected_full_semantic_group_count"])
            self.assertEqual(json.loads(report_path.read_text())["records"], 7)
            self.assertEqual(
                report["output_sha256"], hashlib.sha256(output.read_bytes()).hexdigest()
            )

    def test_split_is_deterministic_and_every_semantic_group_is_disjoint(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inputs, ledgers = self._write_inputs(root)
            first = root / "first.jsonl"
            second = root / "second.jsonl"
            finalize_multisource_lineage(inputs, first, source_ledgers=ledgers, namespace="stable-v1", expected_semantic_groups=None)
            finalize_multisource_lineage(list(reversed(inputs)), second, source_ledgers=list(reversed(ledgers)), namespace="stable-v1", expected_semantic_groups=None)
            first_rows = read_jsonl(first)
            second_rows = read_jsonl(second)
            self.assertEqual(first_rows, second_rows)
            grouped: dict[str, set[str]] = defaultdict(set)
            for record in first_rows:
                grouped[record["semantic_group_id"]].add(record["split"])
            self.assertTrue(all(len(splits) == 1 for splits in grouped.values()))
            self.assertEqual(
                deterministic_group_split("split:example", namespace="stable-v1"),
                deterministic_group_split("split:example", namespace="stable-v1"),
            )

    def test_finalized_manifests_follow_the_legacy_ledger_provenance_chain(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifests, ledgers, legacy_manifests = self._write_finalized_inputs(root)
            output = root / "joint.finalized.jsonl"
            report = finalize_multisource_lineage(
                manifests,
                output,
                source_ledgers=ledgers,
                expected_semantic_groups=4,
            )
            self.assertEqual(report["input_manifest_mode"], "finalized_proxy_manifest_v1")
            self.assertEqual(len(report["input_finalized_manifests"]), 3)
            self.assertEqual(
                report["ledger_bound_legacy_manifests"],
                {
                    str(path.resolve()): hashlib.sha256(path.read_bytes()).hexdigest()
                    for path in legacy_manifests
                },
            )
            for ledger_path, audit in report["source_ledgers"].items():
                self.assertEqual(audit["input_manifest_mode"], "finalized_proxy_manifest_v1")
                self.assertEqual(
                    audit["ledger_sha256"], hashlib.sha256(Path(ledger_path).read_bytes()).hexdigest()
                )
                self.assertIn(audit["input_manifest_path"], report["input_finalized_manifests"])
                self.assertIn(
                    audit["ledger_bound_legacy_manifest_path"],
                    report["ledger_bound_legacy_manifests"],
                )

    def test_finalized_manifest_mixing_and_provenance_drift_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            finalized, ledgers, legacy = self._write_finalized_inputs(root)
            with self.assertRaisesRegex(ValueError, "cannot mix finalized and legacy"):
                finalize_multisource_lineage(
                    [finalized[0], finalized[1], legacy[2]],
                    root / "mixed.jsonl",
                    source_ledgers=ledgers,
                    expected_semantic_groups=None,
                )

            rows = read_jsonl(finalized[0])
            rows[1]["source_sha256_ledger_sha256"] = "0" * 64
            write_jsonl(finalized[0], rows)
            with self.assertRaisesRegex(ValueError, "inconsistent provenance"):
                finalize_multisource_lineage(
                    finalized,
                    root / "provenance.jsonl",
                    source_ledgers=ledgers,
                    expected_semantic_groups=None,
                )

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            finalized, ledgers, _ = self._write_finalized_inputs(root)
            rows = read_jsonl(finalized[1])
            rows[0]["source_sha256"] = "0" * 64
            write_jsonl(finalized[1], rows)
            with self.assertRaisesRegex(ValueError, "source_sha256 differs from ledger"):
                finalize_multisource_lineage(
                    finalized,
                    root / "source_hash.jsonl",
                    source_ledgers=ledgers,
                    expected_semantic_groups=None,
                )

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            finalized, ledgers, _ = self._write_finalized_inputs(root)
            rows = read_jsonl(finalized[2])
            rows[0]["proxy_sha256"] = "0" * 64
            write_jsonl(finalized[2], rows)
            with self.assertRaisesRegex(
                ValueError,
                "proxy_sha256 differs from semantic_proxy.output_sha256",
            ):
                finalize_multisource_lineage(
                    finalized,
                    root / "proxy_hash.jsonl",
                    source_ledgers=ledgers,
                    expected_semantic_groups=None,
                )

    def test_missing_or_stale_ledger_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inputs, ledgers = self._write_inputs(root)
            with self.assertRaisesRegex(ValueError, "ledgers are required"):
                finalize_multisource_lineage(inputs, root / "out.jsonl", expected_semantic_groups=None)
            source = Path(read_jsonl(ledgers[0])[0]["source_path"])
            source.write_bytes(source.read_bytes() + b"stale")
            with self.assertRaisesRegex(ValueError, "source_size_bytes differs"):
                finalize_multisource_lineage(inputs, root / "out.jsonl", source_ledgers=ledgers, expected_semantic_groups=None)

    def test_ledger_missing_extra_duplicate_and_identity_drift_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inputs, ledgers = self._write_inputs(root)

            def rewrite_ledger(path: Path, rows: list[dict[str, object]]) -> None:
                write_jsonl(path, rows)
                metadata_path = path.with_suffix(path.suffix + ".meta.json")
                metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
                metadata["records"] = len(rows)
                metadata["ledger_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
                metadata_path.write_text(json.dumps(metadata), encoding="utf-8")

            rows = read_jsonl(ledgers[0])
            rewrite_ledger(ledgers[0], rows[:-1])
            with self.assertRaisesRegex(ValueError, "identity mismatch"):
                finalize_multisource_lineage(inputs, root / "missing.jsonl", source_ledgers=ledgers, expected_semantic_groups=None)

            inputs, ledgers = self._write_inputs(root / "extra_case")
            rows = read_jsonl(ledgers[0])
            extra = dict(rows[0])
            extra["image_id"] = "raise:extra"
            rewrite_ledger(ledgers[0], rows + [extra])
            with self.assertRaisesRegex(ValueError, "identity mismatch"):
                finalize_multisource_lineage(inputs, root / "extra.jsonl", source_ledgers=ledgers, expected_semantic_groups=None)

            inputs, ledgers = self._write_inputs(root / "duplicate_case")
            rows = read_jsonl(ledgers[0])
            rewrite_ledger(ledgers[0], rows + [dict(rows[0])])
            with self.assertRaisesRegex(ValueError, "duplicate ledger identity"):
                finalize_multisource_lineage(inputs, root / "duplicate.jsonl", source_ledgers=ledgers, expected_semantic_groups=None)

            inputs, ledgers = self._write_inputs(root / "drift_case")
            rows = read_jsonl(ledgers[0])
            rows[0]["source_format"] = "DNG"
            rewrite_ledger(ledgers[0], rows)
            with self.assertRaisesRegex(ValueError, "source_format mismatch"):
                finalize_multisource_lineage(inputs, root / "drift.jsonl", source_ledgers=ledgers, expected_semantic_groups=None)

    def test_split_ratio_parser_validates_input(self) -> None:
        self.assertEqual(parse_split_ratios(["train=8", "test=2"]), (("train", 8.0), ("test", 2.0)))
        with self.assertRaisesRegex(ValueError, "NAME=RATIO"):
            parse_split_ratios(["train"])
        with self.assertRaisesRegex(ValueError, "positive"):
            parse_split_ratios(["train=1", "test=0"])


if __name__ == "__main__":
    unittest.main()
