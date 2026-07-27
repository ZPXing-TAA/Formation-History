# Part 9 `multi_source_composite` 收口计划

版本：v1.0-draft  
日期：2026-07-26  
编号依据：`formation_history_computational_method_zh.md` 九类形成历史  
当前状态：3-5 个最终可见独立来源、完整 DAG 和 deterministic replay 原则已明确；topology registry、renderer 扩展和 strict 数据未建设

## 1. 目标与不可退让边界

Part 9 只表示真正的多源形成历史：

```text
3 <= K_visible <= 5 independent source roots
+ one deterministic compositing DAG
-> multi_source_composite
```

它不是难样本、无法分类样本或复杂后处理的兜底类。每个计数 source 必须：

- 有独立 root event 与 immutable hash；
- 在最终图中有非空、可审计的可见 support；
- 有逐源 mask、source type 和 DAG node；
- 不是同一 lineage 的 crop、variant、retry 或 replay。

优先级固定为：显式 local inpaint 先归 Part 6；否则只要 `K_visible >= 3` 就归 Part 9。三个真实 camera sources 也归 Part 9，不归 Part 2。

## 2. Source composition 与 topology

首版将可见 source 数限制为 3-5，按以下轴分层：

```text
K_visible: 3 / 4 / 5
source types: camera/generator composition
topology: disjoint / partial overlap / nested occlusion
base type: camera / generator
ROI and visible-area strata
blend-boundary difficulty
```

两 AI source 的双源合成不在九类首版覆盖中，不能塞入 Part 9；它应进入 excluded/compatible-policy registry。Part 9 可以包含全 camera、全 generator 或混合类型的 3-5 source 样本，但 source-type composition 必须显式分层报告。

每个 source 在最终图中的 visible support 至少占 canonical canvas 的 0.5%；低于阈值的 source 不计 `K_visible`，对应样本需重新分类或 reject。该阈值已冻结为 v1，并在 pilot 中执行可见性 QA。

## 3. 完整 DAG 合同

source graph 必须是有向无环图，节点至少包括：

- immutable camera/generator roots；
- extraction/segmentation assets；
- deterministic transformed components；
- intermediate composites；
- final lossless master；
- detector/postprocess descendants。

每条 edge 记录：

```text
operation type
input/output asset hashes
mask/alpha refs
transform matrix
z-order and occlusion
blend/shadow/color parameters
renderer/runtime version
seed and event timestamp
```

source graph 只用于构造真值、QA、split 和标签导出；测试 dataloader 只能读取最终 RGB，不得暴露 graph、mask、prompt、seed 或 source IDs。

## 4. Source partition、mixed boundary 与标签

- 为每个 root source 保存独立 hard mask 和 soft contribution alpha；
- z-order 解析后导出最终 visible source-instance map `A`；
- 每个像素必须属于一个可见 source instance，或进入显式 mixed/uncertain boundary；
- `C/G` 按 visible source type 派生，不按祖先是否曾含 camera 猜测；
- `S` 按插入/替换的语义 support 和 observation state记录；
- `B` 从相邻 source-instance ID 与 alpha transition 自动派生；
- `R_ij` 从 `A` 自动得到，可按 patch pair 采样。

被完全遮挡的 source 可以留在 DAG 审计中，但不计 `K_visible`。若 replay 后只剩两个可见 sources，必须按 Part 2/7/8 重新分类，不能保留 Part 9 标签。

## 5. Deterministic renderer 与 replay

Part 9 扩展 Part 2/7/8 的同一 renderer，不建立单独视觉风格。执行顺序、每个 intermediate hash 和最终 master hash全部记录。

replay gate：

1. 从 immutable roots 开始重放全部 DAG；
2. 每个 intermediate 的 decoded/lossless hash 与 ledger 一致；
3. final pre-encoding raster pixel mismatch=0；
4. source partition 与 alpha coverage 无洞、无未登记重叠；
5. detector-view transform 同步应用到全部 dense labels。

任何生成式 harmonization 都必须成为显式 generator node，并会改变 source 数和标签；首版 strict renderer 默认禁止，以保持 DAG 可解释和精确重放。

## 6. Pilot 与正式执行

### Stage 1：graph validator 与 fixtures

- 建 DAG、node/edge、partition 和 replay schemas；
- fixtures 覆盖 3/4/5 sources、嵌套遮挡、全遮挡、循环 graph、缺 mask 和 source overlap；
- validator 必须拒绝 cycle、同 lineage 伪多源、`K_visible < 3`、未知像素和 hash mismatch。

### Stage 2：quota-zero topology pilot

- 先做约 50 个 multi-source units；
- 至少覆盖 `K=3/4/5`、camera/generator 组成和三类 topology；
- 100% source visibility、partition、DAG、replay 和视觉 QA；
- 对 source count、type composition、mask size、z-order、renderer path 做 shortcut probes。

### Stage 3：冻结 source ownership 与 quota

- 最终 split 后预注册全部 roots、topology 与 primary/reserve units；
- 一个 source root 的所有 descendants、siblings 和复合 counterparts 同 split；
- reserve 必须保持 `K × source-type composition × topology × ROI`；
- 禁止生成后增删 source 来凑 quota，禁止 best-of。

### Stage 4：正式构造与审计

- renderer 逐 event 追加 immutable ledger；
- 机器 gate 先于视觉 QA；
- 任何 source 不可见、DAG 不可重放、partition 不完整或 taxonomy precedence 冲突直接 reject/reclassify；
- 所有 records 保持 `pending_split`。

## 7. 规模口径

沿用总体计划的 750 candidates、至少 500 strict 作为 planning target。正式 quota 在 topology pilot、source availability、六类 MVP baseline 和最终 split 后冻结；Part 9 不应成为前六类首轮实验的串行阻塞项。

## 8. 硬验收条件

- 每个 strict sample 有 3-5 个最终可见独立 roots；
- 每个 source 有 type、mask/alpha、transform、z-order 和 immutable hash；
- DAG 无环且所有 intermediate/final outputs 可精确重放；
- 每个像素可归属于 source 或 mixed boundary，unknown holes=0；
- 同 lineage 伪装多源、完全遮挡 source 计数和难样本兜底均为 0；
- taxonomy writer 按 precedence 自动判类；
- source count/type/topology/renderer 不与 split 或 label shortcut 共线；
- 构造 sidecars 在测试 dataloader 中不可访问。

## 9. 已确认决策

### P9-C1：最小可见 source 面积

**已确认：canonical canvas 的 0.5%。** 低于该值不计 `K_visible`；后续如基于人工可见性和 patch-level supervision 调整，必须升版本。

### P9-C2：source-type composition 配额

**已确认：pilot 同时覆盖全 camera、全 generator 与 camera/generator mixed；正式配额依据 source availability 和 shortcut probe 用 largest-remainder 冻结，不人为设置逐 cell 最小值。**

### P9-C3：启动时点

**已确认：现在完成 schema、fixtures 与 pilot plan；大规模 collection 等 Part 1-6 smoke baseline 证明中心机制后再启动。** 这不影响本轮把 P9 计划收口到可执行状态。
