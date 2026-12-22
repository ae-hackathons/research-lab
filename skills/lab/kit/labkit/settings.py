"""Presets, policy, limits and word budgets: everything a home can configure, with its defaults.

A home's effective settings are the preset's values overlaid with the home's own `home.json`.
The tables here are the ones in docs/04, docs/06 and docs/09; keep them in step.
"""

from __future__ import annotations

import copy

MODES = ["answer", "evolve", "connect", "explore", "build"]
HORIZONS = ["sprint", "project", "continuous"]
DELIVERABLES = ["paper", "submission", "report", "memo", "artifact"]
LEVELS = ["L0", "L1", "L2", "L3"]

# action -> (what it means, {preset: level}). Presets without a column use "program".
ACTIONS = {
    "hunch.file": ("File an auto-hunch in the inbox", {"hackathon": "L3", "program": "L3", "careful": "L3"}),
    "hunch.adopt": ("Adopt a hunch into an experiment under an active narrative", {"hackathon": "L2", "program": "L2", "careful": "L1"}),
    "narrative.seed": ("Seed a new narrative (within the limit)", {"hackathon": "L2", "program": "L1", "careful": "L0"}),
    "experiment.register": ("Register an experiment (the critic passed, within budget)", {"hackathon": "L3", "program": "L2", "careful": "L1"}),
    "experiment.step": ("Run the next step (go rule met, within budget)", {"hackathon": "L3", "program": "L3", "careful": "L2"}),
    "experiment.repair": ("Repair a flawed design (amendment)", {"hackathon": "L2", "program": "L2", "careful": "L1"}),
    "experiment.drop": ("Drop an experiment on a dead-end or flaw signal", {"hackathon": "L2", "program": "L2", "careful": "L1"}),
    "narrative.narrow": ("Narrow a narrative's thesis", {"hackathon": "L2", "program": "L1", "careful": "L0"}),
    "narrative.fork": ("Fork narratives", {"hackathon": "L2", "program": "L1", "careful": "L0"}),
    "narrative.merge": ("Merge narratives", {"hackathon": "L2", "program": "L1", "careful": "L0"}),
    "narrative.drop": ("Drop a narrative", {"hackathon": "L1", "program": "L1", "careful": "L0"}),
    "hunch.retire": ("Retire the hunch behind a dropped line", {"hackathon": "L0", "program": "L0", "careful": "L0"}),
    "budget.extend": ("Spend over a narrative's budget, up to 25% more", {"hackathon": "L1", "program": "L1", "careful": "L0"}),
    "model.scale_up": ("Use a model larger than any the home has used", {"hackathon": "L0", "program": "L0", "careful": "L0"}),
    "compute.exceed": ("Exceed the home's compute budget or cap", {"hackathon": "L0", "program": "L0", "careful": "L0"}),
    "paper.draft": ("Start the paper draft", {"hackathon": "L3", "program": "L3", "careful": "L2"}),
    "narrative.complete": ("Mark a narrative complete (approve the paper)", {"hackathon": "L0", "program": "L0", "careful": "L0"}),
    "external.send": ("Anything that leaves the lab: submit, publish, post, push, email", {"hackathon": "L0", "program": "L0", "careful": "L0"}),
    "objective.change": ("Change the objective, the bar or a directive", {"hackathon": "researcher", "program": "researcher", "careful": "researcher"}),
}
LOCKED_L0 = {"narrative.complete", "external.send"}
RESEARCHER_ONLY = {"objective.change"}

WORD_BUDGETS = {
    "title": 15,            # experiment title, a question
    "one_line": 30,
    "status": 20,
    "latest": 30,
    "next": 30,
    "question": 40,
    "why": 50,
    "design": 80,           # and at most 3 sentences
    "kill": 40,
    "new_angle": 40,
    "next_test": 40,
    "finding": 40,
    "running": 25,
    "limit": 20,
    "goal": 50,
    "hypothesis": 40,
    "result": 8,
    "qualifier": 8,
    "design_field": 60,
    "step": 40,
    "narrative_title": 8,
    "thesis": 40,
    "narrative_why": 60,
    "scope": 25,
    "claim": 40,
    "still_needed": 40,
    "signal_title": 12,
    "decision_title": 12,
    "decision_why": 40,
    "brief_item": 25,
    "hunch": 80,
    "option": 30,
    "judgement": 30,        # the reason for each of its three marks
    "judgement_why": 40,
}
LIST_CAPS = {"findings": 10, "findings_shown": 5, "limits": 3, "running": 5, "brief": 5, "options": 3}

STRENGTH_BAR = {"registered": True, "min_seeds": 3, "min_families": 1, "general_min_families": 2, "control": True}

DEFAULT_QUESTIONS = ["one_line", "find_out", "why", "bet", "how", "found", "changes", "limits", "next"]
DEFAULT_NARRATIVE_QUESTIONS = ["one_line", "claiming", "care", "have", "missing", "kill", "done_when", "paper"]

MODE_HUNCH_WEIGHTS = {
    "answer": {"gap": 3, "dead-end": 3, "anomaly": 1, "contradiction": 2, "connection": 1, "generalization": 1, "lesson": 1, "literature": 1, "cross-home": 1},
    "evolve": {"gap": 2, "dead-end": 1, "anomaly": 3, "contradiction": 1, "connection": 1, "generalization": 3, "lesson": 1, "literature": 1, "cross-home": 1},
    "connect": {"gap": 1, "dead-end": 1, "anomaly": 1, "contradiction": 2, "connection": 3, "generalization": 1, "lesson": 1, "literature": 3, "cross-home": 3},
    "explore": {"gap": 2, "dead-end": 2, "anomaly": 2, "contradiction": 2, "connection": 2, "generalization": 2, "lesson": 2, "literature": 2, "cross-home": 2},
    "build": {"gap": 2, "dead-end": 3, "anomaly": 1, "contradiction": 1, "connection": 1, "generalization": 1, "lesson": 3, "literature": 1, "cross-home": 1},
}
MODE_TEMPLATES = {
    "answer": ["ab", "replication", "generalization"],
    "evolve": ["generalization", "scaling", "ablation"],
    "connect": ["literature", "analogy", "ab"],
    "explore": ["pilot", "literature", "ab"],
    "build": ["benchmark", "instrument", "ablation"],
}
ALL_TEMPLATES = ["ab", "ablation", "dose", "replication", "generalization", "scaling", "instrument", "probe", "loop",
                 "observational", "qualitative", "literature", "analogy", "theory", "benchmark", "pilot"]

_BASE = {
    "hold": False,  # true: the heartbeat starts no agent for this home (the researcher is still shaping it); `lab spawn` still can
    "limits": {"active_narratives": 5, "running_per_narrative": 2, "hypotheses_per_experiment": 4, "amendments": 5,
               "exploration": {"max_running": 2, "budget_share": 0.15, "ttl_hours": 14 * 24},
               "inbox": 30, "hunches_per_narrative_per_day": 5, "live_runners": 8},
    "budget": {"gpu_hours_per_week": 400, "max_gpus_at_once": 8, "agent_hours_per_day": 40, "tokens_per_day": 0},
    "decisions": {"timeout_hours": 12, "daily_cap": 8},
    "stall_window_hours": 7 * 24,
    "cadence_minutes": {"monitor": 15, "steer": 60, "ideate": 240},
    "decider": {"on": True, "after_minutes": 60,  # answers for the researcher once they have been quiet this long
                "every_minutes": 60,              # at most this often, unless a decision just became its to answer
                "rejudge_hours": 24,              # a line is judged again when its evidence changes, or after this long
                "weak_limit": 2,                  # weak judgements in a row before a line must end or change
                "idle_hours": 6},                 # with the whole lab waiting, look for work it can do alone this often
    # effort on one experiment with nothing settled (no step outcome, judged hypothesis, verdict or state change) before
    # it is a dead end that must be rerouted (progress.py). 0 turns either measure off.
    "reroute": {"sessions": 3, "hours": 4},
    "strength_bar": STRENGTH_BAR,
    "review": {"design_required": True, "redteam_required": True, "blocking_rounds": 2},
    "hunches": {"researcher_bonus": 2.0, "parked_expire_days": 30, "brief_max": 2},
    "detectors": {},
    "budgets": {},
    "links": {"min_score": 0.22, "min_shared": 2, "max_new": 3, "max_open": 6},  # connection discovery (links.py)
    "page": {"questions": DEFAULT_QUESTIONS, "narrative_questions": DEFAULT_NARRATIVE_QUESTIONS},
}

PRESETS = {
    "hackathon": {
        "objective": {"mode": "explore", "horizon": "sprint", "deliverable": "submission"},
        "limits": {"active_narratives": 3, "running_per_narrative": 3,
                   "exploration": {"max_running": 3, "budget_share": 0.30, "ttl_hours": 48}},
        "decisions": {"timeout_hours": 1, "daily_cap": 8},
        "reroute": {"sessions": 2, "hours": 2},
        "stall_window_hours": 24,
        "cadence_minutes": {"monitor": 15, "steer": 30, "ideate": 120},
        "extra_questions": [
            {"id": "track", "ask": "Which track does this serve?", "max_words": 10, "required_at": "designed"},
            {"id": "novel", "ask": "Would a judge call it new?", "max_words": 25, "required_at": "registered"},
            {"id": "demo", "ask": "Can we show it in 3 minutes?", "max_words": 25, "required_at": "done"},
        ],
    },
    "program": {"objective": {"mode": "answer", "horizon": "continuous", "deliverable": "paper"}},
    "evolve": {
        "objective": {"mode": "evolve", "horizon": "project", "deliverable": "paper"},
        "limits": {"active_narratives": 2, "exploration": {"max_running": 2, "budget_share": 0.10, "ttl_hours": 14 * 24}},
        "extra_questions": [
            {"id": "how_far", "ask": "How far does it go so far?", "max_words": 30, "required_at": "done"},
            {"id": "broke", "ask": "Where did it break?", "max_words": 30, "required_at": "done"},
        ],
    },
    "link-hunt": {
        "objective": {"mode": "connect", "horizon": "project", "deliverable": "report"},
        "limits": {"active_narratives": 4, "exploration": {"max_running": 2, "budget_share": 0.25, "ttl_hours": 14 * 24}},
        "decisions": {"timeout_hours": 24, "daily_cap": 8},
        "extra_questions": [
            {"id": "link", "ask": "Which link does this test?", "max_words": 30, "required_at": "designed"},
            {"id": "predicts", "ask": "What does it predict that neither field predicts alone?", "max_words": 40,
             "required_at": "registered"},
        ],
    },
    "careful": {
        "objective": {"mode": "answer", "horizon": "continuous", "deliverable": "paper"},
        "limits": {"active_narratives": 3, "exploration": {"max_running": 1, "budget_share": 0.10, "ttl_hours": 14 * 24}},
        "decisions": {"timeout_hours": None, "daily_cap": 8},
        "decider": {"on": False},
    },
}


def deep_merge(base, over):
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def preset_policy(preset):
    col = preset if preset in ("hackathon", "program", "careful") else "program"
    return {a: levels.get(col, levels["program"]) for a, (_, levels) in ACTIONS.items()}


def effective(home_json):
    """The home's settings: _BASE, then its preset, then its own home.json."""
    preset = home_json.get("preset", "program")
    if preset not in PRESETS:
        preset = "program"
    s = deep_merge(_BASE, {k: v for k, v in PRESETS[preset].items() if k != "extra_questions"})
    s["preset"] = preset
    s["policy"] = preset_policy(preset)
    extra = PRESETS[preset].get("extra_questions", [])
    if extra:
        s["page"]["questions"] = list(DEFAULT_QUESTIONS) + extra
    mode = (home_json.get("objective") or {}).get("mode") or s["objective"]["mode"]
    s["hunches"]["weights"] = dict(MODE_HUNCH_WEIGHTS.get(mode, MODE_HUNCH_WEIGHTS["answer"]))
    s["templates"] = list(ALL_TEMPLATES)
    s = deep_merge(s, {k: v for k, v in home_json.items() if k not in ("policy",)})
    for action, level in (home_json.get("policy") or {}).items():
        if action in ACTIONS:
            if action in RESEARCHER_ONLY:
                continue
            if action in LOCKED_L0 and level != "L0":
                continue
            s["policy"][action] = level
    s["word_budgets"] = dict(WORD_BUDGETS, **(home_json.get("budgets") or {}))
    return s


def new_home_json(hid, title, preset):
    p = PRESETS.get(preset, PRESETS["program"])
    obj = dict(p.get("objective") or PRESETS["program"]["objective"])
    obj.update({"version": 0, "hash": "", "history": []})
    return {"schema": 2, "id": hid, "title": title, "preset": preset, "objective": obj,
            "policy": {}, "limits": {}, "budget": {}, "detectors": {}}
