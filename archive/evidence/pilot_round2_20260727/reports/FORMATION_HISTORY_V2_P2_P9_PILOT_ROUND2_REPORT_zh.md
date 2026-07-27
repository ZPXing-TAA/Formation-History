# Formation History v2 第二轮 P2-P9 Pilot 结果

- Pilot 根目录：`/data0/xzp/dataset/formation-history-v2-pilots/p2-p9-pilot-v2-20260727`
- 边界：`quota_credit=0`、`pilot_only`、`formal_admission=false`、禁止 promotion。
- 规模：Part 样本/输出共 42 个；实际 Qwen 请求 40 个；人工 gold 9 个；attempt ledger 67 条。
- 本报告只给正式生产提供 recipe 取舍证据，不向正式池写回任何数据。

## 总结

| Part | 本轮规模 | 人工结果 | 决策 |
|---|---:|---|---|
| P2 real_splice | 4 | pass 4 / fail 0 / uncertain 0 | GO_PILOT_ONLY |
| P3 text_to_image | 4 | pass 4 / fail 0 / uncertain 0 | GO_TESTED_ROLES_PILOT_ONLY |
| P4 global_i2i_edit | 4 | pass 4 / fail 0 / uncertain 0 | GO_TESTED_OPERATIONS_PILOT_ONLY |
| P5 global_local_semantic_edit | 8 | pass 4 / fail 4 / uncertain 0 | CONDITIONAL_GO_OPERATION_SPECIFIC |
| P6 pixel_local_inpaint | 16 | pass 0 / fail 16 / uncertain 0 | NO_GO |
| P7 real_background_ai_insert | 2 | pass 0 / fail 2 / uncertain 0 | NO_GO |
| P8 ai_background_real_insert | 3 | pass 2 / fail 0 / uncertain 1 | CONDITIONAL_GO |
| P9 multi_source_composite | 1 | pass 0 / fail 1 / uncertain 0 | NO_GO |

## Qwen3-VL Shadow Gate

Qwen3-VL-8B 的实际请求为 40/40 完成，parse/runtime failure 为 0。exact agreement 为 30/40（75.0%）；人工 fail/uncertain 检出 14/24（58.3%）。

分任务：edit_compliance 检出 14/20；placement_plausibility 检出 0/4；mask_quality 的 6 个实际样本全是人工 pass，因此只能确认正例一致，不能证明拒绝能力。Gold 校准仍为 3/9 exact、0/6 non-pass 检出。

结论：保持 `unvalidated + shadow_only`。它可用于失败码、排序和人工分流，不能代替人工验收，尤其不能负责 placement admission。

## P2 real_splice

先冻结明确 semantic instance，再用 Grounding DINO + SAM2 proposals 和 matting；8 个 real target 的 semantic mask 人工通过 8/8，但仅 4/8 可作为可搬运 component。截断的 horse/clock/car 及带 leash 的 dog 已被挡住。无目标 GrabCut 未使用。

Machine gate：`{"renderer_replay_partition_and_no_fake_holes": "4/4", "semantic_instance_and_matting_components": "4/4 consumed components passed prior human mask admission"}`

Qwen 4/4 完成，machine verdict {'pass': 4}，exact 4/4，人工 non-pass 检出 0/0。

人工 failure taxonomy：`{}`

保留：Grounding DINO + SAM2 semantic instance freeze；closed-form alpha/matting；deterministic layered renderer。

淘汰：unconstrained/no-target GrabCut。决策：`GO_PILOT_ONLY`。

![P2 实例](../shared/segmentation/real_target_masks_review_v2.png)

## P3 text_to_image

FLUX.2 Klein 4B 的红花瓶、盆栽、空桌面背景、空草坪背景均可用。这里验证的是四类资产角色，不是完整 model-row 生产资格。

Machine gate：`{"render_hash_and_geometry_complete": "4/4"}`

Qwen：N/A，冻结契约没有 P3 对应任务。

人工 failure taxonomy：`{}`

保留：FLUX.2 Klein 4B for the four tested foreground/background roles。

淘汰：无。决策：`GO_TESTED_ROLES_PILOT_ONLY`。

![P3 实例](../p3/outputs_1024/p3_ai_fg_red_vase.png)

## P4 global_i2i_edit

2 个 global_relighting 与 2 个 global_color_grade 均保持主体、计数、几何与构图，人工 4/4 通过。应继续按 operation 分开记账。

Machine gate：`{"render_hash_and_geometry_complete": "4/4", "semantic_identity_gate": "requires human/Qwen review by design"}`

Qwen 4/4 完成，machine verdict {'pass': 4}，exact 4/4，人工 non-pass 检出 0/0。

人工 failure taxonomy：`{}`

保留：FLUX.2 Klein global_relighting；FLUX.2 Klein global_color_grade。

淘汰：无。决策：`GO_TESTED_OPERATIONS_PILOT_ONLY`。

![P4 实例](../p4/qa/p4_source_output_contact_sheet_v2.png)

## P5 global_local_semantic_edit

Causal M 与 post-edit semantic S 已严格分离，M==S 为 0/8。1024 空间 18 px containment 为 6/8；两个 add 均失败。人工结果 add 0/2、remove 1/2、replace 1/2、attribute 2/2。

Machine gate：`{"by_operation": {"attribute_modify": {"attempts": 2, "containment_pass": 2, "human_fail": 0, "human_pass": 2}, "entity_add": {"attempts": 2, "containment_pass": 0, "human_fail": 2, "human_pass": 0}, "entity_remove": {"attempts": 2, "containment_pass": 2, "human_fail": 1, "human_pass": 1}, "entity_replace": {"attempts": 2, "containment_pass": 2, "human_fail": 1, "human_pass": 1}}, "containment_1024_tolerance_18px": "6/8", "m_s_separation": "8/8"}`

Qwen 8/8 完成，machine verdict {'fail': 1, 'pass': 7}，exact 5/8，人工 non-pass 检出 1/4。

人工 failure taxonomy：`{"COLLATERAL_CHANGE": 1, "OPERATION_NOT_EXECUTED": 1, "OUTSIDE_M_CHANGE": 2}`

保留：attribute_modify (2/2 human pass)；rebuilt post-edit semantic S；18 px containment audit。

淘汰：entity_add recipe (0/2)；treating one aggregate editor yield as qualification。决策：`CONDITIONAL_GO_OPERATION_SPECIFIC`。

![P5 实例](../p5/qa/p5_source_M_output_delta_Sv2_review.png)

## P6 pixel_local_inpaint

两个 family 都实现 outside-M 像素 16/16 完全一致，但语义 operation 人工 0/16 通过。说明工程局部性不能替代编辑遵从性。

Machine gate：`{"by_family": {"stable_diffusion_1_5_inpainting": {"attempts": 8, "human_semantic_pass": 0, "operations": {"attribute_modify": 2, "entity_add": 2, "entity_remove": 2, "entity_replace": 2}, "outside_m_exact_pass": 8, "qwen_nonpass_detected": 7}, "stable_diffusion_xl_inpainting_0_1": {"attempts": 8, "human_semantic_pass": 0, "operations": {"attribute_modify": 2, "entity_add": 2, "entity_remove": 2, "entity_replace": 2}, "outside_m_exact_pass": 8, "qwen_nonpass_detected": 6}}, "outside_m_exact_identity": "16/16"}`

Qwen 16/16 完成，machine verdict {'fail': 13, 'pass': 3}，exact 13/16，人工 non-pass 检出 13/16。

人工 failure taxonomy：`{"MULTIPLE_ENTITIES_CHANGED": 4, "OPERATION_NOT_EXECUTED": 8, "TARGET_IDENTITY_DRIFT": 4, "WRONG_OPERATION": 16}`

保留：outside-M exact restoration wrapper as engineering utility。

淘汰：SD1.5 inpainting qualification；SDXL inpainting 0.1 qualification。决策：`NO_GO`。

![P6 实例](../p6/qa/p6_stable_diffusion_1_5_inpainting_source_M_output_S_v2.png)

![P6 第二实例](../p6/qa/p6_stable_diffusion_xl_inpainting_0_1_source_M_output_S_v2.png)

## P7 real_background_ai_insert

AI alpha/matting 与独立 shadow layer 工程上成立，但 studio-lit 前景与暗 real 背景不一致，a2 仍为 0/2。未从 foreground mask 人工挖洞。

Machine gate：`{"ai_alpha_admission": "2/2", "renderer_replay_partition_and_no_fake_holes": "2/2", "shadow_layer_accounting": "2/2 separate layers"}`

Qwen 4/4 完成，machine verdict {'pass': 4}，exact 2/4，人工 non-pass 检出 0/2。

人工 failure taxonomy：`{"EDGE_OR_SHADOW_ARTIFACT": 2, "LIGHTING_MISMATCH": 2}`

保留：clean alpha/matting；separate shadow layer；no synthetic occlusion holes。

淘汰：per-channel RGB matching；luma-only matching as sufficient lighting integration。决策：`NO_GO`。

![P7 实例](../p7/qa/p7_placement_review_v2_a2.png)

## P8 ai_background_real_insert

a1 的逐 RGB 通道匹配造成明显绿色污染，已淘汰。a2 改为 luma-only 后为 2 pass、1 uncertain，保留为条件候选。

Machine gate：`{"renderer_replay_partition_and_no_fake_holes": "3/3"}`

Qwen 3/3 完成，machine verdict {'pass': 3}，exact 2/3，人工 non-pass 检出 0/1。

人工 failure taxonomy：`{"EDGE_OR_SHADOW_ARTIFACT": 1}`

保留：luma-only a2 placement recipe (2 pass, 1 uncertain)。

淘汰：per-channel RGB matching due foreground hue contamination。决策：`CONDITIONAL_GO`。

![P8 实例](../p8/qa/p8_placement_review_v2_a2.png)

## P9 multi_source_composite

仅消费上游 mask-gate 通过组件，visibility DAG、逐层 replay、shadow layer 均闭合；但盆栽/草坪 pairing 与混合 lighting 不成立，人工判为 fail。

Machine gate：`{"fake_occlusion_holes": 0, "upstream_mask_admission": "3/3 components", "visibility_dag_and_layer_replay": "1/1"}`

Qwen 1/1 完成，machine verdict {'pass': 1}，exact 0/1，人工 non-pass 检出 0/1。

人工 failure taxonomy：`{"LIGHTING_MISMATCH": 1, "SEMANTIC_PAIR_MISMATCH": 1}`

保留：per-layer DAG/replay；per-layer mask and shadow accounting。

淘汰：current component pairing；current mixed-lighting composition recipe。决策：`NO_GO`。

![P9 实例](../p9/qa/p9_multi_01_a2_layer_contact_sheet.png)

## 进入正式生产前的建议

1. P2/P3/P4 的已测 recipe 可进入扩大 qualification，但仍需按正式 frozen split/lineage 合同重新取样。
2. P5 先保留 attribute_modify；remove/replace 扩大样本后再定；add 必须重做 envelope 或 recipe，不可直接扩产。
3. P6 两个 inpainting family 不进入生产 roster，换模型或 recipe 后重新做按 operation 的 qualification。
4. P7 需要显式 relighting/harmonization，而不是只做 RGB/luma gain。P8 可继续 a2 小规模扩测。
5. P9 只有在上游 component、pairing、lighting 都通过后再组装；DAG 工程通过不等于视觉通过。
6. Qwen 保持 shadow-only；placement 必须 100% 人工复核，edit 也不能用 machine pass 自动 admission。

## 关键产物

- `results/p2_p9_pilot_round2_results_v2.json`：逐 Part 机器可读总结果。
- `audits/part_human_visual_verdicts_v2.jsonl`：先于 Qwen 冻结的人工判定。
- `audits/qwen_human_comparison_v2.jsonl`：40 条实际样本人机逐条对照。
- `results/qwen_human_comparison_summary_v2.json`：总体、分 task、分 Part、分 editor/operation 的 Qwen 审计。
- `shared/qwen/results/pilot_qwen3vl_8b_results_v2.jsonl`：原始解析后 Qwen triage，含 raw response 和失败码。
- `attempts/attempt_ledger.jsonl`：输入/输出、seed、recipe 和失败尝试记录。
