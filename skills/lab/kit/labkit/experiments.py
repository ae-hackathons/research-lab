"""Experiment operations: fields, hypotheses, registration, amendments, facts, steps, validity, verdicts, drops.

Each enforces the rules of docs/06 whoever calls it; the command line only parses arguments.
"""

from __future__ import annotations

from pathlib import Path

from .actions import activate_narrative_if_seed, file_hunch, set_exp_state
from .model import (EXP_RE, JUDGED, HYP_STATUSES, STATES, STEP_OUTCOMES, VERDICTS, all_reviews, caller, exp_log,
                    facts_path, find_claim, find_hyp, guard_write, load_card, load_facts, load_knowledge,
                    load_narrative, load_template, ladder_of, norm_hyp_id, norm_narr_id, save_card, split_claim)
from .pages import STATE_ORDER, check_budget, grace
from .util import clean, die, file_lock, iso, jaccard, read_json, tokens, write_json

TEXT_FIELDS = {"title": "title", "question": "question", "why": "why", "design": "design", "kill": "kill",
               "next": "next", "status": "status", "latest": "latest", "new_angle": "new_angle",
               "next_test": "next_test", "compute": "design_field", "models": "design_field"}
LIST_FIELDS = {"code", "depends_on", "cites", "serves", "knowledge"}
FROZEN_AFTER_REGISTRATION = {"question", "kill", "design"}


def open_exp(home, eid, force=False):
    d = home.exp_dir(eid)
    card = load_card(d)
    card["_dir"] = str(d)
    guard_write(home, card["id"], force=force)
    return d, card


def save(home, d, card):
    card.pop("_dir", None)
    save_card(home, d, card)


# ---------------------------------------------------------------- fields

def set_field(home, eid, field, value, force=False):
    d, card = open_exp(home, eid, force)
    if field in FROZEN_AFTER_REGISTRATION and card.get("registered"):
        die(f"{field} was frozen at registration ({card['registered']}); change it with an amendment (`lab.py amend`)")
    if field == "template":
        return change_template(home, d, card, value)
    if field.startswith("step."):
        return reword_step(home, d, card, field, value)
    if field in TEXT_FIELDS:
        card[field] = check_budget(home, field, value, TEXT_FIELDS[field])
    elif field in LIST_FIELDS:
        items = [x.strip() for x in str(value).split(",") if x.strip()]
        if field == "serves":
            for ref in items:
                if ref != "exploratory":
                    find_claim(home, ref)
            if card.get("pool") and items:
                die("a pool experiment serves no claim until it graduates (`lab.py graduate`)")
        card[field] = items
    elif field.startswith("design.") or field.startswith("design_fields."):
        name = field.split(".", 1)[1]
        template = load_template(home, card.get("template") or "ab")
        allowed = template.get("design_fields", [])
        if allowed and name not in allowed and not template.get("open_design"):
            die(f"the {template['name']} template's design fields are {', '.join(allowed)}")
        if card.get("registered"):
            die(f"design fields were frozen at registration; amend instead")
        card.setdefault("design_fields", {})[name] = check_budget(home, f"design field {name}", value, "design_field")
    elif field.startswith("answers.") or field.startswith("answer."):
        qid = field.split(".", 1)[1]
        from .pages import exp_questions
        qs = {q["id"]: q for q in exp_questions(home, load_template(home, card.get("template") or "ab"))}
        if qid not in qs:
            die(f"{qid} is not one of this home's page questions ({', '.join(qs)})")
        q = qs[qid]
        if q.get("builtin"):
            die(f"{qid} is a built-in question; set its field instead (`lab.py page {card['id']}` shows which)")
        limit = q.get("max_words")
        from .util import words
        if limit and words(value) > int(limit) + grace(limit):
            die(f"{qid} is {words(value)} words; the limit is {limit}")
        if q.get("type") == "select" and q.get("options") and value not in q["options"]:
            die(f"{qid} must be one of {', '.join(q['options'])}")
        card.setdefault("answers", {})[qid] = clean(value)
    elif field == "one_line":
        card.setdefault("plain", {})["one_line"] = check_budget(home, "one_line", value)
    elif field == "narrative":
        nid = norm_narr_id(value)
        n = load_narrative(home.narr_dir(nid))
        if n["state"] not in ("seed", "active", "paused"):
            die(f"{nid} is {n['state']}")
        if card.get("pool"):
            die("graduate a pool experiment with `lab.py graduate`")
        card["narrative"] = nid
    else:
        die(f"unknown field {field!r}. Fields: {', '.join(list(TEXT_FIELDS) + sorted(LIST_FIELDS))}, one_line, narrative, "
            "template, design.<name>, step.<n>.question|go|cost, answers.<question id>")
    save(home, d, card)
    if field in ("latest", "status") and value:
        home.event("Note", card["id"], f"{field}: {value}")
    return card


def change_template(home, d, card, name):
    """Another template for an experiment that isn't registered: its ladder, checks and design fields. Fields both templates
    have are kept. Once the critic has passed the design, only the director or the researcher may, since the template
    decides how strong the evidence can be."""
    from .actions import _missing_at, _missing_design_fields, enabled_template
    if card.get("registered"):
        die(f"{card['id']} was registered with the {card.get('template')} template; a different kind of test is a new experiment")
    new = enabled_template(home, name, card.get("pool"))
    old = card.get("template") or "ab"
    if new["name"] == old:
        die(f"{card['id']} already uses the {old} template")
    if design_review_passed(home, card["id"]) and caller().role not in ("researcher", "director"):
        die(f"the critic passed {card['id']} as {old}; ask the director to change its template now")
    fields, allowed = card.get("design_fields") or {}, new.get("design_fields", [])
    lost = {} if new.get("open_design") or not allowed else {k: v for k, v in fields.items() if k not in allowed}
    card["design_fields"] = {k: v for k, v in fields.items() if k not in lost}
    card["template"], card["ladder"] = new["name"], ladder_of(new)
    card["_dir"] = str(d)
    missing = _missing_design_fields(home, card) + _missing_at(home, card, "designed")
    if card.get("state") == "designed" and missing:
        card["state"] = "idea"
    save(home, d, card)
    text = f"Template changed from {old} to {new['name']}."
    if lost:
        text += " Design fields it doesn't have: " + " ".join(f"{k}: {v}." for k, v in lost.items())
    if missing:
        text += f" To fill before it is designed again: {', '.join(missing)}."
    exp_log(home, d, "Note", text)
    return card


def reword_step(home, d, card, field, value):
    """A ladder step in the experiment's own words, before registration freezes it: step.1.go, step.1.question, step.1.cost."""
    _, n, part = (field.split(".") + ["", ""])[:3]
    if part not in ("question", "go", "cost"):
        die("a step's parts are question, go and cost: `lab.py set E031 step.1.go \"...\"`")
    if card.get("registered"):
        die("the ladder was frozen at registration; change it with an amendment (`lab.py amend`)")
    s = next((s for s in card.get("ladder", []) if str(s.get("step")) == n), None)
    if not s:
        die(f"{card['id']} has no step {n} (steps: {', '.join(str(x.get('step')) for x in card.get('ladder', []))})")
    s[part] = check_budget(home, field, value, "step")
    save(home, d, card)
    return card


def plain(home, eid, kind, text="", remove=None, force=False):
    """The plain-words lists on the page: findings, limits, running."""
    d, card = open_exp(home, eid, force)
    p = card.setdefault("plain", {"one_line": "", "findings": [], "running": [], "limits": []})
    key = {"finding": "findings", "limit": "limits", "running": "running"}.get(kind)
    if not key:
        die("plain takes finding, limit or running")
    budget = {"findings": "finding", "limits": "limit", "running": "running"}[key]
    caps = home.settings.get("list_caps") or {}
    cap = {"findings": caps.get("findings", 10), "limits": caps.get("limits", 3), "running": caps.get("running", 5)}[key]
    lst = p.setdefault(key, [])
    if remove is not None:
        try:
            lst.pop(int(remove) - 1)
        except (ValueError, IndexError):
            die(f"no {kind} #{remove}")
    elif kind == "running" and text == "":
        lst.clear()
    else:
        text = check_budget(home, kind, text, budget)
        if len(lst) >= cap:
            die(f"{card['id']} already has {cap} {key} (the cap). Remove one (--remove N) or merge them")
        lst.append(text)
    save(home, d, card)
    if kind == "finding" and remove is None:
        exp_log(home, d, "Result", f"Finding: {text}")
    return card


# ---------------------------------------------------------------- hypotheses

def active_hyps(card):
    return [h for h in card.get("hypotheses", []) if h.get("status") not in ("dropped", "superseded")]


def hyp_add(home, eid, statement, claim="", prior=None, sense="supports", effect=None, amend="", hid=None, force=False):
    d, card = open_exp(home, eid, force)
    statement = check_budget(home, "hypothesis", statement)
    lim = int(home.settings["limits"]["hypotheses_per_experiment"])
    if len(active_hyps(card)) >= lim:
        home.event("Signal", card["id"], f"hypothesis-sprawl: a hypothesis past the limit of {lim} was refused")
        die(f"{card['id']} already tests {lim} hypotheses (the limit). Split: `lab.py new` a second experiment "
            "for this one, or drop one here")
    try:
        prior = float(prior)
        assert 0 <= prior <= 1
    except (TypeError, ValueError, AssertionError):
        die("--prior must be a probability in [0, 1], written before any data")
    if claim and claim != "exploratory":
        nid, cid = split_claim(claim)
        _, n, c = find_claim(home, claim)
        if c.get("cut"):
            die(f"{claim} was cut ({c.get('cut_reason')}); it takes no new evidence")
        if card.get("pool"):
            die("a pool experiment's hypotheses are exploratory until it graduates; leave out --claim")
        if card.get("narrative") and nid != card["narrative"] and nid not in card.get("secondary", []):
            card.setdefault("secondary", []).append(nid)
        claim = f"{nid}.{cid}"
    elif not claim:
        if not card.get("pool"):
            die("every hypothesis names the claim it is evidence for (--claim N02.C3), or says --claim exploratory")
        claim = ""
    else:
        claim = ""
    if sense not in ("supports", "refutes"):
        die("--sense is supports (holding is evidence for the claim) or refutes (holding is evidence against)")
    if hid:
        hid = norm_hyp_id(hid)
    else:
        nums = [int("".join(ch for ch in h["id"][1:] if ch.isdigit()) or 0) for h in card.get("hypotheses", [])]
        hid = f"H{max(nums, default=0) + 1}"
    if any(h["id"] == hid for h in card.get("hypotheses", [])):
        die(f"{hid} exists; registered wording never changes. Use a new id (e.g. {hid}b)")
    h = {"id": hid, "statement": statement, "claim": claim, "prior": prior, "sense": sense, "status": "draft",
         "result": "", "qualifier": "", "evidence": [], "seeds": 0, "families": [], "since": iso(), "registered_at": "",
         "post_hoc": False}
    if effect is not None:
        h["effect"] = float(effect)
    if card.get("registered"):
        if not amend:
            die("this experiment is registered: a new hypothesis needs --amend 'why it is added now, and whether data was seen'")
        h["status"], h["registered_at"] = "registered", iso()
        h["post_hoc"] = "seen" in amend.lower() and "not seen" not in amend.lower()
        pre = read_json(d / "PREREG.json", None) or die("PREREG.json is missing")
        pre["hypotheses"].append({"id": hid, "statement": statement, "claim": claim, "prior": prior, "sense": sense,
                                  "registered_at": h["registered_at"]})
        _amend(home, d, card, pre, f"Added {hid}: {amend}")
    card.setdefault("hypotheses", []).append(h)
    save(home, d, card)
    return card, hid


def hyp_set(home, eid, hid, status=None, result=None, qualifier=None, seeds=None, families=None, evidence=None,
            claim=None, force=False, sense=None):
    d, card = open_exp(home, eid, force)
    h, hid = find_hyp(card, hid)
    if not h:
        die(f"no {hid} in {card['id']}")
    old = h["status"]
    if status:
        if status not in HYP_STATUSES:
            die(f"status must be one of {', '.join(HYP_STATUSES)}")
        if status in JUDGED and not h.get("registered_at"):
            h["post_hoc"] = True
        if status == "registered" and not card.get("registered"):
            die("hypotheses are registered together, by `lab.py register`")
        h["status"] = status
        if status != old:
            h["since"] = iso()
    if result is not None:
        h["result"] = check_budget(home, "result", result)
    if qualifier is not None:
        h["qualifier"] = check_budget(home, "qualifier", qualifier)
    if seeds is not None:
        h["seeds"] = int(seeds)
    if families is not None:
        h["families"] = [x.strip() for x in str(families).split(",") if x.strip()]
    if evidence is not None:
        facts = load_facts(d)
        names = [x.strip() for x in str(evidence).split(",") if x.strip()]
        unknown = [x for x in names if x not in facts]
        if unknown:
            die(f"no such facts in {card['id']}: {', '.join(unknown)} (record them with `lab.py fact`)")
        h["evidence"] = names
    attached = False
    if claim is not None or sense is not None:
        if h.get("registered_at") and h.get("claim"):
            die("a registered hypothesis keeps its claim and sense; add an amended hypothesis instead")
        if claim and claim != "exploratory":
            find_claim(home, claim)
            nid, cid = split_claim(claim)
            h["claim"] = f"{nid}.{cid}"
        elif claim is not None:
            h["claim"] = ""
        if sense is not None:
            if sense not in ("supports", "refutes"):
                die("--sense is supports or refutes")
            h["sense"] = sense
        attached = bool(h.get("registered_at"))
    if status and h["status"] in JUDGED and not h.get("evidence") and h["status"] != "inconclusive":
        die(f"{hid} is judged {h['status']}: name the facts it rests on (--evidence name1,name2)")
    save(home, d, card)
    if attached:
        exp_log(home, d, "Note", f"{hid} attached to {h.get('claim') or 'no claim'} ({h.get('sense', 'supports')}) after registration")
    if status and (status != old or result is not None) and (status in JUDGED or status in ("dropped", "superseded")):
        exp_log(home, d, "Result" if status in JUDGED else "Note",
                f"{hid} {status}" + (f" ({h['result']})" if h.get("result") else "") +
                (f" · {h['qualifier']}" if h.get("qualifier") else "") + (" · post hoc" if h.get("post_hoc") else "") +
                (f" ▸ {h['claim']}" if h.get("claim") else ""), report=status in JUDGED)
    return card, h


# ---------------------------------------------------------------- registration

def design_review_passed(home, eid):
    rs = [r for r in all_reviews(home) if r.get("target") == eid and r.get("kind") == "design"]
    return any(r.get("state") == "closed" and r.get("verdict") == "pass" for r in rs)


def registration_blocks(home, card):
    """Everything that stops a registration, as plain sentences."""
    from .policy import directive_violations
    out = []
    if card.get("state") != "designed":
        out.append(f"it is {card.get('state')}; registration follows design (`lab.py state {card['id']} designed`)")
    if not card.get("kill"):
        out.append("no kill criterion (`lab.py set ... kill`)")
    drafts = [h for h in card.get("hypotheses", []) if h["status"] == "draft"]
    if not drafts:
        out.append("no draft hypotheses (`lab.py hyp add`)")
    if card.get("narrative") and not card.get("pool"):
        if not any(h.get("claim") for h in drafts):
            out.append("no hypothesis names a claim of its narrative")
    if home.settings["review"].get("design_required") and not design_review_passed(home, card["id"]):
        out.append("the critic's design review is not closed with a pass (`lab.py review open " + card["id"] + " --kind design`)")
    out += directive_violations(home, card=card)
    # known-fail: a design close to a recorded failure must name its new angle
    fails = [k for k in load_knowledge(home) if k["kind"] == "fails"]
    text = tokens(" ".join([card.get("question", ""), card.get("design", ""), card.get("title", "")]))
    for k in fails:
        if jaccard(text, tokens(k["claim"] + " " + k.get("evidence", ""))) >= 0.35 and not card.get("new_angle"):
            out.append(f"it looks like {k['id']} (\"{k['claim'][:60]}\"), which failed; name the new angle (`set new_angle`)")
    # judge-unvalidated: an LLM judge needs a cited instrument validation
    df = " ".join(str(v) for v in (card.get("design_fields") or {}).values()).lower()
    if any(w in df for w in ("llm judge", "llm-judge", "model judge", "judge model", "gpt-4 judge", "claude judge", "llm grader")):
        cited = [c for c in card.get("cites", []) if c.startswith("E")]
        ok = False
        for eid in cited:
            dd = home.exp_dir(eid, must=False)
            if dd:
                cc = load_card(dd)
                ok = ok or (cc.get("template") == "instrument" and cc.get("verdict") == "GO")
        if not ok:
            out.append("it scores with an LLM judge but cites no validated `instrument` experiment (GO)")
    return out


def register(home, eid, force=False):
    from .policy import gate
    d, card = open_exp(home, eid, force)
    if card.get("registered"):
        die(f"{card['id']} was registered at {card['registered']}; change it with `hyp add --amend` or `amend`")
    blocks = registration_blocks(home, card)
    if blocks:
        die(f"{card['id']} can't be registered yet: " + "; ".join(blocks))
    ok, info = gate(home, "experiment.register", f"Register {card['id']}?",
                    f"{card['id']} \"{card['title']}\" is designed and the critic passed it.",
                    ["register", card["id"]], target=card["id"])
    if not ok:
        return card, info
    if card.get("narrative"):
        n = load_narrative(home.narr_dir(card["narrative"]))
        if n["state"] == "seed":
            activate_narrative_if_seed(home, card["narrative"])
    t = iso()
    drafts = [h for h in card.get("hypotheses", []) if h["status"] == "draft"]
    for h in drafts:
        h["status"], h["registered_at"] = "registered", t
    pre = {"registered_at": t, "by": caller().agent, "question": card.get("question", ""), "kill": card["kill"],
           "design": card.get("design", ""), "design_fields": card.get("design_fields", {}), "template": card.get("template"),
           "ladder": [{k: s.get(k) for k in ("step", "question", "go")} for s in card.get("ladder", [])],
           "hypotheses": [{"id": h["id"], "statement": h["statement"], "claim": h.get("claim", ""), "prior": h["prior"],
                           "sense": h.get("sense", "supports"), "registered_at": t} for h in drafts],
           "amendments": []}
    from .data import opened
    early = [r["ref"] for r in opened(d) if r.get("before_registration")]
    if early:
        pre["results_read_before"] = early
    write_json(d / "PREREG.json", pre)
    card["registered"] = t
    card["state"] = "registered"
    card["reached"] = "registered" if STATE_ORDER.get(card.get("reached", "idea"), 0) < 2 else card["reached"]
    if not card.get("status"):
        card["status"] = "Registered; step 0 next"
    save(home, d, card)
    exp_log(home, d, "Registered", f"{', '.join(h['id'] for h in drafts)} registered with priors "
            f"{', '.join(str(h['prior']) for h in drafts)}. Kill: {card['kill']}" +
            (f" Stored results read before this: {', '.join(early)}" if early else ""), report=True)
    return card, info


def _amend(home, d, card, pre, text):
    pre.setdefault("amendments", []).append({"n": len(pre["amendments"]) + 1, "at": iso(), "text": clean(text),
                                             "by": caller().agent})
    write_json(d / "PREREG.json", pre)
    card["amendments"] = len(pre["amendments"])
    exp_log(home, d, "Amendment", text)


def amend(home, eid, text, force=False):
    d, card = open_exp(home, eid, force)
    pre = read_json(d / "PREREG.json", None)
    if not pre:
        die("not registered yet: change the card directly")
    _amend(home, d, card, pre, text)
    save(home, d, card)
    lim = int(home.settings["limits"]["amendments"])
    return card, card["amendments"] > lim


# ---------------------------------------------------------------- facts

def fact(home, eid, name, value, ci=None, seeds=None, n=None, unit="", source="", bounds=None, values=None, note="",
         force=False):
    import re
    d, card = open_exp(home, eid, force)
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", name):
        die("a fact's name is letters, digits, _ and -, starting with a letter (auroc_gain)")
    if not source:
        die("every fact names its source: the file, job or script it came from (--source results/run3.json)")
    try:
        val = float(value)
        if val.is_integer() and "." not in str(value):
            val = int(val)
    except ValueError:
        val = str(value)
    v = {"value": val, "source": source, "time": iso(), "by": caller().agent}
    if ci:
        lo, hi = float(ci[0]), float(ci[1])
        if lo > hi:
            lo, hi = hi, lo
        v["ci"] = [lo, hi]
    if seeds is not None:
        v["seeds"] = int(seeds)
    if n is not None:
        v["n"] = float(n) if "." in str(n) else int(n)
    if unit:
        v["unit"] = unit
    if bounds:
        v["bounds"] = [float(bounds[0]), float(bounds[1])]
    if values:
        v["values"] = [float(x) for x in values]
    if note:
        v["note"] = clean(note)
    src = Path(source)
    if not src.is_absolute():
        src = d / source
    if src.exists() and src.is_file():
        from .util import sha256_file
        v["sha256"] = sha256_file(src)
    if not card.get("registered") and card.get("hypotheses"):
        v["before_registration"] = True
    with file_lock(facts_path(d)):
        facts = load_facts(d)
        f = facts.setdefault(name, {"versions": []})
        prev = f["versions"][-1] if f["versions"] else None
        f["versions"].append(v)
        write_json(facts_path(d), facts)
    save(home, d, card)
    shown = f"{card['id']}:{name} = {value}" + (f" (95% CI {v['ci'][0]} to {v['ci'][1]})" if ci else "") + \
            (f", {seeds} seeds" if seeds is not None else "")
    if prev and prev.get("value") != val:
        shown += f" (was {prev['value']})"
    exp_log(home, d, "Fact", shown + f" · source {source}")
    return v, prev


# ---------------------------------------------------------------- ladder, validity, verdict

def step(home, eid, n, outcome, note="", force=False):
    d, card = open_exp(home, eid, force)
    if outcome not in STEP_OUTCOMES:
        die(f"a step's outcome is one of {', '.join(STEP_OUTCOMES)}")
    s = next((s for s in card.get("ladder", []) if str(s.get("step")) == str(n)), None)
    if not s:
        die(f"{card['id']} has no step {n} (steps: {', '.join(str(s.get('step')) for s in card.get('ladder', []))})")
    if outcome != "pending" and card.get("state") not in ("registered", "running", "paused"):
        die(f"steps run after registration; {card['id']} is {card.get('state')}")
    if s.get("approval") == "researcher" and outcome == "pass" and not caller().is_researcher and s.get("outcome") == "pending":
        pass  # approval concerns starting the next step, checked by `start_step`
    s["outcome"], s["note"], s["at"] = outcome, clean(note), iso()
    if card.get("state") == "registered" and outcome != "pending":
        set_exp_state(home, d, card, "running")
    save(home, d, card)
    exp_log(home, d, "Step", f"step {n} {outcome}" + (f": {note}" if note else ""), report=outcome == "fail")
    return card, s


def start_step(home, eid, n, force=False):
    """Mark the next step as started: within the run-slot limit, gated by the step policy and the step's approval."""
    from .policy import gate
    d, card = open_exp(home, eid, force)
    s = next((s for s in card.get("ladder", []) if str(s.get("step")) == str(n)), None)
    if not s:
        die(f"{card['id']} has no step {n}")
    prev = [x for x in card.get("ladder", []) if _num(x.get("step")) < _num(n)]
    if any(x.get("outcome") in ("pending", "fail") for x in prev) and not caller().is_researcher:
        die(f"step {n} waits for the steps before it to pass (or be skipped by the researcher)")
    action = "experiment.step"
    if s.get("approval") == "researcher" and not caller().is_researcher:
        from .policy import create_decision
        dd = create_decision(home, f"Run {card['id']} step {n}?", f"Step {n} ({s.get('question', '')}) needs your approval: {s.get('cost', '')}",
                             [{"key": "A", "label": f"Yes: run step {n}", "apply": ["step", card["id"], str(n), "--start"]},
                              {"key": "B", "label": "No: stop before this step", "apply": []}],
                             recommend="A", default=None, action=action, blocks=[card["id"]], level="L0")
        return card, dd
    ok, info = gate(home, action, f"Run {card['id']} step {n}?", f"Step {n}: {s.get('question', '')}",
                    ["step", card["id"], str(n), "--start"], target=card["id"])
    if not ok:
        return card, info
    if card.get("state") in ("registered", "paused"):
        set_exp_state(home, d, card, "running")
    s["started"] = iso()
    save(home, d, card)
    exp_log(home, d, "Launch", f"step {n} started: {s.get('question', '')}")
    return card, info


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def validity(home, eid, name, result, note="", force=False):
    d, card = open_exp(home, eid, force)
    if result not in ("pass", "fail", "pending"):
        die("a validity check's result is pass, fail or pending")
    template = load_template(home, card.get("template") or "ab")
    known = template.get("validity", [])
    if known and name not in known and not name.startswith("extra:"):
        die(f"the {template['name']} template's checks are {', '.join(known)} (prefix others with extra:)")
    card.setdefault("validity", {})[name] = {"result": result, "note": clean(note), "at": iso()}
    save(home, d, card)
    exp_log(home, d, "Failure" if result == "fail" else "Note", f"validity {name} {result}" + (f": {note}" if note else ""),
            report=result == "fail")
    return card


def verdict(home, eid, v, latest="", force=False):
    d, card = open_exp(home, eid, force)
    if v not in VERDICTS:
        die(f"a verdict is one of {', '.join(VERDICTS)}")
    if any(x.get("result") == "fail" for x in (card.get("validity") or {}).values()) and v != "INCONCLUSIVE":
        die("a validity check failed: the design, not the hypothesis, failed, so the verdict can only be INCONCLUSIVE")
    open_h = [h["id"] for h in active_hyps(card) if h["status"] in ("draft", "registered", "running")]
    if open_h:
        die(f"judge every hypothesis first ({', '.join(open_h)}: `lab.py hyp set ... holds|partial|fails|inconclusive`)")
    card["verdict"] = v
    if latest:
        card["latest"] = check_budget(home, "latest", latest)
    save(home, d, card)
    return card


def set_state(home, eid, state, reason="", force=False):
    d, card = open_exp(home, eid, force)
    if state == "dropped":
        die("drop with `lab.py drop`, which records why and names the next sharper test")
    if state == "registered":
        die("register with `lab.py register`")
    card.pop("_dir", None)
    card = set_exp_state(home, d, card, state, reason)
    return card


def drop(home, eid, why, next_test="", nothing_left="", verdict_="", signal="", force=False):
    """Drop an experiment. The steelman guard: a line from a hunch names its next sharper test, or says why nothing is left."""
    from .policy import gate, record_move, create_decision
    d, card = open_exp(home, eid, force)
    if card.get("state") in ("done", "dropped"):
        die(f"{card['id']} is already {card['state']}")
    from .decider import require_judged
    require_judged(home, card["id"])
    why = check_budget(home, "why", why, "why")
    if (card.get("hunch") or card.get("hunch_id")) and not (next_test or nothing_left):
        die("this line came from a hunch. A failed test kills the tested consequence, not the hunch: name the next sharper "
            "test (--next \"...\"), or say why nothing is left of the hunch (--nothing-left \"...\")")
    ok, info = gate(home, "experiment.drop", f"Drop {card['id']}?", f"{why}",
                    ["drop", card["id"], "--why", why] + (["--next", next_test] if next_test else []) +
                    (["--nothing-left", nothing_left] if nothing_left else []), target=card["id"])
    if not ok:
        return card, info, None
    card["next_test"] = check_budget(home, "next_test", next_test) if next_test else card.get("next_test", "")
    if verdict_:
        if verdict_ not in VERDICTS:
            die(f"a verdict is one of {', '.join(VERDICTS)}")
        card["verdict"] = verdict_
    for h in card.get("hypotheses", []):
        if h["status"] in ("draft", "registered", "running"):
            h["dropped_from"], h["status"], h["since"] = h["status"], "dropped", iso()
    card["latest"] = card.get("latest") or why
    card.pop("_dir", None)
    set_exp_state(home, d, card, "dropped", why)
    hunch = None
    if next_test:
        claims = sorted({h.get("claim") for h in card.get("hypotheses", []) if h.get("claim")})
        hunch = file_hunch(home, next_test, source="dead-end", parents=[card["id"]] + ([card["hunch_id"]] if card.get("hunch_id") else []),
                           narrative=card.get("narrative", ""), claims=claims, template=card.get("template", ""))
    elif nothing_left and card.get("hunch_id"):
        create_decision(home, f"Retire hunch {card['hunch_id']}?", f"{card['id']} dropped and the steelman found nothing left: {nothing_left}"[:300],
                        [{"key": "A", "label": "Yes: retire the hunch", "apply": ["hunch", "reject", card["hunch_id"], "--why", nothing_left]},
                         {"key": "B", "label": "No: keep it in the inbox", "apply": []}],
                        recommend="A", default=None, action="hunch.retire", blocks=[card["hunch_id"]], level="L0")
    record_move(home, "drop", card["id"], why, signal=signal, extra={"next": next_test or "", "hunch": hunch["id"] if hunch else ""},
                level_=info)
    return card, info, hunch


def graduate(home, eid, narrative, serves="", force=False):
    """A pool experiment that showed promise joins a narrative; its hypotheses can then name claims."""
    from .policy import gate
    d, card = open_exp(home, eid, force)
    if not card.get("pool"):
        die(f"{card['id']} is not in the exploration pool")
    template = load_template(home, card.get("template") or "ab")
    if template.get("pool_only"):
        die(f"a {template['name']} can't graduate; adopt its follow-up as a new experiment instead")
    nid = norm_narr_id(narrative)
    n = load_narrative(home.narr_dir(nid))
    if n["state"] not in ("seed", "active", "paused"):
        die(f"{nid} is {n['state']}")
    ok, info = gate(home, "hunch.adopt", f"Graduate {card['id']} into {nid}?", f"{card['id']} showed promise in the pool.",
                    ["graduate", card["id"], "--narrative", nid] + (["--serves", serves] if serves else []), target=card["id"])
    if not ok:
        return card, info
    card["pool"], card["narrative"], card["explore_deadline"] = False, nid, ""
    if serves:
        card["serves"] = [x.strip() for x in serves.split(",") if x.strip()]
    save(home, d, card)
    exp_log(home, d, "Pivot", f"Graduated from the exploration pool into {nid}", report=True)
    return card, info


def contributor(home, eid, name, kind, what="", cite="", force=False):
    d, card = open_exp(home, eid, force)
    if kind not in ("human", "agent", "external"):
        die("a contributor is human, agent or external")
    card.setdefault("contributors", []).append({"name": clean(name), "kind": kind, "what": clean(what), "cite": clean(cite)})
    save(home, d, card)
    return card
