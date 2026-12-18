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

## Plan Commits
1. Follow the project's explicit rules for splitting or grouping changes. If none exist, plan atomic commits, each with a single reason for change.
   - Give a change its own commit if it makes sense to revert it while keeping the others.
   - Do not group changes solely by feature, file, or broader goal.
   - Within the requested scope, keep each change's required implementation, tests, and documentation together.
2. Follow the project's explicit commit message rules. Read and apply `references/commit-messages.md` only if the project has none.

## Create Commits
Repeat for each planned commit without intermediate approval or plan confirmation.
1. Prepare only the assigned changes. Leave the worktree unchanged and preserve the staging state of all other changes.
2. Immediately before committing, verify that the changes Git will actually commit match the plan and contain no excluded paths.
3. Run `git commit` as a separate command so hooks can run. Check its exit status directly. If it fails, stop committing. Do not retry or work around the failure. Keep earlier successful commits.
4. After each commit, verify that all uncommitted changes and their staging state are intact.

## Restrictions
- Review only the instructions and changes needed to commit. Perform only necessary Git operations. Do not run tests, linters, builds, or other project quality checks directly.
- Never use `--no-verify` or `--amend`. Never change Git configuration.
- Create local commits only. Never push, create or switch branches, create tags, or open pull requests.

## Report Results
- Report each created commit on a separate line in the format ``- `<short hash>` <subject>``.
- Report changes left uncommitted because they were excluded, outside the requested scope, or omitted for another reason.
- On failure, report the failed stage and its cause.
- Omit executed git commands and internal decision-making.
