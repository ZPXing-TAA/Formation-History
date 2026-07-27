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
