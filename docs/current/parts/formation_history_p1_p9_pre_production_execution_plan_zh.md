# Formation History P1-P9 正式数据生产前执行总计划

版本：v1.0  
日期：2026-07-26  
Canonical taxonomy：`formation_history_computational_method_zh.md`  
状态：P1-P9 planning contract 已收口；正式 generation/compositing 尚未启动

## 1. 文档定位

本文件汇总九份 Part 级 concrete plans，作为正式数据生产前的统一执行入口。

采用 `pre-production execution plan`，而不是 `concrete plan before generation`，原因是九类并非都由生成模型生产：

- Part 1 是真实数据准入；
- Part 2、7、8、9 主要是确定性 compositing；
- Part 3、4、5、6 才包含生成或编辑模型调用。

这里的 `production` 统一指正式 quota-bearing 的数据准入、生成、编辑、合成、标注和发布收口。

本文件不替代各 Part 的详细合同；发生冲突时，以对应 Part 文档和 machine-readable registry 的最新冻结版本为准。

## 2. Canonical 九类映射

| Part | History label | 形成机制 | 关键 dense pattern |
|---:|---|---|---|
| 1 | `real` | 单 camera root | `C=1, G=0, S=0, B=0` |
| 2 | `real_splice` | 两个独立 camera roots 的确定性拼接 | 全局 `C=1/G=0`，局部 `S/B`，`A/R` 跨来源变化 |
| 3 | `text_to_image` | 无父图像的文本/噪声生成 | `G=1, C=0, S=undefined` |
| 4 | `i2i_global` | 整图生成式重采样，无有意语义变化 | `G=1, C=0, S=0` |
| 5 | `i2i_global_local_semantic` | 整图重采样，同时局部语义改变 | 全图 `G=1`，局部 `S=1` |
| 6 | `inpaint_pixel_local` | 只在显式 mask 内生成 | mask 内 `G/S=1`，mask 外 `C=1` |
| 7 | `real_background_ai_insert` | Real background + 独立 AI foreground | 背景 `C=1`，前景 `G=1` |
| 8 | `ai_background_real_insert` | AI background + 独立 Real foreground | 背景 `G=1`，前景 `C=1` |
| 9 | `multi_source_composite` | 3-5 个最终可见独立来源 | 按 source type 派生 `C/G`，多处 `B` |

## 3. 全项目冻结合同

### 3.1 Taxonomy precedence

```text
explicit local inpaint -> Part 6
K_visible >= 3 -> Part 9
K_visible = 2, camera + camera -> Part 2
K_visible = 2, camera base + generator insert -> Part 7
K_visible = 2, generator base + camera insert -> Part 8
single generator instance -> 按 source conditioning、全图重采样和 S 区分 Part 3/4/5
single camera instance, no controlled edit -> Part 1
```

两 AI source 的双源合成、copy-move、单源传统 retouch 等未覆盖历史不得塞入最相似类别，进入 exclusion/compatible-policy registry。

### 3.2 Root、lineage 与 split

- Part 1 accepted core 是 RAISE 7,822 + FiveK 5,000，共 12,822 roots；FODB/VISION 不进入当前 scope。
- FiveK 同一 `aXXXX` 的 DNG/A-E、proxy、detector view 和所有 descendants 是一个 lineage root。
- donor、receiver、source、siblings、attempts、retries、replacements 和 composite counterparts 必须形成 connected lineage component。
- 已冻结 root identity、lineage grouping algorithm、split algorithm 与 seed；不直接采用 upstream split。
- 外域评测政策确定后一次性生成最终 detector split；此前所有正式候选保持 `pending_split`。
- 正式 prompt/source ownership、primary/reserve manifests 和 quota-bearing production 必须等待最终 split。

### 3.3 Geometry 与标签

- 512 px JPEG 只作 embedding、语义审核和 anchor selection，不作 detector input。
- production/editor/annotation canvas 统一为 1024×1024 lossless master；detector canvas 为 896×896 lossless PNG，由九类共享的 pinned Lanczos 路径生成。
- `S/G/C/B` 使用独立 observation state；`undefined/unknown` 必须从 loss 中 mask 掉。
- soft alpha 或无法可靠归属的边界进入 mixed/uncertain region，不伪造硬标签。
- source graph、prompt、mask、seed 和 sidecar 只用于构造真值、QA、split 和 replay；测试输入只有最终 RGB。

### 3.4 Attempts 与 selection

- 每个冻结 unit 最多一张 accepted output 和一次 quota credit。
- 技术 retry 保持 unit、conditioning 和参数不变，只增加 `attempt_index`。
- 失败只可使用预注册、同 stratum reserve 顺序补位。
- 禁止 best-of；所有成功、失败、拒收与 replacement chain 全部保留。
- 不以全 editor 或 paired arms 全部成功作为单样本准入门槛；自然 complete-case panel 仅作配对分析。

## 4. Part 级执行总表

| Part | 已冻结内容 | 正式生产前最近任务 | 规模口径 | 当前 strict 状态 |
|---:|---|---|---|---:|
| P1 | 12,822 roots、61%/39%、1024→896 geometry、split contract | 64/64 人工语义审核、rights/accepted roots、最终 split | 保留全部 accepted roots | 未完成最终准入/split |
| P2 | 双 camera roots、deterministic renderer、replay | schema、renderer fixtures、约 50-pair pilot | 750 candidate / >=500 strict 为 planning target | 0 |
| P3 | 13 model rows、每 row 300、总计 3,900、largest-remainder | K64 人工审核、quota/prompts、现有池 reconciliation | 正式 3,900 roots | 正式 credit 0 |
| P4 | SDXL/FLUX/Qwen candidates、每 admitted editor 300 | runtime gate、16-anchor 48-cell qualification | 最多 900，按 admission 决定 | 0 |
| P5 | 四操作、paired 100 + broad 200/editor、annotation v2 | 与 P4 共用 16 anchors 的 48-cell operation gate | 每 admitted editor 300 | 0 |
| P6 | 与 P5 同源/同操作/同 ROI、source exterior identity | mask-aware runner、约 50-group matched pilot | 1,500 / >=1,000 为 planning target | 0 |
| P7 | 独立 AI foreground、deterministic composite | asset registry、Part 7/8 paired pilot | 750 / >=500 为 planning target | 0 |
| P8 | P3 T2I strict background、独立 Real foreground | background/foreground registries、paired pilot | 750 / >=500 为 planning target | 0 |
| P9 | 3-5 visible roots、完整 DAG、0.5% visible threshold | graph validator、topology fixtures/pilot | 750 / >=500 为 planning target | 0 |

## 5. 已确认决策总表

### P1

- 保留全部通过准入的 12,822 roots；不为类别平衡删 Real。
- accepted-core 和默认 generation target 使用约 61% RAISE / 39% FiveK。
- detector view 从 master 统一生成 896×896，512 proxy 不进入 detector。
- 现在冻结 root/lineage/split algorithm/seed；外域政策后生成最终 split。

### P2

- 先做约 50-pair quota-zero pilot；750/500 只作 planning target，最终 quota 后冻结。
- hard、feather、传统 color/light harmonization 均进 pilot，比例由 pilot + shortcut probe 后 largest-remainder 冻结。
- 生成式 harmonization 永久禁止进入 Part 2 strict。

### P3

- 使用人工审核后 K64 上约 61% RAISE / 39% FiveK 的经验分布。
- 不设置逐 model-row rare semantic minimum；取整为 0 的 stratum 允许不生成。
- 13 rows × 300 = 3,900；独立 root-generation units；无 best-of。

### P4

- 精确使用 16 个 quota=0 anchors；当前三 editor 对应 48 cells。
- roster 为 SDXL、FLUX.1 Kontext-dev、Qwen-Image-Edit-2511；GPT 不上传 source，Z-Image 本轮排除。
- runtime/preflight 后先交 qualification report，再启动正式生成。

### P5

- 每 admitted editor 300：paired core 100、broad pool 200；四操作各 75。
- SDXL gate 失败不转移其 300，也不降低 gate。
- P4/P5 共用 16 anchors，分别运行 48 + 48 qualification cells。
- annotation v2 冻结为 operation gate、primary `S`、100% second review、borderline + random 10% blind mask、adjudication。
- annotation 固定在 1024×1024 production canvas；ROI 为 0.5%-3% / 3%-10% / 10%-25%；containment tolerance 18 px。
- 保存 polygon/RLE JSON + PNG u8；ambiguity 进入 observation/uncertainty mask；`B` 自动生成 3 px band。

### P6

- 开发池先使用两个本地可执行 inpainting families，至少保留一个 family 做外域 holdout；精确名单由 runtime + 四操作 gate 决定。
- 首版 matched core 只用 P5 的 add/remove/replace/attribute 四操作。
- 背景修补保留 diagnostic-only，不进入首版正式操作配额。
- mask 外 source pixels 在统一 transform 前必须逐像素一致。

### P7

- AI foreground 从 P3 已注册 T2I families 中选择，并保留 generator holdout；不使用匿名生成器。
- strict 中禁止生成式 harmonization。
- AI foreground 必须是 background 之外预先存在的独立 source node。

### P8

- strict 主池先用 P3 T2I backgrounds；P4 I2I backgrounds 单列 diagnostic。
- Part 7/8 complete-case 不作单臂准入门槛；自然共同通过的 pairs 另建分析 panel。
- Real foreground 必须保留独立 Part 1 camera lineage。

### P9

- 每个计数 source 的最终可见 support 至少占 canonical canvas 0.5%。
- pilot 覆盖全 camera、全 generator 和 mixed source compositions；正式配额使用 largest-remainder，不设置逐 cell minimum。
- 现在完成 schema、fixtures 和 pilot plan；大规模 collection 等 Part 1-6 smoke baseline 后启动。
- Part 9 绝不作为难样本兜底。

## 6. 正式生产前执行顺序

### Phase A：当前可继续的 pre-split 工作

1. 完成 P1 的 64/64 人工 semantic review、rights snapshot 和 accepted-root audit。
2. 完成 P2/P7/P8 共用 deterministic renderer、mask/alpha/transform/replay fixtures。
3. 完成 P4/P5 本地 runtime gates、conditioning packets 和 quota-zero joint qualification。
4. 完成 P6 mask-aware runner、source-exterior identity validator 和 matched fixtures。
5. 完成 P9 DAG/partition validator 与 3-5 source topology fixtures。
6. 所有 pilot 只使用与正式 roots 隔离的 quota-zero assets，不提前产生正式 quota credit。

### Phase B：外域政策与最终 split

1. 冻结 camera/dataset、generator/editor、operation 和 postprocess holdout policy。
2. 使用已冻结 split algorithm/seed，一次性生成九类 detector split manifest。
3. 验证所有 connected lineage components 不跨 split。
4. 冻结正式 prompt/source ownership、primary/reserve manifests 和 hashes。

### Phase C：六类核心 smoke benchmark

1. 收口 P1/P3 正式 adapters 与 constant masks。
2. 构建 P2 deterministic strict fixtures。
3. 构建约 50 个 P1/P4/P5/P6 matched families。
4. 立即运行 direct multi-head、forensic-only、semantic-only 和 shortcut baselines。
5. 只有 `S/G` 分离、P5/P6 paired difference 和 held-out transfer 可辩护时，扩到六类正式规模。

### Phase D：复合来源扩展

1. 同步生产 Part 7/8 paired source-role-swap panels。
2. 运行 renderer、alpha、source-family 和 extraction-tool shortcut audits。
3. 在六类核心 baseline 通过后启动 P9 正式 collection。
4. 最后统一生成 nuisance variants 与外域 evaluation manifests。

## 7. 正式 generation/compositing Go/No-Go

任何 quota-bearing batch 开始前必须同时满足：

- canonical Part number/history label 无冲突；
- source rights、release tier 和 immutable hashes 已冻结；
- 最终 detector split 与 lineage component audit 已通过；
- model/editor/renderer revision、runtime、recipe 与 seed policy 已冻结；
- primary/reserve unit manifests 已冻结并 hash；
- mask/alpha/transform/z-order/replay schema 与 validators 已通过 fixtures；
- no-best-of、retry、replacement 和 immutable attempt ledger 可执行；
- QA rubric、review/adjudication 和 observation-mask policy 可执行；
- detector-view transform 可同步应用到所有 dense labels；
- 测试 dataloader 无法访问任何构造 sidecar。

任一项未满足时只允许 quota-zero pilot，不允许把输出追认为正式 quota。

## 8. 当前硬阻塞与非阻塞派生项

当前唯一仍会阻塞最终 split 和正式 production 的项目级政策是：

```text
外域评测/holdout policy 尚未最终冻结
```

以下不再是用户层面的开放原则问题，而是由 pilot 结果确定的派生参数：

- P2 blend strata 的最终整数比例；
- P6 精确 inpainting model IDs/revisions；
- P7 精确 AI foreground model rows；
- P2/P6/P7/P8/P9 最终整数 quotas；
- P9 source-type/topology 的最终 largest-remainder 配额。

这些派生参数必须形成带版本的 registry 和 audit，不能在正式生产中临时调节。

## 9. Part 级详细文档

- [Part 1 Real](Part1_real_concrete_plan_zh.md)
- [Part 2 Real Splice](Part2_real_splice_concrete_plan_zh.md)
- [Part 3 Text-to-Image](Part3_text_to_image_concrete_plan_zh.md)
- [Part 4 Global I2I](Part4_i2i_global_concrete_plan_zh.md)
- [Part 5 Global I2I Local Semantic](Part5_i2i_global_local_semantic_concrete_plan_zh.md)
- [Part 6 Pixel-local Inpaint](Part6_inpaint_pixel_local_concrete_plan_zh.md)
- [Part 7 Real Background + AI Insert](Part7_real_background_ai_insert_concrete_plan_zh.md)
- [Part 8 AI Background + Real Insert](Part8_ai_background_real_insert_concrete_plan_zh.md)
- [Part 9 Multi-source Composite](Part9_multi_source_composite_concrete_plan_zh.md)
