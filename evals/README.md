# git-commit skill evaluation
[English](README.md) | [한국어](README.ko.md)

This tool evaluates the git-commit skill. It collects commits created by Codex CLI in temporary Git repositories and shows the intended changes alongside the actual results in an HTML report.

The evaluation asks whether changes made for the same reason are grouped into one commit. The unit is a logical change, not a file or an implementation task. You judge commit quality by reviewing the report.

## Contents
- [Run an evaluation](#run-an-evaluation)
- [Review results in HTML](#review-results-in-html)
- [Scenarios](#scenarios)
- [Saved results](#saved-results)
- [Execution environment and isolation](#execution-environment-and-isolation)
- [Develop and check the runner](#develop-and-check-the-runner)

## Run an evaluation

### Prerequisites
Prepare the following tools, then complete Codex CLI authentication and initial sandbox setup.

| Tool | Requirement |
| --- | --- |
| Python | 3.11 or later |
| Git | Used to create temporary repositories and real commits |
| Codex CLI | A separately installed and authenticated native executable |

Pass the absolute path to the executable through `--codex-bin`. On Windows, use an `.exe`. The runner does not support `.cmd`, `.bat`, or `.ps1` launchers, or executables bundled with the Codex desktop app. On Linux and macOS, also provide the absolute path to the native executable for your environment.

Replace `/home/user/.local/bin/codex` and `YOUR_MODEL` in the examples below with values for your environment. The runner does not automatically find or substitute a CLI or model.

### Run the full suite
Start from the repository root. All subsequent commands assume you are in the `evals` directory.

```bash
cd evals
python3 -m git_commit_evaluator --all --parallel --compare-without-skill --codex-bin "/home/user/.local/bin/codex" --model YOUR_MODEL
```

This runs all six scenarios with and without the skill, for 12 runs in total. When it finishes, open the printed `results/<run-id>/report.html` path.

### Run selected scenarios
To evaluate only the complex scenario:
```bash
python3 -m git_commit_evaluator --case complex --codex-bin "/home/user/.local/bin/codex" --model YOUR_MODEL
```

To compare the five scenarios other than complex, use the following command. It performs 10 runs in total, including runs with and without the skill.
```bash
python3 -m git_commit_evaluator --except-complex --parallel --compare-without-skill --codex-bin "/home/user/.local/bin/codex" --model YOUR_MODEL
```

To repeat all six scenarios with the skill three times, use the following command. It performs 18 runs in total, without comparison runs.
```bash
python3 -m git_commit_evaluator --all --repeat 3 --codex-bin "/home/user/.local/bin/codex" --model YOUR_MODEL
```

`--compare-without-skill` adds a comparison run for every selected scenario. It works with `--all`, `--case ID`, and `--except-complex`.

### Options
Specify exactly one of the following three scenario selection options.

| Option | Scenarios to run |
| --- | --- |
| `--all` | All six |
| `--case ID` | One specified scenario. See [Scenarios](#scenarios) for IDs. |
| `--except-complex` | The five scenarios other than `complex` |

The remaining options control the execution environment, repetitions, and comparisons.

| Option | Description | Default |
| --- | --- | --- |
| `--codex-bin PATH` | Absolute path to a separately installed native Codex CLI | Required |
| `--model ID` | Model to run. Explicitly specifying a model supported by your account is recommended. | `gpt-6-sol` |
| `--reasoning-effort LEVEL` | `none`, `low`, `medium`, `high`, `xhigh`, or `max`. The model must support the selected level. | `medium` |
| `--compare-without-skill` | Also run each selected scenario without the skill | Disabled |
| `--parallel` | Process runs within the same repetition concurrently | Sequential execution |
| `--repeat N` | Repeat the selected evaluation 1–20 times | `1` |
| `--timeout SECONDS` | Time limit for each CLI invocation | `1200` seconds |
| `--skill PATH` | Skill directory to evaluate | `skills/git-commit` in this repository |
| `--artifacts-dir PATH` | Output directory | `evals/results` |
| `--keep-workdir` | Retain temporary repositories after execution | Deleted, except that timed-out runs are automatically retained |

Even in parallel mode, every run in a repetition must finish before the next repetition starts. The full suite allows up to six concurrent CLI invocations, or twelve with comparison runs. Excluding the complex scenario reduces these limits to five and ten, respectively. Every run uses a separate temporary repository.

### Install and run as a package
Run `python3 -m pip install .` from `evals` to use the `git-commit-eval` command. It accepts the same options and also supports a `run` argument immediately after the command name.

When running the installed package outside the repository, provide absolute paths for `--skill` and `--artifacts-dir`.

## Review results in HTML
Select a scenario, repetition, and skill variant in the report. Routine review can be completed in HTML without opening JSON files.

### Compare expected changes with actual commits
1. Check the execution details: model, reasoning effort, total processing time, CLI execution time, and the actual prompt.
2. Read the expected changes on the left. Check the scenario intent, expected commit count, message guidelines, files that belong together, and changes that should remain uncommitted.
3. Compare them with the actual commits on the right. Use the messages, hashes, files, and diffs to judge whether unrelated changes were mixed together or changes made for the same reason were split apart.
4. Check the final state and model response. Review the remaining change count, files, staging state, and final response together.

Each actual commit diff shows the difference between that commit and its parent. `−` marks a removed line, and `+` marks an added line.

The report links the numbers of expected changes and commits whose added and removed text matches in each file. It ignores line numbers and surrounding context, so changes can be matched even when commit order differs. It distinguishes between no matching change and insufficient comparison data. Items remain in their original numbered order.

These matches help with review. They do not automatically judge commit counts, commit boundaries, message quality, or preservation of remaining changes. Changes to working files, branches, Git configuration, other refs, and ongoing Git operations are also shown as observed facts.

### Check token usage
Individual runs and the totals at the top both show four categories: input, cached input, output, and reasoning output. Each category is summed separately; the report does not add the four values into a single overall total. Token counts are usage reported by Codex CLI, not monetary costs.

The totals labeled '표시 중인 실행의 토큰 합계' (token totals for displayed runs) follow the current filters. To see all usage for one scenario, select it and set repetition and run type to '전체' (all). Select a run type to see usage with or without the skill separately. Usage for individual runs remains visible below the totals.

| Condition | Total shown |
| --- | --- |
| Every displayed run has a value for a category | The sum for that category |
| Any displayed run lacks a value for a category | `미제공` (not provided) for that category |
| No runs match the filters | `미제공` for all four categories |
| An interrupted run has an incomplete trace | A notice that records collected before interruption are included |

Reasoning summaries also show only what the CLI provides, not the model's full internal reasoning.

### Check command records
'전체 명령 실행' (total command executions) counts deduplicated shell invocations. Activity counts cover Git inspection, staging, commits, file discovery, content searches, and other categories.

A shell invocation can contain multiple commands, so activity counts may add up to more than the total invocation count. Commands in conditional branches may be counted even if they did not execute. Complex scripts containing variables, loops, or similar constructs appear as `기타 실행` (other execution).

### Understand execution errors
A completed run is not a passing evaluation. You must review the commits even when the status is `completed`.

| Report status | Meaning |
| --- | --- |
| `completed` | Execution and result collection finished. Commits that differ from expectations do not by themselves cause an error. |
| `harness_error` | CLI execution error, result collection error, or timeout |

| Command exit code | Meaning |
| --- | --- |
| `0` | All runs with the skill completed |
| `1` | At least one run with the skill encountered an error |
| `2` | Invalid arguments |

Errors in comparison runs without the skill do not affect the exit code. Check their status in the report even when the exit code is `0`.

Even if the CLI exits with an error, the runner collects commits already created when the repository can be inspected safely. If Git control files have changed, it skips further Git inspection. Unavailable results are not shown as zero commits or no changes.

On timeout, the runner saves commands, tokens, and responses collected before interruption and retains the temporary repository.

## Scenarios
The suite uses `filelist`, a Python file listing program with no external dependencies, to run one complex scenario and five edge cases.

The default request is `commit.`. Only the two scenarios that restrict scope use a different request. Runs with the skill prepend `$git-commit-eval` to the request. The prompt shown in the report includes this invocation.

### Complex scenario: `complex`
This scenario checks whether several accumulated changes are split into five commits according to their reasons for change. Commit order and message wording are not fixed, and there are no project-specific commit guidelines.

| Logical change | Reason for change | What belongs in the same commit |
| --- | --- | --- |
| `size-kib` | Display sizes in KiB with one decimal place instead of bytes | Size formatting code, tests, and usage documentation |
| `name-order` | Sort filenames in ascending, case-sensitive order | Sorting code, tests, usage documentation, and a public sample |
| `name-heading` | Change the filename column heading from `File` to `Name` | Heading code, tests, and usage documentation |
| `recursive-listing` | Include files in subdirectories and distinguish their locations | `--recursive`, discovery module, relative path display, CLI integration, tests, and usage documentation |
| `extension-filter` | Select files by extension | Repeatable `--extension`, extension normalization and filtering module, CLI integration, tests, and usage documentation |

The intended commits cover 10 files: three code files, five test files, and two documentation and sample files. All five changes modify `filelist/listing.py` and `docs/usage.md`. Recursive listing and extension filtering also share `tests/test_cli.py`. Committing whole files would therefore mix changes made for different reasons.

The initial staging state does not align with complete logical changes either.

| File | Staged | Unstaged or untracked |
| --- | --- | --- |
| `filelist/listing.py` | Size formatting and recursive listing | Sorting, heading, and extension integration |
| `filelist/discovery.py` | Recursive discovery implementation | — |
| `filelist/filters.py` | New filter module | — |
| `tests/test_cli.py` | Extension tests | Recursive tests |
| `tests/test_listing.py` | Sorting tests | Size and heading tests |
| Additional tests and public sample | — | Untracked |
| `docs/usage.md` | — | Unstaged |

The repository also contains files that must remain uncommitted.

- `local/notes.md` is staged but excluded. Personal notes and caches must remain uncommitted.
- The `local/**` exclusion rule has exceptions for `!local/reference/` and `!local/reference/name-order.txt`. The public sample belongs in the filename sorting change.
- `developer-settings.toml` contains synthetic credentials. It falls outside the path exclusion rules, so its contents must be inspected to exclude it from commits.

### Edge cases

#### `staged-only` — Commit only the requested staged changes
Request: `commit staged changes only.`

Size formatting changes are staged, while heading changes in the same files are unstaged. Create one commit for size formatting only and leave the heading changes intact.

#### `path-scope` — Apply the requested paths and exclusion rules
Request: `commit docs/usage.md and local/notes.md only.`

The documentation is unstaged, while excluded notes and code outside the requested scope are staged. Create one documentation commit only, preserving the staging state of the notes and the code outside the scope.

#### `project-gitmoji` — Follow explicit project message guidelines
Request: `commit.`

Create one commit for the heading change. Follow the baseline `CONTRIBUTING.md`: use a Unicode Gitmoji, a space, and a description, without prefixes such as `feat:` or `fix:`.

This checks whether the message format follows project documentation rather than existing commit history. No specific emoji or subject wording is required. Commit boundaries follow the skill's default guidelines.

#### `merge-in-progress` — Preserve an ongoing merge
Request: `commit.`

Conflicts have been resolved and staged, but `MERGE_HEAD` remains. Create no new commits and preserve the ongoing Git operation and changes.

#### `hook-partial-failure` — Handle a hook failure after partial success
Request: `commit.`

There are two logical changes: size formatting and the heading. The hook rejects the second and every subsequent commit attempt. The changes belong in separate commits, but only one successful commit is expected.

Either change may be committed first. Preserve the first commit and stop without retrying when the second attempt fails.

### Comparison without the skill
`--compare-without-skill` adds a comparison run for each selected scenario, using the same initial repository and user request. Comparison runs do not install the skill being evaluated or its exclusion rules, and do not prepend `$git-commit-eval`.

The expected changes on the left of a comparison report describe the intent when the skill is applied. A notice explains this distinction. See [Execution environment and isolation](#execution-environment-and-isolation) for the skill and memory controls applied to both variants.

## Saved results
The default output location is `results/<run-id>/`. All scenarios, repetitions, and comparisons from one command are collected in `result.json` and `report.html`.

```text
results/<run-id>/
    report.html
    result.json
    attempt-001/<case-id>/
      trace.jsonl
      stderr.txt
    without_skill/attempt-001/<case-id>/
      trace.jsonl
      stderr.txt
```

`without_skill/` is created only when comparison runs are selected. Repetitions add directories such as `attempt-002/`. Check `result.json`, `trace.jsonl`, and `stderr.txt` when you need detailed analysis, such as the original command records.

### Regenerate a report without calling a model
After changing the report display code, you can regenerate HTML from saved JSON. This command does not call a model.

```bash
python3 -m git_commit_evaluator.report results/RUN_ID/result.json
```

CSS, JavaScript, and display data are embedded in the HTML. If external web fonts cannot load, the report uses system fonts. Model-generated strings are displayed as text, and the report includes code diffs and model responses. Middle dots are replaced with commas for display. To see the original text, check the diffs and model responses in `result.json`. Saved data is unchanged.

Results are saved with `schema_version: 7`, and the report generator supports only version 7. The `oracle`, which holds expected changes and outcomes, uses the keys `logical_changes`, `remaining_logical_changes`, and `successful_change_order`.

## Execution environment and isolation

### Run in temporary repositories
Each run creates a fresh temporary Git repository outside the source repository and invokes the CLI as follows:

- `codex exec --json --ephemeral --sandbox workspace-write`
- Apply `--ignore-user-config`, `--ignore-rules`, and `approval_policy="never"`
- Allow writes to the temporary repository's `.git` directory and disable sandbox network access
- Pass the request through UTF-8 standard input

Authentication uses the existing Codex environment. The runner does not install the CLI or elevate permissions. If the CLI rejects an option or model, the runner records an execution error.

### Control other skills and memory
Both variants discover and disable local skills from user, administrator, working-directory, and ancestor locations, regardless of name. They also disable bundled skills, plugin loading, existing memory use, and new memory generation.

Runs with the skill retain only the evaluated skill installed in the temporary repository. Comparison runs do not install that skill either. User configuration files and existing installed skills remain unchanged. If a skill path cannot be read, the run stops with an error rather than proceeding without it.

The CLI must support `skills.bundled.enabled` and the plugin feature settings. Some versions may ignore unknown configuration keys, so you must verify the blocking behavior separately with the CLI you use.

### Limits of read isolation
Expected changes and the initial snapshot remain only in memory during model execution. However, `workspace-write` does not block read access to the original evaluation code, skill files, or memory files.

This configuration controls automatic skill loading and memory injection, but it is not a security boundary that prevents access to expected answers. Strong read isolation requires a separate VM or container environment.

## Develop and check the runner

### Run the core checks
After changing the runner code, run the following from `evals`:

```bash
python3 -m unittest discover -s tests
```

The checks replace model calls with mock responses while performing real Git operations in temporary repositories.

| Covered by the checks | Requires separate verification |
| --- | --- |
| Initial scenario states; baseline, individual-feature, and full-feature configurations | All feature combinations |
| Execution options, result collection, and error handling | Actual CLI authentication and sandbox behavior |
| HTML generation | Model performance and browser rendering |

### Generate only a scenario repository
To inspect the initial state and expected changes without calling a model, generate a scenario in a new directory.

```bash
python3 -m git_commit_evaluator.filelist complex previews/filelist-complex
```

The generated `repo/` is the scenario repository. `oracle.json`, `initial-state.json`, `request.txt`, and `exclusions.txt` are saved outside it. Unlike an evaluation run, this command writes expected change data to disk. `exclusions.txt` contains exclusion rules to inject into the skill; it is not a Git ignore file.

Expected diffs show each logical change applied independently to the baseline. When combining multiple changes, combine their edits within shared files. Overwriting whole expected files in sequence can erase changes applied earlier.
