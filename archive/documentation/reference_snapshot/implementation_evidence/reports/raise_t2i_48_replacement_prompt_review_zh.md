# RAISE-guided T2I：Cluster 8/21/27 已确认映射与 48 张最小修复 Prompt

更新日期：2026-07-21

## 先看结论

本轮不删除任何 Real，也不把 `1,262 + 1,262` 诊断子集当作主训练集。

我已从服务器下载 Cluster 8、21、27 的 detector-facing Real 代表图；以下映射已由用户于 2026-07-21 确认并写入正式配置：

| Cluster | Real 数 | 当前 T2I 数 | 成图内容 | 已确认 category | 结论 |
|---:|---:|---:|---|---|---|
| 8 | 15 | 0 | 旋转木马、游乐场和密集游客 | `people_and_public_activities` | 从 `other_long_tail` 移入；建议至少有 3 个新 prompt 覆盖这一模式 |
| 21 | 135 | 1 | 湖泊、山地、林地、岸边村镇 | `natural_landscapes` | 原映射正确；由 prompt-only 复核升级为 Real representative 复核 |
| 27 | 14 | 0 | 奶酪制作、奶酪熟成架和食品生产空间 | `objects_food_and_still_life` | 从 `other_long_tail` 移入；建议至少有 3 个新 prompt 覆盖这一模式 |

映射调整后，接受样本的 category-level 替换总量仍然是 48 张，但补充类别会从原来的 `20/10/7/5/5/1` 修正为：

```text
streets_and_urban_environments     20
objects_food_and_still_life        10
people_and_public_activities        8
natural_landscapes                  5
other_long_tail                     4
transportation_and_infrastructure   1
                                      --
total                               48
```

对应地，从过量类别中移出或替换 48 张：

```text
architecture_and_historic_sites    32
night_and_low_light                 13
animals_and_plants                   3
                                      --
total                               48
```

> 已确认：Cluster 8 归入 `people_and_public_activities`，Cluster 27 归入 `objects_food_and_still_life`。正式 category map 和 quota artifacts 已更新。

## 本地代表图

服务器来源：

```text
ss420h:/data4/xzp/provenance_chain_ai_root/detector_ready/raise_t2i_qwen3vl_v1_20260720/images/
```

本地目录：

```text
../artifacts/raise_t2i_detector_ready_20260720/review/cluster_representatives_8_21_27/
```

选样方法：按 `camera_assignments.jsonl` 中 `cluster_similarity` 从高到低，每个 cluster 取前 12 张。Cluster 8 和 27 的联系表已分别覆盖 12/15 和 12/14，Cluster 21 覆盖中心附近的 12/135。

### Cluster 8：旋转木马、游乐场和人群

![Cluster 8 Real representatives](../artifacts/raise_t2i_detector_ready_20260720/review/cluster_representatives_8_21_27/contact_sheet_cluster_8.jpg)

观察：前 11 张均以旋转木马及周围游客为核心；第 12 张仍是遮棚下的密集公共活动人群。这个 cluster 不是不可解释的长尾，主语义是公共休闲活动。

### Cluster 21：山地湖泊

![Cluster 21 Real representatives](../artifacts/raise_t2i_detector_ready_20260720/review/cluster_representatives_8_21_27/contact_sheet_cluster_21.jpg)

观察：12 张全部稳定表现为湖面、山地、林地和远处建筑。原来的 `natural_landscapes` 映射成立。

### Cluster 27：奶酪生产和熟成空间

![Cluster 27 Real representatives](../artifacts/raise_t2i_detector_ready_20260720/review/cluster_representatives_8_21_27/contact_sheet_cluster_27.jpg)

观察：12 张全部是奶酪制作、搬运或熟成环境。它是小规模但语义高度一致的食品生产模式，应归入包含 food 的类别，而不是留在未解释长尾。

## 拟调整后的完整 category quota

以下按完整 7,844 张 Real 重新聚合，并对 1,500 个 T2I 目标做 largest-remainder 分配。Cluster 8 和 27 的 category 已正式调整，其他 cluster 不变。

| Category | Real 数 | Real 占比 | T2I 目标 | 当前 T2I | 目标减当前 | 动作 |
|---|---:|---:|---:|---:|---:|---|
| Animals and plants | 713 | 9.09% | 136 | 139 | -3 | 移出/替换 3 |
| Architecture and historic sites | 2,153 | 27.45% | 412 | 444 | -32 | 移出/替换 32 |
| Indoor daily scenes | 188 | 2.40% | 36 | 36 | 0 | 保持 |
| Natural landscapes | 2,684 | 34.22% | 513 | 508 | +5 | 补 5 |
| Night and low-light | 124 | 1.58% | 24 | 37 | -13 | 移出/替换 13 |
| Objects, food, and still life | 560 | 7.14% | 107 | 97 | +10 | 补 10，其中 3 条覆盖 Cluster 27 |
| Other long-tail | 53 | 0.68% | 10 | 6 | +4 | 补 4 |
| People and public activities | 404 | 5.15% | 77 | 69 | +8 | 补 8，其中 3 条覆盖 Cluster 8 |
| Streets and urban environments | 881 | 11.23% | 169 | 149 | +20 | 补 20 |
| Transportation and infrastructure | 84 | 1.07% | 16 | 15 | +1 | 补 1 |
| **合计** | **7,844** | **100%** | **1,500** | **1,500** | **0** | **补 48、移出/替换 48** |

## 当前生成决策

用户已允许旧 1,500 张 T2I 全部弃用并重新生成。首选执行方式因此改为：在新目录构建完整
1,500 张 v2，旧 v1 只在 v2 验收前保留作回退，验收后再归档或删除。这样不会因只保留旧池中
“看起来较好”的图而引入选择偏差。

本文的 48 条 prompts 继续保留，定位改为：

- 完整重建前的重点语义覆盖/冒烟生成集合；
- 若完整重建中某些类别实际落空，用作定向 retry；
- 若最终仍选择保留 v1，用作最小修复方案。

完整 v2 不能把这 48 条机械重复扩展到 1,500 张；其余 tasks 仍需从完整 Real distribution 和
已复核 category/cluster 内容构造多样化 prompts。

## Prompt 共同约束

下面 48 条是 base prompts。接受数量目标是 48 张；实际执行建议每条先生成 2 个候选，再经人工 QA 每条保留 1 张。

共同 negative prompt：

```text
illustration, painting, CGI, 3D render, vector graphic, poster, collage, watermark, fantasy stylization, cinematic color grading, excessive HDR, oversmoothed surfaces, studio product lighting, perfect symmetry, implausible anatomy, duplicated people, garbled prominent text
```

共同生成原则：

- 保持普通相机记录感，不加入具体艺术家、旅游宣传片或电影摄影措辞。
- 主体位置、拍摄距离、天气、光照和遮挡应有变化，不反复使用完美中央构图。
- 若替换某个旧 T2I，优先沿用被替换样本的 `generator_id` 和 split，以免破坏 generator/split 分布。
- Prompt 只决定候选任务；最终 category 由生成图重新 embedding 和人工 QA 确认。

## 48 条 replacement prompts

### A. Streets and urban environments：20 条

| ID | Prompt |
|---|---|
| U01 | Create a natural, unstaged camera photograph showing an ordinary residential side street just after light rain, with compact parked cars, recycling bins, wet pavement, and two pedestrians partly hidden by vehicles. Use overcast daylight, an eye-level off-center viewpoint, and documentary photographic rendering with normal imperfections. |
| U02 | Create a natural, unstaged camera photograph showing a narrow old-town alley with weathered plaster walls, bicycles, laundry, utility pipes, and a few residents moving through the scene. Use mixed midday sun and deep shadow, a slightly tilted handheld viewpoint, and realistic spatial clutter. |
| U03 | Create a natural camera photograph taken across a broad city intersection, showing a public bus, cyclists, traffic lights, mixed storefronts, and pedestrians waiting at different corners. Use flat cloudy daylight, moderate depth, and an unpolished observational composition. |
| U04 | Create a documentary-style camera photograph of a small neighborhood square as a morning market is being dismantled, with empty crates, folding tables, a delivery van, and scattered shoppers. Use soft late-morning light and an ordinary diagonal viewpoint rather than a centered composition. |
| U05 | Create a natural, unstaged camera photograph showing a canal-side urban walkway with metal railings, the rear facades of mixed apartment buildings, moored utility boats, and several distant pedestrians. Use neutral overcast light, realistic reflections, and casual framing. |
| U06 | Create an ordinary camera photograph of a dense city rooftop view seen from a modest apartment balcony, with antennas, air-conditioning units, chimneys, uneven rooflines, and hazy hills in the distance. Use pale afternoon light and slightly obstructed foreground framing. |
| U07 | Create a natural camera photograph showing a quiet suburban street with modest detached houses, hedges, driveways, curbside bins, and one resident walking a dog. Use neutral daylight, eye-level perspective, and realistic everyday disorder. |
| U08 | Create an unstaged camera photograph of commuters using concrete steps and a tiled pedestrian underpass, with fluorescent fixtures mixing with daylight from the exit. Include partial occlusion, worn surfaces, and a practical wide-angle composition without dramatic lighting. |
| U09 | Create a natural documentary photograph of a cobbled town plaza during the off-season, with scattered cafe chairs, a small delivery vehicle, ordinary surrounding buildings, and only a few passersby. Use mild overcast weather and imperfect asymmetrical framing. |
| U10 | Create an everyday camera photograph of a riverside city street with parked cars, mid-rise apartment blocks, leafless trees, guardrails, and pedestrians in the middle distance. Use weak winter sunlight, subdued colors, and an unplanned roadside viewpoint. |
| U11 | Create a natural camera photograph of a neighborhood bus stop beside mixed-use buildings, showing a small group waiting at different distances, parked bicycles, utility poles, and ordinary street signs that are not visually dominant. Use cloudy daylight and plausible crowd spacing. |
| U12 | Create a documentary-style photograph of a street beside a small construction site, with temporary barriers, uneven pavement, stacked materials, and pedestrians walking around the obstruction. Use hard midday light, ordinary exposure, and a slightly messy composition. |
| U13 | Create an unstaged camera photograph of a steep lane in a hillside town, with stone steps, parked scooters, weathered walls, drainpipes, and residents partly visible around a bend. Use mixed light and shadow with realistic handheld perspective. |
| U14 | Create a natural camera photograph showing a neighborhood park path crossing between city blocks, with benches, mature trees, a jogger, a dog walker, and apartment facades visible through foliage. Use soft daylight and non-heroic medium-distance framing. |
| U15 | Create an ordinary camera photograph of a wet commercial side street at early dusk, with shop windows beginning to glow, delivery bicycles, puddles, and several people in coats. Keep the exposure plausible and subdued, without neon spectacle or cinematic grading. |
| U16 | Create a natural, unstaged photograph of a shared courtyard between apartment blocks, with parked bicycles, drying laundry, planters, utility doors, and a few residents passing through. Use diffuse daylight and a slightly elevated window-level viewpoint. |
| U17 | Create a documentary camera photograph of a small bridge over a residential canal, with a cyclist crossing, compact row houses, parked cars, railings, and ordinary waterside clutter. Use cool cloudy weather and casual off-center framing. |
| U18 | Create a natural camera photograph of a modest corner shop and the surrounding sidewalk, with parked bicycles, stacked delivery boxes, a customer entering, and pedestrians passing without posing. Use normal afternoon daylight and realistic but non-legible incidental signage. |
| U19 | Create an unstaged street photograph showing tram tracks running through a mixed residential and commercial avenue, with overhead wires, cars, trees, and pedestrians at different depths. Use flat daylight and an ordinary curbside viewpoint. |
| U20 | Create a natural documentary photograph of public stairs and terraces connecting two streets, with mixed building facades, railings, small landings, and several pedestrians partly obscured by the geometry. Use soft daylight and a practical wide-angle view. |

### B. Objects, food, and still life：10 条

| ID | Focus | Prompt |
|---|---|---|
| O01 | Cluster 27 | Create a natural, unstaged camera photograph inside a small cheese-making workshop, showing several large cheese wheels resting in metal molds, stainless vats, wet reddish flooring, shelves, and one worker at the far end. Use warm fluorescent light, strong room depth, and documentary rendering. |
| O02 | Cluster 27 | Create an ordinary camera photograph looking down a narrow cheese-aging cellar aisle, with irregular rows of pale cheese wheels on tall wooden racks, a concrete floor, ventilation pipes, and one bright utility light in the distance. Keep the viewpoint slightly off-center and the surfaces realistically worn. |
| O03 | Cluster 27 | Create a documentary-style photograph of workers moving fresh cheese molds across a functional dairy production room, with stainless worktables, buckets, drains, shelves, and mixed window and fluorescent light. Keep people secondary to the food-production environment and preserve plausible equipment layout. |
| O04 | Everyday table | Create a natural camera photograph of a cluttered kitchen table after breakfast, with partly used cups, bread, fruit, utensils, folded paper, crumbs, and chairs at uneven angles. Use ordinary window light, an oblique standing viewpoint, and no product-photo styling. |
| O05 | Market food | Create an unstaged photograph of a neighborhood produce stall with mixed fruit and vegetables in mismatched crates, handwritten price cards that are not prominent, bags, scales, and gaps where items were sold. Use diffuse outdoor light and realistic visual clutter. |
| O06 | Bakery | Create a natural camera photograph of a working bakery counter near closing time, with uneven loaves, trays, crumbs, tongs, paper bags, and partially empty shelves. Use mixed warm interior and cool window light, without polished advertising composition. |
| O07 | Museum objects | Create an ordinary camera photograph through a museum display case containing several small utilitarian artifacts, labels, reflections, fingerprints on glass, and nearby room details. Use neutral indoor lighting and an angled viewpoint that avoids perfect symmetry. |
| O08 | Workshop objects | Create a documentary photograph of a used workshop bench covered with hand tools, screws, cables, wood offcuts, dust, and an unfinished repair. Use a single window plus overhead utility light and realistic disorder rather than a styled flat lay. |
| O09 | Pantry | Create a natural camera photograph of crowded pantry shelves holding plain jars, tins, folded cloths, baskets, and mismatched containers, with a stool and shopping bag partly blocking the lower shelf. Use dim household light and an ordinary eye-level viewpoint. |
| O10 | Leftover meal | Create an unstaged camera photograph of an outdoor picnic table near the end of a meal, with plates, bread, fruit, bottles, napkins, crumbs, and bags arranged by use rather than design. Use patchy shade, mixed focus, and believable casual clutter. |

### C. People and public activities：8 条

| ID | Focus | Prompt |
|---|---|---|
| P01 | Cluster 8 | Create a natural, unstaged camera photograph of a traditional carousel at a crowded local fair, with painted horses, hanging globe lights, parents and children partly blocking the foreground, and the full ride only partly visible. Use daylight mixed with warm bulbs and a casual handheld viewpoint. |
| P02 | Cluster 8 | Create an ordinary documentary photograph taken beside a carousel queue, showing families in winter coats, ride poles, decorative panels, a cropped horse, and people looking in different directions. Use flat afternoon light, close foreground occlusion, and no centered hero subject. |
| P03 | Cluster 8 | Create a natural camera photograph of a carousel operating beneath a striped market canopy, with a dense crowd, hanging lights, overlapping faces, stalls at the edges, and uneven exposure across the scene. Keep the composition busy, plausible, and observational. |
| P04 | Community sport | Create an unstaged camera photograph of an amateur football match viewed from the sideline, with players spread across the field, substitutes, a small audience, fences, and ordinary neighborhood buildings beyond. Use cloudy daylight and medium-distance framing. |
| P05 | Parade | Create a documentary street photograph of a local daytime parade passing through a modest town center, with participants, spectators, barriers, and people partially obscuring one another. Use natural daylight and realistic crowd spacing without theatrical color grading. |
| P06 | Indoor sport | Create a natural camera photograph from the side of a small indoor sports arena, showing players in motion, rows of spectators, railings, utility lighting, and empty seats mixed with occupied sections. Allow modest motion blur and uneven white balance. |
| P07 | Street performance | Create an unstaged photograph of two street musicians performing for a small semicircle of onlookers in a public square, with instrument cases, passersby crossing behind them, and surrounding buildings visible. Use ordinary afternoon light and an off-axis viewpoint. |
| P08 | Neighborhood festival | Create a natural documentary photograph of a neighborhood outdoor festival with simple food stalls, folding tables, families, volunteers, and people moving in several directions. Use overcast daylight, layered crowd depth, and an unpolished wide composition. |

### D. Natural landscapes：5 条

| ID | Focus | Prompt |
|---|---|---|
| L01 | Cluster 21 | Create a natural camera photograph of a broad pale-green lake bordered by forested hills, with a small village and hazy mountain layers in the distance. Use flat midday light, a quiet shoreline viewpoint, and ordinary documentary framing rather than a dramatic vista. |
| L02 | Cluster 21 | Create an unstaged landscape photograph from a reed-covered lakeshore, showing rippled water, a wooded peninsula, steep mountains, and a few distant buildings. Use soft overcast weather, foreground vegetation, and realistic atmospheric haze. |
| L03 | Cluster 21 | Create a natural camera photograph taken from a simple wooden boardwalk beside a mountain lake, with railings entering the foreground, cliffs across the water, sparse trees, and an overexposed patch of sky. Keep the composition practical and non-iconic. |
| L04 | Cluster 21 | Create an ordinary landscape photograph of a forested mountain lake on a breezy day, with wind ripples, evergreen branches partly blocking the view, a few distant houses, and low cloud caught on the slopes. Use subdued colors and realistic depth. |
| L05 | Cluster 21 | Create a natural camera photograph across a lake toward green foothill farmland, scattered houses, a distant snow-touched ridge, and a large cloudy sky. Use normal daylight, mild haze, and a slightly unbalanced handheld composition. |

### E. Other long-tail：4 条

| ID | Prompt |
|---|---|
| R01 | Create a natural, unstaged camera photograph of a weathered outdoor sculpture garden, with several irregular stone forms placed among grass, shrubs, paths, and ordinary park furniture. Use cloudy daylight, medium distance, and a visitor's casual viewpoint. |
| R02 | Create a documentary-style photograph of an unusual public art installation on a plain municipal plaza, with maintenance covers, benches, a few passersby, and surrounding practical buildings. Use overcast light and avoid monumental or perfectly symmetrical framing. |
| R03 | Create an ordinary camera photograph of a large rusted industrial object displayed outdoors near trees and a gravel path, with an information stand, fencing, and visitors in the distance. Use neutral daylight and realistic weathering without stylization. |
| R04 | Create a natural photograph of an uncommon sculptural fountain in a neighborhood park, with exposed pipes, stained stone, fallen leaves, surrounding paths, and people using the space without posing. Use soft daylight and an oblique documentary viewpoint. |

### F. Transportation and infrastructure：1 条

| ID | Prompt |
|---|---|
| T01 | Create a natural, unstaged camera photograph of a small regional railway station on an overcast day, with a parked local train, parallel tracks, platform shelters, signals, utility cabinets, and a few waiting passengers at different distances. Use an ordinary platform-end viewpoint and documentary photographic rendering. |

## 旧 T2I 的替换优先级

还不能仅凭 category 标签指定最终删除 ID；需要查看现有 T2I 成图。先在过量类别中按下列顺序标记候选，再从每个 generator 内一对一替换：

1. 明显乱码文字、伪商标或水印。
2. 人脸、手、肢体、重复人物或空间关系错误。
3. 过度电影感、过度 HDR、完美对称、中心地标和旅游广告式构图。
4. 过度干净的图库/商品摄影风格，缺少普通相机记录中的遮挡和杂乱。
5. 与同类 T2I 高度重复的主体、构图或色彩模式。
6. 最后才按 category 过量程度处理合格图；不能为了凑数删除 Real。

移出目标：Architecture 32、Night 13、Animals/plants 3。若某一 generator 的失败样本不足，应跨 category 选其余过量样本，但应保持最终五个 generator 的总量尽可能接近原来的 300/个。

## 执行与验收顺序

1. Cluster 8/21/27 映射已确认；category map 与 quota artifacts 已更新。
2. 按确认后的 10 个 category quotas 构造完整 1,500 条 v2 tasks，并保持 5 个 generators 各 300 张。
3. 在新 dataset/run 目录生成 v2；不要覆盖或先删除旧 v1。
4. 先用本文 48 条重点 prompts 做小规模冒烟生成，再继续完整任务；失败项定向 retry，不自动收入数据。
5. 对 v2 做逐图 QA、decoded RGB duplicate、perceptual/lineage split、metadata、缺图和孤儿图检查。
6. 对通过 QA 的完整 v2 重新提取 Qwen embedding，并重算 category distribution 和 cluster diagnostics。
7. 重跑 path、cluster-only、low-complexity 和 Qwen linear probes。Probe 只报告诊断变化，不作为数据硬退出门槛。
8. v2 验收通过后再归档或删除旧 v1，并重建 `full_t2i_pool` 与默认 `7,844 Real + 1,500 T2I` manifest；`semantic_matched_diagnostic_subset` 只用于诊断。

## 本轮不做的事

- 不删除或缩减 7,844 张完整有效 Real。
- 不把 Cluster 21 的 cluster-level `+25` 当成必须生成 25 张的硬配额；本轮 category-level 只补 5 张 landscapes。
- 不直接把 96 张候选全部纳入数据。
- 不根据 prompt 文本宣告分布已经修复；必须以生成图的 embedding 和人工 QA 为准。
- 不把本轮 T2I 修复表述为完整 formation history benchmark 已完成。
