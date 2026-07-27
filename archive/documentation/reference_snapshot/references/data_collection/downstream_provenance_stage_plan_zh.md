# 下游溯源阶段 Concrete Plan v1

计划版本：2026-07-02  
适用项目：AIGC Detection / Provenance chain  
状态：与根拍摄计划解耦的下游阶段执行文档；本版数量为 `2026-07-31` 前必须完成的 July completion scope  
上游依赖：[concrete_camera_capture_plan_zh.md](concrete_camera_capture_plan_zh.md)

## 0. 文档目标

本文件当前只做两件事：

1. 冻结各类 root 的总量和后置 `8:1:1` split 分配规则；当前不按设备、模型或来源提前指定 train / validation / controlled_test。
2. 只给第一批低依赖派生链路一个初始配额，并把下游任务按现实生活中常见的链路组合规则组织；暂不计算完整 `500k` event distribution。

底层 protocol 的硬约束是：

| split | observed images target | 说明 |
|---|---:|---|
| public controlled train core | 500000 | 可公开发布、用于训练的 controlled_complete 核心训练集 |
| public controlled validation | 25000 | 单独的 validation split，不计入 500k train core |
| public controlled test | 50000 | 单独的 controlled test split，不计入 500k train core |

因此，本文所有 `500k` 相关讨论都必须理解为 **train core observed images**，不能把 validation/test 混入 500k。

本版先冻结的派生类型分两组：

1. `digital_recompression`，当前只写 JPEG q90/q75/q50。
2. `resize_or_crop`。
3. `manual_local_retouch`。
4. `local_ai_edit`。
5. `splicing_or_compositing`。
6. `global_ai_regeneration`。
7. `digital_to_digital_screenshot_capture`，这里指已有图像父样本的 native screenshot child，不是 screenshot root。
8. `digital_to_physical_screen_display -> physical_to_digital_camera_recapture`。
9. `digital_to_physical_print -> physical_to_digital_camera_recapture`。
10. `digital_to_physical_print -> physical_to_digital_scanner_recapture`。

`platform_reencoding` 先不进入本版数量配额；它依赖平台权限、回收路径和 characterization，后续另文冻结。

## 1. 这份计划和根拍摄计划的关系

上游根资产：

```text
root camera captures
-> intake manifest
-> provenance root manifest
```

本文件后续只负责把已采集并完成 split manifest 的 root 扩展成 provenance chain：

```text
root image
-> optional edit/composite
-> optional resize/recompression
-> observed image
```

所有下游样本必须满足：

1. `parent_asset_hashes` 可追溯到上游根或上游 child。
2. 不覆盖父文件。
3. 事件顺序追加，而不重写历史。
4. root 文件集齐前不提前冻结 split；最终 split manifest 生成后，child 继承父样本 split，不得跨 split。

## 2. Root 数量与 8:1:1 Split 后置规则

本节只统计 root，不统计任何 downstream children。当前只冻结 root 来源总量和目标比例，不把某个设备、模型或来源提前绑定到某个 split。

后置 split 目标比例：

```text
train : validation : controlled_test = 8 : 1 : 1
```

| root 来源 | root 总量 | 8:1:1 train 目标 | 8:1:1 validation 目标 | 8:1:1 controlled_test 目标 | 备注 |
|---|---:|---:|---:|---:|---|
| real camera capture | 31000 | 24800 | 3100 | 3100 | 来自真实拍摄计划 mandatory scope；camera stretch 另入 reserve |
| born-digital file export | 14720 | 11776 | 1472 | 1472 | 非 AI digital-origin hard negative/control；本期去掉 SVG，JPEG-first root |
| AI-generated root | 69000 | 55200 | 6900 | 6900 | 多模型、多 prompt、多视觉域覆盖；held-out generator 不在本阶段硬绑定 |
| digital_to_digital_screenshot_capture root | 6900 | 5520 | 690 | 690 | 原生数字截图 root；详见 `screenshot_native_root_plan_zh.md` |
| 合计 | 121620 | 97296 | 12162 | 12162 | 这里只是 root pool，不是 observed-image 总量 |

数量逻辑：

```text
total controlled roots:
31000 camera
+ 14720 born-digital export
+ 69000 AI-generated
+ 6900 digital_to_digital_screenshot_capture
= 121620 roots

8:1:1 target:
train = 97296
validation = 12162
controlled_test = 12162
```

这张表只解决“每类 root 的总量和 8:1:1 目标比例”。它不再尝试回算 `500k`，因为 `500k` 是 train core observed images，必须等 root 文件、QA 和后置 split manifest 完成后再单独分配 downstream events。

### 2.1 Split 后置分配口径

所有 controlled root 先进入对应的 `pending_split_root_pool`。最终分配必须在 root 文件、ledger、source package、generator registry、rights record 和 QA 结果集齐后执行。

后置分配时必须按以下维度做分层组合，而不是按单一设备或单一来源粗切：

1. root source：camera / born-digital export / AI-generated / screenshot-native。
2. device / generator / renderer / screenshot path。
3. scene family / prompt family / source family。
4. round / card / slot 或等价 source instance group。
5. 人物、文档、测试图、prompt group、source package 等 lineage group。
6. rights / privacy / QA status。

强规则：

1. 同一 lineage group 不跨 split。
2. 同一 root 的所有 downstream child 必须继承父 root 的最终 split。
3. 不再把 iPhone 17 Pro、vivo X100 Pro、Hasselblad、某个 AI generator 或某个 renderer 直接指定为 validation/test。
4. 如果后续导师要求硬件或模型 hold-out，必须另建 `held_out_analysis_tag` 或新增 controlled-test stratum，不能在当前 root 计划里偷偷按设备切 split。
5. `35500` camera stretch 上限暂不进入 public controlled split。若执行额外 `4500` roots，先进入 `reserve_not_released`，等 QA 和导师确认后再决定是否按同一 `8:1:1` 规则补入。

### 2.2 Screenshot Root 口径

`digital_to_digital_screenshot_capture root` 是独立 root 来源，不属于 `digital_to_digital_file_export`，也不是 camera/AI/export root 的派生截图。上表中的 `6900` 只统计 `controlled_complete` screenshot roots。

它包括两条线：

1. `controlled_complete`：截图前不存在上游图像文件父样本的可控数字界面、网页、文档 viewer、手机界面、微信/QQ 测试账号页面或应用窗口截图。
2. `verified_partial`：常用网站、公开网页或第三方 app 页面截图；这部分只进入 realism/evaluation pool，不计入 public controlled train core。

如果已有 camera photo、AI-generated image、born-digital export image 被再次截图，则该样本只能作为 child 记录，父 root 和原始 `initial_digital_event` 不变。完整执行计划见 `screenshot_native_root_plan_zh.md`。

### 2.3 第一批低依赖派生配额

下表冻结不依赖外部平台的主要数字处理、编辑和 AI 操作 child 配额。它们不是 root 数量；父样本 split 必须继承到 child。

| workflow family | 抽样父样本数 | 每父派生数 | 目标 child observed images |
|---|---:|---:|---:|
| JPEG q90/q75/q50 recompression | 20000 | 3 | 60000 |
| resize/crop | 17500 | 2 | 35000 |
| manual_local_retouch | 20000 | 1 | 20000 |
| local_ai_edit | 25000 | 1 | 25000 |
| splicing/compositing | 18000 | 1 | 18000 |
| global_ai_regeneration | 20000 | 1 | 20000 |
| 合计 | - | - | 178000 |

暂不在本表中冻结的派生类型：

```text
platform_reencoding
```

平台链路涉及平台权限、账号路径、回收方式和 characterization，数量和执行细节需要另开文件确认。

#### 2.3.1 Local Editing 本地实现口径

`manual_local_retouch` 和 `local_ai_edit` 已有本地 pipeline，可作为 July production 的技术基础。这里不展开实现细节，只冻结总计划层面的技术路线。

技术路线：

| workflow | 技术路线 | 当前状态 |
|---|---|---|
| `manual_local_retouch` | 基于受控局部 mask，在 mask 内执行非 AI 局部修图；mask 外父图保持不变 | 已有批量 pilot，QA 稳定，可扩展到 `20000` child |
| `local_ai_edit` | 基于受控局部 mask 调用图像编辑模型，再用 frozen mask 将编辑结果合回父图；mask 外父图保持不变 | 已有真实 API pilot，需先冻结模型版本、成本、失败重试和 rights review，再扩展到 `25000` child |

这两类 local edit 的共同原则：

1. 都必须有 causal mask，不能用事后像素差分反推真值区域。
2. child 继承父样本 split，不改变父 root 的 `initial_digital_event`。
3. 本地编辑只追加 `chain_events`，不作为新的 root。
4. 无可靠局部 mask 的整图指令式改写不得标为 `local_ai_edit`，应进入 `global_ai_regeneration`。
5. 已有 pilot run 只作为技术可行性证据；是否并入 public controlled split，需要单独做 manifest consistency QA。

#### 2.3.2 Practical modification intent 冻结规则

`manual_local_retouch`、`local_ai_edit`、`splicing_or_compositing` 不能做成随意的“随机区域改图”。它们必须尽量对应现实中真实用户会进行的修改意图，否则模型会学到不自然的操作痕迹，而不是 chain event。

允许的修改意图固定如下。

| intent_id | 适用事件 | 典型父内容 | 合理修改位置 |
|---|---|---|---|
| `portrait_beauty_cleanup` | `manual_local_retouch`, `local_ai_edit` | 人像、半身、手部 | 皮肤瑕疵、黑眼圈、飞散头发、局部皱褶、牙齿、妆面边缘 |
| `object_cleanup` | `manual_local_retouch`, `local_ai_edit` | 商品、桌面、包装、器物 | 灰尘、污点、划痕、小反光点、桌面杂物、小碎屑 |
| `background_clutter_removal` | `manual_local_retouch`, `local_ai_edit` | 室内外场景、人像、街景 | 路人、小垃圾、线缆、角落杂物、画面边缘干扰物 |
| `document_text_patch` | `manual_local_retouch`, `local_ai_edit`, `splicing_or_compositing` | 文档、票据、海报、菜单、卡片 | 局部字段替换、价格修改、日期修改、小段标题或 logo 区块替换 |
| `screen_ui_patch` | `manual_local_retouch`, `local_ai_edit`, `splicing_or_compositing` | 手机屏、电脑屏、界面截图 | 小图标、数字、按钮文案、局部卡片、通知块 |
| `product_presentation_fix` | `manual_local_retouch`, `local_ai_edit` | 商品图、包装、打印件 | 包装褶皱、标签边缘、轻微形变、局部高光、边角瑕疵 |
| `insert_or_replace_object` | `splicing_or_compositing`, `local_ai_edit` | 桌面、室内、街景、商品场景 | 原本就可能放置物体或出现小对象的位置 |
| `poster_layout_replace` | `splicing_or_compositing` | 海报、文档、宣传卡片、菜单 | 图片框、徽标位、信息栏、标题栏、二维码位 |

禁止的修改方式：

1. 随机 polygon mask，没有真实修改理由。
2. 在不合理位置插入物体，例如把杯子贴到天空中央、把 logo 粘到人脸正中。
3. 为了“制造 AI 痕迹”故意做离谱的局部重绘。
4. 只因为某块纹理复杂就选它做 edit 区域，而没有现实语义动机。
5. 把大范围整图改写拆成几个局部 mask，硬标成 `local_ai_edit`。

#### 2.3.3 Region 选择规则

局部修改区域必须满足三层约束：

1. **语义合理**
   - 修改位置必须是用户现实中会关心、会修、会替换的区域。
2. **边界合理**
   - mask 边界应沿对象、文字块、皮肤区域、包装边缘、屏幕组件边界走，不做任意几何切块。
3. **幅度合理**
   - 默认优先局部、中小尺度修改；只有明确属于 `poster_layout_replace`、`background_clutter_removal` 等意图时，才允许较大区域。

建议的区域尺度桶：

| area_bucket | 占画面比例 | 默认用途 |
|---|---:|---|
| `small` | `< 5%` | 痘印、灰尘、按钮、角标、小 logo、小物体 |
| `medium` | `5%-20%` | 局部文本区、单个商品标签、手持物、小范围背景清理 |
| `large` | `20%-40%` | 海报图片区、屏幕卡片、较大杂物移除、局部主体替换 |

`>40%` 的修改默认不进入 `manual_local_retouch` 或 `local_ai_edit` production；除非它本质是排版/拼接型 `splicing_or_compositing`，并且有明确 layout 语义。

#### 2.3.4 `splicing_or_compositing` 的现实路径约束

`splicing_or_compositing` 必须优先覆盖现实中高频的多源合成路径，而不是任意拼贴。

优先路径：

1. 海报/菜单/卡片中的图片区或 logo 区替换
2. 商品展示图中的附加小物、标签、装饰件替换
3. 文档或表单中的印章位、头像位、图示位替换
4. 屏幕/界面中的局部卡片、缩略图、头像、数字区块替换
5. 桌面或室内场景中合理位置的小对象插入或移除

低优先或禁止路径：

1. 没有透视、光照或遮挡关系的硬贴图式拼接
2. 纯为增加难度而做的超现实拼贴
3. 语义上明显不可能出现的跨域合成

#### 2.3.5 Registry 增补字段

为了把“现实修改意图”固化到数据里，`manual_local_retouch`、`local_ai_edit`、`splicing_or_compositing` child 样本至少增加以下字段：

```json
{
  "modification_intent": "portrait_beauty_cleanup | object_cleanup | background_clutter_removal | document_text_patch | screen_ui_patch | product_presentation_fix | insert_or_replace_object | poster_layout_replace",
  "region_semantic_type": "skin | hair | face_feature | text_block | logo_block | ui_widget | packaging_label | background_clutter | small_object | poster_image_frame | other_controlled",
  "area_bucket": "small | medium | large",
  "edit_rationale_recorded": true
}
```

没有 `modification_intent` 或 `edit_rationale_recorded != true` 的 child，不得进入 `controlled_complete` production。

### 2.4 第二批截图与载体再采集配额

下表冻结已有图像父样本的截图与物理载体再采集 child 数量。它们不是 root 数量；父样本 split 必须继承到 child。

| workflow family | 抽样父样本数 | 每父派生数 | 目标 child observed images | 执行口径 |
|---|---:|---:|---:|---|
| native screenshot child | 25000 | 1 | 25000 | OS / 手机 / 浏览器截图路径；已有图像作为父样本 |
| screen recapture | 6000 | 1 | 6000 | 江西财经会议室/教室显示设备池 + 项目手机屏幕 + 少量投影 production |
| print-camera recapture | 5000 | 1 | 5000 | 江西财经会议室/教室/办公室可用打印设备池 + 手机翻拍 |
| print-scan recapture | 2000 | 1 | 2000 | 江西财经现场若有可用扫描路径则执行；不具体到设备型号 |
| 合计 | - | - | 38000 | platform 不计入本表 |

当前已冻结 downstream child 合计：

```text
第一批低依赖派生 178000
+ 第二批截图/载体再采集 38000
= 216000 frozen downstream child observed images

controlled roots 121620
+ non-platform downstream children 216000
= 337620 controlled observed images before platform
```

### 2.5 为什么 platform 先不冻结

原因是：

1. `JPEG recompression` 和 `resize/crop` 参数可控、成本低，可以先作为基础信号处理链路。
2. `manual_local_retouch`、`local_ai_edit`、`splicing/compositing`、`global_ai_regeneration` 直接对应 AIGC provenance 的核心监督目标。
3. native screenshot、screen recapture、print-camera recapture、print-scan recapture 数量先按保守规模冻结；现场设备不具体到型号，只记录江西财经会议室/教室/办公室设备池。
4. `platform_reencoding` 仍然重要，但它涉及外部平台权限、账号、版本变化、回收路径和是否真实重编码，必须等 probe/characterization 后另文冻结。

## 3. 下游阶段统一规则

所有下游 workflow 共同遵守：

1. 父样本必须存在且 `output_asset_hash` 可复验。
2. 正式入库 child 必须在父样本完成 `8:1:1` split manifest 后生成或回填。
3. 父样本 split 继承到子样本。
4. 不允许把同一根谱系拆到不同 split。
5. 所有 child artifact 必须单独计算：
   - `output_asset_hash`
   - `decoded_pixel_hash`
   - dimensions
   - format
6. 所有 event 都必须追加到 `chain_events` 末尾。
7. `last_acquisition_event` 只有在真实发生相机/扫描/截图重新采集时才更新。
8. detector-facing 资产不得泄露：
   - 原始文件名
   - 路径标签
   - registry ID 语义
   - 审计 sidecar
   - 账号/平台私密标识

## 4. Workflow Registry 总表

所有下游阶段都必须先建 registry，再建样本。

### 4.1 registry 类型

| registry_kind | 作用 |
|---|---|
| `processing_tool` | recompression、resize、截图工具、编辑器 |
| `platform_workflow` | 真实平台发送/接收工作流 |
| `display_device` | 屏幕翻拍显示设备 |
| `projector_device` | 投影翻拍显示设备 |
| `camera_device` | 翻拍用相机/手机 |
| `printer_device` | 打印机和纸张组合 |
| `scanner_device` | 可选；仅现场确认有稳定扫描路径后再建 |

### 4.2 registry 最低字段

```json
{
  "registry_id": "string",
  "registry_kind": "processing_tool | platform_workflow | display_device | projector_device | camera_device | printer_device | scanner_device",
  "name": "string",
  "version_or_model": "string",
  "collection_role": "production_pool | feasibility_probe | audit_only | held_out_analysis_candidate",
  "configuration_summary": "string",
  "collection_period": {
    "start": "YYYY-MM-DD",
    "end": "YYYY-MM-DD"
  }
}
```

### 4.3 江西财经现场硬件占位规则

下游 physical carrier 相关任务先按江西财经现场可借用设备执行。当前不具体到某一台设备，不写具体品牌型号，也不写成 `jxufe_xxx_a/b/c` 这种已确定设备 ID。正式采集当天只记录现场能确认的信息。

占位规则：

1. 计划层面统一写成“江西财经会议室/教室/办公室可用设备”。
2. registry 先按设备类别建，不按具体设备建。
3. 现场如果能看到品牌型号、驱动、房间号，就作为 audit 字段补充；看不到则不强行填写。
4. 同一类现场设备可先合并为一个 equipment pool，等正式 production 前再决定是否拆分。
5. scanner 不具体到设备型号；只写“江西财经现场可用扫描路径”，现场确认后记录路径信息。

统一 registry 字段模板：

```json
{
  "registry_id": "jxufe_site_equipment_pool",
  "registry_kind": "display_device | projector_device | printer_device | scanner_device",
  "site": "Jiangxi University of Finance and Economics",
  "site_label_zh": "江西财经大学",
  "equipment_scope": "江西财经会议室/教室/办公室可用设备",
  "location_type": "meeting_room | classroom | office | optional",
  "room_id": "optional_onsite_note",
  "make": "optional_onsite_note",
  "model": "optional_onsite_note",
  "driver_or_firmware_version": "optional_onsite_note",
  "exact_model_status": "not_required_at_planning_stage | onsite_confirmed_if_available",
  "collection_role": "feasibility_or_training_pool",
  "notes": "Do not freeze exact hardware at planning stage; record available JXUFE room equipment during onsite execution."
}
```

## 5. Platform 待另文冻结，其余链路为执行草案

以下内容中，`platform_reencoding` 仍然只是技术草案，不属于当前数量冻结版。native screenshot、screen recapture、print-camera recapture、print-scan recapture 的数量已经在 Section 2.4 冻结；本节保留它们的执行口径。

正式执行前，只有以下内容需要另开文件重新确认数量：

```text
platform_reencoding
platform-related combination chains
```

### 5.1 平台传输阶段计划

#### 5.1.1 目标

平台传输阶段只负责真实、可审计、可回收的工作流。离线压缩不能冒充 `platform_reencoding`。

事件标签固定为：

```json
{
  "event_type": "platform_reencoding",
  "event_kind": "manipulation_or_processing",
  "scope": "global"
}
```

只有当工作流经过 probe characterization，并且确实发生了平台端编码/缩放/元数据变化，才允许断言这个事件。

#### 5.1.2 第一版平台阵容

平台覆盖先冻结平台名单，不冻结轮次、总量和每平台 production 数量。

##### 5.1.2.1 Platform roster 冻结

| platform_id | 平台 | 主要路由 | reporting stratum | 当前状态 |
|---|---|---|---|---|
| `platform_x_v1` | X / Twitter | post_retrieve | international | roster_frozen_quantity_pending |
| `platform_instagram_v1` | Instagram | post_story_retrieve | international | roster_frozen_quantity_pending |
| `platform_telegram_v1` | Telegram | send_receive / file_original where available | international | roster_frozen_quantity_pending |
| `platform_whatsapp_v1` | WhatsApp | send_receive | international | roster_frozen_quantity_pending |
| `platform_weibo_v1` | Weibo | post_retrieve | mainland_china | roster_frozen_quantity_pending |
| `platform_rednote_v1` | RedNote / Xiaohongshu | post_note_retrieve | mainland_china | roster_frozen_quantity_pending |
| `platform_wechat_v1` | WeChat | send_receive / moments_or_channel_if_available / file_original where available | mainland_china | roster_frozen_quantity_pending |
| `platform_qq_v1` | QQ | send_receive / group_file where available | mainland_china | roster_frozen_quantity_pending |

说明：

1. 上表只冻结平台覆盖，不冻结每个平台的 production 数量。
2. 每个平台都必须先做 feasibility 和 characterization，确认是否真的发生 resize / recompression / metadata stripping。
3. 如果某个平台无法稳定回收输出文件，可以只保留 registry 和 feasibility 记录，不强行产出 controlled training row。
4. RedNote 与 Xiaohongshu 指同一平台，文档中统一写 `RedNote / Xiaohongshu`。
5. WeChat / QQ 与 WhatsApp / Telegram 这类 messaging path 必须区分 compressed send 和 file/original send；只有实际改变图像文件或元数据的路径才断言 `platform_reencoding`。

#### 5.1.3 平台 probe 阶段

每个真正要产出 `platform_reencoding` 的 workflow，都必须先经过两层探针。

##### 5.1.3.1 feasibility gate

每个 workflow 先做 `10` 样本：

| factor | 要求 |
|---|---|
| format | JPEG + PNG |
| orientation | landscape + portrait |
| short edge | 至少覆盖 3 档 |
| repeat | 至少 1 个重复样本 |

必须满足：

1. sender 与 receiver 配对正确。
2. 回收文件确实来自 receiver 端下载，不是 sender 本地缓存。
3. artifact path 没有覆盖。
4. 人工看图通过。
5. resume 不重复发送。

##### 5.1.3.2 characterization panel

通过 feasibility 后，再做 `256` 样本 characterization：

| factor | levels |
|---|---|
| Input format | JPEG, PNG |
| Short edge | ~512, 1080, 2048, 4096 |
| Content origin | natural, AI-first, locally edited, composite |
| Layout | landscape, portrait |
| Replicate | 4 |

总计：

```text
2 × 4 × 4 × 2 × 4 = 256
```

##### 5.1.3.3 characterization 输出

每个样本记录：

```json
{
  "source_asset_hash": "sha256:...",
  "egress_asset_hash": "sha256:...",
  "source_decoded_pixel_hash": "sha256:...",
  "egress_decoded_pixel_hash": "sha256:...",
  "source_dimensions": [w, h],
  "egress_dimensions": [w, h],
  "format_change": "none | jpeg_to_jpeg | png_to_jpeg | other",
  "metadata_retention": "retained | stripped | partial",
  "event_assertion": "assert | review | no_change"
}
```

只有 `event_assertion = assert` 才能进入训练 manifest。

#### 5.1.4 平台生产阶段

##### 5.1.4.1 父样本来源配比

platform production 数量本版不冻结。后续另文确定 platform quota 后，再按下列父来源类型分配：

| 父来源 | 是否保留 | 说明 |
|---|---:|---|
| natural camera roots | 是 | 覆盖真实照片平台传输 |
| manual_local_retouch | 是 | 覆盖传统局部修图后再传播 |
| local_ai_edit | 是 | 覆盖局部 AI 编辑后再传播 |
| AI-first | 是 | 覆盖 AI 图像平台传输 |
| composites | 是 | 覆盖混合来源图像平台传输 |
| born-digital export | 是 | 覆盖非 AI 数字源平台传输 |

##### 5.1.4.2 每个工作流的最小生产量

本版不冻结每个平台 workflow 的 production 数量。X / Instagram / Telegram / WhatsApp / Weibo / RedNote / WeChat / QQ 只先保留 feasibility 和 characterization 设计；正式 production 数量另文决定。

##### 5.1.4.3 训练 manifest 规则

平台 child 样本必须：

```json
{
  "parent_asset_hashes": ["sha256:<parent>"],
  "last_acquisition_event": "none",
  "chain_events": [
    ...parent_events,
    {
      "event_type": "platform_reencoding",
      "event_kind": "manipulation_or_processing",
      "order": "<append>",
      "scope": "global",
      "semantic_change_degree": "none",
      "mask_path": null,
      "operation_registry_ref": "<platform_workflow_id>"
    }
  ]
}
```

如果平台往返文件/像素都未变化：

- 保留审计记录
- 不断言 `platform_reencoding`
- 不产出训练 row

#### 5.1.5 平台 QA

平台阶段每周必须检查：

1. receiver 下载文件是否唯一可定位。
2. sender/receiver 是否混用同一 profile。
3. 下载目录是否污染。
4. workflow registry 是否冻结。
5. 平台更新版本后，是否需要重新 characterization。

### 5.2 Screenshot 阶段计划

#### 5.2.1 事件定义

截图阶段对应：

```json
{
  "last_acquisition_event": "digital_to_digital_screenshot_capture"
}
```

链路中可选追加一个操作事件，用于记录截图软件/系统路径，但顶层后续采集值必须更新为 `digital_to_digital_screenshot_capture`。

#### 5.2.2 第一版截图阵容

| workflow_id | 设备/系统 | collection role |
|---|---|---|
| `ios_native_screenshot_v1` | iPhone 13 / 17 Pro native screenshot | production_pool |
| `android_harmony_native_screenshot_v1` | Samsung / Huawei / vivo native screenshot | production_pool |
| `macos_native_screenshot_v1` | macOS native screenshot | production_pool |
| `windows_native_screenshot_v1` | Windows native screenshot | production_pool |
| `wechat_desktop_builtin_screenshot_v1` | WeChat desktop client built-in screenshot tool | production_pool |
| `qq_desktop_builtin_screenshot_v1` | QQ desktop client built-in screenshot tool | production_pool |

WeChat / QQ screenshot path 这里特指桌面客户端自带截图工具，不是手机截图，也不是 macOS / Windows 系统截图。该路径对应 `digital_to_digital_screenshot_capture` child。WeChat / QQ send/receive、朋友圈/群聊、file/original send 或 group file 导致的文件回传仍属于 platform workflow，数量另文冻结。

#### 5.2.3 产量目标

native screenshot child 的冻结数量见 Section 2.4：

```text
25000 parents × 1 child / parent = 25000 child observed images
```

父来源以：

- born-digital exports
- natural camera roots displayed in UI
- locally edited images displayed in app/browser

为主。

### 5.3 Recapture 阶段总计划

recapture 包括三条链路：

1. screen recapture
2. print-camera recapture
3. print-scan recapture

#### 5.3.1 统一 recapture 原则

1. recapture 一定涉及先前数字资产。
2. 载体转换事件必须显式入链。
3. `last_acquisition_event` 必须更新为：
   - `physical_to_digital_camera_capture`，若最后是相机翻拍
   - `physical_to_digital_scanner_capture`，若最后是扫描
4. 如果父样本有 dense mask，则要尝试 mask propagation。
5. 若 registration 失败，可保留全局链路标签，但 dense mask 不能继续当真值。

#### 5.3.2 Screen Recapture 计划

##### 5.3.2.1 链路模板

```text
parent digital image
-> digital_to_physical_screen_display
-> physical_to_digital_camera_recapture
-> optional digital_recompression
```

manifest 追加：

```json
[
  {
    "event_type": "digital_to_physical_screen_display",
    "event_kind": "carrier_transformation"
  },
  {
    "event_type": "physical_to_digital_camera_recapture",
    "event_kind": "carrier_transformation"
  }
]
```

顶层：

```json
{
  "last_acquisition_event": "physical_to_digital_camera_capture"
}
```

##### 5.3.2.2 设备阵容

显示/投影设备不具体到某一台设备，按现场设备池执行：

| 设备池 | 现场设备口径 | 类型 | 当前角色 | 现场记录 |
|---|---|---|---|---|
| JXUFE meeting/classroom projector pool | 江西财经会议室/教室可用投影设备 | projector / projection screen | feasibility/probe + small production quota | 房间类型、投影面、输入源、分辨率/亮度若可见 |
| JXUFE meeting/classroom display pool | 江西财经会议室/教室可用显示设备 | classroom display / meeting room screen / monitor | production_pool | 房间类型、屏幕类型、分辨率/缩放若可见 |
| project phone display pool | 项目手机屏幕 | OLED/LCD smartphone display | production_pool | 手机型号、系统版本、亮度、自动亮度状态 |

projector recapture 和 screen recapture 的拍摄设备全部使用手机，不使用 Nikon Z30 或 Hasselblad X2D。独立相机只保留为 native camera root 采集设备，不进入本阶段 recapture 拍摄设备表。

| camera_id | 设备 | recapture 用途 | collection role |
|---|---|---|---|
| `cam_phone_apple_iphone13_a` | iPhone 13 | projector / screen recapture | production_pool |
| `cam_phone_samsung_s23ultra_a` | Samsung Galaxy S23 Ultra | projector / screen recapture | production_pool |
| `cam_phone_huawei_mate70pro_a` | HUAWEI Mate 70 Pro | projector / screen recapture | production_pool |
| `cam_phone_apple_iphone17pro_a` | iPhone 17 Pro | projector / screen recapture | production_pool |
| `cam_phone_vivo_x100pro_a` | vivo X100 Pro | projector / screen recapture | production_pool |

split 执行规则：

1. recapture 拍摄设备只作为 collection variable，不决定 train / validation / controlled_test。
2. parent root 完成 `8:1:1` 后置 split 后，recapture child 继承父样本 split。
3. projector probe 若只是 feasibility，不进入 split 统计；projector production 进入 `screen recapture` 的 6000 总量。
4. 同一个 child 的 split 继承父样本，不因为使用了某台手机而改 split。

##### 5.3.2.3 产量目标

| 父样本数 | 总量 |
|---|---:|
| 6000 | 6000 |

拍摄设备覆盖配额：

| 拍摄设备 | 数量 | 说明 |
|---|---:|---|
| iPhone 13 | 1200 | 覆盖 old-gen iPhone recapture |
| Samsung Galaxy S23 Ultra | 1200 | 覆盖 Samsung ISP recapture |
| HUAWEI Mate 70 Pro | 1200 | 覆盖 HarmonyOS / XMAGE recapture |
| iPhone 17 Pro | 1200 | 覆盖 current-gen iPhone recapture |
| vivo X100 Pro | 1200 | 覆盖 vivo ZEISS imaging recapture |
| 合计 | 6000 | - |

载体类型分配：

| screen recapture 子类型 | 数量 | 说明 |
|---|---:|---|
| direct screen/display recapture | 5400 | 会议室/教室显示屏、显示器、项目手机屏幕 |
| projector recapture production | 600 | 江西财经会议室/教室投影设备，进入冻结 production |
| 合计 | 6000 | 两类都属于 `screen recapture` |

direct screen/display recapture 设备类型分配：

| direct screen/display 子类型 | 数量 | 设备口径 |
|---|---:|---|
| desktop/laptop monitor recapture | 2400 | 项目电脑外接显示器、笔记本屏幕或办公室显示屏 |
| classroom/meeting room screen recapture | 1800 | 江西财经教室/会议室大屏、智慧屏或会议显示屏 |
| phone-screen recapture | 1200 | 项目手机屏幕显示父样本后再用另一台手机翻拍 |
| 合计 | 5400 | 不含 projector production |

projector production 按拍摄设备覆盖：

| 拍摄设备 | projector production 数量 |
|---|---:|
| iPhone 13 | 120 |
| Samsung Galaxy S23 Ultra | 120 |
| HUAWEI Mate 70 Pro | 120 |
| iPhone 17 Pro | 120 |
| vivo X100 Pro | 120 |
| 合计 | 600 |

projector 仍保留一小批 feasibility/probe，不计入当前冻结产量：

| probe 类型 | 父样本数 | 目的 |
|---|---:|---|
| 江西财经会议室/教室投影 probe | 60 | 判断投影分辨率、摩尔纹、亮度、遮光、拍摄距离、可配准性 |

projector production 的 600 个样本只在 probe 的 registration 和画质达到最低 QA 后执行；如果某个现场投影路径不稳定，该路径只保留 probe 记录，不进入 production。

父来源配比：

| 父来源 | 比例 |
|---|---:|
| natural camera roots | 40% |
| local AI edit | 20% |
| composite | 15% |
| born-digital export | 15% |
| AI-first | 10% |

##### 5.3.2.4 显示和翻拍参数冻结

显示参数：

| 项目 | 固定值 |
|---|---|
| display brightness | 70% |
| auto brightness | off |
| dark mode | off |
| scale | default/native |
| image fit | full image visible; no overlay UI |

投影参数：

| 项目 | 固定值 |
|---|---|
| projector source | 连接项目电脑或教室电脑，输入源记录为 HDMI / USB-C / built-in |
| projector mode | 默认标准模式；若可选，记录 standard / presentation / eco |
| projection surface | 记录幕布 / 白墙 / 智慧屏表面 |
| room light | 记录开灯 / 关灯 / 半遮光 |
| projected image fit | 全图可见，不被系统菜单或鼠标遮挡 |
| camera position | 尽量正对投影面；偏角和距离记录 |

翻拍参数：

| 项目 | 固定值 |
|---|---|
| tripod | required |
| viewing angle | 尽量正对，偏角 < 10° |
| distance | 使目标占画面 70%-90% |
| flash | off |
| room light | normal indoor; 记录 lux 档位 |

##### 5.3.2.5 QA

screen recapture 样本拒绝条件：

1. 屏幕上叠加通知/系统 UI 挡住内容。
2. 反射严重导致主体不可见。
3. 对焦失败。
4. registration 无法达到项目阈值。

#### 5.3.3 Print-Camera Recapture 计划

##### 5.3.3.1 链路模板

```text
parent digital image
-> digital_to_physical_print
-> physical_to_digital_camera_recapture
```

顶层：

```json
{
  "last_acquisition_event": "physical_to_digital_camera_capture"
}
```

##### 5.3.3.2 打印阵容

当前不预设具体打印机品牌型号，先按江西财经现场可用设备池执行：

| 设备池 | 现场设备口径 | 类型 | 纸张 | 当前角色 | 现场记录 |
|---|---|---|---|---|---|
| JXUFE meeting/classroom printer pool | 江西财经会议室/教室可用打印或一体机设备 | onsite printer or MFP | A4 普通纸 | production_pool | 房间类型、彩色/黑白、默认质量、驱动/型号若可见 |
| JXUFE office/public printer pool | 江西财经办公室/公共区域可用打印设备 | onsite printer or MFP | A4 普通纸 | production_pool | 地点类型、彩色/黑白、默认质量、驱动/型号若可见 |

照片纸或彩色喷墨不作为当前硬要求；如果现场刚好可用，只做 feasibility note。

##### 5.3.3.3 翻拍设备

优先用手机翻拍：

| camera_id | 用途 |
|---|---|
| iPhone 13 | print-camera recapture production_pool |
| S23 Ultra | print-camera recapture production_pool |
| HUAWEI Mate 70 Pro | print-camera recapture production_pool |
| iPhone 17 Pro | print-camera recapture production_pool |
| vivo X100 Pro | print-camera recapture production_pool |

##### 5.3.3.4 产量目标

| 父样本数 | 总量 |
|---|---:|
| 5000 | 5000 |

拍摄设备覆盖配额：

| 拍摄设备 | 数量 | 说明 |
|---|---:|---|
| iPhone 13 | 1000 | 覆盖 old-gen iPhone 翻拍 |
| Samsung Galaxy S23 Ultra | 1000 | 覆盖 Samsung ISP 翻拍 |
| HUAWEI Mate 70 Pro | 1000 | 覆盖 HarmonyOS / XMAGE 翻拍 |
| iPhone 17 Pro | 1000 | 覆盖 current-gen iPhone 翻拍 |
| vivo X100 Pro | 1000 | 覆盖 vivo ZEISS imaging 翻拍 |
| 合计 | 5000 | split 后置，不按设备绑定 |

##### 5.3.3.5 打印参数冻结

| 项目 | 固定值 |
|---|---|
| print scale | fit to page off；保持原比例 |
| enhancement | off |
| borderless | off，除非专门实验 |
| color management | default driver |
| paper size | A4 |
| duplex | off |
| grayscale/color | 按设备默认；若可选，记录 black-white / color |
| print source | 项目电脑导出 PDF/PNG 后打印；不从聊天软件直接打印 |

##### 5.3.3.6 QA

打印翻拍样本要记录：

- equipment pool：江西财经会议室/教室/办公室可用打印设备
- room_id / location_type，若现场方便确认
- make/model/driver，若现场可见则记录；不可见则不强行填写
- paper type
- print quality preset
- print dialog preset
- camera device
- distance
- lighting class

#### 5.3.4 Print-Scan Recapture 计划

Print-scan 数量先冻结为 `2000` 个 child observed images，但不具体到某台扫描仪。执行时只按“江西财经现场可用扫描路径”记录；如果现场没有稳定可用扫描路径，该配额保留为 pending，不在本文件内转给其他链路。

链路模板：

```text
parent digital image
-> digital_to_physical_print
-> physical_to_digital_scanner_recapture
```

顶层：

```json
{
  "last_acquisition_event": "physical_to_digital_scanner_capture"
}
```

设备口径：

| 设备池 | 现场设备口径 | 当前角色 | 现场记录 |
|---|---|---|---|
| JXUFE available scan path pool | 江西财经现场可用扫描路径 | feasibility + production if stable | 房间/办公室类型、扫描软件、输出格式、分辨率、型号若可见 |

产量目标：

| 父样本数 | 每父派生数 | 总量 |
|---|---:|---:|
| 2000 | 1 | 2000 |

采集路径覆盖配额：

| 最后采集路径 | 数量 | 说明 |
|---|---:|---|
| 江西财经现场可用扫描路径 | 2000 | split 后置，child 继承父样本最终 split |
| 合计 | 2000 | - |

recapture 设备/路径总分配：

| recapture 类型 | 总量 | iPhone 13 | Samsung Galaxy S23 Ultra | HUAWEI Mate 70 Pro | iPhone 17 Pro | vivo X100 Pro | 扫描路径 |
|---|---:|---:|---:|---:|---:|---:|---:|
| screen recapture | 6000 | 1200 | 1200 | 1200 | 1200 | 1200 | - |
| print-camera recapture | 5000 | 1000 | 1000 | 1000 | 1000 | 1000 | - |
| print-scan recapture | 2000 | - | - | - | - | - | 2000 |
| 合计 | 13000 | 2200 | 2200 | 2200 | 2200 | 2200 | 2000 |

扫描参数先固定到最低可执行口径：

| 项目 | 固定值 |
|---|---|
| dpi | 300，若设备不支持则记录实际值 |
| color mode | RGB color / color |
| auto enhancement | off；若无法关闭则记录 |
| output format | PNG or highest-quality available |
| crop | full page scan；后处理裁切另记 event |

QA：

1. 扫描输出必须能复算 `output_asset_hash` 和 `decoded_pixel_hash`。
2. 页面主体不能被自动裁切到缺边。
3. 若扫描软件强制增强、压缩或自动裁切，必须写入 parameters。
4. 若现场扫描路径不稳定，样本进入 `feasibility_only`，不进入 controlled production。

#### 5.3.5 Recapture 中的 mask propagation

当父样本带有：

- `ai_edited_region`
- `spliced_region`
- `source_region_id`

时，recapture workflow 要做 registration。

##### 5.3.5.1 registration 输出

```json
{
  "registration_status": "accepted | rejected",
  "homography_estimated": true,
  "median_reprojection_error_ratio": 0.0012,
  "p95_reprojection_error_ratio": 0.0038
}
```

##### 5.3.5.2 判定规则

若 registration 通过：

- 传播 dense mask
- 必要时写 `uncertain_region`

若 registration 失败：

- 保留全局 recapture 链路标签
- 不保留 dense mask 真值

### 5.4 编辑后再下游的组合链路

#### 5.4.1 允许的组合模板

##### 5.4.1.1 local_ai_edit -> platform

```text
camera root
-> local_ai_edit
-> platform_reencoding
```

##### 5.4.1.2 manual_local_retouch -> platform

```text
camera/export source
-> manual_local_retouch
-> platform_reencoding
```

##### 5.4.1.3 composite -> print -> camera recapture

```text
camera/export source
-> splicing_or_compositing
-> digital_to_physical_print
-> physical_to_digital_camera_recapture
```

##### 5.4.1.4 global regeneration -> screenshot

```text
camera root
-> global_ai_regeneration
-> digital_to_digital_screenshot_capture
```

##### 5.4.1.5 manual_local_retouch -> screen recapture

```text
camera root
-> manual_local_retouch
-> digital_to_physical_screen_display
-> physical_to_digital_camera_recapture
```

#### 5.4.2 不允许的伪链路

以下不允许：

1. 用离线 JPEG 模拟平台重编码。
2. 用截图模拟屏幕翻拍。
3. 没有因果 mask 的整图 AI 改写仍标 `local_ai_edit`。
4. recapture 后仍沿用未通过 registration 的 dense mask。

### 5.5 目录结构

建议下游统一目录：

```text
downstream_workflows/
  registries/
    platform_workflows.jsonl
    display_devices.jsonl
    printers.jsonl
    processing_tools.jsonl
  manifests/
    parents/
    children/
  runs/
    platform/
    screenshot/
    screen_recapture/
    print_camera/
    print_scan/
```

各 workflow 单独维护：

- run manifest
- attempts
- results
- QA summary

### 5.6 下游 Chain Event 执行规则

本节不再写成“执行顺序”。真实传播不是先统一压缩、再统一截图、最后统一平台，而是不同事件按现实生活中的常见程度组合出现。因此本版采用 **chain template assignment**：

```text
parent image
-> 按现实常见程度抽取 1 个 chain template
-> 按 template 顺序执行其中的 event
-> 生成 observed child image
```

执行规则只冻结“怎么组合、哪些组合更常见”。具体每个 root 进入哪个 split、每个 template 最后分到哪些父样本，要等 root pool 集齐并完成 `8:1:1` split manifest 后再排列组合。

#### 5.6.1 Event 词表

下游组合只从以下事件中抽取：

| 简写 | event | 说明 |
|---|---|---|
| `R` | `digital_recompression` | JPEG q90/q75/q50 等重压缩 |
| `C` | `resize_or_crop` | resize、crop、比例变化 |
| `N` | `digital_to_digital_screenshot_capture` | 已有图像再次截图；不是 screenshot root |
| `P` | `platform_reencoding` | 真实平台发送/发布/下载回收后发生的重编码或元数据变化 |
| `M` | `manual_local_retouch` | 非 AI 局部修图 |
| `A` | `local_ai_edit` | 有 causal mask 的局部 AI edit |
| `S` | `splicing_or_compositing` | 拼接、合成、多源组合 |
| `G` | `global_ai_regeneration` | 整图 AI regeneration |
| `D` | `digital_to_physical_screen_display -> physical_to_digital_camera_recapture` | 屏幕/投影翻拍 |
| `T` | `digital_to_physical_print -> physical_to_digital_camera_recapture` | 打印后相机翻拍 |
| `Q` | `digital_to_physical_print -> physical_to_digital_scanner_recapture` | 打印后扫描 |

`P` 必须先经过 platform characterization。若某平台路径没有改变图像文件或元数据，则只能记录为 audit / transport note，不得断言 `platform_reencoding`。

#### 5.6.2 按现实常见程度的组合层级

| 频率层级 | 现实含义 | chain 长度 | template 示例 | 执行权重口径 |
|---|---|---:|---|---|
| very common | 最常见的普通转发/保存痕迹 | 1 | `R`, `C`, `N`, `P` | 占最大比例 |
| common | 常见二次传播或轻编辑后传播 | 2 | `C->R`, `R->N`, `C->P`, `M->R`, `A->R`, `P->N` | 次高比例 |
| medium | 编辑后再传播、截图、平台回收 | 2-3 | `M->C->R`, `A->C->R`, `G->N`, `S->R`, `S->P` | 中等比例 |
| low | 物理载体再采集或编辑后再翻拍 | 2-3 | `D->R`, `T->R`, `Q->R`, `S->T`, `M->D`, `A->N->P` | 小比例，但必须覆盖 |
| rare long-tail | 多次传播、多载体、多编辑叠加 | 4-6 | `G->C->P->N`, `S->T->R->P`, `A->C->R->N`, `M->P->N->R` | 少量长尾 |

默认长尾形状：

| chain event 数 | 相对频率 | 说明 |
|---:|---:|---|
| 1 event | high | 大量样本只经历一次压缩、裁剪、截图或平台回收 |
| 2 events | high-medium | 很多真实图片会经历 resize + recompression、平台 + 截图等二步链 |
| 3 events | medium-low | 编辑后再传播、AI edit 后截图、合成后重压缩 |
| 4 events | low | 多轮传播或载体转换后再平台回收 |
| 5-6 events | rare | 只保留少量长尾，避免训练集被不现实链路主导 |

#### 5.6.3 单步模板

单步模板用于构造最常见、最高频的基础 downstream children。

| template_id | chain template | 常见程度 | 备注 |
|---|---|---|---|
| `single_R` | `R` | very common | 普通 JPEG 重压缩 |
| `single_C` | `C` | very common | resize 或 crop |
| `single_N` | `N` | common | 保存/分享时以截图形式再获取 |
| `single_P` | `P` | common | 仅限 characterization 证明发生重编码的平台路径 |
| `single_M` | `M` | medium | 手动局部修图后直接作为 observed image |
| `single_A` | `A` | medium | 局部 AI edit 后直接作为 observed image |
| `single_S` | `S` | medium-low | 合成图直接作为 observed image |
| `single_G` | `G` | medium-low | 整图 AI regeneration 直接作为 observed image |
| `single_D` | `D` | low | 屏幕/投影翻拍 |
| `single_T` | `T` | low | 打印后相机翻拍 |
| `single_Q` | `Q` | low | 打印后扫描 |

#### 5.6.4 二步模板

二步模板是现实传播中的主体：先发生内容/尺寸/平台变化，再出现压缩、截图或平台回收。

| template_id | chain template | 常见程度 | 说明 |
|---|---|---|---|
| `C_R` | `C->R` | very common | resize/crop 后保存为 JPEG |
| `R_N` | `R->N` | common | 压缩图再次截图 |
| `C_N` | `C->N` | common | 裁剪/缩放后截图 |
| `C_P` | `C->P` | common | 本地 resize 后上传平台 |
| `P_N` | `P->N` | common | 平台图被用户截图 |
| `M_R` | `M->R` | common | 手动修图后重压缩 |
| `A_R` | `A->R` | common | 局部 AI edit 后重压缩 |
| `S_R` | `S->R` | medium | 合成后导出压缩 |
| `G_R` | `G->R` | medium | AI regeneration 后重压缩 |
| `D_R` | `D->R` | low | 屏幕翻拍后再压缩 |
| `T_R` | `T->R` | low | 打印翻拍后再压缩 |
| `Q_R` | `Q->R` | low | 扫描后再压缩 |

#### 5.6.5 三步及以上长尾模板

三步以上组合必须少量采样，重点覆盖真实但不高频的复杂传播链。

| template_id | chain template | 常见程度 | 说明 |
|---|---|---|---|
| `M_C_R` | `M->C->R` | medium | 手动修图、裁剪、重压缩 |
| `A_C_R` | `A->C->R` | medium | 局部 AI edit、裁剪、重压缩 |
| `S_C_R` | `S->C->R` | medium-low | 合成后裁剪压缩 |
| `G_C_N` | `G->C->N` | medium-low | AI regeneration 后裁剪并截图 |
| `M_P_N` | `M->P->N` | low | 修图后平台传播，再被截图 |
| `A_P_N` | `A->P->N` | low | AI edit 后平台传播，再被截图 |
| `S_T_R` | `S->T->R` | low | 合成后打印翻拍，再压缩 |
| `G_C_P_N` | `G->C->P->N` | rare | AI regeneration 后裁剪、平台传播、截图 |
| `S_T_R_P` | `S->T->R->P` | rare | 合成、打印翻拍、压缩、平台传播 |
| `A_C_R_N` | `A->C->R->N` | rare | AI edit、裁剪、压缩、截图 |

#### 5.6.6 平台 characterization 规则

平台任务不作为单独“执行顺序”，而是作为 `P` 事件的前置判定。

| platform group | 平台 | characterization 重点 |
|---|---|---|
| international messaging/social | X / Instagram / Telegram / WhatsApp | 上传/发送后是否 resize、recompress、strip metadata、改变色彩 profile |
| mainland social/messaging | Weibo / RedNote / QQ / WeChat | 普通发送、原图发送、朋友圈/动态、群文件等路径差异 |

每个平台必须至少确认：

1. 输入和回收文件的 byte hash 是否变化。
2. decoded pixel hash 是否变化。
3. dimensions 是否变化。
4. EXIF / ICC / metadata 是否被剥离或改写。
5. 普通发送、原图发送、发布下载、聊天转发等路径是否不同。

只有 characterization 证明发生了图像文件或元数据变化，production child 才追加 `platform_reencoding`。

#### 5.6.7 Template 分配硬规则

1. 先按 root source、内容类型、设备/模型/renderer、QA status 做 parent pool 分层。
2. 再按上述 commonness tier 抽取 chain template。
3. 同一个 parent 可以被抽到多个不同 downstream template，但同一个 output child 只能对应一条有序 chain。
4. local edit / AI edit / compositing 必须在 resize、recompression、platform、screenshot、recapture 之前发生，除非另有真实 workflow 证据。
5. recapture 后可以追加 `R` 或 `P`，但只有 registration 通过时才传播 dense mask。
6. 长尾链路不得为了凑数量无限堆叠；超过 6 个 event 的链路默认不进入本期 controlled training。
7. 任何 template 如果现实路径或工具证据不足，降级为 feasibility/audit，不进入 controlled_complete。

### 5.7 时间计划

| 周次 | 任务 |
|---|---|
| Week 1 | registry 搭建、工具冻结、recipe/参数冻结、root/parent pool QA 工具链、`8:1:1` split manifest 草案；只做 downstream smoke test，不批量生产 child |
| Week 2 | root pool 规模化期间，对已 QA 通过的 early parent 做 small pilot：JPEG recompression、resize/crop、local retouch / local AI / composite / regen；platform roster feasibility |
| Week 3 | 对已 QA 通过的 parent pool 启动 downstream production：基础处理、local edit、composite、regen、native screenshot child、screen recapture、print-camera；同时做 platform characterization，确认 print-scan 可用路径 |
| Week 4 | print-scan、rare long-tail templates、缺口补齐、汇总、QA、manifest freeze；platform production 数量另文冻结后接入 `P` templates |

### 5.8 交付物

本阶段交付：

1. 冻结 registry
2. 每个 workflow 的 run artifacts
3. parent-child manifest 映射
4. QA report
5. downstream summary table

### 5.9 最终判断标准

只有同时满足以下条件，才算下游阶段可用于训练：

1. parent-child hash 链完整。
2. split 无泄漏。
3. `platform_reencoding` 来自真实工作流。
4. `recapture` 的 `last_acquisition_event` 正确。
5. dense mask 只在可信 registration 下保留。
6. detector-facing 资产无路径/元数据标签泄漏。

这份计划的重点不是把所有下游链路一次做满，而是先把最有价值、最容易混淆、最需要真实证据的阶段做对：平台传输与 recapture。
