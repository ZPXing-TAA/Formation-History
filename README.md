# Formation History v2

本仓库的唯一当前基线是 `fhv2_project_baseline_v1_20260728`。它收口了 P1-P9 的数据合同、post-pilot 决策、资格审计实现和当前完成状态。

当前边界：**正式 quota-bearing 生产未启动，production-admitted Part 为 0/9，pilot/smoke 产物不得晋升。** 在最终 root/connected-lineage split、Phase 0 runtime pins 和 cell admission/yield 决策关闭前，不得执行 `quota_credit=1` generation、editing 或 compositing。

## 从这里开始

| 入口 | 用途 |
|---|---|
| [`docs/current/PROJECT_BASELINE_V1_zh.md`](docs/current/PROJECT_BASELINE_V1_zh.md) | 唯一当前项目状态、流程、算法、数据/训练方案、阻塞和待办 |
| [`docs/current/AUTHORITY_ORDER.md`](docs/current/AUTHORITY_ORDER.md) | 文档与 machine-readable contract 的权威顺序和冲突规则 |
| [`data/schemas/README.md`](data/schemas/README.md) | `formation_sample_v2`、detector-ready profile、dense/geometry/holdout 合同入口 |
| [`plans/formation_history_v2_post_pilot_freeze_20260727/README_zh.md`](plans/formation_history_v2_post_pilot_freeze_20260727/README_zh.md) | pilot 后仍有效的增量冻结项与开放决策 |
| [`reports/formation-history-v2-p1-p9-completion-20260728/FORMATION_HISTORY_V2_P1_P9_CURRENT_COMPLETION_REPORT_zh.md`](reports/formation-history-v2-p1-p9-completion-20260728/FORMATION_HISTORY_V2_P1_P9_CURRENT_COMPLETION_REPORT_zh.md) | 最新 P1-P9 完成证据，非规范性 |
| [`PROJECT_CLEANUP_MANIFEST_zh.md`](PROJECT_CLEANUP_MANIFEST_zh.md) | 本轮保留、导入、归档、替代和待确认清单 |

## 当前目录

```text
docs/current/       当前权威说明、P1-P9 计划、v2 重处理合同和状态摘要
data/schemas/       当前数据 envelope、strict profile、机器合同与 validator
data/configs/       当前 P3/P4/P5 coverage registries
code/               当前语义准备、qualification harness 和非执行式 P4/P5 planner
plans/              post-pilot freeze overlay 与 decision register
reports/            当前完成报告、run07 和 policy-v2 smoke 证据
archive/            被替代代码、配置、pilot、历史报告和参考快照
```

`archive/` 中的文件不构成当前入口。大体量图片和本机 scratch 仍保留在本地 archive，但不进入 Git；其边界见 [`archive/README.md`](archive/README.md)。

## 当前可运行验证

```bash
python3 data/schemas/validate_formation_sample.py \
  data/schemas/examples/i2i_global_local_semantic_v2_detector_ready.json

python3 -m unittest discover -s data/schemas -t data/schemas

python3 plans/formation_history_v2_post_pilot_freeze_20260727/validate_freeze_package.py

cd code/semantic_alignment_pipeline
python3 -m pytest -q
```

这些命令只验证合同、规划和 quota-zero harness，不授权生产。仓库目前没有可作为 P3 正式批量入口的 canonical runner/task manifest；旧 `formal_open6_v1` 已归档。

## 外部数据边界

图像根、模型权重和远端 runs 不复制进 Git。每次消费外部数据必须记录绝对来源、schema/version、SHA-256、export time、rights 和 lineage，并在挂载后复核。旧 source checkout `/Users/xingzhengpeng/CODEZONE/AIGC Detection/Fromation History` 仅作为导入来源保留，不再是当前权威工作区。
