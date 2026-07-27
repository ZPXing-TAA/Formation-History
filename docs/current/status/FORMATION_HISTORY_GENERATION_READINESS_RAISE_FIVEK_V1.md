# Formation History Generation Readiness: RAISE + FiveK K=64 V1

## 1. 当前状态

- 64/64 clusters 已完成逐簇 contact-sheet 视觉复核。
- 17 个 machine summaries 原样确认，47 个做 prompt-safe rewrite。
- 最终默认目标分布：RAISE + FiveK 全部 12,822 个 semantic units 的 pooled empirical distribution。
- 整数 quota：直接复制每个 camera assignment 的 cluster/split 计数，不做浮点四舍五入。
- Prompt families：64 clusters x 10 = 640，全部唯一。
- Dry-run generation tasks：12,822；unique uint32 seeds：12,822；seed collision：0。
- Execution authorization：`false`，没有启动批量生成。
- 当前 evaluation policy 只是条件候选：RAISE/FiveK group-level test 为 primary in-domain test，VISION 为 untouched external OOD test。

人工式复核的审计 actor 明确记录为 `codex_agent_interactive_visual_audit`，没有伪写成具名人工 reviewer。每个决定绑定对应 contact sheet SHA256；若论文或数据发布要求具名人员签字，可在不改 summary/quota 的情况下追加 owner sign-off 层。

## 2. 正式候选位置

```text
/data0/xzp/dataset/formation-history-derived/semantic-jpeg-proxy-v2/finalization-v1-20260725/generation-readiness/raise-fivek-k64-v1-candidate-external-ood
```

只读 builder：

```text
/data0/xzp/dataset/formation-history-derived/semantic-jpeg-proxy-v2/tools/raise_fivek_generation_readiness_v1_20260725
```

Bundle fingerprint：

```text
c62ad3fbac6491ad9b36d416cff100f2a53afbad977e247687299ed57016261c
```

该目录名显式包含 `candidate-external-ood`，因为用户尚未最终确认 VISION 的 test 角色。它不是 canonical generation authorization。

## 3. 64 个 reviewed summaries 与整数 quota

| C | Train | Val | Test | Total | Reviewed semantic summary |
|---:|---:|---:|---:|---:|---|
| 00 | 166 | 23 | 17 | 206 | Various interior spaces with warm, artificial lighting. |
| 01 | 233 | 32 | 30 | 295 | Snow-covered mountain ranges under clear or partly cloudy skies. |
| 02 | 143 | 18 | 14 | 175 | Pink roses in natural garden settings. |
| 03 | 158 | 19 | 22 | 199 | Public monuments and statues in urban settings. |
| 04 | 139 | 22 | 25 | 186 | Waterfront cityscapes with boats and docks under clear or partly cloudy skies. |
| 05 | 125 | 8 | 16 | 149 | Narrow urban canals lined with historic buildings and small boats. |
| 06 | 199 | 27 | 30 | 256 | Mountain village scenes with snow-dusted roofs and forested peaks. |
| 07 | 135 | 17 | 14 | 166 | Houses with distinct architectural styles in varied residential settings. |
| 08 | 125 | 24 | 16 | 165 | Autumn forest scenes with yellow, orange, and red foliage. |
| 09 | 28 | 3 | 6 | 37 | Live horses and horse figures in outdoor, wintry, ridden, or display settings. |
| 10 | 153 | 18 | 16 | 187 | Overgrown or historic buildings surrounded by vegetation. |
| 11 | 100 | 14 | 12 | 126 | Fountains with flowing water in public or garden spaces. |
| 12 | 186 | 22 | 27 | 235 | Ornate historic buildings, facades, and architectural details. |
| 13 | 159 | 16 | 14 | 189 | Snow-covered winter landscapes with trees and built structures. |
| 14 | 135 | 16 | 13 | 164 | Formal and landscaped gardens with paths, water, and architectural elements. |
| 15 | 134 | 12 | 12 | 158 | Food and drink storefront signs in urban and waterfront settings. |
| 16 | 158 | 9 | 18 | 185 | People using handheld cameras in varied outdoor environments. |
| 17 | 195 | 33 | 36 | 264 | Monumental public squares with colonnades, historic facades, and visitors under clear skies. |
| 18 | 132 | 17 | 15 | 164 | Urban and historic cityscapes viewed from elevated perspectives. |
| 19 | 191 | 29 | 30 | 250 | Mountainous landscapes with varied vegetation and atmospheric conditions. |
| 20 | 242 | 34 | 28 | 304 | Dense forests with tall trees and green undergrowth. |
| 21 | 137 | 16 | 15 | 168 | Sunrise or sunset over water with distant land or urban silhouettes. |
| 22 | 291 | 41 | 47 | 379 | Grand, ornate interiors of historic religious buildings. |
| 23 | 232 | 30 | 31 | 293 | Historic religious towers and facades under varied skies. |
| 24 | 169 | 24 | 24 | 217 | Casual portraits and everyday activities centered on an adult person. |
| 25 | 58 | 11 | 6 | 75 | Herbivorous mammals grazing or standing in grassy fields. |
| 26 | 132 | 19 | 15 | 166 | Riverside urban scenes with bridges, historic buildings, and distant landmarks. |
| 27 | 73 | 6 | 7 | 86 | Costumed figures and displays featuring elaborate attire. |
| 28 | 231 | 27 | 33 | 291 | Sunlit archaeological ruins with stone walls, arches, and columns. |
| 29 | 231 | 26 | 28 | 285 | Children in ordinary indoor and outdoor settings, interacting or posing. |
| 30 | 101 | 12 | 14 | 127 | Arid, rocky landscapes under clear skies. |
| 31 | 350 | 33 | 39 | 422 | Lakes surrounded by forested mountains under cloudy or misty skies. |
| 32 | 122 | 14 | 24 | 160 | Calm water bodies under clear skies with surrounding vegetation and built structures. |
| 33 | 131 | 12 | 14 | 157 | Decorative timepieces displayed in museum or gallery settings. |
| 34 | 168 | 20 | 22 | 210 | People in social or casual settings. |
| 35 | 74 | 6 | 10 | 90 | Dogs in varied outdoor environments. |
| 36 | 160 | 27 | 13 | 200 | Weathered industrial and rustic materials showing age and decay. |
| 37 | 138 | 15 | 19 | 172 | Rolling rural landscapes under varied skies. |
| 38 | 178 | 11 | 17 | 206 | Snow-covered mountains, forests, and open fields under varied skies. |
| 39 | 41 | 4 | 6 | 51 | Grave markers and memorials in cemetery settings. |
| 40 | 195 | 31 | 28 | 254 | Mountainous landscapes with trails and vegetation under varied skies. |
| 41 | 217 | 26 | 22 | 265 | Yellow wildflowers in natural grassy environments. |
| 42 | 153 | 25 | 16 | 194 | Dining table settings with glassware, tableware, candles, and food. |
| 43 | 86 | 11 | 8 | 105 | Urban walls and transit spaces decorated with murals, graphic panels, or graffiti. |
| 44 | 298 | 31 | 35 | 364 | Mountain terrain with varied rock formations and sparse vegetation under mixed skies. |
| 45 | 184 | 22 | 20 | 226 | Public street festivals and parades with costumed participants and spectators. |
| 46 | 145 | 20 | 20 | 185 | Birds resting or standing on natural and built surfaces. |
| 47 | 185 | 17 | 23 | 225 | People gathered outdoors in varied social groupings. |
| 48 | 226 | 21 | 19 | 266 | Classical stone sculptures displayed in ornate interior spaces. |
| 49 | 172 | 25 | 23 | 220 | Historic stone and brick fortifications, courtyards, and towers. |
| 50 | 155 | 17 | 22 | 194 | Specialty shops and market displays with varied merchandise. |
| 51 | 200 | 31 | 29 | 260 | Urban residential buildings with balconies and varied architectural styles. |
| 52 | 176 | 25 | 16 | 217 | Nighttime urban scenes with crowds, streetlights, and historic architecture. |
| 53 | 276 | 37 | 31 | 344 | Colorful flowering bulbs in varied stages of bloom. |
| 54 | 155 | 14 | 14 | 183 | Coastal cliffs, rocky shorelines, and open ocean views. |
| 55 | 174 | 20 | 22 | 216 | Still water bodies reflecting surrounding forests and skies. |
| 56 | 95 | 10 | 8 | 113 | Classic and vintage automobiles in streets or display settings. |
| 57 | 147 | 11 | 24 | 182 | Upward-looking outdoor views dominated by open sky, with trees, people, towers, or building edges. |
| 58 | 177 | 20 | 20 | 217 | Urban street scenes with pedestrians and historic architecture. |
| 59 | 99 | 25 | 22 | 146 | Blooming ornamental trees with pink or white flowers. |
| 60 | 156 | 16 | 14 | 186 | People gathered indoors for presentations, meetings, or discussions. |
| 61 | 127 | 17 | 17 | 161 | Modern architecture with glass, metal, and geometric structural elements. |
| 62 | 76 | 9 | 12 | 97 | Ducks swimming, foraging, or resting in water environments. |
| 63 | 149 | 13 | 25 | 187 | Urban street scenes with pedestrians, vehicles, and varied buildings. |
| **Total** | **10,276** | **1,261** | **1,285** | **12,822** | |

RAISE/FiveK source totals分别为 7,822 / 5,000。Source-conditioned 和 source/split-conditioned 计数保留在 quota 文件里作为审计字段；默认生成目标不做 0.5/0.5 source rebalance，因为当前 camera pool 的训练采样是每个 semantic unit 一次。

## 4. Prompt contract

正式 prompt 文件：

```text
prompt_families.jsonl
```

规则：

1. 每个 cluster 10 个 content-only family，共 640 个；所有 prompt 文本唯一。
2. 每簇通过 SHA256 排序分配 8 train、1 validation、1 test family，family index 不固定对应某个 split。
3. 相同宽语义可以跨 split；同一 concrete family 不能跨 split。
4. Prompt 不包含 RAISE、FiveK、FODB、VISION、split、device、camera model、ISP、WB、RAW/DNG/TIFF/JPEG proxy 等元数据。
5. 地点专名、推断身份和像素无法确认的材质/物种被泛化。例如 Vatican、Eiffel、Venetian、Roman/European、women/men 不进入正式 prompts。
6. Prompt 是 reviewed cluster abstraction + visible elements + setting/activity/lighting/spatial arrangement，不使用 source image ID、root caption 或 representative path。

示例：

```text
Narrow urban canals lined with historic buildings and small boats. Visible elements: arched bridges. Setting: waterway between old buildings. Activity: strolling. Lighting: daylight. Spatial arrangement: perspective.

Upward-looking outdoor views dominated by open sky, with trees, people, towers, or building edges. Visible elements: tower. Setting: upward architectural view. Activity: pointing. Lighting: bright daylight. Spatial arrangement: low angle.
```

## 5. Generator quota

使用五个已登记 production generators；Z-Image-Turbo 不进入 production pool。

| Generator | Train | Val | Test | Total |
|---|---:|---:|---:|---:|
| `gen_flux1_dev_001` | 2,055 | 252 | 257 | 2,564 |
| `gen_qwen_image_2512_001` | 2,055 | 252 | 257 | 2,564 |
| `gen_z_image_001` | 2,055 | 253 | 257 | 2,565 |
| `gen_sd35_medium_001` | 2,055 | 252 | 257 | 2,564 |
| `gen_sd35_large_001` | 2,056 | 252 | 257 | 2,565 |

每个 cluster/split 内先做均分，再用 SHA256 rotating tie-break 分配整数余数；局部五 generator 差值 <= 1，按 split 汇总差值也 <= 1。Generator registry SHA256 为：

```text
047a57537f36cdbbdfb3575c57e2b39a99f2098779a50d40123886f18a85d30f
```

Registry identity、pipeline、默认生成参数和每个 record hash 已冻结。实际执行前仍必须为每个本地 model snapshot 建 content-manifest SHA256；没有 weight binding 不允许启动。

## 6. Seed、retry 与 lineage

Seed 公式：

```text
uint32(SHA256(readiness_plan_id|generator_id|prompt_family_id|cluster_split_ordinal)[:8])
```

- 12,822 个 task 生成 12,822 个不同 uint32 seed。
- 发生 seed collision 时 builder 直接失败，不隐式加 salt。
- Runtime retry 保持 task ID、generator、prompt、seed、split 和 lineage root 不变，只增加 attempt。
- 确定性质量失败不能静默换 seed；任务标为 unresolved，后续必须显式定义 replacement contract。
- 所有 retry、RAW-to-RGB、post-processing、crop、augmentation 和 re-encode descendants 继承 generation root split。
- 同一 prompt-family/seed lineage 跨 split 为硬错误。

## 7. VISION：唯一 test 与外域 test 的区别

### VISION 作为唯一 test

- 最终指标只在 VISION 手机图像上报告。
- 训练 camera 侧仍只有 RAISE/FiveK 相机图像时，指标同时包含 formation generalization 和相机到手机的 capture-domain shift。
- 模型失败时无法判断是在识别生成痕迹上失败，还是只对手机成像链不适配。
- 当前 RAISE/FiveK test quota 与 test tasks 不能作为最终 test 继续使用；需要先将 VISION 零参考地嵌入现有 centers、统计其 semantic distribution，再重算 test prompts/quotas。

### VISION 作为 external OOD test

- RAISE/FiveK group-level test 是 primary in-domain test，root/descendant 与 train 完全隔离。
- 该指标更接近回答“在相同 capture family、不同 scene lineage 下，formation detector 是否泛化”。
- VISION 完全不参与 center fit、summary、prompt、quota 和调参，只作为手机 OOD stress test 单独报告。
- 最终得到两个不混淆的指标：in-domain formation generalization + smartphone OOD robustness。

在当前“训练 camera 侧没有手机图”的前提下，推荐 VISION 作为 external OOD test。若后续补充手机训练域，才值得重新评估 VISION 是否升级为唯一 primary test。

## 8. Artifact hashes 与验证

| Artifact | SHA256 |
|---|---|
| `bundle_manifest.json` | `a0c9bb5e3b55f808862916c35975a96c793c17eb694dce726a46b10af740b04f` |
| `manual_visual_review_ledger.jsonl` | `89862026945cc97d013863e735b8d64004745af5c8056d8deb13590b02a46756` |
| `semantic_target_quotas.json` | `c36e70f207d36b77b46212a387fc6d592f3b4f816db3d37a622fa03df6937fdb` |
| `prompt_families.jsonl` | `8a35b23a1a866c3f0f21dbb976d19e0f1b434a5687a31427af3ee97283edcbd2` |
| `generation_tasks.dry_run.jsonl` | `ad9ad856f7f9da8407e0a76e0cad8652e0b777fc1f3ed0a3d53286830b7ee098` |
| `generation_contract.json` | `c9c4d4a8877a2480f3b8cca8e4fae8a65329231417196fa08ffcbbed85a41554` |

验证结果：

- Independent rebuild：六个文件 SHA256 全部一致。
- Full local tests：`167 passed, 158 subtests passed`。
- Prompt family crossing：0。
- Seed collision：0。
- Writable remote files：0。
- Staging/rerun remnants：0。
- vLLM/API server processes：0。
- Bulk generation：未启动。
