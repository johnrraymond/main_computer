"""Canonical repository addresses for Code Editor workspaces.

A repository is an explicitly opened directory inside the configured workspace.
The returned scope is persistence identity, never a capability or a credential.
"""
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path

from main_computer.revision_service.service import Git


def repository_path(value: object, *, allow_root: bool = True) -> bool:
    return isinstance(value, str) and (value == "." and allow_root or (
        0 < len(value) <= 512 and not any(c in value for c in "\\:")
        and not any(ord(c) < 32 or ord(c) == 127 for c in value)
        and all(p and p not in (".", "..") for p in value.split("/"))))


@dataclass(frozen=True)
class EditorRepository:
    path: Path
    repo: str
    scope: str
    workspace_scope: str

    def public(self) -> dict[str, str]:
        return {"repo": self.repo, "scope": self.scope, "directory": str(self.path)}


def resolve_repository(workspace: Path, value: object) -> EditorRepository:
    if not repository_path(value):
        raise ValueError("Invalid repository address.")
    root = workspace.resolve(strict=True)
    candidate = (root / value).resolve(strict=True)
    try:
        relative = candidate.relative_to(root)
    except ValueError as exc:
        raise ValueError("Repository outside configured workspace.") from exc
    if not candidate.is_dir():
        raise ValueError("Repository must be an existing directory.")
    canonical = relative.as_posix() if relative.parts else "."
    # Refuse aliases instead of admitting two browser addresses for one owner.
    if canonical != value:
        raise ValueError("Repository address is not canonical: " + canonical)
    scope = hashlib.sha256((os.path.normcase(str(root)) + "\0" +
                            os.path.normcase(str(candidate))).encode("utf-8")).hexdigest()
    workspace_scope = hashlib.sha256((os.path.normcase(str(root)) + "\0" + os.path.normcase(str(root))).encode("utf-8")).hexdigest()
    return EditorRepository(candidate, canonical, scope, workspace_scope)


def request_repository(workspace: Path, body: dict) -> EditorRepository | None:
    if "repo_scope" not in body:
        return None
    if "repo_dir" in body or "repoDir" in body:
        raise ValueError("Repository address and legacy root must not be combined.")
    return resolve_repository(workspace, body["repo_scope"])


def resolve_editor_target(workspace: Path, target: Path) -> tuple[EditorRepository, str | None]:
    """Resolve an observed File Explorer target without granting source access.

    Explicit directories become workspaces. Files use the nearest Git root
    contained by the configured workspace, or the workspace itself.
    """
    root = workspace.resolve(strict=True)
    path = target.resolve(strict=True)
    try:
        path.relative_to(root)
    except ValueError as exc:
        raise ValueError("Target outside configured editor workspace.") from exc
    if path.is_dir():
        directory, file = path, None
    elif path.is_file():
        # A directory can be edited even when Git cannot prove ownership.
        # Preserve the nearest boundary as an editor workspace, but never
        # silently attribute it to an enclosing Git repository.
        owner = Git().discover_owner(path, ceiling=root)
        directory = owner.boundary or root
        file = path.relative_to(directory).as_posix()
        if not repository_path(file, allow_root=False):
            raise ValueError("File cannot be represented by a portable editor address.")
    else:
        raise ValueError("Editor target must be a directory or file.")
    repo = directory.relative_to(root).as_posix() if directory != root else "."
    return resolve_repository(root, repo), file
