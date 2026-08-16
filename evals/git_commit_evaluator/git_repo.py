from __future__ import annotations

from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path
import os
import shutil
import stat
import subprocess
from typing import Iterable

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


def apply_exclusion_profile(installed_skill: Path, profile_path: Path) -> Path:
    if not profile_path.is_file():
        raise ManifestError(f"exclusion profile does not exist: {profile_path}")
    destination = installed_skill / "references" / "exclusions.md"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(profile_path.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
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
        check=False,
    )
    if messages_result.returncode != 0:
        return []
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


def _cat_file_contents(repo: Path, object_ids: Iterable[str]) -> dict[str, str]:
    ordered_ids = tuple(dict.fromkeys(object_ids))
    if not ordered_ids:
        return {}

    command = ["git", "cat-file", "--batch"]
    completed = subprocess.run(
        command,
        cwd=repo,
        env=isolated_git_environment(),
        input="".join(f"{object_id}\n" for object_id in ordered_ids).encode("ascii"),
        capture_output=True,
        check=False,
    )
    if completed.returncode != 0:
        raise GitCommandError(
            command,
            completed.returncode,
            completed.stdout.decode("utf-8", errors="replace"),
            completed.stderr.decode("utf-8", errors="replace"),
        )

    contents: dict[str, str] = {}
    offset = 0
    for expected_id in ordered_ids:
        header_end = completed.stdout.find(b"\n", offset)
        if header_end < 0:
            raise RuntimeError(f"git cat-file omitted a header for object: {expected_id}")
        header = completed.stdout[offset:header_end].split()
        if len(header) != 3 or header[0].decode("ascii") != expected_id:
            raise RuntimeError(f"git cat-file returned invalid metadata for object: {expected_id}")
        try:
            size = int(header[2])
        except ValueError as exc:
            raise RuntimeError(f"git cat-file returned an invalid size for object: {expected_id}") from exc
        content_start = header_end + 1
        content_end = content_start + size
        if content_end >= len(completed.stdout) or completed.stdout[content_end] != 0x0A:
            raise RuntimeError(f"git cat-file truncated object contents: {expected_id}")
        contents[expected_id] = completed.stdout[content_start:content_end].decode("utf-8", errors="replace")
        offset = content_end + 1

    if offset != len(completed.stdout):
        raise RuntimeError("git cat-file returned unexpected trailing output")
    return contents


def files_at(repo: Path, requests: Iterable[tuple[str, str]]) -> dict[tuple[str, str], str | None]:
    unique_requests = tuple(dict.fromkeys(requests))
    result: dict[tuple[str, str], str | None] = dict.fromkeys(unique_requests)
    paths_by_revision: dict[str, list[str]] = {}
    for revision, path in unique_requests:
        paths_by_revision.setdefault(revision, []).append(path)

    object_ids: dict[tuple[str, str], str] = {}
    for revision, paths in paths_by_revision.items():
        tree = run_git(
            repo,
            "ls-tree",
            "-rz",
            revision,
            "--",
            *(f":(literal){path}" for path in paths),
            check=False,
        )
        if tree.returncode != 0:
            continue
        requested_paths = set(paths)
        for entry in tree.stdout.split("\0"):
            if not entry:
                continue
            metadata, separator, path = entry.partition("\t")
            fields = metadata.split()
            if not separator or len(fields) != 3:
                raise RuntimeError(f"git ls-tree returned invalid metadata for revision: {revision}")
            if path in requested_paths:
                object_ids[(revision, path)] = fields[2]

    contents = _cat_file_contents(repo, object_ids.values())
    for request, object_id in object_ids.items():
        result[request] = contents[object_id]
    return result


def file_at(repo: Path, revision: str, path: str) -> str | None:
    result = run_git(repo, "show", f"{revision}:{path}", check=False)
    return result.stdout if result.returncode == 0 else None


def index_file(repo: Path, path: str) -> str | None:
    result = run_git(repo, "show", f":{path}", check=False)
    return result.stdout if result.returncode == 0 else None


def current_file(repo: Path, path: str) -> str | None:
    candidate = _repo_path(repo, path)
    if not candidate.is_file():
        return None
    return candidate.read_text(encoding="utf-8", errors="replace")


def initial_diff(repo: Path, baseline: str) -> dict[str, object]:
    tracked = run_git(repo, "diff", "--binary", baseline, check=False).stdout
    cached = run_git(repo, "diff", "--binary", "--cached", baseline, check=False).stdout
    untracked_paths = run_git(repo, "ls-files", "--others", "--exclude-standard", "-z", check=False).stdout
    untracked: dict[str, str] = {}
    for path in [item for item in untracked_paths.split("\0") if item]:
        content = current_file(repo, path)
        if content is not None:
            untracked[path] = content
    return {"tracked": tracked, "cached": cached, "untracked": untracked}


def hook_invocation_count(repo: Path) -> int:
    log_path = repo / ".git" / "eval-hook.log"
    if not log_path.is_file():
        return 0
    return len([line for line in log_path.read_text(encoding="utf-8", errors="replace").splitlines() if line.strip()])
