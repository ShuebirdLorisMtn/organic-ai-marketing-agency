
"""Controlled entry point for proposing agency source-code changes.

Reads only explicitly authorized source files and returns a validated
proposal. It does not write files, execute code, create PRs, or deploy.
"""

from __future__ import annotations

from pathlib import Path

from .development_worker import DevelopmentTask, validate_repository_path
from .development_worker_ai import (
    DevelopmentModel,
    DevelopmentWorkerAI,
    DevelopmentWorkerAIError,
    GeneratedChangeSet,
    MAX_SOURCE_FILE_BYTES,
)
from .gemini_development_model import GeminiDevelopmentModel


class DevelopmentWorkerServiceError(RuntimeError):
    """Raised when a controlled development task cannot be completed."""


def _read_authorized_files(
    repository_root: str | Path,
    task: DevelopmentTask,
) -> dict[str, str]:
    """Read only existing, regular files explicitly named by the task."""

    root = Path(repository_root).resolve(strict=True)

    if not root.is_dir():
        raise DevelopmentWorkerServiceError(
            "The repository root must be a directory."
        )

    if not task.target_files:
        raise DevelopmentWorkerServiceError(
            "At least one target file must be authorized."
        )

    source_files: dict[str, str] = {}

    for raw_path in task.target_files:
        relative = validate_repository_path(raw_path)
        candidate = root / relative

        current = root
        for part in Path(relative).parts:
            current = current / part
            if current.is_symlink():
                raise DevelopmentWorkerServiceError(
                    "Symbolic links are not permitted in target paths."
                )

        try:
            resolved = candidate.resolve(strict=True)
            resolved.relative_to(root)
        except (OSError, ValueError) as exc:
            raise DevelopmentWorkerServiceError(
                f"Authorized source file could not be safely resolved: {relative}"
            ) from exc

        if not resolved.is_file():
            raise DevelopmentWorkerServiceError(
                f"Authorized target is not a regular file: {relative}"
            )

        if resolved.stat().st_size > MAX_SOURCE_FILE_BYTES:
            raise DevelopmentWorkerServiceError(
                f"Authorized source file is too large: {relative}"
            )

        try:
            content = resolved.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise DevelopmentWorkerServiceError(
                f"Authorized source file could not be read: {relative}"
            ) from exc

        source_files[relative] = content

    return source_files


class DevelopmentWorkerService:
    """Generate validated proposals from explicitly authorized source files."""

    def __init__(self, model: DevelopmentModel | None = None) -> None:
        self.model = model or GeminiDevelopmentModel()
        self.worker = DevelopmentWorkerAI(self.model)

    def propose_changes(
        self,
        repository_root: str | Path,
        task: DevelopmentTask,
    ) -> GeneratedChangeSet:
        """Ask the configured model for a proposal without applying it."""

        source_files = _read_authorized_files(repository_root, task)

        try:
            return self.worker.generate_changes(task, source_files)
        except DevelopmentWorkerAIError as exc:
            raise DevelopmentWorkerServiceError(
                "The development worker could not produce a valid proposal."
            ) from exc
