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
    qualification_cell_id,
    write_json,
)


PIPELINE_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = PIPELINE_ROOT.parents[1]
SCHEMA = REPO_ROOT / "data" / "schemas" / "formation_qualification_v1.schema.json"
REGISTRY = PIPELINE_ROOT / "configs" / "fhv2_matched_semantic_plan_smoke_v1.json"
BUILDER = PIPELINE_ROOT / "scripts" / "fhv2_qualification_v1" / "build_phase_ab_smoke.py"


class QualificationContractTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
