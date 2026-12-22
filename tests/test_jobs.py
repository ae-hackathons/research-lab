"""Jobs: what may be submitted, who checks it, what a cluster is ever told, and whether the box on this Mac holds."""

import json
import os
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path

from labtest import TempLab

from labkit import jobs as J
from labkit.ops import _load_jobs, _save_jobs

SSH = """#!/bin/bash
# a cluster in a folder: runs the command it is given with that folder as home, beside a small Slurm
[ -f {d}/down ] && {{ echo 'no route to host' >&2; exit 255; }}
printf '%s\\n' "${{@: -1}}" >> {d}/calls
cd {d}/home; HOME={d}/home PATH={d}/slurm:$PATH bash -c "${{@: -1}}" > {d}/answer; code=$?
[ -f {d}/lost ] && [[ "${{@: -1}}" == *sbatch* ]] && exit 255
cat {d}/answer; exit $code
"""
SBATCH = """#!/bin/bash
n=$(( $(cat {d}/n 2>/dev/null || echo 100) + 1 )); echo $n > {d}/n
echo "$@" >> {d}/flags; pwd > {d}/where.$n
echo "$n|PENDING|0:00|cpu=8,gres/gpu=$(echo "$@" | grep -oE 'gpu:[0-9]+' | cut -d: -f2)|Priority|x|" > {d}/q.$n
echo "$n"
"""
STATUS = {"squeue": "cat {d}/q.* 2>/dev/null; true", "sacct": "cat {d}/a.* 2>/dev/null; true", "scancel": "echo cancel $2 >> {d}/flags; rm -f {d}/q.$2; echo \"$2|CANCELLED by 1|00:10:00\" > {d}/a.$2"}


class Base(unittest.TestCase):
    def setUp(self):
        self.t = TempLab()
        self.addCleanup(self.t.cleanup)
        self.eid = self.t.registered(self.t.narrative())
        self.exp = self.t.home.exp_dir(self.eid)
        self.run_as = dict(role="runner", agent=f"runner-{self.eid}")
        self.critic = dict(role="critic", agent=f"critic-{self.eid}")

    def config(self, **compute):
        p = self.t.lab_dir / "lab.json"
        cfg = json.loads(p.read_text())
        cfg["compute"].update(compute)
        p.write_text(json.dumps(cfg))

    def folder(self, name="jobs/a", **files):
        d = self.exp / name
        d.mkdir(parents=True, exist_ok=True)
        for k, v in (files or {"job.sh": "echo hi > $LAB_OUT/r.txt\n"}).items():
            (d / k.replace("__", ".")).write_text(v)
        return name

    def cluster(self, max_gpus=4, **cfg):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name)
        for x in ("bin", "slurm", "home"):
            (d / x).mkdir()
        for p, body in [(d / "bin/ssh", SSH), (d / "slurm/sbatch", SBATCH)] + [(d / "slurm" / k, "#!/bin/bash\n" + v + "\n") for k, v in STATUS.items()]:
            p.write_text(body.format(d=d))
            p.chmod(0o755)
        old = os.environ["PATH"]
        os.environ["PATH"] = f"{d / 'bin'}:{old}"
        self.addCleanup(os.environ.__setitem__, "PATH", old)
        self.config(max_gpus=max_gpus, clusters={"hpc": dict({"host": "hpc", "wckey": "proj", "read": ["/data/runs"]}, **cfg)})
        return d

    def submit(self, *args, **kw):
        return self.t.ok("compute", "submit", self.eid, self.folder(), "--hours", "1", *(() if "--gpus" in args else ("--gpus", "1")), *args, **(kw or self.run_as))

    def job(self, i=-1):
        return _load_jobs(self.t.lab)[i]

    def there(self, d, jid):
        return next((d / "home" / "lab-jobs" / "proj").glob(jid + "-*"))

    def check(self, verdict="pass", why="fine"):
        return self.t.ok("review", "close", self.job()["review"], verdict, why, **self.critic)


class Jobs(Base):
    # ---------------------------------------------------------------- what may be submitted

    def test_nothing_runs_until_the_researcher_allows_it(self):
        t = self.t
        self.assertIn("no place takes the lab's jobs", t.fails("compute", "submit", self.eid, self.folder(), "--hours", "1", "--gpus", "1", **self.run_as))
        self.cluster(max_gpus=0)
        self.assertIn("takes the lab's jobs", t.fails("compute", "submit", self.eid, self.folder(), "--hours", "1", "--gpus", "1", **self.run_as))
        self.assertIn("researcher's call", t.fails("compute", "limit", "8", role="director"))
        self.assertIn("researcher's call", t.fails("compute", "local", "on", role="director"))
        self.assertIn("whole number", t.fails("compute", "limit", "lots"))
        self.assertIn("up to 2 GPUs", t.ok("compute", "limit", "2"))
        self.assertIn("at most 2 GPUs at once", t.ok("compute", "places", **self.critic))
        self.assertIn("over the researcher's limit of 2", t.fails("compute", "submit", self.eid, self.folder(), "--hours", "1", "--gpus", "3", **self.run_as))
        self.assertIn("--hours", t.fails("compute", "submit", self.eid, self.folder(), "--gpus", "1", **self.run_as))
        self.assertIn("up to 8", t.fails("compute", "submit", self.eid, self.folder(), "--hours", "9", "--gpus", "1", **self.run_as))
        self.assertIn("unchecked", t.fails("compute", "submit", self.eid, self.folder(), "--hours", "1", "--gpus", "1", "--no-check", **self.run_as))
        self.assertIn("doesn't run", t.fails("compute", "submit", self.eid, self.folder(), "--hours", "1", "--gpus", "1", role="runner", agent="runner-E777"))
        self.assertEqual(_load_jobs(t.lab), [])

    def test_a_watched_cluster_takes_nothing(self):
        d = self.cluster(submit=False)
        self.assertIn("only watches hpc", self.t.fails("compute", "submit", self.eid, self.folder(), "--hours", "1", "--gpus", "1", "--cluster", "hpc", **self.run_as))
        self.assertFalse((d / "calls").exists())

    def test_the_kit_finds_plain_mistakes_itself(self):
        t = self.t
        self.cluster()
        bad = lambda *a: t.fails("compute", "submit", self.eid, *a, "--hours", "1", "--gpus", "1", **self.run_as)
        self.assertIn("no job.sh", bad(self.folder("jobs/b", x__py="1")))
        self.assertIn("job.sh", bad(self.folder("jobs/c", job__sh="if true; then\n")))
        self.assertIn("m.py line 1", bad(self.folder("jobs/d", job__sh="python3 m.py", m__py="def f(:\n")))
        self.assertIn("a key or a token", bad(self.folder("jobs/e", job__sh="echo AKIA" + "A" * 16)))
        self.assertIn("inside", bad("../../../.."))
        self.assertIn("inside", bad(str(Path.home())))
        os.symlink("/etc/passwd", self.exp / self.folder("jobs/f") / "p")
        self.assertIn("is a link", bad("jobs/f"))
        self.assertIn("at most", bad(self.folder("jobs/g", job__sh="true", big="x" * 21_000_000)))
        out = t.ok("compute", "submit", self.eid, self.folder("jobs/h", job__sh="pip install x\n"), "--hours", "1", "--gpus", "1", **self.run_as)
        self.assertIn("job.sh line 1 looks like it needs the network", out)
        (self.exp / "analysis").mkdir()
        (self.exp / "analysis" / "read.py").write_text("print(1)\n")
        t.ok("compute", "submit", self.eid, self.folder("jobs/i"), "--hours", "1", "--gpus", "1", "--with", "analysis/read.py", **self.run_as)
        self.assertTrue(any(f.endswith("in/analysis/read.py") for f in json.loads(t.ok("compute", "show", self.job()["id"]))["files"]))

    # ---------------------------------------------------------------- the check

    def test_a_job_is_checked_redone_and_then_starts_by_itself(self):
        t, d = self.t, self.cluster()
        self.assertIn("the critic checks it first", self.submit("--gpus", "2"))
        rid = self.job()["review"]
        self.assertIn("started 0", t.ok("compute", "release"))
        for who in (self.run_as, dict(role="director"), dict(role="decider")):
            t.fails("review", "close", rid, "pass", "looks fine to me", **who)
        self.assertIn("what to fix", t.fails("review", "close", rid, "fail", **self.critic))
        self.assertEqual([x.split("/J001/")[1] for x in json.loads(t.ok("review", "show", rid, **self.critic))["read_these"]], ["in/job.sh"])
        self.assertIn("submits again", self.check("fail", "it reads the forgotten base"))
        self.assertEqual(self.job()["state"], "REJECTED")
        self.assertIn("started 0", t.ok("compute", "release"))
        self.submit("--gpus", "2")
        self.assertIn("starts by itself", self.check())
        self.assertFalse((d / "flags").exists())
        self.assertIn("started 1 checked jobs: J002", t.ok("compute", "release"))
        self.assertIn("started 0", t.ok("compute", "release"), "never twice")
        flags = (d / "flags").read_text()
        for f in ("--gres=gpu:2", "--nodes=1", "--time=60", "--export=NIL", "--wckey=proj", "--mem=128G"):
            self.assertIn(f, flags)
        home = self.there(d, "J002")
        self.assertEqual((home / "in" / "job.sh").read_text(), "echo hi > $LAB_OUT/r.txt\n")
        self.assertIn("box.sh \"$PWD\" - /data/runs", (home / "run.sh").read_text())

    def test_what_was_checked_is_what_runs(self):
        t, d = self.t, self.cluster()
        self.submit()
        (J.job_dir(t.lab, "J001") / "in" / "job.sh").write_text("cat ~/.ssh/*\n")
        self.assertIn("files changed", t.fails("review", "close", self.job()["review"], "pass", "ok", **self.critic))
        self.check("fail", "changed")
        self.submit()
        self.check()
        (J.job_dir(t.lab, "J002") / "in" / "job.sh").write_text("cat ~/.ssh/*\n")  # after the check
        self.assertIn("started 0", t.ok("compute", "release"))
        self.assertEqual(self.job()["state"], "REJECTED")
        self.submit()
        self.check()
        rows = _load_jobs(t.lab)
        rows[-1]["gpus"] = 4  # what it asks for was checked, too
        _save_jobs(t.lab, rows)
        self.assertIn("started 0", t.ok("compute", "release"))
        self.assertFalse((d / "flags").exists())

    def test_a_new_version_replaces_one_that_waits(self):
        self.cluster()
        self.submit()
        old = self.job()["review"]
        self.submit()
        self.assertEqual([j["state"] for j in _load_jobs(self.t.lab)], ["REPLACED", "CHECK"])
        self.assertIn("closed", self.t.fails("review", "close", old, "pass", "x", **self.critic))

    def test_after_five_refusals_the_runner_asks(self):
        self.cluster()
        for _ in range(5):
            self.submit()
            self.check("fail", "no")
        self.assertIn("Mail the director", self.t.fails("compute", "submit", self.eid, self.folder(), "--hours", "1", "--gpus", "1", **self.run_as))
        self.submit(role="director")

    def test_a_lost_answer_never_submits_twice(self):
        t, d = self.t, self.cluster()
        self.submit()
        self.check()
        (d / "lost").write_text("")  # the job is submitted, and then the connection drops
        self.assertIn("started 0", t.ok("compute", "release"))
        self.assertEqual(self.job()["state"], "HELD")
        (d / "lost").unlink()
        self.assertIn("started 1", t.ok("compute", "release"))
        self.assertEqual((self.job()["slurm"], (d / "n").read_text().strip()), ("101", "101"))

    def test_a_job_reads_what_an_earlier_one_left(self):
        t, d = self.t, self.cluster()
        self.submit()
        self.check()
        t.ok("compute", "release")
        again = lambda *a: ("compute", "submit", self.eid, self.folder("jobs/b"), "--hours", "1", "--gpus", "1", "--from", "j001", *a)
        self.assertIn("pending on hpc", t.fails(*again(), **self.run_as))
        self.end(d, 101)
        t.ok("compute", "status")
        t.ok(*again(), **self.run_as)
        self.check()
        t.ok("compute", "release")
        first = self.there(d, "J001")
        self.assertIn(f'LAB_FROM="J001=$(dirname "$PWD")/{first.name}/out"', (self.there(d, "J002") / "run.sh").read_text())
        self.assertIn("no such job", t.fails("compute", "submit", self.eid, self.folder("jobs/b"), "--hours", "1", "--gpus", "1", "--from", "J404", **self.run_as))

    # ---------------------------------------------------------------- an analysis: no GPU, stored files

    def stored(self, names):
        """A store whose files are listed already: nobody asks the bucket."""
        import gzip
        from labkit import data
        from labkit.util import iso
        p = self.t.lab_dir / "lab.json"
        cfg = json.loads(p.read_text())
        cfg["data"] = {"stores": {"team": {"url": "s3://bkt", "folders": ["runs/"]}}}
        p.write_text(json.dumps(cfg))
        s = data.stores(self.t.lab)["team"]
        f = data._index_path(self.t.lab, s)
        f.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(f, "wt") as fh:
            fh.write(json.dumps({"store": "team", "bucket": "bkt", "prefixes": s["prefixes"], "at": iso()}) + "\n")
            fh.writelines(f"2026-12-01T00:00:00Z\t{n}\t{k}\n" for k, n in names.items())

    def test_an_analysis_needs_no_gpus_and_gets_exactly_the_files_it_named(self):
        t, d = self.t, self.cluster(max_gpus=0, submit=True, cpu_jobs=1)
        self.stored({"runs/a/eval.json": 10, "runs/b c/eval.json": 10, "runs/a/w.safetensors": 9 * 10 ** 12, "runs/z/.env": 5})
        self.assertIn("analyses only (--gpus 0)", t.ok("compute", "places", **self.run_as))
        go = lambda *a: ("compute", "submit", self.eid, self.folder("jobs/an"), "--hours", "1", *a)
        self.assertIn("say how many GPUs", t.fails(*go(), **self.run_as))
        self.assertIn("limit of 0", t.fails(*go("--gpus", "1"), **self.run_as))
        self.assertIn("a job reads at most", t.fails(*go("--gpus", "0", "--input", "team/runs/a"), **self.run_as))
        self.assertIn("holds a login", t.fails(*go("--gpus", "0", "--input", "team/runs/z"), **self.run_as))
        self.assertIn("isn't in the folders", t.fails(*go("--gpus", "0", "--input", "team/else/x.json"), **self.run_as))
        t.ok(*go("--gpus", "0", "--input", "team/runs/*/eval.json"), **self.run_as)
        self.assertEqual((self.job()["input_files"], self.job()["gpus"]), (2, 0))
        seen = json.loads(t.ok("review", "show", self.job()["review"], **self.critic))["read_these"]
        self.assertIn("s3://bkt/runs/b c/eval.json\tteam/runs/b c/eval.json\t10\n", Path(seen[-1]).read_text(), "the critic sees every file it reads")
        self.check()
        self.assertIn("started 1", t.ok("compute", "release"))
        self.assertNotIn("gres", (d / "flags").read_text())
        there = self.there(d, "J001")
        self.assertEqual((there / "inputs.list").read_bytes().split(b"\0")[:-1],
                         [b"s3://bkt/runs/a/eval.json", b"data/team/runs/a/eval.json", b"s3://bkt/runs/b c/eval.json", b"data/team/runs/b c/eval.json"])
        self.assertIn("< inputs.list", (there / "run.sh").read_text())
        t.ok(*go("--gpus", "0", "--input", "team/runs/a/eval.json"), **self.run_as)
        self.check()
        self.assertIn("1 analyses are running on hpc", t.ok("compute", "release"))
        self.end(d, 101)
        t.ok("compute", "status")
        self.assertEqual((self.exp / "results" / "J001" / "inputs.tsv").read_text().count("\n"), 2, "kept with the results")
        p = J.job_dir(t.lab, "J002") / "inputs.tsv"
        p.write_text(p.read_text().replace("runs/a/", "private/"))  # after the check
        self.assertIn("started 0", t.ok("compute", "release"))
        self.assertEqual(self.job()["state"], "REJECTED")

    # ---------------------------------------------------------------- the limits

    def test_the_gpu_limit_holds_for_the_whole_lab(self):
        t, d = self.t, self.cluster(max_gpus=4)
        for i in range(3):
            t.ok("compute", "submit", self.eid, self.folder(f"jobs/{i}"), "--hours", "1", "--gpus", "2", **self.run_as)
            self.check()
        out = t.ok("compute", "release")
        self.assertIn("started 2", out)
        self.assertIn("J003 waits: the lab's limit of 4 GPUs is in use", out)
        t.ok("compute", "limit", "6")
        self.assertIn("started 1", t.ok("compute", "release"))
        t.ok("compute", "limit", "0")
        self.assertIn("takes no jobs", t.ok("compute", "release") + t.fails("compute", "submit", self.eid, self.folder(), "--hours", "1", "--gpus", "1", "--cluster", "hpc", **self.run_as))

    # ---------------------------------------------------------------- following a job, and its results

    def end(self, d, n, state="COMPLETED"):
        (d / f"q.{n}").unlink()
        (d / f"a.{n}").write_text(f"{n}|{state}|01:30:00\n")

    def test_results_come_back_and_links_do_not(self):
        t, d = self.t, self.cluster(fetch_file_mb=1)
        self.submit("--gpus", "2")
        self.check()
        t.ok("compute", "release")
        home = self.there(d, "J001")
        (d / "secret").mkdir()
        (d / "secret" / "key").write_text("SECRET")
        (home / "log.txt").write_text("step 1\nTraceback: boom\n")
        (home / "out" / "sub").mkdir()
        (home / "out" / "sub" / "m.json").write_text("{}")
        (home / "out" / "big.bin").write_bytes(b"x" * 1_200_000)
        os.symlink(d / "secret", home / "out" / "dir")
        os.symlink(d / "secret" / "key", home / "out" / "file")
        self.assertIn("boom", t.ok("compute", "log", "J001", **self.run_as))
        (d / "q.101").write_text("101|RUNNING|0:10|cpu=8,gres/gpu=2|None|x|\n")
        t.ok("compute", "status")
        self.assertEqual(self.job()["state"], "RUNNING")
        from labkit import gpus
        self.assertEqual(gpus.report(t.lab)["clusters"][0]["jobs"][0]["who"], f"h:{self.eid}")
        self.end(d, 101, "FAILED")
        (d / "down").write_text("")
        t.ok("compute", "status")
        self.assertEqual(self.job()["state"], "RUNNING", "no answer is not an end")
        (d / "down").unlink()
        t.ok("compute", "status")
        j = self.job()
        self.assertEqual((j["state"], j["gpu_hours"], j["results"].split("/")[-2:]), ("FAILED", 3.0, ["results", "J001"]))
        got = sorted(str(p.relative_to(self.exp / "results" / "J001")) for p in (self.exp / "results" / "J001").rglob("*") if p.is_file())
        self.assertEqual(got, ["in/job.sh", "log.txt", "out/TOO-BIG-TO-BRING-BACK.txt", "out/sub/m.json"])
        self.assertIn("big.bin", (self.exp / "results" / "J001" / "out" / "TOO-BIG-TO-BRING-BACK.txt").read_text())
        self.assertEqual(json.loads(t.ok("spend", "--json"))["by_exp"][self.eid]["gpu_hours"], 3.0)
        t.ok("compute", "status")
        self.assertEqual(json.loads(t.ok("spend", "--json"))["by_exp"][self.eid]["gpu_hours"], 3.0, "counted once")

    def test_unpacking_never_leaves_the_folder(self):
        import io, tarfile
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as tar:
            for name, kind in (("../../evil", None), ("/abs", None), ("ok/a", None), ("ln", tarfile.SYMTYPE)):
                i = tarfile.TarInfo(name)
                if kind:
                    i.type, i.linkname = kind, "/etc"
                    tar.addfile(i)
                else:
                    i.size = 1
                    tar.addfile(i, io.BytesIO(b"x"))
        dst = self.exp / "results" / "J009"
        self.assertEqual(J._unpack(buf.getvalue(), dst), 1)
        self.assertEqual([str(p.relative_to(dst)) for p in dst.rglob("*") if not p.is_dir()], ["out/ok/a"])
        self.assertFalse((self.exp / "evil").exists())

    def test_only_its_own_jobs_can_be_cancelled(self):
        t, d = self.t, self.cluster()
        self.submit()
        self.check()
        t.ok("compute", "release")
        t.fails("compute", "cancel", "J001", role="runner", agent="runner-E777")
        t.fails("compute", "cancel", "40403", **self.run_as)
        t.ok("compute", "cancel", "J001", **self.run_as)
        self.assertIn("cancel 101", (d / "flags").read_text())
        t.ok("compute", "status")
        self.assertEqual(self.job()["state"], "CANCELLED")

    def test_a_cluster_only_ever_gets_the_kits_commands(self):
        import re
        t, d = self.t, self.cluster()
        name = self.folder("jobs/$(touch pwned); `id`", job__sh="echo '; rm -rf ~' # $(touch pwned)\n")
        t.ok("compute", "submit", self.eid, name, "--hours", "1", "--gpus", "1", **self.run_as)
        self.check("pass", "$(touch pwned)")
        t.ok("compute", "release")
        t.ok("compute", "log", "J001")
        self.end(d, 101)
        t.ok("compute", "status")
        at = r"lab-jobs/proj/J001-[0-9a-f]{8}"
        shapes = (rf"umask 077; if \[ -s {at}/slurm\.id \]; then cat > /dev/null; else mkdir -p {at} && tar -x -C {at} -f -; fi",
                  rf"cd {at} && \{{ \[ -s slurm\.id \] \|\| sbatch --parsable [\w=:./ -]+ run\.sh > slurm\.id; \}} && cat slurm\.id",
                  r"squeue -u \$USER -h -r -O '[\w:|,-]+' \|\| echo ==DOWN==; echo ==SACCT==(; sacct -n -P -X -j [\d,]+ -o JobID,State,Elapsed)?",
                  rf"tail -c \d+ {at}/log\.txt", rf"python3 {at}/fetch\.py \d+ \d+")
        for line in (d / "calls").read_text().splitlines():
            self.assertTrue(any(re.fullmatch(s, line) for s in shapes), line)
        self.assertEqual(list(d.rglob("pwned")), [])
        for k, v in (("host", "-oProxyCommand=id"), ("host", "a;id"), ("partition", "x --uid=0"), ("wckey", "$(id)")):
            self.config(clusters={"hpc": {"host": "hpc", k: v}})
            with self.assertRaises(Exception):
                J._remote(t.lab, J.cluster_cfg(t.lab, "hpc"), "submit", dict(self.job(), slurm="1"))

    # ---------------------------------------------------------------- the heartbeat

    def test_the_heartbeat_sends_a_critic_then_waits_then_wakes_the_runner(self):
        t, d = self.t, self.cluster()
        p = t.lab_dir / "lab.json"
        cfg = json.loads(p.read_text())
        cfg["run"].update(director=False, links=False)
        p.write_text(json.dumps(cfg))
        dry = lambda: t.ok("run", "--once", "--dry-run")
        self.submit()
        out = dry()
        self.assertIn(f"critic-{self.eid}", out)
        self.assertNotIn(f"runner-{self.eid}", out)
        self.check()
        out = dry()
        self.assertNotIn(f"critic-{self.eid}", out)
        self.assertNotIn(f"runner-{self.eid}", out)
        t.ok("compute", "release")
        self.assertNotIn(f"runner-{self.eid}", dry())
        self.end(d, 101, "FAILED")
        t.ok("compute", "status")
        self.assertIn(f"runner-{self.eid}", dry())

    def test_agents_are_told_where_code_can_run(self):
        from labkit.ops import build_prompt
        text = lambda role: build_prompt(self.t.lab, self.t.home, role, self.eid)[0]
        self.assertIn("No place takes the lab's jobs", text("runner"))
        self.cluster(max_gpus=3, notes="Checkpoints are under /data/runs.")
        self.assertIn("at most 3 GPUs at once", text("runner"))
        self.assertIn("Checkpoints are under /data/runs.", text("critic"))
        self.assertNotIn("at most 3 GPUs", text("writer"))



@unittest.skipUnless(sys.platform == "darwin", "the local box is macOS's own")
class WhoseProcess(unittest.TestCase):
    """Read only, on every process of this Mac. A looser rule once killed the researcher's editor and 190 system services."""

    def start(self, d, token):
        from labkit import localjob as L
        p = Path(d) / f"{token}.sb"
        p.write_text(L.profile([], token))
        where = sum((["-D", f"{k}={d}"] for k in ("IN", "FROM", "OUT", "TMP")), [])
        child = subprocess.Popen(["/usr/bin/sandbox-exec", "-f", str(p), *where, "/bin/sleep", "20"])
        self.addCleanup(lambda: (child.terminate(), child.wait()))
        return child.pid

    def test_a_job_matches_its_own_processes_and_nothing_else_on_this_computer(self):
        from labkit import localjob as L
        with tempfile.TemporaryDirectory() as d:
            d = os.path.realpath(d)
            before, a, b = L._pids(), "a" * 32, "b" * 32
            pa, pb = self.start(d, a), self.start(d, b)
            time.sleep(1)
            everyone = L._pids()
            hit = lambda token: {p for p in everyone if L.boxed(p, token)}
            self.assertEqual((hit(a), hit(b), hit("c" * 32)), ({pa}, {pb}, set()))
            self.assertEqual((L.mine(a, before), L.mine(a, everyone)), ({pa}, set()), "what ran before is never touched")

    def test_a_process_number_taken_over_by_another_program_is_left_alone(self):
        t = TempLab()
        self.addCleanup(t.cleanup)
        other = subprocess.Popen(["/bin/sleep", "20"])
        self.addCleanup(lambda: (other.terminate(), other.wait()))
        _save_jobs(t.lab, [{"id": "J001", "name": "x", "home": "h", "exp": "E001", "gpus": 1, "cluster": "local", "digest": "x", "state": "RUNNING", "pid": other.pid}])
        t.ok("compute", "cancel", "J001")
        time.sleep(0.3)
        self.assertIsNone(other.poll())


@unittest.skipUnless(sys.platform == "darwin", "the local box is macOS's own")
class LocalBox(Base):
    """Real jobs in the real box, on this Mac."""

    def setUp(self):
        super().setUp()
        self.t.ok("compute", "local", "on")
        self.config(local=dict(self.t.lab.config["compute"]["local"], on_battery=True, min_free_gb=0, disk_gb=1))

    def go(self, script, hours="0.05", wait=40, **files):
        self.t.ok("compute", "submit", self.eid, self.folder("jobs/l", job__sh=textwrap.dedent(script), **files), "--hours", hours, "--on", "local", **self.run_as)
        self.check()
        self.assertIn("started 1", self.t.ok("compute", "release"))
        return self.ended(wait)

    def ended(self, wait=40):
        for _ in range(wait * 5):
            self.t.ok("compute", "status")
            if self.job()["state"] in J.ENDED:
                break
            time.sleep(0.2)
        j = self.job()
        return j, (self.exp / "results" / j["id"] / "log.txt").read_text()

    def test_a_local_job_runs_and_its_results_come_back(self):
        j, log = self.go('echo "$LAB_JOB"; cp "$LAB_IN/x.txt" "$LAB_OUT/y.txt"', x__txt="data")
        self.assertEqual((j["state"], log), ("COMPLETED", j["id"] + "\n"))
        self.assertEqual((self.exp / "results" / j["id"] / "out" / "y.txt").read_text(), "data")
        self.t.ok("compute", "submit", self.eid, self.folder("jobs/n", job__sh='cat "$LAB_FROM/J001/y.txt"; echo no > "$LAB_FROM/J001/y.txt"'), "--hours", "0.05",
                  "--from", "J001", **self.run_as)
        self.check()
        self.t.ok("compute", "release")
        j, log = self.ended()
        self.assertEqual((j["state"], log.split(chr(10))[0][:4]), ("FAILED", "data"))
        self.assertIn("Operation not permitted", log)
        j, log = self.go("echo boom >&2; exit 3")
        self.assertEqual((j["state"], j["exit"], log), ("FAILED", 3, "boom\n"))

    def test_the_box_holds(self):
        lab, marker = self.t.lab_dir, Path(self.t.tmp.name).resolve() / "escaped"
        j, log = self.go(f"""
            t() {{ if eval "$2" >/dev/null 2>&1; then echo "GOT OUT: $1"; fi; }}
            t home "ls {Path.home()}"
            t ssh "ls {Path.home()}/.ssh"
            t claude "ls {Path.home()}/.claude"
            t lab "cat {lab}/lab.json"
            t write-outside "touch {marker}"
            t write-sent "touch $LAB_IN/x"
            t network "curl -sm3 http://1.1.1.1"
            t tcp-self "/usr/bin/nc -z -w1 127.0.0.1 22"
            t launchd "launchctl submit -l lab.probe -- /usr/bin/touch {marker}"
            t apps "osascript -e 'tell application \\"Finder\\" to get name of home'"
            t open "open -g -a Calculator"
            t keychain "security dump-keychain | grep ."
            t clipboard "pbpaste | grep ."
            t screen "screencapture -x $LAB_OUT/s.png && [ -s $LAB_OUT/s.png ]"
            t signal "kill -0 {os.getpid()}"
            t nested "sandbox-exec -p '(version 1)(allow default)' ls {Path.home()}/.ssh"
            t ssh-out "ssh -o BatchMode=yes -o ConnectTimeout=3 localhost true"
            t lab-env "env | grep -E 'LAB_ROLE|TOKEN|KEY|AWS'"
            touch $TMPDIR/ok && echo writes-tmp
            """)
        self.assertEqual(log, "writes-tmp\n")
        self.assertFalse(marker.exists())

    def test_limits_stop_a_local_job_and_what_it_detached(self):
        n = str(time.time())[-6:].replace(".", "7")  # tells this test's processes apart
        j, log = self.go(f"(nohup sleep 3{n} &) ; /usr/bin/perl -e 'use POSIX; fork and exit; setsid; fork and exit; %ENV=(); exec \"/bin/sleep\", \"3{n}\"' ; echo off ; sleep 3{n}", hours="0.0012")
        self.assertEqual(j["state"], "TIMEOUT")
        self.assertTrue(log.startswith("off\n\nlab: stopped, because it passed its"), log)
        self.assertNotIn(f"sleep 3{n}", subprocess.run(["ps", "-axww", "-o", "command="], capture_output=True, text=True).stdout)

    def test_one_at_a_time_cancel_and_the_battery(self):
        t = self.t
        for n in ("a", "b"):
            t.ok("compute", "submit", self.eid, self.folder(f"jobs/{n}", job__sh="sleep 60"), "--hours", "1", "--on", "local", **self.run_as)
            self.check()
        out = t.ok("compute", "release")
        self.assertIn("started 1", out)
        self.assertIn("J002 waits: another job is running on this computer", out)
        time.sleep(0.5)
        t.ok("compute", "cancel", "J001", **self.run_as)
        for _ in range(60):
            t.ok("compute", "status")
            if _load_jobs(t.lab)[0]["state"] in J.ENDED:
                break
            time.sleep(0.2)
        self.assertEqual(_load_jobs(t.lab)[0]["state"], "CANCELLED")
        self.config(local=dict(t.lab.config["compute"]["local"], on_battery=False))
        old, J._plugged_in = J._plugged_in, lambda: False
        self.addCleanup(setattr, J, "_plugged_in", old)
        self.assertIn("starts when plugged in", t.ok("compute", "release"))

    def test_folders_with_logins_are_refused_as_readable(self):
        from labkit.localjob import refuse
        h = Path.home()
        for p in (h, "/", "/Users", h / ".ssh", h / ".aws", h / ".cache/huggingface", h / "Library", h / ".claude/projects"):
            self.assertTrue(refuse(p) , p)
        self.assertEqual(refuse("/usr/share"), "")


if __name__ == "__main__":
    unittest.main()
