# Formation History 九类数据整体建设计划

日期：2026-07-20  
适用范围：`formation_history_research_plan_zh.md` 与 `formation_history_computational_method_zh.md` 中定义的九类形成历史

## 1. 当前判断

最新 RAISE + T2I 数据可作为 **受控开发池**，但还不能称为最终 benchmark。

> 对当前 Real-guided T2I 阶段的口径修正：7,844 张 decoded-RGB 去重后的 Real 是完整参考池；
> 1,262 + 1,262 只属于 `semantic_matched_diagnostic_subset`。它不再作为默认训练清单、
> prompt 分布参考或有效数据准入标准。

| 审计项 | 结论 | 依据 |
|---|---|---|
| 文件、格式、元数据、路径 | 通过 | 两类统一为 1024 x 768 JPEG；硬错误与路径泄漏为 0；路径探针接近随机 |
| Qwen cluster 配平 | 诊断子集满足构造目标 | matched diagnostic subset 在 `split x cluster x label` 中精确配平 |
| 内容与风格差异 | 诊断指标较高 | matched diagnostic test 的 Qwen 线性探针 BA=0.8077、AUC=0.9077；不是硬退出条件 |
| 低阶视觉差异 | 需要后续拆解 | matched diagnostic low-complexity probe BA=0.6538、AUC=0.7676；不是硬退出条件 |
| 跨相机、跨生成器泛化 | 未测试 | 三个相机型号和五个生成器都混入现有 train/validation/test |
| formation history 九类覆盖 | 未完成 | 目前只有 `real` 和 `text_to_image` 两类进入 detector-ready 阶段 |

因此，当前主数据应使用完整 Real/T2I pools，并通过 sampler 或 class-weighted loss 处理类别数量差异。
matched diagnostic subset 只用于 shortcut diagnosis、受控比较与消融，不能单独支撑
“模型学到了 formation history，而不是数据来源”的论文结论。

## 2. 对最新 RAISE 处理的复核

### 合理的部分

- 清除了 309 组解码 RGB 完全重复的 RAISE 图像，并保留排除清单。
- 最终文件规格一致，且清除了 EXIF 等明显技术 shortcut。
- matched diagnostic subset 每类 1,262 张，split 内类别平衡，产物和 manifest 可追溯。
- 使用 Qwen3-VL 重做语义提取，比沿用旧 prompt cluster 更符合当前目标。
- 同时保留 full pools 与 matched diagnostic subset，且默认训练不再读取后者。

### 必须修正的解释

1. `cluster-only` 探针恰好为 0.5 不是独立证据。matched diagnostic subset 本来就是按 `split x cluster x label` 精确配平得到的，因此该结果是构造的直接后果。
2. Qwen embedding 探针在 controlled test 上 BA=0.8077、AUC=0.9077，说明 cluster 内仍有明显可分的语义、构图或生成器风格信号。不能把这项风险只写成“保留低阶视觉风险”。
3. low-complexity probe 的 BA=0.6538、AUC=0.7676 也高于可接受的 shortcut 水平。RAISE 多数经历大尺寸 3:2 图像的中心裁剪与缩放，而 T2I 多数接近原生 1024 x 768，预处理历史本身可能与标签相关。
4. controlled test 仍是同域测试，不是 domain holdout。它不能回答对未知相机、未知真实数据集或未知生成器是否泛化。
5. 旧 full weighted pool 的逐 cluster 权重只保留为诊断视图；默认 full-pool 清单只使用类别平衡权重。
6. matched diagnostic subset 只覆盖 64 个 Qwen clusters 中的 62 个和 184 个 caption anchors，应明确这是可匹配支持集，不是 RAISE 的完整语义支持。

## 3. 九类正式定义

1. `real`：相机形成的真实照片。
2. `real_splice`：两个或更多独立真实照片来源的拼接。
3. `text_to_image`：从文本或噪声直接生成整图。
4. `i2i_global`：对整张源图进行 image-to-image 重生成，不引入有意语义变化。
5. `i2i_global_local_semantic`：整图重生成，同时在局部引入有意语义变化。
6. `inpaint_pixel_local`：只在 mask 内生成或编辑，mask 外保留源像素。
7. `real_background_ai_insert`：真实背景中合成一个独立生成的 AI 前景来源。
8. `ai_background_real_insert`：AI 背景中合成一个独立真实前景来源。
9. `multi_source_composite`：至少三个独立来源构成的多源合成。

`JPEG`、resize、blur、noise、screenshot 等后处理不是第十类。它们是与九类正交的 nuisance factor，应在各类中对称抽样。

## 4. 所有 part 共用的数据协议

### 4.1 当前 Real/T2I 的数据池角色

- `full_real_pool`：全部 7,844 张有效 Real，是语义参考和训练池，不按 T2I 分布删减。
- `full_t2i_pool`：全部通过质量检查的 T2I；缺口通过 prompts、补生成和替换修正。
- `semantic_matched_diagnostic_subset`：当前 1,262 + 1,262，只用于诊断和消融。
- `external_holdout`：按相机、真实数据集、生成器或编辑器完全隔离，只用于最终泛化测试。

### 4.2 每张图必须保存的 provenance

- `history_label`、唯一 `sample_id`、所有源图 ID 与不可变哈希。
- 形成图 `source_graph`：节点表示真实源、生成源和中间图，边表示生成、编辑、拷贝、合成与后处理。
- 模型、版本、prompt、negative prompt、seed、采样参数、编辑强度和 mask。
- `A_i` 来源实例分配、`C_i` camera 概率、`G_i` generator 概率、`Smap_i` 语义变化概率，以及 `R_ij` 同源关系。
- 对存在源图的操作，另存 source-copy/resample mask；对合成操作，另存 blend boundary mask。
- 逐像素 source attribution、z-order、blend/feather 参数和完整 transform chain。
- 语义标注版本、split、生成批次、代码版本和 lineage group。

### 4.3 Split 协议

- `controlled_iid`：已知域内按 lineage 分组切分，用于开发和消融。
- `generator_holdout`：至少一个生成器/编辑器完全不进入训练。
- `camera_dataset_holdout`：至少一个真实数据集或相机家族完全不进入训练。
- `postprocess_holdout`：预留未见 JPEG/resize/screenshot 组合测试鲁棒性。
- 同一源图及其所有衍生图必须属于同一个 split，防止 source leakage。

### 4.4 统一 shortcut gates

| Gate | 建议退出条件 |
|---|---|
| 完整性 | 坏图、重复图、source leakage、manifest/file mismatch 均为 0 |
| 技术 shortcut | 文件/路径/metadata 的结构检查为硬控制；path probe 数值仅作诊断 |
| 粗语义分布 | 完整 Real 引导高层类别覆盖与 T2I prompt quota；不要求主池逐 cluster 配平 |
| 冻结语义探针 | Qwen3-VL + SigLIP/DINO 等只作 diagnostic indicators；报告原始 BA/AUC 与分层结果 |
| 低阶视觉探针 | 只作颜色、亮度、饱和度、构图或预处理差异诊断；较高结果触发干预分析而非自动淘汰数据 |
| 加权池 | 报告 min/max、ESS、weighted JS/TV，并验证 sampler 的实测采样频率 |
| 人工巡检 | 每类至少 `min(200, 5%)`，覆盖模型、mask、编辑类型和极端权重样本 |
| 统计不确定性 | 所有关键 probe 和最终 detector 指标报告 bootstrap 95% CI |

Probe 阈值只用于标记诊断优先级，不作为当前 Real/T2I 数据的强制通过或失败条件。损坏、重复、
manifest/file mismatch、metadata 泄漏和跨 split lineage 泄漏仍是硬完整性条件。

## 5. 每个 part 的 overall plan

### Part 1: `real`

**当前状态：部分完成。** RAISE 有 7,844 张去重后的 full 样本；其中 1,262 张只在 matched diagnostic subset 中参与与 T2I 的严格配对。来源集中于 Nikon D40、D7000、D90。

**计划：** 冻结完整 7,844 张 RAISE 版本作为一个真实域；后续域扩展不属于本次修正。训练抽样从完整池轮换，不设置通过 semantic matching 删除 Real 的规模目标。

**退出条件：** 去重与 lineage 审计通过；相机/数据集分类探针可报告但不得与 history label 完全共线；未知相机与未知真实数据集测试集被冻结。

### Part 2: `real_splice`

**当前状态：未建设。**

**计划：** 每个样本使用至少两个独立真实源，覆盖硬粘贴、feather、色彩匹配和光照 harmonization 多个难度层级。保存前景/背景 source masks、几何变换、blend 参数及来源相机。候选目标 750，strict 目标至少 500。

**退出条件：** 源图跨 split 隔离；拼接边界难度分布可控；相机型号组合不与 split 或标签绑定。

### Part 3: `text_to_image`

**当前状态：生成完成、验收未完成。** 新 T2I v2 已在 SS420H 上完成五个生成器共 1,500 张，
机器结构/哈希验证为 0 error、0 decoded-pixel duplicate；1,500 张仍全部为 `qa_status=review`。
旧 v1 的 1,262 张 matched diagnostic T2I 只属于诊断子集。Qwen 和低阶探针结果只作诊断。

**计划：** 以完整 7,844 张 Real 的人工高层类别比例制定 prompt quotas。Cluster 8/21/27 已通过
detector-facing Real representatives 完成人工复核；新建独立 T2I v2 并完整生成 1,500 张，category
目标依次为 animals 136、architecture 412、indoor 36、landscapes 513、night 24、objects/food 107、
long-tail 10、people/public activities 77、streets/urban 169、transportation 16。旧 v1 在 v2 完成
QA、embedding 回验和完整性检查后再归档或删除，不把 strict subset 扩大作为目标。

**退出条件：** 主要高层类别大致覆盖完整 Real 分布，缺失类别已通过补生成处理，结构性质量控制通过；probe 结果完整报告并用于诊断，不作为自动退出门槛。

### Part 4: `i2i_global`

**当前状态：未建设。**

**计划：** 从 real strict 候选按语义分层抽源图，使用至少三种 i2i 模型、每种多个 strength 生成整图重采样版本。要求内容和主体身份尽量不变，人工排除明显语义改变样本。标签应为全图 `G_i` 高、`C_i` 低、`Smap_i` 低，并保存源图与输出的配对关系。候选目标 1,500，strict 目标至少 1,000。

**退出条件：** 内容保持指标与人工审核通过；编辑器 holdout 存在；不得通过尺寸、文件编码或固定 strength 识别类别。

### Part 5: `i2i_global_local_semantic`

**当前状态：未建设。**

**计划：** 与 Part 4 共享源图、模型和 strength 分布，但 prompt 明确要求局部语义变化，如增加、删除、替换物体或改变属性。输出仍是整图重采样，因此全图 `G_i` 高，只有语义变化 ROI 的 `Smap_i` 高。候选目标 1,500，strict 目标至少 1,000，并按 edit taxonomy 与 ROI 面积分层。

**退出条件：** 人工确认局部语义变化真实发生；Part 4/5 在模型、strength、文件处理上匹配；不能只靠 prompt 模板或 ROI 大小区分类别。

### Part 6: `inpaint_pixel_local`

**当前状态：未建设。**

**计划：** 在 real 源图上建立对象增加、删除、替换、属性改变和背景修补五类编辑；mask 面积分为小、中、大三档，并包含规则/不规则边界。mask 外像素在进入统一 detector transform 前必须与源图精确一致；mask 外应为 `C_i` 高，mask 内主要为 `G_i` 与 `Smap_i` 高。候选目标 1,500，strict 目标至少 1,000。

**退出条件：** mask 外像素一致性检查通过；边界、mask 大小和编辑类型配平；至少一个 inpainting 模型 holdout。

### Part 7: `real_background_ai_insert`

**当前状态：未建设。**

**计划：** 先独立生成具有透明或可分割边界的 AI 前景资产，再合成到真实背景，记录该 AI 资产为独立 source node。直接在真实背景上 inpaint 出物体应归入 Part 6，而不是本类。覆盖物体尺度、遮挡、阴影、色彩与透视匹配。候选目标 750，strict 目标至少 500。

**退出条件：** 形成图证明前景是独立生成来源；合成质量分层；与 real_splice 在边界处理和前景大小上匹配。

### Part 8: `ai_background_real_insert`

**当前状态：未建设。**

**计划：** 使用 T2I 或 i2i 全生成背景，并从独立真实图像抠取前景合成。优先与 Part 7 构建成 paired design：相近内容、前景尺度和合成参数，只交换前景/背景来源类型。候选目标 750，strict 目标至少 500。

**退出条件：** 真实前景保留可追溯相机来源；背景生成器 holdout 存在；不能通过透明边缘、分辨率或固定抠图工具识别。

### Part 9: `multi_source_composite`

**当前状态：未建设。**

**计划：** 每张图至少三个独立来源，组合真实与生成节点，并保存完整 DAG、逐源 masks、z-order 和所有 transform。先限制为 3 到 5 个来源，避免组合空间无控制膨胀；按真实/AI source 数量和重叠拓扑分层。候选目标 750，strict 目标至少 500。

**退出条件：** source graph 可自动重放；所有像素均能归属到来源或 blend 区；不存在同源伪装成多源的样本。

## 6. 实施顺序

### Stage 0：收紧现有二类基线

- 修正 RAISE/T2I 报告措辞，把它标记为 controlled development pool。
- 对 Qwen probe 增加 CI、按生成器/相机分层结果，并保持其 diagnostic indicator 定位。
- 通过对称预处理和 targeted T2I replacement 处理低阶及语义差异。
- 建立 camera/dataset holdout 与 generator holdout。

### Stage 1：六类 MVP

先完成 `real`、`text_to_image`、`i2i_global`、`i2i_global_local_semantic`、`inpaint_pixel_local`、`real_splice`。这六类足以测试核心的 `A/C/G/S/R` 表达和整图重采样与像素局部编辑的差别。每类至少 500 个 strict 样本后再训练多类 baseline。

### Stage 2：补齐三类复合来源

完成 `real_background_ai_insert`、`ai_background_real_insert`、`multi_source_composite`，重点验证 source graph、`A_i/R_ij` 与独立的 blend boundary mask。

### Stage 3：鲁棒性矩阵

在所有九类上正交施加 JPEG、resize、blur、noise、screenshot 和社交平台转码；同时执行 generator、camera dataset 和 postprocess holdout。

### Stage 4：最终模型与论文评估

只有在九类数据通过完整性与 shortcut gates、外部 holdout 冻结之后，才进行最终 detector 训练、形成图后验评估、区域级 `A/C/G/S/R` 评估和消融。

## 7. 当前完成度总览

| Part | 数据状态 | Shortcut 状态 | 外部泛化状态 | 下一步 |
|---|---|---|---|---|
| real | 部分完成 | 技术通过，低阶/域偏差未闭环 | 未测试 | 增加真实域并做相机/数据集 holdout |
| real_splice | 0 | 未开始 | 未开始 | 建双真实源 source graph |
| text_to_image | v2 生成完成、QA 未完成 | 待用 v2 重跑语义和低阶诊断 | 未测试 | 1,500 张视觉 QA、embedding 回验、v2 manifest + generator holdout |
| i2i_global | 0 | 未开始 | 未开始 | 建配对整图重采样管线 |
| i2i_global_local_semantic | 0 | 未开始 | 未开始 | 建局部语义编辑 taxonomy |
| inpaint_pixel_local | 0 | 未开始 | 未开始 | 建 mask 与像素一致性管线 |
| real_background_ai_insert | 0 | 未开始 | 未开始 | 建独立 AI 前景合成管线 |
| ai_background_real_insert | 0 | 未开始 | 未开始 | 与 Part 7 做 paired design |
| multi_source_composite | 0 | 未开始 | 未开始 | 最后扩展至多源 DAG |

从“有可运行数据”看，目前完成了 2/9 类的初版；从“能支撑最终 formation history 结论”看，9/9 类都还没有完成外部泛化闭环。

九类各 3 张视觉 pilot、T2I v2 实时核验结果与后续实施顺序见
`formation_history_9part_implementation_progress_report_zh.md`。
