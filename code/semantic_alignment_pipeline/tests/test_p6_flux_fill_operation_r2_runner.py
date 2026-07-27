from __future__ import annotations

import importlib.util
import json
import sys
import types
import unittest
from pathlib import Path

import numpy as np
from PIL import Image


ROOT = Path(__file__).resolve().parents[1]

if importlib.util.find_spec("torch") is None:
    sys.modules["torch"] = types.ModuleType("torch")


def load_script(name: str, relative: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load script: {relative}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


runner = load_script(
    "fhv2_run_p6_flux_fill_smoke",
    "scripts/fhv2_qualification_v1/run_p6_flux_fill_smoke.py",
)
preparer = load_script(
    "fhv2_prepare_p6_flux_fill_inputs",
    "scripts/fhv2_qualification_v1/prepare_p6_flux_fill_inputs.py",
)


class P6FluxFillOperationR2RunnerTests(unittest.TestCase):
    def test_inner_transition_never_changes_outside_M(self) -> None:
        source_array = np.full((8, 8, 3), 17, dtype=np.uint8)
        raw_array = np.full((8, 8, 3), 231, dtype=np.uint8)
        mask_array = np.zeros((8, 8), dtype=np.uint8)
        mask_array[2:6, 2:6] = 255
        restored, alpha = runner.inner_transition_restore(
            Image.fromarray(source_array, "RGB"),
            Image.fromarray(raw_array, "RGB"),
            Image.fromarray(mask_array, "L"),
            width_px=2,
        )
        restored_array = np.asarray(restored)
        outside = mask_array == 0
        self.assertTrue(np.array_equal(restored_array[outside], source_array[outside]))
        self.assertTrue(np.all(np.asarray(alpha)[outside] == 0))
        self.assertGreater(int(restored_array[3, 3, 0]), int(restored_array[2, 2, 0]))

    def test_r2_recipe_versions_are_distinct(self) -> None:
        payload = json.loads(
            (ROOT / "configs/p6_flux1_fill_operation_recipes_v2.json").read_text(
                encoding="utf-8"
            )
        )
        recipes = runner.operation_recipe_map(payload)
        versions = {row["recipe_version"] for row in recipes.values()}
        self.assertEqual(len(versions), 4)

    def test_frame_margin_uses_nearest_canvas_edge(self) -> None:
        self.assertEqual(preparer.frame_margin((20, 30, 900, 980)), 20)
        self.assertEqual(preparer.frame_margin(None), 0)


if __name__ == "__main__":
    unittest.main()
