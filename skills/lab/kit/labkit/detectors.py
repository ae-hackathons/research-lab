"""Computed detectors (docs/10): deterministic rules over the records that raise signals with stable ids.

Judged detectors (scope drift in prose, duplicates by meaning) need a model; the steward raises those with
`lab.py signal raise --judged`. Every threshold here is a default that `home.json` `detectors` can change.
"""

from __future__ import annotations

import math

from .model import fold, load_knowledge
from .util import file_lock, hours_since, iso, jaccard, parse_time, read_json, read_jsonl, tokens, write_json, now

DEFAULTS = {
    "floor-ceiling": {"margin": 0.05},
    "control-explains": {"share": 0.5},
    "value-ties": {"share": 0.2},
    "flat-steps": {"n": 2},
    "no-transfer": {"k": 2},
    "amendment-storm": {},
    "duplicate-work": {"overlap": 0.65},
    "known-fail": {"overlap": 0.35},
    "attribution": {"share": 0.5},
    "lease-expired": {},
    "idle-with-jobs": {"hours": 1},
    "job-stuck": {"factor": 3, "min_hours": 6},
    "budget-burn": {"tolerance": 0.0},
    "stale-record": {"minutes": 30},
}
SEVERITY_ORDER = {"bad": 0, "warn": 1, "info": 2}
REGISTRY = {}


def detector(name, kind="computed"):
    def wrap(fn):
        REGISTRY[name] = fn
        fn.detector, fn.kind = name, kind
        return fn
    return wrap


def cfg(ctx, name):
    d = dict(DEFAULTS.get(name, {}))
    d.update((ctx["home"].settings.get("detectors") or {}).get(name) or {})
    return d


def sig(name, severity, target, title, move, evidence=(), narrative="", claims=(), key="", confidence=1.0):
    return {"detector": name, "severity": severity, "target": target, "title": " ".join(str(title).split()[:12]),
            "suggested_move": move, "evidence": list(evidence), "narrative": narrative, "claims": list(claims),
            "kind": "computed", "confidence": confidence, "key": f"{name}|{target}|{key}"}


def _open(card):
    return card.get("state") in ("idea", "designed", "registered", "running", "paused")


def _facts(ctx, card):
    return ctx["facts"].get(card["id"], {})


def _cur(f):
    return f["versions"][-1] if f and f.get("versions") else None


# ---------------------------------------------------------------- flawed experiment

@detector("validity-failed")
def d_validity(ctx):
    for c in ctx["cards"]:
        for name, v in (c.get("validity") or {}).items():
            if v.get("result") == "fail" and c.get("state") not in ("dropped",) and c.get("verdict") != "INCONCLUSIVE":
                yield sig("validity-failed", "bad", c["id"], f"Validity check {name} failed", "repair",
                          [f"{c['id']} validity {name}: {v.get('note', '')}"], c.get("narrative", ""), key=name)


@detector("floor-ceiling")
def d_floor(ctx):
    m = float(cfg(ctx, "floor-ceiling")["margin"])
    for c in ctx["cards"]:
        if not _open(c) and c.get("state") != "done":
            continue
        for name, f in _facts(ctx, c).items():
            v = _cur(f)
            if v and v.get("bounds") and isinstance(v.get("value"), (int, float)):
                lo, hi = v["bounds"]
                span = (hi - lo) or 1
                if (v["value"] - lo) / span <= m or (hi - v["value"]) / span <= m:
                    yield sig("floor-ceiling", "warn", c["id"], f"{name} sits at its bound", "repair",
                              [f"{c['id']}:{name} = {v['value']} in [{lo}, {hi}]"], c.get("narrative", ""), key=name)


@detector("control-explains")
def d_control(ctx):
    share = float(cfg(ctx, "control-explains")["share"])
    for c in ctx["cards"]:
        t = ctx["templates"].get(c.get("template"), {})
        names = (t.get("detect") or {}).get("control_explains")
        if not names:
            continue
        facts = _facts(ctx, c)
        eff, ctl = _cur(facts.get(names.get("effect"))), _cur(facts.get(names.get("control")))
        if not (eff and ctl) or not all(isinstance(x.get("value"), (int, float)) for x in (eff, ctl)):
            continue
        e, k = eff["value"], ctl["value"]
        within = eff.get("ci") and eff["ci"][0] <= k <= eff["ci"][1]
        if (e and abs(k) >= share * abs(e) and (k * e) > 0) or within:
            yield sig("control-explains", "warn", c["id"], "The control explains much of the effect", "sharpen",
                      [f"{c['id']}:{names['control']} = {k}", f"{c['id']}:{names['effect']} = {e}"], c.get("narrative", ""))


@detector("underpowered")
def d_underpowered(ctx):
    for c in ctx["cards"]:
        if c.get("state") not in ("running", "done", "registered"):
            continue
        facts = _facts(ctx, c)
        for h in c.get("hypotheses", []):
            if h.get("effect") is None:
                continue
            for name in h.get("evidence") or []:
                v = _cur(facts.get(name))
                if v and v.get("ci"):
                    half = (v["ci"][1] - v["ci"][0]) / 2
                    if half > abs(float(h["effect"])):
                        yield sig("underpowered", "warn", c["id"], f"{h['id']}: interval wider than the registered effect",
                                  "repair", [f"{c['id']}:{name} half-width {half:.3g} > effect {h['effect']}"],
                                  c.get("narrative", ""), [h.get("claim")] if h.get("claim") else [], key=h["id"])
        for name, f in facts.items():
            v = _cur(f)
            vals = (v or {}).get("values") or []
            if (v or {}).get("before_registration"):
                continue  # an anchor from earlier work, not this experiment's result
            if len(vals) >= 2 and any(x > 0 for x in vals) and any(x < 0 for x in vals) and (v or {}).get("seeds"):
                yield sig("underpowered", "warn", c["id"], f"Seeds disagree in sign on {name}", "repair",
                          [f"{c['id']}:{name} values {vals}"], c.get("narrative", ""), key=name)


@detector("value-ties")
def d_ties(ctx):
    share = float(cfg(ctx, "value-ties")["share"])
    for c in ctx["cards"]:
        for name, f in _facts(ctx, c).items():
            vals = (_cur(f) or {}).get("values") or []
            if len(vals) >= 10:
                top = max(vals.count(x) for x in set(vals))
                if top / len(vals) > share:
                    yield sig("value-ties", "warn", c["id"], f"{name}: {top} of {len(vals)} values identical", "repair",
                              [f"{c['id']}:{name}"], c.get("narrative", ""), key=name)


@detector("post-hoc")
def d_posthoc(ctx):
    for c in ctx["cards"]:
        ph = [h["id"] for h in c.get("hypotheses", []) if h.get("post_hoc")]
        if ph:
            yield sig("post-hoc", "info", c["id"], f"{', '.join(ph)} judged without registration", "continue",
                      [f"{c['id']}.{x} post hoc" for x in ph], c.get("narrative", ""), key=",".join(ph))
        early = [n for n, f in _facts(ctx, c).items() if any(v.get("before_registration") for v in f.get("versions", []))]
        cited = {x for h in c.get("hypotheses", []) if h.get("registered_at") for x in h.get("evidence") or []}
        early = [n for n in early if n in cited]  # anchors and design inputs are fine; a registered test resting on one isn't
        if early and c.get("registered"):
            yield sig("post-hoc", "warn", c["id"], "A registered hypothesis rests on results from before registration", "continue",
                      [f"{c['id']}:{n}" for n in early], c.get("narrative", ""), key="early")


@detector("amendment-storm")
def d_amend(ctx):
    lim = int(ctx["home"].settings["limits"]["amendments"])
    for c in ctx["cards"]:
        if int(c.get("amendments") or 0) > lim and _open(c):
            yield sig("amendment-storm", "warn", c["id"], f"{c['amendments']} amendments: split it", "repair",
                      [f"{c['id']} amendments {c['amendments']} > {lim}"], c.get("narrative", ""))


@detector("hypothesis-sprawl")
def d_sprawl(ctx):
    lim = int(ctx["home"].settings["limits"]["hypotheses_per_experiment"])
    for c in ctx["cards"]:
        act = [h for h in c.get("hypotheses", []) if h.get("status") not in ("dropped", "superseded")]
        if len(act) > lim and _open(c):
            yield sig("hypothesis-sprawl", "warn", c["id"], f"{len(act)} hypotheses, over the limit of {lim}", "repair",
                      [], c.get("narrative", ""))


# ---------------------------------------------------------------- dead ends

@detector("kill-met")
def d_kill(ctx):
    for c in ctx["cards"]:
        if c.get("kill_met") and _open(c):
            yield sig("kill-met", "bad", c["id"], "The registered kill criterion is met", "drop",
                      [f"{c['id']} kill: {c.get('kill', '')}"], c.get("narrative", ""))


@detector("flat-steps")
def d_flat(ctx):
    n = int(cfg(ctx, "flat-steps")["n"])
    for c in ctx["cards"]:
        if not _open(c):
            continue
        outs = [s.get("outcome") for s in c.get("ladder", []) if s.get("outcome") not in ("pending", "skipped")]
        run = 0
        for o in reversed(outs):
            if o == "flat":
                run += 1
            else:
                break
        if run >= n:
            sharpened = any(m.get("move") == "sharpen" and m.get("target") in [c["id"]] + list(c.get("depends_on", []))
                            for m in ctx["moves"])
            second = sharpened or any(
                m.get("move") == "sharpen" and m.get("target") in c.get("depends_on", []) for m in ctx["moves"])
            yield sig("flat-steps", "bad" if second else "warn", c["id"],
                      f"{run} flat steps in a row" + (", second time on this line" if second else ""),
                      "drop" if second else "sharpen", [f"{c['id']} ladder: {', '.join(outs)}"], c.get("narrative", ""),
                      key="second" if second else "first")


@detector("shrinking-effect")
def d_shrink(ctx):
    for c in ctx["cards"]:
        for name, f in _facts(ctx, c).items():
            vs = [v for v in f.get("versions", []) if isinstance(v.get("value"), (int, float))]
            if len(vs) >= 3:
                mags = [abs(v["value"]) for v in vs[-3:]]
                last = vs[-1]
                if mags[0] > mags[1] > mags[2] and last.get("ci") and last["ci"][0] <= 0 <= last["ci"][1]:
                    yield sig("shrinking-effect", "warn", c["id"], f"{name} shrinks with each replication", "narrow",
                              [f"{c['id']}:{name} " + " → ".join(str(v["value"]) for v in vs[-3:])], c.get("narrative", ""), key=name)


@detector("no-transfer")
def d_transfer(ctx):
    k = int(cfg(ctx, "no-transfer")["k"])
    by_claim = {}
    for c in ctx["cards"]:
        if c.get("template") == "generalization" and c.get("state") == "done" and c.get("verdict") in ("NO-GO",):
            for ref in set(c.get("serves", []) + [h.get("claim") for h in c.get("hypotheses", []) if h.get("claim")]):
                by_claim.setdefault(ref, []).append(c["id"])
    for ref, ids in by_claim.items():
        if len(ids) >= k:
            yield sig("no-transfer", "warn", ref, f"{len(ids)} generalization attempts failed", "narrow", ids,
                      ref.split(".")[0], [ref])


@detector("thesis-refuted")
def d_refuted(ctx):
    for n in ctx["narratives"]:
        if n.get("state") != "active":
            continue
        st = ctx["status"][n["id"]]
        for c in n["claims"]:
            if c["role"] == "core" and not c.get("cut") and st["status"][c["id"]]["status"] in ("refuted",):
                yield sig("thesis-refuted", "bad", f"{n['id']}.{c['id']}", f"Core claim {c['id']} is refuted", "narrow",
                          [e["hyp"] for e in st["status"][c["id"]]["evidence"] if e["direction"] == "against"],
                          n["id"], [f"{n['id']}.{c['id']}"])


@detector("known-fail")
def d_known(ctx):
    ov = float(cfg(ctx, "known-fail")["overlap"])
    fails = [k for k in ctx["knowledge"] if k["kind"] == "fails"]
    for c in ctx["cards"]:
        if c.get("state") not in ("idea", "designed") or c.get("new_angle"):
            continue
        text = tokens(" ".join([c.get("question", ""), c.get("design", ""), c.get("title", "")]))
        for k in fails:
            if set(k.get("exps") or []) & {c["id"]}:
                continue
            if jaccard(text, tokens(k["claim"] + " " + k.get("evidence", ""))) >= ov:
                yield sig("known-fail", "warn", c["id"], f"Looks like {k['id']}, which failed", "sharpen",
                          [f"{k['id']}: {k['claim'][:80]}"], c.get("narrative", ""), key=k["id"])


@detector("diminishing-returns")
def d_diminish(ctx):
    for n in ctx["narratives"]:
        h = ctx["health"].get(n["id"]) or {}
        mine = [c for c in ctx["cards"] if c.get("narrative") == n["id"] and c.get("state") in ("done", "dropped")]
        last3 = sorted(mine, key=lambda c: c.get("done_at") or c.get("created", ""))[-3:]
        gpu = sum(float((c.get("spent") or {}).get("gpu_hours") or 0) for c in last3)
        if len(last3) == 3 and gpu > 0 and not h.get("moved_recently"):
            yield sig("diminishing-returns", "info", n["id"], f"{gpu:.0f} GPU-hours, no claim moved", "narrow",
                      [c["id"] for c in last3], n["id"])


# ---------------------------------------------------------------- drift

@detector("orphan")
def d_orphan(ctx):
    for c in ctx["cards"]:
        if not _open(c):
            continue
        if not c.get("narrative") and not c.get("pool"):
            yield sig("orphan", "warn", c["id"], "No narrative and not in the pool", "continue", [], "")
        if c.get("narrative"):
            loose = [h["id"] for h in c.get("hypotheses", []) if not h.get("claim") and h.get("status") not in ("dropped", "superseded")
                     and not h.get("exploratory")]
            if loose:
                yield sig("orphan", "info", c["id"], f"{', '.join(loose)} name no claim", "continue", [], c["narrative"],
                          key=",".join(loose))


@detector("exploration-expired")
def d_expired(ctx):
    for c in ctx["cards"]:
        if c.get("pool") and _open(c) and c.get("explore_deadline"):
            t = parse_time(c["explore_deadline"])
            if t and t < now():
                yield sig("exploration-expired", "warn", c["id"], "Exploration time is up: graduate or close", "drop",
                          [f"deadline {c['explore_deadline']}"], "")


@detector("narrative-stall")
def d_stall(ctx):
    for n in ctx["narratives"]:
        h = ctx["health"].get(n["id"]) or {}
        if h.get("health") == "stalled":
            yield sig("narrative-stall", "warn", n["id"], f"No claim moved in {h.get('days', 0)} days", "narrow",
                      [f"last change {h.get('last_change', '')[:10]}"], n["id"], key=str(h.get("last_change", ""))[:10])


@detector("objective-drift")
def d_objective(ctx):
    v = ctx["home"].objective_version
    stale = [n["id"] for n in ctx["narratives"] if n.get("state") in ("seed", "active", "paused")
             and int(n.get("rescored_version", n.get("objective_version", 0)) or 0) < v]
    if stale:
        yield sig("objective-drift", "info", ctx["home"].id, f"{len(stale)} narratives predate objective v{v}", "continue",
                  stale, "", key=str(v))


@detector("contradiction")
def d_contra(ctx):
    for x in ctx["connections"]:
        if x.get("type") != "contradicts" or x.get("state") == "resolved":
            continue
        a, b = x.get("a", ""), x.get("b", "")
        sa, sb = ctx["claim_status"].get(a), ctx["claim_status"].get(b)
        if sa == "supported" and sb == "supported":
            yield sig("contradiction", "warn", x["id"], f"{a} and {b} are both supported but contradict", "continue",
                      [a, b], a.split(".")[0], [a, b])


@detector("duplicate-work")
def d_dup(ctx):
    ov = float(cfg(ctx, "duplicate-work")["overlap"])
    live = [c for c in ctx["cards"] if _open(c)]
    for i, a in enumerate(live):
        ta = tokens(a.get("question", "") + " " + a.get("design", ""))
        if len(ta) < 4:
            continue
        ca = set(a.get("serves", []) + [h.get("claim") for h in a.get("hypotheses", []) if h.get("claim")])
        for b in live[i + 1:]:
            cb = set(b.get("serves", []) + [h.get("claim") for h in b.get("hypotheses", []) if h.get("claim")])
            if ca & cb and jaccard(ta, tokens(b.get("question", "") + " " + b.get("design", ""))) >= ov:
                yield sig("duplicate-work", "warn", a["id"], f"{a['id']} and {b['id']} look like the same test", "merge",
                          [a["id"], b["id"]], a.get("narrative", ""), sorted(ca & cb), key=b["id"])


@detector("directive-violation")
def d_directive(ctx):
    from .policy import directive_violations
    for c in ctx["cards"]:
        if _open(c):
            for v in directive_violations(ctx["home"], card=c):
                yield sig("directive-violation", "bad", c["id"], "A plan breaks an active directive", "continue", [v],
                          c.get("narrative", ""), key=v.split(" ")[0])


@detector("attribution")
def d_attr(ctx):
    from .paper import attribution
    for n in ctx["narratives"]:
        if ctx["status"][n["id"]]["stage"] in ("converging", "standing"):
            a = attribution(ctx["home"], n, ctx["cards"])
            if a["external_share"] > float(cfg(ctx, "attribution")["share"]) or a["uncited"]:
                yield sig("attribution", "warn", n["id"], f"{int(a['external_share'] * 100)}% of core evidence is external",
                          "continue", a["uncited"], n["id"])


@detector("budget-burn")
def d_budget(ctx):
    tol = float(cfg(ctx, "budget-burn")["tolerance"])
    by_narr = (ctx.get("spend") or {}).get("by_narrative") or {}
    for n in ctx["narratives"]:
        if n.get("state") != "active":
            continue
        b = (n.get("budget") or {}).get("gpu_hours") or 0
        spent = ctx["spent"].get(n["id"], 0.0)
        if b and spent > b * (1 + tol):
            yield sig("budget-burn", "warn", n["id"], f"{spent:.0f} of {b} GPU-hours spent", "continue",
                      [f"{n['id']} spent {spent:.1f} GPU-h"], n["id"], key=str(int(spent // max(b * 0.25, 1))))
        nsp = by_narr.get(n["id"]) or {}
        for k, unit in (("tokens", "tokens"), ("agent_hours", "agent-hours")):
            cap = float((n.get("budget") or {}).get(k) or 0)
            used = float(nsp.get(k) or 0)
            if cap and used > cap * (1 + tol):
                shown = f"{used / 1e6:.1f}M of {cap / 1e6:.1f}M" if k == "tokens" else f"{used:.0f} of {cap:g}"
                yield sig("budget-burn", "warn", n["id"], f"{shown} {unit} spent", "continue",
                          [f"{n['id']} spent {shown} {unit}"], n["id"], key=f"{k}-{int(used // max(cap * 0.25, 1))}")
    hb = float((ctx["home"].settings.get("budget") or {}).get("gpu_hours_per_week") or 0)
    week = ctx.get("gpu_hours_week", 0.0)
    if hb and week > hb:
        yield sig("budget-burn", "bad", ctx["home"].id, f"{week:.0f} of {hb:.0f} weekly GPU-hours used", "continue", [], "",
                  key=iso()[:10])
    today = (ctx.get("spend") or {}).get("today") or {}
    ht = float((ctx["home"].settings.get("budget") or {}).get("tokens_per_day") or 0)
    if ht and float(today.get("tokens") or 0) >= ht:
        yield sig("budget-burn", "bad", ctx["home"].id, f"{today['tokens'] / 1e6:.1f}M of {ht / 1e6:.1f}M tokens used today; "
                  f"no new agents start", "continue", [], "", key="tokens-" + iso()[:10])


# ---------------------------------------------------------------- operations

@detector("lease-expired")
def d_lease(ctx):
    for l in ctx["leases"]:
        if l.get("expired"):
            jobs = [j for j in ctx["jobs"] if j.get("exp") == l["target"] and j.get("state") in ("RUNNING", "PENDING", "HELD")]
            yield sig("lease-expired", "warn" if jobs else "info", l["target"], f"{l['agent']}'s lease expired",
                      "continue", [f"renewed {l.get('renewed', '')}"] + [j.get("id", "") for j in jobs], key=l.get("renewed", ""))


@detector("job-failed")
def d_jobfail(ctx):
    for j in ctx["jobs"]:
        if j.get("state") in ("FAILED", "TIMEOUT", "OUT_OF_MEMORY", "NODE_FAIL", "CANCELLED"):
            yield sig("job-failed", "warn", j.get("exp") or j.get("name", ""), f"Job {j.get('id')} {j['state'].lower()}",
                      "repair", [f"{j.get('cluster', '')} {j.get('name', '')}"], key=str(j.get("id")))


@detector("job-stuck")
def d_jobstuck(ctx):
    c = cfg(ctx, "job-stuck")
    for j in ctx["jobs"]:
        if j.get("state") == "PENDING" and j.get("submitted"):
            h = hours_since(j["submitted"])
            if h is not None and h > float(c["min_hours"]):
                yield sig("job-stuck", "info", j.get("exp") or j.get("name", ""), f"Job {j.get('id')} queued {h:.0f}h",
                          "continue", [j.get("reason", "")], key=str(j.get("id")))


@detector("over-cap")
def d_overcap(ctx):
    cap = int((ctx["home"].settings.get("budget") or {}).get("max_gpus_at_once") or 0)
    used = sum(int(j.get("gpus") or 0) for j in ctx["jobs"] if j.get("state") == "RUNNING" and j.get("home") == ctx["home"].id)
    if cap and used > cap:
        yield sig("over-cap", "bad", ctx["home"].id, f"{used} GPUs in use, cap {cap}", "continue", [], key=iso()[:13])


@detector("idle-with-jobs")
def d_idle(ctx):
    hrs = float(cfg(ctx, "idle-with-jobs")["hours"])
    for a in ctx["agents"]:
        if a.get("state") == "idle" and a.get("target"):
            idle = hours_since(a.get("last_active"))
            jobs = [j for j in ctx["jobs"] if j.get("exp") == a["target"] and j.get("state") in ("RUNNING", "PENDING")]
            if jobs and idle is not None and idle > hrs:
                yield sig("idle-with-jobs", "info", a["target"], f"{a['name']} idle {idle:.0f}h with jobs", "continue",
                          [j.get("id", "") for j in jobs], key=a.get("last_active", ""))


@detector("stale-record")
def d_stale(ctx):
    mins = float(cfg(ctx, "stale-record")["minutes"])
    for a in ctx["agents"]:
        if a.get("role") != "runner":  # only a runner writes results to a card; a critic or director just reads them
            continue
        tgt, last_write = a.get("target"), a.get("last_record_write") or a.get("started")
        last_result = a.get("last_result_seen")
        if tgt and last_result and last_write and (parse_time(last_result) - parse_time(last_write)).total_seconds() / 60 > mins:
            yield sig("stale-record", "warn", tgt, f"{a['name']} has results not on the card", "continue",
                      [f"result seen {last_result}"], key=last_result)


@detector("dead-end")
def d_deadend(ctx):
    """Effort past the home's reroute budget since anything about the experiment settled (progress.py)."""
    from .progress import describe
    for c in ctx["cards"]:
        m = (ctx.get("effort") or {}).get(c["id"])
        if not m or not m["over"]:
            continue
        second = m["level"] >= 2
        yield sig("dead-end", "bad", c["id"],
                  ("Past its reroute budget again after a reroute" if second else "Past its reroute budget with nothing settled"),
                  "drop" if second else "sharpen",
                  [f"{describe(m)} since {m['counting_from'][:16].replace('T', ' ')}", "budget: " +
                   ", ".join(f"{v:g} {k}" for k, v in m["budget"].items() if v)], c.get("narrative", ""),
                  key=f"{m['level']}:{m['over_at']}")


@detector("same-model-review")
def d_same_model(ctx):
    """A result passed review by the model that did the work, while the lab has another (hosts.py)."""
    from .hosts import installed
    if len(installed(ctx["home"].lab)) < 2:
        return
    for r in ctx["reviews"]:
        if r.get("kind") != "result" or r.get("verdict") != "pass" or r.get("independent") is not False:
            continue
        c = next((x for x in ctx["cards"] if x["id"] == r["target"]), {})
        yield sig("same-model-review", "warn", r["target"], f"{r['id']} was checked by the model that did the work",
                  "repair", [f"{r['id']}: work on {r.get('work_host')}, review on {r.get('critic_host')}"], c.get("narrative", ""),
                  key=r["id"])


@detector("hand-edit")
def d_hand_edit(ctx):
    """An agent changed the lab's records or kit without lab.py, so the lab never checked the change."""
    for a in ctx["agents"]:
        if a.get("hand_edits"):
            yield sig("hand-edit", "bad", a.get("target") or ctx["home"].id, f"{a['name']} edited records by hand",
                      "repair", [x.rsplit("/lab/", 1)[-1] for x in a["hand_edits"][:6]], key=a.get("session_id", "")[:8])


# ---------------------------------------------------------------- running them

def run_all(ctx):
    out = []
    for name, fn in REGISTRY.items():
        if (ctx["home"].settings.get("detectors") or {}).get(name, {}).get("off"):
            continue
        try:
            out.extend(fn(ctx))
        except Exception as e:  # a broken detector is itself a signal, never a crash
            out.append(sig("detector-error", "info", name, f"Detector {name} failed", "continue", [repr(e)[:200]], key=repr(e)[:60]))
    return out


def judged_signals(home):
    return [r for r in read_jsonl(home.p("judged_signals.jsonl"))]


def assign_ids(home, raw):
    """Stable ids: the same detector, target and detail keep their S-id across ticks."""
    path = home.state_dir / "signals_registry.json"
    with file_lock(path):
        reg = read_json(path, {"next": 1, "keys": {}, "first": {}}) or {"next": 1, "keys": {}, "first": {}}
        for s in raw:
            if s["key"] not in reg["keys"]:
                sid = f"S{reg['next']:03d}"
                reg["next"] += 1
                reg["keys"][s["key"]] = sid
                reg["first"][sid] = iso()
            s["id"] = reg["keys"][s["key"]]
            s["raised"] = reg["first"].get(s["id"], iso())
        write_json(path, reg)
    return raw


def signal_states(home):
    return {r["id"]: r for r in fold([dict(r) for r in read_jsonl(home.signal_actions_path)])}


def detect(home, ctx):
    raw = run_all(ctx)
    for j in judged_signals(home):
        if j.get("state") != "withdrawn":
            raw.append(dict(j, key=f"judged|{j.get('detector')}|{j.get('target')}|{j.get('key', '')}"))
    raw = assign_ids(home, raw)
    states = signal_states(home)
    out, seen = [], set()
    for s in raw:
        if s["id"] in seen:
            continue
        seen.add(s["id"])
        st = states.get(s["id"])
        s["state"] = st["state"] if st else "open"
        if st:
            s["acted"] = {k: st.get(k) for k in ("move", "reason", "by", "time") if st.get(k)}
        s["home"] = home.id
        out.append(s)
    out.sort(key=lambda s: (SEVERITY_ORDER.get(s["severity"], 3), s["state"] != "open", s["id"]))
    return out
