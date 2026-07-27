# Semantic Alignment and Qualification Pipeline

本包是当前有效实现，覆盖：

- RAISE/FiveK manifest、embedding、prototype、K64 semantic plan/review/readiness；
- root/connected-lineage、detector-ready export 与 shortcut audits；
- matched semantic plan、P5/P6/P7/P8 qualification policy；
- Qwen3-VL visual gate 的 `shadow_only` 诊断；
- quota-zero qualification run 初始化、执行、record 和 replay audit。

当前配置入口见 [`configs/README.md`](configs/README.md)，qualification 入口见 [`scripts/fhv2_qualification_v1/README.md`](scripts/fhv2_qualification_v1/README.md)。

本包不提供 quota-bearing production admission。`formal_admission=false`、`quota_credit=0` 的 pilot/smoke 结果不能被迁移或重命名为正式记录。
