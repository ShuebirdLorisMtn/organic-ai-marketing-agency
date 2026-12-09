
"""Agency-wide controlled development workflow.

Generates proposals, records exact diffs, requires registered human approval,
and permits one publication attempt per approved proposal.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from .development_worker import DevelopmentTask
from .development_worker_ai import GeneratedChangeSet
from .development_proposal import DevelopmentProposalPreparer
from .github_development_publisher import GitHubDevelopmentPublisher
from .leadership import AgentDirectory, Principal
from .models import AccessAuditEvent
from .storage import AgencyStorage


class DevelopmentControllerError(RuntimeError):
    """Raised when a development workflow operation is rejected."""


class AgencyDevelopmentWorker:
    """Coordinate agency-wide proposals, approvals, audit, and publication."""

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

            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS
                idx_development_proposals_status
                ON development_proposals(status, created_at)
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

    def submit(
        self,
        principal: Principal,
        task: DevelopmentTask,
    ) -> dict:
        """Generate and persist a proposal. Does not publish or execute code."""

        self._require_human(principal)

        if not task.target_files:
            raise DevelopmentControllerError(
                "At least one authorized target file is required."
            )

        prepared = self.preparer.prepare(
            repository_root=self.repository_root,
            workspace_parent=self.workspace_parent,
            task=task,
        )

        try:
            diff = prepared.diff
            if not diff.strip():
                raise DevelopmentControllerError(
                    "The proposed changes contain no differences."
                )

            diff_hash = hashlib.sha256(
                diff.encode("utf-8")
            ).hexdigest()

            proposal_id = str(uuid4())
            now = datetime.now(timezone.utc).isoformat()

            with self._connect() as connection:
                connection.execute(
                    """
                    INSERT INTO development_proposals (
                        proposal_id,
                        task_json,
                        change_set_json,
                        diff,
                        diff_sha256,
                        status,
                        submitted_by,
                        created_at,
                        updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        proposal_id,
                        task.model_dump_json(),
                        prepared.change_set.model_dump_json(),
                        diff,
                        diff_hash,
                        "pending",
                        principal.actor_id,
                        now,
                        now,
                    ),
                )

            self._audit(
                principal,
                "submit_development_proposal",
                "allowed",
                f"Proposal {proposal_id} created for human review.",
            )

            return {
                "proposal_id": proposal_id,
                "task_id": task.task_id,
                "summary": prepared.change_set.summary,
                "diff": diff,
                "diff_sha256": diff_hash,
                "status": "pending",
            }

        finally:
            prepared.cleanup()

    def list_pending(self, principal: Principal) -> list[dict]:
        """List pending agency-wide proposals for the human operator."""

        self._require_human(principal)

        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT proposal_id, task_json, diff, diff_sha256,
                       status, submitted_by, created_at
                FROM development_proposals
                WHERE status = 'pending'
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
                "submitted_by": row["submitted_by"],
                "created_at": row["created_at"],
            }
            for row in rows
        ]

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

        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")

            row = connection.execute(
                """
                SELECT diff, diff_sha256, status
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

            if row["status"] != "pending":
                raise DevelopmentControllerError(
                    "Only pending proposals can be reviewed."
                )

            connection.execute(
                """
                UPDATE development_proposals
                SET status = ?,
                    reviewed_by = ?,
                    reviewed_at = ?,
                    updated_at = ?
                WHERE proposal_id = ? AND status = 'pending'
                """,
                (
                    new_status,
                    principal.actor_id,
                    now,
                    now,
                    proposal_id,
                ),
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
                       diff_sha256, status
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

        self._audit(
            principal,
            "publish_development_pr",
            "allowed",
            f"One-time publication started for proposal {proposal_id}.",
        )

        try:
            result = self.publisher.publish(task, change_set)
        except Exception:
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
