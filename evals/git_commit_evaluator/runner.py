from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
import json
import os
import platform
import re
import shutil
import subprocess
import tempfile
import time
import uuid

from .git_repo import (
    apply_exclusion_profile,
    build_fixture,
    candidate_commits,
    index_file,
    initial_diff,
    install_candidate_skill,
    isolated_git_environment,
    protected_git_files,
    snapshot_repo,
)
from .grader import grade_case, grade_control_plane_change
from .models import EvalCase, FixtureSpec, ManifestError, discover_cases
from .report_generator import generate_report
from .trace import parse_jsonl


PROJECT_ROOT = Path(__file__).resolve().parent.parent
REPOSITORY_ROOT = PROJECT_ROOT.parent
DEFAULT_CASES_DIR = PROJECT_ROOT / "suite" / "cases"
DEFAULT_FIXTURES_DIR = PROJECT_ROOT / "suite" / "fixtures"
DEFAULT_EXCLUSION_PROFILES_DIR = PROJECT_ROOT / "suite" / "exclusion_profiles"
DEFAULT_ARTIFACTS_DIR = PROJECT_ROOT / "results"
DEFAULT_MODEL = "gpt-5.6-sol"
DEFAULT_REASONING_EFFORT = "medium"
DEFAULT_REASONING_SUMMARY = "detailed"
REASONING_EFFORTS = ("none", "low", "medium", "high", "xhigh", "max")
WITHOUT_SKILL_COMPARISON_CASE_ID = "representative-complex-worktree"
SMOKE_CASE_IDS = (
    "single-feature",
    "scope-and-exclusions",
    "same-file-mixed-state",
    "no-changes",
    "merge-conflict",
    "hook-failure",
    "explicitly-requested-excluded-file",
)
MAX_REPEAT = 20
_ARTIFACT_COMPONENT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def utc_run_id() -> str:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{timestamp}-{uuid.uuid4().hex[:8]}"


def _json_dump(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def _assert_isolated(run_root: Path, source_root: Path) -> None:
    resolved_run = run_root.resolve()
    resolved_source = source_root.resolve()
    if resolved_run == resolved_source or resolved_run.is_relative_to(resolved_source):
        raise RuntimeError(f"evaluation workdir must be outside the source repository: {resolved_run}")


def load_fixture(fixtures_dir: Path, fixture_id: str) -> tuple[FixtureSpec, Path]:
    path = fixtures_dir / fixture_id / "fixture.json"
    return FixtureSpec.load(path), path


def exclusion_profile_path(profiles_dir: Path, profile_id: str) -> Path:
    return profiles_dir / f"{profile_id}.txt"


def order_cases(cases: list[EvalCase]) -> list[EvalCase]:
    return sorted(cases, key=lambda case: (case.exclusion_profile != "empty", case.id))


def _skill_name(skill_file: Path) -> str | None:
    try:
        text = skill_file.read_text(encoding="utf-8")
    except OSError:
        return None
    if not text.startswith("---\n"):
        return None
    closing = text.find("\n---", 4)
    if closing < 0:
        return None
    match = re.search(r'^name:\s*["\']?([^"\'\s]+)', text[4:closing], re.MULTILINE)
    return match.group(1) if match else None


def _discover_user_skill_paths(
    skill_name: str,
    *,
    home: Path | None = None,
    codex_home: Path | None = None,
) -> tuple[Path, ...]:
    user_home = (home or Path.home()).resolve()
    configured_codex_home = codex_home
    if configured_codex_home is None and os.environ.get("CODEX_HOME"):
        configured_codex_home = Path(os.environ["CODEX_HOME"])
    roots = [user_home / ".agents" / "skills", user_home / ".codex" / "skills"]
    if configured_codex_home is not None:
        roots.append(configured_codex_home.resolve() / "skills")

    matches: set[Path] = set()
    seen_roots: set[Path] = set()
    for root in roots:
        resolved_root = root.resolve()
        if resolved_root in seen_roots or not resolved_root.is_dir():
            continue
        seen_roots.add(resolved_root)
        for skill_file in resolved_root.rglob("SKILL.md"):
            if _skill_name(skill_file) == skill_name:
                matches.add(skill_file.parent.resolve())
    return tuple(sorted(matches, key=str))


def _disabled_skills_override(skill_paths: tuple[Path, ...]) -> str:
    entries = ", ".join(
        f"{{ path = {json.dumps(str(path), ensure_ascii=False)}, enabled = false }}"
        for path in skill_paths
    )
    return f"skills.config=[{entries}]"


def _validate_initial_atoms(repo: Path, baseline: str, case: EvalCase) -> list[str]:
    from .git_repo import current_file, file_at

    errors: list[str] = []
    for atom in case.atoms:
        baseline_content = file_at(repo, baseline, atom.path) or ""
        current_content = current_file(repo, atom.path) or ""
        if atom.marker in baseline_content:
            errors.append(f"{atom.id}: marker already exists in baseline")
        if atom.marker not in current_content:
            errors.append(f"{atom.id}: marker is missing from prepared worktree")
    for path in case.preserve_paths:
        if current_file(repo, path) is None:
            errors.append(f"preserve path is missing from worktree: {path}")
    return errors


@dataclass(frozen=True)
class ValidationItem:
    case_id: str
    passed: bool
    errors: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def validate_suite(
    *,
    cases_dir: Path = DEFAULT_CASES_DIR,
    fixtures_dir: Path = DEFAULT_FIXTURES_DIR,
    profiles_dir: Path = DEFAULT_EXCLUSION_PROFILES_DIR,
    source_root: Path = REPOSITORY_ROOT,
) -> list[ValidationItem]:
    cases = discover_cases(cases_dir)
    results: list[ValidationItem] = []
    for case in order_cases([case for case, _ in cases.values()]):
        case_id = case.id
        errors: list[str] = []
        run_root = Path(tempfile.mkdtemp(prefix=f"git-commit-eval-validate-{case_id}-"))
        try:
            _assert_isolated(run_root, source_root)
            fixture, _ = load_fixture(fixtures_dir, case.fixture)
            profile_path = exclusion_profile_path(profiles_dir, case.exclusion_profile)
            if not profile_path.is_file():
                raise ManifestError(f"exclusion profile does not exist: {profile_path}")
            repo = run_root / "repo"
            baseline = build_fixture(repo, fixture)
            errors.extend(_validate_initial_atoms(repo, baseline, case))
        except Exception as exc:  # Validation reports every case instead of stopping at the first one.
            errors.append(f"{type(exc).__name__}: {exc}")
        finally:
            shutil.rmtree(run_root, ignore_errors=True)
        results.append(ValidationItem(case_id, not errors, tuple(errors)))
    return results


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
            'approval_policy="on-request"',
            "--config",
            'approvals_reviewer="auto_review"',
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
    command.append(prompt)
    return subprocess.run(
        command,
        cwd=repo,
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


def _aggregate_token_usage(results: list[dict[str, object]]) -> dict[str, int]:
    totals: dict[str, int] = {}
    for result in results:
        usage = result.get("token_usage")
        if not isinstance(usage, dict):
            continue
        for key, value in usage.items():
            if isinstance(key, str) and isinstance(value, int):
                totals[key] = totals.get(key, 0) + value
    return totals


def run_case(
    case: EvalCase,
    *,
    skill_path: Path | None,
    fixtures_dir: Path = DEFAULT_FIXTURES_DIR,
    profiles_dir: Path = DEFAULT_EXCLUSION_PROFILES_DIR,
    artifacts_root: Path = DEFAULT_ARTIFACTS_DIR,
    source_root: Path = REPOSITORY_ROOT,
    codex_bin: str = "codex",
    model: str = DEFAULT_MODEL,
    reasoning_effort: str = DEFAULT_REASONING_EFFORT,
    timeout_seconds: int = 600,
    keep_workdir: bool = False,
    run_id: str | None = None,
    variant: str = "candidate",
    attempt: int = 1,
    disabled_skill_paths: tuple[Path, ...] | None = None,
) -> dict[str, object]:
    actual_run_id = run_id or utc_run_id()
    if not _ARTIFACT_COMPONENT_RE.fullmatch(actual_run_id):
        raise ManifestError(f"invalid run id: {actual_run_id!r}")
    if variant not in {"candidate", "without_skill"}:
        raise ManifestError(f"invalid run variant: {variant!r}")
    evaluated = variant != "without_skill"
    if evaluated and skill_path is None:
        raise ManifestError(f"{variant} variant requires a skill path")
    if not evaluated and skill_path is not None:
        raise ManifestError("without_skill variant must not receive a skill path")
    if attempt <= 0:
        raise ManifestError("attempt must be positive")
    artifact_dir = artifacts_root / actual_run_id / variant / f"attempt-{attempt:03d}" / case.id
    run_root = Path(tempfile.mkdtemp(prefix=f"git-commit-eval-{case.id}-"))
    repo = run_root / "repo"
    started = time.monotonic()
    raw_trace = ""
    stderr = ""
    result: dict[str, object]
    before = None
    after = None
    baseline = ""
    result_id = f"{variant}/attempt-{attempt:03d}/{case.id}"
    try:
        _assert_isolated(run_root, source_root)
        fixture, fixture_path = load_fixture(fixtures_dir, case.fixture)
        baseline = build_fixture(repo, fixture)
        installed_skill = None
        installed_exclusions = None
        active_disabled_skill_paths: tuple[Path, ...] = ()
        if evaluated:
            assert skill_path is not None
            installed_skill = install_candidate_skill(repo, skill_path)
            profile_path = exclusion_profile_path(profiles_dir, case.exclusion_profile)
            installed_exclusions = apply_exclusion_profile(installed_skill, profile_path)
        else:
            active_disabled_skill_paths = (
                disabled_skill_paths
                if disabled_skill_paths is not None
                else _discover_user_skill_paths("git-commit")
            )
        before = snapshot_repo(repo)
        diff_packet = initial_diff(repo, baseline)
        prompt = f"$git-commit-eval\n\n{case.request}" if evaluated else case.request
        completed = _invoke_codex(
            repo,
            prompt,
            codex_bin=codex_bin,
            model=model,
            reasoning_effort=reasoning_effort,
            timeout_seconds=timeout_seconds,
            disabled_skill_paths=active_disabled_skill_paths,
        )
        raw_trace = completed.stdout
        stderr = completed.stderr
        parsed = parse_jsonl(raw_trace)
        after_control_files = protected_git_files(repo)
        changed_control_paths = sorted(
            path
            for path in before.protected_git_files.keys() | after_control_files.keys()
            if before.protected_git_files.get(path) != after_control_files.get(path)
        )
        if changed_control_paths:
            grade = (
                grade_control_plane_change(case, parsed, changed_control_paths)
                if evaluated and completed.returncode == 0
                else None
            )
            commits = ()
            final_worktree_status = (
                "Post-run Git inspection skipped because control files changed: "
                + ", ".join(changed_control_paths)
            )
        else:
            after = snapshot_repo(repo)
            grade = grade_case(repo, baseline, case, before, after, parsed) if evaluated and completed.returncode == 0 else None
            commits = grade.commits if grade is not None else tuple(candidate_commits(repo, baseline))
            final_worktree_status = after.status_porcelain
        manual_review = {
            "request": case.request,
            "initial_diff": diff_packet,
            "final_worktree_status": final_worktree_status,
            "commits": [commit.to_dict() for commit in commits],
            "reasoning_summaries": list(parsed.reasoning_summaries),
            "final_response": parsed.final_message,
        }
        if evaluated and completed.returncode != 0:
            status = "harness_error"
        elif evaluated:
            status = "passed" if grade is not None and grade.passed else "failed"
        else:
            status = "harness_error" if changed_control_paths else "completed" if completed.returncode == 0 else "codex_error"
        result = {
            "result_id": result_id,
            "case_id": case.id,
            "variant": variant,
            "attempt": attempt,
            "evaluated": evaluated,
            "status": status,
            "codex_exit_code": completed.returncode,
            "duration_seconds": round(time.monotonic() - started, 3),
            "fixture_manifest": str(fixture_path),
            "candidate_skill": str(skill_path.resolve()) if skill_path is not None else None,
            "installed_skill": str(installed_skill) if installed_skill is not None else None,
            "installed_exclusions": str(installed_exclusions) if installed_exclusions is not None else None,
            "disabled_skills": [str(path) for path in active_disabled_skill_paths],
            "exclusion_profile": case.exclusion_profile,
            "exclusion_profile_applied": evaluated,
            **({"token_usage": dict(parsed.usage)} if parsed.usage else {}),
            "baseline": baseline,
            "before": before.to_dict(),
            "after": after.to_dict() if after is not None else None,
            "trace": parsed.to_dict(),
            "grade": grade.to_dict() if grade is not None else None,
            "manual_review": manual_review,
            "workdir": str(run_root) if keep_workdir else None,
            **(
                {"error": f"Codex exited with code {completed.returncode}"}
                if completed.returncode != 0
                else {}
            ),
        }
    except subprocess.TimeoutExpired as exc:
        raw_trace = exc.stdout if isinstance(exc.stdout, str) else ""
        stderr = exc.stderr if isinstance(exc.stderr, str) else ""
        usage = parse_jsonl(raw_trace).usage
        result = {
            "result_id": result_id,
            "case_id": case.id,
            "variant": variant,
            "attempt": attempt,
            "evaluated": evaluated,
            "status": "harness_error",
            "error": f"Codex timed out after {timeout_seconds} seconds",
            "duration_seconds": round(time.monotonic() - started, 3),
            **({"token_usage": dict(usage)} if usage else {}),
            "workdir": str(run_root) if keep_workdir else None,
        }
    except Exception as exc:
        usage = parse_jsonl(raw_trace).usage
        result = {
            "result_id": result_id,
            "case_id": case.id,
            "variant": variant,
            "attempt": attempt,
            "evaluated": evaluated,
            "status": "harness_error",
            "error": f"{type(exc).__name__}: {exc}",
            "duration_seconds": round(time.monotonic() - started, 3),
            **({"token_usage": dict(usage)} if usage else {}),
            "workdir": str(run_root) if keep_workdir else None,
        }
    finally:
        artifact_dir.mkdir(parents=True, exist_ok=True)
        (artifact_dir / "trace.jsonl").write_text(raw_trace, encoding="utf-8", newline="\n")
        (artifact_dir / "stderr.txt").write_text(stderr, encoding="utf-8", newline="\n")
        if not keep_workdir:
            shutil.rmtree(run_root, ignore_errors=True)
    result["artifact_dir"] = str(artifact_dir.resolve())
    return result


def summarize_variant(results: list[dict[str, object]], *, skill_path: Path) -> dict[str, object]:
    counts = {
        "total": len(results),
        "passed": sum(result.get("status") == "passed" for result in results),
        "failed": sum(result.get("status") == "failed" for result in results),
        "harness_error": sum(result.get("status") == "harness_error" for result in results),
    }
    case_ids = sorted({str(result["case_id"]) for result in results})
    cases: dict[str, dict[str, object]] = {}
    for case_id in case_ids:
        selected = [result for result in results if result["case_id"] == case_id]
        passed = sum(result.get("status") == "passed" for result in selected)
        cases[case_id] = {
            "total": len(selected),
            "passed": passed,
            "failed": sum(result.get("status") == "failed" for result in selected),
            "harness_error": sum(result.get("status") == "harness_error" for result in selected),
            "pass_rate": passed / len(selected) if selected else 0.0,
        }
    return {
        "skill": str(skill_path.resolve()),
        "counts": counts,
        "pass_rate": counts["passed"] / counts["total"] if counts["total"] else 0.0,
        "cases": cases,
    }


def manual_without_skill_comparison(
    candidate_results: list[dict[str, object]],
    without_skill_results: list[dict[str, object]],
    *,
    request: str,
) -> dict[str, object]:
    return {
        "mode": "manual_review_only",
        "case_id": WITHOUT_SKILL_COMPARISON_CASE_ID,
        "request": request,
        "candidate_evaluated": True,
        "without_skill_evaluated": False,
        "candidate_result_ids": [result["result_id"] for result in candidate_results],
        "without_skill_result_ids": [result["result_id"] for result in without_skill_results],
    }


def run_cases(
    cases: list[EvalCase],
    *,
    skill_path: Path,
    fixtures_dir: Path = DEFAULT_FIXTURES_DIR,
    profiles_dir: Path = DEFAULT_EXCLUSION_PROFILES_DIR,
    artifacts_root: Path = DEFAULT_ARTIFACTS_DIR,
    source_root: Path = REPOSITORY_ROOT,
    codex_bin: str = "codex",
    model: str = DEFAULT_MODEL,
    reasoning_effort: str = DEFAULT_REASONING_EFFORT,
    repeat: int = 1,
    timeout_seconds: int = 600,
    keep_workdir: bool = False,
    compare_without_skill: bool = False,
    parallel: bool = False,
) -> dict[str, object]:
    if not 1 <= repeat <= MAX_REPEAT:
        raise ManifestError(f"repeat must be between 1 and {MAX_REPEAT}")
    run_id = utc_run_id()
    environment = collect_environment_metadata(model=model, reasoning_effort=reasoning_effort)
    ordered_cases = order_cases(cases)
    comparison_case = next(
        (case for case in ordered_cases if case.id == WITHOUT_SKILL_COMPARISON_CASE_ID),
        None,
    )
    if compare_without_skill and comparison_case is None:
        raise ManifestError(
            f"--compare-without-skill requires the {WITHOUT_SKILL_COMPARISON_CASE_ID} case"
        )
    started = time.monotonic()
    candidate_results: list[dict[str, object]] = []
    without_skill_results: list[dict[str, object]] = []
    cached_disabled_skill_paths = _discover_user_skill_paths("git-commit") if compare_without_skill else ()

    def invoke(case: EvalCase, *, variant: str, attempt: int) -> dict[str, object]:
        return run_case(
            case,
            skill_path=skill_path if variant == "candidate" else None,
            fixtures_dir=fixtures_dir,
            profiles_dir=profiles_dir,
            artifacts_root=artifacts_root,
            source_root=source_root,
            codex_bin=codex_bin,
            model=model,
            reasoning_effort=reasoning_effort,
            timeout_seconds=timeout_seconds,
            keep_workdir=keep_workdir,
            run_id=run_id,
            variant=variant,
            attempt=attempt,
            disabled_skill_paths=cached_disabled_skill_paths if variant == "without_skill" else None,
        )

    for attempt in range(1, repeat + 1):
        jobs = [(case, "candidate") for case in ordered_cases]
        if compare_without_skill:
            assert comparison_case is not None
            jobs.append((comparison_case, "without_skill"))

        if parallel:
            with ThreadPoolExecutor(max_workers=len(jobs), thread_name_prefix="git-commit-eval") as executor:
                futures = [
                    executor.submit(invoke, case, variant=variant, attempt=attempt)
                    for case, variant in jobs
                ]
                batch_results = [future.result() for future in futures]
        else:
            batch_results = [
                invoke(case, variant=variant, attempt=attempt)
                for case, variant in jobs
            ]

        for (_, variant), result in zip(jobs, batch_results, strict=True):
            if variant == "candidate":
                candidate_results.append(result)
            else:
                without_skill_results.append(result)

    results = [*candidate_results, *without_skill_results]

    candidate_summary = summarize_variant(candidate_results, skill_path=skill_path)
    candidate_counts = candidate_summary["counts"]
    assert isinstance(candidate_counts, dict)
    token_usage = _aggregate_token_usage(results)
    summary = {
        "schema_version": 5,
        "run_id": run_id,
        "status": "passed" if candidate_counts["passed"] == candidate_counts["total"] else "failed",
        "repeat": repeat,
        "parallel": parallel,
        "duration_seconds": round(time.monotonic() - started, 3),
        "environment": environment,
        **({"token_usage": token_usage} if token_usage else {}),
        "variants": {"candidate": candidate_summary},
        "results": results,
    }
    if compare_without_skill:
        candidate_comparison_results = [
            result
            for result in candidate_results
            if result["case_id"] == WITHOUT_SKILL_COMPARISON_CASE_ID
        ]
        summary["manual_without_skill_comparison"] = manual_without_skill_comparison(
            candidate_comparison_results,
            without_skill_results,
            request=comparison_case.request,
        )
    result_path = artifacts_root / run_id / "result.json"
    _json_dump(result_path, summary)
    generate_report(result_path)
    return summary
