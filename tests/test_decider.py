"""The decider: when it may answer for the researcher, what it never may, and how it caps dead ends."""

from __future__ import annotations

import json
import os
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from labtest import TempLab

from labkit.compiler import compile_home
from labkit.decider import due, judgements, presence
from labkit.model import decisions, load_card, load_narrative, mailbox

FAKE_CLAUDE = Path(__file__).resolve().parent / "fake_claude.py"
GOOD = ("--progress", "moving: the first step separated the arms", "--soundness", "solid: the twin arm controls for tokens",
        "--relevance", "high: a reader would change practice")


def later(minutes):
    return (datetime.now(timezone.utc) + timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")


class DeciderBase(unittest.TestCase):
    preset = "program"

    def setUp(self):
        self.t = TempLab(self.preset)
        self.saved = {k: os.environ.get(k) for k in ("CLAUDE_CONFIG_DIR", "FAKE_TOUCH", "FAKE_SLEEP", "LAB_NOW")}
        os.environ["CLAUDE_CONFIG_DIR"] = str(Path(self.t.lab_dir).parent / "claude")

    def tearDown(self):
        for k, v in self.saved.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
        self.t.cleanup()

    def ask(self, *extra, level="L0", options=("Yes", "No")):
        self.t.ok("ask", "--title", "Do it?", "--why", "It waits on this.", *sum((["--option", o] for o in options), []),
                  "--recommend", "A", "--level", level, *extra, role="director", agent="director-h")
        return decisions(self.t.home)[-1]["id"]

    def decision(self, did):
        return next(d for d in decisions(self.t.home) if d["id"] == did)

    def decide(self, *args, now=None, **kw):
        return self.t.ok("decide", *args, role="decider", agent="decider-h", now=now or later(90), **kw)

    def refused(self, *args, now=None):
        return self.t.fails(*args, role="decider", agent="decider-h", now=now or later(90))

    def active(self):
        nid = self.t.narrative()
        self.t.ok("narr", "state", nid, "active", "go")
        return nid


class TestAnswers(DeciderBase):
    def test_it_answers_only_when_the_researcher_has_not(self):
        did = self.ask()
        self.assertIn("the researcher has until", self.refused("decide", did, "A", "it is the cheaper first test", now=later(10)))
        self.assertIn("say why", self.refused("decide", did, "A", "ok"))
        self.decide(did, "A", "it is the cheaper first test")
        d = self.decision(did)
        self.assertEqual((d["state"], d["answer"]["key"], d["answer"]["by"]), ("decided", "A", "decider-h"))

    def test_away_lets_it_answer_at_once_until_they_are_back(self):
        one, two = self.ask(), self.ask()
        self.t.ok("decider", "away")
        self.assertTrue(presence(self.t.home)["away"])
        self.decide(one, "A", "it is the cheaper first test", now=later(1))
        self.t.ok("hunch", "I'm back and here is a hunch", now=later(2))
        self.assertIn("the researcher has until", self.refused("decide", two, "A", "it is the cheaper first test", now=later(3)))

    def test_agents_do_not_count_as_the_researcher(self):
        self.ask()
        before = presence(self.t.home)["last"]
        self.t.ok("mail", "runner-E001", "hello", role="director", agent="director-h", now=later(30))
        self.assertEqual(presence(self.t.home)["last"], before)

    def test_no_other_agent_answers(self):
        did = self.ask()
        for role in ("director", "runner", "critic", "scout", "steward", "writer"):
            self.assertTrue(self.t.fails("decide", did, "A", "because I would like to", role=role, now=later(90)))
        self.assertEqual(self.decision(did)["state"], "open")

    def test_a_kept_decision_waits_for_the_researcher(self):
        did = self.ask("--default", "A", "--action", "budget.extend", level="L1")
        self.t.ok("decisions", did, "--keep")
        self.assertIn("isn't yours", self.refused("decide", did, "A", "it is the cheaper first test"))
        self.t.ok("tick", now=later(60 * 24 * 3))
        self.assertEqual(self.decision(did)["state"], "open")  # not by its default either: they said they would answer
        self.t.ok("decide", did, "B", "my call")
        self.assertEqual(self.decision(did)["state"], "answered")

    def test_it_does_not_answer_its_own_question(self):
        self.t.ok("ask", "--title", "May I?", "--why", "I would like to.", "--option", "Yes", "--option", "No", "--recommend", "A",
                  "--level", "L0", role="decider", agent="decider-h")
        did = decisions(self.t.home)[-1]["id"]
        self.assertIn("isn't yours", self.refused("decide", did, "A", "I said I would like to"))

    def test_what_stays_the_researchers(self):
        t, nid = self.t, self.active()
        t.ok("narr", "set", nid, "budget.gpu_hours", "10")
        t.ok("hunch", "My own hunch about it")
        hid = compile_home(t.home)["inbox"][0]["id"]
        for apply in ("objective set --goal X", "policy set narrative.drop L3", "config agents.usd_per_day 500", "directive add \"do it\"",
                      f"paper approve {nid}", "compute release J1", f"claim override {nid}.C1 supported --why yes", f"hunch reject {hid} --why no", f"narr set {nid} budget.gpu_hours 13"):
            did = self.ask(options=(f"Yes::{apply}", "No"))
            self.assertIn("isn't yours", self.refused("decide", did, "A", "it would move the lab along"), apply)
            self.assertEqual(self.decision(did)["state"], "open", apply)
        for action in ("compute.exceed", "external.send", "narrative.complete", "hunch.retire"):
            did = self.ask("--action", action)
            self.assertIn("isn't yours", self.refused("decide", did, "A", "it would move the lab along"), action)
        for cmd in (("objective", "set", "--goal", "X"), ("policy", "set", "narrative.drop", "L3"), ("config", "agents.usd_per_day", "500"),
                    ("directive", "add", "do it", "--source", "x"), ("paper", "approve", nid), ("decider", "away"), ("decider", "off"),
                    ("decider", "ok"), ("spawn", "runner", "E001"), ("home", "set", "h", "--key", "budget.gpu_hours_per_week", "--value", "9000"),
                    ("home", "set", "h", "--key", "decider.after_minutes", "--value", "0"), ("hunch", "reject", hid, "--why", "no")):
            self.assertTrue(self.refused(*cmd), cmd)
        self.assertEqual(t.home.settings["decider"]["after_minutes"], 60)

    def test_run_slots_are_its_to_raise_within_bounds(self):
        t = self.t
        key = "limits.running_per_narrative"
        self.assertIn("the researcher is here", self.refused("home", "set", "h", "--key", key, "--value", "3", now=later(5)))
        self.assertIn("further is the researcher's", self.refused("home", "set", "h", "--key", key, "--value", "50"))
        t.ok("home", "set", "h", "--key", key, "--value", "3", role="decider", agent="decider-h", now=later(90))
        self.assertEqual(t.home.settings["limits"]["running_per_narrative"], 3)
        did = self.ask(options=(f"Four::home set h --key {key} --value 4", "Leave it"))
        self.decide(did, "A", "two of the three only wait for a run")
        self.assertEqual(t.home.settings["limits"]["running_per_narrative"], 4)
        self.assertIn("only", t.fails("ask", "--title", "More?", "--why", "Why not.", "--option", "Yes::home set h --key decider.on --value false",
                                      "--option", "No", "--recommend", "A", "--level", "L0", role="director"))

    def test_gated_moves_are_its_own_while_the_researcher_is_away(self):
        t, nid = self.t, self.active()
        t.ok("narr", "set", nid, "budget.gpu_hours", "10")
        out = t.ok("narr", "narrow", nid, "--thesis", "Something smaller is true.", "--why", "C2 fell", role="decider", agent="decider-h", now=later(5))
        self.assertIn("asked the researcher", out)  # they are here: it asks
        t.ok("narr", "narrow", nid, "--thesis", "Something smaller is true.", "--why", "C2 fell", role="decider", agent="decider-h", now=later(90))
        self.assertEqual(load_narrative(t.home.narr_dir(nid))["thesis"], "Something smaller is true.")
        t.ok("narr", "set", nid, "budget.gpu_hours", "12", role="decider", agent="decider-h", now=later(90))
        self.assertIn("already raised", self.refused("narr", "set", nid, "budget.gpu_hours", "14"))

    def test_the_researcher_overrules(self):
        t, nid = self.t, self.active()
        eid = t.registered(nid)
        did = self.ask("--blocks", eid)
        self.decide(did, "A", "it is the cheaper first test")
        calls = compile_home(t.home)["decider"]["calls"]
        self.assertEqual([(c["id"], c["chose"]) for c in calls], [(did, "A")])
        self.assertIn("already stands", t.fails("decide", did, "A"))
        t.ok("decide", did, "B", "I know something you don't")
        d = self.decision(did)
        self.assertEqual((d["state"], d["answer"]["key"], d["overruled"]["key"], d["overruled"]["how"]), ("answered", "B", "A", "decided"))
        s = compile_home(t.home)
        self.assertEqual(s["decider"]["calls"], [])
        self.assertEqual((s["trust"]["decisions_decided"], s["trust"]["decided_overruled"]), (1, 1))
        self.assertIn("overruled by the researcher", (Path(t.home.exp_dir(eid)) / "LOG.md").read_text())

    def test_clearing_what_it_did(self):
        did = self.ask()
        self.decide(did, "A", "it is the cheaper first test")
        self.t.ok("decider", "ok", now=later(91))
        self.assertEqual(compile_home(self.t.home)["decider"]["calls"], [])
        self.assertEqual(self.decision(did)["state"], "decided")


class TestCareful(DeciderBase):
    preset = "careful"

    def test_it_is_off_where_the_lab_must_ask(self):
        did = self.ask()
        self.assertIn("off in this home", self.refused("decide", did, "A", "it is the cheaper first test"))
        self.t.ok("decider", "on")
        self.decide(did, "A", "it is the cheaper first test")


class TestJudgements(DeciderBase):
    def judge(self, target, marks=GOOD, move="continue", nxt="step 1 moves C1", now=None, **kw):
        args = ["judge", target, *marks, "--move", move, "--why", "the marks above"] + (["--next", nxt] if nxt else [])
        return self.t.run(*args, role="decider", agent="decider-h", now=now, **kw)

    def bad(self, code_out_err):
        self.assertNotEqual(code_out_err[0], 0, code_out_err[1])
        return code_out_err[2]

    def test_a_judgement_needs_reasons_and_something_to_check_next_time(self):
        eid = self.t.registered(self.active())
        self.assertIn("soundness is one of", self.bad(self.judge(eid, ("--progress", "moving: it did move", "--soundness", "fine: it is ok to me", "--relevance", "high: people would care"))))
        self.assertIn("say what shows it", self.bad(self.judge(eid, ("--progress", "moving", "--soundness", "solid: twin arm controls tokens", "--relevance", "high: people would care"))))
        self.assertIn("next look", self.bad(self.judge(eid, nxt="")))
        self.assertIn("nothing holds", self.bad(self.judge(eid, ("--progress", "waiting: for the researcher to run", *GOOD[2:]))))
        self.assertEqual(self.judge(eid)[0], 0)
        self.assertTrue(self.t.fails("judge", eid, *GOOD, "--move", "continue", "--why", "x", "--next", "y", role="steward"))
        self.assertIn("judging a line is the decider's", self.t.fails("judge", eid, *GOOD, "--move", "continue", "--why", "x", "--next", "y", role="director"))

    def test_dead_ends_are_capped(self):
        t, nid = self.t, self.active()
        eid = t.registered(nid)
        weak = ("--progress", "stuck: step 0 told us nothing new", *GOOD[2:])
        self.assertIn("can't just continue", self.bad(self.judge(eid, weak)))
        self.assertEqual(self.judge(eid, weak, "repair")[0], 0)
        self.assertEqual(self.judge(eid, weak, "repair")[0], 0)  # the same evidence again: not a second strike
        self.assertEqual(judgements(t.home)[-1]["strikes"], 1)
        t.ok("fact", eid, "effect", "0.0", "--ci", "-0.1", "0.1", "--seeds", "3", "--source", "r.json")
        err = self.bad(self.judge(eid, weak, "sharpen"))
        self.assertIn("number 2 in a row", err)
        self.assertIn("park or drop", err)
        self.assertNotIn("narrow", err)  # a narrative's move
        code, out, _ = self.judge(eid, weak, "drop", nxt="")
        self.assertEqual(code, 0)
        self.assertIn(f"lab.py drop {eid}", out)
        s = compile_home(t.home)
        self.assertEqual([x["id"] for x in due(t.home, s)["follow"]], [eid])  # judged, not yet dropped
        t.ok("drop", eid, "--why", "flat twice", "--next", "a sharper test", role="decider", agent="decider-h")
        self.assertEqual(due(t.home, compile_home(t.home))["follow"], [])
        self.assertEqual([c["move"] for c in compile_home(t.home)["decider"]["calls"]], ["drop"])

    def test_a_line_ends_only_on_a_judgement_and_can_come_back(self):
        t, nid = self.t, self.active()
        eid = t.registered(nid)
        drop = ("narr", "state", nid, "dropped", "--why", "nobody would care")
        self.assertIn("judge N01 first", self.refused(*drop))
        self.assertIn(f"judge {eid} first", self.refused("drop", eid, "--why", "flat", "--next", "sharper"))
        self.judge(nid, (*GOOD[:4], "--relevance", "low: nobody would change anything"), "drop", nxt="", now=later(90))
        t.ok(*drop, role="decider", agent="decider-h", now=later(90))
        self.assertEqual(load_card(Path(t.home.exp_dir(eid)))["state"], "dropped")
        t.ok("judge", nid, "--overrule", "I do", now=later(95))
        self.assertIn("lab.py revive N01", mailbox(t.home, "director-h")[-1]["text"])
        self.assertTrue(t.fails("revive", nid, "please", role="runner"))
        self.assertIn(f"N01 is back, with {eid}", t.ok("revive", nid, "the researcher wants it", role="director", agent="director-h", now=later(96)))
        self.assertEqual(load_card(Path(t.home.exp_dir(eid)))["state"], "registered")
        t.ok("drop", eid, "--why", "flat", "--next", "sharper", role="director", agent="director-h", now=later(97))
        self.assertEqual(load_card(Path(t.home.exp_dir(eid)))["hypotheses"][0]["status"], "dropped")
        t.ok("revive", eid, "not flat after all", role="director", agent="director-h", now=later(98))
        card = load_card(Path(t.home.exp_dir(eid)))
        self.assertEqual((card["state"], card["hypotheses"][0]["status"]), ("registered", "registered"))
        t.ok("step", eid, "0", "--start", now=later(99))

    def test_a_good_judgement_clears_the_count(self):
        t = self.t
        eid = t.registered(self.active())
        self.judge(eid, (*GOOD[:4], "--relevance", "low: nobody would change anything"), "sharpen")
        t.ok("fact", eid, "effect", "0.4", "--ci", "0.3", "0.5", "--seeds", "3", "--source", "r.json")
        self.judge(eid)
        self.assertEqual(judgements(t.home)[-1]["strikes"], 0)

    def test_lines_are_judged_when_their_evidence_changes(self):
        t, nid = self.t, self.active()
        ids = lambda **kw: [x["id"] for x in due(t.home, compile_home(t.home))["judge"]]
        t.ok("new", "raw", "--title", "Not designed yet?", "--narrative", nid)
        self.assertEqual(ids(), [])  # nothing designed: nothing to judge
        eid = t.registered(nid)
        self.assertEqual(ids(), [nid, eid])
        self.judge(nid), self.judge(eid)
        self.assertEqual(ids(), [])
        t.ok("log", eid, "Note", "just talking")
        self.assertEqual(ids(), [])  # words aren't evidence
        t.ok("fact", eid, "effect", "0.4", "--ci", "0.3", "0.5", "--seeds", "3", "--source", "r.json")
        self.assertEqual(ids(), [nid, eid])

    def test_the_researcher_disagrees(self):
        t = self.t
        eid = t.registered(self.active())
        self.judge(eid, (*GOOD[:4], "--relevance", "low: nobody would change anything"), "park", nxt="")
        self.assertTrue(t.fails("judge", eid, "--overrule", "no", role="decider"))
        t.ok("judge", eid, "--overrule", "it decides the next grant")
        self.assertIn("it decides the next grant", mailbox(t.home, "director-h")[-1]["text"])
        d = due(t.home, compile_home(t.home))
        self.assertEqual((d["follow"], [x["id"] for x in d["judge"] if x["id"] == eid]), ([], []))  # not judged again until something changes

    def test_the_page_shows_what_it_did(self):
        import shutil, subprocess
        if not shutil.which("node"):
            self.skipTest("node not installed")
        t, nid = self.t, self.active()
        eid = t.registered(nid)
        self.decide(self.ask("--blocks", eid), "A", "it is the cheaper <b>first</b> test")
        self.judge(nid), self.judge(eid, move="park", nxt="")
        t.ok("decisions", self.ask(), "--keep")
        compile_home(t.home)
        ui = Path(__file__).resolve().parent.parent / "skills" / "lab" / "kit" / "ui" / "views.js"
        js = (f"const V=require({json.dumps(str(ui))}),s=JSON.parse(require('fs').readFileSync({json.dumps(str(t.home.state_dir / 'compiled.json'))}));"
              f"const live={{live:true}};process.stdout.write(V.home(s,live)+'@@'+V.inbox(s,live)+'@@'+V.narrative(s,'{nid}',live)+'@@'+V.home(s,{{}}))")
        r = subprocess.run(["node", "-e", js], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        home, inbox, narr, quiet = r.stdout.split("@@")
        for page in (home, inbox):
            self.assertIn("Decided while you were away (2)", page)
            self.assertIn("B instead", page)
            self.assertIn("the cheaper &lt;b&gt;first&lt;/b&gt; test", page)
            self.assertIn("Only you can answer this", page)
        self.assertIn("Worth pursuing?", narr)
        self.assertIn("the twin arm controls for tokens", narr)
        self.assertNotIn("B instead", quiet)  # a page that can't act has no buttons

    def test_snapshots_leave_judgements_out(self):
        from labkit.server import trim_state
        t = self.t
        eid = t.registered(self.active())
        self.judge(eid)
        self.ask()
        s = trim_state(t.lab, compile_home(t.home), "home")
        self.assertNotIn("decider", s)
        self.assertNotIn("the twin arm controls", json.dumps(s))


class TestHeartbeatStartsIt(DeciderBase):
    def setUp(self):
        super().setUp()
        p = self.t.lab_dir / "lab.json"
        cfg = json.loads(p.read_text())
        cfg.setdefault("agents", {})["claude"] = str(FAKE_CLAUDE)
        cfg.setdefault("run", {}).update(director=False, runners=False, critics=False)
        p.write_text(json.dumps(cfg))

    def beat(self, minutes=0):
        import time
        from labkit.ops import _alive, _load_agents
        out = self.t.ok("run", "--once", now=later(minutes) if minutes else None)
        for _ in range(100):
            if not any(_alive(r.get("pid")) for r in _load_agents(self.t.lab)):
                return out
            time.sleep(0.1)
        self.fail("the fake agents didn't exit")

    def test_it_starts_when_a_decision_becomes_its_to_answer(self):
        did = self.ask()
        self.assertNotIn("decider-h", self.beat())
        self.assertIn(f"started decider-h ({did} waits for an answer)", self.beat(61))

    def test_it_starts_at_once_when_the_researcher_is_away(self):
        did = self.ask()
        self.t.ok("decider", "away")
        self.assertIn(f"started decider-h ({did} waits for an answer)", self.beat())

    def test_it_judges_hourly_and_stays_off_when_told(self):
        eid = self.t.registered(self.active())
        self.t.ok("decider", "off")
        self.assertNotIn("decider-h", self.beat())
        self.t.ok("decider", "on")
        self.assertIn(f"N01, {eid} to judge", self.beat())
        self.assertNotIn("started decider-h", self.beat(30))
        self.assertIn("started decider-h", self.beat(130))

    def test_mail_starts_it(self):
        self.assertNotIn("decider-h", self.beat())
        self.t.ok("mail", "decider-h", "E001 already has a twin", role="director", agent="director-h")
        self.assertIn("1 message to read", self.beat())

    def test_with_everything_waiting_on_the_researcher_it_looks_for_other_work(self):
        t = self.t
        nid = self.active()
        eid = t.registered(nid)
        t.ok("step", eid, "0", "--start")
        (Path(t.home.exp_dir(eid)) / "RUN-step0.md").write_text("# Run\n\nPlease run this.\n")
        waiting = ("--progress", "waiting: step 0 is the researcher's to run", *GOOD[2:])
        for x in (nid, eid):
            t.ok("judge", x, *waiting, "--move", "continue", "--why", "it is ready", "--next", "step 0 is back", role="decider", agent="decider-h")
        self.assertIn("the whole lab waits on the researcher", self.beat())
        self.assertNotIn("decider-h", self.beat(60))
        self.assertIn("the whole lab waits on the researcher", self.beat(60 * 7))
        t.ok("decider", "order", eid, "--why", "it decides C1", role="decider", agent="decider-h")
        self.assertEqual(compile_home(t.home)["decider"]["order"]["order"], [eid])


if __name__ == "__main__":
    unittest.main()
