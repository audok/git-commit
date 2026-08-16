from __future__ import annotations

from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from git_commit_evaluator.cli import main
from git_commit_evaluator.models import discover_cases
from git_commit_evaluator.runner import DEFAULT_CASES_DIR, SMOKE_CASE_IDS


class CliTests(unittest.TestCase):
    def test_smoke_parallel_run_selects_representative_cases_and_prints_summary(self) -> None:
        discovered = discover_cases(DEFAULT_CASES_DIR)
        summary = {
            "schema_version": 5,
            "run_id": "test-run",
            "status": "passed",
            "repeat": 1,
            "parallel": True,
            "duration_seconds": 1.25,
            "token_usage": {"input_tokens": 10},
            "variants": {
                "candidate": {
                    "counts": {"total": 8, "passed": 8, "failed": 0, "harness_error": 0},
                }
            },
            "results": [],
        }

        with tempfile.TemporaryDirectory() as artifacts:
            output = StringIO()
            with patch("git_commit_evaluator.cli.discover_cases", return_value=discovered):
                with patch("git_commit_evaluator.cli.run_cases", return_value=summary) as run:
                    with redirect_stdout(output):
                        exit_code = main(
                            [
                                "run",
                                "--smoke",
                                "--parallel",
                                "--reasoning-effort",
                                "high",
                                "--artifacts-dir",
                                artifacts,
                            ]
                        )

        selected = run.call_args.args[0]
        self.assertEqual(0, exit_code)
        self.assertEqual(set(SMOKE_CASE_IDS), {case.id for case in selected})
        self.assertTrue(run.call_args.kwargs["parallel"])
        self.assertEqual("high", run.call_args.kwargs["reasoning_effort"])
        self.assertIn("[PASS] test-run", output.getvalue())
        self.assertIn("8/8 passed", output.getvalue())
        self.assertNotIn('"results"', output.getvalue())


if __name__ == "__main__":
    unittest.main()
