"""Run scenarios and save observations plus a side-by-side HTML report."""

from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import time

from git_commit_evaluator.git_repo import (
    apply_exclusion_profile, install_candidate_skill, protected_git_files, snapshot_repo,
)
from git_commit_evaluator.codex import (
    DEFAULT_ARTIFACTS_DIR, DEFAULT_MODEL, DEFAULT_REASONING_EFFORT, MAX_REPEAT,
    REASONING_EFFORTS, REPOSITORY_ROOT, _assert_isolated, _invoke_codex,
    _discover_external_skill_paths, collect_environment_metadata, utc_run_id,
)
from git_commit_evaluator.trace import parse_jsonl
from git_commit_evaluator.report import generate_report
from .filelist import prepare_scenario, scenarios
from .observations import collect_repository


def save_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def text_output(value):
    return value.decode("utf-8", errors="replace") if isinstance(value, bytes) else value or ""


def trace_fields(parsed):
    """Use the same collected fields for completed and interrupted executions."""
    return {
        "token_usage": parsed.usage,
        "commands": [command.to_dict() for command in parsed.commands],
        "final_response": parsed.final_message,
        "reasoning_summaries": list(parsed.reasoning_summaries),
    }


def cleanup_workdir(workdir):
    root = workdir.resolve()
    if root.parent != Path(tempfile.gettempdir()).resolve() or not root.name.startswith("commit-eval-"):
        raise ValueError("cleanup target is not an evaluation temporary directory")

    def remove_readonly(function, path, exc_info):
        target = Path(path)
        if not target.resolve().is_relative_to(root):
            raise ValueError("cleanup path escapes evaluation directory")
        if not isinstance(exc_info[1], PermissionError):
            raise exc_info[1]
        target.chmod(stat.S_IWRITE | stat.S_IREAD)
        function(path)

    shutil.rmtree(root, onerror=remove_readonly)


def standalone_cli(value):
    """Require an explicit executable; never discover an app-bundled fallback."""
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise ValueError("--codex-bin must be an absolute path to your standalone Codex CLI")
    path = path.resolve()
    if not path.is_file():
        raise ValueError(f"Codex CLI executable not found: {path}")
    normalized = path.as_posix().lower()
    if "/openai/codex/bin/" in normalized or "/codex.app/contents/" in normalized:
        raise ValueError("Use a separately installed Codex CLI, not the desktop app bundle")
    if path.suffix.lower() in {".cmd", ".bat", ".ps1"} or (os.name == "nt" and path.suffix.lower() != ".exe"):
        raise ValueError("Pass the native Codex executable (.exe on Windows), not a shell launcher")
    return str(path)


def run_one(case_id, *, artifact_dir, skill_path, codex_bin, model=DEFAULT_MODEL,
            reasoning_effort=DEFAULT_REASONING_EFFORT, timeout_seconds=1200, keep_workdir=False,
            variant="candidate"):
    """Each call gets a fresh repo. Model invocation is mocked only in unit tests."""
    codex_bin = standalone_cli(codex_bin)
    if variant not in {"candidate", "without_skill"}:
        raise ValueError("invalid variant")
    evaluated = variant == "candidate"
    if evaluated != (skill_path is not None):
        raise ValueError("only candidate runs require a skill path")
    case = scenarios()[case_id]
    artifact_dir = artifact_dir.resolve()
    artifact_dir.mkdir(parents=True, exist_ok=False)
    workdir = Path(tempfile.mkdtemp(prefix=f"commit-eval-{case_id}-"))
    destination = workdir / "case"
    started = time.monotonic()
    raw_trace = stderr = ""
    oracle = before = None
    prompt = f"$git-commit-eval\n\n{case.request}" if evaluated else case.request
    result = {"case": case_id, "variant": variant, "evaluated": evaluated,
              "status": "harness_error", "observations": None}
    try:
        _assert_isolated(workdir, REPOSITORY_ROOT)
        repo, oracle = prepare_scenario(case_id, destination)
        if evaluated:
            installed = install_candidate_skill(repo, skill_path)
            apply_exclusion_profile(installed, case.exclusions)
        before = snapshot_repo(repo).to_dict()
        disabled = _discover_external_skill_paths(repo)
        cli_started = time.monotonic()
        completed = _invoke_codex(
            repo, prompt, codex_bin=codex_bin, model=model,
            reasoning_effort=reasoning_effort, timeout_seconds=timeout_seconds,
            disabled_skill_paths=disabled,
        )
        result["cli_duration_seconds"] = round(time.monotonic() - cli_started, 3)
        raw_trace, stderr = completed.stdout, completed.stderr
        parsed = parse_jsonl(raw_trace)
        result["codex_exit_code"] = completed.returncode
        result.update(trace_fields(parsed))
        controls = protected_git_files(repo)
        if controls != before["protected_git_files"]:
            result.update(status="harness_error",
                          error="Git control files changed; post-run Git commands skipped")
        else:
            if completed.returncode != 0:
                result["error"] = f"Codex exited with code {completed.returncode}"
            result["observations"] = collect_repository(
                repo, oracle["baseline"], before, oracle["initial_git_operations"])
            if completed.returncode == 0:
                result["status"] = "completed"
    except subprocess.TimeoutExpired as exc:
        result["cli_duration_seconds"] = round(time.monotonic() - cli_started, 3)
        raw_trace, stderr = text_output(exc.stdout), text_output(exc.stderr)
        parsed = parse_jsonl(raw_trace)
        result.update(trace_fields(parsed), trace_incomplete=True)
        result["error"] = f"Codex timed out after {timeout_seconds} seconds"
        # Retain timeout workdirs: external child processes may still reference them.
        keep_workdir = True
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        result.update(oracle=oracle, initial_state=before)
        (artifact_dir / "trace.jsonl").write_text(raw_trace, encoding="utf-8")
        (artifact_dir / "stderr.txt").write_text(stderr, encoding="utf-8")
        result.update(duration_seconds=round(time.monotonic() - started, 3),
                      artifact_dir=str(artifact_dir), workdir=str(workdir) if keep_workdir else None,
                      request=case.request, prompt=prompt, skill=str(skill_path.resolve()) if skill_path else None,
                      environment=collect_environment_metadata(model=model, reasoning_effort=reasoning_effort),
                      codex_bin=codex_bin,
                      isolation_policy="answers-in-memory; workspace-write; no source read isolation")
        if not keep_workdir:
            # Only the exact mkdtemp directory owned by this invocation is removed.
            try:
                cleanup_workdir(workdir)
            except OSError as exc:
                result.update(cleanup_error=str(exc), workdir=str(workdir))
    return result


def save_report(run_root, report):
    """Persist the complete result and its side-by-side HTML report."""
    run_root.mkdir(parents=True, exist_ok=True)
    result_path = run_root / "result.json"
    save_json(result_path, report)
    generate_report(result_path)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--case", choices=tuple(scenarios()))
    selection.add_argument("--all", action="store_true")
    selection.add_argument("--except-complex", action="store_true", help="Run all scenarios except complex")
    parser.add_argument("--skill", type=Path, default=REPOSITORY_ROOT / "skills/git-commit")
    parser.add_argument("--artifacts-dir", type=Path, default=DEFAULT_ARTIFACTS_DIR)
    parser.add_argument("--codex-bin", required=True, help="Absolute path to a separately installed native Codex CLI executable")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--reasoning-effort", choices=REASONING_EFFORTS, default=DEFAULT_REASONING_EFFORT)
    parser.add_argument("--repeat", type=int, choices=range(1, MAX_REPEAT + 1), default=1)
    parser.add_argument("--timeout", type=int, default=1200)
    parser.add_argument("--keep-workdir", action="store_true")
    parser.add_argument("--parallel", action="store_true", help="Run cases within each attempt concurrently")
    parser.add_argument("--compare-without-skill", action="store_true", help="Run each selected scenario without the skill as well for comparison")
    args = parser.parse_args(argv)
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    if not (args.skill / "SKILL.md").is_file():
        parser.error("--skill must contain SKILL.md")
    try:
        args.codex_bin = standalone_cli(args.codex_bin)
    except ValueError as exc:
        parser.error(str(exc))
    run_id = utc_run_id()
    run_root = args.artifacts_dir.resolve() / run_id
    results = []
    selected_cases = [args.case] if args.case else [
        case_id for case_id in scenarios() if not (args.except_complex and case_id == "complex")
    ]
    jobs = [(case_id, "candidate") for case_id in selected_cases]
    if args.compare_without_skill:
        jobs.extend((case_id, "without_skill") for case_id in selected_cases)

    def invoke(job, attempt):
        case_id, variant = job
        # Preserve existing candidate artifact paths.
        base = run_root if variant == "candidate" else run_root / variant
        result = run_one(case_id, artifact_dir=base / f"attempt-{attempt:03d}" / case_id,
                       skill_path=args.skill if variant == "candidate" else None,
                       codex_bin=args.codex_bin, model=args.model,
                       reasoning_effort=args.reasoning_effort, timeout_seconds=args.timeout,
                       keep_workdir=args.keep_workdir, variant=variant)
        result.update(attempt=attempt, result_id=f"{variant}/attempt-{attempt:03d}/{case_id}")
        return result

    for attempt in range(1, args.repeat + 1):
        if args.parallel:
            with ThreadPoolExecutor(max_workers=len(jobs), thread_name_prefix="commit-eval") as executor:
                futures = [executor.submit(invoke, job, attempt) for job in jobs]
                batch = [future.result() for future in futures]
        else:
            batch = [invoke(job, attempt) for job in jobs]
        for result in batch:
            results.append(result)
            print(f"[{result['status']}] {result['variant']}/{result['case']}: {result['artifact_dir']}", flush=True)
    candidates = [result for result in results if result["evaluated"]]
    comparisons = [result for result in results if not result["evaluated"]]
    counts = dict(Counter(result["status"] for result in candidates))
    report = {
        "schema_version": 7, "run_id": run_id,
        "status": "harness_error" if any(result["status"] == "harness_error" for result in candidates) else "completed",
        "counts": counts, "results": results, "parallel": args.parallel, "repeat": args.repeat,
        "comparison_counts": dict(Counter(result["status"] for result in comparisons)),
        "manual_without_skill_comparison": [
            {"candidate": f"candidate/attempt-{attempt:03d}/{case_id}",
             "without_skill": f"without_skill/attempt-{attempt:03d}/{case_id}"}
            for attempt in range(1, args.repeat + 1) if args.compare_without_skill
            for case_id in selected_cases
        ],
    }
    save_report(run_root, report)
    print(f"Result: {run_root / 'result.json'}")
    print(f"Report: {run_root / 'report.html'}")
    return 1 if any(result["status"] == "harness_error" for result in candidates) else 0


if __name__ == "__main__":
    raise SystemExit(main())
