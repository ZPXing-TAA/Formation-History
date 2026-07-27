# RAISE 语义对齐 Pilot 1000 合并报告

> 历史基线：本文记录旧 1,000 张 pilot。当前主报告已更新为 `raise_qwen3vl_closedloop_1500_report_zh.md`。

日期：2026-07-20

状态：Pilot 生成、artifact 巡检和 Qwen3-VL-Embedding V2 测量已完成；最终数据集验收尚未完成

当前语义测量主版本：`Qwen/Qwen3-VL-Embedding-2B`

本文是旧 Pilot 的合并归档报告，合并以下三类证据：

1. 1,000 张 text-to-image pilot 的生成和 artifact 完整性；
2. 生成结果及失败模式的人工视觉抽样；
3. 基于 JPEG semantic proxy 和 Qwen3-VL-Embedding 的 image-side 语义分布测量。

原 CLIP 报告只保留为历史基线。除专门标注的历史对照外，本文的语义结论、cluster ID、sample weight 和后续建议均以 Qwen3-VL V2 为准。

## 1. 一页结论

### 1.1 已完成的部分

- 使用全部 8,153 张可解码 RAISE TIFF 作为唯一真实摄影参考，不读取 RAW/NEF，不重新拍摄，也不涉及相机硬件。
- 完成 1,000 张 photographic pilot，5 个 production generators 各 200 张，生成失败为 0。
- 1,000 个 sidecars 全部通过文件级验证：无缺图、hash/file error、重复文件组或重复像素组。
- 将 RAISE 和 generated images 统一转换为 512px、quality 95、4:4:4 JPEG semantic proxies。
- 使用 `Qwen/Qwen3-VL-Embedding-2B` 从头提取 2,048 维图像向量，只用 RAISE 拟合新 clusters，再把 generated images 分配到这些 clusters。
- K=64 的五个 seeds 均显示 pilot 已覆盖绝大多数 RAISE 语义质量。

### 1.2 当前主结论

在 Qwen3-VL-Embedding、K=64 的定义下，五个 KMeans seeds 得到：

```text
normalized JS divergence: 0.07558 - 0.09049
total variation distance: 0.24449 - 0.27824
target mass coverage:      98.737% - 100.000%
strict quota overlap:      720 - 758 / 1,000
```

因此，本轮方法有效，但还没有实现 image-side 精确匹配：

- 生成图的总体语义分布已经接近 RAISE，且比旧 CLIP 单次测量显示的更接近；
- aggregate drift 仍然存在，主要表现为少数常见模式过量、较多细粒度模式欠量；
- `TV=0.244-0.278` 表示若要让两个 cluster 直方图一致，约 24.4%-27.8% 的概率质量需要在 bins 之间重新分配，不表示这些图片都是坏图；
- 当前 1,000 张可以完整保留为 pilot，也可用于带权探索实验，但不能称为无权重、严格平衡的最终训练子集。

### 1.3 是否符合当前计划

Pilot 执行流程符合计划，最终 dataset acceptance 尚未完成。

| 计划项 | 当前结果 | 判断 |
|---|---|---|
| 只用 RAISE 建模真实摄影语义 | 8,153 张有效真实图 | 完成 |
| 不使用 RAW/NEF 或硬件重拍 | TIFF 转 JPEG proxy；无硬件环节 | 完成 |
| 生成 1,000 张 pooled pilot | 5 个生成器各 200，失败 0 | 完成 |
| 对最终图片从头做 VLM 测量 | Qwen3-VL V2 observed-image audit | 完成 |
| 覆盖主要 RAISE 语义 | coverage 98.737%-100% | 基本完成 |
| Image-side 精确匹配 RAISE | TV 0.244-0.278 | 未完成 |
| 无权重抽出 1,000 张严格匹配子集 | strict overlap 720-758 | 当前不可行 |
| 排除内容和其他 shortcuts | 仅完成人工抽样，已发现风险 | 未完成 |
| 对其他形成历史分别对齐 | 当前只有 text-to-image | 未执行 |
| metadata/format/semantic-only probes | 尚未运行 | 未执行 |

## 2. Pilot 设计与生成结果

### 2.1 范围

```text
real reference: RAISE
valid real images: 8,153 TIFF
generated pilot: 1,000 images
history type: text-to-image only
render style: photographic only
RAW/NEF compute path: disabled
camera hardware / reshoot: not used
```

任务最初按 CLIP V1 的 RAISE-derived prompt clusters 规划。这个规划用于生成调度，不再作为当前 image-side 语义结论。Qwen3-VL V2 从图像重新建立了独立语义空间，V1/V2 cluster IDs 不可直接映射。

### 2.2 生成结果

| Generator | 完成 | 失败 |
|---|---:|---:|
| FLUX.1-dev | 200 | 0 |
| Qwen-Image-2512 | 200 | 0 |
| SD3.5 Large | 200 | 0 |
| SD3.5 Medium | 200 | 0 |
| Z-Image | 200 | 0 |
| **合计** | **1,000** | **0** |

这里的 `Qwen-Image-2512` 是五个图像生成器之一；用于测量的 `Qwen3-VL-Embedding-2B` 是独立的视觉语言 embedding 模型，两者作用不同。

### 2.3 Artifact 完整性

```text
sidecars checked:        1,000
missing images:          0
hash/file errors:        0
duplicate file groups:  0
duplicate pixel groups: 0
QA status = review:      1,000
```

`review` 表示尚未完成逐图人工 pass/fail，不表示文件错误。

## 3. 当前 Qwen3-VL 测量方法

### 3.1 为什么先转 JPEG

RAISE 原 TIFF 约 175 GB。为统一真实图和生成图的测量输入并降低 I/O，语义测量使用以下 proxy：

```text
format: JPEG
max edge: 512 px
quality: 95
subsampling: 4:4:4
metadata: stripped
resize: aspect-ratio preserving Lanczos
```

| 输入 | 原始记录 | 有效 JPEG | 失败 |
|---|---:|---:|---:|
| RAISE TIFF | 8,156 | 8,153 | 3 个已知损坏 TIFF |
| Generated pilot | 1,000 | 1,000 | 0 |

21 张混合 smoke test 中，原图向量与 JPEG proxy 向量的逐图 cosine 为：

```text
mean:                  0.99325
median:                0.99447
minimum:               0.98166
RAISE subset mean:     0.99508
generated subset mean: 0.99123
```

因此 JPEG proxy 显著降低了解码成本，同时没有观察到足以改变本轮 aggregate 语义判断的表示偏移。

### 3.2 模型与运行环境

```text
model: Qwen/Qwen3-VL-Embedding-2B
embedding dimension: 2,048
inference dtype: bfloat16
saved dtype: normalized float32
attention: SDPA
model weights SHA-256:
  c73fa9caeddeb3ff831d46c085a7a5708343248ca777e90f2d486964464509c1
instruction:
  Represent this image for semantic distribution measurement of camera photographs,
  focusing on scene, subjects, activities, lighting, composition, texture, and
  photographic conditions.
```

环境分工：

- `qwen`：PyTorch `2.10.0+cu128`、Transformers `5.13.0.dev0`、vLLM `0.19.0`；
- `MAS`：scikit-learn `1.7.2`，负责 MiniBatchKMeans 和 alignment statistics；
- GPU：只使用 3、6、7 三张 A6000。

正式 embedding 使用 Qwen 模型仓库提供的 Transformers 实现，以保持官方图像预处理和 pooling；vLLM 存在于环境中，但没有生成本次正式向量。

### 3.3 统计流程

```text
RAISE TIFF + generated originals
  -> JPEG semantic proxies
  -> Qwen3-VL image embeddings
  -> fit KMeans on RAISE embeddings only
  -> assign generated embeddings to RAISE centers
  -> compare normalized histograms
  -> compute JS, TV, coverage, strict overlap and sample weights
```

这些是最终图片的 observed-image 证据，不是 prompt proxy，也没有复用 CLIP embeddings 或 centers。

## 4. Qwen3-VL V2 主结果

### 4.1 主 Run 与历史基线

主 run 使用 `K=64`、seed `20260720`：

| 指标 | CLIP V1 历史基线 | Qwen3-VL V2 主 run | 变化 |
|---|---:|---:|---:|
| normalized JS divergence | 0.131069 | 0.090489 | -0.040580 |
| total variation distance | 0.329698 | 0.278240 | -0.051458 |
| target mass covered | 97.645% | 98.737% | +1.092 pp |
| strict quota overlap | 668 / 1,000 | 720 / 1,000 | +52 |
| zero-observed clusters | 6 | 2 | -4 |

图片本身没有改变，变化来自测量空间。合理结论是：CLIP V1 放大了部分 hard-cluster shortfall，但 Qwen3-VL V2 仍确认存在 aggregate drift。不能把指标改善表述成数据集被修复。

### 4.2 K=64 Seed Sensitivity

| 指标 | Mean | Median | Min | Max |
|---|---:|---:|---:|---:|
| normalized JS | 0.08260 | 0.08441 | 0.07558 | 0.09049 |
| TV distance | 0.25865 | 0.26135 | 0.24449 | 0.27824 |
| target mass covered | 99.382% | 99.129% | 98.737% | 100.000% |
| strict overlap | 741.8 | 739 | 720 | 758 |

报告范围值比只报告 seed `20260720` 的单点更稳妥。它也说明 hard KMeans 边界和初始化对结果有可见影响。

### 4.3 Cluster Resolution Sensitivity

固定 seed `20260720`：

| K | JS | TV | Coverage | Strict overlap |
|---:|---:|---:|---:|---:|
| 32 | 0.05119 | 0.20801 | 100.000% | 792 |
| 64 | 0.09049 | 0.27824 | 98.737% | 720 |
| 128 | 0.14103 | 0.32728 | 95.167% | 675 |

K 越大，语义要求越细；在只有 1,000 张 candidate 时，更容易出现空 bins 和比例误差。K=64 继续作为主粒度，K=32 用于粗场景检查，K=128 只作为长尾压力测试。

## 5. 漂移结构

主 run 的 K=64 结果为：

```text
over-represented clusters: 19
under-represented clusters: 43
exact-count clusters:       2
zero-observed clusters:      2
total excess / shortfall:    280 / 280
```

### 5.1 主要过量模式

| Cluster | 人工概括的代表语义 | 目标 | 实际 | 差值 |
|---:|---|---:|---:|---:|
| 20 | 室内走廊、空房间、桌面 | 24 | 81 | +57 |
| 5 | 林间道路和小径 | 18 | 69 | +51 |
| 39 | 文档、展板、文字密集画面 | 11 | 56 | +45 |
| 6 | 城市步行街和建筑街景 | 23 | 45 | +22 |
| 19 | 开阔山地/草地风景 | 19 | 35 | +16 |
| 30 | 建筑外立面 | 22 | 38 | +16 |

前三个 clusters 合计超额 153 张，占 280 张总超额的 54.6%。Cluster 39 同时出现伪文字风险，既是频率漂移，也是潜在 shortcut 风险。

### 5.2 主要欠量和完全缺失模式

| Cluster | 人工概括的代表语义 | 目标 | 实际 | 缺口 |
|---:|---|---:|---:|---:|
| 21 | 岩石山景和山体近景 | 46 | 23 | 23 |
| 31 | 花卉特写 | 17 | 2 | 15 |
| 14 | 密集人群、公共活动和节庆 | 21 | 8 | 13 |
| 28 | 林内混光和树干场景 | 13 | 1 | 12 |
| 9 | 室内建筑空间 | 26 | 15 | 11 |
| 0 | 普通室内与物件 | 13 | 3 | 10 |
| 42 | 市场、食品摊位和密集陈列 | 6 | 0 | 6 |
| 45 | 开花枝条与天空背景 | 7 | 0 | 7 |

Cluster 42 和 45 在主 run 中完全缺失，无法通过 weighting 恢复，只能记录为 pilot 缺口或进行定向补采。

### 5.3 Cluster 代表图核查

每张 contact sheet 上排为 RAISE representatives，下排为 assigned generated images。

<table>
  <tr>
    <td width="50%"><img src="../assets/raise_pilot1000_vlm_v2/cluster_20.jpg" alt="VLM cluster 20" width="100%"><br><b>Cluster 20，过量</b><br>室内走廊、空房间和桌面。</td>
    <td width="50%"><img src="../assets/raise_pilot1000_vlm_v2/cluster_05.jpg" alt="VLM cluster 5" width="100%"><br><b>Cluster 5，过量</b><br>林间小径，真实与生成组内语义一致。</td>
  </tr>
  <tr>
    <td width="50%"><img src="../assets/raise_pilot1000_vlm_v2/cluster_39.jpg" alt="VLM cluster 39" width="100%"><br><b>Cluster 39，过量与 shortcut 风险</b><br>文档和文字画面聚合合理，但生成图存在伪文字。</td>
    <td width="50%"><img src="../assets/raise_pilot1000_vlm_v2/cluster_21.jpg" alt="VLM cluster 21" width="100%"><br><b>Cluster 21，欠量</b><br>岩石山体与近景山地。</td>
  </tr>
  <tr>
    <td width="50%"><img src="../assets/raise_pilot1000_vlm_v2/cluster_14.jpg" alt="VLM cluster 14" width="100%"><br><b>Cluster 14，欠量</b><br>密集人群和公共活动。</td>
    <td width="50%"><img src="../assets/raise_pilot1000_vlm_v2/cluster_42.jpg" alt="VLM cluster 42" width="100%"><br><b>Cluster 42，零覆盖</b><br>食品摊位和密集市场陈列。</td>
  </tr>
</table>

这些样本支持 cluster 的组内可解释性，但只能作为抽样核查，不能替代完整人工 QA。

## 6. 生成器层面

以下为每个生成器各自的 200 张成图相对全量 RAISE 分布的 Qwen3-VL V2 诊断：

| Generator | 图片数 | JS | Coverage | 主 run strict overlap contribution |
|---|---:|---:|---:|---:|
| FLUX.1-dev | 200 | 0.2671 | 69.32% | 152 |
| Qwen-Image-2512 | 200 | 0.2822 | 66.70% | 155 |
| SD3.5 Large | 200 | 0.3324 | 64.17% | 135 |
| SD3.5 Medium | 200 | 0.2481 | 79.68% | 139 |
| Z-Image | 200 | 0.2967 | 69.16% | 139 |

这些数字不能用作生成器质量排名。本轮各生成器收到的目标语义区段不同，单模型只有 200 张，且 pooled 结果会受到模型间偏差互相补偿的影响。公平比较需要让多个生成器交叉生成相同的 VLM prompt anchors 和 quotas。

## 7. 人工视觉巡检

### 7.1 已观察到的结果

- 风景、建筑和城市水景通常能实现目标内容并保持 photographic rendering。
- 多数抽样没有插画、海报或 watermark shortcut。
- 风景和建筑普遍偏居中、对称、干净，存在旅游摄影或 stock-photo aesthetic shortcut。
- 多人场景出现手部结构错误、脸部或头发融合和 staged-photo 倾向。
- 文档类场景出现不可读伪文字；这与 VLM cluster 39 的频率过量叠加。
- 部分室内彩色光照偏夸张。

### 7.2 代表性成图与失败模式

<table>
  <tr>
    <td width="50%"><img src="../assets/raise_pilot1000/qwen_venice_good.jpg" alt="Qwen 威尼斯水景样本" width="100%"><br><b>Qwen-Image，较好样本</b><br><code>air_pend_qwen_00601352</code><br>城市水景、建筑和透视关系自然。</td>
    <td width="50%"><img src="../assets/raise_pilot1000/qwen_group_staged_risk.jpg" alt="Qwen 室内多人样本" width="100%"><br><b>Qwen-Image，摆拍风险</b><br><code>air_pend_qwen_02019182</code><br>姿态、视线和布光偏统一。</td>
  </tr>
  <tr>
    <td width="50%"><img src="../assets/raise_pilot1000/flux_bridge_good.jpg" alt="FLUX 木质廊桥样本" width="100%"><br><b>FLUX，较好样本</b><br><code>air_pend_flux_00600004</code><br>摄影质感成立，但构图过于居中和对称。</td>
    <td width="50%"><img src="../assets/raise_pilot1000/sd35l_hands_failure.jpg" alt="SD3.5 Large 多人手部失败样本" width="100%"><br><b>SD3.5 Large，明显失败</b><br><code>air_pend_sd35l_02049786</code><br>手指数量、关节连接和肢体归属错误。</td>
  </tr>
  <tr>
    <td width="50%"><img src="../assets/raise_pilot1000/sd35m_amphitheater_good.jpg" alt="SD3.5 Medium 露天剧场样本" width="100%"><br><b>SD3.5 Medium，较好样本</b><br><code>air_pend_sd35m_00604142</code><br>空间层次和自然光照基本可信。</td>
    <td width="50%"><img src="../assets/raise_pilot1000/zimage_text_failure.jpg" alt="Z-Image 纸面文字失败样本" width="100%"><br><b>Z-Image，明显失败</b><br><code>air_pend_zimg_02029149</code><br>出现大量不可读伪文字。</td>
  </tr>
</table>

因此，语义分布接近不等于单图质量或 shortcut 检查通过。后续 QA 至少要分别记录：

```text
semantic_match
photographic_naturalness
anatomy_integrity
text_or_watermark_shortcut
over_stylized_or_stock_aesthetic
```

## 8. Weighting 的能力与限制

主 run 的 image-side Qwen3-VL weights 为：

```text
weight < 1:              551 images
weight > 1:              449 images
median:                  0.875
90th percentile:         1.754
maximum:                 9.500
effective sample size:   approximately 645 / 1,000
```

Weighting 可以降低过量 clusters 的训练采样概率，并提高已有但欠量 clusters 的影响；它不能补回 cluster 42 和 45，因为当前池中没有对应图片。最大权重 9.5 也可能增加训练方差，因此探索实验必须记录 weight clipping、归一化方法和 sampler seed。

## 9. 误差来源与边界

当前 drift 不能只归因于生成模型，也不能只归因于测量器。可见来源包括：

1. 生成模型对常见场景、干净构图和美学化输出的先验偏好；
2. 复杂人物、文字、普通街景和长尾构图的条件遵循能力有限；
3. 原生成任务按 CLIP V1 anchors 规划，而当前验收空间已改为 Qwen3-VL V2；
4. hard KMeans assignment 的边界和 seed sensitivity；
5. 1,000 张 pilot 对细粒度低频 clusters 的有限样本波动。

因此，本轮要回答的是“当前 1,000 张在指定 Qwen3-VL 测量协议下有多接近 RAISE”，而不是证明存在唯一客观的语义距离。

## 10. 当前决定与下一步

1. 冻结并保留全部 1,000 张原始 pilot，不把 strict-overlap shortfall 当作逐图失败数。
2. 以 Qwen3-VL V2 作为当前唯一语义测量主版本；CLIP V1 只作历史敏感性对照。
3. 探索性训练可使用 Qwen3-VL image-side weights，但必须预注册 clipping 和采样规则。
4. 若需要无权重平衡子集，先按 Qwen3-VL clusters 重建 prompt anchors 和 quotas，再以 50-100 张小批次闭环补采。
5. 补采优先覆盖 cluster 42、45，以及 cluster 21、31、14、28 等高缺口模式。
6. 下一轮让主要语义 anchors 在多个生成器之间交叉，减少 generator 和内容区段绑定。
7. 在扩展到 8,153 张或其他形成历史前，完成逐图或分层人工 QA，以及 semantic-only、metadata 和 format shortcut probes。
8. 对 i2i、inpainting 和 composite 分别回验 `P(z | history)`；当前 text-to-image pilot 不能代表其他 history types 已对齐。

## 11. 可复核产物

### 11.1 服务器

```text
/data4/xzp/provenance_chain_ai_root/datasets/raise_aligned_photo_pilot1000_v1_20260719
/data4/xzp/provenance_chain_ai_root/runs/raise_aligned_photo_pilot1000_v1_20260719/tasks.jsonl
/data4/xzp/provenance_chain_ai_root/runs/raise_aligned_photo_pilot1000_v1_20260719/tasks.sqlite3
/data4/xzp/provenance_chain_ai_root/semantic_alignment/raise_only_v1/pilot1000_v1_20260719/artifact_verification.json
/data4/xzp/provenance_chain_ai_root/semantic_alignment/raise_only_v2_qwen3vl/pilot1000_v1_20260719/image_alignment_report
/data4/xzp/provenance_chain_ai_root/semantic_alignment/raise_only_v2_qwen3vl/pilot1000_v1_20260719/sensitivity/sensitivity_summary.json
```

### 11.2 本地快照

- [Qwen3-VL alignment report](../artifacts/raise_pilot1000_vlm_v2_20260720/alignment_report.json)
- [Qwen3-VL cluster summary](../artifacts/raise_pilot1000_vlm_v2_20260720/cluster_summary.csv)
- [Qwen3-VL generator summary](../artifacts/raise_pilot1000_vlm_v2_20260720/generator_summary.csv)
- [K/seed sensitivity summary](../artifacts/raise_pilot1000_vlm_v2_20260720/sensitivity_summary.json)
- [RAISE embedding metadata](../artifacts/raise_pilot1000_vlm_v2_20260720/raise_jpeg_qwen3vl_2b.npy.meta.json)
- [Generated embedding metadata](../artifacts/raise_pilot1000_vlm_v2_20260720/generated_jpeg_qwen3vl_2b.npy.meta.json)
- [RAISE JPEG conversion errors](../artifacts/raise_pilot1000_vlm_v2_20260720/raise_camera_jpeg512_q95.errors.jsonl)

历史 CLIP V1 快照保留在 `../artifacts/raise_pilot1000_semantic_drift_20260720/`，只用于复现实验和表示空间敏感性比较。
