from __future__ import annotations

import json
import unittest

from git_commit_evaluator.trace import parse_jsonl


class TraceParserTests(unittest.TestCase):
    def test_deduplicates_command_lifecycle_and_collects_usage(self) -> None:
        events = [
            {
                "type": "item.started",
                "item": {
                    "id": "item-1",
                    "type": "command_execution",
                    "command": "git status --short",
                    "status": "in_progress",
                },
            },
            {
                "type": "item.completed",
                "item": {
                    "id": "item-1",
                    "type": "command_execution",
                    "command": "git status --short",
                    "status": "completed",
                    "exit_code": 0,
                },
            },
            {
                "type": "item.started",
                "item": {
                    "id": "reasoning-1",
                    "type": "reasoning",
                    "summary": ["Inspect the repository state"],
                    "content": ["raw reasoning is not collected"],
                },
            },
            {
                "type": "item.completed",
                "item": {
                    "id": "reasoning-1",
                    "type": "reasoning",
                    "summary": [
                        "Inspect the repository state",
                        {"text": "Prepare the commit"},
                    ],
                    "content": ["raw reasoning is not collected"],
                },
            },
            {
                "type": "item.completed",
                "item": {
                    "id": "reasoning-2",
                    "type": "reasoning",
                    "text": "Verify the final repository state",
                },
            },
            {"type": "item.completed", "item": {"id": "item-2", "type": "agent_message", "text": "done"}},
            {
                "type": "turn.completed",
                "usage": {
                    "input_tokens": 10,
                    "cached_input_tokens": 7,
                    "output_tokens": 3,
                    "reasoning_output_tokens": 2,
                },
            },
        ]
        raw = "\n".join(["not-json", *(json.dumps(event) for event in events)])

        trace = parse_jsonl(raw)

        self.assertEqual(1, len(trace.commands))
        self.assertEqual(0, trace.commands[0].exit_code)
        self.assertEqual(
            (
                "Inspect the repository state",
                "Prepare the commit",
                "Verify the final repository state",
            ),
            trace.reasoning_summaries,
        )
        self.assertEqual("done", trace.final_message)
        self.assertEqual(
            {
                "input_tokens": 10,
                "cached_input_tokens": 7,
                "output_tokens": 3,
                "reasoning_output_tokens": 2,
            },
            trace.usage,
        )
        self.assertNotIn("usage", trace.to_dict())
        self.assertNotIn("reasoning_summaries", trace.to_dict())
        self.assertNotIn("final_message", trace.to_dict())
        self.assertEqual(("not-json",), trace.invalid_lines)
        self.assertFalse(hasattr(trace, "events"))


if __name__ == "__main__":
    unittest.main()
