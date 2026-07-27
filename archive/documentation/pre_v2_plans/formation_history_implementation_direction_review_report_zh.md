# Formation History 当前实施方向一致性审查报告

日期：2026-07-22  
审查对象：Formation History 研究计划、计算方法、九类数据建设计划、当前实施进度与视觉 pilot prompts

## 1. 审查目的与边界

本报告回答的问题是：

> 当前九类数据与相关工程实施，是否仍然服务于“仅从最终 RGB 图像推断形成历史”的研究目标，还是已经偏向其他问题、被数据工程牵引，或形成了无法验证原科学假设的实验设计？

本报告严格限定在 Formation History 子项目内，不讨论另一个 provenance chain 项目的目标、可信声明、外部凭证、内容认证或链式验证机制。

这里需要特别区分两个容易混淆的概念：

- Formation History benchmark 在构造期间保存 source graph、源图哈希、mask、生成参数和重放记录，是为了获得正确监督、排除数据泄漏并验证标签。
- Formation History 模型在测试期间只能接收最终 RGB；source graph、源图、prompt、mask、seed 和 sidecar 都必须隐藏。

只要保持上述边界，source graph 就是数据构造真值，而不是 provenance chain 式的测试输入或研究目标。因此，本报告不会因为当前文档中出现 `source_graph`、lineage 或 provenance 字样，就认定项目发生了方向迁移。

## 2. 审查依据

本报告逐项对照以下文件：

1. [形成历史推断研究计划](formation_history_research_plan_zh.md)
2. [形成历史计算方法](formation_history_computational_method_zh.md)
3. [Formation History 九类数据整体建设计划](formation_history_parts_overall_plan_zh.md)
4. [Formation History 九类数据计划实现与现阶段完成情况报告](formation_history_9part_implementation_progress_report_zh.md)
5. [九类 Formation History 视觉 Pilot Prompt 记录](../implementation_evidence/artifacts/formation_history_9part_pilot_samples_20260721/PROMPTS.md)
6. `../implementation_evidence/artifacts/formation_history_9part_pilot_samples_20260721/pilot_catalog.json`

审查采用四种判断类型：

- **已经对齐**：当前做法直接服务于上位研究命题，逻辑一致。
- **尚未完成**：上位计划已经要求，当前报告也承认缺失；这是进度问题，不自动构成方向偏离。
- **直接偏离**：当前做法或顺序与上位研究计划的明确要求冲突。
- **上位计划自身存在逻辑缺口**：实施文件继承了问题，但问题在正式实施前就应修正，否则后续数据和训练目标会不一致。

本报告没有重新连接 SS420H 独立复核远端 1,500 张 T2I 的 ledger、文件和 QA 状态；与远端运行有关的数字以当前进度报告为准。本报告审查的是研究与实施逻辑，不是远端数据完整性的二次验收。

## 3. 总体结论

### 3.1 一句话结论

当前实施**没有在研究对象上转成 provenance chain，也没有放弃 Formation History 的九类历史和 `A/C/G/S/R` 潜变量**；但是，实施顺序、核心反事实配对、原生高分辨率保存、不确定性标签和首轮模型验证已经出现实质性偏差。

当前最准确的状态描述应当是：

> 已经得到一个可继续使用的 Real/T2I 受控开发池，以及一组用于沟通任务定义的视觉 mockups；真正能够验证 Formation History 中心假设的严格配对 pilot benchmark 尚未建立。

### 3.2 分维度判断

| 维度 | 当前判断 | 偏离程度 |
|---|---|---:|
| 研究问题：仅从最终 RGB 推断形成历史 | 保持一致 | 低 |
| 九类历史与 `A/C/G/S/R` 变量 | 基本一致，但类别边界需要形式化 | 中 |
| source graph、mask、重放记录作为构造监督 | 合理且必要 | 低 |
| Real/T2I 数据清理和 shortcut diagnosis | 方法合理，但资源占比过高 | 中 |
| Part 4/5/6 对中心科学假设的反事实验证 | 尚未建立严格设计 | 高 |
| 原生高分辨率取证证据 | 当前标准化策略与计算计划冲突 | 高 |
| 未定义标签、兼容历史与选择性预测 | 当前实施计划明显缺失 | 高 |
| 第一轮 baseline 与形成分解模型的时序 | 被推迟到过晚阶段 | 高 |
| 外部 generator/editor/camera/domain 泛化 | 尚未完成，且部分 holdout 目前无法成立 | 高但主要属于未完成 |
| 27 张 imagegen pilot 的研究证据价值 | 只能说明视觉意图，不能证明形成历史 | 中 |

因此，不能简单得出“方向完全正确”或“项目已经跑偏”中的任一极端结论。更严格的判断是：

- **概念主线仍正确。**
- **当前数据工程并未构成 Formation History 实证。**
- **如果继续按现有串行优先级推进，后续会逐步偏成一个经过精细 shortcut 控制的多类生成图检测数据集，而不是针对形成变量的因果诊断 benchmark。**

## 4. 逐点详细审查

## 4.1 是否已经偏向 provenance chain 项目

### 当前事实

研究计划明确规定推理阶段只输入最终 RGB。当前数据计划保存 source graph、源图 ID、不可变哈希、mask、transform、blend 参数、生成器版本、prompt 和 seed。

### 逻辑分析

保存这些信息本身不构成方向偏离。Formation History 要监督 `C_i`、`G_i`、`S_i`、`A_i` 和 `R_ij`，就必须知道图像实际如何构成。没有构造记录，训练标签只能由视觉猜测得到，反而会破坏研究成立的基础。

真正的边界不在“是否保存形成记录”，而在“模型测试时是否使用形成记录”：

- 如果 source graph 只在数据构造、标签导出、split 分组和 QA 中使用，则完全符合 Formation History。
- 如果测试时把 sidecar、哈希、watermark、外部签名或已有来源链输入模型，则会离开“仅从最终 RGB 推断”的研究问题。
- 如果论文主张变成“验证一条已存在的形成链是否可信”，也会变成另一个研究问题。

### 判断

**已经对齐，没有偏离。** 当前文件中没有证据表明正式模型将在测试时读取 source graph。

### 必须加入的硬约束

在 dataset card、训练配置和评测脚本中显式写明：

```text
model_input = final_rgb_only
sidecar_access_at_test = forbidden
source_image_access_at_test = forbidden
prompt_mask_seed_access_at_test = forbidden
```

评测脚本应只向模型暴露最终图像路径，避免无意中通过 dataloader 返回 sidecar 字段。

## 4.2 九类历史和潜变量是否偏离原研究目标

### 当前事实

当前使用九类历史：

```text
real
real_splice
text_to_image
i2i_global
i2i_global_local_semantic
inpaint_pixel_local
real_background_ai_insert
ai_background_real_insert
multi_source_composite
```

同时保存或计划预测 `H`、`A_i`、`C_i`、`G_i`、`S_i/Smap_i` 和 `R_ij`。

### 逻辑分析

九类本身不是对原研究计划的擅自扩张。计算方法文件已经正式给出这九类，并用 `A_i/T_k/R_ij` 扩展了最初研究计划中的 `C/G/S` 表达。这个扩展有明确必要性：

- `real` 与 `real_splice` 都可能表现为 `C` 全局高、`G` 全局低。
- 仅靠 `C/G/S` 无法判断两个真实区域是否来自同一相机来源实例。
- `A_i` 和 `R_ij` 因此用于表达“同类型但不同来源实例”。

这仍然围绕“形成历史分解”，而不是简单提高 real/AI 准确率。

### 风险

风险不在变量太多，而在数据工程可能开始以“恢复完整 DAG”为主要目标。研究模型当前需要预测的是形成状态、来源实例划分、来源类型和关系证据，不一定需要从最终 RGB 完整恢复每条生成操作边。

### 判断

**总体对齐。** source graph 应作为构造真值；第一版模型不应被要求完整恢复构造期 DAG。

### 验收标准

- 第一版模型输出限定为 `H + C/G/S + sampled R`，可选增加实例 mask。
- 完整 DAG replay 只作为数据管线完整性检查。
- 只有在第一版实验证明边类型恢复对核心结论必要时，再考虑增加操作边预测。

## 4.3 Real/T2I 数据池的处理是否合理

### 当前事实

当前计划已经把：

- 7,844 张 Real 定义为完整开发池；
- T2I v2 定义为完整生成池；
- 1,262 + 1,262 的 semantic matched subset 限定为诊断集；
- Qwen、low-complexity 和 path probes 定义为 shortcut diagnostic indicators，而不是硬通过门槛。

### 合理部分

这些修正是正确的：

1. 不再因为 T2I 的语义覆盖较小而删除大量 Real。
2. 不再把人工构造的 cluster balance 当成模型已经消除语义 shortcut 的独立证据。
3. 不再把同域 controlled test 错称为外部泛化。
4. 保留完整池和诊断子集两种视图，便于区分训练用途与偏差分析用途。
5. 将技术泄漏、重复、manifest mismatch 和 lineage leakage 作为硬错误，将语义/低阶探针作为诊断信号。

### 偏离风险

Real/T2I 只覆盖“真实图像”和“无源整图生成”。它们不能回答 Formation History 最重要的问题：

- 局部语义变化是否伴随全图生成器重采样？
- 局部 inpainting 是否保留 mask 外相机像素？
- 模型预测的区域究竟是 `S` 还是 `G`？

因此，继续把大量时间用于把 Real/T2I 做到近似完美，只会改善二类开发池，不会自动推进中心科学命题。

### 判断

**数据处理方法对齐，但资源优先级已经偏高。** T2I v2 是可保留资产，不应成为后续核心 pilot 的串行阻塞条件。

### 建议

- 自动 QA 可以覆盖全部 1,500 张。
- 人工 QA 应采用预先冻结的抽样与风险分层协议；若确实要求每张人工决策，应与核心 schema 和 Part 4/5/6 pilot 并行执行。
- 不应等 T2I 所有语义探针完全闭环后，才开始核心形成历史数据。

## 4.4 实施顺序是否偏离研究计划

### 上位计划要求

研究计划“近期立即要做的事”给出的顺序是：

1. 写文献和分类备忘录。
2. 确认可用生成器和编辑器。
3. 在生成图像之前搭建 benchmark manifest schema。
4. 每类先生成 50 个样本做视觉烟测。
5. 在烟测集上运行 baseline。

### 当前实施顺序

当前已经先生成 1,500 张 T2I，统一 `formation_sample_v1` schema 和可重放执行器仍列在后续 Step B。当前报告又把完成全部 T2I QA、embedding 回验和 shortcut diagnostics 列为下一阶段最优先的串行任务。

### 为什么这是实质偏离

先生成数据、后冻结 schema 会产生以下问题：

- 早期样本缺少后续训练所需字段，需要补写或重建。
- split 和 lineage 如果没有在生成前冻结，容易产生衍生图跨 split。
- 对未定义标签的处理可能事后不一致。
- 生成器、编辑器和语义操作的 holdout 可能在看到结果后才决定，降低实验可信度。
- 数据量先扩大后才跑 baseline，会延迟发现类别定义或 shortcut 设计错误。

### 判断

**直接偏离，而且需要立即修正。** 已生成的 T2I 不需要废弃，但不能继续沿用“先完成一个大类，再定义跨类协议”的方式。

### 修正动作

下一项主线任务应由“完成 Part 3 全量验收”改为：

```text
冻结 history taxonomy
→ 冻结 formation_sample_v1 与 label-observation masks
→ 冻结 split/holdout
→ 建立 50 组严格配对的 Part 4/5/6 pilot
→ 运行 smoke baselines
```

T2I QA 作为并行工作继续，不作为上述主线的前置依赖。

## 4.5 Part 4/5/6 是否真正验证中心科学假设

### 中心科学命题

Formation History 的关键不是区分“有没有编辑”，而是区分：

1. **语义局部、像素全局**：Part 5，局部语义改变，但整张图由生成器重采样，因此 `G` 全局高、`S` 局部高。
2. **语义局部、像素局部**：Part 6，相同局部语义改变只发生在 mask 内，mask 外保留源像素，因此 `G` 局部高、`S` 局部高、mask 外 `C` 高。
3. **无语义改变、像素全局**：Part 4，整图重采样但内容保持，因此 `G` 全局高、`S` 低。

### 当前设计的优点

当前计划要求 Part 4/5 共用 Real source、模型和 strength 分布，只改变 semantic-edit 指令。这个控制方向正确。

### 当前设计的核心缺口

Part 5 与 Part 6 没有被要求执行**完全相同的语义操作和 ROI**。现有 pilot 甚至明确使用不同编辑：

- 对旋转木马图，Part 5 是“马匹变斑马”，Part 6 是“删除右侧装饰物”。
- 对湖景图，Part 5 是“增加红帆船”，Part 6 是“删除远处房屋”。
- 对街景图，Part 5 是“白花变红花”，Part 6 是“白花变蕨类”。

这样得到的任何差异都同时受以下因素影响：

- 编辑类型不同；
- 目标物体不同；
- ROI 位置和面积不同；
- 增加、删除、替换和属性改变的难度不同；
- 输出语义显著性不同。

因此，即使模型能区分 Part 5 和 Part 6，也不能证明它学会了“全图重采样与局部像素替换”的区别。

### 判断

**这是当前最严重的实验设计缺口。** 目前有类别说明，但尚未形成能识别因果因素的对照实验。

### 必须采用的 matched-family 设计

对每张源图 `I_s`，先定义一个编辑操作：

```text
e = {operation_type, target_object, target_attribute, intended_change}
m = exact semantic ROI / edit mask
```

然后至少生成以下配对：

```text
I_real       = 原始 Real
I_p4         = 全图 i2i，无语义变化
I_p5(e, m)   = 全图 i2i，执行语义操作 e，S 位于 m
I_p6(e, m)   = 局部 inpaint，执行完全相同的 e 和 m
```

尽可能匹配或分层控制：

- 源图；
- 语义操作；
- ROI；
- 输出分辨率；
- 后处理；
- 模型家族；
- strength；
- prompt 模板长度和措辞风格；
- QA 难度与编辑成功程度。

只有这样，Part 5 与 Part 6 的主要差异才接近“像素形成机制”。

### 验收标准

- 每个 Part 5 strict 样本都能找到同源、同操作、同 ROI 的 Part 6 counterpart。
- Part 4 至少与相同源图的 Part 5 在模型和 strength 层面匹配。
- 报告 paired difference，而不仅是三个独立类别的总体准确率。
- 分别把定位结果与 `G` 和 `S` 比较，不能只对一个通用 edit mask 评分。

## 4.6 第一个 Formation History 模型是否被推迟过晚

### 上位计划逻辑

研究计划要求：

```text
小规模受控 benchmark
→ baseline 压力测试
→ 第一个简单形成历史分解模型
→ 扩展更多历史和论文级验证
```

计算方法中的最小首轮实验也只要求先完成六类各 500 个样本，然后比较低分辨率语义模型、取证流、直接结构化输出和连续潜推理等模型。

### 当前计划逻辑

当前 overall plan 在六类 MVP 后只明确提出训练“多类 baseline”，随后扩展 Part 7/8/9，最后才进行最终 history classifier 和 dense heads。

### 为什么不合理

Part 7/8/9 的 source graph、alpha、z-order、mixed boundary 和多实例 mask 工程成本很高。如果六类核心实验尚不能证明：

- `G` 与 `S` 可以被不同地学习；
- Part 5 与 Part 6 的差异在 held-out editor 上仍存在；
- 结构化监督优于普通 real/AI 或 edit localization baseline；

那么提前扩展三类复合来源没有足够科学依据。

### 判断

**直接偏离原里程碑顺序。** 第一版形成分解模型必须放在六类 strict MVP 后、Part 7–9 扩展前。

### 修正动作

在现有 Stage 1 和 Stage 2 之间加入 go/no-go 阶段：

```text
Stage 1A: 50/类 smoke benchmark + baseline
Stage 1B: 六类各 500 strict
Stage 1C: 第一个 H + C/G/S + sampled-R 模型
Stage 1D: held-out editor/generator 与 paired diagnostic
Go/No-Go
Stage 2: Part 7/8/9
```

## 4.7 原生高分辨率与统一 1024×768 JPEG 的冲突

### 上位计算要求

计算方法明确要求尽可能保留 1K、2K、4K 的原生最终图，同时保存低分辨率 MLLM 视图和后处理变体。研究还要比较原生高分辨率、低通、高通、crop/zoom 和完整频率路由。

### 当前做法

当前 Real/T2I detector-ready 数据统一为 1024×768 JPEG。RAISE 多数经历大尺寸 3:2 图像的中心裁剪和缩放，而 T2I 多数接近原生 1024×768。

### 双重问题

第一，统一分辨率并不等于统一形成过程：

- Real：高分辨率相机图 → crop/resize → JPEG；
- T2I：接近原生 1024×768 → 可能仅编码或轻度变换。

即使最终尺寸和文件格式相同，处理链仍与 history label 共线。

第二，标准化可能删除研究希望利用的证据：

- 相机噪声和 demosaicing 痕迹被缩放削弱；
- 生成器纹理和频率痕迹被 JPEG 改写；
- 不同历史在原生分辨率上的差异无法再评估；
- 高频分支的研究主张失去可验证的数据基础。

### 判断

**直接偏离计算方法的数据要求。** 1024×768 JPEG 可以存在，但不能是唯一正式图像。

### 正确的数据视图

每个样本至少应保存：

```text
native_final_rgb          # 不可变原生最终图
standardized_rgb          # 对称的开发/低分辨率视图
mllm_view                 # 明确定义的低分辨率语义输入
postprocess_variants[]    # JPEG/resize/crop/screenshot 等派生图
transform_chain           # 每个派生视图相对 native 的变换
```

mask、`C/G/S/A` 和 blend boundary 必须能通过 transform chain 映射到每个派生视图。

### 验收标准

- 任何标准化都不覆盖或替代 native 文件。
- 训练和评测报告明确区分 native 与 standardized 结果。
- resolution holdout 不能退化为仅测试插值尺寸；应包含不同真实原生分辨率和生成原生分辨率。

## 4.8 `S` 的 undefined 与 low 被混用

### 正式定义

`S_i` 至少有以下状态：

```text
unchanged
semantically_changed
undefined
unknown
```

其中：

- `unchanged` 表示存在适用的源/反事实定义，并且该位置未被有意改变。
- `undefined` 表示这个问题在该样本上没有定义，例如 T2I 不存在相对于源图的编辑。
- `unknown` 表示概念上可定义，但当前数据无法可靠观察。

### 当前问题

实施报告把 T2I 的目标写为“`S(x)` 未定义或低”。这两个状态不能互换：

- 如果把 T2I 的 `S` 标为 0，模型会学到“所有 T2I 像素都被确认没有语义干预”。
- 实际上，对无源生成，语义干预相对于源图根本没有定义。
- 大量 T2I 负标签会支配 `S` 头，使其更容易把“整图生成器信号”当成 `S=0` 的捷径。

### 判断

**直接违反计算方法中的 label-observation mask 原则。**

### 修正动作

sidecar 中不要只保存一个 `Smap`；至少保存：

```text
semantic_intervention_target
semantic_intervention_observed_mask
semantic_intervention_state
```

对 T2I：

```text
semantic_intervention_state = undefined
semantic_intervention_observed_mask = 0 everywhere
```

未知标签必须从 loss 和指标分母中排除，不能转成 0、0.5 或其他伪标签。

## 4.9 歧义、兼容历史与选择性预测缺失

### 上位科学假设

研究计划的 H4 明确承认：仅从最终 RGB 出发，某些历史天然不可识别。计算方法进一步提出 compatible history sets、compatible likelihood、compatible accuracy 和 selective risk。

### 当前缺口

当前九类实施计划主要围绕单一 `history_label` 构造，尚未明确：

- 每个样本是否有 `compatible_history_set`；
- 哪些样本被故意构造成欠定；
- 严格标签和兼容标签如何同时评估；
- 何时允许模型拒答；
- 不可观察的局部标签如何进入 calibration。

### 为什么这是核心而非附加功能

下列情况可能仅凭最终 RGB 无法稳定区分：

- T2I 与内容高度匹配的全图 i2i；
- 名义编辑没有成功显现时的 Part 4 与 Part 5；
- 通过真实背景上的 inpainting 生成对象，与先独立生成对象再合成到真实背景；
- 强 JPEG 或 screenshot 后，不同来源实例的边界证据消失。

如果仍强制单一 hard label，模型会被迫学习生成器、prompt 或处理管线 shortcut 来完成一个视觉上欠定的任务。

### 判断

**直接遗漏了研究计划的核心科学立场。** 这会把“校准形成历史后验”退化成普通九分类。

### 修正动作

schema 必须加入：

```text
constructed_history_label
compatible_history_set
ambiguity_reason
label_observation_masks
```

评测至少同时报告：

- strict top-1 accuracy；
- compatible accuracy；
- history posterior calibration；
- fixed-coverage selective risk；
- 关键兼容类之间的概率质量分布。

## 4.10 九类标签是否互斥、完备

### 当前逻辑冲突

当前定义中：

- `real_splice`：两个或更多独立真实照片来源的拼接；
- `multi_source_composite`：至少三个独立来源构成的多源合成。

一个由三张真实照片构成的样本同时满足两者。如果模型使用普通交叉熵，每张图必须只有一个 `H`，这个重叠就不允许存在。

另外还有未明确覆盖的形成情况：

- 两个独立 AI 来源的二源合成；
- 同一真实图内部的 copy-move；
- 单一真实来源上的传统非生成式局部 retouch；
- 三个以上全真实来源究竟归 Part 2 还是 Part 9；
- 经过多步编辑后，最终只有两个可见来源实例但操作 DAG 包含多个中间节点。

研究不一定必须覆盖所有现实历史，但必须明确九类是：

- 一个互斥且封闭的 benchmark taxonomy；或
- 一组受控任务子集，不声称覆盖全部历史。

### 判断

**这是上位计划自身的形式化缺口，当前实施继承了它。** 九类本身合理，但不能在谓词重叠的情况下直接作为平坦 hard-label 分类。

### 推荐的互斥判定顺序

先按形成操作判定，而不是只按最终可见来源类型判定：

1. 若操作是显式 local inpaint，优先归 `inpaint_pixel_local`。
2. 若最终可见独立来源实例数 `K_visible >= 3`，归 `multi_source_composite`。
3. 若 `K_visible = 2` 且两者均为 camera，归 `real_splice`。
4. 若 `K_visible = 2`、base 为 camera、独立 insert 为 generator，归 `real_background_ai_insert`。
5. 若 `K_visible = 2`、base 为 generator、独立 insert 为 camera，归 `ai_background_real_insert`。
6. 若最终只有一个 generator 来源实例，再根据是否存在源条件、是否全图重采样和是否有可观察语义改变，区分 T2I、Part 4 和 Part 5。
7. 不能唯一判定时，记录 compatible set，而不是任意指定标签。

仍需单独决定“两 AI 来源二源合成”等未覆盖情况是排除、扩展还是映射到兼容集合。这个决定必须在批量生成前冻结。

## 4.11 27 张 imagegen pilot 能证明什么、不能证明什么

### 能证明的内容

这些图片可以用于：

- 说明九类在视觉叙事上是否容易向人工标注员解释；
- 测试 prompt 中的任务描述是否清楚；
- 讨论候选编辑 taxonomy；
- 为未来 UI、标注规范或报告准备示意图。

### 不能证明的内容

Prompt 中写入以下约束：

- “mask 外每个像素完全不变”；
- “两个可见区域分别来自两张输入”；
- “整图全部经过生成器重采样”；
- “保留独立来源节点和 z-order”；

并不能使这些命题自动成为图像的真实形成历史。当前 backend 没有返回精确 mask、逐像素来源、seed、可重放 transform 或 blend 参数；Part 6 文档也已明确承认不能证明 mask 外像素一致。

对 Part 2/7/8/9 而言，imagegen 可能对 base 进行重绘，最终可见像素未必是输入图的直接拷贝。对 Part 4/5 而言，也缺少能证明重采样范围的执行记录。

### 判断

**当前把它们排除在 strict 数据之外是正确的；但“验证 source mask 概念”或“作为管线验收用例”的措辞仍然过强。**

### 正确定位

统一改称：

```text
task-definition visual mockups
```

不要称为：

```text
formation-history validation samples
pipeline acceptance goldens
strict pilot samples
```

### 真正的管线验收样例

应另外构建少量确定性 fixtures：

- 输入源图固定；
- mask 和 alpha 固定；
- transform、z-order、blend 固定；
- 输出可以重放；
- 重放后的 decoded pixels 或允许范围内的编码前像素完全一致；
- 所有 dense labels 可从执行记录自动导出。

## 4.12 Split 与外部 holdout 是否足够

### 已经正确的部分

当前计划已经要求：

- 同一源图及其衍生图必须在同一 split；
- generator/editor holdout；
- camera/dataset holdout；
- postprocess holdout。

这些要求正确，而且 lineage 分组比普通随机切分更重要。

### 仍然缺失或无法成立的部分

1. 当前 Real 主要来自 RAISE 和三个 Nikon 型号，没有第二个真实数据集时，无法形成真正的 dataset holdout。
2. 现有 Real/T2I 的相机和生成器曾混入 train/validation/test；必须重新冻结 split，不能沿用旧随机划分得出外部泛化结论。
3. 计算方法还要求 unseen operation、semantic category 和 image resolution holdout；overall plan 的 split 协议没有完整列出这些维度。
4. 最关键的操作留出是：训练时主要使用 inpainting 和 T2I，测试整图 i2i 局部语义编辑。当前实施计划尚未把它落实为具体 frozen split。
5. 编辑器 holdout 与生成器 holdout不能只按模型名称划分；同一家族、同一底模不同接口可能仍共享强指纹。

### 判断

**方向对齐，但外部泛化目前只是计划，不是已经具备的实验能力。** 这主要属于尚未完成，不应提前写成 benchmark 已满足的性质。

### 必须冻结的 split 维度

```text
controlled_iid
generator_family_holdout
editor_family_holdout
camera_family_holdout
real_dataset_holdout
operation_holdout
semantic_category_holdout
native_resolution_holdout
postprocess_holdout
```

每个样本应能同时带多个 evaluation slice 标签，而不是只属于单一 train/test 字段。

## 4.13 Shortcut gates 的方向是否正确

### 合理性

当前 gate 把以下问题区分开是正确的：

- 硬完整性错误：坏图、重复、路径/metadata 泄漏、manifest mismatch、lineage leakage；
- 诊断性差异：Qwen embedding、cluster、颜色亮度、构图、预处理和低阶视觉信号。

冻结语义或低阶探针高于随机，不代表数据必然不可用。Formation History 本来就可能存在真实形成差异，不能为了让所有探针等于 0.5 而删除研究信号。

### 风险

如果工程目标变成反复优化 Real/T2I 直到所有 Qwen 和低阶探针接近随机，会出现两个问题：

- 把大量资源继续投入二分类分布匹配；
- 可能删除真实存在的形成痕迹，得到一个人为过度配平的数据集。

真正需要控制的是“某个非目标因素是否与 history label 完全共线，以及模型是否主要依赖它”，而不是要求所有数据分布完全相同。

### 判断

**当前 gate 设计总体对齐。** 但其角色必须保持为诊断和分层报告，不能代替 Formation History baseline。

### 必须增加的诊断

- 同一 matched family 内的分类与 dense prediction 差异；
- 按 generator/editor/camera/semantic/resolution 分层的结果；
- 输入低通、高通、标准化图和 native 图的消融；
- 模型预测分别对 `G`、`S`、`R` 的一致性；
- shortcut-only probe 与完整模型在外部 holdout 上的性能差距。

## 4.14 当前完成度口径是否诚实

### 当前报告口径

当前报告区分了：

- canonical 数据；
- visual pilot；
- strict 数据；
- 外部泛化闭环。

并明确写出 9/9 有可查看任务样例，但 0/9 完成 strict 与外部泛化闭环。

### 判断

**这一口径是严谨的，应保留。** 尤其不应因为已经生成 1,500 张 T2I 就写成“Formation History benchmark 已完成 2/9”。

更准确的状态机应是：

```text
planned
generated
machine_verified
visually_qa_passed
label_complete
replay_verified
split_frozen
holdout_validated
strict_eligible
benchmark_released
```

一张图只有在与其历史类别相关的必要状态全部通过后，才能计入 strict。

### 特别说明

- Part 3 当前是 generated + machine_verified，不是 strict。
- Part 1 有可用 Real pool，但 external real-domain holdout 尚未建立。
- Part 2/4/5/6/7/8/9 的 imagegen mockups 不应进入上述正式状态机，只应单独标记为 documentation assets。

## 4.15 后处理作为正交 nuisance factor 是否合理

### 当前做法

当前 overall plan 不把 JPEG、resize、blur、noise、screenshot 和平台转码定义为第十类，而是要求在九类中对称施加。

### 逻辑分析

这个修正比把 `postprocessed` 作为一个与其他历史并列的平坦类别更合理。后处理描述的是形成历史之后的观测退化，不应覆盖基础历史：

```text
base_history × postprocess_chain
```

比：

```text
history = postprocessed
```

更能回答模型在证据退化后是否仍能推断原形成状态。

### 判断

**已经对齐，而且是对初始研究计划中类别表达的合理澄清。**

### 需要补充的细节

- crop/resize 后所有 dense labels 必须同步变换。
- JPEG 后 source-copy 的“像素精确相同”不再成立，但 camera/generator lineage 不应因此被错误改写。
- 应区分构造期操作和评测期 nuisance，避免把某些类别只用一种 JPEG 质量生成。
- postprocess chain 的参数分布在各 history 中应对称，holdout 组合必须在生成前冻结。

## 4.16 文献定位与 baseline 前置任务是否被忽略

### 上位要求

研究计划把文献和分类备忘录列为 Phase 1，要求明确比较 Huh/self-consistency、EXIF 方法、AI 检测、编辑定位和现代生成编辑 benchmark，并能说明 Formation History 不只是它们的重命名。

### 当前实施文件的情况

九类数据计划和进度报告主要集中于数据建设，没有记录：

- 文献分类备忘录是否完成；
- baseline 代码和评测适配是否完成；
- 哪些现有方法可以同时对 `G` 与 `S` 评分；
- 哪些 baseline 只能作为图像级 real/AI 参照；
- 新问题是否已经暴露现有方法的系统性盲点。

这些工作可能存在于其他文件，但从当前审查材料中无法确认。

### 判断

**属于未证明已完成的前置依赖。** 如果实际上尚未做，应优先于大规模 Part 7–9 数据扩展。

### 最低交付物

一张方法对比表，至少包含：

| 方法类别 | 测试输入 | 训练监督 | 图像级输出 | dense 输出 | 更接近 `G` 还是 `S` | 是否估计 `R` | 是否依赖外部元数据 |
|---|---|---|---|---|---|---|---|

这张表将直接决定 baseline 适配和论文主张，避免在数据全部生成后才发现缺少可比较的评估对象。

## 5. 当前路线中应保留的部分

以下方向没有偏离，不应因为本报告的批评而回退：

1. 保留 full Real/T2I pools，同时把 semantic matched subset 限定为诊断用途。
2. 不把 Qwen 或低阶 probe 当作自动淘汰数据的唯一门槛。
3. 对重复、路径、metadata、manifest 和 lineage leakage 使用硬 gate。
4. Part 4/5 共用源图、模型和 strength 分布。
5. Part 6 要求显式 mask 和 mask 外像素一致性。
6. Part 2/7/8/9 使用确定性 compositing，而不是要求生成模型“看起来像拼接”。
7. 保存 source masks、blend boundary、z-order、transform chain 和 replay 信息。
8. 将 postprocessing 作为与 history 正交的 nuisance factor。
9. 把当前 27 张 pilot 排除在 strict 训练数据之外。
10. 对当前状态保持“strict 0/9、外部泛化未闭环”的诚实口径。

## 6. 建议的修正版实施路线

## 6.1 Stage R0：冻结研究与标签协议

### 工作内容

- 冻结九类互斥判定顺序。
- 明确未覆盖历史的排除或兼容策略。
- 定义 `constructed_history_label` 与 `compatible_history_set`。
- 定义所有 label-observation masks。
- 明确 T2I 的 `S=undefined`，而不是 `S=0`。
- 明确 inference input 为 final RGB only。

### 退出条件

- 任一正式样本都能通过确定性规则得到一个 hard label 或 compatible set。
- 不存在“同一样本可任意归入两个 hard class”的情况。
- 未知和未定义标签不会进入 loss 或指标分母。

## 6.2 Stage R1：实现统一 schema、双视图和确定性 fixtures

### 工作内容

- 实现 `formation_sample_v1`。
- 保留 native final、standardized view、MLLM view 和 postprocess variants。
- 实现 mask、alpha、transform、z-order、blend 和 replay。
- 先用少量手工可验证的 deterministic fixtures 做单元测试。
- 冻结 lineage、generator/editor/camera/operation/semantic/resolution/postprocess splits。

### 退出条件

- replay 输出与预期像素一致。
- mask 和 dense labels 的坐标变换可自动验证。
- 同一 lineage 不跨 split。
- 测试 dataloader 无法读取构造 sidecar。

## 6.3 Stage R2：构建每类约 50 个严格 smoke 样本

### 核心设计

优先完成六类：

```text
real
real_splice
text_to_image
i2i_global
i2i_global_local_semantic
inpaint_pixel_local
```

Part 4/5/6 必须采用 matched-family 设计。Part 5 和 Part 6 必须使用相同语义操作和 ROI。

### 退出条件

- 视觉 QA 通过。
- 编辑操作确实发生。
- Part 4 内容保持；Part 5 全图重采样、局部 `S`；Part 6 mask 外像素保持。
- 每个样本的 `C/G/S/R` 标签可由构造记录自动获得或明确 mask 掉。

## 6.4 Stage R3：立即运行 baseline 压力测试

### 至少包含

- real/AI 图像级检测器；
- 操纵定位模型；
- inpainting 定位模型；
- self-consistency/相机证据 baseline；
- 低分辨率语义模型；
- 仅取证流的简单模型。

### 关键问题

- 定位器是在预测 `S`、`G`，还是二者都不是？
- real/AI 检测器是否把 Part 6 的整张图判成真实，而漏掉局部生成区域？
- 检测器是否在 Part 5 中只标出语义 ROI，却漏掉全图重采样？
- `R` baseline 能否区分 real 与 real splice，但无法区分 Part 4/5？

### Go/No-Go 逻辑

如果现有 baseline 没有表现出计划预言的系统性混淆，应先重新审查科学命题和数据构造，而不是直接扩充到数千张。

## 6.5 Stage R4：扩到六类各 500 strict，并训练第一个形成分解模型

### 第一版模型范围

```text
shared encoder
history posterior H
C/G/S dense heads
sampled R head
posterior calibration and abstention
```

不要在第一版同时追求完整 DAG 恢复、复杂 MLLM adapter、自由文本解释和所有复合历史。

### 退出条件

- 在 paired Part 5/6 上分别提高 `G` 与 `S` 的识别，而不是只提高类别准确率。
- 对 held-out editor/generator 做诚实报告。
- 报告 strict accuracy、compatible accuracy、calibration 和 selective risk。
- 与简单 baseline 相比，改进来自结构化形成监督，而不是 generator shortcut。

## 6.6 Stage R5：在核心命题通过后扩展 Part 7/8/9

### 工作内容

- Part 7/8 使用 paired design，只交换 camera/generator 的前景和背景角色。
- Part 9 限定 3–5 个可见独立来源实例。
- 完整记录 physical mixed boundary。
- 使用层级或兼容评估处理视觉不可识别的复合类别。

### 退出条件

- 类别互斥规则无冲突。
- 所有可见来源都有实例 mask 和类型。
- replay 可复现。
- 新类别增加的是来源实例推理能力，而不是只增加边界伪影。

## 6.7 Stage R6：鲁棒性、外部域和论文级验证

### 工作内容

- generator/editor/camera/dataset/operation/semantic/resolution/postprocess holdouts；
- native、standardized、low-pass、high-pass 和 crop/zoom 消融；
- 后处理强度分层；
- compatible history 与拒答评估；
- 论文失败案例面板。

### 退出条件

- 核心结论不依赖一个生成器或一个相机数据集。
- 论文能区分模型预测的是 `C/G/S/R` 中哪一种证据。
- 强后处理下允许不确定性上升，而不是强迫输出虚假确定标签。

## 7. 优先级清单

### P0：继续批量构造其他类别之前必须完成

1. 冻结九类互斥规则和未覆盖历史处理方式。
2. 完成 `formation_sample_v1` 与 label-observation masks。
3. 修正 T2I 的 `S`：只能是 undefined/未观察，不能与 low 混用。
4. 保留 native final RGB，停止把 1024×768 JPEG 当成唯一正式图。
5. 冻结 split 和所有 holdout 维度。
6. 为 Part 5/6 设计相同操作、相同 ROI 的 matched families。

### P1：扩展到 500 strict 前完成

1. 建立每类约 50 个严格 smoke 样本。
2. 运行 baseline 压力测试。
3. 建立兼容历史、校准和 selective-risk 评测。
4. 获取至少第二个真实相机数据集，或明确当前阶段只有 controlled IID、没有 dataset holdout。
5. 把 27 张 imagegen 样例正式改称 visual mockups，不用于管线验收。

### P2：Part 7–9 前完成

1. 训练第一个六类形成分解模型。
2. 完成 go/no-go 评审。
3. 证明结构化 `C/G/S/R` 监督确实揭示 baseline 的系统性盲点。
4. 冻结复合类别的双源/多源判定规则和 physical boundary 标签。

## 8. 最终判断

本次审查的最终结论分为三层：

### 研究对象层

没有偏离。当前目标仍是仅从最终 RGB 推断形成历史，而不是验证外部来源链。数据构造期保存 source graph 是必要监督，不是另一个项目的研究目标。

### 数据与标签层

部分对齐。source graph、mask、lineage、holdout 和 shortcut gates 的方向正确；但 native 分辨率、label-observation mask、compatible history 和类别互斥规则必须在批量生成前补齐。

### 实验路线层

已经出现实质偏离。当前把过多资源串行投入 Real/T2I 完善，核心 Part 4/5/6 的严格反事实设计仍为空；同时第一版 Formation History 模型被推迟到九类扩展之后。这种顺序不能高效检验原科学假设。

因此，建议立即将主线改为：

```text
标签与 schema 冻结
→ 50 组严格 matched pilot
→ baseline 压力测试
→ 六类各 500 strict
→ 第一版形成分解模型与 go/no-go
→ Part 7/8/9
→ 外部域和鲁棒性
```

已有 1,500 张 T2I v2 不需要废弃；它应作为并行完善的数据资产，而不是继续支配 Formation History 的主实施顺序。
