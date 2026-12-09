"""Publish an approved development proposal as a GitHub feature branch and PR.

This module never commits to main, merges, or deploys.
It supports create, edit, delete, and rename file operations for explicitly
supplied, validated changes.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from urllib.parse import quote

from .development_worker import (
    DevelopmentTask,
    validate_branch_name,
    validate_repository_path,
)
from .development_worker_ai import (
    GeneratedChangeSet,
    GeneratedFileChange,
    MAX_SOURCE_FILE_BYTES,
)


API_ROOT = "https://api.github.com"
BASE_BRANCH = "main"
MAX_RESPONSE_BYTES = 5_000_000


class GitHubDevelopmentPublisherError(RuntimeError):
    """Raised when a GitHub development publication fails."""


class GitHubDevelopmentPublisher:
    """Create a feature branch and pull request for an approved proposal."""

    def __init__(
        self,
        repository: str,
        token: str | None = None,
        timeout_seconds: int = 30,
    ) -> None:
        if not isinstance(repository, str) or not re.fullmatch(
            r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+",
            repository,
        ):
            raise ValueError("Repository must use owner/name format.")

        self.repository = repository
        self.token = (
            token
            or os.environ.get("AGENCY_GITHUB_TOKEN")
            or os.environ.get("GITHUB_TOKEN")
        )

        if not self.token:
            raise GitHubDevelopmentPublisherError(
                "The GitHub token is not configured."
            )

        if not 1 <= timeout_seconds <= 120:
            raise ValueError("Timeout must be between 1 and 120 seconds.")

        self.timeout_seconds = timeout_seconds
        self.base_url = f"{API_ROOT}/repos/{repository}"

    def _request(self, method: str, endpoint: str, payload=None):
        """Make one authenticated GitHub API request."""

        data = None
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {self.token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "Organic-AI-Marketing-Agency",
        }

        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"

        request = urllib.request.Request(
            f"{self.base_url}{endpoint}",
            data=data,
            headers=headers,
            method=method,
        )

        try:
            with urllib.request.urlopen(
                request,
                timeout=self.timeout_seconds,
            ) as response:
                raw = response.read(MAX_RESPONSE_BYTES + 1)

                if len(raw) > MAX_RESPONSE_BYTES:
                    raise GitHubDevelopmentPublisherError(
                        "GitHub returned an oversized response."
                    )

                if not raw:
                    return {}

                return json.loads(raw.decode("utf-8"))

        except urllib.error.HTTPError as exc:
            raise GitHubDevelopmentPublisherError(
                f"GitHub rejected the operation (HTTP {exc.code})."
            ) from exc
        except urllib.error.URLError as exc:
            raise GitHubDevelopmentPublisherError(
                "GitHub could not be reached."
            ) from exc
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise GitHubDevelopmentPublisherError(
                "GitHub returned an invalid response."
            ) from exc

    @staticmethod
    def _validate_change_set(
        task: DevelopmentTask,
        change_set: GeneratedChangeSet,
    ) -> list[GeneratedFileChange]:
        """Validate all proposed changes before contacting GitHub."""

        if change_set.task_id != task.task_id:
            raise GitHubDevelopmentPublisherError(
                "Proposal task ID does not match the authorized task."
            )

        if not change_set.changes:
            raise GitHubDevelopmentPublisherError(
                "The proposal contains no changes."
            )

        authorized = set(task.target_files)
        seen: set[str] = set()
        validated_changes: list[GeneratedFileChange] = []

        for change in change_set.changes:
            op = getattr(change, "operation", "edit")
            new_path = getattr(change, "new_path", None)

            try:
                path = validate_repository_path(change.path)
                norm_new = (
                    validate_repository_path(new_path)
                    if new_path is not None
                    else None
                )
            except ValueError as exc:
                raise GitHubDevelopmentPublisherError(
                    "The proposal contains an invalid repository path."
                ) from exc

            if path not in authorized:
                raise GitHubDevelopmentPublisherError(
                    "The proposal contains an unauthorized file."
                )

            if path in seen:
                raise GitHubDevelopmentPublisherError(
                    "The proposal contains duplicate file paths."
                )
            seen.add(path)

            if op == "rename":
                if norm_new is None or norm_new not in authorized:
                    raise GitHubDevelopmentPublisherError(
                        "Rename destination is missing or unauthorized."
                    )
                if norm_new in seen:
                    raise GitHubDevelopmentPublisherError(
                        "The proposal contains duplicate destination paths."
                    )
                seen.add(norm_new)

            if op in {"create", "edit"}:
                if not isinstance(change.content, str):
                    raise GitHubDevelopmentPublisherError(
                        "A proposed file does not contain text."
                    )
                if len(change.content.encode("utf-8")) > MAX_SOURCE_FILE_BYTES:
                    raise GitHubDevelopmentPublisherError(
                        "A proposed file exceeds the size limit."
                    )
            elif op == "rename" and change.content is not None:
                if not isinstance(change.content, str):
                    raise GitHubDevelopmentPublisherError(
                        "A renamed file content must be text."
                    )
                if len(change.content.encode("utf-8")) > MAX_SOURCE_FILE_BYTES:
                    raise GitHubDevelopmentPublisherError(
                        "A proposed file exceeds the size limit."
                    )

            validated_changes.append(change)

        return validated_changes

    def _get_existing_blob_sha(self, path: str, base_sha: str) -> str:
        """Fetch an existing file blob SHA on base_sha for pure renames."""
        encoded_path = quote(path, safe="/")
        content_obj = self._request(
            "GET",
            f"/contents/{encoded_path}?ref={base_sha}",
        )
        sha = content_obj.get("sha")
        if not isinstance(sha, str) or not sha:
            raise GitHubDevelopmentPublisherError(
                f"Could not resolve existing blob SHA for rename source: {path}"
            )
        return sha

    def publish(
        self,
        task: DevelopmentTask,
        change_set: GeneratedChangeSet,
        *,
        branch_name: str | None = None,
        test_summary: str | None = None,
    ) -> dict:
        """Create a feature branch and open a pull request for review."""

        changes = self._validate_change_set(task, change_set)

        branch = validate_branch_name(
            branch_name or f"feature/ai-development-{task.task_id.lower()}"
        )

        base_ref = self._request(
            "GET",
            f"/git/ref/heads/{BASE_BRANCH}",
        )
        base_sha = base_ref["object"]["sha"]

        base_commit = self._request(
            "GET",
            f"/git/commits/{base_sha}",
        )
        base_tree = base_commit["tree"]["sha"]

        tree_entries: list[dict] = []
        op_lines: list[str] = []

        for change in changes:
            op = getattr(change, "operation", "edit")

            if op in {"create", "edit"}:
                blob = self._request(
                    "POST",
                    "/git/blobs",
                    {
                        "content": change.content,
                        "encoding": "utf-8",
                    },
                )
                tree_entries.append(
                    {
                        "path": change.path,
                        "mode": "100644",
                        "type": "blob",
                        "sha": blob["sha"],
                    }
                )
                op_lines.append(f"- `{op}` `{change.path}`")

            elif op == "delete":
                tree_entries.append(
                    {
                        "path": change.path,
                        "mode": "100644",
                        "type": "blob",
                        "sha": None,
                    }
                )
                op_lines.append(f"- `delete` `{change.path}`")

            elif op == "rename":
                assert change.new_path is not None
                if change.content is not None:
                    blob = self._request(
                        "POST",
                        "/git/blobs",
                        {
                            "content": change.content,
                            "encoding": "utf-8",
                        },
                    )
                    target_sha = blob["sha"]
                else:
                    target_sha = self._get_existing_blob_sha(change.path, base_sha)

                tree_entries.append(
                    {
                        "path": change.path,
                        "mode": "100644",
                        "type": "blob",
                        "sha": None,
                    }
                )
                tree_entries.append(
                    {
                        "path": change.new_path,
                        "mode": "100644",
                        "type": "blob",
                        "sha": target_sha,
                    }
                )
                op_lines.append(f"- `rename` `{change.path}` -> `{change.new_path}`")

        new_tree = self._request(
            "POST",
            "/git/trees",
            {
                "base_tree": base_tree,
                "tree": tree_entries,
            },
        )

        commit = self._request(
            "POST",
            "/git/commits",
            {
                "message": (
                    f"Propose AI development changes: {task.task_id}"
                ),
                "tree": new_tree["sha"],
                "parents": [base_sha],
            },
        )

        self._request(
            "POST",
            "/git/refs",
            {
                "ref": f"refs/heads/{branch}",
                "sha": commit["sha"],
            },
        )

        ops_block = "\n".join(op_lines)
        verification_section = (
            f"\n### Automated Verification\n{test_summary}\n"
            if test_summary
            else ""
        )

        pull_request = self._request(
            "POST",
            "/pulls",
            {
                "title": f"AI development proposal: {task.task_id}",
                "head": branch,
                "base": BASE_BRANCH,
                "body": (
                    "## AI-generated development proposal\n\n"
                    f"{change_set.summary}\n\n"
                    f"### File Operations\n{ops_block}\n"
                    f"{verification_section}\n"
                    "**Human review required.** "
                    "This pull request has not been approved, merged, "
                    "or deployed by the development worker.\n"
                ),
            },
        )

        return {
            "branch": branch,
            "pull_request_number": pull_request["number"],
            "pull_request_url": pull_request["html_url"],
            "base_branch": BASE_BRANCH,
            "merged": False,
            "deployed": False,
        }
