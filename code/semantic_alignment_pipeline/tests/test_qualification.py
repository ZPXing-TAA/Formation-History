from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from jsonschema import Draft202012Validator

from semantic_alignment.qualification import (
    P6_R2_OPERATION_CONTRACTS,
    P6_R3_OPERATION_CONTRACTS,
    initialize_run_root,
    load_semantic_registry,
    qualification_cell_id,
    validate_p7_p8_tier_quota_plan,
    validate_qualification_record,
    write_json,
)


PIPELINE_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = PIPELINE_ROOT.parents[1]
SCHEMA = REPO_ROOT / "data" / "schemas" / "formation_qualification_v1.schema.json"
REGISTRY = PIPELINE_ROOT / "configs" / "fhv2_matched_semantic_plan_smoke_v1.json"
BUILDER = PIPELINE_ROOT / "scripts" / "fhv2_qualification_v1" / "build_phase_ab_smoke.py"
P6_R2_CONFIG = (
    REPO_ROOT
    / "archive"
    / "configs"
    / "semantic_alignment_legacy"
    / "p6_flux1_fill_operation_recipes_v2.json"
)
P6_R3_CONFIG = PIPELINE_ROOT / "configs" / "p6_flux1_fill_operation_recipes_v3.json"
P5_P7_P8_POLICY = PIPELINE_ROOT / "configs" / "p5_p7_p8_qualification_policy_v2.json"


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

    def _make_r2_record(self, record: dict, operation: str) -> dict:
        result = copy.deepcopy(record)
        expected = P6_R2_OPERATION_CONTRACTS[operation]
        result["qualification_cell"]["operation_family"] = operation
        result["qualification_cell"]["recipe_version"] = expected["recipe_version"]
        result["qualification_cell_id"] = qualification_cell_id(result["qualification_cell"])
        result["recipe"]["recipe_version"] = expected["recipe_version"]
        result["recipe"]["preprocess"]["strength"] = 0.65
        closure = (
            "included_in_M"
            if operation in {"entity_remove", "entity_replace"}
            else "not_applicable"
        )
        method = sorted(expected["methods"])[0]
        result["recipe"]["operation_contract"] = {
            "operation_family": operation,
            "prompt_contract_version": expected["prompt_contract_version"],
            "mask_contract_version": expected["mask_contract_version"],
            "method": method,
            "target_eligibility": {
                "status": "pass",
                "eligible_for_inference": True,
                "complete_in_frame": True,
                "frame_margin_px": 24,
                "attached_support_closure": closure,
                "risk_flags": [],
            },
            "effect_support_policy": f"fixture-{operation}-support-v2",
            "transition_treatment": {
                "mode": "inner_feather",
                "inside_M_causal": True,
                "width_px": 8,
            },
            "outside_M_exact_identity": True,
            "generative_event_required": True,
            "geometry_preservation_target": operation == "attribute_modify",
            "contextual_intent_present": operation == "entity_add",
            "support_relation": "water_surface" if operation == "entity_add" else None,
            "S_candidate_policy": {
                "p60_delta_use": "review_localization_only",
                "semantic_ground_truth": False,
                "requires_human_adjudication": True,
            },
        }
        return result

    def _make_r3_record(self, record: dict, operation: str) -> dict:
        result = self._make_r2_record(record, operation)
        expected = P6_R3_OPERATION_CONTRACTS[operation]
        result["qualification_cell"]["recipe_version"] = expected["recipe_version"]
        result["qualification_cell_id"] = qualification_cell_id(result["qualification_cell"])
        result["recipe"]["recipe_version"] = expected["recipe_version"]
        result["recipe"]["prompt"] = "A photorealistic final state with unchanged context."
        contract = result["recipe"]["operation_contract"]
        contract["prompt_contract_version"] = expected["prompt_contract_version"]
        contract["mask_contract_version"] = expected["mask_contract_version"]
        contract["method"] = sorted(expected["methods"])[0]
        contract["target_eligibility"]["gate_reasons"] = []
        contract["target_eligibility"]["segmentation_assessment"] = {
            "sam_score_role": "diagnostic_not_universal_hard_gate",
            "connected_components_role": "diagnostic_not_universal_hard_gate",
            "minimum_area_role": "diagnostic_not_universal_hard_gate",
            "proposal_attempts": 1,
            "selected_proposal_rank": 1,
            "selected_sam_iou": 0.55,
        }
        contract["S_candidate_policy"].update(
            {
                "low_threshold_rgb_max": 10,
                "low_threshold_use": "raw_localization_candidate",
                "high_confidence_channel": "adaptive_p60_diagnostic_only",
                "stored_S_candidate_morphology": "none",
                "overlay_morphology_only": True,
            }
        )
        return result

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

            case_ids = {item["case_id"] for item in summary["case_results"]}
            self.assertTrue(
                {
                    "p7_n2_core",
                    "p8_n2_core",
                    "p7_n1_diagnostic",
                    "p8_n0_reject",
                    "p5_missing_declared_effect",
                    "p5_false_containment_statistics",
                }.issubset(case_ids)
            )
            semantic_plans = load_semantic_registry(REGISTRY)
            p5 = json.loads(
                (root / "fixtures" / "expected_pass" / "p5_m_s_distinct.json").read_text(
                    encoding="utf-8"
                )
            )
            p5_tampered = copy.deepcopy(p5)
            p5_tampered["p5_effect_containment"]["outside_effect_fraction"] = 0.01
            self.assertIn(
                "P5 declared outside_effect_fraction disagrees with E_declared and S",
                validate_qualification_record(
                    p5_tampered,
                    semantic_plans=semantic_plans,
                    root=root,
                ),
            )
            legacy_p5 = copy.deepcopy(p5)
            del legacy_p5["qualification_policy_version"]
            del legacy_p5["p5_effect_containment"]
            del legacy_p5["layers"]["E_declared"]
            self.assertFalse(
                validate_qualification_record(legacy_p5, semantic_plans=semantic_plans, root=root)
            )

            p7_n2 = json.loads(
                (root / "fixtures" / "expected_pass" / "p7_n2_core.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertFalse(
                validate_qualification_record(p7_n2, semantic_plans=semantic_plans, root=root)
            )
            wrong_tier = copy.deepcopy(p7_n2)
            wrong_tier["naturalness_assessment"]["tier"] = "N3"
            self.assertIn(
                "P7/P8 naturalness tier must be N2 for the recorded gates",
                validate_qualification_record(wrong_tier, semantic_plans=semantic_plans, root=root),
            )
            legacy_p7 = copy.deepcopy(p7_n2)
            del legacy_p7["qualification_policy_version"]
            del legacy_p7["naturalness_assessment"]
            self.assertIn(
                "full sample cannot pass with failed visual gates: relighting_and_shadow",
                validate_qualification_record(legacy_p7, semantic_plans=semantic_plans, root=root),
            )

    def test_p5_p7_p8_policy_freezes_threshold_calibration_and_matched_tiers(self) -> None:
        policy = json.loads(P5_P7_P8_POLICY.read_text(encoding="utf-8"))
        self.assertEqual(policy["P5"]["tolerance_px"], 18)
        self.assertEqual(policy["P5"]["maximum_outside_effect_fraction"], 0.02)
        self.assertEqual(policy["P5"]["calibration"]["roots_per_cell"], 64)
        self.assertTrue(policy["P5"]["calibration"]["root_independence_required"])
        self.assertTrue(policy["P5"]["effect_support_asset_hash_required"])
        self.assertTrue(policy["P5"]["effect_support_frozen_at_required"])
        self.assertEqual(
            policy["P5"]["effect_support_derivation"],
            "pre_edit_operation_intent_not_post_edit_delta_or_S",
        )
        self.assertEqual(policy["P7_P8"]["core_target_distribution"], {"N3": 0.7, "N2": 0.3})
        self.assertEqual(policy["P7_P8"]["quota_900_example"], {"N3": 630, "N2": 270})
        self.assertEqual(policy["P7_P8"]["N1_N0_core_quota_credit"], 0)

    def test_p7_p8_tier_plan_validates_integer_contract_without_claiming_execution(self) -> None:
        plan = {
            "schema_version": "fhv2_p7_p8_tier_quota_plan_smoke_v1",
            "quota_credit": 0,
            "formal_admission": False,
            "execution_mode": "contract_only_not_sample_allocation",
            "production_quota_achieved": False,
            "smoke_distribution_forced_to_target": False,
            "strata": [
                {
                    "semantic_plan_id": "smoke-balanced-single-object-v1",
                    "quota_per_part": 900,
                    "target_weights": {"N3": 0.7, "N2": 0.3},
                    "parts": {
                        "7": {"N3": 630, "N2": 270},
                        "8": {"N3": 630, "N2": 270},
                    },
                }
            ],
        }
        self.assertFalse(validate_p7_p8_tier_quota_plan(plan))
        plan["strata"][0]["parts"]["8"]["N2"] = 269
        self.assertIn(
            "P8 integer tier allocation disagrees with largest remainder",
            validate_p7_p8_tier_quota_plan(plan),
        )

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

    def test_p6_r2_recipes_are_operation_specific_and_schema_valid(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root, base = self._build_unblocked_p6_record(temporary)
            schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
            semantic_plans = load_semantic_registry(REGISTRY)
            recipe_ids = set()
            prompt_ids = set()
            mask_ids = set()
            for operation in sorted(P6_R2_OPERATION_CONTRACTS):
                with self.subTest(operation=operation):
                    record = self._make_r2_record(base, operation)
                    contract = record["recipe"]["operation_contract"]
                    recipe_ids.add(record["recipe"]["recipe_version"])
                    prompt_ids.add(contract["prompt_contract_version"])
                    mask_ids.add(contract["mask_contract_version"])
                    self.assertFalse(list(Draft202012Validator(schema).iter_errors(record)))
                    self.assertFalse(
                        validate_qualification_record(
                            record,
                            semantic_plans=semantic_plans,
                            root=root,
                        )
                    )
            self.assertEqual(len(recipe_ids), 4)
            self.assertEqual(len(prompt_ids), 4)
            self.assertEqual(len(mask_ids), 4)

    def test_p6_r2_rejects_the_run05_confounders(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root, base = self._build_unblocked_p6_record(temporary)
            semantic_plans = load_semantic_registry(REGISTRY)

            remove = self._make_r2_record(base, "entity_remove")
            remove["recipe"]["operation_contract"]["target_eligibility"][
                "attached_support_closure"
            ] = "incomplete"
            self.assertIn(
                "P6 remove requires attached-support closure inside M",
                validate_qualification_record(remove, semantic_plans=semantic_plans, root=root),
            )

            replace = self._make_r2_record(base, "entity_replace")
            replace["recipe"]["operation_contract"]["target_eligibility"].update(
                {
                    "complete_in_frame": False,
                    "frame_margin_px": 0,
                    "risk_flags": ["source_target_frame_truncation"],
                }
            )
            replace_errors = validate_qualification_record(
                replace, semantic_plans=semantic_plans, root=root
            )
            self.assertIn("P6 remove/replace target must be complete in frame", replace_errors)
            self.assertIn(
                "frame-truncated targets are ineligible before P6 r2 inference",
                replace_errors,
            )

            add = self._make_r2_record(base, "entity_add")
            add["recipe"]["operation_contract"]["contextual_intent_present"] = False
            add["recipe"]["operation_contract"]["transition_treatment"][
                "inside_M_causal"
            ] = False
            add_errors = validate_qualification_record(add, semantic_plans=semantic_plans, root=root)
            self.assertIn("P6 add requires frozen contextual intent", add_errors)
            self.assertIn("P6 transition treatment must remain inside M_causal", add_errors)

            attribute = self._make_r2_record(base, "attribute_modify")
            attribute["recipe"]["operation_contract"]["generative_event_required"] = False
            attribute["recipe"]["operation_contract"]["method"] = "lower_strength_fill"
            attribute["recipe"]["preprocess"]["strength"] = 1.0
            attribute_errors = validate_qualification_record(
                attribute, semantic_plans=semantic_plans, root=root
            )
            self.assertIn("a non-generative color transform is not P6", attribute_errors)
            self.assertIn(
                "P6 attribute recipe requires an effective 0 < strength < 1",
                attribute_errors,
            )

    def test_p6_r2_config_matches_validator_contract(self) -> None:
        config = json.loads(P6_R2_CONFIG.read_text(encoding="utf-8"))
        rows = {row["operation_family"]: row for row in config["recipes"]}
        self.assertEqual(set(rows), set(P6_R2_OPERATION_CONTRACTS))
        for operation, expected in P6_R2_OPERATION_CONTRACTS.items():
            self.assertEqual(rows[operation]["recipe_version"], expected["recipe_version"])
            self.assertEqual(
                rows[operation]["prompt_contract_version"],
                expected["prompt_contract_version"],
            )
            self.assertEqual(
                rows[operation]["mask_contract_version"],
                expected["mask_contract_version"],
            )

    def test_p6_r3_contracts_and_prompts_are_operation_specific(self) -> None:
        config = json.loads(P6_R3_CONFIG.read_text(encoding="utf-8"))
        rows = {row["operation_family"]: row for row in config["recipes"]}
        self.assertEqual(set(rows), set(P6_R3_OPERATION_CONTRACTS))
        self.assertEqual(len({row["recipe_version"] for row in rows.values()}), 4)
        for operation, expected in P6_R3_OPERATION_CONTRACTS.items():
            self.assertEqual(rows[operation]["recipe_version"], expected["recipe_version"])

    def test_p6_r3_allows_low_sam_score_without_treating_it_as_record_corruption(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root, base = self._build_unblocked_p6_record(temporary)
            record = self._make_r3_record(base, "attribute_modify")
            record["recipe"]["operation_contract"]["target_eligibility"][
                "complete_in_frame"
            ] = False
            record["recipe"]["operation_contract"]["target_eligibility"][
                "frame_margin_px"
            ] = 0
            schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
            self.assertFalse(list(Draft202012Validator(schema).iter_errors(record)))
            self.assertFalse(
                validate_qualification_record(
                    record,
                    semantic_plans=load_semantic_registry(REGISTRY),
                    root=root,
                )
            )

    def test_p6_r3_valid_pre_inference_rejection_is_not_a_record_defect(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root, base = self._build_unblocked_p6_record(temporary)
            record = self._make_r3_record(base, "entity_remove")
            eligibility = record["recipe"]["operation_contract"]["target_eligibility"]
            eligibility.update(
                {
                    "status": "fail",
                    "eligible_for_inference": False,
                    "complete_in_frame": False,
                    "frame_margin_px": 0,
                    "attached_support_closure": "incomplete",
                    "gate_reasons": ["attached_support_closure"],
                }
            )
            record["admission_status"] = "diagnostic_rejected"
            record["component_admission"]["mask_machine_pass"]["status"] = "fail"
            record["attempt"].update(
                {
                    "status": "not_started_preflight_blocked",
                    "output_assets": [],
                    "failure_code": "PRE_INFERENCE_SOURCE_OR_MASK_GATE_REJECTED",
                }
            )
            record["layers"]["S"] = {
                "status": "not_established_no_output",
                "asset": None,
                "coordinate_space": "canonical_1024_pixels",
                "established_after_edit": True,
                "evidence_type": "no_output_preflight_blocked",
                "human_review_status": "not_applicable_no_output",
            }
            schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
            self.assertFalse(list(Draft202012Validator(schema).iter_errors(record)))
            self.assertFalse(
                validate_qualification_record(
                    record,
                    semantic_plans=load_semantic_registry(REGISTRY),
                    root=root,
                )
            )


if __name__ == "__main__":
    unittest.main()
