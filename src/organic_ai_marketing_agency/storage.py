
"""Isolated product storage, permanent performance history, and agency audit storage."""

import json
import re
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .models import (
    AccessAuditEvent,
    AgencyKnowledgeEntry,
    PerformanceRecord,
    ProductProject,
    ProductWorkspace,
)


class StorageError(Exception):
    """Base exception for agency storage errors."""


class WorkspaceAlreadyExistsError(StorageError):
    """Raised when a product workspace already exists."""


class WorkspaceNotFoundError(StorageError):
    """Raised when a requested product workspace does not exist."""


class RecordAlreadyExistsError(StorageError):
    """Raised when an append-only record already exists."""


class AgencyStorage:
    """
    Manage independent product workspaces.

    Each product receives its own directory and SQLite database.
    Agency knowledge and access audit records are stored separately.
    Performance history is append-only.
    """

    PRODUCT_ID_PATTERN = r"[a-z0-9](?:[a-z0-9_-]{0,62}[a-z0-9])?"

    def __init__(self, root_dir: str | Path):
        self.root_dir = Path(root_dir).expanduser().resolve()
        self.workspaces_dir = self.root_dir / "workspaces"
        self.agency_dir = self.root_dir / "agency"
        self.knowledge_db = self.agency_dir / "agency_knowledge.sqlite3"
        self.audit_db = self.agency_dir / "agency_audit.sqlite3"

        self.workspaces_dir.mkdir(parents=True, exist_ok=True)
        self.agency_dir.mkdir(parents=True, exist_ok=True)

        self._initialize_knowledge_database()
        self._initialize_audit_database()

    @classmethod
    def _validate_product_id(cls, product_id: str) -> str:
        """Reject unsafe product identifiers."""
        if not isinstance(product_id, str) or not re.fullmatch(
            cls.PRODUCT_ID_PATTERN, product_id
        ):
            raise ValueError("Invalid product ID.")
        return product_id

    def _workspace_path(self, product_id: str) -> Path:
        product_id = self._validate_product_id(product_id)
        return self.workspaces_dir / product_id

    def _product_database(self, product_id: str) -> Path:
        return self._workspace_path(product_id) / "product.sqlite3"

    @staticmethod
    def _connect(database_path: Path) -> sqlite3.Connection:
        connection = sqlite3.connect(database_path, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def _initialize_product_database(self, product_id: str) -> None:
        """Create product tables and enforce append-only performance history."""
        database_path = self._product_database(product_id)

        with self._connect(database_path) as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS product_records (
                    record_type TEXT NOT NULL,
                    record_id TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (record_type, record_id)
                )
                """
            )

            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS performance_records (
                    record_id TEXT PRIMARY KEY,
                    product_id TEXT NOT NULL,
                    campaign_id TEXT NOT NULL,
                    recorded_at TEXT NOT NULL,
                    payload TEXT NOT NULL
                )
                """
            )

            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS
                idx_performance_campaign_time
                ON performance_records(campaign_id, recorded_at)
                """
            )

            connection.execute(
                """
                CREATE TRIGGER IF NOT EXISTS
                prevent_performance_update
                BEFORE UPDATE ON performance_records
                BEGIN
                    SELECT RAISE(
                        ABORT,
                        'Performance history cannot be updated.'
                    );
                END
                """
            )

            connection.execute(
                """
                CREATE TRIGGER IF NOT EXISTS
                prevent_performance_delete
                BEFORE DELETE ON performance_records
                BEGIN
                    SELECT RAISE(
                        ABORT,
                        'Performance history cannot be deleted.'
                    );
                END
                """
            )

    def _initialize_knowledge_database(self) -> None:
        """Create the separate agency-wide knowledge database."""
        with self._connect(self.knowledge_db) as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS agency_knowledge (
                    entry_id TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )

    def _initialize_audit_database(self) -> None:
        """Create a separate append-only agency access audit database."""
        with self._connect(self.audit_db) as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS access_audit (
                    event_id TEXT PRIMARY KEY,
                    product_id TEXT,
                    actor_id TEXT NOT NULL,
                    actor_role TEXT NOT NULL,
                    action TEXT NOT NULL,
                    resource_type TEXT NOT NULL,
                    access_scope TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    occurred_at TEXT NOT NULL,
                    payload TEXT NOT NULL
                )
                """
            )

            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_audit_product_time
                ON access_audit(product_id, occurred_at)
                """
            )

            connection.execute(
                """
                CREATE TRIGGER IF NOT EXISTS prevent_audit_update
                BEFORE UPDATE ON access_audit
                BEGIN
                    SELECT RAISE(
                        ABORT,
                        'Audit history cannot be updated.'
                    );
                END
                """
            )

            connection.execute(
                """
                CREATE TRIGGER IF NOT EXISTS prevent_audit_delete
                BEFORE DELETE ON access_audit
                BEGIN
                    SELECT RAISE(
                        ABORT,
                        'Audit history cannot be deleted.'
                    );
                END
                """
            )

    def create_workspace(self, project: ProductProject) -> ProductWorkspace:
        """Create a new independent workspace without overwriting existing data."""
        workspace_path = self._workspace_path(project.product_id)

        try:
            workspace_path.mkdir(parents=False, exist_ok=False)
        except FileExistsError as exc:
            raise WorkspaceAlreadyExistsError(
                f"Workspace already exists for {project.product_id}."
            ) from exc

        try:
            project_file = workspace_path / "product.json"

            with project_file.open("x", encoding="utf-8") as file:
                json.dump(
                    project.model_dump(mode="json"),
                    file,
                    indent=2,
                    ensure_ascii=False,
                    allow_nan=False,
                )

            self._initialize_product_database(project.product_id)

        except Exception:
            if workspace_path.exists():
                shutil.rmtree(workspace_path)
            raise

        return ProductWorkspace(
            product_id=project.product_id,
            workspace_path=workspace_path,
        )

    def get_workspace(self, product_id: str) -> ProductWorkspace:
        """Return only the requested product's verified workspace."""
        workspace_path = self._workspace_path(product_id)

        if workspace_path.is_symlink():
            raise StorageError("Symbolic-link workspaces are not permitted.")

        if not workspace_path.is_dir():
            raise WorkspaceNotFoundError(
                f"No workspace exists for {product_id}."
            )

        if workspace_path.resolve().parent != self.workspaces_dir.resolve():
            raise StorageError("Workspace path escaped the workspace directory.")

        self._initialize_product_database(product_id)

        return ProductWorkspace(
            product_id=product_id,
            workspace_path=workspace_path,
        )

    def load_product(self, product_id: str) -> ProductProject:
        """Load product information and verify its stored ownership."""
        workspace = self.get_workspace(product_id)
        project_file = workspace.workspace_path / "product.json"

        if project_file.is_symlink() or not project_file.is_file():
            raise WorkspaceNotFoundError(
                f"Product information is missing or unsafe for {product_id}."
            )

        with project_file.open("r", encoding="utf-8") as file:
            data = json.load(file)

        project = ProductProject.model_validate(data)

        if project.product_id != product_id:
            raise StorageError(
                "Product identity does not match the requested workspace."
            )

        return project

    def save_product(self, project: ProductProject) -> None:
        """Save changes only to the matching product workspace."""
        workspace = self.get_workspace(project.product_id)
        project_file = workspace.workspace_path / "product.json"
        temporary_file = workspace.workspace_path / "product.json.tmp"

        if project_file.is_symlink() or temporary_file.is_symlink():
            raise StorageError("Symbolic-link product files are not permitted.")

        if not project_file.is_file():
            raise WorkspaceNotFoundError(
                f"Product information is missing for {project.product_id}."
            )

        existing = self.load_product(project.product_id)

        if existing.product_id != project.product_id:
            raise StorageError("Product ownership verification failed.")

        project_data = project.model_dump(mode="json")
        project_data["updated_at"] = datetime.now(
            timezone.utc
        ).isoformat()

        with temporary_file.open("x", encoding="utf-8") as file:
            json.dump(
                project_data,
                file,
                indent=2,
                ensure_ascii=False,
                allow_nan=False,
            )

        temporary_file.replace(project_file)

    def save_product_record(
        self,
        product_id: str,
        record_type: str,
        record_id: str,
        payload: dict[str, Any],
    ) -> None:
        """Save a replaceable current-state record in its owner's database."""
        self.get_workspace(product_id)

        if (
            not isinstance(record_type, str)
            or not record_type.strip()
            or not isinstance(record_id, str)
            or not record_id.strip()
        ):
            raise ValueError("Record type and record ID are required.")

        if not isinstance(payload, dict):
            raise ValueError("Record payload must be a dictionary.")

        serialized = json.dumps(
            payload,
            ensure_ascii=False,
            allow_nan=False,
        )
        now = datetime.now(timezone.utc).isoformat()

        database_path = self._product_database(product_id)

        with self._connect(database_path) as connection:
            connection.execute(
                """
                INSERT INTO product_records (
                    record_type, record_id, payload, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(record_type, record_id)
                DO UPDATE SET
                    payload = excluded.payload,
                    updated_at = excluded.updated_at
                """,
                (record_type.strip(), record_id.strip(), serialized, now, now),
            )

    def get_product_records(
        self,
        product_id: str,
        record_type: str | None = None,
    ) -> list[dict[str, Any]]:
        """Retrieve records only from the requested product database."""
        self.get_workspace(product_id)
        database_path = self._product_database(product_id)

        with self._connect(database_path) as connection:
            if record_type is None:
                rows = connection.execute(
                    """
                    SELECT record_type, record_id, payload,
                           created_at, updated_at
                    FROM product_records
                    ORDER BY created_at
                    """
                ).fetchall()
            else:
                rows = connection.execute(
                    """
                    SELECT record_type, record_id, payload,
                           created_at, updated_at
                    FROM product_records
                    WHERE record_type = ?
                    ORDER BY created_at
                    """,
                    (record_type,),
                ).fetchall()

        return [
            {
                "record_type": row["record_type"],
                "record_id": row["record_id"],
                "payload": json.loads(row["payload"]),
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            }
            for row in rows
        ]

    def save_performance_record(
        self,
        product_id: str,
        record: PerformanceRecord,
    ) -> None:
        """Append one immutable performance snapshot to its owner's database."""
        self.get_workspace(product_id)

        if record.product_id != product_id:
            raise StorageError(
                "Performance record owner does not match the requested product."
            )

        database_path = self._product_database(product_id)

        try:
            with self._connect(database_path) as connection:
                connection.execute(
                    """
                    INSERT INTO performance_records (
                        record_id, product_id, campaign_id,
                        recorded_at, payload
                    )
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        record.record_id,
                        record.product_id,
                        record.campaign_id,
                        record.recorded_at.isoformat(),
                        record.model_dump_json(),
                    ),
                )
        except sqlite3.IntegrityError as exc:
            raise RecordAlreadyExistsError(
                f"Performance record {record.record_id} already exists "
                "or violates a database constraint."
            ) from exc

    def get_performance_records(
        self,
        product_id: str,
        campaign_id: str | None = None,
    ) -> list[PerformanceRecord]:
        """Read historical performance snapshots for one product."""
        self.get_workspace(product_id)
        database_path = self._product_database(product_id)

        with self._connect(database_path) as connection:
            if campaign_id is None:
                rows = connection.execute(
                    """
                    SELECT payload
                    FROM performance_records
                    ORDER BY recorded_at, record_id
                    """
                ).fetchall()
            else:
                rows = connection.execute(
                    """
                    SELECT payload
                    FROM performance_records
                    WHERE campaign_id = ?
                    ORDER BY recorded_at, record_id
                    """,
                    (campaign_id,),
                ).fetchall()

        records = [
            PerformanceRecord.model_validate_json(row["payload"])
            for row in rows
        ]

        if any(record.product_id != product_id for record in records):
            raise StorageError("Performance record ownership verification failed.")

        return records

    def save_access_audit_event(self, event: AccessAuditEvent) -> None:
        """Append an access or oversight event to the separate audit database."""
        serialized = event.model_dump_json()

        with self._connect(self.audit_db) as connection:
            try:
                connection.execute(
                    """
                    INSERT INTO access_audit (
                        event_id, product_id, actor_id, actor_role,
                        action, resource_type, access_scope, reason,
                        outcome, occurred_at, payload
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        event.event_id,
                        event.product_id,
                        event.actor_id,
                        event.actor_role,
                        event.action,
                        event.resource_type,
                        event.access_scope,
                        event.reason,
                        event.outcome,
                        event.occurred_at.isoformat(),
                        serialized,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise RecordAlreadyExistsError(
                    f"Audit event {event.event_id} already exists."
                ) from exc

    def list_access_audit_events(
        self,
        product_id: str | None = None,
    ) -> list[AccessAuditEvent]:
        """Read audit history, optionally filtered to one product."""
        if product_id is not None:
            self._validate_product_id(product_id)

        with self._connect(self.audit_db) as connection:
            if product_id is None:
                rows = connection.execute(
                    """
                    SELECT payload
                    FROM access_audit
                    ORDER BY occurred_at, event_id
                    """
                ).fetchall()
            else:
                rows = connection.execute(
                    """
                    SELECT payload
                    FROM access_audit
                    WHERE product_id = ?
                    ORDER BY occurred_at, event_id
                    """,
                    (product_id,),
                ).fetchall()

        return [
            AccessAuditEvent.model_validate_json(row["payload"])
            for row in rows
        ]

    def add_knowledge_entry(
        self,
        entry: AgencyKnowledgeEntry,
    ) -> None:
        """Add a generalized proposal that must begin pending human review."""
        if entry.status != "pending_review":
            raise ValueError(
                "New agency knowledge must begin as pending_review."
            )

        if entry.human_review_required is not True:
            raise ValueError("Human review is mandatory.")

        serialized = entry.model_dump_json()

        with self._connect(self.knowledge_db) as connection:
            connection.execute(
                """
                INSERT INTO agency_knowledge (
                    entry_id, payload, status, created_at
                )
                VALUES (?, ?, ?, ?)
                """,
                (
                    entry.entry_id,
                    serialized,
                    entry.status,
                    entry.created_at.isoformat(),
                ),
            )

    def review_knowledge_entry(
        self,
        entry_id: str,
        approved: bool,
        reviewer: str,
    ) -> AgencyKnowledgeEntry:
        """Record a human review decision for a pending knowledge proposal."""
        if not isinstance(approved, bool):
            raise ValueError("A human approval decision is required.")

        if not reviewer or not reviewer.strip():
            raise ValueError("Reviewer identification is required.")

        with self._connect(self.knowledge_db) as connection:
            row = connection.execute(
                """
                SELECT payload
                FROM agency_knowledge
                WHERE entry_id = ?
                """,
                (entry_id,),
            ).fetchone()

            if row is None:
                raise StorageError("Knowledge entry not found.")

            entry = AgencyKnowledgeEntry.model_validate_json(row["payload"])

            if entry.status != "pending_review":
                raise StorageError(
                    "Only pending knowledge entries can be reviewed."
                )

            updated = AgencyKnowledgeEntry.model_validate(
                {
                    **entry.model_dump(),
                    "status": "approved" if approved else "rejected",
                    "human_review_required": True,
                    "reviewed_by": reviewer.strip(),
                    "reviewed_at": datetime.now(timezone.utc),
                }
            )

            connection.execute(
                """
                UPDATE agency_knowledge
                SET payload = ?, status = ?
                WHERE entry_id = ?
                """,
                (
                    updated.model_dump_json(),
                    updated.status,
                    entry_id,
                ),
            )

        return updated

    def list_knowledge_entries(
        self,
        status: str | None = None,
    ) -> list[AgencyKnowledgeEntry]:
        """List agency-wide knowledge proposals by review status."""
        with self._connect(self.knowledge_db) as connection:
            if status is None:
                rows = connection.execute(
                    """
                    SELECT payload
                    FROM agency_knowledge
                    ORDER BY created_at
                    """
                ).fetchall()
            else:
                rows = connection.execute(
                    """
                    SELECT payload
                    FROM agency_knowledge
                    WHERE status = ?
                    ORDER BY created_at
                    """,
                    (status,),
                ).fetchall()

        return [
            AgencyKnowledgeEntry.model_validate_json(row["payload"])
            for row in rows
        ]
