# Formation History 项目整理清单

- 整理批次：`project_baseline_consolidation_v1_20260728`
- Canonical branch：`codex/project-baseline-consolidation-v1`
- Canonical worktree：`/Users/xingzhengpeng/.codex/worktrees/0032/Fromation History`
- 原始实现基线：`db00863032a13515c195777d67551777e2078cba`
- 原则：不删除历史资产，不生成新图片，不晋升 pilot，不新增科学方案。

## 保留为当前内容

| 内容 | 位置 | 说明 |
|---|---|---|
| 唯一项目基线与权威顺序 | `docs/current/` | 当前解释入口 |
| v2 schema/profile/contracts/validator | `data/schemas/` | 当前 authoring 和审计合同；v1 仅兼容读取 |
| P3/P4/P5 coverage registries | `data/configs/` | 当前规划输入，不等于 admission |
| Semantic alignment 与 finalization | `code/semantic_alignment_pipeline/` | 当前 P1 语义、lineage、qualification、VLM shadow 与 audit 实现 |
| P4/P5 planner | `code/i2i_global_workflow/` | 只生成 dry-run/qualification contracts，不执行 editor |
| Post-pilot freeze | `plans/formation_history_v2_post_pilot_freeze_20260727/` | 当前增量冻结层 |
| 当前状态证据 | completion report、P6 run07、P5/P7/P8 policy-v2 smoke | 非规范，不提供 production admission |
| Current configs | v5 server inventory、P6 r3 recipes/inputs、P5/P7/P8 policy-v2、matched semantic plan、Qwen shadow contract | 旧版本已归档 |

## 从旧 checkout 导入

| 导入内容 | 新位置 | 处理 |
|---|---|---|
| Scientific method 与 computational method | `docs/current/method/` | 原字节导入 |
| P1-P9 concrete plans、pre-production plan、patch | `docs/current/parts/` | 原字节导入；由 post-pilot overlay 覆盖明确字段 |
| v2 reprocessing freeze package | `docs/current/reprocessing/` | 原字节导入 |
| v2 schema builders、contracts、migrator、tests/examples | `data/schemas/` | 替代仓库内不完整 v1-only schema 层 |
| P3/P4/P5 coverage configs | `data/configs/` | 导入当前 registry snapshots |
| P4/P5 planning workflow | `code/i2i_global_workflow/` | 标记为 planning/dry-run only |

来源 checkout `/Users/xingzhengpeng/CODEZONE/AIGC Detection/Fromation History` 仍停留在旧 `main@a282815` 且包含用户未提交内容。本轮没有修改、清理或覆盖它；整理分支是新的唯一 canonical view。

## 已归档与替代关系

| 归档内容 | 归档位置 | 弃置原因 | 当前替代 |
|---|---|---|---|
| `formal_open6_v1` AI root pipeline | `archive/code/formal_open6_v1_generation_pipeline/` | 6-row/旧 prompt catalog 与 K64 61/39、13-row P3 合同不一致 | 尚无 production runner；当前只保留 semantic readiness 与 P3 plan |
| legacy local editing workflow | `archive/code/local_editing_workflow_provenance_legacy/` | 面向旧 provenance-chain/manual workflow，不是当前九类 production | qualification harness + P5/P6 当前合同 |
| pilot v1 runner | `archive/code/formation_history_v2_pilot_v1/` | 第一轮 mask/editor/compositor recipes 已被否定 | post-pilot overlay 与 qualification harness |
| pilot v2 runner | `archive/code/formation_history_v2_pilot_v2_runner/` | 仅为第二轮 quota-zero pilot，不能复用为 production | `scripts/fhv2_qualification_v1/` |
| server inventory v1/v3 snapshots | `archive/configs/semantic_alignment_legacy/` | 被 v5 snapshot 替代 | v5 server inventory；v1 template 仅保留 schema/template 作用 |
| P6 inputs v1/v2 与 recipe v2 | 同上 | run05/run06 历史 recipe，不可用于新 attempt | P6 inputs v3 + recipes v3 |
| `raise_only_v1` | 同上 | 指向已归档 `formal_open6_v1` | RAISE+FiveK semantic plan/readiness configs |
| dense-label policy v1 | `archive/contracts/fa_qwen_dense_v1/` | `B` 与 transition-band 定义内部冲突 | `fa_qwen_dense_v2` |
| pilot round1/round2 与 P6 run05/run06 | `archive/evidence/` | 历史诊断证据，后续 run/overlay 已替代 | completion report、run07、policy-v2 smoke |
| pre-v2 plans、all-in-one、旧 tutorial/status | `archive/documentation/pre_v2_plans/` | taxonomy/规模/流程已被 P1-P9 v2 plans 替代 | `docs/current/` |
| old semantic-review candidate、Qwen repair note | `archive/documentation/` | 已由完成后的 K64 readiness 和 post-pilot freeze 覆盖 | current status + post-pilot overlay |
| provenance/reference/implementation evidence markdown | `archive/documentation/reference_snapshot/` | 支撑材料，不是当前规范 | 仅供引用 |
| idea-spark runs | `archive/documentation/research_idea_runs/` | 独立研究探索，不属于当前 baseline | 无；保留供未来单独评审 |
| local scratch、pilot bootstrap、PDF/imagegen staging | `archive/local_only/` | 本机中间产物，不是版本化入口 | 无；只保留本地 |

## 仍需确认或实测

- final OOD camera dataset 与完整 `fh_holdout_v1` freeze；
- Phase 0 resampler/runtime pins、g-gate thresholds、scale target；
- per-cell sample/yield/failure budget；
- P5 64 roots/cell calibration；
- P6 production roster/第二 family 或容量政策；
- P7/P8/P9 真实 recipe qualification；
- blinded human gold、VLM 抽检比例与是否 ensemble；
- shortcut probe thresholds/mitigation；
- P3 production runner、model rights/revisions、final task manifest。

这些项目保持 blocker/TBD，不在本次整理中猜测数值或创建新方案。

## 本地未纳入 Git 的保留内容

当前报告和 archive 中的 PNG/JPEG 视觉证据、约 66 MB scratch/staging 目录，以及旧 checkout 中约 145 MB 的 presentation/implementation binary payload 均未删除。Git 只跟踪其文本合同、报告、代码或清单；本地二进制仍可人工查看，但不得被 active code 默认消费。
