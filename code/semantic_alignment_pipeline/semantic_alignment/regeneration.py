from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from .io import read_jsonl, write_json, write_jsonl
from .manifests import _flow_allocation, _largest_remainder_counts


def prepare_current_caption_anchors(
    representative_manifest_path: Path,
    output_path: Path,
    *,
    reference_count: int = 7844,
    expected_clusters: int = 64,
    representatives_per_cluster: int = 3,
    embedding_space_label: str = "Qwen3-VL-Embedding-2B detector-ready JPEG",
    cluster_seed: int = 20260720,
) -> dict[str, Any]:
    """Expand grouped detector-facing cluster representatives for captioning."""
    if reference_count < 1:
        raise ValueError("reference_count must be positive")
    if expected_clusters < 1 or representatives_per_cluster < 1:
        raise ValueError("expected clusters and representatives must be positive")
    summaries = read_jsonl(representative_manifest_path)
    by_cluster = {int(row["cluster_id"]): row for row in summaries}
    if len(by_cluster) != len(summaries):
        raise ValueError("representative manifest contains duplicate cluster IDs")
    expected = set(range(expected_clusters))
    if set(by_cluster) != expected:
        raise ValueError(
            "representative cluster mismatch: "
            f"missing={sorted(expected - set(by_cluster))}, "
            f"extra={sorted(set(by_cluster) - expected)}"
        )

    anchors: list[dict[str, Any]] = []
    for cluster_id in sorted(by_cluster):
        summary = by_cluster[cluster_id]
        representatives = list(summary.get("representatives") or [])
        if len(representatives) < representatives_per_cluster:
            raise ValueError(
                f"cluster {cluster_id} has {len(representatives)} representatives; "
                f"expected at least {representatives_per_cluster}"
            )
        representatives.sort(
            key=lambda row: (
                -float(row.get("cluster_similarity") or 0.0),
                str(row["image_id"]),
            )
        )
        for rank, representative in enumerate(
            representatives[:representatives_per_cluster], start=1
        ):
            anchors.append(
                {
                    "caption_anchor_id": (
                        f"raise-detector-c{cluster_id:02d}-a{rank:03d}"
                    ),
                    "cluster_id": cluster_id,
                    "cluster_target_count": int(
                        summary.get("desired_generated_count") or 0
                    ),
                    "cluster_target_share": float(summary.get("target_share") or 0.0),
                    "image_id": str(representative["image_id"]),
                    "image_path": str(representative["image_path"]),
                    "width": representative.get("width"),
                    "height": representative.get("height"),
                    "native_tags": representative.get("native_tags") or [],
                    "cluster_similarity": float(
                        representative.get("cluster_similarity") or 0.0
                    ),
                    "semantic_reference_dataset": "RAISE",
                    "semantic_reference_count": reference_count,
                    "semantic_embedding_space": embedding_space_label,
                    "semantic_cluster_count": expected_clusters,
                    "semantic_cluster_seed": cluster_seed,
                    "semantic_anchor_policy": (
                        "detector_cluster_center_top_"
                        f"{representatives_per_cluster}"
                    ),
                }
            )
    write_jsonl(output_path, anchors)
    return {
        "records": len(anchors),
        "clusters": len(by_cluster),
        "representatives_per_cluster": representatives_per_cluster,
        "reference_count": reference_count,
        "output": str(output_path),
    }


def _coverage_quota(weights: dict[int, int], total: int) -> dict[int, int]:
    positive = {key: value for key, value in weights.items() if value > 0}
    if total >= len(positive):
        remainder = total - len(positive)
        extra = (
            _largest_remainder_counts(positive, remainder)
            if remainder
            else {key: 0 for key in positive}
        )
        return {key: 1 + extra[key] for key in positive}
    return _largest_remainder_counts(positive, total)


def _balanced_category_allocation(
    cluster_quota: dict[int, int],
    generator_quota: dict[str, int],
) -> dict[tuple[int, str], int]:
    generators = sorted(generator_quota)
    if sum(cluster_quota.values()) != sum(generator_quota.values()):
        raise ValueError("cluster and generator category quotas differ")
    base: dict[tuple[int, str], int] = {}
    remaining_cluster: dict[int, int] = {}
    remaining_generator = dict(generator_quota)
    for cluster, quota in sorted(cluster_quota.items()):
        per_generator = quota // len(generators)
        remaining_cluster[cluster] = quota - per_generator * len(generators)
        for generator in generators:
            if per_generator:
                base[(cluster, generator)] = per_generator
                remaining_generator[generator] -= per_generator
    if any(value < 0 for value in remaining_generator.values()):
        raise ValueError("balanced preallocation exceeded a generator quota")
    residual_total = sum(remaining_cluster.values())
    if residual_total:
        residual = _flow_allocation(
            remaining_cluster,
            remaining_generator,
            {
                (cluster, generator): 1
                for cluster, quota in remaining_cluster.items()
                if quota
                for generator in generators
            },
        )
        for key, value in residual.items():
            base[key] = base.get(key, 0) + value
    return base


def _stable_digest(*parts: object, length: int = 16) -> str:
    payload = "\x1f".join(map(str, parts)).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:length]


def _stable_seed(*parts: object) -> int:
    return int(_stable_digest(*parts, length=8), 16) & 0x7FFFFFFF


def _effective_routes(
    profile: str,
    *,
    short: str,
    full: str,
    negative: str,
) -> dict[str, str | None]:
    if profile == "clip_t5_english":
        return {
            "effective_prompt_text": short,
            "effective_prompt_2": full,
            "effective_prompt_3": None,
            "effective_negative_prompt_text": None,
            "effective_negative_prompt_2": None,
            "effective_negative_prompt_3": None,
        }
    if profile == "dual_clip_t5_english":
        return {
            "effective_prompt_text": short,
            "effective_prompt_2": short,
            "effective_prompt_3": full,
            "effective_negative_prompt_text": negative,
            "effective_negative_prompt_2": negative,
            "effective_negative_prompt_3": negative,
        }
    return {
        "effective_prompt_text": full,
        "effective_prompt_2": None,
        "effective_prompt_3": None,
        "effective_negative_prompt_text": negative,
        "effective_negative_prompt_2": None,
        "effective_negative_prompt_3": None,
    }


def build_full_regeneration_tasks(
    prompts_path: Path,
    routes_path: Path,
    category_map_path: Path,
    quota_config_path: Path,
    plan_config_path: Path,
    generator_templates_path: Path,
    output_path: Path,
    report_dir: Path,
) -> dict[str, Any]:
    """Construct a deterministic full-regeneration task manifest."""
    prompts = read_jsonl(prompts_path)
    if not prompts:
        raise ValueError("prompt catalog is empty")
    routes_document = json.loads(routes_path.read_text(encoding="utf-8"))
    routes = routes_document["routes"]
    category_map = json.loads(category_map_path.read_text(encoding="utf-8"))
    quota = json.loads(quota_config_path.read_text(encoding="utf-8"))
    plan = json.loads(plan_config_path.read_text(encoding="utf-8"))
    templates = read_jsonl(generator_templates_path)

    cluster_to_category = {
        int(row["cluster_id"]): row["category_id"]
        for row in category_map["clusters"]
    }
    cluster_weights = {
        int(row["cluster_id"]): int(row["raise_count"])
        for row in quota["cluster_guidance"]
    }
    prompt_by_cluster: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for prompt in prompts:
        cluster = int(prompt["semantic_cluster_id"])
        if cluster not in cluster_to_category:
            raise ValueError(f"prompt references unknown cluster {cluster}")
        if prompt["prompt_variant_id"] not in routes:
            raise ValueError(
                f"prompt route is missing for {prompt['prompt_variant_id']}"
            )
        prompt_by_cluster[cluster].append(prompt)
    missing_prompts = sorted(set(cluster_to_category) - set(prompt_by_cluster))
    if missing_prompts:
        raise ValueError(f"clusters lack prompts: {missing_prompts}")
    for values in prompt_by_cluster.values():
        values.sort(key=lambda row: str(row["prompt_variant_id"]))

    template_by_generator: dict[str, dict[str, Any]] = {}
    for template in templates:
        template_by_generator.setdefault(str(template["generator_id"]), template)
    generator_targets = plan["generator_category_targets"]
    generators = sorted(generator_targets)
    if set(template_by_generator) != set(generators):
        raise ValueError(
            "generator template mismatch: "
            f"missing={sorted(set(generators) - set(template_by_generator))}, "
            f"extra={sorted(set(template_by_generator) - set(generators))}"
        )
    category_targets = {
        str(key): int(value) for key, value in plan["category_targets"].items()
    }
    for category, target in category_targets.items():
        actual = sum(int(generator_targets[g][category]) for g in generators)
        if actual != target:
            raise ValueError(
                f"generator category target mismatch for {category}: {actual} != {target}"
            )
    target_total = sum(category_targets.values())
    if target_total != int(plan["output_policy"]["target_t2i_records"]):
        raise ValueError("plan category targets do not match target T2I records")

    allocation: dict[tuple[int, str], int] = {}
    planned_cluster_quotas: dict[int, int] = {}
    for category, category_target in sorted(category_targets.items()):
        category_clusters = {
            cluster: cluster_weights[cluster]
            for cluster, mapped_category in cluster_to_category.items()
            if mapped_category == category
        }
        if not category_clusters:
            raise ValueError(f"category {category} has no mapped clusters")
        cluster_quota = _coverage_quota(category_clusters, category_target)
        planned_cluster_quotas.update(cluster_quota)
        category_allocation = _balanced_category_allocation(
            cluster_quota,
            {
                generator: int(generator_targets[generator][category])
                for generator in generators
            },
        )
        allocation.update(category_allocation)

    prompt_usage: Counter[tuple[str, str]] = Counter()
    prompt_offset_by_cluster: Counter[int] = Counter()
    tasks: list[dict[str, Any]] = []
    sequence_by_generator: Counter[str] = Counter()
    plan_id = str(plan["plan_id"])
    negative_override = str(
        plan.get("generation_policy", {}).get("canonical_negative_prompt_text")
        or ""
    )
    for (cluster, generator), count in sorted(
        allocation.items(), key=lambda item: (item[0][1], item[0][0])
    ):
        category = cluster_to_category[cluster]
        cluster_prompts = prompt_by_cluster[cluster]
        template = template_by_generator[generator]
        profile = str(template.get("prompt_routing_profile") or "native_single")
        for _ in range(count):
            prompt = cluster_prompts[
                prompt_offset_by_cluster[cluster] % len(cluster_prompts)
            ]
            prompt_offset_by_cluster[cluster] += 1
            prompt_group = str(prompt["prompt_group_id"])
            usage_key = (generator, prompt_group)
            prompt_usage[usage_key] += 1
            seed_index = prompt_usage[usage_key]
            sequence_by_generator[generator] += 1
            sequence = sequence_by_generator[generator]
            generator_slug = generator.removeprefix("gen_").removesuffix("_001")
            task_id = f"air_v2_{generator_slug}_{sequence:08d}"
            route = routes[prompt["prompt_variant_id"]]
            full = str(route["prompt_en_full"])
            short = str(route["prompt_en_short"])
            negative = negative_override or str(route["negative_prompt_en_full"])
            request_hash = _stable_digest(plan_id, generator, prompt_group, length=12)
            seed = _stable_seed(plan_id, generator, prompt_group, seed_index)
            task = dict(template)
            for key, value in prompt.items():
                if key != "generator_ids":
                    task[key] = value
            task.update(
                {
                    "task_schema_version": "ai_root_generation_task_v1",
                    "task_id": task_id,
                    "sample_id": task_id,
                    "generation_request_id": (
                        f"genreq_v2_{generator_slug}_{sequence:08d}"
                    ),
                    "request_group_id": (
                        f"reqgrp_v2_{generator_slug}_{request_hash}"
                    ),
                    "candidate_index_in_request": 1,
                    "generator_id": generator,
                    "generator_ids": generators,
                    "prompt_catalog_id": prompt["prompt_catalog_id"],
                    "prompt_route_catalog_id": routes_document["route_catalog_id"],
                    "prompt_route_hash": (
                        "sha256:"
                        + hashlib.sha256(
                            json.dumps(
                                route,
                                ensure_ascii=False,
                                sort_keys=True,
                                separators=(",", ":"),
                            ).encode("utf-8")
                        ).hexdigest()
                    ),
                    "canonical_prompt_text": full,
                    "prompt_text": full,
                    "canonical_negative_prompt_text": negative,
                    "negative_prompt_text": negative,
                    "semantic_category_id": category,
                    "semantic_reference_count": 7844,
                    "plan_id": plan_id,
                    "task_plan_role": "full_regeneration_v2",
                    "collection_bucket": "production_pool",
                    "role_bucket": "production_pool",
                    "execution_status": "mandatory",
                    "seed": seed,
                    "seed_index_in_group": seed_index,
                    "seed_group_id": (
                        f"sgrp_v2_{generator_slug}_{request_hash}"
                    ),
                    "seed_policy": "deterministic_prompt_seed_v2",
                    "seed_control_level": "fully_reproducible",
                    "width": int(prompt["requested_resolution"][0]),
                    "height": int(prompt["requested_resolution"][1]),
                    **_effective_routes(
                        profile, short=short, full=full, negative=negative
                    ),
                }
            )
            tasks.append(task)

    tasks.sort(key=lambda row: (str(row["generator_id"]), str(row["task_id"])))
    if len(tasks) != target_total:
        raise AssertionError(f"built {len(tasks)} tasks; expected {target_total}")
    identifiers = [str(row["task_id"]) for row in tasks]
    requests = [str(row["generation_request_id"]) for row in tasks]
    if len(set(identifiers)) != len(tasks) or len(set(requests)) != len(tasks):
        raise AssertionError("task or generation request identifiers are not unique")

    category_counts = Counter(str(row["semantic_category_id"]) for row in tasks)
    generator_counts = Counter(str(row["generator_id"]) for row in tasks)
    cluster_counts = Counter(int(row["semantic_cluster_id"]) for row in tasks)
    catalog_prompt_groups = {str(row["prompt_group_id"]) for row in prompts}
    used_prompt_groups = {str(row["prompt_group_id"]) for row in tasks}
    unused_prompt_groups = sorted(catalog_prompt_groups - used_prompt_groups)
    cell_counts = Counter(
        (str(row["generator_id"]), str(row["semantic_category_id"]))
        for row in tasks
    )
    if dict(category_counts) != category_targets:
        raise AssertionError("task category counts do not match the plan")
    for generator in generators:
        expected_total = sum(int(v) for v in generator_targets[generator].values())
        if generator_counts[generator] != expected_total:
            raise AssertionError(f"generator count mismatch for {generator}")
        for category, expected_count in generator_targets[generator].items():
            if cell_counts[(generator, category)] != int(expected_count):
                raise AssertionError(
                    f"cell count mismatch for {generator} × {category}"
                )
    if dict(cluster_counts) != planned_cluster_quotas:
        raise AssertionError("task cluster counts do not match planned guidance")

    write_jsonl(output_path, tasks)
    report_dir.mkdir(parents=True, exist_ok=True)
    report = {
        "schema_version": "raise_t2i_full_regeneration_task_report_v2",
        "plan_id": plan_id,
        "records": len(tasks),
        "unique_task_ids": len(set(identifiers)),
        "unique_generation_request_ids": len(set(requests)),
        "catalog_prompt_groups": len(catalog_prompt_groups),
        "unique_prompt_groups": len(used_prompt_groups),
        "unused_prompt_groups": unused_prompt_groups,
        "counts_by_category": dict(sorted(category_counts.items())),
        "counts_by_generator": dict(sorted(generator_counts.items())),
        "counts_by_cluster": {
            str(key): value for key, value in sorted(cluster_counts.items())
        },
        "max_tasks_per_generator_prompt_group": max(prompt_usage.values()),
        "cluster_allocation_role": (
            "within-category Real-guided task diversity; diagnostic after generation, "
            "not an exact main-pool acceptance requirement"
        ),
        "output": str(output_path),
    }
    write_json(report_dir / "task_construction_report.json", report)
    lines = [
        "# Full-regeneration v2 task construction",
        "",
        f"- Plan: `{plan_id}`",
        f"- Tasks: {len(tasks)}",
        f"- Prompt groups: {report['unique_prompt_groups']}",
        f"- Max tasks per generator × prompt group: {report['max_tasks_per_generator_prompt_group']}",
        "",
        "| Generator | Tasks |",
        "|---|---:|",
    ]
    for generator, count in sorted(generator_counts.items()):
        lines.append(f"| {generator} | {count} |")
    lines.extend(["", "| Category | Tasks |", "|---|---:|"])
    for category, count in sorted(category_counts.items()):
        lines.append(f"| {category} | {count} |")
    lines.extend(
        [
            "",
            "Category × generator counts are exact task-planning quotas. Cluster allocation",
            "guides within-category diversity and remains diagnostic after image generation.",
        ]
    )
    (report_dir / "task_construction_report.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8"
    )
    return report
