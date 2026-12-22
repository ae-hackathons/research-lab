#!/usr/bin/env python3
"""A stand-in for `codex exec --json` in the kit's tests: prints Codex's JSON events with token usage, and exits.

FAKE_TOKENS sets its output tokens (default 1000). FAKE_TOUCH=1 makes a runner touch a file in its experiment's folder.
FAKE_SLEEP keeps it alive for that many seconds. FAKE_CODEX_ERROR makes the turn fail at once with that message, as a
session does on a usage limit. FAKE_CODEX_EDIT=<path> reports a file change to that path (a hand edit of a record).
FAKE_CODEX_ENV=<file> writes the LAB_* and parent-session variables it saw there, as JSON."""

import json
import os
import sys
import time
from pathlib import Path

args = sys.argv[1:]
out = int(os.environ.get("FAKE_TOKENS", "1000"))


def emit(d):
    sys.stdout.write(json.dumps(d) + "\n")
    sys.stdout.flush()


if os.environ.get("FAKE_CODEX_ENV"):
    keep = [k for k in os.environ if k.startswith("LAB_") or k in ("CLAUDECODE", "CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID")]
    Path(os.environ["FAKE_CODEX_ENV"]).write_text(json.dumps({"env": {k: os.environ[k] for k in keep}, "argv": args}))
emit({"type": "thread.started", "thread_id": "0199aaaa-bbbb-7ccc-8ddd-eeeeffff0000"})
emit({"type": "turn.started"})
if os.environ.get("FAKE_CODEX_ERROR"):
    emit({"type": "error", "message": os.environ["FAKE_CODEX_ERROR"]})
    emit({"type": "turn.failed", "error": {"message": os.environ["FAKE_CODEX_ERROR"]}})
    sys.exit(1)
emit({"type": "item.completed", "item": {"id": "item_0", "type": "reasoning", "text": "Reading the page."}})
emit({"type": "item.started", "item": {"id": "item_1", "type": "command_execution", "command": "python3 lab/lab.py page E001",
                                       "status": "in_progress"}})
emit({"type": "item.completed", "item": {"id": "item_1", "type": "command_execution", "command": "python3 lab/lab.py page E001",
                                         "aggregated_output": "E001 ...", "exit_code": 0, "status": "completed"}})
if os.environ.get("FAKE_CODEX_EDIT"):
    emit({"type": "item.completed", "item": {"id": "item_2", "type": "file_change", "status": "completed",
                                             "changes": [{"path": os.environ["FAKE_CODEX_EDIT"], "kind": "update"}]}})
if os.environ.get("FAKE_TOUCH") and os.environ.get("LAB_ROLE") == "runner":
    target = os.environ.get("LAB_AGENT", "").split("-", 1)[-1]
    for d in Path(os.environ["LAB_DIR"]).glob(f"homes/*/experiments/{target}-*"):
        (d / "notes.md").write_text(f"touched {time.time()}\n")
time.sleep(float(os.environ.get("FAKE_SLEEP", "0")))
emit({"type": "item.completed", "item": {"id": "item_3", "type": "agent_message", "text": "Done for this session."}})
emit({"type": "turn.completed", "usage": {"input_tokens": 24000, "cached_input_tokens": 20000, "output_tokens": out,
                                          "reasoning_output_tokens": out // 2}})
