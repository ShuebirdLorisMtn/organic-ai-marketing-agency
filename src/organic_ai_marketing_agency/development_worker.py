
"""Publish an approved development proposal as a GitHub feature branch and PR.

This publisher never commits to main, merges, or deploys.
It creates a separate feature branch and opens a pull request for review.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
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
        self.owner = repository.split("/", 1)[0]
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
    ) -> list:
        """Validate every proposed file before making GitHub changes."""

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

        for change in change_set.changes:
            try:
                path = validate_repository_path(change.path)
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

            if not isinstance(change.content, str):
                raise GitHubDevelopmentPublisherError(
                    "A proposed file does not contain text."
                )

            if len(change.content.encode("utf-8")) > MAX_SOURCE_FILE_BYTES:
                raise GitHubDevelopmentPublisherError(
                    "A proposed file exceeds the size limit."
                )

            seen.add(path)

        return list(change_set.changes)

    def publish(
        self,
        task: DevelopmentTask,
        change_set: GeneratedChangeSet,
    ) -> dict:
        """Create a new feature branch and open a review pull request."""

        changes = self._validate_change_set(task, change_set)

        # A short deterministic branch name stays within GitHub's limits.
        # Existing branches are never overwritten or force-updated.
        import hashlib

        task_digest = hashlib.sha256(
            task.task_id.encode("utf-8")
        ).hexdigest()[:12]

        branch = validate_branch_name(
            f"feature/ai-dev-{task_digest}"
        )

        # Refuse to reuse an existing branch. This is deliberately fail-safe:
        # an interrupted publication must be inspected by a human.
        try:
            self._request(
                "GET",
                f"/git/ref/heads/{urllib.parse.quote(branch, safe='/')}",
            )
        except GitHubDevelopmentPublisherError as exc:
            if "HTTP 404" not in str(exc):
                raise
        else:
            raise GitHubDevelopmentPublisherError(
                "The development branch already exists. "
                "Inspect GitHub before attempting another publication."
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

        tree_entries = []

        for change in changes:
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

        # If this operation succeeds but a later operation fails, the
        # controller records an uncertain publication for human inspection.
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
                    "**Human review required.**\n\n"
                    "This pull request has not been merged or deployed. "
                    "Review the complete changes and run the repository "
                    "checks before considering a merge."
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
