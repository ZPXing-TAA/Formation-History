# Current Configuration Index

| 配置 | 当前用途 |
|---|---|
| `formation_history_server_registry_inventory_v5.server.json` | 当前服务器/模型/数据 inventory snapshot |
| `formation_history_server_registry_inventory_v1.template.json` | inventory schema/template；文件名 v1 表示 schema 版本，不是旧 server snapshot |
| `raise_fivek_generation_readiness_v1.json` | P1 K64 readiness candidate，执行授权为 false |
| `fhv2_matched_semantic_plan_smoke_v1.json` | P2/P7/P8/P9 matched-plan quota-zero fixtures |
| `p5_p7_p8_qualification_policy_v2.json` | P5 containment 与 P7/P8 N3-N0 当前 policy |
| `p6_flux1_fill_operation_recipes_v3.json` | P6 新 attempt 唯一 recipe 版本 |
| `p6_flux1_fill_smoke_inputs_v3.json` | P6 r3 smoke/qualification input contract |
| `qwen3vl_visual_quality_gate_v1.json` | VLM shadow triage；无 admission 权限 |
| `raise_qwen_detector_category_map_v1.json`、`raise_qwen_full_regeneration_v2.json` | P1 语义/Qwen 历史可重放配置，不是 generation authorization |

server v1/v3 snapshots、P6 v1/v2 inputs、P6 r2 recipes 和 `raise_only_v1` 已移到 `archive/configs/semantic_alignment_legacy/`。
