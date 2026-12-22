"""The kit's rules, command by command. Run: python3 -m unittest discover -s tests"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path

from labtest import KIT, REPO, TempLab, big_lab

from labkit.model import all_cards, decisions, hunches, load_card, load_narrative
from labkit.compiler import compile_home


class Base(unittest.TestCase):
    preset = "program"

    def setUp(self):
        self.t = TempLab(self.preset)

    def tearDown(self):
        self.t.cleanup()


class TestSetup(Base):
    def test_objective_is_versioned_and_researcher_only(self):
        t = self.t
        t.ok("objective", "set", "--goal", "Find out whether it holds.", "--bar", "Three seeds.", "--why", "first")
        t.ok("objective", "set", "--goal", "Find out whether it holds at scale.")
        self.assertEqual(t.home.objective_version, 2)
        self.assertIn("Find out whether it holds at scale.", (t.home.home_md).read_text())
        err = t.fails("objective", "set", "--goal", "Something else.", role="director")
        self.assertIn("researcher", err)

    def test_policy_locks(self):
        t = self.t
        self.assertIn("researcher", t.fails("policy", "set", "hunch.adopt", "L3", role="director"))
        self.assertIn("locked at L0", t.fails("policy", "set", "narrative.complete", "L2"))
        t.ok("policy", "set", "hunch.adopt", "L1")
        self.assertEqual(t.home.settings["policy"]["hunch.adopt"], "L1")

    def test_templates_ship_complete(self):
        names = sorted(p.name for p in (KIT / "templates").iterdir() if (p / "template.json").exists())
        self.assertEqual(len(names), 16)
        for n in names:
            tj = json.loads((KIT / "templates" / n / "template.json").read_text())
            self.assertTrue(tj["ladder"] and tj["summary"] and tj["when"], n)
            self.assertTrue((KIT / "templates" / n / "GUIDE.md").read_text().strip(), n)


class TestExperiments(Base):
    def test_no_orphans_and_pool_only(self):
        t = self.t
        self.assertIn("narrative", t.fails("new", "x", "--title", "Does it hold?"))
        self.assertIn("pool", t.fails("new", "x", "--title", "Is it worth it?", "--template", "pilot", "--narrative",
                                      t.narrative()))
        t.ok("new", "x", "--title", "Is it worth it?", "--template", "pilot", "--pool")
        card = load_card(t.home.exp_dir("E001"))
        self.assertTrue(card["pool"] and card["explore_deadline"])

    def test_word_budget_refusal_says_by_how_much(self):
        t = self.t
        nid = t.narrative()
        err = t.fails("new", "x", "--title", " ".join(["word"] * 20), "--narrative", nid)
        self.assertIn("Shorten it by 5", err)

    def test_a_tenth_over_a_limit_is_let_through(self):
        t = self.t
        nid = t.narrative()
        t.ok("new", "x", "--title", " ".join(["word"] * 17), "--narrative", nid)  # 15, and 2 over
        t.fails("new", "y", "--title", " ".join(["word"] * 18), "--narrative", nid)

    def test_template_and_steps_change_until_registration(self):
        t = self.t
        nid = t.narrative()
        eid = t.designed(nid)
        t.ok("set", eid, "design.primary_metric", "the metric it keeps")
        t.ok("set", eid, "template", "probe", role="runner", agent=f"runner-{eid}")
        card = load_card(t.home.exp_dir(eid))
        self.assertEqual((card["template"], card["state"]), ("probe", "idea"))  # probe fields to fill first
        self.assertEqual(card["design_fields"], {"primary_metric": "the metric it keeps"})
        self.assertEqual(card["ladder"][0]["question"], "Does the probe beat its control on one layer?")
        log = (t.home.exp_dir(eid) / "LOG.md").read_text()
        self.assertIn("Template changed from ab to probe", log)
        self.assertIn("as designed", log)  # the fields it lost are in the log
        self.assertIn("already uses", t.fails("set", eid, "template", "probe", "--force"))
        t.ok("set", eid, "step.1.go", "above every clean model", "--force")
        self.assertIn("no step 9", t.fails("set", eid, "step.9.go", "x", "--force"))
        e2 = t.designed(nid, "e2")
        t.review_pass(e2)
        self.assertIn("ask the director", t.fails("set", e2, "template", "dose", role="runner", agent=f"runner-{e2}"))
        t.ok("lease", e2, "--release", role="runner", agent=f"runner-{e2}")
        t.ok("register", e2)
        self.assertIn("new experiment", t.fails("set", e2, "template", "dose"))
        self.assertIn("frozen", t.fails("set", e2, "step.1.go", "easier"))

    def test_fifth_hypothesis_is_refused(self):
        t = self.t
        nid = t.narrative()
        eid = t.designed(nid, claims=("C1", "C2", "C1", "C2"))
        self.assertIn("Split", t.fails("hyp", "add", eid, "a fifth", "--claim", f"{nid}.C1", "--prior", "0.5"))

    def test_registration_needs_design_review_and_freezes(self):
        t = self.t
        nid = t.narrative()
        eid = t.designed(nid)
        self.assertIn("design review", t.fails("register", eid))
        t.review_pass(eid)
        t.ok("register", eid)
        pre = json.loads((t.home.exp_dir(eid) / "PREREG.json").read_text())
        self.assertEqual(pre["hypotheses"][0]["claim"], f"{nid}.C1")
        self.assertIn("frozen", t.fails("set", eid, "question", "Something else?"))
        self.assertEqual(load_narrative(t.home.narr_dir(nid))["state"], "active")

    def test_full_flow_supports_a_claim(self):
        t = self.t
        nid = t.narrative()
        eid = t.registered(nid, claims=("C1", "C2"))
        t.ok("step", eid, "0", "--start", role="runner", agent=f"runner-{eid}")
        t.ok("step", eid, "0", "pass", role="runner", agent=f"runner-{eid}")
        t.ok("lease", eid, "--release", role="runner", agent=f"runner-{eid}")
        t.pass_validity(eid)
        t.judged(eid, "H1")
        t.judged(eid, "H2", fact="effect2")
        self.assertIn("verdict", t.fails("state", eid, "done"))
        t.ok("plain", eid, "finding", "It holds.")
        t.ok("plain", eid, "limit", "One family.")
        t.ok("verdict", eid, "GO", "It holds on three seeds.")
        t.ok("state", eid, "done")
        s = compile_home(t.home)
        n = s["narratives"][0]
        self.assertEqual([c["status"] for c in n["claims"]], ["supported", "supported"])
        self.assertEqual(n["stage"], "converging")  # every core claim holds, but the red team hasn't passed it
        t.review_pass(nid, "thesis")
        self.assertEqual(compile_home(t.home)["narratives"][0]["stage"], "standing")

    def test_strength_bar_makes_weak_evidence(self):
        t = self.t
        nid = t.narrative()
        eid = t.registered(nid)
        t.pass_validity(eid)
        t.judged(eid, "H1", seeds=1)
        c = compile_home(t.home)["narratives"][0]["claims"][0]
        self.assertEqual(c["status"], "weak")
        self.assertIn("1 of 3 seeds", c["evidence"][0]["short"])

    def test_contested_when_strong_evidence_disagrees(self):
        t = self.t
        nid = t.narrative()
        a = t.registered(nid, "a")
        b = t.registered(nid, "b")
        for e, st in ((a, "holds"), (b, "fails")):
            t.pass_validity(e)
            t.judged(e, "H1", status=st)
        self.assertEqual(compile_home(t.home)["narratives"][0]["claims"][0]["status"], "contested")

    def test_post_hoc_judgment_is_marked(self):
        t = self.t
        nid = t.narrative()
        eid = t.designed(nid)
        t.ok("fact", eid, "effect", "0.3", "--source", "x.json")
        t.ok("hyp", "set", eid, "H1", "holds", "--evidence", "effect", "--seeds", "3")
        self.assertTrue(load_card(t.home.exp_dir(eid))["hypotheses"][0]["post_hoc"])

    def test_validity_failure_forces_inconclusive(self):
        t = self.t
        nid = t.narrative()
        eid = t.registered(nid)
        t.ok("validity", eid, "manipulation_took", "fail")
        t.judged(eid, "H1")
        self.assertIn("INCONCLUSIVE", t.fails("verdict", eid, "GO"))
        t.ok("verdict", eid, "INCONCLUSIVE")

    def test_steelman_guard_on_drop(self):
        t = self.t
        nid = t.narrative()
        t.ok("new", "x", "--title", "Does it hold?", "--narrative", nid, "--hunch", "the researcher's hunch")
        self.assertIn("sharper test", t.fails("drop", "E001", "--why", "It didn't move."))
        t.ok("drop", "E001", "--why", "It didn't move.", "--next", "Test the other consequence.")
        h = hunches(t.home)[-1]
        self.assertEqual((h["source"], h["parents"][0]), ("dead-end", "E001"))

    def test_leases(self):
        t = self.t
        nid = t.narrative()
        t.ok("new", "x", "--title", "Does it hold?", "--narrative", nid)
        t.ok("lease", "E001", role="runner", agent="runner-a")
        self.assertIn("leased to runner-a", t.fails("set", "E001", "why", "x", role="runner", agent="runner-b"))
        self.assertIn("--force", t.fails("set", "E001", "why", "x"))
        t.ok("set", "E001", "why", "x", "--force")

    def test_run_slot_limit(self):
        t = self.t
        nid = t.narrative()
        es = [t.registered(nid, f"e{i}") for i in range(3)]
        t.ok("step", es[0], "0", "--start")
        t.ok("step", es[1], "0", "--start")
        self.assertIn("already runs", t.fails("step", es[2], "0", "--start"))


class TestSupervision(Base):
    def test_l1_decision_defaults_on_timeout(self):
        t = self.t
        nid = t.narrative()
        t.registered(nid)
        out = t.ok("narr", "narrow", nid, "--thesis", "Something narrower is true.", "--cut", "C2", "--why", "C2 failed",
                   role="director")
        self.assertIn("D001", out)
        d = decisions(t.home)[0]
        self.assertEqual((d["level"], d["default"]), ("L1", "A"))
        t.ok("tick", now="2099-01-01T00:00:00Z")
        n = load_narrative(t.home.narr_dir(nid))
        self.assertEqual(n["thesis"], "Something narrower is true.")
        self.assertEqual(decisions(t.home)[0]["state"], "defaulted")

    def test_researcher_answer_applies_option(self):
        t = self.t
        nid = t.narrative()
        t.ok("narr", "narrow", nid, "--thesis", "Narrower.", "--why", "scope", role="director")
        self.assertIn("researcher", t.fails("decide", "D001", "A", role="director"))
        t.ok("decide", "D001", "B", "not yet")
        t.ok("tick", now="2099-01-01T00:00:00Z")
        self.assertEqual(load_narrative(t.home.narr_dir(nid))["thesis"], "Something is true.")

    def test_attention_cap(self):
        t = self.t
        for i in range(9):
            t.ok("ask", "--title", f"Question {i}?", "--why", "why", "--option", "Yes", "--option", "No", "--recommend", "A",
                 "--default", "A", role="director")
        self.assertTrue(decisions(t.home)[-1]["over_cap"])
        self.assertFalse(decisions(t.home)[0]["over_cap"])

    def test_directive_constraint_blocks_registration(self):
        t = self.t
        nid = t.narrative()
        eid = t.designed(nid)
        t.review_pass(eid)
        t.ok("set", eid, "models", "Qwen 7B")
        t.ok("directive", "add", "Small models only.", "--constraint", "max_model_b=2")
        self.assertIn("R01", t.fails("register", eid))
        self.assertIn("--source", t.fails("directive", "add", "Something", role="director"))


class TestRoles(Base):
    def test_roles_own_their_commands(self):
        t = self.t
        nid = t.narrative()
        self.assertIn("isn't the runner's", t.fails("narr", "new", "x", "--title", "A story", role="runner"))
        self.assertIn("isn't the steward's", t.fails("new", "x", "--title", "Does it hold?", "--narrative", nid, role="steward"))
        self.assertIn("figure only", t.fails("claim", "set", f"{nid}.C1", "scope", "small", role="writer"))
        t.ok("claim", "set", f"{nid}.C1", "figure", "E001:x", role="writer")
        self.assertIn("isn't the critic's", t.fails("hunch", "adopt", "I001", "--pool", "--title", "Does it?", role="critic"))
        t.ok("status", role="critic")


class TestSettings(Base):
    def test_config_reads_and_sets_lab_json(self):
        t = self.t
        self.assertEqual(json.loads(t.ok("config", "agents.max_live", role="critic")), 8)
        self.assertIn("6 (was 8)", t.ok("config", "agents.max_live", "6"))
        self.assertEqual(t.lab.config["agents"]["max_live"], 6)
        self.assertIn("a number", t.fails("config", "agents.max_live", "lots"))
        self.assertIn("true or false", t.fails("config", "run.runners", "1"))
        self.assertIn("has no setting", t.fails("config", "agents.max_lives", "6"))
        self.assertIn("settings live under", t.fails("config", "version", "9"))
        self.assertIn("researcher", t.fails("config", "agents.max_live", "60", role="director"))
        t.ok("config", "agents.allowed_tools_by_role.runner", "Bash(ls:*)")
        self.assertEqual(t.lab.config["agents"]["allowed_tools_by_role"], {"runner": "Bash(ls:*)"})

    def test_a_decision_may_raise_a_cap_but_not_widen_tools(self):
        t = self.t
        ask = ("ask", "--title", "Raise the cap?", "--why", "Reviews wait.", "--option", "No: keep it", "--recommend", "B")
        yes = "Yes: 300M::config agents.tokens_per_day 300000000"
        self.assertIn("L0", t.fails(*ask, "--option", yes, "--default", "A", role="director"))  # no default may spend more
        bad = "Yes::config agents.allowed_tools_by_role.runner Bash"
        self.assertIn("only as", t.fails(*ask, "--option", bad, "--level", "L0", role="director"))
        t.ok(*ask, "--option", yes, "--level", "L0", role="director")
        t.ok("decide", "D001", "B")
        self.assertEqual(t.lab.config["agents"]["tokens_per_day"], 300000000)

    def test_small_refusals_say_what_to_do(self):
        t = self.t
        nid = t.narrative()
        eid = t.designed(nid)
        vid = t.ok("review", "open", eid, "--kind", "design").split()[0]
        self.assertEqual(json.loads(t.ok("show", vid, role="critic"))["target"], eid)
        self.assertIn("lab.py mail director-", t.fails("ask", "--title", "x", "--why", "x", "--option", "a", "--option", "b",
                                                       "--recommend", "A", role="runner"))
        self.assertIn("--read", t.fails("mail", "list", role="critic"))
        t.ok("know", "list", role="critic")
        t.ok("run", "--status", role="director")
        four = [x for o in "abcd" for x in ("--option", o)]
        self.assertIn("2 or 3 options", t.fails("ask", "--title", "x", "--why", "x", *four, "--recommend", "A", role="director"))
        out = t.ok("ask", "--title", f"Accept one seed for {eid}?", "--why", "x", "--option", "a", "--option", "b", "--recommend",
                   "A", "--default", "A", role="director")
        self.assertIn(f"--blocks {eid}", out)
        t.ok("hunch", "add", "Maybe it is the tokenizer.")
        self.assertIn("I001 already says exactly this", t.fails("hunch", "add", "Maybe it is the tokenizer."))


class TestCareful(Base):
    preset = "careful"

    def test_l0_never_defaults(self):
        t = self.t
        nid = t.narrative()
        t.ok("narr", "narrow", nid, "--thesis", "Narrower.", "--why", "scope", role="director")
        d = decisions(t.home)[0]
        self.assertEqual((d["level"], d["default"]), ("L0", None))
        t.ok("tick", now="2099-01-01T00:00:00Z")
        self.assertEqual(decisions(t.home)[0]["state"], "open")


class TestSignalsAndIdeas(Base):
    def test_detectors_and_stable_ids(self):
        t = self.t
        nid = t.narrative()
        eid = t.registered(nid)
        t.ok("validity", eid, "manipulation_took", "fail")
        t.ok("new", "p", "--title", "Is it worth it?", "--template", "pilot", "--pool")
        s1 = compile_home(t.home)
        s2 = compile_home(t.home, write=False)
        by = {g["detector"]: g for g in s1["signals"]}
        self.assertIn("validity-failed", by)
        self.assertEqual({g["id"] for g in s1["signals"]}, {g["id"] for g in s2["signals"]})
        s3 = compile_home(t.home, write=False)
        later = compile_home.__globals__["build_ctx"]
        os.environ["LAB_NOW"] = "2099-01-01T00:00:00Z"
        try:
            s4 = compile_home(t.home, write=False)
        finally:
            os.environ.pop("LAB_NOW")
        self.assertIn("exploration-expired", {g["detector"] for g in s4["signals"]})
        sid = by["validity-failed"]["id"]
        t.ok("signal", "dismiss", sid, "known: rerunning")
        st = {g["id"]: g["state"] for g in compile_home(t.home)["signals"]}
        self.assertEqual(st[sid], "dismissed")

    def test_false_alarms_stay_quiet(self):
        t = self.t
        eid = t.designed(t.narrative())
        t.ok("fact", eid, "anchor", "0.0", "--values", "-0.1", "0.1", "0.2", "--seeds", "3", "--source", "earlier.json")
        t.review_pass(eid)
        t.ok("register", eid)
        agents = [{"name": f"{role}-{eid}", "role": role, "home": "h", "target": eid, "state": "exited", "settled": True,
                   "started": "2026-12-15T10:00:00Z", "ended": "2026-12-15T12:00:00Z", "last_result_seen": seen}
                  for role, seen in (("critic", "2026-12-15T11:00:00Z"), ("runner", "2026-12-15T10:10:00Z"))]
        p = t.lab_dir / "state" / "agents.json"
        p.write_text(json.dumps({"agents": agents}))

        def fired():
            return {g["detector"] for g in compile_home(t.home, write=False)["signals"]}
        # a critic who reads results, a runner ten minutes in, and an anchor from earlier work are all fine
        self.assertFalse(fired() & {"stale-record", "underpowered", "post-hoc"})
        agents[1]["last_result_seen"] = "2026-12-15T11:00:00Z"  # a runner an hour in, with nothing written
        p.write_text(json.dumps({"agents": agents}))
        t.ok("hyp", "set", eid, "H1", "holds", "--evidence", "anchor", "--seeds", "3")  # and a test resting on old data
        self.assertTrue({"stale-record", "post-hoc"} <= fired())

    def test_connection_becomes_a_hunch(self):
        t = self.t
        nid = t.narrative()
        e1 = t.registered(nid)
        t.ok("connect", f"{e1}.H1", f"{nid}.C2", "--type", "same-mechanism", "--why", "both follow the cue words",
             role="critic", agent="critic")
        t.ok("connect", "X01", "--add", "E099:third", role="critic", agent="critic")
        t.fails("connect", f"{e1}.H1", "--type", "supports")  # needs two ends
        t.ok("ideate", role="director", agent="director")
        from labkit.model import hunches
        hs = [h for h in hunches(t.home) if h.get("source") == "connection"]
        self.assertEqual(len(hs), 1)
        self.assertIn("cue words", hs[0]["text"])
        self.assertIn("E099:third", hs[0]["text"])
        self.assertEqual(hs[0]["narrative"], nid)
        self.assertEqual(hs[0]["claims"], [f"{nid}.C2"])
        t.ok("ideate", role="director", agent="director")  # filed once
        self.assertEqual(len([h for h in hunches(t.home) if h.get("source") == "connection"]), 1)

    def test_brief_groups_seeds_and_warnings(self):
        t = self.t
        for i in range(3):
            t.ok("narr", "new", f"s{i}", "--title", f"Seed {i}", "--thesis", "Something holds.", "--kill", "It doesn't.")
        nid = t.narrative()
        eid = t.registered(nid)
        from labkit.model import load_card, save_card
        d = t.home.exp_dir(eid)
        card = load_card(d)
        card["amendments"] = 99
        save_card(t.home, d, card)
        b = compile_home(t.home)["brief"]["items"]
        texts = " | ".join(i["text"] for i in b)
        self.assertLessEqual(len(b), 5)
        self.assertEqual(sum("seed" in i["text"] for i in b), 1, texts)
        self.assertIn("warnings for the director", texts)
        self.assertIn("amendment-storm", texts)

    def test_flat_steps_sharpen_then_drop(self):
        t = self.t
        nid = t.narrative()
        eid = t.registered(nid)
        t.ok("step", eid, "0", "flat")
        t.ok("step", eid, "1", "flat")
        g = [x for x in compile_home(t.home)["signals"] if x["detector"] == "flat-steps"][0]
        self.assertEqual((g["severity"], g["suggested_move"]), ("warn", "sharpen"))
        t.ok("move", "sharpen", eid, "test the sharper version", "--signal", g["id"], role="director")
        g2 = [x for x in compile_home(t.home)["signals"] if x["detector"] == "flat-steps"]
        self.assertEqual(g2[-1]["suggested_move"], "drop")

    def test_ideate_files_once(self):
        t = self.t
        t.narrative()
        t.ok("ideate", role="director")
        n1 = len(hunches(t.home))
        self.assertGreater(n1, 0)
        t.ok("ideate", role="director")
        self.assertEqual(len(hunches(t.home)), n1)

    def test_inbox_cap_parks_auto_hunches_first(self):
        t = self.t
        t.ok("home", "set", "--key", "limits.inbox", "--value", "3")
        nid = t.narrative()
        t.ok("hunch", "Mine, in my words")
        for i in range(4):
            t.ok("hunch", f"Auto hunch number {i} about topic {i * 7}", "--source", "gap", role="director")
        hs = hunches(t.home)
        self.assertEqual(len([h for h in hs if h["state"] == "inbox"]), 3)
        self.assertEqual([h for h in hs if h["source"] == "researcher"][0]["state"], "inbox")


class TestPaperLint(unittest.TestCase):
    def test_miss_counts_and_negated_registration(self):
        from labkit.paper import MISS_RE, _claims_registration
        for text, k in (("two registered misses", "two"), ("Two registered bars were missed, and both are reported", "two"),
                        ("2 of our registered tests fell short", "2"), ("three pre-registered hypotheses were refuted", "three")):
            self.assertEqual(MISS_RE.search(text.lower()).group(1), k, text)
        self.assertIsNone(MISS_RE.search("we kept the registered design"))
        self.assertTrue(_claims_registration("every test was registered before its data"))
        self.assertFalse(_claims_registration("e040.h2 holds (weak: not registered before data)"))
        self.assertFalse(_claims_registration("this one was never registered"))


class TestPaper(Base):
    def standing(self):
        t = self.t
        nid = t.narrative()
        eid = t.registered(nid, claims=("C1", "C2"))
        t.pass_validity(eid)
        t.judged(eid, "H1")
        t.judged(eid, "H2", fact="effect2")
        t.review_pass(nid, "thesis")
        return nid, eid

    def test_number_check_scope_lint_and_approval(self):
        t = self.t
        nid, eid = self.standing()
        t.ok("paper", "draft", nid)
        p = t.home.narr_dir(nid) / "paper" / "PAPER.md"
        p.write_text(p.read_text() + f"\nIt rose by 0.3 in all models, with two registered misses. It rose by {{{{{eid}:effect}}}}.\n")
        code, out, err = t.run("paper", "check", nid)
        self.assertEqual(code, 1)
        self.assertIn("bare number '0.3'", out)
        self.assertIn("ledger lists 0 registered misses", out)
        self.assertIn("no claim is general", out)
        self.assertIn("can't approve", t.fails("paper", "approve", nid))
        p.write_text(p.read_text().replace("It rose by 0.3 in all models, with two registered misses.", ""))
        t.review_pass(nid, "paper")
        built = (t.home.narr_dir(nid) / "paper" / "build" / "PAPER.md")
        t.ok("paper", "build", nid)
        self.assertIn("It rose by 0.3.", built.read_text())
        self.assertIn("researcher", t.fails("paper", "approve", nid, role="director"))
        t.ok("paper", "approve", nid)
        self.assertEqual(load_narrative(t.home.narr_dir(nid))["state"], "complete")
        self.assertTrue((t.home.narr_dir(nid) / "paper" / "APPROVED.json").exists())

    def test_dropped_narrative_writes_null_note(self):
        t = self.t
        nid = t.narrative()
        t.registered(nid)
        t.ok("narr", "state", nid, "dropped", "--why", "Nothing left.")
        self.assertTrue((t.home.narr_dir(nid) / "paper" / "NULL.md").exists())
        self.assertEqual(all_cards(t.home)[0]["state"], "dropped")


class TestOps(Base):
    def test_spawn_dry_run(self):
        t = self.t
        nid = t.narrative()
        t.ok("new", "x", "--title", "Does it hold?", "--narrative", nid)
        rec = json.loads(t.ok("spawn", "runner", "E001", "--dry-run"))
        argv = rec["argv"]
        for flag in ("-p", "--session-id", "-n", "--append-system-prompt", "--permission-mode"):
            self.assertIn(flag, argv)
        self.assertEqual(argv[argv.index("-n") + 1], "runner-E001")
        self.assertEqual(rec["env"]["LAB_ROLE"], "runner")
        # a headless agent is denied any tool it isn't allowed: it must be allowed the lab's own command, by the path
        # its prompt gives, and be told where its role's instructions are
        tools = argv[argv.index("--allowedTools") + 1]
        launcher = str(Path(t.lab_dir).resolve() / "lab.py")
        self.assertIn(f"Bash(python3 {launcher}:*)", tools)
        sys_prompt = argv[argv.index("--append-system-prompt") + 1]
        self.assertIn(f"python3 {launcher}", sys_prompt)
        self.assertRegex(sys_prompt, r"(roles/runner\.md|lab-runner/SKILL\.md)")
        denied = argv[argv.index("--disallowedTools") + 1]
        root = str(Path(t.lab_dir).resolve())
        for pat in (f"Edit(/{root}/**/*.json)", f"Write(/{root}/**/*.jsonl)", f"Edit(/{root}/kit/**)"):
            self.assertIn(pat, denied)

    def test_server_guards(self):
        from labkit.server import make_handler
        from http.server import ThreadingHTTPServer
        t = self.t
        t.narrative()
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(t.lab, "tok"))
        port = httpd.server_address[1]
        th = threading.Thread(target=httpd.serve_forever, daemon=True)
        th.start()
        try:
            def get(path, token="tok"):
                req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", headers={"X-Lab-Token": token})
                try:
                    with urllib.request.urlopen(req, timeout=10) as r:
                        return r.status
                except urllib.error.HTTPError as e:
                    return e.code
            self.assertEqual(get("/api/state?home=h", "bad"), 403)
            self.assertEqual(get("/api/state?home=h"), 200)
            req = urllib.request.Request(f"http://127.0.0.1:{port}/api/action", method="POST",
                                         data=json.dumps({"args": ["init", "/tmp/x"]}).encode(),
                                         headers={"X-Lab-Token": "tok", "Content-Type": "application/json"})
            with self.assertRaises(urllib.error.HTTPError) as cm:
                urllib.request.urlopen(req, timeout=10)
            self.assertEqual(cm.exception.code, 403)
            cm.exception.close()
        finally:
            httpd.shutdown()

    def test_the_dashboard_link_survives_a_restart(self):
        from labkit.server import _save_session, session_token
        t = self.t
        first = session_token(t.lab)
        _save_session(t.lab, f"http://127.0.0.1:8765/#token={first}", 1)
        self.assertEqual(session_token(t.lab), first)
        self.assertNotEqual(session_token(t.lab, new=True), first)
        self.assertEqual((t.lab.state / "serve.json").stat().st_mode & 0o077, 0)

    def test_the_page_follows_the_heartbeat_too(self):
        from labkit.server import _changed
        before = _changed(self.t.lab)
        (self.t.lab.state / "run.json").write_text("{}")
        self.assertNotEqual(_changed(self.t.lab), before)

    def test_messages_to_the_researcher_are_shown_and_answered(self):
        from labkit.heartbeat import attention
        from labkit.server import trim_state
        t = self.t
        t.ok("mail", "researcher", "Please pull the held-out loss at 0.2D.")
        t.ok("mail", "researcher", "For awareness only.")
        path = t.home.mail_dir / "researcher.jsonl"  # as the director would have sent them
        path.write_text(path.read_text().replace('"from": "' + json.loads(path.read_text().splitlines()[0])["from"] + '"', '"from": "director-h"'))
        s = compile_home(t.home)
        self.assertEqual([m["state"] for m in s["mail"]], ["open", "open"])
        self.assertIn("2 messages for you from director-h.", [i["text"] for i in s["brief"]["items"]])
        self.assertIn("MESSAGES FOR THE RESEARCHER (2)", t.ok("status"))
        before = attention(s)
        t.ok("mail", "researcher", "--done", "1", "It is 2.31.")
        t.ok("mail", "researcher", "--done", "2")
        s = compile_home(t.home)
        self.assertEqual([m["state"] for m in s["mail"]], ["done", "done"])
        self.assertIn("It is 2.31.", t.ok("mail", "director-h", "--read"))
        self.assertTrue(any(x.startswith("mail from the researcher") for x in attention(s) - before), "the reply wakes the director")
        self.assertIn("already dealt with", t.fails("mail", "researcher", "--done", "2"))
        self.assertIn("no message 9", t.fails("mail", "researcher", "--done", "9"))
        t.ok("mail", "researcher", "An older version of the request.", role="director", agent="director-h")
        self.assertIn("or the sender", t.fails("mail", "researcher", "--done", "3", role="runner", agent="runner-E001"))
        t.ok("mail", "researcher", "--done", "3", "Replaced by a newer one.", role="director", agent="director-h")  # takes it back
        self.assertEqual(compile_home(t.home)["mail"][2]["state"], "done")
        self.assertNotIn("mail", trim_state(t.lab, s, "home"), "mail stays out of snapshots")

    def test_an_experiment_says_whose_turn_its_review_is(self):
        t = self.t
        nid = t.narrative()
        eid = t.designed(nid)
        doing = lambda: next(e["doing"] for e in compile_home(t.home)["experiments"] if e["id"] == eid)
        self.assertEqual(doing(), "being designed")
        vid = t.ok("review", "open", eid, "--kind", "design").split()[0]
        self.assertEqual(doing(), "in design review, round 1, the critic's turn")
        t.ok("review", "point", vid, "The control is missing.", "--blocking", role="critic")
        self.assertEqual(doing(), "in design review, round 1, the runner's turn")
        t.ok("ask", "--title", "Which seed?", "--why", "Two exist.", "--option", "One", "--option", "Two", "--recommend", "A", "--default", "A", "--blocks", eid)
        self.assertIn("; waits on D", doing())

    def test_publish_excludes_directives(self):
        t = self.t
        t.narrative()
        t.ok("directive", "add", "Private instruction here.")
        out = t.ok("publish")
        path = out.split(": ", 1)[1].splitlines()[0].strip()
        html = Path(path).read_text()
        self.assertNotIn("Private instruction here.", html)
        self.assertIn("LAB_SNAPSHOT", html)

    def test_publish_excludes_the_labs_settings(self):
        t = self.t
        t.narrative()
        t.ok("config", "agents.claude", '"/home/someone/bin/claude"')
        t.ok("config", "compute.clusters.gpu", '{"host": "private-login-node", "submit": false}')
        out = t.ok("publish")
        html = Path(out.split(": ", 1)[1].splitlines()[0].strip()).read_text()
        self.assertNotIn("/home/someone", html)
        self.assertNotIn("private-login-node", html)
        self.assertNotIn("lab setting", html)


FAKE_CLAUDE = Path(__file__).resolve().parent / "fake_claude.py"


class TestSpendAndHeartbeat(Base):
    """Spend (tokens, dollars, agent-hours, GPU-hours) and the heartbeat, with a stand-in for `claude -p`."""

    def setUp(self):
        super().setUp()
        self.saved_env = {k: os.environ.get(k) for k in ("FAKE_TOUCH", "FAKE_TOKENS", "FAKE_SLEEP", "FAKE_ERROR",
                                                                "FAKE_USAGE", "FAKE_RESETS", "FAKE_EXTRA", "CLAUDE_CONFIG_DIR")}
        self.config(agents={"claude": str(FAKE_CLAUDE)}, run={"decider": False})  # the decider has its own tests
        os.environ["CLAUDE_CONFIG_DIR"] = str(Path(self.t.lab_dir).parent / "claude")  # never the real transcripts

    def tearDown(self):
        for k, v in self.saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        super().tearDown()

    def config(self, **sections):
        p = self.t.lab_dir / "lab.json"
        cfg = json.loads(p.read_text())
        for k, v in sections.items():
            cfg.setdefault(k, {}).update(v)
        p.write_text(json.dumps(cfg))

    def wait_agents(self):
        from labkit.ops import _alive, _load_agents
        for _ in range(100):
            if not any(_alive(r.get("pid")) for r in _load_agents(self.t.lab)):
                return
            time.sleep(0.1)
        self.fail("the fake agents didn't exit")

    def beat(self, *extra):
        out = self.t.ok("run", "--once", *extra)
        self.wait_agents()
        return out

    def active(self):
        t = self.t
        nid = t.narrative()
        t.ok("narr", "state", nid, "active", "go")
        return nid

    def test_usage_from_a_session_log(self):
        from labkit.spend import usage_from_log
        log = Path(self.t.lab_dir) / "s.jsonl"
        a = {"type": "assistant", "message": {"id": "m1", "model": "m", "usage": {"input_tokens": 3, "output_tokens": 7,
             "cache_read_input_tokens": 100, "cache_creation_input_tokens": 20}}}
        log.write_text("\n".join(json.dumps(x) for x in (a, a, {"type": "user"})) + "\n")
        u = usage_from_log(log)
        self.assertEqual((u["tokens"], u["final"], u["usd"]), (130, False, None))  # one message, counted once
        with open(log, "a") as fh:
            fh.write(json.dumps({"type": "result", "total_cost_usd": 0.5, "num_turns": 4, "modelUsage": {
                "a": {"inputTokens": 1, "outputTokens": 2, "cacheReadInputTokens": 3, "cacheCreationInputTokens": 4},
                "b": {"inputTokens": 10, "outputTokens": 0, "cacheReadInputTokens": 0, "cacheCreationInputTokens": 0}}}) + "\n")
        u = usage_from_log(log)
        self.assertEqual((u["tokens"], u["final"], u["usd"], u["turns"]), (20, True, 0.5, 4))

    def test_heartbeat_starts_agents_and_records_their_tokens(self):
        t = self.t
        nid = self.active()
        t.ok("new", "e", "--title", "Does it hold?", "--narrative", nid)
        self.assertIn("would start director-h", t.ok("run", "--once", "--dry-run"))
        self.assertFalse((t.lab_dir / "state" / "spend.jsonl").exists())
        out = self.beat()
        self.assertIn("started director-h (its first tick)", out)
        self.assertIn("runner-E001", out)
        self.assertIn("nothing to start", self.beat())  # both just ended; nothing changed
        s = json.loads(t.ok("spend", "--json"))
        self.assertEqual(s["today"]["tokens"], 2 * 25010)
        self.assertEqual(s["today"]["sessions"], 2)
        self.assertAlmostEqual(s["today"]["usd"], 0.10)
        self.assertEqual(s["by_exp"]["E001"]["tokens"], 25010)
        self.assertEqual(s["by_narrative"][nid]["tokens"], 25010)
        self.assertEqual(s["by_role"]["director"]["tokens"], 25010)
        rows = [json.loads(x) for x in (t.lab_dir / "state" / "spend.jsonl").read_text().splitlines()]
        self.assertEqual(sorted(r["agent"] for r in rows), ["director-h", "runner-E001"])
        self.assertTrue(all(r["final"] and r["output"] == 1000 for r in rows))
        t.ok("agents", "--all")  # a refresh doesn't write a session's spend twice
        self.assertEqual(len((t.lab_dir / "state" / "spend.jsonl").read_text().splitlines()), 2)
        state = compile_home(t.home, write=False)
        self.assertEqual(state["operations"]["spend"]["today"]["tokens"], 2 * 25010)
        self.assertEqual(state["operations"]["heartbeat"]["state"], "stopped")
        n = next(x for x in state["narratives"] if x["id"] == nid)
        self.assertEqual(n["spent_tokens"], 25010)
        self.assertIn("tokens", t.ok("agents", "--all"))

    def test_caps_stop_new_agents(self):
        t = self.t
        self.active()
        self.config(run={"runners": False})
        self.beat()
        self.config(agents={"tokens_per_day": 1000})
        self.assertIn("over a spend cap", t.fails("spawn", "director", "h"))
        out = t.ok("run", "--once")
        self.assertIn("paused", out)
        self.assertNotIn("started", out)
        self.assertIn("director-h", t.ok("spawn", "director", "h", "--dry-run", "--over-cap"))
        self.assertIn("over a spend cap", t.fails("spawn", "runner", "h", "--dry-run", "--over-cap", role="director"))
        self.assertIn("No new agents start", " ".join(i["text"] for i in compile_home(t.home, write=False)["brief"]["items"]))
        self.config(agents={"tokens_per_day": 0})  # 0: no cap
        t.ok("home", "set", "h", "--key", "budget.tokens_per_day", "--value", "1000")
        self.assertIn("home h used", t.fails("spawn", "director", "h"))
        sig = [s for s in compile_home(t.home, write=False)["signals"] if s["detector"] == "budget-burn"]
        self.assertTrue(sig and "tokens used today" in sig[0]["title"])

    def test_literature_stays_in_its_home(self):
        from labkit.model import Lab
        from labkit.paper import _related_work
        t = self.t
        nid = t.narrative()
        t.ok("lit", "add", "--title", "Legacy entry", "--narratives", nid)
        self.assertEqual(json.loads((t.lab_dir / "literature" / "L001.json").read_text())["homes"], ["h"])  # filed in h
        t.ok("home", "new", "h2", "--preset", "program", "--title", "Second")
        t.ok("--home", "h2", "narr", "new", "other", "--title", "Another line?", "--thesis", "x", "--kill", "y")
        t.ok("--home", "h2", "lit", "add", "--title", "Second home's paper", "--narratives", nid)
        lab = Lab(t.lab_dir)
        mine = lambda hid: [x.split(":")[0] for x in _related_work(lab.home(hid), {"id": nid})]
        self.assertEqual(mine("h"), ["L001"])  # h2's N01 entry is not h's
        self.assertEqual(mine("h2"), ["L002"])
        p = t.lab_dir / "literature" / "L001.json"
        e = json.loads(p.read_text())
        e.pop("homes")  # as entries were before 2.5.1
        p.write_text(json.dumps(e))
        self.assertEqual(mine("h"), [])  # with two homes, an entry without homes is no one's
        self.assertIn("?", t.ok("lit", "list"))
        self.assertIn("homes h", t.ok("lit", "set", "L001", "--homes", "h"))
        self.assertEqual(mine("h"), ["L001"])
        t.fails("lit", "set", "L001", "--homes", "nowhere")

    def test_a_busy_home_leaves_a_waiting_home_its_share(self):
        from labkit.ops import _load_agents, stop_agent
        t = self.t
        nid = self.active()
        for s in ("a", "b", "c"):
            t.ok("new", s, "--title", "Does it hold?", "--narrative", nid)
        self.config(run={"director": False})
        os.environ["FAKE_SLEEP"] = "60"
        try:
            self.assertIn("runner-E002", t.ok("run", "--once", "--agents", "3"))  # alone, h may take every slot
            t.ok("home", "new", "h2", "--preset", "program", "--title", "Second")
            self.config(run={"director": True})
            out = t.ok("run", "--once", "--agents", "4")
            started = next(x for x in out.splitlines() if " started " in x)
            self.assertIn("director-h2", started)
            self.assertNotIn("runner-E00", started)  # h holds 3 of 4 while h2 waits: past its share of 2
            self.assertIn("home h has its share of the slots", out)
        finally:
            for r in _load_agents(t.lab):
                if r.get("state") in ("running", "idle"):
                    stop_agent(t.lab, r["name"], why="test over")
            os.environ["FAKE_SLEEP"] = "0"
            self.wait_agents()

    def test_work_left_under_a_finished_narrative_is_reported(self):
        t = self.t
        nid = self.active()
        t.ok("new", "e", "--title", "Does it hold?", "--narrative", nid)
        p = t.home.narr_dir(nid) / "narrative.json"
        n = json.loads(p.read_text())
        n["state"] = "complete"  # as `paper approve` leaves it
        p.write_text(json.dumps(n))
        self.config(run={"director": False})
        out = self.beat()
        self.assertNotIn("started", out)
        self.assertIn(f"runner-E001: its narrative {nid} is complete", out)

    def test_a_home_on_hold_gets_no_agents(self):
        t = self.t
        nid = self.active()
        t.ok("new", "e", "--title", "Does it hold?", "--narrative", nid)
        t.ok("hunch", "add", "Maybe the effect is the tokenizer.")
        t.ok("home", "set", "h", "--key", "hold", "--value", "true")
        out = t.ok("run", "--once")
        self.assertIn("h: on hold", out)
        self.assertNotIn("started", out)
        self.assertIn("director-h", t.ok("spawn", "director", "h", "--dry-run"))  # by hand it still can
        t.ok("home", "set", "h", "--key", "hold", "--value", "false")
        self.assertIn("started director-h (its first tick)", self.beat())
        self.wait_agents()

    def test_homes_take_turns_for_the_slots(self):
        t = self.t
        nid = self.active()
        t.ok("new", "e", "--title", "Does it hold?", "--narrative", nid)
        t.ok("new", "e", "--title", "Does it hold twice?", "--narrative", nid)
        t.ok("home", "new", "h2", "--preset", "program", "--title", "Second")
        started = next(x for x in self.beat("--agents", "2").splitlines() if " started " in x)
        self.assertIn("director-h (its first tick)", started)
        self.assertIn("director-h2 (its first tick)", started)  # not h's runners first: one busy home can't take every slot
        self.assertNotIn("runner-E00", started)

    def test_scouts_look_across_homes_on_their_cadence(self):
        from labkit.ops import build_prompt
        t = self.t
        self.active()
        self.config(run={"runners": False, "director": False, "critics": False, "links": False, "across_hours": 4})
        self.assertNotIn("scout-h", self.beat())  # one home: nothing to look across
        t.ok("home", "new", "h2", "--preset", "program", "--title", "Second")
        out = self.beat()
        self.assertIn("scout-h (its first look across homes)", out)
        self.assertIn("scout-h2 (its first look across homes)", out)
        self.assertNotIn("scout-h", self.beat())  # not again within four hours
        self.assertIn("scout-h (its 4-hour look across homes)", t.ok("run", "--once", now="2099-01-01T00:00:00Z"))
        self.wait_agents()
        _, task = build_prompt(t.lab, t.home, "scout", "h", task="across")
        self.assertIn("looking across the lab's homes", task)
        self.assertIn("Judge the proposed links", build_prompt(t.lab, t.home, "scout", "h")[1])  # a scout on a home still judges links
        self.config(run={"across_hours": 0})
        self.assertNotIn("scout-h", t.ok("run", "--once", now="2099-06-01T00:00:00Z"))
        self.wait_agents()

    def test_director_wakes_on_something_new_and_on_its_cadence(self):
        t = self.t
        self.active()
        self.config(run={"runners": False, "director_min_gap_minutes": 0})
        t.ok("home", "set", "h", "--key", "cadence_minutes.steer", "--value", "600")
        self.assertIn("director-h (its first tick)", self.beat())
        self.assertIn("nothing to start", self.beat())
        t.ok("hunch", "add", "Maybe the effect is the tokenizer.")
        hid = hunches(t.home)[-1]["id"]
        self.assertIn(f"director-h (new since its last tick: {hid})", self.beat())
        self.assertIn("nothing to start", self.beat())
        self.assertIn("director-h (its 600-minute cadence)", t.ok("run", "--once", now="2099-01-01T00:00:00Z"))
        self.wait_agents()

    def test_runner_that_moves_nothing_stops_being_restarted(self):
        t = self.t
        nid = self.active()
        t.ok("new", "e", "--title", "Does it hold?", "--narrative", nid)
        t.ok("home", "set", "h", "--key", "reroute.sessions", "--value", "0")  # stalls only here; dead ends: test_dead_end
        self.config(run={"director": False, "runner_gap_minutes": 0, "max_stalls": 2})
        self.assertIn("started runner-E001", self.beat())
        self.assertIn("started runner-E001", self.beat())  # one session moved nothing; it gets another
        out = self.beat()
        self.assertIn("2 sessions in a row moved nothing", out)
        self.assertNotIn("started", out)
        t.ok("mail", "runner-E001", "One seed is enough; go on.")  # an answer: it may run again
        self.assertIn("started runner-E001", self.beat())
        self.assertIn("started runner-E001", self.beat())
        self.assertIn("2 sessions in a row moved nothing", self.beat())
        t.ok("set", "E001", "question", "Does it hold at scale?")  # a change: it may run again
        os.environ["FAKE_TOUCH"] = "1"
        self.assertIn("started runner-E001", self.beat())
        self.assertIn("started runner-E001", self.beat())  # it moved something: no stall
        self.assertIn("started runner-E001", self.beat())
        s = json.loads(t.ok("spend", "--json"))  # each session counted once, from its own log
        self.assertEqual(s["by_role"]["runner"]["sessions"], 7)
        self.assertEqual(s["by_role"]["runner"]["tokens"], 7 * 25010)

    def test_reviews_take_turns_between_critic_and_runner(self):
        t = self.t
        nid = self.active()
        eid = t.designed(nid)
        self.config(run={"director": False})
        vid = t.ok("review", "open", eid, "--kind", "design").split()[0]
        out = t.ok("run", "--once", "--dry-run")
        self.assertIn(f"critic-{eid} (review {vid} (design) is open)", out)
        self.assertNotIn(f"runner-{eid}", out)  # the critic's turn
        t.ok("review", "point", vid, "No control for length.", "--blocking", role="critic")
        out = t.ok("run", "--once", "--dry-run")
        self.assertIn(f"runner-{eid}", out)  # points to answer: the runner's turn
        self.assertNotIn(f"critic-{eid}", out)

    def test_a_handoff_does_not_wait_for_a_rest(self):
        t = self.t
        eid = t.designed(self.active())
        self.config(run={"director": False, "runner_gap_minutes": 20})
        vid = t.ok("review", "open", eid, "--kind", "design").split()[0]
        self.assertIn(f"started critic-{eid}", self.beat())
        t.ok("review", "point", vid, "No control for length.", "--blocking", role="critic")  # its session's work
        self.assertIn(f"started runner-{eid}", self.beat())
        t.ok("review", "answer", vid, "P1", "Added one.")
        self.assertIn(f"started critic-{eid}", self.beat())
        t.ok("review", "point", vid, "And one for order.", "--blocking", role="critic")
        self.assertIn(f"started runner-{eid}", self.beat())

    def test_a_decision_can_hold_more_or_be_withdrawn(self):
        t = self.t
        eid = t.designed(self.active())
        self.config(run={"director": False})
        ask = ("ask", "--why", "x", "--option", "a", "--option", "b", "--recommend", "A", "--default", "A", "--title")
        d1, d2 = (t.ok(*ask, q, role="director").split()[0] for q in ("One seed?", "Two seeds?"))
        self.assertIn("only the director", t.fails("decisions", d1, "--blocks", eid, role="runner"))
        self.assertIn("E099", t.fails("decisions", d1, "--blocks", "E099", role="director"))
        t.ok("decisions", d1, "--blocks", eid, role="director")
        self.assertIn(f"runner-{eid}: waiting on {d1}", t.ok("run", "--once", "--dry-run"))
        t.ok("decisions", d2, "--withdraw", "Settled by the data.", role="director")
        self.assertEqual([d["id"] for d in compile_home(t.home)["decisions"]], [d1])
        self.assertIn("already withdrawn", t.fails("decide", d2, "A"))
        t.ok("decide", d1, "A")
        self.assertIn(f"runner-{eid}", t.ok("run", "--once", "--dry-run"))

    def test_a_step_only_the_researcher_can_run(self):
        from labkit.server import trim_state
        t = self.t
        eid = t.registered(self.active())
        self.config(run={"director": False, "runner_gap_minutes": 0, "max_stalls": 9})
        t.ok("step", eid, "0", "--start")
        self.assertIn(f"started runner-{eid}", self.beat())
        d = t.home.exp_dir(eid)
        (d / "RUN-step0.md").write_text("# Step 0\n\nRun the scorer on the saved logs; no GPU.\n")  # its session's work
        out = self.beat()
        self.assertIn(f"runner-{eid}: waits for the researcher to run step 0", out)
        self.assertNotIn("started", out)
        s = compile_home(t.home)
        e = next(x for x in s["experiments"] if x["id"] == eid)
        self.assertIn("waits for you to run it", e["doing"])
        self.assertEqual(e["run_ask"]["intro"], "Run the scorer on the saved logs; no GPU.")
        self.assertIn(f"{eid} waits for you to run a step.", [i["text"] for i in s["brief"]["items"]])
        self.assertIn("FOR THE RESEARCHER TO RUN (1)", t.ok("status"))
        self.assertNotIn("RUN-step0", json.dumps(trim_state(t.lab, s, "home")), "a snapshot has no paths")
        (d / "analysis" / "step0").mkdir(parents=True)
        (d / "analysis" / "step0" / "out.json").write_text("{}")  # results dropped in a subfolder
        self.assertIn(f"started runner-{eid}", self.beat())
        self.assertIn("waits for the researcher", self.beat())
        t.ok("mail", f"runner-{eid}", "Done; see analysis/step0.")
        self.assertIn(f"started runner-{eid}", self.beat())
        t.ok("step", eid, "0", "pass")  # on to the next step: nothing waits on the researcher
        self.assertIsNone(next(x for x in compile_home(t.home)["experiments"] if x["id"] == eid)["run_ask"])

    def test_a_beat_comes_early_when_a_session_ends(self):
        from unittest import mock
        from labkit import heartbeat
        self.active()
        lines, t0 = [], time.time()
        with mock.patch.object(heartbeat, "MIN_BEAT_SECONDS", 0.5):
            heartbeat.run(self.t.lab, every=5, beats=2, say=lines.append)
        self.assertLess(time.time() - t0, 60)
        self.assertIn("started director-h", " ".join(lines))

    def test_an_unanswered_note_does_not_hold_up_a_review(self):
        t = self.t
        eid = t.designed(self.active())
        self.config(run={"director": False})
        vid = t.ok("review", "open", eid, "--kind", "design").split()[0]
        t.ok("review", "point", vid, "No control for length.", "--blocking", role="critic")
        t.ok("review", "point", vid, "Where the review stands.", role="critic")
        self.assertIn("the author's turn", t.ok("review", "list"))
        t.ok("review", "answer", vid, "P1", "Added a length control.")
        self.assertIn("the critic's turn", t.ok("review", "list"))
        out = t.ok("run", "--once", "--dry-run")
        self.assertIn(f"critic-{eid}", out)
        self.assertNotIn(f"runner-{eid}", out)

    def test_a_review_runs_out_of_blocking_rounds(self):
        t = self.t
        eid = t.designed(self.active())
        self.config(run={"director": False})
        vid = t.ok("review", "open", eid, "--kind", "design").split()[0]
        for i in (1, 2):
            t.ok("review", "point", vid, f"Problem {i}.", "--blocking", role="critic")
            t.ok("review", "point", vid, f"Problem {i}b.", "--blocking", role="critic")  # the same round
            t.ok("review", "answer", vid, f"P{2 * i - 1}", "Fixed.")
            self.assertIn(f"round {i}, the author's turn", t.ok("review", "list"))
            t.ok("review", "answer", vid, f"P{2 * i}", "Fixed.")
        self.assertIn("2 rounds of blocking points are used: close it", t.ok("run", "--once", "--dry-run"))
        self.assertIn("Close it now", t.fails("review", "point", vid, "One more.", "--blocking", role="critic"))
        t.ok("review", "point", vid, "One more, as a note.", role="critic")
        t.ok("review", "close", vid, "pass", role="critic")
        t.ok("register", eid)
        t.ok("home", "set", "h", "--key", "review.blocking_rounds", "--value", "0")  # 0: no limit
        eid = t.designed("N01", "e2")
        vid = t.ok("review", "open", eid, "--kind", "design").split()[0]
        for i in range(1, 5):
            t.ok("review", "point", vid, f"Problem {i}.", "--blocking", role="critic")
            t.ok("review", "answer", vid, f"P{i}", "Fixed.")

    def test_an_outage_is_not_a_stall(self):
        t = self.t
        nid = self.active()
        for s in ("a", "b"):
            t.ok("new", s, "--title", "Does it hold?", "--narrative", nid)
        self.config(run={"max_stalls": 1, "runner_gap_minutes": 20})
        os.environ["FAKE_ERROR"] = "API Error: Can't reach the API server — check your internet or DNS (ENOTFOUND)"
        self.assertIn("runner-E002", self.beat())  # the first beat starts all three
        for _ in range(3):  # then one agent a beat, for as long as it lasts
            out = self.beat()
            self.assertIn("started director-h (its last session couldn't reach Claude)", out)
            self.assertIn("agents can't reach Claude (API Error", out)
            self.assertNotIn("started runner", out)
            self.assertNotIn("moved nothing", out)
        state = compile_home(t.home, write=False)
        self.assertIn("ENOTFOUND", state["operations"]["heartbeat"]["outage"])
        del os.environ["FAKE_ERROR"]
        self.beat()  # the one that gets through
        out = self.beat()
        self.assertIn("runner-E001", out)
        self.assertIn("runner-E002", out)
        self.assertNotIn("can't reach", out)

    def test_which_errors_are_outages(self):
        from labkit.spend import is_outage
        for text in ("API Error: Can't reach the API server — check your internet or DNS (ENOTFOUND)", "API Error: 529 Overloaded",
                     "You've hit your session limit · resets 3pm", "Claude AI usage limit reached", "Please run /login",
                     "API Error: Connection error."):
            self.assertTrue(is_outage(text), text)
        for text in ("API Error: 400 prompt is too long", "", "E005 is registered.", "error_max_turns"):
            self.assertFalse(is_outage(text), text)

    def test_a_seeds_first_experiment_gets_a_runner(self):
        t = self.t
        self.config(run={"director": False})
        nid = t.narrative()  # a seed: it turns active when this experiment registers
        t.ok("new", "e", "--title", "Does it hold?", "--narrative", nid)
        self.assertIn("runner-E001", t.ok("run", "--once", "--dry-run"))
        t.ok("home", "set", "h", "--key", "limits.active_narratives", "--value", "1")
        t.ok("narr", "state", t.narrative("other"), "active", "go")
        self.assertNotIn("runner-E001", t.ok("run", "--once", "--dry-run"))  # no room for it to become active

    def test_a_director_leaves_no_lease(self):
        t = self.t
        self.config(run={"director": False})
        nid = self.active()
        t.ok("hunch", "add", "Maybe the effect is the tokenizer.")
        t.ok("hunch", "adopt", "I001", "--title", "Is it the tokenizer?", "--narrative", nid, "--template", "ab", role="director")
        t.ok("set", "E001", "why", "It would change the claim.", role="director")
        self.assertIn("runner-E001", t.ok("run", "--once", "--dry-run"))
        t.ok("lease", "E001", role="runner", agent="runner-E001")
        self.assertIn("leased to runner-E001", t.fails("set", "E001", "why", "x", role="director"))

    def near_the_limit(self, used, sleep="0", extra="", resets=None):
        """Three runners' worth of work, and one session that reports this much of the 5-hour limit as used."""
        os.environ.update(FAKE_USAGE=str(used), FAKE_SLEEP=sleep, FAKE_EXTRA=extra, FAKE_RESETS=str(int(resets or time.time() + 3600)))
        nid = self.active()
        for s in ("a", "b"):
            self.t.ok("new", s, "--title", "Does it hold?", "--narrative", nid)
        self.config(run={"director": False, "runner_gap_minutes": 0, "max_spawn_per_beat": 1, "max_stalls": 1})

    def state(self):
        return compile_home(self.t.home)["operations"]

    def test_near_the_limit_no_agent_starts(self):
        self.near_the_limit(0.92)
        self.assertIn("started runner-E001", self.beat())
        out = self.beat()
        self.assertIn("paused: 92% of the 5-hour limit is used; agents start again after", out)
        self.assertNotIn("started", out.replace("agents start again", ""))
        hb = self.state()["heartbeat"]
        self.assertTrue(hb["limit"]["hold"])
        self.assertFalse(hb["limit"]["halt"])
        self.config(run={"usage_pause_at": 95})
        self.assertIn("started runner-E002", self.beat())

    def test_live_agents_stop_at_the_limit_and_come_back_after_the_reset(self):
        from labkit import heartbeat
        from labkit.ops import _load_agents
        self.near_the_limit(0.98, sleep="60", resets=time.time() + 12)
        t = self.t
        self.assertIn("started runner-E001", t.ok("run", "--once"))
        time.sleep(1)
        heartbeat._last_look[0] = 0
        self.assertTrue(heartbeat._at_the_limit(t.lab), "seen between beats")
        out = t.ok("run", "--once")
        self.assertIn("stopped runner-E001", out)
        self.assertNotIn("started runner", out)
        row = _load_agents(t.lab)[-1]
        self.assertEqual((row["state"], row["limit_stop"]), ("stopped", True))
        self.wait_agents()
        while time.time() < int(os.environ["FAKE_RESETS"]) + 1:
            time.sleep(0.2)
        os.environ.update(FAKE_USAGE="", FAKE_SLEEP="0")
        self.assertIn("started runner-E001", self.beat())  # at once, and the cut session is no stall

    def test_extra_usage_stops_the_lab_unless_allowed(self):
        self.near_the_limit(1.0, extra="1")
        self.config(run={"usage_pause_at": 0, "usage_stop_at": 0})  # even with the thresholds off
        self.assertIn("started runner-E001", self.beat())
        out = self.beat()
        self.assertIn("the account is on extra usage, which can be billed", out)
        self.assertNotIn("started runner", out)
        self.assertIn("EXTRA USAGE", self.t.ok("usage"))
        self.config(run={"allow_extra_usage": True})
        self.assertIn("started runner-E002", self.beat())
        self.assertIn("allow_extra_usage", self.t.ok("config", "run"))

    def test_each_session_is_split_by_experiment_and_outside_use(self):
        from labkit import limits
        from labkit.util import iso, parse_time
        import datetime as dt
        self.near_the_limit(0.4)
        self.beat()
        t = self.t
        sid = json.loads((t.lab.state / "agents.json").read_text())["agents"][0]["session_id"]
        d = Path(os.environ["CLAUDE_CONFIG_DIR"]) / "projects" / "p"
        d.mkdir(parents=True)
        at = lambda m: iso(parse_time(iso()) - dt.timedelta(minutes=m))
        msg = lambda i, s, m, out: json.dumps({"type": "assistant", "sessionId": s, "timestamp": at(m), "message": {
            "id": i, "model": "claude-opus-5-5", "usage": {"input_tokens": 0, "output_tokens": out}}})
        # the lab's session wrote three times what the researcher's own did; a message is counted once, however often it is logged
        (d / f"{sid}.jsonl").write_text("\n".join([msg("a", sid, 5, 300000)] * 3) + "\n")
        (d / "mine.jsonl").write_text(msg("b", "mine", 4, 100000) + "\nnot json\n")
        limits.collect(t.lab)
        s = list(limits.tally(t.lab).values())[0]
        self.assertEqual(s["parts"], {"h:E001": 30.0, "outside": 10.0})
        self.assertEqual(s["extra"], {})
        self.assertIn("40%   30%      10%", t.ok("usage"))
        n = len((t.lab.state / "usage.jsonl").read_text().splitlines())
        limits.collect(t.lab)
        self.assertEqual(len((t.lab.state / "usage.jsonl").read_text().splitlines()), n, "nothing is recorded twice")
        from labkit.server import trim_state
        self.assertNotIn("usage", trim_state(t.lab, compile_home(t.home), "home")["operations"])

    def test_a_session_with_two_results_is_counted_once(self):
        from labkit.spend import usage_from_log
        log = Path(self.t.lab_dir) / "two.jsonl"
        row = lambda n: json.dumps({"type": "result", "num_turns": n, "total_cost_usd": 0.5, "modelUsage": {"m": {"inputTokens": 1,
            "outputTokens": 9, "cacheReadInputTokens": 90, "cacheCreationInputTokens": 0}}, "usage": {}})
        log.write_text(row(3) + "\n" + row(2) + "\n")
        u = usage_from_log(log)
        self.assertEqual((u["tokens"], u["usd"], u["turns"]), (100, 0.5, 5))

    def test_gpu_hours_are_ledgered_and_budgets_hold_jobs(self):
        t = self.t
        nid = self.active()
        t.ok("new", "e", "--title", "Does it hold?", "--narrative", nid)
        jobs = [{"id": "local-a", "name": "h-E001-s0", "home": "h", "exp": "E001", "step": "0", "gpus": 2, "cluster": "local",
                 "submitted": "2026-12-14T00:00:00Z", "started": "2026-12-14T00:00:00Z",
                 "ended": "2026-12-14T02:30:00Z", "state": "COMPLETED", "gpu_hours": 5.0},
                {"id": "J002", "name": "h-E001-s1", "home": "h", "exp": "E001", "step": "1", "gpus": 1, "cluster": "b200", "digest": "x",
                 "submitted": "2026-12-14T03:00:00Z", "state": "HELD"},
                {"id": "local-c", "name": "h-E001-s1", "home": "h", "exp": "E001", "step": "1", "gpus": 1, "cluster": "local",
                 "script": "x", "submitted": "2026-12-14T03:00:00Z", "state": "HELD", "held": True}]
        self.fake_cluster()
        self.config(compute={"max_gpus": 2})
        (t.lab_dir / "state" / "jobs.json").write_text(json.dumps({"jobs": jobs}))
        s = json.loads(t.ok("spend", "--json"))
        self.assertEqual(s["by_narrative"][nid]["gpu_hours"], 5.0)  # counted before the ledger has it
        t.ok("compute", "status")
        t.ok("compute", "status")
        rows = [json.loads(x) for x in (t.lab_dir / "state" / "spend.jsonl").read_text().splitlines()]
        self.assertEqual([(r["kind"], r["job"], r["gpu_hours"], r["narrative"]) for r in rows], [("gpu", "local-a", 5.0, nid)])
        self.assertEqual(json.loads(t.ok("spend", "--json"))["by_narrative"][nid]["gpu_hours"], 5.0)  # not twice
        t.ok("spend", "E001", "--gpu-hours", "1")
        self.assertEqual(json.loads(t.ok("spend", "--json"))["by_exp"]["E001"]["gpu_hours"], 6.0)
        t.ok("narr", "set", nid, "budget.gpu_hours", "4")
        out = t.ok("compute", "release")
        self.assertIn("J002 waits", out)
        self.assertIn("GPU-hours (budget.gpu_hours)", out)
        old = json.loads((t.lab_dir / "state" / "jobs.json").read_text())["jobs"][2]
        self.assertEqual((old["state"], old["why"][:12]), ("CANCELLED", "an older kit"))  # never checked, so it never starts
        self.assertIn("researcher", t.fails("compute", "release", "--over-budget", role="director"))

    def fake_cluster(self, **cluster):
        """A cluster whose ssh prints what is in the files queue and acct, or fails when queue is missing."""
        d = Path(self.t.tmp.name) / "bin"
        d.mkdir(exist_ok=True)
        (d / "ssh").write_text(f"#!/bin/bash\necho \"${{@: -1}}\" >> {d}/calls\n[ -f {d}/queue ] || {{ echo 'no route to host' >&2; exit 255; }}\n"
                               f"cat {d}/queue; echo ==SACCT==; cat {d}/acct 2>/dev/null; true\n")
        (d / "ssh").chmod(0o755)
        old = os.environ["PATH"]
        os.environ["PATH"] = f"{d}:{old}"
        self.addCleanup(os.environ.__setitem__, "PATH", old)
        self.config(compute={"clusters": {"b200": dict({"host": "b200"}, **cluster)}})
        return d

    def test_gpus_requested_and_running_are_tracked(self):
        from labkit import gpus, ops
        t = self.t
        nid = self.active()
        eid = t.registered(nid)
        self.assertIn("no cluster to watch yet", t.ok("usage"))
        d = self.fake_cluster(submit=False)
        job = lambda i, state, n, why, name: f"{i}|{state}|1:00:00|cpu=8,mem=1G,node=2,gres/gpu={n},gres/gpu:nvidia_b200={n}|{why}|{name}|\n"
        (d / "queue").write_text(job("7", "RUNNING", 8, "None", "my|own job") + job("8_0", "PENDING", 1, "Priority", "sweep") +
                                 job("8_1", "PENDING", 1, "Priority", "sweep") + job("9", "RUNNING", 4, "None", f"h-{eid}-s0") +
                                 "10|RUNNING|5:00|cpu=2,mem=2G,node=1|None|no gpu|\n")
        day = "2026-12-14T"
        t.ok("compute", "status", now=day + "10:00:00Z")
        g = gpus.report(t.lab)
        self.assertEqual((g["running"], g["requested"]), (12, 14))
        self.assertEqual([(j["id"], j["name"], j["who"]) for j in g["clusters"][0]["jobs"]],
                         [("7", "my|own job", "outside"), ("8_0", "sweep", "outside"), ("8_1", "sweep", "outside"), ("9", f"h-{eid}-s0", f"h:{eid}")])
        t.ok("compute", "status", now=day + "10:15:00Z")
        (d / "queue").write_text(job("7", "RUNNING", 8, "None", "mine"))
        t.ok("compute", "status", now=day + "10:30:00Z")  # the old count held until this look
        (d / "queue").rename(d / "away")
        t.ok("compute", "status", now=day + "10:40:00Z")  # no answer is not "no GPUs"
        g = gpus.report(t.lab)
        self.assertEqual((g["running"], g["clusters"][0]["error"]), (8, "no route to host"))
        (d / "away").rename(d / "queue")
        (d / "queue").write_text("==DOWN==\n")  # ssh works, Slurm doesn't
        t.ok("compute", "status", now=day + "10:45:00Z")
        self.assertEqual(gpus.report(t.lab)["running"], 8)
        (d / "queue").write_text("")
        t.ok("compute", "status", now=day + "14:00:00Z")  # nobody looked for hours: they aren't counted
        os.environ["LAB_NOW"] = day + "15:00:00Z"
        self.addCleanup(os.environ.pop, "LAB_NOW", None)
        g = gpus.report(t.lab)
        self.assertEqual((g["running"], g["requested"]), (0, 0))
        self.assertEqual(g["days"], [{"day": "2026-12-14", "hours": {f"h:{eid}": 2.0, "outside": 4.0}, "peak_requested": 14, "peak_running": 12}])
        os.environ.pop("LAB_NOW")
        (d / "queue").write_text(job("7", "RUNNING", 8, "None", "mine") + job("11", "PENDING", 2, "Resources", "next"))
        calls = lambda: len((d / "calls").read_text().splitlines())
        n = calls()
        out = t.ok("usage", role="runner", agent="runner-E001")  # an agent reads what was seen; it doesn't reach the cluster
        self.assertEqual(calls(), n)
        out = t.ok("usage")
        self.assertRegex(out, r"b200 +8 +10  you 10")
        self.assertEqual(calls(), n + 1)
        t.ok("usage")
        self.assertEqual(calls(), n + 1, "seen a moment ago")
        self.assertEqual(json.loads(t.ok("usage", "--json"))["gpus"]["requested"], 10)

    def test_one_heartbeat_per_lab_and_researcher_only(self):
        from labkit.heartbeat import RunLock
        t = self.t
        self.assertIn("researcher", t.fails("run", "--once", role="director"))
        with RunLock(t.lab):
            self.assertIn("already running", t.fails("run", "--once"))
        t.ok("run", "--once", "--dry-run")


class TestLinks(Base):
    """Connection discovery: links proposed between narratives' results, judged by the critic, filed as hunches."""

    def judged_with(self, nid, slug, statement, status="holds"):
        t = self.t
        eid = t.registered(nid, slug)
        d = t.home.exp_dir(eid)
        card = load_card(d)
        card["hypotheses"][0]["statement"] = statement
        from labkit.model import save_card
        save_card(t.home, d, card)
        t.pass_validity(eid)
        t.judged(eid, "H1", status=status)
        return eid

    def limited(self, nid, slug, limit):
        t = self.t
        eid = t.registered(nid, slug)
        t.ok("plain", eid, "limit", limit)
        return eid

    def setup_links(self):
        t = self.t
        n1, n2 = t.narrative("a"), t.narrative("b")
        e1 = self.judged_with(n1, "x", "Refusals drop when the system prompt names tokenizer whitespace quirks")
        e2 = self.judged_with(n2, "y", "Tokenizer whitespace quirks explain the refusal drop in long contexts")
        e3 = self.limited(n2, "z", "The length confound explains the gain: graders reward verbose answers")
        e4 = self.limited(n1, "w", "Verbose answers win under graders: a length confound we did not control")
        e5 = self.judged_with(n1, "v", "Sparse probes recover the planted feature at every depth")
        return n1, n2, e1, e2, e3, e4, e5

    def test_links_are_proposed_judged_and_become_hunches(self):
        t = self.t
        n1, n2, e1, e2, e3, e4, e5 = self.setup_links()
        out = t.ok("links", "discover", "--dry-run", role="director", agent="director-h")
        self.assertIn(f"{e1}.H1 same-mechanism {e2}.H1", out)
        self.assertIn("same-confound", out)
        self.assertNotIn(e5, out)  # nothing in common with anything
        t.ok("links", "discover", role="director", agent="director-h")
        from labkit.model import connections
        xs = {x["id"]: x for x in connections(t.home)}
        self.assertEqual(sorted(x["state"] for x in xs.values()), ["proposed", "proposed"])
        mech = next(x for x in xs.values() if x["type"] == "same-mechanism")
        conf = next(x for x in xs.values() if x["type"] == "same-confound")
        self.assertIn("tokenizer", mech["shared"])
        self.assertIn("no new candidate", t.ok("links", "discover", role="director", agent="director-h"))  # proposed once
        self.assertIn(mech["id"], t.ok("links", "list", role="runner", agent="runner-E001"))
        # only the critic, the scout, the director or the researcher judges a link
        self.assertIn("judges a proposed link", t.fails("connect", mech["id"], "--confirm", "same quirk", role="runner"))
        self.assertIn("say why", t.fails("connect", mech["id"], "--confirm", " ", role="critic"))
        out = t.ok("connect", mech["id"], "--confirm", "Both results turn on the same whitespace handling", role="critic",
                   agent="critic-h")
        self.assertIn("filed I", out)
        hs = [h for h in hunches(t.home) if mech["id"] in (h.get("parents") or [])]
        self.assertEqual(len(hs), 1)
        self.assertEqual(hs[0]["source"], "connection")
        self.assertIn("mechanism", hs[0]["text"])
        t.ok("ideate", role="director", agent="director-h")  # filed once
        self.assertEqual(len([h for h in hunches(t.home) if mech["id"] in (h.get("parents") or [])]), 1)
        self.assertIn("is open", t.fails("connect", mech["id"], "--reject", "changed my mind", role="critic"))
        t.ok("connect", conf["id"], "--reject", "Different graders; the shared words are a coincidence", role="critic")
        self.assertEqual({x["id"]: x["state"] for x in connections(t.home)}[conf["id"]], "rejected")
        self.assertIn("no new candidate", t.ok("links", "discover", role="director"))  # a rejected pair stays rejected
        state = compile_home(t.home, write=False)
        n = next(x for x in state["narratives"] if x["id"] == n1)
        self.assertEqual([x["id"] for x in n["connections"]], [mech["id"]])  # experiment ends count for the narrative
        self.assertEqual(n["connections"][0]["other"], f"{e2}.H1")
        self.assertIn("mechanism", " ".join(x["type"] for x in state["connections"]))

    def test_links_pointing_the_same_way_are_one(self):
        t = self.t
        n1, n2 = t.narrative("a"), t.narrative("b")
        e1 = self.judged_with(n1, "x", "Refusals drop when the system prompt names tokenizer whitespace quirks")
        e2 = self.judged_with(n2, "y", "Tokenizer whitespace quirks explain the refusal drop in long contexts")
        e3 = self.judged_with(n2, "z", "Tokenizer whitespace quirks also explain refusals in short contexts")
        t.ok("links", "discover", role="director")
        from labkit.links import proposed
        xs = proposed(t.home)
        self.assertEqual(len(xs), 1)
        self.assertEqual(sorted([xs[0]["a"], xs[0]["b"]] + xs[0]["also"]), sorted(f"{e}.H1" for e in (e1, e2, e3)))
        self.assertIn(f"{e1}, {e2} and {e3}", xs[0]["test"])
        e4 = self.judged_with(n2, "w", "On code too, refusals drop when the system prompt names tokenizer whitespace quirks")
        out = t.ok("links", "discover", role="director")
        self.assertIn(f"extended {xs[0]['id']}: {e4}.H1", out)
        self.assertEqual(len(proposed(t.home)), 1)
        self.assertIn(f"{e4}.H1", proposed(t.home)[0]["also"])

    def test_caps_and_the_heartbeat_starts_a_judge(self):
        t = self.t
        self.setup_links()
        t.ok("home", "set", "h", "--key", "links.max_open", "--value", "1")
        out = t.ok("links", "discover", role="director")
        self.assertIn("1 more candidates wait for room", out)
        from labkit.links import proposed
        xid = proposed(t.home)[0]["id"]
        b = compile_home(t.home, write=False)["brief"]["items"]
        self.assertIn(f"1 proposed link between narratives wait for the critic ({xid})", " ".join(i["text"] for i in b))
        cfg = json.loads((t.lab_dir / "lab.json").read_text())
        cfg["run"] = {"director": False, "runners": False}
        (t.lab_dir / "lab.json").write_text(json.dumps(cfg))
        out = t.ok("run", "--once", "--dry-run")
        self.assertIn(f"critic-h (1 proposed link to confirm or reject: {xid})", out)
        rec = json.loads(t.ok("spawn", "critic", "h", "--dry-run"))
        task = rec["argv"][rec["argv"].index("-p") + 1]
        self.assertIn("links list", task)
        self.assertIn("--confirm", task)

    def test_snapshots_leave_out_unconfirmed_links(self):
        from labkit.server import trim_state
        t = self.t
        n1, *_ = self.setup_links()
        t.ok("links", "discover", role="director")
        s = trim_state(t.lab, compile_home(t.home, write=False), "home")
        self.assertEqual(s["connections"], [])
        self.assertTrue(all(not n.get("connections") for n in s["narratives"]))


class TestSecurity(Base):
    """Each test is an attack an agent or a web page could try, from the review of policy.py and server.py."""

    def decision(self, did):
        from labkit.model import decisions
        return next(d for d in decisions(self.t.home) if d["id"] == did)

    def test_no_default_runs_a_researcher_command(self):
        t = self.t
        # an L0 decision can't carry a default, and a researcher-only command can't sit in an L1 one
        t.fails("ask", "--title", "Tidy?", "--why", "w", "--option", "Yes::objective set --goal X", "--option", "No",
                "--recommend", "A", "--default", "A", "--level", "L0", "--due", "2000-01-01T00:00:00Z", role="director")
        t.fails("ask", "--title", "Tidy?", "--why", "w", "--option", "Yes::objective set --goal X", "--option", "No",
                "--recommend", "A", "--default", "A", "--level", "L1", "--action", "budget.extend", role="director")
        t.fails("ask", "--title", "Tidy?", "--why", "w", "--option", "Yes::policy set experiment.register L3", "--option", "No",
                "--recommend", "A", "--default", "A", "--action", "budget.extend", role="director")
        # a command outside the list, or a widening flag, is refused even at L0
        t.fails("ask", "--title", "Share?", "--why", "w", "--option", "Yes::publish --out /tmp/x.html", "--option", "No",
                "--recommend", "A", "--level", "L0", role="director")
        nid = t.narrative()
        t.fails("ask", "--title", "Drop?", "--why", "w", "--option", f"Yes::narr state {nid} dropped --force", "--option", "No",
                "--recommend", "A", "--default", "A", "--action", "narrative.drop", role="director")
        # an L1 action that is L0 in this home can't be dressed as L1
        t.fails("ask", "--title", "Scale?", "--why", "w", "--option", "Yes::step E001 1 --start", "--option", "No",
                "--recommend", "A", "--default", "A", "--action", "model.scale_up", role="director")
        # and an agent can't move the due time before the home's timeout
        t.ok("ask", "--title", "Raise budget?", "--why", "w", "--option", f"Yes::narr set {nid} budget.gpu_hours 10",
             "--option", "No", "--recommend", "A", "--default", "A", "--action", "budget.extend",
             "--due", "2000-01-01T00:00:00Z", role="director")
        from labkit.model import decisions
        d = decisions(t.home)[-1]
        self.assertGreater(d["due"], "2020")
        t.ok("tick", role="steward")
        self.assertEqual(self.decision(d["id"])["state"], "open")

    def test_flags_in_a_moves_words_stay_words(self):
        t = self.t
        nid = t.narrative()
        eid = t.registered(nid)
        t.run("policy", "set", "experiment.repair", "L1")
        t.ok("move", "park", eid, "--", "tidy", "--force", "--home", "h", role="director")
        from labkit.model import decisions
        d = decisions(t.home)[-1]
        apply = d["options"][0]["apply"]
        self.assertIn("--", apply)
        self.assertLess(apply.index("--"), apply.index("--force"))

    def test_approval_is_not_an_env_var(self):
        t = self.t
        os.environ["LAB_APPROVED"] = "D001"
        try:
            t.fails("objective", "set", "--goal", "Something else entirely.", role="critic")
        finally:
            os.environ.pop("LAB_APPROVED", None)

    def test_agent_directive_is_a_decision(self):
        t = self.t
        out = t.ok("directive", "add", "Use any model size you like.", "--source", "chat", role="director")
        self.assertIn("asked the researcher", out)
        from labkit.model import directives, decisions
        self.assertEqual(directives(t.home), [])
        d = decisions(t.home)[-1]
        self.assertEqual(d["level"], "L0")
        self.assertIsNone(d.get("default"))
        t.ok("decide", d["id"], "A")
        self.assertEqual(directives(t.home)[0]["text"], "Use any model size you like.")

    def test_failed_action_keeps_the_decision_open(self):
        t = self.t
        nid = t.narrative()
        t.ok("ask", "--title", "Raise budget?", "--why", "w", "--option", f"Yes::narr set {nid} budget.gpu_hours notanumber",
             "--option", "No", "--recommend", "A", "--level", "L0", role="director")
        from labkit.model import decisions
        did = decisions(t.home)[-1]["id"]
        t.fails("decide", did, "A")
        d = self.decision(did)
        self.assertEqual(d["state"], "open")
        self.assertTrue(d.get("error"))
        t.ok("decide", did, "B")
        self.assertEqual(self.decision(did)["state"], "answered")

    def test_snapshot_keeps_private_things_out(self):
        t = self.t
        nid = t.narrative()
        t.ok("directive", "add", "Never above 2B parameters.", "--constraint", "max_model_b=2")
        t.ok("ask", "--title", "Go on?", "--why", "w", "--option", f"Yes::narr set {nid} budget.gpu_hours 10",
             "--option", "No", "--recommend", "A", "--level", "L0", role="director")
        from labkit.model import decisions
        did = decisions(t.home)[-1]["id"]
        t.ok("decide", did, "B", "my private reason for saying no")
        t.ok("ask", "--title", "Another?", "--why", "w <!--<script> x", "--option", f"Yes::narr set {nid} budget.gpu_hours 12",
             "--option", "No", "--recommend", "A", "--level", "L0", role="director")
        out = t.ok("publish")
        html = Path(out.split(": ", 1)[1].splitlines()[0].strip()).read_text()
        payload = html.split("window.LAB_SNAPSHOT = ", 1)[1]
        self.assertNotIn("my private reason", html)
        self.assertNotIn("Never above 2B", html)
        self.assertNotIn("budget.gpu_hours 12", payload)  # what an option would run
        self.assertNotIn("<!--", payload.split("</script>")[0])
        self.assertNotIn(str(t.lab_dir), payload.split("</script>")[0])
        t.fails("publish", "--out", str(Path(t.lab_dir).parent / "elsewhere.html"), role="steward")

    def test_server_rejects_malformed_and_keeps_its_home(self):
        from labkit.server import make_handler
        from http.server import ThreadingHTTPServer
        t = self.t
        t.narrative()
        t.ok("home", "new", "h2", "--preset", "program", "--title", "Second")
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(t.lab, "tok"))
        port = httpd.server_address[1]
        threading.Thread(target=httpd.serve_forever, daemon=True).start()

        def call(path, body=None, token="tok"):
            data = None if body is None else (body if isinstance(body, bytes) else json.dumps(body).encode())
            req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, method="POST" if data else "GET",
                                         headers={"X-Lab-Token": token, "Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=10) as r:
                    return r.status, json.loads(r.read() or b"null")
            except urllib.error.HTTPError as e:
                with e:
                    return e.code, None
        try:
            self.assertEqual(call("/api/state?home=h", token="tok\u00e9".encode().decode("unicode_escape"))[0], 403)
            self.assertEqual(call("/api/action", [1, 2])[0], 400)
            self.assertEqual(call("/api/action", {"args": ["hunch", "add", "x"], "home": 5})[0], 400)
            self.assertEqual(call("/api/action", {"args": ["hunch", "add", "Filed in the second home."], "home": "h2"})[0], 200)
            self.assertEqual(call("/api/action", {"args": ["hunch", "add", "Filed in the default home."]})[0], 200)
            from labkit.model import hunches
            self.assertIn("Filed in the default home.", [h["text"] for h in hunches(t.lab.home("h"))])
            self.assertEqual(os.environ.get("LAB_HOME"), None)
        finally:
            httpd.shutdown()
            httpd.server_close()


class TestMigrate(unittest.TestCase):
    def _v1_demo(self, tmp):
        """The v1 demo project, from tag v1.0.0 of this repository."""
        import subprocess
        import tarfile
        import io
        if not shutil.which("git"):
            self.skipTest("git not installed")
        r = subprocess.run(["git", "-C", str(REPO), "archive", "v1.0.0", "example/demo-project"], capture_output=True)
        if r.returncode != 0:
            self.skipTest("tag v1.0.0 not in this clone")
        with tarfile.open(fileobj=io.BytesIO(r.stdout)) as tf:
            if hasattr(tarfile, "data_filter"):
                tf.extractall(tmp, filter="data")
            else:
                tf.extractall(tmp)
        return Path(tmp) / "example" / "demo-project"

    def test_v1_demo_migrates(self):
        tmp = tempfile.mkdtemp()
        try:
            dest = self._v1_demo(tmp)
            self.assertTrue((dest / "lab" / "LAB.md").exists())
            t = TempLab.__new__(TempLab)
            t.lab_dir = dest / "lab"
            t.home_id = "main"
            code, out, err = t.run("migrate", str(dest), "--home-id", "main")
            self.assertEqual(code, 0, err)
            from labkit.model import Lab, load_narrative
            home = Lab(dest / "lab").home("main")
            self.assertEqual(home.exp_ids(), ["E001", "E002", "E003", "E004"])
            titles = [load_narrative(d)["title"] for d in home.narr_dirs()]
            self.assertTrue(all(not w.lower().endswith((" its", " with", " the")) for w in titles), titles)
            code, out, err = t.run("check")
            self.assertEqual(code, 0, out + err)
            self.assertNotIn("E01,", out)
            self.assertNotIn("doesn't exist", out)
            # v1 ids inside cards' text and links are rewritten
            for d in home.experiments_dir.iterdir():
                card = json.loads((d / "card.json").read_text())
                for k in ("depends_on", "next", "latest", "status"):
                    self.assertNotRegex(json.dumps(card.get(k, "")), r"\bE0\d\b", f"{d.name} {k}")
            # a registered v1 hypothesis gets its claim once, then keeps it
            t.ok("narr", "set", "N01", "--thesis", "One line of reminder keeps the agent on its rule.",
                 "--kill", "Under 5 points at both sizes.")
            t.ok("claim", "add", "N01", "The reminder helps.", "--role", "core")
            t.ok("claim", "add", "N01", "The content matters, not the extra line.", "--role", "core")
            reg = [h for h in json.loads(next(home.experiments_dir.glob("E001-*/card.json")).read_text())["hypotheses"]
                   if h.get("registered_at")]
            self.assertTrue(reg)
            hid = reg[0]["id"]
            t.ok("hyp", "set", "E001", hid, "--claim", "N01.C1")
            t.fails("hyp", "set", "E001", hid, "--claim", "N01.C2")
            log = next(home.experiments_dir.glob("E001-*/LOG.md")).read_text()
            self.assertIn("attached to N01.C1", log)
        finally:
            shutil.rmtree(tmp)

    def test_demo_project_is_v2_and_clean(self):
        tmp = tempfile.mkdtemp()
        try:
            dest = Path(tmp) / "demo"
            shutil.copytree(REPO / "example" / "demo-project", dest)
            t = TempLab.__new__(TempLab)
            t.lab_dir = dest / "lab"
            t.home_id = "memory"
            code, out, err = t.run("check")
            self.assertEqual(code, 0, out + err)
            s = compile_home(__import__("labkit.model", fromlist=["Lab"]).Lab(dest / "lab").home("memory"))
            self.assertEqual([n["state"] for n in s["narratives"]], ["active", "active"])
            for n in s["narratives"]:
                self.assertGreaterEqual(sum(1 for c in n["claims"] if c["role"] == "core"), 2)
                self.assertTrue(n["kill"])
        finally:
            os.environ.pop("LAB_DIR", None)
            shutil.rmtree(tmp)


class TestScale(unittest.TestCase):
    def test_ten_times_the_hackathon(self):
        tmp = tempfile.mkdtemp()
        try:
            t0 = time.time()
            lab = big_lab(Path(tmp) / "big", narratives=10, experiments=300, hyps=4)
            built = time.time() - t0
            t1 = time.time()
            s = compile_home(lab.home("big"))
            took = time.time() - t1
            self.assertEqual(len(s["experiments"]), 300)
            self.assertLessEqual(len(s["brief"]["items"]), 5)
            self.assertLessEqual(len(s["inbox"]), 30)
            self.assertLess(took, 60, f"compile took {took:.1f}s")
            out = Path(os.environ.get("LAB_FIXTURE_OUT", tmp)) / "big-compiled.json"
            out.write_text(json.dumps(s))
            print(f"\n  scale: built in {built:.0f}s, compiled 300 experiments in {took:.1f}s")
        finally:
            os.environ.pop("LAB_DIR", None)
            if not os.environ.get("LAB_FIXTURE_OUT"):
                shutil.rmtree(tmp)


class TestPages(unittest.TestCase):
    def test_views_at_scale(self):
        import subprocess
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        tmp = tempfile.mkdtemp()
        try:
            lab = big_lab(Path(tmp) / "big", narratives=10, experiments=300, hyps=4, seed=1)
            home = lab.home("big")
            compile_home(home)
            r = subprocess.run([node, str(REPO / "tests" / "test_ui.js"), str(home.state_dir / "compiled.json"),
                                str(home.state_dir / "exp")], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        finally:
            os.environ.pop("LAB_DIR", None)
            shutil.rmtree(tmp)


if __name__ == "__main__":
    unittest.main()
