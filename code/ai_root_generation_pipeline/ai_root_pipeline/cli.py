from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import DEFAULT_REGISTRY, load_registry, model_root, registry_record
from .ledger import TaskLedger
from .review import apply_review_decisions
from .splits import build_split_manifest
from .prompt_routing import load_prompt_route_catalog
from .tasks import build_tasks, read_jsonl, write_plan
from .verify import export_manifest, verify_outputs


def _path(value: str) -> Path:
    return Path(value).expanduser().resolve()


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ai-root", description="Controlled AI-generated root pipeline")
    parser.add_argument("--registry", type=_path, default=DEFAULT_REGISTRY)
    sub = parser.add_subparsers(dest="command", required=True)

    validate = sub.add_parser("validate-registry", help="validate registry and optionally local model snapshots")
    validate.add_argument("--require-models", action="store_true")

    plan = sub.add_parser("plan", help="expand prompt groups and seed sweeps into an immutable task JSONL")
    plan.add_argument("--prompts", type=_path, required=True)
    plan.add_argument("--prompt-routes", type=_path)
    plan.add_argument("--generators", required=True, help="comma-separated generator IDs")
    plan.add_argument("--output", type=_path, required=True)
    plan.add_argument("--report", type=_path)
    plan.add_argument("--base-seed", type=int, default=20260717)
    plan.add_argument("--collection-date", help="YYYYMMDD frozen into generation_request_id")
    plan.add_argument("--start-index", type=int, default=1)
    plan.add_argument("--request-start-index", type=int, default=1)
    plan.add_argument("--sweep-override", type=int)

    init = sub.add_parser("init-ledger", help="idempotently add task JSONL records to SQLite")
    init.add_argument("--tasks", type=_path, required=True)
    init.add_argument("--ledger", type=_path, required=True)

    run = sub.add_parser("run", help="run one model worker on one visible GPU")
    run.add_argument("--ledger", type=_path, required=True)
    run.add_argument("--output-root", type=_path, required=True)
    run.add_argument("--generator-id", required=True)
    run.add_argument("--gpu-id", required=True)
    run.add_argument("--backend", choices=("diffusers", "fake"), default="diffusers")
    run.add_argument("--max-tasks", type=int)
    run.add_argument("--lease-seconds", type=int, default=7200)
    run.add_argument("--max-attempts", type=int, default=3)
    run.add_argument("--fail-fast", action="store_true")

    status = sub.add_parser("status", help="show task status counts")
    status.add_argument("--ledger", type=_path, required=True)

    retry = sub.add_parser("retry-failed", help="move failed tasks back to pending")
    retry.add_argument("--ledger", type=_path, required=True)
    retry.add_argument("--generator-id")

    verify = sub.add_parser("verify", help="recompute hashes and validate sidecars")
    verify.add_argument("--output-root", type=_path, required=True)
    verify.add_argument("--report", type=_path)
    verify.add_argument("--strict-qa", action="store_true", help="treat pending visual QA as failure")

    export = sub.add_parser("export-manifest", help="deterministically export all sidecars to JSONL")
    export.add_argument("--output-root", type=_path, required=True)
    export.add_argument("--destination", type=_path, required=True)

    review = sub.add_parser("apply-review", help="apply pass/fail visual QA decisions to sidecars")
    review.add_argument("--output-root", type=_path, required=True)
    review.add_argument("--decisions", type=_path, required=True)
    review.add_argument("--reviewer-id", required=True)

    split = sub.add_parser("assign-splits", help="build a group-safe 8:1:1 authoritative manifest")
    split.add_argument("--output-root", type=_path, required=True)
    split.add_argument("--destination", type=_path, required=True)
    split.add_argument("--report", type=_path, required=True)
    split.add_argument("--seed", type=int, default=20260717)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "validate-registry":
        registry = load_registry(args.registry, require_models=args.require_models)
        print(json.dumps({"valid": True, "generators": sorted(registry)}, indent=2))
        return 0

    if args.command == "plan":
        registry = load_registry(args.registry)
        prompts = read_jsonl(args.prompts)
        prompt_route_catalog = load_prompt_route_catalog(args.prompt_routes)
        generator_ids = [value.strip() for value in args.generators.split(",") if value.strip()]
        tasks = build_tasks(
            prompts, registry, generator_ids,
            base_seed=args.base_seed, collection_date=args.collection_date,
            start_index=args.start_index, request_start_index=args.request_start_index,
            sweep_override=args.sweep_override,
            prompt_route_catalog=prompt_route_catalog,
        )
        report = write_plan(args.output, tasks, args.report)
        print(json.dumps({"tasks": len(tasks), "tasks_path": str(args.output), "report_path": str(report)}, indent=2))
        return 0

    if args.command == "init-ledger":
        ledger = TaskLedger(args.ledger)
        try:
            inserted, existing = ledger.seed(read_jsonl(args.tasks))
        finally:
            ledger.close()
        print(json.dumps({"inserted": inserted, "existing": existing, "ledger": str(args.ledger)}, indent=2))
        return 0

    if args.command == "run":
        generator = registry_record(args.registry, args.generator_id, require_model=args.backend == "diffusers")
        from .worker import run_worker
        counts = run_worker(
            ledger_path=args.ledger, output_root=args.output_root,
            generator=generator, model_path=model_root() / generator["local_model_subdir"],
            gpu_id=args.gpu_id, backend=args.backend, max_tasks=args.max_tasks,
            lease_seconds=args.lease_seconds, max_attempts=args.max_attempts,
            fail_fast=args.fail_fast,
        )
        print(json.dumps(counts, indent=2))
        return 0 if counts["failed"] == 0 else 2

    if args.command == "status":
        ledger = TaskLedger(args.ledger)
        try:
            stats = ledger.stats()
        finally:
            ledger.close()
        print(json.dumps(stats, indent=2, sort_keys=True))
        return 0

    if args.command == "retry-failed":
        ledger = TaskLedger(args.ledger)
        try:
            count = ledger.retry_failed(args.generator_id)
        finally:
            ledger.close()
        print(json.dumps({"retried": count}, indent=2))
        return 0

    if args.command == "verify":
        report = verify_outputs(args.output_root)
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False, indent=2))
        pending_qa = report["counts_by_qa_status"].get("review", 0)
        return 2 if report["error_count"] or (args.strict_qa and pending_qa) else 0

    if args.command == "export-manifest":
        count = export_manifest(args.output_root, args.destination)
        print(json.dumps({"records": count, "destination": str(args.destination)}, indent=2))
        return 0

    if args.command == "apply-review":
        counts = apply_review_decisions(args.output_root, args.decisions, args.reviewer_id)
        print(json.dumps(counts, indent=2))
        return 0

    if args.command == "assign-splits":
        report = build_split_manifest(
            args.output_root, args.destination, args.report, seed=args.seed
        )
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    raise AssertionError(args.command)


if __name__ == "__main__":
    sys.exit(main())
