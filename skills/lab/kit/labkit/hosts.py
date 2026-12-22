"""Agent hosts: Claude Code and Codex, side by side in one lab (docs/08).

`agents.host` is the host the heartbeat starts agents on: `claude` (`claude -p`) or `codex` (`codex exec`). `agents.hosts`
names another per role: `claude`, `codex`, `other` (not the host that did the work under review, so a review is a second
model's) or `any` (whichever has fewer live agents). New labs have `{"critic": "other"}`.

A host that can't be reached (no network, a usage limit, an expired login) is down until one of its sessions gets an
answer again. While it is down the heartbeat starts its agents on the other host (`agents.fallback`), and tries it again
with one agent every `run.probe_minutes`. A host that isn't installed is never picked; `agents.codex: false` turns Codex off.

`supervised` is the older Codex mode: no heartbeat, and one Codex thread takes each role by hand (`lab.py as`).
Any session, Claude or Codex, interactive or headless, can work in the same lab at once: records change only through
`lab.py`, under file locks, and an experiment is one runner's at a time (its lease).
"""

from __future__ import annotations

import glob
import os
import shutil

from .util import die

HOSTS = ("claude", "codex")
MODES = HOSTS + ("supervised",)
CHOICES = HOSTS + ("other", "any")
ROLE_DEFAULTS = {"critic": "other"}
LEGACY = {"local": "claude"}


def _older(version, than):
    def parts(v):
        try:
            return tuple(int(x) for x in str(v or "0").split(".")[:3])
        except ValueError:
            return (0,)
    return parts(version) < parts(than)


def mode(lab):
    """claude, codex or supervised. Labs before 2.5 used `local` for Claude and `codex` for supervised Codex."""
    ag = lab.config.get("agents") or {}
    h = ag.get("host") or "claude"
    h = LEGACY.get(h, h)
    if h == "codex" and _older(lab.config.get("version"), "2.5.0"):
        return "supervised"
    if h not in MODES:
        die(f"unknown agents.host {h!r}. Choose one of {', '.join(MODES)}")
    return h


def normalize(name):
    """A host name as written in lab.json or in an agent's row: '' when unknown."""
    name = LEGACY.get(name or "", name or "")
    return name if name in HOSTS else ""


def other(host):
    return "codex" if host == "claude" else "claude"


def role_choice(lab, role):
    ag = lab.config.get("agents") or {}
    by = ag.get("hosts")
    if by is None:
        by = ROLE_DEFAULTS
    return by.get(role) or ""


# ---------------------------------------------------------------- finding the programs

def _extension_codex():
    """The Codex CLI that ships inside the VS Code extension, newest first, when `codex` isn't on PATH."""
    pats = [os.path.expanduser(p) for p in ("~/.vscode/extensions/openai.chatgpt-*/bin/*/codex",
                                            "~/.cursor/extensions/openai.chatgpt-*/bin/*/codex")]
    found = [p for pat in pats for p in glob.glob(pat) if os.access(p, os.X_OK)]
    return sorted(found, key=lambda p: os.stat(p).st_mtime)[-1] if found else ""


def binary(lab, host):
    """The program that runs a host's agents, or "" when it isn't installed."""
    ag = lab.config.get("agents") or {}
    if ag.get(host) is False or ag.get(host) in ("off", "none"):
        return ""  # the researcher turned this host off
    name = str(ag.get(host) or host)
    if name == "auto":  # on PATH, else the one inside the VS Code extension (`lab init` writes this when it finds only that)
        return shutil.which(host) or (_extension_codex() if host == "codex" else "")
    path = os.path.expanduser(name)
    if os.sep in path:
        return path if os.access(path, os.X_OK) else ""
    return shutil.which(path) or ""


def codex_setting():
    """What `lab init` writes for agents.codex: codex when it is on PATH, auto when only the editor extension has it."""
    if shutil.which("codex"):
        return "codex"
    return "auto" if _extension_codex() else "codex"


def installed(lab):
    return [h for h in HOSTS if binary(lab, h)]


# ---------------------------------------------------------------- who is calling

def detect():
    """The host of the session running this command: LAB_HOST, or what Claude Code and Codex set for their tools."""
    h = normalize(os.environ.get("LAB_HOST", "").strip())
    if h:
        return h
    if os.environ.get("CLAUDECODE") or os.environ.get("CLAUDE_CODE_SESSION_ID"):
        return "claude"
    if os.environ.get("CODEX_THREAD_ID"):
        return "codex"
    return ""


# ---------------------------------------------------------------- whose work, which host next

def work_host(lab, home, target, agents=None):
    """The host that last worked on a target as its runner or writer: from the agents' rows, else from the events."""
    from .ops import _load_agents
    rows = agents if agents is not None else _load_agents(lab)
    for a in reversed(rows):
        if a.get("target") == target and a.get("role") in ("runner", "writer") and a.get("home") in (home.id, None, ""):
            h = normalize(a.get("host") or "claude")
            if h:
                return h
    for e in reversed(lab.events()):
        if e.get("target") == target and e.get("role") in ("runner", "writer") and normalize(e.get("host")):
            return normalize(e["host"])
    return ""


def down(agents):
    """{host: why} for each host whose last session to end couldn't reach it, and none of whose live sessions has had an
    answer since."""
    from .heartbeat import _live
    out = {}
    for h in HOSTS:
        mine = [a for a in agents if normalize(a.get("host") or "claude") == h]
        ended = [a for a in mine if a.get("ended") and not _live(a)]
        last = max(enumerate(ended), key=lambda x: (x[1]["ended"], x[0]), default=(0, None))[1]
        if not last or not last.get("outage"):
            continue
        if any(_live(a) and ((a.get("usage") or {}).get("tokens") or (a.get("usage") or {}).get("answered")) for a in mine):
            continue  # a live session has had an answer: it is back
        out[h] = {"why": last.get("error") or f"agents can't reach {h}", "since": last.get("ended", "")}
    return out


def pick(lab, role, work="", out=None, live=None, probe=()):
    """(host, note) for an agent the heartbeat starts. `out` is down(), `live` counts live agents by host, `probe` the
    down hosts that may get one agent this beat to see whether they are back."""
    out, live = out or {}, live or {}
    default = mode(lab)
    if default not in HOSTS:
        default = "claude"
    want = role_choice(lab, role) or default
    note = ""
    have = installed(lab)
    if want == "other":
        base = work or default
        want = other(base)
        note = f"a second model, after {base}'s work"
    elif want == "any":
        pool = [h for h in have if h not in out] or have or [default]
        want = min(pool, key=lambda h: (live.get(h, 0), h != default))
    if want not in HOSTS:
        want = default
    if want in have and (want not in out or want in probe):
        if want in out:
            note = (note + "; " if note else "") + f"trying {want} again"
        return want, note
    ag = lab.config.get("agents") or {}
    alt = [h for h in have if h != want and h not in out]
    if alt and (want not in have or ag.get("fallback", True)):  # fallback is about outages: a missing host is never used
        why = f"{want} is down" if want in have else f"{want} isn't installed or is off (agents.{want})"
        return alt[0], why + (", so the same model as the work reviews it" if note and alt[0] == work else "")
    return want, note  # nothing else to use: the plan names it, and spawn refuses it if it can't run
