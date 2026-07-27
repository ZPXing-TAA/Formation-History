# Formation History RAISE + FiveK Semantic Plan V1

## 1. 状态

- 产物状态：`complete_semantic_alignment_plan_without_generation_quota`
- Semantic scope：RAISE + FiveK
- Center fit：全部冻结的 RAISE/FiveK semantic-group prototypes
- Cluster count：`K=64`
- Split 角色：只约束 root/descendant lineage，不过滤 center-fit units
- VISION：继续保持 zero-reference external holdout
- FODB：不进入本 semantic scope
- Quota：未创建
- Generation plan：未创建
- Pre-generation authorization：`false`

本轮产物建立共享的相机图像语义坐标系，用于后续对齐 generated/camera 的语义分布。它不是批量生成授权，也不表示 RAISE、FiveK 或未来生成图像已经天然语义对齐。

## 2. 正式位置

正式输出目录：

```text
/data0/xzp/dataset/formation-history-derived/semantic-jpeg-proxy-v2/finalization-v1-20260725/semantic-plan/raise-fivek-all-k64-v1
```

不可变工具目录：

```text
/data0/xzp/dataset/formation-history-derived/semantic-jpeg-proxy-v2/tools/semantic_plan_raise_fivek_v1_20260725
```

Bundle fingerprint：

```text
f356ba70993c2af78a4ff2dd365cc5028f0dab0df34035518b367e13f534a628
```

## 3. 冻结输入

| 输入 | SHA256 |
|---|---|
| Prototype array | `73e7f85234dd40faea46be95b9750e55c530a236d55eedb2255a7983929efcc6` |
| Prototype metadata | `0b8cc6ee14d58ca755ac31168124fd0fc200ed2104d96d91699aa45bc653b6b6` |
| Group index | `f1bba0972fee5d5abfc6742c299a85c3a395590154730a7bc8492070261e667e` |
| Post-embedding audit | `9b390c5beef000969f6b78fe889d495197e8832c5f6c33027c9885c64cb27c45` |
| Merged embedding array | `f37aec42782693ff96daabe7724dbcfe552decbf60e04c61e0a1190be8d470bd` |
| Extraction contract | `39212d5103b6e3d39d26714721fb8a649b8af0062ad8c01336046137612a39b7` |
| Lineage manifest | `29a245769cfda2023de7a07cace6ad2c3504c39c8131752e799867a65bcc55da` |

输入 prototype store 仍包含历史 FODB prototypes，但 builder 使用正向 allowlist `{fivek, raise}` 创建本轮 scope。FODB 和 VISION 在正式 scope、assignments、centers 和 distributions 中的引用数均为零。

## 4. Scope 与 Split

### 4.1 Semantic units

| Source | Units |
|---|---:|
| RAISE | 7,822 |
| FiveK | 5,000 |
| Total | 12,822 |

每个 unit 对 center fit 的权重为 `1.0`。Center fit 不使用 dataset balance；后续分布目标另行提供 RAISE/FiveK 各自归一化分布及 `0.5/0.5` equal-source mixture。

### 4.2 精确 split 数量

| Source | Train | Validation | Test | Total |
|---|---:|---:|---:|---:|
| RAISE | 6,244 | 785 | 793 | 7,822 |
| FiveK | 4,032 | 476 | 492 | 5,000 |
| Total | 10,276 | 1,261 | 1,285 | 12,822 |

排除 FODB 后没有重新 hash、重洗或平衡 split；RAISE/FiveK 完整保留上游 group-level split。

### 4.3 Lineage 合同

允许：

- train/validation/test 共享同一套 centers 和 cluster vocabulary；
- 相同语义出现在不同 split；
- 全部 RAISE/FiveK prototypes 共同定义语义空间。

禁止：

- 同一个 root scene 或其派生物跨 split；
- 同一 crop、augmentation、RAW conversion、retouch、generation retry 或 seed variant 跨 split；
- 明确由某个 source image/caption/representative 条件化的生成图脱离来源 split。

FiveK 的 lineage root 固定为 `fivek:aXXXX`。未来加入同一场景的 DNG 和专家 A-E TIFF 时，全部版本必须共享 `aXXXX` 的 split，不能作为五个独立 semantic units。

## 5. Center Fit

### 5.1 方法

- Input：12,822 个 unit-normalized、2,048-dimensional semantic-group prototypes
- Algorithm：L2-normalized spherical k-means
- K：64
- Base seed：`20260725`
- Initializations：8
- Maximum iterations：100
- Backend：PyTorch CUDA，GPU 3
- Run selection：最高 mean assigned cosine；并列时选择较小 seed
- Cluster ID canonicalization：按每个 center 最近 semantic-group ID 的 lexical order 固定编号
- Selected seed：`20260727`

Center fit 只读取 prototype vectors。`dataset_id` 和 `split` 仅用于 scope filter、lineage binding 与 post-fit audit；camera、device、ISP、white balance、aspect ratio 和 formation label 均不进入 center features。

### 5.2 基本结果

- Centers shape：`(64, 2048)`
- Dtype：`float32`
- Finite：`true`
- Maximum unit-norm error：`1.1920928955078125e-07`
- Empty clusters：`0`
- Cluster size minimum：`37`
- Cluster size median：`188`
- Cluster size maximum：`422`
- Selected mean assigned cosine：`0.7585793`

### 5.3 Assignment margin

| Metric | Value |
|---|---:|
| Minimum | 0.00007594 |
| P01 | 0.00288789 |
| P05 | 0.00860324 |
| Median | 0.06307989 |
| Mean | 0.07418190 |
| Margin <= 0.01 | 808 units |

低 margin units 是 cluster 边界样本，不是失败样本。后续 representative review 和 prompt 构造应优先使用高中心相似度样本，不能把低 margin assignment 当作精确语义标签。

## 6. Stability Audit

8 次初始化全部收敛，且无 empty-cluster recovery：

- Mean assigned cosine：`0.757019` 到 `0.758579`
- Pairwise adjusted Rand index：`0.491873` 到 `0.615890`
- Pairwise ARI mean：`0.566130`
- 非选中解与选中解的 matched-center mean cosine：约 `0.918` 到 `0.943`

解释：目标函数在不同初始化间很接近，center-level geometry 大体相近，但样本级 cluster boundary 并不高度稳定。因此 K=64 适合作为共享语义量化坐标系，但 cluster ID 不应被解释为人工语义真值。后续 semantic naming/prompt 阶段必须结合 representatives 复核，不能只看 cluster number。

## 7. Source Distribution Audit

RAISE 与 FiveK 在共享 centers 上的语义分布并不相同：

| Scope | RAISE/FiveK JS divergence (bits) |
|---|---:|
| All | 0.317895 |
| Train | 0.317915 |
| Validation | 0.348439 |
| Test | 0.364544 |

在 equal-source prior 下：

- Mean per-cluster source purity：`0.766882`
- Maximum source purity：`1.0`
- Purity >= 0.90：12/64 clusters
- Purity >= 0.75：36/64 clusters
- 完全 RAISE-only：1 cluster
- 完全 FiveK-only：0 clusters

这不是 lineage leakage，也不是 center-fit 失败；它说明两个相机数据源的内容分布本来就不同。后续如果 generated images 不显式匹配目标 camera semantic distribution，detector 仍可能利用内容分布作为 shortcut。

当前 bundle 同时冻结：

- `p(cluster | raise)`
- `p(cluster | fivek)`
- `0.5 * p(cluster | raise) + 0.5 * p(cluster | fivek)`
- 每个 split 内的 source-conditioned distributions

尚未选择哪一个分布作为最终 generation target，也没有把任何分布转换为整数 quota。

## 8. 正式输出

| Artifact | SHA256 |
|---|---|
| `semantic_scope.jsonl` | `16088c68079ba4acc83e6510337002f15c9f1d48e0fd9904d066fcde1ddffb98` |
| `semantic_centers.npy` | `b3e453621e1df3cca170cdbcf29023076db3ce49c0fc6507933065bc6073390a` |
| `semantic_assignments.jsonl` | `deac4077f464ea7aace51cab5857d1f58397b7a9b47b8b5b7fae33d6d78d10c2` |
| `semantic_representatives.jsonl` | `1aed2f7c501ac11d4f2caf8415f714a637e38ecb8231743d68ebdb4ce017e3fc` |
| `semantic_distributions.json` | `5853d7a6448604e5799e35fcebc46e6cbbfedaf83c7272c814cbf48797f95821` |
| `semantic_plan_contract.json` | `834b29a12480b9b5f39f316f749efa38691c5485c06b986decb3c3bb751c22da` |
| `semantic_plan_audit.json` | `77bbd05ed84b0adb6c60280785e5dc74dbb3b76ebaa29ede79925ca27ad4e056` |

`semantic_representatives.jsonl` 中的 representatives 明确标记为 `audit_only_not_generation_prompt`，并将 `generation_prompt_eligible` 设为 `false`。这避免在 prompt 合同冻结前误用具体 validation/test roots。

## 9. 验证

- 正式输出哈希全部与 bundle manifest 一致。
- 同一远端 CUDA 环境完整重跑后，所有输出 hash 逐项一致。
- Output fingerprint 重跑一致：`f356ba70993c2af78a4ff2dd365cc5028f0dab0df34035518b367e13f534a628`
- Scope lineage roots：全部唯一。
- Semantic groups crossing splits：`0`
- FODB references：`0`
- VISION references：`0`
- Staging/partial/tmp remnants：`0`
- 本地全套测试：`158 passed, 158 subtests passed`

## 10. 尚未冻结

本轮没有决定：

1. 最终生成总量。
2. 每个 cluster 的整数 quota。
3. 使用 pooled camera distribution、equal-source mixture，还是 split-conditioned target。
4. Semantic cluster 的人工名称与 prompt summaries。
5. Generator family、seed、retry 和质量筛选规则。
6. Generated/camera 的最终 per-split semantic balance tolerance。
7. Pre-generation authorization。

下一阶段应先审核 cluster representatives 和 source-pure clusters，再确定目标分布与 lineage-safe generation family 规则；不能直接依据当前 centers 启动批量生成。
