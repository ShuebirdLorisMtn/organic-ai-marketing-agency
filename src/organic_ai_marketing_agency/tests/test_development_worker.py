
import pytest
from pydantic import ValidationError

from organic_ai_marketing_agency.development_worker import (
    DevelopmentTask,
    validate_branch_name,
    validate_repository_path,
    validate_test_command,
)


def test_valid_development_task():
    task = DevelopmentTask(
        task_id="task_001",
        request="Fix a bug in the campaign workflow.",
        target_files=[
            "src/organic_ai_marketing_agency/campaign_store.py"
        ],
    )

    assert task.task_id == "task_001"
    assert task.risk_level == "moderate"


def test_rejects_extra_task_fields():
    with pytest.raises(ValidationError):
        DevelopmentTask(
            task_id="task_001",
            request="Fix a bug in the campaign workflow.",
            unauthorized=True,
        )


def test_rejects_oversized_task():
    with pytest.raises(ValidationError):
        DevelopmentTask(
            task_id="task_001",
            request="x" * 4001,
        )


@pytest.mark.parametrize(
    "path",
    [
        "../outside.py",
        "/etc/passwd",
        "src/../outside.py",
        "AGENTS.md",
        "pyproject.toml",
        "src/organic_ai_marketing_agency/.env",
        "src/organic_ai_marketing_agency/secrets.json",
        ".github/workflows/tests.yml",
    ],
)
def test_rejects_unsafe_paths(path):
    with pytest.raises(ValueError):
        validate_repository_path(path)


def test_accepts_application_source_path():
    path = validate_repository_path(
        "src/organic_ai_marketing_agency/campaign_store.py"
    )

    assert path == (
        "src/organic_ai_marketing_agency/campaign_store.py"
    )


def test_rejects_duplicate_target_paths():
    with pytest.raises(ValidationError):
        DevelopmentTask(
            task_id="task_001",
            request="Fix a bug in the campaign workflow.",
            target_files=[
                "src/organic_ai_marketing_agency/runtime.py",
                "src/organic_ai_marketing_agency/runtime.py",
            ],
        )


def test_accepts_approved_test_command():
    command = [
        "python",
        "-m",
        "pytest",
        "src/organic_ai_marketing_agency/tests",
        "-q",
    ]

    assert validate_test_command(command) == tuple(command)


def test_rejects_arbitrary_shell_command():
    with pytest.raises(ValueError):
        validate_test_command(["bash", "-c", "rm -rf /"])


def test_accepts_feature_branch():
    assert validate_branch_name(
        "feature/fix-campaign-bug"
    ) == "feature/fix-campaign-bug"


@pytest.mark.parametrize(
    "branch",
    [
        "main",
        "master",
        "feature/BadName",
        "feature/../main",
        "random-branch",
    ],
)
def test_rejects_unsafe_branch_names(branch):
    with pytest.raises(ValueError):
        validate_branch_name(branch)
