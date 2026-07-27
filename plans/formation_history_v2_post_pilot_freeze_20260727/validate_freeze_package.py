#!/usr/bin/env python3
"""Validate the post-pilot freeze package without mutating project data."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent
CONTRACT_PATH = ROOT / "post_pilot_freeze_contract_v1.json"
DECISIONS_PATH = ROOT / "decision_register_v1.json"


class ContractError(ValueError):
    pass


def _load(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise ContractError(f"{path.name} must contain a JSON object")
    return value


def validate_package() -> list[str]:
    contract = _load(CONTRACT_PATH)
    decisions = _load(DECISIONS_PATH)
    errors: list[str] = []

    expected_parts = list(range(2, 10))
    if contract.get("scope", {}).get("parts") != expected_parts:
        errors.append("scope.parts must be exactly P2-P9")

    pools = contract.get("pool_policy", {})
    if pools.get("accepted_core", {}).get("quota_credit") != 1:
        errors.append("accepted core must have quota_credit=1")
    diagnostic = pools.get("diagnostic_non_quota", {})
    if diagnostic.get("quota_credit") != 0:
        errors.append("diagnostic pool must have quota_credit=0")
    if diagnostic.get("train_core_nine_way_head_by_default") is not False:
        errors.append("diagnostic data must not train the core head by default")

    layers = contract.get("layer_contract", {})
    expected_layers = {
        "M_causal",
        "E_declared",
        "S",
        "H",
        "A",
        "B",
        "transition_band",
        "shadow",
        "harmonization",
    }
    if set(layers) != expected_layers:
        errors.append("layer contract is incomplete")
    if layers.get("S", {}).get("forbidden_assignment") != "S := M_causal":
        errors.append("the S/M_causal non-equivalence is not frozen")
    if layers.get("B", {}).get("formula") != "Dilate(H, 1) - Erode(H, 1)":
        errors.append("B must be the fixed r=1 boundary derived from H")
    if "S" not in layers.get("shadow", {}).get("separate_from", []):
        errors.append("shadow must remain separate from S")
    if layers.get("E_declared", {}).get("time") != "frozen_before_edit":
        errors.append("P5 E_declared must be frozen before edit")

    matched = contract.get("matched_semantic_plan", {})
    if matched.get("parts") != [2, 7, 8, 9]:
        errors.append("matched semantic plan must cover P2/P7/P8/P9")
    if matched.get("exact_counterfactual_claim") is not False:
        errors.append("matched plans must not claim exact counterfactuals")

    gates = contract.get("part_specific_gates", {})
    expected_p78 = [
        "semantic_pairing",
        "geometric_placement_and_contact",
        "relighting_and_shadow",
        "harmonization_and_edge_integration",
    ]
    if gates.get("P7_P8", {}).get("independent_gates") != expected_p78:
        errors.append("P7/P8 must carry the four frozen independent gates")
    p5_containment = gates.get("P5", {}).get("effect_containment", {})
    if (
        p5_containment.get("tolerance_px") != 18
        or p5_containment.get("maximum_outside_effect_fraction") != 0.02
        or p5_containment.get("calibration_roots_per_cell") != 64
        or p5_containment.get("calibration_roots_must_be_independent") is not True
    ):
        errors.append("P5 declared-effect containment freeze changed")
    p78 = gates.get("P7_P8", {})
    if p78.get("hard_gates") != expected_p78[:2]:
        errors.append("P7/P8 semantic pairing and geometry/contact must remain hard gates")
    if p78.get("naturalness_dimensions") != expected_p78[2:]:
        errors.append("P7/P8 naturalness dimensions changed")
    if p78.get("core_tier_target") != {"N3": 0.7, "N2": 0.3}:
        errors.append("P7/P8 N3/N2 core target must remain 70/30")
    if p78.get("P7_P8_N2_counts_must_match_within_stratum") is not True:
        errors.append("P7/P8 N2 quota must match within semantic strata")
    if p78.get("N1_and_N0_may_fill_core_quota") is not False:
        errors.append("P7/P8 N1/N0 cannot fill core quota")

    p6 = gates.get("P6", {})
    if p6.get("class_status") != "valid_requires_new_recipe_qualification":
        errors.append("P6 class must remain valid")
    candidates = p6.get("next_qualification_candidates", [])
    if len(candidates) != 1 or candidates[0].get("model_id") != (
        "black-forest-labs/FLUX.1-Fill-dev"
    ):
        errors.append("P6 next qualification candidate must be FLUX.1 Fill dev")
    if candidates and candidates[0].get("selection_status") != (
        "frozen_for_fresh_qualification_not_production_admitted"
    ):
        errors.append("FLUX.1 Fill dev must not be marked production-admitted")
    expected_p6_recipes = {
        "attribute_modify": "p6-flux1-fill-attribute-color-constrained-r3",
        "entity_remove": "p6-flux1-fill-remove-background-only-r3",
        "entity_replace": "p6-flux1-fill-replace-inframe-r3",
        "entity_add": "p6-flux1-fill-add-contextual-r3",
    }
    if p6.get("operation_recipe_versions") != expected_p6_recipes:
        errors.append("P6 r3 operation-specific recipe versions changed")
    s_candidate = p6.get("S_candidate_policy", {})
    if (
        s_candidate.get("stored_candidate")
        != "raw_max_rgb_delta_ge_10_inside_M_no_morphology"
        or s_candidate.get("p60_delta_support_use")
        != "separate_high_confidence_diagnostic_only"
        or s_candidate.get("semantic_ground_truth") is not False
        or s_candidate.get("may_grant_full_sample_pass") is not False
    ):
        errors.append("P6 dual delta channels must remain non-admitting S evidence")
    recipes = p6.get("tested_recipe_statuses", [])
    if (
        len(recipes) != 3
        or any(
            item.get("status") != "rejected_for_production" for item in recipes[:2]
        )
        or recipes[2].get("status") != "run06_r2_not_production_admitted_r3_required"
    ):
        errors.append("tested P6 recipes must remain non-admitted")

    qualification = contract.get("qualification", {})
    if qualification.get("cell_key") != [
        "part",
        "producer_or_model_family",
        "operation_family",
        "recipe_version",
    ]:
        errors.append("qualification cell key changed")
    if qualification.get("smoke", {}).get("may_grant_production_admission") is not False:
        errors.append("smoke must not grant production admission")

    vlm = contract.get("vlm_policy", {})
    if vlm.get("admission_authority") != "none":
        errors.append("VLM must have no admission authority")
    if vlm.get("machine_pass_may_reduce_human_review") is not False:
        errors.append("VLM pass must not reduce review before calibration")

    lineage = contract.get("lineage_policy", {})
    if lineage.get("strict_no_cross_split_descendants") is not True:
        errors.append("strict connected-lineage split is missing")

    required_probes = {
        "caption_only_part_prediction",
        "semantic_embedding_part_prediction",
        "low_resolution_rgb_part_prediction",
    }
    actual_probes = set(contract.get("shortcut_audit", {}).get("mandatory_probes", []))
    if actual_probes != required_probes:
        errors.append("mandatory shortcut probes changed")

    decision_rows = decisions.get("decisions", [])
    ids = {row.get("decision_id") for row in decision_rows}
    expected_ids = {
        "DEC-VLM-REVIEW-001",
        "DEC-P6-ROSTER-001",
        "DEC-YIELD-001",
        "DEC-VLM-ENSEMBLE-001",
        "DEC-FULL-CONTEXT-001",
        "DEC-SHORTCUT-001",
    }
    if ids != expected_ids:
        errors.append("decision register IDs changed")
    if any(not str(row.get("status", "")).startswith("deferred_") for row in decision_rows):
        errors.append("an intentionally open decision was accidentally frozen")

    required_for_formal = set(
        contract.get("formal_production_gate", {}).get("requires_closed_decisions", [])
    )
    if not required_for_formal.issubset(ids):
        errors.append("formal gate references an unknown decision")
    if required_for_formal != {"DEC-P6-ROSTER-001", "DEC-YIELD-001"}:
        errors.append("optional safe-default decisions must not block formal production")
    release_decisions = set(
        contract.get("formal_release_gate", {}).get("requires_closed_decisions", [])
    )
    if release_decisions != {"DEC-SHORTCUT-001"}:
        errors.append("shortcut probe calibration must block release")
    if contract.get("formal_production_gate", {}).get("allowed_now") is not False:
        errors.append("formal production must remain blocked")

    if errors:
        raise ContractError("\n".join(errors))
    return [
        "freeze contract parsed",
        "decision register parsed",
        "scientific invariants closed",
        "formal production remains blocked",
    ]


if __name__ == "__main__":
    for message in validate_package():
        print(f"PASS: {message}")
