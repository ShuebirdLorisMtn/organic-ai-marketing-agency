
"""Disposable source-only workspaces for controlled development tasks.

This separates development files from the live application and product data.
It is not an operating-system sandbox and must not be used as one.
"""

from __future__ import annotations

import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .development_worker import validate_repository_path


PACKAGE_PATH = Path("src/organic_ai_marketing_agency")
MAX_FILE_BYTES = 1_000_000


class DevelopmentWorkspaceError(RuntimeError):
    """Raised when a development workspace cannot be created or modified."""


@dataclass(slots=True)
class DevelopmentWorkspace:
    """A disposable copy of the agency source package."""

    path: Path
    allowed_files: frozenset[str]

    @classmethod
    def create(
        cls,
        repository_root: str | Path,
        workspace_parent: str | Path,
        allowed_files: list[str] | tuple[str, ...],
    ) -> "DevelopmentWorkspace":
        """Copy only the agency source package into a new temporary directory."""

        repository = Path(repository_root).resolve(strict=True)
        package_source = repository / PACKAGE_PATH

        if not package_source.is_dir():
            raise DevelopmentWorkspaceError(
                "The repository source package was not found."
            )

        normalized_files = frozenset(
            validate_repository_path(item) for item in allowed_files
        )

        # Reject symlinks anywhere in the copied source tree.
        for current, directories, files in __import__("os").walk(
            package_source,
            followlinks=False,
        ):
            current_path = Path(current)

            for name in directories + files:
                candidate = current_path / name
                if candidate.is_symlink():
                    raise DevelopmentWorkspaceError(
                        "Symlinks are not permitted in the source package."
                    )

        parent = Path(workspace_parent)
        parent.mkdir(parents=True, exist_ok=True)
        parent = parent.resolve(strict=True)

        if not parent.is_dir():
            raise DevelopmentWorkspaceError(
                "The workspace parent must be a directory."
            )

        temporary_path = Path(
            tempfile.mkdtemp(prefix="agency-development-", dir=parent)
        )

        try:
            destination = temporary_path / PACKAGE_PATH
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(package_source, destination, symlinks=True)

            return cls(
                path=temporary_path,
                allowed_files=normalized_files,
            )
        except Exception:
            shutil.rmtree(temporary_path, ignore_errors=True)
            raise

    def write_file(self, repository_path: str, content: str) -> Path:
        """Write one explicitly authorized file inside this workspace."""

        normalized = validate_repository_path(repository_path)

        if normalized not in self.allowed_files:
            raise DevelopmentWorkspaceError(
                "The file was not authorized as a task target."
            )

        if not isinstance(content, str):
            raise DevelopmentWorkspaceError("File content must be text.")

        encoded = content.encode("utf-8")
        if len(encoded) > MAX_FILE_BYTES:
            raise DevelopmentWorkspaceError(
                "The file exceeds the maximum permitted size."
            )

        workspace_root = self.path.resolve(strict=True)
        target = workspace_root / normalized

        # Reject symlinks in every existing path component.
        relative = Path(normalized)
        current = workspace_root

        for part in relative.parts:
            current = current / part
            if current.is_symlink():
                raise DevelopmentWorkspaceError(
                    "Symlink paths are not permitted."
                )

        target.parent.mkdir(parents=True, exist_ok=True)

        resolved_parent = target.parent.resolve(strict=True)
        try:
            resolved_parent.relative_to(workspace_root)
        except ValueError as exc:
            raise DevelopmentWorkspaceError(
                "The target escapes the development workspace."
            ) from exc

        if target.exists() and not target.is_file():
            raise DevelopmentWorkspaceError(
                "The target must be a regular file."
            )

        temporary_file = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=resolved_parent,
                prefix=".agency-write-",
                delete=False,
            ) as handle:
                temporary_file = Path(handle.name)
                handle.write(encoded)

            temporary_file.replace(target)
        finally:
            if temporary_file is not None:
                temporary_file.unlink(missing_ok=True)

        return target

    def cleanup(self) -> None:
        """Delete this disposable workspace."""

        if self.path.exists() and not self.path.is_symlink():
            shutil.rmtree(self.path)
