# P1-P9 quota-zero feasibility runner

This active diagnostic runner executes a small Formation History P1-P9 panel against
`fhv2_project_baseline_v1_20260728`. It does not read `archive/`, does not assign
production ownership, and refuses any root whose basename differs from the run ID.

Stages are intentionally append-only and run once in order:

1. `init`
2. `masters`
3. optional append-only `augment-sources`
4. `pre-masks`
5. optional append-only `augment-masks`
6. `klein`
7. current P6 FLUX.1 Fill r3 qualification tools
8. `composites`
9. optional append-only `augment-composites`
10. `finalize`
11. `validate`

Every record and attempt remains `quota_credit=0`, `formal_admission=false`, and
`best_of=false`. Camera assets are decoded from their RAW roots into 1024 lossless
PNG masters; 896 detector views are derived from those masters with Lanczos. The
P5/P6 `S_actual` channel is left pending when no human adjudication exists.

The checked-in config is a minimal diagnostic roster, not a quota, admission, split,
or production manifest.
