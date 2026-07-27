# Formation History v2 P2-P9 Pilot Runner

This directory contains the reproducible runner used for the isolated second-round pilot. It is not a quota-bearing production pipeline.

Required boundary:

- The target root must contain `CONTROL/PILOT_ONLY_DO_NOT_PROMOTE.json` for run `fhv2-p2-p9-pilot-v2-20260727`.
- Every generated record has `quota_credit=0` and `formal_admission=false`.
- The first pilot and formal dataset are inputs neither for writing nor for visual-result reuse.

Execution order:

1. `bootstrap_and_select.py`, `freeze_target_manifest.py`
2. `run_targeted_segmentation.py`, mask review sheet and review recorders
3. `run_flux2_p3_p4_p5.py`, `build_p5_semantic_support_v2.py`
4. `run_p6_two_family.py`
5. `run_compositing_p2_p7_p8_p9.py`
6. `record_part_human_reviews.py`
7. `build_pilot_qwen_requests.py`, then the frozen visual-quality-gate CLI
8. `compare_qwen_human.py`, `build_pilot_report.py`
9. `validate_pilot_outputs.py`

The Qwen request JSONL is model-visible. Its opaque request IDs and allowlisted context exclude dataset, lineage, editor/model, history label, and acceptance state. `pilot_request_index_v2.jsonl` is an audit-only sidecar and must never be supplied to the model.

Human verdicts are frozen before actual-sample Qwen inference. Qwen remains `unvalidated + shadow_only`; its results cannot promote or formally accept a sample.
