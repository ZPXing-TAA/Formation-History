#!/usr/bin/env python3
from __future__ import annotations

import argparse
import copy
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker
from PIL import Image, ImageChops, ImageDraw, ImageFilter

from semantic_alignment.qualification import (
    P5_CONTAINMENT_POLICY,
    P5_CONTAINMENT_TOLERANCE_PX,
    P5_OUTSIDE_EFFECT_THRESHOLD,
    P5_P7_P8_POLICY_V2,
    P6_MODEL_ID,
    P6_OPERATIONS,
    P6_PIPELINE,
    P6_REVISION,
    P7_P8_NATURALNESS_POLICY,
    VISUAL_GATE_NAMES,
    append_jsonl,
    asset_ref,
    ensure_run_root,
    load_semantic_registry,
    qualification_cell_id,
    validate_probe_request,
    validate_qualification_record,
    write_json,
)


PART_LABELS = {
    2: "real_splice",
    3: "text_to_image",
    4: "i2i_global",
    5: "i2i_global_local_semantic",
    6: "inpaint_pixel_local",
    7: "real_background_ai_insert",
    8: "ai_background_real_insert",
    9: "multi_source_composite",
}
SEMANTIC_PLAN_ID = "smoke-balanced-single-object-v1"


def _save_png(path: Path, image: Image.Image) -> None:
    if path.exists():
        raise FileExistsError(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, "PNG", optimize=False, compress_level=4)


def _iso(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")


def _build_assets(root: Path) -> dict[str, dict[str, Any]]:
    size = (1024, 1024)
    label_size = (896, 896)
    source = Image.new("RGB", size)
    source_pixels = source.load()
    for y in range(size[1]):
        for x in range(size[0]):
            source_pixels[x, y] = (72 + x * 80 // 1023, 98 + y * 70 // 1023, 122)

    h = Image.new("L", label_size, 0)
    ImageDraw.Draw(h).rounded_rectangle((315, 330, 595, 610), radius=42, fill=255)
    alpha = h.filter(ImageFilter.GaussianBlur(3))
    dilated = h.filter(ImageFilter.MaxFilter(3))
    eroded = h.filter(ImageFilter.MinFilter(3))
    boundary = ImageChops.subtract(dilated, eroded)
    transition = ImageChops.difference(alpha, h).point(lambda value: 255 if value else 0)

    m_causal = Image.new("L", size, 0)
    ImageDraw.Draw(m_causal).rectangle((320, 340, 720, 740), fill=255)
    e_declared = Image.new("L", size, 0)
    ImageDraw.Draw(e_declared).ellipse((400, 410, 650, 660), fill=255)
    s_actual = Image.new("L", size, 0)
    ImageDraw.Draw(s_actual).ellipse((420, 430, 625, 640), fill=255)
    s_outside = Image.new("L", size, 0)
    ImageDraw.Draw(s_outside).ellipse((780, 780, 900, 900), fill=255)
    shadow = Image.new("L", size, 0)
    ImageDraw.Draw(shadow).ellipse((390, 680, 735, 785), fill=150)
    shadow = shadow.filter(ImageFilter.GaussianBlur(14))

    output = source.copy()
    changed = Image.new("RGB", size, (182, 65, 44))
    output.paste(changed, mask=s_actual)
    output_outside = source.copy()
    output_outside.paste(changed, mask=s_outside)

    images = {
        "source": source,
        "output": output,
        "output_outside": output_outside,
        "H": h,
        "A": alpha,
        "B": boundary,
        "transition_band": transition,
        "M_causal": m_causal,
        "E_declared": e_declared,
        "S_actual": s_actual,
        "S_outside": s_outside,
        "shadow": shadow,
    }
    refs: dict[str, dict[str, Any]] = {}
    for name, image in images.items():
        path = root / "assets" / f"{name}.png"
        _save_png(path, image)
        refs[name] = asset_ref(root, path, f"asset-{name.lower().replace('_', '-')}")
    return refs


def _gate(status: str) -> dict[str, Any]:
    return {"status": status, "evidence_refs": []}


def _p5_containment(
    root: Path,
    refs: dict[str, dict[str, Any]],
    semantic_key: str = "S_actual",
) -> dict[str, Any]:
    with Image.open(root / refs["E_declared"]["path"]) as image:
        declared = image.convert("L").point(lambda value: 255 if value else 0)
    with Image.open(root / refs[semantic_key]["path"]) as image:
        semantic = image.convert("L").point(lambda value: 255 if value else 0)
    expanded = declared.filter(ImageFilter.MaxFilter(2 * P5_CONTAINMENT_TOLERANCE_PX + 1))
    s_pixels = sum(1 for value in semantic.getdata() if value > 0)
    outside = sum(
        1
        for s_value, e_value in zip(semantic.getdata(), expanded.getdata())
        if s_value > 0 and e_value == 0
    )
    fraction = outside / max(1, s_pixels)
    return {
        "policy_version": P5_CONTAINMENT_POLICY,
        "tolerance_px": P5_CONTAINMENT_TOLERANCE_PX,
        "threshold": P5_OUTSIDE_EFFECT_THRESHOLD,
        "s_pixels": s_pixels,
        "outside_effect_pixels": outside,
        "outside_effect_fraction": fraction,
        "machine_status": "pass" if fraction <= P5_OUTSIDE_EFFECT_THRESHOLD else "fail",
    }


def _naturalness(tier: str = "N3") -> dict[str, Any]:
    values = {
        "N3": ("none", "none", "core_candidate"),
        "N2": ("mild", "none", "core_candidate"),
        "N1": ("severe", "none", "diagnostic_non_quota"),
        "N0": ("none", "none", "reject"),
    }
    relighting, harmonization, disposition = values[tier]
    return {
        "policy_version": P7_P8_NATURALNESS_POLICY,
        "human_review_status": "complete",
        "relighting_and_shadow_severity": relighting,
        "harmonization_and_edge_severity": harmonization,
        "tier": tier,
        "disposition": disposition,
    }


def _recipe(part: int, operation: str) -> dict[str, Any]:
    if part == 6:
        return {
            "recipe_version": "p6-flux1-fill-qualification-r1",
            "model_id": P6_MODEL_ID,
            "model_revision": P6_REVISION,
            "pipeline": P6_PIPELINE,
            "prompt": f"Perform exactly one local {operation.replace('_', ' ')} operation inside the supplied mask.",
            "negative_prompt": "changes outside mask, collateral edits, text artifacts, edge seams",
            "seed": 62000 + sorted(P6_OPERATIONS).index(operation),
            "mask_workflow": "pre_edit_semantic_instance_to_causal_envelope_v1",
            "preprocess": {"canvas": 1024, "mask_mode": "white_is_edit"},
            "postprocess": {"outside_M_exact_restoration": True, "establish_post_edit_S": True},
            "codec_path": "lossless_png_1024_master",
        }
    return {
        "recipe_version": f"p{part}-{operation.replace('_', '-')}-fixture-r1",
        "model_id": None,
        "model_revision": None,
        "pipeline": None,
        "prompt": None,
        "negative_prompt": None,
        "seed": None,
        "mask_workflow": "phase_ab_synthetic_fixture_v1",
        "preprocess": {"canvas": 1024},
        "postprocess": {"fixture_only": True},
        "codec_path": "lossless_png_1024_master",
    }


def _base_record(
    *,
    root: Path,
    run_id: str,
    refs: dict[str, dict[str, Any]],
    part: int,
    operation: str,
    producer: str,
    sample_suffix: str,
    preflight: dict[str, Any],
) -> dict[str, Any]:
    recorded_time = datetime.now(timezone.utc).replace(microsecond=0)
    started_time = recorded_time - timedelta(seconds=1)
    effect_frozen_time = recorded_time - timedelta(seconds=2)
    recipe = _recipe(part, operation)
    cell = {
        "part": part,
        "producer_or_model_family": producer,
        "operation_family": operation,
        "recipe_version": recipe["recipe_version"],
    }
    is_composite = part in {2, 7, 8, 9}
    is_p6_blocked = part == 6 and not preflight.get("model_smoke_allowed", False)
    component = {
        "mask_machine_pass": _gate("pass" if part != 3 and part != 4 else "not_evaluated"),
        "portable_component_pass": _gate("pass" if is_composite else "not_evaluated"),
        "full_sample_pass": _gate("pass" if is_composite else "not_evaluated"),
    }
    if is_p6_blocked:
        component = {
            "mask_machine_pass": _gate("pass"),
            "portable_component_pass": _gate("not_evaluated"),
            "full_sample_pass": _gate("blocked"),
        }

    layers: dict[str, Any] = {}
    if is_composite:
        layers.update(
            {
                "H": refs["H"],
                "A": refs["A"],
                "B": refs["B"],
                "transition_band": refs["transition_band"],
                "shadow": {
                    "status": "present",
                    "asset": refs["shadow"],
                    "coordinate_space": "canonical_1024_pixels",
                    "parameters": {"offset_xy": [22, 35], "blur_radius": 14, "opacity": 0.59},
                    "renderer_version": "phase-ab-layer-fixture-v1",
                },
                "harmonization": {
                    "status": "applied",
                    "operation_type": "fixture_local_color_and_edge_integration",
                    "parameters": {"fixture": True},
                    "scope": "component_and_transition_band",
                    "implementation_version": "phase-ab-layer-fixture-v1",
                    "support_asset": refs["M_causal"],
                },
            }
        )
        for name, derivation in (
            ("H", "thresholded_hard_visible_support"),
            ("A", "soft_fractional_ownership"),
            ("B", "dilate_H_1_minus_erode_H_1"),
            ("transition_band", "variable_physical_mixed_pixel_support"),
        ):
            layers[name] = {
                "asset": refs[name],
                "coordinate_space": "canonical_896_pixels",
                "derivation": derivation,
            }
    if part in {5, 6}:
        layers["M_causal"] = {
            "asset": refs["M_causal"],
            "coordinate_space": "canonical_1024_pixels",
            "frozen_before_edit": True,
        }
        if is_p6_blocked:
            layers["S"] = {
                "status": "not_established_no_output",
                "asset": None,
                "coordinate_space": "canonical_1024_pixels",
                "established_after_edit": True,
                "evidence_type": "no_output_preflight_blocked",
                "human_review_status": "not_applicable_no_output",
            }
        else:
            layers["S"] = {
                "status": "observed",
                "asset": refs["S_actual"],
                "coordinate_space": "canonical_1024_pixels",
                "established_after_edit": True,
                "evidence_type": "source_output_delta_human_adjudicated",
                "human_review_status": "complete",
            }
    if part == 5:
        layers["E_declared"] = {
            "asset": refs["E_declared"],
            "coordinate_space": "canonical_1024_pixels",
            "frozen_before_edit": True,
            "frozen_at": _iso(effect_frozen_time),
            "derivation": "pre_edit_operation_intent_not_post_edit_delta_or_S",
        }

    visual_gates = {name: _gate("pass") for name in VISUAL_GATE_NAMES} if part in {7, 8} else {}
    upstream = (
        [
            {
                "component_id": "portable-component-smoke-001",
                "portable_component_status": "pass",
                "record_ref": "fixtures/expected_pass/p2_component_pass.json",
            }
        ]
        if part == 9
        else []
    )
    attempt_status = "not_started_preflight_blocked" if is_p6_blocked else "smoke_fixture"
    failure_code = None
    if is_p6_blocked:
        failure_code = "PREFLIGHT_BLOCKED:" + ",".join(preflight.get("blockers", ["unknown_preflight_blocker"]))
    rights = {
        "model_license": "FLUX [dev] Non-Commercial License v2.0" if part == 6 else None,
        "use_scope": "non_commercial_research_qualification" if part == 6 else "not_applicable",
        "output_redistribution_status": (
            "conditional_review_and_ai_disclosure" if part == 6 else "not_applicable"
        ),
        "reviewed_url": (
            "https://bfl.ai/legal/non-commercial-license-terms" if part == 6 else None
        ),
        "reviewed_at": preflight.get("rights", {}).get("reviewed_at") if part == 6 else None,
    }
    record = {
        "schema_version": "fhv2_qualification_record_v1",
        "run_id": run_id,
        "sample_id": f"smoke-p{part}-{sample_suffix}",
        "part": part,
        "history_label": PART_LABELS[part],
        "sample_role": "qualification_only",
        "quota_credit": 0,
        "formal_admission": False,
        "pilot_outputs_promoted": False,
        "semantic_plan_id": SEMANTIC_PLAN_ID if part in {2, 7, 8, 9} else None,
        "qualification_cell_id": qualification_cell_id(cell),
        "qualification_cell": cell,
        "recipe": recipe,
        "admission_status": "preflight_blocked" if is_p6_blocked else "smoke_only",
        "component_admission": component,
        "visual_gates": visual_gates,
        "layers": layers,
        "upstream_components": upstream,
        "vlm": {
            "mode": "shadow_only",
            "admission_authority": "none",
            "machine_pass_may_reduce_human_review": False,
        },
        "rights": rights,
        "gate_evidence_refs": [],
        "attempt": {
            "attempt_id": f"attempt-p{part}-{sample_suffix}-001",
            "attempt_index": 1,
            "status": attempt_status,
            "source_assets": [refs["source"]],
            "mask_assets": [refs["M_causal"]] if part in {5, 6} else ([refs["H"]] if is_composite else []),
            "output_assets": [] if is_p6_blocked else [refs["output"]],
            "failure_code": failure_code,
            "started_at": _iso(started_time),
            "recorded_at": _iso(recorded_time),
        },
    }
    if part == 5:
        record["qualification_policy_version"] = P5_P7_P8_POLICY_V2
        record["p5_effect_containment"] = _p5_containment(root, refs)
    if part in {7, 8}:
        record["qualification_policy_version"] = P5_P7_P8_POLICY_V2
        record["naturalness_assessment"] = _naturalness("N3")
    return record


def _schema_errors(validator: Draft202012Validator, record: dict[str, Any]) -> list[str]:
    errors = []
    for error in sorted(validator.iter_errors(record), key=lambda item: list(item.absolute_path)):
        path = ".".join(str(item) for item in error.absolute_path) or "$"
        errors.append(f"schema:{path}:{error.message}")
    return errors


def _validate_case(
    validator: Draft202012Validator,
    record: dict[str, Any],
    semantic_plans: dict[str, dict[str, Any]],
    root: Path,
) -> list[str]:
    return _schema_errors(validator, record) + validate_qualification_record(
        record, semantic_plans=semantic_plans, root=root
    )


def _probe_requests(run_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    probes = [
        {
            "probe_family": family,
            "fit_scope": "train_only",
            "split_unit": "connected_lineage_component",
            "implementation_status": "harness_contract_smoke_only",
        }
        for family in sorted(
            {
                "caption_only_part_prediction",
                "semantic_embedding_part_prediction",
                "low_resolution_rgb_part_prediction",
            }
        )
    ]
    good = {
        "schema_version": "fhv2_shortcut_probe_smoke_v1",
        "run_id": run_id,
        "quota_credit": 0,
        "thresholds_frozen": False,
        "probes": probes,
    }
    bad = copy.deepcopy(good)
    bad["probes"] = [item for item in bad["probes"] if item["probe_family"] != "low_resolution_rgb_part_prediction"]
    return good, bad


def main() -> int:
    parser = argparse.ArgumentParser(description="Build and validate Formation History Phase A/B smoke fixtures.")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--schema", type=Path, required=True)
    parser.add_argument("--semantic-registry", type=Path, required=True)
    parser.add_argument("--preflight", type=Path, required=True)
    args = parser.parse_args()
    root = ensure_run_root(args.root, args.run_id)
    schema = json.loads(args.schema.read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    semantic_plans = load_semantic_registry(args.semantic_registry)
    preflight = json.loads(args.preflight.read_text(encoding="utf-8"))
    refs = _build_assets(root)

    pass_records: list[tuple[str, dict[str, Any]]] = []
    pass_records.append(
        (
            "p2_component_pass",
            _base_record(root=root, run_id=args.run_id, refs=refs, part=2, operation="real_splice", producer="layered_splice_renderer", sample_suffix="component-pass", preflight=preflight),
        )
    )
    pass_records.append(
        (
            "p3_cell_contract",
            _base_record(root=root, run_id=args.run_id, refs=refs, part=3, operation="full_scene_generation_role", producer="fixture_model_row", sample_suffix="cell-contract", preflight=preflight),
        )
    )
    pass_records.append(
        (
            "p4_cell_contract",
            _base_record(root=root, run_id=args.run_id, refs=refs, part=4, operation="global_relighting", producer="fixture_global_editor", sample_suffix="cell-contract", preflight=preflight),
        )
    )
    p5 = _base_record(root=root, run_id=args.run_id, refs=refs, part=5, operation="attribute_modify", producer="fixture_semantic_editor", sample_suffix="m-s-distinct", preflight=preflight)
    pass_records.append(("p5_m_s_distinct", p5))
    for operation in sorted(P6_OPERATIONS):
        pass_records.append(
            (
                f"p6_{operation}_request",
                _base_record(root=root, run_id=args.run_id, refs=refs, part=6, operation=operation, producer=P6_MODEL_ID, sample_suffix=f"{operation}-request", preflight=preflight),
            )
        )
    p7 = _base_record(root=root, run_id=args.run_id, refs=refs, part=7, operation="entity_insert", producer="fixture_ai_component_renderer", sample_suffix="four-gate-pass", preflight=preflight)
    p8 = _base_record(root=root, run_id=args.run_id, refs=refs, part=8, operation="entity_insert", producer="fixture_real_component_renderer", sample_suffix="four-gate-pass", preflight=preflight)
    p9 = _base_record(root=root, run_id=args.run_id, refs=refs, part=9, operation="multi_source_assembly", producer="fixture_layered_dag_renderer", sample_suffix="upstream-pass", preflight=preflight)
    pass_records.extend([("p7_four_gate_pass", p7), ("p8_four_gate_pass", p8), ("p9_upstream_pass", p9)])
    for part, base in ((7, p7), (8, p8)):
        n2 = copy.deepcopy(base)
        n2["sample_id"] = f"smoke-p{part}-n2-core"
        n2["attempt"]["attempt_id"] = f"attempt-p{part}-n2-core-001"
        n2["visual_gates"]["relighting_and_shadow"] = _gate("fail")
        n2["naturalness_assessment"] = _naturalness("N2")
        pass_records.append((f"p{part}_n2_core", n2))
    n1 = copy.deepcopy(p7)
    n1["sample_id"] = "smoke-p7-n1-diagnostic"
    n1["attempt"]["attempt_id"] = "attempt-p7-n1-diagnostic-001"
    n1["visual_gates"]["relighting_and_shadow"] = _gate("fail")
    n1["naturalness_assessment"] = _naturalness("N1")
    n1["component_admission"]["full_sample_pass"] = _gate("fail")
    n1["admission_status"] = "diagnostic_rejected"
    pass_records.append(("p7_n1_diagnostic", n1))
    n0 = copy.deepcopy(p8)
    n0["sample_id"] = "smoke-p8-n0-reject"
    n0["attempt"]["attempt_id"] = "attempt-p8-n0-reject-001"
    n0["visual_gates"]["semantic_pairing"] = _gate("fail")
    n0["naturalness_assessment"] = _naturalness("N0")
    n0["component_admission"]["full_sample_pass"] = _gate("fail")
    n0["admission_status"] = "diagnostic_rejected"
    pass_records.append(("p8_n0_reject", n0))

    fail_records: list[tuple[str, dict[str, Any]]] = []
    illegal_jump = copy.deepcopy(pass_records[0][1])
    illegal_jump["sample_id"] = "smoke-p2-illegal-admission-jump"
    illegal_jump["component_admission"]["mask_machine_pass"] = _gate("fail")
    fail_records.append(("p2_illegal_admission_jump", illegal_jump))
    missing_plan = copy.deepcopy(pass_records[0][1])
    missing_plan["sample_id"] = "smoke-p2-missing-semantic-plan"
    missing_plan["semantic_plan_id"] = None
    fail_records.append(("p2_missing_semantic_plan", missing_plan))
    bad_boundary = copy.deepcopy(pass_records[0][1])
    bad_boundary["sample_id"] = "smoke-p2-feather-dependent-boundary"
    bad_boundary["layers"]["B"]["asset"] = copy.deepcopy(refs["A"])
    fail_records.append(("p2_invalid_fixed_boundary", bad_boundary))

    p5_same = copy.deepcopy(p5)
    p5_same["sample_id"] = "smoke-p5-s-equals-m"
    p5_same["layers"]["S"]["asset"] = copy.deepcopy(refs["M_causal"])
    fail_records.append(("p5_s_equals_m", p5_same))
    p5_missing_s = copy.deepcopy(p5)
    p5_missing_s["sample_id"] = "smoke-p5-missing-s"
    del p5_missing_s["layers"]["S"]
    fail_records.append(("p5_missing_post_edit_s", p5_missing_s))
    p5_outside = copy.deepcopy(p5)
    p5_outside["sample_id"] = "smoke-p5-outside-effect-fraction-over-threshold"
    p5_outside["layers"]["S"]["asset"] = copy.deepcopy(refs["S_outside"])
    fail_records.append(("p5_outside_effect_fraction_over_threshold", p5_outside))
    p5_missing_effect = copy.deepcopy(p5)
    p5_missing_effect["sample_id"] = "smoke-p5-missing-declared-effect"
    del p5_missing_effect["layers"]["E_declared"]
    fail_records.append(("p5_missing_declared_effect", p5_missing_effect))
    p5_false_fraction = copy.deepcopy(p5)
    p5_false_fraction["sample_id"] = "smoke-p5-false-containment-statistics"
    p5_false_fraction["p5_effect_containment"]["outside_effect_fraction"] = 0.01
    fail_records.append(("p5_false_containment_statistics", p5_false_fraction))

    p6_old = copy.deepcopy(next(record for name, record in pass_records if name == "p6_entity_add_request"))
    p6_old["sample_id"] = "smoke-p6-rejected-model-substitution"
    p6_old["qualification_cell"]["producer_or_model_family"] = "diffusers/stable-diffusion-xl-1.0-inpainting-0.1"
    p6_old["qualification_cell_id"] = qualification_cell_id(p6_old["qualification_cell"])
    p6_old["recipe"]["model_id"] = "diffusers/stable-diffusion-xl-1.0-inpainting-0.1"
    p6_old["recipe"]["model_revision"] = "rejected-recipe"
    p6_old["recipe"]["pipeline"] = "diffusers.StableDiffusionXLInpaintPipeline"
    fail_records.append(("p6_rejected_model_substitution", p6_old))

    missing_gate = copy.deepcopy(p7)
    missing_gate["sample_id"] = "smoke-p7-missing-visual-gate"
    del missing_gate["visual_gates"]["relighting_and_shadow"]
    fail_records.append(("p7_missing_visual_gate", missing_gate))

    for part, good in ((7, p7), (8, p8)):
        for gate_name in VISUAL_GATE_NAMES:
            bad = copy.deepcopy(good)
            bad["sample_id"] = f"smoke-p{part}-{gate_name}-failed-but-full-pass"
            bad["visual_gates"][gate_name] = _gate("fail")
            fail_records.append((f"p{part}_{gate_name}_fail", bad))

    p9_bad = copy.deepcopy(p9)
    p9_bad["sample_id"] = "smoke-p9-machine-only-upstream"
    p9_bad["upstream_components"][0]["portable_component_status"] = "not_evaluated"
    fail_records.append(("p9_machine_only_upstream", p9_bad))

    case_results = []
    ledger = []
    for expected, rows, directory in (
        ("pass", pass_records, root / "fixtures" / "expected_pass"),
        ("fail", fail_records, root / "fixtures" / "expected_fail"),
    ):
        for name, record in rows:
            errors = _validate_case(validator, record, semantic_plans, root)
            actual = "pass" if not errors else "fail"
            matched = actual == expected
            record_path = directory / f"{name}.json"
            write_json(record_path, record)
            relative = str(record_path.relative_to(root))
            case_results.append(
                {
                    "case_id": name,
                    "expected": expected,
                    "actual": actual,
                    "matched_expectation": matched,
                    "record_ref": relative,
                    "errors": errors,
                }
            )
            ledger.append(
                {
                    "schema_version": "fhv2_qualification_attempt_ledger_v1",
                    "run_id": args.run_id,
                    "quota_credit": 0,
                    "formal_admission": False,
                    "case_id": name,
                    "expected_validation": expected,
                    "actual_validation": actual,
                    "record_ref": relative,
                    "attempt": record["attempt"],
                    "validation_errors": errors,
                }
            )
    append_jsonl(root / "attempts" / "attempt_ledger.jsonl", ledger)

    probe_good, probe_bad = _probe_requests(args.run_id)
    write_json(root / "manifests" / "shortcut_probe_smoke_request.json", probe_good)
    write_json(root / "fixtures" / "expected_fail" / "shortcut_probe_missing_lowres.json", probe_bad)
    probe_results = {
        "expected_pass_errors": validate_probe_request(probe_good),
        "expected_fail_errors": validate_probe_request(probe_bad),
    }
    write_json(root / "results" / "shortcut_probe_harness_smoke.json", probe_results)

    p6_manifest = {
        "schema_version": "fhv2_p6_four_operation_request_manifest_v1",
        "run_id": args.run_id,
        "quota_credit": 0,
        "formal_admission": False,
        "model_id": P6_MODEL_ID,
        "revision": P6_REVISION,
        "pipeline": P6_PIPELINE,
        "preflight_ref": str(args.preflight.resolve().relative_to(root)),
        "preflight_blockers": preflight.get("blockers", []),
        "requests": [
            {
                "operation_family": record["qualification_cell"]["operation_family"],
                "qualification_cell_id": record["qualification_cell_id"],
                "record_ref": f"fixtures/expected_pass/{name}.json",
                "execution_status": record["attempt"]["status"],
            }
            for name, record in pass_records
            if name.startswith("p6_")
        ],
    }
    write_json(root / "manifests" / "p6_four_operation_requests.json", p6_manifest)

    all_matched = all(item["matched_expectation"] for item in case_results)
    probe_ok = not probe_results["expected_pass_errors"] and bool(probe_results["expected_fail_errors"])
    summary = {
        "schema_version": "fhv2_phase_ab_smoke_result_v1",
        "run_id": args.run_id,
        "quota_credit": 0,
        "formal_admission": False,
        "records": len(case_results),
        "expected_pass": sum(item["expected"] == "pass" for item in case_results),
        "expected_fail": sum(item["expected"] == "fail" for item in case_results),
        "all_expectations_matched": all_matched,
        "shortcut_probe_harness_matched": probe_ok,
        "p6_model_smoke_executed": False,
        "p6_blockers": preflight.get("blockers", []),
        "production_admission_granted": False,
        "case_results": case_results,
    }
    write_json(root / "results" / "phase_ab_smoke_results.json", summary)
    report = [
        "# Formation History v2 Phase A/B quota-zero smoke",
        "",
        f"- Run: `{args.run_id}`",
        f"- 根目录：`{root}`",
        f"- 合同 cases：{len(case_results)}（expected-pass {summary['expected_pass']} / expected-fail {summary['expected_fail']}）",
        f"- 合同期望全部命中：`{all_matched}`",
        f"- shortcut probe harness 正负 fixture 命中：`{probe_ok}`",
        "- Quota：`quota_credit=0`；正式准入：`false`；pilot 晋升：`false`",
        "",
        "## P6",
        "",
        f"固定候选：`{P6_MODEL_ID}@{P6_REVISION}`，pipeline `{P6_PIPELINE}`。",
        f"四操作 request/cell 已分别建立：{', '.join(sorted(P6_OPERATIONS))}。",
        f"模型 smoke 未执行；preflight blockers：`{', '.join(preflight.get('blockers', [])) or 'none'}`。",
        "outside-M exact restoration 只记录为 postprocess 工程步骤，不授予 admission；没有输出时不伪造 post-edit S。",
        "",
        "## 边界",
        "",
        "本轮只验证 schema、writer、状态机、layer contract、negative fixtures 和请求可重放字段。",
        "没有冻结 cell 样本量、yield、第二 P6 family、VLM 抽检比例、ensemble、full-context core 或 shortcut 阈值。",
    ]
    report_path = root / "reports" / "PHASE_AB_SMOKE_REPORT_zh.md"
    if report_path.exists():
        raise FileExistsError(report_path)
    report_path.write_text("\n".join(report) + "\n", encoding="utf-8")
    print(json.dumps({"root": str(root), "all_expectations_matched": all_matched, "p6_blockers": preflight.get("blockers", [])}))
    return 0 if all_matched and probe_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
