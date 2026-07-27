from __future__ import annotations

import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock


SCRIPT = (
    Path(__file__).parents[1]
    / "scripts"
    / "build_dataset_finalization_registry.py"
)
SPEC = importlib.util.spec_from_file_location("dataset_finalization_registry", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
registry = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(registry)


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class DatasetFinalizationRegistryTests(unittest.TestCase):
    def _write_config(
        self,
        root: Path,
        artifacts: list[dict[str, object]],
        *,
        name: str = "registry-config.json",
        extra: dict[str, object] | None = None,
    ) -> Path:
        value: dict[str, object] = {
            "schema_version": registry.CONFIG_SCHEMA,
            "registry_id": "formation-history-finalization-test",
            "base_dir": str(root),
            "artifacts": artifacts,
        }
        if extra:
            value.update(extra)
        path = root / name
        path.write_text(
            json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        return path

    def _file_artifact(
        self,
        artifact_id: str,
        path: str,
        *,
        status: str = "canonical",
        **extra: object,
    ) -> dict[str, object]:
        return {
            "artifact_id": artifact_id,
            "kind": "file",
            "path": path,
            "status": status,
            **extra,
        }

    def test_builds_reproducible_registry_and_hashes_only_key_files(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            lineage = root / "lineage.jsonl"
            lineage.write_text('{"image_id":"one"}\n', encoding="utf-8")
            old_lineage = root / "lineage-old.jsonl"
            old_lineage.write_text('{"image_id":"old"}\n', encoding="utf-8")
            pilot = root / "pilot-failed"
            pilot.mkdir()
            pilot_config = pilot / "config.json"
            pilot_config.write_text('{"batch":8}\n', encoding="utf-8")
            pilot_log = pilot / "error.log"
            pilot_log.write_text("out of memory\n", encoding="utf-8")
            unlisted_pixels = pilot / "partial.npy"
            unlisted_pixels.write_bytes(b"not part of the configured digest")

            artifacts = [
                {
                    "artifact_id": "failed-pilot",
                    "kind": "directory",
                    "path": "pilot-failed",
                    "status": "failed_incomplete",
                    "description": "Retained failure evidence, not a usable result.",
                    "key_files": [
                        {
                            "path": "error.log",
                            "expected_sha256": file_sha256(pilot_log).upper(),
                            "expected_size_bytes": pilot_log.stat().st_size,
                        },
                        {"path": "config.json"},
                    ],
                },
                {
                    "artifact_id": "pending-prototypes",
                    "kind": "file",
                    "path": "semantic-prototypes.npy",
                    "status": "pending",
                    "allow_missing": True,
                    "metadata": {"blocked_on": "full GPU embedding extraction"},
                },
                self._file_artifact(
                    "joint-lineage",
                    "lineage.jsonl",
                    expected_sha256=file_sha256(lineage),
                    expected_size_bytes=lineage.stat().st_size,
                ),
                self._file_artifact(
                    "old-lineage",
                    "lineage-old.jsonl",
                    status="valid_superseded",
                ),
            ]
            config = self._write_config(root, artifacts)
            first_output = root / "registry-one.json"
            first = registry.build_registry(config, first_output)

            self.assertEqual(first["schema_version"], registry.REGISTRY_SCHEMA)
            self.assertEqual(first["artifact_count"], 4)
            self.assertEqual(
                first["status_counts"],
                {
                    "canonical": 1,
                    "valid_superseded": 1,
                    "failed_incomplete": 1,
                    "pending": 1,
                },
            )
            self.assertEqual(
                [row["artifact_id"] for row in first["artifacts"]],
                ["failed-pilot", "joint-lineage", "old-lineage", "pending-prototypes"],
            )
            by_id = {row["artifact_id"]: row for row in first["artifacts"]}
            self.assertEqual(by_id["joint-lineage"]["sha256"], file_sha256(lineage))
            self.assertEqual(by_id["joint-lineage"]["sha256_scope"], "file_content")
            self.assertFalse(by_id["pending-prototypes"]["exists"])
            self.assertIsNone(by_id["pending-prototypes"]["sha256"])
            self.assertIsNone(by_id["pending-prototypes"]["size_bytes"])

            pilot_row = by_id["failed-pilot"]
            self.assertEqual(pilot_row["key_file_count"], 2)
            self.assertEqual(
                [row["relative_path"] for row in pilot_row["key_files"]],
                ["config.json", "error.log"],
            )
            expected_index = {
                "schema_version": registry.DIRECTORY_INDEX_SCHEMA,
                "files": [
                    {
                        "relative_path": row["relative_path"],
                        "sha256": row["sha256"],
                        "size_bytes": row["size_bytes"],
                    }
                    for row in pilot_row["key_files"]
                ],
            }
            self.assertEqual(
                pilot_row["sha256"], registry.canonical_sha256(expected_index)
            )
            self.assertEqual(
                pilot_row["size_bytes"],
                pilot_config.stat().st_size + pilot_log.stat().st_size,
            )

            # Changing an unlisted file must not affect the directory binding or output.
            unlisted_pixels.write_bytes(b"changed, but deliberately still unlisted")
            second_output = root / "registry-two.json"
            second = registry.build_registry(config, second_output)
            self.assertEqual(first, second)
            self.assertEqual(first_output.read_bytes(), second_output.read_bytes())

    def test_rejects_invalid_status_sha_missing_path_and_unknown_field(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            artifact = root / "artifact.json"
            artifact.write_text("{}\n", encoding="utf-8")
            cases = [
                (
                    self._file_artifact("bad-status", "artifact.json", status="complete"),
                    ValueError,
                    "invalid status",
                ),
                (
                    self._file_artifact(
                        "bad-sha", "artifact.json", expected_sha256="not-a-sha"
                    ),
                    ValueError,
                    "invalid expected SHA-256",
                ),
                (
                    self._file_artifact("missing", "missing.json"),
                    FileNotFoundError,
                    "artifact path is missing",
                ),
                (
                    self._file_artifact(
                        "typo", "artifact.json", expected_sha="0" * 64
                    ),
                    ValueError,
                    "unknown artifact field",
                ),
                (
                    self._file_artifact(
                        "wrong-sha", "artifact.json", expected_sha256="0" * 64
                    ),
                    ValueError,
                    "SHA-256 mismatch",
                ),
                (
                    self._file_artifact(
                        "wrong-size", "artifact.json", expected_size_bytes=999
                    ),
                    ValueError,
                    "size mismatch",
                ),
            ]
            for index, (entry, exception, pattern) in enumerate(cases):
                with self.subTest(index=index):
                    config = self._write_config(
                        root, [entry], name=f"invalid-{index}.json"
                    )
                    with self.assertRaisesRegex(exception, pattern):
                        registry.build_registry(config, root / f"output-{index}.json")

    def test_missing_artifact_exception_is_narrowly_pending_and_explicit(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pending_without_opt_in = self._file_artifact(
                "pending", "future.npy", status="pending"
            )
            config = self._write_config(root, [pending_without_opt_in], name="one.json")
            with self.assertRaises(FileNotFoundError):
                registry.build_registry(config, root / "one-output.json")

            non_pending_opt_in = self._file_artifact(
                "canonical", "future.npy", allow_missing=True
            )
            config = self._write_config(root, [non_pending_opt_in], name="two.json")
            with self.assertRaisesRegex(ValueError, "only valid for pending"):
                registry.build_registry(config, root / "two-output.json")

            pending_with_unverifiable_hash = self._file_artifact(
                "pending",
                "future.npy",
                status="pending",
                allow_missing=True,
                expected_sha256="0" * 64,
            )
            config = self._write_config(
                root, [pending_with_unverifiable_hash], name="three.json"
            )
            with self.assertRaisesRegex(ValueError, "cannot have expected hash or size"):
                registry.build_registry(config, root / "three-output.json")

            pending_directory = {
                "artifact_id": "pending-directory",
                "kind": "directory",
                "path": "future-directory",
                "status": "pending",
                "allow_missing": True,
            }
            config = self._write_config(
                root, [pending_directory], name="four.json"
            )
            with self.assertRaisesRegex(ValueError, "must not materialize"):
                registry.build_registry(
                    config, root / "future-directory" / "registry.json"
                )
            self.assertFalse((root / "future-directory").exists())

    def test_rejects_key_file_escape_symlink_escape_and_duplicates(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pilot = root / "pilot"
            pilot.mkdir()
            key = pilot / "report.json"
            key.write_text("{}\n", encoding="utf-8")
            outside = root / "outside.json"
            outside.write_text("{}\n", encoding="utf-8")

            def directory_entry(paths: list[str]) -> dict[str, object]:
                return {
                    "artifact_id": "pilot",
                    "kind": "directory",
                    "path": "pilot",
                    "status": "failed_incomplete",
                    "key_files": [{"path": path} for path in paths],
                }

            config = self._write_config(
                root, [directory_entry(["../outside.json"])], name="escape.json"
            )
            with self.assertRaisesRegex(ValueError, "may not contain"):
                registry.build_registry(config, root / "escape-output.json")

            config = self._write_config(
                root,
                [directory_entry(["report.json", "report.json"])],
                name="duplicate.json",
            )
            with self.assertRaisesRegex(ValueError, "duplicate key file"):
                registry.build_registry(config, root / "duplicate-output.json")

            link = pilot / "outside-link.json"
            link.symlink_to(outside)
            config = self._write_config(
                root, [directory_entry(["outside-link.json"])], name="symlink.json"
            )
            with self.assertRaisesRegex(ValueError, "resolves outside"):
                registry.build_registry(config, root / "symlink-output.json")

    def test_rejects_duplicate_registered_content_file_across_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            nested = root / "nested"
            nested.mkdir()
            key = nested / "key.json"
            key.write_text("{}\n", encoding="utf-8")
            artifacts = [
                {
                    "artifact_id": "first",
                    "kind": "directory",
                    "path": ".",
                    "status": "canonical",
                    "key_files": [{"path": "nested/key.json"}],
                },
                self._file_artifact(
                    "second", "nested/key.json", status="valid_superseded"
                ),
            ]
            config = self._write_config(root, artifacts)
            with self.assertRaisesRegex(ValueError, "duplicate registered content file"):
                registry.build_registry(config, root / "output.json")

    def test_output_never_overwrites_config_or_registered_files(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            artifact = root / "artifact.json"
            artifact.write_text("do not replace artifact\n", encoding="utf-8")
            pilot = root / "pilot"
            pilot.mkdir()
            key = pilot / "key.json"
            key.write_text("do not replace key\n", encoding="utf-8")
            artifacts = [
                self._file_artifact("artifact", "artifact.json"),
                {
                    "artifact_id": "pilot",
                    "kind": "directory",
                    "path": "pilot",
                    "status": "failed_incomplete",
                    "key_files": [{"path": "key.json"}],
                },
            ]
            config = self._write_config(root, artifacts)
            config_before = config.read_bytes()
            artifact_before = artifact.read_bytes()
            key_before = key.read_bytes()

            with self.assertRaisesRegex(ValueError, "must not overwrite the registry config"):
                registry.build_registry(config, config, overwrite=True)
            with self.assertRaisesRegex(ValueError, "must not overwrite a registered artifact"):
                registry.build_registry(config, artifact, overwrite=True)
            with self.assertRaisesRegex(ValueError, "must not overwrite a registered artifact"):
                registry.build_registry(config, key, overwrite=True)

            self.assertEqual(config.read_bytes(), config_before)
            self.assertEqual(artifact.read_bytes(), artifact_before)
            self.assertEqual(key.read_bytes(), key_before)

            existing = root / "existing-output.json"
            existing.write_text("keep existing output\n", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                registry.build_registry(config, existing)
            self.assertEqual(existing.read_text(encoding="utf-8"), "keep existing output\n")

    def test_failed_atomic_replace_preserves_old_output_and_cleans_temporary(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            artifact = root / "artifact.json"
            artifact.write_text("{}\n", encoding="utf-8")
            config = self._write_config(
                root, [self._file_artifact("artifact", "artifact.json")]
            )
            output = root / "registry.json"
            output.write_text("old registry\n", encoding="utf-8")

            with mock.patch.object(registry.os, "replace", side_effect=OSError("boom")):
                with self.assertRaisesRegex(OSError, "boom"):
                    registry.build_registry(config, output, overwrite=True)

            self.assertEqual(output.read_text(encoding="utf-8"), "old registry\n")
            self.assertEqual(list(root.glob(".registry.json.*.tmp")), [])

    def test_no_overwrite_commit_does_not_clobber_racing_output(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            artifact = root / "artifact.json"
            artifact.write_text("{}\n", encoding="utf-8")
            config = self._write_config(
                root, [self._file_artifact("artifact", "artifact.json")]
            )
            output = root / "racing-registry.json"
            original_materialize = registry._materialize_artifact

            def materialize_and_create_output(
                *args: object, **kwargs: object
            ) -> object:
                result = original_materialize(*args, **kwargs)
                output.write_text("created concurrently\n", encoding="utf-8")
                return result

            with mock.patch.object(
                registry,
                "_materialize_artifact",
                side_effect=materialize_and_create_output,
            ):
                with self.assertRaisesRegex(FileExistsError, "appeared during construction"):
                    registry.build_registry(config, output)

            self.assertEqual(output.read_text(encoding="utf-8"), "created concurrently\n")
            self.assertEqual(list(root.glob(".racing-registry.json.*.tmp")), [])

    def test_revalidates_config_and_registered_files_before_commit(self) -> None:
        for target_name in ("config", "artifact"):
            with self.subTest(target=target_name), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                artifact = root / "artifact.json"
                artifact.write_text("{}\n", encoding="utf-8")
                config = self._write_config(
                    root, [self._file_artifact("artifact", "artifact.json")]
                )
                output = root / "must-not-write.json"
                target = config if target_name == "config" else artifact
                original_materialize = registry._materialize_artifact

                def materialize_and_mutate_input(
                    *args: object, **kwargs: object
                ) -> object:
                    result = original_materialize(*args, **kwargs)
                    target.write_bytes(target.read_bytes() + b"\n")
                    return result

                with mock.patch.object(
                    registry,
                    "_materialize_artifact",
                    side_effect=materialize_and_mutate_input,
                ):
                    with self.assertRaisesRegex(RuntimeError, "changed after validation"):
                        registry.build_registry(config, output)
                self.assertFalse(output.exists())

    def test_revalidates_that_pending_paths_remain_missing(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pending = root / "future.npy"
            config = self._write_config(
                root,
                [
                    self._file_artifact(
                        "pending",
                        "future.npy",
                        status="pending",
                        allow_missing=True,
                    )
                ],
            )
            output = root / "must-not-write.json"
            original_materialize = registry._materialize_artifact

            def materialize_and_create_pending(
                *args: object, **kwargs: object
            ) -> object:
                result = original_materialize(*args, **kwargs)
                pending.write_bytes(b"concurrent GPU output")
                return result

            with mock.patch.object(
                registry,
                "_materialize_artifact",
                side_effect=materialize_and_create_pending,
            ):
                with self.assertRaisesRegex(RuntimeError, "pending artifact appeared"):
                    registry.build_registry(config, output)
            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
