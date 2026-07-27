# Formation Sample Schema

`formation_sample_v1` is the canonical per-image contract for the Formation
History dataset. It joins five concerns that must remain distinguishable:

1. the detector-facing observed image;
2. the mutually exclusive nine-class history target `H`;
3. the dense model targets `S/G/C/B` and their observation masks;
4. the replayable source/event graph used to derive those targets;
5. split, rights, QA, and audit evidence.

The machine-readable definition is
[`formation_sample_v1.schema.json`](formation_sample_v1.schema.json). The JSON
Schema validates structure and local field constraints. Run
[`validate_formation_sample.py`](validate_formation_sample.py) as well because
cross-reference, graph, class-policy, and release-gate constraints cannot all
be expressed cleanly in JSON Schema.

The exact dense-label propagation rules are normative in
[`formation_history_dense_label_policy_v1.md`](formation_history_dense_label_policy_v1.md).
Changing those rules requires a new dense-label policy version even when the
container schema remains `formation_sample_v1`.

```bash
python3 data/schemas/validate_formation_sample.py \
  data/schemas/examples/i2i_global_local_semantic.json
```

The validator accepts a single JSON record, a JSON array, or JSONL.

## Normative Layers

### Observed asset

`observed_asset` is the exact file delivered to the dataset consumer. Its
file-byte SHA-256 and decoded-pixel SHA-256 are both required. Detector input
loaders may read this image and the labels selected by the training task, but
must not read audit metadata, paths, registries, prompts, model IDs, or rights
records as features.

`canonicalization` records how the final image is mapped to the FA-Qwen-LR
`896 x 896` input. For controlled MVP generation, editing should normally be
performed at canonical geometry. Existing native-resolution roots may retain
their original `observed_asset` dimensions and record a deterministic
canonical transform.

### Formation target and provenance graph

`formation.history_label` is the single nine-class `H` target. Its value must
be produced by `formation_history_h_v1`, using this precedence:

1. explicit multi-source composition;
2. typed two-source composition;
3. local single-source AI edit;
4. global regeneration with a local semantic intervention;
5. global regeneration without a local semantic intervention;
6. source-free T2I generation;
7. unedited real image.

`formation.nodes` and `formation.events` form the causal DAG. Nodes represent
source, intermediate, carrier, composite, and observed states. Events consume
nodes and produce nodes. A source branch has its own initial digital event.
The final node referenced by `observed_node_id` must contain the same asset
hashes as `observed_asset`.

Event `order` is a topological stage number, not a globally unique sequence
number. Independent branches may share an order. Every input must precede its
output, and the graph must be acyclic.

### Dense labels

Every record contains all four current model-target entries:

| Key | Meaning | Important exclusion |
|---|---|---|
| `S` | intentionally changed represented semantics | not raw RGB difference |
| `G` | pixels sampled or resampled by a generator in the tracked formation | not merely affected by JPEG/resize |
| `C` | preserved camera-acquisition evidence under the frozen label policy | not general camera ancestry |
| `B` | controlled edit/source transition band | not generic image edges |

Each map uses one of four statuses:

- `observed`: a causal or policy-derived mask exists;
- `undefined`: the variable has no meaning for this sample, such as `S` for
  source-free T2I;
- `unknown`: the variable is meaningful but cannot be verified;
- `not_applicable`: the auxiliary provenance map does not apply.

`undefined`, `unknown`, and `not_applicable` are never converted to all-zero
training masks. The dataset loader must create a loss observation mask from
the status and optional `observation_mask_asset_id`.

All controlled samples use causal masks. Pixel differences and model-produced
segmentations may be saved as QA evidence, but they are not ground truth
unless the record states `model_assisted_then_verified` and preserves the
accepted annotation.

`provenance_maps` retain richer labels needed by later source-instance work.
They must not be silently substituted for `S/G/C/B`; for example,
`ai_origin_region` and `G` answer related but different process questions.

### Splits and paired controls

The split unit is a root lineage, connected multi-source component, or a
controlled pair. No source root or descendant may cross train/validation/test.
All branches of a composite must be assigned together. Part 4/5 pairs share
`paired_group_id`, source, model-family distribution, strength stratum, and
postprocessing stratum while differing in semantic intervention.

Holdout axes are explicit. A model/editor/camera/platform described as held
out must not appear in the training split under another versioned alias.

### Rights

Every source branch resolves to a `rights_record_id`. Public redistribution
requires all relevant records to be verified and to permit training,
derivatives, and public redistribution. Training-only or recipe-only assets
must use the corresponding release tier; they cannot enter the public core.

### QA and replay

`qa.status=accepted` is the only state eligible for a strict training/export
manifest. No failed or pending required check may remain.

Exact replay is mandatory for deterministic crop/resize, mask propagation,
and alpha compositing. Generative operations must preserve their exact input,
model revision, prompt, seed, scheduler, and parameters, even when bit-exact
replay across hardware is not promised. Inpainting additionally requires a
recorded pre-postprocess check that pixels outside the causal support are
identical to the source.

## Per-Class Minimum Contract

| History | Required causal structure | `S` | `G` | `C` | Key strict gate |
|---|---|---|---|---|---|
| `real` | one camera source, no tracked AI/composite event | observed zero | observed zero | observed one | camera/dataset lineage known |
| `real_splice` | at least two camera sources plus deterministic composition | observed local | observed zero | observed one | source partition and exact replay |
| `text_to_image` | generator source with `model_to_digital_ai_generation` | undefined | observed one | observed zero | model revision, prompt, seed and QA |
| `i2i_global` | source plus global AI-regeneration event | observed zero | observed one | observed zero under MVP policy | content preservation verified |
| `i2i_global_local_semantic` | paired global regeneration plus causal semantic ROI | observed local | observed one | observed zero under MVP policy | Part 4/5 pair and semantic change verified |
| `inpaint_pixel_local` | single source plus local AI-edit event | observed local | observed local | observed outside support | outside-mask pixel identity before postprocess |
| `real_background_ai_insert` | real background and independent AI foreground plus composition | observed local | observed AI region | observed real background | typed source partition and exact replay |
| `ai_background_real_insert` | AI background and independent real foreground plus composition | observed local | observed AI background | observed real foreground | paired Part 7/8 construction |
| `multi_source_composite` | 3-5 independent source branches plus composition | observed regions | observed by source | observed by source | full source map, z-order and exact replay |

The constant `zero` and `one` masks are still materialized and hashed. This
keeps the training path uniform and makes accidental `undefined -> negative`
conversion visible during audit.

## Boundary Policy

For MVP binary masks, derive `B` from the accepted causal region or source
partition after all geometric transforms:

```text
B = Dilate(M, r) - Erode(M, r)
```

The initial policy uses `r = 3` pixels in canonical `896 x 896` coordinates.
Alpha-transition pixels remain represented in the soft alpha asset; the
binary evaluation boundary is derived with a recorded threshold of `0.5`.
Later soft-boundary experiments require a new dense-label policy version.

## Versioning Rules

- Additive optional metadata may retain `formation_sample_v1`.
- Changing class precedence, `S/G/C/B` semantics, coordinate rules, or mask
  value semantics requires a new policy version and regeneration of labels.
- Removing or renaming required fields requires `formation_sample_v2`.
- Registry content is versioned independently and referenced by stable IDs.
- A migrated legacy record keeps its original manifest path, schema version,
  digest, and export timestamp in `audit.source_manifest_refs`.
