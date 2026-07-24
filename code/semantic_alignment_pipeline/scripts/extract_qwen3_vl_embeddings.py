#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np


DEFAULT_INSTRUCTION = (
    "Represent this image for semantic distribution measurement of camera photographs, "
    "focusing on scene, subjects, activities, lighting, composition, texture, and "
    "photographic conditions."
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Extract resumable Qwen3-VL image embeddings or merge contiguous shards"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    extract = subparsers.add_parser("extract")
    extract.add_argument("--manifest", type=Path, required=True)
    extract.add_argument("--output", type=Path, required=True)
    extract.add_argument("--model-path", type=Path, required=True)
    extract.add_argument("--start", type=int, default=0)
    extract.add_argument("--end", type=int)
    extract.add_argument("--batch-size", type=int, default=8)
    extract.add_argument("--workers", type=int, default=8)
    extract.add_argument("--max-edge", type=int, default=512)
    extract.add_argument("--max-pixels", type=int, default=512 * 512)
    extract.add_argument("--instruction", default=DEFAULT_INSTRUCTION)
    extract.add_argument("--dtype", choices=("bfloat16", "float16", "float32"), default="bfloat16")
    extract.add_argument("--attn-implementation", default="sdpa")
    extract.add_argument("--overwrite", action="store_true")

    merge = subparsers.add_parser("merge")
    merge.add_argument("--manifest", type=Path, required=True)
    merge.add_argument("--output", type=Path, required=True)
    merge.add_argument("--parts", type=Path, nargs="+", required=True)
    merge.add_argument("--overwrite", action="store_true")
    return parser.parse_args()


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def write_jsonl(path: Path, values: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        for value in values:
            handle.write(json.dumps(value, sort_keys=True) + "\n")
    os.replace(temporary, path)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def load_embedder_class(model_path: Path) -> Any:
    script = model_path / "scripts" / "qwen3_vl_embedding.py"
    if not script.is_file():
        raise FileNotFoundError(f"official Qwen embedding script is missing: {script}")
    spec = importlib.util.spec_from_file_location("qwen3_vl_embedding_official", script)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import Qwen embedding script: {script}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module.Qwen3VLEmbedder


def load_image(path: str, max_edge: int) -> Any:
    from PIL import Image, ImageOps

    Image.MAX_IMAGE_PIXELS = None
    with Image.open(path) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
        image.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
        return image.copy()


def try_load_image(record: dict[str, Any], max_edge: int) -> tuple[Any | None, dict[str, Any] | None]:
    image_path = record.get("image_path")
    try:
        if not image_path:
            raise ValueError("record has no image_path")
        return load_image(str(image_path), max_edge), None
    except Exception as exc:
        return None, {
            "image_id": record.get("image_id"),
            "image_path": image_path,
            "error_type": type(exc).__name__,
            "error_message": str(exc),
        }


def output_paths(output: Path) -> dict[str, Path]:
    return {
        "metadata": output.with_suffix(output.suffix + ".meta.json"),
        "progress": output.with_suffix(output.suffix + ".progress.json"),
        "partial": output.with_suffix(output.suffix + ".partial"),
        "errors": output.with_suffix(output.suffix + ".errors.jsonl"),
    }


def embed_valid_batch(embedder: Any, images: list[Any], instruction: str) -> np.ndarray:
    inputs = [{"image": image, "instruction": instruction} for image in images]
    embeddings = embedder.process(inputs, normalize=True)
    values = embeddings.detach().float().cpu().numpy()
    norms = np.linalg.norm(values, axis=1, keepdims=True)
    return values / np.clip(norms, 1e-12, None)


def extract(args: argparse.Namespace) -> dict[str, Any]:
    import torch

    records = read_jsonl(args.manifest)
    end = len(records) if args.end is None else args.end
    if not 0 <= args.start < end <= len(records):
        raise ValueError(f"invalid shard [{args.start}, {end}) for {len(records)} records")
    if args.batch_size < 1:
        raise ValueError("batch size must be positive")
    if args.workers < 1:
        raise ValueError("workers must be positive")

    model_script = args.model_path / "scripts" / "qwen3_vl_embedding.py"
    model_weights = args.model_path / "model.safetensors"
    metadata = {
        "schema_version": "qwen3_vl_embedding_store_v1",
        "manifest_path": str(args.manifest.resolve()),
        "manifest_sha256": sha256_file(args.manifest),
        "manifest_record_count": len(records),
        "model_path": str(args.model_path.resolve()),
        "extractor_sha256": sha256_file(Path(__file__).resolve()),
        "model_script_sha256": sha256_file(model_script),
        "model_weights_sha256": sha256_file(model_weights),
        "instruction": args.instruction,
        "dtype": args.dtype,
        "attn_implementation": args.attn_implementation,
        "max_edge": args.max_edge,
        "max_pixels": args.max_pixels,
        "decode_workers": args.workers,
        "normalized": True,
        "embedding_dimension": 2048,
        "shard_start": args.start,
        "shard_end": end,
        "shard_record_count": end - args.start,
    }
    paths = output_paths(args.output)
    if args.overwrite:
        for path in (args.output, *paths.values()):
            path.unlink(missing_ok=True)
    if args.output.is_file() and paths["metadata"].is_file():
        existing = json.loads(paths["metadata"].read_text(encoding="utf-8"))
        expected_keys = (
            "manifest_sha256", "extractor_sha256", "model_script_sha256",
            "model_weights_sha256", "instruction", "dtype", "attn_implementation",
            "max_edge", "max_pixels", "shard_start", "shard_end",
        )
        if all(existing.get(key) == metadata[key] for key in expected_keys):
            return {"status": "already_complete", "output": str(args.output), **metadata}
        raise ValueError(f"existing output has incompatible metadata: {args.output}")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    completed = args.start
    errors: dict[int, dict[str, Any]] = {}
    if paths["partial"].is_file() and paths["progress"].is_file():
        progress = json.loads(paths["progress"].read_text(encoding="utf-8"))
        expected = (metadata["manifest_sha256"], metadata["model_weights_sha256"], args.start, end)
        observed = (
            progress.get("manifest_sha256"), progress.get("model_weights_sha256"),
            progress.get("shard_start"), progress.get("shard_end"),
        )
        if observed != expected:
            raise ValueError(f"stale partial output: {paths['partial']}")
        completed = int(progress["completed"])
        store = np.lib.format.open_memmap(
            paths["partial"], mode="r+", dtype=np.float32,
            shape=(end - args.start, metadata["embedding_dimension"]),
        )
        if paths["errors"].is_file():
            errors = {int(row["record_index"]): row for row in read_jsonl(paths["errors"])}
    else:
        store = np.lib.format.open_memmap(
            paths["partial"], mode="w+", dtype=np.float32,
            shape=(end - args.start, metadata["embedding_dimension"]),
        )
        store[:] = np.nan
        store.flush()

    dtype = getattr(torch, args.dtype)
    embedder_class = load_embedder_class(args.model_path)
    embedder = embedder_class(
        str(args.model_path),
        max_pixels=args.max_pixels,
        torch_dtype=dtype,
        attn_implementation=args.attn_implementation,
    )

    started = time.time()
    executor = ThreadPoolExecutor(max_workers=args.workers) if args.workers > 1 else None
    try:
        for batch_start in range(completed, end, args.batch_size):
            batch_end = min(batch_start + args.batch_size, end)
            batch = records[batch_start:batch_end]
            if executor:
                loaded = list(executor.map(lambda record: try_load_image(record, args.max_edge), batch))
            else:
                loaded = [try_load_image(record, args.max_edge) for record in batch]
            valid_images: list[Any] = []
            valid_offsets: list[int] = []
            for offset, (image, error) in enumerate(loaded):
                if image is None:
                    record_index = batch_start + offset
                    errors[record_index] = {"record_index": record_index, **(error or {})}
                    continue
                valid_images.append(image)
                valid_offsets.append(offset)

            array = np.full(
                (len(batch), metadata["embedding_dimension"]), np.nan, dtype=np.float32
            )
            if valid_images:
                try:
                    values = embed_valid_batch(embedder, valid_images, args.instruction)
                    array[valid_offsets] = values
                except Exception:
                    for image, offset in zip(valid_images, valid_offsets):
                        try:
                            array[offset] = embed_valid_batch(embedder, [image], args.instruction)[0]
                        except Exception as exc:
                            record_index = batch_start + offset
                            record = batch[offset]
                            errors[record_index] = {
                                "record_index": record_index,
                                "image_id": record.get("image_id"),
                                "image_path": record.get("image_path"),
                                "error_type": type(exc).__name__,
                                "error_message": str(exc),
                            }
            for image in valid_images:
                image.close()

            local_start = batch_start - args.start
            store[local_start : local_start + len(batch)] = array
            store.flush()
            if errors:
                write_jsonl(paths["errors"], [errors[index] for index in sorted(errors)])
            write_json(
                paths["progress"],
                {
                    "manifest_sha256": metadata["manifest_sha256"],
                    "model_weights_sha256": metadata["model_weights_sha256"],
                    "shard_start": args.start,
                    "shard_end": end,
                    "completed": batch_end,
                    "failed_record_count": len(errors),
                    "elapsed_seconds": time.time() - started,
                },
            )
            if batch_end == end or (batch_end - args.start) % (args.batch_size * 10) == 0:
                print(
                    json.dumps(
                        {
                            "completed": batch_end,
                            "shard_end": end,
                            "failed": len(errors),
                            "elapsed_seconds": round(time.time() - started, 1),
                        },
                        sort_keys=True,
                    ),
                    flush=True,
                )
    finally:
        if executor:
            executor.shutdown(wait=True, cancel_futures=True)

    del store
    os.replace(paths["partial"], args.output)
    metadata["failed_record_count"] = len(errors)
    metadata["completed_at_unix"] = time.time()
    write_json(paths["metadata"], metadata)
    paths["progress"].unlink(missing_ok=True)
    return {"status": "complete", "output": str(args.output), **metadata}


def merge(args: argparse.Namespace) -> dict[str, Any]:
    records = read_jsonl(args.manifest)
    manifest_sha256 = sha256_file(args.manifest)
    parts: list[tuple[dict[str, Any], Path]] = []
    for part in args.parts:
        metadata_path = output_paths(part)["metadata"]
        if not part.is_file() or not metadata_path.is_file():
            raise FileNotFoundError(f"part or metadata is missing: {part}")
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        if metadata.get("manifest_sha256") != manifest_sha256:
            raise ValueError(f"manifest fingerprint mismatch: {part}")
        parts.append((metadata, part))
    parts.sort(key=lambda item: int(item[0]["shard_start"]))
    expected_start = 0
    for metadata, part in parts:
        if int(metadata["shard_start"]) != expected_start:
            raise ValueError(f"non-contiguous part at {part}; expected start {expected_start}")
        expected_start = int(metadata["shard_end"])
    if expected_start != len(records):
        raise ValueError(f"parts cover {expected_start} of {len(records)} manifest records")

    first = parts[0][0]
    compatibility_keys = (
        "extractor_sha256", "model_script_sha256", "model_weights_sha256", "instruction",
        "dtype", "attn_implementation", "max_edge", "max_pixels", "embedding_dimension",
    )
    for metadata, part in parts[1:]:
        if any(metadata.get(key) != first.get(key) for key in compatibility_keys):
            raise ValueError(f"incompatible embedding part: {part}")

    if args.output.exists() and not args.overwrite:
        raise FileExistsError(args.output)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    paths = output_paths(args.output)
    for path in (args.output, paths["partial"], paths["metadata"]):
        path.unlink(missing_ok=True)
    dimension = int(first["embedding_dimension"])
    store = np.lib.format.open_memmap(
        paths["partial"], mode="w+", dtype=np.float32, shape=(len(records), dimension)
    )
    failed = 0
    for metadata, part in parts:
        start, end = int(metadata["shard_start"]), int(metadata["shard_end"])
        values = np.load(part, mmap_mode="r")
        if values.shape != (end - start, dimension):
            raise ValueError(f"unexpected part shape {values.shape}: {part}")
        store[start:end] = values
        failed += int(metadata.get("failed_record_count", 0))
    store.flush()
    del store
    os.replace(paths["partial"], args.output)
    metadata = {
        **{key: first[key] for key in compatibility_keys},
        "schema_version": "qwen3_vl_embedding_store_v1",
        "manifest_path": str(args.manifest.resolve()),
        "manifest_sha256": manifest_sha256,
        "manifest_record_count": len(records),
        "record_count": len(records),
        "normalized": True,
        "failed_record_count": failed,
        "parts": [str(part) for _, part in parts],
        "completed_at_unix": time.time(),
    }
    write_json(paths["metadata"], metadata)
    return {"status": "complete", "output": str(args.output), **metadata}


def main() -> int:
    args = parse_args()
    result = extract(args) if args.command == "extract" else merge(args)
    print(json.dumps(result, indent=2, sort_keys=True), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
