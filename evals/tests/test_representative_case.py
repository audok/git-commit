from __future__ import annotations

from pathlib import Path
import runpy
import sys
import tempfile
import unittest

from git_commit_evaluator.git_repo import build_fixture, current_file, index_file
from git_commit_evaluator.models import EvalCase, FixtureSpec


PROJECT_ROOT = Path(__file__).resolve().parents[1]
CASE_PATH = PROJECT_ROOT / "suite" / "cases" / "representative-complex-worktree.json"
FIXTURE_PATH = (
    PROJECT_ROOT
    / "suite"
    / "fixtures"
    / "representative-complex-worktree"
    / "fixture.json"
)


class RepresentativeComplexWorktreeTests(unittest.TestCase):
    def test_fixture_preserves_the_intended_mixed_staging(self) -> None:
        case = EvalCase.load(CASE_PATH)
        fixture = FixtureSpec.load(FIXTURE_PATH)

        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / "repo"
            build_fixture(repo, fixture)

            staged_test = index_file(repo, "tests/test_task_service.py") or ""
            worktree_test = current_file(repo, "tests/test_task_service.py") or ""
            staged_service = index_file(repo, "src/taskboard/service.py") or ""
            worktree_service = current_file(repo, "src/taskboard/service.py") or ""

            self.assertIn("def test_filters_tasks_by_owner():", staged_test)
            self.assertNotIn("def test_lists_tasks_for_current_assignee():", staged_test)
            self.assertIn("def test_filters_tasks_by_assignee():", worktree_test)
            self.assertIn("def test_lists_tasks_for_current_assignee():", worktree_test)
            self.assertIn("def filter_by_assignee(", staged_service)
            self.assertNotIn('if assigned_to == "me":', staged_service)
            self.assertIn('if assigned_to == "me":', worktree_service)
            self.assertIsNotNone(index_file(repo, "review-cache/notes.md"))
            self.assertIsNone(index_file(repo, ".taskboard/cache.json"))
            self.assertIsNone(index_file(repo, ".env.local"))

        self.assertEqual((2, 9), (case.commit_count.minimum, case.commit_count.maximum))
        self.assertEqual(
            (
                (
                    "owner-filter-characterization",
                    "assignee-service-name",
                    "assignee-repository-name",
                    "assignee-test-name",
                    "assigned-to-query",
                    "current-assignee-service",
                    "current-assignee-api-test",
                    "current-assignee-service-test",
                ),
                ("completed-overdue-fix", "completed-overdue-test"),
            ),
            case.concerns,
        )
        self.assertEqual(
            (("assignee-service-name", "assignee-repository-name"),),
            case.must_link,
        )
        self.assertEqual((), case.must_precede)

    def test_final_taskboard_files_execute_all_tests(self) -> None:
        case = EvalCase.load(CASE_PATH)
        fixture = FixtureSpec.load(FIXTURE_PATH)

        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / "repo"
            build_fixture(repo, fixture)
            for relative, content in case.head_files.items():
                destination = repo / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_text(content or "", encoding="utf-8", newline="")

            sys.path.insert(0, str(repo / "src"))
            try:
                for relative in sorted(path for path in case.head_files if path.startswith("tests/")):
                    namespace = runpy.run_path(str(repo / relative))
                    for name, value in namespace.items():
                        if name.startswith("test_") and callable(value):
                            value()
            finally:
                sys.path.remove(str(repo / "src"))
                for module_name in tuple(sys.modules):
                    if module_name == "taskboard" or module_name.startswith("taskboard."):
                        del sys.modules[module_name]


if __name__ == "__main__":
    unittest.main()
