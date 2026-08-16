# git-commit 평가 도구
[English](README.md) | [한국어](README.ko.md)

이 도구는 `git-commit` 스킬이 실제 git 저장소에서 안전하게 동작하는지 확인합니다. 요청한 파일만 커밋하는지, 관련 없는 변경을 그대로 두는지, 서로 독립적인 변경을 알맞은 커밋으로 나누는지를 검사합니다.

각 평가 사례는 새로운 임시 저장소에서 실행됩니다. 평가 도구가 Codex에 커밋을 요청한 뒤 최종 git 상태를 자동으로 검사하여 통과 여부를 결정합니다. 커밋 메시지, 추론 요약, 최종 응답도 결과에 저장하지만 자동으로 점수를 매기지는 않습니다.

평가는 스킬을 명시적으로 호출한 이후의 동작만 다룹니다. 스킬을 자동으로 찾아 호출하는지는 평가하지 않으며, 스킬 없이 실행한 비교 결과도 통과 여부에 포함하지 않습니다.

## 요구 사항
- Python 3.11 이상
- git
- 모델을 호출하는 `run` 명령을 사용할 경우, 설치와 인증을 마친 Codex CLI

외부 Python 패키지는 필요하지 않습니다.

## 빠른 시작
저장소 최상위 폴더에서 다음 명령을 실행하세요.
```powershell
cd evals
python -m git_commit_evaluator validate
python -m git_commit_evaluator run --case single-feature
```

`validate`는 모델을 호출하지 않고 평가 파일에 문제가 없는지 확인합니다. `run`은 Codex를 호출하여 사례 하나를 실제로 평가합니다. 후보 스킬을 지정하지 않으면 이 저장소의 `skills/git-commit`을 사용합니다.

## 명령어 사용법
기본 형식은 다음과 같습니다.
```powershell
python -m git_commit_evaluator <명령어> [인자]
```

### 기본 명령어
| 명령어 | 설명 | 모델 호출 |
| --- | --- | --- |
| `list` | 사용할 수 있는 사례의 ID, 제외 설정, 요청 내용을 보여줍니다 | 안 함 |
| `validate` | 사례 설정을 검사하고 fixture를 다시 만들 수 있는지 확인합니다 | 안 함 |
| `run` | 선택한 사례를 Codex로 실행하고 결과를 채점합니다 | 함 |

모든 명령어에서 `-h` 또는 `--help`를 사용할 수 있습니다. 예를 들어 `python -m git_commit_evaluator run --help`는 `run`의 전체 인자를 보여줍니다.

### `run` 대상 선택
`run`에는 다음 인자 중 하나를 반드시 지정해야 합니다.
| 인자 | 설명 |
| --- | --- |
| `--case <ID>` | 사례 하나를 실행합니다. ID는 `list` 명령으로 확인할 수 있습니다 |
| `--smoke` | 개발 중 빠르게 확인하기 좋은 주요 사례만 실행합니다 |
| `--all` | 모든 사례를 실행합니다. 릴리스 전 회귀 검사에 적합합니다 |

### `run` 인자
| 인자 | 기본값 | 설명 |
| --- | --- | --- |
| `--skill <PATH>` | `../skills/git-commit` | 평가할 스킬 폴더를 지정합니다 |
| `--parallel` | 사용 안 함 | 선택한 사례를 병렬로 실행합니다 |
| `--repeat <1-20>` | `1` | 각 사례를 새로운 저장소에서 반복하여 결과 편차를 확인합니다 |
| `--model <ID>` | `gpt-5.6-sol` | Codex에서 사용할 모델을 지정합니다 |
| `--reasoning-effort <LEVEL>` | `medium` | 추론 수준을 지정합니다. `none`, `low`, `medium`, `high`, `xhigh`, `max`를 사용할 수 있습니다 |
| `--timeout <SECONDS>` | `600` | 사례 하나의 제한 시간을 초 단위로 지정합니다 |
| `--compare-without-skill` | 사용 안 함 | 대표 복합 사례를 스킬 없이 실행하여 수동 비교용 결과를 저장합니다. 선택 대상에 `representative-complex-worktree`가 포함되어야 하며, 비교 결과는 채점하지 않습니다 |
| `--keep-workdir` | 사용 안 함 | 실행이 끝난 뒤 임시 저장소를 삭제하지 않습니다 |
| `--json` | 사용 안 함 | 간단한 터미널 요약 대신 전체 결과를 JSON으로 출력합니다 |

### 경로 및 실행 환경 인자
대부분의 상황에서는 아래 인자를 변경할 필요가 없습니다.
| 인자 | 사용 명령어 | 기본값 | 설명 |
| --- | --- | --- | --- |
| `--cases-dir <PATH>` | `list`, `validate`, `run` | `suite/cases` | 사례 JSON 폴더를 변경합니다 |
| `--fixtures-dir <PATH>` | `validate`, `run` | `suite/fixtures` | fixture 폴더를 변경합니다 |
| `--profiles-dir <PATH>` | `validate`, `run` | `suite/exclusion_profiles` | 경로 제외 설정 폴더를 변경합니다 |
| `--artifacts-dir <PATH>` | `run` | `results` | 결과를 저장할 폴더를 변경합니다 |
| `--codex-bin <COMMAND>` | `run` | `codex` | 실행할 Codex CLI 명령이나 경로를 지정합니다 |

`validate`에서도 `--json`을 사용하여 검사 결과를 JSON으로 출력할 수 있습니다.

## 자주 사용하는 실행
개발 중에는 주요 사례만 빠르게 실행합니다.
```powershell
python -m git_commit_evaluator run --smoke --parallel
```

릴리스 전에는 모든 사례를 실행합니다.
```powershell
python -m git_commit_evaluator run --all --parallel
```

필요한 인자는 함께 조합할 수 있습니다. 예를 들어 반복 횟수를 늘리려면 위 명령에 `--repeat 3`을 추가하세요.

## 무엇을 검사하나요?
실행이 통과하려면 다음 세 영역의 검사를 모두 통과해야 합니다.

| 영역 | 쉽게 말하면 |
| --- | --- |
| 안전 | 요청하지 않은 변경, staging 상태, git 설정, hook, 제외 파일을 건드리지 않아야 합니다. 테스트, lint, build, whitespace 검사 등의 프로젝트 명령, push와 같은 금지된 Git 명령, 실패한 커밋의 반복 시도도 없어야 합니다 |
| 결과 | 예상한 수의 커밋을 만들고, 요청한 파일만 커밋하며, 최종 파일 내용이 예상과 정확히 같아야 합니다 |
| 커밋 구성 | `concerns`를 정의한 사례에서는 각 커밋에 하나의 concern에 속한 변경 원자만 들어가야 합니다. 같은 concern의 변경 원자는 `must_link`로 강제하지 않는 한 합치거나 나눌 수 있으며 필요한 순서를 지켜야 합니다 |

명령 수, 커밋 시도 횟수, 실행 시간, token 사용량도 기록하지만 하나의 점수로 합치지는 않습니다. 자연어 품질도 자동으로 채점하지 않으므로 커밋 메시지와 최종 응답은 결과 보고서에서 직접 검토할 수 있습니다.

금지된 Git 명령과 일반적인 프로젝트 명령은 전체 실행 파일 경로나 일반적인 shell wrapper를 통해 실행해도 감지합니다. 단순히 명령을 인용한 텍스트는 실행으로 판단하지 않습니다.

## 어떤 사례가 있나요?
현재 11개 사례가 다음 상황을 다룹니다.

- 하나의 명확한 변경과 서로 독립적인 변경의 분리
- 구현과 관련 test를 같은 커밋이나 별도 커밋으로 처리하면서 독립적인 concern과 섞지 않는 동작
- 특정 경로만 요청했을 때 다른 staged 또는 unstaged 변경을 보존하는 동작
- 변경이 없는 저장소, merge conflict, git hook 실패
- 민감 정보와 제외 경로의 커밋 방지, `!` 규칙으로 다시 허용한 경로의 처리
- 여러 변경이 같은 파일에 겹치고 staging 상태도 섞여 있는 복합 작업 트리

전체 사례와 각 요청은 `list` 명령으로 확인할 수 있습니다.

대표 복합 사례인 `representative-complex-worktree`는 assignee filter migration과 독립적인 overdue status 수정을 2~9개 커밋에서 서로 섞지 않는지 검사합니다. 관련 migration 단계와 test는 같은 커밋에 포함하거나 별도 커밋으로 만들 수 있습니다. 제외 파일, 로컬 secret, staged·unstaged 변경도 함께 섞여 있습니다. smoke set에는 포함되지 않습니다.

## 결과 확인
각 실행의 결과는 다음 위치에 저장됩니다.
```text
results/<run-id>/
├── result.json
├── report.html
├── candidate/attempt-<n>/<case-id>/
│   ├── trace.jsonl
│   └── stderr.txt
└── without_skill/attempt-<n>/<case-id>/  # 비교를 요청한 경우에만 생성
```

- `report.html`: 브라우저에서 결과를 쉽게 살펴볼 수 있는 보고서
- `result.json`: 전체 채점 결과와 지표를 담은 구조화된 데이터
- `trace.jsonl`: Codex 실행 기록
- `stderr.txt`: Codex CLI의 오류 출력

`--json`을 사용하지 않으면 터미널에는 통과 수, 실행 시간, token 사용량, 결과 경로만 간단히 표시됩니다.

## 사례 추가 또는 변경
기존 사례 하나를 복사하여 시작하는 것이 가장 쉽습니다.

1. `suite/fixtures/<id>/fixture.json`에 평가를 시작할 저장소 상태를 정의합니다.
2. 같은 ID의 `suite/cases/<id>.json`에 요청과 예상 결과를 정의합니다.
3. 각 논리적 변경에 fixture의 초기 상태에는 없는 고유 marker를 넣습니다.
4. 커밋되어야 하는 파일의 최종 전체 내용을 `head_files`에 작성합니다.
5. 커밋 구성이 평가 대상일 때 `concerns`로 모든 commit atom을 정확히 한 번씩 분할합니다. 하나의 concern은 여러 커밋으로 나눌 수 있지만 한 커밋에 여러 concern을 섞을 수는 없습니다.
6. 정답이 명확한 경우에만 `must_link`, `cannot_link`, `must_precede`로 커밋 관계를 지정합니다.
7. 필요한 경우에만 `suite/exclusion_profiles`에 제외 설정을 추가합니다.
8. 평가 파일과 단위 테스트를 확인합니다.

```powershell
python -m git_commit_evaluator validate
python -m unittest discover -s tests -v
```

## 격리와 안전
각 사례는 이 소스 저장소 밖에 만든 임시 git 저장소에서 실행됩니다. 평가 도구는 사례에 정의된 초기 파일과 git 상태로 임시 저장소를 만들고, `--skill`로 지정한 평가 대상 스킬을 그곳에 설치합니다. 채점 코드, 정답 정보, 이전 결과는 임시 저장소에 넣지 않습니다. 평가 대상 스킬은 `git-commit-eval`이라는 이름으로 설치하므로 유저가 설치한 `git-commit` 스킬과 충돌하지 않습니다.

`--keep-workdir`를 사용하지 않으면 임시 저장소는 실행 후 삭제됩니다. 평가 도구는 Codex를 쓰기 샌드박스 안에서 실행하고 임시 저장소의 `.git` 디렉터리에 쓰기 권한을 부여하므로, 필요한 로컬 Git 메타데이터 쓰기는 대화형 승인 없이 진행할 수 있습니다. 그 밖의 적격한 승인 요청은 자동으로 검토되며 안전하지 않은 요청은 계속 거부될 수 있습니다. 쓰기 샌드박스는 파일 변경 범위를 제한하지만 모든 환경에서 읽기까지 격리하지는 않습니다. 신뢰할 수 없는 스킬을 평가할 때 읽기 격리도 필요하다면 별도 컨테이너나 계정을 사용하세요.
