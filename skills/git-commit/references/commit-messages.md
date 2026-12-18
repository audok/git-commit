## Commit Message Structure
Follow the Conventional Commits 1.0.0 format.

```text
<type>[optional scope][optional !]: <description>

[optional body]

[optional footer(s)]
```

- The optional `scope` is a noun in parentheses naming the affected part of the codebase.
- Mark a breaking change with `!` before the colon or a `BREAKING CHANGE: <description>` footer. When using `!`, state in the description what breaks backward compatibility.

## Type Selection
Decide commit boundaries first, then choose the single `type` below that best fits each commit's purpose. Do not group or split changes by `type`.

- `feat` for a new feature
- `fix` for a bug fix
- `refactor` for code changes that neither fix a bug nor add a feature
- `perf` for code changes that improve performance
- `test` for adding missing tests or updating existing ones
- `docs` for documentation-only changes
- `build` for changes to the build system or external dependencies
- `ci` for changes to CI configuration files or scripts

## Revert Commits
When reverting a commit, use this format. Always include the original commit's SHA and the reason for reverting it.
```text
revert: <reverted commit header>

This reverts commit <commit SHA>.

<reason for reverting the commit>
```

## Description Guidelines
- In English, use the imperative mood and start with a lowercase letter.
- In Korean, use a noun phrase.
- Do not end with a period.
- Keep the entire header within 50 characters when possible without losing meaning.
- Clearly state what changed and the outcome. Avoid vague descriptions such as `update code`, `fix bug`, or `make changes`.

## Body Guidelines
- You may omit the `body` for simple, self-explanatory changes.
- Explain the context and reasoning that are not clear from the code alone. Do not repeat the code or diff, and do not rely on external links.
- Wrap lines at about 72 characters.
