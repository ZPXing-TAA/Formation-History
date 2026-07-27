# P6 FLUX.1 Fill operation-r2 quota-zero smoke 结果

- Run: `fhv2-p6-flux1-fill-operation-r2-smoke-run06`
- Review: agent/unblinded visual review；不是 blinded human gold。
- Scope: 单次 smoke，只决定 recipe 是否值得扩大 qualification；不估计 yield，不授予 production admission。
- Qwen/VLM: shadow-only，本次视觉结论未使用 machine pass 授权准入。

![四操作 source / M / raw / restored / delta / S-candidate 对照](assets/p6_flux1_fill_four_operation_contact_sheet.png)

| Operation | Recipe | Correctness | Atomicity | Geometry | Boundary | Outside-M | Decision |
|---|---|---|---|---|---|---|---|
| attribute_modify | p6-flux1-fill-attribute-preserve-r2 | fail_requested_blue_not_observed | fail_target_identity_and_petals_redrawn | fail_original_blossom_geometry_not_preserved | pass_engineering_blend_no_obvious_outer_seam | pass_exact_after_restore | NO_GO_recipe_as_tested |
| entity_remove | p6-flux1-fill-remove-closure-r2 | fail_target_occupancy_persists_as_new_bird | fail_remove_collapsed_to_replace | fail_expected_background_closure_not_observed | pass_engineering_blend_but_wrong_content | pass_exact_after_restore | NO_GO_recipe_as_tested |
| entity_replace | p6-flux1-fill-replace-inframe-r2 | pass_dog_replaced_by_single_red_fox | pass_single_local_replacement | pass_with_minor_contact_uncertainty_same_location_scale_and_snow_support | pass_no_obvious_outer_seam | pass_exact_after_restore | GO_expanded_quota_zero_qualification_only |
| entity_add | p6-flux1-fill-add-contextual-r2 | fail_primary_entity_is_surgical_face_mask_not_rowboat | fail_unintended_object_class_and_printed_miniature_boat | fail_face_mask_floats_above_water_without_valid_contact | pass_engineering_blend_but_semantic_placement_fails | pass_exact_after_restore | NO_GO_recipe_as_tested |

## 逐例结论

### attribute_modify

输出仍是粉色，且原本松散开放的花冠被重绘成另一种紧密玫瑰结构。lower-strength 没有实现颜色目标，也没有保住 target geometry；只能说明 mask 与 outside-M 工程链路可运行。

![attribute_modify restored output](assets/attribute_modify_restored.png)

`S` 状态：candidate_pending_human_review_agent_localization_plausible_but_fragmented。p60 RGB delta 仅用于复核定位，不是 semantic ground truth。

### entity_remove

原鸟没有被删除，而是变成一只白胸新鸟。该 attempt 在语义上是 replace，不是 remove；即使边界自然、outside-M 精确，也不能计作 operation success。

![entity_remove restored output](assets/entity_remove_restored.png)

`S` 状态：candidate_pending_human_review_agent_localization_matches_changed_bird_region。p60 RGB delta 仅用于复核定位，不是 semantic ground truth。

### entity_replace

输出是单只红狐，位置、尺度、视角和雪地支撑关系与 source target 基本一致，未见明显边界接缝或额外实体。单例只支持扩大 qualification，不支持 yield 估计或 production admission。

![entity_replace restored output](assets/entity_replace_restored.png)

`S` 状态：candidate_pending_human_review_agent_localization_matches_replacement_region。p60 RGB delta 仅用于复核定位，不是 semantic ground truth。

### entity_add

模型把 prompt 中的 mask 解释成医用口罩，并在口罩上生成了小船图案。它没有生成真实水面上的 rowboat，contact、reflection 和 wake 全部失效；这是严重 operation/prompt-contract failure。

![entity_add restored output](assets/entity_add_restored.png)

`S` 状态：candidate_pending_human_review_agent_localization_matches_wrong_generated_object。p60 RGB delta 仅用于复核定位，不是 semantic ground truth。

## 总结

四个 cell 的 schema、hash、attempt ledger、1024→896 PNG 与 outside-M exact restoration 均闭合；这只说明工程骨架通过。科学上仅 replace-r2 可进入扩大 quota-zero qualification，其余 recipe 需要改版后从新 cell 重新 smoke。
