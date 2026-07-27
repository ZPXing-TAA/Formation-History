from __future__ import annotations

import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from PIL import Image, ImageDraw

from semantic_alignment.io import read_jsonl, sha256_file, write_jsonl
from semantic_alignment.visual_quality_gate import (
    MockQualityBackend,
    OpenAICompatibleQualityBackend,
    build_mask_quality_evidence,
    build_quality_prompt,
    load_quality_contract,
    parse_quality_response,
    preflight_local_model_bundle,
    run_quality_gate,
    validate_quality_request,
)


PIPELINE_ROOT = Path(__file__).resolve().parents[1]
CONTRACT_PATH = PIPELINE_ROOT / "configs" / "qwen3vl_visual_quality_gate_v1.json"


class _FakeOpenAIHandler(BaseHTTPRequestHandler):
    requests: list[dict] = []
    response_text = ""

    def do_GET(self) -> None:  # noqa: N802
        if self.path != "/v1/models":
            self.send_error(404)
            return
        self._send_json({"object": "list", "data": [{"id": "fake-qwen3vl"}]})

    def do_POST(self) -> None:  # noqa: N802
        if self.path != "/v1/chat/completions":
            self.send_error(404)
            return
        length = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(length))
        type(self).requests.append(payload)
        self._send_json(
            {
                "choices": [
                    {"message": {"role": "assistant", "content": self.response_text}}
                ]
            }
        )

    def _send_json(self, value: dict) -> None:
        encoded = json.dumps(value).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def log_message(self, format: str, *args) -> None:
        del format, args


class VisualQualityGateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.contract = load_quality_contract(CONTRACT_PATH)

    @staticmethod
    def _source_and_mask(root: Path) -> tuple[Path, Path]:
        root.mkdir(parents=True, exist_ok=True)
        source = root / "source.png"
        mask = root / "mask.png"
        image = Image.new("RGB", (64, 48), (35, 90, 140))
        draw = ImageDraw.Draw(image)
        draw.rectangle((20, 12, 43, 38), fill=(210, 80, 45))
        image.save(source)
        mask_image = Image.new("L", image.size, 0)
        ImageDraw.Draw(mask_image).rectangle((20, 12, 43, 38), fill=255)
        mask_image.save(mask)
        return source, mask

    @staticmethod
    def _image_row(role: str, path: Path) -> dict[str, str]:
        return {"role": role, "path": str(path), "sha256": sha256_file(path)}

    def _mask_request(self, root: Path) -> dict:
        source, mask = self._source_and_mask(root)
        evidence = build_mask_quality_evidence(source, mask, root / "evidence")
        return {
            "schema_version": "fh_visual_quality_request_v1",
            "request_id": "synthetic-mask-001",
            "task": "mask_quality",
            "profile": "semantic_object_mask",
            "part": 2,
            "context": {"target_description": "the orange rectangle"},
            "images": [
                self._image_row("source", source),
                *evidence["evidence"],
            ],
        }

    def test_contract_freezes_three_independent_diagnostic_tasks(self) -> None:
        self.assertEqual(
            set(self.contract["tasks"]),
            {"mask_quality", "edit_compliance", "placement_plausibility"},
        )
        self.assertFalse(self.contract["authority"]["formal_admission_authorized"])
        self.assertEqual(self.contract["authority"]["calibration_status"], "unvalidated")
        self.assertIn("Never assume M equals S", self.contract["system_instruction"])

    def test_synthetic_mask_evidence_and_mock_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            request = self._mask_request(root)
            requests = root / "requests.jsonl"
            output = root / "results.jsonl"
            report = root / "report.json"
            write_jsonl(requests, [request])
            summary = run_quality_gate(
                requests,
                output,
                report,
                contract_path=CONTRACT_PATH,
                backend=MockQualityBackend(),
            )
            result = read_jsonl(output)[0]
            self.assertEqual(summary["status"], "complete_diagnostic")
            self.assertEqual(result["triage_status"], "machine_pass_candidate")
            self.assertTrue(result["requires_human_review"])
            self.assertFalse(result["formal_admission_authorized"])
            self.assertEqual(
                {item["role"] for item in result["input_evidence"]},
                {"source", "mask_overlay", "checkerboard_cutout"},
            )

    def test_mock_batch_connectivity_covers_all_three_tasks(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, _ = self._source_and_mask(root)
            mask_request = self._mask_request(root / "mask_case")
            edit_request = {
                "schema_version": "fh_visual_quality_request_v1",
                "request_id": "synthetic-edit-001",
                "task": "edit_compliance",
                "profile": "global_edit",
                "part": 4,
                "context": {"operation_description": "make the object blue"},
                "images": [
                    self._image_row("source", source),
                    self._image_row("output", source),
                ],
            }
            placement_request = {
                "schema_version": "fh_visual_quality_request_v1",
                "request_id": "synthetic-placement-001",
                "task": "placement_plausibility",
                "profile": "single_insert",
                "part": 7,
                "context": {
                    "foreground_description": "one orange rectangle",
                    "placement_intent": "standing on the blue surface",
                },
                "images": [
                    self._image_row("foreground_cutout", source),
                    self._image_row("background", source),
                    self._image_row("composite", source),
                ],
            }
            requests = root / "three_tasks.jsonl"
            output = root / "three_tasks.results.jsonl"
            report = root / "three_tasks.report.json"
            write_jsonl(requests, [mask_request, edit_request, placement_request])
            summary = run_quality_gate(
                requests,
                output,
                report,
                contract_path=CONTRACT_PATH,
                backend=MockQualityBackend(),
            )
            results = read_jsonl(output)
            self.assertEqual(summary["completed_diagnostic"], 3)
            self.assertEqual(
                {result["task"] for result in results},
                {"mask_quality", "edit_compliance", "placement_plausibility"},
            )
            self.assertTrue(
                all(result["formal_admission_authorized"] is False for result in results)
            )

    def test_prompt_preserves_causal_m_and_post_edit_s_distinction(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, _ = self._source_and_mask(root)
            roles = [
                "source",
                "output",
                "causal_mask_overlay",
                "semantic_support_overlay",
            ]
            request = {
                "schema_version": "fh_visual_quality_request_v1",
                "request_id": "synthetic-p6-001",
                "task": "edit_compliance",
                "profile": "pixel_local_inpaint",
                "part": 6,
                "context": {
                    "operation_description": "add one orange object",
                    "operation_family": "entity_add",
                },
                "images": [self._image_row(role, source) for role in roles],
            }
            validated = validate_quality_request(request, self.contract, base_dir=root)
            prompt = build_quality_prompt(validated, self.contract)
            self.assertIn("distinct definitions", prompt)
            self.assertIn("M_S_SEMANTICS_CONFLATED", prompt)
            self.assertNotIn("P6", prompt)

    def test_request_rejects_provenance_context_before_model_prompt(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            request = self._mask_request(root)
            request["context"]["dataset_id"] = "raise"
            with self.assertRaisesRegex(ValueError, "unsupported fields"):
                validate_quality_request(request, self.contract, base_dir=root)

    def test_response_parser_rejects_pass_with_failure_code(self) -> None:
        response = {
            "verdict": "pass",
            "confidence": "high",
            "scores": {
                criterion: 4
                for criterion in self.contract["tasks"]["mask_quality"]["criteria"]
            },
            "failure_codes": ["MASK_BACKGROUND_LEAKAGE"],
            "observations": ["Background is visible."],
            "human_review_priority": "high",
        }
        with self.assertRaisesRegex(ValueError, "pass verdict"):
            parse_quality_response(
                json.dumps(response), "mask_quality", self.contract
            )

    def test_openai_compatible_preflight_and_multimage_chat_connect(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            request = self._mask_request(root)
            requests = root / "requests.jsonl"
            output = root / "results.jsonl"
            report = root / "report.json"
            write_jsonl(requests, [request])
            _FakeOpenAIHandler.requests = []
            _FakeOpenAIHandler.response_text = json.dumps(
                {
                    "verdict": "pass",
                    "confidence": "high",
                    "scores": {
                        criterion: 4
                        for criterion in self.contract["tasks"]["mask_quality"]["criteria"]
                    },
                    "failure_codes": [],
                    "observations": ["The synthetic object is isolated."],
                    "human_review_priority": "routine",
                }
            )
            server = ThreadingHTTPServer(("127.0.0.1", 0), _FakeOpenAIHandler)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                backend = OpenAICompatibleQualityBackend(
                    base_url=f"http://127.0.0.1:{server.server_port}",
                    model_id="fake-qwen3vl",
                )
                preflight = backend.preflight()
                self.assertTrue(preflight["ready"])
                run_quality_gate(
                    requests,
                    output,
                    report,
                    contract_path=CONTRACT_PATH,
                    backend=backend,
                )
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)
            payload = _FakeOpenAIHandler.requests[0]
            content = payload["messages"][1]["content"]
            image_items = [item for item in content if item["type"] == "image_url"]
            self.assertEqual(len(image_items), 3)
            self.assertTrue(
                all(
                    item["image_url"]["url"].startswith("data:image/png;base64,")
                    for item in image_items
                )
            )
            self.assertIn(
                "diagnostic only", payload["messages"][0]["content"]
            )

    def test_local_bundle_preflight_is_static_and_supports_dense_or_moe(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            model = Path(directory) / "Qwen3-VL-fixture"
            model.mkdir()
            (model / "config.json").write_text(
                json.dumps(
                    {
                        "model_type": "qwen3_vl",
                        "architectures": ["Qwen3VLForConditionalGeneration"],
                    }
                ),
                encoding="utf-8",
            )
            (model / "preprocessor_config.json").write_text("{}\n", encoding="utf-8")
            (model / "tokenizer_config.json").write_text("{}\n", encoding="utf-8")
            (model / "model.safetensors").write_bytes(b"static fixture only")
            result = preflight_local_model_bundle(model)
            self.assertTrue(result["ready"])
            self.assertFalse(result["weights_loaded"])
            self.assertFalse(result["inference_executed"])


if __name__ == "__main__":
    unittest.main()
