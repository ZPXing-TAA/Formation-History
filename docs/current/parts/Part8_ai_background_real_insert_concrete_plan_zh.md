# Part 8 `ai_background_real_insert` 收口计划

版本：v1.0-draft  
日期：2026-07-26  
编号依据：`formation_history_computational_method_zh.md` 九类形成历史  
当前状态：与 Part 7 的 source-role-swap 原则已明确；AI background/Real foreground registries、paired pilot 和 strict 数据未建设

## 1. 目标与形成边界

Part 8 将一个独立 camera foreground source 合成到 AI background：

```text
generator background a1
+ camera foreground a2
+ deterministic composite
-> ai_background_real_insert
```

严格标签为：

```text
H = ai_background_real_insert
K_visible = 2
background: C=0, G=1
foreground: C=1, G=0
S = inserted semantic support
B = generator/camera transition band
```

最终达到三个可见来源时归 Part 9。若所谓 Real foreground 来自 AI 重绘、同一 camera root 的 copy-move 或来源不可追溯，则不得进入 Part 8 strict。

## 2. Source 合同

### AI background

- 首版优先使用 Part 3 accepted T2I root，确保背景是单一、独立 generator instance；
- Part 4 global-I2I background 可进入有版本的 diagnostic panel，但不得与 T2I background 静默混合；
- 保存 model/revision、prompt、seed/request、native raster、root ID 与 generator-family metadata。

### Real foreground

- 来自与背景无关的 Part 1 accepted camera root；
- 保存原始 camera lineage、foreground hard mask、soft alpha 和 extraction revision；
- FiveK 同一 `aXXXX` 只算一个 root；同源版本不可伪装成独立 foreground；
- 分割工具只提供可编辑草稿，最终 mask/alpha 必须人工复核并签名。

background、foreground、Part 7 counterpart、attempts、replacements 和 output 必须归入同一 connected lineage component。

## 3. Part 7/8 paired source-role swap

Part 8 与 Part 7 共用：

- composition template 与 semantic class；
- foreground visible scale、placement、mask complexity；
- transform、occlusion、z-order、shadow 和 blend strata；
- renderer/runtime、canonical geometry 与后处理。

paired registry 显式记录两臂的 source roles：

```text
Part 7: camera background + generator foreground
Part 8: generator background + camera foreground
```

不要求两个 foreground 像素相同，但要求内容类别、可见面积和 compositing difficulty 可比。所有 paired claim 都由 registry cross-reference 验证。

## 4. Renderer、replay 与标签导出

Part 8 复用 Part 2/7 的确定性 renderer，不建立 label-specific compositing path。必须保存逐源 hash、mask/alpha、transform、z-order、shadow、color/light match、seed 和 renderer version。

生成式 harmonization、局部 diffusion relighting 或背景二次重绘禁止进入 strict。lossless master 必须可由 source graph 重放，编码前 pixel mismatch=0；`A/C/G/S/B` 与 uncertainty region 自动派生。

## 5. Pilot 与正式执行

### Stage 1：source registries 与 negative fixtures

- 建 AI background registry、Real foreground registry 与 paired template schema；
- validator 拒绝缺 camera lineage、背景非独立 generator root、`K_visible != 2`、mask/alpha 缺失；
- 用固定 assets 验证 Part 7/8 使用同一 renderer path。

### Stage 2：约 50 个 paired templates

- 与 Part 7 同步构造，不单独挑容易样本；
- ROI 三档、遮挡、阴影、透视、blend difficulty 分层；
- 100% source visibility、mask/alpha、replay 和视觉 QA；
- 检查 background generator、foreground camera dataset、extraction tool 和 renderer shortcut。

### Stage 3：production ownership 与 reserve

- 最终 split 后冻结两臂 source ownership；
- reserve 只在同 `semantic × ROI × source families × renderer mode` 内顺序补位；
- 不要求 complete-case 才允许单臂 accepted，但自然共同通过的 pair panel 单独报告；
- 禁止 best-of，保留全部 attempts 与 failure taxonomy。

### Stage 4：正式构造与 pending split

- 自动导出 source graph、dense labels、event ledger 和 replay audit；
- provenance、mask、hash、visible source 或 pair reconciliation 失败直接 reject；
- 所有 records 保持 `pending_split`。

## 6. 规模口径

沿用总体计划的 750 candidates、至少 500 strict 作为 planning target；最终 quota 与 Part 7 成对冻结，不以某一臂成功率单独扩张。

## 7. 硬验收条件

- 每个 strict sample 恰好一个 generator background 和一个独立 camera foreground；
- Real foreground 的 camera root、mask 与 extraction revision 可追溯；
- Part 7/8 的 renderer、ROI、blend 和后处理 strata 可比；
- 生成式 harmonization 和匿名 source 为 0；
- pre-encoding replay mismatch=0，逐源 attribution 完整；
- source-role、generator/camera family 和 split 不形成 shortcut；
- source、counterpart、attempt 和 output 不跨 split。

## 8. 已确认决策

### P8-C1：AI background 类型

**已确认：strict 主池先用 Part 3 T2I backgrounds；Part 4 I2I backgrounds 单列 diagnostic。** 这能保持首版 background provenance 单一清晰，同时不永久排除更复杂背景。

### P8-C2：paired complete-case

**已确认：不作为单臂准入门槛；自然共同通过的 pair 另建分析 panel。** 这样避免只保留两臂都容易合成的 composition selection bias。
