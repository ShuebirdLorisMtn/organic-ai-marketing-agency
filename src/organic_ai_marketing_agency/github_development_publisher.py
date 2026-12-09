
"""Publish an approved development proposal as a GitHub feature branch and PR.

This module never commits to main, merges, or deploys.
It only publishes explicitly supplied, validated file changes.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request

from .development_worker import (
    DevelopmentTask,
    validate_branch_name,
    validate_repository_path,
)
from .development_worker_ai import (
    GeneratedChangeSet,
    MAX_SOURCE_FILE_BYTES,
)


API_ROOT = "https://api.github.com"
BASE_BRANCH = "main"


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
                raw = response.read(5_000_001)

                if len(raw) > 5_000_000:
                    raise GitHubDevelopmentPublisherError(
                        "GitHub returned an oversized response."
                    )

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

    def publish(
        self,
        task: DevelopmentTask,
        change_set: GeneratedChangeSet,
    ) -> dict:
        """Create a feature branch and open a pull request for review."""

        if change_set.task_id != task.task_id:
            raise GitHubDevelopmentPublisherError(
                "Proposal task ID does not match the authorized task."
            )

        authorized = set(task.target_files)

        if not change_set.changes:
            raise GitHubDevelopmentPublisherError(
                "The proposal contains no changes."
            )

        paths = set()

        for change in change_set.changes:
            path = validate_repository_path(change.path)

            if path not in authorized:
                raise GitHubDevelopmentPublisherError(
                    "The proposal contains an unauthorized file."
                )

            if path in paths:
                raise GitHubDevelopmentPublisherError(
                    "The proposal contains duplicate file paths."
                )

            if len(change.content.encode("utf-8")) > MAX_SOURCE_FILE_BYTES:
                raise GitHubDevelopmentPublisherError(
                    "A proposed file exceeds the size limit."
                )

            paths.add(path)

        branch = validate_branch_name(
            f"feature/ai-development-{task.task_id.lower()}"
        )

        # Read main; all new Git objects are based on this commit.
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

        tree_entries = []

        for change in change_set.changes:
            blob = self._request(
                "POST",
                "/git/blobs",
                {
                    "content": change.content,
                    "encoding": "utf-8",
                },
            )

            tree_entries.append({
                "path": change.path,
                "mode": "100644",
                "type": "blob",
                "sha": blob["sha"],
            })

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

        # Create a new feature branch only. Never update main.
        self._request(
            "POST",
            "/git/refs",
            {
                "ref": f"refs/heads/{branch}",
                "sha": commit["sha"],
            },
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
        }
