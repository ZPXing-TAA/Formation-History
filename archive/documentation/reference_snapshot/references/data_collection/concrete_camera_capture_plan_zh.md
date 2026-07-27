# 真实拍摄采集 Concrete Plan v1

计划版本：2026-07-02  
适用项目：AIGC Detection / Provenance chain  
状态：可执行冻结版；实际采集团队按本文件执行，不再临场自由发挥。

## 0. 本计划要产出的东西

本阶段只做一件事：建立一批可审计、可复验、可继续派生的真实拍摄根资产。

目标根样本数（数量固定；要求于 `2026-07-31` 前完成）：

| 设备类型 | 数量 | 每台根图像数 | 小计 |
|---|---:|---:|---:|
| 智能手机 | 5 | 5400 | 27000 |
| 独立相机 | 2 | 2000 | 4000 |
| 合计 | 7 | - | 31000 |

上表中的“根图像数”指根观测数，不是文件数。

- 手机：一张照片文件等于一个根观测。
- 独立相机：一次快门同时产出 RAW + JPEG 时，计为一个根观测、两个原始文件。

拉伸目标：

| 项目 | 数量 |
|---|---:|
| mandatory root observations | 31000 |
| stretch root observations | 35500 |

stretch 的实现方式不是再加设备，而是在 mandatory 采集轮次之外追加：

- 每台手机 `+2` 个完整采集轮次
- 独立相机不追加 stretch，仍按 `2000` roots / 台 mandatory 入库

即：

```text
5 phones × 2 extra rounds × 45 cards × 10 slots = 4500 extra roots
total stretch increment = 4500
```

### 0.1 固定数量与 July 截止的关系

结论：**数量保持固定，不降低到 July pilot 规模。要在 `2026-07-31` 前完成，只能提高并行度、周产能和滚动 QA。**

理由如下：

1. 底层 protocol 中的 `500,000` 指 **public controlled train core observed images**，不是 train + validation + controlled test 的合计。
2. 本文件只冻结 real camera capture root pool；暂不按设备预先切分到 train / validation / controlled test。
   全部 root 文件和 intake manifest 集齐后，再按 `8:1:1` 做分层组合分配；后续派生样本继承最终父 root split。
3. 如果坚持在 `2026-07-31` 前同时完成：
   - root capture
   - recompression / resize
   - local edit / AI edit / compositing / regeneration
   
   那么不能靠减少数量来适应时间，而必须靠并行执行。
4. 固定根数量 `31,000` 仍然合理，因为它提供真实设备、传感器、ISP、光学链和 EXIF 证据。
5. 真实拍摄这一条来源分支负责覆盖：
   - natural roots
   - conventional edits
   - local AI edits
   - global regeneration children
6. 反过来说，如果真实拍摄根图像只有 `2k-5k`，那对最终总目标是不够的，因为：
   - 场景和人物会重复过多；
   - downstream chains 会共享太少根来源；
   - 模型更容易过拟合到少量 root 内容、设备指纹和地点背景。

因此，本计划保持：

- `31,000` mandatory
- `35,500` stretch

同时在时间表里把工作方式改为高并行度执行，而不是改小规模。

所有根图像的顶层标签固定为：

```json
{
  "initial_digital_event": "physical_to_digital_camera_capture",
  "last_acquisition_event": "none",
  "chain_events": [],
  "label_status": "controlled_complete"
}
```

后续 HEIC->JPEG、平台传输、截图、重压缩、AI 编辑、翻拍等都不得覆盖根资产；它们只能作为 child asset 另建记录，并在 `parent_asset_hashes` 里引用根资产 SHA-256。

## 1. 设备阵容冻结

### 1.1 智能手机 5 台

本计划不再追求大量手机型号覆盖，而是追求预算内的传感器和 ISP 多样性。手机阵容冻结为：

- `2` 台 iPhone：一台 old-gen，一台 current-gen。
- `3` 台非 iPhone 手机：分别覆盖 Samsung、HarmonyOS / Huawei、vivo ZEISS imaging 三种成像链。

如果某台具体设备无法借到，只能用同品牌、同定位、同传感器级别或相邻一级替换，并必须在 `device_registry.jsonl` 里标记为 `replacement_of`。不得在采集中临时替换而不登记。

| device_id | 设备 | 系统生态 | collection role | 每台张数 | 选用理由 |
|---|---|---|---|---:|---|
| `cam_phone_apple_iphone13_a` | iPhone 13 | iOS / Apple ISP | pooled_root_collection | 5400 | old-gen iPhone；较早代 Apple 主摄/ISP 路线 |
| `cam_phone_apple_iphone17pro_a` | iPhone 17 Pro | iOS / Apple ISP | pooled_root_collection | 5400 | current-gen user-owned iPhone；当前代 Apple pipeline |
| `cam_phone_samsung_s23ultra_a` | Samsung Galaxy S23 Ultra | Android / Samsung ISP | pooled_root_collection | 5400 | 200MP 高像素主摄 + 双长焦组合；Samsung ISP 风格 |
| `cam_phone_huawei_mate70pro_a` | HUAWEI Mate 70 Pro | HarmonyOS / Huawei XMAGE | pooled_root_collection | 5400 | HarmonyOS / XMAGE 路线；可变光圈主摄 |
| `cam_phone_vivo_x100pro_a` | vivo X100 Pro | Android / vivo ZEISS imaging | pooled_root_collection | 5400 | 1-inch class 主摄；ZEISS / vivo V-series imaging pipeline |

非 iPhone 手机数量固定为 `3` 台，不再扩充。若预算更紧，只能删减为 `2` 台；优先保留 `Samsung + Huawei` 或 `Samsung + vivo`，但不建议只保留单一非 iPhone 品牌。

### 1.1.1 手机相机规格冻结表（仅填 OEM 官方可确认信息）

以下表格只写 OEM 官方可确认的相机规格。若 OEM 未公开 exact sensor model 或 sensor size，本计划不补猜、不引用未核实拆机信息，直接留空并在 `device_registry` 中标注 `undisclosed_by_oem`。

| device_id | 主摄官方信息 | sensor model | sensor size class | 超广角 | 长焦 / 潜望 | 备注 |
|---|---|---|---|---|---|---|
| `cam_phone_apple_iphone13_a` | 12MP main, f/1.6, sensor-shift OIS, Focus Pixels | 未公开 | 未公开 | 12MP, f/2.4, 120° FOV | 无独立长焦 | Apple 官方未公开 exact sensor model / size |
| `cam_phone_apple_iphone17pro_a` | 48MP main, 24mm eq, f/1.78, second-generation sensor-shift OIS, Focus Pixels | 未公开 | 未公开 | 48MP, 13mm eq, f/2.2 | 48MP, 100mm eq, f/2.8, 3D sensor-shift OIS | Apple 官方未公开 exact sensor model / size |
| `cam_phone_samsung_s23ultra_a` | 200MP wide, AF, OIS, f/1.7 | 未公开 | 未公开 | 12MP, f/2.2 | 10MP 3x tele, f/2.4; 10MP 10x tele, f/4.9 | Samsung 官方公开分辨率/光圈/OIS/zoom，不公开 exact sensor model |
| `cam_phone_huawei_mate70pro_a` | 50MP main, 24.5mm eq, f/1.4-f/4.0, OIS | 未公开 | 未公开 | 40MP, 13mm eq, f/2.2 | 48MP macro tele, 92.5mm eq, f/2.1, OIS | HarmonyOS 4.3/5.0 路线；官方未公开 exact sensor model |
| `cam_phone_vivo_x100pro_a` | 50MP main, f/1.75, OIS | 未公开 | 1-inch class | 50MP ultra wide, f/2.0 | 50MP ZEISS APO telephoto, f/2.5, OIS | vivo 官方公开 1-inch main camera、分辨率、光圈、OIS；未公开 exact sensor model |

### 1.2 独立相机 2 台

| device_id | 设备 | collection role | 张数 | 用途 |
|---|---|---|---:|---|
| `cam_dedicated_nikon_z30_a` | Nikon Z 30 | pooled_root_collection | 2000 | APS-C 可换镜头相机基线 |
| `cam_dedicated_hasselblad_x2d100c_a` | Hasselblad X2D 100C | pooled_root_collection | 2000 | 高分辨率大底留出设备 |

### 1.2.1 全设备 Sensor 参数冻结表

下表是 `device_registry` 的 sensor 字段来源。原则是：**只把 OEM 官方披露的信息写成 release 字段；第三方拆机、媒体推测、供应链传闻不写入正式 sensor model / sensor size 字段。**

| device_id | 设备 | collection role | 主采集 sensor / 主摄官方口径 | sensor model | sensor size / class | 分辨率 | 防抖 / 对焦官方信息 | source status |
|---|---|---|---|---|---|---:|---|---|
| `cam_phone_apple_iphone13_a` | iPhone 13 | pooled_root_collection | 12MP Main camera, f/1.6 | OEM 未披露 | OEM 未披露 | 12MP | Main 支持 sensor-shift OIS；100% Focus Pixels | Apple official specs；exact sensor model/size 未披露 |
| `cam_phone_apple_iphone17pro_a` | iPhone 17 Pro | pooled_root_collection | 48MP Fusion Main, 24mm eq, f/1.78 | OEM 未披露 | OEM 未披露 | 48MP | second-generation sensor-shift OIS；100% Focus Pixels | Apple official specs；exact sensor model/size 未披露 |
| `cam_phone_samsung_s23ultra_a` | Samsung Galaxy S23 Ultra | pooled_root_collection | 200MP Wide camera, f/1.7 | OEM 未披露 | OEM 未披露 | 200MP | AF, OIS；另有 3x / 10x telephoto | Samsung official specs；不写第三方 ISOCELL 型号 |
| `cam_phone_huawei_mate70pro_a` | HUAWEI Mate 70 Pro | pooled_root_collection | 5000 万像素超聚光摄像头，F1.4-F4.0，OIS | OEM 未披露 | OEM 未披露 | 50MP | OIS；自动对焦；物理可变光圈 | Huawei official specs；exact sensor model/size 未披露 |
| `cam_phone_vivo_x100pro_a` | vivo X100 Pro | pooled_root_collection | 50MP 1-inch main camera, f/1.75 | OEM 未披露 | 1-inch class | 50MP | OIS；ZEISS imaging；telephoto OIS | vivo official specs；sensor size class 官方披露，exact sensor model 未披露 |
| `cam_dedicated_nikon_z30_a` | Nikon Z 30 | pooled_root_collection | Nikon DX-format CMOS sensor | OEM 未披露具体供应商型号 | 23.5 x 15.7 mm APS-C / DX | 20.9MP effective | 可换镜头系统；镜头与 VR 状态另随 batch 记录 | Nikon official specs；sensor size 官方披露 |
| `cam_dedicated_hasselblad_x2d100c_a` | Hasselblad X2D 100C | pooled_root_collection | 100MP medium-format BSI CMOS sensor | OEM 未披露具体供应商型号 | 43.8 x 32.9 mm medium format / X System | 100MP / 102MP effective note | 5-axis 7-stop IBIS；PDAF | Hasselblad official specs/FAQ；sensor size 官方披露 |

补充记录规则：

1. `sensor_model=OEM 未披露` 不等于缺失；它表示厂商没有公开到可审计精度。
2. 对 Samsung、Apple、Huawei，不使用第三方拆机或媒体推测的 sensor 型号填表。
3. 如果执行阶段设备批次发生变化，必须在 `device_registry` 新增 `sensor_source_url`、`sensor_source_checked_at` 和 `sensor_uncertainty_note`。
4. 专门相机的镜头型号、焦段、光圈不写在 sensor 表里，写入每个 batch 的 lens / capture setting 字段。

官方来源记录：

| source_id | 官方来源 |
|---|---|
| `src_apple_iphone13_specs` | https://support.apple.com/en-us/111872 |
| `src_apple_iphone17pro_specs` | https://www.apple.com/iphone-17-pro/specs/ |
| `src_samsung_s23ultra_specs` | https://www.samsungmobilepress.com/media-assets/galaxy-s23-ultra?tab=specs |
| `src_huawei_mate70pro_specs` | https://consumer.huawei.com/cn/phones/mate70-pro/specs/ |
| `src_vivo_x100pro_specs` | https://www.vivo.com/en/products/param/x100pro |
| `src_nikon_z30_manual_specs` | https://onlinemanual.nikonimglib.com/z30/en/15-08.html |
| `src_hasselblad_x2d100c_faq_specs` | https://www.hasselblad.com/x-system/x2d-100c-faq/ |

### 1.3 设备选择约束：必须有明显不同的传感器/成像链

手机选型必须满足以下约束：

1. 两台 iPhone 必须跨明显代际，不得是相邻 smoke-test 式替换；本计划固定为 `iPhone 13 + iPhone 17 Pro`。
2. 三台非 iPhone 手机至少来自三个不同厂商。
3. 三台非 iPhone 手机中至少一台为高像素主摄路线，至少一台为 HarmonyOS / Huawei 路线，至少一台为 vivo ZEISS / 大底旗舰路线。
4. 不允许两台非 iPhone 设备只是同一主摄传感器的简单换壳机型，除非预算导致无法避免，并在 registry 标记 `sensor_overlap_known=true`。
5. 设备表必须记录：
   - 主摄分辨率
   - 主摄等效焦距
   - 主摄光圈
   - 是否 OIS
   - 超广和长焦是否存在
   - OEM 是否公开传感器型号
   - 若传感器型号仅来自拆机/第三方资料，必须标明 `sensor_model_source=third_party_unverified_for_release`

### 1.4 设备细节表单冻结

每台设备必须填写一条 `device_registry` 记录，新增以下详细字段：

```json
{
  "device_id": "cam_phone_apple_iphone17pro_a",
  "device_kind": "phone | dedicated_camera",
  "manufacturer": "Apple",
  "model_marketing_name": "iPhone 17 Pro",
  "release_generation_bucket": "old_gen | current_gen | current_android_flagship | dedicated_camera",
  "os_or_firmware_version": "recorded_at_collection",
  "camera_app_name": "native_camera",
  "camera_app_version": "recorded_if_available",
  "isp_ecosystem": "Apple | Samsung | Huawei | vivo | Nikon | Hasselblad",
  "main_camera": {
    "sensor_model": "oem_disclosed_or_null",
    "sensor_model_source": "oem_disclosed | teardown_third_party | unknown",
    "sensor_size_class": "1/1.3_in | 1/1.28_in | 1_in | apsc | medium_format | unknown",
    "resolution_mp": 48,
    "equivalent_focal_length_mm": 24,
    "aperture": "f/1.78",
    "ois": true,
    "af": "PDAF | Dual Pixel PDAF | unknown"
  },
  "ultrawide_camera": {
    "present": true,
    "resolution_mp": 12,
    "equivalent_focal_length_mm": 13,
    "aperture": "f/2.2"
  },
  "telephoto_camera": {
    "present": true,
    "resolution_mp": 12,
    "equivalent_focal_length_mm": 120,
    "aperture": "f/2.8",
    "ois": true
  },
  "raw_support": true,
  "heif_support": true,
  "high_res_mode_support": true,
  "notes": "sensor model may be undisclosed by OEM; keep source provenance explicit"
}
```

如果 OEM 没有公开具体 sensor 型号或 sensor size，本项目表单按以下规则处理：

- `sensor_model`：留空或写 `undisclosed_by_oem`
- `sensor_size_class`：留空或写 `undisclosed_by_oem`
- `sensor_model_source`：写 `unknown` 或 `oem_not_disclosed`
- 其余官方可确认字段正常填写，如 `resolution_mp`、`equivalent_focal_length_mm`、`aperture`、`ois`、`af`

不得为了“写满表单”而伪造精确 sensor 型号、sensor size 或第三方未核实信息。

## 2. 全局采集规则

所有设备一律执行：

1. 只使用系统原生相机 App。不得用微信、QQ、Instagram、小红书、Lightroom、第三方美颜相机作为根拍摄工具。
2. 拍摄前擦镜头。
3. 拍摄前同步系统时间；记录时区。
4. 关闭所有滤镜、美颜、瘦脸、皮肤平滑、贴纸、水印。
5. 关闭 Live Photo / Motion Photo / 动态照片。
6. 照片比例固定 `4:3`。除非设备不支持，否则不得使用 `16:9`、`1:1`、全屏比例。
7. 除 `SC043` card-level 要求 `Flash forced On` 外，闪光灯固定 `off`，不得使用 `auto`。
8. 除第 5 节 card-level 要求夜景模式的 card 外，不手动打开夜景。
9. 除第 5 节 card-level 要求人像模式的 card 外，不使用人像模式。
10. 不使用全景、视频截图、连拍挑选、相册编辑、自动增强后保存。
11. 不删除“拍坏”的照片；除非涉及隐私/权利/安全问题，模糊、过曝、欠曝都保留并在 ledger 标注。
12. 根照片从设备复制出来后，入库前不得重命名、压缩、导出、去 EXIF、旋转、预览后另存。

手机原生相机无法完全锁死 ISP 内部行为、HDR 融合、降噪、锐化、色调映射、实际 ISO/快门等底层参数。本计划的处理方式是：用户可控设置完全固定；不可控参数通过 EXIF 和设备 registry 审计记录，绝不手工猜测。

## 3. 手机相机设置冻结

### 3.1 iPhone 设置

在每台 iPhone 拍摄前设置：

| 设置路径 | 固定值 |
|---|---|
| Settings -> Camera -> Formats | 主采集批次使用 `High Efficiency` |
| Settings -> Camera -> Preserve Settings -> Camera Mode | On |
| Preserve Settings -> Creative Controls / Photographic Style | On；拍摄界面选择 `Standard` |
| Preserve Settings -> Exposure Adjustment | On；默认回到 `0.0 EV` |
| Preserve Settings -> Night Mode | On；只在第 5 节 card-level 夜景 card 中使用 |
| Live Photo | Off |
| Flash | Off；仅 `SC043` card-level 强制 On |
| Filter | None |
| Photographic Style | Standard |
| Aspect Ratio | 4:3 |
| Timer | Off |
| Grid | On，便于构图；不影响图像 |
| View Outside Frame | Off |
| Lens Correction | On |
| Macro Control | On；仅 `SC024`, `SC026`, `SC028` 等 card-level 近摄要求允许宏距切换 |
| ProRAW / Resolution Control | 主采集 Off；RAW/ProRAW 仅在另行登记的格式 audit 中使用，不占用 `S01-S10` |
| Location | 如治理允许则 On 供审计；detector-facing 版本必须剥离 |

iPhone 主采集格式：

| 槽位 | 格式 |
|---|---|
| `S01-S10` | HEIC，高效率，原生 Photo 模式 |

本版不再把 `S09` 用作格式/RAW/Most Compatible 变体。`S09` 已改为低机位视角槽位。格式导出、RAW/ProRAW、Most Compatible JPEG 等覆盖进入 born-digital / file-export 计划或单独 device audit，不占用本文件 `31,000` 个真实拍摄 mandatory root 槽位。

如果执行阶段临时发现系统版本不提供某个开关，ledger 填 `not_supported`，不能临时改用第三方 App。

### 3.2 Android / HarmonyOS 设置

在每台 Android/HarmonyOS 手机拍摄前设置：

| 设置项 | 固定值 |
|---|---|
| Camera App | 系统原生相机 |
| Mode | Photo / 照片 |
| Aspect Ratio | 4:3 |
| Output format | 主采集 JPEG |
| HEIF/HEIC | 主采集不启用；若另做格式 audit，单独登记，不计入 mandatory slot |
| RAW / Pro RAW | 主采集不启用；若另做 Pro/Professional audit，单独登记，不计入 mandatory slot |
| AI Scene Optimizer | Off |
| Beauty / Face retouch | Off |
| Filter | None |
| Watermark | Off |
| Motion Photo / Top Shot / Live | Off |
| HDR | 主采集使用系统默认 `Auto`；`SC015` 若设备有 HDR toggle，则按 card-level 要求记录 Auto/On 状态 |
| Flash | Off；仅 `SC043` card-level 强制 On |
| Timer | Off |
| Grid | On |
| Location | 如治理允许则 On 供审计；detector-facing 版本必须剥离 |

Android/HarmonyOS 主采集同样不再把 `S09` 用作格式槽位。`S09` 固定为低机位视角槽位。RAW、HEIF、高像素 JPEG 等格式差异进入 born-digital / file-export 计划或单独 device audit，避免把格式变化和拍摄视角变化混在同一个 root slot 里。

### 3.3 独立相机设置

独立相机统一使用 `M` 手动曝光模式，根资产同时保存 RAW + JPEG。

| 设置项 | 固定值 |
|---|---|
| Mode | Manual / M |
| File | RAW + JPEG Fine |
| Color space | sRGB |
| Picture style / profile | Standard |
| White balance | 按场景表固定 Kelvin，不用 Auto WB |
| Focus | AF-S 单点；文档/静物对中心主体；远景对主体边缘 |
| Stabilization | On，如机身/镜头支持 |
| Noise reduction | Normal/default；不额外打开强降噪 |
| Lens correction | Default/on；记录状态 |
| Flash | Off；本版独立相机 mandatory slot 不做闪光变体 |
| Aperture | 默认 f/5.6；低光可 f/4；人像 f/4 |
| ISO / Shutter / WB | 按第 7 节手动曝光表 |

## 4. 每台手机的 5400 张结构

每台手机不再只做一个 45-card pass，而是执行 `12` 个完整 mandatory 采集轮次。这里的“采集轮次”不是“单一场景主题”，而是同一台设备的一轮**完整采集协议批次**。每个采集轮次都执行同一套 45 张 shot cards 和 10 个槽位，但允许在同一采集轮次内跨多个采集站点完成不同 card；只要它们属于同一份预登记采集协议、同一 `round_id`、同一设备，就计为同一个采集轮次。

每台手机 mandatory 配额：

```text
12 rounds × 45 cards × 10 slots = 5400 root images per phone
```

其中：

- `round_01` 到 `round_12`：mandatory production
- `round_13` 到 `round_14`：stretch only，若执行则每台手机额外 +900 根图像

因此单台手机 stretch 配额为：

```text
14 rounds × 45 cards × 10 slots = 6300 root images per phone
```

### 4.1 采集轮次 / card / slot 的关系

三层结构固定为：

1. `round`
   - 一轮完整采集批次
   - 一个 round 内允许包含室内、室外、文档、人像、屏幕、打印、夜景等多个采集站点
2. `card`
   - 一个内容任务
   - 例如 `SC004 办公桌`、`SC012 车辆/道路`、`SC036 手机屏幕显示`
3. `slot`
   - 同一张 card 的固定拍法变体
   - 例如基准主摄、欠曝、过曝、超广角、长焦、左侧视角、右侧视角、高机位、低机位、距离变体

因此，一个 `round` 不能被理解为单一主题场景。它只是一个完整采集批次；具体从室内、室外、文档、人像、屏幕/打印或夜景哪个站点开始，由当天实际拍摄位置和排班决定，但最终必须补齐该 round 的全部 45 张 shot cards。

### 4.2 每个手机采集轮次的场景域采集模块

为了解决轮次和 card 冲突，每个手机采集轮次固定由以下场景域采集模块组成。45 张 card 分散在这些模块中完成，而不是要求在单一地点一次性拍完。

| 场景域采集模块 | 说明 | 典型覆盖 cards |
|---|---|---|
| `M01_indoor_workspace_home` | 室内办公/住宅/桌面/纹理 | `SC001-SC008`, `SC027`, `SC029-SC031` |
| `M02_outdoor_urban` | 街道、建筑、店招、道路、车辆 | `SC009`, `SC010`, `SC012`, `SC013`, `SC025` |
| `M03_outdoor_nature_sky` | 树叶、草地、天空、水面、HDR 场景 | `SC011`, `SC014`, `SC015`, `SC016` |
| `M04_document_text_product` | 文档、海报、票据、包装、多语言文字 | `SC018-SC023` |
| `M05_people_hands` | 授权人像、手部、发丝/纤维 | `SC026`, `SC032-SC035` |
| `M06_screen_print_reflective` | 屏幕、打印件、透明物、反光材质 | `SC028`, `SC036-SC039`, `SC044`, `SC045` |
| `M07_lowlight_night_flash` | 夜景、低光、点光源、闪光灯 | `SC017`, `SC040-SC043` |

执行规则：

1. 一个采集轮次必须完成全部 45 张 card。
2. card 可以在不同采集站点完成，但必须属于该轮次的预登记采集协议。
3. 同一采集站点可以完成多个 card。
4. 同一 card 不得跨采集轮次拆分到 mandatory 计数中。

### 4.3 采集轮次之间必须变化的条件

为了避免“同场景重复拍 12 遍”导致内容冗余，采集轮次必须在以下至少 `3` 个维度发生变化：

1. 不同物理地点或不同房间。
2. 不同日期。
3. 不同时间段：上午 / 中午 / 傍晚 / 夜间。
4. 不同被摄物组合。
5. 不同人物受试者。
6. 不同天气或室内照明状态。
7. 不同打印件或屏幕显示内容。

不满足上述条件的采集轮次只能进入 `reserve_not_released`，不得计入 mandatory 根样本数。

### 4.4 手机采集轮次现场路线规则

每台手机 `12` 个 mandatory 采集轮次只固定数量和完整性，不固定“从哪个主题场景开始”。现场可以根据当天实际地点、天气、人物到场、室内/室外可用性来安排路线。

硬约束只有三条：

1. 每个 round 必须完成全部 `45 shot cards × 10 slots = 450` 张根图像。
2. 每个 round 必须在 Section 4.3 中至少 `3` 个维度上区别于其他 round。
3. 每个 round 的实际采集路线必须写入采集台账 `capture ledger`，包括地点组、时间段、缺失/补拍情况和 deviation reason。

采集台账中记录的实际路线示例：

| 字段 | 示例 |
|---|---|
| `round_id` | `round_04` |
| `route_summary` | `home desk -> campus street -> printed docs -> authorized hands -> laptop screen -> night street` |
| `variation_dimensions` | `new location; evening+night; new documents; new screen content` |
| `completed_cards` | `45/45` |
| `missing_or_reshoot_note` | `none` |

`round_13` 和 `round_14` 仅作为 stretch 采集轮次；若执行，仍按同样规则完成全部 45 cards，并先进入 `reserve_not_released`。

### 4.5 手机采集轮次标准采集模块组

为了让现场执行可排班，每个手机采集轮次不只定义场景域采集模块，还定义标准采集模块组。一个采集模块组可以覆盖一个或多个场景域采集模块。active shooting time 不含跨地点交通时间。

| 采集模块组 ID | 覆盖模块 | 必拍 cards | 预计 active shooting time | 现场依赖 |
|---|---|---|---:|---|
| `P01_indoor_base` | `M01` | `SC001`, `SC002`, `SC003`, `SC004`, `SC005`, `SC006`, `SC007`, `SC008`, `SC024`, `SC027`, `SC029`, `SC030`, `SC031` | 70 分钟 | 室内场地、桌面、布料、低纹理面、可控隐私清理 |
| `P02_urban_nature_day` | `M02` + `M03` | `SC009`, `SC010`, `SC011`, `SC012`, `SC013`, `SC014`, `SC015`, `SC016`, `SC025` | 55 分钟 | 白天户外、街道/建筑、树叶草地、天空窗口、无清晰车牌 |
| `P03_document_product` | `M04` | `SC018`, `SC019`, `SC020`, `SC021`, `SC022`, `SC023` | 40 分钟 | 自制纸面、包装、公开文本、无真实敏感信息 |
| `P04_people_hands` | `M05` | `SC026`, `SC032`, `SC033`, `SC034`, `SC035` | 45 分钟 | 授权受试者到场、授权记录、可拍摄手部/半身/多人 |
| `P05_screen_print_reflective` | `M06` | `SC028`, `SC036`, `SC037`, `SC038`, `SC039`, `SC044`, `SC045` | 50 分钟 | 第二显示设备、测试图、打印件、玻璃/反光物、亮度可控 |
| `P06_lowlight_night` | `M07` | `SC017`, `SC040`, `SC041`, `SC042`, `SC043` | 45 分钟 | 夜景或低光窗口、小点光源、允许闪光近物 |

单个手机采集轮次的标准 active shooting time 约为：

```text
70 + 55 + 40 + 45 + 50 + 45 = 305 分钟
```

再加：

1. 采集站点间移动：60-120 分钟
2. 设备检查与现场复核：20-30 分钟
3. 授权主体等待与布置：10-20 分钟

因此，单个手机采集轮次的现场总时长按 `6.5-8.0 小时` 预算。

### 4.6 手机 12 条 mandatory 采集轮次现场执行表

下面这张表才是现场执行口径。每个采集轮次都必须完成 6 个采集模块组；差别在于起点、优先依赖和人物/夜景/打印安排不同。

| 采集轮次 | 采集模块组顺序 | 核心依赖 | 预计总时长 | 执行说明 |
|---|---|---|---:|---|
| `round_01` | `P01 -> P02 -> P03 -> P05 -> P04 -> P06` | 室内场地、白天户外、夜景窗口、1 名授权人物 | 7.0 h | baseline 路线；先完成室内与白天采集站点，傍晚后补 `P06` |
| `round_02` | `P02 -> P01 -> P03 -> P04 -> P05 -> P06` | 白天街道、1-2 名授权人物、夜景窗口 | 7.0 h | 以 urban 开场；要求与 `round_01` 不同街区和不同人物 |
| `round_03` | `P03 -> P01 -> P02 -> P05 -> P04 -> P06` | 自制文档/包装、白天街道、打印件、人物 | 7.0 h | 以文档/包装起点；商品包装与多语言文本必须与前两轮次不重复 |
| `round_04` | `P06 -> P01 -> P03 -> P05 -> P02 -> P04` | 夜景窗口、次日或同日白天补拍、人物到场 | 7.5 h | 低光优先轮次；允许夜景和白天拆成同一预登记采集协议的两段 session |
| `round_05` | `P01 -> P04 -> P03 -> P02 -> P05 -> P06` | 新室内场地、新人物、新纸面内容 | 7.0 h | 第二组 indoor/home 轮次；人物和室内布景必须与 `round_01` 明显不同 |
| `round_06` | `P02 -> P03 -> P01 -> P05 -> P04 -> P06` | 新街区、店招、车辆、人物、夜景 | 7.0 h | 第二组 urban 轮次；店招和道路场景需更换行政区或街区 |
| `round_07` | `P04 -> P01 -> P03 -> P02 -> P05 -> P06` | 2-3 名授权人物、手部细节、夜景窗口 | 7.0 h | people-heavy 轮次；`SC032-035` 必须全部在这一轮完成且主体与前轮次不同 |
| `round_08` | `P05 -> P01 -> P02 -> P03 -> P04 -> P06` | 第二显示设备、打印件、反光物、人物 | 7.0 h | recapture-oriented root 轮次；优先保证屏幕/打印/反光材料质量 |
| `round_09` | `P01 -> P03 -> P02 -> P04 -> P05 -> P06` | 新低纹理场地、新文档集、新街道、人像 | 7.0 h | 低纹理和纸面内容优先；白墙、空白纸、阴影面要换场地 |
| `round_10` | `P02 -> P01 -> P05 -> P03 -> P04 -> P06` | 自然/建筑窗口、显示设备、人物、夜景 | 7.0 h | nature/building-heavy 轮次；天空、树叶和 HDR 场景需与前轮次不同天气或地点 |
| `round_11` | `P04 -> P03 -> P01 -> P02 -> P05 -> P06` | 新人物、新商品、新纸面、新街道 | 7.0 h | people + product + document mixed 轮次；强调主体替换 |
| `round_12` | `P06 -> P05 -> P01 -> P02 -> P03 -> P04` | 新夜景窗口、新屏幕/打印内容、人物到场 | 7.5 h | final night-heavy 轮次；夜景与屏幕/打印素材必须和 `round_04`、`round_08` 区分 |

执行硬规则：

1. 缺任一采集模块组，该采集轮次不计入 mandatory。
2. `P04_people_hands` 缺授权主体时，不允许用旧轮次人物补位并伪装成新轮次。
3. `P05_screen_print_reflective` 缺打印件或第二显示设备时，只能延期，不允许删卡。
4. `P06_lowlight_night` 若当日无合格夜景窗口，该采集轮次只能转入 `incomplete_pending_night`，不得先记满 mandatory。
5. 同一采集轮次的全部采集站点必须提前写入轮次执行单，含地点类别、预计到达时间、负责人和备选点。

每个 shot card 的 10 个槽位完全固定，但不是“手机固定不动只调焦段”。本版将 10 个 slot 分成两段：

- `S01-S05`：固定同一个基准机位，只改变曝光或镜头，用来观察设备、镜头、ISP 和曝光策略。
- `S06-S10`：回到主摄 1x、0.0 EV，只改变拍摄视角、机位高度或距离，用来覆盖真实拍照中的构图变化。

每张 card 开拍前先建立 `base_view`：操作者在地面或三脚架位置做临时标记，确定基准拍摄点、基准高度、主体中心和默认构图方向。`S01-S05` 不得移动脚位或三脚架位置；`S06-S10` 必须按下表移动。

曝光基准使用 `card_base_ev`：普通 card 固定 `0.0 EV`；屏幕类 `SC036`, `SC037` 固定 `-0.7 EV` 或最接近 UI 档，防止屏幕高光溢出。slot 曝光变化在 `card_base_ev` 上加减。

`S01-S05` 固定同一基准机位：

| Slot | 机位 | 焦段 / 模式 | 曝光 |
|---|---|---|---|
| `S01` | `base_view` | 主摄 `1x` | `card_base_ev` |
| `S02` | 同 `S01` | 主摄 `1x` | `card_base_ev - 0.7 EV` |
| `S03` | 同 `S01` | 主摄 `1x` | `card_base_ev + 0.7 EV` |
| `S04` | 同 `S01` | 原生超广角 | `card_base_ev` |
| `S05` | 同 `S01` | 原生长焦；无长焦用 `2x digital` | `card_base_ev` |

`S06-S10` 改变视角、机位高度或距离：

| Slot | 机位变化 | 焦段 | 曝光 |
|---|---|---|---|
| `S06` | 左侧约 `30°` | 主摄 `1x` | `card_base_ev` |
| `S07` | 右侧约 `30°` | 主摄 `1x` | `card_base_ev` |
| `S08` | 抬高 `30-60 cm`，俯角 `20°-30°` | 主摄 `1x` | `card_base_ev` |
| `S09` | 降低 `30-60 cm`，仰角 `20°-30°` | 主摄 `1x` | `card_base_ev` |
| `S10` | 改变距离 `30%-50%` | 主摄 `1x` | `card_base_ev` |

slot 目的固定为：`S01` 标准参考，`S02-S03` 曝光变化，`S04-S05` 镜头差异，`S06-S07` 左右视角，`S08-S09` 高低机位，`S10` 距离/尺度变化。若无法达到指定角度或距离，ledger 必须写明限制原因。

手机镜头 slot 映射固定如下。现场不得为了“看起来更好”临时换焦段；如果 UI 显示标签与下表略有差异，按原生镜头按钮执行，并在 ledger 写实际 `zoom_factor`。

| device_id | `S04` 超广角 | `S05` 长焦 / 裁切 |
|---|---|---|
| `cam_phone_apple_iphone13_a` | 原生 `0.5x` ultra-wide | 无独立长焦；固定 `2x digital crop` |
| `cam_phone_apple_iphone17pro_a` | 原生 `0.5x` ultra-wide | 原生 `4x` / 100mm eq telephoto |
| `cam_phone_samsung_s23ultra_a` | 原生 `0.6x` ultra-wide | 原生 `3x` telephoto；不使用 `10x` 作为 mandatory slot |
| `cam_phone_huawei_mate70pro_a` | 原生超广，约 `0.5x-0.6x` / 13mm eq | 原生长焦，约 `3.7x-4x` / 92.5mm eq |
| `cam_phone_vivo_x100pro_a` | 原生超广，约 `0.6x` | 原生 ZEISS APO telephoto，优先原生长焦按钮，不额外 pinch zoom |

构图方向规则：

1. 同一张 card 的 `S01-S10` 默认保持同一构图方向，避免把 orientation 和 slot 变化混在一起。
2. 默认使用横图；文档、手机屏幕、竖向海报、授权半身人像等天然竖向主体，可以在该 card 的执行单中预登记为竖图。
3. 一旦某张 card 选定横图或竖图，该 card 的 10 个 slot 必须全部保持一致；不得临场在不同 slot 间切换横竖。

特殊模式规则：

1. `S08` 不再表示“特殊模式槽位”；`S08` 固定表示高机位视角。
2. Night mode、Portrait mode、Flash、Macro、屏幕亮度、HDR toggle 等改为 **card-level 特殊要求**，见第 5 节。
3. 如果某个 card-level 模式与 `S04` 超广角或 `S05` 长焦不兼容，优先保持 slot 的镜头要求，并在 ledger 写 `mode_not_supported_for_lens`。
4. 如果因为安全、隐私或物理空间限制无法达到 `30°` 或 `30%-50%` 距离变化，允许缩小变化幅度，但必须写 `viewpoint_limited` 和原因。

聚焦规则：

1. `S01-S10`：每张照片拍摄前都点按同一主主体或中心文字区域对焦。
2. `S02-S03`：先点按同一主体，再调曝光补偿到指定档。
3. 屏幕和打印类 shot card：对焦点固定在画面中心。
4. 人像类 shot card：对焦点固定在人眼区域；必须有授权。

## 5. 45 张 shot cards 冻结表

| card_id | 场景 | 位置/内容要求 | card-level 特殊要求 |
|---|---|---|---|
| `SC001` | 桌面混合物体 | 桌面、杯子、笔、纸张、小物件 | 无额外模式；按第 4.6 节 slot 矩阵执行 |
| `SC002` | 书架/书本 | 多本书、细文字、不同颜色书脊 | 无额外模式；按第 4.6 节 slot 矩阵执行 |
| `SC003` | 厨房/包装 | 餐具、包装文字，不含私人信息 | 无额外模式；按第 4.6 节 slot 矩阵执行 |
| `SC004` | 办公桌 | 键盘、鼠标、关闭或清空隐私屏幕 | 无额外模式；按第 4.6 节 slot 矩阵执行 |
| `SC005` | 工具/电子零件 | 线缆、接口、螺丝、工具纹理 | 无额外模式；按第 4.6 节 slot 矩阵执行 |
| `SC006` | 布料/沙发 | 织物纹理、褶皱 | 无额外模式；按第 4.6 节 slot 矩阵执行 |
| `SC007` | 室内植物 | 叶片、花盆、背景墙 | 无额外模式；按第 4.6 节 slot 矩阵执行 |
| `SC008` | 走廊/门牌 | 室内几何线条；不得包含私人门牌号 | 无额外模式；按第 4.6 节 slot 矩阵执行 |
| `SC009` | 街道建筑 | 建筑立面、道路、行人可远景 | 无额外模式；按第 4.6 节 slot 矩阵执行 |
| `SC010` | 店铺招牌 | 公开招牌文字 | 无额外模式；按第 4.6 节 slot 矩阵执行 |
| `SC011` | 树叶/草地 | 高频自然纹理 | 无额外模式；按第 4.6 节 slot 矩阵执行 |
| `SC012` | 车辆/道路 | 避免清晰车牌；必要时换角度 | 无额外模式；按第 4.6 节 slot 矩阵执行 |
| `SC013` | 路牌/地面标线 | 文字和线条 | 无额外模式；按第 4.6 节 slot 矩阵执行 |
| `SC014` | 天空/云/低纹理 | 大面积天空或云 | 无额外模式；按第 4.6 节 slot 矩阵执行 |
| `SC015` | 高动态范围 | 窗边逆光、室内外同框 | 若设备有 HDR toggle，整张 card 使用 HDR Auto/On 并记录状态 |
| `SC016` | 水面/玻璃反射 | 反光、透明、边缘 | 无额外模式；按第 4.6 节 slot 矩阵执行 |
| `SC017` | 夜间街景 | 路灯、霓虹、远处建筑 | Night mode On/Auto；无夜景则标准 |
| `SC018` | A4 黑白文档 | 自制无隐私文本，平放 | 标准照片，不用文档扫描模式 |
| `SC019` | 彩色海报/杂志 | 自制或有权材料 | 无额外模式；按第 4.6 节 slot 矩阵执行 |
| `SC020` | 菜单/票据样式 | 自制模拟票据，不含真实交易信息 | 无额外模式；按第 4.6 节 slot 矩阵执行 |
| `SC021` | 手写笔记 | 自写无隐私内容 | 无额外模式；按第 4.6 节 slot 矩阵执行 |
| `SC022` | 商品包装 | 条形码/小字/反光包装 | 无额外模式；按第 4.6 节 slot 矩阵执行 |
| `SC023` | 多语言文字 | 中英混排或多语言公开文本 | 无额外模式；按第 4.6 节 slot 矩阵执行 |
| `SC024` | 布料近景 | 30-50 cm，纹理清楚 | Macro/close-up；仅此处允许宏距 |
| `SC025` | 砖墙/墙面纹理 | 高频重复纹理 | 无额外模式；按第 4.6 节 slot 矩阵执行 |
| `SC026` | 发丝/纤维 | 经授权的人发或合成纤维 | Macro/close-up |
| `SC027` | 木纹/桌面 | 低频纹理和噪声 | 无额外模式；按第 4.6 节 slot 矩阵执行 |
| `SC028` | 屏幕像素近景 | 显示测试图，不含私人内容 | Macro/close-up；亮度 70% |
| `SC029` | 白墙/纯色 | 低纹理、阴影渐变 | 无额外模式；按第 4.6 节 slot 矩阵执行 |
| `SC030` | 空白纸/桌面 | 大面积低纹理 | 无额外模式；按第 4.6 节 slot 矩阵执行 |
| `SC031` | 暗部阴影 | 室内角落或阴影区域 | 无额外模式；按第 4.6 节 slot 矩阵执行 |
| `SC032` | 授权正面人像 | 单人，正脸，普通表情 | Portrait mode On；美颜 Off |
| `SC033` | 授权侧面人像 | 单人侧脸/半身 | Portrait mode On；美颜 Off |
| `SC034` | 手部与物体 | 手拿物体、细节丰富 | 无额外模式；按第 4.6 节 slot 矩阵执行 |
| `SC035` | 授权多人/半身 | 2-3 人，授权，非敏感场景 | Portrait mode Off；按第 4.6 节 slot 矩阵执行 |
| `SC036` | 手机屏幕显示 | 另一台手机显示自制测试图 | 曝光 -0.7 EV；屏幕亮度 70% |
| `SC037` | 笔记本/显示器 | 显示自制测试图 | 曝光 -0.7 EV；屏幕亮度 70% |
| `SC038` | 普通纸打印图 | 自制图像，A4 普通纸 | 无闪光；按第 4.6 节 slot 矩阵执行 |
| `SC039` | 光面/照片纸打印图 | 自制图像，照片纸 | 无闪光；按第 4.6 节 slot 矩阵执行 |
| `SC040` | 室内低光静物 | 50-100 lux，手持 | Night mode Off/Auto 默认，记录状态 |
| `SC041` | 小点光源 | LED 灯串/远处灯光 | Night mode Auto |
| `SC042` | 夜景模式压力 | 暗室或夜间户外 | Night mode 强制 On，如支持 |
| `SC043` | 闪光灯物体 | 近距离物体，避免人脸 | Flash forced On |
| `SC044` | 玻璃/透明物 | 玻璃杯、窗户反射 | 无额外模式；按第 4.6 节 slot 矩阵执行 |
| `SC045` | 金属/塑料反光 | 金属包装、亮面塑料 | 无额外模式；按第 4.6 节 slot 矩阵执行 |

## 6. 独立相机 2000 张结构

独立相机不执行手机的 45 card 全量表，只执行 20 张核心 card，但同样采用 multi-round 采集。

每台独立相机 mandatory 配额：

```text
10 rounds × 20 cards × 10 slots = 2000 root observations
```

每次曝光同时保存 RAW 和 JPEG，因此文件数通常是：

```text
2000 root observations -> about 4000 files per camera
```

独立相机 stretch 方案：

```text
mandatory 阶段已将每台独立相机固定为 2000 root observations；本版不再给独立相机额外 stretch 配额。
```

核心 card：

```text
SC001, SC002, SC004, SC006, SC009, SC010, SC011, SC014, SC015, SC017,
SC018, SC019, SC021, SC024, SC025, SC029, SC032, SC036, SC038, SC044
```

独立相机 10 个 slot 也改为“固定基准机位 + 视角变化”的结构，不再使用旧版横图/竖图/哨兵重复逻辑。

每张 core card 开拍前先建立 `camera_base_view`：记录三脚架/手持基准点、主体中心、构图方向、标准焦段、标准曝光参数。`D01-D05` 不移动机位；`D06-D10` 回到标准焦段和标准曝光，只移动视角、高度或距离。

`D01-D05` 固定同一基准机位：

| Slot | 机位 | 焦段 / 设置 | 曝光 |
|---|---|---|---|
| `D01` | `camera_base_view` | 标准焦段 | 第 7 节场景基准曝光 |
| `D02` | 同 `D01` | 标准焦段 | 基准曝光 `-0.7 EV` |
| `D03` | 同 `D01` | 标准焦段 | 基准曝光 `+0.7 EV` |
| `D04` | 同 `D01` | 广角焦段 | 第 7 节场景基准曝光 |
| `D05` | 同 `D01` | 长焦/较窄视角 | 第 7 节场景基准曝光 |

`D06-D10` 改变视角、机位高度或距离：

| Slot | 机位变化 | 焦段 | 曝光 |
|---|---|---|---|
| `D06` | 左侧约 `30°` | 标准焦段 | 第 7 节场景基准曝光 |
| `D07` | 右侧约 `30°` | 标准焦段 | 第 7 节场景基准曝光 |
| `D08` | 抬高 `30-60 cm`，俯角 `20°-30°` | 标准焦段 | 第 7 节场景基准曝光 |
| `D09` | 降低 `30-60 cm`，仰角 `20°-30°` | 标准焦段 | 第 7 节场景基准曝光 |
| `D10` | 改变距离 `30%-50%` | 标准焦段 | 第 7 节场景基准曝光 |

独立相机焦段映射固定如下。所有 slot 都必须记录实际 `lens_id`、实际焦距、光圈、ISO、快门和 WB。

| device_id | 标准焦段 | `D04` 广角 | `D05` 长焦 / 较窄视角 |
|---|---|---|---|
| `cam_dedicated_nikon_z30_a` | Nikon Z DX `16-50mm` 设为 `24mm` actual，约 `36mm eq` | `16mm` actual，约 `24mm eq` | `50mm` actual，约 `75mm eq` |
| `cam_dedicated_hasselblad_x2d100c_a` | XCD normal lens class，约 `45-55mm` actual | XCD wide lens class，约 `28-38mm` actual | XCD long lens class，约 `80-90mm` actual |

如果 Hasselblad 当日只借到一支定焦镜头，则 `D04` 和 `D05` 不能伪装成广角/长焦；必须写 `lens_slot_not_supported`，并用同一镜头完成曝光和视角 slot。该轮次可进入 mandatory，但后续 QA 要把这类记录标记为 lens coverage 缺口。

独立相机构图方向规则：同一张 core card 的 `D01-D10` 默认保持同一横竖方向。文档、屏幕、竖向海报、人像等天然竖向主体可以预登记为竖图；一旦确定，10 个 slot 不得临场切换横竖。

每次曝光同时保存 RAW 和 JPEG。RAW 与 JPEG 使用同一个 `capture_group_id`。一个 slot 对应一次快门、一个 root observation；RAW+JPEG 只是同一个 observation 的文件对。

### 6.1 独立相机采集轮次现场路线规则

独立相机的 `cam_round_01` 到 `cam_round_10` 全部计入 mandatory，但不固定每一轮从哪个主题场景开始。现场根据可用地点、镜头、人物、光线和移动成本安排路线。

硬约束：

1. 每个 `cam_round` 必须完成全部 `20 core cards × 10 slots = 200` 个根观测。
2. 每个 `cam_round` 必须覆盖室内/室外/文档/人物/屏幕/打印中的必要 core cards。
3. 每个 `cam_round` 必须在采集台账 `capture ledger` 中记录实际路线、镜头、地点组、补拍和 deviation reason。
4. 独立相机不再使用单独 stretch 轮次。

### 6.2 独立相机采集轮次现场执行表

独立相机每个 `cam_round` 也落为固定采集模块组。由于每个核心 card 都需要 RAW+JPEG，单轮次 active shooting time 比手机更长。

| 采集模块组 ID | 覆盖核心 cards | 预计 active shooting time | 现场依赖 |
|---|---|---:|---|
| `C01_indoor_texture_doc` | `SC001`, `SC002`, `SC004`, `SC006`, `SC018`, `SC019`, `SC021`, `SC029` | 60 分钟 | 室内场地、文档、纹理物、三脚架优先 |
| `C02_outdoor_day` | `SC009`, `SC010`, `SC011`, `SC014`, `SC015`, `SC025` | 45 分钟 | 白天户外、建筑/树叶/天空/HDR 窗口 |
| `C03_people_screen_print` | `SC032`, `SC036`, `SC038`, `SC044` | 45 分钟 | 授权人物、屏幕、打印件、玻璃/透明物 |
| `C04_lowlight_night` | `SC017`, `SC024` | 35 分钟 | 夜景或低光、近摄主体、三脚架优先 |

单个独立相机采集轮次的 active shooting time 约为 `185 分钟`，加移动与换镜头/复核后按 `4.5-5.5 小时` 预算。

| 采集轮次 | 采集模块组顺序 | 核心依赖 | 预计总时长 | 执行说明 |
|---|---|---|---:|---|
| `cam_round_01` | `C01 -> C02 -> C03 -> C04` | 室内场地、白天户外、人物、夜景 | 5.0 h | baseline 相机轮次；尽量同日完成 |
| `cam_round_02` | `C02 -> C01 -> C03 -> C04` | 新户外地点、新室内场地、新人物 | 5.0 h | daylight-heavy 轮次；要求与 `cam_round_01` 换地点 |
| `cam_round_03` | `C03 -> C01 -> C02 -> C04` | 屏幕/打印件、人物、夜景低光 | 5.5 h | document/screen-heavy 轮次；优先保证屏幕与打印质控 |
| `cam_round_04` | `C03 -> C02 -> C01 -> C04` | 新人物、屏幕/打印、白天户外 | 5.5 h | people/screen-heavy 轮次；人物和屏幕内容必须与前轮次不同 |
| `cam_round_05` | `C01 -> C03 -> C02 -> C04` | 第二组室内场地、文档、人物 | 5.0 h | indoor-heavy 轮次；纹理物和文档内容换组 |
| `cam_round_06` | `C02 -> C03 -> C01 -> C04` | 第二组户外、人物、屏幕 | 5.0 h | outdoor-heavy 轮次；建筑和街区换组 |
| `cam_round_07` | `C04 -> C01 -> C03 -> C02` | 夜景优先、文档、人物、户外补齐 | 5.5 h | lowlight-first 轮次；夜景窗口优先锁定 |
| `cam_round_08` | `C03 -> C04 -> C01 -> C02` | 屏幕/打印、夜景、室内、户外 | 5.5 h | recapture-oriented root 轮次；屏幕/打印质量优先 |
| `cam_round_09` | `C01 -> C04 -> C03 -> C02` | 低纹理、夜景、反光、户外 | 5.5 h | texture/reflective-heavy 轮次；强化低纹理和反光内容 |
| `cam_round_10` | `C02 -> C01 -> C04 -> C03` | 最终户外、室内、夜景、人物/屏幕 | 5.5 h | final audit 轮次；补足 coverage gap |

执行硬规则：

1. 独立相机采集轮次不得省略 `C04_lowlight_night`。
2. RAW 和 JPEG 必须成对入库，共享 `capture_group_id`。
3. 曝光参数偏离第 7 节固定表时，必须写 `deviation_reason`。

## 7. 手动曝光固定表

手机 native photo 模式以设备自动曝光为主；手动曝光表用于独立相机全部 slot，以及后续另文冻结的屏幕/打印翻拍实验。若另做 Android Pro / RAW audit，必须单独建 batch，不计入本文件 `S01-S10` mandatory slot。

| 场景 | ISO | Shutter | Aperture | WB | 支架 |
|---|---:|---|---|---:|---|
| 室外日光 | 100 | 1/500 | f/5.6 | 5600K | 手持可 |
| 室外阴天 | 200 | 1/250 | f/5.6 | 6500K | 手持可 |
| 室内明亮 | 400 | 1/100 | f/5.6 | 4000K | 手持可 |
| 室内低光 | 800 | 1/30 | f/4 | 3200K | 三脚架优先 |
| 夜景静物 | 800 | 1/15 | f/4 | 3200K | 三脚架必须 |
| 文档/打印 | 200 | 1/125 | f/5.6 | 5000K | 三脚架优先 |
| 屏幕拍摄 | 100 | 1/60 | f/5.6 | 6500K | 三脚架必须 |
| 运动/行人远景 | 400 | 1/1000 | f/5.6 | 5600K | 手持 |
| 人像室内 | 400 | 1/125 | f/4 | 4000K | 手持 |
| 人像室外 | 100 | 1/500 | f/4 | 5600K | 手持 |

如果曝光严重不可用，可以只调整 ISO，不调整 shutter/WB/aperture。调整必须写入 ledger 的 `deviation_reason`。

独立相机 slot 曝光执行规则：

1. `D01`, `D04-D10` 使用上表对应场景的基准曝光。
2. `D02` 使用基准曝光 `-0.7 EV`，优先通过加快快门实现。
3. `D03` 使用基准曝光 `+0.7 EV`，优先通过放慢快门实现。
4. `D02-D03` 不改变 WB、焦段、光圈和对焦点；如果安全快门不允许，再调整 ISO，并写入 `deviation_reason`。

## 8. 采集批次与目录

每台设备一天内完成一个或多个 batch。batch 命名：

```text
shoot_<YYYYMMDD>_<device_id>_<operator_id>_<part>
```

例：

```text
shoot_20260701_cam_phone_apple_iphone17pro_a_op01_part1
```

复制后目录：

```text
collection/
  originals/
    shoot_20260701_cam_phone_apple_iphone17pro_a_op01_part1/
      DCIM原始文件，不重命名
  registry/
    shoot_20260701_cam_phone_apple_iphone17pro_a_op01_part1.jsonl
    shoot_20260701_cam_phone_apple_iphone17pro_a_op01_part1.csv
    shoot_20260701_cam_phone_apple_iphone17pro_a_op01_part1.summary.json
    shoot_20260701_cam_phone_apple_iphone17pro_a_op01_part1.sha256
  ledgers/
    shoot_20260701_cam_phone_apple_iphone17pro_a_op01_part1_capture_ledger.csv
```

拍摄现场 ledger 必填字段：

```text
batch_id
device_id
operator_id
round_id
card_id
slot_id
original_filename
capture_group_id
scene_family
location_class
lighting_class
orientation
base_view_id
viewpoint_id
horizontal_angle_offset_deg_est
vertical_angle_offset_deg_est
height_delta_cm_est
distance_delta_pct_est
lens_slot
zoom_factor
mode
format_profile
flash_state
exposure_compensation
card_base_ev
focus_protocol
subject_distance_cm_est
tripod_used
privacy_review_required
rights_record_id
deviation_reason
notes
```

在 multi-round 计划下，`round_id` 是强制字段。没有 `round_id` 的 ledger 记录不能计入 mandatory root observations。

## 9. 传输和 SHA-256 入库

### 9.1 传输方式固定

本计划原先默认“直接 USB / 读卡器复制原件”，但在 `31k-35k` 量级上，单纯依赖人工整理 USB 目录的组织成本过高。因此，本计划允许两种合规传输路径：

| 路径 | 适用设备 | 是否允许 | 说明 |
|---|---|---|---|
| direct copy | iPhone / Android / 相机存储卡 | allowed | 直接复制原始文件目录 |
| archive transfer | 已导出的原始文件批次 | allowed | 先打 ZIP，再经百度网盘或等价云盘传输 |

这里必须区分两个层次：

1. **ZIP 文件字节是否变化**：可以用 ZIP 的 SHA-256 校验。
2. **ZIP 内每张原图是否仍是原始字节**：必须在解压后对原始文件目录执行 intake / verify。

如果你们已经观察到“ZIP 经百度网盘上传下载后 SHA-256 不变”，那可以把它作为**归档传输层**。这说明：

- 百度网盘没有改写这个 ZIP 文件本身；
- 你可以安全地把 ZIP 作为批次运输容器；
- 但根资产的权威锚点仍然应该是解压后每个原始文件的 SHA-256 intake manifest，而不是只保留 ZIP 的哈希。

### 9.2 允许的 ZIP + 百度网盘流程

允许的归档流程固定为：

```text
设备/存储卡导出原始文件
-> 按 batch 组目录
-> 生成 ZIP
-> 对 ZIP 计算 SHA-256 与 .sha256 sidecar
-> 上传百度网盘
-> 下载 ZIP
-> 校验 ZIP SHA-256 与 sidecar 一致
-> 解压到 intake 目录
-> 对解压后的原始文件执行 intake
-> 对 intake manifest 执行 verify
```

ZIP 传输 only proves archive integrity. 真正进入项目 provenance root pool 的，仍然是解压后逐文件 intake 的结果。

### 9.3 ZIP 打包规则

ZIP 必须满足：

1. 一个 ZIP 对应一个 `batch_id`。
2. ZIP 内只放该 batch 的原始文件，不混入 manifest、截图、文档、缩略图、导出图。
3. ZIP 文件命名固定：

```text
<batch_id>.zip
```

4. ZIP sidecar 固定：

```text
<batch_id>.zip.sha256
```

5. 打包前不得先批量改名、另存、导出或预处理图片。
6. 如果设备导出目录中包含明显无关文件，先在受控 staging 目录中整理，再打 ZIP；这个 staging 整理动作必须写入 ledger。

### 9.4 ZIP 校验命令

上传前对 ZIP 计算哈希：

```bash
python3 camera_intake_workflow/sha256_camera_intake.py hash \
  ./transfer/<batch_id>.zip
```

若要生成 sidecar，可使用系统命令或受控脚本写出标准 `.sha256` 文件；下载后校验：

```bash
python3 camera_intake_workflow/sha256_camera_intake.py hash \
  ./transfer/<batch_id>.zip \
  --check ./transfer/<batch_id>.zip.sha256
```

只有当 ZIP 校验通过时，才允许解压并进入 intake。

### 9.5 解压后仍必须做 intake / verify

解压后目录进入：

```text
collection/originals/<batch_id>/
```

然后执行：

```bash
python3 camera_intake_workflow/sha256_camera_intake.py intake \
  ./collection/originals/<batch_id> \
  --manifest ./collection/registry/<batch_id>.jsonl \
  --collection-id <batch_id> \
  --operator <operator_id> \
  --notes "ingested from verified zip archive"
```

再执行：

```bash
python3 camera_intake_workflow/sha256_camera_intake.py verify \
  ./collection/registry/<batch_id>.jsonl \
  --root ./collection/originals/<batch_id> \
  --require-seal \
  --check-unexpected \
  --report ./collection/registry/<batch_id>.verify.json
```

### 9.6 禁止的传输方式

以下方式仍然禁止：

```text
微信/QQ/邮件直接传图片文件
社交平台上传后再保存
百度网盘在线预览后另存图片
Photos/Preview/Lightroom 打开后另存
批量重命名后再入库
先去重再入库
只校验 ZIP 不做解压后逐文件 intake
```

### 9.7 直接复制路径的入库命令

如果某个 batch 走的是 `direct copy`，则使用与 ZIP 路径相同的 intake / verify 命令，只是 `--notes` 建议写为：

```text
direct device copy; no edit before intake
```

多 batch 汇总：

```bash
python3 camera_intake_workflow/sha256_camera_intake.py consolidate \
  ./collection/registry/*.jsonl \
  --output ./collection/registry/camera_roots_july_31000.jsonl \
  --catalog-id camera_roots_july_31000
```

## 10. Split 后置分配规则

本版不再按设备提前冻结 split。全部 `31000` 个 mandatory camera roots 先进入同一个 `camera_root_pool_pending_split`。所有 root 文件、ledger、intake manifest 和 QA 结果集齐后，再按 `8:1:1` 做分层组合分配。

目标根样本 split：

| split | 比例 | camera root 目标数 | 说明 |
|---|---:|---:|---|
| train | 80% | 24800 | 训练根池；不绑定特定设备 |
| validation | 10% | 3100 | 验证根池；从完整 root pool 后置抽取 |
| controlled_test | 10% | 3100 | 控制测试根池；从完整 root pool 后置抽取 |
| 合计 | 100% | 31000 | mandatory camera roots |

后置分配的基本规则：

1. 不以设备型号直接决定 split；iPhone 17 Pro、vivo X100 Pro、Hasselblad 等设备都不是天然 validation/test。
2. 分配时按 `device_id`、`round_id`、`card_id`、`scene_family`、`location_class`、`lighting_class`、人物/文档/测试图 source group 做分层抽样。
3. 同一 `capture_group_id` 不得跨 split。
4. 同一 shot card 的 `S01-S10` 不得跨 split。
5. 同一人物授权拍摄的所有照片不得跨 split，除非授权和场景完全独立且经治理批准。
6. 同一文档/海报/测试图作为内容源时，其所有拍摄版本不得跨 split。
7. split manifest 生成前不得创建正式 downstream child；如果需要提前跑 pipeline，只能标记为 `pre_split_technical_run`，等 split manifest 冻结后再决定是否入库。

## 11. 后续派生配额

31000 个 camera roots 入库并完成 `8:1:1` split manifest 后，后续派生从 root pool 中抽样执行，不改变父样本 split。派生数量不在本相机采集文件中单独维护，统一以 `downstream_provenance_stage_plan_zh.md` 为准。

当前下游文件已经冻结 non-platform downstream children：

```text
digital_recompression / resize_or_crop / manual_local_retouch /
local_ai_edit / splicing_or_compositing / global_ai_regeneration /
native screenshot child / screen recapture / print-camera recapture /
print-scan recapture

frozen non-platform downstream children = 216000
```

这里的“根图像抽样”是 workflow-parent assignment，不是额外 root 入库数；同一个 root 可以被抽去做多个不同派生链路。因此不能把抽样父样本数相加后解释为 root pool 大小。root pool 大小仍然是 `31000` mandatory；`35500` stretch 上限暂时作为 reserve，不进入当前 public split 统计。

platform transmission 数量仍然另文冻结。完整 `500k` train core event distribution 等 `8:1:1` split manifest 完全冻结后再回算，见 `downstream_provenance_stage_plan_zh.md`。

## 12. QA 验收门槛

每个 batch 必须满足：

| 检查 | 通过条件 |
|---|---|
| SHA-256 intake | 全部文件可哈希，manifest seal 存在 |
| verify | exit code 0 |
| 文件数量 | 与 ledger 记录一致；差异必须解释 |
| 设备 EXIF | make/model 与 `device_id` 匹配；缺失则人工复核 |
| 格式 | 与槽位要求一致；不一致标记 deviation |
| 隐私/权利 | 无未经授权人脸、车牌、住址、私人屏幕、真实票据敏感信息 |
| 拍摄设置 | 每张 card 的 S01-S10 均存在；缺槽不得用其他场景补 |
| 画质 | 不因普通模糊/噪声拒绝；只拒绝镜头被遮挡、全黑、完全不可识别、严重误拍 |
| split | 未跨设备/人物/内容源泄漏 |

人工审计：

```text
每个设备至少抽查 50 张；
每个 scene family 至少抽查 20 张；
所有 privacy_review_required=true 的照片 100% 审查；
所有 deviation_reason 非空的照片 100% 审查。
```

## 13. 采集日程

| 阶段 | 时间 | 任务 | 产物 |
|---|---|---|---|
| Day 0 | 准备日 | 设备借用、系统设置、ledger 模板、权限授权 | device registry 草案 |
| Day 1 | smoke | 每台设备拍 `SC001`, `SC018`, `SC036` 三张 card，共 30 张/手机 | smoke intake + verify |
| Day 2 | smoke QA | 检查 EXIF、格式、传输方式、ledger 可用性 | 修正 registry，不改 shot plan |
| Week 1 | round block A | 5 台手机执行 `round_01`-`round_03`，2 台相机执行 `cam_round_01`-`cam_round_03` | 约 7950 根 |
| Week 2 | round block B | 5 台手机执行 `round_04`-`round_06`，2 台相机执行 `cam_round_04`-`cam_round_06` | 约 7950 根 |
| Week 3 | round block C | 5 台手机执行 `round_07`-`round_09`，2 台相机执行 `cam_round_07`-`cam_round_08` | 约 7550 根 |
| Week 4 | round block D + consolidate + manifest build + audit | 5 台手机执行 `round_10`-`round_12`，2 台相机执行 `cam_round_09`-`cam_round_10`；并完成全部 batch 汇总、root manifest freeze、QA | `camera_roots_july_31000.jsonl` |

如果 production 实际超过 `31000` 张 mandatory 配额，不删除已入库文件；超出样本保留在 registry，进入 `reserve_not_released`。如果进一步执行手机 stretch 采集轮次，则目标上限更新为 `35500`。

## 14. 发布前 detector-facing 清理

训练/评估输入不得暴露：

```text
原始文件名
设备目录名
拍摄人姓名
EXIF GPS
C2PA 或审计 sidecar
manifest 路径
shot card id
device collection role
```

发布包中允许保留给审计使用的 registry，但 detector 训练 dataloader 只能读取规范化后的图像文件和允许标签，不得从路径或元数据偷看答案。

## 15. 不允许临场修改的事项

以下事项若要修改，必须产生 `plan_deviation_record`：

1. 替换设备。
2. 改变每台设备的配额结构、采集轮次数或每轮次的 card-slot 结构。
3. 改变 45 张 shot card。
4. 改变 S01-S10 槽位定义。
5. 改用第三方相机 App。
6. 改用无线/平台传输作为根文件传输。
7. 拍摄后先编辑再 intake。
8. 把同一根资产的派生样本分到另一个 split。
9. 删除拍坏但合规的真实照片。
10. 把无完整授权的人像或敏感文档放入 controlled_complete。

这份计划的核心是固定可控变量，同时保留真实手机 ISP 的自然复杂性。项目需要的是可审计的真实拍摄链路，不是把手机相机伪装成实验室传感器。
