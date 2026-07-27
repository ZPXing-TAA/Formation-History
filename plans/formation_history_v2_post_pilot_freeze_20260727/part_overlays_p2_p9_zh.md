# P2-P9 pilot 后规范覆盖

本文件只记录相对 2026-07-26 concrete plans 的新增或替代条款。未提及条款继续有效。

## P2 `real_splice`

- 必须先有 matched semantic plan，再选 donor/receiver。
- `mask_machine_pass` 只证明格式、几何和 replay；`portable_component_pass` 还要证明独立语义单位、无 scene fragment、无禁用截断和附着物污染。
- renderer 通过后仍需完整样本的 pairing、operation 和 visual-naturalness admission。
- shadow 独立于 object `A/H/S`；fixed `B` 不追随 matting/feather 宽度。

## P3 `text_to_image`

- 第二轮只证明四类 compositing asset role 可运行，不构成完整 model-row 准入。
- 生成主体、空背景和完整 P3 场景必须按不同 operation/role cell 记账；不得把 compositing asset 的通过率外推到 P3 正式分布。

## P4 `i2i_global`

- `global_relighting` 与 `global_color_grade` 分 cell qualification。
- 少量容易样本通过不代表 identity-sensitive、text、product 和 artwork 风险 strata 准入。
- 完整样本需要 semantic identity 与 visual-naturalness admission，render/hash 完整不是替代门。

## P5 `i2i_global_local_semantic`

- `M_causal` 是编辑前冻结的允许区域；`S` 是编辑后实际语义变化，不得 `S := M_causal`。
- add/remove/replace/attribute 四个 operation 分开 qualification；aggregate editor yield 无 admission 权限。
- P5 add 的 intent envelope 可以大于最终 `S`，但 containment 和 operation correctness 必须分别验收。
- 失败或部分执行时保留真实 `S` 作为 diagnostic evidence，样本不计 quota。

## P6 `inpaint_pixel_local`

- 被否决的是本轮测试的 SD1.5/SDXL recipes，不是 P6 formation class。
- outside-`M` exact restoration wrapper 继续保留，但只是一项工程 gate。
- 新 recipe 必须联合通过 operation success、atomicity/collateral、outside-`M` identity 与 post-edit `S` evidence。
- 下一轮 qualification candidate 冻结为 `black-forest-labs/FLUX.1-Fill-dev@358293d`；gated access、non-commercial license 与 output redistribution tier 必须先审计。
- FLUX.1 Fill dev 尚未 production admitted；第二 family 或修订后的容量政策仍未冻结，任何新 recipe version 都从零 qualification。
- run05 r1 与 run06 r2 只保留为历史诊断；新 smoke 分别使用 `attribute-color-constrained-r3`、`remove-background-only-r3`、`replace-inframe-r3`、`add-contextual-r3`，并继续共享 geometry/codec/outside-`M` construction invariant/ledger/no-best-of envelope。
- remove 的 `M_causal` 必须包含 removal closure；replace 在 source target 完整入框且 transition margin 足够时才允许运行；add 的 context/support effects 和 transition 必须全部位于 `M_causal` 内。
- attribute 的 color-constrained 路径必须仍包含可记录的生成事件，纯 hue transform 不归 P6。
- 固定 max-RGB 10 的 raw delta support 是 `candidate_pending_human_review` 定位候选；p60 是独立高置信诊断通道。两者都不是 semantic `S` ground truth，open/close 与 component filtering 只可用于 overlay。

## P7 `real_background_ai_insert`

- 与 P2/P8/P9 使用 matched semantic-plan vocabulary 和 target distributions。
- full sample 必须逐项通过：semantic pairing、geometric placement/contact、relighting/shadow、harmonization/edge integration。
- clean alpha、DAG、replay 或独立 shadow layer均不能单独授予 full-sample pass。
- 禁止用 foreground mask 人工挖洞伪造 occlusion；可见遮挡必须有独立、可追溯的 layer/support。

## P8 `ai_background_real_insert`

- 与 P7 使用同一四 gate，不允许一个 gate 的高分补偿另一 gate 失败。
- per-channel RGB matching 已被 pilot 否决；luma-only 只是待扩大 qualification 的候选，不是 frozen production recipe。
- real foreground 必须同时获得 mask machine pass 和 portable-component pass。
- role swap 只在共享 semantic plan 下构成 controlled contrast；不同语义 donor 不得记为 paired match。

## P9 `multi_source_composite`

- 每个 consumed component 必须先有 portable-component admission；P9 不接收仅 machine-pass 的上游资产。
- 保存每层 `H/A/transition_band/shadow/harmonization`、transform、z-order 与 replay；被遮挡后的 visible support 决定最终 source accounting。
- DAG/replay 通过不等于视觉通过；组装后重新执行 semantic、placement、lighting、edge 与完整 visual-naturalness admission。
- matched semantic plan 在 component slot 与分布层面成立，不声称 P9 与双源 Part 是 exact counterfactual。

## 跨 Part

- 所有 rejected attempts 都进入 immutable diagnostic ledger，`quota_credit=0`，默认不训练 core nine-way head。
- strict split 以 root/connected-lineage component 为单位；matched plan 不允许 root 或 pixel 跨 split 复用。
- caption-only、semantic-embedding、low-resolution RGB 三类 probe 都进入正式 shortcut audit；具体模型、分辨率和阈值待校准。
