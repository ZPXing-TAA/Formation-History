# Shortcut 风险与规避规则 v1

计划版本：2026-07-04  
适用项目：AIGC Detection / Provenance chain  
定位：专门回答“模型可能学到哪些错误捷径，以及数据构建阶段必须如何规避”  
关联文件：

1. [`AIGC_provenance_chain_training_set_construction_protocol.md`](../../provenance_foundation/AIGC_provenance_chain_training_set_construction_protocol.md)
2. `concrete_camera_capture_plan_zh.md`
3. `digital_file_export_concrete_plan_zh.md`
4. `ai_generated_concrete_plan_zh.md`
5. `screenshot_native_root_plan_zh.md`
6. `downstream_provenance_stage_plan_zh.md`
7. `july_completion_timeline_conclusion_zh.md`

## 0. 先给结论

“规避所有可能的 shortcut” 在工程上不能理解成“保证模型绝不会学到任何偏差”，因为总会有未观察到的泄漏路径。正确目标是：

1. 系统性枚举已知 shortcut 通道。
2. 在数据构建时主动消除可避免的泄漏。
3. 对无法完全消除的偏差做显式记录、显式分层和显式评测。
4. 在 release freeze 前做 shortcut audit，而不是只做样本数量统计。

本项目最危险的 shortcut 不在“图像是否好看”，而在下面四类：

1. `split / lineage leakage`
2. `source / event / format / device / generator` 的强绑定
3. detector-facing 元数据、路径、命名、UI 外壳等非目标信息泄漏
4. 某类 event 只伴随某种强视觉副作用，导致模型学到的是副作用而不是 provenance event

因此，本文件的核心任务不是定义更多样本，而是定义一套 **禁止模型利用假信号投机取巧** 的规则。

## 1. 什么叫 shortcut

本文件把 shortcut 定义为：

> 模型没有学习目标中的 provenance evidence，而是利用标签外部的便宜信号，在训练集上获得表面正确、但在换设备、换模型、换软件、换内容域或换 split 后不稳定的预测能力。

典型例子：

1. “PNG 大概率是 screenshot/AI/export”
2. “某种锐化纹理大概率来自 iPhone 17 Pro”
3. “某个 prompt family 只出现在某几个 generator 上”
4. “某个文档模板在 train 和 test 都出现过”
5. “看到微信窗口边框就预测 screenshot”
6. “读文件名、目录名、manifest 字段就知道标签”

这些都不是模型真正理解 provenance chain。

## 2. 总体防线

所有 shortcut 规避动作都应落到以下五层防线：

| 防线层 | 作用 | 目标 |
|---|---|---|
| `collection design` | 在采集设计时打散来源和标签绑定 | 不让偏差被写进数据分布 |
| `manifest and split` | 在 lineage 层切分 | 不让 train/val/test 漏到一起 |
| `detector-facing sanitization` | 清理非视觉或非目标提示 | 不让模型偷看答案 |
| `audit reports` | 用统计和 baseline 检查 shortcut | 量化偏差是否可被利用 |
| `held-out evaluation` | 在未见设备/软件/模型上测泛化 | 验证模型是否真学到目标证据 |

## 3. 全局硬规则

以下规则不依赖某一类 root 或某一个 event，属于全局硬约束。

### 3.1 detector-facing 文件不得泄漏审计信息

禁止直接进入模型输入或训练管线的信息：

1. 文件名中的 `device_id`、`generator_id`、`event_type`
2. 目录名中的 `train`, `test`, `platform`, `camera`, `ai_generated`
3. manifest sidecar
4. registry sidecar
5. C2PA、XMP、内部审计字段
6. 路径中带语义的 batch 名称
7. operator id、日期批次、平台账号标识

必须执行：

1. detector-facing 图像文件统一改成无语义 ID。
2. 训练 dataloader 默认只读图像字节，不读 sidecar。
3. metadata-aware 研究必须和 image-only 研究严格隔离。

### 3.2 split 必须在 root lineage 层完成

禁止：

1. 先切单图，再让 child 跟着飘。
2. 同一 root lineage 的不同 child 落到不同 split。
3. 同一人物、同一文档、同一 prompt group、同一 UI template 跨 split。

必须执行：

1. 先聚类 lineage，再切 split。
2. split 后才允许正式 production child 入库。
3. 任何 `pre_split_technical_run` 不得直接进入 release。

### 3.3 不允许单一来源变量决定标签

以下变量都不能天然变成标签代理：

1. `device_id`
2. `generator_id`
3. `renderer_id`
4. `format`
5. `resolution bucket`
6. `prompt_language`
7. `source family`
8. `screenshot_path`
9. `platform_path`

必须执行：

1. 所有正式统计都输出这些变量与标签的交叉表。
2. 一旦发现某变量几乎决定某标签，就必须补样本或重配额。

## 4. Shortcut 风险总表

| shortcut_id | 名称 | 风险级别 | 本项目当前敏感度 |
|---|---|---:|---:|
| `SC-01` | 文件名/路径/manifest 泄漏 | very high | very high |
| `SC-02` | lineage/split 泄漏 | very high | very high |
| `SC-03` | root source 与 label 强绑定 | very high | very high |
| `SC-04` | device / sensor / ISP 指纹 | high | very high |
| `SC-05` | generator / model 风格指纹 | high | very high |
| `SC-06` | renderer / export pipeline 指纹 | high | high |
| `SC-07` | format / codec / metadata retention | high | very high |
| `SC-08` | resolution / aspect ratio | high | high |
| `SC-09` | 内容域偏斜 | high | very high |
| `SC-10` | prompt family / prompt language | high | high |
| `SC-11` | UI chrome / watermark / app shell | high | high |
| `SC-12` | transformation intensity 偏斜 | high | very high |
| `SC-13` | event 与 parent source 强耦合 | very high | very high |
| `SC-14` | recapture path/打印/显示设备固定痕迹 | medium-high | high |
| `SC-15` | temporal / batch / operator / location 偏差 | medium-high | medium-high |
| `SC-16` | reject/reserve/QA 流程偏差 | medium | medium-high |
| `SC-17` | claim text / auxiliary channel 泄漏 | medium | medium |
| `SC-18` | evaluation slice 过于匹配训练分布 | very high | very high |

下面逐项展开。

## 5. 逐项详细分析

### 5.1 `SC-01` 文件名、路径、manifest、registry 泄漏

**风险来源**

1. 图像文件名带 `camera`, `ai`, `screenshot`, `platform`
2. 路径带 `generator_id`, `device_id`, `round_id`
3. dataloader 读取 sidecar 或 JSON
4. manifest 与图像一同打包进训练输入

**模型会怎么利用**

模型不需要看图，只要看路径或辅助字段就能猜标签。

**为什么本项目高风险**

本项目 registry 很多，命名非常结构化，极容易在工程接线时被无意暴露。

**必须规避规则**

1. detector-facing 图像重命名为随机无语义 ID。
2. release 路径不允许带 source/event 含义。
3. 训练代码审计：确保不读取 sidecar。
4. claim channel 或文本辅助通道单独做 leakage audit。

**必须出的 audit**

1. metadata-only baseline
2. path-only baseline
3. claim-only baseline

如果这些 baseline 显著高于随机水平，则 release 不通过。

### 5.2 `SC-02` lineage / split leakage

**风险来源**

1. 同一 `capture_group_id` 跨 split
2. 同一 shot card 的 `S01-S10` 跨 split
3. 同一人物/文档/测试图跨 split
4. 同一 `prompt_group_id` 或 `seed_sweep_group` 跨 split
5. 同一 `source_package_hash` 跨 split
6. 同一 screenshot template / UI mock / chat mock 跨 split

**模型会怎么利用**

模型见过 train 中的近邻内容，在 validation/test 中只需记忆而不是泛化。

**为什么本项目高风险**

本项目天然有大量强相关近邻：

1. camera slot 序列
2. prompt seed sweep
3. 同一 source instance 多导出
4. 同一 parent 的多 child

**必须规避规则**

1. root lineage 先聚类，再切 split。
2. child 永远继承父 split。
3. 不允许“补数量时临时跨 split 挪样本”。
4. 每个 root source 都定义自己的 lineage group 规则。

**必须出的 audit**

1. `no root_source_id crosses splits`
2. `no near-duplicate root group crosses splits`
3. `no derivative parent hash occurs in more than one split`
4. perceptual duplicate scan

### 5.3 `SC-03` root source 与 label 强绑定

**风险来源**

例如：

1. AI-generated root 主要承担某些 child event
2. camera root 主要承担另一批 child event
3. screenshot root 只出现在某类 evaluation

**模型会怎么利用**

模型学“来源 = 标签代理”，而不是学 chain event。

**错误规则例子**

1. “看起来像 screenshot 就猜 `N`”
2. “看起来像相机图就更可能有 local retouch”
3. “排版很规整就更可能是 export”

**必须规避规则**

1. `R`, `C`, `M`, `A`, `S`, `G`, `N` 必须跨多种 root source 出现。
2. 同一 event 不能只绑定某一来源。
3. downstream parent sampling 必须按 root source 分层。

**必须出的 audit**

1. `event_type × root_source` 交叉表
2. 按 root source 分组的 event classifier 性能
3. leave-one-root-source-out 或 source-balanced subset

### 5.4 `SC-04` device / sensor / ISP 指纹

**风险来源**

1. Apple / Samsung / Huawei / vivo 的 ISP 风格不同
2. Nikon / Hasselblad 的噪声和色彩不同
3. 某些 scene family 主要由某些设备拍
4. 某些 child event 主要从某些设备父样本派生

**模型会怎么利用**

模型记住设备风格，然后把设备风格当标签提示。

**为什么本项目尤其要警惕**

你们主动追求 sensor 和 ISP 多样性，这本身是对的，但如果配额和父样本抽样做得不好，就会把“设备多样性”变成“设备决定标签”。

**必须规避规则**

1. 每个 `scene_family` 必须跨多设备覆盖。
2. 每个 `device_id` 都要进多类 downstream workflows。
3. 不能让某类 card 或某类场景只由少数设备负责。
4. 后续评估必须做 held-out device slice。

**必须出的 audit**

1. `label × device_id`
2. `scene_family × device_id`
3. `event_type × device_id`
4. leave-one-device-out performance

### 5.5 `SC-05` generator / model 风格指纹

**风险来源**

1. 某些 generator 占比过高
2. 某些 prompt family 只分给某几个 generator
3. 某些模型只以一种输出格式出现
4. 某些 closed API 有稳定的风格或 watermark policy

**模型会怎么利用**

模型学的是“哪个模型生成的”，不是“这个样本在 provenance 上属于什么事件”。

**必须规避规则**

1. 单一 generator family 不超过 `35%`。
2. 每个 prompt family 必须跨多个 generator family。
3. `text-heavy`, `people`, `graphic` 等视觉域不能与某一模型强耦合。
4. 模型版本漂移必须显式记录，不得把不同版本混当同一 generator。

**必须出的 audit**

1. `label × generator_id`
2. `prompt_family × generator_id`
3. seen-generator 与 held-out-generator performance

### 5.6 `SC-06` renderer / export pipeline 指纹

**风险来源**

1. HTML 一律 Chromium
2. Office 一律 LibreOffice
3. 某些导出路径总是 JPEG q=90
4. 某些 build artifact 路径带来固定边缘或色彩差异

**模型会怎么利用**

模型记住某种 renderer 残留痕迹，把它当成 root source 或 event 证据。

**必须规避规则**

1. 不要把“某 renderer”直接等同于“某标签”。
2. 后续 evaluation 要有 cross-software/algorithm slice。
3. export 路径中的 build artifact 不进入 detector-facing root。

**必须出的 audit**

1. `label × renderer_id`
2. `source_family × renderer_id`
3. cross-renderer held-out test

### 5.7 `SC-07` format / codec / metadata retention

**风险来源**

1. camera 主体是 JPEG
2. screenshot 常常是 PNG
3. AI root 可能是 PNG/WebP/JPEG
4. export root 现在是 JPEG-first
5. 平台回收时可能 strip metadata

**模型会怎么利用**

模型直接把文件格式、色彩 profile、ICC、metadata retention 当成标签。

**必须规避规则**

1. 不能让 `format` 与 `label` 一一对应。
2. 对 detector-facing 图像，metadata 默认清洗或统一化策略必须明确。
3. 不同 root source 内要尽量增加可合法实现的格式交叉覆盖。
4. PNG -> JPEG 只能是 child，不得把格式转换伪装成 root。

**必须出的 audit**

1. `label × format`
2. `root_source × format`
3. `event_type × format`
4. JPEG-only / PNG-only subset performance

### 5.8 `SC-08` resolution / aspect ratio

**风险来源**

1. camera 常见 4:3
2. screenshot 常见长屏比例
3. export 常见固定版式尺寸
4. AI root 常见固定生成尺寸桶

**模型会怎么利用**

模型只看宽高比、短边尺寸和像素密度分布就能猜来源或事件。

**必须规避规则**

1. 统计所有 root 和 child 的尺寸桶。
2. 不允许某标签只出现在极窄的尺寸范围。
3. 正式评估必须有 size-normalized subset。
4. 训练前若目标不是做来源识别，应统一 resize pipeline。

**必须出的 audit**

1. `label × aspect_ratio_bucket`
2. `label × short_edge_bucket`
3. size-only baseline

### 5.9 `SC-09` 内容域偏斜

**风险来源**

1. camera 太多真实场景、人像、街景
2. export 太多文档、表格、dashboard
3. AI 太多插画或 text-heavy
4. screenshot 太多 UI、聊天、浏览器页面

**模型会怎么利用**

模型学到的是“内容域”，而不是 provenance 证据。

**错误规则例子**

1. “看到人物就更像 camera”
2. “看到大段文字就更像 export/AI”
3. “看到聊天气泡就更像 screenshot”

**必须规避规则**

1. 同一视觉域要跨多个 root source 出现。
2. 非 AI conventional edit hard negatives 必须足够多，防止“edited equals AI”。
3. semantic-matched 对照集必须存在。

**必须出的 audit**

1. `root_source × visual_domain`
2. `event_type × visual_domain`
3. semantically matched subset test

### 5.10 `SC-10` prompt family / prompt language

**风险来源**

1. 某些 prompt family 只用中文或只用英文
2. 某些语言主要由某些 generator 承担
3. text-heavy 样本集中在少数模型和 prompt family

**模型会怎么利用**

模型学语言分布、字体排版或文本密度，而不是 AI provenance。

**必须规避规则**

1. `prompt_language × generator × prompt_family` 不能强绑定。
2. 中英混排要跨多个模型出现。
3. 文本密集场景不能只来自一两个中文强模型。

**必须出的 audit**

1. `prompt_family × prompt_language × generator_id`
2. text-heavy held-out subset

### 5.11 `SC-11` UI chrome / watermark / app shell

**风险来源**

1. 浏览器标签栏、状态栏、滚动条
2. 微信/QQ 截图工具边框
3. 系统通知栏、时间、电量
4. 平台 watermark、下载按钮、页面外壳

**模型会怎么利用**

模型只要看到 UI 外壳就能猜 screenshot 或平台路径。

**必须规避规则**

1. 控制哪些 UI chrome 是合法信号，哪些是 accidental artifact。
2. 若目标是检测 screenshot root，本身允许存在截图机制特征；但不能让某个 OS 外壳独占某类标签。
3. 对 recapture，禁止通知栏或弹窗遮挡内容。

**必须出的 audit**

1. visible UI chrome 标注统计
2. OS/browser/app path 分层评测

### 5.12 `SC-12` transformation intensity 偏斜

**风险来源**

1. `local_ai_edit` 总是强改动
2. `manual_local_retouch` 总是轻改动
3. `global_ai_regeneration` 总是极强风格变化
4. `splicing/compositing` 总是低质量边缘

**模型会怎么利用**

模型学改动强度，而不是学 event 类型。

**必须规避规则**

1. 每个 event 要覆盖弱、中、强三个强度层。
2. `manual_local_retouch` 不能永远是“几乎看不见”。
3. `local_ai_edit` 不能永远是“大面积平滑”。
4. `splicing/compositing` 不能只做劣质抠图。
5. `global_ai_regeneration` 不能只做极端风格迁移。

**必须出的 audit**

1. event intensity registry
2. `event_type × intensity_bucket`
3. human QA spot-check

### 5.13 `SC-13` event 与 parent source 强耦合

**风险来源**

例如：

1. `local_ai_edit` 只在 camera 上做
2. `digital_recompression` 主要在 AI root 上做
3. `native screenshot child` 主要从 export root 派生

**模型会怎么利用**

模型把 parent source 当成 event 代理变量。

**必须规避规则**

1. 每个主要 event 都要跨多个 parent source。
2. parent sampling 必须按 `root_source`、`device/generator/renderer` 分层。
3. 不允许某个 event 的父样本来自单一分支。

**必须出的 audit**

1. `event_type × parent_root_source`
2. `event_type × parent_device_or_generator`

### 5.14 `SC-14` recapture path / 显示器 / 打印 / 扫描固定痕迹

**风险来源**

1. 同一显示器反光模式固定
2. 同一打印机纸张纹理固定
3. 同一扫描路径自动增强固定
4. 同一房间照明固定

**模型会怎么利用**

模型记住设备或房间痕迹，而不是 carrier transformation。

**必须规避规则**

1. recapture 不能只依赖单一路径。
2. 至少记录并切分设备池、位置类型、输出模式。
3. 不稳定路径只能降级 feasibility。

**必须出的 audit**

1. `event_type × recapture_path`
2. `event_type × room/location_type`
3. held-out recapture device/path test

### 5.15 `SC-15` temporal / batch / operator / location 偏差

**风险来源**

1. 某周只拍某一类场景
2. 某操作员只负责某类数据
3. 某地点只对应某些事件

**模型会怎么利用**

模型学到的是时间、地点、操作习惯带来的分布差异。

**必须规避规则**

1. 采集日程不要让某类标签只发生在某一时间块。
2. operator 不应单独绑定某个标签。
3. location_class 必须跨事件复用。

**必须出的 audit**

1. `label × batch_date`
2. `label × operator_id`
3. `label × location_class`

### 5.16 `SC-16` reject/reserve/QA 流程偏差

**风险来源**

如果某类样本更容易被 reject，而另一类样本更容易被放行，最终数据会被 QA 流程重塑。

**模型会怎么利用**

模型看到的是“被 QA 偏好过的干净样本”，而不是真实分布下的 event。

**必须规避规则**

1. reject 原因要结构化记录。
2. 不同来源、不同 event 的 reject rate 要可比。
3. 不能只把最干净的某类样本留下。

**必须出的 audit**

1. `reject_reason × root_source`
2. `reject_reason × event_type`
3. accepted vs rejected distribution delta

### 5.17 `SC-17` claim / auxiliary channel 泄漏

**风险来源**

后续如果引入 claim text、caption、OCR、平台说明文本或其他辅助通道，很容易把 provenance 直接说出来。

**必须规避规则**

1. claim-only baseline 必做。
2. 文本中不得直接出现 source identifiers、platform names、event names。
3. 辅助通道若用于研究，必须单独报告 image-only 与 multimodal 差异。

### 5.18 `SC-18` evaluation slice 过于匹配训练分布

**风险来源**

如果测试集只是在训练分布里重采样，分数再高也不能说明模型没学 shortcut。

**必须规避规则**

1. matched-reference test 之外，必须有 held-out slices。
2. 至少评估：
   - held-out device
   - held-out generator
   - cross-software/algorithm
   - matched-visual-domain but unseen lineage
3. bootstrap 单位使用 root lineage，而不是 derivative count。

## 6. 按 root 分支的专门风险

### 6.1 real camera capture

最容易出现的 shortcut：

1. 设备 ISP 风格
2. 同一 card/slot/人物的近邻泄漏
3. location/lighting 只绑定某些设备
4. 手机与相机分支格式和画质差异过强

必须执行：

1. `device_id × scene_family × lighting_class` 平衡抽样
2. 同一 shot card 的 `S01-S10` 不跨 split
3. 同一人物/文档 source group 不跨 split
4. downstream parent assignment 不按设备固定

### 6.2 born-digital file export

最容易出现的 shortcut：

1. 版式规整 = export
2. LibreOffice/Chromium 固定输出风格
3. 文档页固定白边、固定尺寸、固定 JPEG q=90
4. HTML social-post mock 与 screenshot root 的界面混淆

必须执行：

1. export root 与 screenshot root 在视觉域上要有交叉，但 acquisition path 明确不同。
2. 不使用真实平台 UI，避免“平台外壳 = label”。
3. build artifact 不进入 detector-facing root。
4. 后续评估要做 export vs screenshot confusion slice。

### 6.3 AI-generated root

最容易出现的 shortcut：

1. generator 指纹
2. prompt family 和 generator 耦合
3. 文本密集样本被少数中文强模型垄断
4. PNG/WebP/JPEG 格式差异

必须执行：

1. generator family 配额控制
2. prompt family 跨 generator 复用
3. text-heavy、多语言、graphic、photographic 均跨模型
4. seen-generator 与 held-out-generator 分开报告

### 6.4 screenshot root

最容易出现的 shortcut：

1. OS 和 app shell
2. browser path 与 content family 绑定
3. 微信/QQ 测试账号路径只出现在某一 split
4. PNG-only 路径

必须执行：

1. screenshot path registry 单独建模
2. UI template / account group 不跨 split
3. controlled screenshot root 与 native screenshot child 分开治理
4. verified_partial 不进 public controlled train core

## 7. 按 downstream event 的专门风险

### 7.1 `R` digital_recompression

风险：

1. 只有某类 parent 才做 JPEG
2. 某固定 q 值对应某标签
3. progressive/baseline 或 subsampling 恒定

规避：

1. q 值、subsampling、save generation 做 registry。
2. `R` 跨多类 parent。
3. cross-codec 和 cross-encoder evaluation 单独做。

### 7.2 `C` resize_or_crop

风险：

1. 某种裁切方式只出现在某类 root
2. crop 总是截中间或总是截边缘

规避：

1. 裁切位置、比例、缩放方式多样化。
2. 不让某一种尺寸桶只对应 `C`。

### 7.3 `M` manual_local_retouch

风险：

1. 总是很轻或总是很重
2. 总在同类区域上做处理
3. 总用同一种软件痕迹

规避：

1. retouch 区域类别多样化
2. 强度分层
3. 跨 parent source 执行

### 7.4 `A` local_ai_edit

风险：

1. mask 总是太大或太小
2. 总有平滑边缘、纹理漂移
3. 某个 edit 模型独占此类样本

规避：

1. frozen causal mask
2. 编辑区域类型和面积分层
3. model version 冻结并做 held-out edit backend 测试

### 7.5 `S` splicing_or_compositing

风险：

1. 总是粗糙抠图
2. 总是前景叠背景
3. 总有明显边缘 halo

规避：

1. 做高质量与中等质量两档，不只做劣质例子
2. 区分 object insertion、background replacement、layout composition
3. 保留非 AI conventional composite hard negatives

### 7.6 `G` global_ai_regeneration

风险：

1. 全是强风格迁移
2. 全是极大语义变化
3. 总由某个 image-to-image backend 生成

规避：

1. 强度分层
2. 内容保真与内容变化两档
3. backend 不单一

### 7.7 `N` native screenshot child

风险：

1. 只从某类 parent 派生
2. 某路径固定 PNG
3. 某 OS 外壳固定出现

规避：

1. parent source 平衡
2. screenshot path 分层
3. 内容域跨路径

### 7.8 `D/T/Q` 物理载体再采集

风险：

1. 设备池过窄
2. 房间/照明固定
3. 打印或扫描自动增强固定

规避：

1. 路径多样化
2. registry 显式记录所有现场变量
3. 不稳定路径不进 controlled_complete

### 7.9 `P` platform_reencoding

风险：

1. 用离线 JPEG 冒充平台
2. 平台只有一种内容或一种输入格式
3. 某个平台路径和标签直接绑定

规避：

1. 真实 round trip only
2. feasibility + characterization panel
3. 输入格式、短边、内容 origin、layout 都要过 panel

## 8. 必须产出的 shortcut audit 报表

freeze 前至少生成以下报表：

### 8.1 交叉分布表

1. `label × root_source`
2. `label × event_type`
3. `label × device_id`
4. `label × generator_id`
5. `label × renderer_id`
6. `label × format`
7. `label × short_edge_bucket`
8. `label × aspect_ratio_bucket`
9. `label × prompt_family`
10. `label × screenshot_path`
11. `event_type × parent_root_source`
12. `event_type × intensity_bucket`

### 8.2 leakage 检查

1. lineage leakage scan
2. duplicate hash scan
3. perceptual near-duplicate scan
4. path/filename leakage scan
5. metadata retention scan

### 8.3 shortcut baselines

至少训练或评估以下 baseline：

1. metadata-only
2. path-only
3. format+dimension-only
4. device-id-only
5. generator-id-only
6. claim-only，如果后续引入文本通道

如果这些 baseline 过强，说明主数据仍存在 shortcut。

## 9. Freeze gate

只有同时满足以下条件，shortcut 风险才算达到可发布水平：

1. detector-facing 文件不暴露 manifest、registry、路径语义、账号语义。
2. split 无 root lineage 泄漏。
3. 同一事件不由单一 root source、单一 device 或单一 generator 决定。
4. format/resolution 不成为标签代理变量。
5. event intensity 已分层，而不是每类事件只有一种强度。
6. held-out device / generator / software slice 性能不发生不可接受坍塌。
7. metadata-only / path-only baseline 不能接近主模型性能。

## 10. 对当前项目的具体建议

按优先级排序，当前最应该立即执行的动作是：

1. 新增统一的 `shortcut_audit_report` 规范。
2. 在 root freeze 前出全部交叉分布表。
3. 在 split 前完成 lineage grouping 脚本，而不是手工判断。
4. 在 detector-facing export 前做路径、文件名、metadata 清洗。
5. 对 camera / AI / export / screenshot 四类 root 单独做 held-out slice 设计。
6. 对 downstream event 增加强度分层字段和 parent-source 平衡约束。

## 11. 最终判断标准

本项目的数据如果要避免“看起来很准，但只是学了捷径”，最终必须满足：

```text
模型不能仅靠路径、格式、设备、模型风格、模板近邻、UI 外壳、尺寸分布、
或某类样本固定的工程残留来预测标签；
它必须在 unseen device / unseen generator / unseen software / unseen lineage 上，
仍然能够根据真实的 provenance evidence 做出判断。
```

如果做不到这一点，就不是 provenance dataset 成功，而只是 shortcut-rich benchmark。
