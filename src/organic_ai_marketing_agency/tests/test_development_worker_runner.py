
from pathlib import Path
from subprocess import TimeoutExpired
from types import SimpleNamespace

import pytest

from organic_ai_marketing_agency import development_worker_runner as runner
from organic_ai_marketing_agency.development_worker import (
    ALLOWED_TEST_COMMANDS,
)


def make_repository(tmp_path: Path) -> Path:
    (tmp_path / "pyproject.toml").write_text("[project]\n")
    package = tmp_path / "src" / "organic_ai_marketing_agency"
    package.mkdir(parents=True)
    return tmp_path


def test_runs_approved_command(monkeypatch, tmp_path):
    root = make_repository(tmp_path)
    calls = []

    def fake_run(*args, **kwargs):
        calls.append((args, kwargs))
        return SimpleNamespace(
            returncode=0,
            stdout="all passed",
            stderr="",
        )

    monkeypatch.setattr(runner.subprocess, "run", fake_run)

    result = runner.run_allowed_tests(
        root,
        ALLOWED_TEST_COMMANDS[0],
    )

    assert result.passed
    assert result.stdout == "all passed"
    assert calls[0][1]["shell"] is False
    assert calls[0][1]["cwd"] == root.resolve()


def test_rejects_unapproved_command(tmp_path):
    root = make_repository(tmp_path)

    with pytest.raises(ValueError):
        runner.run_allowed_tests(root, ["python", "-c", "print(1)"])


def test_rejects_invalid_repository(tmp_path):
    with pytest.raises(ValueError):
        runner.run_allowed_tests(
            tmp_path,
            ALLOWED_TEST_COMMANDS[0],
        )


def test_rejects_excessive_timeout(tmp_path):
    root = make_repository(tmp_path)

    with pytest.raises(ValueError):
        runner.run_allowed_tests(
            root,
            ALLOWED_TEST_COMMANDS[0],
            timeout_seconds=999,
        )


def test_reports_timeout(monkeypatch, tmp_path):
    root = make_repository(tmp_path)

    def fake_run(*args, **kwargs):
        raise TimeoutExpired(args[0], kwargs["timeout"])

    monkeypatch.setattr(runner.subprocess, "run", fake_run)

    result = runner.run_allowed_tests(
        root,
        ALLOWED_TEST_COMMANDS[0],
    )

    assert result.timed_out
    assert not result.passed
    assert result.exit_code == -1
