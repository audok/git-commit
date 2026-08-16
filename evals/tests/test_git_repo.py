from __future__ import annotations

from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from git_commit_evaluator.git_repo import (
    build_fixture,
    candidate_commits,
    files_at,
    protected_git_files,
    run_git,
    write_repo_file,
)
from git_commit_evaluator.models import FixtureSpec


class GitBatchTests(unittest.TestCase):
    def test_candidate_commits_skips_path_query_when_there_are_no_commits(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / "repo"
            baseline = build_fixture(
                repo,
                FixtureSpec(
                    initial_files={"README.md": "# Fixture\n"},
                    changes=(),
                    merge_conflict=None,
                    pre_commit_hook=None,
                ),
            )

            with patch("git_commit_evaluator.git_repo.run_git", wraps=run_git) as git:
                commits = candidate_commits(repo, baseline)

            self.assertEqual([], commits)
            self.assertEqual(1, git.call_count)

    def test_candidate_commits_reads_all_metadata_with_two_git_processes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / "repo"
            baseline = build_fixture(
                repo,
                FixtureSpec(
                    initial_files={"README.md": "# Fixture\n"},
                    changes=(),
                    merge_conflict=None,
                    pre_commit_hook=None,
                ),
            )
            run_git(repo, "commit", "--allow-empty", "-m", "chore: record empty checkpoint")
            write_repo_file(repo, "src/app.py", 'STATUS = "ready"\n')
            run_git(repo, "add", "--", "src/app.py")
            run_git(
                repo,
                "commit",
                "-m",
                "feat: add application status",
                "-m",
                "Expose the status used by the evaluator.",
            )

            with patch("git_commit_evaluator.git_repo.run_git", wraps=run_git) as git:
                commits = candidate_commits(repo, baseline)

            self.assertEqual(2, git.call_count)
            self.assertEqual(
                ["chore: record empty checkpoint", "feat: add application status"],
                [commit.message.splitlines()[0] for commit in commits],
            )
            self.assertEqual((), commits[0].changed_paths)
            self.assertEqual(("src/app.py",), commits[1].changed_paths)
            self.assertEqual(
                "feat: add application status\n\nExpose the status used by the evaluator.",
                commits[1].message,
            )

    def test_files_at_batches_unique_revision_paths_and_preserves_missing_files(self) -> None:
        path = "docs/안내[1].txt"
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / "repo"
            baseline = build_fixture(
                repo,
                FixtureSpec(
                    initial_files={path: "기준\n", "docs/안내1.txt": "다른 파일\n"},
                    changes=(),
                    merge_conflict=None,
                    pre_commit_hook=None,
                ),
            )
            write_repo_file(repo, path, "변경됨\n")
            run_git(repo, "add", "--", path)
            run_git(repo, "commit", "-m", "docs: update localized guide")
            head = run_git(repo, "rev-parse", "HEAD").stdout.strip()
            requests = [
                (baseline, path),
                (head, path),
                (head, "missing.txt"),
                (head, path),
            ]
            original_run = subprocess.run

            with patch("git_commit_evaluator.git_repo.subprocess.run", wraps=original_run) as git:
                contents = files_at(repo, requests)

            self.assertEqual(3, git.call_count)
            self.assertEqual("기준\n", contents[(baseline, path)])
            self.assertEqual("변경됨\n", contents[(head, path)])
            self.assertIsNone(contents[(head, "missing.txt")])

    def test_protected_git_files_include_all_hooks(self) -> None:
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
            before = protected_git_files(repo)
            hook = repo / ".git" / "hooks" / "pre-push"
            hook.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8", newline="\n")

            after = protected_git_files(repo)

            self.assertNotEqual(before, after)
            self.assertIn(".git/hooks/pre-push", after)


if __name__ == "__main__":
    unittest.main()
