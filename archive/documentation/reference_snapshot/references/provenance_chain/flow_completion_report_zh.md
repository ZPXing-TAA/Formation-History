# 各 Flow 当前完成情况详尽报告

报告日期：2026-06-27  
工作区：`/Users/xingzhengpeng/CODEZONE/AIGC Detection/Provenance chain`  
报告依据：当前文件系统、现有 README/SPEC/PLAN/IMPLEMENTATION/SUMMARY 文档、manifest/QA 产物统计、以及本次运行的 camera intake 单元测试。

## 0. 总体结论

当前项目已经从“高层标签定义”推进到了多个可执行 pilot flow。最成熟的部分是：

1. **溯源链标签体系与训练集构建协议**：中文/英文定义文档已经较完整，能作为后续所有 flow 的规范锚点。
2. **camera intake SHA-256 入库工具**：有完整 CLI、README、测试和 demo 产物，适合作为真实相机原件的字节完整性锚点。
3. **pilot export workflow**：HTML/SVG 非 AI born-digital export 已经有 1000 规模样本；六类正式 source scope 的代码和 1-sample reproducibility QA 已经完成。
4. **local editing workflow**：manual local retouch 从 5/50 张烟测扩展到 500 张 pilot export、154/154/825 张真实照片派生；另有 5 张真实照片 local AI edit 烟测，QA summary 均为 0 failed。
5. **real_pilot 标签整理**：真实照片批次已经完成复核并重新分层：154 个 HEIC 初始根、825 个 JPEG/JPG 初始根、154 个 macOS HEIC->JPEG 派生、1 个未知 PNG。

主要未完成或仍停留在设计阶段的部分是：

1. **internet/platform transmission workflow** 目前只有 `DESIGN.md`、`SPEC.md`、`PLAN.md`，没有 `src/`、`tests/` 或真实平台往返产物；因此 `platform_reencoding` 还没有可用训练样本。
2. **PDF/DOCX/ODT/XLSX/ODS/PPTX/ODP 六类正式 scope** 已通过 1-sample QA，但未看到每类 1000 规模生产目录。
3. **SAM-assisted masks、splicing/compositing、global AI regeneration、screen/print/scanner recapture、真实平台传输、OS screenshot capture** 尚未形成完整数据生产流。
4. **部分 manifest 的发布级一致性仍需整理**：SVG/JPEG 衍生 manifest 当前缺 split；部分旧 local editing 派生产物仍引用已废弃的 `real_pilot_jpeg_candidate_*` 父 ID，需要按新的 `real_pilot_root_*` 初始根标签回填。
5. **权利/发布 registry 与最终数据打包** 仍是雏形；`hf_upload.py` 存在，但本次没有验证远端上传状态。

因此，当前阶段更准确的定位是：**工程 pilot 和若干关键链路已打通，已经可以支撑小规模受控实验；但距离训练协议中 v1 公开受控核心的规模、平台覆盖和权利治理还有明显差距。**

## 1. 完成度矩阵

| Flow | 当前状态 | 完成度判断 | 主要证据 | 主要缺口 |
|---|---|---|---|---|
| 溯源链定义 / 训练协议 | 文档较完整 | 定义层面基本完成 | `AIGC_provenance_chain_final_formulation_zh.md` 566 行；`AIGC_provenance_chain_training_set_construction_protocol_zh.md` 764 行 | 需要随实现继续冻结 registry 与 release criteria |
| camera intake workflow | CLI + 测试 + demo 产物完成 | MVP 可用 | `sha256_camera_intake.py` 675 行；3 个单元测试通过；5/500 demo manifest | 只证明字节完整性，不证明拍摄真实性；真实批次仍需更正式接入 |
| real_pilot labeling | JPEG/JPG 复核已补齐 | pilot 可用 | 1134 条标签；979 个 controlled initial roots；154 个 macOS HEIC->JPEG derivatives；1 个 PNG unknown | 旧派生产物需同步新的 root sample_id；macOS 转换参数仍 partial |
| pilot export workflow | HTML/SVG 大规模完成；六类 scope 烟测完成 | 中高，正式六类仍需规模化 | HTML v2 1000、SVG 1000、JPEG q90 2x1000；六类/九格式 A/B QA 通过 | PDF/Office 大规模未见；若干 manifest split/backfill 未统一 |
| local editing manual retouch | mask ledger + runner + 多批规模产物完成 | 工程完成度高 | 1688 个 manual retouch 输出，QA 全通过 | mask 仍多为 synthetic；旧 JPEG candidate 派生 manifest 需 rebasing |
| local AI edit | 真实照片 5 张烟测完成 | 早期 smoke | `ai_edit_runner.py` 539 行；5/5 completed；dense ai masks 填写 | 依赖托管 API/代理；权利、条款、模型版本冻结和规模化未完成 |
| SAM-assisted mask | 代码存在 | 未形成产物 | `sam_mask_generator.py` 258 行 | 未见 SAM run artifact；需要 checkpoint/env/QA 执行 |
| internet transmissions | spec/plan 完成 | 设计阶段 | `SPEC.md`、`PLAN.md` 定义 10-sample gate 与 256 panel | 无实现、无平台 registry、无真实往返数据 |
| Hugging Face packaging/upload | 脚本存在 | 未验证 | `hf_upload.py` 合并生产 run 并上传 zip | 本次未运行；脚本在子 repo 中未跟踪 |

## 2. 顶层溯源链定义与训练集协议

顶层文档已经把项目从二元 “AI-generated or not” 转为更细的 provenance-chain 问题。核心标签包括：

- `initial_digital_event`
- `chain_events`
- `last_acquisition_event`
- `dense_masks`
- `semantic_change_degree`
- `registry_refs`
- `label_status`

当前中文最终公式化定义明确区分三类事件：

1. `acquisition_or_creation`：数字视觉资产如何进入链路，例如相机拍摄、扫描、截图、文件导出、AI 生成。
2. `carrier_transformation`：数字/物理载体状态转换，例如打印、屏幕显示、翻拍、扫描。
3. `manipulation_or_processing`：像素或内容改变，例如重压缩、resize、局部 AI 编辑、合成、局部人工修图。

训练集构建协议给出了 v1 目标规模：

- 公开受控训练核心：500,000
- 公开受控验证集：25,000
- 公开受控测试集：50,000
- 当代生成器补充：最多 50,000
- 自然/开放网络真实性评估：10,000

从当前产物看，项目仍处于 **pilot engineering** 阶段：已有几千级受控/派生样本和真实照片标签，但还未进入 v1 规模生产。

## 3. Camera Intake Workflow

### 3.1 已完成能力

`camera_intake_workflow/sha256_camera_intake.py` 已实现相机/手机原件入库的字节级完整性锚点。它的核心设计是：

- 对原始文件字节计算 SHA-256。
- 不解码、不重写、不旋转、不压缩、不剥离 EXIF。
- 支持 JPG/JPEG、HEIC/HEIF、PNG、TIFF、WebP 和常见 RAW。
- 输出 JSONL、CSV、summary JSON 和 `.sha256` seal。
- 支持 `intake`、`verify`、`consolidate`、`hash/check` 等工作流。
- 跳过符号链接，避免无意追踪外部文件。
- 复验时可检测缺失、修改、seal mismatch、未登记文件等问题。

### 3.2 当前测试和产物

本次运行：

```text
python3 -m unittest discover -s camera_intake_workflow/tests -v
Ran 3 tests in 0.314s
OK
```

通过的测试覆盖：

- intake -> verify -> 检测字节变更
- 标准 `.sha256` sidecar 校验
- consolidate 保留跨批次重复记录

已有 demo 产物：

| 路径 | asset_count | JSONL 行数 | 扩展名分布 | duplicate groups |
|---|---:|---:|---|---:|
| `cloud_transfer_test` | 5 | 6 | `.png`: 5 | 0 |
| `cloud_transfer_500_test` | 500 | 501 | `.png`: 500 | 0 |

JSONL 行数比 asset_count 多 1，是因为第一行是批次/collection 记录，其余为 asset records。

### 3.3 完成度判断

该 flow 的 MVP 已经比较扎实，可以作为真实原件的 hash intake 工具。它能证明“当前复验到的文件字节是否与入库时登记一致”，但不能单独证明：

- 拍摄现场真实；
- 拍摄时间真实；
- 首次入库前没有被编辑；
- manifest 本身从未被篡改。

后续如果要进入发布级数据链，应把 camera intake manifest、seal、操作人、交接时间、签名/时间戳或 C2PA 审计记录并入更正式的 registry。

## 4. Real Pilot Flow

### 4.1 当前样本结构

`real_pilot/` 下已有多批真实照片文件：

| 目录 | 文件数 | 扩展名分布 |
|---|---:|---|
| `realphotos` | 178 | `.jpeg`: 154, `.jpg`: 22, `.png`: 1, 无扩展: 1 |
| `realphotos/HEIF_preserved` | 154 | `.heic`: 154 |
| `14pro_100张` | 100 | `.jpg`: 100 |
| `16pro_200张` | 200 | `.jpg`: 200 |
| `新建文件夹` | 503 | `.jpg`: 503 |

`build_real_pilot_labels.py` 使用保守策略生成 provenance labels：

- preserved HEIC 作为 first-use camera roots。
- `realphotos/*.jpeg` 若存在同 basename 的 HEIC，则标为 macOS HEIC->JPEG conversion 派生。
- JPEG/JPG 文件如果不属于上述 `realphotos/` 内 paired HEIC conversion 情形，则作为 first-use camera roots 纳入 initial set。
- PNG 标为 unknown review。

### 4.2 当前标签统计

| Registry | 行数 | label_status | initial event | chain events | 使用策略 |
|---|---:|---|---|---|---|
| `real_pilot_initial_labels.jsonl` | 979 | `controlled_complete`: 979 | `physical_to_digital_camera_capture`: 979 | none | 可作为初始训练/评估 |
| `real_pilot_macos_heic_to_jpeg_event_labels.jsonl` | 154 | `verified_partial`: 154 | camera capture | `digital_recompression`: 154 | 仅 event-aware 实验 |
| `real_pilot_review_unknown_labels.jsonl` | 1 | `verified_partial`: 1 | `unknown`: 1 | none | 待人工复核 |
| `real_pilot_all_labels.jsonl` | 1134 | controlled 979 / partial 155 | camera 1133 / unknown 1 | recompression 154 | 汇总 |

`real_pilot_label_summary.json` 当前记录的关键计数是：

- `initial_root_labels`: 979
- `initial_heic_roots`: 154
- `initial_jpeg_roots`: 825
- `macos_heic_to_jpeg_derived`: 154
- `macos_heic_to_jpeg_with_parent_heic`: 154
- `unknown_review`: 1

### 4.3 完成度判断

这个 flow 已完成“保守分层 + JPEG/JPG 复核补齐 + 基础 manifest 生成”。现在 initial set 已从原来的 154 个 HEIC roots 扩展为 979 个 camera roots，其中 825 个 JPEG/JPG 文件已经按当前规则纳入 first-use camera root 样本，不再是 held-out candidate。

但它仍有两个发布级注意点：

- 154 个 macOS HEIC->JPEG 派生样本仍是 `verified_partial`，因为缺少 macOS version、conversion quality、chroma subsampling、exact codec settings 等字段；这不影响 979 个 initial roots，但影响这些 conversion derivatives 的精细参数监督。
- 权利记录、设备 registry、采集人/交接记录仍较轻。
- 已存在的旧 local editing 派生产物中，`real_jpg_retouch_825_20260625` 和 `real_ai_edit_smoke_5_20260625` 仍引用旧的 `real_pilot_jpeg_candidate_*` 父 sample_id；这些父 ID 在当前 `real_pilot_all_labels.jsonl` 中已经不存在，需要按相同 `output_asset_hash` rebasing 到新的 `real_pilot_root_*` sample_id。

## 5. Pilot Export Workflow

### 5.1 正式 scope

当前 formal scope 已收敛为六类非 AI born-digital source：

1. HTML
2. SVG
3. PDF
4. DOCX / ODT
5. XLSX / ODS
6. PPTX / ODP

这些样本的核心标签应为：

```text
initial_digital_event = digital_to_digital_file_export
chain_events = []
ai_inference_used = false
external_assets_used = false
```

JPEG recompression 作为下游 stage：

```text
chain_events += digital_recompression
```

### 5.2 已实现入口和 backend

已有官方 CLI：

- `generate_html_exports.py`
- `generate_svg_exports.py`
- `generate_pdf_exports.py`
- `generate_document_exports.py`
- `generate_spreadsheet_exports.py`
- `generate_presentation_exports.py`

共享实现：

- `generate_non_ai_exports.py`：HTML backend。
- `generate_svg_exports.py`：SVG source + Chromium rasterization。
- `generate_additional_exports.py`：PDF/Office backend。
- `additional_export_cli.py`：PDF/Office wrapper。
- `jpeg_recompress_exports.py`：PNG master -> JPEG q90 等下游重压缩。
- `backfill_manifests.py`：把旧 pilot export manifest 补齐为 `provenance_chain_v1`，当前在子 repo 中未跟踪。

### 5.3 当前生成数据统计

大规模已存在目录：

| Dataset | Manifest 行数 | 输出 | 主要事件 | split |
|---|---:|---|---|---|
| `generated_pilot_1000` | 1000 | PNG | no chain event | 未按 v2 backfill |
| `generated_pilot_v2_1000` | 1000 | PNG | no chain event | 原始 manifest 无 split |
| `generated_pilot_v2_1000/manifests/samples_v2.jsonl` | 1000 | PNG | no chain event | train 800 / validation 100 / controlled_test 100 |
| `generated_pilot_v2_1000_jpeg_q90` | 1000 | JPEG | `digital_recompression`: 1000 | 当前统计为 `None` |
| `generated_svg_v1_1000` | 1000 | PNG | no chain event | 当前统计为 `None` |
| `generated_svg_v1_1000_jpeg_q90` | 1000 | JPEG | `digital_recompression`: 1000 | 当前统计为 `None` |

六类/九格式 QA 目录：

- `generated_six_class_qa_a`
- `generated_six_class_qa_b`

覆盖格式：

```text
html, svg, pdf, docx, odt, xlsx, ods, pptx, odp
```

每个格式 A/B 各 1 条 manifest，共 18 条 QA 样本。`SIX_SOURCE_SCOPE_REPORT.md` 记录 same-seed reproducibility QA 已通过，并记录 LibreOffice 版本：

```text
LibreOffice 26.2.4.2
```

### 5.4 完成度判断

HTML 与 SVG 两条 born-digital source flow 已经达到较强 pilot 规模。JPEG recompression stage 也已产出 2000 条 q90 derivative manifest，事件标签清楚。

正式六类 source scope 的代码和烟测已经完成，但 PDF/Office 类还未看到 1000 规模产物。因此当前不能说“六类都已规模化完成”，更准确是：

- **HTML/SVG 大规模 pilot 完成。**
- **PDF/Office/PDF-like source 类实现和 1-sample reproducibility QA 完成。**
- **六类全量生产待执行。**

### 5.5 需要修正/统一的点

1. `samples_v2.jsonl` 已补齐 split、label_status、root_source_ids、dense_masks、registry_refs，并移除 `html_path` 等潜在 label leakage 字段；但该 backfill 只明确应用到了 `generated_pilot_v2_1000`。
2. SVG 和 JPEG q90 manifest 当前 split 统计为 `None`，需要同样 backfill 或在生成时直接写入。
3. JPEG recompression manifest 仍可能保留父级字段如 `html_path`，发布给 detector 前要确保 detector-facing manifest 不暴露构造捷径。
4. `backfill_manifests.py` 当前是未跟踪文件，建议纳入版本控制或明确标为一次性 migration artifact。

## 6. Local Editing Workflow

### 6.1 已完成架构

`local_editing_workflow/` 已有较完整的 SPEC/PLAN/IMPLEMENTATION/SUMMARY，并实现：

- `pixel_hash.py`：`srgba8-exif-transposed-v1` 规范化像素哈希。
- `mask_generator.py`：synthetic mask ledger 生成。
- `manual_retouch_runner.py`：非 AI 局部修图 hard negatives。
- `sam_mask_generator.py`：SAM2-assisted instance mask generator 代码。
- `ai_edit_runner.py`：local AI edit runner。
- `registries/operations.json` 与 `registries/editors.json`。
- `hf_upload.py`：生产 run 打包上传脚本。

### 6.2 Manual local retouch 当前产物

所有 manual retouch run：

| Run | 样本数 | QA passed | initial event | split | event | 操作分布 |
|---|---:|---:|---|---|---|---|
| `25a2853c-e261-4f2f-a53e-19d0475813af` | 5 | 5 | file export | train 5 | manual_local_retouch | median 2 / clone 3 |
| `b9f8c902-9733-4a5c-bcb6-7bec56720a4d` | 50 | 50 | file export | 40/5/5 | manual_local_retouch | median 22 / clone 28 |
| `pilot_export_retouch_500_20260625` | 500 | 500 | file export | 400/50/50 | manual_local_retouch | median 251 / clone 249 |
| `real_heic_retouch_154_20260625` | 154 | 154 | camera capture | natural_evaluation | manual_local_retouch | median 67 / clone 87 |
| `real_jpeg_retouch_154_20260625` | 154 | 154 | camera capture | natural_evaluation | manual_local_retouch | median 67 / clone 87 |
| `real_jpg_retouch_825_20260625` | 825 | 825 | camera capture | natural_evaluation | manual_local_retouch | median 407 / clone 418 |

manual retouch 总数：1688。

mask 情况：

| Run | mask_source | shape 分布 | area range | QA |
|---|---|---|---|---|
| `pilot_export_retouch_500_20260625` | synthetic_blob 500 | rectangle 172 / ellipse 152 / blob 176 | 0.010441 - 0.274045 | accepted 500 |
| `real_heic_retouch_154_20260625` | synthetic_blob 154 | rectangle 56 / blob 48 / ellipse 50 | 0.010692 - 0.283199 | accepted 154 |
| `real_jpg_retouch_825_20260625` | synthetic_blob 825 | rectangle 248 / blob 308 / ellipse 269 | 0.010367 - 0.297997 | accepted 825 |

manual retouch manifest 的局部区域记录方式：

- `chain_events[0].mask_path` 指向 causal operation mask。
- 额外字段 `manual_retouch_mask` 也保存 mask path。
- `dense_masks.ai_origin_region` 和 `dense_masks.ai_edited_region` 保持 null，这是因为它不是 AI edit。

这不是“没有 mask”，而是“非 AI 局部修图的 mask 不填入 AI dense mask 字段”。后续 evaluation loader 需要读取 `chain_events.mask_path` 或 `manual_retouch_mask` 来获取 manual retouch 区域。

### 6.3 Local AI edit 当前产物

`real_ai_edit_smoke_5_20260625` 已完成 5 张真实照片 local AI edit smoke：

- attempted 5
- completed 5
- failed 0
- manifests_written 5
- qa_passed 5
- event: `local_ai_edit`
- editor ref: `local_gemini_25_flash_image_001`
- model id: `gemini-2.5-flash-image`
- proxy base URL: `https://api.uiuihao.com/`

dense masks：

- `dense_masks.ai_origin_region`: 5/5 非空
- `dense_masks.ai_edited_region`: 5/5 非空
- mask_source 仍是 `synthetic_blob`
- area range: 0.016128 - 0.100135

该 runner 的关键工程设计是：模型返回编辑结果后，通过 frozen causal mask 只替换 mask 内区域，mask 外保留父图像像素。这使 `ai_edited_region` 的因果范围可控。

### 6.4 SAM-assisted mask 状态

`sam_mask_generator.py` 已存在，并支持：

- SAM2 automatic mask generation。
- area/edge/quality filtering。
- top-K deterministic sampling。
- `mask_source = sam_assisted`。
- 记录 `model_or_tool_ref`、`predicted_iou`、`stability_score`。

但当前未看到 SAM run 产物，例如 `mask_source = sam_assisted` 的 `masks_manifest.jsonl`。因此它是“代码已写，尚未实跑验收”。

### 6.5 完成度判断与风险

manual local retouch flow 已经相当成熟，至少作为 hard-negative pilot 数据已经可用。主要风险在于：

1. **旧父 ID 需要 rebasing**：`real_jpg_retouch_825_20260625` 和 `real_ai_edit_smoke_5_20260625` 是在旧 JPEG candidate manifest 口径下生成的，父样本 ID 仍是 `real_pilot_jpeg_candidate_*`。当前 real_pilot registry 已经把这些 JPEG/JPG 纳入 `real_pilot_root_*` initial roots，因此这些 local editing manifest 需要按父图 `output_asset_hash` 回填 `parent_sample_id`，并同步 `root_source_ids`、`recipe_id` 和可能的父级 metadata 引用。
2. **macOS conversion derivatives 的 label_status 继承**：`real_jpeg_retouch_154_20260625` 的父级是 macOS HEIC->JPEG 派生记录，父级仍为 `verified_partial`。如果这些 child 要用于完整监督训练，应明确 child 的局部 retouch 事件是 controlled，但父级 conversion 参数仍 partial；不要把父级未知字段静默抹掉。
3. **mask 真实性**：当前大多数 mask 是 synthetic，适合工程验证和部分 hard negative，但不代表真实人工选区分布。
4. **AI edit 权利/条款**：Gemini/API 代理输出用于训练/再分发的许可、版本冻结、collection period、terms snapshot 需要进入 `editors.json` 或更正式的 registry。
5. **`hf_upload.py` 未跟踪且未验证执行**：脚本可合并生产 run 至 Hugging Face dataset，但本次只看到脚本，未确认远端状态。

## 7. Internet / Platform Transmission Workflow

### 7.1 当前设计

`internet_transmissions/` 目前包含：

- `DESIGN.md`
- `SPEC.md`
- `PLAN.md`

MVP scope 定义为：

- 一个 approved、independently verifiable 的 WhatsApp Web workflow。
- 两个独立持久 client context：sender 和 receiver。
- JPEG/PNG、8-bit、still images。
- 先做 10-sample feasibility run，再做至少 256-sample characterization run。
- WeChat Web 可在 preflight 通过后添加；WeChat Desktop 不在第一阶段。

SPEC 强调不能：

- 绕过平台限制/CAPTCHA/认证/rate limit。
- 轮换账号或规避自动化检测。
- 抓取他人资产或公共媒体。
- 在 characterization 前直接生产 training manifest。

### 7.2 当前实现状态

当前目录没有：

- `src/`
- `tests/`
- `requirements.txt`
- `config/probe_config.template.yaml`
- platform workflow registry
- panel samples manifest
- run manifest / attempts / results / run_summary
- egress/downloaded platform artifacts

因此该 flow 现在是 **设计/spec/implementation plan 完成，但实现未开始**。

### 7.3 对整体项目的影响

训练协议要求至少 `40,000` 个训练输出来自真实受控平台往返，并且平台重编码是开放网络分享鲁棒性的关键覆盖项。当前 `platform_reencoding` 样本数为 0，不能用 JPEG recompression 替代，因为协议明确规定：

- 离线 JPEG/WebP/AVIF 转换只能标为 `digital_recompression`。
- 只有真实注册平台工作流产物才能标为 `platform_reencoding`。
- 如果平台往返 byte-identical，则保留审计观察，但不捏造 `platform_reencoding`。

所以这是当前最大未完成块之一。

## 8. 与 v1 协议目标的差距

### 8.1 已覆盖较好的事件

已形成可用 pilot 的事件：

- `digital_to_digital_file_export`
- `digital_recompression`
- `physical_to_digital_camera_capture`
- `manual_local_retouch`
- 少量 `local_ai_edit`

### 8.2 缺失或非常薄弱的事件

当前没有完整生产 flow 的事件/链路：

- `platform_reencoding`
- `digital_to_digital_screenshot_capture`
- `resize_or_crop`
- `color_or_tone_adjustment`
- `denoise_or_sharpen` 的 global variant
- `splicing_or_compositing`
- `global_ai_regeneration`
- `model_to_digital_ai_generation` 的多模型矩阵
- `digital_to_physical_screen_display` -> `physical_to_digital_camera_recapture`
- `digital_to_physical_print` -> `physical_to_digital_camera_recapture`
- `digital_to_physical_print` -> `physical_to_digital_scanner_recapture`

### 8.3 粗略规模对比

当前可数产物大致为：

- HTML PNG masters：1000
- SVG PNG masters：1000
- JPEG q90 derivatives：2000
- six-class QA samples：18
- real controlled initial roots：979
- real_pilot partial derivative/unknown records：155
- local manual retouch outputs：1688
- local AI edit outputs：5
- platform transmission outputs：0
- recapture outputs：0

这对工程验证已经有价值，但与 v1 公开受控训练核心 500,000 的目标仍差两个数量级以上。

## 9. QA 与测试证据总结

### 9.1 已有强证据

- camera intake 单元测试：3/3 passed。
- pilot export six-source same-seed reproducibility QA：报告显示所有 source class 和 Office variants passed。
- HTML/SVG/JPEG 产物 summary 显示 sample_count 正确、missing_images 为空、AI/external assets 均为 false。
- local editing 各 run 的 `qa/summary.json` 均显示 completed = attempted、failed = 0、qa_passed = manifest count。
- mask validation 统计显示 area 在约束范围内，QA accepted。

### 9.2 证据较弱或缺失

- internet transmissions 没有测试或 run artifact。
- local editing 没有看到独立单元测试，主要依赖产物级 QA。
- `ai_edit_runner.py` 依赖外部 API，当前只有 5 张 smoke，未验证批量稳定性和失败恢复。
- `sam_mask_generator.py` 未见实际产物，无法确认当前环境可跑。
- Hugging Face upload 未在本次会话验证。

## 10. 工程化和发布风险

### 10.1 旧父 ID 与标签状态同步

JPEG/JPG 候选复核已补齐，当前 `real_pilot_initial_labels.jsonl` 有 979 个 `controlled_complete` initial roots。但部分旧 local editing 产物仍引用已经废弃的 `real_pilot_jpeg_candidate_*` 父 ID。发布前需要把这些 child manifest rebasing 到新的 `real_pilot_root_*` 父记录，否则 provenance graph 会断链。

同时，基于 macOS HEIC->JPEG conversion derivatives 的 local edit child 需要保留父级 partial 事实：局部 retouch 事件可以是 controlled，但父级 conversion 参数仍有 unknown fields。

### 10.2 Split 不统一

`generated_pilot_v2_1000/manifests/samples_v2.jsonl` 已有 800/100/100 split，但 SVG 和 JPEG q90 当前 manifest split 为 `None`。如果这些样本进入训练，必须统一 split，并保证同一 root 及其所有后代不跨 split。

### 10.3 Detector-facing leakage

local editing 输出图像文件名已经使用 `000001.png` 等 opaque 名称，做得很好。pilot export backfill 也移除了 `html_path` 等字段。但不同 flow 的 manifest 仍可能保留 source path、template family、renderer 等审计字段。发布给 detector 的 manifest 应与审计 manifest 分层，避免模型读到构造捷径。

### 10.4 权利治理不完整

当前数据主要是自创 digital export 和本地真实照片，权利风险相对可控，但正式发布仍需要：

- root asset rights record；
- derived asset rights inheritance；
- model/API output rights；
- platform workflow terms snapshot；
- release visibility；
- public redistribution permission。

### 10.5 Repo 状态

顶层目录不是一个 git repo；`pilot_export_workflow` 和 `local_editing_workflow` 各自是子 repo。本次查看到：

- `pilot_export_workflow/backfill_manifests.py` 未跟踪。
- `local_editing_workflow/hf_upload.py` 未跟踪。

如果这些脚本是正式流程的一部分，应纳入版本控制；如果是临时脚本，应在报告/README 中标明用途和弃用条件。

## 11. 建议的下一步优先级

### P0：先修正发布级一致性

1. 将旧 `real_pilot_jpeg_candidate_*` local editing 派生产物 rebasing 到新的 `real_pilot_root_*` 父样本 ID。
2. 明确 macOS HEIC->JPEG derivative child 的 partial 字段继承策略：局部编辑事件 controlled，不等于父级 conversion 参数 complete。
3. 对 SVG、JPEG derivative、local edit manifests 统一 split 继承和 root grouping。
4. 把 detector-facing manifest 与 audit manifest 分离，明确哪些字段训练可见。
5. 决定是否跟踪 `backfill_manifests.py` 与 `hf_upload.py`。

### P1：补齐最大缺口 flow

1. 实现 `internet_transmissions` 的 data models、probe loader、comparator、fake adapter、runner tests。
2. 做 10-sample WhatsApp Web feasibility gate。
3. gate 通过后跑 256-sample characterization。
4. 只在真实 workflow 证明发生转换后生成 `platform_reencoding` training manifest。

### P1：把六类 export 从 QA 推到规模化

1. 对 PDF/DOCX/ODT/XLSX/ODS/PPTX/ODP 每类生成至少 1000 样本。
2. 对 A/B same-seed QA 从 1-sample 扩展到更有统计意义的样本数。
3. 统一 backfill 与 split。

### P2：丰富 local editing

1. 跑通 SAM-assisted masks，并保留人工 review/accept 标记。
2. 实现 alpha compositing / source_region_id flow。
3. 扩展 local AI edit 到 50-100 样本，先验证 API 稳定性、失败处理和权利记录。
4. 增加 global AI regeneration flow，但不要把无可靠 mask 的指令式编辑误标为 local_ai_edit。

### P2：补齐真实世界传输/采集链路

1. OS screenshot capture。
2. resize/crop 和 global tone/denoise/sharpen。
3. screen-camera recapture。
4. print-camera recapture。
5. print-scan recapture。

## 12. 最终判断

当前项目已经完成了几个关键“地基”：

- 标签体系不是泛泛而谈，已经落到 manifest schema 和多个 runner。
- 非 AI born-digital export 和 local manual retouch 已经能批量生产。
- 真实照片批次已用保守策略分层，避免了过早污染 controlled labels。
- hash、pixel hash、mask ledger、build ledger、QA summary 等审计结构已经开始统一。

但如果按 v1 训练集协议衡量，当前还不是完整数据集生产系统，而是 **多 flow 工程 pilot + 部分规模化样本集**。最应该优先补的是平台传输、派生产物父 ID/label 状态同步、六类 export 规模化、以及权利/发布 registry。只要这几块补齐，现有结构已经足够作为后续 10k、50k、再到 500k 级扩展的骨架。
