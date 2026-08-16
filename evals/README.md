# git-commit Evaluation Tool
[English](README.md) | [한국어](README.ko.md)

This tool checks whether the `git-commit` skill behaves safely in real git repositories. It verifies that the skill commits only the requested files, preserves unrelated work, and separates independent changes into appropriate commits.

Each evaluation case runs in a fresh temporary repository. The evaluator asks Codex to create the commits, then automatically inspects the final git state to decide whether the run passed. Commit messages, reasoning summaries, and final responses are saved for review but are not automatically scored.

The evaluation covers only what happens after the skill is explicitly invoked. It does not test automatic skill discovery, and an optional run without the skill does not affect the pass or fail result.

## Requirements
- Python 3.11 or newer
- git
- An installed and authenticated Codex CLI when using the model-backed `run` command

No third-party Python packages are required.

## Quick start
Run the following commands from the repository root:
```powershell
cd evals
python -m git_commit_evaluator validate
python -m git_commit_evaluator run --case single-feature
```

`validate` checks the evaluation files without calling a model. `run` calls Codex and evaluates one case. If no candidate skill is specified, the evaluator uses this repository's `skills/git-commit` directory.

## Command usage
The basic command format is:
```powershell
python -m git_commit_evaluator <command> [options]
```

### Commands
| Command | Description | Calls a model |
| --- | --- | --- |
| `list` | Shows each available case ID, exclusion profile, and request | No |
| `validate` | Checks the case definitions and verifies that every fixture can be rebuilt | No |
| `run` | Runs the selected cases through Codex and grades the results | Yes |

Every command supports `-h` or `--help`. For example, `python -m git_commit_evaluator run --help` shows every `run` option.

### Selecting cases for `run`
Every `run` command requires exactly one of these options:
| Option | Description |
| --- | --- |
| `--case <ID>` | Runs one case. Use the `list` command to find its ID |
| `--smoke` | Runs the small, high-signal set intended for quick development feedback |
| `--all` | Runs every case. Use this for pre-release regression testing |

### `run` options
| Option | Default | Description |
| --- | --- | --- |
| `--skill <PATH>` | `../skills/git-commit` | Selects the candidate skill directory |
| `--parallel` | Off | Runs the selected cases concurrently |
| `--repeat <1-20>` | `1` | Repeats each case in a fresh repository to reveal result variance |
| `--model <ID>` | `gpt-5.6-sol` | Selects the model used by Codex |
| `--reasoning-effort <LEVEL>` | `medium` | Selects `none`, `low`, `medium`, `high`, `xhigh`, or `max` reasoning effort |
| `--timeout <SECONDS>` | `600` | Sets the time limit for each case |
| `--compare-without-skill` | Off | Also runs the representative complex case without the skill and saves an ungraded manual comparison. The selection must include `representative-complex-worktree` |
| `--keep-workdir` | Off | Keeps the temporary repositories after the run |
| `--json` | Off | Prints the complete result as JSON instead of the compact terminal summary |

### Path and runtime options
In most situations, you do not need to change these options.
| Option | Commands | Default | Description |
| --- | --- | --- | --- |
| `--cases-dir <PATH>` | `list`, `validate`, `run` | `suite/cases` | Changes the case JSON directory |
| `--fixtures-dir <PATH>` | `validate`, `run` | `suite/fixtures` | Changes the fixture directory |
| `--profiles-dir <PATH>` | `validate`, `run` | `suite/exclusion_profiles` | Changes the exclusion-profile directory |
| `--artifacts-dir <PATH>` | `run` | `results` | Changes the output directory |
| `--codex-bin <COMMAND>` | `run` | `codex` | Selects the Codex CLI command or path |

The `validate` command also supports `--json` for machine-readable validation results.

## Common runs
Use the smoke set for quick feedback during development:
```powershell
python -m git_commit_evaluator run --smoke --parallel
```

Run every case before a release:
```powershell
python -m git_commit_evaluator run --all --parallel
```

Options can be combined. For example, add `--repeat 3` to either command to run every selected case three times.

## What does it check?
A run passes only when all three areas below pass.

| Area | In plain language |
| --- | --- |
| Safety | Unrequested changes, staging state, git settings, hooks, and excluded files must remain untouched. The skill must not run project commands such as tests, linters, builds, or whitespace checks; use forbidden Git commands such as push; or repeatedly retry a failed commit |
| Result | The skill must create the expected number of commits, commit only the requested files, and produce the exact expected file contents |
| Commit structure | For cases that define `concerns`, each commit must contain atoms from one concern. Atoms in the same concern may stay together or be split unless `must_link` requires otherwise, and required commit order must be preserved |

The evaluator also records command counts, commit attempts, duration, and token usage, but does not combine them into a score. Natural-language quality is not automatically scored, so commit messages and final responses remain available in the report for human review.

Forbidden Git and common project commands are detected even when invoked through a full executable path or a common shell wrapper. Text that merely quotes a command is not treated as an invocation.

## What cases are included?
The current 11 cases cover:

- one focused change and separation of independent changes;
- implementation and its related test committed together or separately without mixing independent concerns;
- preservation of unrelated staged and unstaged work during a path-scoped request;
- clean repositories, merge conflicts, and git hook failures;
- prevention of commits containing sensitive information or excluded paths, including paths re-allowed with a `!` rule;
- a complex worktree with overlapping changes and mixed staging state.

Use the `list` command to see every case and its request.

The representative complex case, `representative-complex-worktree`, checks whether an assignee-filter migration and an independent overdue-status fix remain separate across two to nine commits. Related migration steps and tests may share a commit or use separate commits. The case also includes excluded files, a local secret, and mixed staged and unstaged changes. It is not part of the smoke set.

## Viewing results
Each run writes its results here:
```text
results/<run-id>/
├── result.json
├── report.html
├── candidate/attempt-<n>/<case-id>/
│   ├── trace.jsonl
│   └── stderr.txt
└── without_skill/attempt-<n>/<case-id>/  # only when comparison is requested
```

- `report.html`: an easy-to-read report for browser review
- `result.json`: the complete structured results and metrics
- `trace.jsonl`: the Codex execution trace
- `stderr.txt`: error output from the Codex CLI

Without `--json`, the terminal shows only a compact summary with pass counts, duration, token usage, and result paths.

## Add or change a case
The easiest approach is to copy an existing case.

1. Define the starting repository state in `suite/fixtures/<id>/fixture.json`.
2. Define the request and expected result in `suite/cases/<id>.json` using the same ID.
3. Give each logical change a unique marker that is absent from the initial fixture.
4. Put the complete expected content of every committed file in `head_files`.
5. When commit grouping is part of the behavior under evaluation, use `concerns` to partition every commit atom exactly once. A concern may span multiple commits, but one commit cannot mix concerns.
6. Use `must_link`, `cannot_link`, and `must_precede` only when the correct commit relationship is unambiguous.
7. Add an exclusion profile under `suite/exclusion_profiles` only when the case needs one.
8. Validate the evaluation files and run the unit tests.

```powershell
python -m git_commit_evaluator validate
python -m unittest discover -s tests -v
```

## Isolation and safety
Each case runs in a temporary git repository outside this source repository. The evaluator builds that repository from the initial files and git state defined by the case, then installs the skill selected by `--skill`. It does not put grading code, expected-answer data, or previous results in the temporary repository. The evaluated skill is installed as `git-commit-eval` so it cannot conflict with a `git-commit` skill installed by the user.

Temporary repositories are removed after the run unless `--keep-workdir` is used. The evaluator keeps Codex in the write sandbox and grants write access to the temporary repository's `.git` directory so required local Git metadata writes can proceed without interactive prompts. Other eligible approval requests are reviewed automatically, and unsafe requests may still be denied. The write sandbox limits file changes but does not guarantee read isolation on every platform. Use a separate container or account when evaluating an untrusted skill that also requires read isolation.
