# RAISE Pilot 1000 VLM 语义分布测量报告

> 历史拆分稿：本文的 Qwen3-VL 测量数字仍有效，现已与生成、artifact 和人工巡检结论合并到 [RAISE Pilot 1000 Qwen3-VL 合并报告](raise_pilot1000_qwen3vl_consolidated_report_zh.md)。

日期：2026-07-20

状态：Qwen3-VL-Embedding V2 测量完成；同一批 1,000 张 generated pilot，未重新生成。

## 1. 本次重新测量的决定

本次不复用 V1 的 CLIP embeddings、cluster centers 或 cluster IDs，而是建立一套独立的 VLM 语义空间：

```text
RAISE TIFF + generated originals
  -> normalized JPEG semantic proxies
  -> Qwen3-VL-Embedding-2B image embeddings
  -> only RAISE embeddings fit new KMeans centers
  -> generated images assigned to the new RAISE centers
  -> recompute JS, TV, coverage, quota overlap and weights
```

测量对象仍是已经生成完成的同一批 1,000 张 pilot。RAISE 使用全部 8,153 张有效真实摄影图作为参考，避免只抽 1,000 张真实图引入额外参考分布噪声。

V2 是当前优先采用的语义测量结果；V1 CLIP 结果仅保留为历史基线。

## 2. 输入与运行环境

### 2.1 JPEG Semantic Proxy

为降低 TIFF I/O，并统一真实图与生成图的语义测量输入，先转换为：

```text
format: JPEG
max edge: 512 px
quality: 95
subsampling: 4:4:4
metadata: stripped
resize: aspect-ratio preserving Lanczos
```

转换结果：

| 输入 | 原始记录 | 有效 JPEG | 失败 |
|---|---:|---:|---:|
| RAISE TIFF | 8,156 | 8,153 | 3 个已知损坏 TIFF |
| generated pilot | 1,000 | 1,000 | 0 |

RAISE JPEG proxy 占用约 868 MB，原 TIFF 目录约 175 GB；generated proxy 约 103 MB。

21 张混合 smoke test 中，原图 embedding 与 JPEG proxy embedding 的逐图 cosine：

```text
mean: 0.99325
median: 0.99447
minimum: 0.98166
RAISE subset mean: 0.99508
generated subset mean: 0.99123
```

因此 JPEG 转换对该 VLM 语义表示的影响较小，同时显著降低了解码成本。

### 2.2 VLM 配置

```text
model: Qwen/Qwen3-VL-Embedding-2B
embedding dimension: 2,048
dtype: bfloat16
saved dtype: normalized float32
attention: SDPA
instruction:
  Represent this image for semantic distribution measurement of camera photographs,
  focusing on scene, subjects, activities, lighting, composition, texture, and
  photographic conditions.
```

环境分工：

- `qwen`：PyTorch 2.10、Transformers 5.13-dev、vLLM 0.19，负责 VLM embedding。
- `MAS`：scikit-learn 1.7.2，负责 MiniBatchKMeans 和 alignment statistics。
- GPU：只使用 3、6、7 三张 A6000。

为保持与 Qwen 官方图像预处理和 pooling 一致，embedding 实际使用模型仓库提供的官方 Transformers 实现；vLLM 0.19 作为可用运行环境保留，但没有用于生成本次正式向量。

## 3. K=64 主结果

主 run 使用 `K=64`、seed `20260720`，保持与 V1 相同的语义粒度，便于比较指标数量级，但 V1/V2 的 cluster ID 不可互相映射。

| 指标 | CLIP V1 | VLM V2 | 变化 |
|---|---:|---:|---:|
| normalized JS divergence | 0.131069 | 0.090489 | -0.040580 |
| total variation distance | 0.329698 | 0.278240 | -0.051458 |
| target mass covered | 97.645% | 98.737% | +1.092 pp |
| strict quota overlap | 668 / 1,000 | 720 / 1,000 | +52 |
| zero-observed clusters | 6 | 2 | -4 |

VLM 认为当前 pilot 比 CLIP 测得的更接近 RAISE。最合理的解释是：V1 的一部分 shortfall 来自 CLIP 表示能力和 hard-cluster 边界，而不是全部来自生成模型的真实内容偏差。

但这不能表述为数据集本身“改善了”，因为图片没有改变，只是测量空间发生了变化。VLM V2 下仍有约 28% 的概率质量不匹配，aggregate drift 仍然存在。

## 4. 测量不确定性

### 4.1 K=64 Seed Sensitivity

同一 embeddings、同一 K 值运行五个 KMeans seeds：

| 指标 | Mean | Median | Min | Max |
|---|---:|---:|---:|---:|
| normalized JS | 0.08260 | 0.08441 | 0.07558 | 0.09049 |
| TV distance | 0.25865 | 0.26135 | 0.24449 | 0.27824 |
| target mass covered | 99.382% | 99.129% | 98.737% | 100.000% |
| strict overlap | 741.8 | 739 | 720 | 758 |
| shortfall | 258.2 | 261 | 242 | 280 |

因此更稳妥的结论不是“TV 精确等于 0.278”，而是：

> 在 Qwen3-VL-Embedding、K=64 的定义下，当前 pilot 的 TV 约为 0.24 至 0.28，strict overlap 约为 720 至 758。

### 4.2 Cluster Resolution Sensitivity

固定 seed `20260720`：

| K | JS | TV | Coverage | Strict overlap |
|---:|---:|---:|---:|---:|
| 32 | 0.05119 | 0.20801 | 100.000% | 792 |
| 64 | 0.09049 | 0.27824 | 98.737% | 720 |
| 128 | 0.14103 | 0.32728 | 95.167% | 675 |

K 越大，语义要求越细，有限的 1,000 张 candidate 更容易出现空 bins 和比例误差。K=64 继续作为当前主粒度；K=32 用于粗场景分布，K=128 适合作为长尾压力测试，不应混为同一个验收阈值。

## 5. K=64 主 Run 漂移结构

```text
over-represented clusters: 19
under-represented clusters: 43
exact-count clusters: 2
zero-observed clusters: 2
total excess: 280
total shortfall: 280
```

### 5.1 主要过量模式

下列语义名称来自 VLM cluster 代表图人工概括，不是预定义类别。

| Cluster | 代表语义 | 目标 | 实际 | 差值 |
|---:|---|---:|---:|---:|
| 20 | 室内走廊、空房间、桌面 | 24 | 81 | +57 |
| 5 | 林间道路和小径 | 18 | 69 | +51 |
| 39 | 文档、展板、文字密集画面 | 11 | 56 | +45 |
| 6 | 城市步行街和建筑街景 | 23 | 45 | +22 |
| 19 | 开阔山地/草地风景 | 19 | 35 | +16 |
| 30 | 建筑外立面 | 22 | 38 | +16 |

前三个 clusters 合计超额 153 张，占全部 280 张超额的 `54.6%`。其中 cluster 39 的过量还伴随生成图伪文字问题，既是语义频率偏差，也是潜在 shortcut 风险。

### 5.2 主要欠量模式

| Cluster | 代表语义 | 目标 | 实际 | 缺口 |
|---:|---|---:|---:|---:|
| 21 | 岩石山景和山体近景 | 46 | 23 | 23 |
| 31 | 花卉特写 | 17 | 2 | 15 |
| 14 | 密集人群、公共活动和节庆 | 21 | 8 | 13 |
| 28 | 林内混光和树干场景 | 13 | 1 | 12 |
| 9 | 室内建筑空间 | 26 | 15 | 11 |
| 0 | 普通室内与物件 | 13 | 3 | 10 |

### 5.3 完全缺失模式

| Cluster | 代表语义 | 目标 | 实际 |
|---:|---|---:|---:|
| 42 | 市场、食品摊位和密集陈列 | 6 | 0 |
| 45 | 开花枝条与天空背景 | 7 | 0 |

这两个 bins 无法通过 weighting 恢复，只能保留为当前 pilot 的已知缺口，或在下一轮定向补采。

## 6. 代表图核查

每张图上排为 RAISE cluster representatives，下排为 assigned generated images。

<table>
  <tr>
    <td width="50%"><img src="../assets/raise_pilot1000_vlm_v2/cluster_20.jpg" alt="VLM cluster 20" width="100%"><br><b>Cluster 20，过量</b><br>室内走廊、空房间和桌面。</td>
    <td width="50%"><img src="../assets/raise_pilot1000_vlm_v2/cluster_05.jpg" alt="VLM cluster 5" width="100%"><br><b>Cluster 5，过量</b><br>林间小径，真实与生成组内语义一致。</td>
  </tr>
  <tr>
    <td width="50%"><img src="../assets/raise_pilot1000_vlm_v2/cluster_39.jpg" alt="VLM cluster 39" width="100%"><br><b>Cluster 39，过量与 shortcut 风险</b><br>文档/文字画面聚合合理，但生成图存在伪文字。</td>
    <td width="50%"><img src="../assets/raise_pilot1000_vlm_v2/cluster_21.jpg" alt="VLM cluster 21" width="100%"><br><b>Cluster 21，欠量</b><br>岩石山体与近景山地。</td>
  </tr>
  <tr>
    <td width="50%"><img src="../assets/raise_pilot1000_vlm_v2/cluster_31.jpg" alt="VLM cluster 31" width="100%"><br><b>Cluster 31，欠量</b><br>花卉特写。</td>
    <td width="50%"><img src="../assets/raise_pilot1000_vlm_v2/cluster_14.jpg" alt="VLM cluster 14" width="100%"><br><b>Cluster 14，欠量</b><br>密集人群和公共活动。</td>
  </tr>
  <tr>
    <td width="50%"><img src="../assets/raise_pilot1000_vlm_v2/cluster_42.jpg" alt="VLM cluster 42" width="100%"><br><b>Cluster 42，零覆盖</b><br>食品摊位和密集市场陈列。</td>
    <td width="50%"><img src="../assets/raise_pilot1000_vlm_v2/cluster_45.jpg" alt="VLM cluster 45" width="100%"><br><b>Cluster 45，零覆盖</b><br>开花枝条与天空背景。</td>
  </tr>
</table>

该抽样显示 VLM clusters 在室内走廊、路径、文字画面、山地、花卉和人群等细粒度内容上具有较好的组内可解释性。它支持将 V2 作为当前语义测量主版本，但仍不能替代完整人工 QA。

## 7. VLM Sample Weights

主 run 的 image-side weights：

```text
weight < 1: 551 images
weight > 1: 449 images
median: 0.875
90th percentile: 1.754
maximum: 9.500
effective sample size: approximately 645 / 1,000
```

相比 CLIP V1 的 ESS 约 540，VLM V2 weighting 更温和。不过高权重和两个 zero bins 仍表明，权重只能用于探索性训练，不能把当前池变成真正的静态 balanced dataset。

## 8. 当前结论

1. 当前 preferred semantic audit 改为 Qwen3-VL-Embedding V2，不再以 CLIP 的单次 `TV=0.330` 作为唯一结论。
2. 对同一 1,000 张 pilot，更稳妥的 K=64 结论为 `JS=0.076–0.090`、`TV=0.244–0.278`、strict overlap `720–758`。
3. VLM 测量确认 aggregate drift 仍存在，但程度低于旧 CLIP 估计；一部分旧 shortfall 属于 measurement-space sensitivity。
4. 当前 pilot 可完整保留。带权训练可用于方法实验，发布无权重平衡集仍需补采。
5. 下一轮如果继续生成，应先根据 VLM clusters 重建 prompt anchors 和 quotas；不能继续用旧 CLIP cluster IDs 规划任务，再期待 VLM image-side 精确对齐。
6. 语义对齐仍不能证明没有伪文字、结构错误、stock-photo aesthetic、格式或 metadata shortcuts；这些必须通过独立 QA 和 probes 处理。

## 9. 产物路径

服务器主目录：

```text
/data4/xzp/provenance_chain_ai_root/semantic_alignment/raise_only_v2_qwen3vl
```

主 run：

```text
/data4/xzp/provenance_chain_ai_root/semantic_alignment/raise_only_v2_qwen3vl/pilot1000_v1_20260719/image_alignment_report
/data4/xzp/provenance_chain_ai_root/semantic_alignment/raise_only_v2_qwen3vl/pilot1000_v1_20260719/sensitivity/sensitivity_summary.json
```

本地可复核快照：

- [alignment_report.json](../artifacts/raise_pilot1000_vlm_v2_20260720/alignment_report.json)
- [cluster_summary.csv](../artifacts/raise_pilot1000_vlm_v2_20260720/cluster_summary.csv)
- [generator_summary.csv](../artifacts/raise_pilot1000_vlm_v2_20260720/generator_summary.csv)
- [sensitivity_summary.json](../artifacts/raise_pilot1000_vlm_v2_20260720/sensitivity_summary.json)
- [RAISE embedding metadata](../artifacts/raise_pilot1000_vlm_v2_20260720/raise_jpeg_qwen3vl_2b.npy.meta.json)
- [Generated embedding metadata](../artifacts/raise_pilot1000_vlm_v2_20260720/generated_jpeg_qwen3vl_2b.npy.meta.json)
- [RAISE JPEG conversion errors](../artifacts/raise_pilot1000_vlm_v2_20260720/raise_camera_jpeg512_q95.errors.jsonl)
