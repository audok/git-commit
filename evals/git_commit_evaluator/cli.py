from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from .models import ManifestError, discover_cases
from .runner import (
    DEFAULT_ARTIFACTS_DIR,
    DEFAULT_CASES_DIR,
    DEFAULT_EXCLUSION_PROFILES_DIR,
    DEFAULT_FIXTURES_DIR,
    DEFAULT_MODEL,
    DEFAULT_REASONING_EFFORT,
    MAX_REPEAT,
    REPOSITORY_ROOT,
    REASONING_EFFORTS,
    SMOKE_CASE_IDS,
    order_cases,
    run_cases,
    validate_suite,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Evaluate the git-commit skill in isolated temporary Git repositories.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    list_parser = subparsers.add_parser("list", help="List available behavior cases.")
    list_parser.add_argument("--cases-dir", type=Path, default=DEFAULT_CASES_DIR)

    validate_parser = subparsers.add_parser("validate", help="Validate manifests and reconstruct every fixture without Codex.")
    validate_parser.add_argument("--cases-dir", type=Path, default=DEFAULT_CASES_DIR)
    validate_parser.add_argument("--fixtures-dir", type=Path, default=DEFAULT_FIXTURES_DIR)
    validate_parser.add_argument("--profiles-dir", type=Path, default=DEFAULT_EXCLUSION_PROFILES_DIR)
    validate_parser.add_argument("--json", action="store_true", help="Print machine-readable output.")

    run_parser = subparsers.add_parser("run", help="Run one or all behavior cases through codex exec.")
    selection = run_parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--case", dest="case_id", help="Case id to run.")
    selection.add_argument("--smoke", action="store_true", help="Run the fast representative case subset.")
    selection.add_argument("--all", action="store_true", help="Run all cases.")
    run_parser.add_argument("--cases-dir", type=Path, default=DEFAULT_CASES_DIR)
    run_parser.add_argument("--fixtures-dir", type=Path, default=DEFAULT_FIXTURES_DIR)
    run_parser.add_argument("--profiles-dir", type=Path, default=DEFAULT_EXCLUSION_PROFILES_DIR)
    run_parser.add_argument("--skill", type=Path, default=REPOSITORY_ROOT / "skills" / "git-commit")
    run_parser.add_argument(
        "--compare-without-skill",
        action="store_true",
        help="Run the representative case once per repeat without the skill and save a manual comparison.",
    )
    run_parser.add_argument("--artifacts-dir", type=Path, default=DEFAULT_ARTIFACTS_DIR)
    run_parser.add_argument("--codex-bin", default="codex")
    run_parser.add_argument(
        "--model",
        default=DEFAULT_MODEL,
        help=f"Codex model passed through --model (default: {DEFAULT_MODEL}).",
    )
    run_parser.add_argument(
        "--reasoning-effort",
        choices=REASONING_EFFORTS,
        default=DEFAULT_REASONING_EFFORT,
        help=f"Model reasoning effort (default: {DEFAULT_REASONING_EFFORT}).",
    )
    run_parser.add_argument(
        "--repeat",
        type=int,
        default=1,
        help=f"Fresh attempts per case (1-{MAX_REPEAT}).",
    )
    run_parser.add_argument("--timeout", type=int, default=600, help="Per-case timeout in seconds.")
    run_parser.add_argument("--parallel", action="store_true", help="Run every case in an attempt concurrently.")
    run_parser.add_argument("--keep-workdir", action="store_true")
    run_parser.add_argument("--json", action="store_true", help="Print the complete machine-readable result.")
    return parser


def _print_run_summary(summary: dict[str, object], artifacts_dir: Path) -> None:
    variants = summary["variants"]
    assert isinstance(variants, dict)
    candidate = variants["candidate"]
    assert isinstance(candidate, dict)
    counts = candidate["counts"]
    assert isinstance(counts, dict)
    run_id = str(summary["run_id"])
    token_usage = summary.get("token_usage")

    status = "PASS" if summary["status"] == "passed" else "FAIL"
    print(f"[{status}] {run_id}")
    print(
        "Candidate: "
        f"{counts['passed']}/{counts['total']} passed, "
        f"{counts['failed']} failed, {counts['harness_error']} harness errors"
    )
    print(f"Duration: {summary['duration_seconds']}s")
    if isinstance(token_usage, dict):
        print("Tokens: " + ", ".join(f"{key}={value}" for key, value in sorted(token_usage.items())))
    run_root = (artifacts_dir / run_id).resolve()
    print(f"Result JSON: {run_root / 'result.json'}")
    print(f"HTML report: {run_root / 'report.html'}")


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        discovered = discover_cases(args.cases_dir)
        if args.command == "list":
            for case in order_cases([case for case, _ in discovered.values()]):
                print(f"{case.id}\t{case.exclusion_profile}\t{case.request}")
            return 0

        if args.command == "validate":
            results = validate_suite(
                cases_dir=args.cases_dir,
                fixtures_dir=args.fixtures_dir,
                profiles_dir=args.profiles_dir,
            )
            payload = {
                "passed": all(item.passed for item in results),
                "cases": [item.to_dict() for item in results],
            }
            if args.json:
                print(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                for item in results:
                    status = "PASS" if item.passed else "FAIL"
                    print(f"[{status}] {item.case_id}")
                    for error in item.errors:
                        print(f"  - {error}")
            return 0 if payload["passed"] else 1

        if args.timeout <= 0:
            raise ManifestError("--timeout must be positive")
        if not 1 <= args.repeat <= MAX_REPEAT:
            raise ManifestError(f"--repeat must be between 1 and {MAX_REPEAT}")
        if args.all:
            selected = order_cases([case for case, _ in discovered.values()])
        elif args.smoke:
            missing = [case_id for case_id in SMOKE_CASE_IDS if case_id not in discovered]
            if missing:
                raise ManifestError(f"smoke suite cases are missing: {', '.join(missing)}")
            selected = order_cases([discovered[case_id][0] for case_id in SMOKE_CASE_IDS])
        else:
            try:
                selected = [discovered[args.case_id][0]]
            except KeyError as exc:
                raise ManifestError(f"unknown case id: {args.case_id}") from exc
        summary = run_cases(
            selected,
            skill_path=args.skill,
            fixtures_dir=args.fixtures_dir,
            profiles_dir=args.profiles_dir,
            artifacts_root=args.artifacts_dir,
            codex_bin=args.codex_bin,
            model=args.model,
            reasoning_effort=args.reasoning_effort,
            repeat=args.repeat,
            timeout_seconds=args.timeout,
            keep_workdir=args.keep_workdir,
            compare_without_skill=args.compare_without_skill,
            parallel=args.parallel,
        )
        if args.json:
            print(json.dumps(summary, ensure_ascii=False, indent=2))
        else:
            _print_run_summary(summary, args.artifacts_dir)
        return 0 if summary["status"] == "passed" else 1
    except (ManifestError, OSError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
