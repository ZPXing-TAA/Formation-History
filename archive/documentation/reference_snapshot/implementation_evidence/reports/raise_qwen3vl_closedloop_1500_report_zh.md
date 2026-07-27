# RAISE × Qwen3-VL 语义闭环生成 1500 合并报告

日期：2026-07-20

状态：生成、artifact 验证、Qwen3-VL image-side 回验和 100 张分层视觉抽样已完成；逐图人工验收和 detector-ready shortcut probes 尚未完成

> **后续口径修正（2026-07-20）：** 本 run 当时以 8,153 张可解码 RAISE 规划 prompts；
> detector-facing decoded-RGB 去重后，当前完整有效 Real pool 为 7,844。后续 prompt quota 与
> T2I 补生成必须以这 7,844 张为参考。本文的 1,337 `strict overlap` 是历史 run 诊断值；
> 当前 detector-facing 的 1,262 + 1,262 已重命名为
> `semantic_matched_diagnostic_subset`，不是默认训练集或 Real 准入条件。

当前主 run：`raise_qwen3vl_closedloop_1500_v1_20260720`

当前语义空间：`Qwen/Qwen3-VL-Embedding-2B`

本文取代 `raise_pilot1000_qwen3vl_consolidated_report_zh.md` 成为当前主报告。旧 1000 张 pilot 仅作为历史基线。

## 1. 结论

这次执行的是完整的 Qwen-VL 闭环，而不是继续使用旧 CLIP prompts：

```text
全部 8,153 张有效 RAISE
  -> 统一 JPEG semantic proxies
  -> Qwen3-VL-Embedding-2B
  -> 只在 RAISE 上拟合 K=64 clusters
  -> 每簇 3 张 RAISE anchors，由 Qwen3-VL-8B-Instruct 描述
  -> 按 RAISE 簇比例生成 1,500 张图
  -> 对 1,500 张最终成图重新提取同版本 Qwen embeddings
  -> 与 RAISE 分布比较
```

主 seed `20260720` 的最终 image-side 结果：

```text
normalized JS divergence: 0.013092
total variation distance: 0.110922
target mass coverage:     100.000%
strict quota overlap:     1,337 / 1,500
zero-observed clusters:   0 / 64
```

结论分三层：

1. **语义对齐有效。** 与旧 1000 张 pilot 相比，aggregate drift 明显下降，64 个 RAISE clusters 均有成图覆盖。
2. **不是逐图完全保持。** 1,162/1,500 张成图仍在计划 hard cluster，保持率为 77.47%；其余图片落到邻近或其他 clusters。
3. **还不是最终训练集验收。** 文件级完整性已通过，但全部 1,500 张 sidecar 仍是 `QA=review`；stock-photo aesthetic、模型风格、文字和人物伪影仍需单独 shortcut/quality probes。

## 2. 为什么是 1500，不是 1000 或 8153

全量 RAISE 用来估计目标分布，不要求生成侧一对一复制 8,153 张。

K=64 时最小 RAISE cluster 为 `25/8,153 = 0.3066%`。为了让每个 cluster 至少有 5 张计划样本，从而让 5 个 production generators 各覆盖一次，按 largest-remainder quota 计算的理论最小总量是 1,447。最终取整为 1,500：

```text
target clusters:              64
quota range:                  5 - 69
minimum generators/cluster:   5
generators:                   5
planned images/generator:     300
```

因此 1,500 是工程生成量，不是固定 benchmark 数字。1,337 张 overlap 只用于历史分布诊断；
主数据保留全部合格 T2I，并通过完整 7,844 张 Real 的高层类别比例指导定向补生成或替换，
不再把逐 cluster 精确匹配当作主训练要求。

## 3. 范围及其与主项目的关系

本 run 只处理形成历史项目中的一个子问题：让 `text-to-image` 的内容语义分布接近真实相机摄影。

```text
real reference:             RAISE only
real images used to fit P_cam: 8,153
generated history:          text-to-image only
generated images:           1,500
render style:               photographic
RAW/NEF compute path:       disabled
camera hardware/reshoot:    not used
provenance chain modeling:  not part of this run
```

它控制的是：

```text
P(content semantics | real camera)
~= P(content semantics | text-to-image)
```

它不证明完整 formation-history chain 已建成，也不替代 i2i、inpainting、composite、metadata、压缩、分辨率和传感器/ISP shortcut 控制。

## 4. 规划方法

### 4.1 真实侧

- 使用 RAISE 官方 8,156 条记录中的 8,153 张有效 TIFF；3 张已知损坏 TIFF 排除。
- 语义输入统一为最长边 512 px、quality 95、4:4:4、去 metadata 的 JPEG proxy。
- 使用 `Qwen/Qwen3-VL-Embedding-2B` 提取归一化 2,048 维向量。
- MiniBatchKMeans 只在 RAISE embeddings 上拟合，主设置为 K=64、seed `20260720`。

### 4.2 Anchors 和 captions

- 每个 cluster 从中心 80% 样本中做 k-center，固定选 3 张 anchor，共 192 张。
- 使用 `Qwen3-VL-8B-Instruct` 只描述图中可见内容，得到 192/192 条成功 caption。
- 192 条 caption 全部唯一；每簇严格 3 条。
- captions 生成的任务保留完整 lineage：RAISE image、Qwen embedding space、K、seed、anchor policy 和 caption model。

### 4.3 任务分配

192 anchors × 5 generators × 5 seeds 展开为 4,800 条候选，再按 RAISE quota 精确抽取 1,500 条：

| Generator | 计划 | 完成 | 失败 |
|---|---:|---:|---:|
| FLUX.1-dev | 300 | 300 | 0 |
| Qwen-Image-2512 | 300 | 300 | 0 |
| SD3.5 Large | 300 | 300 | 0 |
| SD3.5 Medium | 300 | 300 | 0 |
| Z-Image | 300 | 300 | 0 |
| **合计** | **1,500** | **1,500** | **0** |

计划层验证：64 个 cluster 的计数精确等于目标 quota，使用全部 192 个 anchors，每个 cluster 都跨越全部 5 个 generators。

## 5. Artifact 与测量完整性

```text
sidecars checked:          1,500
file/hash errors:          0
invalid/oversized previews: 0
duplicate file groups:    0
duplicate pixel groups:   0
JPEG proxy failures:      0
Qwen embedding failures:  0
QA status = review:        1,500
```

预览验证器会实际解码 JPEG、检查格式，并拒绝最大边超过 512 px 的预览。`review` 表示尚未完成逐图人工 pass/fail，不是文件错误。

正式 embedding 使用与真实侧相同的模型、instruction、预处理和归一化：

```text
model: Qwen/Qwen3-VL-Embedding-2B
dimension: 2,048
inference dtype: bfloat16
attention: SDPA
GPU: 3, 6, 7 only
model weights SHA-256:
  c73fa9caeddeb3ff831d46c085a7a5708343248ca777e90f2d486964464509c1
```

## 6. 主结果与漂移结构

### 6.1 Aggregate 结果

| 指标 | 旧 Pilot 1000，Qwen V2 | 当前闭环 1500 | 解释 |
|---|---:|---:|---|
| normalized JS，主 seed | 0.090489 | **0.013092** | 越低越接近 |
| TV，主 seed | 0.278240 | **0.110922** | 仍有 11.09% 概率质量需跨 bins 重分配 |
| target mass coverage | 98.737% | **100.000%** | 所有 RAISE 语义质量均被覆盖 |
| strict overlap | 720/1,000 | **1,337/1,500** | 比例从 72.0% 提升至 89.13% |
| zero-observed clusters | 2 | **0** | 主粒度无空簇 |

`TV=0.1109` 不表示 11.09% 图片是坏图，而是两个归一化 cluster 直方图达到一致所需移动的最小概率质量。

### 6.2 Planned → observed

任务 quota 精确匹配 RAISE，但成图会跨 cluster：

```text
same hard cluster:          1,162 / 1,500
hard-cluster retention:     77.47%
planned-vs-observed JS:     0.012806
planned-vs-observed TV:     0.108667
zero observed clusters:     0
```

这里的 planned-vs-observed 指标以取整后的 1,500 张 quota 为基准；主 alignment 指标以 RAISE 的归一化原始分布为基准，所以两组数值略有差异。

### 6.3 Cluster 残余偏移

```text
over-represented clusters: 21
under-represented clusters: 32
exact-count clusters:      11
total excess/shortfall:    163 / 163
largest over/under delta:  +17 / -13
```

主要过量：

| Cluster | Qwen anchors 概括 | 目标 | 实际 | 差值 |
|---:|---|---:|---:|---:|
| 3 | 山间湖泊、森林、远山 | 38 | 55 | +17 |
| 4 | 城堡、塔楼、庭院建筑 | 28 | 45 | +17 |
| 5 | 森林路径、木栈道 | 27 | 42 | +15 |
| 23 | 花园喷泉和雕塑 | 21 | 33 | +12 |
| 30 | 教堂、钟楼和历史建筑 | 33 | 45 | +12 |

主要欠量：

| Cluster | Qwen anchors 概括 | 目标 | 实际 | 差值 |
|---:|---|---:|---:|---:|
| 21 | 岩石山体、山脊人物 | 69 | 56 | -13 |
| 7 | 城市全景、屋顶和海岸城镇 | 24 | 13 | -11 |
| 39 | 石碑文字、复杂室内和古代棋盘 | 17 | 8 | -9 |
| 43 | 运河、水岸建筑和风车 | 40 | 31 | -9 |
| 54 | 雾中湖泊、山路和秋季木屋 | 20 | 11 | -9 |

漂移有明显的模型倾向：清晰、典型、易构图的湖景、建筑和林间道路更容易生成；复杂城市结构、文字/细节密集场景和细粒度山体更容易跨簇。

## 7. Generator 诊断

因为每个 cluster 都在规划时跨 5 个 generators，本表比旧 pilot 的模型比较更公平。

| Generator | 对 RAISE JS | Coverage | Hard-cluster retention | Planned→observed TV | Strict contribution |
|---|---:|---:|---:|---:|---:|
| FLUX.1-dev | 0.02562 | 100.00% | 77.67% | 0.1333 | 277 |
| Qwen-Image-2512 | 0.03256 | 98.85% | 78.67% | 0.1467 | 268 |
| SD3.5 Large | **0.01973** | 100.00% | 77.33% | **0.1233** | 274 |
| SD3.5 Medium | 0.03323 | 100.00% | 74.33% | 0.1767 | 255 |
| Z-Image | 0.03002 | 99.46% | **79.33%** | 0.1467 | 263 |

这些是分布保持诊断，不是图像质量排名。单图真实性、伪文字、人物结构和模型指纹仍需独立评估。

## 8. 稳健性

### 8.1 K=64 seed sensitivity

| Seed | JS | TV | Coverage | Strict overlap |
|---:|---:|---:|---:|---:|
| 20260718 | 0.04103 | 0.17615 | 99.289% | 1,235 |
| 20260719 | 0.03288 | 0.13200 | 98.172% | 1,304 |
| 20260720 | 0.01309 | 0.11092 | 100.000% | 1,337 |
| 20260721 | 0.04759 | 0.19568 | 100.000% | 1,208 |
| 20260722 | 0.02696 | 0.14204 | 100.000% | 1,286 |

五 seed 汇总：JS `0.01309–0.04759`，TV `0.11092–0.19568`，coverage `98.172%–100%`，strict overlap `1,208–1,337`。主 seed 同时用于规划，因此得到最好结果是合理的；不能只报告该单点。

### 8.2 Cluster resolution

固定 seed `20260720`：

| K | JS | TV | Coverage | Strict overlap |
|---:|---:|---:|---:|---:|
| 32 | 0.01707 | 0.10494 | 100.000% | 1,341 |
| 64 | 0.01309 | 0.11092 | 100.000% | 1,337 |
| 128 | 0.07828 | 0.22260 | 94.861% | 1,167 |

K=128 的长尾压力测试仍有明显缺口，说明 1,500 张适合 K=64 的主语义控制，但不足以保证更细的 128-bin 无空缺对齐。

## 9. 视觉巡检

### 9.1 同 anchor 跨模型

下图每一行使用同一个 RAISE-derived Qwen caption anchor，每一列为一个生成器。内容语义保持较稳定，同时能直接看到模型风格差异。

<img src="../artifacts/raise_qwen3vl_closedloop_1500_20260720/visual_qa/cross_generator_shared_anchors.jpg" alt="同一 Qwen anchors 在五个生成器上的结果" width="100%">

### 9.2 100 张分层抽样

每个生成器按排序后的 preview 路径每隔 15 张取 1 张，共 20 张；总计检查 100/1,500 张。

<table>
  <tr>
    <td width="50%"><img src="../artifacts/raise_qwen3vl_closedloop_1500_20260720/visual_qa/gen_flux1_dev_001_sample20.jpg" alt="FLUX 20 张抽样" width="100%"><br><b>FLUX.1-dev，20 张</b></td>
    <td width="50%"><img src="../artifacts/raise_qwen3vl_closedloop_1500_20260720/visual_qa/gen_qwen_image_2512_001_sample20.jpg" alt="Qwen-Image 20 张抽样" width="100%"><br><b>Qwen-Image，20 张</b></td>
  </tr>
  <tr>
    <td width="50%"><img src="../artifacts/raise_qwen3vl_closedloop_1500_20260720/visual_qa/gen_sd35_large_001_sample20.jpg" alt="SD3.5 Large 20 张抽样" width="100%"><br><b>SD3.5 Large，20 张</b></td>
    <td width="50%"><img src="../artifacts/raise_qwen3vl_closedloop_1500_20260720/visual_qa/gen_sd35_medium_001_sample20.jpg" alt="SD3.5 Medium 20 张抽样" width="100%"><br><b>SD3.5 Medium，20 张</b></td>
  </tr>
  <tr>
    <td colspan="2"><img src="../artifacts/raise_qwen3vl_closedloop_1500_20260720/visual_qa/gen_z_image_001_sample20.jpg" alt="Z-Image 20 张抽样" width="50%"><br><b>Z-Image，20 张</b></td>
  </tr>
</table>

抽样观察：

- 100 张均呈 photographic rendering，未见明显插画/海报化输出或可见 watermark。
- 建筑、自然、公共活动、室内、花卉、动物、食物和普通物件均有覆盖。
- FLUX 和 SD3.5 更常出现高锐度、强对称、干净的旅游/图库摄影风格；Qwen-Image 相对更接近普通相机记录。
- 少量文字、商标和特定地点内容被模型直接渲染，存在伪文字与实体复现风险。
- 公共活动和人群场景仍可能有小脸、肢体和舞台化构图问题。

这些观察支持“内容分布已接近”，但不等于 1,500 张逐图 QA 全部通过。

## 10. 当前验收判断

| 验收项 | 结果 | 判断 |
|---|---|---|
| 全量 RAISE 建模真实分布 | 8,153/8,153 有效图 | 通过 |
| Qwen-only 规划和回验 | 同一 embedding family、无旧 CLIP cluster | 通过 |
| 生成配额 | 64 clusters 精确，5 generators 各 300 | 通过 |
| 生成完整性 | 1,500 完成，0 失败 | 通过 |
| Artifact 完整性 | 0 error、0 duplicate | 通过 |
| K=64 aggregate alignment | JS 0.0131，TV 0.1109，coverage 100% | 通过，仍有残余漂移 |
| 多 seed 稳健性 | TV 0.1109–0.1957 | 通过 |
| Photographic rendering 抽样 | 100/100 无明显非摄影输出 | 抽样通过 |
| 逐图视觉 pass/fail | 1,500 均为 review | 未完成 |
| Metadata/format/resolution probes | 技术签名 1 种，违规 0 | 通过 |
| Semantic-only probe | 匹配诊断子集 BA/AUC=0.500/0.500 | 诊断值；由精确配平构造，不是硬通过条件 |
| 完整 formation-history 覆盖 | 当前仅 text-to-image | 不属于本 run |

当前 1,500 张既是 **Qwen-VL 语义对齐的 text-to-image candidate pool**，也已全部进入
统一 JPEG detector-ready 全量池。detector 训练前仍需：

1. 对文字/商标、人群、人物结构和过度美学化样本做逐图 QA 或自动 flagging。
2. 主实验使用完整 detector-ready pool：7,844 Real + 1,500 T2I；类别不平衡通过 balanced sampler、class-weighted loss 或每 epoch 轮换 Real 处理。1,262 + 1,262 只用于 matched diagnostic，不是默认训练池。
3. 把低阶视觉探针 BA=0.6538 和 Qwen 线性探针 BA=0.8077 作为跨生成器、跨相机实验的风险基线。
4. 对 i2i、inpainting 和 composite 分别重复同样的条件分布对齐，不能用本 run 代替其他形成历史。

## 11. 产物路径

服务器生成数据：

```text
/data4/xzp/provenance_chain_ai_root/datasets/raise_qwen3vl_closedloop_1500_v1_20260720
```

服务器语义审计：

```text
/data4/xzp/provenance_chain_ai_root/semantic_alignment/raise_only_v3_qwen3vl_closedloop/raise_qwen3vl_closedloop_1500_v1_20260720
```

服务器任务账本：

```text
/data4/xzp/provenance_chain_ai_root/runs/raise_qwen3vl_closedloop_1500_v1_20260720
```

本地报告证据：

```text
../artifacts/raise_qwen3vl_closedloop_1500_20260720
```

Detector-ready 数据与审计：

```text
/data4/xzp/provenance_chain_ai_root/detector_ready/raise_t2i_qwen3vl_v1_20260720
../reports/raise_t2i_detector_ready_shortcut_audit_zh.md
../artifacts/raise_t2i_detector_ready_20260720
```

关键机器可读文件：

- `audit/image_alignment_report/alignment_report.json`
- `audit/image_alignment_report/cluster_summary.csv`
- `audit/image_alignment_report/generator_summary.csv`
- `audit/image_alignment_report/candidate_weights.jsonl`
- `audit/image_alignment_report/selected_candidates.jsonl`（历史 1,337 张 cluster-overlap 诊断 manifest）
- `audit/closedloop_diagnostics.json`
- `audit/sensitivity_summary.json`
- `audit/artifact_verification.json`
- `run/plan_validation.json`
- `captioning/captions.jsonl`
