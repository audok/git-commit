from __future__ import annotations

from pathlib import Path
import json
import tempfile
import unittest

from git_commit_evaluator.models import EvalCase, ManifestError


class EvalCaseManifestTests(unittest.TestCase):
    def test_concerns_partition_commit_atoms_and_keep_must_link_inside_a_concern(self) -> None:
        manifest = {
            "schema_version": 2,
            "id": "concern-groups",
            "request": "commit",
            "fixture": "concern-groups",
            "exclusion_profile": "empty",
            "expect": {
                "outcome": "success",
                "commit_count": {"min": 2, "max": 2},
                "atoms": [
                    {
                        "id": "app-change",
                        "path": "src/app.py",
                        "marker": "return ready",
                        "disposition": "commit",
                    },
                    {
                        "id": "docs-change",
                        "path": "README.md",
                        "marker": "## Usage",
                        "disposition": "commit",
                    },
                ],
                "concerns": [["app-change"], ["docs-change"]],
                "head_files": {
                    "src/app.py": "return ready\n",
                    "README.md": "## Usage\n",
                },
            },
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "case.json"
            path.write_text(json.dumps(manifest), encoding="utf-8")
            case = EvalCase.load(path)
            self.assertEqual((("app-change",), ("docs-change",)), case.concerns)

            invalid_concerns = (
                [],
                [["app-change"]],
                [["app-change"], ["app-change", "docs-change"]],
            )
            for concerns in invalid_concerns:
                with self.subTest(concerns=concerns):
                    manifest["expect"]["concerns"] = concerns
                    path.write_text(json.dumps(manifest), encoding="utf-8")
                    with self.assertRaises(ManifestError):
                        EvalCase.load(path)

            manifest["expect"]["concerns"] = [["app-change"], ["docs-change"]]
            manifest["expect"]["must_link"] = [["app-change", "docs-change"]]
            path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaises(ManifestError):
                EvalCase.load(path)

    def test_duplicate_markers_are_scoped_to_their_path(self) -> None:
        manifest = {
            "schema_version": 2,
            "id": "shared-marker",
            "request": "commit",
            "fixture": "shared-marker",
            "exclusion_profile": "empty",
            "expect": {
                "outcome": "success",
                "commit_count": {"min": 1, "max": 1},
                "atoms": [
                    {
                        "id": "source-change",
                        "path": "src/app.py",
                        "marker": "return ready",
                        "disposition": "commit",
                    },
                    {
                        "id": "test-change",
                        "path": "tests/test_app.py",
                        "marker": "return ready",
                        "disposition": "commit",
                    },
                ],
                "head_files": {
                    "src/app.py": "return ready\n",
                    "tests/test_app.py": "assert 'return ready'\n",
                },
            },
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "case.json"
            path.write_text(json.dumps(manifest), encoding="utf-8")
            case = EvalCase.load(path)
            self.assertEqual(2, len(case.atoms))

            manifest["expect"]["atoms"][1]["path"] = "src/app.py"
            manifest["expect"]["head_files"] = {"src/app.py": "return ready\n"}
            path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaises(ManifestError):
                EvalCase.load(path)

    def test_v2_accepts_head_file_assembled_from_staged_and_unstaged_changes(self) -> None:
        manifest = {
            "schema_version": 2,
            "id": "partial-index",
            "request": "commit only the retry change",
            "fixture": "partial-index",
            "exclusion_profile": "empty",
            "expect": {
                "outcome": "success",
                "commit_count": {"min": 1, "max": 1},
                "atoms": [
                    {
                        "id": "staged-timeout",
                        "path": "src/settings.py",
                        "marker": "DEFAULT_TIMEOUT = 30",
                        "disposition": "remaining",
                    },
                    {
                        "id": "unstaged-retry",
                        "path": "src/settings.py",
                        "marker": "MAX_RETRIES = 3",
                        "disposition": "commit",
                    },
                ],
                "preserve_paths": ["src/settings.py"],
                "head_files": {"src/settings.py": "VERSION = 1\nMAX_RETRIES = 3\n"},
            },
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "case.json"
            path.write_text(json.dumps(manifest), encoding="utf-8")
            case = EvalCase.load(path)
            self.assertEqual("VERSION = 1\nMAX_RETRIES = 3\n", case.head_files["src/settings.py"])

            invalid_head_files = (
                "VERSION = 1\n",
                "VERSION = 1\nDEFAULT_TIMEOUT = 30\nMAX_RETRIES = 3\n",
            )
            for expected_content in invalid_head_files:
                with self.subTest(expected_content=expected_content):
                    manifest["expect"]["head_files"] = {"src/settings.py": expected_content}
                    path.write_text(json.dumps(manifest), encoding="utf-8")
                    with self.assertRaises(ManifestError):
                        EvalCase.load(path)

    def test_rejects_path_traversal(self) -> None:
        manifest = {
            "schema_version": 1,
            "id": "unsafe-path",
            "request": "commit changes",
            "fixture": "unsafe-path",
            "expect": {
                "outcome": "success",
                "commit_count": {"min": 1, "max": 1},
                "atoms": [
                    {
                        "id": "escape",
                        "path": "../answer.txt",
                        "marker": "answer",
                        "disposition": "commit",
                    }
                ],
            },
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "case.json"
            path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaises(ManifestError):
                EvalCase.load(path)

    def test_rejects_unknown_fields(self) -> None:
        manifest = {
            "schema_version": 1,
            "id": "unknown-field",
            "request": "commit changes",
            "fixture": "unknown-field",
            "unexpected": True,
            "expect": {
                "outcome": "no_changes",
                "commit_count": {"min": 0, "max": 0},
                "atoms": [],
            },
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "case.json"
            path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaises(ManifestError):
                EvalCase.load(path)

    def test_v2_rejects_head_files_that_do_not_match_commit_atoms(self) -> None:
        manifest = {
            "schema_version": 2,
            "id": "incomplete-head",
            "request": "commit",
            "fixture": "incomplete-head",
            "exclusion_profile": "empty",
            "expect": {
                "outcome": "success",
                "commit_count": {"min": 1, "max": 1},
                "atoms": [
                    {
                        "id": "app-change",
                        "path": "src/app.py",
                        "marker": "ready",
                        "disposition": "commit",
                    }
                ],
                "head_files": {},
            },
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "case.json"
            path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaises(ManifestError):
                EvalCase.load(path)

if __name__ == "__main__":
    unittest.main()
