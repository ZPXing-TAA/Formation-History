# Part 2 `real_splice` 收口计划

版本：v1.0-draft  
日期：2026-07-26  
编号依据：`formation_history_computational_method_zh.md` 九类形成历史  
当前状态：taxonomy 与确定性构造原则已明确；正式 source-pair registry、renderer、mask/replay fixtures 和 strict 数据均未建设

## 1. 目标与形成边界

Part 2 使用两个最终可见、彼此独立的 camera lineage roots，通过确定性 compositing 形成一张图：

```text
camera receiver root a1
+ camera donor root a2
+ donor support / alpha / transform / z-order
-> deterministic composite
-> real_splice
```

严格标签为：

```text
H = real_splice
K_visible = 2
C = 1 over all source-owned pixels
G = 0 everywhere
S = 1 on the inserted/replaced semantic support
B = boundary derived from the final source-instance partition
```

关键区别不在 `C/G`，而在两个 camera source instances 的 `A_i/R_ij` 不一致。以下情况不属于 Part 2：

- 同一 root 内 copy-move；
- FiveK 同一 `aXXXX` 的 DNG/A-E 版本互拼；
- 三个及以上最终可见独立来源，按优先级归 Part 9；
- 任何 generator source 或生成式 harmonization；
- 只做色彩、裁剪、resize、JPEG 等单源传统处理。

## 2. Source 与 lineage 合同

- receiver 与 donor 必须来自两个独立 Part 1 accepted roots，root ID、decoded hash 和 near-duplicate component 均不同；
- 同一 FiveK `aXXXX` 的所有版本只算一个 root，不允许互为 donor/receiver；
- donor/receiver、segmentation drafts、masks、attempts、replacements 和 composite children 组成一个 connected lineage component；
- 任何一个 source 已归属某 split 后，整个 component 继承该 split；不得跨 split 临时找 donor；
- 正式 source-pair ownership 等最终 detector split 后冻结，split 前只做与正式 roots 隔离的 deterministic fixtures。

source-pair registry 至少记录：

```text
pair_id
receiver_root_id / receiver_asset_sha256
donor_root_id / donor_asset_sha256
donor_object_id / semantic stratum
source dataset / camera metadata
rights and release tiers
lineage_component_id
split = pending_split
```

## 3. Mask、transform 与 renderer 合同

每个 unit 只允许一个 receiver base 和一个 donor semantic unit。必须保存：

- donor extraction mask 的 polygon/RLE JSON 与 `PNG u8`；
- canonical 896×896 中的 affine/perspective transform；
- soft alpha、hard source-instance mask、z-order；
- blend mode、feather radius、color-match 和 non-generative harmonization 参数；
- 插入后的 occlusion、shadow policy 与所有随机 seed；
- renderer/runtime version 和完整参数 hash。

可覆盖 hard paste、feather、传统色彩匹配和非生成式光照 harmonization。任何会重采样或重绘语义内容的生成模型都禁止用于 Part 2 strict renderer。

alpha transition 像素进入 `physically_mixed_boundary/uncertain_region`；二值 source assignment 使用冻结阈值，`B` 覆盖完整 transition band。人工可修 donor mask，但不得在看到最终图后无版本地扩大 source support。

## 4. Deterministic replay 与标签导出

renderer 必须从源资产和 sidecar 自动重放：

```text
load immutable receiver/donor
-> apply frozen donor mask and transform
-> apply frozen alpha/blend/z-order
-> emit lossless pre-encoding composite
-> derive A/C/G/S/B and observation masks
-> apply shared detector-view transform
```

验收比较在统一编码前执行；重放后的 decoded pixels 必须与记录的 pre-encoding raster 完全一致。JPEG 等 nuisance variant 从同一无损 master 派生，不得反向作为 source truth。

## 5. Pilot 与正式执行

### Stage 1：schema 与 negative fixtures

- 建立 source-pair、mask、renderer、event-ledger 和 replay schemas；
- 构造固定小图测试 hard alpha、soft alpha、遮挡、越界和全透明 donor；
- validator 必须拒绝同 lineage pair、`K_visible != 2`、缺 mask、缺 source hash 和生成式 harmonization。

### Stage 2：quota-zero pilot

- 先做约 50 个 source pairs，不计正式 quota；
- 覆盖 RAISE/FiveK 组合、ROI 三档和多种传统 blend difficulty；
- 100% 检查 donor 可见性、几何合理性、mask/alpha 对齐和 replay；
- 运行 camera/dataset、mask-size、blend-mode 和 low-complexity shortcut probes。

### Stage 3：冻结 production registry

- 最终 split 后预注册 primary 与同-stratum reserve pairs；
- pair strata 至少含 `receiver dataset × donor dataset × semantic stratum × ROI × blend mode`；
- replacement 只能在同 strata 内按预注册顺序发生；
- 一个 pair unit 最多一张 accepted output，禁止 best-of，保留全部 rejected attempts。

### Stage 4：正式构造与 QA

- renderer 自动生成 master、dense labels、source graph 和 replay record；
- 100% 机器 gate，100% 视觉 QA；borderline 进入第二人复核；
- 任何额外 source、生成式重绘、source 不可见或 mask/hash 不一致直接 reject；
- 所有记录保持 `pending_split`，直到九类最终 detector split 一次性生成。

## 6. 规模口径

沿用总体计划的 planning target：750 candidates、至少 500 strict。它是容量规划，不是当前冻结 quota；最终整数 quota 在 50-pair pilot、外域政策和 split 冻结后确定。

## 7. 硬验收条件

- 每个 strict sample 恰好两个最终可见独立 camera roots；
- 同 lineage、duplicate 和 near-duplicate source pair 为 0；
- source graph、逐源 mask、alpha、transform、z-order 和 renderer hash 完整；
- pre-encoding replay pixel mismatch 为 0；
- `C/G/S/B/A/R` 可由记录自动导出或明确 observation-masked；
- blend/ROI/camera/dataset 不与 history label 或 split 共线；
- source、attempts、replacements 和 child 不跨 split；
- imagegen visual mockups 只作任务示意，不计 strict 样本。

## 8. 已确认决策

### P2-C1：最终正式数量

**已确认：先执行约 50-pair quota-zero pilot；750 candidate / >=500 strict 仅作 planning target，最终 quota 待 split 和 pilot 后冻结。** 当前继续建设 schema、renderer 和 fixtures。

### P2-C2：blend strata 的最终比例

**已确认：hard/feather/传统 color-light harmonization 均进入 pilot，依据成功率和 shortcut probe 再用 largest-remainder 冻结比例。** 生成式 harmonization 永久不进入 Part 2 strict。
