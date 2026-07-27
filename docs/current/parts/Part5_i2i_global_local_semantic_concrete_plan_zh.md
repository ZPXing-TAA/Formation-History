# Part 5 `i2i_global_local_semantic` 收口计划

版本：v1.0-draft  
日期：2026-07-26  
编号依据：`formation_history_computational_method_zh.md` 九类形成历史  
当前状态：形成边界、四类原子操作、双池结构、SDXL 条件准入、attribute 白名单、initial quota 和 mask annotation v2 合同已冻结；Z-Image quota=0 capability gate 已完成并在本轮排除；SDXL/Qwen snapshots 已部署校验，FLUX gated access 待批准；三 editor 最终准入、annotation 工具/pilot、recipes 和真实生成待完成

## 1. 目标与形成边界

Part 5 从 accepted Part 1 Real source 出发，在一次全图生成式编辑中只指示一个局部语义改变；输出整幅 raster 均被模型重采样：

```text
Real source
  + fixed content-preservation instruction
  + one atomic local semantic clause
  -> one-call global generative edit
  -> i2i_global_local_semantic output
```

accepted 样本的过程真值：

```text
H = i2i_global_local_semantic
G = 1 over full image（editor qualification 后）
C = 0 over full image（当前 MVP policy）
S = 1 only on human-verified local semantic support
B = fixed-radius band derived from accepted S
```

`S` 是语义改变 support，不是 RGB difference mask。

Canonical 编号为 Part 5。现有 `part5` plan/config 与该编号一致；`history_label=i2i_global_local_semantic` 不变。

## 2. 已冻结的 workflow contract

- 输入只能是 accepted Part 1 Real root，不能把 Part 4 output 当 Part 5 input；
- 一张 strict sample 只允许一次 global generative edit call；
- 一次只分配一个 operation、一个 target semantic unit、一个有界 pre-edit target envelope；
- 禁止 mask/inpainting；
- 禁止 crop-edit-paste；
- 禁止从源图恢复背景或局部 overlay；
- 禁止第二次全局生成；
- 必须返回独立、完整 raster；
- operation eligibility 必须在 editor/operation assignment 前预注册。

## 3. 已冻结的四类原子操作

| Operation | Strict 定义 | Accepted `S` |
|---|---|---|
| `entity_add` | 在预注册位置增加一个实体 | 新实体及必要的局部语义效应 |
| `entity_remove` | 删除一个已存在实体 | 原实体 footprint 与语义性填充区 |
| `entity_replace` | 一个实体替换为一个新实体 | 旧/新实体语义 support 的并集 |
| `attribute_modify` | 同一实体只改变一个白名单属性 | 单一属性实际改变的 verified support |

每个 admitted editor 内四类操作近似 25% 平衡，余数按 largest-remainder 分配。失败补位必须保持 `source dataset × semantic stratum × operation`，不得把失败 operation 改成更容易的另一类。

### 3.1 已批准的 `attribute_modify` v1 白名单

只包括：

- 非身份性的物体颜色；
- 可见材质；
- 简单可见状态，如开/关、打开/关闭。

暂不包括：

- 人物或主体身份；
- 文字内容；
- 动作；
- 空间关系；
- 对象类别、数量或位置变化。

后四类变化如需纳入，必须升级 whitelist 版本，不能静默解释为 attribute change。

## 4. Pre-edit ROI 与 post-edit `S`

- pre-edit `target_roi` 是计划 envelope，生成前冻结；
- post-edit `S` 由人工根据实际语义改变核验；
- `target_roi` 与 `S` 分开保存，不能用 nominal ROI 冒充真实变化；
- `S` 可以有多个 connected components，例如遮挡、反射或必要阴影；
- 所有 components 必须落在预注册 envelope 与冻结容差内；
- target 外出现额外语义漂移时，strict reject；不得事后改 operation label。

### 4.1 已冻结的 mask 工作流状态

标注 UI 能力、annotator protocol、复核/adjudication、envelope tolerance 与导出合同均已确认，以下 annotation v2 是正式 pilot 合同；任何改变必须升版本。

### 4.2 Annotation v2（已确认）

只人工标注 Part 5 的 post-edit `S`：

- Part 1：`S=0/G=0/C=1/B=0`，程序生成常量图；
- Part 3：`S=undefined/G=1/C=0/B=0`，程序生成常量图和 observation mask；
- Part 4：内容保持 QA 通过后 `S=0/G=1/C=0/B=0`，程序生成常量图；
- Part 5：`G=1/C=0` 由 process policy 生成，`S` 人工标注，`B` 从最终 `S` 自动派生。

标注坐标固定在 1024×1024 lossless production canvas；896×896 detector view 及其 dense targets 由同一 pinned transform 派生：

1. 生成前，operation planner 在 source 上画 `pre_edit_target_envelope`，允许多 polygon；建议 envelope 面积分层为 `0.5%-3% / 3%-10% / 10%-25%`。
2. 输出后先做 operation gate。未完成指定操作或 target 外有明显语义漂移的 candidate 直接 reject，不进入画 mask 阶段。
3. 主标注员在 source/output 同步缩放、闪烁切换的 pair view 中画 post-edit `S`；初画时隐藏 pre-edit envelope，避免直接照抄 nominal ROI。
4. 允许 SAM-style point/box segmentation 只作为轮廓草稿；最终边界必须由人修改并签名，自动草稿不能直接成为真值。
5. operation-specific 规则：add 标新增实体及必要局部效应；remove 标原 footprint 与语义填充区；replace 标旧/新 support 并集；attribute 标实际发生属性变化的表面/部件。
6. 初画完成后显示 pre-edit envelope，自动检查全部 `S` 是否位于 `dilate(envelope, 18 px)` 内。该容差定义在 1024 production 坐标中，约等于 transform 后的 16 detector pixels。超界不允许事后扩大 envelope；进入 reject 或 adjudication。
7. 每张 accepted candidate 均由第二人做 100% overlay review；所有 borderline 加随机 10% 样本再做一次 blind independent mask。
8. disagreement 由 adjudicator 形成最终 binary `S`；无法可靠定界的像素在 `S.observation_mask_asset_id` 指向的 mask 中置 0，并在 `uncertain_region` 置 1，不强迫二值归属。
9. 保存可编辑 annotation JSON（polygon/RLE）、最终 `PNG u8` mask、annotator/reviewer/adjudicator IDs、工具版本、source/output hashes、时间戳和 revision history。
10. `S` 先随 pinned transform 映射到 896 canvas；`B` 按 `fa_qwen_dense_v2` 的 `r=1` 规则由最终 hard `S` 自动生成 3 px band。真实 soft-alpha/feather support 单独写入 `transition_band`；人工不得绘制 `B`。

标注工具必须支持 side-by-side pair、同步 zoom/pan、blink、polygon/brush、SAM-assisted draft、隐藏/显示 envelope、review/adjudication 和版本化导出。当前仓库尚无这个 UI，需在 pilot 前实现并用 synthetic fixtures 验证坐标与导出。

## 5. Editor candidates 与准入

| Editor | Part 5 状态 |
|---|---|
| FLUX.1 Kontext-dev | strict admission candidate |
| Qwen-Image-Edit-2511 | strict admission candidate |
| SDXL img2img | mandatory pilot candidate；四类 gate 全过后才条件进入 strict pool |
| Z-Image | `Tongyi-MAI/Z-Image@04cc4abb7c5069926f75c9bfde9ef43d49423021` 已真实运行；本轮 capability gate failed，不参加 operation pilot |
| GPT-image-2 edit | deferred；current scope 不使用、不上传 source |

SDXL 的规则已由用户批准：必须参加 pilot，但不预先保证正式配额；不能借助 mask、ControlNet、crop-paste 或 source overlay 过 gate。

Part 4 与 Part 5 的 editor admission 独立。某 editor 能做内容保持的 Part 4，不代表它能可靠完成 Part 5 四类局部语义操作。

Z-Image 的 `ZImageImg2ImgPipeline` 确实读取 source、执行全图去噪并返回独立 raster，但没有通过 atomic locality gate：`strength=0.35/0.20` 能执行叶色/铁塔颜色改变，却同时重画目标外树林、人物、道路和构图；`strength=0.10` 降低漂移后不再执行“铁塔变红”。因此本轮不进入四操作 pilot，不启用 fallback 第四 editor。证据保存在 `data/runs/i2i_global/zimage_capability_gate_v1_20260726/`。

### 5.1 Reserve editor candidates

以下候选只用于未来设备/API 路线切换，不进入当前 96-cell joint pilot：

| Priority | Candidate | Part 5 suitability | Required gate |
|---:|---|---|---|
| 1 | `FLUX.2-klein-4B@e7b7dc27f91deacad38e78976d1f2b499d76a294` | 官方单/多参考 editing pipeline、Apache-2.0、约 13GB VRAM；最适合先测 atomic locality | 当前 A6000 上运行四操作各 4 个 quota=0 cells |
| 2 | `FLUX.2-dev@26afe3a78bb242c0a8bb181dcc8937bb16e5c66c` | 32B 高质量 single/multi-reference editor，适合更好设备 | gated/license/multi-GPU runtime 后执行完整 joint gate |
| 3 | `Step1X-Edit-v1p2@ca85b97fd19f2235dc0d6fd3633d1319f169e149` | edit-specific reasoning model，报告 add/remove/local edit 能力较强 | 冻结 custom Diffusers fork；strict collection 关闭 thinking/reflection/RegionE，确保一次调用、无内部 best-of |
| 4 | BFL API pinned `flux-2-pro` | 官方 API 接收 `input_image`，支持最多 8 reference images、最高 4MP；可在本地能力不足时调用 | 先批准 source upload，并冻结 provider terms、retention、model slug、返回 metadata 与成本预算 |

Part 5 不因模型卡或 benchmark 直接准入。每个 activated reserve 仍须在同一批 16 anchors 上完成四操作各 4 个 cells，证明 target 外语义保持、一次 full-raster edit、无 mask/crop-paste/overlay、无内部或外部 best-of。API seed 不可证明可重放时，只能标 `matched_sibling_unlocked_randomness`。

完整 reserve registry：

```text
code/i2i_global_workflow/registries/reserve_editor_candidates_v1.json
```

## 6. `paired_core` 与 `broad_pool`

两个正式 panel 互不重叠。

### 6.1 `paired_core`

每个 Part 5 sample 有一个 Part 4 `i2i_global` sibling，精确匹配：

- 原始 Real source；
- editor revision；
- canonical base recipe 与 hyperparameters；
- geometry 与 postprocess；
- seed/noise（editor 可控时）。

唯一设计差异是 Part 5 增加一个 atomic semantic clause。任何随机性不可锁定的 local workflow 标 `matched_sibling_unlocked_randomness`，只能称 matched controlled contrast，不能声称严格 counterfactual。

### 6.2 `broad_pool`

用于扩大 camera/semantic/operation coverage，可以没有 Part 4 sibling，但必须保留原始 Real source、pre-edit ROI、editor revision、base recipe、semantic clause 和 verified `S`。

不要求所有 Part 5 样本配对，也不要求全 editor complete-case。已有完全匹配的 Part 4 control 直接复用，不重复生成。

## 7. 已冻结的 initial quota

每个通过 Part 5 gate 的 editor 采集 300 accepted independent units：

| Panel | 每 admitted editor | 每 operation |
|---|---:|---:|
| `paired_core` | 100 | 25 |
| `broad_pool` | 200 | 50 |
| **合计** | **300** | **75** |

总量由实际通过 Part 5 gate 的 local editors 决定：

```text
N_total = 300 × N_part5_admitted_editors
N_paired_core = 100 × N_part5_admitted_editors
N_broad_pool = 200 × N_part5_admitted_editors
```

FLUX/Qwen/SDXL 都通过时为 900。若 SDXL 未通过，保留全部 pilot/failure evidence，不转移其 300，也不降低 gate，strict total 为 600。Z-Image 当前没有 conditional tranche。

每个 formal Part 5 anchor/editor/operation unit 最多一张 accepted image。同 root 的 attempts、replays 和额外候选 credit 合计不超过 1。

## 8. Joint Part 4/5 qualification pilot

已确认复用 Part 4 的 16 个 quota 外 pilot anchors，但分别执行两个任务集合：

```text
Part 4: 16 × 3 candidate editors = 48 cells
Part 5: 16 × 3 candidate editors = 48 cells
joint total = 96 cells for FLUX/Qwen/SDXL
quota credit = 0
```

Part 5 的 16 anchors 在每个 editor 内按四类 operation 各 4 个。联合 pilot 冻结：

- 独立完整 raster 与全图重采样证据；
- 四类 operation fulfillment；
- target 外语义保持；
- local `S` 可核验性；
- canonical base recipe 和四类 operation templates；
- retry limit、failure taxonomy、QA rubric；
- per-editor Part 4 admission 与 Part 5 admission。

禁止对多个成功候选做 best-of。第一个通过结果才可进入相应 candidate；所有失败与额外尝试保留。

## 9. Formal execution plan

### Stage 0：同步 machine contract 编号

当前 `data/configs/i2i_global_local_semantic_coverage_v1.json` 的 `part5` plan/schema ID 与 canonical 编号一致，但仍把已批准的 SDXL 条件准入和 attribute whitelist 标为 pending。正式执行前必须：

- 将 canonical research part number 记录为 5；
- 将 source scope 从旧配置的 RAISE/FiveK/FODB/VISION 改为本轮已确认的 RAISE+FiveK only；
- 将 editor scope 改为 local-only 三 editor：SDXL、FLUX、Qwen；GPT deferred，Z-Image current-round excluded；
- 把两项已批准决策写入 machine config；
- 写入已批准的 annotation/review/adjudication、containment tolerance 与 observation-mask 字段合同；
- 更新 open decisions 与 formal generation gates；
- 重新运行 JSON/schema/validator tests。

### Stage 1：冻结 source eligibility

- 从 Part 1 accepted roots 建立四类 operation eligibility；
- `entity_remove/replace/attribute_modify` 必须先有可验证 target entity；
- `entity_add` 必须先有合理 placement envelope；
- paired-core source 必须存在可精确匹配的 Part 4 control cell；
- matched-family source 必须为 Part 6 预注册完全相同的 operation 与 ROI；
- 最终 detector split 冻结后才分配正式 prompt ownership，并 hash primary/reserve assignment manifests。

### Stage 2：运行 joint pilot 并冻结 admission

- 三个 local candidates 的 snapshots/runtime preflight 通过；
- 执行当前 roster 对应的 96 个联合 cells；
- 每 editor 分别给出 Part 4/Part 5 admission report；
- 只有四类 operation gate 全过的 editor 才获得 Part 5 quota。

### Stage 3：正式生成与 reserve completion

- 每个 unit 使用冻结 base recipe + 一个 atomic clause；
- 第一个通过结果进入 quota；
- 技术 retry 保持 unit/operation 不变；
- replacement 使用同 dataset × semantic stratum × operation 的预注册 reserve；
- 保留全部 attempts、failures 和 replacement chain。

### Stage 4：100% 人工 QA 与 dense labels

逐 candidate 核验：

- operation 是否完成；
- target entity/instance 是否正确；
- target 外内容是否保持；
- 是否存在额外语义漂移；
- pre-edit ROI 与 accepted `S` 是否合理；
- full-raster regeneration evidence 是否满足 editor gate；
- paired core 的 control reference 是否真实存在且匹配。

为 accepted sample 生成 `S/G/C/B`、source graph、event ledger、uncertainty map 与 detector-view synchronized transforms。

### Stage 5：panel reconciliation 与 pending split

- `paired_core` 做 release-manifest pair reconciliation；
- `broad_pool` 禁止填写 paired fields；
- source、Part 4 sibling、Part 5 output、Part 6 counterpart、retry/replacement 全部属于同一 connected lineage component；
- 全部保持 `pending_split`，等待九类联合 detector split。

## 10. 硬验收条件

- 每 accepted sample 只有一个 atomic operation 与一个 target semantic unit；
- 无 mask/inpaint/crop-paste/overlay/二次生成；
- editor 通过独立 Part 5 qualification；
- 每 admitted editor 300 accepted units；四操作各 75；
- paired/broad 配额符合冻结 manifest；
- operation failures 不被改标，no best-of；
- candidates 100% 人工 QA；
- accepted `S` 为实际语义 support，且位于 envelope 容差内；
- paired-core exact match axes 全部通过；
- manifest/file/hash/lineage mismatch 为 0；
- 所有记录保持 `pending_split`。

## 11. 已确认决策

### P5-C1：initial quota 与双池比例

**已确认：每 admitted editor 300，其中 paired_core 100、broad_pool 200；四操作分别为 25+50=75。** 总量为 `300 × N_part5_admitted_editors`。

### P5-C2：SDXL gate 失败后的数量处理

**已确认：SDXL 未通过四类 gate 时不转移其 300，也不降低 gate。** local-only roster 下实际总量由其余 admitted editors 决定。

### P5-C3：是否共用 16-anchor joint pilot

**已确认：Part 4/5 共用同一批 16 个 quota 外 anchors，但分别执行 content-preserving 与 atomic-edit cells。** 实际 task count 随 local candidate roster 变化。

### P5-C4：Z-Image current-round disposition

**已确认：Z-Image 在 `ss420h` 上技术可运行，但未通过 atomic locality capability gate，本轮从 Part 5 executable roster 排除。** 当前 joint pilot 精确使用 SDXL、FLUX、Qwen 三个 candidates；Z diagnostic outputs 永久保持 quota credit=0。

### P5-M1：annotation v2 人工流程

**已确认：采用“operation gate → primary `S` annotation → 100% second-person review → borderline + random 10% blind second mask → adjudication”的流程，并允许 SAM-style 工具只生成可编辑轮廓草稿。**

### P5-M2：坐标、envelope 与导出

**已确认：在 1024×1024 lossless production canvas 上标注；pre-edit envelope 面积分层为 0.5%-3% / 3%-10% / 10%-25%；冻结 18 px containment tolerance；保存 polygon/RLE JSON + PNG u8；歧义边界进入 observation/uncertainty mask；`S` 变换到 896 detector canvas 后按 `r=1` 自动生成 3 px `B` band。**

不再询问已批准事项：四类操作、attribute v1 白名单、SDXL 条件准入、`paired_core + broad_pool`、每 admitted editor 300、无全量配对、无 complete-case、无 best-of、全部 pending split。
