
from pathlib import Path
from types import SimpleNamespace

import pytest

from organic_ai_marketing_agency.development_worker import DevelopmentTask
from organic_ai_marketing_agency.development_worker_ai import (
    GeneratedChangeSet,
)
from organic_ai_marketing_agency.development_worker_controller import (
    AgencyDevelopmentWorker,
    DevelopmentControllerError,
)
from organic_ai_marketing_agency.leadership import AgentDirectory
from organic_ai_marketing_agency.security import Principal
from organic_ai_marketing_agency.storage import AgencyStorage


TARGET = "src/organic_ai_marketing_agency/example.py"


class FakePreparer:
    def prepare(self, repository_root, workspace_parent, task):
        change_set = GeneratedChangeSet(
            task_id=task.task_id,
            summary="Updated the example module.",
            changes=[
                {
                    "path": TARGET,
                    "content": "VALUE = 2\n",
                }
            ],
        )

        return SimpleNamespace(
            change_set=change_set,
            diff=(
                f"--- original/{TARGET}\n"
                f"+++ proposed/{TARGET}\n"
                "-VALUE = 1\n"
                "+VALUE = 2\n"
            ),
            cleanup=lambda: None,
        )


class FakePublisher:
    def __init__(self):
        self.calls = 0

    def publish(self, task, change_set):
        self.calls += 1
        return {
            "branch": "feature/test-development",
            "pull_request_number": 42,
            "pull_request_url": (
                "https://github.com/example/repository/pull/42"
            ),
            "base_branch": "main",
            "merged": False,
            "deployed": False,
        }


@pytest.fixture
def setup_worker(tmp_path):
    storage = AgencyStorage(tmp_path / "agency-data")
    directory = AgentDirectory()

    human = directory.register_leadership_actor(
        actor_id="agency:test-human",
        role="human_operator",
    )

    repository = tmp_path / "repository"
    repository.mkdir()

    publisher = FakePublisher()

    worker = AgencyDevelopmentWorker(
        storage=storage,
        directory=directory,
        repository_root=repository,
        workspace_parent=tmp_path / "workspaces",
        preparer=FakePreparer(),
        publisher=publisher,
    )

    return worker, storage, directory, human, publisher


def make_task():
    return DevelopmentTask(
        task_id="controller-test-001",
        request="Update the example module safely.",
        target_files=[TARGET],
    )


def test_submit_creates_pending_proposal_and_audit(setup_worker):
    worker, storage, _, human, _ = setup_worker

    result = worker.submit(human, make_task())

    assert result["status"] == "pending"
    assert result["task_id"] == "controller-test-001"
    assert result["diff"]
    assert len(result["diff_sha256"]) == 64

    pending = worker.list_pending(human)

    assert len(pending) == 1
    assert pending[0]["proposal_id"] == result["proposal_id"]

    events = storage.list_access_audit_events()

    assert any(
        event.action == "submit_development_proposal"
        for event in events
    )


def test_unregistered_or_non_human_cannot_submit(setup_worker):
    worker, _, directory, human, _ = setup_worker

    fake_human = Principal(
        actor_id="agency:fake-human",
        role="human_operator",
    )

    agent = directory.register_leadership_actor(
        actor_id="agency:test-manager",
        role="agency_manager",
    )

    with pytest.raises(PermissionError):
        worker.submit(fake_human, make_task())

    with pytest.raises(PermissionError):
        worker.submit(agent, make_task())


def test_review_rejects_modified_diff_hash(setup_worker):
    worker, _, _, human, _ = setup_worker

    proposal = worker.submit(human, make_task())

    with pytest.raises(DevelopmentControllerError):
        worker.review(
            human,
            proposal["proposal_id"],
            expected_diff_sha256="0" * 64,
            approved=True,
        )


def test_rejected_proposal_cannot_be_published(setup_worker):
    worker, _, _, human, publisher = setup_worker

    proposal = worker.submit(human, make_task())

    worker.review(
        human,
        proposal["proposal_id"],
        expected_diff_sha256=proposal["diff_sha256"],
        approved=False,
    )

    with pytest.raises(DevelopmentControllerError):
        worker.publish(human, proposal["proposal_id"])

    assert publisher.calls == 0


def test_approved_proposal_publishes_once(setup_worker):
    worker, _, _, human, publisher = setup_worker

    proposal = worker.submit(human, make_task())

    worker.review(
        human,
        proposal["proposal_id"],
        expected_diff_sha256=proposal["diff_sha256"],
        approved=True,
    )

    result = worker.publish(human, proposal["proposal_id"])

    assert result["status"] == "published"
    assert result["pull_request_number"] == 42
    assert result["merged"] is False
    assert result["deployed"] is False
    assert publisher.calls == 1

    with pytest.raises(DevelopmentControllerError):
        worker.publish(human, proposal["proposal_id"])

    assert publisher.calls == 1


def test_publication_failure_is_marked_uncertain(setup_worker):
    worker, _, _, human, _ = setup_worker

    class BrokenPublisher:
        def publish(self, task, change_set):
            raise RuntimeError("Simulated GitHub failure")

    worker.publisher = BrokenPublisher()

    proposal = worker.submit(human, make_task())

    worker.review(
        human,
        proposal["proposal_id"],
        expected_diff_sha256=proposal["diff_sha256"],
        approved=True,
    )

    with pytest.raises(RuntimeError):
        worker.publish(human, proposal["proposal_id"])

    with worker._connect() as connection:
        row = connection.execute(
            """
            SELECT status
            FROM development_proposals
            WHERE proposal_id = ?
            """,
            (proposal["proposal_id"],),
        ).fetchone()

    assert row["status"] == "publication_uncertain"
