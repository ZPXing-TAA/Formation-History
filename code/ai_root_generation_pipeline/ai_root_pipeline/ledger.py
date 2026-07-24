from __future__ import annotations

import json
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class TaskLedger:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(str(path), timeout=60, isolation_level=None)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA journal_mode=WAL")
        self.connection.execute("PRAGMA synchronous=FULL")
        self.connection.execute("PRAGMA busy_timeout=60000")
        self._create_schema()

    def close(self) -> None:
        self.connection.close()

    def _create_schema(self) -> None:
        self.connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS tasks (
                task_id TEXT PRIMARY KEY,
                generator_id TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('pending','running','completed','failed')),
                attempts INTEGER NOT NULL DEFAULT 0,
                worker_id TEXT,
                lease_until REAL,
                output_path TEXT,
                error TEXT,
                created_at_utc TEXT NOT NULL,
                updated_at_utc TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_tasks_claim
              ON tasks(generator_id, status, lease_until, task_id);
            """
        )

    @contextmanager
    def _transaction(self) -> Iterator[None]:
        self.connection.execute("BEGIN IMMEDIATE")
        try:
            yield
        except Exception:
            self.connection.execute("ROLLBACK")
            raise
        else:
            self.connection.execute("COMMIT")

    def seed(self, tasks: list[dict[str, Any]]) -> tuple[int, int]:
        inserted = existing = 0
        now = utc_now()
        with self._transaction():
            for task in tasks:
                payload = json.dumps(task, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                row = self.connection.execute(
                    "SELECT payload_json FROM tasks WHERE task_id=?", (task["task_id"],)
                ).fetchone()
                if row:
                    if row["payload_json"] != payload:
                        raise ValueError(f"task payload changed for existing task_id {task['task_id']}")
                    existing += 1
                    continue
                self.connection.execute(
                    "INSERT INTO tasks(task_id,generator_id,payload_json,status,created_at_utc,updated_at_utc) "
                    "VALUES(?,?,?,'pending',?,?)",
                    (task["task_id"], task["generator_id"], payload, now, now),
                )
                inserted += 1
        return inserted, existing

    def claim(self, generator_id: str, worker_id: str, *, lease_seconds: int, max_attempts: int) -> dict[str, Any] | None:
        now_epoch = time.time()
        now = utc_now()
        with self._transaction():
            row = self.connection.execute(
                """
                SELECT task_id, payload_json FROM tasks
                WHERE generator_id=? AND attempts < ? AND (
                    status='pending' OR (status='running' AND lease_until < ?)
                )
                ORDER BY task_id LIMIT 1
                """,
                (generator_id, max_attempts, now_epoch),
            ).fetchone()
            if not row:
                return None
            updated = self.connection.execute(
                """
                UPDATE tasks SET status='running', attempts=attempts+1, worker_id=?,
                    lease_until=?, error=NULL, updated_at_utc=?
                WHERE task_id=? AND (status='pending' OR (status='running' AND lease_until < ?))
                """,
                (worker_id, now_epoch + lease_seconds, now, row["task_id"], now_epoch),
            )
            if updated.rowcount != 1:
                return None
            return json.loads(row["payload_json"])

    def complete(self, task_id: str, worker_id: str, output_path: str) -> None:
        updated = self.connection.execute(
            "UPDATE tasks SET status='completed', output_path=?, lease_until=NULL, updated_at_utc=? "
            "WHERE task_id=? AND status='running' AND worker_id=?",
            (output_path, utc_now(), task_id, worker_id),
        )
        if updated.rowcount != 1:
            raise RuntimeError(f"lost task lease before completion: {task_id}")

    def fail(self, task_id: str, worker_id: str, error: str) -> None:
        self.connection.execute(
            "UPDATE tasks SET status='failed', error=?, lease_until=NULL, updated_at_utc=? "
            "WHERE task_id=? AND status='running' AND worker_id=?",
            (error[:4000], utc_now(), task_id, worker_id),
        )

    def retry_failed(self, generator_id: str | None = None) -> int:
        if generator_id:
            result = self.connection.execute(
                "UPDATE tasks SET status='pending', worker_id=NULL, lease_until=NULL, error=NULL, updated_at_utc=? "
                "WHERE status='failed' AND generator_id=?",
                (utc_now(), generator_id),
            )
        else:
            result = self.connection.execute(
                "UPDATE tasks SET status='pending', worker_id=NULL, lease_until=NULL, error=NULL, updated_at_utc=? "
                "WHERE status='failed'",
                (utc_now(),),
            )
        return result.rowcount

    def stats(self) -> dict[str, Any]:
        rows = self.connection.execute(
            "SELECT generator_id,status,COUNT(*) AS n FROM tasks GROUP BY generator_id,status ORDER BY generator_id,status"
        ).fetchall()
        total = self.connection.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
        by_generator: dict[str, dict[str, int]] = {}
        by_status: dict[str, int] = {}
        for row in rows:
            by_generator.setdefault(row["generator_id"], {})[row["status"]] = row["n"]
            by_status[row["status"]] = by_status.get(row["status"], 0) + row["n"]
        return {"total": total, "by_status": by_status, "by_generator": by_generator}
