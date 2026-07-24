from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

import numpy as np

from .io import read_jsonl, sha256_file, write_json, write_jsonl


def _feature_tensor(value: Any) -> Any:
    if hasattr(value, "pooler_output"):
        return value.pooler_output
    return value


def _load_clip(model_id: str, device: str, local_files_only: bool) -> tuple[Any, Any, Any]:
    try:
        import torch
        from transformers import AutoProcessor, CLIPModel
    except ImportError as exc:
        raise RuntimeError("extracting embeddings requires torch and transformers") from exc
    model = CLIPModel.from_pretrained(model_id, local_files_only=local_files_only)
    processor = AutoProcessor.from_pretrained(model_id, local_files_only=local_files_only)
    model.eval().to(device)
    return torch, model, processor


def _prepare_output(
    manifest_path: Path,
    output_path: Path,
    model_id: str,
    count: int,
    dimension: int,
    overwrite: bool,
) -> tuple[np.memmap | None, int, dict[str, Any]]:
    metadata_path = output_path.with_suffix(output_path.suffix + ".meta.json")
    progress_path = output_path.with_suffix(output_path.suffix + ".progress.json")
    partial_path = output_path.with_suffix(output_path.suffix + ".partial")
    errors_path = output_path.with_suffix(output_path.suffix + ".errors.jsonl")
    fingerprint = sha256_file(manifest_path)
    metadata = {
        "schema_version": "clip_embedding_store_v1",
        "manifest_path": str(manifest_path.resolve()),
        "manifest_sha256": fingerprint,
        "model_id": model_id,
        "record_count": count,
        "embedding_dimension": dimension,
        "normalized": True,
    }
    if output_path.is_file() and metadata_path.is_file() and not overwrite:
        existing = __import__("json").loads(metadata_path.read_text(encoding="utf-8"))
        if all(existing.get(key) == metadata[key] for key in metadata):
            return None, count, metadata
        raise ValueError(f"existing embedding output does not match current manifest: {output_path}")
    if overwrite:
        for path in (output_path, metadata_path, progress_path, partial_path, errors_path):
            path.unlink(missing_ok=True)
    start = 0
    if partial_path.is_file() and progress_path.is_file():
        progress = __import__("json").loads(progress_path.read_text(encoding="utf-8"))
        if progress.get("manifest_sha256") != fingerprint or progress.get("model_id") != model_id:
            raise ValueError(f"stale partial embedding output: {partial_path}")
        start = int(progress.get("completed", 0))
        store = np.lib.format.open_memmap(partial_path, mode="r+", dtype=np.float32, shape=(count, dimension))
    else:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        store = np.lib.format.open_memmap(partial_path, mode="w+", dtype=np.float32, shape=(count, dimension))
    return store, start, metadata


def _extract(
    manifest_path: Path,
    output_path: Path,
    *,
    model_id: str,
    device: str,
    batch_size: int,
    local_files_only: bool,
    overwrite: bool,
    batch_loader: Callable[[list[dict[str, Any]], Any], dict[str, Any]],
    feature_method: str,
) -> dict[str, Any]:
    records = read_jsonl(manifest_path)
    if not records:
        raise ValueError(f"manifest is empty: {manifest_path}")
    torch, model, processor = _load_clip(model_id, device, local_files_only)
    dimension = int(model.config.projection_dim)
    store, start, metadata = _prepare_output(
        manifest_path, output_path, model_id, len(records), dimension, overwrite
    )
    if store is None:
        return {"records": len(records), "output": str(output_path), "status": "already_complete"}
    progress_path = output_path.with_suffix(output_path.suffix + ".progress.json")
    partial_path = output_path.with_suffix(output_path.suffix + ".partial")
    errors_path = output_path.with_suffix(output_path.suffix + ".errors.jsonl")
    errors = {
        int(record["record_index"]): record
        for record in (read_jsonl(errors_path) if errors_path.is_file() else [])
    }
    method = getattr(model, feature_method)
    for index in range(start, len(records), batch_size):
        batch = records[index : index + batch_size]
        inputs = batch_loader(batch, processor)
        batch_errors = inputs.pop("__errors__", [])
        inputs = {key: value.to(device) for key, value in inputs.items()}
        with torch.inference_mode():
            features = _feature_tensor(method(**inputs))
            features = features / features.norm(dim=-1, keepdim=True).clamp_min(1e-12)
        array = features.detach().float().cpu().numpy()
        for error in batch_errors:
            offset = int(error["batch_offset"])
            record_index = index + offset
            array[offset] = np.nan
            errors[record_index] = {
                "record_index": record_index,
                "image_id": batch[offset].get("image_id"),
                "image_path": batch[offset].get("image_path"),
                "error_type": error["error_type"],
                "error_message": error["error_message"],
            }
        store[index : index + len(batch)] = array
        store.flush()
        if batch_errors:
            write_jsonl(errors_path, (errors[key] for key in sorted(errors)))
        write_json(
            progress_path,
            {
                "manifest_sha256": metadata["manifest_sha256"],
                "model_id": model_id,
                "completed": index + len(batch),
                "total": len(records),
            },
        )
    del store
    os.replace(partial_path, output_path)
    metadata["failed_record_count"] = len(errors)
    metadata["errors_path"] = str(errors_path) if errors else None
    write_json(output_path.with_suffix(output_path.suffix + ".meta.json"), metadata)
    progress_path.unlink(missing_ok=True)
    return {"records": len(records), "output": str(output_path), "status": "complete"}


def extract_image_embeddings(
    manifest_path: Path,
    output_path: Path,
    *,
    model_id: str,
    device: str,
    batch_size: int,
    workers: int,
    local_files_only: bool,
    overwrite: bool,
) -> dict[str, Any]:
    from PIL import Image, ImageOps

    Image.MAX_IMAGE_PIXELS = None

    def load_one(record: dict[str, Any]) -> tuple[Any | None, dict[str, str] | None]:
        image_path = record.get("image_path")
        if not image_path:
            return None, {"error_type": "ValueError", "error_message": "record has no image_path"}
        try:
            with Image.open(image_path) as source:
                return ImageOps.exif_transpose(source).convert("RGB"), None
        except Exception as exc:
            return None, {"error_type": type(exc).__name__, "error_message": str(exc)}

    executor = ThreadPoolExecutor(max_workers=workers) if workers > 1 else None

    def load(batch: list[dict[str, Any]], processor: Any) -> dict[str, Any]:
        if executor:
            loaded = list(executor.map(load_one, batch))
        else:
            loaded = [load_one(record) for record in batch]
        images = []
        errors = []
        for offset, (image, error) in enumerate(loaded):
            if image is None:
                image = Image.new("RGB", (224, 224))
                errors.append({"batch_offset": offset, **(error or {})})
            images.append(image)
        try:
            inputs = processor(images=images, return_tensors="pt")
            inputs["__errors__"] = errors
            return inputs
        finally:
            for image in images:
                image.close()

    try:
        return _extract(
            manifest_path,
            output_path,
            model_id=model_id,
            device=device,
            batch_size=batch_size,
            local_files_only=local_files_only,
            overwrite=overwrite,
            batch_loader=load,
            feature_method="get_image_features",
        )
    finally:
        if executor:
            executor.shutdown(wait=True, cancel_futures=True)


def extract_text_embeddings(
    manifest_path: Path,
    output_path: Path,
    *,
    model_id: str,
    device: str,
    batch_size: int,
    local_files_only: bool,
    overwrite: bool,
) -> dict[str, Any]:
    def load(batch: list[dict[str, Any]], processor: Any) -> dict[str, Any]:
        texts = [str(record.get("text") or record.get("prompt_text") or "") for record in batch]
        if any(not text for text in texts):
            raise ValueError("text manifest contains an empty record")
        return processor(text=texts, padding=True, truncation=True, return_tensors="pt")

    return _extract(
        manifest_path,
        output_path,
        model_id=model_id,
        device=device,
        batch_size=batch_size,
        local_files_only=local_files_only,
        overwrite=overwrite,
        batch_loader=load,
        feature_method="get_text_features",
    )
