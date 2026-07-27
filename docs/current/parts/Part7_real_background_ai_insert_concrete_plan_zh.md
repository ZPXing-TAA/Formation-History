# Part 7 `real_background_ai_insert` 收口计划

版本：v1.0-draft  
日期：2026-07-26  
编号依据：`formation_history_computational_method_zh.md` 九类形成历史  
当前状态：独立 AI foreground + Real background 的形成边界已明确；asset registry、paired renderer 和 strict 数据未建设

## 1. 目标与形成边界

Part 7 将一个预先独立生成的 AI foreground source 合成到 accepted Real background：

```text
camera background a1
+ independently generated foreground a2
+ deterministic composite
-> real_background_ai_insert
```

严格标签为：

```text
H = real_background_ai_insert
K_visible = 2
background: C=1, G=0
foreground: C=0, G=1
S = inserted semantic support
B = camera/generator transition band
```

AI foreground 必须先作为独立 source node 存在。直接在 Real background 上 inpaint 出对象属于 Part 6；对整张背景做生成式重绘属于 Part 5；最终可见来源数达到 3 个则归 Part 9。

## 2. Source asset 合同

### Real background

- 来自 Part 1 accepted root 和 source-preserving master；
- 与 foreground asset、attempts 和 output 形成一个 connected lineage component；
- background ownership 在最终 split 后冻结。

### AI foreground

- 来自独立 T2I/asset-generation root event，不允许从目标 background 中 inpaint/crop 得到；
- 保存 model/revision、prompt、seed/request、native raster、segmentation/alpha 和 asset hash；
- 透明生成不是前提；可对独立 raster 做人工或工具辅助 segmentation，但最终 alpha 必须人工复核；
- 每个正式 unit 只能绑定一个预注册 AI asset；同 asset 的 replays/variants 不增加独立 source 计数。

## 3. 与 Part 2/8 的 matched composite 设计

Part 2、7、8 使用同一个确定性 renderer schema和同一套 mask/alpha/transform/z-order 字段，避免 composite 工具本身泄露 history label。

Part 7 与 Part 8 建立 paired source-role-swap panel，匹配：

- composition/semantic template；
- foreground category、visible scale 与 placement；
- mask complexity、occlusion 与 z-order；
- shadow、perspective、color-match 和 blend mode；
- canonical 896×896 geometry 与后处理。

两臂只在 source type role 上系统变化。无法做到像素级反事实时必须标 `matched_controlled_contrast`，不得声称 exact counterfactual。

## 4. Renderer、replay 与 dense labels

必须保存：

```text
background source hash
foreground source hash
foreground hard mask and soft alpha
affine/perspective transform
occlusion and z-order
shadow asset/parameters
color/light matching parameters
renderer/runtime version and seed
```

所有 harmonization 必须是冻结的确定性、非生成式操作。生成式 relighting、背景重绘或局部 diffusion 会改变 source graph，不能进入 Part 7 strict。

renderer 从 immutable sources 重放 lossless master；编码前 pixel mismatch 必须为 0。`A/C/G/S/B` 和 mixed-boundary observation mask 从 alpha/source graph 自动派生，source graph 在测试时隐藏。

## 5. Pilot 与正式执行

### Stage 1：asset/renderer fixtures

- 建 AI asset registry、rights/version snapshot 和 alpha annotation schema；
- 与 Part 2 共用 renderer unit tests；
- validator 拒绝非独立 AI asset、缺 alpha、`K_visible != 2` 和生成式 harmonization。

### Stage 2：quota-zero paired pilot

- 先做约 50 个 Part 7/8 paired composition templates；
- 覆盖 ROI 三档、遮挡、阴影、透视和 blend difficulty；
- 100% alpha、source visibility、geometry、replay 和视觉合理性 QA；
- 检查 renderer/mask/asset generator/camera dataset shortcut。

### Stage 3：冻结 production ownership

- 最终 split 后冻结 background、foreground asset 与 Part 8 counterpart ownership；
- primary/reserve 保持 `semantic × ROI × renderer mode × source families`；
- 第一个通过结果计 quota，禁止 best-of，全部 attempts 保留。

### Stage 4：正式构造与审计

- 自动生成 source graph、event ledger、dense labels 和 replay record；
- 视觉失败、额外 source、AI asset 不可见或边界归属不完整直接 reject；
- 全部记录保持 `pending_split`。

## 6. 规模口径

沿用总体计划的 750 candidates、至少 500 strict 作为 planning target；正式整数 quota 等 paired pilot、source availability 和最终 split 后冻结。

## 7. 硬验收条件

- 每个 strict sample 恰好一个 camera background 和一个独立 generator foreground；
- AI foreground 有独立 root event、immutable raster、alpha 与 model provenance；
- 直接 background inpaint 样本为 0；
- Part 2/7/8 renderer 和后处理合同一致；
- pre-encoding replay mismatch=0，逐源 attribution 完整；
- source、asset、attempts、counterpart 和 output 不跨 split；
- 至少报告 camera dataset 与 foreground generator holdout readiness。

## 8. 已确认决策

### P7-C1：AI foreground 生成 roster

**已确认：从 Part 3 已注册 T2I families 中选择可稳定产出可分割主体的多个 families，并保留 generator holdout；不另造未注册匿名生成器。** 精确名单待 asset pilot 后冻结。

### P7-C2：生成式 harmonization

**已确认：strict 中禁止。** 它会引入新的 generator event 并破坏“独立 AI source + 确定性 composite”的标签可解释性。
