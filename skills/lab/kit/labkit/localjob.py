"""Run one job on this Mac, in the box (box.sb), and stop it when it passes a limit: localjob.py <job folder>

Started by the heartbeat as its own process, so the job outlives a restart of the lab. It reads spec.json and writes
status.json beside it; the job itself can write only to out/ and tmp/.
"""

from __future__ import annotations

import ctypes
import json
import os
import re
import secrets
import signal
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SAFE_HIDDEN = (".cache/huggingface/hub", ".cache/uv", ".local/share/uv")


def refuse(path, home=None):
    """Why a job may not read this path, or ""."""
    home, p = Path(home or Path.home()).resolve(), Path(path).expanduser().resolve()
    if not p.exists():
        return f"no such path: {path}"
    if p == home or p in home.parents:
        return f"{path} holds the whole home folder"
    if home in p.parents:
        rel = str(p.relative_to(home))
        if (rel.startswith(".") and not any(rel == s or rel.startswith(s + "/") for s in SAFE_HIDDEN)) or rel.split("/")[0] == "Library":
            return f"{path} is in a folder of the home where logins live"
    return ""


def profile(reads, token):
    q = lambda p: '"' + str(p).replace("\\", "\\\\").replace('"', '\\"') + '"'
    home = Path.home().resolve()
    out = (HERE / "box.sb").read_text() + f'(allow mach-lookup (global-name "lab.job.{token}"))\n'  # names this box; no such service exists
    out += "".join(f"(allow file-read* (subpath {q(Path(p).expanduser().resolve())}))\n" for p in reads)
    out += "".join(f"(deny file-read* (subpath {q(home / x)}))\n" for x in (".ssh", ".aws", ".config", ".claude", ".gnupg", "Library"))
    return out + '(deny file-read* (regex #"/\\.env[^/]*$") (regex #"/\\.netrc$") (regex #"/\\.git-credentials$") (regex #"/\\.git/config$"))\n'


_SANDBOX = ctypes.CDLL("/usr/lib/libSystem.B.dylib").sandbox_check
_SANDBOX.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
_NAME = 2  # sandbox_check's filter for a service name


def _pids():
    return {int(x) for x in subprocess.run(["ps", "-axo", "pid="], capture_output=True, text=True).stdout.split()}


def boxed(pid, token):
    """Is this process in the box made for this token? That box allows one service name nobody else knows, and not its twin.
    A process with no sandbox allows both, and any other sandbox allows neither or both. What a process may write to says
    nothing: dozens of macOS's own services may write everywhere, and killing those takes the whole desktop down."""
    ask = lambda name: _SANDBOX(pid, b"mach-lookup", _NAME, ctypes.c_char_p(name.encode()))
    return ask(f"lab.job.{token}") == 0 and ask(f"lab.twin.{token}") == 1


def mine(token, before):
    """This job's processes, also those that left its group. Nothing that ran before the job started is ever one of them."""
    return {p for p in _pids() - before - {os.getpid()} if boxed(p, token)}


def _memory(pids):
    rows = (x.split() for x in subprocess.run(["ps", "-axo", "pid=,rss="], capture_output=True, text=True).stdout.splitlines())
    return sum(int(kb) for pid, kb in rows if int(pid) in pids) / 2 ** 20


def _mb(d):
    return sum(os.lstat(os.path.join(r, f)).st_size for r, _, fs in os.walk(d) for f in fs if os.path.lexists(os.path.join(r, f))) / 1e6


def main(d):
    d = Path(d).resolve()
    s = json.loads((d / "spec.json").read_text())
    t0, why, stop, token, before = time.time(), "", [], secrets.token_hex(16), _pids()
    signal.signal(signal.SIGTERM, lambda *_: stop.append(1))

    def status(**kw):
        tmp = d / ".status.tmp"
        tmp.write_text(json.dumps(dict(kw, pid=os.getpid(), hours=round((time.time() - t0) / 3600, 4))))
        os.replace(tmp, d / "status.json")

    (d / "box.sb").write_text(profile(s["read"], token))
    env = {"PATH": "/usr/bin:/bin", "HOME": str(d / "tmp"), "TMPDIR": str(d / "tmp"), "LANG": "en_US.UTF-8", "PYTHONDONTWRITEBYTECODE": "1",
           "PYTHONUNBUFFERED": "1", "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "LAB_IN": str(d / "in"), "LAB_OUT": str(d / "out"), "LAB_FROM": str(d / "from"),
           "LAB_JOB": s["id"], "LAB_GPUS": str(s["gpus"]), "LAB_HOURS": str(s["hours"]), **s.get("env", {})}
    cmd = ["/usr/bin/caffeinate", "-s", "/usr/bin/nice", "-n", "10", "/usr/bin/sandbox-exec", "-f", str(d / "box.sb"), "-D", f"IN={d / 'in'}", "-D", f"FROM={d / 'from'}",
           "-D", f"OUT={d / 'out'}", "-D", f"TMP={d / 'tmp'}", "/bin/bash", str(d / "in" / "job.sh")]
    with open(d / "log.txt", "wb") as log:
        p = subprocess.Popen(cmd, cwd=d / "out", env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    status(state="RUNNING")
    peak, n = 0.0, 0
    while p.poll() is None:
        time.sleep(0.2 if n < 25 else 3)
        n += 1
        if stop:
            why = "cancelled"
        elif time.time() - t0 > s["hours"] * 3600:
            why = f"it passed its {s['hours']:g} hours"
        elif n % 5 == 0:
            gb = _memory(mine(token, before))
            peak = max(peak, gb)
            if gb > s["memory_gb"]:
                why = f"it used {gb:.0f} GB of memory; the limit is {s['memory_gb']:g}"
            elif n % 20 == 0 and _mb(d / "out") + _mb(d / "tmp") + (d / "log.txt").stat().st_size / 1e6 > s["disk_gb"] * 1000:
                why = f"it wrote more than {s['disk_gb']:g} GB"
        if why:
            break
    for sig in (signal.SIGTERM, signal.SIGKILL, signal.SIGKILL):  # what is left of it, also after a normal end
        pids = mine(token, before)
        for x in pids:
            try:
                os.kill(x, sig)
            except OSError:
                pass
        if p.poll() is None:  # the group it was started in; its leader is our child and not yet reaped, so the number is still its own
            try:
                os.killpg(p.pid, sig)
            except OSError:  # it ended just now: macOS refuses a signal to a group with only an ended process in it
                pass
        if pids:
            time.sleep(0.5)
    code = p.wait()
    state = "CANCELLED" if why == "cancelled" else "TIMEOUT" if "hours" in why else "FAILED" if why or code else "COMPLETED"
    if why:
        with open(d / "log.txt", "a") as log:
            log.write(f"\nlab: stopped, because {why}\n")
    status(state=state, exit=code, why=why, peak_memory_gb=round(peak, 1))


if __name__ == "__main__":
    if not re.fullmatch(r"J\d{3,}", Path(sys.argv[1]).name):
        sys.exit("localjob.py <job folder>")
    main(sys.argv[1])
