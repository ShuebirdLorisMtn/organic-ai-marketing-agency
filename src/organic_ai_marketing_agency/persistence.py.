
"""Durable, product-isolated task and approval persistence.

Each product's operational records are stored in that product's own
product.sqlite3 database. State changes are recorded in an append-only
event table. This is application-level isolation, not an OS security boundary.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

from .models import validate_product_id


class PersistenceError(Exception):
    """Base error for durable operations storage."""


class OperationNotFoundError(PersistenceError):
    """Raised when a task or approval cannot be found."""


class InvalidOperationTransitionError(PersistenceError):
    """Raised when an operation has already changed state."""


class ProductOperationsStore:
    """Persist tasks, approvals, and immutable event history for one product."""

    def __init__(self, root_dir: str | Path, product_id: str):
        self.product_id = validate_product_id(product_id)
        root = Path(root_dir).expanduser().resolve()
        workspace = root / "workspaces" / self.product_id

        if workspace.is_symlink() or not workspace.is_dir():
            raise PersistenceError(
                f"Verified workspace does not exist for {self.product_id}."
            )

        if workspace.resolve().parent != (root / "workspaces").resolve():
            raise PersistenceError("Workspace path escaped its parent directory.")

        self.database_path = workspace / "product.sqlite3"
        if self.database_path.is_symlink() or not self.database_path.is_file():
            raise PersistenceError("Product database is missing or unsafe.")

        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS agency_tasks (
                    task_id TEXT PRIMARY KEY,
                    product_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_agency_tasks_status
                ON agency_tasks(status)
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS approval_requests (
                    approval_id TEXT PRIMARY KEY,
                    product_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_approval_requests_status
                ON approval_requests(status)
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS operation_events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    product_id TEXT NOT NULL,
                    operation_type TEXT NOT NULL,
                    operation_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    previous_status TEXT,
                    new_status TEXT NOT NULL,
                    actor_id TEXT NOT NULL,
                    occurred_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_operation_events_operation
                ON operation_events(operation_type, operation_id, event_id)
                """
            )
            connection.execute(
                """
                CREATE TRIGGER IF NOT EXISTS prevent_operation_event_update
                BEFORE UPDATE ON operation_events
                BEGIN
                    SELECT RAISE(ABORT, 'Operation events are append-only.');
                END
                """
            )
            connection.execute(
                """
                CREATE TRIGGER IF NOT EXISTS prevent_operation_event_delete
                BEFORE DELETE ON operation_events
                BEGIN
                    SELECT RAISE(ABORT, 'Operation events are append-only.');
                END
                """
            )

    @staticmethod
    def _serialize(value: dict[str, Any]) -> str:
        return json.dumps(value, ensure_ascii=False, allow_nan=False)

    def _append_event(
        self,
        connection: sqlite3.Connection,
        *,
        operation_type: str,
        operation_id: str,
        event_type: str,
        previous_status: str | None,
        new_status: str,
        actor_id: str,
        occurred_at: str,
    ) -> None:
        connection.execute(
            """
            INSERT INTO operation_events (
                product_id, operation_type, operation_id, event_type,
                previous_status, new_status, actor_id, occurred_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                self.product_id,
                operation_type,
                operation_id,
                event_type,
                previous_status,
                new_status,
                actor_id,
                occurred_at,
            ),
        )

    def create_task(self, task: dict[str, Any]) -> None:
        if task.get("product_id") != self.product_id:
            raise PersistenceError("Task product ownership mismatch.")

        created_at = task["created_at"]
        updated_at = task["updated_at"]
        created = (
            created_at.isoformat()
            if isinstance(created_at, datetime)
            else str(created_at)
        )
        updated = (
            updated_at.isoformat()
            if isinstance(updated_at, datetime)
            else str(updated_at)
        )

        with self._connect() as connection:
            try:
                connection.execute(
                    """
                    INSERT INTO agency_tasks (
                        task_id, product_id, status, payload,
                        created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        task["task_id"],
                        self.product_id,
                        task["status"],
                        self._serialize(task),
                        created,
                        updated,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise PersistenceError("Task already exists.") from exc

            self._append_event(
                connection,
                operation_type="task",
                operation_id=task["task_id"],
                event_type="task_created",
                previous_status=None,
                new_status=task["status"],
                actor_id=task["created_by"],
                occurred_at=created,
            )

    def get_tasks(self) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT payload FROM agency_tasks
                WHERE product_id = ?
                ORDER BY created_at, task_id
                """,
                (self.product_id,),
            ).fetchall()
        return [json.loads(row["payload"]) for row in rows]

    def transition_task(
        self,
        task: dict[str, Any],
        *,
        expected_status: str,
        event_type: str,
        actor_id: str,
    ) -> None:
        if task.get("product_id") != self.product_id:
            raise PersistenceError("Task product ownership mismatch.")

        updated_at = task["updated_at"]
        updated = (
            updated_at.isoformat()
            if isinstance(updated_at, datetime)
            else str(updated_at)
        )

        with self._connect() as connection:
            cursor = connection.execute(
                """
                UPDATE agency_tasks
                SET status = ?, payload = ?, updated_at = ?
                WHERE task_id = ? AND product_id = ? AND status = ?
                """,
                (
                    task["status"],
                    self._serialize(task),
                    updated,
                    task["task_id"],
                    self.product_id,
                    expected_status,
                ),
            )
            if cursor.rowcount != 1:
                raise InvalidOperationTransitionError(
                    "Task was missing or its status changed; reload before retrying."
                )

            self._append_event(
                connection,
                operation_type="task",
                operation_id=task["task_id"],
                event_type=event_type,
                previous_status=expected_status,
                new_status=task["status"],
                actor_id=actor_id,
                occurred_at=updated,
            )

    def create_approval(self, approval: dict[str, Any]) -> None:
        if approval.get("product_id") != self.product_id:
            raise PersistenceError("Approval product ownership mismatch.")

        created_at = approval["created_at"]
        created = (
            created_at.isoformat()
            if isinstance(created_at, datetime)
            else str(created_at)
        )

        with self._connect() as connection:
            try:
                connection.execute(
                    """
                    INSERT INTO approval_requests (
                        approval_id, product_id, status, payload,
                        created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        approval["approval_id"],
                        self.product_id,
                        approval["status"],
                        self._serialize(approval),
                        created,
                        created,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise PersistenceError("Approval request already exists.") from exc

            self._append_event(
                connection,
                operation_type="approval",
                operation_id=approval["approval_id"],
                event_type="approval_requested",
                previous_status=None,
                new_status=approval["status"],
                actor_id=approval["requester_id"],
                occurred_at=created,
            )

    def get_approvals(self) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT payload FROM approval_requests
                WHERE product_id = ?
                ORDER BY created_at, approval_id
                """,
                (self.product_id,),
            ).fetchall()
        return [json.loads(row["payload"]) for row in rows]

    def transition_approval(
        self,
        approval: dict[str, Any],
        *,
        expected_status: str,
        event_type: str,
        actor_id: str,
    ) -> None:
        if approval.get("product_id") != self.product_id:
            raise PersistenceError("Approval product ownership mismatch.")

        updated_at = approval.get("reviewed_at") or datetime.now().astimezone()
        updated = (
            updated_at.isoformat()
            if isinstance(updated_at, datetime)
            else str(updated_at)
        )

        with self._connect() as connection:
            cursor = connection.execute(
                """
                UPDATE approval_requests
                SET status = ?, payload = ?, updated_at = ?
                WHERE approval_id = ? AND product_id = ? AND status = ?
                """,
                (
                    approval["status"],
                    self._serialize(approval),
                    updated,
                    approval["approval_id"],
                    self.product_id,
                    expected_status,
                ),
            )
            if cursor.rowcount != 1:
                raise InvalidOperationTransitionError(
                    "Approval was missing or its status changed; reload before retrying."
                )

            self._append_event(
                connection,
                operation_type="approval",
                operation_id=approval["approval_id"],
                event_type=event_type,
                previous_status=expected_status,
                new_status=approval["status"],
                actor_id=actor_id,
                occurred_at=updated,
            )

    def get_events(
        self,
        operation_type: str | None = None,
        operation_id: str | None = None,
    ) -> list[dict[str, Any]]:
        query = """
            SELECT event_id, product_id, operation_type, operation_id,
                   event_type, previous_status, new_status, actor_id,
                   occurred_at
            FROM operation_events
            WHERE product_id = ?
        """
        parameters: list[Any] = [self.product_id]

        if operation_type is not None:
            query += " AND operation_type = ?"
            parameters.append(operation_type)

        if operation_id is not None:
            query += " AND operation_id = ?"
            parameters.append(operation_id)

        query += " ORDER BY event_id"

        with self._connect() as connection:
            rows = connection.execute(query, parameters).fetchall()

        return [dict(row) for row in rows]

    def status_counts(self) -> dict[str, int]:
        counts = {
            "queued": 0,
            "claimed": 0,
            "completed": 0,
            "blocked": 0,
            "total": 0,
        }
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT status, COUNT(*) AS amount
                FROM agency_tasks
                WHERE product_id = ?
                GROUP BY status
                """,
                (self.product_id,),
            ).fetchall()

        for row in rows:
            status = row["status"]
            amount = int(row["amount"])
            if status in counts and status != "total":
                counts[status] = amount
            counts["total"] += amount

        return counts
