# 本轮 Refine 规则汇总

版本：2026-07-05  
适用范围：AIGC Detection / Provenance chain  
作用：汇总本轮对 root 格式、AI prompt、screenshot partial provenance、practical editing/compositing、shortcut 风险控制等内容的 refined concrete rules。  

---

## 1. 本轮 refine 的目标

这轮 refine 不是改总量逻辑，而是把几个容易含糊、容易被 shortcut 利用、或者容易在执行时走偏的环节收紧成可执行规则：

1. detector-facing 首图格式口径
2. AI-generated root 的 prompt 分布与 camera capture 分布对齐
3. screenshot root 中 open-web / app 页面截图的 partial provenance 口径
4. `manual_local_retouch`、`local_ai_edit`、`splicing_or_compositing` 的现实修改约束
5. 防止模型学到格式、内容、工具、设备、页面类型等 shortcut，而不是 chain event

---

## 2. detector-facing 首图格式规则

### 2.1 核心定义

`detector-facing root` 固定定义为：

> 模型真正看到、且 root manifest 真正入库的第一张图像文件。

这个定义约束的是 detector-facing 首图，不要求内部流水线完全没有中间产物。

### 2.2 born-digital file export 规则

对 HTML / DOC / PPT / sheet：

1. 如果首个可控 detector-facing 图像文件可以直接固定成 JPEG，则 root 固定为 JPEG。
2. 内部允许有 PDF / PNG / TIFF 等 build artifact。
3. 这些 build artifact 只能作为内部中间产物保存，不进入 root manifest。
4. 不允许把内部中间产物再拿出来另算一个 root。

### 2.3 AI-generated root 规则

对 AI root：

1. 如果 generator/API 支持直接请求 JPEG，则 production 优先请求 JPEG。
2. 如果 generator 只能原生输出 PNG / WebP，则该原生输出就是 root。
3. 原生 PNG / WebP 之后再转 JPEG，只能算 child，不能反写成 root。

### 2.4 screenshot root 规则

对 screenshot root：

1. 如果截图工具原生支持直接保存 JPEG，则 production 优先保存 JPEG。
2. 如果系统 native screenshot 只能稳定输出 PNG，则 PNG 就是 root。
3. PNG 之后再转 JPEG，只能算 child，不能冒充 root。

### 2.5 一句话总结

本轮正式口径不是“强迫一切都变成 JPEG”，而是：

> 只要首个可控 detector-facing 图像文件能直接固定为 JPEG，就固定为 JPEG；否则保留原生首图格式，后续转换只算 child。

---

## 3. AI prompt program refine

### 3.1 目标

AI root 的 prompt program 不能只覆盖内容类别，还必须在 shot-level distribution 上尽量对齐 camera root 的固定拍摄结构。

换句话说，我们希望模型看到：

1. AI root 和 camera root 共享接近的内容轴
2. AI root 和 camera root 也共享接近的视角、距离、曝光感、镜头感分布

而不是让模型靠“这个看起来像海报 / 像人像 / 像夜景”去猜来源。

### 3.2 与 camera 的结构对齐

camera 侧已经冻结：

- `camera_anchor_module`
- `camera_anchor_card_id`
- `S01-S10`

因此 AI 侧新增：

- `prompt_slot_variant`
- `view_geometry_bucket`
- `distance_bucket`
- `lens_feel_bucket`
- `exposure_feel_bucket`
- `orientation_policy`
- `slot_alignment_confidence`

### 3.3 `prompt_slot_variant` 与 `S01-S10` 的映射

AI 侧固定映射为：

| prompt_slot_variant | 对齐相机 slot | 含义 |
|---|---|---|
| `PV_S01_base_view` | `S01` | 标准参考视图 |
| `PV_S02_darker` | `S02` | 更暗一档的曝光感 |
| `PV_S03_brighter` | `S03` | 更亮一档的曝光感 |
| `PV_S04_ultrawide_like` | `S04` | 更广视角、更强透视 |
| `PV_S05_tele_like` | `S05` | 更窄视角、背景压缩更强 |
| `PV_S06_left_oblique` | `S06` | 左侧斜视角 |
| `PV_S07_right_oblique` | `S07` | 右侧斜视角 |
| `PV_S08_high_angle` | `S08` | 高机位俯拍 |
| `PV_S09_low_angle` | `S09` | 低机位仰拍 |
| `PV_S10_distance_shift` | `S10` | 距离变化引起景别变化 |

### 3.4 AI 数量逻辑被细化到了四层

production_pool 的 AI root 现在按以下顺序分配：

```text
model
-> prompt_family
-> camera_anchor_module
-> camera_anchor_card_id
-> prompt_slot_variant
```

这意味着 AI root 不再是“先定模型和 family，剩下随便生成”，而是要对齐到相机侧已经冻结的 card-slot 结构。

### 3.5 特殊 card 的例外规则

一些 card 允许有限偏移，比如：

1. `SC014` 天空/云：适当提高 `brighter`
2. `SC015` HDR：适当提高 `darker`
3. `SC036/SC037` 屏幕：适当提高 `darker`
4. `SC040-SC042` 低光：适当提高 `darker`
5. `SC043` 闪光灯物体：适当提高 `brighter`

但这些偏移只允许在小范围内改变 slot-like 分布，不能改掉 card quota 本身。

---

## 4. Screenshot root 的 partial / uncertain 规则

### 4.1 不新建 `uncertain` 标签

本轮明确：

> `uncertain`，在现有 protocol 里统一落到 `verified_partial`，不另造新 label。

原因是这些样本通常可以确认：

1. 截图动作确实发生了
2. 截图路径可以记录
3. 文件 hash 可以核对

但不能完全确认：

1. 页面更早的完整 provenance
2. 页面内部所有素材的来源
3. 图像文件是否总能公开再发布

### 4.2 `verified_partial` 的使用边界

允许进入 `verified_partial` 的典型样本：

1. 常用网站页面截图
2. 第三方 app 页面截图
3. 公共新闻页、商品页、论坛页、地图页、视频播放器壳层截图

这类样本：

1. 可进入 realism evaluation / challenge evaluation
2. 不进入 `500k` public controlled train core
3. rights 不清楚时，只发 manifest / hash / 内部评测记录

### 4.3 screenshot 中的 UI chrome shortcut 要去掉

这轮我们又把 screenshot 的一个关键 shortcut 明确收紧了：

> 浏览器标签栏、地址栏、桌面标题栏、任务栏、手机状态栏、电量/时间/运营商图标、手势条这类全局 UI chrome，也属于 screenshot shortcut 风险，默认不进入 detector-facing screenshot 资产。

这里需要区分：

1. 页面/app 自身的内容型 UI
   - 可以保留
2. 系统级或浏览器级外壳 UI
   - 默认去掉

因此 screenshot 侧的正式口径变成：

1. 尽量用 `viewport_content`、`selected_region`、`pre_save_content_crop` 这类路径直接拿到 content-only detector-facing 图像
2. 不能稳定去掉全局 chrome 的路径，不作为 `controlled_complete` screenshot root 主 production 路径
3. 必要时可以保留 raw full-window/full-screen 图作为 audit-only 证据，但不让它成为 detector-facing root

---

## 5. Practical editing / compositing refine

### 5.1 核心原则

`manual_local_retouch`、`local_ai_edit`、`splicing_or_compositing` 不允许再做成随机编辑。

要求改成：

> 修改必须发生在真实用户现实中会改的地方，并且修改动机必须可解释。

### 5.2 允许的 modification intents

本轮冻结了 8 类：

1. `portrait_beauty_cleanup`
2. `object_cleanup`
3. `background_clutter_removal`
4. `document_text_patch`
5. `screen_ui_patch`
6. `product_presentation_fix`
7. `insert_or_replace_object`
8. `poster_layout_replace`

### 5.3 明确禁止的行为

以下做法不再允许进入 `controlled_complete` production：

1. 随机 polygon mask
2. 没有现实理由的 arbitrary 局部重绘
3. 在明显不合理的位置插入对象
4. 纯为了增加难度而做的超现实拼贴
5. 把大范围整图改写硬拆成局部 edit

### 5.4 Region 规则

局部修改区域必须同时满足：

1. 语义合理
2. 边界合理
3. 幅度合理

并用 3 桶记录：

- `small`
- `medium`
- `large`

`>40%` 的大范围修改默认不进 `manual_local_retouch` / `local_ai_edit` production，除非它本质上是 layout/composite 类操作。

### 5.5 必填字段

这类 child 至少需要记录：

- `modification_intent`
- `region_semantic_type`
- `area_bucket`
- `edit_rationale_recorded`

没有修改意图或没有记录修改理由的样本，不得进入 `controlled_complete` production。

---

## 6. Shortcut 风险控制

### 6.1 本轮重点针对的 shortcut

本轮 refine 主要压制以下几类 shortcut：

1. **格式 shortcut**
   - 模型靠 PNG/JPEG 差异猜 root 类型
2. **内容 shortcut**
   - 模型靠“文档 / 海报 / 人像 / 夜景”猜 provenance
3. **视角 shortcut**
   - AI root 和 camera root 视角分布完全不同
4. **工具 shortcut**
   - 模型靠某个固定生成器、固定渲染器、固定截图路径痕迹猜标签
5. **编辑形状 shortcut**
   - 模型靠随机 mask 轮廓识别 `local_ai_edit`
6. **页面来源 shortcut**
   - 模型把 open-web screenshot 直接当 fully supervised controlled source
7. **screenshot UI chrome shortcut**
   - 模型靠浏览器标签栏、地址栏、手机状态栏、桌面任务栏去猜 screenshot 来源、设备或标签

### 6.2 对应的控制手段

| shortcut 风险 | 本轮控制手段 |
|---|---|
| 格式差异泄漏 | detector-facing 首图格式规则统一；只在能直接固定时用 JPEG |
| 内容分布不对齐 | AI prompt 对齐到 camera module/card |
| 视角分布不对齐 | AI prompt 对齐到 `S01-S10` 对应 slot-like variant |
| 工具痕迹过强 | 多模型、多 renderer、多 screenshot path，且 split 后置 |
| 不自然编辑痕迹 | practical modification intent + region semantic constraints |
| open-web 标签混淆 | 用 `verified_partial` 明确隔离，不混入 controlled train core |
| screenshot UI chrome 泄漏 | detector-facing screenshot 默认只保留 content region；浏览器/系统/设备级外壳 UI 去掉或降级为 audit-only |

### 6.3 这轮 refine 的真正目标

目标不是简单防过拟合，而是让模型更可能学到：

1. 事件链条本身
2. 事件顺序造成的视觉/信号变化
3. 局部编辑、拼接、再传播、再采集这些 provenance effects

而不是只学：

1. 某种内容长什么样
2. 某个工具输出常见什么格式
3. 某类编辑总是落在随机形状区域上

---

## 7. Downstream refine 补充

本轮后半段我们又单独起了一份 downstream refine proposal：

[downstream_shortcut_mitigation_refine_proposal_zh.md](/Users/xingzhengpeng/CODEZONE/AIGC%20Detection/Provenance%20chain/downstream_shortcut_mitigation_refine_proposal_zh.md)

它目前仍是 proposal，不直接替代主执行文档，但已经把“下游链如何进一步防 shortcut”明确成了可量化、可回写主计划的结构。

### 7.1 为什么 downstream 还要单独 refine

因为 root 端主要解决：

1. 来源分布
2. 首图格式
3. prompt / 拍摄结构对齐

而 downstream 更容易引入 shortcut：

1. event 和 parent source 绑死
2. event 和内容模块绑死
3. event 和局部区域形状绑死
4. event 和后续传播链绑死

所以 downstream 需要单独收紧。

### 7.2 proposal 当前新增的四块核心结构

这份 downstream refine proposal 现在冻结了四块核心结构：

1. `event × parent_source` 精确矩阵
2. `event × module/card` 覆盖矩阵
3. matched sibling / counterfactual set 规则
4. chain length / severity 的长尾分布规则

### 7.3 `event × parent_source` 已经精确化

这一轮已经不再使用“高 / 中 / 低”这种模糊等级，而是改成：

1. 精确百分比分布
2. 按当前 child 配额折算的目标数
3. 容许偏差范围

例如：

- `manual_local_retouch = 20000`
  - `camera_root 32% = 6400`
  - `export_root 24% = 4800`
  - `ai_root 16% = 3200`
  - `screenshot_root 18% = 3600`
  - `existing_child 10% = 2000`

- `local_ai_edit = 25000`
  - `camera_root 28% = 7000`
  - `export_root 24% = 6000`
  - `ai_root 18% = 4500`
  - `screenshot_root 20% = 5000`
  - `existing_child 10% = 2500`

并且 proposal 中进一步写明：

1. 一般 event family 的 parent-source 实际占比偏离目标值不得超过 `±2pp`
2. 极小配额事件如 `print-scan recapture` 可放宽到 `±5pp`
3. recapture 类至少 `50%` 的 parent 必须是 `no-semantic-edit parents`

### 7.4 `existing_child` 的定义也被收紧了

proposal 中这轮也把 `existing_child` 讲清楚了：

1. 它指的是 **当前 event 的直接父样本已经是 child**
2. 默认优先指只经历过 `R/C/N/P` 的 propagation-only child
3. 已经带 `M/A/S/G` 这类语义编辑事件的 child，只能进入少量长尾或 matched-set 对照，不能主导 parent 分布

### 7.5 matched sibling sets 是 downstream refine 的关键

这一轮我们明确把下面这个结构视为 downstream 防 shortcut 的关键：

```text
同一 parent
-> propagation baseline child
-> manual_local_retouch child
-> local_ai_edit child
-> splicing_or_compositing child
-> global_ai_regeneration child
```

这个结构的目标是让模型更难通过内容、parent source 或局部区域语义偷懒，而更直接地学习 event 差异。

### 7.6 downstream refine 的真正目标

downstream proposal 的目标不是把链条做得更复杂，而是让它更像一个反 shortcut 的对照实验体系：

1. 同一来源，分出不同 event
2. 相近内容，分出不同 event
3. 相近修改意图，分出不同 event
4. 大量短链，少量长链
5. 真实日常分布主导，极端 challenge 只做补充

---

## 8. 本轮 refine 后的执行优先级

接下来真正执行时，优先按这个顺序落地：

1. 先按现有 root plan 收齐 root pool
2. AI root 严格按 `model -> family -> module -> card -> slot-like variant` 生成
3. screenshot root 区分 `controlled_complete` 和 `verified_partial`
4. screenshot detector-facing 资产去掉浏览器/系统/设备级 UI chrome
5. downstream local edit / compositing 只用 practical intent taxonomy
6. downstream 继续按 proposal 讨论并逐步冻结 `event × parent_source`、matched sibling set 和长尾链分布
7. 所有 split 继续后置，root/child 不按设备或模型预切

---
