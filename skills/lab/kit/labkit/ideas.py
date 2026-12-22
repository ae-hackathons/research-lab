"""Auto-hunches: novelty, scoring and the generators that read the records and propose what to try next (docs/11)."""

from __future__ import annotations

from .model import (all_cards, all_narratives, claim_ref, connections, hunches, load_knowledge, Lab)
from .util import clean, jaccard, read_json, tokens

DEFAULT_P_MOVE = {"researcher": 0.5, "gap": 0.5, "dead-end": 0.4, "anomaly": 0.3, "contradiction": 0.5,
                  "connection": 0.3, "generalization": 0.5, "lesson": 0.4, "literature": 0.3, "cross-home": 0.3,
                  "agent": 0.3}
DUPLICATE_OVERLAP = 0.65


def corpus(home):
    """What a new hunch is compared with: hunches, experiments and failed knowledge."""
    items = [(h["id"], h.get("text", "")) for h in hunches(home)]
    for c in all_cards(home):
        items.append((c["id"], f"{c.get('title', '')} {c.get('question', '')}"))
    for k in load_knowledge(home):
        if k["kind"] == "fails":
            items.append((k["id"], k.get("claim", "")))
    return items


def novelty(home, text, items=None):
    t = tokens(text)
    best, nearest = 0.0, ""
    for rid, other in (items if items is not None else corpus(home)):
        j = jaccard(t, tokens(other))
        if j > best:
            best, nearest = j, rid
    return {"value": round(1 - best, 3), "nearest": nearest, "overlap": round(best, 3)}


def score_hunch(home, rec, narratives=None):
    s = home.settings
    src = rec.get("source", "agent")
    weights = s["hunches"]["weights"]
    top = max(weights.values()) if weights else 1
    gen_w = 1.0 if src in ("researcher", "agent") else weights.get(src, 1) / top
    claim_w = 0.5
    narratives = narratives if narratives is not None else {n["id"]: n for n in all_narratives(home)}
    if rec.get("claims"):
        claim_w = 0.6
        for ref in rec["claims"]:
            nid, _, cid = ref.partition(".")
            n = narratives.get(nid)
            c = next((c for c in (n or {}).get("claims", []) if c["id"] == cid), None)
            if c:
                claim_w = max(claim_w, 1.0 if c["role"] == "core" else 0.6)
    elif rec.get("narrative"):
        claim_w = 0.7
    p_move = float(rec.get("p_move") or DEFAULT_P_MOVE.get(src, 0.3))
    nov = float((rec.get("novelty") or {}).get("value", 1.0))
    fit = 1.0 if int(rec.get("objective_version", home.objective_version)) >= home.objective_version else 0.8
    cost_in = rec.get("est_cost") or {}
    cost = max(0.2, (float(cost_in.get("gpu_hours", 0) or 0) + float(cost_in.get("agent_hours", 0) or 0)) / 10) if cost_in else 1.0
    bonus = float(s["hunches"]["researcher_bonus"]) if src == "researcher" else 1.0
    value = p_move * gen_w * claim_w * nov * fit / cost * bonus
    return {"value": round(value, 3), "p_move": p_move, "weight": round(gen_w * claim_w, 3), "novelty": nov,
            "fit": fit, "cost": round(cost, 2), "bonus": bonus}


def _already(hs, parent=None, claim=None, source=None):
    for h in hs:
        if h.get("state") in ("rejected", "expired"):
            continue
        if parent and parent in (h.get("parents") or []):
            return True
        if claim and claim in (h.get("claims") or []) and (source is None or h.get("source") == source) \
                and h.get("state") in ("inbox", "adopted", "parked"):
            return True
    return False


def generate(home, statuses=None):
    """Proposals from every computed generator. Each is a dict ready for actions.file_hunch."""
    from .evidence import narrative_status
    hs = hunches(home)
    cards = all_cards(home)
    narrs = [n for n in all_narratives(home) if n["state"] in ("seed", "active")]
    mode = home.settings["objective"]["mode"]
    favored = {"answer": "ab", "evolve": "generalization", "connect": "analogy", "explore": "pilot", "build": "instrument"}
    out = []

    def propose(text, source, parents=(), narrative="", claims=(), template="", cost=None):
        out.append({"text": clean(text)[:500], "source": source, "parents": list(parents), "narrative": narrative,
                    "claims": list(claims), "template": template, "cost": cost})

    stat = {}
    for n in narrs:
        st = narrative_status(home, n, cards=cards)
        stat[n["id"]] = st
        for c in n["claims"]:
            if c.get("cut"):
                continue
            ref = claim_ref(n["id"], c["id"])
            cs = st["status"][c["id"]]
            # gap: claims nobody is testing yet
            if cs["status"] in ("open", "weak") and not cs["targeting"] and not _already(hs, claim=ref, source="gap"):
                need = c.get("still_needed") or c["statement"]
                propose(f"Move {ref} ({cs['status']}): {need}", "gap", [ref], n["id"], [ref],
                        favored.get(mode, "ab"))
            # generalization: supported, but narrow in scope
            if cs["status"] == "supported" and not c.get("general") and not _already(hs, claim=ref, source="generalization"):
                if mode in ("evolve", "answer") and c.get("role") == "core":
                    propose(f"Generalize {ref}: test \"{c['statement']}\" in another model family or task, "
                            f"beyond its scope ({c.get('scope') or 'as tested'}).", "generalization", [ref], n["id"],
                            [ref], "generalization")
    # dead-end: the next sharper test a drop named
    for c in cards:
        if c.get("state") == "dropped" and c.get("next_test") and not _already(hs, parent=c["id"]):
            propose(c["next_test"], "dead-end", [c["id"]], c.get("narrative", ""), _claims_of(c), c.get("template", ""))
    # anomaly: confident predictions that failed, long shots that held, exploratory results that held
    for c in cards:
        for h in c.get("hypotheses", []):
            ref = f"{c['id']}.{h['id']}"
            prior = float(h.get("prior") or 0.5)
            st = h.get("status")
            exploratory = c.get("pool") or h.get("claim") == "exploratory" or h.get("exploratory")
            surprise = (st == "fails" and prior >= 0.7) or (st == "holds" and prior <= 0.3) or \
                       (st == "holds" and exploratory)
            if surprise and not _already(hs, parent=ref):
                what = "failed despite a prior of" if st == "fails" else "held with a prior of"
                propose(f"Follow up {ref}: it {what} {prior} ({h.get('result') or st}). Register a test of the "
                        f"mechanism behind the surprise.", "anomaly", [ref], c.get("narrative", ""), [], "ab")
    # connection and contradiction: typed links between results, claims or narratives (confirmed ones: "open")
    by_exp = {c["id"]: c for c in cards}
    for x in connections(home):
        if x.get("state", "open") != "open" or _already(hs, parent=x["id"]):
            continue
        p = connection_proposal(home, x, by_exp)
        if p:
            out.append(p)
    # lesson: method problems that keep coming back
    lessons = [k for k in load_knowledge(home) if k["kind"] == "lesson"]
    has_instrument = any(c.get("template") == "instrument" for c in cards)
    if len(lessons) >= 2 and not has_instrument:
        common = None
        for k in lessons:
            common = tokens(k["claim"]) if common is None else common & tokens(k["claim"])
        if common and not _already(hs, parent=lessons[0]["id"]):
            propose(f"Validate the instrument once for everyone: {len(lessons)} lessons point at "
                    f"{', '.join(sorted(common)[:3])}.", "lesson", [k["id"] for k in lessons], "", [], "instrument")
    # literature: the scout's finds that bear on open claims
    from .model import lit_in_home
    lit = home.lab.literature_dir
    if lit.exists():
        for p in sorted(lit.glob("L*.json")):
            e = read_json(p, {})
            if not lit_in_home(e, home):
                continue  # another home's N01 is not this home's N01
            refs = [r for r in e.get("bears_on", []) if r.startswith("N")]
            if refs and e.get("verdict") in ("novel", "partly") and not _already(hs, parent=e.get("id")):
                propose(f"From the literature ({e.get('title', '')}): {e.get('differs') or 'transfer or replicate it'}",
                        "literature", [e.get("id")], refs[0].split(".")[0], refs, "replication")
    # cross-home: another home's results that match this home's objective
    objective = tokens(_objective_text(home))
    for other in home.lab.homes():
        if other.id == home.id:
            continue
        for k in load_knowledge(other):
            if k["kind"] == "holds" and jaccard(objective, tokens(k["claim"])) >= 0.08:
                pid = f"{other.id}/{k['id']}"
                if not _already(hs, parent=pid):
                    propose(f"From home {other.id}, {k['id']}: {k['claim']} Does it bear on this home's objective?",
                            "cross-home", [pid], "", [], "analogy")
    return out


def connection_proposal(home, x, by_exp=None):
    """The hunch a link suggests: the experiment that would test it. None for a duplicate (a merge, the director's)."""
    if by_exp is None:
        by_exp = {c["id"]: c for c in all_cards(home)}
    ends = [e for e in [x.get("a"), x.get("b")] + list(x.get("also") or []) if e]
    claims = [e for e in ends if ".C" in e]
    narr = next((e.split(".")[0] for e in claims), "") or next(
        (by_exp[e.split(".")[0].split(":")[0]].get("narrative", "") for e in ends
         if e.split(".")[0].split(":")[0] in by_exp), "")
    why = f" ({x['why']})" if x.get("why") and not str(x.get("why")).startswith("Computed:") else ""
    t = x.get("type")
    if t == "duplicates":
        return None
    if x.get("test"):
        text = x["test"]
    elif t == "contradicts":
        text = f"Decide between {x.get('a')} and {x.get('b')}{why}: one design whose result separates them"
    elif t == "same-mechanism":
        text = f"{', '.join(ends)} may share one mechanism{why}: test that mechanism directly"
    elif t == "same-confound":
        text = f"{', '.join(ends)} may share a confound{why}: a control that removes it from all of them"
    elif t == "same-failure":
        text = f"{', '.join(ends)} fail the same way{why}: find the one cause, then fix it for all of them"
    elif t == "method-transfer":
        text = f"Transfer the method of {x.get('a')} to {x.get('b')}{why}"
    else:
        text = f"Test the link {x.get('a')} {t} {x.get('b')}{why}"
    return {"text": clean(text)[:500], "source": "contradiction" if t == "contradicts" else "connection", "parents": [x["id"]],
            "narrative": narr, "claims": claims, "template": "ab", "cost": None}


def _claims_of(card):
    return [h["claim"] for h in card.get("hypotheses", []) if h.get("claim") and h["claim"] != "exploratory"]


def _objective_text(home):
    try:
        text = home.home_md.read_text()
    except FileNotFoundError:
        return home.title
    import re
    m = re.search(r"^## Objective\s*\n(.*?)(?=^## |\Z)", text, re.S | re.M)
    return m.group(1) if m else home.title


def ideate(home, dry_run=False):
    """Run the generators; file the proposals that are new enough. Returns (filed, skipped)."""
    from .actions import file_hunch
    from .util import LabError
    filed, skipped = [], []
    items = corpus(home)
    for p in generate(home):
        nov = novelty(home, p["text"], items)
        if nov["overlap"] >= DUPLICATE_OVERLAP:
            skipped.append((p, f"duplicate of {nov['nearest']} ({nov['overlap']:.2f} overlap)"))
            continue
        if dry_run:
            filed.append(p)
            continue
        try:
            rec = file_hunch(home, p["text"], p["source"], p["parents"], p["narrative"], p["claims"], p["template"],
                             p.get("cost"))
            filed.append(rec)
            items.append((rec["id"], rec["text"]))
        except LabError as e:
            skipped.append((p, str(e)))
    return filed, skipped
