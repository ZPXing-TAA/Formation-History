from __future__ import annotations

import os
import socket
import traceback
from pathlib import Path
from typing import Any

from .artifacts import write_artifacts
from .ledger import TaskLedger


def run_worker(
    *,
    ledger_path: Path,
    output_root: Path,
    generator: dict[str, Any],
    model_path: Path,
    gpu_id: str,
    backend: str,
    max_tasks: int | None,
    lease_seconds: int,
    max_attempts: int,
    fail_fast: bool,
) -> dict[str, int]:
    os.environ["CUDA_VISIBLE_DEVICES"] = str(gpu_id)
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
    from .models import create_generator

    worker_id = f"{socket.gethostname()}:{os.getpid()}:{generator['generator_id']}:gpu{gpu_id}"
    ledger = TaskLedger(ledger_path)
    counts = {"completed": 0, "failed": 0}
    model = None
    try:
        while max_tasks is None or sum(counts.values()) < max_tasks:
            task = ledger.claim(
                generator["generator_id"], worker_id,
                lease_seconds=lease_seconds, max_attempts=max_attempts,
            )
            if task is None:
                break
            try:
                if model is None:
                    model = create_generator(generator, model_path, backend)
                image, runtime = model.generate(task)
                sidecar = write_artifacts(task, generator, image, output_root, runtime)
                ledger.complete(task["task_id"], worker_id, sidecar["relative_asset_path"])
                counts["completed"] += 1
            except Exception as exc:
                error = f"{type(exc).__name__}: {exc}\n{traceback.format_exc(limit=12)}"
                ledger.fail(task["task_id"], worker_id, error)
                counts["failed"] += 1
                if fail_fast:
                    raise
    finally:
        ledger.close()
    return counts
