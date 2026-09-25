"""Shared native Codex CLI invocation and execution metadata."""
from __future__ import annotations
from datetime import datetime, timezone
from pathlib import Path
import json
import os
import platform
import subprocess
import uuid
from .git_repo import isolated_git_environment

PROJECT_ROOT = Path(__file__).resolve().parent.parent
REPOSITORY_ROOT = PROJECT_ROOT.parent
DEFAULT_ARTIFACTS_DIR = PROJECT_ROOT / "results"
DEFAULT_MODEL = "gpt-6-sol"
DEFAULT_REASONING_EFFORT = "medium"
DEFAULT_REASONING_SUMMARY = "detailed"
REASONING_EFFORTS = ("none", "low", "medium", "high", "xhigh", "max")
MAX_REPEAT = 20

def utc_run_id() -> str:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{timestamp}-{uuid.uuid4().hex[:8]}"

def _assert_isolated(run_root: Path, source_root: Path) -> None:
    resolved_run = run_root.resolve()
    resolved_source = source_root.resolve()
    if resolved_run == resolved_source or resolved_run.is_relative_to(resolved_source):
        raise RuntimeError(f"evaluation workdir must be outside the source repository: {resolved_run}")

def _discover_external_skill_paths(
    repo: Path, *, home: Path | None = None, codex_home: Path | None = None,
    admin_root: Path | None = None,
) -> tuple[Path, ...]:
    """Disable discovered skill documents, following links without revisiting directories."""
    user_home = (home or Path.home()).resolve()
    configured_home = (codex_home or Path(os.environ.get("CODEX_HOME", user_home / ".codex"))).resolve()
    if admin_root is None:
        admin_root = (Path(os.environ.get("ProgramData", "C:/ProgramData")) / "OpenAI/Codex/skills"
                      if os.name == "nt" else Path("/etc/codex/skills"))
    roots = [user_home / ".agents/skills", user_home / ".codex/skills",
             configured_home / "skills", admin_root]
    # Include ancestor locations conservatively, even though the fixture has its own Git root.
    for directory in (repo, *repo.parents):
        roots.extend((directory / ".agents/skills", directory / ".codex/skills"))
    candidate = (repo / ".agents/skills/git-commit-eval/SKILL.md").resolve()
    matches: set[Path] = set()
    seen: set[Path] = set()
    pending = roots[:]
    while pending:
        directory = pending.pop().resolve()
        if directory in seen:
            continue
        seen.add(directory)
        try:
            children = list(directory.iterdir())
        except FileNotFoundError:
            continue
        # Permission and other scan errors must abort the run, not silently omit skills.
        for child in children:
            if child.is_dir():
                pending.append(child)
            elif child.name == "SKILL.md" and child.resolve() != candidate:
                matches.add(child.resolve())
    return tuple(sorted(matches, key=str))


def _disabled_skills_override(skill_paths: tuple[Path, ...]) -> str:
    entries = ", ".join(
        f"{{ path = {json.dumps(str(path), ensure_ascii=False)}, enabled = false }}"
        for path in skill_paths
    )
    return f"skills.config=[{entries}]"

def _invoke_codex(
    repo: Path,
    prompt: str,
    *,
    codex_bin: str,
    model: str,
    reasoning_effort: str = DEFAULT_REASONING_EFFORT,
    timeout_seconds: int,
    disabled_skill_paths: tuple[Path, ...] = (),
) -> subprocess.CompletedProcess[str]:
    command = [
        codex_bin,
        "exec",
        "--json",
        "--ephemeral",
        "--sandbox",
        "workspace-write",
        "--ignore-user-config",
        "--ignore-rules",
    ]
    command.extend(
        [
            "--model",
            model,
            "--config",
            f'model_reasoning_effort="{reasoning_effort}"',
            "--config",
            f'model_reasoning_summary="{DEFAULT_REASONING_SUMMARY}"',
            "--config",
            "sandbox_workspace_write.writable_roots="
            f"[{json.dumps(str((repo / '.git').resolve()), ensure_ascii=False)}]",
            "--config",
            'approval_policy="never"',
            "--config",
            'sandbox_workspace_write.network_access=false',
            "--config",
            "skills.bundled.enabled=false",
            "--config",
            "features.plugins=false",
            "--config",
            "features.remote_plugin=false",
            "--config",
            "features.memories=false",
            "--config",
            "memories.generate_memories=false",
            "--config",
            "memories.use_memories=false",
        ]
    )
    if disabled_skill_paths:
        command.extend(["--config", _disabled_skills_override(disabled_skill_paths)])
    command.append("-")
    return subprocess.run(
        command,
        cwd=repo,
        input=prompt,
        env=isolated_git_environment(),
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        timeout=timeout_seconds,
        check=False,
    )

def collect_environment_metadata(
    *,
    model: str,
    reasoning_effort: str = DEFAULT_REASONING_EFFORT,
) -> dict[str, object]:
    return {
        "platform": platform.platform(),
        "model": {
            "id": model,
            "reasoning_effort": reasoning_effort,
        },
    }
