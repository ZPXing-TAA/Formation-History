# v2 验收清单

## Phase 0 Go/No-Go

- [ ] resample library/version/wheel/container/wrapper hash 冻结
- [ ] PNG encoder 路径与 decoded-pixel fixture 冻结
- [ ] scale capability matrix 完成，目标分布可实现
- [ ] g-gate 阈值经正负控制校准
- [ ] FODB/VISION 选择与 rights 结论冻结
- [ ] postprocess attribute holdout 表达冻结

## Writer Go/No-Go

- [ ] writer 不读取 v1 record 来决定 quota、role 或 split
- [ ] quota manifest、split manifest、root registry 有 schema 与 hash
- [ ] 1024→896 image/label transforms 共用 pinned implementation
- [ ] primary detector view 为 lossless PNG
- [ ] P5 containment 在 1024 空间固定为 18 px
- [ ] P5 record 同时登记 1024 operation envelope / semantic support、18 px containment check 与 896 `S` 回指
- [ ] 九类 fixtures 均通过 envelope、profile 和 semantic validation
- [ ] regeneration diff 为 0

## Part 生产 Go/No-Go

- [ ] P1 rights/accepted roots/final split 完成
- [ ] P3 3,900 units、3-row holdout 和 prompt ownership 冻结
- [ ] P4/P5 Set A/Set B 及 per-split root reserves 冻结
- [ ] P4/P5 editors 通过 qualification；FLUX access/runtime 闭环
- [ ] P5 annotation UI、review 和 adjudication fixtures 通过
- [ ] P6 至少两个 families 准入且容量验算 ≥1,000
- [ ] P2/P7/P8/P9 renderer、alpha、DAG 和 replay fixtures 通过

## Release Go/No-Go

- [ ] 全量 records 为 `formation_sample_v2`
- [ ] detector-facing records 全部 `contract_status=evidence_complete`
- [ ] 全量 detector-ready profile 通过，未使用 `--envelope-only`
- [ ] connected lineage components 不跨 split
- [ ] attempts/retries/replacements/no-best-of 审计通过
- [ ] geometry/codec/alpha/source-family shortcut reports 已产出
- [ ] `codec_generations` 与 label 的 probe 结果近随机，或干预/限制已冻结
- [ ] 测试 dataloader 无法读取 prompt、mask、registry、path 或 provenance sidecars
- [ ] release manifest、asset hashes、rights tier 和 code/runtime hashes 完整

任一项失败时不得把 staging 产物追认为正式 quota。
