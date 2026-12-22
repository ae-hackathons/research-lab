"""The decider: stands in for the researcher when they don't answer, and judges whether each line is worth pursuing.

Two jobs (docs/09):

1. **Answer.** An open decision the researcher hasn't answered within `after_minutes` may be answered by the decider, with
   a reason. Some calls stay the researcher's whatever happens: see NEVER and `option_problem`. The researcher can overrule
   any of its answers later (`lab decide D003 B`), and can keep a decision for themselves (`lab decisions D003 --keep`).
2. **Judge.** For every active narrative and experiment it records a judgement: is it making progress toward the claim, is
   the approach sound, is the angle relevant, and so what happens next. The kit holds it to three rules: a line with a weak
   mark can't simply continue, a second weak judgement on new evidence ends the line or changes it, and an experiment the
   kit measured as a dead end (progress.py: effort past the home's reroute budget with nothing settled) is rerouted, not
   continued: sharpened or repaired once, then ended.

Settings are the home's `decider` block. Its records are `judgements.jsonl` and `decider.jsonl` in the home.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re

from .model import caller, decisions, fold, mailbox, stream_create, stream_update
from .util import append_jsonl, clean, die, hours_since, iso, now, parse_time, read_jsonl

AXES = {"progress": ("moving", "slow", "waiting", "stuck"),
        "soundness": ("solid", "fixable", "broken"),
        "relevance": ("high", "some", "low")}
WEAK = {"stuck", "broken", "low"}
ENDING = ("narrow", "pivot", "fork", "merge", "park", "drop")  # moves that end a line or change what it claims
NARRATIVE_ONLY = ("narrow", "fork", "merge")
WORKING = ("idea", "designed", "registered", "running")

# What the decider never answers or does for the researcher. Everything else it may, inside the budgets they set.
NEVER = {"objective.change": "the objective, the bar and the directives are the researcher's",
         "narrative.complete": "approving a paper is the researcher's",
         "external.send": "what leaves the lab is the researcher's",
         "hunch.retire": "retiring a hunch is the researcher's; park or drop the line and leave the hunch standing",
         "compute.exceed": "going over a compute budget is the researcher's"}
# The home settings it may change, with the most it may set: how many lines run side by side. Never what they may spend.
HOME_LIMITS = {"limits.running_per_narrative": 5, "limits.active_narratives": 8, "limits.exploration.max_running": 4}
BUDGET_RAISE = 1.25     # a narrative's budget, at most this much more at a time,
BUDGET_RAISE_DAYS = 7   # and once in this many days
PEOPLE = ("researcher", "researcher (dashboard)")


def settings(home):
    return home.settings["decider"]


def is_decider():
    c = caller()
    return c.role == "decider" and not c.approved


# ---------------------------------------------------------------- is the researcher here?

def notes(home):
    """What the researcher and the decider noted about standing in: away marks, acknowledgements, the run order."""
    return read_jsonl(home.decider_path)


def _note(home, **rec):
    rec = {"time": iso(), "by": caller().agent, **rec}
    append_jsonl(home.decider_path, rec)
    return rec


def presence(home, events=None):
    """When the researcher last did anything here, and whether they count as away."""
    s = settings(home)
    last = ""
    for e in reversed(home.lab.events() if events is None else events):
        if e.get("by") in PEOPLE and e.get("kind") != "Away" and e.get("home") in (home.id, ""):
            last = e.get("t", "")
            break
    marked = next((r["time"] for r in reversed(notes(home)) if r.get("away")), "")
    marked = marked if marked and marked >= last else ""
    h = hours_since(last) if last else None
    quiet = None if h is None else h * 60
    after = float(s["after_minutes"])
    return {"last": last, "quiet_minutes": None if quiet is None else round(quiet), "marked": marked,
            "away": bool(marked) or quiet is None or quiet >= after, "after_minutes": after}


def set_away(home):
    c = caller()
    if not c.is_researcher:
        die("only the researcher says they are away")
    _note(home, away=True)
    home.event("Away", "", "the researcher is away: the decider answers from now until they are back")


def acknowledge(home):
    if not caller().is_researcher:
        die("only the researcher clears what the decider did")
    _note(home, ok=True)
    home.event("Decision", "", "the researcher looked over the decider's calls")


def answers_at(home, d, p):
    """When the decider may answer an open decision: `after_minutes` after it was asked or the researcher last acted,
    whichever comes first. "" when it never may."""
    if not settings(home)["on"] or d.get("kept") or never(d):
        return ""
    if p["marked"]:
        return p["marked"]
    after = dt.timedelta(minutes=p["after_minutes"])
    ts = [parse_time(t) + after for t in (d.get("time"), p["last"]) if parse_time(t)]
    return iso(min(ts)) if ts else iso()


def never(d):
    """Why a decision is the researcher's whatever happens, or ""."""
    if d.get("kept"):
        return d["kept"].get("why") or "kept for the researcher"
    if str(d.get("asked_by") or d.get("by") or "").startswith("decider"):
        return "the decider asked it, so someone else answers"
    return NEVER.get(d.get("action") or "", "")


def answer_problem(home, d, opt):
    """Why the decider may not choose `opt` for `d` now, or ""."""
    if not settings(home)["on"]:
        return "the decider is off in this home"
    why = never(d)
    if why:
        return why
    at = answers_at(home, d, presence(home))
    if at and (parse_time(at) or now()) > now():
        return f"the researcher has until {at[11:16]} UTC to answer it"
    for args in [opt.get("apply")] + [i.get("apply") for i in d.get("batch") or [] if opt["key"] == "A"]:
        why = option_problem(home, args)
        if why:
            return why
    return ""


def act_problem(home, action):
    """Why the decider may not take a gated action itself now, or "". It becomes a decision instead."""
    if not settings(home)["on"]:
        return "the decider is off in this home"
    if action in NEVER:
        return NEVER[action]
    return "" if presence(home)["away"] else "the researcher is here"


def option_problem(home, args):
    """Why a command isn't the decider's to run or to approve, or ""."""
    from .policy import _researcher_only
    args = [str(x) for x in args or []]
    if not args:
        return ""
    if _researcher_only(args):
        return f"`{' '.join(args[:2])}` is the researcher's"
    if args[0] == "home":
        return home_limit_problem(args)
    if args[0] == "compute":
        return "releasing compute over a budget is the researcher's"
    if args[0] == "claim" and any("override" in x for x in args[1:4]):
        return "a claim's status comes from its evidence; only the researcher overrides it"
    if args[0] == "hunch" and args[1:2] in (["reject"], ["expire"]):
        from .model import hunches
        h = next((x for x in hunches(home) if x["id"] == (args[2] if len(args) > 2 else "").upper()), None)
        if not h or h.get("source") == "researcher":
            return NEVER["hunch.retire"]
    if args[:2] == ["narr", "set"] and len(args) > 4 and args[3].startswith("budget."):
        return budget_problem(home, args[2], args[3].split(".", 1)[1], args[4])
    return ""


def home_limit_problem(args):
    """`home set <home> --key limits.running_per_narrative --value 3`: which key, and how far."""
    key = args[args.index("--key") + 1] if "--key" in args[:-1] else ""
    val = args[args.index("--value") + 1] if "--value" in args[:-1] else ""
    if args[1:2] != ["set"] or key not in HOME_LIMITS:
        return f"of the home's settings, only {', '.join(HOME_LIMITS)} may change this way"
    if not str(val).isdigit() or not 1 <= int(val) <= HOME_LIMITS[key]:
        return f"{key} may go from 1 to {HOME_LIMITS[key]}; further is the researcher's"
    return ""


def budget_problem(home, nid, key, value):
    from .model import load_narrative
    n = load_narrative(home.narr_dir(nid))
    old = (n.get("budget") or {}).get(key)
    if key == "until" or not old:
        return ""
    try:
        ratio = float(value) / float(old)
    except (ValueError, ZeroDivisionError):
        return "a budget is a number"
    if ratio > BUDGET_RAISE + 1e-9:
        return f"the decider raises a budget by at most {BUDGET_RAISE - 1:.0%} at a time"
    at = (n.get("budget_raised") or {}).get(key)
    if ratio > 1 and at and (hours_since(at) or 0) < 24 * BUDGET_RAISE_DAYS:
        return f"{n['id']}'s {key} budget was already raised in the last {BUDGET_RAISE_DAYS} days"
    return ""


def keep(home, did, why):
    """Leave a decision to the researcher: it needs something only they know or may do."""
    from .policy import find_decision
    c = caller()
    if not (c.is_researcher or c.role in ("decider", "director")):
        die("the researcher, the decider or the director keeps a decision for the researcher")
    d = find_decision(home, did)
    if d["state"] != "open":
        die(f"{d['id']} is already {d['state']}")
    why = clean(why) or ("the researcher will answer it" if c.is_researcher else "")
    if not why:
        die("say what only the researcher knows or may do")
    stream_update(home.decisions_path, d["id"], {"kept": {"why": why, "by": c.agent, "time": iso()}})
    home.event("Decision", d["id"], f"{d['id']} kept for the researcher: {why}")
    return find_decision(home, did)


# ---------------------------------------------------------------- judgements

def judgements(home):
    return fold(read_jsonl(home.judgements_path))


def latest(home, rows=None):
    """target -> its latest judgement."""
    out = {}
    for j in judgements(home) if rows is None else rows:
        out[j["target"]] = j
    return out


def evidence(state, target):
    """Changes when the evidence about a line changes, not when someone writes about it: claim statuses, experiment states,
    step outcomes, verdicts, hypotheses and facts."""
    if target.startswith("N"):
        n = next((x for x in state["narratives"] if x["id"] == target), None)
        if not n:
            return ""
        parts = [len(n.get("history") or [])] + [f"{c['id']}:{c['status']}:{int(bool(c.get('cut')))}" for c in n["claims"]]
        parts += sorted(_exp_mark(e) for e in state["experiments"] if e.get("narrative") == target and e["state"] not in ("idea", "designed"))
    else:
        e = next((x for x in state["experiments"] if x["id"] == target), None)
        if not e:
            return ""
        parts = [_exp_mark(e), e.get("narrative", "")]
    return hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:12]


def _exp_mark(e):
    phase = {"idea": "design", "designed": "design", "registered": "ready", "running": "ready"}.get(e["state"], e["state"])
    hyps = ",".join(str(h) for h in e.get("hyp_statuses") or [] if h not in ("draft", "registered", "running"))
    return f"{e['id']}:{phase}:{e.get('verdict', '')}:{e.get('step_marks', '')}:{hyps}:{e.get('n_facts', 0)}"


def waits(state, target):
    """What a line waits on that isn't its own work: a step the researcher runs, a job, a decision. [] if nothing."""
    exps = [e for e in state["experiments"] if (e["id"] == target or e.get("narrative") == target) and e["state"] in WORKING]
    out = []
    for e in exps:
        if e.get("run_ask"):
            out.append(f"{e['id']} step {e['run_ask']['step']}")
        out += [f"{e['id']}: {j}" for j in e.get("jobs") or []]
        out += [f"{e['id']}: {d}" for d in e.get("waits_on") or []]
    return out + [d["id"] for d in state.get("decisions", []) if target in (d.get("blocks") or []) and target.startswith("N")]


def lines(state):
    """The lines a decider answers for, once there is a design to judge: unfinished experiments, and the active narratives
    they and the finished ones serve."""
    exps = [e for e in state["experiments"] if e["state"] != "idea"]
    used = {e.get("narrative") for e in exps}
    return [n["id"] for n in state["narratives"] if n["state"] == "active" and n["id"] in used] + \
        [e["id"] for e in exps if e["state"] in WORKING]


def _mark(home, axis, text):
    """"solid: the twin arm controls for the extra tokens" -> {"mark": "solid", "why": "..."}"""
    from .pages import check_budget
    level, _, why = str(text or "").partition(":")
    level, why = level.strip().lower(), why.strip()
    if level not in AXES[axis]:
        die(f"{axis} is one of {', '.join(AXES[axis])}, then a colon and the reason: --{axis} \"{AXES[axis][0]}: ...\"")
    if len(why.split()) < 3:
        die(f"say what shows it: --{axis} \"{level}: <the fact, arm, step or comparison you judged it on>\"")
    return {"mark": level, "why": check_budget(home, f"{axis}'s reason", why, "judgement")}


def strikes(prev, fp, weak, rejudge_hours):
    """Weak judgements in a row. One on the same evidence as the last isn't a new one until enough time has passed."""
    if not weak:
        return 0
    if not prev or not prev.get("weak") or prev.get("overruled"):
        return 1
    fresh = prev.get("fp") != fp or (hours_since(prev["time"]) or 0) >= rejudge_hours
    return int(prev.get("strikes") or 1) + (1 if fresh else 0)


def judge(home, target, progress, soundness, relevance, move, why, nxt=""):
    from .compiler import compile_home
    from .model import norm_exp_id
    from .pages import check_budget
    from .policy import MOVES
    c = caller()
    if not (c.is_researcher or c.role == "decider"):
        die("judging a line is the decider's. The director steers inside its judgements; the critic reviews one design or result")
    t = str(target).upper()
    t = norm_exp_id(t) if re.fullmatch(r"E\d+", t) else t
    state = compile_home(home)
    if t not in {x["id"] for x in state["narratives"] + state["experiments"]}:
        die(f"no narrative or experiment {t}")
    marks = {"progress": _mark(home, "progress", progress), "soundness": _mark(home, "soundness", soundness),
             "relevance": _mark(home, "relevance", relevance)}
    if move not in MOVES:
        die(f"the move is one of {', '.join(MOVES)}")
    why = check_budget(home, "why", why or "", "judgement_why")
    nxt = check_budget(home, "next", nxt or "", "judgement_why")
    if not why:
        die("say what decided it (--why)")
    if marks["progress"]["mark"] == "waiting" and not waits(state, t):
        die(f"nothing holds {t} up: no step for the researcher, no job, no open decision. Judge it moving, slow or stuck")
    if t.startswith("E") and move in NARRATIVE_ONLY:
        die(f"{move} is a narrative's move; for an experiment it is continue, repair, sharpen, pivot, park or drop")
    ending = [m for m in ENDING if t.startswith("N") or m not in NARRATIVE_ONLY]
    ends = f"{', '.join(ending[:-1])} or {ending[-1]}"
    weak = [a for a in AXES if marks[a]["mark"] in WEAK]
    fp, prev = evidence(state, t), latest(home).get(t)
    s = settings(home)
    n = strikes(prev, fp, weak, float(s["rejudge_hours"]))
    row = next((x for x in state["experiments"] if x["id"] == t), {})
    dead = int(row.get("dead_end") or 0)
    if dead:
        from .progress import describe
        spent = describe(row.get("effort") or {})
        if marks["progress"]["mark"] == "moving":
            die(f"{t} is a dead end by the kit's count: {spent} with nothing settled. Judge its progress slow or stuck")
        from .progress import ENDS
        if dead >= 2 and move not in ENDS:
            die(f"{t} went past its reroute budget again after a reroute ({spent}): park or drop it. A drop's --next "
                "files the next approach as a hunch")
        if move == "continue":
            die(f"{t} is a dead end by the kit's count ({spent}): reroute it. Sharpen, repair or pivot it once, with --next "
                "naming the smaller, different step, or park or drop it")
    if weak and move == "continue":
        die(f"{t} is {' and '.join(marks[a]['mark'] for a in weak)}, so it can't just continue: repair or sharpen it once, or {ends} it")
    if n >= int(s["weak_limit"]) and move not in ENDING:
        die(f"this is {t}'s weak judgement number {n} in a row, and another {move} is how dead ends survive: {ends} it")
    if move in ("continue", "repair", "sharpen") and not nxt:
        die("say what would be different at the next look, so it can be checked then: --next \"E031 step 1 separates ...\"")
    last = prev.get("next") if prev and prev["move"] in ("continue", "repair", "sharpen") else ""
    rec = stream_create(home.judgements_path, "J", 3, {
        "target": t, **marks, "move": move, "why": why, "next": nxt, "fp": fp, "weak": weak, "strikes": n,
        "promised": last or "", "objective_version": home.objective_version, **({"dead_end": dead} if dead else {})})
    home.event("Judgement", t, f"{t}: {marks['progress']['mark']}, {marks['soundness']['mark']}, {marks['relevance']['mark']} → "
                               f"{move}: {why}", report=move in ENDING)
    return rec


def require_judged(home, target, move="drop"):
    """The decider ends a line only on a judgement that says so, so the reason is on record before the line is gone."""
    if not is_decider():
        return
    j = latest(home).get(target)
    if not j or j["move"] != move or j.get("overruled"):
        die(f"judge {target} first, with the marks that call for it: `lab.py judge {target} ... --move {move}`")


def overrule_judgement(home, target, why):
    """The researcher disagrees with a judgement: it stops counting, and the director hears why."""
    from .actions import mail_send
    c = caller()
    if not c.is_researcher:
        die("only the researcher overrules a judgement")
    j = latest(home).get(str(target).upper())
    if not j:
        die(f"{target} has no judgement")
    why = clean(why)
    if not why:
        die("say why, so the decider and the director can act on it")
    stream_update(home.judgements_path, j["id"], {"overruled": {"why": why, "by": c.agent, "time": iso()}})
    home.event("Judgement", j["target"], f"{j['target']}: the researcher overruled the decider's {j['move']}", report=True)
    mail_send(home, f"director-{home.id}", f"The decider judged {j['target']} \"{j['move']}\" ({j['why']}). I disagree: {why} " +
                                           (f"If it was already dropped, bring it back (`lab.py revive {j['target']} \"...\"`) and carry on."
                                              if j["move"] == "drop" else f"If that move was already made, undo it and carry on with {j['target']}."), ref=j["id"])
    return j


def how_to(home, j):
    """The command that makes a judgement's move, "" when there is nothing to make."""
    t, move = j["target"], j["move"]
    exp = t.startswith("E")
    return {"continue": "",
            "drop": f'lab.py drop {t} --why "..." --next "<the next sharper test>"' if exp else f'lab.py narr state {t} dropped --why "..."',
            "park": f'lab.py move park {t} "..."' if exp else f'lab.py narr state {t} paused --why "..."',
            "narrow": f'lab.py narr narrow {t} --thesis "..." --cut C4 --why "..."',
            "fork": f'lab.py narr fork {t} <slug> --title "..." --thesis "..." --why "..."',
            "merge": f'lab.py narr merge {t} --into N04 --why "..."',
            }.get(move, f'lab.py move {move} {t} "<what changes>"' + (f', then tell runner-{t}' if exp else
                        ", then file the hunch that tests it and tell the director"))


# ---------------------------------------------------------------- what is due

def followed(home, j, state):
    """Was a judgement's move made?"""
    move, t = j["move"], j["target"]
    if move == "continue" or j.get("overruled"):
        return True
    row = next((x for x in state["narratives"] + state["experiments"] if x["id"] == t), None)
    if not row or row["state"] in ("done", "complete", "dropped", "merged", "paused"):
        return True
    if move == "narrow" and any(str(h.get("time", "")) >= j["time"] for h in (row.get("history") or [])[1:]):
        return True
    if move == "fork" and any(n.get("parent") == t and str(n.get("created") or "") >= j["time"] for n in state["narratives"]):
        return True
    return any(m.get("target") == t and m.get("move") == move and str(m.get("time", "")) >= j["time"] for m in read_jsonl(home.moves_path))


def due(home, state, events=None):
    """What the decider has to do now, as the heartbeat and `lab decider` see it."""
    s, p = settings(home), presence(home, events)
    out = {"presence": p, "decisions": [], "judge": [], "follow": [], "later": [], "mail": []}
    if not s["on"]:
        return out
    t = now()
    out["mail"] = [m["n"] for m in mailbox(home, f"decider-{home.id}") if m["state"] == "open"]
    for d in state.get("decisions", []):
        at = answers_at(home, d, p)
        if at:
            (out["decisions"] if (parse_time(at) or t) <= t else out["later"]).append(d["id"])
    last = latest(home)
    rows = {e["id"]: e for e in state["experiments"]}
    todo = lines(state)
    todo += [e["id"] for e in state["experiments"] if e.get("dead_end") and e["id"] not in todo]  # a dead end in design too
    for x in todo:
        j = last.get(x)
        fp = evidence(state, x)
        eff = (rows.get(x) or {}).get("effort") or {}
        if eff.get("over") and not (j and j["time"] >= eff.get("over_at", "~") and not j.get("overruled")):
            from .progress import describe
            out["judge"].append({"id": x, "why": f"a dead end: {describe(eff)} with nothing settled; reroute it",
                                 "dead_end": eff.get("level", 1)})
            continue
        if not j:
            why = "never judged"
        elif j["fp"] != fp:
            why = "its evidence changed"
        elif j.get("objective_version") != home.objective_version:
            why = "the objective changed"
        elif (hours_since(j["time"]) or 0) >= float(s["rejudge_hours"]) and j["progress"]["mark"] != "waiting":
            why = f"last judged {hours_since(j['time']):.0f} hours ago and nothing has changed"
        else:
            why = ""
        if why and not (j and j.get("overruled") and j["fp"] == fp):
            out["judge"].append({"id": x, "why": why})
        elif j and not followed(home, j, state):
            out["follow"].append({"id": x, "move": j["move"], "judgement": j["id"]})
    return out


def has_work(d):
    return bool(d["decisions"] or d["judge"] or d["follow"] or d["mail"])


def fingerprint(d):
    return json.dumps([sorted(d["decisions"]), sorted(x["id"] + x["why"][:12] for x in d["judge"]), sorted(x["judgement"] for x in d["follow"]), d["mail"]])


def describe(d):
    """Why it starts, in a few words."""
    bits = []
    if d["decisions"]:
        n = len(d["decisions"])
        bits.append(f"{', '.join(d['decisions'][:5])} wait{'s' if n == 1 else ''} for an answer")
    if d["judge"]:
        ids = [x["id"] for x in d["judge"]]
        bits.append(f"{', '.join(ids[:5])}{'…' if len(ids) > 5 else ''} to judge")
    if d["follow"]:
        bits.append("moves not yet made: " + ", ".join(f"{x['id']} {x['move']}" for x in d["follow"][:4]))
    if d["mail"]:
        bits.append(f"{len(d['mail'])} message{'s' if len(d['mail']) != 1 else ''} to read")
    return "; ".join(bits)


# ---------------------------------------------------------------- the run order

def set_order(home, ids, why):
    """Which waiting lines come first, most worth it first: the researcher's inbox and the runners follow it."""
    from .model import norm_exp_id
    c = caller()
    if not (c.is_researcher or c.role == "decider"):
        die("the decider or the researcher sets the order")
    ids = [norm_exp_id(x) for x in ids]
    for x in ids:
        home.exp_dir(x)
    why = clean(why)
    if not ids or not why:
        die("give the experiments, most worth it first, and --why")
    _note(home, order=ids, why=why)
    home.event("Judgement", "", f"run order: {', '.join(ids)}. {why}")
    return ids


def order(home):
    return next((r for r in reversed(notes(home)) if r.get("order")), None) or {"order": [], "why": ""}


# ---------------------------------------------------------------- for the page

def calls(home, decs, state_rows, last_notes=None):
    """What the decider did that the researcher hasn't looked over: its answers, and the moves that ended or changed a line."""
    rows = notes(home) if last_notes is None else last_notes
    ok = next((r["time"] for r in reversed(rows) if r.get("ok")), "")
    out = []
    for d in decs:
        a = d.get("answer") or {}
        if d.get("state") == "decided" and a.get("time", "") > ok:
            o = next((x for x in d["options"] if x["key"] == a.get("key")), {})
            out.append({"kind": "decision", "id": d["id"], "time": a["time"], "title": d["title"], "chose": a.get("key"),
                        "label": o.get("label", ""), "why": a.get("why", ""), "ran": bool(o.get("apply")),
                        "others": [{"key": x["key"], "label": x["label"]} for x in d["options"] if x["key"] != a.get("key")]})
    titles = {x["id"]: x.get("title", "") for x in state_rows}
    for j in judgements(home):
        if j["move"] in ENDING and j["time"] > ok and not j.get("overruled"):
            out.append({"kind": "move", "id": j["target"], "time": j["time"], "title": titles.get(j["target"], ""),
                        "move": j["move"], "why": j["why"], "judgement": j["id"]})
    return sorted(out, key=lambda x: x["time"], reverse=True)


def public(j):
    """A judgement as a row on the page."""
    return {k: j.get(k) for k in ("id", "target", "time", "by", "progress", "soundness", "relevance", "move", "why", "next",
                                  "promised", "weak", "strikes", "overruled")} if j else None


def summary(home, state, decs, events):
    """The decider block of the compiled state, and a judgement on each row."""
    js = judgements(home)
    last = latest(home, js)
    for row in state["narratives"] + state["experiments"]:
        row["judgement"] = public(last.get(row["id"]))
    for n in state["narratives"]:
        n["judgements"] = [public(j) for j in js if j["target"] == n["id"]][-6:]
    s, d = settings(home), due(home, state, events)
    p = d["presence"]
    for row in state["decisions"]:
        row["decider_at"] = answers_at(home, row, p)
        row["researcher_only"] = never(row)
    return {"on": bool(s["on"]), "every_minutes": s["every_minutes"], **p, "calls": calls(home, decs, state["narratives"] + state["experiments"]),
            "due": {"decisions": d["decisions"], "judge": [x["id"] for x in d["judge"]], "follow": d["follow"]},
            "order": {k: order(home).get(k) for k in ("order", "why", "time")}, "judged": len(js)}
