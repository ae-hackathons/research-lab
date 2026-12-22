"""Claude and Codex agents in one lab, dead ends that must be rerouted, quiet sessions, and a run's own budget.

Stand-ins for `claude -p` (fake_claude.py) and `codex exec` (fake_codex.py): no test reaches a real model."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path

from labtest import TempLab

HERE = Path(__file__).resolve().parent
FAKE_CLAUDE, FAKE_CODEX = HERE / "fake_claude.py", HERE / "fake_codex.py"
FAKES = ("FAKE_TOUCH", "FAKE_TOKENS", "FAKE_SLEEP", "FAKE_ERROR", "FAKE_USAGE", "FAKE_RESETS", "FAKE_EXTRA", "FAKE_CODEX_ERROR",
         "FAKE_CODEX_EDIT", "FAKE_CODEX_ENV", "CLAUDE_CONFIG_DIR", "CLAUDECODE")


class Lab(unittest.TestCase):
    def setUp(self):
        self.t = TempLab()
        self.saved = {k: os.environ.get(k) for k in FAKES}
        self.config(agents={"claude": str(FAKE_CLAUDE), "codex": str(FAKE_CODEX)}, run={"decider": False, "director": False})
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.t.root / "claude")  # never the real transcripts

    def tearDown(self):
        self.wait_agents()
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.t.cleanup()

    def config(self, **sections):
        p = self.t.lab_dir / "lab.json"
        cfg = json.loads(p.read_text())
        for k, v in sections.items():
            cfg.setdefault(k, {}).update(v)
        p.write_text(json.dumps(cfg))

    def wait_agents(self):
        from labkit.ops import _alive, _load_agents
        for _ in range(150):
            if not any(_alive(r.get("pid")) for r in _load_agents(self.t.lab)):
                return
            time.sleep(0.1)
        self.fail("the fake agents didn't exit")

    def beat(self, *extra):
        out = self.t.ok("run", "--once", *extra)
        self.wait_agents()
        return out

    def agents(self):
        return json.loads((self.t.lab_dir / "state" / "agents.json").read_text())["agents"]

    def active(self):
        nid = self.t.narrative()
        self.t.ok("narr", "state", nid, "active", "go")
        return nid


class TestHosts(Lab):
    def test_new_labs_send_critics_to_the_other_model(self):
        t = TempLab()
        try:
            cfg = json.loads((t.lab_dir / "lab.json").read_text())["agents"]
            self.assertEqual((cfg["host"], cfg["hosts"], cfg["fallback"]), ("claude", {"critic": "other"}, True))
        finally:
            t.cleanup()

    def test_a_codex_agent_gets_the_lab_and_not_the_parent_session(self):
        t = self.t
        nid = self.active()
        t.ok("new", "e", "--title", "Does it hold?", "--narrative", nid)
        os.environ["CLAUDECODE"] = "1"  # the heartbeat itself runs inside a Claude Code chat
        os.environ["FAKE_CODEX_ENV"] = str(t.root / "seen.json")
        out = t.ok("spawn", "runner", "E001", "--host", "codex")
        self.assertIn("started on codex", out)
        self.wait_agents()
        seen = json.loads((t.root / "seen.json").read_text())
        self.assertEqual(seen["env"]["LAB_HOST"], "codex")
        self.assertEqual(seen["env"]["LAB_ROLE"], "runner")
        self.assertNotIn("CLAUDECODE", seen["env"])  # else it would pass for the parent's Claude session
        argv = seen["argv"]
        self.assertEqual(argv[:4], ["exec", "--json", "--skip-git-repo-check", "-C"])
        self.assertEqual(argv[argv.index("-s") + 1], "workspace-write")
        self.assertIn("never edit the lab's records", argv[-1])
        self.assertIn("lab session", argv[-1])
        t.ok("agents")  # settles the session
        led = [json.loads(x) for x in (t.lab_dir / "state" / "spend.jsonl").read_text().splitlines()]
        row = next(r for r in led if r["agent"] == "runner-E001")
        self.assertEqual((row["host"], row["cache_read"], row["input"], row["output"]), ("codex", 20000, 4000, 1000))
        events = [json.loads(x) for x in (t.lab_dir / "state" / "events.jsonl").read_text().splitlines()]
        self.assertTrue(any(e["kind"] == "Agent" and e.get("host") == "codex" for e in events))

    def test_a_snapshot_shows_which_model_each_agent_ran_on(self):
        from labkit.compiler import compile_home
        from labkit.server import trim_state
        t = self.t
        nid = self.active()
        t.ok("new", "e", "--title", "Does it hold?", "--narrative", nid)
        t.ok("spawn", "runner", "E001", "--host", "codex")
        self.wait_agents()
        t.ok("agents")
        rows = trim_state(t.lab, compile_home(t.home, write=False), "home")["operations"]["agents"]
        self.assertEqual([(a["name"], a["host"]) for a in rows], [("runner-E001", "codex")])
        self.assertNotIn("session_id", rows[0])  # the rest of an agent's details stay with the lab
        self.assertNotIn("tokens", rows[0])

    def test_the_critic_is_the_other_model(self):
        t = self.t
        nid = self.active()
        eid = t.designed(nid)
        t.ok("spawn", "runner", eid)  # the work: on claude, the lab's host
        self.wait_agents()
        t.ok("agents")
        t.ok("review", "open", eid, "--kind", "design")
        out = t.ok("run", "--once", "--dry-run")
        self.assertIn(f"critic-{eid}", out)
        self.assertIn("on codex", out)
        rec = json.loads(t.ok("spawn", "critic", eid, "--dry-run"))
        self.assertEqual((rec["host"], rec["work_host"]), ("codex", "claude"))
        self.assertIn("the second model", rec["argv"][-1])

    def test_a_host_that_is_down_hands_its_agents_to_the_other(self):
        t = self.t
        nid = self.active()
        eid = t.designed(nid)
        t.ok("spawn", "runner", eid)
        self.wait_agents()
        t.ok("review", "open", eid, "--kind", "design")
        os.environ["FAKE_CODEX_ERROR"] = "You've hit your usage limit. Upgrade or try again later."
        out = self.beat()
        self.assertIn(f"critic-{eid}", out)  # tried on codex, which fails at once
        t.ok("agents")
        a = [x for x in self.agents() if x["name"] == f"critic-{eid}"][-1]
        self.assertEqual(a["host"], "codex")
        self.assertTrue(a.get("outage"))
        out = self.beat()
        self.assertIn("codex is down", out)
        a = [x for x in self.agents() if x["name"] == f"critic-{eid}"][-1]
        self.assertEqual(a["host"], "claude")  # the other model took it: the same model as the work, and it says so
        self.assertIn("same model", a.get("host_note", ""))

    def test_near_the_claude_limit_codex_takes_the_work(self):
        t = self.t
        nid = self.active()
        t.ok("new", "e", "--title", "Does it hold?", "--narrative", nid)
        t.ok("new", "f", "--title", "Does it hold too?", "--narrative", nid)
        os.environ["FAKE_USAGE"] = "0.95"
        self.beat()  # the sessions report 95% of the 5-hour window
        self.config(run={"runner_gap_minutes": 0})
        os.environ.pop("FAKE_USAGE")
        os.environ["FAKE_TOUCH"] = "1"
        out = self.beat()
        self.assertIn("Codex takes their work", out)
        started = [x for x in self.agents() if x["role"] == "runner"][-2:]
        self.assertTrue(all(x["host"] == "codex" for x in started), started)

    def test_a_hand_edit_of_a_record_is_a_signal(self):
        t = self.t
        nid = self.active()
        t.ok("new", "e", "--title", "Does it hold?", "--narrative", nid)
        card = next(t.lab_dir.glob("homes/h/experiments/E001-*/card.json"))
        os.environ["FAKE_CODEX_EDIT"] = str(card)
        t.ok("spawn", "runner", "E001", "--host", "codex")
        self.wait_agents()
        t.ok("agents")
        from labkit.compiler import compile_home
        hit = [s for s in compile_home(t.home)["signals"] if s["detector"] == "hand-edit"]
        self.assertTrue(hit)
        self.assertIn("card.json", " ".join(hit[0]["evidence"]))

    def test_reviews_say_whether_a_second_model_checked(self):
        t = self.t
        nid = self.active()
        eid = t.designed(nid)
        t.ok("set", eid, "next", "Then more, sooner.", role="runner", agent=f"runner-{eid}", env={"LAB_HOST": "claude"})
        vid = t.ok("review", "open", eid, "--kind", "result").split()[0]
        t.ok("review", "close", vid, "pass", "Holds up.", role="critic", agent=f"critic-{eid}", env={"LAB_HOST": "codex"})
        from labkit.model import load_review
        r = load_review(t.home, vid)
        self.assertEqual((r["critic_host"], r["work_host"], r["independent"]), ("codex", "claude", True))
        vid2 = t.ok("review", "open", eid, "--kind", "result").split()[0]
        t.ok("review", "close", vid2, "pass", "Holds up.", role="critic", agent=f"critic-{eid}", env={"LAB_HOST": "claude"})
        self.assertFalse(load_review(t.home, vid2)["independent"])
        from labkit.compiler import compile_home
        sig = [s for s in compile_home(t.home)["signals"] if s["detector"] == "same-model-review"]
        self.assertEqual([s["target"] for s in sig], [eid])

    def test_the_page_shows_what_the_critic_said_and_on_which_model(self):
        import shutil
        from labkit.compiler import compile_home
        from labkit.server import trim_state, _public_detail
        t = self.t
        nid = self.active()
        eid = t.designed(nid)
        runner = {"role": "runner", "agent": f"runner-{eid}", "env": {"LAB_HOST": "claude"}}
        critic = {"role": "critic", "agent": f"critic-{eid}", "env": {"LAB_HOST": "codex"}}
        t.ok("set", eid, "next", "Then more, sooner.", **runner)
        vid = t.ok("review", "open", eid, "--kind", "result").split()[0]
        t.ok("review", "point", vid, "The seeds share one <b>order</b>.", **critic)
        t.ok("review", "answer", vid, "P1", "Shuffled per seed; it holds.", **runner)
        t.ok("review", "close", vid, "pass", "Holds with the order shuffled.", **critic)
        compile_home(t.home)
        detail = json.loads((t.home.state_dir / "exp" / f"{eid}.json").read_text())
        r = _public_detail(detail, False)["reviews"][0]
        self.assertEqual((r["id"], r["verdict"], r["critic_host"], r["work_host"], r["why"]),
                         (vid, "pass", "codex", "claude", "Holds with the order shuffled."))
        self.assertEqual(r["answers"]["P1"][0]["text"], "Shuffled per seed; it holds.")
        if not shutil.which("node"):
            self.skipTest("node not installed")
        ui = Path(__file__).resolve().parent.parent / "skills" / "lab" / "kit" / "ui" / "views.js"
        state = trim_state(t.lab, compile_home(t.home, write=False), "home")
        js = (f"const V=require({json.dumps(str(ui))});"
              f"process.stdout.write(V.experiment({json.dumps(state)},{json.dumps(detail)},{{}}))")
        page = subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout
        self.assertIn("Reviews (1)", page)
        self.assertIn("critic on codex, work on claude", page)
        self.assertIn("The seeds share one &lt;b&gt;order&lt;/b&gt;.", page)
        self.assertIn("Shuffled per seed; it holds.", page)
        self.assertIn("Holds with the order shuffled.", page)

    def test_a_chat_and_a_headless_agent_never_work_one_line(self):
        t = self.t
        nid = self.active()
        t.ok("new", "e", "--title", "Does it hold?", "--narrative", nid)
        t.ok("as", "runner", "E001", "--", "lease", "E001", env={"CODEX_THREAD_ID": "0199c0de-0000-7000-8000-000000000001"})
        out = t.ok("run", "--once", "--dry-run")  # someone's own Codex chat has the line
        self.assertIn("leased to a session the heartbeat didn't start", out)
        self.assertNotIn("would start runner-E001", out)
        err = t.fails("lease", "E001", role="runner", agent="runner-E001", env={"LAB_SESSION": "another-session"})
        self.assertIn("another session", err)  # a twin with the same role name

    def test_an_old_supervised_lab_stays_supervised(self):
        from labkit.model import Lab as LabModel
        p = self.t.lab_dir / "lab.json"
        cfg = json.loads(p.read_text())
        cfg["version"], cfg["agents"]["host"] = "2.4.1", "codex"
        p.write_text(json.dumps(cfg))
        self.assertEqual(LabModel(self.t.lab_dir).host, "supervised")
        cfg["agents"]["host"] = "local"
        p.write_text(json.dumps(cfg))
        self.assertEqual(LabModel(self.t.lab_dir).host, "claude")


    def test_a_host_that_is_off_is_never_started(self):
        t = self.t
        nid = self.active()
        eid = t.designed(nid)
        t.ok("spawn", "runner", eid)  # the work: on claude
        self.wait_agents()
        t.ok("agents")
        t.ok("review", "open", eid, "--kind", "design")
        self.config(agents={"codex": False, "fallback": False})
        rec = json.loads(t.ok("spawn", "critic", eid, "--dry-run"))
        self.assertEqual(rec["host"], "claude")  # the other model is off: the same model reviews, and says so
        self.assertIn("same model", rec["host_note"])
        self.config(agents={"claude": str(t.root / "nope" / "claude")})  # nothing installed: the plan names it, nothing starts
        out = t.ok("run", "--once")
        self.assertIn("isn't installed or is off", out)
        self.assertIn(f"critic-{eid}", out)

    def test_a_codex_session_that_answers_means_codex_is_back(self):
        from labkit.hosts import down
        old = {"name": "critic-E001", "host": "codex", "state": "done", "ended": "2026-01-01T00:00:00Z", "outage": True,
               "error": "usage limit"}
        probe = {"name": "critic-E002", "host": "codex", "state": "running", "pid": os.getpid(), "started": "2026-01-01T01:00:00Z",
                 "usage": {"tokens": 0, "answered": 0}}
        self.assertIn("codex", down([old, probe]))
        probe["usage"]["answered"] = 2  # replies came in; tokens only come when the turn ends
        self.assertNotIn("codex", down([old, probe]))

    def test_only_the_kits_records_count_as_hand_edits(self):
        from labkit.ops import _protected
        lab = str(self.t.lab_dir)
        self.assertTrue(_protected(f"{lab}/homes/h/experiments/E001-x/card.json", lab))
        self.assertTrue(_protected(f"{lab}/homes/h/reviews/V001.jsonl", lab))
        self.assertFalse(_protected(f"{lab}/homes/h/experiments/E001-x/jobs/step2/config.json", lab))
        self.assertFalse(_protected(f"{lab}/homes/h/experiments/E001-x/data/table.json", lab))


class TestPids(unittest.TestCase):
    def test_a_pid_is_only_signalled_while_it_is_still_the_agent(self):
        from labkit import ops
        dummy = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)", "not-the-session"], start_new_session=True)
        try:
            time.sleep(0.2)
            self.assertTrue(ops._alive(dummy.pid, "not-the-session"))
            self.assertFalse(ops._alive(dummy.pid, "f00dfeed-0000-4000-8000-000000000000"))  # the system reused the pid
            t = TempLab()
            try:
                p = t.lab_dir / "state" / "agents.json"
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(json.dumps({"agents": [{"name": "runner-E009", "role": "runner", "home": "h", "target": "E009",
                                                     "session_id": "f00dfeed-0000-4000-8000-000000000000", "pid": dummy.pid,
                                                     "state": "running", "started": "2026-01-01T00:00:00Z", "log": ""}]}))
                ops.stop_agent(t.lab, "runner-E009")
                time.sleep(0.2)
                self.assertIsNone(dummy.poll())  # never signalled: not the agent's process
            finally:
                t.cleanup()
        finally:
            dummy.kill()
            dummy.wait()


class TestDeadEnds(Lab):
    def judge(self, eid, progress, move, nxt="E001 step 1 splits the proof in two"):
        return self.t.run("judge", eid, "--progress", progress, "--soundness", "solid: the arms are matched",
                          "--relevance", "high: it is the narrative's core claim", "--move", move, "--why", "the effort meter",
                          "--next", nxt, role="decider", agent="decider-h")

    def test_effort_without_anything_settled_must_be_rerouted(self):
        t = self.t
        nid = self.active()
        t.ok("new", "e", "--title", "Does it hold?", "--narrative", nid)
        self.config(run={"runner_gap_minutes": 0, "max_stalls": 9})
        os.environ["FAKE_TOUCH"] = "1"  # each session writes notes: it moves, but nothing settles
        for _ in range(3):
            self.assertIn("started runner-E001", self.beat())
        out = self.beat()
        self.assertIn("runner-E001: a dead end (3 runner sessions", out)
        self.assertNotIn("started runner-E001", out)
        from labkit.compiler import compile_home
        state = compile_home(t.home)
        self.assertEqual([s["target"] for s in state["signals"] if s["detector"] == "dead-end"], ["E001"])
        self.assertIn("E001", state["decider"]["due"]["judge"])
        code, _, err = self.judge("E001", "moving: notes every session", "continue")
        self.assertIn("dead end", err)
        code, _, err = self.judge("E001", "slow: notes every session, nothing settled", "continue")
        self.assertIn("reroute it", err)
        code, _, err = self.judge("E001", "slow: notes every session, nothing settled", "sharpen")
        self.assertEqual(code, 0, err)
        self.assertIn("started runner-E001", self.beat())  # rerouted: it gets a fresh count
        for _ in range(2):
            self.beat()
        out = self.beat()
        self.assertIn("a dead end", out)
        code, _, err = self.judge("E001", "stuck: three more sessions, nothing settled", "sharpen")
        self.assertIn("past its reroute budget again", err)
        code, _, err = self.judge("E001", "stuck: three more sessions, nothing settled", "pivot")
        self.assertIn("park or drop it", err)  # a pivot keeps an experiment running: it isn't an end
        code, _, err = self.t.run("judge", "E001", "--progress", "stuck: three more sessions, nothing settled",
                                  "--soundness", "solid: the arms are matched", "--relevance", "high: the core claim",
                                  "--move", "park", "--why", "two dead ends in a row", role="decider", agent="decider-h")
        self.assertEqual(code, 0, err)

    def test_waiting_on_a_job_is_not_effort(self):
        from labkit.progress import active_hours, meter
        at = lambda minutes: f"2026-03-01T{minutes // 60:02d}:{minutes % 60:02d}:00Z"
        self.assertEqual(active_hours([at(0), at(300)]), 0)  # a job ran in between
        steady = [at(10 * i) for i in range(19)]  # three hours of records ten minutes apart
        self.assertAlmostEqual(active_hours(steady), 3, places=2)
        t = self.t
        self.active()
        t.ok("home", "set", "h", "--key", "reroute.hours", "--value", "2")
        t.ok("home", "set", "h", "--key", "reroute.sessions", "--value", "9")
        home = t.lab.home("h")
        note = lambda x, eid: {"t": x, "by": f"runner-{eid}", "kind": "Note", "target": eid}

        def look(clock, eid, ev):
            os.environ["LAB_NOW"] = clock
            try:
                return meter(home, [{"id": eid, "state": "running"}], [], [], ev, [])[eid]
            finally:
                os.environ.pop("LAB_NOW", None)

        look("2026-02-28T23:59:00Z", "E001", [])
        self.assertFalse(look(at(301), "E001", [note(at(0), "E001"), note(at(300), "E001")])["over"])
        look("2026-02-28T23:59:00Z", "E002", [])
        ev = [note(x, "E002") for x in steady]
        m = look(at(181), "E002", ev)
        self.assertTrue(m["over"], m)
        ev.append({"t": at(182), "by": "critic-E002", "kind": "Review", "target": "E002", "text": "V001 closed: pass"})
        self.assertFalse(look(at(183), "E002", ev)["over"])  # a ruling settles something

    def test_a_pivot_reroutes_an_experiment_and_a_second_dead_end_must_end(self):
        from labkit.progress import ENDS, REROUTES
        self.assertIn("pivot", REROUTES)
        self.assertEqual(ENDS, ("park", "drop"))

    def test_a_settled_step_resets_the_count(self):
        from labkit.progress import mark
        card = {"state": "running", "ladder": [{"outcome": "pending"}, {"outcome": "pending"}], "hypotheses": [{"status": "running"}]}
        before = mark(card)
        card["hypotheses"][0]["status"] = "running"
        self.assertEqual(mark(card), before)  # a note or fact changes nothing here
        card["ladder"][0]["outcome"] = "pass"
        self.assertNotEqual(mark(card), before)


class TestQuietAndBudget(Lab):
    def test_a_session_quiet_inside_one_reply_is_stopped_and_told_why(self):
        t = self.t
        nid = self.active()
        t.ok("new", "e", "--title", "Does it hold?", "--narrative", nid)
        self.config(run={"silent_minutes": 0.02, "runner_gap_minutes": 60})
        os.environ["FAKE_SLEEP"] = "20"
        t.ok("run", "--once")  # starts runner-E001, which prints two messages and goes quiet
        time.sleep(2.5)
        os.environ.pop("FAKE_SLEEP")
        out = t.ok("run", "--once")
        self.assertIn("runner-E001 (quiet", out)
        self.wait_agents()
        a = [x for x in self.agents() if x["name"] == "runner-E001"]
        self.assertTrue(a[0].get("silent_stop"))
        rec = json.loads(t.ok("spawn", "runner", "E001", "--dry-run"))
        self.assertIn("smaller steps", rec["argv"][2])

    def test_a_command_still_running_is_not_quiet(self):
        from labkit.ops import mid_tool
        p = self.t.root / "log.jsonl"
        p.write_text(json.dumps({"type": "item.started", "item": {"id": "i1", "type": "command_execution"}}) + "\n")
        self.assertTrue(mid_tool(p))
        p.write_text(p.read_text() + json.dumps({"type": "item.completed", "item": {"id": "i1", "type": "command_execution"}}) + "\n")
        self.assertFalse(mid_tool(p))
        p.write_text(json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t1"}]}}) + "\n")
        self.assertTrue(mid_tool(p))

    def test_a_run_has_its_own_budget(self):
        t = self.t
        nid = self.active()
        t.ok("new", "e", "--title", "Does it hold?", "--narrative", nid)
        t.ok("new", "f", "--title", "Does it hold too?", "--narrative", nid)
        os.environ["FAKE_SLEEP"] = "30"
        start = time.time()
        out = t.ok("run", "--hours", "0.001", "--agents", "1", "--every", "0.02")
        self.assertLess(time.time() - start, 30)
        self.assertIn("This run: 0.001 hours, at most 1 agents", out)
        self.assertIn("hours are up", out)
        self.assertIn("1 agents live (max_live 1)", out)
        self.wait_agents()
        a = self.agents()
        self.assertEqual(len([x for x in a if x["role"] == "runner"]), 1)
        self.assertEqual(a[0]["state"], "stopped")
        run = json.loads((t.lab_dir / "state" / "run.json").read_text())
        self.assertNotIn("budget", run)

    def test_a_new_lab_runs_two_hours_with_three_agents_and_an_old_one_as_before(self):
        t = self.t
        self.assertEqual((t.lab.config["run"]["hours"], t.lab.config["run"]["agents"]), (2, 3))
        out = t.ok("run", "--dry-run", "--beats", "1", "--every", "0.01")
        self.assertIn("This run: 2 hours, at most 3 agents.", out)
        out = t.ok("run", "--dry-run", "--beats", "1", "--every", "0.01", "--hours", "0", "--agents", "0")
        self.assertNotIn("This run:", out)  # 0: no limit
        p = t.lab_dir / "lab.json"
        cfg = json.loads(p.read_text())
        cfg["version"], cfg["agents"]["host"] = "2.4.1", "local"
        for k in ("hours", "agents"):
            cfg["run"].pop(k)
        p.write_text(json.dumps(cfg))
        code, out, err = t.run("upgrade", env={"LAB_AGENT": "maintainer"})  # copies the kit into the temporary lab
        self.assertEqual(code, 0, err)
        cfg = json.loads(p.read_text())
        self.assertEqual((cfg["run"]["hours"], cfg["run"]["agents"], cfg["agents"]["host"]), (0, 0, "claude"))

    def test_upgrade_a_lab_whose_kit_is_this_kit(self):
        import shutil
        from labkit import VERSION
        from labkit.model import KIT
        t = self.t
        kit = t.lab_dir / "kit"
        if kit.is_symlink() or kit.is_file():
            kit.unlink()
        elif kit.exists():
            shutil.rmtree(kit)
        kit.symlink_to(KIT)  # as an installed lab's kit links to the skill's
        proto = t.lab_dir / "PROTOCOL.md"
        if proto.exists() or proto.is_symlink():
            proto.unlink()
        proto.symlink_to(KIT / "PROTOCOL.md")  # and its protocol to the kit's
        before = sorted(x.name for x in KIT.iterdir())
        p = t.lab_dir / "lab.json"
        cfg = json.loads(p.read_text())
        cfg["version"] = "2.4.1"
        p.write_text(json.dumps(cfg))
        code, out, err = t.run("upgrade", env={"LAB_AGENT": "maintainer"})
        self.assertEqual(code, 0, err)
        self.assertIn("lab brought up to its kit", out)
        self.assertEqual(json.loads(p.read_text())["version"], VERSION)
        self.assertEqual(sorted(x.name for x in KIT.iterdir()), before)  # nothing written into the kit itself
        code, out, err = t.run("upgrade", env={"LAB_AGENT": "maintainer"})
        self.assertNotEqual(code, 0)
        self.assertIn("already at its version", out + err)

    def test_a_lab_not_yet_upgraded_keeps_its_run_settings(self):
        from labkit import limits
        from labkit.heartbeat import settings
        from labkit.model import Lab as LabModel
        p = self.t.lab_dir / "lab.json"
        cfg = json.loads(p.read_text())
        cfg["version"] = "2.4.1"
        for k in ("hours", "agents", "weekly_pause_at"):
            cfg["run"].pop(k, None)
        p.write_text(json.dumps(cfg))
        s = settings(LabModel(self.t.lab_dir))
        self.assertEqual((s["hours"], s["agents"], s["weekly_pause_at"]), (0, 0, None))
        cur = {"windows": {"seven_day": {"used": 0.75, "resets": "2099-01-01T00:00:00Z"}}, "extra": ""}
        self.assertFalse(limits.check(LabModel(self.t.lab_dir), s, cur)["hold"])  # as before: the weekly pause was 90
        code, out, err = self.t.run("upgrade", env={"LAB_AGENT": "maintainer"})
        self.assertEqual(code, 0, err)
        self.assertIn("70% of the weekly limit", out)
        self.assertTrue(limits.check(LabModel(self.t.lab_dir), settings(LabModel(self.t.lab_dir)), cur)["hold"])

    def test_the_weekly_limit_has_its_own_pause(self):
        from labkit import limits
        cur = {"windows": {"seven_day": {"used": 0.75, "resets": "2099-01-01T00:00:00Z"}}, "extra": ""}
        self.assertTrue(limits.check(self.t.lab, {"usage_pause_at": 90, "weekly_pause_at": 70, "usage_stop_at": 97}, cur)["hold"])
        self.assertFalse(limits.check(self.t.lab, {"usage_pause_at": 90, "weekly_pause_at": 80, "usage_stop_at": 97}, cur)["hold"])
        self.assertIn("weekly", self.t.fails("run", "--weekly-pause-at", "120"))


if __name__ == "__main__":
    unittest.main()
