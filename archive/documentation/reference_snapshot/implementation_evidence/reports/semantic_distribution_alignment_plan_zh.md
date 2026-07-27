# 形成历史子项目：相机数据集语义分布对齐计划

日期：2026-07-18

状态：RAISE-only、Qwen3-VL 闭环 V3 已执行；本文同时保留早期 V1/V2 历史记录

## 当前范围冻结：Qwen3-VL 闭环 V3（2026-07-20）

当前有效口径为：

```text
RAISE official records = 8,156
decodable RAISE = 8,153（旧 V3 prompt run 的参考口径）
decoded-RGB exact duplicate correspondences = 309
current full_real_pool / P_cam estimation = 7,844（当前 detector-facing 参考口径）
semantic space = Qwen/Qwen3-VL-Embedding-2B
clusters = K=64, seed=20260720
generated text-to-image pool = 1,500 张
generators = 5 个 production generators，各 300 张
RAW/NEF compute path = disabled
camera hardware/reshoot = not used
```

1,500 不是与 RAISE 一对一。旧 V3 run 以 8,153 张可解码图为参考完成生成；当前 follow-up
prompt quotas 已改为使用 decoded-RGB 去重后的完整 7,844 张 Real。生成侧只需在高层内容类别上
大致遵循该完整 Real 分布，不要求逐 cluster 精确配平。

V3 使用每 cluster 3 张 RAISE anchors，共 192 张；由 `Qwen3-VL-8B-Instruct` 生成可见内容
captions，再按 Qwen embedding cluster quotas 生成。最终 1,500/1,500 成功，artifact error 为 0。
其中 `strict overlap` 是历史分布诊断指标，不是主训练准入标准。当前 detector-facing 重新拟合后
得到的 1,262 + 1,262 只保留为 `semantic_matched_diagnostic_subset`；full pools 才是主数据。

当前唯一主报告为 `raise_qwen3vl_closedloop_1500_report_zh.md`。旧 8,153 条生成计划和旧 1,000 张 pilot 保留为历史基线，不再代表当前要执行的生成总量。

## 历史：V1 范围冻结（2026-07-19）

早期第一版只使用 RAISE 作为真实摄影参考集，并曾提出一对一生成 8,153 张；该生成总量已被上面的 V3 抽样口径取代：

```text
real reference = RAISE TIFF, 8,153 valid images from 8,156 official records
RAW/NEF compute path = disabled
target photographic generated subset = 8,153 images
FiveK / FODB / VISION / Dresden / WIFD = future extension only
```

具体执行边界：

1. 真实侧读取 RAISE 官方 TIFF，不解码 NEF，不引入硬件采集或 ISP 工作。
2. RAISE 的 7 类原生 tags 用于解释统计，CLIP image embedding 聚类用于估计更细的内容语义分布。
3. 生成侧只纳入 `render_style_family=photographic`；插画、海报和图形设计不属于本子项目。
4. 先用 CLIP text-image 相似度重排尚未生成的 photographic tasks；生成完成后必须基于最终图像重新审计，prompt 对齐不能作为最终图像已对齐的证据。
5. 训练候选默认只使用 `production_pool` generator；held-out generator 保持独立评估，避免泄漏。
6. 格式、分辨率、压缩和 metadata shortcut 由 detector-ready export 单独控制，不能用语义对齐结果替代。
7. 官方 TIFF 中 3 张无法完整解码：`r429e7c71t`、`r0bf7f938t`、`ref66cdd9t`。V1 明确排除，不修复、不使用占位图，因此有效 real reference 和目标生成量均为 8,153。

## V1 实际执行结果（2026-07-19）

1. 对 8,153 张有效 RAISE TIFF 提取 `openai/clip-vit-large-patch14` image embeddings，并以 64 个 cluster 建模真实内容分布。
2. 审计原计划中的 31,200 条 `photographic + production_pool` prompts。其 target mass coverage 为 `0.5904575`，normalized JS divergence 为 `0.5249330`，TV distance 为 `0.7048330`。
3. 原 prompt 库严格命中 3,012 条，剩余缺口为 5,141 条；不能仅靠旧 shot-card catalog 完成 RAISE 对齐。
4. 从缺口 cluster 中选择 274 张 RAISE 代表图，使用 Qwen3-VL 只描述可见场景内容，274 条 caption 全部成功。
5. caption prompts 展开为 5,480 条候选，覆盖 5 个 production generators 和每 prompt 4 个 seeds；按 cluster 缺口精确选择 5,141 条。
6. 最终计划为 `3,012 + 5,141 = 8,153` 条。64 个 cluster 均与 RAISE 有效计数完全一致，无重复 `task_id` 或 `generation_request_id`，全部为 `photographic + production_pool`。

服务器主要产物：

```text
/data4/xzp/provenance_chain_ai_root/semantic_alignment/raise_only_v1/
/data4/xzp/provenance_chain_ai_root/runs/raise_aligned_photo_v1_20260719/tasks.jsonl
/data4/xzp/provenance_chain_ai_root/runs/raise_aligned_photo_v1_20260719/tasks.sqlite3
```

这里的精确对齐是“生成任务的目标 cluster 配额精确”；最终图像生成后仍需重新提取 image embeddings 并审计，不能把 prompt-side 对齐当成最终 image-side 结论。

### Pilot 1000 成图审计

1,000 张 pilot 已完成，5 个 production generators 各 200 张，生成失败为 0；artifact 验证无缺图、hash error 或重复像素组。最终图像的 normalized JS divergence 为 `0.131069`，TV distance 为 `0.329698`，target mass coverage 为 `0.976450`。这证明 RAISE-derived prompt 方法有效，但也确认成图 cluster 会相对 task-side 配额漂移。

完整生成、artifact、人工巡检和语义测量结论见 `raise_pilot1000_qwen3vl_consolidated_report_zh.md`。

### Qwen3-VL-Embedding V2 重新测量（2026-07-20）

在不重新生成图片的前提下，将全部 8,153 张有效 RAISE 和同一批 1,000 张 generated pilot 统一转换为 512px、quality 95、4:4:4 的 JPEG semantic proxies，再使用 `Qwen/Qwen3-VL-Embedding-2B` 从头提取 2,048 维 embeddings、重建 RAISE clusters 并回验。K=64 的五个 seeds 得到 normalized JS `0.07558–0.09049`、TV `0.24449–0.27824`、target mass coverage `0.98737–1.00000`、strict overlap `720–758`。因此 V2 认为真实 aggregate drift 低于旧 CLIP 单次估计，但漂移仍存在。

该 1,000 张报告现为历史基线。V3 已同步重建 Qwen prompt anchors 和 quotas，并完成 1,500 张闭环生成；当前主报告见 `raise_qwen3vl_closedloop_1500_report_zh.md`。

## 0. 核心决定

本子项目不强行沿用主项目中的 `shot cards x slots` 采集协议。

这里的核心目标是：

```text
P_cam(z) ~= P_gen(z)
```

其中：

- `P_cam(z)` 是已有真实相机数据集中图像内容语义变量 `z` 的分布；
- `P_gen(z)` 是生成、编辑、inpainting、i2i、composite 样本中同一语义变量 `z` 的分布；
- `z` 描述内容、场景、主体、光照、构图、纹理和复杂度，不描述 provenance chain。

也就是说，我们不是让公开 camera dataset 映射到固定 `SC001-SC045`，而是先从真实摄影数据本身抽取语义分布，再让 AI 生成和编辑样本向这个真实分布对齐。

## 1. 为什么需要语义分布对齐

形成历史模型只应根据形成状态证据进行判断，而不能靠内容捷径。

需要避免的典型 shortcut 包括：

1. `real` 多为自然风光，而 AI 多为人物、商品或概念插画。
2. `real` 多为普通摄影构图，而 AI 多为美学化、干净、过度戏剧化构图。
3. `real` 包含低纹理、过曝、欠曝、室内混光、模糊、反光、屏幕和文字，而 AI 样本缺少这些情况。
4. 某些形成历史只出现在某些内容类别中，例如 `inpaint_pixel_local` 总是物体移除，`text_to_image` 总是风景或人像。
5. 模型学到数据集来源、分辨率、格式、metadata、压缩方式或 prompt 美学，而不是形成历史。

因此，所有主要形成历史类型下的内容分布都应尽量接近真实相机图像分布：

```text
P(z | real)
~= P(z | text_to_image)
~= P(z | i2i_global)
~= P(z | i2i_global_local_semantic)
~= P(z | inpaint_pixel_local)
~= P(z | composite)
```

允许少量例外，但必须被标记为 challenge/evaluation stratum，而不是默认训练分布。

## 2. RAISE 当前范围与未来候选数据集

当前 V3 的计算、采样和报告仍只读取 RAISE。下表中其他数据集仅保留为未来扩展记录，不参与当前目标分布。

| 数据集 | 大致量级 | 对本子项目的价值 | 语义标签可用性 | 建议用途 |
|---|---:|---|---|---|
| RAISE | 8,156 条官方记录；8,153 张有效 TIFF | 真实相机摄影内容丰富 | 自带 7 类 tags：`outdoor`, `indoor`, `landscape`, `nature`, `people`, `objects`, `buildings` | V1 唯一真实语义分布 anchor；不读取 RAW/NEF |
| MIT-Adobe FiveK | 5,000 张 RAW/DNG；另有 5 位专家修图版本，约 25,000 张 TIFF | 真实摄影 + 专家后处理，适合覆盖“轻后处理 real” | 有 `location`, `time`, `light`, `subject` 等语义字段 | 优先 anchor；适合构建光照/主体/后处理分层 |
| Forchheim / FODB | 23,000+ 张图像；143 个 scenes；27 台 smartphone cameras；每图多质量版本 | 可较好分离 scene content 与 forensic trace，并含社交平台质量版本 | scene 结构强，但需进一步语义抽取 | 优先用于 content-forensic 解耦和 social robustness |
| VISION | 34,427 张 images；1,914 个 videos；35 个移动设备；含 native/social versions | 手机真实图像 + 社交平台版本，贴近现实传播 | 主要按 device/native/social/flat/generic 组织 | 用于 smartphone 和 social robustness；语义需重抽 |
| Dresden Image Database | 约 16,961 JPEG + 1,491 RAW；73 设备；25 camera models | 经典 source-camera forensic benchmark | 有场景结构，但语义粒度有限 | 可做 camera/source 泛化补充，不作为主语义 anchor |
| WIFD / Warwick | 58,600+ 张图像；14 台 camera；多曝光设置 | 设备指纹和曝光参数压力测试 | 语义不是核心 | 可做曝光/设备 forensic stress，不优先做语义分布 anchor |
| 本地 `real_pilot` | 当前已有真实照片 pilot | 内部可控、路径和 manifest 已在项目内 | 需统一语义抽取 | 用于 pipeline smoke test 和人工 QA |

以下优先级为后续扩展记录，不属于当前 V1：

原第一优先级：

```text
FiveK + RAISE + FODB
```

第二优先级：

```text
VISION + Dresden
```

专项压力测试：

```text
WIFD + 本地 real_pilot
```

## 3. 统一语义变量 `z`

`z` 应由结构化字段和 embedding 字段共同组成。

### 3.1 结构化语义字段

每张图像至少抽取以下字段：

```json
{
  "scene_type": "indoor | outdoor | street | nature | landscape | room | office | kitchen | document_like | screen_like | unknown",
  "primary_subjects": ["people", "building", "plant", "text", "screen", "vehicle", "food", "product", "sky", "water", "object"],
  "lighting": "daylight | artificial | mixed | low_light | night | backlit | overexposed | underexposed | unknown",
  "composition": "wide_shot | medium_shot | close_up | macro_like | portrait | tabletop | document_flatlay | low_texture_field | cluttered_scene | unknown",
  "texture_profile": "high_frequency | low_texture | repetitive_pattern | text_dense | glossy_reflective | transparent_reflective | fabric_fiber | natural_texture | unknown",
  "semantic_complexity": "low | medium | high",
  "text_presence": "none | sparse | dense",
  "face_presence": "none | single | multiple",
  "privacy_risk": "none | face | license_plate | private_document | private_screen | other_sensitive",
  "aesthetic_style": "casual_photo | dslr_photo | edited_photo | social_snapshot | product_like | unknown"
}
```

字段可以允许多标签。不要为了整齐而强迫单标签；真实照片经常同时属于多个语义区域，例如“室内 + 人物 + 屏幕 + 混光”。

### 3.2 连续语义 embedding

同时保存连续 embedding：

```text
e_clip / e_siglip / e_dinov2 / e_mllm
```

建议第一版至少保留：

- 一个 image-text 对齐 embedding，如 CLIP 或 SigLIP；
- 一个视觉自监督 embedding，如 DINOv2；
- 一个 MLLM caption 或结构化描述，用于人工审计。

结构化字段便于配额控制；embedding 便于软聚类和距离度量。两者都需要。

## 4. 语义抽取流程

### 4.1 输入

对所有 camera dataset 建立统一索引：

```json
{
  "image_id": "...",
  "dataset": "RAISE | FiveK | FODB | VISION | Dresden | WIFD | real_pilot",
  "image_path": "...",
  "native_width": 0,
  "native_height": 0,
  "format": "...",
  "camera_make": "...",
  "camera_model": "...",
  "source_split": "...",
  "native_dataset_tags": {}
}
```

其中 `native_dataset_tags` 保存原始数据集自带标签，例如 RAISE 的 7 类 tags、FiveK 的 `location/time/light/subject`、FODB 的 scene id 等。

### 4.2 抽取器

第一版可组合使用：

1. 原始 dataset metadata parser。
2. CLIP/SigLIP embedding extractor。
3. DINOv2 或类似视觉 embedding extractor。
4. MLLM captioner，输出简短 caption 和结构化 JSON。
5. OCR，用于 `text_presence` 和 document/screen/text-dense 判断。
6. face detector，用于 `face_presence` 和隐私风险标记。
7. object detector 或 open-vocabulary detector，用于主体多标签。

所有抽取器输出必须保留版本：

```json
{
  "extractor_name": "...",
  "extractor_version": "...",
  "model_id": "...",
  "run_id": "...",
  "created_at_utc": "..."
}
```

### 4.3 人工 QA

每个数据集至少人工抽查：

```text
min(200, 5% of dataset)
```

QA 重点不是追求完美 caption，而是检查：

- 大类 scene_type 是否稳定；
- people/text/screen/low-light/low-texture/reflection 是否漏标；
- privacy_risk 是否保守；
- 生成后验配额会不会被错误标签带偏。

## 5. 估计 `P_cam(z)`

### 5.1 基于结构字段的分布

先统计低维交叉分布：

```text
scene_type
scene_type x lighting
scene_type x primary_subjects
scene_type x composition
scene_type x texture_profile
lighting x texture_profile
primary_subjects x text_presence
```

不要一开始就做过高维全交叉，否则大量 bin 会稀疏。

### 5.2 基于 embedding 的软聚类

在 embedding 空间中聚类：

```text
K = 50, 100, 200
```

每个 cluster 保存：

- 代表性真实相机样本；
- 结构化字段分布；
- dataset/source 分布；
- 分辨率、格式、压缩分布；
- privacy/risk 统计；
- 是否适合作为生成 prompt anchor；
- 是否只适合 evaluation/challenge。

聚类不应只由单个数据集主导。如果某个 cluster 几乎全来自某一数据集，需要判断这是合理语义现象，还是 dataset shortcut。

### 5.3 建议的 `P_cam(z)` 版本

第一版可以维护三种真实分布：

```text
P_cam_all(z)
P_cam_photo_core(z)
P_cam_challenge(z)
```

含义：

- `P_cam_all(z)`：所有可用真实相机图像。
- `P_cam_photo_core(z)`：剔除过强隐私风险、过小分辨率、极端特殊内容后的主训练参考分布。
- `P_cam_challenge(z)`：低光、强反光、屏幕、密集文字、低纹理、社交重压缩等挑战样本分布。

生成/编辑主训练集优先对齐 `P_cam_photo_core(z)`；鲁棒性和压力测试对齐或覆盖 `P_cam_challenge(z)`。

## 6. 生成与编辑样本如何对齐

### 6.1 对每个形成历史都对齐语义分布

每个主要 history type 都应单独对齐真实相机语义分布：

```text
P_gen(z | text_to_image) ~= P_cam_photo_core(z)
P_gen(z | i2i_global) ~= P_cam_photo_core(z)
P_gen(z | i2i_global_local_semantic) ~= P_cam_photo_core(z)
P_gen(z | inpaint_pixel_local) ~= P_cam_photo_core(z)
P_gen(z | composite) ~= P_cam_photo_core(z)
```

不能只让整体 `P_gen(z)` 对齐。如果某个 history type 的内容分布单独偏移，模型仍然能用内容捷径预测历史。

### 6.2 生成配额

对每个 semantic bin `b`，定义：

```text
target_count(history_type, b)
  = round(total_count(history_type) * P_cam_photo_core(b))
```

低频但重要的 challenge bin 可以设最小覆盖：

```text
min_count_per_important_bin
```

例如：

- 低纹理 sky/wall/paper；
- 密集文字；
- screen-like；
- low-light/night；
- reflective/transparent；
- people/portrait；
- tabletop/product；
- street/building/vehicle。

### 6.3 Prompt / edit recipe 构造

prompt 不应直接复制 camera 图像的个人、地点或敏感细节。应从 semantic bin 抽象出安全描述：

```text
真实样本语义：
  indoor, artificial light, tabletop, product packaging, sparse text, glossy reflection

生成 prompt anchor：
  a casual indoor tabletop photo of packaged household objects under artificial light,
  sparse small printed text, mild glossy reflections, ordinary phone-photo composition
```

对局部编辑类样本：

- `inpaint_pixel_local` 的 mask 应来自语义合理区域；
- `i2i_global_local_semantic` 的语义变更区域应与同一 bin 的真实内容一致；
- composite 的插入对象/区域不得把样本推离原 semantic bin，除非该变化就是目标实验条件。

### 6.4 生成后回验

不要相信 prompt 标签。每张生成/编辑后的最终图像都必须重新通过同一套 semantic extractor：

```text
generated image -> z_hat
```

然后比较：

```text
z_hat vs target semantic bin
```

不匹配时：

- 轻微偏移：记录实际 `z_hat`，重新计入分布；
- 严重偏移：进入 reject 或 reserve；
- 生成器经常偏离某些 bin：调整 prompt 或换生成器。

## 7. 对齐评估指标

### 7.1 离散分布指标

对结构化字段和 semantic bins 计算：

```text
JS divergence
KL divergence with smoothing
total variation distance
per-bin coverage
under-covered bins
over-represented bins
```

报告时至少按 history type 分开：

```text
D(P_gen(z | H=h), P_cam_photo_core(z))
```

### 7.2 连续 embedding 指标

在 CLIP/SigLIP/DINOv2 embedding 空间计算：

```text
MMD
Fréchet distance
nearest-neighbor camera coverage
Earth Mover's Distance / optimal transport
```

最近邻检查尤其重要：如果大量生成图只靠少数 camera anchor cluster，就说明语义覆盖不够。

### 7.3 Shortcut probe

训练一个只看语义变量的 probe：

```text
z -> history_type
```

如果这个 probe 能高准确率预测 history type，说明语义 shortcut 仍然存在。

第一版验收目标：

```text
semantic-only probe macro-F1 接近随机或明显低于图像取证模型
```

同时训练一个 metadata/format probe：

```text
format + resolution + compression + dataset_id -> history_type
```

如果该 probe 有效，说明还存在非内容捷径。

## 8. Split 与泄漏控制

### 8.1 来源泄漏

同一真实相机原图及其所有派生样本不能跨 split：

```text
source_image_id group must stay within one split
```

### 8.2 语义近邻泄漏

对 embedding 最近邻过近的样本建立 semantic-neighbor group。若同一真实 anchor 生成了多个历史类型样本，这些派生样本需要整体进入同一 split，或明确进入 paired evaluation。

### 8.3 Dataset/source 平衡

split 时要分层控制：

- dataset；
- camera/source group；
- semantic bin；
- history type；
- generator/editor；
- postprocessing；
- privacy/risk status。

不能让某个 split 主要由某个 camera dataset 或某个 semantic cluster 构成。

## 9. 第一版最小实验

建议先做一个小型对齐 pilot：

```text
camera anchors:
  FiveK: 1,000
  RAISE: 1,000
  FODB or VISION: 1,000

history types:
  real
  text_to_image
  i2i_global
  i2i_global_local_semantic
  inpaint_pixel_local
  real_splice / composite
```

每个 history type 先做：

```text
500 - 1,000 samples
```

pilot 交付物：

1. `camera_semantic_manifest.jsonl`
2. `semantic_bins.json`
3. `camera_distribution_summary.json`
4. `generation_quota_by_bin.json`
5. `generated_semantic_audit.jsonl`
6. `alignment_report.md`

退出标准：

- 每个 history type 的主要 semantic bins 覆盖接近 camera anchor；
- semantic-only probe 无法可靠预测 history type；
- 生成后回验通过率达到可接受水平；
- 人工 QA 能确认代表性 bins 没有明显 prompt 美学偏移；
- 低纹理、文字、屏幕、反光、低光、人像、普通室内、街景建筑等关键 bins 都有覆盖。

## 10. 与主项目 shot cards 的关系

主项目 shot cards 可以作为解释性 ontology 或 fallback label，但不是本子项目的数据组织核心。

可选使用方式：

1. 给 semantic bins 附加近似 `shot_card_like_tags`，方便与主项目沟通。
2. 对公开 camera dataset 缺少的内容类型，用本地 shot-card 数据或 born-digital 数据补充。
3. 对 AI 生成 prompt 做 sanity check，避免生成结果远离真实摄影内容。

禁止使用方式：

1. 不要求公开 camera dataset 硬映射到 `SC001-SC045`。
2. 不要求生成样本按 `S01-S10` slot 结构生产。
3. 不把主项目的采集 protocol 当作本子项目的核心贡献。

一句话边界：

> 主项目用 shot cards 控制自采图像的内容和采集条件；本子项目用已有 camera datasets 估计真实摄影语义分布，并让生成/编辑样本在语义分布上与其对齐。

## 11. 参考来源

- RAISE: https://loki.disi.unitn.it/RAISE/
- MIT-Adobe FiveK: https://groups.csail.mit.edu/graphics/fivek_dataset/
- MIT-Adobe FiveK metadata/tool wrapper: https://github.com/yuukicammy/mit-adobe-fivek-dataset
- VISION paper: https://link.springer.com/article/10.1186/s13635-017-0067-2
- Forchheim Image Database paper: https://arxiv.org/abs/2011.02241
- Warwick Image Forensics Dataset paper: https://arxiv.org/abs/2004.10469
