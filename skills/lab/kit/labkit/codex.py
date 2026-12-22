"""Sessions the heartbeat didn't start: someone's own Claude Code or Codex chat, taking a role by hand.

`lab.py as runner E031` prints the role's brief; `lab.py as runner E031 -- lease E031` runs one lab command in that role.
The chat keeps its conversation and its own tool permissions; the lab keeps its checks and records, and says which host
did what. This works in any lab, next to the heartbeat's own agents: an experiment is one session's at a time (its lease,
which names the session), so a chat and a headless agent never work one line at once.

In a `supervised` lab (agents.host) there is no heartbeat: one Codex thread runs each role in turn, and the lab never
starts a model. `lab.py codex ...` is the older name for `lab.py as ...`.
"""

from __future__ import annotations

import os
import shlex

from .model import caller
from .util import die


def invocation(lab, home, role, target):
    return shlex.join(["python3", str(lab.root / "lab.py"), "--home", home, "as", role, target])


def brief(lab, home, role, target, name, extra=""):
    from .hosts import detect
    from .ops import build_prompt
    command = invocation(lab, home.id, role, target)
    host = detect()
    instructions, task = build_prompt(
        lab, home, role, target, extra,
        command=f"{command} --",
        guidance="Use the current session and its tool permissions. Each command sets your role for that invocation only. "
                 "Take the lease before you write to an experiment: it names this session, so no other session works the "
                 "same line meanwhile. Report any handoff or unresolved checks to the researcher, who schedules the next "
                 "role by hand." + (" A heartbeat runs in this lab: its agents work the other lines." if not lab.supervised else ""),
    )
    return {"host": host or ("codex" if lab.supervised else ""), "name": name, "role": role, "home": home.id,
            "target": target, "instructions": instructions, "task": task}


def supervise(args, lab):
    from .cli import run, say
    from .ops import resolve_target
    if caller().role != "researcher":
        die("only the researcher can select another role")
    home, target, name = resolve_target(lab, args.role, args.target, args.home)
    if not args.command:
        packet = brief(lab, home, args.role, target, name)
        say(packet["instructions"], "\n\n" + packet["task"])
        return
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    env = {"LAB_HOME": home.id, "LAB_ROLE": args.role, "LAB_AGENT": name}
    saved = {key: os.environ.get(key) for key in env}
    try:
        os.environ.update(env)
        return run(command, lab=lab)
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def plan(lab, dry_run, say):
    """Reuse the heartbeat's scheduler for a single preview, without starting a loop."""
    from .heartbeat import beat, summary_line
    if not dry_run:
        die("Codex is supervised. Use run --once --dry-run to plan work in the current thread.")
    report = beat(lab, dry_run=True)
    for task in report["spawned"]:
        task.pop("host", None)  # the chat itself takes each role, so no host is picked
    say("Supervised Codex plan. No agents launched or decisions applied.")
    say(summary_line(report))
    for task in report["spawned"]:
        say("  " + invocation(lab, task["home"], task["role"], task["target"]))
    for reason in report["skipped"][:6]:
        say(f"  held back: {reason}")
    return 0
