
from pathlib import Path

import pytest

from organic_ai_marketing_agency.development_workspace import (
    DevelopmentWorkspace,
    DevelopmentWorkspaceError,
)


def make_repository(tmp_path: Path) -> Path:
    package = tmp_path / "repository" / "src" / "organic_ai_marketing_agency"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "example.py").write_text("VALUE = 1\n", encoding="utf-8")
    return package.parents[2]


def test_workspace_copies_only_source_package(tmp_path):
    repository = make_repository(tmp_path)
    (repository / "private-data").mkdir()
    (repository / "private-data" / "secret.txt").write_text("private")

    workspace = DevelopmentWorkspace.create(
        repository,
        tmp_path / "workspaces",
        ["src/organic_ai_marketing_agency/example.py"],
    )

    assert (
        workspace.path
        / "src/organic_ai_marketing_agency/example.py"
    ).read_text(encoding="utf-8") == "VALUE = 1\n"

    assert not (workspace.path / "private-data").exists()


def test_workspace_writes_only_authorized_files(tmp_path):
    repository = make_repository(tmp_path)
    workspace = DevelopmentWorkspace.create(
        repository,
        tmp_path / "workspaces",
        ["src/organic_ai_marketing_agency/example.py"],
    )

    target = workspace.write_file(
        "src/organic_ai_marketing_agency/example.py",
        "VALUE = 2\n",
    )

    assert target.read_text(encoding="utf-8") == "VALUE = 2\n"


def test_workspace_rejects_unauthorized_target(tmp_path):
    repository = make_repository(tmp_path)
    workspace = DevelopmentWorkspace.create(
        repository,
        tmp_path / "workspaces",
        [],
    )

    with pytest.raises(DevelopmentWorkspaceError):
        workspace.write_file(
            "src/organic_ai_marketing_agency/example.py",
            "VALUE = 3\n",
        )


def test_workspace_rejects_symlink_in_source(tmp_path):
    repository = make_repository(tmp_path)
    package = repository / "src" / "organic_ai_marketing_agency"
    outside = tmp_path / "outside.txt"
    outside.write_text("outside", encoding="utf-8")
    (package / "linked.txt").symlink_to(outside)

    with pytest.raises(DevelopmentWorkspaceError):
        DevelopmentWorkspace.create(
            repository,
            tmp_path / "workspaces",
            [],
        )


def test_workspace_cleanup_removes_workspace(tmp_path):
    repository = make_repository(tmp_path)
    workspace = DevelopmentWorkspace.create(
        repository,
        tmp_path / "workspaces",
        [],
    )

    workspace_path = workspace.path
    workspace.cleanup()

    assert not workspace_path.exists()
