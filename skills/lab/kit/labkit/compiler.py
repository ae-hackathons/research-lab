"""Compile a home's records into the state the interface reads (state/<home>/compiled.json), with the brief.

Compiling is a full rebuild from the records: deterministic, and safe to run at any time. Nothing here is typed;
every status, count and health is computed.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from . import VERSION
from .detectors import detect
from .evidence import narrative_status
from .model import (all_cards, all_narratives, all_reviews, connections, decisions, directives, active_directives,
                    hunches, lease_get, load_facts, load_knowledge, load_template, mailbox, moves, parse_log, review_waiting_on,
                    template_names)
from .pages import exp_page, exp_questions, narr_answer, narr_questions, current_step
from .util import file_lock, hours_since, iso, now, parse_time, read_json, read_jsonl, write_json

MILESTONE_KINDS = {"Narrative", "Registered", "Done", "Dropped", "Pivot", "Decision", "Directive", "Claim", "Move",
                   "Paper", "Objective"}
CAPS = {"brief": 5, "inbox": 10, "running": 8, "decisions": 8, "board": 10, "timeline": 400, "archive": 200}


# ---------------------------------------------------------------- context

def build_ctx(home):
    cards = all_cards(home)
    narrs = all_narratives(home)
    reviews = all_reviews(home)
    status = {n["id"]: narrative_status(home, n, cards, reviews) for n in narrs}
    claim_status = {}
    for n in narrs:
        for cid, s in status[n["id"]]["status"].items():
            claim_status[f"{n['id']}.{cid}"] = s["status"]
    templates = {}
    for c in cards:
        t = c.get("template") or "ab"
        if t not in templates:
            try:
                templates[t] = load_template(home, t)
            except Exception:
                templates[t] = {}
    jobs = [j for j in (read_json(home.lab.state / "jobs.json", {}) or {}).get("jobs", []) if j.get("home") == home.id]
    agents = [a for a in (read_json(home.lab.state / "agents.json", {}) or {}).get("agents", []) if a.get("home") == home.id]
    leases = []
    if home.leases_dir.exists():
        for p in sorted(home.leases_dir.glob("*.json")):
            l = lease_get(home, p.stem)
            if l:
                leases.append(l)
    from .spend import summarize
    all_agents = (read_json(home.lab.state / "agents.json", {}) or {}).get("agents", [])
    all_jobs = (read_json(home.lab.state / "jobs.json", {}) or {}).get("jobs", [])
    spend = summarize(home.lab, home.id, days=14, agents=all_agents, jobs=all_jobs)
    spent = {k: v["gpu_hours"] for k, v in spend["by_narrative"].items()}
    week = spend["week"]["gpu_hours"]
    ctx = {"home": home, "cards": cards, "narratives": narrs, "reviews": reviews, "status": status,
           "claim_status": claim_status, "templates": templates, "facts": {c["id"]: load_facts(c["_dir"]) for c in cards},
           "knowledge": load_knowledge(home), "hunches": hunches(home), "decisions": decisions(home),
           "directives": directives(home), "connections": connections(home), "moves": moves(home), "jobs": jobs,
           "agents": agents, "leases": leases, "spent": spent, "gpu_hours_week": week, "spend": spend}
    ctx["claim_history"] = update_claim_history(home, ctx)
    ctx["health"] = {n["id"]: health(home, n, ctx) for n in narrs}
    from .decider import judgements
    from .progress import meter
    from .spend import ledger_path
    ctx["events"] = [e for e in home.lab.events() if e.get("home") == home.id]
    ctx["effort"] = meter(home, cards, agents, read_jsonl(ledger_path(home.lab)), ctx["events"], judgements(home), ctx["moves"])
    return ctx


def update_claim_history(home, ctx):
    """state/<home>/claims.json: every claim's status over time, so health and the brief see what moved and when."""
    path = home.state_dir / "claims.json"
    with file_lock(path):
        hist = read_json(path, {}) or {}
        t = iso()
        for ref, st in ctx["claim_status"].items():
            rows = hist.setdefault(ref, [])
            if not rows or rows[-1]["status"] != st:
                rows.append({"t": t, "status": st})
        write_json(path, hist)
    return hist


def health(home, n, ctx):
    if n.get("state") != "active":
        return None
    window = float(home.settings.get("stall_window_hours") or 168)
    times = []
    for c in n["claims"]:
        rows = ctx["claim_history"].get(f"{n['id']}.{c['id']}", [])
        if len(rows) > 1:
            times.append(rows[-1]["t"])
    for h in n.get("history", [])[1:]:
        times.append(h["time"])
    activated = next((s["time"] for s in reversed(n.get("state_history", [])) if s["state"] == "active"), n.get("created"))
    times.append(activated)
    last = max(times) if times else n.get("created")
    since = hours_since(last) or 0
    moved = since <= window
    mine = {c["id"] for c in ctx["cards"] if c.get("narrative") == n["id"]}
    blockers = [d["id"] for d in ctx["decisions"] if d.get("state") == "open" and
                (n["id"] in d.get("blocks", []) or set(d.get("blocks", [])) & mine)]
    if moved:
        h = "progressing"
    elif blockers:
        h = "blocked"
    else:
        h = "stalled"
    return {"health": h, "last_change": last, "days": int(since // 24), "hours": round(since, 1), "blockers": blockers,
            "moved_recently": moved}


# ---------------------------------------------------------------- compile

def compile_home(home, write=True):
    ctx = build_ctx(home)
    signals = detect(home, ctx)
    cards, narrs, st = ctx["cards"], ctx["narratives"], ctx["status"]
    by_narr = {}
    for c in cards:
        by_narr.setdefault(c.get("narrative") or ("pool" if c.get("pool") else "orphan"), []).append(c)
    open_h = [h for h in ctx["hunches"] if h.get("state") == "inbox"]
    open_h.sort(key=lambda h: -((h.get("score") or {}).get("value") or 0))

    narr_of = {c["id"]: c.get("narrative") or "" for c in cards}
    narratives = []
    for n in narrs:
        s = st[n["id"]]
        hctx = dict(s, hunches=[h for h in open_h if h.get("narrative") == n["id"]])
        page = []
        for q in narr_questions(home):
            a = narr_answer(home, n, q, hctx)
            page.append({"id": q["id"], "ask": q["ask"], **a})
        exps = by_narr.get(n["id"], [])
        groups = {}
        for c in n["claims"]:
            ref = f"{n['id']}.{c['id']}"
            groups[c["id"]] = [{"id": e["id"], "state": e.get("state"), "verdict": e.get("verdict", "")} for e in exps
                               if ref in e.get("serves", []) or any(h.get("claim") == ref for h in e.get("hypotheses", []))]
        running = [c["id"] for c in exps if c.get("state") == "running"]
        budget = n.get("budget") or {}
        spent = ctx["spent"].get(n["id"], 0.0)
        nsp = ctx["spend"]["by_narrative"].get(n["id"]) or {}
        conns = []
        for x in ctx["connections"]:
            if x.get("state") == "rejected":
                continue
            ends = [e for e in [x.get("a"), x.get("b")] + list(x.get("also") or []) if e]
            mine = [e for e in ends if _narr_of(e, narr_of) == n["id"]]
            if mine:
                conns.append(dict(x, other=next((e for e in ends if e not in mine), mine[0])))
        narratives.append({
            "id": n["id"], "title": n["title"], "state": n["state"], "stage": s["stage"], "thesis": n["thesis"],
            "one_line": n.get("one_line", ""), "kill": n.get("kill", ""), "scope": n.get("scope", ""), "why": n.get("why", ""),
            "pinned": n.get("pinned", False), "created": n.get("created"), "parent": n.get("parent", ""),
            "merged_into": n.get("merged_into", ""), "objective_version": n.get("objective_version"),
            "claims": [dict(c, ref=f"{n['id']}.{c['id']}", status=s["status"][c["id"]]["status"],
                            evidence=s["status"][c["id"]].get("evidence", []), targeting=s["status"][c["id"]].get("targeting", []),
                            history=ctx["claim_history"].get(f"{n['id']}.{c['id']}", [])[-6:]) for c in n["claims"]],
            "marks": [s["status"][c["id"]]["status"] for c in n["claims"] if c["role"] == "core" and not c.get("cut")],
            "core_total": s["core_total"], "core_supported": s["core_supported"], "blockers": s["blockers"],
            "health": ctx["health"].get(n["id"]), "paper": s["paper"], "page": page, "by_claim": groups,
            "experiments": [{"id": c["id"], "title": c.get("title", ""), "state": c.get("state"), "verdict": c.get("verdict", "")}
                            for c in exps],
            "running": running, "budget": budget, "spent_gpu_hours": round(spent, 2),
            "spent_tokens": int(nsp.get("tokens") or 0), "spent_usd": nsp.get("usd") or 0.0,
            "spent_agent_hours": nsp.get("agent_hours") or 0.0,
            "burn": _burn(budget, spent, nsp),
            "connections": conns, "history": n.get("history", []), "state_history": n.get("state_history", []),
            "dir": (home.narr_dir(n["id"]).name if home.narr_dir(n["id"], must=False) else ""),
            "paper_check": read_json(home.narr_dir(n["id"]) / "paper" / "build" / "check.json", None)
            if home.narr_dir(n["id"], must=False) else None})

    experiments = []
    for c in cards:
        experiments.append(_exp_row(c, ctx))
    running = [e for e in experiments if e["state"] == "running"]
    waiting = [e for e in experiments if e["state"] == "registered"]
    pool = [e for e in experiments if e["pool"] and e["state"] not in ("done", "dropped")]
    archive = [e for e in experiments if e["state"] in ("done", "dropped")]
    archive.sort(key=lambda e: e.get("done_at") or "", reverse=True)

    decs = ctx["decisions"]
    open_d = sorted([d for d in decs if d.get("state") == "open"], key=lambda d: (d.get("due") or "9999", d["id"]))
    today = iso()[:10]
    attention = {"today": len([d for d in decs if d.get("time", "")[:10] == today]),
                 "cap": int(home.settings["decisions"]["daily_cap"]),
                 "over_cap": len([d for d in decs if d.get("over_cap") and d.get("state") == "open"])}

    sig_counts = {"bad": 0, "warn": 0, "info": 0}
    for s in signals:
        if s["state"] == "open":
            sig_counts[s["severity"]] = sig_counts.get(s["severity"], 0) + 1

    events = home.lab.events()
    mine = [e for e in events if e.get("home") == home.id]
    milestones = timeline(home, mine, cards)

    obj = home.json.get("objective") or {}
    state = {
        "version": VERSION, "compiled": iso(), "home": {
            "id": home.id, "title": home.title, "preset": home.settings["preset"], "objective": obj,
            "objective_version": home.objective_version, "bar": home.json.get("bar", ""),
            "labels": home.settings.get("labels") or {}, "questions": [{"id": q["id"], "ask": q["ask"], "required_at": q.get("required_at")}
                                                                      for q in exp_questions(home)],
            "narrative_questions": [{"id": q["id"], "ask": q["ask"]} for q in narr_questions(home)],
            "directives": [{k: r.get(k) for k in ("id", "text", "source", "expires", "constraints", "time")} for r in active_directives(home)],
            "policy": home.settings["policy"], "limits": home.settings["limits"], "templates": home.settings.get("templates"),
            "out_of_scope": home.json.get("out_of_scope", []),
        },
        "narratives": narratives,
        "board": [n["id"] for n in sorted(narratives, key=lambda n: (not n["pinned"], n["id"])) if n["state"] in ("active", "paused")],
        "seeds": [n["id"] for n in narratives if n["state"] == "seed"],
        "closed_narratives": [n["id"] for n in narratives if n["state"] in ("complete", "dropped", "merged")],
        "experiments": experiments,
        "running": [e["id"] for e in running],
        "registered": [e["id"] for e in waiting],
        "pool": [e["id"] for e in pool],
        "archive": [e["id"] for e in archive][:CAPS["archive"]],
        "inbox": [_hunch_row(h) for h in open_h],
        "hunch_counts": _count(ctx["hunches"], "state"),
        "decisions": [_decision_row(d) for d in open_d],
        "decisions_recent": [_decision_row(d) for d in sorted([d for d in decs if d.get("state") != "open"],
                                                                key=lambda d: (d.get("answer") or {}).get("time", ""), reverse=True)[:10]],
        "attention": attention,
        "mail": mailbox(home, "researcher")[-40:],
        "mail_from_researcher": [m["time"] for m in mailbox(home, f"director-{home.id}") if str(m.get("from", "")).startswith("researcher")][-20:],
        "signals": signals, "signal_counts": sig_counts,
        "knowledge": sorted(ctx["knowledge"], key=lambda k: k.get("since", ""), reverse=True),
        "connections": ctx["connections"],
        "timeline": milestones,
        "operations": operations(home, ctx, signals),
        "trust": trust(home, ctx),
        "range": {"first": mine[0]["t"] if mine else "", "last": mine[-1]["t"] if mine else "", "events": len(mine)},
    }
    from .decider import summary
    state["decider"] = summary(home, state, decs, events)
    state["brief"] = brief(home, state, mine)
    if write:
        write_json(home.state_dir / "compiled.json", state)
        for c in cards:
            write_json(home.state_dir / "exp" / f"{c['id']}.json", exp_detail(home, c, ctx, signals))
        write_json(home.state_dir / "signals.json", signals)
        write_json(home.state_dir / "search.json", search_index(home, state, ctx))
    return state


def _narr_of(ref, narr_of):
    """The narrative a connection's end belongs to: N02.C1 -> N02, E031.H2 or E031:fact -> E031's narrative."""
    r = str(ref or "").upper()
    if r.startswith("N") and r[1:3].isdigit():
        return r.split(".")[0]
    e = r.split(".")[0].split(":")[0]
    return narr_of.get(e, "")


def _burn(budget, gpu, nsp):
    """The largest share of a narrative's budget spent, over the kinds it budgets."""
    shares = []
    if budget.get("gpu_hours"):
        shares.append(gpu / float(budget["gpu_hours"]))
    if budget.get("tokens"):
        shares.append(float(nsp.get("tokens") or 0) / float(budget["tokens"]))
    if budget.get("agent_hours"):
        shares.append(float(nsp.get("agent_hours") or 0) / float(budget["agent_hours"]))
    return round(max(shares), 2) if shares else None


def _count(rows, key):
    out = {}
    for r in rows:
        out[r.get(key, "")] = out.get(r.get(key, ""), 0) + 1
    return out


def _review_row(eid, reviews):
    """An experiment's latest review: which round it is in, and whose turn."""
    mine = [r for r in reviews if r.get("target") == eid]
    if not mine:
        return None
    r = next((x for x in reversed(mine) if x.get("state") == "open"), mine[-1])
    return {"id": r["id"], "state": r["state"], "verdict": r.get("verdict", ""), "round": r.get("round", 1),
            "waiting": review_waiting_on(r), "points": len(r.get("points") or [])}


def _run_ask(home, c):
    """What a running experiment needs the researcher to run: the RUN-step<n>.md its runner wrote for the current step."""
    if c.get("state") != "running" or not c.get("_dir"):
        return None
    step = current_step(c)
    p = Path(c["_dir"]) / f"RUN-step{step}.md"
    if step is None or not p.is_file():
        return None
    at = dt.datetime.fromtimestamp(p.stat().st_mtime, dt.timezone.utc).replace(microsecond=0)
    intro = next((ln.strip() for ln in p.read_text(errors="replace").splitlines() if ln.strip() and not ln.startswith("#")), "")
    return {"step": step, "time": iso(at), "file": str(p.relative_to(home.dir)), "path": str(p), "intro": _trim(intro, 45)}


def _doing(c, review, blocking, ask=None):
    """What an unfinished experiment is doing, in a few words."""
    st, steps = c.get("state"), len(c.get("ladder", []))
    if st in ("done", "dropped"):
        return ""
    if st == "running":
        step = current_step(c)
        out = f"running step {step} of {max(steps - 1, 0)}" if step is not None else "running"
        if ask:
            out = f"step {step} of {max(steps - 1, 0)} waits for you to run it"
    elif st == "registered":
        out = "registered, not started"
    elif st == "paused":
        out = "paused"
    elif review and review["state"] == "open":
        turn = {"critic": "the critic's turn", "author": "the runner's turn"}.get(review["waiting"], "")
        out = f"in design review, round {review['round']}" + (f", {turn}" if turn else "")
    elif review and review["verdict"] == "pass":
        out = "design review passed, about to register"
    elif review and review["verdict"]:
        out = f"design review closed: {review['verdict']}"
    else:
        out = "being designed"
    return out + (f"; waits on {', '.join(blocking)}" if blocking else "")


def _exp_row(c, ctx):
    hyps = c.get("hypotheses", [])
    review = _review_row(c["id"], ctx["reviews"])
    ask = _run_ask(ctx["home"], c)
    blocking = [d["id"] for d in ctx["decisions"] if d.get("state") == "open" and c["id"] in (d.get("blocks") or [])]
    claims = sorted({h.get("claim") for h in hyps if h.get("claim")} | set(c.get("serves", [])))
    return {"id": c["id"], "title": c.get("title", ""), "state": c.get("state"), "verdict": c.get("verdict", ""),
            "template": c.get("template"), "narrative": c.get("narrative", ""), "pool": bool(c.get("pool")),
            "explore_deadline": c.get("explore_deadline", ""), "claims": claims, "one_line": (c.get("plain") or {}).get("one_line", ""),
            "latest": c.get("latest", ""), "status": c.get("status", ""), "review": review, "waits_on": blocking,
            "doing": _doing(c, review, blocking, ask), "run_ask": ask, "step": current_step(c), "steps": len(c.get("ladder", [])),
            "step_marks": "".join((s.get("outcome") or "pending")[:2] for s in c.get("ladder", [])), "n_facts": len(ctx["facts"].get(c["id"]) or {}),
            "hyps": len(hyps), "hyp_statuses": [h.get("status") for h in hyps], "created": c.get("created"),
            "registered": c.get("registered", ""), "done_at": c.get("done_at", ""),
            "gpu_hours": round((ctx["spend"]["by_exp"].get(c["id"]) or {}).get("gpu_hours", 0.0), 2),
            "tokens": int((ctx["spend"]["by_exp"].get(c["id"]) or {}).get("tokens", 0)),
            "lease": next((l["agent"] for l in ctx["leases"] if l["target"] == c["id"] and not l.get("expired")), ""),
            "lease_session": next((l.get("session", "") for l in ctx["leases"] if l["target"] == c["id"] and not l.get("expired")), ""),
            "effort": ctx.get("effort", {}).get(c["id"]), "dead_end": (ctx.get("effort", {}).get(c["id"]) or {}).get("level", 0),
            "jobs": [j.get("id") for j in ctx["jobs"] if j.get("exp") == c["id"] and j.get("state") in ("RUNNING", "PENDING", "HELD")]}


def _hunch_row(h):
    return {k: h.get(k) for k in ("id", "text", "source", "parents", "narrative", "claims", "template", "est_cost",
                                  "state", "score", "novelty", "time", "by")}


def _decision_row(d):
    return {k: d.get(k) for k in ("id", "title", "why", "options", "recommend", "default", "due", "action", "blocks",
                                  "level", "state", "over_cap", "answer", "time", "by", "error", "failed_option", "kept", "overruled")}


def exp_detail(home, c, ctx, signals):
    try:
        template = load_template(home, c.get("template") or "ab")
    except Exception:
        template = {}
    page = exp_page(home, c, template, ctx["facts"].get(c["id"]))
    log = parse_log(c["_dir"])
    pre = read_json(__import__("pathlib").Path(c["_dir"]) / "PREREG.json", None)
    card = {k: v for k, v in c.items() if not k.startswith("_")}
    return {"card": card, "page": page, "log": log[-300:], "log_total": len(log), "facts": ctx["facts"].get(c["id"], {}),
            "prereg": pre, "template": {k: template.get(k) for k in ("name", "title", "summary", "validity", "design_fields")},
            "signals": [s for s in signals if s["target"] == c["id"]],
            "reviews": [r for r in ctx["reviews"] if r.get("target") == c["id"]][-20:],
            "jobs": [j for j in ctx["jobs"] if j.get("exp") == c["id"]],
            "lease": next((l for l in ctx["leases"] if l["target"] == c["id"]), None)}


# ---------------------------------------------------------------- timeline

def lane_of(target, cards_by_id):
    t = str(target or "")
    if t.startswith("N") and t[1:3].isdigit():
        return t.split(".")[0]
    if t.startswith("E") and t in cards_by_id:
        c = cards_by_id[t]
        return c.get("narrative") or ("pool" if c.get("pool") else "other")
    return "home"


def timeline(home, events, cards):
    by_id = {c["id"]: c for c in cards}
    out = []
    for e in events:
        if e.get("kind") in MILESTONE_KINDS or (e.get("kind") == "Result" and e.get("report")):
            out.append({"t": e["t"], "kind": e["kind"], "target": e.get("target", ""), "text": e.get("text", "")[:200],
                        "by": e.get("by", ""), "lane": lane_of(e.get("target"), by_id)})
    return out[-CAPS["timeline"]:]


# ---------------------------------------------------------------- operations and trust

def operations(home, ctx, signals):
    det = {}
    reg = read_json(home.state_dir / "signals_registry.json", {}) or {}
    for key in (reg.get("keys") or {}):
        name = key.split("|")[0]
        det.setdefault(name, {"firings": 0, "open": 0, "acted": 0, "dismissed": 0})["firings"] += 1
    for s in signals:
        d = det.setdefault(s["detector"], {"firings": 0, "open": 0, "acted": 0, "dismissed": 0})
        if s["state"] in d:
            d[s["state"]] += 1
    budget = home.settings.get("budget") or {}
    from .spend import agent_cap_reasons, home_caps, lab_caps, summarize
    sp = ctx["spend"]
    try:
        over = agent_cap_reasons(home.lab, home, lab_sum=summarize(home.lab, days=1), home_sum=sp)
    except Exception:
        over = []
    live = [a for a in ctx["agents"] if a.get("state") in ("running", "idle")]
    ended = sorted([a for a in ctx["agents"] if a.get("state") not in ("running", "idle")], key=lambda a: a.get("ended", ""),
                   reverse=True)[:20]
    return {"agents": [_agent_row(a) for a in live + ended], "leases": ctx["leases"], "jobs": ctx["jobs"][::-1][:50],
            "spend": {"today": sp["today"], "week": sp["week"], "total": sp["total"], "days": sp["days"][-7:],
                      "by_narrative": sp["by_narrative"], "by_role": sp["by_role"], "by_agent": sp["by_agent"][:10],
                      "caps": dict(lab_caps(home.lab), **{"home_" + k: v for k, v in home_caps(home).items()}), "over": over},
            "heartbeat": heartbeat_status(home.lab), "usage": _usage(home.lab),
            "gpus_running": sum(int(j.get("gpus") or 0) for j in ctx["jobs"] if j.get("state") == "RUNNING"),
            "gpu_cap": budget.get("max_gpus_at_once"), "gpu_hours_week": round(ctx["gpu_hours_week"], 1),
            "gpu_hours_week_budget": budget.get("gpu_hours_per_week"), "detectors": det,
            "budgets": {n["id"]: {"spent": round(ctx["spent"].get(n["id"], 0.0), 1), "budget": (n.get("budget") or {}).get("gpu_hours")}
                        for n in ctx["narratives"] if n.get("state") in ("active", "paused")}}


def _agent_row(a):
    r = {k: a.get(k) for k in ("name", "role", "home", "target", "state", "started", "ended", "last_active", "pid",
                               "session_id", "last_record_write", "last_result_seen", "host_note", "silent_stop", "work_host")}
    r["host"] = a.get("host") or "claude"
    u = a.get("usage") or {}
    r["tokens"], r["usd"] = int(u.get("tokens") or 0), u.get("usd")
    return r


def _usage(lab):
    from . import gpus
    from .heartbeat import settings
    from .limits import report
    out = None
    try:
        out = report(lab, settings(lab))
        out["gpus"] = gpus.report(lab)
    except Exception:  # a history that can't be read must not take the page down
        pass
    return out


def heartbeat_status(lab):
    """The heartbeat as the page shows it: running or not, its last beat and what that beat did."""
    st = read_json(lab.state / "run.json", {}) or {}
    if not st:
        return {"state": "never run"}
    alive = False
    if st.get("pid") and st.get("state") == "running":
        try:
            import os
            os.kill(int(st["pid"]), 0)
            alive = True
        except (OSError, ValueError):
            alive = False
    last = st.get("last") or {}
    return {"state": "running" if alive else "stopped", "every": st.get("every"), "last_beat": st.get("last_beat", ""),
            "next_beat": st.get("next_beat", "") if alive else "", "beats": st.get("beats", 0),
            "spawned": last.get("spawned", [])[:8], "skipped": last.get("skipped", [])[:40], "paused": last.get("paused", []),
            "outage": last.get("outage", ""), "limit": last.get("limit"), "errors": last.get("errors", [])[:5]}


def trust(home, ctx):
    decs = ctx["decisions"]
    answered = [d for d in decs if d.get("state") == "answered"]
    defaulted = [d for d in decs if d.get("state") == "defaulted"]
    decided = [d for d in decs if d.get("state") == "decided" or (d.get("overruled") or {}).get("how") == "decided"]
    over = [(d.get("overruled") or {}).get("how") for d in decs]
    from .decider import judgements
    js = judgements(home)
    dropped = {c["id"] for c in ctx["cards"] if c.get("state") == "dropped"}
    revived = [h for h in ctx["hunches"] if h.get("state") == "adopted" and set(h.get("parents") or []) & dropped]
    blocks = [r for r in ctx["reviews"] if r.get("state") == "closed" and r.get("verdict") == "fail"]
    return {"decisions_answered": len(answered), "decisions_defaulted": len(defaulted),
            "defaults_reversed": over.count("defaulted"), "decisions_decided": len(decided), "decided_overruled": over.count("decided"),
            "judgements": len(js), "judgements_overruled": len([j for j in js if j.get("overruled")]),
            "drops_revived": len(revived), "critic_blocks": len(blocks)}


# ---------------------------------------------------------------- the brief

def seen_path(home):
    return home.state_dir / "seen.json"


def get_seen(home, who="researcher"):
    return (read_json(seen_path(home), {}) or {}).get(who, "")


def mark_seen(home, who="researcher", at=None):
    with file_lock(seen_path(home)):
        s = read_json(seen_path(home), {}) or {}
        s[who] = at or iso()
        write_json(seen_path(home), s)


def _trim(text, n=25):
    w = str(text).split()
    return " ".join(w[:n]) + ("…" if len(w) > n else "")


def _hhmm(t):
    p = parse_time(t)
    return p.astimezone().strftime("%a %H:%M") if p else ""  # the brief is read by a person, on their own clock


def brief(home, state, events, since=None):
    since = since or get_seen(home)
    t0 = parse_time(since) if since else None
    new = [e for e in events if not t0 or (parse_time(e["t"]) or t0) > t0]
    items = []  # (rank, text, link)
    for d in state["decisions"][:3]:
        rec = next((o for o in d["options"] if o["key"] == d.get("recommend")), None)
        due = f"due {_hhmm(d['due'])}" if d.get("due") else "no deadline"
        items.append((0, f"Decision {due}: {d['title']} Recommended: {rec['label'] if rec else d.get('recommend')}.", d["id"]))
    calls = (state.get("decider") or {}).get("calls") or []
    if calls:
        ids = [f"{c['id']} {c.get('chose') or c.get('move')}" for c in calls]
        items.append((0, f"While you were away the decider made {len(calls)} call{'s' if len(calls) != 1 else ''}: "
                         f"{', '.join(ids[:5])}{'…' if len(ids) > 5 else ''}.", "inbox"))
    runs = [e for e in state.get("experiments", []) if e.get("run_ask")]
    if runs:
        items.append((0, f"{', '.join(e['id'] for e in runs[:5])}{'…' if len(runs) > 5 else ''} wait{'s' if len(runs) == 1 else ''} "
                         f"for you to run {'a step' if len(runs) == 1 else 'their steps'}.", "inbox"))
    asks = [m for m in state.get("mail", []) if m["state"] == "open"]
    if asks:
        who = ", ".join(sorted({m["from"] for m in asks})[:3])
        items.append((0, f"{len(asks)} message{'s' if len(asks) != 1 else ''} for you from {who}.", "inbox"))
    seeds_new = []
    for n in state["narratives"]:
        changed = [s for s in n.get("state_history", []) if not t0 or (parse_time(s["time"]) or t0) > t0]
        if n["state"] == "seed" and (changed or not t0 or (parse_time(n.get("created")) or t0) > t0):
            seeds_new.append(n)
            continue
        moved = [c for c in n["claims"] if len(c.get("history", [])) > 1 and (not t0 or (parse_time(c["history"][-1]["t"]) or t0) > t0)]
        if changed or moved or (n["state"] == "active" and n["stage"] in ("converging", "standing") and moved):
            sup = [c["id"] for c in n["claims"] if c["role"] == "core" and c["status"] == "supported"]
            rest = [f"{c['id']} {c['status']}" for c in n["claims"] if c["role"] == "core" and c["status"] != "supported" and not c.get("cut")]
            stage = n["stage"] if n["state"] == "active" else n["state"]
            if n["state"] in ("dropped", "merged", "paused"):
                why = (n.get("state_history") or [{}])[-1].get("reason", "")
                text = f"{n['id']} {stage}: {why}" if why else f"{n['id']} {stage}."
            elif n["state"] == "complete":
                text = f"{n['id']} complete: paper approved; {', '.join(sup) or 'no claim'} written to knowledge."
            else:
                text = f"{n['id']} is {stage}: " + (f"{', '.join(sup)} supported" if sup else "no core claim supported yet") + \
                       (f"; {', '.join(rest[:3])}." if rest else ".")
            items.append((1, text, n["id"]))
        h = n.get("health") or {}
        if h.get("health") == "stalled":
            items.append((1, f"{n['id']} stalled {h.get('days', 0)} days: extend, narrow, pivot or drop.", n["id"]))
    if len(seeds_new) == 1:
        n = seeds_new[0]
        items.append((3, f"{n['id']} seeded: {n['title']}. It starts with two claims and a kill.", n["id"]))
    elif seeds_new:
        ids = [n["id"] for n in seeds_new]
        items.append((3, f"{len(ids)} new seed narratives ({', '.join(ids[:4])}{'…' if len(ids) > 4 else ''}): "
                         f"each starts with two claims and a kill.", ids[0]))
    for e in new:
        if e.get("kind") in ("Dropped", "Pivot") and e.get("report"):
            items.append((3, f"{e['target']} {e['kind'].lower()}: {e['text']}", e["target"]))
        elif e.get("kind") == "Done":
            items.append((3, f"{e['target']} done. {e['text']}", e["target"]))
        elif e.get("kind") == "Paper" and e.get("report"):
            items.append((3, f"{e['target']}: {e['text']}", f"{e['target']}/paper"))
    bad = [s for s in state["signals"] if s["state"] == "open" and s["severity"] == "bad"]
    for s in bad[:2]:
        items.append((1, f"{s['target']}: {s['title']} ({s['id']}, needs a move).", s["target"]))
    warn = [s for s in state["signals"] if s["state"] == "open" and s["severity"] == "warn"]
    if warn:
        kinds = {}
        for s in warn:
            kinds.setdefault(s["detector"], []).append(s["target"])
        top = sorted(kinds.items(), key=lambda kv: -len(kv[1]))[:3]
        desc = "; ".join(f"{k} {', '.join(sorted(set(v))[:3])}{'…' if len(set(v)) > 3 else ''}" for k, v in top)
        items.append((2, f"{len(warn)} warnings for the director: {desc}.", "signals"))
    props = [x for x in state.get("connections", []) if x.get("state") == "proposed"]
    if props:
        ids = [x["id"] for x in props]
        items.append((4, f"{len(ids)} proposed link{'s' if len(ids) != 1 else ''} between narratives wait for the critic "
                         f"({', '.join(ids[:3])}{'…' if len(ids) > 3 else ''}).", "inbox"))
    nh = [e for e in new if e.get("kind") == "Hunch" and e.get("text", "").startswith(f"{e.get('target')} (")]
    if nh:
        srcs = {}
        for e in nh:
            src = e["text"][len(e["target"]) + 2:].split(")", 1)[0]
            srcs[src] = srcs.get(src, 0) + 1
        tops = ", ".join(f"{v} {k}" for k, v in sorted(srcs.items(), key=lambda x: -x[1])[:3])
        items.append((4, f"{len(nh)} new hunch{'es' if len(nh) != 1 else ''} in the inbox ({tops}).", "inbox"))
    ops = state["operations"]
    if ops.get("gpu_hours_week_budget"):
        share = ops["gpu_hours_week"] / float(ops["gpu_hours_week_budget"]) if ops["gpu_hours_week_budget"] else 0
        if share > 0:
            items.append((5, f"GPU use: {int(share * 100)}% of the week's budget.", "operations"))
    sp = ops.get("spend") or {}
    for why in (sp.get("over") or [])[:1]:
        items.append((1, f"No new agents start: {why}.", "operations"))
    td = sp.get("today") or {}
    if td.get("tokens") and not sp.get("over"):
        from .spend import fmt_tokens
        cap = (sp.get("caps") or {}).get("tokens_per_day")
        items.append((5, f"Agents used {fmt_tokens(td['tokens'])} tokens today" + (f" of {fmt_tokens(cap)}" if cap else "") +
                      (f" (${td['usd']:.2f} at list price)" if td.get("usd") else "") + ".", "operations"))
    items.sort(key=lambda x: x[0])
    seen_text, out = set(), []
    for rank, text, link in items:
        if text in seen_text:
            continue
        seen_text.add(text)
        out.append({"text": _trim(text, home.settings["word_budgets"].get("brief_item", 25)), "link": link, "rank": rank})
    extra = max(0, len(out) - CAPS["brief"])
    if extra:
        out = out[:CAPS["brief"] - 1] + [{"text": f"{extra + 1} more changes since you looked.", "link": "timeline", "rank": 9}]
    if not out:
        out = [{"text": f"Checked {_hhmm(iso())}: nothing new needs you.", "link": "", "rank": 9}]
    return {"since": since, "until": iso(), "items": out}


# ---------------------------------------------------------------- search

def search_index(home, state, ctx):
    rows = []
    for c in ctx["cards"]:
        rows.append({"id": c["id"], "kind": "experiment", "text": " ".join([c.get("title", ""), c.get("question", ""),
                                                                           (c.get("plain") or {}).get("one_line", ""), c.get("latest", "")])})
        for h in c.get("hypotheses", []):
            rows.append({"id": f"{c['id']}.{h['id']}", "kind": "hypothesis", "text": h.get("statement", "")})
        for name in ctx["facts"].get(c["id"], {}):
            rows.append({"id": f"{c['id']}:{name}", "kind": "fact", "text": name.replace("_", " ")})
    for n in state["narratives"]:
        rows.append({"id": n["id"], "kind": "narrative", "text": f"{n['title']} {n['thesis']}"})
        for c in n["claims"]:
            rows.append({"id": c["ref"], "kind": "claim", "text": c["statement"]})
    for h in ctx["hunches"]:
        rows.append({"id": h["id"], "kind": "hunch", "text": h.get("text", "")})
    for k in ctx["knowledge"]:
        rows.append({"id": k["id"], "kind": "knowledge", "text": k.get("claim", "")})
    return rows


def compile_lab(lab, states=None):
    out = {"version": VERSION, "compiled": iso(), "homes": []}
    for home in lab.homes():
        s = (states or {}).get(home.id) or compile_home(home)
        out["homes"].append({
            "id": home.id, "title": home.title, "objective": s["home"]["objective"], "preset": s["home"]["preset"],
            "narratives": _count(s["narratives"], "state"), "decisions_open": len(s["decisions"]),
            "signals": s["signal_counts"], "running": len(s["running"]),
            "gpu_hours_week": s["operations"]["gpu_hours_week"], "gpu_hours_week_budget": s["operations"]["gpu_hours_week_budget"],
            "tokens_today": s["operations"]["spend"]["today"]["tokens"], "usd_today": s["operations"]["spend"]["today"]["usd"],
            "brief": s["brief"]["items"][:1]})
    write_json(lab.state / "lab.json", out)
    return out
