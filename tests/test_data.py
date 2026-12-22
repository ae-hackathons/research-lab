"""Stored files: what the lab may read, what it refuses, and that it can only ever read."""

from __future__ import annotations

import gzip
import json
import os
import stat
import subprocess
import unittest
from pathlib import Path

from labtest import TempLab

from labkit import data, ops
from labkit.util import LabError, read_json, read_jsonl

# a stand-in for the aws command: serves a folder, knows the two reads, and writes down every call
FAKE_AWS = r"""#!/usr/bin/env python3
import os, sys
from pathlib import Path
root, a = Path(os.environ["FAKE_S3"]), sys.argv[1:]
with open(root.parent / "calls.txt", "a") as fh:
    fh.write(" ".join(a) + "\n")
if os.environ.get("FAKE_S3_DOWN"):
    sys.exit("Your session has expired. Please reauthenticate using 'aws login'.")
if a[:3] == ["s3", "ls", "--recursive"]:
    want = a[3][len("s3://bkt/"):]
    hits = sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file() and str(p.relative_to(root)).startswith(want))
    for k in hits:
        size = 1621370224 if k.endswith(".safetensors") else (root / k).stat().st_size
        print(f"2026-11-15 07:53:11 {size:10d} {k}")
    sys.exit(0 if hits else 1)
if a[:3] == ["s3", "cp", "--only-show-errors"] and a[4:] == ["-"]:
    sys.stdout.buffer.write((root / a[3][len("s3://bkt/"):]).read_bytes())
    sys.exit(0)
sys.exit("not a read: " + " ".join(a))
"""
RUN = "RUN-1/2026-11-14__RUN-1__410m__twin"


class TestData(unittest.TestCase):
    def setUp(self):
        self.t = TempLab()
        base = Path(self.t.tmp.name)
        self.s3, bin_ = base / "s3", base / "bin"
        for k, v in {f"{RUN}/COMPLETE": "done", f"{RUN}/resolved.yaml": "ticket: RUN-1\n",
                     f"{RUN}/checkpoints/checkpoint-900/model.safetensors": "w", f"{RUN}/checkpoints/checkpoint-900/trainer_state.json": "{\"loss\": 1}",
                     f"{RUN}/checkpoints/checkpoint-10000/trainer_state.json": "{}", f"{RUN}/checkpoints/final/model.safetensors": "w",
                     f"{RUN}/keys.txt": "x\naws_secret_access_key = abcdefghij0123456789abcd\n", f"{RUN}/.env": "A=1",
                     f"{RUN}/plots/loss curve (1).png": "png", "base/a/config.json": "{}", "private/plan.txt": "not for the lab",
                     "RUN-1-notes/it's $(touch pwned).txt": "odd name"}.items():
            p = self.s3 / k
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(v)
        (self.s3 / RUN / "samples").mkdir()
        (self.s3 / RUN / "samples" / "step-1.jsonl.gz").write_bytes(gzip.compress(b'{"step": 1}\n' * 1000))
        bin_.mkdir()
        (bin_ / "aws").write_text(FAKE_AWS)
        (bin_ / "aws").chmod(0o755)
        self.saved = {k: os.environ.get(k) for k in ("PATH", "FAKE_S3", "FAKE_S3_DOWN")}
        os.environ.update(PATH=f"{bin_}:{os.environ['PATH']}", FAKE_S3=str(self.s3))
        self.store(folders=["RUN-*", "base/"])
        self.eid = self.t.ok("new", "a question", "--title", "Does it?", "--pool").split()[0]

    def tearDown(self):
        for k, v in self.saved.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
        self.t.cleanup()

    def store(self, **kw):
        self.t.ok("config", "data.stores.team", json.dumps(dict({"url": "s3://bkt"}, **kw)))

    def calls(self):
        p = self.s3.parent / "calls.txt"
        return p.read_text().splitlines() if p.exists() else []

    def runner(self, *args, ok=True, **kw):
        return (self.t.ok if ok else self.t.fails)(*args, role="runner", agent=f"runner-{self.eid}", **kw)

    def get(self, *refs, ok=True, more=()):
        return self.runner("data", "get", *refs, "--exp", self.eid, *more, ok=ok)

    def registered(self):
        p = self.t.home.exp_dir(self.eid) / "card.json"
        card = read_json(p)
        card.update(registered="2026-12-01T00:00:00Z", state="registered")
        p.write_text(json.dumps(card))

    def dir(self):
        return self.t.home.exp_dir(self.eid) / "data"

    # ------------------------------------------------------------ looking

    def test_it_lists_only_the_allowed_folders(self):
        out = self.runner("data", "find", "*", "--files")
        self.assertIn("base/a/config.json", out)
        self.assertNotIn("private", out)
        self.assertIn("nothing at team/private", self.runner("data", "ls", "team/private", ok=False))
        self.assertTrue(all("private" not in c for c in self.calls()))

    def test_find_shows_runs_with_their_saves_in_order(self):
        out = self.runner("data", "find", "run-1", "410M", "twin")
        self.assertIn(f"team/{RUN}  ", out)
        self.assertIn("complete", out)
        self.assertIn("saves: 900, 10000 (no weights), final", out)

    def test_every_role_may_look_but_only_an_experiments_own_agent_opens(self):
        self.t.ok("data", "ls", f"team/{RUN}", role="critic", agent="critic-1")
        self.t.ok("data", role="director", agent="director-h")
        for role in ("critic", "decider", "writer", "steward"):
            self.t.fails("data", "get", f"team/{RUN}/resolved.yaml", "--exp", self.eid, role=role, agent=role)
        self.get(f"team/{RUN}/resolved.yaml")
        self.assertIn("leased", self.t.fails("data", "get", f"team/{RUN}/resolved.yaml", "--exp", self.eid, role="runner", agent="runner-E999"))

    def test_the_listing_is_kept_and_survives_an_expired_login(self):
        self.runner("data", "find", "twin")
        n = len(self.calls())
        self.runner("data", "find", "twin")
        self.assertEqual(n, len(self.calls()))
        os.environ["FAKE_S3_DOWN"] = "1"
        out = self.t.ok("data", "find", "twin", now="2027-01-01T00:00:00Z")
        self.assertIn("1 found", out)
        self.assertIn("session has expired", out)

    def test_with_no_listing_at_all_it_says_why(self):
        os.environ["FAKE_S3_DOWN"] = "1"
        self.assertIn("session has expired", self.runner("data", "find", "twin", ok=False))

    def test_narrowing_the_folders_applies_at_once(self):
        self.runner("data", "find", "twin")
        self.store(folders=["base/"])
        self.assertIn("0 found", self.runner("data", "find", "twin"))
        self.get(f"team/{RUN}/resolved.yaml", ok=False)

    # ------------------------------------------------------------ opening

    def test_a_setup_file_opens_before_registration_and_is_recorded(self):
        path = Path(self.get(f"team/{RUN}/resolved.yaml").strip())
        self.assertEqual("ticket: RUN-1\n", path.read_text())
        self.assertFalse(path.stat().st_mode & stat.S_IWUSR)
        r = read_jsonl(self.dir() / "opened.jsonl")[0]
        self.assertEqual((f"team/{RUN}/resolved.yaml", "setup", f"runner-{self.eid}"), (r["ref"], r["kind"], r["by"]))
        self.assertNotIn("before_registration", r)
        self.assertIn("!opened.jsonl", (self.dir() / ".gitignore").read_text())
        self.assertIn("opened 1 stored file", (self.dir().parent / "LOG.md").read_text())
        self.assertIn("already here", self.get(f"team/{RUN}/resolved.yaml"))
        self.assertEqual(1, len(read_jsonl(self.dir() / "opened.jsonl")))

    def test_a_result_waits_for_registration(self):
        ref = f"team/{RUN}/checkpoints/checkpoint-900/trainer_state.json"
        self.assertIn("isn't registered", self.get(ref, ok=False))
        self.assertFalse(self.dir().exists())
        self.registered()
        self.get(ref)
        self.assertNotIn("before_registration", read_jsonl(self.dir() / "opened.jsonl")[0])

    def test_a_peek_shows_in_the_log(self):
        ref = f"team/{RUN}/checkpoints/checkpoint-900/trainer_state.json"
        self.get(ref, more=("--peek", "to learn the file's fields"))
        self.assertEqual("to learn the file's fields", read_jsonl(self.dir() / "opened.jsonl")[0]["before_registration"])
        self.assertIn("Before registration: to learn the file's fields", (self.dir().parent / "LOG.md").read_text())

    def test_registration_names_what_was_read_before_it(self):
        nid = self.t.narrative()
        self.eid = self.t.designed(nid)
        self.get(f"team/{RUN}/resolved.yaml")
        ref = f"team/{RUN}/checkpoints/checkpoint-900/trainer_state.json"
        self.get(ref, more=("--peek", "its noise sets the sample size"))
        self.t.ok("lease", self.eid, "--release", role="runner", agent=f"runner-{self.eid}")
        self.t.review_pass(self.eid)
        self.t.ok("register", self.eid)
        self.assertEqual([ref], read_json(self.dir().parent / "PREREG.json")["results_read_before"])
        self.assertIn(f"Stored results read before this: {ref}", (self.dir().parent / "LOG.md").read_text())

    def test_an_error_does_not_name_the_account(self):
        self.assertEqual("User: (account) is not authorized", data._why("User: arn:aws:iam::123456789012:user/someone is not\n authorized"))

    def test_a_pattern_opens_several(self):
        self.registered()
        self.assertEqual(2, len(self.get(f"team/{RUN}/checkpoints/*/trainer_state.json").splitlines()))

    def test_weights_logins_and_big_files_stay_closed(self):
        self.registered()
        self.assertIn("A job can read it", self.get(f"team/{RUN}/checkpoints/final/model.safetensors", ok=False))
        self.assertIn("login", self.get(f"team/{RUN}/.env", ok=False))
        err = self.get(f"team/{RUN}/keys.txt", ok=False)
        self.assertIn("line 2", err)
        self.assertNotIn("abcdefghij", err)
        self.assertFalse(self.dir().exists())
        self.store(folders=["RUN-*"], max_file_mb=0.000005)
        self.assertIn("over the", self.get(f"team/{RUN}/resolved.yaml", ok=False))
        self.store(folders=["RUN-*"], max_day_mb=0.00001)
        self.assertIn("a day", self.get(f"team/{RUN}/resolved.yaml", ok=False))

    def test_a_packed_file_is_saved_unpacked(self):
        ref = f"team/{RUN}/samples/step-1.jsonl.gz"
        self.assertIn("isn't registered", self.get(ref, ok=False))
        self.registered()
        path = Path(self.get(ref).strip())
        self.assertEqual("step-1.jsonl", path.name)
        self.assertEqual(1000, len(path.read_text().splitlines()))
        self.assertIn("already here", self.get(ref))
        self.store(folders=["RUN-*"], max_file_mb=0.001)  # small packed, too big unpacked
        path.unlink()
        self.assertIn("once unpacked", self.get(ref, ok=False))

    def test_names_that_are_training_files_not_logins(self):
        for k in ("a/tokenizer.json", "a/special_tokens_map.json", "a/added_tokens.json", "a/tokens_per_run.csv", "a/keyword_rates.csv",
                  "a/tokens.u16", "a/.gitattributes", "a/.cache/huggingface/x.metadata"):
            self.assertNotEqual("login", data.kind(k), k)
        for k in ("a/.netrc", "a/token", "a/hf_token.txt", "a/credentials.json", "a/id_rsa", "x/.ssh/config", "a/server.pem", "a/api_key.txt",
                  "a/.env", "a/.env.local", "a/.bash_history", "a/.aws/config", "a/.npmrc"):
            self.assertEqual("login", data.kind(k), k)

    # ------------------------------------------------------------ it only reads

    def test_an_odd_name_is_never_run(self):
        self.registered()
        self.get("team/RUN-1-notes/it's $(touch pwned).txt")
        self.get(f"team/{RUN}/plots/loss curve (1).png")
        self.assertEqual([], [p for p in Path(self.t.tmp.name).rglob("pwned*")])
        self.assertFalse(Path("pwned").exists())

    def test_what_is_not_listed_cannot_be_asked_for(self):
        self.registered()
        n = len(self.calls()) or 2
        for ref in ("team/private/plan.txt", "s3://bkt/private/plan.txt", "team/RUN-1/../private/plan.txt", "s3://other/x.json",
                    "team/RUN-1/x.json; aws s3 rm s3://bkt/x", "team/RUN-1/$(id).json"):
            self.get(ref, ok=False)
        self.assertTrue(all("cp" not in c for c in self.calls()), self.calls()[n:])

    def test_every_call_is_a_read(self):
        self.registered()
        self.get(f"team/{RUN}/resolved.yaml", f"team/{RUN}/checkpoints/checkpoint-900/trainer_state.json")
        self.runner("data", "ls", f"team/{RUN}", "--fresh")
        for c in self.calls():
            self.assertRegex(c, r"^s3 (ls --recursive s3://bkt/\S+|cp --only-show-errors s3://bkt/.+ -)$")

    def test_it_goes_through_the_host_that_has_the_login(self):
        self.t.ok("config", "compute.clusters.big", '{"host": "big.example", "submit": false}')
        seen, real = [], ops.ssh
        ops.ssh = lambda host, command, timeout=90: seen.append(host) or subprocess.run(["bash", "-c", command], capture_output=True, text=True)
        try:
            for via, host in (("big", "big.example"), ("elsewhere", "elsewhere")):
                self.store(folders=["RUN-*"], via=via)
                self.get(f"team/{RUN}/resolved.yaml", more=("--fresh",))
                self.assertEqual(host, seen[-1] if seen else "")
                (self.t.lab.state / "data" / "team.tsv.gz").unlink()
        finally:
            ops.ssh = real

    def test_only_the_researcher_allows_a_store(self):
        self.runner("config", "data.stores.team", '{"url": "s3://bkt", "folders": ["private/"]}', ok=False)
        self.t.fails("config", "data.stores.team", '{"url": "s3://bkt", "folders": ["private/"]}', role="director", agent="director-h")
        for bad in ({"url": "s3://bkt"}, {"url": "s3://bkt", "folders": ["../x"]}, {"url": "s3://bkt", "folders": ["/"]},
                    {"url": "s3://bkt", "folders": ["*"]}, {"url": "s3://bkt; rm", "folders": ["a/"]}, {"url": "bkt", "folders": ["a/"]}):
            self.t.fails("config", "data.stores.team", json.dumps(bad))
        self.assertEqual(["RUN-*", "base/"], self.t.lab.config["data"]["stores"]["team"]["folders"])

    # ------------------------------------------------------------ for jobs

    def test_a_job_gets_an_address_only_for_a_registered_experiment(self):
        ref = f"team/{RUN}/checkpoints/final"
        with self.assertRaisesRegex(LabError, "isn't registered"):
            data.for_job(self.t.home, self.eid, [ref])
        self.registered()
        got = data.for_job(self.t.home, self.eid, [ref])
        self.assertTrue(got and all(u == f"s3://bkt/{p[5:]}" and p.startswith(ref + "/") for u, p, _ in got), got)
        one = [(f"s3://bkt/{RUN}/resolved.yaml", f"team/{RUN}/resolved.yaml")]
        self.assertEqual(one, [x[:2] for x in data.for_job(self.t.home, self.eid, [f"s3://bkt/{RUN}/resolved.yaml", f"team/{RUN}/resolved.yam*"])], "once")
        for bad in ("team/private", "team/", "team/RUN-1/nope", f"team/{RUN}", f"team/{RUN}/checkpoints/fin"):
            with self.assertRaises(LabError):
                data.for_job(self.t.home, self.eid, [bad])  # the run's folder holds a .env

    def test_the_same_path_in_two_stores_is_two_files(self):
        self.registered()
        rows = [("RUN-1/x.json", 5, "2026-12-01T00:00:00Z")]
        store = lambda n: {"name": n, "bucket": n + "-bkt", "folders": ["RUN-*"]}
        real = data.stores, data.index
        data.stores, data.index = (lambda lab: {n: store(n) for n in ("a", "b")}), (lambda lab, s, fresh=False: (rows, "2026-12-01T00:00:00Z", ""))
        self.addCleanup(lambda: (setattr(data, "stores", real[0]), setattr(data, "index", real[1])))
        self.assertEqual(["s3://a-bkt/RUN-1/x.json", "s3://b-bkt/RUN-1/x.json"], [x[0] for x in data.for_job(self.t.home, self.eid, ["b/RUN-1", "a/RUN-1/*.json"])])

    def test_a_lab_without_stores_says_so(self):
        t = TempLab()
        try:
            self.assertIn("reads no stored files", t.ok("data"))
            self.assertIn("reads no stored files", t.fails("data", "ls", "team/x"))
        finally:
            t.cleanup()


if __name__ == "__main__":
    unittest.main()
