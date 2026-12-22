"""The pages people read: an experiment's and a narrative's basic questions, answered in plain words.

The questions come from the home (`page.questions`, `page.narrative_questions`) and the template, so every
home can reword or add questions while the layout stays the same everywhere.
"""

from __future__ import annotations

import re
from pathlib import Path

from .util import clean, die, fmt, read_json, words, write_text

STATE_ORDER = {"idea": 0, "designed": 1, "registered": 2, "running": 3, "done": 4}

BUILTIN_EXP = {
    "one_line": {"ask": "In one line", "required_at": "registered", "budget": "one_line"},
    "find_out": {"ask": "What are we trying to find out?", "required_at": "designed", "budget": "question"},
    "why": {"ask": "Why does it matter?", "required_at": "designed", "budget": "why"},
    "bet": {"ask": "What did we bet?", "required_at": "registered", "computed": True},
    "how": {"ask": "How are we testing it?", "required_at": "designed", "budget": "design"},
    "found": {"ask": "What have we found?", "required_at": "done", "budget": "finding"},
    "changes": {"ask": "What does it change?", "required_at": "done", "computed": True},
    "limits": {"ask": "What doesn't it show?", "required_at": "done", "budget": "limit"},
    "next": {"ask": "What's next?", "required_at": "designed", "budget": "next"},
}
BUILTIN_NARR = {
    "one_line": {"ask": "In one line", "budget": "one_line"},
    "claiming": {"ask": "What are we claiming?", "budget": "thesis"},
    "care": {"ask": "Why would anyone care?", "budget": "narrative_why"},
    "have": {"ask": "What do we have?", "computed": True},
    "missing": {"ask": "What's missing?", "computed": True},
    "kill": {"ask": "What would kill it?", "budget": "kill"},
    "done_when": {"ask": "When is it done?", "computed": True},
    "paper": {"ask": "Where's the paper?", "computed": True},
}
QUESTION_TYPES = ["text", "list", "select", "fact", "link"]


def norm_question(q, builtin):
    if isinstance(q, str):
        if q not in builtin:
            die(f"page question {q!r} is not a built-in one ({', '.join(builtin)}); define it as an object with id and ask")
        return dict(builtin[q], id=q, builtin=True)
    q = dict(q)
    if not q.get("id"):
        die(f"a page question needs an id: {q}")
    if q["id"] in builtin:
        return dict(builtin[q["id"]], **q, builtin=True)
    q.setdefault("type", "text")
    q.setdefault("required_at", "done")
    if q["type"] not in QUESTION_TYPES:
        die(f"question {q['id']}: type must be one of {QUESTION_TYPES}")
    q["builtin"] = False
    return q


def exp_questions(home, template=None):
    qs = [norm_question(q, BUILTIN_EXP) for q in home.settings["page"]["questions"]]
    seen = {q["id"] for q in qs}
    for q in (template or {}).get("questions", []):
        q = norm_question(q, BUILTIN_EXP)
        if q["id"] not in seen:
            qs.append(q)
            seen.add(q["id"])
    return qs


def narr_questions(home):
    return [norm_question(q, BUILTIN_NARR) for q in home.settings["page"]["narrative_questions"]]


def reached(card):
    """The furthest state an experiment reached (dropped and paused keep what they had)."""
    r = card.get("reached") or card.get("state", "idea")
    return STATE_ORDER.get(r, 0)


# ---------------------------------------------------------------- experiment answers

def claims_of(card):
    out = []
    for c in card.get("serves", []) + [h.get("claim", "") for h in card.get("hypotheses", [])]:
        if c and c != "exploratory" and c not in out:
            out.append(c)
    return out


def exp_answer(home, card, q, facts=None):
    """The answer to one question, as {'text': str} or {'items': [...]}; empty when not answered yet."""
    qid = q["id"]
    p = card.get("plain") or {}
    if q.get("builtin"):
        if qid == "one_line":
            return {"text": p.get("one_line", "")}
        if qid == "find_out":
            return {"text": card.get("question", "")}
        if qid == "why":
            cl = claims_of(card)
            tail = f" Serves {', '.join(cl)}." if cl else (" Exploration pool." if card.get("pool") else "")
            return {"text": (card.get("why", "") + tail).strip() if card.get("why") else ""}
        if qid == "bet":
            items = []
            for h in card.get("hypotheses", []):
                if h.get("status") in ("dropped", "superseded"):
                    continue
                tag = h.get("claim") or "exploratory"
                sense = " (against)" if h.get("sense") == "refutes" else ""
                items.append(f"{h['id']}  {h['statement']}  prior {h.get('prior')}  ▸ {tag}{sense}")
            if card.get("kill"):
                items.append(f"Kill: {card['kill']}")
            return {"items": items if card.get("hypotheses") else []}
        if qid == "how":
            return {"text": card.get("design", "")}
        if qid == "found":
            return {"items": list(p.get("findings") or [])}
        if qid == "changes":
            items = []
            for c in claims_of(card):
                hs = [h for h in card.get("hypotheses", []) if h.get("claim") == c]
                judged = [f"{h['id']} {h['status']}" + (f" ({h['result']})" if h.get("result") else "") for h in hs
                          if h.get("status") in ("holds", "partial", "fails", "inconclusive")]
                if judged:
                    items.append(f"{c}: " + "; ".join(judged))
            return {"items": items}
        if qid == "limits":
            return {"items": list(p.get("limits") or [])}
        if qid == "next":
            return {"text": card.get("next", "")}
    val = (card.get("answers") or {}).get(qid, "")
    if q.get("type") == "fact" and val:
        f = (facts or {}).get(val)
        cur = f["versions"][-1] if f and f.get("versions") else None
        return {"text": f"{fact_text(cur)} (fact {card['id']}:{val})" if cur else f"{val} (no such fact yet)"}
    if q.get("type") == "list":
        return {"items": list(val) if isinstance(val, list) else [x for x in str(val).split("\n") if x.strip()]}
    return {"text": val if isinstance(val, str) else ", ".join(val)}


def answered(ans):
    return bool(ans.get("text")) or bool(ans.get("items"))


def fact_text(v):
    if not v:
        return ""
    s = fmt(v["value"]) if not isinstance(v["value"], str) else v["value"]
    if v.get("unit"):
        s += f" {v['unit']}"
    if v.get("ci"):
        s += f" (95% CI {fmt(v['ci'][0])} to {fmt(v['ci'][1])})"
    bits = []
    if v.get("seeds"):
        bits.append(f"{v['seeds']} seeds")
    if v.get("n"):
        bits.append(f"n={fmt(v['n'])}")
    return s + (f", {', '.join(bits)}" if bits else "")


def exp_page(home, card, template=None, facts=None):
    """The page as data: header, questions with answers, and what is missing."""
    qs = exp_questions(home, template)
    out, missing = [], []
    for q in qs:
        ans = exp_answer(home, card, q, facts)
        req = q.get("required_at", "done")
        due = req == "always" or reached(card) >= STATE_ORDER.get(req, 9)
        if due and not answered(ans) and not (q["id"] == "changes" and not claims_of(card)):
            missing.append(q["id"])
        out.append({"id": q["id"], "ask": q["ask"], "required_at": req, "due": due, **ans})
    step = current_step(card)
    return {"id": card["id"], "title": card.get("title", ""), "state": card.get("state"), "verdict": card.get("verdict", ""),
            "template": card.get("template", ""), "narrative": card.get("narrative", ""), "pool": card.get("pool", False),
            "claims": claims_of(card), "step": step, "steps": len(card.get("ladder", [])), "questions": out,
            "missing": missing}


def current_step(card):
    for s in card.get("ladder", []):
        if s.get("outcome", "pending") == "pending":
            return s.get("step")
    return None


def render_exp_page_md(home, card, template, facts):
    page = exp_page(home, card, template, facts)
    st = card.get("state", "")
    step = page["step"]
    head = f"{st}" + (f" · step {step} of {page['steps'] - 1}" if step is not None and st in ("registered", "running") else "")
    if card.get("verdict"):
        head += f" · verdict {card['verdict']}"
    where = card.get("narrative") or ("exploration pool" + (f", due {card['explore_deadline'][:16]}" if card.get("explore_deadline") else ""))
    lines = [f"# {card['id']} · {card.get('title', '')}", "",
             f"{head} · template `{card.get('template')}` · {where}" + (f" ▸ {', '.join(page['claims'])}" if page['claims'] else ""),
             "", "<!-- Generated by lab.py from card.json and the home's page questions. Edit with lab.py, not by hand. -->", ""]
    for q in page["questions"]:
        lines.append(f"## {q['ask']}")
        lines.append("")
        if q.get("items"):
            lines += [f"- {x}" for x in q["items"]]
        elif q.get("text"):
            lines.append(q["text"])
        else:
            lines.append("*Not answered yet.*" if q["due"] else "*Later.*")
        lines.append("")
    lines += ["---", "", "## Details", ""]
    if card.get("hunch"):
        lines += [f"**The hunch, verbatim:** {card['hunch']}", ""]
    df = card.get("design_fields") or {}
    if df:
        lines += ["**Design**", ""] + [f"- **{k.replace('_', ' ')}:** {v}" for k, v in df.items()] + [""]
    if card.get("ladder"):
        lines += ["**Ladder**", "", "| Step | Question | Cost | Go if | Outcome |", "|---|---|---|---|---|"]
        for s in card["ladder"]:
            lines.append(f"| {s.get('step')} | {cell(s.get('question'))} | {cell(s.get('cost'))} | {cell(s.get('go'))} | "
                         f"{s.get('outcome', 'pending')}{(': ' + cell(s.get('note'))) if s.get('note') else ''} |")
        lines.append("")
    if card.get("hypotheses"):
        lines += ["**Hypotheses**", "", "| Id | Claim | Statement | Prior | Status | Result |", "|---|---|---|---|---|---|"]
        for h in card["hypotheses"]:
            st = h.get("status", "") + (" (post hoc)" if h.get("post_hoc") else "")
            q = f" · {h['qualifier']}" if h.get("qualifier") else ""
            lines.append(f"| {h['id']} | {h.get('claim') or 'exploratory'} | {cell(h['statement'])} | {h.get('prior')} | {st} | "
                         f"{cell(h.get('result'))}{cell(q)} |")
        lines.append("")
    if facts:
        lines += ["**Facts**", "", "| Name | Value | Source |", "|---|---|---|"]
        for name, f in facts.items():
            cur = f["versions"][-1]
            lines.append(f"| `{card['id']}:{name}` | {cell(fact_text(cur))} | {cell(cur.get('source', ''))} |")
        lines.append("")
    if card.get("validity"):
        lines += ["**Validity checks:** " + ", ".join(f"{k} {v.get('result')}" for k, v in card["validity"].items()), ""]
    if card.get("contributors"):
        lines += ["**Contributors:** " + "; ".join(f"{c['name']} ({c['kind']}{', ' + c['what'] if c.get('what') else ''})"
                                                   for c in card["contributors"]), ""]
    lines += ["Records: [card.json](card.json) · [README.md](README.md) · [LOG.md](LOG.md) · "
              "[PREREG.json](PREREG.json) · [facts.json](facts.json)", ""]
    return "\n".join(lines)


def cell(s):
    return str(s or "").replace("|", "\\|").replace("\n", " ")


# ---------------------------------------------------------------- README blocks (as in v1)

def block(name, body):
    return f"<!-- lab:{name} (written by lab.py; edit with lab.py, not by hand) -->\n{body.rstrip()}\n<!-- /lab:{name} -->"


def replace_block(text, name, body):
    pat = re.compile(rf"<!-- lab:{name}\b.*?-->.*?<!-- /lab:{name} -->", re.S)
    new = block(name, body)
    if pat.search(text):
        return pat.sub(lambda _: new, text, count=1)
    return None


def prereg_block(d):
    pre = read_json(Path(d) / "PREREG.json", None)
    if not pre:
        return "*Not registered yet. `lab.py register` freezes the hypotheses here before any data.*"
    out = [f"Frozen {pre['registered_at']} by `lab.py register`, before any data. The registered wording below never changes;"
           " amendments add new hypotheses with their own time.", "",
           f"**Question:** {pre.get('question', '')}", "", f"**Kill criterion:** {pre.get('kill', '')}", "",
           "| Hyp. | Claim | Registered statement | Prior | Registered at |", "|---|---|---|---|---|"]
    for h in pre["hypotheses"]:
        out.append(f"| {h['id']} | {h.get('claim') or 'exploratory'} | {cell(h['statement'])} | {h['prior']} | {h['registered_at']} |")
    for a in pre.get("amendments", []):
        out.append(f"\n**Amendment {a['n']}** ({a['at']}): {a['text']}")
    return "\n".join(out)


def ladder_block(card):
    rows = ["| Step | Question | Cost | Go if | Outcome |", "|---|---|---|---|---|"]
    for s in card.get("ladder", []):
        rows.append(f"| {s.get('step')} | {cell(s.get('question'))} | {cell(s.get('cost'))} | {cell(s.get('go'))} | "
                    f"{s.get('outcome', 'pending')} |")
    return "\n".join(rows)


def render_experiment_files(home, d, card):
    from .model import load_facts, load_template
    try:
        template = load_template(home, card.get("template") or "ab")
    except Exception:
        template = {}
    facts = load_facts(d)
    write_text(d / "PAGE.md", render_exp_page_md(home, card, template, facts))
    readme = d / "README.md"
    if readme.exists():
        text = readme.read_text()
        for name, body in [("prereg", prereg_block(d)), ("ladder", ladder_block(card))]:
            new = replace_block(text, name, body)
            if new is not None:
                text = new
        write_text(readme, text)


def readme_skeleton(card, template):
    sections = template.get("readme") or [
        ["Why this ran", "- **Gap:** which claim or open question this closes, and why now.\n"
                         "- **Novel:** the literature check (date, queries, nearest work and how this differs).\n"
                         "- **Not already refuted:** knowledge entries that constrain it (K-ids), or what `lab.py find` turned up.\n"
                         "- **Discovery-shaped:** the outcome that would surprise us."],
        ["From hunch to test", "- **Hunch:** the words it came in (also in the card).\n"
                               "- **Mechanism:** if the hunch is true, what is happening underneath.\n"
                               "- **Testable consequence:** the smallest observable thing that must be true if the mechanism is. "
                               "A failed test kills this consequence, not the hunch."],
        ["Design", "The design in full: what the template asks for (`lab.py template show "
                   f"{template.get('name', 'ab')}`), what is held constant, how the interval is computed."],
        ["What would make this run worthless", "The result that means the design, not the hypothesis, failed."],
        ["What each outcome would mean", "| Outcome | Reading | Next step |\n|---|---|---|\n| Holds | | |\n| Fails | | |\n| Mixed / inconclusive | | |"],
        ["Results", "Pending. Written after the run: numbers as facts (`lab.py fact`), per step, judged against the registered "
                    "predictions. Registered misses are listed by id."],
    ]
    out = [f"# {card['id']}: {card['title']}", "",
           "The prose record. The page people read is [PAGE.md](PAGE.md); the machine record is [card.json](card.json). "
           "Everything above **Results** is written before the run.", ""]
    for title, body in sections:
        out += [f"## {title}", "", body, ""]
        if title == "Design":
            out += ["## Baby steps", "", block("ladder", ladder_block(card)), "",
                    "## Pre-registration", "", block("prereg", "*Not registered yet.*"), ""]
    return "\n".join(out)


# ---------------------------------------------------------------- narrative pages

def narr_answer(home, n, q, ctx):
    qid = q["id"]
    if not q.get("builtin"):
        return {"text": (n.get("answers") or {}).get(qid, "")}
    if qid == "one_line":
        return {"text": n.get("one_line", "")}
    if qid == "claiming":
        return {"text": n.get("thesis", "")}
    if qid == "care":
        return {"text": n.get("why", "")}
    if qid == "kill":
        return {"text": n.get("kill", "")}
    if qid == "have":
        items = []
        for c in n.get("claims", []):
            st = ctx["status"].get(c["id"], {}).get("status", "open")
            mark = "~~" if c.get("cut") else ""
            items.append(f"{c['id']} {c['role']}: {mark}{c['statement']}{mark} · {st}")
        return {"items": items}
    if qid == "missing":
        items = []
        for c in n.get("claims", []):
            st = ctx["status"].get(c["id"], {}).get("status", "open")
            if not c.get("cut") and st not in ("supported",):
                info = ctx["status"].get(c["id"], {})
                need = c.get("still_needed")
                if not need:
                    shorts = [s_ for e in info.get("evidence", []) for s_ in e.get("short", [])]
                    seen = []
                    for s_ in shorts:
                        if s_ not in seen:
                            seen.append(s_)
                    parts = []
                    if st in ("weak",) and seen:
                        parts.append("evidence short of the bar: " + ", ".join(seen[:3]))
                    if st == "refuted":
                        parts.append("refuted: narrow the thesis, cut the claim, or drop the narrative")
                    if st == "contested":
                        parts.append("evidence on both sides: a deciding experiment")
                    if info.get("targeting"):
                        parts.append("testing in " + ", ".join(info["targeting"][:3]))
                    need = "; ".join(parts) or "no test planned yet"
                items.append(f"{c['id']} ({st}): {need}")
        for h in ctx.get("hunches", [])[:3]:
            items.append(f"queued: {h['id']} {h['text'][:80]}")
        return {"items": items[:5]}
    if qid == "done_when":
        core = [c for c in n.get("claims", []) if c["role"] == "core" and not c.get("cut")]
        sup = [c for c in core if ctx["status"].get(c["id"], {}).get("status") == "supported"]
        return {"text": f"When every core claim is supported, none is contested, and the red-team review is answered. "
                        f"Now: {len(sup)} of {len(core)} core claims supported." if core else "No core claims yet."}
    if qid == "paper":
        return {"text": ctx.get("paper", "not started")}
    return {"text": ""}


def render_narrative_files(home, d, n):
    from .evidence import narrative_status
    ctx = narrative_status(home, n)
    qs = narr_questions(home)
    lines = [f"# {n['id']} · {n.get('title', '')}", "",
             f"{ctx['stage']} · objective v{n.get('objective_version')} · since {n.get('created', '')[:10]}", "",
             "<!-- Generated by lab.py from narrative.json and the home's narrative questions. -->", ""]
    for q in qs:
        ans = narr_answer(home, n, q, ctx)
        lines += [f"## {q['ask']}", ""]
        if ans.get("items"):
            lines += [f"- {x}" for x in ans["items"]]
        else:
            lines.append(ans.get("text") or "*Not answered yet.*")
        lines.append("")
    if len(n.get("history", [])) > 1:
        lines += ["## Thesis history", ""] + [f"- v{h['version']} ({h['time'][:10]}): {h['thesis']} *{h.get('reason', '')}*"
                                               for h in n["history"]] + [""]
    write_text(d / "PAGE.md", "\n".join(lines))


def grace(limit):
    """A tenth over a word limit is let through: it reads the same, and a refusal costs an agent a whole turn."""
    return max(1, round(int(limit) * 0.1))


def check_budget(home, field, text, budget_key=None):
    """Refuse text over its word budget, saying by how much."""
    key = budget_key or field
    limit = home.settings["word_budgets"].get(key)
    if limit and words(text) > limit + grace(limit):
        die(f"{field} is {words(text)} words; the limit is {limit}. Shorten it by {words(text) - limit} "
            f"(the detail belongs in README.md or the log).")
    if key == "design":
        from .util import sentences
        if sentences(text) > 3:
            die(f"design is {sentences(text)} sentences; the limit is 3. The full design belongs in README.md.")
    return clean(text)


# ---------------------------------------------------------------- HOME.md

def render_home_md(home):
    """HOME.md: the researcher's prose, with generated blocks for the objective and the active directives."""
    from .model import active_directives
    obj = home.json.get("objective") or {}
    ob = [f"**Mode:** {obj.get('mode', '')} · **Horizon:** {obj.get('horizon', '')} · **Deliverable:** {obj.get('deliverable', '')}"
          f" · **Version:** {obj.get('version', 0)} · **Preset:** {home.settings['preset']}", ""]
    ob.append(f"**Goal:** {obj.get('goal') or '*not written yet: `lab.py objective set --goal ...`*'}")
    if obj.get("a") or obj.get("b"):
        ob.append(f"\n**Linking:** {obj.get('a', '?')} ↔ {obj.get('b', '?')}")
    if obj.get("metric"):
        ob.append(f"\n**Metric:** {obj['metric']}")
    ob.append(f"\n**The bar:** {obj.get('bar') or '*not written yet*'}")
    if obj.get("until"):
        ob.append(f"\n**Until:** {obj['until']}")
    oos = home.json.get("out_of_scope") or []
    if oos:
        ob += ["", "**Out of scope:**"] + [f"- {x}" for x in oos]
    dirs = active_directives(home)
    db = [f"- **{r['id']}** \"{r['text']}\" *({r.get('source', '')}{', until ' + r['expires'][:16] if r.get('expires') else ''})*"
          for r in dirs] or ["*None active.*"]
    path = home.home_md
    if path.exists():
        text = path.read_text()
    else:
        text = (f"# {home.title}\n\nThis home's charter. The blocks below are written by lab.py; everything else is yours: "
                f"the context, the glossary, what a good result looks like.\n\n## Objective\n\n{block('objective', '')}\n\n"
                f"## Directives\n\n{block('directives', '')}\n\n## Context\n\n*Why this home exists, in the researcher's words.*\n\n"
                f"## Glossary\n\n*Terms this home uses.*\n")
    for name, body in (("objective", "\n".join(ob)), ("directives", "\n".join(db))):
        new = replace_block(text, name, body)
        text = new if new is not None else text + f"\n\n{block(name, body)}\n"
    write_text(path, text)


render_home_md_directives = render_home_md
