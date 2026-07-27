from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .alignment import analyze_alignment
from .captioning import (
    build_caption_anchor_manifest,
    build_prompt_catalog_from_captions,
    caption_anchors,
    select_fill_tasks,
)
from .embeddings import extract_image_embeddings, extract_text_embeddings
from .manifests import (
    build_fivek_manifest,
    build_fodb_manifest,
    build_generated_manifest,
    build_raise_manifest,
    build_raise_nef_manifest,
    build_task_manifest,
    combine_task_plans,
    materialize_selected_tasks,
    select_pilot_tasks,
)
from .prompt_quotas import build_prompt_quotas
from .regeneration import (
    build_full_regeneration_tasks,
    prepare_current_caption_anchors,
)


def _path(value: str) -> Path:
    return Path(value).expanduser().resolve()


def _styles(value: str) -> set[str]:
    return {part.strip().lower() for part in value.split(",") if part.strip()}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="semantic-align",
        description=(
            "Source-manifest construction and RAISE semantic alignment for "
            "photographic AI-image data"
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    camera = sub.add_parser("build-camera-manifest")
    camera.add_argument("--csv", type=_path, required=True)
    camera.add_argument("--tiff-root", type=_path, required=True)
    camera.add_argument("--output", type=_path, required=True)
    camera.add_argument("--allow-missing", action="store_true")
    camera.add_argument("--max-records", type=int)

    raise_nef = sub.add_parser(
        "build-raise-nef-manifest",
        help="build a camera-image manifest from the RAISE NEF branch",
    )
    raise_nef.add_argument("--csv", type=_path, required=True)
    raise_nef.add_argument("--nef-root", type=_path, required=True)
    raise_nef.add_argument("--output", type=_path, required=True)
    raise_nef.add_argument("--allow-missing", action="store_true")
    raise_nef.add_argument("--max-records", type=int)

    fivek = sub.add_parser(
        "build-fivek-manifest",
        help="build a verified camera-image manifest from FiveK DNG files",
    )
    fivek.add_argument("--dng-root", type=_path, required=True)
    fivek.add_argument("--output", type=_path, required=True)
    fivek.add_argument("--allow-incomplete", action="store_true")
    fivek.add_argument("--expected-records", type=int, default=5000)
    fivek.add_argument("--max-records", type=int)

    fodb = sub.add_parser(
        "build-fodb-manifest",
        help="build a verified camera-image manifest from FODB orig only",
    )
    fodb.add_argument("--extracted-root", type=_path, required=True)
    fodb.add_argument("--output", type=_path, required=True)
    fodb.add_argument("--allow-incomplete", action="store_true")
    fodb.add_argument("--skip-image-verification", action="store_true")
    fodb.add_argument("--expected-records", type=int, default=3851)
    fodb.add_argument("--expected-devices", type=int, default=27)
    fodb.add_argument("--max-records", type=int)

    generated = sub.add_parser("build-generated-manifest")
    generated.add_argument("--generated-root", type=_path, required=True)
    generated.add_argument("--output", type=_path, required=True)
    generated.add_argument("--allowed-render-styles", type=_styles, default={"photographic"})
    generated.add_argument("--allow-missing", action="store_true")
    generated.add_argument("--max-records", type=int)

    tasks = sub.add_parser("build-task-manifest")
    tasks.add_argument("--tasks", type=_path, required=True)
    tasks.add_argument("--output", type=_path, required=True)
    tasks.add_argument("--allowed-render-styles", type=_styles, default={"photographic"})
    tasks.add_argument("--allowed-role-buckets", type=_styles, default={"production_pool"})
    tasks.add_argument("--max-records", type=int)

    materialize = sub.add_parser("materialize-tasks")
    materialize.add_argument("--selection", type=_path, required=True)
    materialize.add_argument("--output", type=_path, required=True)

    combine = sub.add_parser("combine-task-plans")
    combine.add_argument("--tasks", type=_path, nargs="+", required=True)
    combine.add_argument("--output", type=_path, required=True)
    combine.add_argument("--expected-records", type=int)

    pilot = sub.add_parser("select-pilot-tasks")
    pilot.add_argument("--tasks", type=_path, required=True)
    pilot.add_argument("--cluster-summary", type=_path, required=True)
    pilot.add_argument("--output", type=_path, required=True)
    pilot.add_argument("--desired-count", type=int, default=1000)
    pilot.add_argument("--completed-ledger", type=_path)

    anchors = sub.add_parser("build-caption-anchors")
    anchors.add_argument("--camera-manifest", type=_path, required=True)
    anchors.add_argument("--camera-embeddings", type=_path, required=True)
    anchors.add_argument("--assignments", type=_path, required=True)
    anchors.add_argument("--cluster-summary", type=_path, required=True)
    anchors.add_argument("--output", type=_path, required=True)
    anchors.add_argument("--outputs-per-anchor", type=int, default=20)
    anchors.add_argument("--anchors-per-cluster", type=int)
    anchors.add_argument("--embedding-space-label", default="unspecified")
    anchors.add_argument("--cluster-seed", type=int)

    caption = sub.add_parser("caption-anchors")
    caption.add_argument("--anchors", type=_path, required=True)
    caption.add_argument("--output", type=_path, required=True)
    caption.add_argument("--model-path", type=_path, required=True)
    caption.add_argument("--device", default="cuda")
    caption.add_argument("--max-new-tokens", type=int, default=180)
    caption.add_argument("--batch-size", type=int, default=4)

    prompt_catalog = sub.add_parser("build-prompt-catalog")
    prompt_catalog.add_argument("--captions", type=_path, required=True)
    prompt_catalog.add_argument("--prompts", type=_path, required=True)
    prompt_catalog.add_argument("--routes", type=_path, required=True)
    prompt_catalog.add_argument("--catalog-id", default="raise_aligned_photo_v1_20260719")

    fill = sub.add_parser("select-fill-tasks")
    fill.add_argument("--tasks", type=_path, required=True)
    fill.add_argument("--cluster-summary", type=_path, required=True)
    fill.add_argument("--output", type=_path, required=True)

    quotas = sub.add_parser(
        "build-prompt-quotas",
        help="aggregate the complete Real cluster distribution into T2I prompt quotas",
    )
    quotas.add_argument("--cluster-summary", type=_path, required=True)
    quotas.add_argument("--category-map", type=_path, required=True)
    quotas.add_argument("--output-dir", type=_path, required=True)
    quotas.add_argument("--target-t2i-count", type=int)

    current_anchors = sub.add_parser(
        "prepare-current-caption-anchors",
        help="expand grouped detector-facing representatives for captioning",
    )
    current_anchors.add_argument("--representatives", type=_path, required=True)
    current_anchors.add_argument("--output", type=_path, required=True)
    current_anchors.add_argument("--reference-count", type=int, default=7844)
    current_anchors.add_argument("--expected-clusters", type=int, default=64)
    current_anchors.add_argument("--representatives-per-cluster", type=int, default=3)
    current_anchors.add_argument(
        "--embedding-space-label",
        default="Qwen3-VL-Embedding-2B detector-ready JPEG",
    )
    current_anchors.add_argument("--cluster-seed", type=int, default=20260720)

    regeneration = sub.add_parser(
        "build-full-regeneration-tasks",
        help="build a category- and generator-balanced full T2I v2 task plan",
    )
    regeneration.add_argument("--prompts", type=_path, required=True)
    regeneration.add_argument("--routes", type=_path, required=True)
    regeneration.add_argument("--category-map", type=_path, required=True)
    regeneration.add_argument("--quota-config", type=_path, required=True)
    regeneration.add_argument("--plan-config", type=_path, required=True)
    regeneration.add_argument("--generator-templates", type=_path, required=True)
    regeneration.add_argument("--output", type=_path, required=True)
    regeneration.add_argument("--report-dir", type=_path, required=True)

    for command, help_text in (
        ("extract-images", "extract normalized CLIP image embeddings"),
        ("extract-text", "extract normalized CLIP text embeddings"),
    ):
        extract = sub.add_parser(command, help=help_text)
        extract.add_argument("--manifest", type=_path, required=True)
        extract.add_argument("--output", type=_path, required=True)
        extract.add_argument("--model-id", default="openai/clip-vit-large-patch14")
        extract.add_argument("--device", default="cuda")
        extract.add_argument("--batch-size", type=int, default=16 if command == "extract-images" else 128)
        if command == "extract-images":
            extract.add_argument("--workers", type=int, default=8)
        extract.add_argument("--allow-download", action="store_true")
        extract.add_argument("--overwrite", action="store_true")

    analyze = sub.add_parser("analyze")
    analyze.add_argument("--camera-manifest", type=_path, required=True)
    analyze.add_argument("--camera-embeddings", type=_path, required=True)
    analyze.add_argument("--candidate-manifest", type=_path)
    analyze.add_argument("--candidate-embeddings", type=_path)
    analyze.add_argument("--output-dir", type=_path, required=True)
    analyze.add_argument("--clusters", type=int, default=64)
    analyze.add_argument("--desired-count", type=int, default=1500)
    analyze.add_argument("--representative-count", type=int, default=3)
    analyze.add_argument("--seed", type=int, default=20260719)
    analyze.add_argument("--max-weight", type=float, default=10.0)
    analyze.add_argument("--embedding-space-label", default="CLIP")
    analyze.add_argument("--camera-input-format", default="TIFF")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "build-camera-manifest":
        result = build_raise_manifest(
            args.csv,
            args.tiff_root,
            args.output,
            require_files=not args.allow_missing,
            max_records=args.max_records,
        )
    elif args.command == "build-raise-nef-manifest":
        result = build_raise_nef_manifest(
            args.csv,
            args.nef_root,
            args.output,
            require_files=not args.allow_missing,
            max_records=args.max_records,
        )
    elif args.command == "build-fivek-manifest":
        result = build_fivek_manifest(
            args.dng_root,
            args.output,
            require_complete=not args.allow_incomplete,
            expected_records=args.expected_records,
            max_records=args.max_records,
        )
    elif args.command == "build-fodb-manifest":
        result = build_fodb_manifest(
            args.extracted_root,
            args.output,
            require_complete=not args.allow_incomplete,
            verify_images=not args.skip_image_verification,
            expected_records=args.expected_records,
            expected_devices=args.expected_devices,
            max_records=args.max_records,
        )
    elif args.command == "build-generated-manifest":
        result = build_generated_manifest(
            args.generated_root,
            args.output,
            allowed_render_styles=args.allowed_render_styles,
            require_files=not args.allow_missing,
            max_records=args.max_records,
        )
    elif args.command == "build-task-manifest":
        result = build_task_manifest(
            args.tasks,
            args.output,
            allowed_render_styles=args.allowed_render_styles,
            allowed_role_buckets=args.allowed_role_buckets,
            max_records=args.max_records,
        )
    elif args.command == "materialize-tasks":
        result = materialize_selected_tasks(args.selection, args.output)
    elif args.command == "combine-task-plans":
        result = combine_task_plans(
            args.tasks,
            args.output,
            expected_records=args.expected_records,
        )
    elif args.command == "select-pilot-tasks":
        result = select_pilot_tasks(
            args.tasks,
            args.cluster_summary,
            args.output,
            desired_count=args.desired_count,
            completed_ledger_path=args.completed_ledger,
        )
    elif args.command == "build-caption-anchors":
        result = build_caption_anchor_manifest(
            args.camera_manifest,
            args.camera_embeddings,
            args.assignments,
            args.cluster_summary,
            args.output,
            outputs_per_anchor=args.outputs_per_anchor,
            anchors_per_cluster=args.anchors_per_cluster,
            embedding_space_label=args.embedding_space_label,
            cluster_seed=args.cluster_seed,
        )
    elif args.command == "caption-anchors":
        result = caption_anchors(
            args.anchors,
            args.output,
            model_path=args.model_path,
            device=args.device,
            max_new_tokens=args.max_new_tokens,
            batch_size=args.batch_size,
        )
    elif args.command == "build-prompt-catalog":
        result = build_prompt_catalog_from_captions(
            args.captions,
            args.prompts,
            args.routes,
            catalog_id=args.catalog_id,
        )
    elif args.command == "select-fill-tasks":
        result = select_fill_tasks(args.tasks, args.cluster_summary, args.output)
    elif args.command == "build-prompt-quotas":
        result = build_prompt_quotas(
            args.cluster_summary,
            args.category_map,
            args.output_dir,
            target_t2i_count=args.target_t2i_count,
        )
    elif args.command == "prepare-current-caption-anchors":
        result = prepare_current_caption_anchors(
            args.representatives,
            args.output,
            reference_count=args.reference_count,
            expected_clusters=args.expected_clusters,
            representatives_per_cluster=args.representatives_per_cluster,
            embedding_space_label=args.embedding_space_label,
            cluster_seed=args.cluster_seed,
        )
    elif args.command == "build-full-regeneration-tasks":
        result = build_full_regeneration_tasks(
            args.prompts,
            args.routes,
            args.category_map,
            args.quota_config,
            args.plan_config,
            args.generator_templates,
            args.output,
            args.report_dir,
        )
    elif args.command == "extract-images":
        result = extract_image_embeddings(
            args.manifest,
            args.output,
            model_id=args.model_id,
            device=args.device,
            batch_size=args.batch_size,
            workers=args.workers,
            local_files_only=not args.allow_download,
            overwrite=args.overwrite,
        )
    elif args.command == "extract-text":
        result = extract_text_embeddings(
            args.manifest,
            args.output,
            model_id=args.model_id,
            device=args.device,
            batch_size=args.batch_size,
            local_files_only=not args.allow_download,
            overwrite=args.overwrite,
        )
    elif args.command == "analyze":
        result = analyze_alignment(
            args.camera_manifest,
            args.camera_embeddings,
            args.output_dir,
            candidate_manifest_path=args.candidate_manifest,
            candidate_embeddings_path=args.candidate_embeddings,
            clusters=args.clusters,
            desired_count=args.desired_count,
            representative_count=args.representative_count,
            seed=args.seed,
            max_weight=args.max_weight,
            embedding_space_label=args.embedding_space_label,
            camera_input_format=args.camera_input_format,
        )
    else:
        raise AssertionError(args.command)
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
