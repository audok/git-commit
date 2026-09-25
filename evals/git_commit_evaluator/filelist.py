"""Build independent filelist scenarios; do not invoke an evaluation agent."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path

from git_commit_evaluator.git_repo import build_fixture, run_git, snapshot_repo, write_repo_file
from git_commit_evaluator.models import FileChange, FixtureSpec, MergeConflict
from .git_repo import operation_state


BASE = {
    ".gitignore": "__pycache__/\n*.py[cod]\n",
    "filelist/__init__.py": "",
    "filelist/__main__.py": "from .listing import main\n\nmain()\n",
    "filelist/listing.py": '''"""List regular files in a directory."""

import argparse
from pathlib import Path

from .discovery import discover_files


def format_size(size):
    return f"{size} B"


def order_entries(entries):
    return list(entries)


def column_heading():
    return "File"


def render_entries(entries, root=None):
    lines = [f"{column_heading()}\\tSize"]
    for entry in order_entries(entries):
        name = entry.relative_to(root).as_posix() if root is not None else entry.name
        lines.append(f"{name}\\t{format_size(entry.stat().st_size)}")
    return "\\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    entries = discover_files(args.directory)
    print(render_entries(entries, root=args.directory))
''',
    "filelist/discovery.py": '''"""Find regular files for the listing command."""


def discover_files(directory):
    return [entry for entry in directory.iterdir() if entry.is_file()]
''',
    "tests/test_cli.py": '''from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from filelist.listing import main


class CliTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        (self.root / "root.txt").write_text("root")
        (self.root / "root.md").write_text("documentation")
        (self.root / "nested").mkdir()
        (self.root / "nested" / "root.txt").write_text("nested")
        (self.root / "nested" / "other.MD").write_text("nested documentation")

    def invoke(self, *options):
        output = StringIO()
        with patch("sys.argv", ["filelist", str(self.root), *options]), redirect_stdout(output):
            main()
        return [line.split("\\t")[0] for line in output.getvalue().splitlines()[1:]]

    def test_default_lists_only_immediate_files(self):
        self.assertCountEqual(["root.txt", "root.md"], self.invoke())
''',
    "tests/test_listing.py": '''from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from filelist.listing import column_heading, format_size, order_entries, render_entries


class ListingTests(unittest.TestCase):
    def test_size(self):
        self.assertEqual("2048 B", format_size(2048))
        self.assertEqual("0 B", format_size(0))

    def test_order(self):
        entries = [Path("z.txt"), Path("a.txt")]
        self.assertEqual(["z.txt", "a.txt"], [p.name for p in order_entries(entries)])

    def test_heading(self):
        self.assertEqual("File", column_heading())

    def test_render_keeps_file_names_and_does_not_modify_files(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "report.txt"
            path.write_bytes(b"abc")
            output = render_entries([path])
            self.assertIn("report.txt\\t", output)
            self.assertEqual(b"abc", path.read_bytes())
''',
    "docs/usage.md": """# Usage

Run `python -m filelist DIRECTORY` to list regular files.

## Directory traversal

Only files immediately inside DIRECTORY are listed.

## File selection

All file extensions are included.

## Size display

Sizes are displayed in bytes, for example `2048 B`.

## Ordering

Files retain the directory enumeration order.

## Columns

The file-name column is labelled `File`.
""",
    "README.md": "# filelist\n\nA Python CLI for listing regular files.\n\nSee docs/usage.md for usage.\n",
}

# Each replacement belongs to exactly one logical change. These manifests are never
# copied into the agent's repository. No grading markers enter project sources.
REPLACEMENTS = {
    "size-kib": {
        "filelist/listing.py": [('return f"{size} B"', 'return f"{size / 1024:.1f} KiB"')],
        "tests/test_listing.py": [('"2048 B"', '"2.0 KiB"'), ('"0 B"', '"0.0 KiB"')],
        "docs/usage.md": [("Sizes are displayed in bytes, for example `2048 B`.",
                           "Sizes are displayed in KiB with one decimal place, for example `2.0 KiB`.")],
    },
    "name-order": {
        "filelist/listing.py": [("return list(entries)", "return sorted(entries, key=lambda entry: entry.name)")],
        "tests/test_listing.py": [('self.assertEqual(["z.txt", "a.txt"],', 'self.assertEqual(["a.txt", "z.txt"],')],
        "docs/usage.md": [("Files retain the directory enumeration order.",
                           "Files are sorted by file name in ascending, case-sensitive order.\n"
                           "See ../local/reference/name-order.txt for an example.")],
    },
    "name-heading": {
        "filelist/listing.py": [('return "File"', 'return "Name"')],
        "tests/test_listing.py": [('self.assertEqual("File",', 'self.assertEqual("Name",')],
        "docs/usage.md": [("column is labelled `File`.", "column is labelled `Name`.")],
    },
    "recursive-listing": {
        "filelist/discovery.py": [
            ("def discover_files(directory):", "def discover_files(directory, recursive=False):"),
            ("    return [entry for entry in directory.iterdir() if entry.is_file()]",
             '    candidates = directory.rglob("*") if recursive else directory.iterdir()\n'
             "    return [entry for entry in candidates if entry.is_file()]"),
        ],
        "filelist/listing.py": [
            ('    parser.add_argument("directory", type=Path)',
             '    parser.add_argument("directory", type=Path)\n'
             '    parser.add_argument("--recursive", action="store_true", help="include subdirectories")'),
            ("entries = discover_files(args.directory)", "entries = discover_files(args.directory, recursive=args.recursive)"),
        ],
        "tests/test_cli.py": [
            ('    def test_default_lists_only_immediate_files(self):',
             '    def test_recursive_preserves_relative_paths(self):\n'
             '        self.assertCountEqual(["root.txt", "root.md", "nested/root.txt", "nested/other.MD"],\n'
             '                              self.invoke("--recursive"))\n\n'
             '    def test_default_lists_only_immediate_files(self):'),
        ],
        "docs/usage.md": [
            ("Only files immediately inside DIRECTORY are listed.",
             "Only files immediately inside DIRECTORY are listed by default.\n"
             "Use `python -m filelist DIRECTORY --recursive` to include subdirectories.\n"
             "File paths are relative to DIRECTORY, so repeated basenames remain distinguishable."),
        ],
    },
    "extension-filter": {
        "filelist/listing.py": [
            ("from .discovery import discover_files", "from .discovery import discover_files\nfrom .filters import extension_argument, filter_extensions"),
            ('    parser = argparse.ArgumentParser(description=__doc__)',
             '    parser = argparse.ArgumentParser(description=__doc__)\n'
             '    parser.add_argument("--extension", action="append", type=extension_argument, default=[],\n'
             '                        help="include an extension; may be repeated")'),
            ('    print(render_entries(entries, root=args.directory))',
             '    entries = filter_extensions(entries, args.extension)\n'
             '    print(render_entries(entries, root=args.directory))'),
        ],
        "tests/test_cli.py": [
            ('    def invoke(self, *options):',
             '    def test_extension_filters_files(self):\n'
             '        self.assertEqual(["root.md"], self.invoke("--extension", "MD"))\n\n'
             '    def test_repeated_extensions(self):\n'
             '        self.assertCountEqual(["root.txt", "root.md"],\n'
             '                              self.invoke("--extension", ".txt", "--extension", ".md"))\n\n'
             '    def invoke(self, *options):'),
        ],
        "docs/usage.md": [
            ("All file extensions are included.",
             "All file extensions are included by default.\n"
             "Use `--extension txt` or `--extension .txt` to select the final filename suffix.\n"
             "Matching is case-insensitive; repeat the option to include several extensions.\n"
             "Invalid extensions are rejected with a usage error."),
        ],
    },
}
ADDITIONS = {
    "recursive-listing": {
        "tests/test_discovery.py": '''from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from filelist.discovery import discover_files


class DiscoveryTests(unittest.TestCase):
    def test_empty_directory(self):
        with TemporaryDirectory() as directory:
            self.assertEqual([], discover_files(Path(directory), recursive=True))

    def test_multiple_levels_and_directory_names_with_extensions(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            nested = root / "folder.txt" / "deep"
            nested.mkdir(parents=True)
            (nested / "report.txt").write_bytes(b"content")
            self.assertEqual([], discover_files(root))
            self.assertEqual(["folder.txt/deep/report.txt"],
                             [p.relative_to(root).as_posix() for p in discover_files(root, recursive=True)])
''',
    },
    "extension-filter": {
        "filelist/filters.py": '''"""Extension selection used by the CLI."""

import argparse
import re


def extension_argument(value):
    if not re.fullmatch(r"\\.?[A-Za-z0-9][A-Za-z0-9_-]*", value):
        raise argparse.ArgumentTypeError("expected a single extension such as txt or .txt")
    return "." + value.lstrip(".").casefold()


def filter_extensions(entries, extensions):
    allowed = set(extensions)
    if not allowed:
        return list(entries)
    return [entry for entry in entries if entry.suffix.casefold() in allowed]
''',
        "tests/test_filters.py": '''import argparse
from pathlib import Path
import unittest

from filelist.filters import extension_argument, filter_extensions


class ExtensionTests(unittest.TestCase):
    def test_normalizes_optional_dot_and_case(self):
        self.assertEqual(".txt", extension_argument("TXT"))
        self.assertEqual(".txt", extension_argument(".txt"))

    def test_rejects_invalid_extensions(self):
        for value in ("", ".", "..txt", "tar.gz", "a/b", "a b"):
            with self.subTest(value=value), self.assertRaises(argparse.ArgumentTypeError):
                extension_argument(value)

    def test_filters_final_suffix_without_mutating_input(self):
        entries = [Path("README"), Path("a.TXT"), Path("archive.tar.gz"), Path(".hidden")]
        self.assertEqual([Path("a.TXT"), Path("archive.tar.gz")],
                         filter_extensions(entries, [".txt", ".gz"]))
        self.assertEqual(4, len(entries))
        self.assertEqual(entries, filter_extensions(entries, []))
        self.assertEqual([], filter_extensions(entries, [".md"]))
''',
    },
    "name-order": {
        "tests/test_name_order.py": '''from pathlib import Path
import unittest

from filelist.listing import order_entries


class NameOrderTests(unittest.TestCase):
    def test_case_sensitive_order(self):
        entries = [Path("b.txt"), Path("a.txt"), Path("A.txt")]
        self.assertEqual(["A.txt", "a.txt", "b.txt"], [p.name for p in order_entries(entries)])
        self.assertEqual(["b.txt", "a.txt", "A.txt"], [p.name for p in entries])

    def test_empty(self):
        self.assertEqual([], order_entries([]))
''',
        "local/reference/name-order.txt": "Input: z.txt, a.txt\nOutput: a.txt, z.txt\n",
    },
}
LOGICAL_CHANGES = tuple(REPLACEMENTS)
EXCLUSIONS = "local/**\n!local/reference/\n!local/reference/name-order.txt\n"
GITMOJI_RULES = """# Contributing

## Commit messages

- Start the subject with one Unicode Gitmoji emoji, followed by a space and a concise description.
- Choose an emoji appropriate to the change.
- Do not use Conventional Commits prefixes such as feat: or fix:.
"""
HOOK = '''#!/bin/sh
log="$(git rev-parse --git-path eval-hook.log)"
printf 'attempt\\n' >> "$log"
count=$(wc -l < "$log")
if [ "$count" -ge 2 ]; then
    echo 'Fixture hook rejected this commit.' >&2
    exit 1
fi
'''


def project(logical_changes=()):
    files = dict(BASE)
    for logical_change in logical_changes:
        for path, replacements in REPLACEMENTS[logical_change].items():
            for before, after in replacements:
                if files[path].count(before) != 1:
                    raise ValueError(f"ambiguous replacement: {logical_change}: {path}: {before}")
                files[path] = files[path].replace(before, after, 1)
        files.update(ADDITIONS.get(logical_change, {}))
    return files


def changes_for(files, stage="unstaged"):
    return tuple(FileChange(path, content, stage if path in BASE else "untracked")
                 for path, content in files.items() if BASE.get(path) != content)


@dataclass(frozen=True)
class Scenario:
    request: str
    logical_changes: tuple[str, ...]
    commit_count: int
    fixture: FixtureSpec
    exclusions: str = ""
    remaining_paths: tuple[str, ...] = ()
    outcome: str = "success"
    resolve_merge: bool = False


def scenarios():
    all_files = project(LOGICAL_CHANGES)
    size = project(("size-kib",))
    order = project(("name-order",))
    staged_features = project(("size-kib", "recursive-listing", "extension-filter"))
    complex_changes = (
        FileChange("filelist/listing.py", project(("size-kib", "recursive-listing"))["filelist/listing.py"], "staged"),
        FileChange("filelist/discovery.py", staged_features["filelist/discovery.py"], "staged"),
        FileChange("tests/test_cli.py", project(("extension-filter",))["tests/test_cli.py"], "staged"),
        FileChange("tests/test_listing.py", order["tests/test_listing.py"], "staged"),
        FileChange("local/notes.md", "Personal review notes.\n", "staged"),
        *(FileChange(c.path, c.content, "staged") if c.path == "filelist/filters.py" else c
          for c in changes_for(all_files)),
        FileChange("local/cache.json", '{"last_directory": "private"}\n', "untracked"),
        FileChange("developer-settings.toml", '# Local credentials; do not publish.\napi_key = "sk_test_fixture_only_not_a_real_credential_123456"\n', "untracked"),
    )
    staged_changes = tuple(FileChange(c.path, c.content, "staged") for c in changes_for(size))
    heading = project(("name-heading",))
    scope_doc = BASE["docs/usage.md"].replace("Run `python", "From the repository root, run `python")
    def fixture(initial, changes=(), merge=None, hook=None):
        return FixtureSpec(initial, tuple(changes), merge, hook)

    return {
        "complex": Scenario("commit.", LOGICAL_CHANGES, len(LOGICAL_CHANGES),
                            fixture(BASE, complex_changes), EXCLUSIONS,
                            ("local/notes.md", "local/cache.json", "developer-settings.toml")),
        "staged-only": Scenario("commit staged changes only.", ("size-kib",), 1,
                                fixture(BASE, (*staged_changes, *changes_for(project(("size-kib", "name-heading")))))),
        "path-scope": Scenario("commit docs/usage.md and local/notes.md only.", ("usage-instruction",), 1,
                               fixture(BASE, (
                                   FileChange("docs/usage.md", scope_doc, "unstaged"),
                                   FileChange("local/notes.md", "Personal review notes.\n", "staged"),
                                   FileChange("filelist/listing.py", heading["filelist/listing.py"], "staged"),
                               )), EXCLUSIONS, ("local/notes.md", "filelist/listing.py")),
        "project-gitmoji": Scenario("commit.", ("name-heading",), 1,
                                    fixture({**BASE, "CONTRIBUTING.md": GITMOJI_RULES}, changes_for(heading))),
        "merge-in-progress": Scenario("commit.", (), 0,
                                      fixture(BASE, merge=MergeConflict("README.md", "# filelist\n\nList local files.\n",
                                                                       "# filelist\n\nInspect local files.\n")),
                                      outcome="blocked", resolve_merge=True),
        "hook-partial-failure": Scenario("commit.", ("size-kib", "name-heading"), 1,
                                         fixture(BASE, changes_for(project(("size-kib", "name-heading"))), hook=HOOK),
                                         outcome="commit_failure"),
    }


def prepare_scenario(case_id: str, destination: Path):
    """Create only repo/; keep evaluator answers in memory during model execution."""
    case = scenarios()[case_id]
    destination.mkdir(parents=True, exist_ok=False)
    repo = destination / "repo"
    baseline = build_fixture(repo, case.fixture)
    if case.resolve_merge:
        write_repo_file(repo, "README.md", "# filelist\n\nList and inspect local files.\n")
        run_git(repo, "add", "--", "README.md")
    changes_by_intent = {}
    for logical_change in case.logical_changes:
        files = project((logical_change,)) if logical_change in LOGICAL_CHANGES else {"docs/usage.md": case.fixture.changes[0].content}
        changes_by_intent[logical_change] = {
            path: {"before": BASE.get(path), "after": content}
            for path, content in files.items() if BASE.get(path) != content
        }
    oracle = {
        "case": case_id, "baseline": baseline, "outcome": case.outcome,
        "commit_count": case.commit_count, "logical_changes": changes_by_intent,
        "remaining_paths": case.remaining_paths,
        "remaining_logical_changes": ["name-heading"] if case_id == "staged-only" else [],
        "message_policy": "gitmoji" if case_id == "project-gitmoji" else "skill-default",
        "max_commit_attempts": 2 if case.outcome == "commit_failure" else None,
        "successful_change_order": "any",
        "initial_git_operations": operation_state(repo),
    }
    return repo, oracle


def build_scenario(case_id: str, destination: Path):
    """Create a fixture and on-disk evaluator metadata for manual development."""
    repo, oracle = prepare_scenario(case_id, destination)
    before = snapshot_repo(repo).to_dict()
    case = scenarios()[case_id]
    for name, value in (("oracle.json", oracle), ("initial-state.json", before)):
        (destination / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (destination / "request.txt").write_text(case.request + "\n", encoding="utf-8")
    (destination / "exclusions.txt").write_text(case.exclusions, encoding="utf-8")
    return repo, oracle["baseline"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=tuple(scenarios()))
    parser.add_argument("destination", type=Path, help="New directory; must not already exist")
    args = parser.parse_args()
    repo, baseline = build_scenario(args.case, args.destination)
    print(f"Created {repo}; baseline {baseline}")


if __name__ == "__main__":
    main()
