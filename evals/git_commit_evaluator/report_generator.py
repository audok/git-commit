from __future__ import annotations

import base64
import json
from pathlib import Path
import re
from typing import Any


TEMPLATE_DIR = Path(__file__).with_name("report_template")
_CSS_LINK = '  <link rel="stylesheet" href="report.css">'
_JS_LINK = '  <script src="report.js" defer></script>'
_DATA_TAG = '<script id="evaluation-report-data" type="application/octet-stream" data-encoding="base64">'
_TOKEN_KEYS = ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens")
_METRIC_KEYS = ("commands", "git_commands", "commit_attempts", "failed_commands")


class ReportGenerationError(RuntimeError):
    pass


def _pick(value: dict[str, Any], keys: tuple[str, ...]) -> dict[str, Any]:
    return {key: value[key] for key in keys if key in value}


def _filtered_manual_review(value: Any) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    review = _pick(
        value,
        ("request", "final_worktree_status", "reasoning_summaries", "final_response"),
    )
    commits = value.get("commits")
    if isinstance(commits, list):
        review["commits"] = [
            _pick(commit, ("short_hash", "message", "changed_paths"))
            for commit in commits
            if isinstance(commit, dict)
        ]
    return review


def _filtered_grade(value: Any) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    grade = _pick(value, ("passed",))
    metrics = value.get("metrics")
    if isinstance(metrics, dict):
        grade["metrics"] = _pick(metrics, _METRIC_KEYS)
    checks = value.get("checks")
    if isinstance(checks, list):
        grade["checks"] = [
            _pick(check, ("id", "category", "passed", "details"))
            for check in checks
            if isinstance(check, dict)
        ]
    return grade


def _filtered_result(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ReportGenerationError("result.json의 results 항목은 객체여야 합니다.")
    result = _pick(
        value,
        (
            "result_id",
            "case_id",
            "variant",
            "attempt",
            "evaluated",
            "status",
            "duration_seconds",
            "error",
        ),
    )
    token_usage = value.get("token_usage")
    if isinstance(token_usage, dict):
        result["token_usage"] = _pick(token_usage, _TOKEN_KEYS)
    grade = _filtered_grade(value.get("grade"))
    if grade is not None:
        result["grade"] = grade
    manual_review = _filtered_manual_review(value.get("manual_review"))
    if manual_review is not None:
        result["manual_review"] = manual_review
    return result


def _filtered_variant(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ReportGenerationError("result.json의 variant 요약은 객체여야 합니다.")
    variant = _pick(value, ("counts", "pass_rate"))
    cases = value.get("cases")
    if isinstance(cases, dict):
        variant["cases"] = {
            str(case_id): _pick(case, ("total", "passed", "failed", "harness_error", "pass_rate"))
            for case_id, case in cases.items()
            if isinstance(case, dict)
        }
    return variant


def _filtered_variants(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ReportGenerationError("result.json의 variants가 없습니다.")
    if "candidate" not in value:
        raise ReportGenerationError("result.json의 candidate 요약이 없습니다.")
    return {"candidate": _filtered_variant(value["candidate"])}


def _filtered_environment(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ReportGenerationError("result.json의 environment가 없습니다.")
    environment = _pick(value, ("platform",))
    model = value.get("model")
    if isinstance(model, dict):
        environment["model"] = _pick(model, ("id", "reasoning_effort"))
    return environment


def _report_payload(report: Any) -> dict[str, Any]:
    if not isinstance(report, dict):
        raise ReportGenerationError("result.json의 최상위 값은 객체여야 합니다.")
    if report.get("schema_version") != 5:
        raise ReportGenerationError(
            f"지원하지 않는 result.json schema_version입니다: {report.get('schema_version')!r}"
        )

    payload = _pick(report, ("schema_version", "run_id", "status", "repeat", "parallel", "duration_seconds"))
    token_usage = report.get("token_usage")
    if isinstance(token_usage, dict):
        payload["token_usage"] = _pick(token_usage, _TOKEN_KEYS)
    payload["environment"] = _filtered_environment(report.get("environment"))
    payload["variants"] = _filtered_variants(report.get("variants"))

    results = report.get("results")
    if not isinstance(results, list):
        raise ReportGenerationError("result.json의 results가 배열이 아닙니다.")
    payload["results"] = [_filtered_result(result) for result in results]

    manual_comparison = report.get("manual_without_skill_comparison")
    if isinstance(manual_comparison, dict):
        payload["manual_without_skill_comparison"] = _pick(
            manual_comparison,
            (
                "mode",
                "case_id",
                "request",
                "candidate_evaluated",
                "without_skill_evaluated",
                "candidate_result_ids",
                "without_skill_result_ids",
            ),
        )
    return payload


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
        _report_payload(report),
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
