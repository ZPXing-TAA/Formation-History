# Formation History v2：第二轮 pilot 后冻结包

日期：2026-07-27
合同：`fhv2_post_pilot_freeze_v1`
状态：允许继续建设 fixtures、smoke 和 production qualification；不允许启动 quota-bearing 正式生产

## 文件

- `post_pilot_freeze_contract_v1.json`：本轮冻结项的机器可读合同。
- `decision_register_v1.json`：尚未冻结的决策、所需证据及阻塞范围。
- `execution_plan_zh.md`：从合同落地到正式生产的执行顺序。
- `part_overlays_p2_p9_zh.md`：对既有 P2-P9 concrete plans 的增量覆盖。
- `validate_freeze_package.py`：合同闭合和关键科学不变量检查。

## 规范关系

本目录不复制也不静默修改 2026-07-26 的 v2 schema、geometry、holdout 和 Part 计划。它是 pilot 后的规范 overlay；冲突时，本目录只在明确列出的字段上优先：

1. P6 的 `S` 是 post-edit 实际语义变化 support，不再等于 causal mask interior。
2. P2/P7/P8/P9 的局部 mask 通过不再等于 portable component 或完整样本通过。
3. P7/P8 的视觉验收拆成四个独立 gate。
4. qualification 从 Part 或模型平均值改为 cell 级结论。
5. Qwen/VLM 只能 shadow triage，不能正式准入。

未列出的旧冻结项继续有效，包括 1024 production master、896 lossless PNG detector view、codec generations 记账以及 strict connected-lineage split。P5 containment 已升级为 1024 空间的 `E_declared + 18 px + outside_effect_fraction <= 0.02`，每个 `editor family x operation x recipe` 使用 64 个独立 roots 校准；它不替代 operation correctness 或 post-edit `S` 人工复核。

## 证据边界

冻结依据是第二轮 quota-zero pilot：42 个 Part outputs、67 个 attempts、40 个 Qwen 请求。Qwen exact agreement 为 30/40，人工 non-pass 检出 14/24，placement non-pass 检出 0/4；当前所谓 gold 由 agent 生成，并非独立人工 blinded gold。因此这些样本只能决定 workflow 去留，不能估计正式生产 yield，也不能校准自动 admission。

第二轮报告：`pilot_reports/formation-history-v2-pilot-round2-20260727/reports/FORMATION_HISTORY_V2_P2_P9_PILOT_ROUND2_REPORT_zh.md`。

## 当前可执行边界

可以立即执行：schema/writer 增补、matched semantic-plan registry、layered renderer fixtures、negative fixtures、quota-zero smoke、VLM gold 工具和 shortcut probe harness。

暂不可执行：任何 `quota_credit=1` 的 P2-P9 正式批量生产、任何基于 Qwen machine pass 的自动晋升、当前 SD1.5/SDXL P6 recipes 的扩大试验，以及未通过 P7/P8 hard gates、处于 N1/N0 tier 的 P7/P8 或未通过上游 component admission 的 P9。P7/P8 的 core tier 目标冻结为 N3/N2 = 70%/30%，并在 matched semantic-plan strata 内保持两 Part 的整数 tier quota 一致。
