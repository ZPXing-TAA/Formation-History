# Part 4 `i2i_global` 收口计划

版本：v1.0-draft  
日期：2026-07-26  
编号依据：`formation_history_computational_method_zh.md` 九类形成历史  
当前状态：v1 coverage planner、schemas、registries 和 16/300/300 dry-run 已完成，但因 editor roster 与 split policy 更新只保留为审计产物；Z-Image quota=0 capability gate 已完成并在本轮排除；local-only 三 editor v2 qualification、最终 split 后 manifests 和真实生成尚未开始

## 1. 本 Part 的目标与边界

Part 4 从一张 accepted Real source 出发，由编辑器对全图重新采样，同时保持原图语义与主体身份，不做有意局部语义改变：

```text
Real source -> registered global AI regeneration -> i2i_global output
H = i2i_global
G = 1 everywhere
C = 0 everywhere
S = 0 only after content-preservation QA
B = 0 everywhere
```

局部 inpainting、局部替换、显式增加/删除对象和只做 conventional resize/color/JPEG 都不属于 Part 4。

Canonical 编号为 Part 4。现有 v1 dry-run 的 `part4` ID 与该编号一致；`history_label=i2i_global` 与已有审计产物身份不变。

## 2. Local-only editor roster

| Editor | Model/revision | Status | Accepted target |
|---|---|---|---:|
| SDXL img2img | `stabilityai/stable-diffusion-xl-base-1.0@462165984030d82259a11f4367a4eed129e94a7b` | local qualification required | 300 after admission |
| FLUX.1 Kontext-dev | `black-forest-labs/FLUX.1-Kontext-dev@24e9dedc4ef646698dc8eb4e18ae2cec3c9fea0d` | local gated；qualification required | 300 after admission |
| Qwen-Image-Edit-2511 | `Qwen/Qwen-Image-Edit-2511@6f3ccc0b56e431dc6a0c2b2039706d7d26f22cb9` | local qualification required | 300 after admission |
| Z-Image | `Tongyi-MAI/Z-Image@04cc4abb7c5069926f75c9bfde9ef43d49423021` | capability gate failed；current round excluded | 0 |
| GPT-image-2 edit | - | deferred；not used or uploaded in current scope | 0 |

当前 roster 精确冻结为 SDXL、FLUX、Qwen 三个 qualification candidates。每 admitted local editor 300；三个均通过时为 900。后续只有在 camera-domain 设计或 Part 5 paired-core 需要扩容时，才建立带版本的新 expansion manifest。

真实 preflight 已修正此前仅看 model card 的结论：当前 Diffusers 存在 `ZImageImg2ImgPipeline`，且 `ss420h` 上的精确 revision 可以在 A6000 48GB 上稳定加载和运行；模型占用约 20.7 GB CUDA memory，峰值约 21.7 GB。接口 gate、独立 raster 和全图去噪 gate 均通过。

但两个 quota=0 pilot anchors、三档 strength 的诊断没有找到满足 strict Part 4 的工作点：`0.45/0.30` 明显改写构图、人物、树木和几何；`0.15` 仍改变实例数量和细部几何。它能保持粗粒度场景语义，却不能稳定满足 source identity/count/relation preservation。因此本轮不进入 16-anchor qualification，也不占 conditional 300。证据保存在 `data/runs/i2i_global/zimage_capability_gate_v1_20260726/`；未来只有 edit-specific checkpoint/conditioning 通过新的 quota=0 gate 才能重新考虑。

### 2.1 Reserve editor candidates

备选只冻结为 reference tier，不改变当前三 editor executable roster，也不预留 quota。完整 machine-readable 记录在：

```text
code/i2i_global_workflow/registries/reserve_editor_candidates_v1.json
```

| Priority | Candidate | Deployment | Part 4 rationale | Primary blocker |
|---:|---|---|---|---|
| 1 | `black-forest-labs/FLUX.2-klein-4B@e7b7dc27f91deacad38e78976d1f2b499d76a294` | local；官方约 13GB VRAM | Apache-2.0，官方 `Flux2KleinPipeline` 明确接收 source image；当前 A6000 可直接做 gate | snapshot 与 16-anchor QA 尚未运行 |
| 2 | `black-forest-labs/FLUX.2-dev@26afe3a78bb242c0a8bb181dcc8937bb16e5c66c` | high-compute local | 32B，官方定位为 state-of-the-art single/multi-reference editing | gated access、非商用 license、多卡/量化 runtime |
| 3 | `stepfun-ai/Step1X-Edit-v1p2@ca85b97fd19f2235dc0d6fd3633d1319f169e149` | high-compute custom runtime | 专门的 reasoning edit 模型，适合验证 source preservation 上限 | 当前 Diffusers 不能 import；strict 模式必须关闭 thinking/reflection，避免内部多候选选择 |
| 4 | BFL API pinned `flux-2-pro` | closed API | 官方当前一代 source-conditioned editing API；不用本地大显存 | source upload、retention/terms、成本与不可完全重放 |

`FLUX.2-klein-4B` 是默认第一替补；换更好设备时优先评估 `FLUX.2-dev`。API 不使用 `preview` slug，正式 collection 只能绑定 pinned model slug、request/response metadata 和 collection window。HiDream-E1.1、OmniGen2、BAGEL-7B-MoT 只留 watchlist，因为 mixed dependencies、通用 any-to-any locality 证据或 custom runtime 风险更高。

任何 reserve activation 都必须新建 versioned roster，先在同一批 16 个 anchors 上做 quota=0 Part 4/5 joint gate；通过前不改变当前 900 上限，不追认旧 diagnostic outputs，不允许 best-of。

## 3. 已冻结 anchor / attempt / lineage 合同

### 3.1 Shared anchors

- 300 个 primary Real anchors被所有 admitted local editors 共享，形成 `300 × N_admitted_editors` 个 primary cells。
- 每个 `anchor × editor` cell 最多贡献一张 accepted image。
- 不要求所有 admitted editors 全部成功的 complete-case 才让单个 cell 入池。
- 所有 admitted editors 自然共同通过的交集另存 `shared_complete_case_panel`，只作配对分析。

### 3.2 Reserve 与 retry

- 最终 detector split 冻结后，另选 300 个 reserve Real anchors；和 primary 使用完全镜像的 `final split × dataset × K64` quota。
- reserve 只能替换同 stratum 的失败 cell。
- 技术 retry 参数保持不变，只增加 attempt index。
- 第一个通过结果计 quota；禁止从多个成功结果中 best-of。
- 保留所有 attempt、failure、request/response 和 replacement chain。

### 3.3 FiveK 与 split

- FiveK 同一 `aXXXX` 只选一个 lineage representative；DNG 和 A-E 变体不独立。
- pilot、primary、reserve 三池 lineage overlap 必须为 0。
- 不采用 upstream split。正式 primary/reserve anchor manifests 等最终 detector split 冻结后重建。

## 4. 已完成的实现与规划产物

代码：

```text
code/i2i_global_workflow/
```

当前 dry-run：

```text
data/runs/i2i_global/qualification_plan_v1/
```

关键结果：

- 输入 population：RAISE 7,822 + FiveK 5,000 = 12,822 independent lineages；
- semantic assignment：K=64；
- pilot anchors：16；
- primary anchors：300；
- reserve anchors：300；
- legacy v1 qualification tasks：16 × 4 = 64（GPT-bound，仅审计）；
- pilot/primary/reserve 两两 lineage overlap=0；
- primary/reserve quota 在 `upstream split × dataset × K64` 上完全一致；
- best-of disabled；split=`pending_split`；
- `ss420h` 616/616 source proxies 存在且 hash 匹配；
- 四个固定 recipe placeholders 已绑定并 hash，但只是 qualification base recipe，不是 pilot 后的正式 canonical recipe；
- SDXL fp16 Diffusers subset（21 files, 6.5G）与 Qwen-Image-Edit-2511 full snapshot（35 files, 54G）已按精确 revision 下载到 `ss420h` 并通过 `hf cache verify`；FLUX.1 Kontext-dev 对账号 `xzp721` 返回 gated access denied，尚未下载；
- 没有启动任何模型/API 图像生成。

输入 hashes：

```text
semantic assignments
deac4077f464ea7aace51cab5857d1f58397b7a9b47b8b5b7fae33d6d78d10c2

source manifest
1298832a49cb9d493aa9d4aba62f151cded99eed80df12ad932fdc1428a335fb
```

当前 planning artifacts：

```text
pilot_anchors.jsonl
primary_anchors.jsonl
reserve_anchors.jsonl
conditioning_packets.jsonl
qualification_tasks.jsonl
plan_audit.json
source_preflight_audit.json
runtime_preflight_audit.json
plan_report.json
```

这些证明 v1 planner 和 source preflight 可工作，但不再是可直接执行的正式合同：v1 tasks 绑定了 GPT editor，primary/reserve quota 又使用 upstream split。source/hash 审计结果继续有效；editor/task/recipe/report 和正式 anchor strata 必须按 local-only roster 与 final detector split 生成 v2。

## 5. Qualification pilot concrete plan

### Stage 1：local access、rights 与 runtime preflight

- SDXL 与 Qwen 精确 snapshots 已部署并校验；先完成两者 quota=0 runtime load/smoke gate；
- FLUX 保持精确 revision 不变，等待账号 `xzp721` 获得 gated repo approval 后下载并校验；
- 验证三者 GPU/VRAM、pipeline class、dtype、依赖和 runtime load；
- 不调用 GPT-image-2，不上传 RAISE/FiveK sources；
- 使用 `editors_local_v2.json` 的三 editor roster；Z-Image capability gate 已失败并从当前 executable candidate set 排除；
- 所有模型运行前保存 runtime/model registry snapshot。

### Stage 2：完成 16 个 conditioning packets

每个 pilot anchor 只有一个 canonical content-preservation intent，所有 admitted editors 共享语义目标；允许 model-specific 固定 adapter/template，但禁止逐图 freeform 调参。packet 至少包含：

- anchor/source hash；
- 要保持的 subject、count、identity、scene、text、relation；
- 不允许增加/删除/替换的语义；
- conditional OCR/face/object-relation QA flags；
- geometry/postprocess contract。

### Stage 3：运行 qualification cells

- 16 anchors × 3 个 local editor candidates = 48 cells；
- quota credit=0；
- 记录请求、响应、seed/control level、latency、cost、failure；
- 不做 best-of；任何探索性候选都保留并明确 `diagnostic_only`。

### Stage 4：证明 global regeneration，而非 passthrough

本地模型使用 runner trace、source-conditioning path、latent/noise/decoder execution 和独立输出 hash 作为 `G=1` 证据，并统一满足：

- 返回独立完整 raster；
- 不使用 client-side source overlay/passthrough；
- 不提供 mask/local ROI；
- 有可审计的 nontrivial full-canvas reconstruction evidence；
- exact model revision 与 collection window 可追溯。

任何 editor 无法证明独立全图重采样时，不进入 strict `i2i_global` manifest。

### Stage 5：paired-source QA 与 recipe freeze

对 48 个 cells 做 100% source-output 人工复核：

- 主体、数量、身份、场景和关系保持；
- 无有意语义增加/删除/替换；
- 全图确有模型重采样；
- 无边框、局部 overlay、源图 passthrough 或只做 conventional processing；
- OCR、人脸、物体关系按条件检查。

每个 editor 只能冻结一个 canonical recipe。pilot 后同时冻结：

- canonical recipe 和 hash；
- retry limit；
- content-preservation rubric；
- disagreement escalation threshold；
- reserve size 是否足够；
- cost/latency/failure baseline。

若某 editor 在 12-20 个 pilot anchors 内无法获得可辩护 recipe，停止该 editor 的正式生成并形成 admission-failure report，不用降低标签标准来凑 300。

## 6. Formal three-editor execution plan

### Stage 0：同步 machine contract 编号

当前 v1 config/plan 的 `part4` 编号与 canonical Part 4 一致，但 editor registry 含 GPT、anchor quotas 依赖 upstream split。最终 detector split 与 local roster 冻结后生成显式 v2 manifests 和 v1→v2 crosswalk，绝不原地改写 v1 hashes。

### Stage 1：冻结生产合同

- pilot admission 通过；
- 每个 admitted local editor 的 canonical recipe、runtime snapshot、rights snapshot 已 hash；
- 最终 detector split 已冻结；v2 300 primary + 300 reserve manifests 不再改写；
- source masters/detector geometry contract 已冻结。

### Stage 2：运行 primary cells

- 对 300 shared anchors 逐 editor 执行固定 recipe；
- 每 cell 首次通过结果计 accepted；
- 所有 attempts 实时追加到 immutable ledger；
- 失败只按冻结 retry 规则处理。

### Stage 3：同-stratum reserve completion

- 未通过 cell 从同 `final split × dataset × K64` 的 preregistered reserve rank 顺序补位；
- 不因输出更好看跳过靠前 reserve；
- replacement 继承该 editor 的 cell quota，不要求其他 editors 同步换 anchor。

### Stage 4：100% QA 与语义 reconciliation

- accepted candidates 100% paired-source QA；
- borderline 100% second review；
- accepted 随机 10% second review；
- 输出语义重新 embedding，对 target strata 做 reconciliation；
- 记录 first-pass failure、after-retry acceptance、failure reason 和 editor 分层统计。

### Stage 5：admission 与 pending split

- 每 admitted editor 300 accepted independent anchor-editor cells；
- 三个 local candidates 全通过时为 900；本轮没有第四 editor conditional tranche；
- shared complete-case 只报告，不作为入池门槛；
- 所有 outputs 标 `pending_split`；
- Part 1 最终 split 冻结后，source 和全部 editor descendants 作为 connected lineage component 一起分配。

## 7. 硬验收条件

- 每个 admitted local editor 有可审计 revision/access/rights/recipe；
- pilot 不计 quota，pilot/primary/reserve lineage overlap=0；
- 每 admitted editor 300 accepted cells；当前三 editor roster 的上限为 900；
- 每 `anchor × editor` quota credit ≤ 1；
- no best-of，所有 attempts/failures retained；
- `S=0` 只在 content-preservation QA 后赋值；
- `G=1` 有 editor-specific full-raster evidence；
- 不使用 GPT/API upload；Z-Image 本轮 capability evidence 只保留为 diagnostic，不进入 strict manifest；
- accepted candidates 100% paired-source QA；
- source、output、retries、replacements 不跨 split；
- 文件、manifest、hash、lineage mismatch 为 0。

## 8. 本 Part 已确认决策与技术阻塞

### P4-C1：pilot 是否精确冻结为 16 anchors

**已确认：精确使用 16 个 quota=0 pilot anchors。** 当前三 editor v2 qualification 为 48 cells；旧 64-task GPT-bound manifest 不直接执行。

### P4-C2：local-only roster

**已确认：当前不使用 GPT-image-2，不上传 source；Z-Image 已完成真实本地 img2img capability test，但因 strict content preservation 失败，本轮 roster 收口为 SDXL、FLUX、Qwen 三个。** Z 的全部测试为 quota=0，不得追认 quota。

### P4-C3：本地模型部署后是否直接进入 pilot

**已确认：本地 snapshots/runtime preflight 后只执行 16-anchor qualification pilot；先交付 recipe/QA/admission report，再开始 formal generation。** 正式 prompt ownership、v2 primary/reserve manifests 和批量 generation 还必须等待最终 detector split。

其余核心口径已经冻结：300 accepted/admitted editor、300 shared primary、300 mirrored reserve、无 complete-case 要求、无 best-of、所有 records pending split。当前下一项工作是 SDXL/Qwen runtime smoke、FLUX gated approval/snapshot，以及 48-cell qualification prompts 和人工 content-preservation QA；不再为凑四模型扩张 roster。
