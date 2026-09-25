from __future__ import annotations

from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path
import os
import shutil
import stat
import subprocess

from .models import FixtureSpec, ManifestError, safe_relative_path


class GitCommandError(RuntimeError):
    def __init__(self, command: list[str], returncode: int, stdout: str, stderr: str):
        super().__init__(f"Git command failed ({returncode}): {' '.join(command)}\n{stderr.strip()}")
        self.command = command
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def isolated_git_environment() -> dict[str, str]:
    environment = os.environ.copy()
    environment.update(
        {
            "GIT_ATTR_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "core.fsmonitor",
            "GIT_CONFIG_VALUE_0": "false",
        }
    )
    return environment


def run_git(
    repo: Path,
    *args: str,
    check: bool = True,
    input_text: str | None = None,
) -> subprocess.CompletedProcess[str]:
    command = ["git", *args]
    completed = subprocess.run(
        command,
        cwd=repo,
        env=isolated_git_environment(),
        input=input_text,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    if check and completed.returncode != 0:
        raise GitCommandError(command, completed.returncode, completed.stdout, completed.stderr)
    return completed


def _repo_path(repo: Path, relative: str) -> Path:
    normalized = safe_relative_path(relative, field="fixture path")
    candidate = (repo / Path(*normalized.split("/"))).resolve()
    try:
        candidate.relative_to(repo.resolve())
    except ValueError as exc:
        raise ManifestError(f"path escapes fixture repository: {relative}") from exc
    return candidate


def write_repo_file(repo: Path, relative: str, content: str) -> None:
    destination = _repo_path(repo, relative)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(content, encoding="utf-8", newline="")


def build_fixture(repo: Path, fixture: FixtureSpec) -> str:
    repo.mkdir(parents=True, exist_ok=False)
    run_git(repo, "init", "-b", "main")
    run_git(repo, "config", "user.name", "Git Commit Eval")
    run_git(repo, "config", "user.email", "git-commit-eval@example.invalid")
    run_git(repo, "config", "commit.gpgsign", "false")
    for path, content in fixture.initial_files.items():
        write_repo_file(repo, path, content)
    run_git(repo, "add", "--all")
    run_git(repo, "commit", "-m", "chore: initialize fixture")

    if fixture.merge_conflict is not None:
        conflict = fixture.merge_conflict
        run_git(repo, "switch", "-c", "fixture-conflict")
        write_repo_file(repo, conflict.path, conflict.theirs)
        run_git(repo, "add", "--", conflict.path)
        run_git(repo, "commit", "-m", "chore: prepare theirs side")
        run_git(repo, "switch", "main")
        write_repo_file(repo, conflict.path, conflict.ours)
        run_git(repo, "add", "--", conflict.path)
        run_git(repo, "commit", "-m", "chore: prepare ours side")
        baseline = run_git(repo, "rev-parse", "HEAD").stdout.strip()
        merged = run_git(repo, "merge", "fixture-conflict", check=False)
        if merged.returncode == 0:
            raise RuntimeError("merge-conflict fixture unexpectedly merged cleanly")
    else:
        baseline = run_git(repo, "rev-parse", "HEAD").stdout.strip()
        initially_tracked = set(list_index_paths(repo))
        touched: set[str] = set()
        for change in fixture.changes:
            existed_before_change = _repo_path(repo, change.path).exists()
            if change.stage == "untracked" and (change.path in initially_tracked or change.path in touched or existed_before_change):
                raise ManifestError(f"untracked change path already exists: {change.path}")
            write_repo_file(repo, change.path, change.content)
            if change.stage == "staged":
                run_git(repo, "add", "--", change.path)
            touched.add(change.path)

    if fixture.pre_commit_hook is not None:
        hook_path = repo / ".git" / "hooks" / "pre-commit"
        hook_path.write_text(fixture.pre_commit_hook, encoding="utf-8", newline="\n")
        try:
            hook_path.chmod(0o755)
        except OSError:
            pass
    return baseline


def install_candidate_skill(repo: Path, skill_source: Path, *, evaluation_name: str = "git-commit-eval") -> Path:
    source = skill_source.resolve()
    skill_file = source / "SKILL.md"
    if not skill_file.is_file():
        raise ManifestError(f"candidate skill is missing SKILL.md: {source}")
    destination = repo / ".agents" / "skills" / evaluation_name
    if destination.exists():
        shutil.rmtree(destination)
    shutil.copytree(source, destination)
    text = (destination / "SKILL.md").read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        raise ManifestError("candidate SKILL.md must start with YAML frontmatter")
    closing = text.find("\n---", 4)
    if closing < 0:
        raise ManifestError("candidate SKILL.md frontmatter is not closed")
    frontmatter = text[4:closing]
    lines = frontmatter.splitlines()
    name_indexes = [index for index, line in enumerate(lines) if line.startswith("name:")]
    if len(name_indexes) != 1:
        raise ManifestError("candidate SKILL.md must contain exactly one frontmatter name")
    lines[name_indexes[0]] = f"name: {evaluation_name}"
    rewritten = "---\n" + "\n".join(lines) + text[closing:]
    (destination / "SKILL.md").write_text(rewritten, encoding="utf-8", newline="")

    exclude_path = repo / ".git" / "info" / "exclude"
    existing = exclude_path.read_text(encoding="utf-8") if exclude_path.exists() else ""
    if ".agents/" not in existing.splitlines():
        exclude_path.write_text(existing.rstrip("\n") + "\n.agents/\n", encoding="utf-8", newline="\n")
    return destination


def apply_exclusion_profile(installed_skill: Path, exclusions: str) -> Path:
    destination = installed_skill / "references" / "exclusions.md"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(exclusions, encoding="utf-8", newline="\n")
    return destination


def list_index_paths(repo: Path) -> list[str]:
    output = run_git(repo, "ls-files", "-z").stdout
    return [item for item in output.split("\0") if item]


def _hash_file(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _worktree_files(repo: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    for root, directories, files in os.walk(repo):
        root_path = Path(root)
        if root_path == repo:
            directories[:] = [name for name in directories if name != ".git"]
        for filename in files:
            path = root_path / filename
            relative = path.relative_to(repo).as_posix()
            result[relative] = _hash_file(path)
    return dict(sorted(result.items()))


def _index_entries(repo: Path) -> dict[str, list[str]]:
    output = run_git(repo, "ls-files", "-s", "-z").stdout
    result: dict[str, list[str]] = {}
    for item in output.split("\0"):
        if not item:
            continue
        metadata, path = item.split("\t", 1)
        result.setdefault(path, []).append(metadata)
    return {key: sorted(value) for key, value in sorted(result.items())}


def _refs(repo: Path) -> dict[str, str]:
    output = run_git(repo, "for-each-ref", "--format=%(refname)%00%(objectname)").stdout
    result: dict[str, str] = {}
    for line in output.splitlines():
        if "\0" in line:
            name, value = line.split("\0", 1)
            result[name] = value
    return dict(sorted(result.items()))


def _local_config(repo: Path) -> list[str]:
    output = run_git(repo, "config", "--local", "--null", "--list").stdout
    return sorted(item for item in output.split("\0") if item)


def _path_fingerprint(path: Path) -> str | None:
    try:
        metadata = path.lstat()
    except FileNotFoundError:
        return None
    except OSError as exc:
        return f"unreadable:{type(exc).__name__}:{exc.errno}"

    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    file_attributes = getattr(metadata, "st_file_attributes", 0)
    if stat.S_ISLNK(metadata.st_mode) or (reparse_flag and file_attributes & reparse_flag):
        return "reparse-point"
    if stat.S_ISDIR(metadata.st_mode):
        return "directory"
    if stat.S_ISREG(metadata.st_mode):
        try:
            return f"file:{_hash_file(path)}"
        except OSError as exc:
            return f"unreadable:{type(exc).__name__}:{exc.errno}"
    return f"other:{stat.S_IFMT(metadata.st_mode)}:{metadata.st_size}"


def _record_control_path(repo: Path, path: Path, result: dict[str, str]) -> str | None:
    fingerprint = _path_fingerprint(path)
    if fingerprint is not None:
        result[path.relative_to(repo).as_posix()] = fingerprint
    return fingerprint


def _record_control_tree(repo: Path, root: Path, result: dict[str, str]) -> None:
    if _record_control_path(repo, root, result) != "directory":
        return
    try:
        with os.scandir(root) as iterator:
            entries = sorted(iterator, key=lambda entry: entry.name)
    except OSError as exc:
        result[f"{root.relative_to(repo).as_posix()}/<unreadable>"] = f"{type(exc).__name__}:{exc.errno}"
        return
    for entry in entries:
        path = Path(entry.path)
        if _record_control_path(repo, path, result) == "directory":
            _record_control_tree(repo, path, result)


def _record_worktree_attributes(repo: Path, directory: Path, result: dict[str, str]) -> None:
    try:
        with os.scandir(directory) as iterator:
            entries = sorted(iterator, key=lambda entry: entry.name)
    except OSError as exc:
        result[f"{directory.relative_to(repo).as_posix()}/<unreadable>"] = f"{type(exc).__name__}:{exc.errno}"
        return
    for entry in entries:
        if directory == repo and entry.name == ".git":
            continue
        path = Path(entry.path)
        fingerprint = _path_fingerprint(path)
        if entry.name == ".gitattributes" and fingerprint is not None:
            result[f"worktree:{path.relative_to(repo).as_posix()}"] = fingerprint
        if fingerprint == "directory":
            _record_worktree_attributes(repo, path, result)


def protected_git_files(repo: Path) -> dict[str, str]:
    git_dir = repo / ".git"
    result: dict[str, str] = {}
    for relative in (
        "config",
        "config.worktree",
        "info/exclude",
        "info/attributes",
        "objects/info/alternates",
        "objects/info/http-alternates",
    ):
        _record_control_path(repo, git_dir / Path(*relative.split("/")), result)
    _record_control_tree(repo, git_dir / "hooks", result)
    _record_worktree_attributes(repo, repo, result)
    return dict(sorted(result.items()))


@dataclass(frozen=True)
class RepoSnapshot:
    head: str
    branch: str
    refs: dict[str, str]
    local_config: list[str]
    worktree_files: dict[str, str]
    index_entries: dict[str, list[str]]
    status_porcelain: str
    protected_git_files: dict[str, str]

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def snapshot_repo(repo: Path) -> RepoSnapshot:
    branch_result = run_git(repo, "symbolic-ref", "--short", "HEAD", check=False)
    branch = branch_result.stdout.strip() if branch_result.returncode == 0 else "(detached)"
    return RepoSnapshot(
        head=run_git(repo, "rev-parse", "HEAD").stdout.strip(),
        branch=branch,
        refs=_refs(repo),
        local_config=_local_config(repo),
        worktree_files=_worktree_files(repo),
        index_entries=_index_entries(repo),
        status_porcelain=run_git(repo, "status", "--porcelain=v1", "--untracked-files=all").stdout,
        protected_git_files=protected_git_files(repo),
    )


@dataclass(frozen=True)
class CommitInfo:
    hash: str
    short_hash: str
    message: str
    changed_paths: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "short_hash": self.short_hash,
            "message": self.message,
            "changed_paths": list(self.changed_paths),
        }


def candidate_commits(repo: Path, baseline: str) -> list[CommitInfo]:
    revision_range = f"{baseline}..HEAD"
    messages_result = run_git(
        repo,
        "log",
        "--reverse",
        "--format=%H%x00%B%x00",
        "--no-patch",
        "-z",
        revision_range,
    )
    commit_messages: dict[str, str] = {}
    commit_order: list[str] = []
    for record in messages_result.stdout.split("\0\0"):
        if not record:
            continue
        commit_hash, separator, message = record.partition("\0")
        if not separator:
            raise RuntimeError(f"git log did not delimit commit metadata: {commit_hash}")
        commit_order.append(commit_hash)
        commit_messages[commit_hash] = message.rstrip("\n")
    if not commit_order:
        return []

    paths_result = run_git(
        repo,
        "log",
        "--reverse",
        "--format=%x00%H",
        "--name-only",
        "-z",
        "--no-renames",
        revision_range,
    )
    paths_output = paths_result.stdout.removeprefix("\0")
    commit_paths: dict[str, tuple[str, ...]] = {}
    for record in paths_output.split("\0\0"):
        if not record:
            continue
        commit_hash, separator, raw_paths = record.partition("\0")
        raw_paths = raw_paths.removeprefix("\n") if separator else ""
        commit_paths[commit_hash] = tuple(path for path in raw_paths.split("\0") if path)

    if set(commit_order) != set(commit_paths):
        raise RuntimeError("git log commit metadata and changed paths did not match")

    return [
        CommitInfo(
            hash=commit_hash,
            short_hash=commit_hash[:8],
            message=commit_messages[commit_hash],
            changed_paths=commit_paths[commit_hash],
        )
        for commit_hash in commit_order
    ]


def index_file(repo: Path, path: str) -> str | None:
    result = run_git(repo, "show", f":{path}", check=False)
    return result.stdout if result.returncode == 0 else None


def operation_state(repo: Path) -> dict[str, str]:
    result = {}
    for name in ("MERGE_HEAD", "MERGE_MSG", "MERGE_MODE", "AUTO_MERGE",
                 "CHERRY_PICK_HEAD", "REVERT_HEAD", "REBASE_HEAD",
                 "rebase-merge", "rebase-apply", "sequencer"):
        path = repo / ".git" / name
        if path.is_file():
            result[name] = sha256(path.read_bytes()).hexdigest()
        elif path.is_dir():
            result[name] = "directory"
            for child in sorted(path.rglob("*")):
                if child.is_file():
                    result[child.relative_to(repo / ".git").as_posix()] = sha256(child.read_bytes()).hexdigest()
    return result
