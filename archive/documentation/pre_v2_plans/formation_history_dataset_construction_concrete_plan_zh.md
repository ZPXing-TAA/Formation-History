# Formation History Dataset Construction Concrete Plan

版本：v0.4  
日期：2026-07-25  
状态：总口径、Part 3 `text_to_image` 模型/总量、Part 4 `i2i_global` 模型与首批采样设计已冻结；Part 3/4/5 多相机语义 reference 与 Part 4/5 最终量等待 Part 1；Part 4/5 精确 recipes 与 Part 5 editor admission 等 joint qualification pilot 后冻结  
适用项目：Formation History，作为 AIGC Detection / Provenance Chain 数据计划的研究子集

## 0. 文档权威性与继承关系

本文件是 Formation History 九类数据建设的 canonical concrete plan。它不替代上位 Provenance
Chain 的各类 concrete plan，而是在更小规模上继承并组合这些计划。

当前继承关系固定为：

```text
Provenance Chain concrete plans
  ├── concrete_camera_capture_plan_zh.md
  ├── ai_generated_concrete_plan_zh.md
  ├── digital_file_export_concrete_plan_zh.md
  ├── screenshot_native_root_plan_zh.md
  └── downstream provenance plans
          ↓ 继承来源、模型、工作流、registry、QA、rights 与 lineage 规则
Formation History Dataset Construction Concrete Plan
          ↓ 只缩放各 Part 的研究样本量，并增加形成历史标签与配对实验
Formation History benchmark manifests
```

发生冲突时按以下优先级处理：

1. 模型/设备/平台覆盖、版本注册、rights、采集操作和文件证据以上位 concrete plan 为准。
2. Formation History 可以降低数量，但不能静默删除模型家族、托管方式、held-out 角色或视觉域。
3. Formation History 的九类标签、`A/C/G/S/R` 真值、配对设计和仅 RGB 推理边界以本文件为准。
4. 任何模型或工作流删减都必须写独立 scope-change record；口头缩量不得解释为删除覆盖。

Formation History 对 `ai_generated_concrete_plan_zh.md` 的基础数量缩放是：

```text
每个 parent model-coverage row 的 accepted root quota = 300
```

另有一项已显式批准的 scope change：`Firefly Image5` 从 Formation History Part 3 移除；上位
Provenance Chain 计划及其模型表保持不变。本变更不是静默删减，记录为 `FH-SC-001`。

Part 3 的 Formation History 主语义配额轴改为 accepted Real camera pool 的经验语义分布。上位
`prompt_family`、camera module/card/slot 字段仍可保留为 crosswalk/审计信息，但不作为 Formation
History 的主采样配额。最终多相机 semantic reference 等 Part 1 纳入 RAISE、FiveK、FODB 与
VISION 后另行冻结。

## 1. 科学边界

### 1.1 输入与输出

正式模型在训练评测接口中只接收最终 RGB 图像。构造时保存的 source graph、源图、prompt、
mask、seed、生成器、相机、设备和 sidecar 只用于：

- 形成真值生成；
- QA 与可重放验证；
- lineage-safe split；
- shortcut 审计；
- 分层评估。

以下字段不得进入 detector 输入：

```text
source_graph
source_image_id
generator_id
camera_id
prompt
mask
seed
sidecar metadata
file path tokens carrying source identity
```

### 1.2 需要监督的变量

- `H`：图像级 formation-history 类别。
- `A_i`：区域/patch 的来源实例分配。
- `C_i`：相机后裔概率。
- `G_i`：生成器采样或重采样概率。
- `S_i`：有意语义干预概率。
- `R_ij`：区域/patch 之间的同源关系。
- `U`：不确定、兼容或不可辨识历史状态。

### 1.3 不允许退化成的问题

- 只做 real/AI 二分类；
- 只做局部篡改定位；
- 读取 EXIF、文件名、平台目录或 sidecar 猜标签；
- 把 matched semantic subset 的构造性 0.5 probe 当成泛化证据；
- 把五模型 RAISE 开发池称为完整 AI-generator coverage。

## 2. 九类 Formation History

| Part | `history_label` | 形成定义 | 当前 concrete 状态 |
|---:|---|---|---|
| 1 | `real` | 相机形成的真实照片 | 待在本文件中细化 |
| 2 | `real_splice` | 两个或更多独立真实照片来源的合成 | 待细化 |
| 3 | `text_to_image` | 无父图像的文本/噪声到整图生成 | **模型/数量已冻结** |
| 4 | `i2i_global` | 源图条件下整图重采样，无意图语义变化 | **模型/首批采样设计已冻结；最终量待 Part 1；recipe 待 pilot** |
| 5 | `i2i_global_local_semantic` | 整图重采样，同时有局部语义干预 | **操作/标签/双池结构已冻结；模型准入、数量与 recipe 待定** |
| 6 | `inpaint_pixel_local` | mask 外源像素保留、mask 内生成 | 待细化 |
| 7 | `real_background_ai_insert` | 真实背景加独立 AI 前景来源 | 待细化 |
| 8 | `ai_background_real_insert` | AI 背景加独立真实前景来源 | 待细化 |
| 9 | `multi_source_composite` | 至少三个独立真实/生成来源组成的 DAG | 待细化 |

JPEG、resize、crop、blur、noise、screenshot、平台转码、打印/屏摄不是额外 history 类别；它们是
与九类正交的 nuisance 或 downstream acquisition factors。

## 3. 全局数据对象

### 3.1 数据层级

每个 Part 都同时维护以下视图：

| 数据对象 | 用途 |
|---|---|
| `source_preserving_master` | 保存原始或模型首个直接输出，不覆盖、不反复转码 |
| `construction_candidate_pool` | 完成结构验证、尚待 QA 的候选 |
| `accepted_full_pool` | 通过该 Part 硬验收的完整数据 |
| `controlled_iid_manifest` | lineage-safe 的域内开发划分 |
| `external_holdout_manifest` | 相机、生成器、编辑器、平台或操作完全留出 |
| `diagnostic_subset` | 配对、语义匹配、难例或消融；不得冒充完整训练池 |
| `detector_view` | 从 master 确定性导出的统一模型输入视图 |

### 3.2 单样本最小文件

每个最终样本至少保存：

1. source-preserving master image；
2. detector-facing image；
3. sample sidecar；
4. source graph；
5. 适用时的 source/mask/attribution labels；
6. hash、transform、QA、rights 和 registry snapshot；
7. 内部 preview 与执行日志。

### 3.3 必需身份字段

```text
sample_id
history_label
root_source_ids
source_graph_id
lineage_group_id
operation_ids
generator_editor_registry_refs
camera_device_registry_refs
split_assignment_version
rights_snapshot_ref
qa_status
```

### 3.4 Dense labels

所有含父图像、局部编辑或合成的 Part 必须在 source-preserving 坐标系保存：

- `source_instance_map`；
- `camera_descendant_map`；
- `generator_resampled_map`；
- `semantic_intervention_map`；
- `blend_boundary_map`；
- `uncertainty_or_ignore_map`。

detector view 执行 crop/resize/flip 时，dense labels 必须由同一个结构化 transform 同步变换。

## 4. Split 与泄漏控制

### 4.1 Split 类型

- `controlled_iid/train`
- `controlled_iid/validation`
- `controlled_iid/test`
- `generator_holdout`
- `camera_dataset_holdout`
- `editor_holdout`
- `operation_holdout`
- `postprocess_holdout`
- `compound_ood`

### 4.2 不可拆分 group

以下任意关系成立的样本必须先合并为 split group：

- 同一 root/source image；
- 同一 prompt/content anchor 的 seed sweep；
- 同一生成或编辑请求组；
- 同一父图像的所有 downstream children；
- 精确 decoded-pixel duplicate；
- 经人工确认的近重复；
- 同一复合 source graph 的重放变体。

### 4.3 Hold-out 原则

以下是未来执行 split 时的原则。本阶段只保存候选 role 与不可拆分 group，不据此分配样本：

1. `production_pool` 可进入 controlled IID 的 train/validation/test。
2. `held_out_analysis_candidate` 不进入主训练；只进入 generator/editor holdout。
3. 不得先把 held-out 样本混入训练，再用另一个 seed 声称是 generator holdout。
4. 外部测试必须冻结完整 generator family、editor family、camera dataset 或 operation family。

## 5. 通用 Shortcut 与 QA Gate

### 5.1 硬错误

- 坏图或缺图；
- manifest/file mismatch；
- 未登记来源或操作；
- 目标冲突的精确重复；
- lineage/group 跨 split；
- label-specific 路径、格式、尺寸、metadata 或固定后处理；
- dense label 与图像 transform 不一致；
- rights 状态不允许当前用途。

### 5.2 诊断信号

- semantic-only probe；
- low-complexity color/gradient probe；
- Qwen/SigLIP/DINO embedding probe；
- camera/generator classifier；
- compression、resize、frequency 和 residual probe；
- source-nearest-neighbor 与 memorization probe。

诊断值高时必须拆解原因、做干预或加入 holdout，但不能在没有因果诊断的情况下自动删除大量数据。

### 5.3 人工 QA

每个 `Part × generator/editor/device × major semantic stratum` 至少审核：

```text
max(20, min(200, 5% of stratum))
```

任何小于 20 张的 stratum 全量审核。API/Web-only 模型需额外检查 watermark、平台 UI 截图、下载
降质和版本漂移；人物、手、文字和几何关系按单独 QA 字段记录。

## 6. 数量冻结总表

当前只冻结 Part 3 的精确总量。Part 4 的 `300/editor` 是首批 accepted tranche 与当前下限，不是最终
上限；Part 4/5 最终量在 Part 1 多相机 Real pool 与可编辑语义 strata 冻结后计算。未冻结不等于数量为零。

| Part | Accepted target | 状态 |
|---:|---:|---|
| 1 `real` | TBD；不因其他类较少而删除有效 Real | 待冻结 |
| 2 `real_splice` | TBD | 待冻结 |
| 3 `text_to_image` | **3,900** | 模型/总量已冻结；语义 reference 待 Part 1 |
| 4 `i2i_global` | **initial 1,200；final TBD_after_Part1** | 4 editors × 首批 300 accepted；可扩容；recipe 待 pilot |
| 5 `i2i_global_local_semantic` | **TBD_after_Part1** | 四操作与 paired-core/broad-pool 已冻结；editor admission 待 pilot |
| 6 `inpaint_pixel_local` | TBD | 待冻结 |
| 7 `real_background_ai_insert` | TBD | 待冻结 |
| 8 `ai_background_real_insert` | TBD | 待冻结 |
| 9 `multi_source_composite` | TBD | 待冻结 |

## 7. Part 3：`text_to_image`

### 7.1 定义

Part 3 只包含生成模型直接产生第一张数字图像的样本：

```text
parent image = none
initial_digital_event = model_to_digital_ai_generation
G(x) = 1 over the full image
C(x) = 0 over the full image
S(x) = undefined or 0 unless a separate semantic-intent label is used
```

img2img、reference image、inpainting、outpainting、局部替换和 AI edit 不属于 Part 3。

### 7.2 模型覆盖继承

计数单位是 `ai_generated_concrete_plan_zh.md` 的 model-coverage row。每行 accepted quota 为 300。

#### Parent `production_pool` 覆盖行

| Parent model row | Access | Formation History quota | 角色 |
|---|---|---:|---|
| R3GAN | open/local | 300 | production mandatory，GAN anchor |
| FLUX1-dev | open/local | 300 | production mandatory |
| Stable Diffusion 3 | open/local | 300 | production mandatory；SD3.5 Medium 150 + Large 150 |
| Qwen-Image | open/local | 300 | production mandatory |
| Z-Image | open/local | 300 | production mandatory |
| Imagen 4 | closed/API | 300 | production mandatory |
| gpt-image-2 | closed/API | 300 | production mandatory |
| Midjourney-V6 | closed/Web-only | 300 | production mandatory |
| **Parent production-role subtotal** | - | **2,400** | 继承的未来评测角色；当前仍统一采集 |

#### Parent `held_out_analysis_candidate` 覆盖行

| Parent model row | Access | Formation History quota | 角色 |
|---|---|---:|---|
| Z-Image-Turbo | open/local | 300 | held-out analysis candidate |
| StyleGAN-XL | open/local | 300 | held-out GAN family |
| ProGAN | open/local | 300 | optional older GAN baseline |
| SD-v1.4 | open/local | 300 | optional older diffusion baseline |
| DALL-E 3 | closed/API | 300 | optional older closed baseline |
| **Parent held-out-role subtotal** | - | **1,500** | 继承的未来评测候选角色；当前仍统一采集 |

```text
Part 3 total = 8 production rows × 300 + 5 held-out rows × 300 = 3,900
```

这里的 `production` / `held-out` 是从上位模型覆盖表继承的未来评测元数据，不是当前采集阶段已经
执行的 split。13 行均为冻结 3,900 配额的 mandatory collection rows；包括上位表中标为
`analysis_candidate` 或 `optional_older_baseline` 的行，现阶段也不得因该角色名称而省略采集。

SD3 的 300 按 parent family quota 计数。Medium 与 Large 是该 row 的执行 checkpoint，不是额外新增
model-coverage row；当前冻结为 150/150。若以后决定每个 checkpoint 各 300，必须作为显式数量变更，
Part 3 总量将变为 4,200，不能静默发生。

### 7.3 Real-camera 经验语义配额

Formation History 的正式语义配额不再由 parent plan 的模型特长型 prompt-family 比例主导。最终
reference 等 Part 1 纳入 RAISE、FiveK、FODB 与 VISION，并完成 Real QA/去重后冻结，至少记录：

```text
semantic_reference_manifest_id
semantic_reference_manifest_sha256
included_camera_datasets_and_versions
accepted_real_count
embedding_or_taxonomy_version
semantic_strata_and_weights
rare_stratum_minimums
```

每个可控生成器的 300 accepted roots 按同一 Real 经验分布使用 largest-remainder 缩放；accepted
成图必须重新做语义分布回验，不能只验请求表。无法覆盖完整 Real 语义支持的 GAN/checkpoint 必须
记录 structural-N/A cells，并建立 support-matched Real diagnostic subset，不能伪造 prompt 覆盖。

以下 parent prompt-family 表只保留为 legacy crosswalk/audit baseline，不是 Formation History 的
正式数量门槛：

| Model | people | object | indoor | outdoor | night | illustration | text/card | Total |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| R3GAN | 60 | 60 | 40 | 80 | 30 | 30 | 0 | 300 |
| FLUX1-dev | 54 | 54 | 42 | 48 | 30 | 36 | 36 | 300 |
| Stable Diffusion 3 | 48 | 48 | 42 | 48 | 30 | 42 | 42 | 300 |
| Qwen-Image | 38 | 30 | 26 | 26 | 17 | 60 | 103 | 300 |
| Z-Image | 56 | 47 | 34 | 47 | 30 | 30 | 56 | 300 |
| Imagen 4 | 60 | 53 | 40 | 47 | 23 | 37 | 40 | 300 |
| gpt-image-2 | 50 | 50 | 38 | 38 | 25 | 37 | 62 | 300 |
| Midjourney-V6 | 40 | 30 | 30 | 60 | 20 | 80 | 40 | 300 |
| Z-Image-Turbo | 60 | 36 | 30 | 30 | 18 | 54 | 72 | 300 |
| StyleGAN-XL | 60 | 60 | 45 | 68 | 22 | 45 | 0 | 300 |
| ProGAN | 75 | 75 | 38 | 75 | 15 | 22 | 0 | 300 |
| SD-v1.4 | 40 | 40 | 35 | 50 | 25 | 55 | 55 | 300 |
| DALL-E 3 | 42 | 42 | 36 | 36 | 18 | 66 | 60 | 300 |
| **Legacy crosswalk total** | **683** | **625** | **476** | **653** | **303** | **594** | **566** | **3,900** |

`people/object/...` 是表头缩写。机器字段可继续保存 parent plan 的七个完整 `prompt_family` 名称，
但正式配额与验收以冻结后的多相机 Real semantic strata 为准。

### 7.4 Module、card 与 slot 的审计角色

这些字段不删除，但不作为 Formation History 主配额轴：

1. `camera_anchor_module`、`camera_anchor_card_id` 和 `prompt_slot_variant` 可作为来源 crosswalk；
2. 不要求单模型或跨模型填满 `45 cards × 10 slots`；
3. 不以 card/slot 缺失否定已经通过 Real 经验分布回验的语义覆盖；
4. 同一 Real semantic anchor 的模型/seed 变体仍属于同一 lineage group；
5. module/card/slot 只用于覆盖诊断、shortcut 分析和与上位计划对照。

### 7.5 Seed 与 request 数学

- `seed_sweep_4`：75 个 prompt groups × 4 outputs = 300 accepted candidates。
- `seed_sweep_8`：生成 38 groups × 8 = 304 candidates，按冻结规则保留 300 accepted roots；4 张只作
  retry/audit buffer，不能跨 strata 任意挑最好看的图。
- `fixed_single` / `random_single`：300 个成功下载的首文件 = 300 roots。
- `canonical_replay` 是额外 audit-only 输出，不计入 3,900。
- 请求失败必须在同一 `model × frozen_real_semantic_stratum` cell 内重试。

### 7.6 现有 RAISE 五模型池的角色

现有 RAISE-guided v1/v2 数据覆盖：

```text
FLUX1-dev
Qwen-Image
Z-Image
SD3.5 Medium
SD3.5 Large
```

它是 Part 3 的 photographic development pool，不是完整 Part 3。原因有三：

1. 缺少 Formation History active roster 中的 R3GAN、Imagen 4、gpt-image-2、Midjourney-V6；
2. 缺少五个 held-out model rows；
3. RAISE run 只对齐单一 RAISE Real reference，尚未对齐等待 Part 1 冻结的多相机 Real reference，
   也没有完成 hosting-mode strata。

现有数据不得直接按“每模型已有 300”全额抵扣。必须先运行 coverage reconciliation：

```text
existing accepted samples
  → model/version/rights/QA validation
  → re-embed/relabel accepted outputs into frozen Real semantic strata
  → fill matching frozen cells
  → unmatched or over-quota samples remain development/audit pool
  → generate only the remaining deficits
```

SD3.5 Medium/Large 当前各有约 300 张时，正式 family quota 只接收 150/150；额外样本不删除，保留为
development pool、QA replacement buffer 或另行批准的扩展实验。因而现有 1,500 张即使全部通过，
理论最大抵扣仍为 1,200，剩余至少 2,700。

### 7.7 Part 3 Split

- 按当前导师口径，本阶段不冻结或执行 train/validation/test/generator-holdout 分配。
- 13 个 active model rows 均进入 `accepted_full_pool_pending_split`；parent role 只保留为
  `future_evaluation_role_hint`。
- 采集时仍须冻结 `lineage_group_id`、`prompt_group_id`、request group、model revision 与 decoded-pixel
  duplicate group，保证未来可以安全划分。
- 后续如恢复 generator holdout，必须另行冻结 split policy 与 manifest，不能由当前 role 字段自动派生。
- SD3 Medium/Large 可保留 checkpoint-transfer 元数据，但二者仍属于同一 parent family row。

### 7.8 Part 3 验收

硬验收：

- 13/13 Formation History active model rows 有冻结 registry/version/rights record；
- 每 row 300 accepted roots；
- parent production-role subtotal 2,400、parent held-out-role subtotal 1,500、总计 3,900；13 行均已采集；
- 多相机 Real semantic reference 已版本化冻结，accepted-output 分布回验通过；
- legacy prompt family 与 module/card/slot crosswalk 可审计，但不作为硬配额；
- 文件、sidecar、response、hash、preview 和 manifest 完整；
- decoded-pixel duplicate、目标冲突为 0，未来 split 所需的 lineage/prompt/request grouping 完整；
- detector view 的格式、尺寸和后处理不与 model/history label 共线；
- required human QA 完成；
- split 状态为 `pending_split`，本阶段没有提前把 parent role 执行为训练/留出划分。

诊断报告：

- model/family/hosting-mode 分层检测结果；
- semantic-only 与 low-complexity probes；
- future known-generator IID 与 unseen-generator evaluation readiness；
- photographic、illustration、text/card 分层；
- API/Web model 的版本漂移与 watermark 情况；
- memorization/nearest-neighbor 与 prompt leakage 检查。

### 7.9 Part 3 当前状态

| 项目 | 状态 |
|---|---|
| Parent model coverage | 上位计划 14 rows 保持不变；Formation History 以 `FH-SC-001` 显式移除 Firefly，active 13 rows |
| Formation quota | 13 × 300 = 3,900 已冻结 |
| Machine-readable quota | 已建立 |
| RAISE photographic development pool | 五个本地 production checkpoints 已有数据，待 reconciliation |
| Missing production coverage | R3GAN、Imagen 4、gpt-image-2、Midjourney-V6 |
| Missing inherited held-out-role coverage | Z-Image-Turbo、StyleGAN-XL、ProGAN、SD-v1.4、DALL-E 3 的正式 FH quota；当前仍为 mandatory collection |
| Multi-camera Real semantic reference | 等 Part 1 纳入 RAISE、FiveK、FODB、VISION 后冻结 |
| Accepted-output semantic coverage | 未完成 |
| Split / generator holdout | 本阶段 deferred；parent role 仅作未来评测元数据 |
| Part 3 final acceptance | 未完成 |

## 8. Part 1：`real`（待逐项完善）

本节下一步需冻结：公开/自采相机数据源、相机/数据集 holdout、master/detector views、真实后处理边界、
数量、rights、QA 与与其他 Part 共用的 parent-source sampling 规则。

当前 RAISE 7,844 张去重图只代表一个 Nikon/RAISE 真实域，不等于完整 Real coverage。

## 9. Part 2：`real_splice`（待逐项完善）

需冻结：双真实源抽样、前景/背景相机组合、mask、transform、blend/harmonization、边界难度、数量、
source graph 和 paired controls。

## 10. Part 4：`i2i_global`

状态：四个 editor、每 editor 首批 300 accepted、共享 anchor 设计和标签口径已冻结；当前 qualification
planning scope 已绑定 RAISE + FiveK 的 K=64 语义清单，FODB/VISION 不进入本轮 Part 4；最终 accepted
数量等待后续 Real pool 决策，精确 editor recipes 等 joint Part 4/5 qualification pilot 后冻结；当前未启动生成。

### 10.1 定义与标签

Part 4 使用 Part 1 accepted Real camera 图像作为父图，对整幅图进行生成式重建，但不意图改变人物
身份、对象类别与数量、可读文字、动作、空间关系、昼夜/天气或场景语义。

通过 Part 4 admission gate 的正式样本按当前 MVP dense-label policy 记录：

```text
C(x) = observed 0 over the full image
G(x) = observed 1 over the full image
S(x) = observed 0 over the full image, only after content-preservation QA
B(x) = observed 0 over the full image
```

`G=1` 是由冻结的 `global_ai_regeneration` recipe 派生的 process label，不表示所有 editor 的内部逐像素
机制都可以直接观察。三个本地 runner 记录 `g_evidence_tier=open_runner_trace`；GPT-image-2 edit 记录
`g_evidence_tier=opaque_api_operational`。GPT-image-2 是正常 mandatory collection editor，不降为
analysis-only，也不另建 history 类别。

### 10.2 Editor 覆盖与数量

| Editor | Access | Initial accepted tranche | Final target | Recipe 状态 |
|---|---|---:|---|---|
| SDXL img2img | open/local | 300 | TBD_after_Part1 | qualification pilot 后冻结 |
| FLUX.1 Kontext-dev | open/local gated | 300 | TBD_after_Part1 | qualification pilot 后冻结 |
| Qwen-Image-Edit-2511 | open/local | 300 | TBD_after_Part1 | qualification pilot 后冻结 |
| GPT-image-2 edit | closed/API | 300 | TBD_after_Part1 | qualification pilot 后冻结 |
| **Total** | - | **initial 1,200** | **TBD_after_Part1** | 每 editor 一套 canonical recipe |

四个 editor 均为本阶段 mandatory collection editors。现阶段不设置 editor production/held-out 或
train/validation/test 角色，统一写入 `pending_split` collection pool。

### 10.3 Primary shared anchors 与补位

当前 qualification 与首批 planning 只使用已完成语义收口的 RAISE + FiveK scope：12,822 个 lineage-level
units、K=64、冻结 assignments SHA256
`deac4077f464ea7aace51cab5857d1f58397b7a9b47b8b5b7fae33d6d78d10c2`。FODB 与 VISION 不进入当前
planner；未来是否扩展 Real 数据集另行决策，不能静默混入现有 manifests。

在当前 scope 内预注册 300 个 lineage 互不重叠的 initial primary Real anchors。四个 editor 对完全相同的
300 个 initial primary anchors 各执行一次标准 workflow：

```text
300 shared primary anchors × 4 editors = 1,200 primary cells
```

这里的 `300 shared` 表示首批 300 个预注册共同尝试的 source blocks，而不是最终数量上限，也不要求
四个 editor 最终在同一批 300 张上全部通过 QA。否则会只保留“四模型都容易编辑”的图片并引入
complete-case selection bias。

anchors 必须：

1. 来自 hash-gated RAISE + FiveK finalized proxy/source manifests，并按 `dataset × K64` 的 lineage-level
   经验分布分层抽样；
2. root lineage 互不重叠，且 primary manifest 与 hash 在生产前冻结；
3. 通过隐私、衍生修改、本地处理和预期发布层级审查；
4. 用于 GPT-image-2 时，另须通过第三方 API 上传权限审查。

默认同时预注册 300 个 mirrored reserve anchors；每个
`upstream frozen split × dataset × K64` 的 reserve 整数 quota 与 primary 一致，从而保证补位仍在同一
lineage-isolation stratum。primary cell 技术失败可在参数不变的前提下
按冻结上限重试；语义漂移、疑似 passthrough 或超过重试上限时，按同一 `dataset × semantic stratum`
取该 editor 的下一个 reserve。首个通过预定 QA 的 attempt 入 quota，禁止从多个成功结果中挑最好看的。
所有 attempts、失败原因与补位关系均保留。

首批同时维护三本账：

- `initial_shared_primary_panel`：全部 1,200 个 primary cells 及其所有 attempts、成功与失败；
- `initial_quota_completion_pool`：每 editor 补足到 300 accepted 的首批正式池，总计 1,200；
- `shared_complete_case_panel`：四个 editor 自然共同通过的 primary 交集，不强求为 300。

FiveK 的 lineage unit 是 `fivek:aXXXX`。同一 root 的 DNG 与 A-E TIFF 版本继承同一 lineage；当前生成源只
绑定 finalized source manifest 中预注册的 generation representative，任何版本都不得另算独立 anchor。

后续 Real pool 决策冻结后，按 `camera dataset × semantic stratum × operation eligibility` 审计首批覆盖缺口，再预注册
扩展 anchors；不得按 Real pool 原始总张数机械同比放大。Part 4 最终样本是首批、覆盖扩展和 Part 5
`paired_core` 所需 control cells 的去重并集：已存在且精确满足配对合同的 Part 4 样本直接复用并只计数
一次，不为凑 pair 重复生成相同 control。

### 10.4 Qualification pilot 与 canonical recipes

正式生成前，使用 12–20 个与 primary/reserve anchors 完全不相交的授权测试 roots，完成一次 joint
Part 4/5 qualification pilot。pilot 不抵扣正式 quota，用同一测试集合验证 access、rights、全画布
workflow、Part 4 内容保持、Part 5 四类操作可控性、成本/时延/失败率，并为每个通过相应 gate 的 editor
选择唯一的 canonical base recipe。Part 4 与 Part 5 不再各自重复做一套 access/rights pilot。

正式主池不设置跨 editor 的轻/中/重配额，也不做 production preset sweep。SDXL 的原生 strength 或
其他 workflow 的多配置研究，若后续需要，单列为 diagnostic；`observed_effect_score` 只作连续诊断值，
不得作为事后挑图或 quota 轴。

conditioning policy 必须同时冻结：每个 anchor 建一个经核验的 semantic constraint packet；允许各
editor 使用固定 adapter template，但禁止逐图人工自由改写。caption、instruction、negative prompt、
模板版本和 hash 均进入 registry。

当前 v1 planner 默认选择 16 个 pilot roots，并输出 `16 × 4 = 64` 条 dry-run task contracts。pilot 在
dataset 间等额、在 K=64 内尽量分散；primary/reserve 按唯一 lineage 的
`upstream frozen split × dataset × K64` 分布分配，不能
按 FiveK 的多个派生版本重复计权。所有 dry-run tasks 都是 `collection + pending_split + quota_credit=0`，
在 rights、runtime snapshot、conditioning packet 人工核验与 recipe freeze 通过前不得执行。

### 10.5 Admission gate 与 QA

每个正式输出必须通过 source/output paired review。身份、对象类别或数量、文字、动作、空间关系、
昼夜/天气或场景语义发生变化时，不进入 Part 4 strict quota；失败样本保留在 diagnostic ledger，不能
事后改称 Part 5。

- 100% 执行 decode、hash、geometry、manifest、registry 和 request/response 完整性检查；
- 100% accepted candidates 进行一次人工配对审核；
- 全部 borderline 样本加第二人复核，并随机双审 10% accepted 样本；若分歧率超过 pilot 冻结阈值，
  再扩大双审；
- 自动 QA 仅保留一个感知变化指标和一个全局语义指标；OCR、face identity、object count 与 relation
  checks 只对适用的 source strata 运行；
- 最终 accepted-output 语义分布相对 Part 1 reference 回验，同时报告 first-pass failure、retry 后
  acceptance 与各 editor 的失败原因。

GPT-image-2 的 admission 还必须满足：不提供 mask/局部 ROI；API 返回独立完整 raster；客户端无 source
overlay、局部回填或 passthrough；输出具有非平凡全画布重建证据；model slug、请求参数、request ID、
采集时间窗与响应记录可审计。若该 gate 未通过，输出仍保留在 collection/analysis ledger，但不得进入
strict `i2i_global` manifest。

### 10.6 Registry、rights、split 与 Part 5 接口

任何 pilot 或正式生成前，必须冻结：model/checkpoint/API model ID、pipeline/runtime revision、runner、
canonical recipe、conditioning packet/template、输入源修改与云端上传权限、模型/API 条款和预期发布
层级。生成后补齐 request ID、时间、输入输出 hash、运行日志、QA 与最终 release tier。

当前 OpenAI 官方 Image API 文档公开使用 `gpt-image-2` 作为 edit model ID，并说明 edit endpoint 为
`/v1/images/edits`、该模型的 image input 固定 high fidelity；本计划不写入未经官方公开确认的日期型
snapshot 名称。每个采集窗口保存实际返回/记录的 model slug 与 API/terms snapshot。

现阶段只保存未来安全划分和 Part 5 配对所需字段：`anchor_id`、`root_source_id`、`lineage_group_id`、
`editor_id/revision`、`recipe_id/hash`、`conditioning_packet_id/hash`、`attempt_index`、`request_id`、seed
或 seed-control level、input/output hashes、QA/failure status、rights ref、replacement link、
`part5_pair_eligibility_key`。`paired_group_id` 只在某个 Part 4 样本实际进入 Part 5 `paired_core` 时赋值，
不能仅因“未来可能配对”提前创建空 pair。当前不承诺全量 pairing，也不把随机性未锁定的 matched
sibling 宣称为严格像素反事实。

上游 RAISE/FiveK 已冻结的 `train/validation/test` group split 继续保存在每个 anchor 的
`upstream_lineage_binding.frozen_split` 中，只承担 lineage isolation 审计；本阶段 Part 4 collection record
本身仍写 `split.name=pending_split`，不提前决定后续训练/评测角色。

### 10.7 当前实现产物

Part 4 使用独立的 `code/i2i_global_workflow/`，不复用 `code/local_editing_workflow/` 的 mask、crop-edit-paste
或旧 provenance contract。当前实现包括：

- hash-gated assignments/source-manifest join 与 deterministic lineage-level selector；
- pilot、primary、mirrored reserve manifests 和内部 overlap/count audit；
- 四 editor registry、固定 qualification recipe binding、seed capability 与 rights gates；
- conditioning packet、qualification task、attempt ledger、paired QA 和 admission audit schemas；
- 只生成 dry-run pilot tasks 的 CLI；没有 editor runner，也没有 API 调用路径。

## 11. Part 5：`i2i_global_local_semantic`

状态：四类原子操作、单次全画布 workflow、dense labels 与 `paired_core + broad_part5_pool` 已冻结；
最终数量、语义 reference、attribute 白名单、editor admission 与精确 recipes 待 Part 1/joint pilot/下一步
批准。split/editor-holdout 继续后置，当前未启动生成。

### 11.1 构造边界与标签

Part 5 从 accepted Part 1 Real source 直接出发，在一次全画布 generative edit call 中同时执行基础内容
保持约束与一个原子语义 clause：

```text
Part 4: Real source -> one global edit call with preservation instruction
Part 5: same eligible Real source -> one global edit call with preservation instruction
                                      + one atomic semantic clause
```

Part 5 不能以 Part 4 output 为中间输入，不能使用 mask/inpainting、crop-edit-paste、source-background
restoration 或第二次全局生成；否则形成机制不再是本 Part。accepted 样本记录：

```text
C(x) = observed 0 over the full image
G(x) = observed 1 over the full image
S(x) = observed 1 only on the human-verified semantic-change support
B(x) = derived fixed-radius band around accepted S
```

`G=1` 仍是 registered global-regeneration workflow 派生的 process label；closed API 使用 opaque evidence
tier，不虚构其内部执行图。

### 11.2 四类原子操作

| Operation | 原子约束 | `target_roi` 与 accepted `S` |
|---|---|---|
| `entity_add` | 在预注册位置增加一个实体 | pre-edit 保存 planned placement ROI；`S` 覆盖新增实体及必要的局部语义效应 |
| `entity_remove` | 删除一个已存在实体 | pre-edit ROI 覆盖源实体；`S` 至少覆盖原 footprint 与语义性填充区 |
| `entity_replace` | 一个实体替换为另一个实体 | `S` 为旧/新实体语义 support 的并集 |
| `attribute_modify` | 同一实体只改变一个白名单属性 | 实体类别、身份、数量、位置保持；白名单待下一步批准 |

每个 strict sample 只分配一个 operation、一个 target semantic unit 和一个有界局部 target envelope。
pre-edit `target_roi` 与 post-edit 人工核验 `S` 分开保存；`S` 是语义 support，不是 RGB difference，且
不为满足形式要求而强制像素连通。遮挡、阴影或反射可使一个 semantic unit 的 `S` 出现多个 component，
但都必须落在预注册的局部 envelope 及其冻结容差内。

最终数量冻结后，四类操作在每个正式 admitted editor 内近似 25% 平衡，余数按 largest-remainder
分配。先做 operation eligibility 标注再预注册 assignment；失败时按同一 `dataset × semantic stratum ×
operation` 补位，禁止事后把难操作改成易操作。

### 11.3 `paired_core` 与 `broad_part5_pool`

Part 5 发布两个互不重叠的分析面板：

- `paired_core`：分层抽取的 Part 5 样本有一个 Part 4 matched sibling，用于控制 source content、editor
  revision、canonical base recipe、geometry 和 postprocess；可控时还匹配 seed/noise。设计差异只允许是
  atomic semantic clause。GPT-image-2 等无 seed 的独立随机调用标为 `matched_sibling_opaque_random`，
  只称 matched controlled contrast，不称严格随机变量锁定的 counterfactual。
- `broad_part5_pool`：用于扩大 camera/semantic/operation coverage，可以没有 Part 4 sibling，但必须保留
  原始 Real source、pre-edit target ROI、editor revision、base recipe、semantic clause 与 verified `S`。

`N_part5_total`、`N_paired_core` 和各 editor 数量均为 `TBD_after_Part1`。不要求 100% pairing，也不要求
四 editor complete-case。某个已接受 Part 4 样本只有在 source、exact editor revision、base recipe/
hyperparameters、geometry、postprocess，以及可控时 seed/noise 都匹配时，才能复用为 sibling。

per-sample 不新增冗余 `pairing_role`：`paired_core` 使用 `assignment_unit=controlled_pair`、共同的
`paired_group_id` 和唯一 Part 4 `paired_control_sample_ids` entry；broad pool 使用
`assignment_unit=root_lineage`，不填两个 pair 字段。panel manifest 再汇总两池成员。

### 11.4 Editor admission（尚未冻结）

| Editor | Part 5 当前候选角色 |
|---|---|
| FLUX.1 Kontext-dev | strict admission candidate |
| Qwen-Image-Edit-2511 | strict admission candidate |
| GPT-image-2 edit | strict admission candidate；opaque API evidence |
| SDXL img2img | mandatory qualification candidate；是否条件进入 strict pool 待批准 |

同一 joint pilot 的预注册 gate 检查：独立完整 raster、无 mask/局部回填、单次全画布重采样证据、目标
operation 成功、target 外语义保持、局部 `S` 可核验，以及失败率没有迫使 best-of/cherry-pick。某 editor
通过 gate 后才冻结 Part 5 quota；Part 4 admission 与 Part 5 admission 独立，不能为让 SDXL 进入 Part 5
而增加 ControlNet、mask 或 crop-paste。

### 11.5 QA、计数与生成门槛

100% candidates 检查 operation fulfillment、target identity/instance、`target_roi`、accepted `S` 和
target 外内容保持；文字、人物身份、对象数量、动作、空间关系、昼夜/天气等仅允许在 atomic clause
明确指定的 target 内变化。所有失败和补位保留，不能把意外漂移重标成另一个 operation。

paired core 额外运行 release-manifest pair reconciliation：Part 4 control 必须存在且为 `i2i_global`，
并核验同 split、同 Real source、exact editor revision、base recipe/hyperparameters、geometry/postprocess，
以及可控时 seed/noise；单记录 validator 只检查 pair 字段内部一致性，避免无法独立验证外部引用。

正式生成前仍须冻结：Part 1 source/semantic manifests、Part 4/5 最终量、`N_paired_core`、attribute
白名单、各 editor admission、canonical recipes、operation templates、重试/人工复核阈值、rights/API
snapshots 与 release tiers。数量增长按覆盖缺口和 operation-eligible anchors 决定，不按新增 Real 数据集
原始张数机械同比增长。

## 12. Part 6：`inpaint_pixel_local`（待逐项完善）

需冻结：mask 来源、面积与边界 strata、对象增加/删除/替换/属性修改/修复、mask 外像素一致性、
inpainting model holdout 与 Part 5 的 matched comparison。

## 13. Part 7：`real_background_ai_insert`（待逐项完善）

需冻结：独立 AI foreground root、透明/分割资产、真实背景抽样、尺度/遮挡/阴影/透视、合成工具和
与 real splice 的 paired comparison。

## 14. Part 8：`ai_background_real_insert`（待逐项完善）

需冻结：AI background 来源、真实 foreground 的相机 lineage、抠图方式、与 Part 7 对称的合成参数和
generator/camera holdout。

## 15. Part 9：`multi_source_composite`（待逐项完善）

需冻结：3-5 个独立来源的拓扑、真实/AI 来源组成、逐源 attribution、z-order、blend boundary、
可重放 DAG、组合数量与 compound OOD。

## 16. 版本变更规则

每次完善一个 Part，必须同时更新：

1. 本文件对应 Part；
2. 该 Part 的机器可读 config/registry references；
3. 数量校验；
4. 未决问题；
5. 现有数据 reconciliation 状态；
6. 变更记录。

禁止只改汇报 PPT、不改 canonical plan 与机器配置。

## 17. 变更记录

| 日期 | 版本 | 变更 |
|---|---|---|
| 2026-07-24 | v0.1 | 建立九类 canonical concrete plan；冻结上位计划继承规则；冻结 Part 3 的 14 model rows × 300 = 4,200；将现有五模型 RAISE 数据重新定位为 partial photographic development pool。 |
| 2026-07-25 | v0.2 | `FH-SC-001`：显式从 Formation History Part 3 移除 Firefly Image5，上位计划不变；Part 3 改为 13 rows × 300 = 3,900；主语义轴改为等待 Part 1 后冻结的多相机 Real 经验分布，module/card/slot 降为审计 crosswalk。 |
| 2026-07-25 | v0.3 | 按导师口径将 Part 3 split/holdout 执行后置，13 rows 统一采集；冻结 Part 4 四个 editor × 300 accepted = 1,200、300 primary shared anchors、reserve 补位与单 canonical recipe 设计；冻结 Part 4 `C=0/G=1/S=0` MVP 标签口径，GPT-image-2 正常采集并单列 opaque API evidence tier。 |
| 2026-07-25 | v0.4 | 将 Part 4 的 300/editor 更正为首批 tranche、最终量改为 `TBD_after_Part1`；冻结 Part 5 四类原子操作、单次全画布边界和 `paired_core + broad_part5_pool`，取消全量配对要求；joint Part 4/5 pilot 避免重复资格测试，Part 5 editor admission 与 attribute 白名单仍待批准。 |
