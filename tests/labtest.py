"""Helpers for the kit's tests: a temporary lab, the `lab` command run in-process, and a lab at scale."""

from __future__ import annotations

import contextlib
import io
import os
import random
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
KIT = REPO / "skills" / "lab" / "kit"
sys.path.insert(0, str(KIT))

from labkit import cli  # noqa: E402
from labkit.model import Lab  # noqa: E402

ENV_KEYS = ("LAB_ROLE", "LAB_AGENT", "LAB_NOW", "LAB_HOME", "LAB_DIR", "LAB_APPROVED", "LAB_SESSION", "LAB_HOST",
            "CLAUDECODE", "CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID")  # the session running the tests must not leak in


class TempLab:
    """A lab in a temporary folder. `run(...)` is `lab.py ...` with an optional role and clock."""

    def __init__(self, preset="program", home="h", copy_kit=False):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "proj"
        self.root.mkdir()
        args = ["init", str(self.root), "--home-id", home, "--preset", preset, "--title", "Test home"]
        if not copy_kit:
            args.append("--no-copy")
        code, out, err = self.run(*args)
        assert code == 0, err
        self.lab_dir = self.root / "lab"
        self.home_id = home
        self.no_codex()

    def no_codex(self):
        """Tests never reach a real Codex: a test that wants one sets agents.codex to tests/fake_codex.py."""
        import json
        p = self.lab_dir / "lab.json"
        cfg = json.loads(p.read_text())
        cfg["agents"]["codex"] = False
        p.write_text(json.dumps(cfg, indent=1))

    def run(self, *args, role=None, agent=None, now=None, env=None):
        saved = {k: os.environ.get(k) for k in ENV_KEYS}
        for k in ENV_KEYS:
            os.environ.pop(k, None)
        if hasattr(self, "lab_dir"):
            os.environ["LAB_DIR"] = str(self.lab_dir)
        for k, v in (env or {}).items():  # e.g. LAB_HOST, or CODEX_THREAD_ID for a Codex chat
            os.environ[k] = v
        if role:
            os.environ["LAB_ROLE"] = role
            os.environ["LAB_AGENT"] = agent or role
        if now:
            os.environ["LAB_NOW"] = now
        out, err = io.StringIO(), io.StringIO()
        old_out = cli.OUT
        cli.OUT = out
        try:
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
                code = cli.main([str(a) for a in args])
        finally:
            cli.OUT = old_out
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        return code, out.getvalue(), err.getvalue()

    def ok(self, *args, **kw):
        code, out, err = self.run(*args, **kw)
        if code != 0:
            raise AssertionError(f"lab.py {' '.join(map(str, args))} failed: {err}{out}")
        return out

    def fails(self, *args, **kw):
        code, out, err = self.run(*args, **kw)
        if code == 0:
            raise AssertionError(f"lab.py {' '.join(map(str, args))} should have failed: {out}")
        return err

    @property
    def lab(self):
        return Lab(self.lab_dir)

    @property
    def home(self):
        return self.lab.home(self.home_id)

    def cleanup(self):
        self.tmp.cleanup()

    # ------------------------------------------------------------ common setups

    def narrative(self, slug="n", claims=2):
        self.ok("narr", "new", slug, "--title", "A narrative", "--thesis", "Something is true.", "--kill", "It isn't.")
        nid = sorted(d.name.split("-")[0] for d in self.home.narr_dirs())[-1]
        for i in range(claims):
            self.ok("claim", "add", nid, f"Claim number {i + 1} holds")
        return nid

    def designed(self, nid, slug="e", claims=("C1",), template="ab"):
        out = self.ok("new", slug, "--title", "Does it hold?", "--narrative", nid, "--template", template)
        eid = out.split()[0]
        for f, v in (("question", "Does it hold?"), ("why", "Because."), ("design", "Three arms."), ("kill", "Nothing moves."),
                     ("next", "Then more."), ("one_line", "Does it hold?")):
            self.ok("set", eid, f, v)
        from labkit.model import load_template
        for f in load_template(self.home, template).get("design_fields", []):
            self.ok("set", eid, f"design.{f}", "as designed")
        for q in load_template(self.home, template).get("questions", []):
            self.ok("set", eid, f"answers.{q['id']}", "monotone" if q.get("type") == "select" else "an answer")
        for c in claims:
            self.ok("hyp", "add", eid, f"It holds for {c}", "--claim", f"{nid}.{c}", "--prior", "0.5")
        self.ok("state", eid, "designed")
        return eid

    def review_pass(self, target, kind="design"):
        out = self.ok("review", "open", target, "--kind", kind)
        vid = out.split()[0]
        self.ok("review", "close", vid, "pass")
        return vid

    def registered(self, nid, slug="e", claims=("C1",), template="ab"):
        eid = self.designed(nid, slug, claims, template)
        self.review_pass(eid)
        self.ok("register", eid)
        return eid

    def pass_validity(self, eid, template="ab"):
        from labkit.model import load_template
        for v in load_template(self.home, template).get("validity", []):
            self.ok("validity", eid, v, "pass")

    def judged(self, eid, hyp="H1", status="holds", seeds=3, fact="effect", value=0.3, families="qwen"):
        self.ok("fact", eid, fact, value, "--ci", value - 0.1, value + 0.1, "--seeds", seeds, "--source", "results/x.json")
        self.ok("hyp", "set", eid, hyp, status, "--result", "+0.3", "--seeds", seeds, "--families", families, "--evidence", fact)


def big_lab(path, narratives=10, experiments=300, hyps=4, seed=0):
    """A lab at ten times the hackathon's scale, built through the kit's own functions (for compile and page tests)."""
    from labkit.actions import claim_add, create_experiment, file_hunch, narrative_create
    from labkit.experiments import fact, hyp_add, hyp_set, plain, register, set_field, validity, verdict
    from labkit.model import load_narrative
    from labkit.actions import set_exp_state
    from labkit.model import load_card
    rnd = random.Random(seed)
    os.environ.pop("LAB_ROLE", None)
    cli.main(["init", str(path), "--home-id", "big", "--preset", "program", "--title", "Ten times the hackathon", "--no-copy"])
    lab = Lab(Path(path) / "lab")
    os.environ["LAB_DIR"] = str(lab.root)
    home = lab.home("big")
    hj = home.json
    hj["review"] = {"design_required": False, "redteam_required": True}
    hj["limits"] = {"active_narratives": narratives, "running_per_narrative": 50, "hypotheses_per_experiment": hyps,
                    "hunches_per_narrative_per_day": 100}
    home.save_json(hj)
    home = lab.home("big")
    nids = []
    for i in range(narratives):
        nid, d, n = narrative_create(home, f"story-{i}", f"Story number {i}", f"Thesis {i} holds in small models.", "It matters.",
                                     "Nothing moves.", "Qwen 0.5B to 1.5B", f"Story {i} in one line.")
        for k in range(4):
            claim_add(home, d, load_narrative(d), f"Claim {k} of story {i} holds", "core" if k < 3 else "supporting")
        nids.append(nid)
    for e in range(experiments):
        nid = nids[e % narratives]
        eid, d, card = create_experiment(home, f"exp-{e}", f"Does experiment {e} hold?", "ab", narrative=nid)
        for f, v in (("question", "Does it hold?"), ("why", "Because."), ("design", "Three arms."), ("kill", "Nothing moves."),
                     ("next", "More."), ("one_line", f"Experiment {e} in one line.")):
            set_field(home, eid, f, v)
        for f in ("arms", "deciding_control", "held_constant", "primary_metric", "scorer", "unit_of_replication",
                  "interval_method", "validity_check"):
            set_field(home, eid, f"design.{f}", "as designed")
        set_field(home, eid, "answers.deciding_control", "length")
        for h in range(hyps):
            hyp_add(home, eid, f"Hypothesis {h} of {eid} holds", f"{nid}.C{1 + (h % 4)}", 0.5)
        card = load_card(d)
        set_exp_state(home, d, card, "designed")
        register(home, eid)
        r = rnd.random()
        if r < 0.7:
            for v in ("manipulation_took", "not_floor_or_ceiling", "scorer_matches_known_answers"):
                validity(home, eid, v, "pass")
            fact(home, eid, "effect", round(rnd.uniform(-0.2, 0.5), 3), ci=(0.0, 0.6), seeds=3, source="results/x.json")
            for h in range(hyps):
                hyp_set(home, eid, f"H{h + 1}", rnd.choice(["holds", "fails", "partial", "inconclusive"]), result="+0.2",
                        seeds=rnd.choice([1, 3]), families="qwen", evidence="effect")
            plain(home, eid, "finding", f"Experiment {e} found something.")
            plain(home, eid, "limit", "One family.")
            verdict(home, eid, rnd.choice(["GO", "NO-GO", "MIXED"]), latest=f"Experiment {e} finished.")
            card = load_card(d)
            set_exp_state(home, d, card, "done")
    for i in range(60):
        file_hunch(home, f"Hunch number {i} about something new {rnd.random()}", "researcher" if i % 5 == 0 else "gap",
                   narrative=nids[i % narratives])
    return lab
