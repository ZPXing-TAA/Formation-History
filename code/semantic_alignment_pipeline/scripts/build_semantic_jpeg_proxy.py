#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build normalized JPEG proxies for semantic audit")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--output-manifest", type=Path, required=True)
    parser.add_argument("--errors", type=Path, required=True)
    parser.add_argument("--max-edge", type=int, default=512)
    parser.add_argument("--quality", type=int, default=95)
    parser.add_argument("--workers", type=int, default=16)
    parser.add_argument("--overwrite", action="store_true")
    return parser.parse_args()


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def write_jsonl(path: Path, values: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        for value in values:
            handle.write(json.dumps(value, sort_keys=True) + "\n")
    os.replace(temporary, path)


def proxy_name(index: int, record: dict[str, Any]) -> str:
    identity = str(record.get("image_id") or record.get("task_id") or index)
    suffix = hashlib.sha1(identity.encode("utf-8")).hexdigest()[:12]
    return f"{index:08d}_{suffix}.jpg"


def convert_one(job: tuple[int, dict[str, Any], str, int, int, bool]) -> dict[str, Any]:
    from PIL import Image, ImageOps

    index, record, destination_text, max_edge, quality, overwrite = job
    source_path = record.get("image_path")
    destination = Path(destination_text)
    try:
        if not source_path:
            raise ValueError("record has no image_path")
        destination.parent.mkdir(parents=True, exist_ok=True)
        if overwrite or not destination.is_file():
            Image.MAX_IMAGE_PIXELS = None
            with Image.open(source_path) as source:
                image = ImageOps.exif_transpose(source).convert("RGB")
                image.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
                temporary = destination.with_suffix(destination.suffix + ".tmp")
                image.save(
                    temporary,
                    format="JPEG",
                    quality=quality,
                    subsampling=0,
                    optimize=False,
                    progressive=False,
                    exif=b"",
                )
                os.replace(temporary, destination)
                width, height = image.size
                image.close()
        else:
            with Image.open(destination) as image:
                width, height = image.size
                image.verify()
        output = {
            **record,
            "source_image_path": str(source_path),
            "image_path": str(destination),
            "semantic_proxy": {
                "schema_version": "semantic_jpeg_proxy_v1",
                "format": "JPEG",
                "max_edge": max_edge,
                "quality": quality,
                "subsampling": "4:4:4",
                "metadata_stripped": True,
                "width": width,
                "height": height,
            },
        }
        return {"status": "complete", "index": index, "record": output}
    except Exception as exc:
        return {
            "status": "failed",
            "index": index,
            "error": {
                "record_index": index,
                "image_id": record.get("image_id"),
                "image_path": source_path,
                "error_type": type(exc).__name__,
                "error_message": str(exc),
            },
        }


def main() -> int:
    args = parse_args()
    if args.max_edge < 32:
        raise ValueError("max edge must be at least 32")
    if not 1 <= args.quality <= 100:
        raise ValueError("quality must be in [1, 100]")
    if args.workers < 1:
        raise ValueError("workers must be positive")
    records = read_jsonl(args.manifest)
    args.output_root.mkdir(parents=True, exist_ok=True)
    jobs = [
        (
            index,
            record,
            str(args.output_root / proxy_name(index, record)),
            args.max_edge,
            args.quality,
            args.overwrite,
        )
        for index, record in enumerate(records)
    ]
    outputs: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        for completed, result in enumerate(executor.map(convert_one, jobs), start=1):
            if result["status"] == "complete":
                outputs.append(result["record"])
            else:
                errors.append(result["error"])
            if completed == len(jobs) or completed % 250 == 0:
                print(
                    json.dumps(
                        {"completed": completed, "total": len(jobs), "failed": len(errors)},
                        sort_keys=True,
                    ),
                    flush=True,
                )
    write_jsonl(args.output_manifest, outputs)
    write_jsonl(args.errors, errors)
    print(
        json.dumps(
            {
                "status": "complete",
                "input_records": len(records),
                "output_records": len(outputs),
                "failed_records": len(errors),
                "output_manifest": str(args.output_manifest),
                "errors": str(args.errors),
            },
            indent=2,
            sort_keys=True,
        ),
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
