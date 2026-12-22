"""The operations that change records, shared by the command line, decisions and moves.

Every rule that must hold whoever acts (no orphans, limits, state transitions) lives here, once.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from .model import (CLAIM_ROLES, HUNCH_SOURCES, KNOW_KINDS, NARR_STATES, STATES, VERDICTS, all_cards, all_narratives,
                    caller, exp_log, guard_write, hunches, load_card, load_knowledge, load_narrative, load_template,
                    mail_path, mailbox, mkdir_next, new_card, new_narrative, norm_narr_id, save_card, save_knowledge,
                    save_narrative, stream_create, stream_update)
from .pages import STATE_ORDER, check_budget, readme_skeleton
from .util import append_jsonl, clean, die, file_lock, iso, now, parse_time, slugify, write_text

OPEN_NARR = ("seed", "active", "paused")


# ---------------------------------------------------------------- experiments

def enabled_template(home, name, pool=False):
    template = load_template(home, name or "ab")
    if template["name"] not in home.settings.get("templates", []) and template["name"] not in _home_template_names(home):
        die(f"template {template['name']!r} is not enabled in home {home.id} (home.json `templates`)")
    if template.get("pool_only") and not pool:
        die(f"a {template['name']} experiment can only live in the exploration pool (--pool): it can't support a claim")
    return template


def create_experiment(home, slug, title, template_name, narrative="", pool=False, hunch="", hunch_id="", serves=()):
    """A new experiment, from a template, under a narrative or in the exploration pool. Never an orphan."""
    slug = slugify(slug)
    title = check_budget(home, "title", title)
    template = enabled_template(home, template_name, pool)
    if narrative:
        nid = norm_narr_id(narrative)
        n = load_narrative(home.narr_dir(nid))
        if n["state"] not in OPEN_NARR:
            die(f"{nid} is {n['state']}; new experiments go to an open narrative or the pool")
        narrative = nid
    elif not pool:
        die("every experiment serves a narrative (--narrative N02) or sits in the exploration pool (--pool)")
    eid, d = mkdir_next(home.experiments_dir, "E", 3, slug, home.exp_ids())
    card = new_card(home, eid, slug, title, template, narrative, pool, hunch, hunch_id)
    card["serves"] = list(serves or [])
    if pool:
        ttl = float(home.settings["limits"]["exploration"]["ttl_hours"])
        card["explore_deadline"] = iso(now() + dt.timedelta(hours=ttl))
    write_text(d / "README.md", readme_skeleton(card, template))
    write_text(d / "LOG.md", f"# {eid} log\n\nAppend-only. One line per event, written by `lab.py log`.\n\n")
    c = caller()
    if c.role in ("runner", "scout"):  # who makes it works on it; a director's is free for the runner
        from .model import lease_take
        lease_take(home, eid, quiet=True)
    save_card(home, d, card)
    exp_log(home, d, "Hunch" if hunch else "Note", f"Hunch: {hunch}" if hunch else f"Created: {title}")
    return eid, d, card


def _home_template_names(home):
    """Templates the home or the lab added themselves (kit templates must be enabled in home.json)."""
    names = set()
    for root in (home.templates_dir, home.lab.templates_dir):
        if root.exists():
            names |= {d.name for d in root.iterdir() if (d / "template.json").exists()}
    return names


def running_counts(home, cards=None):
    cards = all_cards(home) if cards is None else cards
    per_narr, pool = {}, 0
    for c in cards:
        if c.get("state") == "running":
            if c.get("pool"):
                pool += 1
            elif c.get("narrative"):
                per_narr[c["narrative"]] = per_narr.get(c["narrative"], 0) + 1
    return per_narr, pool


def check_run_slot(home, card):
    per_narr, pool = running_counts(home)
    lim = home.settings["limits"]
    if card.get("pool"):
        if pool >= int(lim["exploration"]["max_running"]):
            die(f"the exploration pool already runs {pool} (limit {lim['exploration']['max_running']}); "
                "graduate or close one first")
    elif card.get("narrative"):
        k = per_narr.get(card["narrative"], 0)
        if k >= int(lim["running_per_narrative"]):
            die(f"{card['narrative']} already runs {k} experiments (limit {lim['running_per_narrative']}); "
                "wait for one to finish, or ask the researcher to raise the limit")


def set_exp_state(home, d, card, state, reason=""):
    if state not in STATES:
        die(f"state must be one of {', '.join(STATES)}")
    old = card.get("state")
    if state == old:
        return card
    if state == "done":
        if not card.get("verdict"):
            die("set the verdict first (lab.py verdict EXX GO|NO-GO|MIXED|INCONCLUSIVE), and `latest`: the Done row copies it")
        missing = _missing_at(home, card, "done")
        if missing:
            die(f"the page isn't complete for done: answer {', '.join(missing)} (lab.py page {card['id']} shows them)")
    if state in ("registered",) and old not in ("designed",):
        die("register with `lab.py register`, from the designed state")
    if state == "designed":
        missing = _missing_at(home, card, "designed") + _missing_design_fields(home, card)
        if missing:
            die(f"not designed yet: fill {', '.join(missing)}")
    if state == "running" and old != "running":
        if old not in ("registered", "paused"):
            die(f"an experiment runs after registration (it is {old})")
        check_run_slot(home, card)
    card["state"] = state
    if state == "dropped":
        card["dropped_from"] = old  # so `revive` can put it back where it was
    if STATE_ORDER.get(state, -1) > STATE_ORDER.get(card.get("reached", "idea"), 0):
        card["reached"] = state
    if state == "done":
        card["done_at"] = iso()
        exp_log(home, d, "Done", f"{card['verdict']}: {card.get('latest') or card.get('status') or ''}", report=True)
    elif state == "dropped":
        card["dropped_why"] = clean(reason)
        exp_log(home, d, "Dropped", reason or card.get("latest") or "dropped", report=True)
    elif state == "paused":
        exp_log(home, d, "Note", f"Paused: {reason}" if reason else "Paused")
    save_card(home, d, card)
    return card


def revive(home, target, why):
    """Undo a drop: an experiment goes back to the state it was dropped from, with its registration and hypotheses as they
    were; a narrative comes back with the experiments that were dropped along with it."""
    from .model import all_cards, caller, guard_write, load_narrative, norm_exp_id
    c = caller()
    if not (c.is_researcher or c.role in ("director", "decider")):
        die("the researcher, the director or the decider brings a dropped line back")
    why = clean(why)
    if not why:
        die("say why it comes back")
    if target.upper().startswith("N"):
        d = home.narr_dir(target.upper())
        n = load_narrative(d)
        guard_write(home, n["id"])
        if n["state"] != "dropped":
            die(f"{n['id']} is {n['state']}, not dropped")
        was_active = any(s.get("state") == "active" for s in n.get("state_history") or [])
        narrative_set_state(home, d, n, "active" if was_active else "seed", why)
        mark = f"its narrative {n['id']} was dropped"
        return [n["id"]] + [revive_exp(home, x, why) for x in all_cards(home)
                            if x.get("state") == "dropped" and str(x.get("dropped_why", "")).startswith(mark)]
    d = home.exp_dir(norm_exp_id(target))
    guard_write(home, norm_exp_id(target))
    card = load_card(d)
    if card.get("state") != "dropped":
        die(f"{card['id']} is {card.get('state')}, not dropped")
    return [revive_exp(home, dict(card, _dir=str(d)), why)]


def revive_exp(home, card, why):
    d = Path(card.pop("_dir"))
    back = card.pop("dropped_from", "") or ("registered" if card.get("registered") else card.get("reached") or "idea")
    card["state"] = "registered" if back == "running" and card.get("registered") else back  # it starts again from its run slot
    card.pop("dropped_why", None)
    for h in card.get("hypotheses", []):
        if h.get("status") == "dropped" and h.get("dropped_from"):
            h["status"], h["since"] = h.pop("dropped_from"), iso()
    exp_log(home, d, "Note", f"Brought back: {why}", report=True)
    save_card(home, d, card)
    return card["id"]


def _missing_at(home, card, state):
    from .pages import exp_page
    from .model import load_facts
    tmp = dict(card, reached=state)
    template = load_template(home, card.get("template") or "ab")
    page = exp_page(home, tmp, template, load_facts(card.get("_dir") or home.exp_dir(card["id"])))
    return page["missing"]


def _missing_design_fields(home, card):
    template = load_template(home, card.get("template") or "ab")
    df = card.get("design_fields") or {}
    return [f"design field {f}" for f in template.get("design_fields", []) if not df.get(f)]


def activate_narrative_if_seed(home, nid):
    if not nid:
        return
    d = home.narr_dir(nid, must=False)
    if not d:
        return
    n = load_narrative(d)
    if n["state"] == "seed":
        narrative_set_state(home, d, n, "active", "its first experiment was registered", internal=True)


# ---------------------------------------------------------------- narratives

def narrative_create(home, slug, title, thesis, why="", kill="", scope="", one_line="", parent=""):
    slug = slugify(slug)
    title = check_budget(home, "narrative title", title, "narrative_title")
    thesis = check_budget(home, "thesis", thesis)
    why = check_budget(home, "why", why, "narrative_why")
    kill = check_budget(home, "kill", kill)
    scope = check_budget(home, "scope", scope)
    one_line = check_budget(home, "one_line", one_line)
    nid, d = mkdir_next(home.narratives_dir, "N", 2, slug, [x.name.split("-")[0] for x in home.narr_dirs()])
    n = new_narrative(home, nid, slug, title, thesis, why, kill, scope, one_line, parent)
    write_text(d / "NARRATIVE.md", f"# {nid}: {n['title']}\n\nThe thinking behind the thesis, in prose. Owned by the director.\n")
    (d / "paper").mkdir(exist_ok=True)
    save_narrative(home, d, n)
    home.event("Narrative", nid, f"Seeded {nid}: {n['title']}", report=True)
    return nid, d, n


def active_count(home):
    return sum(1 for n in all_narratives(home) if n["state"] in ("active", "paused"))


def narrative_set_state(home, d, n, state, reason, internal=False):
    if state not in NARR_STATES:
        die(f"state must be one of {', '.join(NARR_STATES)}")
    old = n["state"]
    if state == old:
        return n
    if state == "active" and old == "seed":
        lim = int(home.settings["limits"]["active_narratives"])
        if active_count(home) >= lim:
            die(f"the home already has {lim} active narratives (the limit); this one waits as a seed, "
                "or replace one (a decision)")
        if len([c for c in n["claims"] if not c.get("cut")]) < 2 or not n.get("kill"):
            die(f"{n['id']} needs at least two claims and a kill criterion before it is active")
    if state == "complete":
        c = caller()
        if not c.is_researcher:
            die("only the researcher marks a narrative complete (approves its paper)")
        from .paper import approval_problems
        probs = approval_problems(home, d, n)
        if probs:
            die("can't approve yet: " + "; ".join(probs))
    n["state"] = state
    n.setdefault("state_history", []).append({"time": iso(), "state": state, "reason": clean(reason), "by": caller().agent})
    save_narrative(home, d, n)
    home.event("Narrative", n["id"], f"{n['id']} {old} → {state}: {reason}", report=not internal or state != "active")
    return n


def narrative_narrow(home, d, n, thesis, cut, reason):
    thesis = check_budget(home, "thesis", thesis)
    for cid in cut:
        c = next((c for c in n["claims"] if c["id"] == cid), None)
        if not c:
            die(f"no claim {cid} in {n['id']}")
        c["cut"], c["cut_reason"] = True, clean(reason)
    n["thesis"] = thesis
    v = len(n.get("history", [])) + 1
    n.setdefault("history", []).append({"time": iso(), "version": v, "thesis": thesis, "reason": clean(reason),
                                        "cut": list(cut)})
    save_narrative(home, d, n)
    home.event("Pivot", n["id"], f"{n['id']} narrowed (v{v}): {reason}", report=True)
    return n


def claim_add(home, d, n, statement, role="core", scope="", general=False, strength=None, still_needed="", figure=""):
    if role not in CLAIM_ROLES:
        die(f"role must be core or supporting")
    statement = check_budget(home, "claim", statement)
    if role == "core" and len([c for c in n["claims"] if c["role"] == "core" and not c.get("cut")]) >= 5:
        die("a narrative has at most 5 core claims; make this one supporting, or fork a narrative")
    if len([c for c in n["claims"] if not c.get("cut")]) >= 8:
        die("a narrative has at most 8 claims; fork or narrow")
    cid = f"C{max([int(c['id'][1:]) for c in n['claims']], default=0) + 1}"
    n["claims"].append({"id": cid, "statement": statement, "role": role, "scope": check_budget(home, "scope", scope),
                        "general": bool(general), "strength_bar": strength or {},
                        "still_needed": check_budget(home, "still_needed", still_needed), "figure": clean(figure),
                        "cut": False, "cut_reason": "", "override": None, "created": iso()})
    if cid not in n.setdefault("arc", []):
        n["arc"].append(cid)
    save_narrative(home, d, n)
    return cid


# ---------------------------------------------------------------- hunches

def file_hunch(home, text, source=None, parents=(), narrative="", claims=(), template="", cost=None, quiet=False):
    from .ideas import novelty, score_hunch
    c = caller()
    source = source or ("researcher" if c.role == "researcher" else "agent")
    if source not in HUNCH_SOURCES:
        die(f"source must be one of {', '.join(HUNCH_SOURCES)}")
    text = check_budget(home, "hunch", text)
    same = next((h for h in hunches(home) if h.get("text", "").lower() == text.lower() and h.get("state") not in ("rejected", "merged")), None)
    if same and source in ("researcher", "agent"):
        die(f"{same['id']} already says exactly this ({same.get('state')})")
    if source != "researcher":
        day = iso()[:10]
        if narrative:
            today = [h for h in hunches(home) if h.get("narrative") == narrative and h.get("source") != "researcher"
                     and h.get("time", "")[:10] == day]
            cap = int(home.settings["limits"]["hunches_per_narrative_per_day"])
            if len(today) >= cap:
                die(f"{narrative} already got {cap} auto-hunches today (the limit); rank the inbox instead")
    rec = {"text": text, "source": source, "parents": list(parents), "narrative": narrative or "",
           "claims": list(claims), "template": template or "", "est_cost": cost or {}, "state": "inbox",
           "objective_version": home.objective_version}
    rec["novelty"] = novelty(home, text)
    rec["score"] = score_hunch(home, rec)
    rec = stream_create(home.hunches_path, "I", 3, rec)
    home.event("Hunch", rec["id"], f"{rec['id']} ({source}): {text}", report=source == "researcher")
    enforce_inbox_cap(home)
    return rec


def enforce_inbox_cap(home):
    cap = int(home.settings["limits"]["inbox"])
    inbox = [h for h in hunches(home) if h.get("state") == "inbox"]
    if len(inbox) <= cap:
        return []
    inbox.sort(key=lambda h: (h.get("source") == "researcher", (h.get("score") or {}).get("value", 0)))
    parked = []
    for h in inbox[: len(inbox) - cap]:
        if h.get("source") == "researcher":
            continue
        stream_update(home.hunches_path, h["id"], {"state": "parked", "reason": f"inbox over its cap of {cap}"})
        parked.append(h["id"])
    return parked


def hunch_set_state(home, hid, state, reason="", extra=None):
    recs = hunches(home)
    h = next((x for x in recs if x["id"] == hid.upper()), None)
    if not h:
        die(f"no hunch {hid}")
    upd = {"state": state, "reason": clean(reason)}
    upd.update(extra or {})
    stream_update(home.hunches_path, h["id"], upd)
    home.event("Hunch", h["id"], f"{h['id']} {state}" + (f": {reason}" if reason else ""))
    return h


# ---------------------------------------------------------------- knowledge

def know_add(home, kind, claim, evidence="", strength="", exps=(), claims=()):
    if kind not in KNOW_KINDS:
        die(f"kind must be one of {', '.join(KNOW_KINDS)}")
    with file_lock(home.knowledge_path):
        entries = load_knowledge(home)
        kid = f"K{max([int(e['id'][1:]) for e in entries], default=0) + 1:02d}"
        e = {"id": kid, "kind": kind, "claim": clean(claim), "evidence": clean(evidence), "strength": clean(strength),
             "exps": list(exps), "claims": list(claims), "since": iso(), "by": caller().agent}
        entries.append(e)
        save_knowledge(home, entries)
    home.event("Knowledge", kid, f"{kid} ({kind}): {claim}", report=kind in ("holds", "fails"))
    return e


# ---------------------------------------------------------------- mail

def mail_send(home, to, text, ref=""):
    msg = {"time": iso(), "from": caller().agent, "to": to, "text": clean(text), "ref": ref}
    append_jsonl(mail_path(home, to), msg)
    home.event("Mail", to, f"to {to}: {text}")
    return msg


def mail_done(home, agent, n, reply=""):
    """Mark message `n` of a mailbox as dealt with. A reply goes to whoever sent it."""
    m = next((m for m in mailbox(home, agent) if m["n"] == int(n)), None)
    if not m:
        die(f"{agent} has no message {n}")
    if m["state"] == "done":
        die(f"message {n} was already dealt with at {m['done_at'][:16]}")
    reply = clean(reply)
    if reply and not str(m["from"]).startswith(agent) and m["from"] != caller().agent:  # the sender may take its own back
        mail_send(home, m["from"], f"{reply} (re: your message of {m['time'][:16]}Z)", ref=m["time"])
    append_jsonl(mail_path(home, agent), {"time": iso(), "from": caller().agent, "to": agent, "done": m["n"], "text": reply})
    home.event("Mail", agent, f"{agent}'s message {n} from {m['from']} was dealt with")
    return m


def runner_of(card):
    return f"runner-{card['id']}"
