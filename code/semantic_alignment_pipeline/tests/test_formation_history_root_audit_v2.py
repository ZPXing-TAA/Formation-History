from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import tempfile
import unittest
from collections import Counter, defaultdict
from pathlib import Path
from unittest import mock


SCRIPT = (
    Path(__file__).parents[1]
    / "scripts"
    / "build_formation_history_root_audit_v2.py"
)
SPEC = importlib.util.spec_from_file_location("formation_history_root_audit_v2", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class FormationHistoryRootAuditV2Tests(unittest.TestCase):
    def _write_json(self, path: Path, value: object) -> None:
        path.write_text(
            json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        path.chmod(0o640)

    def _write_jsonl(self, path: Path, values: list[dict[str, object]]) -> None:
        path.write_text(
            "".join(
                json.dumps(value, ensure_ascii=False, sort_keys=True) + "\n"
                for value in values
            ),
            encoding="utf-8",
        )
        path.chmod(0o640)

    def _lineage_rows(
        self,
        *,
        duplicate_fodb_device: bool = False,
        split_fodb_scene: bool = False,
    ) -> list[dict[str, object]]:
        rows: list[dict[str, object]] = []

        def add(
            image_id: str,
            *,
            dataset: str,
            group: str,
            exact_group: str,
            split: str,
            weight: float,
            eligible: bool,
            proxy: str,
            group_size: int,
            scene: str | None = None,
            device: str | None = None,
        ) -> None:
            fodb = dataset == "fodb"
            rows.append(
                {
                    "schema_version": audit.LINEAGE_SCHEMA,
                    "image_id": image_id,
                    "source_record_id": image_id,
                    "dataset": {"raise": "RAISE", "fivek": "MIT-Adobe FiveK", "fodb": "FODB"}[dataset],
                    "dataset_id": dataset,
                    "image_path": f"/proxy/{dataset}/{image_id.replace(':', '-')}.jpg",
                    "proxy_sha256": proxy,
                    "semantic_group_id": group,
                    "exact_duplicate_group_id": exact_group,
                    "split": split,
                    "fit_weight": weight,
                    "eligible_for_semantic_fit": eligible,
                    "eligible_for_generation": eligible and not fodb,
                    "eligible_for_generation_candidate_pool": fodb,
                    "generation_medoid_id": None if fodb else image_id,
                    "generation_selection_status": (
                        "pending_embedding_medoid"
                        if fodb
                        else ("selected" if eligible else "excluded_exact_duplicate_alias")
                    ),
                    "group_size": group_size,
                    "scene_id": scene,
                    "camera_device_id": device,
                }
            )

        add(
            "raise:representative",
            dataset="raise",
            group="semantic:raise-duplicate",
            exact_group="exact:raise-duplicate",
            split="train",
            weight=1.0,
            eligible=True,
            proxy="1" * 64,
            group_size=2,
        )
        add(
            "raise:alias",
            dataset="raise",
            group="semantic:raise-duplicate",
            exact_group="exact:raise-duplicate",
            split="train",
            weight=0.0,
            eligible=False,
            proxy="1" * 64,
            group_size=2,
        )
        add(
            "raise:single",
            dataset="raise",
            group="semantic:raise-single",
            exact_group="exact:raise-single",
            split="validation",
            weight=1.0,
            eligible=True,
            proxy="2" * 64,
            group_size=1,
        )
        add(
            "fivek:single",
            dataset="fivek",
            group="semantic:fivek-single",
            exact_group="exact:fivek-single",
            split="test",
            weight=1.0,
            eligible=True,
            proxy="3" * 64,
            group_size=1,
        )
        devices = ["fodb:d01", "fodb:d02", "fodb:d03"]
        if duplicate_fodb_device:
            devices[-1] = devices[0]
        for index, device in enumerate(devices, start=1):
            if split_fodb_scene and index == 1:
                group = "semantic:fodb-a"
                group_size = 1
                weight = 1.0
            elif split_fodb_scene:
                group = "semantic:fodb-b"
                group_size = 2
                weight = 0.5
            else:
                group = "semantic:fodb-scene"
                group_size = 3
                weight = 1 / 3
            add(
                f"fodb:d0{index}:scene-0001",
                dataset="fodb",
                group=group,
                exact_group=f"exact:fodb-{index}",
                split="train",
                weight=weight,
                eligible=True,
                proxy=str(index + 3) * 64,
                group_size=group_size,
                scene="fodb:scene-0001",
                device=device,
            )
        return rows

    def _summaries(
        self, rows: list[dict[str, object]], embedding: list[dict[str, object]]
    ) -> dict[str, object]:
        dataset_counts = Counter(str(row["dataset_id"]) for row in rows)
        split_records = Counter(str(row["split"]) for row in rows)
        groups: dict[str, list[dict[str, object]]] = defaultdict(list)
        exact: Counter[str] = Counter()
        for row in rows:
            groups[str(row["semantic_group_id"])].append(row)
            exact[str(row["exact_duplicate_group_id"])] += 1
        group_datasets = Counter(str(members[0]["dataset_id"]) for members in groups.values())
        group_splits = Counter(str(members[0]["split"]) for members in groups.values())
        group_dataset_splits = Counter(
            f"{members[0]['dataset_id']}:{members[0]['split']}"
            for members in groups.values()
        )
        embedding_datasets = Counter(str(row["dataset_id"]) for row in embedding)
        embedding_groups = {
            str(row["semantic_group_id"]): str(row["dataset_id"]) for row in embedding
        }
        return {
            "dataset_counts": dict(sorted(dataset_counts.items())),
            "split_records": dict(sorted(split_records.items())),
            "group_count": len(groups),
            "group_datasets": dict(sorted(group_datasets.items())),
            "group_splits": dict(sorted(group_splits.items())),
            "group_dataset_splits": dict(sorted(group_dataset_splits.items())),
            "exact_groups": len(exact),
            "duplicate_groups": sum(count > 1 for count in exact.values()),
            "embedding_datasets": dict(sorted(embedding_datasets.items())),
            "embedding_group_count": len(embedding_groups),
            "embedding_group_datasets": dict(
                sorted(Counter(embedding_groups.values()).items())
            ),
        }

    def _fixture(
        self,
        root: Path,
        *,
        duplicate_fodb_device: bool = False,
        split_fodb_scene: bool = False,
    ) -> dict[str, Path]:
        root.mkdir(parents=True, exist_ok=True)
        finalized: dict[str, str] = {}
        for dataset in audit.DATASETS:
            path = root / f"{dataset}_finalized_v1.jsonl"
            path.write_text(
                json.dumps({"dataset_id": dataset}, sort_keys=True) + "\n",
                encoding="utf-8",
            )
            path.chmod(0o640)
            finalized[str(path.resolve())] = sha256_file(path)

        rows = self._lineage_rows(
            duplicate_fodb_device=duplicate_fodb_device,
            split_fodb_scene=split_fodb_scene,
        )
        lineage = root / "joint_camera_lineage_v1.jsonl"
        self._write_jsonl(lineage, rows)
        lineage_sha256 = sha256_file(lineage)
        embedding_rows = [
            {
                "schema_version": audit.EMBEDDING_SCHEMA,
                "image_id": row["image_id"],
                "image_path": row["image_path"],
                "proxy_sha256": row["proxy_sha256"],
                "dataset_id": row["dataset_id"],
                "semantic_group_id": row["semantic_group_id"],
                "split": row["split"],
                "fit_weight": row["fit_weight"],
                "scene_id": row["scene_id"],
                "camera_device_id": row["camera_device_id"],
                "lineage_manifest_sha256": lineage_sha256,
            }
            for row in rows
            if row["eligible_for_semantic_fit"] is True
        ]
        embedding_rows.sort(key=lambda row: audit._embedding_order_key(str(row["image_id"])))
        embedding = root / "qwen3vl2b_input_manifest_v3_formal.jsonl"
        self._write_jsonl(embedding, embedding_rows)
        summaries = self._summaries(rows, embedding_rows)

        lineage_qa_value = {
            "schema_version": audit.LINEAGE_QA_SCHEMA,
            "status": "complete",
            "output": str(lineage.resolve()),
            "output_sha256": lineage_sha256,
            "input_manifest_mode": "finalized_proxy_manifest_v1",
            "input_finalized_manifests": finalized,
            "input_manifests": finalized,
            "records": len(rows),
            "records_by_dataset": summaries["dataset_counts"],
            "semantic_groups": summaries["group_count"],
            "semantic_groups_by_dataset": summaries["group_datasets"],
            "split_record_counts": summaries["split_records"],
            "split_group_counts": summaries["group_splits"],
            "semantic_group_fit_weight_sum_errors": 0,
            "semantic_groups_crossing_splits": 0,
            "matches_configured_semantic_group_count": True,
            "matches_expected_full_semantic_group_count": True,
            "matches_expected_full_semantic_groups_by_dataset": True,
            "dataset_balance_applied": False,
        }
        lineage_qa = root / "joint_camera_lineage_v1.qa.json"
        self._write_json(lineage_qa, lineage_qa_value)

        embedding_qa_value = {
            "schema_version": audit.EMBEDDING_QA_SCHEMA,
            "status": "complete",
            "lineage_manifest_path": str(lineage.resolve()),
            "lineage_manifest_sha256": lineage_sha256,
            "output_manifest_path": str(embedding.resolve()),
            "output_manifest_sha256": sha256_file(embedding),
            "records": len(embedding_rows),
            "records_by_dataset": summaries["embedding_datasets"],
            "semantic_groups": summaries["embedding_group_count"],
            "semantic_groups_by_dataset": summaries["embedding_group_datasets"],
            "sort_policy": audit.EMBEDDING_SORT_POLICY,
            "sort_namespace": audit.EMBEDDING_SORT_NAMESPACE,
            "dataset_balance_applied": False,
            "fit_weight_scope": "within_semantic_group_only",
        }
        embedding_qa = root / "qwen3vl2b_input_manifest_v3_formal.qa.json"
        self._write_json(embedding_qa, embedding_qa_value)

        prior_value = {
            "schema_version": audit.PRIOR_AUDIT_SCHEMA,
            "status": audit.PRIOR_AUDIT_STATUS,
            "inputs": {
                "lineage_path": "/superseded/path/joint_camera_lineage_v1.jsonl",
                "lineage_sha256": lineage_sha256,
                "lineage_records": len(rows),
                "input_finalized_manifests": finalized,
            },
            "dataset_records": summaries["dataset_counts"],
            "lineage_invariants": {
                "exact_groups": summaries["exact_groups"],
                "exact_duplicate_groups": summaries["duplicate_groups"],
                "semantic_groups": summaries["group_count"],
                "semantic_group_counts_by_dataset_and_split": summaries[
                    "group_dataset_splits"
                ],
                "semantic_group_fit_weight_sum_errors": 0,
                "semantic_groups_crossing_main_splits": 0,
            },
            "embedding_input": {
                "records": len(embedding_rows),
                "records_by_dataset": summaries["embedding_datasets"],
                "semantic_groups_after_fodb_medoid": summaries[
                    "embedding_group_count"
                ],
                "unique_proxy_sha256": len(embedding_rows),
            },
            "camera_nuisance_by_dataset": {"marker": "camera"},
            "codec_standardization": {"marker": "codec"},
            "white_balance_policy_by_dataset_and_main_split": {"marker": 1},
            "pre_generation_gate": {
                "status": "pending_joint_embedding_medoid_quota_and_label_plan",
                "required_controls": ["retain prior control"],
            },
            "main_split_scope": {"policy": "content_group_disjoint_v1"},
            "privacy_permissions": {
                "contains_stable_hmac_device_ids": True,
                "lineage_mode": "0o664",
                "recommended_maximum_mode": "0640",
            },
            "vision_external_holdout": {
                "input_manifest_references": 0,
                "lineage_record_references": 0,
                "status": "unseen_and_reserved",
            },
        }
        prior = root / "root_shortcut_audit_v1.json"
        self._write_json(prior, prior_value)
        return {
            "prior": prior,
            "lineage": lineage,
            "lineage_qa": lineage_qa,
            "embedding": embedding,
            "embedding_qa": embedding_qa,
        }

    def _build(self, fixture: dict[str, Path], output: Path) -> dict[str, object]:
        return audit.build_root_audit_v2(
            fixture["prior"],
            fixture["lineage"],
            fixture["lineage_qa"],
            fixture["embedding"],
            fixture["embedding_qa"],
            output,
        )

    def test_builds_reproducible_bound_v2_and_recomputes_invariants(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture = self._fixture(root)
            first_path = root / "root_shortcut_audit_v2-one.json"
            first = self._build(fixture, first_path)

            self.assertEqual(first["schema_version"], audit.AUDIT_SCHEMA)
            self.assertEqual(first["status"], audit.PRIOR_AUDIT_STATUS)
            self.assertEqual(first["dataset_records"], {"fivek": 1, "fodb": 3, "raise": 3})
            self.assertEqual(first["lineage_invariants"]["semantic_groups"], 4)
            self.assertEqual(first["lineage_invariants"]["semantic_groups_crossing_main_splits"], 0)
            self.assertEqual(first["lineage_invariants"]["semantic_group_fit_weight_sum_errors"], 0)
            self.assertEqual(first["embedding_input"]["records"], 6)
            self.assertEqual(first["embedding_input"]["raise_exact_duplicate_aliases_excluded"], 1)
            self.assertEqual(
                first["embedding_input"]["formal_embedding_policy"]["geometry_policy"],
                "square_three_crop",
            )
            self.assertEqual(
                first["embedding_input"]["formal_embedding_policy"]["geometry_target_size"],
                [512, 512],
            )
            self.assertFalse(first["embedding_extraction_gate"]["embedding_vectors_verified"])
            self.assertEqual(
                first["embedding_extraction_gate"]["status"], "pending_gpu_extraction"
            )
            self.assertEqual(
                first["pre_generation_gate"]["status"],
                "pending_formal_gpu_embedding_extraction_medoid_quota_and_label_plan",
            )
            self.assertEqual(
                first["fodb_embedding_invariants"]["scene_size_distribution"],
                {"3": 1},
            )
            self.assertEqual(first["fodb_embedding_invariants"]["unique_camera_device_ids"], 3)
            self.assertEqual(first["fodb_embedding_invariants"]["unique_scene_device_pairs"], 3)
            self.assertTrue(first["lineage_identity"]["byte_identical_to_prior_audited_lineage"])
            self.assertTrue(first["inputs"]["lineage_qa_contains_output_sha256"])
            self.assertEqual(first["inputs"]["prior_audit_sha256"], sha256_file(fixture["prior"]))
            self.assertEqual(first["inputs"]["lineage_qa_sha256"], sha256_file(fixture["lineage_qa"]))
            self.assertEqual(first["inputs"]["embedding_manifest_sha256"], sha256_file(fixture["embedding"]))
            self.assertEqual(first["camera_nuisance_by_dataset"], {"marker": "camera"})
            self.assertEqual(
                first["inherited_section_status"]["codec_standardization"],
                "inherited_due_to_identical_lineage_sha",
            )
            self.assertEqual(first["privacy_permissions"]["lineage_mode"], "0o640")
            self.assertTrue(
                first["privacy_permissions"][
                    "all_ordinary_sensitive_inputs_at_or_below_0640"
                ]
            )
            self.assertEqual(first["vision_external_holdout"]["embedding_token_references"], 0)
            self.assertEqual(oct(first_path.stat().st_mode & 0o777), "0o640")

            second_path = root / "root_shortcut_audit_v2-two.json"
            second = self._build(fixture, second_path)
            self.assertEqual(first, second)
            self.assertEqual(first_path.read_bytes(), second_path.read_bytes())

    def test_rejects_stale_lineage_and_embedding_qa(self) -> None:
        cases = [
            ("lineage_qa", "output_sha256", "0" * 64, "output_sha256 differs"),
            ("lineage_qa", "records", 999, "records differs"),
            ("lineage_qa", "semantic_groups", 999, "semantic_groups differs"),
            (
                "lineage_qa",
                "split_group_counts",
                {"train": 99, "validation": 1, "test": 1},
                "split_group_counts differs",
            ),
            (
                "lineage_qa",
                "semantic_group_fit_weight_sum_errors",
                1,
                "semantic_group_fit_weight_sum_errors differs",
            ),
            ("embedding_qa", "output_manifest_sha256", "0" * 64, "output hash differs"),
            ("embedding_qa", "records", 999, "records differs"),
        ]
        for index, (target, field, value, pattern) in enumerate(cases):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                fixture = self._fixture(root)
                qa_path = fixture[target]
                qa = json.loads(qa_path.read_text(encoding="utf-8"))
                qa[field] = value
                self._write_json(qa_path, qa)
                with self.assertRaisesRegex(ValueError, pattern):
                    self._build(fixture, root / f"must-not-exist-{index}.json")

    def test_rejects_changed_or_unreadable_finalized_manifest_binding(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture = self._fixture(root)
            finalized = root / "raise_finalized_v1.jsonl"
            finalized.write_bytes(finalized.read_bytes() + b"\n")
            finalized.chmod(0o640)
            with self.assertRaisesRegex(ValueError, "finalized manifest hash differs"):
                self._build(fixture, root / "must-not-exist.json")

    def test_rejects_permissions_wider_than_0640_for_sensitive_files(self) -> None:
        for target in ("prior", "lineage", "lineage_qa", "embedding", "embedding_qa"):
            with self.subTest(target=target), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                fixture = self._fixture(root)
                fixture[target].chmod(0o664)
                with self.assertRaisesRegex(PermissionError, "wider than 0640"):
                    self._build(fixture, root / "must-not-exist.json")

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture = self._fixture(root)
            (root / "fivek_finalized_v1.jsonl").chmod(0o644)
            with self.assertRaisesRegex(PermissionError, "wider than 0640"):
                self._build(fixture, root / "must-not-exist.json")

    def test_rejects_vision_token_in_embedding_dataset_or_path_scan(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture = self._fixture(root)
            rows = [json.loads(line) for line in fixture["embedding"].read_text().splitlines()]
            rows[0]["image_path"] = "/external/VISION/native/image.jpg"
            self._write_jsonl(fixture["embedding"], rows)
            qa = json.loads(fixture["embedding_qa"].read_text(encoding="utf-8"))
            qa["output_manifest_sha256"] = sha256_file(fixture["embedding"])
            self._write_json(fixture["embedding_qa"], qa)
            with self.assertRaisesRegex(ValueError, "VISION reference"):
                self._build(fixture, root / "must-not-exist.json")

    def test_rejects_fodb_duplicate_device_and_scene_to_group_violation(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture = self._fixture(root, duplicate_fodb_device=True)
            with self.assertRaisesRegex(ValueError, "repeats a camera device"):
                self._build(fixture, root / "must-not-exist.json")

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture = self._fixture(root, split_fodb_scene=True)
            with self.assertRaisesRegex(ValueError, "scenes cross semantic groups"):
                self._build(fixture, root / "must-not-exist.json")

    def test_no_clobber_preserves_v1_and_existing_v2(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture = self._fixture(root)
            prior_before = fixture["prior"].read_bytes()
            with self.assertRaisesRegex(ValueError, "output must be distinct"):
                self._build(fixture, fixture["prior"])
            self.assertEqual(fixture["prior"].read_bytes(), prior_before)

            output = root / "root_shortcut_audit_v2.json"
            output.write_text("do not replace\n", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                self._build(fixture, output)
            self.assertEqual(output.read_text(encoding="utf-8"), "do not replace\n")

    def test_revalidates_inputs_immediately_before_atomic_commit(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture = self._fixture(root)
            output = root / "must-not-exist.json"
            original = audit._compose_report

            def compose_and_mutate(**kwargs: object) -> dict[str, object]:
                report = original(**kwargs)
                target = fixture["embedding_qa"]
                target.write_bytes(target.read_bytes() + b"\n")
                target.chmod(0o640)
                return report

            with mock.patch.object(audit, "_compose_report", side_effect=compose_and_mutate):
                with self.assertRaisesRegex(RuntimeError, "changed after validation"):
                    self._build(fixture, output)
            self.assertFalse(output.exists())

    def test_rejects_duplicate_json_keys(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture = self._fixture(root)
            fixture["embedding_qa"].write_text(
                '{"schema_version":"one","schema_version":"two"}\n',
                encoding="utf-8",
            )
            fixture["embedding_qa"].chmod(0o640)
            with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
                self._build(fixture, root / "must-not-exist.json")


if __name__ == "__main__":
    unittest.main()
