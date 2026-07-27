# Event-Content Disentanglement 规格 v1

计划版本：2026-07-04  
适用项目：AIGC Detection / Provenance chain  
定位：定义“模型必须学 chain events，而不是学内容类别代理变量”的数据设计与评测规格  
关联文件：

1. [`AIGC_provenance_chain_training_set_construction_protocol.md`](../../provenance_foundation/AIGC_provenance_chain_training_set_construction_protocol.md)
2. `downstream_provenance_stage_plan_zh.md`
3. `ai_generated_concrete_plan_zh.md`
4. `concrete_camera_capture_plan_zh.md`
5. `digital_file_export_concrete_plan_zh.md`
6. `screenshot_native_root_plan_zh.md`
7. `shortcut_risk_and_mitigation_zh.md`

## 0. 核心目标

本文件只回答一个问题：

> 如何保证模型学到的是 `chain events`，而不是“哪些内容通常会经历这些 event”。

这里的关键不是泛泛的泛化，而是 **event-content disentanglement**：

1. 相同内容，换 event，模型应能分辨。
2. 相同 event，换内容，模型应保持稳定。
3. 不允许内容类别、语义对象、版式类型、UI 类型、题材风格成为 event 的代理变量。

如果做不到这一点，模型学到的就不是 provenance event，而是内容统计相关性。

## 1. 形式化定义

### 1.1 event 目标

本文件沿用下游计划中的 event 词表：

| 简写 | event |
|---|---|
| `R` | `digital_recompression` |
| `C` | `resize_or_crop` |
| `N` | `digital_to_digital_screenshot_capture` |
| `P` | `platform_reencoding` |
| `M` | `manual_local_retouch` |
| `A` | `local_ai_edit` |
| `S` | `splicing_or_compositing` |
| `G` | `global_ai_regeneration` |
| `D` | `digital_to_physical_screen_display -> physical_to_digital_camera_recapture` |
| `T` | `digital_to_physical_print -> physical_to_digital_camera_recapture` |
| `Q` | `digital_to_physical_print -> physical_to_digital_scanner_recapture` |

### 1.2 内容变量

本文件把“内容”定义为 event 之外的视觉语义或版式属性，包括但不限于：

1. 人像 / 多人 / 手部
2. 商品 / 物体 / 食物 / 器物
3. 室内 / 室外 / 夜景 / 建筑 / 自然
4. 文档 / 表格 / dashboard / 图表 / 版式页
5. 聊天界面 / 浏览器页面 / 手机 UI / viewer 页面
6. 插画 / 图形化海报 / 文本卡片
7. 文本密度高低
8. 构图类型
9. 语义对象类别

### 1.3 disentanglement 定义

若模型预测某个 event 的主要依据是下列因素之一，则视为 disentanglement 失败：

1. visual domain
2. prompt family
3. scene family
4. UI family
5. document/layout family
6. object/person category
7. root source

成功标准：

> 在控制内容变量后，模型仍能识别 event；在控制 event 后，模型不会因为内容变量变化而显著漂移。

## 2. 为什么这对本项目是核心问题

本项目天然容易出现下面这种错误学习：

1. 聊天气泡、浏览器页、dashboard 被模型当成 `N`
2. 大段整齐文字被模型当成 export / screenshot / AI-text-heavy
3. 动漫或强风格图被模型当成 `G`
4. 商品白底或抠图边缘被模型当成 `S`
5. 面部磨皮、局部光滑被模型当成 `A`
6. 某些高频平台内容被模型当成 `R` 或 `P`

这些都不是 event 证据，只是内容代理变量。

所以本文件的重点不是“多做一些样本”，而是**把内容分布和 event 分布解耦**。

## 3. 设计原则

### 3.1 同内容多事件

这是第一原则。

同一个 parent 或高度匹配的 parent 内容，应尽可能派生多个不同 event。

理想形式：

```text
same parent content
-> none / clean reference
-> R
-> C
-> M
-> A
-> S
-> G
-> N
-> D/T/Q
```

这样模型不能靠“内容是什么”猜 event，只能靠 event 留下的痕迹。

### 3.2 同事件多内容

每个 event 都必须出现在多种内容域上。

否则模型只是在学：

```text
这类内容通常对应这个 event
```

而不是：

```text
这类 event 在图像上留下了什么证据
```

### 3.3 matched-content counterfactual

每个主要 event 都应有 matched-content 对照：

1. 同一内容，无 event
2. 同一内容，有 event

只有这样，模型才会被迫比较“事件痕迹”，而不是比较“内容语义”。

### 3.4 多层分解，而不是只靠 overall accuracy

后续评测必须拆成：

1. same-parent multi-event
2. matched-content event
3. cross-content same-event
4. held-out content family

如果只看 overall accuracy，这个问题会被掩盖。

## 4. 内容域词表冻结

为了和现有文档保持一致，这里冻结一套跨 root 的内容域词表。

### 4.1 一级内容域

| content_domain_id | 说明 | 与现有文档关系 |
|---|---|---|
| `people_hands_face` | 单人、多人、半身、全身、手部、发丝、面部局部 | 对齐 `photographic_people` 与 camera people-heavy 模块 |
| `objects_products_food` | 单物体、商品、器物、食物、静物 | 对齐 `photographic_objects` |
| `indoor_outdoor_scenes` | 室内、街景、自然、夜景、建筑、窗口、桌面环境 | 对齐 `photographic_scenes` |
| `documents_tables_charts` | 文档页、表格、图表、dashboard、报告、合同、通知 | 对齐 export/document/viewer 体系 |
| `ui_chat_browser_viewer` | 浏览器页、聊天界面、手机 UI、viewer、桌面窗口 | 对齐 screenshot root 主体系 |
| `graphic_illustration_poster` | 插画、图形化版式、海报感图、卡片视觉 | 对齐 `graphic_illustration` |
| `text_heavy_layout` | 强文字区域、海报文字、卡片文字、信息图式版式 | 对齐 `text_heavy_composition` |
| `mixed_composition` | 上面多个域明显混合，无法归入单一主域 | 专门给组合类样本留位 |

### 4.2 二级内容标签

二级标签用于细化风险分析，不直接替代一级内容域。

示例：

1. `single_face_closeup`
2. `multi_person_group`
3. `hands_hair_texture`
4. `product_packaging`
5. `food_closeup`
6. `street_night_scene`
7. `indoor_desk_scene`
8. `report_page`
9. `table_spreadsheet`
10. `dashboard_card`
11. `browser_article_page`
12. `chat_thread_mock`
13. `mobile_settings_ui`
14. `viewer_document_page`
15. `illustration_character`
16. `text_poster_card`

## 5. 每个 event 禁止被哪些内容代理

这一节是本文件最核心的执行规则。

### 5.1 `R` digital_recompression

**禁止的内容代理**

1. 社交媒体风格图
2. 商品图
3. 竖图
4. 文本海报

**正确证据应该是**

1. JPEG 编码伪影
2. chroma subsampling 差异
3. repeated-save 痕迹
4. 高频细节退化模式

**数据要求**

1. `R` 必须覆盖全部一级内容域中的至少 6 类。
2. 同一内容域内既要有 `R`，也要有非 `R`。
3. `R` 不能只从某一 root source 派生。

### 5.2 `C` resize_or_crop

**禁止的内容代理**

1. 海报/卡片版式
2. 长图
3. 商品竖图

**正确证据应该是**

1. 重采样痕迹
2. 几何裁切后的边缘关系变化
3. 像素密度与局部纹理变化

**数据要求**

1. `C` 覆盖人像、文档、UI、场景、商品、插画至少 6 类。
2. 同一 parent 应尽量同时有 clean reference 和 `C` child。

### 5.3 `N` digital_to_digital_screenshot_capture

**禁止的内容代理**

1. 聊天气泡
2. 浏览器外壳
3. 手机状态栏
4. dashboard 栅格

**正确证据应该是**

1. screenshot acquisition path 引入的像素采样特征
2. UI/字体 raster 化方式
3. capture path 对布局与清晰度的影响

**数据要求**

1. `N` 不能只出现在 `ui_chat_browser_viewer` 上。
2. 要有人像图再次截图、商品图再次截图、场景图再次截图、文档图再次截图。
3. screenshot root 与 screenshot child 要分开管理，但在 event 层不能让“UI 内容”成为 `N` 的唯一载体。

### 5.4 `P` platform_reencoding

**禁止的内容代理**

1. 某个平台典型内容风格
2. 某平台 UI 外壳
3. 某类社交图模板

**正确证据应该是**

1. 真实平台 round trip 后的重编码/缩放/metadata 变化

**数据要求**

1. `P` 必须跨多种内容和多种 parent source。
2. 不允许把“发布到平台常见的内容类型”当作 `P` 的主要载体。

### 5.5 `M` manual_local_retouch

**禁止的内容代理**

1. 面部磨皮
2. 商品瑕疵修补
3. 文本去污点

**正确证据应该是**

1. 局部非 AI 修图造成的纹理和统计变化
2. mask 内外的因果差异

**数据要求**

1. `M` 不能只落在人脸上。
2. `M` 需要覆盖：
   - 人脸/皮肤
   - 手部/发丝
   - 物体表面
   - 文档局部
   - 场景局部
3. 每类内容域里既要有 `M`，也要有 `A`，避免“内容决定 edit 类型”。

### 5.6 `A` local_ai_edit

**禁止的内容代理**

1. 只有人脸修复
2. 只有去路人/去物体
3. 只有商品重绘

**正确证据应该是**

1. 局部生成式编辑痕迹
2. 编辑区域与未编辑区域之间的生成统计差异

**数据要求**

1. `A` 覆盖人像、商品、场景、文档/版式中的局部区域。
2. `A` 不能总是比 `M` 更强烈；两者强度分布要有交叠。
3. `A` 与 `M` 必须在 matched-content 场景中对照。

### 5.7 `S` splicing_or_compositing

**禁止的内容代理**

1. 粗糙抠图
2. 海报感拼贴
3. 商品白底贴图

**正确证据应该是**

1. 多源融合边界
2. 阴影/光照/纹理/几何不一致

**数据要求**

1. `S` 既要有高质量 compositing，也要有中等质量 compositing。
2. 不能只保留明显低质样本。
3. `S` 要覆盖真实摄影内容、文档版式内容、graphic 组合内容。

### 5.8 `G` global_ai_regeneration

**禁止的内容代理**

1. 动漫风
2. 强风格化
3. 梦幻色调

**正确证据应该是**

1. 整图再生成造成的全局统计重建
2. 结构保真与纹理生成之间的变化模式

**数据要求**

1. `G` 既要有轻度保真型 regeneration，也要有明显语义/风格变化型 regeneration。
2. 不能只用插画风或强风格作为 `G`。
3. `G` 要覆盖 photograph、document-like、graphic-like 三大类。

### 5.9 `D/T/Q` recapture 事件

**禁止的内容代理**

1. 打印纸纹理本身
2. 显示器反光本身
3. 扫描仪自动增强本身

**正确证据应该是**

1. 载体变换引入的 moire、反射、失真、扫描重建等痕迹

**数据要求**

1. 不要让某一类内容独占 recapture。
2. recapture 要覆盖 photograph、document、UI-like、graphic-like 多类 parent。

## 6. 每个内容域必须覆盖哪些 event

这一节反过来规定：**同一内容不能只对应固定 event。**

### 6.1 一级内容域覆盖矩阵

符号说明：

- `MUST`：必须覆盖
- `SHOULD`：建议覆盖
- `OPTIONAL`：可选

| content_domain_id | `R` | `C` | `N` | `P` | `M` | `A` | `S` | `G` | `D/T/Q` |
|---|---|---|---|---|---|---|---|---|---|
| `people_hands_face` | MUST | MUST | MUST | SHOULD | MUST | MUST | SHOULD | MUST | SHOULD |
| `objects_products_food` | MUST | MUST | MUST | SHOULD | MUST | MUST | MUST | SHOULD | SHOULD |
| `indoor_outdoor_scenes` | MUST | MUST | MUST | SHOULD | SHOULD | SHOULD | SHOULD | MUST | SHOULD |
| `documents_tables_charts` | MUST | MUST | MUST | SHOULD | SHOULD | SHOULD | MUST | SHOULD | MUST |
| `ui_chat_browser_viewer` | MUST | SHOULD | MUST | SHOULD | SHOULD | SHOULD | OPTIONAL | OPTIONAL | OPTIONAL |
| `graphic_illustration_poster` | MUST | MUST | SHOULD | SHOULD | SHOULD | SHOULD | MUST | MUST | OPTIONAL |
| `text_heavy_layout` | MUST | MUST | SHOULD | SHOULD | SHOULD | SHOULD | MUST | MUST | OPTIONAL |
| `mixed_composition` | MUST | MUST | SHOULD | SHOULD | SHOULD | SHOULD | MUST | MUST | SHOULD |

### 6.2 解释

这张矩阵的含义不是“每个 event 数量相同”，而是：

1. 同一内容域不能只和少数 event 绑定。
2. 某个 event 不应依赖单一内容域才能出现。

例如：

1. `people_hands_face` 不能只有 `M/A/G`，也必须有 `R/C/N`。
2. `documents_tables_charts` 不能只有 `N/export-like`，也必须有 `S/R/C`。
3. `ui_chat_browser_viewer` 不能只用来做 `N`，也要有非截图类的 matched 对照。

## 7. same-parent 与 matched-content 的最小设计要求

### 7.1 same-parent multi-event set

每个进入该集合的 parent，至少派生以下事件中的 3 类：

1. `R`
2. `C`
3. `M` or `A`
4. `S` or `G`
5. `N`

优先 parent 类型：

1. `people_hands_face`
2. `objects_products_food`
3. `documents_tables_charts`
4. `ui_chat_browser_viewer`

### 7.2 matched-content event pairs

每个主要 event 至少建立以下对照：

1. clean reference vs `R`
2. clean reference vs `C`
3. clean reference vs `M`
4. clean reference vs `A`
5. clean reference vs `S`
6. clean reference vs `G`
7. clean reference vs `N`

要求：

1. 对照样本内容尽量相同。
2. 除目标 event 外，不引入额外 event。

### 7.3 event-confusion pairs

必须显式构造以下最容易混淆的对照：

1. `M` vs `A`
2. `S` vs `G`
3. `N` vs screenshot-like content but non-`N`
4. `R` vs `P`
5. `C` vs export/layout-induced size difference

## 8. 评测规格

### 8.1 same-parent multi-event evaluation

目的：

> 固定内容，只看 event 变化，模型是否仍能分辨。

报告内容：

1. parent-level grouped accuracy
2. confusion matrix among sibling events
3. event-wise AUROC / F1

### 8.2 matched-content event evaluation

目的：

> 同一内容域内，模型是否根据 event 证据判断，而不是根据内容本身判断。

报告切片：

1. `people_hands_face`
2. `objects_products_food`
3. `indoor_outdoor_scenes`
4. `documents_tables_charts`
5. `ui_chat_browser_viewer`
6. `graphic_illustration_poster`
7. `text_heavy_layout`

### 8.3 cross-content same-event evaluation

目的：

> 固定 event，内容换域后模型是否稳定。

每个主要 event 都要给出跨内容域的分层结果。

### 8.4 held-out content-family evaluation

目的：

> 检测模型是否把某类内容当作 event 代理。

做法：

1. 保留一部分内容二级标签做 held-out。
2. 这些 held-out 内容仍包含训练中出现过的 event。

如果模型在 held-out content family 上显著崩塌，说明内容 disentanglement 失败。

### 8.5 content-only baseline

必须建立一种只利用内容代理的 baseline，例如：

1. visual domain classifier
2. scene/content family classifier
3. OCR density + layout heuristic
4. UI chrome classifier

如果这类 baseline 对 event 任务已经很高，说明 event label 仍被内容污染。

## 9. 构建时的采样规则

### 9.1 parent 采样规则

下游 parent assignment 不能只看数量，要看内容域。

每批 parent 抽样至少要分层：

1. root source
2. content domain
3. scene family / prompt family / source family
4. device / generator / renderer
5. split

### 9.2 event 采样规则

每个 event 的 production batch 必须输出：

1. 该 batch 覆盖了哪些内容域
2. 各内容域占比
3. matched-content 对照是否足够
4. same-parent multi-event 样本数

### 9.3 不允许的采样方式

以下方式禁止：

1. 为了凑 `N` 数量，只抓聊天/浏览器截图
2. 为了凑 `A` 数量，只做脸部 AI 修复
3. 为了凑 `S` 数量，只做粗糙抠图
4. 为了凑 `G` 数量，只做强风格动漫化
5. 为了凑 `R` 数量，只压社交内容图

## 10. Freeze gate

只有同时满足以下条件，才能认为 event-content disentanglement 达标：

1. 每个主要 event 都跨多个内容域覆盖。
2. 每个主要内容域都覆盖多个 event。
3. 已建立 same-parent multi-event 集合。
4. 已建立 matched-content event 对照集合。
5. content-only baseline 不能接近主模型性能。
6. held-out content-family 测试不过度崩塌。
7. `M/A/S/G/N` 等高风险事件没有被单一内容类别代理。

## 11. 对当前项目的直接执行建议

按优先级排序，当前建议立刻做：

1. 给每个 root 和 child 加一级 `content_domain_id`。
2. 给重点样本加二级 `content_subtype_id`。
3. 在 downstream parent assignment 时加入 `content_domain` 分层。
4. 建一个 `same_parent_multi_event_pool`。
5. 建一个 `matched_content_event_pairs` 清单。
6. 在 QA 报表中新增：
   - `event × content_domain`
   - `content_domain × event coverage`
   - `same-parent sibling confusion`

## 12. 最终判断标准

本项目如果想证明模型真的在推测 chain events，而不是在看内容做代理，最终必须满足：

```text
当内容不变而 event 改变时，模型仍能稳定地区分事件；
当 event 不变而内容改变时，模型仍能保持判断一致；
并且这种能力在 unseen content family 上不会显著崩塌。
```

如果做不到这一点，那么这个模型识别的不是 provenance chain，而只是“哪些内容通常伴随哪些处理”的统计偏见。
