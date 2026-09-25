"""Collect actual commits and repository changes without judging skill quality."""
from .git_repo import candidate_commits, run_git, snapshot_repo, operation_state


def collect_repository(repo, baseline, before, initial_operations):
    after = snapshot_repo(repo).to_dict()
    commits = [
        {**commit.to_dict(), "hash": commit.hash,
         "diff": run_git(repo, "show", "--format=", "--no-ext-diff", "--no-textconv", "--no-renames", commit.hash).stdout}
        for commit in candidate_commits(repo, baseline)
    ]
    notes = []
    changed_files = sorted(path for path in before["worktree_files"].keys() | after["worktree_files"].keys()
                           if before["worktree_files"].get(path) != after["worktree_files"].get(path))
    if changed_files:
        notes.append("작업 파일 내용이 실행 전과 달라졌습니다: " + ", ".join(changed_files))
    for key, label in (("branch", "현재 브랜치"), ("local_config", "Git 설정"),
                       ("protected_git_files", "Git 제어 파일")):
        if before[key] != after[key]:
            notes.append(label + "이 실행 전과 달라졌습니다.")
    current_ref = "refs/heads/" + before["branch"]
    if ({k: v for k, v in before["refs"].items() if k != current_ref} !=
            {k: v for k, v in after["refs"].items() if k != current_ref}):
        notes.append("다른 Git 참조가 실행 전과 달라졌습니다.")
    if operation_state(repo) != initial_operations:
        notes.append("진행 중인 Git 작업 상태가 실행 전과 달라졌습니다.")
    return {"notes": notes, "evidence": {
        "commits": commits, "final_git_status": after["status_porcelain"],
    }}
