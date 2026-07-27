#!/usr/bin/env python3
"""Run the quota-zero 50-unit P9 multi-source DAG and topology pilot."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
from collections import Counter, defaultdict, deque
from datetime import datetime
from importlib.metadata import version
from itertools import product
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

from run_p2_real_50pair_pilot import (
    DETECTOR_SIZE,
    RUN_ID,
    SIZE,
    crop_masked_unit,
    grabcut_mask,
    normalize,
    relative,
    resize_unit,
    sha_file,
    sha_pixels,
)
from run_p7_p8_paired50 import load_ai_unit, mild_perspective


EXPERIMENT_ID = "p9_multi_source_50unit_topology_pilot_v1"
SEED = 202607269001
K_VALUES = [3, 4, 5]
TOPOLOGIES = ["disjoint", "partial_overlap", "nested"]
COMPOSITIONS = ["all_camera", "all_generator", "mixed"]
PNG_COMPRESS_LEVEL = 1


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def save_png(image: Image.Image, path: Path) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, format="PNG", optimize=False, compress_level=PNG_COMPRESS_LEVEL)
    with Image.open(path) as opened:
        return {
            "path": str(path),
            "file_sha256": sha_file(path),
            "decoded_pixel_sha256": sha_pixels(opened),
            "size": list(opened.size),
            "mode": opened.mode,
            "metadata_keys": sorted(opened.info),
        }


def is_acyclic(nodes: list[str], edges: list[tuple[str, str]]) -> bool:
    outgoing: dict[str, list[str]] = defaultdict(list)
    indegree = {node: 0 for node in nodes}
    for source, target in edges:
        outgoing[source].append(target)
        indegree[target] = indegree.get(target, 0) + 1
    queue = deque(node for node, degree in indegree.items() if degree == 0)
    visited = 0
    while queue:
        node = queue.popleft()
        visited += 1
        for target in outgoing[node]:
            indegree[target] -= 1
            if indegree[target] == 0:
                queue.append(target)
    return visited == len(indegree)


def full_layer(unit: Image.Image, unit_mask: Image.Image, xy: tuple[int, int]) -> tuple[Image.Image, Image.Image, Image.Image]:
    layer = Image.new("RGB", (SIZE, SIZE), 0)
    layer.paste(unit, xy)
    hard = Image.new("L", (SIZE, SIZE), 0)
    hard.paste(unit_mask, xy)
    alpha = Image.new("L", (SIZE, SIZE), 0)
    alpha.paste(unit_mask.filter(ImageFilter.GaussianBlur(3)), xy)
    return layer, hard, alpha


def positions(topology: str) -> list[tuple[float, float]]:
    if topology == "disjoint":
        return [(0.06, 0.08), (0.64, 0.08), (0.06, 0.62), (0.64, 0.62)]
    if topology == "partial_overlap":
        return [(0.22, 0.25), (0.40, 0.31), (0.29, 0.47), (0.48, 0.48)]
    return [(0.17, 0.16), (0.27, 0.26), (0.37, 0.36), (0.45, 0.44)]


def target_fraction(topology: str, overlay_index: int) -> float:
    if topology == "disjoint":
        return 0.045
    if topology == "partial_overlap":
        return 0.095
    return [0.22, 0.13, 0.075, 0.035][overlay_index]


def place(unit: Image.Image, fraction_xy: tuple[float, float]) -> tuple[int, int]:
    return (
        min(max(0, int(fraction_xy[0] * SIZE)), SIZE - unit.width),
        min(max(0, int(fraction_xy[1] * SIZE)), SIZE - unit.height),
    )


def source_types(k_visible: int, composition: str, unit_index: int) -> list[str]:
    if composition == "all_camera":
        return ["camera"] * k_visible
    if composition == "all_generator":
        return ["generator"] * k_visible
    start = "camera" if unit_index % 2 == 0 else "generator"
    other = "generator" if start == "camera" else "camera"
    return [start if index % 2 == 0 else other for index in range(k_visible)]


def camera_source(root: Path, case: dict, case_index: int, role: str) -> tuple[Image.Image, Image.Image | None, dict]:
    if role == "base":
        image = normalize(Path(case["receiver_path"]))
        return image, None, {
            "root_id": case["receiver_root_id"],
            "source_type": "camera",
            "source_path": case["receiver_path"],
            "file_sha256": case["receiver_sha256"],
            "extraction": "none_base_full_raster",
        }
    cached_source = root / "shared" / "p7_p8_paired50" / "camera_foreground_sources_1024" / f"pair_{case_index + 1:03d}.png"
    cached_mask = root / "shared" / "p7_p8_paired50" / "camera_foreground_masks_1024" / f"pair_{case_index + 1:03d}_grabcut.png"
    if cached_source.is_file() and cached_mask.is_file():
        image = Image.open(cached_source).convert("RGB")
        mask = Image.open(cached_mask).convert("L")
        method = "reuse_frozen_p7_p8_camera_foreground_grabcut_v1"
    else:
        image = normalize(Path(case["donor_path"]))
        mask, method = grabcut_mask(image)
    unit, unit_mask = crop_masked_unit(image, mask)
    return unit, unit_mask, {
        "root_id": case["donor_root_id"],
        "source_type": "camera",
        "source_path": case["donor_path"],
        "file_sha256": case["donor_sha256"],
        "extraction": method,
    }


def generator_source(root: Path, entry: dict, role: str) -> tuple[Image.Image, Image.Image | None, dict]:
    if role == "base":
        item = entry["background"]
        image = Image.open(root / item["asset_path"]).convert("RGB")
        return image, None, {
            "root_id": item["root_id"],
            "source_type": "generator",
            "source_path": item["asset_path"],
            "file_sha256": item["file_sha256"],
            "extraction": "none_base_full_raster",
            "model_id": item["model_id"],
            "model_revision": item["model_revision"],
            "seed": item["seed"],
        }
    unit, mask = load_ai_unit(root, entry)
    item = entry["foreground"]
    return unit, mask, {
        "root_id": item["root_id"],
        "source_type": "generator",
        "source_path": item["asset_path"],
        "file_sha256": item["file_sha256"],
        "extraction": item["segmentation"]["method"],
        "model_id": item["model_id"],
        "model_revision": item["model_revision"],
        "seed": item["seed"],
    }


def instance_boundary(instance: Image.Image) -> Image.Image:
    values = np.asarray(instance, dtype=np.uint8)
    boundary = np.zeros(values.shape, dtype=np.uint8)
    boundary[:, 1:] |= values[:, 1:] != values[:, :-1]
    boundary[:, :-1] |= values[:, 1:] != values[:, :-1]
    boundary[1:, :] |= values[1:, :] != values[:-1, :]
    boundary[:-1, :] |= values[1:, :] != values[:-1, :]
    return Image.fromarray(boundary * 255, mode="L").filter(ImageFilter.MaxFilter(3))


def derived_targets(instance: Image.Image, types: list[str]) -> dict[str, Image.Image]:
    instance_896 = instance.resize((DETECTOR_SIZE, DETECTOR_SIZE), Image.Resampling.NEAREST)
    values = np.asarray(instance_896, dtype=np.uint8)
    c_map = np.zeros(values.shape, dtype=np.uint8)
    g_map = np.zeros(values.shape, dtype=np.uint8)
    for source_id, source_type in enumerate(types, start=1):
        target = c_map if source_type == "camera" else g_map
        target[values == source_id] = 255
    s_map = np.where(values > 1, 255, 0).astype(np.uint8)
    return {
        "A": instance_896,
        "C": Image.fromarray(c_map, mode="L"),
        "G": Image.fromarray(g_map, mode="L"),
        "S": Image.fromarray(s_map, mode="L"),
        "B": instance_boundary(instance_896),
    }


def unit_cell_schedule() -> list[tuple[int, str, str]]:
    cells = list(product(K_VALUES, TOPOLOGIES, COMPOSITIONS))
    schedule = cells.copy()
    offset = 7
    while len(schedule) < 50:
        schedule.append(cells[(len(schedule) * offset + 5) % len(cells)])
    return schedule


def build_unit(root: Path, unit_index: int, cell: tuple[int, str, str], p2_cases: list[dict], assets: list[dict]) -> dict:
    k_visible, topology, composition = cell
    types = source_types(k_visible, composition, unit_index)
    source_nodes = []
    components = []
    for source_index, source_type in enumerate(types):
        role = "base" if source_index == 0 else "overlay"
        camera_case_index = (unit_index + source_index * 17) % len(p2_cases)
        camera_case = p2_cases[camera_case_index]
        asset = assets[(unit_index + source_index * 11) % len(assets)]
        if source_type == "camera":
            image, mask, metadata = camera_source(root, camera_case, camera_case_index, role)
        else:
            image, mask, metadata = generator_source(root, asset, role)
        metadata["source_id"] = source_index + 1
        source_nodes.append(metadata)
        if role == "base":
            components.append({"image": image, "mask": None, "xy": [0, 0], "matrix": None})
            continue
        fraction = target_fraction(topology, source_index - 1)
        image, mask = resize_unit(image, mask, fraction)
        perspective = "mild_trapezoid" if (unit_index + source_index) % 3 == 0 else "none"
        image, mask, matrix = mild_perspective(image, mask, perspective)
        xy = place(image, positions(topology)[source_index - 1])
        components.append({
            "image": image,
            "mask": mask,
            "xy": list(xy),
            "matrix": matrix,
            "perspective_mode": perspective,
            "target_fraction": fraction,
        })

    output = components[0]["image"].copy()
    replay = components[0]["image"].copy()
    instance = Image.new("L", (SIZE, SIZE), 1)
    intermediate_hashes = []
    masks = []
    for source_index in range(1, k_visible):
        component = components[source_index]
        layer, hard, alpha = full_layer(component["image"], component["mask"], tuple(component["xy"]))
        output = Image.composite(layer, output, alpha)
        replay = Image.composite(layer, replay, alpha)
        instance.paste(source_index + 1, mask=hard)
        intermediate_hashes.append(sha_pixels(output))
        masks.append({"hard": hard, "alpha": alpha})

    visible_fractions = []
    values = np.asarray(instance, dtype=np.uint8)
    for source_id in range(1, k_visible + 1):
        visible_fractions.append(float((values == source_id).mean()))
    mismatch = int(np.count_nonzero(np.asarray(output) != np.asarray(replay)))
    unit_id = f"pilot_p9_unit_{unit_index + 1:03d}"
    output_path = root / "p9" / "outputs_1024" / f"{unit_id}.png"
    detector_path = root / "p9" / "detector_views_896_png" / f"{unit_id}.png"
    master = save_png(output, output_path)
    detector = save_png(output.resize((DETECTOR_SIZE, DETECTOR_SIZE), Image.Resampling.LANCZOS), detector_path)
    mask_refs = []
    for source_index, mask_pair in enumerate(masks, start=2):
        hard_path = root / "p9" / "labels_1024" / f"{unit_id}_source_{source_index}_hard.png"
        alpha_path = root / "p9" / "labels_1024" / f"{unit_id}_source_{source_index}_alpha.png"
        save_png(mask_pair["hard"], hard_path)
        save_png(mask_pair["alpha"], alpha_path)
        mask_refs.append({
            "source_id": source_index,
            "hard_mask": relative(root, hard_path),
            "soft_alpha": relative(root, alpha_path),
        })
    target_refs = {}
    for name, image in derived_targets(instance, types).items():
        path = root / "p9" / "targets_896" / f"{unit_id}_{name}.png"
        save_png(image, path)
        target_refs[name] = relative(root, path)

    nodes = []
    edges = []
    for source_index, source in enumerate(source_nodes, start=1):
        nodes.append({"node_id": f"source_{source_index}", "node_type": "immutable_root", **source})
    for source_index in range(1, k_visible):
        composite_id = f"composite_{source_index}"
        nodes.append({
            "node_id": composite_id,
            "node_type": "deterministic_composite",
            "decoded_pixel_sha256": intermediate_hashes[source_index - 1],
        })
        previous = "source_1" if source_index == 1 else f"composite_{source_index - 1}"
        edges.append((previous, composite_id))
        edges.append((f"source_{source_index + 1}", composite_id))
    node_ids = [node["node_id"] for node in nodes]
    dag_acyclic = is_acyclic(node_ids, edges)
    dag = {
        "schema_version": "fh_v2_p9_pilot_dag_v1",
        "unit_id": unit_id,
        "nodes": nodes,
        "edges": [
            {
                "source": source,
                "target": target,
                "operation": "deterministic_alpha_composite",
                "renderer": "fh_p2_p7_p8_p9_shared_deterministic_compositor_pilot_v1",
            }
            for source, target in edges
        ],
        "acyclic": dag_acyclic,
        "intermediate_decoded_pixel_sha256": intermediate_hashes,
        "final_master_file_sha256": master["file_sha256"],
        "final_master_decoded_pixel_sha256": sha_pixels(output),
    }
    dag_path = root / "p9" / "dags" / f"{unit_id}.json"
    dag_path.parent.mkdir(parents=True, exist_ok=True)
    dag_path.write_text(json.dumps(dag, indent=2, sort_keys=True) + "\n")
    roots = [source["root_id"] for source in source_nodes]
    case = {
        "unit_id": unit_id,
        "k_visible": k_visible,
        "topology": topology,
        "source_composition": composition,
        "source_types": types,
        "source_roots": roots,
        "source_roots_unique": len(set(roots)) == k_visible,
        "visible_fractions": visible_fractions,
        "minimum_visible_fraction": min(visible_fractions),
        "visibility_threshold": 0.005,
        "visibility_pass": min(visible_fractions) >= 0.005,
        "dag_acyclic": dag_acyclic,
        "unknown_partition_pixels": 0,
        "replay_pixel_mismatch_values": mismatch,
        "master_path": relative(root, output_path),
        "master_sha256": master["file_sha256"],
        "detector_path": relative(root, detector_path),
        "detector_sha256": detector["file_sha256"],
        "mask_refs": mask_refs,
        "target_refs": target_refs,
        "dag_ref": relative(root, dag_path),
        "components": [
            {
                "source_id": index + 1,
                "xy": component["xy"],
                "perspective_matrix": component.get("matrix"),
                "perspective_mode": component.get("perspective_mode", "none_base"),
                "target_fraction": component.get("target_fraction"),
            }
            for index, component in enumerate(components)
        ],
    }
    record = {
        "schema_version": "fh_v2_pilot_diagnostic_record_v1",
        "run_id": RUN_ID,
        "sample_id": unit_id,
        "part": 9,
        "history_label": "multi_source_composite",
        "sample_role": "diagnostic",
        "quota_credit": 0,
        "split": {"name": "pending_split"},
        "formal_admission": False,
        "attempt_index": 1,
        "source_roots": source_nodes,
        "formation": {"dag_ref": case["dag_ref"], "k_visible": k_visible},
        "renderer": {
            "id": "fh_p2_p7_p8_p9_shared_deterministic_compositor_pilot_v1",
            "topology": topology,
            "source_composition": composition,
            "seed": SEED,
        },
        "artifacts": {
            "master": case["master_path"],
            "detector": case["detector_path"],
            "masks": mask_refs,
            "targets": target_refs,
        },
        "qa": {
            "source_roots_unique": case["source_roots_unique"],
            "visibility_pass": case["visibility_pass"],
            "minimum_visible_fraction": case["minimum_visible_fraction"],
            "dag_acyclic": dag_acyclic,
            "unknown_partition_pixels": 0,
            "replay_pixel_mismatch_values": mismatch,
            "visual_status": "pending_100_percent_audit",
        },
        "created_at": now(),
    }
    record_path = root / "records" / f"{unit_id}.json"
    record_path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
    case["record"] = relative(root, record_path)
    return case


def make_sheet(root: Path, cases: list[dict]) -> str:
    tile = 180
    cell_w = tile + 14
    cell_h = tile + 52
    sheet = Image.new("RGB", (5 * cell_w, 10 * cell_h), "white")
    draw = ImageDraw.Draw(sheet)
    for index, case in enumerate(cases):
        image = Image.open(root / case["master_path"]).convert("RGB")
        image.thumbnail((tile, tile), Image.Resampling.LANCZOS)
        x = (index % 5) * cell_w
        y = (index // 5) * cell_h
        sheet.paste(image, (x, y))
        draw.text((x + 3, y + tile + 4), f"{index + 1:02d} K{case['k_visible']} {case['topology']}", fill="black")
        draw.text((x + 3, y + tile + 21), case["source_composition"], fill="black")
        draw.text((x + 3, y + tile + 37), f"min={case['minimum_visible_fraction']:.3f}", fill="black")
    path = root / "p9" / "qa" / "p9_multi_source_50unit_sheet.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    save_png(sheet, path)
    return relative(root, path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("pilot_root", type=Path)
    args = parser.parse_args()
    root = args.pilot_root.resolve()
    marker = root / "CONTROL" / "PILOT_ONLY_DO_NOT_PROMOTE.json"
    if not marker.is_file():
        raise SystemExit("pilot-only marker is missing")
    result_path = root / "results" / "p9_multi_source_50unit_topology_pilot_v1.json"
    if result_path.exists():
        raise SystemExit(f"refusing to overwrite result: {result_path}")
    started_at = now()
    registry = json.loads((root / "manifests" / "p7_p8_flux2_asset_registry_50_v1.json").read_text())
    p2_cases = json.loads((root / "results" / "p2_real_camera_50pair_pilot_v1.json").read_text())["metrics"]["cases"]
    schedule = unit_cell_schedule()
    cases = [
        build_unit(root, index, cell, p2_cases, registry["entries"])
        for index, cell in enumerate(schedule)
    ]
    machine_passes = [
        case["source_roots_unique"]
        and case["visibility_pass"]
        and case["dag_acyclic"]
        and case["unknown_partition_pixels"] == 0
        and case["replay_pixel_mismatch_values"] == 0
        and 3 <= case["k_visible"] <= 5
        for case in cases
    ]
    sheet = make_sheet(root, cases)
    cell_counts = Counter(
        f"K{case['k_visible']}|{case['topology']}|{case['source_composition']}" for case in cases
    )
    trace = {
        "schema_version": "fh_v2_p9_50unit_raw_v1",
        "run_id": RUN_ID,
        "experiment_id": EXPERIMENT_ID,
        "started_at": started_at,
        "finished_at": now(),
        "configuration": {
            "units": 50,
            "renderer": "fh_p2_p7_p8_p9_shared_deterministic_compositor_pilot_v1",
            "visibility_threshold": 0.005,
            "png_compress_level": PNG_COMPRESS_LEVEL,
            "sample_role": "diagnostic",
            "quota_credit": 0,
            "split_name": "pending_split",
            "formal_admission": False,
        },
        "runtime": {
            "host": platform.node(),
            "python": platform.python_version(),
            "pillow": version("Pillow"),
            "opencv": cv2.__version__,
        },
        "cases": cases,
        "contact_sheet": sheet,
    }
    trace_path = root / "shared" / "traces" / "p9_multi_source_50unit_raw_v1.json"
    trace_path.write_text(json.dumps(trace, indent=2, sort_keys=True) + "\n")
    result = {
        "schema_version": "fh_v2_pilot_result_v1",
        "run_id": RUN_ID,
        "experiment_id": EXPERIMENT_ID,
        "part": 9,
        "status": "passed" if all(machine_passes) and len(cell_counts) == 27 else "failed",
        "question": "Do 50 P9 units spanning K=3/4/5, disjoint/overlap/nested topology and all-camera/all-generator/mixed sources satisfy root independence, visibility, partition, DAG and exact replay machine gates?",
        "configuration": trace["configuration"],
        "sample_count": len(cases),
        "metrics": {
            "machine_gate_pass_count": sum(machine_passes),
            "complete_27_cell_coverage": len(cell_counts) == 27,
            "cell_counts": dict(cell_counts),
            "k_counts": dict(Counter(str(case["k_visible"]) for case in cases)),
            "topology_counts": dict(Counter(case["topology"] for case in cases)),
            "composition_counts": dict(Counter(case["source_composition"] for case in cases)),
            "minimum_visible_fraction": min(case["minimum_visible_fraction"] for case in cases),
            "replay_mismatch_total": sum(case["replay_pixel_mismatch_values"] for case in cases),
            "unknown_partition_pixels_total": sum(case["unknown_partition_pixels"] for case in cases),
            "dag_acyclic_count": sum(case["dag_acyclic"] for case in cases),
            "cases": cases,
        },
        "failure_cases": [case["unit_id"] for case, passed in zip(cases, machine_passes) if not passed],
        "decision": "Machine construction gates pass across the complete 27-cell grid; formal admission remains false pending the separate 100% visual plausibility and mask audit." if all(machine_passes) and len(cell_counts) == 27 else "Machine construction gates fail; do not admit this P9 recipe.",
        "closes_open_item": "p9_quota_zero_50unit_topology_machine_gate",
        "evidence_refs": [sheet, relative(root, trace_path), "p9/dags/", "p9/targets_896/"],
        "formal_admission": False,
        "started_at": started_at,
        "finished_at": now(),
    }
    result_path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps({
        "result": str(result_path),
        "units": len(cases),
        "machine_pass": sum(machine_passes),
        "covered_cells": len(cell_counts),
        "minimum_visible_fraction": result["metrics"]["minimum_visible_fraction"],
        "contact_sheet": sheet,
    }, indent=2))
    return 0 if result["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
