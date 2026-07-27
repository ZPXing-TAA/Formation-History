# 下游溯源链 Shortcut Mitigation Refine Proposal

版本：2026-07-05  
状态：讨论稿；不直接替代主执行文档  
适用范围：AIGC Detection / Provenance chain  
目的：在现有 root plan 与 downstream concrete plan 之上，单独提出一套面向 **避免 shortcut learning** 的下游链 refine 规则，用于讨论确认后再并回主计划。

---

## 1. 为什么下游链是避免 shortcut 的关键环节

root 端主要决定：

1. 图像最早来源是什么
2. 来源分布是否平衡
3. 首图格式和内容空间是否合理

但模型最终是否会学到真正的 provenance chain event，往往主要取决于 downstream：

1. 不同 event 是否总是绑定某类 root
2. 不同 event 是否总是绑定某类内容
3. 不同 event 的 region 形状、幅度、工具痕迹是否过于固定
4. 不同 event 是否总是绑定某种后续传播链
5. chain length 和 severity 是否过于极端或过于平均化

因此，downstream 的 refine 不是“补充细节”，而是避免 shortcut 的关键步骤。

---

## 2. 本文要解决的 shortcut 风险

本文重点压制 6 类 downstream shortcut：

1. **event-parent shortcut**
   - 模型通过 parent 来源猜 event，而不是通过 event effect 猜 event
2. **event-content shortcut**
   - 模型通过内容类别猜 event
3. **event-region-shape shortcut**
   - 模型通过局部区域形状或面积猜 event
4. **event-chain-context shortcut**
   - 模型通过 event 之后常接的链条猜 event
5. **event-severity shortcut**
   - 模型只认极端强变化，不认真实日常传播
6. **event-tool shortcut**
   - 模型通过 editor / codec / API / renderer 指纹猜 event

---

## 3. refine 总原则

本文建议新增 6 条顶层原则。

### 3.1 原则 A：每个 event 不能只绑定单一 parent source

任何重要 downstream event 都不应只来自某一种 root。  
否则模型会把 parent 风格当 event 标签。

### 3.2 原则 B：每个 event 不能只绑定单一内容模块

任何重要 downstream event 都不应只出现在某类场景，例如：

- `manual_local_retouch` 不能几乎都修人脸
- `splicing_or_compositing` 不能几乎都发生在海报/菜单
- `global_ai_regeneration` 不能几乎都只发生在风景图

### 3.3 原则 C：同一 parent 应产生 matched sibling sets

同一父图应尽可能产生一组语义接近、只改变 event 的子样本。  
这是最直接的“反 shortcut”结构。

### 3.4 原则 D：链长和强度采用长尾真实分布

大部分样本应该是：

1. 单步传播
2. 两步传播
3. 少量三步以上

而不是把复杂长链做得过多。

### 3.5 原则 E：局部事件要共享 modification intent 词表

`manual_local_retouch`、`local_ai_edit`、`splicing_or_compositing` 应在同一批现实修改意图上做对照，而不是各做各的。

### 3.6 原则 F：工具多样性必须和事件解耦

同一 event 不应只用一种工具；  
不同 event 也不能和某个工具一一绑定。

---

## 4. 建议新增的四块 refine 结构

本文建议把 downstream refine 组织成四块：

1. `event × parent_source` 配额矩阵
2. `event × module/card` 覆盖矩阵
3. matched sibling / counterfactual set 规则
4. chain length / severity / template 长尾分布规则

这四块比继续增加零散事件更有效。

---

## 5. `event × parent_source` 配额矩阵

### 5.1 目的

避免模型学成：

- “这是 camera 风格，所以更可能是 local edit”
- “这是 export 风格，所以更可能是 screenshot child”
- “这是 AI 风格，所以更可能是 regen”

### 5.2 parent source 词表

下游 refine 建议统一把 parent source 抽象为：

| parent_source_code | 含义 |
|---|---|
| `camera_root` | 真实相机根图 |
| `export_root` | born-digital file export 根图 |
| `ai_root` | AI-generated 根图 |
| `screenshot_root` | digital screenshot 根图 |
| `existing_child` | 已经经过 1 个或多个 downstream event 的 child |

补充定义：

1. 本节里的 `parent source` 指的是 **当前 event 执行时的直接父样本类型**，不是整条谱系最早 root 类型。
2. `existing_child` 只指当前 event 的直接父样本已经是 child，而不是 root。
3. 若无额外说明，`existing_child` 在本 proposal 中优先指 **propagation-only child**，也就是上游只经历过 `R/C/N/P` 这类传播事件的 child。
4. 若 `existing_child` 已经带有 `M/A/S/G` 这类语义编辑事件，则只能进入少量长尾或 matched-set 对照，不得主导某一 event 的 parent 分布。

### 5.3 精确目标矩阵

为了避免“高 / 中 / 低”这种模糊表述，本节直接冻结为：

1. **每个 downstream event 的 parent-source 百分比分布**
2. **按当前主计划 child 配额折算的目标 child 数**

这里的单位固定为：

> `target_child_count = 该 event family 计划 child 总量 × parent_source_percentage`

说明：

1. 对 `digital_recompression` 和 `resize_or_crop`，这里统计的是最终 child 数，不是 unique parent 数。
2. 对 `manual_local_retouch`、`local_ai_edit`、`splicing_or_compositing`、`global_ai_regeneration`，当前主计划都是 `1 parent -> 1 child`，因此 `target_child_count` 也可近似理解为所需 parent 数。
3. 对 recapture / screenshot child，同样按最终 child 数统计。

#### 5.3.1 精确百分比分布表

| downstream event | child target total | camera_root | export_root | ai_root | screenshot_root | existing_child | 合计 |
|---|---:|---:|---:|---:|---:|---:|---:|
| `digital_recompression` | 60000 | 24% | 22% | 24% | 18% | 12% | 100% |
| `resize_or_crop` | 35000 | 24% | 22% | 24% | 16% | 14% | 100% |
| `manual_local_retouch` | 20000 | 32% | 24% | 16% | 18% | 10% | 100% |
| `local_ai_edit` | 25000 | 28% | 24% | 18% | 20% | 10% | 100% |
| `splicing_or_compositing` | 18000 | 20% | 35% | 15% | 20% | 10% | 100% |
| `global_ai_regeneration` | 20000 | 25% | 25% | 20% | 20% | 10% | 100% |
| `native screenshot child` | 25000 | 20% | 30% | 20% | 10% | 20% | 100% |
| `screen recapture` | 6000 | 25% | 25% | 20% | 20% | 10% | 100% |
| `print-camera recapture` | 5000 | 25% | 25% | 15% | 25% | 10% | 100% |
| `print-scan recapture` | 2000 | 15% | 35% | 10% | 30% | 10% | 100% |

#### 5.3.2 按当前 child 配额折算的目标数

| downstream event | camera_root | export_root | ai_root | screenshot_root | existing_child | 合计 |
|---|---:|---:|---:|---:|---:|---:|
| `digital_recompression` | 14400 | 13200 | 14400 | 10800 | 7200 | 60000 |
| `resize_or_crop` | 8400 | 7700 | 8400 | 5600 | 4900 | 35000 |
| `manual_local_retouch` | 6400 | 4800 | 3200 | 3600 | 2000 | 20000 |
| `local_ai_edit` | 7000 | 6000 | 4500 | 5000 | 2500 | 25000 |
| `splicing_or_compositing` | 3600 | 6300 | 2700 | 3600 | 1800 | 18000 |
| `global_ai_regeneration` | 5000 | 5000 | 4000 | 4000 | 2000 | 20000 |
| `native screenshot child` | 5000 | 7500 | 5000 | 2500 | 5000 | 25000 |
| `screen recapture` | 1500 | 1500 | 1200 | 1200 | 600 | 6000 |
| `print-camera recapture` | 1250 | 1250 | 750 | 1250 | 500 | 5000 |
| `print-scan recapture` | 300 | 700 | 200 | 600 | 200 | 2000 |

### 5.4 强约束建议

建议至少冻结以下强约束：

1. `5.3.1` 和 `5.3.2` 中的百分比与目标数视为 **refine proposal 的冻结目标**，不是口头参考。
2. 单个 event family 在 production 结束后，任一 `parent_source` 的实际占比允许偏离目标值 **不超过 ±2 个百分点**；极小配额事件（如 `print-scan recapture`）允许 **±5 个百分点**。
3. `digital_recompression` 和 `resize_or_crop` 必须覆盖全部 4 类 root，并且任一 root 来源都不得低于表中目标值 `-2pp`。
4. `manual_local_retouch` 的 `camera_root` 占比冻结为 `32%`，实际执行不得超过 `35%`，避免它退化成“主要是 camera 人像修图”。
5. `local_ai_edit` 的单一 `parent_source` 占比不得超过 `30%`，避免事件与单一来源绑定。
6. `splicing_or_compositing` 的 `export_root` 占比冻结为 `35%`，实际执行不得超过 `38%`；也就是说它可以以 export/document 为主，但不能被 export 完全垄断。
7. `global_ai_regeneration` 的 `ai_root` 占比冻结为 `20%`，实际执行不得低于 `15%`；必须保留明确的 “AI 图 -> AI regen” 路径。
8. `native screenshot child` 的 `export_root` 虽然是最大来源，但实际执行不得超过 `32%`；避免 screenshot child 被“export 图截图”绑死。
9. `existing_child` 在除 `native screenshot child` 之外的所有 event 中，默认上限为 `15%`；`native screenshot child` 因现实路径更常见，可放宽到表中冻结的 `20%`。
10. 对 `screen recapture`、`print-camera recapture`、`print-scan recapture`，至少 `50%` 的 parent 必须是 **no-semantic-edit parents**，即上游链中不含 `M/A/S/G`；只允许含 `R/C/N/P` 或纯 root。
11. 若某个 event family 因可用 parent pool 不足而无法满足本表，必须在 refine ledger 中明确写出：
   - 缺口发生在哪个 `parent_source`
   - 实际占比
   - 缺口原因
   - 是否需要在 matched sets 或其他 source 上补偿

---

## 6. `event × module/card` 覆盖矩阵

### 6.1 目的

避免模型学成：

- 人像局部修改 = `manual_local_retouch`
- 菜单/海报替换 = `splicing_or_compositing`
- 夜景 = `global_ai_regeneration`

### 6.2 module 级建议

| event | 主覆盖 module | 必须有的次覆盖 module | 不适合高占比的 module |
|---|---|---|---|
| `manual_local_retouch` | `M05`, `M01`, `M04`, `M06` | `M02`, `M07` | `M03` 不宜过高 |
| `local_ai_edit` | `M05`, `M01`, `M04`, `M06` | `M02`, `M07` | `M03` 不宜过高 |
| `splicing_or_compositing` | `M04`, `M06`, `M01` | `M02`, `M05` | `M03` 不宜过高 |
| `global_ai_regeneration` | 全 module | - | 无 |
| `native screenshot child` | `M04`, `M06`, `M01` | `M02`, `M05`, `M07` | - |
| `screen recapture` | `M04`, `M06`, `M01` | `M05`, `M02` | - |
| `print-camera recapture` | `M04`, `M06`, `M01` | `M05`, `M02` | - |

解释：

1. `M04_document_text_product` 和 `M06_screen_print_reflective` 对 downstream 很重要，但不能让它们垄断局部编辑和拼接类事件。
2. `M05_people_hands` 必须进入 `manual_local_retouch` 和 `local_ai_edit`，但不能让这些事件几乎都只变成人像修图任务。
3. `M02_outdoor_urban` 必须进入 compositing / local edit 的一部分样本，否则模型会学成“室内文档类才会被编辑”。
4. `global_ai_regeneration` 应几乎覆盖全部 module，用作全局事件的真实广覆盖。

### 6.3 card 级建议

建议不对所有 45 张 card 强行平均，而是按三层处理：

| 覆盖层级 | 含义 | 规则 |
|---|---|---|
| primary cards | 该 event 最自然、最高频的 card | 必须占主量 |
| secondary cards | 合理但非主量 | 必须保留稳定覆盖 |
| edge cards | 只做少量挑战或对照 | 少量存在即可 |

例如：

#### `manual_local_retouch`

| 层级 | card 建议 |
|---|---|
| primary | `SC032`, `SC033`, `SC034`, `SC022`, `SC018`, `SC020`, `SC036`, `SC037`, `SC001`, `SC004` |
| secondary | `SC003`, `SC005`, `SC019`, `SC021`, `SC035`, `SC038`, `SC039`, `SC009`, `SC010` |
| edge | `SC014`, `SC029`, `SC030`, `SC031`, `SC041`, `SC043` |

#### `splicing_or_compositing`

| 层级 | card 建议 |
|---|---|
| primary | `SC018`, `SC019`, `SC020`, `SC022`, `SC023`, `SC036`, `SC037`, `SC038`, `SC039` |
| secondary | `SC001`, `SC004`, `SC009`, `SC010`, `SC034`, `SC035`, `SC044`, `SC045` |
| edge | `SC011`, `SC014`, `SC029`, `SC031`, `SC041` |

#### `global_ai_regeneration`

| 层级 | card 建议 |
|---|---|
| primary | 全部分布式覆盖，不设极少数 primary 卡垄断 |
| secondary | - |
| edge | 仅极低纹理 card 比例略降 |

---

## 7. matched sibling / counterfactual set 规则

### 7.1 这是本文最关键的建议

同一个 parent，不应该只派生出一个 child。  
更有价值的做法是：同一个 parent 派生出一组 **matched siblings**，让它们内容尽量接近，只改变 event。

### 7.2 基本结构

一个标准 matched sibling set 可写成：

```text
同一 parent
-> baseline propagation child
-> manual_local_retouch child
-> local_ai_edit child
-> splicing_or_compositing child
-> global_ai_regeneration child
```

不要求每个 parent 都生出全套，但要求数据集中存在大量此类对照组。

### 7.3 推荐的 sibling set 类型

#### Set A：文档/菜单 patch 对照组

父样本建议：

- `SC018` A4 文档
- `SC020` 菜单/票据样式
- `SC023` 多语言文字
- `SC036/SC037` 屏幕显示

建议 child：

1. baseline: `R` 或 `C->R`
2. `manual_local_retouch`: 局部涂抹、清理污点、局部手工补字/弱修复
3. `local_ai_edit`: 局部 AI 改写一个字段区块
4. `splicing_or_compositing`: 用 donor text block / image block 替换局部区域
5. `global_ai_regeneration`: 保留大体布局语义但整图重生成

#### Set B：人像/手部对照组

父样本建议：

- `SC032`, `SC033`, `SC034`, `SC035`

建议 child：

1. baseline: `R`
2. `manual_local_retouch`: 皮肤/头发/局部皱褶修整
3. `local_ai_edit`: 局部发型、饰物、小区域服饰/背景修复
4. `splicing_or_compositing`: 小饰品、局部背景元素或手持物替换
5. `global_ai_regeneration`: 整体人像再生成

#### Set C：商品/桌面对照组

父样本建议：

- `SC001`, `SC003`, `SC004`, `SC022`

建议 child：

1. baseline: `C->R`
2. `manual_local_retouch`: 灰尘、污点、反光点去除
3. `local_ai_edit`: 局部标签、物体边缘、包装区域改写
4. `splicing_or_compositing`: 增减一个小物件、替换标签或图片框
5. `global_ai_regeneration`: 整体再生成

### 7.4 为什么这比单纯多做数据更重要

因为 matched sibling set 会直接压制：

1. 内容 shortcut
2. parent source shortcut
3. region semantic shortcut

模型被迫比较“同一内容在不同 event 下的差异”。

---

## 8. modification intent 跨事件对照

已有下游计划已经定义了 `modification_intent`。  
本文建议进一步把它提升为 **跨事件对照轴**。

### 8.1 建议原则

同一个 `modification_intent`，尽量由多个 event 来实现。

例如：

| modification_intent | `manual_local_retouch` | `local_ai_edit` | `splicing_or_compositing` |
|---|---|---|---|
| `portrait_beauty_cleanup` | 是 | 是 | 否，通常不主做 |
| `object_cleanup` | 是 | 是 | 低比例 |
| `background_clutter_removal` | 是 | 是 | 低比例 |
| `document_text_patch` | 是 | 是 | 是 |
| `screen_ui_patch` | 是 | 是 | 是 |
| `product_presentation_fix` | 是 | 是 | 低比例 |
| `insert_or_replace_object` | 低比例 | 是 | 是 |
| `poster_layout_replace` | 否 | 低比例 | 是 |

### 8.2 作用

这一步会压制：

1. “看到文字 patch 就一定是 compositing”
2. “看到小区域修补就一定是 manual retouch”
3. “看到局部换内容就一定是 AI edit”

---

## 9. chain template 的长尾分布 refine

现有主计划已经有按常见程度组织的 template。  
本文建议进一步明确：**链条长度、event 强度和模板数量都采用长尾分布**。

### 9.1 chain length 分布建议

| chain 长度 | 建议占比 | 含义 |
|---:|---:|---|
| 1 event | 40%-45% | 大量普通传播 |
| 2 events | 30%-35% | 常见二步链 |
| 3 events | 15%-20% | 中等复杂度 |
| 4 events | 5%-8% | 较少 |
| 5-6 events | 1%-3% | 少量长尾 challenge |

原则：

1. 不要把长链做得太多。
2. 长链应该作为挑战覆盖，不是主训练分布。

### 9.2 单事件 severity 分布建议

#### `digital_recompression`

| severity | 建议占比 |
|---|---:|
| 轻度 | 45% |
| 中度 | 40% |
| 重度 | 15% |

#### `resize_or_crop`

| severity | 建议占比 |
|---|---:|
| 轻度 resize/crop | 50% |
| 中度 | 35% |
| 重度 | 15% |

#### `manual_local_retouch` / `local_ai_edit`

| area_bucket | 建议占比 |
|---|---:|
| `small` | 50% |
| `medium` | 35% |
| `large` | 15% |

#### `global_ai_regeneration`

| style drift / semantic drift | 建议占比 |
|---|---:|
| 轻中度 | 60% |
| 中度 | 30% |
| 强变化 | 10% |

原则：

1. 真实世界中轻中度变化更多。
2. 极端强变化应该保留，但不能主导训练。

---

## 10. tool / workflow diversity refine

### 10.1 目标

避免：

- `manual_local_retouch = editor A`
- `local_ai_edit = API B`
- `recompression = codec C`

### 10.2 建议原则

1. 每个重要 event 至少有 2 条可区分工作流或工具路径。
2. 同一工具最好覆盖不止一个 event。
3. 同一 event 不能只绑定一个工具家族。

### 10.3 事件级建议

| event | 建议多样性 |
|---|---|
| `digital_recompression` | 至少 2 个 codec / export path |
| `resize_or_crop` | 至少 2 个 resize/export 实现 |
| `manual_local_retouch` | 至少 2 个 editor/workflow |
| `local_ai_edit` | 至少 2 个 model/editor family |
| `splicing_or_compositing` | 至少 2 个 compositing workflow |
| `screen recapture` | 多显示设备 + 多手机/相机路径 |
| `print-camera` | 多打印路径 + 多 recapture 路径 |

---

## 11. 建议新增的 registry / manifest 字段

为实现上面的 refine，建议在 downstream child 侧新增或强化以下字段：

```json
{
  "parent_source_code": "camera_root | export_root | ai_root | screenshot_root | existing_child",
  "parent_module_id": "M01-M07",
  "parent_card_id": "SC001-SC045 or equivalent",
  "matched_set_id": "ms_{groupcode}_{6digit} or null",
  "matched_role": "baseline | manual_local_retouch | local_ai_edit | splicing_or_compositing | global_ai_regeneration | propagation_only",
  "severity_bucket": "light | medium | strong",
  "event_tool_family": "string",
  "event_workflow_variant": "string"
}
```

其中：

1. `matched_set_id` 是本文最推荐新增的字段。
2. `matched_role` 用来明确这张 child 在 matched sibling set 中扮演什么角色。

---

## 12. 如果要并回主计划，建议优先并哪几块

若后续决定把本文内容并回主计划，建议按以下优先级推进：

### 第一优先级

1. `event × parent_source` 矩阵
2. `matched_set_id` / `matched_role`
3. chain length 长尾分布规则

### 第二优先级

4. `event × module/card` 矩阵
5. severity bucket 规则

### 第三优先级

6. tool/workflow diversity 细则

---

## 13. 一句话总结

这份 proposal 的核心不是增加更多事件，而是让 downstream 数据结构更像一个 **反 shortcut 的对照实验体系**：

> 同一来源、相近内容、相近区域、不同 event；多来源、多模块、长尾真实分布；让模型更难偷懒，只能去学 provenance chain 本身。
