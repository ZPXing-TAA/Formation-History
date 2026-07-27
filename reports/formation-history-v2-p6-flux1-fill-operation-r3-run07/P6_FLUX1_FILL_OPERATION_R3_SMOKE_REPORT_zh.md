# P6 FLUX.1 Fill operation-r3 quota-zero smoke 结果

- Run: `fhv2-p6-flux1-fill-operation-r3-smoke-run07`
- Review: agent/unblinded visual review；不是 blinded human gold。
- Scope: 单次 smoke，只决定 recipe 是否值得扩大 qualification；不估计 yield，不授予 production admission。
- Qwen/VLM: shadow-only，本次视觉结论未使用 machine pass 授权准入。

| Operation | Recipe | Correctness | Atomicity | Geometry | Boundary | Decision |
|---|---|---|---|---|---|---|
| attribute_modify | p6-flux1-fill-attribute-color-constrained-r3 | fail_color_target_not_achieved | pass_localized_edit | improved_vs_r2_but_not_exactly_preserved | pass_no_obvious_boundary_seam | NO_GO_current_r3_recipe |
| entity_remove | p6-flux1-fill-remove-background-only-r3 | pass_target_removed_and_background_reconstructed | pass_no_extra_subject_introduced | not_applicable_background_continuity_pass | pass_rock_texture_is_locally_coherent | GO_expand_quota_zero_qualification |
| entity_replace | p6-flux1-fill-replace-inframe-r3 | pass_dog_replaced_by_single_fox | pass_single_local_replacement | pass_location_scale_and_snow_contact_plausible | pass_with_minor_paw_contact_review_needed | GO_expand_quota_zero_qualification |
| entity_add | p6-flux1-fill-add-contextual-r3 | partial_single_red_boat_added_wake_reflection_weak | pass_single_local_addition | pass_scale_perspective_and_water_placement | pass_no_obvious_rectangular_envelope_seam | GO_expand_quota_zero_qualification_with_effect_support_review |

## 逐例结论

### attribute_modify

The lower-strength r3 attempt preserves the rose silhouette substantially better than r2, but the petals remain pink-magenta rather than saturated cobalt blue. This rejects only this fixed-seed r3 recipe attempt; it does not reject FLUX.1 Fill or attribute modification as a class.

`S` 状态：agent_reviewed_candidate_only_not_semantic_ground_truth。固定低阈值 raw delta 是定位候选，p60 仅为独立高置信诊断通道；两者都不是 semantic ground truth。

### entity_remove

The bird and its contact patch are removed, and the exposed region continues the sunlit rock without an obvious silhouette remnant or hard seam. This single attempt supports a larger quota-zero qualification cell, not production admission.

`S` 状态：agent_reviewed_candidate_only_not_semantic_ground_truth。固定低阈值 raw delta 是定位候选，p60 仅为独立高置信诊断通道；两者都不是 semantic ground truth。

### entity_replace

A single fox replaces the dog at comparable scale and position. The body and snow contact are plausible at detector resolution, although paw/contact detail should remain a dedicated review item in expanded qualification.

`S` 状态：agent_reviewed_candidate_only_not_semantic_ground_truth。固定低阈值 raw delta 是定位候选，p60 仅为独立高置信诊断通道；两者都不是 semantic ground truth。

### entity_add

The attempt adds exactly one red small boat at a plausible mid-distance scale and water position, without exposing the rectangular causal envelope. The requested wake and local reflection are weak or absent, so expanded quota-zero qualification must score effect-support compliance separately; this is not production admission.

`S` 状态：agent_reviewed_candidate_only_not_semantic_ground_truth。固定低阈值 raw delta 是定位候选，p60 仅为独立高置信诊断通道；两者都不是 semantic ground truth。

## 总结

四个 cell 的 schema、hash、attempt ledger、1024->896 PNG 与 outside-M exact restoration 均闭合；这只说明工程骨架通过。科学结论以本报告逐 cell 的 GO/NO-GO 为准，且仅决定是否扩大 quota-zero qualification，不授予 production admission。
