from __future__ import annotations

from dataclasses import asdict, dataclass
import json


@dataclass(frozen=True)
class CommandEvent:
    id: str
    command: str
    status: str | None
    exit_code: int | None

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class ParsedTrace:
    invalid_lines: tuple[str, ...]
    commands: tuple[CommandEvent, ...]
    reasoning_summaries: tuple[str, ...]
    final_message: str
    usage: dict[str, int]

    def to_dict(self) -> dict[str, object]:
        return {
            "invalid_lines": list(self.invalid_lines),
            "commands": [command.to_dict() for command in self.commands],
        }


def _reasoning_summary_texts(value: object) -> tuple[str, ...]:
    entries = value if isinstance(value, list) else [value]
    texts: list[str] = []
    for entry in entries:
        if isinstance(entry, str):
            texts.append(entry)
        elif isinstance(entry, dict) and isinstance(entry.get("text"), str):
            texts.append(entry["text"])
    return tuple(texts)


def parse_jsonl(raw: str) -> ParsedTrace:
    invalid_lines: list[str] = []
    commands_by_id: dict[str, CommandEvent] = {}
    command_order: list[str] = []
    reasoning_by_id: dict[str, tuple[str, ...]] = {}
    reasoning_order: list[str] = []
    messages: list[str] = []
    usage: dict[str, int] = {}
    anonymous_counter = 0
    anonymous_reasoning_counter = 0

    for line in raw.splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            invalid_lines.append(line)
            continue
        if not isinstance(event, dict):
            invalid_lines.append(line)
            continue
        item = event.get("item")
        if isinstance(item, dict) and item.get("type") == "command_execution":
            command = item.get("command")
            if isinstance(command, str):
                item_id = item.get("id")
                if not isinstance(item_id, str):
                    anonymous_counter += 1
                    item_id = f"anonymous-{anonymous_counter}"
                if item_id not in commands_by_id:
                    command_order.append(item_id)
                raw_exit = item.get("exit_code")
                exit_code = raw_exit if isinstance(raw_exit, int) else None
                commands_by_id[item_id] = CommandEvent(
                    id=item_id,
                    command=command,
                    status=item.get("status") if isinstance(item.get("status"), str) else None,
                    exit_code=exit_code,
                )
        if isinstance(item, dict) and item.get("type") == "reasoning":
            item_id = item.get("id")
            if not isinstance(item_id, str):
                anonymous_reasoning_counter += 1
                item_id = f"anonymous-reasoning-{anonymous_reasoning_counter}"
            if item_id not in reasoning_by_id:
                reasoning_order.append(item_id)
            reasoning_by_id[item_id] = (
                _reasoning_summary_texts(item.get("summary"))
                or _reasoning_summary_texts(item.get("text"))
            )
        if isinstance(item, dict) and item.get("type") == "agent_message" and isinstance(item.get("text"), str):
            messages.append(item["text"])
        if event.get("type") == "turn.completed" and isinstance(event.get("usage"), dict):
            for key, value in event["usage"].items():
                if isinstance(value, int):
                    usage[key] = usage.get(key, 0) + value

    return ParsedTrace(
        invalid_lines=tuple(invalid_lines),
        commands=tuple(commands_by_id[item_id] for item_id in command_order),
        reasoning_summaries=tuple(
            summary
            for item_id in reasoning_order
            for summary in reasoning_by_id[item_id]
        ),
        final_message=messages[-1] if messages else "",
        usage=usage,
    )
