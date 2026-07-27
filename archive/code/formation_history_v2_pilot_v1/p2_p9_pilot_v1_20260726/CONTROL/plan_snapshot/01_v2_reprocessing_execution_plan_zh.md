# v2 数据重处理执行计划

## Phase 0：关闭生产阻塞

1. 在 ss420h 冻结 resample runtime、PNG encoder runtime 和 wrapper hash。
2. 对 P3/P4/P5 model/editor 做 achievable-resolution sweep，生成 scale capability matrix。
3. 用 quota-zero controls 校准 `g_resampling_gate_v1`。
4. 完成 FODB/VISION rights、device overlap 和 platform-workflow 对账并冻结 OOD 选择。
5. 冻结 postprocess holdout 的 attribute-level 表达，不使用 record-level external-tranche 语义。

产物：`runtime_pin_v1.json`、`scale_capability_matrix_v1.json`、`g_gate_calibration_v1.json`、`ood_camera_decision_v1.json`、`postprocess_partition_policy_v1.json`。

## Phase 1：只读盘点与 authoritative manifests

1. 对 v1/source pools 生成只读 inventory：路径、文件 hash、decoded-pixel hash、rights、lineage、现有 annotation 和可重放性。
2. 不改原文件，不把 migration output 放入正式池。
3. 从 P1 roots 和 P3 generation units 建立 v2 root registry。
4. 冻结 quota units、primary/reserve ownership 和 connected-lineage components。
5. 在外域政策冻结后一次性生成最终 split manifest。

产物：`source_inventory_v1.jsonl`、`v1_v2_crosswalk_v1.jsonl`、`root_registry_v2.jsonl`、`quota_manifest_v2.jsonl`、`split_manifest_v2.jsonl`。

## Phase 2：实现 v2 writer

正式 writer 必须从 manifests 取值，不从旧 record 推导：

- `quota_credit` 来自 quota manifest；
- `sample_role`、split 和 holdout axes 来自 split manifest；
- geometry/codec 字段来自实际处理 trace；
- dense modes 来自 `fa_qwen_dense_v2`，mask assets 来自构造或审核后的标注；
- `contract_status=evidence_complete` 只能由 validator 在全部事实存在后确认。

writer 必须同时输出 record、asset hashes、processing trace 和 regeneration diff。禁止原地覆盖旧 JSON。

## Phase 3：quota-zero fixtures

1. 九类各至少一条结构 fixture。
2. P4/P5 覆盖 g-gate pass/fail 和 observation masking。
3. P2/P7/P8/P9 覆盖 hard/feather、alpha、z-order 和 transition band。
4. P6 覆盖 mask 外 pixel identity 和两个 family。
5. 验证 lossless PNG、1024→896 transform、18 px containment 和 dense regeneration diff。

只有 fixture 全过，才允许 Phase 4。

## Phase 4：基础池重处理

1. P1：从 RAISE/FiveK masters 重建 1024 production masters、896 PNG detector views、常量 dense labels 和 v2 records。
2. P3：保留可审计原始输出；按 3,900 manifest 重建 geometry/codec traces、PNG detector views 和 v2 records；不可审计 row/unit 重新生成。
3. 生成 geometry/codec distribution report，运行首轮 shortcut probes。

## Phase 5：派生与生成类

1. P2、P7、P8、P9 先跑 deterministic renderer/replay。
2. P4/P5 完成 editor admission 后按 100A+200B manifests 运行。
3. P5 annotation v2 在 1024 canvas 完成人工流程。
4. P6 在两个 family 准入和容量验算通过后运行 matched contracts。
5. 所有 attempts、retries、rejects 和 replacements 追加到不可变 ledger。

## Phase 6：审计与 release

1. 全量跑 envelope + detector-ready profile + semantic/dataset validators。
2. 全量 regeneration diff；任何非零差异阻塞 release。
3. 验证 connected lineage 不跨 split。
4. 运行 geometry、codec、renderer、alpha、source-family 和 extraction-tool shortcut audits。
5. 生成 release manifest、hash inventory、rights tiers、known limitations 和复现实验入口。

首个 release 只接受 v2 records；v1/crosswalk/audit 文件不得进入 detector dataloader。
