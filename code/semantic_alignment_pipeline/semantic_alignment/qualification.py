from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from PIL import Image, ImageFilter


QUALIFICATION_SCHEMA_VERSION = "fhv2_qualification_record_v1"
P5_P7_P8_POLICY_V2 = "fhv2_p5_p7_p8_qualification_policy_v2"
P5_CONTAINMENT_POLICY = "p5_declared_effect_containment_v1"
P5_CONTAINMENT_TOLERANCE_PX = 18
P5_OUTSIDE_EFFECT_THRESHOLD = 0.02
P7_P8_NATURALNESS_POLICY = "p7_p8_naturalness_tier_v1"
P7_P8_CORE_TIER_WEIGHTS = {"N3": 0.7, "N2": 0.3}
MATCHED_PARTS = {2, 7, 8, 9}
COMPOSITE_PARTS = {2, 7, 8, 9}
LOCAL_EDIT_PARTS = {5, 6}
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
P6_MODEL_ID = "black-forest-labs/FLUX.1-Fill-dev"
P6_REVISION = "358293da0354175698b67ec8299acf928313a78a"
P6_PIPELINE = "diffusers.FluxFillPipeline"
P6_OPERATIONS = {"entity_add", "entity_remove", "entity_replace", "attribute_modify"}
P6_R2_OPERATION_CONTRACTS = {
    "attribute_modify": {
        "recipe_version": "p6-flux1-fill-attribute-preserve-r2",
        "prompt_contract_version": "p6-attribute-final-state-color-v2",
        "mask_contract_version": "p6-attribute-target-plus-inner-transition-v2",
        "methods": {"lower_strength_fill", "generative_color_constrained_fill"},
    },
    "entity_remove": {
        "recipe_version": "p6-flux1-fill-remove-closure-r2",
        "prompt_contract_version": "p6-remove-final-background-state-v2",
        "mask_contract_version": "p6-remove-semantic-closure-plus-inner-transition-v2",
        "methods": {"removal_closure_fill"},
    },
    "entity_replace": {
        "recipe_version": "p6-flux1-fill-replace-inframe-r2",
        "prompt_contract_version": "p6-replace-final-entity-state-v2",
        "mask_contract_version": "p6-replace-complete-target-plus-inner-transition-v2",
        "methods": {"in_frame_replacement_fill"},
    },
    "entity_add": {
        "recipe_version": "p6-flux1-fill-add-contextual-r2",
        "prompt_contract_version": "p6-add-contextual-final-state-v2",
        "mask_contract_version": "p6-add-effect-support-plus-inner-transition-v2",
        "methods": {"contextual_support_aware_fill"},
    },
}
P6_R3_OPERATION_CONTRACTS = {
    "attribute_modify": {
        "recipe_version": "p6-flux1-fill-attribute-color-constrained-r3",
        "prompt_contract_version": "p6-attribute-final-state-color-v3",
        "mask_contract_version": "p6-attribute-target-support-r3",
        "methods": {"generative_color_constrained_fill"},
    },
    "entity_remove": {
        "recipe_version": "p6-flux1-fill-remove-background-only-r3",
        "prompt_contract_version": "p6-remove-final-background-state-v3",
        "mask_contract_version": "p6-remove-semantic-closure-r3",
        "methods": {"removal_closure_fill"},
    },
    "entity_replace": {
        "recipe_version": "p6-flux1-fill-replace-inframe-r3",
        "prompt_contract_version": "p6-replace-final-entity-state-v3",
        "mask_contract_version": "p6-replace-complete-target-r3",
        "methods": {"in_frame_replacement_fill"},
    },
    "entity_add": {
        "recipe_version": "p6-flux1-fill-add-contextual-r3",
        "prompt_contract_version": "p6-add-contextual-final-state-v3",
        "mask_contract_version": "p6-add-effect-support-r3",
        "methods": {"contextual_support_aware_fill"},
    },
}
VISUAL_GATE_NAMES = (
    "semantic_pairing",
    "geometric_placement_and_contact",
    "relighting_and_shadow",
    "harmonization_and_edge_integration",
)
P7_P8_HARD_GATE_NAMES = VISUAL_GATE_NAMES[:2]
SHORTCUT_PROBE_FAMILIES = {
    "caption_only_part_prediction",
    "semantic_embedding_part_prediction",
    "low_resolution_rgb_part_prediction",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return "sha256:" + digest.hexdigest()


def qualification_cell_id(cell: dict[str, Any]) -> str:
    canonical = {
        "part": cell["part"],
        "producer_or_model_family": cell["producer_or_model_family"],
        "operation_family": cell["operation_family"],
        "recipe_version": cell["recipe_version"],
    }
    digest = hashlib.sha256(canonical_json(canonical).encode("utf-8")).hexdigest()[:20]
    return f"fhq-p{canonical['part']}-{digest}"


def asset_ref(root: Path, path: Path, asset_id: str) -> dict[str, Any]:
    root = root.resolve()
    path = path.resolve()
    relative = path.relative_to(root)
    with Image.open(path) as image:
        width, height = image.size
    return {
        "asset_id": asset_id,
        "path": str(relative),
        "sha256": sha256_file(path),
        "width": width,
        "height": height,
        "media_type": "image/png",
    }


def load_semantic_registry(path: Path) -> dict[str, dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("schema_version") != "fhv2_matched_semantic_plan_registry_v1":
        raise ValueError("unexpected matched semantic-plan registry schema")
    required = set(payload.get("required_template_fields", []))
    templates: dict[str, dict[str, Any]] = {}
    for template in payload.get("templates", []):
        plan_id = template.get("semantic_plan_id")
        missing = sorted(required - set(template))
        if not plan_id or missing:
            raise ValueError(f"invalid semantic template {plan_id!r}; missing={missing}")
        if plan_id in templates:
            raise ValueError(f"duplicate semantic_plan_id: {plan_id}")
        templates[plan_id] = template
    if not templates:
        raise ValueError("semantic registry has no templates")
    return templates


def _gate_status(record: dict[str, Any], name: str) -> str:
    return record["component_admission"][name]["status"]


def _mask_pixels(root: Path, asset: dict[str, Any]) -> set[tuple[int, int]]:
    path = (root / asset["path"]).resolve()
    path.relative_to(root.resolve())
    with Image.open(path) as image:
        mask = image.convert("L")
        width, height = mask.size
        return {
            (index % width, index // width)
            for index, value in enumerate(mask.getdata())
            if value > 0
        }


def _asset_integrity_errors(record: dict[str, Any], root: Path) -> list[str]:
    errors: list[str] = []
    seen: set[tuple[str, str]] = set()

    def visit(value: Any) -> None:
        if isinstance(value, dict):
            if {"asset_id", "path", "sha256", "width", "height", "media_type"}.issubset(value):
                key = (value["path"], value["sha256"])
                if key in seen:
                    return
                seen.add(key)
                path = (root / value["path"]).resolve()
                try:
                    path.relative_to(root.resolve())
                except ValueError:
                    errors.append(f"asset escapes qualification root: {value['path']}")
                    return
                if not path.is_file():
                    errors.append(f"asset is missing: {value['path']}")
                    return
                if sha256_file(path) != value["sha256"]:
                    errors.append(f"asset hash mismatch: {value['path']}")
                with Image.open(path) as image:
                    if list(image.size) != [value["width"], value["height"]]:
                        errors.append(f"asset dimensions mismatch: {value['path']}")
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    visit(record)
    return errors


def _fixed_boundary_error(record: dict[str, Any], root: Path) -> str | None:
    layers = record.get("layers", {})
    h = layers.get("H", {}).get("asset")
    b = layers.get("B", {}).get("asset")
    if not h or not b:
        return None
    h_path = (root / h["path"]).resolve()
    b_path = (root / b["path"]).resolve()
    with Image.open(h_path) as image:
        hard = image.convert("L").point(lambda value: 255 if value else 0)
    expected = Image.frombytes(
        "L",
        hard.size,
        bytes(
            max_value - min_value
            for max_value, min_value in zip(
                hard.filter(ImageFilter.MaxFilter(3)).getdata(),
                hard.filter(ImageFilter.MinFilter(3)).getdata(),
            )
        ),
    )
    with Image.open(b_path) as image:
        observed = image.convert("L")
    if observed.size != (896, 896):
        return "B must be encoded in canonical 896 detector space"
    if observed.tobytes() != expected.tobytes():
        return "B must equal Dilate(H,1)-Erode(H,1), independent of feather width"
    return None


def _legacy_p5_containment_error(record: dict[str, Any], root: Path) -> str | None:
    layers = record.get("layers", {})
    m = layers.get("M_causal", {}).get("asset")
    s = layers.get("S", {}).get("asset")
    if not m or not s:
        return None
    m_path = (root / m["path"]).resolve()
    s_path = (root / s["path"]).resolve()
    m_path.relative_to(root.resolve())
    s_path.relative_to(root.resolve())
    with Image.open(m_path) as image:
        m_mask = image.convert("L").point(lambda value: 255 if value else 0)
    with Image.open(s_path) as image:
        s_mask = image.convert("L").point(lambda value: 255 if value else 0)
    if not s_mask.getbbox() or not m_mask.getbbox():
        return None
    # A 37px max filter is an 18px Chebyshev dilation on the 1024 canvas.
    expanded = m_mask.filter(ImageFilter.MaxFilter(37))
    outside = sum(
        1
        for s_value, m_value in zip(s_mask.getdata(), expanded.getdata())
        if s_value > 0 and m_value == 0
    )
    if outside:
        return f"P5 S exceeds the 1024-space 18px M_causal tolerance at {outside} pixels"
    return None


def _p5_effect_containment_errors(record: dict[str, Any], root: Path | None) -> list[str]:
    errors: list[str] = []
    layers = record.get("layers", {})
    e = layers.get("E_declared", {}).get("asset")
    s = layers.get("S", {}).get("asset")
    containment = record.get("p5_effect_containment")
    if not e:
        errors.append("P5 policy v2 requires a pre-edit E_declared asset")
    declared_layer = layers.get("E_declared", {})
    if declared_layer.get("derivation") != "pre_edit_operation_intent_not_post_edit_delta_or_S":
        errors.append("P5 E_declared must come from pre-edit operation intent, not post-edit S or delta")
    frozen_at = declared_layer.get("frozen_at")
    started_at = record.get("attempt", {}).get("started_at")
    try:
        frozen_time = datetime.fromisoformat(str(frozen_at).replace("Z", "+00:00"))
        started_time = datetime.fromisoformat(str(started_at).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        errors.append("P5 policy v2 requires parseable E_declared frozen_at and attempt started_at")
    else:
        if frozen_time.tzinfo is None or started_time.tzinfo is None:
            errors.append("P5 policy v2 requires timezone-aware E_declared frozen_at and attempt started_at")
        elif frozen_time >= started_time:
            errors.append("P5 E_declared must be frozen before the corresponding edit attempt starts")
    if not isinstance(containment, dict):
        errors.append("P5 policy v2 requires p5_effect_containment")
        return errors
    if containment.get("policy_version") != P5_CONTAINMENT_POLICY:
        errors.append("P5 effect containment policy_version mismatch")
    if containment.get("tolerance_px") != P5_CONTAINMENT_TOLERANCE_PX:
        errors.append("P5 effect containment must use the frozen 18px tolerance")
    if containment.get("threshold") != P5_OUTSIDE_EFFECT_THRESHOLD:
        errors.append("P5 outside_effect_fraction threshold must equal 0.02")
    declared_fraction = containment.get("outside_effect_fraction")
    if isinstance(declared_fraction, (int, float)):
        expected_status = "pass" if declared_fraction <= P5_OUTSIDE_EFFECT_THRESHOLD else "fail"
        if containment.get("machine_status") != expected_status:
            errors.append("P5 containment machine_status disagrees with outside_effect_fraction")
    if root is None or not e or not s:
        return errors

    e_path = (root / e["path"]).resolve()
    s_path = (root / s["path"]).resolve()
    e_path.relative_to(root.resolve())
    s_path.relative_to(root.resolve())
    with Image.open(e_path) as image:
        e_mask = image.convert("L").point(lambda value: 255 if value else 0)
    with Image.open(s_path) as image:
        s_mask = image.convert("L").point(lambda value: 255 if value else 0)
    if e_mask.size != (1024, 1024) or s_mask.size != (1024, 1024):
        return errors + ["P5 E_declared and S must use the canonical 1024 canvas"]

    filter_size = 2 * P5_CONTAINMENT_TOLERANCE_PX + 1
    expanded = e_mask.filter(ImageFilter.MaxFilter(filter_size))
    s_pixels = sum(1 for value in s_mask.getdata() if value > 0)
    outside_pixels = sum(
        1
        for s_value, e_value in zip(s_mask.getdata(), expanded.getdata())
        if s_value > 0 and e_value == 0
    )
    fraction = outside_pixels / max(1, s_pixels)
    if containment.get("s_pixels") != s_pixels:
        errors.append("P5 declared s_pixels disagrees with the S asset")
    if containment.get("outside_effect_pixels") != outside_pixels:
        errors.append("P5 declared outside_effect_pixels disagrees with E_declared and S")
    if not isinstance(declared_fraction, (int, float)) or abs(declared_fraction - fraction) > 1e-12:
        errors.append("P5 declared outside_effect_fraction disagrees with E_declared and S")
    expected_status = "pass" if fraction <= P5_OUTSIDE_EFFECT_THRESHOLD else "fail"
    if containment.get("machine_status") != expected_status:
        errors.append("P5 containment machine_status disagrees with recomputed assets")
    return errors


def _p7_p8_naturalness_errors(record: dict[str, Any], full_status: str) -> list[str]:
    assessment = record.get("naturalness_assessment")
    if not isinstance(assessment, dict):
        return ["P7/P8 policy v2 requires naturalness_assessment"]

    errors: list[str] = []
    if assessment.get("policy_version") != P7_P8_NATURALNESS_POLICY:
        errors.append("P7/P8 naturalness policy_version mismatch")
    if assessment.get("human_review_status") != "complete":
        errors.append("P7/P8 naturalness tier requires completed human review")

    gates = record.get("visual_gates", {})
    hard_pass = all(gates.get(name, {}).get("status") == "pass" for name in P7_P8_HARD_GATE_NAMES)
    severities = {
        "relighting_and_shadow": assessment.get("relighting_and_shadow_severity"),
        "harmonization_and_edge_integration": assessment.get("harmonization_and_edge_severity"),
    }
    for name, severity in severities.items():
        gate_status = gates.get(name, {}).get("status")
        expected_gate_status = "pass" if severity == "none" else "fail"
        if severity in {"none", "mild", "severe"} and gate_status != expected_gate_status:
            errors.append(f"P7/P8 {name} gate disagrees with naturalness severity")

    if not hard_pass:
        expected_tier = "N0"
    elif "severe" in severities.values():
        expected_tier = "N1"
    elif "mild" in severities.values():
        expected_tier = "N2"
    else:
        expected_tier = "N3"
    expected_disposition = {
        "N3": "core_candidate",
        "N2": "core_candidate",
        "N1": "diagnostic_non_quota",
        "N0": "reject",
    }[expected_tier]
    if assessment.get("tier") != expected_tier:
        errors.append(f"P7/P8 naturalness tier must be {expected_tier} for the recorded gates")
    if assessment.get("disposition") != expected_disposition:
        errors.append(f"P7/P8 disposition must be {expected_disposition} for {expected_tier}")
    if full_status == "pass" and expected_tier not in {"N3", "N2"}:
        errors.append("P7/P8 full_sample_pass is limited to N3 and N2")
    return errors


def _largest_remainder(total: int, weights: dict[str, float]) -> dict[str, int]:
    raw = {name: total * weight for name, weight in weights.items()}
    allocated = {name: int(value) for name, value in raw.items()}
    remaining = total - sum(allocated.values())
    order = sorted(weights, key=lambda name: (-(raw[name] - allocated[name]), name))
    for name in order[:remaining]:
        allocated[name] += 1
    return allocated


def validate_p7_p8_tier_quota_plan(payload: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if payload.get("schema_version") != "fhv2_p7_p8_tier_quota_plan_smoke_v1":
        errors.append("unexpected P7/P8 tier quota-plan schema")
    if payload.get("quota_credit") != 0 or payload.get("formal_admission") is not False:
        errors.append("P7/P8 tier-plan smoke must remain quota-zero and non-admitting")
    if payload.get("execution_mode") != "contract_only_not_sample_allocation":
        errors.append("P7/P8 70/30 smoke may validate only the integer contract")
    if payload.get("production_quota_achieved") is not False:
        errors.append("P7/P8 tier-plan smoke cannot claim production quota")
    if payload.get("smoke_distribution_forced_to_target") is not False:
        errors.append("small P7/P8 smoke must not be forced to the 70/30 target")

    for stratum in payload.get("strata", []):
        total = stratum.get("quota_per_part")
        weights = stratum.get("target_weights")
        if not isinstance(total, int) or total < 1:
            errors.append("P7/P8 tier-plan quota_per_part must be a positive integer")
            continue
        if weights != P7_P8_CORE_TIER_WEIGHTS:
            errors.append("P7/P8 tier-plan weights must remain N3=0.7 and N2=0.3")
            continue
        expected = _largest_remainder(total, weights)
        parts = stratum.get("parts", {})
        if set(parts) != {"7", "8"}:
            errors.append("P7/P8 tier-plan must contain both matched Parts")
            continue
        for part in ("7", "8"):
            if parts.get(part) != expected:
                errors.append(f"P{part} integer tier allocation disagrees with largest remainder")
        if parts.get("7") != parts.get("8"):
            errors.append("P7 and P8 tier allocations must match within each semantic stratum")
    if not payload.get("strata"):
        errors.append("P7/P8 tier-plan has no semantic strata")
    return errors


def _p6_operation_errors(
    record: dict[str, Any],
    expected_contracts: dict[str, dict[str, Any]],
) -> list[str]:
    errors: list[str] = []
    cell = record.get("qualification_cell", {})
    recipe = record.get("recipe", {})
    operation = cell.get("operation_family")
    expected = expected_contracts.get(operation)
    if expected is None:
        return ["P6 operation record has an unknown operation family"]

    if recipe.get("recipe_version") != expected["recipe_version"]:
        errors.append("P6 operations must use distinct frozen recipe versions")
    contract = recipe.get("operation_contract")
    if not isinstance(contract, dict):
        return errors + ["P6 r2 recipe requires an operation_contract"]
    if contract.get("operation_family") != operation:
        errors.append("P6 operation_contract disagrees with the qualification cell")
    if contract.get("prompt_contract_version") != expected["prompt_contract_version"]:
        errors.append("P6 prompt contract does not match the operation")
    if contract.get("mask_contract_version") != expected["mask_contract_version"]:
        errors.append("P6 mask contract does not match the operation")
    if contract.get("method") not in expected["methods"]:
        errors.append("P6 method is not allowed for the operation")

    eligibility = contract.get("target_eligibility", {})
    attempt_status = record.get("attempt", {}).get("status")
    inference_eligible = (
        eligibility.get("status") == "pass"
        and eligibility.get("eligible_for_inference") is True
    )
    if attempt_status == "not_started_preflight_blocked":
        if inference_eligible:
            errors.append("a pre-inference-blocked P6 attempt cannot claim eligibility pass")
        if record.get("admission_status") != "diagnostic_rejected":
            errors.append("a pre-inference-blocked P6 attempt must remain diagnostic_rejected")
    elif not inference_eligible:
        errors.append("P6 inference requires a passing source-target eligibility gate")

    operation_eligibility_applies = attempt_status != "not_started_preflight_blocked"
    if (
        operation_eligibility_applies
        and operation in {"entity_remove", "entity_replace"}
        and eligibility.get("complete_in_frame") is not True
    ):
        errors.append("P6 remove/replace target must be complete in frame")
    risk_flags = set(eligibility.get("risk_flags", []))
    if (
        operation_eligibility_applies
        and operation in {"entity_remove", "entity_replace"}
        and "source_target_frame_truncation" in risk_flags
    ):
        errors.append("frame-truncated targets are ineligible before P6 r2 inference")

    transition = contract.get("transition_treatment", {})
    transition_width = transition.get("width_px")
    frame_margin = eligibility.get("frame_margin_px")
    if transition.get("inside_M_causal") is not True:
        errors.append("P6 transition treatment must remain inside M_causal")
    if not isinstance(transition_width, int) or transition_width < 1:
        errors.append("P6 transition width must be a positive integer")
    if operation_eligibility_applies and operation in {"entity_remove", "entity_replace"}:
        if not isinstance(frame_margin, int) or (
            isinstance(transition_width, int) and frame_margin < transition_width
        ):
            errors.append("P6 remove/replace frame margin must cover the transition width")
    if contract.get("outside_M_exact_identity") is not True:
        errors.append("P6 must retain outside-M exact identity")

    s_policy = contract.get("S_candidate_policy", {})
    if s_policy.get("semantic_ground_truth") is not False or s_policy.get(
        "requires_human_adjudication"
    ) is not True:
        errors.append("P6 delta support may only localize candidate S for human adjudication")
    if expected_contracts is P6_R2_OPERATION_CONTRACTS:
        if s_policy.get("p60_delta_use") != "review_localization_only":
            errors.append("P6 r2 p60 delta may only localize candidate S")
    else:
        if (
            s_policy.get("low_threshold_rgb_max") != 10
            or s_policy.get("low_threshold_use") != "raw_localization_candidate"
            or s_policy.get("high_confidence_channel") != "adaptive_p60_diagnostic_only"
            or s_policy.get("stored_S_candidate_morphology") != "none"
            or s_policy.get("overlay_morphology_only") is not True
        ):
            errors.append("P6 r3 requires raw low-threshold S evidence and a separate p60 channel")
        prompt = str(recipe.get("prompt") or "").lower().split()
        normalized_tokens = {token.strip(".,;:!?()[]{}\"'") for token in prompt}
        if "mask" in normalized_tokens or "masks" in normalized_tokens:
            errors.append("P6 r3 prompts must not expose the implementation word mask")

    closure = eligibility.get("attached_support_closure")
    if operation_eligibility_applies and operation == "entity_remove" and closure not in {
        "included_in_M",
        "target_has_no_attached_support",
    }:
        errors.append("P6 remove requires attached-support closure inside M")
    if operation_eligibility_applies and operation == "entity_replace" and closure not in {
        "included_in_M",
        "target_has_no_attached_support",
    }:
        errors.append("P6 replace requires an in-frame closed target support")
    if operation_eligibility_applies and operation == "entity_add":
        if contract.get("contextual_intent_present") is not True:
            errors.append("P6 add requires frozen contextual intent")
        if contract.get("support_relation") in {None, "", "not_applicable"}:
            errors.append("P6 add requires a concrete support or contact relation")
    if operation == "attribute_modify":
        if contract.get("generative_event_required") is not True:
            errors.append("a non-generative color transform is not P6")
        if contract.get("geometry_preservation_target") is not True:
            errors.append("P6 attribute requires target-geometry preservation")
        if contract.get("method") in {
            "lower_strength_fill",
            "generative_color_constrained_fill",
        }:
            strength = recipe.get("preprocess", {}).get("strength")
            if not isinstance(strength, (int, float)) or not 0 < strength < 1:
                errors.append("P6 attribute recipe requires an effective 0 < strength < 1")
    return errors


def validate_qualification_record(
    record: dict[str, Any],
    *,
    semantic_plans: dict[str, dict[str, Any]],
    root: Path | None = None,
) -> list[str]:
    errors: list[str] = []
    part = record.get("part")
    qualification_policy = record.get("qualification_policy_version")

    if record.get("schema_version") != QUALIFICATION_SCHEMA_VERSION:
        errors.append("schema_version must be fhv2_qualification_record_v1")
    if record.get("sample_role") != "qualification_only":
        errors.append("sample_role must remain qualification_only")
    if record.get("quota_credit") != 0:
        errors.append("qualification records must have quota_credit=0")
    if record.get("formal_admission") is not False:
        errors.append("qualification records cannot claim formal admission")
    if record.get("pilot_outputs_promoted") is not False:
        errors.append("pilot outputs cannot be promoted")
    if record.get("admission_status") == "admitted":
        errors.append("qualification records cannot be admitted")
    if PART_LABELS.get(part) != record.get("history_label"):
        errors.append("part/history_label mismatch")

    cell = record.get("qualification_cell", {})
    if cell.get("part") != part:
        errors.append("qualification cell part disagrees with record part")
    if cell and record.get("qualification_cell_id") != qualification_cell_id(cell):
        errors.append("qualification_cell_id is not derived from the frozen four-field cell key")
    recipe = record.get("recipe", {})
    if cell.get("recipe_version") != recipe.get("recipe_version"):
        errors.append("qualification cell recipe_version disagrees with recipe")

    semantic_plan_id = record.get("semantic_plan_id")
    if part in MATCHED_PARTS and semantic_plan_id not in semantic_plans:
        errors.append("matched Part requires a registered semantic_plan_id")
    if part not in MATCHED_PARTS and semantic_plan_id is not None:
        errors.append("non-matched Part must not claim the P2/P7/P8/P9 semantic plan")

    machine = _gate_status(record, "mask_machine_pass")
    portable = _gate_status(record, "portable_component_pass")
    full = _gate_status(record, "full_sample_pass")
    if portable == "pass" and machine != "pass":
        errors.append("portable_component_pass cannot pass before mask_machine_pass")
    if full == "pass" and portable != "pass":
        errors.append("full_sample_pass cannot pass before portable_component_pass")

    layers = record.get("layers", {})
    if part in LOCAL_EDIT_PARTS:
        m = layers.get("M_causal")
        s = layers.get("S")
        if not m or not s:
            errors.append("P5/P6 require separate M_causal and S layer records")
        else:
            m_asset = m.get("asset")
            s_asset = s.get("asset")
            if m_asset and s_asset and (
                m_asset.get("asset_id") == s_asset.get("asset_id")
                or m_asset.get("sha256") == s_asset.get("sha256")
            ):
                errors.append("S := M_causal is forbidden; assets and content hashes must differ")
            if s.get("status") == "not_established_no_output":
                attempt_status = record.get("attempt", {}).get("status")
                expected_evidence = {
                    "not_started_preflight_blocked": "no_output_preflight_blocked",
                    "failed": "no_output_attempt_failed",
                }.get(attempt_status)
                if expected_evidence is None:
                    errors.append("S may be unestablished only for a blocked or failed no-output attempt")
                elif s.get("evidence_type") != expected_evidence:
                    errors.append("no-output S evidence_type disagrees with attempt status")
                if s.get("human_review_status") != "not_applicable_no_output":
                    errors.append("no-output S must not claim human review")
                if s_asset is not None:
                    errors.append("S without an output must not carry a fabricated asset")
            elif s_asset is None:
                errors.append("observed S requires an actual post-edit support asset")
            if s.get("status") == "candidate_pending_human_review":
                if s.get("human_review_status") != "pending":
                    errors.append("candidate S must remain pending human review")
                if s.get("evidence_type") != "source_output_delta_candidate":
                    errors.append("candidate S must use source_output_delta_candidate evidence")
                if full == "pass":
                    errors.append("a candidate S cannot support full_sample_pass")
            if s.get("status") in {"observed", "observed_empty"}:
                if s.get("human_review_status") != "complete":
                    errors.append("observed S requires completed human review")
                if s.get("evidence_type") != "source_output_delta_human_adjudicated":
                    errors.append("observed S requires human-adjudicated source/output evidence")

    if qualification_policy is not None and part not in {5, 7, 8}:
        errors.append("the P5/P7/P8 qualification policy may only be used by P5, P7 or P8")
    if part == 5:
        if qualification_policy == P5_P7_P8_POLICY_V2:
            errors.extend(_p5_effect_containment_errors(record, root))
            s = layers.get("S", {})
            if full == "pass" and s.get("status") != "observed":
                errors.append("P5 full_sample_pass requires a non-empty human-adjudicated S")
        else:
            if "E_declared" in layers or "p5_effect_containment" in record:
                errors.append("P5 declared-effect fields require qualification policy v2")
            if root is not None:
                containment_error = _legacy_p5_containment_error(record, root)
                if containment_error:
                    errors.append(containment_error)

    if part in COMPOSITE_PARTS:
        for name in ("H", "A", "B", "transition_band", "shadow", "harmonization"):
            if name not in layers:
                errors.append(f"composite Part requires independent {name} accounting")
        if root is not None:
            boundary_error = _fixed_boundary_error(record, root)
            if boundary_error:
                errors.append(boundary_error)

    visual_gates = record.get("visual_gates", {})
    if part in {7, 8}:
        for name in VISUAL_GATE_NAMES:
            if name not in visual_gates:
                errors.append(f"P{part} is missing visual gate {name}")
        if qualification_policy == P5_P7_P8_POLICY_V2:
            errors.extend(_p7_p8_naturalness_errors(record, full))
        elif "naturalness_assessment" in record:
            errors.append("P7/P8 naturalness_assessment requires qualification policy v2")
        elif full == "pass":
            failed = [name for name in VISUAL_GATE_NAMES if visual_gates.get(name, {}).get("status") != "pass"]
            if failed:
                errors.append("full sample cannot pass with failed visual gates: " + ", ".join(failed))

    if part == 9:
        upstream = record.get("upstream_components", [])
        if not upstream:
            errors.append("P9 requires admitted upstream components")
        nonportable = [item.get("component_id", "unknown") for item in upstream if item.get("portable_component_status") != "pass"]
        if nonportable:
            errors.append("P9 consumed non-portable upstream components: " + ", ".join(nonportable))

    if part == 6:
        if cell.get("producer_or_model_family") != P6_MODEL_ID:
            errors.append("P6 qualification candidate must remain FLUX.1-Fill-dev")
        if cell.get("operation_family") not in P6_OPERATIONS:
            errors.append("P6 operations must be qualified separately")
        if recipe.get("model_id") != P6_MODEL_ID:
            errors.append("P6 recipe model_id mismatch")
        if recipe.get("model_revision") != P6_REVISION:
            errors.append("P6 recipe revision mismatch")
        if recipe.get("pipeline") != P6_PIPELINE:
            errors.append("P6 recipe pipeline mismatch")
        recipe_version = str(recipe.get("recipe_version", ""))
        if recipe_version in {
            contract["recipe_version"] for contract in P6_R2_OPERATION_CONTRACTS.values()
        }:
            errors.extend(_p6_operation_errors(record, P6_R2_OPERATION_CONTRACTS))
        elif recipe_version in {
            contract["recipe_version"] for contract in P6_R3_OPERATION_CONTRACTS.values()
        }:
            errors.extend(_p6_operation_errors(record, P6_R3_OPERATION_CONTRACTS))

    vlm = record.get("vlm", {})
    if vlm.get("mode") != "shadow_only" or vlm.get("admission_authority") != "none":
        errors.append("VLM must remain shadow-only with no admission authority")
    if vlm.get("machine_pass_may_reduce_human_review") is not False:
        errors.append("VLM machine pass cannot reduce human review")

    attempt = record.get("attempt", {})
    if attempt.get("status") == "not_started_preflight_blocked" and attempt.get("output_assets"):
        errors.append("preflight-blocked attempt cannot claim model outputs")
    if root is not None:
        errors.extend(_asset_integrity_errors(record, root))
    return errors


def validate_probe_request(payload: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    families = {item.get("probe_family") for item in payload.get("probes", [])}
    missing = sorted(SHORTCUT_PROBE_FAMILIES - families)
    if missing:
        errors.append("missing mandatory shortcut probes: " + ", ".join(missing))
    if payload.get("quota_credit") != 0:
        errors.append("probe smoke must be quota-zero")
    if payload.get("thresholds_frozen") is not False:
        errors.append("shortcut thresholds must remain unfrozen during harness smoke")
    for probe in payload.get("probes", []):
        if probe.get("fit_scope") != "train_only":
            errors.append(f"{probe.get('probe_family')} must fit train-only")
        if probe.get("split_unit") != "connected_lineage_component":
            errors.append(f"{probe.get('probe_family')} must use connected-lineage splits")
    return errors


def initialize_run_root(root: Path, run_id: str) -> Path:
    root = root.resolve()
    if root.exists():
        raise FileExistsError(f"refusing existing qualification root: {root}")
    root.mkdir(parents=True)
    for relative in (
        "CONTROL",
        "assets",
        "attempts",
        "fixtures/expected_pass",
        "fixtures/expected_fail",
        "logs",
        "manifests",
        "preflight",
        "reports",
        "results",
        "tools",
    ):
        (root / relative).mkdir(parents=True, exist_ok=False)
    marker = {
        "schema_version": "fhv2_qualification_boundary_v1",
        "run_id": run_id,
        "quota_credit": 0,
        "sample_role": "qualification_only",
        "formal_admission": False,
        "pilot_outputs_promoted": False,
        "production_writeback_allowed": False,
        "created_at": utc_now(),
    }
    write_json(root / "CONTROL" / "QUALIFICATION_ONLY_DO_NOT_PROMOTE.json", marker)
    return root


def ensure_run_root(root: Path, run_id: str) -> Path:
    root = root.resolve()
    marker_path = root / "CONTROL" / "QUALIFICATION_ONLY_DO_NOT_PROMOTE.json"
    marker = json.loads(marker_path.read_text(encoding="utf-8"))
    expected = {
        "run_id": run_id,
        "quota_credit": 0,
        "sample_role": "qualification_only",
        "formal_admission": False,
        "pilot_outputs_promoted": False,
        "production_writeback_allowed": False,
    }
    mismatches = {key: (marker.get(key), value) for key, value in expected.items() if marker.get(key) != value}
    if mismatches:
        raise RuntimeError(f"qualification boundary mismatch: {mismatches}")
    return root


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    with os.fdopen(os.open(path, flags, 0o644), "w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")


def append_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(canonical_json(row) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
