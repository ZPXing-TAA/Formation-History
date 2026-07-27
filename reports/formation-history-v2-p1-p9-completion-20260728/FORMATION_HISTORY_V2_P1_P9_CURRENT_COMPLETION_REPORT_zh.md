# Formation History v2：P1-P9 当前完成报告

- 日期：2026-07-28
- 当前代码基线：`db00863032a13515c195777d67551777e2078cba`
- 范围：P1-P9 数据准备、两轮 quota-zero pilot、post-pilot freeze、P6 run07、P5/P7/P8 policy-v2 smoke
- 正式生产状态：`not_started / no production admission`

## 1. 结论

P1-P9 的分类定义、v2 schema、1024/896 geometry、dense-label、lineage、attempt ledger、qualification cell 和 quota-zero 隔离已经形成可执行闭环。P2-P9 均有实际 pilot 证据；P5/P6/P7/P8 又完成了新合同或新模型的独立 smoke。

但“工程闭环”不等于“正式数据完成”。截至本报告：

- `quota_credit=1` 正式样本：0。
- production-admitted Part：0/9。
- pilot 或 smoke 产物晋升正式池：0。
- P1 的 embedding、prototype、K64 semantic plan 和 generation-readiness candidate 已完成，但最终 detector split、正式 v2 重处理和批量 generation 仍未授权。
- 当前最接近扩大 qualification 的是 P2、P3 已测 roles、P4 已测 operations、P5 attribute、P6 remove/replace、P8 a2；它们仍不是 production admission。

## 2. 总体完成矩阵

| Part | Formation class | 当前已完成 | 当前结论 | 正式生产缺口 |
|---:|---|---|---|---|
| P1 | `real_camera` | RAISE/FiveK identity、embedding/prototype、K64、K64 review、quota/prompt/task dry-run | 语义与规划层完成 | final split、rights/ownership、v2 master/record 全量重建 |
| P2 | `real_splice` | semantic-instance mask workflow、portable-component gate、4 个第二轮 composite | 可扩大 qualification | independent-root cell yield、完整 pairing/naturalness admission |
| P3 | `text_to_image` | FLUX.2 Klein 可运行/可重放；四种资产 role 4/4 | 已测 roles 可扩大 qualification | 13 rows x 300 正式 collection、3-row holdout、逐 row admission |
| P4 | `i2i_global` | relighting/color-grade 小样本 4/4；风险失败已有 taxonomy | 已测 operations 可扩大 qualification | 高风险 strata、每 cell yield、700-root anchor ownership |
| P5 | `i2i_global_local_semantic` | M/S 分离、E_declared、18 px containment、四 operation pilot、policy-v2 validator | attribute 优先；remove/replace 待扩；add 重做 | 64 roots/cell calibration、真实 policy-v2 qualification、人工 S adjudication |
| P6 | `inpaint_pixel_local` | SD recipes 淘汰；FLUX.1 Fill r3 四操作单例；mask/outside-M/S-candidate 链路 | remove/replace GO-to-qualify；add conditional；attribute r3 NO-GO | 多 root qualification、blinded human、第二 family/容量政策 |
| P7 | `real_background_ai_insert` | clean alpha、shadow/DAG、四 gate 与 N3-N0 状态机 | 当前视觉 recipe NO-GO | 显式 relighting/harmonization、真实 tier qualification |
| P8 | `ai_background_real_insert` | semantic mask、a2 luma-only 2 pass + 1 uncertain、四 tier 状态机 | a2 条件扩大 qualification | portable-component yield、matched plan、lighting/edge 扩测 |
| P9 | `multi_source_composite` | DAG、z-order、visibility、layer replay 和 upstream gate 合同 | 工程 GO，视觉 recipe NO-GO | admitted components、pairing/lighting、组装后视觉 admission |

## 3. 跨 Part 已完成项

### 3.1 数据与语义基础

- 正式 embedding：16,673 x 2,048，失败 0；其中 RAISE 7,822、FiveK 5,000、FODB 3,851。
- semantic-group prototypes：12,965 x 2,048；FODB 3,851 个设备视图聚合为 143 个 scene groups。
- 当前 generation semantic scope 只使用 RAISE + FiveK，共 12,822 units；FODB 不进入 K64 scope，VISION 保持 zero-reference。
- K64 centers、assignments、representatives 和 distributions 已完成；64 个 cluster 均完成 agent interactive visual review。
- 64 x 10 = 640 个 prompt families、12,822 个 dry-run generation tasks 和唯一 seeds 已生成；批量 generation 未启动。
- accepted-core 默认 source mixture 保持经验分布：RAISE/FiveK 约 61%/39%；50/50 只保留为 versioned training/diagnostic alternative。

注意：embedding store 中保留 FODB 是历史 camera-domain 表征与审计事实，不表示 FODB 已进入当前 RAISE/FiveK generation target。

### 3.2 v2 合同

- production master：1024 x 1024 lossless。
- detector view：896 x 896 lossless PNG。
- 最终 resize：1024 -> 896 Lanczos；精确 runtime/wheel/code hash 仍需 Phase 0 pin。
- P5 annotation、`M_causal`、`E_declared`、post-edit `S` 在 1024 空间记账。
- detector boundary `B`：896 空间 `r=1`，得到 3 px band；真实 feather 单列 `transition_band`。
- strict split unit：root 或 connected-lineage component；FiveK 同一 `aXXXX` 的 DNG/TIFF/派生图不得跨 split。
- retry、seed variant、crop、postprocess、re-encode descendants 继承 root split。
- Qwen/VLM：`shadow_only`，无 admission 权限。

### 3.3 已执行证据

| 运行 | 规模 | 作用 |
|---|---:|---|
| 第一轮 P2-P9 pilot | 272 diagnostic records | 验证 lineage/hash/replay/dense layer/DAG，并发现粗糙 mask 与视觉 recipe 问题 |
| 第二轮 P2-P9 pilot | 42 Part outputs、67 attempts、40 Qwen requests | 验证语义 mask、operation-specific editor、placement/lighting 问题 |
| P6 FLUX.1 Fill run07 | 4 model attempts、4 cells、8 ledger rows | 验证 mask-native r3 四操作路径 |
| P5/P7/P8 policy-v2 run01 | 14 fixtures | 验证 containment、freeze provenance、N3-N0 tier 与篡改拒绝 |
| 当前 repo suite | 200 tests passing | schema、validator、runner、audit 和既有 pipeline 回归 |

证据等级限制：两轮 pilot 及 run07 中的 visual pass/fail/uncertain 是 agent/unblinded verdict，不是独立 blinded human gold；它们可以决定 recipe 是否值得继续 qualification，不能直接估计 production yield 或授予 admission。Qwen 结果同样只作 shadow triage。

## 4. P1：真实相机根与语义规划

### 已完成

- RAISE/FiveK root identity、FiveK group identity 和跨 Part lineage 引用可稳定工作。
- embedding、prototype、post-embedding audit 和 v5 registry 已收口。
- RAISE+FiveK K64 centers 使用全部 12,822 semantic units 定义共享语义坐标系；split 只约束 lineage，不把 cluster ID 当作人工真值。
- 64 summaries、empirical quota、640 prompt families、五 generator 的整数 dry-run 分配、seed/retry/lineage 合同已完成。

### 未完成

- 当前 semantic-plan/dry-run split 不能替代最终 quota-bearing detector split。
- OOD camera policy、final root ownership 和 connected-lineage split 尚未一次性冻结。
- P1 的正式 1024 master、896 detector view、v2 record 和 release manifest 尚未全量重建。
- generation readiness 的 `execution_authorization=false`；12,822 tasks 不能直接运行。

### 状态

`semantic preparation complete / formal P1 processing incomplete`

## 5. P2：Real Splice

### 已完成

- 第一轮确认 renderer、partition、replay 能闭合，但无目标 GrabCut 只得到 10/50 视觉接受，已淘汰。
- 第二轮改为先冻结 semantic instance，再用 Grounding DINO + SAM2 proposal 和 matting。
- 8 个 target mask 通过 pilot visual review，4 个满足 portable-component 条件并被用于 composite；4/4 第二轮样本通过。
- 合同已拆分 `mask_machine_pass -> portable_component_pass -> full_sample_pass`，禁止 machine pass 直接晋升。

### 未完成

- 当前 4 个 composite 是选择后的小样本，不能估计 mask 或 full-sample yield。
- 需要按 `Part x producer x operation x recipe` 在 independent roots 上扩大 qualification。
- matched semantic plan、pairing、placement、shadow/edge 和完整视觉门必须逐样本验收。

### 状态

`GO for expanded quota-zero qualification / no production admission`

## 6. P3：Text-to-Image

### 已完成

- FLUX.2 Klein 4B 已验证 1024 输出、固定 seed 重放和单行 capability。
- 第二轮红花瓶、盆栽、空桌面背景、空草坪背景四个资产 role 均通过。
- collection 合同保持 13 model rows x 300 = 3,900；其中 10 rows 进入 train/validation 侧，3 rows 共 900 为 held-out generator assignment。
- holdout assignment 不改变 3,900 collection quota。

### 未完成

- 四个资产 role 不等于完整 P3 scene distribution，也不等于 13 rows 全部 admitted。
- 3,900 正式 outputs 尚未生成；rights、revision、model bundle hash 和逐 row quality gate 尚未闭合。
- prompt ownership 必须等待 final split 冻结。

### 状态

`tested roles GO-to-qualify / formal collection not started`

## 7. P4：Global I2I

### 已完成

- 第一轮 16 roots 中 11 通过，已记录 identity、face、product color 和 artwork drift 风险。
- 第二轮 2 个 `global_relighting` 与 2 个 `global_color_grade` 均通过。
- qualification 已按 operation 分 cell，不能使用 Part 平均 yield 掩盖高风险 strata。
- Set A/Set B 设计冻结为每类 100 shared A + 每 editor 200 B；三个 editor 时每类 700 distinct roots。

### 未完成

- 4 个容易样本不能代表 identity-sensitive、text、product、artwork strata。
- g-resampling gate 阈值、scale target 和正式 anchors/split ownership 未关闭。
- editor/model family 尚未通过 cell-level admission。

### 状态

`tested operations GO-to-qualify / high-risk qualification incomplete`

## 8. P5：Global + Local Semantic Edit

### 已完成

- `M_causal` 与 post-edit actual `S` 已严格分离，禁止 `S := M`。
- 新增 pre-edit `E_declared`：带 asset hash、freeze time 和 provenance，必须早于 edit start。
- containment 固定为 `|S \\ Dilate(E_declared,18)| / max(1,|S|) <= 0.02`，在 1024 空间由 validator 重算。
- 第二轮结果：attribute 2/2、add 0/2、remove 1/2、replace 1/2；总 containment 6/8。
- policy-v2 smoke 的 14 个正负 fixtures 全部符合预期，篡改统计和篡改 tier 会被 validator 拒绝。

### 未完成

- 64 independent roots/cell containment calibration 尚未执行。
- policy-v2 run01 是 synthetic connectivity，不是真实 editor qualification。
- attribute 仍需扩大样本；remove/replace 需要扩大后决定；add 必须重做 envelope/recipe。
- containment 不能替代 operation correctness、atomicity 或人工 S adjudication。

### 状态

`attribute priority candidate / remove-replace unresolved / add recipe NO-GO`

## 9. P6：Mask-Native Inpainting

### 已完成

- SD1.5 inpainting 与 SDXL inpainting 0.1 的现有 recipes 均已明确 `rejected_for_production`；outside-M exact 只能证明 wrapper 工程有效。
- 新 candidate 固定为 `black-forest-labs/FLUX.1-Fill-dev@358293da0354175698b67ec8299acf928313a78a`，pipeline 为 `diffusers.FluxFillPipeline`。
- run07 四个 operation 各运行一个固定 seed、无 best-of：
  - remove：单例视觉结果良好，可扩大 qualification。
  - replace：单例视觉结果良好，可扩大 qualification。
  - add：条件通过，需重点复核 wake/reflection/contact effect support。
  - attribute：仍未达到 cobalt-blue 目标，当前 r3 recipe NO-GO。
- 四个 fresh masks、source eligibility、operation-specific recipes、raw delta `S_candidate`、p60 diagnostic、outside-M restoration 和 hash/ledger 已闭合。

### 未完成

- run07 只有每 operation 一个 root/seed，不能估计 yield。
- 视觉结论是 agent/unblinded review，不是 blinded human gold。
- `S_candidate` 是 RGB delta 定位候选，不是 semantic ground truth。
- 第二个独立 mask-native family 尚未找到或冻结；旧 two-family capacity 条件仍未满足。
- P6 target capacity、cell sample size、minimum yield 和 failure budget尚未冻结。

### 状态

`remove/replace GO-to-qualify; add conditional; attribute r3 NO-GO; no roster admission`

## 10. P7：Real Background + AI Foreground

### 已完成

- clean alpha/matting、独立 shadow layer、无伪造 occlusion hole 和 renderer replay 已验证。
- semantic pairing 与 placement/contact 已冻结为 hard gates。
- relighting/shadow 与 harmonization/edge 决定 N3/N2/N1/N0；run01 覆盖所有 tier 和篡改拒绝。
- core candidate 目标冻结为 N3/N2 = 70%/30%，quota 900 示例为 630/270。

### 未完成

- 第二轮实际 2 个样本均因 studio-lit foreground 与 real background lighting mismatch 失败。
- RGB/luma gain 不能替代显式 relighting/harmonization。
- run01 只验证状态机，没有运行真实 composite；尚无 tier yield。

### 状态

`workflow contract GO / current visual recipe NO-GO`

## 11. P8：AI Background + Real Foreground

### 已完成

- 无目标 GrabCut 已淘汰；real foreground 必须经过 semantic mask 和 portable-component admission。
- per-channel RGB matching 因绿色污染被淘汰。
- luma-only a2 小样本为 2 pass、1 uncertain，可作为下一轮 qualification candidate。
- 与 P7 共用 hard gates、N3-N0 tier 和 matched semantic-plan quota 合同。

### 未完成

- 3 个样本不能确定 yield，luma-only 也不是 frozen production recipe。
- 真实 donor 与 AI background 必须先按 shared semantic plan 配对，role swap 本身不构成 controlled contrast。
- mask、placement/contact、lighting、edge 四层需要在 independent roots 上扩大。

### 状态

`conditional GO for a2 qualification / no production admission`

## 12. P9：Multi-Source Composite

### 已完成

- 第一轮 50 units 的 DAG、27 topology cells、acyclic、visibility、hash 和 replay 全部闭合。
- 第二轮只消费当轮 mask-gate 组件，逐层 mask/shadow/DAG/replay 仍闭合。
- 合同现在要求每个 component 先取得 portable-component admission，并在最终组装后重新做完整视觉 admission。

### 未完成

- 第一轮 0/50 视觉通过；第二轮 1/1 仍因 semantic pairing 与 mixed lighting 失败。
- 当前没有足够 admitted P2/P7/P8 components 供 P9 正式组装。
- placement、contact、occlusion topology、lighting/harmonization 需要逐层和全图双重验收。

### 状态

`DAG/replay engineering GO / visual production blocked by upstream admission`

## 13. 当前开放阻塞

1. Phase 0：resample implementation/wheel/container/code hash pin。
2. `g_resampling_gate_v1` 三个阈值和共同可达 scale-factor target distribution。
3. OOD camera dataset/rights/workflow policy，以及最终 root/connected-lineage detector split。
4. postprocess holdout 的最终记录表达与 codec shortcut intervention。
5. `DEC-YIELD-001`：每个 qualification cell 的样本量、最低 yield 和 failure budget。
6. P5 每 cell 64-root containment calibration。
7. P6 第二 family 或显式版本化容量政策。
8. P7 relighting/harmonization recipe；P9 admitted upstream components。
9. 独立、blinded human gold 与 VLM review policy；当前默认仍为 100% human admission。
10. caption-only、semantic-embedding、low-resolution RGB 三类 shortcut probe 的模型、阈值与 mitigation rule。

## 14. 推荐推进顺序

1. 关闭 Phase 0 的 geometry/runtime/split blockers，冻结正式 root ownership。
2. 扩大 P2/P3/P4 的 operation/role cells；同步执行 P5 attribute、remove、replace qualification 和 64-root containment calibration。
3. 扩大 P6 remove/replace/add；为 attribute 建新 recipe cell；同时决定第二 family/容量政策。
4. 为 P7 建显式 relighting/harmonization，再与 P8 a2 在 matched semantic strata 上联合 qualification。
5. 只在 P2/P7/P8 portable components admitted 后启动 P9 qualification。
6. 冻结 cell yield、人工审计、shortcut probes 和 primary/reserve manifests 后，才允许创建 `quota_credit=1` production manifests。

## 15. 关键目录

```text
P1 embedding/prototype/registry:
/data0/xzp/dataset/formation-history-derived/semantic-jpeg-proxy-v2/finalization-v1-20260725

P1 RAISE+FiveK K64 semantic plan:
/data0/xzp/dataset/formation-history-derived/semantic-jpeg-proxy-v2/finalization-v1-20260725/semantic-plan/raise-fivek-all-k64-v1

P1 generation-readiness candidate:
/data0/xzp/dataset/formation-history-derived/semantic-jpeg-proxy-v2/finalization-v1-20260725/generation-readiness/raise-fivek-k64-v1-candidate-external-ood

P2-P9 first pilot:
/data0/xzp/dataset/formation-history-v2-pilots/p2-p9-pilot-v1-20260726

P2-P9 second pilot:
/data0/xzp/dataset/formation-history-v2-pilots/p2-p9-pilot-v2-20260727

P6 latest r3 smoke:
/data0/xzp/dataset/formation-history-v2-qualification/p6-flux1-fill-operation-r3-smoke-v1-20260728-run07

P5/P7/P8 latest policy-v2 smoke:
/data0/xzp/dataset/formation-history-v2-qualification/p5-p7-p8-policy-v2-smoke-v1-20260728-run01
```

## 16. 最终判定

当前可以说完成的是：P1-P9 的 concrete execution framework、两轮先行验证、失败 taxonomy、post-pilot policy freeze，以及 P5/P6/P7/P8 的后续 smoke 收口。

当前不能说完成的是：P1-P9 的正式数据生产、cell admission、最终 split、quota-bearing manifests 和 release audit。

因此项目状态应写为：

```text
P1-P9 planning/contracts: complete
quota-zero pilot and smoke phase: complete for the current round
production qualification: partial and operation-specific
formal quota-bearing production: not started
release readiness: blocked
```
