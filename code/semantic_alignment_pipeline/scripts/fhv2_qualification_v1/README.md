# Formation History v2 qualification Phase A/B

This directory implements the post-pilot quota-zero contract overlay. It does
not admit samples or write to production pools.

Remote run order:

1. `init_run.py` creates a new, previously absent run root and boundary marker.
2. Copy this tool snapshot, the qualification schema and the smoke semantic
   registry into that root.
3. `run_flux_fill_preflight.py` checks the exact FLUX revision, gated access,
   runtime, storage, GPU inventory and official license page without starting
   or downloading the model.
4. `build_phase_ab_smoke.py` writes positive and negative fixtures, a complete
   attempt ledger, four separate P6 operation requests and smoke results.
5. `audit_run.py` replays every case and freezes hashes for the schema, overlay
   and tool snapshot.

Every run remains `quota_credit=0`, `qualification_only`,
`formal_admission=false`, and `pilot_outputs_promoted=false`.

P5/P7/P8 records that opt into
`fhv2_p5_p7_p8_qualification_policy_v2` use the frozen policy in
`configs/p5_p7_p8_qualification_policy_v2.json`. P5 records carry a pre-edit
`E_declared` asset and validator-recomputed
`outside_effect_fraction = |S \ Dilate(E_declared, 18)| / max(1, |S|)`; the
maximum is 0.02, with 64 independent calibration roots required per editor,
operation and recipe cell. P7/P8 keep semantic pairing and placement/contact
as hard gates, while relighting/shadow and harmonization/edge severity derive
N3/N2/N1/N0. Only N3/N2 are core candidates, with a matched 70/30 target in
each semantic-plan stratum. Legacy records without this policy version retain
their original validation semantics.

After gated access is approved, the P6 FLUX smoke uses three additional
steps, still without admission authority:

1. `prepare_p6_flux_fill_inputs.py` copies four unused train-side roots into
   the isolated run, freezes fresh GroundingDINO/SAM2 semantic instances, and
   derives operation-specific causal masks. The add operation uses a versioned
   empty-water intent envelope.
2. `run_p6_flux_fill_smoke.py` runs the exact frozen FLUX revision in four
   independent operation cells, writes raw and outside-M-restored outputs,
   derives a post-edit delta-based `S` candidate, and leaves all visual review
   pending.
3. `audit_p6_flux_fill_smoke.py` validates all records and assets, closes the
   four cells, and proves that every record and ledger row remains quota-zero.

The stored delta-derived `S` candidate is the raw max-RGB-delta>=10 support
inside `M_causal`, without morphology. Adaptive-p60 support is saved as a
separate high-confidence diagnostic channel. Open/close and minimum-component
filtering are used only for the review overlay, never for an `S` asset. Both
channels remain `candidate_pending_human_review` evidence and cannot support
`full_sample_pass` without semantic adjudication.

Outside-M exact restoration is a construction invariant covered by a unit
test, not a per-sample human-review dimension. Each attempt instead records
the raw model's outside-M changed-pixel count and fraction.

The run05 shared recipe and run06 r2 prompts are historical and rejected for
new attempts. Follow-up P6 smoke must load
`configs/p6_flux1_fill_operation_recipes_v3.json` with
`configs/p6_flux1_fill_smoke_inputs_v3.json`. The four operations retain
distinct recipe, prompt-contract and mask-contract versions. Remove uses a
background-only final-state prompt and lower guidance; replace still requires
an in-frame target with transition margin; add never exposes the word `mask`
to the model; and attribute uses the verified `strength` API with a generative
color-constrained recipe. SAM score, connected-component count and minimum
area are diagnostic evidence, with proposal fallback recorded before a source
is rejected.
