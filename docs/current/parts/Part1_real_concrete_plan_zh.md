# Part 1 `real` 收口计划

版本：v1.0-draft  
日期：2026-07-26  
编号依据：`formation_history_computational_method_zh.md` 九类形成历史  
当前状态：语义基座已完成；accepted-core、detector geometry 与 split contract 已确认；rights/最终准入和外域政策确定后的 detector split manifest 待执行

## 1. 本 Part 的目标

建设相机形成的真实图像根节点，作为：

1. `history_label=real` 的正式候选池；
2. Part 2 `real_splice` 以及 Part 7/8/9 的 camera source roots；
3. Part 3 `text_to_image` 的语义目标分布与 prompt 配额参考；
4. Part 4 `i2i_global` 的共享 Real anchors；
5. Part 5 `i2i_global_local_semantic` 与 Part 6 `inpaint_pixel_local` 的 matched operation-eligible anchors；
6. 后续所有含真实来源 Part 的 lineage 根。

本轮严格范围只有：

- RAISE：7,822 个独立 lineage roots；
- MIT-Adobe FiveK：5,000 个独立 lineage roots；
- 合计：12,822 个独立 lineage roots。

FODB 和 VISION 不进入本轮 Part 1、语义配额或 Part 4/5/6 anchor scope。已有 FODB 注册表或历史产物只保留审计，不计入当前数量；VISION 后续若重新纳入，必须作为单独 scope/split 变更。

## 2. 已冻结的定义与约束

### 2.1 计数单位

- RAISE：一个通过去重和来源核验的相机图像根计一个 lineage unit。
- FiveK：同一个 `aXXXX` 是一个 lineage root；DNG 与 A-E 五个 TIFF 版本是同源派生，不得当成六个独立样本。
- 任何 crop、resize、JPEG proxy、色彩版本或后续编辑都不增加 root 计数。

### 2.2 Lineage 与 split

- 同一 root 及其所有派生图必须属于同一个 connected split component。
- FiveK 的 DNG、A-E TIFF、语义 proxy、detector view 和所有下游 children 必须一起移动。
- 当前冻结 root identity、lineage group、split algorithm 与 seed；已有 upstream split 只保留为审计 metadata，不作为最终算法输入。
- 在外域测试策略确定前不生成最终 detector split；Part 2-9 新产物统一保持 `pending_split`。

### 2.3 语义代理与 detector 输入

- 512 px JPEG proxy 只用于 embedding、聚类、人工语义审核和 anchor 选择。
- 512 px proxy 不得直接成为 detector input，也不得被上采样成 detector view。
- detector view 必须从高分辨率 source-preserving master 确定性重渲染。

## 3. 已完成产物

`ss420h` canonical root：

```text
/data0/xzp/dataset/formation-history-derived/semantic-jpeg-proxy-v2/finalization-v1-20260725
```

| 产物 | 状态 | SHA256 |
|---|---|---|
| 正式语义输入 manifest | 已完成，12,822 rows | `1298832a49cb9d493aa9d4aba62f151cded99eed80df12ad932fdc1428a335fb` |
| embedding store | 已完成 | `f37aec42782693ff96daabe7724dbcfe552decbf60e04c61e0a1190be8d470bd` |
| K=64 semantic prototypes | 已完成 | `73e7f85234dd40faea46be95b9750e55c530a236d55eedb2255a7983929efcc6` |
| semantic assignments | 已完成，12,822 rows | `deac4077f464ea7aace51cab5857d1f58397b7a9b47b8b5b7fae33d6d78d10c2` |
| lineage manifest | 已完成 | `29a245769cfda2023de7a07cace6ad2c3504c39c8131752e799867a65bcc55da` |
| post-embedding audit | 已完成 | `9b390c5beef000969f6b78fe889d495197e8832c5f6c33027c9885c64cb27c45` |

64 个 machine cluster summaries 也已生成：

```text
semantic-review/raise-fivek-all-k64-v1-candidate/machine_cluster_summaries.jsonl
SHA256 42457ca22b4414f7919378dca3be17a3a5043eb21fa6b65d5d9c9a029c827daa
```

其当前状态是 `complete_machine_draft_needs_human_review`，不能直接授权 prompt 或 quota。审核包覆盖 64 clusters、381 review anchors，其中 27 个 multimodal clusters、37 个 focused clusters；当前 `generation_prompt_eligible=false`、`quota_or_generation_authorized=false`。

## 4. Concrete execution plan

### Stage 1：64 个语义中心人工收口

逐 cluster 审核 381 个 anchors，记录：

- cluster 是否语义一致；
- 主语义标签、次语义标签和歧义类型；
- 是否需要拆分、合并或只保留为诊断 cluster；
- 可生成性、对 Part 3 prompt 的适配性；
- 对 Part 4 “保持内容不变”和 Part 5/6 matched 原子局部操作条件包的适配性；
- 稀有但必须覆盖的 strata。

输出：

```text
human_cluster_review_v1.jsonl
semantic_prototype_registry_v1.json
cluster_merge_split_map_v1.json
```

只有 64/64 审核完成并签名后，才把语义注册表状态改成 `human_approved_for_quota_design`。

### Stage 2：冻结正式 Real core manifest

对 12,822 roots 执行最终准入：

- 来源和使用权快照；
- master 可读性与 hash 对齐；
- decoded-pixel duplicate / near-duplicate group 审计；
- FiveK `aXXXX` 聚合核验；
- root、proxy、embedding、cluster assignment 一一对应；
- 数据集、相机和语义 strata 统计。

输出：

```text
part1_real_accepted_roots_v1.jsonl
part1_real_exclusions_v1.jsonl
part1_real_acceptance_audit_v1.json
```

### Stage 3：冻结跨 Part accepted-core 语义目标

以人工确认后的 semantic registry 为 taxonomy，生成：

- Part 1 训练抽样分布；
- Part 3 每个 model row 的整数 quota 输入；
- Part 4 primary/reserve 和 Part 5/6 operation-eligible anchors 的 strata 分布；
- support-matched diagnostic manifests。

accepted-core 与默认 generation target 固定采用 RAISE/FiveK 约 61%/39% 的经验混合。训练期 source exposure 可以由 sampler 独立重平衡；50%/50% equal-source 只作为有版本的训练/诊断替代，不重定义 accepted-core 或默认 generation target。

### Stage 4：生成 detector view

- 从高分辨率 master 开始，不经过 512 px proxy；
- 所有 Part 使用同一 geometry、编码、色彩与 metadata-removal contract；
- 记录完整 transform，dense labels 使用同一 transform；
- 检查 dataset/history label 是否能被尺寸、边框、编码或路径直接识别。

输出：

```text
part1_detector_view_manifest_v1.jsonl
part1_detector_view_transform_registry_v1.json
part1_detector_view_shortcut_audit_v1.json
```

### Stage 5：冻结 split 合同与最终 manifest

现在先冻结：

- root identity；
- connected lineage groups；
- split algorithm 及其版本；
- split seed。

不直接采用 upstream split，也不在当前阶段生成正式 detector split。外域评测政策确定后，使用已冻结 algorithm/seed 一次性生成最终 manifest。要求：

- root 和所有 descendants 不跨 split；
- FiveK 同一 `aXXXX` 全部同 split；
- Part 2-9 的 donor、receiver、source、所有 children、paired siblings、attempt 和 reserve replacement 不跨 split；
- 最终输出 split hash，不允许运行中改写。

正式 prompt ownership、primary/reserve generation manifests 和批量 generation 必须等待最终 detector split 冻结。split 前只允许 quota=0、与正式 roots 隔离的 qualification pilot。

## 5. 硬验收条件

- 12,822 条 manifest 与文件/hash 一致，或每条 exclusion 有明确原因；
- RAISE 7,822 + FiveK 5,000 的独立 root 计数可重放；
- FiveK 不存在 A-E 变体被当作独立 root；
- 64/64 machine summaries 完成人工审核；
- proxy、master、detector view 的角色无混用；
- rights/release tier 已记录；
- lineage connected components 不跨最终 split；
- detector view 的格式、几何、编码和 metadata 不与 history label 共线。

## 6. 本 Part 已确认决策

### P1-C1：正式 Real core 是否保留全部 12,822 roots

**已确认：保留全部 12,822 个通过准入的 RAISE+FiveK roots。** 不为了与生成类数量相等而删 Real；训练平衡通过 sampler/weight 实现。较小 detector-facing subset 只能是训练视图，不能替代完整 accepted Real core。

### P1-C2：RAISE/FiveK 的训练采样与跨 Part 目标分布

**已确认：accepted-core 与默认 generation target 采用经验 RAISE/FiveK 约 61%/39%。** 训练期 source exposure 可通过 sampler 独立重平衡。50%/50% equal-source 保留为有版本的训练和 diagnostic alternative，不重定义 accepted-core 分布。

### P1-C3：detector view geometry

**已确认：512 px 只作语义代理；所有 Part 的 detector view 从 master 统一生成 896×896。** 裁剪/缩放规则和 dense-label transform 同步固定，不从 512 proxy 上采样。

### P1-C4：最终 split 何时冻结

**已确认：现在冻结 root identity、lineage groups、split algorithm 和 seed；不直接采用 upstream split。** 外域评测政策确定后，一次性生成最终 detector split。正式 prompt ownership 与批量 generation 必须等待最终 split 冻结。
