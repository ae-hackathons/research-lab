"""Spend: the tokens the lab's agents use and the GPU-hours its jobs use, by agent, experiment, narrative, home and day.

One ledger, state/spend.jsonl, kept in git. It gets a row when an agent session ends (its tokens and dollars, from the
session's own result row), when a job ends (its GPU-hours), and when someone records spend by hand
(`lab spend E031 --gpu-hours 3`). Live sessions and running jobs count from their logs until they end.

Tokens are everything the model read and wrote: input, output, cache writes and cache reads, each kept apart too.

Caps, checked by `lab spawn`, by the heartbeat, and by the release of held jobs:
- the lab's tokens and dollars per day: lab.json agents.tokens_per_day (default 200M; 0 means no cap), agents.usd_per_day
- a home's tokens and agent-hours per day, and GPU-hours per week: home budget.tokens_per_day, agent_hours_per_day,
  gpu_hours_per_week
- a narrative's budget: tokens, gpu_hours and agent_hours (`lab narr set N02 budget.tokens 5000000`)
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from .util import append_jsonl, hours_since, iso, now, parse_time, read_json, read_jsonl

TOKEN_KEYS = ("input", "output", "cache_read", "cache_write")
DEFAULT_TOKENS_PER_DAY = 200000000  # about 95% are cache reads, which cost a tenth of the rest
ENDED_JOB = ("COMPLETED", "FAILED", "CANCELLED", "TIMEOUT", "OUT_OF_MEMORY", "NODE_FAIL", "PREEMPTED")


def ledger_path(lab):
    return lab.state / "spend.jsonl"


# ---------------------------------------------------------------- reading a session's usage

def _add_usage(u, inp, out, cread, cwrite):
    u["input"] += int(inp or 0)
    u["output"] += int(out or 0)
    u["cache_read"] += int(cread or 0)
    u["cache_write"] += int(cwrite or 0)


def _is_codex_log(path):
    try:
        with open(path, errors="replace") as fh:
            for _, line in zip(range(20), fh):
                if line.startswith("{"):
                    return bool(re.match(r'\{"type":\s*"(thread|turn|item)\.', line)) or '"type":"error"' in line.replace(" ", "")
    except OSError:
        return False
    return False


def codex_usage(path):
    """Tokens and turns of one `codex exec --json` session. Codex reports no price: its dollars stay unknown."""
    from .ops import codex_events
    u = {k: 0 for k in TOKEN_KEYS}
    turns, final, error, answered = 0, False, "", 0
    for d in codex_events(path):
        t = d.get("type")
        if t == "item.completed":
            answered += 1  # the model replied: Codex is reachable, though tokens come only when the turn ends
        elif t == "turn.completed":
            x = d.get("usage") or {}
            cached = int(x.get("cached_input_tokens") or 0)
            _add_usage(u, max(0, int(x.get("input_tokens") or 0) - cached), x.get("output_tokens"), cached, 0)
            turns += 1
            final, error = True, ""
        elif t == "turn.failed":
            final, error = True, str((d.get("error") or {}).get("message") or "the turn failed")[:200]
        elif t == "error":
            error = str(d.get("message") or "error")[:200]
    if not final and not error:  # it ended before any event: its last words are plain text (a login or a flag it refused)
        try:
            text = [x.strip() for x in open(path, errors="replace") if x.strip() and not x.startswith("{")]
        except OSError:
            text = []
        if text and re.search(r"error|denied|not logged|unauthori|limit|unknown|invalid", text[-1], re.I):
            error = text[-1][:200]
    u["tokens"] = sum(u[k] for k in TOKEN_KEYS)
    u.update(usd=None, turns=turns, final=final, error=error, models=["codex"], answered=answered)
    return u


def usage_from_log(path, host=""):
    """Tokens, dollars and turns of one headless session, from its stream-json log (Claude) or JSON event log (Codex).

    Final once the session's result row is in (its modelUsage counts every model, subagents included). Until then,
    the sum over the assistant messages so far, one per message id."""
    if host == "codex" or _is_codex_log(path):
        return codex_usage(path)
    u = {k: 0 for k in TOKEN_KEYS}
    usd, turns, models, results, msgs = None, 0, set(), [], {}
    try:
        fh = open(path, errors="replace")
    except OSError:
        return None
    with fh:
        for line in fh:
            if '"usage"' not in line and '"result"' not in line:
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if not isinstance(d, dict):
                continue
            if d.get("type") == "result":
                results.append(d)
            elif d.get("type") == "assistant":
                m = d.get("message")
                if isinstance(m, dict) and isinstance(m.get("usage"), dict):
                    msgs[m.get("id") or f"_{len(msgs)}"] = (m.get("model") or "", m["usage"])
    if results:
        for r in results[-1:]:  # a session that went on after a result has several, and each one's totals include the last's
            mu = r.get("modelUsage") if isinstance(r.get("modelUsage"), dict) else {}
            if mu:
                for model, x in mu.items():
                    if not isinstance(x, dict):
                        continue
                    models.add(x.get("canonicalModel") or model)
                    _add_usage(u, x.get("inputTokens"), x.get("outputTokens"), x.get("cacheReadInputTokens"),
                               x.get("cacheCreationInputTokens"))
            else:
                x = r.get("usage") or {}
                _add_usage(u, x.get("input_tokens"), x.get("output_tokens"), x.get("cache_read_input_tokens"),
                           x.get("cache_creation_input_tokens"))
            if r.get("total_cost_usd") is not None:
                usd = float(r["total_cost_usd"])
        turns = sum(int(r.get("num_turns") or 0) for r in results)
    else:
        for model, x in msgs.values():
            if model:
                models.add(model)
            _add_usage(u, x.get("input_tokens"), x.get("output_tokens"), x.get("cache_read_input_tokens"),
                       x.get("cache_creation_input_tokens"))
        turns = len(msgs)
    u["tokens"] = sum(u[k] for k in TOKEN_KEYS)
    last = results[-1] if results else {}
    u["error"] = str(last.get("result") or last.get("subtype") or "error")[:200] if last.get("is_error") else ""
    u.update(usd=round(usd, 4) if usd is not None else None, turns=turns, final=bool(results),
             models=sorted(m for m in models if m))
    return u


# What a session's last words look like when it failed for a reason that has nothing to do with its work: no network, a
# usage limit, an overloaded API, an expired login. A bad request (400) is the session's own failure.
OUTAGE = re.compile(r"can't reach|unable to connect|connection (error|closed|reset|refused)|ENOTFOUND|ECONN|ETIMEDOUT|EAI_AGAIN|"
                    r"socket hang up|timed out|overloaded|rate.?limit|usage.?limit|hit your .*limit|limit reached|credit balance|quota|"
                    r"stream disconnected|error sending request|"
                    r"API Error: (401|403|408|409|429|5\d\d)|/login|OAuth|not logged in|authenticat", re.I)


def is_outage(text):
    return bool(OUTAGE.search(text or ""))


# ---------------------------------------------------------------- attribution

def attribute(lab, home_id, target):
    """(experiment, narrative) that a target belongs to: E031 and its card's narrative, N02, or neither."""
    t = str(target or "").upper()
    if re.fullmatch(r"E\d+", t):
        try:
            d = lab.home(home_id).exp_dir(t, must=False)
        except Exception:
            d = None
        card = read_json(d / "card.json", {}) if d else {}
        return t, (card or {}).get("narrative") or ""
    if re.fullmatch(r"N\d+", t):
        return "", t
    return "", ""


# ---------------------------------------------------------------- settling: one ledger row when a session or job ends

def settle_agent(lab, row):
    """Write an ended agent session's spend to the ledger, once."""
    if row.get("settled"):
        return None
    u = usage_from_log(row.get("log", ""), row.get("host", "")) or {k: 0 for k in TOKEN_KEYS + ("tokens", "turns")}
    if u.get("error"):
        row["error"], row["outage"] = u["error"], is_outage(u["error"])
    exp, narr = attribute(lab, row.get("home"), row.get("target"))
    ended = row.get("ended") or iso()
    start = parse_time(row.get("started"))
    end = parse_time(ended)
    hours = max(0.0, (end - start).total_seconds() / 3600) if start and end else 0.0
    rec = {"t": ended, "kind": "agent", "home": row.get("home", ""), "agent": row.get("name", ""), "role": row.get("role", ""),
           "target": row.get("target", ""), "exp": exp, "narrative": narr, "session": row.get("session_id", ""),
           "started": row.get("started", ""), "hours": round(hours, 3), "host": row.get("host", "claude"),
           **{k: int(u.get(k) or 0) for k in TOKEN_KEYS + ("tokens",)},
           "usd": u.get("usd"), "turns": u.get("turns", 0), "models": u.get("models", []), "final": bool(u.get("final")),
           "cut_short": bool(row.get("outage") or row.get("limit_stop"))}  # no reach, or the limit: says nothing of its work
    append_jsonl(ledger_path(lab), rec)
    row["usage"] = {k: rec[k] for k in TOKEN_KEYS + ("tokens", "usd", "turns")}
    row["settled"] = True
    return rec


def settle_jobs(lab, jobs, homes=None):
    """Write each ended job's GPU-hours to the ledger, once. `jobs` is the list poll() is about to save."""
    out = []
    for j in jobs:
        if j.get("ledgered") or j.get("state") not in ENDED_JOB or j.get("gpu_hours") is None:
            continue
        exp, narr = attribute(lab, j.get("home"), j.get("exp"))
        rec = {"t": j.get("ended") or iso(), "kind": "gpu", "home": j.get("home", ""), "job": j.get("id", ""),
               "exp": exp, "narrative": narr, "cluster": j.get("cluster", ""), "gpus": int(j.get("gpus") or 0),
               "gpu_hours": round(float(j.get("gpu_hours") or 0), 3), "state": j.get("state"), "started": j.get("started", "")}
        append_jsonl(ledger_path(lab), rec)
        j["ledgered"] = True
        out.append(rec)
    return out


def record_manual(lab, home, exp, gpu_hours=0.0, usd=0.0, tokens=0):
    from .model import caller
    e, narr = attribute(lab, home.id, exp)
    rec = {"t": iso(), "kind": "manual", "home": home.id, "exp": e, "narrative": narr, "gpu_hours": round(float(gpu_hours or 0), 3),
           "usd": round(float(usd or 0), 4), "tokens": int(tokens or 0), "by": caller().agent}
    append_jsonl(ledger_path(lab), rec)
    return rec


# ---------------------------------------------------------------- totals

def _zero():
    return {"tokens": 0, "input": 0, "output": 0, "cache_read": 0, "cache_write": 0, "usd": 0.0, "gpu_hours": 0.0,
            "agent_hours": 0.0, "sessions": 0, "jobs": 0}


def _add(acc, r):
    for k in TOKEN_KEYS + ("tokens",):
        acc[k] += int(r.get(k) or 0)
    acc["usd"] += float(r.get("usd") or 0)
    acc["gpu_hours"] += float(r.get("gpu_hours") or 0)
    acc["agent_hours"] += float(r.get("hours") or 0) if r.get("kind") in ("agent", "agent-live") else 0.0
    acc["sessions"] += 1 if r.get("kind") in ("agent", "agent-live") else 0
    acc["jobs"] += 1 if r.get("kind") in ("gpu", "gpu-live") else 0


def _round(acc):
    return dict(acc, usd=round(acc["usd"], 2), gpu_hours=round(acc["gpu_hours"], 2), agent_hours=round(acc["agent_hours"], 2))


def live_rows(lab, agents=None, jobs=None):
    """What live sessions and running jobs have used so far, as ledger-shaped rows."""
    out = []
    agents = agents if agents is not None else (read_json(lab.state / "agents.json", {}) or {}).get("agents", [])
    for a in agents:
        if a.get("state") not in ("running", "idle") or a.get("settled"):
            continue
        u = a.get("usage") or {}
        exp, narr = a.get("exp"), a.get("narrative")
        if exp is None or narr is None:
            exp, narr = attribute(lab, a.get("home"), a.get("target"))
        out.append({"t": iso(), "kind": "agent-live", "home": a.get("home", ""), "agent": a.get("name", ""), "role": a.get("role", ""),
                    "target": a.get("target", ""), "exp": exp, "narrative": narr, "hours": hours_since(a.get("started")) or 0.0,
                    **{k: int(u.get(k) or 0) for k in TOKEN_KEYS + ("tokens",)}, "usd": u.get("usd")})
    jobs = jobs if jobs is not None else (read_json(lab.state / "jobs.json", {}) or {}).get("jobs", [])
    for j in jobs:
        if j.get("state") == "RUNNING" and j.get("started"):
            exp, narr = attribute(lab, j.get("home"), j.get("exp"))
            out.append({"t": iso(), "kind": "gpu-live", "home": j.get("home", ""), "job": j.get("id", ""), "exp": exp,
                        "narrative": narr, "gpu_hours": (hours_since(j["started"]) or 0.0) * int(j.get("gpus") or 0)})
        elif j.get("state") in ENDED_JOB and j.get("gpu_hours") is not None and not j.get("ledgered"):
            exp, narr = attribute(lab, j.get("home"), j.get("exp"))  # ended before the ledger existed
            out.append({"t": j.get("ended") or "", "kind": "gpu", "home": j.get("home", ""), "job": j.get("id", ""), "exp": exp,
                        "narrative": narr, "gpu_hours": float(j.get("gpu_hours") or 0)})
    return out


def legacy_rows(lab, home_ids, ledger):
    """Hand-recorded spend on cards from before the ledger: counted by experiment and narrative, on no day."""
    manual = {}
    for r in ledger:
        if r.get("kind") == "manual" and r.get("exp"):
            m = manual.setdefault((r.get("home"), r["exp"]), [0.0, 0.0])
            m[0] += float(r.get("gpu_hours") or 0)
            m[1] += float(r.get("usd") or 0)
    out = []
    for hid in home_ids:
        home = lab.home(hid)
        for d in home.exp_dirs():
            card = read_json(d / "card.json", {}) or {}
            sp = card.get("spent") or {}
            g, u = float(sp.get("gpu_hours") or 0), float(sp.get("usd") or 0)
            mg, mu = manual.get((hid, card.get("id")), [0.0, 0.0])
            if g - mg > 1e-9 or u - mu > 1e-9:
                out.append({"t": "", "kind": "manual", "home": hid, "exp": card.get("id", ""), "narrative": card.get("narrative") or "",
                            "gpu_hours": max(0.0, g - mg), "usd": max(0.0, u - mu)})
    return out


def summarize(lab, home_id=None, days=14, agents=None, jobs=None, ledger=None):
    """Spend today, this week and by day, by narrative, experiment, role and agent; for one home or the whole lab."""
    ledger = ledger if ledger is not None else read_jsonl(ledger_path(lab))
    hids = [home_id] if home_id else lab.home_ids()
    rows = ledger + live_rows(lab, agents, jobs) + legacy_rows(lab, hids, ledger)
    if home_id:
        rows = [r for r in rows if r.get("home") == home_id]
    t_now = now()
    today = iso(t_now)[:10]
    day_keys = [iso(t_now - __import__("datetime").timedelta(days=i))[:10] for i in range(days)][::-1]
    total, td, week = _zero(), _zero(), _zero()
    by_day = {d: _zero() for d in day_keys}
    by_narr, by_exp, by_role, by_agent = {}, {}, {}, {}
    for r in rows:
        _add(total, r)
        t = r.get("t") or ""
        if t[:10] == today:
            _add(td, r)
        if t and (hours_since(t, t_now) or 0) <= 24 * 7:
            _add(week, r)
        if t[:10] in by_day:
            _add(by_day[t[:10]], r)
        if r.get("narrative"):
            _add(by_narr.setdefault(r["narrative"], _zero()), r)
        if r.get("exp"):
            _add(by_exp.setdefault(r["exp"], _zero()), r)
        if r.get("role"):
            _add(by_role.setdefault(r["role"], _zero()), r)
        if r.get("agent"):
            _add(by_agent.setdefault(r["agent"], _zero()), r)
    live_tokens = sum(int(r.get("tokens") or 0) for r in rows if r.get("kind") == "agent-live")
    top = sorted(by_agent.items(), key=lambda kv: -kv[1]["tokens"])[:20]
    return {"home": home_id or "", "today": _round(td), "week": _round(week), "total": _round(total),
            "days": [dict(_round(by_day[d]), day=d) for d in day_keys],
            "by_narrative": {k: _round(v) for k, v in sorted(by_narr.items())},
            "by_exp": {k: _round(v) for k, v in sorted(by_exp.items())},
            "by_role": {k: _round(v) for k, v in sorted(by_role.items())},
            "by_agent": [dict(_round(v), agent=k) for k, v in top], "live_tokens": live_tokens}


# ---------------------------------------------------------------- caps

def lab_caps(lab):
    cfg = lab.config.get("agents") or {}
    tpd = cfg.get("tokens_per_day")
    return {"tokens_per_day": DEFAULT_TOKENS_PER_DAY if tpd is None else int(tpd or 0),
            "usd_per_day": float(cfg.get("usd_per_day") or 0)}


def home_caps(home):
    b = home.settings.get("budget") or {}
    return {"tokens_per_day": int(b.get("tokens_per_day") or 0), "agent_hours_per_day": float(b.get("agent_hours_per_day") or 0),
            "gpu_hours_per_week": float(b.get("gpu_hours_per_week") or 0)}


def _m(n):
    n = float(n or 0)
    return f"{n / 1e6:.1f}M" if n >= 1e6 else f"{n / 1e3:.0f}k" if n >= 1e3 else f"{int(n)}"


def agent_cap_reasons(lab, home=None, lab_sum=None, home_sum=None):
    """Why no new agent may start now, if a daily cap is reached: the lab's, and the home's when one is given."""
    out = []
    lc = lab_caps(lab)
    s = lab_sum or summarize(lab, days=1)
    if lc["tokens_per_day"] and s["today"]["tokens"] >= lc["tokens_per_day"]:
        out.append(f"the lab used {_m(s['today']['tokens'])} of its {_m(lc['tokens_per_day'])} tokens today (lab.json agents.tokens_per_day)")
    if lc["usd_per_day"] and s["today"]["usd"] >= lc["usd_per_day"]:
        out.append(f"the lab spent ${s['today']['usd']:.2f} of its ${lc['usd_per_day']:.2f} today (lab.json agents.usd_per_day)")
    if home is not None:
        hc = home_caps(home)
        hs = home_sum or summarize(lab, home.id, days=1)
        if hc["tokens_per_day"] and hs["today"]["tokens"] >= hc["tokens_per_day"]:
            out.append(f"home {home.id} used {_m(hs['today']['tokens'])} of its {_m(hc['tokens_per_day'])} tokens today "
                       f"(budget.tokens_per_day)")
        if hc["agent_hours_per_day"] and hs["today"]["agent_hours"] >= hc["agent_hours_per_day"]:
            out.append(f"home {home.id} used {hs['today']['agent_hours']:.1f} of its {hc['agent_hours_per_day']:g} agent-hours today "
                       f"(budget.agent_hours_per_day)")
    return out


def narrative_over(home, nid, home_sum, kinds=("tokens", "gpu_hours", "agent_hours")):
    """Why a narrative's budget is spent, for each kind it sets a budget on."""
    from .detectors import DEFAULTS
    d = home.narr_dir(nid, must=False)
    n = read_json(d / "narrative.json", {}) if d else {}
    b = (n or {}).get("budget") or {}
    tol = float(((home.settings.get("detectors") or {}).get("budget-burn") or DEFAULTS.get("budget-burn") or {}).get("tolerance") or 0)
    spent = home_sum["by_narrative"].get(nid) or _zero()
    out = []
    for k in kinds:
        cap = float(b.get(k) or 0)
        if cap and float(spent.get(k) or 0) >= cap * (1 + tol):
            unit = {"tokens": "tokens", "gpu_hours": "GPU-hours", "agent_hours": "agent-hours"}[k]
            have = _m(spent[k]) if k == "tokens" else f"{float(spent[k]):.1f}"
            out.append(f"{nid} spent {have} of its {(_m(cap) if k == 'tokens' else f'{cap:g}')} {unit} (budget.{k})")
    return out


def gpu_hold_reason(lab, home, job, home_sum):
    """Why a held job stays held: the home's weekly GPU-hours or its narrative's GPU budget is spent."""
    hc = home_caps(home)
    week = home_sum["week"]["gpu_hours"]
    if hc["gpu_hours_per_week"] and week + 1e-9 >= hc["gpu_hours_per_week"]:
        return f"home {home.id} used {week:.1f} of its {hc['gpu_hours_per_week']:g} GPU-hours this week (budget.gpu_hours_per_week)"
    _, narr = attribute(lab, home.id, job.get("exp"))
    if narr:
        over = narrative_over(home, narr, home_sum, kinds=("gpu_hours",))
        if over:
            return over[0]
    return ""


# ---------------------------------------------------------------- the report

def fmt_tokens(n):
    return _m(n)


def report_lines(s, caps=None):
    t, w = s["today"], s["week"]
    out = [f"today: {_m(t['tokens'])} tokens (in {_m(t['input'])}, out {_m(t['output'])}, cache read {_m(t['cache_read'])}, "
           f"cache write {_m(t['cache_write'])}), ${t['usd']:.2f} at list price, {t['agent_hours']:.1f} agent-hours in {t['sessions']} sessions, "
           f"{t['gpu_hours']:.1f} GPU-hours",
           f"7 days: {_m(w['tokens'])} tokens, ${w['usd']:.2f} at list price, {w['agent_hours']:.1f} agent-hours, {w['gpu_hours']:.1f} GPU-hours"]
    if caps:
        set_ = [f"{k.replace('_', ' ')} {(_m(v) if 'tokens' in k else f'{v:g}')}" for k, v in caps.items() if v]
        out.append("caps: " + (", ".join(set_) if set_ else "none set"))
    if s.get("live_tokens"):
        out.append(f"live sessions so far: {_m(s['live_tokens'])} tokens (counted until they end)")
    return out
