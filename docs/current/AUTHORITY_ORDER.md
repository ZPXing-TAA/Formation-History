# Current Authority Order

Baseline ID：`fhv2_project_baseline_v1_20260728`

本文件定义当前唯一解释顺序。文件较新不自动意味着权威更高；机器合同内的 `status` 同样具有约束力。`proposed_for_freeze` 可以阻塞生产，不能被当成已经授权执行。

## 权威顺序

1. **Machine-readable contracts**：`data/schemas/formation_sample_v2.schema.json`、`detector_ready_profile_v1.schema.json`、`dense_label_contract_v2.json`、`canonical_geometry_encoding_v1.json`、`holdout_policy_v1.json`，以及 `plans/.../post_pilot_freeze_contract_v1.json`。
2. **Post-pilot freeze overlay**：`plans/formation_history_v2_post_pilot_freeze_20260727/`。仅在它明确列出的 mask、qualification、P5/P6、P7/P8、P9 和 VLM 字段上覆盖旧计划。
3. **v2 reprocessing freeze**：`docs/current/reprocessing/`。定义 v2 重建入口、1024/896 资产结构、已冻结项和 Phase 0 blockers。
4. **P1-P9 pre-production plans**：`docs/current/parts/`。`execution_plan_patch_v1_20260726.md` 优先于同目录中被它明确修正的旧段落；各 Part 文档提供详细规模和流程。
5. **Scientific method/taxonomy**：`docs/current/method/`。定义研究目标、九类 taxonomy、模型和评测框架；不得覆盖更具体的后续合同。
6. **Current reports/status evidence**：`docs/current/status/` 和 `reports/`。用于说明执行到哪里，不创建新的规范或 admission。
7. **Archive/reference**：`archive/`。只用于历史解释、回放和 provenance，不参与当前决策。

## 已解析的常见冲突

- v1 dense policy 已归档；当前只能按 `fa_qwen_dense_v2` author 新记录。
- P5 containment 采用 1024 空间 `E_declared + 18 px + outside_effect_fraction <= 0.02`；不能沿用旧的零容忍 envelope。
- P6 run05 shared recipe 与 run06 r2 均为历史；新 qualification 只使用 r3 四个 operation-specific recipe。run07 仍是 quota-zero 单例证据，不授予 roster admission。
- P7/P8 的 pairing 与 placement/contact 是 hard gate；relighting/harmonization 形成 N3-N0 tier。旧的 four-gate 全 AND naturalness 规则不再是当前 core admission 规则。
- generator holdout 当前使用 3 rows/900 的 confirmed reconciliation；完整 holdout policy 和 final detector split 仍因 camera/OOD 轴未关闭而保持阻塞。
- `quota_credit` 只表达配额记账，不能选择 strict profile；detector-facing `sample_role` 决定 profile obligation。
- pre-production 文档中“只有外域政策一个阻塞”的旧表述已被 post-pilot 与当前完成报告扩展；当前阻塞以项目基线第 8 节为准。

## 写入规则

- 新事实先写 machine-readable decision/contract 或 run audit，再更新 baseline；不能只在报告里改变政策。
- 修改冻结项必须升版本并列出受影响 manifests、labels、tests 和 regeneration 范围。
- 报告中的 visual verdict 只有在其明确声明独立 blinded human gold 时才可用于 production admission；现有 agent/Qwen verdict 不满足该条件。
- `archive/` 文件不得被 active code 默认加载。历史回放测试必须使用显式 archive path，并说明兼容目的。
