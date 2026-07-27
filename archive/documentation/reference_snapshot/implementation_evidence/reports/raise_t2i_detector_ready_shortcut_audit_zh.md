# RAISE 完整 Real 分布指导 T2I 构建与 shortcut 诊断报告

日期：2026-07-21  
状态：**formation history 子项目的 Real-guided T2I 语义构建已重新定向；Cluster 8/21/27 已完成人工复核；full pools 为主，严格匹配子集仅用于诊断**

> 本报告只评估 formation history 子项目中的一个局部问题：以完整 camera-captured
> Real pool 的内容分布指导 T2I prompt construction，并审计当前 T2I 是否大致覆盖该分布。
> 它不表示完整 formation history benchmark 已建成，也不把 Real 与 T2I 在通用视觉
> embedding 中完全不可分作为目标。

## 1. 修正后的任务关系

```text
完整有效 Real pool（7,844）
→ 统计整体语义分布
→ 将细 cluster 人工归纳为可解释类别
→ 计算 T2I prompt target quotas
→ 补生成或替换 T2I
→ 对成图重新做分布与 shortcut 诊断
```

当前 1,500 张 T2I 不再反向决定 Real 的保留规模。逐 cluster 严格匹配也不再是主数据的
硬要求；主数据只要求主要类别覆盖、比例大致接近且没有明显标签—内容绑定。

## 2. 三个数据规模及 1,262 的来源

| 数据角色 | Real | T2I | 用途 |
|---|---:|---:|---|
| 原始 RAISE 清单 | 8,156 | - | 输入记录 |
| 可解码 RAISE | 8,153 | - | 排除 3 张损坏图后的中间规模 |
| `full_real_pool` | **7,844** | - | 可解码后再移除 309 个 decoded-RGB 重复对应项；完整 Real 参考与训练池 |
| `full_t2i_pool` | - | **1,500** | 所有通过当前质量检查的 T2I |
| `semantic_matched_diagnostic_subset` | **1,262** | **1,262** | 语义 shortcut 诊断与受控消融 |

7,844 的计算为：

```text
8,156 - 3 - 309 = 7,844
```

1,262 不是预设目标。实现先按完整 Real 分布把 1,500 张规模折算为各 Qwen cluster 的
目标配额，再在当前 T2I 实际 assignment 中取可用 overlap；随后在每个
`split × cluster` 中抽取等量 Real。当前 overlap 求和恰好为 1,262。换言之，它是当前
T2I 分布下可构造的严格诊断规模，不是 Real 的准入标准，也不是默认训练规模。

## 3. Manifest 结构与默认训练政策

远端数据根目录：

`/data4/xzp/provenance_chain_ai_root/detector_ready/raise_t2i_qwen3vl_v1_20260720`

| Manifest | 记录数 | 定位 |
|---|---:|---|
| `manifests/full_real_pool.jsonl` | 7,844 | 完整有效 Real；不因 semantic matching 删除 |
| `manifests/full_t2i_pool.jsonl` | 1,500 | 完整合格 T2I |
| `manifests/detector_samples.jsonl` | 9,344 | full pools 合并训练视图；默认只含 class-balance 权重 |
| `manifests/semantic_matched_diagnostic_subset.jsonl` | 2,524 | 1,262 + 1,262，仅用于诊断 |
| `manifests/semantic_reweighted_diagnostic_full_pool.jsonl` | 9,344 | 逐 cluster 语义重权重的可选诊断视图，不是默认训练清单 |

默认训练清单现在是 `detector_samples.jsonl`，不是严格匹配子集。需要类别平衡时，使用
balanced sampler、class-weighted loss，或每个 epoch 从完整 Real pool 中轮换抽样；不得
通过物理删除未匹配 Real 构造唯一训练集。

## 4. 完整 Real 分布到 prompt quota

当前 Qwen detector-facing 审计使用全部 7,844 张 Real 拟合 64 个 clusters。人工依据
RAISE caption anchors（必要时辅以已生成图对应 prompt）将 clusters 归纳为 10 个主要类别，
再直接按各类别在 7,844 张 Real 中的比例，用 largest remainder 分配 1,500 个目标名额。

| 高层类别 | Real | Real 比例 | T2I 目标 | 当前 T2I | 补充 | 减少/替换 |
|---|---:|---:|---:|---:|---:|---:|
| Animals and plants | 713 | 9.09% | 136 | 139 | 0 | 3 |
| Architecture and historic sites | 2,153 | 27.45% | 412 | 444 | 0 | 32 |
| Indoor daily scenes | 188 | 2.40% | 36 | 36 | 0 | 0 |
| Natural landscapes | 2,684 | 34.22% | 513 | 508 | 5 | 0 |
| Night and low-light scenes | 124 | 1.58% | 24 | 37 | 0 | 13 |
| Objects, food, and still life | 560 | 7.14% | 107 | 97 | 10 | 0 |
| Other long-tail content | 53 | 0.68% | 10 | 6 | 4 | 0 |
| People and public activities | 404 | 5.15% | 77 | 69 | 8 | 0 |
| Streets and urban environments | 881 | 11.23% | 169 | 149 | 20 | 0 |
| Transportation and infrastructure | 84 | 1.07% | 16 | 15 | 1 | 0 |
| **合计** | **7,844** | **100%** | **1,500** | **1,500** | **48** | **48** |

因此，在保持 T2I pool 仍为 1,500 张的前提下，当前高层类别层面的最小修正建议是：定向
补充 48 张欠量类别，并替换 48 张过量类别。优先增加 streets/urban 20、
objects/food/still-life 10、people/public activities 8、natural landscapes 5、long-tail 4、transportation 1；
相应减少或替换 architecture 32、night/low-light 13、animals/plants 3。

这 48 是高层类别修正量，不要求 64 个 clusters 一一精确配平。机器可读产物同时保留
cluster-level delta 作为 prompt 多样性和长尾巡检线索。2026-07-21 已查看 detector-facing
Real representatives 并确认：Cluster 8 为旋转木马/游乐场人群，归入
`people_and_public_activities`；Cluster 21 为山地湖泊，归入 `natural_landscapes`；
Cluster 27 为奶酪生产/熟成空间，归入 `objects_food_and_still_life`。64 个 cluster 当前均已复核。

上述 48 张是保留旧池时的**最小修复方案**。当前也允许完全重建 T2I，因此首选方案改为：
按照新 category quotas 在独立目录生成 1,500 张 v2，不根据旧图质量做选择性保留；v2 完成
逐图 QA、重复检查、embedding 回验和 manifest 完整性检查后，再归档或删除旧 v1。这样可以
避免“只替换明显差图”造成的选择偏差，同时保留失败时的可回退版本。

产物位于：

`../artifacts/raise_t2i_detector_ready_20260720/prompt_distribution/`

- `real_cluster_distribution.csv`
- `prompt_category_distribution.csv`
- `cluster_gap_diagnostics.csv`
- `t2i_prompt_quotas.json`（后续生成脚本读取）
- `prompt_quota_report.md`

## 5. 继续保留的硬质量控制

- 损坏图片检查和 decoded RGB 完全重复检查；相同像素在 detector-facing pool 中只保留一张。
- 相同像素、prompt group、相关 lineage 和近重复样本不得跨 split。
- 统一 detector-facing JPEG 规格，清除 EXIF、ICC、XMP，使用同一匿名路径结构。
- 检查缺失图片、孤儿图片、manifest/file mismatch 和路径泄漏。
- 完全相同像素若有不同内部处理历史，可保留内部 lineage/audit 记录，但不能充当多个独立视觉训练样本。

当前硬技术检查仍为：技术签名 1、JPEG 量化表签名 1、metadata/格式违规 0、文件和 decoded
pixel 重复组 0、lineage/prompt/perceptual group 跨 split 0、缺图和孤儿图 0。

## 6. Probe 的正确定位

| Probe | Balanced accuracy | ROC AUC | 解释 |
|---|---:|---:|---|
| Path / filename | 0.5111 | 0.5120 | 接近随机；仅诊断路径泄漏 |
| Cluster-only，full pool | 0.5520 | 0.5908 | 轻度类别比例差异；用于指导 prompts |
| Cluster-only，matched diagnostic | 0.5000 | 0.5000 | 精确配平的构造结果，不是独立通过证据 |
| Low-complexity visual，matched diagnostic | 0.6538 | 0.7676 | 颜色、亮度、饱和度、梯度等综合差异 |
| Qwen linear，matched diagnostic | 0.8077 | 0.9077 | 混合细语义、构图、风格与可能的形成痕迹 |

这些 probe 全部是 diagnostic indicators。较高 performance 应触发分层检查、prompt/样本替换或
干预实验，但不自动判定数据不可用，也不要求 Real/T2I 在通用视觉 embedding 中完全不可分。
只有损坏、重复、manifest/file mismatch、技术信息暴露和 split leakage 等结构性问题继续作为
硬失败条件。

## 7. 当前边界与尚未解决事项

1. 新 v2 的 1,500 个 generation tasks 尚未构造和执行；旧 v1 在 v2 验收前继续保留作回退。
2. 无论采用完整重建还是 48 张最小修复，实际生成后都必须重新 embedding 和审计，不能用 prompt 标签代替成图结论。
3. 新 T2I 需要逐图人工 pass/fail；重点检查伪文字、人物结构、异常肢体、空间关系和过度审美化。
4. Low-complexity 与 Qwen probe 仍显示明显可分性，需要用于诊断风格/构图偏差与设计干预实验，而不是作为自动退出阈值。
5. 本报告不处理其他 formation-history 类型、外部相机域或完整 provenance chain，也不宣称最终 benchmark 完成。

本地归档：`../artifacts/raise_t2i_detector_ready_20260720/`
