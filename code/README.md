# Current Code

当前代码入口只有三个：

| 路径 | 当前角色 | 是否可正式生产 |
|---|---|---|
| `semantic_alignment_pipeline/` | P1 语义/lineage/finalization、v2 qualification、P5/P6/P7/P8 gates、Qwen shadow audit | 否；只到 preparation/qualification |
| `semantic_alignment_pipeline/scripts/fhv2_qualification_v1/` | quota-zero Phase A/B 与 P5/P6/P7/P8 smoke/audit | 否；强制 quota zero |
| `i2i_global_workflow/` | P4/P5 anchor、conditioning 和 qualification task 的 deterministic planner | 否；没有 editor runner |

旧 `formal_open6_v1`、legacy local editing 和两轮 pilot runners 已移动到 `archive/code/`。它们不得作为默认 import、CLI 或生产入口。

P3 当前没有 canonical production runner。任何新增 production runner 必须在 final split、ownership、rights/revision 和 Go/No-Go 关闭后，按当前 P3 13-row/K64 合同重新实现，不能恢复归档的 `formal_open6_v1`。
