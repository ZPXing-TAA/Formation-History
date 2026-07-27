# Formation History v2 P2-P9 先行试验区

Run ID：`fhv2-p2-p9-pilot-v1-20260726`  
远端根目录：`/data0/xzp/dataset/formation-history-v2-pilots/p2-p9-pilot-v1-20260726`

## 硬边界

- 本目录只允许 quota-zero、diagnostic pilot。
- 所有 sample record 必须是 `sample_role=diagnostic`、`quota_credit=0`、`split.name=pending_split`。
- pilot roots、attempts、outputs、labels 和 records 永远不得追认为正式 quota，不得复制到正式 release。
- 正式生产不得读取本目录来决定 root ownership、quota、split 或 replacement。
- source datasets 只读；所有新文件只能写在本目录内。
- 禁止创建或写入 `/data0/xzp/dataset/formation-history-v2/`。该路径保留给其他对话中的正式生产。

## 目录

- `CONTROL/`：不可晋升标识、合同快照和哈希。
- `manifests/`：pilot run/part matrix；不包含正式 quota/split manifest。
- `attempts/attempt_ledger.jsonl`：append-only attempt 记录。
- `shared/`：runtime、scale、codec、g-gate 共用校准。
- `p2` ... `p9`：各 Part 的输入引用、work、输出、trace、QA、结果和 rejects。
- `records/`：仅存 diagnostic sample records。
- `results/`：供后续对话汇报的 machine-readable 试验结论。
- `tools/`：边界校验和 attempt ledger 工具。

## 每次试验的最小闭环

1. 在 `attempts/attempt_ledger.jsonl` 追加 started 事件。
2. 所有输入使用 immutable path/hash 引用，不复制或改写 source dataset。
3. 中间产物写入对应 Part 的 `work/`，接受产物写 `outputs_1024/`、`detector_views_896_png/`、`labels_1024/`、`targets_896/`。
4. 在 `results/<experiment_id>.json` 写结构化结论及 evidence refs。
5. 在 ledger 追加 completed/failed/rejected 事件。
6. 运行 `python3 tools/validate_pilot_boundary.py "$PWD"`；失败则不得引用结果。

## 后续对话输出

只报告：试验问题、配置、样本量、定量结果、失败案例、结论、是否关闭对应 open item。目录规则与正式生产决策不在本试验轨道内变更。
