"""Claim status from evidence, and narrative stage from claim status. Computed, never typed (docs/05)."""

from __future__ import annotations

import math
from pathlib import Path

from .model import all_cards, all_reviews, claim_ref, load_template
from .settings import deep_merge

STRONG_FOR, STRONG_AGAINST = "for", "against"
TARGETING_STATES = ("designed", "registered", "running")


_TEMPLATE_CACHE = {}


def template_of(home, card):
    tname = card.get("template") or "ab"
    key = (str(home.dir), tname)
    if key not in _TEMPLATE_CACHE:
        try:
            _TEMPLATE_CACHE[key] = load_template(home, tname)
        except Exception:
            _TEMPLATE_CACHE[key] = {}
    return _TEMPLATE_CACHE[key]


def control_ok(home, card):
    """The experiment's validity checks: every check its template lists is recorded as pass, and none failed."""
    v = card.get("validity") or {}
    if any(x.get("result") == "fail" for x in v.values()):
        return False
    return all((v.get(name) or {}).get("result") == "pass" for name in template_of(home, card).get("validity", []))


def strength_bar(home, claim):
    return deep_merge(home.settings["strength_bar"], claim.get("strength_bar") or {})


def judge_hyp(home, card, h, claim):
    """One hypothesis as evidence for a claim: its direction, and whether it meets the claim's strength bar."""
    st = h.get("status")
    supports = h.get("sense", "supports") != "refutes"
    if st == "holds":
        direction = STRONG_FOR if supports else STRONG_AGAINST
    elif st == "fails":
        direction = STRONG_AGAINST if supports else STRONG_FOR
    elif st == "partial":
        direction = STRONG_FOR if supports else STRONG_AGAINST
    else:
        return None
    bar = strength_bar(home, claim)
    min_fam = bar["general_min_families"] if claim.get("general") else bar["min_families"]
    short = []
    if st == "partial":
        short.append("partial")
    if bar.get("registered") and (not h.get("registered_at") or h.get("post_hoc")):
        short.append("not registered before data")
    if int(h.get("seeds") or 0) < int(bar.get("min_seeds") or 0):
        short.append(f"{int(h.get('seeds') or 0)} of {bar['min_seeds']} seeds")
    if len(h.get("families") or []) < int(min_fam or 0):
        short.append(f"{len(h.get('families') or [])} of {min_fam} families")
    if bar.get("control") and not control_ok(home, card):
        short.append("validity checks not all passed")
    t = template_of(home, card)
    if t.get("claim_evidence") is False:
        short.append(f"a {card.get('template')} can't support a claim")
    elif t.get("weak_only") and not h.get("isolates_cause"):
        short.append(f"{card.get('template')}: weak evidence unless the design isolates a cause")
    return {"hyp": f"{card['id']}.{h['id']}", "status": st, "direction": direction, "strong": not short,
            "short": short, "result": h.get("result", ""), "qualifier": h.get("qualifier", ""), "since": h.get("since", "")}


def claim_status(home, nid, claim, cards):
    ref = claim_ref(nid, claim["id"])
    if claim.get("cut"):
        return {"status": "cut", "evidence": [], "targeting": [], "reason": claim.get("cut_reason", "")}
    evidence, targeting = [], []
    for card in cards:
        hyps = [h for h in card.get("hypotheses", []) if h.get("claim") == ref]
        if ref in card.get("serves", []) or hyps:
            if card.get("state") in TARGETING_STATES:
                targeting.append(card["id"])
        for h in hyps:
            j = judge_hyp(home, card, h, claim)
            if j:
                evidence.append(j)
    sf = any(e["strong"] and e["direction"] == STRONG_FOR for e in evidence)
    sa = any(e["strong"] and e["direction"] == STRONG_AGAINST for e in evidence)
    if sf and sa:
        status = "contested"
    elif sa:
        status = "refuted"
    elif sf:
        status = "supported"
    elif evidence:
        status = "weak"
    elif targeting:
        status = "testing"
    else:
        status = "open"
    out = {"status": status, "computed": status, "evidence": evidence, "targeting": targeting}
    ov = claim.get("override")
    if ov and ov.get("status"):
        out.update({"status": ov["status"], "override": ov})
    return out


def paper_stage(home, nid_dir):
    p = Path(nid_dir) / "paper"
    if (p / "APPROVED.json").exists():
        return "final"
    if (p / "NULL.md").exists():
        return "null note"
    if (p / "PAPER.md").exists():
        return "draft"
    if (p / "OUTLINE.md").exists():
        return "outline"
    return "not started"


def redteam_closed(home, nid, reviews):
    rs = [r for r in reviews if r.get("target") == nid and r.get("kind") == "thesis"]
    return any(r.get("state") == "closed" and r.get("verdict") == "pass" for r in rs)


def narrative_status(home, n, cards=None, reviews=None):
    cards = all_cards(home) if cards is None else cards
    reviews = all_reviews(home) if reviews is None else reviews
    status = {c["id"]: claim_status(home, n["id"], c, cards) for c in n.get("claims", [])}
    core = [c for c in n.get("claims", []) if c.get("role") == "core" and not c.get("cut")]
    sup = [c for c in core if status[c["id"]]["status"] == "supported"]
    contested = [c for c in core if status[c["id"]]["status"] == "contested"]
    refuted = [c for c in core if status[c["id"]]["status"] == "refuted"]
    state = n.get("state", "seed")
    blockers = []
    if state == "active":
        stage = "active"
        if core and len(sup) >= math.ceil(len(core) / 2) and not refuted:
            stage = "converging"
        if core and len(sup) == len(core) and not contested:
            if home.settings["review"].get("redteam_required") and not redteam_closed(home, n["id"], reviews):
                blockers.append("the red-team review of the thesis is not closed with a pass")
            else:
                stage = "standing"
    else:
        stage = state
    nd = home.narr_dir(n["id"], must=False)
    return {"status": status, "stage": stage, "core_total": len(core), "core_supported": len(sup),
            "core_contested": len(contested), "core_refuted": len(refuted), "blockers": blockers,
            "paper": paper_stage(home, nd) if nd else "not started"}
