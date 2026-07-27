# Digital File Export 具体执行计划 v1

计划版本：2026-07-02  
适用项目：AIGC Detection / Provenance chain  
状态：类型冻结版；用于与 camera root / AI-generated root 共同回算总量前的 export 分支 concrete plan

## 0. 这份计划的作用

本文件只定义 `digital_to_digital_file_export` 这一类 root 的采集、导出、注册、QA 和 split 规则。

本文件不处理：

1. 真实相机拍摄 root
2. AI-first root
3. 平台回传图像
4. 截图 root，详见 `screenshot_native_root_plan_zh.md`
5. 已存在图像的二次压缩、resize、crop、AI edit、recapture

这些内容分别属于其他计划文件。

## 1. 顶层定义冻结

`digital_to_digital_file_export` 的定义固定为：

> 非 AI 的数字视觉源，第一次被渲染、光栅化或导出为图像文件。

顶层标签固定为：

```json
{
  "initial_digital_event": "digital_to_digital_file_export",
  "last_acquisition_event": "none",
  "chain_events": [],
  "label_status": "controlled_complete"
}
```

### 1.1 明确包含

下列情况计入 `digital_to_digital_file_export` root：

1. 自创 HTML/CSS 页面第一次导出为 JPEG
2. 自创 DOCX/ODT/PDF 页面第一次渲染为 JPEG
3. 自创 PPTX/ODP 单页第一次导出为 JPEG
4. 自创 spreadsheet/chart/report 页面第一次导出为 JPEG

### 1.2 明确排除

下列情况不计入 `digital_to_digital_file_export` root：

1. 操作系统截图、浏览器截图、手机截图  
   - 这些属于 `digital_to_digital_screenshot_capture`，详见 `screenshot_native_root_plan_zh.md`
2. 平台发送接收后的回传文件  
   - 这些属于 `platform_reencoding` 或 audit-only
3. 已有图片的 PNG -> JPEG、JPEG -> WebP、JPEG -> AVIF  
   - 这些属于 `digital_recompression`
4. AI 模型直接生成的第一张图  
   - 这些属于 `model_to_digital_ai_generation`
5. 独立 SVG/vector graphic export  
   - 本期不做
6. layered design export  
   - 本期不做
7. 3D render export  
   - 本期不做
8. 视频抽帧  
   - 本期不做

## 2. v1 类型范围冻结

v1 只保留 4 类 mandatory export family。

| export_family | source_type | 是否 mandatory | 说明 | renderer family |
|---|---|---:|---|---|
| `html_rendered_page` | HTML/CSS | 是 | 文章页、产品页、表单页、社交帖式布局、dashboard | Chromium / Playwright |
| `document_page_export` | DOCX / ODT / PDF | 是 | 文档页、报告页、通知页、简历页 | LibreOffice / Poppler |
| `slide_page_export` | PPTX / ODP | 是 | 演示页、议程页、讲义页、数据页；不做海报式宣传页 | LibreOffice |
| `spreadsheet_chart_export` | XLSX / ODS | 是 | 表格、图表、财务页、报表面板 | LibreOffice |

以下三类在 v1 明确删除，不进入 mandatory，也不进入 stretch：

1. `svg_vector_graphic`
2. `layered_design_export`
3. `3d_render_export`

## 3. Source Family 结构

为了避免 export root 全都长成一种版式，mandatory family 细分如下。

### 3.0 Source Family 总配额

按照当前全局规则，本分支先只冻结 root 总量，不在本文件内提前划分 train / validation / controlled_test。最终 split 等所有 root 文件集齐后，统一按 `8:1:1` 后置分配。

```text
total: 14720
8:1:1 target after collection:
train: 11776
validation: 1472
controlled_test: 1472
```

四个 export family 的数量分配如下：

| export_family | root 总量 | 说明 |
|---|---:|---|
| `html_rendered_page` | 5060 | 网页、表单、dashboard、产品/文章式页面 |
| `document_page_export` | 3910 | 报告、通知、简历、表单/合同样页 |
| `slide_page_export` | 2875 | 演示页、议程页、讲义页、数据页；不做海报式宣传页 |
| `spreadsheet_chart_export` | 2875 | 表格、图表、财务/运营报表 |
| 合计 | 14720 | 只统计 root，不统计 downstream children |

`poster / event poster / 宣传海报` 不进入 v1 digital file export root。若以后需要海报类视觉，应另设为单独补充集或放入 screenshot / web realism evaluation，不在本分支占配额。

### 3.1 HTML family

| family_id | root 总量 | 说明 |
|---|---:|---|
| `html_article_page` | 1035 | 文章、博客、长文本资讯页 |
| `html_product_page` | 1035 | 商品详情、图文混排、价格规格页 |
| `html_dashboard` | 1035 | 图表、指标、表格、统计面板 |
| `html_invoice_like_form` | 978 | 单据、表单、账单、通知单 |
| `html_social_post_mock` | 977 | 社交内容式信息流卡片，但不仿真真实平台 UI |
| 合计 | 5060 | - |

### 3.2 Document family

| family_id | root 总量 | 说明 |
|---|---:|---|
| `doc_report_page` | 1150 | 报告正文页 |
| `doc_notice_page` | 805 | 通知、说明、告示页 |
| `doc_resume_page` | 690 | 简历、履历页 |
| `doc_form_page` | 1265 | 表格页、登记页、合同样页 |
| 合计 | 3910 | - |

### 3.3 Slide family

| family_id | root 总量 | 说明 |
|---|---:|---|
| `slide_agenda_page` | 575 | 议程、章节、目录页；不做海报式封面 |
| `slide_bullet_layout` | 805 | 标题 + 要点页 |
| `slide_data_page` | 920 | 图表数据页 |
| `slide_mixed_media_page` | 575 | 图文混排页，素材均为自制/可发布 |
| 合计 | 2875 | - |

### 3.4 Spreadsheet family

| family_id | root 总量 | 说明 |
|---|---:|---|
| `sheet_table_page` | 805 | 表格主体页 |
| `sheet_chart_page` | 690 | 单图表页 |
| `sheet_finance_report` | 690 | 财务/运营报表页 |
| `sheet_dashboard_page` | 690 | 表格 + 图表混合页 |
| 合计 | 2875 | - |

## 4. 内容与权利约束

所有 source package 必须满足：

1. 文本内容为自创、程序生成或明确可商用/可再分发内容
2. 不包含真实敏感个人信息
3. 不使用真实品牌、真实平台 UI、真实公司内文档
4. 字体、图标、插图、纹理必须记录 rights
5. 所有依赖资产本地化，不允许远程 URL

### 4.1 禁止项

以下内容禁止进入 v1 export root：

1. 扫描真实文档再导出
2. 从互联网页面直接截图充当 export root
3. 拷贝真实平台页面结构到可混淆程度
4. 混入项目相机 root 作为主体内容
5. 混入 AI 生成图片作为主体视觉
6. 海报、活动宣传页、广告 banner、营销主视觉图

如果未来确实需要混合源内容，应进入 compositing / multi-branch 计划，不进入 v1 纯 export root。

## 5. Renderer 阵容冻结

### 5.1 mandatory renderer

| renderer_id | 作用 | collection_role |
|---|---|---|
| `chromium_playwright_v1` | HTML family 渲染导出 | production_pool |
| `libreoffice_export_v1` | DOCX / PPTX / XLSX / ODT / ODP / ODS 导出 | production_pool |
| `poppler_raster_v1` | PDF 到图像中间产物或 JPEG root pipeline | production_pool |

### 5.2 renderer 使用规则

1. HTML family 统一通过 Chromium + Playwright 渲染
2. 文档、幻灯片、表格 family 首选 LibreOffice headless 导出
3. 如果文档先转成 PDF，再经 raster/intermediate image 生成 JPEG root，必须记录 pipeline：
   - `digital_to_digital_file_export` 只标记第一次 detector-facing JPEG 输出
   - 中间 PDF、PNG 或 TIFF 作为 build artifact，不作为 detector-facing root
4. 网络访问关闭
5. 本地字体冻结
6. 渲染版本写入 registry

## 6. 输出格式与 root 口径

为避免 top-level export 和 downstream recompression 混淆，v1 采用以下规则。

### 6.1 root export 主格式

| family | root output |
|---|---|
| HTML | JPEG q=90 |
| Document | JPEG q=90 或工具支持的最高质量 JPEG |
| Slide | JPEG q=90 或工具支持的最高质量 JPEG |
| Spreadsheet | JPEG q=90 或工具支持的最高质量 JPEG |

### 6.2 JPEG-first 使用规则

本期 production root 采用 JPEG-first 口径：凡是 pipeline 能稳定保存成 JPEG 的，都以 JPEG 作为 detector-facing root。

这里的 `detector-facing root` 定义固定为：

> 模型真正看到、且 root manifest 真正入库的第一张图像文件。

这一定义只约束 detector-facing 首图，不要求内部 build pipeline 完全没有中间产物。也就是说：

1. 如果 HTML / DOC / PPT / sheet 的首个可控 detector-facing 图像文件可以固定为 JPEG，则 root 固定为 JPEG。
2. 渲染流水线内部允许出现 PDF、PNG、TIFF 等 build artifact，但它们只能作为内部中间产物保留，不进入 root manifest。
3. 只有最终进入 root pool 的那一张图像文件，才决定该 source instance 的 root 格式。

允许：

1. renderer 直接输出 JPEG，并把该 JPEG 作为 root。
2. renderer 先输出 PDF、PNG 或 TIFF 等 build artifact，再由同一个冻结 recipe 自动生成最终 JPEG；只有最终 JPEG 进入 root manifest。
3. build artifact 必须保留在 source package 或 build log 中，供复验 pipeline，但不进入 detector-facing root pool。

禁止：

1. 把同一 source instance 的 PNG 和 JPEG 同时都标为 root。
2. 把已经进入 root manifest 的 PNG 再另存 JPEG，并仍然当作另一个 root。
3. 临场手动另存格式，不经过冻结 recipe 和 manifest 记录。
4. 把内部 build artifact 事后挪用成“另一个 root”。

如果某条旧 pilot 或特殊工具链已经把 PNG 作为 detector-facing root 入库，那么后续 PNG -> JPEG 只能作为 child，并记录 `digital_recompression`。本期正式 production 不设 PNG root 配额。

## 7. Recipe 冻结

每个 source instance 只能命中冻结 recipe 列表，不允许临场手动导出。

### 7.1 HTML recipes

| recipe_id | viewport | output |
|---|---|---|
| `html_jpeg_1080x1350_q90_v1` | 1080x1350, dpr=1 | JPEG q=90 |
| `html_jpeg_1200x1600_q90_v1` | 1200x1600, dpr=1 | JPEG q=90 |

### 7.2 Document / Slide / Spreadsheet recipes

| recipe_id | pipeline | output |
|---|---|---|
| `office_jpeg_page_q90_v1` | LibreOffice export/raster -> JPEG final | JPEG q=90 |
| `office_jpeg_page_2x_q90_v1` | LibreOffice export/raster at higher scale -> JPEG final | JPEG q=90 |

## 8. Source Instance 与 Split 规则

### 8.1 split 数量

按照全局后置 split 规则，born-digital file export roots 先进入 `pending_split_root_pool`，不在本文件内提前按 renderer 或 source family 切分。

| 项目 | 数量 | 说明 |
|---|---:|---|
| born-digital file export roots | 14720 | 只统计 root，不统计任何派生图 |
| 8:1:1 train target | 11776 | root 集齐后统一后置分配 |
| 8:1:1 validation target | 1472 | root 集齐后统一后置分配 |
| 8:1:1 controlled_test target | 1472 | root 集齐后统一后置分配 |

这个分支的角色是提供 HTML/DOC/PPT/sheet 等非 AI 数字文件导出 hard negative/control，不应接近 camera root 或 AI-generated root 的占比。

### 8.2 split 隔离规则

1. 同一 `source_instance_id` 的全部导出变体必须在同一 split。
2. 同一模板 family 的近似 seed group 不跨 split。
3. 同一 embedded asset group 不跨 split。
4. 同一 source package hash 不跨 split。
5. 同一文档/幻灯片/表格源文件的多页导出不跨 split。
6. split 只在全部 root 文件和 QA 完成后统一生成，不按 renderer 直接决定。

## 9. Registry 字段冻结

每个 export root 必须关联三类 registry：

1. `source_template_registry`
2. `renderer_tool_registry`
3. `rights_registry`

### 9.1 sample 最低字段

```json
{
  "sample_id": "exp_root_000001",
  "split": "pending_split",
  "source_family": "html_article_page",
  "source_instance_id": "srcinst_000001",
  "source_package_hash": "sha256:...",
  "recipe_id": "html_jpeg_1080x1350_q90_v1",
  "output_asset_hash": "sha256:...",
  "decoded_pixel_hash": "sha256:...",
  "initial_digital_event": "digital_to_digital_file_export",
  "last_acquisition_event": "none",
  "chain_events": [],
  "registry_refs": {
    "tool_ids": ["chromium_playwright_v1"],
    "rights_record_ids": ["rights_self_authored_001"]
  }
}
```

## 10. QA 规则

### 10.1 单样本 QA

每个样本必须检查：

| 检查项 | 验收条件 |
|---|---|
| source package 存在 | 可复算 hash |
| renderer registry 可解析 | 有 tool/version |
| recipe 可解析 | 对应冻结 recipe |
| output file 存在 | 格式合法 |
| output hash 可复算 | 一致 |
| pixel hash 可复算 | 一致 |
| dimensions 正确 | 与 recipe 相符 |
| detector-facing metadata 干净 | 无调试/路径泄漏 |
| rights 完整 | 可发布 |
| split 合法 | 不跨 leakage |

### 10.2 数据集级 QA

| 检查项 | 验收条件 |
|---|---|
| family coverage | 每个 mandatory family 均达到最低配额 |
| recipe coverage | 每个 mandatory recipe 均达最低配额 |
| duplicate outputs | 无重复 hash，除非显式白名单 |
| split leakage | 0 |
| rights completeness | 100% |
| broken renders | 不入 manifest |

## 11. 与下游链路的衔接

本分支 root 在当前数量冻结版中只进入以下下游链路：

1. `digital_recompression`，当前数量表只冻结 JPEG q90/q75/q50。
2. `resize_or_crop`
3. `manual_local_retouch`
4. `local_ai_edit`
5. `splicing_or_compositing`
6. `global_ai_regeneration`

但这些 child 不得回写为 export root。`platform_reencoding`、native screenshot 和 recapture 类链路另开文件冻结。

## 12. 数量口径

本文件此刻冻结 root 类型、工作流和 root 总量；不冻结 downstream children 数量，也不提前冻结最终 split manifest。

原因：

1. 你已经明确要把 `camera root`、`digital file export root`、`AI-generated root` 三个分支放在一起统一算
2. export 分支能替代的是总数据集中的一部分“数字源 root”配额
3. 它不能直接 1:1 替代 camera 分支承担的传感器、光学链、EXIF、真实世界采集职责

因此，本文件先冻结：

1. 哪些类型做
2. 哪些类型不做
3. 每种类型如何生产
4. 什么算 root
5. 什么不算 root
6. 每个 source family 的 root 总量

Root 文件集齐后，本分支按全局 `8:1:1` 规则进入 controlled release root pool：

```text
total: 14720 born-digital export roots
train target: 11776
validation target: 1472
controlled test target: 1472
```

这里不再计算 downstream children。Source family 数量已经在 Section 3.0-3.4 冻结；后续派生配额等 root pool 和 split manifest 完全确认后再统一回算。
