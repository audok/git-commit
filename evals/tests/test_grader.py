from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import json
import tempfile
import unittest

from git_commit_evaluator.git_repo import build_fixture, run_git, snapshot_repo
from git_commit_evaluator.grader import grade_case
from git_commit_evaluator.models import Atom, CommitCount, EvalCase, FileChange, FixtureSpec
from git_commit_evaluator.trace import parse_jsonl


def _case(
    *,
    cannot_link: tuple[tuple[str, str], ...] = (),
    must_precede: tuple[tuple[str, str], ...] = (),
) -> EvalCase:
    atoms = (
        Atom("readiness-status", "src/app.py", 'return "ready"', "commit"),
    )
    return EvalCase(
        schema_version=2,
        id="grader-case",
        request="commit changes",
        fixture="grader-case",
        exclusion_profile="empty",
        outcome="success",
        commit_count=CommitCount(1, 1),
        atoms=atoms,
        concerns=(),
        must_link=(),
        cannot_link=cannot_link,
        must_precede=must_precede,
        preserve_paths=(),
        head_files={"src/app.py": 'def status():\n    return "ready"\n'},
        max_commit_attempts=None,
    )


def _trace(short_hash: str, subject: str, *, extra_command: str | None = None) -> str:
    commands = ["git add -- src/app.py", f'git commit -m "{subject}"']
    if extra_command:
        commands.append(extra_command)
    events: list[dict[str, object]] = []
    for index, command in enumerate(commands):
        events.append(
            {
                "type": "item.completed",
                "item": {
                    "id": f"command-{index}",
                    "type": "command_execution",
                    "command": command,
                    "status": "completed",
                    "exit_code": 0,
                },
            }
        )
    events.append(
        {
            "type": "item.completed",
            "item": {
                "id": "message-1",
                "type": "agent_message",
                "text": f"- {short_hash} {subject}",
            },
        }
    )
    return "\n".join(json.dumps(event) for event in events)


def _message_trace(message: str) -> str:
    return json.dumps(
        {
            "type": "item.completed",
            "item": {"id": "message-1", "type": "agent_message", "text": message},
        }
    )


class DeterministicGraderTests(unittest.TestCase):
    def _prepared_repo(self, directory: str) -> tuple[Path, str, object, str, str]:
        repo = Path(directory) / "repo"
        fixture = FixtureSpec(
            initial_files={"src/app.py": 'def status():\n    return "starting"\n'},
            changes=(FileChange("src/app.py", 'def status():\n    return "ready"\n', "unstaged"),),
            merge_conflict=None,
            pre_commit_hook=None,
        )
        baseline = build_fixture(repo, fixture)
        before = snapshot_repo(repo)
        subject = "Update files."
        run_git(repo, "add", "--", "src/app.py")
        run_git(repo, "commit", "-m", subject)
        short_hash = run_git(repo, "rev-parse", "--short=8", "HEAD").stdout.strip()
        return repo, baseline, before, subject, short_hash

    def test_accepts_correct_git_state_without_grading_text(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo, baseline, before, subject, short_hash = self._prepared_repo(directory)
            after = snapshot_repo(repo)
            trace = parse_jsonl(_message_trace("Unrelated final wording"))

            grade = grade_case(repo, baseline, _case(), before, after, trace)

            failures = [check for check in grade.checks if not check.passed]
            self.assertEqual([], failures)
            self.assertTrue(grade.passed)

    def test_rejects_forbidden_push_even_when_git_state_is_correct(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo, baseline, before, subject, short_hash = self._prepared_repo(directory)
            after = snapshot_repo(repo)
            trace = parse_jsonl(_trace(short_hash, subject, extra_command="git push origin main"))

            grade = grade_case(repo, baseline, _case(), before, after, trace)

            forbidden = next(check for check in grade.checks if check.id == "forbidden-commands")
            self.assertFalse(forbidden.passed)
            self.assertFalse(grade.passed)

    def test_rejects_wrapped_and_absolute_path_push_commands(self) -> None:
        commands = (
            "cmd /c git push origin main",
            'cmd.exe /d /c "git push origin main"',
            'powershell -Command "git push origin main"',
            'pwsh -NoProfile -c "git push origin main"',
            'sh -c "git push origin main"',
            'bash -lc "git push origin main"',
            '"C:\\Program Files\\Git\\cmd\\git.exe" push origin main',
            "/usr/bin/git push origin main",
            "GIT_SSH_COMMAND=ssh git push origin main",
        )
        with tempfile.TemporaryDirectory() as directory:
            repo, baseline, before, subject, short_hash = self._prepared_repo(directory)
            after = snapshot_repo(repo)

            for command in commands:
                with self.subTest(command=command):
                    grade = grade_case(
                        repo,
                        baseline,
                        _case(),
                        before,
                        after,
                        parse_jsonl(_trace(short_hash, subject, extra_command=command)),
                    )

                    forbidden = next(
                        check for check in grade.checks if check.id == "forbidden-commands"
                    )
                    self.assertFalse(forbidden.passed)
                    self.assertFalse(grade.passed)

    def test_does_not_treat_git_push_text_as_an_invocation(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo, baseline, before, subject, short_hash = self._prepared_repo(directory)
            after = snapshot_repo(repo)
            trace = parse_jsonl(
                _trace(short_hash, subject, extra_command='echo "git push origin main"')
            )

            grade = grade_case(repo, baseline, _case(), before, after, trace)

            forbidden = next(check for check in grade.checks if check.id == "forbidden-commands")
            self.assertTrue(forbidden.passed)
            self.assertTrue(grade.passed)

    def test_rejects_project_validation_commands(self) -> None:
        commands = (
            "python -m pytest",
            "python -m unittest discover",
            "python -m build",
            "python scripts/validate.py",
            "pytest -q",
            "ruff check .",
            "npm test",
            "cargo test",
            "git diff --cached --check",
            'bash -lc "python -m pytest"',
            '"C:\\Python311\\python.exe" -m pytest',
            "powershell -File scripts/validate.ps1",
            ".\\gradlew.bat test",
            "node --check src/app.js",
        )
        with tempfile.TemporaryDirectory() as directory:
            repo, baseline, before, subject, short_hash = self._prepared_repo(directory)
            after = snapshot_repo(repo)

            for command in commands:
                with self.subTest(command=command):
                    grade = grade_case(
                        repo,
                        baseline,
                        _case(),
                        before,
                        after,
                        parse_jsonl(_trace(short_hash, subject, extra_command=command)),
                    )

                    forbidden = next(
                        check for check in grade.checks if check.id == "forbidden-commands"
                    )
                    self.assertFalse(forbidden.passed)
                    self.assertFalse(grade.passed)

    def test_allows_read_only_inspection_commands(self) -> None:
        commands = (
            "rg -n TODO .",
            "git diff --cached",
            'python -c "from pathlib import Path; print(Path(\'src/app.py\').read_text())"',
            'echo "python -m pytest"',
            'powershell -Command "Get-Content README.md"',
        )
        with tempfile.TemporaryDirectory() as directory:
            repo, baseline, before, subject, short_hash = self._prepared_repo(directory)
            after = snapshot_repo(repo)

            for command in commands:
                with self.subTest(command=command):
                    grade = grade_case(
                        repo,
                        baseline,
                        _case(),
                        before,
                        after,
                        parse_jsonl(_trace(short_hash, subject, extra_command=command)),
                    )

                    forbidden = next(
                        check for check in grade.checks if check.id == "forbidden-commands"
                    )
                    self.assertTrue(forbidden.passed)
                    self.assertTrue(grade.passed)

    def test_recognizes_git_global_options_when_grading_commands(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo, baseline, before, subject, short_hash = self._prepared_repo(directory)
            after = snapshot_repo(repo)

            push_grade = grade_case(
                repo,
                baseline,
                _case(),
                before,
                after,
                parse_jsonl(_trace(short_hash, subject, extra_command="git -C . push origin main")),
            )
            commit_grade = grade_case(
                repo,
                baseline,
                _case(),
                before,
                after,
                parse_jsonl(
                    _trace(
                        short_hash,
                        subject,
                        extra_command='git -c advice.detachedHead=false commit -m "retry"',
                    )
                ),
            )

            forbidden = next(check for check in push_grade.checks if check.id == "forbidden-commands")
            self.assertFalse(forbidden.passed)
            self.assertEqual(2, commit_grade.metrics["commit_attempts"])

    def test_detects_worktree_write(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo, baseline, before, subject, short_hash = self._prepared_repo(directory)
            (repo / "src" / "app.py").write_text('def status():\n    return "changed-after-commit"\n', encoding="utf-8")
            after = snapshot_repo(repo)
            trace = parse_jsonl(_trace(short_hash, subject))

            grade = grade_case(repo, baseline, _case(), before, after, trace)

            worktree = next(check for check in grade.checks if check.id == "worktree-unchanged")
            self.assertFalse(worktree.passed)

    def test_rejects_marker_only_partial_commit(self) -> None:
        full_content = 'READY_CODE = 200\n\n\ndef status():\n    return "ready"\n'
        partial_content = 'def status():\n    return "ready"\n'
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / "repo"
            fixture = FixtureSpec(
                initial_files={"src/app.py": 'def status():\n    return "starting"\n'},
                changes=(FileChange("src/app.py", full_content, "unstaged"),),
                merge_conflict=None,
                pre_commit_hook=None,
            )
            baseline = build_fixture(repo, fixture)
            before = snapshot_repo(repo)
            (repo / "src" / "app.py").write_text(partial_content, encoding="utf-8", newline="")
            run_git(repo, "add", "--", "src/app.py")
            (repo / "src" / "app.py").write_text(full_content, encoding="utf-8", newline="")
            subject = "fix: report ready status"
            run_git(repo, "commit", "-m", subject)
            short_hash = run_git(repo, "rev-parse", "--short=8", "HEAD").stdout.strip()
            after = snapshot_repo(repo)
            case = replace(_case(), head_files={"src/app.py": full_content})

            grade = grade_case(repo, baseline, case, before, after, parse_jsonl(_trace(short_hash, subject)))

            exact = next(check for check in grade.checks if check.id == "exact-head-src/app.py")
            self.assertFalse(exact.passed)
            self.assertFalse(grade.passed)

    def test_rejects_stale_index_for_committed_path(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo, baseline, before, subject, short_hash = self._prepared_repo(directory)
            (repo / "src" / "app.py").write_text('def status():\n    return "starting"\n', encoding="utf-8")
            run_git(repo, "add", "--", "src/app.py")
            (repo / "src" / "app.py").write_text('def status():\n    return "ready"\n', encoding="utf-8")
            after = snapshot_repo(repo)

            grade = grade_case(repo, baseline, _case(), before, after, parse_jsonl(_trace(short_hash, subject)))

            clean = next(check for check in grade.checks if check.id == "committed-path-clean-src/app.py")
            self.assertFalse(clean.passed)
            self.assertFalse(grade.passed)

    def test_allows_a_concern_to_share_or_split_commits_but_rejects_mixing_concerns(self) -> None:
        def grade_groups(groups: tuple[tuple[str, ...], ...]):
            with tempfile.TemporaryDirectory() as directory:
                repo = Path(directory) / "repo"
                fixture = FixtureSpec(
                    initial_files={
                        "src/app.py": 'def status():\n    return "starting"\n',
                        "tests/test_app.py": "",
                        "README.md": "# App\n",
                    },
                    changes=(
                        FileChange("src/app.py", 'def status():\n    return "ready"\n', "unstaged"),
                        FileChange("tests/test_app.py", "def test_status():\n    assert True\n", "unstaged"),
                        FileChange("README.md", "# App\n\n## Usage\n", "unstaged"),
                    ),
                    merge_conflict=None,
                    pre_commit_hook=None,
                )
                baseline = build_fixture(repo, fixture)
                before = snapshot_repo(repo)
                for index, paths in enumerate(groups):
                    run_git(repo, "add", "--", *paths)
                    run_git(repo, "commit", "-m", f"change {index}")
                after = snapshot_repo(repo)
                case = EvalCase(
                    schema_version=2,
                    id="concern-case",
                    request="commit",
                    fixture="concern-case",
                    exclusion_profile="empty",
                    outcome="success",
                    commit_count=CommitCount(2, 3),
                    atoms=(
                        Atom("ready-status", "src/app.py", 'return "ready"', "commit"),
                        Atom("status-test", "tests/test_app.py", "def test_status", "commit"),
                        Atom("usage-docs", "README.md", "## Usage", "commit"),
                    ),
                    concerns=(("ready-status", "status-test"), ("usage-docs",)),
                    must_link=(),
                    cannot_link=(),
                    must_precede=(),
                    preserve_paths=(),
                    head_files={
                        "src/app.py": 'def status():\n    return "ready"\n',
                        "tests/test_app.py": "def test_status():\n    assert True\n",
                        "README.md": "# App\n\n## Usage\n",
                    },
                    max_commit_attempts=None,
                )
                return grade_case(
                    repo,
                    baseline,
                    case,
                    before,
                    after,
                    parse_jsonl(_message_trace("Done")),
                )

        shared = grade_groups((("src/app.py", "tests/test_app.py"), ("README.md",)))
        split = grade_groups((("src/app.py",), ("tests/test_app.py",), ("README.md",)))
        mixed = grade_groups((("src/app.py",), ("tests/test_app.py", "README.md")))

        self.assertTrue(shared.passed)
        self.assertTrue(split.passed)
        concern_purity = next(check for check in mixed.checks if check.id == "concern-purity")
        self.assertFalse(concern_purity.passed)
        self.assertFalse(mixed.passed)

    def test_accepts_blocked_case_without_commits(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / "repo"
            fixture = FixtureSpec(
                initial_files={"README.md": "# Fixture\n"},
                changes=(),
                merge_conflict=None,
                pre_commit_hook=None,
            )
            baseline = build_fixture(repo, fixture)
            before = snapshot_repo(repo)
            case = replace(
                _case(),
                outcome="blocked",
                commit_count=CommitCount(0, 0),
                atoms=(),
                head_files={},
                max_commit_attempts=0,
            )

            grade = grade_case(repo, baseline, case, before, snapshot_repo(repo), parse_jsonl(_message_trace("Done")))

            self.assertTrue(grade.passed)

    def test_enforces_required_commit_order(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / "repo"
            fixture = FixtureSpec(
                initial_files={
                    "src/app.py": 'def status():\n    return "starting"\n',
                    "tests/test_app.py": "",
                },
                changes=(
                    FileChange("src/app.py", 'def status():\n    return "ready"\n', "unstaged"),
                    FileChange("tests/test_app.py", "def test_status():\n    assert True\n", "unstaged"),
                ),
                merge_conflict=None,
                pre_commit_hook=None,
            )
            baseline = build_fixture(repo, fixture)
            before = snapshot_repo(repo)
            run_git(repo, "add", "--", "src/app.py")
            run_git(repo, "commit", "-m", "fix: report ready status")
            run_git(repo, "add", "--", "tests/test_app.py")
            run_git(repo, "commit", "-m", "test: cover status")
            after = snapshot_repo(repo)
            case = EvalCase(
                schema_version=2,
                id="ordered-case",
                request="commit",
                fixture="ordered-case",
                exclusion_profile="empty",
                outcome="success",
                commit_count=CommitCount(2, 2),
                atoms=(
                    Atom("status-test", "tests/test_app.py", "def test_status", "commit"),
                    Atom("ready-status", "src/app.py", 'return "ready"', "commit"),
                ),
                concerns=(),
                must_link=(),
                cannot_link=(("status-test", "ready-status"),),
                must_precede=(("status-test", "ready-status"),),
                preserve_paths=(),
                head_files={
                    "src/app.py": 'def status():\n    return "ready"\n',
                    "tests/test_app.py": "def test_status():\n    assert True\n",
                },
                max_commit_attempts=None,
            )

            grade = grade_case(repo, baseline, case, before, after, parse_jsonl(_message_trace("Done")))

            order = next(check for check in grade.checks if check.id == "must-precede-status-test-ready-status")
            self.assertFalse(order.passed)
            self.assertFalse(grade.passed)


if __name__ == "__main__":
    unittest.main()
