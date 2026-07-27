# P5/P7/P8 policy-v2 quota-zero smoke

- Run: `fhv2-p5-p7-p8-policy-v2-smoke-v1-20260728-run01`
- 根目录：`/data0/xzp/dataset/formation-history-v2-qualification/p5-p7-p8-policy-v2-smoke-v1-20260728-run01`
- 验证 cases：14（valid 10 / expected-invalid 4）
- 全部期望命中：`True`；tier quota-plan errors：`[]`
- 本轮仅 synthetic workflow connectivity；没有运行真实 editor/compositing，也不估计 yield 或授予 production admission。

## P5

- containment pass fraction：`0.000000`。
- over-threshold diagnostic fraction：`1.000000`，阈值 `0.02`。
- validator 从 1024 E_declared/S 资产重算统计，并拒绝篡改 fraction 与非法冻结时序。
- `E_declared` 资产带 SHA256、`frozen_at` 和 pre-edit provenance，且冻结时间早于 attempt `started_at`。
- containment 不替代 operation correctness；本次 synthetic fixture 没有评价真实 edit correctness。
- 64 independent roots/cell calibration 未执行，当前状态 `incomplete`。

| Case | 实际结果 | 原因 |
|---|---:|---|
| containment pass | pass | `S` 完全位于 `Dilate(E_declared, 18)` 内，重算 fraction 为 0 |
| over-threshold diagnostic | diagnostic reject | 重算 fraction 为 1.0，大于 0.02；正确记录该失败状态 |
| tampered containment statistics | expected fail | 声明 fraction 与 1024 资产重算结果不一致 |
| effect frozen after edit start | expected fail | `E_declared.frozen_at` 不早于 attempt start |

## P7/P8

- P7 与 P8 均验证 N3/N2/N1/N0；hard-gate fail 推导 N0，severe 推导 N1，mild 推导 N2，无缺陷推导 N3。
- 篡改 tier 的 expected-invalid fixtures 均由 validator 拒绝。
- 70/30 与 quota=900 的 630/270 仅验证整数合同；本次每 tier 一个 fixture，没有强配或声称达到 matched production quota。
- Qwen/VLM 仍为 shadow-only，无 admission 权限。

| Part | Tier | 实际状态机输入 | 结果 |
|---|---|---|---|
| P7 | N3 | 四 gate 通过，无 naturalness defect | valid core candidate state |
| P7 | N2 | 仅 relighting/shadow 为 mild | valid mild core candidate state |
| P7 | N1 | relighting/shadow 为 severe | valid diagnostic non-quota state |
| P7 | N0 | semantic pairing hard gate 失败 | valid hard-reject state |
| P8 | N3 | 四 gate 通过，无 naturalness defect | valid core candidate state |
| P8 | N2 | 仅 harmonization/edge 为 mild | valid mild core candidate state |
| P8 | N1 | harmonization/edge 为 severe | valid diagnostic non-quota state |
| P8 | N0 | placement/contact hard gate 失败 | valid hard-reject state |

篡改测试也按预期失败：P7 的 N2 gate 被伪报成 N3 时被拒绝；P8 的 N1 severe gate 被伪报成 N2 时被拒绝。

## 完整性与结论

- integrity audit：`pass`，14 records 全部重放，14 ledger rows 与 record SHA256 一致，错误数 0。
- 所有记录保持 `quota_credit=0`、`formal_admission=false`、`pilot_outputs_promoted=false`。
- workflow connectivity：`GO`。P5 资产重算、冻结时序、P7/P8 tier 推导、整数 quota plan、ledger/hash 链路均可运行。
- production/scientific admission：`NO-GO / not evaluated`。没有真实 editor/compositing、人工视觉评审、yield 估计或 64 roots/cell calibration，不能从本轮推导 production admission。
