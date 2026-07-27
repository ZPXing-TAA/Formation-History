# Formation History Dense Label Policy v1

> **SUPERSEDED 2026-07-26 by `fa_qwen_dense_v2`**
> ([`dense_label_contract_v2.json`](dense_label_contract_v2.json)). Archival
> only; do not author new records against it.
>
> Reason: the Boundary Construction section below is internally
> inconsistent. The State Semantics section says `B` covers the full
> transition band, while the definition further down fixes
> `B = Dilate(M, 3) - Erode(M, 3)`. Whenever a feather radius exceeds 3px the
> two cannot both hold. v2 makes the fixed morphological band unconditional
> for all nine classes and moves the real soft-alpha support to a separate
> `transition_band` provenance map. Under this file's own Policy Change
> Triggers, a change to the boundary radius requires a new policy ID.
>
> v2 additionally fills three truth-table values left undefined here and adds
> `c_label_mode`, `s_evidence_mode` and the `g_resampling_gate_v1` per-tile
> check.

**Policy ID:** `fa_qwen_dense_v1`  
**Status:** superseded, archival
**Canvas:** canonical `896 x 896` pixels  
**Model targets:** `S`, `G`, `C`, and `B`

This policy makes the first Formation History dataset internally consistent.
It is a process-label policy: targets are derived from controlled formation
records, not estimated from how the final image looks.

## State Semantics

For a tracked image state at pixel `x`:

- `S(x)=1` means the represented semantics at `x` were intentionally changed
  relative to a tracked source state.
- `G(x)=1` means the visible contribution at `x` was last sampled or
  resampled by a registered generative model and has not subsequently been
  replaced by a non-generative source contribution.
- `C(x)=1` means the visible contribution at `x` is expected to preserve
  camera-acquisition evidence under this controlled recipe.
- `B(x)=1` means `x` lies in the fixed transition band of a controlled local
  edit or source partition.

`G` propagates through deterministic compositing. Therefore an independently
generated foreground pasted into a real background remains `G=1` on the
foreground even though compositing itself is not a generative operation.
Conversely, compositing does not set the real background to `G=1`.

`C` is evidence retention, not ancestry. A camera image globally regenerated
by I2I receives `C=0` under this MVP policy even though its lineage begins at
a camera. The source camera node remains recorded in the formation graph.

## Root Initialization

| Root state | `S` | `G` | `C` | `B` |
|---|---:|---:|---:|---:|
| verified camera image | observed 0 | observed 0 | observed 1 | observed 0 |
| source-free T2I image | undefined | observed 1 | observed 0 | observed 0 |
| non-AI digital export | undefined unless a comparison source is tracked | observed 0 | observed 0 | observed 0 |
| unknown natural image | unknown | unknown | unknown | unknown |

An undefined map has no pixel asset. An observed constant map is materialized
as a hashed all-zero or all-one PNG.

## Event Propagation

### Global AI regeneration

For `global_ai_regeneration`:

```text
G_out = 1 everywhere
C_out = 0 everywhere
```

For `i2i_global`, `S_out=0` is observed only after content-preservation QA.
For `i2i_global_local_semantic`, `S_out` is the accepted semantic ROI; it is
not the full RGB-difference support. In the Part 5 `paired_core`, the Part 4
and Part 5 samples use the same exact source, editor revision, canonical base
recipe and hyperparameters, geometry, and postprocess; seed or noise is also
matched when the editor exposes control. The `broad_part5_pool` follows the
same label policy without requiring a Part 4 sibling.

### Local AI edit / inpainting

Let `M` be the causal edit support supplied to the editor and accepted by QA.
Before any class-balanced postprocessing:

```text
G_out = M OR (G_in AND NOT M)
C_out = C_in AND NOT M
S_out = accepted semantic-change support within M
```

When a nominal edit changes no semantics, it cannot enter
`inpaint_pixel_local`; it is rejected or assigned to a separately defined
hard-negative recipe. Pixels outside `M` must be byte-identical to the source
at canonical geometry before downstream postprocessing. The strict QA check
ID is `outside_mask_pixel_identity_pre_postprocess`.

If the editing model alters pixels outside the supplied mask, use the actual
causal propagated support only when the API/runtime can expose and justify it.
Otherwise the sample is not `controlled_complete`.

### Deterministic source composition

Each final pixel inherits `G/C` from the source branch contributing that
pixel. For hard masks and z-order, the topmost visible source wins:

```text
G_out(x) = G_source_k(T_k^-1(x))
C_out(x) = C_source_k(T_k^-1(x))
```

`S` marks the intentionally inserted, removed, or replaced semantic support.
`source_region_id` records the winning branch instance, including background.

For alpha values strictly between 0 and 1, the final pixel is physically
mixed. The soft alpha is retained as an asset. In the binary MVP:

- the binary source assignment uses threshold `alpha >= 0.5`;
- mixed boundary pixels enter `uncertain_region`;
- the same region is removed from the `G/C` loss through each target's
  `observation_mask_asset_id`;
- `B` still includes the full transition band.

This prevents arbitrary camera-versus-generator labels at blended pixels.

### Conventional processing

JPEG/WebP/AVIF recompression, platform reencoding, ordinary resize/crop,
color/tone adjustment, denoise/sharpen, and metadata removal do not create new
`S` or `G` support. They propagate existing labels.

Geometric transforms apply the exact recorded geometry to all maps:

- binary and instance maps: nearest-neighbor interpolation;
- soft alpha and soft observation weights: bilinear interpolation followed by
  the recorded threshold only when a binary derivative is required;
- crop/pad areas without a contributing source: `uncertain_region=1` unless
  the operation defines a deterministic fill source node.

Postprocessing never changes `H`; it is an orthogonal chain recorded in
`postprocess_chain` and balanced across classes.

### Recapture

Screen, print, camera, and scanner recapture can destroy or replace local
camera/generator evidence in ways not captured by the binary MVP policy.
Until a calibrated recapture propagation policy is frozen, recaptured samples
remain a robustness/held-out slice or mask `C/G` as unknown. They must not be
silently labeled by propagating pre-recapture maps unchanged.

## Boundary Construction

For a binary causal edit mask `M`:

```text
B = Dilate(M, 3) - Erode(M, 3)
```

For multi-source composition, compute the union of boundaries between unequal
nonzero `source_region_id` values, then dilate to the same three-pixel radius.
The radius is measured after mapping to the canonical `896 x 896` canvas.

The boundary source mask, radius, morphology implementation/version, and
threshold must be stored in the mask asset or operation parameters.

## Observation Rules

The four statuses are semantically distinct:

| Status | Training behavior |
|---|---|
| `observed` | supervise where the optional observation mask is nonzero |
| `undefined` | zero loss; the target has no meaning for the sample |
| `unknown` | zero loss; the target is meaningful but unverified |
| `not_applicable` | zero loss for that auxiliary provenance map |

Unknown or undefined is never encoded as an all-zero target. Dataset loaders
must return both the target tensor and a loss-observation tensor.

## Policy Change Triggers

A new policy ID is required for any change to:

- the meaning of generator resampling or camera evidence;
- alpha-boundary handling;
- the `C` label for weak/global regeneration;
- semantic ROI acceptance rules;
- recapture propagation;
- boundary radius or coordinate space.
