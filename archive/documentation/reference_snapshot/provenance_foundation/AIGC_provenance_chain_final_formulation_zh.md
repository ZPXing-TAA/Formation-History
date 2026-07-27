# AIGC 检测：溯源链最终公式化定义

日期：2026-05-24

## 1. 目标

检测问题不应仅被定义为：

```text
Is this image AI-generated?
```

实际的目标是：

```text
Given an observed image, estimate the digital provenance chain that could
have produced it, identify AI or non-AI manipulations within that chain,
localize modified regions when relevant, and report calibrated uncertainty.
```

即：给定一张观测图像，估计可能产生它的数字溯源链，识别链中的 AI 或非 AI 操作，在需要时定位修改区域，并报告校准后的不确定性。

主要的监督信号应强调数字处理流水线：

1. `initial_digital_event`：创建数字视觉资产的已知最早事件。
2. `chain_events`：中间载体转换和操作事件。
3. `last_acquisition_event`：可选的后续采集/翻拍事件，仅在 `initial_digital_event` 之后再次发生采集时才被填充。
4. 辅助标签：操作范围、区域蒙版、语义变化程度、以及轻量级内容上下文。

场景、人像、文档、海报或插画等内容类型是次要的。它们不应定义主要的溯源类别。

## 2. 一条溯源事件链，而非两条

载体转换和操作应在标签模式中区分开来，因为它们描述不同的证据：

| Event Kind | 回答的问题 | 示例 |
|---|---|---|
| `acquisition_or_creation` | 数字视觉资产如何进入链路？ | 相机拍摄、扫描、截图、文件导出、AI 生成 |
| `carrier_transformation` | 已有的数字/物理载体是否发生了状态变化？ | 打印、屏幕显示、相机翻拍、扫描翻拍 |
| `manipulation_or_processing` | 像素或所表示的内容是否被改变？ | 重压缩、缩放、局部 AI 编辑、物体移除、合成 |

它们不构成独立的链路。它们是同一条链路中的有序事件：

```text
initial digital event
  -> zero or more carrier transformations and/or manipulations
  -> optional last acquisition event (only for subsequent recapture/capture)
  -> possible post-acquisition processing
  -> observed image
```

即：

```
初始数字事件
  -> 零或多个载体转换和/或操作
  -> 可选的最后采集事件（仅针对后续翻拍/采集）
  -> 可能的采集后处理
  -> 观测图像
```

对于合成图像，链路推广为溯源图：

```text
source chain A ----\
                    -> compositing/edit event -> final chain -> observed image
source chain B ----/
```

即：

```
来源链 A ----\
              -> 合成/编辑事件 -> 最终链 -> 观测图像
来源链 B ----/
```

只有当多个来源区域合并时才需要图。普通样本可以标注为一条有序链。

## 3. 初始数字事件

### 定义

`initial_digital_event` 是创建被追踪的第一个数字视觉资产的已知最早事件。

对于单源样本，它是图像级标签。对于具有独立来源区域的合成图像，每个来源分支可以有自己的初始事件。

### 类别

| Category | Transform Type | 说明 |
|---|---|---|
| `physical_to_digital_camera_capture` | physical -> digital | 相机传感器首次将物理载体或真实光学状态数字化。内容本身不属于此标签的一部分。 |
| `physical_to_digital_scanner_capture` | physical -> digital | 扫描仪首次将物理载体数字化。载体可以是纸张、打印件或任何可扫描表面；内容类型是分开的。 |
| `digital_to_digital_screenshot_capture` | digital -> digital | 数字显示/帧缓冲状态直接作为图像被捕获。 |
| `digital_to_digital_file_export` | digital -> digital | 非 AI 数字视觉源被导出/光栅化/渲染为图像文件。这包括文档和图形导出，而不将其内容作为顶层标签。 |
| `model_to_digital_ai_generation` | model -> digital | 生成模型直接产生第一个数字图像资产。这包括无条件或提示词引导的全图生成。 |
| `unknown` | unknown | 最早的数字化事件无法可靠获知。 |

### 重要排除

重压缩不是 `initial_digital_event`。

```text
PNG -> JPEG
JPEG -> social-media resized JPEG
JPEG -> WebP
```

这些操作转换的是已存在的数字资产。它们必须被标注为链路处理/操作事件，例如 `digital_recompression` 或 `platform_reencoding`。

## 4. 最后采集事件

### 定义

`last_acquisition_event` 是已创建的数字资产的可选后续采集/翻拍事件。只有当采集事件严格发生在 `initial_digital_event` 之后时，它才被填充。

因此它不是 `initial_digital_event` 的重复。如果一张相机照片被数字编辑和重压缩，但没有被再次采集，则其 `last_acquisition_event` 为 `none`。

对于物理翻拍，需要先有数字到物理的载体转换：

```text
digital asset -> print/screen display/projection -> camera/scanner recapture
```

即：

```
数字资产 -> 打印/屏幕显示/投影 -> 相机/扫描仪翻拍
```

后续直接截图也是数字域中的有效重新采集：

```text
digital asset -> displayed/composed in an interface -> screenshot capture
```

即：

```
数字资产 -> 在界面中显示/组合 -> 截图采集
```

它不一定是完整链路中的最后一个操作。例如，重压缩可能发生在后续采集之后。

### 类别

| Category | Transform Type | 说明 |
|---|---|---|
| `none` | not applicable | `initial_digital_event` 之后没有发生后续采集/翻拍；数字编辑或重压缩仍可能发生。 |
| `physical_to_digital_camera_capture` | physical -> digital | 已创建的数字资产被打印、显示或投影，随后被拍照。 |
| `physical_to_digital_scanner_capture` | physical -> digital | 已创建的数字资产被转移到物理载体上，随后被扫描。 |
| `digital_to_digital_screenshot_capture` | digital -> digital | 已创建的数字资产通过直接截图/屏幕捕获被后续采集。 |
| `unknown` | unknown | 可能发生了后续采集，但其类型无法可靠标注。 |

### 保存和重压缩的标注规则

`digital_to_digital_file_export` 和 `model_to_digital_ai_generation` 是初始事件类别，不是 `last_acquisition_event` 类别。当它们作用于已追踪的数字资产时，应将其表示为相应的链路事件，例如合成/导出处理或 `global_ai_regeneration`。

当数字源表示被制作为被追踪的第一个图像资产时，使用 `digital_to_digital_file_export` 作为 `initial_digital_event`，例如：

```text
editable graphic/layout -> exported image
rendered visual scene -> image
digital document page -> raster image
new digital composite -> flattened output image
```

即：

```
可编辑图形/布局 -> 导出的图像
渲染的视觉场景 -> 图像
数字文档页面 -> 光栅图像
新的数字合成 -> 扁平化输出图像
```

当已追踪的光栅图像仅被转换、缩放或重压缩时，使用处理标签：

```text
camera JPEG -> resized JPEG
screenshot PNG -> compressed WebP
AI PNG -> social-platform JPEG
```

只有当已创建的数字资产通过相机、扫描仪或直接截图被后续采集时，才使用 `last_acquisition_event`。

## 5. 链路事件

每个事件应使用紧凑的通用结构表示：

```json
{
  "event_type": "digital_recompression",
  "event_kind": "manipulation_or_processing",
  "order": 3,
  "scope": "global",
  "region_mask": null,
  "semantic_change_degree": "none"
}
```

### 5.1 载体转换事件

这些事件追踪数字和物理载体之间的转换。它们本身不断言所描绘的内容发生了变化。

| Event Type | Transform Type | 含义 | Label Granularity |
|---|---|---|---|
| `digital_to_physical_print` | digital -> physical | 数字资产被打印到物理表面上。 | global |
| `digital_to_physical_screen_display` | digital -> physical optical state | 数字资产在屏幕上显示，供后续光学翻拍。 | global |
| `digital_to_physical_projection` | digital -> physical optical state | 数字资产被投影，供后续采集。 | global |
| `physical_to_digital_camera_recapture` | physical -> digital | 先前的打印/显示/投影载体被再次拍照。 | global; optional evidence map |
| `physical_to_digital_scanner_recapture` | physical -> digital | 先前的打印物理载体被再次扫描。 | global; optional evidence map |

当翻拍是最新的采集锚点时，其顶层值也记录在 `last_acquisition_event` 中，作为相机采集或扫描仪采集。

### 5.2 操作和处理事件

这些事件改变像素、信号特征或所表示的内容。

| Event Type | 含义 | Scope | Required Dense Label? |
|---|---|---|---|
| `digital_recompression` | 对现有光栅资产进行 JPEG/WebP/AVIF 或类似编码 | global by default | no |
| `platform_reencoding` | 涉及重压缩、缩放或元数据移除的平台/应用输出 | global by default | no |
| `resize_or_crop` | 空间重采样或裁剪 | global | no |
| `color_or_tone_adjustment` | 全局外观调整 | global | no |
| `denoise_or_sharpen` | 对现有像素的滤波处理 | global | no |
| `manual_local_retouch` | 局部人工/手动修改 | local | yes, when controlled |
| `splicing_or_compositing` | 将多个来源区域合并为新资产 | local or multi-region | yes |
| `local_ai_edit` | 影响某区域的 AI 修复、外扩、物体更改、面部更改或背景替换 | local | yes |
| `global_ai_regeneration` | 已有图像被 AI 模型全局转换/再生 | global | full-image label; soft map optional |

### AI 生成 vs AI 编辑

使用以下区分：

| 情况 | Initial/Last Anchor Label | Manipulation Label |
|---|---|---|
| AI 创建图像，且没有保留已有图像资产 | `model_to_digital_ai_generation` | optional `global_ai_generation` summary |
| 已有图像被 AI 局部修改，但其大部分来源溯源得以保留 | 保留来源采集锚点，除非后续翻拍/导出创建了新的被追踪载体 | `local_ai_edit` with required region mask |
| 已有图像被 AI 模型全局再生 | 初始事件保持为来源的初始事件；`last_acquisition_event` 为 `none`，除非后续发生相机/扫描仪/截图采集 | `global_ai_regeneration` |

## 6. 全局标签与密集标签

密集标签对于局部来源混合或局部内容修改是必需的。它们并非每个技术处理事件都需要。

| Label | Granularity | Required When |
|---|---|---|
| `initial_digital_event` | global or per source branch | always, or `unknown` |
| `last_acquisition_event` | global final image | always; use `none` when no subsequent re-acquisition occurs and `unknown` only when a possible later acquisition cannot be resolved |
| `chain_event_presence` | global per event | controlled-chain training samples |
| `chain_event_order` | ordered event list | controlled-chain training samples |
| `ai_origin_region` | dense, overlapping | AI content is inserted/composited or mixed with non-AI regions |
| `ai_edited_region` | dense, overlapping | local AI editing occurs |
| `spliced_region` / `source_region_id` | dense | multiple source assets are composited |
| `recapture_evidence_region` | dense optional | localized physical/display/print recapture evidence is available |
| `uncertain_region` | dense optional | ground truth or evidence is ambiguous |

密集溯源图应该是多标签的，而非互斥的。例如，同一组像素可以同时是：

```text
AI-origin
printed
camera-recaptured
platform-recompressed
```

即：

```
AI 来源的
被打印过的
被相机翻拍过的
被平台重压缩过的
```

## 7. 语义变化程度，而非善意/恶意

不要将 `benign` 与 `malicious` 作为数据集的主要标签。善意与否取决于应用上下文和声明：

```text
retouching may be acceptable in an advertisement
retouching may be material in an identity document
an AI-created image may be acceptable as artwork
the same image may be misleading if claimed as news evidence
```

即：

```
修图在广告中可能是可以接受的
修图在身份证件中可能是关键的
AI 创作的图像作为艺术品可能是可以接受的
同样的图像如果被声称是新闻证据则可能具有误导性
```

取而代之，可选择性地标注一个操作改变可见语义的客观程度：

| `semantic_change_degree` | 含义 | 典型示例 |
|---|---|---|
| `none` | 改变编码或信号呈现，无意图内容变化 | 重压缩、元数据移除、常规缩放 |
| `low` | 改变外观但保留主要描绘事实 | 轻度色调/色彩校正、去噪、小幅修图 |
| `medium` | 有意义地改变描绘元素或布局 | 物体插入/移除、文字更改、背景替换 |
| `high` | 改变身份、事件解释、证据含义，或全局生成/再生内容 | 面部身份编辑、伪造证据区域、全图 AI 生成 |
| `unknown` | 无法可靠标注程度 | 无控或弱来源网络样本 |

这是一个辅助事件属性。它支持后续的声明条件化风险评估，但不应取代溯源标签。

## 8. 链路示例

### 8.1 相机照片经过局部 AI 编辑和重压缩

```text
physical world -> camera photo -> local AI inpainting -> JPEG recompression -> observed image
```

即：

```
物理世界 -> 相机照片 -> 局部 AI 修复 -> JPEG 重压缩 -> 观测图像
```

```json
{
  "initial_digital_event": "physical_to_digital_camera_capture",
  "last_acquisition_event": "none",
  "chain_events": [
    {
      "event_type": "local_ai_edit",
      "event_kind": "manipulation_or_processing",
      "scope": "local",
      "semantic_change_degree": "medium",
      "region_mask": "mask_ai_edit.png"
    },
    {
      "event_type": "digital_recompression",
      "event_kind": "manipulation_or_processing",
      "scope": "global",
      "semantic_change_degree": "none",
      "region_mask": null
    }
  ]
}
```

### 8.2 AI 图像被打印后由手机拍照

```text
AI generation -> print -> camera recapture -> platform recompression -> observed image
```

即：

```
AI 生成 -> 打印 -> 相机翻拍 -> 平台重压缩 -> 观测图像
```

```json
{
  "initial_digital_event": "model_to_digital_ai_generation",
  "last_acquisition_event": "physical_to_digital_camera_capture",
  "chain_events": [
    {
      "event_type": "digital_to_physical_print",
      "event_kind": "carrier_transformation",
      "scope": "global",
      "order": 1
    },
    {
      "event_type": "physical_to_digital_camera_recapture",
      "event_kind": "carrier_transformation",
      "scope": "global",
      "order": 2
    },
    {
      "event_type": "platform_reencoding",
      "event_kind": "manipulation_or_processing",
      "scope": "global",
      "semantic_change_degree": "none",
      "order": 3
    }
  ],
  "dense_labels": {
    "ai_origin_region": "full_image",
    "recapture_evidence_region": "optional_full_image"
  }
}
```

### 8.3 人工数字图形导出为图像

```text
digital design source -> file export -> observed image
```

即：

```
数字设计源 -> 文件导出 -> 观测图像
```

```json
{
  "initial_digital_event": "digital_to_digital_file_export",
  "last_acquisition_event": "none",
  "chain_events": []
}
```

海报、插画或文档等内容可以仅作为辅助上下文标签保留。

### 8.4 相机背景上插入 AI 物体，然后打印并扫描

```text
camera photo ----\
                  -> local AI edit/composite -> print -> scanner recapture -> observed image
AI object source -/
```

即：

```
相机照片 ----\
              -> 局部 AI 编辑/合成 -> 打印 -> 扫描仪翻拍 -> 观测图像
AI 物体来源 -/
```

```json
{
  "source_branches": [
    {
      "source_id": "background",
      "initial_digital_event": "physical_to_digital_camera_capture"
    },
    {
      "source_id": "inserted_object",
      "initial_digital_event": "model_to_digital_ai_generation"
    }
  ],
  "last_acquisition_event": "physical_to_digital_scanner_capture",
  "chain_events": [
    {
      "event_type": "splicing_or_compositing",
      "event_kind": "manipulation_or_processing",
      "scope": "local",
      "semantic_change_degree": "medium",
      "region_mask": "mask_inserted_object.png"
    },
    {
      "event_type": "digital_to_physical_print",
      "event_kind": "carrier_transformation",
      "scope": "global"
    },
    {
      "event_type": "physical_to_digital_scanner_recapture",
      "event_kind": "carrier_transformation",
      "scope": "global"
    }
  ]
}
```

## 9. 最小可操作的训练标注模式

第一个数据集发布应使用紧凑的模式：

```json
{
  "sample_id": "string",
  "initial_digital_event": "physical_to_digital_camera_capture | physical_to_digital_scanner_capture | digital_to_digital_screenshot_capture | digital_to_digital_file_export | model_to_digital_ai_generation | unknown",
  "last_acquisition_event": "none | physical_to_digital_camera_capture | physical_to_digital_scanner_capture | digital_to_digital_screenshot_capture | unknown",
  "chain_events": [
    {
      "event_type": "string",
      "event_kind": "carrier_transformation | manipulation_or_processing",
      "order": 1,
      "scope": "global | local",
      "semantic_change_degree": "none | low | medium | high | unknown",
      "mask_path": null
    }
  ],
  "dense_masks": {
    "ai_origin_region": null,
    "ai_edited_region": null,
    "spliced_region": null
  },
  "secondary_context": {
    "content_family": "optional",
    "claim_context": "optional"
  }
}
```

受控训练数据的必选标签：

```text
initial_digital_event
last_acquisition_event (`none` when no subsequent re-acquisition occurs)
ordered chain_events
scope of every manipulation
dense masks for local AI edits and composites
```

即：

```
initial_digital_event
last_acquisition_event（当无后续重新采集时为 `none`）
有序的 chain_events
每个操作的 scope
局部 AI 编辑和合成的 dense masks
```

可选标签：

```text
semantic_change_degree
recapture evidence maps
content family
claim/context relevance
```

## 10. 计算建模目标

模型应预测一个校准的部分溯源图：

```text
image encoder and forensic evidence branches
  -> initial digital event head
  -> chain event multi-label/order head
  -> last acquisition event head
  -> dense manipulation/source-region decoder
  -> semantic change degree head
  -> calibration and abstention head
```

即：

```
图像编码器与取证证据分支
  -> 初始数字事件头
  -> 链路事件多标签/顺序头
  -> 最后采集事件头
  -> 密集操作/来源区域解码器
  -> 语义变化程度头
  -> 校准与弃权头
```

核心模型输出为：

```text
1. probability distribution over initial_digital_event
2. probability distribution over optional subsequent `last_acquisition_event`, including `none`
3. occurrence and partial ordering of carrier/manipulation events
4. dense AI-edit and composite/source-region maps where applicable
5. calibrated uncertainty and abstention
```

即：

1. `initial_digital_event` 上的概率分布
2. 可选后续 `last_acquisition_event` 上的概率分布，包括 `none`
3. 载体/操作事件的发生与偏序
4. 适用的密集 AI 编辑和合成/来源区域图
5. 校准的不确定性与弃权

最终的取证解释应从此溯源证据推导而来。不应将整个任务坍缩为一个通用的 AI 概率。
