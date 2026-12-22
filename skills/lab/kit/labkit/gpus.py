"""GPUs the researcher's account has asked for, and how many of them are running, on each cluster (docs/08).

A cluster's job list covers the whole account, so this counts the researcher's own jobs as well as the lab's. Requested is
every GPU a job in the list asks for, running or waiting; running is the part Slurm has handed out. Neither says how hard a
GPU works. Each poll writes what it saw to state/gpus.json: the jobs now, and the counts over time as spans, from which the
GPU-hours and peaks of a day are computed.
"""

from __future__ import annotations

import datetime as dt
import re

from .util import file_lock, iso, now, parse_time, read_json, write_json

KEEP_DAYS = 30
GAP_MINUTES = 30  # a longer silence than this between two polls is not counted: nobody was looking
DOWN = "==DOWN=="
FIELDS = "JobArrayID:|,State:|,TimeUsed:|,tres-alloc:|,Reason:|,Name:|"  # tres-alloc: what a waiting job asks for, too
HOLDING = ("RUNNING", "COMPLETING")


def path(lab):
    return lab.state / "gpus.json"


def squeue(user):
    """The account's live jobs, one line per array task. DOWN on its own line: Slurm didn't answer, which isn't no jobs."""
    return f"squeue -u {user} -h -r -O '{FIELDS}' || echo {DOWN}"


def parse(text):
    """The job list as rows, or None when it can't be trusted."""
    from .ops import gres_gpus
    rows = []
    for line in text.splitlines():
        if line.strip() == DOWN:
            return None
        f = line.strip().split("|", 5)
        if len(f) == 6:
            jid, state, elapsed, tres, reason, name = f
            rows.append({"id": jid, "name": name.rstrip("|").strip(), "state": state, "elapsed": elapsed, "gpus": gres_gpus(tres),
                         "reason": "" if reason in ("None", "(null)") else reason})
    return rows


def _owner(job, lab_jobs, homes):
    """"<home>:E005" for a job from the lab's queue, or one run by hand under the lab's job name; else "outside"."""
    j = lab_jobs.get(job["id"].split("_")[0])
    if j:
        return f"{j.get('home', '')}:{j.get('exp', '')}"
    m = re.match(r"(.+)-(E[0-9]{3,})-s[^-]*$", job.get("name", ""))
    return f"{m.group(1)}:{m.group(2)}" if m and m.group(1) in homes else "outside"


def record(lab, cluster, rows, lab_jobs=(), error=""):
    """Write one look at a cluster. `rows` is None when it didn't answer: what was seen last stays, marked as old."""
    t = iso()
    with file_lock(path(lab)):
        d = read_json(path(lab), {}) or {}
        cl = d.setdefault("clusters", {}).setdefault(cluster, {"seen": "", "jobs": []})
        cl["error"] = "" if rows is not None else (error or "no answer")[:200]
        if rows is not None:
            mine, homes = {str(j.get("slurm") or j["id"]): j for j in lab_jobs if j.get("cluster") == cluster}, set(lab.home_ids())
            jobs = [dict(r, who=_owner(r, mine, homes)) for r in rows if r["gpus"]]
            use = {}
            for j in jobs:
                u = use.setdefault(j["who"], [0, 0])
                u[0] += j["gpus"]
                u[1] += j["gpus"] if j["state"] in HOLDING else 0
            cl["seen"], cl["jobs"] = t, jobs
            spans = d.setdefault("spans", [])
            last = next((s for s in reversed(spans) if s["cluster"] == cluster), None)
            fresh = last and parse_time(t) - parse_time(last["to"]) <= dt.timedelta(minutes=GAP_MINUTES)
            if fresh:
                last["to"] = t  # what was seen last held until now
            if not fresh or last["use"] != use:
                spans.append({"cluster": cluster, "from": t, "to": t, "use": use})
            old = iso(now() - dt.timedelta(days=KEEP_DAYS))
            d["spans"] = [s for s in spans if s["to"] >= old]
        write_json(path(lab), d)


def _days(spans, days):
    """GPU-hours run, by whom, and the most GPUs requested and running at once, for each UTC day with a look in it."""
    out = []
    for i in range(days):
        start = now().replace(hour=0, minute=0, second=0) - dt.timedelta(days=i)
        end, hours, steps = start + dt.timedelta(days=1), {}, []
        for s in spans:
            a, b = max(parse_time(s["from"]), start), min(parse_time(s["to"]), end)
            if a > b or a == end:
                continue
            req, run = (sum(u[k] for u in s["use"].values()) for k in (0, 1))
            # a span's end sorts before another's start; a single look still counts for the peak
            steps += [(a, 1, req, run), (max(b, a + dt.timedelta(seconds=1)), 0, -req, -run)]
            for who, u in s["use"].items():
                hours[who] = hours.get(who, 0.0) + u[1] * (b - a).total_seconds() / 3600
        if not steps:
            continue
        req = run = top_req = top_run = 0
        for _, _, a, b in sorted(steps):
            req, run = req + a, run + b
            top_req, top_run = max(top_req, req), max(top_run, run)
        out.append({"day": iso(start)[:10], "hours": {k: round(v, 2) for k, v in sorted(hours.items()) if round(v, 2)},
                    "peak_requested": top_req, "peak_running": top_run})
    return out


def report(lab, days=14):
    """What `lab usage` and the Usage page show: each cluster now, and each day."""
    cfg = lab.config.get("compute") or {}
    from .ops import _clusters
    d, clusters = read_json(path(lab), {}) or {}, _clusters(lab)
    from .jobs import local_on, max_gpus
    names = list(clusters) + (["local"] if local_on(lab) else [])
    now_ = []
    for name in names:
        c = (d.get("clusters") or {}).get(name) or {}
        jobs = c.get("jobs", [])
        now_.append({"cluster": name, "seen": c.get("seen", ""), "error": c.get("error", ""),
                     "requested": sum(j["gpus"] for j in jobs), "running": sum(j["gpus"] for j in jobs if j["state"] in HOLDING),
                     "cap": int((clusters.get(name) or cfg.get("local") or {}).get("cap" if name in clusters else "gpus") or 0),
                     "watched_only": name in clusters and not takes_jobs(clusters[name]), "jobs": jobs})
    return {"max_gpus": max_gpus(lab), "local_on": local_on(lab), "clusters": now_, "requested": sum(c["requested"] for c in now_), "running": sum(c["running"] for c in now_),
            "days": _days(d.get("spans", []), days)}


def takes_jobs(cluster):
    """False for a cluster the lab only watches: `"submit": false` in lab.json's compute.clusters.<name>."""
    return cluster.get("submit", True) is not False
