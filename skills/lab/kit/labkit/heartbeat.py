"""The heartbeat: `lab run` keeps a lab going while no one is at the keyboard.

Each beat it:
1. polls compute and writes what finished jobs and agent sessions spent to the ledger
2. applies due L1 defaults and compiles every home (the detectors run here)
3. releases held jobs within the GPU caps and budgets
4. starts the agents the lab needs, within max_live, the home's live_runners and the spend caps:
   - a home's director, on its steering cadence, or sooner when something new needs it (a signal, a hunch, an
     answered decision, a directive, a finished experiment, a narrative changing state)
   - a home's decider, when a decision the researcher hasn't answered becomes its to answer, and hourly while a line needs
     judging (decider.py). With the whole lab waiting on the researcher, it looks for work the lab can do alone
   - a critic for each open review
   - a runner for each experiment that can move: not waiting on compute, a review or the researcher. A runner whose
     sessions move nothing (max_stalls in a row) isn't started again until something about its experiment changes.
     Experiments under a seed narrative count too, while there is room for it to become active
   - after proposing links between results in different narratives (links.py), a critic to confirm or reject them;
     each confirmed link files its hunch
5. stops sessions that run past max_session_minutes, and sessions gone quiet inside one reply for silent_minutes (a
   command still running doesn't count): the next session hears why, and works in smaller steps

Each agent runs on a host, Claude or Codex (hosts.py). When a host can't be reached (no network, a usage limit, an
expired login), its sessions end at once with an error. Those sessions don't count as stalls. While it is down, its
agents start on the other host, and it is tried again with one agent every probe_minutes. With every host down, each
beat starts a single agent to try. Near the Claude plan's limits, Claude agents stop starting and Codex takes their work.

Each run has a budget: run.hours (2) and run.agents (3) in lab.json, or `lab run --hours 4 --agents 5 --pause-at 70`
for one run (0: no limit). When its time is up it stops the live agents and ends.

It writes state/run.json (what the last beat did, read by the dashboard) and an event when it starts or stops agents.
One heartbeat runs per lab: a second one is refused while the first holds state/.run.lock.

Settings live in lab.json under "run" (see RUN_DEFAULTS). The steering cadence is the home's cadence_minutes.steer.
"""

from __future__ import annotations

import datetime as dt
import fcntl
import itertools
import os
import signal
import time

from .util import LabError, die, hours_since, iso, now, parse_time, read_json, write_json

RUN_DEFAULTS = {
    "every_minutes": 5,             # time between beats; one comes early when an agent's session ends
    "hours": 2,                     # a run's length: then it stops its agents and ends (0: no limit; `run --hours` for one run)
    "agents": 3,                    # at most this many live agents in a run, under agents.max_live (0: agents.max_live alone)
    "director": True,               # start directors
    "decider": True,                # start deciders (each home's own `decider` settings say when)
    "runners": True,                # start runners
    "critics": True,                # start critics for open reviews
    "links": True,                  # propose links between narratives' results, and start an agent to judge them
    "link_role": "critic",          # who judges proposed links: critic or scout
    "across_hours": 0,              # every this many hours, each home's scout looks for links with the other homes (0: off)
    "director_min_gap_minutes": 30,  # a director woken by something new waits this long after its last session
    "runner_gap_minutes": 20,       # a runner isn't restarted sooner unless its experiment changed
    "max_stalls": 2,                # runner sessions in a row that moved nothing before it stops being restarted
    "max_spawn_per_beat": 4,
    "max_session_minutes": 180,     # stop a session that runs longer (0: never)
    "silent_minutes": 45,           # stop a session quiet this long inside one reply, not in a command (0: never)
    "probe_minutes": 30,            # while a host is down, try it again with one agent this often
    "usage_pause_at": 90,           # percent of the Claude plan's 5-hour limit: start no more Claude agents (0: never)
    "weekly_pause_at": 70,          # the same for the weekly limit, which the researcher's own work shares (0: never)
    "usage_stop_at": 97,            # percent: also stop the live ones; they start again when the window resets (0: never)
    "allow_extra_usage": False,     # true: keep going past the limits, on extra usage, which the plan can bill
    "stop_over_cap": False,         # over a daily cap, also stop live sessions (else they finish)
}
MIN_BEAT_SECONDS = 60  # an early beat, when a session ends, comes no sooner than this after the last one
WORKING = ("idea", "designed", "registered", "running")


RUN_BUDGET = ("until", "max_live", "usage_pause_at", "weekly_pause_at")  # what one `lab run` may set for itself


def settings(lab, st=None):
    """The heartbeat's settings: lab.json's run block over the defaults, then this run's own budget, if it has one."""
    own = lab.config.get("run") or {}
    cfg = dict(RUN_DEFAULTS, **own)
    from .hosts import _older
    if _older(lab.config.get("version"), "2.5.0"):  # a lab not upgraded yet runs as it did: no run limits, one pause
        cfg.update({k: v for k, v in (("hours", 0), ("agents", 0), ("weekly_pause_at", None)) if k not in own})
    budget = ((st if st is not None else load_state(lab)) or {}).get("budget") or {}
    if budget.get("pid") and budget.get("pid") == ((st if st is not None else load_state(lab)) or {}).get("pid"):
        for k in ("usage_pause_at", "weekly_pause_at"):
            if budget.get(k) is not None:
                cfg[k] = budget[k]
        cfg["budget"] = budget
    return cfg


def run_path(lab):
    return lab.state / "run.json"


def load_state(lab):
    return read_json(run_path(lab), {}) or {}


# ---------------------------------------------------------------- outages

def outage(agents):
    """Why agents can't work right now: the error the last session to end died of, or "" when they can."""
    ended = [a for a in agents if a.get("ended") and not _live(a)]
    last = max(enumerate(ended), key=lambda x: (x[1]["ended"], x[0]), default=(0, None))[1]  # in a tie, the later start
    if not last or not last.get("outage"):
        return ""
    if any(_live(a) and (a.get("usage") or {}).get("tokens") for a in agents):
        return ""  # a session is getting answers
    return last.get("error") or "agents can't reach Claude"


def quiet_too_long(a, cfg):
    """Minutes a live session has been quiet inside one reply, past run.silent_minutes, else 0. A session waiting on a
    command it runs isn't quiet: max_session_minutes bounds that."""
    from .ops import mid_tool
    limit = float(cfg.get("silent_minutes") or 0)
    if not limit or not _live(a) or not a.get("log"):
        return 0
    quiet = _minutes_since(a.get("last_active") or a.get("started")) or 0
    if quiet <= limit or mid_tool(a["log"]):
        return 0
    return quiet


# ---------------------------------------------------------------- what a director should hear about

def attention(state):
    """What a director acts on, as ids: a new one wakes it before its cadence."""
    ids = set()
    for s in state.get("signals", []):
        if s.get("state") == "open" and s.get("severity") in ("bad", "warn"):
            ids.add(s["id"])
    for h in state.get("inbox", []):
        ids.add(h["id"])
    for d in state.get("decisions_recent", []):
        ids.add(f"{d['id']}:{d.get('state')}")
    for r in (state.get("home") or {}).get("directives", []):
        ids.add(r["id"])
    for t in state.get("mail_from_researcher", []):
        ids.add(f"mail from the researcher:{t}")
    for e in state.get("experiments", []):
        if e.get("state") in ("done", "dropped"):
            ids.add(f"{e['id']}:{e['state']}")
    for n in state.get("narratives", []):
        ids.add(f"{n['id']}:{n['state']}")
    for x in state.get("narratives", []) + state.get("experiments", []):
        j = x.get("judgement")
        if j and j.get("move") != "continue":
            ids.add(f"{j['id']}:{x['id']} {j['move']}")  # the decider wants this line changed
    return ids


def _minutes_since(t):
    h = hours_since(t) if t else None
    return None if h is None else h * 60


def _latest(agents, name):
    rows = [a for a in agents if a.get("name") == name]
    return rows[-1] if rows else None  # agents.json is in the order they started


def _live(row):
    return bool(row) and row.get("state") in ("running", "idle")


def plan_director(home, state, hb, agents, cfg):
    """Why the home's director should start now, or None."""
    name = f"director-{home.id}"
    last = _latest(agents, name)
    if _live(last):
        return None
    rec = hb.setdefault("director", {})
    att = attention(state)
    if last and last.get("outage"):
        return "its last session couldn't reach Claude"  # it saw nothing, so nothing is marked seen
    if last and last.get("limit_stop"):
        return "its last session was stopped at the usage limit"
    if last and last.get("ended") and rec.get("snap_session") != last.get("session_id"):
        rec.update(seen=sorted(att), snap_session=last.get("session_id"), last_end=last["ended"])  # what it saw when it ended
    last_end = rec.get("last_end") or (last or {}).get("ended")
    if not last_end and not last:
        return "its first tick"
    mins = _minutes_since(last_end) or 0
    cadence = (home.settings.get("cadence_minutes") or {}).get("steer")
    cadence = 60.0 if cadence is None else float(cadence)  # 0: only when something new needs it
    if cadence and mins >= cadence:
        return f"its {cadence:g}-minute cadence"
    new = sorted(att - set(rec.get("seen") or []))
    if new and mins >= float(cfg["director_min_gap_minutes"]):
        return "new since its last tick: " + ", ".join(x.split(":")[0] for x in new[:6]) + ("…" if len(new) > 6 else "")
    return None


def plan_decider(home, state, hb, agents, cfg, busy):
    """(why, fingerprint of what is due, idle) for the home's decider, ("skip", why, None), or None."""
    from . import decider as dc
    s = dc.settings(home)
    if not cfg["decider"] or not s["on"]:
        return None
    last = _latest(agents, f"decider-{home.id}")
    if _live(last):
        return None
    rec, d = hb.setdefault("decider", {}), dc.due(home, state)
    if dc.has_work(d):
        fp = dc.fingerprint(d)
        why = _judge(rec, last, fp, cfg)
        if why:
            return ("skip", f"decider-{home.id}: {why}", None) if why != "rested" else None
        mins = _minutes_since(rec.get("last_end") or (last or {}).get("ended"))
        new = set(d["decisions"]) - set(rec.get("decisions") or [])
        if new or mins is None or _cut_short(last or {}) or mins >= float(s["every_minutes"]):
            return (dc.describe(d), fp, False)
        return None
    held = [e["id"] for e in state.get("experiments", []) if e.get("run_ask")]
    jobs = any(e.get("jobs") for e in state.get("experiments", []))
    since = hours_since(rec["idle_at"]) if rec.get("idle_at") else None
    if held and not busy and not jobs and (since is None or since >= float(s["idle_hours"])):
        return (f"nothing is due, and the whole lab waits on the researcher ({', '.join(held[:8])}). Find work the lab can do without "
                "them, and set the run order", None, True)
    return None


# ---------------------------------------------------------------- runners and critics

def fingerprint(home, eid, jobs, reviews):
    """Changes when anything about an experiment changes: its records, its jobs, its reviews, its runner's mail."""
    d = home.exp_dir(eid, must=False)
    parts = []
    if d:
        for p in sorted(d.iterdir()):
            if p.is_file() and not p.name.startswith("."):  # not the lock sidecars
                st = p.stat()
                parts.append(f"{p.name}:{st.st_size}:{st.st_mtime_ns}")
            elif p.is_dir() and not p.name.startswith((".", "__")):  # results the researcher dropped in a subfolder count
                sub = [q.stat() for q in list(p.rglob("*"))[:2000] if q.is_file() and "__pycache__" not in q.parts]
                if sub:
                    parts.append(f"{p.name}/:{len(sub)}:{sum(s.st_size for s in sub)}:{max(s.st_mtime_ns for s in sub)}")
    parts += sorted(f"{j.get('id')}:{j.get('state')}" for j in jobs if j.get("exp") == eid and j.get("home") == home.id)
    parts += sorted(f"{r['id']}:{r.get('state')}:{len(r.get('points') or [])}:{sum(len(v) for v in (r.get('answers') or {}).values())}"
                    for r in reviews if r.get("target") == eid)
    parts.append(_mail_mark(home, f"runner-{eid}"))
    return "|".join(p for p in parts if p)


def _mail_mark(home, agent):
    """Grows with each message an agent gets, so one that was held back starts again when someone answers it."""
    from .model import mail_path
    p = mail_path(home, agent)
    return f"mail:{p.stat().st_size}" if p.exists() else ""


def review_fingerprint(home, r):
    mail = _mail_mark(home, f"critic-{r['target']}")
    return f"{r['id']}:{r.get('state')}:{len(r.get('points') or [])}:{sum(len(v) for v in (r.get('answers') or {}).values())}" + \
        (f":{mail}" if mail else "")


def needs_critic(r):
    """An open review is the critic's turn when it has no points yet or every blocking point has an answer; otherwise the
    runner's (or writer's) turn, to answer them. A note (a point that doesn't block) never holds up the review."""
    from .model import review_waiting_on
    return review_waiting_on(r) == "critic"


def _cut_short(last):
    """Ended for a reason that says nothing about its work: no way to reach Claude, or the plan's usage limit."""
    return bool(last.get("outage") or last.get("limit_stop"))


def _settle(rec, last, fp_now):
    """After a session ends: note how it left its target, and count a stall if nothing changed. Done at the first beat
    after it ends, also when it is someone else's turn: later, what others did since would pass for its own work."""
    if last and not _live(last) and not _cut_short(last) and rec.get("session") == last.get("session_id") and not rec.get("judged"):
        rec["stalls"] = (rec.get("stalls") or 0) + 1 if fp_now == rec.get("fp") else 0
        rec["judged"], rec["fp_after"], rec["last_end"] = True, fp_now, last.get("ended") or iso()


def _judge(rec, last, fp_now, cfg):
    """May another session start? "" if so, else why not."""
    if last and not _live(last) and _cut_short(last):
        rec.update(judged=True, stalls=0, fp_after=None)  # it never got to work: not a stall, and no need to rest
        return ""
    _settle(rec, last, fp_now)
    if (rec.get("stalls") or 0) >= int(cfg["max_stalls"]):
        if fp_now != rec.get("fp_after"):
            rec["stalls"] = 0  # something changed since: a job ended, a review closed, the researcher stepped in
        else:
            return f"{rec['stalls']} sessions in a row moved nothing; waiting for a change"
    if rec.get("last_end") and fp_now == rec.get("fp_after"):
        gap = _minutes_since(rec["last_end"]) or 0
        if gap < float(cfg["runner_gap_minutes"]):
            return "rested"  # its last session ended moments ago and nothing has changed
    return ""


def plan_links(home, hb, agents, cfg):
    """(role, target, name, why, fingerprint) for the agent that judges proposed links, or None."""
    from .links import proposed
    if not cfg["links"]:
        return None
    props = proposed(home)
    if not props:
        return None
    role = cfg["link_role"] if cfg["link_role"] in ("critic", "scout") else "critic"
    name = f"{role}-{home.id}"
    last = _latest(agents, name)
    if _live(last):
        return None
    fp = ",".join(sorted(x["id"] for x in props))
    why = _judge(hb.setdefault("links", {}), last, fp, cfg)
    if why:
        return ("skip", f"{name}: {why}") if why != "rested" else None
    ids = [x["id"] for x in props]
    return (role, home.id, name, f"{len(ids)} proposed link{'s' if len(ids) != 1 else ''} to confirm or reject: {', '.join(ids[:6])}", fp)


def plan_across(lab, home, hb, agents, cfg):
    """Why the home's scout should look across the lab's homes now, or None: every `across_hours`, when there are others."""
    every = float(cfg.get("across_hours") or 0)
    if not every or cfg["link_role"] == "scout" or len(lab.home_ids()) < 2:
        return None  # a scout that judges links has the name this one would take
    last = _latest(agents, f"scout-{home.id}")
    if _live(last):
        return None
    ended = (last or {}).get("ended") or (hb.get("across") or {}).get("started")
    if not ended:
        return "its first look across homes"
    if (_minutes_since(ended) or 0) >= every * 60:
        return f"its {every:g}-hour look across homes"
    return None


def workable_narratives(home, state, exps):
    """The narratives whose experiments get runners: the active ones, and seeds that can become active. A seed turns active
    when its first experiment registers, so someone has to design that experiment while it is still a seed."""
    narr = state.get("narratives", [])
    ok = {n["id"] for n in narr if n.get("state") == "active"}
    room = int(home.settings["limits"]["active_narratives"]) - sum(1 for n in narr if n.get("state") in ("active", "paused"))
    with_work = {e.get("narrative") for e in exps}
    for n in narr:
        ready = n.get("kill") and len([c for c in n.get("claims", []) if not c.get("cut")]) >= 2
        if room > 0 and n.get("state") == "seed" and n["id"] in with_work and ready:
            ok.add(n["id"])
            room -= 1
    return ok


def plan_work(lab, home, state, hb, agents, jobs, reviews, cfg, home_sum):
    """(critics, runners, skipped): who should start for this home's experiments and reviews."""
    from .model import blocking_rounds
    from .spend import narrative_over
    critics, runners, skipped = [], [], []
    live_names = {a["name"] for a in agents if _live(a)}
    narr = {n["id"]: n for n in state.get("narratives", [])}
    blocked = {}
    for d in state.get("decisions", []):
        for b in d.get("blocks") or []:
            blocked.setdefault(str(b).upper(), d["id"])
    for r in reviews:
        if r["id"] in hb.get("critics", {}):
            _settle(hb["critics"][r["id"]], _latest(agents, f"critic-{r['target']}"), review_fingerprint(home, r))
    for e in state.get("experiments", []):
        rec = hb.get("runners", {}).get(e["id"])
        if rec and not rec.get("judged"):
            _settle(rec, _latest(agents, f"runner-{e['id']}"), fingerprint(home, e["id"], jobs, reviews))
    open_reviews = [r for r in reviews if needs_critic(r)]
    if cfg["critics"]:
        for r in open_reviews:
            name = f"critic-{r['target']}"
            if name in live_names or any(c[1] == name for c in critics):
                continue
            rec = hb.setdefault("critics", {}).setdefault(r["id"], {})
            why = _judge(rec, _latest(agents, name), review_fingerprint(home, r), cfg)
            if why:
                if why != "rested":
                    skipped.append(f"{name}: {why}")
                continue
            lim = blocking_rounds(home)
            last_call = f", and its {lim} rounds of blocking points are used: close it" if lim and r.get("round", 1) > lim else ""
            critics.append((r["target"], name, f"review {r['id']} ({r.get('kind')}) is open{last_call}", review_fingerprint(home, r), r["id"]))
    if not cfg["runners"]:
        return critics, runners, skipped
    waiting_review = {r["target"] for r in open_reviews}  # the critic's turn; points to answer are the runner's
    busy_jobs = {j.get("exp") for j in jobs if j.get("home") == home.id and j.get("state") in ("RUNNING", "PENDING", "HELD", "FETCHING")}
    order = {"running": 0, "registered": 1, "designed": 2, "idea": 3}
    exps = [e for e in state.get("experiments", []) if e.get("state") in WORKING]
    first = {x: i for i, x in enumerate(((state.get("decider") or {}).get("order") or {}).get("order") or [])}  # the decider's run order
    exps.sort(key=lambda e: (not (narr.get(e.get("narrative")) or {}).get("pinned"), first.get(e["id"], len(first)),
                             order.get(e["state"], 9), e["id"]))
    workable = workable_narratives(home, state, exps)
    for e in exps:
        if not e.get("pool") and e.get("narrative") not in workable:
            ended = (narr.get(e.get("narrative")) or {}).get("state")
            if ended in ("complete", "dropped", "merged"):  # work left behind under a finished line: say so, or it waits unseen
                skipped.append(f"runner-{e['id']}: its narrative {e.get('narrative')} is {ended}; move it to an open one or drop it")
            continue
        eid, name = e["id"], f"runner-{e['id']}"
        if name in live_names:
            continue
        if e.get("lease") and e["lease"] != name:
            continue  # someone else is on it
        if e.get("lease") and e.get("lease_session") and not any(str(a.get("session_id", "")).startswith(e["lease_session"])
                                                               for a in agents if a.get("name") == name):
            skipped.append(f"{name}: {eid} is leased to a session the heartbeat didn't start (someone's own chat)")
            continue
        if eid in blocked:
            skipped.append(f"{name}: waiting on {blocked[eid]}")
            continue
        if eid in busy_jobs or eid in waiting_review:
            continue  # waiting on compute or the critic
        if e.get("dead_end"):
            from .progress import describe
            skipped.append(f"{name}: a dead end ({describe(e.get('effort') or {})} with nothing settled); waits to be rerouted")
            continue
        if e.get("narrative"):
            over = narrative_over(home, e["narrative"], home_sum)
            if over:
                skipped.append(f"{name}: {over[0]}")
                continue
        fp = fingerprint(home, eid, jobs, reviews)
        rec = hb.setdefault("runners", {}).setdefault(eid, {})
        why = _judge(rec, _latest(agents, name), fp, cfg)
        if e.get("run_ask") and rec.get("last_end") and fp == rec.get("fp_after"):
            why = f"waits for the researcher to run step {e['run_ask']['step']}"  # nothing to do until results or a message come
        if why:
            if why != "rested":
                skipped.append(f"{name}: {why}")
            continue
        ended = [j for j in jobs if j.get("exp") == eid and j.get("ended") and j.get("ended", "") > (rec.get("last_end") or "")]
        reason = (f"job {ended[-1].get('id')} ended" if ended and rec.get("last_end") else
                  f"{eid} is {e['state']}" + ("" if rec.get("last_end") else " and has no runner"))
        runners.append((eid, name, reason, fp, None))
    return critics, runners, skipped


# ---------------------------------------------------------------- one beat

def beat(lab, dry_run=False):
    """One beat. Returns what it did."""
    from . import jobs as jobs_mod, limits, ops
    from .compiler import compile_home, compile_lab
    from .model import Lab, all_reviews
    from .policy import tick_decisions
    from .spend import agent_cap_reasons, summarize
    from . import hosts as hosts_mod
    lab = Lab(lab.root)  # re-read lab.json: the researcher may have changed a cap since the last beat
    if not dry_run and lab.supervised:
        die("This lab switched to supervised Codex. Stopping the heartbeat.")
    st = load_state(lab)
    cfg = settings(lab, st)
    rep = {"t": iso(), "applied": [], "released": [], "proposed": [], "spawned": [], "skipped": [], "stopped": [], "paused": [],
           "errors": [], "host": lab.host}

    def err(where, e):
        rep["errors"].append(f"{where}: {e}"[:300])

    if not dry_run:
        try:
            jobs_mod.poll(lab)
        except Exception as e:  # a cluster that doesn't answer must not stop the beat
            err("compute poll", e)
    try:
        agents = ops.list_agents(lab, refresh=True)
    except Exception as e:
        err("agents", e)
        agents = ops._load_agents(lab)
    states = {}
    for h in lab.homes():
        try:
            if not dry_run:
                rep["applied"] += tick_decisions(h)
            states[h.id] = compile_home(h)
            if cfg["links"]:
                from .links import discover
                recs, _ = discover(h, dry_run=dry_run, signals=states[h.id].get("signals"))
                rep["proposed"] += [r.get("id") or f"{r['a']}~{r['b']}" for r in recs]
                if recs and not dry_run:
                    states[h.id] = compile_home(h)
        except Exception as e:
            err(f"home {h.id}", e)
    try:
        compile_lab(lab, states)
    except Exception as e:
        err("lab", e)
    if not dry_run:
        try:
            rep["released"] = jobs_mod.release_held(lab)
        except Exception as e:
            err("compute release", e)

    # the plan's usage limits: before one is reached, stop what is live
    lim = {"hold": False, "halt": False}
    try:
        if not lab.supervised:
            limits.collect(lab)
            lim = limits.check(lab, cfg)
    except Exception as e:
        err("usage limits", e)
    if not dry_run:
        try:
            limits.tally(lab)
        except Exception as e:
            err("usage by experiment", e)
    have = hosts_mod.installed(lab)
    codex_takes_over = lim["hold"] and "codex" in have and (lab.config.get("agents") or {}).get("fallback", True)
    if lim["hold"]:
        rep["limit"] = lim
        rep["paused"].append(f"{lim['why']}; {'Claude ' if 'codex' in have else ''}agents start again after "
                             f"{lim['resumes'][5:16].replace('T', ' ')} UTC" + ("; Codex takes their work meanwhile" if codex_takes_over else ""))
    if lim["halt"] and not dry_run:
        for a in agents:
            if _live(a) and hosts_mod.normalize(a.get("host") or "claude") == "claude":  # the limit is Claude's
                try:
                    a.update(ops.stop_agent(lab, a["name"], why="stopped by the heartbeat: the usage limit", limit=True))
                    rep["stopped"].append(a["name"])
                except LabError as e:
                    err(a["name"], e)

    # sessions that ran too long, and sessions gone quiet inside one reply
    limit = float(cfg["max_session_minutes"] or 0)
    for a in agents:
        if limit and _live(a) and (_minutes_since(a.get("started")) or 0) > limit:
            if not dry_run:
                try:
                    a.update(ops.stop_agent(lab, a["name"], why=f"stopped by the heartbeat after {limit:g} minutes"))
                except LabError as e:
                    err(a["name"], e)
            rep["stopped"].append(a["name"])
            continue
        quiet = quiet_too_long(a, cfg)
        if quiet:
            if not dry_run:
                try:
                    a.update(ops.stop_agent(lab, a["name"], silent=True,
                                            why=f"stopped by the heartbeat: quiet for {quiet:.0f} minutes inside one reply"))
                except LabError as e:
                    err(a["name"], e)
            rep["stopped"].append(f"{a['name']} (quiet {quiet:.0f} minutes)")

    jobs = ops._load_jobs(lab)
    lab_sum = summarize(lab, days=1, agents=agents, jobs=jobs)
    lab_over = agent_cap_reasons(lab, None, lab_sum=lab_sum)
    homes_hb = st.setdefault("homes", {})
    plans = []
    for hid, state in states.items():
        home = lab.home(hid)
        if home.settings.get("hold"):
            rep["paused"].append(f"{hid}: on hold, no agent starts for it (lab.py home set {hid} --key hold --value false)")
            continue
        hb = homes_hb.setdefault(hid, {})
        home_sum = summarize(lab, hid, days=1, agents=agents, jobs=jobs)
        over = lab_over + [r for r in agent_cap_reasons(lab, home, lab_sum=lab_sum, home_sum=home_sum) if r not in lab_over]
        if over:
            rep["paused"] += [f"{hid}: {r}" for r in over]
            if cfg["stop_over_cap"] and not dry_run:
                for a in agents:
                    if _live(a) and a.get("home") == hid:
                        try:
                            ops.stop_agent(lab, a["name"], why="stopped by the heartbeat: over a spend cap")
                            rep["stopped"].append(a["name"])
                        except LabError as e:
                            err(a["name"], e)
            continue
        try:
            mine = len(plans)
            if cfg["director"]:
                why = plan_director(home, state, hb, agents, cfg)
                if why:
                    plans.append((home, "director", hid, f"director-{hid}", why, None, None))
            why = plan_across(lab, home, hb, agents, cfg)
            if why:
                plans.append((home, "scout", hid, f"scout-{hid}", why, None, "across"))
            lp = plan_links(home, hb, agents, cfg)
            if lp and lp[0] == "skip":
                rep["skipped"].append(lp[1])
            elif lp:
                plans.append((home, lp[0], lp[1], lp[2], lp[3], lp[4], None))
            critics, runners, skipped = plan_work(lab, home, state, hb, agents, jobs, all_reviews(home), cfg, home_sum)
            rep["skipped"] += skipped
            plans += [(home, "critic", t, name, why, fp, key) for t, name, why, fp, key in critics]
            plans += [(home, "runner", t, name, why, fp, key) for t, name, why, fp, key in runners]
            busy = len(plans) > mine or any(_live(a) and a.get("home") == hid for a in agents)
            dp = plan_decider(home, state, hb, agents, cfg, busy)
            if dp and dp[0] == "skip":
                rep["skipped"].append(dp[1])
            elif dp:  # first: its answers are what others wait for
                plans.insert(mine, (home, "decider", hid, f"decider-{hid}", dp[0], dp[1], dp[2]))
        except Exception as e:
            err(f"plan {hid}", e)

    if lim["hold"] and not codex_takes_over:
        plans = []
    # homes take turns: each home's first agent before any home's second, so one busy home can't take every slot
    by_home = {}
    for p in plans:
        by_home.setdefault(p[0].id, []).append(p)
    plans = [p for turn in itertools.zip_longest(*by_home.values()) for p in turn if p is not None]

    # start them, within the lab's and each home's limits, each on a host that can take it
    ag_cfg = lab.config.get("agents") or {}
    max_live = int(ag_cfg.get("max_live") or 8)
    budget = cfg.get("budget") or {}
    if budget.get("max_live"):
        max_live = min(max_live, int(budget["max_live"]))
    by_host_cap = ag_cfg.get("max_live_by_host") or {}
    live = [a for a in agents if _live(a)]
    live_by_host = {}
    for a in live:
        h = hosts_mod.normalize(a.get("host") or "claude")
        live_by_host[h] = live_by_host.get(h, 0) + 1
    started, per_beat = 0, int(cfg["max_spawn_per_beat"])
    gone = hosts_mod.down(agents)
    if gone:
        rep["hosts_down"] = {h: x["why"] for h, x in gone.items()}
    out = dict(gone)
    if lim["hold"]:
        out["claude"] = {"why": lim["why"], "since": ""}
    probes = st.setdefault("probes", {})
    last_try = {h: max(probes.get(h) or "", gone[h].get("since") or "") for h in gone}  # the failed session was a try too
    probe = {h for h in gone if h in have and (_minutes_since(last_try[h]) if last_try[h] else 1e9) >= float(cfg["probe_minutes"])}
    if lim["hold"]:
        probe.discard("claude")
    usable = [h for h in have if h not in out]
    down = ""
    if not usable and have:
        named = [h for h in have if h in gone]
        down = (gone[named[0]]["why"] if len(named) == 1 else "; ".join(f"{h}: {gone[h]['why']}" for h in named)) if named else ""
        if down:
            rep["outage"] = down
            per_beat = 0 if live else 1  # one agent at a time until a session gets an answer
            probe = set(named)
            if plans:
                who = {"claude": "Claude", "codex": "Codex"}[named[0]] if len(named) == 1 else "any host"
                rep["paused"].append(f"agents can't reach {who} ({down}); trying one agent each beat until they can")
    elif gone:
        rep["paused"].append("; ".join(f"{h} is down ({x['why'][:80]}): its agents start on {', '.join(usable)}" for h, x in gone.items()))
    # a fair share: while another home waits below its share, no home takes more than max_live / (homes that want slots)
    live_home = {}
    for a in live:
        live_home[a.get("home")] = live_home.get(a.get("home"), 0) + 1
    wanting = {p[0].id for p in plans}
    share = max(1, max_live // max(1, len(wanting | {h for h in live_home if h})))
    for home, role, target, name, why, fp, key in plans:
        short = sorted(h for h in wanting if h != home.id and live_home.get(h, 0) < share)
        if live_home.get(home.id, 0) >= share and short:
            rep["skipped"].append(f"{name}: home {home.id} has its share of the slots ({live_home[home.id]} of {max_live}) "
                                  f"while {', '.join(short)} waits")
            continue
        if len(live) + started >= max_live:
            rep["skipped"].append(f"{name}: {len(live) + started} agents live (max_live {max_live})")
            continue
        if started >= per_beat:
            rep["skipped"].append(f"{name}: " + ("waits until agents can reach a host" if down else "waits for the next beat (max_spawn_per_beat)"))
            continue
        work = hosts_mod.work_host(lab, home, target, agents) if role == "critic" else ""
        host, host_note = hosts_mod.pick(lab, role, work=work, out=out, live=live_by_host, probe=probe)
        if host in out and host not in probe:
            rep["skipped"].append(f"{name}: waits until {host} is back ({out[host]['why'][:80]})")
            continue
        cap = by_host_cap.get(host)
        if cap is not None and live_by_host.get(host, 0) >= int(cap):
            rep["skipped"].append(f"{name}: {live_by_host.get(host, 0)} {host} agents live (max_live_by_host)")
            continue
        if role == "runner":
            lr = int(home.settings["limits"].get("live_runners", 8))
            n_run = len([a for a in live if a.get("role") == "runner" and a.get("home") == home.id])
            n_run += len([x for x in rep["spawned"] if x.get("role") == "runner" and x.get("home") == home.id])
            if n_run >= lr:
                rep["skipped"].append(f"{name}: home {home.id} has {n_run} live runners (live_runners)")
                continue
        prompt = f"The heartbeat started you: {why}."
        if dry_run:
            rep["spawned"].append({"name": name, "role": role, "home": home.id, "target": target, "why": why, "host": host,
                                   "dry_run": True})
            started += 1
            live_by_host[host] = live_by_host.get(host, 0) + 1
            live_home[home.id] = live_home.get(home.id, 0) + 1
            continue
        try:
            rec = ops.spawn(lab, role, target, home=home.id, prompt=prompt, why=f"by the heartbeat: {why}", host=host,
                            host_note=host_note, task_key="across" if key == "across" else None)
        except LabError as e:
            rep["skipped"].append(f"{name}: {e}")
            continue
        if host in probe:
            probe.discard(host)
            probes[host] = iso()
        live_by_host[host] = live_by_host.get(host, 0) + 1
        hb = homes_hb[home.id]
        if role == "runner":
            hb.setdefault("runners", {})[target] = dict(hb.get("runners", {}).get(target, {}), session=rec["session_id"],
                                                         fp=fp, judged=False)
        elif role == "decider":
            old = hb.get("decider", {})
            hb["decider"] = dict(old, idle_at=iso(), session="", judged=True) if key else \
                dict(old, session=rec["session_id"], fp=fp, judged=False, decisions=states[home.id]["decider"]["due"]["decisions"])
        elif key == "across":
            hb["across"] = {"session": rec["session_id"], "started": iso()}
        elif target == home.id and role in ("critic", "scout"):
            hb["links"] = dict(hb.get("links", {}), session=rec["session_id"], fp=fp, judged=False)
        elif role == "critic":
            hb.setdefault("critics", {})[key] = dict(hb.get("critics", {}).get(key, {}), session=rec["session_id"], fp=fp,
                                                     judged=False)
        rep["spawned"].append({"name": name, "role": role, "home": home.id, "target": target, "why": why, "host": host,
                               "session": rec["session_id"][:8]})
        started += 1
        live_home[home.id] = live_home.get(home.id, 0) + 1

    if not dry_run:
        st["last"], st["last_beat"] = rep, rep["t"]
        st["beats"] = int(st.get("beats") or 0) + 1
        write_json(run_path(lab), st)
    return rep


# ---------------------------------------------------------------- the loop

def summary_line(rep):
    t = parse_time(rep["t"])
    bits = []
    if rep["applied"]:
        bits.append("applied " + ", ".join(rep["applied"]))
    if rep["released"]:
        bits.append(f"released {len(rep['released'])} jobs")
    if rep.get("proposed"):
        bits.append(("would propose " if "~" in rep["proposed"][0] else "proposed ") + ", ".join(rep["proposed"]))
    if rep["stopped"]:
        bits.append("stopped " + ", ".join(rep["stopped"]))
    if rep["spawned"]:
        bits.append(("would start " if any(s.get("dry_run") for s in rep["spawned"]) else "started ") +
                    "; ".join(f"{s['name']} ({s['why']})" + (f" on {s['host']}" if s.get("host") and s["host"] != rep.get("host") else "")
                              for s in rep["spawned"]))
    if rep["paused"]:
        bits.append("paused: " + "; ".join(rep["paused"][:2]))
    if rep["errors"]:
        bits.append("errors: " + "; ".join(rep["errors"][:3]))
    return f"{t.strftime('%H:%M') if t else rep['t']} " + ("; ".join(bits) if bits else "nothing to start")


class RunLock:
    """Held for the heartbeat's lifetime, so only one runs per lab."""

    def __init__(self, lab):
        self.path = lab.state / ".run.lock"
        self.fh = None

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.fh = open(self.path, "a+")
        try:
            fcntl.flock(self.fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.fh.close()
            st = read_json(self.path.parent / "run.json", {}) or {}
            die(f"a heartbeat is already running for this lab (pid {st.get('pid', '?')}, since {st.get('started', '?')[:16]})")
        return self

    def __exit__(self, *exc):
        try:
            fcntl.flock(self.fh, fcntl.LOCK_UN)
        finally:
            self.fh.close()


def _live_pids(lab, host=""):
    from .hosts import normalize
    from .ops import _load_agents
    return [(a["pid"], a.get("session_id", "")) for a in _load_agents(lab) if _live(a) and a.get("pid")
            and (not host or normalize(a.get("host") or "claude") == host)]


_last_look = [0.0]


def _at_the_limit(lab, every=20):
    """Between beats: whether live agents have reached the point where they must stop. Looks every 20 seconds."""
    if time.time() - _last_look[0] < every:
        return False
    _last_look[0] = time.time()
    from . import limits
    from .model import Lab
    try:
        limits.collect(lab)
        return limits.check(lab, settings(Lab(lab.root)))["halt"]
    except Exception:  # an odd log line must not end the heartbeat
        return False


def _one_ended(pids):
    from .ops import _alive
    return any(not _alive(p, sid) for p, sid in pids)


def _time_up(lab, dry_run=False, say=print):
    """At the end of a run's own budget: stop the live agents, which start again at the next run. True when it is up."""
    from .ops import _load_agents, stop_agent
    budget = settings(lab).get("budget") or {}
    t = parse_time(budget.get("until"))
    if not t or now() < t:
        return False
    if not dry_run:
        for a in _load_agents(lab):
            if _live(a):
                try:
                    stop_agent(lab, a["name"], why="stopped by the heartbeat: the run's time is up", limit=True)
                except LabError:
                    pass
    say(f"the run's {budget.get('hours', 0):g} hours are up: live agents stopped")
    return True


def run(lab, every=None, once=False, dry_run=False, beats=None, say=print, hours=None, agents=None, pause_at=None,
        weekly_pause_at=None):
    """The loop. hours, agents, pause_at and weekly_pause_at are this run's own budget, over lab.json's run settings."""
    if lab.supervised:
        from .codex import plan
        return plan(lab, dry_run, say)
    cfg = settings(lab)
    every = float(every or cfg["every_minutes"])
    budget = {k: v for k, v in (("hours", hours), ("max_live", agents), ("usage_pause_at", pause_at),
                                ("weekly_pause_at", weekly_pause_at)) if v is not None}
    for k, v in budget.items():
        if v < 0 or (k.endswith("pause_at") and v > 100):
            die(f"--{k.replace('_', '-')} is a number from 0" + (" to 100" if k.endswith("pause_at") else ""))
    if hours is None and not once:
        budget["hours"] = float(cfg.get("hours") or 0)
    if agents is None:
        budget["max_live"] = int(cfg.get("agents") or 0)
    budget = {k: v for k, v in budget.items() if v or k not in ("hours", "max_live")}  # 0: no limit
    with RunLock(lab):
        saved = os.environ.get("LAB_AGENT")
        os.environ["LAB_AGENT"] = "heartbeat"  # events say the heartbeat did it; it still acts as the researcher
        old_term = None
        if not once:
            try:  # `kill` stops it as cleanly as Ctrl-C
                old_term = signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
            except ValueError:
                old_term = None
        try:
            if not dry_run:
                st = load_state(lab)
                st.update(pid=os.getpid(), started=iso(), state="running", every=every)
                st.pop("budget", None)
                if budget:
                    if budget.get("hours"):
                        budget["until"] = iso(now() + dt.timedelta(hours=float(budget["hours"])))
                    st["budget"] = dict(budget, pid=os.getpid())
                write_json(run_path(lab), st)
            n = 0
            say(f"heartbeat: every {every:g} minutes{' (dry run: starts nothing, applies nothing)' if dry_run else ''}. Ctrl-C stops it; "
                f"live agents keep running." + (" This run: " + ", ".join(
                    f"{budget['hours']:g} hours" if k == "hours" else f"at most {v:g} agents" if k == "max_live" else
                    f"pause at {v:g}% of the {'weekly' if k.startswith('weekly') else '5-hour'} limit"
                    for k, v in budget.items() if k != "until") + "." if budget else ""))
            while True:
                if not dry_run and _time_up(lab, say=say):
                    break
                rep = beat(lab, dry_run=dry_run)
                n += 1
                say(summary_line(rep))
                for s in rep["skipped"][:6]:
                    say(f"  held back: {s}")
                if once or (beats and n >= beats):
                    break
                nxt = time.time() + every * 60
                held = rep.get("limit")
                if held and parse_time(held["resumes"]):  # the first beat after the reset, not up to a whole interval later
                    nxt = min(nxt, max(time.time() + MIN_BEAT_SECONDS, parse_time(held["resumes"]).timestamp() + 15))
                if not dry_run:
                    st = load_state(lab)
                    st["next_beat"] = iso(dt.datetime.fromtimestamp(nxt, dt.timezone.utc).replace(microsecond=0))
                    write_json(run_path(lab), st)
                started, live, claude_live = time.time(), _live_pids(lab), _live_pids(lab, "claude")
                while time.time() < nxt:
                    time.sleep(min(5.0, max(0.0, nxt - time.time()), MIN_BEAT_SECONDS))
                    if not rep.get("outage") and time.time() - started >= MIN_BEAT_SECONDS and _one_ended(live):
                        break  # its turn is over: whoever goes next needn't wait for the clock
                    if claude_live and not dry_run and _at_the_limit(lab):
                        break  # a beat stops them
                    if not dry_run and (settings(lab).get("budget") or {}).get("until", "~") <= iso():
                        break  # the run's time is up
        except KeyboardInterrupt:
            say("heartbeat stopped")
        finally:
            if old_term is not None:
                signal.signal(signal.SIGTERM, old_term)
            if saved is None:
                os.environ.pop("LAB_AGENT", None)
            else:
                os.environ["LAB_AGENT"] = saved
            if not dry_run:
                st = load_state(lab)
                st.update(state="stopped", stopped=iso(), next_beat="")
                st.pop("budget", None)
                write_json(run_path(lab), st)
    return 0
