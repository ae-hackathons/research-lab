"""`lab serve`: the local dashboard. `lab publish`: a read-only, self-contained snapshot (docs/13, docs/14).

The server binds to 127.0.0.1, checks a per-session token on every API call, and refuses other Host headers.
Actions map one-to-one onto `lab` commands run as the researcher; the page never writes a file itself.
"""

from __future__ import annotations

import contextlib
import errno
import io
import json
import os
import re
import secrets
import shlex
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .util import LabError, iso, read_json, write_text

# Commands the page may run, as the researcher. Anything else is refused.
ALLOWED = {"decide", "hunch", "narr", "claim", "directive", "policy", "objective", "review", "signal", "mail", "know",
           "paper", "brief", "tick", "compile", "drop", "move", "graduate", "stop", "connect", "decisions", "decider", "judge"}
ALLOWED_PAIRS = {("compute", "limit"), ("compute", "local"), ("compute", "cancel")}
STATIC_TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
                ".svg": "image/svg+xml", ".json": "application/json", ".png": "image/png"}
_lock = threading.Lock()


def ui_dir(lab):
    for d in (lab.root / "kit" / "ui", lab.kit_dir / "ui", Path(__file__).resolve().parent.parent / "ui"):
        if (d / "index.html").exists():
            return d
    raise LabError("the kit has no ui/ folder")


def run_as_researcher(lab, args):
    from .cli import run
    from . import cli as cli_mod
    from .policy import as_role
    buf = io.StringIO()
    err = io.StringIO()
    with _lock:  # one action at a time: the CLI's output and environment are process-wide
        old = cli_mod.OUT
        cli_mod.OUT = buf
        try:
            with as_role("researcher"), contextlib.redirect_stderr(err):
                os.environ["LAB_AGENT"] = "researcher (dashboard)"
                code = run(args, lab=lab)
            return code, buf.getvalue()
        except LabError as e:
            return 2, str(e)
        except SystemExit:  # argparse
            msg = (err.getvalue().strip().splitlines() or [""])[-1]
            return 2, buf.getvalue() or msg or f"bad command: {' '.join(args)}"
        finally:
            cli_mod.OUT = old


def _changed(lab):
    """What the page follows: the records (every write logs an event), the heartbeat's beats and the agents' states."""
    out = []
    for p in (lab.events_path, lab.state / "run.json", lab.state / "agents.json"):
        try:
            out.append(p.stat().st_mtime_ns)
        except OSError:
            out.append(0)
    return tuple(out)


class _Cache:
    def __init__(self):
        self.key, self.val = {}, {}


def make_handler(lab, token):
    from .compiler import compile_home, compile_lab, mark_seen
    cache = _Cache()
    ui = ui_dir(lab)

    def state_for(hid):
        key = (_changed(lab), int(time.time() // 60))
        if cache.key.get(hid) != key:
            with _lock:
                cache.val[hid] = compile_lab(lab) if hid == "_lab" else compile_home(lab.home(hid))
            cache.key[hid] = key
        return cache.val[hid]

    class H(BaseHTTPRequestHandler):
        server_version = "research-lab"

        def log_message(self, fmt, *args):
            pass

        def _host_ok(self):
            host = (self.headers.get("Host") or "").split(":")[0]
            return host in ("127.0.0.1", "localhost")

        def _token_ok(self, q):
            given = self.headers.get("X-Lab-Token", "") or (q.get("token") or [""])[0]
            return secrets.compare_digest(given.encode("utf-8", "replace"), token.encode())

        def _send(self, code, body, ctype="application/json", extra=None):
            data = body if isinstance(body, bytes) else (json.dumps(body, default=str) if not isinstance(body, str) else body).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            try:
                return self._get()
            except (BrokenPipeError, ConnectionResetError):
                return None
            except Exception as e:  # never a traceback on the console or a dropped connection
                return self._send(400, {"error": f"{type(e).__name__}"})

        def do_POST(self):
            try:
                return self._post()
            except (BrokenPipeError, ConnectionResetError):
                return None
            except Exception as e:
                return self._send(400, {"error": f"{type(e).__name__}"})

        def _get(self):
            if not self._host_ok():
                return self._send(403, {"error": "bad host"})
            u = urlparse(self.path)
            q = parse_qs(u.query)
            if u.path.startswith("/api/"):
                if not self._token_ok(q):
                    return self._send(403, {"error": "bad token"})
                try:
                    return self._api_get(u.path, q)
                except LabError as e:
                    return self._send(400, {"error": str(e)})
            rel = "index.html" if u.path in ("/", "") else u.path.lstrip("/")
            p = (ui / rel).resolve()
            if not p.is_relative_to(ui.resolve()) or not p.is_file():
                return self._send(404, {"error": "not found"})
            self._send(200, p.read_bytes(), STATIC_TYPES.get(p.suffix, "application/octet-stream"))

        def _api_get(self, path, q):
            hid = (q.get("home") or [None])[0] or None
            if path == "/api/lab":
                return self._send(200, state_for("_lab"))
            if path == "/api/state":
                h = lab.home(hid)
                return self._send(200, state_for(h.id))
            if path == "/api/exp":
                h = lab.home(hid)
                state_for(h.id)
                from .model import norm_exp_id
                eid = norm_exp_id((q.get("id") or [""])[0])
                return self._send(200, read_json(h.state_dir / "exp" / f"{eid}.json", {}))
            if path == "/api/events":
                h = lab.home(hid) if hid else None
                since = (q.get("since") or [""])[0]
                target = (q.get("target") or [""])[0].upper()
                evs = [e for e in lab.events() if (not h or e.get("home") == h.id) and e["t"] > since
                       and (not target or str(e.get("target", "")).upper().startswith(target))]
                try:
                    limit = int((q.get("limit") or ["500"])[0])
                except ValueError:
                    limit = 500
                limit = min(max(limit, 1), 2000)
                return self._send(200, evs[-limit:])
            if path == "/api/file":
                h = lab.home(hid)
                rel = (q.get("path") or [""])[0]
                p = (h.dir / rel).resolve()
                if not p.is_relative_to(h.dir.resolve()) or not p.is_file() or p.suffix not in (".md", ".svg", ".json"):
                    return self._send(404, {"error": "not found"})
                # agent-written files: an SVG opened on this origin must not run script
                return self._send(200, p.read_bytes(), STATIC_TYPES.get(p.suffix, "text/plain; charset=utf-8")
                                  if p.suffix != ".md" else "text/plain; charset=utf-8",
                                  extra={"Content-Security-Policy": "sandbox; default-src 'none'; style-src 'unsafe-inline'"})
            if path == "/api/search":
                from .util import tokens
                homes = lab.homes() if (q.get("all") or [""])[0] else [lab.home(hid)]
                words = (q.get("q") or [""])[0]
                qt = tokens(words)
                hits = []
                for h in homes:
                    state_for(h.id)
                    for r in read_json(h.state_dir / "search.json", []) or []:
                        sc = len(qt & tokens(r["text"])) + (2 if words.lower() in r["id"].lower() else 0)
                        if sc:
                            hits.append(dict(r, home=h.id, score=sc))
                hits.sort(key=lambda r: -r["score"])
                return self._send(200, hits[:30])
            if path == "/api/stream":
                return self._stream()
            return self._send(404, {"error": "no such endpoint"})

        def _stream(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            last = _changed(lab)
            try:
                while True:
                    seen = _changed(lab)
                    if seen != last:
                        last = seen
                        self.wfile.write(f"event: change\ndata: {iso()}\n\n".encode())
                    else:
                        self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                    time.sleep(1.5)
            except (BrokenPipeError, ConnectionResetError):
                return

        def _post(self):
            if not self._host_ok():
                return self._send(403, {"error": "bad host"})
            u = urlparse(self.path)
            q = parse_qs(u.query)
            if not self._token_ok(q):
                return self._send(403, {"error": "bad token"})
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                return self._send(400, {"error": "bad length"})
            if n < 0 or n > 100_000:
                return self._send(413, {"error": "bad length"})
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                return self._send(400, {"error": "bad json"})
            if not isinstance(body, dict):
                return self._send(400, {"error": "the body is a JSON object"})
            home = body.get("home")
            if home is not None and not isinstance(home, str):
                return self._send(400, {"error": "home is a string"})
            if u.path == "/api/seen":
                try:
                    mark_seen(lab.home(home or None))
                except LabError as e:
                    return self._send(400, {"error": str(e)})
                return self._send(200, {"ok": True})
            if u.path != "/api/action":
                return self._send(404, {"error": "no such endpoint"})
            args = body.get("args")
            if isinstance(args, str):
                args = shlex.split(args)
            if not isinstance(args, list) or not args or not all(isinstance(x, str) for x in args):
                return self._send(400, {"error": "args must be a list of strings"})
            if args[0] not in ALLOWED and tuple(args[:2]) not in ALLOWED_PAIRS:
                return self._send(403, {"error": f"the page can't run `{args[0]}`; use the terminal"})
            if home:
                args = ["--home", home] + args
            code, out = run_as_researcher(lab, args)
            cache.key.clear()
            return self._send(200 if code == 0 else 400, {"code": code, "output": out})

    return H


def session_token(lab, new=False):
    """The dashboard's token. It is kept across restarts, so an open page and its link keep working; `--new-token` replaces it."""
    old = re.search(r"token=([\w-]{20,})$", str((read_json(lab.state / "serve.json", {}) or {}).get("url") or ""))
    return old.group(1) if old and not new else secrets.token_urlsafe(18)


def _save_session(lab, url, pid):
    path = lab.state / "serve.json"
    write_text(path, json.dumps({"url": url, "pid": pid, "started": iso()}))
    with contextlib.suppress(OSError):
        path.chmod(0o600)  # the token is in it


def serve(lab, port=8765, open_browser=True, new_token=False):
    token = session_token(lab, new_token)
    url = f"http://127.0.0.1:{port}/#token={token}"
    try:
        httpd = ThreadingHTTPServer(("127.0.0.1", port), make_handler(lab, token))
    except OSError as e:
        if e.errno != errno.EADDRINUSE:
            raise
        st = read_json(lab.state / "serve.json", {}) or {}
        if st.get("pid") and f":{port}/" in str(st.get("url")):
            raise LabError(f"port {port} is in use. If this lab's dashboard is already running, it is at {st['url']}") from None
        raise LabError(f"port {port} is in use by something else; pick another with --port") from None
    _save_session(lab, url, os.getpid())
    print(f"research-lab dashboard: {url}\n(local only; the token is in the link. Ctrl-C stops it.)", flush=True)
    if open_browser:
        with contextlib.suppress(Exception):
            webbrowser.open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
        with contextlib.suppress(OSError):
            _save_session(lab, url, None)


# ---------------------------------------------------------------- snapshots

# A snapshot is meant to be shared. It keeps what the views need and leaves out what is private: directives (unless
# the home's publish settings include them), the researcher's free-text answers, what an option would run, mail,
# agents' details, and paths on this machine.
SNAPSHOT_KEYS = {"home", "narratives", "seeds", "closed_narratives", "board", "experiments", "running", "registered",
                 "pool", "archive", "inbox", "hunch_counts", "decisions", "attention", "signals", "signal_counts",
                 "knowledge", "timeline", "operations", "trust", "range", "brief", "connections", "compiled", "version"}


def _public_jobs(jobs):
    return [{k: j.get(k) for k in ("id", "name", "state", "gpus", "cluster", "experiment", "home", "gpu_hours") if k in j}
            for j in jobs or []]


def _public_signal(g, include_dirs):
    if g.get("detector") == "directive-violation" and not include_dirs:
        g = dict(g, evidence=[], title="A plan breaks an active directive")
    return g


def trim_state(lab, state, view, narrative=None):
    s = json.loads(json.dumps(state, default=str))
    s = {k: v for k, v in s.items() if k in SNAPSHOT_KEYS}
    include_dirs = bool((lab.config.get("publish") or {}).get("include_directives"))
    s["timeline"] = [m for m in s.get("timeline", [])  # its settings hold paths and cluster hosts: the lab's own
                     if not str(m.get("text", "")).startswith("lab setting ")]
    if not include_dirs:
        s["home"]["directives"] = []
        s["timeline"] = [m for m in s.get("timeline", []) if m.get("kind") != "Directive"]
        s["brief"]["items"] = [b for b in s["brief"]["items"] if not str(b.get("link", "")).startswith("R")]
        s["decisions"] = [d for d in s.get("decisions", []) if d.get("action") != "objective.change"]
    for m in s.get("timeline", []):
        if m.get("kind") == "Decision":
            m["text"] = re.sub(r"\. Why: .*$", "", str(m.get("text", "")))
    for d in s.get("decisions", []):
        d.pop("answer", None)
        d.pop("asked_by", None)
        for k in ("kept", "overruled", "decider_at", "researcher_only"):
            d.pop(k, None)
        d["options"] = [{k: v for k, v in o.items() if k != "apply"} for o in d.get("options", [])]
        d["batch"] = []
    s["signals"] = [_public_signal(g, include_dirs) for g in s.get("signals", [])]
    ops = s.get("operations") or {}
    s["operations"] = {"agents": [{k: a.get(k) for k in ("name", "role", "target", "state", "host", "host_note")}
                                  for a in ops.get("agents", [])],
                       "jobs": _public_jobs(ops.get("jobs")),
                       "leases": [{k: x.get(k) for k in ("target", "agent", "expires")} for x in ops.get("leases", [])],
                       **{k: v for k, v in ops.items() if k.startswith("gpu_hours") or k in ("budget", "spent")}}
    for e in s.get("experiments", []):
        e.pop("run_ask", None)  # a path on this machine
        e.pop("judgement", None)  # whether a line is worth pursuing is the lab's own business
    for n in s.get("narratives", []):  # what agents cost, and links nobody has confirmed, stay with the lab
        for k in ("spent_tokens", "spent_usd", "spent_agent_hours", "judgement", "judgements"):
            n.pop(k, None)
        n["connections"] = [x for x in n.get("connections", []) if x.get("state", "open") == "open"]
    s["connections"] = [x for x in s.get("connections", []) if x.get("state", "open") == "open"]
    for h in s.get("homes", []):
        h.pop("tokens_today", None)
        h.pop("usd_today", None)
    if view in ("narrative", "paper") and narrative:
        nid = narrative.upper()
        s["narratives"] = [n for n in s["narratives"] if n["id"] == nid]
        mine = {e["id"] for n in s["narratives"] for e in n["experiments"]}
        ids = mine | {nid}
        s["experiments"] = [e for e in s["experiments"] if e["id"] in mine]
        s["inbox"] = [h for h in s["inbox"] if h.get("narrative") == nid]
        s["decisions"], s["signals"] = [], [g for g in s["signals"] if g.get("narrative") == nid]
        s["board"] = [nid]
        s["seeds"], s["closed_narratives"], s["archive"], s["pool"] = [], [], [], []
        s["running"] = [x for x in s.get("running", []) if x in mine]
        s["registered"] = [x for x in s.get("registered", []) if x in mine]
        s["timeline"] = [m for m in s.get("timeline", []) if any(str(t).strip() in ids for t in str(m.get("target", "")).split(","))]
        s["knowledge"] = [k for k in s.get("knowledge", []) if set(k.get("exps") or []) & mine
                          or any(str(c).startswith(nid + ".") for c in k.get("claims") or [])]
        s["connections"] = [x for x in s.get("connections", []) if any(str(e).split(".")[0].split(":")[0] in ids
                                                                        for e in [x.get("a"), x.get("b")] + list(x.get("also") or []))]
        s["operations"] = {"agents": [a for a in s["operations"]["agents"] if a.get("target") in ids],
                           "jobs": [j for j in s["operations"]["jobs"] if j.get("experiment") in mine], "leases": []}
        s.pop("trust", None)
    s["snapshot"] = {"view": view, "narrative": narrative or "", "taken": iso()}
    return s


def _public_detail(d, include_dirs):
    keep = ("Registered", "Result", "Done", "Dropped", "Pivot", "Step", "Fact", "Verdict")
    d["log"] = [x for x in d.get("log", []) if x.get("kind") in keep]
    d["jobs"] = _public_jobs(d.get("jobs"))
    d["signals"] = [_public_signal(g, include_dirs) for g in d.get("signals", [])]
    for k in ("code", "where", "lease", "sessions", "mail"):
        d.pop(k, None)
    return d


def publish(lab, home_id, view="home", narrative=None, out=None):
    from .compiler import compile_home, compile_lab
    ui = ui_dir(lab)
    if view == "lab":
        state = {"lab": compile_lab(lab)}
        details = {}
        name = "lab"
    else:
        home = lab.home(home_id)
        state = trim_state(lab, compile_home(home), view, narrative)
        ids = {e["id"] for e in state["experiments"]}
        include_dirs = bool((lab.config.get("publish") or {}).get("include_directives"))
        details = {eid: _public_detail(read_json(home.state_dir / "exp" / f"{eid}.json", {}), include_dirs) for eid in ids}
        name = f"{home.id}-{view}" + (f"-{narrative}" if narrative else "")
        if view == "paper" and narrative:
            p = home.narr_dir(narrative) / "paper" / "build" / "PAPER.md"
            state["paper_text"] = p.read_text() if p.exists() else ""
    html = (ui / "index.html").read_text()
    css = (ui / "style.css").read_text() if (ui / "style.css").exists() else ""
    js = "\n".join((ui / f).read_text() for f in ("views.js", "app.js") if (ui / f).exists())
    # every "<" escaped, so no text in the records can end or confuse the script element
    payload = json.dumps({"state": state, "exp": details}, default=str).replace("<", "\\u003c").replace(">", "\\u003e") \
        .replace("&", "\\u0026").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    html = html.replace('<link rel="stylesheet" href="style.css">', f"<style>\n{css}\n</style>")
    html = html.replace('<script src="views.js"></script>', "").replace('<script src="app.js"></script>', "")
    html = html.replace("</body>", f"<script>window.LAB_SNAPSHOT = {payload};</script>\n<script>\n{js}\n</script>\n</body>")
    default_dir = lab.state / "publish"
    path = Path(out).expanduser() if out else default_dir / f"{name}.html"
    from .model import caller
    if out and not caller().is_researcher and not path.resolve().is_relative_to(default_dir.resolve()):
        raise LabError(f"an agent publishes only into {default_dir}; --out elsewhere is the researcher's")
    write_text(path, html)
    return path
