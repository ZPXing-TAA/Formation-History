# P1-P9 v2 重处理矩阵

| Part | 可复用输入 | 必须重建 | 何时必须重新生成 | v2 特有验收 |
|---:|---|---|---|---|
| P1 Real | RAISE/FiveK source masters、rights、lineage identity | 1024 master、896 PNG、S/G/C/B、geometry/codec trace、v2 record | master/hash/rights 不可确认 | FiveK `aXXXX` 全 descendants 同 lineage；61/39 accepted core 不变 |
| P2 Real Splice | 两个 camera roots、renderer recipe、alpha/transform | deterministic composite、source partition、transition band、replay、v2 record | 输入或 recipe 不完整 | `S`=donor support；`B` 固定 3 px；feather 独立记账 |
| P3 T2I | 原始输出、request/response、prompt、seed、model revision | 1024 master、896 PNG、codec generations、constant dense labels、v2 record | 缺 request lineage、revision、有效原图或无法确认 unit | 13×300；10 train rows + 3 held-out rows；`m_S=0` |
| P4 Global I2I | 可审计 source/output 和 runner trace | 100A+200B manifests、PNG view、g-gate stats、verified `S=0`、v2 record | 输出不满足 full-canvas resampling 或内容保持 | 每类 ≥100 test lineages；C 为 process-policy；tile observation mask |
| P5 Global+Local | source/output、operation intent、原 annotation evidence | annotation v2、1024 `S`、18 px containment、g-gate、B/transition band、v2 record | 缺人工审计、operation 越界或原输出 provenance 不足 | 四操作；100% second review；borderline+10% blind；adjudication |
| P6 Local Inpaint | P5 contract、source、ROI/mask、family trace | matched output、mask 外 identity audit、1024 labels、896 PNG、v2 record | family 不准入或 mask 外被修改 | 至少两个 family 才能支撑 1,000 target；acceptance yield 显式 |
| P7 Real BG + AI FG | P1 background、独立 P3 asset、renderer recipe | composite、A/R/source maps、transition band、replay、v2 record | AI asset lineage 或 alpha recipe 缺失 | P3 asset quota credit=0；与 P3 sibling 同 connected component |
| P8 AI BG + Real FG | P3 background、独立 P1 foreground、renderer recipe | composite、A/R/source maps、transition band、replay、v2 record | foreground extraction/rights/lineage 不完整 | P3/P8 联合 split；real foreground C observation 受 resampling 约束 |
| P9 Multi-source | 3-5 source roots、DAG/renderer recipe | visible partition、A/R、z-order、transition band、replay、v2 record | 任一可见 root 或 transform 不可追溯 | 每 source ≥0.5% visible；完整 DAG；不作失败样本兜底 |

## 共用规则

- detector view 一律 896×896 lossless PNG。
- annotation/mask authoring 和 P6 identity check 一律在 1024 production canvas。
- `B` 在 896 上从 hard partition 自动派生；人工不得绘制。
- source graph、prompts、masks 和 sidecars 只用于构造/审计，不进入 detector 输入。
- 复用旧 RGB 不等于复用旧 record；正式 record 必须由 v2 writer 重新生成。
