# P6 FLUX.1 Fill 四操作 smoke：视觉复核与结论

Run：`fhv2-p6-flux1-fill-smoke-v1-20260727-run05`  
服务器目录：`/data0/xzp/dataset/formation-history-v2-qualification/p6-flux1-fill-smoke-v1-20260727-run05`

本报告只覆盖 quota-zero qualification smoke。模型是
`black-forest-labs/FLUX.1-Fill-dev@358293da0354175698b67ec8299acf928313a78a`，
pipeline 为 `diffusers.FluxFillPipeline`。所有图片均为 AI 修改结果，仅用于非商业研究资格测试。

## 结论

- 推理、hash、ledger、schema 和 outside-M exact restoration：`4/4` 通过。
- 四个 post-edit `S` 都只是 delta-derived candidate，仍是 `pending_human_review`。
- 严格视觉通过：`0/4`。
- 当前 `p6-flux1-fill-qualification-smoke-r1`：**NO-GO，不进入 production admission**。
- 这一次 smoke 不足以否决 FLUX.1 Fill 模型家族；它否决的是当前共享 recipe、root/mask 组合直接扩产。
- 本轮视觉复核由 agent 在非盲态下完成，不是独立人工 gold；Qwen/VLM 未运行，也没有 admission 权限。

总览：

![四操作 contact sheet](p6_flux1_fill_four_operation_contact_sheet.png)

## Attribute modify

语义上完成了“粉色改蓝色”，但花瓣几何和内部结构被重新生成，不再是严格的 color-only atomic edit；局部 harmonization 也不足以支持正式准入。

![attribute source](examples/p6-attribute-rose_source.png)

![attribute output](examples/p6-attribute-rose_restored.png)

结论：operation `partial_pass`，strict visual `fail`。主要失败码：`TARGET_GEOMETRY_DRIFT`、`LOCAL_HARMONIZATION_UNCERTAIN`。

## Entity remove

删除没有发生。黑狗被换成了棕狗，仍完整存在。更关键的是，牵引绳在 `M` 外且被 outside-M exact restoration 强制保留；在该 causal contract 下，“完全删除狗但保留连接着狗的绳”本身就不一致。

![remove source](examples/p6-remove-dog_source.png)

![remove output](examples/p6-remove-dog_restored.png)

结论：operation `fail`，strict visual `fail`。主要失败码：`REMOVE_NOT_EXECUTED`、`ENTITY_SUBSTITUTION_INSTEAD_OF_REMOVAL`、`ATTACHED_ACCESSORY_OUTSIDE_M_CONFLICT`、`SOURCE_TARGET_FRAME_TRUNCATION`。

## Entity replace

语义上确实把老爷车换成了红色现代轿车，但车头/左侧有严重黑色拖影和几何缺失。原 target 本身跨出画面左边界，这个 root 不适合作为严格 replace qualification 样本。

![replace source](examples/p6-replace-car_source.png)

![replace output](examples/p6-replace-car_restored.png)

结论：operation `pass`，atomicity/visual `fail`。主要失败码：`SOURCE_TARGET_FRAME_TRUNCATION`、`SEVERE_MOTION_BLUR`、`OBJECT_GEOMETRY_ARTIFACT`、`LOCAL_PATCH_DISCONTINUITY`。

## Entity add

一只红色小船被加入，但缺少可信的水面接触、倒影或尾流，看起来悬浮在水面上；矩形局部 patch 也能直接看出，构成明显 shortcut 风险。

![add source](examples/p6-add-rowboat_source.png)

![add output](examples/p6-add-rowboat_restored.png)

结论：operation `pass`，atomicity/visual `fail`。主要失败码：`FLOATING_OBJECT_APPEARANCE`、`MISSING_WATER_CONTACT`、`MISSING_REFLECTION_OR_WAKE`、`RECTANGULAR_PATCH_BOUNDARY`。

## 下一轮 recipe 要求

1. 四操作拆成独立 recipe version，不再共享一个 prompt/mask 逻辑。
2. remove 必须把 leash 等附着 support 纳入 `M`，或换成无附着物且完整入框的 target。
3. replace 先换完整入框 root，再判断模型能力，不能把 frame truncation 与模型失败混在一起。
4. add 需要 contextual intent/support 和 `M` 内 transition treatment；outside `M` 仍保持 exact identity。
5. attribute 优先测试 lower-strength 或 color-constrained 方法，目标是保留 target geometry。
6. `S` 继续保持 candidate；当前 p60 delta support 只能用于复核定位，不能当 semantic ground truth。

机器可读视觉结论见 `p6_flux1_fill_agent_visual_review_v1.json`；完整性审计见 `p6_flux1_fill_integrity_audit.json`。
