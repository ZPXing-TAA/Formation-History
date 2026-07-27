# Formation Sample Schema

`formation_sample_v2` is the canonical per-image contract for the Formation
History dataset; `formation_sample_v1` is archival read-only. Every v2 record
also validates against `detector_ready_profile_v1`, which decides internally,
from `sample_role`, which strict obligations fire (see
[Pre-Production Contracts](#pre-production-contracts)). The contract joins five
concerns that must remain distinguishable:

1. the detector-facing observed image;
2. the mutually exclusive nine-class history target `H`;
3. the dense model targets `S/G/C/B` and their observation masks;
4. the replayable source/event graph used to derive those targets;
5. split, rights, QA, and audit evidence.

The machine-readable definitions are
[`formation_sample_v2.schema.json`](formation_sample_v2.schema.json) and
[`detector_ready_profile_v1.schema.json`](detector_ready_profile_v1.schema.json),
with [`formation_sample_v1.schema.json`](formation_sample_v1.schema.json)
retained for reading archived records. JSON Schema validates structure and
local field constraints. Run
[`validate_formation_sample.py`](validate_formation_sample.py) as well because
cross-reference, graph, class-policy, and release-gate constraints cannot all
be expressed cleanly in JSON Schema. It selects the envelope by each record's
`schema_version` and applies the strict profile to v2 records automatically, so
a mixed manifest can be checked in one pass.

The exact dense-label propagation rules are normative in
[`dense_label_contract_v2.json`](dense_label_contract_v2.json)
(`fa_qwen_dense_v2`), which supersedes the archived
[`formation_history_dense_label_policy_v1.md`](../../archive/contracts/fa_qwen_dense_v1/formation_history_dense_label_policy_v1.md).
Changing those rules requires a new dense-label policy version even when the
container schema is unchanged.

## Pre-Production Contracts

Three machine-readable contracts gate the first quota-bearing batch. They are
proposed for freeze as of 2026-07-26 and must be approved before any Part
generates formal quota:

| Contract | Policy ID | Gates |
|---|---|---|
| [`holdout_policy_v1.json`](holdout_policy_v1.json) | `fh_holdout_v1` | the final detector split |
| [`canonical_geometry_encoding_v1.json`](canonical_geometry_encoding_v1.json) | `fh_geometry_encoding_v1` | every geometric and encoding path |
| [`dense_label_contract_v2.json`](dense_label_contract_v2.json) | `fa_qwen_dense_v2` | the nine-class `S/G/C/B` truth table |

`fa_qwen_dense_v2` supersedes `fa_qwen_dense_v1`. It resolves an internal
contradiction in v1, whose boundary section both defines
`B = Dilate(M, 3) - Erode(M, 3)` and states that `B` includes the full
transition band. Those clauses disagree whenever a feather radius exceeds
three pixels, which makes `B` width class-dependent across the composition
parts. v2 keeps the morphological rule unconditionally and moves the real
soft-alpha support to a separate `transition_band` provenance map.

`fa_qwen_dense_v2` also adds `c_label_mode`, `s_evidence_mode`, and the
`g_resampling_gate_v1` per-tile check that turns the global `G=1` / `C=0`
assertion for Parts 4 and 5 into a per-tile observation state.

These three contracts require changes to `formation_sample_v1` that are **not
all additive**, so `formation_sample_v1` is not retained. Two enum widenings
(`operation_family`, `held_out_operation`) are additive for writers. Three
changes are breaking: pinning `canonicalization.interpolation` to a single
value, adding four fields under `denseLabels` (blocked outright by
`denseLabels.additionalProperties: false`), and making those fields required.

The target is therefore a two-layer split, now implemented:

| Layer | Role |
|---|---|
| `formation_sample_v2.schema.json` | Envelope. Widened enums, dense and geometry fields as optional, `interpolation` still free. |
| `detector_ready_profile_v1.schema.json` | Strict overlay via `allOf`. Fires on detector-facing `sample_role`s: pinned `interpolation`, dense fields required, `policy_version` must be `fa_qwen_dense_v2`, `transition_band.status` resolved, g-gate where applicable. |

The strict constraints live in the overlay rather than the envelope because
they do not hold for every record: `diagnostic` and `collection` records have
no complete dense label yet. Requiring them envelope-wide would produce
placeholder values, which are harder to audit than absent fields.

`formation_sample_v1` is archival read-only. See
`execution_plan_patch_v1_20260726.md` Patch 13.

### What the profile gates on, and what it must not gate on

The gate is `sample_role`. The nine detector-facing roles — `training`,
`validation`, `test`, and all six `held_out_*` — carry the full obligation set:

| `sample_role` | Strict obligations |
|---|---|
| `training`, `validation`, `test` | full set |
| any `held_out_*` | full set, regardless of `quota_credit` |
| `collection`, `diagnostic`, `rejected`, `reserve` | envelope only |

Held-out tranches are not exempt. A `transfer_gap` measured across two
different resample kernels measures the kernel, so an eval-only tranche needs
the same pinned geometry, dense v2 labels and P4/P5 g-gate as training data.

Two orthogonal facts are carried by two separate fields, and neither may stand
in for the other:

| Field | Expresses | May it select a validation profile? |
|---|---|---|
| `quota_credit` | Immutable quota accounting: `1` counts against a frozen Part collection quota, `0` is an external eval-only tranche. | **No.** |
| `contract_status` | Evidence completeness: `evidence_complete` or `evidence_incomplete`, with the missing facts enumerated in `contract_gaps`. | Yes, and a detector-facing role forbids `evidence_incomplete` outright. |

An earlier draft keyed the profile off `quota_credit=1` while the migrator
wrote `quota_credit=0` whenever evidence was missing. That made one field carry
both facts, so a record could waive every strict obligation by understating its
quota status: `sample_role=training, quota_credit=0` with `bicubic`
interpolation and stale dense labels validated clean. The gate now follows the
role that consumes the record, and an incomplete record is barred from holding
a detector-facing role rather than quietly exempted. The escape hatch for the
migration window is the `--envelope-only` command-line flag: an explicit,
auditable opt-out, not a value inside the record.

`held_out_generator` keeps `quota_credit=1`: those units were collected against
Part 3's frozen 3,900 and are excluded by split assignment, not by quota
accounting. The other `held_out_*` roles are external tranches and carry `0`.
The validator enforces this both ways — a disagreement between the role and
the credit is the contradiction the policy rewrite fixed — but the check is a
consistency assertion, never a switch.

### Files

| File | Purpose |
|---|---|
| `build_v2_schema.py` | Derives v2 from v1. Re-run after editing v1; do not hand-edit v2. |
| `patch_dense_contract_v2.py` | Completes the `fa_qwen_dense_v2` truth table: per-class `s_evidence_mode` and `transition_band` allowed statuses. Idempotent; raises rather than overwrites on conflict. |
| `migrate_v1_to_v2.py` | Staging-only audit/crosswalk helper. Reports what it cannot derive instead of guessing; its output cannot grant formal v2 admission. |
| `migrate_configs_v2.py` | Retargets `policy_ref` to `fa_qwen_dense_v2` and applies `FH-SC-002`. |
| `examples/i2i_global_local_semantic.json` | Original v1 record, kept as the migration input fixture. |
| `examples/i2i_global_local_semantic_v2_pending.json` | Migration output with gaps: demoted to `collection` / `pending_split`, envelope-valid. |
| `examples/i2i_global_local_semantic_v2_detector_ready.json` | Fully populated detector-facing record; the profile's positive control. |

P5 keeps two coordinate layers in one record. `production_annotations` holds
the 1024 operation envelope and semantic support as geometry JSON plus PNG u8;
`annotation_containment` binds their 18px containment check. The transformed
896 `S` mask remains in `mask_assets` and back-references its 1024 semantic
support through `source_annotation_ids`. This separation preserves the
single-canvas invariant for detector targets while retaining annotation
provenance.

### v1 audit and crosswalk

```bash
python3 data/schemas/migrate_v1_to_v2.py <in.json> -o <out.json>
python3 data/schemas/migrate_configs_v2.py --dry-run
python3 data/schemas/validate_formation_sample.py <out.json>
python3 data/schemas/validate_formation_sample.py <out.json> --envelope-only
```

The helper derives what follows from the class label (`c_label_mode`,
`s_evidence_mode`, `policy_version`) and reports the rest as gaps. It never
invents a fact: a placeholder that passes validation is worse than an absent
field, because it silently converts a missing fact into an asserted one.

A record with gaps keeps its current quota evidence and is **demoted for staging**:
`contract_status=evidence_incomplete`, `contract_gaps` listing the missing
facts, `sample_role` moved to `collection` and `split.name` to `pending_split`.
It is not exempted from the strict profile; it is disqualified from the roles
that profile governs, until production supplies the facts.

The audit runs on v1 and v2 alike, so re-running after production fills the
facts re-judges evidence completeness. It does not restore or authorize a
formal role, split, or quota fact: formal v2 records are rebuilt from frozen
quota/split manifests and source masters by the v2 writer.
Re-running a still-incomplete v2 record reports the same gaps rather than
returning early and reporting it as complete. `contract_gaps` is recomputed on
every pass and compared against the stored list, so a stale list cannot
accompany a claim of completeness.

`--envelope-only` skips the strict profile during the migration window;
production manifests must pass with it on. Even under `--envelope-only` the
validator still reports non-pinned interpolation and stale dense-policy
versions for detector-facing records, so the flag suppresses the schema
overlay, not the substantive finding.

`transition_band` is migrated as `status: unknown`, not as an all-zero mask. v1
folded the transition band into `B`, so no separate support was ever recorded,
and an all-zero mask here would be a positive claim of a hard edge.

`FH-SC-002` also realigns the Part 3 `role_bucket` metadata: the config had 5
`held_out_analysis_candidate` rows (1,500) against `fh_holdout_v1`'s 3 (900), so
ProGAN and SD-v1.4 move to `production_pool`. The 3-row branch is the confirmed
one: it keeps an old and a new GAN plus an old and a new diffusion anchor in
training, and avoids one holdout axis taking 38% of Part 3. The 13 rows, the
300-per-row quota and the 3,900 collection total are unchanged; the training
pool grows from 2,400 to 3,000. All 13 rows now carry an explicit mandatory
collection status (`mandatory` for the 10 production rows,
`mandatory_held_out` for the 3 held-out rows) — no row is left at
`optional_older_baseline`, which would have contradicted the mandatory-13
statement. Rationale is recorded in `holdout_policy_v1.json` under
`generator_family.reconciliation_with_existing_config`.

```bash
python3 data/schemas/validate_formation_sample.py \
  data/schemas/examples/i2i_global_local_semantic_v2_detector_ready.json
python3 -m unittest discover -s data/schemas -t data/schemas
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

Before a split is frozen, accepted collection records use
`sample_role=collection` and `split.name=pending_split`. This is an explicit
pre-split state, not an alias for training or diagnostic data.

The split unit is a root lineage, connected multi-source component, or a
controlled pair. No source root or descendant may cross train/validation/test.
All branches of a composite must be assigned together. Part 5 `paired_core`
records use `assignment_unit=controlled_pair`, share `paired_group_id` with
one Part 4 sibling, and match exact source, editor revision, canonical base
recipe/hyperparameters, geometry, postprocess, and controllable randomness.
Part 5 `broad_part5_pool` records use `assignment_unit=root_lineage` and omit
pair fields. Both pools require the same verified local semantic target.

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
| `i2i_global_local_semantic` | global regeneration plus causal semantic ROI | observed local | observed one | observed zero under MVP policy | semantic change verified; exact Part 4/5 match additionally required for `paired_core` |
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

`fa_qwen_dense_v2` `rule_b_unified` pins `r = 1` in canonical `896 x 896`
coordinates, giving a `3`-pixel band width. The contract is the normative
source; earlier drafts of this section quoted `r = 3`, which is the resulting
width, not the radius. The rule is unconditional and identical for all nine
classes; `M_hard` is the accepted causal edit support (or accepted semantic
support `S`) for local-edit classes, and the boundary between unequal nonzero
`source_region_id` values for composition classes.

Alpha-transition pixels remain represented in the soft alpha asset; the
binary evaluation boundary is derived with a recorded threshold of `0.5`.
Where a class can carry real soft-alpha or feather support, the record must
resolve `transition_band.status` to `observed` or `not_applicable` per the
contract's per-class allowed set. Later soft-boundary experiments require a
new dense-label policy version.

## Versioning Rules

- Additive optional metadata may retain `formation_sample_v1`, but only where
  the containing object permits it. Objects declared
  `additionalProperties: false` (including `denseLabels`) cannot take new
  fields without a container version bump, optional or not.
- Widening an enum is additive for writers and non-neutral for consumers. Any
  consumer that exhaustively switches on the enum must be updated in the same
  change.
- Changing class precedence, `S/G/C/B` semantics, coordinate rules, or mask
  value semantics requires a new policy version and regeneration of labels.
- Removing or renaming required fields requires `formation_sample_v2`. So does
  adding a required field, and so does narrowing an existing enum: both
  invalidate previously valid documents.
- Registry content is versioned independently and referenced by stable IDs.
- A migrated legacy record keeps its original manifest path, schema version,
  digest, and export timestamp in `audit.source_manifest_refs`.
