from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest


REPO_ROOT = Path(__file__).resolve().parents[3]
VALIDATOR_PATH = (
    REPO_ROOT
    / "plans"
    / "formation_history_v2_post_pilot_freeze_20260727"
    / "validate_freeze_package.py"
)


def _load_validator():
    spec = importlib.util.spec_from_file_location("fhv2_freeze_validator", VALIDATOR_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load validator at {VALIDATOR_PATH}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PostPilotFreezeContractTests(unittest.TestCase):
    def test_package_invariants_close(self) -> None:
        module = _load_validator()
        self.assertEqual(
            module.validate_package(),
            [
                "freeze contract parsed",
                "decision register parsed",
                "scientific invariants closed",
                "formal production remains blocked",
            ],
        )


if __name__ == "__main__":
    unittest.main()
