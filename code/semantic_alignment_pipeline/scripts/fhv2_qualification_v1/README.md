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

The delta-derived `S` has status `candidate_pending_human_review`; it cannot
support `full_sample_pass`. Outside-M exact restoration is an engineering
invariant only and never grants model or recipe admission.
