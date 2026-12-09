"""Security boundary and task contracts for the controlled development worker.

This module validates bounded development tasks. It does not execute model
output or arbitrary shell commands.
"""

from __future__ import annotations

import re
from pathlib import PurePosixPath
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


MAX_TASK_CHARS = 4_000
MAX_TARGET_FILES = 20

FileOperation = Literal["create", "edit", "delete", "rename"]

ALLOWED_PATH_PREFIXES = (
    "src/organic_ai_marketing_agency/",
)

PROTECTED_PATH_PREFIXES = (
    ".github/",
    ".git/",
)

PROTECTED_FILE_NAMES = {
    "AGENTS.md",
    "pyproject.toml",
    "render.yaml",
    "Dockerfile",
    "requirements.txt",
}

PROTECTED_NAME_PARTS = (
    ".env",
    "secret",
    "credential",
    "token",
    "private_key",
)

ALLOWED_TEST_COMMANDS = (
    (
        "python", "-m", "pytest",
        "src/organic_ai_marketing_agency/tests", "-q"
    ),
    (
        "python", "-m", "pytest",
        "src/organic_ai_marketing_agency/tests", "-v"
    ),
    (
        "python", "-m", "ruff", "check",
        "src/organic_ai_marketing_agency"
    ),
)


def generate_task_id(prefix: str = "dev") -> str:
    """Generate a valid bounded task identifier."""
    cleaned = re.sub(r"[^a-zA-Z0-9_-]", "-", prefix).strip("-_") or "dev"
    suffix = uuid4().hex[:12]
    candidate = f"{cleaned[:48]}-{suffix}"
    if not re.fullmatch(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{2,63}$", candidate):
        return f"dev-{suffix}"
    return candidate


class DevelopmentTask(BaseModel):
    """A bounded, owner-submitted request for a code change."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    task_id: str = Field(
        pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]{2,63}$"
    )
    request: str = Field(
        min_length=10,
        max_length=MAX_TASK_CHARS,
    )
    target_files: list[str] = Field(
        default_factory=list,
        max_length=MAX_TARGET_FILES,
    )
    planned_operations: dict[str, FileOperation] = Field(
        default_factory=dict,
    )
    rename_targets: dict[str, str] = Field(
        default_factory=dict,
    )
    risk_level: Literal["low", "moderate", "high"] = "moderate"
    auto_identify_files: bool = False
    run_tests: bool = True
    max_repair_attempts: int = Field(default=2, ge=0, le=5)

    @field_validator("target_files")
    @classmethod
    def validate_target_files(cls, paths: list[str]) -> list[str]:
        cleaned: list[str] = []
        seen: set[str] = set()

        for raw_path in paths:
            path = validate_repository_path(raw_path)

            if path in seen:
                raise ValueError(f"Duplicate target path: {path}")

            seen.add(path)
            cleaned.append(path)

        return cleaned

    @field_validator("planned_operations")
    @classmethod
    def validate_planned_operations(
        cls,
        operations: dict[str, FileOperation],
    ) -> dict[str, FileOperation]:
        normalized: dict[str, FileOperation] = {}
        for raw_path, op in operations.items():
            path = validate_repository_path(raw_path)
            normalized[path] = op
        return normalized

    @field_validator("rename_targets")
    @classmethod
    def validate_rename_targets(
        cls,
        renames: dict[str, str],
    ) -> dict[str, str]:
        normalized: dict[str, str] = {}
        for raw_old, raw_new in renames.items():
            old_path = validate_repository_path(raw_old)
            new_path = validate_repository_path(raw_new)
            if old_path == new_path:
                raise ValueError("Rename target must differ from source path.")
            normalized[old_path] = new_path
        return normalized

    @model_validator(mode="after")
    def validate_operation_targets(self) -> "DevelopmentTask":
        target_set = set(self.target_files)

        for path in self.planned_operations:
            if path not in target_set:
                raise ValueError(
                    f"Planned operation path is not in target_files: {path}"
                )

        for old_path, new_path in self.rename_targets.items():
            if old_path not in target_set or new_path not in target_set:
                raise ValueError(
                    "Both source and destination paths of a rename must be authorized in target_files."
                )
            if self.planned_operations.get(old_path) != "rename":
                raise ValueError(
                    f"Rename target supplied for non-rename operation: {old_path}"
                )

        for path, op in self.planned_operations.items():
            if op == "rename" and path not in self.rename_targets:
                raise ValueError(
                    f"Rename operation requires a destination in rename_targets: {path}"
                )

        return self

    @classmethod
    def from_instruction(
        cls,
        request: str,
        *,
        task_id: str | None = None,
        target_files: list[str] | None = None,
        risk_level: Literal["low", "moderate", "high"] = "moderate",
        run_tests: bool = True,
        max_repair_attempts: int = 2,
    ) -> "DevelopmentTask":
        """Create a bounded task directly from a natural-language instruction."""
        resolved_targets = list(target_files) if target_files else []
        return cls(
            task_id=task_id or generate_task_id("dev"),
            request=request,
            target_files=resolved_targets,
            risk_level=risk_level,
            auto_identify_files=not bool(resolved_targets),
            run_tests=run_tests,
            max_repair_attempts=max_repair_attempts,
        )


def validate_repository_path(raw_path: str) -> str:
    """Reject paths outside the explicitly permitted source tree."""

    if not isinstance(raw_path, str) or not raw_path.strip():
        raise ValueError("A non-empty repository-relative path is required.")

    candidate = raw_path.strip().replace("\\", "/")
    path = PurePosixPath(candidate)

    if path.is_absolute() or candidate.startswith("/"):
        raise ValueError("Absolute paths are not permitted.")

    if any(part in {"", ".", ".."} for part in candidate.split("/")):
        raise ValueError(
            "Path traversal and ambiguous path segments are not permitted."
        )

    normalized = path.as_posix()

    if any(
        normalized.startswith(prefix)
        for prefix in PROTECTED_PATH_PREFIXES
    ):
        raise ValueError("This repository path is protected.")

    if path.name in PROTECTED_FILE_NAMES:
        raise ValueError(f"This file is protected: {path.name}")

    lowered_parts = [part.lower() for part in path.parts]

    if any(
        marker in part
        for part in lowered_parts
        for marker in PROTECTED_NAME_PARTS
    ):
        raise ValueError("Paths containing secrets or credentials are protected.")

    if not normalized.startswith(ALLOWED_PATH_PREFIXES):
        raise ValueError(
            "Changes are limited to src/organic_ai_marketing_agency/."
        )

    return normalized


def validate_test_command(
    command: list[str] | tuple[str, ...],
) -> tuple[str, ...]:
    """Allow only fixed, repository-scoped verification commands."""

    if not isinstance(command, (list, tuple)) or not all(
        isinstance(part, str) for part in command
    ):
        raise ValueError("Test command must be a sequence of strings.")

    normalized = tuple(command)

    if normalized not in ALLOWED_TEST_COMMANDS:
        raise ValueError(
            "The requested test command is not on the allowlist."
        )

    return normalized


def validate_branch_name(branch_name: str) -> str:
    """Require a safe feature branch; never permit the default branch."""

    if not isinstance(branch_name, str):
        raise ValueError("Branch name must be text.")

    value = branch_name.strip()

    if value in {"", "main", "master"}:
        raise ValueError("A non-default feature branch is required.")

    if not re.fullmatch(
        r"feature/[a-z0-9][a-z0-9._-]{2,70}",
        value,
    ):
        raise ValueError(
            "Branch must use feature/<lowercase-task-name> format."
        )

    return value
