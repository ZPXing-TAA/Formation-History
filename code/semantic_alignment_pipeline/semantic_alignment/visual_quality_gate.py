from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import mimetypes
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Mapping, Protocol

from .io import read_jsonl, sha256_file, write_json, write_jsonl


CONTRACT_SCHEMA = "fh_qwen3vl_visual_quality_contract_v1"
REQUEST_SCHEMA = "fh_visual_quality_request_v1"
RESULT_SCHEMA = "fh_visual_quality_result_v1"
REPORT_SCHEMA = "fh_visual_quality_run_report_v1"
EVIDENCE_SCHEMA = "fh_mask_quality_evidence_v1"
SUPPORTED_MODEL_TYPES = {"qwen3_vl", "qwen3_vl_moe"}


def _canonical_sha256(value: Any) -> str:
    encoded = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _read_object(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid JSON object: {path}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"JSON input is not an object: {path}")
    return value


def load_quality_contract(path: Path) -> dict[str, Any]:
    path = path.expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"quality-gate contract is missing: {path}")
    contract = _read_object(path)
    if contract.get("schema_version") != CONTRACT_SCHEMA:
        raise ValueError("quality-gate contract schema differs")
    if contract.get("workflow_id") != "fh_qwen3vl_visual_quality_gate_v1":
        raise ValueError("quality-gate workflow ID differs")
    authority = contract.get("authority")
    if not isinstance(authority, dict) or authority.get("formal_admission_authorized") is not False:
        raise ValueError("quality-gate contract must deny formal admission authority")
    if authority.get("calibration_status") != "unvalidated":
        raise ValueError("v1 quality-gate contract must remain unvalidated")
    response = contract.get("response_contract")
    tasks = contract.get("tasks")
    if (
        not isinstance(contract.get("system_instruction"), str)
        or not contract["system_instruction"].strip()
        or not isinstance(response, dict)
        or not isinstance(tasks, dict)
        or not tasks
    ):
        raise ValueError("quality-gate response or task contract is missing")
    expected_tasks = {"mask_quality", "edit_compliance", "placement_plausibility"}
    if set(tasks) != expected_tasks:
        raise ValueError("quality-gate task set differs")
    for task_name, task in tasks.items():
        if not isinstance(task, dict):
            raise ValueError(f"quality-gate task is malformed: {task_name}")
        criteria = task.get("criteria")
        codes = task.get("failure_codes")
        profiles = task.get("profiles")
        if (
            not isinstance(criteria, list)
            or not criteria
            or len(set(criteria)) != len(criteria)
            or not isinstance(codes, list)
            or not codes
            or len(set(codes)) != len(codes)
            or not isinstance(profiles, dict)
            or not profiles
        ):
            raise ValueError(f"quality-gate task contract is incomplete: {task_name}")
        for profile_name, profile in profiles.items():
            if not isinstance(profile, dict):
                raise ValueError(f"quality-gate profile is malformed: {profile_name}")
            required = profile.get("required_image_roles")
            optional = profile.get("optional_image_roles")
            required_context = profile.get("required_context")
            optional_context = profile.get("optional_context")
            if (
                not isinstance(required, list)
                or not required
                or not isinstance(optional, list)
                or set(required) & set(optional)
                or not isinstance(required_context, list)
                or not isinstance(optional_context, list)
                or set(required_context) & set(optional_context)
            ):
                raise ValueError(f"quality-gate profile fields are malformed: {profile_name}")
    return contract


def _verify_image(path: Path) -> None:
    try:
        from PIL import Image
    except ImportError as exc:
        raise RuntimeError("visual quality gates require Pillow") from exc
    try:
        with Image.open(path) as image:
            image.verify()
    except Exception as exc:
        raise ValueError(f"quality-gate input is not a readable image: {path}") from exc


def validate_quality_request(
    request: Mapping[str, Any],
    contract: Mapping[str, Any],
    *,
    base_dir: Path,
) -> dict[str, Any]:
    if request.get("schema_version") != REQUEST_SCHEMA:
        raise ValueError("quality-gate request schema differs")
    request_id = request.get("request_id")
    if not isinstance(request_id, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", request_id
    ):
        raise ValueError("quality-gate request_id is invalid")
    task_name = request.get("task")
    task = contract["tasks"].get(task_name)
    if not isinstance(task, dict):
        raise ValueError(f"quality-gate task is unsupported: {task_name}")
    profile_name = request.get("profile")
    profile = task["profiles"].get(profile_name)
    if not isinstance(profile, dict):
        raise ValueError(f"quality-gate profile is unsupported: {task_name}/{profile_name}")
    part = request.get("part")
    if not isinstance(part, int) or part not in task["part_scope"]:
        raise ValueError(f"quality-gate task does not cover Part {part}: {task_name}")
    context = request.get("context")
    if not isinstance(context, dict):
        raise ValueError("quality-gate context is not an object")
    missing_context = [
        field
        for field in profile.get("required_context", [])
        if field not in context
        or context[field] is None
        or (isinstance(context[field], str) and not context[field].strip())
    ]
    if missing_context:
        raise ValueError(f"quality-gate context is missing fields: {missing_context}")
    allowed_context = set(profile["required_context"]) | set(profile["optional_context"])
    unknown_context = sorted(set(context) - allowed_context)
    if unknown_context:
        raise ValueError(
            f"quality-gate context exposes unsupported fields: {unknown_context}"
        )
    images = request.get("images")
    if not isinstance(images, list) or not images:
        raise ValueError("quality-gate request has no image evidence")
    required_roles = set(profile["required_image_roles"])
    allowed_roles = required_roles | set(profile.get("optional_image_roles", []))
    roles: set[str] = set()
    validated_images: list[dict[str, str]] = []
    for image in images:
        if not isinstance(image, dict):
            raise ValueError("quality-gate image evidence is malformed")
        role = image.get("role")
        if not isinstance(role, str) or role not in allowed_roles or role in roles:
            raise ValueError(f"quality-gate image role is invalid or duplicate: {role}")
        roles.add(role)
        raw_path = image.get("path")
        if not isinstance(raw_path, str) or not raw_path:
            raise ValueError(f"quality-gate image path is missing: {role}")
        path = Path(raw_path).expanduser()
        if not path.is_absolute():
            path = base_dir / path
        path = path.resolve()
        if not path.is_file():
            raise FileNotFoundError(f"quality-gate image is missing: {path}")
        expected_sha256 = image.get("sha256")
        if not isinstance(expected_sha256, str) or not re.fullmatch(
            r"[0-9a-f]{64}", expected_sha256
        ):
            raise ValueError(f"quality-gate image SHA-256 is invalid: {role}")
        if sha256_file(path) != expected_sha256:
            raise ValueError(f"quality-gate image SHA-256 differs: {role}")
        _verify_image(path)
        validated_images.append(
            {"role": role, "path": str(path), "sha256": expected_sha256}
        )
    missing_roles = sorted(required_roles - roles)
    if missing_roles:
        raise ValueError(f"quality-gate image roles are missing: {missing_roles}")
    validated = dict(request)
    validated["context"] = dict(context)
    validated["images"] = validated_images
    return validated


def build_quality_prompt(
    request: Mapping[str, Any], contract: Mapping[str, Any]
) -> str:
    task = contract["tasks"][request["task"]]
    response = contract["response_contract"]
    image_legend = [
        {"picture": index, "role": image["role"]}
        for index, image in enumerate(request["images"], start=1)
    ]
    expected = {
        "verdict": f"one of {response['verdict_values']}",
        "confidence": f"one of {response['confidence_values']}",
        "scores": {
            criterion: f"integer {response['score_min']}..{response['score_max']}"
            for criterion in task["criteria"]
        },
        "failure_codes": f"zero or more of {task['failure_codes']}",
        "observations": "one to five short strings grounded in visible evidence",
        "human_review_priority": f"one of {response['human_review_priority_values']}",
    }
    return "\n".join(
        (
            f"Task: {request['task']}",
            f"Profile: {request['profile']}",
            f"Task instruction: {task['instruction']}",
            "Picture legend: " + json.dumps(image_legend, ensure_ascii=False, sort_keys=True),
            "Operation context: "
            + json.dumps(request["context"], ensure_ascii=False, sort_keys=True),
            "Scoring criteria: " + json.dumps(task["criteria"], ensure_ascii=False),
            "Allowed failure codes: " + json.dumps(task["failure_codes"], ensure_ascii=False),
            "Return this exact JSON shape with no extra fields: "
            + json.dumps(expected, ensure_ascii=False, sort_keys=True),
            "A pass verdict requires all visible requirements to be satisfied. "
            "Use uncertain with INSUFFICIENT_EVIDENCE when the supplied views "
            "cannot support a reliable judgment.",
        )
    )


def _json_object(text: str) -> dict[str, Any]:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.IGNORECASE)
    try:
        value = json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if not match:
            raise ValueError("quality-gate response has no JSON object")
        value = json.loads(match.group(0))
    if not isinstance(value, dict):
        raise ValueError("quality-gate response is not a JSON object")
    return value


def parse_quality_response(
    text: str, task_name: str, contract: Mapping[str, Any]
) -> dict[str, Any]:
    value = _json_object(text)
    expected_fields = {
        "verdict",
        "confidence",
        "scores",
        "failure_codes",
        "observations",
        "human_review_priority",
    }
    if set(value) != expected_fields:
        raise ValueError("quality-gate response fields differ")
    response = contract["response_contract"]
    task = contract["tasks"][task_name]
    if value["verdict"] not in response["verdict_values"]:
        raise ValueError("quality-gate verdict is unsupported")
    if value["confidence"] not in response["confidence_values"]:
        raise ValueError("quality-gate confidence is unsupported")
    if value["human_review_priority"] not in response["human_review_priority_values"]:
        raise ValueError("quality-gate human-review priority is unsupported")
    scores = value["scores"]
    if not isinstance(scores, dict) or set(scores) != set(task["criteria"]):
        raise ValueError("quality-gate score fields differ")
    score_min = response["score_min"]
    score_max = response["score_max"]
    if any(
        isinstance(score, bool)
        or not isinstance(score, int)
        or score < score_min
        or score > score_max
        for score in scores.values()
    ):
        raise ValueError("quality-gate score is outside the frozen range")
    failure_codes = value["failure_codes"]
    if (
        not isinstance(failure_codes, list)
        or any(code not in task["failure_codes"] for code in failure_codes)
        or len(set(failure_codes)) != len(failure_codes)
    ):
        raise ValueError("quality-gate failure codes are malformed")
    if value["verdict"] == "pass" and failure_codes:
        raise ValueError("quality-gate pass verdict cannot carry failure codes")
    if value["verdict"] == "fail" and not failure_codes:
        raise ValueError("quality-gate fail verdict requires a failure code")
    if value["verdict"] == "uncertain" and "INSUFFICIENT_EVIDENCE" not in failure_codes:
        raise ValueError("quality-gate uncertain verdict requires INSUFFICIENT_EVIDENCE")
    observations = value["observations"]
    if (
        not isinstance(observations, list)
        or not 1 <= len(observations) <= 5
        or any(not isinstance(item, str) or not item.strip() for item in observations)
    ):
        raise ValueError("quality-gate observations are malformed")
    parsed = dict(value)
    parsed["scores"] = {key: scores[key] for key in task["criteria"]}
    parsed["failure_codes"] = list(failure_codes)
    parsed["observations"] = [item.strip() for item in observations]
    return parsed


class QualityBackend(Protocol):
    backend_id: str
    model_id: str

    def complete(
        self,
        request: Mapping[str, Any],
        *,
        system_instruction: str,
        prompt: str,
    ) -> str: ...


class MockQualityBackend:
    backend_id = "mock"
    model_id = "deterministic-connectivity-mock"

    def __init__(self, responses: Mapping[str, Mapping[str, Any]] | None = None) -> None:
        self._responses = dict(responses or {})

    def complete(
        self,
        request: Mapping[str, Any],
        *,
        system_instruction: str,
        prompt: str,
    ) -> str:
        del system_instruction, prompt
        response = self._responses.get(str(request["request_id"]))
        if response is None:
            task = str(request["task"])
            criteria = {
                "mask_quality": [
                    "semantic_unit_correctness",
                    "coverage_completeness",
                    "contamination_control",
                    "boundary_or_alpha_quality",
                    "mask_semantics_consistency",
                ],
                "edit_compliance": [
                    "operation_compliance",
                    "atomicity",
                    "identity_content_preservation",
                    "containment",
                    "m_s_semantics_consistency",
                ],
                "placement_plausibility": [
                    "semantic_pair_compatibility",
                    "scale_and_perspective",
                    "contact_and_grounding",
                    "occlusion_topology",
                    "lighting_color_integration",
                ],
            }[task]
            response = {
                "verdict": "pass",
                "confidence": "high",
                "scores": {criterion: 4 for criterion in criteria},
                "failure_codes": [],
                "observations": ["Synthetic connectivity evidence is readable."],
                "human_review_priority": "routine",
            }
        return json.dumps(response, ensure_ascii=False, sort_keys=True)


def _openai_routes(base_url: str) -> tuple[str, str]:
    base = base_url.rstrip("/")
    if base.endswith("/v1/chat/completions"):
        root = base[: -len("/chat/completions")]
        return root + "/models", base
    if base.endswith("/v1"):
        return base + "/models", base + "/chat/completions"
    return base + "/v1/models", base + "/v1/chat/completions"


def _image_mime(path: Path) -> str:
    guessed, _ = mimetypes.guess_type(path.name)
    if guessed in {"image/png", "image/jpeg", "image/webp"}:
        return guessed
    try:
        from PIL import Image

        with Image.open(path) as image:
            image_format = (image.format or "").upper()
    except Exception as exc:
        raise ValueError(f"cannot determine image media type: {path}") from exc
    formats = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}
    if image_format not in formats:
        raise ValueError(f"HTTP backend does not support image format: {image_format}")
    return formats[image_format]


def _image_data_uri(path: Path) -> str:
    mime = _image_mime(path)
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


class OpenAICompatibleQualityBackend:
    backend_id = "openai_compatible"

    def __init__(
        self,
        *,
        base_url: str,
        model_id: str,
        api_key: str | None = None,
        timeout_seconds: float = 60.0,
        max_new_tokens: int = 768,
    ) -> None:
        if not base_url.startswith(("http://", "https://")):
            raise ValueError("OpenAI-compatible base URL must use HTTP or HTTPS")
        self.models_url, self.chat_url = _openai_routes(base_url)
        self.model_id = model_id
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds
        self.max_new_tokens = max_new_tokens

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _request_json(
        self, url: str, *, payload: Mapping[str, Any] | None = None
    ) -> dict[str, Any]:
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            url,
            data=data,
            headers=self._headers(),
            method="GET" if payload is None else "POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                value = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise RuntimeError(
                f"OpenAI-compatible endpoint returned HTTP {exc.code}: {exc.reason}"
            ) from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"OpenAI-compatible endpoint is unreachable: {exc.reason}") from exc
        except json.JSONDecodeError as exc:
            raise RuntimeError("OpenAI-compatible endpoint returned invalid JSON") from exc
        if not isinstance(value, dict):
            raise RuntimeError("OpenAI-compatible endpoint returned a non-object response")
        return value

    def preflight(self) -> dict[str, Any]:
        value = self._request_json(self.models_url)
        data = value.get("data")
        model_ids = sorted(
            str(item["id"])
            for item in data
            if isinstance(item, dict) and isinstance(item.get("id"), str)
        ) if isinstance(data, list) else []
        visible = self.model_id in model_ids
        return {
            "schema_version": "fh_visual_quality_backend_preflight_v1",
            "backend": self.backend_id,
            "endpoint": self.models_url,
            "model_id": self.model_id,
            "model_ids": model_ids,
            "model_visible": visible,
            "ready": visible,
            "inference_executed": False,
        }

    def complete(
        self,
        request: Mapping[str, Any],
        *,
        system_instruction: str,
        prompt: str,
    ) -> str:
        content: list[dict[str, Any]] = []
        for image in request["images"]:
            content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": _image_data_uri(Path(image["path"]))},
                }
            )
        content.append({"type": "text", "text": prompt})
        payload = {
            "model": self.model_id,
            "messages": [
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": content},
            ],
            "temperature": 0,
            "max_tokens": self.max_new_tokens,
        }
        value = self._request_json(self.chat_url, payload=payload)
        try:
            content_value = value["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise RuntimeError("OpenAI-compatible response has no assistant content") from exc
        if isinstance(content_value, str):
            return content_value
        if isinstance(content_value, list):
            texts = [
                str(item["text"])
                for item in content_value
                if isinstance(item, dict) and isinstance(item.get("text"), str)
            ]
            if texts:
                return "\n".join(texts)
        raise RuntimeError("OpenAI-compatible assistant content is unsupported")


def preflight_local_model_bundle(model_path: Path) -> dict[str, Any]:
    model_path = model_path.expanduser().resolve()
    if not model_path.is_dir():
        raise FileNotFoundError(f"local Qwen3-VL model directory is missing: {model_path}")
    config_path = model_path / "config.json"
    if not config_path.is_file():
        raise FileNotFoundError(f"local Qwen3-VL config is missing: {config_path}")
    config = _read_object(config_path)
    model_type = config.get("model_type")
    architectures = config.get("architectures")
    if model_type not in SUPPORTED_MODEL_TYPES:
        raise ValueError(f"local model is not a supported Qwen3-VL bundle: {model_type}")
    if not isinstance(architectures, list) or not any(
        isinstance(item, str) and item.startswith("Qwen3VL") for item in architectures
    ):
        raise ValueError("local Qwen3-VL architecture declaration is missing")
    processor_candidates = [
        model_path / "preprocessor_config.json",
        model_path / "processor_config.json",
    ]
    tokenizer_candidates = [
        model_path / "tokenizer.json",
        model_path / "tokenizer_config.json",
    ]
    weight_files = sorted(model_path.glob("*.safetensors")) + sorted(
        model_path.glob("*.safetensors.index.json")
    )
    missing_layers: list[str] = []
    if not any(path.is_file() for path in processor_candidates):
        missing_layers.append("processor_config")
    if not any(path.is_file() for path in tokenizer_candidates):
        missing_layers.append("tokenizer")
    if not weight_files:
        missing_layers.append("safetensors_weights")
    return {
        "schema_version": "fh_visual_quality_backend_preflight_v1",
        "backend": "transformers_local_static",
        "model_path": str(model_path),
        "model_type": model_type,
        "architectures": architectures,
        "config_sha256": sha256_file(config_path),
        "weight_file_count": len(weight_files),
        "missing_layers": missing_layers,
        "ready": not missing_layers,
        "weights_loaded": False,
        "inference_executed": False,
    }


class TransformersQualityBackend:
    backend_id = "transformers_local"

    def __init__(
        self,
        *,
        model_path: Path,
        device: str = "cuda",
        max_new_tokens: int = 768,
    ) -> None:
        preflight = preflight_local_model_bundle(model_path)
        if not preflight["ready"]:
            raise ValueError(f"local Qwen3-VL bundle is incomplete: {preflight['missing_layers']}")
        self.model_path = Path(preflight["model_path"])
        self.model_id = self.model_path.name
        self.device = device
        self.max_new_tokens = max_new_tokens
        self._model: Any = None
        self._processor: Any = None

    def _ensure_loaded(self) -> None:
        if self._model is not None:
            return
        try:
            import torch
            from transformers import AutoProcessor
        except ImportError as exc:
            raise RuntimeError("local Qwen3-VL inference requires torch and transformers") from exc
        config = _read_object(self.model_path / "config.json")
        if config["model_type"] == "qwen3_vl_moe":
            try:
                from transformers import Qwen3VLMoeForConditionalGeneration as ModelClass
            except ImportError as exc:
                raise RuntimeError("installed transformers lacks Qwen3-VL MoE support") from exc
        else:
            try:
                from transformers import Qwen3VLForConditionalGeneration as ModelClass
            except ImportError as exc:
                raise RuntimeError("installed transformers lacks Qwen3-VL support") from exc
        dtype = torch.bfloat16 if self.device.startswith("cuda") else torch.float32
        kwargs: dict[str, Any] = {
            "dtype": dtype,
            "local_files_only": True,
        }
        if importlib.util.find_spec("accelerate") is not None:
            kwargs["device_map"] = {"": self.device}
        self._model = ModelClass.from_pretrained(self.model_path, **kwargs)
        if "device_map" not in kwargs:
            self._model.to(self.device)
        self._model.eval()
        self._processor = AutoProcessor.from_pretrained(
            self.model_path, local_files_only=True
        )

    def complete(
        self,
        request: Mapping[str, Any],
        *,
        system_instruction: str,
        prompt: str,
    ) -> str:
        try:
            import torch
            from PIL import Image
        except ImportError as exc:
            raise RuntimeError("local Qwen3-VL inference requires torch and Pillow") from exc
        self._ensure_loaded()
        opened = []
        try:
            for image in request["images"]:
                opened.append(Image.open(image["path"]).convert("RGB"))
            content = [{"type": "image", "image": image} for image in opened]
            content.append({"type": "text", "text": prompt})
            messages = [
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": content},
            ]
            inputs = self._processor.apply_chat_template(
                messages,
                tokenize=True,
                add_generation_prompt=True,
                return_dict=True,
                return_tensors="pt",
            ).to(self._model.device)
            with torch.inference_mode():
                generated = self._model.generate(
                    **inputs,
                    max_new_tokens=self.max_new_tokens,
                    do_sample=False,
                )
            trimmed = generated[0][len(inputs.input_ids[0]) :]
            return self._processor.decode(
                trimmed,
                skip_special_tokens=True,
                clean_up_tokenization_spaces=False,
            )
        finally:
            for image in opened:
                image.close()


def _result_from_response(
    request: Mapping[str, Any],
    parsed: Mapping[str, Any],
    raw_response: str,
    *,
    backend: QualityBackend,
    contract: Mapping[str, Any],
    contract_sha256: str,
    prompt_sha256: str,
) -> dict[str, Any]:
    triage_status = {
        "pass": "machine_pass_candidate",
        "fail": "machine_reject_candidate",
        "uncertain": "machine_uncertain",
    }[str(parsed["verdict"])]
    return {
        "schema_version": RESULT_SCHEMA,
        "workflow_id": contract["workflow_id"],
        "request_id": request["request_id"],
        "request_sha256": _canonical_sha256(request),
        "task": request["task"],
        "profile": request["profile"],
        "part": request["part"],
        "response_status": "complete_diagnostic",
        "triage_status": triage_status,
        "machine_verdict": parsed["verdict"],
        "confidence": parsed["confidence"],
        "scores": parsed["scores"],
        "failure_codes": parsed["failure_codes"],
        "observations": parsed["observations"],
        "human_review_priority": parsed["human_review_priority"],
        "requires_human_review": True,
        "calibration_status": contract["authority"]["calibration_status"],
        "formal_admission_authorized": False,
        "backend": backend.backend_id,
        "model_id": backend.model_id,
        "contract_sha256": contract_sha256,
        "prompt_sha256": prompt_sha256,
        "input_evidence": list(request["images"]),
        "raw_model_response": raw_response,
    }


def run_quality_gate(
    request_manifest_path: Path,
    output_path: Path,
    report_path: Path,
    *,
    contract_path: Path,
    backend: QualityBackend,
    overwrite: bool = False,
) -> dict[str, Any]:
    request_manifest_path = request_manifest_path.expanduser().resolve()
    output_path = output_path.expanduser().resolve()
    report_path = report_path.expanduser().resolve()
    contract_path = contract_path.expanduser().resolve()
    if not request_manifest_path.is_file():
        raise FileNotFoundError(
            f"quality-gate request manifest is missing: {request_manifest_path}"
        )
    if output_path == report_path:
        raise ValueError("quality-gate output and report paths must differ")
    existing = [path for path in (output_path, report_path) if path.exists()]
    if existing and not overwrite:
        raise FileExistsError(f"quality-gate output exists: {existing}")
    contract = load_quality_contract(contract_path)
    contract_sha256 = sha256_file(contract_path)
    rows = read_jsonl(request_manifest_path)
    if not rows:
        raise ValueError("quality-gate request manifest is empty")
    request_ids = [
        row.get("request_id") for row in rows if isinstance(row.get("request_id"), str)
    ]
    if len(set(request_ids)) != len(request_ids):
        raise ValueError("quality-gate request IDs are duplicated")
    results: list[dict[str, Any]] = []
    for row in rows:
        request_id = row.get("request_id")
        try:
            validated = validate_quality_request(
                row, contract, base_dir=request_manifest_path.parent
            )
            prompt = build_quality_prompt(validated, contract)
            prompt_sha256 = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
            raw_response = backend.complete(
                validated,
                system_instruction=contract["system_instruction"],
                prompt=prompt,
            )
            parsed = parse_quality_response(raw_response, validated["task"], contract)
            result = _result_from_response(
                validated,
                parsed,
                raw_response,
                backend=backend,
                contract=contract,
                contract_sha256=contract_sha256,
                prompt_sha256=prompt_sha256,
            )
        except Exception as exc:
            result = {
                "schema_version": RESULT_SCHEMA,
                "workflow_id": contract["workflow_id"],
                "request_id": request_id,
                "request_sha256": _canonical_sha256(row),
                "task": row.get("task"),
                "profile": row.get("profile"),
                "part": row.get("part"),
                "response_status": "failed",
                "triage_status": "machine_error",
                "requires_human_review": True,
                "calibration_status": contract["authority"]["calibration_status"],
                "formal_admission_authorized": False,
                "backend": backend.backend_id,
                "model_id": backend.model_id,
                "contract_sha256": contract_sha256,
                "error_type": type(exc).__name__,
                "error": str(exc),
            }
        results.append(result)
    write_jsonl(output_path, results)
    completed = sum(row["response_status"] == "complete_diagnostic" for row in results)
    report = {
        "schema_version": REPORT_SCHEMA,
        "workflow_id": contract["workflow_id"],
        "status": "complete_diagnostic" if completed == len(results) else "incomplete",
        "request_manifest_path": str(request_manifest_path),
        "request_manifest_sha256": sha256_file(request_manifest_path),
        "contract_path": str(contract_path),
        "contract_sha256": contract_sha256,
        "output_path": str(output_path),
        "output_sha256": sha256_file(output_path),
        "records": len(results),
        "completed_diagnostic": completed,
        "failed": len(results) - completed,
        "backend": backend.backend_id,
        "model_id": backend.model_id,
        "calibration_status": contract["authority"]["calibration_status"],
        "formal_admission_authorized": False,
    }
    write_json(report_path, report)
    return report


def build_mask_quality_evidence(
    source_path: Path,
    mask_path: Path,
    output_dir: Path,
    *,
    prefix: str = "mask",
    alpha_path: Path | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    try:
        from PIL import Image, ImageChops, ImageFilter
    except ImportError as exc:
        raise RuntimeError("mask evidence rendering requires Pillow") from exc
    source_path = source_path.expanduser().resolve()
    mask_path = mask_path.expanduser().resolve()
    output_dir = output_dir.expanduser().resolve()
    alpha_path = alpha_path.expanduser().resolve() if alpha_path is not None else None
    for path in [source_path, mask_path, *([alpha_path] if alpha_path else [])]:
        if not path.is_file():
            raise FileNotFoundError(f"mask evidence input is missing: {path}")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", prefix):
        raise ValueError("mask evidence prefix is invalid")
    outputs = {
        "mask_overlay": output_dir / f"{prefix}.mask_overlay.png",
        "checkerboard_cutout": output_dir / f"{prefix}.checkerboard_cutout.png",
    }
    if alpha_path is not None:
        outputs["alpha_preview"] = output_dir / f"{prefix}.alpha_preview.png"
    existing = [path for path in outputs.values() if path.exists()]
    if existing and not overwrite:
        raise FileExistsError(f"mask evidence output exists: {existing}")
    output_dir.mkdir(parents=True, exist_ok=True)
    with Image.open(source_path) as opened:
        source = opened.convert("RGB")
    with Image.open(mask_path) as opened:
        mask = opened.convert("L")
    if mask.size != source.size:
        raise ValueError("mask evidence source and mask dimensions differ")
    if alpha_path is not None:
        with Image.open(alpha_path) as opened:
            alpha = opened.convert("L")
        if alpha.size != source.size:
            raise ValueError("mask evidence source and alpha dimensions differ")
    else:
        alpha = mask
    tint = Image.blend(source, Image.new("RGB", source.size, (230, 48, 48)), 0.45)
    overlay = Image.composite(tint, source, mask)
    edge = ImageChops.subtract(
        mask.filter(ImageFilter.MaxFilter(3)), mask.filter(ImageFilter.MinFilter(3))
    ).point(lambda value: 255 if value >= 32 else 0)
    overlay = Image.composite(Image.new("RGB", source.size, (255, 220, 32)), overlay, edge)
    overlay.save(outputs["mask_overlay"], format="PNG")
    tile = max(8, min(source.size) // 24)
    checker_tile = Image.new("RGB", (tile * 2, tile * 2), (222, 222, 222))
    checker_tile.paste((166, 166, 166), (tile, 0, tile * 2, tile))
    checker_tile.paste((166, 166, 166), (0, tile, tile, tile * 2))
    checker = Image.new("RGB", source.size)
    for y in range(0, source.height, checker_tile.height):
        for x in range(0, source.width, checker_tile.width):
            checker.paste(checker_tile, (x, y))
    checker.paste(source, (0, 0), alpha)
    checker.save(outputs["checkerboard_cutout"], format="PNG")
    if alpha_path is not None:
        alpha.save(outputs["alpha_preview"], format="PNG")
    evidence = [
        {
            "role": role,
            "path": str(path),
            "sha256": sha256_file(path),
        }
        for role, path in outputs.items()
    ]
    return {
        "schema_version": EVIDENCE_SCHEMA,
        "source_path": str(source_path),
        "source_sha256": sha256_file(source_path),
        "mask_path": str(mask_path),
        "mask_sha256": sha256_file(mask_path),
        "alpha_path": str(alpha_path) if alpha_path else None,
        "alpha_sha256": sha256_file(alpha_path) if alpha_path else None,
        "evidence": evidence,
    }
