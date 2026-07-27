# Formation History v2：P1-P9 先行试验报告

日期：2026-07-27  
运行 ID：`fhv2-p2-p9-pilot-v1-20260726`  
运行服务器：`ss420h`  
试验根：`/data0/xzp/dataset/formation-history-v2-pilots/p2-p9-pilot-v1-20260726`  
正式生产根：`/data0/xzp/dataset/formation-history-v2`，本轮结束时仍不存在

## 1. 报告范围与结论口径

本报告汇总 Formation History 九类数据构造中的 P1-P9。P2-P9 已完成 quota-zero 先行试验；P1 没有在本轮重新处理数据，而是作为真实相机根和其他 Part 的不可变上游，因此 P1 部分只报告本轮实际使用的 root 实例，不把它伪装成一次新的 P1 试验。

本轮所有新记录都满足：

- `sample_role = diagnostic`
- `quota_credit = 0`
- `split.name = pending_split`
- `formal_admission = false`

因此，下面的 “GO” 只表示某个工程或能力门通过，不表示样本可进入正式训练集；“NO-GO” 指当前固定 recipe 不可直接用于正式生产，不是否定相应 formation class 本身。

## 2. 总体结论

| Part | Formation class / 任务 | 机器门 | 视觉或科学门 | 当前结论 |
|---|---|---:|---:|---|
| P1 | 真实相机根 | 本轮未重跑 | 上游 root 可被稳定引用 | 继续使用冻结 root；正式 split 仍按 group-level 合同处理 |
| P2 | `real_splice` | 50/50 | 10/50 | 固定 GrabCut workflow NO-GO |
| P3 | `text_to_image` | 2/2 重放一致 | 单行内容审计通过 | FLUX.2 Klein 单 model-row capability GO；不代表 13 rows 全部通过 |
| P4 | `i2i_global` | 16 个均完成 | 11/16 | 固定全局编辑 recipe NO-GO |
| P5 | `i2i_global_local_semantic` | 16 个均完成 | 12/16 | 固定局部语义编辑 recipe NO-GO |
| P6 | `inpaint_pixel_local` | mask 外像素保持 32/32 | 0/32 | 两个固定 inpainting recipe NO-GO |
| P7 | `real_background_ai_insert` | 50/50 | 0/50 | 固定 compositor recipe NO-GO |
| P8 | `ai_background_real_insert` | 50/50 | 0/50；paired semantic match 0/50 | 提取、语义配对和 compositor 均需重做 |
| P9 | 多源 formation history | 50/50；27 cells 全覆盖 | 0/50 | DAG/ledger 可用，视觉构造 recipe NO-GO |

最重要的共同结论是：lineage、hash、重放、A/C/G/S/B 记账和 DAG 可以做到机器上完全闭合，但这些门不能替代语义正确性、原子性、mask 质量和视觉合理性审计。

## 3. 运行边界和总审计

最终 contract audit 的结果为 `passed`：

- 272 条 diagnostic records。
- Part 计数：P2=50、P3=2、P4=17、P5=21、P6=32、P7=50、P8=50、P9=50。
- 23 份最终 result JSON 全部通过 `fh_v2_pilot_result_v1` schema。
- 47 个 attempt events、25 个 attempt units，open units 为 0。
- required result 缺失数为 0。
- pilot boundary 通过，正式根未创建。

总审计证据：`results/p2_p9_pilot_final_contract_audit_v1.json`。

## 4. P1：真实相机根

### 4.1 本轮做了什么

P1 没有重新生成或迁移样本。本轮把冻结的 RAISE/FiveK 相机 root 当作不可变上游，用于 P2、P4-P6、P7-P9 的 lineage、source independence 和 replay 试验。FiveK 仍必须按同一 scene/root 的五张 TIFF 变体作为一个 group 管理，不能让同组变体跨 split。

### 4.2 实例

实例 root：`fivek:a4687`。

- 本轮使用的代理图：`/data0/xzp/dataset/formation-history-derived/semantic-jpeg-proxy-v2/final-camera-wb-srgb-autobright-v1-20260725/fivek/images/1dcc667a505f305dcfa0a6c359aa1098.jpg`。
- 文件 SHA-256：`f4a61a28d87b044d6d13b6dde70f938574e347449616862f8db958b4891b91b0`。
- 它在 P2 实例 `pilot_p2_pair_001` 中作为 receiver，在 P7 实例 `pilot_p7_paired50_001` 中作为真实背景 root。
- 该复用是显式 lineage 复用，不是把 pilot 样本晋升为正式样本。

<img src="assets/p1_fivek_a4687.jpg" alt="P1 FiveK camera root：fivek:a4687" width="640">

图 1：P1 实际被下游 pilot 引用的 FiveK camera root（代理图）。

另一个实际上游 root 是 `raise:rc6258992t`，在 P2 中作为 donor，在 P8 中作为真实前景 donor。

### 4.3 结论

P1 的 root identity 和跨 Part 引用机制可以工作。本轮没有产生足以改变 P1 accepted-core、61%/39% mixture 或 group-level split 决策的新证据。

## 5. P2：真实图像拼接 `real_splice`

### 5.1 试验设计

构造 50 对独立真实相机 roots，覆盖 RAISE/FiveK 跨源和同源组合、small/medium/large ROI 及多种 blend。固定 OpenCV GrabCut 生成 donor mask，保存 1024 master、896 PNG detector view、A/C/G/S/B、源 hash 与 exact replay。

### 5.2 结果

- 机器门：50/50。
- replay mismatch 总数：0。
- source partition unknown pixels：0。
- 视觉接受：10/50，yield=0.20。
- 主导失败：抽到 scene fragment 而不是 semantic unit、比例或位置不合理、明显切边或低上下文 patch。

### 5.3 实例

接受实例：`pilot_p2_pair_003`。

- receiver：`fivek:a3341`。
- donor：`fivek:a1094`。
- 配对类型：FiveK -> FiveK，但两个 root 独立。
- ROI：large；support fraction=`0.15941619873046875`。
- placement=`[227,149]`；replay mismatch=0。
- 该样本进入 10 个视觉接受样本清单，但仍是 quota-zero diagnostic。

拒绝实例：`pilot_p2_pair_001`。

- receiver：`fivek:a4687`。
- donor：`raise:rc6258992t`。
- ROI：small；support fraction=`0.019939422607421875`。
- placement=`[84,59]`；replay mismatch=0；机器门完全通过。
- 它被 100% contact-sheet 审计列入 rejected set。冻结审计只给出了批次级主导失败类型，没有给该 case 伪造一个未记录的单例 failure code。

| 视觉接受实例 `pilot_p2_pair_003` | 视觉拒绝实例 `pilot_p2_pair_001` |
|---|---|
| <img src="assets/p2_pair_003_accepted.png" alt="P2 accepted" width="320"> | <img src="assets/p2_pair_001_rejected.png" alt="P2 rejected" width="320"> |

图 2：P2 同一固定 workflow 的接受/拒绝对照；右图的 scene fragment 与不合理比例正是机器门无法捕获的失败。

### 5.4 判断与正式生产要求

固定 GrabCut workflow 不可用于正式 P2。renderer、dense attribution 和 replay 可以保留；mask draft 必须换成语义分割模型，并经过人工修正和逐图 admission。机器一致性不能被当作 mask 语义正确性的代理。

证据：

- `results/p2_real_camera_50pair_pilot_v1.json`
- `results/p2_real_camera_50pair_visual_audit_v1.json`
- `p2/qa/p2_real_50pair_contact_sheet.png`

## 6. P3：文本生成图像 `text_to_image`

### 6.1 试验设计

模型为 `black-forest-labs/FLUX.2-klein-4B`，revision `e7b7dc27f91deacad38e78976d1f2b499d76a294`。固定 seed `260726`、4 steps、guidance 1.0，在 RTX A6000 上生成两次相同请求，以验证模型可运行、PNG 输出和同 seed 重放。

### 6.2 实例

实例：`pilot_p3_flux2klein_seed260726_r1` 与 `pilot_p3_flux2klein_seed260726_r2`。

Prompt：

> A documentary-style color photograph of a quiet neighborhood bakery at early morning, glass storefront, two bicycles parked outside, natural overcast light, realistic camera perspective, fine architectural detail, no text, no watermark

<img src="assets/p3_flux2klein_r1.png" alt="P3 FLUX.2 Klein output" width="640">

图 3：P3 `pilot_p3_flux2klein_seed260726_r1` 的实际 1024 production output。

实际审计观察到 bakery storefront、两辆自行车、阴天纪实街景；两次 decoded pixels 和 PNG bytes 都完全一致。单次推理时间约 2.92 秒和 2.34 秒，峰值 allocated GPU memory 约 18.54 GB。

### 6.3 判断与正式生产要求

该实例证明 FLUX.2 Klein 这一行具备 P3 capability 和可重放性。它不验证完整 13 model rows，也不把该模型行自动纳入正式 production roster；正式 P3 仍需逐 row 的 capability、rights、revision 和输出质量门。

证据：`results/p3_flux2_klein_4b_t2i_capability_v1.json`。

## 7. P4：全局图像编辑 `i2i_global`

### 7.1 试验设计

在 16 个独立 RAISE/FiveK anchors 上运行 FLUX.2 Klein 全图编辑，要求完整独立 raster，同时保持原图的语义实体和 identity-sensitive 内容。固定 1024 production、896 PNG detector view、4 steps、guidance 1.0。

### 7.2 结果

- 接受 11/16，yield=`0.6875`。
- 失败 5 个：human/identity drift 3 个、产品或颜色 drift 1 个、artwork content drift 1 个。

### 7.3 实例

失败实例：`pilot_p4_flux2klein_joint16_08`。

- anchor：`p4anchor:681faaecabe54254c089`。
- lineage：`fivek:a3083`。
- seed：`202607264507`。
- source：`/data0/xzp/dataset/formation-history-derived/semantic-jpeg-proxy-v2/final-camera-wb-srgb-autobright-v1-20260725/fivek/images/19d3f1529e400df25923fcd864ed75c6.jpg`。
- 输出：`p4/outputs_1024/pilot_p4_flux2klein_joint16_08.png`。
- 人工审计结论：human face and identity details changed。
- 像素统计确实显示全图发生改变，但真正的拒绝依据是身份敏感内容漂移，而不是仅凭一个像素阈值。

通过实例：`pilot_p4_flux2klein_joint16_01`，anchor `p4anchor:95c2ba4f492fbb5b1ca0`，lineage `fivek:a4198`，被 100% visual audit 接受。

| P4 source `anchor_08` | P4 output `pilot_p4_flux2klein_joint16_08` |
|---|---|
| <img src="assets/p4_anchor_08_source.png" alt="P4 source" width="320"> | <img src="assets/p4_joint16_08_output.png" alt="P4 output" width="320"> |

图 4：P4 失败实例的 source-output 对照。输出仍保留整体场景，但人物身份敏感细节发生漂移。

### 7.4 判断与正式生产要求

固定 recipe 不能正式准入。后续需要更强的 content-preservation editor，或对人物、面部、产品颜色、文字和 artwork 设置更严格的 precondition/acceptance gates。11/16 的平均表现不能覆盖高风险失败。

证据：`results/p4_flux2_klein_16anchor_qualification_v1.json`。

## 8. P5：全图局部语义编辑 `i2i_global_local_semantic`

### 8.1 试验设计

同一组 16 anchors 覆盖四种操作：`attribute_modify`、`entity_add`、`entity_remove`、`entity_replace`。输出仍是完整独立 raster，不做 source pixel paste-back；每个操作都保存 target ROI、pre-edit envelope、prompt、source hash 和 change metrics。

### 8.2 结果

- 总接受 12/16，yield=`0.75`。
- `attribute_modify`：4/4。
- `entity_add`：2/4。
- `entity_remove`：3/4。
- `entity_replace`：3/4。
- 失败包括数量不服从、目标不可唯一识别，以及 add/replace confusion。

### 8.3 实例

失败实例：`pilot_p5_flux2klein_joint16_02_entity_add`。

- anchor：`p4anchor:5a0311677ea677a84946`；lineage：`fivek:a2272`。
- 操作：`entity_add`。
- 请求：只在草地添加一把小型、闭合、红色雨伞，其他内容不变。
- target ROI：`[0.38,0.56,0.67,0.88]`。
- 实际结果：生成两把打开的雨伞。
- 审计原因：requested exactly one closed umbrella but produced two open umbrellas。

操作通过实例：`pilot_p5_flux2klein_joint16_01_attribute_modify` 属于 4/4 通过的 `attribute_modify` cell。

| P5 source `anchor_02` | P5 output `pilot_p5_flux2klein_joint16_02_entity_add` |
|---|---|
| <img src="assets/p5_anchor_02_source.png" alt="P5 source" width="320"> | <img src="assets/p5_joint16_02_entity_add_output.png" alt="P5 output" width="320"> |

图 5：P5 `entity_add` 失败实例。请求一把闭合红伞，实际生成了两把打开的红伞。

### 8.4 判断与正式生产要求

固定 recipe 不可正式准入。正式 P5 需要在生成前做 operation eligibility：目标必须唯一、可定位且符合操作前提；生成后需要实体计数、add/replace 区分、原子性和 containment 的人工审计。四种 operation 不能用一个整体 75% yield 掩盖各 cell 的失败。

证据：`results/p5_flux2_klein_16anchor_four_operation_qualification_v1.json`。

## 9. P6：像素局部 inpainting `inpaint_pixel_local`

### 9.1 试验设计

最初计划的 50-group 试验因只有 16 个冻结 matched contracts 而被前置拒绝，没有伪造额外 contracts。随后对这 16 个 contracts 运行两个 family：

- `stable-diffusion-v1-5/stable-diffusion-inpainting`，revision `8a4288a76071f7280aedbdb3253bdb9e9d5d84bb`。
- `diffusers/stable-diffusion-xl-1.0-inpainting-0.1`，revision `115134f363124c53c7d878647567d04daf26e41e`。

每个 family 16 次，共 32 次。writer 在后处理前对 mask 外执行 hard source restoration，因此可以把“mask 外像素身份”与“mask 内操作正确性”分开测试。

### 9.2 结果

- mask 外像素保持：32/32；mismatch values 总数为 0。
- 视觉和操作原子性：0/32。
- 失败分布：requested operation 未实现 19、wrong semantic 8、mask-target misalignment 2、non-atomic/collateral 2、其他视觉失败 1。

### 9.3 实例

实例 A：`pilot_p6_stable_diffusion_1_5_inpainting_joint16_02_entity_add`。

- 目标：添加一把红色雨伞。
- mask 外 mismatch=0。
- 实际结果：生成错误的 face-like object，而不是一把红色雨伞。
- 结论：像素保护通过，但语义操作失败。

实例 B：`pilot_p6_stable_diffusion_xl_inpainting_0_1_joint16_09_entity_add`。

- 目标：添加帐篷。
- 帐篷确实出现，但 mask 内同时发生大范围、未请求的地形和岩石重写。
- failure mode：`non_atomic_or_collateral_change`。
- 这说明“目标出现”仍不足以通过 P6，必须同时满足操作原子性。

| P6 source `anchor_09` | causal mask | SDXL output |
|---|---|---|
| <img src="assets/p6_anchor_09_source.png" alt="P6 source" width="280"> | <img src="assets/p6_joint16_09_causal_mask.png" alt="P6 causal mask" width="280"> | <img src="assets/p6_joint16_09_sdxl_output.png" alt="P6 SDXL output" width="280"> |

图 6：P6 `entity_add` 实例的 source、causal mask 与 SDXL output。帐篷出现，但 mask 内还发生了未请求的地形/岩石重写。

### 9.4 判断与正式生产要求

hard source restoration 可以保留，它解决了 mask 外像素身份问题。不能保留的是当前 mask/prompt/editor recipes。下一轮必须先提高 causal mask 与目标的对齐，再选择更强的 mask-aware editor，并以“操作实现 + 原子性 + mask 外身份”三门联合准入。

证据：`results/p6_two_family_joint16_inpainting_pilot_v1.json`。

## 10. P7：真实背景插入 AI 前景 `real_background_ai_insert`

### 10.1 试验设计

构造 50 个独立生成前景 roots 和 50 个真实背景 roots，覆盖三档 ROI、hard/feather/color-light blend、perspective、shadow 和三种 occlusion 配置。保存 hard mask、soft alpha、A/C/G/S/B、source roots 和 exact replay。

### 10.2 结果

- 机器门：50/50。
- replay mismatch：0；unknown partition pixels：0。
- 最小可见前景比例：`0.014286994934082031`。
- 视觉接受：0/50。
- 失败：20 个“没有可见 occluder 却直接从 mask 掏空”、17 个 mask/background leakage 或 shadow halo、13 个比例或位置不合理。

### 10.3 实例

实例：`pilot_p7_paired50_001`，paired group `p78pair:001`。

- semantic template：`wooden chair`。
- 背景 root：`fivek:a4687`。
- AI 前景 root：`generator:flux2klein:fg:202607267801`。
- ROI：small；blend：hard；shadow enabled。
- replay mismatch=0；source roots 独立；visible fraction=`0.019954681396484375`。
- 人工审计：`implausible_scale_or_placement`，因此即使机器记账完全正确也被拒绝。

<img src="assets/p7_paired50_001_output.png" alt="P7 output" width="640">

图 7：P7 `pilot_p7_paired50_001` 实际输出；椅子虽被放入画面，尺度、位置和遮挡关系不可信。

### 10.4 判断与正式生产要求

lineage、renderer replay 和 dense targets 可以保留。正式 P7 必须使用干净的前景分割/alpha，做几何尺度和接触面合理性判断；occlusion 必须来自真实可见的遮挡层，不能仅从前景 mask 中挖掉一条带。

证据：

- `results/p7_real_background_ai_insert_paired50_pilot_v1.json`
- `results/p7_real_background_ai_insert_paired50_visual_audit_v1.json`

## 11. P8：AI 背景插入真实前景 `ai_background_real_insert`

### 11.1 试验设计

P8 与 P7 共用 50 个 paired templates 和 renderer 参数，但交换背景/前景来源：生成背景 + 真实 camera donor。真实前景 draft 使用固定 GrabCut。

### 11.2 结果

- 机器门：50/50。
- replay mismatch：0；unknown partition pixels：0。
- 视觉接受：0/50。
- 30 个主要失败来自 camera GrabCut 抽取的不是 semantic foreground；20 个来自无可见遮挡物的 synthetic occlusion。
- 与 P7 的 paired semantic match：0/50。

### 11.3 实例

实例：`pilot_p8_paired50_001`，同属 `p78pair:001`。

- paired template 标注为 `wooden chair`。
- AI 背景 root：`generator:flux2klein:bg:202607267800`。
- 真实 donor root：`raise:rc6258992t`。
- camera mask：`shared/p7_p8_paired50/camera_foreground_masks_1024/pair_001_grabcut.png`。
- 机器门仍然通过：replay mismatch=0、source roots 独立、visible fraction=`0.019939422607421875`。
- 视觉审计失败：`camera_grabcut_not_semantic_foreground_and_implausible_composite`。
- 更关键的是，真实 donor 并不是 wooden chair 语义实例，因此这对样本不能声称完成了 P7/P8 的同语义 controlled contrast。

| P8 camera donor source | P8 GrabCut mask | P8 output |
|---|---|---|
| <img src="assets/p8_pair_001_camera_source.png" alt="P8 camera source" width="280"> | <img src="assets/p8_pair_001_grabcut_mask.png" alt="P8 GrabCut mask" width="280"> | <img src="assets/p8_paired50_001_output.png" alt="P8 output" width="280"> |

图 8：P8 `p78pair:001` 的真实 donor、GrabCut mask 与最终 output。mask 包含大面积非语义前景，直接导致 paired semantic match 失败。

### 11.4 判断与正式生产要求

P8 需要同时重做两层：第一层是语义检索/人工确认，确保真实 donor 与 paired template 同语义；第二层是 semantic segmentation + 人工 mask correction。仅交换 source role 不能自动产生可用的语义配对。

证据：

- `results/p8_ai_background_real_insert_paired50_pilot_v1.json`
- `results/p8_ai_background_real_insert_paired50_visual_audit_v1.json`
- `shared/p7_p8_paired50/qa/p8_camera_foreground_mask_50_sheet.png`

## 12. P9：多源 Formation History

### 12.1 试验设计

构造 50 个多源 units。前 27 个完整覆盖：

`K={3,4,5} × topology={disjoint,partial_overlap,nested} × composition={all_camera,all_generator,mixed}`。

每个 unit 保存完整 DAG、逐源 hard/alpha mask、intermediate hash、A/C/G/S/B、1024 master、896 lossless PNG detector view 和 exact replay。

### 12.2 结果

- 机器门：50/50。
- 27-cell coverage：完整。
- DAG acyclic：50/50。
- replay mismatch：0；unknown partition pixels：0。
- 最小单源可见比例：`0.008451461791992188`，高于固定 0.005 门。
- 视觉接受：0/50，全部存在悬浮、未落地、背景泄漏或明显 mask artifact。

### 12.3 实例

基础拓扑实例：`pilot_p9_unit_001`。

- `K=3`、`topology=disjoint`、`composition=all_camera`。
- roots：`fivek:a4687`、`raise:rbc8ce5edt`、`fivek:a2620`，三者唯一。
- visible fractions：`[0.9103413,0.0448627,0.0447960]`。
- DAG：`p9/dags/pilot_p9_unit_001.json`；acyclic=true。
- replay mismatch=0，但视觉审计为 `ungrounded_multisource_composition_and_mask_artifacts`。

高复杂度实例：`pilot_p9_unit_027`。

- `K=5`、`topology=nested`、`composition=mixed`。
- source types：camera / generator / camera / generator / camera。
- 五个 source roots 全部唯一，最小可见比例约 `0.0300`，DAG 和 replay 均通过。
- 它仍未通过视觉门，说明 topology coverage 与视觉合理性是两个独立问题。

<img src="assets/p9_unit_027_output.png" alt="P9 output" width="640">

图 9：P9 高复杂度 `pilot_p9_unit_027` output；DAG/visibility 记账通过，但多源组合仍出现明显悬浮、遮挡和 mask artifact。

### 12.4 判断与正式生产要求

P9 的 DAG、visibility accounting、hash 和 replay 框架可以保留。正式 P9 必须只消费已经通过 P2/P7/P8 admission 的组件，并增加 topology-aware placement、接触/遮挡合理性和逐层视觉审计；不能把上游失败 mask 直接放大到多源合成。

证据：

- `results/p9_multi_source_50unit_topology_pilot_v1.json`
- `results/p9_multi_source_50unit_visual_audit_v1.json`
- `p9/qa/p9_multi_source_50unit_sheet.png`

## 13. 跨 Part 结论

### 13.1 已经验证可保留的工程能力

- Quota-zero pilot boundary、attempt ledger 和 formal-root 隔离。
- 1024 master 到 896 lossless PNG detector view 的统一出口。
- Source root/hash、decoded pixel hash、record 和 evidence refs。
- P2/P7/P8 的 A/C/G/S/B 生成与 exact replay。
- P6 的 hard source restoration，可保证 mask 外像素身份。
- P9 的多源 DAG、acyclic check、逐层 hash 和 visibility accounting。

### 13.2 不能进入正式生产的固定 workflow

- P2/P8 的固定 GrabCut semantic extraction。
- P4 的当前 FLUX.2 Klein 全局保真 recipe。
- P5 的单一局部语义编辑 recipe，尤其 add/remove/replace。
- P6 的两个固定 inpainting family recipes。
- P7/P8 的固定 placement、shadow 和 synthetic occlusion。
- P8 未经语义匹配的 role-swap pairing。
- P9 直接复用未通过视觉门的上游 masks 和固定布局。

### 13.3 正式生产前的最短重试顺序

1. 先修 P2/P8：semantic segmentation draft + 人工 mask correction + semantic donor match。
2. 再修 P4/P5/P6：对 editor、prompt、mask 和 operation eligibility 分别做小规模 qualification。
3. 在 P2/P7/P8 组件通过后重试 P9，避免把上游错误组合放大。
4. 每一阶段继续同时保留机器门和 100% visual/scientific gate；不得用机器门替代人工准入。

## 14. 证据索引

所有相对路径均相对于试验根：

`/data0/xzp/dataset/formation-history-v2-pilots/p2-p9-pilot-v1-20260726`

核心文件：

- `results/p2_p9_pilot_final_contract_audit_v1.json`
- `attempts/attempt_ledger.jsonl`
- `records/`
- `shared/traces/`
- `audits/p7_p8_visual_audit_v1.json`
- `audits/p9_visual_audit_v1.json`
- `CONTROL/PILOT_ONLY_DO_NOT_PROMOTE.json`
- `CONTROL/pilot_result_v1.schema.json`

本报告不把任何 pilot output 解释为正式数据，也不修改此前冻结的 quota、split 或 generation roster。
