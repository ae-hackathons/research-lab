#!/usr/bin/env python3
"""A stand-in for `claude -p` in the kit's tests: prints stream-json rows with token usage, like a real session, and exits.

FAKE_TOKENS sets its output tokens (default 1000). FAKE_TOUCH=1 makes a runner touch a file in its experiment's folder,
so the heartbeat sees progress. FAKE_SLEEP keeps it alive for that many seconds. FAKE_ERROR makes it fail at once with that
message, as a session does when it can't reach the API. FAKE_USAGE=0.92 makes it report that share of the 5-hour limit as
used, with the window resetting at FAKE_RESETS (epoch seconds); FAKE_EXTRA=1 says it runs on extra usage."""

import json
import os
import sys
import time
from pathlib import Path

args = sys.argv[1:]
sid = args[args.index("--session-id") + 1] if "--session-id" in args else "s"
out = int(os.environ.get("FAKE_TOKENS", "1000"))


def emit(d):
    sys.stdout.write(json.dumps(d) + "\n")
    sys.stdout.flush()


emit({"type": "system", "subtype": "init", "session_id": sid})
if os.environ.get("FAKE_ERROR"):
    emit({"type": "result", "subtype": "success", "is_error": True, "session_id": sid, "num_turns": 1, "total_cost_usd": 0,
          "usage": {"input_tokens": 0, "output_tokens": 0}, "result": os.environ["FAKE_ERROR"]})
    sys.exit(1)
if os.environ.get("FAKE_USAGE"):
    used, resets = float(os.environ["FAKE_USAGE"]), int(os.environ.get("FAKE_RESETS") or time.time() + 3600)
    extra = bool(os.environ.get("FAKE_EXTRA"))
    emit({"type": "rate_limit_event", "session_id": sid, "rate_limit_info": {
        "status": "rejected" if extra else "allowed", "resetsAt": resets, "rateLimitType": "five_hour", "isUsingOverage": extra,
        "unifiedWindows": {"five_hour": {"utilization": used, "resetsAt": resets},
                           "seven_day": {"utilization": used / 4, "resetsAt": resets + 86400}}}})
for i in range(2):
    emit({"type": "assistant", "session_id": sid, "message": {"id": f"msg_{i}", "model": "claude-test", "usage": {
        "input_tokens": 5, "output_tokens": out // 2, "cache_read_input_tokens": 10000, "cache_creation_input_tokens": 2000}}})
if os.environ.get("FAKE_TOUCH") and os.environ.get("LAB_ROLE") == "runner":
    target = os.environ.get("LAB_AGENT", "").split("-", 1)[-1]
    for d in Path(os.environ["LAB_DIR"]).glob(f"homes/*/experiments/{target}-*"):
        (d / "notes.md").write_text(f"touched {time.time()}\n")
time.sleep(float(os.environ.get("FAKE_SLEEP", "0")))
emit({"type": "result", "subtype": "success", "session_id": sid, "num_turns": 2, "total_cost_usd": 0.05,
      "usage": {"input_tokens": 10, "output_tokens": out, "cache_read_input_tokens": 20000, "cache_creation_input_tokens": 4000},
      "modelUsage": {"claude-test": {"inputTokens": 10, "outputTokens": out, "cacheReadInputTokens": 20000,
                                     "cacheCreationInputTokens": 4000, "costUSD": 0.05}}})
