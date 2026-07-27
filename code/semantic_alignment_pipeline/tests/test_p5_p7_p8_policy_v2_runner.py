from __future__ import annotations

import copy
from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from jsonschema import Draft202012Validator, FormatChecker

from semantic_alignment.qualification import (
    initialize_run_root,
    load_semantic_registry,
    validate_qualification_record,
)


PIPELINE_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = PIPELINE_ROOT.parents[1]
TOOLS = PIPELINE_ROOT / "scripts" / "fhv2_qualification_v1"
RUNNER = TOOLS / "run_p5_p7_p8_policy_v2_smoke.py"
AUDITOR = TOOLS / "audit_p5_p7_p8_policy_v2_smoke.py"
SCHEMA = REPO_ROOT / "data" / "schemas" / "formation_qualification_v1.schema.json"
REGISTRY = PIPELINE_ROOT / "configs" / "fhv2_matched_semantic_plan_smoke_v1.json"
POLICY = PIPELINE_ROOT / "configs" / "p5_p7_p8_qualification_policy_v2.json"


class P5P7P8PolicyV2RunnerTests(unittest.TestCase):
    def _run_smoke(self, temporary: str) -> tuple[Path, dict]:
        root = Path(temporary) / "p5-p7-p8-policy-v2-run"
        run_id = "fhv2-p5-p7-p8-policy-v2-unit-smoke"
        initialize_run_root(root, run_id)
        environment = dict(os.environ)
        environment["PYTHONPATH"] = str(PIPELINE_ROOT)
        result = subprocess.run(
            [
                sys.executable,
                str(RUNNER),
                "--root",
                str(root),
                "--run-id",
                run_id,
                "--schema",
                str(SCHEMA),
                "--semantic-registry",
                str(REGISTRY),
                "--policy",
                str(POLICY),
            ],
            cwd=TOOLS,
            env=environment,
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
        summary = json.loads(
            (root / "results" / "p5_p7_p8_policy_v2_smoke_results.json").read_text(
                encoding="utf-8"
            )
        )
        return root, summary

    def test_runner_closes_policy_state_machine_without_claiming_calibration(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root, summary = self._run_smoke(temporary)
            self.assertTrue(summary["all_expectations_matched"])
            self.assertEqual(summary["expected_pass"], 10)
            self.assertEqual(summary["expected_fail"], 4)
            self.assertEqual(summary["p5"]["pass_outside_effect_fraction"], 0.0)
            self.assertGreater(summary["p5"]["over_threshold_fraction"], 0.02)
            self.assertFalse(summary["p5"]["operation_correctness_evaluated"])
            self.assertFalse(summary["p5"]["calibration_complete"])
            self.assertEqual(summary["p5"]["calibration_roots_per_cell_executed"], 0)
            self.assertFalse(summary["p7_p8"]["tier_quota_plan_errors"])
            self.assertFalse(summary["p7_p8"]["production_distribution_achieved"])

            report = (
                root / "reports" / "P5_P7_P8_POLICY_V2_SMOKE_REPORT_zh.md"
            ).read_text(encoding="utf-8")
            self.assertIn("64 independent roots/cell calibration 未执行", report)
            self.assertIn("workflow connectivity：`GO`", report)
            self.assertIn("production/scientific admission：`NO-GO / not evaluated`", report)

            p5 = json.loads(
                (root / "records" / "p5_containment_pass.json").read_text(encoding="utf-8")
            )
            declared = p5["layers"]["E_declared"]
            self.assertTrue(declared["asset"]["sha256"].startswith("sha256:"))
            frozen_at = datetime.fromisoformat(declared["frozen_at"].replace("Z", "+00:00"))
            started_at = datetime.fromisoformat(
                p5["attempt"]["started_at"].replace("Z", "+00:00")
            )
            self.assertLess(frozen_at, started_at)

            tier_cases = {
                row["case_id"]
                for row in summary["case_results"]
                if row["expected"] == "pass" and row["part"] in {7, 8}
            }
            self.assertEqual(
                tier_cases,
                {
                    f"p{part}_{tier.lower()}_state"
                    for part in (7, 8)
                    for tier in ("N3", "N2", "N1", "N0")
                },
            )

            plan = json.loads(
                (root / "manifests" / "p7_p8_tier_quota_plan.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertEqual(plan["strata"][0]["parts"]["7"], {"N3": 630, "N2": 270})
            self.assertEqual(plan["strata"][0]["parts"]["8"], {"N3": 630, "N2": 270})
            self.assertFalse(plan["smoke_distribution_forced_to_target"])

            environment = dict(os.environ)
            environment["PYTHONPATH"] = str(PIPELINE_ROOT)
            audit = subprocess.run(
                [
                    sys.executable,
                    str(AUDITOR),
                    "--root",
                    str(root),
                    "--run-id",
                    summary["run_id"],
                    "--schema",
                    str(SCHEMA),
                    "--semantic-registry",
                    str(REGISTRY),
                    "--summary",
                    str(root / "results" / "p5_p7_p8_policy_v2_smoke_results.json"),
                    "--output",
                    "results/p5_p7_p8_policy_v2_integrity_audit.json",
                ],
                cwd=TOOLS,
                env=environment,
                capture_output=True,
                text=True,
                timeout=120,
            )
            self.assertEqual(audit.returncode, 0, msg=audit.stdout + audit.stderr)
            audit_result = json.loads(
                (root / "results" / "p5_p7_p8_policy_v2_integrity_audit.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertEqual(audit_result["status"], "pass")
            self.assertTrue(audit_result["workflow_connectivity_go"])
            self.assertEqual(audit_result["ledger_rows"], 14)

    def test_schema_and_validator_reject_missing_or_late_effect_freeze(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root, _ = self._run_smoke(temporary)
            record = json.loads(
                (root / "records" / "p5_containment_pass.json").read_text(encoding="utf-8")
            )
            schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
            missing = copy.deepcopy(record)
            del missing["layers"]["E_declared"]["frozen_at"]
            schema_errors = list(
                Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(missing)
            )
            self.assertTrue(schema_errors)

            late = copy.deepcopy(record)
            late["layers"]["E_declared"]["frozen_at"] = late["attempt"]["started_at"]
            self.assertIn(
                "P5 E_declared must be frozen before the corresponding edit attempt starts",
                validate_qualification_record(
                    late,
                    semantic_plans=load_semantic_registry(REGISTRY),
                    root=root,
                ),
            )

            mixed_timezone = copy.deepcopy(record)
            mixed_timezone["layers"]["E_declared"]["frozen_at"] = "2026-07-28T00:00:00"
            self.assertIn(
                "P5 policy v2 requires timezone-aware E_declared frozen_at and attempt started_at",
                validate_qualification_record(
                    mixed_timezone,
                    semantic_plans=load_semantic_registry(REGISTRY),
                    root=root,
                ),
            )


if __name__ == "__main__":
    unittest.main()
