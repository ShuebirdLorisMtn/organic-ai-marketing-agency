"""Prepare AI-proposed changes in a disposable source workspace.

This module never modifies the original repository. It supports natural-language
target discovery, file creation/editing/deletion/renaming, automated test
verification inside the isolated workspace, iterative error repair, and unified
diff generation for human review.
"""

from __future__ import annotations

import difflib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .development_worker import ALLOWED_TEST_COMMANDS, DevelopmentTask
from .development_worker_ai import (
    GeneratedChangeSet,
    GeneratedFileChange,
    TargetFileDiscoveryPlan,
)
from .development_worker_runner import VerificationReport, verify_workspace
from .development_worker_service import DevelopmentWorkerService
from .development_workspace import DevelopmentWorkspace


ProgressCallback = Callable[[str, str, dict[str, Any] | None], None]


class DevelopmentProposalError(RuntimeError):
    """Raised when a proposed change cannot be safely prepared."""


@dataclass(slots=True)
class PreparedDevelopmentProposal:
    """A validated proposal, its verification report, and its disposable workspace."""

    change_set: GeneratedChangeSet
    workspace: DevelopmentWorkspace
    diff: str
    resolved_task: DevelopmentTask | None = None
    discovery_plan: TargetFileDiscoveryPlan | None = None
    verification: VerificationReport | None = None
    repair_attempts_used: int = 0
    tests_executed: bool = False
    tests_passed: bool = True
    test_results: list[dict[str, Any]] = field(default_factory=list)

    def cleanup(self) -> None:
        """Remove the disposable workspace after human review."""
        self.workspace.cleanup()


def _read_lines_or_empty(path: Path) -> list[str]:
    if not path.is_file():
        return []
    return path.read_text(encoding="utf-8").splitlines(keepends=True)


def _build_unified_diff(
    repository: Path,
    workspace_path: Path,
    changes: list[GeneratedFileChange],
) -> str:
    """Generate a unified diff across create, edit, delete, and rename changes."""

    diff_parts: list[str] = []

    for change in changes:
        if change.operation == "create":
            original: list[str] = []
            proposed = _read_lines_or_empty(workspace_path / change.path)
            diff_parts.extend(
                difflib.unified_diff(
                    original,
                    proposed,
                    fromfile="/dev/null",
                    tofile=f"proposed/{change.path}",
                )
            )
        elif change.operation == "delete":
            original = _read_lines_or_empty(repository / change.path)
            proposed = []
            diff_parts.extend(
                difflib.unified_diff(
                    original,
                    proposed,
                    fromfile=f"original/{change.path}",
                    tofile="/dev/null",
                )
            )
        elif change.operation == "rename":
            assert change.new_path is not None
            original = _read_lines_or_empty(repository / change.path)
            proposed = _read_lines_or_empty(workspace_path / change.new_path)
            diff_parts.extend(
                difflib.unified_diff(
                    original,
                    proposed,
                    fromfile=f"original/{change.path}",
                    tofile=f"proposed/{change.new_path}",
                )
            )
        else:
            original = _read_lines_or_empty(repository / change.path)
            proposed = _read_lines_or_empty(workspace_path / change.path)
            diff_parts.extend(
                difflib.unified_diff(
                    original,
                    proposed,
                    fromfile=f"original/{change.path}",
                    tofile=f"proposed/{change.path}",
                )
            )

    return "".join(diff_parts)


def _serialize_verification(
    report: VerificationReport | None,
) -> list[dict[str, Any]]:
    if report is None:
        return []
    return [
        {
            "command": list(item.command),
            "exit_code": item.exit_code,
            "passed": item.passed,
            "timed_out": item.timed_out,
            "stdout": item.stdout[-4000:],
            "stderr": item.stderr[-4000:],
        }
        for item in report.results
    ]


class DevelopmentProposalPreparer:
    """Discover targets, generate/apply changes, run tests & repair, and build diffs."""

    def __init__(
        self,
        service: DevelopmentWorkerService | None = None,
        verification_commands: tuple[tuple[str, ...], ...] = (
            ALLOWED_TEST_COMMANDS[0],
        ),
    ) -> None:
        self.service = service or DevelopmentWorkerService()
        self.verification_commands = verification_commands

    def prepare(
        self,
        repository_root: str | Path,
        workspace_parent: str | Path,
        task: DevelopmentTask,
        *,
        progress_callback: ProgressCallback | None = None,
    ) -> PreparedDevelopmentProposal:
        """Prepare, test, and optionally repair a development proposal in isolation."""

        def emit(phase: str, message: str, details: dict[str, Any] | None = None) -> None:
            if progress_callback is not None:
                progress_callback(phase, message, details)

        repository = Path(repository_root).resolve(strict=True)
        resolved_task = task
        discovery_plan: TargetFileDiscoveryPlan | None = None

        if not resolved_task.target_files:
            emit("discovering_files", "Identifying target source files from task instructions.", None)
            resolved_task, discovery_plan = self.service.identify_target_files(
                repository,
                resolved_task,
            )
            emit(
                "files_identified",
                f"Identified {len(resolved_task.target_files)} target path(s).",
                {
                    "target_files": resolved_task.target_files,
                    "reasoning": discovery_plan.reasoning,
                },
            )

        emit("creating_workspace", "Creating isolated development workspace.", None)
        workspace = DevelopmentWorkspace.create(
            repository_root=repository,
            workspace_parent=workspace_parent,
            allowed_files=resolved_task.target_files,
        )

        try:
            emit("generating_changes", "Generating proposed source changes.", None)
            change_set = self.service.propose_changes(
                repository_root=workspace.path,
                task=resolved_task,
            )

            emit("applying_changes", f"Applying {len(change_set.changes)} file change(s).", None)
            for change in change_set.changes:
                workspace.apply_change(change)

            verification: VerificationReport | None = None
            tests_executed = False
            tests_passed = True
            repair_attempts_used = 0

            can_run_tests = (
                resolved_task.run_tests
                and (workspace.path / "pyproject.toml").is_file()
            )

            if can_run_tests:
                tests_executed = True
                emit("validating", "Running allowlisted verification suite in isolated workspace.", None)
                verification = verify_workspace(
                    workspace.path,
                    commands=self.verification_commands,
                    fail_fast=True,
                )
                tests_passed = verification.passed

                while (
                    not verification.passed
                    and repair_attempts_used < resolved_task.max_repair_attempts
                ):
                    repair_attempts_used += 1
                    emit(
                        "repairing",
                        f"Validation failed; running automated repair attempt {repair_attempts_used}.",
                        {"failure_preview": verification.failure_details[:1000]},
                    )

                    # Rebuild a clean workspace from repository so repair sees clean base files
                    # and can safely re-apply create/edit/delete/rename operations.
                    workspace.cleanup()
                    workspace = DevelopmentWorkspace.create(
                        repository_root=repository,
                        workspace_parent=workspace_parent,
                        allowed_files=resolved_task.target_files,
                    )

                    change_set = self.service.repair_changes(
                        repository_root=workspace.path,
                        task=resolved_task,
                        previous_change_set=change_set,
                        failure_report=verification.failure_details,
                    )

                    for change in change_set.changes:
                        workspace.apply_change(change)

                    verification = verify_workspace(
                        workspace.path,
                        commands=self.verification_commands,
                        fail_fast=True,
                    )
                    tests_passed = verification.passed

                emit(
                    "validated" if tests_passed else "validation_failed",
                    "Automated verification passed."
                    if tests_passed
                    else "Automated verification failed after repair attempts.",
                    {"summary": verification.summary if verification else ""},
                )

            diff = _build_unified_diff(
                repository,
                workspace.path,
                change_set.changes,
            )

            return PreparedDevelopmentProposal(
                change_set=change_set,
                workspace=workspace,
                diff=diff,
                resolved_task=resolved_task,
                discovery_plan=discovery_plan,
                verification=verification,
                repair_attempts_used=repair_attempts_used,
                tests_executed=tests_executed,
                tests_passed=tests_passed,
                test_results=_serialize_verification(verification),
            )

        except Exception as exc:
            workspace.cleanup()

            if isinstance(exc, DevelopmentProposalError):
                raise

            raise DevelopmentProposalError(
                "The development proposal could not be prepared."
            ) from exc
