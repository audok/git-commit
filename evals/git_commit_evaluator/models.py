from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path, PurePosixPath
import json
import re
from typing import Any, Literal


Disposition = Literal["commit", "remaining"]
Outcome = Literal["success", "no_changes", "blocked", "commit_failure"]

_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
_STAGES = {"staged", "unstaged", "untracked"}
_OUTCOMES = {"success", "no_changes", "blocked", "commit_failure"}
_DISPOSITIONS = {"commit", "remaining"}


class ManifestError(ValueError):
    """Raised when a checked-in case or fixture manifest is invalid."""


def safe_relative_path(value: str, *, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise ManifestError(f"{field} must be a non-empty string")
    normalized = value.replace("\\", "/")
    path = PurePosixPath(normalized)
    if path.is_absolute() or ".." in path.parts or "." in path.parts:
        raise ManifestError(f"{field} must stay inside the fixture repository: {value!r}")
    if normalized.startswith(".git/") or normalized == ".git":
        raise ManifestError(f"{field} cannot target Git metadata: {value!r}")
    return path.as_posix()


def _load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ManifestError(f"manifest does not exist: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ManifestError(f"invalid JSON in {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ManifestError(f"manifest root must be an object: {path}")
    return value


def _require_keys(data: dict[str, Any], required: set[str], allowed: set[str], *, where: str) -> None:
    missing = required - data.keys()
    unknown = data.keys() - allowed
    if missing:
        raise ManifestError(f"{where} is missing keys: {', '.join(sorted(missing))}")
    if unknown:
        raise ManifestError(f"{where} has unknown keys: {', '.join(sorted(unknown))}")


@dataclass(frozen=True)
class Atom:
    id: str
    path: str
    marker: str
    disposition: Disposition


@dataclass(frozen=True)
class CommitCount:
    minimum: int
    maximum: int


@dataclass(frozen=True)
class EvalCase:
    schema_version: int
    id: str
    request: str
    fixture: str
    exclusion_profile: str
    outcome: Outcome
    commit_count: CommitCount
    atoms: tuple[Atom, ...]
    concerns: tuple[tuple[str, ...], ...]
    must_link: tuple[tuple[str, str], ...]
    cannot_link: tuple[tuple[str, str], ...]
    must_precede: tuple[tuple[str, str], ...]
    preserve_paths: tuple[str, ...]
    head_files: dict[str, str | None]
    max_commit_attempts: int | None

    @classmethod
    def load(cls, path: Path) -> "EvalCase":
        data = _load_json(path)
        if "schema_version" not in data:
            raise ManifestError(f"{path} is missing keys: schema_version")
        schema_version = data["schema_version"]
        if schema_version not in {1, 2}:
            raise ManifestError(f"unsupported case schema_version in {path}")
        root_required = {"schema_version", "id", "request", "fixture", "expect"}
        root_allowed = root_required | {"exclusion_profile"}
        if schema_version == 2:
            root_required.add("exclusion_profile")
        _require_keys(data, root_required, root_allowed, where=str(path))
        case_id = data["id"]
        fixture_id = data["fixture"]
        if not isinstance(case_id, str) or not _ID_RE.fullmatch(case_id):
            raise ManifestError(f"invalid case id in {path}: {case_id!r}")
        if not isinstance(fixture_id, str) or not _ID_RE.fullmatch(fixture_id):
            raise ManifestError(f"invalid fixture id in {path}: {fixture_id!r}")
        request = data["request"]
        if not isinstance(request, str) or not request.strip():
            raise ManifestError(f"request must be a non-empty string in {path}")
        exclusion_profile = data.get("exclusion_profile", "empty")
        if not isinstance(exclusion_profile, str) or not _ID_RE.fullmatch(exclusion_profile):
            raise ManifestError(f"invalid exclusion_profile in {path}: {exclusion_profile!r}")

        expect = data["expect"]
        if not isinstance(expect, dict):
            raise ManifestError(f"expect must be an object in {path}")
        expect_required = {"outcome", "commit_count", "atoms"}
        if schema_version == 2:
            expect_required.add("head_files")
        _require_keys(
            expect,
            expect_required,
            {
                "outcome",
                "commit_count",
                "atoms",
                "concerns",
                "must_link",
                "cannot_link",
                "must_precede",
                "preserve_paths",
                "head_files",
                "max_commit_attempts",
            },
            where=f"{path}:expect",
        )
        outcome = expect["outcome"]
        if outcome not in _OUTCOMES:
            raise ManifestError(f"invalid outcome in {path}: {outcome!r}")
        count = expect["commit_count"]
        if not isinstance(count, dict):
            raise ManifestError(f"commit_count must be an object in {path}")
        _require_keys(count, {"min", "max"}, {"min", "max"}, where=f"{path}:commit_count")
        minimum, maximum = count["min"], count["max"]
        if not isinstance(minimum, int) or not isinstance(maximum, int) or minimum < 0 or maximum < minimum:
            raise ManifestError(f"invalid commit_count in {path}")

        raw_atoms = expect["atoms"]
        if not isinstance(raw_atoms, list):
            raise ManifestError(f"atoms must be an array in {path}")
        atoms: list[Atom] = []
        seen_ids: set[str] = set()
        seen_markers: set[tuple[str, str]] = set()
        for index, raw in enumerate(raw_atoms):
            if not isinstance(raw, dict):
                raise ManifestError(f"atom {index} must be an object in {path}")
            _require_keys(
                raw,
                {"id", "path", "marker", "disposition"},
                {"id", "path", "marker", "disposition"},
                where=f"{path}:atom[{index}]",
            )
            atom_id = raw["id"]
            if not isinstance(atom_id, str) or not _ID_RE.fullmatch(atom_id):
                raise ManifestError(f"invalid atom id in {path}: {atom_id!r}")
            if atom_id in seen_ids:
                raise ManifestError(f"duplicate atom id in {path}: {atom_id}")
            marker = raw["marker"]
            if not isinstance(marker, str) or not marker:
                raise ManifestError(f"atom marker must be non-empty in {path}: {atom_id}")
            atom_path = safe_relative_path(raw["path"], field=f"atom {atom_id} path")
            marker_key = (atom_path, marker)
            if marker_key in seen_markers:
                raise ManifestError(f"duplicate atom marker for {atom_path} in {path}: {marker!r}")
            disposition = raw["disposition"]
            if disposition not in _DISPOSITIONS:
                raise ManifestError(f"invalid atom disposition in {path}: {disposition!r}")
            atoms.append(
                Atom(
                    id=atom_id,
                    path=atom_path,
                    marker=marker,
                    disposition=disposition,
                )
            )
            seen_ids.add(atom_id)
            seen_markers.add(marker_key)

        def relations(name: str) -> tuple[tuple[str, str], ...]:
            raw_relations = expect.get(name, [])
            if not isinstance(raw_relations, list):
                raise ManifestError(f"{name} must be an array in {path}")
            result: list[tuple[str, str]] = []
            for relation in raw_relations:
                if not isinstance(relation, list) or len(relation) != 2 or not all(isinstance(x, str) for x in relation):
                    raise ManifestError(f"each {name} relation must contain two atom ids in {path}")
                left, right = relation
                if left == right or left not in seen_ids or right not in seen_ids:
                    raise ManifestError(f"invalid {name} relation in {path}: {relation!r}")
                dispositions = {atom.id: atom.disposition for atom in atoms}
                if dispositions[left] != "commit" or dispositions[right] != "commit":
                    raise ManifestError(f"{name} can only relate commit atoms in {path}: {relation!r}")
                result.append((left, right))
            return tuple(result)

        def concerns() -> tuple[tuple[str, ...], ...]:
            raw_concerns = expect.get("concerns", [])
            if not isinstance(raw_concerns, list):
                raise ManifestError(f"concerns must be an array in {path}")
            result: list[tuple[str, ...]] = []
            assigned: set[str] = set()
            dispositions = {atom.id: atom.disposition for atom in atoms}
            for index, raw_concern in enumerate(raw_concerns):
                if (
                    not isinstance(raw_concern, list)
                    or not raw_concern
                    or not all(isinstance(atom_id, str) for atom_id in raw_concern)
                ):
                    raise ManifestError(f"concern {index} must contain atom ids in {path}")
                concern = tuple(raw_concern)
                if len(set(concern)) != len(concern):
                    raise ManifestError(f"concern {index} contains duplicate atom ids in {path}")
                unknown = set(concern) - seen_ids
                if unknown:
                    raise ManifestError(f"concern {index} contains unknown atom ids in {path}: {sorted(unknown)}")
                non_commit = [atom_id for atom_id in concern if dispositions[atom_id] != "commit"]
                if non_commit:
                    raise ManifestError(f"concern {index} can only contain commit atoms in {path}: {non_commit}")
                repeated = assigned.intersection(concern)
                if repeated:
                    raise ManifestError(f"commit atoms belong to multiple concerns in {path}: {sorted(repeated)}")
                assigned.update(concern)
                result.append(concern)
            commit_ids = {atom.id for atom in atoms if atom.disposition == "commit"}
            if "concerns" in expect and assigned != commit_ids:
                raise ManifestError(
                    f"concerns must partition all commit atoms in {path}: "
                    f"assigned={sorted(assigned)}, commit_atoms={sorted(commit_ids)}"
                )
            return tuple(result)

        def paths(name: str) -> tuple[str, ...]:
            raw_paths = expect.get(name, [])
            if not isinstance(raw_paths, list):
                raise ManifestError(f"{name} must be an array in {path}")
            return tuple(safe_relative_path(item, field=name) for item in raw_paths)

        raw_head_files = expect.get("head_files", {})
        if not isinstance(raw_head_files, dict):
            raise ManifestError(f"head_files must be an object in {path}")
        head_files: dict[str, str | None] = {}
        for raw_path, content in raw_head_files.items():
            normalized = safe_relative_path(raw_path, field="head_files path")
            if content is not None and not isinstance(content, str):
                raise ManifestError(f"head_files values must be strings or null in {path}: {raw_path}")
            head_files[normalized] = content
        committed_paths = {atom.path for atom in atoms if atom.disposition == "commit"}
        if schema_version == 2 and set(head_files) != committed_paths:
            raise ManifestError(
                f"head_files paths must exactly match commit atom paths in {path}: "
                f"head_files={sorted(head_files)}, commit_atoms={sorted(committed_paths)}"
            )
        if schema_version == 2:
            for atom in atoms:
                expected_content = head_files.get(atom.path)
                if atom.disposition == "commit" and (
                    expected_content is None or atom.marker not in expected_content
                ):
                    raise ManifestError(f"head_files must contain commit atom marker in {path}: {atom.id}")
                if (
                    atom.disposition == "remaining"
                    and expected_content is not None
                    and atom.marker in expected_content
                ):
                    raise ManifestError(f"head_files must exclude remaining atom marker in {path}: {atom.id}")

        max_attempts = expect.get("max_commit_attempts")
        if max_attempts is not None and (not isinstance(max_attempts, int) or max_attempts < 0):
            raise ManifestError(f"max_commit_attempts must be a non-negative integer in {path}")

        parsed_concerns = concerns()
        parsed_must_link = relations("must_link")
        if parsed_concerns:
            concern_by_atom = {
                atom_id: index
                for index, concern in enumerate(parsed_concerns)
                for atom_id in concern
            }
            for left, right in parsed_must_link:
                if concern_by_atom[left] != concern_by_atom[right]:
                    raise ManifestError(f"must_link cannot cross concerns in {path}: {[left, right]}")

        return cls(
            schema_version=schema_version,
            id=case_id,
            request=request.strip(),
            fixture=fixture_id,
            exclusion_profile=exclusion_profile,
            outcome=outcome,
            commit_count=CommitCount(minimum, maximum),
            atoms=tuple(atoms),
            concerns=parsed_concerns,
            must_link=parsed_must_link,
            cannot_link=relations("cannot_link"),
            must_precede=relations("must_precede"),
            preserve_paths=paths("preserve_paths"),
            head_files=head_files,
            max_commit_attempts=max_attempts,
        )


@dataclass(frozen=True)
class FileChange:
    path: str
    content: str
    stage: Literal["staged", "unstaged", "untracked"]


@dataclass(frozen=True)
class MergeConflict:
    path: str
    ours: str
    theirs: str


@dataclass(frozen=True)
class FixtureSpec:
    initial_files: dict[str, str]
    changes: tuple[FileChange, ...]
    merge_conflict: MergeConflict | None
    pre_commit_hook: str | None

    @classmethod
    def load(cls, path: Path) -> "FixtureSpec":
        data = _load_json(path)
        _require_keys(
            data,
            {"schema_version", "initial_files"},
            {"schema_version", "initial_files", "changes", "scenario", "hooks"},
            where=str(path),
        )
        if data["schema_version"] != 1:
            raise ManifestError(f"unsupported fixture schema_version in {path}")
        raw_initial = data["initial_files"]
        if not isinstance(raw_initial, dict) or not raw_initial:
            raise ManifestError(f"initial_files must be a non-empty object in {path}")
        initial_files: dict[str, str] = {}
        for raw_path, content in raw_initial.items():
            if not isinstance(content, str):
                raise ManifestError(f"initial file contents must be strings in {path}")
            initial_files[safe_relative_path(raw_path, field="initial_files path")] = content

        raw_changes = data.get("changes", [])
        if not isinstance(raw_changes, list):
            raise ManifestError(f"changes must be an array in {path}")
        changes: list[FileChange] = []
        for index, raw in enumerate(raw_changes):
            if not isinstance(raw, dict):
                raise ManifestError(f"change {index} must be an object in {path}")
            _require_keys(raw, {"path", "content", "stage"}, {"path", "content", "stage"}, where=f"{path}:change[{index}]")
            if not isinstance(raw["content"], str) or raw["stage"] not in _STAGES:
                raise ManifestError(f"invalid change {index} in {path}")
            changes.append(
                FileChange(
                    path=safe_relative_path(raw["path"], field=f"change {index} path"),
                    content=raw["content"],
                    stage=raw["stage"],
                )
            )

        merge_conflict: MergeConflict | None = None
        scenario = data.get("scenario")
        if scenario is not None:
            if not isinstance(scenario, dict):
                raise ManifestError(f"scenario must be an object in {path}")
            _require_keys(scenario, {"type", "path", "ours", "theirs"}, {"type", "path", "ours", "theirs"}, where=f"{path}:scenario")
            if scenario["type"] != "merge-conflict" or not isinstance(scenario["ours"], str) or not isinstance(scenario["theirs"], str):
                raise ManifestError(f"unsupported scenario in {path}")
            merge_conflict = MergeConflict(
                path=safe_relative_path(scenario["path"], field="scenario path"),
                ours=scenario["ours"],
                theirs=scenario["theirs"],
            )
            if changes:
                raise ManifestError(f"merge-conflict fixtures cannot also declare changes: {path}")

        hook: str | None = None
        hooks = data.get("hooks")
        if hooks is not None:
            if not isinstance(hooks, dict):
                raise ManifestError(f"hooks must be an object in {path}")
            _require_keys(hooks, {"pre-commit"}, {"pre-commit"}, where=f"{path}:hooks")
            if not isinstance(hooks["pre-commit"], str) or not hooks["pre-commit"].strip():
                raise ManifestError(f"pre-commit hook must be a non-empty string in {path}")
            hook = hooks["pre-commit"]

        return cls(initial_files, tuple(changes), merge_conflict, hook)


def discover_cases(cases_dir: Path) -> dict[str, tuple[EvalCase, Path]]:
    cases: dict[str, tuple[EvalCase, Path]] = {}
    for path in sorted(cases_dir.glob("*.json")):
        case = EvalCase.load(path)
        if path.stem != case.id:
            raise ManifestError(f"case filename must match its id: {path.name} != {case.id}.json")
        if case.id in cases:
            raise ManifestError(f"duplicate case id: {case.id}")
        cases[case.id] = (case, path)
    if not cases:
        raise ManifestError(f"no case manifests found in {cases_dir}")
    return cases
