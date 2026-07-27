#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import multiprocessing
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any


RAW_SUFFIXES = frozenset({".dng", ".nef"})
RAW_RECIPES: dict[str, dict[str, Any]] = {
    "camera_wb_srgb_autobright_v1_candidate": {
        "demosaic_algorithm": "AHD",
        "half_size": False,
        "four_color_rgb": False,
        "fbdd_noise_reduction": "Off",
        "median_filter_passes": 0,
        "use_camera_wb": True,
        "use_auto_wb": False,
        "missing_camera_wb_fallback": "daylight_whitebalance",
        "output_color": "sRGB",
        "output_bps": 8,
        "gamma": [2.4, 12.92],
        "no_auto_bright": False,
        "auto_bright_thr": 0.001,
        "adjust_maximum_thr": 0.75,
        "bright": 1.0,
        "highlight_mode": "Clip",
        "exp_shift": 1.0,
        "exp_preserve_highlights": 0.0,
        "no_auto_scale": False,
        "user_flip": None,
    },
    "camera_wb_srgb_noautobright_v1_candidate": {
        "demosaic_algorithm": "AHD",
        "half_size": False,
        "four_color_rgb": False,
        "fbdd_noise_reduction": "Off",
        "median_filter_passes": 0,
        "use_camera_wb": True,
        "use_auto_wb": False,
        "missing_camera_wb_fallback": "daylight_whitebalance",
        "output_color": "sRGB",
        "output_bps": 8,
        "gamma": [2.4, 12.92],
        "no_auto_bright": True,
        "auto_bright_thr": None,
        "adjust_maximum_thr": 0.75,
        "bright": 1.0,
        "highlight_mode": "Clip",
        "exp_shift": 1.0,
        "exp_preserve_highlights": 0.0,
        "no_auto_scale": False,
        "user_flip": None,
    },
}
# Promoted after the paired 256-image RAISE NEF/TIFF pilot. Keep the
# candidate IDs so the decision remains reproducible from the pilot outputs.
RAW_RECIPES["camera_wb_srgb_autobright_v1"] = dict(
    RAW_RECIPES["camera_wb_srgb_autobright_v1_candidate"]
)
DEFAULT_RAW_RECIPE = "camera_wb_srgb_autobright_v1"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build versioned JPEG proxies for multi-source semantic alignment"
    )
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--output-manifest", type=Path, required=True)
    parser.add_argument("--errors", type=Path, required=True)
    parser.add_argument("--max-edge", type=int, default=512)
    parser.add_argument("--quality", type=int, default=95)
    parser.add_argument("--workers", type=int, default=16)
    parser.add_argument("--max-records", type=int)
    parser.add_argument(
        "--raw-recipe",
        choices=sorted(RAW_RECIPES),
        default=DEFAULT_RAW_RECIPE,
    )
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
            handle.write(json.dumps(value, ensure_ascii=False, sort_keys=True) + "\n")
    os.replace(temporary, path)


def write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def sha256_path(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_sha256(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def is_raw_record(record: dict[str, Any]) -> bool:
    source_format = str(record.get("source_format") or "").strip().lower()
    path_suffix = Path(str(record.get("image_path") or "")).suffix.lower()
    return source_format in {"dng", "nef"} or path_suffix in RAW_SUFFIXES


def runtime_versions(require_raw: bool) -> dict[str, Any]:
    import PIL
    from PIL import features

    result: dict[str, Any] = {
        "python": __import__("platform").python_version(),
        "pillow": PIL.__version__,
        "libjpeg": features.version("jpg"),
        "lcms": features.version("littlecms2"),
        "rawpy": None,
        "libraw": None,
        "libraw_flags": None,
    }
    try:
        import rawpy
    except ImportError as exc:
        if require_raw:
            raise RuntimeError("NEF/DNG proxy generation requires rawpy") from exc
    else:
        result.update(
            {
                "rawpy": rawpy.__version__,
                "libraw": list(rawpy.libraw_version),
                "libraw_flags": dict(sorted(rawpy.flags.items())),
            }
        )
    return result


def build_policy(
    *,
    max_edge: int,
    quality: int,
    raw_recipe_id: str,
    versions: dict[str, Any],
) -> dict[str, Any]:
    policy = {
        "schema_version": "semantic_jpeg_proxy_policy_v2",
        "policy_id": f"semantic-jpeg-{max_edge}-q{quality}-{raw_recipe_id}",
        # Bind future policies to the converter implementation, not only to its
        # declarative recipe and dependency versions.  Existing v2 artifacts
        # without this field remain valid under their original policy hash.
        "converter_implementation_sha256": sha256_path(Path(__file__).resolve()),
        "raw_recipe_id": raw_recipe_id,
        "raw_recipe": RAW_RECIPES[raw_recipe_id],
        "raster_color_policy": {
            "embedded_icc": "convert_to_srgb",
            "missing_icc": "assume_srgb",
            "orientation": "apply_exif_transpose_once",
        },
        "resize": {
            "max_edge": max_edge,
            "allow_upscale": False,
            "preserve_aspect_ratio": True,
            "size_rounding": "round_half_up",
            "resampler": "Pillow.LANCZOS",
            "reducing_gap": None,
        },
        "jpeg": {
            "format": "JPEG",
            "quality": quality,
            "subsampling": "4:4:4",
            "optimize": False,
            "progressive": False,
            "metadata_stripped": True,
        },
        "runtime_versions": versions,
        "execution": {
            "process_start_method": "spawn",
            "omp_num_threads_per_worker": 1,
        },
    }
    policy["policy_sha256"] = canonical_sha256(policy)
    return policy


def proxy_name(record: dict[str, Any]) -> str:
    image_id = str(record.get("image_id") or "").strip()
    if not image_id:
        raise ValueError("record has no image_id")
    dataset = str(record.get("dataset") or "unspecified").strip()
    suffix = hashlib.sha256(f"{dataset}\0{image_id}".encode("utf-8")).hexdigest()[:32]
    return f"{suffix}.jpg"


def build_output_record(
    record: dict[str, Any],
    *,
    identity: dict[str, Any],
    destination: Path,
    sidecar_path: Path,
    semantic_proxy: dict[str, Any],
) -> dict[str, Any]:
    """Return a portable proxy-manifest row without losing source dimensions."""

    source_width = record.get("source_width", record.get("width"))
    source_height = record.get("source_height", record.get("height"))
    return {
        **record,
        "source_image_path": identity["source_path"],
        "source_width": source_width,
        "source_height": source_height,
        "image_path": str(destination),
        # These paths are relative to --output-root (the images directory).
        # Keeping the legacy absolute image_path makes older consumers work;
        # portable consumers should resolve these fields from that root.
        "relative_proxy_path": destination.name,
        "relative_sidecar_path": sidecar_path.name,
        "width": int(semantic_proxy["width"]),
        "height": int(semantic_proxy["height"]),
        "proxy_id": semantic_proxy["proxy_id"],
        "semantic_proxy": semantic_proxy,
    }


def source_identity(record: dict[str, Any]) -> dict[str, Any]:
    source_path = Path(str(record.get("image_path") or "")).expanduser().resolve()
    if not source_path.is_file():
        raise FileNotFoundError(f"source image does not exist: {source_path}")
    stat = source_path.stat()
    return {
        "image_id": record.get("image_id"),
        "dataset": record.get("dataset"),
        "source_path": str(source_path),
        "source_format": record.get("source_format") or source_path.suffix.lstrip(".").upper(),
        "source_size_bytes": stat.st_size,
        "source_mtime_ns": stat.st_mtime_ns,
        "source_sha256": record.get("source_sha256"),
    }


def _raw_value_list(value: Any) -> list[float | int] | None:
    if value is None:
        return None
    return [item.item() if hasattr(item, "item") else item for item in value]


def decode_raw(source_path: Path, recipe: dict[str, Any]) -> tuple[Any, dict[str, Any]]:
    import numpy as np
    import rawpy
    from PIL import Image

    with rawpy.imread(str(source_path)) as raw:
        camera_wb = [float(value) for value in raw.camera_whitebalance]
        daylight_wb = [float(value) for value in raw.daylight_whitebalance]
        camera_wb_valid = (
            len(camera_wb) >= 3
            and all(np.isfinite(camera_wb[:3]))
            and min(camera_wb[:3]) > 0
        )
        if camera_wb_valid:
            use_camera_wb = True
            user_wb = None
            wb_policy_applied = "camera_whitebalance"
        else:
            if recipe["missing_camera_wb_fallback"] != "daylight_whitebalance":
                raise ValueError(f"unsupported white-balance fallback policy: {recipe}")
            if (
                len(daylight_wb) < 3
                or not all(np.isfinite(daylight_wb[:3]))
                or min(daylight_wb[:3]) <= 0
            ):
                raise ValueError(
                    "camera and daylight white balance are both missing or invalid: "
                    f"camera={camera_wb}, daylight={daylight_wb}"
                )
            user_wb = list(daylight_wb[:4])
            while len(user_wb) < 4:
                user_wb.append(user_wb[1])
            if not np.isfinite(user_wb[3]) or user_wb[3] <= 0:
                user_wb[3] = user_wb[1]
            use_camera_wb = False
            wb_policy_applied = "daylight_whitebalance_fallback"
        params = rawpy.Params(
            demosaic_algorithm=rawpy.DemosaicAlgorithm.AHD,
            half_size=bool(recipe["half_size"]),
            four_color_rgb=bool(recipe["four_color_rgb"]),
            fbdd_noise_reduction=rawpy.FBDDNoiseReductionMode.Off,
            median_filter_passes=int(recipe["median_filter_passes"]),
            use_camera_wb=use_camera_wb,
            use_auto_wb=bool(recipe["use_auto_wb"]),
            user_wb=user_wb,
            output_color=rawpy.ColorSpace.sRGB,
            output_bps=int(recipe["output_bps"]),
            user_flip=recipe["user_flip"],
            no_auto_bright=bool(recipe["no_auto_bright"]),
            auto_bright_thr=recipe["auto_bright_thr"],
            adjust_maximum_thr=float(recipe["adjust_maximum_thr"]),
            bright=float(recipe["bright"]),
            highlight_mode=rawpy.HighlightMode.Clip,
            exp_shift=float(recipe["exp_shift"]),
            exp_preserve_highlights=float(recipe["exp_preserve_highlights"]),
            no_auto_scale=bool(recipe["no_auto_scale"]),
            gamma=tuple(float(value) for value in recipe["gamma"]),
        )
        rgb = raw.postprocess(params=params)
        sizes = raw.sizes
        metadata = {
            "decoder": "rawpy/LibRaw",
            "camera_whitebalance": camera_wb,
            "daylight_whitebalance": daylight_wb,
            "wb_policy_applied": wb_policy_applied,
            "user_whitebalance": user_wb,
            "black_level_per_channel": _raw_value_list(raw.black_level_per_channel),
            "camera_white_level_per_channel": _raw_value_list(
                raw.camera_white_level_per_channel
            ),
            "white_level": int(raw.white_level),
            "color_desc": raw.color_desc.decode(errors="replace"),
            "raw_pattern": raw.raw_pattern.tolist() if raw.raw_pattern is not None else None,
            "raw_sizes": {
                key: int(getattr(sizes, key))
                for key in (
                    "raw_height",
                    "raw_width",
                    "height",
                    "width",
                    "top_margin",
                    "left_margin",
                    "flip",
                )
            },
            "wb_fallback_used": not camera_wb_valid,
        }
    return Image.fromarray(rgb, mode="RGB"), metadata


def decode_raster(source_path: Path) -> tuple[Any, dict[str, Any]]:
    from PIL import Image, ImageCms, ImageOps

    Image.MAX_IMAGE_PIXELS = None
    with Image.open(source_path) as source:
        source_format = source.format
        source_mode = source.mode
        transposed = ImageOps.exif_transpose(source)
        icc = transposed.info.get("icc_profile")
        if icc:
            input_profile = ImageCms.ImageCmsProfile(io.BytesIO(icc))
            output_profile = ImageCms.createProfile("sRGB")
            image = ImageCms.profileToProfile(
                transposed,
                input_profile,
                output_profile,
                outputMode="RGB",
            )
            color_policy = "embedded_icc_to_srgb"
        else:
            image = transposed.convert("RGB")
            color_policy = "missing_icc_assumed_srgb"
    return image, {
        "decoder": "Pillow",
        "source_format_decoded": source_format,
        "source_mode": source_mode,
        "color_policy_applied": color_policy,
    }


def resize_image(image: Any, max_edge: int) -> tuple[Any, list[int]]:
    from PIL import Image

    width, height = image.size
    if max(width, height) <= max_edge:
        return image, [width, height]
    scale = max_edge / max(width, height)
    output_size = (
        max(1, int(math.floor(width * scale + 0.5))),
        max(1, int(math.floor(height * scale + 0.5))),
    )
    resized = image.resize(output_size, resample=Image.Resampling.LANCZOS)
    image.close()
    return resized, [output_size[0], output_size[1]]


def inspect_jpeg(path: Path) -> dict[str, Any]:
    from PIL import Image, JpegImagePlugin

    with Image.open(path) as image:
        if image.format != "JPEG" or image.mode != "RGB":
            raise ValueError(f"invalid proxy mode/format: {image.format}/{image.mode}")
        metadata_keys = sorted(
            key
            for key in ("exif", "icc_profile", "xmp", "comment")
            if image.info.get(key)
        )
        if image.getexif() or metadata_keys:
            raise ValueError(f"proxy retains metadata: {metadata_keys or ['EXIF tags']}")
        sampling = JpegImagePlugin.get_sampling(image)
        if sampling != 0:
            raise ValueError(f"expected JPEG 4:4:4 sampling but found code {sampling}")
        quantization = {
            str(key): [int(value) for value in values]
            for key, values in sorted((image.quantization or {}).items())
        }
        result = {
            "width": image.width,
            "height": image.height,
            "mode": image.mode,
            "jpeg_sampling_code": sampling,
            "jpeg_quantization_sha256": canonical_sha256(quantization),
            "metadata_keys": metadata_keys,
        }
        image.verify()
    result["output_size_bytes"] = path.stat().st_size
    result["output_sha256"] = sha256_path(path)
    return result


def convert_one(job: tuple[int, dict[str, Any], str, str, dict[str, Any], bool]) -> dict[str, Any]:
    index, record, destination_text, sidecar_text, policy, overwrite = job
    destination = Path(destination_text)
    sidecar_path = Path(sidecar_text)
    try:
        identity = source_identity(record)
        policy_sha256 = str(policy["policy_sha256"])
        if destination.exists() or sidecar_path.exists():
            if overwrite:
                pass
            elif not destination.is_file() or not sidecar_path.is_file():
                raise FileExistsError(
                    "proxy/sidecar pair is incomplete; use --overwrite or a new output root"
                )
            else:
                sidecar = json.loads(sidecar_path.read_text(encoding="utf-8"))
                if sidecar.get("source_identity") != identity:
                    raise ValueError("existing proxy source identity does not match")
                if sidecar.get("policy_sha256") != policy_sha256:
                    raise ValueError("existing proxy policy does not match")
                audit = inspect_jpeg(destination)
                expected_hash = sidecar.get("semantic_proxy", {}).get("output_sha256")
                if audit["output_sha256"] != expected_hash:
                    raise ValueError("existing proxy hash does not match its sidecar")
                output = build_output_record(
                    record,
                    identity=identity,
                    destination=destination,
                    sidecar_path=sidecar_path,
                    semantic_proxy=sidecar["semantic_proxy"],
                )
                return {"status": "complete", "index": index, "record": output, "reused": True}

        source_path = Path(identity["source_path"])
        if is_raw_record(record):
            image, decode_metadata = decode_raw(source_path, policy["raw_recipe"])
        else:
            image, decode_metadata = decode_raster(source_path)
        pre_resize_size = [image.width, image.height]
        image, output_size = resize_image(image, int(policy["resize"]["max_edge"]))
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_suffix(destination.suffix + ".tmp")
        image.save(
            temporary,
            format="JPEG",
            quality=int(policy["jpeg"]["quality"]),
            subsampling=0,
            optimize=False,
            progressive=False,
            exif=b"",
        )
        image.close()
        os.replace(temporary, destination)
        audit = inspect_jpeg(destination)
        if [audit["width"], audit["height"]] != output_size:
            raise ValueError("written JPEG dimensions differ from planned dimensions")
        proxy_id = destination.stem
        semantic_proxy = {
            "schema_version": "semantic_jpeg_proxy_v2",
            "proxy_id": proxy_id,
            "policy_id": policy["policy_id"],
            "policy_sha256": policy_sha256,
            "source_format": identity["source_format"],
            "decode": decode_metadata,
            "pre_resize_size": pre_resize_size,
            **audit,
        }
        sidecar = {
            "schema_version": "semantic_jpeg_proxy_sidecar_v2",
            "proxy_id": proxy_id,
            "relative_proxy_path": destination.name,
            "relative_sidecar_path": sidecar_path.name,
            "source_identity": identity,
            "policy": policy,
            "policy_sha256": policy_sha256,
            "semantic_proxy": semantic_proxy,
        }
        write_json(sidecar_path, sidecar)
        output = build_output_record(
            record,
            identity=identity,
            destination=destination,
            sidecar_path=sidecar_path,
            semantic_proxy=semantic_proxy,
        )
        return {"status": "complete", "index": index, "record": output, "reused": False}
    except Exception as exc:
        return {
            "status": "failed",
            "index": index,
            "error": {
                "record_index": index,
                "image_id": record.get("image_id"),
                "image_path": record.get("image_path"),
                "error_type": type(exc).__name__,
                "error_message": str(exc),
            },
        }


def main() -> int:
    args = parse_args()
    os.environ["OMP_NUM_THREADS"] = "1"
    if args.max_edge < 32:
        raise ValueError("max edge must be at least 32")
    if not 1 <= args.quality <= 100:
        raise ValueError("quality must be in [1, 100]")
    if args.workers < 1:
        raise ValueError("workers must be positive")
    if args.max_records is not None and args.max_records < 1:
        raise ValueError("max records must be positive")
    records = read_jsonl(args.manifest)
    if args.max_records is not None:
        records = records[: args.max_records]
    if not records:
        raise ValueError("input manifest is empty")

    names = [proxy_name(record) for record in records]
    if len(set(names)) != len(names):
        raise ValueError("input manifest contains duplicate proxy identities")
    versions = runtime_versions(any(is_raw_record(record) for record in records))
    policy = build_policy(
        max_edge=args.max_edge,
        quality=args.quality,
        raw_recipe_id=args.raw_recipe,
        versions=versions,
    )
    args.output_root.mkdir(parents=True, exist_ok=True)
    policy_path = args.output_root / "proxy_policy.json"
    if policy_path.is_file() and not args.overwrite:
        existing_policy = json.loads(policy_path.read_text(encoding="utf-8"))
        if existing_policy != policy:
            raise ValueError("output root contains a different proxy policy")
    write_json(policy_path, policy)

    jobs = [
        (
            index,
            record,
            str(args.output_root / name),
            str(args.output_root / Path(name).with_suffix(".json")),
            policy,
            args.overwrite,
        )
        for index, (record, name) in enumerate(zip(records, names, strict=True))
    ]
    outputs: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    reused = 0
    with ProcessPoolExecutor(
        max_workers=args.workers,
        mp_context=multiprocessing.get_context("spawn"),
    ) as executor:
        for completed, result in enumerate(executor.map(convert_one, jobs), start=1):
            if result["status"] == "complete":
                outputs.append(result["record"])
                reused += int(result["reused"])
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
    manifest_sha256 = sha256_path(args.manifest)
    for record in outputs:
        record["source_manifest_sha256"] = manifest_sha256
    write_jsonl(args.output_manifest, outputs)
    write_jsonl(args.errors, errors)
    report = {
        "status": "failed" if errors else "complete",
        "input_records": len(records),
        "output_records": len(outputs),
        "reused_records": reused,
        "failed_records": len(errors),
        "source_manifest_sha256": manifest_sha256,
        "policy_id": policy["policy_id"],
        "policy_sha256": policy["policy_sha256"],
        "policy_path": str(policy_path),
        "output_manifest": str(args.output_manifest),
        "errors": str(args.errors),
    }
    print(json.dumps(report, indent=2, sort_keys=True), flush=True)
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
