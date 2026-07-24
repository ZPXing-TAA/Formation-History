from __future__ import annotations

import hashlib
import hmac
import json
import os
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any, Iterable

import numpy as np
from PIL import Image, ImageOps, JpegImagePlugin

from .io import read_jsonl, write_json, write_jsonl


SPLITS = ("train", "validation", "controlled_test")
SPLIT_SHARES = (0.8, 0.1, 0.1)


def largest_remainder_counts(total: int) -> dict[str, int]:
    raw = np.asarray(SPLIT_SHARES, dtype=np.float64) * total
    values = np.floor(raw).astype(np.int64)
    remainder = total - int(values.sum())
    order = np.argsort(-(raw - values), kind="stable")
    values[order[:remainder]] += 1
    return {split: int(values[index]) for index, split in enumerate(SPLITS)}


def opaque_sample_id(identity: str, namespace: str) -> str:
    return hmac.new(namespace.encode("utf-8"), identity.encode("utf-8"), hashlib.sha256).hexdigest()[:32]


def center_crop_box(
    source_width: int,
    source_height: int,
    target_width: int,
    target_height: int,
) -> tuple[int, int, int, int]:
    if min(source_width, source_height, target_width, target_height) <= 0:
        raise ValueError("image dimensions must be positive")
    source_ratio = source_width / source_height
    target_ratio = target_width / target_height
    if source_ratio > target_ratio:
        crop_width = max(1, round(source_height * target_ratio))
        left = (source_width - crop_width) // 2
        return left, 0, left + crop_width, source_height
    crop_height = max(1, round(source_width / target_ratio))
    top = (source_height - crop_height) // 2
    return 0, top, source_width, top + crop_height


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _bits_to_hex(bits: np.ndarray) -> str:
    value = 0
    for bit in bits.reshape(-1):
        value = (value << 1) | int(bool(bit))
    return f"{value:016x}"


def _perceptual_hashes(image: Image.Image) -> tuple[str, str]:
    gray = image.convert("L")
    average = np.asarray(gray.resize((8, 8), Image.Resampling.LANCZOS), dtype=np.float32)
    ahash = _bits_to_hex(average >= float(average.mean()))
    difference = np.asarray(gray.resize((9, 8), Image.Resampling.LANCZOS), dtype=np.int16)
    dhash = _bits_to_hex(difference[:, 1:] >= difference[:, :-1])
    return ahash, dhash


def _inspect_jpeg(path: Path) -> dict[str, Any]:
    with Image.open(path) as image:
        image.load()
        quantization = {
            str(key): list(value) for key, value in sorted((image.quantization or {}).items())
        }
        quantization_hash = hashlib.sha256(
            json.dumps(quantization, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        decoded = image.convert("RGB")
        pixels = np.asarray(decoded, dtype=np.uint8)
        decoded_hash = hashlib.sha256(pixels.tobytes()).hexdigest()
        ahash, dhash = _perceptual_hashes(decoded)
        return {
            "format": image.format,
            "width": image.width,
            "height": image.height,
            "jpeg_sampling": int(JpegImagePlugin.get_sampling(image)),
            "jpeg_quantization_hash": quantization_hash,
            "exif_field_count": len(image.getexif()),
            "embedded_icc_profile": bool(image.info.get("icc_profile")),
            "embedded_xmp": bool(image.info.get("xmp") or image.info.get("XML:com.adobe.xmp")),
            "output_sha256": _sha256_file(path),
            "decoded_pixel_sha256": decoded_hash,
            "average_hash_64": ahash,
            "difference_hash_64": dhash,
        }


def _convert_one(
    job: tuple[dict[str, Any], str, int, int, int, bool]
) -> dict[str, Any]:
    record, destination_text, width, height, quality, overwrite = job
    destination = Path(destination_text)
    source_path = Path(record["source_image_path"])
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        crop_box = None
        source_size = None
        if overwrite or not destination.is_file():
            Image.MAX_IMAGE_PIXELS = None
            with Image.open(source_path) as source:
                image = ImageOps.exif_transpose(source).convert("RGB")
                source_size = image.size
                crop_box = center_crop_box(image.width, image.height, width, height)
                image = image.crop(crop_box)
                if image.size != (width, height):
                    image = image.resize((width, height), Image.Resampling.LANCZOS)
                temporary = destination.with_name(f".{destination.name}.{os.getpid()}.tmp")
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
        if source_size is None:
            source_size = tuple(record.get("source_resolution") or (0, 0))
            if all(source_size):
                crop_box = center_crop_box(source_size[0], source_size[1], width, height)
        technical = _inspect_jpeg(destination)
        technical.update(
            {
                "source_width": int(source_size[0]),
                "source_height": int(source_size[1]),
                "source_crop_box": list(crop_box) if crop_box else None,
                "output_quality": quality,
                "output_subsampling": "4:4:4",
                "metadata_stripped": True,
            }
        )
        return {"status": "complete", "record": {**record, "technical": technical}}
    except Exception as exc:
        return {
            "status": "failed",
            "error": {
                "sample_id": record.get("sample_id"),
                "source_image_id": record.get("source_image_id"),
                "source_image_path": str(source_path),
                "error_type": type(exc).__name__,
                "error_message": str(exc),
            },
        }


def deduplicate_exact_images(
    records: list[dict[str, Any]], output_root: Path, namespace: str
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        grouped[record["technical"]["decoded_pixel_sha256"]].append(record)
    retained: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    for decoded_hash, members in grouped.items():
        labels = {record["history_label"] for record in members}
        if len(labels) > 1:
            raise ValueError(
                f"exact decoded pixels have conflicting history labels: {decoded_hash}"
            )

        def survivor_key(record: dict[str, Any]) -> tuple[int, str]:
            protected = record["lineage_group_id"].startswith("caption_anchor:")
            protected = protected or bool(record["semantic_diagnostic_candidate"])
            digest = hashlib.sha256(
                f"{namespace}:exact-dedup:{record['sample_id']}".encode("utf-8")
            ).hexdigest()
            return -int(protected), digest

        ordered = sorted(members, key=survivor_key)
        survivor = ordered[0]
        retained.append(survivor)
        for duplicate in ordered[1:]:
            excluded.append(
                {
                    "schema_version": "detector_ready_exact_duplicate_exclusion_v1",
                    "excluded_sample_id": duplicate["sample_id"],
                    "excluded_source_image_id": duplicate["source_image_id"],
                    "history_label": duplicate["history_label"],
                    "semantic_cluster_id": duplicate["semantic_cluster_id"],
                    "decoded_pixel_sha256": decoded_hash,
                    "retained_sample_id": survivor["sample_id"],
                    "retained_source_image_id": survivor["source_image_id"],
                }
            )
            (output_root / duplicate["image_relpath"]).unlink(missing_ok=True)
    retained.sort(key=lambda record: record["sample_id"])
    excluded.sort(key=lambda record: record["excluded_sample_id"])
    return retained, excluded


class _UnionFind:
    def __init__(self, size: int) -> None:
        self.parent = list(range(size))
        self.rank = [0] * size

    def find(self, value: int) -> int:
        while self.parent[value] != value:
            self.parent[value] = self.parent[self.parent[value]]
            value = self.parent[value]
        return value

    def union(self, left: int, right: int) -> bool:
        left_root = self.find(left)
        right_root = self.find(right)
        if left_root == right_root:
            return False
        if self.rank[left_root] < self.rank[right_root]:
            left_root, right_root = right_root, left_root
        self.parent[right_root] = left_root
        if self.rank[left_root] == self.rank[right_root]:
            self.rank[left_root] += 1
        return True


def merge_split_groups(records: list[dict[str, Any]]) -> dict[str, int]:
    union = _UnionFind(len(records))
    lineage_first: dict[str, int] = {}
    decoded_first: dict[str, int] = {}
    perceptual_first: dict[tuple[str, str], int] = {}
    lineage_unions = 0
    decoded_unions = 0
    perceptual_unions = 0
    for index, record in enumerate(records):
        lineage = record["lineage_group_id"]
        if lineage in lineage_first:
            lineage_unions += int(union.union(index, lineage_first[lineage]))
        else:
            lineage_first[lineage] = index
        decoded = record["technical"]["decoded_pixel_sha256"]
        if decoded in decoded_first:
            decoded_unions += int(union.union(index, decoded_first[decoded]))
        else:
            decoded_first[decoded] = index
        perceptual = (
            record["technical"]["average_hash_64"],
            record["technical"]["difference_hash_64"],
        )
        if perceptual in perceptual_first:
            perceptual_unions += int(union.union(index, perceptual_first[perceptual]))
        else:
            perceptual_first[perceptual] = index
    members: dict[int, list[str]] = defaultdict(list)
    for index, record in enumerate(records):
        members[union.find(index)].append(record["sample_id"])
    group_ids = {
        root: hashlib.sha256("\n".join(sorted(values)).encode("utf-8")).hexdigest()[:24]
        for root, values in members.items()
    }
    for index, record in enumerate(records):
        record["split_group_id"] = group_ids[union.find(index)]
    return {
        "input_lineage_groups": len(lineage_first),
        "output_split_groups": len(members),
        "lineage_unions": lineage_unions,
        "decoded_duplicate_unions": decoded_unions,
        "perceptual_duplicate_unions": perceptual_unions,
    }


def _category_values(record: dict[str, Any]) -> list[tuple[str, float]]:
    label = record["history_label"]
    cluster = record["semantic_cluster_id"]
    values = [
        (f"label:{label}", 10.0),
        (f"label_cluster:{label}:{cluster}", 2.0),
    ]
    if label == "real":
        values.append((f"real_camera:{record.get('camera_model') or 'unknown'}", 1.0))
    else:
        values.append((f"t2i_generator:{record.get('generator_id') or 'unknown'}", 1.0))
    return values


def assign_lineage_safe_splits(records: list[dict[str, Any]], seed: int) -> dict[str, Any]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        grouped[record["split_group_id"]].append(record)
    category_totals: Counter[str] = Counter()
    category_weights: dict[str, float] = {}
    for record in records:
        for category, weight in _category_values(record):
            category_totals[category] += 1
            category_weights[category] = weight
    targets = {category: largest_remainder_counts(total) for category, total in category_totals.items()}
    current = {split: Counter() for split in SPLITS}

    def order_key(item: tuple[str, list[dict[str, Any]]]) -> tuple[int, str]:
        group_id, members = item
        digest = hashlib.sha256(f"{seed}:{group_id}".encode("utf-8")).hexdigest()
        return -len(members), digest

    for group_id, members in sorted(grouped.items(), key=order_key):
        group_categories: Counter[str] = Counter()
        for record in members:
            group_categories.update(category for category, _ in _category_values(record))
        best_split = None
        best_score = None
        for split in SPLITS:
            score = 0.0
            for category, count in group_categories.items():
                target = targets[category][split]
                weight = category_weights[category]
                remaining_fraction = (target - current[split][category]) / max(target, 1)
                score += weight * count * remaining_fraction
                overflow = max(0, current[split][category] + count - target)
                score -= weight * overflow * 20.0
            jitter = int(
                hashlib.sha256(f"{seed}:{group_id}:{split}".encode("utf-8")).hexdigest()[:8],
                16,
            ) / 2**32
            score += jitter * 1e-6
            if best_score is None or score > best_score:
                best_score = score
                best_split = split
        assert best_split is not None
        for record in members:
            record["split"] = best_split
            current[best_split].update(category for category, _ in _category_values(record))

    split_counts = {
        split: dict(sorted(Counter(record["history_label"] for record in records if record["split"] == split).items()))
        for split in SPLITS
    }
    target_label_counts = {
        label.removeprefix("label:"): values
        for label, values in targets.items()
        if label.startswith("label:")
    }
    return {
        "split_counts_by_label": split_counts,
        "target_counts_by_label": target_label_counts,
        "split_group_count": len(grouped),
    }


def rebalance_semantic_diagnostic_capacity(
    records: list[dict[str, Any]], namespace: str
) -> dict[str, Any]:
    """Temporarily swap Real singletons to construct the diagnostic view."""
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        groups[record["split_group_id"]].append(record)
    movable: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    for members in groups.values():
        if len(members) != 1 or members[0]["history_label"] != "real":
            continue
        record = members[0]
        movable[(record["split"], record["semantic_cluster_id"])].append(record)
    for values in movable.values():
        values.sort(
            key=lambda record: hashlib.sha256(
                f"{namespace}:diagnostic-rebalance:{record['sample_id']}".encode("utf-8")
            ).hexdigest()
        )

    available = Counter(
        (record["split"], record["semantic_cluster_id"])
        for record in records
        if record["history_label"] == "real"
    )
    needed = Counter(
        (record["split"], record["semantic_cluster_id"])
        for record in records
        if record["history_label"] == "text_to_image"
        and record["semantic_diagnostic_candidate"]
    )
    swaps: list[dict[str, Any]] = []
    while True:
        deficits = sorted(
            (key, count - available[key])
            for key, count in needed.items()
            if available[key] < count
        )
        if not deficits:
            break
        (target_split, target_cluster), _ = deficits[0]
        donor_options = []
        for donor_split in SPLITS:
            if donor_split == target_split:
                continue
            surplus = available[(donor_split, target_cluster)] - needed[(donor_split, target_cluster)]
            candidates = movable[(donor_split, target_cluster)]
            if surplus > 0 and candidates:
                donor_options.append((-surplus, donor_split, candidates[0]))
        if not donor_options:
            raise ValueError(
                f"cannot rebalance real capacity for {(target_split, target_cluster)}"
            )
        _, donor_split, incoming = sorted(donor_options, key=lambda item: (item[0], item[1]))[0]

        return_options = []
        for (candidate_split, candidate_cluster), candidates in movable.items():
            if candidate_split != target_split or candidate_cluster == target_cluster or not candidates:
                continue
            surplus = available[(target_split, candidate_cluster)] - needed[(target_split, candidate_cluster)]
            if surplus > 0:
                return_options.append((-surplus, candidate_cluster, candidates[0]))
        if not return_options:
            raise ValueError(f"cannot find reciprocal real-only swap from {target_split}")
        _, return_cluster, outgoing = sorted(return_options, key=lambda item: (item[0], item[1]))[0]

        movable[(donor_split, target_cluster)].remove(incoming)
        movable[(target_split, return_cluster)].remove(outgoing)
        incoming["split"] = target_split
        outgoing["split"] = donor_split
        movable[(target_split, target_cluster)].append(incoming)
        movable[(donor_split, return_cluster)].append(outgoing)
        available[(donor_split, target_cluster)] -= 1
        available[(target_split, target_cluster)] += 1
        available[(target_split, return_cluster)] -= 1
        available[(donor_split, return_cluster)] += 1
        swaps.append(
            {
                "incoming_sample_id": incoming["sample_id"],
                "incoming_cluster": target_cluster,
                "outgoing_sample_id": outgoing["sample_id"],
                "outgoing_cluster": return_cluster,
                "target_split": target_split,
                "donor_split": donor_split,
            }
        )
    return {"swap_count": len(swaps), "swaps": swaps}


def _semantic_matched_diagnostic_subset(
    records: list[dict[str, Any]], namespace: str
) -> list[dict[str, Any]]:
    """Build the exact split/cluster-matched view used only for diagnosis."""
    selected_t2i = [
        record for record in records
        if record["history_label"] == "text_to_image"
        and record["semantic_diagnostic_candidate"]
    ]
    real_by_key: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        if record["history_label"] == "real":
            real_by_key[(record["split"], record["semantic_cluster_id"])].append(record)
    for values in real_by_key.values():
        values.sort(
            key=lambda record: hashlib.sha256(
                f"{namespace}:semantic-diagnostic:{record['sample_id']}".encode("utf-8")
            ).hexdigest()
        )
    needed = Counter((record["split"], record["semantic_cluster_id"]) for record in selected_t2i)
    selected_real: list[dict[str, Any]] = []
    for key, count in sorted(needed.items()):
        available = real_by_key[key]
        if len(available) < count:
            raise ValueError(
                f"not enough real records for semantic diagnostic subset {key}: "
                f"{len(available)} < {count}"
            )
        selected_real.extend(available[:count])
    combined = selected_real + selected_t2i
    combined.sort(key=lambda record: record["sample_id"])
    return [
        {
            "schema_version": "detector_ready_semantic_matched_diagnostic_v1",
            "sample_id": record["sample_id"],
            "image_relpath": record["image_relpath"],
            "target_label": record["history_label"],
            "split": record["split"],
            "sample_weight": 1.0,
        }
        for record in combined
    ]


def build_detector_ready_dataset(
    *,
    camera_manifest_path: Path,
    camera_assignments_path: Path,
    generated_manifest_path: Path,
    candidate_weights_path: Path,
    selected_candidates_path: Path,
    output_root: Path,
    namespace: str,
    width: int = 1024,
    height: int = 768,
    quality: int = 95,
    workers: int = 16,
    split_seed: int = 20260720,
    overwrite: bool = False,
) -> dict[str, Any]:
    if width < 64 or height < 64:
        raise ValueError("detector-ready dimensions must be at least 64 pixels")
    if not 1 <= quality <= 100:
        raise ValueError("JPEG quality must be in [1, 100]")
    if workers < 1:
        raise ValueError("workers must be positive")
    camera_records = {record["image_id"]: record for record in read_jsonl(camera_manifest_path)}
    camera_assignments = {record["image_id"]: record for record in read_jsonl(camera_assignments_path)}
    generated_records = read_jsonl(generated_manifest_path)
    candidate_weights = {record["image_id"]: record for record in read_jsonl(candidate_weights_path)}
    selected_candidates = {record["image_id"] for record in read_jsonl(selected_candidates_path)}
    if not camera_assignments:
        raise ValueError("camera assignments are empty")
    if len(generated_records) != len(candidate_weights):
        raise ValueError("generated records and candidate weights differ in count")

    anchor_groups: dict[str, str] = {}
    for record in generated_records:
        source_raise = record["source_raise_image_id"]
        lineage = f"caption_anchor:{record['caption_anchor_id']}"
        previous = anchor_groups.setdefault(source_raise, lineage)
        if previous != lineage:
            raise ValueError(f"RAISE anchor {source_raise} maps to multiple caption groups")

    records: list[dict[str, Any]] = []
    for image_id, assignment in sorted(camera_assignments.items()):
        source = camera_records.get(image_id)
        if source is None:
            raise ValueError(f"camera assignment missing source record: {image_id}")
        sample_id = opaque_sample_id(image_id, namespace)
        records.append(
            {
                "sample_id": sample_id,
                "image_relpath": f"images/{sample_id}.jpg",
                "history_label": "real",
                "source_image_id": image_id,
                "source_image_path": source["image_path"],
                "source_resolution": [source["width"], source["height"]],
                "semantic_cluster_id": int(assignment["cluster_id"]),
                "semantic_cluster_similarity": float(assignment["cluster_similarity"]),
                "lineage_group_id": anchor_groups.get(image_id, f"real_instance:{image_id}"),
                "camera_model": source.get("camera_model"),
                "native_tags": source.get("native_tags") or [],
                "generator_id": None,
                "caption_anchor_id": None,
                "prompt_group_id": None,
                "source_raise_image_id": None,
                "semantic_weight": 1.0,
                "semantic_diagnostic_candidate": False,
            }
        )
    for source in sorted(generated_records, key=lambda record: record["image_id"]):
        image_id = source["image_id"]
        weight = candidate_weights.get(image_id)
        if weight is None:
            raise ValueError(f"generated record missing candidate weight: {image_id}")
        sample_id = opaque_sample_id(image_id, namespace)
        sidecar = json.loads(Path(source["sidecar_path"]).read_text(encoding="utf-8"))
        records.append(
            {
                "sample_id": sample_id,
                "image_relpath": f"images/{sample_id}.jpg",
                "history_label": "text_to_image",
                "source_image_id": image_id,
                "source_image_path": source["image_path"],
                "source_resolution": sidecar["actual_resolution"],
                "semantic_cluster_id": int(weight["cluster_id"]),
                "semantic_cluster_similarity": float(weight["cluster_similarity"]),
                "planned_semantic_cluster_id": int(source["semantic_cluster_id"]),
                "lineage_group_id": f"caption_anchor:{source['caption_anchor_id']}",
                "camera_model": None,
                "native_tags": [],
                "generator_id": source["generator_id"],
                "caption_anchor_id": source["caption_anchor_id"],
                "prompt_group_id": source["prompt_group_id"],
                "source_raise_image_id": source["source_raise_image_id"],
                "semantic_weight": float(weight["semantic_weight"]),
                "semantic_diagnostic_candidate": image_id in selected_candidates,
            }
        )

    output_root.mkdir(parents=True, exist_ok=True)
    image_root = output_root / "images"
    image_root.mkdir(parents=True, exist_ok=True)
    jobs = [
        (record, str(output_root / record["image_relpath"]), width, height, quality, overwrite)
        for record in records
    ]
    converted: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=workers) as executor:
        for completed, result in enumerate(executor.map(_convert_one, jobs), start=1):
            if result["status"] == "complete":
                converted.append(result["record"])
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
    write_jsonl(output_root / "errors.jsonl", errors)
    if errors:
        raise RuntimeError(f"detector-ready conversion failed for {len(errors)} records")
    converted, exact_duplicate_exclusions = deduplicate_exact_images(
        converted, output_root, namespace
    )
    exact_duplicate_manifest = output_root / "manifests" / "excluded_exact_duplicates.jsonl"
    write_jsonl(exact_duplicate_manifest, exact_duplicate_exclusions)
    merge_report = merge_split_groups(converted)
    split_report = assign_lineage_safe_splits(converted, split_seed)
    full_pool_splits = {record["sample_id"]: record["split"] for record in converted}
    diagnostic_rebalance = rebalance_semantic_diagnostic_capacity(converted, namespace)
    diagnostic_records = _semantic_matched_diagnostic_subset(converted, namespace)
    # Capacity swaps exist only to construct the diagnostic view. They must not
    # let the current T2I distribution alter full-pool Real split assignments.
    for record in converted:
        record["split"] = full_pool_splits[record["sample_id"]]
    split_report["semantic_diagnostic_capacity_rebalance"] = diagnostic_rebalance
    split_report["split_counts_by_label"] = {
        split: dict(
            sorted(
                Counter(
                    record["history_label"]
                    for record in converted
                    if record["split"] == split
                ).items()
            )
        )
        for split in SPLITS
    }
    class_counts = Counter(record["history_label"] for record in converted)
    class_weights = {
        label: len(converted) / (len(class_counts) * count) for label, count in class_counts.items()
    }
    internal_manifest = output_root / "manifests" / "internal_lineage.jsonl"
    release_manifest = output_root / "manifests" / "detector_samples.jsonl"
    full_real_manifest = output_root / "manifests" / "full_real_pool.jsonl"
    full_t2i_manifest = output_root / "manifests" / "full_t2i_pool.jsonl"
    diagnostic_manifest = (
        output_root / "manifests" / "semantic_matched_diagnostic_subset.jsonl"
    )
    write_jsonl(internal_manifest, converted)
    release_records = [
        {
            "schema_version": "detector_ready_sample_v1",
            "sample_id": record["sample_id"],
            "image_relpath": record["image_relpath"],
            "target_label": record["history_label"],
            "split": record["split"],
            "sample_weight": class_weights[record["history_label"]],
        }
        for record in converted
    ]
    write_jsonl(release_manifest, release_records)
    write_jsonl(
        full_real_manifest,
        (record for record in release_records if record["target_label"] == "real"),
    )
    write_jsonl(
        full_t2i_manifest,
        (
            record
            for record in release_records
            if record["target_label"] == "text_to_image"
        ),
    )
    write_jsonl(diagnostic_manifest, diagnostic_records)
    qwen_root = output_root / "manifests" / "qwen"
    for label, file_name in (("real", "real.jsonl"), ("text_to_image", "text_to_image.jsonl")):
        write_jsonl(
            qwen_root / file_name,
            (
                {
                    "image_id": record["sample_id"],
                    "image_path": str(output_root / record["image_relpath"]),
                    "record_type": "detector_ready_image",
                    "candidate_modality": "image",
                    "history_label": label,
                }
                for record in converted
                if record["history_label"] == label
            ),
        )
    report = {
        "schema_version": "detector_ready_export_report_v1",
        "status": "complete",
        "output_root": str(output_root),
        "records": len(converted),
        "counts_by_label": dict(sorted(class_counts.items())),
        "output_spec": {
            "format": "JPEG",
            "width": width,
            "height": height,
            "quality": quality,
            "subsampling": "4:4:4",
            "metadata_stripped": True,
            "file_layout": "single opaque images directory",
        },
        "split": split_report,
        "group_merge": merge_report,
        "semantic_matched_diagnostic_records": len(diagnostic_records),
        "semantic_matched_diagnostic_per_label": len(diagnostic_records) // 2,
        "excluded_exact_duplicate_records": len(exact_duplicate_exclusions),
        "excluded_exact_duplicate_manifest": str(exact_duplicate_manifest),
        "release_manifest": str(release_manifest),
        "recommended_training_manifest": str(release_manifest),
        "default_sampling_policy": (
            "class-balanced sampler or class-weighted loss over the full pools; "
            "rotate Real samples across epochs"
        ),
        "full_real_pool_manifest": str(full_real_manifest),
        "full_t2i_pool_manifest": str(full_t2i_manifest),
        "internal_manifest": str(internal_manifest),
        "semantic_matched_diagnostic_manifest": str(diagnostic_manifest),
        "errors": str(output_root / "errors.jsonl"),
    }
    write_json(output_root / "export_report.json", report)
    return report
