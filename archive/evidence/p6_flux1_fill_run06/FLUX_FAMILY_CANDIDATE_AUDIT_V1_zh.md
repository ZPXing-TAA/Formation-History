# FLUX 系列 strict P6 candidate 审计

审计口径固定为：模型 pipeline 必须原生消费 `source image + binary mask_image`。对全图编辑模型输出做 outside-`M` restore，只能形成 diagnostic wrapper，不能把它改称 strict P6。

| Candidate | Revision / pipeline | Binary mask | P6 结论 |
|---|---|---:|---|
| `black-forest-labs/FLUX.1-Fill-dev` | `358293da` / `FluxFillPipeline` | 是 | 本轮实际 smoke 的 qualification candidate；仍未 production admitted |
| `black-forest-labs/FLUX.1-Kontext-dev` | `24e9dedc` / `FluxKontextPipeline` | 否 | 只能归 P5 或 diagnostic wrapper |
| `black-forest-labs/FLUX.2-klein-4B` | `e7b7dc27` / `Flux2KleinPipeline` | 否 | 只能归 P5 或 diagnostic wrapper |
| `black-forest-labs/FLUX.2-klein-9B` | `92196c8e` / `Flux2KleinPipeline` | 否 | 同上，且 gated；未下载 |
| `black-forest-labs/FLUX.1-Depth-dev` | `fb5e9b1b` / `FluxControlPipeline` | 否 | 输入是 depth control，不是 binary edit mask |
| `black-forest-labs/FLUX.1-Canny-dev` | `27c3d8bd` / `FluxControlPipeline` | 否 | 输入是 canny control，不是 binary edit mask |
| `diffusers/FLUX.1-Fill-dev-nf4` | `affe813a` / community conversion | 是 | 同一 Fill base 的量化衍生物，不是独立第二 family；未下载 |

`xzp721` 对冻结的 FLUX.1 Fill revision 已通过 gated dry-run。ss420h 上的实际 runtime 为 `diffusers 0.39.0 / torch 2.5.1+cu121`，A6000 + CPU offload 的本轮峰值 CUDA allocated 约 24.47 GB。模型权重约 46 GB，本次只在 run06 内独立物化。

结论：没有发现第二个同时满足“官方/高可信、独立 producer/model family、mask-native、当前权限和 A6000 可运行”的 FLUX repo，因此没有启动第二 candidate smoke。Kontext/Klein 不会因为 outside-`M` restore wrapper 被误列入 strict P6；任何付费或非 Hub 服务候选仍需单独授权和 rights/input-signature 审计。
