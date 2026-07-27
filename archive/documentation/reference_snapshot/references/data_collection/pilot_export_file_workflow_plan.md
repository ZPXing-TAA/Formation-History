# Pilot Export File 自动 Workflow 设计计划

## 1. 背景与目标

本计划面向 pilot dataset 阶段的 `digital_to_digital_file_export` 链路构建。该部分覆盖自创数字源，例如网页、图形、文档式布局、仪表盘、海报、表单等，第一次被渲染、光栅化或导出为图像文件的过程。

该 workflow 不处理真实相机拍摄 root images，也不处理社交媒体平台回传结果本身。它负责生成后续可上传到 social media transmission workflow 的受控 export files。

核心目标：

1. 生成完全自创、权利清晰、可发布的数字源。
2. 使用确定性或高度可复现的渲染流程导出图像文件。
3. 为每个导出图像生成权威 manifest 记录。
4. 为后续 social media transmission 提供 upload queue。
5. 建立 QA 和验收指标，保证 pilot 输出可审计、可复现、可扩展。

## 2. 标签定义

纯自创数字源第一次导出为图像时：

```json
{
  "initial_digital_event": "digital_to_digital_file_export",
  "last_acquisition_event": "none",
  "chain_events": []
}
```

如果导出后又做 resize、crop、JPEG/WebP/AVIF 重压缩，则这些操作不改变 `initial_digital_event`，而应追加到 `chain_events`：

```json
{
  "event_type": "digital_recompression",
  "event_kind": "manipulation_or_processing",
  "order": 1,
  "scope": "global",
  "semantic_change_degree": "none",
  "mask_path": null,
  "operation_registry_ref": "tool_registry_id"
}
```

如果导出的数字源内部嵌入了项目自采相机照片，顶层样本仍可标注为 `digital_to_digital_file_export`，但应在后续版本中通过 `source_branches` 或 dense region metadata 记录嵌入区域的来源。pilot 第一阶段可以先避免嵌入相机照片，以降低复杂度。

## 3. 总体 Workflow

```text
source template definition
  -> source instance generation
  -> source package hashing
  -> split assignment
  -> export recipe selection
  -> renderer execution
  -> exported image validation
  -> manifest row emission
  -> QA report
  -> upload queue generation
```

关键原则：

1. 样本不由文件路径定义，而由 `source_package_hash + recipe_id + renderer_registry_ref` 定义。
2. split 必须在导出前完成，防止同一个 source instance 或近似布局跨 split。
3. detector-facing 图像文件名不得泄漏模板、类别、工具、平台或标签信息。
4. 完整构建日志和 ML-facing manifest 分离。
5. 所有外部字体、图片、图标、CSS、JS 资产必须本地化并纳入 source package hash。

## 4. 目录结构

建议建立如下目录：

```text
pilot_export_workflow/
  sources/
    templates/
      html/
      svg/
    instances/
    embedded_assets/
    fonts/
  recipes/
    export_recipes.yaml
  registries/
    source_templates.json
    digital_sources.jsonl
    tools.json
    rights.jsonl
  outputs/
    images/
    source_packages/
  manifests/
    build_ledger.jsonl
    export_samples.jsonl
    upload_queue.jsonl
  qa/
    validation.jsonl
    summary.md
```

### 4.1 `sources/templates`

存放可复用模板。模板应该是结构化、自创、可参数化的源文件。

第一阶段建议支持：

```text
html_article_page
html_product_page
html_dashboard
html_invoice_like_form
html_social_post_mock
html_event_poster
svg_infographic
svg_chart_card
```

### 4.2 `sources/instances`

每个 source instance 是一个完整可渲染包，包含：

```text
index.html 或 source.svg
local CSS
local fonts
local icons/images
params.json
source_manifest.json
```

### 4.3 `recipes/export_recipes.yaml`

记录导出配置，例如：

```yaml
recipes:
  - id: html_chromium_png_1080x1350
    source_type: html
    renderer: chromium_playwright
    viewport:
      width: 1080
      height: 1350
      device_scale_factor: 1
    output:
      format: png
      strip_metadata: true

  - id: html_chromium_jpeg_1080x1350_q90
    source_type: html
    renderer: chromium_playwright
    viewport:
      width: 1080
      height: 1350
      device_scale_factor: 1
    output:
      format: jpeg
      quality: 90
      strip_metadata: true

  - id: svg_inkscape_png_2048
    source_type: svg
    renderer: inkscape
    output:
      format: png
      width: 2048
      strip_metadata: true
```

### 4.4 `registries`

用于冻结构建时的身份和环境。

`tools.json` 示例：

```json
[
  {
    "tool_id": "chromium_playwright_001",
    "tool_name": "Chromium via Playwright",
    "version": "recorded_at_runtime",
    "role": "html_renderer",
    "determinism_notes": "Network disabled; local fonts/assets only"
  }
]
```

`rights.jsonl` 示例：

```json
{"rights_record_id":"rights_self_authored_001","source_type":"self_authored","license_or_terms_identifier":"project_internal_pilot_license","redistribution_allowed":true}
```

## 5. 核心数据对象

### 5.1 SourceTemplate

```json
{
  "template_id": "html_article_page_v1",
  "source_type": "html",
  "family": "article_page",
  "version": "1.0.0",
  "allowed_splits": ["train", "validation", "controlled_test"],
  "rights_record_ids": ["rights_self_authored_001"]
}
```

### 5.2 SourceInstance

```json
{
  "source_instance_id": "srcinst_000001",
  "template_id": "html_article_page_v1",
  "seed": 18421,
  "split": "train",
  "source_package_path": "outputs/source_packages/srcinst_000001",
  "source_package_hash": "sha256:...",
  "params_hash": "sha256:...",
  "rights_record_ids": ["rights_self_authored_001"]
}
```

### 5.3 ExportSample

```json
{
  "schema_version": "provenance_chain_v1",
  "sample_id": "sample_000001",
  "source_instance_id": "srcinst_000001",
  "root_source_ids": ["digital_source_000001"],
  "source_branches": null,
  "parent_asset_hashes": ["sha256:source-package-hash"],
  "output_asset_hash": "sha256:image-file-hash",
  "decoded_pixel_hash": "sha256:decoded-pixel-hash",
  "split": "train",
  "recipe_id": "html_chromium_png_1080x1350",
  "label_status": "controlled_complete",
  "initial_digital_event": "digital_to_digital_file_export",
  "last_acquisition_event": "none",
  "chain_events": [],
  "dense_masks": {
    "ai_origin_region": null,
    "ai_edited_region": null,
    "spliced_region": null,
    "source_region_id": null,
    "uncertain_region": null
  },
  "registry_refs": {
    "generator_editor_ids": [],
    "tool_ids": ["chromium_playwright_001"],
    "device_ids": [],
    "platform_workflow_ids": []
  },
  "rights_record_ids": ["rights_self_authored_001"],
  "c2pa_manifest_ref": null,
  "secondary_context": {
    "content_family": "article_page",
    "claim_context": "none"
  }
}
```

### 5.4 UploadQueueItem

用于后续 social media transmission：

```json
{
  "queue_item_id": "upload_000001",
  "sample_id": "sample_000001",
  "asset_path": "outputs/images/sample_000001.png",
  "output_asset_hash": "sha256:...",
  "intended_platform_workflow_ids": [
    "wechat_moments_default_001",
    "instagram_post_default_001"
  ],
  "status": "ready"
}
```

## 6. 模板与内容设计

### 6.1 模板覆盖

pilot 第一阶段建议至少覆盖 8 个 source families：

| Family | Source Type | 目的 |
|---|---|---|
| article_page | HTML | 文本密集网页和新闻/博客式布局 |
| product_page | HTML | 商品图、价格、评论、规格组合 |
| dashboard | HTML | 图表、数字面板、表格 |
| invoice_like_form | HTML | 文档、表单、票据式结构 |
| social_post_mock | HTML | 社交媒体截图式视觉，但不复制真实平台 UI |
| event_poster | HTML/SVG | 海报、活动宣传、强排版 |
| infographic | SVG | 矢量图、图标、流程图 |
| chart_card | SVG/HTML | 图表和数据可视化 |

### 6.2 内容生成约束

1. 所有文本必须是自创或程序生成。
2. 不使用真实品牌、真实个人身份、真实敏感文件。
3. 不复制真实平台 UI 到足以构成商标或界面仿冒的程度。
4. 图标、纹理、插图、字体必须来源清晰，并记录 rights。
5. 模板参数应覆盖布局密度、字体、颜色、图片占比、图表类型、纵横比。

### 6.3 防止 shortcut

避免所有 export samples 长得像同一种设计稿。每个 family 至少变化：

```text
aspect ratio
text density
font family
font size range
background style
image/icon presence
color palette
layout grid
export resolution
file format
```

## 7. Renderer 设计

### 7.1 第一阶段 Renderer

优先实现：

```text
HTML/CSS -> Playwright Chromium screenshot/export
SVG -> Inkscape PNG export
```

暂缓：

```text
DOCX -> LibreOffice -> PDF -> raster image
PDF -> raster image
```

原因：

1. HTML 和 SVG 更容易本地化依赖。
2. Playwright/Chromium 的 viewport 和 device scale factor 更容易固定。
3. LibreOffice 的字体替换、分页和版本差异更容易造成不可控变化。

### 7.2 Renderer 运行要求

每次运行必须记录：

```text
renderer name
renderer version
operating system
recipe_id
viewport/page settings
input source package hash
output file path
output file hash
decoded pixel hash
warnings/errors
```

网络访问应禁用。模板不得引用远程 URL。

## 8. Split 策略

split 发生在 source instance 生成后、导出前。

建议 pilot 阶段比例：

```text
train: 70%
validation: 15%
controlled_test: 15%
```

隔离规则：

1. 同一个 `source_instance_id` 的所有导出变体必须在同一 split。
2. 同一个 template seed group 不跨 split。
3. 同一个 embedded asset group 不跨 split。
4. 高相似布局或参数仅微调版本不跨 split。
5. 未来如果嵌入 camera photo，则同一 camera root lineage 不跨 split。

## 9. QA 与验证

### 9.1 Per-sample QA

每个 sample 必须检查：

| 检查项 | 验收条件 |
|---|---|
| source package | 存在且 hash 可复算 |
| recipe | `recipe_id` 能解析到冻结配置 |
| renderer | `tool_id` 能解析到 registry |
| output file | 文件存在，格式正确 |
| file hash | `output_asset_hash` 可复算一致 |
| pixel hash | `decoded_pixel_hash` 可复算一致 |
| dimensions | 与 recipe 预期一致 |
| metadata | detector-facing 文件不包含 EXIF、C2PA、路径、软件调试信息 |
| manifest schema | 必需字段存在，枚举值合法 |
| rights | 每个 public asset 都有可发布 rights record |
| filename leakage | 文件名不含 template、label、platform、renderer、split 之外的语义信息 |
| external assets | 不存在远程 URL 或未登记资产 |

### 9.2 Dataset-level QA

整体检查：

| 检查项 | 验收条件 |
|---|---|
| sample count | 达到目标数量 |
| split ratio | 与设定比例偏差不超过 2% |
| family coverage | 每个 source family 达到最低数量 |
| recipe coverage | 每个 export recipe 达到最低数量 |
| duplicate hash | 无重复输出 hash，除非显式允许 |
| split leakage | 无 source instance、seed group、asset group 跨 split |
| rights completeness | public release 文件 100% 有 rights record |
| QA pass rate | 阻断项 100% pass |

## 10. Pilot 数量目标

建议 pilot 第一阶段目标：

```text
source instances: 300
export recipes per source: 2 to 3
exported images: 600 to 900
reserved manual review samples: >= 80
```

如果目标必须接近 1000 张 export files：

```text
source instances: 350
average exports per source: 3
target exported images: 1050
```

建议 family 最低覆盖：

| Family | Minimum Exported Images |
|---|---:|
| article_page | 120 |
| product_page | 120 |
| dashboard | 120 |
| invoice_like_form | 100 |
| social_post_mock | 100 |
| event_poster | 120 |
| infographic | 100 |
| chart_card | 100 |

剩余数量用于参数长尾、异常宽高比、不同压缩格式和 controlled test。

## 11. 验收指标

### 11.1 功能验收

| 指标 | 验收标准 |
|---|---|
| CLI 可运行 | 一条命令可从 source instances 批量生成 export images |
| Manifest 输出 | 生成 `export_samples.jsonl`，每张图一行 |
| Upload queue | 生成 `upload_queue.jsonl`，可被 social media workflow 消费 |
| Registry refs | 每个 sample 的 `tool_ids`、`rights_record_ids` 可解析 |
| Hash 可复算 | source package hash、file hash、decoded pixel hash 可复算 |
| QA report | 生成 per-sample `validation.jsonl` 和 dataset-level `summary.md` |

### 11.2 数据质量验收

| 指标 | 验收标准 |
|---|---|
| Export image count | 第一阶段不少于 600，完整 pilot 不少于 1000 |
| Controlled complete | 100% samples 为 `controlled_complete` |
| Rights completeness | 100% public files 有 redistributable rights record |
| Metadata stripping | 100% detector-facing outputs 通过 metadata leakage 检查 |
| Renderer registry | 100% outputs 记录 renderer/tool version |
| Source localization | 100% source packages 不依赖外部网络资源 |
| Split isolation | 0 个 source instance 或 asset group 跨 split |
| Broken render rate | 不超过 1%，且 broken outputs 不进入 manifest |
| Manual audit pass | 抽检样本可见渲染错误率不超过 2% |

### 11.3 可复现性验收

| 指标 | 验收标准 |
|---|---|
| Same-machine rerun | 同一环境重跑，输出 file hash 一致率 >= 99% |
| Pixel reproducibility | 同一环境重跑，decoded pixel hash 一致率 >= 99% |
| Source package determinism | 相同 template、seed、params 的 source package hash 一致率 100% |
| Failed reproducibility handling | 不一致样本必须进入 QA failure，不进入 release manifest |

### 11.4 下游衔接验收

| 指标 | 验收标准 |
|---|---|
| Upload queue completeness | 每个 ready sample 都有 queue item |
| Platform input traceability | social media workflow 能通过 `sample_id` 和 hash 找回 parent export |
| No semantic filenames | 上传文件名不泄漏 source family、label、recipe、renderer |
| Chain extension readiness | 平台回传结果可追加 `platform_reencoding` event 并保留 parent hash |

## 12. 推荐开发里程碑

### Milestone 1: Schema and Registry

交付物：

```text
export_recipes.yaml
tools.json
rights.jsonl
source_templates.json
JSON schema or Pydantic models
```

验收：

```text
所有 registry 文件可被 validator 读取
示例 manifest row 可通过 schema validation
```

### Milestone 2: Source Instance Generator

交付物：

```text
HTML templates >= 5
SVG templates >= 2
source instance generator
source package hasher
```

验收：

```text
可生成 >= 50 个 source packages
所有 source packages 无外部 URL
相同 seed 重跑 source package hash 一致
```

### Milestone 3: Renderer Runner

交付物：

```text
Playwright Chromium HTML renderer
Inkscape SVG renderer
output hash and pixel hash computation
```

验收：

```text
可批量导出 >= 100 张图
输出尺寸和格式符合 recipe
renderer version 被记录
```

### Milestone 4: Manifest and QA

交付物：

```text
build_ledger.jsonl
export_samples.jsonl
validation.jsonl
summary.md
```

验收：

```text
每张导出图有完整 manifest row
阻断 QA 项 100% pass
broken outputs 不进入 export_samples.jsonl
```

### Milestone 5: Pilot Export Release

交付物：

```text
>= 1000 exported images
export_samples.jsonl
upload_queue.jsonl
registries freeze
QA summary
restricted inventory if applicable
```

验收：

```text
exported image count >= 1000
controlled_complete = 100%
rights completeness = 100%
split leakage = 0
metadata leakage = 0
source package external dependency = 0
manual audit pass rate >= 98%
```

## 13. 当前建议的 MVP 范围

为了尽快进入可用状态，MVP 不建议一次性覆盖 DOCX/PDF、真实平台 UI、嵌入相机照片、C2PA sidecar 和复杂 dense masks。

MVP 应聚焦：

```text
HTML + SVG
8 source families
3 export recipes
deterministic source package
manifest + QA + upload queue
1000 exported images
```

完成 MVP 后，再扩展：

```text
DOCX/PDF export
embedded real-camera photo regions
C2PA audit sidecars
additional renderers for cross-software evaluation
platform transmission result ingestion
```

