"""`lab check` and `lab doctor`: the records hold together (ids resolve, schemas match, nothing dangles)."""

from __future__ import annotations

import json
from pathlib import Path

from . import SCHEMA
from .util import read_jsonl


def check_lab(lab, deep=False):
    from .model import EXP_RE, NARR_RE, lease_get, load_card, load_facts, load_narrative, load_template, split_claim
    out = []
    cfg = lab.config
    if cfg.get("schema") != SCHEMA:
        out.append(f"ERROR lab.json schema is {cfg.get('schema')}, expected {SCHEMA} (run `lab.py migrate`)")
    if deep and not any((p / ".git").exists() for p in [lab.root] + list(lab.root.parents)):
        out.append("WARN the lab isn't in a git repository, so its history isn't kept: run `git init` in "
                   f"{lab.root.parent if lab.root.name == 'lab' else lab.root} and commit the lab folder")
    for home in lab.homes():
        hid = home.id
        try:
            home.settings
        except Exception as e:
            out.append(f"ERROR {hid}/home.json: {e}")
            continue
        narrs = {}
        for d in home.narr_dirs():
            try:
                n = load_narrative(d)
            except Exception as e:
                out.append(f"ERROR {hid}/{d.name}: {e}")
                continue
            if n.get("id") != NARR_RE.match(d.name).group(1):
                out.append(f"ERROR {hid}/{d.name}: narrative.json says {n.get('id')}")
            ids = [c["id"] for c in n.get("claims", [])]
            if len(ids) != len(set(ids)):
                out.append(f"ERROR {hid}/{n['id']}: duplicate claim ids")
            if n.get("state") == "active" and len([c for c in n["claims"] if not c.get("cut")]) < 2:
                out.append(f"WARN {hid}/{n['id']}: active with fewer than two claims")
            narrs[n["id"]] = n
        exps = {}
        for d in home.exp_dirs():
            try:
                c = load_card(d)
            except Exception as e:
                out.append(f"ERROR {hid}/{d.name}: {e}")
                continue
            eid = EXP_RE.match(d.name).group(1)
            exps[eid] = c
            if c.get("id") != eid:
                out.append(f"ERROR {hid}/{d.name}: card.json says {c.get('id')}")
            if c.get("schema") != SCHEMA:
                out.append(f"ERROR {hid}/{eid}: schema {c.get('schema')}")
            if c.get("narrative") and c["narrative"] not in narrs:
                out.append(f"ERROR {hid}/{eid}: narrative {c['narrative']} doesn't exist")
            if not c.get("narrative") and not c.get("pool") and c.get("state") not in ("done", "dropped"):
                out.append(f"WARN {hid}/{eid}: orphan (no narrative, not in the pool)")
            for ref in c.get("serves", []) + [h.get("claim") for h in c.get("hypotheses", []) if h.get("claim")]:
                try:
                    nid, cid = split_claim(ref)
                except Exception:
                    out.append(f"ERROR {hid}/{eid}: bad claim reference {ref}")
                    continue
                if nid not in narrs or not any(x["id"] == cid for x in narrs[nid]["claims"]):
                    out.append(f"ERROR {hid}/{eid}: claim {ref} doesn't exist")
            if c.get("registered") and not (d / "PREREG.json").exists():
                out.append(f"ERROR {hid}/{eid}: registered but PREREG.json is missing")
            try:
                load_template(home, c.get("template") or "ab")
            except Exception:
                out.append(f"ERROR {hid}/{eid}: template {c.get('template')} not found")
            try:
                facts = load_facts(d)
            except Exception as e:
                out.append(f"ERROR {hid}/{eid}/facts.json: {e}")
                facts = {}
            for h in c.get("hypotheses", []):
                for name in h.get("evidence") or []:
                    if isinstance(name, str) and name not in facts:
                        out.append(f"ERROR {hid}/{eid}.{h['id']}: evidence fact {name} doesn't exist")
            if deep:
                for name, f in facts.items():
                    v = f["versions"][-1]
                    src = v.get("source", "")
                    p = Path(src) if Path(src).is_absolute() else d / src
                    if src and "/" in src and not p.exists() and not src.startswith(("job", "slurm", "http")):
                        out.append(f"WARN {hid}/{eid}:{name}: source {src} not found")
        for eid, c in exps.items():
            for dep in c.get("depends_on", []) + [x for x in c.get("cites", []) if x.startswith("E")]:
                if dep.split("/")[-1] not in exps and "/" not in dep:
                    out.append(f"WARN {hid}/{eid}: depends on or cites {dep}, which doesn't exist")
        for name, path in (("hunches", home.hunches_path), ("decisions", home.decisions_path),
                           ("directives", home.directives_path), ("connections", home.connections_path)):
            try:
                read_jsonl(path)
            except Exception as e:
                out.append(f"ERROR {hid}/{name}.jsonl: {e}")
        if deep and home.leases_dir.exists():
            for p in home.leases_dir.glob("*.json"):
                l = lease_get(home, p.stem)
                if l and l.get("expired"):
                    out.append(f"WARN {hid}: lease on {p.stem} by {l['agent']} expired at {l.get('renewed')}")
    return out
