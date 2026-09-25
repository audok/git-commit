## Commit Granularity
Create atomic commits, each capturing a single reason for change.

If it makes sense to revert a particular change while keeping the others, put it in a separate commit. Do not group changes solely because they belong to the same feature or file or serve a shared broader purpose.

## Commit Message Structure
Commit messages must follow the Conventional Commits 1.0.0 format.

```text
<type>[optional scope][optional !]: <description>

[optional body]

[optional footer(s)]
```

- A `scope` is optional and must be a noun describing the affected section of the codebase, enclosed in parentheses.
- Indicate a breaking change with `!` before the colon or a `BREAKING CHANGE: <description>` footer; when using `!`, clearly state the backward-incompatible change in the description.

## Type Selection
Decide the commit boundaries first, then select the most appropriate `type` below for each commit's purpose. Do not use `type` to decide how to group or split changes.

- `feat`: A new feature
- `fix`: A bug fix
- `refactor`: A code change that neither fixes a bug nor adds a feature
- `perf`: A code change that improves performance
- `test`: Adding missing tests or correcting existing tests
- `docs`: Documentation-only changes
- `build`: Changes that affect the build system or external dependencies
- `ci`: Changes to CI configuration files and scripts

## Revert Commits
Use the following format when reverting a previous commit:
```text
revert: <reverted commit header>
```

The `body` must include the SHA of the reverted commit and the reason for reverting it.
```text
This reverts commit <commit SHA>.

<reason for reverting the commit>
```

## Description Guidelines
- Use the imperative mood, start with a lowercase letter, and omit the trailing period.
- Keep the entire header within 50 characters whenever possible without sacrificing meaning.
- Clearly describe the target and outcome; avoid vague descriptions such as `update code`, `fix bug`, or `make changes`.
- When including an issue number, also explain what changed.

## Body Guidelines
- The `body` may be omitted for simple, self-explanatory changes.
- Use the `body` to explain context and reasoning that are not apparent from the code. Include the prior problem, why the change was needed, why the solution was chosen, and important constraints, trade-offs, or alternatives considered and rejected.
- Do not repeat the code or diff verbatim. Explain the essentials so readers can understand them without opening external links.
- Wrap lines at approximately 72 characters for readability.
