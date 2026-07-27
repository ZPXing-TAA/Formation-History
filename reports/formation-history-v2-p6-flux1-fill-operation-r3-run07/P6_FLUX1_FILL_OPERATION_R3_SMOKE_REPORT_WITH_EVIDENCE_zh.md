# P6 FLUX.1 Fill operation-r3 quota-zero smoke 报告

日期：2026-07-28

## 范围与边界

- ss420h run：`/data0/xzp/dataset/formation-history-v2-qualification/p6-flux1-fill-operation-r3-smoke-v1-20260728-run07`
- Run ID：`fhv2-p6-flux1-fill-operation-r3-smoke-run07`
- 模型：`black-forest-labs/FLUX.1-Fill-dev@358293da0354175698b67ec8299acf928313a78a`
- Pipeline：`diffusers.FluxFillPipeline`，`diffusers==0.39.0`
- 四个 operation 各一个固定 seed attempt；无 best-of，不估计 yield。
- 全部样本均为 `quota_credit=0 / formal_admission=false / production_admission_granted=false`。
- 视觉结论为 agent/unblinded review，不是 blinded human gold；Qwen/VLM 未参与 admission。

## 结果

| Operation | r3 参数 | 单例结果 | 当前决定 |
|---|---|---|---|
| attribute_modify | strength 0.45, guidance 12, 13 denoise steps | 花冠比 r2 更保形，但仍为粉/洋红色，没有达到 cobalt blue | 当前 r3 recipe NO-GO；只否定本 attempt，不否定模型或 operation class |
| entity_remove | strength 1.0, guidance 8, 28 steps | 鸟及接触区域被移除，岩石纹理连续，无明显硬边 | GO：扩大 quota-zero qualification |
| entity_replace | strength 1.0, guidance 30, 28 steps | dog 被单只 fox 替换，位置、尺度和雪地接触基本合理 | GO：扩大 quota-zero qualification；继续单列 paw/contact 复核 |
| entity_add | strength 1.0, guidance 20, 28 steps | 生成一只红色小船，位置/尺度/水面关系合理；wake/reflection 很弱 | 条件 GO：扩大 quota-zero qualification，并单列 effect-support compliance |

这里的 GO 只表示 recipe 值得增加 quota-zero 样本，不是 production admission。单 seed 失败也不用于否定整个模型或 operation family。

## 工程与标签审计

- 四个 fresh mask 均通过 source/mask gate；SAM selected IoU 分别为 0.987、0.953、0.926，add 使用冻结的 effect-support envelope。
- remove/replace 的 complete-in-frame、transition margin 和 closure 均通过；attribute/add 没有被通用 frame/SAM/面积阈值误杀。
- 四次模型推理全部 `completed_diagnostic`，无 inference error，四份 record validation error 均为 0。
- `S_candidate` 为 M 内 raw max-RGB delta >= 10，无 morphology；p60/min24 是独立 high-confidence diagnostic，仍不是 semantic ground truth。
- raw model 在 M 外的 changed-pixel fraction 为 0.993-1.000；最终 M 外精确一致来自 construction restoration，不能解释为模型自身具有严格局部性。
- integrity audit：36 个 JSON parse 通过；8 条 attempt ledger 闭合（4 mask + 4 model）；4 个独立 qualification cell；snapshot 与资产 hash 校验通过。

## FLUX family 复核

Hugging Face CLI 与 ss420h `diffusers==0.39.0` 调用签名复核没有发现第二个独立、官方、高可信、mask-native 的 FLUX family。

- `FLUX.1-Fill-dev`：`FluxFillPipeline(image, mask_image, ...)`，strict P6。
- `FLUX.1-Kontext-dev`、`FLUX.2-dev`、`FLUX.2 Klein`：只有 `image + prompt`，属于 P5 或 diagnostic wrapper，不是 strict P6。
- 社区 ControlNet inpainting 项目不是独立 BFL 官方 family；许可、runtime recipe 与 mask contract 未冻结，本轮未下载或启动。
- FLUX.1 Fill 的量化、镜像、LoRA 和微调不计作第二 family。

## 视觉证据

### 四操作总览

![P6 r3 contact sheet](assets/p6_flux1_fill_four_operation_contact_sheet.png)

### Attribute modify

![attribute restored](assets/p6_outputs/p6-r3-attribute-rose/outside_M_restored_1024.png)

### Entity remove

![remove restored](assets/p6_outputs/p6-r3-remove-bird/outside_M_restored_1024.png)

### Entity replace

![replace restored](assets/p6_outputs/p6-r3-replace-dog/outside_M_restored_1024.png)

### Entity add

![add restored](assets/p6_outputs/p6-r3-add-rowboat/outside_M_restored_1024.png)

## 建议

remove 与 replace 进入多 root、多 seed 的 quota-zero qualification；add 同步记录 wake/reflection/contact effect-support 命中率。attribute 需要新 cell 调整颜色约束路径或 strength 区间后再 smoke，不应把本次粉色输出解释为 operation family 失败。
