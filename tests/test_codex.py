"""The supervised host (one Codex thread, no heartbeat) must work without a Claude or Codex subprocess."""
import json
import os
import subprocess
import sys
import unittest
from unittest.mock import patch

from labtest import REPO, TempLab


class CodexTests(unittest.TestCase):
    def setUp(self):
        self.t = TempLab()
        self.addCleanup(self.t.cleanup)
        self.t.ok("config", "agents.host", "supervised")

    def test_supervision(self):
        t = self.t
        with patch("labkit.ops.subprocess.Popen") as spawn:
            self.assertIn("supervised", t.fails("run", "--once"))
            self.assertIn("supervised", t.fails("spawn", "director", "h"))
            self.assertIn("as director h", t.ok("run", "--once", "--dry-run"))
            self.assertNotIn("argv", json.loads(t.ok("spawn", "director", "h", "--dry-run")))
            self.assertIn("lab-director", t.ok("codex", "director", "h"))
            self.assertIn("supervised", t.ok("usage").lower())
            spawn.assert_not_called()
        self.assertIn("agents.host", t.fails("config", "agents.host", "typo"))

    def test_role_and_lease(self):
        t = self.t
        t.ok("new", "proof", "--template", "theory", "--pool", "--title", "A theory test")
        prefix = ["codex", "runner", "E001", "--"]
        self.assertIn("runner-E001", t.ok(*prefix, "lease", "E001"))
        self.assertIn("question set", t.ok(*prefix, "set", "E001", "question", "What is the width?"))
        self.assertIn("runner", t.fails(*prefix, "review", "close", "V001", "pass"))
        self.assertIn("runner", t.fails(*prefix, "config", "agents.host", "claude"))
        self.assertIn("researcher", t.fails("codex", "critic", "E001", role="director"))
        self.assertEqual(json.loads(t.ok("config", "agents.host")), "supervised")
        self.assertNotEqual(os.environ.get("LAB_AGENT"), "runner-E001")

    def test_hosts_switch_without_changing_the_records(self):
        t = self.t
        t.ok("hunch", "Test a shared record")
        with patch("labkit.limits.collect") as collect, patch("labkit.limits.tally") as tally:
            self.assertEqual(json.loads(t.ok("usage", "--json"))["host"], "supervised")
            t.ok("run", "--once", "--dry-run")
            collect.assert_not_called()
            tally.assert_not_called()
        t.ok("config", "agents.host", "claude")
        argv = json.loads(t.ok("spawn", "director", "h", "--dry-run"))["argv"]
        self.assertEqual(argv[:2], ["claude", "-p"])
        self.assertNotIn("as director", argv[argv.index("--append-system-prompt") + 1])
        self.assertIn("Test a shared record", t.ok("hunch", "list"))
        t.ok("config", "agents.host", "supervised")
        self.assertIn("Test a shared record", t.ok("codex", "director", "h", "--", "hunch", "list"))

    def test_installers_are_independent(self):
        root = self.t.root
        env = dict(os.environ, CLAUDE_SKILLS_DIR=str(root / "claude"), CODEX_SKILLS_DIR=str(root / "codex"))
        for flags, dest in [([], "claude"), (["--codex"], "codex")]:
            subprocess.run(["bash", str(REPO / "install.sh"), *flags], env=env, check=True, stdout=subprocess.PIPE)
            self.assertEqual((root / dest / "lab").resolve(), (REPO / "skills/lab").resolve())
            if not flags:
                self.assertFalse((root / "codex").exists())
        self.assertTrue((root / "claude/lab").is_symlink())

    def test_standalone_init(self):
        path = self.t.root / "project with spaces"
        self.t.ok("init", path, "--host", "supervised", "--home-id", "phase")
        self.assertEqual(json.loads((path / "lab/lab.json").read_text())["agents"]["host"], "supervised")
        self.assertTrue((path / "lab/kit/roles/runner.md").exists())
        env = {k: v for k, v in os.environ.items() if not k.startswith("LAB_")}
        out = subprocess.check_output([sys.executable, "lab/lab.py", "codex", "director", "phase"],
                                      cwd=path, env=env, text=True)
        self.assertIn("as director phase --", out)
        self.assertIn("roles/director.md", out)
        self.assertNotIn("Read, Grep and Glob", out)
