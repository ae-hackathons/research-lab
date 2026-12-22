"""The lab's layout and records: labs, homes, who is calling, leases, and every record type's load and save.

Writers of a record go through the functions here, so ids, events and ownership stay consistent.
"""

from __future__ import annotations

import contextvars
import os
import shutil
import re
from pathlib import Path

from . import SCHEMA
from .settings import effective, new_home_json
from .util import (append_jsonl, append_line, die, file_lock, iso, now, parse_time, read_json, read_jsonl,
                   write_json, write_text, clean)

EXP_RE = re.compile(r"^(E\d{3,})-[a-z0-9][a-z0-9-]*$")
NARR_RE = re.compile(r"^(N\d{2,})-[a-z0-9][a-z0-9-]*$")
AGENT_HOSTS = ("claude", "codex", "supervised", "local")  # local: Claude, as labs before 2.5 called it
ROLES = ("researcher", "director", "decider", "runner", "critic", "scout", "steward", "writer")

# state/ holds both history and derived files. History stays in git: the event stream, claim histories, the stable
# signal ids that signal actions refer to, v1 id aliases. Everything below is rebuilt by `lab compile` or is local.
V20_GITIGNORE = """# derived: `lab compile` rebuilds these
state/lab.json
state/*/compiled.json
state/*/exp/
state/*/search.json
state/*/signals.json
# local to this machine
state/*/seen.json
state/agents/
state/agents.json
state/jobs.json
state/jobs/
state/serve.json
state/publish/
homes/*/leases/
__pycache__/
*.lock
.*.lock
*.create.lock
.v1/
"""
GITIGNORE = """# derived: `lab compile` rebuilds these
state/lab.json
state/*/compiled.json
state/*/exp/
state/*/search.json
state/*/signals.json
# local to this machine
state/*/seen.json
state/agents/
state/agents.json
state/jobs.json
state/jobs/
state/serve.json
state/run.json
state/publish/
homes/*/leases/
__pycache__/
*.lock
.*.lock
*.create.lock
.v1/
"""
OLD_GITIGNORES = ("state/\n__pycache__/\n*.lock\n.*.lock\n*.create.lock\nhomes/*/leases/\n",
                  "state/\n__pycache__/\n*.lock\n.*.lock\n*.create.lock\nhomes/*/leases/\n.v1/\n",
                  V20_GITIGNORE)

ROLE_SKILLS = {"researcher": "lab", "director": "lab-director", "decider": "lab-decider", "runner": "lab-runner",
               "critic": "lab-critic", "scout": "lab-scout", "steward": "lab-steward", "writer": "lab-writer"}


def role_guide(lab_root, role):
    """The role's instructions (its skill's SKILL.md), so a headless agent has them even if the skills aren't installed."""
    for p in (Path(lab_root) / "kit" / "roles" / f"{role}.md", KIT / "roles" / f"{role}.md",
              KIT.parent.parent / ROLE_SKILLS.get(role, "lab") / "SKILL.md"):
        if p.exists():
            return p
    return None


def lit_in_home(entry, home):
    """Whether a literature entry belongs to this home. Narrative ids repeat across homes (every home has an N01), so an
    entry's `narratives` mean something only with its `homes`. An entry without homes (filed before 2.5.1) counts only
    in a lab with a single home; set its homes with `lab.py lit set L007 --homes phase`."""
    homes = entry.get("homes") or []
    return home.id in homes if homes else len(home.lab.home_ids()) == 1


def copy_role_guides(kit_dest):
    out = Path(kit_dest) / "roles"
    out.mkdir(parents=True, exist_ok=True)
    n = 0
    for role, skill in ROLE_SKILLS.items():
        src = KIT / "roles" / f"{role}.md"
        if not src.exists():
            src = KIT.parent.parent / skill / "SKILL.md"
        if src.exists() and src.resolve() != (out / f"{role}.md").resolve():
            shutil.copy(src, out / f"{role}.md")
            n += 1
    return n


STATES = ["idea", "designed", "registered", "running", "done", "dropped", "paused"]
VERDICTS = ["GO", "NO-GO", "MIXED", "INCONCLUSIVE"]
HYP_STATUSES = ["draft", "registered", "running", "holds", "partial", "fails", "inconclusive", "dropped", "superseded"]
JUDGED = {"holds", "partial", "fails", "inconclusive"}
STEP_OUTCOMES = ["pending", "pass", "fail", "flat", "skipped"]
NARR_STATES = ["seed", "active", "paused", "complete", "dropped", "merged"]
CLAIM_ROLES = ["core", "supporting"]
LOG_KINDS = ["Hunch", "Design", "Registered", "Amendment", "Launch", "Result", "Failure", "Correction", "Decision",
             "Pivot", "Lesson", "Done", "Dropped", "Note", "Review", "Fact", "Move", "Step", "Lease", "Answer"]
LOG_RE = re.compile(r"^- (\d{4}-\d{2}-\d{2} \d{2}:\d{2})Z · ([A-Za-z-]+) · (.*?)(?: \[(?:session|by) ([^\]]+)\])?\s*$")
KNOW_KINDS = ["holds", "fails", "open", "lesson"]
CONN_TYPES = ["supports", "contradicts", "same-mechanism", "same-confound", "same-failure", "method-transfer", "explains",
              "duplicates"]
HUNCH_SOURCES = ["researcher", "gap", "dead-end", "anomaly", "contradiction", "connection", "generalization", "lesson",
                 "literature", "cross-home", "agent"]
HUNCH_STATES = ["inbox", "adopted", "parked", "rejected", "merged", "expired"]

KIT = Path(__file__).resolve().parent.parent  # the folder holding labkit/, templates/, ui/


# ---------------------------------------------------------------- who is calling

APPROVED = contextvars.ContextVar("lab_approved", default="")


class Caller:
    def __init__(self):
        role = os.environ.get("LAB_ROLE", "researcher").strip() or "researcher"
        if role not in ROLES:
            die(f"LAB_ROLE={role!r} is not a role; roles are {', '.join(ROLES)}")
        self.role = role
        self.agent = os.environ.get("LAB_AGENT", "").strip() or role
        sid = os.environ.get("LAB_SESSION", "") or os.environ.get("CLAUDE_CODE_SESSION_ID", "") or os.environ.get("CODEX_THREAD_ID", "")
        self.session = sid[:8] if re.fullmatch(r"[0-9a-f-]{36}", sid) else sid
        from .hosts import detect
        self.host = detect()  # claude or codex, when the session running this command says which
        # Set only in-process, while a researcher's decision runs its action (policy.run_approved). Never read from the
        # environment: an environment variable is something any caller can set.
        self.approved = APPROVED.get()

    @property
    def is_researcher(self):
        return self.role == "researcher" or bool(self.approved)

    def __repr__(self):
        return f"{self.agent} ({self.role})"


def caller():
    return Caller()


def require(roles, what):
    c = caller()
    if c.role not in roles and not c.approved:
        die(f"{what} belongs to {', '.join(roles)}; you are {c.role}. Ask the {roles[0]} to do it, "
            f"or write a decision for the researcher.")
    return c


# ---------------------------------------------------------------- the lab

class Lab:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self._config = None

    @property
    def config_path(self):
        return self.root / "lab.json"

    @property
    def config(self):
        if self._config is None:
            self._config = read_json(self.config_path, None)
            if self._config is None:
                die(f"{self.root} has no lab.json; create a lab with `lab.py init`")
        return self._config

    @property
    def host(self):
        """The host the heartbeat starts agents on: claude, codex, or supervised (one Codex thread, no heartbeat)."""
        from .hosts import mode
        return mode(self)

    @property
    def supervised(self):
        return self.host == "supervised"

    def save_config(self, cfg):
        self._config = cfg
        write_json(self.config_path, cfg)

    state = property(lambda self: self.root / "state")
    homes_dir = property(lambda self: self.root / "homes")
    templates_dir = property(lambda self: self.root / "templates")
    literature_dir = property(lambda self: self.root / "literature")
    events_path = property(lambda self: self.root / "state" / "events.jsonl")
    kit_dir = property(lambda self: (self.root / "kit") if (self.root / "kit" / "labkit").is_dir() else KIT)

    def home_ids(self):
        if not self.homes_dir.exists():
            return []
        return sorted(d.name for d in self.homes_dir.iterdir() if (d / "home.json").exists())

    def home(self, hid=None):
        ids = self.home_ids()
        hid = hid or os.environ.get("LAB_HOME") or self.config.get("default_home")
        if not hid:
            if len(ids) == 1:
                hid = ids[0]
            elif not ids:
                die("this lab has no home yet: `lab.py home new <id> --preset program --title ...`")
            else:
                die(f"which home? pass --home (homes: {', '.join(ids)})")
        if hid not in ids:
            die(f"no home {hid!r} (homes: {', '.join(ids) or 'none'})")
        return Home(self, hid)

    def homes(self):
        return [Home(self, h) for h in self.home_ids()]

    def event(self, home, kind, target, text, report=False, extra=None):
        c = caller()
        ev = {"t": iso(), "home": getattr(home, "id", home) or "", "kind": kind, "target": target or "",
              "by": c.agent, "role": c.role, "text": clean(text)[:400], "report": bool(report)}
        if c.host:
            ev["host"] = c.host
        if extra:
            ev.update(extra)
        append_jsonl(self.events_path, ev)
        return ev

    def events(self):
        return read_jsonl(self.events_path)


def find_lab(start=None, launcher=None):
    if os.environ.get("LAB_DIR"):
        root = Path(os.environ["LAB_DIR"]).expanduser().resolve()
        if not (root / "lab.json").exists():
            die(f"LAB_DIR={root} has no lab.json")
        return Lab(root)
    if launcher:
        here = Path(launcher).resolve().parent
        if (here / "lab.json").exists():
            return Lab(here)
    p = Path(start or os.getcwd()).resolve()
    for d in [p, *p.parents]:
        if (d / "lab" / "lab.json").exists():
            return Lab(d / "lab")
        if (d / "lab.json").exists() and (d / "homes").is_dir():
            return Lab(d)
    die("no lab found (looked for lab/lab.json from here upward). Create one: python3 <kit>/lab.py init <project>")


# ---------------------------------------------------------------- a home

class Home:
    def __init__(self, lab, hid):
        self.lab, self.id = lab, hid
        self.dir = lab.homes_dir / hid
        self._json = None
        self._settings = None

    def p(self, *parts):
        return self.dir.joinpath(*parts)

    home_json_path = property(lambda self: self.p("home.json"))
    home_md = property(lambda self: self.p("HOME.md"))
    narratives_dir = property(lambda self: self.p("narratives"))
    experiments_dir = property(lambda self: self.p("experiments"))
    reviews_dir = property(lambda self: self.p("reviews"))
    mail_dir = property(lambda self: self.p("mail"))
    leases_dir = property(lambda self: self.p("leases"))
    templates_dir = property(lambda self: self.p("templates"))
    hunches_path = property(lambda self: self.p("hunches.jsonl"))
    decisions_path = property(lambda self: self.p("decisions.jsonl"))
    directives_path = property(lambda self: self.p("directives.jsonl"))
    moves_path = property(lambda self: self.p("moves.jsonl"))
    judgements_path = property(lambda self: self.p("judgements.jsonl"))
    decider_path = property(lambda self: self.p("decider.jsonl"))
    connections_path = property(lambda self: self.p("connections.jsonl"))
    signal_actions_path = property(lambda self: self.p("signal_actions.jsonl"))
    knowledge_path = property(lambda self: self.p("knowledge.json"))
    state_dir = property(lambda self: self.lab.state / self.id)

    @property
    def json(self):
        if self._json is None:
            self._json = read_json(self.home_json_path, None) or die(f"{self.home_json_path} is missing")
        return self._json

    def save_json(self, data):
        self._json, self._settings = data, None
        write_json(self.home_json_path, data)

    @property
    def settings(self):
        if self._settings is None:
            self._settings = effective(self.json)
        return self._settings

    @property
    def title(self):
        return self.json.get("title") or self.id

    @property
    def objective_version(self):
        return int((self.json.get("objective") or {}).get("version") or 0)

    def event(self, kind, target, text, report=False, extra=None):
        return self.lab.event(self, kind, target, text, report=report, extra=extra)

    # experiments
    def exp_dirs(self):
        if not self.experiments_dir.exists():
            return []
        ds = [d for d in self.experiments_dir.iterdir() if d.is_dir() and EXP_RE.match(d.name)]
        return sorted(ds, key=lambda d: int(EXP_RE.match(d.name).group(1)[1:]))

    def exp_dir(self, eid, must=True):
        eid = norm_exp_id(eid)
        for d in self.exp_dirs():
            if EXP_RE.match(d.name).group(1) == eid:
                return d
        if must:
            die(f"no experiment {eid} in home {self.id}")
        return None

    def exp_ids(self):
        return [EXP_RE.match(d.name).group(1) for d in self.exp_dirs()]

    # narratives
    def narr_dirs(self):
        if not self.narratives_dir.exists():
            return []
        ds = [d for d in self.narratives_dir.iterdir() if d.is_dir() and NARR_RE.match(d.name)]
        return sorted(ds, key=lambda d: int(NARR_RE.match(d.name).group(1)[1:]))

    def narr_dir(self, nid, must=True):
        nid = norm_narr_id(nid)
        for d in self.narr_dirs():
            if NARR_RE.match(d.name).group(1) == nid:
                return d
        if must:
            die(f"no narrative {nid} in home {self.id}")
        return None


def norm_exp_id(eid):
    m = re.fullmatch(r"(?:[a-z0-9-]+/)?[Ee](\d+)", str(eid).strip())
    if not m:
        die(f"{eid!r} is not an experiment id (E031)")
    return f"E{int(m.group(1)):03d}"


def norm_narr_id(nid):
    m = re.fullmatch(r"(?:[a-z0-9-]+/)?[Nn](\d+)", str(nid).strip())
    if not m:
        die(f"{nid!r} is not a narrative id (N02)")
    return f"N{int(m.group(1)):02d}"


def split_claim(ref):
    m = re.fullmatch(r"(?:[a-z0-9-]+/)?[Nn](\d+)\.[Cc](\d+)", str(ref).strip())
    if not m:
        die(f"{ref!r} is not a claim id (N02.C3)")
    return f"N{int(m.group(1)):02d}", f"C{int(m.group(2))}"


def claim_ref(nid, cid):
    return f"{nid}.{cid}"


def mkdir_next(root, prefix, width, slug, existing_ids):
    """Take the next free id by creating its folder; two agents can never take the same number."""
    root.mkdir(parents=True, exist_ok=True)
    n = max([int(i[1:]) for i in existing_ids], default=0) + 1
    while True:
        xid = f"{prefix}{n:0{width}d}"
        d = root / f"{xid}-{slug}"
        if not any(x.name.startswith(xid + "-") for x in root.iterdir()):
            try:
                d.mkdir()
                return xid, d
            except FileExistsError:
                pass
        n += 1


# ---------------------------------------------------------------- leases: one writer per experiment or narrative

def lease_path(home, target):
    return home.leases_dir / f"{target}.json"


def lease_get(home, target):
    lease = read_json(lease_path(home, target), None)
    if lease:
        age = (now() - parse_time(lease.get("renewed") or lease.get("since"))).total_seconds() / 60
        lease["expired"] = age > float(lease.get("ttl_minutes", 60))
    return lease


def session_live(lab, session):
    """Whether the session holding a lease may still be working: a headless agent that is still running, or a session
    the heartbeat didn't start (someone's own Claude or Codex chat), which keeps its lease until it lapses."""
    rows = (read_json(lab.state / "agents.json", {}) or {}).get("agents", [])
    mine = [r for r in rows if str(r.get("session_id", "")).startswith(session)]
    return not mine or any(r.get("state") in ("running", "idle") for r in mine)


def lease_take(home, target, force=False, ttl=60, quiet=False):
    c = caller()
    with file_lock(lease_path(home, target)):
        cur = lease_get(home, target)
        twin = bool(cur and cur["agent"] == c.agent and cur.get("session") and c.session and cur["session"] != c.session
                    and session_live(home.lab, cur["session"]))  # the same role name, another session: two chats on one line
        if cur and not cur["expired"] and (cur["agent"] != c.agent or twin) and not force:
            die(f"{target} is leased to {cur['agent']}" + (f" in another session ({cur['session']})" if twin else "") +
                f" (renewed {cur.get('renewed')}); wait for it, or take it over with --force as the researcher")
        new = cur is None or cur.get("agent") != c.agent or cur.get("expired")
        lease = {"target": target, "agent": c.agent, "role": c.role, "session": c.session,
                 "since": cur["since"] if cur and not new else iso(), "renewed": iso(), "ttl_minutes": ttl}
        write_json(lease_path(home, target), lease)
    if new and not quiet:
        home.event("Lease", target, f"{c.agent} took the lease" + (" (forced)" if force else ""))
    return lease


def lease_release(home, target):
    c = caller()
    cur = lease_get(home, target)
    if cur and cur["agent"] == c.agent:
        lease_path(home, target).unlink()
        home.event("Lease", target, f"{c.agent} released the lease")
        return True
    return False


def guard_write(home, target, force=False):
    """Before writing an experiment or narrative: the caller holds its lease, or takes the free lease.

    The researcher writes without taking a lease, but is refused while an agent holds an active one, unless forced. So do
    the director and the decider: they write in passing (a title, a claim served), and a lease left behind would keep the runner out.
    """
    c = caller()
    cur = lease_get(home, target)
    if c.role in ("director", "decider"):
        if cur and not cur["expired"] and cur["agent"] != c.agent:
            die(f"{target} is leased to {cur['agent']}; mail them, or wait until they release it")
        return
    if c.is_researcher:
        if cur and not cur["expired"] and cur["agent"] != c.agent and not force:
            die(f"{target} is leased to {cur['agent']}; to write anyway, add --force (logged)")
        if force and cur and cur["agent"] != c.agent:
            lease_take(home, target, force=True)
        return
    lease_take(home, target, force=False)


# ---------------------------------------------------------------- templates

def template_dirs(home, name):
    return [home.templates_dir / name, home.lab.templates_dir / name, home.lab.kit_dir / "templates" / name]


def load_template(home, name):
    for d in template_dirs(home, name):
        t = read_json(d / "template.json", None)
        if t:
            t.setdefault("name", name)
            t["_dir"] = str(d)
            return t
    die(f"no template {name!r}; `lab.py template list` shows them")


def template_names(home):
    names = set()
    for root in (home.templates_dir, home.lab.templates_dir, home.lab.kit_dir / "templates"):
        if root.exists():
            names |= {d.name for d in root.iterdir() if (d / "template.json").exists()}
    return sorted(names)


# ---------------------------------------------------------------- experiments

def ladder_of(template):
    return [{"step": s.get("step", i), "question": s.get("question", ""), "cost": s.get("cost", ""),
             "go": s.get("go", ""), "approval": s.get("approval", ""), "outcome": "pending", "note": "", "at": ""}
            for i, s in enumerate(template.get("ladder", []))]


def new_card(home, eid, slug, title, template, narrative, pool, hunch, hunch_id):
    c = caller()
    ladder = ladder_of(template)
    return {
        "schema": SCHEMA, "id": eid, "home": home.id, "slug": slug, "title": clean(title), "template": template["name"],
        "narrative": narrative or "", "secondary": [], "serves": [], "pool": bool(pool), "explore_deadline": "",
        "hunch": clean(hunch), "hunch_id": hunch_id or "", "state": "idea", "verdict": "", "status": "", "latest": "",
        "next": "", "question": "", "why": "", "design": "", "kill": "", "kill_met": False, "new_angle": "",
        "next_test": "", "compute": "", "models": "", "code": [], "jobs": f"{home.id}-{eid}", "depends_on": [],
        "knowledge": [], "cites": [], "objective_version": home.objective_version, "design_fields": {}, "answers": {},
        "plain": {"one_line": "", "findings": [], "running": [], "limits": []}, "hypotheses": [], "ladder": ladder,
        "validity": {}, "contributors": [{"kind": "human" if c.role == "researcher" else "agent", "name": c.agent,
                                          "what": "created"}],
        "spent": {"gpu_hours": 0.0, "usd": 0.0}, "amendments": 0, "created": iso(), "registered": "", "done_at": "",
        "sessions": [s for s in [c.session] if s],
    }


def load_card(d):
    card = read_json(Path(d) / "card.json", None)
    if card is None:
        die(f"{d} has no card.json")
    return card


def save_card(home, d, card):
    from .pages import render_experiment_files  # pages imports model; import here to avoid a cycle
    c = caller()
    if c.session and c.session not in card.setdefault("sessions", []):
        card["sessions"].append(c.session)
    write_json(Path(d) / "card.json", {k: v for k, v in card.items() if not k.startswith("_")})
    render_experiment_files(home, Path(d), card)


def exp_log(home, d, kind, text, report=False, at=None):
    if kind not in LOG_KINDS:
        die(f"log kind must be one of {', '.join(LOG_KINDS)}")
    text = clean(text)
    if not text:
        die("empty log text")
    c = caller()
    when = (at or now()).strftime("%Y-%m-%d %H:%M")
    eid = EXP_RE.match(Path(d).name).group(1)
    path = Path(d) / "LOG.md"
    if not path.exists():
        write_text(path, f"# {eid} log\n\nAppend-only. One line per event, written by `lab.py log`.\n\n")
    append_line(path, f"- {when}Z · {kind} · {text} [by {c.agent}]")
    home.event(kind, eid, text, report=report)


def parse_log(d):
    events = []
    path = Path(d) / "LOG.md"
    if not path.exists():
        return events
    eid = EXP_RE.match(Path(d).name).group(1)
    for n, line in enumerate(path.read_text().splitlines(), 1):
        m = LOG_RE.match(line)
        if m:
            t, kind, text, by = m.groups()
            events.append({"id": f"{eid}-L{n:03d}", "time": t.replace(" ", "T") + ":00Z", "kind": kind, "text": text,
                           "by": by or ""})
    return events


def norm_hyp_id(hid):
    hid = str(hid).strip()
    if "." in hid:  # E031.H1
        hid = hid.split(".", 1)[1]
    m = re.fullmatch(r"[hH](\d+)([a-z]?)", hid)
    if not m:
        die(f"{hid!r} is not a hypothesis id (H1, H1b)")
    return f"H{int(m.group(1))}{m.group(2)}"


def find_hyp(card, hid):
    hid = norm_hyp_id(hid)
    return next((h for h in card.get("hypotheses", []) if h["id"] == hid), None), hid


# ---------------------------------------------------------------- facts

def facts_path(d):
    return Path(d) / "facts.json"


def load_facts(d):
    return read_json(facts_path(d), {}) or {}


def fact_current(facts, name):
    f = facts.get(name)
    return f["versions"][-1] if f and f.get("versions") else None


# ---------------------------------------------------------------- narratives

def new_narrative(home, nid, slug, title, thesis, why, kill, scope, one_line, parent=""):
    return {
        "schema": SCHEMA, "id": nid, "home": home.id, "slug": slug, "title": clean(title), "thesis": clean(thesis),
        "one_line": clean(one_line), "why": clean(why), "kill": clean(kill), "scope": clean(scope),
        "state": "seed", "created": iso(), "objective_version": home.objective_version,
        "budget": {"gpu_hours": 0, "agent_hours": 0, "until": "", "max_experiments": 0},
        "claims": [], "arc": [], "history": [{"time": iso(), "version": 1, "thesis": clean(thesis), "reason": "seeded"}],
        "state_history": [{"time": iso(), "state": "seed", "reason": "seeded", "by": caller().agent}],
        "parent": parent, "merged_into": "", "pinned": False, "rescored_version": home.objective_version,
    }


def load_narrative(d):
    n = read_json(Path(d) / "narrative.json", None)
    if n is None:
        die(f"{d} has no narrative.json")
    return n


def save_narrative(home, d, n):
    from .pages import render_narrative_files
    write_json(Path(d) / "narrative.json", n)
    render_narrative_files(home, Path(d), n)


def all_narratives(home):
    return [load_narrative(d) for d in home.narr_dirs()]


def all_cards(home):
    out = []
    for d in home.exp_dirs():
        card = load_card(d)
        card["_dir"] = str(d)
        out.append(card)
    return out


def find_claim(home, ref):
    nid, cid = split_claim(ref)
    d = home.narr_dir(nid)
    n = load_narrative(d)
    c = next((c for c in n["claims"] if c["id"] == cid), None)
    if not c:
        die(f"no claim {cid} in {nid}")
    return d, n, c


# ---------------------------------------------------------------- append-only streams folded into records

def fold(rows, key="id"):
    """Rows are creations and updates ({"id": X, "update": {...}}); return the current records in creation order."""
    recs, order = {}, []
    for r in rows:
        rid = r.get(key)
        if not rid:
            continue
        if "update" in r:
            if rid in recs:
                recs[rid].update(r["update"])
                recs[rid].setdefault("_updates", []).append({k: v for k, v in r.items() if k != "update"})
        else:
            recs[rid] = dict(r)
            order.append(rid)
    return [recs[i] for i in order]


def next_id(rows, prefix, width):
    nums = [int(r["id"][len(prefix):]) for r in rows if str(r.get("id", "")).startswith(prefix)
            and r["id"][len(prefix):].isdigit()]
    return f"{prefix}{max(nums, default=0) + 1:0{width}d}"


def stream_create(path, prefix, width, rec):
    """Append a new record with the next id, under the stream's lock."""
    from .util import file_lock as _lock
    with _lock(Path(str(path) + ".create")):
        rows = read_jsonl(path)
        rec = dict(rec)
        rec["id"] = next_id(rows, prefix, width)
        rec.setdefault("time", iso())
        rec.setdefault("by", caller().agent)
        append_jsonl(path, rec)
    return rec


def stream_update(path, rid, update, records=None):
    if records is not None and not any(r["id"] == rid for r in records):
        die(f"no {rid}")
    append_jsonl(path, {"id": rid, "update": update, "time": iso(), "by": caller().agent})


def hunches(home):
    return fold(read_jsonl(home.hunches_path))


def decisions(home):
    return fold(read_jsonl(home.decisions_path))


def directives(home):
    return fold(read_jsonl(home.directives_path))


def connections(home):
    return fold(read_jsonl(home.connections_path))


def moves(home):
    return read_jsonl(home.moves_path)


def active_directives(home):
    t = now()
    out = []
    for r in directives(home):
        if r.get("revoked"):
            continue
        exp = parse_time(r.get("expires"))
        if exp and exp < t:
            continue
        out.append(r)
    return out


# ---------------------------------------------------------------- knowledge

def load_knowledge(home):
    return read_json(home.knowledge_path, []) or []


def save_knowledge(home, entries):
    write_json(home.knowledge_path, entries)
    render_knowledge(home, entries)


def render_knowledge(home, entries):
    titles = {"holds": "What holds", "fails": "What failed (don't re-run without a new angle)",
              "open": "Open questions", "lesson": "Lessons about method and tooling"}
    out = ["# Knowledge", "",
           f"What the `{home.id}` home has learned, one entry per claim, each linked to its experiments. "
           "Generated from knowledge.json; change it with `lab.py know`, not by hand. Cite entries by id (K07).", ""]
    for kind in KNOW_KINDS:
        rows = [e for e in entries if e["kind"] == kind]
        out += [f"## {titles[kind]}", ""]
        if not rows:
            out.append("*None yet.*")
        for e in rows:
            exps = ", ".join(e.get("exps") or [])
            strength = f" **{e['strength']}.**" if e.get("strength") else ""
            out.append(f"- **{e['id']}** {e['claim']}{strength} {e.get('evidence', '')}".rstrip()
                       + (f" ({exps})" if exps else "") + f" *since {e.get('since', '')[:16]}*")
        out.append("")
    write_text(home.p("KNOWLEDGE.md"), "\n".join(out))


# ---------------------------------------------------------------- reviews (one JSONL per review)

def review_path(home, vid):
    return home.reviews_dir / f"{vid}.jsonl"


def load_review(home, vid):
    rows = read_jsonl(review_path(home, vid))
    if not rows:
        die(f"no review {vid}")
    rev = dict(rows[0])
    rev["points"], rev["answers"] = [], {}
    rnd, answered = 1, False  # a round: the critic's points, then the author's answers to every blocking one

    def settled():
        return answered and all(p["id"] in rev["answers"] for p in rev["points"] if p.get("blocking"))

    for r in rows[1:]:
        if "point" in r:
            if settled():
                rnd, answered = rnd + 1, False
            rev["points"].append(dict(r["point"], round=rnd))
        elif "answer" in r:
            answered = True
            rev["answers"].setdefault(r["answer"]["point"], []).append(r["answer"])
        elif "close" in r:
            rev["state"] = "closed"
            rev["verdict"] = r["close"]["verdict"]
            rev["why"] = r["close"].get("why", "")
            rev["closed"] = r.get("time", "")
            if r["close"].get("host"):
                rev["critic_host"], rev["work_host"] = r["close"]["host"], r["close"].get("work_host", "")
                rev["independent"] = (rev["critic_host"] != rev["work_host"]) if rev["work_host"] else None
    rev.setdefault("state", "open")
    rev["round"] = rnd + 1 if settled() else rnd  # the round a new point would belong to
    return rev


def review_waiting_on(rev):
    """Whose turn an open review is: the critic's until it has points and once every blocking one is answered, else the
    author's. "" when it is closed."""
    if rev.get("state") != "open":
        return ""
    return "author" if any(p.get("blocking") and p.get("id") not in (rev.get("answers") or {}) for p in rev.get("points") or []) \
        else "critic"


def blocking_rounds(home):
    """How many rounds of a review may raise blocking points (home setting review.blocking_rounds; 0: no limit)."""
    return int((home.settings.get("review") or {}).get("blocking_rounds") or 0)


def all_reviews(home):
    if not home.reviews_dir.exists():
        return []
    return [load_review(home, p.stem) for p in sorted(home.reviews_dir.glob("V*.jsonl"))]


# ---------------------------------------------------------------- mail

def mail_path(home, agent):
    return home.mail_dir / f"{agent}.jsonl"


def mailbox(home, agent):
    """An agent's messages, numbered from 1 in the order they came. A row with `done` answers one, so it isn't a message."""
    out, by_n = [], {}
    for r in read_jsonl(mail_path(home, agent)):
        if "done" in r:
            m = by_n.get(int(r["done"]))
            if m:
                m.update(state="done", reply=r.get("text", ""), done_at=r.get("time", ""))
            continue
        m = dict(r, n=len(out) + 1, state="open")
        by_n[m["n"]] = m
        out.append(m)
    return out
