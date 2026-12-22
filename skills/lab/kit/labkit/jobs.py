"""Jobs: the one way an experiment's code runs (docs/14).

An agent writes a folder with a job.sh in its experiment and submits it. The kit freezes a copy, finds the plain mistakes
itself, and opens a check for the critic. A job that passes starts by itself, within the researcher's limits, on a cluster or
on this computer, in a box that holds only its own files and the paths the researcher listed, read-only (box.sh, box.sb).
Its log and results come back to the experiment's folder. A changed job is a new job, and is checked again.

Agents never type a cluster command. The kit builds each one here: send, submit, status, log, fetch, cancel (`_remote`).
"""

from __future__ import annotations

import ast
import hashlib
import io
import os
import platform
import re
import shlex
import signal as _signal
import subprocess
import sys
import tarfile
from pathlib import Path

from . import gpus as gpu_use
from .model import caller, norm_exp_id
from .ops import _alive, _CHILDREN, _clusters, _load_jobs, _save_jobs, jobs_path
from .util import append_jsonl, clean, die, file_lock, hours_since, iso, read_json, sha256_bytes, slugify, write_json

KIT_FILES = Path(__file__).resolve().parent
LIVE = ("RUNNING", "PENDING")                          # on a machine, or in its queue
BUSY = LIVE + ("HELD", "FETCHING")                      # the runner has nothing to do but wait
ENDED = ("COMPLETED", "FAILED", "CANCELLED", "TIMEOUT", "OUT_OF_MEMORY", "NODE_FAIL", "PREEMPTED")
MAX_FILES, MAX_MB = 400, 20                             # what one job may send
MAX_INPUTS = 5000                                       # stored files one job may read
REJECTED_IN_A_ROW = 5                                   # then the runner asks the director instead of trying again
CLUSTER = {"max_hours": 8, "cpus_per_gpu": 8, "memory_gb_per_gpu": 64, "disk_gb": 100, "fetch_mb": 100, "fetch_file_mb": 25, "input_gb": 200, "cpu_jobs": 4}
LOCAL = {"gpus": 0, "jobs": 1, "max_hours": 2, "memory_gb": 0, "disk_gb": 20, "min_free_gb": 20, "on_battery": False}


# ---------------------------------------------------------------- where jobs may run

def local_cfg(lab):
    c = dict(LOCAL, **((lab.config.get("compute") or {}).get("local") or {}))
    if c["gpus"] and not c["memory_gb"]:
        c["memory_gb"] = int(_ram_gb() * 0.6)
    return c


def _ram_gb():
    return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2 ** 30


def local_on(lab):
    return bool(local_cfg(lab)["gpus"])


def max_gpus(lab):
    """The most GPUs the lab's jobs may hold on clusters at once, all clusters together. 0: none."""
    return int((lab.config.get("compute") or {}).get("max_gpus") or 0)


def gpu_cap(lab, c):
    """The most GPUs one job may ask for on this cluster."""
    return min(max_gpus(lab), int(c.get("cap") or 0) or max_gpus(lab))


def cluster_cfg(lab, name):
    c = _clusters(lab).get(name) or die(f"no cluster {name} in lab.json compute.clusters")
    return dict(CLUSTER, **c)


def open_places(lab):
    """The names of the places that take the lab's jobs now."""
    out = [k for k, c in _clusters(lab).items() if gpu_use.takes_jobs(c) and (max_gpus(lab) or c.get("submit") is True)]  # with no GPUs allowed: analyses, where the researcher said so
    return out + (["local"] if local_on(lab) else [])


def describe_mac():
    """This computer, for the agents who design for it."""
    def out(*cmd):
        try:
            return subprocess.run(cmd, capture_output=True, text=True, timeout=30).stdout
        except (OSError, subprocess.TimeoutExpired):
            return ""
    mem = _ram_gb()
    cores = re.search(r"Total Number of Cores: (\d+)", out("system_profiler", "SPDisplaysDataType"))
    chip = out("sysctl", "-n", "machdep.cpu.brand_string").strip() or platform.processor()
    return {"about": f"{chip}, {cores.group(1) + '-core GPU, ' if cores else ''}{mem:.0f} GB of memory shared by the CPU and the GPU", "memory_gb": int(mem * 0.6)}


def places(lab):
    """Where code can run and what fits there, as lines: agents read this before they design an experiment."""
    out = []
    for name in open_places(lab):
        c = local_cfg(lab) if name == "local" else cluster_cfg(lab, name)
        if name == "local":
            out.append(f"- local, this computer: {c.get('about') or 'a Mac'}. The GPU is reached through Metal (PyTorch device \"mps\"): no CUDA, no float64 on "
                       f"the GPU. {c['jobs']} job at a time, at most {c['max_hours']:g} h and {c['memory_gb']:g} GB of memory each"
                       + ("" if c["on_battery"] else ", and only while it is plugged in") + ".")
        else:
            cap = gpu_cap(lab, c)
            out.append(f"- {name}: " + (f"at most {cap} GPUs at once for the whole lab's jobs" if cap else "no GPUs, so analyses only (--gpus 0)") +
                       f", {c['max_hours']:g} h a job. A job gets {c['cpus_per_gpu']} CPUs and {c['memory_gb_per_gpu']:g} GB of memory a GPU; an analysis, with no GPU, gets the same once. "
                       f"At most {c['cpu_jobs']} analyses at once. Stored files named with --input are copied in, up to {c['input_gb']:g} GB a job.")
        out += [f"  {x}" for x in ([c["notes"]] if c.get("notes") else []) + ([f"Python: {c['python']} ($LAB_PYTHON in a job)."] if c.get("python") else []) +
                ([f"Readable in a job: {', '.join(c['read'])}."] if c.get("read") else ["Nothing is readable in a job but its own files."])]
    return out


def places_text(lab):
    ls = places(lab)
    if not ls:
        return ["No place takes the lab's jobs now, so code runs only when the researcher runs it (RUN-step<n>.md)."]
    return ["Where the lab's jobs can run. A job has no network and no logins, whichever place it runs in:"] + ls + \
        ["Design each experiment for the place it will run in, and say which. One that runs on this computer is designed for it: small models, short runs, "
         "float32. Anything that needs more goes to a cluster, or gets smaller."]


# ---------------------------------------------------------------- packing and the kit's own check

SECRET = re.compile(r"AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY|\bhf_[A-Za-z0-9]{30,}|\bsk-[A-Za-z0-9_-]{20,}|\bgh[pousr]_[A-Za-z0-9]{30,}|aws_secret_access_key\s*=")
NO_NET = re.compile(r"^(?!\s*#).*(?:\b(?:sbatch|srun|scancel|ssh|scp|rsync|curl|wget|git clone|git pull|pip install|uv (?:run|sync|pip)|aws s3)\b|\bmlflow\.(?:set_tracking_uri|start_run|log_)|\bwandb\.init)", re.M)


def gather(expdir, folder, extra=()):
    """{path in the job: bytes}: the job's folder, and any other files of the experiment named with --with."""
    expdir = expdir.resolve()
    src = (expdir / folder) if not Path(folder).is_absolute() else Path(folder)
    if src.name == "job.sh":
        src = src.parent
    if not src.is_dir() or src.resolve() == expdir or expdir not in src.resolve().parents:
        die(f"name a folder inside {expdir.name} that holds job.sh, for example jobs/score")
    todo = [(p, p.relative_to(src)) for p in sorted(src.rglob("*"))]
    for x in extra:
        p = expdir / x
        if expdir not in p.resolve().parents or not p.exists():
            die(f"--with {x}: no such file in {expdir.name}")
        todo += [(q, q.relative_to(expdir)) for q in (sorted(p.rglob("*")) if p.is_dir() else [p])]
    files, size = {}, 0
    for p, rel in todo:
        if p.is_symlink():
            die(f"{rel} is a link; a job holds plain files only")
        if not p.is_file() or "__pycache__" in rel.parts or p.name == ".DS_Store":
            continue
        size += p.stat().st_size
        files[str(rel)] = p
        if len(files) > MAX_FILES or size > MAX_MB * 1e6:
            die(f"a job sends at most {MAX_FILES} files and {MAX_MB} MB; large inputs belong in the place's readable paths")
    return {k: p.read_bytes() for k, p in files.items()}


def inspect(files):
    """(problems that stop it, warnings), found without running anything."""
    bad, warn = [], []
    if "job.sh" not in files:
        return ["there is no job.sh: it is what the job runs, with bash"], []
    for rel, data in files.items():
        text = data.decode("utf-8", "replace")
        if SECRET.search(text):
            bad.append(f"{rel} holds what looks like a key or a token")
        if rel.endswith(".py"):
            try:
                ast.parse(text)
            except (SyntaxError, ValueError) as e:
                bad.append(f"{rel} line {getattr(e, 'lineno', '?')}: {getattr(e, 'msg', e)}")
        elif rel.endswith((".sh", ".bash")):
            r = subprocess.run(["bash", "-n"], input=data, capture_output=True)
            if r.returncode:
                bad.append(f"{rel}: {r.stderr.decode(errors='replace').strip().splitlines()[0][:200]}")
        if rel.endswith((".py", ".sh", ".bash")):
            m = NO_NET.search(text)
            if m:
                warn.append(f"{rel} line {text[:m.end()].count(chr(10)) + 1} looks like it needs the network, a login or Slurm, which a job doesn't have: {m.group(0).strip()[:100]}")
    sh = files["job.sh"].decode("utf-8", "replace")
    if "LAB_OUT" not in sh and not any("LAB_OUT" in d.decode("utf-8", "replace") for k, d in files.items() if k.endswith(".py")):
        warn.append("nothing names $LAB_OUT: only what is written there (the job's starting folder) comes back")
    return bad, warn


def digest(job, files):
    """What was checked: every byte the job sends, and what it asks for."""
    h = hashlib.sha256()
    for rel in sorted(files):
        h.update(f"{rel}\0{sha256_bytes(files[rel])}\n".encode())
    h.update(repr([job[k] for k in ("exp", "cluster", "gpus", "hours", "memory_gb", "inputs_sha")] + sorted(job.get("from") or [])).encode())
    return h.hexdigest()


def job_dir(lab, jid):
    if not re.fullmatch(r"J\d{3,}", jid or ""):
        die(f"a job is named like J001, not {jid!r}")
    return lab.state / "jobs" / jid


def _listing(lab, job):
    p = job_dir(lab, job["id"]) / "inputs.tsv"
    return p.read_bytes() if p.exists() else b""


def stored_files(lab, job):
    """[[address, path under $LAB_DATA]]: the stored files it reads."""
    return [x.split("\t")[:2] for x in _listing(lab, job).decode().splitlines()]


def _intact(lab, job, files, seen):
    """Are these the files, the limits and the list of stored files that were submitted?"""
    return digest(job, files) == seen and sha256_bytes(_listing(lab, job)) == job["inputs_sha"]


def _frozen(lab, job):
    d = job_dir(lab, job["id"]) / "in"
    return {str(p.relative_to(d)): p.read_bytes() for p in sorted(d.rglob("*")) if p.is_file() and not p.is_symlink()}


# ---------------------------------------------------------------- submit and check

def _own(job_or_eid):
    """A runner works on its own experiment's jobs."""
    c, eid = caller(), job_or_eid if isinstance(job_or_eid, str) else job_or_eid["exp"]
    if c.role == "runner" and c.agent != f"runner-{eid}":
        die(f"{c.agent} doesn't run {eid}")


def submit(lab, home, exp, folder, cluster=None, gpus=None, hours=None, memory_gb=None, step=None, extra=(), inputs=(), prev=(), check=True):
    from .policy import directive_violations, require_researcher
    eid = norm_exp_id(exp)
    d = home.exp_dir(eid)
    card = read_json(d / "card.json", {})
    _own(eid)
    if not check:
        require_researcher("running a job unchecked")
    if card.get("state") not in ("registered", "running"):
        die(f"{eid} is {card.get('state')}; jobs run after registration")
    by_hand = f"Write RUN-step<n>.md in {eid}'s folder and the researcher runs it"
    to = open_places(lab)
    where = cluster or next(iter(to), None)
    if where not in to:
        if where in _clusters(lab) and not gpu_use.takes_jobs(_clusters(lab)[where]):
            die(f"the lab only watches {where} (compute.clusters.{where}.submit is false). {by_hand}")
        die((f"{where} takes no jobs" if where else "no place takes the lab's jobs") +
            ": the researcher allows GPUs on clusters with `compute limit <n>`, and this computer with `compute local on`. " + by_hand)
    if gpus is None and where != "local":
        die("say how many GPUs with --gpus: 0 for an analysis that only reads files")
    gpus = int(1 if gpus is None else gpus)
    v = directive_violations(home, card=card, gpus=gpus, cluster=where)
    if v:
        die("blocked by a directive: " + "; ".join(v))
    if where == "local":
        c = local_cfg(lab)
        gpus, mem = min(1, gpus), float(memory_gb or c["memory_gb"])
        if mem > c["memory_gb"]:
            die(f"a local job gets at most {c['memory_gb']:g} GB of memory: make it smaller, or run it on a cluster")
    else:
        c = cluster_cfg(lab, where)
        cap = gpu_cap(lab, c)
        if not 0 <= gpus <= cap:
            die(f"{gpus} GPUs is over the researcher's limit of {cap} for the whole lab on {where}. Use fewer, or ask the director")
        mem = float(memory_gb or c["memory_gb_per_gpu"] * max(1, gpus))
        if mem > c["memory_gb_per_gpu"] * max(1, gpus):
            die(f"{where} gives a job {c['memory_gb_per_gpu']:g} GB of memory a GPU")
    hours = float(hours or 0)
    if not 0 < hours <= float(c["max_hours"]):
        die(f"say how long it may run with --hours, up to {c['max_hours']:g} on {where}; it is stopped then")
    files = gather(d, folder, extra)
    bad, warn = inspect(files)
    if bad:
        die("not submitted. Fix this first: " + "; ".join(bad[:8]))
    stored = []
    if inputs:
        if where == "local":
            die("--input copies stored files on a cluster; for a local job, get them with `data`")
        from . import data
        stored = data.for_job(home, eid, inputs)
        gb = sum(n for _, _, n in stored) / 1e9
        if len(stored) > MAX_INPUTS or gb > float(c["input_gb"]):
            die(f"--input names {len(stored):,} files, {gb:,.0f} GB; a job reads at most {MAX_INPUTS:,} files and {c['input_gb']:g} GB. Name fewer runs, or a pattern such as <store>/<runs>/*/eval*.json")
    listing = "".join(f"{u}\t{p}\t{n}\n" for u, p, n in stored).encode()
    step = str(step if step is not None else next((s.get("step") for s in card.get("ladder", []) if s.get("outcome") == "pending"), "0"))
    c = caller()
    with file_lock(jobs_path(lab)):
        jobs = _load_jobs(lab)
        row = []
        for j in reversed([j for j in jobs if j["exp"] == eid and j["home"] == home.id and j["state"] != "REPLACED"]):
            if j["state"] != "REJECTED":
                break
            row.append(j)
        if len(row) >= REJECTED_IN_A_ROW and not c.is_researcher and c.role != "director":
            die(f"the critic refused {eid}'s last {len(row)} jobs. Mail the director what keeps failing and what you would change")
        for x in prev:
            p = next((j for j in jobs if j["id"] == x and j["home"] == home.id), None) or die(f"--from {x}: no such job in this home")
            if p["cluster"] != where or not p.get("results"):
                die(f"--from {x}: it is {p['state'].lower()} on {p['cluster']}; a job reads what an ended job left in the same place")
        jid = f"J{max([int(j['id'][1:]) for j in jobs if re.fullmatch(r'J[0-9]+', str(j['id']))], default=0) + 1:03d}"
        job = {"id": jid, "name": f"{home.id}-{eid}-s{step}", "home": home.id, "exp": eid, "step": step, "gpus": gpus, "hours": hours, "memory_gb": mem,
               "cluster": where, "folder": str(folder), "inputs": list(inputs), "input_files": len(stored), "input_gb": round(sum(n for _, _, n in stored) / 1e9, 3), "inputs_sha": sha256_bytes(listing), "from": sorted(set(prev)), "by": c.agent, "submitted": iso(), "warnings": warn}
        job["digest"] = digest(job, files)
        dst = job_dir(lab, jid) / "in"
        for rel, data_ in files.items():
            (dst / rel).parent.mkdir(parents=True, exist_ok=True)
            (dst / rel).write_bytes(data_)
        if stored:
            (dst.parent / "inputs.tsv").write_bytes(listing)
        for j in jobs:  # an earlier version that waits for its check is replaced by this one
            if j["exp"] == eid and j["home"] == home.id and j["state"] == "CHECK" and j["folder"] == job["folder"]:
                j["state"], j["ended"] = "REPLACED", iso()
                _close_check(home, j, f"replaced by {jid}")
        job["state"] = "CHECK" if check else "HELD"
        if check:
            job["review"] = _open_check(home, job)
        jobs.append(job)
        _save_jobs(lab, jobs)
    home.event("Launch", eid, f"job {jid} ({job['name']}, {gpus} GPU, {hours:g} h, {where}) " + (f"submitted for a check ({job['review']})" if check else "submitted"))
    return job


def _open_check(home, job):
    from .model import review_path
    home.reviews_dir.mkdir(parents=True, exist_ok=True)
    vid = f"V{max([int(p.stem[1:]) for p in home.reviews_dir.glob('V*.jsonl')], default=0) + 1:03d}"
    append_jsonl(review_path(home, vid), {"id": vid, "target": job["exp"], "kind": "job", "job": job["id"], "digest": job["digest"], "time": iso(), "by": job["by"]})
    return vid


def _close_check(home, job, why):
    from .model import review_path
    if job.get("review"):
        append_jsonl(review_path(home, job["review"]), {"close": {"verdict": "fail", "by": caller().agent, "why": why}, "time": iso()})


def checked(lab, home, rev, verdict, why):
    """The critic closed a job's check. Only the critic or the researcher can, and never whoever submitted the job."""
    c = caller()
    if c.role != "critic" and not c.is_researcher:
        die("a job's check is the critic's, or the researcher's")
    with file_lock(jobs_path(lab)):
        jobs = _load_jobs(lab)
        j = next((x for x in jobs if x["id"] == rev.get("job") and x["home"] == home.id), None) or die(f"no job {rev.get('job')}")
        if j["by"] == c.agent and not c.is_researcher:
            die(f"you submitted {j['id']}; someone else checks it")
        if j["state"] != "CHECK":
            die(f"{j['id']} is {j['state'].lower()}; it isn't waiting for a check")
        if verdict == "fail" and not clean(why) and not rev["points"]:
            die("say what to fix: `review close <V> fail \"...\"`")
        if verdict == "pass" and not _intact(lab, j, _frozen(lab, j), rev.get("digest")):
            die(f"{j['id']}'s files changed after it was submitted; fail it and have it submitted again")
        j["state"], j["check"] = ("HELD" if verdict == "pass" else "REJECTED"), clean(why)[:400]
        j["checked"], j["checked_by"] = iso(), c.agent
        if verdict == "fail":
            j["ended"] = iso()
        _save_jobs(lab, jobs)
    return j


# ---------------------------------------------------------------- the commands a cluster ever gets

def _word(x, what):
    """One value from lab.json on a command line: letters, digits and a few marks."""
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.,:/@%+=-]*", str(x)):
        die(f"lab.json: {what} can't be {x!r}")
    return str(x)


def remote_dir(lab, job):
    """The job's folder in the cluster home. The mark after its id keeps it apart from an older lab's job of the same number."""
    job_dir(lab, job["id"])  # the id is well formed
    mark = sha256_bytes(f"{job['digest']} {job['submitted']}".encode())[:8]
    return f"lab-jobs/{slugify(lab.config.get('name') or lab.root.parent.name)}/{job['id']}-{mark}"


def _remote(lab, cl, what, job=None, data=None, timeout=120, **kw):
    """Run one of the kit's cluster commands. There are no others, and nothing an agent wrote is ever part of one."""
    root = remote_dir(lab, job) if job else ""
    if what == "send":  # once: a job whose submission went through while the answer got lost keeps the files it runs on
        cmd = f"umask 077; if [ -s {root}/slurm.id ]; then cat > /dev/null; else mkdir -p {root} && tar -x -C {root} -f -; fi"
    elif what == "submit":
        flags = [f"--job-name={_word(job['name'], 'a job name')}", "--nodes=1", "--ntasks=1", f"--cpus-per-task={int(cl['cpus_per_gpu']) * max(1, job['gpus'])}",
                 f"--mem={int(job['memory_gb'])}G", f"--time={max(1, int(job['hours'] * 60))}", "--export=NIL", "--no-requeue", "--output=log.txt", "--open-mode=append"]
        flags += [f"--gres=gpu:{int(job['gpus'])}"] if job["gpus"] else []
        flags += [f"--{k}={_word(cl[k], k)}" for k in ("partition", "account", "qos", "wckey") if cl.get(k)]
        cmd = f"cd {root} && {{ [ -s slurm.id ] || sbatch --parsable {' '.join(flags)} run.sh > slurm.id; }} && cat slurm.id"
    elif what == "status":
        ids = ",".join(str(int(x)) for x in kw["ids"])
        user = cl.get("user", "$USER")
        cmd = f"{gpu_use.squeue(user if user == '$USER' else _word(user, 'user'))}; echo ==SACCT==" + (f"; sacct -n -P -X -j {ids} -o JobID,State,Elapsed" if ids else "")
    elif what == "log":
        cmd = f"tail -c {int(kw['size'])} {root}/log.txt"
    elif what == "fetch":
        cmd = f"python3 {root}/fetch.py {int(cl['fetch_mb'])} {int(cl['fetch_file_mb'])}"
    elif what == "cancel":
        cmd = f"scancel --me {int(job['slurm'])}"
    else:
        die(f"no cluster command {what}")
    sock = os.path.expanduser("~/.ssh/lab-%C")  # short: macOS caps socket paths near 104 chars
    r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=20", "-o", "ControlMaster=auto", "-o", f"ControlPath={sock}", "-o", "ControlPersist=2h",
                        "--", _word(cl["host"], "host"), cmd], input=data, stdin=None if data is not None else subprocess.DEVNULL, capture_output=True, timeout=timeout)
    return r.returncode, r.stdout, r.stderr.decode(errors="replace").strip()


RUN_SH = """#!/bin/bash
# Written by the lab's kit. It runs outside the box, as the researcher: nothing from the job is in it.
export PATH=/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin
export HOME="${{HOME:-$(getent passwd "$(id -u)" | cut -d: -f6)}}"
trap 'rm -rf ./data' EXIT  # the copies of stored files; the originals stay where they are
export LAB_JOB={id} LAB_GPUS={gpus} LAB_CPUS=${{SLURM_CPUS_PER_TASK:-1}} LAB_HOURS={hours} OMP_NUM_THREADS=${{SLURM_CPUS_PER_TASK:-1}} LAB_FROM="{prev}" {env}
{inputs}
bash ./box.sh "$PWD" {python} {read} &
box=$!
while kill -0 $box 2>/dev/null; do
  for i in 1 2 3 4 5 6; do sleep 5; kill -0 $box 2>/dev/null || break; done
  if [ "$(du -sm --exclude=./data . | cut -f1)" -gt {disk_mb} ]; then
    echo "lab: stopped, because it wrote more than {disk_gb} GB"; kill $box; sleep 5; kill -9 $box; exit 98
  fi
done
wait $box
"""


def _tar(lab, job, cl, files):
    stored = stored_files(lab, job)
    fetch = ['xargs -0 -n 2 -P 16 aws s3 cp --only-show-errors < inputs.list || { echo "lab: a stored file could not be copied"; exit 96; }'] if stored else []
    hub = cl.get("hf_hub")
    prev = " ".join(f"{x}=$(dirname \"$PWD\")/{Path(remote_dir(lab, find(lab, x))).name}/out" for x in job.get("from") or [])
    run = RUN_SH.format(id=job["id"], gpus=int(job["gpus"]), hours=f"{job['hours']:g}", prev=prev, env=f"HF_HUB_CACHE={shlex.quote(hub)}" if hub else "", inputs="\n".join(fetch),
                        python=shlex.quote(cl.get("python") or "-"), read=" ".join(shlex.quote(p) for p in read_paths(cl)), disk_mb=int(float(cl["disk_gb"]) * 1024),
                        disk_gb=f"{float(cl['disk_gb']):g}")
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for d in ["in", "out"] + (["data"] if stored else []):
            t = tarfile.TarInfo(d)
            t.type, t.mode = tarfile.DIRTYPE, 0o700
            tar.addfile(t)
        for name, body in [("run.sh", run.encode()), ("box.sh", (KIT_FILES / "box.sh").read_bytes()), ("fetch.py", (KIT_FILES / "fetch.py").read_bytes())] + \
                ([("inputs.list", "".join(f"{u}\0data/{p}\0" for u, p in stored).encode())] if stored else []) + \
                [(f"in/{k}", v) for k, v in files.items()]:
            t = tarfile.TarInfo(name)
            t.size, t.mode = len(body), 0o600
            tar.addfile(t, io.BytesIO(body))
    return buf.getvalue()


def read_paths(cl):
    """What the researcher lets a job read there: the listed paths, the Python environment and the model cache."""
    out = list(cl.get("read") or [])
    if cl.get("python"):
        out.append(str(Path(cl["python"]).parent.parent))
    if cl.get("hf_hub"):
        out.append(cl["hf_hub"])
    for p in out:
        if not str(p).startswith("/") or "\n" in str(p):
            die(f"lab.json: a readable path is a full path, not {p!r}")
    return [p for i, p in enumerate(out) if p not in out[:i] and not any(str(p).startswith(str(q).rstrip("/") + "/") for q in out if q != p)]


# ---------------------------------------------------------------- start, follow, bring back

def _launch(lab, job):
    files = _frozen(lab, job)
    if not _intact(lab, job, files, job["digest"]):
        job.update(state="REJECTED", ended=iso(), check="its files changed after the check; submit it again")
        return False
    if job["cluster"] == "local":
        return _start_local(lab, job)
    cl = cluster_cfg(lab, job["cluster"])
    code, _, err = _remote(lab, cl, "send", job, data=_tar(lab, job, cl, files))
    if code:
        job["hold_reason"] = f"couldn't send it to {job['cluster']}: {err[-200:]}"
        return False
    code, out, err = _remote(lab, cl, "submit", job)
    sid = out.decode(errors="replace").strip().split(";")[0]
    if code or not sid.isdigit():
        job["hold_reason"] = f"{job['cluster']} refused it: {err[-300:]}"
        return False
    job.update(slurm=sid, state="PENDING")
    return True


def _start_local(lab, job):
    from .localjob import refuse
    c, d = local_cfg(lab), job_dir(lab, job["id"])
    reads = read_paths(c)
    for p in reads:
        if refuse(p):
            job["hold_reason"] = f"compute.local.read: {refuse(p)}"
            return False
    env = {}
    if c.get("python"):
        base = Path(c["python"]).resolve().parent.parent  # the interpreter a virtual environment points at
        env["LAB_PYTHON"] = c["python"]
        if not str(base).startswith(("/usr", "/Library", "/System")):
            reads.append(str(base))
    if c.get("hf_hub"):
        env["HF_HUB_CACHE"] = c["hf_hub"]
    top = min(1.0, job["memory_gb"] / (0.75 * _ram_gb()))  # Metal's memory isn't in the process's own count: PyTorch is told the limit, as a share of what Metal may use
    env.update(PYTORCH_MPS_HIGH_WATERMARK_RATIO=f"{top:.2f}", PYTORCH_MPS_LOW_WATERMARK_RATIO=f"{top * 0.8:.2f}")
    for x in ("out", "tmp", "from"):
        (d / x).mkdir(parents=True, exist_ok=True)
    for x in job.get("from") or []:
        left = job_dir(lab, x) / "out"
        reads.append(str(left))
        if not (d / "from" / x).is_symlink():
            (d / "from" / x).symlink_to(left)
    write_json(d / "spec.json", {"id": job["id"], "gpus": job["gpus"], "hours": job["hours"], "memory_gb": job["memory_gb"], "disk_gb": c["disk_gb"], "read": reads, "env": env})
    clean_env = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "USER", "LANG", "TMPDIR")}
    p = subprocess.Popen([sys.executable, str(KIT_FILES / "localjob.py"), str(d)], start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=open(d / "runner.log", "ab"), env=clean_env)
    _CHILDREN[p.pid] = p
    job.update(pid=p.pid, state="RUNNING", started=iso())
    return True


def _elapsed_hours(s):
    m = re.fullmatch(r"(?:(\d+)-)?(?:(\d+):)?(\d+):(\d+)", s or "")
    d, h, mi, se = (int(x or 0) for x in m.groups()) if m else (0, 0, 0, 0)
    return d * 24 + h + mi / 60 + se / 3600


def poll(lab):
    """One status call per cluster, through one shared connection. It lists every job of the account, so it also says how
    many GPUs are requested and running (gpus.py). Then the logs and results of the jobs that ended come back."""
    with file_lock(jobs_path(lab)):
        jobs = _load_jobs(lab)
        _drop_old(jobs)
        for label, cl in _clusters(lab).items():
            mine = [j for j in jobs if j["cluster"] == label and j["state"] in LIVE]
            try:
                _, out, err = _remote(lab, cl, "status", ids=[j["slurm"] for j in mine])
                q, answered, acct = out.decode(errors="replace").partition("==SACCT==")
                rows, why = gpu_use.parse(q) if answered else None, (err.splitlines() or [""])[-1]
            except (subprocess.TimeoutExpired, OSError) as e:
                rows, why = None, "timed out" if isinstance(e, subprocess.TimeoutExpired) else str(e)
            gpu_use.record(lab, label, rows, jobs, error=why)
            if rows is None:  # nothing known about its jobs: they keep the state they had
                continue
            live = {r["id"]: r for r in rows}
            ended = {f[0]: f for f in (x.split("|") for x in acct.strip().splitlines()) if len(f) >= 3}
            for j in mine:
                r, e = live.get(j["slurm"]), ended.get(j["slurm"])
                if r:
                    j.update(state="RUNNING" if r["state"] in gpu_use.HOLDING else "PENDING", elapsed=r["elapsed"], reason=r["reason"])
                    if j["state"] == "RUNNING" and not j.get("started"):
                        j["started"] = iso()
                elif e and e[1].split()[0] not in LIVE:
                    _ended(j, e[1].split()[0], _elapsed_hours(e[2]), e[2])
        for j in jobs:
            if j["cluster"] == "local" and j["state"] == "RUNNING":
                s = read_json(job_dir(lab, j["id"]) / "status.json", {}) or {}
                if s.get("state") in ENDED:
                    _ended(j, s["state"], s["hours"], f"{s['hours']:.2f}h")
                    j.update({k: s[k] for k in ("exit", "why", "peak_memory_gb") if s.get(k) not in (None, "")})
                elif not _runs(lab, j):
                    _ended(j, "FAILED", hours_since(j.get("started")) or 0, "")
                    j["why"] = "its runner died, or the computer was restarted"
                else:
                    j["elapsed"] = f"{hours_since(j.get('started')) or 0:.2f}h"
        local = [j for j in jobs if j["cluster"] == "local" and j.get("gpus") and j["state"] in LIVE + ("HELD",)]
        if local or local_on(lab):
            gpu_use.record(lab, "local", [{"id": j["id"], "name": j["name"], "state": j["state"], "elapsed": j.get("elapsed", ""), "gpus": int(j["gpus"]), "reason": ""}
                                          for j in local], jobs)
        _save_jobs(lab, jobs)
    for j in [j for j in jobs if j["state"] == "FETCHING"]:
        _bring_back(lab, j)
    from .spend import settle_jobs
    with file_lock(jobs_path(lab)):
        jobs = _load_jobs(lab)
        settle_jobs(lab, jobs)
        _save_jobs(lab, jobs)
    return jobs


def _ended(j, state, hours, elapsed):
    j.update(state="FETCHING", final=state, ended=iso(), elapsed=elapsed, gpu_hours=round(hours * j.get("gpus", 0), 3))


def results_dir(home, job):
    return home.exp_dir(job["exp"]) / "results" / job["id"]


def _bring_back(lab, j):
    """Copy an ended job's log and results into its experiment's folder: plain files only, within the size limits."""
    home, why, n = lab.home(j["home"]), "", 0
    dst = results_dir(home, j)
    try:
        dst.mkdir(parents=True, exist_ok=True)
        if j["cluster"] == "local":
            d, c = job_dir(lab, j["id"]), local_cfg(lab)
            log = (d / "log.txt").read_bytes()[-200000:] if (d / "log.txt").exists() else b""
            r = subprocess.run([sys.executable, str(_with_fetch(d)), str(CLUSTER["fetch_mb"]), str(CLUSTER["fetch_file_mb"])], capture_output=True, timeout=600)
            code, tar, err = r.returncode, r.stdout, r.stderr.decode(errors="replace")
        else:
            cl = cluster_cfg(lab, j["cluster"])
            _, log, _ = _remote(lab, cl, "log", j, size=200000)
            code, tar, err = _remote(lab, cl, "fetch", j, timeout=900)
        (dst / "log.txt").write_bytes(log)
        for rel, body in _frozen(lab, j).items():  # the code and the list of stored files that made these results, kept in git with them
            (dst / "in" / rel).parent.mkdir(parents=True, exist_ok=True)
            (dst / "in" / rel).write_bytes(body)
        if j.get("input_files"):
            (dst / "inputs.tsv").write_bytes(_listing(lab, j))
        if code:
            why = err[-200:] or "no answer"
        else:
            n = _unpack(tar, dst)
    except (subprocess.TimeoutExpired, OSError, tarfile.TarError) as e:
        why = str(e)[:200]
    with file_lock(jobs_path(lab)):
        jobs = _load_jobs(lab)
        row = next(x for x in jobs if x["id"] == j["id"])
        row["tries"] = row.get("tries", 0) + 1
        if why and row["tries"] < 5:
            row["hold_reason"] = f"its results didn't come back yet: {why}"
        elif row["state"] == "FETCHING":
            row.pop("hold_reason", None)
            row.update(state=row.pop("final"), results=str(dst.relative_to(home.dir)))
            if why:
                row["why"] = f"its results couldn't be brought back: {why}"
            home.event("Launch", row["exp"], f"job {row['id']} {row['state'].lower()}" + (f" ({row['why']})" if row.get("why") else "") + f", {n} files back in {row['results']}")
        _save_jobs(lab, jobs)


def _with_fetch(d):
    (d / "fetch.py").write_bytes((KIT_FILES / "fetch.py").read_bytes())
    return d / "fetch.py"


def _unpack(data, dst):
    n = 0
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as tar:
        for m in tar:
            parts = Path(m.name).parts
            if not m.isreg() or m.name.startswith("/") or ".." in parts or not parts:
                continue
            p = dst / "out" / m.name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(tar.extractfile(m).read())
            n += 1
    return n


def _plugged_in():
    try:
        return "Battery Power" not in subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return True


def _drop_old(jobs):
    """Jobs of a kit before 2.4.0 were never checked, so they neither start nor get followed."""
    for j in jobs:
        if "digest" not in j and j["state"] in BUSY + ("CHECK",):
            j.update(state="CANCELLED", ended=iso(), why="an older kit took it, without a check: submit it again")
            j.pop("hold_reason", None)


def release_held(lab, ignore_budget=False):
    """Start the checked jobs, in priority order, within the researcher's limits and while the GPU budgets last."""
    from .spend import gpu_hold_reason, summarize
    started = []
    with file_lock(jobs_path(lab)):
        jobs = _load_jobs(lab)
        _drop_old(jobs)
        homes = {h.id: h for h in lab.homes()}
        clusters, sums, to = _clusters(lab), {}, open_places(lab)
        pinned = {n["id"] for h in homes.values() for n in (read_json(d / "narrative.json", {}) for d in h.narr_dirs()) if n.get("pinned")}

        def held_gpus(pred):
            return sum(j.get("gpus", 0) for j in jobs if j["state"] in LIVE and j["cluster"] != "local" and pred(j))

        def prio(j):
            card = read_json(homes[j["home"]].exp_dir(j["exp"]) / "card.json", {}) if j["home"] in homes else {}
            return (card.get("narrative") not in pinned, card.get("pool", False), j["submitted"])

        def waits(j):
            """Why it can't start now, or ""."""
            where, n = j["cluster"], j["gpus"]
            if where not in to:
                return f"{where} takes no jobs now"
            if where == "local":
                c = local_cfg(lab)
                if sum(1 for x in jobs if x["cluster"] == "local" and x["state"] in LIVE) >= int(c["jobs"]):
                    return "another job is running on this computer"
                if not c["on_battery"] and not _plugged_in():
                    return "this computer runs on its battery; it starts when plugged in"
                st = os.statvfs(lab.state)
                if st.f_bavail * st.f_frsize / 1e9 < float(c["min_free_gb"]) + float(c["disk_gb"]):
                    return "this computer's disk is nearly full"
            else:
                cap = int(clusters[where].get("cap") or 0)
                if not n:
                    most = int(cluster_cfg(lab, where)["cpu_jobs"])
                    if sum(1 for x in jobs if x["cluster"] == where and x["state"] in LIVE and not x.get("gpus")) >= most:
                        return f"{most} analyses are running on {where}"
                    return ""
                if held_gpus(lambda x: True) + n > max_gpus(lab):
                    return f"the lab's limit of {max_gpus(lab)} GPUs is in use" if max_gpus(lab) else "the lab may use no GPUs now"
                if cap and held_gpus(lambda x: x["cluster"] == where) + n > cap:
                    return f"the lab's limit of {cap} GPUs on {where} is in use"
                home_cap = int((homes[j["home"]].settings.get("budget") or {}).get("max_gpus_at_once") or 0)
                if home_cap and held_gpus(lambda x: x["home"] == j["home"]) + n > home_cap:
                    return f"home {j['home']}'s limit of {home_cap} GPUs is in use (budget.max_gpus_at_once)"
            if not ignore_budget and n:
                if j["home"] not in sums:
                    sums[j["home"]] = summarize(lab, j["home"], days=1, jobs=jobs)
                return gpu_hold_reason(lab, homes[j["home"]], j, sums[j["home"]])
            return ""

        for j in sorted([j for j in jobs if j["state"] == "HELD" and j["home"] in homes], key=prio):
            why = waits(j)
            if why:
                j["hold_reason"] = why
                continue
            j.pop("hold_reason", None)
            try:
                ok = _launch(lab, j)
            except (subprocess.TimeoutExpired, OSError) as e:
                ok, j["hold_reason"] = False, f"couldn't start it: {str(e)[:200]}"
            if ok:
                j["released"] = iso()
                started.append(j["id"])
            _save_jobs(lab, jobs)  # after each one: a job that started must never be started again
        _save_jobs(lab, jobs)
    return started


def find(lab, jid):
    return next((j for j in _load_jobs(lab) if j["id"] == str(jid).upper()), None) or die(f"no job {jid}")


def read_log(lab, jid, size=8000):
    j = find(lab, jid)
    if j.get("results"):
        p = results_dir(lab.home(j["home"]), j) / "log.txt"
        return p.read_bytes()[-size:].decode(errors="replace") if p.exists() else ""
    if j["state"] not in LIVE + ("FETCHING",):
        die(f"{j['id']} is {j['state'].lower()}: it has no log" + (f". {j['check']}" if j.get("check") else ""))
    if j["cluster"] == "local":
        p = job_dir(lab, j["id"]) / "log.txt"
        return p.read_bytes()[-size:].decode(errors="replace") if p.exists() else ""
    code, out, err = _remote(lab, cluster_cfg(lab, j["cluster"]), "log", j, size=size)
    return out.decode(errors="replace") if not code else f"no log yet ({err[-120:]})"


def _runs(lab, j):
    """Is this local job's runner alive? A process number can belong to another program later, so its command line is read too."""
    if not _alive(j.get("pid")):
        return False
    cmd = subprocess.run(["ps", "-p", str(int(j["pid"])), "-ww", "-o", "command="], capture_output=True, text=True).stdout.strip()
    return "localjob.py" in cmd and cmd.endswith(str(job_dir(lab, j["id"])))


def cancel(lab, jid):
    c = caller()
    with file_lock(jobs_path(lab)):
        jobs = _load_jobs(lab)
        j = next((x for x in jobs if x["id"] == str(jid).upper()), None) or die(f"no job {jid}")
        _own(j)
        if c.role not in ("runner", "director", "steward") and not c.is_researcher:
            die("cancelling a job is its runner's, the director's or the researcher's")
        if j["state"] in ("CHECK", "HELD"):
            if j["state"] == "CHECK":
                _close_check(lab.home(j["home"]), j, "cancelled")
            j.update(state="CANCELLED", ended=iso())
        elif j["state"] in LIVE:
            if j["cluster"] == "local":
                if _runs(lab, j):
                    os.kill(int(j["pid"]), _signal.SIGTERM)  # its runner stops the job and writes how it ended
            else:
                code, _, err = _remote(lab, cluster_cfg(lab, j["cluster"]), "cancel", j)
                if code:
                    die(f"couldn't cancel it: {err[-200:]}")
        else:
            die(f"{j['id']} is already {j['state'].lower()}")
        _save_jobs(lab, jobs)
    lab.home(j["home"]).event("Launch", j["exp"], f"job {j['id']} cancelled by {c.agent}")
    return j
