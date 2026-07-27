# FLUX family 候选复核 v2

本轮通过 Hugging Face CLI 只读检索 BFL 官方目录及 `flux inpaint` / `flux fill` 候选，并在 ss420h 的 `diffusers==0.39.0` 中核对 pipeline 调用签名。

结论：没有发现第二个独立、官方、高可信、原生消费 binary mask 且当前可运行的 FLUX family。`black-forest-labs/FLUX.1-Fill-dev` 仍是唯一满足 strict P6 输入合同的 BFL 官方候选，其 `FluxFillPipeline` 明确包含 `image` 和 `mask_image`。

`FLUX.1-Kontext-dev`、`FLUX.2-dev` 与 `FLUX.2 Klein` 的当前 pipeline 只暴露 `image + prompt`，不包含 `mask_image`，只能归入 P5 或 diagnostic wrapper。outside-M restoration 不能把它们改写成 strict P6。

Hub 上存在社区 FLUX ControlNet inpainting 项目，例如 `alimama-creative/FLUX.1-dev-Controlnet-Inpainting-Beta`。它是基于 FLUX.1-dev 的社区 derivative，不是独立的 BFL 官方 family；许可、redistribution、runtime recipe 与 mask contract 尚未冻结，因此本轮没有下载、启动或授予 admission。FLUX.1 Fill 的量化、镜像、LoRA 和微调同样不计作第二 family。
