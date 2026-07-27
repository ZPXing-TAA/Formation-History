# Formation History v2：P1-P9 最新一轮 NO-GO 报告

- 日期：2026-07-28
- 代码基线：`db00863032a13515c195777d67551777e2078cba`
- 口径：每个 Part 只引用其最新一次执行记录、结果和图片，不复述更早 pilot/run。
- 边界：所有现有执行均为 `quota_credit=0`；本报告不晋升任何 pilot、smoke 或 synthetic fixture。

## 1. “最新一轮”的定义

| Part | 本报告采用的最新执行 |
|---|---|
| P1 | 当前 K64 semantic/generation-readiness 冻结快照 |
| P2/P3/P4/P9 | `p2-p9-pilot-v2-20260727` |
| P5/P7/P8 | `p5-p7-p8-policy-v2-smoke-v1-20260728-run01` |
| P6 | `p6-flux1-fill-operation-r3-smoke-v1-20260728-run07` |
| Qwen/VLM | pilot-v2 的最新 40 条实际请求及人工对照 |

P5/P7/P8 的最新 run01 只验证 synthetic workflow connectivity，没有运行真实 editor/compositing。因此这三个 Part 的最新结论只能是“工程合同可运行、科学/生产准入未评估”，不能借用更早视觉结果补写 recipe yield。

## 2. 当前总判断

```text
quota-bearing production: NO-GO
formal release: NO-GO
pilot/smoke promotion: NO-GO
automatic VLM admission: NO-GO
```

| Part | 最新一轮结果 | 当前 NO-GO |
|---|---|---|
| P1 | K64 与 generation dry-run 已形成 | 正式 processing；执行 dry-run tasks |
| P2 | 4/4 human pass | 从 4 个样本直接准入生产 |
| P3 | 4/4 tested roles pass | 外推完整 13 model rows；正式 3,900 collection |
| P4 | 4/4 tested operations pass | 外推 identity/text/product/artwork 等未测 strata |
| P5 | 14 synthetic fixtures 按预期，workflow GO | scientific/production admission；宣称完成 64 roots/cell |
| P6 | r3 四操作各 1 个 attempt | attribute-r3；正式生产；非 mask-native 模型冒充 strict P6 |
| P7 | synthetic N3/N2/N1/N0 状态机通过 | scientific/production admission；把 synthetic tier 当视觉 qualification |
| P8 | synthetic N3/N2/N1/N0 状态机通过 | scientific/production admission；把 synthetic tier 当视觉 qualification |
| P9 | 1/1 visual fail | 当前 pairing + mixed-lighting；DAG pass 直接当视觉 pass |

## 3. 项目与合同级 NO-GO

以下是当前冻结状态，不属于某个历史 pilot：

| ID | NO-GO 项 | 解除条件 |
|---|---|---|
| NG-CUR-01 | 启动任何 `quota_credit=1` 正式生产 | final split、cell admission、yield 和 Phase 0 blockers 全部关闭 |
| NG-CUR-02 | 晋升任意 pilot/smoke/synthetic 产物 | 从 frozen split/lineage 下重新 qualification/production |
| NG-CUR-03 | final split 前冻结 prompt/source ownership 或 batch generation | final split 与 ownership 一次性冻结 |
| NG-CUR-04 | best-of、静默换 seed、只保留最佳 attempt | 固定 task/seed，保留全部 attempts |
| NG-CUR-05 | root、pixel 或 connected-lineage descendant 跨 split | descendants 必须继承 root split |
| NG-CUR-06 | 用 Part/model 平均 yield 准入所有 cells | 按 `Part x producer/model x operation x recipe` 独立 qualification |
| NG-CUR-07 | primary detector view 使用有损编码 | 固定 896 x 896 lossless PNG |
| NG-CUR-08 | 在 896 detector canvas 创作 P5/P6 mask | 在 1024 production canvas 标注后固定派生 |
| NG-CUR-09 | 自由选择 resize interpolation | image Lanczos、hard label nearest、soft map bilinear |
| NG-CUR-10 | 用 `quota_credit` 选择 detector-ready profile | 由 detector-facing `sample_role` 决定 profile obligation |
| NG-CUR-11 | detector 读取 prompt、mask、path、model 或 provenance sidecar | detector 只读取获准 detector view 与 labels |
| NG-CUR-12 | 用占位值补造未知 provenance/dense labels | 保持 gap/unknown，重新审计或重建记录 |

## 4. 最新 Qwen/VLM NO-GO

最新实际对照为 40/40 请求完成、parse/runtime failure 0；exact agreement 为 30/40（75%），人工 fail/uncertain 检出为 14/24（58.3%）。其中 placement non-pass 检出为 0/4，gold 校准为 3/9 exact、0/6 non-pass 检出。

因此当前明确 NO-GO：

- Qwen/VLM machine pass 自动 admission。
- 用 machine pass 降低人工复核比例。
- 由 Qwen 负责 placement admission。
- 将 replay/hash/DAG/geometry pass 当作视觉 pass。

Qwen 当前只能保持 `unvalidated + shadow_only`，用于失败码、排序和人工分流。

## 5. P1 最新一轮

### 最新证据

<img src="assets/latest/p1_k64_review_clusters_00_03.png" width="820" alt="P1 K64 clusters 00-03 review contact sheet">

该快照展示 K64 semantic review 的实际 cluster 资产。它证明语义盘点、embedding/prototype 与 machine summary 已形成，不证明 final split、rights、prompt ownership 或正式 generation authorization 已闭合。

### 当前 NO-GO

- **NG-P1-01：正式 P1 v2 processing。** final split、rights/ownership 和全量 v2 records 尚未闭合。
- **NG-P1-02：执行 12,822 个 dry-run generation tasks。** 当前仍为 `execution_authorization=false`。

RAISE/FiveK 的 real-camera class、embedding、prototype 和 K64 semantic plan 本身不是 NO-GO。

## 6. P2 最新一轮

### 最新结果

- 规模：4 个实际 P2 outputs。
- semantic instance/matting component 与 renderer replay：4/4。
- human visual：4 pass / 0 fail / 0 uncertain。
- 8 个 semantic masks 人工通过，但只有 4/8 满足 portable-component eligibility 并被消费。

<img src="assets/latest/p2_round2_semantic_mask_review.png" width="470" alt="P2 latest semantic-instance mask review">

最新流程是 `semantic instance freeze -> grounded proposal/SAM2 -> matting -> human component admission`。图中同时呈现目标实例、mask/alpha 与 review 状态。

### 当前 NO-GO

- **NG-P2-01：从 4 个通过样本直接授予 production admission。** 当前只支持扩大 qualification。
- **NG-P2-02：machine mask pass 直接授予 portable-component pass。** eligibility 与人工 semantic completeness 仍是独立门。

最新一轮没有 P2 recipe 被视觉淘汰。

## 7. P3 最新一轮

### 最新结果

- FLUX.2 Klein 4B 的红花瓶、盆栽、空桌面、空草坪四个 asset roles：4/4 human pass。
- render hash 与 geometry：4/4。

<img src="assets/latest/p3_tested_role_flux2klein.png" width="520" alt="P3 latest tested FLUX.2 Klein role">

### 当前 NO-GO

- **NG-P3-01：由四个 asset roles 外推完整 P3 distribution。** 当前没有覆盖完整 scene/role 分布。
- **NG-P3-02：启动 13 x 300 正式 collection。** rights/model hashes、3-row holdout、final prompt ownership 与 final split 尚未闭合。

四个已测 roles 本身是 GO-to-qualify，不是 recipe NO-GO。

## 8. P4 最新一轮

### 最新结果

- `global_relighting`：2/2 human pass。
- `global_color_grade`：2/2 human pass。
- 四例均保持主体、计数、几何与构图。

<img src="assets/latest/p4_round2_source_output_contact_sheet.png" width="760" alt="P4 latest source output contact sheet">

contact sheet 从左到右展示 source/output：玫瑰与摄影者为 relighting，钟与汽车为 color grade。

### 当前 NO-GO

- **NG-P4-01：用 4/4 容易样本准入全部 P4。** identity-sensitive、text、product、artwork 等高风险 strata 未在最新一轮评价。
- **NG-P4-02：合并两个 operation 的 yield/admission。** relighting 与 color grade 必须保持独立 cells。

最新一轮没有已测 P4 recipe 被淘汰；两类 operation 均为 GO-to-qualify。

## 9. P5 最新一轮

### 最新结果

最新 run01 只运行 synthetic policy fixtures：valid 10、expected-invalid 4，14/14 均命中预期；没有运行真实 editor，没有产生 human visual recipe verdict。

| `E_declared` | `S_actual`（pass fixture） | `S_outside`（over-threshold fixture） |
|---|---|---|
| <img src="assets/latest/p5_E_declared.png" width="250" alt="P5 declared effect support"> | <img src="assets/latest/p5_S_actual.png" width="250" alt="P5 actual semantic support pass fixture"> | <img src="assets/latest/p5_S_outside.png" width="250" alt="P5 semantic support outside declared effect fixture"> |

左图是 edit 前冻结的 effect support；中图完全落在 18 px tolerance 内，重算 fraction 为 0；右图位于声明区域外，重算 fraction 为 1.0，因此合法记录为 diagnostic reject。三图都是 synthetic contract fixtures，不是 editor 视觉样本。

### 当前 NO-GO

- **NG-P5-01：从 run01 推导 scientific/production admission。** 本轮明确 `not evaluated`。
- **NG-P5-02：宣称 64 independent roots/cell calibration 已完成。** 当前状态仍为 `incomplete`。
- **NG-P5-03：让 containment 替代 operation correctness 或人工 `S` adjudication。** run01 只证明 validator 能重算几何关系。
- **NG-P5-04：接受篡改 containment 统计或 edit 后冻结的 `E_declared`。** 两类 fixture 均被 validator 按预期拒绝。

由于最新一轮没有跑真实 editor，本报告不对任何 P5 operation recipe 给出新的视觉淘汰或 yield 结论。

## 10. P6 最新一轮

### 最新结果

模型为 `black-forest-labs/FLUX.1-Fill-dev@358293da0354175698b67ec8299acf928313a78a`，四操作各一个固定 seed attempt。

| Operation | run07/r3 最新判断 |
|---|---|
| attribute_modify | 花冠较保形，但仍为粉/洋红色，未达到 cobalt blue；NO-GO recipe as tested |
| entity_remove | 鸟与接触区域成功移除；GO 扩大 quota-zero qualification |
| entity_replace | dog -> fox 基本合理；GO 扩大 quota-zero qualification |
| entity_add | 红色小船位置/尺度合理，wake/reflection 弱；conditional GO |

<img src="assets/latest/p6_flux_r3_run07_contact_sheet.png" width="760" alt="P6 latest run07 r3 four-operation contact sheet">

**attribute 最新对照**

| Source | r3 output |
|---|---|
| <img src="assets/latest/p6_r3_attribute_source.png" width="390" alt="P6 r3 attribute source"> | <img src="assets/latest/p6_r3_attribute_failed_output.png" width="390" alt="P6 r3 attribute output"> |

### 当前 NO-GO

- **NG-P6-01：`p6-flux1-fill-attribute-color-constrained-r3`。** 单例没有实现核心颜色目标；只否定该 r3 recipe/attempt，不否定 FLUX.1 Fill 或 attribute class。
- **NG-P6-02：由四个单 seed attempts 授予 production admission。** 没有 yield、multi-root、multi-seed 或 blinded human gold。
- **NG-P6-03：把非 mask-native FLUX 模型列为 strict P6。** Kontext、FLUX.2 与 Klein 当前不原生消费 `mask_image`；outside-M restore wrapper 不能改变输入合同。
- **NG-P6-04：只有一个已审计 mask-native family 时启动正式 roster。** run07 没有发现第二个独立、官方、高可信且当前可运行的 mask-native FLUX family。

## 11. P7 最新一轮

### 最新结果

run01 只验证 synthetic N3/N2/N1/N0 状态机：四个 tier 记录与一个 tampered-tier expected-fail 均按预期；没有运行真实 compositing、relighting、shadow integration 或人工视觉 review。

### 当前 NO-GO

- **NG-P7-01：从 synthetic tier-state connectivity 推导 P7 recipe admission。** 本轮没有评价任何真实 compositor。
- **NG-P7-02：将 N1 或 N0 填入 core quota。** N1 只能是 diagnostic non-quota，N0 是 hard reject。
- **NG-P7-03：宣称 70/30 production mixture 已验证。** run01 只验证 630/270 整数合同，没有按该比例生成样本。

最新一轮没有生成可用于判断 naturalness 的 P7 图像，因此本节不放旧轮次视觉图。

## 12. P8 最新一轮

### 最新结果

run01 只验证 synthetic N3/N2/N1/N0 状态机：四个 tier 记录与一个 tampered-tier expected-fail 均按预期；没有运行真实 compositing/harmonization 或人工视觉 review。

### 当前 NO-GO

- **NG-P8-01：从 synthetic tier-state connectivity 推导 P8 recipe admission。** 本轮没有评价真实 placement/harmonization。
- **NG-P8-02：将 N1 或 N0 填入 core quota。** N1 只能是 diagnostic non-quota，N0 是 hard reject。
- **NG-P8-03：宣称 70/30 production mixture 已验证。** run01 只验证整数计划。

最新一轮没有生成可用于判断 naturalness 的 P8 图像，因此本节不放旧轮次视觉图。

## 13. P9 最新一轮

### 最新结果

- 规模：1 个 multi-source composite。
- visibility DAG、per-layer replay、shadow accounting：1/1 machine pass。
- human visual：0 pass / 1 fail。
- 失败码：`SEMANTIC_PAIR_MISMATCH`、`LIGHTING_MISMATCH`。

<img src="assets/latest/p9_round2_pairing_lighting_failure.png" width="720" alt="P9 latest pairing and mixed-lighting failure">

### 当前 NO-GO

- **NG-P9-01：当前 component pairing + mixed-lighting recipe。** 盆栽/草坪 pairing 与混合 lighting 未通过人工视觉判断。
- **NG-P9-02：DAG/replay pass 直接授予 full-sample pass。** 工程闭合不证明 semantic pairing、contact、lighting 与完整 naturalness。
- **NG-P9-03：消费只有 machine mask pass 的上游 component。** P9 必须消费已取得 portable-component admission 的上游资产，并在最终画面重新验收。

P9 的 DAG、z-order、visibility accounting 和 layer replay framework 本身不是 NO-GO。

## 14. 本轮未被判为 NO-GO 的路径

| Part | 当前可继续动作 |
|---|---|
| P2 | 现有 semantic-instance/matting 路径扩大 qualification |
| P3 | 四个已测 asset roles 扩大 qualification |
| P4 | relighting、color-grade 分 cell 扩大 qualification |
| P5 | 先执行真实 policy-v2 editor qualification与 64 roots/cell calibration；最新 run 不评价具体 operation recipe |
| P6 | r3 remove/replace 扩大 quota-zero qualification；add 条件扩测 |
| P7/P8 | 用真实 composite 验证 N3-N0 policy；最新 run 只证明状态机连通 |
| P9 | 保留 DAG/replay 工程骨架，更换已准入 component、pairing 与 lighting recipe 后重测 |

## 15. 最终结论

最新一轮支持的是继续 qualification，而不是启动生产。当前唯一在最新视觉 run 中被明确淘汰的具体生成 recipe 是 P6 `attribute-color-constrained-r3` 与 P9 当前 pairing/mixed-lighting 组合；P1/P2/P3/P4 的 NO-GO 是生产准备度不足，P5/P7/P8 的 NO-GO 是最新工程 smoke 没有执行科学/视觉 admission，不能把 workflow GO 外推成 recipe GO。
