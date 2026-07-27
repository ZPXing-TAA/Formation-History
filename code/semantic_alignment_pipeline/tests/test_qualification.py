from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from jsonschema import Draft202012Validator

from semantic_alignment.qualification import (
    initialize_run_root,
    load_semantic_registry,
    qualification_cell_id,
    validate_qualification_record,
    write_json,
)


PIPELINE_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = PIPELINE_ROOT.parents[1]
SCHEMA = REPO_ROOT / "data" / "schemas" / "formation_qualification_v1.schema.json"
REGISTRY = PIPELINE_ROOT / "configs" / "fhv2_matched_semantic_plan_smoke_v1.json"
BUILDER = PIPELINE_ROOT / "scripts" / "fhv2_qualification_v1" / "build_phase_ab_smoke.py"


class QualificationContractTests(unittest.TestCase):
    def _build_unblocked_p6_record(self, temporary: str) -> tuple[Path, dict]:
        root = Path(temporary) / "qualification-run"
        run_id = "fhv2-candidate-s-unit-test"
        initialize_run_root(root, run_id)
        preflight = {
            "schema_version": "fhv2_flux_fill_preflight_v1",
            "run_id": run_id,
            "quota_credit": 0,
            "formal_admission": False,
            "model_launch_attempted": False,
            "model_smoke_allowed": True,
            "blockers": [],
            "rights": {"reviewed_at": "2026-07-27T00:00:00Z"},
        }
        preflight_path = root / "preflight" / "flux_fill.json"
        write_json(preflight_path, preflight)
        environment = dict(os.environ)
        environment["PYTHONPATH"] = str(PIPELINE_ROOT)
        result = subprocess.run(
            [
                sys.executable,
                str(BUILDER),
                "--root",
                str(root),
                "--run-id",
                run_id,
                "--schema",
                str(SCHEMA),
                "--semantic-registry",
                str(REGISTRY),
                "--preflight",
                str(preflight_path),
            ],
            cwd=PIPELINE_ROOT,
            env=environment,
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
        record = json.loads(
            (root / "fixtures" / "expected_pass" / "p6_entity_add_request.json").read_text(
                encoding="utf-8"
            )
        )
        return root, record

    def test_quota_credit_one_is_rejected_without_writing_a_fixture(self) -> None:
        schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        quota_schema = schema["properties"]["quota_credit"]
        self.assertTrue(list(Draft202012Validator(quota_schema).iter_errors(1)))

    def test_cell_id_uses_all_four_frozen_fields(self) -> None:
        base = {
            "part": 6,
            "producer_or_model_family": "black-forest-labs/FLUX.1-Fill-dev",
            "operation_family": "entity_add",
            "recipe_version": "r1",
        }
        expected = qualification_cell_id(base)
        for key, replacement in (
            ("part", 5),
            ("producer_or_model_family", "other"),
            ("operation_family", "entity_remove"),
            ("recipe_version", "r2"),
        ):
            changed = dict(base)
            changed[key] = replacement
            self.assertNotEqual(qualification_cell_id(changed), expected)

    def test_run_root_refuses_existing_directory(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            existing = Path(temporary) / "existing"
            existing.mkdir()
            with self.assertRaises(FileExistsError):
                initialize_run_root(existing, "test-run")

    def test_phase_ab_fixture_expectations_close(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "qualification-run"
            run_id = "fhv2-phase-ab-unit-test"
            initialize_run_root(root, run_id)
            preflight = {
                "schema_version": "fhv2_flux_fill_preflight_v1",
                "run_id": run_id,
                "quota_credit": 0,
                "formal_admission": False,
                "model_launch_attempted": False,
                "model_smoke_allowed": False,
                "blockers": ["gated_approval_missing", "FluxFillPipeline_unavailable"],
                "rights": {"reviewed_at": "2026-07-27T00:00:00Z"},
            }
            preflight_path = root / "preflight" / "flux_fill.json"
            write_json(preflight_path, preflight)
            environment = dict(os.environ)
            environment["PYTHONPATH"] = str(PIPELINE_ROOT)
            result = subprocess.run(
                [
                    sys.executable,
                    str(BUILDER),
                    "--root",
                    str(root),
                    "--run-id",
                    run_id,
                    "--schema",
                    str(SCHEMA),
                    "--semantic-registry",
                    str(REGISTRY),
                    "--preflight",
                    str(preflight_path),
                ],
                cwd=PIPELINE_ROOT,
                env=environment,
                capture_output=True,
                text=True,
                timeout=120,
            )
            self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
            summary = json.loads(
                (root / "results" / "phase_ab_smoke_results.json").read_text(encoding="utf-8")
            )
            self.assertTrue(summary["all_expectations_matched"])
            self.assertFalse(summary["production_admission_granted"])
            self.assertFalse(summary["p6_model_smoke_executed"])
            self.assertGreaterEqual(summary["expected_pass"], 11)
            self.assertGreaterEqual(summary["expected_fail"], 12)
            p6_manifest = json.loads(
                (root / "manifests" / "p6_four_operation_requests.json").read_text(encoding="utf-8")
            )
            self.assertEqual(
                {item["operation_family"] for item in p6_manifest["requests"]},
                {"entity_add", "entity_remove", "entity_replace", "attribute_modify"},
            )
            self.assertEqual(len({item["qualification_cell_id"] for item in p6_manifest["requests"]}), 4)
            ledger_rows = [
                json.loads(line)
                for line in (root / "attempts" / "attempt_ledger.jsonl").read_text(encoding="utf-8").splitlines()
            ]
            self.assertEqual(len(ledger_rows), summary["records"])
            self.assertTrue(all(row["quota_credit"] == 0 for row in ledger_rows))

    def test_candidate_s_is_valid_only_while_pending_and_non_admitted(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root, record = self._build_unblocked_p6_record(temporary)
            record["layers"]["S"].update(
                {
                    "status": "candidate_pending_human_review",
                    "evidence_type": "source_output_delta_candidate",
                    "human_review_status": "pending",
                }
            )
            schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
            self.assertFalse(list(Draft202012Validator(schema).iter_errors(record)))
            semantic_plans = load_semantic_registry(REGISTRY)
            self.assertFalse(validate_qualification_record(record, semantic_plans=semantic_plans, root=root))

            record["component_admission"]["portable_component_pass"]["status"] = "pass"
            record["component_admission"]["full_sample_pass"]["status"] = "pass"
            errors = validate_qualification_record(record, semantic_plans=semantic_plans, root=root)
            self.assertIn("a candidate S cannot support full_sample_pass", errors)

    def test_failed_no_output_attempt_has_an_explicit_nonfabricated_s_state(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root, record = self._build_unblocked_p6_record(temporary)
            record["attempt"]["status"] = "failed"
            record["attempt"]["output_assets"] = []
            record["attempt"]["failure_code"] = "INFERENCE_RUNTIME_ERROR"
            record["layers"]["S"] = {
                "status": "not_established_no_output",
                "asset": None,
                "coordinate_space": "canonical_1024_pixels",
                "established_after_edit": True,
                "evidence_type": "no_output_attempt_failed",
                "human_review_status": "not_applicable_no_output",
            }
            schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
            self.assertFalse(list(Draft202012Validator(schema).iter_errors(record)))
            semantic_plans = load_semantic_registry(REGISTRY)
            self.assertFalse(validate_qualification_record(record, semantic_plans=semantic_plans, root=root))


if __name__ == "__main__":
    unittest.main()
