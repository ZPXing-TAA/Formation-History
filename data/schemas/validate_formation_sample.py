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


SCHEMA_PATH = Path(__file__).with_name("formation_sample_v1.schema.json")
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
        if not record["split"].get("paired_group_id"):
            errors.append("i2i_global_local_semantic requires split.paired_group_id")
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

    if dense["coordinate_space"] == "canonical_896_pixels":
        if (dense["width"], dense["height"]) != (896, 896):
            errors.append("canonical_896_pixels requires width=height=896")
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


def validate(path: Path) -> int:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    try:
        records = _load_records(path)
    except (OSError, ValueError) as exc:
        print(f"{path}: {exc}", file=sys.stderr)
        return 1

    failures = 0
    structurally_valid_records: list[dict[str, Any]] = []
    for index, record in enumerate(records, start=1):
        sample_id = record.get("sample_id", f"record-{index}")
        schema_errors = sorted(validator.iter_errors(record), key=lambda item: list(item.path))
        messages = [
            f"schema {'.'.join(str(part) for part in error.path) or '<root>'}: {error.message}"
            for error in schema_errors
        ]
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
    args = parser.parse_args()
    return validate(args.input)


if __name__ == "__main__":
    raise SystemExit(main())
