from __future__ import annotations

import hashlib
import itertools
import json
import shutil
import tempfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from .group_prototypes import canonical_sha256
from .io import read_jsonl, sha256_file, write_json, write_jsonl


GENERATION_READINESS_BUNDLE_SCHEMA = "raise_fivek_generation_readiness_bundle_v1"
MANUAL_REVIEW_SCHEMA = "raise_fivek_manual_visual_review_v1"
SEMANTIC_TARGET_SCHEMA = "raise_fivek_semantic_target_quota_v1"
PROMPT_FAMILY_SCHEMA = "raise_fivek_prompt_family_v1"
GENERATION_TASK_SCHEMA = "raise_fivek_generation_task_dry_run_v1"
GENERATION_CONTRACT_SCHEMA = "raise_fivek_generation_contract_v1"
READINESS_CONFIG_SCHEMA = "raise_fivek_generation_readiness_config_v1"
CATALOG_SCHEMA = "raise_fivek_semantic_cluster_catalog_candidate_v1"
ASSIGNMENT_SCHEMA = "raise_fivek_semantic_assignment_v1"

ALLOWED_SPLITS = ("train", "validation", "test")
CONTENT_FIELDS = (
    "scene_types",
    "main_subjects",
    "activities",
    "lighting",
    "composition",
)
FORBIDDEN_PROMPT_TERMS = (
    "raise",
    "fivek",
    "fodb",
    "vision dataset",
    "training split",
    "validation split",
    "test split",
    "dataset_id",
    "generator_id",
    "camera model",
    "device model",
    "image signal processor",
    "white balance metadata",
    "raw conversion",
    "dng file",
    "tiff file",
    "jpeg proxy",
)


def _read_json_object(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"input is not valid UTF-8 JSON: {path}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"input JSON is not an object: {path}")
    return value


def _hash_order(values: Iterable[str], key: str) -> list[str]:
    return sorted(
        values,
        key=lambda value: (
            hashlib.sha256(f"{key}|{value}".encode("utf-8")).hexdigest(),
            value,
        ),
    )


def _balanced_sequence(values: Sequence[str], total: int, key: str) -> list[str]:
    if not values:
        raise ValueError("balanced allocation has no candidates")
    if total < 0:
        raise ValueError("balanced allocation total is negative")
    ordered = _hash_order(values, key)
    return [ordered[index % len(ordered)] for index in range(total)]


def _sequence_from_quotas(quotas: Mapping[str, int], key: str) -> list[str]:
    if not quotas or any(int(value) < 0 for value in quotas.values()):
        raise ValueError("quota sequence has empty or negative counts")
    remaining = {item: int(value) for item, value in quotas.items()}
    ordered = _hash_order(remaining, key)
    sequence: list[str] = []
    while any(remaining.values()):
        progressed = False
        for item in ordered:
            if remaining[item] > 0:
                sequence.append(item)
                remaining[item] -= 1
                progressed = True
        if not progressed:
            raise AssertionError("quota sequence allocation stalled")
    return sequence


def _clean_components(values: Any) -> list[str]:
    if not isinstance(values, list):
        raise ValueError("prompt component field is not a list")
    cleaned: list[str] = []
    seen: set[str] = set()
    for value in values:
        item = " ".join(str(value).strip().split()).strip(" .;,")
        if not item or item.lower() in {"none", "n/a", "not applicable"}:
            continue
        if item not in seen:
            cleaned.append(item)
            seen.add(item)
    return cleaned


def _prompt_text(
    summary: str,
    *,
    scene: str,
    subject: str,
    activity: str,
    lighting: str,
    composition: str,
) -> str:
    parts = [summary.rstrip(". ") + "."]
    if subject:
        parts.append(f"Visible elements: {subject}.")
    if scene:
        parts.append(f"Setting: {scene}.")
    if activity:
        parts.append(f"Activity: {activity}.")
    if lighting:
        parts.append(f"Lighting: {lighting}.")
    if composition:
        parts.append(f"Spatial arrangement: {composition}.")
    prompt = " ".join(parts)
    lowered = prompt.lower()
    matched = [term for term in FORBIDDEN_PROMPT_TERMS if term in lowered]
    if matched:
        raise ValueError(f"prompt contains forbidden metadata terms: {matched}")
    return prompt


def _prompt_variants(
    cluster: Mapping[str, Any],
    reviewed_summary: str,
    overrides: Mapping[str, Any],
    *,
    count: int,
    plan_id: str,
) -> list[str]:
    components: dict[str, list[str]] = {}
    for field in CONTENT_FIELDS:
        source = overrides[field] if field in overrides else cluster.get(field, [])
        components[field] = _clean_components(source)
    if not components["scene_types"]:
        components["scene_types"] = ["the described environment"]
    if not components["main_subjects"]:
        components["main_subjects"] = ["the described visible subjects"]
    for optional in ("activities", "lighting", "composition"):
        if not components[optional]:
            components[optional] = [""]

    combinations = list(
        itertools.product(
            components["scene_types"],
            components["main_subjects"],
            components["activities"],
            components["lighting"],
            components["composition"],
        )
    )
    combinations.sort(
        key=lambda items: hashlib.sha256(
            (plan_id + "|" + "|".join(items)).encode("utf-8")
        ).hexdigest()
    )
    prompts: list[str] = []
    seen: set[str] = set()
    for scene, subject, activity, lighting, composition in combinations:
        prompt = _prompt_text(
            reviewed_summary,
            scene=scene,
            subject=subject,
            activity=activity,
            lighting=lighting,
            composition=composition,
        )
        if prompt not in seen:
            prompts.append(prompt)
            seen.add(prompt)
        if len(prompts) == count:
            break
    if len(prompts) != count:
        raise ValueError(
            f"cluster {cluster['cluster_id']} yields {len(prompts)} unique prompts, "
            f"expected {count}"
        )
    return prompts


def _family_owners(
    family_ids: Sequence[str],
    split_counts: Mapping[str, Any],
    *,
    key: str,
) -> dict[str, str]:
    expected = set(ALLOWED_SPLITS)
    if set(split_counts) != expected:
        raise ValueError("prompt family split counts must cover train/validation/test")
    counts = {split: int(split_counts[split]) for split in ALLOWED_SPLITS}
    if any(value < 1 for value in counts.values()):
        raise ValueError("each split must own at least one prompt family")
    if sum(counts.values()) != len(family_ids):
        raise ValueError("prompt family split counts do not match family count")
    ordered = _hash_order(family_ids, key)
    owners: dict[str, str] = {}
    cursor = 0
    for split in ("validation", "test", "train"):
        for family_id in ordered[cursor : cursor + counts[split]]:
            owners[family_id] = split
        cursor += counts[split]
    if len(owners) != len(family_ids):
        raise AssertionError("prompt family ownership allocation is incomplete")
    return owners


def _load_generator_contract(
    registry_path: Path, generator_ids: Sequence[str]
) -> tuple[list[dict[str, Any]], str]:
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    if not isinstance(registry, list):
        raise ValueError("generator registry is not a JSON array")
    by_id = {str(row.get("generator_id")): row for row in registry}
    if len(by_id) != len(registry):
        raise ValueError("generator registry has duplicate IDs")
    missing = sorted(set(generator_ids) - set(by_id))
    if missing:
        raise ValueError(f"generator registry is missing IDs: {missing}")
    records: list[dict[str, Any]] = []
    for generator_id in generator_ids:
        source = by_id[generator_id]
        if source.get("role_bucket") != "production_pool":
            raise ValueError(f"generator is not in production_pool: {generator_id}")
        if source.get("seed_control_level") != "fully_reproducible":
            raise ValueError(f"generator lacks full seed control: {generator_id}")
        records.append(
            {
                "generator_id": generator_id,
                "model_code": source["model_code"],
                "provider_name": source["provider_name"],
                "model_family": source["model_family"],
                "model_release_label": source["model_release_label"],
                "pipeline_class": source["pipeline_class"],
                "prompt_routing_profile": source["prompt_routing_profile"],
                "default_generation": source["default_generation"],
                "torch_dtype": source["torch_dtype"],
                "supports_negative_prompt": source["supports_negative_prompt"],
                "rights_snapshot_ref": source["rights_snapshot_ref"],
                "redistribution_status": source["redistribution_status"],
                "registry_record_sha256": canonical_sha256(source),
            }
        )
    return records, sha256_file(registry_path)


def _output_record(path: Path) -> dict[str, Any]:
    return {
        "path": path.name,
        "size_bytes": path.stat().st_size,
        "sha256": sha256_file(path),
    }


def _validate_input_binding(
    path: Path, expected_sha256: str, description: str
) -> str:
    observed = sha256_file(path)
    if observed != expected_sha256:
        raise ValueError(
            f"{description} SHA-256 differs: observed={observed} expected={expected_sha256}"
        )
    return observed


def build_generation_readiness_bundle(
    assignments_path: Path,
    catalog_path: Path,
    review_sheets_dir: Path,
    config_path: Path,
    generator_registry_path: Path,
    output_dir: Path,
) -> dict[str, Any]:
    config = _read_json_object(config_path)
    if config.get("schema_version") != READINESS_CONFIG_SCHEMA:
        raise ValueError("generation readiness config schema differs")
    plan_id = str(config["readiness_plan_id"])
    expected_clusters = int(config["expected_clusters"])
    assignment_sha256 = _validate_input_binding(
        assignments_path,
        str(config["input_binding"]["assignments_sha256"]),
        "semantic assignments",
    )
    catalog_sha256 = _validate_input_binding(
        catalog_path,
        str(config["input_binding"]["catalog_sha256"]),
        "semantic review catalog",
    )

    assignments = read_jsonl(assignments_path)
    if not assignments:
        raise ValueError("semantic assignments are empty")
    if any(row.get("schema_version") != ASSIGNMENT_SCHEMA for row in assignments):
        raise ValueError("semantic assignment schema differs")
    roots = [str(row.get("lineage_root_id") or "") for row in assignments]
    if any(not root for root in roots) or len(set(roots)) != len(roots):
        raise ValueError("semantic assignments have missing or duplicate lineage roots")
    if any(str(row.get("split")) not in ALLOWED_SPLITS for row in assignments):
        raise ValueError("semantic assignments contain an unsupported split")

    catalog = _read_json_object(catalog_path)
    if catalog.get("schema_version") != CATALOG_SCHEMA:
        raise ValueError("semantic catalog schema differs")
    cluster_rows = catalog.get("clusters")
    if not isinstance(cluster_rows, list):
        raise ValueError("semantic catalog has no cluster list")
    clusters = {int(row["cluster_id"]): row for row in cluster_rows}
    expected_ids = set(range(expected_clusters))
    if set(clusters) != expected_ids:
        raise ValueError("semantic catalog cluster coverage differs")
    assignment_ids = {int(row["cluster_id"]) for row in assignments}
    if assignment_ids != expected_ids:
        raise ValueError("semantic assignment cluster coverage differs")

    reviewed = config.get("reviewed_summaries")
    if not isinstance(reviewed, list) or len(reviewed) != expected_clusters:
        raise ValueError("reviewed summaries do not cover every cluster")
    reviewed_summaries = {int(row["cluster_id"]): row for row in reviewed}
    if set(reviewed_summaries) != expected_ids:
        raise ValueError("reviewed summary cluster IDs differ")

    sheet_paths = sorted(review_sheets_dir.glob("clusters-*.png"))
    expected_sheet_count = (expected_clusters + 3) // 4
    if len(sheet_paths) != expected_sheet_count:
        raise ValueError(
            f"manual review sheet count differs: {len(sheet_paths)} != {expected_sheet_count}"
        )
    sheet_hashes = {path.name: sha256_file(path) for path in sheet_paths}
    overrides = {
        int(cluster_id): value
        for cluster_id, value in config.get("prompt_component_overrides", {}).items()
    }
    unknown_overrides = sorted(set(overrides) - expected_ids)
    if unknown_overrides:
        raise ValueError(f"prompt overrides have unknown clusters: {unknown_overrides}")

    generator_ids = [str(value) for value in config["generator_ids"]]
    if len(set(generator_ids)) != len(generator_ids) or not generator_ids:
        raise ValueError("generator IDs are empty or duplicated")
    generator_records, generator_registry_sha256 = _load_generator_contract(
        generator_registry_path, generator_ids
    )

    family_count = int(config["prompt_family_count_per_cluster"])
    split_family_counts = config["prompt_family_split_counts"]
    manual_rows: list[dict[str, Any]] = []
    family_rows: list[dict[str, Any]] = []
    families_by_cluster_split: dict[tuple[int, str], list[str]] = defaultdict(list)
    family_by_id: dict[str, dict[str, Any]] = {}
    review_notes = {
        int(cluster_id): str(note)
        for cluster_id, note in config.get("review_notes", {}).items()
    }

    for cluster_id in range(expected_clusters):
        cluster = clusters[cluster_id]
        review = reviewed_summaries[cluster_id]
        machine_summary = str(cluster["semantic_summary"])
        if str(review["machine_summary"]) != machine_summary:
            raise ValueError(f"machine summary binding differs for cluster {cluster_id}")
        reviewed_summary = " ".join(str(review["reviewed_summary"]).split())
        if not reviewed_summary:
            raise ValueError(f"reviewed summary is empty for cluster {cluster_id}")
        sheet_name = f"clusters-{cluster_id // 4 * 4:02d}-{cluster_id // 4 * 4 + 3:02d}.png"
        if sheet_name not in sheet_hashes:
            raise ValueError(f"manual review sheet is missing for cluster {cluster_id}")
        decision = (
            "confirmed_as_written"
            if reviewed_summary.rstrip(".") == machine_summary.rstrip(".")
            else "confirmed_with_prompt_safe_rewrite"
        )
        manual_rows.append(
            {
                "schema_version": MANUAL_REVIEW_SCHEMA,
                "review_plan_id": plan_id,
                "cluster_id": cluster_id,
                "machine_summary": machine_summary,
                "reviewed_summary": reviewed_summary,
                "decision": decision,
                "review_mode": "manual_visual_contact_sheet_inspection",
                "review_actor": "codex_agent_interactive_visual_audit",
                "review_sheet": sheet_name,
                "review_sheet_sha256": sheet_hashes[sheet_name],
                "representative_images_inspected": int(cluster["review_image_count"]),
                "machine_flags_retained": cluster.get("human_review_flags", []),
                "review_note": review_notes.get(
                    cluster_id,
                    "Representative images support the reviewed cluster-level abstraction.",
                ),
                "prompt_use_authorized": True,
                "source_image_conditioning_authorized": False,
            }
        )

        family_ids = [
            f"rf-k64-c{cluster_id:02d}-f{family_index:02d}"
            for family_index in range(family_count)
        ]
        owners = _family_owners(
            family_ids,
            split_family_counts,
            key=f"{plan_id}|cluster={cluster_id}|family-owner",
        )
        prompts = _prompt_variants(
            cluster,
            reviewed_summary,
            overrides.get(cluster_id, {}),
            count=family_count,
            plan_id=f"{plan_id}|cluster={cluster_id}",
        )
        for family_index, (family_id, prompt) in enumerate(zip(family_ids, prompts)):
            split = owners[family_id]
            row = {
                "schema_version": PROMPT_FAMILY_SCHEMA,
                "readiness_plan_id": plan_id,
                "prompt_family_id": family_id,
                "cluster_id": cluster_id,
                "family_index": family_index,
                "owner_split": split,
                "reviewed_summary": reviewed_summary,
                "prompt_language": "en",
                "prompt_text": prompt,
                "prompt_text_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
                "prompt_role": "content_only_semantic_alignment",
                "source_image_ids_in_prompt": 0,
                "source_metadata_fields_in_prompt": 0,
                "generation_prompt_eligible": True,
            }
            family_rows.append(row)
            family_by_id[family_id] = row
            families_by_cluster_split[(cluster_id, split)].append(family_id)

    counts: Counter[tuple[int, str, str]] = Counter()
    for row in assignments:
        counts[(int(row["cluster_id"]), str(row["split"]), str(row["dataset_id"]))] += 1
    observed_sources = sorted({source for _, _, source in counts})
    if observed_sources != ["fivek", "raise"]:
        raise ValueError(f"semantic target sources differ: {observed_sources}")

    generator_quotas: dict[tuple[int, str, str], int] = {}
    for split in ALLOWED_SPLITS:
        running = Counter({generator_id: 0 for generator_id in generator_ids})
        for cluster_id in range(expected_clusters):
            quota = sum(
                counts[(cluster_id, split, source)] for source in observed_sources
            )
            base, remainder = divmod(quota, len(generator_ids))
            for generator_id in generator_ids:
                generator_quotas[(cluster_id, split, generator_id)] = base
                running[generator_id] += base
            remainder_order = sorted(
                generator_ids,
                key=lambda generator_id: (
                    running[generator_id],
                    hashlib.sha256(
                        (
                            f"{plan_id}|cluster={cluster_id}|split={split}|"
                            f"generator-remainder|{generator_id}"
                        ).encode("utf-8")
                    ).hexdigest(),
                    generator_id,
                ),
            )
            for generator_id in remainder_order[:remainder]:
                generator_quotas[(cluster_id, split, generator_id)] += 1
                running[generator_id] += 1
        if max(running.values()) - min(running.values()) > 1:
            raise AssertionError("global per-split generator allocation is imbalanced")

    quota_rows: list[dict[str, Any]] = []
    task_rows: list[dict[str, Any]] = []
    seed_owners: dict[int, str] = {}
    generator_totals: Counter[tuple[str, str]] = Counter()
    family_task_totals: Counter[str] = Counter()
    total_assignments = len(assignments)

    for cluster_id in range(expected_clusters):
        split_quotas = {
            split: sum(counts[(cluster_id, split, source)] for source in observed_sources)
            for split in ALLOWED_SPLITS
        }
        source_quotas = {
            source: sum(counts[(cluster_id, split, source)] for split in ALLOWED_SPLITS)
            for source in observed_sources
        }
        quota_rows.append(
            {
                "cluster_id": cluster_id,
                "reviewed_summary": reviewed_summaries[cluster_id]["reviewed_summary"],
                "target_count": sum(split_quotas.values()),
                "target_share": sum(split_quotas.values()) / total_assignments,
                "split_quotas": split_quotas,
                "source_diagnostic_counts": source_quotas,
                "source_split_diagnostic_counts": {
                    source: {
                        split: counts[(cluster_id, split, source)]
                        for split in ALLOWED_SPLITS
                    }
                    for source in observed_sources
                },
                "rounding_applied": False,
            }
        )
        for split in ALLOWED_SPLITS:
            quota = split_quotas[split]
            family_ids = families_by_cluster_split[(cluster_id, split)]
            family_sequence = _balanced_sequence(
                family_ids,
                quota,
                f"{plan_id}|cluster={cluster_id}|split={split}|families",
            )
            generator_sequence = _sequence_from_quotas(
                {
                    generator_id: generator_quotas[
                        (cluster_id, split, generator_id)
                    ]
                    for generator_id in generator_ids
                },
                f"{plan_id}|cluster={cluster_id}|split={split}|generators",
            )
            for ordinal, (family_id, generator_id) in enumerate(
                zip(family_sequence, generator_sequence)
            ):
                task_id = f"rf-k64-c{cluster_id:02d}-{split}-{ordinal:06d}"
                seed_input = f"{plan_id}|{generator_id}|{family_id}|{ordinal}"
                seed_digest = hashlib.sha256(seed_input.encode("utf-8")).hexdigest()
                seed = int(seed_digest[:8], 16)
                previous = seed_owners.get(seed)
                if previous is not None:
                    raise ValueError(
                        f"uint32 seed collision between {previous} and {task_id}: {seed}"
                    )
                seed_owners[seed] = task_id
                family = family_by_id[family_id]
                task_rows.append(
                    {
                        "schema_version": GENERATION_TASK_SCHEMA,
                        "readiness_plan_id": plan_id,
                        "generation_task_id": task_id,
                        "generation_lineage_root_id": f"genroot:{task_id}",
                        "cluster_id": cluster_id,
                        "split": split,
                        "cluster_split_ordinal": ordinal,
                        "generator_id": generator_id,
                        "prompt_family_id": family_id,
                        "prompt_text": family["prompt_text"],
                        "prompt_text_sha256": family["prompt_text_sha256"],
                        "seed_uint32": seed,
                        "seed_derivation_sha256": seed_digest,
                        "seed_derivation_input_fields": [
                            "readiness_plan_id",
                            "generator_id",
                            "prompt_family_id",
                            "cluster_split_ordinal",
                        ],
                        "attempt": 1,
                        "execution_status": "planned_not_authorized",
                    }
                )
                generator_totals[(split, generator_id)] += 1
                family_task_totals[family_id] += 1

    split_totals = {
        split: sum(
            counts[(cluster_id, split, source)]
            for cluster_id in range(expected_clusters)
            for source in observed_sources
        )
        for split in ALLOWED_SPLITS
    }
    if len(task_rows) != total_assignments or sum(split_totals.values()) != total_assignments:
        raise AssertionError("generated task quotas do not match semantic assignments")
    for family in family_rows:
        family["task_quota"] = family_task_totals[family["prompt_family_id"]]
    for cluster_id in range(expected_clusters):
        for split in ALLOWED_SPLITS:
            values = [
                sum(
                    1
                    for task in task_rows
                    if task["cluster_id"] == cluster_id
                    and task["split"] == split
                    and task["generator_id"] == generator_id
                )
                for generator_id in generator_ids
            ]
            if max(values) - min(values) > 1:
                raise AssertionError("per-cluster generator allocation is imbalanced")
    family_splits: dict[str, set[str]] = defaultdict(set)
    for task in task_rows:
        family_splits[task["prompt_family_id"]].add(task["split"])
    if any(len(splits) != 1 for splits in family_splits.values()):
        raise AssertionError("a prompt family crosses splits")

    target = {
        "schema_version": SEMANTIC_TARGET_SCHEMA,
        "readiness_plan_id": plan_id,
        "status": "exact_candidate_conditional_on_external_ood_policy",
        "target_basis": "empirical_pooled_raise_fivek_semantic_unit_distribution",
        "target_total": total_assignments,
        "integerization_method": "identity_from_exact_camera_assignment_counts",
        "rounding_applied": False,
        "source_sampling_interpretation": "each frozen RAISE/FiveK semantic unit appears once",
        "split_totals": split_totals,
        "source_diagnostic_totals": {
            source: sum(
                counts[(cluster_id, split, source)]
                for cluster_id in range(expected_clusters)
                for split in ALLOWED_SPLITS
            )
            for source in observed_sources
        },
        "clusters": quota_rows,
        "equal_source_mixture_role": "diagnostic_alternative_not_default_target",
        "execution_authorized": False,
    }

    contract = {
        "schema_version": GENERATION_CONTRACT_SCHEMA,
        "readiness_plan_id": plan_id,
        "status": "frozen_dry_run_contract_execution_not_authorized",
        "evaluation_policy_assumption": config["evaluation_policy_assumption"],
        "policy_invalidation_rule": (
            "If VISION becomes the sole final test, all split-conditioned test quotas and "
            "test tasks in this bundle are invalid and must be recomputed after VISION is "
            "embedded and assigned without fitting new centers."
        ),
        "semantic_target": {
            "basis": target["target_basis"],
            "target_total": total_assignments,
            "split_totals": split_totals,
            "rounding_applied": False,
        },
        "prompt_family_policy": {
            "families_per_cluster": family_count,
            "family_split_counts": {
                split: int(split_family_counts[split]) for split in ALLOWED_SPLITS
            },
            "ownership_assignment": "SHA256-ranked deterministic allocation per cluster",
            "generic_semantic_overlap_across_splits": True,
            "concrete_prompt_family_cross_split": False,
            "source_image_or_caption_conditioning": False,
            "dataset_device_isp_wb_split_metadata_in_prompts": False,
        },
        "generator_policy": {
            "allocation": (
                "equal-share integer allocation with deterministic SHA256-rotated "
                "remainder order for every cluster/split"
            ),
            "maximum_within_cluster_split_count_difference": 1,
            "generator_registry_path": str(generator_registry_path.resolve()),
            "generator_registry_sha256": generator_registry_sha256,
            "generators": generator_records,
            "model_weight_gate": (
                "Before execution, record and verify a content manifest SHA256 for every "
                "resolved local model snapshot; registry identity alone is not sufficient."
            ),
        },
        "seed_policy": {
            "type": "uint32_sha256_prefix",
            "formula": (
                "uint32(SHA256(readiness_plan_id|generator_id|prompt_family_id|"
                "cluster_split_ordinal)[:8])"
            ),
            "collision_policy": "builder fails; no implicit salting or replacement",
            "observed_seed_collisions": 0,
        },
        "retry_policy": {
            "runtime_failure": (
                "keep generation_task_id, generator_id, prompt, seed, split, and lineage "
                "root fixed; increment attempt only"
            ),
            "deterministic_quality_failure": (
                "mark the task unresolved; do not silently resample a new seed or move "
                "quota across prompt families, generators, clusters, or splits"
            ),
        },
        "lineage_policy": {
            "task_is_generation_root": True,
            "same_prompt_family_seed_lineage_cross_split": False,
            "all_retries_inherit_task_split": True,
            "all_raw_to_rgb_and_postprocessing_descendants_inherit_task_split": True,
            "all_crops_augmentations_and_reencodes_inherit_task_split": True,
            "descendant_split_mutation": "forbidden",
        },
        "execution_authorized": False,
    }

    output_parent = output_dir.parent
    output_parent.mkdir(parents=True, exist_ok=True)
    if output_dir.exists():
        raise FileExistsError(f"generation readiness output already exists: {output_dir}")
    staging = Path(tempfile.mkdtemp(prefix=f".{output_dir.name}.staging-", dir=output_parent))
    try:
        output_paths = {
            "manual_review": staging / "manual_visual_review_ledger.jsonl",
            "semantic_target": staging / "semantic_target_quotas.json",
            "prompt_families": staging / "prompt_families.jsonl",
            "generation_tasks": staging / "generation_tasks.dry_run.jsonl",
            "generation_contract": staging / "generation_contract.json",
        }
        write_jsonl(output_paths["manual_review"], manual_rows)
        write_json(output_paths["semantic_target"], target)
        write_jsonl(output_paths["prompt_families"], family_rows)
        write_jsonl(output_paths["generation_tasks"], task_rows)
        write_json(output_paths["generation_contract"], contract)
        outputs = {
            name: _output_record(path) for name, path in output_paths.items()
        }
        input_binding = {
            "semantic_assignments_path": str(assignments_path.resolve()),
            "semantic_assignments_sha256": assignment_sha256,
            "semantic_catalog_path": str(catalog_path.resolve()),
            "semantic_catalog_sha256": catalog_sha256,
            "readiness_config_path": str(config_path.resolve()),
            "readiness_config_sha256": sha256_file(config_path),
            "generator_registry_path": str(generator_registry_path.resolve()),
            "generator_registry_sha256": generator_registry_sha256,
            "manual_review_sheet_sha256": dict(sorted(sheet_hashes.items())),
        }
        fingerprint = canonical_sha256(
            {
                "schema_version": GENERATION_READINESS_BUNDLE_SCHEMA,
                "readiness_plan_id": plan_id,
                "input_binding": input_binding,
                "outputs": outputs,
            }
        )
        bundle = {
            "schema_version": GENERATION_READINESS_BUNDLE_SCHEMA,
            "readiness_plan_id": plan_id,
            "status": "complete_candidate_execution_not_authorized",
            "input_binding": input_binding,
            "counts": {
                "clusters": expected_clusters,
                "manual_review_decisions": len(manual_rows),
                "prompt_families": len(family_rows),
                "generation_tasks": len(task_rows),
                "unique_seeds": len(seed_owners),
                "split_tasks": split_totals,
                "generator_split_tasks": {
                    split: {
                        generator_id: generator_totals[(split, generator_id)]
                        for generator_id in generator_ids
                    }
                    for split in ALLOWED_SPLITS
                },
            },
            "evaluation_policy_assumption": config["evaluation_policy_assumption"],
            "outputs": outputs,
            "output_fingerprint_sha256": fingerprint,
            "execution_authorized": False,
        }
        write_json(staging / "bundle_manifest.json", bundle)
        staging.rename(output_dir)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return bundle
