import base64
import json
from pathlib import Path
import re
import tempfile
import unittest

from git_commit_evaluator.report import generate_report
from git_commit_evaluator.report import report_payload, command_categories, command_summary, match_commits


class ScenarioReportTests(unittest.TestCase):
    def test_change_matching_ignores_context_but_keeps_paths_and_edits(self):
        expected = "--- a/app.py\n+++ b/app.py\n@@ -1,2 +1,2 @@\n-old\n+new\n context\n"
        actual = "diff --git a/app.py b/app.py\nindex abc..def 100644\n--- a/app.py\n+++ b/app.py\n@@ -20 +20 @@\n-old\n+new\n"
        logical_changes = [{"files": [{"path": "app.py", "diff": expected}]}]
        patches = [actual, actual.replace("+new", "+other"), actual + "+extra\n",
                   actual.replace("app.py", "other.py"), None,
                   actual.replace("index abc..def 100644", "old mode 100644\nnew mode 100755")]
        commits = [{"diff": patch, "changed_paths": ["other.py" if index == 3 else "app.py"]}
                   for index, patch in enumerate(patches)]
        match_commits(logical_changes, commits)
        self.assertEqual([[1], [], [], [], None, None], [c["change_match"] for c in commits])
        match_commits([{"files": [{"path": "other.py", "diff": expected.replace("app.py", "other.py")}]}, *logical_changes], commits[:1])
        self.assertEqual([2], commits[0]["change_match"])

    def test_standalone_report_preserves_evidence_without_interpreting_model_html(self):
        hostile = '</script><img src=x onerror="alert(1)">한글'
        report = {"schema_version": 7, "run_id": "test", "results": [{
            "case": "staged-only", "variant": "candidate", "status": "completed",
            "oracle": {"logical_changes": {"size-kib": {"app.py": {"before": "old\n", "after": "new\n"}}}},
            "initial_state": {"status_porcelain": "MM app.py", "private": "do not embed"},
            "observations": {"notes": [hostile],
                             "evidence": {"commits": [{"message": hostile, "diff": hostile}], "final_git_status": " M app.py"}},
            "final_response": hostile,
            "reasoning_summaries": [hostile],
        }]}
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "result.json"
            path.write_text(json.dumps(report), encoding="utf-8")
            html = generate_report(path).read_text(encoding="utf-8")
        self.assertNotIn(hostile, html)
        encoded = re.search(r'data-encoding="base64">\s*([^<]+)', html).group(1)
        payload = json.loads(base64.b64decode(encoded))
        self.assertEqual(hostile, payload["results"][0]["commits"][0]["diff"])
        self.assertEqual([hostile], payload["results"][0]["reasoning_summaries"])
        self.assertEqual(hostile, payload["results"][0]["final_response"])
        self.assertIn('detail("최종 응답 원문"', html)
        self.assertIn('open = false', html)
        self.assertIn("-old\n+new\n", payload["results"][0]["logical_changes"][0]["files"][0]["diff"])
        self.assertNotIn("do not embed", str(payload))
        self.assertIn("comparison-grid", html)
        self.assertIn("캐시 입력", html)
        self.assertNotIn('detail("명령 기록"', html)
        self.assertNotIn('src="report.js"', html)

    def test_legacy_oracle_produces_same_report_as_logical_changes(self):
        changes = {"size-kib": {"app.py": {"before": "old\n", "after": "new\n"}}}
        outputs = []
        for version, change_key, remaining_key in (
            (7, "actions", "remaining_actions"),
            (7, "logical_changes", "remaining_logical_changes"),
        ):
            with self.subTest(version=version), tempfile.TemporaryDirectory() as root:
                report = {"schema_version": version, "results": [{
                    "case": "staged-only", "oracle": {
                        change_key: changes, remaining_key: ["name-heading"],
                    },
                }]}
                path = Path(root) / "result.json"
                path.write_text(json.dumps(report), encoding="utf-8")
                html = generate_report(path).read_text(encoding="utf-8")
                encoded = re.search(r'data-encoding="base64">\s*([^<]+)', html).group(1)
                outputs.append(json.loads(base64.b64decode(encoded)))
        self.assertEqual(outputs[0], outputs[1])
        self.assertEqual(7, outputs[0]["schema_version"])
        self.assertEqual("size-kib", outputs[0]["results"][0]["logical_changes"][0]["id"])
        self.assertEqual(1, len(outputs[0]["results"][0]["remaining_logical_changes"]))

    def test_unknown_results_are_not_shown_as_zero_commits(self):
        payload = report_payload({"results": [{"case": "complex", "status": "harness_error"}]})
        self.assertIsNone(payload["results"][0]["commits"])
        self.assertIsNone(payload["results"][0]["expected_count"])


    def test_command_summary_counts_commands_without_guessing_scripts(self):
        summary = command_summary([
            {"id": "a", "command": 'git status && git diff', "exit_code": 0},
            {"id": "a", "command": 'git status && git diff', "exit_code": 0},
            {"command": 'git -C repo commit -m "read git diff; then commit"', "exit_code": 1},
            {"command": 'rg --files', "exit_code": 0},
            {"command": 'Get-Content README.md', "exit_code": 0},
            {"command": 'python -c "print(123)"', "exit_code": 0},
        ])
        self.assertEqual(summary["categories"], {"Git 상태와 변경 확인": 2, "커밋 명령": 1,
            "파일과 폴더 탐색": 1, "내용 읽기와 검색": 1, "기타 실행": 1})
        self.assertEqual(summary["failed_executions"], 1)
        self.assertEqual(summary["executions"], 5)
        self.assertIsNone(command_summary(None))
        self.assertEqual(["Git 상태와 변경 확인"] * 2,
                         command_categories('powershell.exe -Command "git status; git diff"'))
        self.assertEqual(["커밋 명령"], command_categories("bash -lc \"git commit -m 'fix: A; B'\""))
        self.assertEqual(["기타 실행"], command_categories('pwsh -Command "$x = 1; git status"'))


if __name__ == "__main__":
    unittest.main()
