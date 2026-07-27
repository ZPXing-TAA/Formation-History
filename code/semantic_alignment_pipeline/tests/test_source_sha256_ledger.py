from __future__ import annotations

import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).parents[1] / "scripts" / "build_source_sha256_ledger.py"
SPEC = importlib.util.spec_from_file_location("source_sha256_ledger", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
ledger = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ledger)


class SourceSha256LedgerTests(unittest.TestCase):
    def test_builds_resumable_content_bound_ledger(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sources = root / "sources"
            sources.mkdir()
            first = sources / "one.raw"
            second = sources / "two.raw"
            first.write_bytes(b"one")
            second.write_bytes(b"two")
            manifest = root / "manifest.jsonl"
            records = [
                {
                    "image_id": f"test:{path.stem}",
                    "dataset": "test",
                    "image_path": str(path),
                    "relative_source_path": path.name,
                    "source_format": "RAW",
                    "source_size_bytes": path.stat().st_size,
                }
                for path in (first, second)
            ]
            manifest.write_text(
                "".join(json.dumps(row) + "\n" for row in records), encoding="utf-8"
            )
            output = root / "ledger.jsonl"

            report = ledger.build_ledger(
                manifest, output, workers=2, progress_every=1
            )
            again = ledger.build_ledger(
                manifest, output, workers=2, progress_every=1
            )
            rows = ledger.read_jsonl(output)

            self.assertEqual(report["status"], "complete")
            self.assertEqual(again["status"], "already_complete")
            self.assertEqual(len(rows), 2)
            self.assertEqual(
                rows[0]["source_sha256"], hashlib.sha256(b"one").hexdigest()
            )
            self.assertEqual(rows[1]["source_path"], str(second.resolve()))

    def test_rejects_stale_source_size_before_hashing(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "image.raw"
            source.write_bytes(b"content")
            manifest = root / "manifest.jsonl"
            manifest.write_text(
                json.dumps(
                    {
                        "image_id": "test:one",
                        "dataset": "test",
                        "image_path": str(source),
                        "source_size_bytes": 1,
                    }
                )
                + "\n",
                encoding="utf-8",
            )

            with self.assertRaisesRegex(ValueError, "source size is stale"):
                ledger.build_ledger(manifest, root / "ledger.jsonl")


if __name__ == "__main__":
    unittest.main()
