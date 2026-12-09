
import json
from pathlib import Path

import pytest

from organic_ai_marketing_agency.development_worker import DevelopmentTask
from organic_ai_marketing_agency.development_worker_service import (
    DevelopmentWorkerService,
    DevelopmentWorkerServiceError,
)


TARGET = "src/organic_ai_marketing_agency/example.py"


class FakeModel:
    def __init__(self):
        self.calls = 0

    def generate(self, prompt):
        self.calls += 1
        return json.dumps({
            "task_id": "service-test-001",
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
        task_id="service-test-001",
        request="Update the example module safely.",
        target_files=[TARGET],
    )


def test_service_returns_validated_proposal_without_changing_source(
    tmp_path,
):
    repository = make_repository(tmp_path)
    model = FakeModel()
    service = DevelopmentWorkerService(model=model)

    result = service.propose_changes(repository, make_task())

    assert model.calls == 1
    assert result.task_id == "service-test-001"
    assert result.changes[0].content == "VALUE = 2\n"

    # A proposal must never modify the original repository.
    assert (
        repository / TARGET
    ).read_text(encoding="utf-8") == "VALUE = 1\n"


def test_service_rejects_missing_target_file(tmp_path):
    repository = make_repository(tmp_path)
    (repository / TARGET).unlink()

    service = DevelopmentWorkerService(model=FakeModel())

    with pytest.raises(DevelopmentWorkerServiceError):
        service.propose_changes(repository, make_task())


def test_service_rejects_target_symlink(tmp_path):
    repository = make_repository(tmp_path)
    target = repository / TARGET
    target.unlink()

    outside = tmp_path / "outside.py"
    outside.write_text("SECRET = True\n", encoding="utf-8")
    target.symlink_to(outside)

    model = FakeModel()
    service = DevelopmentWorkerService(model=model)

    with pytest.raises(DevelopmentWorkerServiceError):
        service.propose_changes(repository, make_task())

    assert model.calls == 0


def test_service_rejects_target_outside_repository(tmp_path):
    repository = make_repository(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()

    task = DevelopmentTask(
        task_id="service-test-002",
        request="Read an outside file safely.",
        target_files=[TARGET],
    )

    model = FakeModel()
    service = DevelopmentWorkerService(model=model)

    with pytest.raises(DevelopmentWorkerServiceError):
        service.propose_changes(outside, task)

    assert model.calls == 0


def test_service_does_not_call_model_for_empty_targets(tmp_path):
    repository = make_repository(tmp_path)

    task = DevelopmentTask(
        task_id="service-test-003",
        request="Try to run without authorized files.",
        target_files=[],
    )

    model = FakeModel()
    service = DevelopmentWorkerService(model=model)

    with pytest.raises(DevelopmentWorkerServiceError):
        service.propose_changes(repository, task)

    assert model.calls == 0
