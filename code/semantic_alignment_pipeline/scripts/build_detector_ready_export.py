#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from semantic_alignment.detector_ready import build_detector_ready_dataset


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build a shortcut-controlled RAISE + T2I export")
    parser.add_argument("--camera-manifest", type=Path, required=True)
    parser.add_argument("--camera-assignments", type=Path, required=True)
    parser.add_argument("--generated-manifest", type=Path, required=True)
    parser.add_argument("--candidate-weights", type=Path, required=True)
    parser.add_argument("--selected-candidates", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--namespace", default="raise_t2i_detector_ready_v1_20260720")
    parser.add_argument("--width", type=int, default=1024)
    parser.add_argument("--height", type=int, default=768)
    parser.add_argument("--quality", type=int, default=95)
    parser.add_argument("--workers", type=int, default=16)
    parser.add_argument("--split-seed", type=int, default=20260720)
    parser.add_argument("--overwrite", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    report = build_detector_ready_dataset(
        camera_manifest_path=args.camera_manifest,
        camera_assignments_path=args.camera_assignments,
        generated_manifest_path=args.generated_manifest,
        candidate_weights_path=args.candidate_weights,
        selected_candidates_path=args.selected_candidates,
        output_root=args.output_root,
        namespace=args.namespace,
        width=args.width,
        height=args.height,
        quality=args.quality,
        workers=args.workers,
        split_seed=args.split_seed,
        overwrite=args.overwrite,
    )
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
