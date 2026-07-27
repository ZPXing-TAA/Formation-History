# Formation History v2：三个独立修复方向与 Qwen3-VL 视觉质检工作流 v1

## 1. 范围与结论

首次 pilot 暴露的是三个相互独立的问题，必须分开修、分开验收：

1. mask / alpha / `M` / `S` 的语义与边界质量；
2. P4/P5/P6 editor 的能力和操作服从性；
3. P7/P8/P9 compositing 的尺度、位置、接触面、遮挡和光照逻辑。

Qwen3-VL 只作为三类问题的机器诊断和人工分流器，不生成 mask，不修改 `M`/`S`，也不拥有正式 sample admission 权。v1 状态固定为 `unvalidated + shadow_only`；在另行完成校准并冻结阈值前，任何 `machine_pass_candidate` 都不能直接改写为正式 accepted。

本文和配套代码只搭建 workflow 并验证连通性，不处理首次 pilot 图片，不启动第二轮 pilot，也不产生新的视觉通过率。

## 2. 修复方向 A：mask workflow

### 2.1 P2/P8 的真实前景

废止无目标 GrabCut。新链条应为：

1. 先冻结目标语义和实例描述；若 donor 中没有唯一、完整、可定位的目标，直接判 root 不适用。
2. 用文本/框/点条件的检测或 grounding 得到目标候选，再由 SAM2/SAM3 一类分割器产生多个 mask proposal。
3. 对半透明、头发、细杆和软边对象追加 matting；binary `M` 与 soft alpha 分开保存。
4. 生成 source、彩色 overlay、checkerboard cutout 和 alpha preview，交给 `mask_quality/semantic_object_mask` 或 `alpha_matte` 做机器分流。
5. Qwen 的 clear-fail 进入重做队列，uncertain 和边界高风险进入人工复核；不能把 Qwen 的 pass 当正式标注。

候选组件不在 v1 里绑定具体版本。可以分别 qualification：Grounding DINO + SAM2/SAM3、Qwen3-VL grounding + SAM、BiRefNet/RMBG 类前景分割或专用 matting。最终组合必须用有人工真值的校准集按 semantic-unit correctness、漏分、污染和 alpha halo 分项选定。

### 2.2 P7 的 AI 前景 alpha

生成图不能因为“背景看似单色”就直接阈值抠图。优先使用透明背景原生输出；否则走前景分割 + matting，并用 checkerboard cutout 检查背景块、halo、阴影残片和断边。阴影应作为独立 layer 记账，不得混入 foreground alpha 后伪装成对象本体。

### 2.3 P5/P6 的 `M` 与 `S`

- `M` 是编辑前冻结的 causal allowance，表达 editor 被允许修改的区域。它可以包含 operation margin，因此不要求贴合对象边界。
- `S` 是编辑后实际发生的语义变化支持域，必须由 source/output 配准差异、语义变化和人工/机器审计共同确定。
- 禁止 `S := M`，也禁止因为 mask 外 hard restoration 成功就声称 mask 内语义操作成功。
- P5 当前只有 pre-edit envelope。下一轮必须补 source、output、delta preview 和 `S` overlay，再按 1024 空间 18 px containment tolerance 审计。
- P6 要分别调用 `mask_quality/causal_edit_mask`、`mask_quality/post_edit_semantic_support` 和 `edit_compliance/pixel_local_inpaint`。

### 2.4 P9 的上游准入

P9 只消费已经通过自身 Part mask/alpha 门的 P2/P7/P8 组件。任一上游 component 是 `machine_error`、uncertain 或未完成人工 admission 时，多源 DAG 可以验证工程闭合，但不得进入正式视觉构造。

## 3. 修复方向 B：editor qualification

不要再用一个平均 yield 覆盖所有 operation。建立独立 qualification matrix：

| 类别 | 必测能力 | 主要失败门 |
| --- | --- | --- |
| P4 global | 全局属性变化、场景与身份保持 | 人脸/人物/产品/文字/artwork 漂移 |
| P5 local semantic | add/remove/replace/attribute 各自测试 | 数量错误、操作混淆、非原子变化、越界 |
| P6 mask-aware | mask 内执行、mask 外身份保持 | 未执行、wrong semantic、collateral change、`M/S` 混淆 |

每个 root 在生成前先过 operation eligibility：目标唯一、可定位、计数明确，并满足该 operation 的前提。每个 editor-row 冻结模型版本、prompt template、negative constraints、seed、输入几何、mask 处理和后处理；失败后不能静默更换 recipe。

模型能力不足时保留三档备选，而不在本工作流中直接部署：

1. 当前设备优先 qualification 已计划的本地 editor，并把 P4、P5、P6 分开选型；
2. 更强设备测试专用 image-edit / mask-aware 模型，例如 Qwen-Image-Edit 系列或更大本地编辑模型；
3. 允许外部服务时测试 FLUX Kontext 或 GPT Image 一类 API editor，但必须单独记录 provider、serving stack 和编码链，不能与本地 row 混写。

`edit_compliance` 的 Qwen 输出用于找 clear-fail、给失败码和排序人工队列。模型选型仍以按 operation 分层的人工校准结果为准。

## 4. 修复方向 C：compositing placement recipe

P7/P8/P9 需要从“随机 ROI + 通用 shadow/occlusion”升级为受约束 placement：

1. 语义配对：foreground 类别、姿态和用途必须与 background placement intent 相容；P7/P8 paired contrast 先确认同语义实例，再交换 source role。
2. 几何候选：估计地平线/深度/支撑平面/可放置区域，结合对象的相对物理尺度生成候选，不在天空、墙面或无支撑区域放置落地对象。
3. 接触关系：冻结 contact point、support surface 和 shadow receiver；没有接触证据的候选直接拒绝。
4. 遮挡拓扑：只有背景中真实可见、可分割且深度关系合理的 occluder 才能遮挡前景。禁止从 foreground mask 人工挖洞制造“遮挡”。
5. 视觉融合：透视变换、色温/亮度、边缘和接触阴影分别记账并可重放。
6. P9 逐层检查 visibility DAG，每次合成后审计当前层，而不是等最终图一次性发现多层错误。

`placement_plausibility` 评估 semantic pair、scale/perspective、contact、occlusion topology、lighting/edge 五项。几何规则负责硬拒绝明显非法候选，Qwen 负责视觉分流，两者不能互相替代。

## 5. Qwen3-VL workflow

机器可读契约：`configs/qwen3vl_visual_quality_gate_v1.json`。

三个 task 及其输入：

- `mask_quality`：source、overlay、checkerboard cutout；按 profile 可追加 alpha、output、delta、`M` 或 `S` overlay。
- `edit_compliance`：source、output、operation；局部编辑必须同时给 `M` 和 `S` overlay。
- `placement_plausibility`：foreground cutout、background、composite；P9 追加 placement overlay 和 layer contact sheet。

每条输出固定包含五项分数、`pass/fail/uncertain`、failure codes、可见证据说明和人工优先级，并强制写入：

```json
{
  "calibration_status": "unvalidated",
  "requires_human_review": true,
  "formal_admission_authorized": false
}
```

模型输入不包含 Part 编号、history class、dataset、lineage、editor/model 或 acceptance 历史。每个 profile 对 operation context 使用字段白名单；上述字段即使误写进 request 也会在调用模型前失败。Part 仅保留在 model 外部的审计结果中。Qwen 对语义单位和视觉合理性的判断也不能替代 connected-component、孔洞、面积、边界和 alpha 等确定性统计。

支持的后端：

- `transformers`：直接读取本地 Qwen3-VL bundle；`preflight` 只检查 config、processor、tokenizer 和权重文件，不加载权重。
- `openai-compatible`：适配 vLLM `/v1/models` 和 `/v1/chat/completions`，多图通过 data URL 发送。
- `mock`：只用于 deterministic contract/connectivity test，禁止当真实审计结果。

模型层级建议：ss420h 已有的 Qwen3-VL-8B-Instruct 作为首个本地 candidate；2B 只做低成本连通性或 fallback；如果校准显示细边界、遮挡或微小语义变化判断不足，再在更好设备/API 上比较 30B-A3B 和 235B-A22B。模型升级不能跳过同一校准集上的横向对比。

## 6. 命令与交接边界

静态检查本地模型，不推理：

```bash
python scripts/run_qwen3vl_visual_quality_gate.py preflight \
  --backend transformers \
  --model-path /data0/xzp/modelspace/models/Qwen3-VL-8B-Instruct
```

检查 vLLM/OpenAI-compatible endpoint，不发送图片：

```bash
python scripts/run_qwen3vl_visual_quality_gate.py preflight \
  --backend openai-compatible \
  --base-url http://127.0.0.1:8000 \
  --model-id Qwen3-VL-8B-Instruct
```

准备单个 mask 的可视证据：

```bash
python scripts/run_qwen3vl_visual_quality_gate.py prepare-mask-evidence \
  --source source.png --mask mask.png --output-dir evidence --prefix sample_id
```

request manifest 是 JSONL，每行一个独立判断。`sha256` 必须是文件实际摘要；下面只展示字段形状：

```json
{"schema_version":"fh_visual_quality_request_v1","request_id":"sample-001-mask","task":"mask_quality","profile":"semantic_object_mask","part":2,"context":{"target_description":"one complete wooden chair","target_count":1},"images":[{"role":"source","path":"/abs/source.png","sha256":"<64 lowercase hex>"},{"role":"mask_overlay","path":"/abs/mask_overlay.png","sha256":"<64 lowercase hex>"},{"role":"checkerboard_cutout","path":"/abs/checkerboard_cutout.png","sha256":"<64 lowercase hex>"}]}
```

在后续任务中运行本地模型的入口为：

```bash
python scripts/run_qwen3vl_visual_quality_gate.py run \
  --backend transformers \
  --model-path /data0/xzp/modelspace/models/Qwen3-VL-8B-Instruct \
  --requests requests.jsonl --output results.jsonl --report run_report.json
```

真实 pilot 的 request JSONL、阈值校准、批量推理和 verdict 分析全部留给后续任务。本轮验收只允许使用合成图片、mock/fake HTTP server 和模型 bundle 静态检查。
