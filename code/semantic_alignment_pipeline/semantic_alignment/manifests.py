from __future__ import annotations

import csv
import json
import re
import sqlite3
from collections import Counter, defaultdict, deque
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlparse

from .io import read_jsonl, write_jsonl


DEFAULT_PHOTOGRAPHIC_STYLES = frozenset({"photographic"})
_DIMENSION_PATTERN = re.compile(r"(\d+)\s*x\s*(\d+)", re.IGNORECASE)


def normalize_tags(value: str | None) -> list[str]:
    if not value:
        return []
    return sorted({part.strip().lower() for part in value.split(";") if part.strip()})


def _dimensions(value: str | None) -> tuple[int | None, int | None]:
    match = _DIMENSION_PATTERN.search(value or "")
    if not match:
        return None, None
    return int(match.group(1)), int(match.group(2))


def _limit(records: Iterable[dict[str, Any]], max_records: int | None) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for record in records:
        if max_records is not None and len(result) >= max_records:
            break
        result.append(record)
    return result


def build_raise_manifest(
    csv_path: Path,
    tiff_root: Path,
    output_path: Path,
    *,
    require_files: bool = True,
    max_records: int | None = None,
) -> dict[str, Any]:
    records: list[dict[str, Any]] = []
    missing: list[str] = []
    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        required = {"File", "TIFF", "Device", "Keywords"}
        absent = required.difference(reader.fieldnames or [])
        if absent:
            raise ValueError(f"RAISE CSV is missing columns: {sorted(absent)}")
        for row in reader:
            url_name = Path(urlparse(row["TIFF"]).path).name
            filename = url_name or f"{row['File']}.TIF"
            image_path = (tiff_root / filename).resolve()
            if not image_path.is_file():
                missing.append(str(image_path))
            width, height = _dimensions(row.get("Image Size"))
            records.append(
                {
                    "record_type": "camera_image",
                    "candidate_modality": "image",
                    "image_id": f"raise:{row['File']}",
                    "dataset": "RAISE",
                    "image_path": str(image_path),
                    "source_format": "TIFF",
                    "raw_input_used": False,
                    "camera_model": row.get("Device", "").strip(),
                    "lens": row.get("Lens", "").strip(),
                    "width": width,
                    "height": height,
                    "native_tags": normalize_tags(row.get("Keywords")),
                    "date_created": row.get("Date Created", "").strip(),
                    "date_shot": row.get("Date Shot", "").strip(),
                    "iso": row.get("ISO Sensitivity", "").strip(),
                    "aperture": row.get("Aperture", "").strip(),
                    "shutter_speed": row.get("Shutter Speed", "").strip(),
                    "color_space": row.get("Color Space", "").strip(),
                }
            )
    records = _limit(records, max_records)
    limited_paths = {record["image_path"] for record in records}
    missing = [path for path in missing if path in limited_paths]
    if require_files and missing:
        preview = ", ".join(missing[:3])
        raise FileNotFoundError(f"{len(missing)} RAISE TIFF files are missing; first: {preview}")
    write_jsonl(output_path, records)
    return {
        "records": len(records),
        "missing_files": len(missing),
        "output": str(output_path),
        "raw_input_used": False,
    }


def _is_photographic(record: dict[str, Any], styles: set[str]) -> bool:
    return str(record.get("render_style_family", "")).strip().lower() in styles


def _resolve_generated_image(root: Path, sidecar_path: Path, record: dict[str, Any]) -> Path | None:
    candidates: list[Path] = []
    relative = record.get("relative_asset_path")
    if relative:
        relative_path = Path(str(relative))
        candidates.extend((root / relative_path, root.parent / relative_path))
    actual_format = str(record.get("output_format_actual") or "png").lower()
    candidates.append(sidecar_path.with_suffix(f".{actual_format}"))
    candidates.extend(sidecar_path.with_suffix(suffix) for suffix in (".png", ".jpg", ".jpeg", ".webp"))
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    return None


def _load_source_task(root: Path, record: dict[str, Any]) -> dict[str, Any]:
    relative = record.get("raw_provider_response_ref")
    if not relative:
        return {}
    response_path = root / str(relative)
    try:
        response = json.loads(response_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    source_task = response.get("source_task") if isinstance(response, dict) else None
    return source_task if isinstance(source_task, dict) else {}


def build_generated_manifest(
    generated_root: Path,
    output_path: Path,
    *,
    allowed_render_styles: set[str] | None = None,
    require_files: bool = True,
    max_records: int | None = None,
) -> dict[str, Any]:
    styles = {value.lower() for value in (allowed_render_styles or DEFAULT_PHOTOGRAPHIC_STYLES)}
    records: list[dict[str, Any]] = []
    skipped_nonphotographic = 0
    skipped_invalid = 0
    missing_files = 0
    for sidecar_path in sorted(generated_root.rglob("*.json")):
        try:
            record = json.loads(sidecar_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            skipped_invalid += 1
            continue
        if not isinstance(record, dict) or not record.get("relative_asset_path"):
            skipped_invalid += 1
            continue
        if not _is_photographic(record, styles):
            skipped_nonphotographic += 1
            continue
        image_path = _resolve_generated_image(generated_root, sidecar_path, record)
        if image_path is None:
            missing_files += 1
            if require_files:
                continue
        identifier = record.get("generation_request_id") or record.get("output_asset_hash") or sidecar_path.stem
        source_task = _load_source_task(generated_root, record)
        records.append(
            {
                "record_type": "generated_image",
                "candidate_modality": "image",
                "image_id": f"generated:{identifier}",
                "image_path": str(image_path) if image_path else None,
                "sidecar_path": str(sidecar_path.resolve()),
                "task_id": source_task.get("task_id"),
                "generation_request_id": record.get("generation_request_id"),
                "generator_id": record.get("generator_id"),
                "prompt_family": record.get("prompt_family"),
                "visual_domain": record.get("visual_domain"),
                "render_style_family": record.get("render_style_family"),
                "prompt_text": record.get("effective_prompt_text") or record.get("prompt_text"),
                "camera_anchor_card_id": record.get("camera_anchor_card_id"),
                "camera_anchor_module": record.get("camera_anchor_module"),
                "prompt_group_id": record.get("prompt_group_id"),
                "prompt_variant_id": record.get("prompt_variant_id"),
                "seed": source_task.get("seed", record.get("seed")),
                "semantic_cluster_id": source_task.get("semantic_cluster_id"),
                "source_raise_image_id": source_task.get("source_raise_image_id"),
                "caption_anchor_id": source_task.get("caption_anchor_id"),
                "semantic_reference_dataset": source_task.get("semantic_reference_dataset"),
                "semantic_reference_count": source_task.get("semantic_reference_count"),
                "semantic_embedding_space": source_task.get("semantic_embedding_space"),
                "semantic_cluster_count": source_task.get("semantic_cluster_count"),
                "semantic_cluster_seed": source_task.get("semantic_cluster_seed"),
                "semantic_anchor_policy": source_task.get("semantic_anchor_policy"),
                "semantic_caption_model": source_task.get("semantic_caption_model"),
            }
        )
        if max_records is not None and len(records) >= max_records:
            break
    write_jsonl(output_path, records)
    return {
        "records": len(records),
        "missing_files": missing_files,
        "skipped_nonphotographic": skipped_nonphotographic,
        "skipped_invalid": skipped_invalid,
        "allowed_render_styles": sorted(styles),
        "output": str(output_path),
    }


def build_task_manifest(
    tasks_path: Path,
    output_path: Path,
    *,
    allowed_render_styles: set[str] | None = None,
    allowed_role_buckets: set[str] | None = None,
    max_records: int | None = None,
) -> dict[str, Any]:
    styles = {value.lower() for value in (allowed_render_styles or DEFAULT_PHOTOGRAPHIC_STYLES)}
    roles = {value.lower() for value in (allowed_role_buckets or {"production_pool"})}
    records: list[dict[str, Any]] = []
    skipped_nonphotographic = 0
    skipped_role_bucket = 0
    skipped_without_text = 0
    with tasks_path.open("r", encoding="utf-8") as handle:
        for source_line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            source = json.loads(line)
            if not _is_photographic(source, styles):
                skipped_nonphotographic += 1
                continue
            role_bucket = str(source.get("role_bucket") or "").strip().lower()
            if role_bucket and role_bucket not in roles:
                skipped_role_bucket += 1
                continue
            text = source.get("effective_prompt_text") or source.get("prompt_text")
            if not text:
                skipped_without_text += 1
                continue
            identifier = source.get("generation_request_id") or source.get("task_id")
            if not identifier:
                identifier = f"line-{source_line_number}"
            records.append(
                {
                    "record_type": "planned_prompt",
                    "candidate_modality": "text",
                    "image_id": f"planned:{identifier}",
                    "text": text,
                    "source_tasks_path": str(tasks_path.resolve()),
                    "source_line_number": source_line_number,
                    "generation_request_id": source.get("generation_request_id"),
                    "generator_id": source.get("generator_id"),
                    "role_bucket": source.get("role_bucket"),
                    "execution_status": source.get("execution_status"),
                    "seed": source.get("seed"),
                    "prompt_family": source.get("prompt_family"),
                    "visual_domain": source.get("visual_domain"),
                    "render_style_family": source.get("render_style_family"),
                    "camera_anchor_card_id": source.get("camera_anchor_card_id"),
                    "camera_anchor_module": source.get("camera_anchor_module"),
                    "prompt_group_id": source.get("prompt_group_id"),
                    "prompt_variant_id": source.get("prompt_variant_id"),
                }
            )
            if max_records is not None and len(records) >= max_records:
                break
    write_jsonl(output_path, records)
    return {
        "records": len(records),
        "skipped_nonphotographic": skipped_nonphotographic,
        "skipped_role_bucket": skipped_role_bucket,
        "skipped_without_text": skipped_without_text,
        "allowed_render_styles": sorted(styles),
        "allowed_role_buckets": sorted(roles),
        "output": str(output_path),
    }


def materialize_selected_tasks(selection_path: Path, output_path: Path) -> dict[str, Any]:
    selection = read_jsonl(selection_path)
    source_cache: dict[Path, dict[int, dict[str, Any]]] = {}
    requested_lines: dict[Path, set[int]] = {}
    for record in selection:
        source_value = record.get("source_tasks_path")
        line_value = record.get("source_line_number")
        if not source_value or not line_value:
            raise ValueError(f"selection record lacks source task reference: {record.get('image_id')}")
        source_path = Path(str(source_value)).expanduser().resolve()
        requested_lines.setdefault(source_path, set()).add(int(line_value))

    for source_path, line_numbers in requested_lines.items():
        found: dict[int, dict[str, Any]] = {}
        with source_path.open("r", encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, start=1):
                if line_number in line_numbers:
                    found[line_number] = json.loads(line)
        missing = sorted(line_numbers.difference(found))
        if missing:
            raise ValueError(f"source task lines are missing from {source_path}: {missing[:5]}")
        source_cache[source_path] = found

    materialized: list[dict[str, Any]] = []
    for record in selection:
        source_path = Path(str(record["source_tasks_path"])).expanduser().resolve()
        source = dict(source_cache[source_path][int(record["source_line_number"])])
        expected = record.get("generation_request_id")
        if expected and source.get("generation_request_id") != expected:
            raise ValueError(f"generation request mismatch for {record.get('image_id')}")
        if record.get("cluster_id") is not None:
            source["semantic_cluster_id"] = int(record["cluster_id"])
        if record.get("cluster_similarity") is not None:
            source["semantic_cluster_similarity"] = float(record["cluster_similarity"])
        materialized.append(source)
    write_jsonl(output_path, materialized)
    return {
        "records": len(materialized),
        "source_files": [str(path) for path in sorted(source_cache)],
        "output": str(output_path),
    }


def combine_task_plans(
    task_paths: list[Path],
    output_path: Path,
    *,
    expected_records: int | None = None,
) -> dict[str, Any]:
    if not task_paths:
        raise ValueError("at least one task plan is required")
    combined: list[dict[str, Any]] = []
    seen: dict[str, set[str]] = {"task_id": set(), "generation_request_id": set()}
    source_counts: dict[str, int] = {}
    for task_path in task_paths:
        records = read_jsonl(task_path)
        source_counts[str(task_path)] = len(records)
        for record in records:
            for field, values in seen.items():
                value = str(record.get(field) or "").strip()
                if not value:
                    raise ValueError(f"task in {task_path} lacks {field}")
                if value in values:
                    raise ValueError(f"duplicate {field}: {value}")
                values.add(value)
            combined.append(record)
    if expected_records is not None and len(combined) != expected_records:
        raise ValueError(f"expected {expected_records} tasks but found {len(combined)}")
    write_jsonl(output_path, combined)
    return {
        "records": len(combined),
        "source_counts": source_counts,
        "output": str(output_path),
    }


def _largest_remainder_counts(weights: dict[Any, int], total: int) -> dict[Any, int]:
    if total < 1:
        raise ValueError("desired count must be at least 1")
    weight_sum = sum(weights.values())
    if weight_sum < 1:
        raise ValueError("sampling weights must contain positive mass")
    exact = {key: total * value / weight_sum for key, value in weights.items()}
    result = {key: int(value) for key, value in exact.items()}
    remaining = total - sum(result.values())
    order = sorted(weights, key=lambda key: (-(exact[key] - result[key]), str(key)))
    for key in order[:remaining]:
        result[key] += 1
    return result


def _flow_allocation(
    cluster_quota: dict[int, int],
    generator_quota: dict[str, int],
    capacity: dict[tuple[int, str], int],
) -> dict[tuple[int, str], int]:
    clusters = sorted(cluster_quota)
    generators = sorted(generator_quota)
    remaining_cluster = dict(cluster_quota)
    remaining_generator = dict(generator_quota)
    residual_capacity = dict(capacity)
    preallocated: dict[tuple[int, str], int] = {}

    # Equal generator quotas permit an exact floor/ceil allocation within every
    # cluster. This prevents content clusters from being partitioned by generator.
    if generators and len(set(generator_quota.values())) == 1 and all(
        capacity.get((cluster, generator), 0) > 0
        for cluster in clusters
        for generator in generators
    ):
        for cluster in clusters:
            base = cluster_quota[cluster] // len(generators)
            if any(capacity[(cluster, generator)] < base for generator in generators):
                continue
            for generator in generators:
                if base:
                    preallocated[(cluster, generator)] = base
                    remaining_generator[generator] -= base
                residual_capacity[(cluster, generator)] = min(
                    capacity[(cluster, generator)] - base,
                    1,
                )
            remaining_cluster[cluster] -= base * len(generators)

    if any(value < 0 for value in remaining_generator.values()):
        raise ValueError("balanced preallocation exceeded a generator quota")
    source = 0
    cluster_node = {cluster: index + 1 for index, cluster in enumerate(clusters)}
    generator_node = {
        generator: len(clusters) + index + 1 for index, generator in enumerate(generators)
    }
    sink = len(clusters) + len(generators) + 1
    graph: list[list[list[int]]] = [[] for _ in range(sink + 1)]

    def add_edge(start: int, end: int, cap: int) -> list[int]:
        forward = [end, len(graph[end]), cap, cap]
        reverse = [start, len(graph[start]), 0, 0]
        graph[start].append(forward)
        graph[end].append(reverse)
        return forward

    for cluster, quota in remaining_cluster.items():
        add_edge(source, cluster_node[cluster], quota)
    allocation_edges: dict[tuple[int, str], list[int]] = {}
    for cluster in clusters:
        for generator in generators:
            cap = residual_capacity.get((cluster, generator), 0)
            if cap:
                allocation_edges[(cluster, generator)] = add_edge(
                    cluster_node[cluster], generator_node[generator], cap
                )
    for generator, quota in remaining_generator.items():
        add_edge(generator_node[generator], sink, quota)

    flow = 0
    required = sum(remaining_cluster.values())
    while flow < required:
        level = [-1] * len(graph)
        level[source] = 0
        queue = deque([source])
        while queue:
            node = queue.popleft()
            for end, _, cap, _ in graph[node]:
                if cap > 0 and level[end] < 0:
                    level[end] = level[node] + 1
                    queue.append(end)
        if level[sink] < 0:
            break
        offsets = [0] * len(graph)

        def send(node: int, amount: int) -> int:
            if node == sink:
                return amount
            while offsets[node] < len(graph[node]):
                edge = graph[node][offsets[node]]
                end, reverse_index, cap, _ = edge
                if cap > 0 and level[end] == level[node] + 1:
                    sent = send(end, min(amount, cap))
                    if sent:
                        edge[2] -= sent
                        graph[end][reverse_index][2] += sent
                        return sent
                offsets[node] += 1
            return 0

        while True:
            sent = send(source, required - flow)
            if not sent:
                break
            flow += sent
    if flow != required:
        raise ValueError(f"pilot quotas are infeasible: allocated {flow} of {required}")
    result = dict(preallocated)
    for key, edge in allocation_edges.items():
        allocated = edge[3] - edge[2]
        if allocated:
            result[key] = result.get(key, 0) + allocated
    return result


def _diverse_task_order(tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[str, deque[dict[str, Any]]] = defaultdict(deque)
    for task in sorted(
        tasks,
        key=lambda task: (
            int(task.get("seed_index_in_group") or 0),
            str(task.get("prompt_group_id") or ""),
            str(task["task_id"]),
        ),
    ):
        groups[str(task.get("prompt_group_id") or task["task_id"])].append(task)
    ordered: list[dict[str, Any]] = []
    while groups:
        for group in sorted(list(groups)):
            ordered.append(groups[group].popleft())
            if not groups[group]:
                del groups[group]
    return ordered


def _take_tasks_with_shared_group_usage(
    tasks: list[dict[str, Any]],
    count: int,
    group_usage: Counter[str],
) -> list[dict[str, Any]]:
    groups: dict[str, deque[dict[str, Any]]] = defaultdict(deque)
    for task in sorted(
        tasks,
        key=lambda task: (
            int(task.get("seed_index_in_group") or 0),
            str(task["task_id"]),
        ),
    ):
        group = str(task.get("prompt_group_id") or task["task_id"])
        groups[group].append(task)
    chosen: list[dict[str, Any]] = []
    while len(chosen) < count and groups:
        group = min(groups, key=lambda value: (group_usage[value], value))
        chosen.append(groups[group].popleft())
        group_usage[group] += 1
        if not groups[group]:
            del groups[group]
    if len(chosen) != count:
        raise ValueError(f"requested {count} tasks but only selected {len(chosen)}")
    return chosen


def select_pilot_tasks(
    tasks_path: Path,
    cluster_summary_path: Path,
    output_path: Path,
    *,
    desired_count: int = 1000,
    completed_ledger_path: Path | None = None,
) -> dict[str, Any]:
    tasks = read_jsonl(tasks_path)
    if desired_count > len(tasks):
        raise ValueError(f"pilot requests {desired_count} tasks from only {len(tasks)} candidates")
    task_by_id = {str(task["task_id"]): task for task in tasks}
    if len(task_by_id) != len(tasks):
        raise ValueError("candidate tasks contain duplicate task_id values")
    with cluster_summary_path.open("r", encoding="utf-8", newline="") as handle:
        cluster_weights = {
            int(row["cluster_id"]): int(row["desired_count"]) for row in csv.DictReader(handle)
        }
    positive_clusters = {cluster: weight for cluster, weight in cluster_weights.items() if weight > 0}
    if sum(positive_clusters.values()) == desired_count:
        cluster_quota = dict(positive_clusters)
    elif desired_count >= len(positive_clusters):
        remaining = desired_count - len(positive_clusters)
        extra = (
            _largest_remainder_counts(positive_clusters, remaining)
            if remaining
            else {cluster: 0 for cluster in positive_clusters}
        )
        cluster_quota = {cluster: 1 + extra[cluster] for cluster in positive_clusters}
    else:
        cluster_quota = _largest_remainder_counts(positive_clusters, desired_count)
    generators = sorted({str(task["generator_id"]) for task in tasks})
    generator_quota = _largest_remainder_counts({generator: 1 for generator in generators}, desired_count)

    preferred_ids: set[str] = set()
    if completed_ledger_path is not None:
        connection = sqlite3.connect(str(completed_ledger_path))
        try:
            preferred_ids = {
                str(row[0])
                for row in connection.execute("SELECT task_id FROM tasks WHERE status='completed'")
                if str(row[0]) in task_by_id
            }
        finally:
            connection.close()

    selected: list[dict[str, Any]] = []
    remaining_cluster = dict(cluster_quota)
    remaining_generator = dict(generator_quota)
    for task_id in sorted(preferred_ids):
        task = task_by_id[task_id]
        cluster = int(task["semantic_cluster_id"])
        generator = str(task["generator_id"])
        if remaining_cluster.get(cluster, 0) < 1 or remaining_generator.get(generator, 0) < 1:
            continue
        selected.append(task)
        remaining_cluster[cluster] -= 1
        remaining_generator[generator] -= 1

    cells: dict[tuple[int, str], list[dict[str, Any]]] = defaultdict(list)
    selected_ids = {str(task["task_id"]) for task in selected}
    for task in tasks:
        if str(task["task_id"]) in selected_ids:
            continue
        cells[(int(task["semantic_cluster_id"]), str(task["generator_id"]))].append(task)
    allocation = _flow_allocation(
        remaining_cluster,
        remaining_generator,
        {key: len(value) for key, value in cells.items()},
    )
    group_usage_by_cluster: dict[int, Counter[str]] = defaultdict(Counter)
    for key, count in sorted(allocation.items()):
        cluster, _ = key
        selected.extend(
            _take_tasks_with_shared_group_usage(
                cells[key], count, group_usage_by_cluster[cluster]
            )
        )
    selected.sort(key=lambda task: (str(task["generator_id"]), str(task["task_id"])))

    actual_clusters = Counter(int(task["semantic_cluster_id"]) for task in selected)
    actual_generators = Counter(str(task["generator_id"]) for task in selected)
    if len(selected) != desired_count or any(
        actual_clusters[cluster] != quota for cluster, quota in cluster_quota.items()
    ):
        raise AssertionError("pilot selection did not satisfy cluster quotas")
    if dict(actual_generators) != generator_quota:
        raise AssertionError("pilot selection did not satisfy generator quotas")
    write_jsonl(output_path, selected)
    return {
        "records": len(selected),
        "reused_completed": len(selected_ids.intersection(preferred_ids)),
        "cluster_count": len(actual_clusters),
        "counts_by_generator": dict(sorted(actual_generators.items())),
        "cluster_quotas": {str(key): value for key, value in sorted(cluster_quota.items())},
        "output": str(output_path),
    }
