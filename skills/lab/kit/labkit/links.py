"""Connection discovery: candidate links between results in different narratives, computed from the records.

A result is a judged hypothesis, an experiment's findings and limits, its failed validity checks, a confound signal on
it, or a drop and its reason. discover() compares results across narratives (each pool experiment counts as its own)
by the distinctive words they share, weighted by how rare each word is in the home, and proposes typed links:

- same-mechanism: two results that held, with findings in common
- contradicts: one held and one failed, on statements in common
- same-confound: confound evidence in common (failed validity checks, limits, confound signals)
- same-failure: two failures or drops that fail the same way

Each candidate becomes a connection in state "proposed", with its score and the shared words as evidence. The critic
(or the scout) confirms it (`lab connect X07 --confirm "why"`) or rejects it (`--reject "why"`). A confirmed link is
"open", and its hunch is filed at once by the connection generator (ideas.py). A pair of experiments is proposed once:
a rejected pair isn't proposed again, and a pair someone already linked isn't proposed at all.
"""

from __future__ import annotations

import math
import re

from .model import all_cards, all_narratives, connections, parse_log, stream_create
from .util import clean, read_json, tokens

CONFOUND_DETECTORS = {"control-explains", "floor-ceiling", "value-ties", "known-fail"}
CONFOUND_WORDS = {"confound", "confounded", "confounds", "artifact", "artifacts", "leak", "leakage", "shortcut", "spurious",
                  "bias", "biased", "control", "controls", "length", "format", "position", "prompt", "tokenizer", "floor",
                  "ceiling", "saturated", "contamination", "contaminated"}
# Words that say how a result came out or where it ran, not what it is about: a shared one is no link.
GENERIC = {"holds", "hold", "held", "fails", "fail", "failed", "refuted", "mixed", "partial", "partly", "primary",
           "secondary", "step", "steps", "registered", "preregistered", "seed", "seeds", "family", "families", "model",
           "models", "result", "results", "replication", "replicates", "interval", "significant", "run", "runs"}
DEFAULTS = {"min_score": 0.22, "min_shared": 2, "max_new": 3, "max_open": 6}
HELD, FAILED = {"holds", "partial"}, {"fails"}


def words_of(text):
    """The words a link can rest on: no model names, step labels or numbers (anything with a digit), no outcome words."""
    return {t for t in tokens(text) if not any(ch.isdigit() for ch in t) and t not in GENERIC}


def settings(home):
    return dict(DEFAULTS, **((home.settings.get("links") or {}) if isinstance(home.settings.get("links"), dict) else {}))


def _exp_of(ref):
    """E031 from E031, E031.H1 or E031:fact; '' for anything else."""
    m = re.match(r"^(E\d+)", str(ref or "").upper())
    return m.group(1) if m else ""


def results(home, cards=None, signals=None):
    """Every result in the home that a link could join, with its narrative group, kind and polarity."""
    cards = cards if cards is not None else all_cards(home)
    if signals is None:
        signals = read_json(home.state_dir / "signals.json", []) or []
    narr_state = {n["id"]: n["state"] for n in all_narratives(home)}
    conf_sig = {}
    for s in signals:
        if s.get("detector") in CONFOUND_DETECTORS and s.get("state") != "dismissed":
            for t in [s.get("target")] + list(s.get("evidence") or []):
                e = _exp_of(t)
                if e:
                    conf_sig.setdefault(e, []).append(s.get("title", ""))
    out = []
    for c in cards:
        eid = c["id"]
        group = c.get("narrative") or (f"pool:{eid}" if c.get("pool") else "")
        if not group:
            continue
        nstate = narr_state.get(c.get("narrative"), "active" if c.get("pool") else "")
        live = nstate in ("seed", "active", "paused") and c.get("state") != "paused"

        def add(ref, kind, polarity, text):
            text = clean(text)
            if text:
                out.append({"ref": ref, "exp": eid, "group": group, "kind": kind, "polarity": polarity, "text": text,
                            "live": live})

        for h in c.get("hypotheses", []):
            st = h.get("status")
            if st in HELD | FAILED:
                add(f"{eid}.{h['id']}", "finding", "+" if st in HELD else "-",
                    " ".join(str(h.get(k) or "") for k in ("statement", "result", "qualifier")))
        p = c.get("plain") or {}
        if p.get("findings"):
            add(eid, "finding", {"GO": "+", "NO-GO": "-"}.get(c.get("verdict"), "?"), " ".join(p["findings"]))
        bad = [f"{k} {v.get('note', '')}" for k, v in (c.get("validity") or {}).items() if (v or {}).get("result") == "fail"]
        conf = bad + list(p.get("limits") or []) + conf_sig.get(eid, [])
        if conf:
            add(f"{eid}:limits", "confound", "?", " ".join(conf))
        if c.get("state") == "dropped":
            why = [e["text"] for e in parse_log(c["_dir"]) if e.get("kind") == "Dropped"] if c.get("_dir") else []
            add(f"{eid}:dropped", "failure", "-", " ".join(why or [c.get("latest") or ""]))
    return out


def _idf(rows):
    df = {}
    for r in rows:
        for t in r["tokens"]:
            df[t] = df.get(t, 0) + 1
    n = max(len(rows), 1)
    return {t: math.log(1 + n / d) for t, d in df.items()}  # smooth: in a small home, a shared topic still counts


def _type(a, b):
    """The link two results suggest, or None."""
    kinds = {a["kind"], b["kind"]}
    if kinds == {"confound"} or ("confound" in kinds and a["tokens"] & b["tokens"] & CONFOUND_WORDS):
        return "same-confound"
    if kinds <= {"failure", "confound"} or (a["polarity"] == "-" and b["polarity"] == "-" and "failure" in kinds):
        return "same-failure"
    if a["kind"] == "finding" and b["kind"] == "finding":
        pol = {a["polarity"], b["polarity"]}
        if pol == {"+"}:
            return "same-mechanism"
        if pol == {"+", "-"}:
            return "contradicts"
        if pol == {"-"}:
            return "same-failure"
    return None


def _linked_pairs(home):
    """Pairs of experiments some connection already joins, in any state."""
    pairs = set()
    for x in connections(home):
        ends = {_exp_of(e) for e in [x.get("a"), x.get("b")] + list(x.get("also") or [])} - {""}
        ends = sorted(ends)
        for i, p in enumerate(ends):
            for q in ends[i + 1:]:
                pairs.add((p, q))
    return pairs


def candidates(home, cards=None, signals=None):
    """Candidate links, best first: [{a, b, type, score, shared, why, test}]."""
    cfg = settings(home)
    rows = results(home, cards, signals)
    for r in rows:
        r["tokens"] = words_of(r["text"])
    idf = _idf(rows)
    linked = _linked_pairs(home)
    weight = [sum(idf[t] ** 2 for t in r["tokens"]) for r in rows]
    # Pairs to score: those sharing a word that isn't everywhere. A word in more than a tenth of the results seeds no
    # pair (it still counts in the score of a pair seeded by a rarer word), so the work grows with the rare words.
    postings = {}
    for i, r in enumerate(rows):
        for t in r["tokens"]:
            postings.setdefault(t, []).append(i)
    cap = max(12, len(rows) // 10)
    seeded = set()
    for t, ids in postings.items():
        if len(ids) > cap:
            continue
        for x in range(len(ids)):
            for y in range(x + 1, len(ids)):
                seeded.add((ids[x], ids[y]))
    best = {}
    for i, j in seeded:
        a, b = rows[i], rows[j]
        if a["group"] == b["group"] or a["exp"] == b["exp"] or not (a["live"] or b["live"]):
            continue
        pair = tuple(sorted((a["exp"], b["exp"])))
        if pair in linked:
            continue
        shared = a["tokens"] & b["tokens"]
        if len(shared) < cfg["min_shared"] or not weight[i] or not weight[j]:
            continue
        score = sum(idf[t] ** 2 for t in shared) / math.sqrt(weight[i] * weight[j])  # cosine, rare words weigh more
        if score < cfg["min_score"]:
            continue
        kind = _type(a, b)
        if not kind:
            continue
        if pair not in best or score > best[pair]["score"]:
            x, y = (a, b) if a["exp"] == pair[0] else (b, a)
            best[pair] = {"a": x["ref"], "b": y["ref"], "ga": x["group"], "gb": y["group"], "type": kind,
                          "score": round(score, 3), "shared": sorted(shared, key=lambda t: (-idf[t], t))[:5]}
    out = []
    for c in sorted(best.values(), key=lambda c: (-c["score"], c["a"], c["b"])):
        g = next((g for g in out if _joins(g, c)), None)
        if g:  # one result joined to several results of one other narrative: one link, pointing the same way
            g["also"].append(c["b"] if _exp_of(c["a"]) in _exps(g) else c["a"])
        else:
            out.append(dict(c, also=[]))
    for g in out:
        g["why"], g["test"] = _why(g), _test(g)
    return out


def _ends(x):
    return [e for e in [x.get("a"), x.get("b")] + list(x.get("also") or []) if e]


def _exps(x):
    return {_exp_of(e) for e in _ends(x)}


def _joins(g, c):
    """Whether candidate c extends link g: same type, one experiment in common, its other end on g's other side."""
    if g["type"] != c["type"]:
        return False
    common = {_exp_of(c["a"]), _exp_of(c["b"])} & _exps(g)
    if len(common) != 1:
        return False
    hub = common.pop()
    hub_group = g["ga"] if _exp_of(g["a"]) == hub else g["gb"] if _exp_of(g["b"]) == hub else None
    new_group = c["gb"] if _exp_of(c["a"]) == hub else c["ga"]
    return hub_group is not None and new_group != hub_group and new_group in (g["ga"], g["gb"])


def _why(g):
    words = ", ".join(f'"{w}"' for w in g["shared"][:3])
    n = len(_ends(g))
    lead = {"same-mechanism": f"{'all' if n > 2 else 'both'} held", "contradicts": "one held, one failed",
            "same-confound": f"{'all' if n > 2 else 'both'} name a confound",
            "same-failure": f"{'all' if n > 2 else 'both'} failed"}[g["type"]]
    return f"Computed: {lead}, and {'all' if n > 2 else 'both'} mention {words} ({g['ga']} and {g['gb']})."


def _test(g):
    topic = ", ".join(f'"{w}"' for w in g["shared"][:3])
    exps = sorted(_exps(g), key=lambda e: int(e[1:]))
    listed = ", ".join(exps[:-1]) + f" and {exps[-1]}" if len(exps) > 1 else exps[0]
    return {"same-mechanism": f"Test whether one mechanism explains {listed} (they share {topic})",
            "contradicts": f"One design that separates {g['a']} from {g['b']}, which disagree about {topic}",
            "same-confound": f"One control that removes the shared confound ({topic}) from {listed} together",
            "same-failure": f"Find the one cause behind the failures of {listed} ({topic}), then fix it for all of them"}[g["type"]]


def proposed(home):
    return [x for x in connections(home) if x.get("state") == "proposed"]


def discover(home, dry_run=False, cards=None, signals=None):
    """Record the best new candidates as proposed connections, within the caps. A candidate that extends a link
    still waiting for its judge joins it instead. Returns (recorded or extended, held back)."""
    from .model import stream_update
    cfg = settings(home)
    cards = cards if cards is not None else all_cards(home)
    group = {c["id"]: c.get("narrative") or (f"pool:{c['id']}" if c.get("pool") else "") for c in cards}
    waiting = []
    for x in proposed(home):
        ga, gb = group.get(_exp_of(x.get("a")), ""), group.get(_exp_of(x.get("b")), "")
        if ga and gb:
            waiting.append(dict(x, ga=ga, gb=gb))
    room = max(0, int(cfg["max_open"]) - len(waiting))
    out, rest, new = [], [], 0
    for c in candidates(home, cards, signals):
        g = next((g for g in waiting if _joins(g, c)), None)
        if g:
            add = [e for e in _ends(c) if _exp_of(e) not in _exps(g)]
            if not dry_run:
                also = list(g.get("also") or []) + add
                stream_update(home.connections_path, g["id"], {"also": also})
                g["also"] = also
                home.event("Connection", g["id"], f"{g['id']}: {', '.join(add)} point the same way")
            out.append(dict(g, extended=add))
            continue
        if new >= min(room, int(cfg["max_new"])):
            rest.append(c)
            continue
        new += 1
        if dry_run:
            out.append(c)
            continue
        rec = stream_create(home.connections_path, "X", 2, {"a": c["a"], "b": c["b"], "also": c["also"], "type": c["type"],
                                                             "why": c["why"], "test": c["test"], "state": "proposed",
                                                             "score": c["score"], "shared": c["shared"], "source": "computed"})
        ends = ", ".join(_ends(c))
        home.event("Connection", rec["id"], f"{rec['id']} proposed: {ends} {c['type']} (score {c['score']}, shared "
                                            f"{', '.join(c['shared'][:3])}); for the critic to confirm or reject")
        out.append(rec)
    return out, rest


def confirm(home, xid, why, test="", type_=""):
    """A proposed (or rejected) link judged real: it opens, and its hunch is filed now. Returns (record, hunch or None)."""
    from .model import CONN_TYPES, caller, stream_update
    from .ideas import connection_proposal, novelty, DUPLICATE_OVERLAP
    from .actions import file_hunch
    from .util import LabError, die, iso
    x = next((c for c in connections(home) if c["id"] == xid.upper()), None) or die(f"no connection {xid}")
    if x.get("state") not in ("proposed", "rejected"):
        die(f"{x['id']} is {x.get('state', 'open')}: only a proposed link is confirmed")
    if type_ and type_ not in CONN_TYPES:
        die(f"type must be one of {', '.join(CONN_TYPES)}")
    upd = {"state": "open", "confirmed_by": caller().agent, "confirmed": iso(), "verdict_why": clean(why)}
    if test:
        upd["test"] = clean(test)
    if type_:
        upd["type"] = type_
    stream_update(home.connections_path, x["id"], upd)
    x.update(upd)
    home.event("Connection", x["id"], f"{x['id']} confirmed: {x['a']} {x['type']} {x['b']} ({clean(why)})")
    hunch = None
    p = connection_proposal(home, x)
    if p:
        nov = novelty(home, p["text"])
        if nov["overlap"] < DUPLICATE_OVERLAP:
            try:
                hunch = file_hunch(home, p["text"], p["source"], p["parents"], p["narrative"], p["claims"], p["template"])
            except LabError:
                hunch = None
    return x, hunch


def reject(home, xid, why):
    from .model import caller, stream_update
    from .util import die, iso
    x = next((c for c in connections(home) if c["id"] == xid.upper()), None) or die(f"no connection {xid}")
    if x.get("state") != "proposed":
        die(f"{x['id']} is {x.get('state', 'open')}: only a proposed link is rejected (an open one is revised with a new connection)")
    upd = {"state": "rejected", "rejected_by": caller().agent, "rejected": iso(), "verdict_why": clean(why)}
    stream_update(home.connections_path, x["id"], upd)
    home.event("Connection", x["id"], f"{x['id']} rejected: {clean(why)}")
    return dict(x, **upd)
