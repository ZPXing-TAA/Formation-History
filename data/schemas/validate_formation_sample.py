#!/usr/bin/env python3
"""Validate formation_sample_v1 JSON/JSONL records.

JSON Schema handles field-level constraints. This script adds graph,
cross-reference, class-policy, rights, QA, and replay invariants.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict, deque
from pathlib import Path
from typing import Any, Iterable

try:
    from jsonschema import Draft202012Validator, FormatChecker
except ImportError as exc:  # pragma: no cover - environment-specific failure
    raise SystemExit("jsonschema>=4 is required to run this validator") from exc


SCHEMA_PATHS = {
    "formation_sample_v1": Path(__file__).with_name("formation_sample_v1.schema.json"),
    "formation_sample_v2": Path(__file__).with_name("formation_sample_v2.schema.json"),
}
PROFILE_PATH = Path(__file__).with_name("detector_ready_profile_v1.schema.json")
DENSE_CONTRACT_PATH = Path(__file__).with_name("dense_label_contract_v2.json")
# Kept as an alias so existing callers importing SCHEMA_PATH keep working.
SCHEMA_PATH = SCHEMA_PATHS["formation_sample_v1"]

# fa_qwen_dense_v2 c_label_mode assignment. Parts 4 and 5 carry C=0 as a
# consequence of global resampling policy, not as a measured loss of camera
# evidence, and FA spec 14.2 requires the two be reported separately.
PROCESS_POLICY_C_LABELS = {"i2i_global", "i2i_global_local_semantic"}

# fh_holdout_v1 core_principle.mechanisms. Only the generator axis holds out
# units that were already inside a frozen collection quota.
QUOTA_BEARING_HOLDOUT_ROLES = {"held_out_generator"}
EXTERNAL_TRANCHE_HOLDOUT_ROLES = {
    "held_out_editor",
    "held_out_camera",
    "held_out_dataset",
    "held_out_postprocess",
    "held_out_operation",
}
HOLDOUT_ROLES = QUOTA_BEARING_HOLDOUT_ROLES | EXTERNAL_TRANCHE_HOLDOUT_ROLES
# Roles whose records are consumed by the detector, and therefore carry the
# full obligation set regardless of quota status. A held-out tranche is
# compared against matched records to produce transfer_gap, so an unpinned
# resample kernel there corrupts the number the holdout exists to measure.
DETECTOR_FACING_ROLES = {"training", "validation", "test"} | HOLDOUT_ROLES


def _load_dense_contract() -> dict[str, dict[str, Any]]:
    """Index the fa_qwen_dense_v2 truth table by history_label.

    The assertions are driven from the contract rather than copied into this
    module, so a contract edit cannot silently diverge from the validator.
    """

    if not DENSE_CONTRACT_PATH.exists():  # pragma: no cover
        return {}
    contract = json.loads(DENSE_CONTRACT_PATH.read_text(encoding="utf-8"))
    return {
        entry["history_label"]: entry for entry in contract["truth_table"]["classes"]
    }


DENSE_TRUTH_TABLE = _load_dense_contract()

COMPOSITION_LABELS = {
    "real_splice",
    "real_background_ai_insert",
    "ai_background_real_insert",
    "multi_source_composite",
}
AI_EVENT_TYPES = {"local_ai_edit", "global_ai_regeneration"}


def _load_records(path: Path) -> list[dict[str, Any]]:
    text = path.read_text(encoding="utf-8")
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        records: list[dict[str, Any]] = []
        for line_number, line in enumerate(text.splitlines(), start=1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"invalid JSONL at line {line_number}: {exc}") from exc
            if not isinstance(record, dict):
                raise ValueError(f"JSONL line {line_number} is not an object")
            records.append(record)
        return records
    if isinstance(value, dict):
        return [value]
    if isinstance(value, list) and all(isinstance(item, dict) for item in value):
        return value
    raise ValueError("input must be a JSON object, an array of objects, or JSONL")


def _duplicates(values: Iterable[str]) -> set[str]:
    seen: set[str] = set()
    duplicates: set[str] = set()
    for value in values:
        if value in seen:
            duplicates.add(value)
        seen.add(value)
    return duplicates


def _has_cycle(graph: dict[str, set[str]], node_ids: set[str]) -> bool:
    indegree = {node_id: 0 for node_id in node_ids}
    for source, targets in graph.items():
        indegree.setdefault(source, 0)
        for target in targets:
            indegree[target] = indegree.get(target, 0) + 1
    queue = deque(node_id for node_id, degree in indegree.items() if degree == 0)
    visited = 0
    while queue:
        node_id = queue.popleft()
        visited += 1
        for target in graph.get(node_id, set()):
            indegree[target] -= 1
            if indegree[target] == 0:
                queue.append(target)
    return visited != len(indegree)


def _class_policy_errors(record: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    formation = record["formation"]
    label = formation["history_label"]
    nodes = formation["nodes"]
    events = formation["events"]
    source_nodes = [node for node in nodes if node["node_role"] == "source"]
    source_types = [node["source_type"] for node in source_nodes]
    event_types = {event["event_type"] for event in events}
    scoped_events = {(event["event_type"], event["scope"]) for event in events}
    s_status = record["dense_labels"]["model_targets"]["S"]["status"]

    if label == "real":
        if source_types.count("camera") != 1:
            errors.append("real requires exactly one camera source node")
        if event_types.intersection(AI_EVENT_TYPES | {"splicing_or_compositing"}):
            errors.append("real cannot contain tracked AI or composition events")
    elif label == "real_splice":
        if source_types.count("camera") < 2:
            errors.append("real_splice requires at least two camera source nodes")
        if "splicing_or_compositing" not in event_types:
            errors.append("real_splice requires splicing_or_compositing")
    elif label == "text_to_image":
        generation_events = [
            item
            for item in formation["initial_digital_events"]
            if item["event_type"] == "model_to_digital_ai_generation"
        ]
        if not generation_events:
            errors.append("text_to_image requires model_to_digital_ai_generation")
        else:
            generation_event = generation_events[0]
            source_node = next(
                (
                    node
                    for node in nodes
                    if node["node_id"] == generation_event["source_node_id"]
                ),
                None,
            )
            if not source_node or source_node["source_type"] != "generator":
                errors.append("text_to_image initial event must reference a generator node")
            if not generation_event.get("model_registry_ref"):
                errors.append("text_to_image requires an initial-event model_registry_ref")
            if not generation_event.get("prompt"):
                errors.append("text_to_image requires the effective text prompt")
            if generation_event.get("seed") is None:
                errors.append("text_to_image requires a recorded seed")
        if s_status != "undefined":
            errors.append("text_to_image requires S.status=undefined")
    elif label == "i2i_global":
        if ("global_ai_regeneration", "global") not in scoped_events:
            errors.append("i2i_global requires a global global_ai_regeneration event")
        if s_status != "observed":
            errors.append("i2i_global requires an observed all-zero S target")
    elif label == "i2i_global_local_semantic":
        if ("global_ai_regeneration", "global") not in scoped_events:
            errors.append(
                "i2i_global_local_semantic requires a global global_ai_regeneration event"
            )
        if s_status != "observed":
            errors.append("i2i_global_local_semantic requires an observed semantic ROI")
        assignment_unit = record["split"]["assignment_unit"]
        paired_group_id = record["split"].get("paired_group_id")
        paired_controls = record["qa"]["shortcut_controls"].get(
            "paired_control_sample_ids", []
        )
        pair_check = next(
            (
                check
                for check in record["qa"]["structural_checks"]
                if check["check_id"] == "part4_part5_pair_match"
            ),
            None,
        )
        if assignment_unit == "controlled_pair":
            if not paired_group_id:
                errors.append("paired-core Part 5 requires split.paired_group_id")
            if len(paired_controls) != 1:
                errors.append(
                    "paired-core Part 5 requires exactly one Part 4 "
                    "paired_control_sample_id"
                )
            if not pair_check or pair_check["status"] != "pass":
                errors.append(
                    "paired-core Part 5 requires part4_part5_pair_match=pass"
                )
        elif assignment_unit == "root_lineage":
            if paired_group_id:
                errors.append("broad-pool Part 5 must omit split.paired_group_id")
            if paired_controls:
                errors.append(
                    "broad-pool Part 5 must omit paired_control_sample_ids"
                )
            if not pair_check or pair_check["status"] != "not_applicable":
                errors.append(
                    "broad-pool Part 5 requires part4_part5_pair_match=not_applicable"
                )
        else:
            errors.append(
                "i2i_global_local_semantic assignment_unit must be "
                "controlled_pair or root_lineage"
            )
    elif label == "inpaint_pixel_local":
        if ("local_ai_edit", "local") not in scoped_events:
            errors.append("inpaint_pixel_local requires a local local_ai_edit event")
        if s_status != "observed":
            errors.append("inpaint_pixel_local requires an observed semantic ROI")
        checks = record["qa"]["structural_checks"]
        identity_check = next(
            (
                check
                for check in checks
                if check["check_id"] == "outside_mask_pixel_identity_pre_postprocess"
            ),
            None,
        )
        if not identity_check or identity_check["status"] != "pass":
            errors.append(
                "inpaint_pixel_local requires a passing "
                "outside_mask_pixel_identity_pre_postprocess check"
            )
    elif label == "real_background_ai_insert":
        if not {"camera", "generator"}.issubset(source_types):
            errors.append("real_background_ai_insert requires camera and generator sources")
        if "splicing_or_compositing" not in event_types:
            errors.append("real_background_ai_insert requires splicing_or_compositing")
        if not record["split"].get("paired_group_id"):
            errors.append("real_background_ai_insert requires split.paired_group_id")
    elif label == "ai_background_real_insert":
        if not {"camera", "generator"}.issubset(source_types):
            errors.append("ai_background_real_insert requires camera and generator sources")
        if "splicing_or_compositing" not in event_types:
            errors.append("ai_background_real_insert requires splicing_or_compositing")
        if not record["split"].get("paired_group_id"):
            errors.append("ai_background_real_insert requires split.paired_group_id")
    elif label == "multi_source_composite":
        if not 3 <= len(source_nodes) <= 5:
            errors.append("multi_source_composite requires 3-5 source nodes")
        if "splicing_or_compositing" not in event_types:
            errors.append("multi_source_composite requires splicing_or_compositing")

    return errors


# Facts only production can supply. Shared by the validator and the migrator so
# that "what is missing" has exactly one definition.
CONTRACT_REQUIRED_FIELDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("canonicalization.production_canvas", ("canonicalization", "production_canvas")),
    (
        "canonicalization.resample_implementation_pin",
        ("canonicalization", "resample_implementation_pin"),
    ),
    ("canonicalization.scale_factor", ("canonicalization", "scale_factor")),
    ("canonicalization.scale_factor_bucket", ("canonicalization", "scale_factor_bucket")),
    ("canonicalization.codec_generations", ("canonicalization", "codec_generations")),
    (
        "dense_labels.model_targets.C.c_label_mode",
        ("dense_labels", "model_targets", "C", "c_label_mode"),
    ),
    (
        "dense_labels.model_targets.S.s_evidence_mode",
        ("dense_labels", "model_targets", "S", "s_evidence_mode"),
    ),
    (
        "dense_labels.provenance_maps.transition_band",
        ("dense_labels", "provenance_maps", "transition_band"),
    ),
)


def _get_path(record: dict[str, Any], path: tuple[str, ...]) -> Any:
    node: Any = record
    for key in path:
        if not isinstance(node, dict) or key not in node:
            return None
        node = node[key]
    return node


def contract_gaps(record: dict[str, Any]) -> list[str]:
    """Recompute which contract facts are absent, for v1 and v2 alike.

    Always derived from the record, never read back from contract_gaps, so a
    record cannot report itself complete by carrying a stale list. This is the
    single definition of "missing" shared with migrate_v1_to_v2.py.
    """

    gaps = [
        name for name, path in CONTRACT_REQUIRED_FIELDS if _get_path(record, path) is None
    ]

    dense = record.get("dense_labels") or {}
    label = (record.get("formation") or {}).get("history_label")
    if label in PROCESS_POLICY_C_LABELS and not dense.get(
        "tile_resampling_stats_asset_id"
    ):
        gaps.append("dense_labels.tile_resampling_stats_asset_id")

    if label == "i2i_global_local_semantic":
        if not dense.get("production_annotations"):
            gaps.append("dense_labels.production_annotations")
        if not dense.get("annotation_containment"):
            gaps.append("dense_labels.annotation_containment")

    band = _get_path(record, ("dense_labels", "provenance_maps", "transition_band"))
    if isinstance(band, dict) and band.get("status") == "unknown":
        # Present but unresolved. B no longer carries the real transition
        # support, so an unknown band is a missing fact rather than a recorded
        # absence.
        gaps.append("dense_labels.provenance_maps.transition_band.status")

    if dense.get("policy_version") not in (None, "fa_qwen_dense_v2"):
        gaps.append("dense_labels.policy_version")

    canon = record.get("canonicalization") or {}
    if canon.get("interpolation") not in (None, "lanczos"):
        gaps.append("canonicalization.interpolation")

    return sorted(gaps)


def _truth_table_errors(record: dict[str, Any], *, detector_facing: bool) -> list[str]:
    """Assert the four map statuses and modes against fa_qwen_dense_v2.

    The contract listed truth_table_assertion as a validation requirement from
    the start. Checking only Part 4's s_evidence_mode left the annotated
    classes free to claim a deterministic construction they never performed.
    """

    label = record["formation"]["history_label"]
    expected = DENSE_TRUTH_TABLE.get(label)
    if expected is None:
        return [f"no fa_qwen_dense_v2 truth-table entry for history_label={label}"]

    errors: list[str] = []
    targets = record["dense_labels"]["model_targets"]

    for target in ("S", "G", "C", "B"):
        want = expected[target].get("status")
        got = targets[target]["status"]
        if want and got != want:
            errors.append(
                f"{label}: {target}.status={got} contradicts fa_qwen_dense_v2 "
                f"truth table, which requires {want}"
            )

    want_c_mode = expected["C"].get("c_label_mode")
    got_c_mode = targets["C"].get("c_label_mode")
    if want_c_mode and got_c_mode is not None and got_c_mode != want_c_mode:
        errors.append(
            f"{label}: c_label_mode={got_c_mode} contradicts fa_qwen_dense_v2 "
            f"truth table, which assigns {want_c_mode}"
        )

    want_s_mode = expected["S"].get("s_evidence_mode")
    got_s_mode = targets["S"].get("s_evidence_mode")
    if want_s_mode and got_s_mode is not None and got_s_mode != want_s_mode:
        errors.append(
            f"{label}: s_evidence_mode={got_s_mode} contradicts fa_qwen_dense_v2 "
            f"truth table, which assigns {want_s_mode}"
        )

    band_rule = expected.get("transition_band")
    band = (record["dense_labels"].get("provenance_maps") or {}).get("transition_band")
    if band_rule and isinstance(band, dict):
        status = band.get("status")
        allowed = band_rule.get("allowed_status", [])
        forbidden = band_rule.get("forbidden_status", [])
        if status in forbidden and detector_facing:
            errors.append(
                f"{label}: transition_band.status={status} is not permitted on a "
                "detector-ready record; B no longer carries the real transition "
                "support, so an unrecorded band is information loss"
            )
        elif allowed and status not in allowed and status not in forbidden:
            errors.append(
                f"{label}: transition_band.status={status} is not in the "
                f"fa_qwen_dense_v2 allowed set {allowed}"
            )

    return errors


def _v2_policy_errors(record: dict[str, Any]) -> list[str]:
    """Checks that only apply once the v2 envelope fields are available.

    These encode the parts of fa_qwen_dense_v2 and fh_holdout_v1 that JSON
    Schema cannot express: cross-field agreement between the class label, the
    C label mode, the holdout mechanism and the quota credit.
    """

    if record.get("schema_version") != "formation_sample_v2":
        return []

    errors: list[str] = []
    label = record["formation"]["history_label"]
    dense = record["dense_labels"]
    targets = dense["model_targets"]
    role = record["sample_role"]
    split_name = record["split"]["name"]
    quota_credit = record.get("quota_credit")
    mechanism = record.get("holdout_mechanism")
    detector_facing = role in DETECTOR_FACING_ROLES

    errors.extend(_truth_table_errors(record, detector_facing=detector_facing))

    # g_resampling_gate_v1 is the observation basis for G and C on the two
    # globally regenerated classes. Gated on the consuming role, not on quota:
    # a held-out editor record is Part 4/5 by construction and needs the same
    # basis, or its transfer_gap is measured against a different quantity.
    if label in PROCESS_POLICY_C_LABELS and detector_facing:
        if not dense.get("tile_resampling_stats_asset_id"):
            errors.append(
                f"{label} with sample_role={role} requires "
                "tile_resampling_stats_asset_id; without it G=1 and C=0 are "
                "assertions rather than observations"
            )

    # Completeness and quota are independent facts. Conflating them is what let
    # a stripped record pass by declaring quota_credit=0.
    contract_status = record.get("contract_status")
    if detector_facing and contract_status == "evidence_incomplete":
        errors.append(
            f"sample_role={role} is detector-facing and requires "
            "contract_status=evidence_complete; an incomplete record must stay "
            "at sample_role=collection until its gaps are filled"
        )
    declared_gaps = record.get("contract_gaps") or []
    if contract_status == "evidence_complete" and declared_gaps:
        errors.append(
            f"contract_status=evidence_complete contradicts contract_gaps="
            f"{sorted(declared_gaps)}"
        )
    if contract_status == "evidence_incomplete" and not declared_gaps:
        errors.append(
            "contract_status=evidence_incomplete requires contract_gaps to name "
            "the missing fields, otherwise the record cannot be re-audited"
        )
    actual_gaps = contract_gaps(record)
    if contract_status == "evidence_complete" and actual_gaps:
        errors.append(
            f"contract_status=evidence_complete but these fields are absent: "
            f"{actual_gaps}"
        )
    if declared_gaps and sorted(declared_gaps) != actual_gaps:
        errors.append(
            f"contract_gaps is stale: declared {sorted(declared_gaps)}, "
            f"recomputed {actual_gaps}"
        )

    # fh_holdout_v1: the mechanism determines the quota credit, and the two
    # must never disagree. This is the contradiction the policy rewrite fixed.
    if role in EXTERNAL_TRANCHE_HOLDOUT_ROLES:
        if quota_credit != 0:
            errors.append(
                f"sample_role={role} is an external eval-only tranche and "
                f"requires quota_credit=0, got {quota_credit}"
            )
        if mechanism not in (None, "external_eval_only_tranche"):
            errors.append(
                f"sample_role={role} requires "
                f"holdout_mechanism=external_eval_only_tranche, got {mechanism}"
            )
    if role in QUOTA_BEARING_HOLDOUT_ROLES:
        if quota_credit != 1:
            errors.append(
                f"sample_role={role} is held out by split assignment inside a "
                f"frozen quota and keeps quota_credit=1, got {quota_credit}"
            )
        if mechanism not in (None, "split_assignment_inside_frozen_quota"):
            errors.append(
                f"sample_role={role} requires holdout_mechanism="
                f"split_assignment_inside_frozen_quota, got {mechanism}"
            )
    if role in HOLDOUT_ROLES and split_name in {"train", "validation"}:
        errors.append(f"sample_role={role} must never appear in split {split_name}")
    if mechanism == "attribute_level_stratification":
        errors.append(
            "attribute_level_stratification reallocates no image and must not "
            "appear as a record-level holdout_mechanism"
        )
    if mechanism is not None and role not in HOLDOUT_ROLES:
        errors.append(
            f"holdout_mechanism is set but sample_role={role} is not a "
            "held_out_* role"
        )

    # These two are enforced structurally by the profile for detector-facing
    # roles. Repeat them here so a manifest checked with --envelope-only still
    # reports the substantive defect rather than passing silently.
    if detector_facing:
        if canon_interp := record["canonicalization"].get("interpolation"):
            if canon_interp != "lanczos":
                errors.append(
                    f"sample_role={role} requires the pinned lanczos resample, "
                    f"got {canon_interp}; an unpinned kernel is the strongest "
                    "single shortcut available to the forensic branch"
                )
        if dense.get("policy_version") != "fa_qwen_dense_v2":
            errors.append(
                f"sample_role={role} requires dense policy_version="
                f"fa_qwen_dense_v2, got {dense.get('policy_version')}"
            )

    # fh_geometry_encoding_v1: scale factor and its bucket must agree, or the
    # shortcut audit cannot stratify on the bucket.
    canon = record["canonicalization"]
    factor = canon.get("scale_factor")
    bucket = canon.get("scale_factor_bucket")
    if factor is not None and bucket is not None:
        low, high = (float(part) for part in bucket.split("-"))
        if not low <= factor < high:
            errors.append(
                f"scale_factor={factor} falls outside scale_factor_bucket={bucket}"
            )

    return errors


def semantic_errors(record: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    formation = record["formation"]
    nodes = formation["nodes"]
    events = formation["events"]
    initial_events = formation["initial_digital_events"]
    dense = record["dense_labels"]
    node_ids = {node["node_id"] for node in nodes}
    event_ids = {event["event_id"] for event in events}
    initial_event_ids = {event["event_id"] for event in initial_events}
    all_event_ids = event_ids | initial_event_ids
    mask_assets = dense["mask_assets"]
    mask_ids = {mask["mask_id"] for mask in mask_assets}
    rights_ids = {item["rights_record_id"] for item in record["rights"]["records"]}

    is_pending_split = record["split"]["name"] == "pending_split"
    is_collection = record["sample_role"] == "collection"
    if is_pending_split != is_collection:
        errors.append(
            "sample_role=collection and split.name=pending_split must be used together"
        )

    for label, values in (
        ("node_id", [node["node_id"] for node in nodes]),
        ("event_id", [event["event_id"] for event in events]),
        ("initial_event_id", [event["event_id"] for event in initial_events]),
        ("mask_id", [mask["mask_id"] for mask in mask_assets]),
        (
            "rights_record_id",
            [item["rights_record_id"] for item in record["rights"]["records"]],
        ),
    ):
        duplicates = _duplicates(values)
        if duplicates:
            errors.append(f"duplicate {label}: {sorted(duplicates)}")
    overlapping_event_ids = event_ids.intersection(initial_event_ids)
    if overlapping_event_ids:
        errors.append(f"event IDs reused across initial and chain events: {sorted(overlapping_event_ids)}")

    observed_node_id = formation["observed_node_id"]
    if observed_node_id not in node_ids:
        errors.append(f"observed_node_id does not exist: {observed_node_id}")
    else:
        observed_node = next(node for node in nodes if node["node_id"] == observed_node_id)
        node_asset = observed_node.get("asset")
        if not node_asset:
            errors.append("observed node must contain an asset")
        else:
            for key in ("sha256", "decoded_pixel_sha256", "width", "height"):
                if node_asset[key] != record["observed_asset"][key]:
                    errors.append(f"observed node asset {key} differs from observed_asset")

    graph: dict[str, set[str]] = defaultdict(set)
    for node in nodes:
        for parent_id in node["lineage_parent_ids"]:
            if parent_id not in node_ids:
                errors.append(f"node {node['node_id']} references unknown parent {parent_id}")
            else:
                graph[parent_id].add(node["node_id"])
        rights_id = node.get("rights_record_id")
        if rights_id and rights_id not in rights_ids:
            errors.append(f"node {node['node_id']} references unknown rights record {rights_id}")
    for event in events:
        for node_id in event["input_node_ids"] + event["output_node_ids"]:
            if node_id not in node_ids:
                errors.append(f"event {event['event_id']} references unknown node {node_id}")
        for source in event["input_node_ids"]:
            for target in event["output_node_ids"]:
                graph[source].add(target)
        for mask_id in event["region_mask_ids"]:
            if mask_id not in mask_ids:
                errors.append(f"event {event['event_id']} references unknown mask {mask_id}")

    producers: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for event in events:
        for output_node_id in event["output_node_ids"]:
            producers[output_node_id].append(event)
    for node_id, producing_events in producers.items():
        if len(producing_events) > 1:
            errors.append(f"node {node_id} is produced by more than one event")
    for event in events:
        for input_node_id in event["input_node_ids"]:
            for producer in producers.get(input_node_id, []):
                if producer["order"] >= event["order"]:
                    errors.append(
                        f"event {event['event_id']} does not follow producer "
                        f"{producer['event_id']} in topological order"
                    )
    if _has_cycle(graph, node_ids):
        errors.append("formation graph contains a cycle")

    def reaches_observed(start: str) -> bool:
        pending = [start]
        visited: set[str] = set()
        while pending:
            current = pending.pop()
            if current == observed_node_id:
                return True
            if current in visited:
                continue
            visited.add(current)
            pending.extend(graph.get(current, set()))
        return False

    initial_node_ids = {item["source_node_id"] for item in initial_events}
    for node in nodes:
        if node["node_role"] == "source" and node["node_id"] not in initial_node_ids:
            errors.append(f"source node {node['node_id']} has no initial digital event")
        if node["node_role"] == "source" and not reaches_observed(node["node_id"]):
            errors.append(f"source node {node['node_id']} does not reach the observed node")
        if record["label_status"] == "controlled_complete" and node.get("asset"):
            if not node.get("rights_record_id"):
                errors.append(f"asset node {node['node_id']} has no rights_record_id")

    for initial in initial_events:
        if initial["source_node_id"] not in node_ids:
            errors.append(
                f"initial digital event references unknown node {initial['source_node_id']}"
            )
    last = formation["last_acquisition_event"]
    if last["event_type"] != "none":
        last_event_id = last.get("event_id")
        if not last_event_id or last_event_id not in event_ids:
            errors.append("non-none last_acquisition_event requires a valid event_id")
        else:
            event_type = next(
                event["event_type"] for event in events if event["event_id"] == last_event_id
            )
            expected_types = {
                "physical_to_digital_camera_capture": "physical_to_digital_camera_recapture",
                "physical_to_digital_scanner_capture": "physical_to_digital_scanner_recapture",
                "digital_to_digital_screenshot_capture": "digital_to_digital_screenshot_capture",
            }
            if expected_types.get(last["event_type"]) != event_type:
                errors.append("last_acquisition_event type does not match its chain event")

    all_entries = list(dense["model_targets"].items()) + list(
        dense["provenance_maps"].items()
    )
    for name, entry in all_entries:
        mask_id = entry.get("mask_asset_id")
        observation_id = entry.get("observation_mask_asset_id")
        if entry["status"] == "observed":
            if mask_id not in mask_ids:
                errors.append(f"observed map {name} references unknown mask {mask_id}")
        elif mask_id is not None:
            errors.append(f"non-observed map {name} must not have mask_asset_id")
        if observation_id is not None and observation_id not in mask_ids:
            errors.append(f"map {name} references unknown observation mask {observation_id}")
        for event_id in entry["source_event_ids"]:
            if event_id not in all_event_ids:
                errors.append(f"map {name} references unknown source event {event_id}")

    for mask in mask_assets:
        if mask["width"] != dense["width"] or mask["height"] != dense["height"]:
            errors.append(f"mask {mask['mask_id']} dimensions differ from dense label canvas")
        if mask["coordinate_space"] != dense["coordinate_space"]:
            errors.append(f"mask {mask['mask_id']} uses a different coordinate space")
        for source_mask_id in mask.get("source_mask_ids", []):
            if source_mask_id not in mask_ids:
                errors.append(
                    f"mask {mask['mask_id']} references unknown source mask {source_mask_id}"
                )
        for source_node_id in mask.get("source_node_value_map", {}).values():
            if source_node_id not in node_ids:
                errors.append(
                    f"mask {mask['mask_id']} maps a value to unknown node {source_node_id}"
                )

    annotations = dense.get("production_annotations") or []
    annotation_ids = {
        item.get("annotation_id") for item in annotations if item.get("annotation_id")
    }
    duplicate_annotation_ids = _duplicates(
        item["annotation_id"] for item in annotations if item.get("annotation_id")
    )
    if duplicate_annotation_ids:
        errors.append(
            f"duplicate production annotation ids: {sorted(duplicate_annotation_ids)}"
        )
    for mask in mask_assets:
        for annotation_id in mask.get("source_annotation_ids", []):
            if annotation_id not in annotation_ids:
                errors.append(
                    f"mask {mask['mask_id']} references unknown production "
                    f"annotation {annotation_id}"
                )

    containment = dense.get("annotation_containment")
    detector_facing = record.get("sample_role") in DETECTOR_FACING_ROLES
    if formation["history_label"] == "i2i_global_local_semantic" and detector_facing:
        by_kind = defaultdict(list)
        for annotation in annotations:
            by_kind[annotation.get("annotation_kind")].append(annotation)
        if not by_kind["operation_envelope"]:
            errors.append("Part 5 detector-facing record requires a 1024 operation envelope")
        if not by_kind["semantic_support"]:
            errors.append("Part 5 detector-facing record requires a 1024 semantic support")
        if not isinstance(containment, dict):
            errors.append("Part 5 detector-facing record requires annotation_containment")

    if isinstance(containment, dict):
        annotation_by_id = {
            item["annotation_id"]: item
            for item in annotations
            if item.get("annotation_id")
        }
        envelope_id = containment.get("operation_envelope_annotation_id")
        semantic_id = containment.get("semantic_support_annotation_id")
        envelope = annotation_by_id.get(envelope_id)
        semantic = annotation_by_id.get(semantic_id)
        if not envelope or envelope.get("annotation_kind") != "operation_envelope":
            errors.append(
                "annotation_containment.operation_envelope_annotation_id must "
                "reference an operation_envelope"
            )
        if not semantic or semantic.get("annotation_kind") != "semantic_support":
            errors.append(
                "annotation_containment.semantic_support_annotation_id must "
                "reference a semantic_support"
            )
        elif semantic.get("derived_mask_asset_id") != dense["model_targets"]["S"].get(
            "mask_asset_id"
        ):
            errors.append(
                "the 1024 semantic support must derive the detector-space S target"
            )
        else:
            s_mask_id = dense["model_targets"]["S"].get("mask_asset_id")
            s_mask = next(
                (item for item in mask_assets if item.get("mask_id") == s_mask_id),
                None,
            )
            if not s_mask or semantic_id not in s_mask.get("source_annotation_ids", []):
                errors.append(
                    "the detector-space S target must back-reference its 1024 "
                    "semantic support in source_annotation_ids"
                )

        check_id = containment.get("check_id")
        check = next(
            (
                item
                for item in record["qa"]["structural_checks"]
                if item.get("check_id") == check_id
            ),
            None,
        )
        if not check or check.get("status") != "pass" or check.get("threshold") != 18:
            errors.append(
                "annotation containment requires a passing structural check with "
                "threshold=18 in canonical_1024_pixels"
            )

    if dense["coordinate_space"] == "canonical_896_pixels":
        if (dense["width"], dense["height"]) != (896, 896):
            errors.append("canonical_896_pixels requires width=height=896")
    elif dense["coordinate_space"] == "canonical_1024_pixels":
        # Added by v2 for fh_geometry_encoding_v1: masks are authored on the
        # 1024 production canvas, so this space is not the observed image and
        # must not be checked against observed_asset dimensions.
        if (dense["width"], dense["height"]) != (1024, 1024):
            errors.append("canonical_1024_pixels requires width=height=1024")
    elif (dense["width"], dense["height"]) != (
        record["observed_asset"]["width"],
        record["observed_asset"]["height"],
    ):
        errors.append("observed-image dense canvas must match observed_asset dimensions")

    if record["label_status"] == "controlled_complete":
        for name in ("G", "C", "B"):
            if dense["model_targets"][name]["status"] != "observed":
                errors.append(f"controlled_complete requires observed model target {name}")
        if record["qa"]["status"] != "accepted":
            errors.append("controlled_complete requires qa.status=accepted")
        if record["qa"]["content_safety"]["status"] != "accepted":
            errors.append("controlled_complete requires accepted content-safety review")

    checks = record["qa"]["structural_checks"] + record["qa"]["visual_checks"]
    if record["qa"]["status"] == "accepted":
        blocked = [check["check_id"] for check in checks if check["status"] in {"fail", "pending"}]
        if blocked:
            errors.append(f"accepted QA contains failed or pending checks: {blocked}")

    if formation["history_label"] in COMPOSITION_LABELS:
        replay = record["qa"]["replay"]
        if not replay["required"] or replay["status"] != "exact_match":
            errors.append("composition classes require exact deterministic replay")

    rights = record["rights"]
    if rights["release_status"] == "public_redistribution_allowed":
        for item in rights["records"]:
            if item["review_status"] != "verified":
                errors.append("public release requires every rights record to be verified")
            for permission in (
                "permitted_for_training",
                "permitted_for_derivatives",
                "permitted_for_public_redistribution",
            ):
                if not item[permission]:
                    errors.append(f"public release requires {permission}=true")

    release_tier = record["dataset"]["release_tier"]
    if release_tier == "public_controlled_core" and rights["release_status"] != "public_redistribution_allowed":
        errors.append("public_controlled_core requires public redistribution rights")

    postprocess_chain = record["postprocess_chain"]
    for step in postprocess_chain:
        matching = [event for event in events if event["event_id"] == step["event_id"]]
        if not matching:
            errors.append(f"postprocess step references unknown event {step['event_id']}")
        elif matching[0]["event_type"] != step["event_type"]:
            errors.append(f"postprocess step {step['event_id']} has a mismatched event type")
    ordered_steps = sorted(postprocess_chain, key=lambda step: step["order"])
    for previous, current in zip(ordered_steps, ordered_steps[1:]):
        if previous["output_sha256"] != current["input_sha256"]:
            errors.append("postprocess hash chain is discontinuous")
    if ordered_steps and ordered_steps[-1]["output_sha256"] != record["observed_asset"]["sha256"]:
        errors.append("final postprocess output hash differs from observed_asset")

    if not record["qa"]["shortcut_controls"]["detector_path_label_free"]:
        errors.append("detector-facing path must be declared label-free")

    errors.extend(_class_policy_errors(record))
    errors.extend(_v2_policy_errors(record))
    return errors


def dataset_errors(records: list[dict[str, Any]]) -> list[str]:
    """Check leakage and identity invariants spanning multiple records."""

    errors: list[str] = []
    sample_ids = [record["sample_id"] for record in records]
    duplicate_samples = _duplicates(sample_ids)
    if duplicate_samples:
        errors.append(f"duplicate sample_id values: {sorted(duplicate_samples)}")

    split_scopes: dict[tuple[str, str], set[str]] = defaultdict(set)
    source_hash_splits: dict[str, set[str]] = defaultdict(set)
    for record in records:
        split_name = record["split"]["name"]
        for field in ("lineage_group_id", "semantic_group_id", "paired_group_id"):
            value = record["split"].get(field)
            if value:
                split_scopes[(field, value)].add(split_name)
        for node in record["formation"]["nodes"]:
            if node["node_role"] == "source" and node.get("asset"):
                source_hash_splits[node["asset"]["sha256"]].add(split_name)

    for (field, value), splits in split_scopes.items():
        if len(splits) > 1:
            errors.append(f"{field} {value} crosses splits: {sorted(splits)}")
    for asset_hash, splits in source_hash_splits.items():
        if len(splits) > 1:
            errors.append(f"source asset {asset_hash} crosses splits: {sorted(splits)}")
    return errors


def _build_validators() -> tuple[dict[str, Any], Any]:
    """Load one validator per envelope version, plus the strict profile.

    The profile refers to the v2 envelope by $id, so both documents are put in
    a registry rather than resolved over the network.
    """

    schemas = {
        version: json.loads(path.read_text(encoding="utf-8"))
        for version, path in SCHEMA_PATHS.items()
        if path.exists()
    }
    envelope_validators = {
        version: Draft202012Validator(schema, format_checker=FormatChecker())
        for version, schema in schemas.items()
    }

    profile_validator = None
    if PROFILE_PATH.exists() and "formation_sample_v2" in schemas:
        profile = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
        try:
            from referencing import Registry, Resource

            registry = Registry().with_resources(
                [
                    (schema["$id"], Resource.from_contents(schema))
                    for schema in schemas.values()
                    if "$id" in schema
                ]
            )
            profile_validator = Draft202012Validator(
                profile, format_checker=FormatChecker(), registry=registry
            )
        except ImportError as exc:  # pragma: no cover - jsonschema>=4.18 ships this
            raise SystemExit(
                "referencing>=0.30 is required to resolve the strict profile "
                "against the v2 envelope; it ships with jsonschema>=4.18"
            ) from exc
    return envelope_validators, profile_validator


def validate(path: Path, *, strict_profile: bool = True) -> int:
    envelope_validators, profile_validator = _build_validators()
    try:
        records = _load_records(path)
    except (OSError, ValueError) as exc:
        print(f"{path}: {exc}", file=sys.stderr)
        return 1

    failures = 0
    structurally_valid_records: list[dict[str, Any]] = []
    for index, record in enumerate(records, start=1):
        sample_id = record.get("sample_id", f"record-{index}")
        version = record.get("schema_version")
        validator = envelope_validators.get(version)
        if validator is None:
            failures += 1
            print(f"FAIL {sample_id}")
            print(
                f"  - schema schema_version: unknown or unsupported value "
                f"{version!r}; expected one of {sorted(envelope_validators)}"
            )
            continue

        schema_errors = sorted(validator.iter_errors(record), key=lambda item: list(item.path))
        messages = [
            f"schema {'.'.join(str(part) for part in error.path) or '<root>'}: {error.message}"
            for error in schema_errors
        ]
        # The strict profile applies to every v2 record. Which obligations fire
        # is decided inside the profile by sample_role, never by a field the
        # record can understate to exempt itself.
        if (
            not schema_errors
            and strict_profile
            and profile_validator is not None
            and version == "formation_sample_v2"
        ):
            profile_errors = sorted(
                profile_validator.iter_errors(record), key=lambda item: list(item.path)
            )
            messages.extend(
                f"profile {'.'.join(str(part) for part in error.path) or '<root>'}: "
                f"{error.message}"
                for error in profile_errors
            )
        if not schema_errors:
            messages.extend(f"semantic: {message}" for message in semantic_errors(record))
            structurally_valid_records.append(record)
        if messages:
            failures += 1
            print(f"FAIL {sample_id}")
            for message in messages:
                print(f"  - {message}")
        else:
            print(f"PASS {sample_id}")

    cross_record_errors = dataset_errors(structurally_valid_records)
    if cross_record_errors:
        failures += 1
        print("FAIL dataset")
        for message in cross_record_errors:
            print(f"  - semantic: {message}")

    print(f"validated={len(records)} failed={failures}")
    return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="JSON object, JSON array, or JSONL")
    parser.add_argument(
        "--envelope-only",
        action="store_true",
        help=(
            "Skip detector_ready_profile_v1. This is the migration-window "
            "opt-out: explicit and auditable at the command line, unlike a "
            "field inside the record. Substantive checks on detector-facing "
            "records are still reported. Production manifests must pass with "
            "the profile on."
        ),
    )
    args = parser.parse_args()
    return validate(args.input, strict_profile=not args.envelope_only)


if __name__ == "__main__":
    raise SystemExit(main())
