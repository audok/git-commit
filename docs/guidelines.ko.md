## commit 단위
커밋은 하나의 완결된 논리적 변경만 포함하도록 최대한 atomic하게 구성하고, 서로 독립적인 변경은 별도의 커밋으로 분리한다.

## commit message 구조
commit message는 Conventional Commits 1.0.0 형식을 따른다.

```text
<type>[optional scope][optional !]: <description>

[optional body]

[optional footer(s)]
```

- `scope`는 선택 사항이며, 변경된 코드베이스 영역을 설명하는 명사를 괄호 안에 적는다.
- Breaking change는 콜론 앞의 `!` 또는 `BREAKING CHANGE: <description>` footer로 표시한다. `!`를 사용할 때는 description에서 하위 호환성을 깨는 변경을 명확하게 설명한다.

## Type 선택
변경의 주된 목적에 따라 다음 `type` 중 가장 적절한 하나를 선택한다.

- `feat`: 새로운 기능
- `fix`: 버그 수정
- `refactor`: 버그를 수정하거나 기능을 추가하지 않는 코드 변경
- `perf`: 성능을 개선하는 코드 변경
- `test`: 누락된 테스트 추가 또는 기존 테스트 수정
- `docs`: 문서만 변경
- `build`: 빌드 시스템 또는 외부 의존성에 영향을 주는 변경
- `ci`: CI 구성 파일 및 스크립트 변경

## Revert commit
이전 commit을 되돌릴 때는 다음 형식을 사용한다.
```text
revert: <reverted commit header>
```

`body`에는 되돌리는 commit의 SHA와 되돌리는 이유를 반드시 기록한다.
```text
This reverts commit <commit SHA>.

<reason for reverting the commit>
```

## Description 작성 원칙
- 명령형으로 작성하고, 소문자로 시작하며, 마침표로 끝내지 않는다.
- 의미를 훼손하지 않는 선에서 가능하면 전체 header를 50자 이내로 작성한다.
- 변경 대상과 결과를 명확하게 설명하고, `update code`, `fix bug`, `make changes`처럼 의미가 불분명한 표현을 피한다.
- Issue 번호를 사용할 때는 실질적인 변경 설명을 함께 적는다.

## Body 작성 원칙
- 간단하고 자명한 변경에는 `body`를 생략할 수 있다.
- `body`에는 코드만으로 알기 어려운 배경과 의사결정을 설명하며, 변경 전의 문제, 변경의 필요성, 해결 방법을 선택한 이유, 중요한 제약, 트레이드오프 또는 검토 후 제외한 대안을 포함한다.
- 핵심 설명은 그 자체로 완결되게 작성하고, 코드나 diff를 반복하거나 외부 링크에 의존하지 않는다.
- 가독성을 위해 약 72자에서 줄바꿈한다.
