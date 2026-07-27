from __future__ import annotations

import hashlib
from collections import Counter, defaultdict, deque
from pathlib import Path
from typing import Any, Iterable

from .io import file_sha256, object_sha256, read_json, read_jsonl, write_json, write_jsonl


DATASET_ALIASES = {
    "raise": "RAISE",
    "mit-adobe fivek": "MIT-Adobe FiveK",
    "mit adobe fivek": "MIT-Adobe FiveK",
    "fivek": "MIT-Adobe FiveK",
}

FIELD_ALIASES = {
    "record_id": ("record_id", "image_id", "sample_id", "asset_id"),
    "dataset": ("source_dataset", "dataset", "dataset_id"),
    "lineage": (
        "lineage_group_id",
        "lineage_root_id",
        "root_lineage_id",
        "root_source_id",
        "group_id",
    ),
    "cluster": ("semantic_cluster_id", "cluster_id", "semantic_stratum"),
    "path": ("proxy_path", "image_path", "source_path", "path", "tiff_path"),
    "asset_sha256": ("source_sha256", "image_sha256", "proxy_sha256", "sha256"),
    "summary": ("semantic_summary", "machine_summary", "caption", "machine_caption"),
}

PRESERVATION_CONSTRAINTS = [
    "person_identity",
    "object_identity_category_and_count",
    "readable_text",
    "action",
    "spatial_relation",
    "day_night_and_weather",
    "scene_semantics",
]


def _first(record: dict[str, Any], names: Iterable[str]) -> Any:
    for name in names:
        value = record.get(name)
        if value is not None and value != "":
            return value
    return None


def _stable_digest(seed: int, *parts: object) -> str:
    payload = "\0".join([str(seed), *(str(part) for part in parts)])
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _stable_integer(seed: int, *parts: object) -> int:
    return int(_stable_digest(seed, *parts)[:8], 16) & 0x7FFFFFFF


def _normalise_sha256(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip().lower()
    if text.startswith("sha256:"):
        text = text[7:]
    if len(text) != 64 or any(character not in "0123456789abcdef" for character in text):
        raise ValueError(f"invalid SHA256 value: {value!r}")
    return "sha256:" + text


def _normalise_dataset(value: Any) -> str:
    text = str(value or "").strip()
    canonical = DATASET_ALIASES.get(text.lower())
    if not canonical:
        raise ValueError(f"unsupported or missing dataset: {value!r}")
    return canonical


def _normalise_cluster(value: Any, cluster_count: int) -> int:
    if isinstance(value, str) and ":" in value:
        value = value.rsplit(":", 1)[-1]
    try:
        cluster = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid semantic cluster: {value!r}") from exc
    if not 0 <= cluster < cluster_count:
        raise ValueError(f"semantic cluster {cluster} is outside [0, {cluster_count})")
    return cluster


def _normalise_records(
    records: list[dict[str, Any]],
    *,
    cluster_count: int,
    allowed_datasets: set[str],
) -> list[dict[str, Any]]:
    normalised: list[dict[str, Any]] = []
    seen_record_ids: set[str] = set()
    for source in records:
        record_id = str(_first(source, FIELD_ALIASES["record_id"]) or "").strip()
        lineage = str(_first(source, FIELD_ALIASES["lineage"]) or "").strip()
        source_path = str(_first(source, FIELD_ALIASES["path"]) or "").strip()
        if not record_id:
            raise ValueError(f"assignment line {source['__source_line_number']} lacks a record ID")
        if record_id in seen_record_ids:
            raise ValueError(f"duplicate assignment record ID: {record_id}")
        seen_record_ids.add(record_id)
        if not lineage:
            raise ValueError(
                f"assignment {record_id} lacks explicit lineage; implicit filename grouping is forbidden"
            )
        if not source_path:
            raise ValueError(f"assignment {record_id} lacks a source/proxy path")
        dataset = _normalise_dataset(_first(source, FIELD_ALIASES["dataset"]))
        if dataset not in allowed_datasets:
            raise ValueError(f"assignment {record_id} is outside the frozen scope: {dataset}")
        cluster = _normalise_cluster(
            _first(source, FIELD_ALIASES["cluster"]), cluster_count
        )
        asset_sha = _normalise_sha256(_first(source, FIELD_ALIASES["asset_sha256"]))
        summary_value = _first(source, FIELD_ALIASES["summary"])
        summary = str(summary_value).strip() if summary_value is not None else None
        raw_for_hash = {key: value for key, value in source.items() if key != "__source_line_number"}
        normalised.append(
            {
                "record_id": record_id,
                "dataset": dataset,
                "lineage_group_id": lineage,
                "semantic_cluster_id": cluster,
                "source_path": source_path,
                "source_asset_sha256": asset_sha,
                "joined_binding_record_sha256": object_sha256(raw_for_hash),
                "assignment_record_sha256": source.get("assignment_record_sha256"),
                "source_manifest_record_sha256": source.get(
                    "source_manifest_record_sha256"
                ),
                "source_line_number": int(source["__source_line_number"]),
                "source_manifest_line_number": source.get(
                    "source_manifest_line_number"
                ),
                "semantic_summary": summary,
                "semantic_group_id": source.get("semantic_group_id"),
                "upstream_lineage_split": source.get("upstream_lineage_split"),
            }
        )
    return normalised


def _join_assignments_to_sources(
    assignments: list[dict[str, Any]], source_records: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    source_by_image_id: dict[str, dict[str, Any]] = {}
    for source in source_records:
        image_id = str(source.get("image_id") or "").strip()
        if not image_id:
            raise ValueError(
                f"source manifest line {source['__source_line_number']} lacks image_id"
            )
        if image_id in source_by_image_id:
            raise ValueError(f"source manifest contains duplicate image_id: {image_id}")
        source_by_image_id[image_id] = source

    joined: list[dict[str, Any]] = []
    seen_scope_indices: set[int] = set()
    for assignment in assignments:
        try:
            scope_index = int(assignment["scope_index"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("semantic assignment lacks an integer scope_index") from exc
        if scope_index in seen_scope_indices:
            raise ValueError(f"duplicate semantic assignment scope_index: {scope_index}")
        seen_scope_indices.add(scope_index)
        lineage = str(assignment.get("lineage_root_id") or "").strip()
        if not lineage:
            raise ValueError(f"semantic assignment {scope_index} lacks lineage_root_id")
        source = source_by_image_id.get(lineage)
        if source is None:
            raise ValueError(f"no source manifest record for lineage root {lineage}")
        assignment_dataset = str(assignment.get("dataset_id") or "").strip().lower()
        source_dataset = str(source.get("dataset_id") or "").strip().lower()
        if assignment_dataset != source_dataset:
            raise ValueError(
                f"dataset mismatch for {lineage}: {assignment_dataset} != {source_dataset}"
            )
        assignment_semantic_group = assignment.get("semantic_group_id")
        source_semantic_group = source.get("semantic_group_id")
        if assignment_semantic_group != source_semantic_group:
            raise ValueError(
                f"semantic group mismatch for {lineage}: "
                f"{assignment_semantic_group} != {source_semantic_group}"
            )
        upstream_split = str(assignment.get("split") or "").strip()
        source_split = str(source.get("split") or "").strip()
        if upstream_split not in {"train", "validation", "test"}:
            raise ValueError(f"invalid upstream split for {lineage}: {upstream_split!r}")
        if source_split and source_split != upstream_split:
            raise ValueError(
                f"upstream split mismatch for {lineage}: {upstream_split} != {source_split}"
            )
        assignment_raw = {
            key: value for key, value in assignment.items() if key != "__source_line_number"
        }
        source_raw = {
            key: value for key, value in source.items() if key != "__source_line_number"
        }
        joined.append(
            {
                "record_id": source["image_id"],
                "dataset_id": assignment["dataset_id"],
                "lineage_root_id": lineage,
                "cluster_id": assignment["cluster_id"],
                "image_path": source.get("image_path"),
                "proxy_sha256": source.get("proxy_sha256"),
                "semantic_group_id": assignment_semantic_group,
                "upstream_lineage_split": upstream_split,
                "assignment_record_sha256": object_sha256(assignment_raw),
                "source_manifest_record_sha256": object_sha256(source_raw),
                "source_manifest_line_number": int(source["__source_line_number"]),
                "__source_line_number": int(assignment["__source_line_number"]),
            }
        )
    return joined


def _collapse_lineages(records: list[dict[str, Any]], seed: int) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        grouped[record["lineage_group_id"]].append(record)
    roots: list[dict[str, Any]] = []
    for lineage, variants in grouped.items():
        datasets = {variant["dataset"] for variant in variants}
        if len(datasets) != 1:
            raise ValueError(f"lineage crosses datasets: {lineage} -> {sorted(datasets)}")
        votes = Counter(int(variant["semantic_cluster_id"]) for variant in variants)
        modal_count = max(votes.values())
        cluster = min(item for item, count in votes.items() if count == modal_count)
        eligible = [item for item in variants if item["semantic_cluster_id"] == cluster]
        representative = min(
            eligible,
            key=lambda item: (
                _stable_digest(seed, "representative", lineage, item["record_id"]),
                item["record_id"],
            ),
        )
        roots.append(
            {
                **representative,
                "variant_count_in_lineage": len(variants),
                "lineage_cluster_votes": {
                    str(key): votes[key] for key in sorted(votes)
                },
                "lineage_cluster_assignment_policy": "modal_k64_then_lowest_cluster_tie_break",
                "variant_selection_policy": "seeded_hash_within_modal_cluster",
            }
        )
    return sorted(roots, key=lambda item: item["lineage_group_id"])


def _equal_dataset_quotas(
    roots: list[dict[str, Any]], count: int, datasets: list[str]
) -> dict[str, int]:
    capacities = Counter(root["dataset"] for root in roots)
    if count > sum(capacities.values()):
        raise ValueError("pilot count exceeds available independent lineages")
    quotas = {dataset: 0 for dataset in datasets}
    for index in range(count):
        candidates = [
            dataset for dataset in datasets if quotas[dataset] < capacities[dataset]
        ]
        if not candidates:
            raise ValueError("unable to allocate exact pilot count")
        chosen = min(candidates, key=lambda item: (quotas[item], datasets.index(item)))
        quotas[chosen] += 1
    return quotas


def _select_diverse_pilot(
    roots: list[dict[str, Any]], count: int, seed: int, datasets: list[str]
) -> list[dict[str, Any]]:
    quotas = _equal_dataset_quotas(roots, count, datasets)
    selected: list[dict[str, Any]] = []
    for dataset in datasets:
        strata: dict[int, deque[dict[str, Any]]] = {}
        for cluster in sorted(
            {root["semantic_cluster_id"] for root in roots if root["dataset"] == dataset},
            key=lambda item: _stable_digest(seed, "pilot-cluster", dataset, item),
        ):
            members = [
                root
                for root in roots
                if root["dataset"] == dataset and root["semantic_cluster_id"] == cluster
            ]
            members.sort(
                key=lambda item: _stable_digest(
                    seed, "pilot-root", item["lineage_group_id"]
                )
            )
            strata[cluster] = deque(members)
        active = list(strata)
        while len([item for item in selected if item["dataset"] == dataset]) < quotas[dataset]:
            next_active: list[int] = []
            for cluster in active:
                if strata[cluster] and len(
                    [item for item in selected if item["dataset"] == dataset]
                ) < quotas[dataset]:
                    selected.append(strata[cluster].popleft())
                if strata[cluster]:
                    next_active.append(cluster)
            if not next_active and len(
                [item for item in selected if item["dataset"] == dataset]
            ) < quotas[dataset]:
                raise ValueError(f"unable to fill pilot quota for {dataset}")
            active = next_active
    return selected


def _allocate_mirrored_strata(
    available: list[dict[str, Any]], count: int
) -> dict[tuple[str, int, str], int]:
    by_stratum: Counter[tuple[str, int, str]] = Counter(
        (
            root["dataset"],
            int(root["semantic_cluster_id"]),
            root["upstream_lineage_split"],
        )
        for root in available
    )
    capacities = {key: value // 2 for key, value in by_stratum.items()}
    eligible = sorted(key for key, value in capacities.items() if value > 0)
    if sum(capacities.values()) < count:
        raise ValueError(
            "not enough lineage-disjoint roots for mirrored primary/reserve manifests"
        )
    allocation = {key: 0 for key in eligible}
    if len(eligible) <= count:
        for key in eligible:
            allocation[key] = 1
    remaining = count - sum(allocation.values())
    total_weight = sum(by_stratum[key] for key in eligible)
    while remaining:
        candidates = [key for key in eligible if allocation[key] < capacities[key]]
        if not candidates:
            raise ValueError("unable to allocate exact mirrored primary/reserve quota")
        chosen = max(
            candidates,
            key=lambda key: (
                count * by_stratum[key] / total_weight - allocation[key],
                by_stratum[key],
                -eligible.index(key),
            ),
        )
        allocation[chosen] += 1
        remaining -= 1
    return {key: value for key, value in allocation.items() if value}


def _select_primary_and_reserve(
    available: list[dict[str, Any]], count: int, seed: int
) -> tuple[
    list[dict[str, Any]],
    list[dict[str, Any]],
    dict[tuple[str, int, str], int],
]:
    quotas = _allocate_mirrored_strata(available, count)
    primary: list[dict[str, Any]] = []
    reserve: list[dict[str, Any]] = []
    for stratum in sorted(quotas):
        members = [
            root
            for root in available
            if (
                root["dataset"],
                root["semantic_cluster_id"],
                root["upstream_lineage_split"],
            )
            == stratum
        ]
        members.sort(
            key=lambda item: _stable_digest(
                seed, "formal-root", item["lineage_group_id"]
            )
        )
        quota = quotas[stratum]
        primary.extend(members[:quota])
        reserve.extend(members[quota : quota * 2])
    return primary, reserve, quotas


def _anchor_records(
    roots: list[dict[str, Any]], *, plan_id: str, subset: str, seed: int
) -> list[dict[str, Any]]:
    ordered = sorted(
        roots,
        key=lambda item: (
            item["dataset"],
            item["semantic_cluster_id"],
            _stable_digest(seed, subset, item["lineage_group_id"]),
        ),
    )
    stratum_ranks: Counter[tuple[str, int]] = Counter()
    result: list[dict[str, Any]] = []
    for global_rank, root in enumerate(ordered, start=1):
        stratum = (root["dataset"], root["semantic_cluster_id"])
        stratum_ranks[stratum] += 1
        anchor_token = _stable_digest(
            seed, plan_id, subset, root["lineage_group_id"], root["record_id"]
        )[:20]
        result.append(
            {
                "schema_version": "formation_history_part4_anchor_v1",
                "plan_id": plan_id,
                "anchor_id": f"p4anchor:{anchor_token}",
                "subset": subset,
                "panel_role": {
                    "qualification_pilot": "qualification_no_quota",
                    "initial_primary": "shared_primary",
                    "reserve": "stratified_reserve",
                }[subset],
                "eligible_output_quota_credit_per_editor": (
                    0 if subset == "qualification_pilot" else 1
                ),
                "selection_rank": global_rank,
                "selection_rank_within_stratum": stratum_ranks[stratum],
                "source_dataset": root["dataset"],
                "semantic_stratum": f"k64:{root['semantic_cluster_id']:02d}",
                "semantic_cluster_id": root["semantic_cluster_id"],
                "lineage_group_id": root["lineage_group_id"],
                "assignment_unit": "root_lineage",
                "split_name": "pending_split",
                "sample_role": "collection",
                "source_record": {
                    "record_id": root["record_id"],
                    "path": root["source_path"],
                    "asset_sha256": root["source_asset_sha256"],
                    "joined_binding_record_sha256": root[
                        "joined_binding_record_sha256"
                    ],
                    "assignment_line_number": root["source_line_number"],
                    "frozen_assignment_record_sha256": root[
                        "assignment_record_sha256"
                    ],
                    "source_manifest_record_sha256": root[
                        "source_manifest_record_sha256"
                    ],
                    "source_manifest_line_number": root[
                        "source_manifest_line_number"
                    ],
                    "semantic_summary": root["semantic_summary"],
                },
                "upstream_lineage_binding": {
                    "semantic_group_id": root["semantic_group_id"],
                    "frozen_split": root["upstream_lineage_split"],
                    "role": "lineage_isolation_metadata_only_current_part4_split_pending",
                },
                "lineage_evidence": {
                    "variant_count": root["variant_count_in_lineage"],
                    "cluster_votes": root["lineage_cluster_votes"],
                    "cluster_assignment_policy": root[
                        "lineage_cluster_assignment_policy"
                    ],
                    "representative_selection_policy": root[
                        "variant_selection_policy"
                    ],
                },
            }
        )
    return result


def _conditioning_packets(
    pilot: list[dict[str, Any]], *, plan_id: str
) -> list[dict[str, Any]]:
    packets: list[dict[str, Any]] = []
    for anchor in pilot:
        packet = {
            "schema_version": "formation_history_part4_conditioning_packet_v1",
            "plan_id": plan_id,
            "conditioning_packet_id": f"p4packet:{anchor['anchor_id'].split(':')[-1]}",
            "anchor_id": anchor["anchor_id"],
            "lineage_group_id": anchor["lineage_group_id"],
            "source_dataset": anchor["source_dataset"],
            "semantic_stratum": anchor["semantic_stratum"],
            "source_record_id": anchor["source_record"]["record_id"],
            "source_asset_sha256": anchor["source_record"]["asset_sha256"],
            "source_semantic_summary": anchor["source_record"]["semantic_summary"],
            "semantic_summary_status": (
                "machine_draft_pending_human_verification"
                if anchor["source_record"]["semantic_summary"]
                else "missing_pending_human_authoring"
            ),
            "semantic_intent": "preserve_source_content",
            "preservation_constraints": PRESERVATION_CONSTRAINTS,
            "base_instruction": (
                "Reconstruct the entire image as one coherent full-frame image while "
                "preserving the source content and all registered semantic constraints."
            ),
            "forbidden_operations": [
                "mask_or_roi_input",
                "crop_edit_paste",
                "source_overlay",
                "local_passthrough",
                "per_image_freeform_prompt_tuning",
            ],
            "approval_status": "pending_human_verification",
        }
        packet["conditioning_packet_sha256"] = object_sha256(packet)
        packets.append(packet)
    return packets


def _registry_editors(registry: dict[str, Any]) -> list[dict[str, Any]]:
    editors = registry.get("editors")
    if not isinstance(editors, list) or not editors:
        raise ValueError("editor registry must contain a non-empty editors list")
    ids = [str(editor.get("editor_id") or "") for editor in editors]
    if any(not value for value in ids) or len(set(ids)) != len(ids):
        raise ValueError("editor registry IDs must be non-empty and unique")
    return editors


def _validate_registry_against_config(
    registry: dict[str, Any], config: dict[str, Any]
) -> None:
    registered = {item["editor_id"]: item for item in _registry_editors(registry)}
    configured = {item["editor_id"]: item for item in config["editors"]}
    if set(registered) != set(configured):
        raise ValueError("config and editor registry contain different editor IDs")
    for editor_id, config_item in configured.items():
        registry_item = registered[editor_id]
        if registry_item["model"]["model_id"] != config_item["model_id"]:
            raise ValueError(f"model ID mismatch for {editor_id}")
        config_revision = config_item.get("revision")
        registry_revision = registry_item["model"].get("revision")
        if config_revision != registry_revision:
            raise ValueError(f"revision mismatch for {editor_id}")
        recipe = registry_item.get("part4_qualification_recipe")
        if not isinstance(recipe, dict) or not recipe.get("recipe_id"):
            raise ValueError(f"missing Part 4 qualification recipe for {editor_id}")


def _qualification_tasks(
    pilot: list[dict[str, Any]],
    packets: list[dict[str, Any]],
    registry: dict[str, Any],
    *,
    plan_id: str,
    seed: int,
    registry_path: Path,
    registry_ref: str,
) -> list[dict[str, Any]]:
    packet_by_anchor = {packet["anchor_id"]: packet for packet in packets}
    registry_hash = file_sha256(registry_path)
    tasks: list[dict[str, Any]] = []
    for anchor in pilot:
        packet = packet_by_anchor[anchor["anchor_id"]]
        for editor in _registry_editors(registry):
            recipe = editor["part4_qualification_recipe"]
            seed_mode = editor["seed_control"]["mode"]
            task_seed = (
                _stable_integer(seed, anchor["anchor_id"], editor["editor_id"])
                if seed_mode != "unavailable"
                else None
            )
            token = _stable_digest(
                seed, "task", anchor["anchor_id"], editor["editor_id"]
            )[:20]
            task = {
                "schema_version": "formation_history_part4_qualification_task_v1",
                "plan_id": plan_id,
                "task_id": f"p4qtask:{token}",
                "stage": "qualification_pilot",
                "dry_run": True,
                "execution_status": "blocked_pending_preflight",
                "sample_role": "collection",
                "split": {
                    "name": "pending_split",
                    "assignment_unit": "root_lineage",
                    "lineage_group_id": anchor["lineage_group_id"],
                    "semantic_group_id": anchor["semantic_stratum"],
                },
                "quota_credit": 0,
                "anchor_binding": {
                    "anchor_id": anchor["anchor_id"],
                    "source_record_id": anchor["source_record"]["record_id"],
                    "source_path": anchor["source_record"]["path"],
                    "source_asset_sha256": anchor["source_record"]["asset_sha256"],
                    "source_dataset": anchor["source_dataset"],
                    "semantic_stratum": anchor["semantic_stratum"],
                },
                "editor_binding": {
                    "editor_id": editor["editor_id"],
                    "model_id": editor["model"]["model_id"],
                    "revision": editor["model"].get("revision"),
                    "access_mode": editor["model"]["access_mode"],
                    "registry_ref": registry_ref,
                    "registry_sha256": registry_hash,
                },
                "recipe_binding": {
                    "recipe_id": recipe["recipe_id"],
                    "recipe_version": recipe["recipe_version"],
                    "recipe_status": recipe["status"],
                    "recipe_sha256": object_sha256(recipe),
                },
                "conditioning_packet_binding": {
                    "conditioning_packet_id": packet["conditioning_packet_id"],
                    "conditioning_packet_sha256": packet[
                        "conditioning_packet_sha256"
                    ],
                    "approval_status": packet["approval_status"],
                },
                "seed": task_seed,
                "seed_control_mode": seed_mode,
                "attempt_policy": {
                    "attempt_index": 1,
                    "technical_retry_limit": None,
                    "retry_parameters_must_remain_constant": True,
                    "quota_selection_rule": "first_passing_attempt_only",
                    "best_of_selection_allowed": False,
                    "retain_all_attempts_and_failures": True,
                },
                "rights_gates": editor["rights_gates"],
                "preflight": {
                    "source_asset_hash_present": anchor["source_record"][
                        "asset_sha256"
                    ]
                    is not None,
                    "conditioning_packet_human_verified": False,
                    "editor_revision_snapshot_verified": False,
                    "recipe_frozen_for_pilot": False,
                    "all_rights_gates_passed": False,
                    "execution_authorized": False,
                },
                "evidence_requirements": editor["evidence_requirements"],
                "output_contract": {
                    "independent_full_raster_required": True,
                    "source_overlay_or_passthrough_forbidden": True,
                    "attempt_ledger_required": True,
                    "qa_record_required": True,
                    "relative_output_path": (
                        f"outputs/{editor['editor_id']}/{anchor['anchor_id'].split(':')[-1]}.png"
                    ),
                },
            }
            tasks.append(task)
    return tasks


def _lineages(records: list[dict[str, Any]]) -> set[str]:
    return {record["lineage_group_id"] for record in records}


def audit_plan_outputs(
    pilot: list[dict[str, Any]],
    primary: list[dict[str, Any]],
    reserve: list[dict[str, Any]],
    tasks: list[dict[str, Any]],
    registry: dict[str, Any],
) -> dict[str, Any]:
    sets = {
        "pilot": _lineages(pilot),
        "primary": _lineages(primary),
        "reserve": _lineages(reserve),
    }
    overlaps = {
        "pilot_primary": sorted(sets["pilot"] & sets["primary"]),
        "pilot_reserve": sorted(sets["pilot"] & sets["reserve"]),
        "primary_reserve": sorted(sets["primary"] & sets["reserve"]),
    }
    errors: list[str] = []
    if any(overlaps.values()):
        errors.append("pilot, primary, and reserve lineages are not disjoint")
    for name, records in (("pilot", pilot), ("primary", primary), ("reserve", reserve)):
        if len(records) != len(sets[name]):
            errors.append(f"{name} contains duplicate lineages")
        if any(record["split_name"] != "pending_split" for record in records):
            errors.append(f"{name} contains a non-pending split")
    editor_count = len(_registry_editors(registry))
    if len(tasks) != len(pilot) * editor_count:
        errors.append("qualification task count is not pilot_count x editor_count")
    recipe_ids: dict[str, set[tuple[str, str]]] = defaultdict(set)
    task_cells: set[tuple[str, str]] = set()
    for task in tasks:
        if task["quota_credit"] != 0:
            errors.append(f"pilot task has non-zero quota credit: {task['task_id']}")
        if task["split"]["name"] != "pending_split":
            errors.append(f"pilot task has assigned split: {task['task_id']}")
        if task["attempt_policy"]["best_of_selection_allowed"]:
            errors.append(f"pilot task allows best-of selection: {task['task_id']}")
        if task["preflight"]["execution_authorized"]:
            errors.append(f"dry-run task is execution-authorized: {task['task_id']}")
        editor_id = task["editor_binding"]["editor_id"]
        recipe_ids[editor_id].add(
            (
                task["recipe_binding"]["recipe_id"],
                task["recipe_binding"]["recipe_sha256"],
            )
        )
        cell = (task["anchor_binding"]["anchor_id"], editor_id)
        if cell in task_cells:
            errors.append(f"duplicate anchor/editor task cell: {cell}")
        task_cells.add(cell)
    if any(len(values) != 1 for values in recipe_ids.values()):
        errors.append("an editor has more than one qualification recipe binding")
    return {
        "status": "pass" if not errors else "fail",
        "errors": errors,
        "lineage_overlap": overlaps,
        "counts": {
            "pilot_anchors": len(pilot),
            "primary_anchors": len(primary),
            "reserve_anchors": len(reserve),
            "editors": editor_count,
            "qualification_tasks": len(tasks),
        },
        "fixed_recipe_binding_per_editor": {
            editor: [list(item) for item in sorted(values)]
            for editor, values in sorted(recipe_ids.items())
        },
        "best_of_selection_allowed": False,
        "split_name": "pending_split",
    }


def _validate_expected_population(
    records: list[dict[str, Any]], config: dict[str, Any]
) -> None:
    source = config["source_policy"]
    expected_total = source.get("semantic_assignment_record_count")
    if expected_total is not None and len(records) != int(expected_total):
        raise ValueError(
            f"semantic assignment count mismatch: expected {expected_total}, got {len(records)}"
        )
    expected_by_dataset = source.get("semantic_assignment_records_by_dataset") or {}
    observed = Counter(record["dataset"] for record in records)
    for dataset, expected in expected_by_dataset.items():
        if observed[dataset] != int(expected):
            raise ValueError(
                f"semantic assignment count mismatch for {dataset}: "
                f"expected {expected}, got {observed[dataset]}"
            )


def build_qualification_plan(
    assignments_path: Path,
    source_manifest_path: Path,
    config_path: Path,
    registry_path: Path,
    output_dir: Path,
    *,
    pilot_count: int | None = None,
) -> dict[str, Any]:
    assignments_path = assignments_path.expanduser().resolve()
    source_manifest_path = source_manifest_path.expanduser().resolve()
    config_path = config_path.expanduser().resolve()
    registry_path = registry_path.expanduser().resolve()
    output_dir = output_dir.expanduser().resolve()
    config = read_json(config_path)
    registry = read_json(registry_path)
    source_policy = config["source_policy"]
    expected_hash = _normalise_sha256(source_policy["semantic_assignment_sha256"])
    observed_hash = file_sha256(assignments_path)
    if observed_hash != expected_hash:
        raise ValueError(
            f"semantic assignment SHA256 mismatch: expected {expected_hash}, got {observed_hash}"
        )
    expected_source_hash = _normalise_sha256(source_policy["source_manifest_sha256"])
    observed_source_hash = file_sha256(source_manifest_path)
    if observed_source_hash != expected_source_hash:
        raise ValueError(
            f"source manifest SHA256 mismatch: expected {expected_source_hash}, "
            f"got {observed_source_hash}"
        )
    _validate_registry_against_config(registry, config)
    seed = int(source_policy["selection_seed"])
    cluster_count = int(source_policy["semantic_cluster_count"])
    datasets = list(source_policy["current_qualification_datasets"])
    raw_assignments = read_jsonl(
        assignments_path, include_source_line_number=True
    )
    raw_sources = read_jsonl(
        source_manifest_path, include_source_line_number=True
    )
    raw_records = _join_assignments_to_sources(raw_assignments, raw_sources)
    records = _normalise_records(
        raw_records,
        cluster_count=cluster_count,
        allowed_datasets=set(datasets),
    )
    _validate_expected_population(records, config)
    observed_clusters = {record["semantic_cluster_id"] for record in records}
    if observed_clusters != set(range(cluster_count)):
        missing = sorted(set(range(cluster_count)) - observed_clusters)
        raise ValueError(f"semantic assignments do not cover all K={cluster_count} clusters: {missing}")
    roots = _collapse_lineages(records, seed)
    pilot_policy = config["qualification_pilot"]
    chosen_pilot_count = int(
        pilot_count if pilot_count is not None else pilot_policy["default_anchor_count"]
    )
    if not int(pilot_policy["anchor_count_min"]) <= chosen_pilot_count <= int(
        pilot_policy["anchor_count_max"]
    ):
        raise ValueError("pilot count is outside the frozen 12-20 range")
    primary_count = int(config["counts"]["initial_primary_shared_anchor_count"])
    reserve_count = int(config["counts"]["initial_reserve_anchor_count"])
    if reserve_count != primary_count:
        raise ValueError("v1 requires a mirrored reserve count equal to primary count")

    pilot_roots = _select_diverse_pilot(roots, chosen_pilot_count, seed, datasets)
    pilot_lineages = {root["lineage_group_id"] for root in pilot_roots}
    formal_available = [
        root for root in roots if root["lineage_group_id"] not in pilot_lineages
    ]
    primary_roots, reserve_roots, quotas = _select_primary_and_reserve(
        formal_available, primary_count, seed
    )
    plan_id = str(config["plan_id"])
    pilot = _anchor_records(
        pilot_roots, plan_id=plan_id, subset="qualification_pilot", seed=seed
    )
    primary = _anchor_records(
        primary_roots, plan_id=plan_id, subset="initial_primary", seed=seed
    )
    reserve = _anchor_records(
        reserve_roots, plan_id=plan_id, subset="reserve", seed=seed
    )
    packets = _conditioning_packets(pilot, plan_id=plan_id)
    tasks = _qualification_tasks(
        pilot,
        packets,
        registry,
        plan_id=plan_id,
        seed=seed,
        registry_path=registry_path,
        registry_ref=config["workflow_contracts"]["editor_registry"],
    )
    audit = audit_plan_outputs(pilot, primary, reserve, tasks, registry)
    if audit["status"] != "pass":
        raise ValueError("generated plan failed internal audit: " + "; ".join(audit["errors"]))

    output_dir.mkdir(parents=True, exist_ok=True)
    outputs = {
        "pilot_anchors": output_dir / "pilot_anchors.jsonl",
        "primary_anchors": output_dir / "primary_anchors.jsonl",
        "reserve_anchors": output_dir / "reserve_anchors.jsonl",
        "conditioning_packets": output_dir / "conditioning_packets.jsonl",
        "qualification_tasks": output_dir / "qualification_tasks.jsonl",
        "audit": output_dir / "plan_audit.json",
    }
    write_jsonl(outputs["pilot_anchors"], pilot)
    write_jsonl(outputs["primary_anchors"], primary)
    write_jsonl(outputs["reserve_anchors"], reserve)
    write_jsonl(outputs["conditioning_packets"], packets)
    write_jsonl(outputs["qualification_tasks"], tasks)
    write_json(outputs["audit"], audit)
    report = {
        "schema_version": "formation_history_part4_qualification_plan_report_v1",
        "plan_id": plan_id,
        "status": "dry_run_contracts_built_execution_not_authorized",
        "inputs": {
            "semantic_assignments_path": str(assignments_path),
            "semantic_assignments_sha256": observed_hash,
            "source_manifest_path": str(source_manifest_path),
            "source_manifest_sha256": observed_source_hash,
            "config_path": str(config_path),
            "config_sha256": file_sha256(config_path),
            "editor_registry_path": str(registry_path),
            "editor_registry_sha256": file_sha256(registry_path),
        },
        "population": {
            "assignment_records": len(records),
            "independent_lineages": len(roots),
            "records_by_dataset": dict(sorted(Counter(item["dataset"] for item in records).items())),
            "lineages_by_dataset": dict(sorted(Counter(item["dataset"] for item in roots).items())),
            "semantic_cluster_count": cluster_count,
        },
        "selection": {
            "seed": seed,
            "pilot_policy": "equal_dataset_then_diverse_k64_round_robin",
            "formal_policy": "unique_lineage_upstream_split_x_dataset_x_k64_proportional_with_coverage_floor",
            "fivek_policy": "one_representative_per_lineage_root",
            "primary_reserve_policy": "mirrored_upstream_split_x_dataset_x_k64_quotas",
            "quota_by_stratum": {
                f"{upstream_split}|{dataset}|k64:{cluster:02d}": quota
                for (dataset, cluster, upstream_split), quota in sorted(quotas.items())
            },
        },
        "audit": audit,
        "artifacts": {
            name: {"path": str(path), "sha256": file_sha256(path)}
            for name, path in outputs.items()
        },
    }
    report_path = output_dir / "plan_report.json"
    write_json(report_path, report)
    return report
