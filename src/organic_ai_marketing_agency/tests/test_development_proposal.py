
import json
from pathlib import Path

import pytest

from organic_ai_marketing_agency.development_worker import DevelopmentTask
from organic_ai_marketing_agency.development_proposal import (
    DevelopmentProposalPreparer,
)


TARGET = "src/organic_ai_marketing_agency/example.py"


class FakeModel:
    def generate(self, prompt):
        return json.dumps({
            "task_id": "proposal-test-001",
            "summary": "Updated the example module.",
            "changes": [
                {
                    "path": TARGET,
                    "content": "VALUE = 2\n",
                }
            ],
        })


def make_repository(tmp_path: Path) -> Path:
    package = (
        tmp_path
        / "repository"
        / "src"
        / "organic_ai_marketing_agency"
    )
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "example.py").write_text(
        "VALUE = 1\n",
        encoding="utf-8",
    )
    return package.parents[1]


def make_task():
    return DevelopmentTask(
        task_id="proposal-test-001",
        request="Update the example module safely.",
        target_files=[TARGET],
    )


def test_preparer_creates_diff_without_changing_repository(tmp_path):
    repository = make_repository(tmp_path)

    from organic_ai_marketing_agency.development_worker_service import (
        DevelopmentWorkerService,
    )

    service = DevelopmentWorkerService(model=FakeModel())
    preparer = DevelopmentProposalPreparer(service=service)

    prepared = preparer.prepare(
        repository,
        tmp_path / "workspaces",
        make_task(),
    )

    try:
        assert "VALUE = 1" in prepared.diff
        assert "VALUE = 2" in prepared.diff
        assert prepared.change_set.task_id == "proposal-test-001"

        original = (repository / TARGET).read_text(encoding="utf-8")
        proposed = (
            prepared.workspace.path / TARGET
        ).read_text(encoding="utf-8")

        assert original == "VALUE = 1\n"
        assert proposed == "VALUE = 2\n"
    finally:
        prepared.cleanup()


def test_cleanup_removes_disposable_workspace(tmp_path):
    repository = make_repository(tmp_path)

    from organic_ai_marketing_agency.development_worker_service import (
        DevelopmentWorkerService,
    )

    preparer = DevelopmentProposalPreparer(
        service=DevelopmentWorkerService(model=FakeModel())
    )

    prepared = preparer.prepare(
        repository,
        tmp_path / "workspaces",
        make_task(),
    )

    workspace_path = prepared.workspace.path
    prepared.cleanup()

    assert not workspace_path.exists()


def test_preparer_rejects_missing_repository(tmp_path):
    from organic_ai_marketing_agency.development_worker_service import (
        DevelopmentWorkerService,
    )

    preparer = DevelopmentProposalPreparer(
        service=DevelopmentWorkerService(model=FakeModel())
    )

    with pytest.raises(FileNotFoundError):
        preparer.prepare(
            tmp_path / "missing",
            tmp_path / "workspaces",
            make_task(),
        )
