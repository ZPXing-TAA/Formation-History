from __future__ import annotations

import copy
import importlib.util
import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock


SCRIPTS = Path(__file__).parents[1] / "scripts"


def load_script(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / filename)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


compiler = load_script(
    "formation_history_server_registry_config",
    "compile_formation_history_server_registry_config.py",
)
registry = load_script(
    "dataset_finalization_registry_for_server_flow",
    "build_dataset_finalization_registry.py",
)


class FormationHistoryServerRegistryConfigTests(unittest.TestCase):
    def _compile(self, *args: object, **kwargs: object) -> dict[str, object]:
        kwargs.setdefault("allow_nonserver_paths", True)
        return compiler.compile_inventory(*args, **kwargs)

    def test_checked_in_server_template_covers_every_required_role(self) -> None:
        template = (
            Path(__file__).parents[1]
            / "configs"
            / "formation_history_server_registry_inventory_v1.template.json"
        )
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "compiled-template.json"
            with self.assertRaisesRegex(ValueError, "unresolved inventory placeholder"):
                compiler.compile_inventory(template, output)
            config = compiler.compile_inventory(
                template, output, allow_placeholders=True
            )

        roles = [
            row.get("metadata", {}).get("formation_history_role")
            for row in config["artifacts"]
        ]
        counts = {role: roles.count(role) for role in compiler.ROLE_POLICIES}
        for role, policy in compiler.ROLE_POLICIES.items():
            self.assertGreaterEqual(counts[role], policy["minimum"])
            if policy["maximum"] is not None:
                self.assertLessEqual(counts[role], policy["maximum"])
        self.assertEqual(len(config["artifacts"]), 32)
        by_id = {row["artifact_id"]: row for row in config["artifacts"]}
        contract = by_id["formal-qwen-extraction-contract"]
        self.assertEqual(contract["status"], "canonical")
        self.assertEqual(
            contract["metadata"]["formation_history_role"],
            "embedding_extraction_contract",
        )
        self.assertEqual(by_id["formal-qwen-shard-plan"]["status"], "canonical")
        self.assertEqual(
            by_id["root-shortcut-audit-v2"]["status"], "valid_superseded"
        )
        self.assertEqual(
            by_id["post-embedding-shortcut-audit-v1"]["status"], "pending"
        )
        tool_paths = {
            row["path"]
            for row in by_id["canonical-dataset-construction-tools"]["key_files"]
        }
        self.assertIn("scripts/build_qwen_extraction_contract.py", tool_paths)
        self.assertIn(
            "scripts/build_formation_history_post_embedding_audit_v1.py",
            tool_paths,
        )
        self.assertEqual(
            by_id["dataset-construction-tools-v7"]["status"], "valid_superseded"
        )

    def test_checked_in_v5_inventory_freezes_the_post_embedding_transition(self) -> None:
        inventory = (
            Path(__file__).parents[1]
            / "configs"
            / "formation_history_server_registry_inventory_v5.server.json"
        )
        with tempfile.TemporaryDirectory() as directory:
            config = compiler.compile_inventory(
                inventory, Path(directory) / "compiled-v5.json"
            )

        self.assertEqual(len(config["artifacts"]), 34)
        by_id = {row["artifact_id"]: row for row in config["artifacts"]}
        self.assertEqual(
            by_id["root-shortcut-audit-v2"]["status"], "valid_superseded"
        )
        self.assertEqual(
            by_id["post-embedding-shortcut-audit-v1"]["status"], "canonical"
        )
        self.assertEqual(
            by_id["canonical-dataset-construction-tools"]["path"],
            str(compiler.V8_TOOL_BUNDLE_ROOT),
        )
        self.assertEqual(
            by_id["dataset-construction-tools-v7"]["path"],
            str(compiler.V7_TOOL_BUNDLE_ROOT),
        )
        for artifact_id in (
            "semantic-centers",
            "semantic-quotas",
            "semantic-generation-plan",
        ):
            self.assertEqual(by_id[artifact_id]["status"], "pending")
        status_counts = Counter(row["status"] for row in config["artifacts"])
        self.assertEqual(
            status_counts,
            Counter(
                {
                    "canonical": 21,
                    "valid_superseded": 9,
                    "pending": 3,
                    "failed_incomplete": 1,
                }
            ),
        )

    def _materialize_server_fixture(self, root: Path) -> None:
        files = {
            "formal-proxy/proxy_policy.json": "{}\n",
            "formal-proxy/manifest.jsonl": '{"proxy":"one"}\n',
            "fodb-source/README.md": "FODB acquisition evidence\n",
            "fodb-source/SHA256SUMS.local": "archive digest evidence\n",
            "fodb-source/manifests/fodb_orig_canonical_v1.jsonl": (
                '{"dataset":"fodb"}\n'
            ),
            "fodb-source/manifests/fodb_orig_canonical_v1.qa.json": (
                '{"status":"complete"}\n'
            ),
            "finalization/manifests/raise.jsonl": '{"dataset":"raise"}\n',
            "finalization/qa/finalization.json": '{"status":"complete"}\n',
            "finalization/lineage/joint.jsonl": '{"group":"new"}\n',
            "finalization/lineage/joint-old.jsonl": '{"group":"old"}\n',
            "valid-smoke/config.json": '{"geometry":"legacy"}\n',
            "valid-smoke/report.json": '{"status":"complete"}\n',
            "failed-pilot/config.json": '{"batch":16}\n',
            "failed-pilot/error.log": "out of memory\n",
            "embedding/input.jsonl": '{"image_id":"one"}\n',
            "embedding/input.qa.json": '{"status":"complete"}\n',
            "embedding/shards.json": '{"status":"complete"}\n',
            "embedding/extraction-contract.json": '{"contract":"formal"}\n',
            "legacy/embedding-manifest-v1.jsonl": '{"version":1}\n',
            "legacy/embedding-manifest-v2.jsonl": '{"version":2}\n',
            "legacy/stale-root-audit-v1.json": '{"status":"superseded"}\n',
            "qa/root_shortcut_audit_v2_v7.json": '{"status":"complete"}\n',
            "tools/scripts/extract_qwen3_vl_embeddings.py": "# extractor\n",
            "tools/scripts/build_semantic_group_prototypes.py": "# group builder\n",
            "tools/semantic_alignment/group_prototypes.py": "# group implementation\n",
            "tools/semantic_alignment/io.py": "# shared io helpers\n",
            "tools/scripts/build_qwen_embedding_shard_plan.py": "# shard planner\n",
            "tools/scripts/build_qwen_extraction_contract.py": "# contract builder\n",
            "tools/scripts/build_dataset_finalization_registry.py": "# registry\n",
            "tools/scripts/compile_formation_history_server_registry_config.py": (
                "# compiler\n"
            ),
            "tools/scripts/build_formation_history_root_audit_v2.py": (
                "# root audit\n"
            ),
            "tools/scripts/build_formation_history_post_embedding_audit_v1.py": (
                "# post-embedding audit\n"
            ),
        }
        for relative, content in files.items():
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        for relative in compiler.V7_TOOL_KEY_FILES:
            path = root / "tools-v7" / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"# v7 {relative}\n", encoding="utf-8")

    def _artifacts(self) -> list[dict[str, object]]:
        return [
            {
                "artifact_id": "fodb-source-acquisition-evidence",
                "role": "source_acquisition_evidence",
                "kind": "directory",
                "status": "canonical",
                "path": "fodb-source",
                "key_files": [
                    "README.md",
                    "SHA256SUMS.local",
                    "manifests/fodb_orig_canonical_v1.jsonl",
                    "manifests/fodb_orig_canonical_v1.qa.json",
                ],
                "description": "Canonical FODB acquisition and archive verification evidence.",
            },
            {
                "artifact_id": "formal-proxy",
                "role": "formal_proxy_bundle",
                "kind": "directory",
                "status": "canonical",
                "path": "formal-proxy",
                "key_files": ["proxy_policy.json", "manifest.jsonl"],
                "description": "Frozen three-source semantic JPEG proxy.",
            },
            {
                "artifact_id": "finalization-evidence",
                "role": "finalization_evidence_bundle",
                "kind": "directory",
                "status": "canonical",
                "path": "finalization",
                "key_files": [
                    "manifests/raise.jsonl",
                    "qa/finalization.json",
                ],
                "description": "Canonical manifests, source ledgers, overlays, and QA.",
            },
            {
                "artifact_id": "joint-lineage",
                "role": "joint_lineage",
                "kind": "file",
                "status": "canonical",
                "path": "finalization/lineage/joint.jsonl",
                "description": "Current content-disjoint joint lineage.",
            },
            {
                "artifact_id": "joint-lineage-old",
                "role": "superseded_lineage",
                "kind": "file",
                "status": "valid_superseded",
                "path": "finalization/lineage/joint-old.jsonl",
                "description": "Valid earlier lineage retained for provenance.",
            },
            {
                "artifact_id": "qwen-smoke-legacy-geometry",
                "role": "valid_superseded_pilot",
                "kind": "directory",
                "status": "valid_superseded",
                "path": "valid-smoke",
                "key_files": ["config.json", "report.json"],
                "description": (
                    "Valid smoke artifact superseded by square fixed-grid geometry and "
                    "strict image-preprocess/content-binding pipeline."
                ),
            },
            {
                "artifact_id": "failed-pilot",
                "role": "failed_incomplete_pilot",
                "kind": "directory",
                "status": "failed_incomplete",
                "path": "failed-pilot",
                "key_files": ["config.json", "error.log"],
                "description": "Incomplete pilot retained as failure evidence only.",
            },
            {
                "artifact_id": "embedding-manifest-v1-old",
                "role": "superseded_embedding_manifest_v1",
                "kind": "file",
                "status": "valid_superseded",
                "path": "legacy/embedding-manifest-v1.jsonl",
                "description": "Earlier valid embedding manifest v1.",
            },
            {
                "artifact_id": "embedding-manifest-v2-old",
                "role": "superseded_embedding_manifest_v2",
                "kind": "file",
                "status": "valid_superseded",
                "path": "legacy/embedding-manifest-v2.jsonl",
                "description": "Earlier valid embedding manifest v2.",
            },
            {
                "artifact_id": "root-shortcut-audit-v1",
                "role": "superseded_root_shortcut_audit_v1",
                "kind": "file",
                "status": "valid_superseded",
                "path": "legacy/stale-root-audit-v1.json",
                "description": "Valid stale-root audit superseded by final lineage QA.",
            },
            {
                "artifact_id": "root-shortcut-audit-v2",
                "role": "root_shortcut_audit_v2",
                "kind": "file",
                "status": "valid_superseded",
                "path": "qa/root_shortcut_audit_v2_v7.json",
                "description": "Superseded pre-embedding root and shortcut audit v2.",
            },
            {
                "artifact_id": "post-embedding-shortcut-audit-v1",
                "role": "post_embedding_shortcut_audit",
                "kind": "file",
                "status": "pending",
                "path": "qa/post_embedding_shortcut_audit_v1.json",
                "description": "Pending formal post-embedding shortcut audit.",
            },
            {
                "artifact_id": "embedding-manifest",
                "role": "embedding_manifest",
                "kind": "file",
                "status": "canonical",
                "path": "embedding/input.jsonl",
                "description": "Canonical full three-source embedding manifest.",
            },
            {
                "artifact_id": "embedding-shard-plan",
                "role": "embedding_shard_plan",
                "kind": "file",
                "status": "canonical",
                "path": "embedding/shards.json",
                "description": "Expected deterministic full-extraction shard plan path.",
            },
            {
                "artifact_id": "formal-qwen-extraction-contract",
                "role": "embedding_extraction_contract",
                "kind": "file",
                "status": "canonical",
                "path": "embedding/extraction-contract.json",
                "description": "Frozen pre-GPU Qwen extraction contract.",
            },
            {
                "artifact_id": "embedding-manifest-qa",
                "role": "embedding_manifest_qa",
                "kind": "file",
                "status": "canonical",
                "path": "embedding/input.qa.json",
                "description": "Completed canonical embedding-manifest QA report.",
            },
            {
                "artifact_id": "formal-qwen-shard-bundle",
                "role": "embedding_shard_bundle",
                "kind": "directory",
                "status": "pending",
                "path": "embedding/parts",
                "description": "Pending validated shard arrays and sidecars.",
            },
            {
                "artifact_id": "embedding-store",
                "role": "embedding_store",
                "kind": "file",
                "status": "pending",
                "path": "embedding/qwen3vl2b.npy",
                "description": "Pending full Qwen embedding array.",
            },
            {
                "artifact_id": "embedding-store-metadata",
                "role": "embedding_store_metadata",
                "kind": "file",
                "status": "pending",
                "path": "embedding/qwen3vl2b.npy.meta.json",
                "description": "Pending merged embedding metadata.",
            },
            {
                "artifact_id": "embedding-image-id-index",
                "role": "embedding_image_id_index",
                "kind": "file",
                "status": "pending",
                "path": "embedding/qwen3vl2b.npy.image_ids.jsonl",
                "description": "Pending merged embedding image-ID index.",
            },
            {
                "artifact_id": "semantic-prototypes",
                "role": "semantic_prototype_store",
                "kind": "file",
                "status": "pending",
                "path": "prototypes/semantic-prototypes.npy",
                "description": "Pending lineage-safe group prototype array.",
            },
            {
                "artifact_id": "semantic-prototype-metadata",
                "role": "semantic_prototype_metadata",
                "kind": "file",
                "status": "pending",
                "path": "prototypes/semantic-prototypes.npy.meta.json",
                "description": "Pending semantic prototype metadata.",
            },
            {
                "artifact_id": "semantic-group-index",
                "role": "semantic_group_index",
                "kind": "file",
                "status": "pending",
                "path": "prototypes/semantic-prototypes.groups.jsonl",
                "description": "Pending global semantic group index.",
            },
            {
                "artifact_id": "semantic-train-index",
                "role": "semantic_train_index",
                "kind": "file",
                "status": "pending",
                "path": "prototypes/semantic-prototypes.train.jsonl",
                "description": "Pending train-only center-fit index.",
            },
            {
                "artifact_id": "semantic-prototype-report",
                "role": "semantic_prototype_report",
                "kind": "file",
                "status": "pending",
                "path": "prototypes/semantic-prototypes.report.json",
                "description": "Pending semantic prototype aggregation report.",
            },
            {
                "artifact_id": "fodb-medoid-overlay",
                "role": "fodb_medoid_overlay",
                "kind": "file",
                "status": "pending",
                "path": "prototypes/fodb-medoid-overlay.jsonl",
                "description": "Pending FODB scene-medoid overlay.",
            },
            {
                "artifact_id": "semantic-centers",
                "role": "semantic_center_store",
                "kind": "file",
                "status": "pending",
                "path": "semantic-plan/centers.npy",
                "description": "Pending train-only fitted semantic centers.",
            },
            {
                "artifact_id": "semantic-quotas",
                "role": "semantic_quota_plan",
                "kind": "file",
                "status": "pending",
                "path": "semantic-plan/quotas.json",
                "description": "Pending frozen cross-dataset semantic quotas.",
            },
            {
                "artifact_id": "semantic-generation-plan",
                "role": "semantic_generation_plan",
                "kind": "file",
                "status": "pending",
                "path": "semantic-plan/generation-plan.json",
                "description": "Pending shortcut-controlled generation plan.",
            },
            {
                "artifact_id": "canonical-dataset-construction-tools",
                "role": "canonical_tool_bundle",
                "kind": "directory",
                "status": "canonical",
                "path": "tools",
                "key_files": [
                    "scripts/extract_qwen3_vl_embeddings.py",
                    "scripts/build_semantic_group_prototypes.py",
                    "semantic_alignment/group_prototypes.py",
                    "semantic_alignment/io.py",
                    "scripts/build_qwen_embedding_shard_plan.py",
                    "scripts/build_qwen_extraction_contract.py",
                    "scripts/build_dataset_finalization_registry.py",
                    "scripts/compile_formation_history_server_registry_config.py",
                    "scripts/build_formation_history_root_audit_v2.py",
                    "scripts/build_formation_history_post_embedding_audit_v1.py",
                ],
                "description": "Frozen extractor, group, planner, and registry tools.",
            },
            {
                "artifact_id": "dataset-construction-tools-v7",
                "role": "superseded_tool_bundle_v7",
                "kind": "directory",
                "status": "valid_superseded",
                "path": "tools-v7",
                "key_files": sorted(compiler.V7_TOOL_KEY_FILES),
                "description": "Superseded v7 tool bundle retained as evidence.",
            },
        ]

    def _inventory_value(
        self,
        root: Path,
        artifacts: list[dict[str, object]] | None = None,
    ) -> dict[str, object]:
        return {
            "schema_version": compiler.INVENTORY_SCHEMA,
            "registry_id": "formation-history-finalization-test",
            "base_dir": str(root.resolve()),
            "artifacts": self._artifacts() if artifacts is None else artifacts,
        }

    def _v5_artifacts(self) -> list[dict[str, object]]:
        artifacts = copy.deepcopy(self._artifacts())
        shard_bundle = next(
            row for row in artifacts if row["role"] == "embedding_shard_bundle"
        )
        shard_bundle["status"] = "canonical"
        shard_bundle["key_files"] = [
            path
            for index in range(compiler.FORMAL_SHARD_COUNT)
            for path in (
                f"part-{index:03d}.npy",
                f"part-{index:03d}.npy.meta.json",
                f"part-{index:03d}.npy.image_ids.jsonl",
            )
        ]
        canonical_roles = {
            "embedding_store",
            "embedding_store_metadata",
            "embedding_image_id_index",
            "semantic_prototype_store",
            "semantic_prototype_metadata",
            "semantic_group_index",
            "semantic_train_index",
            "semantic_prototype_report",
            "fodb_medoid_overlay",
            "post_embedding_shortcut_audit",
        }
        for artifact in artifacts:
            if artifact["role"] in canonical_roles:
                artifact["status"] = "canonical"
        return artifacts

    def _write_inventory(
        self,
        root: Path,
        value: dict[str, object],
        *,
        name: str = "server-inventory.json",
    ) -> Path:
        path = root / name
        path.write_text(
            json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        return path

    def test_compiles_profile_then_generic_builder_measures_every_existing_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._materialize_server_fixture(root)
            inventory = self._write_inventory(root, self._inventory_value(root))
            config_path = root / "compiled-config.json"

            config = self._compile(inventory, config_path)

            self.assertEqual(config["schema_version"], registry.CONFIG_SCHEMA)
            self.assertEqual(len(config["artifacts"]), 32)
            serialized_config = json.dumps(config, sort_keys=True)
            self.assertNotIn("expected_sha256", serialized_config)
            self.assertNotIn("expected_size_bytes", serialized_config)
            by_id = {row["artifact_id"]: row for row in config["artifacts"]}
            contract = by_id["formal-qwen-extraction-contract"]
            self.assertEqual(contract["status"], "canonical")
            self.assertEqual(
                contract["metadata"]["formation_history_role"],
                "embedding_extraction_contract",
            )
            self.assertEqual(
                by_id["root-shortcut-audit-v2"]["status"], "valid_superseded"
            )
            post_audit = by_id["post-embedding-shortcut-audit-v1"]
            self.assertEqual(post_audit["status"], "pending")
            self.assertTrue(post_audit["allow_missing"])
            source_metadata = by_id["fodb-source-acquisition-evidence"]["metadata"]
            self.assertEqual(source_metadata["archive_hash_evidence"], "SHA256SUMS.local")
            self.assertFalse(source_metadata["archive_payload_rehashed_by_registry"])
            self.assertIn(
                "read-only sha256sum -c",
                source_metadata["archive_hash_verification"],
            )
            pending = by_id["embedding-store"]
            self.assertEqual(pending["status"], "pending")
            self.assertTrue(pending["allow_missing"])
            self.assertEqual(
                pending["metadata"]["pending_expected_path"],
                str((root / "embedding/qwen3vl2b.npy").resolve()),
            )

            final_path = root / "dataset-finalization-registry.json"
            final = registry.build_registry(config_path, final_path)
            final_by_id = {row["artifact_id"]: row for row in final["artifacts"]}
            self.assertTrue(final_by_id["formal-proxy"]["exists"])
            self.assertEqual(final_by_id["formal-proxy"]["key_file_count"], 2)
            self.assertFalse(final_by_id["embedding-store"]["exists"])
            inventory_row = final_by_id[
                compiler.RESERVED_INVENTORY_ARTIFACT_ID
            ]
            assertions = inventory_row["metadata"]["profile_assertions"]
            self.assertEqual(
                assertions["development_candidate_datasets"],
                ["raise", "mit_adobe_fivek", "fodb_original"],
            )
            self.assertEqual(
                assertions["external_generalization_holdout_datasets"],
                ["vision"],
            )
            self.assertEqual(
                assertions["vision_references_in_development_registry"], 0
            )
            self.assertFalse(assertions["private_key_material_included"])
            self.assertFalse(
                assertions[
                    "converter_implementation_hash_bound_at_proxy_generation"
                ]
            )
            self.assertIn(
                "retrospective evidence",
                assertions["converter_implementation_binding_limitation"],
            )

    def test_accepts_v5_post_embedding_state_with_later_plans_pending(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inventory = self._write_inventory(
                root,
                self._inventory_value(root, self._v5_artifacts()),
                name="v5-inventory.json",
            )
            config = self._compile(inventory, root / "v5-config.json")
            by_id = {row["artifact_id"]: row for row in config["artifacts"]}

            self.assertEqual(
                by_id["root-shortcut-audit-v2"]["status"], "valid_superseded"
            )
            self.assertEqual(
                by_id["post-embedding-shortcut-audit-v1"]["status"], "canonical"
            )
            self.assertEqual(
                by_id["canonical-dataset-construction-tools"]["status"], "canonical"
            )
            self.assertEqual(
                by_id["dataset-construction-tools-v7"]["status"], "valid_superseded"
            )
            for artifact_id in (
                "semantic-centers",
                "semantic-quotas",
                "semantic-generation-plan",
            ):
                self.assertEqual(by_id[artifact_id]["status"], "pending")

    def test_rejects_missing_role_wrong_status_kind_and_directory_without_keys(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            base = self._artifacts()
            cases: list[tuple[str, list[dict[str, object]], str]] = []

            missing = [dict(row) for row in base if row["role"] != "embedding_store"]
            cases.append(("missing", missing, "embedding_store.*found 0"))

            wrong_status = [dict(row) for row in base]
            wrong_status[0]["status"] = "valid_superseded"
            cases.append(("status", wrong_status, "status.*invalid for role"))

            wrong_kind = [dict(row) for row in base]
            joint_index = next(
                index
                for index, row in enumerate(wrong_kind)
                if row["role"] == "joint_lineage"
            )
            wrong_kind[joint_index]["kind"] = "directory"
            cases.append(("kind", wrong_kind, "kind must be 'file'"))

            no_keys = [dict(row) for row in base]
            no_keys[0].pop("key_files")
            cases.append(("keys", no_keys, "requires key_files"))

            for index, (case, artifacts, pattern) in enumerate(cases):
                with self.subTest(case=case):
                    inventory = self._write_inventory(
                        root,
                        self._inventory_value(root, artifacts),
                        name=f"invalid-{index}.json",
                    )
                    with self.assertRaisesRegex(ValueError, pattern):
                        self._compile(
                            inventory, root / f"invalid-{index}.compiled.json"
                        )

    def test_rejects_manual_hashes_vision_references_and_private_material(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            mutations = [
                ("hash", "expected_sha256", "a" * 64, "may not manually supply"),
                ("size", "size_bytes", 123, "may not manually supply"),
                ("vision", "path", "external/VISION/image.jpg", "VISION may not"),
                ("private", "path", "private/device-hmac-v1.key", "private key"),
            ]
            for index, (case, field, value, pattern) in enumerate(mutations):
                with self.subTest(case=case):
                    artifacts = [dict(row) for row in self._artifacts()]
                    artifacts[0][field] = value
                    inventory = self._write_inventory(
                        root,
                        self._inventory_value(root, artifacts),
                        name=f"forbidden-{index}.json",
                    )
                    with self.assertRaisesRegex(ValueError, pattern):
                        self._compile(
                            inventory, root / f"forbidden-{index}.compiled.json"
                        )

            scope = self._inventory_value(root)
            scope["base_dir"] = "/data0/xzp/dataset/VISION"
            inventory = self._write_inventory(root, scope, name="forbidden-scope.json")
            with self.assertRaisesRegex(ValueError, "VISION may not"):
                self._compile(inventory, root / "scope.compiled.json")

            wrong_server_root = self._write_inventory(
                root,
                self._inventory_value(root),
                name="wrong-server-root.json",
            )
            with self.assertRaisesRegex(ValueError, "server inventory base_dir must be"):
                compiler.compile_inventory(
                    wrong_server_root, root / "wrong-server-root.compiled.json"
                )

    def test_rejects_role_aliases_incomplete_bundles_and_mixed_component_status(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cases: list[tuple[str, list[dict[str, object]], str]] = []

            wrong_semantic_id = copy.deepcopy(self._artifacts())
            v1 = next(
                row
                for row in wrong_semantic_id
                if row["role"] == "superseded_embedding_manifest_v1"
            )
            v1["artifact_id"] = "arbitrary-valid-file"
            cases.append(("semantic-id", wrong_semantic_id, "requires artifact_id"))

            incomplete_tools = copy.deepcopy(self._artifacts())
            tools = next(
                row
                for row in incomplete_tools
                if row["role"] == "canonical_tool_bundle"
            )
            tools["key_files"] = list(tools["key_files"])[1:]
            cases.append(("tools", incomplete_tools, "missing required key files"))

            missing_contract_builder = copy.deepcopy(self._artifacts())
            tools = next(
                row
                for row in missing_contract_builder
                if row["role"] == "canonical_tool_bundle"
            )
            tools["key_files"] = [
                path
                for path in tools["key_files"]
                if path != "scripts/build_qwen_extraction_contract.py"
            ]
            cases.append(
                (
                    "contract-builder",
                    missing_contract_builder,
                    "build_qwen_extraction_contract.py",
                )
            )

            missing_post_audit_builder = copy.deepcopy(self._artifacts())
            tools = next(
                row
                for row in missing_post_audit_builder
                if row["role"] == "canonical_tool_bundle"
            )
            tools["key_files"] = [
                path
                for path in tools["key_files"]
                if path
                != "scripts/build_formation_history_post_embedding_audit_v1.py"
            ]
            cases.append(
                (
                    "post-audit-builder",
                    missing_post_audit_builder,
                    "build_formation_history_post_embedding_audit_v1.py",
                )
            )

            canonical_root_with_canonical_post_audit = self._v5_artifacts()
            root_audit = next(
                row
                for row in canonical_root_with_canonical_post_audit
                if row["role"] == "root_shortcut_audit_v2"
            )
            root_audit["status"] = "canonical"
            cases.append(
                (
                    "root-audit-not-superseded",
                    canonical_root_with_canonical_post_audit,
                    "requires root shortcut audit v2 to be valid_superseded",
                )
            )

            wrong_root_audit_path = copy.deepcopy(self._artifacts())
            root_audit = next(
                row
                for row in wrong_root_audit_path
                if row["role"] == "root_shortcut_audit_v2"
            )
            root_audit["path"] = "qa/root_shortcut_audit_v2.json"
            cases.append(
                (
                    "root-audit-path",
                    wrong_root_audit_path,
                    "requires path 'qa/root_shortcut_audit_v2_v7.json'",
                )
            )

            wrong_post_audit_id = copy.deepcopy(self._artifacts())
            post_audit = next(
                row
                for row in wrong_post_audit_id
                if row["role"] == "post_embedding_shortcut_audit"
            )
            post_audit["artifact_id"] = "arbitrary-post-audit"
            cases.append(
                ("post-audit-id", wrong_post_audit_id, "requires artifact_id")
            )

            wrong_post_audit_path = copy.deepcopy(self._artifacts())
            post_audit = next(
                row
                for row in wrong_post_audit_path
                if row["role"] == "post_embedding_shortcut_audit"
            )
            post_audit["path"] = "qa/post_embedding_audit.json"
            cases.append(
                (
                    "post-audit-path",
                    wrong_post_audit_path,
                    "requires path 'qa/post_embedding_shortcut_audit_v1.json'",
                )
            )

            invalid_v7_keys = copy.deepcopy(self._artifacts())
            v7_tools = next(
                row
                for row in invalid_v7_keys
                if row["role"] == "superseded_tool_bundle_v7"
            )
            v7_tools["key_files"] = list(v7_tools["key_files"])[1:]
            cases.append(
                ("v7-tool-keys", invalid_v7_keys, "key files must be exactly")
            )

            premature_post_audit = copy.deepcopy(self._artifacts())
            post_audit = next(
                row
                for row in premature_post_audit
                if row["role"] == "post_embedding_shortcut_audit"
            )
            post_audit["status"] = "canonical"
            cases.append(
                (
                    "post-audit-before-embedding",
                    premature_post_audit,
                    "requires a canonical embedding store",
                )
            )

            post_audit_before_prototypes = self._v5_artifacts()
            for artifact in post_audit_before_prototypes:
                if artifact["role"] in {
                    "semantic_prototype_store",
                    "semantic_prototype_metadata",
                    "semantic_group_index",
                    "semantic_train_index",
                    "semantic_prototype_report",
                    "fodb_medoid_overlay",
                }:
                    artifact["status"] = "pending"
            cases.append(
                (
                    "post-audit-before-prototypes",
                    post_audit_before_prototypes,
                    "requires canonical semantic prototypes",
                )
            )

            wrong_contract_id = copy.deepcopy(self._artifacts())
            contract = next(
                row
                for row in wrong_contract_id
                if row["role"] == "embedding_extraction_contract"
            )
            contract["artifact_id"] = "arbitrary-extraction-contract"
            cases.append(
                ("contract-id", wrong_contract_id, "requires artifact_id")
            )

            contract_without_canonical_plan = copy.deepcopy(self._artifacts())
            shard_plan = next(
                row
                for row in contract_without_canonical_plan
                if row["role"] == "embedding_shard_plan"
            )
            shard_plan["status"] = "pending"
            cases.append(
                (
                    "contract-plan-status",
                    contract_without_canonical_plan,
                    "canonical extraction contract requires a canonical shard plan",
                )
            )

            incomplete_shards = copy.deepcopy(self._artifacts())
            shard_plan = next(
                row
                for row in incomplete_shards
                if row["role"] == "embedding_shard_plan"
            )
            shard_plan["status"] = "canonical"
            shard_bundle = next(
                row
                for row in incomplete_shards
                if row["role"] == "embedding_shard_bundle"
            )
            shard_bundle["status"] = "canonical"
            shard_bundle["key_files"] = [
                "part-000.npy",
                "part-000.npy.meta.json",
                "part-000.npy.image_ids.jsonl",
            ]
            cases.append(("shards", incomplete_shards, "exactly 9 part arrays"))

            mixed_embedding = copy.deepcopy(self._artifacts())
            embedding = next(
                row
                for row in mixed_embedding
                if row["role"] == "embedding_store"
            )
            embedding["status"] = "canonical"
            cases.append(("mixed-status", mixed_embedding, "statuses must match"))

            source_archive = copy.deepcopy(self._artifacts())
            source = next(
                row
                for row in source_archive
                if row["role"] == "source_acquisition_evidence"
            )
            source["key_files"] = list(source["key_files"]) + ["FODB.zip"]
            cases.append(("source-archive", source_archive, "key files must be exactly"))

            for index, (case, artifacts, pattern) in enumerate(cases):
                with self.subTest(case=case):
                    inventory = self._write_inventory(
                        root,
                        self._inventory_value(root, artifacts),
                        name=f"semantic-invalid-{index}.json",
                    )
                    with self.assertRaisesRegex(ValueError, pattern):
                        self._compile(
                            inventory, root / f"semantic-invalid-{index}.compiled.json"
                        )

    def test_protects_inventory_output_and_atomic_no_clobber(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inventory = self._write_inventory(root, self._inventory_value(root))
            inventory_before = inventory.read_bytes()
            with self.assertRaisesRegex(ValueError, "paths must be distinct"):
                self._compile(inventory, inventory, overwrite=True)
            self.assertEqual(inventory.read_bytes(), inventory_before)

            existing = root / "existing-config.json"
            existing.write_text("do not replace\n", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                self._compile(inventory, existing)
            self.assertEqual(existing.read_text(encoding="utf-8"), "do not replace\n")

            racing = root / "racing-config.json"
            original_validate = compiler._validate_role_cardinality

            def validate_and_create_output(*args: object, **kwargs: object) -> None:
                original_validate(*args, **kwargs)
                racing.write_text("created concurrently\n", encoding="utf-8")

            with mock.patch.object(
                compiler,
                "_validate_role_cardinality",
                side_effect=validate_and_create_output,
            ):
                with self.assertRaisesRegex(FileExistsError, "appeared during construction"):
                    self._compile(inventory, racing)
            self.assertEqual(
                racing.read_text(encoding="utf-8"), "created concurrently\n"
            )
            self.assertEqual(list(root.glob(".racing-config.json.*.tmp")), [])

    def test_revalidates_inventory_immediately_before_commit(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inventory = self._write_inventory(root, self._inventory_value(root))
            output = root / "must-not-write.json"
            original_validate = compiler._validate_role_cardinality

            def validate_and_mutate_inventory(*args: object, **kwargs: object) -> None:
                original_validate(*args, **kwargs)
                inventory.write_bytes(inventory.read_bytes() + b"\n")

            with mock.patch.object(
                compiler,
                "_validate_role_cardinality",
                side_effect=validate_and_mutate_inventory,
            ):
                with self.assertRaisesRegex(RuntimeError, "changed after validation"):
                    self._compile(inventory, output)
            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
