"""Controlled test runner for the development worker.

Only predefined test and lint commands may execute.
No model-generated shell commands are accepted.
"""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .development_worker import (
    ALLOWED_TEST_COMMANDS,
    validate_test_command,
)


DEFAULT_TIMEOUT_SECONDS = 300


@dataclass(frozen=True, slots=True)
class TestRunResult:
    command: tuple[str, ...]
    exit_code: int
    stdout: str
    stderr: str
    timed_out: bool

    @property
    def passed(self) -> bool:
        return self.exit_code == 0 and not self.timed_out


@dataclass(frozen=True, slots=True)
class VerificationReport:
    """Aggregated result of running allowlisted verification commands."""

    passed: bool
    results: tuple[TestRunResult, ...]
    summary: str
    failure_details: str


def run_allowed_tests(
    repository_root: str | Path,
    command: list[str] | tuple[str, ...],
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
) -> TestRunResult:
    """Run one exact allowlisted command inside the repository."""

    approved_command = validate_test_command(command)

    if timeout_seconds < 1 or timeout_seconds > 600:
        raise ValueError("Timeout must be between 1 and 600 seconds.")

    root = Path(repository_root).resolve()

    if not root.is_dir():
        raise ValueError("Repository root does not exist.")

    if not (root / "pyproject.toml").is_file():
        raise ValueError("Repository root is missing pyproject.toml.")

    if not (
        root / "src" / "organic_ai_marketing_agency"
    ).is_dir():
        raise ValueError("Agency source directory was not found.")

    if approved_command not in ALLOWED_TEST_COMMANDS:
        raise ValueError("Command is not approved.")

    safe_environment = {
        "PATH": os.environ.get("PATH", ""),
        "PYTHONPATH": str(root / "src"),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONUNBUFFERED": "1",
    }

    try:
        completed = subprocess.run(
            approved_command,
            cwd=root,
            env=safe_environment,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            shell=False,
            check=False,
        )

        return TestRunResult(
            command=approved_command,
            exit_code=completed.returncode,
            stdout=completed.stdout,
            stderr=completed.stderr,
            timed_out=False,
        )

    except subprocess.TimeoutExpired as exc:
        return TestRunResult(
            command=approved_command,
            exit_code=-1,
            stdout=exc.stdout or "",
            stderr=exc.stderr or "Test execution timed out.",
            timed_out=True,
        )


def run_test_suite(
    repository_root: str | Path,
) -> list[TestRunResult]:
    """Run the approved pytest and lint checks."""

    results = []

    for command in ALLOWED_TEST_COMMANDS:
        results.append(
            run_allowed_tests(repository_root, command)
        )

    return results


def verify_workspace(
    repository_root: str | Path,
    commands: tuple[tuple[str, ...], ...] | None = None,
    *,
    fail_fast: bool = True,
) -> VerificationReport:
    """Run allowlisted checks inside a workspace and build a diagnostic report."""

    selected = commands or (ALLOWED_TEST_COMMANDS[0],)
    results: list[TestRunResult] = []
    failure_chunks: list[str] = []

    for cmd in selected:
        res = run_allowed_tests(repository_root, cmd)
        results.append(res)
        if not res.passed:
            cmd_str = " ".join(res.command)
            failure_chunks.append(
                f"COMMAND: {cmd_str}\n"
                f"EXIT_CODE: {res.exit_code} (timed_out={res.timed_out})\n"
                f"STDOUT:\n{res.stdout}\n"
                f"STDERR:\n{res.stderr}"
            )
            if fail_fast:
                break

    all_passed = all(r.passed for r in results)
    summary_lines = [
        f"- `{' '.join(r.command)}` -> {'PASSED' if r.passed else f'FAILED (exit {r.exit_code})'}"
        for r in results
    ]

    return VerificationReport(
        passed=all_passed,
        results=tuple(results),
        summary="\n".join(summary_lines),
        failure_details="\n\n".join(failure_chunks),
    )
