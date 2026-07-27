#!/usr/bin/env python3
"""Run the recorded second attempt for the P5 attribute-modify gate."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import torch
from diffusers import Flux2KleinPipeline
from PIL import Image

from run_flux2_klein_capability import (
    MODEL_ID,
    MODEL_REVISION,
    SEED,
    artifact_pair,
    base_record,
    call_pipeline,
    comparison_metrics,
    now,
    relative,
    write_record,
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("pilot_root", type=Path)
    parser.add_argument("--model-path", type=Path, required=True)
    parser.add_argument("--gpu", type=int, default=1)
    args = parser.parse_args()

    root = args.pilot_root.resolve()
    device = f"cuda:{args.gpu}"
    source = Image.open(root / "shared" / "inputs_1024" / "raise_r00de2590t.png").convert("RGB")
    raw = json.loads((root / "shared" / "traces" / "flux2_klein_p3_p5_capability_raw_v1.json").read_text())
    source_provenance = raw["source"]
    prompt = (
        "Recolor exactly and only the two turquoise fabric awnings at the extreme bottom-left of the image "
        "to deep red. Do not change the six black triangular window canopies above them, the clock, stone, "
        "windows, signs, roofs, or any other pixel-level object or color."
    )
    roi = [0.00, 0.88, 0.34, 1.00]
    seed = SEED + 15

    torch.cuda.set_device(args.gpu)
    load_started = time.perf_counter()
    pipe = Flux2KleinPipeline.from_pretrained(
        args.model_path.resolve(), dtype=torch.bfloat16, local_files_only=True
    )
    pipe.to(device)
    torch.cuda.synchronize(device)
    load_seconds = time.perf_counter() - load_started

    output, runtime = call_pipeline(pipe, device, prompt, seed, source)
    sample_id = "pilot_p5_flux2klein_attribute_modify_retry2"
    master, detector = artifact_pair(root, 5, sample_id, output)
    record = base_record(5, sample_id, prompt, seed, 2, master, detector)
    record.update({
        "history_label": "image_to_image_local_semantic",
        "source": source_provenance,
        "operation_family": "attribute_modify",
        "pilot_intended_roi_normalized_xyxy": roi,
        "annotation_policy": "p5_annotation_v2",
        "containment_tolerance_px_1024": 18,
        "retry_of": "pilot_p5_flux2klein_attribute_modify",
        "retry_reason": "attempt_1_recolored_unrequested_black_window_canopies",
    })
    record_path = write_record(root, record)
    trace = {
        "experiment_id": "p5_flux2_klein_4b_local_edit_capability_v1",
        "sample_id": sample_id,
        "model_id": MODEL_ID,
        "model_revision": MODEL_REVISION,
        "attempt_index": 2,
        "prompt": prompt,
        "seed": seed,
        "load_elapsed_seconds": load_seconds,
        "runtime": runtime,
        "master": master,
        "detector": detector,
        "record": relative(root, record_path),
        "source_output_comparison": comparison_metrics(source, output, roi),
        "started_at": now(),
        "formal_admission": False,
    }
    trace_path = root / "shared" / "traces" / "flux2_klein_p5_attribute_retry2_raw_v1.json"
    trace_path.write_text(json.dumps(trace, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(trace, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
