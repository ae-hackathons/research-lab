"""The effort meter: how much work an experiment has taken since anything about it last settled (docs/10).

Settled means a step's outcome came in, a hypothesis was judged, a verdict was written, a review of it closed, or the
experiment changed state. Notes and facts along the way don't count: a runner grinding on one approach writes plenty of
those. Effort is runner sessions and their hours since then. With no heartbeat (a supervised or interactive session),
hours are the runner's active time: the gaps between its own records, counting only gaps of ACTIVE_GAP_HOURS or less,
so waiting on a job or on the researcher is never effort.

Past the home's `reroute` budget the experiment is a dead end: no runner starts on it until someone reroutes it. The
decider (or the director, or the researcher) sharpens, repairs or pivots it once, which starts the count again, or ends
it: park or drop, whose --next files the next approach as a hunch. Past the budget a second time, it must end.
"""

from __future__ import annotations

import hashlib

from .util import file_lock, iso, parse_time, read_json, read_jsonl, write_json

WORKING = ("idea", "designed", "registered", "running")
REROUTES = ("repair", "sharpen", "pivot")  # for an experiment a pivot changes its approach; it keeps running
ENDS = ("park", "drop")
ACTIVE_GAP_HOURS = 1 / 3  # a longer gap between a runner's records is waiting, not work


def budget(home):
    b = home.settings.get("reroute") or {}
    return {"sessions": float(b.get("sessions") or 0), "hours": float(b.get("hours") or 0)}


def mark(card):
    """Changes only when something about the experiment settles."""
    parts = [card.get("state", ""), card.get("verdict", ""),
             "".join((s.get("outcome") or "pending")[:2] for s in card.get("ladder", [])),
             ",".join(str(h.get("status")) for h in card.get("hypotheses", []) if h.get("status") not in ("draft", "registered", "running"))]
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:12]


def reviews_closed(events, eid):
    """Closed reviews of the experiment (its design, its result, its jobs): each is a ruling, so it settles something."""
    return sum(1 for e in events if e.get("kind") == "Review" and e.get("target") == eid and " closed: " in e.get("text", ""))


def active_hours(times):
    """Hours of work in a run of record times: the gaps between them, leaving out any gap long enough to be a wait."""
    ts = sorted(times)
    return sum(g for g in (_hours(a, b) for a, b in zip(ts, ts[1:])) if g <= ACTIVE_GAP_HOURS)


def path(home):
    return home.state_dir / "progress.json"


def _hours(a, b):
    ta, tb = parse_time(a), parse_time(b)
    return max(0.0, (tb - ta).total_seconds() / 3600) if ta and tb else 0.0


def meter(home, cards, agents, ledger, events, judgements, moves=()):
    """{experiment: {since, sessions, hours, over, level, over_at, budget}} for the unfinished experiments. A reroute is a
    sharpen or repair, judged by the decider or made as a move, after the experiment first went past its budget.

    The count starts again when something settles or a reroute is seen. The runner's sessions that exist at that moment
    are set aside by id, so a session counts on one side only, however close in time the two are."""
    b = budget(home)
    t = iso()
    p = path(home)
    out = {}
    with file_lock(p):
        saved = read_json(p, {}) or {}
        changed = False
        for c in cards:
            eid = c["id"]
            if c.get("state") not in WORKING:
                if eid in saved:
                    del saved[eid]
                    changed = True
                continue
            name = f"runner-{eid}"
            rows = [r for r in ledger if r.get("kind") == "agent" and r.get("agent") == name]
            live = [a for a in agents if a.get("name") == name and a.get("state") in ("running", "idle")]
            now_ids = sorted({r.get("session", "") for r in rows} | {a.get("session_id", "") for a in live})
            fp = f"{mark(c)}r{reviews_closed(events, eid)}"
            rec = saved.get(eid)
            if not rec or rec.get("fp") != fp:
                rec = {"fp": fp, "since": t, "from": t, "done": now_ids}
                saved[eid] = rec
                changed = True
            first = rec.get("first_over", "")
            acts = [j for j in judgements if j.get("target") == eid and not j.get("overruled")] + \
                   [m for m in moves if m.get("target") == eid]
            rounds = sorted({x["time"] for x in acts if first and x.get("move") in REROUTES and x.get("time", "") >= first})
            if len(rounds) > int(rec.get("rounds") or 0):  # rerouted since the last look: count afresh
                rec.update(rounds=len(rounds), done=now_ids, **{"from": t})
                changed = True
            done = set(rec.get("done") or [])
            sessions, hours = 0, 0.0
            for r in rows:
                if r.get("session", "") not in done and not r.get("cut_short"):
                    sessions += 1
                    hours += float(r.get("hours") or 0)
            for a in live:
                if a.get("session_id", "") not in done:
                    sessions += 1
                    hours += _hours(a.get("started"), t)
            own = [e["t"] for e in events if e.get("by") == name and e.get("t", "") > rec["from"]]
            if len(own) >= 2:  # a chat taking the runner's role has no sessions here: its records show its active time
                hours = max(hours, active_hours(own))
            over = bool((b["sessions"] and sessions >= b["sessions"]) or (b["hours"] and hours >= b["hours"]))
            if over and not rec.get("over_at", "") >= rec["from"]:
                rec["over_at"] = t
                rec.setdefault("first_over", t)
                changed = True
            out[eid] = {"since": rec["since"], "counting_from": rec["from"], "sessions": sessions, "hours": round(hours, 2),
                        "over": over, "level": (2 if rounds else 1) if over else 0, "rounds": len(rounds),
                        "over_at": rec.get("over_at", "") if over else "", "budget": b}
        if changed:
            write_json(p, saved)
    return out


def describe(m):
    """"3 runner sessions, 4.2 hours" for the effort since something last settled."""
    s = int(m.get("sessions") or 0)
    return f"{s} runner session{'s' if s != 1 else ''}, {m.get('hours', 0):.1f} hours"


def for_home(home, cards=None, agents=None):
    """The meter, reading what it needs (for callers outside the compiler)."""
    from .decider import judgements
    from .model import all_cards
    from .spend import ledger_path
    cards = all_cards(home) if cards is None else cards
    if agents is None:
        agents = [a for a in (read_json(home.lab.state / "agents.json", {}) or {}).get("agents", []) if a.get("home") == home.id]
    from .model import moves
    ev = [e for e in home.lab.events() if e.get("home") == home.id]
    return meter(home, cards, agents, read_jsonl(ledger_path(home.lab)), ev, judgements(home), moves(home))
