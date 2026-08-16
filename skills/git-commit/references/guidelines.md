## Commit Granularity
Each commit should contain one self-contained, atomic logical change where possible; split independent changes into separate commits.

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
Select the single most appropriate `type` based on the primary purpose of the change.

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
- Pair any issue number with a substantive description.

## Body Guidelines
- The `body` may be omitted for simple, self-explanatory changes.
- Use the `body` to explain context and decisions not evident from the code, including the prior problem, necessity, solution choice, and material constraints, trade-offs, or rejected alternatives.
- Keep the essential explanation self-contained without repeating the code or diff or relying on external links.
- Wrap lines at approximately 72 characters for readability.
