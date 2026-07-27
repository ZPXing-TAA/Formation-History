# Pilot 后执行计划

## 当前结论

工程骨架可以继续使用，但没有任何第二轮 pilot 样本可被晋升为正式样本。接下来先建设统一合同和 qualification harness，再按 cell 取得正式生产资格；不启动第三轮图片批处理。

## Phase A：合同与 writer

1. 为记录增加并校验 `semantic_plan_id`、`qualification_cell_id`、`recipe_version`、`admission_status` 和 gate evidence refs。
2. 为 P5/P6 分开写 `M_causal` 与 post-edit `S`；禁止 writer 由 `M_causal` 填充 `S`。P5 另写 edit 前冻结的 `E_declared`，并由 validator 重算 outside-effect 统计。
3. 为 composite classes 分开写 `H`、`A`、fixed `B`、`transition_band`、`shadow` 和 `harmonization` trace。
4. 建立 `mask_machine_pass -> portable_component_pass -> full_sample_pass` 三段状态机，禁止跳级。
5. 建 matched semantic-plan registry；P2/P7/P8/P9 从同一模板词表与冻结分布取计划，但只绑定 split 内独立 roots。

Phase A 完成条件：正负 fixtures 能证明每个字段缺失、冲突和非法跳级都会被拒绝。

## Phase B：smoke harness

每个被执行的 gate 至少有一个 expected-pass 和一个 expected-fail fixture。Smoke 只验证连通性、schema、layer replay 和失败检测，全部 `quota_credit=0`，不得产生 model/recipe admission。

优先顺序：

1. component mask 与 alpha fixtures；
2. P7/P8 hard-gate 与 N3/N2/N1/N0 fixtures；
3. P5/P6 `M_causal/S` fixtures；
4. P9 upstream admission 与逐层 DAG fixtures；
5. caption-only、semantic-embedding、low-resolution probe harness。

## Phase C：production qualification

资格单元固定为：

`Part x producer/model family x operation family x recipe version`

每个 cell 内必须分层记录 semantic bucket、source dataset、scale bucket 与 risk flags。任何 weights/revision、prompt、mask workflow、pre/postprocess、codec、renderer 或 harmonization 改动都产生新 recipe version，并从零 qualification。

执行约束：

- P2：同时报告 mask machine yield、portable-component yield 和 full-sample yield。
- P3/P4：pilot 只支持已测角色/操作的扩大 qualification，不代表完整 row 或困难场景准入。
- P5：四种 operation 分开；当前证据不能用 attribute 的通过覆盖 add/remove/replace。`E_declared` containment 使用 18 px tolerance 和 2% outside-effect 上限；每个 cell 的阈值校准固定 64 个独立 roots，但这 64 个样本不替代 `DEC-YIELD-001` 的 cell admission/yield 决策。
- P6：run05 的共享 r1 与 run06 的 r2 prompts 均只保留为历史诊断。下一轮在同一模型 revision 下使用 `attribute-color-constrained-r3`、`remove-background-only-r3`、`replace-inframe-r3`、`add-contextual-r3` 四个独立 recipe cell。共同 envelope 仍锁住 geometry、codec、outside-`M` construction invariant、ledger 和 no-best-of。
- P7/P8：semantic pairing 与 placement/contact 必须通过；relighting/shadow 和 harmonization/edge 决定 naturalness tier。N3/N2 进入 core candidate（目标 70%/30%），N1 仅 diagnostic，N0 reject；两 Part 在每个 matched semantic stratum 的 tier 整数 quota 必须一致。
- P9：只消费 portable-component admitted 上游，并在组装后重新做完整视觉 admission。

P6 r3 在推理前保留 operation-specific source eligibility：remove 必须闭合附着 support；replace 必须完整入框并留足 transition margin；attribute 不再受 frame-margin 硬门槛。SAM 自评分、connected-component 数和全局最小面积只作诊断并记录 proposal fallback。`S` 候选保存固定 max-RGB 10 的原始 support；p60 另存为高置信诊断通道，形态学只影响 overlay。outside-`M` exact 由构造和单元测试保证，逐例只记录 raw model spill。

生产 qualification 仍为 `quota_credit=0`。样本量、最低 yield 和 failure budget 由 `DEC-YIELD-001` 在独立 roots 数据上关闭。FLUX.1 Fill dev 完成后，再依据实测 yield 决定第二 family，或以显式版本变更重新计算 P6 容量；不能默默绕过原来的 two-family 条件。

## Phase D：VLM 与人工校准

先由独立人工在 blind 条件下冻结 gold，再运行 VLM。校准必须包含真实坏 mask、错误 placement、错误 pairing、lighting mismatch 和 edge/harmonization failure。

在 `DEC-VLM-REVIEW-001` 关闭前：machine fail 只用于提高人工优先级，machine pass 不减少人工比例，任何 VLM 均无 admission 权限。是否使用 ensemble 由独立 head-to-head 决定，不与 review ratio 绑定。

## Phase E：正式生产 Go/No-Go

只有以下条件全部满足才可生成 `quota_credit=1` manifests：

- project-wide Phase 0 runtime/geometry/split blockers 已关闭；
- 所需 qualification cells 已 admitted；
- P6 roster 与 cell sample/yield 规则已冻结；
- final root/connected-lineage split 已一次性冻结；
- matched semantic-plan 整数分布和 primary/reserve ownership 已冻结；
- 未关闭 full-context 决策时只允许 independent-component core；
- 未关闭 VLM 抽检决策时继续执行 100% human admission。

三类 mandatory shortcut probe 的实现、阈值和缓解规则在 formal release 前冻结。它们不反向阻止为运行 probe 所必需的正式 collection，但 probe 未通过时不能 release。

## 现在无需用户立即决定的事项

本轮可以先完成 Phase A/B 与 qualification harness。六个开放选择已经写入 `decision_register_v1.json`；它们需要实测证据后再请用户冻结，不应现在猜数字。
