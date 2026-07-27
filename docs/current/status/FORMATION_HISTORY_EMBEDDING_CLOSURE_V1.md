# Formation History Embedding / Prototype / Post-Audit / Registry 收口报告

- 文档版本：`v1`
- 收口日期：`2026-07-25`
- 当前状态：`complete_post_embedding_integrity_audit`
- 生成前授权：`false`
- 报告范围：正式 embedding、semantic-group prototype、post-embedding audit、v5 registry

## 1. 结论摘要

Formation History 的正式语义表示阶段已经完成并收口：

1. `16,673` 条正式输入已完成 Qwen3-VL-Embedding-2B 提取，输出维度为 `2,048`，失败数为 `0`。
2. 9 个正式 shard 已合并为单一 embedding store；逐 shard 切片、image-ID 顺序和 progress chain 均重新核验一致。
3. `16,673` 条图像 embedding 已聚合为 `12,965` 个 lineage-safe semantic-group prototype。
4. post-embedding audit 已完成 embedding、prototype、group index、train index、FODB medoid、模型文件和元数据泄漏检查。
5. v5 inventory、config 和 finalization registry 已生成并完成现场哈希复核；v4、v7 和其他历史产物未被覆盖。
6. 当前没有授权批量生成。semantic centers、global quotas 和 generation plan 仍为 `pending`。

本报告中的“收口”表示 embedding 与 prototype 产物已经冻结、注册并通过完整性审计，不表示视觉 nuisance 已被消除，也不表示已经通过生成前闸门。

## 2. 正式根目录

正式产物根目录：

```text
/data0/xzp/dataset/formation-history-derived/semantic-jpeg-proxy-v2/finalization-v1-20260725
```

本报告后续列出的相对路径均相对于该目录。

本轮新增的不可变工具快照：

```text
/data0/xzp/dataset/formation-history-derived/semantic-jpeg-proxy-v2/tools/finalization_v8_post_embedding_audit_20260725
```

v8 为当前 canonical 工具快照；v7 保留为 `valid_superseded`，没有被删除或改写。

## 3. Formal Embedding

### 3.1 输入规模

| 数据源 | Embedding 记录数 | Semantic group 数 | 说明 |
|---|---:|---:|---|
| RAISE | 7,822 | 7,822 | 每条记录为 singleton semantic group |
| MIT-Adobe FiveK | 5,000 | 5,000 | 每条记录为 singleton semantic group |
| FODB | 3,851 | 143 | 同一 scene 的多设备视图组成一个 semantic group |
| 合计 | 16,673 | 12,965 | 三个数据源进入同一正式 embedding 空间 |

RAISE 的 `7,822` 是进入正式 embedding manifest 的记录数，不是原始 NEF 总数。它已经应用坏图移除和 decoded-RGB 精确去重。

### 3.2 正式提取合同

| 字段 | 固定值 |
|---|---|
| Embedding space | `Qwen3-VL-Embedding-2B` |
| Contract ID | `formation-history-qwen3vl2b-square-three-crop-b4-formal-v1` |
| 输出维度 | `2048` |
| 存储类型 | `float32` |
| Batch size | `4` |
| Geometry policy | `square_three_crop` |
| 每图视图数 | `3` |
| 视图聚合 | `l2_normalized_mean_of_l2_normalized_views` |
| Shard size | `2048` |
| Shard count | `9` |
| 归一化 | 每条最终 embedding 为单位 L2 范数 |

模型接收的固定 instruction 为：

```text
Represent this image for semantic distribution measurement of camera photographs, focusing on scene, subjects, activities, lighting, composition, texture, and photographic conditions.
```

正式审计确认该 instruction 不包含 dataset、camera device、ISP 或 split 身份文本。声明的模型输入只有 decoded image view 和 constant instruction。

### 3.3 资格 smoke 与正式分片

资格 smoke 输出：

- Shape：`(12, 2048)`
- Failed records：`0`
- 与正式 shard-000 前 12 行：逐行一致

正式 shard 覆盖：

| Shard | 行范围 | 记录数 |
|---|---:|---:|
| 000 | `[0, 2048)` | 2,048 |
| 001 | `[2048, 4096)` | 2,048 |
| 002 | `[4096, 6144)` | 2,048 |
| 003 | `[6144, 8192)` | 2,048 |
| 004 | `[8192, 10240)` | 2,048 |
| 005 | `[10240, 12288)` | 2,048 |
| 006 | `[12288, 14336)` | 2,048 |
| 007 | `[14336, 16384)` | 2,048 |
| 008 | `[16384, 16673)` | 289 |

每个 shard 都覆盖三个数据源。现场审计重新验证了所有 shard 的数组、metadata、image-ID index 和 progress chain。

### 3.4 Canonical embedding 产物

```text
semantic-embedding-v1/qwen3vl2b_input_manifest_v3_formal.jsonl
semantic-embedding-v1/qwen3vl2b_input_manifest_v3_formal.qa.json
semantic-embedding-v1/qwen3vl2b_shard_plan_v1_formal.json
semantic-embedding-v1/qwen3vl2b_extraction_contract_v1_formal.json
semantic-embedding-v1/qwen3vl2b_formal_v1_shards/
semantic-embedding-v1/qwen3vl2b_formal_v1.npy
semantic-embedding-v1/qwen3vl2b_formal_v1.npy.meta.json
semantic-embedding-v1/qwen3vl2b_formal_v1.npy.image_ids.jsonl
```

Merged embedding store：

- Shape：`(16673, 2048)`
- Dtype：`float32`
- Finite：`true`
- Unit normalized：`true`
- Failed records：`0`
- Array SHA-256：`f37aec42782693ff96daabe7724dbcfe552decbf60e04c61e0a1190be8d470bd`
- Image IDs：唯一，且与正式 manifest 顺序一致
- Shard equality：每个 shard 与 merged store 对应切片一致

## 4. Semantic-Group Prototype

### 4.1 聚合结果

Prototype store：

- Shape：`(12965, 2048)`
- Dtype：`float32`
- Finite：`true`
- Unit normalized：`true`
- Array SHA-256：`73e7f85234dd40faea46be95b9750e55c530a236d55eedb2255a7983929efcc6`
- 从 merged embedding 重新计算并验证：`true`
- Dataset balance applied：`false`
- Cluster count selected：`false`

Prototype split 分布：

| Split | Prototype 数 |
|---|---:|
| Train | 10,393 |
| Validation | 1,269 |
| Test | 1,303 |
| 合计 | 12,965 |

`semantic_group_formal_v1.train.jsonl` 是后续 center fitting 的唯一冻结 train-only 索引。当前尚未拟合 semantic centers。

### 4.2 聚合规则

- RAISE 与 FiveK：singleton group，prototype 与对应 image embedding 一致。
- FODB：同一 scene 的多设备 embedding 先用 `float64` 求均值，再做 L2 normalization。
- 不允许 semantic group 跨 split。
- Prototype index 连续，并按 dataset 与 semantic-group 顺序冻结。
- Train index 是完整 group index 的严格有序子集。
- Group fit-weight 和校验错误数为 `0`。

FODB 的 143 个 scene group 由 3,851 个多设备视图构成：136 个 scene 有 27 个视图，5 个有 26 个视图，1 个有 25 个视图，1 个有 24 个视图。

### 4.3 FODB medoid overlay

每个 FODB scene 从实际视图中选择一个与归一化 scene prototype 最近的 embedding medoid：

- Candidate views：`3,851`
- Scene groups：`143`
- Selected medoids：`143`
- 每个 scene 恰好一个 medoid：`true`
- Lexical tie-break：已验证
- Exact ties：`0`
- Near ties：`0`
- Minimum top gap：`2.86102294921875e-06`
- 每设备入选数量范围：`0` 到 `13`
- 零入选设备：`fodb:d13`、`fodb:d14`

零入选设备是需要由后续 quota/counterbalance 处理的 nuisance 诊断，不是当前 prototype 完整性失败。

### 4.4 Canonical prototype 产物

```text
semantic-embedding-v1/semantic_group_formal_v1.npy
semantic-embedding-v1/semantic_group_formal_v1.npy.meta.json
semantic-embedding-v1/semantic_group_formal_v1.groups.jsonl
semantic-embedding-v1/semantic_group_formal_v1.train.jsonl
semantic-embedding-v1/semantic_group_formal_v1.report.json
semantic-embedding-v1/fodb_embedding_medoid_overlay_formal_v1.jsonl
```

## 5. Post-Embedding Audit

Canonical audit：

```text
qa/post_embedding_shortcut_audit_v1.json
```

- Schema：`formation_history_post_embedding_shortcut_audit_v1`
- Status：`complete_post_embedding_integrity_audit`
- File SHA-256：`9b390c5beef000969f6b78fe889d495197e8832c5f6c33027c9885c64cb27c45`
- Audit builder SHA-256：`40a7eff572b3a9d6eb694dd2f48622f5a00575c7ad00793d0604f30948fd0b1b`
- Pre-generation authorized：`false`

### 5.1 已验证项目

1. 正式 extraction contract、manifest、shard plan 和输出路径相互绑定。
2. 9 个 live shard 的数组、metadata、image-ID index 与 progress chain 完整。
3. merged embedding 等于 9 个 shard 的有序拼接。
4. qualification smoke 等于 shard-000 的前 12 行。
5. embedding 和 prototype 数组均 finite、unit normalized，顺序与索引一致。
6. semantic group、split、fit weight、prototype aggregation 和 FODB medoid 规则均可重算。
7. 18 个模型文件、合计 `4,271,068,726` bytes 已重新做 live hash。
8. formation-label 字段引用数为 `0`。
9. prompt/caption/model-text 字段引用数为 `0`。
10. VISION development 引用数为 `0`，VISION 保持 unseen and reserved。
11. 审计覆盖路径中没有未提交的 partial/progress/error/commit/staging/tmp 产物。

### 5.2 审计没有证明的事项

本审计没有证明 embedding 对下列视觉因素不敏感：

- dataset identity
- camera/device identity
- ISP pipeline
- white balance
- aspect ratio
- content-distribution difference

这些因素仍可能通过像素进入 embedding。后续必须通过 train-only center fitting、global quota、device/WB/aspect-ratio counterbalance 和 post-plan audit 继续控制。

## 6. v5 Registry 收口

### 6.1 v5 文件与哈希

| 文件 | SHA-256 |
|---|---|
| `formation_history_server_registry_inventory_v5.json` | `a321d91da762f94961b1e39d6267cbded5b46344c51802fe45a198be55f14596` |
| `formation_history_server_registry_config_v5.json` | `847d2cfb7d83f31d34d31fb335d7c25d0556d74cbd04caae957a7b739851c5de` |
| `dataset_finalization_registry_v5.json` 文件本体 | `af6696ebe3cbc4749cd1c4f3ead6f785124f37b50dc320597b90a0aff8c0ee4d` |
| `dataset_finalization_registry_v5.json` 内部 artifact index | `3479c97beeaccb6f554fe1a9fa165a562d7f228cd699bcbef1016f6cc39a9962` |

Registry 文件本体 SHA 与 registry 内部 `artifact_index_sha256` 是两个不同层级的哈希，不能混用。

### 6.2 Artifact 状态

| 状态 | 数量 |
|---|---:|
| `canonical` | 21 |
| `valid_superseded` | 9 |
| `pending` | 3 |
| `failed_incomplete` | 1 |
| 合计 | 34 |

唯一的 `failed_incomplete` 是历史 cross-source pilot `pilot-cross-source-256-20260725`。它被保留为失败证据，不属于本轮正式 embedding、prototype 或 post-audit 产物。

关键状态转换：

- `qa/post_embedding_shortcut_audit_v1.json`：`canonical`
- `qa/root_shortcut_audit_v2_v7.json`：`valid_superseded`
- `tools/finalization_v8_post_embedding_audit_20260725`：`canonical`
- `tools/finalization_v7_realdata_contract_20260725`：`valid_superseded`
- embedding store、prototype store、group/train index、prototype report、FODB medoid overlay：`canonical`

现场独立复核结果：

- Inventory：33 个唯一 artifact 定义
- Config：34 个唯一 artifact 定义
- Registry：34 个唯一 artifact 条目
- 现存 artifact：31
- Pending 且现场不存在：3
- 文件 artifact：24
- 目录 artifact：10
- 目录 key files：115
- Live hash issue count：`0`

## 7. 当前 Pending 项与生成闸门

以下路径被明确注册为 `pending`，现场尚不存在：

```text
semantic-plan/semantic_centers_train_only_v1.npy
semantic-plan/semantic_quotas_global_v1.json
semantic-plan/generation_plan_global_v1.json
```

进入批量生成之前必须完成：

1. 只使用冻结的 `10,393` 条 train prototype 拟合 semantic centers。
2. 冻结跨数据源 global quotas，并对 camera/device/WB/aspect-ratio nuisance 做 counterbalance。
3. 冻结 formation labels 与 prompts，禁止 dataset、camera、device、ISP 或 split 身份文本进入模型输入。
4. 对最终 plan 再执行一次 contingency 与 shortcut audit。
5. 只有新的生成前审计明确授权后，才允许启动 batch generation。

因此，当前准确状态是：

```text
embedding complete
prototype complete
post-embedding audit complete
registry v5 complete
pre-generation authorization false
bulk generation not started
```

## 8. 测试与工程校验

本轮聚焦测试结果：

```text
41 passed, 60 subtests passed
```

覆盖范围包括：

- post-embedding audit builder
- registry inventory/config compiler
- dataset finalization registry
- semantic-group prototype 与 FODB medoid

额外检查：

- `python3 -m py_compile`：通过
- `git diff --check`：通过
- 正式 finalization 根目录与 v8 工具目录的 transient artifact 扫描：通过
- GPU 3/6/7 最终复核：无 vLLM、无 compute process

## 9. 结论

Embedding、prototype、post-embedding audit 和 v5 registry 已经形成一条可重算、可追踪、不可与历史版本混淆的正式证据链。当前冻结结果可以作为 semantic center 与 quota 规划的输入，但不能直接作为批量生成授权。

后续工作的正确起点是 `semantic_group_formal_v1.train.jsonl`，不是原始 image embedding 全集；后续工作的正确终点是在 generation plan 冻结后重新通过 shortcut audit，而不是仅生成 centers 或 quotas 文件。
