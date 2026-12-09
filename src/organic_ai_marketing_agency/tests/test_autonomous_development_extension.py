"""End-to-end tests for the extended autonomous development worker."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from organic_ai_marketing_agency.development_proposal import (
    DevelopmentProposalPreparer,
)
from organic_ai_marketing_agency.development_worker import (
    ALLOWED_TEST_COMMANDS,
    DevelopmentTask,
)
from organic_ai_marketing_agency.development_worker_ai import GeneratedChangeSet
from organic_ai_marketing_agency.development_worker_controller import (
    AgencyDevelopmentWorker,
    DevelopmentControllerError,
)
from organic_ai_marketing_agency.development_worker_service import (
    DevelopmentWorkerService,
)
from organic_ai_marketing_agency.development_workspace import DevelopmentWorkspace
from organic_ai_marketing_agency.github_development_publisher import (
    GitHubDevelopmentPublisher,
)
from organic_ai_marketing_agency.leadership import AgentDirectory
from organic_ai_marketing_agency.storage import AgencyStorage


def make_test_repository(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    pkg = repo / "src" / "organic_ai_marketing_agency"
    tests = pkg / "tests"
    tests.mkdir(parents=True)

    (repo / "pyproject.toml").write_text(
        '[project]\nname = "organic-ai-marketing-agency"\nversion = "0.1.0"\n'
        '[tool.pytest.ini_options]\ntestpaths = ["src/organic_ai_marketing_agency/tests"]\n'
        'pythonpath = ["src"]\n',
        encoding="utf-8",
    )
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "math_helper.py").write_text(
        "def add(a: int, b: int) -> int:\n    return a - b\n",
        encoding="utf-8",
    )
    (pkg / "obsolete.py").write_text("OLD = True\n", encoding="utf-8")
    (pkg / "old_name.py").write_text("LABEL = 'hello'\n", encoding="utf-8")
    (tests / "test_math_helper.py").write_text(
        "from organic_ai_marketing_agency.math_helper import add\n\n"
        "def test_add():\n    assert add(2, 3) == 5\n",
        encoding="utf-8",
    )
    return repo


class ScriptedAutonomousModel:
    """Simulates discovery -> broken initial patch -> test-driven repair."""

    def __init__(self, *, fix_on_repair: bool = True) -> None:
        self.fix_on_repair = fix_on_repair
        self.prompts: list[str] = []

    def generate(self, prompt: str) -> str:
        self.prompts.append(prompt)
        task_id = self._extract_task_id(prompt)

        if "REPOSITORY SOURCE INDEX" in prompt:
            return json.dumps(
                {
                    "task_id": task_id,
                    "reasoning": "Fix add(), add new_module.py, delete obsolete.py, rename old_name.py.",
                    "targets": [
                        {
                            "path": "src/organic_ai_marketing_agency/math_helper.py",
                            "operation": "edit",
                            "reason": "Fix addition logic",
                        },
                        {
                            "path": "src/organic_ai_marketing_agency/new_module.py",
                            "operation": "create",
                            "reason": "Add new helper module",
                        },
                        {
                            "path": "src/organic_ai_marketing_agency/obsolete.py",
                            "operation": "delete",
                            "reason": "Remove obsolete file",
                        },
                        {
                            "path": "src/organic_ai_marketing_agency/old_name.py",
                            "operation": "rename",
                            "new_path": "src/organic_ai_marketing_agency/new_name.py",
                            "reason": "Rename module to new_name.py",
                        },
                    ],
                }
            )

        if "AUTOMATED VALIDATION FAILED" in prompt and self.fix_on_repair:
            return json.dumps(
                {
                    "task_id": task_id,
                    "summary": "Repaired add() implementation after pytest failure.",
                    "changes": [
                        {
                            "operation": "edit",
                            "path": "src/organic_ai_marketing_agency/math_helper.py",
                            "content": "def add(a: int, b: int) -> int:\n    return a + b\n",
                        },
                        {
                            "operation": "create",
                            "path": "src/organic_ai_marketing_agency/new_module.py",
                            "content": "GREETING = 'ready'\n",
                        },
                        {
                            "operation": "delete",
                            "path": "src/organic_ai_marketing_agency/obsolete.py",
                        },
                        {
                            "operation": "rename",
                            "path": "src/organic_ai_marketing_agency/old_name.py",
                            "new_path": "src/organic_ai_marketing_agency/new_name.py",
                        },
                    ],
                }
            )

        return json.dumps(
            {
                "task_id": task_id,
                "summary": "Initial proposal with subtle bug in add().",
                "changes": [
                    {
                        "operation": "edit",
                        "path": "src/organic_ai_marketing_agency/math_helper.py",
                        "content": "def add(a: int, b: int) -> int:\n    return a * b\n",
                    },
                    {
                        "operation": "create",
                        "path": "src/organic_ai_marketing_agency/new_module.py",
                        "content": "GREETING = 'ready'\n",
                    },
                    {
                        "operation": "delete",
                        "path": "src/organic_ai_marketing_agency/obsolete.py",
                    },
                    {
                        "operation": "rename",
                        "path": "src/organic_ai_marketing_agency/old_name.py",
                        "new_path": "src/organic_ai_marketing_agency/new_name.py",
                    },
                ],
            }
        )

    @staticmethod
    def _extract_task_id(prompt: str) -> str:
        marker = "TASK ID:\n"
        start = prompt.index(marker) + len(marker)
        end = prompt.index("\n", start)
        return prompt[start:end].strip()


def test_workspace_supports_create_edit_delete_and_rename(tmp_path):
    repo = make_test_repository(tmp_path)
    ws = DevelopmentWorkspace.create(
        repo,
        tmp_path / "workspaces",
        [
            "src/organic_ai_marketing_agency/math_helper.py",
            "src/organic_ai_marketing_agency/new_module.py",
            "src/organic_ai_marketing_agency/obsolete.py",
            "src/organic_ai_marketing_agency/old_name.py",
            "src/organic_ai_marketing_agency/new_name.py",
        ],
    )

    try:
        assert (ws.path / "pyproject.toml").is_file()
        assert "src/organic_ai_marketing_agency/math_helper.py" in ws.list_files()

        ws.write_file(
            "src/organic_ai_marketing_agency/new_module.py",
            "CREATED = True\n",
        )
        assert ws.read_file("src/organic_ai_marketing_agency/new_module.py") == "CREATED = True\n"

        ws.delete_file("src/organic_ai_marketing_agency/obsolete.py")
        assert not (ws.path / "src/organic_ai_marketing_agency/obsolete.py").exists()

        ws.rename_file(
            "src/organic_ai_marketing_agency/old_name.py",
            "src/organic_ai_marketing_agency/new_name.py",
        )
        assert not (ws.path / "src/organic_ai_marketing_agency/old_name.py").exists()
        assert ws.read_file("src/organic_ai_marketing_agency/new_name.py") == "LABEL = 'hello'\n"
    finally:
        ws.cleanup()


def test_natural_language_intake_discovery_repair_persistence_and_github_pr(
    tmp_path,
    monkeypatch,
):
    repo = make_test_repository(tmp_path)
    storage = AgencyStorage(tmp_path / "agency-data")
    directory = AgentDirectory()
    human = directory.register_leadership_actor(
        actor_id="agency:human-operator",
        role="human_operator",
    )

    model = ScriptedAutonomousModel(fix_on_repair=True)
    preparer = DevelopmentProposalPreparer(
        service=DevelopmentWorkerService(model=model),
        verification_commands=(ALLOWED_TEST_COMMANDS[0],),
    )
    publisher = GitHubDevelopmentPublisher(
        repository="ShuebirdLorisMtn/organic-ai-marketing-agency",
        token="test-token",
    )

    github_calls = []

    def fake_request(method, endpoint, payload=None):
        github_calls.append((method, endpoint, payload))
        if endpoint == "/git/ref/heads/main":
            return {"object": {"sha": "base-sha"}}
        if endpoint == "/git/commits/base-sha":
            return {"tree": {"sha": "base-tree"}}
        if endpoint.startswith("/contents/"):
            return {"sha": "existing-old-name-sha"}
        if endpoint == "/git/blobs":
            return {"sha": f"blob-{len(github_calls)}"}
        if endpoint == "/git/trees":
            return {"sha": "new-tree-sha"}
        if endpoint == "/git/commits":
            return {"sha": "new-commit-sha"}
        if endpoint == "/git/refs":
            return {"ref": payload["ref"]}
        if endpoint == "/pulls":
            return {
                "number": 101,
                "html_url": "https://github.com/ShuebirdLorisMtn/organic-ai-marketing-agency/pull/101",
            }
        raise AssertionError(f"Unexpected endpoint: {endpoint}")

    monkeypatch.setattr(publisher, "_request", fake_request)

    worker = AgencyDevelopmentWorker(
        storage=storage,
        directory=directory,
        repository_root=repo,
        workspace_parent=tmp_path / "workspaces",
        preparer=preparer,
        publisher=publisher,
    )

    proposal = worker.submit_instruction(
        human,
        "Fix add() in math_helper, create new_module, delete obsolete, and rename old_name to new_name.",
        task_id="auto-fix-001",
    )

    assert proposal["status"] == "pending"
    assert proposal["tests_executed"] is True
    assert proposal["tests_passed"] is True
    assert proposal["repair_attempts"] == 1
    assert "return a + b" in proposal["diff"]
    assert "/dev/null" in proposal["diff"]

    # Original repository remains completely untouched
    assert "return a - b" in (
        repo / "src" / "organic_ai_marketing_agency" / "math_helper.py"
    ).read_text(encoding="utf-8")

    # Approve and publish once
    review_result = worker.review(
        human,
        proposal["proposal_id"],
        expected_diff_sha256=proposal["diff_sha256"],
        approved=True,
    )
    assert review_result["status"] == "approved"

    pub_result = worker.publish(human, proposal["proposal_id"])
    assert pub_result["status"] == "published"
    assert pub_result["pull_request_number"] == 101
    assert pub_result["merged"] is False

    # Verify GitHub tree contains create, edit, delete (sha=None), and rename
    tree_call = next(c for c in github_calls if c[1] == "/git/trees")
    tree_by_path = {entry["path"]: entry for entry in tree_call[2]["tree"]}
    assert tree_by_path["src/organic_ai_marketing_agency/math_helper.py"]["sha"] is not None
    assert tree_by_path["src/organic_ai_marketing_agency/new_module.py"]["sha"] is not None
    assert tree_by_path["src/organic_ai_marketing_agency/obsolete.py"]["sha"] is None
    assert tree_by_path["src/organic_ai_marketing_agency/old_name.py"]["sha"] is None
    assert (
        tree_by_path["src/organic_ai_marketing_agency/new_name.py"]["sha"]
        == "existing-old-name-sha"
    )

    # Persistent task history & progress survive restart
    restarted_worker = AgencyDevelopmentWorker(
        storage=storage,
        directory=directory,
        repository_root=repo,
        workspace_parent=tmp_path / "workspaces",
        preparer=preparer,
        publisher=publisher,
    )
    tasks = restarted_worker.list_tasks(human)
    assert len(tasks) == 1
    assert tasks[0]["status"] == "published"
    assert tasks[0]["repair_attempts"] == 1

    history = restarted_worker.get_task_history(human, "auto-fix-001")
    phases = [ev["phase"] for ev in history["events"]]
    assert "intake" in phases
    assert "discovering_files" in phases
    assert "repairing" in phases
    assert "validated" in phases
    assert "human_review" in phases
    assert "published" in phases


def test_failing_validation_blocks_human_approval(tmp_path):
    repo = make_test_repository(tmp_path)
    storage = AgencyStorage(tmp_path / "agency-data")
    directory = AgentDirectory()
    human = directory.register_leadership_actor(
        actor_id="agency:human-operator",
        role="human_operator",
    )

    model = ScriptedAutonomousModel(fix_on_repair=False)
    preparer = DevelopmentProposalPreparer(
        service=DevelopmentWorkerService(model=model),
        verification_commands=(ALLOWED_TEST_COMMANDS[0],),
    )

    worker = AgencyDevelopmentWorker(
        storage=storage,
        directory=directory,
        repository_root=repo,
        workspace_parent=tmp_path / "workspaces",
        preparer=preparer,
    )

    proposal = worker.submit_instruction(
        human,
        "Attempt fix without repair attempts.",
        task_id="failing-task-001",
        max_repair_attempts=0,
    )

    assert proposal["status"] == "validation_failed"
    assert proposal["tests_passed"] is False

    with pytest.raises(DevelopmentControllerError, match="failing validation"):
        worker.review(
            human,
            proposal["proposal_id"],
            expected_diff_sha256=proposal["diff_sha256"],
            approved=True,
        )

    # Rejecting a failed proposal is still allowed
    rejected = worker.review(
        human,
        proposal["proposal_id"],
        expected_diff_sha256=proposal["diff_sha256"],
        approved=False,
    )
    assert rejected["status"] == "rejected"
