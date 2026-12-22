"""`lab migrate`: upgrade a v1 lab (lab/LAB.md, experiments/E07-slug) to v2, after a full backup (docs/14)."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

from . import SCHEMA, VERSION
from .util import clean, die, iso, read_json, slugify, write_json, write_text, words

V1_EXP = re.compile(r"^E(\d+)-([a-z0-9-]+)$")


def _section(md, title):
    m = re.search(rf"^## {re.escape(title)}\s*\n(.*?)(?=^## |\Z)", md, re.S | re.M)
    return m.group(1).strip() if m else ""


TRAILING = {"a", "an", "the", "and", "or", "of", "to", "in", "on", "by", "for", "with", "its", "their", "from", "at"}


def _short_title(text, n):
    """At most n words, cut so it doesn't end on a dangling 'with its'."""
    ws = text.split()
    if len(ws) <= n:
        return text
    ws = ws[:n]
    while len(ws) > 2 and ws[-1].lower().strip(",;:") in TRAILING:
        ws.pop()
    return " ".join(ws).rstrip(",;:")


def _first_words(text, n):
    text = " ".join(text.split())
    if words(text) <= n:
        return text
    sents = re.split(r"(?<=[.!?])\s+", text)
    out = ""
    for s in sents:
        if words(out + " " + s) > n:
            break
        out = (out + " " + s).strip()
    return out or " ".join(text.split()[:n])


def migrate(path, home="main", preset="program", dry_run=False):
    from .model import KIT, Lab, Home, all_narratives
    path = Path(path).resolve()
    labdir = path if (path / "LAB.md").exists() else path / "lab"
    if not (labdir / "LAB.md").exists():
        die(f"no v1 lab at {path} (looked for LAB.md)")
    if (labdir / "lab.json").exists() and (read_json(labdir / "lab.json", {}) or {}).get("schema") == 2:
        die(f"{labdir} is already a v2 lab")
    report = [f"v1 lab: {labdir}"]
    exps = sorted([d for d in (labdir / "experiments").iterdir() if d.is_dir() and V1_EXP.match(d.name)],
                  key=lambda d: int(V1_EXP.match(d.name).group(1))) if (labdir / "experiments").exists() else []
    lab_md = (labdir / "LAB.md").read_text()
    stories = read_json(labdir / "tracker" / "state" / "stories.json", []) or []
    threads = {}
    for line in _section(lab_md, "Threads").splitlines():
        m = re.match(r"-\s*`([^`]+)`\s*:\s*(.*)", line.strip())
        if m:
            threads[m.group(1)] = m.group(2).strip()
    for d in exps:
        c = read_json(d / "card.json", {}) or {}
        if c.get("thread"):
            threads.setdefault(c["thread"], "")
    report.append(f"{len(exps)} experiments, {len(threads)} threads → seed narratives, home `{home}` ({preset})")
    if dry_run:
        for t in threads:
            report.append(f"  thread {t} → narrative (seed)")
        for d in exps:
            n = int(V1_EXP.match(d.name).group(1))
            report.append(f"  {d.name} → E{n:03d}-{V1_EXP.match(d.name).group(2)}")
        report.append("dry run: nothing written")
        return report

    backup = labdir.parent / f"{labdir.name}.v1-backup"
    if backup.exists():
        die(f"{backup} exists; move it away first")
    shutil.copytree(labdir, backup)
    report.append(f"backup: {backup}")

    # the v2 skeleton, next to the v1 files, which then move out
    v1_items = [p for p in labdir.iterdir()]
    old = labdir / ".v1"
    old.mkdir()
    for p in v1_items:
        shutil.move(str(p), str(old / p.name))
    from .cli import LAUNCHER
    for sub in ("homes", "templates", "literature", "state"):
        (labdir / sub).mkdir(exist_ok=True)
    shutil.copytree(KIT / "labkit", labdir / "kit" / "labkit", ignore=shutil.ignore_patterns("__pycache__"))
    for sub in ("templates", "ui"):
        if (KIT / sub).exists():
            shutil.copytree(KIT / sub, labdir / "kit" / sub, ignore=shutil.ignore_patterns("__pycache__", "node_modules"))
    if (KIT / "PROTOCOL.md").exists():
        shutil.copy(KIT / "PROTOCOL.md", labdir / "PROTOCOL.md")
    write_text(labdir / "lab.py", LAUNCHER)
    (labdir / "lab.py").chmod(0o755)
    tcfg = read_json(old / "tracker" / "config.json", {}) or {}
    clusters = {c["label"]: {k: v for k, v in c.items() if k != "label"} for c in (tcfg.get("compute") or {}).get("clusters", [])}
    name = slugify(labdir.parent.name) or "lab"
    write_json(labdir / "lab.json", {"schema": 2, "version": VERSION, "name": name, "created": iso(), "default_home": home,
                                      "store": f"~/lab-store/{name}", "migrated_from": "v1", "migrated": iso(),
                                      "agents": {"host": "local", "claude": "claude", "permission_mode": "acceptEdits", "model": "",
                                                 "max_live": 8, "max_budget_usd": 0, "allowed_tools_by_role": {}, "allowed_tools": ""},
                                      "compute": {"clusters": clusters, "local": {"gpus": 0}},
                                      "publish": {"artifact": (tcfg.get("artifact") or {}).get("slug", ""), "include_directives": False}})
    from .model import GITIGNORE
    write_text(labdir / ".gitignore", GITIGNORE)
    lab = Lab(labdir)
    from .cli import _home_new
    import io, contextlib
    with contextlib.redirect_stdout(io.StringIO()):
        h = _home_new(lab, home, preset, re.sub(r"^#\s*", "", lab_md.splitlines()[0]).strip() or home)
    # objective from LAB.md
    goal = _section(lab_md, "Goal")
    bar = _section(lab_md, "The bar")
    hj = h.json
    hj["objective"].update({"goal": _first_words(goal, 50), "bar": _first_words(" ".join(re.sub(r"^\s*\d+\.\s*", "", l)
                                                                                          for l in bar.splitlines() if l.strip()), 80),
                            "version": 1})
    hj["objective"]["history"] = [{"version": 1, "time": iso(), "why": "migrated from v1 LAB.md", "was": {}}]
    hj["migrated"] = {"from": "v1", "time": iso()}
    h.save_json(hj)
    context = "\n\n".join(f"### {t}\n\n{_section(lab_md, t)}" for t in ("Goal", "The bar", "Constraints") if _section(lab_md, t))
    md = h.home_md.read_text().replace("*Why this home exists, in the researcher's words.*",
                                       "Carried over from the v1 LAB.md:\n\n" + context)
    gl = _section(lab_md, "Glossary")
    if gl:
        md = md.replace("*Terms this home uses.*", gl)
    write_text(h.home_md, md)
    from .policy import add_directive, as_role
    with as_role("researcher"):
        for line in _section(lab_md, "Constraints").splitlines():
            line = line.strip()
            if line.startswith("- "):
                add_directive(h, re.sub(r"\*\*", "", line[2:]), source="v1 LAB.md constraints")
    # threads → seed narratives
    from .actions import narrative_create
    from .model import load_narrative, save_narrative
    nmap = {}
    with as_role("researcher"):
        for t, desc in threads.items():
            st = next((s for s in stories if s.get("id") == t), {})
            full = " ".join((st.get("title") or t.replace("-", " ")).split())
            title = _short_title(full, 8)
            nid, d, n = narrative_create(h, t, title, "", "", "", _first_words(st.get("scope", ""), 25),
                                         _first_words(st.get("one_line") or desc, 30))
            if st.get("goal"):
                n["why"] = _first_words(st["goal"], 60)
            n["migrated"] = {"thread": t, "findings": st.get("findings", ""), "limits": st.get("limits", "")}
            save_narrative(h, d, n)
            nmap[t] = nid
            report.append(f"  thread {t} → {nid} (seed: write its thesis, claims and kill)"
                          + (f"; title shortened from \"{full}\"" if title != full else ""))
    # experiments
    aliases = {}
    for d in exps:
        n_, slug = V1_EXP.match(d.name).groups()
        eid = f"E{int(n_):03d}"
        src = old / "experiments" / d.name
        dest = h.experiments_dir / f"{eid}-{slug}"
        shutil.copytree(src, dest)
        c = read_json(dest / "card.json", {}) or {}
        card = _card_v1_to_v2(c, eid, slug, h, nmap)
        write_json(dest / "card.json", card)
        pre = read_json(dest / "PREREG.json", None)
        if pre:
            for hh in pre.get("hypotheses", []):
                hh.setdefault("claim", "")
            write_json(dest / "PREREG.json", pre)
        if (dest / "LOG.md").exists():
            t = (dest / "LOG.md").read_text().replace(f"# {c.get('id', '')} log", f"# {eid} log", 1)
            write_text(dest / "LOG.md", t)
        from .model import save_card
        save_card(h, dest, card)
        aliases[c.get("id") or f"E{n_}"] = eid
        report.append(f"  {d.name} → {dest.name}")
    write_json(h.state_dir / "aliases.json", aliases)
    _remap_ids(h, aliases)
    know = read_json(old / "knowledge.json", []) or []
    for k in know:
        k["exps"] = [aliases.get(x, x) for x in k.get("exps") or []]
        k.setdefault("claims", [])
    from .model import save_knowledge
    save_knowledge(h, know)
    report.append(f"knowledge: {len(know)} entries")
    shutil.rmtree(old)
    from .compiler import compile_home
    compile_home(h)
    report.append("done. Next: give each seed narrative a thesis, two claims and a kill; attach hypotheses to claims "
                  "(`lab.py hyp set EXXX HN --claim N01.C1`); `lab.py signal list` shows what is still loose.")
    return report


def _remap_ids(home, aliases):
    """v1 ids (E01) inside cards' links and text become v2 ids (E001)."""
    import re
    from .model import save_card
    if not aliases:
        return
    rx = re.compile(r"\b(" + "|".join(re.escape(k) for k in sorted(aliases, key=len, reverse=True)) + r")\b")

    def fix(v):
        if isinstance(v, str):
            return rx.sub(lambda m: aliases[m.group(1)], v)
        if isinstance(v, list):
            return [fix(x) for x in v]
        if isinstance(v, dict):
            return {k: fix(x) for k, x in v.items()}
        return v
    for d in sorted(home.experiments_dir.iterdir()):
        card = read_json(d / "card.json", None)
        if not card:
            continue
        for k in ("depends_on", "status", "latest", "next", "design", "why", "question", "plain", "answers"):
            if k in card:
                card[k] = fix(card[k])
        for hh in card.get("hypotheses", []):
            hh["statement"] = fix(hh.get("statement", ""))
            hh["evidence_note"] = fix(hh.get("evidence_note", ""))
        save_card(home, d, card)


def _card_v1_to_v2(c, eid, slug, home, nmap):
    from .model import new_card, load_template
    from .policy import as_role
    with as_role("researcher"):
        t = load_template(home, "ab")
        card = new_card(home, eid, slug, c.get("title", slug), t, nmap.get(c.get("thread", ""), ""), False, c.get("hunch", ""), "")
    card["contributors"] = [{"kind": "human", "name": c.get("owner") or "researcher", "what": "owner (v1)"}]
    for k in ("state", "status", "verdict", "question", "why", "design", "latest", "next", "kill", "compute", "jobs",
              "depends_on", "knowledge", "registered", "created", "sessions"):
        if c.get(k) not in (None, ""):
            card[k] = c[k]
    card["code"] = [c["code"]] if isinstance(c.get("code"), str) and c.get("code") else (c.get("code") or [])
    card["plain"] = {"one_line": (c.get("plain") or {}).get("one_line", ""),
                     "findings": list((c.get("plain") or {}).get("findings") or []),
                     "running": list((c.get("plain") or {}).get("running") or []),
                     "limits": list((c.get("plain") or {}).get("limits") or [])}
    if c.get("lane"):
        card["answers"]["lane"] = c["lane"]
    card["v1_id"] = c.get("id", "")
    card["template"] = "ab"
    card["ladder"] = []
    order = {"idea": 0, "designed": 1, "registered": 2, "running": 3, "done": 4}
    card["reached"] = c.get("state") if c.get("state") in order else ("registered" if c.get("registered") else "idea")
    if not card["narrative"]:
        card["pool"] = False  # an orphan: the `orphan` detector asks the director to attach it
    hyps = []
    for h in c.get("hypotheses", []):
        hyps.append({"id": h["id"], "statement": h.get("statement", ""), "claim": "", "prior": h.get("prior"),
                     "sense": "supports", "status": h.get("status", "draft"), "result": h.get("result", ""), "qualifier": "",
                     "evidence": [], "evidence_note": h.get("evidence", ""), "seeds": 0, "families": [],
                     "since": h.get("since", ""), "registered_at": h.get("registered_at", ""),
                     "post_hoc": h.get("status") in ("holds", "partial", "fails", "inconclusive") and not h.get("registered_at")})
    card["hypotheses"] = hyps
    card["done_at"] = c.get("done_at", "") or (c.get("updated", "") if c.get("state") == "done" else "")
    return card
