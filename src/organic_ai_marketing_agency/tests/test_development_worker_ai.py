
import json

import pytest

from organic_ai_marketing_agency.development_worker import DevelopmentTask
from organic_ai_marketing_agency.development_worker_ai import (
    DevelopmentWorkerAI,
    DevelopmentWorkerAIError,
    build_development_prompt,
)


TARGET = "src/organic_ai_marketing_agency/example.py"


class FakeModel:
    def __init__(self, response):
        self.response = response
        self.received_prompt = None

    def generate(self, prompt):
        self.received_prompt = prompt
        return self.response


def make_task():
    return DevelopmentTask(
        task_id="test-task-001",
        request="Update the example module safely.",
        target_files=[TARGET],
    )


def valid_response():
    return json.dumps({
        "task_id": "test-task-001",
        "summary": "Updated the example module.",
        "changes": [
            {
                "path": TARGET,
                "content": "VALUE = 2\n",
            }
        ],
    })


def test_prompt_contains_only_authorized_source():
    task = make_task()

    prompt = build_development_prompt(
        task,
        {TARGET: "VALUE = 1\n"},
    )

    assert TARGET in prompt
    assert "VALUE = 1" in prompt
    assert "other-product" not in prompt


def test_prompt_rejects_unapproved_source_file():
    task = make_task()

    with pytest.raises(DevelopmentWorkerAIError):
        build_development_prompt(
            task,
            {
                TARGET: "VALUE = 1\n",
                "src/organic_ai_marketing_agency/other.py": "SECRET = 1",
            },
        )


def test_prompt_requires_authorized_targets():
    task = DevelopmentTask(
        task_id="test-task-002",
        request="Please improve the module safely.",
        target_files=[],
    )

    with pytest.raises(DevelopmentWorkerAIError):
        build_development_prompt(task, {})


def test_valid_model_response_is_accepted():
    model = FakeModel(valid_response())
    worker = DevelopmentWorkerAI(model)

    result = worker.generate_changes(
        make_task(),
        {TARGET: "VALUE = 1\n"},
    )

    assert result.task_id == "test-task-001"
    assert result.changes[0].path == TARGET
    assert result.changes[0].content == "VALUE = 2\n"


def test_model_cannot_change_unauthorized_file():
    response = json.dumps({
        "task_id": "test-task-001",
        "summary": "Attempted unauthorized change.",
        "changes": [
            {
                "path": "src/organic_ai_marketing_agency/other.py",
                "content": "VALUE = 2\n",
            }
        ],
    })

    worker = DevelopmentWorkerAI(FakeModel(response))

    with pytest.raises(DevelopmentWorkerAIError):
        worker.generate_changes(
            make_task(),
            {TARGET: "VALUE = 1\n"},
        )


def test_model_cannot_return_wrong_task_id():
    response = json.dumps({
        "task_id": "different-task",
        "summary": "Wrong task.",
        "changes": [
            {"path": TARGET, "content": "VALUE = 2\n"}
        ],
    })

    worker = DevelopmentWorkerAI(FakeModel(response))

    with pytest.raises(DevelopmentWorkerAIError):
        worker.generate_changes(
            make_task(),
            {TARGET: "VALUE = 1\n"},
        )


def test_invalid_json_is_rejected():
    worker = DevelopmentWorkerAI(FakeModel("not json"))

    with pytest.raises(DevelopmentWorkerAIError):
        worker.generate_changes(
            make_task(),
            {TARGET: "VALUE = 1\n"},
        )


def test_provider_failure_is_reported():
    class BrokenModel:
        def generate(self, prompt):
            raise RuntimeError("provider unavailable")

    worker = DevelopmentWorkerAI(BrokenModel())

    with pytest.raises(DevelopmentWorkerAIError):
        worker.generate_changes(
            make_task(),
            {TARGET: "VALUE = 1\n"},
        )
