"""The Claude plan's usage limits, as the agents' own sessions report them (docs/08).

Every session's log carries `rate_limit_event` rows: how much of the 5-hour and the weekly window is used, when each
resets, and whether the session runs on extra usage, which the plan can bill. The limits are the account's, so they count
the researcher's own sessions too. The heartbeat collects the rows into state/usage.jsonl, stops starting agents near a
limit, stops the live ones before it is reached, and starts them again once the window resets. state/usage_sessions.json
says who used each 5-hour session: each experiment, the rest of the lab, and everything outside it.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
from pathlib import Path

from .util import append_jsonl, file_lock, iso, now, parse_time, read_json, read_jsonl, write_json

NAMES = {"five_hour": "5-hour", "seven_day": "weekly"}


def history_path(lab):
    return lab.state / "usage.jsonl"


def name_of(window):
    return NAMES.get(window, str(window).replace("_", " "))


def _at(epoch):
    return iso(dt.datetime.fromtimestamp(int(epoch), dt.timezone.utc))


def _row(info, t):
    """One report as a history row, or None. `w` is {window: [share used, when it resets]}."""
    if not isinstance(info, dict):
        return None
    w = {}
    try:
        for k, v in (info.get("unifiedWindows") or {}).items():
            if v.get("utilization") is not None and v.get("resetsAt"):
                w[k] = [round(float(v["utilization"]), 4), _at(v["resetsAt"])]
        kind, resets = info.get("rateLimitType"), info.get("resetsAt")
        if kind and resets and (kind not in w or info.get("status") == "rejected"):
            used = 1.0 if info.get("status") == "rejected" else info.get("utilization")
            if used is not None:
                w[kind] = [max(float(used), w.get(kind, [0])[0]), _at(resets)]
        extra = _at(resets) if info.get("isUsingOverage") and resets else ""
    except (TypeError, ValueError, AttributeError, OverflowError, OSError):
        return None
    return {"t": t, "w": w, "extra": extra} if w else None  # extra: when the window that ran out resets


def _read_new(path, seen, fallback):
    """The reports written to one log since the last look. `seen` is [bytes read, time of the last dated row]."""
    off, last = seen
    size = path.stat().st_size
    if size < off:
        off = 0
    if size == off:
        return [], [off, last]
    rows = []
    with open(path, "rb") as fh:
        fh.seek(off)
        for line in fh:
            if not line.endswith(b"\n"):
                break  # still being written
            off += len(line)
            if b'"timestamp"' not in line and b'"rate_limit_event"' not in line:
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if not isinstance(d, dict):
                continue
            if d.get("type") == "rate_limit_event":
                r = _row(d.get("rate_limit_info"), last or fallback)
                if r:
                    rows.append(r)
            elif isinstance(d.get("timestamp"), str) and parse_time(d["timestamp"]):
                last = iso(parse_time(d["timestamp"]).replace(microsecond=0))
    return rows, [off, last]


def _adds(high, r):
    """Whether a row says something new. A window's share only grows until it resets, so eight agents repeating one another,
    or a late report, add nothing."""
    new = False
    for k, (used, resets) in r["w"].items():
        if used > high.get((k, resets), -1):
            high[(k, resets)] = used
            new = True
    if r.get("extra") and ("extra", r["extra"]) not in high:
        high[("extra", r["extra"])] = 1
        new = True
    return new


def collect(lab):
    """Add what the agents' logs report since the last look to state/usage.jsonl."""
    logs = lab.state / "agents"
    if not logs.is_dir():
        return 0
    seen_path = lab.state / "agents" / ".usage_seen.json"
    with file_lock(seen_path):  # not the history's own lock: appending to it takes that one
        seen = read_json(seen_path, {}) or {}
        started = {str(a.get("log", "")).rsplit("/", 1)[-1]: a.get("started", "")
                   for a in (read_json(lab.state / "agents.json", {}) or {}).get("agents", [])}
        found, marks = [], {}
        for p in logs.glob("*.jsonl"):
            try:
                rows, marks[p.name] = _read_new(p, seen.get(p.name, [0, ""]), started.get(p.name) or iso())
            except OSError:
                continue
            found += rows
        high = {}
        for r in read_jsonl(history_path(lab)):
            _adds(high, r)
        n = 0
        for r in sorted(found, key=lambda r: r["t"]):
            if _adds(high, r):
                append_jsonl(history_path(lab), r)
                n += 1
        if marks != seen:
            write_json(seen_path, marks)
    return n


def current(lab, rows=None):
    """The windows still open: {window: {used, resets}}, and whether the account is on extra usage now."""
    t = iso()
    windows, extra, seen = {}, "", ""
    for r in (read_jsonl(history_path(lab)) if rows is None else rows):
        for k, (used, resets) in r["w"].items():
            if resets > t and (k not in windows or (resets, used) > (windows[k]["resets"], windows[k]["used"])):
                windows[k] = {"used": used, "resets": resets}
                seen = r["t"]
        if r.get("extra", "") > t:
            extra = r["extra"]
    return {"windows": windows, "extra": extra, "seen": seen}


def check(lab, cfg, cur=None):
    """{"hold": start no agents, "halt": stop the live ones, "why", "resumes"}, from the limits reported last."""
    out = {"hold": False, "halt": False, "why": "", "resumes": ""}
    if cfg.get("allow_extra_usage"):
        return out
    cur = cur or current(lab)
    pause, stop = float(cfg.get("usage_pause_at") or 0), float(cfg.get("usage_stop_at") or 0)
    weekly = cfg.get("weekly_pause_at")
    weekly = pause if weekly is None else float(weekly or 0)
    why = []
    for k, w in cur["windows"].items():
        pct = round(w["used"] * 100, 1)
        at = weekly if k == "seven_day" else pause
        if (at and pct >= at) or (stop and pct >= stop):
            out["hold"], out["halt"] = True, out["halt"] or bool(stop and pct >= stop)
            out["resumes"] = max(out["resumes"], w["resets"])
            why.append(f"{pct:g}% of the {name_of(k)} limit is used")
    if cur["extra"]:
        out["hold"] = out["halt"] = True
        out["resumes"] = max(out["resumes"], cur["extra"])
        why.append("the account is on extra usage, which can be billed")
    out["why"] = "; ".join(why)
    return out


# ---------------------------------------------------------------- who used each session

# Claude reports one percentage for the whole account. To split it, each message in this machine's Claude Code transcripts
# is weighted by its list price, which tracks the reported percentage closely. Only token counts, times and session ids are
# read, and only totals are kept. Dollars per million tokens: input, output, cache read, cache write (5 minutes, 1 hour).
PRICE = (4.0, 20.0, 0.2, 5.0, 8.0)
MODEL_SHARE = {"haiku": 0.25, "sonnet": 0.75}  # rough, against the model above; anything else counts in full


def sessions_path(lab):
    return lab.state / "usage_sessions.json"


def transcripts_dir():
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")) / "projects"


def _price(model, u):
    write = int(u.get("cache_creation_input_tokens") or 0)
    hour = min(write, int((u.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0))
    n = (int(u.get("input_tokens") or 0), int(u.get("output_tokens") or 0), int(u.get("cache_read_input_tokens") or 0), write - hour, hour)
    share = next((v for k, v in MODEL_SHARE.items() if k in str(model or "")), 1.0)
    return share * sum(a * b for a, b in zip(n, PRICE)) / 1e6


def _messages(since):
    """Every Claude message on this machine since then: {message id: (time, session id, list price)}."""
    out, t0 = {}, parse_time(since).timestamp()
    for p in transcripts_dir().glob("**/*.jsonl"):
        try:
            if p.stat().st_mtime < t0:
                continue
            with open(p, errors="replace") as fh:
                for line in fh:
                    if '"usage"' not in line:
                        continue
                    try:
                        d = json.loads(line)
                        m = d.get("message") if d.get("type") == "assistant" else None
                        t = str(d.get("timestamp") or "")[:19] + "Z"
                        if m and isinstance(m.get("usage"), dict) and t >= since:
                            out[m.get("id") or f"{p.name}:{len(out)}"] = (t, d.get("sessionId") or p.stem, _price(m.get("model"), m["usage"]))
                    except (ValueError, TypeError, AttributeError):
                        continue
        except OSError:
            continue
    return out


def _owners(lab):
    """{session id: who it worked for}: "<home>:E007", or "<home>:lab" for the director, link judges and the like."""
    from .spend import ledger_path
    rows = [dict(r, session_id=r.get("session")) for r in read_jsonl(ledger_path(lab)) if r.get("kind") == "agent"]
    rows += (read_json(lab.state / "agents.json", {}) or {}).get("agents", [])
    out = {}
    for r in rows:
        t = str(r.get("target") or "")
        out[r.get("session_id")] = f"{r.get('home', '')}:{t if re.fullmatch(r'E[0-9]{3,}', t) else 'lab'}"
    return out


def tally(lab):
    """Split each 5-hour session among the lab's experiments and everything else this account did here. A session that ended
    hours ago is left as it was, so it outlives the transcripts it came from."""
    saved = read_json(sessions_path(lab), {}) or {}
    wins = {}
    for r in read_jsonl(history_path(lab)):
        if "five_hour" not in r["w"]:
            continue
        used, resets = r["w"]["five_hour"]
        w = wins.setdefault(resets, {"resets": resets, "start": iso(parse_time(resets) - dt.timedelta(hours=5)), "peak": 0.0,
                                     "until": r["t"], "week": 0.0, "extra_from": ""})
        if used > w["peak"]:
            w["peak"], w["until"] = used, r["t"]
        w["week"] = max(w["week"], r["w"].get("seven_day", [0])[0])
        if r.get("extra") and not w["extra_from"]:
            w["extra_from"] = r["t"]
    settled = iso(now() - dt.timedelta(hours=6))
    todo = [w for k, w in wins.items() if k not in saved or k > settled]
    if not todo:
        return saved
    owners = _owners(lab)
    msgs = sorted(_messages(min(w["start"] for w in todo)).values())
    for w in todo:
        before, after = {}, {}
        for t, sid, usd in msgs:
            if w["start"] <= t < w["resets"]:
                side = before if t <= w["until"] else after
                who = owners.get(sid, "outside")
                side[who] = side.get(who, 0.0) + usd
        w["before"], w["after"] = before, after
    # percent per dollar, over every session with enough in it to tell
    pts = [(w["peak"] * 100, sum(w["before"].values())) for w in todo] + [(v["peak"], v["usd_at_peak"]) for k, v in saved.items() if k not in {w["resets"] for w in todo}]
    pts = [(a, b) for a, b in pts if b >= 3]
    rate = sum(a for a, _ in pts) / sum(b for _, b in pts) if pts else 0.0
    for w in todo:
        base, after = sum(w["before"].values()), w["after"]
        k = w["peak"] * 100 / base if base else 0.0
        parts = {who: usd * k for who, usd in w["before"].items()}
        if not base and w["peak"]:
            parts = {"outside": w["peak"] * 100}
        extra = {}
        if w["extra_from"]:  # past the limit: still measured in percent of one session, on top of the 100
            extra = {who: usd * (rate or k) for who, usd in after.items()}
        else:  # what came after the last report, which no agent was there to see
            add = {who: usd * (rate or k) for who, usd in after.items()}
            room, total = max(0.0, 100 - w["peak"] * 100), sum(add.values())
            for who, v in add.items():
                parts[who] = parts.get(who, 0.0) + v * (min(1.0, room / total) if total else 0)
        usd = {who: w["before"].get(who, 0) + after.get(who, 0) for who in set(w["before"]) | set(after)}
        tidy = lambda d, n: {a: round(b, n) for a, b in sorted(d.items()) if round(b, n)}
        saved[w["resets"]] = {"resets": w["resets"], "start": w["start"], "peak": round(w["peak"] * 100, 1), "week": round(w["week"] * 100, 1),
                              "until": w["until"], "extra_from": w["extra_from"], "parts": tidy(parts, 2), "extra": tidy(extra, 2),
                              "usd": tidy(usd, 2), "usd_at_peak": round(base, 2)}
    write_json(sessions_path(lab), saved)
    return saved


def report(lab, cfg, days=30):
    """What the Usage page and `lab usage` show: the limits now, and who used each 5-hour session."""
    if lab.supervised:
        return {"host": "supervised", "now": {"windows": {}, "extra": "", "seen": ""}, "sessions": [],
                "pause_at": None, "stop_at": None, "allow_extra": False}
    since = iso(now() - dt.timedelta(days=days))
    saved = read_json(sessions_path(lab), {}) or {}
    weekly = cfg.get("weekly_pause_at")
    return {"host": lab.host, "now": current(lab), "sessions": [saved[k] for k in sorted(saved, reverse=True) if k >= since],
            "pause_at": float(cfg.get("usage_pause_at") or 0), "stop_at": float(cfg.get("usage_stop_at") or 0),
            "weekly_pause_at": float(cfg.get("usage_pause_at") or 0) if weekly is None else float(weekly or 0),
            "allow_extra": bool(cfg.get("allow_extra_usage")), "codex": codex_report(lab)}


def codex_report(lab):
    """What Codex agents used, from the ledger: Codex reports tokens, not a share of a plan, so the lab caps it by
    agents.max_live_by_host and notices a usage limit when a session ends on one."""
    from .spend import ledger_path
    day, week = iso(now() - dt.timedelta(days=1)), iso(now() - dt.timedelta(days=7))
    out = {"tokens_day": 0, "tokens_week": 0, "sessions_week": 0}
    for r in read_jsonl(ledger_path(lab)):
        if r.get("kind") == "agent" and r.get("host") == "codex" and r.get("t", "") >= week:
            out["tokens_week"] += int(r.get("tokens") or 0)
            out["sessions_week"] += 1
            if r["t"] >= day:
                out["tokens_day"] += int(r.get("tokens") or 0)
    return out
