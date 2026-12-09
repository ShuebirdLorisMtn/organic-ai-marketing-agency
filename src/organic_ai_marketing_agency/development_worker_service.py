"""Controlled entry point for proposing and repairing agency source-code changes.

Supports natural-language target file identification, reading authorized source
files (plus authorizing new file creation), and generating or repairing validated
proposals. It does not execute code, create PRs, or deploy.
"""

from __future__ import annotations

import os
from pathlib import Path

from .development_worker import DevelopmentTask, validate_repository_path
from .development_worker_ai import (
    DevelopmentModel,
    DevelopmentWorkerAI,
    DevelopmentWorkerAIError,
    GeneratedChangeSet,
    MAX_SOURCE_FILE_BYTES,
    TargetFileDiscoveryPlan,
)
from .gemini_development_model import GeminiDevelopmentModel


PACKAGE_PATH = Path("src/organic_ai_marketing_agency")
MAX_PREVIEW_CHARS = 1_500


class DevelopmentWorkerServiceError(RuntimeError):
    """Raised when a controlled development task cannot be completed."""


def _collect_repository_index(
    repository_root: str | Path,
) -> dict[str, str]:
    """Collect a bounded index of source files under src/organic_ai_marketing_agency/."""

    root = Path(repository_root).resolve(strict=True)
    package_root = root / PACKAGE_PATH

    if not package_root.is_dir():
        raise DevelopmentWorkerServiceError(
            "The repository source package was not found."
        )

    index: dict[str, str] = {}
    for current, directories, files in os.walk(package_root, followlinks=False):
        directories[:] = sorted(
            d for d in directories if d not in {"__pycache__", ".pytest_cache"}
        )
        current_path = Path(current)
        for name in sorted(files):
            candidate = current_path / name
            if candidate.is_symlink() or not candidate.is_file():
                continue
            rel = candidate.relative_to(root).as_posix()
            try:
                validated = validate_repository_path(rel)
            except ValueError:
                continue

            try:
                if candidate.stat().st_size > MAX_SOURCE_FILE_BYTES:
                    preview = "[file exceeds size limit]"
                else:
                    text = candidate.read_text(encoding="utf-8")
                    preview = text[:MAX_PREVIEW_CHARS]
            except (OSError, UnicodeDecodeError):
                preview = "[unreadable or binary file]"

            index[validated] = preview

    if not index:
        raise DevelopmentWorkerServiceError(
            "No source files were found inside the repository package."
        )

    return index


def _read_authorized_files(
    repository_root: str | Path,
    task: DevelopmentTask,
) -> dict[str, str]:
    """Read existing authorized source files while permitting planned creates."""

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
    rename_destinations = set(task.rename_targets.values())

    for raw_path in task.target_files:
        relative = validate_repository_path(raw_path)
        op = task.planned_operations.get(relative)

        # Rename destinations and newly created files are not expected to exist yet.
        if relative in rename_destinations or op == "create":
            candidate = root / relative
            current = root
            for part in Path(relative).parts:
                current = current / part
                if current.is_symlink():
                    raise DevelopmentWorkerServiceError(
                        "Symbolic links are not permitted in target paths."
                    )
            if op == "create" and candidate.exists():
                raise DevelopmentWorkerServiceError(
                    f"Planned new file already exists: {relative}"
                )
            continue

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
    """Discover targets and generate or repair validated source proposals."""

    def __init__(self, model: DevelopmentModel | None = None) -> None:
        self.model = model or GeminiDevelopmentModel()
        self.worker = DevelopmentWorkerAI(self.model)

    def identify_target_files(
        self,
        repository_root: str | Path,
        task: DevelopmentTask,
    ) -> tuple[DevelopmentTask, TargetFileDiscoveryPlan]:
        """Identify files to create, edit, delete, or rename for a task."""

        file_index = _collect_repository_index(repository_root)

        try:
            plan = self.worker.identify_target_files(task, file_index)
        except DevelopmentWorkerAIError as exc:
            raise DevelopmentWorkerServiceError(
                "The development worker could not identify target files."
            ) from exc

        target_files: list[str] = []
        planned_operations = {}
        rename_targets = {}

        for item in plan.targets:
            if item.path not in target_files:
                target_files.append(item.path)
            planned_operations[item.path] = item.operation
            if item.operation == "rename" and item.new_path is not None:
                if item.new_path not in target_files:
                    target_files.append(item.new_path)
                rename_targets[item.path] = item.new_path

        resolved_task = DevelopmentTask(
            task_id=task.task_id,
            request=task.request,
            target_files=target_files,
            planned_operations=planned_operations,
            rename_targets=rename_targets,
            risk_level=task.risk_level,
            auto_identify_files=task.auto_identify_files,
            run_tests=task.run_tests,
            max_repair_attempts=task.max_repair_attempts,
        )
        return resolved_task, plan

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

    def repair_changes(
        self,
        repository_root: str | Path,
        task: DevelopmentTask,
        previous_change_set: GeneratedChangeSet,
        failure_report: str,
    ) -> GeneratedChangeSet:
        """Ask the configured model to repair a failed proposal using current files."""

        source_files = _read_authorized_files(repository_root, task)

        try:
            return self.worker.repair_changes(
                task,
                source_files,
                previous_change_set,
                failure_report,
            )
        except DevelopmentWorkerAIError as exc:
            raise DevelopmentWorkerServiceError(
                "The development worker could not repair the failed proposal."
            ) from exc
