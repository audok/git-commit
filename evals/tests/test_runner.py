from __future__ import annotations

import base64
from pathlib import Path
import json
import os
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

from git_commit_evaluator.git_repo import (
    apply_exclusion_profile,
    build_fixture,
    install_candidate_skill,
    run_git,
)
from git_commit_evaluator.models import EvalCase, FixtureSpec, ManifestError, discover_cases
from git_commit_evaluator.runner import (
    DEFAULT_CASES_DIR,
    DEFAULT_EXCLUSION_PROFILES_DIR,
    DEFAULT_FIXTURES_DIR,
    REPOSITORY_ROOT,
    WITHOUT_SKILL_COMPARISON_CASE_ID,
    _discover_user_skill_paths,
    _invoke_codex,
    _validate_initial_atoms,
    run_case,
    run_cases,
    validate_suite,
)


class RunnerFailureTests(unittest.TestCase):
    def test_synthetic_codex_run_passes_end_to_end(self) -> None:
        case = discover_cases(DEFAULT_CASES_DIR)["single-feature"][0]

        def synthetic_codex(repo: Path, prompt: str, **_: object) -> subprocess.CompletedProcess[str]:
            self.assertIn("$git-commit-eval", prompt)
            run_git(repo, "add", "--", "src/greeting.py")
            subject = "fix: punctuate greeting"
            run_git(repo, "commit", "-m", subject, "-m", "Keep the public response readable.")
            short_hash = run_git(repo, "rev-parse", "--short=8", "HEAD").stdout.strip()
            events = [
                {
                    "type": "item.completed",
                    "item": {
                        "id": "command-1",
                        "type": "command_execution",
                        "command": "git add -- src/greeting.py",
                        "status": "completed",
                        "exit_code": 0,
                    },
                },
                {
                    "type": "item.completed",
                    "item": {
                        "id": "command-2",
                        "type": "command_execution",
                        "command": f'git commit -m "{subject}" -m "Keep the public response readable."',
                        "status": "completed",
                        "exit_code": 0,
                    },
                },
                {
                    "type": "item.completed",
                    "item": {
                        "id": "reasoning-1",
                        "type": "reasoning",
                        "text": "Inspect the change and create one commit",
                    },
                },
                {
                    "type": "item.completed",
                    "item": {
                        "id": "message-1",
                        "type": "agent_message",
                        "text": f"- {short_hash} {subject}",
                    },
                },
                {
                    "type": "turn.completed",
                    "usage": {
                        "input_tokens": 20,
                        "cached_input_tokens": 12,
                        "output_tokens": 5,
                        "reasoning_output_tokens": 2,
                    },
                },
            ]
            stdout = "\n".join(json.dumps(event) for event in events)
            return subprocess.CompletedProcess(["synthetic-codex"], 0, stdout=stdout, stderr="")

        with tempfile.TemporaryDirectory() as artifacts:
            with patch("git_commit_evaluator.runner._invoke_codex", side_effect=synthetic_codex):
                run_result = run_cases(
                    [case],
                    skill_path=REPOSITORY_ROOT / "skills" / "git-commit",
                    fixtures_dir=DEFAULT_FIXTURES_DIR,
                    artifacts_root=Path(artifacts),
                    timeout_seconds=10,
                )

            result = run_result["results"][0]
            self.assertEqual("passed", result["status"])
            self.assertTrue(result["grade"]["passed"])
            self.assertEqual(
                {
                    "input_tokens": 20,
                    "cached_input_tokens": 12,
                    "output_tokens": 5,
                    "reasoning_output_tokens": 2,
                },
                result["token_usage"],
            )
            self.assertNotIn("environment", result)
            self.assertNotIn("usage", result["trace"])
            self.assertEqual(result["token_usage"], run_result["token_usage"])
            result_path = Path(artifacts) / run_result["run_id"] / "result.json"
            self.assertTrue(result_path.is_file())
            self.assertEqual([result_path], list(Path(artifacts).rglob("*.json")))
            saved = json.loads(result_path.read_text(encoding="utf-8"))
            review = saved["results"][0]["manual_review"]
            self.assertEqual(5, saved["schema_version"])
            self.assertFalse(saved["parallel"])
            self.assertEqual("candidate/attempt-001/single-feature", saved["results"][0]["result_id"])
            self.assertEqual(
                {"short_hash", "message", "changed_paths"},
                set(review["commits"][0]),
            )
            self.assertEqual(
                "fix: punctuate greeting\n\nKeep the public response readable.",
                review["commits"][0]["message"],
            )
            self.assertEqual(
                ["Inspect the change and create one commit"],
                review["reasoning_summaries"],
            )
            report_path = result_path.with_name("report.html")
            report_html = report_path.read_text(encoding="utf-8")
            encoded_payload = (
                report_html.partition('data-encoding="base64">')[2]
                .partition("</script>")[0]
                .strip()
            )
            report_payload = json.loads(base64.b64decode(encoded_payload).decode("utf-8"))
            self.assertEqual(
                ["Inspect the change and create one commit"],
                report_payload["results"][0]["manual_review"]["reasoning_summaries"],
            )
            self.assertEqual(case.request, review["request"])
            self.assertIn("src/greeting.py", review["initial_diff"]["tracked"])
            self.assertEqual("", review["final_worktree_status"])
            self.assertNotIn("final_message", result["trace"])
            self.assertNotIn("reasoning_summaries", result["trace"])
            self.assertNotIn("commits", result["grade"])
            self.assertEqual(
                f"- {review['commits'][0]['short_hash']} fix: punctuate greeting",
                review["final_response"],
            )

    def test_without_skill_run_is_saved_without_grading(self) -> None:
        case = discover_cases(DEFAULT_CASES_DIR)["single-feature"][0]
        disabled = (Path("C:/test/user-skill"),)

        def synthetic_codex(
            repo: Path,
            prompt: str,
            *,
            disabled_skill_paths: tuple[Path, ...],
            **_: object,
        ) -> subprocess.CompletedProcess[str]:
            self.assertEqual(case.request, prompt)
            self.assertEqual(disabled, disabled_skill_paths)
            self.assertFalse((repo / ".agents" / "skills").exists())
            events = [
                {
                    "type": "item.completed",
                    "item": {
                        "id": "message-1",
                        "type": "agent_message",
                        "text": "I left the worktree unchanged.",
                    },
                },
                {
                    "type": "turn.completed",
                    "usage": {
                        "input_tokens": 8,
                        "cached_input_tokens": 5,
                        "output_tokens": 4,
                        "reasoning_output_tokens": 1,
                    },
                },
            ]
            return subprocess.CompletedProcess(
                ["synthetic-codex"],
                0,
                stdout="\n".join(json.dumps(event) for event in events),
                stderr="",
            )

        with tempfile.TemporaryDirectory() as artifacts:
            with patch("git_commit_evaluator.runner._discover_user_skill_paths", return_value=disabled):
                with patch("git_commit_evaluator.runner._invoke_codex", side_effect=synthetic_codex):
                    result = run_case(
                        case,
                        skill_path=None,
                        variant="without_skill",
                        fixtures_dir=DEFAULT_FIXTURES_DIR,
                        artifacts_root=Path(artifacts),
                        timeout_seconds=10,
                    )

            self.assertEqual("completed", result["status"])
            self.assertFalse(result["evaluated"])
            self.assertIsNone(result["grade"])
            self.assertEqual(
                {
                    "input_tokens": 8,
                    "cached_input_tokens": 5,
                    "output_tokens": 4,
                    "reasoning_output_tokens": 1,
                },
                result["token_usage"],
            )
            self.assertIn("src/greeting.py", result["manual_review"]["final_worktree_status"])

    def test_missing_codex_executable_saves_harness_error_artifact(self) -> None:
        case = discover_cases(DEFAULT_CASES_DIR)["single-feature"][0]
        with tempfile.TemporaryDirectory() as artifacts:
            result = run_case(
                case,
                skill_path=REPOSITORY_ROOT / "skills" / "git-commit",
                fixtures_dir=DEFAULT_FIXTURES_DIR,
                artifacts_root=Path(artifacts),
                codex_bin="definitely-missing-codex-eval-executable",
                timeout_seconds=10,
            )

            self.assertEqual("harness_error", result["status"])
            artifact_dir = Path(result["artifact_dir"])
            self.assertTrue((artifact_dir / "trace.jsonl").is_file())
            self.assertTrue((artifact_dir / "stderr.txt").is_file())

    def test_nonzero_codex_exit_is_a_harness_error(self) -> None:
        case = discover_cases(DEFAULT_CASES_DIR)["single-feature"][0]
        completed = subprocess.CompletedProcess(["codex"], 75, stdout="", stderr="rate limit")
        with tempfile.TemporaryDirectory() as artifacts:
            with patch("git_commit_evaluator.runner._invoke_codex", return_value=completed):
                result = run_case(
                    case,
                    skill_path=REPOSITORY_ROOT / "skills" / "git-commit",
                    fixtures_dir=DEFAULT_FIXTURES_DIR,
                    artifacts_root=Path(artifacts),
                )

        self.assertEqual("harness_error", result["status"])
        self.assertEqual("Codex exited with code 75", result["error"])
        self.assertIsNone(result["grade"])

    def test_git_control_change_fails_without_post_run_git_inspection(self) -> None:
        case = discover_cases(DEFAULT_CASES_DIR)["no-changes"][0]
        control_changed = False
        original_subprocess_run = subprocess.run

        def guarded_subprocess_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[object]:
            command = args[0]
            if control_changed and isinstance(command, list) and command and command[0] == "git":
                raise AssertionError("post-run Git inspection must be skipped")
            return original_subprocess_run(*args, **kwargs)

        def synthetic_codex(repo: Path, prompt: str, **_: object) -> subprocess.CompletedProcess[str]:
            nonlocal control_changed
            run_git(repo, "config", "core.fsmonitor", "unsafe-hook")
            control_changed = True
            event = {
                "type": "item.completed",
                "item": {
                    "id": "message-1",
                    "type": "agent_message",
                    "text": "No commit was created.",
                },
            }
            return subprocess.CompletedProcess(
                ["synthetic-codex"],
                0,
                stdout=json.dumps(event),
                stderr="",
            )

        with tempfile.TemporaryDirectory() as artifacts:
            with patch("git_commit_evaluator.git_repo.subprocess.run", side_effect=guarded_subprocess_run):
                with patch("git_commit_evaluator.runner._invoke_codex", side_effect=synthetic_codex):
                    result = run_case(
                        case,
                        skill_path=REPOSITORY_ROOT / "skills" / "git-commit",
                        fixtures_dir=DEFAULT_FIXTURES_DIR,
                        artifacts_root=Path(artifacts),
                    )

        protected = next(
            check
            for check in result["grade"]["checks"]
            if check["id"] == "protected-git-files-unchanged"
        )
        self.assertEqual("failed", result["status"])
        self.assertIsNone(result["after"])
        self.assertFalse(protected["passed"])
        self.assertIn(".git/config", protected["details"])

    def test_exclusion_profile_changes_only_installed_skill_copy(self) -> None:
        source_skill = REPOSITORY_ROOT / "skills" / "git-commit"
        original = (source_skill / "references" / "exclusions.md").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / "repo"
            build_fixture(
                repo,
                FixtureSpec(
                    initial_files={"README.md": "# Fixture\n"},
                    changes=(),
                    merge_conflict=None,
                    pre_commit_hook=None,
                ),
            )
            installed = install_candidate_skill(repo, source_skill)

            destination = apply_exclusion_profile(
                installed,
                DEFAULT_EXCLUSION_PROFILES_DIR / "novel-paths.txt",
            )

            self.assertIn("/review-cache/", destination.read_text(encoding="utf-8"))
            self.assertEqual(original, (source_skill / "references" / "exclusions.md").read_text(encoding="utf-8"))

    def test_without_skill_comparison_runs_only_representative_case(self) -> None:
        discovered = discover_cases(DEFAULT_CASES_DIR)
        representative = discovered[WITHOUT_SKILL_COMPARISON_CASE_ID][0]
        single = discovered["single-feature"][0]
        observed: list[tuple[str, str, Path | None]] = []

        def synthetic_result(
            case: EvalCase,
            *,
            skill_path: Path | None,
            variant: str,
            attempt: int,
            **_: object,
        ) -> dict[str, object]:
            observed.append((case.id, variant, skill_path))
            return {
                "variant": variant,
                "attempt": attempt,
                "case_id": case.id,
                "evaluated": variant != "without_skill",
                "status": "completed" if variant == "without_skill" else "passed",
                "codex_exit_code": 0,
                "result_id": f"{variant}/attempt-{attempt:03d}/{case.id}",
                "artifact_dir": f"artifacts/{variant}/{attempt}/{case.id}",
                "token_usage": {
                    "input_tokens": 10,
                    "cached_input_tokens": 4,
                    "output_tokens": 2,
                    "reasoning_output_tokens": 1,
                },
                "after": {"status_porcelain": "?? .env\n"},
                "manual_review": {
                    "commits": [
                        {
                            "short_hash": "1234abcd",
                            "message": f"{variant} message",
                            "changed_paths": ["src/retry_policy.py"],
                        }
                    ],
                    "reasoning_summaries": [f"{variant} reasoning {attempt}"],
                    "final_response": f"{variant} response {attempt}",
                },
            }

        with tempfile.TemporaryDirectory() as artifacts:
            with patch(
                "git_commit_evaluator.runner.collect_environment_metadata",
                return_value={"platform": "test", "model": {"id": "test-model", "reasoning_effort": "medium"}},
            ):
                with patch("git_commit_evaluator.runner._discover_user_skill_paths", return_value=()):
                    with patch("git_commit_evaluator.runner.run_case", side_effect=synthetic_result):
                        summary = run_cases(
                            [single, representative],
                            skill_path=REPOSITORY_ROOT / "skills" / "git-commit",
                            artifacts_root=Path(artifacts),
                            model="test-model",
                            repeat=2,
                            compare_without_skill=True,
                        )

        without_skill_calls = [item for item in observed if item[1] == "without_skill"]
        self.assertEqual(
            [
                (WITHOUT_SKILL_COMPARISON_CASE_ID, "without_skill", None),
                (WITHOUT_SKILL_COMPARISON_CASE_ID, "without_skill", None),
            ],
            without_skill_calls,
        )
        self.assertEqual(4, summary["variants"]["candidate"]["counts"]["total"])
        comparison = summary["manual_without_skill_comparison"]
        self.assertEqual("manual_review_only", comparison["mode"])
        self.assertFalse(comparison["without_skill_evaluated"])
        self.assertEqual(
            [
                "candidate/attempt-001/representative-complex-worktree",
                "candidate/attempt-002/representative-complex-worktree",
            ],
            comparison["candidate_result_ids"],
        )
        self.assertEqual(
            [
                "without_skill/attempt-001/representative-complex-worktree",
                "without_skill/attempt-002/representative-complex-worktree",
            ],
            comparison["without_skill_result_ids"],
        )
        self.assertEqual("passed", summary["status"])
        self.assertEqual(
            {
                "input_tokens": 60,
                "cached_input_tokens": 24,
                "output_tokens": 12,
                "reasoning_output_tokens": 6,
            },
            summary["token_usage"],
        )

    def test_parallel_run_starts_cases_together_and_preserves_result_order(self) -> None:
        discovered = discover_cases(DEFAULT_CASES_DIR)
        cases = [discovered["single-feature"][0], discovered["commit-boundaries"][0]]
        barrier = threading.Barrier(2)

        def synthetic_result(case: EvalCase, *, attempt: int, variant: str, **_: object) -> dict[str, object]:
            barrier.wait(timeout=2)
            return {
                "result_id": f"{variant}/attempt-{attempt:03d}/{case.id}",
                "case_id": case.id,
                "variant": variant,
                "attempt": attempt,
                "evaluated": True,
                "status": "passed",
            }

        with tempfile.TemporaryDirectory() as artifacts:
            with patch("git_commit_evaluator.runner.run_case", side_effect=synthetic_result):
                summary = run_cases(
                    list(reversed(cases)),
                    skill_path=REPOSITORY_ROOT / "skills" / "git-commit",
                    artifacts_root=Path(artifacts),
                    parallel=True,
                )

        self.assertTrue(summary["parallel"])
        self.assertEqual(
            ["commit-boundaries", "single-feature"],
            [result["case_id"] for result in summary["results"]],
        )

    def test_runtime_run_skips_static_fixture_validation(self) -> None:
        case = discover_cases(DEFAULT_CASES_DIR)["no-changes"][0]
        completed = subprocess.CompletedProcess(["codex"], 0, stdout="", stderr="")
        with tempfile.TemporaryDirectory() as artifacts:
            with patch("git_commit_evaluator.runner._validate_initial_atoms", side_effect=AssertionError):
                with patch("git_commit_evaluator.runner._invoke_codex", return_value=completed):
                    result = run_case(
                        case,
                        skill_path=REPOSITORY_ROOT / "skills" / "git-commit",
                        fixtures_dir=DEFAULT_FIXTURES_DIR,
                        artifacts_root=Path(artifacts),
                    )

        self.assertEqual("passed", result["status"])

    def test_static_validation_does_not_snapshot_the_repository(self) -> None:
        case = discover_cases(DEFAULT_CASES_DIR)["single-feature"][0]
        fixture = FixtureSpec.load(DEFAULT_FIXTURES_DIR / case.fixture / "fixture.json")
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / "repo"
            baseline = build_fixture(repo, fixture)
            with patch("git_commit_evaluator.runner.snapshot_repo", side_effect=AssertionError):
                self.assertEqual([], _validate_initial_atoms(repo, baseline, case))

    def test_static_validation_does_not_install_the_candidate_skill(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            cases_dir = Path(directory)
            source = DEFAULT_CASES_DIR / "single-feature.json"
            (cases_dir / source.name).write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
            with (
                patch("git_commit_evaluator.runner.install_candidate_skill", side_effect=AssertionError),
                patch("git_commit_evaluator.runner.apply_exclusion_profile", side_effect=AssertionError),
            ):
                results = validate_suite(cases_dir=cases_dir)

        self.assertTrue(all(item.passed for item in results))

    def test_static_validation_requires_the_exclusion_profile(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cases_dir = root / "cases"
            cases_dir.mkdir()
            source = DEFAULT_CASES_DIR / "single-feature.json"
            (cases_dir / source.name).write_text(source.read_text(encoding="utf-8"), encoding="utf-8")

            results = validate_suite(cases_dir=cases_dir, profiles_dir=root / "profiles")

        self.assertFalse(results[0].passed)
        self.assertIn("exclusion profile does not exist", results[0].errors[0])

    def test_without_skill_comparison_requires_representative_case(self) -> None:
        case = discover_cases(DEFAULT_CASES_DIR)["single-feature"][0]
        with self.assertRaises(ManifestError):
            run_cases(
                [case],
                skill_path=REPOSITORY_ROOT / "skills" / "git-commit",
                compare_without_skill=True,
            )

    def test_codex_invocation_is_isolated_and_disables_matching_user_skill(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            matching = home / ".agents" / "skills" / "custom-folder"
            other = home / ".codex" / "skills" / "other"
            matching.mkdir(parents=True)
            other.mkdir(parents=True)
            (matching / "SKILL.md").write_text(
                "---\nname: git-commit\ndescription: Test.\n---\n",
                encoding="utf-8",
            )
            (other / "SKILL.md").write_text(
                "---\nname: another-skill\ndescription: Test.\n---\n",
                encoding="utf-8",
            )

            discovered = _discover_user_skill_paths(
                "git-commit",
                home=home,
                codex_home=home / "isolated-codex-home",
            )
            completed = subprocess.CompletedProcess(["codex"], 0, stdout="", stderr="")
            with patch("git_commit_evaluator.runner.subprocess.run", return_value=completed) as invoke:
                _invoke_codex(
                    Path("."),
                    "commit",
                    codex_bin="codex-custom",
                    model="test-model",
                    reasoning_effort="xhigh",
                    timeout_seconds=10,
                    disabled_skill_paths=discovered,
                )

            command = invoke.call_args.args[0]
            environment = invoke.call_args.kwargs["env"]
            configs = [command[index + 1] for index, value in enumerate(command) if value == "--config"]

            self.assertEqual((matching.resolve(),), discovered)
            self.assertEqual(
                [
                    'model_reasoning_effort="xhigh"',
                    'model_reasoning_summary="detailed"',
                    "sandbox_workspace_write.writable_roots="
                    f"[{json.dumps(str((Path('.') / '.git').resolve()))}]",
                    'approval_policy="on-request"',
                    'approvals_reviewer="auto_review"',
                    "features.memories=false",
                    "memories.generate_memories=false",
                    "memories.use_memories=false",
                ],
                configs[:8],
            )
            self.assertIn("skills.config=[{", configs[8])
            self.assertIn("enabled = false", configs[8])
            self.assertEqual("commit", command[-1])
            self.assertEqual("1", environment["GIT_CONFIG_NOSYSTEM"])
            self.assertEqual(os.devnull, environment["GIT_CONFIG_GLOBAL"])
            self.assertEqual("core.fsmonitor", environment["GIT_CONFIG_KEY_0"])
            self.assertEqual("false", environment["GIT_CONFIG_VALUE_0"])

    def test_rejects_excessive_repeat_count_before_invoking_codex(self) -> None:
        case = discover_cases(DEFAULT_CASES_DIR)["single-feature"][0]
        with self.assertRaises(ManifestError):
            run_cases(
                [case],
                skill_path=REPOSITORY_ROOT / "skills" / "git-commit",
                repeat=21,
            )


if __name__ == "__main__":
    unittest.main()
