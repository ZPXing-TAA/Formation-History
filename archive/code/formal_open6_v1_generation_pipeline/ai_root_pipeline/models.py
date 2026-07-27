from __future__ import annotations

import hashlib
import importlib.metadata
import os
import platform
import socket
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class FakeGenerator:
    """Deterministic, dependency-light backend for end-to-end pipeline tests."""

    def __init__(self, generator: dict[str, Any], model_path: Path):
        self.generator = generator
        self.model_path = model_path

    def generate(self, task: dict[str, Any]) -> tuple[Image.Image, dict[str, Any]]:
        started = utc_now()
        width, height = task["width"], task["height"]
        token = hashlib.sha256(
            f"{task.get('effective_prompt_text', task['prompt_text'])}|{task['seed']}|{task['generator_id']}".encode("utf-8")
        ).digest()
        color = tuple(int(v) for v in token[:3])
        image = Image.new("RGB", (width, height), color)
        draw = ImageDraw.Draw(image)
        draw.rectangle((12, 12, min(width - 12, 620), 84), fill=(255, 255, 255))
        draw.text((24, 28), f"FAKE {task['sample_id']} seed={task['seed']}", fill=(0, 0, 0))
        return image, {
            "request_timestamp_utc": started,
            "completed_timestamp_utc": utc_now(),
            "client_runtime": "fake_generator_v1",
            "execution_environment_id": socket.gethostname(),
            "sampler_or_scheduler": "FakeDeterministicScheduler",
            "backend": "fake",
            "model_path": str(self.model_path),
            "cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES"),
        }


class DiffusersGenerator:
    def __init__(self, generator: dict[str, Any], model_path: Path):
        import torch
        import diffusers

        if not torch.cuda.is_available():
            raise RuntimeError("CUDA is not available")
        if not (model_path / "model_index.json").is_file():
            raise FileNotFoundError(f"model snapshot missing model_index.json: {model_path}")

        self.torch = torch
        self.diffusers = diffusers
        self.generator = generator
        self.model_path = model_path
        dtype_name = generator["torch_dtype"]
        try:
            dtype = getattr(torch, dtype_name)
        except AttributeError as exc:
            raise ValueError(f"unsupported torch dtype: {dtype_name}") from exc
        pipeline_class = getattr(diffusers, generator["pipeline_class"])
        load_kwargs = dict(generator.get("load_kwargs", {}))
        load_kwargs.update({"torch_dtype": dtype, "local_files_only": True})
        self.pipe = pipeline_class.from_pretrained(str(model_path), **load_kwargs)
        offload_mode = generator["offload_mode"]
        if offload_mode == "model":
            self.pipe.enable_model_cpu_offload()
        elif offload_mode == "sequential":
            self.pipe.enable_sequential_cpu_offload()
        elif offload_mode == "none":
            self.pipe.to("cuda")
        else:
            raise ValueError(f"unsupported offload mode: {offload_mode}")

    def generate(self, task: dict[str, Any]) -> tuple[Image.Image, dict[str, Any]]:
        torch = self.torch
        started = utc_now()
        torch.cuda.reset_peak_memory_stats()
        generator_device = self.generator.get("generator_device", "cuda")
        random_generator = torch.Generator(device=generator_device).manual_seed(int(task["seed"]))
        kwargs: dict[str, Any] = {
            "prompt": task.get("effective_prompt_text", task["prompt_text"]),
            "width": int(task["width"]),
            "height": int(task["height"]),
            "num_inference_steps": int(task["sampling_steps"]),
            self.generator["guidance_parameter"]: float(task["guidance"]),
            "generator": random_generator,
        }
        for field, argument in (
            ("effective_prompt_2", "prompt_2"),
            ("effective_prompt_3", "prompt_3"),
            ("effective_negative_prompt_text", "negative_prompt"),
            ("effective_negative_prompt_2", "negative_prompt_2"),
            ("effective_negative_prompt_3", "negative_prompt_3"),
        ):
            if task.get(field) is not None:
                kwargs[argument] = task[field]
        if task.get("max_sequence_length") is not None:
            kwargs["max_sequence_length"] = int(task["max_sequence_length"])
        kwargs.update(self.generator.get("call_kwargs", {}))
        result = self.pipe(**kwargs)
        image = result.images[0].convert("RGB")
        completed = utc_now()
        scheduler = type(self.pipe.scheduler).__name__ if getattr(self.pipe, "scheduler", None) else None
        return image, {
            "request_timestamp_utc": started,
            "completed_timestamp_utc": completed,
            "client_runtime": (
                f"diffusers_{self.diffusers.__version__};torch_{torch.__version__};"
                f"transformers_{importlib.metadata.version('transformers')};"
                f"accelerate_{importlib.metadata.version('accelerate')}"
            ),
            "execution_environment_id": socket.gethostname(),
            "sampler_or_scheduler": scheduler,
            "backend": "diffusers",
            "pipeline_class": type(self.pipe).__name__,
            "model_path": str(self.model_path),
            "offload_mode": self.generator["offload_mode"],
            "torch_dtype": self.generator["torch_dtype"],
            "cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES"),
            "gpu_name": torch.cuda.get_device_name(0),
            "peak_gpu_memory_bytes": int(torch.cuda.max_memory_allocated()),
            "host": platform.node(),
        }


def create_generator(generator: dict[str, Any], model_path: Path, backend: str):
    if backend == "fake":
        return FakeGenerator(generator, model_path)
    if backend == "diffusers":
        return DiffusersGenerator(generator, model_path)
    raise ValueError(f"unknown backend: {backend}")
