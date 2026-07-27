from __future__ import annotations

import hashlib
import json
import os
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from .config import ALLOWED_ROLE_BUCKETS
from .prompt_routing import route_prompt


PROMPT_REQUIRED_FIELDS = {
    "prompt_template_id", "prompt_variant_id", "prompt_group_id", "prompt_family",
    "visual_domain", "prompt_language", "prompt_text", "negative_prompt_text",
    "prompt_constraint_strength", "text_rendering_expected", "requested_aspect_ratio",
    "requested_resolution", "camera_anchor_module", "camera_anchor_card_id",
    "content_anchor_variant_id", "prompt_slot_variant", "view_geometry_bucket",
    "distance_bucket", "lens_feel_bucket", "exposure_feel_bucket",
    "orientation_policy", "slot_alignment_confidence", "render_style_family",
    "shortcut_risk_tag", "content_density_bucket",
}


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"invalid JSON at {path}:{line_no}: {exc}") from exc
            records.append(record)
    return records


def _stable_int(*parts: object, modulo: int = 2_147_483_647) -> int:
    payload = "\x1f".join(str(part) for part in parts).encode("utf-8")
    return int.from_bytes(hashlib.sha256(payload).digest()[:8], "big") % modulo


def _sweep_count(policy: str) -> int:
    if policy == "seed_sweep_4":
        return 4
    if policy == "seed_sweep_8":
        return 8
    return 1


def _atomic_jsonl(path: Path, records: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temp.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, path)


def build_tasks(
    prompts: list[dict[str, Any]],
    registry: dict[str, dict[str, Any]],
    generator_ids: list[str],
    *,
    base_seed: int,
    collection_date: str | None = None,
    start_index: int = 1,
    request_start_index: int = 1,
    sweep_override: int | None = None,
    prompt_route_catalog: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    if start_index < 1:
        raise ValueError("start_index must be >= 1")
    if request_start_index < 1:
        raise ValueError("request_start_index must be >= 1")
    unknown = sorted(set(generator_ids) - set(registry))
    if unknown:
        raise ValueError(f"unknown generators: {unknown}")
    if not generator_ids:
        raise ValueError("at least one generator is required")
    collection_date = collection_date or datetime.now(timezone.utc).strftime("%Y%m%d")
    if len(collection_date) != 8 or not collection_date.isdigit():
        raise ValueError("collection_date must use YYYYMMDD")

    seen_prompt_groups: set[str] = set()
    for index, prompt in enumerate(prompts):
        missing = sorted(PROMPT_REQUIRED_FIELDS - set(prompt))
        if missing:
            raise ValueError(f"prompt record {index} missing fields: {missing}")
        group = prompt["prompt_group_id"]
        if group in seen_prompt_groups:
            raise ValueError(f"duplicate prompt_group_id: {group}")
        seen_prompt_groups.add(group)
        scoped_generators = prompt.get("generator_ids")
        if scoped_generators is not None:
            if not isinstance(scoped_generators, list) or not scoped_generators:
                raise ValueError(f"generator_ids for {group} must be a non-empty list")
            if len(scoped_generators) != len(set(scoped_generators)):
                raise ValueError(f"generator_ids for {group} contains duplicates")
            unknown_scoped = sorted(set(scoped_generators) - set(registry))
            if unknown_scoped:
                raise ValueError(f"prompt {group} has unknown generator_ids: {unknown_scoped}")
        resolution = prompt["requested_resolution"]
        if not (isinstance(resolution, list) and len(resolution) == 2 and all(int(v) > 0 for v in resolution)):
            raise ValueError(f"invalid requested_resolution for {group}: {resolution!r}")

    tasks: list[dict[str, Any]] = []
    sample_index = start_index
    request_sequence = request_start_index
    for generator_id in generator_ids:
        generator = registry[generator_id]
        policy = generator["recommended_seed_policy"]
        sweep_count = sweep_override or _sweep_count(policy)
        if sweep_count < 1:
            raise ValueError("sweep_override must be >= 1")
        code = generator["model_code"]
        collection_bucket = generator["role_bucket"]
        if collection_bucket not in ALLOWED_ROLE_BUCKETS:
            raise ValueError(f"invalid collection bucket: {collection_bucket}")

        for prompt_no, prompt in enumerate(prompts, 1):
            scoped_generators = prompt.get("generator_ids")
            if scoped_generators is not None and generator_id not in scoped_generators:
                continue
            routed_prompt = route_prompt(prompt, generator, prompt_route_catalog)
            group_no = _stable_int(generator_id, prompt["prompt_group_id"], modulo=1_000_000)
            request_group_id = f"reqgrp_{code}_{prompt['prompt_family']}_{group_no:06d}"
            seed_group_id = f"sgrp_{code}_{group_no:06d}" if policy.startswith("seed_sweep_") else None
            defaults = generator["default_generation"]
            width, height = (int(v) for v in prompt["requested_resolution"])
            for seed_index in range(1, sweep_count + 1):
                seed = _stable_int(base_seed, generator_id, prompt["prompt_group_id"], seed_index)
                sample_id = f"air_pend_{code}_{sample_index:08d}"
                generation_request_id = f"genreq_{code}_{collection_date}_{request_sequence:06d}"
                task = {
                    "task_schema_version": "ai_root_generation_task_v1",
                    "task_id": sample_id,
                    "sample_id": sample_id,
                    "generation_request_id": generation_request_id,
                    "request_group_id": request_group_id,
                    "prompt_group_id": prompt["prompt_group_id"],
                    "seed_group_id": seed_group_id,
                    "candidate_index_in_request": 1,
                    "generator_id": generator_id,
                    "collection_bucket": collection_bucket,
                    "role_bucket": generator["role_bucket"],
                    "execution_status": generator["execution_status"],
                    "seed_control_level": generator["seed_control_level"],
                    "seed_policy": policy,
                    "seed": seed,
                    "seed_index_in_group": seed_index,
                    "width": width,
                    "height": height,
                    "sampling_steps": int(prompt.get("sampling_steps", defaults["sampling_steps"])),
                    "guidance": float(prompt.get("guidance", defaults["guidance"])),
                    "max_sequence_length": prompt.get("max_sequence_length", defaults.get("max_sequence_length")),
                    **prompt,
                    **routed_prompt,
                }
                tasks.append(task)
                sample_index += 1
                request_sequence += 1
    task_counts = Counter(task["generator_id"] for task in tasks)
    empty_generators = [generator_id for generator_id in generator_ids if not task_counts[generator_id]]
    if empty_generators:
        raise ValueError(f"no prompts were assigned to generators: {empty_generators}")
    return tasks


def plan_report(tasks: list[dict[str, Any]]) -> dict[str, Any]:
    by_generator = Counter(task["generator_id"] for task in tasks)
    by_family = Counter(task["prompt_family"] for task in tasks)
    by_module = Counter(task["camera_anchor_module"] for task in tasks)
    by_card = Counter(task["camera_anchor_card_id"] for task in tasks)
    by_slot = Counter(task["prompt_slot_variant"] for task in tasks)
    by_language = Counter(task["prompt_language"] for task in tasks)
    by_routing_profile = Counter(task["prompt_routing_profile"] for task in tasks)
    by_route_catalog = Counter(task["prompt_route_catalog_id"] for task in tasks)
    by_prompt_catalog = Counter(task.get("prompt_catalog_id", "unspecified") for task in tasks)
    generator_family: dict[str, Counter[str]] = defaultdict(Counter)
    generator_module: dict[str, Counter[str]] = defaultdict(Counter)
    generator_card: dict[str, Counter[str]] = defaultdict(Counter)
    generator_slot: dict[str, Counter[str]] = defaultdict(Counter)
    generator_language: dict[str, Counter[str]] = defaultdict(Counter)
    for task in tasks:
        generator_family[task["generator_id"]][task["prompt_family"]] += 1
        generator_module[task["generator_id"]][task["camera_anchor_module"]] += 1
        generator_card[task["generator_id"]][task["camera_anchor_card_id"]] += 1
        generator_slot[task["generator_id"]][task["prompt_slot_variant"]] += 1
        generator_language[task["generator_id"]][task["prompt_language"]] += 1
    return {
        "schema_version": "ai_root_generation_plan_report_v1",
        "total_tasks": len(tasks),
        "counts_by_generator": dict(sorted(by_generator.items())),
        "counts_by_prompt_family": dict(sorted(by_family.items())),
        "counts_by_camera_module": dict(sorted(by_module.items())),
        "counts_by_camera_card": dict(sorted(by_card.items())),
        "counts_by_prompt_slot": dict(sorted(by_slot.items())),
        "counts_by_prompt_language": dict(sorted(by_language.items())),
        "counts_by_prompt_routing_profile": dict(sorted(by_routing_profile.items())),
        "counts_by_prompt_route_catalog": dict(sorted(by_route_catalog.items())),
        "counts_by_prompt_catalog": dict(sorted(by_prompt_catalog.items())),
        "counts_by_generator_and_prompt_family": {
            key: dict(sorted(value.items())) for key, value in sorted(generator_family.items())
        },
        "counts_by_generator_and_camera_module": {
            key: dict(sorted(value.items())) for key, value in sorted(generator_module.items())
        },
        "counts_by_generator_and_camera_card": {
            key: dict(sorted(value.items())) for key, value in sorted(generator_card.items())
        },
        "counts_by_generator_and_prompt_slot": {
            key: dict(sorted(value.items())) for key, value in sorted(generator_slot.items())
        },
        "counts_by_generator_and_prompt_language": {
            key: dict(sorted(value.items())) for key, value in sorted(generator_language.items())
        },
    }


def write_plan(tasks_path: Path, tasks: list[dict[str, Any]], report_path: Path | None = None) -> Path:
    task_ids = [task["task_id"] for task in tasks]
    if len(task_ids) != len(set(task_ids)):
        raise ValueError("task IDs are not unique")
    _atomic_jsonl(tasks_path, tasks)
    report_path = report_path or tasks_path.with_suffix(".report.json")
    temp = report_path.with_name(f".{report_path.name}.{os.getpid()}.tmp")
    temp.write_text(json.dumps(plan_report(tasks), ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temp, report_path)
    return report_path
