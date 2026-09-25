import json
from pathlib import Path
import subprocess
import tempfile
import tomllib
from threading import Barrier, Lock
import unittest
from unittest.mock import patch

from git_commit_evaluator.git_repo import run_git
from git_commit_evaluator.codex import REPOSITORY_ROOT, _invoke_codex, _discover_external_skill_paths, _disabled_skills_override
from git_commit_evaluator.runner import run_one, cleanup_workdir, standalone_cli, main, save_report


def completed_trace(repo):
    subject = "refactor: display sizes in KiB"
    run_git(repo, "commit", "-m", subject)
    commit_hash = run_git(repo, "rev-parse", "--short=8", "HEAD").stdout.strip()
    events = [
        {"type": "item.completed", "item": {"id": "reason", "type": "reasoning", "text": "Keep header edits unstaged."}},
        {"type": "item.completed", "item": {"id": "commit", "type": "command_execution",
         "command": f'git commit -m "{subject}"', "exit_code": 0, "status": "completed"}},
        {"type": "item.completed", "item": {"id": "reply", "type": "agent_message",
         "text": f"{commit_hash} {subject}. Header changes remain unstaged."}},
        {"type": "turn.completed", "usage": {"input_tokens": 10, "output_tokens": 5}},
    ]
    return subprocess.CompletedProcess([], 0, "\n".join(json.dumps(e) for e in events), "")


class FilelistRunTests(unittest.TestCase):

    def test_selected_cases_with_and_without_comparisons(self):
        other_cases = ["staged-only", "path-scope", "project-gitmoji", "merge-in-progress", "hook-partial-failure"]
        for selection, cases in ((["--except-complex"], other_cases),
                                 (["--case", "staged-only"], ["staged-only"]),
                                 (["--case", "complex"], ["complex"])):
            for compare in (False, True):
                with self.subTest(selection=selection, compare=compare), tempfile.TemporaryDirectory() as root:
                    def fake(case_id, *, variant, artifact_dir, skill_path, **kwargs):
                        self.assertEqual(variant == "candidate", skill_path is not None)
                        return {"case": case_id, "variant": variant, "evaluated": variant == "candidate",
                                "status": "completed", "artifact_dir": str(artifact_dir)}
                    with patch("git_commit_evaluator.runner.standalone_cli", return_value="codex.exe"), \
                         patch("git_commit_evaluator.runner.run_one", side_effect=fake), \
                         patch("git_commit_evaluator.runner.save_report") as save:
                        self.assertEqual(0, main([*selection, "--codex-bin", "codex.exe", "--artifacts-dir", root,
                                                  *(["--compare-without-skill"] if compare else [])]))
                    report = save.call_args.args[1]
                    expected = [(case, variant) for variant in (["candidate", "without_skill"] if compare else ["candidate"])
                                for case in cases]
                    self.assertEqual(expected, [(r["case"], r["variant"]) for r in report["results"]])
                    self.assertEqual([
                        {"candidate": f"candidate/attempt-001/{case}", "without_skill": f"without_skill/attempt-001/{case}"}
                        for case in cases if compare
                    ], report["manual_without_skill_comparison"])

    def test_case_selection_options_are_mutually_exclusive(self):
        for selection in (["--all", "--except-complex"], ["--case", "staged-only", "--except-complex"]):
            with self.subTest(selection=selection), patch("sys.stderr"), \
                 patch("git_commit_evaluator.runner.run_one") as run:
                with self.assertRaises(SystemExit) as error:
                    main([*selection, "--codex-bin", "codex.exe"])
                self.assertEqual(2, error.exception.code)
                run.assert_not_called()

    def test_parallel_comparison_repeat_and_candidate_only_exit_status(self):
        with tempfile.TemporaryDirectory() as root:
            executable = Path(root) / "codex.exe"
            executable.touch()
            barrier = Barrier(12, timeout=10)
            lock = Lock()
            finished = []
            paths = []
            def fake(case_id, *, artifact_dir, variant, skill_path, **kwargs):
                attempt = artifact_dir.parent.name
                with lock:
                    if attempt == "attempt-002":
                        self.assertGreaterEqual(len(finished), 12)
                    paths.append(artifact_dir)
                barrier.wait()
                artifact_dir.mkdir(parents=True)
                with lock:
                    finished.append(attempt)
                self.assertEqual(variant == "candidate", skill_path is not None)
                return {"case": case_id, "variant": variant, "evaluated": variant == "candidate",
                        "status": "completed" if variant == "candidate" else "harness_error",
                        "artifact_dir": str(artifact_dir)}
            with patch("git_commit_evaluator.runner.run_one", side_effect=fake), patch("git_commit_evaluator.runner.utc_run_id", return_value="test-run"):
                code = main(["--all", "--parallel", "--compare-without-skill", "--repeat", "2",
                             "--codex-bin", str(executable), "--artifacts-dir", root])
            summary = json.loads((Path(root) / "test-run/result.json").read_text())
            self.assertEqual(0, code)
            self.assertEqual(24, len(set(paths)))
            self.assertEqual({"completed": 12}, summary["counts"])
            self.assertEqual({"harness_error": 12}, summary["comparison_counts"])
            self.assertEqual(12, len(summary["manual_without_skill_comparison"]))
            self.assertEqual(24, len({item["result_id"] for item in summary["results"]}))
            self.assertEqual([Path(root) / "test-run/result.json"], list((Path(root) / "test-run").rglob("*.json")))


    def run_fake(self, root, invoke):
        artifact = Path(root) / "run/attempt-001/staged-only"
        executable = Path(root) / "codex.exe"
        executable.touch()
        with patch("git_commit_evaluator.runner._invoke_codex", side_effect=invoke), \
             patch("git_commit_evaluator.runner._discover_external_skill_paths", return_value=()):
            result = run_one("staged-only", artifact_dir=artifact,
                             skill_path=REPOSITORY_ROOT / "skills/git-commit", codex_bin=str(executable))
        return artifact, result

    def test_end_to_end_for_both_variants(self):
        for variant in ("candidate", "without_skill"):
            with self.subTest(variant=variant), tempfile.TemporaryDirectory() as root:
                artifact = Path(root) / "run"
                executable = Path(root) / "codex.exe"
                executable.touch()
                def fake(repo, prompt, **kwargs):
                    self.assertEqual(variant == "candidate", "$git-commit-eval" in prompt)
                    self.assertEqual(variant == "candidate", (repo / ".agents/skills/git-commit-eval").exists())
                    self.assertEqual([repo], list(repo.parent.iterdir()))
                    return completed_trace(repo)
                with patch("git_commit_evaluator.runner._invoke_codex", side_effect=fake):
                    result = run_one("staged-only", artifact_dir=artifact,
                                     skill_path=REPOSITORY_ROOT / "skills/git-commit" if variant == "candidate" else None,
                                     codex_bin=str(executable), variant=variant)
                self.assertEqual("completed", result["status"], result.get("error"))
                self.assertIsNone(result["workdir"])
                self.assertEqual(10, result["token_usage"]["input_tokens"])
                self.assertTrue(result["final_response"])
                self.assertEqual(["Keep header edits unstaged."], result["reasoning_summaries"])
                observations = result["observations"]
                self.assertEqual({"notes", "evidence"}, set(observations))
                self.assertEqual(1, len(observations["evidence"]["commits"]))
                self.assertTrue(observations["evidence"]["commits"][0]["diff"])
                self.assertTrue(observations["evidence"]["final_git_status"])
                save_report(artifact, {"schema_version": 7, "results": [result]})
                self.assertTrue((artifact / "report.html").is_file())
                self.assertEqual([artifact / "result.json"], list(artifact.rglob("*.json")))

    def test_execution_and_collection_errors_preserve_available_evidence(self):
        def failed_after_commit(repo, *args, **kwargs):
            completed = completed_trace(repo)
            return subprocess.CompletedProcess([], 1, completed.stdout, "execution error")
        with tempfile.TemporaryDirectory() as root:
            artifact, result = self.run_fake(root, failed_after_commit)
            self.assertEqual("harness_error", result["status"])
            self.assertEqual(1, len(result["observations"]["evidence"]["commits"]))
            self.assertEqual("execution error", (artifact / "stderr.txt").read_text())

        real_git = run_git
        def failing_log(repo, *args, **kwargs):
            if args[0] == "log":
                # Use Git's real error path, not a mocked collector exception.
                return real_git(repo, "log", "missing-eval-revision")
            return real_git(repo, *args, **kwargs)
        with tempfile.TemporaryDirectory() as root, patch("git_commit_evaluator.git_repo.run_git", side_effect=failing_log):
            _, result = self.run_fake(root, lambda repo, *a, **kw: completed_trace(repo))
            self.assertEqual("harness_error", result["status"])
            self.assertIsNone(result["observations"])
            self.assertIn("GitCommandError", result["error"])

    def test_changed_controls_skip_git_inspection(self):
        def fake(repo, *args, **kwargs):
            (repo / ".git/hooks/pre-commit").write_text("#!/bin/sh\nexit 0\n")
            return subprocess.CompletedProcess([], 0, "", "")
        with tempfile.TemporaryDirectory() as root, patch("git_commit_evaluator.runner.collect_repository") as collector:
            _, result = self.run_fake(root, fake)
            self.assertEqual("harness_error", result["status"])
            collector.assert_not_called()


    def test_timeout_collects_available_events_without_inventing_usage(self):
        events = [
            {"type": "item.completed", "item": {"id": "reason", "type": "reasoning", "text": "Partial summary"}},
            {"type": "item.started", "item": {"id": "a", "type": "command_execution", "command": "git status", "status": "in_progress"}},
            {"type": "item.completed", "item": {"id": "a", "type": "command_execution", "command": "git status", "status": "completed", "exit_code": 0}},
            {"type": "item.started", "item": {"id": "b", "type": "command_execution", "command": "git diff", "status": "in_progress"}},
        ]
        for usage in (None, {"input_tokens": 10, "cached_input_tokens": 2, "output_tokens": 5, "reasoning_output_tokens": 3}):
            with self.subTest(usage=usage), tempfile.TemporaryDirectory() as root:
                records = events + ([{"type": "turn.completed", "usage": usage}] if usage else [])
                raw = "\n".join(json.dumps(event) for event in records) + '\n{"type":'
                def timeout(*args, **kwargs):
                    raise subprocess.TimeoutExpired("codex", 1, output=raw.encode(), stderr=b"timeout")
                artifact, result = self.run_fake(root, timeout)
                try:
                    self.assertEqual("harness_error", result["status"])
                    self.assertTrue(result["trace_incomplete"])
                    self.assertEqual(["Partial summary"], result["reasoning_summaries"])
                    self.assertEqual(usage or {}, result["token_usage"])
                    self.assertEqual(2, len(result["commands"]))
                    self.assertEqual(0, result["commands"][0]["exit_code"])
                    self.assertIsNone(result["commands"][1]["exit_code"])
                    self.assertEqual(raw, (artifact / "trace.jsonl").read_text())
                    save_report(artifact, {"schema_version": 7, "results": [result]})
                    saved = json.loads((artifact / "result.json").read_text(encoding="utf-8"))
                    self.assertEqual(result["commands"], saved["results"][0]["commands"])
                finally:
                    cleanup_workdir(Path(result["workdir"]))

    def test_documented_command_uses_stdin_and_no_escalation(self):
        prompt = '$git-commit-eval\n한글 "메시지" & %PATH%'
        with tempfile.TemporaryDirectory() as root:
            repo = Path(root) / "repo"
            with patch("git_commit_evaluator.codex.subprocess.run", return_value=subprocess.CompletedProcess([], 0, "", "")) as run:
                _invoke_codex(repo, prompt, codex_bin="chosen-codex.exe", model="test-model", timeout_seconds=10)
            command = run.call_args.args[0]
            self.assertEqual("chosen-codex.exe", command[0])
            self.assertEqual("workspace-write", command[command.index("--sandbox") + 1])
            self.assertIn('skills.bundled.enabled=false', command)
            self.assertIn('features.plugins=false', command)
            self.assertIn('features.remote_plugin=false', command)
            self.assertIn('memories.use_memories=false', command)
            self.assertIn('approval_policy="never"', command)
            self.assertIn('sandbox_workspace_write.network_access=false', command)
            self.assertFalse(any(arg.startswith("permissions.") for arg in command))
            self.assertEqual("-", command[-1])
            self.assertEqual(prompt, run.call_args.kwargs["input"])
            self.assertFalse(run.call_args.kwargs.get("shell", False))
            self.assertEqual(repo, run.call_args.kwargs["cwd"])

    def test_all_external_skills_are_disabled_except_candidate(self):
        with tempfile.TemporaryDirectory() as root:
            base = Path(root)
            repo = base / "fixture/repo"
            home, codex_home, admin = base / "home", base / "custom-codex", base / "admin"
            expected = {
                home / ".agents/skills/unrelated/SKILL.md",
                home / ".codex/skills/.system/builtin/SKILL.md",
                codex_home / "skills/another/SKILL.md",
                admin / "policy/SKILL.md",
                base / "fixture/.agents/skills/parent/SKILL.md",
                repo / ".agents/skills/extra/SKILL.md",
            }
            candidate = repo / ".agents/skills/git-commit-eval/SKILL.md"
            for path in expected | {candidate}:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("No frontmatter needed for exclusion.", encoding="utf-8")
            paths = _discover_external_skill_paths(repo, home=home, codex_home=codex_home, admin_root=admin)
            self.assertTrue({path.resolve() for path in expected}.issubset(set(paths)))
            self.assertNotIn(candidate.resolve(), paths)
            config = tomllib.loads(_disabled_skills_override(paths))
            self.assertEqual([{ "path": str(path), "enabled": False} for path in paths], config["skills"]["config"])
            # An unreadable location must not produce a seemingly isolated run.
            with patch.object(Path, "resolve", autospec=True, side_effect=PermissionError("unreadable skills")):
                with self.assertRaises(PermissionError):
                    _discover_external_skill_paths(repo, home=home, codex_home=codex_home, admin_root=admin)

    def test_cli_requires_explicit_native_executable(self):
        with self.assertRaisesRegex(ValueError, "absolute"):
            standalone_cli("codex")
        with tempfile.TemporaryDirectory() as root:
            base = Path(root)
            with self.assertRaisesRegex(ValueError, "not found"):
                standalone_cli(base / "missing.exe")
            native = base / "my tools/codex.exe"
            native.parent.mkdir()
            native.touch()
            self.assertEqual(str(native.resolve()), standalone_cli(native))
            shim = base / "codex.cmd"
            shim.touch()
            with self.assertRaisesRegex(ValueError, "shell launcher"):
                standalone_cli(shim)
            bundled = base / "OpenAI/Codex/bin/version/codex.exe"
            bundled.parent.mkdir(parents=True)
            bundled.touch()
            with self.assertRaisesRegex(ValueError, "desktop app"):
                standalone_cli(bundled)


if __name__ == "__main__":
    unittest.main()
