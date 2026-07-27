# Formation History Part 4/5 planning workflow

This package builds deterministic, non-executable contracts for the canonical
Part 4 `i2i_global` and Part 5 `i2i_global_local_semantic` joint qualification
pilot. It does not contain a production editor runner and it does not reuse the
legacy mask/crop-edit-paste workflow.

## Frozen v1 scope

- Inputs: RAISE + MIT-Adobe FiveK only, K=64 semantic assignments.
- Selection unit: one explicit lineage root.
- Pilot: 16 roots by default, disjoint from all quota-bearing roots.
- Initial formal panel: 300 shared primary roots.
- Reserve: 300 roots with the same `upstream split x dataset x K64` integer
  quotas as primary.
- Editors: the legacy v1 dry-run used SDXL img2img, FLUX.1 Kontext-dev,
  Qwen-Image-Edit-2511, and GPT-image-2 edit.
- Split: all new records remain `pending_split`; the frozen upstream split is
  retained only as lineage-isolation metadata.
- Selection: one task per pilot anchor/editor cell, no best-of and zero quota
  credit.

FiveK `aXXXX` is the lineage root. The DNG and A-E rendered variants inherit
that lineage, while the frozen generation representative is bound once through
the source manifest. Variants never become independent Part 4/5 anchors.

## Current local-only roster

The current machine-readable candidate roster is:

```text
registries/editors_local_v2.json
```

It contains SDXL img2img, FLUX.1 Kontext-dev, and Qwen-Image-Edit-2511. GPT is
deferred because source upload is out of scope. Z-Image was tested locally with
real source-conditioned inference and excluded from the current round after its
content-preservation and atomic-locality gates failed. The quota-zero evidence
is retained under:

```text
data/runs/i2i_global/zimage_capability_gate_v1_20260726/
```

Future local/high-compute/API replacements are frozen separately in:

```text
registries/reserve_editor_candidates_v1.json
```

That registry is reference-only. Its candidates cannot enter an executable
roster or receive quota until a new versioned roster is created and the same
16-anchor quota-zero Part 4/5 joint gate is passed.

The legacy v1 plan and its 64 GPT-bound tasks are retained as audit artifacts.
They are not executable under the current roster. A v2 48-cell Part 4
qualification manifest and a 48-cell Part 5 qualification manifest must be
rebuilt from the local roster; formal primary/reserve manifests still wait for
the final detector split.

## Build

```bash
PYTHONPATH=code/i2i_global_workflow \
python -m i2i_global_workflow build-plan \
  --assignments data/external/i2i_global_inputs/semantic_assignments.jsonl \
  --source-manifest data/external/i2i_global_inputs/qwen3vl2b_input_manifest_v3_formal.jsonl \
  --config data/configs/i2i_global_coverage_v1.json \
  --registry code/i2i_global_workflow/registries/editors.json \
  --output data/runs/i2i_global/qualification_plan_v1
```

Both input files are content-hash gated. The output contains three anchor
manifests, conditioning-packet drafts, 64 dry-run qualification tasks, and an
audit report. Every task remains blocked until source rights, exact runtime
snapshots, human-verified conditioning packets, and a pilot recipe are frozen.
