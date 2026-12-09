
from organic_ai_marketing_agency.development_worker import DevelopmentTask
from organic_ai_marketing_agency.development_worker_ai import (
    GeneratedChangeSet,
)
from organic_ai_marketing_agency.github_development_publisher import (
    GitHubDevelopmentPublisher,
    GitHubDevelopmentPublisherError,
)


TARGET = "src/organic_ai_marketing_agency/example.py"


def make_task():
    return DevelopmentTask(
        task_id="publisher-test-001",
        request="Update the example module safely.",
        target_files=[TARGET],
    )


def make_change_set(path=TARGET):
    return GeneratedChangeSet(
        task_id="publisher-test-001",
        summary="Update the example value.",
        changes=[
            {
                "path": path,
                "content": "VALUE = 2\n",
            }
        ],
    )


def make_publisher():
    return GitHubDevelopmentPublisher(
        repository="owner/repository",
        token="test-token",
    )


def test_publish_creates_feature_branch_and_pull_request(monkeypatch):
    publisher = make_publisher()
    calls = []

    def fake_request(method, endpoint, payload=None):
        calls.append((method, endpoint, payload))

        if endpoint == "/git/ref/heads/main":
            return {"object": {"sha": "base-sha"}}

        if endpoint == "/git/commits/base-sha":
            return {"tree": {"sha": "base-tree"}}

        if endpoint == "/git/blobs":
            return {"sha": "blob-sha"}

        if endpoint == "/git/trees":
            return {"sha": "new-tree-sha"}

        if endpoint == "/git/commits":
            return {"sha": "new-commit-sha"}

        if endpoint == "/git/refs":
            return {"ref": payload["ref"]}

        if endpoint == "/pulls":
            return {
                "number": 42,
                "html_url": "https://github.com/owner/repository/pull/42",
            }

        raise AssertionError(f"Unexpected GitHub request: {endpoint}")

    monkeypatch.setattr(publisher, "_request", fake_request)

    result = publisher.publish(make_task(), make_change_set())

    assert result["branch"] == "feature/ai-development-publisher-test-001"
    assert result["pull_request_number"] == 42
    assert result["merged"] is False
    assert result["base_branch"] == "main"

    # The only ref created must be the feature branch.
    ref_calls = [
        call for call in calls
        if call[0] == "POST" and call[1] == "/git/refs"
    ]
    assert len(ref_calls) == 1
    assert ref_calls[0][2]["ref"].startswith("refs/heads/feature/")

    # The publisher must never update or merge main.
    assert not any(
        method in {"PATCH", "PUT", "DELETE"}
        and "main" in endpoint
        for method, endpoint, _ in calls
    )


def test_publish_rejects_task_id_mismatch():
    publisher = make_publisher()

    change_set = make_change_set()
    change_set.task_id = "different-task-001"

    try:
        publisher.publish(make_task(), change_set)
        assert False, "Expected task ID mismatch to be rejected."
    except GitHubDevelopmentPublisherError:
        pass


def test_publish_rejects_unauthorized_file():
    publisher = make_publisher()
    change_set = make_change_set(
        "src/organic_ai_marketing_agency/private.py"
    )

    # This path is syntactically permitted, but not authorized by the task.
    task = make_task()

    try:
        publisher.publish(task, change_set)
        assert False, "Expected unauthorized file to be rejected."
    except GitHubDevelopmentPublisherError:
        pass


def test_publish_rejects_empty_change_set():
    publisher = make_publisher()

    change_set = GeneratedChangeSet(
        task_id="publisher-test-001",
        summary="No changes.",
        changes=[],
    ) if False else None

    # Construct an empty proposal without relying on model validation.
    from unittest.mock import Mock

    change_set = Mock()
    change_set.task_id = "publisher-test-001"
    change_set.changes = []

    try:
        publisher.publish(make_task(), change_set)
        assert False, "Expected empty changes to be rejected."
    except GitHubDevelopmentPublisherError:
        pass
