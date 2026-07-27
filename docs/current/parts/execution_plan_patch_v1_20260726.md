# P1-P9 执行总计划 patch v1

版本：v1.0
日期：2026-07-26
针对：`formation_history_p1_p9_pre_production_execution_plan_zh.md` v1.0
状态：待批准后合入主计划并升版本至 v1.1

本 patch 落实五项审查结论。三份 machine-readable contract 已写入：

- `data/schemas/holdout_policy_v1.json`（policy ID `fh_holdout_v1`）
- `data/schemas/canonical_geometry_encoding_v1.json`（policy ID `fh_geometry_encoding_v1`）
- `data/schemas/dense_label_contract_v2.json`（policy ID `fa_qwen_dense_v2`）

本文件只包含对主计划正文的改动，以及无法表达为 JSON 的 anchor 结构重排。

## Patch 1：§3.2 增加 holdout policy 引用

在「Root、lineage 与 split」小节末尾追加：

> 外域 holdout policy 已冻结为 `fh_holdout_v1`。其核心原则是 **不重开任何已冻结的 quota、roster 或已确认决定**：held-out 实体绝不以任何别名进入 train/validation，只用于产出 `transfer_gap`。但「如何实现这个排除」按轴不同，共三种机制，不能用一句话概括：
>
> - `external_eval_only_tranche`：在冻结 quota 之外新增生产/引入，`quota_credit=0`，采集 quota 与训练池均不变，代价是额外样本。用于 editor / camera / operation 轴。
> - `split_assignment_inside_frozen_quota`：实体本已在冻结 quota 内，holdout 通过 one-shot final split 的归属分配实现，`quota_credit` 保持 1，采集 quota 不变但**训练池真实减少**。仅用于 generator 轴。
> - `attribute_level_stratification`：不重新分配任何图像，只按属性分层报告。仅用于 postprocess 轴。
>
> 因此 roster freeze 与 source scope freeze 均无需改动，Phase B 可以直接生成最终 split。

五个轴的结论（详见 JSON）：

| 轴 | 机制 | held-out 实体 | 额外样本 | quota_credit | 训练池变动 |
|---|---|---|---:|---|---|
| generator_family | split_assignment_inside_frozen_quota | StyleGAN-XL、Z-Image-Turbo、DALL-E 3 | 0 | 1 | **−900**（P3 3,900 采集 → 3,000 训练侧） |
| editor_family | external_eval_only_tranche | FLUX.2-klein-4B | 200 | 0 | 0 |
| camera_dataset | external_eval_only_tranche | FODB 或 VISION（**待选，未冻结**）400 张 + OOD P2 100 | 500 | 0 | 0 |
| operation_family | external_eval_only_tranche | 背景修补、attribute v2 候选 | 300 | 0 | 0 |
| postprocess_family | attribute_level_stratification | WebP、screenshot、double-JPEG、平台重编码 | 0 | n/a | 0 |

合计额外 1,000 样本，**冻结采集 quota 变动为 0**；训练与验证池合计 **−900**（全部来自 generator 轴）。不要把这两个数字合并表述为「quota-bearing pool 变动为 0」——后者对 generator 轴是错的。

关于 held-out 实体的措辞精度（policy JSON 内的 `does_not_measure` 字段为规范来源）：

- DALL-E 3 不是 unseen **provider**：训练侧含同属 OpenAI 的 gpt-image-2，它测的是 unseen model / product line。
- FLUX.2-klein-4B 不是 unseen **family**：训练侧含 FLUX.1 Kontext-dev，它测的是 unseen version / product line。三 editor roster 冻结后不存在可留出的第四个 family。
- camera 轴的 FODB / VISION 尚未冻结，config 中标为 `TBD_select_before_freeze`。

## Patch 2：§3.3 替换为 canonical dense 真值表引用

原 §3.3 的四条约束保留，但「关键 dense pattern」列（§2 表格）不再作为规范来源。替换为：

> 九类 × `S/G/C/B` × observation status 的规范真值表见 `fa_qwen_dense_v2`。§2 表格仅作阅读索引，冲突时以 contract 为准。

`fa_qwen_dense_v2` 相对 v1 的三处实质改动：

1. **`B` 统一**。删除 v1 的「`B` 覆盖完整 transition band」条款（该条款与 v1 自身的 `B = Dilate(M,3) - Erode(M,3)` 定义矛盾），一律用固定 3 px 形态学 band，`M` 取最终 hard partition。真实 feather/alpha 宽度移入新增的 `transition_band` provenance map。原因：`B` 既是监督输出又是类别线索，合成类的 feather 宽度可变而生成类固定 3 px，逐类宽度差异等于把 label 编码进 dense target。
2. **`C` 增加 `c_label_mode` 字段**（`causal` / `process_policy`）。P4/P5 为 `process_policy`，其余为 `causal`。FA spec §14.2 要求 `C` 与因果性更强的 mask 分开报告，没有这个字段就无法在评测时分开。
3. **P4/P5 的 `C=0`、`G=1` 改为逐 tile observation-masked**，依据下面的 `g_resampling_gate_v1`。

补齐了三处此前未定义的取值：P2 的 `S`（= 1 于 donor support）、P6 mask 内的 `C`（= 0）、P6 mask 外的 `S`（= 0）。

另需注意一处 MVP 限制：P1 与 P2 都是 `C=1` 全图，`C` 本身无法区分二者。计算方法引入 `R_ij` 正是为此，但 FA-Qwen-LR v1 不预测 `A`/`R`，所以 v1 的这一区分完全落在 `S` 和 `B` 上。P2/P9 仍产出 `A`/`R` 标签供 model v2 使用。建议在 v1 混淆矩阵里单独关注 real / real_splice 这一格。

## Patch 3：§3.3 增加几何与编码合同

追加：

> detector/annotation canvas 与编码路径由 `fh_geometry_encoding_v1` 规范。production canvas 为 1024×1024，detector canvas 为 896×896，九类共用同一次 1024→896 重采样（单一 library、单一 version、hash 固定）。

问题：主计划只规定了 896 目标，没规定各类到 896 的路径，导致「最后一次几何操作」与 label 系统性相关：

| 类 | 最后一次几何操作 | 到 896 的缩放因子 |
|---|---|---:|
| P1 real | 大图下采样 | ≈4.8 |
| P3 T2I | 近原生下采样 | ≈1.14 |
| P4/P5 i2i | 在 canvas 上生成式重采样 | 1.0 |

整体计划 §2 已经量化过这个后果（low-complexity probe BA=0.6538 / AUC=0.7676，主因就是 RAISE 中心裁剪+下采样 vs T2I 原生尺寸），但该结论未被带入本计划。而 FA-Qwen-LR 的取证分支输入是 SRM/Bayar 残差，resize kernel 与 codec 历史正是它最先学到的信号。

三条规则：统一最后一步；把 scale factor 随机化成九类共享分布（P1 不再用单一固定 crop-downsample recipe；P3/P4/P5 凡模型支持就分层在 1024/1536/2048 生成后下采样）；编码史必须记账，`codec_generations` 不得与 label 共线（Midjourney/DALL-E/Imagen/gpt-image-2 返回的已是 JPEG，天然多一代压缩，这一代与 closed-API 子集完全重合）。

两处需要连带改动：

- **P5 标注坐标空间从 896 移到 1024 production canvas**，因为 P6 的 exterior 逐像素相等检查必须在生成分辨率上做。P5 annotation 已升为 v2，并冻结 1024 坐标下的 18 px containment tolerance（约等于 transform 后 16 detector pixels）。
- **`formation_sample_v1.schema.json` 的 `$defs.canonicalization.interpolation` 目前是自由 enum**（nearest/bilinear/bicubic/lanczos 逐样本可选）。这正是泄漏点，对所有 quota-bearing 记录必须收紧为单一 pinned 值。

## Patch 4：§4 与 §5 的 anchor 结构重排

**问题。** P4 三个 editor 共享同一批 300 anchors，因此支撑整个 i2i 簇的 distinct root lineage 只有 300 个。按 lineage 分 split（70/15/15），测试侧只剩约 45 个独立 lineage。FA spec §21.6 要求以 root lineage 为 bootstrap 单位，这一类的 per-class F1 置信区间会非常宽——而 P4/P5/P6 恰好承载「`S` 与 `G` 支撑分离」这个最具辨识度的主张。对比 P1 测试侧约 1,900 个 lineage，差约 40 倍。

**同时存在的不闭合。** P6 硬验收要求每个 strict Part 6 都有同源同 operation 同 ROI 的 P5 counterpart，但 P5 distinct 契约只有 300 个，P6 用两个 inpainting family 上限 600，达不到 1,000 strict。

**解法：改共享方式，quota 总量不变。P4 与 P5 用同一结构，避免两类 distinct root 数不等。**

```text
Set A：100 个 roots，全 editor 共享。P4 与 P5 均全部使用；
       P5 用作 paired_core，P4 用作对应的 matched sibling
Set B：每 editor 200 个独立 roots。P4 与 P5 均全部使用，作 broad
```

| 项 | 现方案 | patch 后 |
|---|---:|---:|
| P4 每 editor | 300（全部共享） | 100(A) + 200(B) = 300 |
| P5 每 editor | 300 | 100(A, paired_core) + 200(B, broad) = 300 |
| P4/P5 各自总量 | 900 | 900（不变）|
| **P4 单类** distinct roots | 300 | 100 + 3×200 = **700** |
| **P5 单类** distinct roots | 300 | 100 + 3×200 = **700** |
| i2i 簇 distinct roots 并集 | 300 | **700**（P4/P5 落在同一批） |
| **每类** test split 独立 lineage（15%） | ≈45 | **≈105** |
| P5 distinct (source, operation, ROI) 契约 | 300 | **700** |
| P6 理论上限（2 families 均准入） | 600 < 1,000 | 1,400（见下方条件） |

`≥100 test lineage` 门槛是 per-class 的，所以这里必须报 P4 单类与 P5 单类各自的 distinct root 数，不能报簇并集。105 只比门槛高 5，缓冲很薄：任何 root 级 acceptance 失败都会把它压到 100 以下，因此 Set A/Set B 的 reserve 必须按 root 而非按 sample 预留。

唯一代价：`shared_complete_case_panel` 从 300 缩到 100 个 roots。它本来就是 analysis-only，不作准入门槛。

一点顺带收益：P4 broad 与 P5 broad 落在同一批 Set B roots 上，天然互为 matched sibling，无需额外生成。

一点新增约束：Set A 被 P5 paired_core 全量占用，没有 operation-eligibility 的筛选余量了。因此**「支持全部四种 operation」必须成为 Set A 的构造准入条件**，在选 root 时就验证，而不是事后筛。Set A 的 reserve 也必须满足同一条件。

**P6 quota 改为派生式。** 不再写死 1,500/1,000，改为：

```text
N_p6_strict <= N_p5_distinct_contracts × N_p6_admitted_families × p6_acceptance_yield
```

**1,400 只是理论上限，不是达标结论。** 它同时依赖三个尚未确定的条件：

1. 两个 inpainting family **都**通过准入。若只有一个准入，上限降到 700，直接达不到 1,000 —— 这是当前最需要提前判定的单点风险，应在 Phase A 就给出两个 family 的准入结论，而不是等到 P6 执行期。
2. 每个 P5 contract 确实能派生出每个 family 各一个 P6 output（同源同 operation 同 ROI 可复现）。
3. `p6_acceptance_yield` 的实测值。此前无任何 P6 yield 数据，不能默认为 1.0。

因此 §7 的 P6 相关验收项应写成「上限满足 ≥1,000 且 family 准入数 ≥2」，而不是「P6 已达 1,000」。若 Phase A 判定只有一个 family 可用，必须回到扩 P5 distinct contract 数或扩 family 候选池，二者选一。

**新增冻结前验收项（§7 之前）。** 在冻结任何整数 quota 之前，必须先算出九类各自在最终 test split 中的独立 lineage 数，下限为 100。低于下限的类必须先扩 distinct root 数再冻结 quota。这比事后发现置信区间过宽便宜得多。

另需明确一处此前未写的口径：**P5 的 broad_pool 必须使用与 paired_core 不同的 anchors**。现文档只说 broad_pool「可以没有 Part 4 sibling」，没说是否共用 anchor，而这直接决定 distinct root 数。

## Patch 5：§4 表格中 P4/P5 规模口径的 scope 缩减需显式记录

早期整体计划中 P4 与 P5 均为「候选 1,500 / strict 至少 1,000」。本计划改为每 admitted editor 300、上限 900，但未记录这是一次 scope 缩减。而 P6 仍保持 1,500/1,000，三者的 matched 关系因此失衡（Patch 4 已修）。建议在 §4 表格下方加一行说明，避免后续被读成进度落后。

## Patch 6：§6 Phase A 补两项缺失任务

现 Phase A 第 3 项要求完成 P4/P5 joint qualification，其判据含「local `S` 可核验性」。但 P5 §4.2 明确写了标注 UI「当前仓库尚无这个 UI，需在 pilot 前实现并用 synthetic fixtures 验证坐标与导出」，Phase A 任务列表里没有这一条。补：

> 7. 实现 Part 5/6 共用标注 UI（side-by-side pair、同步 zoom/pan、blink、polygon/brush、SAM-assisted draft、envelope 隐藏/显示、review/adjudication、版本化导出），并用 synthetic fixtures 验证坐标空间与导出格式。
> 8. 实现 `g_resampling_gate_v1` 并用 P6 mask 内/外 tiles 与 real-vs-real 重编码完成阈值校准。

## Patch 7：§6 Phase B 增加 class-level 与 family-level holdout 的区分

Phase B 第 1 项「冻结 camera/dataset、generator/editor、operation 和 postprocess holdout policy」改为引用 `fh_holdout_v1`，并追加：

> 计算方法 §10.3 的「训练 inpaint+T2I，测试 i2i_global_local_semantic」是**类级**留出，命名为 `class_transfer_ablation_split`，与主 split 并列存在。该 split 下 9 类 softmax 根本无法输出目标类，必须用兼容集似然、dense `S/G` 一致性或二元判据评测，不得用 9 类 top-1 accuracy。它不属于 `fh_holdout_v1` 的任何 family-level 轴。

## Patch 8：§6 Phase C 拆成工程 gate 与科学 gate

现 Phase C 用约 50 个 matched families 判定「`S/G` 分离、P5/P6 paired difference 和 held-out transfer 是否可辩护」，并以此决定是否扩到正式规模。但计算方法 §11 的最小首轮实验是每类 500，FA spec §21.6 要求 3 seeds + lineage 级 bootstrap CI。50 个 family（P4/P5/P6 各约 50 样本）判定核心机制，假阴性风险很高——很可能因数据不足而否掉一个其实有效的机制。

拆为：

> **Phase C1 工程 smoke（约 50 matched families）**：判据只有标签一致性、`fa_qwen_dense_v2` 真值表断言、regeneration diff、transform 同步、dataloader sidecar 隔离、几何/编码 shortcut probe。不判定任何科学机制。
>
> **Phase C2 科学 gate（每类 150-300 matched families）**：判据为 `S/G` 分离、P5/P6 paired difference、held-out transfer，3 seeds，lineage 级 bootstrap CI。只有通过 C2 才扩到六类正式规模。

## Patch 9：§7 Go/No-Go 增加 leakage gate

现 §7 的 10 条里没有任何一条是 shortcut/leakage gate，这对一个把捷径列为首要风险的项目是明显缺口。追加三条：

> - `geometry_shortcut_audit_v1.json` 已产出，四个单特征探针（仅 scale factor / 仅 JPEG 量化表 / 仅原生尺寸 / 仅 codec_generations）的 BA/AUC 与 bootstrap CI 已报告且接近随机；
> - `g_resampling_gate_v1` 阈值已校准，所有声称 `G=1` 全图的样本均通过，bit-exact tile 数为 0；
> - `fa_qwen_dense_v2` 真值表断言与 regeneration diff 全部通过，`m_S=0` 已对全部 `text_to_image` 记录验证。

## Patch 10：§8 拆成三类阻塞

现 §8 只列 holdout policy 一项政策阻塞。`fh_holdout_v1` 冻结后该项解除，但路径上还有三个不同性质的阻塞未被记录。改为：

### 政策阻塞

无（`fh_holdout_v1` 冻结后解除）。

### 能力阻塞

```text
Part 5/6 标注 UI 不存在（P5 §4.2 已自述）
FLUX.1 Kontext-dev gated access 被拒（账号 xzp721），卡住三 editor roster 的 1/3
g_resampling_gate_v1 未实现，P4/P5 的 G=1 目前无可测判据
```

### 资源阻塞

```text
人工 S 标注约 1,900 张（P5 ≤900 + P6 ≤1,000）
按「主标注 + 100% 二人复核 + borderline 及随机 10% 盲标 + adjudication」约 4,000+ 次标注动作
```

### 数据对账

```text
P3 的 906 task-plan groups vs 907 observed request groups 未闭环
P3 现有 1,500 池按旧 category 目标生成（animals 136 / architecture 412 / landscapes 513 …），
新 quota 走 K64 largest-remainder，两套 cell 定义不同，reconciliation 后实际回收率可能远低于 843
```

原 §8 的五项 pilot 派生参数保留不变。

## Patch 11：§3.1 taxonomy precedence 第一条收窄

现：

```text
explicit local inpaint -> Part 6
K_visible >= 3 -> Part 9
```

按字面读，一个 4 源合成图之后再做一次显式 local inpaint 会判成 Part 6，与 P6 自身合同（mask 外必须是单一 Part 1 real source 且逐像素一致）和 P9 定义都冲突。同理 T2I 图上做 local inpaint 也会落到 Part 6，但 P6 要求 mask 外 `C=1`。改为：

```text
single camera source + explicit local inpaint -> Part 6
K_visible >= 3 -> Part 9
K_visible = 2, camera + camera -> Part 2
...
```

`Part9_multi_source_composite_concrete_plan_zh.md:25` 有同样表述，需同步修改。

## Patch 12：两处 minor

- **P7 的 AI foreground 与 P3 quota 的关系需写明**：P7 §2 要求 foreground 来自独立 T2I root event。需显式声明这些 asset 对 P3 的 3,900 quota credit = 0，且与 P3 中同批次 sibling 属于同一 connected lineage component——否则是一条 split 泄漏路径。P8 用 P3 accepted T2I 作 background 同理：P3 样本与 P8 样本共享 root，必须同 split，因此 split 算法必须在两个池上联合运行。
- **compatible-set 标签目前没有生产者**：计算方法 §8 的 `L_amb` 与 compatible accuracy、FA spec §2.3 的兼容集合都需要「刻意欠定」的样本，但 P4/P5 的做法是把「编辑不可见」的候选直接 strict reject。素材因 attempt ledger 全保留而没丢，缺的是一份 `compatible_set` 标注 schema。建议把这批 rejected 候选另建一个有版本的 `compatible_set_panel`，否则最有价值的歧义样本以后无法回收。

## Patch 13：schema 变更（含 breaking，需升 v2 + 严格 profile）

这些改动**不能**全部称为 additive，也不能继续声称与 `formation_sample_v1` 完全兼容。按性质分三类：

| 改动 | 性质 | 理由 |
|---|---|---|
| `$defs.split.properties.holdout_axes.items.enum += operation_family` | additive（对 writer） | 放宽取值域，旧文档全部仍然有效 |
| `$defs.sample_role.enum += held_out_operation` | additive（对 writer） | 同上 |
| `$defs.canonicalization.properties.interpolation` 收紧为单一 pinned 值 | **breaking** | 现为自由 enum（nearest/bilinear/bicubic/lanczos）。收紧后任何已写入 `bicubic` 的记录立即校验失败 |
| `$defs.denseLabels` 增加 `c_label_mode`、`s_evidence_mode`、`transition_band`、`tile_resampling_stats_asset_id` | **breaking**（即使设为可选） | `denseLabels.additionalProperties: false`。不改基 schema 就连可选字段都写不进去 |
| 上述 dense 字段设为 `required` | **breaking** | 所有既有记录缺字段 |

两条 enum 放宽对 writer 是 additive，但对任何按 `sample_role` / `holdout_axes` 穷举分支的 **consumer** 仍是行为变更（`validate_formation_sample.py`、split 工具、dataloader）。需要一并检查，不能只改 schema。

**方案：升 `formation_sample_v2`，并另加严格 profile。已实现。**

```text
formation_sample_v2.schema.json        信封层：两条 enum 放宽；dense 与 geometry 字段
                                       加为可选；denseLabels 仍保持
                                       additionalProperties:false（只是把新字段列进
                                       properties）；interpolation 保持自由 enum
detector_ready_profile_v1.schema.json  严格层：allOf 引用 v2，按 sample_role 分流后叠加
                                       - interpolation const = 单一 pinned 值
                                       - dense 与 geometry 字段 required
                                       - policy_version 必须为 fa_qwen_dense_v2
                                       - contract_status 必须为 evidence_complete
                                       - transition_band.status 必须已收口
                                       - P4/P5 叠 g-gate
```

信封层唯一的 breaking 改动是 `schema_version` 常量本身，`required` 列表与 v1 逐字相同（有单测锁定）。v2 由 `build_v2_schema.py` 从 v1 派生，不手改。

**profile 的开关是 `sample_role`，不是 `quota_credit`。** 早先一版把开关设在 `quota_credit=1`，同时迁移器在证据缺失时把记录改写成 `quota_credit=0`，于是一个字段同时承担「配额事实」和「校验开关」两件独立的事，记录只要低报自己的配额状态就能豁免全部严格义务。实测 `sample_role=training, quota_credit=0` + `bicubic` + 过期 dense 标签可以拿到零错误。「字段 required」只挡住了缺字段，填 0 就绕过。

现在两件事由两个字段分别承担，且互不代替：

```text
quota_credit      仅表示不可变的配额事实。1 = 计入某 Part 已冻结的采集配额；
                  0 = 配额外的 eval-only tranche。禁止用它选择校验 profile。
contract_status   仅表示证据是否收口：evidence_complete / evidence_incomplete，
                  缺失事实逐条列在 contract_gaps。
```

义务跟着「谁消费这条记录」走。九个 detector-facing role —— `training`、`validation`、`test` 与六个 `held_out_*` —— 全部承担完整义务集：

```text
training / validation / test  → 完整义务集
任意 held_out_*               → 完整义务集，与 quota_credit 取值无关
collection / diagnostic /     → 仅信封
rejected / reserve
```

held-out 档不豁免。跨两种重采样核算出来的 `transfer_gap` 测的是核，所以 held-out editor 与 held-out operation 虽然 quota=0，仍须执行 pinned geometry、dense v2 与 P4/P5 g-gate。同时 profile 保留一条 `quota_credit` 与 role 的一致性断言（`held_out_generator` 必须为 1，其余 `held_out_*` 必须为 0），但那是断言，不是开关。

**迁移工具与验收现状。** `migrate_v1_to_v2.py` 只推导能从 class label 确定的字段（`c_label_mode`、`s_evidence_mode`、`policy_version`），其余报为 gap，绝不填占位值：能通过校验的占位值比缺字段更坏，它把「缺失事实」静默转成「已断言事实」。带 gap 的记录**保留其真实 `quota_credit`**，改为**降级**处理 —— `contract_status=evidence_incomplete`、列出 `contract_gaps`、`sample_role` 降为 `collection`、`split.name` 降为 `pending_split`。它不是被豁免于严格 profile，而是被取消持有该 profile 所管辖角色的资格，直到生产补齐事实。

gap 计算已抽成对 v1/v2 都运行的 audit，不再遇到 v2 就提前返回。因此重跑一条仍不完整的 v2 记录会报出同样的 gap（而不是报成 complete），补齐事实后重跑会重新判定并晋升。`contract_gaps` 每趟重算并与已存列表比对，过期列表不能与「已完整」并存。gap 的定义只有一份，由 validator 导出、migrator 导入。

`transition_band` 迁移为 `status: unknown` 而非全零 mask —— v1 把 transition band 折进了 `B`，从未单独记录支撑，全零在这里等于正面声称硬边界。`unknown` 本身被计为一条 gap，detector-facing 记录必须收口为 `observed` 或 `not_applicable`。

九类 `S/G/C/B` status + evidence mode 真值表已完整落实为断言，数据源是 `fa_qwen_dense_v2` 而非 validator 内的硬编码，因此改 contract 不会与 validator 静默分叉。落实前先补齐了 contract 自身：`s_evidence_mode` 原来只覆盖 Part 4/5/6，transition band 完全没有规则，断言无源可依（`patch_dense_contract_v2.py`，17 处增补，幂等）。transition band 的 `observed`/`not_applicable` 按类别约束。

`validate_formation_sample.py` 按记录的 `schema_version` 选信封，对全部 v2 记录叠 profile（哪些义务生效由 profile 内部按 role 决定），因此混版 manifest 一趟校验即可。迁移期的逃生口是命令行 `--envelope-only` —— 一个显式、可审计的 opt-out，而不是记录内的某个取值；且即便开着它，detector-facing 记录的非 pinned interpolation 与过期 dense policy 仍会照报。当前 47 项单测通过，覆盖四个已报绕过路径、六个 held-out role 各自的义务、真值表逐项断言，以及 1 个正对照。

分两层而不是把严格约束直接塞进 v2，理由是这些约束并非对全部记录成立：`diagnostic` 与 `collection` 角色的记录本来就没有完整 dense label，强行在信封层 required 会逼出一批占位值，而占位值比缺字段更难审计。注意这里不再把「eval-only ingest 的外域 real 不由我们 pipeline 重采样」当作理由 —— 那批档一旦进入 held-out role 就必须走同一套 pinned geometry，否则 transfer_gap 不可解释。

**迁移已完成的部分。** `examples/` 增加两个 v2 fixture（一个带 gap 并已降级的迁移产物 `_v2_pending`、一个完整的 detector-facing 正对照 `_v2_detector_ready`），v1 example 保留作迁移输入；`data/configs/*.json` 三处 `label_truth.policy_ref` 已改为 `fa_qwen_dense_v2`。v1 保留为归档只读。

**config 与 policy 的冲突已按 3 行分支正式确认（`FH-SC-002`）。** `text_to_image_model_coverage_v1.json` 原先把 Part 3 划成 8 个 `production_pool`（2,400）+ 5 个 `held_out_analysis_candidate`（1,500），而 `fh_holdout_v1` 只 hold out 3 行（900）、训练侧 10 行（3,000）。多出的两行是 ProGAN 与 SD-v1.4。

已按 policy 为准执行：两行改 `production_pool`，`production_accepted_root_quota` 2400→3000，`held_out_accepted_root_quota` 1500→900，13 rows / 每行 300 / 3,900 总量不变。依据是 `Part3_..._concrete_plan_zh.md:48` 明写 production/held-out 目前只是 future evaluation metadata、不是已执行 split，且计划表里那几行用的措辞是「hint」。

冻结分支：

```text
held out (3 行, 900)  StyleGAN-XL / Z-Image-Turbo / DALL-E 3
training (10 行, 3000) ProGAN / R3GAN / SD-v1.4 / SD3 等十行
```

选 3 行而非 5 行的实质理由：同时 hold out ProGAN 与 StyleGAN-XL 会让训练侧只剩 R3GAN 一个 GAN，于是 StyleGAN-XL 测的是「未见 GAN family」与「未见 GAN 年代」的混合，而不是干净的 family-level holdout；SD-v1.4 与 SD3 同理会把架构版本和年代混在一起。3 行方案同时保留新旧 GAN 与新旧 diffusion 的训练锚点。另外 1,500/3,900 = 38% 的 Part 3 为一条轴退出训练，代价偏大，900（23%）已经拿到三个不同的 unseen 维度。

同时收口执行状态：13 行全部改为明确的 mandatory 采集状态（10 个 production 行为 `mandatory`，3 个 held-out 行为 `mandatory_held_out`）。原先 ProGAN、SD-v1.4 与 DALL-E 3 停留在 `optional_older_baseline`，与「13 rows 全部 mandatory」直接冲突；`FH-SC-002` 早先只改了 `role_bucket`，没有改执行状态，这一步补齐。

被否决的 5 行分支及其后果仍记在 `holdout_policy_v1.json` 的 `generator_family.reconciliation_with_existing_config`（训练侧 2,400、`training_and_validation_pool_change` −1500、StyleGAN-XL 那条 note 需去掉「ProGAN 留在训练侧」的说法），作为决策留痕，不作为待选项。
