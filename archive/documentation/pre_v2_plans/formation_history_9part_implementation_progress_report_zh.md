# Formation History 九类数据计划实现与现阶段完成情况报告

日期：2026-07-21  
范围：`formation_history_parts_overall_plan_zh.md` 定义的九类数据，以及当前 RAISE-guided T2I v2 生成阶段

## 1. 结论摘要

当前最重要的进展是：SS420H 上的新 T2I v2 已完成完整 1,500 张生成，不再只是“已启动”。

- SQLite ledger：`1,500 completed / 0 pending / 0 running / 0 failed`。
- 五个生成器：FLUX、Qwen-Image、Z-Image、SD3.5 Medium、SD3.5 Large 各 300 张。
- 文件三件套：1,500 PNG、1,500 sidecars、1,500 previews；另有 1,500 internal responses。
- `ai-root verify`：1,500 sidecars 全部完成哈希与结构核验，`error_count=0`。
- 完全重复：文件字节重复组 0，decoded-pixel 重复组 0。
- 当前唯一未通过项：1,500 张全部仍为 `qa_status=review`，因此产生 1,500 条 pending-QA warning。

这意味着：

> T2I v2 的任务规划、全量生成和机器完整性检查已经完成；人工视觉 QA、实际 embedding 分布回验、shortcut audit、split/holdout 与 v2 detector-ready manifest 仍未完成。

同时已按 overall plan 为九个 part 各制作 3 张视觉 pilot，共 27 张。Part 1/3 来自 canonical
RAISE/T2I 数据；Part 2/4/5/6/7/8/9 是用于验证类别定义与视觉差异的 imagegen 原型，不能计入
strict 数据规模。

## 2. SS420H 实时进度

正式 run：

```text
/data4/xzp/provenance_chain_ai_root/runs/raise_qwen3vl_full_regen_1500_v2_20260721
```

正式 dataset：

```text
/data4/xzp/provenance_chain_ai_root/datasets/raise_qwen3vl_full_regen_1500_v2_20260721
```

| 检查项 | 当前结果 | 含义 |
|---|---:|---|
| Ledger completed | 1,500/1,500 | 生成任务全部结束 |
| Failed tasks | 0 | 不需要 retry-failed |
| PNG / sidecar / preview / response | 1,500 / 1,500 / 1,500 / 1,500 | 无明显缺件 |
| Verify sidecars checked | 1,500 | 全部进入结构与哈希核验 |
| Verify errors | 0 | 文件、sidecar、哈希、格式、preview 均未发现硬错误 |
| File-byte duplicate groups | 0 | 无完全相同文件输出 |
| Decoded-pixel duplicate groups | 0 | 无完全相同视觉像素输出 |
| QA status | 1,500 `review` | 视觉 QA 尚未完成 |
| GPU 1/2/9 | 已释放 | worker 已正常退出 |

旧 v1 未覆盖、未删除。只有 v2 完成 QA、embedding 回验、完整性与 manifest 检查后，才归档或删除旧 v1。

## 3. 九类完成度

“视觉 pilot”只表示类别定义已有可查看例子；“strict”必须满足 overall plan 中的 provenance、mask、
source graph、split 和 QA 条件。

| Part | 正式目标 | Canonical/strict 现状 | 本次 pilot | 当前判断 | 下一硬任务 |
|---|---:|---:|---:|---|---|
| 1 `real` | 冻结完整 Real pool | 7,844 full Real | 3 | 部分完成 | camera/dataset holdout 与外部真实域 |
| 2 `real_splice` | 750 candidate / ≥500 strict | 0 | 3 | 仅视觉原型 | 确定性双 Real 合成、mask、blend 与 source graph |
| 3 `text_to_image` | 1,500 | 1,500 已生成，0 已人工 QA | 3 | 生成完成、验收未完成 | QA、embedding/shortcut 回验、v2 manifest |
| 4 `i2i_global` | 1,500 / ≥1,000 strict | 0 | 3 | 仅视觉原型 | 冻结 i2i 模型、strength、内容保持与 editor holdout |
| 5 `i2i_global_local_semantic` | 1,500 / ≥1,000 strict | 0 | 3 | 仅视觉原型 | 与 Part 4 配对的 edit taxonomy、ROI 与人工确认 |
| 6 `inpaint_pixel_local` | 1,500 / ≥1,000 strict | 0 | 3 | 仅视觉原型 | 精确 mask、mask 外像素一致、inpaint holdout |
| 7 `real_background_ai_insert` | 750 / ≥500 strict | 0 | 3 | 仅视觉原型 | 独立 AI alpha asset、阴影/透视、来源 DAG |
| 8 `ai_background_real_insert` | 750 / ≥500 strict | 0 | 3 | 仅视觉原型 | 与 Part 7 paired design、真实前景相机来源 |
| 9 `multi_source_composite` | 750 / ≥500 strict | 0 | 3 | 仅视觉原型 | 3–5 source DAG、逐源 mask、z-order、自动重放 |

从“已有 canonical 数据”看，仍然只有 2/9 类进入实际数据建设；从“有可查看的任务定义样例”看，
现在为 9/9；从“完成 strict 数据与外部泛化闭环”看，仍为 0/9。

## 4. 每个 part 的实现口径

### Part 1: real

- 输入：去坏图与 decoded-RGB 去重后的完整 7,844 张 RAISE。
- 目标标签：`C(x)` 全局高，`G(x)` 全局低，`S(x)` 低。
- 当前实现：full Real pool、detector-ready JPEG、完整 semantic reference 已存在。
- 不足：真实域集中于 RAISE 与少数 Nikon 相机，尚无 camera/dataset external holdout。

### Part 2: real_splice

- 输入：至少两个独立 Real source nodes。
- 必存：前景/背景 source masks、transform、blend/feather、来源相机和 lineage group。
- 当前 pilot：验证了 base/insert 角色和局部 source mask 的概念。
- 不足：imagegen 输出不能证明可见像素直接来自两张输入，也不能自动重放。

### Part 3: text_to_image

- 输入：文本/noise，不使用图像源。
- 目标标签：`C(x)` 全局低，`G(x)` 全局高，`S(x)` 未定义或低。
- 当前实现：以 7,844 Real 的高层 category 比例构造 1,500 tasks，五生成器各 300，并全部生成完成。
- 不足：全部仍为 `qa_status=review`；尚未用实际生成图重算 category/cluster diagnostics。

### Part 4: i2i_global

- 输入：Real source image + i2i model + strength。
- 目标标签：`G(x)` 全局高，`C(x)` 低，`S(x)` 低。
- 当前 pilot：对同一 Real 场景进行整图重生成，并明确禁止语义增删。
- 不足：没有冻结编辑模型/strength/seed，也没有 content-preservation 定量与人工审核。

### Part 5: i2i_global_local_semantic

- 输入：与 Part 4 配对的 Real source/model/strength，加一个局部语义编辑指令。
- 目标标签：`G(x)` 全局高，只有语义 ROI 的 `S(x)` 高。
- 当前 pilot：马匹→斑马、湖面新增帆船、白花→红花三个局部语义例子。
- 不足：没有真实 ROI mask、编辑 taxonomy 与 Part 4/5 参数匹配记录。

### Part 6: inpaint_pixel_local

- 输入：Real source + 明确 mask + inpainting model。
- 目标标签：mask 外 `C(x)` 高且源像素保持；mask 内 `G(x)`、`S(x)` 高。
- 当前 pilot：小范围删除、补全和对象替换。
- 不足：built-in imagegen 未返回精确 mask，无法验证 mask 外像素完全一致，不能进入 strict。

### Part 7: real_background_ai_insert

- 输入：Real background + 独立 AI foreground asset。
- 目标标签：背景 `C(x)` 高，AI 前景 `G(x)` 高；AI asset 必须是独立 source node。
- 当前 pilot：AI 马匹、奶酪轮、常绿树分别插入三个 Real 背景。
- 不足：尚无正式 alpha mask、transform、shadow 与 blend 参数。

### Part 8: ai_background_real_insert

- 输入：AI background + 独立 Real foreground。
- 目标标签：背景 `G(x)` 高，真实前景 `C(x)` 高并保留相机来源。
- 当前 pilot：Real 芦苇、花箱、摄影者分别插入三个 AI 背景。
- 不足：尚未与 Part 7 建成严格 paired design，也没有透明边缘与抠图工具控制。

### Part 9: multi_source_composite

- 输入：至少三个独立 source nodes。
- 必存：完整 DAG、逐源 masks、z-order、transform chain、blend boundary mask。
- 当前 pilot：每张指定一个 base 和两个独立 insert，覆盖 Real/AI 混合来源。
- 不足：当前只有视觉效果和输入角色记录，尚不能自动重放或逐像素归因。

## 5. 九类 pilot gallery

样例根目录：`../implementation_evidence/artifacts/formation_history_9part_pilot_samples_20260721/`。

### Part 1: real

| Sample 1 | Sample 2 | Sample 3 |
|---|---|---|
| ![](../implementation_evidence/artifacts/formation_history_9part_pilot_samples_20260721/part_01_real/sample_01_carousel_person.jpg) | ![](../implementation_evidence/artifacts/formation_history_9part_pilot_samples_20260721/part_01_real/sample_02_lake.jpg) | ![](../implementation_evidence/artifacts/formation_history_9part_pilot_samples_20260721/part_01_real/sample_03_street.jpg) |

### Part 2: real_splice

| Sample 1 | Sample 2 | Sample 3 |
|---|---|---|
| ![](../implementation_evidence/artifacts/formation_history_9part_pilot_samples_20260721/part_02_real_splice/sample_01_lake_with_real_building.png) | ![](../implementation_evidence/artifacts/formation_history_9part_pilot_samples_20260721/part_02_real_splice/sample_02_street_with_real_lake_window.png) | ![](../implementation_evidence/artifacts/formation_history_9part_pilot_samples_20260721/part_02_real_splice/sample_03_carousel_with_real_facade_panel.png) |

### Part 3: text_to_image

| FLUX | Z-Image | Qwen-Image |
|---|---|---|
| ![](../implementation_evidence/artifacts/formation_history_9part_pilot_samples_20260721/part_03_text_to_image/sample_01_flux_landscape.png) | ![](../implementation_evidence/artifacts/formation_history_9part_pilot_samples_20260721/part_03_text_to_image/sample_02_zimage_carousel.png) | ![](../implementation_evidence/artifacts/formation_history_9part_pilot_samples_20260721/part_03_text_to_image/sample_03_qwen_cheese.png) |

### Part 4: i2i_global

| Sample 1 | Sample 2 | Sample 3 |
|---|---|---|
| ![](../implementation_evidence/artifacts/formation_history_9part_pilot_samples_20260721/part_04_i2i_global/sample_01_carousel_global_resample.png) | ![](../implementation_evidence/artifacts/formation_history_9part_pilot_samples_20260721/part_04_i2i_global/sample_02_lake_global_resample.png) | ![](../implementation_evidence/artifacts/formation_history_9part_pilot_samples_20260721/part_04_i2i_global/sample_03_street_global_resample.png) |

### Part 5: i2i_global_local_semantic

| 马→斑马 | 新增红帆船 | 白花→红花 |
|---|---|---|
| ![](../implementation_evidence/artifacts/formation_history_9part_pilot_samples_20260721/part_05_i2i_global_local_semantic/sample_01_carousel_zebra.png) | ![](../implementation_evidence/artifacts/formation_history_9part_pilot_samples_20260721/part_05_i2i_global_local_semantic/sample_02_lake_red_sailboat.png) | ![](../implementation_evidence/artifacts/formation_history_9part_pilot_samples_20260721/part_05_i2i_global_local_semantic/sample_03_street_red_flowers.png) |

### Part 6: inpaint_pixel_local

| 删除装饰物 | 删除远处房屋 | 白花→蕨类 |
|---|---|---|
| ![](../implementation_evidence/artifacts/formation_history_9part_pilot_samples_20260721/part_06_inpaint_pixel_local/sample_01_carousel_remove_ornament.png) | ![](../implementation_evidence/artifacts/formation_history_9part_pilot_samples_20260721/part_06_inpaint_pixel_local/sample_02_lake_remove_house.png) | ![](../implementation_evidence/artifacts/formation_history_9part_pilot_samples_20260721/part_06_inpaint_pixel_local/sample_03_street_fern.png) |

### Part 7: real_background_ai_insert

| AI 马匹 | AI 奶酪轮 | AI 常绿树 |
|---|---|---|
| ![](../implementation_evidence/artifacts/formation_history_9part_pilot_samples_20260721/part_07_real_background_ai_insert/sample_01_lake_ai_carousel_horse.png) | ![](../implementation_evidence/artifacts/formation_history_9part_pilot_samples_20260721/part_07_real_background_ai_insert/sample_02_street_ai_cheese.png) | ![](../implementation_evidence/artifacts/formation_history_9part_pilot_samples_20260721/part_07_real_background_ai_insert/sample_03_carousel_ai_tree.png) |

### Part 8: ai_background_real_insert

| Real 芦苇 | Real 花箱 | Real 摄影者 |
|---|---|---|
| ![](../implementation_evidence/artifacts/formation_history_9part_pilot_samples_20260721/part_08_ai_background_real_insert/sample_01_ai_valley_real_reeds.png) | ![](../implementation_evidence/artifacts/formation_history_9part_pilot_samples_20260721/part_08_ai_background_real_insert/sample_02_ai_carousel_real_flowerbox.png) | ![](../implementation_evidence/artifacts/formation_history_9part_pilot_samples_20260721/part_08_ai_background_real_insert/sample_03_ai_cheese_real_photographer.png) |

### Part 9: multi_source_composite

| AI 山谷 + Real 建筑 + AI 马 | Real 建筑 + AI 奶酪 + Real 人 | AI 奶酪窖 + Real 芦苇 + AI 马 |
|---|---|---|
| ![](../implementation_evidence/artifacts/formation_history_9part_pilot_samples_20260721/part_09_multi_source_composite/sample_01_valley_building_horse.png) | ![](../implementation_evidence/artifacts/formation_history_9part_pilot_samples_20260721/part_09_multi_source_composite/sample_02_street_cheese_photographer.png) | ![](../implementation_evidence/artifacts/formation_history_9part_pilot_samples_20260721/part_09_multi_source_composite/sample_03_cheese_reeds_horse.png) |

机器可读样例目录与 prompt 记录：

```text
../implementation_evidence/artifacts/formation_history_9part_pilot_samples_20260721/pilot_catalog.json
../implementation_evidence/artifacts/formation_history_9part_pilot_samples_20260721/PROMPTS.md
```

## 6. 从当前状态到正式九类数据的实施计划

### Step A：先关闭现有 Part 1/3 基线

1. 对 1,500 张 T2I v2 执行自动结构/人物/文本/风格 QA，并完成人工 review 决策。
2. 对通过 QA 的输出导出 `full_t2i_pool_v2`，不得用 matched subset 代替主池。
3. 重新提取实际 T2I Qwen embeddings，报告 category coverage、cluster diagnostics 和生成器分层结果。
4. 重跑 path、cluster-only、low-complexity、Qwen linear probes；结果只作诊断。
5. 冻结 generator holdout；为 Real 冻结 camera/dataset holdout。
6. 重建 full Real、full T2I、combined full pools 与 `semantic_matched_diagnostic_subset` manifests。

### Step B：实现共用 provenance schema 与可重放执行器

1. 定义统一 `formation_sample_v1` sidecar：history label、source nodes、source hashes、operation edges、模型/版本/prompt/seed、split 与 lineage group。
2. 定义 `A_i`、`C_i`、`G_i`、`Smap_i`、`R_ij` 的文件格式与 shape/坐标协议。
3. 实现 mask、transform、z-order、blend/feather 的确定性保存与重放。
4. 将 JPEG/resize/blur/noise/screenshot 作为与九类正交的 postprocess chain，不设第十类。

### Step C：完成六类 MVP

优先顺序：Part 4/5 配对 i2i → Part 6 local inpaint → Part 2 real splice。

1. Part 4/5 共用 Real source、模型和 strength 分布，只有 semantic-edit 指令不同。
2. Part 6 使用显式 mask API，写入 source-copy mask，并在统一 detector transform 前核验 mask 外像素。
3. Part 2 使用确定性 compositing，而不是生成式重绘 base，确保两个 Real 来源可逐像素归因。
4. 每类达到至少 500 strict 后，训练六类 MVP baseline。

### Step D：补齐复合来源

1. Part 7/8 使用 paired design，只交换背景/前景的 Real/AI 来源角色。
2. 前景资产先独立生成或抠取并保存 alpha/source mask，再执行确定性合成。
3. Part 9 限制 3–5 个来源，强制保存完整 DAG、逐源 masks 与 z-order，并要求自动重放 hash 一致。

### Step E：统一鲁棒性与最终评估

1. 九类上对称施加 JPEG、resize、blur、noise、screenshot 与平台转码。
2. 执行 generator、editor、camera dataset 和 postprocess holdout。
3. 全部通过完整性 gates 后，再训练最终 history classifier 和 `C/G/S` dense heads。

## 7. 当前最优先的下一步

下一阶段不应继续扩增视觉 prototype，而应先关闭 Part 3 的正式验收：

```text
1500 T2I v2 visual QA
→ export full_t2i_pool_v2
→ Qwen embedding/category re-audit
→ shortcut diagnostics
→ detector-ready v2 manifests
```

随后用确定性、可保存 mask/transform 的本地执行器正式建设 Part 4/5/6/2。当前 27 张 pilot 已足够作为
任务定义、人工标注规范与管线验收用例，不应混入训练集。

## 8. 可复现检查命令

查看 ledger：

```bash
ssh ss420h
cd /data4/xzp/provenance_chain_ai_root
./venv/bin/ai-root --registry pipeline/registries/generators.json status \
  --ledger runs/raise_qwen3vl_full_regen_1500_v2_20260721/tasks.sqlite3
```

重新执行非 strict 机器验证：

```bash
./venv/bin/ai-root verify \
  --output-root datasets/raise_qwen3vl_full_regen_1500_v2_20260721
```

`--strict-qa` 当前应失败，因为 1,500 张仍处于 `review`：

```bash
./venv/bin/ai-root verify --strict-qa \
  --output-root datasets/raise_qwen3vl_full_regen_1500_v2_20260721
```

本地 semantic-alignment 回归测试：

```bash
cd semantic_alignment_pipeline
python3 -m pytest -q
```
