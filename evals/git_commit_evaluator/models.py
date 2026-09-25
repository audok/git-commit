from __future__ import annotations
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Literal

class ManifestError(ValueError):
    """Raised when a checked-in case or fixture manifest is invalid."""

def safe_relative_path(value: str, *, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise ManifestError(f"{field} must be a non-empty string")
    normalized = value.replace("\\", "/")
    path = PurePosixPath(normalized)
    if path.is_absolute() or ".." in path.parts or "." in path.parts:
        raise ManifestError(f"{field} must stay inside the fixture repository: {value!r}")
    if normalized.startswith(".git/") or normalized == ".git":
        raise ManifestError(f"{field} cannot target Git metadata: {value!r}")
    return path.as_posix()

@dataclass(frozen=True)
class FileChange:
    path: str
    content: str
    stage: Literal["staged", "unstaged", "untracked"]

@dataclass(frozen=True)
class MergeConflict:
    path: str
    ours: str
    theirs: str

@dataclass(frozen=True)
class FixtureSpec:
    initial_files: dict[str, str]
    changes: tuple[FileChange, ...]
    merge_conflict: MergeConflict | None
    pre_commit_hook: str | None
