---
name: git-commit
description: Use when the user asks to commit changes in the current Git repository.
---

## Determine Scope
1. If a merge, rebase, cherry-pick, or revert is in progress or any paths are unmerged, stop and report the repository state.
2. Use only the requested scope. If unspecified, include all committable changes.
3. Inspect staged, unstaged, and untracked changes in scope. Identify excluded paths by applying the patterns in `references/exclusions.md` in order, using gitignore rules relative to the repository root.
4. Never commit changes to excluded paths or changes containing sensitive information (such as API keys, tokens, credentials, or private keys), even if staged or explicitly requested.
5. If no eligible changes remain, stop and report why without creating an empty commit.

## Create Commits
1. First check each category separately: whether project rules define commit boundaries and whether they define message requirements. Read and apply the corresponding parts of `references/guidelines.md` only for categories not covered by project rules.
2. Following the applicable commit boundary rules, first identify changes that can be reverted independently, making each as atomic as possible. Build a commit around each change with its required implementation, tests, and documentation, and verify that it includes no other changes.
3. For every planned commit, follow the steps below without pausing for approval or plan confirmation.
4. For each commit, prepare only the changes assigned to it without modifying the worktree or the staging state of other changes. Immediately before committing, verify that the staged diff contains only those changes and no excluded paths.
5. Run each `git commit` as a separate command to observe its exit status directly and allow hooks to run. On failure, stop without retrying or bypassing the failure; preserve prior successful commits.
6. After each commit, verify that the remaining changes and staging state are preserved.

## Restrictions
- Perform only the change inspections and Git operations needed to create commits. Do not directly run project quality checks such as tests, linters, or builds.
- Never use `--no-verify`, `--amend`, or change git configuration.
- Create local commits only; never push, create or switch branches, create tags, or create pull requests.

## Report Results
- Report each created commit on a separate line in the format ``- `<short hash>` <subject>``.
- Report changes left uncommitted because they were excluded, outside the requested scope, or omitted for another reason.
- On failure, report the failed stage and its cause.
- Omit executed git commands and internal decision-making.
