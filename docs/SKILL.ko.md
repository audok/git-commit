---
name: git-commit
description: 사용자가 현재 Git 저장소의 변경 사항을 커밋해 달라고 요청할 때 사용합니다.
---

## 변경 범위 결정
1. 진행 중인 merge, rebase, cherry-pick, revert 또는 unmerged 변경이 있으면 중단하고 상태를 보고한다.
2. 사용자가 지정한 범위만 대상으로 한다. 범위를 지정하지 않으면 commit 가능한 모든 변경을 대상으로 한다.
3. 범위 내 staged, unstaged, untracked 변경을 확인한다. `references/exclusions.md`의 패턴을 저장소 루트 기준으로 gitignore 규칙에 따라 순서대로 적용해 제외 경로를 판별한다.
4. 제외 경로의 변경과 민감정보(API key, token, credential, private key 등)가 포함된 변경은 staged 상태이거나 사용자가 명시적으로 요청해도 절대 commit하지 않는다.
5. 대상이 없으면 빈 commit을 만들지 않고 중단한 뒤 보고한다.

## commit 구성
1. 프로젝트에 명시된 commit 단위 지침을 따른다. 지침이 없으면 하나의 변경 이유만 담는 atomic commit으로 구성한다.
   - 다른 변경을 유지한 채 특정 변경만 되돌리는 것이 의미 있다면 분리한다.
   - 같은 기능이나 파일에 속하거나 상위 목적이 같다는 이유만으로 묶지 않는다.
   - 요청 범위 안에서 각 변경에 필요한 구현, 테스트, 문서를 함께 묶는다.
2. 프로젝트에 명시된 commit 메시지 지침을 따른다. 지침이 없을 때만 `references/commit-messages.md`를 읽고 적용한다.

## commit 생성
중간 승인이나 계획 확인 없이 각 commit에 대해 다음을 반복한다.
1. 배정된 변경만 준비한다. worktree나 다른 변경의 staging 상태는 수정하지 않는다.
2. commit 직전에 실제로 포함될 변경이 계획과 일치하고 제외된 경로가 없는지 확인한다.
3. `git commit`을 별도 명령으로 실행해 종료 상태를 직접 확인하고 hook이 실행되도록 한다. 실패하면 재시도하거나 우회하지 않고 중단하며, 앞서 성공한 commit은 보존한다.
4. commit 후에는 나머지 변경과 staging 상태가 보존됐는지 확인한다.

## 제한
- commit 생성에 필요한 지침과 변경 사항만 확인하고 필요한 git 작업만 수행한다. 테스트, lint, build 등 프로젝트 품질 검사는 직접 실행하지 않는다.
- 절대 `--no-verify`, `--amend`를 사용하거나 git 설정을 변경하지 않는다.
- 로컬 commit만 생성하며 push, branch 생성 또는 전환, tag 생성, PR 생성은 하지 않는다.

## 결과
- 생성된 각 commit을 ``- `<짧은 hash>` <subject>`` 형식으로 한 줄씩 보고한다.
- 제외 규칙, 요청 범위 또는 그 밖의 이유로 commit하지 않고 남겨 둔 변경을 보고한다.
- 실패하면 실패한 단계와 원인을 보고한다.
- 실행한 git 명령과 내부 판단 과정은 생략한다.
