(() => {
  "use strict";
  const displayText = value => String(value).replaceAll("\u00b7", ",");
  const el = (tag, text, className) => {
    const node = document.createElement(tag);
    if (text !== undefined && text !== null) node.textContent = displayText(text);
    if (className) node.className = className;
    return node;
  };
  function code(text, diff = false) {
    const pre = el("pre", null, "comparison-code");
    pre.tabIndex = 0;
    if (diff) {
      for (const line of String(text || "변경 내용 없음").split("\n")) {
        const cls = line.startsWith("+") ? "diff-add" : line.startsWith("-") ? "diff-remove" : "";
        pre.append(el("span", line + "\n", cls));
      }
    } else pre.textContent = displayText(text || "없음");
    return pre;
  }
  function detail(title, content, open = false) {
    const node = el("details", null, "comparison-detail");
    node.open = open;
    node.append(el("summary", title), content);
    return node;
  }
  function list(values) {
    const ul = el("ul", null, "comparison-files");
    for (const value of values) ul.append(el("li", value));
    return ul;
  }
  function renderItem(item) {
    const article = el("article", null, "comparison-case");
    const heading = el("div", null, "comparison-case-heading");
    heading.append(el("h2", item.label), el("span", `${item.attempt}회차 (${item.variant === "candidate" ? "스킬 적용" : "스킬 없음"})`, "comparison-badge"));
    article.append(heading);
    const meta = el("p", null, "comparison-meta");
    const tokens = item.token_usage || {};
    const number = value => Number.isFinite(value) ? value.toLocaleString("ko-KR") : "미제공";
    const seconds = value => Number.isFinite(value) ? `${number(value)}초` : "미제공";
    const time = `전체 처리 시간: ${seconds(item.duration_seconds)}, CLI 실행 시간: ${seconds(item.cli_duration_seconds)}`;
    meta.textContent = `${item.status === "completed" ? "실행 완료" : "실행 오류"}. ${time}`;
    if (item.trace_incomplete) meta.textContent += ". 중단 전에 수집한 기록입니다.";
    article.append(meta);
    const model = item.environment?.model || {};
    article.append(el("p", `모델: ${model.id || "미제공"}, 추론 강도: ${model.reasoning_effort || "미제공"}`, "comparison-meta"));
    const metrics = el("div", null, "comparison-metrics");
    const tokenList = el("dl", null, "comparison-tokens");
    tokenList.setAttribute("aria-label", "토큰 사용량");
    for (const [key, label] of [["input_tokens", "입력 토큰"], ["cached_input_tokens", "캐시 입력"], ["output_tokens", "출력 토큰"], ["reasoning_output_tokens", "추론 출력"]]) {
      const metric = el("div");
      metric.append(el("dt", label), el("dd", number(tokens[key])));
      tokenList.append(metric);
    }
    metrics.append(tokenList);
    const commands = el("div", null, "comparison-commands");
    commands.append(el("span", "명령 기록 요약", "comparison-metric-label"));
    const summary = item.command_summary;
    if (summary) {
      const executions = el("span", null, "comparison-command");
      executions.append(el("span", "전체 명령 실행"), el("strong", `${number(summary.executions)}회`));
      executions.title = "중복을 제거한 셸 호출 수입니다. 한 호출에 여러 명령이 포함될 수 있어 범주별 횟수의 합과 다를 수 있습니다.";
      commands.append(executions);
      const parts = Object.entries(summary.categories);
      for (const [name, count] of parts) {
        const stat = el("span", null, "comparison-command");
        stat.append(el("span", name), el("strong", `${number(count)}회`));
        commands.append(stat);
      }
      if (!parts.length) commands.append(el("span", "기록된 명령 없음"));
      if (summary.failed_executions) metrics.append(el("p", `종료 코드가 0이 아닌 실행 ${summary.failed_executions}회`, "comparison-meta"));
      metrics.title = "명령문에 나타난 작업 기준입니다. 조건에 따라 실행되지 않은 하위 명령도 포함될 수 있습니다. 복잡한 스크립트는 기타 실행으로 표시하며 실패 횟수는 셸 실행 단위입니다.";
    } else commands.append(el("span", "정보 미제공"));
    metrics.append(commands);
    article.append(metrics);
    const context = el("div", null, "comparison-context");
    context.append(el("p", item.intent));
    context.append(el("p", item.message_policy === "gitmoji" ? "메시지는 Gitmoji, 공백, 설명 순으로 작성합니다. Conventional Commits 접두사는 사용하지 않습니다." : "메시지는 Conventional Commits 형식을 따릅니다.", "comparison-meta"));
    context.append(el("p", "기대 변경의 나열 순서와 커밋 메시지 문구는 고정하지 않습니다.", "comparison-meta"));
    context.append(el("p", "일치 표시는 파일별로 추가하거나 삭제한 텍스트를 비교합니다. 줄 번호와 주변 문맥은 제외하며, 메시지 지침이나 남은 변경의 보존 여부까지 판단하지 않습니다.", "comparison-meta"));
    article.append(context);
    context.append(detail("사용한 프롬프트", code(item.prompt || "프롬프트 기록이 없습니다."), true));
    const grid = el("div", null, "comparison-grid");
    const left = el("section", null, "comparison-panel comparison-intent");
    const right = el("section", null, "comparison-panel");
    const leftHeading = el("div", null, "comparison-panel-heading");
    leftHeading.append(el("h3", "기대 변경"), el("span", `${item.expected_count ?? "—"}개 커밋`, "comparison-count"));
    const leftIntro = el("div");
    leftIntro.append(leftHeading);
    left.append(leftIntro);
    if (item.variant !== "candidate") leftIntro.append(el("p", "왼쪽은 스킬을 적용했을 때의 의도입니다. 이 실행에는 스킬과 제외 규칙을 주입하지 않았습니다.", "comparison-notice"));
    for (const [index, logicalChange] of item.logical_changes.entries()) {
      const box = el("div", null, "comparison-change");
      box.style.gridRow = String(index + 2);
      box.append(el("h4", `${index + 1}. ${logicalChange.description}`));
      box.append(list(logicalChange.files.map(file => file.path)));
      if (Array.isArray(item.commits)) {
        const matches = item.commits.flatMap((commit, position) => commit.change_match?.includes(index + 1) ? [position + 1] : []);
        const unknown = item.commits.some(commit => commit.change_match == null);
        box.append(el("p", matches.length ? `실제 커밋 ${matches.join(", ")}번과 추가하거나 삭제한 내용이 같습니다.` : unknown ? "일치하는 커밋을 확인하지 못했습니다. 비교할 수 없는 자료가 있습니다." : "일치하는 실제 커밋 없음", "comparison-meta"));
      }
      const diffs = el("div");
      diffs.append(el("p", "테스트에서 이 변경 단위에 포함하도록 설계한 코드와 문서입니다. −는 삭제, +는 추가한 줄입니다.", "comparison-meta"));
      for (const file of logicalChange.files) diffs.append(code(file.diff, true));
      box.append(detail("의도한 코드 변경 보기", diffs));
      left.append(box);
    }
    if (!item.logical_changes.length) leftIntro.append(el("p", "새 커밋을 만들지 않고 상태를 보존하는 사례입니다."));
    const leftFooter = el("div");
    leftFooter.append(el("h4", "남겨야 하는 변경"), list([...item.remaining_paths, ...item.remaining_logical_changes]));
    left.append(leftFooter);
    const rightHeading = el("div", null, "comparison-panel-heading");
    rightHeading.append(el("h3", "실제 커밋"), el("span", `${Array.isArray(item.commits) ? item.commits.length : "—"}개 커밋`, "comparison-count"));
    const rightIntro = el("div");
    rightIntro.append(rightHeading);
    right.append(rightIntro);
    if (item.error) rightIntro.append(el("p", item.error, "comparison-notice"));
    if (!Array.isArray(item.commits)) rightIntro.append(el("p", "커밋 정보를 수집하지 못했습니다. 이 실행의 커밋 결과는 판단할 수 없습니다."));
    else {
      for (const [index, commit] of item.commits.entries()) {
        const box = el("div", null, "comparison-change");
        box.style.gridRow = String(index + 2);
        box.append(el("h4", `${index + 1}. ${commit.message || "메시지 없음"}`));
        if (commit.hash) box.append(el("p", commit.hash, "comparison-meta"));
        box.append(Array.isArray(commit.changed_paths) ? list(commit.changed_paths) : el("p", "파일 목록을 수집하지 못했습니다."));
        const match = commit.change_match;
        box.append(el("p", match == null ? "변경 내용 비교 불가" : match.length ? `기대 변경 ${match.join(", ")}번과 추가하거나 삭제한 내용이 같습니다.` : "일치하는 기대 변경이 없습니다. 변경이 빠지거나 추가되었는지, 여러 커밋으로 나뉘거나 다른 변경과 합쳐졌는지 확인하세요.", "comparison-notice"));
        const actualDiff = el("div");
        actualDiff.append(el("p", "이 커밋이 바로 이전 버전에서 실제로 바꾼 내용입니다. −는 삭제, +는 추가한 줄입니다.", "comparison-meta"), code(commit.diff, true));
        box.append(detail("실제로 커밋한 코드 변경 보기", actualDiff));
        right.append(box);
      }
      if (!item.commits.length) rightIntro.append(el("p", "생성된 커밋이 없습니다."));
    }
    const remaining = item.remaining_summary;
    let remainingText = "남은 변경: 정보 미제공";
    if (remaining) {
      const labels = {staged: "staged", unstaged: "unstaged", untracked: "untracked", conflicts: "충돌"};
      const parts = Object.entries(remaining).filter(([, count]) => count > 0).map(([key, count]) => `${labels[key]} ${count}개`);
      remainingText = parts.length ? `남은 변경: ${parts.join(", ")}` : "남은 변경 없음";
    }
    const remainingNode = el("p", remainingText, "comparison-meta");
    remainingNode.title = "파일 수 기준이며 같은 파일이 staged와 unstaged에 각각 포함될 수 있습니다.";
    const rightFooter = el("div");
    rightFooter.append(remainingNode);
    const states = el("div");
    states.append(el("h4", "실행 전"), code(item.initial_status || "기록된 변경 없음"));
    states.append(el("h4", "실행 후"), code(item.final_status == null ? "상태를 수집하지 못했습니다." : item.final_status || "남은 변경 없음"));
    states.append(el("p", "각 행의 첫 글자는 staged, 두 번째는 unstaged 상태입니다. M은 수정, A는 추가, D는 삭제, ??는 untracked 파일입니다.", "comparison-meta"));
    rightFooter.append(detail("남은 파일과 staging 상태", states));
    right.append(rightFooter);
    const rows = Math.max(item.logical_changes.length, item.commits?.length || 0) + 2;
    grid.style.setProperty("--comparison-rows", rows);
    leftFooter.style.gridRow = rightFooter.style.gridRow = String(rows);
    grid.append(left, right);
    article.append(grid);
    const notes = item.notes;
    if (notes?.length) {
      const notice = el("div", null, "comparison-notice");
      notice.append(el("h3", "실행 전후 상태 변화"), list(notes));
      article.append(notice);
    } else if (!Array.isArray(notes)) {
      article.append(el("p", "실행 전후 보존 상태 정보는 제공되지 않았습니다.", "comparison-meta"));
    }
    const output = el("section", null, "comparison-output");
    output.append(el("h3", "모델 응답"));
    output.append(detail("최종 응답 원문", code(item.final_response || "수집된 최종 응답이 없습니다.")));
    const reasoning = el("div");
    reasoning.append(el("p", "CLI가 제공한 추론 요약만 표시합니다. 내부 추론 전체는 제공되지 않습니다.", "comparison-meta"));
    const summaries = item.reasoning_summaries || [];
    for (const summary of summaries) reasoning.append(code(summary));
    if (!summaries.length) reasoning.append(el("p", "수집된 추론 요약이 없습니다."));
    output.append(detail(`추론 요약${summaries.length ? ` (${summaries.length}개)` : " (미제공)"}`, reasoning));
    article.append(output);
    return article;
  }
  try {
    const raw = document.getElementById("evaluation-report-data").textContent.trim();
    const bytes = Uint8Array.from(atob(raw), char => char.charCodeAt(0));
    const data = JSON.parse(new TextDecoder().decode(bytes));
    document.body.classList.add("scenario-report");
    document.title = "git-commit 의도와 결과 비교";
    document.querySelector("h1").textContent = "git-commit 의도와 결과 비교";
    document.getElementById("run-date").textContent = displayText(data.run_id);
    document.getElementById("run-status").textContent = data.preview ? "합성 예시 (실제 평가 아님)" : "비교 보고서 (자동 채점 없음)";
    document.getElementById("run-summary").textContent = "기대 변경과 실제 커밋을 비교하세요. 파일 목록은 바로, diff는 펼쳐서 확인할 수 있습니다.";
    document.querySelector(".report-heading__execution-count").setAttribute("aria-label", "기록된 실행 수");
    document.querySelector(".report-heading__execution-count-label").textContent = "기록된 실행";
    document.getElementById("headline-execution-count").textContent = data.results.length;
    document.getElementById("headline-error-count").textContent = `실행 오류 ${data.results.filter(item => item.status !== "completed").length}건`;
    const main = document.getElementById("report-main");
    main.replaceChildren();
    const shell = el("div", null, "report-shell comparison-shell");
    const toolbar = el("div", null, "comparison-toolbar");
    const content = el("div");
    const totals = el("section", null, "comparison-metrics");
    const count = el("p", null, "comparison-filter-count");
    count.setAttribute("role", "status");
    const filters = {};
    const options = {
      case: [...new Map(data.results.map(item => [item.case, item.label])).entries()],
      attempt: [...new Set(data.results.map(item => item.attempt))].map(value => [String(value), `${value}회차`]),
      variant: [["candidate", "스킬 적용"], ["without_skill", "스킬 없음"]],
    };
    for (const [key, label] of [["case", "사례"], ["attempt", "회차"], ["variant", "실행 종류"]]) {
      const wrapper = el("label", label);
      const select = el("select");
      select.append(new Option("전체", ""));
      for (const [value, text] of options[key]) select.append(new Option(displayText(text), value));
      if (key !== "variant" && options[key].length) select.value = options[key][0][0];
      select.addEventListener("change", render);
      filters[key] = select;
      wrapper.append(select);
      toolbar.append(wrapper);
    }
    function render() {
      const items = data.results.filter(item => Object.entries(filters).every(([key, select]) => !select.value || String(item[key]) === select.value));
      const totalList = el("dl", null, "comparison-tokens");
      totalList.setAttribute("aria-label", "표시 중인 실행의 토큰 합계");
      for (const [key, label] of [["input_tokens", "입력 토큰"], ["cached_input_tokens", "캐시 입력"], ["output_tokens", "출력 토큰"], ["reasoning_output_tokens", "추론 출력"]]) {
        const values = items.map(item => item.token_usage?.[key]);
        const total = values.length && values.every(Number.isFinite)
          ? values.reduce((sum, value) => sum + value, 0).toLocaleString("ko-KR") : "미제공";
        const metric = el("div");
        metric.append(el("dt", label), el("dd", total));
        totalList.append(metric);
      }
      totals.replaceChildren(el("h2", "표시 중인 실행의 토큰 합계"), totalList);
      if (items.some(item => item.trace_incomplete)) totals.append(el("p", "중단 전 수집된 기록을 포함한 합계입니다.", "comparison-meta"));
      content.replaceChildren(...items.map(renderItem));
      count.textContent = `${items.length}개 실행 표시`;
      if (!items.length) content.append(el("p", "선택한 조건의 실행 결과가 없습니다."));
    }
    shell.append(toolbar, count, totals, content);
    main.append(shell);
    main.setAttribute("aria-busy", "false");
    render();
  } catch (error) {
    const main = document.getElementById("report-main");
    const message = el("p", `보고서를 표시하지 못했습니다: ${error.message}`, "report-shell");
    message.setAttribute("role", "alert");
    main.replaceChildren(message);
    main.setAttribute("aria-busy", "false");
  }
})();
