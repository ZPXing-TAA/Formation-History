# v2 冻结登记

## 已冻结

| ID | 决策 | 冻结值 |
|---|---|---|
| V2-F01 | Container schema | `formation_sample_v2`；v1 只读归档 |
| V2-F02 | Detector-ready profile | 按 detector-facing `sample_role` 触发，不按 `quota_credit` 触发 |
| V2-F03 | 正式记录构建 | 从冻结 manifests 和 source masters 重建；migration 不提供正式准入 |
| V2-F04 | Production canvas | 1024×1024 lossless production master |
| V2-F05 | Detector canvas | 896×896 |
| V2-F06 | Detector encoding | lossless PNG；primary detector view 禁止 JPEG 编码 |
| V2-F07 | Final geometry | 1024→896，Lanczos；精确 library/version/code hash 待 Phase 0 pin |
| V2-F08 | Label transform | hard labels nearest；soft maps bilinear；二值派生阈值必须记录 |
| V2-F09 | P5 annotation | `p5_annotation_v2`；在 1024 canvas 标注；containment tolerance = 18 px |
| V2-F10 | Boundary target | 896 detector canvas 上 `r=1`，得到 3 px `B` band；真实 feather 独立存 `transition_band` |
| V2-F11 | Codec equalization | 不预先添加有损代数；先用 lossless PNG 和完整 `codec_generations` 记账，shortcut pilot 后再决定干预 |
| V2-F12 | P3 collection/split | 13×300=3,900 collection；10 rows train/val、3 rows held out；holdout 为 StyleGAN-XL、Z-Image-Turbo、DALL-E 3 |
| V2-F13 | P4/P5 anchors | 每类 100 shared Set A + 200/editor Set B；三个 editor 时每类 700 distinct roots |
| V2-F14 | P6 capacity | `N_p5_contracts × N_admitted_families × acceptance_yield`；达到 1,000 要求至少两个 family 准入 |
| V2-F15 | Split | root/connected-lineage group-level；不采用 upstream split；一次性冻结 |

## 待关闭阻塞

| ID | 项目 | 关闭方式 | blocks formal processing |
|---|---|---|---|
| V2-O01 | Resample implementation pin | 在 ss420h 对标准 Pillow 11.3.0 CPU `Image.Resampling.LANCZOS` 跑 fixture；冻结 wheel/container/code hash | yes |
| V2-O02 | `g_resampling_gate_v1` 三个阈值 | P6 mask 内/外正控制 + real re-encode 负控制 + 48-cell qualification 校准 | yes for P4/P5 |
| V2-O03 | Scale-factor target distribution | 逐 model/editor capability sweep 后，在共同可达 buckets 上冻结整数 target | yes |
| V2-O04 | OOD camera dataset | FODB original 与 VISION native 完成 rights、device overlap、workflow confound 审计后选择；当前优先 FODB | yes for final split |
| V2-O05 | Postprocess holdout 表达 | 建议正式记录保持 `sample_role=test`，以 `holdout_axes=postprocess_family` + versioned attribute partition 表达；不得把 attribute stratification 伪装成 external tranche | yes |
| V2-O06 | Codec intervention | shortcut pilot 若显著高于随机，冻结对称 nuisance/ablation；否则保持 lossless primary view 和报告限制 | no for pilot; yes for formal release |

## 冻结边界

- `V2-F*` 变更必须新建 decision record，并说明受影响 manifests、labels 和 audit artifacts。
- `V2-O*` 未关闭时只能运行 quota-zero pilot 或只读 inventory。
- 任何脚本不得用 `contract_status`、`sample_role` 或 `quota_credit` 互相推导另一项事实。
- 正式 `quota_credit` 只来自冻结 quota manifest；正式 `sample_role/split` 只来自冻结 split manifest。
