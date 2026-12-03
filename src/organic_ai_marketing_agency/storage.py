
"""Isolated product workspace storage and controlled agency knowledge storage."""

import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .models import AgencyKnowledgeEntry, ProductProject, ProductWorkspace


class StorageError(Exception):
    """Base exception for agency storage errors."""


class WorkspaceAlreadyExistsError(StorageError):
    """Raised when a product workspace already exists."""


class WorkspaceNotFoundError(StorageError):
    """Raised when a requested product workspace does not exist."""


class AgencyStorage:
    """
    Manage independent product workspaces.

    Each product receives its own directory and SQLite database.
    Agency-wide knowledge is stored separately from product workspaces.
    """

    def __init__(self, root_dir: str | Path):
        self.root_dir = Path(root_dir).expanduser().resolve()
        self.workspaces_dir = self.root_dir / "workspaces"
        self.agency_dir = self.root_dir / "agency"
        self.knowledge_db = self.agency_dir / "agency_knowledge.sqlite3"

        self.workspaces_dir.mkdir(parents=True, exist_ok=True)
        self.agency_dir.mkdir(parents=True, exist_ok=True)

        self._initialize_knowledge_database()

    @staticmethod
    def _validate_product_id(product_id: str) -> str:
        """Reject unsafe product identifiers."""
        if not isinstance(product_id, str) or not re.fullmatch(
            r"[a-z0-9](?:[a-z0-9_-]{0,62}[a-z0-9])?",
            product_id,
        ):
            raise ValueError("Invalid product ID.")
        return product_id

    def _workspace_path(self, product_id: str) -> Path:
        product_id = self._validate_product_id(product_id)
        path = self.workspaces_dir / product_id

        if path.parent != self.workspaces_dir:
            raise ValueError("Invalid workspace path.")

        return path

    def _product_database(self, product_id: str) -> Path:
        return self._workspace_path(product_id) / "product.sqlite3"

    @staticmethod
    def _connect(database_path: Path) -> sqlite3.Connection:
        connection = sqlite3.connect(database_path)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize_product_database(self, product_id: str) -> None:
        """Create the database belonging exclusively to one product."""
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

    def create_workspace(self, project: ProductProject) -> ProductWorkspace:
        """
        Create a new independent workspace for one product.

        Existing workspaces are never overwritten.
        """
        workspace_path = self._workspace_path(project.product_id)

        try:
            workspace_path.mkdir(parents=False, exist_ok=False)
        except FileExistsError as exc:
            raise WorkspaceAlreadyExistsError(
                f"Workspace already exists for {project.product_id}."
            ) from exc

        try:
            project_file = workspace_path / "product.json"
            project_data = project.model_dump(mode="json")

            with project_file.open("x", encoding="utf-8") as file:
                json.dump(project_data, file, indent=2, ensure_ascii=False)

            self._initialize_product_database(project.product_id)

        except Exception:
            if workspace_path.exists():
                import shutil

                shutil.rmtree(workspace_path)
            raise

        return ProductWorkspace(
            product_id=project.product_id,
            workspace_path=workspace_path,
        )

    def get_workspace(self, product_id: str) -> ProductWorkspace:
        """Return a workspace reference without exposing another product."""
        workspace_path = self._workspace_path(product_id)

        if not workspace_path.is_dir():
            raise WorkspaceNotFoundError(
                f"No workspace exists for {product_id}."
            )

        return ProductWorkspace(
            product_id=product_id,
            workspace_path=workspace_path,
        )

    def load_product(self, product_id: str) -> ProductProject:
        """Load and validate one product's private project information."""
        workspace = self.get_workspace(product_id)
        project_file = workspace.workspace_path / "product.json"

        if not project_file.is_file():
            raise WorkspaceNotFoundError(
                f"Product information is missing for {product_id}."
            )

        with project_file.open("r", encoding="utf-8") as file:
            data = json.load(file)

        return ProductProject.model_validate(data)

    def save_product(self, project: ProductProject) -> None:
        """Save changes to one product without touching other workspaces."""
        workspace = self.get_workspace(project.product_id)
        project_file = workspace.workspace_path / "product.json"
        temporary_file = workspace.workspace_path / "product.json.tmp"

        project_data = project.model_dump(mode="json")
        project_data["updated_at"] = datetime.now(
            timezone.utc
        ).isoformat()

        with temporary_file.open("w", encoding="utf-8") as file:
            json.dump(project_data, file, indent=2, ensure_ascii=False)

        temporary_file.replace(project_file)

    def save_product_record(
        self,
        product_id: str,
        record_type: str,
        record_id: str,
        payload: dict[str, Any],
    ) -> None:
        """Save a record only inside its owner's product database."""
        self.get_workspace(product_id)

        if not record_type.strip() or not record_id.strip():
            raise ValueError("Record type and record ID are required.")

        serialized = json.dumps(payload, ensure_ascii=False)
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
                (record_type, record_id, serialized, now, now),
            )

    def get_product_records(
        self,
        product_id: str,
        record_type: str | None = None,
    ) -> list[dict[str, Any]]:
        """Retrieve records exclusively from the requested product database."""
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

    def add_knowledge_entry(
        self,
        entry: AgencyKnowledgeEntry,
    ) -> None:
        """
        Add a generalized knowledge proposal.

        New entries must be pending human review.
        """
        if entry.status != "pending_review":
            raise ValueError(
                "New agency knowledge must begin as pending_review."
            )

        if entry.human_review_required is not True:
            raise ValueError("Human review is mandatory.")

        serialized = entry.model_dump_json()
        created_at = entry.created_at.isoformat()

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
                    created_at,
                ),
            )

    def review_knowledge_entry(
        self,
        entry_id: str,
        approved: bool,
        reviewer: str,
    ) -> AgencyKnowledgeEntry:
        """
        Record a human review decision.

        This method must only be called after explicit human approval
        or rejection has been obtained.
        """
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

            entry = AgencyKnowledgeEntry.model_validate_json(
                row["payload"]
            )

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
