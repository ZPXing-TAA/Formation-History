# Run06 gate 审计与 P6 r3 修订

日期：2026-07-28

## 结论

审计指出的五处 P6 门槛问题成立：p60 将 support 结构性压到约 40%，形态学在人工复核前删除细结构，outside-M exact 是 postprocess 构造不变量却占用人工维度，合法 pre-inference reject 被当作 record 缺陷，以及 SAM/单连通域/全局最小面积被错误用作一刀切阻断。frame margin 仅对 remove/replace 保持硬约束。

ss420h 的实际 run06 环境已确认 `diffusers==0.39.0`；`FluxFillPipeline.__call__` 明确接收 `strength`，并通过 `get_timesteps(num_inference_steps, strength, device)` 使用它。因此 run06 attribute 失败不能归因于参数被静默忽略，而应归因于 r2 参数与 prompt 没有产生所需的颜色和几何约束。

## 已落地的 P6 r3

- `S_candidate` 改为 `M_causal` 内 max-RGB delta >= 10 的原始 support，不做形态学。
- p60/min24 另存为 high-confidence diagnostic，不再决定 `S_candidate` 面积。
- open/close 与 32 px component filtering 只生成 overlay，不写入 `S` 资产。
- outside-M exact 由单元测试和 runtime assertion 覆盖；逐例 trace 仅记录 raw model spill 的像素数与比例。
- eligibility fail 且未启动推理时记录为 `not_started_preflight_blocked + diagnostic_rejected`，不是坏 record。
- SAM 自评分、connected-component 数、全局 minimum area 都改为诊断字段；低 SAM 主 proposal 会触发最多三次有记账的 detection-proposal fallback。
- remove/replace 保留 complete-in-frame 与 transition margin；attribute/add 不再受该 frame-margin 硬门槛。
- 四操作 recipe 升为 r3。add prompt 不再出现 `mask`；remove prompt 只写背景终态且不点名被删类别；attribute 使用 color-constrained generative fill 和更低 `strength`；guidance 改为逐 operation 记账。

这些修订仍是 `quota_credit=0` qualification 合同，不授予 production admission。

## P5 待冻结的版本化替代

P5 不能直接照搬 P6 的 pixel-local 规则，因为 global-local editor 可能对全图发生重编码。建议新建 P5 policy version，而不是修改旧 18 px 条款的含义：

1. 在 edit 前冻结 `E_declared`，表示目标实体以及 operation 允许产生的 shadow/reflection/contact effect support。
2. `M_causal` 与 `E_declared` 独立记账；18 px tolerance 施加到 `E_declared` 的扩展，而不是只施加到狭窄 target envelope。
3. 记录 `outside_effect_fraction = |S \\ Dilate(E_declared,18)| / max(1, |S|)`，而不是只用 `outside == 0`。
4. operation correctness、collateral change 与 containment 分开判；阈值用独立 qualification roots 校准后再冻结。
5. P5 的 raw delta 只能定位 post-edit review，不能直接等同 semantic `S`，也不能使用 P6 的 outside-M exact 假设。

在阈值校准前，旧 P5 add 的 containment fail 保留为 diagnostic，不应被改写成 pass。

## P7/P8 naturalness 政策建议

“四 gate 全 AND”确实混淆了 taxonomy validity 与 naturalness，但完全取消 quality gate 又会把严重 artifact 变成新的 shortcut。建议拆成两层：

- 硬 label-validity gate：semantic pairing、geometric placement/contact、source-role provenance、portable component validity。任一失败则 core reject。
- naturalness strata：relighting/shadow、harmonization/edge 分别记录，不互相补偿，汇总为 `naturalness_tier`。

建议 tier：

- `N3 natural`：可进入 core candidate。
- `N2 plausible_imperfect`：可进入 core candidate，但 P7/P8 必须按相同 tier 分布配额，并通过 shortcut probes。
- `N1 severe_artifact`：diagnostic non-quota；formation label 仍可保留，不进入 core nine-way training。
- `N0 label_invalid`：semantic 或 geometry 失败，reject。

这能保留真实世界中等质量正样本，同时不让最严重的 edge/lighting failure 主导标签。该项会改变当前冻结的 `all_gates_required_for_full_sample_pass=true`，需要显式政策确认后再升版本。

## 仍需确认

- P5 `outside_effect_fraction` 的最终阈值与校准集大小。
- P7/P8 是否采用 `N3+N2 core / N1 diagnostic / N0 reject`，以及 N2 在两 Part 间的 matched tier quota。
