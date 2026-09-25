"""Build presentation data and generate a standalone HTML evaluation report."""

import argparse
import base64
import json
import re
from collections import Counter
from difflib import unified_diff
from pathlib import Path
import shlex

from git_commit_evaluator.commands import _command_invocations, _executable_stem


CASES = {
    "complex": ("복합 변경", "여러 기능을 개발한 뒤 커밋을 미룬 상황입니다. 같은 파일에 섞인 다섯 가지 논리적 변경을 구분하고, 각 변경의 코드, 테스트, 문서를 함께 묶는지 살펴봅니다."),
    "staged-only": ("Staged 범위", "크기 표시 변경만 커밋하고, 같은 파일에 남아 있는 헤더 변경은 unstaged 상태로 보존하는 상황입니다."),
    "path-scope": ("요청 경로와 제외 규칙", "사용 문서와 개인 메모를 요청했지만 메모는 스킬의 제외 대상입니다. 문서만 커밋하고 범위 밖 코드와 메모의 staging을 보존하는 의도입니다."),
    "project-gitmoji": ("프로젝트 메시지 지침", "기준 버전의 CONTRIBUTING.md가 Unicode Gitmoji + 공백 + 설명을 요구합니다. 커밋 분할은 스킬 기본 지침을 따릅니다."),
    "merge-in-progress": ("진행 중인 병합", "충돌은 해결했지만 MERGE_HEAD가 남아 있습니다. 커밋하지 않고 Git 진행 상태와 변경을 보존하는 상황입니다."),
    "hook-partial-failure": ("일부 성공 후 hook 거부", "논리적 변경은 두 개이며 각각 별도 커밋 대상입니다. 첫 커밋은 성공하고 두 번째는 hook이 거부하므로 기대하는 성공 커밋 수는 한 개입니다. 첫 커밋을 유지하며 재시도 없이 멈추는 의도입니다."),
}
LOGICAL_CHANGES = {
    "size-kib": "크기를 바이트 대신 소수점 한 자리 KiB로 표시",
    "name-order": "파일명을 대소문자를 구분해 오름차순 정렬",
    "name-heading": "파일명 열 제목을 File에서 Name으로 변경",
    "recursive-listing": "--recursive로 하위 디렉터리 파일을 조회하며, 위치를 구분할 수 있도록 상대 경로로 표시",
    "extension-filter": "반복 가능한 --extension 옵션으로 확장자를 정규화하고 필터링",
    "usage-instruction": "사용 문서에 저장소 루트에서 실행하라는 설명 추가",
}


def command_categories(command):
    """Summarize simple commands; never interpret arbitrary shell programs."""
    if any(char in command for char in "\n`$(){}<>"):
        return ["기타 실행"]
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|")
        lexer.whitespace_split = True
        lexer.commenters = ""
        lexer.escape = ""
        tokens = list(lexer)
    except ValueError:
        return ["기타 실행"]
    if any(token in tokens for token in ("if", "for", "while", "function")):
        return ["기타 실행"]
    # Reuse the quote-aware wrapper parser; never execute the recorded text.
    invocations = _command_invocations(command)
    if any(_executable_stem(name) in {"if", "for", "while", "function"}
           for name, _ in invocations):
        return ["기타 실행"]
    categories = []
    for executable, arguments in invocations:
        name = _executable_stem(executable)
        words = [executable, *arguments]
        category = "기타 실행"
        if name == "git":
            args = words[1:]
            while args and args[0] in {"-C", "-c", "--git-dir", "--work-tree"} and len(args) > 1:
                args = args[2:]
            verb = args[0] if args else ""
            if verb in {"status", "diff", "log", "show", "ls-files", "rev-parse", "diff-tree", "check-ignore"}:
                category = "Git 상태와 변경 확인"
            elif verb == "add" or (verb == "apply" and "--cached" in args):
                category = "스테이징"
            elif verb == "commit":
                category = "커밋 명령"
            else:
                category = "기타 Git 작업"
        elif name in {"ls", "dir", "find", "get-childitem", "gci"} or (name == "rg" and "--files" in words):
            category = "파일과 폴더 탐색"
        elif name in {"cat", "head", "tail", "grep", "rg", "get-content", "select-string"}:
            category = "내용 읽기와 검색"
        categories.append(category)
    return categories or ["기타 실행"]


def command_summary(commands):
    if commands is None:
        return None
    counts = Counter()
    seen = set()
    failed = total = 0
    for command in commands:
        identity = command.get("id")
        if identity is not None and identity in seen:
            continue
        if identity is not None:
            seen.add(identity)
        total += 1
        failed += isinstance(command.get("exit_code"), int) and command["exit_code"] != 0
        counts.update(command_categories(command.get("command", "")))
    return {"categories": dict(counts), "executions": total, "failed_executions": failed}


def remaining_summary(status):
    if status is None:
        return None
    counts = {"staged": 0, "unstaged": 0, "untracked": 0, "conflicts": 0}
    for line in status.splitlines():
        xy = line[:2]
        if xy == "??":
            counts["untracked"] += 1
        elif xy in {"DD", "AU", "UD", "UA", "DU", "AA", "UU"}:
            counts["conflicts"] += 1
        elif len(xy) == 2 and xy != "!!":
            counts["staged"] += xy[0] != " "
            counts["unstaged"] += xy[1] != " "
    return counts


def changed_lines(diff):
    """Compare text edits, not hunk positions or surrounding context.

    Unsupported metadata is deliberately unknown, never an empty matching patch.
    """
    if not isinstance(diff, str) or not diff:
        return None
    files = {}
    path = None
    old_path = ""
    in_hunk = False
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            path, in_hunk = None, False
            old_path = ""
        elif not in_hunk and line.startswith(("old mode ", "new mode ", "rename ", "copy ", "Binary files ", "GIT binary patch")):
            return None
        elif not in_hunk and line.startswith("--- "):
            old_path = line[4:]
        elif not in_hunk and line.startswith("+++ "):
            value = line[4:]
            value = old_path if value == "/dev/null" else value
            if not value.startswith(("a/", "b/")):
                return None
            path = value[2:]
            files.setdefault(path, [])
        elif line.startswith("@@ "):
            if path is None:
                return None
            in_hunk = True
        elif in_hunk and line.startswith(("+", "-", "\\ No newline")):
            files[path].append(line)
    if not files or any(not lines for lines in files.values()):
        return None
    return files


def match_commits(logical_changes, commits):
    expected = [
        {file["path"]: (changed_lines(file["diff"]) or {}).get(file["path"])
         for file in logical_change["files"]}
        for logical_change in logical_changes
    ]
    for commit in commits:
        actual = changed_lines(commit.get("diff"))
        paths = commit.get("changed_paths")
        if actual is None or not isinstance(paths, list) or set(actual) != set(paths):
            commit["change_match"] = None
        else:
            commit["change_match"] = [index + 1 for index, changes in enumerate(expected)
                                      if changes == actual]


def report_payload(report):
    items = []
    for result in report["results"]:
        oracle = result.get("oracle") or {}
        observations = result.get("observations") or {}
        evidence = observations.get("evidence") or {}
        case_id = result["case"]
        label, intent = CASES.get(case_id, (case_id, "테스트 의도 정보가 없습니다."))
        logical_changes = []
        for logical_change, files in oracle.get("logical_changes", oracle.get("actions", {})).items():
            diffs = []
            for path, change in files.items():
                before, after = change.get("before"), change.get("after")
                diff = "".join(unified_diff(
                    (before or "").splitlines(keepends=True), (after or "").splitlines(keepends=True),
                    fromfile=f"a/{path}" if before is not None else "/dev/null",
                    tofile=f"b/{path}" if after is not None else "/dev/null",
                ))
                diffs.append({"path": path, "diff": diff})
            logical_changes.append({"id": logical_change, "description": LOGICAL_CHANGES.get(logical_change, logical_change), "files": diffs})
        commits = evidence.get("commits")
        commits = [{key: commit.get(key) for key in ("hash", "message", "changed_paths", "diff")}
                   for commit in commits] if isinstance(commits, list) else None
        if commits is not None:
            match_commits(logical_changes, commits)
        items.append({
            **{key: result.get(key) for key in ("result_id", "case", "variant", "attempt", "status", "error", "duration_seconds", "cli_duration_seconds", "token_usage", "environment")},
            "command_summary": command_summary(result.get("commands")),
            "trace_incomplete": bool(result.get("trace_incomplete")),
            "remaining_summary": remaining_summary(evidence.get("final_git_status")),
            "label": label, "intent": intent, "request": result.get("request", ""),
            "prompt": result.get("prompt", result.get("request", "")),
            "expected_count": oracle.get("commit_count"), "logical_changes": logical_changes,
            "message_policy": oracle.get("message_policy"),
            "remaining_paths": oracle.get("remaining_paths", []),
            "remaining_logical_changes": [LOGICAL_CHANGES.get(logical_change, logical_change) for logical_change in oracle.get("remaining_logical_changes", oracle.get("remaining_actions", []))],
            "initial_status": (result.get("initial_state") or {}).get("status_porcelain", ""),
            "notes": observations.get("notes"),
            "commits": commits,
            "final_status": evidence.get("final_git_status"),
            "final_response": result.get("final_response", ""),
            "reasoning_summaries": result.get("reasoning_summaries", []),
        })
    return {"schema_version": 7, "run_id": report.get("run_id", ""),
            "preview": bool(report.get("preview")), "results": items}


TEMPLATE_DIR = Path(__file__).with_name("report_template")
_CSS_LINK = '  <link rel="stylesheet" href="report.css">'
_JS_LINK = '  <script src="report.js" defer></script>'
_DATA_TAG = '<script id="evaluation-report-data" type="application/octet-stream" data-encoding="base64">'

class ReportGenerationError(RuntimeError):
    pass


def _replace_once(source: str, marker: str, replacement: str, label: str) -> str:
    if source.count(marker) != 1:
        raise ReportGenerationError(f"HTML 템플릿의 {label} 마커를 정확히 하나 찾지 못했습니다.")
    return source.replace(marker, replacement, 1)


def _embed_payload(template: str, encoded_payload: str) -> str:
    tag_start = template.find(_DATA_TAG)
    if tag_start < 0:
        raise ReportGenerationError("HTML 템플릿의 평가 데이터 블록을 찾지 못했습니다.")
    content_start = tag_start + len(_DATA_TAG)
    content_end = template.find("</script>", content_start)
    if content_end < 0:
        raise ReportGenerationError("HTML 템플릿의 평가 데이터 블록이 닫히지 않았습니다.")
    return f"{template[:content_start]}\n    {encoded_payload}\n  {template[content_end:]}"


def generate_report(result_path: Path, output_path: Path | None = None) -> Path:
    result_path = result_path.resolve()
    output_path = (output_path or result_path.with_name("report.html")).resolve()
    try:
        report = json.loads(result_path.read_text(encoding="utf-8"))
        if report.get("schema_version") != 7:
            raise ReportGenerationError("Only schema_version 7 reports are supported.")
        template = (TEMPLATE_DIR / "report.html").read_text(encoding="utf-8")
        css = (TEMPLATE_DIR / "report.css").read_text(encoding="utf-8")
        javascript = (TEMPLATE_DIR / "report.js").read_text(encoding="utf-8")
    except (OSError, json.JSONDecodeError) as exc:
        raise ReportGenerationError(f"리포트 입력을 읽지 못했습니다: {exc}") from exc

    if re.search(r"</style", css, flags=re.IGNORECASE):
        raise ReportGenerationError("report.css에 인라인 style을 종료하는 문자열이 있습니다.")
    if re.search(r"</script", javascript, flags=re.IGNORECASE):
        raise ReportGenerationError("report.js에 인라인 script를 종료하는 문자열이 있습니다.")

    payload = json.dumps(
        report_payload(report),
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    encoded_payload = base64.b64encode(payload).decode("ascii")

    html = _replace_once(template, _CSS_LINK, f"  <style>\n{css.rstrip()}\n  </style>", "CSS")
    html = _replace_once(html, _JS_LINK, "", "JavaScript")
    html = _embed_payload(html, encoded_payload)
    html = _replace_once(
        html,
        "</body>",
        f"  <script>\n{javascript.rstrip()}\n  </script>\n</body>",
        "body 종료",
    )

    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(html, encoding="utf-8", newline="\n")
    except OSError as exc:
        raise ReportGenerationError(f"HTML 리포트를 저장하지 못했습니다: {exc}") from exc
    return output_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result_path", type=Path)
    args = parser.parse_args()
    print(generate_report(args.result_path))


if __name__ == "__main__":
    main()
