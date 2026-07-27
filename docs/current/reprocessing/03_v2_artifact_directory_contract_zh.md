# v2 产物与目录合同

## 1. ss420h 建议根目录

```text
/data0/xzp/dataset/formation-history-v2/
  registry/
  manifests/
  source_inventory/
  production_masters_1024/
  detector_views_896_png/
  dense_masks_1024/
  dense_targets_896/
  records/
  attempts/
  audits/
  releases/
  staging/
```

建立目录前先确认磁盘容量和现有路径；不得移动、覆盖或删除 v1/source 数据。

## 2. 不可变层

- `registry/`：root、model/editor、camera、software、rights 和 policy IDs。
- `manifests/`：quota、split、primary/reserve ownership；冻结后只新增版本。
- `attempts/`：append-only；包括失败、reject、retry、replacement chain。
- `releases/<release_id>/`：发布后只读，包含 manifest hash 和 code/runtime refs。

## 3. 派生层

- `production_masters_1024/<part>/<sample_id>.png`
- `detector_views_896_png/<part>/<sample_id>.png`
- `dense_masks_1024/<part>/<sample_id>/...`：P5 annotation v2 的 operation envelope、semantic support 及 uncertainty source；保存 polygon/RLE JSON 与 PNG u8
- `dense_targets_896/<part>/<sample_id>/S|G|C|B.png`
- `records/<part>/<sample_id>.json`

所有路径由 sample ID 和 manifest 决定，不允许人工临时命名。每个 image/mask 同时记录 file-byte SHA-256 和 decoded-pixel SHA-256。

P5 record 必须通过 `dense_labels.production_annotations` 引用 1024 source，
通过 `annotation_containment` 登记 18 px 检查，并让 896 `S` mask 的
`source_annotation_ids` 回指对应 semantic support。1024 source 不得混入
`mask_assets`；后者仍是单一 896 dense-target canvas。

## 4. Staging 与晋升

staging record 可以 incomplete，但不得使用 detector-facing role。晋升不是修改旧文件：writer 在新 revision 路径写出完整 record，经 validator 通过后由 release manifest 引用。

正式晋升必须同时满足：

1. quota/split/lineage ownership 可解析；
2. processing trace、runtime pin 和 codec generations 完整；
3. dense truth table 与 regeneration diff 通过；
4. rights/QA/replay 满足对应 Part；
5. record 未引用 v1 migration output 作为事实来源。

## 5. Migration 产物

v1 audit 只允许写入：

```text
source_inventory/v1_v2_crosswalk_v1.jsonl
audits/v1_gap_report_v1.json
```

不得把 migration JSON 放进 `records/` 或 `releases/`。
