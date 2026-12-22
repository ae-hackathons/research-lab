"""Operations: agent hosts, transcripts, and the job list.

The agent host is an adapter (docs/14): `claude -p` sessions and `codex exec` sessions sit behind the same spawn / list /
stop functions, and one lab can run both at once (hosts.py says which an agent gets).
"""

from __future__ import annotations

import glob
import json
import os
import re
import shlex
import signal as _signal
import subprocess
import uuid
from pathlib import Path

from .model import ROLES, active_directives, lease_get, lease_path, norm_exp_id
from .util import die, file_lock, hours_since, iso, now, parse_time, read_json, write_json

AGENT_ROLES = [r for r in ROLES if r != "researcher"]
FIRST_TASK = {
    "director": "Be the director of home {home}. Run one steering tick now: read `lab.py brief --peek` and `lab.py signal list`, "
                "answer each open signal with a move inside the policy, account for every active narrative, triage the inbox, "
                "and write decisions only for what the policy says is the researcher's.",
    "decider": "Be the decider of home {home}: the researcher isn't answering, so you stand in for them. Run `lab.py decider` first: "
               "it lists what is due. Answer the open decisions it says you may, make the moves not made yet, and judge each line it "
               "names (`lab.py judge`): is it getting somewhere, is the approach sound, is the angle worth pursuing? Then make each "
               "judgement's move in this session. Cap dead ends, and leave the lab with something worth doing.",
    "runner": "Be the runner for {target}. Take its lease (`lab.py lease {target}`), read `lab.py page {target}`, and carry it "
              "to its next state: design, review, registration, the next step, or a verdict. Write every result through lab.py. "
              "When it waits on a job or a review, record the handoff and end the session.",
    "critic": "Be the critic. Review {target}: if no review of it is open, open one (`lab.py review open {target}`); read "
              "the points and answers so far. In round one, raise everything that should block. Once every blocking point has "
              "an answer you accept, close it with a pass in this session, with anything minor as notes. Look for the missing "
              "control, the confound, the over-read.",
    "scout": "Be the scout for {target}: check novelty and related work, file literature entries (`lab.py lit add`) and "
             "hunches from what you find.",
    "steward": "Be the steward of home {home}: run `lab.py tick`, read the agents' transcripts for results not yet on cards, "
               "release held jobs within caps, and keep the brief current.",
    "writer": "Be the writer for {target}: build the outline or draft from the ledger (`lab.py paper outline {target}`), cite "
              "facts, never type numbers, and run `lab.py paper check {target}` until it passes.",
    "across": "Be the scout for home {home}, looking across the lab's homes. Read what the other homes found (their "
              "KNOWLEDGE.md under lab/homes/<home>/, and `lab.py --home <home> status`) next to this home's open narratives. "
              "File a hunch here (`lab.py hunch add \"...\" --narrative N01`) for each connection that would change what this "
              "home does next: a mechanism they share, a result or method one home can lend the other, a contradiction. Name "
              "the other home's result each one rests on, check novelty first (`lab.py lit add` for what you find), and file "
              "at most three, none restating finished work.",
    "links": "Judge the proposed links in home {home}: `lab.py links list` shows each, with the words its two results share "
             "and the test it implies. For each, read both results (`lab.py page E031`, `lab.py show E031`), then confirm it "
             "(`lab.py connect X07 --confirm \"why it holds\"`, adding `--test \"...\"` for a sharper test or `--type ...` to "
             "retype it) or reject it (`lab.py connect X07 --reject \"why not\"`). Confirm only a link a reader of both results "
             "would accept: one mechanism, one confound, one way of failing, or a real contradiction. Shared words alone are "
             "not a link. A confirmed link files its hunch for the director.",
}


# ---------------------------------------------------------------- agents

def agents_path(lab):
    return lab.state / "agents.json"


def _load_agents(lab):
    return (read_json(agents_path(lab), {}) or {}).get("agents", [])


def _save_agents(lab, rows):
    write_json(agents_path(lab), {"agents": rows, "updated": iso()})


_CHILDREN = {}  # pid -> Popen, for the agents and jobs this process started (the heartbeat's)


def _cmdline(pid):
    """A process's command line, or None when it can't be read."""
    try:
        r = subprocess.run(["ps", "-ww", "-o", "command=", "-p", str(int(pid))], capture_output=True, text=True, timeout=5)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else ""


def _alive(pid, token=""):
    """Whether a pid still runs. With a token (an agent's session id, which is on its command line), also whether it is
    still that agent: a pid the system gave to another program since is not alive, and must never be signalled."""
    if not pid:
        return False
    try:
        pid = int(pid)
    except ValueError:
        return False
    if pid in _CHILDREN:  # a child stays a zombie until reaped: poll() reaps it
        if _CHILDREN[pid].poll() is None:
            return True
        del _CHILDREN[pid]
        return False
    try:
        if os.waitpid(pid, os.WNOHANG)[0]:
            return False
    except (ChildProcessError, OSError):
        pass
    try:
        os.kill(int(pid), 0)
    except (OSError, ValueError):
        return False
    if token:
        line = _cmdline(pid)
        if line is not None and str(token) not in line:
            return False
    return True


def resolve_target(lab, role, target, home_id=None):
    """(home, target id, agent name) for a role and a target such as E031, N02 or a home id."""
    if target in lab.home_ids():
        home = lab.home(target)
        return home, home.id, f"{role}-{home.id}"
    home = lab.home(home_id)
    t = target.upper()
    if re.fullmatch(r"E\d+", t):
        t = norm_exp_id(t)
        home.exp_dir(t)
    elif re.fullmatch(r"N\d+", t):
        t = f"N{int(t[1:]):02d}"
        home.narr_dir(t)
    return home, t, f"{role}-{t}" if role not in ("director", "decider") else f"{role}-{home.id}"


def build_prompt(lab, home, role, target, extra="", *, command=None, guidance=None, task=None):
    dirs = active_directives(home)
    obj = home.json.get("objective") or {}
    launcher = lab.root / "lab.py"
    from .jobs import places_text
    from .model import role_guide
    guide = role_guide(lab.root, role)
    extra_tools = ((lab.config.get("agents") or {}).get("allowed_tools_by_role") or {}).get(role, "")
    if command is None:
        command = f"python3 {launcher}"
        guidance = (
            f"Run each lab command on its own, exactly as `{command} <command> ...`: your role and name are already "
            "set in the environment, and a command with anything before it (cd, VAR=value, another command and &&) is denied. "
            "Read any file with Read, Grep and Glob, also outside the lab. Every other shell command (ls, cat, python) is denied "
            "unless the researcher allowed it" + (f": you also have {extra_tools}." if extra_tools else ", so don't spend turns trying.")
        )
    sys_prompt = "\n".join([
        f"You are the {role} of a research lab (research-lab v2). The lab lives at {lab.root}; your home is `{home.id}` "
        f"({home.title}). Your target is {target}.",
        (f"Before anything else, read {guide}: it is how the {role} works (the lab-{role} skill). The lab's rules are in "
         f"{lab.root / 'PROTOCOL.md'}." if guide else f"Use the lab-{role} skill for how to work, and the `lab` skill for the lab's rules."),
        f"Use `{command} <command> ...` for every lab command (aliased below as lab.py). "
        "Never edit the lab's JSON or generated pages by hand.",
        guidance,
        f"Objective v{obj.get('version', 0)}: {obj.get('goal') or '(not written)'} Mode {obj.get('mode', '')}, horizon "
        f"{obj.get('horizon', '')}, deliverable {obj.get('deliverable', '')}.",
        f"The bar: {obj.get('bar') or '(not written)'}",
        "Active directives (the researcher's words, binding):" if dirs else "No active directives.",
        *[f"- {r['id']}: \"{r['text']}\"" for r in dirs],
        *(places_text(lab) if role in ("runner", "director", "critic", "scout") else []),
        "You answer decisions here, so don't leave one open for want of the researcher. What only they know or may do, leave to "
        "them with `lab.py decisions D003 --keep \"why\"`. Don't wait in the chat; there is no one there." if role == "decider" else
        "When something is the researcher's call, write a decision (`lab.py ask`) with options, a recommendation and, "
        "where the policy allows, a default. Don't wait in the chat; there is no one there." if role == "director" else
        f"When something is the researcher's call, mail director-{home.id} the options and what you recommend: the director "
        "writes the decision. Don't wait in the chat; there is no one there.",
    ])
    key = task or ("links" if role in ("critic", "scout") and target == home.id else role)
    task = (FIRST_TASK.get(key, "Work on {target}.").format(home=home.id, target=target) + (" " + extra if extra else ""))
    return sys_prompt, task


# A headless session asks no one, so any tool it isn't allowed is denied. Every role may run the lab's own commands and
# read; edits are allowed by the permission mode. A runner that runs its own code needs more: the researcher adds it in
# lab.json, under agents.allowed_tools_by_role.runner (for example "Bash(python3 experiments/*:*)").
LAB_TOOLS = "Bash(python3 lab/lab.py:*) Bash(python3 ./lab/lab.py:*) Read Grep Glob"


# the researcher's logins: agents read files anywhere on this computer, except where these live
LOGIN_FILES = ("~/.aws/**", "~/.ssh/**", "~/.netrc", "~/.config/gh/**", "~/.config/gcloud/**", "~/.kube/**", "~/.docker/config.json",
               "~/.cache/huggingface/token", "~/.cache/huggingface/stored_tokens", "~/.huggingface/**", "~/.claude/.credentials.json",
               "~/.claude.json", "~/.git-credentials", "~/.npmrc", "~/.pypirc", "~/.modal.toml", "//**/.env", "//**/.env.*")


def denied_tools(lab):
    """What an agent's file tools can't touch: the lab's records and kit, which change only through `lab` commands, and logins."""
    r = str(lab.root).rstrip("/")
    pats = [f"/{r}/**/*.json", f"/{r}/**/*.jsonl", f"/{r}/kit/**", f"/{r}/lab.py", f"/{r}/PROTOCOL.md",
            f"/{r}/state/jobs/**", f"/{r}/homes/*/experiments/*/results/J*/**"]  # what was checked, and what came back
    return " ".join([f"{tool}({p})" for tool in ("Edit", "Write") for p in pats] + [f"Read({p})" for p in LOGIN_FILES])


def allowed_tools(cfg, role, launcher=None):
    base = cfg.get("allowed_tools") or LAB_TOOLS
    if launcher and not cfg.get("allowed_tools"):
        base += f" Bash(python3 {launcher}:*)"
    extra = (cfg.get("allowed_tools_by_role") or {}).get(role, "")
    return (base + " " + extra).strip()


# what a child session must not inherit from the session that started the heartbeat: it would pass for that session
PARENT_ENV = ("CLAUDECODE", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_ENTRYPOINT", "CODEX_THREAD_ID", "CODEX_TOOL_CALL_ID",
              "LAB_APPROVED", "LAB_HOST")


def codex_guidance(lab, launcher):
    return (f"Run each lab command as `python3 {launcher} <command> ...`: your role and name are already set in the "
            "environment. You may read any file. Write only inside the lab folder, and never edit the lab's records (its "
            ".json and .jsonl files), its kit or its generated pages by hand: every record changes through lab.py, and the "
            "lab checks. Work in small steps and record each through lab.py as you go: a session that goes quiet for a long "
            "time inside one reply is stopped.")


def codex_argv(lab, cfg, text, model=None):
    from .hosts import binary
    argv = [binary(lab, "codex") or cfg.get("codex") or "codex", "exec", "--json", "--skip-git-repo-check",
            "-C", str(lab.root), "-s", cfg.get("codex_sandbox") or "workspace-write"]
    if model or cfg.get("codex_model"):
        argv += ["-m", model or cfg["codex_model"]]
    argv += [str(x) for x in cfg.get("codex_flags") or []]
    return argv + [text]


def spawn(lab, role, target, home=None, prompt="", dry_run=False, model=None, over_cap=False, why="", host=None, host_note="",
          task_key=None):
    from .hosts import HOSTS, pick, work_host
    from .model import caller
    from .spend import agent_cap_reasons, attribute
    if role not in AGENT_ROLES:
        die(f"role is one of {', '.join(AGENT_ROLES)}")
    h, t, name = resolve_target(lab, role, target, home)
    cfg = lab.config.get("agents") or {}
    if lab.supervised:
        from .codex import brief, invocation
        if not dry_run:
            die(f"Codex is supervised. Use {invocation(lab, h.id, role, t)} in the current session.")
        return brief(lab, h, role, t, name, prompt)
    if host and host not in HOSTS:
        die(f"--host is one of {', '.join(HOSTS)}")
    rows = list_agents(lab, refresh=True)
    work = work_host(lab, h, t, rows) if role == "critic" else ""
    if not host:
        host, host_note = pick(lab, role, work=work)
    from .hosts import binary
    if not dry_run and not binary(lab, host):
        die(f"{host} isn't installed or is off here (agents.{host} in lab.json)")
    over = agent_cap_reasons(lab, h)
    if over and not (over_cap and caller().is_researcher):
        die("over a spend cap: " + "; ".join(over) + ". Raise the cap, wait for tomorrow (UTC), or, as the researcher, "
            "pass --over-cap")
    live = [r for r in rows if r["state"] in ("running", "idle")]
    if any(r["name"] == name for r in live):
        die(f"{name} is already running (pid {next(r['pid'] for r in live if r['name'] == name)})")
    if len(live) >= int(cfg.get("max_live") or 8):
        die(f"{len(live)} agents are live (the lab's max_live); stop one first")
    if role == "runner":
        runners = [r for r in live if r["role"] == "runner" and r.get("home") == h.id]
        if len(runners) >= int(h.settings["limits"].get("live_runners", 8)):
            die(f"home {h.id} already has {len(runners)} live runners (the limit)")
        cur = lease_get(h, t)
        if cur and not cur["expired"] and cur["agent"] != name:
            die(f"{t} is leased to {cur['agent']}")
    sid = str(uuid.uuid4())
    extra = prompt
    last = next((r for r in reversed(rows) if r["name"] == name and r["state"] not in ("running", "idle")), None)
    if last and last.get("silent_stop"):
        extra = (extra + " " if extra else "") + ("Your last session was stopped after it went quiet inside one reply. Work "
                                                  "in smaller steps, and record each one through lab.py as you go.")
    if role == "critic" and work:
        extra = (extra + " " if extra else "") + (f"The work under review was done on {work}; you run on {host}." +
                                                  (" You are the second model: check it as one." if host != work else ""))
    project = lab.root.parent if lab.root.name == "lab" else lab.root
    if host == "codex":
        launcher = lab.root / "lab.py"
        sys_prompt, task = build_prompt(lab, h, role, t, extra, task=task_key, command=f"python3 {launcher}",
                                        guidance=codex_guidance(lab, launcher))
        cmd = codex_argv(lab, cfg, f"{sys_prompt}\n\n{task}\n\n(lab session {sid})", model=model)
        cwd = lab.root
    else:
        sys_prompt, task = build_prompt(lab, h, role, t, extra, task=task_key)
        claude = cfg.get("claude") or "claude"
        cmd = [claude, "-p", task, "--session-id", sid, "-n", name, "--append-system-prompt", sys_prompt,
               "--permission-mode", cfg.get("permission_mode") or "acceptEdits", "--output-format", "stream-json", "--verbose"]
        if project != lab.root:
            cmd += ["--add-dir", str(lab.root)]
        cmd += ["--allowedTools", allowed_tools(cfg, role, lab.root / "lab.py")]
        cmd += ["--disallowedTools", denied_tools(lab)]
        if cfg.get("max_budget_usd"):
            cmd += ["--max-budget-usd", str(cfg["max_budget_usd"])]
        if model or cfg.get("model"):
            cmd += ["--model", model or cfg["model"]]
        cwd = project
    env = {k: v for k, v in os.environ.items() if k not in PARENT_ENV}
    env.update(LAB_ROLE=role, LAB_AGENT=name, LAB_DIR=str(lab.root), LAB_HOME=h.id, LAB_SESSION=sid, LAB_HOST=host)
    log = lab.state / "agents" / f"{name}.{sid[:8]}.jsonl"  # one log per session: its tokens are its own
    exp, narr = attribute(lab, h.id, t)
    rec = {"name": name, "role": role, "home": h.id, "target": t, "exp": exp, "narrative": narr, "session_id": sid,
           "host": host, "started": iso(), "state": "running", "log": str(log), "cwd": str(cwd),
           "cmd": " ".join(shlex.quote(c) for c in cmd[:3]) + " …"}
    if work:
        rec["work_host"] = work
    if host_note:
        rec["host_note"] = host_note
    if dry_run:
        rec["argv"] = cmd
        rec["env"] = {k: env[k] for k in ("LAB_ROLE", "LAB_AGENT", "LAB_DIR", "LAB_HOME", "LAB_SESSION", "LAB_HOST")}
        return rec
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "ab") as out:
        try:
            p = subprocess.Popen(cmd, cwd=str(cwd), env=env, stdout=out, stderr=subprocess.STDOUT,
                                 stdin=subprocess.DEVNULL, start_new_session=True)
        except OSError as e:
            die(f"couldn't start {host} ({cmd[0]}): {e.strerror or e}")
    _CHILDREN[p.pid] = p
    rec["pid"] = p.pid
    with file_lock(agents_path(lab)):
        rows = _load_agents(lab)
        rows.append(rec)
        _save_agents(lab, rows)
    h.event("Agent", t, f"{name} spawned on {host} (session {sid[:8]})" + (f" {why}" if why else "") +
            (f" ({host_note})" if host_note else ""), extra={"host": host})
    return rec


KEEP_ENDED_DAYS = 3


def _mtime_iso(path):
    import datetime as _dt
    try:
        return iso(_dt.datetime.fromtimestamp(Path(path).stat().st_mtime, _dt.timezone.utc).replace(microsecond=0))
    except (OSError, ValueError):
        return ""


def list_agents(lab, refresh=False):
    """The lab's agent sessions. Refreshing marks ended ones, reads live ones' logs for activity and tokens so far,
    and writes each ended session's spend to the ledger once."""
    from .spend import settle_agent, usage_from_log
    with file_lock(agents_path(lab)):
        rows = _load_agents(lab)
        if refresh:
            for r in rows:
                if r["state"] in ("running", "idle"):
                    act = _mtime_iso(r.get("log", "")) if r.get("log") else ""
                    if act:
                        r["last_active"] = act
                    if not _alive(r.get("pid"), r.get("session_id")):
                        r["state"] = "exited"
                        r["ended"] = r.get("last_active") or iso()
                        if (parse_time(r["ended"]) or now()) > now():
                            r["ended"] = iso()
                    else:
                        idle = hours_since(r.get("last_active")) if r.get("last_active") else None
                        r["state"] = "idle" if idle is not None and idle > 1 / 6 else "running"
                        u = usage_from_log(r.get("log", ""), r.get("host", ""))
                        if u:
                            r["usage"] = {k: u[k] for k in ("input", "output", "cache_read", "cache_write", "tokens", "usd", "turns")}
                if r["state"] in ("running", "idle") or not r.get("settled"):
                    scan_transcript(r)
                if r["state"] not in ("running", "idle") and not r.get("settled"):
                    settle_agent(lab, r)
            latest = {}
            for r in rows:
                latest[r["name"]] = r
            rows = [r for r in rows if r["state"] in ("running", "idle") or latest[r["name"]] is r
                    or (hours_since(r.get("ended")) or 0) <= 24 * KEEP_ENDED_DAYS]
            _save_agents(lab, rows)
    return rows


def stop_agent(lab, name, why="stopped by the researcher", limit=False, silent=False):
    from .spend import settle_agent
    with file_lock(agents_path(lab)):
        rows = _load_agents(lab)
        r = next((x for x in rows if x["name"] == name and x["state"] in ("running", "idle")), None)
        if not r:
            die(f"no live agent {name}")
        if _alive(r.get("pid"), r.get("session_id")):  # only the agent itself: never a pid the system reused since
            try:
                os.killpg(int(r["pid"]), _signal.SIGTERM)
            except (OSError, ValueError):
                try:
                    os.kill(int(r["pid"]), _signal.SIGTERM)
                except (OSError, ValueError):
                    pass
        r["state"], r["ended"] = "stopped", iso()
        if limit:
            r["limit_stop"] = True  # not its doing: it starts again, and this session is no stall
        if silent:
            r["silent_stop"] = True  # its next session hears why, and works in smaller steps
        settle_agent(lab, r)
        _save_agents(lab, rows)
    home = lab.home(r["home"])
    cur = lease_get(home, r["target"])
    if cur and cur["agent"] == name:
        lease_path(home, r["target"]).unlink()
    home.event("Agent", r["target"], f"{name} {why}")
    return r


# ---------------------------------------------------------------- transcripts

def transcript_files(session_id):
    return glob.glob(os.path.expanduser(f"~/.claude/projects/*/{session_id}.jsonl"))


def text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(x.get("text", "") for x in content if isinstance(x, dict) and x.get("type") == "text")
    return ""


RECORD_CMD = re.compile(r"lab\.py[\"']?\s+(?:--home\s+\S+\s+)?(fact|hyp|plain|log|verdict|step|validity|state|drop|set)\b")
RESULT_HINT = re.compile(r"\b(results?/|metrics?\.json|eval_.*\.json|AUROC|accuracy|CI \[|95% CI|p ?= ?0\.\d)", re.I)


def scan_transcript(agent):
    """The last time an agent wrote a record through lab.py, and the last time its transcript showed a result."""
    if agent.get("host") == "codex":
        return scan_codex(agent)
    sid = agent.get("session_id")
    if not sid:
        return agent
    files = transcript_files(sid)
    src = files[0] if files else agent.get("log")
    if not src or not Path(src).exists():
        return agent
    last_write, last_result = agent.get("last_record_write", ""), agent.get("last_result_seen", "")
    for line in open(src, errors="replace"):
        try:
            d = json.loads(line)
        except ValueError:
            continue
        ts = d.get("timestamp") or ""
        msg = d.get("message") or {}
        content = msg.get("content") if isinstance(msg, dict) else None
        if isinstance(content, list):
            for x in content:
                if not isinstance(x, dict):
                    continue
                if x.get("type") == "tool_use":
                    blob = json.dumps(x.get("input", {}))
                    if RECORD_CMD.search(blob):
                        last_write = max(last_write, ts) if ts else last_write
                elif x.get("type") == "tool_result":
                    blob = text_of(x.get("content")) if not isinstance(x.get("content"), str) else x["content"]
                    if blob and RESULT_HINT.search(blob[:4000]):
                        last_result = max(last_result, ts) if ts else last_result
    agent["last_record_write"], agent["last_result_seen"] = last_write, last_result
    return agent


def codex_events(path):
    """The JSON rows of a `codex exec --json` log, skipping anything else it printed."""
    try:
        fh = open(path, errors="replace")
    except OSError:
        return
    with fh:
        for line in fh:
            if not line.startswith("{"):
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if isinstance(d, dict):
                yield d


# a record or the kit, written some other way than through lab.py: the lab's JSON, its kit, its launcher, its rules
# the kit's own records and code, relative to the lab folder; an agent's own files (job configs, scripts, data) are not
PROTECTED = re.compile(r"^(state/|kit/|lab\.json$|lab\.py$|PROTOCOL\.md$|homes/[^/]+/[^/]+\.jsonl?$|"
                       r"homes/[^/]+/(reviews|leases|mail)/|homes/[^/]+/(experiments|narratives)/[^/]+/[^/]+\.jsonl?$|"
                       r"homes/[^/]+/narratives/[^/]+/paper/build/[^/]+\.json$)|/results/J\d+/")
# where a shell command writes: a redirect, tee, sed -i, the far end of mv or cp, rm, or Python opening a file to write
WRITE_TARGETS = (re.compile(r"(?<![0-9&])>>?\s*([^\s;&|<>]+)"), re.compile(r"\btee\s+(?:-a\s+)?([^\s;&|]+)"),
                 re.compile(r"\bsed\s+-i\S*(?:\s+''|\s+\"\")?\s+(?:'[^']*'|\"[^\"]*\"|\S+)\s+([^\s;&|]+)"),
                 re.compile(r"\b(?:mv|cp)\s+(?:-\S+\s+)*\S+\s+([^\s;&|]+)"), re.compile(r"\brm\s+(?:-\S+\s+)*([^\s;&|]+)"),
                 re.compile(r"open\(\s*['\"]([^'\"]+)['\"]\s*,\s*['\"][wax]"))


def written_paths(cmd):
    return [m.strip("'\"") for rx in WRITE_TARGETS for m in rx.findall(cmd or "")]


def _protected(path, lab_dir):
    path = os.path.realpath(str(path or "")) if path else ""
    lab_dir = os.path.realpath(lab_dir) if lab_dir else ""
    base = lab_dir.rstrip("/") + "/"
    return bool(lab_dir and path) and path.startswith(base) and bool(PROTECTED.search(path[len(base):]))


def scan_codex(agent):
    """A Codex session's log: its thread id, and any record it changed by hand instead of through lab.py."""
    lab_dir = str(Path(agent.get("log", "")).resolve().parent.parent.parent) if agent.get("log") else ""
    edits = list(agent.get("hand_edits") or [])
    for d in codex_events(agent.get("log", "")):
        if d.get("type") == "thread.started" and d.get("thread_id"):
            agent["thread_id"] = d["thread_id"]
        item = d.get("item") if d.get("type") == "item.completed" else None
        if not isinstance(item, dict):
            continue
        if item.get("type") == "file_change":
            for c in item.get("changes") or []:
                path = c.get("path", "") if isinstance(c, dict) else ""
                if _protected(path, lab_dir) and path not in edits:
                    edits.append(path)
        elif item.get("type") == "command_execution":
            cmd = str(item.get("command") or "")
            if "lab.py" in cmd:
                continue
            for w in written_paths(cmd):  # a codex session's commands run in the lab folder
                w = w if w.startswith("/") else f"{lab_dir}/{w}"
                if _protected(w, lab_dir) and w not in edits:
                    edits.append(w)
    if edits:
        agent["hand_edits"] = edits[:20]
    return agent


def mid_tool(path, tail=65536):
    """Whether a session's log ends inside a tool call (a command still running), not inside the model's own reply."""
    try:
        with open(path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(0, size - tail))
            lines = fh.read().decode(errors="replace").splitlines()
    except OSError:
        return False
    open_ids = set()
    for line in lines:
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if not isinstance(d, dict):
            continue
        t = d.get("type")
        if t in ("item.started", "item.completed") and isinstance(d.get("item"), dict):  # codex
            it = d["item"]
            if it.get("type") in ("command_execution", "mcp_tool_call", "web_search", "file_change"):
                (open_ids.add if t == "item.started" else open_ids.discard)(it.get("id"))
        elif t in ("assistant", "user"):  # claude
            for x in (d.get("message") or {}).get("content") or []:
                if isinstance(x, dict) and x.get("type") == "tool_use":
                    open_ids.add(x.get("id"))
                elif isinstance(x, dict) and x.get("type") == "tool_result":
                    open_ids.discard(x.get("tool_use_id"))
    return bool(open_ids)


# ---------------------------------------------------------------- compute: the job list (what runs, and how, is in jobs.py)

def jobs_path(lab):
    return lab.state / "jobs.json"


def _load_jobs(lab):
    return (read_json(jobs_path(lab), {}) or {}).get("jobs", [])


def _save_jobs(lab, jobs):
    write_json(jobs_path(lab), {"jobs": jobs, "updated": iso()})


def ssh(host, command, timeout=90):
    sock = os.path.expanduser("~/.ssh/lab-%C")  # short: macOS caps socket paths near 104 chars
    args = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=20", "-o", "ControlMaster=auto",
            "-o", f"ControlPath={sock}", "-o", "ControlPersist=2h", host, command]
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout)


def gres_gpus(text):
    nums = [int(x) for pair in re.findall(r"gres/gpu(?::[a-z0-9_]+)?[=:](\d+)|gpu:(?:[a-z0-9_]+:)?(\d+)", text) for x in pair if x]
    return max(nums, default=0)


def _clusters(lab):
    c = (lab.config.get("compute") or {}).get("clusters") or {}
    if isinstance(c, list):  # v1 shape
        c = {x["label"]: x for x in c}
    return c
