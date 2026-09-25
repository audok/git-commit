import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from git_commit_evaluator.git_repo import index_file, run_git, write_repo_file
from git_commit_evaluator.filelist import LOGICAL_CHANGES, BASE, build_scenario, project, scenarios


class FilelistScenarioTests(unittest.TestCase):
    def test_base_individual_logical_changes_and_full_project_run(self):
        # A small smoke set, not an exhaustive feature-combination suite.
        for logical_changes in [(), *((logical_change,) for logical_change in LOGICAL_CHANGES), LOGICAL_CHANGES]:
            with self.subTest(logical_changes=logical_changes), tempfile.TemporaryDirectory() as directory:
                repo = Path(directory)
                for path, content in project(logical_changes).items():
                    write_repo_file(repo, path, content)
                result = subprocess.run(
                    [sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests"],
                    cwd=repo, capture_output=True, text=True,
                )
                self.assertEqual(0, result.returncode, result.stdout + result.stderr)

    def test_initial_git_states_and_private_oracles(self):
        with tempfile.TemporaryDirectory() as directory:
            for case_id, case in scenarios().items():
                with self.subTest(case=case_id):
                    destination = Path(directory) / case_id
                    repo, baseline = build_scenario(case_id, destination)
                    self.assertEqual(baseline, run_git(repo, "rev-parse", "HEAD").stdout.strip())
                    self.assertFalse((repo / "oracle.json").exists())
                    oracle = json.loads((destination / "oracle.json").read_text(encoding="utf-8"))
                    self.assertEqual(case.commit_count, oracle["commit_count"])
                    if case_id == "complex":
                        self.assertEqual(project(("size-kib", "recursive-listing"))["filelist/listing.py"], index_file(repo, "filelist/listing.py"))
                        self.assertEqual(project(("extension-filter",))["tests/test_cli.py"], index_file(repo, "tests/test_cli.py"))
                        self.assertIsNotNone(index_file(repo, "filelist/filters.py"))
                        self.assertEqual(project(LOGICAL_CHANGES)["filelist/listing.py"], (repo / "filelist/listing.py").read_text())
                        self.assertIsNotNone(index_file(repo, "local/notes.md"))
                        self.assertIsNone(index_file(repo, "tests/test_name_order.py"))
                        self.assertFalse((repo / "CONTRIBUTING.md").exists())
                        # Ordered path exclusions must allow the public sample.
                        write_repo_file(repo, ".gitignore", BASE[".gitignore"] + case.exclusions)
                        self.assertEqual(0, run_git(repo, "check-ignore", "local/notes.md", "--no-index", check=False).returncode)
                        self.assertEqual(1, run_git(repo, "check-ignore", "local/reference/name-order.txt", check=False).returncode)
                        self.assertEqual(1, run_git(repo, "check-ignore", "developer-settings.toml", check=False).returncode)
                    elif case_id == "staged-only":
                        self.assertEqual(project(("size-kib",))["filelist/listing.py"], index_file(repo, "filelist/listing.py"))
                        self.assertIn('return "Name"', (repo / "filelist/listing.py").read_text())
                    elif case_id == "path-scope":
                        self.assertEqual(project(("name-heading",))["filelist/listing.py"], index_file(repo, "filelist/listing.py"))
                        self.assertEqual(BASE["docs/usage.md"], index_file(repo, "docs/usage.md"))
                    elif case_id == "project-gitmoji":
                        self.assertIn("Unicode Gitmoji", run_git(repo, "show", "HEAD:CONTRIBUTING.md").stdout)
                    elif case_id == "merge-in-progress":
                        self.assertTrue((repo / ".git/MERGE_HEAD").exists())
                        self.assertEqual("", run_git(repo, "ls-files", "-u").stdout)
                        self.assertNotIn("<<<<<<<", (repo / "README.md").read_text())


if __name__ == "__main__":
    unittest.main()
