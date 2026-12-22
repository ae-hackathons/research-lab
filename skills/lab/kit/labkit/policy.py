"""Supervision: autonomy levels, gates, decisions with defaults, directives and moves (docs/09, docs/10)."""

from __future__ import annotations

import contextlib
import os
import re
import shlex

from .model import (APPROVED, active_directives, caller, decisions, directives, load_card, load_narrative, stream_create,
                    stream_update)
from .pages import check_budget
from .settings import ACTIONS, LEVELS
from .util import LabError, append_jsonl, clean, die, file_lock, iso, now, parse_due, parse_time

MOVES = ["continue", "repair", "sharpen", "narrow", "pivot", "fork", "merge", "park", "drop"]


def level(home, action):
    if action not in ACTIONS:
        die(f"unknown action {action!r}; actions: {', '.join(ACTIONS)}")
    return home.settings["policy"].get(action, "L0")


def gate(home, action, title, why, apply_args, target="", blocks=None, recommend_yes=True, cost=""):
    """May the caller do `action` now? The researcher always may. Agents may at L2 and L3.

    At L1 and L0 the action becomes a decision for the researcher (with a default at L1); returns (False, decision). While
    the researcher is away the decider may take those too, within its own limits (decider.act_problem).
    Returns (True, level) when the caller may go ahead; level L2 actions are reported in the brief.
    """
    c = caller()
    lv = level(home, action)
    if c.is_researcher:
        return True, "researcher"
    if lv == "researcher":
        die(f"{action} is the researcher's alone")
    if lv in ("L2", "L3"):
        return True, lv
    if c.role == "decider":
        from .decider import act_problem
        if not act_problem(home, action):
            return True, "decider"
    yes = {"key": "A", "label": f"Yes: {title.rstrip('?')}"[:120], "apply": apply_args, "cost": cost}
    no = {"key": "B", "label": "No: leave it as it is", "apply": []}
    d = create_decision(home, title, why, [yes, no], recommend="A" if recommend_yes else "B",
                        default=("A" if recommend_yes else "B") if lv == "L1" else None,
                        action=action, blocks=blocks or ([target] if target else []), level=lv)
    return False, d


# ---------------------------------------------------------------- decisions

def decisions_today(home):
    day = iso()[:10]
    return [d for d in decisions(home) if d.get("time", "")[:10] == day]


# What a decision's option may run when chosen. It runs as the researcher, so it is checked when the decision is written
# and again when it is applied: a known command, no flag that widens it, and the command its action stands for.
APPLY_COMMANDS = {"narr", "claim", "hunch", "move", "paper", "register", "step", "drop", "graduate", "amend", "set", "hyp",
                  "state", "spawn", "stop", "compute", "know", "signal", "directive", "policy", "objective", "config", "home"}
# The lab settings a decision may change: what the lab may spend. Never who may run what.
DECIDABLE_CONFIG = {"agents.tokens_per_day", "agents.usd_per_day", "agents.max_live", "agents.max_budget_usd"}
FORBIDDEN_FLAGS = ("--force", "--home", "--out")
ACTION_COMMANDS = {
    "narrative.seed": (("narr", "new"), ("hunch", "adopt")),
    "budget.extend": (("narr", "set"),),
    "narrative.drop": (("narr", "state"),),
    "narrative.narrow": (("narr", "narrow"),),
    "narrative.fork": (("narr", "fork"),),
    "narrative.merge": (("narr", "merge"),),
    "hunch.adopt": (("hunch", "adopt"), ("graduate",), ("move", "pivot")),
    "hunch.retire": (("hunch",),),
    "experiment.register": (("register",),),
    "experiment.step": (("step",),),
    "experiment.repair": (("move",), ("amend",)),
    "experiment.drop": (("drop",),),
    "model.scale_up": (("step",), ("register",)),
    "compute.exceed": (("step",), ("compute",)),
    "paper.draft": (("paper", "draft"),),
}


def _researcher_only(args):
    return args[0] in ("objective", "policy", "directive", "config") or args[:2] == ["paper", "approve"] or \
        (args[:2] == ["narr", "state"] and "complete" in args[2:4])


def check_apply(home, args, lvl, action=""):
    """The command an option runs if chosen, checked. Returns it as a list of strings."""
    if not args:
        return []
    if isinstance(args, str):
        args = shlex.split(args)
    if not isinstance(args, list) or not all(isinstance(x, (str, int, float)) for x in args):
        die("an option's action is a lab command, as a list of words")
    args = [str(x) for x in args]
    if args[0] not in APPLY_COMMANDS:
        die(f"a decision can't run `{args[0]}`; it runs one of: {', '.join(sorted(APPLY_COMMANDS))}")
    head = args[:args.index("--")] if "--" in args else args
    for x in head:
        if x.split("=", 1)[0] in FORBIDDEN_FLAGS:
            die(f"a decision's action can't carry {x.split('=', 1)[0]}")
    if args[0] == "config" and (len(args) != 3 or args[1] not in DECIDABLE_CONFIG):
        die(f"a decision changes a lab setting only as `config <key> <value>`, with one of: {', '.join(sorted(DECIDABLE_CONFIG))}")
    if args[0] == "home":
        from .decider import home_limit_problem
        why = home_limit_problem(args)
        if why:
            die(f"a decision can't run that: {why}")
    if _researcher_only(args) and lvl != "L0":
        die(f"`{' '.join(args[:2])}` is the researcher's: only an L0 decision, which no default applies, may carry it")
    if lvl == "L1":
        fams = ACTION_COMMANDS.get(action)
        if not fams:
            die("an L1 decision names the action it stands for (--action), one of: " + ", ".join(ACTION_COMMANDS))
        if not any(args[:len(f)] == list(f) for f in fams):
            die(f"a {action} decision runs {' or '.join(' '.join(f) for f in fams)}, not `{' '.join(args[:2])}`")
    import io
    from .cli import build_parser
    buf = io.StringIO()
    try:
        with contextlib.redirect_stderr(buf), contextlib.redirect_stdout(buf):
            build_parser().parse_args(["--home", home.id] + args)
    except SystemExit:
        msg = (buf.getvalue().strip().splitlines() or [""])[-1]
        die(f"the option's action doesn't parse: lab.py {' '.join(args)} ({msg})")
    return args


def create_decision(home, title, why, options, recommend=None, default=None, due=None, action="", blocks=(),
                    level="L1", batch=None):
    c = caller()
    if level not in ("L0", "L1"):
        die("a decision is L0 (it waits for the researcher) or L1 (its default applies at the due time)")
    title = check_budget(home, "decision title", title, "decision_title")
    why = check_budget(home, "why", why, "decision_why")
    if not 2 <= len(options) <= 3:
        die(f"a decision has 2 or 3 options, not {len(options)}; put a fourth case in the why")
    keys = [o["key"] for o in options]
    for o in options:
        o["label"] = check_budget(home, f"option {o['key']}", o["label"], "option")
    if recommend and recommend not in keys:
        die(f"recommendation {recommend} is not an option ({', '.join(keys)})")
    if default and default not in keys:
        die(f"default {default} is not an option")
    if not recommend:
        die("a decision always carries a recommendation (--recommend)")
    if level == "L1" and not default:
        die("an L1 decision needs a default that applies on timeout (--default)")
    if level == "L0" and default:
        die("an L0 decision has no default: it waits for the researcher")
    if action and action not in ACTIONS:
        die(f"unknown action {action!r}; actions: {', '.join(ACTIONS)}")
    runs = any(o.get("apply") for o in options) or any(i.get("apply") for i in batch or [])
    if level == "L1" and runs and not c.is_researcher and home.settings["policy"].get(action, "L0") != "L1":
        die(f"{action or 'this action'} is {home.settings['policy'].get(action, 'L0')} in this home, not L1: "
            "ask with --level L0, or act if the policy lets you")
    for o in options:
        o["apply"] = check_apply(home, o.get("apply"), level, action)
    for item in batch or []:
        item["apply"] = check_apply(home, item.get("apply"), level, action)
    timeout = home.settings["decisions"]["timeout_hours"]
    import datetime as dt
    earliest = now() + dt.timedelta(hours=float(timeout or 0))
    if due:
        due = parse_due(due)
        if not c.is_researcher and default and (parse_time(due) or earliest) < earliest:
            due = iso(earliest)  # an agent can't shorten the researcher's time to answer
    elif timeout and default:
        due = iso(earliest)
    cap = int(home.settings["decisions"]["daily_cap"])
    over = len(decisions_today(home)) >= cap
    rec = {"title": title, "why": why, "options": options, "recommend": recommend, "default": default,
           "due": due or "", "action": action, "blocks": list(blocks or []), "level": level, "state": "open",
           "over_cap": over, "batch": batch or [], "asked_by": c.agent}
    rec = stream_create(home.decisions_path, "D", 3, rec)
    home.event("Decision", rec["id"], f"{rec['id']} asked: {title}" + (" (over the daily attention cap)" if over else ""),
               report=True)
    return rec


def find_decision(home, did):
    d = next((x for x in decisions(home) if x["id"] == did.upper()), None)
    if not d:
        die(f"no decision {did}")
    return d


def amend_decision(home, did, blocks=None, withdraw=None):
    """Say what waits on an open decision, or take back one that no longer needs an answer. Its title, options and default
    never change: the researcher may be reading them."""
    c = caller()
    if not c.is_researcher and c.role != "director":
        die("only the director or the researcher changes a decision. Mail the director what should change")
    with file_lock(home.decisions_path.with_name(home.decisions_path.name + ".answer")):
        d = find_decision(home, did)
        if d["state"] != "open":
            die(f"{d['id']} is already {d['state']}")
        if withdraw is not None:
            why = clean(withdraw)
            if not why:
                die("say why it is withdrawn")
            stream_update(home.decisions_path, d["id"], {"state": "withdrawn", "withdrawn": {"why": why, "by": c.agent, "time": iso()}})
            home.event("Decision", d["id"], f"{d['id']} withdrawn: {why}", report=True)
        else:
            ids = sorted({b.upper() for b in blocks or []})
            for b in ids:
                (home.narr_dir if b.startswith("N") else home.exp_dir)(b)  # refuses an unknown id
            stream_update(home.decisions_path, d["id"], {"blocks": ids})
            home.event("Decision", d["id"], f"{d['id']} now holds {', '.join(ids) or 'nothing'}")
    return find_decision(home, did)


def answer_decision(home, did, key, why="", how="answered"):
    """Apply the chosen option, then close the decision. If the action fails, the decision stays open with its error.

    `how` is who closed it: answered (the researcher), decided (the decider, for a researcher who didn't answer) or
    defaulted (its due time passed). The researcher can overrule the last two by answering again.
    """
    c = caller()
    if how == "answered" and c.role != "researcher":
        die("only the researcher answers a decision")
    if how == "decided" and (c.role != "decider" or c.approved):
        die("only the decider answers for the researcher")
    if how not in ("answered", "defaulted", "decided"):
        die("a decision is answered, decided or defaulted")
    was = None
    with file_lock(home.decisions_path.with_name(home.decisions_path.name + ".answer")):
        d = find_decision(home, did)
        if how == "answered" and d["state"] in ("decided", "defaulted"):
            was = dict(d.get("answer") or {}, how=d["state"])
        elif d["state"] != "open":
            die(f"{d['id']} is already {d['state']}")
        opt = next((o for o in d["options"] if o["key"] == key.upper()), None)
        if not opt:
            die(f"{d['id']} has no option {key} (options: {', '.join(o['key'] for o in d['options'])})")
        if how == "defaulted":
            if d.get("level") != "L1" or opt["key"] != d.get("default"):
                die(f"{d['id']} has no default to apply")
            if opt.get("apply") and home.settings["policy"].get(d.get("action"), "L0") != "L1":
                die(f"{d['id']}: {d.get('action') or 'its action'} is no longer L1 here, so it waits for the researcher")
        if how == "decided":
            from .decider import answer_problem
            if len(clean(why).split()) < 4:
                die("say why, in a sentence the researcher can check: `lab.py decide D014 B \"...\"`")
            problem = answer_problem(home, d, opt)
            if problem:
                die(f"{d['id']} {opt['key']} isn't yours to choose: {problem}")
        if was and was.get("key") == opt["key"]:
            die(f"{d['id']} already stands at {opt['key']}; to clear it from your page, use `lab.py decider ok`")
        lvl = "L1" if how == "defaulted" else "L0"
        results = []
        try:
            apply = check_apply(home, opt.get("apply"), lvl, d.get("action", ""))
            batch = [check_apply(home, i.get("apply"), lvl, d.get("action", "")) for i in d.get("batch") or []
                     if i.get("apply") and opt["key"] == "A"]
            if apply:
                results.append(run_approved(home, apply, d["id"]))
            for b in batch:
                results.append(run_approved(home, b, d["id"]))
        except (Exception, SystemExit) as ex:  # whatever the action's failure, the decision must not close as if applied
            err = f"exit {ex.code}" if isinstance(ex, SystemExit) else (str(ex) if isinstance(ex, LabError) else f"{type(ex).__name__}: {ex}")
            stream_update(home.decisions_path, d["id"], {"error": err[:300], "failed_at": iso(), "failed_option": opt["key"]})
            home.event("Decision", d["id"], f"{d['id']} {opt['key']} could not be applied: {err[:200]}", report=True)
            die(f"{d['id']}: option {opt['key']} could not be applied, so the decision stays open: {err}")
        stream_update(home.decisions_path, d["id"], {"state": how, "answer": {"key": opt["key"], "why": clean(why),
                                                                              "by": c.agent, "time": iso()}, "error": "",
                                                     **({"overruled": was} if was else {})})
    # the event and the experiment log carry the choice, not the researcher's free text (it stays in the decision)
    text = f"{d['id']} {how if how != 'decided' else 'decided for the researcher'}: {opt['key']} ({opt['label']})"
    if was:
        text = f"{d['id']} overruled by the researcher: {opt['key']} ({opt['label']}), not {was.get('key')}"
        ran = next((o.get("apply") for o in d["options"] if o["key"] == was.get("key")), None)
        if ran:
            text += f". Undo what {was['key']} ran: lab.py {' '.join(ran)}"[:200]
    home.event("Decision", d["id"], text, report=True)
    if was:
        from .actions import mail_send
        mail_send(home, f"director-{home.id}", text + (f". Why: {clean(why)}" if why else "") + ". Change what was built on the first answer.",
                  ref=d["id"])
    for b in d.get("blocks", []):
        if re.fullmatch(r"E\d{3,}", b):
            dd = home.exp_dir(b, must=False)
            if dd:
                from .model import exp_log
                exp_log(home, dd, "Decision", text)
    return d, opt, results


def tick_decisions(home):
    """Apply the default of every L1 decision past its due time, while its action is still L1. L0 never defaults."""
    applied = []
    t = now()
    for d in decisions(home):
        if d["state"] != "open" or d.get("level") != "L1" or not d.get("default") or not d.get("due") or d.get("error"):
            continue
        if str((d.get("kept") or {}).get("by", "")).startswith("researcher"):
            continue  # they said they will answer it themselves
        due = parse_time(d["due"])
        if due and due <= t:
            try:
                with as_role("steward"):
                    answer_decision(home, d["id"], d["default"], "default applied at the due time", how="defaulted")
                applied.append(d["id"])
            except LabError:
                continue  # recorded on the decision; the researcher sees it open, with its error
    return applied


@contextlib.contextmanager
def as_role(role, approved=""):
    """Act in-process as `role`. `approved` marks a researcher's decision running its action; it is never an env var."""
    old = {k: os.environ.get(k) for k in ("LAB_ROLE", "LAB_AGENT", "LAB_HOME", "LAB_APPROVED")}
    os.environ["LAB_ROLE"] = role
    os.environ["LAB_AGENT"] = role if not approved else f"researcher ({approved})"
    os.environ.pop("LAB_APPROVED", None)
    tok = APPROVED.set(approved)
    try:
        yield
    finally:
        APPROVED.reset(tok)
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def run_approved(home, args, did):
    """Run a decision's action with the researcher's approval: the same lab command an agent would run."""
    from .cli import run
    if isinstance(args, str):
        args = shlex.split(args)
    args = ["--home", home.id] + list(args)
    with as_role("researcher", approved=did):
        return run(args, lab=home.lab)


# ---------------------------------------------------------------- directives

CONSTRAINTS = {"max_model_b": float, "max_gpus": int, "forbid_clusters": str, "forbid_templates": str}


def add_directive(home, text, source="", expires="", constraints=None, scope=""):
    c = caller()
    if not c.is_researcher:
        # A directive binds every agent and goes into every agent's prompt as the researcher's words, so an agent
        # can't write one: it asks the researcher to confirm the words, as an L0 decision.
        if not source:
            die("an agent proposes a directive only when quoting the researcher verbatim: give --source (where they said it)")
        args = ["directive", "add", " ".join(str(text).split()), "--source", source] + \
            (["--expires", expires] if expires else []) + \
            sum([["--constraint", f"{k}={v}"] for k, v in (constraints or {}).items()], [])
        words = " ".join(str(text).split()).split()
        quote = " ".join(words[:18]) + ("…" if len(words) > 18 else "")
        src = " ".join(str(source).split()[:8])
        return create_decision(home, "Record this as a standing instruction?", f"{c.agent}, quoting you ({src}): \"{quote}\"",
                               [{"key": "A", "label": "Yes: record it as a directive", "apply": args},
                                {"key": "B", "label": "No: that isn't what I meant", "apply": []}],
                               recommend="A", level="L0", action="objective.change")
    cons = {}
    for k, v in (constraints or {}).items():
        if k not in CONSTRAINTS:
            die(f"constraint {k!r} is not one of {', '.join(CONSTRAINTS)}")
        cons[k] = [x.strip() for x in v.split(",")] if CONSTRAINTS[k] is str else CONSTRAINTS[k](v)
    rec = {"text": " ".join(str(text).split()), "source": source or "researcher, at the keyboard",
           "expires": parse_due(expires) if expires else "", "scope": scope or home.id, "constraints": cons,
           "revoked": False}
    rec = stream_create(home.directives_path, "R", 2, rec)
    home.event("Directive", rec["id"], f"{rec['id']}: {rec['text']}", report=True)
    from .pages import render_home_md_directives
    render_home_md_directives(home)
    return rec


def revoke_directive(home, rid, why=""):
    require_researcher("revoking a directive")
    rows = directives(home)
    if not any(r["id"] == rid.upper() for r in rows):
        die(f"no directive {rid}")
    stream_update(home.directives_path, rid.upper(), {"revoked": True, "revoked_why": clean(why), "revoked_at": iso()})
    home.event("Directive", rid.upper(), f"{rid.upper()} revoked" + (f": {why}" if why else ""), report=True)
    from .pages import render_home_md_directives
    render_home_md_directives(home)


def require_researcher(what):
    if not caller().is_researcher:
        die(f"{what} is the researcher's call")


MODEL_SIZE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*[bB]\b")


def model_sizes(text):
    return [float(x) for x in MODEL_SIZE_RE.findall(str(text or ""))]


def directive_violations(home, card=None, gpus=0, cluster="", template=""):
    """Plans that break an active directive's machine-checkable constraints."""
    out = []
    for r in active_directives(home):
        cons = r.get("constraints") or {}
        if card is not None and "max_model_b" in cons:
            sizes = model_sizes(card.get("models", ""))
            if sizes and max(sizes) > cons["max_model_b"]:
                out.append(f"{r['id']} \"{r['text']}\": {card['id']} uses {max(sizes):g}B, above {cons['max_model_b']:g}B")
        if gpus and "max_gpus" in cons and gpus > cons["max_gpus"]:
            out.append(f"{r['id']} \"{r['text']}\": {gpus} GPUs, above {cons['max_gpus']}")
        if cluster and cluster in cons.get("forbid_clusters", []):
            out.append(f"{r['id']} \"{r['text']}\": cluster {cluster} is off limits")
        tname = template or (card or {}).get("template", "")
        if tname and tname in cons.get("forbid_templates", []):
            out.append(f"{r['id']} \"{r['text']}\": template {tname} is off limits")
    return out


# ---------------------------------------------------------------- moves

MOVE_ACTION = {"continue": None, "repair": "experiment.repair", "sharpen": "experiment.repair", "pivot": "hunch.adopt",
               "park": "experiment.repair", "drop": "experiment.drop", "narrow": "narrative.narrow",
               "fork": "narrative.fork", "merge": "narrative.merge"}


def record_move(home, move, target, reason, signal="", extra=None, level_=""):
    rec = {"time": iso(), "move": move, "target": target, "reason": clean(reason), "signal": signal,
           "by": caller().agent, "level": level_}
    rec.update(extra or {})
    append_jsonl(home.moves_path, rec)
    if signal:
        append_jsonl(home.signal_actions_path, {"id": signal, "state": "acted", "move": move, "time": iso(),
                                                "by": caller().agent, "reason": clean(reason)})
    return rec
