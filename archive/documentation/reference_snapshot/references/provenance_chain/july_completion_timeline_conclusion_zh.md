# July Completion Timeline Conclusion v1

计划版本：2026-07-02  
适用项目：AIGC Detection / Provenance chain  
定位：导师汇报与项目执行总控版 timeline plan  
底层约束：必须遵守 [`AIGC_provenance_chain_training_set_construction_protocol.md`](../../provenance_foundation/AIGC_provenance_chain_training_set_construction_protocol.md)

## 0. 总结论

本项目 July scope 的核心目标不是先把所有 downstream chain 扩到 `500k`，而是在 `2026-07-31` 前完成一套可追溯、可复验、可后置 split 的 controlled root pool，并完成第一批不依赖外部平台的 downstream children。

当前冻结口径：

1. root 总量：`121620`
2. 后置 split：统一按 `8:1:1`
3. split 时间：所有 root 文件、manifest、QA 和 rights record 集齐后再做，不提前按设备、模型、renderer 或来源切分
4. July 前冻结 downstream child：`216000`
5. platform production 数量暂不冻结，只做 roster、probe 和 characterization；确认真实平台重编码后再并入 `P` event templates
6. SVG、layered design、3D render 本期不做
7. born-digital file export 采用 JPEG-first；能稳定保存成 JPEG 的 detector-facing root 统一保存 JPEG
8. AI-generated root 的 prompt program 不再只按 model/family 控制，而是进一步按 `module -> card -> slot-like variant` 对齐 camera 计划
9. screenshot open-web / 第三方 app 页面截图统一落到 `verified_partial`，不新建 `uncertain` 标签
10. screenshot detector-facing 资产默认去掉浏览器标签栏、地址栏、手机状态栏、桌面任务栏等非语义 UI chrome
11. `manual_local_retouch`、`local_ai_edit`、`splicing_or_compositing` 只允许 practical modification intents，不再允许随机 edit 设计
12. downstream refine 已进入总计划口径：后续 child production 要按 `event × parent_source`、matched sibling set 和长尾链分布去约束，避免 shortcut

## 1. July Scope 数量结论

### 1.1 Controlled Root Pool

| root 来源 | root 数量 | train target | validation target | controlled_test target | July 结论 |
|---|---:|---:|---:|---:|---|
| real camera capture | 31000 | 24800 | 3100 | 3100 | 必须完成；真实传感器和光学链核心来源 |
| born-digital file export | 14720 | 11776 | 1472 | 1472 | 本期去掉 SVG；HTML/DOC/PPT/sheet；JPEG-first |
| AI-generated root | 69000 | 55200 | 6900 | 6900 | 多模型、多视觉域、多 prompt family |
| screenshot-native root | 6900 | 5520 | 690 | 690 | 原生截图 root，不等于已有图像再截图 child |
| 合计 | 121620 | 97296 | 12162 | 12162 | 所有 split 均后置 |

### 1.2 July Frozen Downstream Children

| downstream family | child observed images | July 结论 |
|---|---:|---|
| JPEG q90/q75/q50 recompression | 60000 | 低依赖，优先批量执行 |
| resize/crop | 35000 | 低依赖，优先批量执行 |
| manual_local_retouch | 20000 | 已有本地 pipeline，按 mask QA 扩展 |
| local_ai_edit | 25000 | 需冻结模型版本、成本、失败重试 |
| splicing/compositing | 18000 | 作为 AIGC provenance 关键干扰链 |
| global_ai_regeneration | 20000 | 整图 AI 改写链路 |
| native screenshot child | 25000 | 已有图像父样本再截图，继承父 split |
| screen recapture | 6000 | 江西财经会议室/教室显示设备池 + 手机屏幕 |
| print-camera recapture | 5000 | 江西财经现场打印路径 + 手机翻拍 |
| print-scan recapture | 2000 | 现场有稳定扫描路径则执行 |
| 合计 | 216000 | 不含 platform production |

当前可冻结 observed-image 总盘子：

```text
121620 controlled roots
+ 216000 frozen downstream children
= 337620 controlled observed images before platform
```

## 2. 执行原则

### 2.1 Split 原则

所有 root 先进入 `pending_split_root_pool`。最终 split 只能在以下内容齐全后生成：

1. root file
2. source package
3. root manifest
4. registry refs
5. rights record
6. QA result
7. duplicate/hash check

Split 时按 root source、device/generator/renderer、scene family、prompt/source family、round/card/slot、lineage group、rights/QA status 做分层组合。

强规则：

1. 同一 lineage group 不跨 split。
2. 同一 root 的所有 downstream child 继承父 root split。
3. 不按单一设备、模型、renderer 或来源提前指定 train/validation/test。
4. 若导师后续要求硬件或模型 hold-out，应另建 held-out analysis tag，不在当前 split 规则里偷偷切。

### 2.2 文件格式原则

| 来源 | July 格式结论 |
|---|---|
| camera root | 手机主采集 JPEG；独立相机 RAW + JPEG 成对保留 |
| born-digital export | JPEG-first；能稳定保存 JPEG 就以 JPEG 为 root |
| AI-generated root | generator/API 支持原生 JPEG 时优先 JPEG；否则保留原生 PNG/WebP/JPEG |
| screenshot root | 截图工具支持 JPEG 时优先 JPEG；只能稳定输出 PNG 时 PNG 仍为 root |
| downstream conversion | root 后再转 JPEG 只能作为 child，不得冒充 root |

### 2.3 Screenshot 排期原则

Screenshot 相关任务整体后移。原因是本项目一定会包含“已有拍摄图片或其他 root 被再次截图”的 child 链路，这类样本必须等父样本完成生产、QA 和 lineage 记录后再做，不能在父样本尚未稳定时提前批量截图。

因此：

1. Week 1 只做 screenshot path registry 和 smoke test。
2. Week 2 只做少量不依赖图片父样本的 controlled screenshot root。
3. Week 3 开始集中做 controlled screenshot root 和已有图片父样本截图 child。
4. Week 4 完成 screenshot root freeze 和 native screenshot child 缺口补齐。

### 2.4 Dependency-aware 排期原则

凡是涉及父样本、chain order、mask、registration、split 继承或平台 characterization 的任务，都不能在前期当作主生产任务。前两周优先安排完全并行、低依赖的方向：

1. root 采集/生成/export。
2. registry、tool freeze、schema freeze。
3. source package、rights、hash、QA 工具链。
4. 不依赖父样本的 smoke test 或 feasibility。

需要后置的任务：

1. `manual_local_retouch`、`local_ai_edit`、`splicing/compositing`、`global_ai_regeneration`：必须等父样本通过 QA 后再批量执行。
2. `native screenshot child`：必须等 camera/export/AI root 或中间 child 稳定后再执行。
3. `screen recapture`、`print-camera recapture`、`print-scan recapture`：必须等父样本、显示/打印/扫描路径和 registration QA 准备好后再执行。
4. `platform_reencoding`：必须先做 characterization，确认真实平台改变后才能进入 production。

### 2.5 Refine 冻结规则

本轮已确认的 refine 内容，从现在起视为总计划约束，而不再只是旁注：

#### A. detector-facing 首图规则

1. `detector-facing root` 指模型真正看到且 root manifest 真正入库的第一张图像文件。
2. 对 born-digital export 和 AI root，遵守“首个可控 detector-facing 文件优先 JPEG”的口径。
3. 若某条 workflow 只能稳定产出 PNG/WebP，则保留原生首图，后续转 JPEG 只算 child。

#### B. AI root 对齐规则

1. AI root 生成不再只看 `prompt_family`，还要对齐：
   - `camera_anchor_module`
   - `camera_anchor_card_id`
   - `prompt_slot_variant`
2. production_pool 中的 AI root 数量逻辑固定为：

```text
model
-> prompt_family
-> camera_anchor_module
-> camera_anchor_card_id
-> prompt_slot_variant
```

3. `prompt_slot_variant` 固定对齐 camera 的 `S01-S10` 语义，不允许只在内容类别上对齐。

#### C. screenshot partial provenance 规则

1. open-web / 第三方 app 页面截图统一写 `verified_partial`。
2. 这类样本只进入 realism/challenge evaluation，不进入 `500k` public controlled train core。
3. 本项目不新建 `uncertain` 顶层标签。
4. screenshot detector-facing 文件默认只保留 content region，不保留浏览器 tabs/address bar、桌面 title bar/taskbar、手机 status bar/home indicator 等非语义 UI chrome。

#### D. practical local edit / compositing 规则

1. `manual_local_retouch`、`local_ai_edit`、`splicing_or_compositing` 只能使用现实修改意图。
2. 允许的高层意图包括：
   - `portrait_beauty_cleanup`
   - `object_cleanup`
   - `background_clutter_removal`
   - `document_text_patch`
   - `screen_ui_patch`
   - `product_presentation_fix`
   - `insert_or_replace_object`
   - `poster_layout_replace`
3. 禁止随机 polygon mask、无语义动机 edit、明显不合理位置插物、纯超现实拼贴。
4. `>40%` 的大范围局部修改默认不进入 `manual_local_retouch` / `local_ai_edit` production，除非它本质属于 layout/compositing。

#### E. downstream shortcut mitigation 规则

1. downstream child 不再只按“能做出来”来排配额，还要遵守下游 refine proposal：
   - [downstream_shortcut_mitigation_refine_proposal_zh.md](/Users/xingzhengpeng/CODEZONE/AIGC%20Detection/Provenance%20chain/downstream_shortcut_mitigation_refine_proposal_zh.md)
2. 当前已经冻结的关键方向包括：
   - `event × parent_source` 精确矩阵
   - `event × module/card` 覆盖矩阵
   - matched sibling / counterfactual set
   - chain length / severity 长尾分布
3. downstream 的目标不只是扩数量，而是避免模型通过 parent source、内容模块、region 形状或链上下文学习 shortcut。

#### F. `existing_child` 口径

1. `existing_child` 指当前 event 的直接父样本已经是 child。
2. 默认优先指只经历过 `R/C/N/P` 的 propagation-only child。
3. 已经带 `M/A/S/G` 的 child，只进入少量长尾或 matched-set 对照，不主导 parent 分布。

## 3. July Timeline

### Week 1: Foundation Freeze and Batch Start

目标：冻结执行口径，启动所有完全并行、低依赖的 root 生产方向；不进行依赖父样本的大规模 downstream production。

| 模块 | Week 1 输出 |
|---|---|
| camera | 完成 round block A；目标约 `7950` roots |
| born-digital export | 冻结 4 类 source family；启动 HTML/DOC/PPT/sheet JPEG export |
| AI-generated | 冻结 generator registry、prompt family、视觉域分配；启动高吞吐模型 |
| screenshot | 只冻结 screenshot path registry 和 1-batch smoke test；暂不大规模生产，因为后续需要等 camera/export/AI 父样本进入截图 child |
| downstream | 只冻结 processing tool registry、recipe、参数表和 1-batch smoke test；不批量生产 child |
| QA/manifest | 建 root manifest schema、hash checker、rights checklist、pending split ledger |

Week 1 gate：

1. 所有 registry 可解析。
2. 所有 root 类型都有 1-batch smoke test。
3. SHA-256、decoded pixel hash、dimensions、format 字段能稳定生成。
4. 不再改 root 总量结构。

### Week 2: Root Scale-up and Downstream Pilot

目标：把 root 生产推到规模化状态；downstream 只允许基于 Week 1 已 QA 通过的 early parent 做小规模 pilot，不进入大规模 production。

| 模块 | Week 2 输出 |
|---|---|
| camera | 完成 round block B；累计约 `15900` camera roots |
| born-digital export | 批量推进 JPEG root；完成主要 source family coverage |
| AI-generated | 多模型并行生产；闭源/API 与本地模型同步入库 |
| screenshot | 小规模执行不依赖图片父样本的 controlled screenshot root，例如 desktop/mobile/browser/viewer/chat mock paths；不启动大规模已有图像再截图 |
| downstream | 仅做 JPEG recompression、resize/crop、manual/local AI edit、splicing、regen 的 small pilot；pilot 父样本必须已经 QA 通过 |
| platform | 完成平台 roster feasibility 准备，不冻结 production 数量 |

Week 2 gate：

1. 每类 root 至少达到可检查的中期 coverage。
2. downstream pilot 只能使用已通过 QA 的 early parent。
3. local edit 必须有 causal mask。
4. AI edit 必须冻结模型版本和失败重试规则。
5. 不合格 root 进入 reject/reserve，不直接补进 split。

### Week 3: Recapture and Characterization

目标：完成 camera root 主体生产，开始对已 QA 通过的父样本集中执行 downstream production，并推进 platform characterization。

| 模块 | Week 3 输出 |
|---|---|
| camera | 完成 round block C；累计约 `23450` camera roots |
| born-digital export | 完成大部分 `14720` roots，开始缺口补齐 |
| AI-generated | 完成大部分 `69000` roots，开始 generator/domain balance QA |
| screenshot | 批量推进 `6900` controlled screenshot roots；开始从已完成 camera/export/AI 父样本中抽样做 native screenshot child |
| downstream | JPEG recompression、resize/crop、manual/local AI edit、splicing、regen 进入 production；native screenshot child、screen recapture、print-camera recapture 只使用已 QA 通过父样本 |
| platform | 每个平台做 feasibility gate 和 characterization panel；仅确认 `P` event 是否可断言 |

Week 3 gate：

1. root pool 不再出现大规模 schema drift。
2. recapture 必须记录 display/printer/scanner/camera path。
3. screen/print recapture 后如需 mask，必须通过 registration。
4. platform 不能用离线压缩冒充真实平台重编码。

### Week 4: Completion, QA, Split, Freeze

目标：完成 July scope，冻结 root pool、downstream manifest 和后置 split。

| 模块 | Week 4 输出 |
|---|---|
| camera | 完成 round block D；冻结 `31000` mandatory camera roots |
| born-digital export | 冻结 `14720` roots |
| AI-generated | 冻结 `69000` roots |
| screenshot | 冻结 `6900` controlled screenshot roots；完成已有图片父样本的 native screenshot child 缺口补齐 |
| downstream | 冻结 `216000` non-platform downstream children，其中截图 child 在父样本 QA 后集中收尾 |
| split | 全部 root 完成后按 `8:1:1` 后置 split；child 继承父 split |
| QA | 完成 hash、duplicate、rights、label、leakage、lineage QA |

Week 4 gate：

1. root 总量达到 `121620` 或明确记录缺口与原因。
2. downstream frozen children 达到 `216000` 或明确记录未完成项。
3. split leakage 为 `0`。
4. lineage group 不跨 split。
5. detector-facing files 不泄露路径、账号、registry 语义或审计 sidecar。
6. July release manifest freeze。

## 4. Daily Operating Rhythm

每天按四个循环推进：

| 时间块 | 任务 | 输出 |
|---|---|---|
| Morning | 前一天 QA report review；确认 reject/reserve；分配当日 batch | daily batch plan |
| Midday | root/downstream production | batch artifacts |
| Evening | hash、pixel hash、format、dimension、rights、duplicate QA | daily QA table |
| Night | manifest append、backup、Baidu Cloud/zip transfer verification | updated ledger |

每日必须更新：

1. root produced today
2. root accepted today
3. root rejected/reserve today
4. downstream children produced today
5. broken lineage count
6. duplicate hash count
7. missing registry count
8. remaining gap to July target

## 5. Critical Path

July 内最容易阻塞的不是数量本身，而是以下五件事：

1. camera 现场拍摄并行度不足。
2. AI-generated closed/API 模型排队、限额或版本漂移。
3. local_ai_edit 成本、失败重试和 mask QA。
4. recapture 现场设备不可控。
5. manifest / registry / rights / split QA 追不上生产速度。

对应策略：

| 风险 | 策略 |
|---|---|
| camera 进度慢 | 每周按 fixed round block 推进；超出样本进 reserve_not_released |
| AI 模型漂移 | generator registry 写版本、时间、provider response；必要时 audit_only 复跑 |
| JPEG/PNG 口径混乱 | root 后转格式只能是 child；root 格式按 source-native/JPEG-first 规则 |
| recapture 不稳定 | 不稳定路径降级 feasibility，不硬塞 controlled_complete |
| split 泄漏 | split 后置；lineage group 先聚类再切分 |
| downstream shortcut | 通过 `event × parent_source` 矩阵、matched sibling set、practical modification intent 和长尾链分布规则约束 |

## 6. July Final Deliverables

到 `2026-07-31`，本阶段应交付：

1. `controlled_root_manifest_pending_split.jsonl`
2. `root_split_manifest_8_1_1.jsonl`
3. `downstream_child_manifest_non_platform.jsonl`
4. `registry/`：camera、generator、renderer、screenshot path、processing tool、display/printer/scanner path
5. `rights_records/`
6. `qa_reports/`
7. `hash_verification_report`
8. `lineage_leakage_report`
9. `july_completion_summary`
10. `refine_round_policy_summary_zh.md`
11. `downstream_shortcut_mitigation_refine_proposal_zh.md`

Platform 部分 July 内至少交付：

1. platform roster
2. feasibility result
3. characterization result
4. 哪些平台路径可以断言 `platform_reencoding`
5. 哪些路径只能作为 audit/transport note

Platform production 数量在 characterization 之后另文冻结。

## 7. Final Decision Statement

本 July plan 的可交付结论是：

```text
By 2026-07-31, freeze 121620 controlled roots,
assign post-hoc 8:1:1 split after full QA,
produce 216000 frozen non-platform downstream children,
and leave platform production quantity to a separate post-characterization plan.
```

中文结论：

```text
7 月底前先完成 121620 个 controlled roots，
在全部 root、QA、rights、registry 集齐后统一做 8:1:1 split，
并完成 216000 个非平台下游派生样本。
平台链路先完成可行性和重编码 characterization，
确认后再单独冻结 production 数量。
同时按已确认的 refine 规则约束 root 格式、AI prompt 对齐、
screenshot partial provenance、practical local edit/compositing、
以及 downstream 的 parent-source 分布与对照结构。
```
