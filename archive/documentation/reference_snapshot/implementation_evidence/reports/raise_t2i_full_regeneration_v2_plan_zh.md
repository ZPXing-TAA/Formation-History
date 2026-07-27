# RAISE-guided T2I 完整重建 v2 执行计划

日期：2026-07-21  
状态：当前 detector-facing anchors 已重新 caption；1,500 条 v2 tasks 已构造并通过完整性审计；等待冒烟生成

## 已确认决策

- Cluster 8 → `people_and_public_activities`：旋转木马、游乐场和公共活动人群。
- Cluster 21 → `natural_landscapes`：山地湖泊、林地、岸边植被和远处村镇。
- Cluster 27 → `objects_food_and_still_life`：奶酪制作、生产设备和熟成架。
- 允许旧 1,500 张 T2I 全部弃用并重新生成。
- 默认训练数据仍使用完整 `7,844 Real + 1,500 T2I`；matched subset 仅用于诊断。

## 为什么不立即删除旧池

完整重建采用版本化切换：先在独立的 v2 run/dataset/detector-ready 目录完成生成和验收，旧 v1
只作为回退保留。v2 通过逐图 QA、重复检查、split integrity、Qwen embedding 回验和 manifest
reconciliation 后，再归档或删除旧 v1。

这不表示继续使用旧图；v2 的任务选择不参考旧图好坏。保留旧目录只是避免生成途中失去可用基线。

## 一个不能忽略的数据问题

旧 caption/prompt catalog 基于去重前的 8,153 张可解码 RAISE。当前 quota 基于 decoded-RGB
去重后的 7,844 张 detector-facing Real，并重新形成了 64 个 clusters。两套 numeric cluster IDs
不可直接互换，例如旧 catalog 的 Cluster 0 主要是雕塑/建筑，而当前 detector-facing Cluster 0
是动物和乡村植被。

因此 v2 必须执行：

```text
当前 7,844 Real 的 64-cluster anchor manifest
→ 每 cluster 取 3 张 representatives，共 192 张
→ 用 Qwen3-VL-8B-Instruct 重新 caption
→ 生成当前 cluster/category 对应的 prompt catalog
→ 按 category × generator 配额构造 1,500 条任务
```

不能把旧 tasks.jsonl 的 `semantic_cluster_id` 直接套到新 category map。

## 1,500 张 category targets

| Category | Target |
|---|---:|
| Animals and plants | 136 |
| Architecture and historic sites | 412 |
| Indoor daily scenes | 36 |
| Natural landscapes | 513 |
| Night and low-light | 24 |
| Objects, food, and still life | 107 |
| Other long-tail | 10 |
| People and public activities | 77 |
| Streets and urban environments | 169 |
| Transportation and infrastructure | 16 |
| **合计** | **1,500** |

这些是 prompt/task planning targets。64-cluster 比例只用于 category 内多样性指导和生成后诊断，
不要求主池逐 cluster 与 Real 精确相等。

## 五生成器分配

| Category | FLUX | Qwen-Image | Z-Image | SD3.5 Medium | SD3.5 Large | Total |
|---|---:|---:|---:|---:|---:|---:|
| Animals and plants | 28 | 27 | 27 | 27 | 27 | 136 |
| Architecture and historic sites | 82 | 83 | 83 | 82 | 82 | 412 |
| Indoor daily scenes | 7 | 7 | 7 | 8 | 7 | 36 |
| Natural landscapes | 103 | 103 | 102 | 102 | 103 | 513 |
| Night and low-light | 5 | 4 | 5 | 5 | 5 | 24 |
| Objects, food, and still life | 21 | 22 | 22 | 21 | 21 | 107 |
| Other long-tail | 2 | 2 | 2 | 2 | 2 | 10 |
| People and public activities | 15 | 15 | 15 | 16 | 16 | 77 |
| Streets and urban environments | 34 | 34 | 34 | 34 | 33 | 169 |
| Transportation and infrastructure | 3 | 3 | 3 | 3 | 4 | 16 |
| **合计** | **300** | **300** | **300** | **300** | **300** | **1,500** |

机器可读版本：[`raise_qwen_full_regeneration_v2.json`](../../../code/semantic_alignment_pipeline/configs/raise_qwen_full_regeneration_v2.json)。

## 版本化目录

```text
run:
/data4/xzp/provenance_chain_ai_root/runs/raise_qwen3vl_full_regen_1500_v2_20260721

generated dataset:
/data4/xzp/provenance_chain_ai_root/datasets/raise_qwen3vl_full_regen_1500_v2_20260721

detector-ready:
/data4/xzp/provenance_chain_ai_root/detector_ready/raise_t2i_qwen3vl_v2_20260721
```

旧 v1 目录在 v2 验收前不得覆盖。验收完成后可以归档或删除明确的 v1 run/dataset/detector-ready
目录，但不删除完整 Real pool、原始 RAISE 或内部 lineage/audit 记录。

## 当前执行结果

2026-07-21 已完成本计划的 task-construction 阶段：

| 产物 | 结果 |
|---|---:|
| Detector-facing caption anchors | 192，64 clusters × 3 |
| Qwen3-VL-8B captions | 192 complete，0 failed |
| Literal caption 文本 | 191 unique；Cluster 60 同一体育场有 1 组重复描述，但光照/构图字段不同 |
| 完整 prompts | 192 unique |
| Prompt groups used | 192/192 |
| v2 generation tasks | 1,500 |
| Unique task/request IDs | 1,500/1,500 |
| Unique seeds | 1,500 |
| Semantic reference count | 全部为 7,844 |
| Generator 分配 | 5 × 300 |
| Category × generator cells | 全部与机器配置精确一致 |

远端任务：

```text
/data4/xzp/provenance_chain_ai_root/runs/raise_qwen3vl_full_regen_1500_v2_20260721/tasks.jsonl
```

本地归档：

```text
../artifacts/raise_qwen3vl_full_regen_1500_v2_20260721/
```

关键 SHA-256：

```text
current_captions.jsonl  08619ef80de0ce4f322d577a7b62697058dd80538b7dccec0150e1b799939852
prompts.jsonl           2c4481b95149ec233440747bbe1f5f90e0eaec2d0c9f67776de619834c390d90
prompt_routes.json      15b6676f156f7e1e9f41c485399213b7e615861d2743b75a887d97b7d204019a
tasks.jsonl             df74494f498ce4232ccfca66802d2b07006a52401609a2e78fcb4a7c978318a9
```

## 执行阶段

1. **已完成：** 将最新 category map、quota artifacts、v2 配置和代码同步到服务器。
2. **已完成：** 从当前 `raise_anchor_manifest.jsonl` 展开 192 张 detector-facing Real representatives。
3. **已完成：** 用 Qwen3-VL-8B-Instruct 生成 192 条结构化 captions，并复核 Cluster 8/21/27。
4. **已完成：** 由新 captions 构造 192 条唯一完整 prompts。
5. **已完成：** 按上表构造完整 category × generator tasks，五个 generators 各 300 张。
6. **已完成：** 用户确认跳过单独的 50 张冒烟集，直接初始化完整 1,500-task SQLite ledger。
7. **进行中：** 在 SS420H 的 GPU 1、2、9 上运行三个断点续跑 worker；失败或 QA reject 在相同 category × generator 内 retry。
8. 完成逐图 QA、decoded-RGB duplicate、perceptual/lineage split、metadata、缺图和孤儿图检查。
9. 对通过 QA 的 1,500 张 v2 重新提取 Qwen embeddings，复核实际 category distribution 和 cluster diagnostics。
10. 重跑 shortcut probes；probe 只用于诊断，不是硬退出阈值。
11. 重建 full T2I、full combined 和 matched diagnostic manifests。全部核对通过后，再归档或删除旧 v1。

## 硬验收与诊断项

硬验收：可解码、摄影渲染、无 decoded-RGB 重复、无 split leakage、无 metadata/path 泄漏、
manifest 与文件完全对应、逐图文本/人物结构/空间关系/严重风格化 QA 通过。

诊断项：cluster-only、low-complexity、Qwen linear probes，以及逐 cluster 精确比例。诊断值较高时
需要分析并记录，但不能自动删除 Real，也不能把 matched subset 变成默认训练池。

## SS420H 全量生成启动记录

2026-07-21 已直接启动完整 1,500 张 v2 生成，不再建立单独的 smoke ledger。

```text
ledger:
/data4/xzp/provenance_chain_ai_root/runs/raise_qwen3vl_full_regen_1500_v2_20260721/tasks.sqlite3

output root:
/data4/xzp/provenance_chain_ai_root/datasets/raise_qwen3vl_full_regen_1500_v2_20260721

worker logs:
/data4/xzp/provenance_chain_ai_root/runs/raise_qwen3vl_full_regen_1500_v2_20260721/logs/worker_gpu{1,2,9}.log
```

启动时 ledger 为 1,500 pending，五个生成器各 300。三个 worker 在 GPU 1、2、9 上共同领取任务，
执行顺序为 SD3.5 Large → SD3.5 Medium → FLUX.1-dev → Z-Image → Qwen-Image-2512。
首轮核验时已有 6 completed、3 running、0 failed；首个正式文件为可解码的 1024 × 768 RGB PNG，
对应 sidecar、内部 response 和 preview 均已写入。旧 v1 未改动。
