from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from PIL import Image, ImageOps


RUN_ID = "fhv2-p2-p9-pilot-v2-20260727"
SCHEMA_VERSION = "fhv2_pilot_v2_artifact_v1"
PRODUCTION_SIZE = 1024
DETECTOR_SIZE = 896
PILOT_MARKER = Path("CONTROL/PILOT_ONLY_DO_NOT_PROMOTE.json")


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def decoded_pixel_sha256(image: Image.Image) -> str:
    rgb = image.convert("RGB")
    header = f"RGB\0{rgb.width}x{rgb.height}\0".encode("ascii")
    return sha256_bytes(header + rgb.tobytes())


def save_png(image: Image.Image, path: Path) -> dict[str, Any]:
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, "PNG", optimize=False, compress_level=4)
    with Image.open(path) as opened:
        opened.load()
        return {
            "path": str(path),
            "file_sha256": sha256_file(path),
            "decoded_pixel_sha256": decoded_pixel_sha256(opened),
            "size": list(opened.size),
            "mode": opened.mode,
            "metadata_keys": sorted(opened.info),
        }


def normalize_1024(path: Path) -> Image.Image:
    with Image.open(path) as opened:
        image = ImageOps.exif_transpose(opened).convert("RGB")
    return ImageOps.fit(
        image,
        (PRODUCTION_SIZE, PRODUCTION_SIZE),
        method=Image.Resampling.LANCZOS,
        centering=(0.5, 0.5),
    )


def ensure_pilot_root(root: Path) -> Path:
    root = root.resolve()
    marker = root / PILOT_MARKER
    if not marker.is_file():
        raise RuntimeError(f"pilot-only marker is missing: {marker}")
    payload = json.loads(marker.read_text(encoding="utf-8"))
    if payload.get("run_id") != RUN_ID:
        raise RuntimeError("pilot marker belongs to a different run")
    if payload.get("quota_credit") != 0 or payload.get("formal_admission") is not False:
        raise RuntimeError("pilot marker does not enforce quota-zero/no-admission")
    return root


def refuse_existing(paths: Iterable[Path]) -> None:
    existing = [str(path) for path in paths if path.exists()]
    if existing:
        raise FileExistsError("refusing to overwrite existing artifacts: " + ", ".join(existing))


def write_json(path: Path, value: Any, *, exclusive: bool = True) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | (os.O_EXCL if exclusive else os.O_TRUNC)
    with os.fdopen(os.open(path, flags, 0o644), "w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")


def write_jsonl(path: Path, rows: Iterable[dict[str, Any]], *, exclusive: bool = True) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | (os.O_EXCL if exclusive else os.O_TRUNC)
    with os.fdopen(os.open(path, flags, 0o644), "w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(canonical_json(row) + "\n")


def append_jsonl(path: Path, row: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(canonical_json(row) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def relative(root: Path, path: Path) -> str:
    return str(path.resolve().relative_to(root.resolve()))


def attempt_record(
    *,
    attempt_id: str,
    stage: str,
    status: str,
    inputs: list[dict[str, Any]],
    outputs: list[dict[str, Any]],
    recipe: dict[str, Any],
    failure_code: str | None = None,
) -> dict[str, Any]:
    return {
        "schema_version": "fhv2_pilot_attempt_v2",
        "run_id": RUN_ID,
        "attempt_id": attempt_id,
        "stage": stage,
        "attempt_index": 1,
        "status": status,
        "failure_code": failure_code,
        "quota_credit": 0,
        "sample_role": "pilot_only",
        "formal_admission": False,
        "inputs": inputs,
        "outputs": outputs,
        "recipe": recipe,
        "recorded_at": utc_now(),
    }
