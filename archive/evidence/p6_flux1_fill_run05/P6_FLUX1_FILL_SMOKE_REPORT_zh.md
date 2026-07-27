# P6 FLUX.1 Fill 四操作 quota-zero smoke

- Run: `fhv2-p6-flux1-fill-smoke-v1-20260727-run05`
- Model: `black-forest-labs/FLUX.1-Fill-dev@358293da0354175698b67ec8299acf928313a78a`
- Pipeline: `diffusers.FluxFillPipeline`; recipe: `p6-flux1-fill-qualification-smoke-r1`
- 本轮仅 qualification smoke：`quota_credit=0`，不授予 production admission。
- `M_causal` 在编辑前冻结；`S` 仅为 source/output delta candidate，仍待盲态人工复核。
- outside-M exact restoration 是工程检查，不构成准入。

| Operation | Mask gate | Model | Outside exact | S candidate | Record validation |
|---|---:|---:|---:|---:|---:|
| attribute_modify | pass | completed_diagnostic | True | 134121 | pass |
| entity_remove | pass | completed_diagnostic | True | 158630 | pass |
| entity_replace | pass | completed_diagnostic | True | 153927 | pass |
| entity_add | pass | completed_diagnostic | True | 19124 | pass |

Contact sheet: `reports/p6_flux1_fill_four_operation_contact_sheet.png`

当前结论只能回答 recipe 是否可执行以及工程 gate 是否闭合；operation correctness、atomicity、collateral change 和最终 GO/NO-GO 仍需逐例视觉复核。
