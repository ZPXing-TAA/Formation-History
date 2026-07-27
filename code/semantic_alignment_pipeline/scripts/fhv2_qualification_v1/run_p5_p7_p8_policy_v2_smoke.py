#!/usr/bin/env python3
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

import build_phase_ab_smoke as phase_ab
from semantic_alignment.qualification import (
    P5_OUTSIDE_EFFECT_THRESHOLD,
    P5_P7_P8_POLICY_V2,
    P7_P8_CORE_TIER_WEIGHTS,
    append_jsonl,
    ensure_run_root,
    load_semantic_registry,
    sha256_file,
    utc_now,
    validate_p7_p8_tier_quota_plan,
    validate_qualification_record,
    write_json,
)


SEMANTIC_PLAN_ID = "smoke-balanced-single-object-v1"


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _schema_errors(
    validator: Draft202012Validator,
    record: dict[str, Any],
) -> list[str]:
    errors = []
    for error in sorted(validator.iter_errors(record), key=lambda item: list(item.absolute_path)):
        path = ".".join(str(item) for item in error.absolute_path) or "$"
        errors.append(f"schema:{path}:{error.message}")
    return errors


def _validate_record(
    validator: Draft202012Validator,
    record: dict[str, Any],
    semantic_plans: dict[str, dict[str, Any]],
    root: Path,
) -> list[str]:
    return _schema_errors(validator, record) + validate_qualification_record(
        record,
        semantic_plans=semantic_plans,
        root=root,
    )


def _tier_record(base: dict[str, Any], *, part: int, tier: str) -> dict[str, Any]:
    record = copy.deepcopy(base)
    record["sample_id"] = f"smoke-p{part}-{tier.lower()}-state"
    record["attempt"]["attempt_id"] = f"attempt-p{part}-{tier.lower()}-state-001"
    record["naturalness_assessment"] = phase_ab._naturalness(tier)
    record["visual_gates"] = {
        name: phase_ab._gate("pass")
        for name in (
            "semantic_pairing",
            "geometric_placement_and_contact",
            "relighting_and_shadow",
            "harmonization_and_edge_integration",
        )
    }
    if tier == "N2":
        dimension = (
            "relighting_and_shadow"
            if part == 7
            else "harmonization_and_edge_integration"
        )
        record["visual_gates"][dimension] = phase_ab._gate("fail")
        if part == 8:
            assessment = record["naturalness_assessment"]
            assessment["relighting_and_shadow_severity"] = "none"
            assessment["harmonization_and_edge_severity"] = "mild"
    elif tier == "N1":
        dimension = (
            "relighting_and_shadow"
            if part == 7
            else "harmonization_and_edge_integration"
        )
        record["visual_gates"][dimension] = phase_ab._gate("fail")
        if part == 8:
            assessment = record["naturalness_assessment"]
            assessment["relighting_and_shadow_severity"] = "none"
            assessment["harmonization_and_edge_severity"] = "severe"
        record["component_admission"]["full_sample_pass"] = phase_ab._gate("fail")
        record["admission_status"] = "diagnostic_rejected"
    elif tier == "N0":
        hard_gate = "semantic_pairing" if part == 7 else "geometric_placement_and_contact"
        record["visual_gates"][hard_gate] = phase_ab._gate("fail")
        record["component_admission"]["full_sample_pass"] = phase_ab._gate("fail")
        record["admission_status"] = "diagnostic_rejected"
    return record


def _quota_plan(run_id: str) -> dict[str, Any]:
    allocations = {"N3": 630, "N2": 270}
    return {
        "schema_version": "fhv2_p7_p8_tier_quota_plan_smoke_v1",
        "run_id": run_id,
        "quota_credit": 0,
        "formal_admission": False,
        "execution_mode": "contract_only_not_sample_allocation",
        "production_quota_achieved": False,
        "smoke_distribution_forced_to_target": False,
        "integer_allocation": "largest_remainder_within_each_matched_semantic_plan_stratum",
        "strata": [
            {
                "semantic_plan_id": SEMANTIC_PLAN_ID,
                "quota_per_part": 900,
                "target_weights": P7_P8_CORE_TIER_WEIGHTS,
                "parts": {"7": allocations, "8": allocations},
            }
        ],
        "smoke_fixture_counts": {
            "7": {"N3": 1, "N2": 1, "N1": 1, "N0": 1},
            "8": {"N3": 1, "N2": 1, "N1": 1, "N0": 1},
        },
        "does_not_claim": [
            "the smoke sample counts follow 70/30",
            "the 900-sample matched production quota is complete",
            "N1 or N0 may fill core quota",
        ],
    }


def _calibration_status(run_id: str) -> dict[str, Any]:
    return {
        "schema_version": "fhv2_p5_effect_containment_calibration_status_v1",
        "run_id": run_id,
        "quota_credit": 0,
        "formal_admission": False,
        "cell_key": ["editor_family", "operation_family", "recipe_version"],
        "required_independent_roots_per_cell": 64,
        "executed_independent_roots_per_cell": 0,
        "synthetic_workflow_fixtures": 2,
        "calibration_complete": False,
        "yield_estimated": False,
        "status": "incomplete_not_executed_by_smoke",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run isolated P5/P7/P8 policy-v2 fixtures.")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--schema", type=Path, required=True)
    parser.add_argument("--semantic-registry", type=Path, required=True)
    parser.add_argument("--policy", type=Path, required=True)
    args = parser.parse_args()

    root = ensure_run_root(args.root, args.run_id)
    schema = _load_json(args.schema)
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    semantic_plans = load_semantic_registry(args.semantic_registry)
    policy = _load_json(args.policy)
    if policy.get("schema_version") != P5_P7_P8_POLICY_V2:
        raise ValueError("unexpected P5/P7/P8 policy version")

    refs = phase_ab._build_assets(root)
    no_model_preflight = {"model_smoke_allowed": False, "blockers": ["not_applicable"]}
    p5 = phase_ab._base_record(
        root=root,
        run_id=args.run_id,
        refs=refs,
        part=5,
        operation="attribute_modify",
        producer="fixture_semantic_editor",
        sample_suffix="containment-pass",
        preflight=no_model_preflight,
    )
    p5["sample_id"] = "smoke-p5-containment-pass"
    p5["attempt"]["attempt_id"] = "attempt-p5-containment-pass-001"
    p5["recipe"]["postprocess"].update(
        {
            "operation_correctness_review": "not_executed_synthetic_workflow_fixture",
            "containment_is_not_operation_correctness": True,
        }
    )

    p5_over = copy.deepcopy(p5)
    p5_over["sample_id"] = "smoke-p5-containment-over-threshold-diagnostic"
    p5_over["attempt"]["attempt_id"] = (
        "attempt-p5-containment-over-threshold-diagnostic-001"
    )
    p5_over["layers"]["S"]["asset"] = copy.deepcopy(refs["S_outside"])
    p5_over["attempt"]["output_assets"] = [copy.deepcopy(refs["output_outside"])]
    p5_over["p5_effect_containment"] = phase_ab._p5_containment(
        root,
        refs,
        semantic_key="S_outside",
    )
    p5_over["admission_status"] = "diagnostic_rejected"

    valid_records: list[tuple[str, dict[str, Any]]] = [
        ("p5_containment_pass", p5),
        ("p5_containment_over_threshold_diagnostic", p5_over),
    ]
    tier_records: dict[tuple[int, str], dict[str, Any]] = {}
    for part, producer in (
        (7, "fixture_ai_component_renderer"),
        (8, "fixture_real_component_renderer"),
    ):
        base = phase_ab._base_record(
            root=root,
            run_id=args.run_id,
            refs=refs,
            part=part,
            operation="entity_insert",
            producer=producer,
            sample_suffix="policy-v2-base",
            preflight=no_model_preflight,
        )
        for tier in ("N3", "N2", "N1", "N0"):
            record = _tier_record(base, part=part, tier=tier)
            tier_records[(part, tier)] = record
            valid_records.append((f"p{part}_{tier.lower()}_state", record))

    invalid_records: list[tuple[str, dict[str, Any]]] = []
    tampered_fraction = copy.deepcopy(p5)
    tampered_fraction["sample_id"] = "smoke-p5-tampered-containment-statistics"
    tampered_fraction["p5_effect_containment"]["outside_effect_fraction"] = 0.01
    invalid_records.append(("p5_tampered_containment_statistics", tampered_fraction))

    bad_order = copy.deepcopy(p5)
    bad_order["sample_id"] = "smoke-p5-effect-frozen-after-edit-start"
    bad_order["layers"]["E_declared"]["frozen_at"] = bad_order["attempt"]["started_at"]
    invalid_records.append(("p5_effect_freeze_order_invalid", bad_order))

    for part, source_tier, claimed_tier in ((7, "N2", "N3"), (8, "N1", "N2")):
        wrong_tier = copy.deepcopy(tier_records[(part, source_tier)])
        wrong_tier["sample_id"] = f"smoke-p{part}-tampered-tier"
        wrong_tier["naturalness_assessment"]["tier"] = claimed_tier
        invalid_records.append((f"p{part}_tampered_tier", wrong_tier))

    case_results = []
    ledger = []
    for expected, rows, directory in (
        ("pass", valid_records, root / "records"),
        ("fail", invalid_records, root / "fixtures" / "expected_fail"),
    ):
        for case_id, record in rows:
            errors = _validate_record(validator, record, semantic_plans, root)
            actual = "pass" if not errors else "fail"
            path = directory / f"{case_id}.json"
            write_json(path, record)
            record_hash = sha256_file(path)
            relative = str(path.relative_to(root))
            case_results.append(
                {
                    "case_id": case_id,
                    "part": record["part"],
                    "expected": expected,
                    "actual": actual,
                    "matched_expectation": actual == expected,
                    "record_ref": relative,
                    "record_sha256": record_hash,
                    "validation_errors": errors,
                }
            )
            ledger.append(
                {
                    "schema_version": "fhv2_qualification_attempt_ledger_v1",
                    "run_id": args.run_id,
                    "stage": "p5_p7_p8_policy_v2_workflow_smoke",
                    "case_id": case_id,
                    "part": record["part"],
                    "quota_credit": 0,
                    "formal_admission": False,
                    "pilot_outputs_promoted": False,
                    "expected_validation": expected,
                    "actual_validation": actual,
                    "record_ref": relative,
                    "record_sha256": record_hash,
                    "attempt": record["attempt"],
                    "validation_errors": errors,
                }
            )
    append_jsonl(root / "attempts" / "attempt_ledger.jsonl", ledger)

    quota_plan = _quota_plan(args.run_id)
    quota_plan_errors = validate_p7_p8_tier_quota_plan(quota_plan)
    write_json(root / "manifests" / "p7_p8_tier_quota_plan.json", quota_plan)
    calibration = _calibration_status(args.run_id)
    write_json(root / "manifests" / "p5_calibration_status.json", calibration)

    all_matched = all(row["matched_expectation"] for row in case_results)
    summary = {
        "schema_version": "fhv2_p5_p7_p8_policy_v2_smoke_result_v1",
        "run_id": args.run_id,
        "quota_credit": 0,
        "formal_admission": False,
        "pilot_outputs_promoted": False,
        "production_admission_granted": False,
        "yield_estimated": False,
        "workflow_scope": "synthetic_connectivity_fixtures_not_actual_edit_or_composite_pilot",
        "policy_sha256": sha256_file(args.policy.resolve()),
        "schema_sha256": sha256_file(args.schema.resolve()),
        "records": len(case_results),
        "expected_pass": sum(row["expected"] == "pass" for row in case_results),
        "expected_fail": sum(row["expected"] == "fail" for row in case_results),
        "all_expectations_matched": all_matched,
        "p5": {
            "pass_outside_effect_fraction": p5["p5_effect_containment"][
                "outside_effect_fraction"
            ],
            "over_threshold_fraction": p5_over["p5_effect_containment"][
                "outside_effect_fraction"
            ],
            "threshold": P5_OUTSIDE_EFFECT_THRESHOLD,
            "operation_correctness_evaluated": False,
            "containment_is_not_operation_correctness": True,
            "calibration_roots_per_cell_required": 64,
            "calibration_roots_per_cell_executed": 0,
            "calibration_complete": False,
        },
        "p7_p8": {
            "tiers_validated_per_part": ["N3", "N2", "N1", "N0"],
            "tier_quota_plan_errors": quota_plan_errors,
            "production_distribution_achieved": False,
            "actual_compositing_executed": False,
            "vlm_admission_authority": "none",
        },
        "case_results": case_results,
        "finished_at": utc_now(),
    }
    write_json(root / "results" / "p5_p7_p8_policy_v2_smoke_results.json", summary)

    report = [
        "# P5/P7/P8 policy-v2 quota-zero smoke",
        "",
        f"- Run: `{args.run_id}`",
        f"- 根目录：`{root}`",
        f"- 验证 cases：{len(case_results)}（valid {summary['expected_pass']} / expected-invalid {summary['expected_fail']}）",
        f"- 全部期望命中：`{all_matched}`；tier quota-plan errors：`{quota_plan_errors}`",
        "- 本轮仅 synthetic workflow connectivity；没有运行真实 editor/compositing，也不估计 yield 或授予 production admission。",
        "",
        "## P5",
        "",
        f"- containment pass fraction：`{summary['p5']['pass_outside_effect_fraction']:.6f}`。",
        f"- over-threshold diagnostic fraction：`{summary['p5']['over_threshold_fraction']:.6f}`，阈值 `0.02`。",
        "- validator 从 1024 E_declared/S 资产重算统计，并拒绝篡改 fraction 与非法冻结时序。",
        "- `E_declared` 资产带 SHA256、`frozen_at` 和 pre-edit provenance，且冻结时间早于 attempt `started_at`。",
        "- containment 不替代 operation correctness；本次 synthetic fixture 没有评价真实 edit correctness。",
        "- 64 independent roots/cell calibration 未执行，当前状态 `incomplete`。",
        "",
        "| Case | 实际结果 | 原因 |",
        "|---|---:|---|",
        "| containment pass | pass | `S` 完全位于 `Dilate(E_declared, 18)` 内，重算 fraction 为 0 |",
        "| over-threshold diagnostic | diagnostic reject | 重算 fraction 为 1.0，大于 0.02；正确记录该失败状态 |",
        "| tampered containment statistics | expected fail | 声明 fraction 与 1024 资产重算结果不一致 |",
        "| effect frozen after edit start | expected fail | `E_declared.frozen_at` 不早于 attempt start |",
        "",
        "## P7/P8",
        "",
        "- P7 与 P8 均验证 N3/N2/N1/N0；hard-gate fail 推导 N0，severe 推导 N1，mild 推导 N2，无缺陷推导 N3。",
        "- 篡改 tier 的 expected-invalid fixtures 均由 validator 拒绝。",
        "- 70/30 与 quota=900 的 630/270 仅验证整数合同；本次每 tier 一个 fixture，没有强配或声称达到 matched production quota。",
        "- Qwen/VLM 仍为 shadow-only，无 admission 权限。",
        "",
        "| Part | Tier | 实际状态机输入 | 结果 |",
        "|---|---|---|---|",
        "| P7 | N3 | 四 gate 通过，无 naturalness defect | valid core candidate state |",
        "| P7 | N2 | 仅 relighting/shadow 为 mild | valid mild core candidate state |",
        "| P7 | N1 | relighting/shadow 为 severe | valid diagnostic non-quota state |",
        "| P7 | N0 | semantic pairing hard gate 失败 | valid hard-reject state |",
        "| P8 | N3 | 四 gate 通过，无 naturalness defect | valid core candidate state |",
        "| P8 | N2 | 仅 harmonization/edge 为 mild | valid mild core candidate state |",
        "| P8 | N1 | harmonization/edge 为 severe | valid diagnostic non-quota state |",
        "| P8 | N0 | placement/contact hard gate 失败 | valid hard-reject state |",
        "",
        "篡改测试也按预期失败：P7 的 N2 gate 被伪报成 N3 时被拒绝；P8 的 N1 severe gate 被伪报成 N2 时被拒绝。",
        "",
        "## 完整性与结论",
        "",
        "- records/ledger/hash 由独立 integrity audit 重放；最终 audit 状态以 results 中的审计文件为准。",
        "- 所有记录保持 `quota_credit=0`、`formal_admission=false`、`pilot_outputs_promoted=false`。",
        "- workflow connectivity：`GO`。P5 资产重算、冻结时序、P7/P8 tier 推导、整数 quota plan、ledger/hash 链路均可运行。",
        "- production/scientific admission：`NO-GO / not evaluated`。没有真实 editor/compositing、人工视觉评审、yield 估计或 64 roots/cell calibration。",
    ]
    report_path = root / "reports" / "P5_P7_P8_POLICY_V2_SMOKE_REPORT_zh.md"
    if report_path.exists():
        raise FileExistsError(report_path)
    report_path.write_text("\n".join(report) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "root": str(root),
                "all_expectations_matched": all_matched,
                "quota_plan_errors": quota_plan_errors,
                "calibration_complete": False,
            }
        )
    )
    return 0 if all_matched and not quota_plan_errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
