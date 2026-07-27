# RAISE Pilot 1000 语义分布漂移报告

> 历史拆分稿：本文为 CLIP V1 基线。当前统一结论见 [RAISE Pilot 1000 Qwen3-VL 合并报告](raise_pilot1000_qwen3vl_consolidated_report_zh.md)。V1/V2 cluster IDs 不可直接映射。

日期：2026-07-20

状态：最终图像回验完成；本报告描述 pooled text-to-image pilot 的当前漂移，不代表全部形成历史类型已经验收。

## 1. 执行结论

本次 pilot 的 task-side 语义配额基本对齐 RAISE，但最终生成图的 image-side 分布出现中等程度漂移。

核心判断如下：

1. 生成任务构造有效。1,000 条任务相对 RAISE 的 normalized JS divergence 为 `0.000543`，TV distance 为 `0.015552`，说明 prompt/task 分配几乎复现了目标分布。
2. 最终图像未保持同样比例。1,000 张成图相对 RAISE 的 normalized JS divergence 为 `0.131069`，TV distance 为 `0.329698`。
3. 覆盖范围较好，但频率不准。64 个目标 clusters 中有 58 个在成图中出现，覆盖 `97.645%` 的 RAISE target mass；仍有 6 个低频 clusters 完全缺失。
4. 漂移高度集中。cluster 13、17、6 合计产生 206 张超额，占全部 332 张超额的 `62.0%`；欠量则分散在 40 个 clusters。
5. 当前 1,000 张可以保留为原始 pilot，也可用于带权重的探索实验，但不能称为无权重、精确匹配 RAISE 的最终训练子集。

一句话结论：

> RAISE-derived prompt 方法明显改善了语义覆盖，但生成模型把多个目标语义吸引到少数常见输出模式；当前结果属于“方法有效、漂移可管理、最终对齐尚未完成”。

## 2. 漂移的定义

这里的 aggregate distribution drift 不是时间漂移，也不是 332 张单图生成失败。

对每个 cluster `k`，比较：

```text
target_count(k)   = 按 RAISE 分布希望得到的图片数量
observed_count(k) = 对最终生成图重新提取 CLIP embedding 后的实际数量
delta(k)          = observed_count(k) - target_count(k)
```

当部分 clusters 的 `delta > 0`、另一些 clusters 的 `delta < 0` 时，整体直方图发生漂移。单张图可以是正常摄影图，但它所属的 cluster 在总体中可能已经过量。

本报告使用 `openai/clip-vit-large-patch14` image embeddings 和 64 个 RAISE-derived hard clusters。RAISE 参考集为 8,153 张可成功编码的 TIFF，候选集为 1,000 张最终生成图。

## 3. 总体指标

| 指标 | Task-side vs RAISE | Image-side vs RAISE | 解释 |
|---|---:|---:|---|
| normalized JS divergence | 0.000543 | 0.131069 | 越低越接近；漂移主要发生在生成后 |
| total variation distance | 0.015552 | 0.329698 | 成图约有 33.0% 的概率质量需要重新分配 |
| observed target clusters | 64 / 64 | 58 / 64 | 成图缺失 6 个低频 clusters |
| target mass covered | 接近 100% | 97.645% | 覆盖广，但不等于比例准确 |
| strict quota overlap | 不适用 | 668 / 1,000 | 当前池中可直接填入严格目标配额的位置数 |

`strict quota overlap=668` 的含义是：对每个 cluster 取 `min(target_count, observed_count)` 后求和，只能填满 668 个目标位置。剩余 332 表示 cluster 间的过量与欠量，不表示这 332 张都应被判为坏图。

## 4. 漂移结构

### 4.1 Cluster 状态

```text
over-represented clusters: 23
under-represented clusters: 40
exact-count clusters: 1
zero-observed clusters: 6
total excess: 332
total shortfall: 332
```

该结构说明成图没有简单地遗漏少数类别，而是出现了“少数 cluster 大量吸收、较多 cluster 普遍欠量”的模式。

### 4.2 主要过量 Clusters

以下语义说明来自 RAISE cluster 的自动多标签统计，只用于概括，不是人工命名的互斥类别。

| Cluster | 粗略语义 | 目标 | 实际 | 差值 | 实际/目标 |
|---:|---|---:|---:|---:|---:|
| 13 | outdoor / nature | 19 | 114 | +95 | 6.00x |
| 17 | indoor / objects | 24 | 84 | +60 | 3.50x |
| 6 | outdoor mixed landscape/nature | 22 | 73 | +51 | 3.32x |
| 54 | outdoor / nature-landscape | 13 | 36 | +23 | 2.77x |
| 28 | people-heavy mixed scene | 23 | 40 | +17 | 1.74x |
| 51 | outdoor / nature | 14 | 27 | +13 | 1.93x |

前三个 clusters 已贡献 206 张超额，表明模型输出存在明显的 mode attraction。自然户外、室内物体和若干常见摄影构图更容易被模型生成，也更容易被 CLIP 分配到这些中心。

### 4.3 主要欠量 Clusters

| Cluster | 粗略语义 | 目标 | 实际 | 缺口 | 实际/目标 |
|---:|---|---:|---:|---:|---:|
| 4 | outdoor buildings，含部分 people/landscape | 25 | 1 | 24 | 0.04x |
| 59 | outdoor landscape | 36 | 13 | 23 | 0.36x |
| 1 | outdoor landscape | 42 | 23 | 19 | 0.55x |
| 33 | outdoor landscape | 21 | 2 | 19 | 0.10x |
| 36 | outdoor landscape | 30 | 12 | 18 | 0.40x |
| 7 | outdoor buildings | 28 | 11 | 17 | 0.39x |
| 45 | outdoor buildings | 18 | 2 | 16 | 0.11x |
| 2 | outdoor buildings/people | 22 | 10 | 12 | 0.45x |
| 39 | outdoor buildings | 21 | 9 | 12 | 0.43x |
| 61 | outdoor mixed buildings/objects/people | 17 | 5 | 12 | 0.29x |

多个欠量 cluster 在粗标签上同属 outdoor、landscape 或 buildings，却仍被 CLIP 分到不同中心。这说明当前漂移不只是“大类风景太少”，还涉及具体构图、视角、主体组合、纹理和场景外观没有被模型稳定复现。

### 4.4 完全缺失 Clusters

| Cluster | RAISE share | 目标数量 | 粗略语义 |
|---:|---:|---:|---|
| 18 | 0.638% | 6 | outdoor buildings，部分 people |
| 19 | 0.454% | 5 | outdoor buildings |
| 32 | 0.258% | 3 | outdoor people |
| 44 | 0.429% | 4 | outdoor people/mixed |
| 56 | 0.466% | 5 | outdoor buildings/people |
| 62 | 0.110% | 1 | rare outdoor nature/mixed |

六个缺失 clusters 的 RAISE mass 合计约 `2.355%`，因此总体 coverage 仍达到 97.645%。这些 bins 无法通过 sample weighting 恢复，因为当前池中没有可加权的样本。

## 5. Task-to-Image 迁移诊断

将 1,000 条任务的 `semantic_cluster_id` 与最终图像的 observed cluster 逐项连接后：

```text
same hard-cluster assignment: 345 / 1,000
hard-cluster retention rate: 34.5%
task-distribution vs image-distribution JS: 0.132431
```

34.5% 不能解释成“只有 34.5% 的图片符合 prompt”。Hard cluster 边界会把语义相近的图片分到相邻中心；该指标只表示生成前后的离散 cluster ID 是否完全一致。不过，它与总体 JS/TV 一起说明 prompt-side 配额不能代替 image-side 回验。

主要 many-to-one 转移集中进入 cluster 13、17、6、38、51 和 28，与前述过量 clusters 一致。漂移来源包括：

1. 生成模型的条件遵循不完全，以及对常见场景和美学模式的先验偏好。
2. 复杂建筑、普通街景、多人和长尾构图容易被简化为模型更熟悉的视觉模式。
3. CLIP hard assignment 的边界敏感性；语义相近的中心之间会发生离散跳转。
4. 1,000 张规模下低频 cluster 的有限样本波动。

模型局限是主要原因之一，但不是唯一原因。Cluster 定义、hard assignment 和任务调度方式也贡献了观测漂移。

## 6. 生成器层面

当前 1,000 条任务虽然保证每个生成器 200 张，但 semantic clusters 近似按区段分配：每个生成器只收到 12 至 17 个目标 clusters，而不是各自覆盖完整 RAISE 分布。

| Generator | 分配的目标 clusters | 成图 observed clusters | Hard-cluster retention | JS：assigned target vs output | TV：assigned target vs output |
|---|---:|---:|---:|---:|---:|
| FLUX.1-dev | 12 | 42 | 34.5% | 0.4326 | 0.585 |
| Qwen-Image-2512 | 12 | 31 | 50.5% | 0.2821 | 0.405 |
| SD3.5 Large | 15 | 33 | 30.5% | 0.4564 | 0.600 |
| SD3.5 Medium | 15 | 40 | 30.5% | 0.4858 | 0.640 |
| Z-Image | 17 | 33 | 26.5% | 0.5092 | 0.665 |

这些数字是任务响应诊断，不是图像质量排行榜。不同生成器收到的 cluster 难度不同，因此不能直接断言某个模型语义能力更强。Qwen 在本轮分配上 hard-cluster retention 较高，但需要相同 prompt/cluster 配额的交叉生成实验才能做公平模型比较。

当前 pooled 指标优于各单模型指标，部分原因是五个生成器的偏差互相补偿。若后续要按 generator 切分数据或评估未见生成器，下一轮应让主要 clusters 在不同生成器之间交叉，而不是近似分区。

## 7. Sample Weighting 的能力与限制

现有审计已经为 1,000 张图片计算 `semantic_weight`：

```text
weight < 1: 647 images
weight > 1: 353 images
median weight: 0.867
90th percentile: 1.940
maximum weight: 10.589
effective sample size: approximately 540 / 1,000
```

权重可以降低 cluster 13、17、6 等过量模式的训练影响，并提高欠量但非空 cluster 的采样概率。但有两个限制：

1. 六个完全缺失 clusters 无法通过权重补回。
2. 直接使用最大 10.6 的高权重会提高训练方差；在正式训练前应评估 weight clipping、重归一化或 weighted sampler。

因此，sample weighting 适合保留并利用当前 pilot，不等同于已经修复数据本身。若需要发布静态、无权重的 balanced subset，仍需定向补采。

## 8. 与当前计划的符合程度

| 计划要求 | 当前状态 | 判断 |
|---|---|---|
| 使用 RAISE 建模真实摄影语义分布 | 8,153 张有效 TIFF，64 clusters | 完成 |
| Task-side 按目标分布构造 | JS 0.000543，TV 0.015552 | 完成，整数配额存在极小误差 |
| 生成 1,000 张 pooled pilot | 五个生成器各 200，失败 0 | 完成 |
| 对最终图片重新提取 embedding | 已完成 observed-image audit | 完成 |
| Image-side 精确匹配 RAISE | JS 0.131069，TV 0.329698 | 未达到精确匹配 |
| 无权重抽出 1,000 张严格匹配子集 | strict overlap 668 | 当前不可行 |
| 确认不存在内容和其他 shortcuts | 仅完成人工抽样，已发现美学化、伪文字和结构错误 | 尚未完成 |
| 对 i2i、inpainting、composite 分别对齐 | 当前仅 text-to-image pilot | 尚未执行 |
| semantic-only 与 metadata/format probes | 未运行 | 尚未执行 |

所以，执行流程符合 pilot 计划，方法有效性得到支持；但最终 dataset acceptance、shortcut 排除和所有 history types 的分布对齐尚未完成。

## 9. 当前处置建议

1. 冻结并保留全部 1,000 张原始输出，不把 332 解释为逐图失败数量。
2. 探索性训练使用 image-side weights，并记录是否 clipping、如何归一化以及 weighted sampler 的随机种子。
3. 对完全缺失和高缺口 clusters 定向补采，优先处理 4、59、1、33、36、7、45，以及六个 zero-observed clusters。
4. 补采按小批次闭环执行：生成 50 至 100 张、重新 embedding、更新 cluster 计数，再决定下一批；不要一次性按缺口机械生成。
5. 下一轮将主要 clusters 交叉分配给多个生成器，避免 generator 与内容区段绑定。
6. 在扩大数据量前完成逐图或分层人工 QA，单独记录 semantic match、photographic naturalness、anatomy、text shortcut 和 stock-photo aesthetic。
7. 在下一轮开始前预注册 JS、TV、coverage、zero-bin 和 shortcut probe 的验收阈值，避免事后定义“通过”。

## 10. 可复核产物

本地快照：

- [alignment_report.json](../artifacts/raise_pilot1000_semantic_drift_20260720/alignment_report.json)
- [cluster_summary.csv](../artifacts/raise_pilot1000_semantic_drift_20260720/cluster_summary.csv)
- [generator_summary.csv](../artifacts/raise_pilot1000_semantic_drift_20260720/generator_summary.csv)
- [Pilot 生成与视觉巡检报告](raise_pilot1000_audit_zh.md)

服务器原始目录：

```text
/data4/xzp/provenance_chain_ai_root/semantic_alignment/raise_only_v1/pilot1000_v1_20260719/image_alignment_report
/data4/xzp/provenance_chain_ai_root/runs/raise_aligned_photo_pilot1000_v1_20260719/tasks.jsonl
```

本报告中的 task-to-image、cluster 状态、权重分位数和 effective sample size 为基于上述原始产物及 `tasks.jsonl` 的二次统计；官方 aggregate 指标保持原值未修改。
