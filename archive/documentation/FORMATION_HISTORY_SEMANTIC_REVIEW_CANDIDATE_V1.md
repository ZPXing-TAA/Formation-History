# Formation History Semantic Review Candidate V1

## 1. 状态

- Scope：当前 RAISE + FiveK K=64 semantic plan
- Review status：`machine_draft_needs_human_review`
- Canonical registry status：未注册
- Capture-domain policy：待决定
- VISION/手机训练与测试角色：待决定
- Generation prompt eligibility：`false`
- Quota or generation authorization：`false`

本轮继续完成不会直接触发生成的 semantic review 层。由于 RAISE/FiveK 相机域与 VISION 手机域的训练/测试关系尚未决定，本产物保持 candidate，不升级为 canonical。

## 2. 正式位置

```text
/data0/xzp/dataset/formation-history-derived/semantic-jpeg-proxy-v2/finalization-v1-20260725/semantic-review/raise-fivek-all-k64-v1-candidate
```

工具版本：

```text
/data0/xzp/dataset/formation-history-derived/semantic-jpeg-proxy-v2/tools/semantic_review_raise_fivek_v1_20260725
/data0/xzp/dataset/formation-history-derived/semantic-jpeg-proxy-v2/tools/semantic_review_raise_fivek_v2_20260725
/data0/xzp/dataset/formation-history-derived/semantic-jpeg-proxy-v2/tools/semantic_review_raise_fivek_v3_20260725
```

- v1：review manifest 与首轮 strict-token pilot
- v2：修正 generic composition 语言误拦截，完成 64-cluster summaries
- v3：生成 deterministic candidate catalog 与 review flags

三个工具目录均已移除 Python cache 并设为只读。

## 3. Review Manifest

从每个 cluster 的 per-source center representatives 中选取 audit-only 图像，并绑定回正式 embedding manifest：

- Clusters：64
- Review anchors：381
- Unique lineage roots：381
- FiveK anchors：189
- RAISE anchors：192
- Train anchors：308
- Validation anchors：44
- Test anchors：29

Cluster 6 在当前 assignment 中没有 FiveK member，因此只有 3 个 RAISE anchors；其余 63 个 clusters 各使用 3 个 FiveK 和 3 个 RAISE anchors。

每张图在模型读取前均重新计算 SHA256，并与正式 `proxy_sha256` 对比。模型输入字段固定为：

```text
image_pixels
fixed_content_only_instruction
```

dataset、split、device、camera metadata、ISP、white balance 和 formation label 均未进入模型对话。

## 4. Machine Summaries

模型：

```text
Qwen3-VL-8B-Instruct
model bundle SHA256: ed59b41eed5b8cd7054afcca0d7a64a522d9badbe1e0c93c3141da0b72831faf
```

推理设置：

- Local-only model load
- GPU 3
- Multi-image input，最多 6 张代表图/cluster
- Maximum image edge：640
- Greedy decoding，`do_sample=false`
- Maximum new tokens：384
- Fixed instruction SHA256：`d44a05559795df3d2074d8747aeee0e100dae6d4b93d454bfda07b3b07391b72`

结果：

- Complete clusters：64
- Failed clusters：0
- Focused clusters：37
- Multimodal clusters：27
- Unique semantic summaries：64
- Machine confidence：64/64 均为 high

模型 confidence 没有区分度，因此 catalog 明确标记为 `uncalibrated_display_only`，不能作为人工审核通过依据。

示例 machine summaries：

```text
00 Various interior spaces with warm, artificial lighting.
03 Public monuments and statues in urban settings.
06 Alpine mountain village scenes with snow-dusted roofs and forested peaks.
16 People engaged in photography in various outdoor environments.
21 Sunset or sunrise over water with distant land or city silhouettes.
29 Children in various indoor and outdoor settings, often looking at the camera or interacting with others.
44 Mountainous terrain with varied rock formations and sparse vegetation under partly cloudy skies.
52 Nighttime urban scenes with crowds and historic architecture.
63 Urban street scenes with pedestrians and vehicles.
```

这些文本是 cluster review drafts，不是 generation prompts，也不是 formation labels。

## 5. Candidate Catalog Audit

Catalog 将每个 machine summary 与下列冻结统计绑定：

- semantic unit count
- RAISE/FiveK counts
- train/validation/test counts
- balanced source posterior 与 source purity
- equal-source mixture share
- assignment margin statistics
- review image count

人工复核 flags：

| Flag | Clusters |
|---|---:|
| Multimodal cluster | 27 |
| Source purity >= 0.90 | 12 |
| Mean assignment margin < 0.05 | 4 |
| Demographic or identity language | 10 |
| No current flag | 23 |

Source-pure clusters：

```text
6, 16, 19, 24, 29, 31, 34, 35, 36, 40, 44, 56
```

Low-mean-margin clusters：

```text
1, 32, 40, 58
```

Flags 只定义人工审核优先级，不自动删除 cluster，不改变 center，不产生 quota。

## 6. Artifact Hashes

| Artifact | SHA256 |
|---|---|
| `review_manifest.jsonl` | `863480b10848103fa18018f1a541f22d6d698a05782cfa6de9e22d1caabc19bf` |
| `review_manifest.report.json` | `fb969bed644a94b83aae9fda6c8b3d273656ef717fc48b9462c9ebcc3f35f541` |
| `machine_cluster_summaries.jsonl` | `42457ca22b4414f7919378dca3be17a3a5043eb21fa6b65d5d9c9a029c827daa` |
| `machine_cluster_summaries.report.json` | `e82480de906b7f87dcf61b4527023b6dee498d89ceb1202621591838eff0a79c` |
| `semantic_cluster_catalog_candidate.json` | `a24bd0cb8a0b82e262730b2e038e3a8c59604da33a69aaffe81566c82fbd2eb4` |
| `semantic_cluster_catalog_candidate.report.json` | `56478e1432bea10b404f2f0fe398475d7c18eb64e110fe0d47681114655a9dec` |

## 7. 测试与边界

- Local full suite：`165 passed, 158 subtests passed`
- Model metadata visible to inference：`false`
- FODB review references：`0`
- VISION review references：`0`
- Generation prompt eligible：`false`
- Quota created：`false`
- Generation plan created：`false`
- Registry mutation：`false`

下一阶段在 capture-domain policy 决定前，只应进行人工语义复核或统计分析；不能把当前 catalog 转换为正式 prompts、quotas 或 batch generation tasks。
