# Data Contracts and External Boundary

`data/` 只跟踪小型、机器可读的合同与 registry；图像、模型和 run payload 保持外部版本化。

| 路径 | 当前角色 |
|---|---|
| `schemas/` | `formation_sample_v2` envelope、detector-ready profile、dense/geometry/holdout contracts、validator、migration audit |
| `configs/` | P3/P4/P5 coverage registries；规划输入，不等于 production admission |
| `external/` | 本地挂载或导出，Git 忽略 |
| `runs/` | 本地运行产物，Git 忽略 |

新九类记录必须 author 为 `formation_sample_v2`。`formation_sample_v1` 只用于读取、迁移盘点和历史 replay，不能进入新的 detector-facing manifest。

外部 manifest 每次消费必须记录绝对来源、schema/version、SHA-256、export time、rights 与 lineage；挂载后复核 file-byte 和 decoded-pixel hashes。512 JPEG proxy 仅供语义任务，detector view 必须从 source/production master 按当前 1024->896 合同派生。
