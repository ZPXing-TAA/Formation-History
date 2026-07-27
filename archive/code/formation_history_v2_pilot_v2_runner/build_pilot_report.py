#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from common import RUN_ID, ensure_pilot_root, refuse_existing, utc_now, write_json


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()]


def qwen_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    complete = [row for row in rows if row["machine_response_status"] == "complete_diagnostic"]
    nonpass = [row for row in complete if row["human_verdict"] in {"fail", "uncertain"}]
    return {
        "requests": len(rows),
        "complete": len(complete),
        "parse_or_runtime_failures": len(rows) - len(complete),
        "machine_verdicts": dict(sorted(Counter(row["machine_verdict"] for row in rows).items())),
        "exact_agreement": sum(row["exact_agreement"] for row in complete),
        "human_nonpass": len(nonpass),
        "human_nonpass_detected": sum(bool(row["human_nonpass_detected"]) for row in nonpass),
        "authority": "unvalidated_shadow_only",
        "formal_admission_effect": "none",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    root = ensure_pilot_root(args.root)

    flux = load_json(root / "shared/traces/flux2_p3_p4_p5_v2.json")
    p5 = load_jsonl(root / "manifests/p5_postedit_semantic_support_v2.jsonl")
    p6 = load_json(root / "shared/traces/p6_two_family_v2.json")
    comp_a1 = load_json(root / "shared/traces/compositing_p2_p7_p8_p9_v2.json")
    comp_a2 = load_json(root / "shared/traces/compositing_p2_p7_p8_p9_v2_a2.json")
    human_rows = load_jsonl(root / "audits/part_human_visual_verdicts_v2.jsonl")
    human_summary = load_json(root / "results/part_human_visual_summary_v2.json")
    comparisons = load_jsonl(root / "audits/qwen_human_comparison_v2.jsonl")
    qwen_overall = load_json(root / "results/qwen_human_comparison_summary_v2.json")
    qwen_run = load_json(root / "shared/qwen/results/pilot_qwen3vl_8b_run_report_v2.json")
    real_mask = load_json(root / "results/real_target_mask_gate_v2.json")
    ai_mask = load_json(root / "results/ai_component_mask_gate_v2.json")

    human_by_part: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for row in human_rows:
        if row["review_scope"] != "recipe_attempt_a1":
            human_by_part[row["part"]].append(row)
    qwen_by_part: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for row in comparisons:
        qwen_by_part[row["part"]].append(row)

    def failure_taxonomy(part: int) -> dict[str, int]:
        return dict(sorted(Counter(code for row in human_by_part[part] for code in row["failure_codes"]).items()))

    p5_by_operation: dict[str, dict[str, int]] = {}
    operation_by_sample = {case["sample_id"]: case["operation_family"] for case in flux["p5"]["cases"]}
    for operation in sorted(set(operation_by_sample.values())):
        operation_rows = [
            row for row in human_by_part[5] if operation_by_sample[row["sample_id"]] == operation
        ]
        support_rows = [row for row in p5 if row["operation_family"] == operation]
        p5_by_operation[operation] = {
            "attempts": len(operation_rows),
            "containment_pass": sum(row["containment"]["machine_pass"] for row in support_rows),
            "human_pass": sum(row["human_visual_verdict"] == "pass" for row in operation_rows),
            "human_fail": sum(row["human_visual_verdict"] == "fail" for row in operation_rows),
        }

    p6_by_family: dict[str, dict[str, Any]] = {}
    for family in p6["families"]:
        cases = family["cases"]
        qrows = [row for row in qwen_by_part[6] if row["editor_family"] == family["family"]]
        p6_by_family[family["family"]] = {
            "attempts": len(cases),
            "outside_m_exact_pass": sum(case["outside_mismatch_values"] == 0 for case in cases),
            "human_semantic_pass": 0,
            "qwen_nonpass_detected": sum(row["machine_verdict"] != "pass" for row in qrows),
            "operations": dict(sorted(Counter(case["operation_family"] for case in cases).items())),
        }

    parts: dict[str, dict[str, Any]] = {
        "2": {
            "name": "real_splice",
            "run_scale": 4,
            "machine_gates": {
                "semantic_instance_and_matting_components": "4/4 consumed components passed prior human mask admission",
                "renderer_replay_partition_and_no_fake_holes": "4/4",
            },
            "qwen": qwen_summary(qwen_by_part[2]),
            "human": human_summary["parts"]["2"],
            "failure_taxonomy": failure_taxonomy(2),
            "decision": "GO_PILOT_ONLY",
            "retained": ["Grounding DINO + SAM2 semantic instance freeze", "closed-form alpha/matting", "deterministic layered renderer"],
            "rejected": ["unconstrained/no-target GrabCut"],
            "example": "shared/segmentation/real_target_masks_review_v2.png",
        },
        "3": {
            "name": "text_to_image",
            "run_scale": 4,
            "machine_gates": {"render_hash_and_geometry_complete": "4/4"},
            "qwen": {"status": "not_applicable", "reason": "frozen Qwen contract has no P3 task"},
            "human": human_summary["parts"]["3"],
            "failure_taxonomy": failure_taxonomy(3),
            "decision": "GO_TESTED_ROLES_PILOT_ONLY",
            "retained": ["FLUX.2 Klein 4B for the four tested foreground/background roles"],
            "rejected": [],
            "example": "p3/outputs_1024/p3_ai_fg_red_vase.png",
        },
        "4": {
            "name": "global_i2i_edit",
            "run_scale": 4,
            "machine_gates": {
                "render_hash_and_geometry_complete": "4/4",
                "semantic_identity_gate": "requires human/Qwen review by design",
            },
            "qwen": qwen_summary(qwen_by_part[4]),
            "human": human_summary["parts"]["4"],
            "failure_taxonomy": failure_taxonomy(4),
            "decision": "GO_TESTED_OPERATIONS_PILOT_ONLY",
            "retained": ["FLUX.2 Klein global_relighting", "FLUX.2 Klein global_color_grade"],
            "rejected": [],
            "example": "p4/qa/p4_source_output_contact_sheet_v2.png",
        },
        "5": {
            "name": "global_local_semantic_edit",
            "run_scale": 8,
            "machine_gates": {
                "m_s_separation": f"{sum(not row['m_equals_s'] for row in p5)}/{len(p5)}",
                "containment_1024_tolerance_18px": f"{sum(row['containment']['machine_pass'] for row in p5)}/{len(p5)}",
                "by_operation": p5_by_operation,
            },
            "qwen": qwen_summary(qwen_by_part[5]),
            "human": human_summary["parts"]["5"],
            "failure_taxonomy": failure_taxonomy(5),
            "decision": "CONDITIONAL_GO_OPERATION_SPECIFIC",
            "retained": ["attribute_modify (2/2 human pass)", "rebuilt post-edit semantic S", "18 px containment audit"],
            "rejected": ["entity_add recipe (0/2)", "treating one aggregate editor yield as qualification"],
            "conditional": ["entity_remove (1/2)", "entity_replace (1/2)"],
            "example": "p5/qa/p5_source_M_output_delta_Sv2_review.png",
        },
        "6": {
            "name": "pixel_local_inpaint",
            "run_scale": 16,
            "machine_gates": {
                "outside_m_exact_identity": "16/16",
                "by_family": p6_by_family,
            },
            "qwen": qwen_summary(qwen_by_part[6]),
            "human": human_summary["parts"]["6"],
            "failure_taxonomy": failure_taxonomy(6),
            "decision": "NO_GO",
            "retained": ["outside-M exact restoration wrapper as engineering utility"],
            "rejected": ["SD1.5 inpainting qualification", "SDXL inpainting 0.1 qualification"],
            "example": "p6/qa/p6_stable_diffusion_1_5_inpainting_source_M_output_S_v2.png",
            "example_secondary": "p6/qa/p6_stable_diffusion_xl_inpainting_0_1_source_M_output_S_v2.png",
        },
        "7": {
            "name": "real_background_ai_insert",
            "run_scale": 2,
            "machine_gates": {
                "ai_alpha_admission": "2/2",
                "renderer_replay_partition_and_no_fake_holes": "2/2",
                "shadow_layer_accounting": "2/2 separate layers",
            },
            "qwen": qwen_summary(qwen_by_part[7]),
            "human": human_summary["parts"]["7"],
            "failure_taxonomy": failure_taxonomy(7),
            "decision": "NO_GO",
            "retained": ["clean alpha/matting", "separate shadow layer", "no synthetic occlusion holes"],
            "rejected": ["per-channel RGB matching", "luma-only matching as sufficient lighting integration"],
            "example": "p7/qa/p7_placement_review_v2_a2.png",
        },
        "8": {
            "name": "ai_background_real_insert",
            "run_scale": 3,
            "machine_gates": {"renderer_replay_partition_and_no_fake_holes": "3/3"},
            "qwen": qwen_summary(qwen_by_part[8]),
            "human": human_summary["parts"]["8"],
            "failure_taxonomy": failure_taxonomy(8),
            "decision": "CONDITIONAL_GO",
            "retained": ["luma-only a2 placement recipe (2 pass, 1 uncertain)"],
            "rejected": ["per-channel RGB matching due foreground hue contamination"],
            "example": "p8/qa/p8_placement_review_v2_a2.png",
        },
        "9": {
            "name": "multi_source_composite",
            "run_scale": 1,
            "machine_gates": {
                "upstream_mask_admission": "3/3 components",
                "visibility_dag_and_layer_replay": "1/1",
                "fake_occlusion_holes": 0,
            },
            "qwen": qwen_summary(qwen_by_part[9]),
            "human": human_summary["parts"]["9"],
            "failure_taxonomy": failure_taxonomy(9),
            "decision": "NO_GO",
            "retained": ["per-layer DAG/replay", "per-layer mask and shadow accounting"],
            "rejected": ["current component pairing", "current mixed-lighting composition recipe"],
            "example": "p9/qa/p9_multi_01_a2_layer_contact_sheet.png",
        },
    }

    report_json = {
        "schema_version": "fhv2_p2_p9_pilot_round2_results_v2",
        "run_id": RUN_ID,
        "generated_at": utc_now(),
        "root": str(root),
        "boundary": {
            "quota_credit": 0,
            "sample_role": "pilot_only",
            "formal_admission": False,
            "promotion_authorized": False,
        },
        "scale": {
            "part_visual_samples": sum(item["run_scale"] for item in parts.values()),
            "qwen_actual_requests": qwen_run["records"],
            "qwen_gold_requests": 9,
            "attempt_ledger_records": len(load_jsonl(root / "attempts/attempt_ledger.jsonl")),
        },
        "source_mask_workflow": {
            "real_semantic_machine_pass": real_mask["machine_pass_candidates"],
            "real_semantic_human_pass": real_mask["human_semantic_mask_pass"],
            "real_portable_human_pass": real_mask["human_portable_component_pass"],
            "ai_component_human_pass": ai_mask["portable_component_pass"],
            "ai_component_total": ai_mask["reviewed"],
            "unconstrained_grabcut_used": False,
        },
        "qwen": {
            "gold": qwen_overall["gold_calibration_reference"],
            "actual": qwen_overall["overall"],
            "by_task": qwen_overall["by_task"],
            "contract_sha256": qwen_run["contract_sha256"],
            "authority": "unvalidated_shadow_only",
        },
        "parts": parts,
        "recipe_attempts": {
            "compositing_a1": {
                "policy": "per_channel_rgb_gain_clamped",
                "decision": "REJECT",
                "reason": "visible foreground hue contamination and unresolved lighting integration",
            },
            "compositing_a2": {
                "policy": comp_a2["color_match_policy"],
                "decision": "PART_SPECIFIC",
                "p7": "REJECT",
                "p8": "CONDITIONAL_GO",
                "p9": "REJECT",
            },
        },
    }
    report_path = root / "reports/FORMATION_HISTORY_V2_P2_P9_PILOT_ROUND2_REPORT_zh.md"
    output_paths = [
        root / f"p{part}/results/p{part}_pilot_round2_result_v2.json" for part in parts
    ] + [root / "results/p2_p9_pilot_round2_results_v2.json", report_path]
    refuse_existing(output_paths)
    for part, payload in parts.items():
        write_json(root / f"p{part}/results/p{part}_pilot_round2_result_v2.json", payload)
    write_json(root / "results/p2_p9_pilot_round2_results_v2.json", report_json)

    def pct(value: float | None) -> str:
        return "N/A" if value is None else f"{value * 100:.1f}%"

    lines = [
        "# Formation History v2 第二轮 P2-P9 Pilot 结果",
        "",
        f"- Pilot 根目录：`{root}`",
        "- 边界：`quota_credit=0`、`pilot_only`、`formal_admission=false`、禁止 promotion。",
        f"- 规模：Part 样本/输出共 {report_json['scale']['part_visual_samples']} 个；实际 Qwen 请求 {qwen_run['records']} 个；人工 gold 9 个；attempt ledger {report_json['scale']['attempt_ledger_records']} 条。",
        "- 本报告只给正式生产提供 recipe 取舍证据，不向正式池写回任何数据。",
        "",
        "## 总结",
        "",
        "| Part | 本轮规模 | 人工结果 | 决策 |",
        "|---|---:|---|---|",
    ]
    for part, payload in parts.items():
        h = payload["human"]
        lines.append(
            f"| P{part} {payload['name']} | {payload['run_scale']} | pass {h['pass']} / fail {h['fail']} / uncertain {h['uncertain']} | {payload['decision']} |"
        )
    actual = qwen_overall["overall"]
    lines.extend(
        [
            "",
            "## Qwen3-VL Shadow Gate",
            "",
            f"Qwen3-VL-8B 的实际请求为 {actual['complete']}/{actual['records']} 完成，parse/runtime failure 为 {actual['failed_or_parse_error']}。exact agreement 为 {actual['exact_agreement']}/{actual['complete']}（{pct(actual['exact_agreement_rate'])}）；人工 fail/uncertain 检出 {actual['human_nonpass_detected']}/{actual['human_nonpass']}（{pct(actual['human_nonpass_detection_rate'])}）。",
            "",
            f"分任务：edit_compliance 检出 {qwen_overall['by_task']['edit_compliance']['human_nonpass_detected']}/{qwen_overall['by_task']['edit_compliance']['human_nonpass']}；placement_plausibility 检出 {qwen_overall['by_task']['placement_plausibility']['human_nonpass_detected']}/{qwen_overall['by_task']['placement_plausibility']['human_nonpass']}；mask_quality 的 6 个实际样本全是人工 pass，因此只能确认正例一致，不能证明拒绝能力。Gold 校准仍为 3/9 exact、0/6 non-pass 检出。",
            "",
            "结论：保持 `unvalidated + shadow_only`。它可用于失败码、排序和人工分流，不能代替人工验收，尤其不能负责 placement admission。",
            "",
        ]
    )
    part_notes = {
        "2": "先冻结明确 semantic instance，再用 Grounding DINO + SAM2 proposals 和 matting；8 个 real target 的 semantic mask 人工通过 8/8，但仅 4/8 可作为可搬运 component。截断的 horse/clock/car 及带 leash 的 dog 已被挡住。无目标 GrabCut 未使用。",
        "3": "FLUX.2 Klein 4B 的红花瓶、盆栽、空桌面背景、空草坪背景均可用。这里验证的是四类资产角色，不是完整 model-row 生产资格。",
        "4": "2 个 global_relighting 与 2 个 global_color_grade 均保持主体、计数、几何与构图，人工 4/4 通过。应继续按 operation 分开记账。",
        "5": "Causal M 与 post-edit semantic S 已严格分离，M==S 为 0/8。1024 空间 18 px containment 为 6/8；两个 add 均失败。人工结果 add 0/2、remove 1/2、replace 1/2、attribute 2/2。",
        "6": "两个 family 都实现 outside-M 像素 16/16 完全一致，但语义 operation 人工 0/16 通过。说明工程局部性不能替代编辑遵从性。",
        "7": "AI alpha/matting 与独立 shadow layer 工程上成立，但 studio-lit 前景与暗 real 背景不一致，a2 仍为 0/2。未从 foreground mask 人工挖洞。",
        "8": "a1 的逐 RGB 通道匹配造成明显绿色污染，已淘汰。a2 改为 luma-only 后为 2 pass、1 uncertain，保留为条件候选。",
        "9": "仅消费上游 mask-gate 通过组件，visibility DAG、逐层 replay、shadow layer 均闭合；但盆栽/草坪 pairing 与混合 lighting 不成立，人工判为 fail。",
    }
    for part, payload in parts.items():
        qwen = payload["qwen"]
        if "requests" in qwen:
            qwen_text = (
                f"Qwen {qwen['complete']}/{qwen['requests']} 完成，machine verdict {qwen['machine_verdicts']}，"
                f"exact {qwen['exact_agreement']}/{qwen['complete']}，人工 non-pass 检出 {qwen['human_nonpass_detected']}/{qwen['human_nonpass']}。"
            )
        else:
            qwen_text = "Qwen：N/A，冻结契约没有 P3 对应任务。"
        lines.extend(
            [
                f"## P{part} {payload['name']}",
                "",
                part_notes[part],
                "",
                f"Machine gate：`{json.dumps(payload['machine_gates'], ensure_ascii=False, sort_keys=True)}`",
                "",
                qwen_text,
                "",
                f"人工 failure taxonomy：`{json.dumps(payload['failure_taxonomy'], ensure_ascii=False, sort_keys=True)}`",
                "",
                f"保留：{'；'.join(payload['retained']) if payload['retained'] else '无'}。",
                "",
                f"淘汰：{'；'.join(payload['rejected']) if payload['rejected'] else '无'}。决策：`{payload['decision']}`。",
                "",
                f"![P{part} 实例](../{payload['example']})",
                "",
            ]
        )
        if payload.get("example_secondary"):
            lines.extend([f"![P{part} 第二实例](../{payload['example_secondary']})", ""])
    lines.extend(
        [
            "## 进入正式生产前的建议",
            "",
            "1. P2/P3/P4 的已测 recipe 可进入扩大 qualification，但仍需按正式 frozen split/lineage 合同重新取样。",
            "2. P5 先保留 attribute_modify；remove/replace 扩大样本后再定；add 必须重做 envelope 或 recipe，不可直接扩产。",
            "3. P6 两个 inpainting family 不进入生产 roster，换模型或 recipe 后重新做按 operation 的 qualification。",
            "4. P7 需要显式 relighting/harmonization，而不是只做 RGB/luma gain。P8 可继续 a2 小规模扩测。",
            "5. P9 只有在上游 component、pairing、lighting 都通过后再组装；DAG 工程通过不等于视觉通过。",
            "6. Qwen 保持 shadow-only；placement 必须 100% 人工复核，edit 也不能用 machine pass 自动 admission。",
            "",
            "## 关键产物",
            "",
            "- `results/p2_p9_pilot_round2_results_v2.json`：逐 Part 机器可读总结果。",
            "- `audits/part_human_visual_verdicts_v2.jsonl`：先于 Qwen 冻结的人工判定。",
            "- `audits/qwen_human_comparison_v2.jsonl`：40 条实际样本人机逐条对照。",
            "- `results/qwen_human_comparison_summary_v2.json`：总体、分 task、分 Part、分 editor/operation 的 Qwen 审计。",
            "- `shared/qwen/results/pilot_qwen3vl_8b_results_v2.jsonl`：原始解析后 Qwen triage，含 raw response 和失败码。",
            "- `attempts/attempt_ledger.jsonl`：输入/输出、seed、recipe 和失败尝试记录。",
        ]
    )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"parts": len(parts), "report": str(report_path)}, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
