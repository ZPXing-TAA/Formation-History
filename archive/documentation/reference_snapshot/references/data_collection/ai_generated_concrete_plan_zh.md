# AI-Generated Root 具体执行计划 v1

计划版本：2026-07-02  
适用项目：AIGC Detection / Provenance chain  
状态：类型冻结版；模型与工作流覆盖参考 AIGIBench 的“多模型、多任务、多风格”思路，但按本项目 provenance 标注体系重写

## 0. 这份计划的作用

本文件只定义 `model_to_digital_ai_generation` 这一类 root 的采集、注册、QA、split 和后续衍生接口。

本文件不处理：

1. 真实相机拍摄 root
2. digital file export root
3. 基于已有图像的 AI edit / inpainting / outpainting / img2img
4. 人脸换脸、身份迁移、deepfake 视频帧
5. 平台回传、截图、打印翻拍、屏幕翻拍

原因很明确：本文件只收集“模型直接产出第一张图”的 AI-first root。

## 1. 顶层定义冻结

`model_to_digital_ai_generation` 的定义固定为：

> 生成模型直接产生第一个数字图像资产。

顶层标签固定为：

```json
{
  "initial_digital_event": "model_to_digital_ai_generation",
  "last_acquisition_event": "none",
  "chain_events": [],
  "label_status": "controlled_complete"
}
```

### 1.1 明确包含

下列情况计入 AI-generated root：

1. text-to-image 全图生成
2. prompt-guided image generation，但没有保留任何已有图像资产作为父样本
3. model 内部从噪声、latent、token 或程序化 prompt 直接生成图像
4. API 或本地模型第一次输出的 PNG/JPEG/WebP 图像

### 1.2 明确排除

下列情况不计入 AI-generated root：

1. 已有图像经 AI 改写  
   - 属于 `global_ai_regeneration` 或 `local_ai_edit`
2. inpainting / outpainting / replacement  
   - 属于 `local_ai_edit`
3. 人脸换脸 / identity transfer  
   - 本期不做 root；如做，归入 AI edit 或 video/deepfake 子计划
4. AI 生成后再截图保存  
   - 顶层 root 仍应是 AI generation；截图是 child
5. AI 生成图上传平台后回收  
   - 平台结果是 child
6. AI 生成图打印再翻拍  
   - recapture 是 child

## 2. 参考 AIGIBench 的覆盖方式，但不机械照抄任务名

你已经指定这部分参考 AIGIBench 的模型多样性覆盖。这里我采用的是“覆盖思路”，不是直接把 benchmark 任务名搬进数据计划。

对本项目更有用的，是把 AIGIBench 式覆盖拆成 4 个维度：

1. **模型家族覆盖**
2. **托管方式覆盖**
3. **视觉域覆盖**
4. **生成控制与可复验性覆盖**

本项目不需要为了“benchmark 看起来大而全”去收过多不可控分支。我们需要的是可追溯、可复验、可留出评估的 AI root pool。

## 3. v1 mandatory 覆盖维度

### 3.1 模型家族覆盖

v1 必须至少覆盖 4 个彼此明显不同的生成器家族，且没有单一家族超过训练 AI-root 的 `35%`。

建议 mandatory family bucket：

| family_bucket | 说明 |
|---|---|
| `diffusion_api_closed` | 闭源托管 diffusion 家族 |
| `diffusion_api_open_weights_hosted` | 托管的开源权重 diffusion 家族 |
| `diffusion_local_open_weights` | 本地可复验 diffusion 家族 |
| `autoregressive_or_other_generator` | 非典型 diffusion 路线或明显不同生成范式 |

这里故意不在本文件里把具体模型名一次性写死，因为模型版本变动太快。最终执行前，应单独建 `generator_registry` 冻结具体模型和版本。

### 3.1.1 AIGIBench 锚点 + 年份化模型表

本计划仍以 AIGIBench 官方 repo / README 里直接点名过的模型家族为锚点，但模型表现在直接按 **年份、是否纳入本期执行、执行角色** 来冻结。

| 模型 | release_year | 开闭源 | access_mode | 角色 | execution_status | 平台风险 | 说明 |
|---|---:|---|---|---|---|---|---|
| R3GAN | 2024 | open/local | `open/local` | production_pool | `mandatory` | low | 保留 1 个 GAN noise-to-image 锚点，不再堆太多早期 GAN |
| FLUX1-dev | 2024 | open/local | `open/local` | production_pool | `mandatory` | low | AIGIBench 直接点名；保留为 open-weight diffusion 主干 |
| Stable Diffusion 3 | 2024 | open/local | `open/local` | production_pool | `mandatory` | low | 现代 diffusion 基线 |
| Qwen-Image | 2025 | open/local | `open/local` | production_pool | `mandatory` | low | 2025 开源中文/文本渲染强项模型，适合 text-heavy 与中英混排场景 |
| Imagen 4 | 2025 | closed/api | `closed/api` | production_pool | `mandatory` | medium | Google 当前代 closed API 图像生成路线 |
| Midjourney-V6 | 2024 | closed/web-only | `closed/web-only` | production_pool | `mandatory` | high | 保留 Web-only 闭源工作流；不承担大配额 |
| Firefly Image5 | 2026 | closed/api | `closed/api` | production_pool | `mandatory` | medium | Adobe 当前代生成 API 路线；补商业创意工具生态分布 |
| gpt-image-2 | 2026 | closed/api | `closed/api` | production_pool | `mandatory` | medium | OpenAI 当前最新 image generation API 模型 |
| Z-Image | 2026 | open/local | `open/local` | production_pool | `mandatory` | low | 2026 官方公开权重的高质量开源路线，适合现代 photorealistic 与 bilingual text 组 |
| Z-Image-Turbo | 2025 | open/local | `open/local` | held_out_analysis_candidate | `analysis_candidate` | low | 2025 发布的 turbo 变体，作为现代 held-out open model |
| StyleGAN-XL | 2022 | open/local | `open/local` | held_out_analysis_candidate | `analysis_candidate` | low | 保留 1 个 GAN family 留出模型 |
| SD-v1.4 | 2022 | open/local | `open/local` | held_out_analysis_candidate | `optional_older_baseline` | low | 早期 diffusion 兼容基线，配额严格压低 |
| DALL-E 3 | 2023 | closed/api | `closed/api` | held_out_analysis_candidate | `optional_older_baseline` | medium | 旧代闭源 API 对照，只做 older baseline hold-out |
| ProGAN | 2018 | open/local | `open/local` | held_out_analysis_candidate | `optional_older_baseline` | low | 早期 GAN 对照，只保留极小 older baseline 配额 |

以下模型本期不做，也不进入 registry：

- `BlendFace`
- `InSwap`
- `FaceSwap`
- `ImSwap`
- `WFIR`
- `BLIP`
- `Infinite-ID`
- `InstantID`
- `CommunityAI`
- `SocialRF`

### 3.2 托管方式覆盖

| hosting_mode | mandatory | 说明 |
|---|---:|---|
| `closed_api_hosted` | 是 | 商业托管模型，现实传播面强 |
| `open_weights_hosted_service` | 是 | 第三方托管的开源权重 |
| `local_inference_controlled` | 是 | 本地可复验 |
| `community_frontend_wrapped` | 否 | 可放 held-out，不建议做太多 |

### 3.3 视觉域覆盖

AI root 不按“风格标签”乱堆，而按 detector 真正在意的视觉域冻结：

| visual_domain | mandatory | 说明 |
|---|---:|---|
| `photographic_people` | 是 | 人像、多人、半身、全身、近景 |
| `photographic_objects` | 是 | 单物体、商品、食物、器物 |
| `photographic_scenes` | 是 | 室内、街景、自然、夜景、建筑 |
| `graphic_illustration` | 是 | 插画、海报式、图形化视觉 |
| `text_heavy_composition` | 是 | 含明显文本区域、海报、卡片、界面化版式 |

### 3.4 生成控制与可复验性覆盖

| control_mode | mandatory | 说明 |
|---|---:|---|
| `plain_prompt` | 是 | 纯文本提示 |
| `style_constrained_prompt` | 是 | 明确风格或媒介约束 |
| `layout_or_text_constrained_prompt` | 是 | 明确版式/文本/排版约束 |
| `seed_program_controlled_generation` | 是 | 同 prompt 下按固定 seed policy 出样 |

本期不把 image-to-image、reference-guided、character-consistent personalization 放进 root。那些是后续 AI-edit 或 mixed-chain 问题。

### 3.4.1 术语纠偏

本文件不再使用“seed 强度”这种说法。

原因是：

1. `seed` 控制的是随机起点，不是生成强弱。
2. 真正更接近“强度”的变量是：
   - `prompt_constraint_strength`
   - `guidance_scale_or_equivalent`
   - `sampling_steps`
   - `style_strength_or_platform_equivalent`
3. `seed` 在本项目里承担的是：
   - 同语义条件下的系统性多样化
   - 可复验性分层
   - 近邻样本组构造

### 3.4.2 seed control level 冻结

所有进入 registry 的模型，都必须先冻结 `seed_control_level`。

| level | 字段值 | 含义 | 是否可当硬实验变量 |
|---|---|---|---|
| L0 | `none` | 平台不暴露 seed，或官方接口没有 seed | 否 |
| L1 | `logged_only` | seed 可记录，但官方未承诺稳定复现 | 否，最多作弱控制 |
| L2 | `session_repeatable` | 同时期、同配置下通常可复现，但跨版本/跨时段不保证 | 谨慎使用 |
| L3 | `fully_reproducible` | 本地权重、本地推理、关键参数冻结，可稳定复跑 | 是 |

### 3.4.3 seed policy 冻结

在 `seed_control_level` 之外，每个模型还必须冻结 `seed_policy`。

| seed_policy | 说明 | 典型用途 |
|---|---|---|
| `random_single` | 不指定 seed，单 prompt 单输出 | L0 平台或不暴露 seed 的闭源 API |
| `fixed_single` | 固定 1 个 seed，单 prompt 单输出 | 闭源 API / Web-only 的保守采集 |
| `seed_sweep_4` | 同 prompt 跑 4 个 seed | 本地 diffusion 主力方案 |
| `seed_sweep_8` | 同 prompt 跑 8 个 seed | GAN 或高密度近邻分析组 |
| `canonical_replay` | 固定 prompt + 固定 seed 定期重跑 | 漂移审计、复验审计 |

执行约束：

1. `L3` 模型必须至少支持 `seed_sweep_4` 或 `seed_sweep_8`。
2. `L1` 和 `L2` 模型不得承担全量 seed-sweep quota，只能承担：
   - `fixed_single`
   - 少量 `canonical_replay`
3. `L0` 模型不得写虚假的 seed 值充当控制变量；没有 seed 就记 `null`。

### 3.4.4 当前 v1 模型 seed 策略表

以下表格按 `2026-06-30` 执行口径冻结。后续若官方接口能力变化，应只升级 registry，不回写历史样本口径。

| 模型 | access_mode | seed_control_level | recommended_seed_policy | reproducibility_tier | 说明 |
|---|---|---|---|---|---|
| R3GAN | `open/local` | `fully_reproducible` | `seed_sweep_8` | `strong` | GAN 主力可控组，可作为本期 train 的唯一高占比 GAN |
| FLUX1-dev | `open/local` | `fully_reproducible` | `seed_sweep_4` | `strong` | 本地可复验组 |
| Stable Diffusion 3 | `open/local` | `fully_reproducible` | `seed_sweep_4` | `strong` | 仅在本地受控推理下按 L3 执行 |
| Qwen-Image | `open/local` | `fully_reproducible` | `seed_sweep_4` | `strong` | 官方 README 直接给出 diffusers 与 `manual_seed` 用法 |
| Z-Image | `open/local` | `fully_reproducible` | `seed_sweep_4` | `strong` | 官方 README 直接给出 pipeline 与 `manual_seed` 用法 |
| Z-Image-Turbo | `open/local` | `fully_reproducible` | `seed_sweep_4` | `strong` | 官方 README 直接给出 turbo pipeline 与 `manual_seed` 用法 |
| Imagen 4 | `closed/api` | `session_repeatable` | `fixed_single` + `canonical_replay` | `medium` | 仅在固定版本、固定参数、关闭 watermark 冲突条件下按 L2 处理 |
| gpt-image-2 | `closed/api` | `none` | `random_single` | `weak` | 当前官方文档未把 seed 暴露为图像生成主控制字段 |
| Firefly Image5 | `closed/api` | `none` | `random_single` | `weak` | 当前公开 API 文档未暴露 seed 控制字段 |
| Midjourney-V6 | `closed/web-only` | `logged_only` | `fixed_single` + `canonical_replay` | `weak` | 可记录 seed，但不作为强可复验变量 |
| StyleGAN-XL | `open/local` | `fully_reproducible` | `seed_sweep_8` | `strong` | GAN held-out generator |
| ProGAN | `open/local` | `fully_reproducible` | `seed_sweep_8` | `strong` | 仅 older baseline 对照使用 |
| SD-v1.4 | `open/local` | `fully_reproducible` | `seed_sweep_4` | `strong` | 仅 older diffusion baseline 使用 |
| DALL-E 3 | `closed/api` | `none` | `random_single` | `weak` | 仅 older baseline 对照使用；不承担本期主力 |

## 4. v1 不做的 AI 子类

以下内容在本期明确排除：

1. personalized character consistency workflows
2. face swap / identity replacement
3. video generation frame extraction
4. audio-reactive visual generation
5. 3D asset generation and rendering
6. controlnet/ref-image driven image-to-image roots
7. inpainting / outpainting roots

理由：

1. 这些流程大多不是纯粹的 first-image AI root
2. 它们会引入父图像或身份来源，溯源语义已经变了
3. 这类样本更适合进入 `global_ai_regeneration`、`local_ai_edit`、`splicing_or_compositing` 或专门的 deepfake 子计划

## 5. Generator Registry 冻结要求

最终执行前，每一个 AI root 都必须能映射到生成器 registry。

### 5.1 registry 最低字段

```json
{
  "generator_id": "gen_family_a_001",
  "provider_name": "string",
  "model_family": "string",
  "model_release_label": "string",
  "release_year": 2025,
  "access_mode": "open/local | closed/api | closed/web-only",
  "hosting_mode": "closed_api_hosted | open_weights_hosted_service | local_inference_controlled | community_frontend_wrapped",
  "role_bucket": "production_pool | held_out_analysis_candidate",
  "execution_status": "mandatory | analysis_candidate | optional_older_baseline",
  "generation_mode": "text_to_image",
  "supports_seed": true,
  "seed_control_level": "none | logged_only | session_repeatable | fully_reproducible",
  "recommended_seed_policy": "random_single | fixed_single | seed_sweep_4 | seed_sweep_8 | canonical_replay",
  "reproducibility_tier": "weak | medium | strong",
  "supports_size_control": true,
  "supports_guidance_or_equivalent": true,
  "supports_style_prompting": true,
  "notes": "freeze exact version before production"
}
```

### 5.2 冻结原则

1. 训练集至少覆盖 3 个 AIGIBench 直接点名的大类：GAN noise-to-image、diffusion text-to-image、open-source / local generation path。
2. validation 至少保留 1 个闭源 API 模型和 1 个手工网页工作流模型。
3. held-out 至少保留 1 个 GAN 模型和 1 个与训练权重/实现路径不同的 diffusion 模型。
4. 不允许单一 provider 垄断 AI root。
5. `BlendFace`、`InSwap`、`FaceSwap`、`ImSwap`、`WFIR`、`BLIP`、`Infinite-ID`、`InstantID`、`CommunityAI`、`SocialRF` 本期不做，不进入 `model_to_digital_ai_generation` root v1，也不进入 registry。
6. `closed/api` 和 `closed/web-only` 模型必须用“直接文件输出”或等价的可复验下载路径；不能通过截图把平台界面当成 root。
7. `seed_control_level = none` 的模型，不得伪造 seed sweep 配额。
8. `closed/api` 和 `closed/web-only` 模型即使暴露 seed，也默认不按 `fully_reproducible` 处理；只有 probe 证明跨重复请求稳定后，才允许升到 `session_repeatable`。
9. `DALL-E 3` 当前执行口径按 `seed_control_level = none` 冻结；如官方后续新增 seed 接口，升级 registry 即可，不回写历史口径。
10. 当前 mandatory 执行池优先覆盖 `2024-2026` 模型；`2023` 及更早模型仅作 older baseline，总占比建议不超过 AI-root 的 `15%`。
11. 当前 `closed/api` mandatory/validation 组合至少覆盖 3 个独立 provider：`OpenAI`、`Google`、`Adobe`。

## 6. Prompt Program 设计

AI root 的多样性主要靠 prompt program，而不是只靠模型数量。

### 6.1.0 内容对齐原则

prompt 设计必须和 `concrete_camera_capture_plan_zh.md` 的场景空间对齐。这里的目标不是让 AI 去复刻相机照片，而是让 AI 和相机共享同一批内容轴，从而避免模型通过“内容类别”去学 shortcut。

硬约束：

1. 每条 prompt 必须先落到一个 `camera_anchor_module`，再落到一个 `prompt_family`。
2. 同一个模型不能只吃某几个内容模块，必须覆盖全部 7 个 camera anchor module。
3. `text_poster_card`、`illustration_graphic`、`screen_print_reflective` 不能被抽象风格 prompt 代替，必须有明确内容锚点。
4. `people`、`document/text`、`screen/print`、`night/lowlight` 四类内容不能被合并成“杂项”。
5. 每个 content anchor 内必须继续变化主体数量、视角、距离、文本密度、反光程度、光照条件，不能只换词不换内容。
6. prompt program 的分布不能只在“内容类别”上对齐 camera；还必须在“视角/距离/曝光感/镜头感/画面复杂度”这些 shot-level 变量上对齐 camera root 的 card-slot 结构。

### 6.1.0.1 与相机 card-slot 结构对齐的 prompt 规则

AI root 不记录真实 EXIF，也不伪造传感器元数据；但 prompt program 必须显式模拟相机采集中已经冻结的 shot geometry 与 exposure distribution。这里对齐的是“画面生成约束”，不是伪造硬件元数据。

相机侧已经冻结：

- `S01-S05`：基准机位下的曝光/镜头变化
- `S06-S10`：主摄 1x 下的左右视角/高低机位/距离变化

因此 AI 侧必须为每个 `camera_anchor_card_id` 建立 `prompt_slot_variant`，固定映射如下：

| prompt_slot_variant | 对齐的 camera slot | AI prompt / render 约束 |
|---|---|---|
| `PV_S01_base_view` | `S01` | 标准视角、标准距离、正常曝光感、主主体居中或 card 规定构图 |
| `PV_S02_darker` | `S02` | 同一场景语义和构图基础上，更暗一档的低曝光感或高光压制感 |
| `PV_S03_brighter` | `S03` | 同一场景语义和构图基础上，更亮一档的高曝光感或阴影抬升感 |
| `PV_S04_ultrawide_like` | `S04` | 更广视角、边缘透视更明显、主体尺度略小 |
| `PV_S05_tele_like` | `S05` | 更窄视角、主体更集中、背景压缩感更强 |
| `PV_S06_left_oblique` | `S06` | 左侧约 30 度斜视角 |
| `PV_S07_right_oblique` | `S07` | 右侧约 30 度斜视角 |
| `PV_S08_high_angle` | `S08` | 高机位俯拍，俯角约 20-30 度 |
| `PV_S09_low_angle` | `S09` | 低机位仰拍，仰角约 20-30 度 |
| `PV_S10_distance_shift` | `S10` | 同类主体下改变拍摄距离 30%-50%，引起景别变化 |

执行规则：

1. 每个 `camera_anchor_card_id` 至少要覆盖一整套 `PV_S01-PV_S10` 变体中的核心子集，production 主力卡面优先覆盖全套 10 种。
2. `PV_S02` 和 `PV_S03` 只改“曝光感/亮度感/高光阴影关系”，不允许顺便改主体、构图方向或内容密度。
3. `PV_S04` 和 `PV_S05` 只改“视角宽窄/主体尺度/透视压缩感”，不允许顺便换成另一个内容场景。
4. `PV_S06-PV_S10` 只改视角、机位高度或距离，不允许顺便加入新的关键主体。
5. 同一 `prompt_group_id` 下的 slot-like 变体必须共享同一内容锚点，只允许在 frozen 视角变量上变化。
6. 若某模型对视角控制很差，可以放宽到“近似高机位/近似低机位/近似广角感”，但必须记录 `slot_alignment_confidence`，不能假装严格对齐。

### 6.1.1 与 camera capture 对齐的内容锚点

| camera_anchor_module | 对齐的 camera card 组 | 对应 prompt 主题要求 | 常见 shortcut 风险 |
|---|---|---|---|
| `M01_indoor_workspace_home` | `SC001-SC008`, `SC024`, `SC027`, `SC029-SC031` | 桌面、书架、厨房包装、办公桌、工具、布料、植物、走廊、木纹、白墙、阴影 | 只写“室内漂亮场景”会过于泛化 |
| `M02_outdoor_urban` | `SC009`, `SC010`, `SC012`, `SC013`, `SC025` | 街道、建筑立面、店招、道路、车辆、路牌、地面标线 | 只用单一城市地标会偷懒 |
| `M03_outdoor_nature_sky` | `SC011`, `SC014`, `SC015`, `SC016` | 树叶、草地、天空、云、水面、反射、HDR 背景 | 只用蓝天/绿地会过于重复 |
| `M04_document_text_product` | `SC018-SC023` | A4 文档、海报、菜单、票据、手写笔记、商品包装、多语言文字 | 只靠 clean poster 或单一 doc layout 容易泄漏捷径 |
| `M05_people_hands` | `SC026`, `SC032-SC035` | 正脸、侧脸、半身、多人数、手持物体、发丝/纤维 | 只用标准证件照式人像会过窄 |
| `M06_screen_print_reflective` | `SC028`, `SC036-SC039`, `SC044`, `SC045` | 手机屏幕、笔记本/显示器、打印图、照片纸、玻璃、透明物、金属/塑料反光 | 只用手机屏会太单一 |
| `M07_lowlight_night_flash` | `SC017`, `SC040-SC043` | 夜间街景、低光静物、小点光源、夜景模式压力、闪光灯物体 | 只用霓虹夜景会变成风格捷径 |

### 6.1.2 prompt family 与 camera anchor 的绑定

`prompt_family` 仍然保留，但它只表示较高层的内容类型，不能脱离 `camera_anchor_module` 单独使用。

| prompt_family | 必须绑定的 camera anchor module | 最少覆盖的 camera card anchors | 备注 |
|---|---|---|---|
| `people_portrait` | `M05_people_hands` | `SC026`, `SC032`, `SC033`, `SC034`, `SC035` | 人像必须和手部 / 物体交互 / 多人数变化一起出现 |
| `object_product` | `M01_indoor_workspace_home`, `M04_document_text_product`, `M06_screen_print_reflective` | `SC001-SC007`, `SC018-SC023`, `SC038-SC045` | 物体 / 商品 / 包装 / 文档 / 反光物都在此类里轮换 |
| `indoor_scene` | `M01_indoor_workspace_home` | `SC001-SC008`, `SC024`, `SC027`, `SC029-SC031` | 室内不能只拍桌面，必须轮换书架、厨房、走廊、布料、植物 |
| `outdoor_scene` | `M02_outdoor_urban`, `M03_outdoor_nature_sky` | `SC009-SC016`, `SC025` | 城市与自然必须同时覆盖，不得只做单一街景 |
| `night_lowlight` | `M07_lowlight_night_flash` | `SC017`, `SC040-SC043` | 低光要覆盖夜景、静物、点光、闪光四种子类型 |
| `illustration_graphic` | `M04_document_text_product`, `M06_screen_print_reflective` | `SC018-SC023`, `SC028`, `SC036-SC045` | 图形化表达也要扎根于文档、屏幕、打印、反光类内容 |
| `text_poster_card` | `M04_document_text_product`, `M06_screen_print_reflective` | `SC018-SC023`, `SC028`, `SC036-SC045` | 文本密集样本必须和文档 / 屏幕 / 打印件绑定 |

每个 prompt family 还必须继续在内部拆分：

1. 主体数量：single / pair / group / no-human
2. 文本密度：none / sparse / medium / dense
3. 反光程度：none / low / medium / high
4. 纹理密度：low / medium / high
5. 视角：front / side / top-down / oblique / close-up
6. 光照：day / indoor / backlit / lowlight / flash

除此之外，还必须额外冻结与 card-slot 对齐的 6 个 shot-level 变量：

1. `view_geometry_bucket`: `base | left_oblique | right_oblique | high_angle | low_angle`
2. `distance_bucket`: `tight | medium | farther`
3. `lens_feel_bucket`: `normal | ultrawide_like | tele_like`
4. `exposure_feel_bucket`: `normal | darker | brighter`
5. `orientation_policy`: `landscape_locked | portrait_locked`
6. `slot_alignment_confidence`: `strict | approximate`

如果某个模型只学会了某一类固定内容组合，比如“干净正脸人像”或“白底文档海报”，它就不合格。

### 6.1 prompt family

| prompt_family | 说明 |
|---|---|
| `people_portrait` | 单人、多人、半身、全身、特写 |
| `object_product` | 商品、器物、食物、静物 |
| `indoor_scene` | 室内生活、办公、零售、家居 |
| `outdoor_scene` | 街景、建筑、交通、自然 |
| `night_lowlight` | 夜景、霓虹、低照度 |
| `illustration_graphic` | 插画、海报感、图形设计感 |
| `text_poster_card` | 含短文本、标题、卡片布局 |

### 6.2 prompt 变量

每条 prompt family 至少变化：

1. 主体类别
2. 视角
3. 景别
4. 光照条件
5. 背景复杂度
6. 文本密度
7. 颜色倾向
8. 风格约束强度
9. seed policy
10. output aspect ratio
11. guidance / equivalent control
12. sampling depth
13. `camera_anchor_module`
14. `camera_anchor_card_id`
15. `content_anchor_variant_id`
16. `render_style_family`
17. `shortcut_risk_tag`
18. `content_density_bucket`
19. `prompt_slot_variant`
20. `view_geometry_bucket`
21. `distance_bucket`
22. `lens_feel_bucket`
23. `exposure_feel_bucket`
24. `orientation_policy`
25. `slot_alignment_confidence`

### 6.2.1 真正的“生成强度”变量

如果需要表达模型“有多听 prompt”“有多发散”“有多风格化”，优先记录以下变量，而不是把这些含义错误压到 seed 上：

| control_axis | 说明 |
|---|---|
| `prompt_constraint_strength` | prompt 描述密度和约束硬度 |
| `guidance_scale_or_equivalent` | diffusion CFG 或平台等价控制量 |
| `sampling_steps` | 去噪/采样步数 |
| `style_strength_or_platform_equivalent` | 风格化、chaos、stylize 等平台特有控制量 |
| `camera_anchor_module` | 对齐到相机侧的内容模块 |
| `camera_anchor_card_id` | 对齐到相机侧的 card 或 card group |
| `content_anchor_variant_id` | 用于区分同一 anchor 下的变体 |
| `render_style_family` | `photographic | graphic_illustration | text_poster_card | documentary` |
| `shortcut_risk_tag` | `low | medium | high` |
| `content_density_bucket` | `sparse | medium | dense` |
| `prompt_slot_variant` | 对齐到 `S01-S10` 的 prompt 视图变体 |
| `view_geometry_bucket` | 视角几何桶 |
| `distance_bucket` | 景别/距离桶 |
| `lens_feel_bucket` | 广角感/长焦感/正常视角桶 |
| `exposure_feel_bucket` | 暗一档/标准/亮一档的曝光感桶 |
| `orientation_policy` | 横图锁定或竖图锁定 |
| `slot_alignment_confidence` | 该样本对 slot 语义的贴合度 |

本文件中的 seed 字段只表达随机初始化控制，不表达“强度”。

### 6.3 提示词审计字段

每个样本至少记录：

```json
{
  "prompt_text": "string",
  "negative_prompt_text": "string_or_null",
  "seed": 12345,
  "seed_control_level": "none | logged_only | session_repeatable | fully_reproducible",
  "seed_policy": "random_single | fixed_single | seed_sweep_4 | seed_sweep_8 | canonical_replay",
  "seed_group_id": "string_or_null",
  "requested_aspect_ratio": "1:1 | 4:5 | 3:4 | 16:9",
  "requested_resolution": [1024, 1024],
  "sampler_or_scheduler": "string_or_null",
  "sampling_steps": 30,
  "guidance_scale_or_equivalent": "number_or_string_or_null",
  "style_strength_or_platform_equivalent": "number_or_string_or_null",
  "style_intensity_bucket": "low | medium | high",
  "camera_anchor_module": "M01_indoor_workspace_home",
  "camera_anchor_card_id": "SC001",
  "content_anchor_variant_id": "M01_SC001_v1",
  "prompt_slot_variant": "PV_S01_base_view",
  "view_geometry_bucket": "base",
  "distance_bucket": "medium",
  "lens_feel_bucket": "normal",
  "exposure_feel_bucket": "normal",
  "orientation_policy": "landscape_locked",
  "slot_alignment_confidence": "strict",
  "render_style_family": "photographic | graphic_illustration | text_poster_card | documentary",
  "shortcut_risk_tag": "low | medium | high",
  "content_density_bucket": "sparse | medium | dense",
  "text_rendering_expected": false
}
```

### 6.4 每个图的保存字段与落盘规范

这一节不再只写“建议记录什么”，而是把 **每一张 AI root 图必须保存的文件与字段** 直接冻结成执行规范。

### 6.4.1 每张图必须落盘的物料

每个 AI-generated root 样本至少落 4 类物料：

1. **主图文件**
   - 真正进入 root pool 的首个图像文件
2. **sidecar JSON**
   - 与主图同 stem 的结构化记录
3. **内部预览图**
   - 统一转成 `jpg` 小图，仅供人工质检，不替代 root
4. **内部原始响应引用**
   - API 响应、网页下载记录、任务日志、请求日志等内部证据

其中：

1. 主图文件和 sidecar JSON 是 **必选**
2. 内部预览图是 **必选内部资产**
3. 原始响应引用在能拿到时 **必选**；平台不提供时允许 `null`

### 6.4.2 命名与路径冻结

所有 AI root 的文件命名固定为：

```text
sample_id.ext
sample_id.json
sample_id.preview.jpg
sample_id.response.json
```

目录结构固定为：

```text
ai_generated_root/{collection_bucket}/{generator_id}/{sample_id}.{ext}
ai_generated_root/{collection_bucket}/{generator_id}/{sample_id}.json
previews/ai_generated_root/{collection_bucket}/{generator_id}/{sample_id}.preview.jpg
internal_logs/ai_generated_root/{collection_bucket}/{generator_id}/{sample_id}.response.json
```

机器字段 `collection_bucket` 只允许：

```text
pending_split
production_pool
held_out_analysis_candidate
audit_only_internal
```

ID 命名固定为：

```text
sample_id = air_{splitcode}_{modelcode}_{8digit}
generation_request_id = genreq_{modelcode}_{yyyymmdd}_{6digit}
request_group_id = reqgrp_{modelcode}_{promptfamily}_{6digit}
prompt_group_id = pgrp_{promptfamily}_{modelcode}_{6digit}
seed_group_id = sgrp_{modelcode}_{6digit}
```

约束：

1. 一律小写
2. 只允许字母、数字、下划线
3. 不允许空格
4. 不允许中文文件名
5. 主图和 sidecar 必须同 stem

### 6.4.3 单图 sidecar JSON 全字段模板

下面这份模板是 **每张图都要存** 的 sidecar 结构。除明确允许为 `null` 的字段外，其余字段都必须写出。

```json
{
  "schema_version": "ai_generated_root_record_v1",
  "sample_id": "air_tcore_qwen_00001234",
  "root_source_ids": ["root_air_tcore_qwen_00001234"],
  "source_branches": null,
  "split": "pending_split",
  "role_bucket": "production_pool",
  "execution_status": "mandatory",
  "release_visibility": "public_release",
  "include_in_release": true,
  "include_in_training": true,
  "sample_status": "accepted",

  "generation_request_id": "genreq_qwen_20260708_000123",
  "request_group_id": "reqgrp_qwen_people_portrait_000321",
  "prompt_group_id": "pgrp_people_portrait_qwen_000321",
  "seed_group_id": "sgrp_qwen_000321",
  "candidate_index_in_request": 1,

  "generator_id": "gen_qwen_image_001",
  "provider_name": "Qwen",
  "model_family": "Qwen-Image",
  "model_release_label": "Qwen-Image",
  "access_mode": "open/local",
  "hosting_mode": "local_inference_controlled",
  "seed_control_level": "fully_reproducible",
  "seed_policy": "seed_sweep_4",

  "operator_id": "op_01",
  "collection_date": "2026-07-08",
  "request_timestamp_utc": "2026-07-08T02:14:11Z",
  "download_timestamp_utc": "2026-07-08T02:14:19Z",
  "client_runtime": "diffusers_0.35.0",
  "execution_environment_id": "gpu_ws_01",
  "account_workspace_ref": "local_qwen_stack_01",
  "platform_job_id": null,
  "raw_provider_response_ref": "internal_logs/ai_generated_root/pending_split/gen_qwen_image_001/air_tcore_qwen_00001234.response.json",

  "prompt_family": "people_portrait",
  "prompt_template_id": "pt_people_portrait_0041",
  "prompt_variant_id": "pv_people_portrait_0041_b",
  "visual_domain": "photographic_people",
  "prompt_language": "zh",
  "prompt_text": "string",
  "negative_prompt_text": null,
  "prompt_constraint_strength": "medium",
  "text_rendering_expected": false,

  "seed": 42,
  "seed_index_in_group": 1,
  "requested_aspect_ratio": "4:5",
  "requested_resolution": [1024, 1280],
  "actual_resolution": [1024, 1280],
  "sampler_or_scheduler": "FlowMatchEulerDiscreteScheduler",
  "sampling_steps": 30,
  "guidance_scale_or_equivalent": 4.5,
  "style_strength_or_platform_equivalent": null,
  "quality_mode": null,
  "watermark_setting": "unknown_or_not_exposed",
  "safety_filter_mode": "default",
  "output_format_requested": "png",
  "output_format_actual": "png",
  "mime_type": "image/png",

  "file_name": "air_tcore_qwen_00001234.png",
  "relative_asset_path": "ai_generated_root/pending_split/gen_qwen_image_001/air_tcore_qwen_00001234.png",
  "relative_sidecar_path": "ai_generated_root/pending_split/gen_qwen_image_001/air_tcore_qwen_00001234.json",
  "relative_preview_path": "previews/ai_generated_root/pending_split/gen_qwen_image_001/air_tcore_qwen_00001234.preview.jpg",
  "file_size_bytes": 1452837,
  "width": 1024,
  "height": 1280,
  "color_space": "RGB",
  "bit_depth": 8,
  "has_alpha": false,
  "exif_present": false,
  "embedded_metadata_present": false,
  "metadata_retention_note": "none",

  "parent_asset_hashes": [],
  "output_asset_hash": "sha256:...",
  "decoded_pixel_hash": "sha256:...",
  "perceptual_hash": "phash64:...",
  "file_hash_verified": true,
  "pixel_hash_verified": true,

  "label_status": "controlled_complete",
  "initial_digital_event": "model_to_digital_ai_generation",
  "last_acquisition_event": "none",
  "chain_events": [],
  "dense_masks": {
    "ai_origin_region": null,
    "ai_edited_region": null,
    "spliced_region": null
  },

  "qa_status": "pass",
  "root_definition_check_pass": true,
  "direct_first_file_check_pass": true,
  "prompt_record_complete": true,
  "visual_qc_pass": true,
  "safety_release_pass": true,
  "duplicate_check_status": "unique",
  "rejection_reason": null,

  "rights_snapshot_ref": "terms_qwen_image_2026_07_01",
  "redistribution_status": "public_release",
  "notes": null
}
```

### 6.4.4 字段组解释

#### A. 身份与分流字段

| 字段 | 规则 |
|---|---|
| `schema_version` | 固定写 `ai_generated_root_record_v1` |
| `sample_id` | 单图唯一 ID，不得复用 |
| `root_source_ids` | 对 root 样本必须有且仅有 1 个 root ID |
| `source_branches` | AI root 固定写 `null` |
| `split` | 采集期写 `pending_split`；最终由全局 8:1:1 manifest 回填 |
| `role_bucket` | `production_pool | held_out_analysis_candidate` |
| `execution_status` | `mandatory | analysis_candidate | optional_older_baseline` |
| `release_visibility` | `public_release | audit_only | internal_only` |
| `include_in_release` | 是否进正式 release manifest |
| `include_in_training` | 采集期不直接决定训练集合；由最终 split manifest 决定 |
| `sample_status` | `accepted | rejected | review` |

#### B. 请求与分组字段

| 字段 | 规则 |
|---|---|
| `generation_request_id` | 每次生成请求唯一 ID |
| `request_group_id` | 同一批执行任务组 ID |
| `prompt_group_id` | 同一 prompt group 共用 |
| `seed_group_id` | 同一 seed sweep 共用；无 seed 时写 `null` |
| `candidate_index_in_request` | 多候选输出时从 `1` 开始编号；单输出也写 `1` |

#### C. 生成器与执行环境字段

| 字段 | 规则 |
|---|---|
| `generator_id` | 必须能回查到 generator registry |
| `provider_name` | 供应方或项目名 |
| `model_family` | 例如 `Qwen-Image`、`Imagen 4` |
| `model_release_label` | 版本或发布标签 |
| `access_mode` | `open/local | closed/api | closed/web-only` |
| `hosting_mode` | 与 registry 对齐 |
| `seed_control_level` | `none | logged_only | session_repeatable | fully_reproducible` |
| `seed_policy` | `random_single | fixed_single | seed_sweep_4 | seed_sweep_8 | canonical_replay` |
| `operator_id` | 记录执行人或执行账号 |
| `collection_date` | 落到数据集的日期 |
| `request_timestamp_utc` | 发起请求时间 |
| `download_timestamp_utc` | 拿到首个文件时间 |
| `client_runtime` | SDK、diffusers、网页客户端版本摘要 |
| `execution_environment_id` | 本地工作站、GPU 机、容器或 API worker 标识 |
| `account_workspace_ref` | 使用的账号/工作区/本地环境标识，敏感信息可做脱敏映射 |
| `platform_job_id` | 平台给 job id 时填写；没有就 `null` |
| `raw_provider_response_ref` | 指向内部原始响应或下载证据文件；无法获得时 `null` |

#### D. prompt 与生成参数字段

| 字段 | 规则 |
|---|---|
| `prompt_family` | 只允许本文件冻结的 7 类 |
| `prompt_template_id` | prompt 模板 ID，不能为空 |
| `prompt_variant_id` | 模板变体 ID，不能为空 |
| `visual_domain` | `photographic_people | photographic_objects | photographic_scenes | graphic_illustration | text_heavy_composition` |
| `prompt_language` | `zh | en | mixed` |
| `prompt_text` | 完整保存，不做摘要 |
| `negative_prompt_text` | 无 negative prompt 时写 `null` |
| `prompt_constraint_strength` | `low | medium | high` |
| `text_rendering_expected` | 预期是否包含明确可读文本 |
| `seed` | 平台不暴露 seed 时写 `null` |
| `seed_index_in_group` | 在 sweep 中的位置；无 sweep 时写 `1` 或 `null`，推荐单输出写 `1` |
| `requested_aspect_ratio` | 用字符串保存，例如 `1:1` |
| `requested_resolution` | 请求分辨率 |
| `actual_resolution` | 实际拿到的分辨率 |
| `sampler_or_scheduler` | 不暴露时写 `null` |
| `sampling_steps` | 不暴露时写 `null` |
| `guidance_scale_or_equivalent` | 无此参数或不暴露时写 `null` |
| `style_strength_or_platform_equivalent` | 无此参数时写 `null` |
| `quality_mode` | 如 `standard | high | ultra | null` |
| `watermark_setting` | `on | off | unknown_or_not_exposed` |
| `safety_filter_mode` | `default | strict | off | unknown_or_not_exposed | null` |
| `output_format_requested` | 请求格式，不可省略 |
| `output_format_actual` | 实际格式，不可省略 |
| `mime_type` | 如 `image/png` |

#### E. 文件与哈希字段

| 字段 | 规则 |
|---|---|
| `file_name` | 必须与主图文件名完全一致 |
| `relative_asset_path` | 主图相对路径 |
| `relative_sidecar_path` | sidecar 相对路径 |
| `relative_preview_path` | preview 相对路径 |
| `file_size_bytes` | 主图字节数 |
| `width` | 实际宽度 |
| `height` | 实际高度 |
| `color_space` | 统一保存，如 `RGB` |
| `bit_depth` | 常见为 `8` |
| `has_alpha` | 是否带 alpha |
| `exif_present` | 是否有 EXIF |
| `embedded_metadata_present` | 是否有嵌入 metadata |
| `metadata_retention_note` | 对 metadata 的简述 |
| `parent_asset_hashes` | 对 root 样本固定写空数组 `[]`，不能写 `null` |
| `output_asset_hash` | 对文件字节流计算的 `sha256` |
| `decoded_pixel_hash` | 对解码后像素阵列计算的 `sha256` |
| `perceptual_hash` | 用于近重复筛查的内部哈希 |
| `file_hash_verified` | 文件哈希复算是否通过 |
| `pixel_hash_verified` | 像素哈希复算是否通过 |

#### F. provenance 标签与 QA 字段

| 字段 | 规则 |
|---|---|
| `label_status` | 对 AI root 固定为 `controlled_complete` |
| `initial_digital_event` | 固定为 `model_to_digital_ai_generation` |
| `last_acquisition_event` | 固定为 `none` |
| `chain_events` | root 固定写空数组 `[]` |
| `dense_masks.ai_origin_region` | 对纯 AI root 写 `null` |
| `dense_masks.ai_edited_region` | 对纯 AI root 写 `null` |
| `dense_masks.spliced_region` | 对纯 AI root 写 `null` |
| `qa_status` | `pass | fail | review` |
| `root_definition_check_pass` | 是否确认该文件真的是 first file |
| `direct_first_file_check_pass` | 是否确认未另存/未转码/未平台回传 |
| `prompt_record_complete` | prompt 与参数记录是否齐全 |
| `visual_qc_pass` | 是否通过人工看图 |
| `safety_release_pass` | 是否允许发布 |
| `duplicate_check_status` | `unique | near_duplicate_reviewed | rejected_duplicate` |
| `rejection_reason` | 通过样本写 `null`，拒绝样本必须写明原因 |

#### G. 权利与发布字段

| 字段 | 规则 |
|---|---|
| `rights_snapshot_ref` | 指向 terms / policy / license 快照 |
| `redistribution_status` | `public_release | internal_only | recipe_only` |
| `notes` | 补充说明；没有就 `null` |

### 6.4.5 哪些字段必须是空数组，哪些必须是 null

对 `model_to_digital_ai_generation` root，以下字段必须写成固定空值，不能随意混用：

| 字段 | 正确写法 | 不允许 |
|---|---|---|
| `parent_asset_hashes` | `[]` | `null` |
| `chain_events` | `[]` | `null` |
| `source_branches` | `null` | `[]` |
| `negative_prompt_text` | `null` when absent | `""` |
| `platform_job_id` | `null` when absent | `""` |
| `raw_provider_response_ref` | `null` when unavailable | `""` |
| `seed` | `null` when not exposed | `0` 冒充真实 seed |
| `dense_masks.ai_origin_region` | `null` | 空字符串 |
| `dense_masks.ai_edited_region` | `null` | 空字符串 |
| `dense_masks.spliced_region` | `null` | 空字符串 |
| `rejection_reason` | accepted 样本写 `null` | accepted 样本写伪原因 |
| `notes` | 无补充时写 `null` | 空字符串 |

### 6.4.6 AI root 的最小强制字段集合

如果后续要导出一个“瘦版公开清单”，以下字段仍然必须保留：

```text
schema_version
sample_id
root_source_ids
split
generator_id
provider_name
model_family
access_mode
prompt_family
visual_domain
seed_control_level
seed_policy
output_asset_hash
decoded_pixel_hash
width
height
output_format_actual
label_status
initial_digital_event
last_acquisition_event
chain_events
qa_status
rights_snapshot_ref
redistribution_status
```

### 6.4.7 内部字段与公开字段分层

为了后续 release 更稳，字段分成 3 层：

| 层级 | 字段示例 | 用途 |
|---|---|---|
| `public_manifest_fields` | `sample_id`, `split`, `generator_id`, `output_asset_hash`, provenance labels | 随公开清单发布 |
| `internal_audit_fields` | `operator_id`, `account_workspace_ref`, `raw_provider_response_ref`, `platform_job_id` | 只供内部审计 |
| `release_optional_fields` | `perceptual_hash`, `relative_preview_path`, `notes` | 可随发布策略决定是否公开 |

原则：

1. 能支撑 provenance 监督训练的字段尽量公开
2. 会泄露账号、平台、内部基础设施的字段不公开
3. 所有内部字段仍必须保存，不能因为“不公开”就不落盘

## 7. 输出格式与 root 口径

### 7.1 root 输出规则

第一次从模型/API/本地推理拿到的图像文件就是 root。

允许：

1. API 直接返回 JPEG
2. API 直接返回 PNG
3. API 直接返回 WebP
4. 本地推理 pipeline 直接写出 JPEG 或 PNG
5. 托管前端直接下载的首个图像文件

JPEG-first 口径：

1. 如果 generator/API 支持在生成请求中直接指定 JPEG，production 优先请求 JPEG。
2. 如果 generator 只能原生输出 PNG/WebP，原生输出文件仍然是 root，不强行转 JPEG 后冒充 root。
3. PNG/WebP root 后续转 JPEG 只能作为 child，记录 `digital_recompression` 或等价格式转换事件。

这里的规则与 born-digital export 完全一致：我们固定的是“首个可控 detector-facing 图像文件格式”，不是强迫所有内部或上游中间状态都变成 JPEG。

禁止：

1. 下载后再手工转格式，仍声称是 root
2. root 文件先经过 Photoshop/Preview/相册另存
3. root 文件先被平台回传后再拿回作 root

### 7.2 多候选输出规则

如果一次生成返回 4 宫格或多张候选：

1. 每个独立导出的候选图可以各自成为 root
2. 但必须记录它们来自同一次 generation request
3. 同一 request group 不跨 split

## 8. Split 后置规则

### 8.1 root 总量与后置 split

按照全局后置 split 规则，AI-generated roots 先进入 `pending_split_root_pool`，不在本文件内提前按 generator 绑定 train / validation / controlled_test。模型表只负责采集覆盖，不负责最终 split。

| 项目 | AI-generated roots | 说明 |
|---|---:|---|
| root 总量 | 69000 | 只统计 root，不统计任何派生图 |
| 8:1:1 train target | 55200 | root 集齐后统一后置分配 |
| 8:1:1 validation target | 6900 | root 集齐后统一后置分配 |
| 8:1:1 controlled_test target | 6900 | root 集齐后统一后置分配 |

### 8.1.1 model coverage 配额表

下面这张表是当前执行版的模型覆盖表。后续如果只微调模型版本或 provider 账号，不得改变这张表的 root 总量结构。`collection_bucket` 只表示采集覆盖，不等于最终 split。

| collection_bucket | 模型 | role_bucket | execution_status | root_quota | 说明 |
|---|---|---|---|---:|---|
| production_pool | R3GAN | `production_pool` | `mandatory` | 3000 | 唯一高占比 GAN anchor |
| production_pool | FLUX1-dev | `production_pool` | `mandatory` | 10000 | open-weight diffusion 主干 |
| production_pool | Stable Diffusion 3 | `production_pool` | `mandatory` | 10000 | 现代 diffusion 基线 |
| production_pool | Qwen-Image | `production_pool` | `mandatory` | 14000 | text-heavy / bilingual 强项 |
| production_pool | Z-Image | `production_pool` | `mandatory` | 14000 | 现代 photorealistic + bilingual 强项 |
| production_pool | Imagen 4 | `production_pool` | `mandatory` | 9000 | closed API 主来源 |
| production_pool | gpt-image-2 | `production_pool` | `mandatory` | 1200 | OpenAI 当前最新闭源 API |
| production_pool | Firefly Image5 | `production_pool` | `mandatory` | 1200 | Adobe 生态闭源 API |
| production_pool | Midjourney-V6 | `production_pool` | `mandatory` | 600 | Web-only 闭源工作流 |
| held_out_analysis_candidate | Z-Image-Turbo | `held_out_analysis_candidate` | `analysis_candidate` | 2500 | 新代 turbo open model，可用于后续 hold-out analysis |
| held_out_analysis_candidate | StyleGAN-XL | `held_out_analysis_candidate` | `analysis_candidate` | 2000 | GAN family analysis candidate |
| held_out_analysis_candidate | ProGAN | `held_out_analysis_candidate` | `optional_older_baseline` | 400 | 早期 GAN 对照 |
| held_out_analysis_candidate | SD-v1.4 | `held_out_analysis_candidate` | `optional_older_baseline` | 600 | 早期 diffusion 对照 |
| held_out_analysis_candidate | DALL-E 3 | `held_out_analysis_candidate` | `optional_older_baseline` | 500 | 旧代闭源 API 对照 |

校验：

```text
production_pool = 3000 + 10000 + 10000 + 14000 + 14000 + 9000 + 1200 + 1200 + 600 = 63000
held_out_analysis_candidate = 2500 + 2000 + 400 + 600 + 500 = 6000
total = 69000
```

### 8.1.2 production_pool 的 prompt family 配额表

production_pool 中的主力模型先把 `60000` 根图进一步分到 7 个 prompt family。这里冻结的是采集覆盖数量，不是最终 train split。

| 模型 | people_portrait | object_product | indoor_scene | outdoor_scene | night_lowlight | illustration_graphic | text_poster_card | 合计 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| R3GAN | 600 | 600 | 400 | 800 | 300 | 300 | 0 | 3000 |
| FLUX1-dev | 1800 | 1800 | 1400 | 1600 | 1000 | 1200 | 1200 | 10000 |
| Stable Diffusion 3 | 1600 | 1600 | 1400 | 1600 | 1000 | 1400 | 1400 | 10000 |
| Qwen-Image | 1800 | 1400 | 1200 | 1200 | 800 | 2800 | 4800 | 14000 |
| Z-Image | 2600 | 2200 | 1600 | 2200 | 1400 | 1400 | 2600 | 14000 |
| Imagen 4 | 1800 | 1600 | 1200 | 1400 | 700 | 1100 | 1200 | 9000 |
| 合计 | 10200 | 9200 | 7200 | 8800 | 5200 | 8200 | 11200 | 60000 |

执行解释：

1. `Qwen-Image` 和 `Z-Image` 承担更高的 `text_poster_card` 与 bilingual text 配额。
2. `R3GAN` 不承担 `text_poster_card`，避免用不合适模型硬凑文字渲染。
3. `night_lowlight` 不做过高配额，因为这类样本在真实相机链路里也会被大量覆盖。

### 8.1.2.1 production_pool 的 module 配额表

上表只冻结到 `prompt_family`。为了保证 prompt program 真正和 camera root 对齐，production_pool 的 `60000` 根图还要继续拆到 `camera_anchor_module`。这一步是强约束，不允许后面只在 family 内自由发挥。

| camera_anchor_module | 对应内容 | root_quota | 占 production_pool 比例 |
|---|---|---:|---:|
| `M01_indoor_workspace_home` | 室内桌面、书架、包装、木纹、低纹理室内面 | 12000 | 20.0% |
| `M02_outdoor_urban` | 街道、建筑、店招、道路、车辆、地面标线 | 9000 | 15.0% |
| `M03_outdoor_nature_sky` | 树叶、草地、天空、水面、HDR 背景 | 7000 | 11.7% |
| `M04_document_text_product` | 文档、票据、手写、多语言文字、商品包装 | 11000 | 18.3% |
| `M05_people_hands` | 人像、手部、半身、多人、纤维/发丝近景 | 9000 | 15.0% |
| `M06_screen_print_reflective` | 屏幕、打印、反光、透明物、金属塑料 | 7000 | 11.7% |
| `M07_lowlight_night_flash` | 夜景、低光静物、小点光源、闪光灯物体 | 5000 | 8.3% |
| 合计 | - | 60000 | 100% |

执行规则：

1. 每个 production model 都必须覆盖全部 7 个 module，但允许覆盖强弱不同。
2. `M01`、`M04`、`M05` 作为高频日常来源，合计占比固定高于 `M07`。
3. `M06` 不能被压得过低，否则后续 screenshot / screen / print / reflective 链路会缺自然上游。
4. `M07` 不追求和日景等量，但必须单独保留足够 quota，不能并回 `outdoor_scene` 或 `indoor_scene`。

### 8.1.2.2 module -> card 配额表

下面把 `60000` production roots 继续拆到 camera card。这里冻结的是跨模型汇总配额，不要求每个模型都逐卡平均，但最终总账必须接近该表。

| camera_anchor_module | card_id | card主题 | root_quota |
|---|---|---|---:|
| `M01_indoor_workspace_home` | `SC001` | 桌面混合物体 | 1200 |
| `M01_indoor_workspace_home` | `SC002` | 书架/书本 | 1200 |
| `M01_indoor_workspace_home` | `SC003` | 厨房/包装 | 1200 |
| `M01_indoor_workspace_home` | `SC004` | 办公桌 | 1200 |
| `M01_indoor_workspace_home` | `SC005` | 工具/电子零件 | 1100 |
| `M01_indoor_workspace_home` | `SC006` | 布料/沙发 | 900 |
| `M01_indoor_workspace_home` | `SC007` | 室内植物 | 1000 |
| `M01_indoor_workspace_home` | `SC008` | 走廊/门牌 | 900 |
| `M01_indoor_workspace_home` | `SC024` | 布料近景 | 900 |
| `M01_indoor_workspace_home` | `SC027` | 木纹/桌面 | 900 |
| `M01_indoor_workspace_home` | `SC029` | 白墙/纯色 | 500 |
| `M01_indoor_workspace_home` | `SC030` | 空白纸/桌面 | 500 |
| `M01_indoor_workspace_home` | `SC031` | 暗部阴影 | 500 |
| `M02_outdoor_urban` | `SC009` | 街道建筑 | 2200 |
| `M02_outdoor_urban` | `SC010` | 店铺招牌 | 1800 |
| `M02_outdoor_urban` | `SC012` | 车辆/道路 | 1800 |
| `M02_outdoor_urban` | `SC013` | 路牌/地面标线 | 1700 |
| `M02_outdoor_urban` | `SC025` | 砖墙/墙面纹理 | 1500 |
| `M03_outdoor_nature_sky` | `SC011` | 树叶/草地 | 2200 |
| `M03_outdoor_nature_sky` | `SC014` | 天空/云/低纹理 | 1300 |
| `M03_outdoor_nature_sky` | `SC015` | 高动态范围 | 1700 |
| `M03_outdoor_nature_sky` | `SC016` | 水面/玻璃反射 | 1800 |
| `M04_document_text_product` | `SC018` | A4 文档 | 1800 |
| `M04_document_text_product` | `SC019` | 彩色海报/杂志 | 1700 |
| `M04_document_text_product` | `SC020` | 菜单/票据样式 | 1800 |
| `M04_document_text_product` | `SC021` | 手写笔记 | 1500 |
| `M04_document_text_product` | `SC022` | 商品包装 | 2200 |
| `M04_document_text_product` | `SC023` | 多语言文字 | 2000 |
| `M05_people_hands` | `SC026` | 发丝/纤维 | 1200 |
| `M05_people_hands` | `SC032` | 授权正面人像 | 2000 |
| `M05_people_hands` | `SC033` | 授权侧面人像 | 1800 |
| `M05_people_hands` | `SC034` | 手部与物体 | 2200 |
| `M05_people_hands` | `SC035` | 授权多人/半身 | 1800 |
| `M06_screen_print_reflective` | `SC028` | 屏幕像素近景 | 800 |
| `M06_screen_print_reflective` | `SC036` | 手机屏幕显示 | 1300 |
| `M06_screen_print_reflective` | `SC037` | 笔记本/显示器 | 1200 |
| `M06_screen_print_reflective` | `SC038` | 普通纸打印图 | 1100 |
| `M06_screen_print_reflective` | `SC039` | 光面/照片纸打印图 | 1100 |
| `M06_screen_print_reflective` | `SC044` | 玻璃/透明物 | 800 |
| `M06_screen_print_reflective` | `SC045` | 金属/塑料反光 | 700 |
| `M07_lowlight_night_flash` | `SC017` | 夜间街景 | 1200 |
| `M07_lowlight_night_flash` | `SC040` | 室内低光静物 | 1200 |
| `M07_lowlight_night_flash` | `SC041` | 小点光源 | 1100 |
| `M07_lowlight_night_flash` | `SC042` | 夜景模式压力 | 900 |
| `M07_lowlight_night_flash` | `SC043` | 闪光灯物体 | 600 |
| 合计 | - | - | 60000 |

card 配额解释：

1. `SC009`、`SC011`、`SC022`、`SC032`、`SC034` 等高频现实主题占比更高。
2. `SC029-SC031` 这类低纹理/阴影卡保留但不做过高占比，避免 AI root 过多长成“测试图”。
3. `SC028`、`SC044`、`SC045` 保持一定量，用来覆盖 screen/reflective 视觉域，但不让它们主导分布。
4. `SC043` 闪光灯物体保留最小必要量，因为它在真实部署中相对少见。

### 8.1.2.3 card -> slot-like variant 分布规则

每个 `camera_anchor_card_id` 的 quota 还要继续拆到 `prompt_slot_variant`。这里不再为 45 张 card 各写一张表，而是冻结统一分布规则。

统一 slot-like 分布：

| prompt_slot_variant | 对齐 camera slot | 占单 card quota 比例 |
|---|---|---:|
| `PV_S01_base_view` | `S01` | 20% |
| `PV_S02_darker` | `S02` | 8% |
| `PV_S03_brighter` | `S03` | 8% |
| `PV_S04_ultrawide_like` | `S04` | 10% |
| `PV_S05_tele_like` | `S05` | 10% |
| `PV_S06_left_oblique` | `S06` | 10% |
| `PV_S07_right_oblique` | `S07` | 10% |
| `PV_S08_high_angle` | `S08` | 8% |
| `PV_S09_low_angle` | `S09` | 8% |
| `PV_S10_distance_shift` | `S10` | 8% |
| 合计 | - | 100% |

为什么这样分：

1. `PV_S01` 作为标准参考图，占比最高。
2. 曝光感变化 `PV_S02-S03` 保留但不做过高比例，避免 AI root 被“过暗/过亮风格”主导。
3. `PV_S04-S07` 这四个视角/镜头变化是最常见的真实拍照变化，因此给较高占比。
4. `PV_S08-S10` 保留稳定覆盖，但略低于标准与左右/镜头变化。

### 8.1.2.4 特殊 card 的 slot-like 例外规则

以下 card 允许在保持总 card quota 不变的前提下，对 slot-like 分布做有限偏移：

| card_id | 允许偏移 | 原因 |
|---|---|---|
| `SC014` 天空/云/低纹理 | 提高 `PV_S03_brighter` 到 12%，降低 `PV_S05_tele_like` 到 6% | 天空亮背景更常见，长焦感不是主变量 |
| `SC015` 高动态范围 | 提高 `PV_S02_darker` 到 12%，降低 `PV_S10_distance_shift` 到 4% | HDR / 逆光更依赖高光压制感 |
| `SC024` 布料近景 | 提高 `PV_S05_tele_like` 到 14%，降低 `PV_S04_ultrawide_like` 到 6% | 近景/细节更适合 tighter framing |
| `SC026` 发丝/纤维 | 提高 `PV_S05_tele_like` 到 14%，降低 `PV_S10_distance_shift` 到 4% | 微细主体更常以近距/ tighter framing 表达 |
| `SC028` 屏幕像素近景 | 提高 `PV_S05_tele_like` 到 14%，降低 `PV_S06-S07` 各到 8% | 局部像素近景不强调大角度侧视 |
| `SC036`, `SC037` 屏幕显示 | 提高 `PV_S02_darker` 到 12%，降低 `PV_S03_brighter` 到 4% | 屏幕高光压制比过曝感更现实 |
| `SC040-SC042` 低光/夜景 | 提高 `PV_S02_darker` 到 12%，降低 `PV_S03_brighter` 到 4% | 低光场景更常见压暗而非抬亮 |
| `SC043` 闪光灯物体 | 提高 `PV_S03_brighter` 到 12%，降低 `PV_S02_darker` 到 4% | 闪光感天然更接近亮部抬升 |

### 8.1.2.5 最通俗的数量关系

AI root 的数量关系固定为：

```text
总量 69000
= 63000 production_pool
+ 6000 held_out_analysis_candidate

其中 production_pool 先拆成
model quota
-> prompt family quota
-> camera_anchor_module quota
-> camera_anchor_card_id quota
-> prompt_slot_variant quota
```

对单张 card 来说，最直观的理解是：

```text
某张 card 的 root_quota
= 这张 card 在所有模型上的总配额
= base_view + darker + brighter + ultrawide_like + tele_like
  + left_oblique + right_oblique + high_angle + low_angle + distance_shift
```

也就是说，AI root 现在不是“随便写 prompt 再凑数”，而是明确按相机侧已经冻结的 `module -> card -> slot` 结构去构造。

### 8.1.3 additional production/analysis prompt family 配额表

#### additional production closed/web-only coverage

| 模型 | people_portrait | object_product | indoor_scene | outdoor_scene | night_lowlight | illustration_graphic | text_poster_card | 合计 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| gpt-image-2 | 200 | 200 | 150 | 150 | 100 | 150 | 250 | 1200 |
| Firefly Image5 | 220 | 220 | 150 | 150 | 80 | 180 | 200 | 1200 |
| Midjourney-V6 | 80 | 60 | 60 | 120 | 40 | 160 | 80 | 600 |
| 合计 | 500 | 480 | 360 | 420 | 220 | 490 | 530 | 3000 |

#### held_out_analysis_candidate

| 模型 | people_portrait | object_product | indoor_scene | outdoor_scene | night_lowlight | illustration_graphic | text_poster_card | 合计 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Z-Image-Turbo | 500 | 300 | 250 | 250 | 150 | 450 | 600 | 2500 |
| StyleGAN-XL | 400 | 400 | 300 | 450 | 150 | 300 | 0 | 2000 |
| ProGAN | 100 | 100 | 50 | 100 | 20 | 30 | 0 | 400 |
| SD-v1.4 | 80 | 80 | 70 | 100 | 50 | 110 | 110 | 600 |
| DALL-E 3 | 70 | 70 | 60 | 60 | 30 | 110 | 100 | 500 |
| 合计 | 1150 | 950 | 730 | 960 | 400 | 1000 | 810 | 6000 |

### 8.1.4 request math 与 seed policy 数学

这里把“每个模型到底要发多少次 request”冻结下来，避免后面只看到 root 数不清楚怎么生成。

#### L3 / open-local 模型

| 模型 | root_quota | seed_policy | outputs_per_prompt_group | 需要的 prompt_group 数 |
|---|---:|---|---:|---:|
| R3GAN | 3000 | `seed_sweep_8` | 8 | 375 |
| FLUX1-dev | 10000 | `seed_sweep_4` | 4 | 2500 |
| Stable Diffusion 3 | 10000 | `seed_sweep_4` | 4 | 2500 |
| Qwen-Image | 14000 | `seed_sweep_4` | 4 | 3500 |
| Z-Image | 14000 | `seed_sweep_4` | 4 | 3500 |
| Z-Image-Turbo | 2500 | `seed_sweep_4` | 4 | 625 |
| StyleGAN-XL | 2000 | `seed_sweep_8` | 8 | 250 |
| ProGAN | 400 | `seed_sweep_8` | 8 | 50 |
| SD-v1.4 | 600 | `seed_sweep_4` | 4 | 150 |

定义：

```text
root_quota = prompt_group_count × outputs_per_prompt_group
```

这里的 `prompt_group` 指：

1. 同一语义模板
2. 同一模型
3. 同一 aspect ratio
4. 同一 size bucket
5. 只改变 seed

#### closed/api 与 closed/web-only 模型

| 模型 | root_quota | 主 policy | 主 release request 数 | 备注 |
|---|---:|---|---:|---|
| Imagen 4 | 9000 | `fixed_single` | 9000 | 主 release pool 不把 replay 混进 quota |
| gpt-image-2 | 1200 | `random_single` | 1200 | 无 seed 控制，按单请求单输出 |
| Firefly Image5 | 1200 | `random_single` | 1200 | 无公开 seed 控制，按单请求单输出 |
| Midjourney-V6 | 600 | `fixed_single` | 600 | 记录 seed / job id，但按单输出记 root |
| DALL-E 3 | 500 | `random_single` | 500 | 仅 older baseline hold-out 使用 |

定义：

```text
root_quota = successful_downloaded_first_files
```

这里的 `successful_downloaded_first_files` 指：

1. 平台/API 第一次直接给出的文件
2. 下载后未另存、未平台回传、未截图
3. 通过 root QA 和 hash QA

### 8.1.5 audit buffer（不并入 69000 release root）

为了审计闭源/托管模型的漂移与版本稳定性，另开一组 `audit_only` 复跑样本。它们不并入当前 `69000` release root quota。

| 模型 | audit_policy | canonical_prompt_pairs | 额外输出数 |
|---|---|---:|---:|
| Imagen 4 | `canonical_replay` | 150 | 300 |
| gpt-image-2 | `canonical_replay` | 60 | 120 |
| Firefly Image5 | `canonical_replay` | 60 | 120 |
| Midjourney-V6 | `canonical_replay` | 30 | 60 |
| DALL-E 3 | `canonical_replay` | 30 | 60 |

这里的计算规则固定为：

```text
额外输出数 = canonical_prompt_pairs × 2
```

即同一 canonical prompt 在两个时间点各生成 1 次，用于漂移审计，而不是用于主 release 配额。

### 8.2 split 隔离规则

1. 同一 `generation_request_id` 的所有候选图不跨 split
2. 同一 prompt template family 的近似 prompt group 不跨 split
3. 同一 seed sweep group 不跨 split
4. split 只在所有 root 文件、generator registry、prompt records 和 QA 完成后统一生成。
5. 如需 generator hold-out，只能在 `8:1:1` split manifest 之外另写 `held_out_analysis_tag`，不能在本文件中提前把某个 generator 绑定为 controlled_test。

## 9. QA 规则

### 9.1 单样本 QA

每个样本必须检查：

| 检查项 | 验收条件 |
|---|---|
| generator registry 可解析 | 有 provider/model/version path |
| prompt record 完整 | prompt、seed、size、mode 齐全 |
| output file 存在 | 格式正确 |
| output hash 可复算 | 一致 |
| pixel hash 可复算 | 一致 |
| root 定义正确 | 没有中途另存或转码 |
| split 合法 | 无 leakage |
| safety/release 审查 | 可公开发布 |

### 9.2 数据集级 QA

| 检查项 | 验收条件 |
|---|---|
| model family coverage | 至少覆盖 4 个 family bucket |
| hosting coverage | 3 类 mandatory hosting 都有 |
| visual domain coverage | 5 类 mandatory visual domain 都有 |
| prompt coverage | 每个 prompt family 达到最低配额 |
| generator imbalance | 单一 family 不超过 35% |
| split leakage | 0 |
| duplicate outputs | 近重复受控，不允许 hash 重复泛滥 |

## 10. 与下游链路的衔接

AI-first root 在当前数量冻结版中只进入：

1. `digital_recompression`，当前数量表只冻结 JPEG q90/q75/q50。
2. `resize_or_crop`
3. `manual_local_retouch`
4. `local_ai_edit`
5. `splicing_or_compositing`
6. `global_ai_regeneration`

`platform_reencoding`、native screenshot 和 recapture 类链路另开文件冻结。

### 10.1 明确区分 AI root 与 AI edit

如果已有图像作为父样本，再交给模型做整体改写，则：

1. 顶层 `initial_digital_event` 继承父样本
2. 新增 `global_ai_regeneration` 事件
3. 不重标为 `model_to_digital_ai_generation`

## 11. 数量口径

本文件此刻已经冻结：

1. AI root 类型
2. 覆盖维度
3. root 总量
4. model coverage 配额
5. model -> prompt family 配额
6. open/local 的 seed-sweep request 数学
7. closed/api 与 web-only 的 single-request 数学
8. audit-only replay buffer

本文件仍然**没有**冻结的是：

1. downstream children 数量
2. 与 `digital file export`、`camera root` 合并后的统一总盘子回算
3. 成本侧预算表（API 成本、GPU 小时、人工 QA 工时）

Root 文件集齐后，本分支按全局 `8:1:1` 规则进入 controlled release root pool：

```text
total: 69000 AI-generated roots
train target: 55200
validation target: 6900
controlled test target: 6900
```

另外固定一组不进入 release pool 的 audit buffer：

```text
Imagen 4 replay audit: 300
gpt-image-2 replay audit: 120
Firefly Image5 replay audit: 120
Midjourney-V6 replay audit: 60
DALL-E 3 replay audit: 60
audit-only subtotal: 660
```

所以当前这份文档里的两个数字必须分开看：

```text
release root pool = 69000
audit-only extra roots = 660
execution total generated files = 69660
```

执行口径：

1. `69000` 是正式 root release 池。
2. `660` 是审计缓冲，不进入主训练/验证/测试 manifest。
3. downstream children 仍在下游文件里单独计算，不在这里混算。
