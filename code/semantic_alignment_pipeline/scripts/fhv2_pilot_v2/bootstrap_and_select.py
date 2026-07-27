#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import platform
import sys
from collections import defaultdict
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, __version__ as pillow_version

from common import (
    PILOT_MARKER,
    RUN_ID,
    SCHEMA_VERSION,
    normalize_1024,
    save_png,
    sha256_file,
    utc_now,
    write_json,
    write_jsonl,
)


DEFAULT_CLUSTERS = (2, 3, 4, 5, 9, 11, 16, 25, 33, 35, 42, 46, 48, 53, 56, 62)


def bootstrap(root: Path) -> None:
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    contents = list(root.iterdir())
    if contents:
        raise RuntimeError(f"second-round root is not empty: {root}")
    directories = [
        "CONTROL/contracts",
        "CONTROL/workflow_snapshot",
        "attempts",
        "manifests",
        "shared/envs",
        "shared/source_selection",
        "shared/inputs_1024",
        "shared/traces",
        "shared/qwen/gold",
        "shared/qwen/requests",
        "shared/qwen/results",
        "shared/qwen/evidence",
        "reports/assets",
        "results",
        "records",
        "logs",
    ]
    for part in range(2, 10):
        directories.extend(
            [
                f"p{part}/inputs_1024",
                f"p{part}/outputs_1024",
                f"p{part}/detector_views_896_png",
                f"p{part}/labels_1024",
                f"p{part}/targets_896",
                f"p{part}/layers",
                f"p{part}/evidence",
                f"p{part}/qa",
                f"p{part}/results",
                f"p{part}/logs",
                f"p{part}/rejects",
            ]
        )
    for relative in directories:
        (root / relative).mkdir(parents=True, exist_ok=False)
    marker = {
        "schema_version": "fhv2_pilot_only_boundary_v2",
        "run_id": RUN_ID,
        "root": str(root),
        "created_at": utc_now(),
        "purpose": "second_round_visual_and_capability_pilot_only",
        "quota_credit": 0,
        "sample_role": "pilot_only",
        "formal_admission": False,
        "promotion_authorized": False,
        "write_back_authorized": False,
        "first_pilot": {
            "path": "/data0/xzp/dataset/formation-history-v2-pilots/p2-p9-pilot-v1-20260726",
            "access": "read_only_baseline",
            "visual_payload_reuse": "forbidden",
        },
    }
    write_json(root / PILOT_MARKER, marker)
    run_manifest = {
        "schema_version": SCHEMA_VERSION,
        "run_id": RUN_ID,
        "created_at": utc_now(),
        "host": platform.node(),
        "python": platform.python_version(),
        "pillow": pillow_version,
        "parts": list(range(2, 10)),
        "directions": ["mask_workflow", "editor_qualification", "compositing_placement"],
        "qwen_policy": {
            "calibration_status": "unvalidated",
            "review_mode": "shadow_only",
            "formal_admission_authorized": False,
        },
        "quota_credit": 0,
        "formal_admission": False,
    }
    write_json(root / "manifests/pilot_run_manifest_v2.json", run_manifest)
    write_jsonl(root / "attempts/attempt_ledger.jsonl", [])


def load_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def select_sources(
    root: Path,
    representatives: Path,
    review_ledger: Path,
    source_manifests: list[Path],
    clusters: tuple[int, ...],
    per_cluster: int,
    artifact_version: str,
) -> None:
    marker = root / PILOT_MARKER
    if not marker.is_file():
        raise RuntimeError("bootstrap must run before source selection")
    reviews = {row["cluster_id"]: row for row in load_jsonl(review_ledger)}
    source_by_id: dict[str, dict] = {}
    for manifest in source_manifests:
        for row in load_jsonl(manifest):
            for key in (row.get("content_group_id"), row.get("image_id")):
                if key:
                    source_by_id[key] = row
    grouped_candidates: dict[int, list[dict]] = defaultdict(list)
    for row in load_jsonl(representatives):
        cluster_id = int(row["cluster_id"])
        if cluster_id in clusters and int(row["rank"]) <= per_cluster:
            grouped_candidates[cluster_id].append(row)
    grouped: dict[int, list[dict]] = {}
    for cluster, rows in grouped_candidates.items():
        ordered = sorted(
            rows,
            key=lambda row: (
                0 if row["representative_scope"] == "all" else 1,
                int(row["rank"]),
                row["representative_scope"],
                row["lineage_root_id"],
            ),
        )
        unique_rows = []
        seen_roots: set[str] = set()
        for row in ordered:
            if row["lineage_root_id"] in seen_roots:
                continue
            seen_roots.add(row["lineage_root_id"])
            unique_rows.append(row)
            if len(unique_rows) == per_cluster:
                break
        grouped[cluster] = unique_rows
    missing = [cluster for cluster in clusters if len(grouped[cluster]) < per_cluster]
    if missing:
        raise RuntimeError(f"not enough representatives for clusters: {missing}")

    output_rows: list[dict] = []
    tiles: list[tuple[Image.Image, str, str]] = []
    for cluster in clusters:
        review = reviews[cluster]
        if not review.get("prompt_use_authorized"):
            raise RuntimeError(f"cluster {cluster} lacks manual authorization")
        for slot, representative in enumerate(grouped[cluster], start=1):
            root_id = representative["lineage_root_id"]
            source = source_by_id.get(root_id)
            if source is None:
                raise RuntimeError(f"source manifest lacks representative {root_id}")
            source_path = Path(source["image_path"])
            if not source_path.is_file():
                raise FileNotFoundError(source_path)
            candidate_id = f"c{cluster:02d}_s{slot:02d}"
            normalized_path = root / "shared/source_selection" / f"normalized_1024_{artifact_version}" / f"{candidate_id}.png"
            artifact = save_png(normalize_1024(source_path), normalized_path)
            output_rows.append(
                {
                    "schema_version": "fhv2_pilot_source_candidate_v2",
                    "candidate_id": candidate_id,
                    "cluster_id": cluster,
                    "cluster_summary": review["reviewed_summary"],
                    "representative_rank": int(representative["rank"]),
                    "representative_scope": representative["representative_scope"],
                    "candidate_slot": slot,
                    "lineage_root_id": root_id,
                    "dataset": source["dataset"],
                    "source_path": str(source_path),
                    "source_sha256": sha256_file(source_path),
                    "normalized_path": str(normalized_path),
                    "normalized_sha256": artifact["file_sha256"],
                    "selection_status": "candidate_requires_instance_freeze",
                    "quota_credit": 0,
                    "formal_admission": False,
                }
            )
            preview = Image.open(normalized_path).convert("RGB")
            preview.thumbnail((220, 220), Image.Resampling.LANCZOS)
            tiles.append((preview.copy(), candidate_id, review["reviewed_summary"]))

    manifest_path = root / "manifests" / f"source_candidates_object_clusters_{artifact_version}.jsonl"
    write_jsonl(manifest_path, output_rows)
    cols = 4
    cell_w, cell_h = 260, 280
    sheet_artifacts = []
    rows_per_sheet = 16
    for sheet_index, offset in enumerate(range(0, len(tiles), rows_per_sheet), start=1):
        chunk = tiles[offset:offset + rows_per_sheet]
        sheet = Image.new("RGB", (cols * cell_w, ((len(chunk) + cols - 1) // cols) * cell_h), "white")
        draw = ImageDraw.Draw(sheet)
        font = ImageFont.load_default()
        for index, (preview, candidate_id, summary) in enumerate(chunk):
            x = (index % cols) * cell_w
            y = (index // cols) * cell_h
            sheet.paste(preview, (x + (220 - preview.width) // 2, y))
            draw.text((x + 4, y + 224), candidate_id, fill="black", font=font)
            text = summary[:39] + ("..." if len(summary) > 39 else "")
            draw.text((x + 4, y + 242), text, fill="black", font=font)
        sheet_path = root / "shared/source_selection" / f"object_cluster_candidates_{artifact_version}_sheet_{sheet_index:02d}.png"
        sheet_artifacts.append(save_png(sheet, sheet_path))
    write_json(
        root / "shared/source_selection" / f"object_cluster_candidates_{artifact_version}.report.json",
        {
            "schema_version": "fhv2_pilot_source_selection_report_v2",
            "run_id": RUN_ID,
            "cluster_ids": list(clusters),
            "per_cluster": per_cluster,
            "candidate_count": len(output_rows),
            "manifest": str(manifest_path),
            "contact_sheets": sheet_artifacts,
            "next_gate": "human_freeze_target_description_and_instance_per_candidate",
            "quota_credit": 0,
            "formal_admission": False,
        },
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("bootstrap")
    init.add_argument("--root", type=Path, required=True)
    select = sub.add_parser("select-sources")
    select.add_argument("--root", type=Path, required=True)
    select.add_argument("--representatives", type=Path, required=True)
    select.add_argument("--review-ledger", type=Path, required=True)
    select.add_argument("--source-manifest", type=Path, action="append", required=True)
    select.add_argument("--clusters", default=",".join(str(value) for value in DEFAULT_CLUSTERS))
    select.add_argument("--per-cluster", type=int, default=4)
    select.add_argument("--artifact-version", default="v2_2")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.command == "bootstrap":
        bootstrap(args.root)
    else:
        clusters = tuple(int(value) for value in args.clusters.split(",") if value.strip())
        select_sources(
            args.root.resolve(),
            args.representatives.resolve(),
            args.review_ledger.resolve(),
            [path.resolve() for path in args.source_manifest],
            clusters,
            args.per_cluster,
            args.artifact_version,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
