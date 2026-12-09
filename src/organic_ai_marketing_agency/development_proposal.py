
"""Prepare AI-proposed changes in a disposable source workspace.

This module never modifies the original repository and never executes
generated code. It produces a unified diff for human review.
"""

from __future__ import annotations

import difflib
from dataclasses import dataclass
from pathlib import Path

from .development_worker import DevelopmentTask
from .development_worker_ai import GeneratedChangeSet
from .development_worker_service import DevelopmentWorkerService
from .development_workspace import (
    DevelopmentWorkspace,
    DevelopmentWorkspaceError,
)


class DevelopmentProposalError(RuntimeError):
    """Raised when a proposed change cannot be safely prepared."""


@dataclass(slots=True)
class PreparedDevelopmentProposal:
    """A validated proposal and its disposable review workspace."""

    change_set: GeneratedChangeSet
    workspace: DevelopmentWorkspace
    diff: str

    def cleanup(self) -> None:
        """Remove the disposable workspace after human review."""
        self.workspace.cleanup()


class DevelopmentProposalPreparer:
    """Generate changes and prepare them without executing generated code."""

    def __init__(
        self,
        service: DevelopmentWorkerService | None = None,
    ) -> None:
        self.service = service or DevelopmentWorkerService()

    def prepare(
        self,
        repository_root: str | Path,
        workspace_parent: str | Path,
        task: DevelopmentTask,
    ) -> PreparedDevelopmentProposal:
        """Create a disposable copy, apply validated changes, and return diff."""

        repository = Path(repository_root).resolve(strict=True)

        workspace = DevelopmentWorkspace.create(
            repository_root=repository,
            workspace_parent=workspace_parent,
            allowed_files=task.target_files,
        )

        try:
            # The model receives only the explicitly authorized files.
            change_set = self.service.propose_changes(
                repository_root=workspace.path,
                task=task,
            )

            for change in change_set.changes:
                workspace.write_file(change.path, change.content)

            diff_parts: list[str] = []

            for change in change_set.changes:
                original = (
                    repository / change.path
                ).read_text(encoding="utf-8").splitlines(
                    keepends=True
                )

                proposed = (
                    workspace.path / change.path
                ).read_text(encoding="utf-8").splitlines(
                    keepends=True
                )

                diff_parts.extend(
                    difflib.unified_diff(
                        original,
                        proposed,
                        fromfile=f"original/{change.path}",
                        tofile=f"proposed/{change.path}",
                    )
                )

            return PreparedDevelopmentProposal(
                change_set=change_set,
                workspace=workspace,
                diff="".join(diff_parts),
            )

        except Exception as exc:
            workspace.cleanup()

            if isinstance(exc, DevelopmentProposalError):
                raise

            raise DevelopmentProposalError(
                "The development proposal could not be prepared."
            ) from exc
