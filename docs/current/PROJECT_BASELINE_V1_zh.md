# Formation History v2 项目唯一基线

- Baseline ID：`fhv2_project_baseline_v1_20260728`
- 整理日期：2026-07-28
- Canonical worktree：`/Users/xingzhengpeng/.codex/worktrees/0032/Fromation History`
- 实现来源基线：`db00863032a13515c195777d67551777e2078cba`
- 正式生产状态：`NO-GO / quota_credit=1 count = 0`

## 1. 项目目标

构建一个面向 formation history 的九类图像数据集与 FA-Qwen-LR 多任务检测方案。主任务 `H` 预测互斥的九类形成历史，辅助 dense targets `S/G/C/B` 分别描述语义变化、生成器重采样、相机证据保留和受控边界。研究目标是识别形成过程，而不是让模型借助语义类别、模型指纹、编辑失败、编码、背景来源或 lineage 泄漏走 shortcut。

九类为：P1 real、P2 real splice、P3 text-to-image、P4 global I2I、P5 global I2I + local semantic、P6 mask-native local inpaint、P7 real BG + AI FG、P8 AI BG + real FG、P9 multi-source composite。

## 2. 唯一有效流程

1. **源与身份**：验证 rights、root identity 和 lineage。FiveK 同一 `aXXXX` 的 DNG、A-E TIFF、proxy、detector view 及全部 descendants 视为一个 root。
2. **语义坐标系**：只用 RAISE + FiveK 的 12,822 个 semantic units 建 K64 共享语义分布；FODB 只保留历史 embedding/audit，不进入当前 generation target；VISION 保持 zero-reference。
3. **最终 split**：按 root 或 connected-lineage component 一次性分组；不沿用 upstream split。最终 split 未冻结前，正式候选保持 `pending_split`，prompt/source ownership 不得冻结。
4. **quota 与任务**：按冻结语义权重用 largest-remainder 分配，不设逐 model-row rare semantic minimum；attempt、retry、reserve 和 seed 全量记账，禁止 best-of。
5. **quota-zero qualification**：资格单元固定为 `Part x producer/model family x operation family x recipe version`。任何模型 revision、prompt、mask、codec、renderer 或 harmonization 变更都产生新 recipe version 并从零 qualification。
6. **正式生产**：只有 Phase 0 pins、final split、cell admission/yield、rights/model snapshots 和 ownership 全部关闭后，才可创建 `quota_credit=1` records。
7. **统一几何**：生产/编辑/标注 master 为 1024x1024 lossless；detector view 为 896x896 lossless PNG。图像 1024->896 用 pinned Lanczos，hard labels 用 nearest，soft maps 用 bilinear。
8. **dense labels 与审计**：按 `fa_qwen_dense_v2` 派生 `S/G/C/B`；`unknown/undefined` 不得伪造为零。P5/P6 严格区分 causal `M` 与实际 semantic `S`；composite 分开记录 hard support、alpha、transition、shadow 和 harmonization。
9. **训练与评测**：detector 只读取获准的 896 RGB 与训练 labels，不能读取 prompt、路径、model ID、mask 或 provenance sidecar。发布前执行 caption-only、semantic-embedding 和 low-resolution RGB shortcut probes。

## 3. 核心算法与合同

| 层 | 当前算法/规则 | 状态 |
|---|---|---|
| Root identity | RAISE 独立根；FiveK `aXXXX` group；所有 descendants 继承 root | 已冻结 |
| Semantic alignment | Qwen3-VL embedding -> lineage-safe prototypes -> pooled RAISE/FiveK K=64 | 已完成 |
| Source mixture | accepted core 与默认 generation target 约 61% RAISE / 39% FiveK；50/50 仅为 versioned sampler alternative | 已冻结 |
| Quota | empirical K64 weights + largest-remainder；零权重 stratum 可为 0 | 已冻结原则 |
| Split | seeded group-level root/connected-lineage split；不采用 upstream split | 算法原则冻结，最终 manifest 未生成 |
| Geometry | 1024 lossless master -> 896 lossless PNG；Lanczos/nearest/bilinear 分流 | v2 register 已接受；machine contract 仍以 Phase 0 pin 阻塞 quota-bearing batch |
| Dense truth | `fa_qwen_dense_v2` 九类真值表；`B` 在 896 上用 `r=1` 得 3 px band | 当前实现合同；machine status 仍为 `proposed_for_freeze` |
| P5 containment | 1024 `E_declared` + 18 px tolerance，`outside_effect_fraction <= 0.02`，64 independent roots/cell calibration | 规则冻结，校准未执行 |
| P7/P8 tiers | pairing 与 placement/contact 为 hard gate；N3/N2 core 目标 70/30，N1 diagnostic，N0 reject | 合同冻结，真实 yield 未测 |
| VLM | Qwen/VLM `shadow_only`；machine pass 无 admission 权限 | 已冻结 |

## 4. 数据方案

P1 accepted core 为 RAISE 7,822 + FiveK 5,000 = 12,822 lineage roots。默认经验分布不因训练 sampler 的重平衡而改变。

P3 collection 维持 13 rows x 300 = 3,900；当前确认的 generator-axis 方案为 10 rows/3,000 train-validation side，3 rows/900 held out（StyleGAN-XL、Z-Image-Turbo、DALL-E 3）。这 900 个样本仍在冻结 collection quota 内并保留 `quota_credit=1`。完整 `fh_holdout_v1` 仍因 camera/OOD 轴未关闭而不能生成最终 split。

P2/P7/P8/P9 共用 matched semantic plan。P2/P7/P8/P9 的 mask machine pass、portable-component pass 和 full-sample pass 必须分离。rejected 样本进入 diagnostic/non-quota strata，不计 quota。

P4/P5 当前 anchor 合同为每类 100 个 shared Set A + 每 editor 200 个 Set B；三个 editor 时每类 700 distinct roots。P6 容量按 `N_p5_contracts x N_admitted_families x acceptance_yield` 计算，当前只有 FLUX.1 Fill dev 的少量 r3 证据，尚未形成 roster admission。

## 5. 训练与评测方案

训练目标来自科学方法文档中的 FA-Qwen-LR multi-head 设计：九类 `H` 为主任务，`S/G/C/B` 为带 observation mask 的 dense auxiliary tasks。当前仓库实现的是数据、合同、qualification 和审计层，**尚未包含已冻结的 production trainer、最终 dataloader manifest 或可复现训练 run**。

训练侧必须遵守：

- root/connected-lineage 严格隔离；FiveK 多版本不得跨 split；
- source sampler 可以版本化重平衡，但不能改写 accepted-core 61/39 事实；
- core quota 与 diagnostic non-quota 分层；
- model/editor/operation/postprocess holdout 不能在 train/validation 以 alias 出现；
- detector input 不得包含任何构造 sidecar；
- 九类主评测、held-out transfer gap、dense target 指标和 shortcut probes 分开报告；class-transfer ablation 不使用九类 top-1 作为有效结论。

## 6. 已完成工作

- 16,673 x 2,048 embedding 完成，失败 0；12,965 个 lineage-safe prototypes 完成。
- RAISE + FiveK K64 centers、assignments、representatives、64/64 cluster review、640 prompt families、12,822 个唯一 seed dry-run tasks 完成；执行授权仍为 false。
- `formation_sample_v2` envelope、`detector_ready_profile_v1`、`fa_qwen_dense_v2`、geometry 与 holdout contracts 已实现，v1 仅作只读/迁移审计。
- 两轮 P2-P9 pilot、P6 run05-run07 和 P5/P7/P8 policy-v2 smoke 已形成 quota-zero 证据；旧轮次已归档。
- lineage、attempt ledger、hash、replay、1024->896、dense-label 派生、DAG 与 pilot/formal 隔离的工程骨架已闭合。
- 当前完成报告记录的正式 quota-bearing 样本为 0，production-admitted Part 为 0/9。

## 7. 当前 Part 状态

| Part | 当前有效结论 | 禁止外推 |
|---:|---|---|
| P1 | 语义准备完成 | final split、rights、正式 v2 重处理仍未完成 |
| P2 | 可扩大 quota-zero qualification | 4 个 composite 不能授予 production admission |
| P3 | 已测 FLUX.2 Klein 四种 role 可继续 qualification | 不代表 13 rows 或 3,900 正式 collection 可启动 |
| P4 | relighting/color-grade 小样本可继续 qualification | 未覆盖 identity/text/product/artwork 高风险 strata |
| P5 | policy-v2 validator 闭合；attribute 优先候选 | add recipe NO-GO；64 roots/cell 未执行 |
| P6 | FLUX.1 Fill r3 remove/replace 可扩，add conditional | attribute-r3 NO-GO；没有 roster admission |
| P7 | 分层合同可运行 | 当前真实视觉 recipe NO-GO |
| P8 | a2/luma-only 仅为 qualification candidate | 未冻结 production recipe 或 yield |
| P9 | DAG/replay 工程成立 | 视觉生产受上游 component admission 阻塞 |

## 8. 当前阻塞项

1. Phase 0 resampler library/wheel/container/code hash 未 pin。
2. `g_resampling_gate_v1` 三个阈值和共享 scale-factor target distribution 未关闭。
3. OOD camera dataset、rights、device overlap 与 platform-workflow confound 未决，最终 split 尚未生成。
4. postprocess holdout 的最终记录表达与 codec shortcut intervention 未关闭。
5. `DEC-YIELD-001`：各 qualification cell 的样本量、最低 yield 和 failure budget 未冻结。
6. P5 64 independent roots/cell containment calibration 未执行。
7. P6 最终 production roster、第二 family/容量政策未冻结。
8. P7 relighting/harmonization recipe 与 P9 admitted upstream components 不足。
9. 独立 blinded human gold、最终人工抽检比例与 VLM policy 未关闭；默认仍为 100% human admission。
10. 三类 mandatory shortcut probes 的模型、阈值与 mitigation rule 未冻结。
11. P3 canonical production runner、task manifest、模型 revision/rights snapshots 尚不存在。

## 9. 下一步待办

整理完成后仍按现有计划推进，不新增一套计划：

1. 完成 Phase 0 pins 与外域 camera 审计，关闭 final split 输入。
2. 关闭 `DEC-YIELD-001`，按 independent roots 执行 quota-zero qualification。
3. 完成 P5 calibration、P6 roster/capacity、P7/P8 真实 tier qualification 和 P9 upstream admission。
4. 一次性冻结 final split、ownership、primary/reserve manifests 和 hashes。
5. 建立 P3 及其他 Part 的 canonical production runners，再通过正式 Go/No-Go。
6. 只有全部 gate 关闭后启动 quota-bearing production；pilot/smoke 永不追认。

详细版本与冲突规则见 [`AUTHORITY_ORDER.md`](AUTHORITY_ORDER.md)。
