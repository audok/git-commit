"""Parse recorded shell invocations for report summaries; never execute them."""
from __future__ import annotations
import re

_SHELL_WORD_RE = re.compile(r'''"(?:\\.|[^"])*"|'(?:''|[^'])*'|[^\s;&|(){}]+''')


_ENV_ASSIGNMENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=.*$", re.DOTALL)


_SHELL_CONTROL_CHARS = frozenset(";&|(){}\r\n")


_CMD_EXECUTABLES = {"cmd", "cmd.exe"}


_ENV_EXECUTABLES = {"env", "env.exe"}


_ENV_OPTIONS_WITH_VALUE = {
    "-C",
    "-S",
    "-u",
    "--argv0",
    "--chdir",
    "--split-string",
    "--unset",
}


_POWERSHELL_EXECUTABLES = {"powershell", "powershell.exe", "pwsh", "pwsh.exe"}


_POSIX_SHELL_EXECUTABLES = {
    "bash",
    "bash.exe",
    "dash",
    "dash.exe",
    "fish",
    "fish.exe",
    "ksh",
    "ksh.exe",
    "sh",
    "sh.exe",
    "zsh",
    "zsh.exe",
}


_SHELL_WRAPPER_EXECUTABLES = (
    _CMD_EXECUTABLES | _POWERSHELL_EXECUTABLES | _POSIX_SHELL_EXECUTABLES
)


_CMD_COMMAND_FLAGS = {"/c", "/k"}


_POWERSHELL_COMMAND_FLAGS = {"-c", "-command", "-commandwithargs"}


_MAX_SHELL_WRAPPER_DEPTH = 4


def _unquote_shell_word(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
        return value[1:-1]
    return value


def _shell_segments(command: str) -> tuple[str, ...]:
    segments: list[str] = []
    start = 0
    quote: str | None = None
    index = 0
    while index < len(command):
        character = command[index]
        if quote is not None:
            if character == quote:
                if quote == "'" and index + 1 < len(command) and command[index + 1] == quote:
                    index += 2
                    continue
                quote = None
            elif (
                character in {"\\", "`", "^"}
                and index + 1 < len(command)
                and command[index + 1] == quote
            ):
                index += 2
                continue
        elif character in {'"', "'"}:
            quote = character
        elif character in _SHELL_CONTROL_CHARS:
            segment = command[start:index].strip()
            if segment:
                segments.append(segment)
            start = index + 1
        index += 1

    segment = command[start:].strip()
    if segment:
        segments.append(segment)
    return tuple(segments)


def _executable_name(value: str) -> str:
    return value.replace("\\", "/").rsplit("/", 1)[-1].casefold()


def _executable_stem(value: str) -> str:
    name = _executable_name(value)
    for suffix in (".exe", ".cmd", ".bat"):
        if name.endswith(suffix):
            return name[:-len(suffix)]
    return name


def _is_shell_command_flag(executable: str, value: str) -> bool:
    normalized = value.casefold()
    if executable in _CMD_EXECUTABLES:
        return normalized in _CMD_COMMAND_FLAGS
    if executable in _POWERSHELL_EXECUTABLES:
        return normalized in _POWERSHELL_COMMAND_FLAGS
    return (
        executable in _POSIX_SHELL_EXECUTABLES
        and normalized.startswith("-")
        and not normalized.startswith("--")
        and "c" in normalized[1:]
    )


def _command_invocations_from_words(
    words: list[str],
    *,
    wrapper_depth: int,
) -> tuple[tuple[str, tuple[str, ...]], ...]:
    index = 0
    while index < len(words) and _ENV_ASSIGNMENT_RE.fullmatch(words[index]):
        index += 1
    if index >= len(words):
        return ()

    raw_executable = words[index]
    executable = _executable_name(raw_executable)
    if executable in _ENV_EXECUTABLES:
        index += 1
        while index < len(words):
            value = words[index]
            if value == "--":
                index += 1
                break
            if _ENV_ASSIGNMENT_RE.fullmatch(value):
                index += 1
                continue
            if value.startswith("-"):
                option = value.split("=", 1)[0]
                index += 1
                if (
                    option in _ENV_OPTIONS_WITH_VALUE
                    and "=" not in value
                    and index < len(words)
                ):
                    index += 1
                continue
            break
        return _command_invocations_from_words(
            words[index:], wrapper_depth=wrapper_depth + 1
        )
    if executable in _SHELL_WRAPPER_EXECUTABLES:
        for flag_index in range(index + 1, len(words)):
            if _is_shell_command_flag(executable, words[flag_index]):
                payload = " ".join(words[flag_index + 1:])
                return _command_invocations(payload, _wrapper_depth=wrapper_depth + 1)
    return ((raw_executable, tuple(words[index + 1:])),)


def _command_invocations(
    command: str,
    *,
    _wrapper_depth: int = 0,
) -> tuple[tuple[str, tuple[str, ...]], ...]:
    if _wrapper_depth > _MAX_SHELL_WRAPPER_DEPTH:
        return ()
    invocations: list[tuple[str, tuple[str, ...]]] = []
    for segment in _shell_segments(command):
        words = [_unquote_shell_word(item.group(0)) for item in _SHELL_WORD_RE.finditer(segment)]
        invocations.extend(
            _command_invocations_from_words(words, wrapper_depth=_wrapper_depth)
        )
    return tuple(invocations)
