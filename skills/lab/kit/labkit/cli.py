"""The `lab` command: the only writer of a lab's records (docs/14). Run `lab.py -h`, or `lab.py <group> -h`."""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import sys
from pathlib import Path

from . import VERSION
from .util import LabError, clean, die, iso, read_json, write_json, write_text, slugify

OUT = sys.stdout


def say(*parts):
    print(*parts, file=OUT, flush=True)  # a background heartbeat's log is read while it runs


def dump(obj):
    say(json.dumps(obj, indent=1, ensure_ascii=False, default=str))


# ---------------------------------------------------------------- setup

def c_init(a, lab):
    from .model import KIT, Lab
    root = Path(a.path).expanduser().resolve()
    labdir = root if (a.here or root.name == "lab") else root / "lab"
    if (labdir / "lab.json").exists():
        die(f"{labdir} already has a lab")
    labdir.mkdir(parents=True, exist_ok=True)
    for sub in ("homes", "templates", "literature", "state"):
        (labdir / sub).mkdir(exist_ok=True)
    kit = labdir / "kit"
    if not a.no_copy:
        if kit.exists():
            shutil.rmtree(kit)
        kit.mkdir()
        shutil.copytree(KIT / "labkit", kit / "labkit", ignore=shutil.ignore_patterns("__pycache__"))
        for d in ("templates", "ui"):
            if (KIT / d).exists():
                shutil.copytree(KIT / d, kit / d, ignore=shutil.ignore_patterns("__pycache__", "node_modules"))
        for f in ("PROTOCOL.md",):
            if (KIT / f).exists():
                shutil.copy(KIT / f, labdir / f)
        from .model import copy_role_guides
        copy_role_guides(kit)
    launcher = labdir / "lab.py"
    write_text(launcher, LAUNCHER)
    launcher.chmod(0o755)
    name = slugify(root.name if root.name != "lab" else root.parent.name) or "lab"
    from .hosts import codex_setting
    cfg = {"schema": 2, "version": VERSION, "name": name, "created": iso(), "default_home": "",
           "store": f"~/lab-store/{name}",
           "agents": {"host": {"local": "claude"}.get(a.host, a.host), "hosts": {"critic": "other"}, "fallback": True,
                      "claude": "claude", "codex": codex_setting(), "codex_model": "", "codex_sandbox": "workspace-write", "codex_flags": [],
                      "permission_mode": "acceptEdits", "model": "", "max_live": 8, "max_live_by_host": {}, "max_budget_usd": 0,
                      "allowed_tools_by_role": {}, "allowed_tools": "", "tokens_per_day": 200000000, "usd_per_day": 0},
           "run": {"every_minutes": 5, "hours": 2, "agents": 3, "director": True, "runners": True, "critics": True, "links": True, "link_role": "critic",
                   "director_min_gap_minutes": 30,
                   "runner_gap_minutes": 20, "max_stalls": 2, "max_spawn_per_beat": 4, "max_session_minutes": 180,
                   "silent_minutes": 45, "probe_minutes": 30,
                   "usage_pause_at": 90, "weekly_pause_at": 70, "usage_stop_at": 97, "allow_extra_usage": False,
                   "stop_over_cap": False},
           "compute": {"max_gpus": 0, "clusters": {}, "local": {"gpus": 0}},
           "data": {"stores": {}},
           "publish": {"artifact": "", "include_directives": False}}
    write_json(labdir / "lab.json", cfg)
    from .model import GITIGNORE
    write_text(labdir / ".gitignore", GITIGNORE)
    say(f"lab created at {labdir}")
    from .hosts import binary
    found = [h for h in ("claude", "codex") if binary(Lab(labdir), h)]
    say(f"  agents start on {cfg['agents']['host']}" + ("; critics on the other model, " + " and ".join(found) + " being installed"
                                                        if len(found) == 2 else "") + " (agents.host, agents.hosts)")
    say(f"  run it with: python3 {launcher} <command>   (or alias lab='python3 {launcher}')")
    if a.home:
        lab = Lab(labdir)
        _home_new(lab, a.home, a.preset, a.title or a.home, a.mode)
    else:
        say(f"  next: python3 {launcher} home new <id> --preset program --title \"...\"")
    return 0


LAUNCHER = '''#!/usr/bin/env python3
"""This lab's `lab` command. Runs the kit pinned in ./kit (copied by `lab.py init`)."""
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
for p in (here / "kit", here, here.parent):
    if (p / "labkit").is_dir():
        sys.path.insert(0, str(p))
        break
from labkit.cli import main  # noqa: E402

sys.exit(main(sys.argv[1:], launcher=__file__))
'''


def _home_new(lab, hid, preset, title, mode=None):
    from .model import Home
    from .pages import render_home_md
    from .settings import MODES, PRESETS, new_home_json
    hid = slugify(hid)
    if preset not in PRESETS:
        die(f"preset must be one of {', '.join(PRESETS)}")
    d = lab.homes_dir / hid
    if (d / "home.json").exists():
        die(f"home {hid} exists")
    for sub in ("narratives", "experiments", "reviews", "mail", "leases", "templates"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    hj = new_home_json(hid, clean(title), preset)
    if mode:
        if mode not in MODES:
            die(f"mode must be one of {', '.join(MODES)}")
        hj["objective"]["mode"] = mode
    write_json(d / "home.json", hj)
    home = Home(lab, hid)
    render_home_md(home)
    cfg = lab.config
    if not cfg.get("default_home"):
        cfg["default_home"] = hid
        lab.save_config(cfg)
    home.event("Objective", hid, f"Home {hid} created ({preset})", report=True)
    say(f"home {hid} created with the {preset} preset. Write the objective next:")
    say(f"  lab.py objective set --goal \"...\" --bar \"...\"   (the researcher's alone)")
    return home


def c_home(a, lab):
    from .pages import render_home_md
    if a.action == "new":
        _home_new(lab, a.id, a.preset, a.title or a.id, a.mode)
    elif a.action == "list":
        for h in lab.homes():
            obj = h.json.get("objective") or {}
            mark = "*" if h.id == lab.config.get("default_home") else " "
            say(f"{mark} {h.id:<16} {h.settings['preset']:<10} {obj.get('mode', ''):<8} v{h.objective_version} {h.title}")
    elif a.action == "show":
        h = lab.home(a.id or a.home)
        dump({"home.json": h.json, "effective": {k: h.settings[k] for k in ("preset", "limits", "policy", "decisions", "review",
                                                                          "strength_bar", "stall_window_hours")}})
    elif a.action == "default":
        h = lab.home(a.id)
        cfg = lab.config
        cfg["default_home"] = h.id
        lab.save_config(cfg)
        say(f"default home: {h.id}")
    elif a.action == "set":
        from .decider import HOME_LIMITS, act_problem, home_limit_problem, is_decider
        from .policy import require_researcher
        h = lab.home(a.id or a.home)
        if is_decider() and a.key in HOME_LIMITS:
            why = act_problem(h, "") or home_limit_problem(["home", "set", "--key", a.key, "--value", a.value])
            if why:
                die(f"not the decider's to change: {why}")
        else:
            require_researcher("changing a home's settings")
        hj = h.json
        keys = a.key.split(".")
        if keys[0] in ("objective", "policy", "schema", "id"):
            die(f"use `lab.py {'objective set' if keys[0] == 'objective' else 'policy set'}` for {keys[0]}")
        cur = hj
        for k in keys[:-1]:
            cur = cur.setdefault(k, {})
        try:
            val = json.loads(a.value)
        except ValueError:
            val = a.value
        cur[keys[-1]] = val
        h.save_json(hj)
        h.settings  # validate
        render_home_md(h)
        h.event("Objective", h.id, f"setting {a.key} = {a.value}", report=True)
        say(f"{h.id}: {a.key} = {json.dumps(val)}")
    return 0


def c_objective(a, lab):
    from .policy import require_researcher
    from .pages import render_home_md
    from .settings import DELIVERABLES, HORIZONS, MODES
    from .util import sha256_bytes
    home = lab.home(a.home)
    if a.action == "show":
        dump(home.json.get("objective"))
        return 0
    require_researcher("changing the objective")
    hj = home.json
    obj = hj.setdefault("objective", {})
    before = {k: v for k, v in obj.items() if k not in ("history", "version", "hash")}
    for k, allowed in (("mode", MODES), ("horizon", HORIZONS), ("deliverable", DELIVERABLES)):
        v = getattr(a, k)
        if v:
            if v not in allowed:
                die(f"{k} must be one of {', '.join(allowed)}")
            obj[k] = v
    for k in ("goal", "bar", "until", "a", "b", "metric"):
        v = getattr(a, k.replace("-", "_"), None)
        if v is not None:
            obj[k] = clean(v)
    if a.out_of_scope:
        hj["out_of_scope"] = [clean(x) for x in a.out_of_scope]
    after = {k: v for k, v in obj.items() if k not in ("history", "version", "hash")}
    if after == before and not a.out_of_scope:
        say("nothing changed")
        return 0
    if obj.get("goal"):
        from .util import words
        if words(obj["goal"]) > home.settings["word_budgets"].get("goal", 50):
            die(f"the goal is {words(obj['goal'])} words; the limit is {home.settings['word_budgets'].get('goal', 50)}")
    obj["version"] = int(obj.get("version") or 0) + 1
    obj["hash"] = sha256_bytes(json.dumps(after, sort_keys=True).encode())[:12]
    obj.setdefault("history", []).append({"version": obj["version"], "time": iso(), "why": clean(a.why or ""),
                                          "was": before})
    home.save_json(hj)
    render_home_md(home)
    home.event("Objective", home.id, f"Objective v{obj['version']}: {obj.get('goal', '')}" + (f" (why: {a.why})" if a.why else ""),
               report=True)
    say(f"{home.id} objective v{obj['version']}. Open narratives are re-scored at the next director tick (objective-drift).")
    return 0


def c_template(a, lab):
    from .model import load_template, template_names
    home = lab.home(a.home) if lab.home_ids() else None
    if a.action == "list":
        names = template_names(home) if home else sorted(p.name for p in (lab.kit_dir / "templates").iterdir()
                                                          if (p / "template.json").exists())
        enabled = set(home.settings.get("templates", [])) if home else set(names)
        for n in names:
            t = load_template(home, n) if home else read_json(lab.kit_dir / "templates" / n / "template.json", {})
            say(f"{'+' if n in enabled else ' '} {n:<15} {t.get('summary', '')}")
    elif a.action == "show":
        t = load_template(home, a.name)
        guide = Path(t["_dir"]) / "GUIDE.md"
        say(json.dumps({k: v for k, v in t.items() if not k.startswith("_")}, indent=1))
        if guide.exists():
            say("\n" + guide.read_text())
    elif a.action == "new":
        from .policy import require_researcher
        require_researcher("adding a template")
        base = load_template(home, a.base or "ab")
        dest = (home.templates_dir if a.scope == "home" else lab.templates_dir) / slugify(a.name)
        if dest.exists():
            die(f"{dest} exists")
        shutil.copytree(base["_dir"], dest)
        t = read_json(dest / "template.json")
        t["name"], t["title"], t["based_on"] = slugify(a.name), a.title or a.name, base["name"]
        write_json(dest / "template.json", t)
        say(f"template {t['name']} created at {dest}; edit template.json and GUIDE.md")
    return 0


# ---------------------------------------------------------------- reading

def c_compile(a, lab):
    from .compiler import compile_home, compile_lab
    if a.all:
        out = compile_lab(lab)
        say(f"compiled {len(out['homes'])} homes")
        return 0
    s = compile_home(lab.home(a.home))
    say(f"compiled {s['home']['id']}: {len(s['narratives'])} narratives, {len(s['experiments'])} experiments, "
        f"{sum(s['signal_counts'].values())} open signals ({s['signal_counts'].get('bad', 0)} bad)")
    return 0


def c_brief(a, lab):
    from .compiler import compile_home, mark_seen
    home = lab.home(a.home)
    s = compile_home(home)
    b = s["brief"]
    if a.json:
        dump(b)
    else:
        obj = s["home"]["objective"]
        say(f"Since you looked ({(b['since'] or 'the start')[:16]} → {b['until'][:16]})  {home.id} · objective v{obj.get('version', 0)}")
        for i, it in enumerate(b["items"], 1):
            say(f"{i}  {it['text']}" + (f"   ▸ {it['link']}" if it.get("link") else ""))
    if not a.peek:
        mark_seen(home)
    return 0


def _due(d):
    return d["due"][:16] + "Z" if d.get("due") else "-"


def c_status(a, lab):
    from .compiler import compile_home
    home = lab.home(a.home)
    s = compile_home(home)
    if a.json:
        dump({k: s[k] for k in ("home", "board", "seeds", "running", "pool", "signal_counts", "attention")})
        return 0
    obj = s["home"]["objective"]
    say(f"{home.id} · {home.title} · objective v{obj.get('version', 0)} · {s['home']['preset']} · {obj.get('mode', '')}")
    if obj.get("goal"):
        say(f"  goal: {obj['goal']}")
    say(f"\nDECISIONS ({len(s['decisions'])})   attention {s['attention']['today']}/{s['attention']['cap']} today")
    for d in s["decisions"][:8]:
        say(f"  {d['id']}  {d['title']:<44} due {_due(d):<17} default: {d.get('default') or 'none'}")
    runs = [e for e in s["experiments"] if e.get("run_ask")]
    if runs:
        say(f"\nFOR THE RESEARCHER TO RUN ({len(runs)})   when done: lab mail runner-<E0xx> \"what came back, and where\"")
        for e in runs:
            say(f"  {e['id']} step {e['run_ask']['step']}  {e['run_ask']['path']}")
    mail = [m for m in s["mail"] if m["state"] == "open"]
    if mail:
        say(f"\nMESSAGES FOR THE RESEARCHER ({len(mail)})   answer: lab mail researcher --done <n> \"reply\"")
        for m in mail[-5:]:
            say(f"  {m['n']}. {m['time'][:16]}Z from {m['from']}: {m['text'][:110]}{'…' if len(m['text']) > 110 else ''}")
    say("\nNARRATIVES")
    marks = {"supported": "●", "contested": "◐", "refuted": "✗", "weak": "◔", "testing": "◌", "open": "○", "cut": "–"}
    by_id = {n["id"]: n for n in s["narratives"]}
    for nid in s["board"][:10]:
        n = by_id[nid]
        h = n.get("health") or {}
        hs = h.get("health", "")
        if hs == "stalled":
            hs += f" {h.get('days', 0)}d"
        burn = f"{int(n['burn'] * 100)}%" if n.get("burn") is not None else "-"
        say(f"  {n['id']}  {n['title'][:32]:<32} {''.join(marks.get(m, '?') for m in n['marks']):<6} "
            f"{n['core_supported']}/{n['core_total']} core  {n['stage']:<10} {hs:<12} budget {burn:<5} running {len(n['running'])}")
    tail = []
    if s["seeds"]:
        tail.append(f"{len(s['seeds'])} seed{'s' if len(s['seeds']) != 1 else ''} waiting")
    tail.append(f"exploration pool {len(s['pool'])}/{s['home']['limits']['exploration']['max_running']}")
    closed = [by_id[x] for x in s["closed_narratives"]]
    if closed:
        tail.append(f"{sum(1 for n in closed if n['state'] == 'complete')} complete · {sum(1 for n in closed if n['state'] == 'dropped')} dropped")
    say("  + " + " · ".join(tail))
    ex = {e["id"]: e for e in s["experiments"]}
    say(f"\nRUNNING NOW ({len(s['running'])})   signals: {s['signal_counts'].get('bad', 0)} bad · "
        f"{s['signal_counts'].get('warn', 0)} warn · {s['signal_counts'].get('info', 0)} info")
    for eid in s["running"][:8]:
        e = ex[eid]
        step = f"step {e['step']}" if e.get("step") is not None else e["state"]
        say(f"  {eid} {step} · {', '.join(e['claims'][:2]) or 'pool'} · {e.get('lease') or 'no runner'} · {e['title'][:50]}")
    if len(s["running"]) > 8:
        say(f"  … {len(s['running']) - 8} more under operations")
    design = [e for e in s["experiments"] if e["state"] in ("idea", "designed", "registered")]
    if design:
        say(f"\nBEFORE THEY RUN ({len(design)})")
        for e in design[:12]:
            say(f"  {e['id']} {e['doing']} · {e['lease'] or 'no runner'} · {e['title'][:50]}")
    return 0


def c_show(a, lab):
    from .compiler import compile_home
    from .model import norm_exp_id
    home = lab.home(a.home)
    x = a.id.strip()
    s = compile_home(home)
    if x.upper().startswith("E"):
        dump(read_json(home.state_dir / "exp" / f"{norm_exp_id(x)}.json"))
    elif x.upper().startswith("N"):
        nid = x.split(".")[0].upper()
        n = next((n for n in s["narratives"] if n["id"] == f"N{int(nid[1:]):02d}"), None) or die(f"no narrative {x}")
        if "." in x:
            dump(next((c for c in n["claims"] if c["ref"].upper() == x.upper()), None) or die(f"no claim {x}"))
        else:
            dump(n)
    elif x.upper().startswith("I"):
        dump(next((h for h in __import__("labkit.model", fromlist=["hunches"]).hunches(home) if h["id"] == x.upper()), None))
    elif x.upper().startswith("D"):
        from .policy import find_decision
        dump(find_decision(home, x))
    elif x.upper().startswith("S"):
        dump(next((g for g in s["signals"] if g["id"] == x.upper()), None) or die(f"no open signal {x}"))
    elif x.upper().startswith("K"):
        dump(next((k for k in s["knowledge"] if k["id"] == x.upper()), None) or die(f"no knowledge {x}"))
    elif x.upper().startswith("V"):
        from .model import load_review
        dump(load_review(home, x.upper()))
    else:
        die("show takes an id: E031, N02, N02.C3, I052, D014, S118, K07, V007")
    return 0


def c_page(a, lab):
    from .model import load_card, load_facts, load_narrative, load_template
    from .pages import exp_page, render_exp_page_md, render_narrative_files
    home = lab.home(a.home)
    x = a.id.upper()
    if x.startswith("N"):
        d = home.narr_dir(x)
        render_narrative_files(home, d, load_narrative(d))
        say((d / "PAGE.md").read_text())
        return 0
    d = home.exp_dir(x)
    card = load_card(d)
    t = load_template(home, card.get("template") or "ab")
    facts = load_facts(d)
    if a.json:
        dump(exp_page(home, card, t, facts))
    else:
        say(render_exp_page_md(home, card, t, facts))
    return 0


def c_find(a, lab):
    from .compiler import search_index, build_ctx, compile_home
    from .util import tokens
    homes = lab.homes() if a.all else [lab.home(a.home)]
    q = tokens(" ".join(a.words))
    hits = []
    for h in homes:
        compile_home(h)
        for r in read_json(h.state_dir / "search.json", []) or []:
            t = tokens(r["text"]) | {r["id"].lower()}
            score = len(q & t)
            if score or any(w.lower() in r["id"].lower() for w in a.words):
                hits.append((score, h.id, r))
    hits.sort(key=lambda x: -x[0])
    for score, hid, r in hits[: a.limit]:
        say(f"{hid}/{r['id']:<14} {r['kind']:<10} {r['text'][:90]}")
    if not hits:
        say("nothing found")
    return 0


# ---------------------------------------------------------------- narratives and claims

def c_narr(a, lab):
    from .actions import narrative_create, narrative_narrow, narrative_set_state
    from .model import load_narrative, save_narrative, guard_write
    from .pages import check_budget
    from .policy import gate
    home = lab.home(a.home)
    if a.action == "new":
        ok, info = gate(home, "narrative.seed", f"Seed narrative: {a.title}?", a.thesis or a.title,
                        ["narr", "new", a.slug, "--title", a.title, "--thesis", a.thesis or "", "--why", a.why or "",
                         "--kill", a.kill or "", "--scope", a.scope or "", "--one-line", a.one_line or ""])
        if not ok:
            say(f"asked the researcher: {info['id']} ({info['level']})")
            return 0
        nid, d, n = narrative_create(home, a.slug, a.title, a.thesis or "", a.why or "", a.kill or "", a.scope or "",
                                     a.one_line or "", a.parent or "")
        say(f"{nid} seeded: {d}")
        say(f"  next: two claims (lab.py claim add {nid} \"...\") and a kill criterion; it turns active at its first registration")
        return 0
    if a.action == "list":
        from .compiler import compile_home
        s = compile_home(home)
        for n in s["narratives"]:
            if n["state"] in ("complete", "dropped", "merged") and not a.all:
                continue
            say(f"{n['id']}  {n['state']:<8} {n['stage']:<10} {n['core_supported']}/{n['core_total']} core  {n['title']}")
        return 0
    d = home.narr_dir(a.id)
    n = load_narrative(d)
    guard_write(home, n["id"], force=a.force)
    if a.action == "set" and len(getattr(a, "sets", [])) > 1:
        for f, v in a.sets:
            a.field, a.value = f, v
            a.sets = [(f, v)]
            c_narr(a, lab)
        return 0
    if a.action == "set":
        f = a.field
        budgets = {"title": "narrative_title", "thesis": "thesis", "why": "narrative_why", "kill": "kill", "scope": "scope",
                   "one_line": "one_line"}
        if f in budgets:
            if f == "thesis" and n["state"] != "seed":
                die("an active thesis changes by narrowing (`lab.py narr narrow`), so its history is kept")
            n[f] = check_budget(home, f, a.value, budgets[f])
            if f == "thesis":
                n["history"][-1]["thesis"] = n[f]
        elif f in ("budget.gpu_hours", "budget.agent_hours", "budget.tokens", "budget.max_experiments", "budget.until"):
            key = f.split(".")[1]
            if key != "until":
                try:
                    float(a.value)
                except ValueError:
                    die(f"{f} is a number, not {a.value!r}")
            old = (n.get("budget") or {}).get(key)
            if old and key != "until" and float(a.value) > float(old) and n["state"] == "active":
                from .decider import budget_problem, is_decider
                why = budget_problem(home, n["id"], key, a.value) if is_decider() else ""
                if why:
                    die(f"{why}. Ask the researcher for more (`lab.py ask`)")
                ok, info = gate(home, "budget.extend", f"Raise {n['id']}'s {key} to {a.value}?",
                                f"{n['id']} wants {a.value} {key} (now {old}).", ["narr", "set", n["id"], f, a.value],
                                target=n["id"])
                if not ok:
                    say(f"asked the researcher: {info['id']}")
                    return 0
                n.setdefault("budget_raised", {})[key] = iso()
            n.setdefault("budget", {})[key] = a.value if key == "until" else float(a.value)
        elif f == "pinned":
            from .policy import require_researcher
            require_researcher("pinning a narrative")
            n["pinned"] = a.value.lower() in ("1", "true", "yes")
        elif f.startswith("answers."):
            n.setdefault("answers", {})[f.split(".", 1)[1]] = clean(a.value)
        elif f == "rescored":
            n["rescored_version"] = home.objective_version
        else:
            die("fields: title, thesis, why, kill, scope, one_line, budget.gpu_hours|agent_hours|tokens|max_experiments|until, "
                "pinned, answers.<id>, rescored")
        save_narrative(home, d, n)
        say(f"{n['id']} {f} set")
    elif a.action == "state":
        action = {"dropped": "narrative.drop", "complete": "narrative.complete"}.get(a.state)
        if action:
            if a.state == "complete":
                die("a narrative completes when the researcher approves its paper: `lab.py paper approve " + n["id"] + "`")
            from .decider import require_judged
            require_judged(home, n["id"])
            ok, info = gate(home, action, f"Drop narrative {n['id']}?", a.why or "", ["narr", "state", n["id"], a.state,
                                                                                   "--why", a.why or ""], target=n["id"])
            if not ok:
                say(f"asked the researcher: {info['id']} ({info['level']})")
                return 0
        narrative_set_state(home, d, n, a.state, a.why or "")
        if a.state == "dropped":
            from .actions import set_exp_state
            from .model import all_cards
            for c in all_cards(home):
                if c.get("narrative") == n["id"] and c.get("state") in ("idea", "designed", "registered", "running", "paused"):
                    dd = Path(c.pop("_dir"))
                    set_exp_state(home, dd, c, "dropped", f"its narrative {n['id']} was dropped: {a.why or ''}")
                    say(f"  {c['id']} dropped with it")
            from .paper import null_note
            null_note(home, n["id"])
            say(f"{n['id']} dropped; null-result note at {d / 'paper' / 'NULL.md'}")
        else:
            say(f"{n['id']} → {a.state}")
    elif a.action == "narrow":
        ok, info = gate(home, "narrative.narrow", f"Narrow {n['id']}'s thesis?", a.why or "",
                        ["narr", "narrow", n["id"], "--thesis", a.thesis, "--why", a.why or ""] + sum([["--cut", c] for c in a.cut or []], []),
                        target=n["id"])
        if not ok:
            say(f"asked the researcher: {info['id']} ({info['level']})")
            return 0
        narrative_narrow(home, d, n, a.thesis, [c.upper() for c in a.cut or []], a.why or "")
        say(f"{n['id']} narrowed (thesis v{len(n['history'])})")
    elif a.action == "fork":
        ok, info = gate(home, "narrative.fork", f"Fork {a.title} from {n['id']}?", a.why or "",
                        ["narr", "fork", n["id"], a.slug, "--title", a.title, "--thesis", a.thesis or "", "--why", a.why or ""],
                        target=n["id"])
        if not ok:
            say(f"asked the researcher: {info['id']} ({info['level']})")
            return 0
        nid, d2, n2 = narrative_create(home, a.slug, a.title, a.thesis or "", a.why or "", "", "", "", parent=n["id"])
        home.event("Pivot", n["id"], f"forked {nid} from {n['id']}: {a.why or ''}", report=True)
        say(f"{nid} forked from {n['id']}")
    elif a.action == "merge":
        into_d = home.narr_dir(a.into)
        into = load_narrative(into_d)
        ok, info = gate(home, "narrative.merge", f"Merge {n['id']} into {into['id']}?", a.why or "",
                        ["narr", "merge", n["id"], "--into", into["id"], "--why", a.why or ""], target=n["id"])
        if not ok:
            say(f"asked the researcher: {info['id']} ({info['level']})")
            return 0
        n["merged_into"] = into["id"]
        save_narrative(home, d, n)
        narrative_set_state(home, d, n, "merged", f"merged into {into['id']}: {a.why or ''}")
        say(f"{n['id']} merged into {into['id']}; move its experiments with `lab.py set EXX narrative {into['id']}`")
    return 0


def c_claim(a, lab):
    from .actions import claim_add
    from .model import find_claim, load_narrative, save_narrative, guard_write
    from .pages import check_budget
    home = lab.home(a.home)
    if a.action == "add":
        d = home.narr_dir(a.target)
        n = load_narrative(d)
        guard_write(home, n["id"], force=a.force)
        cid = claim_add(home, d, n, a.text, a.role, a.scope or "", a.general, None, a.still_needed or "", a.figure or "")
        say(f"{n['id']}.{cid} added ({a.role})")
        return 0
    d, n, c = find_claim(home, a.target)
    guard_write(home, n["id"], force=a.force)
    if a.action == "set":
        budgets = {"statement": "claim", "scope": "scope", "still_needed": "still_needed", "figure": None}
        if a.field in budgets:
            if a.field == "statement" and n["state"] != "seed":
                die("an active claim's wording changes by narrowing (cut it and add the narrower one)")
            c[a.field] = check_budget(home, a.field, a.value, budgets[a.field]) if budgets[a.field] else clean(a.value)
        elif a.field == "role":
            if a.value not in ("core", "supporting"):
                die("role is core or supporting")
            c["role"] = a.value
        elif a.field == "general":
            c["general"] = a.value.lower() in ("1", "true", "yes")
        elif a.field.startswith("bar."):
            key = a.field.split(".", 1)[1]
            c.setdefault("strength_bar", {})[key] = json.loads(a.value) if a.value[:1] in "0123456789tf" else a.value
        else:
            die("fields: statement, scope, still_needed, figure, role, general, bar.<min_seeds|min_families|...>")
    elif a.action == "cut":
        c["cut"], c["cut_reason"] = True, clean(a.why or "")
        home.event("Claim", f"{n['id']}.{c['id']}", f"{n['id']}.{c['id']} cut: {a.why or ''}", report=True)
    elif a.action == "override":
        from .policy import require_researcher
        require_researcher("overriding a claim's computed status")
        c["override"] = {"status": a.value, "why": clean(a.why or ""), "time": iso()} if a.value != "none" else None
        home.event("Claim", f"{n['id']}.{c['id']}", f"{n['id']}.{c['id']} status overridden to {a.value}: {a.why or ''}", report=True)
    save_narrative(home, d, n)
    say(f"{n['id']}.{c['id']} updated")
    return 0


# ---------------------------------------------------------------- hunches and ideas

def c_hunch(a, lab):
    from .actions import file_hunch, hunch_set_state, create_experiment
    from .model import hunches
    from .policy import gate
    home = lab.home(a.home)
    if a.action == "list":
        rows = [h for h in hunches(home) if a.all or h.get("state") == "inbox"]
        rows.sort(key=lambda h: -((h.get("score") or {}).get("value") or 0))
        for h in rows[: a.limit]:
            sc = (h.get("score") or {}).get("value", 0)
            say(f"{h['id']}  {sc:5.2f}  {h['source']:<14} {h.get('narrative') or '-':<4} {h['state']:<8} {h['text'][:80]}")
        return 0
    if a.action == "add":
        cost = {"gpu_hours": float(a.gpu_hours)} if a.gpu_hours else None
        rec = file_hunch(home, a.text, a.source, a.parent or [], (a.narrative or "").upper(), a.claim or [], a.template or "", cost)
        say(f"{rec['id']} filed ({rec['source']}), score {rec['score']['value']:.2f}")
        return 0
    hid = a.id.upper()
    h = next((x for x in hunches(home) if x["id"] == hid), None) or die(f"no hunch {hid}")
    if a.action == "adopt":
        if h["state"] != "inbox" and h["state"] != "parked":
            die(f"{hid} is {h['state']}")
        if a.seed:
            ok, info = gate(home, "narrative.seed", f"Seed a narrative from {hid}?", h["text"][:200],
                            ["hunch", "adopt", hid, "--seed", a.seed, "--title", a.title or ""])
            if not ok:
                say(f"asked the researcher: {info['id']}")
                return 0
            from .actions import narrative_create
            nid, d, n = narrative_create(home, a.seed, a.title or a.seed.replace("-", " "), "", "", "", "", "")
            hunch_set_state(home, hid, "adopted", f"seeded {nid}", {"adopted_into": nid})
            say(f"{hid} seeded {nid}; write its thesis, claims and kill")
            return 0
        narrative = (a.narrative or h.get("narrative") or "").upper()
        if not narrative and not a.pool:
            die("adopt into a narrative (--narrative N02), the pool (--pool), or seed one (--seed slug)")
        if not a.title:
            die("give the experiment a title: a question of 15 words at most (--title)")
        apply = ["hunch", "adopt", hid, "--slug", a.slug or slugify(h["text"], 32), "--title", a.title or ""] + \
                (["--narrative", narrative] if narrative else ["--pool"]) + (["--template", a.template] if a.template else [])
        ok, info = gate(home, "hunch.adopt", f"Adopt {hid} as an experiment?", h["text"][:200], apply,
                        target=narrative or hid)
        if not ok:
            say(f"asked the researcher: {info['id']} ({info['level']})")
            return 0
        eid, d, card = create_experiment(home, a.slug or slugify(h["text"], 32), a.title, a.template or h.get("template") or "ab",
                                         narrative=narrative if not a.pool else "", pool=a.pool, hunch=h["text"], hunch_id=hid,
                                         serves=[] if a.pool else (h.get("claims") or []))
        hunch_set_state(home, hid, "adopted", f"became {eid}", {"adopted_into": eid})
        say(f"{hid} adopted as {eid}: {d}")
    elif a.action in ("park", "reject", "merge", "expire"):
        if a.action == "reject" and h.get("source") == "researcher" and not __import__("labkit.model", fromlist=["caller"]).caller().is_researcher:
            die("retiring a researcher's hunch is the researcher's call (L0): write a decision")
        state = {"park": "parked", "reject": "rejected", "merge": "merged", "expire": "expired"}[a.action]
        extra = {"merged_into": a.into.upper()} if a.action == "merge" and a.into else None
        hunch_set_state(home, hid, state, a.why or "", extra)
        say(f"{hid} {state}")
    elif a.action == "unpark":
        hunch_set_state(home, hid, "inbox", a.why or "back to the inbox")
        say(f"{hid} back in the inbox")
    return 0


def c_ideate(a, lab):
    from .ideas import ideate
    home = lab.home(a.home)
    filed, skipped = ideate(home, dry_run=a.dry_run)
    for h in filed:
        say(f"{'would file' if a.dry_run else 'filed'} {h.get('id', '')} ({h['source']}): {h['text'][:100]}")
    if skipped:
        say(f"skipped {len(skipped)} (duplicates, caps or already proposed)")
    if not filed:
        say("no new hunches")
    return 0


def c_links(a, lab):
    from . import links
    from .model import connections
    home = lab.home(a.home)
    if a.action == "discover":
        rec, rest = links.discover(home, dry_run=a.dry_run)
        for x in rec:
            if x.get("extended"):
                say(f"{'would extend' if a.dry_run else 'extended'} {x['id']}: {', '.join(x['extended'])} point the same way")
                continue
            ends = [x["a"], x["b"]] + list(x.get("also") or [])
            say(f"{'would propose' if a.dry_run else 'proposed ' + x['id'] + ':'} {x['a']} {x['type']} {x['b']}" +
                (f" (also {', '.join(ends[2:])})" if len(ends) > 2 else "") +
                f" (score {x['score']}; shared {', '.join(x['shared'][:3])})")
        if rest:
            say(f"{len(rest)} more candidates wait for room (links.max_open {links.settings(home)['max_open']} proposed at a time)")
        if not rec:
            say("no new candidate links")
        return 0
    rows = [x for x in connections(home) if a.all or x.get("state") == "proposed"]
    for x in rows:
        ends = [x.get("a"), x.get("b")] + list(x.get("also") or [])
        say(f"{x['id']}  {x.get('state', 'open'):<9} {x.get('type', ''):<15} {' · '.join(e for e in ends if e)}" +
            (f"  score {x['score']}" if x.get("score") is not None else ""))
        say(f"      {x.get('verdict_why') or x.get('why') or ''}")
        if x.get("state") == "proposed" and x.get("test"):
            say(f"      test: {x['test']}")
    if not rows:
        say("no proposed links" if not a.all else "no connections")
    return 0


def c_connect(a, lab):
    from .model import CONN_TYPES, caller, stream_create, connections
    home = lab.home(a.home)
    if a.confirm is not None or a.reject is not None:
        from . import links
        if not re.match(r"^X\d+$", a.a or "", re.I):
            die("connect X07 --confirm \"why it holds\" | --reject \"why not\"")
        c = caller()
        if not (c.is_researcher or c.role in ("critic", "scout", "director")):
            die("the critic, the scout or the director judges a proposed link, not the {}".format(c.role))
        why = (a.confirm if a.confirm is not None else a.reject).strip()
        if not why:
            die("say why, in a few words: it tunes what gets proposed")
        if a.confirm is not None:
            x, hunch = links.confirm(home, a.a, why, test=a.test or "", type_=a.type or "")
            say(f"{x['id']} confirmed: {x['a']} {x['type']} {x['b']}" +
                (f"; filed {hunch['id']}: {hunch['text'][:90]}" if hunch else "; its hunch is already in the inbox or the link implies no test"))
        else:
            x = links.reject(home, a.a, why)
            say(f"{x['id']} rejected")
        return 0
    if re.match(r"^X\d+$", a.a or "", re.I) and a.add:
        # add endpoints to a connection: a third result pointing the same way
        from .model import stream_update
        x = next((c for c in connections(home) if c["id"] == a.a.upper()), None)
        if not x:
            die(f"no connection {a.a}")
        also = list(x.get("also") or []) + [e for e in a.add if e not in (x.get("also") or [])]
        stream_update(home.connections_path, x["id"], {"also": also})
        home.event("Connection", x["id"], f"{x['id']}: now {2 + len(also)} results ({', '.join(a.add)} added)")
        say(f"{x['id']} now links {2 + len(also)} results")
        return 0
    if a.type not in CONN_TYPES:
        die(f"type must be one of {', '.join(CONN_TYPES)}")
    if not a.b:
        die("connect A B --type ... --why ...   (or connect X05 --add E033:fact)")
    rec = stream_create(home.connections_path, "X", 2, {"a": a.a, "b": a.b, "also": list(a.also or []), "type": a.type,
                                                         "why": clean(a.why or ""), "test": clean(a.test or ""),
                                                         "state": "open"})
    ends = [a.a, a.b] + list(a.also or [])
    home.event("Connection", rec["id"], f"{rec['id']}: {', '.join(ends)} {a.type}" + (f" ({a.why})" if a.why else ""))
    say(f"{rec['id']} recorded")
    return 0


# ---------------------------------------------------------------- experiments

def c_new(a, lab):
    from .actions import create_experiment
    home = lab.home(a.home)
    eid, d, card = create_experiment(home, a.slug, a.title, a.template, (a.narrative or "").upper(), a.pool, a.hunch or "",
                                     (a.hunch_id or "").upper(), [x.strip() for x in (a.serves or "").split(",") if x.strip()])
    say(f"{eid} created from the {card['template']} template: {d}")
    say(f"  next: lab.py page {eid}   (the questions to answer), then hyp add, design fields, review, register")
    return 0


def c_set(a, lab):
    from .experiments import set_field
    set_field(lab.home(a.home), a.exp, a.field, " ".join(a.value), a.force)
    say(f"{a.exp.upper()} {a.field} set")
    return 0


def c_plain(a, lab):
    from .experiments import plain
    card = plain(lab.home(a.home), a.exp, a.kind, " ".join(a.text or []), a.remove, a.force)
    say(f"{card['id']} {a.kind}s: {len((card.get('plain') or {}).get({'finding': 'findings', 'limit': 'limits', 'running': 'running'}[a.kind], []))}")
    return 0


def c_hyp(a, lab):
    from .experiments import hyp_add, hyp_set
    home = lab.home(a.home)
    if a.action == "add":
        card, hid = hyp_add(home, a.exp, a.statement, a.claim or "", a.prior, a.sense or "supports", a.effect, a.amend or "", a.id,
                            a.force)
        say(f"{card['id']}.{hid} added")
    else:
        card, h = hyp_set(home, a.exp, a.id, a.status, a.result, a.qualifier, a.seeds, a.families, a.evidence, a.claim, a.force,
                          a.sense)
        say(f"{card['id']}.{h['id']} {h['status']}" + (" (post hoc)" if h.get("post_hoc") else ""))
    return 0


def c_register(a, lab):
    from .experiments import register
    card, info = register(lab.home(a.home), a.exp, a.force)
    if isinstance(info, dict):
        say(f"asked the researcher: {info['id']} ({info['level']}, default {info.get('default') or 'none'})")
    else:
        say(f"{card['id']} registered at {card['registered']}")
    return 0


def c_amend(a, lab):
    from .experiments import amend
    card, storm = amend(lab.home(a.home), a.exp, " ".join(a.text), a.force)
    say(f"{card['id']} amendment {card['amendments']} recorded" + ("; that is over the limit: split the experiment" if storm else ""))
    return 0


def c_log(a, lab):
    from .model import LOG_KINDS, exp_log, guard_write
    from .util import parse_time
    home = lab.home(a.home)
    d = home.exp_dir(a.exp)
    kind = next((k for k in LOG_KINDS if k.lower() == a.kind.lower()), a.kind)
    if kind in ("Registered", "Amendment", "Done", "Dropped"):
        die(f"{kind} rows are written by their commands (register, amend, state, drop)")
    guard_write(home, d.name.split("-")[0], force=a.force)
    at = parse_time(a.at) if a.at else None
    if a.at and not at:
        die("--at must be an ISO time, e.g. 2026-12-07T14:36Z")
    exp_log(home, d, kind, " ".join(a.text), report=kind in ("Result", "Failure", "Pivot", "Decision"), at=at)
    say(f"{d.name.split('-')[0]} {kind} logged")
    return 0


def c_fact(a, lab):
    from .experiments import fact
    v, prev = fact(lab.home(a.home), a.exp, a.name, a.value, a.ci, a.seeds, a.n, a.unit or "", a.source or "", a.bounds,
                   a.values, a.note or "", a.force)
    say(f"{a.exp.upper()}:{a.name} = {v['value']}" + (f" (was {prev['value']})" if prev and prev.get("value") != v["value"] else ""))
    return 0


def c_step(a, lab):
    from .experiments import start_step, step
    home = lab.home(a.home)
    if a.start:
        card, info = start_step(home, a.exp, a.n, a.force)
        say(f"asked the researcher: {info['id']}" if isinstance(info, dict) else f"{card['id']} step {a.n} started")
        return 0
    if not a.outcome:
        die("give the step's outcome (pass, fail, flat, skipped) or --start")
    card, s = step(home, a.exp, a.n, a.outcome, " ".join(a.note or []), a.force)
    say(f"{card['id']} step {a.n}: {s['outcome']}")
    return 0


def c_validity(a, lab):
    from .experiments import validity
    validity(lab.home(a.home), a.exp, a.name, a.result, " ".join(a.note or []), a.force)
    say(f"{a.exp.upper()} validity {a.name}: {a.result}")
    return 0


def c_verdict(a, lab):
    from .experiments import verdict
    card = verdict(lab.home(a.home), a.exp, a.verdict.upper(), " ".join(a.latest or []), a.force)
    say(f"{card['id']} verdict {card['verdict']}; finish with `lab.py state {card['id']} done`")
    return 0


def c_state(a, lab):
    from .experiments import set_state
    card = set_state(lab.home(a.home), a.exp, a.state, a.why or "", a.force)
    say(f"{card['id']} → {card['state']}")
    return 0


def c_revive(a, lab):
    from .actions import revive
    ids = revive(lab.home(a.home), a.id, " ".join(a.why))
    say(f"{ids[0]} is back" + (f", with {', '.join(ids[1:])}" if ids[1:] else ""))
    return 0


def c_drop(a, lab):
    from .experiments import drop
    card, info, hunch = drop(lab.home(a.home), a.exp, a.why, a.next or "", a.nothing_left or "", a.verdict or "", a.signal or "",
                             a.force)
    if isinstance(info, dict):
        say(f"asked the researcher: {info['id']} ({info['level']})")
    else:
        say(f"{card['id']} dropped" + (f"; next sharper test filed as {hunch['id']}" if hunch else ""))
    return 0


def c_graduate(a, lab):
    from .experiments import graduate
    card, info = graduate(lab.home(a.home), a.exp, a.narrative, a.serves or "", a.force)
    say(f"asked the researcher: {info['id']}" if isinstance(info, dict) else f"{card['id']} graduated into {card['narrative']}")
    return 0


def c_contrib(a, lab):
    from .experiments import contributor
    contributor(lab.home(a.home), a.exp, a.name, a.kind, a.what or "", a.cite or "", a.force)
    say(f"{a.exp.upper()} contributor {a.name} ({a.kind}) added")
    return 0


def c_spend(a, lab):
    from . import spend as sp_
    if not a.exp:
        if a.gpu_hours or a.usd or a.tokens:
            die("spend E031 --gpu-hours 3: which experiment?")
        home_id = None if a.lab_wide else (a.home or os.environ.get("LAB_HOME") or lab.config.get("default_home")
                                           or (lab.home_ids()[0] if len(lab.home_ids()) == 1 else None))
        if home_id:
            lab.home(home_id)
        from .ops import list_agents
        list_agents(lab, refresh=True)  # ended sessions settle; live ones count what they've used so far
        s = sp_.summarize(lab, home_id, days=a.days)
        if a.json:
            dump(s)
            return 0
        caps = sp_.lab_caps(lab)
        if home_id:
            caps.update({"home " + k: v for k, v in sp_.home_caps(lab.home(home_id)).items()})
        say(f"spend, {'home ' + home_id if home_id else 'the whole lab'}:")
        for line in sp_.report_lines(s, caps):
            say("  " + line)
        if home_id:
            for why in sp_.agent_cap_reasons(lab, lab.home(home_id)):
                say(f"  over a cap: {why}")
        by = a.by or "day"
        say(f"by {by}:")
        rows = ([(d["day"], d) for d in s["days"] if d["tokens"] or d["gpu_hours"] or d["usd"]] if by == "day" else
                [(r["agent"], r) for r in s["by_agent"]] if by == "agent" else
                list(s[{"narrative": "by_narrative", "exp": "by_exp", "role": "by_role"}[by]].items()))
        if not rows:
            say("  nothing yet")
        for k, r in rows:
            say(f"  {k:<22} {sp_.fmt_tokens(r['tokens']):>7} tokens  ${r['usd']:>7.2f}  {r['agent_hours']:>6.1f} agent-h  "
                f"{r['gpu_hours']:>7.1f} GPU-h  {r['sessions']} sessions, {r['jobs']} jobs")
        return 0
    from .experiments import open_exp, save
    home = lab.home(a.home)
    d, card = open_exp(home, a.exp, a.force)
    sp = card.setdefault("spent", {"gpu_hours": 0.0, "usd": 0.0})
    try:
        g, u, t = float(a.gpu_hours or 0), float(a.usd or 0), int(float(a.tokens or 0))
    except ValueError:
        die("--gpu-hours, --usd and --tokens are numbers")
    if g < 0 or u < 0 or t < 0:
        die("spend is recorded as it happens: a correction is a note in the log, not a negative number")
    sp["gpu_hours"] = round(float(sp.get("gpu_hours") or 0) + g, 3)
    sp["usd"] = round(float(sp.get("usd") or 0) + u, 2)
    if t:
        sp["tokens"] = int(sp.get("tokens") or 0) + t
    save(home, d, card)
    sp_.record_manual(lab, home, card["id"], g, u, t)
    say(f"{card['id']} spent by hand: {sp['gpu_hours']} GPU-h, ${sp['usd']}" + (f", {sp_.fmt_tokens(sp['tokens'])} tokens" if t else ""))
    return 0


def c_lease(a, lab):
    from .model import caller, lease_get, lease_release, lease_take
    home = lab.home(a.home)
    t = a.target.upper()
    if a.release:
        say(f"{t} released" if lease_release(home, t) else f"you hold no lease on {t}")
    elif a.show or caller().role == "director":  # a director's lease would only keep the runner out
        dump(lease_get(home, t))
    else:
        l = lease_take(home, t, force=a.force, ttl=a.ttl)
        say(f"{t} leased to {l['agent']} until {a.ttl} minutes after {l['renewed']}")
    return 0


# ---------------------------------------------------------------- knowledge, reviews, literature

def c_know(a, lab):
    from .actions import know_add
    from .model import load_knowledge, save_knowledge
    from .util import file_lock
    home = lab.home(a.home)
    if a.action == "add":
        e = know_add(home, a.kind, a.claim, a.evidence or "", a.strength or "", a.exps or [], a.claims or [])
        say(f"{e['id']} added ({e['kind']})")
    elif a.action == "list":
        for e in load_knowledge(home):
            if a.kind and e["kind"] != a.kind:
                continue
            say(f"{e['id']}  {e['kind']:<7} {e['claim'][:90]}  ({', '.join(e.get('exps') or [])})")
    elif a.action == "set":
        with file_lock(home.knowledge_path):
            entries = load_knowledge(home)
            e = next((x for x in entries if x["id"] == a.id.upper()), None) or die(f"no {a.id}")
            if a.field not in ("claim", "evidence", "strength", "kind"):
                die("fields: claim, evidence, strength, kind")
            e[a.field] = clean(a.value)
            e["updated"] = iso()
            save_knowledge(home, entries)
        say(f"{a.id.upper()} {a.field} set")
    return 0


def c_review(a, lab):
    from .model import all_reviews, blocking_rounds, load_review, review_path, review_waiting_on
    from .util import append_jsonl
    from .model import caller
    home = lab.home(a.home)
    if a.action == "open":
        if a.kind == "job":
            die("a job opens its own check when it is submitted: `compute submit`")
        if a.kind not in ("design", "thesis", "paper", "result"):
            die("a review's kind is design, thesis, paper or result")
        home.reviews_dir.mkdir(parents=True, exist_ok=True)
        n = max([int(p.stem[1:]) for p in home.reviews_dir.glob("V*.jsonl")], default=0) + 1
        vid = f"V{n:03d}"
        append_jsonl(review_path(home, vid), {"id": vid, "target": a.target.upper(), "kind": a.kind, "time": iso(),
                                              "by": caller().agent})
        home.event("Review", a.target.upper(), f"{vid}: {a.kind} review of {a.target.upper()} opened")
        say(f"{vid} opened")
    elif a.action == "list":
        for r in all_reviews(home):
            if r["state"] == "open" or a.all:
                turn = review_waiting_on(r)
                say(f"{r['id']}  {r['kind']:<7} {r['target']:<6} {r['state']:<7} {r.get('verdict', '')} points {len(r['points'])}, "
                    f"round {r['points'][-1]['round'] if r['points'] else 1}" + (f", the {turn}'s turn" if turn else ""))
    elif a.action == "show":
        r = load_review(home, a.target.upper())
        if r["kind"] == "job":
            from .jobs import find
            j = find(lab, r["job"])
            r["job"] = {k: j.get(k) for k in ("id", "exp", "step", "cluster", "gpus", "hours", "memory_gb", "inputs", "input_files", "input_gb", "from", "warnings", "by", "state")}
            d = lab.state / "jobs" / j["id"]
            r["read_these"] = [str(p) for p in sorted((d / "in").rglob("*")) if p.is_file()] + ([str(d / "inputs.tsv")] if j.get("input_files") else [])
        dump(r)
    elif a.action == "point":
        r = load_review(home, a.target.upper())
        if r["state"] == "closed":
            die(f"{r['id']} is closed")
        lim = blocking_rounds(home)
        if a.blocking and lim and r["round"] > lim and not caller().is_researcher:
            die(f"{r['id']} has had its {lim} rounds of blocking points. Close it now: `review close {r['id']} pass \"...\"` if the "
                f"answers hold up, adding what is left as notes (points without --blocking) for the runner to fold in, or "
                f"`review close {r['id']} fail \"...\"` if the design can't answer its question")
        pid = f"P{len(r['points']) + 1}"
        append_jsonl(review_path(home, r["id"]), {"point": {"id": pid, "text": clean(" ".join(a.text)), "by": caller().agent,
                                                            "blocking": a.blocking, "host": caller().host}, "time": iso()})
        say(f"{r['id']}.{pid} added")
    elif a.action == "answer":
        r = load_review(home, a.target.upper())
        append_jsonl(review_path(home, r["id"]), {"answer": {"point": a.point.upper(), "text": clean(" ".join(a.text)),
                                                             "by": caller().agent}, "time": iso()})
        say(f"{r['id']}.{a.point.upper()} answered")
    elif a.action == "close":
        r = load_review(home, a.target.upper())
        if a.verdict not in ("pass", "fail"):
            die("close with pass or fail")
        unanswered = [p["id"] for p in r["points"] if p.get("blocking") and p["id"] not in r["answers"]]
        if a.verdict == "pass" and unanswered:
            die(f"blocking points without answers: {', '.join(unanswered)}")
        if r["state"] == "closed":
            die(f"{r['id']} is closed")
        job = None
        if r["kind"] == "job":
            from .jobs import checked
            job = checked(lab, home, r, a.verdict, " ".join(a.text or []))
        from .hosts import work_host
        close = {"verdict": a.verdict, "by": caller().agent, "why": clean(" ".join(a.text or []))}
        if caller().host and r["kind"] in ("result", "design", "thesis", "paper"):
            close.update(host=caller().host, work_host=work_host(lab, home, r["target"]))  # was it a second model's check?
        append_jsonl(review_path(home, r["id"]), {"close": close, "time": iso()})
        home.event("Review", r["target"], f"{r['id']} closed: {a.verdict}", report=a.verdict == "fail")
        say(f"{r['id']} closed: {a.verdict}" + ("" if not job else f"; {job['id']} starts by itself when there is room" if a.verdict == "pass" else f"; {job['exp']}'s runner fixes it and submits again"))
    return 0


def c_lit(a, lab):
    lit = lab.literature_dir
    lit.mkdir(exist_ok=True)
    if a.action == "add":
        if not a.title:
            die("lit add needs --title")
        homes = a.homes or [lab.home(a.home).id]  # its narratives are this home's: every home has an N01
        for h in homes:
            lab.home(h)
        n = max([int(p.stem[1:]) for p in lit.glob("L*.json")], default=0) + 1
        e = {"id": f"L{n:03d}", "title": clean(a.title), "url": a.url or "", "year": a.year or "", "relation": clean(a.relation or ""),
             "homes": homes, "narratives": [x.upper() for x in a.narratives or []], "time": iso()}
        write_json(lit / f"{e['id']}.json", e)
        say(f"{e['id']} filed")
    elif a.action == "set":
        p = lit / f"{(a.id or '').upper()}.json"
        e = read_json(p, None) if a.id and p.exists() else die(f"no literature entry {a.id}")
        if not (a.homes or a.narratives):
            die("lit set L007 --homes phase [--narratives N01 N03]")
        for h in a.homes or []:
            lab.home(h)
        if a.homes:
            e["homes"] = a.homes
        if a.narratives:
            e["narratives"] = [x.upper() for x in a.narratives]
        e["updated"] = iso()
        write_json(p, e)
        say(f"{e['id']}: homes {', '.join(e['homes']) or '-'}; narratives {', '.join(e['narratives']) or '-'}")
    else:
        for p in sorted(lit.glob("L*.json")):
            e = read_json(p, {})
            say(f"{e['id']}  {e.get('year', ''):<5} {','.join(e.get('homes') or []) or '?':<12} {e['title'][:70]}")
    return 0


# ---------------------------------------------------------------- supervision

def c_decide(a, lab):
    from .decider import is_decider
    from .policy import answer_decision
    home = lab.home(a.home)
    d, opt, results = answer_decision(home, a.id, a.option, " ".join(a.why or []), how="decided" if is_decider() else "answered")
    say(f"{d['id']}: {opt['key']} ({opt['label']})" + (" applied" if opt.get("apply") else ""))
    return 0


def c_decisions(a, lab):
    from .model import decisions
    home = lab.home(a.home)
    if a.keep is not None:
        from .decider import keep
        if not a.id:
            die("which decision? `lab.py decisions D003 --keep`")
        d = keep(home, a.id, " ".join(a.keep))
        say(f"{d['id']} waits for the researcher: {d['kept']['why']}")
        return 0
    if a.blocks is not None or a.withdraw is not None:
        from .policy import amend_decision
        if not a.id:
            die("which decision? `lab.py decisions D003 --blocks E008 E011`")
        d = amend_decision(home, a.id, blocks=a.blocks, withdraw=a.withdraw)
        say(f"{d['id']} withdrawn" if d["state"] == "withdrawn" else f"{d['id']} holds {', '.join(d['blocks']) or 'nothing'} until it is answered")
        return 0
    for d in decisions(home):
        if a.id and d["id"] != a.id.upper():
            continue
        if d["state"] != "open" and not (a.all or a.id):
            continue
        say(f"{d['id']}  {d['state']:<9} {d['level']}  due {_due(d):<17} {d['title']}")
        if d["state"] == "open" or a.verbose:
            say(f"      why: {d['why']}")
            for o in d["options"]:
                rec = " (recommended)" if o["key"] == d.get("recommend") else ""
                dflt = " (default)" if o["key"] == d.get("default") else ""
                say(f"      {o['key']}. {o['label']}{rec}{dflt}")
                if o.get("apply"):
                    say(f"         runs: lab.py {' '.join(shlex.quote(x) for x in o['apply'])}")
            if d.get("asked_by"):
                say(f"      asked by {d['asked_by']}")
            if d["state"] == "open" and d.get("kept"):
                say(f"      kept for the researcher: {d['kept'].get('why', '')}")
        if (a.id or a.verbose) and (d.get("answer") or {}).get("key"):
            say(f"      {d['state']} {d['answer']['key']} by {d['answer'].get('by', '')}: {d['answer'].get('why', '')}")
            if d.get("error"):
                say(f"      failed to apply {d.get('failed_option', '')}: {d['error']}")
    return 0


def c_ask(a, lab):
    from .policy import create_decision
    home = lab.home(a.home)
    opts = []
    for i, o in enumerate(a.option or []):
        label, _, apply = o.partition("::")
        opts.append({"key": "ABCDEFGHIJ"[i % 10], "label": label.strip(), "apply": shlex.split(apply) if apply.strip() else []})
    d = create_decision(home, a.title, a.why, opts, recommend=a.recommend, default=a.default, due=a.due,
                        action=a.action_name or "", blocks=[x.upper() for x in a.blocks or []], level=a.level)
    say(f"{d['id']} asked" + (" (over today's attention cap)" if d.get("over_cap") else ""))
    named = sorted(set(re.findall(r"\bE\d{3}\b", f"{a.title} {a.why}")) - set(d["blocks"]))
    if named:
        say(f"  it names {', '.join(named)} but doesn't hold them. If one must wait for the answer, ask with --blocks "
            f"{' '.join(named)}: its runner isn't started until then")
    return 0


def c_tick(a, lab):
    from .compiler import compile_home
    from .policy import tick_decisions
    homes = lab.homes() if a.all else [lab.home(a.home)]
    for h in homes:
        applied = tick_decisions(h)
        s = compile_home(h)
        sc = s["signal_counts"]
        say(f"{h.id}: {len(applied)} defaults applied{(' (' + ', '.join(applied) + ')') if applied else ''}; "
            f"signals {sc.get('bad', 0)} bad, {sc.get('warn', 0)} warn, {sc.get('info', 0)} info")
    if a.all:
        from .compiler import compile_lab
        compile_lab(lab)
    return 0


def c_directive(a, lab):
    from .policy import add_directive, revoke_directive
    from .model import directives
    home = lab.home(a.home)
    if a.action == "add":
        cons = {}
        for c in a.constraint or []:
            k, _, v = c.partition("=")
            cons[k.strip()] = v.strip()
        r = add_directive(home, " ".join(a.text), a.source or "", a.expires or "", cons)
        if r["id"].startswith("D"):
            say(f"asked the researcher to confirm it: {r['id']} (L0). A directive is recorded only in the researcher's words.")
        else:
            say(f"{r['id']} recorded")
    elif a.action == "revoke":
        revoke_directive(home, a.text[0], " ".join(a.text[1:]))
        say(f"{a.text[0].upper()} revoked")
    else:
        from .model import active_directives
        act = {r["id"] for r in active_directives(home)}
        for r in directives(home):
            if r["id"] in act or a.all:
                say(f"{r['id']}  {'active ' if r['id'] in act else 'ended  '} {r['text'][:90]}" + (f"  (until {r['expires'][:16]})" if r.get("expires") else ""))
    return 0


def c_policy(a, lab):
    from .settings import ACTIONS, LEVELS, LOCKED_L0, RESEARCHER_ONLY
    home = lab.home(a.home)
    if a.action == "show":
        for act, (desc, _) in ACTIONS.items():
            say(f"{home.settings['policy'][act]:<10} {act:<22} {desc}")
        return 0
    from .policy import require_researcher
    require_researcher("changing the policy")
    if a.name not in ACTIONS:
        die(f"unknown action; actions: {', '.join(ACTIONS)}")
    if a.name in RESEARCHER_ONLY:
        die(f"{a.name} is always the researcher's")
    if a.level not in LEVELS:
        die(f"level is one of {', '.join(LEVELS)}")
    if a.name in LOCKED_L0 and a.level != "L0":
        die(f"{a.name} is locked at L0")
    hj = home.json
    hj.setdefault("policy", {})[a.name] = a.level
    home.save_json(hj)
    home.event("Objective", home.id, f"policy {a.name} → {a.level}", report=True)
    say(f"{a.name} → {a.level}")
    return 0


def c_move(a, lab):
    """The director's moves, as records. Moves with their own command (drop, narrow, fork, merge) run it."""
    from .policy import MOVES, record_move, gate
    home = lab.home(a.home)
    if a.move not in MOVES:
        die(f"move is one of {', '.join(MOVES)}")
    if a.move in ("drop", "narrow", "fork", "merge"):
        die(f"run the {a.move} itself (`lab.py {'drop' if a.move == 'drop' else 'narr ' + a.move} ...` with --signal), "
            "so its rules apply")
    if a.move in ("repair", "sharpen", "park", "pivot"):
        action = {"repair": "experiment.repair", "sharpen": "experiment.repair", "park": "experiment.repair",
                  "pivot": "hunch.adopt"}[a.move]
        ok, info = gate(home, action, f"{a.move.capitalize()} {a.target.upper()}?", " ".join(a.why),
                        ["move", a.move, a.target] + (["--signal", a.signal] if a.signal else []) + ["--"] + a.why,
                        target=a.target.upper())
        if not ok:
            say(f"asked the researcher: {info['id']} ({info['level']})")
            return 0
        lvl = info
    else:
        lvl = "L3"
    if a.move == "park" and a.target.upper().startswith("E"):
        from .experiments import set_state
        set_state(home, a.target, "paused", " ".join(a.why))
    record_move(home, a.move, a.target.upper(), " ".join(a.why), signal=(a.signal or "").upper(), level_=lvl)
    home.event("Move", a.target.upper(), f"{a.move}: {' '.join(a.why)}", report=a.move in ("pivot", "park"))
    say(f"{a.move} {a.target.upper()} recorded")
    return 0


def c_judge(a, lab):
    """Judge whether a line is worth pursuing, or list the judgements."""
    from . import decider as dc
    home = lab.home(a.home)
    if not a.target:
        for t, j in dc.latest(home).items():
            say(f"{t}  {j['time'][:16]}  progress {j['progress']['mark']}, soundness {j['soundness']['mark']}, relevance {j['relevance']['mark']}"
                f" → {j['move']}" + (f"  ({j['strikes']} weak in a row)" if j.get("strikes") else "") + ("  overruled" if j.get("overruled") else ""))
            say(f"      {j['why']}" + (f"  Next look: {j['next']}" if j.get("next") else ""))
        return 0
    if a.overrule:
        j = dc.overrule_judgement(home, a.target, a.overrule)
        say(f"{j['target']}: {j['id']} overruled; the director has your reason")
        return 0
    j = dc.judge(home, a.target, a.progress, a.soundness, a.relevance, a.move, a.why, a.next or "")
    say(f"{j['id']} {j['target']}: {j['progress']['mark']}, {j['soundness']['mark']}, {j['relevance']['mark']} → {j['move']}" +
        (f" (weak judgement {j['strikes']} in a row)" if j["strikes"] else ""))
    todo = dc.how_to(home, j)
    if todo:
        say(f"  now make the move: {todo}")
    return 0


def c_decider(a, lab):
    from . import decider as dc
    home = lab.home(a.home)
    if a.action == "away":
        dc.set_away(home)
        say("the decider answers for you from now until you next do something here")
    elif a.action == "ok":
        dc.acknowledge(home)
        say("cleared: what the decider did so far stands")
    elif a.action == "order":
        ids = dc.set_order(home, a.ids, a.why or "")
        say(f"run order: {', '.join(ids)}")
    elif a.action in ("on", "off"):
        from .policy import require_researcher
        require_researcher("turning the decider on or off")
        hj = home.json
        hj.setdefault("decider", {})["on"] = a.action == "on"
        home.save_json(hj)
        home.event("Objective", home.id, f"the decider is {a.action}", report=True)
        say(f"{home.id}: the decider is {a.action}")
    else:
        from .compiler import compile_home
        s = compile_home(home)
        d, p = dc.due(home, s), dc.presence(home)
        if not dc.settings(home)["on"]:
            say(f"the decider is off in {home.id} (`lab.py decider on`)")
            return 0
        say("the researcher " + ("said they are away" if p["marked"] else f"last acted {p['last'][:16] or 'never'}") +
            (": the decider answers for them" if p["away"] else f": the decider answers once they are quiet {p['after_minutes']:g} minutes"))
        by = {x["id"]: x for x in s["decisions"]}
        if d["mail"]:
            say(f"  read   {len(d['mail'])} messages: lab.py mail decider-{home.id} --read, then --done <n> \"reply\" for each")
        for i in d["decisions"]:
            say(f"  answer {i}  {by[i]['title']}")
        for i in d["later"]:
            say(f"  later  {i}  from {by[i]['decider_at'][11:16]} UTC  {by[i]['title']}")
        for x in s["decisions"]:
            if x["researcher_only"]:
                say(f"  theirs {x['id']}  {x['title']}  ({x['researcher_only']})")
        last = dc.latest(home)
        for x in d["judge"]:
            j = last.get(x["id"])
            say(f"  judge  {x['id']}  {x['why']}" + (f"; last time {j['move']}: \"{j['next'] or j['why']}\"" if j else "") +
                (f"  [{j['strikes']} weak in a row]" if j and j.get("strikes") else ""))
        for x in d["follow"]:
            say(f"  move   {x['id']}  judged {x['move']} ({x['judgement']}), not made yet: {dc.how_to(home, last[x['id']])}")
        waiting = [f"{e['id']} step {e['run_ask']['step']}" for e in s["experiments"] if e.get("run_ask")]
        if waiting:
            o = dc.order(home)
            say(f"  waiting for the researcher to run: {', '.join(waiting)}" + (f"  (order: {', '.join(o['order'])})" if o["order"] else "  (no order set)"))
        if not dc.has_work(d):
            say("  nothing due")
    return 0


def c_signal(a, lab):
    from .util import append_jsonl
    from .model import caller
    home = lab.home(a.home)
    if a.action == "list":
        from .compiler import compile_home
        s = compile_home(home)
        for g in s["signals"]:
            if g["state"] == "open" or a.all:
                say(f"{g['id']}  {g['severity']:<4} {g['state']:<9} {g['detector']:<20} {g['target']:<8} {g['title']}  ▸ {g['suggested_move']}")
    elif a.action in ("dismiss", "escalate"):
        if not a.why:
            die("say why (it tunes the detector's thresholds)")
        append_jsonl(home.signal_actions_path, {"id": a.id.upper(), "state": {"dismiss": "dismissed", "escalate": "escalated"}[a.action],
                                                "reason": clean(" ".join(a.why)), "time": iso(), "by": caller().agent})
        home.event("Move", a.id.upper(), f"signal {a.id.upper()} {a.action}ed: {' '.join(a.why)}")
        say(f"{a.id.upper()} {a.action}ed")
    elif a.action == "raise":
        from .pages import check_budget
        title = check_budget(home, "signal title", a.title, "signal_title")
        rec = {"detector": a.detector, "severity": a.severity, "target": a.id.upper(), "title": title, "suggested_move": a.suggest,
               "evidence": a.evidence or [], "narrative": (a.narrative or "").upper(), "claims": [], "kind": "judged",
               "confidence": float(a.confidence), "time": iso(), "by": caller().agent, "key": a.key or ""}
        append_jsonl(home.p("judged_signals.jsonl"), rec)
        home.event("Signal", a.id.upper(), f"judged {a.detector}: {title} (confidence {a.confidence})")
        say("judged signal raised; it gets its id at the next compile")
    return 0


def c_mail(a, lab):
    from .actions import mail_done, mail_send
    from .model import caller, mailbox
    home = lab.home(a.home)
    if a.done is not None:
        me = caller()
        sent = next((m["from"] for m in mailbox(home, a.agent) if m["n"] == a.done), "")
        if not me.is_researcher and me.agent not in (a.agent, sent):
            die(f"only {a.agent} or the sender marks a message done")
        m = mail_done(home, a.agent, a.done, " ".join(a.text))
        say(f"message {a.done} done" + (f"; the reply went to {m['from']}" if a.text else ""))
    elif a.read:
        for m in mailbox(home, a.agent)[-a.limit:]:
            say(f"{m['n']}. {m['time'][:16]} from {m['from']}: {m['text']}" +
                ((f" [done: {m['reply']}]" if m["reply"] else " [done]") if m["state"] == "done" else ""))
    else:
        if not " ".join(a.text).strip():
            die(f"no text. To read a mailbox: `lab.py mail {a.agent if '-' in a.agent else '<agent>'} --read`")
        mail_send(home, a.agent, " ".join(a.text), a.ref or "")
        say(f"sent to {a.agent}")
    return 0


# ---------------------------------------------------------------- paper

def c_paper(a, lab):
    from . import paper
    home = lab.home(a.home)
    nid = a.id.upper()
    if a.action == "outline":
        say(f"outline: {paper.write_outline(home, nid)}")
    elif a.action == "draft":
        from .policy import gate
        ok, info = gate(home, "paper.draft", f"Start {nid}'s paper draft?", f"{nid} is converging.", ["paper", "draft", nid],
                        target=nid)
        if not ok:
            say(f"asked the researcher: {info['id']}")
            return 0
        say(f"draft: {paper.write_draft(home, nid, force=a.force)}")
    elif a.action == "build":
        out, missing, figs, changed = paper.build(home, nid)
        say(f"built {home.narr_dir(nid) / 'paper' / 'build' / 'PAPER.md'}: {len(missing)} unresolved, {len(figs)} figures"
            + ("; numbers changed (see build/CHANGES.diff)" if changed else ""))
    elif a.action in ("check", "lint"):
        res = paper.check(home, nid)
        if not res["exists"]:
            die(f"{nid} has no draft")
        for k in ("missing_refs", "numbers", "lint"):
            for p in res[k]:
                say(f"{k}: {p}")
        at = res["attribution"]
        say(f"attribution: {int(at['external_share'] * 100)}% of core evidence external" + (f"; uncited: {', '.join(at['uncited'])}" if at["uncited"] else ""))
        say(f"review: {'passed' if res['review_passed'] else 'not passed'}; {res['open_review_points']} open points")
        bad = len(res["missing_refs"]) + len(res["numbers"]) + len(res["lint"])
        say("check passed" if not bad else f"check failed: {bad} problems")
        return 1 if bad else 0
    elif a.action == "export":
        for p in paper.export(home, nid):
            say(p)
    elif a.action == "null":
        say(f"null note: {paper.null_note(home, nid)}")
    elif a.action == "approve":
        paper.approve(home, nid, " ".join(a.why or []))
        say(f"{nid} complete: paper approved, claims written to knowledge")
    return 0


# ---------------------------------------------------------------- agents, compute, serving

def c_spawn(a, lab):
    from .ops import spawn
    rec = spawn(lab, a.role, a.target, home=a.home, prompt=" ".join(a.prompt or []), dry_run=a.dry_run, model=a.model,
                over_cap=a.over_cap, host=a.host)
    say(json.dumps(rec, indent=1) if a.dry_run else f"{rec['name']} started on {rec.get('host')} (session {rec['session_id'][:8]}, "
        f"pid {rec.get('pid')})" + (f": {rec['host_note']}" if rec.get("host_note") else ""))
    return 0


def c_agents(a, lab):
    from .ops import list_agents
    from .spend import fmt_tokens
    for r in list_agents(lab, refresh=True):
        if r["state"] in ("exited", "stopped") and not a.all:
            continue
        u = r.get("usage") or {}
        cost = f" ${u['usd']:.2f}" if u.get("usd") is not None else ""
        say(f"{r['name']:<22} {r['role']:<9} {r.get('host', 'claude'):<7} {r.get('home', ''):<10} {r.get('target', ''):<8} "
            f"{r['state']:<8} pid {r.get('pid')}  since {r.get('started', '')[:16]}  {fmt_tokens(u.get('tokens', 0))} tokens{cost}")
    return 0


def c_run(a, lab):
    from .policy import require_researcher
    from . import heartbeat
    if not a.status:
        require_researcher("the heartbeat (it starts agents and spends the lab's budget)")
    if a.status:
        from .compiler import heartbeat_status
        hs = heartbeat_status(lab)
        say(f"heartbeat {hs['state']}" + (f", every {hs['every']:g} minutes" if hs.get("every") else "") +
            (f"; last beat {hs['last_beat'][:16]}" if hs.get("last_beat") else "") +
            (f"; next {hs['next_beat'][11:16]}" if hs.get("next_beat") else ""))
        for x in hs.get("spawned", []):
            say(f"  started {x['name']}: {x['why']}")
        for x in hs.get("skipped", []):
            say(f"  held back: {x}")
        for x in hs.get("paused", []):
            say(f"  paused: {x}")
        return 0
    return heartbeat.run(lab, every=a.every, once=a.once, dry_run=a.dry_run, beats=a.beats, say=say, hours=a.hours,
                         agents=a.agents, pause_at=a.pause_at, weekly_pause_at=a.weekly_pause_at)


def c_usage(a, lab):
    """What the lab and the researcher use: the Claude plan's limits, and GPUs requested and running."""
    from . import gpus, jobs, limits
    from .util import hours_since
    from .heartbeat import settings
    from .model import caller
    if caller().is_researcher:
        if not lab.supervised:
            limits.collect(lab)
            limits.tally(lab)
        if any(not c["seen"] or hours_since(c["seen"]) > 1 / 30 for c in gpus.report(lab)["clusters"]):  # over 2 minutes ago
            jobs.poll(lab)
    r = dict(limits.report(lab, settings(lab), days=a.days), gpus=gpus.report(lab, days=min(a.days, gpus.KEEP_DAYS)))
    if a.json:
        dump(r)
        return 0
    if lab.supervised:
        say("Check account usage in your Codex client. This lab runs in a supervised session.")
        _say_gpus(r["gpus"])
        return 0
    from .hosts import installed
    cx = r.get("codex") or {}
    if "codex" in installed(lab) or cx.get("sessions_week"):
        from .spend import fmt_tokens
        say(f"Codex agents: {fmt_tokens(cx.get('tokens_day', 0))} tokens today, {fmt_tokens(cx.get('tokens_week', 0))} this week "
            f"in {cx.get('sessions_week', 0)} sessions. Codex reports no share of its plan: check it in your Codex client")
    for k, w in r["now"]["windows"].items():
        say(f"{limits.name_of(k)} limit: {w['used'] * 100:.0f}% used, resets {w['resets'][:16]}Z")
    if not r["now"]["windows"]:
        say("no agent has reported since the last reset")
    if r["now"]["extra"]:
        say("the account is on EXTRA USAGE, which can be billed")
    say("the lab keeps going past the limits (run.allow_extra_usage)" if r["allow_extra"] else
        f"no Claude agent starts from {r['pause_at']:g}% of the 5-hour limit or {r.get('weekly_pause_at', r['pause_at']):g}% of "
        f"the weekly one, and live ones stop at {r['stop_at']:g}%, until the reset (run.usage_pause_at, run.weekly_pause_at, "
        "run.usage_stop_at)")
    if r["sessions"]:
        say("\n5-hour session (UTC)      used  lab   outside  week  most used by")
        for w in r["sessions"][:20]:
            out = w["parts"].get("outside", 0)
            total = sum(w["parts"].values())
            top = sorted(((v, k.split(":")[-1]) for k, v in w["parts"].items() if k != "outside"), reverse=True)[:3]
            more = sum(w["extra"].values())
            say(f"  {w['start'][5:16].replace('T', ' ')} to {w['resets'][11:16]}  {total:>3.0f}%  {total - out:>3.0f}%  {out:>6.0f}%  {w['week']:>3.0f}%  " +
                ", ".join(f"{k} {v:.0f}%" for v, k in top) + (f"  + {more:.0f}% on extra usage" if more else ""))
        say("\nThe split is an estimate from the tokens recorded on this machine.")
    _say_gpus(r["gpus"])
    return 0


def _say_gpus(g):
    name = lambda who: "you" if who == "outside" else who.split(":")[-1]
    if not g["clusters"]:
        say("\nGPUs: no cluster to watch yet (lab config compute.clusters.<name> '{\"host\": \"<ssh host>\", \"submit\": false}')")
        return
    say("\nGPUs now       running  requested  by")
    for c in g["clusters"]:
        by = {}
        for j in c["jobs"]:
            by[j["who"]] = by.get(j["who"], 0) + j["gpus"]
        say(f"  {c['cluster']:<13} {c['running']:>6}  {c['requested']:>9}  " + (", ".join(f"{name(k)} {v}" for k, v in sorted(by.items())) or "-") +
            (f"  (no answer: {c['error']}; last seen {c['seen'][:16] or 'never'})" if c["error"] else ""))
    say(f"  {'total':<13} {g['running']:>6}  {g['requested']:>9}")
    days = [d for d in g["days"] if d["hours"] or d["peak_requested"]]
    if days:
        say("\nGPUs by day (UTC)  GPU-hours  lab    you    most running  most requested")
        for d in days[:14]:
            you = d["hours"].get("outside", 0)
            total = sum(d["hours"].values())
            say(f"  {d['day']}       {total:>9.1f}  {total - you:<5.1f}  {you:<5.1f}  {d['peak_running']:>12}  {d['peak_requested']:>14}")


def c_stop(a, lab):
    from .ops import stop_agent
    r = stop_agent(lab, a.name)
    say(f"{r['name']} stopped")
    return 0


def c_compute(a, lab):
    """Where code runs: submit a job for its check, follow it, and (the researcher) how much the lab may use."""
    from . import jobs, ops
    from .policy import require_researcher
    need = lambda what: a.exp or die(f"compute {a.action} <{what}>")
    if a.action == "submit":
        j = jobs.submit(lab, lab.home(a.home), need("E031"), a.folder or die("compute submit E031 <folder with job.sh> --hours 1"), cluster=a.cluster, gpus=a.gpus,
                        hours=a.hours, memory_gb=a.memory, step=a.step, extra=a.extra or [], inputs=a.input or [], prev=[x.upper() for x in a.prev or []], check=not a.no_check)
        say(f"{j['id']} submitted for {j['cluster']}: " + (f"the critic checks it first ({j['review']}), then it starts by itself" if j.get("review") else "it starts at the next beat"))
        for w in j["warnings"]:
            say(f"  note: {w}")
    elif a.action == "status":
        for j in jobs.poll(lab):
            if a.all or j["state"] not in ops_ended(j):
                say(f"{j['id']:<6} {j['exp']:<5} {j['cluster']:<12} {j['state']:<9} {j.get('gpus', 0)} GPU  {j.get('elapsed', '') or '-':<10} {j.get('hold_reason') or j.get('check') or j.get('why') or ''}")
    elif a.action == "release":
        if a.over_budget:
            require_researcher("starting jobs over a GPU budget")
        rel = jobs.release_held(lab, ignore_budget=a.over_budget)
        say(f"started {len(rel)} checked jobs" + (f": {', '.join(rel)}" if rel else ""))
        for j in ops._load_jobs(lab):
            if j.get("state") == "HELD" and j.get("hold_reason"):
                say(f"  {j['id']} waits: {j['hold_reason']}")
    elif a.action == "log":
        say(jobs.read_log(lab, need("J001")).rstrip() or "(the log is empty)")
    elif a.action == "show":
        j = jobs.find(lab, need("J001"))
        dump(dict(j, files=sorted(str(p.relative_to(lab.root)) for p in (jobs.job_dir(lab, j["id"]) / "in").rglob("*") if p.is_file())))
    elif a.action == "cancel":
        j = jobs.cancel(lab, need("J001"))
        say(f"{j['id']} cancelled" if j["state"] == "CANCELLED" else f"{j['id']} is being stopped")
    elif a.action == "places":
        for x in jobs.places_text(lab):
            say(x)
    elif a.action == "limit":
        cfg = lab.config.setdefault("compute", {})
        if a.exp is None:
            say(f"the lab may use up to {jobs.max_gpus(lab)} GPUs at once on clusters" if jobs.max_gpus(lab) else "the lab may use no GPUs on clusters (compute limit <n> allows some)")
            return 0
        require_researcher("how many GPUs the lab may use")
        if not re.fullmatch(r"[0-9]{1,4}", a.exp.strip()):
            die("the limit is a whole number of GPUs, 0 for none")
        old, cfg["max_gpus"] = jobs.max_gpus(lab), int(a.exp)
        lab.save_config(lab.config)
        lab.home(a.home).event("Objective", "lab", f"the lab's GPU limit: {old} → {cfg['max_gpus']}", report=True)
        to = [p for p in jobs.open_places(lab) if p != "local"]
        say(f"the lab may use up to {cfg['max_gpus']} GPUs at once (was {old})" + ("" if to or not cfg["max_gpus"] else ", but every cluster is watched only: set compute.clusters.<name>.submit to true")
            + (". Jobs already running go on" if cfg["max_gpus"] < old else ""))
    elif a.action == "local":
        if a.exp is None:
            say("jobs may run on this computer" if jobs.local_on(lab) else "no jobs run on this computer (compute local on allows them)")
            return 0
        require_researcher("running jobs on this computer")
        if a.exp not in ("on", "off"):
            die("compute local on | off")
        if a.exp == "on" and sys.platform != "darwin":
            die("local jobs need macOS for now: the box they run in is macOS's own")
        cur = lab.config.setdefault("compute", {}).setdefault("local", {})
        if a.exp == "on":
            about = jobs.describe_mac()
            for k, v in dict(jobs.LOCAL, **about).items():
                cur[k] = v if k == "about" or not cur.get(k) else cur[k]
        cur["gpus"] = 1 if a.exp == "on" else 0
        lab.save_config(lab.config)
        lab.home(a.home).event("Objective", "lab", f"jobs on this computer: {a.exp}", report=True)
        say(f"jobs on this computer: {a.exp}" + (f". {cur['about']}; a job gets up to {cur['memory_gb']:g} GB and {cur['max_hours']:g} h, one at a time" if a.exp == "on" else ". One that is running goes on"))
    return 0


def ops_ended(j):
    from .jobs import ENDED
    return ENDED + ("REJECTED", "REPLACED")


def c_data(a, lab):
    """Stored files the researcher lets this lab read: what there is, and opening a small one for an experiment."""
    from . import data
    if a.action == "get":
        if not a.refs or not a.exp:
            die("data get <file> [more files] --exp E031")
        for path, how in data.get(lab.home(a.home), a.exp, a.refs, peek=a.peek or "", fresh=a.fresh, force=a.force):
            say(f"{path}" + ("  (already here)" if how == "here" else ""))
    elif a.action == "find":
        if not a.refs:
            die("data find <words>: every word must be in the path, for example: data find run-2186 410m twin")
        hits, notes = data.find(lab, a.refs, a.fresh, a.files)
        for s, r in hits[:60]:
            if a.files:
                say(f"{s['name']}/{r[0]}  {data.size(r[1])}  {r[2][:16]}")
            else:
                saves = ", ".join(k.replace("checkpoint-", "") + ("" if w else " (no weights)") for k, w in r["saves"].items())
                say(f"{s['name']}/{r['run']}  {r['files']} files, {data.size(r['bytes'])}" + (", complete" if r["complete"] else "") +
                    (f"  saves: {saves}" if saves else ""))
        say((f"{len(hits)} found" if len(hits) <= 60 else f"60 of {len(hits)} shown; add a word") + f" ({'; '.join(notes)})")
    elif a.action == "ls" and a.refs:
        for ref in a.refs:
            s, dirs, files, note = data.ls(lab, ref, a.fresh)
            rows = [f"{s['name']}/{k}  {n} files, {data.size(b)}" for k, (n, b) in dirs.items()]
            rows += [f"{s['name']}/{k}  {data.size(n)}  {t[:16]}" + {"setup": "  setup", "file": "  for jobs", "login": "  closed"}.get(kd, "")
                     for k, n, t, kd in files]
            for r in rows[:200]:
                say(r)
            say(f"{len(rows)} here" + (", 200 shown" if len(rows) > 200 else "") + f" ({note})")
    else:
        st = data.stores(lab)
        if not st:
            say("this lab reads no stored files. The researcher allows some in lab.json under data.stores (docs/14)")
        today = data.opened_today(lab)
        for s in st.values():
            rows, at, warn = data.index(lab, s, a.fresh)
            mine = [r for r in today if r["ref"].startswith(s["name"] + "/")]
            say(f"{s['name']}  {s['url']}" + (f" through {s['via']}" if s["via"] else "") + f", read only: {len(rows):,} files, "
                f"{data.size(sum(r[1] for r in rows))} ({warn or 'as listed ' + at[:16] + 'Z'})")
            say(f"  folders: {', '.join(s['folders'])}" + (f"  ({s['note']})" if s.get("note") else ""))
            say(f"  opened today: {len(mine)} files, {data.size(sum(r['bytes'] for r in mine))} of {s['max_day_mb']:g} MB; "
                f"at most {s['max_file_mb']:g} MB each")
    return 0


def c_serve(a, lab):
    from .server import serve
    serve(lab, port=a.port, open_browser=not a.no_open, new_token=a.new_token)
    return 0


def c_publish(a, lab):
    from .server import publish
    path = publish(lab, a.home, view=a.view, narrative=a.narrative, out=a.out)
    say(f"snapshot written: {path}")
    say("Sharing it is the researcher's call (external.send, L0): the steward uploads it to the lab's artifact when asked.")
    return 0


def c_upgrade(a, lab):
    """Refresh a lab's pinned kit (lab/kit) from the kit running this command."""
    from .hosts import _older
    from .model import KIT
    dest = lab.root / "kit"
    same = dest.resolve() == KIT.resolve()  # the lab's kit is this kit (a link to the installed one): bring only the lab up to it
    old = read_json(lab.config_path, {}).get("version", "?")
    if same and not _older(old, VERSION):
        die("this is the lab's own kit, and the lab is already at its version; to upgrade, run the newer kit's lab.py: "
            "python3 <new kit>/lab.py upgrade")
    for sub in ("labkit", "templates", "ui") if not same else ():
        if (KIT / sub).exists():  # swapped in whole: agents may be running lab commands right now
            new, gone = dest / f".{sub}.new", dest / f".{sub}.old"
            shutil.rmtree(new, ignore_errors=True)
            shutil.rmtree(gone, ignore_errors=True)
            shutil.copytree(KIT / sub, new, ignore=shutil.ignore_patterns("__pycache__", "node_modules"))
            if (dest / sub).exists():
                (dest / sub).rename(gone)
            new.rename(dest / sub)
            shutil.rmtree(gone, ignore_errors=True)
    proto = lab.root / "PROTOCOL.md"
    if (KIT / "PROTOCOL.md").exists() and not (proto.exists() and os.path.samefile(KIT / "PROTOCOL.md", proto)):
        shutil.copy(KIT / "PROTOCOL.md", proto)  # not when the lab's protocol is a link to the kit's
    from .model import copy_role_guides
    if not same:
        copy_role_guides(dest)
        write_text(lab.root / "lab.py", LAUNCHER)
    from .model import GITIGNORE, OLD_GITIGNORES
    gi = lab.root / ".gitignore"
    if gi.exists() and gi.read_text() in OLD_GITIGNORES:
        write_text(gi, GITIGNORE)
        say(".gitignore updated to this kit's default (history in git, local and derived files out)")
    cfg = lab.config
    added = []
    if "run" not in cfg:
        from .heartbeat import RUN_DEFAULTS
        cfg["run"] = dict(RUN_DEFAULTS)
        added.append("run (the heartbeat's settings)")
    ag = cfg.setdefault("agents", {})
    for k, v in (("host", "claude"), ("tokens_per_day", 200000000), ("usd_per_day", 0)):
        if k not in ag:
            ag[k] = v
            added.append(f"agents.{k}")
    from .hosts import _older
    if _older(old, "2.5.0"):  # 2.5: hosts by name, and Codex agents beside Claude ones
        was = ag.get("host")
        ag["host"] = {"local": "claude", "codex": "supervised"}.get(was, was)
        if ag["host"] != was:
            added.append(f"agents.host {was} → {ag['host']}")
        for k, v in (("hosts", {"critic": "other"}), ("fallback", True), ("codex", "codex"), ("codex_model", ""),
                     ("codex_sandbox", "workspace-write"), ("codex_flags", []), ("max_live_by_host", {})):
            if k not in ag:
                ag[k] = v
                added.append(f"agents.{k}")
        rn = cfg.setdefault("run", {})
        if "hours" not in rn and "agents" not in rn:
            rn["hours"] = rn["agents"] = 0
            added.append("run.hours 0 and run.agents 0, so runs keep no time or agent limit as before (new labs: 2 hours, 3 agents)")
        if "weekly_pause_at" not in rn:
            rn["weekly_pause_at"] = 70
            say(f"New: Claude agents now pause at 70% of the weekly limit (it was {rn.get('usage_pause_at', 90):g}%, "
                "like the 5-hour one), since your own work shares it. To keep the old pause: lab.py config run.weekly_pause_at "
                f"{rn.get('usage_pause_at', 90):g}")
        from .hosts import codex_setting
        if ag.get("codex") == "codex" and codex_setting() == "auto":
            say("Codex is only inside the editor extension, so this lab starts no Codex agents. To let it: "
                "lab.py config agents.codex auto")
    if added:
        say("lab.json: added " + ", ".join(added))
    cfg["version"] = VERSION
    lab.save_config(cfg)
    say(f"lab brought up to its kit ({dest} is the kit itself): {old} → {VERSION}" if same else f"kit upgraded in {dest}: {old} → {VERSION}")
    for what, path in (("heartbeat (`lab.py run`)", lab.state / "run.json"), ("dashboard (`lab.py serve`)", lab.state / "serve.json")):
        pid = (read_json(path, {}) or {}).get("pid")
        from .ops import _alive
        if _alive(pid):
            say(f"  the {what} still runs the old kit (pid {pid}): stop it and start it again")
    return 0


CONFIG_SECTIONS = ("agents", "run", "compute", "data", "publish")
AGENT_KEYS = {"host", "hosts", "fallback", "claude", "codex", "codex_model", "codex_sandbox", "codex_flags", "permission_mode",
              "model", "max_live", "max_live_by_host", "max_budget_usd", "allowed_tools_by_role", "allowed_tools",
              "tokens_per_day", "usd_per_day"}


def c_config(a, lab):
    """The lab's own settings (lab.json): what agents may spend, how many run, the heartbeat, clusters."""
    cfg = lab.config
    if a.key is None:
        dump({k: cfg.get(k) for k in CONFIG_SECTIONS})
        return 0
    from .heartbeat import RUN_DEFAULTS
    from .model import AGENT_HOSTS
    keys = a.key.split(".")
    if keys[0] not in CONFIG_SECTIONS:
        die(f"settings live under {', '.join(CONFIG_SECTIONS)}, for example agents.max_live")
    cur = dict(RUN_DEFAULTS, **cfg.get("run", {})) if keys[0] == "run" else cfg.setdefault(keys[0], {})
    cfg[keys[0]] = cur
    known = set(cur) | (AGENT_KEYS if keys[0] == "agents" else set())
    if len(keys) > 1 and keys[0] in ("agents", "run") and keys[1] not in known:
        die(f"{keys[0]} has no setting {keys[1]!r}. It has: {', '.join(sorted(known))}")
    for k in keys[1:-1]:
        cur = cur.setdefault(k, {})
    old = cur.get(keys[-1]) if len(keys) > 1 else cur
    if a.value is None:
        dump(old)
        return 0
    from .policy import require_researcher
    require_researcher("changing the lab's settings")
    if len(keys) == 1:
        die(f"name one setting: {keys[0]}.<name>")
    try:
        val = json.loads(a.value)
    except ValueError:
        val = a.value
    number = isinstance(old, (int, float)) and not isinstance(old, bool)
    if a.key == "agents.host" and val not in AGENT_HOSTS:
        die("agents.host must be claude, codex or supervised")
    if a.key == "agents.hosts" or a.key.startswith("agents.hosts."):
        from .hosts import CHOICES
        from .ops import AGENT_ROLES
        pairs = val.items() if isinstance(val, dict) else [(keys[-1], val)]
        for role, h in pairs:
            if role not in AGENT_ROLES or h not in CHOICES:
                die(f"agents.hosts maps a role ({', '.join(AGENT_ROLES)}) to {', '.join(CHOICES)}")
    if (isinstance(old, bool) and not isinstance(val, bool)) or \
            (number and (isinstance(val, bool) or not isinstance(val, (int, float)) or val < 0)) or \
            (isinstance(old, dict) and not isinstance(val, dict)):
        want = "true or false" if isinstance(old, bool) else "a number, 0 or more" if number else "an object"
        die(f"{a.key} is {want}; it is {json.dumps(old)} now")
    cur[keys[-1]] = val
    if keys[0] == "data":
        from .data import stores
        stores(lab)  # refuses a store that doesn't make sense, before it is saved
    lab.save_config(cfg)
    lab.home(a.home).event("Objective", "lab", f"lab setting {a.key}: {json.dumps(old)} → {json.dumps(val)}", report=True)
    say(f"{a.key} = {json.dumps(val)} (was {json.dumps(old)}). The heartbeat reads it at its next beat.")
    return 0


def c_migrate(a, lab_unused):
    from .migrate import migrate
    rep = migrate(Path(a.path).expanduser(), home=a.home_id, preset=a.preset, dry_run=a.dry_run)
    for line in rep:
        say(line)
    return 0


def c_check(a, lab):
    from .checks import check_lab
    probs = check_lab(lab, deep=a.cmd == "doctor")
    for p in probs:
        say(p)
    say("all checks passed" if not probs else f"{len(probs)} problems")
    return 1 if any(p.startswith("ERROR") for p in probs) else 0


# ---------------------------------------------------------------- the parser

def build_parser():
    from .model import AGENT_HOSTS
    p = argparse.ArgumentParser(prog="lab.py", description=f"research-lab {VERSION}: from hunch to paper. "
                                "The only writer of a lab's records. Docs: docs/ in the research-lab repo.")
    p.add_argument("--home", help="the home to act in (default: LAB_HOME, then lab.json's default_home)")
    p.add_argument("--version", action="version", version=VERSION)
    sub = p.add_subparsers(dest="cmd", metavar="command")

    def cmd(name, fn, help_, aliases=()):
        sp = sub.add_parser(name, help=help_, aliases=list(aliases))
        sp.set_defaults(fn=fn)
        sp.add_argument("--home", dest="home_sub", help=argparse.SUPPRESS)
        sp.add_argument("--force", action="store_true", help="write over another agent's lease (researcher; logged)")
        return sp

    s = cmd("init", c_init, "create a lab: <project>/lab with the kit, lab.json and the lab.py launcher")
    s.add_argument("path", nargs="?", default=".")
    s.add_argument("--here", action="store_true", help="make PATH itself the lab folder")
    s.add_argument("--no-copy", action="store_true", help="don't copy the kit (use the installed one)")
    s.add_argument("--home-id", dest="home", help="also create this home")
    s.add_argument("--preset", default="program")
    s.add_argument("--host", choices=AGENT_HOSTS, default="claude",
                   help="who the heartbeat starts agents on: claude, codex, or supervised (one Codex thread, no heartbeat). "
                        "Critics run on the other model when both are installed (agents.hosts)")
    s.add_argument("--title")
    s.add_argument("--mode")

    s = cmd("home", c_home, "homes: new, list, show, default, set")
    s.add_argument("action", choices=["new", "list", "show", "default", "set"])
    s.add_argument("id", nargs="?")
    s.add_argument("--preset", default="program")
    s.add_argument("--title")
    s.add_argument("--mode")
    s.add_argument("--key")
    s.add_argument("--value")

    s = cmd("objective", c_objective, "show or set the home's objective (researcher only; versioned)")
    s.add_argument("action", choices=["show", "set"])
    for k in ("mode", "horizon", "deliverable", "goal", "bar", "until", "a", "b", "metric", "why"):
        s.add_argument(f"--{k}")
    s.add_argument("--out-of-scope", action="append")

    s = cmd("template", c_template, "templates: list, show <name>, new <name> --base ab")
    s.add_argument("action", choices=["list", "show", "new"])
    s.add_argument("name", nargs="?")
    s.add_argument("--base")
    s.add_argument("--title")
    s.add_argument("--scope", choices=["home", "lab"], default="home")

    s = cmd("compile", c_compile, "rebuild state/<home>/compiled.json from the records")
    s.add_argument("--all", action="store_true")
    s = cmd("brief", c_brief, "what changed since you looked, in at most 5 items")
    s.add_argument("--json", action="store_true")
    s.add_argument("--peek", action="store_true", help="don't mark it seen")
    s = cmd("status", c_status, "the supervisor view: decisions, narrative board, running now")
    s.add_argument("--json", action="store_true")
    s = cmd("show", c_show, "any record as JSON: E031, N02, N02.C3, I052, D014, S118, K07")
    s.add_argument("id")
    s = cmd("page", c_page, "an experiment's or narrative's page: the basic questions, answered")
    s.add_argument("id")
    s.add_argument("--json", action="store_true")
    s = cmd("find", c_find, "search experiments, claims, hunches, knowledge and facts")
    s.add_argument("words", nargs="+")
    s.add_argument("--all", action="store_true", help="every home")
    s.add_argument("--limit", type=int, default=20)

    s = cmd("narr", c_narr, "narratives: new, list, set, state, narrow, fork, merge")
    s.add_argument("action", choices=["new", "list", "set", "state", "narrow", "fork", "merge"])
    s.add_argument("id", nargs="?", help="N02 (or the slug, for new)")
    s.add_argument("rest", nargs="*")
    for k in ("title", "thesis", "why", "kill", "scope", "one-line", "parent", "into", "slug"):
        s.add_argument(f"--{k}")
    s.add_argument("--cut", action="append", help="claim ids cut by narrowing")
    s.add_argument("--all", action="store_true")

    s = cmd("claim", c_claim, "claims: add <N02> \"text\", set <N02.C3> field value, cut, override")
    s.add_argument("action", choices=["add", "set", "cut", "override"])
    s.add_argument("target")
    s.add_argument("rest", nargs="*")
    s.add_argument("--role", default="core", choices=["core", "supporting"])
    s.add_argument("--scope")
    s.add_argument("--general", action="store_true", help="the claim is about more than one model family")
    s.add_argument("--still-needed")
    s.add_argument("--figure", help="facts its figure plots: E026:a,E027:b")
    s.add_argument("--why")

    s = cmd("hunch", c_hunch, "hunches: hunch add \"text\", list, adopt, park, reject, merge, unpark")
    s.add_argument("action", choices=["add", "list", "adopt", "park", "reject", "merge", "expire", "unpark"])
    s.add_argument("id", nargs="?", help="I052, or the text for add")
    s.add_argument("--source")
    s.add_argument("--parent", action="append")
    s.add_argument("--narrative")
    s.add_argument("--claim", action="append")
    s.add_argument("--template")
    s.add_argument("--gpu-hours")
    s.add_argument("--pool", action="store_true")
    s.add_argument("--seed", help="seed a new narrative with this slug")
    s.add_argument("--slug")
    s.add_argument("--title")
    s.add_argument("--into")
    s.add_argument("--why")
    s.add_argument("--all", action="store_true")
    s.add_argument("--limit", type=int, default=10)

    s = cmd("ideate", c_ideate, "file auto-hunches from gaps, dead ends, anomalies, connections and lessons")
    s.add_argument("--dry-run", action="store_true")

    s = cmd("connect", c_connect, "record a connection: connect N02.C1 N04.C1 --type supports; connect X05 --add E033")
    s.add_argument("a", help="a result, claim or narrative (E031:fact, E031.H2, N02.C1), or X05 with --add")
    s.add_argument("b", nargs="?")
    s.add_argument("--also", nargs="*", help="more results pointing the same way")
    s.add_argument("--type", help="supports, contradicts, same-mechanism, same-confound, same-failure, method-transfer, explains, "
                                  "duplicates")
    s.add_argument("--why")
    s.add_argument("--test", help="the experiment the connection implies, if you know it")
    s.add_argument("--add", nargs="*", help="with X05: add results to an existing connection")
    s.add_argument("--confirm", metavar="WHY", help="with X07: a proposed link is real; its hunch is filed")
    s.add_argument("--reject", metavar="WHY", help="with X07: a proposed link isn't real")

    s = cmd("links", c_links, "connection discovery: links discover [--dry-run] | links list [--all]")
    s.add_argument("action", nargs="?", default="list", choices=["discover", "list"])
    s.add_argument("--dry-run", action="store_true")
    s.add_argument("--all", action="store_true", help="every connection, not only the proposed ones")

    s = cmd("new", c_new, "a new experiment from a template, under a narrative or in the pool")
    s.add_argument("slug")
    s.add_argument("--title", required=True, help="a question, 15 words at most")
    s.add_argument("--template", default="ab")
    s.add_argument("--narrative")
    s.add_argument("--thread", dest="narrative", help=argparse.SUPPRESS)
    s.add_argument("--pool", action="store_true")
    s.add_argument("--hunch")
    s.add_argument("--hunch-id")
    s.add_argument("--serves", help="claim ids: N02.C1,N02.C3")

    s = cmd("set", c_set, "set an experiment field: set E031 question \"...\" (design.<name>, step.<n>.go, template, answers.<id>, one_line ...)")
    s.add_argument("exp")
    s.add_argument("field")
    s.add_argument("value", nargs="+")

    s = cmd("plain", c_plain, "the page's plain-words lists: plain E031 finding \"...\" | limit | running")
    s.add_argument("exp")
    s.add_argument("kind", choices=["finding", "limit", "running"])
    s.add_argument("text", nargs="*")
    s.add_argument("--remove", type=int)

    s = cmd("hyp", c_hyp, "hypotheses: hyp add E031 \"statement\" --claim N02.C2 --prior 0.6 | hyp set E031 H1 holds ...")
    s.add_argument("action", choices=["add", "set"])
    s.add_argument("exp")
    s.add_argument("statement_or_id")
    s.add_argument("status", nargs="?")
    s.add_argument("--claim")
    s.add_argument("--prior")
    s.add_argument("--sense", choices=["supports", "refutes"], help="supports (default) or refutes the claim when it holds")
    s.add_argument("--effect", type=float, help="the smallest effect that would count (registered)")
    s.add_argument("--amend")
    s.add_argument("--id")
    s.add_argument("--result")
    s.add_argument("--qualifier")
    s.add_argument("--seeds", type=int)
    s.add_argument("--families")
    s.add_argument("--evidence", help="fact names this judgment rests on")

    s = cmd("register", c_register, "freeze the hypotheses, kill and design in PREREG.json, before any data")
    s.add_argument("exp")
    s = cmd("amend", c_amend, "record an amendment to a registered experiment")
    s.add_argument("exp")
    s.add_argument("text", nargs="+")
    s = cmd("log", c_log, "append to an experiment's log: log E031 Result \"...\"")
    s.add_argument("exp")
    s.add_argument("kind")
    s.add_argument("text", nargs="+")
    s.add_argument("--at")

    s = cmd("fact", c_fact, "record a named number with its source: fact E031 b_minus_a 0.31 --ci 0.2 0.4 --seeds 3 --source ...")
    s.add_argument("exp")
    s.add_argument("name")
    s.add_argument("value")
    s.add_argument("--ci", nargs=2)
    s.add_argument("--seeds", type=int)
    s.add_argument("--n")
    s.add_argument("--unit")
    s.add_argument("--source")
    s.add_argument("--bounds", nargs=2)
    s.add_argument("--values", nargs="+")
    s.add_argument("--note")

    s = cmd("step", c_step, "the ladder: step E031 1 --start | step E031 1 pass \"note\"")
    s.add_argument("exp")
    s.add_argument("n")
    s.add_argument("outcome", nargs="?")
    s.add_argument("note", nargs="*")
    s.add_argument("--start", action="store_true")

    s = cmd("validity", c_validity, "a validity check: validity E031 manipulation_check pass \"note\"")
    s.add_argument("exp")
    s.add_argument("name")
    s.add_argument("result")
    s.add_argument("note", nargs="*")

    s = cmd("verdict", c_verdict, "verdict E031 GO|NO-GO|MIXED|INCONCLUSIVE [latest in 30 words]")
    s.add_argument("exp")
    s.add_argument("verdict")
    s.add_argument("latest", nargs="*")

    s = cmd("state", c_state, "move an experiment: designed, running, paused, done")
    s.add_argument("exp")
    s.add_argument("state")
    s.add_argument("--why")

    s = cmd("revive", c_revive, "undo a drop: revive E031 \"why\" | revive N02 \"why\" (with the experiments dropped with it)")
    s.add_argument("id")
    s.add_argument("why", nargs="+")

    s = cmd("drop", c_drop, "drop an experiment, with why and the next sharper test")
    s.add_argument("exp")
    s.add_argument("--why", required=True)
    s.add_argument("--next")
    s.add_argument("--nothing-left")
    s.add_argument("--verdict")
    s.add_argument("--signal")

    s = cmd("graduate", c_graduate, "move a pool experiment into a narrative")
    s.add_argument("exp")
    s.add_argument("--narrative", required=True)
    s.add_argument("--serves")

    s = cmd("contrib", c_contrib, "credit a contributor: contrib E031 \"name\" external --cite ...")
    s.add_argument("exp")
    s.add_argument("name")
    s.add_argument("kind", choices=["human", "agent", "external"])
    s.add_argument("--what")
    s.add_argument("--cite")

    s = cmd("spend", c_spend, "the spend report (tokens, dollars, agent-hours, GPU-hours) | spend E031 --gpu-hours 3 (by hand)")
    s.add_argument("exp", nargs="?")
    s.add_argument("--gpu-hours")
    s.add_argument("--usd")
    s.add_argument("--tokens")
    s.add_argument("--by", choices=["day", "narrative", "exp", "role", "agent"])
    s.add_argument("--days", type=int, default=14)
    s.add_argument("--lab", dest="lab_wide", action="store_true", help="the whole lab, not one home")
    s.add_argument("--json", action="store_true")

    s = cmd("lease", c_lease, "take, show or release the lease on an experiment or narrative")
    s.add_argument("target")
    s.add_argument("--release", action="store_true")
    s.add_argument("--show", action="store_true")
    s.add_argument("--ttl", type=int, default=60)

    s = cmd("know", c_know, "knowledge: know add holds|fails|open|lesson \"claim\" --exps E031 | list | set K07 field value")
    s.add_argument("action", choices=["add", "list", "set"])
    s.add_argument("kind_or_id", nargs="?")
    s.add_argument("text", nargs="*")
    s.add_argument("--evidence")
    s.add_argument("--strength")
    s.add_argument("--exps", nargs="+")
    s.add_argument("--claims", nargs="+")
    s.add_argument("--kind")

    s = cmd("review", c_review, "the critic's reviews: open <E031|N02> --kind design|thesis|paper, point, answer, close, list, show")
    s.add_argument("action", choices=["open", "point", "answer", "close", "list", "show"])
    s.add_argument("target", nargs="?")
    s.add_argument("point", nargs="?")
    s.add_argument("text", nargs="*")
    s.add_argument("--kind", default="design")
    s.add_argument("--verdict")
    s.add_argument("--blocking", action="store_true")
    s.add_argument("--all", action="store_true")

    s = cmd("lit", c_lit, "the scout's literature entries: lit add --title ... | lit list | lit set L007 --homes phase")
    s.add_argument("action", choices=["add", "list", "set"])
    s.add_argument("id", nargs="?")
    s.add_argument("--title")
    s.add_argument("--url")
    s.add_argument("--year")
    s.add_argument("--relation")
    s.add_argument("--homes", nargs="+")
    s.add_argument("--narratives", nargs="+")

    s = cmd("decide", c_decide, "answer a decision: decide D014 B \"why\"")
    s.add_argument("id")
    s.add_argument("option")
    s.add_argument("why", nargs="*")
    s = cmd("judge", c_judge, "is a line worth pursuing? judge N02 --progress \"moving: ...\" --soundness \"solid: ...\" --relevance "
                              "\"high: ...\" --move continue --why \"...\" --next \"...\" | judge (lists them)")
    s.add_argument("target", nargs="?")
    s.add_argument("--progress", help="moving, slow, waiting or stuck, a colon, and what shows it")
    s.add_argument("--soundness", help="solid, fixable or broken, a colon, and what shows it")
    s.add_argument("--relevance", help="high, some or low, a colon, and what shows it")
    s.add_argument("--move", help="continue, repair, sharpen, narrow, pivot, fork, merge, park or drop")
    s.add_argument("--why", help="what decided it")
    s.add_argument("--next", help="what would be different at the next look")
    s.add_argument("--overrule", metavar="WHY", help="the researcher disagrees with the latest judgement")
    s = cmd("decider", c_decider, "the decider, who answers when the researcher doesn't: status | away | ok | on | off | "
                                  "order E007 E005 --why \"...\"")
    s.add_argument("action", nargs="?", default="status", choices=["status", "away", "ok", "on", "off", "order"])
    s.add_argument("ids", nargs="*")
    s.add_argument("--why")
    s = cmd("decisions", c_decisions, "open decisions (--all for every one); decisions D003 --blocks E008 E011 | --withdraw \"why\"")
    s.add_argument("id", nargs="?")
    s.add_argument("--blocks", nargs="*", help="what waits on it: those runners start when it is answered")
    s.add_argument("--withdraw", metavar="WHY", help="take back a question that no longer needs an answer")
    s.add_argument("--keep", nargs="*", metavar="WHY", help="leave it to the researcher: the decider won't answer it")
    s.add_argument("--all", action="store_true")
    s.add_argument("--verbose", action="store_true")
    s = cmd("ask", c_ask, "write a decision: ask --title ... --why ... --option \"Yes: ...::lab args\" --option ... --recommend A")
    s.add_argument("--title", required=True)
    s.add_argument("--why", required=True)
    s.add_argument("--option", action="append", required=True)
    s.add_argument("--recommend", required=True)
    s.add_argument("--default")
    s.add_argument("--due")
    s.add_argument("--level", default="L1", choices=["L0", "L1"])
    s.add_argument("--action", dest="action_name")
    s.add_argument("--blocks", nargs="+")

    s = cmd("tick", c_tick, "the steward's tick: apply due defaults, compile, detect")
    s.add_argument("--all", action="store_true")

    s = cmd("directive", c_directive, "directives: add \"verbatim\" --source ... --expires 7d --constraint max_model_b=2 | revoke R03 | list")
    s.add_argument("action", choices=["add", "revoke", "list"])
    s.add_argument("text", nargs="*")
    s.add_argument("--source")
    s.add_argument("--expires")
    s.add_argument("--constraint", action="append")
    s.add_argument("--all", action="store_true")

    s = cmd("policy", c_policy, "policy show | policy set <action> <level> (researcher)")
    s.add_argument("action", choices=["show", "set"])
    s.add_argument("name", nargs="?")
    s.add_argument("level", nargs="?")

    s = cmd("move", c_move, "record the director's move on a target: move sharpen E031 \"why\" --signal S118")
    s.add_argument("move")
    s.add_argument("target")
    s.add_argument("why", nargs="+")
    s.add_argument("--signal")

    s = cmd("signal", c_signal, "signals: list, dismiss S118 \"why\", escalate, raise (judged)")
    s.add_argument("action", choices=["list", "dismiss", "escalate", "raise"])
    s.add_argument("id", nargs="?")
    s.add_argument("why", nargs="*")
    s.add_argument("--all", action="store_true")
    s.add_argument("--detector")
    s.add_argument("--severity", default="warn", choices=["info", "warn", "bad"])
    s.add_argument("--title")
    s.add_argument("--suggest", default="continue")
    s.add_argument("--evidence", nargs="+")
    s.add_argument("--narrative")
    s.add_argument("--confidence", default="0.7")
    s.add_argument("--key")

    s = cmd("config", c_config, "the lab's settings (lab.json): config | config agents.max_live | config agents.max_live 6")
    s.add_argument("key", nargs="?")
    s.add_argument("value", nargs="?")

    s = cmd("mail", c_mail, "message an agent: mail runner-E031 \"text\" | mail <agent> --read | mail researcher --done 2 \"reply\"")
    s.add_argument("agent")
    s.add_argument("text", nargs="*")
    s.add_argument("--ref")
    s.add_argument("--read", action="store_true")
    s.add_argument("--done", type=int, metavar="N", help="mark message N of the mailbox done; any text is sent back as the reply")
    s.add_argument("--limit", type=int, default=20)

    s = cmd("paper", c_paper, "paper outline|draft|build|check|lint|export|null|approve <N02>")
    s.add_argument("action", choices=["outline", "draft", "build", "check", "lint", "export", "null", "approve"])
    s.add_argument("id")
    s.add_argument("why", nargs="*")

    from .codex import supervise
    from .ops import AGENT_ROLES
    s = cmd("as", supervise, "your own Claude or Codex chat takes a role: as runner E031 (its brief) | as runner E031 -- lease E031",
            aliases=("codex",))
    s.add_argument("role", choices=AGENT_ROLES)
    s.add_argument("target")
    s.add_argument("command", nargs=argparse.REMAINDER)
    s = cmd("spawn", c_spawn, "start a headless agent: spawn runner E031 | spawn director <home>")
    s.add_argument("role")
    s.add_argument("target")
    s.add_argument("prompt", nargs="*")
    s.add_argument("--dry-run", action="store_true")
    s.add_argument("--model")
    s.add_argument("--over-cap", action="store_true", help="start it over a daily spend cap (researcher)")
    s.add_argument("--host", choices=["claude", "codex"], help="the host to start it on (default: agents.host and agents.hosts)")
    s = cmd("agents", c_agents, "the lab's agents")
    s.add_argument("--all", action="store_true")
    s = cmd("run", c_run, "the heartbeat: every few minutes tick, poll compute and start the agents the lab needs")
    s.add_argument("--every", type=float, help="minutes between beats (lab.json run.every_minutes, default 5)")
    s.add_argument("--once", action="store_true", help="one beat, then exit")
    s.add_argument("--beats", type=int, help="stop after this many beats")
    s.add_argument("--dry-run", action="store_true", help="say what it would start; start, apply and release nothing")
    s.add_argument("--status", action="store_true", help="what the heartbeat last did")
    s.add_argument("--hours", type=float, help="this run's length: then it stops its agents and ends (run.hours, default 2; 0: no limit)")
    s.add_argument("--agents", type=int, help="at most this many live agents in this run, never over agents.max_live (run.agents, default 3; 0: no limit)")
    s.add_argument("--pause-at", type=float, help="this run starts no Claude agent past this %% of the 5-hour limit")
    s.add_argument("--weekly-pause-at", type=float, help="the same for the weekly limit (run.weekly_pause_at, default 70)")
    s = cmd("usage", c_usage, "the Claude plan's limits, by whom in each 5-hour session, and GPUs requested and running")
    s.add_argument("--days", type=int, default=30)
    s.add_argument("--json", action="store_true")
    s = cmd("stop", c_stop, "stop an agent")
    s.add_argument("name")

    s = cmd("compute", c_compute, "jobs: submit E031 <folder> --hours 1 [--gpus 2] [--cluster c|local] | status | log J001 | show J001 | cancel J001 | "
            "places | release; the researcher's: limit <max GPUs> | local on|off")
    s.add_argument("action", choices=["submit", "status", "log", "show", "cancel", "places", "release", "limit", "local"])
    s.add_argument("exp", nargs="?", help="E031, J001, a number of GPUs, or on|off")
    s.add_argument("folder", nargs="?", help="a folder in the experiment with job.sh in it")
    s.add_argument("--cluster", "--on", help="a cluster's name, or local for this computer")
    s.add_argument("--gpus", type=int, help="on a cluster: how many, 0 for an analysis that only reads files")
    s.add_argument("--hours", type=float, help="how long it may run; it is stopped then")
    s.add_argument("--memory", type=float, help="GB")
    s.add_argument("--step")
    s.add_argument("--with", dest="extra", action="append", help="another file or folder of the experiment to send along (repeatable)")
    s.add_argument("--from", dest="prev", action="append", metavar="J001", help="an ended job in the same place, whose output this one reads (repeatable)")
    s.add_argument("--input", action="append", help="stored files to copy in, read-only: a file, a folder or a \"pattern*\" as `data ls` names them; they are under $LAB_DATA (clusters; repeatable)")
    s.add_argument("--all", action="store_true", help="ended jobs too")
    s.add_argument("--no-check", action="store_true", help="skip the critic's check (researcher)")
    s.add_argument("--over-budget", action="store_true", help="start jobs past the GPU-hour budgets (researcher)")

    s = cmd("data", c_data, "stored files this lab may read: data | find <words> | ls <folder> | get <file> --exp E031")
    s.add_argument("action", nargs="?", choices=["find", "ls", "get"])
    s.add_argument("refs", nargs="*", help="words to find, a folder to list, or files to open (a name may hold *)")
    s.add_argument("--exp", help="the experiment that opens the file; it is saved in its data/ folder")
    s.add_argument("--files", action="store_true", help="find: list files instead of runs")
    s.add_argument("--fresh", action="store_true", help="list the store again first")
    s.add_argument("--peek", metavar="WHY", help="open a result before registration; the log and the registration show it")

    s = cmd("serve", c_serve, "the local dashboard on 127.0.0.1")
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--no-open", action="store_true")
    s.add_argument("--new-token", action="store_true", help="replace the link's token, so older links stop working")
    s = cmd("publish", c_publish, "write a read-only snapshot of a view (sharing it is L0)")
    s.add_argument("--view", default="home", choices=["home", "narrative", "paper", "lab"])
    s.add_argument("--narrative")
    s.add_argument("--out")

    s = cmd("migrate", c_migrate, "upgrade a v1 lab (lab/LAB.md, experiments/E07-...) to v2, on a backup")
    s.add_argument("path", nargs="?", default=".")
    s.add_argument("--home-id", default="main")
    s.add_argument("--preset", default="program")
    s.add_argument("--dry-run", action="store_true")

    s = cmd("upgrade", c_upgrade, "refresh the lab's pinned kit from the kit running this command")
    s = cmd("check", c_check, "check the lab's records: ids, links, schema")
    s = cmd("doctor", c_check, "check deeper: also leases, facts' sources, store references")
    return p


def _normalize(a):
    """Map the parser's positional slots onto each command's names."""
    if getattr(a, "home_sub", None):
        a.home = a.home_sub
    if a.cmd == "narr":
        a.slug = a.slug or (a.id if a.action in ("new",) else None)
        if a.action == "fork":
            a.slug = a.rest[0] if a.rest else a.slug
            if not a.slug or not a.title:
                die("narr fork N02 <slug> --title ... --thesis ...")
        if a.action == "set":
            flags = [(f, getattr(a, f)) for f in ("title", "thesis", "why", "kill", "scope", "one_line") if getattr(a, f)]
            if len(a.rest) >= 2:
                a.sets = [(a.rest[0], " ".join(a.rest[1:]))]
            elif flags and not a.rest:
                a.sets = flags
            else:
                die(f"narr set {a.id or 'N02'} <field> <value>   (or narr set {a.id or 'N02'} --thesis ... --kill ...)")
            a.field, a.value = a.sets[0]
        if a.action == "state":
            if not a.rest:
                die("narr state N02 <active|paused|dropped|...> --why ...")
            a.state = a.rest[0]
        if a.action == "narrow" and not a.thesis:
            die("narr narrow N02 --thesis \"the narrower thesis\" --cut C3 --why ...")
        if a.action == "merge" and not a.into:
            die("narr merge N02 --into N04")
        if a.action == "new":
            if not a.title:
                die("narr new <slug> --title \"8 words at most\" --thesis \"...\" --kill \"...\"")
    if a.cmd == "claim":
        if a.action == "add":
            a.text = " ".join(a.rest)
            if not a.text:
                die("claim add N02 \"the claim, 40 words at most\"")
        elif a.action in ("set",):
            if len(a.rest) < 2:
                die(f"claim set {a.target or 'N02.C3'} <field> <value>")
            a.field, a.value = a.rest[0], " ".join(a.rest[1:])
        elif a.action == "override":
            if not a.rest:
                die("claim override N02.C3 <status|none> --why ...")
            a.value = a.rest[0]
    if a.cmd == "hunch":
        if a.action == "add":
            if not a.id:
                die("hunch add \"the hunch, in your words\"")
            a.text = a.id
        elif a.action not in ("list",) and not a.id:
            die(f"hunch {a.action} I052")
    if a.cmd == "hyp":
        if a.action == "add":
            a.statement, a.id_ = a.statement_or_id, None
            a.id = a.id
        else:
            a.id = a.statement_or_id
    if a.cmd == "know":
        if a.action == "add":
            a.kind, a.claim = a.kind_or_id, " ".join(a.text)
        elif a.action == "set":
            a.id = a.kind_or_id
            if len(a.text) < 2:
                die("know set K07 <field> <value>")
            a.field, a.value = a.text[0], " ".join(a.text[1:])
    if a.cmd == "review":
        if a.action in ("point",):
            a.text = ([a.point] if a.point else []) + a.text
        if a.action == "close":
            a.verdict = a.verdict or a.point
            a.text = a.text
        if a.action != "list" and not a.target:
            die(f"review {a.action} needs a target")
    if a.cmd == "signal" and a.action == "raise":
        if not (a.id and a.detector and a.title):
            die("signal raise <target> --detector scope-drift --title \"12 words\" --severity warn --confidence 0.7")
    if a.cmd == "policy" and a.action == "set" and not (a.name and a.level):
        die("policy set <action> <level>")
    return a


READ_CMDS = {"usage", "brief", "status", "show", "page", "find", "decisions", "agents", "template", "check", "doctor", "compile"}
EXP_WRITES = {"set", "plain", "hyp", "register", "amend", "log", "fact", "step", "validity", "verdict", "state", "drop",
              "contrib", "spend", "lease"}
ROLE_CMDS = {  # what each agent role may run, beyond reading (docs/08: who writes what)
    "director": None,  # everything but the researcher's own commands, which check themselves
    # answers for an absent researcher and judges every line (decider.py holds the limits on both)
    "decider": {"decide", "decisions", "ask", "judge", "decider", "home", "narr", "claim", "drop", "revive", "move", "graduate", "hunch", "mail",
                "signal", "review", "know"},
    "runner": EXP_WRITES | {"know", "hunch", "review", "mail", "compute", "connect", "lit", "signal", "data"},
    "critic": {"review", "hunch", "mail", "signal", "connect", "links"},
    "scout": EXP_WRITES | {"new", "lit", "hunch", "mail", "connect", "know", "links", "data"},
    "steward": {"tick", "signal", "mail", "spawn", "compute", "serve", "publish", "lease", "links"},
    "writer": {"paper", "claim", "review", "mail", "hunch", "lit"},
}
SUB_LIMITS = {  # (role, command) -> the sub-actions allowed
    ("runner", "hunch"): {"add", "list"}, ("critic", "hunch"): {"add", "list"}, ("scout", "hunch"): {"add", "list"},
    ("writer", "hunch"): {"add", "list"}, ("runner", "review"): {"open", "answer", "list", "show"},
    ("writer", "review"): {"open", "answer", "list", "show"}, ("writer", "claim"): {"set"},
    ("decider", "home"): {"set", "list", "show"}, ("decider", "review"): {"open", "list", "show"},
    ("decider", "hunch"): {"add", "list", "adopt", "park", "unpark", "reject", "merge"}, ("decider", "know"): {"add", "list"},
    ("runner", "compute"): {"submit", "status", "log", "cancel"}, ("steward", "compute"): {"status", "log", "release", "cancel"},
    ("decider", "decider"): {"status", "order"}, ("steward", "lease"): set(), ("runner", "signal"): {"list"}, ("runner", "know"): {"add", "list"},
}


def check_role(a):
    from .model import caller
    c = caller()
    if c.is_researcher or a.cmd in READ_CMDS or (a.cmd == "spend" and not a.exp and not a.gpu_hours and not a.usd
                                                  and not a.tokens) or (a.cmd == "links" and a.action == "list") \
            or (a.cmd == "know" and a.action == "list") or (a.cmd == "policy" and a.action == "show") \
            or (a.cmd == "run" and a.status) or (a.cmd == "config" and a.value is None) \
            or (a.cmd == "compute" and (a.action in ("places", "show") or (a.action in ("limit", "local") and a.exp is None))) \
            or (a.cmd == "decider" and a.action == "status") or (a.cmd == "judge" and not a.target) \
            or (a.cmd == "data" and a.action != "get"):
        return  # these only read
    allowed = ROLE_CMDS.get(c.role)
    if allowed is not None and a.cmd not in allowed:
        die(f"`{a.cmd}` isn't the {c.role}'s to run (docs/08). Mail the director what you need and why: "
            f"`lab.py mail director-{os.environ.get('LAB_HOME') or a.home or '<home>'} \"...\"`. "
            "They write the decisions for the researcher.")
    sub = SUB_LIMITS.get((c.role, a.cmd))
    action = getattr(a, "action", None)
    if sub is not None and a.cmd != "lease" and action not in sub:
        die(f"`{a.cmd} {action}` isn't the {c.role}'s to run")
    if (c.role, a.cmd) == ("writer", "claim") and getattr(a, "field", "") != "figure":
        die("the writer sets a claim's figure only")
    if (c.role, a.cmd) == ("steward", "lease") and not a.show:
        die("the steward reads leases; it doesn't take them")
    if c.role == "writer" and a.cmd == "paper" and a.action == "approve":
        die("approving a paper is the researcher's alone")


def run(argv, lab=None, launcher=None):
    from .model import find_lab
    p = build_parser()
    a = p.parse_args(argv)
    if not getattr(a, "fn", None):
        p.print_help(OUT)
        return 0
    a = _normalize(a)
    check_role(a)
    if a.cmd in ("init", "migrate"):
        return a.fn(a, None)
    if a.home:
        os.environ["LAB_HOME"] = a.home
    lab = lab or find_lab(launcher=launcher)
    if a.home:
        lab.home(a.home)
    return a.fn(a, lab) or 0


def main(argv=None, launcher=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    # v1 spellings, kept for one release
    aliases = {"--lane": "--narrative", "--thread": "--narrative"}
    argv = [aliases.get(x, x) for x in argv]
    if argv[:1] == ["hunch"] and len(argv) > 1 and argv[1] not in ("add", "list", "adopt", "park", "reject", "merge", "expire",
                                                                     "unpark", "-h", "--help"):
        argv = ["hunch", "add"] + argv[1:]
    try:
        return run(argv, launcher=launcher)
    except LabError as e:
        print(f"lab: {e}", file=sys.stderr)
        return 2
    except BrokenPipeError:
        return 0
