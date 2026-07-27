# Coverage Registries

本目录保存当前 P3/P4/P5 规划 registry：

- `text_to_image_model_coverage_v1.json`：P3 13 rows x 300，当前 10 production-side rows + 3 held-out rows。
- `i2i_global_coverage_v1.json`：P4 editor/operation coverage contract。
- `i2i_global_local_semantic_coverage_v1.json`：P5 editor/operation coverage contract。

这些文件定义 coverage/quota planning，不提供 model/recipe admission，也不授权运行。正式 task manifest 必须等待 final split、ownership 和对应 qualification cells 冻结。
