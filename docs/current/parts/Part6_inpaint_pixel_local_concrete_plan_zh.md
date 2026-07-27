# Part 6 `inpaint_pixel_local` 收口计划

版本：v1.0-draft  
日期：2026-07-26  
编号依据：`formation_history_computational_method_zh.md` 九类形成历史  
当前状态：与 Part 5 的 matched-family 原则、mask 外像素保持和标签口径已确定；inpainting roster、runner 与 strict 数据未建设

## 1. 目标与形成边界

Part 6 从 accepted Part 1 Real source 出发，只在显式 causal mask 内生成；mask 外最终像素来自 source：

```text
Real source I_s + frozen operation e + frozen mask m
-> local inpainting call
-> deterministic source-preserving compose
-> inpaint_pixel_local
```

严格标签为：

```text
H = inpaint_pixel_local
mask interior: G=1, S=1 after operation QA
mask exterior: C=1, G=0, source pixels identical
B = 3 px band derived from final causal mask / transition support
```

直接在真实背景上通过 inpainting 生成对象归 Part 6，不归 Part 7。全图发生生成式重采样则归 Part 5；传统 clone/heal 且无生成器事件不进入当前九类 strict pool。

## 2. Part 4/5/6 matched-family 硬合同

每个 matched family 先冻结：

```text
source root I_s
atomic operation e
target semantic unit
exact pre-edit ROI / mask m
canonical geometry and postprocess
```

再构造：

```text
I_real       = Part 1 source
I_p4         = 全图 I2I，无语义变化
I_p5(e,m)    = 全图 I2I，执行 e，局部 S
I_p6(e,m)    = 只在 m 内 inpaint，执行完全相同的 e，局部 G/S
```

Part 5 与 Part 6 必须同源、同 operation、同 target、同 ROI stratum，并尽量匹配模型家族、strength、prompt 风格、分辨率和后处理。matched core 只使用 Part 5 已冻结的四种原子操作：

- `entity_add`；
- `entity_remove`；
- `entity_replace`；
- `attribute_modify`。

背景修补可保留在 diagnostic 扩展，不得混入首版 matched core。

## 3. Causal mask 与像素保持合同

- `pre_edit_target_envelope` 与实际 inpaint mask 分开保存；
- mask 坐标固定为 canonical 896×896，并沿用 `0.5%-3% / 3%-10% / 10%-25%` 三档；
- inpainting 模型可以返回完整 raster，但 dataset writer 必须显式构造 `I_final = source outside mask + model result inside mask`；
- 若使用 soft alpha，全部 feather/transition 像素计入 causal mask 或 uncertainty band；严格 exterior 从 outer support 之外开始；
- 在任何 resize、JPEG 或 detector transform 前，对 strict exterior 做逐像素相等检查；
- post-edit `S` 按 Part 5 annotation v2 在 1024 production canvas 人工核验，不能用 RGB diff 或 nominal mask 代替；
- 无法可靠归属的边界像素进入 observation/uncertainty mask，不伪造硬标签。

## 4. Editor admission

Part 6 建立独立 inpainting registry，不自动继承 Part 4/5 roster。每个 candidate 必须通过：

- 接收并实际消费 source 与显式 mask；
- 生成只在 mask 内生效，writer 能恢复严格 source exterior；
- 四类 operation 各自可完成；
- seed、revision、runtime 和 call parameters 可记录；
- 无内部或外部 best-of；
- rights 与 output release tier 可审计。

首版应至少有两个可执行 model families，并预留至少一个 inpainting family 作为外域 editor holdout。具体模型名单在 quota-zero runtime pilot 后冻结，不以 model card 直接准入。

## 5. Pilot 与正式执行

### Stage 1：runner 与 deterministic fixtures

- 建 mask-aware runner、source-preserving compositor、outside-mask validator；
- 用固定 synthetic fixtures 验证 hard/soft mask、边界、空 mask、全图 mask 和坐标变换；
- 输出 event ledger、mask assets、source graph 和 replay hash。

### Stage 2：约 50-group matched pilot

- 与 Part 4/5 共用约 50 个 source families；
- 四操作和 ROI 三档分层；
- 每个 Part 6 candidate 必须引用对应 Part 5 operation/ROI contract；
- 100% operation QA、100% exterior pixel gate、100% mask/replay gate；
- 运行模型、mask size、operation、边界和 postprocess shortcut probes。

### Stage 3：冻结 roster、recipes 与 production manifests

- 每 admitted model 一个 canonical recipe；
- 最终 split 后冻结 primary/reserve matched-family ownership；
- replacement 保持 `source dataset × K64 × operation × ROI × model family`；
- 每 unit 首个通过结果计 quota，保留所有 attempts，禁止 best-of。

### Stage 4：正式生成与标签收口

- 先 operation gate，再执行 Part 5 已确认的 `S` annotation/review/adjudication；
- `G/C/B` 与 source-instance partition 从 causal mask、alpha 和 process record 自动派生；
- source、Part 4/5 siblings、Part 6 output、attempts 和 replacements 属于同一 lineage component；
- 所有 records 保持 `pending_split`。

## 6. 规模口径

沿用总体计划的 1,500 candidates、至少 1,000 strict 作为 planning target，不在 roster/pilot 前冻结正式整数 quota。首个科学 gate 是约 50 个完整 matched families，而不是先追求总图数。

## 7. 硬验收条件

- 每个 strict Part 6 都有同源、同 operation、同 ROI 的 Part 5 counterpart；
- matched core 四操作定义与 Part 5 完全一致；
- strict exterior 在统一处理前逐像素 mismatch=0；
- causal mask、alpha、`S/G/C/B`、observation mask 和 source graph 可追溯；
- operation 未完成、mask 外语义变化或 source exterior 不一致一律 reject；
- 至少一个 inpainting family 可用于最终外域 holdout；
- lineage leakage、best-of 和 complete-case selection 均为 0。

## 8. 已确认决策

### P6-C1：inpainting model roster

**已确认：先以两个本地可执行 families 建开发池，另保留至少一个 family 做外域 holdout；精确名单由 runtime + 四操作 quota-zero gate 决定。** 当前继续建设 schema、runner 和 matched fixtures。

### P6-C2：背景修补是否进入正式四操作配额

**已确认：首版不进入，保留 diagnostic-only。** 这样 Part 5/6 的操作轴严格一致，避免破坏中心对照。
