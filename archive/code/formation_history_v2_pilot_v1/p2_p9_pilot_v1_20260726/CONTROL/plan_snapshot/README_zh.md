# Formation History v2 数据重处理包

版本：v1.0  
日期：2026-07-26  
状态：结构已冻结；正式数据重处理等待 Phase 0 阻塞项收口

## 1. 目的

本目录是 Formation History 数据从 v1 规划/试验资产进入 v2 正式处理的唯一执行入口。它不把旧记录原地升级为正式记录，而是从冻结的 source masters、quota manifests、split manifests、lineage registry 和 attempt ledger 重新构建 `formation_sample_v2`。

旧数据的处理原则：

- source-preserving masters、原始模型输出、原始标注和 attempt evidence 能复用则保持字节不变；
- detector views、dense labels、v2 records、审计报告和 release manifests 全部重新派生；
- `migrate_v1_to_v2.py` 只用于 gap audit 和 crosswalk，不得产出正式 detector-facing record；
- provenance 不足、无法确认生成配置或无法重放的输出不得通过迁移补字段，必须重新生成或退出 strict pool。

## 2. 规范优先级

发生冲突时按以下顺序解释：

1. `data/schemas/holdout_policy_v1.json`
2. `data/schemas/canonical_geometry_encoding_v1.json`
3. `data/schemas/dense_label_contract_v2.json`
4. `data/schemas/formation_sample_v2.schema.json`
5. `data/schemas/detector_ready_profile_v1.schema.json`
6. 本目录的冻结登记与执行文件
7. 原 P1-P9 concrete plans 和旧 execution patch

旧文档只保留历史决策与 Part 级细节；与 v2 冻结登记冲突的 v1 geometry、annotation 或 migration 表述不再执行。

## 3. 文件

| 文件 | 作用 |
|---|---|
| `00_v2_freeze_register_zh.md` | 已冻结决策、待实测参数和阻塞项 |
| `01_v2_reprocessing_execution_plan_zh.md` | 从 Phase 0 到 release 的执行顺序 |
| `02_p1_p9_reprocessing_matrix_zh.md` | 九类分别复用、重建、重生成什么 |
| `03_v2_artifact_directory_contract_zh.md` | ss420h 目录、manifest、不可变性和版本规则 |
| `04_v2_acceptance_checklist_zh.md` | 每阶段 Go/No-Go 与最终 release 验收 |
| `v2_reprocessing_contract_v1.json` | 供脚本读取的 machine-readable 状态摘要 |

## 4. 开始规则

现在可以执行：只读 inventory、rights audit、capability sweep、quota-zero calibration、writer/validator fixtures。

现在不可以执行：正式 root ownership、正式 generation/compositing、把 v1 migrated record 追认为 v2 quota、写入最终 release 目录。

只有 `00_v2_freeze_register_zh.md` 中所有 `blocks_formal_processing=yes` 的项目关闭后，才能建立首批正式 v2 manifests。
