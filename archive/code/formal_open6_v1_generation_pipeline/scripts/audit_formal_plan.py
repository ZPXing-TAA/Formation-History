#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any


PIPELINE_ROOT = Path(__file__).resolve().parent.parent


def scaled(values: dict[str, int], factor: int) -> dict[str, int]:
    return {key: value * factor for key, value in values.items()}


def require_equal(checks: list[dict[str, Any]], name: str, expected: Any, actual: Any) -> None:
    passed = expected == actual
    checks.append({"name": name, "passed": passed, "expected": expected, "actual": actual})
    if not passed:
        raise ValueError(f"formal plan audit failed: {name}")


def audit(config: dict[str, Any], catalog: dict[str, Any], plan: dict[str, Any]) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    sweep = config["seed_sweep_count"]
    catalog_id = config["catalog_id"]
    route_catalog_id = f"{catalog_id}_routes_en_v1"
    require_equal(checks, "total_tasks", config["expected_task_count"], plan["total_tasks"])
    require_equal(checks, "catalog_prompt_records", config["expected_prompt_records"], catalog["prompt_records"])
    require_equal(checks, "catalog_expanded_tasks", config["expected_task_count"], catalog["expanded_task_count"])
    require_equal(checks, "prompt_catalog_id", {catalog_id: config["expected_task_count"]}, plan["counts_by_prompt_catalog"])
    require_equal(checks, "route_catalog_id", {route_catalog_id: config["expected_task_count"]}, plan["counts_by_prompt_route_catalog"])

    for generator_id, family_groups in config["generator_family_prompt_groups"].items():
        expected_generator_tasks = sum(family_groups.values()) * sweep
        require_equal(
            checks,
            f"{generator_id}.total_tasks",
            expected_generator_tasks,
            plan["counts_by_generator"][generator_id],
        )
        require_equal(
            checks,
            f"{generator_id}.family",
            scaled(family_groups, sweep),
            plan["counts_by_generator_and_prompt_family"][generator_id],
        )
        for dimension, plan_key, catalog_key in (
            ("module", "counts_by_generator_and_camera_module", "counts_by_generator_and_module"),
            ("card", "counts_by_generator_and_camera_card", "counts_by_generator_and_card"),
            ("slot", "counts_by_generator_and_prompt_slot", "counts_by_generator_and_slot"),
            ("language", "counts_by_generator_and_prompt_language", "counts_by_generator_and_language"),
        ):
            require_equal(
                checks,
                f"{generator_id}.{dimension}",
                scaled(catalog[catalog_key][generator_id], sweep),
                plan[plan_key][generator_id],
            )

    return {
        "schema_version": "ai_root_formal_plan_audit_v1",
        "catalog_id": catalog_id,
        "passed": True,
        "check_count": len(checks),
        "checks": checks,
    }


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temp, path)


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description="Audit a formal task plan against its frozen catalog")
    result.add_argument("--config", type=Path, default=PIPELINE_ROOT / "configs" / "formal_open6_v1.json")
    result.add_argument("--catalog-report", type=Path, default=PIPELINE_ROOT / "prompts" / "formal_open6_v1_catalog_report.json")
    result.add_argument("--tasks-report", type=Path, required=True)
    result.add_argument("--output", type=Path, required=True)
    return result


def main() -> int:
    args = parser().parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    catalog = json.loads(args.catalog_report.read_text(encoding="utf-8"))
    plan = json.loads(args.tasks_report.read_text(encoding="utf-8"))
    report = audit(config, catalog, plan)
    atomic_json(args.output, report)
    print(json.dumps({
        "passed": report["passed"],
        "check_count": report["check_count"],
        "output": str(args.output),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
