#!/usr/bin/env python3
"""Resume frozen CS4487 Seedream tasks against the official Ark API."""
from __future__ import annotations

import argparse
import base64
import getpass
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PIL import Image

ENDPOINT = "https://ark.cn-beijing.volces.com/api/v3/images/generations"
MODEL = "doubao-seedream-5-0-pro-260628"


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def encode_image(path: Path) -> str:
    from io import BytesIO

    with Image.open(path) as image:
        image = image.convert("RGB")
        buffer = BytesIO()
        image.save(buffer, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def request_json(api_key: str, payload: dict[str, Any], timeout: int) -> tuple[dict[str, Any], dict[str, str]]:
    request = urllib.request.Request(
        ENDPOINT,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        method="POST",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8")), dict(response.headers)
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Ark HTTP {exc.code}") from None
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Ark transport error: {type(exc.reason).__name__}") from None


def save_image(response: dict[str, Any], output_path: Path, source_size: tuple[int, int]) -> tuple[tuple[int, int], Path]:
    data = response.get("data") or []
    item = data[0] if data else {}
    if item.get("b64_json"):
        raw = base64.b64decode(item["b64_json"])
    elif item.get("url"):
        with urllib.request.urlopen(
            urllib.request.Request(item["url"], headers={"User-Agent": "formation-history-seedream/1.0"}),
            timeout=300,
        ) as handle:
            raw = handle.read()
    else:
        raise RuntimeError("Ark response did not contain an image")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    native_path = output_path.with_name(output_path.stem + ".native.png")
    native_path.write_bytes(raw)
    with Image.open(native_path) as image:
        image.load()
        provider_size = image.size
        image = image.convert("RGB")
        if image.size != source_size:
            image = image.resize(source_size, Image.Resampling.LANCZOS)
        image.save(output_path, "PNG")
    return provider_size, native_path


def append_jsonl(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        handle.flush()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--source-root", type=Path, required=True, help="Directory containing images/<filename>")
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--size", default="2K")
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--limit", type=int, help="Optional maximum number of attempted tasks")
    args = parser.parse_args()

    api_key = os.environ.get("ARK_API_KEY") or getpass.getpass("Ark API key (hidden): ")
    if not api_key:
        raise RuntimeError("ARK_API_KEY was empty")

    ledger = args.output_root / "editor_ledger.jsonl"
    tasks = [json.loads(line) for line in args.manifest.read_text(encoding="utf-8").splitlines() if line.strip()]
    attempted = 0
    for task in tasks:
        task_id = task["task_id"]
        output_path = args.output_root / "outputs" / f"{task_id}.png"
        metadata_path = args.output_root / "metadata" / f"{task_id}.json"
        if output_path.is_file():
            print(f"{task_id}: skipped_existing_output", flush=True)
            continue
        if args.limit is not None and attempted >= args.limit:
            break
        source_path = args.source_root / "images" / task["source_image_filename"]
        if not source_path.is_file():
            raise FileNotFoundError(f"source image not found: {source_path}")

        started = time.time()
        record: dict[str, Any] = {
            "task_id": task_id,
            "sample_id": task.get("sample_id"),
            "method_id": "seedream_50_pro_edit",
            "model": MODEL,
            "source_image_filename": task["source_image_filename"],
            "remote_output_path": task.get("remote_output_path"),
            "remote_metadata_path": task.get("remote_metadata_path"),
            "review_source": "automatic",
            "reviewer": "official Volcengine Ark Seedream adapter",
            "blind": False,
            "started_at_utc": utc_now(),
        }
        try:
            payload = {
                "model": MODEL,
                "prompt": task["prompt"],
                "image": encode_image(source_path),
                "size": args.size,
                "output_format": "png",
                "response_format": "url",
                "watermark": False,
            }
            response, headers = request_json(api_key, payload, args.timeout)
            with Image.open(source_path) as source:
                source_size = source.size
            provider_size, native_path = save_image(response, output_path, source_size)
            request_id = headers.get("x-request-id") or headers.get("X-Request-Id") or response.get("id") or response.get("request_id")
            metadata = {
                "schema_version": "photographic_compatibility_seedream_volcengine_edit_v1",
                "provider": "volcengine_ark",
                "endpoint": ENDPOINT,
                "model_slug": MODEL,
                "request_id": request_id,
                "requested_size": args.size,
                "provider_output_size": list(provider_size),
                "actual_size": list(source_size),
                "source_size": list(source_size),
                "output_format": "png",
                "response_format": "url",
                "watermark": False,
                "usage": response.get("usage"),
                "native_output_path": str(native_path),
                "elapsed_seconds": round(time.time() - started, 3),
                "completed_at_utc": utc_now(),
                "review_source": "automatic",
                "reviewer": "official Volcengine Ark Seedream adapter",
                "blind": False,
            }
            metadata_path.parent.mkdir(parents=True, exist_ok=True)
            metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            record.update({"status": "completed", "output_path": str(output_path), "metadata_path": str(metadata_path), "api_metadata": metadata})
        except Exception as exc:
            record.update({"status": "failed", "error": f"{type(exc).__name__}: {exc}"})
        record["completed_at_utc"] = utc_now()
        append_jsonl(ledger, record)
        attempted += 1
        print(f"{task_id}: {record['status']}", flush=True)


if __name__ == "__main__":
    main()
