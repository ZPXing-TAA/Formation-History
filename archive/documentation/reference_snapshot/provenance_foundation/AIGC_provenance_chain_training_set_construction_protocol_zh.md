# AIGC 检测：溯源链训练集构建协议

日期：2026-05-25

## 1. 目的及与公式化定义的关系

本文档规定了如何为基于溯源链的 AIGC 检测构建第一个训练和评估数据集。它是对 `AIGC_provenance_chain_final_formulation.md` 的补充，该文档对以下概念的含义进行了规范性定义：

```text
initial_digital_event
chain_events
last_acquisition_event
dense_masks
semantic_change_degree
```

本协议不引入替代的溯源类别。它定义了：应收集哪些实际链路、如何生成可靠标签、如何管理来源和权利、首个发布版本的规模、以及如何验证所得到的数据确能支持溯源预测而非捷径学习。

### 1.1 部署场景优先级

第 1 版针对普通开放网络分享中遇到的图像：

```text
creation or capture
  -> routine editing or AI manipulation where applicable
  -> sharing, resize, screenshot, or recompression
  -> possible screen/print recapture
  -> observed image
```

即：

```
创作或拍摄
  -> 常规编辑或 AI 操作（如适用）
  -> 分享、缩放、截图或重压缩
  -> 可能的屏幕/打印翻拍
  -> 观测图像
```

国际和中国大陆的分享工作流都予以体现，但作为独立的评估/报告层级保留，而非合并为一个未命名的"社交媒体"转换。

### 1.2 设计原则

1. **实际链路优先。** 经常遇到的在线处理应占据语料库的主导地位；罕见的载体传输路径应作为挑战覆盖出现，而非被人为平衡到相同频率。
2. **完整监督来自受控生成。** 训练和受控评估样本通过记录的配方创建。天然来源不完整的图像不被视为完整标注样本。
3. **密集标签必须是因果的。** 局部操作蒙版从执行变更的操作中记录，并通过后续几何变换传播；它不是从图像差分阈值猜测出来的。
4. **发布权利是数据集属性。** 图像在网上的可获取性，或内部使用模型输出的权限，本身并不意味着重新分发图像的权限。
5. **审计元数据不是视觉线索。** C2PA 或等效记录支持审计和可复现性，但绝不应提供给像素检测器作为预测捷径。

## 2. 第 1 版数据集组成

第 1 版发布由公开受控核心、单独声明的权利依赖补充和一个自然真实性评估切片组成。

| 分区 | 目标观测图像数 | 标签状态 | 分发状态 | 预期用途 |
|---|---|:---:|---|---|
| 公开受控训练核心 | 500,000 | `controlled_complete` | 可重新分发的资产和标注 | 有监督训练 |
| 公开受控验证集 | 25,000 | `controlled_complete` | 可重新分发的资产和标注 | 模型选择与校准 |
| 公开受控测试集 | 50,000 | `controlled_complete` | 可重新分发的资产和标注 | 留出基准评估 |
| 当代生成器补充 | 最多 50,000 | `controlled_complete` | 仅当提供方/来源权利允许时分发图像；否则按允许的方式分发清单/配方 | 训练消融与当前模型覆盖 |
| 自然/开放网络真实性评估 | 10,000 | `verified_partial` | 仅在来源/平台权利下发布或访问 | 仅基于已验证标签的挑战评估 |

所有受控样本都具有完整的记录事件链。自然评估样本可能仅标注可验证的事实，例如已知的上传/下载操作或经同意的来源创作者的原始文件。未知的链路事件就是未知的，不是负标签。

### 2.1 最低覆盖配额

公开受控训练核心必须满足以下最低配额。一个组合链路可能同时满足多个配额，因为一张实际观测图像可能包含多个转换。

| 覆盖要求 | 最低图像数 | 理由 |
|---|---|:---:|---|
| 在线传输/重编码，包括缩放、重压缩或受控平台处理 | 200,000 | 大多数开放网络图像经历常规信号处理 |
| 蒙版局部 AI 编辑或来源混合 | 100,000 | 支持密集定位和混合溯源预测 |
| 传统非 AI 编辑硬负样本 | 50,000 | 阻止"编辑即 AI"的捷径行为 |
| 已有图像的全局 AI 再生 | 30,000 | 覆盖 AI 首先生成之外的图生图工作流 |
| 屏幕/打印/扫描载体翻拍 | 10,000 | 覆盖再数字化，而不为昂贵的载体过度加权 |

这些是覆盖下限，不是互斥的类别计数。最终发布统计必须分别报告单事件频率和组合链路频率。

在传输配额中，至少 `40,000` 个训练输出应来自真实的受控平台往返，在可行的情况下均匀分配于国际和中国大陆工作流层级之间。在载体翻拍配额中，目标为 `4,000` 个屏幕-相机样本、`4,000` 个打印-相机样本和 `2,000` 个打印-扫描样本。

## 3. 实际链路选择

### 3.1 选择矩阵

| 决策 | 包含的事件或链路家族 | 收集优先级 | 标签结果 | 理由 |
|---|---|---|:---:|---|---|
| 高容量起源事件 | `physical_to_digital_camera_capture`、`model_to_digital_ai_generation`、`digital_to_digital_file_export`、`digital_to_digital_screenshot_capture` | 高 | 需要全局起源标签 | 它们覆盖了普通照片、AI 首先生成媒体、设计/光栅化图像以及网上遇到的直接数字采集 |
| 高容量信号传输 | `resize_or_crop`、`digital_recompression`、`platform_reencoding` | 高 | 全局有序事件；无密集标签 | 常见在线传输操作改变取证信号而不一定改变所描绘的内容 |
| 高容量后续采集 | 已数字资产的直接截图 | 高 | `last_acquisition_event = digital_to_digital_screenshot_capture` | 基于截图的转发或上下文捕获是常规操作，且与文件重编码可区分 |
| 高容量 AI/内容操作 | `local_ai_edit`、`splicing_or_compositing`、`global_ai_regeneration` | 高 | 局部事件需要蒙版；全局再生使用全图范围 | 直接服务于 AI 修改或混合溯源的检测与定位 |
| 硬负样本处理 | `color_or_tone_adjustment`、`denoise_or_sharpen`、受控的 `manual_local_retouch` | 中 | 非 AI 事件标签；受控局部修图的蒙版 | 提供具有重叠低层痕迹的非生成式编辑 |
| 采样载体转换 | `digital_to_physical_screen_display` -> `physical_to_digital_camera_recapture` | 中低 | 全局载体事件；当存在先前局部编辑时进行蒙版变形 | 测试显示图像的翻拍以及摩尔纹/反射/显示效果 |
| 采样载体转换 | `digital_to_physical_print` -> `physical_to_digital_camera_recapture` | 中低 | 全局载体事件；适用时进行蒙版变形 | 覆盖被手机拍照的打印图像 |
| 采样载体转换 | `digital_to_physical_print` -> `physical_to_digital_scanner_recapture` | 中低 | 全局载体事件；适用时进行蒙版变形 | 覆盖数字编辑或 AI 来源打印资产的扫描 |
| 第 1 版延期 | `digital_to_physical_projection` 以及投影翻拍 | 延期 | 不在第 1 版配额内 | 额外的采集多样性和较低的开放网络优先级无法证明第 1 版成本的合理性 |
| 排除在有监督训练之外 | 无控抓取网页图像链路 | 排除 | 仅可出现在权利已清理、部分验证的评估中 | 完整事件顺序和权利无法在训练规模上可靠标注 |

### 3.2 实际链路模板

配方应实例化单事件链路和组合链路。必需的模板包括：

| 模板 ID 家族 | 示例链路 | 所需监督 |
|---|---|---|
| `native_share_*` | 相机拍摄 -> 平台重编码 | 完整全局链路 |
| `ai_share_*` | AI 生成 -> 缩放/重压缩或平台重编码 | 完整全局链路；`ai_origin_region = full_image` |
| `export_share_*` | 自创渲染/导出 -> 截图或平台重编码 | 完整全局链路 |
| `local_ai_share_*` | 相机/导出源 -> 局部 AI 编辑 -> 在线处理 | 全局链路加上 `ai_edited_region` |
| `mixed_source_share_*` | 相机/导出背景 + AI 源 -> 合成 -> 在线处理 | 分支起源加上 `source_region_id`、`spliced_region` 和 `ai_origin_region` |
| `conventional_edit_*` | 相机/导出源 -> 色调/滤镜/修图 -> 在线处理 | 非 AI 操作链路；受控时提供局部蒙版 |
| `global_regen_*` | 相机/导出源 -> 全局 AI 再生 -> 在线处理 | 全局再生事件和全图范围 |
| `screen_recapture_*` | 任何先前数字链路 -> 屏幕显示 -> 相机翻拍 -> 可选重编码 | 载体链路和可选变形先前蒙版 |
| `print_camera_*` | 任何先前数字链路 -> 打印 -> 相机翻拍 -> 可选重编码 | 载体链路和可选变形先前蒙版 |
| `print_scan_*` | 任何先前数字链路 -> 打印 -> 扫描仪翻拍 -> 可选重编码 | 载体链路和可选变形先前蒙版 |

在每个家族内，参数应在配方记录的现实范围内变化：图像尺寸、编码器和质量、裁剪/缩放比例、截图设备/显示设置、打印介质、扫描仪/相机身份、光照和平台工作流。严重程度值可用于分层评估，但不能替代事件标签。

### 3.3 数字算法和处理软件

事件分类学有意与工具无关，但数据收集不可能做到。对于每个名义事件，第 1 版应使用至少一个可复现的训练实现，并保留一个实质性不同的实现用于迁移评估。

| 溯源事件 | 训练核心算法和软件 | 保留的软件或工作流测试 | 必需的参数记录 |
|---|---|---|---|
| `resize_or_crop` | `libvips` 批处理运行器，使用记录的裁剪几何和 `nearest`、`bilinear`、`bicubic` 以及 Lanczos 族缩放内核，对双三次/Lanczos 输出给予现实重点 | `ImageMagick` 缩放/导出以及该配方训练中未使用的原生移动或桌面应用导出 | 库/版本、插值内核、输入/输出尺寸、裁剪矩形、色彩配置文件处理 |
| `digital_recompression` 到 JPEG | `libjpeg-turbo`，记录质量、色度子采样、渐进/基线以及重复保存深度 | `mozjpeg` 加上原生应用 JPEG 导出 | 编解码器/版本、质量或目标设置、`4:2:0`/`4:2:2`/`4:4:4`、渐进标志、保存代数 |
| `digital_recompression` 到 WebP/AVIF | Google `libwebp` 和 AOMedia `libavif` 参考编码器 | 写入相同格式的替代应用或操作系统编码器 | 编解码器/版本、有损/无损模式、质量/量化器、速度/努力等级、alpha 处理 |
| `platform_reencoding` | 仅限真实受控平台往返；不要用离线编解码器模拟这些标签 | 训练中留出的平台/应用/版本 | 原始和下载哈希、尺寸、编解码器、元数据保留、解码像素差异摘要、账号/工作流权限记录 |
| `digital_to_digital_file_export` | 自创 SVG/HTML/文档资产，通过 Inkscape/LibreOffice 或无头 Chromium（Playwright）渲染 | 相应训练模板中未使用的第二个渲染器或应用家族 | 渲染器/版本、源资产哈希、视口/页面设置、导出格式、字体/资产打包 |
| `digital_to_digital_screenshot_capture` | 用于实际屏幕捕获的原生操作系统截图；Playwright 截图仅在事件为受控浏览器渲染导出/捕获配方并如实记录时允许 | 训练中未见过的操作系统/设备截图实现 | 操作系统/设备/应用/版本、显示比例、视口、裁剪行为、输出格式 |
| `color_or_tone_adjustment` 和 `denoise_or_sharpen` | OpenCV 用于参数化操作，加上 `darktable` 或 `RawTherapee` 用于真实照片工作流导出 | 移动原生编辑器或 Adobe Lightroom/Camera Raw 工作流（在许可和受控时） | 软件/版本、操作栈和设置、导出编解码器 |
| `manual_local_retouch` 和 `splicing_or_compositing` | GIMP 或 Krita 图层/蒙版工作流以及确定性 alpha 合成运行器 | Affinity Photo 或 Adobe Photoshop 受控工作流（在可用和权利清理时） | 软件/版本、源哈希、图层顺序、alpha/源蒙版、导出设置 |

两个标注约束以避免将过程与实现混淆：

1. 离线 JPEG/WebP/AVIF 转换接收 `digital_recompression`，即使其参数模仿某个平台。只有经过真实注册平台工作流产生输出后，才能接收 `platform_reencoding`。
2. 如果上传的平台资产在像素/文件级别被取回时未发生改变，该遍历保留在审计记录中，但不断言 `platform_reencoding` 事件。

### 3.4 AI 生成与编辑阵容

AI 系统选择应结合可复现流水线与当代托管系统。具体的检查点/API 标识在条款审查后在发布注册表中冻结；以下产品家族名称是候选收集目标，而不是关于最新模型的永久声明。

| 角色 | 要采样的算法 | 公开/可复现候选流水线 | 当代托管候选补充 | 密集标签规则 |
|---|---|---|---|---|
| AI 首先生成全图起源 | 文本到图像扩散或流匹配生成 | Hugging Face `diffusers` 配合权利已批准的开放检查点家族，如 SDXL 或 FLUX 家族检查点（其发布条款通过审查） | OpenAI Image API、Google Vertex AI Imagen、Adobe Firefly Services，以及一个经权利审查的中国大陆提供方，如阿里云通义万相 | `ai_origin_region = full_image` |
| 局部 AI 编辑 | 蒙版条件的修复、外扩、生成式填充、背景/物体替换 | `diffusers` 蒙版条件修复/填充流水线，存储 prompt、seed、模型和提供的蒙版 | 候选提供方的托管图像编辑端点（当条款允许时） | 将提供的编辑蒙版保留为 `ai_edited_region`；插入的 AI 来源像素在已知处也接收 `ai_origin_region` |
| 全局 AI 再生 | 图生图扩散/流再生或全图风格/内容转换 | `diffusers` 图生图流水线，存储 strength/条件参数 | 托管图生图/编辑端点（当输出权利允许训练时） | `scope = global`；使用全图监督而非捏造的局部蒙版 |
| 合成的 AI 源 | 通过确定性合成插入的生成物体或区域 | 权利已批准的生成资产加上确定性 alpha 合成 | 权利已清理的托管输出（可分发或仅补充） | Alpha/实例图成为 `ai_origin_region`、`spliced_region` 和 `source_region_id` |

对于可复现的模型执行，使用 `diffusers` 流水线接口进行文本到图像、图生图和修复/填充生成，保留 prompt、适用的 negative prompt、seed、scheduler、推理步数、guidance/strength 设置、蒙版和检查点修订哈希。检查点资格由权利关口决定；例如，SDXL 或 FLUX 家族检查点仅在具体检查点条款允许数据集预期的训练和重新分发使用时才被纳入。

对于第 1 版，受控训练语料库应包含至少四个跨上述角色的冻结 AI 生成器/编辑器家族，且没有任何单个家族提供超过 `35%` 的 AI 操作训练样本。至少一个额外家族或实质性改变的托管模型版本保留用于跨生成器评估。不接受或不产生可靠局部蒙版的指令式编辑标注为 `global_ai_regeneration`，而非 `local_ai_edit`。

### 3.5 平台工作流阵容

平台必须通过在收集时经条款审查的数据集自有资产的受控往返进行测试。以下第 1 版候选阵容涵盖了公开发布和私密/消息分享；不可用或不允许的候选在工作流注册表冻结前由同一层级的另一个工作流替换。

| 报告层级 | 候选平台工作流 | 需要的模式（如可用） | 纳入原因 |
|---|---|---|---|
| 国际 | Instagram 照片 post/story 取回、X 图像 post 取回、WhatsApp 图像发送/接收 | 分别记录默认压缩模式和任何明确提供的高清/原始模式 | 覆盖公开信息流和消息式在线传播 |
| 国际预留/测试 | Telegram 照片发送/接收或 Discord 图像上传/取回 | 在支持时分别记录内联/压缩图像路径与文件/原始路径 | 为迁移测试提供训练中未见的应用后端 |
| 中国大陆 | 微信聊天或朋友圈受控分享/取回、微博图像 post/取回、小红书受控图像笔记发布/取回 | 分别记录默认选项和质量保留选项 | 覆盖主要的区域消息和内容分享工作流 |
| 中国大陆预留/测试 | 训练中未使用的一个符合条件的应用/工作流，在权限审查后选定 | 与训练工作流相同的测量协议 | 实现区域内未见平台的评估 |

对于每个平台输出，计算并保存文件哈希、解码像素哈希、尺寸、文件格式、元数据保留报告以及针对提交输入的像素差异摘要。账号、取回方法、应用版本、设备/操作系统、收集日期和适用条款快照是平台注册表的一部分。

在生产采样之前，用至少 `256` 个受控资产的探针面板对每个候选工作流进行特征化，涵盖 JPEG/PNG 输入（在可接受的情况下），短边约 `512`、`1080`、`2048` 和 `4096` 像素，自然/AI 首先生成/局部编辑内容以及横竖布局。在每个注册的客户端/设备路径上重复探针。只有当输出特征化显示实际发生了哪些转换后，才将工作流纳入 `platform_reencoding` 收集；无变化的往返作为审计观察保留，而非捏造的重编码标签。

### 3.6 采集和翻拍的硬件阵容

采集锚点和载体转换都需要硬件多样性。具体可用的 SKU 在收集时冻结；以下设备家族和技术定义了最低的第 1 版采集设计。

| 硬件角色 | 训练覆盖 | 留出硬件评估 | 记录因素 |
|---|---|---|---|
| 原生相机和相机翻拍 | 至少三个智能手机相机/ISP 生态系统：近期 Apple iPhone 家族、近期 Samsung/Google Android 家族以及近期 Huawei/Xiaomi/Honor 家族；至少包含一台非旗舰设备 | 至少两台训练中缺失的具体设备，在可行时包括训练相应层级中缺失的一个制造商或 ISP 家族 | 品牌/型号、操作系统/相机应用版本、镜头、分辨率、HDR/夜景/人像处理模式、EXIF 仅供审计保留 |
| 翻拍前的屏幕显示 | 至少一台 IPS/LCD 笔记本或显示器和一个 OLED 手机/平板显示器，在多个亮度级别下 | 新的物理显示设备；在可行时包括额外的显示技术或制造商 | 面板/设备型号、分辨率、缩放、刷新/亮度设置、室内光照、观看几何 |
| 相机/扫描仪翻拍前的打印 | 至少一台消费级彩色喷墨打印机和一台办公彩色激光打印机；在支持时包括哑光/普通纸和照片/光面纸 | 未见过的打印机型号和打印纸配对 | 打印机/驱动程序版本、纸张类型、打印质量、缩放、色彩管理设置 |
| 扫描仪翻拍 | 至少一台平板扫描仪和一台办公多功能扫描仪路径 | 未见过的扫描仪设备或采集软件/驱动程序 | 扫描仪/型号/驱动程序、DPI、色彩模式、增强标志、输出编解码器 |
| 照明和固定装置 | 受控漫射照明加上普通室内手持采集用于训练 | 新的照明/观察几何组合 | 光源类别、在测量时的大致照度、距离/角度、固定装置标识符 |

对于保留密集蒙版的翻拍样本，使用可打印/可显示的基准标记放置在最终发布裁剪区域之外，以及 OpenCV 配准流水线：检测 ArUco 风格标记，使用 RANSAC 估计平面单应性，利用重投影残差进行优化或拒绝，仅通过已接受的几何变换来变形蒙版。这在第 7.3 节中实现了误差门控，同时不会使标定标记对检测器可见。

## 4. 为什么选择这些转换

转换选择基于部署相关性和近期基准测试的证据，而非枚举每种可能的损坏。

| 证据 | 与本协议相关的观察 | 构建决策 |
|---|---|---|
| `Bridging the Gap Between Ideal and Real-world Evaluation`（ICCV 2025）引入了 RRDataset，具有互联网传输和再数字化鲁棒性评估。 | 常规传输和翻拍操作能显著影响 AIGC 检测器鲁棒性。 | 将受控平台处理和采样屏幕/打印/扫描翻拍作为显式有序事件纳入。 |
| `Semi-Truths: A Large-Scale Dataset of AI-Augmented Images for Evaluating Robustness of AI-Generated Image Detectors`（NeurIPS 2024 Datasets and Benchmarks Track）提供了大规模局部 AI 增强和蒙版。 | AI 修改的图像通常是混合溯源而非完全生成的；定位是第一等需求。 | 分配充足带蒙版的局部编辑和合成覆盖，并保留因果密集标签。 |
| `Community Forensics: Using Thousands of Generators to Train Fake Image Detectors`（CVPR 2025）强调生成器多样性对于泛化的作用。 | 在狭窄生成器阵容上训练鼓励模型特定过拟合。 | 维护跨多个模型家族的版本化生成器/编辑器注册表，并在测试时留出家族。 |
| `A Bias-Free Training Paradigm for More General AI-generated Image Detection`（CVPR 2025）通过语义对齐训练针对内容和生成器相关的捷径偏置。 | 表观检测性能可能反映内容偏置而非溯源证据。 | 纳入语义可比的真实/AI 和非 AI 编辑对照，并报告留出泛化性。 |
| `GenImage: A Million-Scale Benchmark for Detecting AI-Generated Image`（NeurIPS 2023）确立了百万级、跨生成器评估和降质图像鲁棒性作为重要设置。 | 有用的检测器需要超出小规模试点语料库的规模和鲁棒性评估。 | 设定一个可观的分阶段第 1 版规模，并在扩展前要求学习/泛化报告。 |

只有本数据集记录了已知事件的转换才被标注为溯源事件。通用压力测试损坏可在以后用于分析模型鲁棒性，但除非配方确实在记录的链路中应用了它们，否则不能作为观测到的溯源呈现。

## 5. 来源、版权与发布权利

### 5.1 来源池

| 来源池 | 第 1 版中的用途 | 发布规则 |
|---|---|---|
| Open Images V7 照片图像 | 主要的宽松许可照片根池；在适当时使用已验证的许可证/归属元数据和可用分割标注 | 在衍生或分发资产前验证单个图像的许可证和归属；保留修改通知 |
| Wikimedia Commons 媒体 | 补充代表性不足的允许内容或载体示例 | 仅接纳其具体许可证允许预期改编和重新分发的媒体，在适用时需要相应的归属/相同方式共享处理 |
| 自创数字源 | 文档、图形、矢量布局、网页以及渲染资产，用于文件导出和截图起源类别 | 根据数据集发布政策发布项目创作的源和衍生文件 |
| 商业或托管模型输出 | 当代 AI 生成和编辑覆盖 | 仅在条款审查后用于训练；仅当条款和输入源权利允许时重新分发输出文件 |
| 自然平台示例 | 仅真实性评估 | 通过允许的受控工作流或经同意/可发布的来源收集；永远不要假设抓取内容可重新分发 |

Open Images 文档声明图像在其列出的 Creative Commons 条款下发布，同时也建议用户验证每个图像的许可证信息。Wikimedia Commons 同样包含在文件特定自由许可证和复用义务下的文件。因此，流水线不得将任一集合名称视为一揽子重新分发许可。

### 5.2 权利记录

每个根资产和每个可发布的衍生谱系必须解析为一个包含以下内容的权利记录：

```json
{
  "rights_record_id": "rights_000001",
  "source_type": "open_images | wikimedia_commons | self_authored | model_output | controlled_platform | other",
  "source_url_or_internal_ref": "string",
  "author_or_rightsholder": "string",
  "license_or_terms_identifier": "string",
  "license_or_terms_snapshot_ref": "string",
  "retrieved_or_created_at": "ISO-8601 timestamp",
  "required_attribution": "string or null",
  "modification_notice": "string or null",
  "input_asset_rights_record_ids": ["rights_parent_id"],
  "permitted_for_training": true,
  "permitted_for_public_redistribution": true,
  "review_status": "verified | restricted | rejected",
  "review_notes": "string"
}
```

资产不能进入公开核心集，直到权利记录为 `verified` 且 `permitted_for_public_redistribution` 为 true。允许训练但不允许公开重新分发的资产只能计入已声明的补充集，且不得被静默包含在公开下载档案中。

### 5.3 内容与安全排除

在发布前，移除或拒绝：

```text
unlicensed or license-uncertain image files for public distribution
scraped social-media files used as supervised training roots
personally identifying document information
unsafe face/identity alterations not covered by approved data governance
prohibited sexual, violent, or exploitative content
assets violating model-provider or source-platform terms
```

即：

```
用于公开分发的未授权或授权不确定的图像文件
用作有监督训练根的抓取社交媒体文件
个人身份识别文档信息
未经批准数据治理覆盖的不安全面部/身份修改
被禁止的性、暴力或剥削内容
违反模型提供方或来源平台条款的资产
```

此过滤在资产被接纳到已发布分割之前应用；拒绝记录可以保留而不分发被拒绝的媒体。

## 6. 版本化注册表

固定的产品/型号名称列表会过时，并可能掩盖权利变化。因此每个数据集发布在清单旁边冻结注册表。

### 6.1 生成器与编辑器注册表

注册表涵盖生成和编辑系统，包括开源和商业系统（在授权情况下）。

```json
{
  "generator_editor_id": "model_registry_id",
  "provider": "string",
  "model_family": "string",
  "model_or_api_version": "string",
  "algorithm_family": "diffusion | rectified_flow | hosted_unknown_or_undisclosed | other",
  "role": "full_generation | local_edit | global_regeneration",
  "access_mode": "local_weights | hosted_api | application_workflow",
  "collection_period": {
    "start": "YYYY-MM-DD",
    "end": "YYYY-MM-DD"
  },
  "terms_snapshot_ref": "string",
  "training_use_permitted": true,
  "output_redistribution_permitted": false,
  "source_image_constraints": "string",
  "release_visibility": "public_files | manifest_recipe_only | internal_only",
  "evaluation_role": "training | validation | held_out_family | held_out_version"
}
```

发布的选择要求：

1. 覆盖 AI 首先生成、局部编辑和全局再生的多模型家族，而非将所有样本分配给一个系统。
2. 对行为可能在没有本地检查点的情况下改变的托管系统，记录精确版本和收集周期。
3. 保留至少一个收集到的生成器或编辑器家族用于受控测试评估，而非在训练期间暴露每个家族。
4. 报告包含和不包含权利依赖补充的结果。

### 6.2 平台处理注册表

平台注册表记录真实的、经允许的上传/下载或分享工作流。它包含两个报告层级：

```text
international_workflows
mainland_china_workflows
```

每个注册的工作流必须记录：

```json
{
  "platform_workflow_id": "platform_registry_id",
  "reporting_stratum": "international | mainland_china",
  "platform_or_application": "string",
  "workflow_description": "upload_download | send_receive | post_retrieve | controlled_screenshot",
  "client_version": "string",
  "device_or_os": "string",
  "collection_date": "YYYY-MM-DD",
  "evaluation_role": "training | validation | held_out_platform | held_out_version",
  "terms_or_permission_snapshot_ref": "string",
  "source_controlled_by_dataset_team": true,
  "retrieval_permitted": true,
  "observed_output_characterization": {
    "format": "string",
    "dimensions": "recorded",
    "metadata_retention": "recorded",
    "encoding_notes": "recorded"
  }
}
```

平台转换必须来自在允许程序下上传或分享的受控资产。抓取公共用户的图像不能替代受控平台配方，并被排除在完全监督训练之外。

### 6.3 工具与设备注册表

非模型软件和物理采集设备随发布版本冻结在一个紧凑的支持注册表中：

```json
{
  "registry_id": "tool_or_device_id",
  "registry_kind": "processing_tool | camera | display | printer | scanner",
  "manufacturer_or_project": "string",
  "model_or_software_version": "string",
  "algorithm_or_technology_family": "string",
  "configuration_summary": "string",
  "evaluation_role": "training | validation | held_out_software | held_out_hardware",
  "collection_period": {
    "start": "YYYY-MM-DD",
    "end": "YYYY-MM-DD"
  }
}
```

此记录足以将已知训练设备与留出测试设备分离开，并复现软件转换，同时不会将辅助硬件细节变成主要标签类别。

## 7. 受控构建工作流

### 7.1 根摄取与分割分配

1. 仅在根资产的权利记录足够完整以确定允许的用途后才摄取。
2. 分配一个稳定的 `root_source_id` 和密码学内容哈希。
3. 在分割之前对近似重复或相关的根进行分组，包括替代分辨率、连拍帧、源渲染和衍生预览。
4. 在创建任何衍生品之前，将分组的根谱系分配到一个分割。
5. 仅在指定的分割内生成衍生链路。

此排序防止一张根图像、其 AI 编辑衍生品以及其重压缩/翻拍变体在训练集和评估集之间泄漏。

### 7.2 数字配方运行器

确定性配方运行器创建数字链路样本。每个操作必须映射到公式化定义中已定义的事件，并发出：

```text
input hashes
output hash
event_type and event_kind
event order
scope and semantic_change_degree when assigned
operation parameters and software/model registry reference
input and output geometry
dense mask transformations when required
```

即：

```
输入哈希
输出哈希
event_type 和 event_kind
事件顺序
scope 和 semantic_change_degree（在分配时）
操作参数和软件/模型注册引用
输入和输出几何
密集蒙版变换（在需要时）
```

对于常规编码、裁剪、色调或滤波操作，运行器记录确切的实现和参数，但不创建人工局部蒙版。对于局部编辑或合成，除非所需的源或操作蒙版存在且有效，运行器将拒绝 `controlled_complete` 输出。

### 7.3 物理和显示载体采集

屏幕、打印-相机和打印-扫描样本需要载体采集记录，包含原始的显示/打印资产、相关设备标识符、收集团队可获取的采集设置元数据，以及在密集蒙版需要经受翻拍时的配准结果。

对于具有先前局部蒙版的样本：

1. 在交付裁剪区域之外放置配准辅助标记，或使用标定收集几何以允许源到观测的映射。
2. 估计从载体前源到观测图像的几何映射。
3. 通过相同映射传播所有相关的密集蒙版。
4. 将模糊的蒙版边界或映射不良的区域分配给 `uncertain_region`。
5. 仅在配准的中位数重投影误差不超过图像对角线的 `0.25%` 且第 95 百分位误差不超过对角线的 `0.5%` 时，才在翻拍后保留密集监督。
6. 如果阈值未通过，仅在路径在其他方面有效时保留全局载体链路，或将样本从密集标签评估中拒绝。

## 8. 标注与审计接口

### 8.1 权威训练清单

第 1 版清单保留公式化定义中的标签分类学，并添加构建/审计字段：

```json
{
  "schema_version": "provenance_chain_v1",
  "sample_id": "sample_000001",
  "root_source_ids": ["root_000001"],
  "source_branches": null,
  "parent_asset_hashes": ["sha256:..."],
  "output_asset_hash": "sha256:...",
  "split": "train | validation | controlled_test | natural_evaluation",
  "recipe_id": "local_ai_share_0001",
  "label_status": "controlled_complete | verified_partial",
  "initial_digital_event": "physical_to_digital_camera_capture",
  "last_acquisition_event": "none",
  "chain_events": [
    {
      "event_type": "local_ai_edit",
      "event_kind": "manipulation_or_processing",
      "order": 1,
      "scope": "local",
      "semantic_change_degree": "medium",
      "mask_path": "masks/sample_000001_ai_edited.png",
      "operation_registry_ref": "model_registry_id"
    },
    {
      "event_type": "platform_reencoding",
      "event_kind": "manipulation_or_processing",
      "order": 2,
      "scope": "global",
      "semantic_change_degree": "none",
      "mask_path": null,
      "operation_registry_ref": "platform_registry_id"
    }
  ],
  "dense_masks": {
    "ai_origin_region": null,
    "ai_edited_region": "masks/sample_000001_ai_edited.png",
    "spliced_region": null,
    "source_region_id": null,
    "uncertain_region": null
  },
  "registry_refs": {
    "generator_editor_ids": ["model_registry_id"],
    "tool_ids": [],
    "device_ids": [],
    "platform_workflow_ids": ["platform_registry_id"]
  },
  "rights_record_ids": ["rights_000001"],
  "c2pa_manifest_ref": "audit/sample_000001.c2pa",
  "secondary_context": {
    "content_family": "optional",
    "claim_context": "optional"
  }
}
```

对于 `verified_partial` 样本，标签必须显式标识哪些字段已验证、哪些字段为未知。在该切片中，已验证事件的缺失不断言 `none`。

### 8.2 自动全局标签

受控全局标签由配方图发出：

| 清单字段 | 权威来源 |
|---|---|
| `initial_digital_event` | 注册的根创建/采集操作 |
| `chain_events` 和顺序 | 执行的配方操作图 |
| `last_acquisition_event` | 最后注册的后续相机/扫描仪/直接截图采集，或者如果没有执行此类操作则为 `none` |
| `scope` | 操作注册表定义和蒙版需求 |
| 注册引用 | 操作使用的具体软件/模型/设备/平台记录 |

任何标注者都不应在执行的配方已经提供全局溯源时，从外观手动推断受控样本的全局溯源。

### 8.3 密集标签

| 密集标签 | 生成方法 | 必要条件 |
|---|---|---|
| `ai_edited_region` | 提供给局部 AI 编辑操作或由其发出的蒙版，并沿图像链路变换 | 每个受控 `local_ai_edit` |
| `ai_origin_region` | AI 首先生成图像的全图蒙版，或插入的 AI 来源内容的 alpha/源蒙版 | 样本中存在 AI 来源像素 |
| `spliced_region` | 合成 alpha/实例蒙版 | 受控 `splicing_or_compositing` |
| `source_region_id` | 从合成配方传播的逐源实例图 | 多源合成样本 |
| `uncertain_region` | 因蒙版配准、遮挡或未解决的真值而变得不可靠的边界/区域 | 当并非所有像素都有可靠密集真值时 |

像素差异可作为分析产物保存，但它们不是真值蒙版：压缩和生成式融合可以在预期的操作区域之外创建变化像素，或在其中抑制可见变化。

### 8.4 C2PA 审计记录

上述 JSON 清单对机器学习监督具有权威性。对于每个发布的受控样本，发布流水线必须使用 action 和 ingredient 断言发出并验证 C2PA 2.4 审计记录。当标准无法无损地表达数据集私有的配方参数时，该参数保留在权威 JSON 中，同时适用的 C2PA actions 和 ingredients 仍被记录和验证。审计记录：

```text
documents ingredients and performed actions
enables integrity/reproducibility checks
can carry AI-generation/edit provenance assertions when applicable
is stored as a sidecar or audit copy
is removed from, or never made accessible to, the model input path
```

即：

```
记录成分和执行的操作
启用完整性/可复现性检查
在适用时可携带 AI 生成/编辑溯源断言
作为附属文件或审计副本存储
从模型输入路径中移除，或从不使其可被模型访问
```

模型必须仅在像素和允许的图像衍生输入上进行评估。嵌入凭证、文件名、目录布局、清单存在性和元数据保留是泄漏通道，必须在检测器面对的资产中剥离或标准化。

使用官方 Content Authenticity Initiative `c2patool` 或相应的 C2PA SDK 进行清单创建和验证，在工具注册表中固定其版本，并将验证日志与发布 QA 产物一起存储。

## 9. 分割策略与留出评估

### 9.1 泄漏预防

分割分配在根源谱系级别、在生成之前应用。流水线必须检查：

```text
no root_source_id crosses splits
no near-duplicate root group crosses splits
no derivative parent hash occurs in more than one split
no masked region source is reused across splits
no platform-transformed download is split apart from its controlled parent
```

即：

```
无 root_source_id 跨分割
无近似重复根组跨分割
无衍生父哈希出现在多个分割中
无蒙版区域来源跨分割复用
无平台转换下载与其受控父级分离
```

### 9.2 留出因子

受控测试集不能仅仅由新的随机种子组成。需要为以下因素保留评估层级：

| 留出因子 | 目的 |
|---|---|
| 生成器/编辑器家族或版本 | 测试跨模型泛化 |
| 相机、显示器、打印机和扫描仪设备 | 测试载体/设备泛化 |
| 平台工作流实例 | 测试跨报告平台层级的真实处理迁移 |
| 编码和几何严重性范围 | 测试训练参数聚类之外的鲁棒性 |
| 组合链路模板 | 测试事件预测是否泛化到新的事件组合 |

结果必须分别报告国际和中国大陆平台层级，以及在有用时的聚合。

### 9.3 强制迁移评估

跨软件和跨硬件泛化在本数据集中是强制性的。它们回答不同的问题：

```text
cross-software: did the model learn an event such as recompression or local
editing, or merely the traces of libjpeg-turbo, a particular editor, or a
single renderer?

cross-hardware: did the model learn screen/print/scan recapture, or merely the
ISP, display panel, printer, or scanner fingerprint of collected devices?
```

即：

```
跨软件：模型学会的是重压缩或局部编辑等事件，还是仅仅 libjpeg-turbo、
某个特定编辑器或单个渲染器的痕迹？

跨硬件：模型学会的是屏幕/打印/扫描翻拍，还是仅仅所收集设备的
ISP、显示面板、打印机或扫描仪指纹？
```

`50,000` 张图像的公开受控测试集应划分为以下互不重叠的根源谱系分离评估切片。每个单因子切片在留出所述因子的同时，尽可能匹配其他可用因子；复合切片测量更困难的部署设置。

| 受控测试切片 | 目标图像数 | 训练中保留的因素 | 主要解释 |
|---|---|:---:|---|---|
| 匹配参考测试 | 10,000 | 仅新根源谱系和种子；因子家族在训练中有代表 | 建立覆盖范围内的基线 |
| 跨生成器/编辑器 | 10,000 | AI 生成器/编辑器家族或托管模型版本 | AI 操作迁移 |
| 跨软件/算法 | 7,500 | 处理实现，如替代的 JPEG/缩放/导出/编辑软件，同时保留名义事件 | 工具后端迁移 |
| 跨硬件/载体 | 7,500 | 适用于采集或翻拍链路的相机/显示器/打印机/扫描仪设备 | 设备和载体迁移 |
| 跨平台工作流 | 7,500 | 平台/应用或实质性改变的客户端工作流，按区域层级报告 | 在线传播迁移 |
| 复合分布外 | 7,500 | 生成器、软件、硬件、平台或链路组合因子中至少两个 | 部署压力评估 |

并非每个样本都支持每个因子：纯离线重压缩样本不会贡献跨扫描仪评估，没有经过平台传输的原生相机图像不会贡献跨平台评估。因此，发布报告必须给出每个事件和每个迁移切片的分母。

对于每个预测任务，报告绝对测试性能和一个迁移差距：

```text
transfer_gap = matched_reference_metric - held_out_factor_metric
```

使用根源谱系而非衍生图像作为重采样单元报告 bootstrap 置信区间。这防止了同一根源的许多衍生品使不确定性显得人为地小。

## 10. 质量保证与发布门控

### 10.1 自动化验证

每个发布的受控样本必须通过以下检查：

| 检查项 | 验收条件 |
|---|---|
| 模式验证 | 值和必需字段符合公式化定义和本协议 |
| 哈希/溯源验证 | 引用的父和输出哈希可解析，事件祖先内部一致 |
| 分割隔离 | 未检测到根源或衍生谱系泄漏 |
| 权利验证 | 所有公开文件解析到已验证的、允许重新分发的权利记录 |
| 注册表验证 | 每个使用的模型/工具/设备/平台标识符解析到冻结的发布注册表条目 |
| 蒙版验证 | 所需蒙版存在、具有兼容的尺寸/变换历史，并使用允许的多标签重叠 |
| 翻拍配准 | 密集翻拍蒙版满足第 7.3 节的误差阈值，或被排除在密集评估之外 |
| C2PA/JSON 一致性 | 当发出审计记录时，其 ingredients/actions 不与权威 JSON 溯源冲突 |
| 捷径审计 | 检测器面对的文件不暴露清单、凭证标记、溯源文件名或非受控元数据线索 |

### 10.2 人工审计

人工审查每个链路/模型/设备层级至少 `1%` 的样本，对包含至少那么多样本的任何层级最低 `100` 个样本。审查者检查：

```text
visible quality and absence of broken generation/edit outputs
whether local masks correspond to the intended changed/content-origin region
registration quality for recaptured locally manipulated samples
correct chain and registry association
attribution and rights-record completeness
privacy, identity-edit, sensitive-document, and prohibited-content filters
```

即：

```
可见质量以及是否存在损坏的生成/编辑输出
局部蒙版是否与预期的变更/内容来源区域对应
翻拍的局部操作样本的配准质量
正确的链路和注册关联
归属和权利记录的完整性
隐私、身份编辑、敏感文档和违禁内容过滤
```

审计失败率、拒绝计数和补救措施包含在发布报告中。

## 11. 必需的基线报告

数据集发布伴随与溯源公式化定义对齐的基线，而非仅一个二值的 AI 分数。

| 预测目标 | 必需的度量或报告 |
|---|---|
| `initial_digital_event` | Macro-F1、逐类召回率、校准误差 |
| `last_acquisition_event` | Macro-F1、逐类召回率（包括 `none`）、校准误差 |
| `chain_event_presence` | 事件平均精度和逐事件性能 |
| `chain_event_order` | 具有至少两个已标注事件的链路上的成对事件顺序准确率 |
| `ai_origin_region`、`ai_edited_region`、`spliced_region` | 在适用的受控样本上的 IoU 和像素/区域 F1；忽略 `uncertain_region` |
| 留出因子 | 按生成器/编辑器家族、处理软件/算法、硬件设备、平台层级、严重性范围和未见链路组合分解的性能和迁移差距 |
| 不确定性与弃权 | 选择性风险/覆盖或等效弃权分析，包括自然评估切片 |
| 权利依赖补充 | 仅公开核心 vs 公开核心加补充的消融实验 |

自然/开放网络真实性评估仅针对已验证标签进行评分。例如，如果一个样本已知经历了特定的受控平台工作流但其更早的创建历史未知，它贡献于已验证处理标签的评估，而不贡献于捏造的起源或负事件分数。

在第二阶段扩展之前，报告受控核心子集上的学习曲线和按链路家族分解的错误。只有当更大的语料库解决了已识别的覆盖或泛化失败时，才值得构建，而非复制简单的衍生品。

## 12. 发布包

公开发布应包含：

```text
authoritative JSON/JSONL manifests
redistributable public image assets and dense masks
source attribution and rights tables
frozen generator/editor, tool/device, and platform workflow registries
deterministic digital recipes and permitted reconstruction instructions
C2PA audit sidecars or audit-validation outputs where created
QA and human-audit report
baseline evaluation report
explicit inventory of restricted supplement assets not distributed as files
```

即：

```
权威 JSON/JSONL 清单
可重新分发的公开图像资产和密集蒙版
来源归属和权利表
冻结的生成器/编辑器、工具/设备和平台工作流注册表
确定性数字配方和允许的重建指令
C2PA 审计附属文件或审计验证输出（如已创建）
QA 和人工审计报告
基线评估报告
未作为文件分发的受限补充资产的显式清单
```

发布报告必须区分：

```text
public files available for direct training
manifests/recipes released without image files due to rights constraints
internal or access-controlled supplement images used in reported experiments
natural evaluation data and the exact verified labels on which it is scored
```

即：

```
可用于直接训练的公开文件
因权利限制发布的清单/配方（不含图像文件）
在报告实验中使用的内部或访问控制的补充图像
自然评估数据以及对其进行评分的精确已验证标签
```

## 13. 参考文献与来源基础

以下来源激励或约束了本协议：

1. Open Images V7，数据集事实与许可指导：
   <https://storage.googleapis.com/openimages/web/factsfigures_v7.html>
2. Wikimedia Commons，在维基媒体之外复用内容的指南：
   <https://commons.wikimedia.org/wiki/Commons:Reusing_content_outside_Wikimedia>
3. Creative Commons Attribution 4.0 International 许可证摘要：
   <https://creativecommons.org/licenses/by/4.0/>
4. Coalition for Content Provenance and Authenticity，C2PA 规范 2.4：
   <https://spec.c2pa.org/specifications/specifications/2.4/specs/C2PA_Specification.html>
5. Chunxiao Li 等，*Bridging the Gap Between Ideal and Real-world Evaluation: Benchmarking AI-Generated Image Detection in Challenging Scenarios*（引入 RRDataset），ICCV 2025：
   <https://openaccess.thecvf.com/content/ICCV2025/html/Li_Bridging_the_Gap_Between_Ideal_and_Real-world_Evaluation_Benchmarking_AI-Generated_ICCV_2025_paper.html>
6. Anisha Pal 等，*Semi-Truths: A Large-Scale Dataset of AI-Augmented Images for Evaluating Robustness of AI-Generated Image Detectors*，NeurIPS 2024 Datasets and Benchmarks Track：
   <https://proceedings.neurips.cc/paper_files/paper/2024/hash/d5cdf7e56422f2a229c497dd89c3b995-Abstract-Datasets_and_Benchmarks_Track.html>
7. Jeongsoo Park 和 Andrew Owens，*Community Forensics: Using Thousands of Generators to Train Fake Image Detectors*，CVPR 2025：
   <https://openaccess.thecvf.com/content/CVPR2025/html/Park_Community_Forensics_Using_Thousands_of_Generators_to_Train_Fake_Image_CVPR_2025_paper.html>
8. Fabrizio Guillaro 等，*A Bias-Free Training Paradigm for More General AI-generated Image Detection*，CVPR 2025：
   <https://openaccess.thecvf.com/content/CVPR2025/html/Guillaro_A_Bias-Free_Training_Paradigm_for_More_General_AI-generated_Image_Detection_CVPR_2025_paper.html>
9. Mingjian Zhu 等，*GenImage: A Million-Scale Benchmark for Detecting AI-Generated Image*，NeurIPS 2023：
   <https://proceedings.neurips.cc/paper_files/paper/2023/hash/f4d4a021f9051a6c18183b059117e8b5-Abstract-Datasets_and_Benchmarks.html>
10. `libvips`，可复现图像处理库文档：
    <https://www.libvips.org/API/current/>
11. `libjpeg-turbo`，JPEG 编解码器文档：
    <https://libjpeg-turbo.org/Documentation/Documentation>
12. Google WebP 编码 API 和 AOMedia `libavif` 参考编码器：
    <https://developers.google.com/speed/webp/docs/api> 和
    <https://github.com/AOMediaCodec/libavif>
13. ImageMagick 缩放文档和 Mozilla `mozjpeg`：
    <https://imagemagick.org/script/resize.php> 和
    <https://github.com/mozilla/mozjpeg>
14. OpenCV 标记检测和单应性文档：
    <https://docs.opencv.org/4.x/d9/d6a/group__aruco.html> 和
    <https://docs.opencv.org/4.x/d9/d0c/group__calib3d.html>
15. Microsoft Playwright 截图文档：
    <https://playwright.dev/docs/screenshots>
16. Hugging Face Diffusers 图生图和修复文档：
    <https://huggingface.co/docs/diffusers/en/using-diffusers/img2img> 和
    <https://huggingface.co/docs/diffusers/en/using-diffusers/inpaint>
17. OpenAI Image API 文档：
    <https://platform.openai.com/docs/guides/image-generation>
18. Google Vertex AI Imagen 图像编辑文档：
    <https://cloud.google.com/vertex-ai/generative-ai/docs/image/edit-images>
19. Adobe Firefly Services API 文档：
    <https://developer.adobe.com/firefly-services/docs/firefly-api/>
20. Content Authenticity Initiative，`c2patool` 文档：
    <https://opensource.contentauthenticity.org/docs/c2patool/>
