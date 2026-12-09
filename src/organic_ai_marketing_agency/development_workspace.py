"""Disposable source-only workspaces for controlled development tasks.

This separates development files from the live application and product data.
It is not an operating-system sandbox and must not be used as one.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .development_worker import validate_repository_path
from .development_worker_ai import GeneratedFileChange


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
        """Copy only the agency source package (and pyproject.toml if present) into a temporary directory."""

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
        for current, directories, files in os.walk(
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

        pyproject_source = repository / "pyproject.toml"
        if pyproject_source.is_symlink():
            raise DevelopmentWorkspaceError(
                "Symlink pyproject.toml is not permitted."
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

            if pyproject_source.is_file():
                shutil.copy2(pyproject_source, temporary_path / "pyproject.toml")

            return cls(
                path=temporary_path,
                allowed_files=normalized_files,
            )
        except Exception:
            shutil.rmtree(temporary_path, ignore_errors=True)
            raise

    def _resolve_target(self, repository_path: str) -> tuple[str, Path, Path]:
        """Validate path authorization, symlink safety, and workspace containment."""
        normalized = validate_repository_path(repository_path)
        workspace_root = self.path.resolve(strict=True)
        target = workspace_root / normalized

        current = workspace_root
        for part in Path(normalized).parts:
            current = current / part
            if current.is_symlink():
                raise DevelopmentWorkspaceError(
                    "Symlink paths are not permitted."
                )

        return normalized, workspace_root, target

    def list_files(self) -> list[str]:
        """List all regular source files inside the workspace package tree."""
        workspace_root = self.path.resolve(strict=True)
        package_root = workspace_root / PACKAGE_PATH
        if not package_root.is_dir():
            return []

        entries: list[str] = []
        for current, directories, files in os.walk(package_root, followlinks=False):
            directories[:] = sorted(
                d for d in directories if d not in {"__pycache__", ".pytest_cache"}
            )
            current_path = Path(current)
            for name in sorted(files):
                candidate = current_path / name
                if candidate.is_symlink() or not candidate.is_file():
                    continue
                entries.append(candidate.relative_to(workspace_root).as_posix())
        return entries

    def read_file(self, repository_path: str) -> str:
        """Read a regular source file inside this workspace."""
        normalized, workspace_root, target = self._resolve_target(repository_path)

        try:
            resolved = target.resolve(strict=True)
            resolved.relative_to(workspace_root)
        except (OSError, ValueError) as exc:
            raise DevelopmentWorkspaceError(
                f"Workspace file could not be resolved: {normalized}"
            ) from exc

        if not resolved.is_file():
            raise DevelopmentWorkspaceError(
                f"Target is not a regular file: {normalized}"
            )

        if resolved.stat().st_size > MAX_FILE_BYTES:
            raise DevelopmentWorkspaceError(
                f"File exceeds the maximum permitted size: {normalized}"
            )

        try:
            return resolved.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise DevelopmentWorkspaceError(
                f"Workspace file could not be read: {normalized}"
            ) from exc

    def write_file(self, repository_path: str, content: str) -> Path:
        """Write one explicitly authorized file inside this workspace."""

        normalized, workspace_root, target = self._resolve_target(repository_path)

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

    def delete_file(self, repository_path: str) -> Path:
        """Delete one explicitly authorized regular file inside this workspace."""

        normalized, workspace_root, target = self._resolve_target(repository_path)

        if normalized not in self.allowed_files:
            raise DevelopmentWorkspaceError(
                "The file was not authorized as a task target."
            )

        try:
            resolved = target.resolve(strict=True)
            resolved.relative_to(workspace_root)
        except (OSError, ValueError) as exc:
            raise DevelopmentWorkspaceError(
                f"Target file does not exist or escapes workspace: {normalized}"
            ) from exc

        if not resolved.is_file():
            raise DevelopmentWorkspaceError(
                "Only regular files may be deleted."
            )

        resolved.unlink()
        return target

    def rename_file(
        self,
        old_path: str,
        new_path: str,
        content: str | None = None,
    ) -> Path:
        """Move or rename an authorized file inside this workspace."""

        norm_old, ws_root, src = self._resolve_target(old_path)
        norm_new, _, dst = self._resolve_target(new_path)

        if norm_old not in self.allowed_files or norm_new not in self.allowed_files:
            raise DevelopmentWorkspaceError(
                "Both source and destination files must be authorized targets."
            )

        if norm_old == norm_new:
            raise DevelopmentWorkspaceError(
                "Rename destination must differ from source path."
            )

        try:
            resolved_src = src.resolve(strict=True)
            resolved_src.relative_to(ws_root)
        except (OSError, ValueError) as exc:
            raise DevelopmentWorkspaceError(
                f"Source file does not exist or escapes workspace: {norm_old}"
            ) from exc

        if not resolved_src.is_file():
            raise DevelopmentWorkspaceError(
                "Only regular files may be renamed."
            )

        if dst.exists():
            raise DevelopmentWorkspaceError(
                f"Rename destination already exists: {norm_new}"
            )

        dst.parent.mkdir(parents=True, exist_ok=True)
        resolved_dst_parent = dst.parent.resolve(strict=True)
        try:
            resolved_dst_parent.relative_to(ws_root)
        except ValueError as exc:
            raise DevelopmentWorkspaceError(
                "Destination escapes the development workspace."
            ) from exc

        if content is not None:
            self.write_file(norm_new, content)
            resolved_src.unlink()
        else:
            shutil.move(str(resolved_src), str(dst))

        return dst

    def apply_change(self, change: GeneratedFileChange) -> Path | None:
        """Apply a validated create, edit, delete, or rename operation."""
        if change.operation in {"create", "edit"}:
            assert change.content is not None
            return self.write_file(change.path, change.content)
        if change.operation == "delete":
            return self.delete_file(change.path)
        if change.operation == "rename":
            assert change.new_path is not None
            return self.rename_file(
                change.path,
                change.new_path,
                content=change.content,
            )
        raise DevelopmentWorkspaceError(
            f"Unsupported file operation: {change.operation}"
        )

    def cleanup(self) -> None:
        """Delete this disposable workspace."""

        if self.path.exists() and not self.path.is_symlink():
            shutil.rmtree(self.path)
