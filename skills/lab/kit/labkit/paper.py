"""From narrative to paper: outline, draft, fact-bound build, number check, scope lint, attribution, approval (docs/12)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

from .evidence import narrative_status
from .model import (all_cards, all_reviews, caller, load_facts, load_narrative, norm_narr_id, save_narrative)
from .util import clean, die, fmt, iso, read_json, sentences, signed, write_json, write_text

REF_RE = re.compile(r"\{\{\s*(?:([a-z0-9-]+)/)?(E\d{3,}):([A-Za-z0-9_-]+)(?:\.(ci|seeds|n|unit|value|signed))?\s*\}\}")
COUNT_RE = re.compile(r"\{#\s*([^}]+?)\s*\}")  # a count the writer marks as such: {#4}
NUM_RE = re.compile(r"(?<![\w.#/{-])[+\-−]?\d+(?:[.,]\d+)?%?(?![\w}])")
NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
                "ten": 10, "no": 0, "zero": 0}


def paper_dir(home, nid):
    return home.narr_dir(nid) / "paper"


def _facts_by_exp(home, cards):
    out = {}
    for c in cards:
        out[c["id"]] = load_facts(c["_dir"])
    return out


def resolve_ref(facts_by_exp, eid, name, part):
    f = facts_by_exp.get(eid, {}).get(name)
    if not f or not f.get("versions"):
        return None
    v = f["versions"][-1]
    val = v.get("value")
    if part in (None, "value"):
        s = fmt(val) if not isinstance(val, str) else val
        u = v.get("unit") or ""
        if part is None and u:
            s += u if u.startswith("%") else f" {u}"
        return s
    if part == "signed":
        return signed(val)
    if part == "ci":
        if not v.get("ci"):
            return None
        return f"95% CI {fmt(v['ci'][0])} to {fmt(v['ci'][1])}"
    if part == "seeds":
        return str(v["seeds"]) if v.get("seeds") is not None else None
    if part == "n":
        return fmt(v["n"]) if v.get("n") is not None else None
    if part == "unit":
        return v.get("unit") or ""
    return None


# ---------------------------------------------------------------- outline and draft

def ledger(home, n, cards=None):
    cards = cards if cards is not None else all_cards(home)
    st = narrative_status(home, n, cards)
    return cards, st


def write_outline(home, nid):
    d = home.narr_dir(nid)
    n = load_narrative(d)
    cards, st = ledger(home, n)
    by_id = {c["id"]: c for c in n["claims"]}
    order = [cid for cid in n.get("arc") or [] if cid in by_id] + [c["id"] for c in n["claims"] if c["id"] not in (n.get("arc") or [])]
    lines = [f"# Outline: {n['title']}", "",
             f"*{n['id']} · stage {st['stage']} · built {iso()[:16]} from the ledger. Rebuild with `lab.py paper outline {n['id']}`.*", "",
             f"**Thesis.** {n['thesis']}", "", f"**Why it matters.** {n.get('why', '')}", "",
             "## Sections", "", "1. Introduction: why it matters, the objective, related work (from the scout)."]
    k = 2
    gaps = []
    for cid in order:
        c = by_id[cid]
        s = st["status"][cid]
        if c.get("cut"):
            continue
        exps = sorted({e["hyp"].split(".")[0] for e in s.get("evidence", [])})
        fig = c.get("figure") or "no figure planned"
        role = "section" if c["role"] == "core" else "supporting result"
        stmt = c["statement"] if c["statement"][-1:] in ".?!" else c["statement"] + "."
        lines.append(f"{k}. **{cid}** ({role}, {s['status']}): {stmt} Evidence: {', '.join(exps) or 'none yet'}. "
                     f"Figure: {fig}.")
        if s["status"] != "supported":
            gaps.append(f"{cid} is {s['status']}: {c.get('still_needed') or 'no test planned'}")
        k += 1
    lines += [f"{k}. What didn't hold: cut and refuted claims, registered misses by id, thesis history.",
              f"{k + 1}. Limits: the claims' scopes and each experiment's \"What doesn't it show?\".",
              f"{k + 2}. Methods appendix: templates, pre-registrations, ladders, instruments.", "",
              "## Open gaps", ""] + ([f"- {g}" for g in gaps] or ["- None: every claim in the outline is supported."]) + [""]
    lit = _related_work(home, n)
    lines += ["## Related work (from the scout)", ""] + ([f"- {x}" for x in lit] or ["- None filed yet (`lab.py lit add`)."]) + [""]
    write_text(d / "paper" / "OUTLINE.md", "\n".join(lines))
    home.event("Paper", n["id"], f"{n['id']} outline built ({len(gaps)} gaps)")
    return d / "paper" / "OUTLINE.md"


def _related_work(home, n):
    from .model import lit_in_home
    lit_dir = home.lab.literature_dir
    out = []
    if lit_dir.exists():
        for p in sorted(lit_dir.glob("L*.json")):
            e = read_json(p, {})
            if lit_in_home(e, home) and (n["id"] in (e.get("narratives") or []) or not e.get("narratives")):
                out.append(f"{e.get('id')}: {e.get('title', '')} ({e.get('year', '')}). {e.get('relation', '')}".strip())
    return out


DELIVERABLE_SECTIONS = {
    "paper": ["Abstract", "Introduction", "Results", "What didn't hold", "Limits", "Methods", "Contributions"],
    "submission": ["Summary", "Results", "What didn't hold", "Limits", "Video script"],
    "report": ["Summary", "Results", "What didn't hold", "Decisions this asks for", "Limits"],
    "memo": ["Thesis", "Evidence", "Next"],
    "artifact": ["What it is", "Usage", "Validation", "Limits"],
}


def write_draft(home, nid, force=False):
    """A draft skeleton built from the ledger, with fact references in place of numbers. The writer fills the prose."""
    d = home.narr_dir(nid)
    n = load_narrative(d)
    path = d / "paper" / "PAPER.md"
    if path.exists() and not force:
        die(f"{path} exists; the writer edits it. Pass --force to rebuild the skeleton (the old draft goes to PAPER.prev.md)")
    if path.exists():
        shutil.copy(path, d / "paper" / "PAPER.prev.md")
    cards, st = ledger(home, n)
    facts = _facts_by_exp(home, cards)
    deliverable = (home.json.get("objective") or {}).get("deliverable") or home.settings["objective"]["deliverable"]
    out = [f"# {n['title']}", "", "<!-- Every number is a fact reference: {{E026:auroc_gain}}, .ci, .seeds, .n, .signed. "
           "Counts the writer states are marked {#4}. `lab.py paper build` fills them in; `lab.py paper check` must pass. -->", ""]
    for sec in DELIVERABLE_SECTIONS.get(deliverable, DELIVERABLE_SECTIONS["paper"]):
        out += [f"## {sec}", ""]
        if sec in ("Abstract", "Summary", "Thesis"):
            out += [n["thesis"], ""]
        elif sec in ("Results", "Evidence"):
            for c in n["claims"]:
                if c.get("cut"):
                    continue
                s = st["status"][c["id"]]
                out += [f"### {c['statement']}", "", f"<!-- {n['id']}.{c['id']} · {c['role']} · {s['status']} -->", ""]
                for e in s.get("evidence", []):
                    eid = e["hyp"].split(".")[0]
                    names = list(facts.get(eid, {}).keys())[:3]
                    refs = ", ".join("{{" + f"{eid}:{x}" + "}}" for x in names)
                    out.append(f"- {e['hyp']} {e['status']}" + (f": {refs}" if refs else "") +
                               ("" if e["strong"] else f" <!-- weak: {', '.join(e['short'])} -->"))
                if c.get("figure"):
                    out.append(f"\n![{c['id']}](figures/{c['id']}.svg)")
                out.append("")
        elif sec == "What didn't hold":
            cut = [c for c in n["claims"] if c.get("cut") or st["status"][c["id"]]["status"] == "refuted"]
            out += [f"- {c['id']}: {c['statement']} ({c.get('cut_reason') or st['status'][c['id']]['status']})" for c in cut]
            misses = registered_misses(home, n, cards)
            if misses:
                out.append(f"- {{#{len(misses)}}} registered prediction{'s' if len(misses) != 1 else ''} missed: {', '.join(misses)}")
            if len(n.get("history", [])) > 1:
                out += [f"- Thesis v{h['version']}: {h['thesis']} ({h.get('reason', '')})" for h in n["history"][:-1]]
            out.append("")
        elif sec == "Limits":
            out += [f"- {c['id']} holds within: {c.get('scope') or 'the tested setting'}" for c in n["claims"] if not c.get("cut")]
            for card in cards:
                if card.get("narrative") == n["id"]:
                    out += [f"- {card['id']}: {x}" for x in (card.get("plain") or {}).get("limits", [])]
            out.append("")
        elif sec == "Contributions":
            names = {}
            for card in cards:
                if card.get("narrative") == n["id"]:
                    for c in card.get("contributors", []):
                        names.setdefault(c["name"], c["kind"])
            out += [f"- {k} ({v})" for k, v in names.items()] + [""]
        else:
            out += ["*To write.*", ""]
    write_text(path, "\n".join(out))
    home.event("Paper", n["id"], f"{n['id']} draft skeleton written ({deliverable})", report=True)
    return path


def registered_misses(home, n, cards=None):
    cards = cards if cards is not None else all_cards(home)
    out = []
    for card in cards:
        for h in card.get("hypotheses", []):
            if not str(h.get("claim", "")).startswith(n["id"] + "."):
                continue
            if h.get("registered_at") and not h.get("post_hoc") and h.get("status") in ("fails", "partial"):
                out.append(f"{card['id']}.{h['id']}")
    return out


# ---------------------------------------------------------------- build

def build(home, nid):
    d = home.narr_dir(nid)
    n = load_narrative(d)
    src = d / "paper" / "PAPER.md"
    if not src.exists():
        die(f"{n['id']} has no draft; `lab.py paper draft {n['id']}` writes the skeleton")
    cards = all_cards(home)
    facts = _facts_by_exp(home, cards)
    text = re.sub(r"<!--.*?-->\n?", "", src.read_text(), flags=re.S)
    missing = []

    def sub(m):
        hid, eid, name, part = m.groups()
        if hid and hid != home.id:
            other = home.lab.home(hid)
            ocards = all_cards(other)
            val = resolve_ref(_facts_by_exp(other, ocards), eid, name, part)
        else:
            val = resolve_ref(facts, eid, name, part)
        if val is None:
            missing.append(m.group(0))
            return f"**[missing {m.group(0)[2:-2]}]**"
        return val

    out = REF_RE.sub(sub, text)
    out = COUNT_RE.sub(lambda m: m.group(1), out)
    bdir = d / "paper" / "build"
    prev = (bdir / "PAPER.md").read_text() if (bdir / "PAPER.md").exists() else None
    write_text(bdir / "PAPER.md", out)
    figs = build_figures(home, n, facts, bdir / "figures")
    changed = prev is not None and prev != out
    if changed:
        import difflib
        diff = "\n".join(difflib.unified_diff(prev.splitlines(), out.splitlines(), "previous", "now", lineterm=""))
        write_text(bdir / "CHANGES.diff", diff)
    write_json(bdir / "build.json", {"built": iso(), "missing": missing, "figures": figs, "changed": changed})
    home.event("Paper", n["id"], f"{n['id']} built: {len(missing)} unresolved references, {len(figs)} figures"
               + (", numbers changed since the last build" if changed else ""), report=changed)
    return out, missing, figs, changed


def build_figures(home, n, facts, fdir):
    """One SVG per claim whose `figure` names facts (E026:a, E027:b): bars with intervals."""
    made = []
    for c in n["claims"]:
        spec = c.get("figure") or ""
        refs = re.findall(r"(E\d{3,}):([A-Za-z0-9_-]+)", spec)
        if not refs:
            continue
        rows = []
        for eid, name in refs:
            f = facts.get(eid, {}).get(name)
            if f and f.get("versions") and isinstance(f["versions"][-1].get("value"), (int, float)):
                v = f["versions"][-1]
                rows.append((f"{eid}:{name}", float(v["value"]), v.get("ci")))
        if rows:
            write_text(fdir / f"{c['id']}.svg", bar_svg(c["statement"], rows))
            made.append(c["id"])
    return made


def bar_svg(title, rows):
    W, row_h, left, right, top = 640, 28, 200, 40, 40
    H = top + row_h * len(rows) + 30
    vals = [v for _, v, _ in rows] + [x for _, _, ci in rows if ci for x in ci] + [0.0]
    lo, hi = min(vals), max(vals)
    if hi == lo:
        hi = lo + 1
    span = hi - lo
    lo, hi = lo - span * 0.05, hi + span * 0.05

    def X(v):
        return left + (W - left - right) * (v - lo) / (hi - lo)

    esc = lambda s: str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="system-ui, sans-serif" font-size="12">',
           f'<text x="{left}" y="20" font-weight="600">{esc(title[:90])}</text>',
           f'<line x1="{X(0):.1f}" y1="{top - 6}" x2="{X(0):.1f}" y2="{H - 24}" stroke="#888" stroke-dasharray="3 3"/>']
    for i, (label, v, ci) in enumerate(rows):
        y = top + i * row_h
        x0, x1 = sorted([X(0), X(v)])
        out.append(f'<text x="{left - 8}" y="{y + 16}" text-anchor="end">{esc(label)}</text>')
        out.append(f'<rect x="{x0:.1f}" y="{y + 5}" width="{max(x1 - x0, 1):.1f}" height="{row_h - 12}" fill="#4a6fa5"/>')
        if ci:
            out.append(f'<line x1="{X(ci[0]):.1f}" y1="{y + row_h / 2:.1f}" x2="{X(ci[1]):.1f}" y2="{y + row_h / 2:.1f}" stroke="#222" stroke-width="1.5"/>')
        out.append(f'<text x="{X(v) + (4 if v >= 0 else -4):.1f}" y="{y + 16}" text-anchor="{"start" if v >= 0 else "end"}">{esc(fmt(v))}</text>')
    out.append(f'<text x="{left}" y="{H - 8}" fill="#666">Built from facts; intervals are 95% CIs where recorded.</text></svg>')
    return "\n".join(out)


# ---------------------------------------------------------------- checks

def _strip_for_numbers(text):
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"`[^`]*`", " ", text)
    text = re.sub(r"<!--.*?-->", " ", text, flags=re.S)
    text = REF_RE.sub(" ", text)
    text = COUNT_RE.sub(" ", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)
    text = re.sub(r"\[[^\]]*\]\([^)]*\)", " ", text)
    text = re.sub(r"\[[^\]]*\d[^\]]*\]", " ", text)  # citations [3], [Smith 2024]
    text = re.sub(r"\b(?:[a-z0-9-]+/)?(?:E\d{3,}(?:\.H\d+[a-z]?)?|N\d{2,}(?:\.C\d+)?|[IKXSDRVL]\d{2,})\b", " ", text)
    text = re.sub(r"\b(?:19|20)\d{2}\b", " ", text)  # years
    text = re.sub(r"\b(?:Section|Sec\.|Figure|Fig\.|Table|Appendix|Eq\.|step|Step|claim|Claim|C|H)\s*\d+\b", " ", text)
    text = re.sub(r"\b\d+(?:\.\d+)?[BMK]\b", " ", text)  # model sizes like 7B, 1.5B
    text = re.sub(r"^#+ .*$", " ", text, flags=re.M)
    text = re.sub(r"^\s*\d+\.\s", " ", text, flags=re.M)  # numbered lists
    return text


def number_check(text):
    """Bare numbers in the prose: each must be a fact reference, a marked count, a citation, a year or an id."""
    problems = []
    text = re.sub(r"<!--.*?-->", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)
    for i, line in enumerate(text.splitlines(), 1):
        for m in NUM_RE.finditer(_strip_for_numbers(line)):
            problems.append(f"line {i}: bare number {m.group(0)!r}; cite a fact ({{{{E0XX:name}}}}) or mark a count ({{#{m.group(0)}}})")
    return problems


QUANT_RE = re.compile(r"\b(every|all|always|never|none|each)\b", re.I)


# "two registered misses", "two registered bars were missed", "2 registered predictions failed", "two pre-registered tests fell short"
MISS_RE = re.compile(r"\b(\w+)\s+(?:of\s+(?:our|the)\s+)?(?:pre-?)?registered\s+(?:\w+\s+){0,2}?"
                     r"(?:miss(?:es)?\b|(?:were\s+|was\s+)?(?:missed|failed|refuted)\b|fell\s+short\b)")


def _claims_registration(low):
    """The sentence says something was registered or predicted, and doesn't say it wasn't."""
    for m in re.finditer(r"\b(pre-?registered|registered|predicted)\b", low):
        before = low[max(0, m.start() - 12):m.start()]
        if not re.search(r"\b(not|never|un|without being)\s*$", before):
            return True
    return False


def scope_lint(home, n, text, cards=None):
    """Read prose against the ledger: quantifiers, counts, registration status, scope, hedges."""
    cards = cards if cards is not None else all_cards(home)
    st = narrative_status(home, n, cards)
    hyps = {}
    for card in cards:
        for h in card.get("hypotheses", []):
            hyps[f"{card['id']}.{h['id']}"] = (card, h)
    mine = {k: v for k, v in hyps.items() if str(v[1].get("claim", "")).startswith(n["id"] + ".")}
    post_hoc = [k for k, (_, h) in mine.items() if h.get("post_hoc") or not h.get("registered_at")]
    misses = registered_misses(home, n, cards)
    general = any(c.get("general") for c in n["claims"] if not c.get("cut"))
    problems = []
    for i, sent in enumerate(_sentences(text), 1):
        low = sent.lower()
        claims_reg = _claims_registration(low)
        if QUANT_RE.search(sent) and claims_reg and post_hoc:
            problems.append(f"quantifier: \"{_short(sent)}\" but {len(post_hoc)} result(s) are post hoc ({', '.join(post_hoc[:3])})")
        if re.search(r"\b(all|every|any)\s+(language\s+)?(models?|llms?|families|architectures)\b", low) and not general:
            problems.append(f"scope: \"{_short(sent)}\" but no claim is general; state the claims' scope")
        m = MISS_RE.search(low)
        if m:
            w = m.group(1)
            k = NUMBER_WORDS.get(w, int(w) if w.isdigit() else None)
            if k is not None and k != len(misses):
                problems.append(f"count: \"{_short(sent)}\" but the ledger lists {len(misses)} registered misses ({', '.join(misses) or 'none'})")
        for ref in re.findall(r"\b(E\d{3,}\.H\d+[a-z]?)\b", sent):
            if ref in hyps:
                card, h = hyps[ref]
                if (h.get("post_hoc") or not h.get("registered_at")) and claims_reg:
                    problems.append(f"registration: \"{_short(sent)}\" calls {ref} registered, but it is post hoc")
                if h.get("qualifier") and not any(w in low for w in h["qualifier"].lower().split()[:2]):
                    problems.append(f"hedge lost: {ref} is qualified \"{h['qualifier']}\" but \"{_short(sent)}\" drops it")
        for eid in set(re.findall(r"\{\{\s*(E\d{3,}):", sent)):
            card = next((c for c in cards if c["id"] == eid), None)
            if card:
                for h in card.get("hypotheses", []):
                    q = (h.get("qualifier") or "").lower()
                    if q and any(k in q for k in ("one seed", "exploratory", "weak", "single")) and not any(
                            k in low for k in ("one seed", "exploratory", "weak", "single", "preliminary")):
                        problems.append(f"hedge lost: {eid}.{h['id']} is \"{h['qualifier']}\" but \"{_short(sent)}\" states it plainly")
                        break
    return sorted(set(problems))


def _sentences(text):
    text = re.sub(r"<!--.*?-->", " ", text, flags=re.S)
    text = re.sub(r"^#+ .*$", " ", text, flags=re.M)
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n\s*[-*]\s+|\n\n", text) if s.strip()]


def _short(s, n=12):
    w = s.split()
    return " ".join(w[:n]) + ("…" if len(w) > n else "")


def attribution(home, n, cards=None):
    cards = cards if cards is not None else all_cards(home)
    st = narrative_status(home, n, cards)
    core_exps = set()
    for c in n["claims"]:
        if c["role"] == "core" and not c.get("cut"):
            for e in st["status"][c["id"]].get("evidence", []):
                if e["strong"] and e["direction"] == "for":
                    core_exps.add(e["hyp"].split(".")[0])
    ext, total, uncited = 0, 0, []
    for card in cards:
        if card["id"] in core_exps:
            total += 1
            if any(c.get("kind") == "external" for c in card.get("contributors", [])):
                ext += 1
                for c in card.get("contributors", []):
                    if c.get("kind") == "external" and not c.get("cite"):
                        uncited.append(f"{card['id']}: {c['name']}")
    share = ext / total if total else 0.0
    return {"core_experiments": sorted(core_exps), "external_share": round(share, 2), "uncited": uncited,
            "warn": share > 0.5 or bool(uncited)}


def check(home, nid):
    """The paper's checks, as data: references, numbers, scope lint, attribution, review."""
    d = home.narr_dir(nid)
    n = load_narrative(d)
    src = d / "paper" / "PAPER.md"
    if not src.exists():
        return {"exists": False, "problems": ["no draft yet"], "n": n}
    text = src.read_text()
    cards = all_cards(home)
    _, missing, figs, _ = build(home, nid)
    nums = number_check(text)
    lint = scope_lint(home, n, text, cards)
    attr = attribution(home, n, cards)
    revs = [r for r in all_reviews(home) if r.get("target") == n["id"] and r.get("kind") == "paper"]
    review_ok = any(r.get("state") == "closed" and r.get("verdict") == "pass" for r in revs)
    open_points = sum(len(r["points"]) for r in revs if r.get("state") != "closed")
    res = {"exists": True, "missing_refs": missing, "numbers": nums, "lint": lint, "attribution": attr,
           "review_passed": review_ok, "open_review_points": open_points, "figures": figs}
    write_json(d / "paper" / "build" / "check.json", dict(res, checked=iso()))
    return res


def approval_problems(home, d, n):
    st = narrative_status(home, n)
    probs = []
    if n.get("state") == "active" and st["stage"] != "standing":
        probs.append(f"{n['id']} is {st['stage']}, not standing" + (f" ({'; '.join(st['blockers'])})" if st["blockers"] else ""))
    if n.get("state") != "active":
        probs.append(f"{n['id']} is {n.get('state')}; only an active, standing narrative completes")
    if not (Path(d) / "paper" / "PAPER.md").exists():
        probs.append("there is no draft")
        return probs
    res = check(home, n["id"])
    if res["missing_refs"]:
        probs.append(f"{len(res['missing_refs'])} fact references don't resolve")
    if res["numbers"]:
        probs.append(f"{len(res['numbers'])} bare numbers (`lab.py paper check {n['id']}`)")
    if res["lint"]:
        probs.append(f"{len(res['lint'])} scope-lint problems")
    if home.settings["review"].get("redteam_required") and not res["review_passed"]:
        probs.append("the critic's paper review is not closed with a pass")
    return probs


def approve(home, nid, why=""):
    from .actions import know_add, narrative_set_state
    if not caller().is_researcher:
        die("approving a paper is the researcher's alone (L0)")
    d = home.narr_dir(nid)
    n = load_narrative(d)
    st = narrative_status(home, n)
    narrative_set_state(home, d, n, "complete", why or "paper approved")
    commit = ""
    try:
        commit = subprocess.run(["git", "-C", str(home.lab.root), "rev-parse", "HEAD"], capture_output=True, text=True,
                                timeout=10).stdout.strip()
    except Exception:
        pass
    write_json(d / "paper" / "APPROVED.json", {"approved": iso(), "by": caller().agent, "why": clean(why),
                                               "commit": commit})
    for c in n["claims"]:
        if not c.get("cut") and st["status"][c["id"]]["status"] == "supported":
            exps = sorted({e["hyp"].split(".")[0] for e in st["status"][c["id"]]["evidence"]})
            know_add(home, "holds", c["statement"], evidence=f"{n['id']} paper approved", strength="supported",
                     exps=exps, claims=[f"{n['id']}.{c['id']}"])
    export(home, nid)
    return n


def export(home, nid):
    d = home.narr_dir(nid)
    bdir = d / "paper" / "build"
    if not (bdir / "PAPER.md").exists():
        build(home, nid)
    made = [str(bdir / "PAPER.md")]
    pandoc = shutil.which("pandoc")
    if pandoc:
        for ext in ("tex", "html"):
            out = bdir / f"paper.{ext}"
            r = subprocess.run([pandoc, str(bdir / "PAPER.md"), "-s", "-o", str(out)], cwd=str(bdir),
                               capture_output=True, text=True)
            if r.returncode == 0:
                made.append(str(out))
    return made


def null_note(home, nid):
    d = home.narr_dir(nid)
    n = load_narrative(d)
    cards, st = ledger(home, n)
    mine = [c for c in cards if c.get("narrative") == n["id"]]
    from .model import moves as all_moves
    mv = [m for m in all_moves(home) if m.get("target") in [n["id"]] + [c["id"] for c in mine]]
    lines = [f"# Null-result note: {n['title']}", "", f"*{n['id']} · {n.get('state')} · {iso()[:10]}*", "",
             "## What we thought", "", n["thesis"], ""]
    lines += [f"- {c['id']} ({c['role']}): {c['statement']}" for c in n["claims"]] + ["", "## What we did", ""]
    lines += [f"- {c['id']} {c['title']}: {c.get('state')}{', ' + c['verdict'] if c.get('verdict') else ''}" for c in mine] or ["- No experiments ran."]
    lines += ["", "## What we found", ""]
    for c in mine:
        for name, f in load_facts(c["_dir"]).items():
            v = f["versions"][-1]
            lines.append(f"- `{c['id']}:{name}` = {fmt(v['value'])}" + (f" (95% CI {fmt(v['ci'][0])} to {fmt(v['ci'][1])})" if v.get("ci") else ""))
    misses = registered_misses(home, n, cards)
    lines += [f"- Registered misses: {', '.join(misses) or 'none'}", "", "## Why we stopped", ""]
    last = (n.get("state_history") or [{}])[-1]
    lines += [f"{last.get('reason', 'Not recorded.')}"] + [f"- {m['time'][:10]} {m['move']} {m['target']}: {m['reason']}" for m in mv[-5:]]
    lines += ["", "## What survives", "", "The hunch, steelmanned, and the next sharper test if anyone takes it up: *to write.*", "",
              "## Lessons about method", "", "*To write.*", ""]
    write_text(d / "paper" / "NULL.md", "\n".join(lines))
    home.event("Paper", n["id"], f"{n['id']} null-result note written", report=True)
    return d / "paper" / "NULL.md"
