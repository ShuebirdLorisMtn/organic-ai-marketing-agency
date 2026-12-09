"""Agency-wide controlled development workflow.

Supports natural-language task intake, persistent task history and progress
tracking, isolated workspace execution with automated testing & repair,
registered human approval on exact persisted diffs, and one-time GitHub
feature-branch PR publication.
"""

from __future__ import annotations

import hashlib
import inspect
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from .development_proposal import DevelopmentProposalPreparer
from .development_worker import DevelopmentTask
from .development_worker_ai import GeneratedChangeSet
from .github_development_publisher import GitHubDevelopmentPublisher
from .leadership import AgentDirectory, Principal
from .models import AccessAuditEvent
from .storage import AgencyStorage


class DevelopmentControllerError(RuntimeError):
    """Raised when a development workflow operation is rejected."""


class AgencyDevelopmentWorker:
    """Coordinate agency-wide proposals, task history, approvals, audit, and publication."""

    def __init__(
        self,
        *,
        storage: AgencyStorage,
        directory: AgentDirectory,
        repository_root: str | Path,
        workspace_parent: str | Path,
        preparer: DevelopmentProposalPreparer | None = None,
        publisher: GitHubDevelopmentPublisher | None = None,
    ) -> None:
        self.storage = storage
        self.directory = directory
        self.repository_root = Path(repository_root).resolve()
        self.workspace_parent = Path(workspace_parent).resolve()
        self.preparer = preparer or DevelopmentProposalPreparer()
        self.publisher = publisher

        if not self.repository_root.is_dir():
            raise ValueError("Repository root must be an existing directory.")

        self.workspace_parent.mkdir(parents=True, exist_ok=True)

        self.database = self.storage.agency_dir / "development_worker.sqlite3"
        self._initialize_database()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    @staticmethod
    def _ensure_column(
        connection: sqlite3.Connection,
        table: str,
        column: str,
        definition: str,
    ) -> None:
        existing = {
            row["name"]
            for row in connection.execute(f"PRAGMA table_info({table})").fetchall()
        }
        if column not in existing:
            connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    def _initialize_database(self) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS development_proposals (
                    proposal_id TEXT PRIMARY KEY,
                    task_json TEXT NOT NULL,
                    change_set_json TEXT NOT NULL,
                    diff TEXT NOT NULL,
                    diff_sha256 TEXT NOT NULL,
                    status TEXT NOT NULL,
                    submitted_by TEXT NOT NULL,
                    reviewed_by TEXT,
                    reviewed_at TEXT,
                    publication_json TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            self._ensure_column(connection, "development_proposals", "task_id", "TEXT")
            self._ensure_column(
                connection, "development_proposals", "validation_json", "TEXT DEFAULT '[]'"
            )
            self._ensure_column(
                connection, "development_proposals", "tests_passed", "INTEGER NOT NULL DEFAULT 1"
            )
            self._ensure_column(
                connection, "development_proposals", "repair_attempts", "INTEGER NOT NULL DEFAULT 0"
            )

            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS
                idx_development_proposals_status
                ON development_proposals(status, created_at)
                """
            )

            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS development_tasks (
                    task_id TEXT PRIMARY KEY,
                    request_text TEXT NOT NULL,
                    status TEXT NOT NULL,
                    current_phase TEXT NOT NULL,
                    target_files_json TEXT NOT NULL DEFAULT '[]',
                    planned_operations_json TEXT NOT NULL DEFAULT '{}',
                    discovery_reasoning TEXT NOT NULL DEFAULT '',
                    repair_attempts INTEGER NOT NULL DEFAULT 0,
                    tests_passed INTEGER NOT NULL DEFAULT 1,
                    proposal_id TEXT,
                    error_message TEXT NOT NULL DEFAULT '',
                    submitted_by TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_development_tasks_status
                ON development_tasks(status, updated_at)
                """
            )

            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS development_task_events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id TEXT NOT NULL,
                    phase TEXT NOT NULL,
                    status TEXT NOT NULL,
                    message TEXT NOT NULL,
                    details_json TEXT NOT NULL DEFAULT '{}',
                    actor_id TEXT NOT NULL,
                    occurred_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_development_task_events_task
                ON development_task_events(task_id, event_id)
                """
            )
            connection.execute(
                """
                CREATE TRIGGER IF NOT EXISTS prevent_dev_task_event_update
                BEFORE UPDATE ON development_task_events
                BEGIN
                    SELECT RAISE(ABORT, 'Development task events are append-only.');
                END
                """
            )
            connection.execute(
                """
                CREATE TRIGGER IF NOT EXISTS prevent_dev_task_event_delete
                BEFORE DELETE ON development_task_events
                BEGIN
                    SELECT RAISE(ABORT, 'Development task events are append-only.');
                END
                """
            )

    def _require_human(self, principal: Principal) -> None:
        if principal.role != "human_operator":
            raise PermissionError("Only the human operator may perform this action.")

        if not self.directory.is_registered_leader(principal):
            raise PermissionError("Human operator identity is not registered.")

    def _audit(
        self,
        principal: Principal,
        action: str,
        outcome: str,
        reason: str,
    ) -> None:
        self.storage.save_access_audit_event(
            AccessAuditEvent(
                event_id=str(uuid4()),
                actor_id=principal.actor_id,
                actor_role=principal.role,
                action=action,
                resource_type="development_proposal",
                product_id=None,
                access_scope="human_authorized",
                reason=reason,
                outcome=outcome,
            )
        )

    def _record_task_progress(
        self,
        *,
        task_id: str,
        request_text: str,
        status: str,
        phase: str,
        message: str,
        actor_id: str,
        target_files: list[str] | None = None,
        planned_operations: dict[str, str] | None = None,
        discovery_reasoning: str | None = None,
        repair_attempts: int | None = None,
        tests_passed: bool | None = None,
        proposal_id: str | None = None,
        error_message: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as connection:
            existing = connection.execute(
                "SELECT * FROM development_tasks WHERE task_id = ?",
                (task_id,),
            ).fetchone()

            if existing is None:
                connection.execute(
                    """
                    INSERT INTO development_tasks (
                        task_id, request_text, status, current_phase,
                        target_files_json, planned_operations_json,
                        discovery_reasoning, repair_attempts, tests_passed,
                        proposal_id, error_message, submitted_by,
                        created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        task_id,
                        request_text,
                        status,
                        phase,
                        json.dumps(target_files or []),
                        json.dumps(planned_operations or {}),
                        discovery_reasoning or "",
                        repair_attempts or 0,
                        1 if (tests_passed is None or tests_passed) else 0,
                        proposal_id,
                        error_message or "",
                        actor_id,
                        now,
                        now,
                    ),
                )
            else:
                connection.execute(
                    """
                    UPDATE development_tasks
                    SET status = ?,
                        current_phase = ?,
                        target_files_json = ?,
                        planned_operations_json = ?,
                        discovery_reasoning = ?,
                        repair_attempts = ?,
                        tests_passed = ?,
                        proposal_id = ?,
                        error_message = ?,
                        updated_at = ?
                    WHERE task_id = ?
                    """,
                    (
                        status,
                        phase,
                        json.dumps(target_files)
                        if target_files is not None
                        else existing["target_files_json"],
                        json.dumps(planned_operations)
                        if planned_operations is not None
                        else existing["planned_operations_json"],
                        discovery_reasoning
                        if discovery_reasoning is not None
                        else existing["discovery_reasoning"],
                        repair_attempts
                        if repair_attempts is not None
                        else existing["repair_attempts"],
                        (1 if tests_passed else 0)
                        if tests_passed is not None
                        else existing["tests_passed"],
                        proposal_id
                        if proposal_id is not None
                        else existing["proposal_id"],
                        error_message
                        if error_message is not None
                        else existing["error_message"],
                        now,
                        task_id,
                    ),
                )

            connection.execute(
                """
                INSERT INTO development_task_events (
                    task_id, phase, status, message, details_json, actor_id, occurred_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    task_id,
                    phase,
                    status,
                    message,
                    json.dumps(details or {}, ensure_ascii=False),
                    actor_id,
                    now,
                ),
            )

    def submit_instruction(
        self,
        principal: Principal,
        request: str,
        *,
        task_id: str | None = None,
        target_files: list[str] | None = None,
        risk_level: Literal["low", "moderate", "high"] = "moderate",
        run_tests: bool = True,
        max_repair_attempts: int = 2,
    ) -> dict:
        """Accept a natural-language task, identify files, validate, and create a PR proposal."""

        self._require_human(principal)

        task = DevelopmentTask.from_instruction(
            request=request,
            task_id=task_id,
            target_files=target_files,
            risk_level=risk_level,
            run_tests=run_tests,
            max_repair_attempts=max_repair_attempts,
        )
        return self.submit(principal, task)

    def submit(
        self,
        principal: Principal,
        task: DevelopmentTask,
    ) -> dict:
        """Prepare, test/repair, and persist a development proposal for human review."""

        self._require_human(principal)

        if not task.target_files and not task.auto_identify_files:
            raise DevelopmentControllerError(
                "At least one authorized target file is required."
            )

        self._record_task_progress(
            task_id=task.task_id,
            request_text=task.request,
            status="in_progress",
            phase="intake",
            message="Development task accepted.",
            actor_id=principal.actor_id,
            target_files=task.target_files,
            planned_operations=task.planned_operations,
        )

        def on_progress(phase: str, message: str, details: dict[str, Any] | None) -> None:
            self._record_task_progress(
                task_id=task.task_id,
                request_text=task.request,
                status="in_progress",
                phase=phase,
                message=message,
                actor_id=principal.actor_id,
                details=details,
            )

        prepare_sig = inspect.signature(self.preparer.prepare)
        try:
            if "progress_callback" in prepare_sig.parameters:
                prepared = self.preparer.prepare(
                    repository_root=self.repository_root,
                    workspace_parent=self.workspace_parent,
                    task=task,
                    progress_callback=on_progress,
                )
            else:
                prepared = self.preparer.prepare(
                    repository_root=self.repository_root,
                    workspace_parent=self.workspace_parent,
                    task=task,
                )
        except Exception as exc:
            self._record_task_progress(
                task_id=task.task_id,
                request_text=task.request,
                status="failed",
                phase="preparation_failed",
                message=str(exc),
                actor_id=principal.actor_id,
                error_message=str(exc),
            )
            raise

        try:
            diff = prepared.diff
            if not diff.strip():
                raise DevelopmentControllerError(
                    "The proposed changes contain no differences."
                )

            resolved_task = getattr(prepared, "resolved_task", None) or task
            discovery_plan = getattr(prepared, "discovery_plan", None)
            verification = getattr(prepared, "verification", None)
            tests_executed = bool(getattr(prepared, "tests_executed", False))
            tests_passed = bool(getattr(prepared, "tests_passed", True))
            repair_attempts = int(getattr(prepared, "repair_attempts_used", 0))
            test_results = list(getattr(prepared, "test_results", []))

            diff_hash = hashlib.sha256(
                diff.encode("utf-8")
            ).hexdigest()

            proposal_id = str(uuid4())
            now = datetime.now(timezone.utc).isoformat()
            proposal_status = "pending" if tests_passed else "validation_failed"

            with self._connect() as connection:
                connection.execute(
                    """
                    INSERT INTO development_proposals (
                        proposal_id,
                        task_id,
                        task_json,
                        change_set_json,
                        diff,
                        diff_sha256,
                        status,
                        validation_json,
                        tests_passed,
                        repair_attempts,
                        submitted_by,
                        created_at,
                        updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        proposal_id,
                        resolved_task.task_id,
                        resolved_task.model_dump_json(),
                        prepared.change_set.model_dump_json(),
                        diff,
                        diff_hash,
                        proposal_status,
                        json.dumps(test_results, ensure_ascii=False),
                        1 if tests_passed else 0,
                        repair_attempts,
                        principal.actor_id,
                        now,
                        now,
                    ),
                )

            self._record_task_progress(
                task_id=resolved_task.task_id,
                request_text=resolved_task.request,
                status="awaiting_review" if tests_passed else "validation_failed",
                phase="proposal_ready" if tests_passed else "validation_failed",
                message=(
                    f"Proposal {proposal_id} persisted for human review."
                    if tests_passed
                    else f"Proposal {proposal_id} persisted with failing validation."
                ),
                actor_id=principal.actor_id,
                target_files=resolved_task.target_files,
                planned_operations=resolved_task.planned_operations,
                discovery_reasoning=(
                    discovery_plan.reasoning if discovery_plan is not None else ""
                ),
                repair_attempts=repair_attempts,
                tests_passed=tests_passed,
                proposal_id=proposal_id,
            )

            self._audit(
                principal,
                "submit_development_proposal",
                "allowed",
                f"Proposal {proposal_id} created for human review.",
            )

            return {
                "proposal_id": proposal_id,
                "task_id": resolved_task.task_id,
                "summary": prepared.change_set.summary,
                "diff": diff,
                "diff_sha256": diff_hash,
                "status": proposal_status,
                "target_files": resolved_task.target_files,
                "tests_executed": tests_executed,
                "tests_passed": tests_passed,
                "repair_attempts": repair_attempts,
                "validation_summary": (
                    verification.summary if verification is not None else ""
                ),
            }

        except Exception as exc:
            self._record_task_progress(
                task_id=task.task_id,
                request_text=task.request,
                status="failed",
                phase="submission_failed",
                message=str(exc),
                actor_id=principal.actor_id,
                error_message=str(exc),
            )
            raise
        finally:
            prepared.cleanup()

    def list_pending(self, principal: Principal) -> list[dict]:
        """List pending agency-wide proposals for the human operator."""

        self._require_human(principal)

        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT proposal_id, task_json, diff, diff_sha256,
                       status, validation_json, tests_passed,
                       repair_attempts, submitted_by, created_at
                FROM development_proposals
                WHERE status IN ('pending', 'validation_failed')
                ORDER BY created_at
                """
            ).fetchall()

        return [
            {
                "proposal_id": row["proposal_id"],
                "task": json.loads(row["task_json"]),
                "diff": row["diff"],
                "diff_sha256": row["diff_sha256"],
                "status": row["status"],
                "validation": json.loads(row["validation_json"] or "[]"),
                "tests_passed": bool(row["tests_passed"]),
                "repair_attempts": row["repair_attempts"],
                "submitted_by": row["submitted_by"],
                "created_at": row["created_at"],
            }
            for row in rows
        ]

    def list_tasks(
        self,
        principal: Principal,
        *,
        status: str | None = None,
    ) -> list[dict]:
        """List persistent development tasks and their current progress."""

        self._require_human(principal)

        with self._connect() as connection:
            if status is None:
                rows = connection.execute(
                    """
                    SELECT * FROM development_tasks
                    ORDER BY updated_at DESC, created_at DESC
                    """
                ).fetchall()
            else:
                rows = connection.execute(
                    """
                    SELECT * FROM development_tasks
                    WHERE status = ?
                    ORDER BY updated_at DESC, created_at DESC
                    """,
                    (status,),
                ).fetchall()

        return [
            {
                "task_id": row["task_id"],
                "request": row["request_text"],
                "status": row["status"],
                "current_phase": row["current_phase"],
                "target_files": json.loads(row["target_files_json"] or "[]"),
                "planned_operations": json.loads(row["planned_operations_json"] or "{}"),
                "discovery_reasoning": row["discovery_reasoning"],
                "repair_attempts": row["repair_attempts"],
                "tests_passed": bool(row["tests_passed"]),
                "proposal_id": row["proposal_id"],
                "error_message": row["error_message"],
                "submitted_by": row["submitted_by"],
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            }
            for row in rows
        ]

    def get_task_history(
        self,
        principal: Principal,
        task_id: str,
    ) -> dict:
        """Retrieve a development task and its complete append-only progress log."""

        self._require_human(principal)

        with self._connect() as connection:
            task_row = connection.execute(
                "SELECT * FROM development_tasks WHERE task_id = ?",
                (task_id,),
            ).fetchone()
            if task_row is None:
                raise DevelopmentControllerError("Development task not found.")

            event_rows = connection.execute(
                """
                SELECT event_id, phase, status, message, details_json, actor_id, occurred_at
                FROM development_task_events
                WHERE task_id = ?
                ORDER BY event_id
                """,
                (task_id,),
            ).fetchall()

        return {
            "task_id": task_row["task_id"],
            "request": task_row["request_text"],
            "status": task_row["status"],
            "current_phase": task_row["current_phase"],
            "target_files": json.loads(task_row["target_files_json"] or "[]"),
            "planned_operations": json.loads(task_row["planned_operations_json"] or "{}"),
            "discovery_reasoning": task_row["discovery_reasoning"],
            "repair_attempts": task_row["repair_attempts"],
            "tests_passed": bool(task_row["tests_passed"]),
            "proposal_id": task_row["proposal_id"],
            "error_message": task_row["error_message"],
            "submitted_by": task_row["submitted_by"],
            "created_at": task_row["created_at"],
            "updated_at": task_row["updated_at"],
            "events": [
                {
                    "event_id": ev["event_id"],
                    "phase": ev["phase"],
                    "status": ev["status"],
                    "message": ev["message"],
                    "details": json.loads(ev["details_json"] or "{}"),
                    "actor_id": ev["actor_id"],
                    "occurred_at": ev["occurred_at"],
                }
                for ev in event_rows
            ],
        }

    def review(
        self,
        principal: Principal,
        proposal_id: str,
        *,
        expected_diff_sha256: str,
        approved: bool,
    ) -> dict:
        """Approve or reject only the exact persisted proposal diff."""

        self._require_human(principal)

        if not isinstance(approved, bool):
            raise ValueError("An explicit approval decision is required.")

        now = datetime.now(timezone.utc).isoformat()
        new_status = "approved" if approved else "rejected"
        task_id: str | None = None
        task_request = ""

        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")

            row = connection.execute(
                """
                SELECT task_id, task_json, diff, diff_sha256, status, tests_passed
                FROM development_proposals
                WHERE proposal_id = ?
                """,
                (proposal_id,),
            ).fetchone()

            if row is None:
                raise DevelopmentControllerError("Proposal not found.")

            actual_hash = hashlib.sha256(
                row["diff"].encode("utf-8")
            ).hexdigest()

            if (
                actual_hash != row["diff_sha256"]
                or actual_hash != expected_diff_sha256
            ):
                raise DevelopmentControllerError(
                    "The proposal diff changed. Approval was refused."
                )

            if row["status"] not in {"pending", "validation_failed"}:
                raise DevelopmentControllerError(
                    "Only pending proposals can be reviewed."
                )

            if approved and not bool(row["tests_passed"]):
                raise DevelopmentControllerError(
                    "A proposal with failing validation tests cannot be approved."
                )

            task_data = json.loads(row["task_json"])
            task_id = row["task_id"] or task_data.get("task_id")
            task_request = task_data.get("request", "")

            connection.execute(
                """
                UPDATE development_proposals
                SET status = ?,
                    reviewed_by = ?,
                    reviewed_at = ?,
                    updated_at = ?
                WHERE proposal_id = ? AND status IN ('pending', 'validation_failed')
                """,
                (
                    new_status,
                    principal.actor_id,
                    now,
                    now,
                    proposal_id,
                ),
            )

        if task_id:
            self._record_task_progress(
                task_id=task_id,
                request_text=task_request,
                status=new_status,
                phase="human_review",
                message=f"Proposal {proposal_id} was {new_status} by {principal.actor_id}.",
                actor_id=principal.actor_id,
                proposal_id=proposal_id,
            )

        self._audit(
            principal,
            "review_development_proposal",
            "allowed",
            f"Proposal {proposal_id} was {new_status}.",
        )

        return {
            "proposal_id": proposal_id,
            "status": new_status,
            "reviewed_by": principal.actor_id,
        }

    def publish(
        self,
        principal: Principal,
        proposal_id: str,
    ) -> dict:
        """Publish an approved proposal once, as a GitHub feature PR."""

        self._require_human(principal)

        if self.publisher is None:
            raise DevelopmentControllerError(
                "GitHub publisher is not configured."
            )

        now = datetime.now(timezone.utc).isoformat()

        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")

            row = connection.execute(
                """
                SELECT task_json, change_set_json, diff,
                       diff_sha256, status, validation_json, tests_passed
                FROM development_proposals
                WHERE proposal_id = ?
                """,
                (proposal_id,),
            ).fetchone()

            if row is None:
                raise DevelopmentControllerError("Proposal not found.")

            if row["status"] != "approved":
                raise DevelopmentControllerError(
                    "Only an approved proposal can be published."
                )

            if not bool(row["tests_passed"]):
                raise DevelopmentControllerError(
                    "Proposals with failing validation tests cannot be published."
                )

            actual_hash = hashlib.sha256(
                row["diff"].encode("utf-8")
            ).hexdigest()

            if actual_hash != row["diff_sha256"]:
                raise DevelopmentControllerError(
                    "Proposal integrity check failed."
                )

            updated = connection.execute(
                """
                UPDATE development_proposals
                SET status = 'publishing', updated_at = ?
                WHERE proposal_id = ? AND status = 'approved'
                """,
                (now, proposal_id),
            )

            if updated.rowcount != 1:
                raise DevelopmentControllerError(
                    "Proposal publication was already claimed."
                )

            task = DevelopmentTask.model_validate_json(row["task_json"])
            change_set = GeneratedChangeSet.model_validate_json(
                row["change_set_json"]
            )
            validation_records = json.loads(row["validation_json"] or "[]")

        self._record_task_progress(
            task_id=task.task_id,
            request_text=task.request,
            status="publishing",
            phase="publishing",
            message=f"Publishing proposal {proposal_id} to GitHub feature branch.",
            actor_id=principal.actor_id,
            proposal_id=proposal_id,
        )

        self._audit(
            principal,
            "publish_development_pr",
            "allowed",
            f"One-time publication started for proposal {proposal_id}.",
        )

        test_summary_lines = [
            f"- `{' '.join(item['command'])}` -> "
            f"{'PASSED' if item.get('passed') else 'FAILED'}"
            for item in validation_records
        ]
        test_summary = "\n".join(test_summary_lines) if test_summary_lines else None

        publish_sig = inspect.signature(self.publisher.publish)
        try:
            if "test_summary" in publish_sig.parameters:
                result = self.publisher.publish(
                    task,
                    change_set,
                    test_summary=test_summary,
                )
            else:
                result = self.publisher.publish(task, change_set)
        except Exception as exc:
            # Never automatically retry: GitHub may have created the branch
            # or PR even if the client did not receive its response.
            with self._connect() as connection:
                connection.execute(
                    """
                    UPDATE development_proposals
                    SET status = 'publication_uncertain',
                        updated_at = ?
                    WHERE proposal_id = ? AND status = 'publishing'
                    """,
                    (
                        datetime.now(timezone.utc).isoformat(),
                        proposal_id,
                    ),
                )
            self._record_task_progress(
                task_id=task.task_id,
                request_text=task.request,
                status="publication_uncertain",
                phase="publication_uncertain",
                message=f"GitHub publication status uncertain: {exc}",
                actor_id=principal.actor_id,
                proposal_id=proposal_id,
                error_message=str(exc),
            )
            raise

        with self._connect() as connection:
            connection.execute(
                """
                UPDATE development_proposals
                SET status = 'published',
                    publication_json = ?,
                    updated_at = ?
                WHERE proposal_id = ? AND status = 'publishing'
                """,
                (
                    json.dumps(result, ensure_ascii=False),
                    datetime.now(timezone.utc).isoformat(),
                    proposal_id,
                ),
            )

        self._record_task_progress(
            task_id=task.task_id,
            request_text=task.request,
            status="published",
            phase="published",
            message=f"GitHub PR #{result.get('pull_request_number')} created (awaiting merge approval).",
            actor_id=principal.actor_id,
            proposal_id=proposal_id,
            details=result,
        )

        self._audit(
            principal,
            "publish_development_pr",
            "allowed",
            f"GitHub PR created for proposal {proposal_id}.",
        )

        return {
            "proposal_id": proposal_id,
            "status": "published",
            **result,
        }
